"""SQLite storage for Last.fm scrobbles.

The database is the single source of truth for the pipeline:

- raw Last.fm JSON exports are imported into ``scrobbles``
- manually added scrobbles are stored there with ``source='manual'``
- a raw export always wins over a manual scrobble with the same
  (artist, title, uts) key; album is stored as metadata only and never
  affects track identity
- statistics reported by players (foobar2000 / Strawberry) are stored in
  ``player_stats`` and merged with the scrobble history on read

All timestamps are UTC unix seconds. Formatting into local time happens only
for display.
"""
import json
import re
import sqlite3
from datetime import UTC, datetime
from html import unescape
from pathlib import Path

from logic.change_log import (
    format_unix_time,
    make_log_path,
    numbered,
    write_log,
)
from logic.converter import normalize, parse_custom_scrobbles
from logic.session_history import discard_operation, record_operation

SCROBBLE_DB = "scrobbles.db"
SCHEMA_VERSION = 2

SCHEMA = """
CREATE TABLE IF NOT EXISTS scrobbles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    artist TEXT NOT NULL,
    album TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    artist_key TEXT NOT NULL,
    title_key TEXT NOT NULL,
    uts INTEGER NOT NULL,
    source TEXT NOT NULL,
    imported_at TEXT NOT NULL,
    UNIQUE (artist_key, title_key, uts)
);

CREATE INDEX IF NOT EXISTS idx_scrobbles_track
    ON scrobbles (artist_key, title_key);

CREATE INDEX IF NOT EXISTS idx_scrobbles_uts
    ON scrobbles (uts);

CREATE TABLE IF NOT EXISTS player_stats (
    artist_key TEXT NOT NULL,
    title_key TEXT NOT NULL,
    artist TEXT NOT NULL,
    album TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    playcount INTEGER NOT NULL,
    lastplayed INTEGER,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (artist_key, title_key)
);
"""


def _now():
    return datetime.now(UTC).isoformat(timespec="seconds")


def _text(value):
    if isinstance(value, dict):
        text = value.get("#text", "")
        return text if isinstance(text, str) else ""
    if isinstance(value, str):
        return value
    return ""


def _track_keys(artist, title):
    return (
        normalize(artist),
        normalize(title),
    )


def _combined_key(artist_key, title_key):
    return f"{artist_key}|{title_key}"


def _describe_track(artist, album, title):
    name = (
        f"{artist or 'Unknown artist'} - "
        f"{title or 'Unknown title'}"
    )
    if album:
        name += f" ({album})"
    return name


def _write_change_log(
    db_path,
    prefix,
    title,
    header_lines,
    summary_lines,
    track_sections,
):
    log_path = make_log_path(prefix)
    sections = [
        header_lines,
        ["Summary:", ""] + summary_lines,
    ]
    for section_title, lines in track_sections:
        section = [f"{section_title}:", ""]
        if lines:
            section.extend(numbered(lines))
        else:
            section.append(f"No {section_title.lower()}.")
        sections.append(section)
    return write_log(log_path, title, sections)


def _read_library_album_rows(library_path):
    """Yield (artist_key, title_key) -> album from a foobar2000 library export.

    The export has one track per line, ``path|artist|album|title`` or
    ``path|artist|album|title|date``; only rows with a non-empty album are
    used. The first album seen for a track wins.
    """
    albums = {}
    with Path(library_path).open("r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            parts = line.rstrip("\r\n").split("|")
            if len(parts) == 4:
                _path, artist, album, title = parts
            elif len(parts) == 5:
                _path, artist, album, title, _date = parts
            else:
                continue
            album = album.strip()
            if not album:
                continue
            key = _track_keys(artist, title)
            albums.setdefault(key, album)
    return albums


def _table_exists(conn, table_name):
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone() is not None


def _needs_album_key_migration(conn):
    if not _table_exists(conn, "scrobbles"):
        return False
    columns = {row[1] for row in conn.execute("PRAGMA table_info(scrobbles)")}
    return "album_key" in columns


def _migrate_album_keys(conn):
    """Collapse schema v1 (album-aware keys) into album-agnostic v2.

    Scrobbles that differ only by album are merged into one row (a Last.fm
    row wins over a manual one). Player statistics rows with the same
    artist/title are merged by taking the higher play count and the newest
    last-played timestamp.
    """
    with conn:
        conn.execute("DROP TABLE IF EXISTS scrobbles_v2")
        conn.execute(
            """
            CREATE TABLE scrobbles_v2 (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                artist TEXT NOT NULL,
                album TEXT NOT NULL DEFAULT '',
                title TEXT NOT NULL,
                artist_key TEXT NOT NULL,
                title_key TEXT NOT NULL,
                uts INTEGER NOT NULL,
                source TEXT NOT NULL,
                imported_at TEXT NOT NULL,
                UNIQUE (artist_key, title_key, uts)
            )
            """
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO scrobbles_v2 (
                id, artist, album, title,
                artist_key, title_key, uts, source, imported_at
            )
            SELECT id, artist, album, title,
                   artist_key, title_key, uts, source, imported_at
            FROM scrobbles
            ORDER BY
                CASE source WHEN 'lastfm' THEN 0 ELSE 1 END,
                CASE WHEN album <> '' THEN 0 ELSE 1 END,
                id
            """
        )
        conn.execute("DROP TABLE scrobbles")
        conn.execute("ALTER TABLE scrobbles_v2 RENAME TO scrobbles")

        if _table_exists(conn, "player_stats"):
            aggregated = {}
            rows = conn.execute(
                """
                SELECT artist_key, title_key, artist, album, title,
                       playcount, lastplayed, updated_at
                FROM player_stats
                """
            ).fetchall()
            for (
                artist_key, title_key, artist, album, title,
                playcount, lastplayed, updated_at
            ) in rows:
                key = (artist_key, title_key)
                entry = aggregated.get(key)
                if entry is None:
                    aggregated[key] = {
                        "artist_key": artist_key,
                        "title_key": title_key,
                        "artist": artist,
                        "album": album,
                        "title": title,
                        "playcount": playcount or 0,
                        "lastplayed": lastplayed,
                        "updated_at": updated_at,
                    }
                    continue
                if (playcount or 0) > entry["playcount"]:
                    entry["artist"] = artist
                    entry["album"] = album
                    entry["title"] = title
                    entry["playcount"] = playcount or 0
                if lastplayed is not None and (
                    entry["lastplayed"] is None
                    or lastplayed > entry["lastplayed"]
                ):
                    entry["lastplayed"] = lastplayed
                if updated_at and (
                    not entry["updated_at"] or updated_at > entry["updated_at"]
                ):
                    entry["updated_at"] = updated_at
            conn.execute("DROP TABLE player_stats")
            conn.execute(
                """
                CREATE TABLE player_stats (
                    artist_key TEXT NOT NULL,
                    title_key TEXT NOT NULL,
                    artist TEXT NOT NULL,
                    album TEXT NOT NULL DEFAULT '',
                    title TEXT NOT NULL,
                    playcount INTEGER NOT NULL,
                    lastplayed INTEGER,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (artist_key, title_key)
                )
                """
            )
            conn.executemany(
                """
                INSERT INTO player_stats (
                    artist_key, title_key, artist, album, title,
                    playcount, lastplayed, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        row["artist_key"], row["title_key"],
                        row["artist"], row["album"], row["title"],
                        row["playcount"], row["lastplayed"],
                        row["updated_at"],
                    )
                    for row in aggregated.values()
                ],
            )


def connect(db_path):
    """Open (and create if needed) the scrobble database."""
    db_path = str(db_path)
    if db_path != ":memory:":
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    if _needs_album_key_migration(conn):
        _migrate_album_keys(conn)
    conn.executescript(SCHEMA)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    return conn


def _iter_export_tracks(data):
    if isinstance(data, dict):
        groups = [data]
    elif isinstance(data, list):
        groups = data
    else:
        raise TypeError("Expected the Last.fm export to contain a list.")

    for group in groups:
        if isinstance(group, dict) and isinstance(group.get("track"), list):
            yield from group["track"]


def _parse_export_track(track):
    if not isinstance(track, dict):
        return None
    if track.get("@attr", {}).get("nowplaying") == "true":
        return None
    date = track.get("date")
    if not isinstance(date, dict):
        return None
    try:
        uts = int(date["uts"])
    except (KeyError, TypeError, ValueError):
        return None

    title = track.get("name")
    if not isinstance(title, str) or not title.strip():
        return None

    artist = _text(track.get("artist"))
    album = _text(track.get("album"))
    return artist, album, title, uts


MANUAL_MATCH_WINDOW_SECONDS = 600


def import_lastfm_json(json_path, db_path, progress_callback=None):
    """Import a raw Last.fm export into the scrobble database.

    Importing is idempotent. A Last.fm scrobble overwrites a manual scrobble
    with the same (artist, title, uts) key, and also one that differs in uts
    by at most MANUAL_MATCH_WINDOW_SECONDS (manual entries pasted with
    relative timestamps get synthetic, minute-stepped uts). The album is
    stored only as metadata.
    """
    def log(message):
        if progress_callback is not None:
            progress_callback(message)

    json_path = Path(json_path)
    if progress_callback is not None:
        progress_callback("Loading Last.fm JSON...")
    with json_path.open("r", encoding="utf-8") as source:
        data = json.load(source)

    all_tracks = list(_iter_export_tracks(data))
    total_tracks = len(all_tracks)
    if progress_callback is not None:
        progress_callback(f"Importing tracks: 0 / {total_tracks:,}")

    inserted = 0
    overwritten = 0
    skipped = 0
    processed = 0
    inserted_lines = []
    overwritten_lines = []
    imported_at = _now()

    operation = record_operation("JSON import", files=(db_path,))

    conn = connect(db_path)
    cur = conn.cursor()
    try:
        with conn:
            manual_by_key = {}
            for artist_key, title_key, uts in conn.execute(
                "SELECT artist_key, title_key, uts FROM scrobbles "
                "WHERE source <> 'lastfm'"
            ):
                manual_by_key.setdefault((artist_key, title_key), []).append(uts)

            def drop_manual_ut(artist_key, title_key, uts):
                candidates = manual_by_key.get((artist_key, title_key))
                if candidates and uts in candidates:
                    candidates.remove(uts)

            def pop_nearby_manual(artist_key, title_key, uts):
                candidates = manual_by_key.get((artist_key, title_key))
                if not candidates:
                    return None
                best_index = None
                best_delta = None
                for index, candidate in enumerate(candidates):
                    delta = abs(candidate - uts)
                    if delta <= MANUAL_MATCH_WINDOW_SECONDS and (
                        best_delta is None or delta < best_delta
                    ):
                        best_index = index
                        best_delta = delta
                if best_index is None:
                    return None
                return candidates.pop(best_index)

            for track in all_tracks:
                processed += 1
                parsed = _parse_export_track(track)
                if parsed is not None:
                    artist, album, title, uts = parsed
                    artist_key, title_key = _track_keys(artist, title)
                    exact = cur.execute(
                        "SELECT source FROM scrobbles "
                        "WHERE artist_key = ? AND title_key = ? AND uts = ?",
                        (artist_key, title_key, uts),
                    ).fetchone()
                    if exact is not None:
                        if exact[0] == "lastfm":
                            skipped += 1
                        else:
                            cur.execute(
                                """
                                UPDATE scrobbles
                                SET artist = ?, album = ?, title = ?,
                                    source = 'lastfm', imported_at = ?
                                WHERE artist_key = ? AND title_key = ?
                                  AND uts = ?
                                  AND source <> 'lastfm'
                                """,
                                (
                                    artist, album, title, imported_at,
                                    artist_key, title_key, uts,
                                ),
                            )
                            drop_manual_ut(artist_key, title_key, uts)
                            overwritten += 1
                            overwritten_lines.append(
                                f"{_describe_track(artist, album, title)} | "
                                f"{format_unix_time(uts)}"
                            )
                    else:
                        matched_manual = pop_nearby_manual(
                            artist_key, title_key, uts
                        )
                        if matched_manual is not None:
                            cur.execute(
                                "DELETE FROM scrobbles "
                                "WHERE artist_key = ? AND title_key = ? "
                                "AND uts = ? AND source <> 'lastfm'",
                                (artist_key, title_key, matched_manual),
                            )
                        cur.execute(
                            """
                            INSERT INTO scrobbles (
                                artist, album, title,
                                artist_key, title_key,
                                uts, source, imported_at
                            ) VALUES (?, ?, ?, ?, ?, ?, 'lastfm', ?)
                            """,
                            (
                                artist, album, title,
                                artist_key, title_key,
                                uts, imported_at,
                            ),
                        )
                        if matched_manual is not None:
                            overwritten += 1
                            overwritten_lines.append(
                                f"{_describe_track(artist, album, title)} | "
                                f"{format_unix_time(uts)}"
                            )
                        else:
                            inserted += 1
                            inserted_lines.append(
                                f"{_describe_track(artist, album, title)} | "
                                f"{format_unix_time(uts)}"
                            )

                if (
                    progress_callback is not None
                    and (processed % 1000 == 0 or processed == total_tracks)
                ):
                    progress_callback(
                        f"Importing tracks: {processed:,} / {total_tracks:,}"
                    )
    finally:
        conn.close()

    log_path = None
    if inserted or overwritten:
        log_path = _write_change_log(
            db_path,
            "scrobbles_import_log",
            "Scrobble database change log (Last.fm JSON import)",
            [
                "Operation: Import Last.fm JSON export",
                "",
                f"Database: {Path(db_path).resolve()}",
                f"Last.fm JSON: {json_path.resolve()}",
            ],
            [
                f"Scrobble entries processed: {processed:,}",
                f"New scrobbles inserted: {inserted:,}",
                f"Manual scrobbles overwritten: {overwritten:,}",
                f"Already present (unchanged): {skipped:,}",
            ],
            [
                ("Inserted scrobbles", inserted_lines),
                ("Overwritten manual scrobbles", overwritten_lines),
            ],
        )
    else:
        discard_operation(operation)

    result = {
        "inserted": inserted,
        "overwritten": overwritten,
        "skipped": skipped,
        "total": processed,
        "log": str(log_path) if log_path else None,
    }
    if progress_callback is not None:
        progress_callback(
            f"Imported {inserted:,} new scrobbles, "
            f"updated {overwritten:,}, unchanged {skipped:,}."
        )
        if log_path:
            progress_callback(f"Created log: {log_path}")
    return result


def add_manual_scrobbles(db_path, text, now=None, progress_callback=None):
    """Parse pasted Last.fm text and add it to the database as manual entries.

    Existing scrobbles (manual or from Last.fm) are never overwritten here.
    """
    tracks = parse_custom_scrobbles(text, now=now)
    inserted = 0
    skipped = 0
    inserted_lines = []
    imported_at = _now()
    operation = record_operation("Manual add", files=(db_path,))

    conn = connect(db_path)
    cur = conn.cursor()
    try:
        with conn:
            for track in tracks:
                artist = _text(track.get("artist"))
                album = _text(track.get("album"))
                title = track.get("name", "")
                try:
                    uts = int(track["date"]["uts"])
                except (KeyError, TypeError, ValueError):
                    continue
                artist_key, title_key = _track_keys(artist, title)
                cur.execute(
                    """
                    INSERT OR IGNORE INTO scrobbles (
                        artist, album, title,
                        artist_key, title_key,
                        uts, source, imported_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 'manual', ?)
                    """,
                    (
                        artist, album, title,
                        artist_key, title_key,
                        uts, imported_at,
                    ),
                )
                if cur.rowcount:
                    inserted += 1
                    inserted_lines.append(
                        f"{_describe_track(artist, album, title)} | "
                        f"{format_unix_time(uts)}"
                    )
                else:
                    skipped += 1
    finally:
        conn.close()

    log_path = None
    if inserted:
        log_path = _write_change_log(
            db_path,
            "scrobbles_manual_log",
            "Scrobble database change log (manual scrobbles)",
            [
                "Operation: Add manually pasted scrobbles",
                "",
                f"Database: {Path(db_path).resolve()}",
            ],
            [
                f"Parsed scrobbles: {len(tracks):,}",
                f"New scrobbles inserted: {inserted:,}",
                f"Already present (unchanged): {skipped:,}",
            ],
            [
                ("Inserted scrobbles", inserted_lines),
            ],
        )
    else:
        discard_operation(operation)

    result = {
        "inserted": inserted,
        "skipped": skipped,
        "total": len(tracks),
        "log": str(log_path) if log_path else None,
    }
    if progress_callback is not None:
        progress_callback(
            f"Added {inserted:,} scrobbles "
            f"({skipped:,} already present, {len(tracks):,} parsed)."
        )
        if log_path:
            progress_callback(f"Created log: {log_path}")
    return result


def album_lookup_from_library(library_path):
    """Return ``{(artist_key, title_key): album}`` from a foobar2000 library."""
    try:
        return _read_library_album_rows(library_path)
    except OSError:
        return {}


def album_lookup_from_strawberry_db(strawberry_db_path):
    """Return ``{(artist_key, title_key): album}`` from Strawberry's songs."""
    if not strawberry_db_path or not Path(strawberry_db_path).is_file():
        return {}
    albums = {}
    conn = None
    try:
        conn = sqlite3.connect(str(strawberry_db_path))
        for artist, album, title in conn.execute(
            "SELECT artist, album, title FROM songs"
        ):
            album = (album or "").strip()
            if not album:
                continue
            albums.setdefault(_track_keys(artist or "", title or ""), album)
    except sqlite3.Error:
        return {}
    finally:
        if conn is not None:
            conn.close()
    return albums


def album_lookup_from_scrobbles_db(db_path):
    """Return ``{(artist_key, title_key): album}`` from known scrobbles.

    Uses albums already present in ``scrobbles`` and ``player_stats``.
    When a track has several albums, the most frequent one wins.
    """
    if not db_path or not Path(db_path).is_file():
        return {}
    albums = {}
    conn = None
    try:
        conn = sqlite3.connect(str(db_path))
        for table in ("scrobbles", "player_stats"):
            if not _table_exists(conn, table):
                continue
            for artist_key, title_key, album in conn.execute(
                f"SELECT artist_key, title_key, album FROM {table} "
                "WHERE album <> ''"
            ):
                album = (album or "").strip()
                if album:
                    albums.setdefault((artist_key, title_key), album)
    except sqlite3.Error:
        return {}
    finally:
        if conn is not None:
            conn.close()
    return albums


def build_album_lookup(
    db_path=None,
    library_path=None,
    strawberry_db_path=None,
):
    """Build a track -> album lookup from the given sources.

    Sources are consulted in order and the first non-empty album wins:
    library export / Strawberry database (player metadata), then albums
    already stored in the scrobble database. Missing sources are skipped.
    """
    lookup = {}
    sources = []
    if library_path:
        sources.append(album_lookup_from_library(library_path))
    if strawberry_db_path:
        sources.append(album_lookup_from_strawberry_db(strawberry_db_path))
    if db_path:
        sources.append(album_lookup_from_scrobbles_db(db_path))
    for source in sources:
        for key, album in source.items():
            lookup.setdefault(key, album)
    return lookup


def backfill_albums(
    db_path,
    library_path=None,
    strawberry_db_path=None,
    progress_callback=None,
):
    """Fill empty albums in ``scrobbles`` from library / Strawberry / DB.

    The lookup is built with :func:`build_album_lookup`; only scrobbles with
    an empty album are updated. Existing albums are never overwritten.
    """
    lookup = build_album_lookup(
        db_path=db_path,
        library_path=library_path,
        strawberry_db_path=strawberry_db_path,
    )
    filled = 0
    empty_total = 0
    filled_lines = []
    log_path = None
    conn = connect(db_path)
    try:
        with conn:
            rows = conn.execute(
                "SELECT id, artist, title, album FROM scrobbles "
                "WHERE album = ''"
            ).fetchall()
            empty_total = len(rows)
            cur = conn.cursor()
            for scrobble_id, artist, title, _album in rows:
                artist_key, title_key = _track_keys(artist, title)
                album = lookup.get((artist_key, title_key))
                if not album:
                    continue
                cur.execute(
                    "UPDATE scrobbles SET album = ? WHERE id = ?",
                    (album, scrobble_id),
                )
                if cur.rowcount:
                    filled += 1
                    filled_lines.append(
                        f"{artist} - {title} -> {album}"
                    )
    finally:
        conn.close()

    if filled:
        log_path = _write_change_log(
            db_path,
            "scrobbles_album_backfill_log",
            "Scrobble database change log (album backfill)",
            [
                "Operation: Backfill empty albums",
                "",
                f"Database: {Path(db_path).resolve()}",
            ],
            [
                f"Scrobbles without album: {empty_total:,}",
                f"Albums filled: {filled:,}",
            ],
            [
                ("Filled albums", filled_lines),
            ],
        )

    result = {
        "filled": filled,
        "empty": empty_total,
        "log": str(log_path) if log_path else None,
    }
    if progress_callback is not None:
        progress_callback(
            f"Backfilled {filled:,} of {empty_total:,} album-less scrobbles."
        )
        if log_path:
            progress_callback(f"Created log: {log_path}")
    return result


def _read_player_stats(conn):
    rows = conn.execute(
        """
        SELECT artist_key, title_key, artist, album, title,
               playcount, lastplayed
        FROM player_stats
        """
    ).fetchall()
    return {
        (artist_key, title_key): {
            "artist": artist,
            "album": album,
            "title": title,
            "playcount": playcount,
            "lastplayed": lastplayed,
        }
        for (
            artist_key, title_key, artist, album, title,
            playcount, lastplayed,
        ) in rows
    }


def _upsert_player_records(conn, records):
    existing = _read_player_stats(conn)
    added_lines = []
    changed_lines = []
    unchanged = 0
    updated = 0
    updated_at = _now()
    cur = conn.cursor()
    with conn:
        for (artist_key, title_key), record in records.items():
            previous = existing.get((artist_key, title_key))
            label = _describe_track(
                record["artist"], record["album"], record["title"]
            )
            if previous is None:
                added_lines.append(
                    f"{label}: playcount {record['playcount']}, "
                    f"lastplayed {format_unix_time(record['lastplayed'])}"
                )
            elif (
                previous["playcount"] != record["playcount"]
                or previous["lastplayed"] != record["lastplayed"]
            ):
                changed_lines.append(
                    f"{label}: playcount "
                    f"{previous['playcount']} -> {record['playcount']}, "
                    f"lastplayed "
                    f"{format_unix_time(previous['lastplayed'])} -> "
                    f"{format_unix_time(record['lastplayed'])}"
                )
            else:
                unchanged += 1
            cur.execute(
                """
                INSERT INTO player_stats (
                    artist_key, title_key,
                    artist, album, title,
                    playcount, lastplayed, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (artist_key, title_key) DO UPDATE SET
                    artist = excluded.artist,
                    album = excluded.album,
                    title = excluded.title,
                    playcount = excluded.playcount,
                    lastplayed = excluded.lastplayed,
                    updated_at = excluded.updated_at
                """,
                (
                    artist_key, title_key,
                    record["artist"], record["album"], record["title"],
                    record["playcount"], record["lastplayed"], updated_at,
                ),
            )
            updated += 1
    return {
        "updated": updated,
        "added": added_lines,
        "changed": changed_lines,
        "unchanged": unchanged,
    }


def merge_foobar_stats(db_path, library_path, playback_path,
                       progress_callback=None):
    """Read play counts from foobar2000 Playback Statistics into player_stats."""
    library = {}
    with Path(library_path).open("r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            parts = line.rstrip().split("|")
            if len(parts) == 4:
                path, artist, album, title = parts
            elif len(parts) == 5:
                path, artist, album, title, _date = parts
            else:
                continue
            library[path] = (artist, album, title)

    with Path(playback_path).open("r", encoding="utf-8", errors="ignore") as f:
        xml = f.read()

    entries = re.findall(
        r'<Entry\s+(.*?)>\s*<Item Path="([^"]+)"></Item>',
        xml,
        flags=re.DOTALL,
    )

    def filetime_to_unix(value):
        return (int(value) // 10000000) - 11644473600

    records = {}
    skipped = 0
    for attrs, raw_path in entries:
        path = unescape(raw_path)
        info = library.get(path)
        if info is None:
            skipped += 1
            continue
        count_match = re.search(r'\bCount="([^"]*)"', attrs)
        try:
            playcount = int(count_match.group(1)) if count_match else 0
        except ValueError:
            playcount = 0
        if playcount <= 0:
            skipped += 1
            continue

        lastplayed = None
        for attr_name in ("LastPlayed", "FirstPlayed"):
            match = re.search(rf'\b{attr_name}="(\d+)"', attrs)
            if match:
                try:
                    lastplayed = filetime_to_unix(match.group(1))
                except ValueError:
                    lastplayed = None
                if attr_name == "LastPlayed" and lastplayed is not None:
                    break

        artist, album, title = info
        keys = _track_keys(artist, title)
        existing = records.get(keys)
        if existing is None:
            records[keys] = {
                "artist": artist,
                "album": album,
                "title": title,
                "playcount": playcount,
                "lastplayed": lastplayed,
            }
            continue
        if playcount > existing["playcount"]:
            existing["artist"] = artist
            existing["album"] = album
            existing["title"] = title
            existing["playcount"] = playcount
        if lastplayed is not None and (
            existing["lastplayed"] is None
            or lastplayed > existing["lastplayed"]
        ):
            existing["lastplayed"] = lastplayed

    operation = record_operation("Foobar sync", files=(db_path,))
    conn = connect(db_path)
    try:
        upsert = _upsert_player_records(conn, records)
    finally:
        conn.close()

    updated = upsert["updated"]
    added_count = len(upsert["added"])
    changed_count = len(upsert["changed"])
    unchanged_count = upsert["unchanged"]
    log_path = None
    if added_count or changed_count:
        log_path = _write_change_log(
            db_path,
            "scrobbles_foobar_sync_log",
            "Scrobble database change log (sync from foobar2000)",
            [
                "Operation: Sync from foobar2000 Playback Statistics XML",
                "",
                f"Database: {Path(db_path).resolve()}",
                f"Playback Statistics XML: {Path(playback_path).resolve()}",
                f"Library export: {Path(library_path).resolve()}",
            ],
            [
                f"Records merged: {updated:,}",
                f"Tracks added: {added_count:,}",
                f"Tracks updated: {changed_count:,}",
                f"Tracks unchanged: {unchanged_count:,}",
                f"Entries skipped (no library match or zero plays): {skipped:,}",
            ],
            [
                ("Added tracks", upsert["added"]),
                ("Updated tracks", upsert["changed"]),
            ],
        )
    else:
        discard_operation(operation)

    result = {
        "updated": updated,
        "added": added_count,
        "changed": changed_count,
        "unchanged": unchanged_count,
        "skipped": skipped,
        "entries": len(entries),
        "log": str(log_path) if log_path else None,
    }
    if progress_callback is not None:
        progress_callback(
            f"Read {len(entries):,} foobar2000 entries, "
            f"merged {updated:,} tracks "
            f"(added {added_count:,}, changed {changed_count:,}, "
            f"unchanged {unchanged_count:,}, {skipped:,} skipped)."
        )
        if log_path:
            progress_callback(f"Created log: {log_path}")
    return result


def merge_strawberry_stats(db_path, strawberry_db_path,
                           progress_callback=None):
    """Read play counts from Strawberry's SQLite database into player_stats."""
    strawberry = sqlite3.connect(str(strawberry_db_path))
    try:
        rows = strawberry.execute(
            "SELECT artist, album, title, playcount, lastplayed FROM songs"
        ).fetchall()
    finally:
        strawberry.close()

    records = {}
    skipped = 0
    for artist, album, title, playcount, lastplayed in rows:
        try:
            playcount = int(playcount or 0)
        except (TypeError, ValueError):
            playcount = 0
        if playcount <= 0:
            skipped += 1
            continue
        try:
            lastplayed = int(lastplayed)
        except (TypeError, ValueError):
            lastplayed = None
        if lastplayed is not None and lastplayed <= 0:
            lastplayed = None

        artist = artist or ""
        album = album or ""
        title = title or ""
        keys = _track_keys(artist, title)
        existing = records.get(keys)
        if existing is None:
            records[keys] = {
                "artist": artist,
                "album": album,
                "title": title,
                "playcount": playcount,
                "lastplayed": lastplayed,
            }
            continue
        if playcount > existing["playcount"]:
            existing["artist"] = artist
            existing["album"] = album
            existing["title"] = title
            existing["playcount"] = playcount
        if lastplayed is not None and (
            existing["lastplayed"] is None
            or lastplayed > existing["lastplayed"]
        ):
            existing["lastplayed"] = lastplayed

    operation = record_operation("Strawberry sync", files=(db_path,))
    conn = connect(db_path)
    try:
        upsert = _upsert_player_records(conn, records)
    finally:
        conn.close()

    updated = upsert["updated"]
    added_count = len(upsert["added"])
    changed_count = len(upsert["changed"])
    unchanged_count = upsert["unchanged"]
    log_path = None
    if added_count or changed_count:
        log_path = _write_change_log(
            db_path,
            "scrobbles_strawberry_sync_log",
            "Scrobble database change log (sync from Strawberry)",
            [
                "Operation: Sync from Strawberry database",
                "",
                f"Database: {Path(db_path).resolve()}",
                f"Strawberry database: {Path(strawberry_db_path).resolve()}",
            ],
            [
                f"Records merged: {updated:,}",
                f"Tracks added: {added_count:,}",
                f"Tracks updated: {changed_count:,}",
                f"Tracks unchanged: {unchanged_count:,}",
                f"Songs skipped (zero plays): {skipped:,}",
            ],
            [
                ("Added tracks", upsert["added"]),
                ("Updated tracks", upsert["changed"]),
            ],
        )
    else:
        discard_operation(operation)

    result = {
        "updated": updated,
        "added": added_count,
        "changed": changed_count,
        "unchanged": unchanged_count,
        "skipped": skipped,
        "entries": len(rows),
        "log": str(log_path) if log_path else None,
    }
    if progress_callback is not None:
        progress_callback(
            f"Read {len(rows):,} Strawberry songs, "
            f"merged {updated:,} tracks "
            f"(added {added_count:,}, changed {changed_count:,}, "
            f"unchanged {unchanged_count:,}, {skipped:,} skipped)."
        )
        if log_path:
            progress_callback(f"Created log: {log_path}")
    return result


def load_stats(db_path):
    """Aggregate per-track play count / first / last from the database.

    Combines exact scrobble history with player-reported statistics. Player
    data is treated as authoritative only for *more* plays: the resulting
    count is the maximum of both sources, and ``last`` is the newest
    timestamp available.
    """
    conn = connect(db_path)
    try:
        stats = {}
        cur = conn.cursor()
        cur.execute(
            """
            SELECT artist_key, title_key,
                   COUNT(*), MIN(uts), MAX(uts)
            FROM scrobbles
            GROUP BY artist_key, title_key
            """
        )
        for artist_key, title_key, count, first, last in cur:
            key = _combined_key(artist_key, title_key)
            stats[key] = {
                "count": count,
                "first": first,
                "last": last,
            }

        cur.execute(
            """
            SELECT artist_key, title_key, playcount, lastplayed
            FROM player_stats
            """
        )
        for artist_key, title_key, playcount, lastplayed in cur:
            key = _combined_key(artist_key, title_key)
            entry = stats.get(key)
            if entry is None:
                entry = {
                    "count": playcount or 0,
                    "first": lastplayed,
                    "last": lastplayed,
                }
                stats[key] = entry
            else:
                if playcount and playcount > entry["count"]:
                    entry["count"] = playcount
                if lastplayed is not None and (
                    entry["last"] is None or lastplayed > entry["last"]
                ):
                    entry["last"] = lastplayed
    finally:
        conn.close()
    return stats


def get_latest_scrobble(db_path):
    """Return the newest known scrobble (including player-reported ones)."""
    conn = connect(db_path)
    try:
        row = conn.execute(
            """
            SELECT artist, album, title, uts FROM scrobbles
            UNION ALL
            SELECT artist, album, title, lastplayed AS uts
            FROM player_stats
            WHERE lastplayed IS NOT NULL
            ORDER BY uts DESC
            LIMIT 1
            """
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    artist, album, title, uts = row
    return {
        "artist": artist,
        "album": album,
        "title": title,
        "uts": uts,
    }

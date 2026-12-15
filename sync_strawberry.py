"""
Sync play counts from lastfm_clean.json into Strawberry's SQLite database.
Run with Strawberry closed. Backup strawberry.db first.
"""
import json
import sqlite3
import sys
import shutil
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from converter import make_key, normalize


def load_lastfm_stats(json_path):
    """Read lastfm_clean.json and compute count/first/last per track."""
    with Path(json_path).open("r", encoding="utf-8") as f:
        data = json.load(f)

    all_tracks = []
    for group in data:
        if isinstance(group, dict) and isinstance(group.get("track"), list):
            all_tracks.extend(group["track"])

    stats = defaultdict(lambda: {"count": 0, "first": None, "last": None})

    for track in all_tracks:
        try:
            if track.get("@attr", {}).get("nowplaying") == "true":
                continue
            if "date" not in track:
                continue

            artist = track.get("artist", {}).get("#text", "")
            album = track.get("album", {}).get("#text", "")
            title = track.get("name", "")
            uts = int(track["date"]["uts"])

            key = make_key(artist, album, title)
            stats[key]["count"] += 1
            stats[key]["first"] = (
                uts if stats[key]["first"] is None
                else min(stats[key]["first"], uts)
            )
            stats[key]["last"] = (
                uts if stats[key]["last"] is None
                else max(stats[key]["last"], uts)
            )
        except (KeyError, TypeError, ValueError):
            continue

    return stats


def sync_strawberry(json_path, db_path, progress_callback=None, dry_run=False):
    def log(*values):
        if progress_callback is None:
            print(*values)
        else:
            progress_callback(" ".join(str(v) for v in values))

    stats = load_lastfm_stats(json_path)
    log("Loaded Last.fm stats:", len(stats))
    # Create a timestamped backup of the database before modifying it
    db_path_obj = Path(db_path)
    backup_dir = Path(__file__).resolve().parent / "db_backups"
    backup_dir.mkdir(exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = backup_dir / f"{db_path_obj.stem}_{timestamp}{db_path_obj.suffix}"
    shutil.copy2(db_path_obj, backup_path)
    log(f"Backup created: {backup_path}")

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    cur.execute("SELECT ROWID, artist, album, title, playcount, lastplayed FROM songs")
    rows = cur.fetchall()
    log("Strawberry songs:", len(rows))

    library_albums_by_track = defaultdict(set)
    for _, artist, album, title, _, _ in rows:
        if album:
            artist_title_key = (normalize(artist or ""), normalize(title or ""))
            library_albums_by_track[artist_title_key].add(normalize(album))

    updated = 0
    unmatched = 0
    changes = []

    for rowid, artist, album, title, playcount, lastplayed in rows:
        key = make_key(artist or "", album or "", title or "")
        track_stats = stats.get(key)

        albumless = stats.get(make_key(artist or "", "", title or ""))
        artist_title_key = (normalize(artist or ""), normalize(title or ""))

        if albumless and len(library_albums_by_track[artist_title_key]) == 1:
            if track_stats:
                track_stats = {
                    "count": track_stats["count"] + albumless["count"],
                    "first": min(track_stats["first"], albumless["first"]),
                    "last": max(track_stats["last"], albumless["last"]),
                }
            else:
                track_stats = albumless

        if track_stats is None:
            unmatched += 1
            continue

        new_count = track_stats["count"]
        new_last = track_stats["last"] if track_stats["last"] is not None else -1

        if playcount != new_count or lastplayed != new_last:
            changes.append(
                f"{artist} - {title}: "
                f"playcount {playcount} -> {new_count}, "
                f"lastplayed {lastplayed} -> {new_last}"
            )
            if not dry_run:
                cur.execute(
                    "UPDATE songs SET playcount = ?, lastplayed = ? WHERE ROWID = ?",
                    (new_count, new_last, rowid),
                )
            updated += 1

    if not dry_run:
        conn.commit()
    conn.close()

    log(f"Matched and updated: {updated}")
    log(f"Unmatched (no Last.fm stats): {unmatched}")
    for line in changes[:50]:
        log(" ", line)
    if len(changes) > 50:
        log(f"  ... and {len(changes) - 50} more")

    return {
        "updated": updated,
        "unmatched": unmatched,
        "changes": len(changes),
    }

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python3 sync_strawberry.py lastfm_clean.json strawberry.db [--dry-run]")
        sys.exit(1)

    json_path = sys.argv[1]
    db_path = sys.argv[2]
    dry_run = "--dry-run" in sys.argv

    sync_strawberry(json_path, db_path, dry_run=dry_run)
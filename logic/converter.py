"""
Last.fm -> foobar2000 Playback Statistics Import

Version: 1.0.1

Changelog
---------
1.0.2
- Minor code refactoring

1.0.1
- Fixed XML path matching.
- XML entities (&amp;, &apos;, etc.) are now decoded before
  comparing paths.
- Improved matching rate significantly for libraries
  containing special characters.

1.0.0
- Initial release.
- Last.fm JSON -> Playback Statistics XML conversion.
- Import of play counts, first played and last played dates.
"""
import re
import unicodedata
from datetime import datetime, timedelta
from html import unescape
from pathlib import Path
from urllib.parse import unquote_plus, urlsplit

from logic.change_log import make_log_path, write_log
from logic.session_history import discard_operation, record_operation

LASTFM_JSON = "lastfm.json"
LIBRARY_TXT = "library.txt"
PLAYBACK_XML = "playback_statistics.xml"
OUTPUT_XML = "playback_statistics_import.xml"
LASTFM_MONTH_ABBREVIATIONS = (
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"
)

MONTH_NAMES = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

_RELATIVE_RE = re.compile(
    r"(a|an|\d+)\s+(seconds?|minutes?|hours?|days?)\s+ago"
)
_RELATIVE_DAY_RE = re.compile(
    r"(today|yesterday)(?:\s+at\s+|,\s*)(\d{1,2}):(\d{2})"
)
_MONTH_FIRST_RE = re.compile(
    r"([a-z]+)\s+(\d{1,2}),?\s+(\d{4}),?\s+(\d{1,2}):(\d{2})"
)
_DAY_FIRST_RE = re.compile(
    r"(\d{1,2})\s+([a-z]+)\s+(\d{4}),?\s+(\d{1,2}):(\d{2})"
)
_NO_YEAR_DAY_FIRST_RE = re.compile(
    r"(\d{1,2})\s+([a-z]+),?\s+(\d{1,2}):(\d{2})\s*(am|pm)?"
)
_NO_YEAR_MONTH_FIRST_RE = re.compile(
    r"([a-z]+)\s+(\d{1,2}),?\s+(\d{1,2}):(\d{2})\s*(am|pm)?"
)
_NUMERIC_FORMATS = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%d.%m.%Y %H:%M",
    "%d/%m/%Y %H:%M",
    "%m/%d/%Y %H:%M",
)

_LIBRARY_YEAR_RE = re.compile(r"(?<!\d)(\d{4})(?!\d)")

_NON_WORD_RE = re.compile(r"[^\w]", flags=re.UNICODE)

NUMBERED_PREFIX_RE = re.compile(r"^\s*\d+\s*[).]\s*")
_MARKDOWN_LINK_RE = re.compile(
    r'\[([^\]]*)\]\((https?://[^\s)]+)(?:\s+"[^"]*")?\)'
)
_XML_ENTRY_RE = re.compile(
    r'<Entry\s+(.*?)>\s*<Item Path="([^"]+)"></Item>',
    flags=re.DOTALL
)
_XML_COUNT_RE = re.compile(r'\bCount="([^"]*)"')
_XML_FIRST_RE = re.compile(r'\bFirstPlayed="([^"]*)"')
_XML_LAST_RE = re.compile(r'\bLastPlayed="([^"]*)"')
_XML_COUNT_SUB_RE = re.compile(r'Count="[^"]*"')
_XML_FIRST_SUB_RE = re.compile(r'FirstPlayed="[^"]*"')
_XML_FIRST_FRIENDLY_SUB_RE = re.compile(r'FirstPlayedFriendly="[^"]*"')
_XML_LAST_SUB_RE = re.compile(r'LastPlayed="[^"]*"')
_XML_LAST_FRIENDLY_SUB_RE = re.compile(r'LastPlayedFriendly="[^"]*"')


def _parse_scrobble_time(value, now_local):
    value = value.strip().strip("[]()")
    folded = value.casefold()

    if folded in {"now", "just now"}:
        return now_local

    if folded in {"less than a minute ago", "a few seconds ago"}:
        return now_local

    relative = _RELATIVE_RE.fullmatch(folded)
    if relative:
        amount = 1 if relative.group(1) in {"a", "an"} else int(relative.group(1))
        unit = relative.group(2).rstrip("s")
        return now_local - timedelta(**{unit + "s": amount})

    relative_day = _RELATIVE_DAY_RE.fullmatch(folded)
    if relative_day:
        day_name, hour, minute = relative_day.groups()
        days_ago = 1 if day_name == "yesterday" else 0
        day = (now_local - timedelta(days=days_ago)).date()
        return now_local.replace(
            year=day.year,
            month=day.month,
            day=day.day,
            hour=int(hour),
            minute=int(minute),
            second=0,
            microsecond=0
        )

    iso_value = (
        value[:-1] + "+00:00" if value.endswith("Z") else value
    )
    try:
        parsed = datetime.fromisoformat(iso_value)
        return parsed if parsed.tzinfo else parsed.astimezone()
    except ValueError:
        pass

    for date_format in _NUMERIC_FORMATS:
        try:
            return datetime.strptime(value, date_format).astimezone()
        except ValueError:
            continue

    month = None
    month_name = None
    day = year = hour = minute = ampm = ""
    month_first = _MONTH_FIRST_RE.fullmatch(folded)
    day_first = _DAY_FIRST_RE.fullmatch(folded)
    if month_first:
        month_name, day, year, hour, minute = month_first.groups()
        month = MONTH_NAMES.get(month_name)
    elif day_first:
        day, month_name, year, hour, minute = day_first.groups()
        month = MONTH_NAMES.get(month_name)
    else:
        month = None

    if month is not None:
        try:
            return datetime(
                int(year), month, int(day), int(hour), int(minute)
            ).astimezone()
        except ValueError:
            pass
    # Dates without a year, e.g. "12 Dec 2:03am" or "Dec 12 2:03am"
    no_year = _NO_YEAR_DAY_FIRST_RE.fullmatch(folded)
    if no_year is None:
        no_year = _NO_YEAR_MONTH_FIRST_RE.fullmatch(folded)
        if no_year is not None:
            month_name, day, hour, minute, ampm = no_year.groups()
        else:
            month_name = None
    else:
        day, month_name, hour, minute, ampm = no_year.groups()

    if month_name is not None:
        month = MONTH_NAMES.get(month_name)
        if month is not None:
            hour_int = int(hour)
            if ampm == "pm" and hour_int != 12:
                hour_int += 12
            elif ampm == "am" and hour_int == 12:
                hour_int = 0
            try:
                candidate = now_local.replace(
                    month=month,
                    day=int(day),
                    hour=hour_int,
                    minute=int(minute),
                    second=0,
                    microsecond=0,
                )
                if candidate > now_local:
                    candidate = candidate.replace(year=candidate.year - 1)
                return candidate
            except ValueError:
                pass

    return None


def _parse_lastfm_markdown_row(line, now_local):
    cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
    timestamps = [
        _parse_scrobble_time(cell, now_local)
        for cell in cells
    ]
    timestamp = next(
        (value for value in timestamps if value is not None),
        None
    )
    if timestamp is None:
        return None

    track = None
    artist = None
    artist_slug = None
    album = None
    for cell in cells:
        for label, href in _MARKDOWN_LINK_RE.findall(cell):
            path_parts = [
                unquote_plus(part)
                for part in urlsplit(href).path.split("/")
                if part
            ]
            if not path_parts or path_parts[0] != "music":
                continue

            artist_parts = path_parts[1:]
            if "_" in artist_parts:
                marker_index = artist_parts.index("_")
                if label:
                    track = label
                artist_slug = "/".join(artist_parts[:marker_index])
            elif artist_parts:
                artist = label or artist_parts[0]
                if len(artist_parts) > 1:
                    album = "/".join(artist_parts[1:])

    artist = artist or artist_slug
    if track and artist:
        return track, artist, album, timestamp
    return None


def parse_custom_scrobbles(text, now=None):
    now_local = (now or datetime.now().astimezone()).astimezone()

    parsed_tracks = []
    seen_relative = {}

    def parse_time_with_dedup(value):
        ts = _parse_scrobble_time(value, now_local)
        if ts is None:
            return None
        stripped = value.strip().strip("[]()").casefold()
        is_relative = bool(_RELATIVE_RE.fullmatch(stripped)) or stripped in {
            "now", "just now",
            "less than a minute ago", "a few seconds ago",
        }
        if not is_relative:
            return ts
        count = seen_relative.get(stripped, 0)
        seen_relative[stripped] = count + 1
        if count:
            ts = ts - timedelta(minutes=count)
        return ts

    def make_track(fields, timestamp, prefer_last_fields=False,
                   fields_are_numbered=False):
        values = [
            field.strip()
            for field in fields
            if field.strip().casefold() not in {
                "track", "track name", "title", "name", "artist", "album",
                "date", "played at", "love this track", "buy", "more",
                "play track"
            }
        ]
        if values:
            values[0] = NUMBERED_PREFIX_RE.sub("", values[0])
        album = ""
        if prefer_last_fields:
            if len(values) >= 3:
                album, title, artist = values[-3:]
            elif len(values) == 2:
                title, artist = values
            else:
                title = artist = ""
        elif fields_are_numbered:
            if len(values) >= 3:
                artist, title, album = values[:3]
            elif len(values) == 2:
                artist, title = values
            else:
                title = artist = ""
        elif len(values) >= 2:
            title, artist = values[:2]
            if len(values) >= 3:
                album = values[2]
        else:
            title = artist = ""
        if len(values) < 2:
            raise ValueError(
                "Each scrobble needs a track title, artist, and timestamp."
            )

        utc_timestamp = int(timestamp.timestamp())
        local_time = timestamp.astimezone()
        track = {
            "artist": {"#text": artist},
            "name": title,
            "date": {
                "uts": str(utc_timestamp),
                "#text": (
                    f"{local_time.day:02d} "
                    f"{LASTFM_MONTH_ABBREVIATIONS[local_time.month - 1]} "
                    f"{local_time.year}, {local_time:%H:%M}"
                ),
            }
        }
        if album:
            track["album"] = {"#text": album}
        parsed_tracks.append(track)

    block = []

    def flush_block():
        nonlocal block
        if not block:
            return

        timestamp = None
        fields = []
        for value in block:
            parsed_time = parse_time_with_dedup(value)
            if parsed_time is not None:
                timestamp = parsed_time
            else:
                fields.append(value)
        if timestamp is not None:
            make_track(
                fields,
                timestamp,
                prefer_last_fields=plain_lastfm_text
            )
        block = []

    plain_lastfm_text = any(
        line.strip().casefold() in {
            "love this track", "buy", "more", "play track"
        }
        for line in text.splitlines()
    )

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        markdown_row = _parse_lastfm_markdown_row(line, now_local)
        if markdown_row is not None:
            flush_block()
            title, artist, album, timestamp = markdown_row
            track_fields = [title, artist]
            if album:
                track_fields = [album, title, artist]
            make_track(
                track_fields,
                timestamp,
                prefer_last_fields=bool(album)
            )
            continue
        row_fields = re.split(r"\t+|\s*\|\s*", line)
        if len(row_fields) > 1:
            row_times = [
                (index, parse_time_with_dedup(field))
                for index, field in enumerate(row_fields)
            ]
            timestamp_fields = [
                (index, timestamp)
                for index, timestamp in row_times
                if timestamp is not None
            ]
            if timestamp_fields:
                flush_block()
                time_index, timestamp = timestamp_fields[-1]
                make_track(
                    row_fields[:time_index] + row_fields[time_index + 1:],
                    timestamp,
                    fields_are_numbered=bool(NUMBERED_PREFIX_RE.match(line))
                )
                continue

        if _parse_scrobble_time(line, now_local) is not None:
            if any(
                _parse_scrobble_time(value, now_local) is not None
                for value in block
            ):
                flush_block()
            block.append(line)
            if len(block) > 1 and not any(
                _parse_scrobble_time(value, now_local) is not None
                for value in block[:-1]
            ):
                flush_block()
            continue


        block.append(line)

    flush_block()
    if not parsed_tracks:
        raise ValueError(
            "No scrobbles found. Include each track's title, artist, and "
            "a supported timestamp."
        )
    return parsed_tracks


def normalize_pasted_text(text, now=None, album_lookup=None):
    """Parse pasted Last.fm text and re-render it in a readable form.

    Each scrobble becomes ``N) Artist | Title | Album | <local time>`` sorted
    by time (newest first). Relative timestamps are resolved to absolute local
    times. The output can be pasted back into the manual input: the leading
    ``N)`` is ignored by the parser.

    ``album_lookup`` (optional) maps ``(artist_key, title_key)`` to an album
    name. It only fills in albums missing from the pasted text; an album
    already present is never replaced.
    """
    tracks = parse_custom_scrobbles(text, now=now)
    rows = []
    for track in tracks:
        artist = _text_field(track.get("artist"))
        album = _text_field(track.get("album"))
        title = track.get("name", "") or ""
        uts = int(track["date"]["uts"])
        if not album and album_lookup:
            album = album_lookup.get((normalize(artist), normalize(title)))
        rows.append((uts, title, artist, album))
    rows.sort(key=lambda row: row[0], reverse=True)
    lines = []
    for number, (uts, title, artist, album) in enumerate(rows, start=1):
        local_time = datetime.fromtimestamp(uts).astimezone().strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        fields = [artist, title]
        if album:
            fields.append(album)
        fields.append(local_time)
        lines.append(f"{number}) " + " | ".join(fields))
    return "\n".join(lines)


def _text_field(value):
    if isinstance(value, dict):
        return value.get("#text", "") or ""
    if isinstance(value, str):
        return value
    return ""


def normalize(text):

    if not text:
        return ""

    text = unicodedata.normalize("NFKD", str(text))

    text = text.lower()

    # apostrophe variants
    text = (
        text
        .replace("'", "")
        .replace("’", "")
        .replace("‘", "")
        .replace("`", "")
        .replace("´", "")
    )

    # quote variants
    text = (
        text
        .replace('"', "")
        .replace("“", "")
        .replace("”", "")
    )

    # normalize ampersands
    text = text.replace("&", " and ")

    # normalize separators
    text = (
        text
        .replace("/", " ")
        .replace("\\", " ")
        .replace("-", " ")
        .replace("_", " ")
        .replace(":", " ")
    )

    # keep only letters and digits
    text = _NON_WORD_RE.sub("", text)

    return text


def parse_library_line(line):
    """Split a foobar2000 library export line.

    Returns ``(path, artist, album, title, date)`` where ``date`` is empty
    for 4-field rows, or ``None`` when the line is malformed.
    """
    parts = line.rstrip("\r\n").split("|")
    if len(parts) == 4:
        path, artist, album, title = parts
        return path, artist, album, title, ""
    if len(parts) == 5:
        path, artist, album, title, date = parts
        return path, artist, album, title, date
    return None


def make_key(
    artist_name,
    album_name,
    track_title
):
    return "|".join([
        normalize(artist_name),
        normalize(album_name),
        normalize(track_title)
    ])


def make_track_key(artist_name, track_title):
    """Album-agnostic track identity: artist + title only."""
    return "|".join([
        normalize(artist_name),
        normalize(track_title)
    ])

def unix_to_filetime(unix_ts):
    return str((int(unix_ts) + 11644473600) * 10000000)


def unix_to_friendly(unix_ts):
    """Format a unix timestamp as local time for display."""
    return datetime.fromtimestamp(
        int(unix_ts)
    ).strftime("%Y-%m-%d %H:%M:%S")


def filetime_to_friendly(filetime):
    """Convert a Windows FILETIME string to local time for display."""
    if not filetime:
        return "none"
    try:
        unix_ts = (int(filetime) // 10000000) - 11644473600
    except (TypeError, ValueError):
        return str(filetime)
    return unix_to_friendly(unix_ts)


def convert(
    base_dir=None,
    progress_callback=None,
    db_path=None,
    library_path=None,
    playback_path=None
):
    from logic.scrobble_db import (
        SCROBBLE_DB,
        get_latest_scrobble,
        load_stats,
    )

    def log(*values):
        if progress_callback is None:
            print(*values)
        else:
            progress_callback(" ".join(str(value) for value in values))

    base_dir = Path(base_dir) if base_dir is not None else Path.cwd()

    db_path = Path(db_path) if db_path else base_dir / SCROBBLE_DB
    library_path = Path(library_path) if library_path else base_dir / LIBRARY_TXT
    playback_path = Path(playback_path) if playback_path else base_dir / PLAYBACK_XML
    output_path = playback_path.parent / OUTPUT_XML
    log_path = make_log_path("playback_statistics_log")

    log("Loading scrobble database...")
    stats = load_stats(db_path)
    log("Unique tracks:", len(stats))
    log("Loading library...")

    library_entries = []
    with library_path.open("r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            parsed = parse_library_line(line)
            if parsed is None:
                continue
            path, artist, album, title, date = parsed
            year_match = _LIBRARY_YEAR_RE.search(date)
            year = year_match.group(1) if year_match else ""
            library_entries.append((path, artist, album, title, year))

    library = {}
    unmatched_library_tracks = []
    for path, artist, album, title, year in library_entries:
        key = make_track_key(artist, title)
        track_stats = stats.get(key)

        library[path] = {
            "stats": track_stats,
            "artist": artist,
            "album": album,
            "title": title,
            "year": year,
        }

        if track_stats is None:
            unmatched_library_tracks.append(
                f"{artist} | {album} | {title}"
            )

    log("Reading XML...")

    with playback_path.open("r", encoding="utf-8", errors="ignore") as f:
        xml = f.read()

    matches = _XML_ENTRY_RE.findall(xml)

    log("XML entries found:", len(matches))
    updated = 0
    count_changes = []
    timestamp_changes = []

    def patch_entry(match):
        nonlocal updated

        full = match.group(0)
        entry_attrs = match.group(1)
        path = unescape(match.group(2))

        if path not in library:
            if updated < 20:
                log("MISS XML PATH:", path)
            return full

        info = library[path]

        track_stats = info["stats"]
        if not track_stats:
            return full
        if track_stats["first"] is None or track_stats["last"] is None:
            return full

        count = str(track_stats["count"])
        count_attribute = _XML_COUNT_RE.search(entry_attrs)
        old_count = count_attribute.group(1) if count_attribute else "0"
        try:
            old_count_value = int(old_count)
        except ValueError:
            old_count_value = None

        first_ft = unix_to_filetime(track_stats["first"])
        last_ft = unix_to_filetime(track_stats["last"])
        first_friendly = unix_to_friendly(track_stats["first"])
        last_friendly = unix_to_friendly(track_stats["last"])

        old_first_match = _XML_FIRST_RE.search(entry_attrs)
        old_last_match = _XML_LAST_RE.search(entry_attrs)
        old_first_ft = old_first_match.group(1) if old_first_match else None
        old_last_ft = old_last_match.group(1) if old_last_match else None

        count_differs = old_count_value != track_stats["count"]
        first_differs = old_first_ft != first_ft
        last_differs = old_last_ft != last_ft

        if count_differs or first_differs or last_differs:
            updated += 1
            track_name = (
                f"{info['artist'] or 'Unknown artist'} - "
                f"{info['title'] or 'Unknown title'}"
            )
            release = " - ".join(
                value for value in (info["year"], info["album"]) if value
            )
            if release:
                track_name += f" ({release})"
            if count_differs:
                count_changes.append(
                    f"{len(count_changes) + 1} - {track_name} "
                    f"was {old_count or '0'}, now {count}"
                )
            if first_differs or last_differs:
                played_parts = []
                if first_differs:
                    played_parts.append(
                        f"FirstPlayed "
                        f"{filetime_to_friendly(old_first_ft)} -> "
                        f"{first_friendly}"
                    )
                if last_differs:
                    played_parts.append(
                        f"LastPlayed "
                        f"{filetime_to_friendly(old_last_ft)} -> "
                        f"{last_friendly}"
                    )
                timestamp_changes.append(
                    f"{len(timestamp_changes) + 1} - {track_name}: "
                    + ", ".join(played_parts)
                )

        if count_attribute:
            entry_attrs = _XML_COUNT_SUB_RE.sub(
                f'Count="{count}"',
                entry_attrs
            )
        else:
            entry_attrs += f' Count="{count}"'

        if "FirstPlayed=" in entry_attrs:
            entry_attrs = _XML_FIRST_SUB_RE.sub(
                f'FirstPlayed="{first_ft}"',
                entry_attrs
            )
            entry_attrs = _XML_FIRST_FRIENDLY_SUB_RE.sub(
                f'FirstPlayedFriendly="{first_friendly}"',
                entry_attrs
            )
        else:
            entry_attrs += (
                f' FirstPlayed="{first_ft}"'
                f' FirstPlayedFriendly="{first_friendly}"'
            )

        if "LastPlayed=" in entry_attrs:
            entry_attrs = _XML_LAST_SUB_RE.sub(
                f'LastPlayed="{last_ft}"',
                entry_attrs
            )
            entry_attrs = _XML_LAST_FRIENDLY_SUB_RE.sub(
                f'LastPlayedFriendly="{last_friendly}"',
                entry_attrs
            )
        else:
            entry_attrs += (
                f' LastPlayed="{last_ft}"'
                f' LastPlayedFriendly="{last_friendly}"'
            )

        return f'<Entry {entry_attrs}><Item Path="{match.group(2)}"></Item>'

    xml = _XML_ENTRY_RE.sub(patch_entry, xml)

    operation = record_operation("Convert", files=(output_path,))
    with output_path.open("w", encoding="utf-8", newline="") as f:
        f.write(xml)
    if updated == 0 and not count_changes and not timestamp_changes:
        discard_operation(operation)

    changes_section = [
        (
            "Play count changes compared with "
            f"{playback_path.name}:"
        ),
        "",
    ]
    changes_section.extend(
        count_changes or ["No play count changes found."]
    )

    timestamp_changes_section = [
        (
            "Played-time changes compared with "
            f"{playback_path.name}:"
        ),
        "",
    ]
    timestamp_changes_section.extend(
        timestamp_changes or ["No played-time changes found."]
    )

    unmatched_section = [
        "Unmatched library tracks:",
        "",
    ]
    unmatched_section.extend(
        unmatched_library_tracks or ["No unmatched library tracks."]
    )

    latest_section = ["Latest scrobble (chronological):", ""]
    latest_scrobble = get_latest_scrobble(db_path)
    if latest_scrobble is None:
        latest_section.append("No dated scrobbles found.")
    else:
        latest_track = " - ".join(
            value for value in (
                latest_scrobble["artist"],
                latest_scrobble["title"],
            ) if value
        )
        if latest_scrobble["album"]:
            latest_track += f" ({latest_scrobble['album']})"
        latest_section.append(
            f"{latest_track} at "
            f"{unix_to_friendly(latest_scrobble['uts'])}"
        )

    log_sections = (
        latest_section,
        changes_section,
        timestamp_changes_section,
        unmatched_section,
    )
    log_path = write_log(
        log_path,
        "Last.fm playback statistics log",
        log_sections,
    )

    for section in (changes_section, latest_section):
        for line in section:
            log(line)

    log("Updated:", updated)
    log("No scrobbles found:", len(unmatched_library_tracks))
    log("Created:", OUTPUT_XML)
    log("Created log:", log_path.name)

    return {
        "updated": updated,
        "unmatched": len(unmatched_library_tracks),
        "output": str(output_path),
        "changes": len(count_changes),
        "timestamp_changes": len(timestamp_changes),
        "log": str(log_path),
    }


if __name__ == "__main__":
    convert()

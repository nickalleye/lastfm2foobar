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
import json
import re
import unicodedata
from html import unescape
from collections import defaultdict
from datetime import datetime, timedelta, UTC
from pathlib import Path
from urllib.parse import unquote_plus, urlsplit

LASTFM_JSON = "lastfm.json"
LIBRARY_TXT = "library.txt"
PLAYBACK_XML = "playback_statistics.xml"
OUTPUT_XML = "playback_statistics_import.xml"
LASTFM_MONTH_ABBREVIATIONS = (
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"
)


def _parse_scrobble_time(value, now_local):
    value = value.strip().strip("[]()")
    folded = value.casefold()

    if folded in {"now", "just now"}:
        return now_local

    if folded in {"less than a minute ago", "a few seconds ago"}:
        return now_local

    relative = re.fullmatch(
        r"(a|an|\d+)\s+(seconds?|minutes?|hours?|days?)\s+ago",
        folded
    )
    if relative:
        amount = 1 if relative.group(1) in {"a", "an"} else int(relative.group(1))
        unit = relative.group(2).rstrip("s")
        return now_local - timedelta(**{unit + "s": amount})

    relative_day = re.fullmatch(
        r"(today|yesterday)(?:\s+at\s+|,\s*)(\d{1,2}):(\d{2})",
        folded
    )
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

    iso_value = value.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(iso_value)
        return parsed if parsed.tzinfo else parsed.astimezone()
    except ValueError:
        pass

    numeric_formats = (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%d.%m.%Y %H:%M",
        "%d/%m/%Y %H:%M",
        "%m/%d/%Y %H:%M",
    )
    for date_format in numeric_formats:
        try:
            return datetime.strptime(value, date_format).astimezone()
        except ValueError:
            continue

    month_names = {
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
    month_first = re.fullmatch(
        r"([a-z]+)\s+(\d{1,2}),?\s+(\d{4}),?\s+(\d{1,2}):(\d{2})",
        folded
    )
    day_first = re.fullmatch(
        r"(\d{1,2})\s+([a-z]+)\s+(\d{4}),?\s+(\d{1,2}):(\d{2})",
        folded
    )
    if month_first:
        month_name, day, year, hour, minute = month_first.groups()
        month = month_names.get(month_name)
    elif day_first:
        day, month_name, year, hour, minute = day_first.groups()
        month = month_names.get(month_name)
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
    month_names_short = {
        "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
        "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10,
        "nov": 11, "dec": 12,
        "january": 1, "february": 2, "march": 3, "april": 4,
        "june": 6, "july": 7, "august": 8, "september": 9,
        "october": 10, "november": 11, "december": 12,
    }
    no_year = re.fullmatch(
        r"(\d{1,2})\s+([a-z]+),?\s+(\d{1,2}):(\d{2})\s*(am|pm)?",
        folded
    )
    if no_year is None:
        no_year = re.fullmatch(
            r"([a-z]+)\s+(\d{1,2}),?\s+(\d{1,2}):(\d{2})\s*(am|pm)?",
            folded
        )
        if no_year is not None:
            month_name, day, hour, minute, ampm = no_year.groups()
        else:
            month_name = None
    else:
        day, month_name, hour, minute, ampm = no_year.groups()

    if month_name is not None:
        month = month_names_short.get(month_name)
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
    link_pattern = re.compile(
        r'\[([^\]]*)\]\((https?://[^\s)]+)(?:\s+"[^"]*")?\)'
    )
    for cell in cells:
        for label, href in link_pattern.findall(cell):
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
        is_relative = bool(re.fullmatch(
            r"(a|an|\d+)\s+(seconds?|minutes?|hours?|days?)\s+ago",
            stripped
        )) or stripped in {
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

    def make_track(fields, timestamp, prefer_last_fields=False):
        values = [
            field.strip()
            for field in fields
            if field.strip().casefold() not in {
                "track", "track name", "title", "name", "artist", "album",
                "date", "played at", "love this track", "buy", "more",
                "play track"
            }
        ]
        album = ""
        if prefer_last_fields:
            if len(values) >= 3:
                album, title, artist = values[-3:]
            elif len(values) == 2:
                title, artist = values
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
        row_times = [
            (index, parse_time_with_dedup(field))
            for index, field in enumerate(row_fields)
        ]
        timestamp_fields = [
            (index, timestamp)
            for index, timestamp in row_times
            if timestamp is not None
        ]
        if len(row_fields) > 1 and timestamp_fields:
            flush_block()
            time_index, timestamp = timestamp_fields[-1]
            make_track(
                row_fields[:time_index] + row_fields[time_index + 1:],
                timestamp
            )
            continue

        timestamp = parse_time_with_dedup(line)
        if timestamp is not None:
            if any(parse_time_with_dedup(value) for value in block):
                flush_block()
            block.append(line)
            if len(block) > 1 and not any(
                parse_time_with_dedup(value)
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


def append_custom_scrobbles(input_path, output_path, text, now=None):
    input_path = Path(input_path)
    output_path = Path(output_path)
    # if input_path.resolve() == output_path.resolve():
    #    raise ValueError("Choose a different output file to keep the original.")

    tracks = parse_custom_scrobbles(text, now=now)
    with input_path.open("r", encoding="utf-8", newline="") as source:
        source_text = source.read()
    data = json.loads(source_text)

    if not isinstance(data, list):
        raise ValueError("Expected the cleaned JSON to contain a list.")

    destination_group = next(
        (
            group for group in data
            if isinstance(group, dict) and isinstance(group.get("track"), list)
        ),
        None
    )
    if destination_group is None:
        raise ValueError("The JSON does not contain a Last.fm track list.")

    destination_group["track"][:0] = tracks
    with output_path.open("w", encoding="utf-8", newline="") as destination:
        indentations = [
            line[:len(line) - len(line.lstrip(" \t"))]
            for line in source_text.splitlines()
            if line.strip() and line[:1].isspace()
        ]
        indent = min(indentations, key=len) if indentations else None
        line_ending = "\r\n" if "\r\n" in source_text else "\n"
        output_text = json.dumps(data, ensure_ascii=False, indent=indent)
        if line_ending != "\n":
            output_text = output_text.replace("\n", line_ending)
        destination.write(output_text + line_ending)

    return len(tracks)


def clean_lastfm_json(input_path, output_path, progress_callback=None):
    input_path = Path(input_path)
    output_path = Path(output_path)

    if input_path.resolve() == output_path.resolve():
        raise ValueError("Choose a different output file to keep the original.")

    if progress_callback is not None:
        progress_callback("Loading Last.fm JSON...")
    with input_path.open("r", encoding="utf-8") as source:
        data = json.load(source)

    if not isinstance(data, list):
        raise ValueError("Expected the Last.fm export to contain a list.")

    track_groups = [
        group["track"]
        for group in data
        if isinstance(group, dict) and isinstance(group.get("track"), list)
    ]
    total_tracks = sum(len(tracks) for tracks in track_groups)
    clean_tracks = []
    processed_tracks = 0
    if progress_callback is not None:
        progress_callback(f"Cleaning tracks: 0 / {total_tracks:,}")
    for tracks in track_groups:
        for track in tracks:
            processed_tracks += 1
            if isinstance(track, dict):
                clean_track = {}
                for field in ("artist", "album"):
                    value = track.get(field)
                    if isinstance(value, dict) and "#text" in value:
                        clean_track[field] = {"#text": value["#text"]}
                    elif isinstance(value, str):
                        clean_track[field] = {"#text": value}

                if "name" in track:
                    clean_track["name"] = track["name"]

                date = track.get("date")
                if isinstance(date, dict):
                    clean_date = {}
                    if "uts" in date:
                        try:
                            uts = int(date["uts"])
                            local_time = datetime.fromtimestamp(uts)
                            clean_date["uts"] = str(uts)
                            clean_date["#text"] = (
                                f"{local_time.day:02d} "
                                f"{LASTFM_MONTH_ABBREVIATIONS[local_time.month - 1]} "
                                f"{local_time.year}, {local_time:%H:%M}"
                            )
                        except (ValueError, TypeError, OSError):
                            # fallback: keep original if uts is invalid
                            if "#text" in date:
                                clean_date["#text"] = date["#text"]
                    elif "#text" in date:
                        clean_date["#text"] = date["#text"]
                    if clean_date:
                        clean_track["date"] = clean_date

                clean_tracks.append(clean_track)

            if (
                progress_callback is not None
                and (
                    processed_tracks % 1000 == 0
                    or processed_tracks == total_tracks
                )
            ):
                progress_callback(
                    f"Cleaning tracks: "
                    f"{processed_tracks:,} / {total_tracks:,}"
                )

    if progress_callback is not None:
        progress_callback("Saving cleaned JSON...")
    with output_path.open("w", encoding="utf-8", newline="") as destination:
        json.dump(
            [{"track": clean_tracks}],
            destination,
            ensure_ascii=False,
            indent=2
        )
        destination.write("\n")

    return len(clean_tracks)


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
    text = re.sub(r"[^\w]", "", text, flags=re.UNICODE)

    return text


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

def unix_to_filetime(unix_ts):
    return str((int(unix_ts) + 11644473600) * 10000000)


def unix_to_friendly(unix_ts):
    return datetime.fromtimestamp(
        int(unix_ts),
        UTC
    ).strftime("%Y-%m-%d %H:%M:%S")


def convert(
    base_dir=None,
    progress_callback=None,
    lastfm_path=None,
    library_path=None,
    playback_path=None
):
    def log(*values):
        if progress_callback is None:
            print(*values)
        else:
            progress_callback(" ".join(str(value) for value in values))

    base_dir = Path(base_dir) if base_dir is not None else Path.cwd()

    lastfm_path = Path(lastfm_path) if lastfm_path else base_dir / LASTFM_JSON
    library_path = Path(library_path) if library_path else base_dir / LIBRARY_TXT
    playback_path = Path(playback_path) if playback_path else base_dir / PLAYBACK_XML
    output_path = playback_path.parent / OUTPUT_XML
    log_timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = playback_path.parent / (
        f"playback_statistics_log_{log_timestamp}.txt"
    )

    log("Loading Last.fm JSON...")

    with lastfm_path.open("r", encoding="utf-8") as f:
        data = json.load(f)

    all_tracks = []

    for obj in data:
        if isinstance(obj, dict) and "track" in obj:
            all_tracks.extend(obj["track"])

    log("Total scrobbles:", len(all_tracks))

    stats = defaultdict(lambda: {
        "count": 0,
        "first": None,
        "last": None,
    })

    processed_scrobbles = 0
    latest_scrobble = None

    for track in all_tracks:
        try:
            if track.get("@attr", {}).get("nowplaying") == "true":
                continue

            if "date" not in track:
                continue

            artist = track.get("artist", {}).get("#text", "")
            album = track.get("album", {}).get("#text", "")
            title = track.get("name", "")

            processed_scrobbles += 1

            if processed_scrobbles % 1000 == 0:
                percent = round(
                    processed_scrobbles / len(all_tracks) * 100,
                    1
                )

                log(
                    f"[{percent}%] "
                    f"{processed_scrobbles:,} / {len(all_tracks):,} "
                    f"- {artist} - {title}"
                )

            uts = int(track["date"]["uts"])
            if (
                latest_scrobble is None
                or uts > latest_scrobble["timestamp"]
            ):
                latest_scrobble = {
                    "timestamp": uts,
                    "artist": artist,
                    "album": album,
                    "title": title,
                }
            key = make_key(artist, album, title)
            stats[key]["count"] += 1

            if stats[key]["first"] is None:
                stats[key]["first"] = uts
            else:
                stats[key]["first"] = min(stats[key]["first"], uts)

            if stats[key]["last"] is None:
                stats[key]["last"] = uts
            else:
                stats[key]["last"] = max(stats[key]["last"], uts)

        except (KeyError, TypeError, ValueError):
            continue

    log(
        f"[100.0%] "
        f"{len(all_tracks):,} / {len(all_tracks):,} "
        "- Finished processing Last.fm history"
    )
    log("Unique tracks:", len(stats))
    log("Loading library...")

    library_entries = []
    library_albums_by_track = defaultdict(set)
    with library_path.open("r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            parts = line.rstrip().split("|")

            if len(parts) == 4:
                path, artist, album, title = parts
                year = ""
            elif len(parts) == 5:
                path, artist, album, title, date = parts
                year_match = re.search(r"(?<!\d)(\d{4})(?!\d)", date)
                year = year_match.group(1) if year_match else ""
            else:
                continue

            library_entries.append((path, artist, album, title, year))
            if album:
                artist_title_key = (
                    normalize(artist),
                    normalize(title)
                )
                library_albums_by_track[artist_title_key].add(
                    normalize(album)
                )

    library = {}
    unmatched_library_tracks = []
    for path, artist, album, title, year in library_entries:
        key = make_key(artist, album, title)
        track_stats = stats.get(key)
        albumless_stats = stats.get(make_key(artist, "", title))
        artist_title_key = (normalize(artist), normalize(title))
        if (
            albumless_stats
            and len(library_albums_by_track[artist_title_key]) == 1
        ):
            if track_stats:
                track_stats = {
                    "count": track_stats["count"] + albumless_stats["count"],
                    "first": min(track_stats["first"], albumless_stats["first"]),
                    "last": max(track_stats["last"], albumless_stats["last"]),
                }
            else:
                track_stats = albumless_stats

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

    matches = re.findall(
        r'<Entry\s+(.*?)>\s*<Item Path="([^"]+)"></Item>',
        xml,
        flags=re.DOTALL
    )

    log("XML entries found:", len(matches))
    updated = 0
    count_changes = []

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

        count = str(track_stats["count"])
        count_attribute = re.search(r'\bCount="([^"]*)"', entry_attrs)
        old_count = count_attribute.group(1) if count_attribute else "0"
        try:
            old_count_value = int(old_count)
        except ValueError:
            old_count_value = None

        if old_count_value != track_stats["count"]:
            track_name = (
                f"{info['artist'] or 'Unknown artist'} - "
                f"{info['title'] or 'Unknown title'}"
            )
            release = " - ".join(
                value for value in (info["year"], info["album"]) if value
            )
            if release:
                track_name += f" ({release})"
            count_changes.append(
                f"{len(count_changes) + 1} - {track_name} "
                f"was {old_count or '0'}, now {count}"
            )

        if count_attribute:
            entry_attrs = re.sub(
                r'Count="[^"]*"',
                f'Count="{count}"',
                entry_attrs
            )
        else:
            entry_attrs += f' Count="{count}"'

        first_ft = unix_to_filetime(track_stats["first"])
        last_ft = unix_to_filetime(track_stats["last"])
        first_friendly = unix_to_friendly(track_stats["first"])
        last_friendly = unix_to_friendly(track_stats["last"])

        if "FirstPlayed=" in entry_attrs:
            entry_attrs = re.sub(
                r'FirstPlayed="[^"]*"',
                f'FirstPlayed="{first_ft}"',
                entry_attrs
            )
            entry_attrs = re.sub(
                r'FirstPlayedFriendly="[^"]*"',
                f'FirstPlayedFriendly="{first_friendly}"',
                entry_attrs
            )
        else:
            entry_attrs += (
                f' FirstPlayed="{first_ft}"'
                f' FirstPlayedFriendly="{first_friendly}"'
            )

        if "LastPlayed=" in entry_attrs:
            entry_attrs = re.sub(
                r'LastPlayed="[^"]*"',
                f'LastPlayed="{last_ft}"',
                entry_attrs
            )
            entry_attrs = re.sub(
                r'LastPlayedFriendly="[^"]*"',
                f'LastPlayedFriendly="{last_friendly}"',
                entry_attrs
            )
        else:
            entry_attrs += (
                f' LastPlayed="{last_ft}"'
                f' LastPlayedFriendly="{last_friendly}"'
            )

        updated += 1
        return f'<Entry {entry_attrs}><Item Path="{match.group(2)}"></Item>'

    xml = re.sub(
        r'<Entry\s+(.*?)>\s*<Item Path="([^"]+)"></Item>',
        patch_entry,
        xml,
        flags=re.DOTALL
    )

    with output_path.open("w", encoding="utf-8", newline="") as f:
        f.write(xml)

    changes_section = [
        "Play count changes compared with "
        f"{playback_path.name}:",
        "",
    ]
    changes_section.extend(
        count_changes or ["No play count changes found."]
    )

    unmatched_section = [
        "Unmatched library tracks:",
        "",
    ]
    unmatched_section.extend(
        unmatched_library_tracks or ["No unmatched library tracks."]
    )

    latest_section = ["Latest scrobble (chronological):", ""]
    latest_track_info = next(
        (
            t for t in all_tracks
            if isinstance(t, dict)
            and t.get("date")
            and t.get("name")
        ),
        None
    )
    if latest_track_info is None:
        latest_section.append("No dated scrobbles found.")
    else:
        artist = latest_track_info.get("artist", {}).get("#text", "")
        title = latest_track_info.get("name", "")
        album = latest_track_info.get("album", {}).get("#text", "")
        date_text = latest_track_info["date"].get("#text", "")
        latest_track = " - ".join(
            value for value in (artist, title) if value
        )
        if album:
            latest_track += f" ({album})"
        latest_section.append(f"{latest_track} at {date_text}")

    separator = "=" * 72
    log_sections = (
        latest_section,
        changes_section,
        unmatched_section,
    )
    with log_path.open("w", encoding="utf-8", newline="") as f:
        f.write(
            f"Last.fm playback statistics log - "
            f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
        )
        for index, section in enumerate(log_sections):
            if index:
                f.write(f"\n{separator}\n\n")
            f.write("\n".join(section) + "\n")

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
        "log": str(log_path),
    }


if __name__ == "__main__":
    convert()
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
from datetime import datetime, UTC
from pathlib import Path

LASTFM_JSON = "lastfm.json"
LIBRARY_TXT = "library.txt"
PLAYBACK_XML = "playback_statistics.xml"
OUTPUT_XML = "playback_statistics_import.xml"


def clean_lastfm_json(input_path, output_path):
    input_path = Path(input_path)
    output_path = Path(output_path)

    if input_path.resolve() == output_path.resolve():
        raise ValueError("Choose a different output file to keep the original.")

    with input_path.open("r", encoding="utf-8") as source:
        data = json.load(source)

    if not isinstance(data, list):
        raise ValueError("Expected the Last.fm export to contain a list.")

    clean_tracks = []
    for group in data:
        if not isinstance(group, dict):
            continue

        tracks = group.get("track")
        if not isinstance(tracks, list):
            continue

        for track in tracks:
            if not isinstance(track, dict):
                continue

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
                clean_date = {
                    field: date[field]
                    for field in ("uts", "#text")
                    if field in date
                }
                if clean_date:
                    clean_track["date"] = clean_date

            clean_tracks.append(clean_track)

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
    text = re.sub(r"[^a-z0-9а-яё]", "", text)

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
    unmatched_path = playback_path.parent / "unmatched.txt"
    changes_log_path = playback_path.parent / "playback_statistics_changes.txt"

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

    library = {}
    unmatched_library_tracks = []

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

            key = make_key(artist, album, title)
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

    with unmatched_path.open("w", encoding="utf-8") as f:
        for item in unmatched_library_tracks:
            f.write(item + "\n")

    with changes_log_path.open("w", encoding="utf-8") as f:
        f.write(
            "Play count changes compared with "
            f"{playback_path.name}:\n\n"
        )
        if count_changes:
            f.write("\n".join(count_changes) + "\n")
        else:
            f.write("No play count changes found.\n")

    log("Updated:", updated)
    log("No scrobbles found:", len(unmatched_library_tracks))
    log("Created:", OUTPUT_XML)
    log("Created: unmatched.txt")
    log("Created:", changes_log_path.name)

    return {
        "updated": updated,
        "unmatched": len(unmatched_library_tracks),
        "output": str(output_path),
        "changes": len(count_changes),
        "changes_log": str(changes_log_path),
    }


if __name__ == "__main__":
    convert()
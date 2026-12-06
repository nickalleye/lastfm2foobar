import json
import re
from collections import defaultdict
from datetime import datetime

LASTFM_JSON = "lastfm.json"
LIBRARY_TXT = "library.txt"
PLAYBACK_XML = "playback_statistics.xml"
OUTPUT_XML = "playback_statistics_import.xml"


def normalize(text):
    if not text:
        return ""

    text = str(text).lower()
    text = text.replace("&", "and")

    text = re.sub(r"[\\/,\.\-\_\(\)\[\]\{\}:;!?\']", "", text)
    text = "".join(text.split())

    return text


def make_key(artist, album, title):
    return "|".join([
        normalize(artist),
        normalize(album),
        normalize(title)
    ])


def unix_to_filetime(unix_ts):
    return str((int(unix_ts) + 11644473600) * 10000000)


def unix_to_friendly(unix_ts):
    return datetime.utcfromtimestamp(
        int(unix_ts)
    ).strftime("%Y-%m-%d %H:%M:%S")


print("Loading Last.fm JSON...")

with open(LASTFM_JSON, "r", encoding="utf-8") as f:
    data = json.load(f)

all_tracks = []

for obj in data:
    if isinstance(obj, dict) and "track" in obj:
        all_tracks.extend(obj["track"])

print("Total scrobbles:", len(all_tracks))

stats = defaultdict(lambda: {
    "count": 0,
    "first": None,
    "last": None,
})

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

        if stats[key]["first"] is None:
            stats[key]["first"] = uts
        else:
            stats[key]["first"] = min(stats[key]["first"], uts)

        if stats[key]["last"] is None:
            stats[key]["last"] = uts
        else:
            stats[key]["last"] = max(stats[key]["last"], uts)

    except Exception:
        pass

print("Unique tracks:", len(stats))

print("Loading library...")

library = {}

with open(LIBRARY_TXT, "r", encoding="utf-8", errors="ignore") as f:

    for line in f:

        parts = line.rstrip().split("|")

        if len(parts) != 4:
            continue

        path, artist, album, title = parts

        key = make_key(artist, album, title)

        library[path] = stats.get(key)

print("Reading XML...")

with open(PLAYBACK_XML, "r", encoding="utf-8", errors="ignore") as f:
    xml = f.read()

updated = 0


def patch_entry(match):

    global updated

    full = match.group(0)
    entry_attrs = match.group(1)
    path = match.group(2)

    if path not in library:
        return full

    info = library[path]

    if not info:
        return full

    count = str(info["count"])

    first_ft = unix_to_filetime(info["first"])
    last_ft = unix_to_filetime(info["last"])

    first_friendly = unix_to_friendly(info["first"])
    last_friendly = unix_to_friendly(info["last"])

    entry_attrs = re.sub(
        r'Count="[^"]*"',
        f'Count="{count}"',
        entry_attrs
    )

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

    return f'<Entry {entry_attrs}><Item Path="{path}"></Item>'


xml = re.sub(
    r'<Entry\s+(.*?)>\s*<Item Path="([^"]+)"></Item>',
    patch_entry,
    xml,
    flags=re.DOTALL
)

with open(OUTPUT_XML, "w", encoding="utf-8", newline="") as f:
    f.write(xml)

print("Updated:", updated)
print("Created:", OUTPUT_XML)
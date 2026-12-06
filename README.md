Last.fm → foobar2000 Playback Statistics Import
Restore your foobar2000 Playback Statistics directly from a full Last.fm export.

✅ No Last.fm API required
✅ No Last.fm PRO subscription required
✅ Works entirely offline

What This Tool Does
This workflow takes:

a full Last.fm scrobble export (lastfm.json)
a foobar2000 library export (library.txt)
a Playback Statistics export (playback_statistics.xml)
and generates:

playback_statistics_import.xml
which can then be imported back into foobar2000.

Requirements
Python 3.10+
foobar2000
Playback Statistics
Text Tools
Project Structure
lastfm2foobar/
│
├── l2f.py
├── README.md
├── .gitignore
├── lastfm.json
├── library.txt
├── playback_statistics.xml
└── .venv/
Export Library From foobar2000
Use:

%path%|%artist%|%album%|%title%
Example:

M:\Music\The Prodigy\Experience\07.Out of Space.mp3|The Prodigy|Experience|Out of Space
Run
python l2f.py
Import Back Into foobar2000
Playback Statistics
→ Import Statistics
→ playback_statistics_import.xml
Disclaimer
This project is unofficial and is not affiliated with Last.fm or foobar2000.

Always keep backups before importing modified XML files.
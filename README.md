## ⚠️DISCLAIMER - VIBECODE WARNING⚠️

I have zero programming experience. I only have basic system administration / helpdesk / tool support skills. This code was created by Microsoft Copilot with my prompts. I merely tested it and suggested improvements. 

Therefore, it works for my use case, but no guarantees are provided.
Always keep backups before importing generated XML files.

Also, I am a total newbie when it comes to GitHub and this is my first repository.

# Last.fm → foobar2000 Playback Statistics Import

Import your complete Last.fm listening history into foobar2000 Playback Statistics using XML export/import.

---

## What This Tool Does

This workflow takes:

- a full Last.fm scrobble export (`lastfm.json`)
- a foobar2000 library export (`library.txt`)
- a Playback Statistics export (`playback_statistics.xml`)

and generates:

```text
playback_statistics_import.xml
```

which can then be imported back into foobar2000 to restore:

- Play Count
- First Played
- Last Played

based on your complete Last.fm listening history.

---

# Requirements

- Python 3.10+
- foobar2000
- Playback Statistics component
- Text Tools component

---

# Project Structure

```text
lastfm2foobar\
│
├── l2f.py
├── lastfm.json
├── library.txt
├── playback_statistics.xml
├── playback_statistics_import.xml
│
└── .venv\
```

> Do not place any working files inside the `.venv` directory.

---

# Step 1. Export Your Last.fm History

Open:

```text
https://lastfm.ghan.nl/export/
```

Export your complete listening history as JSON.

Save the file as:

```text
lastfm.json
```

---

# Step 2. Export Your foobar2000 Library

Create a playlist containing your entire library.

For example:

```text
Media Library
→ Album List
→ Root
→ Send to New Playlist
```

Select all tracks:

```text
Ctrl+A
```

Then:

```text
Right Click
→ Utilities
→ Text Tools
→ Advanced
```

Use the following formatting string:

```text
%path%|%artist%|%album%|%title%
```

Save the output as:

```text
library.txt
```

Example:

```text
M:\main\ELE\_Breakbeat\Prodigy, The\1992 - Experience\07.Out of Space.mp3|The Prodigy|Experience|Out of Space

M:\main\ELE\_Breakbeat\Prodigy, The\1992 - Experience\08.Everybody in the Place (155 and Rising).mp3|The Prodigy|Experience|Everybody in the Place (155 and Rising)
```

---

# Step 3. Export Playback Statistics

In foobar2000:

```text
Playback Statistics
→ Export Statistics
```

Save the file as:

```text
playback_statistics.xml
```

Creating a backup copy is strongly recommended:

```text
playback_statistics_backup.xml
```

---

# Step 4. Prepare the Files

Make sure the following files are located in the same directory as the script:

```text
l2f.py
lastfm.json
library.txt
playback_statistics.xml
```

---

# Step 5. Run the Converter

Run:

```bash
python l2f.py
```

or launch it from PyCharm.

Example output:

```text
Loading Last.fm JSON...
Total scrobbles: 236357

Unique tracks: 47772

Loading library...

Reading XML...

Updated: 7774

Created: playback_statistics_import.xml
```

---

# Step 6. Verify the Output

The script should generate:

```text
playback_statistics_import.xml
```

Example entry:

Before:

```xml
<Entry ID="..."
       Count="0"
       Added="...">
```

After:

```xml
<Entry ID="..."
       Count="57"
       FirstPlayed="132456789000000000"
       FirstPlayedFriendly="2021-08-14 19:35:00"
       LastPlayed="134216716130000000"
       LastPlayedFriendly="2026-08-25 20:46:53"
       Added="...">
```

---

# Step 7. Import Into foobar2000

In foobar2000:

```text
Playback Statistics
→ Import Statistics
```

Select:

```text
playback_statistics_import.xml
```

After the import completes, Playback Statistics will contain listening data reconstructed from your Last.fm history.

---

# Troubleshooting

## XML Error During Import

Cause:

The XML file was rewritten using `ElementTree`, which modified the original structure.

Solution:

Use the provided version of `l2f.py`, which patches the XML as plain text while preserving the original format.

---

## Only a Small Number of Tracks Are Found

If you see something like:

```text
Unique tracks: 81
```

while using a large export file,

the script is probably processing only the first JSON block.

A complete export should produce numbers similar to:

```text
Total scrobbles: 236357
Unique tracks: 47772
```

---

## Fewer Matches Than Expected

Common causes:

- different Artist tags
- different Album tags
- remasters
- alternate releases
- title variations

An 80-95% match rate is generally expected.

---

# Real-World Example

Source data:

```text
Last.fm export size:
186 MB

Total scrobbles:
236357

Unique tracks:
47772

Library size:
9608 tracks
```

Results:

```text
Matched tracks:
8561

Updated XML entries:
7774
```

The resulting XML imported successfully into foobar2000 and restored playback history from Last.fm.

---

# Files Used

Input:

```text
lastfm.json
library.txt
playback_statistics.xml
```

Output:

```text
playback_statistics_import.xml
```

---

# Quick Reference

```text
1. Export JSON from Last.fm

2. Export library.txt from foobar2000 using:
   %path%|%artist%|%album%|%title%

3. Export playback_statistics.xml

4. Place all files next to l2f.py

5. Run:
   python l2f.py

6. Import:
   playback_statistics_import.xml

7. Done
```

---

# Additional disclaimer:

This project is unofficial and is not affiliated with Last.fm or foobar2000.

Always keep backups of your Playback Statistics database and XML exports before importing modified files.
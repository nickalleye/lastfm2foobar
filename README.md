## ⚠️DISCLAIMER - VIBECODE WARNING⚠️

I have zero programming experience. I only have basic system administration / helpdesk / tool support skills. This code was created by Microsoft Copilot with my prompts. I merely tested it and suggested improvements. 

Therefore, it works for my use case, but no guarantees are provided.
Always keep backups before importing generated XML files.

Also, I am a total newbie when it comes to GitHub and this is my first repository.

# Lastfm2foobar: import your scrobbles history to foobar2000 'Play Count' column

Import your complete Last.fm scrobbling history (json file aquired with the help of ghan64's Exporter tool) into foobar2000 Playback Statistics using XML export/import. The scrobbles will be displayed in the "Play Count" column.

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
- Access to https://lastfm.ghan.nl/export/ (might be limited in some locations)
- Playback Statistics component - https://www.foobar2000.org/components/view/foo_playcount
- Play Count column enabled in foobar2000 playlist window
- Text Tools component - https://www.foobar2000.org/components/view/foo_texttools

---

# Step 1. Export Your Last.fm History

Open https://lastfm.ghan.nl/export/ and export your complete listening history as JSON. Could take a while and multiple attempts.

Save the file as:

```text
lastfm.json
```

---

# Step 2. Export Your foobar2000 Library

Create a playlist containing your entire library.

Then:

```text
Ctrl + A
→ Right Click
→ Utilities
→ Text Tools
→ Advanced
```

Use the following formatting string (in a Track Pattern field):

```text
%path%|%artist%|%album%|%title%
```

Save the output as:

```text
library.txt
```

---

# Step 3. Export Playback Statistics

In foobar2000:

```text
Library
→ Playback Statistics
→ Export Statistics
```

Save the file as:

```text
playback_statistics.xml
```

Create a backup copy:

```text
playback_statistics_backup.xml
```

---

# Step 4. Prepare the Files

Make sure the following files are located in the same directory as Lastfm2Foobar.exe:

```text
lastfm.json
library.txt
playback_statistics.xml
```

---

# Step 5. Run the Converter

Run:

```bash
Lastfm2Foobar.exe
```

---

# Step 6. Verify the Output

The app should generate:

```text
playback_statistics_import.xml
```

---

# Step 7. Import Into foobar2000

In foobar2000:

```text
Library
→ Playback Statistics
→ Import Statistics
```

Select:

```text
playback_statistics_import.xml
```

After the import completes, Playback Statistics will contain listening data reconstructed from your Last.fm history. The scrobbles should be displayed in the "Play Count" column. This column can be enabled by right-clicking any column header and checking it in the list.

Please note that this particular script doesn't work with ratings and "added time", so I suggest against checking these 2 marks while importing.

---

# Quick Reference

```text
1. Export JSON from Last.fm

2. Export library.txt from foobar2000 using:
   %path%|%artist%|%album%|%title%

3. Export playback_statistics.xml

4. Place all files next to l2f.py

5. Run:
   Lastfm2Foobar.exe

6. Import:
   playback_statistics_import.xml

7. Done
```

---

# Additional disclaimer:

This project is unofficial and is not affiliated with Last.fm or foobar2000.

Always keep backups of your Playback Statistics database and XML exports before importing modified files.
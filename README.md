## ⚠️DISCLAIMER - VIBECODE WARNING⚠️

I have zero programming experience. I only have basic system administration / helpdesk / tool support skills. This code was created by Microsoft Copilot with my prompts. I merely tested it and suggested improvements. Therefore, it works for my use case, but no guarantees are provided. Always keep backups before importing generated XML files.

# Lastfm2foobar: import your scrobbles history to foobar2000 'Play Count' column

Import your complete Last.fm scrobbling history (JSON file acquired with the help of ghan64's Exporter tool) into foobar2000 Playback Statistics using XML export/import. The scrobbles will be displayed in the "Play Count" column. You can also add your custom scrobbles if you only need to wait for the full export.

---

# Requirements

- foobar2000
- Playback Statistics component - https://www.foobar2000.org/components/view/foo_playcount
- Play Count column enabled in foobar2000 playlist window
- Text Tools component - https://www.foobar2000.org/components/view/foo_texttools
- Access to https://lastfm.ghan.nl/export/ (cheers to https://www.last.fm/user/ghan64) 

---

## What This Tool Does

This workflow takes:

- a full Last.fm scrobble export (`lastfm.json`)
- a foobar2000 library export (`library.txt`)
- a Playback Statistics export (`playback_statistics.xml`)

and generates:

- `playback_statistics_import.xml` for importing into foobar2000
- `playback_statistics_changes.txt`, a readable report of changed play counts
- `unmatched.txt`, listing library tracks with no Last.fm scrobbles

The import XML restores:

- Play Count
- First Played
- Last Played

based on your complete Last.fm listening history.

---

# Step 1. Export Your Last.fm History

- Open https://lastfm.ghan.nl/export/ and export your complete listening history as JSON. Could take a while and multiple attempts. 
- The export will be automatically generated in saved in your download folder.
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
%path%|%artist%|%album%|%title%|%date%
```
Save the output anywhere as a text file. 

---

# Step 3. Export Playback Statistics

In foobar2000:

```text
Library
→ Playback Statistics
→ Export Statistics
```

Save the file anywhere. Creating a backup copy is strongly recommended:

---

# Step 4. Select the Files and run Lastfm2Foobar.exe


- Download the archive from the releases page - https://github.com/nickalleye/lastfm2foobar/releases and extract Lastfm2Foobar.exe to a desired folder.  
- For convenience, you can move the files from the first 3 steps into the folder with lastfm2foobar.
- Run `Lastfm2Foobar.exe`. Use **Browse...** to select the Last.fm JSON export,
the foobar2000 library text export, and the Playback Statistics XML export.
- If you want a smaller, editable export, select the JSON in Lastfm2Foobar and
click **JSON Cleanup**. Choose a separate output file; the original is left
unchanged. The cleaned file keeps artist, album, track name, and date fields
used by the converter, and removes image links and other Last.fm metadata.
You can edit it or add tracks in the same JSON format, then select that file
for conversion.
- Press `Convert`
- The generated `playback_statistics_import.xml` and `unmatched.txt` are saved
next to the selected Playback Statistics XML file.
- `playback_statistics_changes.txt` lists each changed play count in a
readable format, including the previous and new counts.

To append recent scrobbles copied from Last.fm:
---
- Open the **Add recent scrobbles** tab.
- Copy the desired tracks from https://www.last.fm/user/YOURUSERNAME/library and paste them into the window as a text. The most important values are `artist`, `track` and `played-at time`
- Click **Clean and add to JSON**, choose
the cleaned JSON to use as a base, and the app creates a sibling file ending
in `_custom.json`. The base file remains unchanged, and the new custom file is
selected automatically in the **Convert** tab.
---

# Step 5.  Import Into foobar2000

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
   %path%|%artist%|%album%|%title%|%date%

3. Export playback_statistics.xml

4. Select the three files with Browse... in Lastfm2Foobar.exe

5. Run:
   Lastfm2Foobar.exe

6. Import `playback_statistics_import.xml` from the folder containing the
   selected Playback Statistics XML file

7. Review `playback_statistics_changes.txt` in the same folder
8. Done
```

---

# Additional disclaimer:

This project is unofficial and is not affiliated with Last.fm or foobar2000.

Always keep backups of your Playback Statistics database and XML exports before importing modified files.
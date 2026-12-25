## ⚠️DISCLAIMER - VIBECODE WARNING⚠️

I have zero programming experience. I only have basic system administration / helpdesk / tool support skills. This code was created by Microsoft Copilot + Deepseek, with my prompts and overall vision + testing. 

**Always keep backups before importing generated XML files.**

# Lastfm2foobar: import your scrobbles history to foobar2000 'Play Count' column

Last.fm has recently limited API keys to PRO subscribers, thus murdering countless apps, plugins and components. Thankfully, the great ghan64 - last.fm user - has both the PRO subscription and the glorious web-app, allowing you to export your entire scrobble history into a .json file.

With lastfm2foobar, you can convert this file to the format that foobar2000 understands. The scrobbles will be displayed in the "Play Count" column. You can also add your custom scrobbles if you only need several and don't want to wait for the full export. After the initial process is complete, you can manually manage your local scrobbles database both with this app and with common text editors like notepad++. 

---

# Requirements

- modern Windows OS
- foobar2000
- Playback Statistics component - https://www.foobar2000.org/components/view/foo_playcount
- Play Count column enabled in foobar2000 playlist window
- Text Tools component - https://www.foobar2000.org/components/view/foo_texttools
- Access to https://lastfm.ghan.nl/export/ (cheers to https://www.last.fm/user/ghan64)
- Linux support is limited (check README_Linux.md)

---

## What This Tool Does

This workflow takes:

- a full Last.fm scrobble export (`recenttracks-<user>-<***>.json`)
- a foobar2000 library export (`library.txt`)
- a Playback Statistics export (`playback_statistics.xml`)

and generates:

- `scrobbles.db` file with all your last.fm scrobbles stored locally
- `playback_statistics_import.xml` for importing into foobar2000
- `playback_statistics_log_XXXX.txt`, a readable report of featuring latest processed track, changed play counts, and the list of scrobbles not present in your library 

The import XML restores:

- Play Count
- First Played
- Last Played

based on your complete Last.fm listening history.

---

## UI notes

- Buttons are single-line: `Import JSON > Local DB`, `Add to local DB`, `Convert Local DB > Foobar`, `OK`, and inside the manual panel `Add Manually`, `Sync from Foobar`, `Revert`, `Refresh`.
- `Ctrl+Z` undoes typing/pasting in the text boxes.
- Right-click a text box for the context menu; a left-click outside it closes the menu.
- Starting a conversion collapses the manual panel so the log is immediately visible.
- `Revert` undoes changes made during the current session (manual add, sync, convert).

---

## Project Layout

- `Lastfm2Foobar.py`, `Lastfm2Strawberry.py`, `scrobble_viewer.py` - the UI scripts (run these)
- `logic/` - conversion, database and sync logic plus the unit tests
- `assets/` - application icons
- `userdata/` - your data: exports, `scrobbles.db`, generated XML, change logs, backups

---
## ⚠️It is strongly recommended to not scrobble any music until the process is finished⚠️

---
# Step 1. Export Your Last.fm History

- Open https://lastfm.ghan.nl/export/ and export your complete listening history as JSON. Could take a while and multiple attempts. 
- The export will be automatically generated and saved in your download folder.
- Make sure you have both foobar2000 components required for Lastfm2Foobar (check Requirements) to work.
---

# Step 2. Export Your foobar2000 Library

This step has to be done every time there is some change to your library and / or folder structure.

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
Save the output anywhere as a `library.txt` file. 

---

# Step 3. Export Playback Statistics

For the results to be consistent, It is very important to export your playback statistics every time before conversion - if you know you have been listening to music with foobar2000.

In foobar2000:

```text
Library
→ Playback Statistics
→ Export Statistics
```

Save the file anywhere and name it `playback_statistics.xml` (for convenience). Creating a backup copy is strongly recommended:

---

# Step 4. Select the Files and run Lastfm2Foobar.exe


- Download the archive from the releases page - https://github.com/nickalleye/lastfm2foobar/releases and extract Lastfm2Foobar.exe to a desired folder.  
- Launch Lastfm2Foobar.exe for it to create the `userdata` folder.
- For convenience, you can move the files from the first 3 steps into this new `userdata` folder.
- Run `Lastfm2Foobar.exe`. Use **Browse...** to select the Last.fm JSON export,
the foobar2000 library text export, and the Playback Statistics XML export. 
- If `library.txt` and `playback_statistics.xml` are already in the `userdata` folder, you don't have to `Browse...` for these 2. 
- Press `Import JSON > Local DB` to update your local scrobbles database, which you can later on edit with this tool
- Press `Convert Local DB > Foobar`
- The generated `playback_statistics_import.xml` and `playback_statistics_log_XXXX.txt` are saved
next to the selected Playback Statistics XML file.

To manually add recent scrobbles to your local database (pasted from Last.fm):
---
- Click the `Add to local DB` button to open the manual panel.
- Copy the desired tracks from https://www.last.fm/user/YOURUSERNAME/library and paste them into the window as a text. The most important values are `artist`, `track` and `timestamp`
- Click `Add Manually`
- You can use this method later on if you don't want to start the exporting process all over again and keep your database file up to date. 
- You can also use the `Sync from Foobar` button to update your local database if Foobar2000 is ahead of it. You can press `Refresh` 
- Press `Convert Local DB > Foobar` after you've manually added your scrobbles.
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
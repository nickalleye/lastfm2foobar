================================================================================
REQUIREMENTS
================================================================================

- Modern Windows OS
- foobar2000
- Playback Statistics component: https://www.foobar2000.org/components/view/foo_playcount
- Play Count column enabled in foobar2000 playlist window
- Text Tools component: https://www.foobar2000.org/components/view/foo_texttools
- Access to https://lastfm.ghan.nl/export/ (cheers to https://www.last.fm/user/ghan64)
- Linux support is limited (check README_Linux.md)

================================================================================
WHAT THIS TOOL DOES
================================================================================

This workflow takes:

- a full Last.fm scrobble export (recenttracks-<user>-<***>.json)
- a foobar2000 library export (library.txt)
- a Playback Statistics export (playback_statistics.xml)

and generates:

- playback_statistics_import.xml for importing into foobar2000
- playback_statistics_log_XXXX.txt, a readable report featuring the latest processed track, changed play counts, and the list of scrobbles not present in your library

The import XML restores:

- Play Count
- First Played
- Last Played

based on your complete Last.fm listening history.

--------------------------------------------------------------------------------
WARNING: It is strongly recommended to not scrobble any music until the process is finished.
--------------------------------------------------------------------------------

================================================================================
STEP 1. EXPORT YOUR LAST.FM HISTORY
================================================================================

- Open https://lastfm.ghan.nl/export/ and export your complete listening history as JSON. Could take a while and multiple attempts.
- The export will be automatically generated and saved in your download folder.
- Make sure you have both foobar2000 components required for this app to work.

================================================================================
STEP 2. EXPORT YOUR FOOBAR2000 LIBRARY
================================================================================

This step has to be done every time there is some change to your library and/or folder structure.

Create a playlist containing your entire library.

Then:

Ctrl + A
-> Right Click
-> Utilities
-> Text Tools
-> Advanced

Use the following formatting string (in a Track Pattern field):

%path%|%artist%|%album%|%title%|%date%

Save the output anywhere as a library.txt file.

================================================================================
STEP 3. EXPORT PLAYBACK STATISTICS
================================================================================

For the results to be consistent, it is very important to export your playback statistics every time before conversion - if you know you have been listening to music with foobar2000.

In foobar2000:

Library
-> Playback Statistics
-> Export Statistics

Save the file anywhere. Creating a backup copy is strongly recommended.

================================================================================
STEP 4. SELECT THE FILES AND RUN LASTFM2FOOBAR.EXE
================================================================================

- Download the archive from the releases page: https://github.com/nickalleye/lastfm2foobar/releases and extract Lastfm2Foobar.exe to a desired folder.
- For convenience, you can move the files from the first 3 steps into the folder with lastfm2foobar.exe.
- Run Lastfm2Foobar.exe. Use Browse... to select the Last.fm JSON export, the foobar2000 library text export, and the Playback Statistics XML export.
- If library.txt and playback_statistics.xml are already in the same folder as the app, you don't have to Browse... for these 2.
- If you want a smaller, editable export, select the original JSON and click JSON Cleanup. Choose a separate output file; the original is left unchanged. The cleaned file keeps artist, album, track name, and date fields used by the converter, and removes image links and other Last.fm metadata.
- You can keep this smaller file as your easily readable local Last.fm database and edit it - both manually and with this app.
- Press Convert.
- The generated playback_statistics_import.xml and playback_statistics_log_XXXX.txt are saved next to the selected Playback Statistics XML file.

TO APPEND RECENT SCROBBLES COPIED FROM LAST.FM:

- Click the "Add recent scrobbles" button.
- Copy the desired tracks from https://www.last.fm/user/YOURUSERNAME/library and paste them into the window as text. The most important values are artist, track, and timestamp.
- Click "Clean and add to JSON", choose the cleaned JSON to use. This file is then selected automatically in the Convert tab.
- You can use this method later on if you don't want to start the exporting process all over again and keep your lastfm_clean.json file up to date.

================================================================================
STEP 5. IMPORT INTO FOOBAR2000
================================================================================

In foobar2000:

Library
-> Playback Statistics
-> Import Statistics

Select:

playback_statistics_import.xml

After the import completes, Playback Statistics will contain listening data reconstructed from your Last.fm history. The scrobbles should be displayed in the "Play Count" column. This column can be enabled by right-clicking any column header and checking it in the list.

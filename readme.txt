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

- scrobbles.db file with all your Last.fm scrobbles stored locally
- playback_statistics_import.xml for importing into foobar2000
- logs

The import XML restores:

- Play Count
- First Played
- Last Played

based on your complete Last.fm listening history.

--------------------------------------------------------------------------------
WARNING: It is strongly recommended to not scrobble any music until the process is finished.
Make sure you have both Foobar components installed.
--------------------------------------------------------------------------------

================================================================================
STEP 1. RUN THE APP
================================================================================

- Download the archive from the releases page: https://github.com/nickalleye/lastfm2foobar/releases and extract Lastfm2Foobar.exe to a desired folder.
- Run the app. The userdata folder will be generated next to the executable.

================================================================================
STEP 2. EXPORT YOUR LAST.FM HISTORY
================================================================================

- Open https://lastfm.ghan.nl/export/ and export your complete listening history as JSON. Could take a while and multiple attempts. Make sure your scrobbles aren't set to private on last.fm.
- The export will be automatically generated and saved in your download folder.
- For convenience, move this file to the newly created userdata folder.

================================================================================
STEP 3. EXPORT YOUR FOOBAR2000 LIBRARY
================================================================================

This step has to be done every time there is some change to your library and/or folder structure. Text Tools component is required.

1) Create a playlist containing your entire library.

Then:

Ctrl + A
-> Right Click
-> Utilities
-> Text Tools
-> Advanced

2) Use the following formatting string (in a Track Pattern field):

%path%|%artist%|%album%|%title%|%date%

3) Save the output anywhere as a library.txt file.

================================================================================
STEP 4. EXPORT PLAYBACK STATISTICS
================================================================================

For the results to be consistent, it is very important to export your playback statistics every time before conversion - if you have been listening to music with foobar2000.

In foobar2000:

Library
-> Playback Statistics
-> Export Statistics

Save the file in the userdata folder and name it playback_statistics.xml (for convenience). Creating a backup copy is strongly recommended.

================================================================================
STEP 5. SELECT THE FILES AND RUN LASTFM2FOOBAR.EXE
================================================================================

- In Lastfm2Foobar.exe, use Browse... to select the Last.fm JSON export, the foobar2000 library text export, and the Playback Statistics XML export.
- If library.txt and playback_statistics.xml are already in the userdata folder, you don't have to Browse... for these 2.
- Press "Import JSON > Local DB" to update your local scrobbles database, which you can later on edit with this tool.
- Press "Convert Local DB > Foobar".
- The generated playback_statistics_import.xml is saved next to the selected Playback Statistics XML file.

TO MANUALLY ADD RECENT SCROBBLES TO YOUR LOCAL DATABASE (PASTED FROM LAST.FM):

- Click the "Add to local DB" button to open the manual panel.
- Copy the desired tracks from https://www.last.fm/user/YOURUSERNAME/library and paste them into the window as text. The most important values are artist, track, and timestamp.
- Press "Normalize text" to see the files you're adding.
- Click "Add Manually".
- You can use this method later on if you don't want to start the exporting process all over again and keep your database file up to date.
- Press "Convert Local DB > Foobar" after you've manually added your scrobbles.
- You can also use the "Sync from Foobar" button to update your local database if Foobar2000 is ahead of it. Press "Refresh" to see the results.
- "Normalize albums" button is also available in case you want to fill the Album gaps in your local DB.
- Actions from these blocks can be reverted with the "Revert" button.

================================================================================
STEP 6. IMPORT INTO FOOBAR2000
================================================================================

In foobar2000:

Library
-> Playback Statistics
-> Import Statistics

Select:

playback_statistics_import.xml

After the import completes, Playback Statistics will contain listening data reconstructed from your Last.fm history. The scrobbles should be displayed in the "Play Count" column. This column can be enabled by right-clicking any column header and checking it in the list.les.
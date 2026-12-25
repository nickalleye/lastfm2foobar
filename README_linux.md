# Running Lastfm2Foobar on Linux

Tested on Linux Mint (Cinnamon), Python 3.x, GTK-based DE.

## 1. Prerequisites

- `python3` + `python3-venv`
- `python3-tk` (tkinter is NOT installed by default on most Debian/Ubuntu/Mint setups)

```bash
sudo apt update
sudo apt install python3-tk python3-venv
```

Verify tkinter is importable:

```bash
python3 -c "import tkinter; print(tkinter.TkVersion)"
```

## 2. Clone and set up the venv

```bash
git clone https://github.com/nickalleye/lastfm2foobar.git
cd lastfm2foobar

python3 -m venv .venv
source .venv/bin/activate
python3 -c "import tkinter; print(tkinter.TkVersion)"   # must print 8.6 (or similar)
```
No pip install is needed — the project only uses the Python standard library + tkinter.

## 3. Run it

For foobar2000:

```bash
python3 Lastfm2Foobar.py
```

For Strawberry:

```bash
python3 Lastfm2Strawberry.py
```

Expected: the GUI opens. Workflow fully functional.

Both tools store scrobbles in a local SQLite database (`scrobbles.db`, in the `userdata/` folder by default):

1. **Import JSON > Local DB** - import the raw Last.fm JSON export (each scrobble gets an id, timestamps stay in UTC; re-importing is idempotent and overwrites matching manual entries).
2. **Add to local DB** / **Add Manually** (optional) - paste tracks from Last.fm into the same database.
3. **Sync from Foobar** / **Sync from Strawberry** (optional) - pull only the newest `playcount` and `lastplayed` values from the player.
4. **Convert Local DB > Foobar** / **Convert Local DB > Strawberry** - read from `scrobbles.db` and update the player (foobar2000 XML or Strawberry's SQLite database directly).

Other UI conveniences: `Ctrl+Z` undoes typing/pasting in the text boxes, right-clicking opens a context menu (a left-click outside closes it), starting a conversion collapses the manual panel so the log is visible, and `Revert` undoes changes made during the current session.

Verify the database:

```bash
sqlite3 userdata/scrobbles.db "SELECT COUNT(*) FROM scrobbles;"
```

Sanity-check that artist / album / track fields survived and non-ASCII (Cyrillic, emoji, etc.) is intact.

## 4. Desktop launcher (optional)

Create `~/.local/share/applications/lastfm2foobar.desktop:`

```ini
[Desktop Entry]
Type=Application
Name=Lastfm2Foobar
Comment=Last.fm scrobbles -> foobar2000 Playback Statistics
Exec="/absolute/path/to/lastfm2foobar/.venv/bin/python" "/absolute/path/to/lastfm2foobar/Lastfm2Foobar.py"
Path=/absolute/path/to/lastfm2foobar
Icon=/absolute/path/to/lastfm2foobar/assets/Lastfm2Foobar.png
Terminal=false
Categories=Utility;AudioVideo;
```

**Important:** paths containing spaces must be wrapped in double quotes inside `Exec=.` Escaping spaces with a backslash (`\ `) is not valid freedesktop syntax and silently fails to launch. In `Path=` and `Icon=`, spaces are fine unquoted.

Then:

```bash
chmod +x ~/.local/share/applications/lastfm2foobar.desktop
update-desktop-database ~/.local/share/applications
```
The app should now appear in your application menu. If it doesn't launch, debug with:

```bash
gtk-launch lastfm2foobar.desktop
```

## Icon

The repo ships `assets/Lastfm2Foobar.ico` (Windows format). GTK usually reads .ico, but a PNG is safer:

```bash
convert assets/Lastfm2Foobar.ico assets/Lastfm2Foobar.png   # imagemagick
```
# or
```bash
ffmpeg -i assets/Lastfm2Foobar.ico assets/Lastfm2Foobar.png
```

# TL;DR

```bash
sudo apt install python3-tk python3-venv
git clone https://github.com/nickalleye/lastfm2foobar.git && cd lastfm2foobar
python3 -m venv .venv && source .venv/bin/activate
python3 Lastfm2Foobar.py      # foobar2000
python3 Lastfm2Strawberry.py  # Strawberry
```

For a menu entry, see section 4 — quote paths with spaces in Exec=, don't backslash-escape them.

# Lastfm2Foobar
# Version: 2.0.0
APP_VERSION = "2.0.0"

import sys
import os
import re
import html
import json
import tkinter as tk
from tkinter import filedialog
from datetime import datetime
from queue import Empty, Queue
from threading import Thread

from converter import convert as run_conversion
from scrobble_db import (
    SCROBBLE_DB,
    add_manual_scrobbles,
    get_latest_scrobble,
    import_lastfm_json,
    merge_foobar_stats,
)


def application_directory():
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def application_resource_path(filename):
    resource_directory = getattr(
        sys,
        "_MEIPASS",
        os.path.dirname(os.path.abspath(__file__))
    )
    return os.path.join(resource_directory, filename)


def browse_for_file(variable, title, filetypes):
    path = filedialog.askopenfilename(
        title=title,
        filetypes=filetypes
    )
    if path:
        variable.set(os.path.normpath(path))


def handle_ctrl_keys(event):
    if event.state & 0x4:
        if event.keycode == 67:      # physical C
            event.widget.event_generate("<<Copy>>")
            return "break"
        elif event.keycode == 86:    # physical V
            event.widget.event_generate("<<Paste>>")
            return "break"


def show_context_menu(event):
    widget = event.widget
    menu = tk.Menu(widget, tearoff=0)
    menu.add_command(
        label="Cut",
        command=lambda: widget.event_generate("<<Cut>>")
    )
    menu.add_command(
        label="Copy",
        command=lambda: widget.event_generate("<<Copy>>")
    )
    menu.add_command(
        label="Paste",
        command=lambda: widget.event_generate("<<Paste>>")
    )
    menu.add_separator()
    menu.add_command(
        label="Select All",
        command=lambda: widget.event_generate("<<SelectAll>>")
    )
    try:
        menu.tk_popup(event.x_root, event.y_root)
    finally:
        menu.grab_release()


def convert():
    output_box.delete("1.0", tk.END)
    selected_files = {
        "Scrobble database": db_path.get().strip(),
        "Library export": library_path.get().strip(),
        "Playback Statistics XML": playback_path.get().strip(),
    }

    missing = [
        name for name, path in selected_files.items()
        if not path
    ]
    invalid = [
        name for name, path in selected_files.items()
        if path and not os.path.isfile(path)
    ]
    if missing or invalid:
        issues = []
        if missing:
            issues.append("Select a file for: " + ", ".join(missing))
        if invalid:
            issues.append("File not found for: " + ", ".join(invalid))
        output_box.insert(tk.END, "\n".join(issues))
        return

    output_box.insert(tk.END, "Starting conversion...\n\n")
    convert_button.config(state=tk.DISABLED)
    import_button.config(state=tk.DISABLED)
    add_button.config(state=tk.DISABLED)
    sync_button.config(state=tk.DISABLED)
    ok_button.config(state=tk.DISABLED)

    messages = Queue()

    def report(message):
        messages.put(("log", message))

    def run():
        try:
            run_conversion(
                db_path=selected_files["Scrobble database"],
                library_path=selected_files["Library export"],
                playback_path=selected_files["Playback Statistics XML"],
                progress_callback=report
            )
        except Exception as e:
            messages.put(("error", str(e)))
        finally:
            messages.put(("finished", None))

    worker = Thread(target=run)
    worker.start()
    failed = False

    def update_output():
        nonlocal failed

        try:
            while True:
                message_type, message = messages.get_nowait()

                if message_type == "log":
                    follow_output = output_box.yview()[1] >= 0.999
                    output_box.insert(tk.END, message + "\n")
                    if follow_output:
                        output_box.see(tk.END)
                elif message_type == "error":
                    failed = True
                    output_box.insert(tk.END, f"\n❌ Conversion failed:\n{message}")
                elif message_type == "finished":
                    if not failed:
                        output_box.insert(
                            tk.END,
                            "\n✅ Conversion completed successfully."
                        )
                    convert_button.config(state=tk.NORMAL)
                    import_button.config(state=tk.NORMAL)
                    add_button.config(state=tk.NORMAL)
                    sync_button.config(state=tk.NORMAL)
                    ok_button.config(state=tk.NORMAL)
                    output_box.see(tk.END)
                    return
        except Empty:
            pass

        root.after(100, update_output)

    root.after(100, update_output)


def import_json():
    source_path = lastfm_path.get().strip()
    db_value = db_path.get().strip()
    if not source_path or not os.path.isfile(source_path):
        output_box.delete("1.0", tk.END)
        output_box.insert(tk.END, "Select a valid Last.fm JSON file first.")
        return
    if not db_value:
        output_box.delete("1.0", tk.END)
        output_box.insert(tk.END, "Select a Scrobble database path first.")
        return

    output_box.delete("1.0", tk.END)
    output_box.insert(tk.END, "Starting JSON import...\n\n")
    convert_button.config(state=tk.DISABLED)
    import_button.config(state=tk.DISABLED)
    add_button.config(state=tk.DISABLED)
    sync_button.config(state=tk.DISABLED)
    ok_button.config(state=tk.DISABLED)

    messages = Queue()

    def report(message):
        messages.put(("log", message))

    def run():
        try:
            result = import_lastfm_json(
                source_path,
                db_value,
                progress_callback=report
            )
            messages.put(("result", result))
        except Exception as error:
            messages.put(("error", str(error)))
        finally:
            messages.put(("finished", None))

    worker = Thread(target=run)
    worker.start()
    failed = False
    result = {}

    def update_output():
        nonlocal failed, result

        try:
            while True:
                message_type, message = messages.get_nowait()

                if message_type == "log":
                    follow_output = output_box.yview()[1] >= 0.999
                    output_box.insert(tk.END, message + "\n")
                    if follow_output:
                        output_box.see(tk.END)
                elif message_type == "result":
                    result = message
                elif message_type == "error":
                    failed = True
                    output_box.insert(
                        tk.END,
                        f"\n❌ JSON import failed:\n{message}"
                    )
                elif message_type == "finished":
                    if not failed:
                        output_box.insert(
                            tk.END,
                            f"\n✅ Import finished.\n"
                            f"New: {result.get('inserted', 0):,}, "
                            f"updated: {result.get('overwritten', 0):,}, "
                            f"unchanged: {result.get('skipped', 0):,}.\n"
                            f"Database: {os.path.normpath(db_value)}\n"
                        )
                    convert_button.config(state=tk.NORMAL)
                    import_button.config(state=tk.NORMAL)
                    add_button.config(state=tk.NORMAL)
                    sync_button.config(state=tk.NORMAL)
                    ok_button.config(state=tk.NORMAL)
                    output_box.see(tk.END)
                    return
        except Empty:
            pass

        root.after(100, update_output)

    root.after(100, update_output)


def sync_player():
    db_value = db_path.get().strip()
    library_value = library_path.get().strip()
    playback_value = playback_path.get().strip()
    if not db_value:
        output_box.delete("1.0", tk.END)
        output_box.insert(tk.END, "Select a Scrobble database path first.")
        return
    if not library_value or not os.path.isfile(library_value):
        output_box.delete("1.0", tk.END)
        output_box.insert(tk.END, "Select a valid Library export file first.")
        return
    if not playback_value or not os.path.isfile(playback_value):
        output_box.delete("1.0", tk.END)
        output_box.insert(tk.END, "Select a valid Playback Statistics XML first.")
        return

    output_box.delete("1.0", tk.END)
    output_box.insert(tk.END, "Reading foobar2000 statistics...\n\n")
    convert_button.config(state=tk.DISABLED)
    import_button.config(state=tk.DISABLED)
    add_button.config(state=tk.DISABLED)
    sync_button.config(state=tk.DISABLED)
    ok_button.config(state=tk.DISABLED)

    messages = Queue()

    def report(message):
        messages.put(("log", message))

    def run():
        try:
            result = merge_foobar_stats(
                db_value,
                library_value,
                playback_value,
                progress_callback=report
            )
            messages.put(("result", result))
        except Exception as error:
            messages.put(("error", str(error)))
        finally:
            messages.put(("finished", None))

    worker = Thread(target=run)
    worker.start()
    failed = False
    result = {}

    def update_output():
        nonlocal failed, result

        try:
            while True:
                message_type, message = messages.get_nowait()

                if message_type == "log":
                    follow_output = output_box.yview()[1] >= 0.999
                    output_box.insert(tk.END, message + "\n")
                    if follow_output:
                        output_box.see(tk.END)
                elif message_type == "result":
                    result = message
                elif message_type == "error":
                    failed = True
                    output_box.insert(
                        tk.END,
                        f"\n❌ Player sync failed:\n{message}"
                    )
                elif message_type == "finished":
                    if not failed:
                        output_box.insert(
                            tk.END,
                            f"\n✅ Player statistics updated "
                            f"({result.get('updated', 0):,} tracks).\n"
                        )
                    convert_button.config(state=tk.NORMAL)
                    import_button.config(state=tk.NORMAL)
                    add_button.config(state=tk.NORMAL)
                    sync_button.config(state=tk.NORMAL)
                    ok_button.config(state=tk.NORMAL)
                    output_box.see(tk.END)
                    return
        except Empty:
            pass

        root.after(100, update_output)

    root.after(100, update_output)


def add_pasted_scrobbles():
    pasted_text = custom_input_box.get("1.0", "end-1c")
    if not pasted_text.strip():
        custom_status.config(text="Paste scrobbles into the text box first.")
        return

    db_value = db_path.get().strip()
    if not db_value:
        custom_status.config(text="Select a Scrobble database path first.")
        return

    try:
        result = add_manual_scrobbles(db_value, pasted_text)
    except (OSError, ValueError) as error:
        custom_status.config(text=f"Could not add scrobbles:\n{error}")
        return

    normalized_db_path = os.path.normpath(db_value)
    custom_status.config(
        text=(
            f"Added {result['inserted']:,} scrobbles "
            f"({result['skipped']:,} already present).\n"
            f"Database: {normalized_db_path}"
        )
    )


def get_latest_json_entry(json_path):
    if not json_path or not os.path.isfile(json_path):
        return "No Last.fm JSON selected."

    try:
        with open(json_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        if not isinstance(data, list):
            return "Invalid JSON format."

        all_tracks = []
        for group in data:
            if isinstance(group, dict) and isinstance(group.get("track"), list):
                all_tracks.extend(group["track"])

        latest = next(
            (
                t for t in all_tracks
                if isinstance(t, dict)
                and t.get("date")
                and t.get("name")
            ),
            None
        )
        if latest is None:
            return "No dated tracks found in JSON."

        artist = latest.get("artist", {}).get("#text", "")
        title = latest.get("name", "")
        date_info = latest["date"]
        try:
            date_text = datetime.fromtimestamp(
                int(date_info["uts"])
            ).strftime("%Y-%m-%d %H:%M:%S")
        except (KeyError, TypeError, ValueError):
            date_text = date_info.get("#text", "")

        track_info = " - ".join(v for v in (artist, title) if v)
        return f"Latest entry (json): {track_info} | {date_text}"

    except Exception as e:
        return f"Error reading JSON: {e}"


def get_latest_scrobble_db_entry(db_path):
    if not db_path or not os.path.isfile(db_path):
        return "No Scrobble database selected."

    try:
        latest = get_latest_scrobble(db_path)
        if latest is None:
            return "No scrobbles found in scrobble DB."

        local_dt = datetime.fromtimestamp(latest["uts"])
        friendly_time = local_dt.strftime("%Y-%m-%d %H:%M:%S")
        track_info = " - ".join(
            v for v in (latest["artist"], latest["title"]) if v
        )
        return f"Latest entry (local DB): {track_info} | {friendly_time}"

    except Exception as e:
        return f"Error reading scrobble DB: {e}"


def get_latest_xml_entry(xml_path):
    if not xml_path or not os.path.isfile(xml_path):
        return "No Playback Statistics XML selected."

    try:
        with open(xml_path, "r", encoding="utf-8", errors="ignore") as f:
            xml_text = f.read()

        # Find all entries and capture attributes and paths
        entries = re.findall(
            r'<Entry\s+([^>]*?)>\s*<Item Path="([^"]+)"></Item>',
            xml_text,
            flags=re.DOTALL
        )
        if not entries:
            return "No entries found in the XML."

        latest_time = 0
        latest_path = None

        for attrs, path in entries:
            # Look for LastPlayed, fallback to FirstPlayed
            time_match = re.search(r'LastPlayed="(\d+)"', attrs)
            if not time_match:
                time_match = re.search(r'FirstPlayed="(\d+)"', attrs)

            if time_match:
                filetime = int(time_match.group(1))
                # Convert Windows FILETIME to Unix timestamp
                unix_ts = (filetime // 10000000) - 11644473600

                if unix_ts > latest_time:
                    latest_time = unix_ts
                    latest_path = path

        if not latest_path:
            return "No played tracks found in the XML."

        # Format local time from the Unix timestamp
        local_dt = datetime.fromtimestamp(latest_time)
        friendly_time = local_dt.strftime("%Y-%m-%d %H:%M:%S")

        # Extract filename from the path and decode XML entities (e.g., &apos;)
        raw_name = os.path.basename(latest_path)
        track_name = html.unescape(os.path.splitext(raw_name)[0])

        return f"Latest entry (xml): {track_name} | {friendly_time}"

    except Exception as e:
        return f"Error reading XML: {e}"


CUSTOM_HELP_TEXT = (
    "Paste text copied from Last.fm, including a Markdown table or "
    "plain-text list, or use either format below:\n"
    "• One row: track title | artist | optional album | played-at time "
    "(tab-separated rows work too).\n"
    "• One block per scrobble: track title, artist, optional album, then "
    "played-at time on separate lines.\n"
    "Timestamps can be Last.fm dates, ISO dates, or relative times such "
    "as “5 minutes ago”. Relative times use your current local time."
)


def refresh_latest_info():
    json_path = lastfm_path.get().strip()
    scrobble_db_value = db_path.get().strip()
    xml_path = playback_path.get().strip()
    latest_json_text = get_latest_json_entry(json_path)
    latest_scrobble_db_text = get_latest_scrobble_db_entry(scrobble_db_value)
    latest_xml_text = get_latest_xml_entry(xml_path)
    custom_instructions.config(
        text=(
            f"{latest_json_text}\n"
            f"{latest_scrobble_db_text}\n"
            f"{latest_xml_text}\n\n"
            f"{CUSTOM_HELP_TEXT}"
        )
    )


def toggle_custom_panel():
    if custom_panel.winfo_ismapped():
        custom_panel.pack_forget()
    else:
        refresh_latest_info()
        # Show the panel
        custom_panel.pack(fill="both", expand=True, pady=(8, 0), before=output_frame)


root = tk.Tk()

root.title(
    f"Last.fm → foobar2000 v{APP_VERSION}"
)
try:
    root.iconbitmap(
        application_resource_path("Lastfm2Foobar.ico")
    )
except Exception:
    pass

root.geometry("900x850")
root.minsize(800, 550)

frame = tk.Frame(root, padx=10, pady=10)
frame.pack(fill="both", expand=True)

title_label = tk.Label(
    frame,
    text="Last.fm → foobar2000",
    font=("Segoe UI", 12, "bold")
)

title_label.pack(pady=(0, 15))

main_frame = tk.Frame(frame)
main_frame.pack(fill="both", expand=True)

instructions = tk.Label(
    main_frame,
    justify="left",
    anchor="w",
    text=(
        "Import a raw Last.fm JSON export into the scrobble database, then "
        "click Convert to update Playback Statistics. Use Sync from foobar "
        "to pull newer live play counts from foobar2000."
    )
)

instructions.pack(anchor="w", fill="x")
main_frame.bind(
    "<Configure>",
    lambda event: instructions.config(
        wraplength=max(event.width - 20, 200)
    )
)

file_types = {
    "lastfm": [("JSON files", "*.json"), ("All files", "*.*")],
    "database": [("SQLite database", "*.db"), ("All files", "*.*")],
    "library": [("Text files", "*.txt"), ("All files", "*.*")],
    "playback": [("XML files", "*.xml"), ("All files", "*.*")],
}

app_directory = application_directory()
lastfm_path = tk.StringVar(
    value=os.path.normpath(os.path.join(app_directory, "lastfm.json"))
)
db_path = tk.StringVar(
    value=os.path.normpath(os.path.join(app_directory, SCROBBLE_DB))
)
library_path = tk.StringVar(
    value=os.path.normpath(os.path.join(app_directory, "library.txt"))
)
playback_path = tk.StringVar(
    value=os.path.normpath(
        os.path.join(app_directory, "playback_statistics.xml")
    )
)

files_frame = tk.Frame(main_frame)
files_frame.pack(fill="x", pady=(12, 4))

file_rows = (
    ("Last.fm JSON", lastfm_path, "Choose Last.fm JSON", file_types["lastfm"]),
    ("Scrobble database", db_path, "Choose scrobble database", file_types["database"]),
    ("Library export", library_path, "Choose library text file", file_types["library"]),
    (
        "Playback Statistics XML",
        playback_path,
        "Choose Playback Statistics XML",
        file_types["playback"]
    ),
)

for row, (label, variable, title, types) in enumerate(file_rows):
    tk.Label(files_frame, text=label).grid(
        row=row, column=0, sticky="w", padx=(0, 8), pady=3
    )
    path_entry = tk.Entry(files_frame, textvariable=variable)
    path_entry.bind("<Key>", handle_ctrl_keys)
    path_entry.bind("<Button-3>", show_context_menu)
    path_entry.grid(
        row=row, column=1, sticky="ew", pady=3
    )
    tk.Button(
        files_frame,
        text="Browse...",
        command=lambda value=variable, dialog_title=title, filters=types:
            browse_for_file(value, dialog_title, filters)
    ).grid(row=row, column=2, padx=(8, 0), pady=3)

files_frame.grid_columnconfigure(1, weight=1)

buttons_frame = tk.Frame(main_frame)
buttons_frame.pack(pady=15)

import_button = tk.Button(
    buttons_frame,
    text="Import JSON\nto local DB",
    command=import_json,
    height=2,
    width=22
)
import_button.pack(side="left", padx=3)

add_button = tk.Button(
    buttons_frame,
    text="Manually add\nscrobbles to local DB",
    command=toggle_custom_panel,
    height=2,
    width=22
)
add_button.pack(side="left", padx=3)

convert_button = tk.Button(
    buttons_frame,
    text="Convert from local DB\nto foobar XML",
    command=convert,
    height=2,
    width=22
)
convert_button.pack(side="left", padx=3)

ok_button = tk.Button(
    buttons_frame,
    text="OK",
    command=root.destroy,
    height=2,
    width=10,
    state=tk.DISABLED
)
ok_button.pack(side="left", padx=5)

output_frame = tk.Frame(main_frame)
output_frame.pack(fill="both", expand=True)

output_scrollbar = tk.Scrollbar(
    output_frame,
    orient="vertical"
)

output_box = tk.Text(
    output_frame,
    width=100,
    height=18,
    yscrollcommand=output_scrollbar.set
)
output_box.bind("<Key>", handle_ctrl_keys)
output_box.bind("<Button-3>", show_context_menu)

output_scrollbar.config(command=output_box.yview)
output_scrollbar.pack(side="right", fill="y")
output_box.pack(side="left", fill="both", expand=True)

output_box.insert(
    tk.END,
    "Ready.\n"
)

custom_panel = tk.Frame(main_frame)
# hidden by default — shown/hidden by the "Manually add scrobbles" button

custom_instructions = tk.Label(
    custom_panel,
    justify="left",
    anchor="w",
    text=(
        "Paste text copied from Last.fm, including a Markdown table or "
        "plain-text list, or use either format below:\n"
        "• One row: track title | artist | optional album | played-at time "
        "(tab-separated rows work too).\n"
        "• One block per scrobble: track title, artist, optional album, then "
        "played-at time on separate lines.\n"
        "Timestamps can be Last.fm dates, ISO dates, or relative times such "
        "as “5 minutes ago”. Relative times use your current local time."
    )
)
custom_instructions.pack(fill="x", pady=(0, 8))
custom_panel.bind(
    "<Configure>",
    lambda event: custom_instructions.config(
        wraplength=max(event.width - 20, 200)
    )
)

custom_text_frame = tk.Frame(custom_panel)
custom_text_frame.pack(fill="both", expand=True)

custom_scrollbar = tk.Scrollbar(custom_text_frame, orient="vertical")
custom_input_box = tk.Text(
    custom_text_frame,
    wrap="word",
    height=12,
    yscrollcommand=custom_scrollbar.set
)
custom_input_box.bind("<Key>", handle_ctrl_keys)
custom_input_box.bind("<Button-3>", show_context_menu)
custom_scrollbar.config(command=custom_input_box.yview)
custom_scrollbar.pack(side="right", fill="y")
custom_input_box.pack(side="left", fill="both", expand=True)

custom_buttons_frame = tk.Frame(custom_panel)
custom_buttons_frame.pack(pady=(10, 5))

custom_action_button = tk.Button(
    custom_buttons_frame,
    text="Add to local DB",
    command=add_pasted_scrobbles,
    height=2,
    width=22
)
custom_action_button.pack(side="left", padx=3)

sync_button = tk.Button(
    custom_buttons_frame,
    text="Sync from foobar\nto local DB",
    command=sync_player,
    height=2,
    width=22
)
sync_button.pack(side="left", padx=3)

custom_update_button = tk.Button(
    custom_buttons_frame,
    text="Refresh",
    command=refresh_latest_info,
    height=2,
    width=22
)
custom_update_button.pack(side="left", padx=3)

custom_status = tk.Label(
    custom_panel,
    justify="left",
    anchor="w"
)
custom_status.pack(fill="x")
custom_panel.bind(
    "<Configure>",
    lambda event: custom_status.config(
        wraplength=max(event.width - 20, 200)
    ),
    add="+"
)

root.mainloop()

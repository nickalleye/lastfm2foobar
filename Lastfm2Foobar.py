# Lastfm2Foobar
# Version: 1.4.1
APP_VERSION = "1.4.1"

import sys
import os
import re
import html
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from datetime import datetime
from queue import Empty, Queue
from threading import Thread

from converter import (
    append_custom_scrobbles,
    clean_lastfm_json,
    convert as run_conversion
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
        "Last.fm JSON": lastfm_path.get().strip(),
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
    clean_button.config(state=tk.DISABLED)
    add_button.config(state=tk.DISABLED)
    ok_button.config(state=tk.DISABLED)

    messages = Queue()

    def report(message):
        messages.put(("log", message))

    def run():
        try:
            run_conversion(
                lastfm_path=selected_files["Last.fm JSON"],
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
                    clean_button.config(state=tk.NORMAL)
                    add_button.config(state=tk.NORMAL)
                    ok_button.config(state=tk.NORMAL)
                    output_box.see(tk.END)
                    return
        except Empty:
            pass

        root.after(100, update_output)

    root.after(100, update_output)


def clean_json():
    source_path = lastfm_path.get().strip()
    if not source_path or not os.path.isfile(source_path):
        output_box.delete("1.0", tk.END)
        output_box.insert(tk.END, "Select a valid Last.fm JSON file first.")
        return

    destination_path = filedialog.asksaveasfilename(
        title="Save cleaned Last.fm JSON",
        initialdir=os.path.dirname(source_path),
        initialfile="lastfm_clean.json",
        defaultextension=".json",
        filetypes=file_types["lastfm"]
    )
    if not destination_path:
        return

    output_box.delete("1.0", tk.END)
    output_box.insert(tk.END, "Starting JSON cleanup...\n\n")
    convert_button.config(state=tk.DISABLED)
    clean_button.config(state=tk.DISABLED)
    add_button.config(state=tk.DISABLED)
    ok_button.config(state=tk.DISABLED)

    messages = Queue()

    def report(message):
        messages.put(("log", message))

    def run():
        try:
            track_count = clean_lastfm_json(
                source_path,
                destination_path,
                progress_callback=report
            )
            messages.put(("result", track_count))
        except Exception as error:
            messages.put(("error", str(error)))
        finally:
            messages.put(("finished", None))

    worker = Thread(target=run)
    worker.start()
    failed = False
    track_count = 0

    def update_output():
        nonlocal failed, track_count

        try:
            while True:
                message_type, message = messages.get_nowait()

                if message_type == "log":
                    follow_output = output_box.yview()[1] >= 0.999
                    output_box.insert(tk.END, message + "\n")
                    if follow_output:
                        output_box.see(tk.END)
                elif message_type == "result":
                    track_count = message
                elif message_type == "error":
                    failed = True
                    output_box.insert(
                        tk.END,
                        f"\n❌ JSON cleanup failed:\n{message}"
                    )
                elif message_type == "finished":
                    if not failed:
                        output_box.insert(
                            tk.END,
                            f"\n✅ Cleaned {track_count:,} tracks.\n"
                            f"Saved to: {os.path.normpath(destination_path)}\n\n"
                            "You can edit this file or select it as the "
                            "Last.fm JSON input."
                        )
                    convert_button.config(state=tk.NORMAL)
                    clean_button.config(state=tk.NORMAL)
                    add_button.config(state=tk.NORMAL)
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

    source_path = filedialog.askopenfilename(
        title="Choose cleaned Last.fm JSON",
        initialdir=os.path.dirname(lastfm_path.get()),
        filetypes=file_types["lastfm"]
    )
    if not source_path:
        return

    source_path = Path(source_path)
    if not messagebox.askyesno(
        "Overwrite cleaned JSON?",
        f"This will overwrite {source_path.name} with the new scrobbles "
        "added. Continue?"
    ):
        return

    try:
        track_count = append_custom_scrobbles(
            source_path,
            source_path,
            pasted_text
        )
    except (OSError, ValueError) as error:
        custom_status.config(text=f"Could not add scrobbles:\n{error}")
        return

    normalized_output_path = os.path.normpath(str(source_path))
    lastfm_path.set(normalized_output_path)
    custom_status.config(
        text=(
            f"Added {track_count:,} scrobbles.\n"
            f"Updated: {normalized_output_path}"
        )
    )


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

        return f"Latest entry: {track_name} | {friendly_time}"

    except Exception as e:
        return f"Error reading XML: {e}"


def toggle_custom_panel():
    if custom_panel.winfo_ismapped():
        custom_panel.pack_forget()
    else:
        # Get the latest scrobble info from the selected XML
        xml_path = playback_path.get().strip()
        latest_info_text = get_latest_xml_entry(xml_path)

        # Update the instruction label dynamically
        custom_instructions.config(
            text=(
                f"{latest_info_text}\n\n"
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
    text=(
        "Choose the three input files with Browse, then click Convert. "
        "To create an editable Last.fm export, select its JSON and click "
        "JSON Cleanup."
    )
)

instructions.pack(anchor="w")

file_types = {
    "lastfm": [("JSON files", "*.json"), ("All files", "*.*")],
    "library": [("Text files", "*.txt"), ("All files", "*.*")],
    "playback": [("XML files", "*.xml"), ("All files", "*.*")],
}

app_directory = application_directory()
lastfm_path = tk.StringVar(
    value=os.path.normpath(os.path.join(app_directory, "lastfm.json"))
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

clean_button = tk.Button(
    buttons_frame,
    text="JSON Cleanup",
    command=clean_json,
    height=2,
    width=20
)
clean_button.pack(side="left", padx=5)

add_button = tk.Button(
    buttons_frame,
    text="Add recent scrobbles",
    command=toggle_custom_panel,
    height=2,
    width=20
)
add_button.pack(side="left", padx=5)

convert_button = tk.Button(
    buttons_frame,
    text="Convert",
    command=convert,
    height=2,
    width=20
)
convert_button.pack(side="left", padx=5)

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
# hidden by default — shown/hidden by the "Add recent scrobbles" button

custom_instructions = tk.Label(
    custom_panel,
    justify="left",
    anchor="w",
    wraplength=850,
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

custom_action_button = tk.Button(
    custom_panel,
    text="Clean and add to JSON",
    command=add_pasted_scrobbles,
    height=2
)
custom_action_button.pack(pady=(10, 5))

custom_status = tk.Label(
    custom_panel,
    justify="left",
    anchor="w",
    wraplength=850
)
custom_status.pack(fill="x")

root.mainloop()
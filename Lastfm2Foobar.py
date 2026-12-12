# Lastfm2Foobar
# Version: 1.3.2
APP_VERSION = "1.3.2"

import sys
import os
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from queue import Empty, Queue
from threading import Thread

from converter import (
    append_custom_scrobbles,
    clean_lastfm_json,
    convert as run_conversion
)


def application_directory():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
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


def copy_selected_text(event):
    event.widget.event_generate("<<Copy>>")
    return "break"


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
    output_path = source_path.with_name(
        f"{source_path.stem}_custom{source_path.suffix}"
    )
    if output_path.exists() and not messagebox.askyesno(
        "Replace custom JSON?",
        f"{output_path.name} already exists. Replace it?"
    ):
        return

    try:
        track_count = append_custom_scrobbles(
            source_path,
            output_path,
            pasted_text
        )
    except (OSError, ValueError) as error:
        custom_status.config(text=f"Could not add scrobbles:\n{error}")
        return

    normalized_output_path = os.path.normpath(str(output_path))
    lastfm_path.set(normalized_output_path)
    custom_status.config(
        text=(
            f"Added {track_count:,} scrobbles.\n"
            f"Saved as: {normalized_output_path}\n"
            "The custom JSON is now selected in the Convert tab."
        )
    )


root = tk.Tk()

root.title(
    f"Last.fm → foobar2000 Playback Statistics Import v{APP_VERSION}"
)
root.iconbitmap(application_resource_path("Lastfm2Foobar.ico"))
root.geometry("900x800")
root.minsize(800, 550)

frame = tk.Frame(root, padx=10, pady=10)
frame.pack(fill="both", expand=True)

title_label = tk.Label(
    frame,
    text="Last.fm → foobar2000 Playback Statistics Import",
    font=("Segoe UI", 12, "bold")
)

title_label.pack(pady=(0, 15))

notebook = ttk.Notebook(frame)
notebook.pack(fill="both", expand=True)

conversion_tab = tk.Frame(notebook, padx=10, pady=10)
custom_tab = tk.Frame(notebook, padx=10, pady=10)
notebook.add(conversion_tab, text="Convert")
notebook.add(custom_tab, text="Add recent scrobbles")

instructions = tk.Label(
    conversion_tab,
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

files_frame = tk.Frame(conversion_tab)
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
    path_entry.bind("<Control-c>", copy_selected_text)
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

buttons_frame = tk.Frame(conversion_tab)
buttons_frame.pack(pady=15)

clean_button = tk.Button(
    buttons_frame,
    text="JSON Cleanup",
    command=clean_json,
    height=2,
    width=20
)
clean_button.pack(side="left", padx=5)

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

output_frame = tk.Frame(conversion_tab)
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
output_box.bind("<Control-c>", copy_selected_text)

output_scrollbar.config(command=output_box.yview)
output_scrollbar.pack(side="right", fill="y")
output_box.pack(side="left", fill="both", expand=True)

output_box.insert(
    tk.END,
    "Ready.\n"
)

custom_instructions = tk.Label(
    custom_tab,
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

custom_text_frame = tk.Frame(custom_tab)
custom_text_frame.pack(fill="both", expand=True)

custom_scrollbar = tk.Scrollbar(custom_text_frame, orient="vertical")
custom_input_box = tk.Text(
    custom_text_frame,
    wrap="word",
    yscrollcommand=custom_scrollbar.set
)
custom_input_box.bind("<Control-c>", copy_selected_text)
custom_scrollbar.config(command=custom_input_box.yview)
custom_scrollbar.pack(side="right", fill="y")
custom_input_box.pack(side="left", fill="both", expand=True)

custom_action_button = tk.Button(
    custom_tab,
    text="Clean and add to JSON",
    command=add_pasted_scrobbles,
    height=2
)
custom_action_button.pack(pady=(10, 5))

custom_status = tk.Label(
    custom_tab,
    justify="left",
    anchor="w",
    wraplength=850
)
custom_status.pack(fill="x")

root.mainloop()
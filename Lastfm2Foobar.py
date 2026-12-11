import sys
import os
import tkinter as tk
from tkinter import filedialog
from queue import Empty, Queue
from threading import Thread

from converter import clean_lastfm_json, convert as run_conversion


def application_directory():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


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
    try:
        track_count = clean_lastfm_json(source_path, destination_path)
    except (OSError, ValueError) as error:
        output_box.insert(tk.END, f"❌ JSON cleaning failed:\n{error}")
        return

    output_box.insert(
        tk.END,
        f"✅ Cleaned {track_count:,} tracks.\n"
        f"Saved to: {os.path.normpath(destination_path)}\n\n"
        "You can edit this file or select it as the Last.fm JSON input."
    )


root = tk.Tk()

root.title("Last.fm → foobar2000")
root.geometry("800x500")
root.resizable(False, False)

frame = tk.Frame(root, padx=10, pady=10)
frame.pack(fill="both", expand=True)

title_label = tk.Label(
    frame,
    text="Last.fm → foobar2000 Playback Statistics Import",
    font=("Segoe UI", 12, "bold")
)

title_label.pack(pady=(0, 15))

instructions = tk.Label(
    frame,
    justify="left",
    text=(
        "Choose the three input files with Browse, then click Convert. "
        "To create an editable Last.fm export, select its JSON and click "
        "Clean JSON."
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

files_frame = tk.Frame(frame)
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

buttons_frame = tk.Frame(frame)
buttons_frame.pack(pady=15)

clean_button = tk.Button(
    buttons_frame,
    text="Clean JSON",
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

output_frame = tk.Frame(frame)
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

root.mainloop()
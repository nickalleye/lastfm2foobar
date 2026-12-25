"""Shared helpers for the Lastfm2Foobar / Lastfm2Strawberry GUIs."""

import json
import os
import sys
import tkinter as tk
from datetime import datetime
from queue import Empty, Queue
from threading import Thread
from tkinter import filedialog

from logic.scrobble_db import add_manual_scrobbles, get_latest_scrobble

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

# json_path -> ((mtime_ns, size), result_text)
_latest_json_cache = {}


def application_directory():
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    # logic/ sits next to the GUI scripts in the project root
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def application_resource_path(filename):
    resource_root = getattr(
        sys,
        "_MEIPASS",
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    )
    return os.path.join(resource_root, "assets", filename)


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
        elif event.keycode == 90:    # physical Z
            event.widget.event_generate("<<Undo>>")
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
    menu.tk_popup(event.x_root, event.y_root)
    return "break"


def format_local_time(unix_ts):
    return datetime.fromtimestamp(int(unix_ts)).strftime("%Y-%m-%d %H:%M:%S")


def get_latest_json_entry(json_path):
    if not json_path or not os.path.isfile(json_path):
        return "No Last.fm JSON selected."

    try:
        stat = os.stat(json_path)
        cache_key = (stat.st_mtime_ns, stat.st_size)
        cached = _latest_json_cache.get(json_path)
        if cached is not None and cached[0] == cache_key:
            return cached[1]

        with open(json_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        if not isinstance(data, list):
            result = "Invalid JSON format."
        else:
            latest = None
            latest_uts = None
            fallback = None
            for group in data:
                if not (
                    isinstance(group, dict)
                    and isinstance(group.get("track"), list)
                ):
                    continue
                for track in group["track"]:
                    if not (
                        isinstance(track, dict)
                        and isinstance(track.get("date"), dict)
                        and track.get("name")
                    ):
                        continue
                    if fallback is None:
                        fallback = track
                    try:
                        uts = int(track["date"]["uts"])
                    except (KeyError, TypeError, ValueError):
                        continue
                    if latest_uts is None or uts > latest_uts:
                        latest_uts = uts
                        latest = track

            chosen = latest if latest is not None else fallback
            if chosen is None:
                result = "No dated tracks found in JSON."
            else:
                artist_field = chosen.get("artist", "")
                if isinstance(artist_field, dict):
                    artist = artist_field.get("#text", "")
                elif isinstance(artist_field, str):
                    artist = artist_field
                else:
                    artist = ""
                title = chosen.get("name", "")
                if latest_uts is not None:
                    date_text = format_local_time(latest_uts)
                else:
                    date_text = chosen["date"].get("#text", "")
                track_info = " - ".join(v for v in (artist, title) if v)
                result = f"Latest entry (json): {track_info} | {date_text}"

        _latest_json_cache[json_path] = (cache_key, result)
        return result

    except Exception as e:  # noqa: BLE001 - return the read error to the UI
        return f"Error reading JSON: {e}"


def get_latest_scrobble_db_entry(db_path):
    if not db_path or not os.path.isfile(db_path):
        return "No Scrobble database selected."

    try:
        latest = get_latest_scrobble(db_path)
        if latest is None:
            return "No scrobbles found in scrobble DB."

        friendly_time = format_local_time(latest["uts"])
        track_info = " - ".join(
            v for v in (latest["artist"], latest["title"]) if v
        )
        return f"Latest entry (local DB): {track_info} | {friendly_time}"

    except Exception as e:  # noqa: BLE001 - return the read error to the UI
        return f"Error reading scrobble DB: {e}"


def add_pasted_scrobbles_ui(input_box, status_label, db_path_variable):
    pasted_text = input_box.get("1.0", "end-1c")
    if not pasted_text.strip():
        status_label.config(text="Paste scrobbles into the text box first.")
        return

    db_value = db_path_variable.get().strip()
    if not db_value:
        status_label.config(text="Select a Scrobble database path first.")
        return

    try:
        result = add_manual_scrobbles(db_value, pasted_text)
    except (OSError, ValueError) as error:
        status_label.config(text=f"Could not add scrobbles:\n{error}")
        return

    normalized_db_path = os.path.normpath(db_value)
    log_path = result.get("log")
    log_line = ""
    if log_path:
        log_line = chr(10) + "Log: " + str(log_path)
    status_label.config(
        text=(
            f"Added {result['inserted']:,} scrobbles "
            f"({result['skipped']:,} already present).\n"
            f"Database: {normalized_db_path}"
            f"{log_line}"
        )
    )


def run_background_task(
    root,
    output_box,
    buttons,
    task,
    error_title,
    success_message=None
):
    """Run task(report) in a worker thread and stream its log into output_box.

    All action buttons are disabled while the task runs and re-enabled once
    it finishes. ``success_message(result)`` is optional and may return a
    line to append after a successful run.
    """
    messages = Queue()

    def report(message):
        messages.put(("log", message))

    def run():
        try:
            result = task(report)
            messages.put(("result", result))
        except Exception as error:  # noqa: BLE001 - worker boundary: forward to the UI thread
            messages.put(("error", str(error)))
        finally:
            messages.put(("finished", None))

    def set_buttons(state):
        for button in buttons:
            button.config(state=state)

    set_buttons(tk.DISABLED)
    Thread(target=run).start()
    failed = False
    result = None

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
                        f"\n❌ {error_title}:\n{message}"
                    )
                elif message_type == "finished":
                    if not failed and success_message is not None:
                        message_text = success_message(result)
                        if message_text:
                            output_box.insert(tk.END, "\n" + message_text)
                    set_buttons(tk.NORMAL)
                    output_box.see(tk.END)
                    return
        except Empty:
            pass

        root.after(100, update_output)

    root.after(100, update_output)

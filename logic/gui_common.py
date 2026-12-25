"""Shared helpers for the Lastfm2Foobar / Lastfm2Strawberry GUIs."""

import json
import os
import sys
import tkinter as tk
from datetime import datetime
from queue import Empty, Queue
from threading import Thread
from tkinter import filedialog, messagebox

from logic.change_log import (
    application_directory,  # noqa: F401 - re-exported for callers
    format_unix_time,
)
from logic.converter import normalize_pasted_text
from logic.scrobble_db import (
    add_manual_scrobbles,
    backfill_albums,
    build_album_lookup,
    get_latest_scrobble,
    import_lastfm_json,
)

# json_path -> ((mtime_ns, size), result_text)
_latest_json_cache = {}
# db_path -> ((mtime_ns, size), result_text)
_latest_db_cache = {}


def _append_log(output_box, message):
    """Append a message as a new line in the log text box."""
    if output_box.get("end-2c", "end-1c") != "\n":
        output_box.insert(tk.END, "\n")
    output_box.insert(tk.END, message + "\n")
    output_box.see(tk.END)


def application_resource_path(filename):
    resource_root = getattr(
        sys,
        "_MEIPASS",
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    )
    return os.path.join(resource_root, "assets", filename)


def set_window_icon(root, png_name=None, ico_name=None):
    """Set the window icon cross-platform; do nothing on unsupported setups."""
    try:
        if png_name:
            photo_path = application_resource_path(png_name)
            if os.path.isfile(photo_path):
                icon = tk.PhotoImage(file=photo_path)
                root.iconphoto(True, icon)
                # keep a reference so the image is not garbage-collected
                root._icon_image = icon
                return
        if ico_name and os.name == "nt":
            root.iconbitmap(application_resource_path(ico_name))
    except Exception:  # noqa: BLE001, S110 - icon is optional
        pass


def browse_for_file(variable, title, filetypes):
    path = filedialog.askopenfilename(
        title=title,
        filetypes=filetypes
    )
    if path:
        variable.set(os.path.normpath(path))


def handle_ctrl_keys(event):
    if event.state & 0x4:
        keysym = event.keysym.lower()
        if keysym == "c":
            event.widget.event_generate("<<Copy>>")
            return "break"
        elif keysym == "v":
            event.widget.event_generate("<<Paste>>")
            return "break"
        elif keysym == "z":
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
    return format_unix_time(int(unix_ts))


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
        stat = os.stat(db_path)
        cache_key = (stat.st_mtime_ns, stat.st_size)
        cached = _latest_db_cache.get(db_path)
        if cached is not None and cached[0] == cache_key:
            return cached[1]

        latest = get_latest_scrobble(db_path)
        if latest is None:
            result = "No scrobbles found in scrobble DB."
        else:
            friendly_time = format_local_time(latest["uts"])
            track_info = " - ".join(
                v for v in (latest["artist"], latest["title"]) if v
            )
            result = (
                f"Latest entry (local DB): {track_info} | {friendly_time}"
            )

        _latest_db_cache[db_path] = (cache_key, result)
        return result

    except Exception as e:  # noqa: BLE001 - return the read error to the UI
        return f"Error reading scrobble DB: {e}"


def normalize_pasted_text_ui(
    input_box,
    output_box,
    db_path_variable=None,
    library_variable=None,
    strawberry_variable=None,
):
    pasted_text = input_box.get("1.0", "end-1c")
    if not pasted_text.strip():
        _append_log(output_box, "Paste scrobbles into the text box first.")
        return
    album_lookup = None
    db_value = db_path_variable.get().strip() if db_path_variable else ""
    library_value = (
        library_variable.get().strip() if library_variable else ""
    )
    strawberry_value = (
        strawberry_variable.get().strip() if strawberry_variable else ""
    )
    if db_value or library_value or strawberry_value:
        album_lookup = build_album_lookup(
            db_path=db_value or None,
            library_path=library_value or None,
            strawberry_db_path=strawberry_value or None,
        )
    try:
        normalized = normalize_pasted_text(
            pasted_text, album_lookup=album_lookup
        )
    except ValueError as error:
        _append_log(output_box, f"Could not normalize text:\n{error}")
        return
    input_box.delete("1.0", tk.END)
    input_box.insert("1.0", normalized)
    count = len(normalized.splitlines())
    _append_log(output_box, f"Normalized {count} scrobble(s).")


def backfill_albums_ui(
    root, output_box, buttons, db_path_variable,
    library_variable=None, strawberry_variable=None,
):
    db_value = db_path_variable.get().strip()
    if not db_value:
        _append_log(output_box, "Select a Scrobble database path first.")
        return
    library_value = (
        library_variable.get().strip() if library_variable else ""
    )
    strawberry_value = (
        strawberry_variable.get().strip() if strawberry_variable else ""
    )

    _append_log(output_box, "Backfilling albums...")
    run_background_task(
        root,
        output_box,
        buttons,
        lambda report: backfill_albums(
            db_value,
            library_path=library_value or None,
            strawberry_db_path=strawberry_value or None,
            progress_callback=report,
        ),
        "Album backfill failed",
        success_message=lambda result: (
            f"✅ Albums filled in {result.get('filled', 0):,} of "
            f"{result.get('empty', 0):,} scrobbles without one.\n"
            + (
                f"Log: {result['log']}" if result.get("log") else ""
            )
        ),
    )


def add_pasted_scrobbles_ui(
    root, input_box, output_box, buttons, db_path_variable,
):
    pasted_text = input_box.get("1.0", "end-1c")
    if not pasted_text.strip():
        _append_log(output_box, "Paste scrobbles into the text box first.")
        return

    db_value = db_path_variable.get().strip()
    if not db_value:
        _append_log(output_box, "Select a Scrobble database path first.")
        return

    run_background_task(
        root,
        output_box,
        buttons,
        lambda report: add_manual_scrobbles(
            db_value, pasted_text, progress_callback=report
        ),
        "Could not add scrobbles",
        success_message=lambda result: (
            f"Added {result['inserted']:,} scrobbles "
            f"({result['skipped']:,} already present).\n"
            f"Database: {os.path.normpath(db_value)}\n"
            + (
                f"Log: {result['log']}" if result.get("log") else ""
            )
        ),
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


def _confirm_older_conversion(
    root, source_uts, target_uts, target_name, target_label
):
    """Ask before converting when the player is newer than the local DB.

    Returns ``True`` when the user proceeds (or there is nothing to warn
    about), ``False`` when the decision is cancelled.
    """
    if not (
        source_uts is not None
        and target_uts is not None
        and target_uts > source_uts
    ):
        return True
    source_time = datetime.fromtimestamp(source_uts).strftime(
        "%Y-%m-%d %H:%M:%S"
    )
    target_time = datetime.fromtimestamp(target_uts).strftime(
        "%Y-%m-%d %H:%M:%S"
    )
    return messagebox.askyesno(
        "Confirm conversion",
        f"The {target_name} has a newer play than the local DB.\n\n"
        f"Local DB latest: {source_time}\n"
        f"{target_label} latest: {target_time}\n\n"
        "Converting may overwrite newer player data with older data.\n"
        "Continue anyway?",
        default=messagebox.NO,
        parent=root,
    )


def _validate_selected_files(output_box, selected_files):
    """Return ``True`` if every selected file path is set and exists.

    ``selected_files`` maps a display name to a file path. Missing or
    nonexistent paths are reported into ``output_box``.
    """
    missing = [name for name, path in selected_files.items() if not path]
    invalid = [
        name for name, path in selected_files.items()
        if path and not os.path.isfile(path)
    ]
    if not missing and not invalid:
        return True
    issues = []
    if missing:
        issues.append("Select a file for: " + ", ".join(missing))
    if invalid:
        issues.append("File not found for: " + ", ".join(invalid))
    output_box.insert(tk.END, "\n".join(issues))
    return False


def run_convert_flow(
    root,
    output_box,
    buttons,
    custom_panel,
    target_label,
    target_name,
    target_timestamp,
    task,
    success_text,
    error_title,
    selected_files,
    target_key,
):
    """Shared implementation of the two *Convert* button handlers.

    Validates the selected files, warns when the player is newer than the
    local database, then runs ``task(report)`` in a worker thread.
    ``selected_files`` maps display names to paths and ``target_key`` is
    the display name of the player file.
    """
    output_box.delete("1.0", tk.END)
    if custom_panel.winfo_ismapped():
        custom_panel.pack_forget()
    if not _validate_selected_files(output_box, selected_files):
        return

    try:
        source_latest = get_latest_scrobble(selected_files["Scrobble database"])
        source_uts = source_latest["uts"] if source_latest else None
        target_uts = target_timestamp(selected_files[target_key])
    except Exception:  # noqa: BLE001 - UI boundary: show no timestamps instead of crashing
        source_uts = None
        target_uts = None

    if not _confirm_older_conversion(
        root, source_uts, target_uts, target_name, target_label
    ):
        output_box.delete("1.0", tk.END)
        output_box.insert(
            tk.END,
            f"Conversion cancelled: the local DB is older than the "
            f"{target_name}.",
        )
        return

    output_box.insert(tk.END, "Starting conversion...\n\n")
    run_background_task(
        root,
        output_box,
        buttons,
        task,
        error_title,
        success_message=lambda result: success_text,
    )


def run_import_json_flow(
    root,
    output_box,
    buttons,
    source_variable,
    target_variable,
):
    """Shared implementation of the JSON import button handler."""
    source_path = source_variable.get().strip()
    db_value = target_variable.get().strip()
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
    run_background_task(
        root,
        output_box,
        buttons,
        lambda report: import_lastfm_json(
            source_path, db_value, progress_callback=report
        ),
        "JSON import failed",
        success_message=lambda result: (
            f"✅ Import finished.\n"
            f"New: {result.get('inserted', 0):,}, "
            f"updated: {result.get('overwritten', 0):,}, "
            f"unchanged: {result.get('skipped', 0):,}.\n"
            f"Database: {os.path.normpath(db_value)}\n"
        ),
    )


def run_player_sync_flow(
    root,
    output_box,
    buttons,
    scrobble_db_variable,
    player_sources,
    progress_label,
    merge_function,
    merge_args,
):
    """Shared implementation of the player sync button handler.

    ``player_sources`` is a list of ``(variable, missing_message)`` pairs
    that must all be set to existing files. ``merge_args()`` returns the
    positional arguments (after the scrobble database path) for
    ``merge_function(*args, progress_callback=...)``. ``progress_label``
    is used in the log line.
    """
    scrobble_db_value = scrobble_db_variable.get().strip()
    if not scrobble_db_value:
        output_box.delete("1.0", tk.END)
        output_box.insert(tk.END, "Select a Scrobble database path first.")
        return
    for variable, missing_message in player_sources:
        value = variable.get().strip()
        if not value or not os.path.isfile(value):
            output_box.delete("1.0", tk.END)
            output_box.insert(tk.END, missing_message)
            return

    merge_arguments = merge_args()
    output_box.delete("1.0", tk.END)
    output_box.insert(tk.END, f"Reading {progress_label} statistics...\n\n")
    run_background_task(
        root,
        output_box,
        buttons,
        lambda report: merge_function(
            scrobble_db_value,
            *merge_arguments,
            progress_callback=report,
        ),
        "Player sync failed",
        success_message=lambda result: (
            f"✅ Player statistics updated "
            f"({result.get('updated', 0):,} tracks).\n"
        ),
    )

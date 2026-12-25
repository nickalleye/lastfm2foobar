# Lastfm2Foobar
# Version: 2.0.0
APP_VERSION = "2.0.0"

import html
import os
import tkinter as tk
from datetime import datetime

from logic.change_log import userdata_directory
from logic.converter import (
    _XML_ENTRY_RE,
    _XML_FIRST_RE,
    _XML_LAST_RE,
)
from logic.converter import convert as run_conversion
from logic.gui_common import (
    add_pasted_scrobbles_ui,
    backfill_albums_ui,
    browse_for_file,
    get_latest_json_entry,
    get_latest_scrobble_db_entry,
    handle_ctrl_keys,
    normalize_pasted_text_ui,
    run_convert_flow,
    run_import_json_flow,
    run_player_sync_flow,
    set_window_icon,
    show_context_menu,
)
from logic.scrobble_db import (
    SCROBBLE_DB,
    merge_foobar_stats,
)
from logic.session_history import begin_session, undo_all


def convert():
    selected_files = {
        "Scrobble database": db_path.get().strip(),
        "Library export": library_path.get().strip(),
        "Playback Statistics XML": playback_path.get().strip(),
    }
    run_convert_flow(
        root,
        output_box,
        action_buttons,
        custom_panel,
        "Foobar XML",
        "foobar2000 XML",
        get_latest_xml_timestamp,
        lambda report: run_conversion(
            db_path=selected_files["Scrobble database"],
            library_path=selected_files["Library export"],
            playback_path=selected_files["Playback Statistics XML"],
            progress_callback=report,
        ),
        "✅ Conversion completed successfully.",
        "Conversion failed",
        selected_files,
        "Playback Statistics XML",
    )


def import_json():
    run_import_json_flow(
        root, output_box, action_buttons, lastfm_path, db_path
    )


def sync_player():
    run_player_sync_flow(
        root,
        output_box,
        action_buttons,
        db_path,
        [
            (library_path, "Select a valid Library export file first."),
            (playback_path, "Select a valid Playback Statistics XML first."),
        ],
        "foobar2000",
        merge_foobar_stats,
        lambda: (library_path.get().strip(), playback_path.get().strip()),
    )


def add_pasted_scrobbles():
    add_pasted_scrobbles_ui(
        root, custom_input_box, output_box, action_buttons, db_path
    )


# xml_path -> ((mtime_ns, size), (entries, latest_time, latest_path))
_latest_xml_cache = {}


def _read_latest_xml_entry(xml_path):
    try:
        stat = os.stat(xml_path)
        cache_key = (stat.st_mtime_ns, stat.st_size)
    except OSError:
        cache_key = None
    if cache_key is not None:
        cached = _latest_xml_cache.get(xml_path)
        if cached is not None and cached[0] == cache_key:
            return cached[1]

    with open(xml_path, "r", encoding="utf-8", errors="ignore") as f:
        xml_text = f.read()

    entries = _XML_ENTRY_RE.findall(xml_text)
    latest_time = 0
    latest_path = None
    for attrs, path in entries:
        # Look for LastPlayed, fallback to FirstPlayed
        time_match = _XML_LAST_RE.search(attrs) or _XML_FIRST_RE.search(attrs)
        if time_match:
            filetime = int(time_match.group(1))
            # Convert Windows FILETIME to Unix timestamp
            unix_ts = (filetime // 10000000) - 11644473600
            if unix_ts > latest_time:
                latest_time = unix_ts
                latest_path = path
    result = (entries, latest_time, latest_path)
    if cache_key is not None:
        _latest_xml_cache[xml_path] = (cache_key, result)
    return result


def get_latest_xml_timestamp(xml_path):
    if not xml_path or not os.path.isfile(xml_path):
        return None
    try:
        entries, latest_time, latest_path = _read_latest_xml_entry(xml_path)
    except Exception:  # noqa: BLE001 - any read error means "no latest entry"
        return None
    if not entries or latest_path is None:
        return None
    return latest_time


def get_latest_xml_entry(xml_path):
    if not xml_path or not os.path.isfile(xml_path):
        return "No Playback Statistics XML selected."

    try:
        entries, latest_time, latest_path = _read_latest_xml_entry(xml_path)
        if not entries:
            return "No entries found in the XML."
        if latest_path is None:
            return "No played tracks found in the XML."

        # Format local time from the Unix timestamp
        local_dt = datetime.fromtimestamp(latest_time)
        friendly_time = local_dt.strftime("%Y-%m-%d %H:%M:%S")

        # Extract filename from the path and decode XML entities (e.g., &apos;)
        raw_name = os.path.basename(latest_path.replace("\\", "/"))
        track_name = html.unescape(os.path.splitext(raw_name)[0])

        return f"Latest entry (xml): {track_name} | {friendly_time}"

    except Exception as e:  # noqa: BLE001 - surface the error in the UI
        return f"Error reading XML: {e}"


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
            "Paste your recent scrobbles from last.fm as text here:"
        )
    )


def revert_recent_changes():
    output_box.delete("1.0", tk.END)
    try:
        labels = undo_all()
    except Exception as error:  # noqa: BLE001 - report revert failure in the output box
        output_box.insert(tk.END, f"❌ Revert failed:\n{error}")
        return
    if not labels:
        output_box.insert(
            tk.END,
            "Nothing to revert: no changes have been made in this session."
        )
        return
    output_box.insert(tk.END, "Session changes reverted:\n\n")
    for label in labels:
        output_box.insert(tk.END, f"  {label} reverted\n")
    output_box.insert(tk.END, "\nAll files restored to their session start state.")
    refresh_latest_info()


def toggle_custom_panel():
    if custom_panel.winfo_ismapped():
        custom_panel.pack_forget()
    else:
        refresh_latest_info()
        # Show the panel
        custom_panel.pack(fill="both", expand=True, pady=(8, 0), before=output_frame)


def main():
    global root, frame, title_label, main_frame, instructions
    global files_frame, lastfm_path, db_path, library_path, playback_path
    global buttons_frame, import_button, add_button, convert_button
    global ok_button, output_frame, output_text_frame, output_scrollbar
    global output_box, custom_panel, custom_instructions, custom_text_frame
    global custom_scrollbar, custom_input_box, custom_buttons_frame
    global normalize_button, custom_action_button, sync_button
    global backfill_button, right_actions_frame, revert_button
    global custom_update_button, collapse_button, action_buttons

    root = tk.Tk()
    begin_session()

    root.title(
        f"Last.fm → foobar2000 v{APP_VERSION}"
    )
    set_window_icon(root, png_name="Lastfm2Foobar.png", ico_name="Lastfm2Foobar.ico")

    root.geometry("1050x850")
    root.minsize(1050, 550)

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
            "click Convert Local DB > Foobar to update Playback Statistics. "
            "Use Sync from Foobar to pull newer live play counts from foobar2000."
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

    userdata = userdata_directory()
    lastfm_path = tk.StringVar(
        value=os.path.normpath(os.path.join(userdata, "lastfm.json"))
    )
    db_path = tk.StringVar(
        value=os.path.normpath(os.path.join(userdata, SCROBBLE_DB))
    )
    library_path = tk.StringVar(
        value=os.path.normpath(os.path.join(userdata, "library.txt"))
    )
    playback_path = tk.StringVar(
        value=os.path.normpath(
            os.path.join(userdata, "playback_statistics.xml")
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
        text="Import JSON > Local DB",
        command=import_json,
        height=1,
        padx=8
    )
    import_button.pack(side="left", padx=3)

    add_button = tk.Button(
        buttons_frame,
        text="Add to local DB",
        command=toggle_custom_panel,
        height=1,
        padx=8
    )
    add_button.pack(side="left", padx=3)

    convert_button = tk.Button(
        buttons_frame,
        text="Convert Local DB > Foobar",
        command=convert,
        height=1,
        padx=8
    )
    convert_button.pack(side="left", padx=3)

    ok_button = tk.Button(
        buttons_frame,
        text="OK",
        command=root.destroy,
        height=1,
        padx=8,
        state=tk.DISABLED
    )
    ok_button.pack(side="left", padx=5)

    output_frame = tk.Frame(main_frame)
    output_frame.pack(fill="both", expand=True)

    output_text_frame = tk.Frame(output_frame)
    output_text_frame.pack(fill="both", expand=True)

    output_scrollbar = tk.Scrollbar(
        output_text_frame,
        orient="vertical"
    )

    output_box = tk.Text(
        output_text_frame,
        width=100,
        height=18,
        undo=True,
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
        anchor="w"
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
        undo=True,
        yscrollcommand=custom_scrollbar.set
    )
    custom_input_box.bind("<Key>", handle_ctrl_keys)
    custom_input_box.bind("<Button-3>", show_context_menu)
    custom_scrollbar.config(command=custom_input_box.yview)
    custom_scrollbar.pack(side="right", fill="y")
    custom_input_box.pack(side="left", fill="both", expand=True)

    custom_buttons_frame = tk.Frame(custom_panel)
    custom_buttons_frame.pack(pady=(10, 5))

    normalize_button = tk.Button(
        custom_buttons_frame,
        text="Normalize text",
        command=lambda: normalize_pasted_text_ui(
            custom_input_box, output_box, db_path, library_path
        ),
        height=1,
        padx=8
    )

    custom_action_button = tk.Button(
        custom_buttons_frame,
        text="Add Manually",
        command=add_pasted_scrobbles,
        height=1,
        padx=8
    )

    sync_button = tk.Button(
        custom_buttons_frame,
        text="Sync from Foobar",
        command=sync_player,
        height=1,
        padx=8
    )

    backfill_button = tk.Button(
        custom_buttons_frame,
        text="Normalize albums in local BD",
        command=lambda: backfill_albums_ui(
            root, output_box, action_buttons, db_path, library_path
        ),
        height=1,
        padx=8
    )

    right_actions_frame = tk.Frame(custom_buttons_frame)
    right_actions_frame.grid(row=1, column=0, columnspan=4, pady=2)

    revert_button = tk.Button(
        right_actions_frame,
        text="Revert",
        command=revert_recent_changes,
        height=1,
        padx=8
    )

    custom_update_button = tk.Button(
        right_actions_frame,
        text="Refresh",
        command=refresh_latest_info,
        height=1,
        padx=8
    )

    collapse_button = tk.Button(
        right_actions_frame,
        text="↑",
        command=toggle_custom_panel,
        height=1,
        padx=8
    )

    # two centered rows: the manual-scrobble actions on top, session/panel
    # controls underneath as one centered block
    for column, button in enumerate((
        normalize_button, custom_action_button,
        sync_button, backfill_button,
    )):
        button.grid(row=0, column=column, padx=4, pady=2)

    for column, button in enumerate(
        (revert_button, custom_update_button, collapse_button)
    ):
        button.grid(row=0, column=column, padx=4, pady=2)

    custom_buttons_frame.columnconfigure(0, weight=1)
    action_buttons = (
        convert_button,
        import_button,
        add_button,
        sync_button,
        normalize_button,
        custom_action_button,
        backfill_button,
        revert_button
    )

    root.mainloop()

if __name__ == "__main__":
    main()

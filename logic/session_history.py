"""Session undo history for the Lastfm2Foobar GUI.

Every mutating operation (manual add, foobar sync, conversion, JSON import,
Strawberry sync) records an undo entry here *before* it changes any file.
An entry holds the exact previous contents of every file the operation is
about to touch:

- automatic database operations (manual add, sync, import) snapshot
  ``scrobbles.db`` into ``session_history/backups/``
- operations that regenerate ``playback_statistics_import.xml`` snapshot
  that file as well (it may not exist yet)
- ``sync_strawberry`` already creates its own backup; the entry only points
  at that file instead of duplicating it

One session is one application run. Opening the GUI starts a fresh
history, so "Revert recent changes" only ever undoes what happened in the
current session. Reverting unwinds the stack from the newest operation to
the oldest, restoring the snapshotted files in reverse order.

Stored entries are JSON files in ``session_history/``:

    history_<timestamp>_<nnnn>.json
"""
import json
import os
import shutil
from datetime import datetime
from pathlib import Path

from logic.change_log import history_directory

BACKUPS_DIRECTORY = "backups"
_entries = []
_counter = 0


def begin_session():
    """Start a new undo session, discarding any recorded operations."""
    global _entries, _counter
    _entries = []
    _counter = 0


def _backups_directory():
    directory = history_directory() / BACKUPS_DIRECTORY
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _next_entry_path():
    global _counter
    _counter += 1
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    stem = f"history_{stamp}_{_counter:04d}"
    candidate = history_directory() / f"{stem}.json"
    suffix = 2
    while candidate.exists():
        candidate = history_directory() / f"{stem}_{suffix}.json"
        suffix += 1
    return candidate


def _snapshot_file(source, sequence):
    source_path = Path(source).resolve()
    if not source_path.exists():
        return {"path": str(source_path), "backup": None, "existed": False}
    backup_name = f"{sequence:04d}_{source_path.name}"
    backup_path = _backups_directory() / backup_name
    shutil.copy2(source_path, backup_path)
    return {
        "path": str(source_path),
        "backup": str(backup_path),
        "existed": True,
    }


def record_operation(label, files=(), backups=()):
    """Snapshot ``files`` now and remember how to undo this operation.

    ``files`` are paths snapshotted by this module; ``backups`` are
    ``(original_path, existing_backup_path)`` pairs created elsewhere.
    Returns the stored entry, or ``None`` if there is nothing to undo.
    """
    entries = []
    for path in files:
        entries.append(_snapshot_file(path, len(entries)))
    for path, backup in backups:
        entries.append({
            "path": str(Path(path).resolve()),
            "backup": str(Path(backup).resolve()),
            "existed": True,
        })
    if not entries:
        return None
    entry = {
        "label": label,
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "files": entries,
    }
    entry_path = _next_entry_path()
    entry["entry_file"] = str(entry_path)
    entry_path.write_text(
        json.dumps(entry, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    _entries.append(entry)
    return entry


def discard_operation(entry):
    """Drop an undo entry when the operation made no changes."""
    if entry is None:
        return
    if entry in _entries:
        _entries.remove(entry)
    entry_file = entry.get("entry_file")
    if entry_file:
        Path(entry_file).unlink(missing_ok=True)
    allowed = _backups_directory().resolve()
    for item in entry["files"]:
        backup = item.get("backup")
        if not backup:
            continue
        backup_path = Path(backup).resolve()
        if allowed in backup_path.parents:
            backup_path.unlink(missing_ok=True)


def _restore_file(item):
    target = Path(item["path"])
    if item["existed"]:
        backup_path = item.get("backup")
        if not backup_path or not Path(backup_path).is_file():
            raise FileNotFoundError(
                f"Backup for {target} is missing: {backup_path}"
            )
        # copy to a temp file first so a half-done copy cannot truncate
        # the original
        temporary = target.with_name(target.name + ".revert_tmp")
        shutil.copy2(backup_path, temporary)
        os.replace(temporary, target)
    else:
        target.unlink(missing_ok=True)


def undo_last():
    """Undo the most recent recorded operation.

    Returns the label of the undone operation, or ``None`` when there is
    nothing left to undo.
    """
    if not _entries:
        return None
    entry = _entries.pop()
    for item in entry["files"]:
        _restore_file(item)
    entry_file = entry.get("entry_file")
    if entry_file:
        Path(entry_file).unlink(missing_ok=True)
    allowed = _backups_directory().resolve()
    for item in entry["files"]:
        backup = item.get("backup")
        if not backup:
            continue
        backup_path = Path(backup).resolve()
        if allowed in backup_path.parents:
            backup_path.unlink(missing_ok=True)
    return entry["label"]


def undo_all():
    """Undo every recorded operation, newest first, returning their labels."""
    labels = []
    while True:
        label = undo_last()
        if label is None:
            return labels
        labels.append(label)

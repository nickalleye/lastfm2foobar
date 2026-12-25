"""
Sync play counts from scrobbles.db into Strawberry's SQLite database.
Run with Strawberry closed. Backup strawberry.db first.
"""
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

from logic.change_log import (
    format_unix_time,
    make_log_path,
    numbered,
    userdata_directory,
    write_log,
)
from logic.converter import make_track_key
from logic.scrobble_db import load_stats
from logic.session_history import discard_operation, record_operation


def sync_strawberry(
    scrobble_db_path,
    strawberry_db_path,
    progress_callback=None,
    dry_run=False,
    backup_dir=None,
):
    def log(*values):
        if progress_callback is None:
            print(*values)
        else:
            progress_callback(" ".join(str(v) for v in values))

    stats = load_stats(scrobble_db_path)
    log("Loaded scrobble stats:", len(stats))
    db_path_obj = Path(strawberry_db_path)
    backup_path = None
    operation = None
    if not dry_run:
        # Create a timestamped backup of the database before modifying it
        if backup_dir is None:
            backup_dir = userdata_directory() / "db_backups"
        backup_dir = Path(backup_dir)
        backup_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = backup_dir / f"{db_path_obj.stem}_{timestamp}{db_path_obj.suffix}"
        shutil.copy2(db_path_obj, backup_path)
        log(f"Backup created: {backup_path}")
        operation = record_operation(
            "Strawberry sync",
            backups=((db_path_obj, backup_path),),
        )

    conn = sqlite3.connect(db_path_obj)
    cur = conn.cursor()

    cur.execute("SELECT ROWID, artist, album, title, playcount, lastplayed FROM songs")
    rows = cur.fetchall()
    log("Strawberry songs:", len(rows))

    updated = 0
    unmatched = 0
    changes = []
    updates = []

    for rowid, artist, album, title, playcount, lastplayed in rows:
        key = make_track_key(artist or "", title or "")
        track_stats = stats.get(key)

        if track_stats is None:
            unmatched += 1
            continue

        new_count = track_stats["count"]
        new_last = track_stats["last"] if track_stats["last"] is not None else -1

        if playcount != new_count or lastplayed != new_last:
            changes.append(
                f"{artist} - {title}: "
                f"playcount {playcount} -> {new_count}, "
                f"lastplayed {format_unix_time(lastplayed)} -> "
                f"{format_unix_time(new_last)}"
            )
            if not dry_run:
                updates.append((new_count, new_last, rowid))
            updated += 1

    if not dry_run and updates:
        cur.executemany(
            "UPDATE songs SET playcount = ?, lastplayed = ? WHERE ROWID = ?",
            updates,
        )

    if not dry_run:
        conn.commit()
    conn.close()

    if not dry_run and updated == 0:
        discard_operation(operation)

    details_section = [
        "Files:",
        "",
        f"Strawberry database: {db_path_obj.resolve()}",
        f"Scrobble database: {Path(scrobble_db_path).resolve()}",
        f"Backup created: {backup_path if backup_path else 'none (dry run)'}",
    ]
    summary_section = [
        "Summary:",
        "",
        f"Strawberry songs scanned: {len(rows):,}",
        f"Matched and updated: {updated:,}",
        f"Unmatched (no Last.fm stats): {unmatched:,}",
        f"Dry run: {'yes' if dry_run else 'no'}",
    ]
    changes_section = ["Updated tracks:", ""]
    if changes:
        changes_section.extend(numbered(changes))
    else:
        changes_section.append("No tracks updated.")
    log_path = None
    if not dry_run:
        log_path = write_log(
            make_log_path("strawberry_sync_log"),
            "Strawberry database change log",
            [details_section, summary_section, changes_section],
        )

    log(f"Matched and updated: {updated}")
    log(f"Unmatched (no Last.fm stats): {unmatched}")
    for line in changes[:50]:
        log(" ", line)
    if len(changes) > 50:
        log(f"  ... and {len(changes) - 50} more")
    if log_path is not None:
        log(f"Created log: {log_path}")

    return {
        "updated": updated,
        "unmatched": unmatched,
        "changes": len(changes),
        "log": str(log_path) if log_path is not None else None,
    }

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python3 sync_strawberry.py scrobbles.db strawberry.db [--dry-run]")
        sys.exit(1)

    scrobble_db_path = sys.argv[1]
    strawberry_db_path = sys.argv[2]
    dry_run = "--dry-run" in sys.argv

    sync_strawberry(scrobble_db_path, strawberry_db_path, dry_run=dry_run)
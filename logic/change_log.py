"""Per-operation change logs for database and XML files.

Every operation that modifies the scrobble database, a player database or
the generated Playback Statistics XML writes a timestamped text file into
the logs folder next to the application. The log lists a summary and every
track that was added or changed, so the result of an operation can be
reviewed afterwards.
"""
import os
import sys
from datetime import datetime
from pathlib import Path

LOGS_DIRECTORY_ENV = "LASTFM2FOOBAR_LOGS_DIR"
HISTORY_DIRECTORY_ENV = "LASTFM2FOOBAR_HISTORY_DIR"


def application_directory():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    # logic/ sits next to the GUI scripts in the project root
    return Path(__file__).resolve().parent.parent


_userdata_ready = False


def userdata_directory():
    global _userdata_ready
    directory = application_directory() / "userdata"
    if not _userdata_ready:
        directory.mkdir(parents=True, exist_ok=True)
        _write_userdata_readme(directory)
        _userdata_ready = True
    return directory


USERDATA_README_NAME = "PUT_FILES_HERE.txt"
USERDATA_README_TEXT = (
    "Put your source files into this folder.\n"
    "The app looks for them here by default:\n"
    "\n"
    "  lastfm.json                  Last.fm export (JSON)\n"
    "  scrobbles.db                 scrobble database (SQLite)\n"
    "  library.txt                  library export (text)\n"
    "  playback_statistics.xml      Playback Statistics XML\n"
    "\n"
    "Generated files appear next to them:\n"
    "\n"
    "  playback_statistics_import.xml   converted output\n"
    "  logs/                             operation logs\n"
    "  session_history/                  undo snapshots\n"
    "  db_backups/                       player database backups\n"
)


def _write_userdata_readme(directory):
    readme = directory / USERDATA_README_NAME
    if readme.exists():
        return
    try:
        readme.write_text(USERDATA_README_TEXT, encoding="utf-8")
    except OSError:
        pass


def logs_directory():
    override = os.environ.get(LOGS_DIRECTORY_ENV)
    directory = (
        Path(override) if override
        else userdata_directory() / "logs"
    )
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def history_directory():
    override = os.environ.get(HISTORY_DIRECTORY_ENV)
    directory = (
        Path(override) if override
        else userdata_directory() / "session_history"
    )
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def make_log_path(prefix, timestamp=None):
    """Return a timestamped log path in the logs folder.

    If a file with the same name already exists (for example when two
    operations run within the same second), a numeric suffix is added.
    """
    directory = logs_directory()
    stamp = (timestamp or datetime.now()).strftime("%Y%m%d_%H%M%S")
    stem = f"{prefix}_{stamp}"
    candidate = directory / f"{stem}.txt"
    suffix = 2
    while candidate.exists():
        candidate = directory / f"{stem}_{suffix}.txt"
        suffix += 1
    return candidate


def format_unix_time(unix_ts):
    if unix_ts is None:
        return "never"
    try:
        numeric = int(unix_ts)
    except (TypeError, ValueError):
        return "unknown"
    if numeric <= 0:
        return "never"
    return datetime.fromtimestamp(numeric).strftime("%Y-%m-%d %H:%M:%S")


def numbered(lines):
    return [
        f"{index} - {line}"
        for index, line in enumerate(lines, start=1)
    ]


def write_log(log_path, title, sections, timestamp=None):
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    stamp = (timestamp or datetime.now()).strftime("%Y-%m-%d %H:%M:%S")
    separator = "=" * 72
    with log_path.open("w", encoding="utf-8", newline="") as f:
        f.write(f"{title} - {stamp}\n\n")
        for index, section in enumerate(sections):
            if index:
                f.write(f"\n{separator}\n\n")
            f.write("\n".join(str(line) for line in section) + "\n")
    return log_path

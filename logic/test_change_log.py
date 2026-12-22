import json
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, UTC
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from logic.change_log import (
    HISTORY_DIRECTORY_ENV,
    LOGS_DIRECTORY_ENV,
    format_unix_time,
)
from logic.converter import convert
from logic.scrobble_db import (
    add_manual_scrobbles,
    import_lastfm_json,
    merge_foobar_stats,
    merge_strawberry_stats,
)
from logic.sync_strawberry import sync_strawberry


NL = chr(10)

MANUAL_LOG_PATTERN = r"^scrobbles_manual_log_[0-9]{8}_[0-9]{6}[.]txt$"
IMPORT_LOG_PATTERN = r"^scrobbles_import_log_[0-9]{8}_[0-9]{6}[.]txt$"
FOOBAR_LOG_PATTERN = r"^scrobbles_foobar_sync_log_[0-9]{8}_[0-9]{6}[.]txt$"
STRAWBERRY_PLAYER_LOG_PATTERN = (
    r"^scrobbles_strawberry_sync_log_[0-9]{8}_[0-9]{6}[.]txt$"
)
STRAWBERRY_DB_LOG_PATTERN = r"^strawberry_sync_log_[0-9]{8}_[0-9]{6}[.]txt$"


class ChangeLogTests(unittest.TestCase):
    def setUp(self):
        self._previous_logs_dir = os.environ.get(LOGS_DIRECTORY_ENV)
        self._previous_history_dir = os.environ.get(HISTORY_DIRECTORY_ENV)
        self._logs_directory = tempfile.TemporaryDirectory()
        os.environ[LOGS_DIRECTORY_ENV] = self._logs_directory.name
        self._history_directory = tempfile.TemporaryDirectory()
        os.environ[HISTORY_DIRECTORY_ENV] = self._history_directory.name

    def tearDown(self):
        if self._previous_logs_dir is None:
            os.environ.pop(LOGS_DIRECTORY_ENV, None)
        else:
            os.environ[LOGS_DIRECTORY_ENV] = self._previous_logs_dir
        if self._previous_history_dir is None:
            os.environ.pop(HISTORY_DIRECTORY_ENV, None)
        else:
            os.environ[HISTORY_DIRECTORY_ENV] = self._previous_history_dir
        self._logs_directory.cleanup()
        self._history_directory.cleanup()

    def test_manual_scrobbles_log_lists_inserted_tracks(self):
        with tempfile.TemporaryDirectory() as directory:
            db_path = Path(directory) / "scrobbles.db"
            result = add_manual_scrobbles(
                db_path,
                "Tune | Band | Record | 2026-12-11T13:15:00Z",
            )
            log_path = Path(result["log"])
            self.assertRegex(log_path.name, MANUAL_LOG_PATTERN)
            log_text = log_path.read_text(encoding="utf-8")
            played_at = format_unix_time(
                int(datetime(2026, 12, 11, 13, 15, tzinfo=UTC).timestamp())
            )
            self.assertEqual(result["inserted"], 1)
            self.assertIn("Inserted scrobbles:", log_text)
            self.assertIn(
                f"1 - Band - Tune (Record) | {played_at}",
                log_text,
            )

    def test_import_json_log_lists_inserted_and_overwritten_scrobbles(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            db_path = directory_path / "scrobbles.db"
            export_path = directory_path / "export.json"
            uts = int(
                datetime(2026, 12, 11, 13, 15, tzinfo=UTC).timestamp()
            )
            add_manual_scrobbles(
                db_path,
                "Tune | Band | Record | 2026-12-11T13:15:00Z",
            )
            export_path.write_text(
                json.dumps([{
                    "track": [
                        {
                            "artist": {"#text": "Band"},
                            "album": {"#text": "Record"},
                            "name": "Tune",
                            "date": {"uts": str(uts)},
                        },
                        {
                            "artist": {"#text": "Other"},
                            "album": {"#text": "Record"},
                            "name": "Song",
                            "date": {"uts": "1796995000"},
                        },
                    ],
                }]),
                encoding="utf-8",
            )
            result = import_lastfm_json(export_path, db_path)
            log_path = Path(result["log"])
            self.assertRegex(log_path.name, IMPORT_LOG_PATTERN)
            log_text = log_path.read_text(encoding="utf-8")
            self.assertIn("New scrobbles inserted: 1", log_text)
            self.assertIn("Manual scrobbles overwritten: 1", log_text)
            self.assertIn("Inserted scrobbles:", log_text)
            self.assertIn("Overwritten manual scrobbles:", log_text)
            self.assertIn(
                f"1 - Band - Tune (Record) | {format_unix_time(uts)}",
                log_text,
            )
            self.assertIn("Other - Song (Record)", log_text)

    def test_foobar_sync_log_lists_added_and_updated_tracks(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            db_path = directory_path / "scrobbles.db"
            library_path = directory_path / "library.txt"
            playback_path = directory_path / "playback_statistics.xml"
            track_path = "C:/Music/Artist/Album/Song.flac"
            filetime_a = (400 + 11644473600) * 10000000
            filetime_b = (500 + 11644473600) * 10000000
            library_path.write_text(
                f"{track_path}|Artist|Album|Song{NL}",
                encoding="utf-8",
            )
            playback_path.write_text(
                f'<Entries><Entry Count="7" LastPlayed="{filetime_a}">'
                f'<Item Path="{track_path}"></Item></Entry></Entries>',
                encoding="utf-8",
            )
            first = merge_foobar_stats(db_path, library_path, playback_path)
            first_log_path = Path(first["log"])
            self.assertRegex(first_log_path.name, FOOBAR_LOG_PATTERN)
            first_log = first_log_path.read_text(encoding="utf-8")
            self.assertEqual(first["added"], 1)
            self.assertEqual(first["changed"], 0)
            self.assertIn(
                "1 - Artist - Song (Album): playcount 7, lastplayed "
                + format_unix_time(400),
                first_log,
            )

            playback_path.write_text(
                f'<Entries><Entry Count="9" LastPlayed="{filetime_b}">'
                f'<Item Path="{track_path}"></Item></Entry></Entries>',
                encoding="utf-8",
            )
            second = merge_foobar_stats(db_path, library_path, playback_path)
            second_log = Path(second["log"]).read_text(encoding="utf-8")
            self.assertEqual(second["changed"], 1)
            self.assertIn("Updated tracks:", second_log)
            self.assertIn(
                "1 - Artist - Song (Album): playcount 7 -> 9, "
                f"lastplayed {format_unix_time(400)} -> "
                f"{format_unix_time(500)}",
                second_log,
            )

    def test_strawberry_player_sync_log_lists_added_track(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            db_path = directory_path / "scrobbles.db"
            strawberry_path = directory_path / "strawberry.db"
            strawberry = sqlite3.connect(strawberry_path)
            try:
                strawberry.execute(
                    "CREATE TABLE songs ("
                    "artist TEXT, album TEXT, title TEXT, "
                    "playcount INTEGER, lastplayed INTEGER)"
                )
                strawberry.execute(
                    "INSERT INTO songs VALUES (?, ?, ?, ?, ?)",
                    ("Band", "Record", "Tune", 5, 1796998000),
                )
                strawberry.commit()
            finally:
                strawberry.close()
            result = merge_strawberry_stats(db_path, strawberry_path)
            log_path = Path(result["log"])
            self.assertRegex(log_path.name, STRAWBERRY_PLAYER_LOG_PATTERN)
            log_text = log_path.read_text(encoding="utf-8")
            self.assertEqual(result["added"], 1)
            self.assertIn("Added tracks:", log_text)
            self.assertIn(
                "1 - Band - Tune (Record): playcount 5, lastplayed "
                f"{format_unix_time(1796998000)}",
                log_text,
            )

    def test_strawberry_db_sync_log_lists_updated_tracks(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            scrobble_db_path = directory_path / "scrobbles.db"
            strawberry_path = directory_path / "strawberry.db"
            add_manual_scrobbles(
                scrobble_db_path,
                "Tune | Band | Record | 2026-12-11T13:15:00Z",
            )
            strawberry = sqlite3.connect(strawberry_path)
            try:
                strawberry.execute(
                    "CREATE TABLE songs ("
                    "ROWID INTEGER PRIMARY KEY, artist TEXT, album TEXT, "
                    "title TEXT, playcount INTEGER, lastplayed INTEGER)"
                )
                strawberry.execute(
                    "INSERT INTO songs (artist, album, title, playcount, "
                    "lastplayed) VALUES (?, ?, ?, ?, ?)",
                    ("Band", "Record", "Tune", 0, -1),
                )
                strawberry.commit()
            finally:
                strawberry.close()
            result = sync_strawberry(
                scrobble_db_path,
                strawberry_path,
                backup_dir=directory_path / "backups",
            )
            log_path = Path(result["log"])
            self.assertRegex(log_path.name, STRAWBERRY_DB_LOG_PATTERN)
            log_text = log_path.read_text(encoding="utf-8")
            self.assertEqual(result["updated"], 1)
            self.assertIn("Updated tracks:", log_text)
            self.assertIn(
                "1 - Band - Tune: playcount 0 -> 1, lastplayed never -> ",
                log_text,
            )

    def test_convert_log_lists_played_time_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            db_path = directory_path / "scrobbles.db"
            library_path = directory_path / "library.txt"
            playback_path = directory_path / "playback_statistics.xml"
            track_path = "C:/Music/Warlord/Warlord/Devil Drink.flac"
            add_manual_scrobbles(
                db_path,
                "Devil Drink | Warlord | Warlord | 2026-12-11T13:15:00Z",
            )
            library_path.write_text(
                f"{track_path}|Warlord|Warlord|Devil Drink{NL}",
                encoding="utf-8",
            )
            playback_path.write_text(
                f'<Entries><Entry Count="0"><Item Path="{track_path}">'
                f'</Item></Entry></Entries>',
                encoding="utf-8",
            )
            result = convert(
                db_path=db_path,
                library_path=library_path,
                playback_path=playback_path,
            )
            log_text = Path(result["log"]).read_text(encoding="utf-8")
            self.assertEqual(result["changes"], 1)
            self.assertEqual(result["timestamp_changes"], 1)
            self.assertIn(
                "Played-time changes compared with "
                "playback_statistics.xml:",
                log_text,
            )
            self.assertIn(
                "1 - Warlord - Devil Drink (Warlord): "
                "FirstPlayed none -> ",
                log_text,
            )
            self.assertIn("LastPlayed none -> ", log_text)

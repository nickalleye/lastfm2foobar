import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from logic.change_log import HISTORY_DIRECTORY_ENV
from logic.converter import convert
from logic.scrobble_db import (
    add_manual_scrobbles,
    backfill_albums,
    connect,
    import_lastfm_json,
)
from logic.session_history import begin_session, undo_all, undo_last
from logic.sync_strawberry import sync_strawberry

NL = chr(10)


class SessionHistoryTestCase(unittest.TestCase):
    def setUp(self):
        self._previous_history_dir = os.environ.get(HISTORY_DIRECTORY_ENV)
        self._previous_logs_dir = os.environ.get(
            "LASTFM2FOOBAR_LOGS_DIR"
        )
        self._logs_directory = tempfile.TemporaryDirectory()
        os.environ["LASTFM2FOOBAR_LOGS_DIR"] = self._logs_directory.name
        self.history_directory = tempfile.TemporaryDirectory()
        os.environ[HISTORY_DIRECTORY_ENV] = self.history_directory.name
        begin_session()

    def tearDown(self):
        for name, previous in (
            (HISTORY_DIRECTORY_ENV, self._previous_history_dir),
            ("LASTFM2FOOBAR_LOGS_DIR", self._previous_logs_dir),
        ):
            if previous is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = previous
        self._logs_directory.cleanup()
        self.history_directory.cleanup()


class SessionUndoTests(SessionHistoryTestCase):
    def test_reverts_manual_add_then_sync_then_convert_in_reverse_order(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            db_path = directory_path / "scrobbles.db"
            library_path = directory_path / "library.txt"
            playback_path = directory_path / "playback_statistics.xml"
            track_path = "C:/Music/Warlord/Warlord/Devil Drink.flac"

            library_path.write_text(
                f"{track_path}|Warlord|Warlord|Devil Drink{NL}",
                encoding="utf-8",
            )
            playback_path.write_text(
                '<Entries><Entry Count="0">'
                f'<Item Path="{track_path}"></Item></Entry></Entries>',
                encoding="utf-8",
            )

            # session start: DB does not exist yet
            add_manual_scrobbles(
                db_path,
                "Devil Drink | Warlord | Warlord | 2026-12-11T13:15:00Z",
            )
            self.assertTrue(db_path.is_file())
            convert(
                db_path=db_path,
                library_path=library_path,
                playback_path=playback_path,
            )
            output_xml = directory_path / "playback_statistics_import.xml"
            self.assertTrue(output_xml.is_file())

            labels = undo_all()
            self.assertEqual(labels, ["Convert", "Manual add"])
            self.assertFalse(db_path.exists())
            self.assertFalse(output_xml.exists())
            self.assertEqual(undo_all(), [])

    def test_revert_undoes_one_operation_at_a_time(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            db_path = directory_path / "scrobbles.db"
            add_manual_scrobbles(
                db_path,
                "First | Band | Album | 2026-12-11T13:15:00Z",
            )
            first_state = db_path.read_bytes()
            add_manual_scrobbles(
                db_path,
                "Second | Band | Album | 2026-12-11T13:20:00Z",
            )

            self.assertEqual(undo_last(), "Manual add")
            self.assertEqual(db_path.read_bytes(), first_state)
            self.assertEqual(undo_last(), "Manual add")
            self.assertIsNone(undo_last())

    def test_restore_of_missing_file_snapshots_presence(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            db_path = directory_path / "scrobbles.db"
            library_path = directory_path / "library.txt"
            playback_path = directory_path / "playback_statistics.xml"
            track_path = "C:/Music/Warlord/Warlord/Devil Drink.flac"
            library_path.write_text(
                f"{track_path}|Warlord|Warlord|Devil Drink{NL}",
                encoding="utf-8",
            )
            playback_path.write_text(
                '<Entries><Entry Count="0">'
                f'<Item Path="{track_path}"></Item></Entry></Entries>',
                encoding="utf-8",
            )
            add_manual_scrobbles(
                db_path,
                "Devil Drink | Warlord | Warlord | 2026-12-11T13:15:00Z",
            )
            convert(
                db_path=db_path,
                library_path=library_path,
                playback_path=playback_path,
            )
            output_xml = directory_path / "playback_statistics_import.xml"
            original_xml = output_xml.read_text(encoding="utf-8")
            convert(
                db_path=db_path,
                library_path=library_path,
                playback_path=playback_path,
            )
            self.assertEqual(undo_last(), "Convert")
            self.assertEqual(output_xml.read_text(encoding="utf-8"), original_xml)

    def test_json_import_is_reverted(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            db_path = directory_path / "scrobbles.db"
            json_path = directory_path / "lastfm.json"
            json_path.write_text(
                '[{"track": [{"artist": {"#text": "Band"},'
                ' "album": {"#text": "Album"}, "name": "Tune",'
                ' "date": {"uts": "1796998000"}}]}]',
                encoding="utf-8",
            )
            add_manual_scrobbles(
                db_path,
                "Kept | Band | Album | 2026-12-11T13:15:00Z",
            )
            before = db_path.read_bytes()
            import_lastfm_json(json_path, db_path)
            self.assertEqual(undo_last(), "JSON import")
            self.assertEqual(db_path.read_bytes(), before)
            conn = connect(db_path)
            try:
                count = conn.execute(
                    "SELECT COUNT(*) FROM scrobbles"
                ).fetchone()[0]
            finally:
                conn.close()
            self.assertEqual(count, 1)

    def test_strawberry_db_sync_is_reverted_with_its_backup(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            scrobble_db_path = directory_path / "scrobbles.db"
            strawberry_path = directory_path / "strawberry.db"
            add_manual_scrobbles(
                scrobble_db_path,
                "Tune | Band | Record | 2026-12-11T13:15:00Z",
            )
            strawberry = __import__("sqlite3").connect(strawberry_path)
            try:
                strawberry.execute(
                    "CREATE TABLE songs ("
                    "artist TEXT, album TEXT, title TEXT, "
                    "playcount INTEGER, lastplayed INTEGER)"
                )
                strawberry.execute(
                    "INSERT INTO songs VALUES (?, ?, ?, ?, ?)",
                    ("Band", "Record", "Tune", 0, -1),
                )
                strawberry.commit()
            finally:
                strawberry.close()
            before = strawberry_path.read_bytes()
            sync_strawberry(
                scrobble_db_path,
                strawberry_path,
                backup_dir=directory_path / "backups",
            )
            self.assertNotEqual(strawberry_path.read_bytes(), before)
            self.assertEqual(undo_last(), "Strawberry sync")
            self.assertEqual(strawberry_path.read_bytes(), before)

    def test_convert_without_changes_leaves_no_undo_entry(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            db_path = directory_path / "scrobbles.db"
            library_path = directory_path / "library.txt"
            playback_path = directory_path / "playback_statistics.xml"
            track_path = "C:/Music/Warlord/Warlord/Devil Drink.flac"
            library_path.write_text(
                f"{track_path}|Warlord|Warlord|Devil Drink{NL}",
                encoding="utf-8",
            )
            playback_path.write_text(
                '<Entries><Entry Count="0">'
                f'<Item Path="{track_path}"></Item></Entry></Entries>',
                encoding="utf-8",
            )
            add_manual_scrobbles(
                db_path,
                "Devil Drink | Warlord | Warlord | 2026-12-11T13:15:00Z",
            )
            convert(
                db_path=db_path,
                library_path=library_path,
                playback_path=playback_path,
            )
            # convert writes from the playback XML, so a second run with the
            # already-imported output file is the no-change case
            output_path = playback_path.with_name(
                "playback_statistics_import.xml"
            )
            self.assertTrue(output_path.is_file())
            output_path.replace(playback_path)
            begin_session()
            result = convert(
                db_path=db_path,
                library_path=library_path,
                playback_path=playback_path,
            )
            self.assertEqual(result["updated"], 0)
            self.assertIsNone(undo_last())

    def test_strawberry_sync_without_changes_leaves_no_undo_entry(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            scrobble_db_path = directory_path / "scrobbles.db"
            strawberry_path = directory_path / "strawberry.db"
            add_manual_scrobbles(
                scrobble_db_path,
                "Tune | Band | Record | 2026-12-11T13:15:00Z",
            )
            strawberry = __import__("sqlite3").connect(strawberry_path)
            try:
                strawberry.execute(
                    "CREATE TABLE songs ("
                    "artist TEXT, album TEXT, title TEXT, "
                    "playcount INTEGER, lastplayed INTEGER)"
                )
                strawberry.execute(
                    "INSERT INTO songs VALUES (?, ?, ?, ?, ?)",
                    ("Band", "Record", "Tune", 0, -1),
                )
                strawberry.commit()
            finally:
                strawberry.close()
            backup_dir = directory_path / "backups"
            first = sync_strawberry(
                scrobble_db_path,
                strawberry_path,
                backup_dir=backup_dir,
            )
            self.assertEqual(first["updated"], 1)
            begin_session()
            result = sync_strawberry(
                scrobble_db_path,
                strawberry_path,
                backup_dir=backup_dir,
            )
            self.assertEqual(result["updated"], 0)
            self.assertIsNone(undo_last())

    def test_album_backfill_is_reverted(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            db_path = directory_path / "scrobbles.db"
            library_path = directory_path / "library.txt"
            track_path = "C:/Music/Warlord/Warlord/Devil Drink.flac"
            add_manual_scrobbles(
                db_path,
                "Devil Drink | Warlord | | 2026-12-11T13:15:00Z",
            )
            library_path.write_text(
                f"{track_path}|Warlord|Warlord|Devil Drink{NL}",
                encoding="utf-8",
            )
            before = db_path.read_bytes()
            result = backfill_albums(db_path, library_path=library_path)
            self.assertEqual(result["filled"], 1)
            self.assertNotEqual(db_path.read_bytes(), before)
            self.assertEqual(undo_last(), "Album backfill")
            self.assertEqual(db_path.read_bytes(), before)
            conn = connect(db_path)
            try:
                album = conn.execute(
                    "SELECT album FROM scrobbles"
                ).fetchone()[0]
            finally:
                conn.close()
            self.assertEqual(album, "")

    def test_album_backfill_without_changes_leaves_no_undo_entry(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            db_path = directory_path / "scrobbles.db"
            library_path = directory_path / "library.txt"
            add_manual_scrobbles(
                db_path,
                "Devil Drink | Warlord | Warlord | 2026-12-11T13:15:00Z",
            )
            library_path.write_text(
                "C:/Music/Warlord/Warlord/Devil Drink.flac|Warlord|Warlord|Devil Drink"
                + NL,
                encoding="utf-8",
            )
            begin_session()
            result = backfill_albums(db_path, library_path=library_path)
            self.assertEqual(result["filled"], 0)
            self.assertIsNone(undo_last())

    def test_begin_session_discards_previous_history(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            db_path = directory_path / "scrobbles.db"
            add_manual_scrobbles(
                db_path,
                "First | Band | Album | 2026-12-11T13:15:00Z",
            )
            begin_session()
            self.assertIsNone(undo_last())
            self.assertTrue(db_path.is_file())

    def test_history_entry_files_are_removed_after_revert(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            db_path = directory_path / "scrobbles.db"
            add_manual_scrobbles(
                db_path,
                "First | Band | Album | 2026-12-11T13:15:00Z",
            )
            entries = list(
                Path(self.history_directory.name).glob("history_*.json")
            )
            self.assertEqual(len(entries), 1)
            undo_all()
            self.assertEqual(
                list(Path(self.history_directory.name).glob("history_*.json")),
                [],
            )
            backups = Path(self.history_directory.name) / "backups"
            if backups.exists():
                self.assertEqual(list(backups.iterdir()), [])

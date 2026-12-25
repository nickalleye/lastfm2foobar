import json
import os
import sys
import tempfile
import time
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

os.environ["TZ"] = "UTC"
if hasattr(time, "tzset"):
    time.tzset()

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from logic.converter import (
    convert,
    normalize,
    normalize_pasted_text,
    parse_custom_scrobbles,
)
from logic.scrobble_db import (
    add_manual_scrobbles,
    album_lookup_from_library,
    album_lookup_from_scrobbles_db,
    album_lookup_from_strawberry_db,
    backfill_albums,
    build_album_lookup,
    connect,
    import_lastfm_json,
    load_stats,
    merge_foobar_stats,
    merge_strawberry_stats,
)


class IsolatedLogsTestCase(unittest.TestCase):
    def setUp(self):
        self._previous_logs_dir = os.environ.get(
            "LASTFM2FOOBAR_LOGS_DIR"
        )
        self._previous_history_dir = os.environ.get(
            "LASTFM2FOOBAR_HISTORY_DIR"
        )
        self._logs_directory = tempfile.TemporaryDirectory()
        os.environ["LASTFM2FOOBAR_LOGS_DIR"] = self._logs_directory.name
        self._history_directory = tempfile.TemporaryDirectory()
        os.environ["LASTFM2FOOBAR_HISTORY_DIR"] = self._history_directory.name

    def tearDown(self):
        if self._previous_logs_dir is None:
            os.environ.pop("LASTFM2FOOBAR_LOGS_DIR", None)
        else:
            os.environ["LASTFM2FOOBAR_LOGS_DIR"] = self._previous_logs_dir
        if self._previous_history_dir is None:
            os.environ.pop("LASTFM2FOOBAR_HISTORY_DIR", None)
        else:
            os.environ["LASTFM2FOOBAR_HISTORY_DIR"] = self._previous_history_dir
        self._logs_directory.cleanup()
        self._history_directory.cleanup()


class CustomScrobbleTests(IsolatedLogsTestCase):
    def test_parses_plain_text_pasted_from_lastfm(self):
        now = datetime(2026, 12, 12, 15, 0, tzinfo=UTC).astimezone()
        pasted_text = (
            "Warlord\n\n"
            "Love this track\n"
            "\tDevil Drink\n"
            "\tWarlord\n\n"
            "Buy\n\n"
            "More\n"
            "\t8 minutes ago\n\n"
            "Play track\n\n"
            "Every Inch a Man\n\n"
            "Love this track\n"
            "\tAngel of the Highway\n"
            "\tZior\n\n"
            "Buy\n\n"
            "More\n"
            "\tan hour ago"
        )

        tracks = parse_custom_scrobbles(pasted_text, now=now)

        self.assertEqual(len(tracks), 2)
        self.assertEqual(tracks[0]["name"], "Devil Drink")
        self.assertEqual(tracks[0]["artist"], {"#text": "Warlord"})
        self.assertEqual(tracks[0]["album"], {"#text": "Warlord"})
        self.assertEqual(
            tracks[0]["date"]["uts"],
            str(int((now - timedelta(minutes=8)).timestamp()))
        )
        self.assertEqual(tracks[1]["name"], "Angel of the Highway")
        self.assertEqual(tracks[1]["artist"], {"#text": "Zior"})
        self.assertEqual(
            tracks[1]["album"],
            {"#text": "Every Inch a Man"}
        )
        self.assertEqual(
            tracks[1]["date"]["uts"],
            str(int((now - timedelta(hours=1)).timestamp()))
        )

    def test_parses_lastfm_markdown_table_rows(self):
        now = datetime(2026, 12, 12, 15, 0, tzinfo=UTC).astimezone()
        pasted_table = (
            "| [](https://www.last.fm/music/Warlord/Warlord) | "
            "Love this track | "
            "[Devil Drink](https://www.last.fm/music/Warlord/_/Devil+Drink "
            "\"Devil Drink\") | "
            "[Warlord](https://www.last.fm/music/Warlord \"Warlord\") | "
            "Buy | More | 8\u00a0minutes ago | |\n"
            "| --- | --- | --- | --- | --- | --- | --- | --- |\n"
            "| [Play track](https://open.spotify.com/track/id) | "
            "[](https://www.last.fm/music/Zior/Every+Inch+a+Man) | "
            "Love this track | "
            "[Angel of the Highway](https://www.last.fm/music/Zior/_/"
            "Angel+of+the+Highway \"Angel of the Highway\") | "
            "[Zior](https://www.last.fm/music/Zior \"Zior\") | "
            "Buy | More | an hour ago |"
        )

        tracks = parse_custom_scrobbles(pasted_table, now=now)

        self.assertEqual(len(tracks), 2)
        self.assertEqual(tracks[0]["name"], "Devil Drink")
        self.assertEqual(tracks[0]["artist"], {"#text": "Warlord"})
        self.assertEqual(tracks[0]["album"], {"#text": "Warlord"})
        self.assertEqual(
            tracks[0]["date"]["uts"],
            str(int((now - timedelta(minutes=8)).timestamp()))
        )
        self.assertEqual(tracks[1]["name"], "Angel of the Highway")
        self.assertEqual(tracks[1]["artist"], {"#text": "Zior"})
        self.assertEqual(
            tracks[1]["album"],
            {"#text": "Every Inch a Man"}
        )
        self.assertEqual(
            tracks[1]["date"]["uts"],
            str(int((now - timedelta(hours=1)).timestamp()))
        )

    def test_parses_delimited_rows_and_relative_times(self):
        now = datetime(2026, 12, 12, 15, 0, tzinfo=UTC).astimezone()

        tracks = parse_custom_scrobbles(
            "Human Behaviour | Björk | Debut | 5 minutes ago\n"
            "Army of Me\tBjörk\t2026-12-11T13:15:00Z",
            now=now
        )

        self.assertEqual(len(tracks), 2)
        self.assertEqual(tracks[0]["name"], "Human Behaviour")
        self.assertEqual(tracks[0]["artist"], {"#text": "Björk"})
        self.assertEqual(tracks[0]["album"], {"#text": "Debut"})
        self.assertEqual(
            tracks[0]["date"]["uts"],
            str(int((now - timedelta(minutes=5)).timestamp()))
        )
        self.assertEqual(
            tracks[0]["date"]["#text"],
            "12 Dec 2026, 14:55"
        )
        self.assertEqual(tracks[1]["name"], "Army of Me")
        self.assertEqual(tracks[1]["date"]["uts"], "1796994900")

    def test_parses_multiline_scrobble_blocks(self):
        now = datetime(2026, 12, 12, 15, 0, tzinfo=UTC).astimezone()
        expected_timestamp = int(
            datetime(2026, 12, 11, 13, 15).astimezone().timestamp()
        )

        tracks = parse_custom_scrobbles(
            "Track title\nArtist name\nAlbum name\n"
            "11 Dec 2026, 13:15",
            now=now
        )

        self.assertEqual(len(tracks), 1)
        self.assertEqual(tracks[0]["name"], "Track title")
        self.assertEqual(tracks[0]["artist"], {"#text": "Artist name"})
        self.assertEqual(
            tracks[0]["date"]["uts"],
            str(expected_timestamp)
        )

    def test_custom_scrobbles_update_playback_xml_and_change_log(self):
        now = datetime(2026, 12, 12, 15, 0, tzinfo=UTC).astimezone()
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            scrobble_db_path = directory_path / "scrobbles.db"
            library_path = directory_path / "library.txt"
            playback_path = directory_path / "playback_statistics.xml"
            track_path = r"C:\Music\Warlord\Warlord\Devil Drink.flac"

            library_path.write_text(
                f"{track_path}|Warlord|Warlord|Devil Drink\n"
                r"C:\Music\Other\Unmatched.flac|Other|Album|Unmatched"
                "\n",
                encoding="utf-8"
            )
            playback_path.write_text(
                f'<Entries><Entry Count="0"><Item Path="{track_path}">'
                f'</Item></Entry></Entries>',
                encoding="utf-8"
            )
            add_manual_scrobbles(
                scrobble_db_path,
                "Warlord\n\n"
                "Love this track\n"
                "\tDevil Drink\n"
                "\tWarlord\n\n"
                "Buy\n\n"
                "More\n"
                "\t8 minutes ago\n\n"
                "Warlord\n\n"
                "Love this track\n"
                "\tDevil Drink\n"
                "\tWarlord\n\n"
                "Buy\n\n"
                "More\n"
                "\t2 hours ago",
                now=now
            )

            application_log = []
            result = convert(
                db_path=scrobble_db_path,
                library_path=library_path,
                playback_path=playback_path,
                progress_callback=application_log.append
            )

            output_xml = Path(result["output"]).read_text(encoding="utf-8")
            run_log_path = Path(result["log"])
            run_log = run_log_path.read_text(
                encoding="utf-8"
            )
            self.assertEqual(result["updated"], 1)
            self.assertEqual(result["unmatched"], 1)
            self.assertEqual(result["changes"], 1)
            self.assertIn('Count="2"', output_xml)
            self.assertIn("Devil Drink", run_log)
            self.assertIn("now 2", run_log)
            self.assertIn("Unmatched library tracks:\n\nOther | Album | Unmatched", run_log)
            self.assertIn("Latest scrobble (chronological):", run_log)
            self.assertIn("Devil Drink (Warlord)", run_log)
            self.assertIn("2026-12-12 14:52:00", run_log)
            self.assertIn(
                "1 - Warlord - Devil Drink (Warlord) was 0, now 2",
                application_log
            )
            self.assertIn("Latest scrobble (chronological):", application_log)
            self.assertTrue(any(
                "2026-12-12 14:52:00" in line
                for line in application_log
            ))
            self.assertRegex(
                run_log_path.name,
                r"^playback_statistics_log_\d{8}_\d{6}\.txt$"
            )
            self.assertFalse((directory_path / "unmatched.txt").exists())
            self.assertFalse(
                (directory_path / "playback_statistics_changes.txt").exists()
            )

    def test_legacy_albumless_scrobbles_match_unique_library_album(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            lastfm_path = directory_path / "clean_custom.json"
            scrobble_db_path = directory_path / "scrobbles.db"
            library_path = directory_path / "library.txt"
            playback_path = directory_path / "playback_statistics.xml"
            track_path = r"C:\Music\Warlord\Warlord\Devil Drink.flac"
            lastfm_path.write_text(
                json.dumps([{
                    "track": [
                        {
                            "artist": {"#text": "Warlord"},
                            "album": {"#text": "Warlord"},
                            "name": "Devil Drink",
                            "date": {"uts": "1796990000"},
                        },
                        {
                            "artist": {"#text": "Warlord"},
                            "name": "Devil Drink",
                            "date": {"uts": "1796995000"},
                        },
                    ]
                }]),
                encoding="utf-8"
            )
            library_path.write_text(
                f"{track_path}|Warlord|Warlord|Devil Drink\n",
                encoding="utf-8"
            )
            playback_path.write_text(
                f'<Entries><Entry Count="1"><Item Path="{track_path}">'
                f'</Item></Entry></Entries>',
                encoding="utf-8"
            )

            import_lastfm_json(lastfm_path, scrobble_db_path)
            result = convert(
                db_path=scrobble_db_path,
                library_path=library_path,
                playback_path=playback_path
            )

            output_xml = Path(result["output"]).read_text(encoding="utf-8")
            run_log = Path(result["log"]).read_text(
                encoding="utf-8"
            )
            self.assertEqual(result["updated"], 1)
            self.assertEqual(result["changes"], 1)
            self.assertIn('Count="2"', output_xml)
            self.assertIn("now 2", run_log)

    def test_rejects_text_without_a_supported_scrobble(self):
        with self.assertRaisesRegex(ValueError, "No scrobbles found"):
            parse_custom_scrobbles("just some copied text")

    def test_normalize_pasted_text_numbers_sorts_and_resolves_times(self):
        now = datetime(2026, 12, 12, 15, 0, tzinfo=UTC).astimezone()
        pasted = (
            "Track A | Band | Record | 5 minutes ago\n"
            "Track B | Band | 2026-12-12T14:00:00Z\n"
        )
        normalized = normalize_pasted_text(pasted, now=now)
        lines = normalized.splitlines()
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith("1) Band | Track A | Record | "))
        self.assertTrue(lines[1].startswith("2) Band | Track B | "))
        self.assertEqual(
            lines[0].split(" | ")[-1],
            datetime(2026, 12, 12, 14, 55).astimezone().strftime(
                "%Y-%m-%d %H:%M:%S"
            ),
        )
        reparsed = parse_custom_scrobbles(normalized, now=now)
        self.assertEqual(reparsed[0]["name"], "Track A")
        self.assertEqual(reparsed[0]["artist"], {"#text": "Band"})
        self.assertEqual(
            reparsed[0]["album"], {"#text": "Record"}
        )
        self.assertEqual(reparsed[1]["name"], "Track B")
        self.assertEqual(reparsed[1]["artist"], {"#text": "Band"})
        self.assertNotIn("album", reparsed[1])


class ScrobbleDatabaseTests(IsolatedLogsTestCase):
    def test_import_is_idempotent_and_lastfm_overwrites_manual(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            db_path = directory_path / "scrobbles.db"
            export_path = directory_path / "export.json"
            export_path.write_text(
                json.dumps([{
                    "track": [
                        {
                            "artist": {"#text": "Band"},
                            "album": {"#text": "Record"},
                            "name": "Tune",

                            "date": {"uts": "1796994900"},
                        },
                        {
                            "artist": {"#text": "Band"},
                            "album": {"#text": "Record"},
                            "name": "Tune",

                            "date": {"uts": "1796995000"},
                        },
                    ]
                }]),
                encoding="utf-8"
            )

            manual = add_manual_scrobbles(
                db_path,
                "Tune | Band | Record | 2026-12-11T13:15:00Z"
            )
            self.assertEqual(manual["inserted"], 1)

            first = import_lastfm_json(export_path, db_path)
            self.assertEqual(first["inserted"], 1)
            self.assertEqual(first["overwritten"], 1)
            second = import_lastfm_json(export_path, db_path)
            self.assertEqual(second["inserted"], 0)
            self.assertEqual(second["overwritten"], 0)
            self.assertEqual(second["skipped"], 2)

            conn = connect(db_path)
            try:
                rows = conn.execute(
                    "SELECT source, COUNT(*) FROM scrobbles GROUP BY source"
                ).fetchall()
            finally:
                conn.close()
            self.assertEqual(rows, [("lastfm", 2)])

    def test_lastfm_overwrites_offset_manual_within_window(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            db_path = directory_path / "scrobbles.db"
            export_path = directory_path / "export.json"
            export_path.write_text(
                json.dumps([{
                    "track": [{
                        "artist": {"#text": "Band"},
                        "album": {"#text": "Record"},
                        "name": "Tune",
                        "date": {"uts": "1796994900"},
                    }]
                }]),
                encoding="utf-8"
            )

            manual = add_manual_scrobbles(
                db_path,
                "Tune | Band | Record | 2026-12-11T13:20:00Z"
            )
            self.assertEqual(manual["inserted"], 1)

            result = import_lastfm_json(export_path, db_path)
            self.assertEqual(result["inserted"], 0)
            self.assertEqual(result["overwritten"], 1)

            conn = connect(db_path)
            try:
                rows = conn.execute(
                    "SELECT uts, source FROM scrobbles"
                ).fetchall()
            finally:
                conn.close()
            self.assertEqual(rows, [(1796994900, "lastfm")])

    def test_manual_outside_window_is_kept(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            db_path = directory_path / "scrobbles.db"
            export_path = directory_path / "export.json"
            export_path.write_text(
                json.dumps([{
                    "track": [{
                        "artist": {"#text": "Band"},
                        "album": {"#text": "Record"},
                        "name": "Tune",
                        "date": {"uts": "1796994900"},
                    }]
                }]),
                encoding="utf-8"
            )

            manual = add_manual_scrobbles(
                db_path,
                "Tune | Band | Record | 2026-12-11T14:15:00Z"
            )
            self.assertEqual(manual["inserted"], 1)

            result = import_lastfm_json(export_path, db_path)
            self.assertEqual(result["inserted"], 1)
            self.assertEqual(result["overwritten"], 0)

            conn = connect(db_path)
            try:
                rows = conn.execute(
                    "SELECT source, COUNT(*) FROM scrobbles GROUP BY source"
                ).fetchall()
            finally:
                conn.close()
            self.assertEqual(sorted(rows), [("lastfm", 1), ("manual", 1)])

    def test_player_stats_merge_with_scrobble_history(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            db_path = directory_path / "scrobbles.db"
            strawberry_path = directory_path / "strawberry.db"
            add_manual_scrobbles(
                db_path,
                "Tune | Band | Record | 2026-12-11T13:15:00Z\n"
                "Tune | Band | Record | 2026-12-11T13:45:00Z"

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
                    ("Band", "Record", "Tune", 5, 1796998000),

                )
                strawberry.commit()
            finally:
                strawberry.close()

            merge_strawberry_stats(db_path, strawberry_path)
            stats = load_stats(db_path)
            track = stats["band|tune"]
            self.assertEqual(track["count"], 5)
            self.assertEqual(track["last"], 1796998000)

    def test_merge_foobar_stats(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            db_path = directory_path / "scrobbles.db"
            library_path = directory_path / "library.txt"
            playback_path = directory_path / "playback_statistics.xml"
            track_path = r"C:\Music\Artist\Album\Song.flac"
            filetime = (400 + 11644473600) * 10000000
            library_path.write_text(
                f"{track_path}|Artist|Album|Song\n",
                encoding="utf-8"
            )
            playback_path.write_text(
                f'<Entries><Entry Count="7" LastPlayed="{filetime}">'
                f'<Item Path="{track_path}"></Item></Entry></Entries>',
                encoding="utf-8"
            )

            result = merge_foobar_stats(db_path, library_path, playback_path)
            self.assertEqual(result["updated"], 1)
            stats = load_stats(db_path)
            track = stats["artist|song"]
            self.assertEqual(track["count"], 7)
            self.assertEqual(track["last"], 400)


class AlbumAgnosticTests(IsolatedLogsTestCase):
    def test_manual_albumless_scrobble_overwritten_by_lastfm_with_album(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            db_path = directory_path / "scrobbles.db"
            export_path = directory_path / "export.json"
            export_path.write_text(
                json.dumps([{
                    "track": [{
                        "artist": {"#text": "Band"},
                        "album": {"#text": "Record"},
                        "name": "Tune",
                        "date": {"uts": "1796994900"},
                    }]
                }]),
                encoding="utf-8"
            )

            manual = add_manual_scrobbles(
                db_path,
                "Tune | Band | 2026-12-11T13:15:00Z"
            )
            self.assertEqual(manual["inserted"], 1)

            result = import_lastfm_json(export_path, db_path)
            self.assertEqual(result["inserted"], 0)
            self.assertEqual(result["overwritten"], 1)

            conn = connect(db_path)
            try:
                rows = conn.execute(
                    "SELECT album, source FROM scrobbles"
                ).fetchall()
            finally:
                conn.close()
            self.assertEqual(rows, [("Record", "lastfm")])

            stats = load_stats(db_path)
            self.assertEqual(list(stats), ["band|tune"])
            self.assertEqual(stats["band|tune"]["count"], 1)

    def test_same_scrobble_across_albums_collapses_to_one_row(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            db_path = directory_path / "scrobbles.db"
            export_path = directory_path / "export.json"
            export_path.write_text(
                json.dumps([{
                    "track": [
                        {
                            "artist": {"#text": "Band"},
                            "album": {"#text": "Album A"},
                            "name": "Tune",
                            "date": {"uts": "1796994900"},
                        },
                        {
                            "artist": {"#text": "Band"},
                            "album": {"#text": "Album B"},
                            "name": "Tune",
                            "date": {"uts": "1796994900"},
                        },
                    ]
                }]),
                encoding="utf-8"
            )

            result = import_lastfm_json(export_path, db_path)
            self.assertEqual(result["inserted"], 1)
            self.assertEqual(result["skipped"], 1)

            stats = load_stats(db_path)
            self.assertEqual(stats["band|tune"]["count"], 1)

    def test_convert_matches_ignoring_album(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            db_path = directory_path / "scrobbles.db"
            library_path = directory_path / "library.txt"
            playback_path = directory_path / "playback_statistics.xml"
            export_path = directory_path / "export.json"
            track_path = r"C:\Music\Band\Other Album\Tune.flac"
            export_path.write_text(
                json.dumps([{
                    "track": [{
                        "artist": {"#text": "Band"},
                        "album": {"#text": "Record"},
                        "name": "Tune",
                        "date": {"uts": "1796994900"},
                    }]
                }]),
                encoding="utf-8"
            )
            library_path.write_text(
                f"{track_path}|Band|Other Album|Tune\n",
                encoding="utf-8"
            )
            playback_path.write_text(
                f'<Entries><Entry Count="0"><Item Path="{track_path}">'
                f'</Item></Entry></Entries>',
                encoding="utf-8"
            )
            import_lastfm_json(export_path, db_path)

            result = convert(
                db_path=db_path,
                library_path=library_path,
                playback_path=playback_path
            )
            output_xml = Path(result["output"]).read_text(encoding="utf-8")
            self.assertEqual(result["updated"], 1)
            self.assertEqual(result["unmatched"], 0)
            self.assertIn('Count="1"', output_xml)

    def test_migrates_v1_schema_and_merges_album_variants(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as directory:
            db_path = Path(directory) / "scrobbles.db"
            conn = sqlite3.connect(db_path)
            try:
                conn.executescript(
                    """
                    CREATE TABLE scrobbles (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        artist TEXT NOT NULL,
                        album TEXT NOT NULL DEFAULT '',
                        title TEXT NOT NULL,
                        artist_key TEXT NOT NULL,
                        album_key TEXT NOT NULL,
                        title_key TEXT NOT NULL,
                        uts INTEGER NOT NULL,
                        source TEXT NOT NULL,
                        imported_at TEXT NOT NULL,
                        UNIQUE (artist_key, album_key, title_key, uts)
                    );
                    CREATE TABLE player_stats (
                        artist_key TEXT NOT NULL,
                        album_key TEXT NOT NULL,
                        title_key TEXT NOT NULL,
                        artist TEXT NOT NULL,
                        album TEXT NOT NULL DEFAULT '',
                        title TEXT NOT NULL,
                        playcount INTEGER NOT NULL,
                        lastplayed INTEGER,
                        updated_at TEXT NOT NULL,
                        PRIMARY KEY (artist_key, album_key, title_key)
                    );
                    """
                )
                conn.executemany(
                    "INSERT INTO scrobbles (artist, album, title, artist_key,"
                    " album_key, title_key, uts, source, imported_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [
                        ("Band", "", "Tune", "band", "", "tune", 100,
                         "manual", "2026-01-01T00:00:00+00:00"),
                        ("Band", "Record", "Tune", "band", "record", "tune",
                         100, "lastfm", "2026-01-01T00:00:00+00:00"),
                        ("Band", "", "Tune", "band", "", "tune", 200,
                         "manual", "2026-01-01T00:00:00+00:00"),
                    ],
                )
                conn.executemany(
                    "INSERT INTO player_stats (artist_key, album_key,"
                    " title_key, artist, album, title, playcount,"
                    " lastplayed, updated_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [
                        ("band", "albuma", "tune", "Band", "Album A",
                         "Tune", 3, 500, "2026-01-01T00:00:00+00:00"),
                        ("band", "albumb", "tune", "Band", "Album B",
                         "Tune", 5, 400, "2026-01-02T00:00:00+00:00"),
                    ],
                )
                conn.execute("PRAGMA user_version = 1")
                conn.commit()
            finally:
                conn.close()

            conn = connect(db_path)
            try:
                version = conn.execute("PRAGMA user_version").fetchone()[0]
                columns = {
                    row[1] for row in conn.execute(
                        "PRAGMA table_info(scrobbles)"
                    )
                }
                scrobble_rows = conn.execute(
                    "SELECT uts, album, source FROM scrobbles"
                    " ORDER BY uts"
                ).fetchall()
                player_rows = conn.execute(
                    "SELECT album, playcount, lastplayed FROM player_stats"
                ).fetchall()
            finally:
                conn.close()

            self.assertEqual(version, 2)
            self.assertNotIn("album_key", columns)
            self.assertEqual(
                scrobble_rows,
                [(100, "Record", "lastfm"), (200, "", "manual")]
            )
            self.assertEqual(player_rows, [("Album B", 5, 500)])

            stats = load_stats(db_path)
            track = stats["band|tune"]
            self.assertEqual(track["count"], 5)
            self.assertEqual(track["last"], 500)


class TrackNameNormalizationTests(IsolatedLogsTestCase):
    def test_preserves_names_in_non_latin_scripts(self):
        self.assertEqual(normalize("Αθήνα"), "αθηνα")
        self.assertEqual(normalize("東京事変"), "東京事変")


class AlbumLookupTests(IsolatedLogsTestCase):
    def _make_scrobble_db(self, directory):
        db_path = Path(directory) / "scrobbles.db"
        conn = connect(db_path)
        with conn:
            conn.execute(
                "INSERT INTO scrobbles (artist, album, title, artist_key, "
                "title_key, uts, source, imported_at) VALUES "
                "('Band', 'Known', 'Tune', 'band', 'tune', 100, 'lastfm', '')"
            )
            conn.execute(
                "INSERT INTO scrobbles (artist, album, title, artist_key, "
                "title_key, uts, source, imported_at) VALUES "
                "('Band', '', 'Empty', 'band', 'empty', 200, 'lastfm', '')"
            )
        conn.close()
        return db_path

    def test_album_lookup_from_library(self):
        with tempfile.TemporaryDirectory() as directory:
            library = Path(directory) / "library.txt"
            library.write_text(
                "M:\\Music\\a.mp3|Band|Record|Tune|2020\n"
                "M:\\Music\\b.mp3|Band||Empty\n",
                encoding="utf-8",
            )
            lookup = album_lookup_from_library(library)
            self.assertEqual(lookup, {("band", "tune"): "Record"})

    def test_album_lookup_from_strawberry_db(self):
        with tempfile.TemporaryDirectory() as directory:
            strawberry = Path(directory) / "strawberry.db"
            import sqlite3

            conn = sqlite3.connect(strawberry)
            with conn:
                conn.execute(
                    "CREATE TABLE songs (artist TEXT, album TEXT, title TEXT)"
                )
                conn.execute(
                    "INSERT INTO songs VALUES ('Band', 'Record', 'Tune')"
                )
                conn.execute(
                    "INSERT INTO songs VALUES ('Band', '', 'Empty')"
                )
            conn.close()
            lookup = album_lookup_from_strawberry_db(strawberry)
            self.assertEqual(lookup, {("band", "tune"): "Record"})

    def test_album_lookup_from_scrobbles_db(self):
        with tempfile.TemporaryDirectory() as directory:
            db_path = self._make_scrobble_db(directory)
            lookup = album_lookup_from_scrobbles_db(db_path)
            self.assertEqual(lookup, {("band", "tune"): "Known"})

    def test_build_album_lookup_cascades_and_first_wins(self):
        with tempfile.TemporaryDirectory() as directory:
            db_path = self._make_scrobble_db(directory)
            library = Path(directory) / "library.txt"
            library.write_text(
                "M:\\Music\\a.mp3|Band|LibraryAlbum|Tune\n"
                "M:\\Music\\b.mp3|Band|EmptyAlbum|Empty\n",
                encoding="utf-8",
            )
            lookup = build_album_lookup(
                db_path=db_path, library_path=library
            )
            self.assertEqual(lookup[("band", "tune")], "LibraryAlbum")
            self.assertEqual(lookup[("band", "empty")], "EmptyAlbum")

    def test_build_album_lookup_skips_missing_sources(self):
        lookup = build_album_lookup(
            db_path="/nonexistent/scrobbles.db",
            library_path="/nonexistent/library.txt",
            strawberry_db_path="/nonexistent/strawberry.db",
        )
        self.assertEqual(lookup, {})

    def test_normalize_pasted_text_fills_album_without_overwriting(self):
        now = datetime(2026, 12, 12, 15, 0, tzinfo=UTC).astimezone()
        pasted = (
            "Track A | Band | 5 minutes ago\n"
            "Track B | Band | OwnAlbum | 4 minutes ago\n"
        )
        lookup = {
            ("band", "tracka"): "LookupAlbum",
            ("band", "trackb"): "OtherAlbum",
        }
        normalized = normalize_pasted_text(
            pasted, now=now, album_lookup=lookup
        )
        lines = normalized.splitlines()
        self.assertTrue(lines[0].startswith("1) Band | Track B | OwnAlbum | "))
        self.assertTrue(
            lines[1].startswith("2) Band | Track A | LookupAlbum | ")
        )

    def test_backfill_albums_fills_empty_and_keeps_existing(self):
        with tempfile.TemporaryDirectory() as directory:
            db_path = self._make_scrobble_db(directory)
            library = Path(directory) / "library.txt"
            library.write_text(
                "M:\\Music\\b.mp3|Band|Filled|Empty\n",
                encoding="utf-8",
            )
            result = backfill_albums(db_path, library_path=library)
            self.assertEqual(result["filled"], 1)
            self.assertEqual(result["empty"], 1)
            conn = connect(db_path)
            rows = conn.execute(
                "SELECT title, album FROM scrobbles ORDER BY title"
            ).fetchall()
            conn.close()
            self.assertEqual(
                rows, [("Empty", "Filled"), ("Tune", "Known")]
            )


if __name__ == "__main__":
    unittest.main()

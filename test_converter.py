import json
import os
import tempfile
import time
import unittest
from datetime import datetime, timedelta, UTC
from pathlib import Path

os.environ["TZ"] = "UTC"
if hasattr(time, "tzset"):
    time.tzset()

from converter import (
    append_custom_scrobbles,
    clean_lastfm_json,
    convert,
    normalize,
    parse_custom_scrobbles,
)
from scrobble_db import (
    add_manual_scrobbles,
    connect,
    import_lastfm_json,
    load_stats,
    merge_foobar_stats,
    merge_strawberry_stats,
)


class CleanLastfmJsonTests(unittest.TestCase):
    def test_keeps_track_fields_and_removes_export_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            source_path = Path(directory) / "export.json"
            output_path = Path(directory) / "clean.json"
            source_data = [
                {
                    "track": [
                        {
                            "artist": {
                                "#text": "Björk",
                                "url": "https://example.test/artist",
                                "mbid": "artist-id",
                            },
                            "album": {
                                "#text": "Debut",
                                "image": [{"#text": "cover.jpg"}],
                            },
                            "name": "Human Behaviour",
                            "date": {
                                "uts": "1234567890",
                                "#text": "13 Feb 2009, 23:31",
                            },
                            "image": [{"#text": "track.jpg"}],
                            "url": "https://example.test/track",
                        }
                    ],
                    "total": 1,
                },
                {"track": [{"artist": {"#text": "Other"}, "name": "Song"}]},
            ]
            source_path.write_text(
                json.dumps(source_data, ensure_ascii=False),
                encoding="utf-8"
            )
            original_contents = source_path.read_text(encoding="utf-8")
            progress_messages = []

            count = clean_lastfm_json(
                source_path,
                output_path,
                progress_callback=progress_messages.append
            )

            cleaned = json.loads(output_path.read_text(encoding="utf-8"))
            self.assertEqual(count, 2)
            self.assertEqual(progress_messages[0], "Loading Last.fm JSON...")
            self.assertIn("Cleaning tracks: 2 / 2", progress_messages)
            self.assertEqual(progress_messages[-1], "Saving cleaned JSON...")
            self.assertEqual(
                cleaned,
                [
                    {
                        "track": [
                            {
                                "artist": {"#text": "Björk"},
                                "album": {"#text": "Debut"},
                                "name": "Human Behaviour",
                                "date": {
                                    "uts": "1234567890",
                                    "#text": "13 Feb 2009, 23:31",
                                },
                            },
                            {
                                "artist": {"#text": "Other"},
                                "name": "Song",
                            },
                        ]
                    }
                ]
            )
            self.assertEqual(
                source_path.read_text(encoding="utf-8"),
                original_contents
            )

    def test_refuses_to_overwrite_source(self):
        with tempfile.TemporaryDirectory() as directory:
            source_path = Path(directory) / "export.json"
            source_path.write_text("[]", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "different output file"):
                clean_lastfm_json(source_path, source_path)

            self.assertEqual(source_path.read_text(encoding="utf-8"), "[]")

    def test_rejects_non_list_export(self):
        with tempfile.TemporaryDirectory() as directory:
            source_path = Path(directory) / "export.json"
            output_path = Path(directory) / "clean.json"
            source_path.write_text("{}", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "contain a list"):
                clean_lastfm_json(source_path, output_path)

            self.assertFalse(output_path.exists())


class CustomScrobbleTests(unittest.TestCase):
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

    def test_appends_tracks_to_a_custom_copy_without_changing_source(self):
        with tempfile.TemporaryDirectory() as directory:
            source_path = Path(directory) / "clean.json"
            output_path = Path(directory) / "clean_custom.json"
            source_contents = (
                "[\n"
                "    {\n"
                '        "track": [\n'
                '            {"name": "Existing"}\n'
                "        ]\n"
                "    }\n"
                "]\n"
            )
            source_path.write_text(source_contents, encoding="utf-8")

            count = append_custom_scrobbles(
                source_path,
                output_path,
                "Added song | Added artist | Added album | "
                "2026-12-11T13:15:00Z"
            )

            result = json.loads(output_path.read_text(encoding="utf-8"))
            self.assertEqual(count, 1)
            self.assertEqual(
                result[0]["track"][0],
                {
                    "artist": {"#text": "Added artist"},
                    "name": "Added song",
                    "album": {"#text": "Added album"},
                    "date": {
                        "uts": "1796994900",
                        "#text": "11 Dec 2026, 13:15",
                    },
                }
            )
            self.assertEqual(result[0]["track"][1], {"name": "Existing"})
            self.assertTrue(
                output_path.read_text(encoding="utf-8").startswith("[\n    {")
            )
            self.assertEqual(
                source_path.read_text(encoding="utf-8"),
                source_contents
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
            self.assertIn("2026-12-12 14:52:00 UTC", run_log)
            self.assertIn(
                "1 - Warlord - Devil Drink (Warlord) was 0, now 2",
                application_log
            )
            self.assertIn("Latest scrobble (chronological):", application_log)
            self.assertTrue(any(
                "2026-12-12 14:52:00 UTC" in line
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


class ScrobbleDatabaseTests(unittest.TestCase):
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
            track = stats["band|record|tune"]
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
            track = stats["artist|album|song"]
            self.assertEqual(track["count"], 7)
            self.assertEqual(track["last"], 400)


class TrackNameNormalizationTests(unittest.TestCase):
    def test_preserves_names_in_non_latin_scripts(self):
        self.assertEqual(normalize("Αθήνα"), "αθηνα")
        self.assertEqual(normalize("東京事変"), "東京事変")


if __name__ == "__main__":
    unittest.main()

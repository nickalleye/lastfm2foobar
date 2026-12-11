import json
import tempfile
import unittest
from pathlib import Path

from converter import clean_lastfm_json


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

            count = clean_lastfm_json(source_path, output_path)

            cleaned = json.loads(output_path.read_text(encoding="utf-8"))
            self.assertEqual(count, 2)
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


if __name__ == "__main__":
    unittest.main()

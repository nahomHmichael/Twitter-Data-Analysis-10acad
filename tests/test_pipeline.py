import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from tweet_analysis.pipeline import load, render


class PipelineTest(unittest.TestCase):
    def test_idempotent_ingest_and_traceable_report(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.jsonl"
            source.write_text(
                json.dumps(
                    {
                        "id_str": "example",
                        "full_text": "Great bus service! https://example.org <tag>",
                        "lang": "en",
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            conn = sqlite3.connect(":memory:")
            self.addCleanup(conn.close)
            self.assertEqual(load(conn, source), 1)
            self.assertEqual(load(conn, source), 1)
            result = conn.execute(
                "SELECT tweet_id, topic, topic_evidence, sentiment FROM tweets"
            ).fetchall()
            self.assertEqual(result, [("example", "transport", "bus", "positive")])
            page = render(conn)
            self.assertIn("example", page)
            self.assertIn("&lt;tag&gt;", page)
            self.assertNotIn("https://example.org", page)

    def test_invalid_input_does_not_partially_replace_data(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.jsonl"
            source.write_text(
                '{"id_str":"one","full_text":"Great bus","lang":"en"}\n',
                encoding="utf-8",
            )
            conn = sqlite3.connect(":memory:", isolation_level=None)
            self.addCleanup(conn.close)
            load(conn, source)
            source.write_text(
                '{"id_str":"one","full_text":"Bad school","lang":"en"}\n{}\n',
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "line 2"):
                load(conn, source)
            self.assertEqual(
                conn.execute("SELECT topic FROM tweets").fetchone(), ("transport",)
            )

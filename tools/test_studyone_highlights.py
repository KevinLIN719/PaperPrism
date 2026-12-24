"""Unit tests for reader text highlights persistence in store.py and server.py."""

import tempfile
import unittest
from pathlib import Path

import server
import store


class ReaderHighlightsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._orig_store_dir = store.STORE_DIR
        store.STORE_DIR = self._tmp.name

    def tearDown(self):
        store.STORE_DIR = self._orig_store_dir
        self._tmp.cleanup()

    def test_highlight_upsert_recolor_and_delete(self):
        sha = "hl-test-sha-1"
        hl = {
            "id": "hl-1",
            "page": 2,
            "color": "yellow",
            "text": "Attention is all you need",
            "rects": [{"x": 0.1, "y": 0.2, "w": 0.35, "h": 0.025}],
            "ts": 1700000000000,
        }
        saved = store.merge(sha, {"highlight": hl})
        self.assertEqual(len(saved["highlights"]), 1)
        self.assertEqual(saved["highlights"][0]["color"], "yellow")

        # Recolor same id -> upsert in place
        updated = store.merge(sha, {"highlight": {**hl, "color": "green"}})
        self.assertEqual(len(updated["highlights"]), 1)
        self.assertEqual(updated["highlights"][0]["color"], "green")

        # Add a second highlight and delete the first
        hl2 = {**hl, "id": "hl-2", "color": "blue"}
        two = store.merge(sha, {"highlight": hl2})
        self.assertEqual([h["id"] for h in two["highlights"]], ["hl-1", "hl-2"])

        after_del = store.merge(sha, {"del_highlight": "hl-1"})
        self.assertEqual([h["id"] for h in after_del["highlights"]], ["hl-2"])

    def test_highlight_validation_rejects_bad_payloads(self):
        sha = "hl-test-sha-2"
        base = {
            "id": "hl-bad",
            "page": 1,
            "color": "pink",
            "rects": [{"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.03}],
        }
        with self.assertRaises(ValueError):
            store.merge(sha, {"highlight": {**base, "color": "neon-orange"}})
        with self.assertRaises(ValueError):
            store.merge(sha, {"highlight": {**base, "page": 0}})
        with self.assertRaises(ValueError):
            store.merge(sha, {"highlight": {**base, "rects": [{"x": -0.1, "y": 0.1, "w": 0.2, "h": 0.03}]}})
        with self.assertRaises(ValueError):
            store.merge(sha, {"highlight": {**base, "rects": []}})

    def test_server_save_paper_accepts_highlight_fields(self):
        src = Path(server.__file__).read_text(encoding="utf-8")
        self.assertIn('"highlight", "del_highlight"', src)
        self.assertIn("'highlights'", src)


if __name__ == "__main__":
    unittest.main()

"""No models, network requests or persistent reading-library changes."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import m1_parse
import server


class ParseSnapshot(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(
            patch.multiple(
                server, ROOT=str(self.root), PAPERS_DIR=str(self.root), _PARSE_CACHE={}
            )
        )
        stack.enter_context(
            patch.multiple(
                m1_parse,
                LAST_PAGE_SIZES={},
                LAST_PAGE_COLS={},
                LAST_EMPTY_REASON=None,
                HYPHEN_VOCAB=set(),
            )
        )
        for n in [1, 2]:
            with m1_parse.pymupdf.open() as doc:
                for i in range(n):
                    doc.new_page(width=n * 200 + i, height=600)
                doc.save(self.root / f"{n}.pdf")

    def test_blank_pages_and_snapshot_after_another_document(self):
        first = server.parse_cached({"path": "2.pdf"})
        self.assertEqual(first["count"], 0)
        self.assertEqual(first["pages"], 2)
        second = server.parse_request({"path": "1.pdf"})
        self.assertEqual(second["page_sizes"], {1: [200, 600]})
        self.assertEqual(first["page_sizes"], {1: [400, 600], 2: [401, 600]})
        self.assertIs(server.parse_cached({"path": "2.pdf"}), first)

    def test_concurrent_cache_miss_parses_once(self):
        gate = threading.Barrier(4)

        def load(_):
            gate.wait(timeout=10)
            return server.parse_cached({"path": "2.pdf"})

        with patch.object(
            server, "parse_request", wraps=server.parse_request
        ) as request:
            with ThreadPoolExecutor(max_workers=4) as workers:
                results = list(workers.map(load, range(4)))
            self.assertEqual(request.call_count, 1)
            self.assertTrue(all(r is results[0] for r in results))

    def test_geometry_refresh_restores_state_after_error(self):
        def abort(_):
            m1_parse.HYPHEN_VOCAB = {"other"}
            m1_parse.LAST_PAGE_SIZES.clear()
            m1_parse.LAST_EMPTY_REASON = "wrong"
            raise ValueError("test failure")

        m1_parse.LAST_PAGE_SIZES[1] = [100, 200]
        with patch.object(m1_parse, "parse_pdf", side_effect=abort):
            with self.assertRaisesRegex(ValueError, "test failure"):
                m1_parse.refresh_caption_geometry("x", {"paras": [{}]})
        self.assertEqual(m1_parse.LAST_PAGE_SIZES, {1: [100, 200]})
        self.assertEqual(m1_parse.HYPHEN_VOCAB, set())
        self.assertIsNone(m1_parse.LAST_EMPTY_REASON)

    def test_failed_read_releases_document(self):
        with patch.object(
            m1_parse, "build_hyphen_vocab", side_effect=ValueError("failed")
        ) as run:
            with self.assertRaisesRegex(ValueError, "failed"):
                m1_parse.parse_pdf(self.root / "1.pdf")
        self.assertTrue(run.call_args.args[0].is_closed)

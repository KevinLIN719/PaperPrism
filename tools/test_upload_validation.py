"""Upload validation, collision handling, and persistence across processes."""
import io
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import server


class UploadRequest:
    def __init__(self, content, name="paper.pdf", declared_length=None):
        self.headers = {
            "X-Filename": name,
            "Content-Length": str(len(content) if declared_length is None else declared_length),
        }
        self.rfile = io.BytesIO(content)
        self.body = None
        self.code = None

    def send_json(self, body, code=200):
        self.body = body
        self.code = code


def make_pdf(encryption=None):
    with server.m1_parse.pymupdf.open() as document:
        page = document.new_page(width=612, height=792)
        page.insert_text((72, 72), "Upload validation regression")
        options = {}
        if encryption is not None:
            options = {
                "encryption": server.m1_parse.pymupdf.PDF_ENCRYPT_AES_256,
                "owner_pw": "owner-password",
                "user_pw": encryption,
            }
        return document.tobytes(**options)


PERSISTENCE_SCRIPT = r'''
import json
import sys
from pathlib import Path

project, directory, mode = sys.argv[1:]
sys.path.insert(0, project)
import server
import store

root = Path(directory)
server.ROOT = str(root)
server.PAPERS_DIR = str(root / "papers")
server.IMPORT_DIR = str(root / "papers" / "imported")
store.STORE_DIR = str(root / "store")

payload = {"path": "papers/imported/persistent.pdf"}
bookmark = {
    "bookmarks": [{
        "id": "bookmark",
        "page": 1,
        "offset": 0.4,
        "color": "#dce8da",
        "question": "Keep my question",
        "questionRef": {"kind": "note", "id": "note"},
    }]
}
note = {"id": "note", "text": "Persistent reading note"}

if mode == "write":
    initial = server.open_paper(payload)
    assert initial["cached"] is False, initial
    saved = server.save_paper({
        **payload,
        "parse": {
            "file": "persistent.pdf",
            "parse_version": server.m1_parse.PARSE_VERSION,
            "paras": [],
            "page_sizes": {"1": [612, 792]},
        },
        "note": note,
        "reading_bookmark": bookmark,
    })
    assert saved["ok"] is True, saved
elif mode != "read":
    raise AssertionError("Unknown mode: " + mode)

opened = server.open_paper(payload)
assert opened["cached"] is True, opened
bundle = opened["bundle"]
assert bundle["reading_bookmark"] == bookmark, bundle
notes = bundle.get("notes") or []
assert any(item.get("id") == note["id"] and item.get("text") == note["text"]
           for item in notes), notes
print(json.dumps({
    "cached": opened["cached"],
    "sha": opened["sha"],
    "notes": notes,
    "reading_bookmark": bundle["reading_bookmark"],
}))
'''


class UploadValidationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.papers = self.root / "papers"
        self.imported = self.papers / "imported"
        self.imported.mkdir(parents=True)
        for attribute, value in (
            ("ROOT", str(self.root)),
            ("PAPERS_DIR", str(self.papers)),
            ("IMPORT_DIR", str(self.imported)),
        ):
            replacement = patch.object(server, attribute, value)
            replacement.start()
            self.addCleanup(replacement.stop)
        self.content = make_pdf()

    def upload(self, content, name="paper.pdf", declared_length=None):
        request = UploadRequest(content, name, declared_length)
        server.Handler.handle_upload(request)
        return request

    def assert_rejected(self, content, declared_length=None):
        before = {
            path.relative_to(self.papers): path.read_bytes()
            for path in self.papers.rglob("*") if path.is_file()
        }
        request = self.upload(content, declared_length=declared_length)
        self.assertEqual(request.code, 400, request.body)
        self.assertIn("error", request.body)
        after = {
            path.relative_to(self.papers): path.read_bytes()
            for path in self.papers.rglob("*") if path.is_file()
        }
        self.assertEqual(after, before)
        self.assertEqual(list(self.root.glob(".paperprism-upload-*")), [])
        return request

    def test_valid_pdf(self):
        request = self.upload(self.content)
        self.assertEqual(request.code, 200, request.body)
        self.assertEqual(request.body, {
            "path": "papers/imported/paper.pdf",
            "name": "paper.pdf",
            "kb": round(len(self.content) / 1024),
        })
        target = self.imported / request.body["name"]
        self.assertEqual(target.read_bytes(), self.content)
        with server.m1_parse.pymupdf.open(str(target)) as document:
            self.assertEqual(document.page_count, 1)
        self.assertEqual(list(self.root.glob(".paperprism-upload-*")), [])

    def test_fake_pdfs(self):
        for content in (
            b"This is plain text renamed to PDF.",
            b"%PDF-1.7\nThis is not a PDF document.\n%%EOF\n",
        ):
            with self.subTest(content=content):
                self.assert_rejected(content)

    def test_password_protected_pdf(self):
        self.assert_rejected(make_pdf(encryption="reader-password"))

    def test_pdf_with_owner_password_and_empty_user_password(self):
        self.assertEqual(self.upload(make_pdf(encryption="")).code, 200)

    def test_empty_and_truncated_request_bodies(self):
        for content, length in (
            (b"", 0),
            (b"", 100),
            (self.content[:100], len(self.content)),
            (self.content, len(self.content) + 1),
        ):
            with self.subTest(body_length=len(content), declared_length=length):
                self.assert_rejected(content, declared_length=length)

    def test_truncated_pdf_with_matching_content_length(self):
        self.assert_rejected(self.content[:len(self.content) // 2])

    def test_pdf_requiring_xref_repair(self):
        xref = self.content.find(b"\nxref\n")
        self.assertGreaterEqual(xref, 0)
        self.assert_rejected(self.content[:xref] + b"\n%%EOF\n")

    def test_invalid_and_oversized_content_lengths(self):
        for length in ("invalid", "1.5", -1, 80 * 1024 * 1024 + 1):
            with self.subTest(length=length):
                self.assert_rejected(self.content, declared_length=length)

    def test_missing_content_length(self):
        request = UploadRequest(self.content)
        del request.headers["Content-Length"]
        server.Handler.handle_upload(request)
        self.assertEqual(request.code, 400, request.body)
        self.assertEqual(list(self.imported.iterdir()), [])

    def test_filename_decoding_and_extension(self):
        request = self.upload(self.content, name="my%20paper")
        self.assertEqual(request.code, 200, request.body)
        self.assertEqual(request.body["name"], "my paper.pdf")

    def test_existing_filenames_are_preserved(self):
        existing = self.imported / "paper.pdf"
        existing.write_bytes(self.content)
        occupied_suffix = self.imported / "paper-1.pdf"
        occupied_suffix.write_bytes(self.content)
        request = self.upload(self.content)
        self.assertEqual(request.code, 200, request.body)
        self.assertEqual(request.body["name"], "paper-2.pdf")
        self.assertEqual(existing.read_bytes(), self.content)
        self.assertEqual(occupied_suffix.read_bytes(), self.content)
        self.assert_rejected(b"invalid replacement")

    def test_concurrent_valid_uploads_use_unique_filenames(self):
        count = 8
        barrier = threading.Barrier(count)

        def upload_together(index):
            barrier.wait(timeout=20)
            return self.upload(self.content)

        with ThreadPoolExecutor(max_workers=count) as pool:
            requests = list(pool.map(upload_together, range(count)))
        for request in requests:
            self.assertEqual(request.code, 200, request.body)
        names = [request.body["name"] for request in requests]
        expected = {"paper.pdf"} | {
            "paper-%d.pdf" % suffix for suffix in range(1, count)
        }
        self.assertEqual(set(names), expected)
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual({path.name for path in self.imported.iterdir()}, expected)
        for name in names:
            self.assertEqual((self.imported / name).read_bytes(), self.content)
        self.assertEqual(list(self.root.glob(".paperprism-upload-*")), [])

    def test_publication_failure_cleans_staging_without_exposing_content(self):
        with patch.object(server.os, "replace", side_effect=OSError("publication failed")):
            request = self.upload(self.content)
        self.assertEqual(request.code, 500, request.body)
        self.assertEqual(list(self.imported.iterdir()), [])
        self.assertEqual(list(self.root.glob(".paperprism-upload-*")), [])

    def test_notes_and_bookmarks_survive_two_fresh_processes(self):
        (self.imported / "persistent.pdf").write_bytes(self.content)
        results = []
        for mode in ("write", "read"):
            completed = subprocess.run(
                [sys.executable, "-c", PERSISTENCE_SCRIPT,
                 str(PROJECT_ROOT), str(self.root), mode],
                cwd=str(PROJECT_ROOT),
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=60,
            )
            self.assertEqual(
                completed.returncode, 0,
                "Process %s failed:\n%s\n%s" % (
                    mode, completed.stdout, completed.stderr,
                ),
            )
            results.append(json.loads(completed.stdout.strip().splitlines()[-1]))
        self.assertTrue(results[1]["cached"])
        self.assertEqual(results[0]["sha"], results[1]["sha"])
        self.assertEqual(results[0]["notes"], results[1]["notes"])
        self.assertEqual(
            results[0]["reading_bookmark"], results[1]["reading_bookmark"],
        )


if __name__ == "__main__":
    unittest.main()

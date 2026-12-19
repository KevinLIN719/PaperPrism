"""Notebook CRUD is isolated in a temporary library; no user records are touched."""
import copy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server  # noqa: E402
import store  # noqa: E402


class NotebookRecordTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        (root / 'papers').mkdir()
        self.pdf = root / 'papers' / 'test.pdf'
        self.pdf.write_bytes(b'temporary PDF identity')
        for owner, key, value in [(server, 'ROOT', str(root)), (server, 'PAPERS_DIR', str(root / 'papers')),
                                  (store, 'STORE_DIR', str(root / 'store'))]:
            context = patch.object(owner, key, value)
            context.start()
            self.addCleanup(context.stop)
        self.sha = store.sha_of(self.pdf)
        self.parsed = {'parse_version': server.m1_parse.PARSE_VERSION, 'paras': [
            {'i': 0, 'page': 1, 'text': 'original source'}]}

    def save(self, **payload):
        return server.save_paper({'path': 'papers/test.pdf', **payload})

    def test_all_kinds_update_delete_reopen_and_reparse(self):
        for kind in ['note', 'formula', 'clip', 'question', 'review']:
            self.save(entry={'id': kind, 'kind': kind, 'text': '<script>plain text</script>',
                             'detail': 'annotation', 'tags': ['方法', '方法'], 'resolved': False,
                             'page': 1, 'idx': 0, 'bounds': [.1, .2, .5, .6],
                             'source': {'text': 'evidence', 'page': 1}, 'ts': 1234})
        self.save(entry={'id': 'question', 'kind': 'question', 'text': 'resolved', 'resolved': True})
        data = store.load(self.sha)
        self.assertEqual(len(data['entries']), 5)
        self.assertEqual(data['entries'][0]['tags'], ['方法'])
        self.assertTrue(next(e for e in data['entries'] if e['id'] == 'question')['resolved'])
        result = self.save(parse=self.parsed)
        self.assertEqual(len(result['reading_bundle']['entries']), 5)
        # Avoid PDF geometry refresh: the test PDF deliberately has no parseable content.
        with patch.object(server.m1_parse, 'refresh_caption_geometry', return_value=False):
            self.assertEqual(len(server.open_paper({'path': 'papers/test.pdf'})['bundle']['entries']), 5)
        self.save(del_entry='clip')
        self.assertEqual(len(store.load(self.sha)['entries']), 4)
        # Parser version changes must not discard independent notebook entries.
        with patch.object(server.m1_parse, 'PARSE_VERSION', 'future'):
            self.assertFalse(server.open_paper({'path': 'papers/test.pdf'})['cached'])
        self.assertEqual(len(self.save(parse=self.parsed)['reading_bundle']['entries']), 4)

    def test_edit_and_undo_preserve_every_anchor_field(self):
        self.save(parse=self.parsed, note={'id': 'n', 'idx': 0, 'text': 'before', 'ts': 1})
        before = copy.deepcopy(store.load(self.sha)['notes'][0])
        self.save(edit_note={'id': 'n', 'text': 'after'})
        after = store.load(self.sha)['notes'][0]
        self.assertEqual({**before, 'text': 'after'}, after)
        self.save(del_note='n')
        self.save(note=after)
        self.save(note=after)
        self.assertEqual(store.load(self.sha)['notes'], [after])

    def test_invalid_changes_are_atomic(self):
        self.save(entry={'id': 'n', 'kind': 'note', 'text': 'retained'})
        before = store.load(self.sha)
        invalid = [{'id': 'n', 'kind': []}, {'id': 'n', 'kind': 'html'},
                   {'id': 'n', 'kind': 'note', 'text': 'x' * 20001},
                   {'id': 'n', 'kind': 'note', 'tags': 'bad'},
                   {'id': 'n', 'kind': 'note', 'tags': [7]},
                   {'id': 'n', 'kind': 'note', 'resolved': 1},
                   {'id': 'n', 'kind': 'note', 'bounds': [0, 0, float('nan'), 1]},
                   {'id': 'n', 'kind': 'note', 'source': {'text': 'x' * 65536}},
                   {'id': 'n', 'kind': 'note', 'page': True}]
        for item in invalid:
            with self.subTest(item=str(item)[:100]), self.assertRaises(ValueError):
                self.save(entry=item)
            self.assertEqual(store.load(self.sha), before)
        with self.assertRaises(ValueError):
            self.save(edit_note={'id': 'missing', 'text': 'no'})
        with self.assertRaises(ValueError):
            self.save(del_entry=[])


if __name__ == '__main__':
    unittest.main()

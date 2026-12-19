"""Personal note migrations use a temporary library, never the real store."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import note_anchors  # noqa: E402
import store  # noqa: E402


def parsed(*texts, version='new'):
    return {'parse_version': version, 'paras': [{'i': i, 'page': 1, 'text': text} for i, text in enumerate(texts)]}


class NoteAnchorTests(unittest.TestCase):
    def migrate(self, old, new):
        return note_anchors.migrate([{'id': 'n', 'idx': 0, 'text': '我的笔记'}], old, new)[0]

    def test_shift_keeps_original_snapshot(self):
        result = self.migrate(parsed('original', version='old'), parsed('inserted', 'original'))
        self.assertEqual(result['idx'], 1)
        self.assertEqual(result['source']['parse_version'], 'old')
        self.assertEqual(result['text'], '我的笔记')

    def test_known_selection_of_repeated_text_stays_attached(self):
        doc = parsed('same', 'same')
        result = note_anchors.attach_current({'idx': 1, 'text': 'note'}, doc)
        self.assertEqual(result['idx'], 1)
        self.assertEqual(result['anchor_status'], 'attached')
        self.assertIsNone(note_anchors.relocate(result, doc)['idx'])

    def test_unselectable_text_and_substrings_are_not_anchors(self):
        doc = parsed('net', 'internet')
        doc['paras'][0]['selectable'] = False
        self.assertIsNone(self.migrate(parsed('net'), doc)['idx'])
        self.assertIsNone(self.migrate(parsed('x²'), parsed('x2'))['idx'])

    def test_cross_page_split(self):
        doc = parsed('sample', 'text')
        doc['paras'][1]['page'] = 2
        self.assertEqual(self.migrate(parsed('sample text'), doc)['anchor_indices'], [0, 1])

    def test_split_and_merge(self):
        result = self.migrate(parsed('alpha beta'), parsed('alpha', 'beta'))
        self.assertEqual(result['anchor_indices'], [0, 1])
        self.assertEqual(result['anchor_reason'], 'split')
        self.assertEqual(self.migrate(parsed('alpha'), parsed('intro alpha end'))['anchor_reason'], 'merged')

    def test_duplicate_and_same_index_unrelated_are_unresolved(self):
        for target, reason in [(parsed('alpha', 'alpha'), 'ambiguous'), (parsed('different'), 'not_found'),
                               (parsed('alpha alpha'), 'ambiguous')]:
            result = self.migrate(parsed('alpha'), target)
            self.assertIsNone(result['idx'])
            self.assertEqual(result['anchor_reason'], reason)
            self.assertEqual(result['source']['text'], 'alpha')

    def test_no_source_never_uses_new_index(self):
        result = self.migrate(None, parsed('wrong'))
        self.assertEqual(result['anchor_reason'], 'missing_source')

    def test_overlapping_occurrences_remain_ambiguous(self):
        self.assertEqual(self.migrate(parsed('aa'), parsed('aaa'))['anchor_reason'], 'ambiguous')

    def test_repeated_unresolved_migration_keeps_evidence(self):
        first = self.migrate(parsed('original', version='old'), parsed('different'))
        second = note_anchors.migrate([first], parsed('different'), parsed('other'))[0]
        self.assertEqual(second['source'], first['source'])
        self.assertIsNone(second['idx'])
        third = note_anchors.migrate([second], parsed('other'), parsed('prefix', 'original'))[0]
        self.assertEqual(third['idx'], 1)
        self.assertEqual(third['source'], first['source'])

    def test_temporary_library_pending_reparse_and_manual_reanchor(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(store, 'STORE_DIR', tmp):
            sha = 'c' * 64
            old = parsed('alpha', version='old')
            data = store.merge(sha, {'parse': old, 'note': {'id': 'n', 'idx': 0, 'text': 'saved'}})
            data['notes'] = note_anchors.migrate(data['notes'], old, None)
            data.pop('parse')
            store.save(sha, data)
            self.assertEqual(store.load(sha)['notes'][0]['anchor_reason'], 'parse_pending')
            data = store.merge(sha, {'parse': parsed('unrelated', 'alpha')})
            self.assertEqual(data['notes'][0]['idx'], 1)
            data = store.merge(sha, {'note_reanchor': {'id': 'n', 'idx': 0, 'parse_version': 'new'}})
            self.assertEqual(data['notes'][0]['source']['text'], 'alpha')
            data = store.merge(sha, {'parse': parsed('prefix', 'unrelated', 'alpha')})
            self.assertEqual(data['notes'][0]['idx'], 1)
            self.assertEqual(data['notes'][0]['text'], 'saved')
            with self.assertRaises(ValueError):
                store.merge(sha, {'note_reanchor': {'id': 'n', 'idx': 0, 'parse_version': 'old'}})


if __name__ == '__main__':
    unittest.main()

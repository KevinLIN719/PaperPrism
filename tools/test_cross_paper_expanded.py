import json
import sys
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tools'))
from evaluate_cross_paper_expanded import evaluate


class ExpandedTests(unittest.TestCase):
    @unittest.skipUnless(all((ROOT/'papers_audit'/p).exists() for p in
        ['c1_cvpr_mae.pdf','c1_iccv_maskrcnn.pdf','c9_arxiv_dropout.pdf','c9_neurips_transformer.pdf']),
        'optional expanded development PDFs unavailable')
    def test_added_papers_catalogue_snapshots_and_selected_cells(self):
        gold=json.loads((ROOT/'tools/fixtures/cross_paper_expanded.json').read_text(encoding='utf-8'))
        for paper in gold['papers']:
            with self.subTest(source=paper['path']):
                result=evaluate(paper)
                self.assertTrue(result['passed'],result['checks'])


if __name__=='__main__':unittest.main()

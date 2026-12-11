import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import m1_parse
import table_text_layout
import table_reader


class RuledNumericTests(unittest.TestCase):
    def read(self, variant='plain'):
        with tempfile.TemporaryDirectory() as tmp, m1_parse.pymupdf.open() as doc:
            page = doc.new_page()
            page.insert_text((50, 65), 'Table 1: Summary')
            for y in (90, 115, 180):
                page.draw_line((50, y), (500, y))
            for x, value in zip((50, 230, 370), ('Variable', 'Never Treated', 'Treated Post')):
                page.insert_text((x, 108), value)
            for n, row in enumerate([['Group Alpha', '3,007,501', '.081'], ['Group Beta', '18', '-.072']]):
                y = 138+n*22
                page.insert_text((50, y), row[0])
                for col in (1, 2):
                    if variant == 'missing' and n == 1 and col == 1:
                        continue
                    right = 300 if col == 1 else 430
                    value = row[col]
                    page.insert_text((right-m1_parse.pymupdf.get_text_length(value, fontsize=11), y), value)
                if variant == 'extra':
                    page.insert_text((180, y), '15')
            if variant == 'multilevel':
                page.insert_text((230, 125), '(1)')
            path = Path(tmp)/'numeric.pdf'
            doc.save(path)
            with m1_parse.pymupdf.open(path) as reopened:
                item = {'idx':None,'page':1,'caption':'Table 1: Summary',
                        'regions':[{'page':1,'bounds':[50/595,89/842,500/595,181/842]}]}
                return table_text_layout.read_ruled(reopened[0], item, table_reader.normalized)

    def test_right_aligned_numbers_preserve_values(self):
        result = self.read()
        self.assertEqual(result['header'], ['Variable', 'Never Treated', 'Treated Post'])
        self.assertEqual([r['cells'] for r in result['rows']], [
            ['Group Alpha','3,007,501','.081'], ['Group Beta','18','-.072']])

    def test_bad_rows_refuse_whole_table(self):
        for variant in ('missing','extra','multilevel'):
            with self.subTest(variant=variant):
                self.assertIsNone(self.read(variant))


if __name__ == '__main__':
    unittest.main()

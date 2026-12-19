"""Offline OCR regression checks without a Windows dependency."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf

import m1_parse
import ocr_layout
import figure_catalogue
import server
import store
import table_reader
from tools.ocr_book import write_copy


class BookTests(unittest.TestCase):
    def test_scanned_overlay_and_visible_text_are_distinguished(self):
        with pymupdf.open() as doc, pymupdf.open() as source:
            original = source.new_page(width=240, height=320)
            original.insert_text((30, 50), "Original scan artwork")
            image = original.get_pixmap().tobytes("png")
            page = doc.new_page(width=240, height=320)
            page.insert_image(page.rect, stream=image)
            page.insert_text((30, 50), "Searchable OCR overlay", render_mode=3)
            self.assertTrue(ocr_layout.is_scan(doc))
            page.insert_text((30, 90), "A full line of selectable visible native text on a large image.")
            self.assertFalse(ocr_layout.is_scan(doc))

    def test_outline_combines_only_a_confirmed_wrapped_title(self):
        with pymupdf.open() as doc:
            doc.new_page()
            doc.new_page().insert_text((30, 50), "1.1 Overview")
            page = doc.new_page()
            page.insert_text((30, 50), "1.2完整标题", fontname="china-s")
            doc.new_page().insert_text((30, 50), "Chapter index at the end")
            doc.set_toc([[1, "Chapter 1", 2], [2, "1.1 Overview", 2], [2, "1.2完整", 3], [2, "标题", 3]])
            self.assertEqual(ocr_layout.book_outline(doc), [
                {"level": 1, "title": "Chapter 1", "page": 2},
                {"level": 2, "title": "1.1 Overview", "page": 2},
                {"level": 2, "title": "1.2完整标题", "page": 3},
            ])

    def test_cached_scan_reparses_without_losing_reading_records(self):
        with tempfile.TemporaryDirectory() as tmp, pymupdf.open() as doc:
            path = Path(tmp) / "book.pdf"
            doc.new_page().insert_text((30, 50), "Chapter 1")
            doc.set_metadata({"keywords": "PaperPrism-OCR-v1"})
            doc.set_toc([[1, "Chapter 1", 1]])
            doc.save(path)
            with patch.multiple(server, ROOT=tmp, PAPERS_DIR=tmp, _PARSE_CACHE={}), patch.object(store, "STORE_DIR", tmp):
                payload = {"path": path.name}
                sha, _, _ = server.paper_sha(payload)
                bookmark = {"bookmarks": [{"page": 1}]}
                store.save(sha, {"parse": {"parse_version": m1_parse.PARSE_VERSION, "paras": [],
                                           "ocr_book": True, "ocr_layout_version": ocr_layout.VERSION - 1},
                                 "reading_bookmark": bookmark, "entries": [{"id": "entry"}]})
                self.assertTrue(server.open_paper(payload)["stale"])
                parsed = server.parse_cached(payload)
                self.assertEqual(parsed["reading_mode"], "scan")
                self.assertTrue(parsed["book_outline"])
                server.save_paper({**payload, "parse": parsed})
                reopened = server.open_paper(payload)
                self.assertTrue(reopened["cached"])
                self.assertEqual(reopened["bundle"]["parse"]["book_outline"], parsed["book_outline"])
                self.assertEqual(reopened["bundle"]["reading_bookmark"], bookmark)
                self.assertEqual(reopened["bundle"]["entries"], [{"id": "entry"}])

    def test_reader_keeps_book_paragraph_numbers_after_layout_index_appears(self):
        with tempfile.TemporaryDirectory() as tmp, pymupdf.open() as doc:
            path = Path(tmp) / "book.pdf"
            page = doc.new_page(width=300, height=300)
            page.insert_text((35, 55), "This first line is long enough for the paragraph to continue.", fontsize=9)
            page.insert_text((35, 66), "The next line belongs to the same paragraph.", fontsize=9)
            _, last_box = ocr_layout.page_lines(page)[-1]
            doc.set_metadata({"keywords": "PaperPrism-OCR-v1"})
            doc.save(path)
            with patch.multiple(server, ROOT=tmp, PAPERS_DIR=tmp, _PARSE_CACHE={}), patch.object(store, "STORE_DIR", tmp):
                payload = {"path": path.name}
                sha, full, _ = server.paper_sha(payload)
                with patch.object(ocr_layout, "model_boxes", return_value=[]):
                    saved = server.parse_cached(payload)
                self.assertEqual(saved["count"], 1)
                server.save_paper({**payload, "parse": saved})
                server._PARSE_CACHE.clear()  # Restart after completing the sidecar index.
                with patch.object(ocr_layout, "model_boxes", return_value=[("title", last_box)]):
                    self.assertEqual(server.parse_cached(payload)["count"], 2)
                    restored = server.open_paper(payload)["bundle"]["parse"]
                    used_by_reader = server.reader_parse(payload, sha, full)
                self.assertEqual(used_by_reader["paras"], restored["paras"])
                self.assertEqual(used_by_reader["count"], 1)

    def test_manual_table_keeps_requested_bounds_and_full_row_extent(self):
        with tempfile.TemporaryDirectory() as tmp, pymupdf.open() as doc:
            path = Path(tmp) / "book.pdf"
            page = doc.new_page(width=250, height=250)
            for y, name, value in [(60, "Left", "11"), (80, "Middle", "22"), (100, "Right", "33")]:
                page.insert_text((40, y), name, render_mode=3)
                page.insert_text((140, y), value, render_mode=3)
            page.insert_text((40, 150), "Ignore me", render_mode=3)
            doc.set_metadata({"keywords": "PaperPrism-OCR-v1"})
            doc.save(path)
            bounds = [.1, .15, .75, .5]
            segment = table_reader.read_region(path, {"page": 1, "bounds": bounds})["segments"][0]
            self.assertEqual(segment["original_bounds"], bounds)
            self.assertEqual([row["cells"] for row in segment["rows"]], [["Left", "11"], ["Middle", "22"], ["Right", "33"]])
            self.assertGreater(segment["rows"][0]["bounds"][2], .56)
            with self.assertRaises(ValueError):
                table_reader.read_region(path, {"page": 1, "bounds": [0, 0, 2, 1]})

    def test_raised_note_and_indentation(self):
        rect = pymupdf.Rect
        lines = ocr_layout.clean_lines([
            ("坐标变换", rect(10, 20, 50, 30)), ("①", rect(51, 16, 57, 24)),
            ("需要明确方向", rect(58, 20, 118, 30))])
        self.assertEqual(lines[0][0], "坐标变换①需要明确方向")
        para = {"kind": "body", "text": lines[0][0]}
        recent = [(lines[0][1], para)]
        self.assertIs(m1_parse._ocr_continuation(recent, rect(10, 33, 100, 43), "然后"), para)
        self.assertIsNone(m1_parse._ocr_continuation(recent, rect(30, 33, 100, 43), "另起一段"))

    def test_book_caption_and_reject_background(self):
        self.assertEqual(figure_catalogue.caption_key("图2-10矢量"), ("figure", "2-10"))
        self.assertEqual(figure_catalogue.caption_key("表13-1试件"), ("table", "13-1"))
        rect = pymupdf.Rect
        lines = [("图2-2 确定姿态", rect(110, 240, 190, 255)),
                 ("图2-2中矢量AP是", rect(15, 70, 140, 80))]
        with pymupdf.open() as doc:
            page = doc.new_page(width=300, height=400)
            page.draw_rect(rect(75, 105, 225, 226), color=(0, 0, 0), width=3)
            found = ocr_layout.regions(page, lines)
            self.assertEqual(list(found), [0])
            ocr_layout.refine(found, lines, [('figure', page.rect)], page)
            self.assertLess(found[0].width, 200)
            self.assertLessEqual(found[0].y1, 240)

    def test_overlay_and_reading(self):
        with tempfile.TemporaryDirectory() as folder, pymupdf.open() as doc:
            cache = Path(folder)
            page = doc.new_page(width=240, height=320)
            page.draw_rect((10, 10, 120, 120))
            before = page.get_pixmap().samples
            doc.new_page().insert_text((50, 80), "Original text")
            doc.set_toc([[1, "Chapter", 1]])
            rows = [[["旋转矩阵描述物体的姿态", 30, 30, 120, 10]],
                    [["{B}", 190, 34, 20, 10]],
                    [["以及坐标系", 12, 44, 50, 10]]]
            (cache / "0.json").write_text(json.dumps([240, 320, rows]), encoding="utf8")
            dest = cache / "copy.pdf"
            write_copy(doc, cache, dest)
            with pymupdf.open(dest) as out:
                self.assertEqual(out.get_toc(), doc.get_toc())
                self.assertEqual(out[0].get_pixmap().samples, before)
                self.assertIn("Original text", out[1].get_text())
            first = m1_parse.parse_pdf(dest, only_page=1)
            self.assertTrue(first[0]["ocr_book"])
            self.assertEqual(first[0]["text"], "旋转矩阵描述物体的姿态以及坐标系")
            self.assertEqual(len(first[0]["rects"]), 2)
            self.assertEqual(first[1]["text"], "{B}")
            with self.assertRaises(FileExistsError):
                write_copy(doc, cache, dest)

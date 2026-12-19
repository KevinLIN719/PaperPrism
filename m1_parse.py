"""PDF parser extracting reading-order paragraphs, headings, captions, code blocks, and layout geometry."""

import sys
import json
import argparse
import threading
from pathlib import Path
from statistics import median

# Fall back to vendored PyMuPDF wheel path when not globally installed.
try:
    import pymupdf
except ImportError:
    sys.path.insert(0, str(Path(__file__).resolve().parent / "vendor" / "pymupdf_pkg"))
    import pymupdf

import re

import ocr_layout

LIGATURES = {"\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi",
             "\ufb04": "ffl", "\ufb05": "ft", "\ufb06": "st"}
ARXIV_STAMP = re.compile(r"^arXiv:\d{4}\.\d{4,5}v\d+\s*(\[[^\]]+\])?\s*\d{1,2}\s+\w+\s+\d{4}\s*", re.I)


# Decode Adobe Symbol/SymbolGreek PUA codepoints only within matching symbol fonts.
SYMBOL_GREEK = dict(zip("ABGDEZHQIKLMNXOPRSTUFCYWabgdezhqiklmnxoprstufcyw",
                       "ΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΣΤΥΦΧΨΩαβγδεζηθικλμνξοπρστυφχψω"))
SYMBOL_GREEK.update({"J": "ϑ", "j": "ϕ", "V": "ς", "v": "ϖ"})
SYMBOL_MATH = {0xA3: "≤", 0xA5: "∞", 0xB1: "±", 0xB3: "≥", 0xB4: "×",
               0xB8: "÷", 0xB9: "≠", 0xBB: "≈", 0xD6: "√", 0xE5: "∑", 0xF2: "∫"}


def normalize_math_spans(spans, mark_subscripts=True, subscript_patches=None):
    """Normalize Symbol font codepoints and short subscripts without shifting positions."""
    for index, span in enumerate(spans):
        font = re.sub(r"^[A-Z]{6}\+", "", span.get("font", ""))
        text = span.get("text", "")
        if re.fullmatch(r"Symbol(?:Greek)?(?:[-, ]?(?:Bold|Italic|Oblique|Regular))*", font, re.I):
            text = "".join(SYMBOL_GREEK.get(chr(ord(c)-0xF000), SYMBOL_MATH.get(ord(c)-0xF000, c))
                           if 0xF000 <= ord(c) <= 0xF0FF else c for c in text)
        if index:
            base = spans[index-1]
            size = base.get("size", 0)
            origin = span.get("origin", (0, 0))
            before = base.get("origin", (0, 0))
            if (re.fullmatch(r"[A-Za-zΑ-ω]", base.get("text", ""))
                    and re.fullmatch(r"[A-Za-z0-9]{1,4}", text)
                    and size and span.get("size", size) < size * .85
                    and size * .08 < origin[1]-before[1] < size * .45
                    and -.5 <= span["bbox"][0]-base["bbox"][2] <= size * .25):
                if mark_subscripts:
                    text = "_{" + text + "}"
                elif subscript_patches is not None:
                    subscript_patches.append((base['text'] + text, base['text'] + "_{" + text + "}", span['bbox']))
        span["text"] = text
    return spans


def clean_text(t):
    """Expand typographic ligatures, strip control chars, and remove arXiv stamps."""
    for k, v in LIGATURES.items():
        t = t.replace(k, v)
    t = CTRL.sub(" ", t)
    return ARXIV_STAMP.sub("", t)


CTRL = re.compile("[" + "".join(chr(c) for c in list(range(0, 9)) + [11] + list(range(14, 32)) + [127]) + "]")


def prose_score(t):
    """Fraction of tokens that are alphabetic words (>=2 chars) to filter table/math debris."""
    toks = t.split()
    if not toks:
        return 0.0
    good = sum(1 for w in toks if len(w) >= 2 and w.strip(".,;:()[]").isalpha())
    return good / len(toks)


def build_hyphen_vocab(doc):
    """Collect hyphenated words across the document to distinguish hard vs. soft line-break hyphens."""
    words = set()
    for page in doc:
        for w in page.get_text("text").split():
            w = w.strip(".,;:()[]\"'")
            if "-" in w and len(w) > 3:
                words.add(w.lower())
    return words


HYPHEN_VOCAB = set()


def join_lines(lines):
    """Join wrapped lines while preserving true hyphenated compounds via HYPHEN_VOCAB."""
    out = ""
    for raw in lines:
        t = raw.strip().replace("\u00ad", "")
        if not t:
            continue
        if not out:
            out = t
        elif out.endswith("-") and t[:1].isalpha():
            stem = out[:-1].rsplit(" ", 1)[-1].lower()
            nxt = t.split(" ", 1)[0].lower()
            # Keep hyphen for capitalized compounds or attested hyphenated vocabulary.
            if not t[:1].islower():
                out = out + t
            elif any(w.startswith(stem + "-" + nxt) for w in HYPHEN_VOCAB):
                out = out + t
            else:
                out = out[:-1] + t
        else:
            out = out + " " + t
    return out


def median_line_height(blocks):
    hs = [b["h"] for b in blocks if b["nlines"] > 0]
    return median(hs) if hs else 12.0


def merge_same_line(lines):
    """Merge PyMuPDF line fragments sharing the same visual baseline into a single line."""
    # Cap merged width by the widest line in the block to avoid merging across columns.
    if not lines:
        return lines
    max_w = max(l["bbox"][2] - l["bbox"][0] for l in lines)
    out = []
    # Input must already be in reading order; re-sorting by y can misorder fragments with tiny y jitter.
    for l in lines:
        if out:
            prev = out[-1]
            same_y = abs(l["bbox"][1] - prev["bbox"][1]) < 2.0
            adjacent = l["bbox"][0] - prev["bbox"][2] < 20
            fits = (l["bbox"][2] - prev["bbox"][0]) <= max_w * 1.02 + 2
            if same_y and adjacent and fits and l["bbox"][0] >= prev["bbox"][2] - 2:
                t_prev = "".join(sp["text"] for sp in prev["spans"])
                sep = "" if t_prev.endswith("-") else " "
                size = max((sp["size"] for sp in prev["spans"]), default=10.0)
                merged = {
                    "bbox": (prev["bbox"][0], min(prev["bbox"][1], l["bbox"][1]),
                             max(prev["bbox"][2], l["bbox"][2]),
                             max(prev["bbox"][3], l["bbox"][3])),
                    "spans": list(prev["spans"]) + [{"text": sep, "size": size}] + list(l["spans"]),
                    "dir": prev.get("dir", (1, 0)),
                }
                out[-1] = merged
                continue
        out.append(dict(l))
    return out


def reading_order_lines(lines, tol=2.5):
    """Sort lines top-to-bottom within y-tolerance rows, then left-to-right."""
    if len(lines) < 2:
        return lines
    rows = []
    for l in sorted(lines, key=lambda l: (l["bbox"][1], l["bbox"][0])):
        for row in rows:
            if abs(l["bbox"][1] - row["y"]) <= tol:
                row["items"].append(l)
                break
        else:
            rows.append({"y": l["bbox"][1], "items": [l]})
    rows.sort(key=lambda r: r["y"])
    out = []
    for row in rows:
        out.extend(sorted(row["items"], key=lambda l: l["bbox"][0]))
    return out


class PageGeometry:
    """Share default drawings between read-only detectors for one page.

    Keep the native page as the receiver for MuPDF operations. Never retain
    a document or mutable drawing paths in the cross-request index caches.
    """
    __slots__ = ("_page", "_drawings")

    def __init__(self, page):
        self._page = page
        self._drawings = None

    def __getattr__(self, name):
        return getattr(self._page, name)

    def get_drawings(self, *args, **kwargs):
        if args or kwargs:
            return self._page.get_drawings(*args, **kwargs)
        if self._drawings is None:
            self._drawings = self._page.get_drawings()
        return self._drawings


def _figure_regions(page):
    """Cluster bitmaps and vector drawings into figure/table bounding boxes per page."""
    W, H = page.rect.width, page.rect.height
    rects = []
    try:
        for im in page.get_image_info():
            r = pymupdf.Rect(im["bbox"])
            if r.width >= 18 and r.height >= 18:
                rects.append(r)
    except Exception:
        pass
    try:
        for d in page.get_drawings():
            r = d["rect"]
            # Skip page borders/dividers and tiny ticks or symbols.
            if r.width >= W * 0.85 or r.height >= H * 0.85:
                continue
            if r.width < 6 or r.height < 3:
                continue
            rects.append(pymupdf.Rect(r))
    except Exception:
        pass
    if not rects:
        return []
    # Cluster nearby panels that overlap substantially along the orthogonal axis.
    def _near(a, b):
        x_gap = max(b.x0 - a.x1, a.x0 - b.x1)
        y_gap = max(b.y0 - a.y1, a.y0 - b.y1)
        x_ov = min(a.x1, b.x1) - max(a.x0, b.x0)
        y_ov = min(a.y1, b.y1) - max(a.y0, b.y0)
        min_w = max(min(a.width, b.width), 1.0)
        min_h = max(min(a.height, b.height), 1.0)
        if x_gap <= 30 and y_ov >= min_h * 0.35:
            return True
        if y_gap <= 30 and x_ov >= min_w * 0.35:
            return True
        return x_gap <= 6 and y_gap <= 6

    merged = True
    while merged and len(rects) > 1:
        merged = False
        out = []
        for r in rects:
            for o in out:
                if _near(r, o):
                    o.include_rect(r)
                    merged = True
                    break
            else:
                out.append(pymupdf.Rect(r))
        rects = out
    page_area = W * H
    keep = []
    for r in rects:
        if r.get_area() < page_area * 0.004 or r.width < 40 or r.height < 40:
            continue
        keep.append((round(r.x0, 1), round(r.y0, 1), round(r.x1, 1), round(r.y1, 1)))
    return keep


# Grid dilation steps and caption-union gap; keep conservative to avoid over-expanding boxes.
GRID_DILATE = 1
CAP_UNION_GAP = 20.0


def _figure_regions_grid(page):
    """Detect figure/table regions on a 6pt grid via dilation, returning tight bounds of source primitives."""
    W, H = page.rect.width, page.rect.height
    cell = 6.0
    nx, ny = int(W / cell) + 1, int(H / cell) + 1
    grid = [[0] * nx for _ in range(ny)]
    sources = {}

    def _mark(x0, y0, x1, y1):
        left, right = max(0, int(x0 // cell)), min(nx - 1, int(x1 // cell))
        top, bottom = max(0, int(y0 // cell)), min(ny - 1, int(y1 // cell))
        if left > right or top > bottom:
            return
        sources.setdefault((top, left), []).append((x0, y0, x1, y1))
        for yy in range(top, bottom + 1):
            row = grid[yy]
            for xx in range(left, right + 1):
                row[xx] = 1

    try:
        for im in page.get_image_info():
            r = pymupdf.Rect(im["bbox"])
            if r.width >= 6 and r.height >= 6:
                _mark(r.x0, r.y0, r.x1, r.y1)
    except Exception:
        pass
    try:
        for d in page.get_drawings():
            r = d["rect"]
            if r.width <= 0 or r.height <= 0:
                continue
            # Ignore page rules/borders and narrow vertical margin watermarks.
            if r.width >= W * 0.85 or r.height >= H * 0.85:
                continue
            if r.x1 < 46 or r.x0 > W - 46:
                continue
            _mark(r.x0, r.y0, r.x1, r.y1)
    except Exception:
        pass

    # Dilate grid cells to bridge small gaps between panels and legends.
    for _ in range(GRID_DILATE):
        nxt = [row[:] for row in grid]
        for yy in range(ny):
            row = grid[yy]
            for xx in range(nx):
                if not row[xx]:
                    continue
                for dy in (-1, 0, 1):
                    y2 = yy + dy
                    if 0 <= y2 < ny:
                        o = nxt[y2]
                        for dx in (-1, 0, 1):
                            x2 = xx + dx
                            if 0 <= x2 < nx:
                                o[x2] = 1
        grid = nxt

    seen = [[0] * nx for _ in range(ny)]
    page_area = W * H
    regions = []
    for yy in range(ny):
        for xx in range(nx):
            if not grid[yy][xx] or seen[yy][xx]:
                continue
            stack = [(yy, xx)]
            seen[yy][xx] = 1
            original = []
            n = 0
            while stack:
                cy, cx = stack.pop()
                n += 1
                original.extend(sources.get((cy, cx), []))
                for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    y2, x2 = cy + dy, cx + dx
                    if 0 <= y2 < ny and 0 <= x2 < nx and grid[y2][x2] and not seen[y2][x2]:
                        seen[y2][x2] = 1
                        stack.append((y2, x2))
            if not original:
                continue
            bx0 = max(0, min(r[0] for r in original))
            by0 = max(0, min(r[1] for r in original))
            bx1 = min(W, max(r[2] for r in original))
            by1 = min(H, max(r[3] for r in original))
            if bx1 - bx0 < 30 or by1 - by0 < 30:
                continue
            # Allow smaller sub-panels here; adjacent panels are merged downstream.
            if (bx1 - bx0) * (by1 - by0) < page_area * 0.002:
                continue
            if n < 20:
                continue
            regions.append((round(bx0, 1), round(by0, 1), round(bx1, 1), round(by1, 1)))
    return regions


def _absorb_labels(page, regions, gap=16.0, max_len=24, max_h=22.0):
    """Expand figure regions to absorb adjacent short axis ticks, panel labels, and vertical axis titles."""
    if not regions:
        return regions
    try:
        blocks = page.get_text("blocks")
    except Exception:
        return regions
    small = []
    for b in blocks:
        if len(b) < 5:
            continue
        t = (b[4] or "").strip()
        if not t:
            continue
        bb = (float(b[0]), float(b[1]), float(b[2]), float(b[3]))
        w, h = bb[2] - bb[0], bb[3] - bb[1]
        if w <= 0 or h <= 0:
            continue
        if h <= max_h and len(t) <= max_len:
            small.append(bb)          # Horizontal tick/panel label
        elif w <= 22 and h >= 30 and len(t) <= 80:
            small.append(bb)          # Rotated axis label
    if not small:
        return regions
    out = []
    for r in regions:
        x0, y0, x1, y1 = r
        for _ in range(4):
            grew = False
            for bb in small:
                bx0, by0, bx1, by1 = bb
                if bx1 < x0 - gap or bx0 > x1 + gap or by1 < y0 - gap or by0 > y1 + gap:
                    continue
                y_ov = min(y1, by1) - max(y0, by0)
                x_ov = min(x1, bx1) - max(x0, bx0)
                if y_ov < 0.5 * (by1 - by0) and x_ov < 0.5 * (bx1 - bx0):
                    continue
                nx0, ny0 = min(x0, bx0), min(y0, by0)
                nx1, ny1 = max(x1, bx1), max(y1, by1)
                if (nx0, ny0, nx1, ny1) != (x0, y0, x1, y1):
                    x0, y0, x1, y1 = nx0, ny0, nx1, ny1
                    grew = True
            if not grew:
                break
        out.append((x0, y0, x1, y1))
    return out


def _inside_region(bbox, regions, inset=2.0):
    x0, y0, x1, y1 = bbox
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    for rx0, ry0, rx1, ry1 in regions:
        if rx0 + inset <= cx <= rx1 - inset and ry0 + inset <= cy <= ry1 - inset:
            return True
    return False


def figure_label_boxes(page, regions, caption_box, caption_size):
    """Include small panel headings and legends around the associated graphic."""
    if not regions or not caption_size:
        return []
    area = pymupdf.Rect(regions[0])
    for region in regions[1:]:
        area |= pymupdf.Rect(region)
    labels = []
    for block in page.get_text('dict').get('blocks', []):
        for line in block.get('lines', []):
            spans = line.get('spans', [])
            text = ''.join(s['text'] for s in spans).strip()
            box = pymupdf.Rect(line['bbox'])
            if (not text or len(text) > 180 or not spans
                    or max(s['size'] for s in spans) > caption_size * .95
                    or re.match(r'^(?:Fig(?:ure)?\.?|Table)\s*\d', text, re.I)):
                continue
            if not (area.x0-30 <= box.x0 and box.x1 <= area.x1+30
                    and area.y0-40 <= box.y0 and box.y1 <= area.y1+40):
                continue
            if (box & pymupdf.Rect(caption_box)).get_area() > 0:
                continue
            labels.append([round(v, 1) for v in box])
    for drawing in page.get_drawings():
        box = pymupdf.Rect(drawing['rect'])
        swatch = (box.height <= 2 and 4 <= box.width <= 45) or (box.width <= 2 and 4 <= box.height <= 45)
        if not swatch:
            continue
        if not (area.x0-30 <= box.x0 and box.x1 <= area.x1+30
                and area.y0-40 <= box.y0 and box.y1 <= area.y1+40):
            continue
        stroke = max(.5, (drawing.get('width') or 0)/2)
        box = pymupdf.Rect(box.x0-stroke, box.y0-stroke, box.x1+stroke, box.y1+stroke)
        if (box & pymupdf.Rect(caption_box)).get_area() == 0:
            labels.append([round(v, 1) for v in box])
    return labels


def _union_region(bbox, regions, gap=None):
    """Transitively merge figure regions adjacent to a caption box."""
    if gap is None:
        gap = CAP_UNION_GAP
    x0, y0, x1, y1 = bbox
    changed = True
    while changed:
        changed = False
        for rx0, ry0, rx1, ry1 in regions:
            if ry0 - gap <= y1 and ry1 + gap >= y0 and rx0 - gap <= x1 and rx1 + gap >= x0:
                nx0, ny0 = min(x0, rx0), min(y0, ry0)
                nx1, ny1 = max(x1, rx1), max(y1, ry1)
                if (nx0, ny0, nx1, ny1) != (x0, y0, x1, y1):
                    x0, y0, x1, y1 = nx0, ny0, nx1, ny1
                    changed = True
    return (x0, y0, x1, y1)


def page_blocks(page, regions=None, math_subscripts=None):
    """Extract page text blocks, splitting on vertical gaps and paragraph indentation."""
    d = page.get_text("dict")
    for block in d["blocks"]:
        for line in block.get("lines", []):
            patches = []
            normalize_math_spans(line.get("spans", []), mark_subscripts=False, subscript_patches=patches)
            if math_subscripts is not None:
                math_subscripts.extend((page.number + 1, *patch) for patch in patches)
    H = page.rect.height
    if regions is None:
        regions = _figure_regions(page)
    blocks = []
    for b in d["blocks"]:
        if b.get("type") != 0:
            continue
        lines = b.get("lines") or []
        # Drop rotated margin watermarks.
        lines = [l for l in lines if abs(l.get("dir", (1, 0))[1]) < 1e-3]
        if regions:
            # Drop short figure-interior labels while keeping long prose lines, line numbers, and monospace code.
            def _keep_line(l):
                txt = "".join(sp["text"] for sp in l["spans"]).strip()
                if len(txt) > 16:
                    return True
                if re.fullmatch(r"\d{1,3}", txt):
                    return True
                for sp in l["spans"]:
                    if MONO_FONT.search(sp.get("font") or ""):
                        return True
                return not _inside_region(l["bbox"], regions, inset=0.0)

            lines = [l for l in lines if _keep_line(l)]
        # Sort into reading order before merging same-line fragments to avoid y-jitter inversion.
        lines = reading_order_lines(lines)
        lines = merge_same_line(lines)
        if not lines:
            continue
        _, y0, _, y1 = b["bbox"]
        # Drop running headers/footers in the outer 6% vertical margins.
        if y1 < H * 0.06 or y0 > H * 0.94:
            continue

        gaps = [lines[i]["bbox"][1] - lines[i - 1]["bbox"][3] for i in range(1, len(lines))]
        base = median(gaps) if gaps else 0.0
        cur, out = [], []
        max_x1 = 0.0
        min_x0 = None
        for l in lines:
            if cur:
                gap_break = base > 0 and (l["bbox"][1] - cur[-1]["bbox"][3]) > base * 1.35
                # Detect paragraph breaks signaled by first-line indent following a short previous line.
                indent_break = ((l["bbox"][0] - min_x0) > 8
                                and (max_x1 - cur[-1]["bbox"][2]) > 8)
                if gap_break or indent_break:
                    out.append(cur)
                    cur, max_x1, min_x0 = [], 0.0, None
            cur.append(l)
            max_x1 = max(max_x1, l["bbox"][2])
            min_x0 = l["bbox"][0] if min_x0 is None else min(min_x0, l["bbox"][0])
        if cur:
            out.append(cur)

        for grp in out:
            texts = ["".join(sp["text"] for sp in l["spans"]) for l in grp]
            # Compute monospace character ratio to preserve code listings regardless of font size.
            mono_n = mono_all = 0
            for l in grp:
                for sp in l["spans"]:
                    n = len(sp["text"].strip())
                    if not n:
                        continue
                    mono_all += n
                    if MONO_FONT.search(sp.get("font") or ""):
                        mono_n += n
            mono = round(mono_n / mono_all, 2) if mono_all else 0.0
            # Preserve explicit newlines in code blocks.
            text = clean_text("\n".join(texts) if mono >= CODE_MONO_MIN else join_lines(texts))
            if not text.strip():
                continue
            fs = max((sp["size"] for l in grp for sp in l["spans"]), default=0.0)
            gx0 = min(l["bbox"][0] for l in grp)
            gx1 = max(l["bbox"][2] for l in grp)
            gy0 = grp[0]["bbox"][1]
            gy1 = grp[-1]["bbox"][3]
            # Split blocks wrapping around figures into separate horizontal bands.
            bands = []
            for l in grp:
                bx0, by0, bx1, by1 = l["bbox"]
                if bands and abs(bx0 - bands[-1][0]) <= 24 and abs(bx1 - bands[-1][2]) <= 24:
                    b = bands[-1]
                    bands[-1] = (min(b[0], bx0), min(b[1], by0), max(b[2], bx1), max(b[3], by1))
                else:
                    bands.append((bx0, by0, bx1, by1))
            blocks.append({
                "bbox": (gx0, gy0, gx1, gy1),
                "bands": [tuple(round(v, 1) for v in b) for b in bands],
                "text": text.strip(),
                "nlines": len(grp),
                "h": (gy1 - gy0) / max(len(grp), 1),
                "fs": fs,
                "mono": mono,
                "dropcap": bool(re.fullmatch(r"[A-Za-z]", text.strip())),
            })
    return blocks


def _dominant_width(blocks, content_w):
    """Estimate typical body line width weighted by character count to resist narrow table/figure blocks."""
    cands = []
    for b in blocks:
        w = b["bbox"][2] - b["bbox"][0]
        if w >= content_w * 0.30:
            cands.append((w, max(len(b.get("text") or ""), 1)))
    if not cands:
        return None
    weight = {}
    for w, n in cands:
        k = round(w / 5.0) * 5
        weight[k] = weight.get(k, 0) + n
    best = sorted(weight.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
    near = [w for w, _ in cands if abs(w - best) <= max(best * 0.15, 8)]
    return sum(near) / len(near) if near else float(best)


def _col_xs_of(blocks, page_x0, content_w, n):
    bw = content_w / n
    col_xs = []
    for i in range(n):
        lo, hi = page_x0 + i * bw - 1, page_x0 + (i + 1) * bw
        inside = [b["bbox"][0] for b in blocks if lo <= b["bbox"][0] < hi]
        col_xs.append(min(inside) if inside else page_x0 + i * bw)
    return col_xs


def detect_columns(blocks):
    """Estimate page column count and left edges, excluding monospace code blocks."""
    if not blocks:
        return 1, []
    # Exclude code blocks whose varying indentation creates spurious column edges.
    probe = [b for b in blocks if not _is_code_block(b)]
    if len(probe) < 4:
        probe = blocks
    page_x0 = min(b["bbox"][0] for b in blocks)
    page_x1 = max(b["bbox"][2] for b in blocks)
    content_w = page_x1 - page_x0
    if content_w <= 0:
        return 1, []

    n_le, xs_le = _columns_by_left_edges(probe, page_x0, content_w)
    if n_le >= 2:
        typ = _dominant_width(probe, content_w)
        if typ:
            n = max(1, min(4, int(round(content_w / typ))))
            if n < 2:
                return 1, []
            return n, _col_xs_of(blocks, page_x0, content_w, n)
        return n_le, xs_le

    # Fall back to median width of multi-line blocks when no clear edge clusters exist.
    longs = [b for b in probe if b["nlines"] >= 4]
    if not longs:
        return 1, []
    # Single-column check: if multi-line blocks share one left margin, treat as 1 column.
    lx = sorted(b["bbox"][0] for b in longs)
    starts = 1
    for i in range(1, len(lx)):
        if lx[i] - lx[i - 1] >= content_w * 0.15:
            starts += 1
    if starts < 2:
        return 1, []
    widths = [b["bbox"][2] - b["bbox"][0] for b in longs
              if (b["bbox"][2] - b["bbox"][0]) >= content_w * 0.25]
    if not widths:
        return 1, []
    typ = median(widths)
    if typ <= 0:
        return 1, []
    n = max(1, min(4, int(round(content_w / typ))))
    if n < 2:
        return 1, []
    return n, _col_xs_of(blocks, page_x0, content_w, n)


def _columns_by_left_edges(blocks, page_x0, content_w):
    """Fallback column detector bucketing block left edges into 10pt bins."""
    if content_w <= 0 or len(blocks) < 6:
        return 1, []
    buckets = {}
    for b in blocks:
        key = int((b["bbox"][0] - page_x0) // 10)
        slot = buckets.setdefault(key, [])
        slot.append(b["bbox"][0])
    clusters = sorted(((sum(v) / len(v), len(v)) for k, v in buckets.items() if len(v) >= 3))
    if len(clusters) < 2:
        return 1, []
    # Merge adjacent clusters belonging to indented vs. flush lines in the same column.
    merged = [clusters[0]]
    for x, n in clusters[1:]:
        if x - merged[-1][0] < content_w * 0.2:
            px, pn = merged[-1]
            merged[-1] = ((px * pn + x * n) / (pn + n), pn + n)
        else:
            merged.append((x, n))
    if len(merged) < 2 or len(merged) > 4:
        return 1, []
    return len(merged), [x for x, _ in merged]


def classify(block, col_xs, col_w):
    """Return (col_index, is_full_width) for a block relative to detected columns."""
    if not col_xs:
        return 0, True
    x0, _, x1, _ = block["bbox"]
    if (x1 - x0) > col_w * 1.35:
        return -1, True
    idx = min(range(len(col_xs)), key=lambda i: abs(col_xs[i] - x0))
    return idx, False


def order_blocks(blocks, width, layout_hint=None):
    """Sort blocks in column reading order, treating full-width blocks as horizontal separators."""
    if not blocks:
        return []
    ncols, col_xs = layout_hint or detect_columns(blocks)
    page_x0 = min(b["bbox"][0] for b in blocks)
    page_x1 = max(b["bbox"][2] for b in blocks)
    col_w = (page_x1 - page_x0) / max(ncols, 1)
    blocks = sorted(blocks, key=lambda b: b["bbox"][1])
    ordered, band = [], []
    for b in blocks:
        idx, is_full = classify(b, col_xs, col_w)
        b["col"] = "full" if is_full else idx
        if is_full:
            ordered.extend(sort_band(band))
            band = []
            ordered.append(b)
        else:
            band.append(b)
    ordered.extend(sort_band(band))
    return ordered


def sort_band(band):
    if not band:
        return []
    return sorted(band, key=lambda b: (b["col"], b["bbox"][1]))


def attach_dropcaps(blocks):
    """Merge isolated drop-cap letters onto the following matching-column block."""
    out, pending = [], None
    for b in blocks:
        if b.get("dropcap"):
            pending = b
            continue
        if pending is not None:
            if b["text"][:1].islower() and b.get("col") == pending.get("col"):
                b = dict(b)
                b["text"] = pending["text"] + b["text"]
                pending = None
            else:
                out.append(pending)
                pending = None
        out.append(b)
    if pending is not None:
        out.append(pending)
    return out


def _spaced_caps(t):
    """Detect spaced-capital running headers (e.g. 'T E C H N I C A L  R E P O R T')."""
    words = (t or "").split()
    if len(words) < 4:
        return False
    return "".join(words).isupper() and sum(1 for w in words if len(w) == 1) >= 3


def drop_above_title(blocks):
    """On page 1, locate the main title by font size and drop preceding running-head artifacts."""
    if not blocks:
        return blocks
    sizes = [b["fs"] for b in blocks if b["nlines"] >= 1]
    body_fs = median(sizes) if sizes else 10.0
    # Use a loose size threshold since title-to-body ratios vary across templates.
    cands = [b for b in blocks
             if b["fs"] >= max(body_fs + 1.5, body_fs * 1.15)
             and not b.get("dropcap")
             and not _spaced_caps(b["text"])
             and 8 <= len(b["text"]) <= 220
             and len(b["text"].split()) >= 2]
    if not cands:
        return blocks
    title = max(cands, key=lambda b: (b["fs"], -b["bbox"][1]))
    cut = title["bbox"][1]
    kept = [b for b in blocks if b["bbox"][3] > cut + 1]
    for b in kept:
        if b is title:
            b["title"] = True
    return kept


def move_pre_title_tail(ordered):
    """Move blocks appearing before the title to the end of the page order."""
    for i, b in enumerate(ordered):
        if b.get("title"):
            return ordered[i:] + ordered[:i]
    return ordered


def _overlaps(a, b, tol=1.0):
    """Return True if two bboxes overlap beyond tol."""
    x = min(a[2], b[2]) - max(a[0], b[0])
    y = min(a[3], b[3]) - max(a[1], b[1])
    return x > tol and y > tol


def _same_band(a, b, tol=24.0):
    """Return True if two rects share aligned left/right edges within tol."""
    return abs(a[0] - b[0]) <= tol and abs(a[2] - b[2]) <= tol


def merge_overlapping_rects(rects):
    """Merge overlapping same-band rects on the same page."""
    out = []
    for r in rects:
        cur = dict(r)
        merged = True
        while merged:
            merged = False
            rest = []
            for o in out:
                if (o["page"] == cur["page"] and _overlaps(o["bbox"], cur["bbox"])
                        and _same_band(o["bbox"], cur["bbox"])):
                    a, b = o["bbox"], cur["bbox"]
                    cur["bbox"] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
                    merged = True
                else:
                    rest.append(o)
            out = rest
        out.append(cur)
    return out


def coalesce_rects(rects):
    """Coalesce adjacent single-line rects within the same column into paragraph-level rects."""
    out = []
    for r in rects:
        x0, y0, x1, y1 = r["bbox"]
        h = max(y1 - y0, 1.0)
        tgt = None
        for o in out:
            if o["page"] != r["page"]:
                continue
            ox0, oy0, _ox1, oy1 = o["bbox"]
            oh = max(oy1 - oy0, 1.0)
            # Match left edge only so wrap-around prose segments do not merge across figure cutouts.
            same_col = abs(x0 - ox0) <= 25
            gap = y0 - oy1
            if same_col and gap <= max(2.0, min(h, oh) * 0.9) and gap >= -min(h, oh) * 0.6:
                tgt = o
                break
        if tgt is None:
            out.append({"page": r["page"], "bbox": [x0, y0, x1, y1]})
        else:
            b = tgt["bbox"]
            tgt["bbox"] = [min(b[0], x0), min(b[1], y0), max(b[2], x1), max(b[3], y1)]
    return out


SENT_END = (".", "?", "!", ":", "\u3002", "\uff1f", "\uff01", "\uff1a", "\uff1b", "\u201d", "\u2019")
NOTE_MARK_TAIL = re.compile(r"[\d\u00b9\u00b2\u00b3\u2070-\u2079]{1,3}$")
# Parenthetical acronym continuation at a split line start.
CONT_PAREN = re.compile(r"^\([A-Za-z][A-Za-z0-9 /.\u2013-]{0,12}\)\s+[a-z]")
ENDS_SENTENCE_NOTE_AWARE = True
SHORT_PROSE_JOIN = True


def _ends_sentence(text):
    """Check if text ends a sentence after stripping trailing superscript footnote digits."""
    s = (text or "").rstrip()
    if ENDS_SENTENCE_NOTE_AWARE:
        s = NOTE_MARK_TAIL.sub("", s).rstrip()
    if not s:
        return False
    return s.endswith(SENT_END)


def _continuation_head(text):
    """Detect prose continuation starts (lowercase or parenthetical acronym + lowercase)."""
    t = (text or "").lstrip()
    if not t:
        return False
    if t[:1].isalpha():
        ok = t[:1].islower()
    else:
        ok = bool(CONT_PAREN.match(t))
    return ok and prose_score(t) > 0.55


def _is_code_block(b):
    return (b.get("mono") or 0.0) >= CODE_MONO_MIN


def group_code_blocks(blocks):
    """Group consecutive monospace blocks and adjacent line-number blocks into code listings."""
    def _num_only(b):
        t = (b.get("text") or "").strip()
        return len(t) <= 3 and t.isdigit()

    mono = [b for b in blocks if _is_code_block(b)]
    rest = [b for b in blocks if not _is_code_block(b)]
    if not mono:
        return blocks, []
    # Attach nearby 1-3 digit line-number blocks while ignoring distant margin numbers.
    extra = []
    for b in list(rest):
        if not _num_only(b):
            continue
        for m in mono:
            if (abs(b["bbox"][1] - m["bbox"][1]) < 12
                    and m["bbox"][0] - 60 < b["bbox"][0] < m["bbox"][2] + 60):
                extra.append(b)
                rest.remove(b)
                break
    # Pair each line-number block with the nearest code block to its right.
    prefix = {}
    used_num = set()
    for b in extra:
        best, bestd = None, None
        for m in mono:
            dy = abs(b["bbox"][1] - m["bbox"][1])
            dx = m["bbox"][0] - b["bbox"][2]
            if dy < 6 and dx > -2 and (bestd is None or (dy, dx) < bestd):
                best, bestd = m, (dy, dx)
        if best is not None:
            prefix[id(best)] = (b["text"] or "").strip()
            used_num.add(id(b))
    code = mono + extra
    # Bucket by 40pt column bands before clustering vertically.
    code.sort(key=lambda b: (b["bbox"][0] // 40, b["bbox"][1]))
    runs = []
    for b in code:
        if runs:
            prev = runs[-1][-1]
            lh = max(prev.get("h") or 0.0, b.get("h") or 0.0, 1.0)
            same_col = abs(b["bbox"][0] - prev["bbox"][0]) < 40
            gap = b["bbox"][1] - prev["bbox"][3]
            if same_col and gap < lh * 3.0:
                runs[-1].append(b)
                continue
        runs.append([b])
    out = []
    for run in runs:
        lines = []
        for b in run:
            if id(b) in used_num:
                continue
            t = (b["text"] or "").strip()
            if not t:
                continue
            ln = prefix.get(id(b))
            if ln:
                lines.append(ln + "  " + t)
            else:
                lines.extend(t.split("\n"))
        # Prepend standalone line-number lines missed by bbox pairing.
        merged, i = [], 0
        while i < len(lines):
            if re.fullmatch(r"\d{1,3}", lines[i].strip()) and i + 1 < len(lines):
                merged.append(lines[i].strip() + "  " + lines[i + 1].strip())
                i += 2
            else:
                merged.append(lines[i])
                i += 1
        text = "\n".join(merged)
        if not text.strip():
            continue
        out.append({
            "bbox": (min(b["bbox"][0] for b in run), run[0]["bbox"][1],
                     max(b["bbox"][2] for b in run), run[-1]["bbox"][3]),
            "text": text,
            "nlines": sum(b.get("nlines") or 1 for b in run),
            "h": run[0].get("h") or 0.0,
            "fs": run[0].get("fs") or 0.0,
            "mono": 1.0,
            "dropcap": False,
            "code": True,
        })
    return rest, out


def merge_paragraphs(blocks):
    """Merge vertically adjacent blocks in the same column when the previous block is unfinished."""
    lh = median_line_height(blocks)
    paras = []
    for b in blocks:
        if paras:
            prev = paras[-1]
            gap = b["bbox"][1] - prev["bbox"][3]
            # Join adjacent code blocks with newlines to preserve indentation.
            if prev.get("code") and _is_code_block(b) and prev["col"] == b["col"]:
                lh_c = max(prev.get("h") or 0.0, b.get("h") or 0.0, 1.0)
                if gap < lh_c * 1.9:
                    prev["text"] = prev["text"].rstrip("\n") + "\n" + (b["text"] or "").strip()
                    prev["bbox"] = (prev["bbox"][0], prev["bbox"][1], b["bbox"][2], b["bbox"][3])
                    prev["nlines"] += b["nlines"]
                    prev["rects"].extend(_rects_of(b))
                    continue
            # Use CJK character count threshold for CJK blocks since lines are often single-block.
            is_cjk = cjk_ratio(prev["text"]) >= 0.3
            if is_cjk:
                long_enough = len(CJK_RE.findall(prev["text"])) >= 8
            else:
                long_enough = len(prev["text"]) > 80
                # Allow joining short unfinished English clauses when followed by lowercase/paren prose.
                if SHORT_PROSE_JOIN and not long_enough and len(prev["text"]) >= 25:
                    tail = prev["text"].rstrip()
                    nxt = (b["text"] or "").lstrip()
                    long_enough = (len(tail.split()) >= 4
                                   and (tail[-1].islower() or tail[-1] in ",;-\uff0c\uff1b(")
                                   and (nxt[:1].islower() or nxt[:1] in "([")
                                   and not looks_like_author_roster(tail)
                                   and prose_score(tail) > 0.6)
            unfinished = not _ends_sentence(prev["text"])
            joined = (gap < lh * 0.8 and prev["col"] == b["col"]
                      and long_enough and unfinished
                      # Never merge headings or blocks with differing font sizes (e.g. body vs. footnote).
                      and not _heading_block(prev) and not _heading_block(b)
                      and abs((prev.get("fs") or 0) - (b.get("fs") or 0)) <= 0.5)
            if joined:
                prev["text"] = join_cjk_aware(prev["text"], b["text"])
                prev["bbox"] = (prev["bbox"][0], prev["bbox"][1], b["bbox"][2], b["bbox"][3])
                prev["nlines"] += b["nlines"]
                prev["rects"].extend(_rects_of(b))
                continue
        p = dict(b)
        p["rects"] = _rects_of(b)
        p["code"] = _is_code_block(b)
        paras.append(p)
    return paras


def join_cjk_aware(a, b):
    """Join two text segments without inserting a space between adjacent CJK characters."""
    a_t, b_t = a.rstrip(), b.lstrip()
    if not a_t:
        return b_t
    if not b_t:
        return a_t
    if CJK_RE.match(a_t[-1]) and CJK_RE.match(b_t[:1]):
        return a_t + b_t
    return join_lines([a_t, b_t])


STRUCT_HEADING = ("abstract", "introduction", "related work", "related works",
                  "background", "method", "methods", "methodology", "approach",
                  "experiments", "experimental setup", "results", "limitations",
                  "conclusion", "conclusions", "discussion", "acknowledgment",
                  "acknowledgments", "acknowledgement", "acknowledgements",
                  "appendix", "references")


# Cap section numbers at 2 digits to avoid matching table scores.
HEADING_NUM = re.compile(r"^\s*(\d{1,2}(?:\.\d{1,2}){0,3})\.?\s+(\S.*)$", re.S)
HEAD_FUNCTION_WORDS = {"of", "the", "and", "in", "for", "with", "a", "an", "to", "on",
                       "or", "as", "by", "from", "via", "at", "is", "are", "vs", "vs.",
                       "its", "their", "our", "into", "over", "under", "between"}
CJK_RE = re.compile(r"[㐀-䶿一-鿿豈-﫿]")

MONO_FONT = re.compile(r"(?i)(mono|courier|consol|menlo|inconsolata|sourcecode|"
                       r"source\s*code|code\s*pro|fira\s*code|jetbrains|lucid[ae]?console)")
CODE_MONO_MIN = 0.6

# Reject 2-digit decimal table scores (e.g. 23.75) while allowing real subsections like 5.10.
SCORE_NUM = re.compile(r"^\s*(\d{1,2})\.(\d{2})(?!\.\d)\s")
MATH_DEBRIS = re.compile(r"[ðÞ¼½¾×÷±∑∏∫√≤≥≈�]")


CAPTION_LABEL = re.compile(r"^\s*(?:Figure|Fig\.|FIG\.|Table|TABLE)\s*(?:\d+|[IVX]+)\s*(?:[.:|—–]|-(?=\s))", re.A)

CAPTION_LABEL_LOOSE = re.compile(r"^\s*(?:Figure|Fig\.|FIG\.|Table|TABLE)\s*(?:\d+|[IVX]+)\s+([^\s,.;:){}\[\]]+)", re.A)

# Verbs following a label indicate an in-text reference rather than a caption.
CAPTION_VERB = frozenset((
    "shows", "show", "shown", "illustrates", "illustrate", "depicts", "depict",
    "indicates", "indicate", "demonstrates", "demonstrate", "presents", "present",
    "gives", "give", "compares", "compare", "reveals", "reveal", "reports", "report",
    "summarizes", "summarize", "and", "or", "also", "is", "are", "was", "were",
))


def _is_caption_loose(text, fs, body_fs):
    """Detect punctuation-free captions (e.g. 'Figure 4 Simulated...') distinct from prose references."""
    if len(text) < 30:
        return False
    m = CAPTION_LABEL_LOOSE.match(text)
    if not m:
        return False
    raw = m.group(1)
    # Reject in-text references followed by parentheticals or verbs.
    if raw[:1] in ("(", "[", "“", '"'):
        return False
    if raw.strip(".,:;()[]").lower() in CAPTION_VERB:
        return False
    if fs and body_fs and fs <= body_fs * 0.96:
        return True
    return raw[:1].isupper() or raw[:1].isdigit()


def _looks_like_score_row(t):
    """Return True if a line looks like a table score row rather than a section heading."""
    m = SCORE_NUM.match(t)
    if not m:
        return False
    if int(m.group(1)) >= 20:
        return True
    return bool(re.search(r"[+±%]|\[\d+\]", t))


def cjk_ratio(t):
    """Return fraction of non-whitespace characters that are CJK."""
    s = "".join(t.split())
    if not s:
        return 0.0
    return len(CJK_RE.findall(s)) / len(s)


def _heading_body_ok(tail):
    """Verify heading text after a section number, rejecting prose references, list items, and table rows."""
    tail = tail.strip()
    if not tail or len(tail) > 70:
        return False
    if MATH_DEBRIS.search(tail):
        return False
    if cjk_ratio(tail) >= 0.3:
        # Reject long CJK prose, internal sentence punctuation, or repeated n-grams.
        if len(CJK_RE.findall(tail)) > 30:
            return False
        if tail.endswith(("。", "．", ".", "，", "、", "；", "：", "？", "！")):
            return False
        if any(ch in tail for ch in "。，；"):
            return False
        grams = {tail[i:i + 4] for i in range(len(tail) - 3)}
        if any(len(set(g)) > 1 and CJK_RE.match(g) and tail.count(g) >= 2 for g in grams):
            return False
        return True
    if not tail[:1].isupper():
        return False
    if tail.endswith("."):
        return False
    if "," in tail or ";" in tail:
        return False
    words = [w for w in tail.split() if w]
    sig = [w for w in words if w.lower().strip(".") not in HEAD_FUNCTION_WORDS]
    if not sig:
        return False
    caps = 0
    for w in sig:
        core = w.strip("\"'“”()[]")
        if not core:
            continue
        if core[:1].isupper() or core[:1].isdigit() or not core[:1].isascii():
            caps += 1
    return caps / len(sig) >= 0.7


# Match Chinese journal running headers so they are not misclassified as headings.
RUNNING_HEAD = re.compile(
    r"^\s*\d{1,4}\s*(?:期|卷|年)|^\s*第\s*\d+\s*(?:期|卷)"
    r"|^\s*\d{1,4}[\s\u3000\u00a0]+\S{1,12}等\s*[:：]")


def _looks_like_running_head(t):
    """Return True if text matches a journal running header pattern."""
    t = (t or "").strip()
    if RUNNING_HEAD.search(t):
        return True
    return "等" in t[:12] and ("：" in t or ":" in t)


def heading_level(text):
    """Return heading depth (1-3) from section numbering."""
    m = HEADING_NUM.match(text.strip())
    if m and _heading_body_ok(m.group(2)):
        return min(len(m.group(1).split(".")), 3)
    return 1


def kind_of(text, fs=0.0, body_fs=0.0):
    """Classify paragraph kind ('caption', 'heading', 'short', or 'body')."""
    if CAPTION_LABEL.match(text):
        return "caption"
    if _is_caption_loose(text, fs, body_fs):
        return "caption"
    t = text.strip()
    if len(t) < 40 and t.rstrip(":：").lower() in STRUCT_HEADING:
        return "heading"
    if len(t) <= 12 and cjk_ratio(t) >= 0.8 and t.rstrip("：:") in CJK_STRUCT_HEADING:
        return "heading"
    if len(t) < 80:
        m = HEADING_NUM.match(t)
        if (m and _heading_body_ok(m.group(2)) and not _looks_like_running_head(t)
                and not _looks_like_score_row(t)):
            if not (fs and body_fs) or fs >= body_fs - 0.3:
                return "heading"
        if re.match(r"^[A-Z]\.\s+\S", t) and _heading_body_ok(t[2:]):
            return "heading"
    if len(text) < 40:
        return "short"
    return "body"


CJK_STRUCT_HEADING = ("摘要", "引言", "绪论", "前言", "相关工作", "相关研究", "研究背景",
                      "方法", "本文方法", "实验", "实验结果", "结果", "结果与分析",
                      "讨论", "结论", "总结", "致谢", "参考文献", "附录")


def digit_ratio(t):
    toks = t.split()
    if not toks:
        return 1.0
    return sum(1 for w in toks if re.search(r"\d", w)) / len(toks)


def numeric_ratio(t):
    """Return ratio of non-word tokens (or non-CJK/alpha chars for CJK text)."""
    if cjk_ratio(t) >= 0.15:
        s = "".join(t.split())
        if not s:
            return 1.0
        good = sum(1 for c in s if CJK_RE.match(c) or c.isalpha())
        return 1.0 - good / len(s)
    toks = t.split()
    if not toks:
        return 1.0
    bad = sum(1 for w in toks if not re.search(r"[A-Za-z]{2}", w))
    return bad / len(toks)


def is_table_debris(t):
    """Detect short numeric table fragments."""
    if len(t) > 250:
        return False
    if cjk_ratio(t) >= 0.15:
        # CJK lines without sentence punctuation are treated as table debris.
        return not re.search(r"[。，．；,;]", t)
    toks = t.split()
    if not toks:
        return False
    nums = sum(1 for w in toks if re.search(r"\d", w))
    alpha = sum(1 for w in toks if len(re.findall(r"[A-Za-z]{2,}", w)) >= 1)
    if nums < 2 or alpha > 8:
        return False
    return nums / len(toks) >= 0.35 or (nums >= 3 and len(t) < 150)


def keep(text, kind):
    """Filter out math debris, page numbers, and low-prose fragments."""
    if kind in ("caption", "title"):
        return True
    # Bypass table-debris check for validated headings and use CJK char counts for CJK text.
    if kind != "heading" and is_table_debris(text):
        return False
    if cjk_ratio(text) >= 0.15:
        n_cjk = len(CJK_RE.findall(text))
        if kind == "heading":
            return n_cjk >= 2 or len(text) >= 6
        return n_cjk >= 20
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z'-]+", text)]
    if kind == "heading":
        # Allow single-word numbered headings like '3.2 Attention'.
        return len(words) >= 1 and len(text) >= 6
    if len(text) < 700 and numeric_ratio(text) > 0.42:
        return False
    return len(words) >= 6


# Table-of-contents lines: '<num> <title> <page> [<subsec>]'
TOC_ENTRY = re.compile(r"^\s*(\d{1,2}(?:\.\d{1,2})?)\.?\s+(.+?)\s+(\d{1,3})\s+(\d{1,2}\.\d{1,2})\s*$", re.S)
TOC_ENTRY2 = re.compile(r"^\s*(\d{1,2}(?:\.\d{1,2})?)\.?\s+(.+?)\s+(\d{1,3})\s*$", re.S)


def toc_entry_text(t):
    """Extract '<num> <title>' from a TOC entry line, or None."""
    t = (t or "").strip()
    m = TOC_ENTRY.match(t)
    if m:
        return (m.group(1) + " " + m.group(2)).strip()
    m = TOC_ENTRY2.match(t)
    if m and len(m.group(2)) >= 3:
        return (m.group(1) + " " + m.group(2)).strip()
    return None


def drop_toc_headings(paras):
    """Drop TOC headings that duplicate an actual heading in the body."""
    def norm(s):
        return re.sub(r"\s+", " ", s or "").strip()

    heads = {norm(p["text"]) for p in paras if p["kind"] == "heading"}
    drop = set()
    for p in paras:
        if p["kind"] != "heading":
            continue
        base = toc_entry_text(p["text"])
        if base and norm(base) in heads:
            drop.add(id(p))
    if not drop:
        return paras
    return [p for p in paras if id(p) not in drop]


def _heading_block(b):
    """Check if a block looks like a numbered section heading."""
    t = (b.get("text") or "").strip()
    if not t or len(t) > 60:
        return False
    m = HEADING_NUM.match(t)
    return bool(m and _heading_body_ok(m.group(2)))


AFFIL = re.compile(
    r"(universit|institute|research|department|dept\.|college|laborator|school of"
    r"|google|microsoft|facebook|meta ai|openai|deepmind|tencent|alibaba|baidu|huawei"
    r"|amazon|nvidia|apple|inc\.|ltd\.)", re.I)


def looks_like_author_line(t):
    """Detect title-case author/affiliation lines on page 1."""
    toks = t.split()
    if not 4 <= len(toks) <= 24:
        return False
    caps = sum(1 for w in toks if w[:1].isupper() or w[:1] in "*†‡§")
    if caps / len(toks) < 0.75:
        return False
    if t.rstrip().endswith((".", ";")):
        return False
    return bool(AFFIL.search(t))


AUTHOR_LINE = re.compile(r"^[A-Z][\w.'-]+\s+(?:[A-Z]\.\s*)?[A-Z][\w.'-]+\s+[*†\d]")

# Multi-author roster lines without affiliation keywords.
AUTHOR_ROSTER = re.compile(
    r"^(?:[A-Z][A-Za-z'\u00c0-\u024f\-]+(?:\s+[A-Z]\.)?\s+"
    r"[A-Z][A-Za-z'\u00c0-\u024f\-]+[*\u2020\u2021\u00a7\u2217\d,]*\s*){2,}$")


def looks_like_author_roster(t):
    """Detect author-only roster lines on page 1."""
    s = (t or "").strip()
    if not 12 <= len(s) <= 220:
        return False
    if "." in s or "," in s.rstrip(","):
        return False
    toks = s.split()
    if len(toks) < 4:
        return False
    caps = sum(1 for w in toks if w[:1].isupper())
    if caps / len(toks) < 0.85:
        return False
    return bool(AUTHOR_ROSTER.match(s))


NOTICE = re.compile(
    r"(attribution|copyright|all rights reserved|permission to reproduce|hereby grants"
    r"|equal contribution|listing order is random|conference on neural information"
    r"|proceedings of|published as|under review|preprint)", re.I)


FOOTNOTE_MARK = re.compile(r"^[*†‡∗§]")
FOOTNOTE_START = re.compile(r"^Equal contribution|^\d?https?://")


FRONT_MATTER_START = re.compile(r"^\*?Present address|^Science,|^[A-Z][a-z]+,? and ")


def is_front_matter(t):
    """Return True for page-1 author, affiliation, or copyright front-matter blocks."""
    t = t.strip()
    if not t or len(t) > 320:
        return False
    # Preserve numbered headings before checking digit_ratio.
    if kind_of(t) == "heading":
        return False
    if "@" in t:
        return True
    if FOOTNOTE_MARK.match(t) or FRONT_MATTER_START.match(t):
        return True
    if len(t) < 160 and digit_ratio(t) >= 0.25:
        return True
    if AFFIL.search(t) and (re.match(r"^[*\u2020\u2021\u00a7]?\d", t)
                           or FOOTNOTE_START.match(t)
                           or numeric_ratio(t) >= 0.1
                           or len(t) < 120):
        return True
    return False


def drop_metadata(paras):
    """Remove page-1 author, affiliation, and notice metadata paragraphs."""
    out = []
    for p in paras:
        if p["page"] == 1:
            t = p["text"].strip()
            if "@" in t:
                continue
            if len(t) < 300 and NOTICE.search(t):
                continue
            if len(t) < 160 and p["kind"] == "body" and (
                    AUTHOR_LINE.match(t) or looks_like_author_line(t)):
                continue
            if p["kind"] == "body" and looks_like_author_roster(t):
                continue
            if len(t) < 260 and AFFIL.search(t) and (
                    re.match(r"^[*\u2020\u2021\u00a7]?\d", t)
                    or FOOTNOTE_START.match(t)
                    or "E-mail" in t or "@" in t
                    or numeric_ratio(t) >= 0.1):
                continue
            if (len(t) < 160 and p["kind"] == "body" and digit_ratio(t) >= 0.25
                    and kind_of(t) != "heading"):
                continue
            if p["kind"] == "body" and FOOTNOTE_MARK.match(t):
                continue
            if (p["kind"] == "body" and len(t) < 400
                    and FOOTNOTE_START.match(t)):
                continue
        out.append(p)
    return out


REFS_HEAD = re.compile(
    r"^\s*(?:\d+\.?\s*)?(references|bibliography|references and notes"
    r"|literature cited|works cited)\b", re.I)


def is_refs_heading(text):
    t = text.strip()
    return bool(REFS_HEAD.match(t[:60]))


# Reference-section state machine: explicit References headings stay active until an appendix;
# late-document small-font citation hints can be exited if body prose resumes.
REFS_BY_FONT_HINT = True
REFS_HINT_AFTER = 0.55


def refs_should_exit(text, fs, body_fs):
    """Return True when body-sized prose resumes after a font-hinted reference block."""
    t = (text or "").strip()
    if len(t) < 200:
        return False
    if body_fs and fs and fs < body_fs - 0.3:
        return False
    if REF_ENTRY.match(t) or REF_AUTHOR_LIST.match(t):
        return False
    if cjk_ratio(t) >= 0.15:
        return True
    if prose_score(t) < 0.75:
        return False
    # Require low parenthetical-year density to avoid exiting inside bibliography entries.
    years = len(re.findall(r"\((?:19|20)\d{2}[a-z]?\)", t))
    return years <= max(1, len(t) // 400)


REF_AUTHOR_LIST = re.compile(
    r"^\s*[A-Z][A-Za-z'\u00c0-\u024f\-]+,\s*(?:[A-Z]\.\s*){1,3}"
    r"(?:(?:,|and|&)\s*(?:[a-z]+\s+)?[A-Z][A-Za-z'\u00c0-\u024f\-]+,\s*(?:[A-Z]\.\s*){1,3})*")


STOP_END = (".", "?", "!", ":", "”", "’", "—", "。", "？", "！")


def rejoin_fragments(paras):
    """Rejoin lowercase-initial body fragments onto the preceding unfinished body paragraph across captions."""
    out = []
    for p in paras:
        t = p["text"].strip()
        merged = False
        if p["kind"] == "body" and t[:1].islower() and len(t) < 1200:
            cross = True
        else:
            cross = False
        if cross:
            for j in range(len(out) - 1, max(len(out) - 4, -1), -1):
                q = out[j]
                if q["kind"] == "caption":
                    continue
                if (q["kind"] == "body"
                        and not is_table_debris(q["text"])
                        and not q["text"].rstrip().endswith(STOP_END)):
                    q["text"] = q["text"].rstrip() + " " + t
                    q["page_end"] = max(q.get("page_end") or q["page"], p["page"])
                    q["rects"] = q.get("rects", []) + p.get("rects", [])
                    merged = True
                break
        if not merged:
            out.append(p)
    return out


# Conservative thresholds for rejoining body paragraphs split across captions or page breaks.
JOIN_MIN_HEAD_CHARS = 60
JOIN_MAX_SKIP_CAPTIONS = 2
TRAILING_FUNCTION_WORDS = {
    "a", "an", "the", "of", "in", "on", "at", "to", "for", "with", "by", "from",
    "into", "over", "under", "between", "among", "through", "during", "about",
    "and", "or", "but", "nor", "as", "than", "that", "which", "who", "whom", "whose",
    "is", "are", "was", "were", "be", "been", "being", "has", "have", "had",
    "can", "could", "may", "might", "will", "would", "shall", "should", "must",
    "we", "it", "its", "their", "our", "this", "these", "those", "such", "both",
    "each", "every", "all", "any", "some", "no", "not", "more", "most", "less",
    "same", "other", "another", "where", "when", "while", "if", "whether", "because",
    "using", "based", "e.g.", "i.e.", "via", "per", "up", "out", "also",
}


def _unfinished_tail(text):
    """Return True if text appears to be an incomplete sentence tail."""
    s = (text or "").rstrip()
    if len(s) < JOIN_MIN_HEAD_CHARS:
        return False
    if ENDS_SENTENCE_NOTE_AWARE:
        s = NOTE_MARK_TAIL.sub("", s).rstrip()
    if s.endswith(STOP_END):
        return False
    if s.endswith((")", "]", "%", "。", "”")):
        return False
    return True


def _special_continuation(prev_text, text):
    """Handle parenthetical citation continuations and split radical expressions."""
    # Period after citation list closes the previous sentence rather than starting a list item.
    citation = re.match(r"^\(\d+(?:\s*[,;–-]\s*\d+)*\)\.\s+[A-Z]", text.lstrip())
    if citation:
        return True
    # Strip zero-width spaces around split radical glyphs.
    compact_tail = re.sub(r"[\s\u200b\u200c\u200d_]+", "", prev_text)
    compact_head = re.sub(r"[\s\u200b\u200c\u200d_]+", "", text)
    return (compact_tail.endswith("√")
            and bool(re.match(r"^[A-Za-z][A-Za-z0-9/⁄∕]*[/.]", compact_head)))


def _continues_previous(prev_text, text):
    """Return True if text continues the preceding unfinished body paragraph."""
    s = (prev_text or "").rstrip()
    t = (text or "").lstrip()
    if not t:
        return False
    if _special_continuation(s, t):
        return True
    if t[:1].isalpha() and t[:1].islower():
        return True
    if s.endswith((",", ";", "-", "\u2013", "\u2014", "\uff0c", "\uff1b")):
        return True
    last = s.split()[-1] if s.split() else ""
    if last.strip("\u201c\u201d\"'()[]").lower() in TRAILING_FUNCTION_WORDS:
        return True
    # CJK prose lacks case cues, so treat non-terminated CJK tails as continuations.
    if cjk_ratio(s) >= 0.3 and cjk_ratio(t) >= 0.3:
        return True
    return False


def rejoin_unfinished(paras):
    """Join unfinished body paragraphs across intervening captions, preserving rects."""
    out = []
    for p in paras:
        if p["kind"] == "body" and out and not is_table_debris(p["text"]):
            skipped = []
            target = None
            for j in range(len(out) - 1, -1, -1):
                q = out[j]
                if q["kind"] == "caption" and len(skipped) < JOIN_MAX_SKIP_CAPTIONS:
                    skipped.append(j)
                    continue
                if (q["kind"] == "body"
                        and not is_table_debris(q["text"])
                        and _unfinished_tail(q["text"])
                        and _continues_previous(q["text"], p["text"])):
                    target = q
                break
            if target is not None:
                target["text"] = join_cjk_aware(target["text"], p["text"])
                target["page_end"] = max(target.get("page_end") or target["page"], p["page"])
                target["rects"] = (target.get("rects") or []) + (p.get("rects") or [])
                continue
        out.append(p)
    return out


LAST_PAGE_SIZES = {}
LAST_PAGE_COLS = {}

# LAST_EMPTY_REASON values: 'empty_pdf', 'no_text_layer', 'all_filtered', or None. Access under PARSE_LOCK.
PARSE_LOCK = threading.RLock()
LAST_EMPTY_REASON = None

# Bump PARSE_VERSION or GEOMETRY_VERSION when segmentation/geometry outputs change.
PARSE_VERSION = 15
GEOMETRY_VERSION = 4


def nonreading_regions(page):
    """Identify author rosters and native contents rows without renumbering paragraphs."""
    blocks = page.get_text('blocks')
    text = '\n'.join(b[4] for b in blocks)
    contents = (len(re.findall(r'(?:\.\s*){4,}', text)) >= 3
                and len(re.findall(r'\b\d{1,3}\s*(?=\n|$)', text)) >= 3)
    regions = []
    for block in blocks:
        value = block[4].strip()
        authors = (page.number == 0 and value.count(',') >= 2
                   and len(re.findall(r"\b[A-Z][A-Za-z'-]+(?:\s+[A-Z][A-Za-z'-]+){1,3}\d", value)) >= 3)
        entry = contents and (value.lower() in ('contents', 'table of contents', '目录')
                              or bool(re.search(r'\b\d{1,3}$', value)))
        if authors or entry:
            regions.append(pymupdf.Rect(block[:4]))
    return regions


def _rects_of(b):
    """Convert block bands into page-tagged rect dicts."""
    bands = b.get("bands") or [b["bbox"]]
    return [{"page": b["page"], "bbox": [round(v, 1) for v in band]} for band in bands]


def table_caption_rects(page, text, *, min_numbers=6, other_captions=()):
    """Locate table caption and body rects from horizontal rules and numeric/header evidence."""
    if not re.match(r"^Table\s+(?:[A-Z]\.\s*)?(?:\d+(?:\.\d+)?|[IVX]+)\b", text, re.I):
        return None
    norm = lambda s: re.sub(r"\s+", "", s).lower()
    head = norm(text)[:60]
    blocks = page.get_text("blocks")
    captions = [b for b in blocks if head in norm(b[4])]
    if len(captions) != 1:
        return None
    cap = pymupdf.Rect(captions[0][:4])
    rules = []
    for drawing in page.get_drawings():
        # Inspect individual rule segments rather than aggregate drawing path bounds.
        for item in drawing.get("items", []):
            if item[0] == "re" and item[1].height <= 2.5:
                r = item[1]
                a, b = pymupdf.Point(r.x0,r.y0),pymupdf.Point(r.x1,r.y0)
            elif item[0] == "l":
                a, b = item[1:3]
            else:
                continue
            if abs(a.y-b.y) > 1.5 or abs(a.x-b.x) < 60:
                continue
            x0, x1 = sorted((a.x,b.x))
            width = x1-x0
            left_aligned = abs(x0-cap.x0) <= 12
            centered = abs((x0+x1-cap.x0-cap.x1)/2) <= 12
            if (not (left_aligned or centered) or width < .45*cap.width
                    or width > page.rect.width*.9):
                continue
            rules.append((x0,(a.y+b.y)/2,x1))
    choices = []
    for top in rules:
        for bottom in rules:
            if bottom[1]-top[1] < 30 or abs(top[0]-bottom[0]) > 4 or abs(top[2]-bottom[2]) > 4:
                continue
            below = cap.y1 <= top[1] <= cap.y1+85
            above = cap.y0-70 <= bottom[1] <= cap.y0
            if not (below or above):
                continue
            x0, x1 = min(top[0],bottom[0]), max(top[2],bottom[2])
            if any(re.match(r'^\s*(?:Table|Fig(?:ure)?\.?)\s*\d+\b', b[4], re.I)
                   and head not in norm(b[4]) and top[1] <= b[1] < bottom[1]
                   and min(x1, b[2]) - max(x0, b[0]) > 10 for b in blocks):
                continue
            lo, hi = (cap.y1,bottom[1]+2) if below else (top[1]-30,cap.y0)
            rows = [b for b in blocks if b[0] >= x0-3 and b[2] <= x1+3
                    and b[1] >= lo-1 and b[3] <= hi+1]
            content = "\n".join(b[4] for b in rows)
            header_rules = [r for r in rules if top[1]+3 < r[1] < min(top[1]+30, bottom[1])]
            header_columns = set()
            if header_rules:
                header_end = min(r[1] for r in header_rules)
                for block in page.get_text('dict', clip=pymupdf.Rect(x0, top[1], x1, header_end)).get('blocks', []):
                    for line in block.get('lines', []):
                        for span in line.get('spans', []):
                            if span['flags'] & 16 and len(span['text'].strip()) > 2:
                                header_columns.add(round(span['bbox'][0]/20))
            text_table = len(header_columns) >= 2
            if not text_table and len(re.findall(r"\b\d+(?:\.\d+)?\b",content)) < min_numbers:
                continue
            # Avoid spanning across long prose paragraphs to distant rules.
            if not text_table and any(len(b[4]) > 500 and len(re.findall(r"\b\d",b[4])) < 4 for b in rows):
                continue
            y0 = min([top[1]]+[b[1] for b in rows])
            y1 = max([bottom[1]]+[b[3] for b in rows])
            if y1-y0 > page.rect.height*.5:
                continue
            gap = top[1]-cap.y1 if below else cap.y0-bottom[1]
            body = pymupdf.Rect(x0,y0,x1,y1)
            body_gap = max(body.y0-cap.y1,cap.y0-body.y1,0)
            if any(min(body.x1,other.x1)-max(body.x0,other.x0) >= .7*min(body.width,other.width)
                   and max(body.y0-other.y1,other.y0-body.y1,0)+2 < body_gap
                   for other in other_captions):
                continue
            choices.append((gap,-(y1-y0),[round(x0,1),round(y0-1,1),round(x1,1),round(y1+1,1)]))
    if not choices:
        return None
    choices.sort()
    return [list(map(lambda v: round(v,1),cap)),choices[0][2]]


def refresh_caption_geometry(path, parsed):
    """Update caption rects and non-selectable flags in place when GEOMETRY_VERSION advances."""
    if parsed.get("geometry_version",0) >= GEOMETRY_VERSION:
        return False
    norm = lambda text: re.sub(r'\s+', '',text)
    # Updating an old library record must leave the previous parse state intact.
    global HYPHEN_VOCAB, LAST_EMPTY_REASON
    with PARSE_LOCK:
        sizes, cols = dict(LAST_PAGE_SIZES), dict(LAST_PAGE_COLS)
        vocab, reason = HYPHEN_VOCAB, LAST_EMPTY_REASON
        try:
            fresh = parse_pdf(path) if parsed.get("paras") else []
        finally:
            LAST_PAGE_SIZES.clear()
            LAST_PAGE_SIZES.update(sizes)
            LAST_PAGE_COLS.clear()
            LAST_PAGE_COLS.update(cols)
            HYPHEN_VOCAB, LAST_EMPTY_REASON = vocab, reason
    for p in parsed.get("paras", []):
        matches = [q for q in fresh if q["page"] == p["page"] and norm(q["text"]) == norm(p["text"])]
        if len(matches) != 1:
            continue
        if matches[0].get("selectable") is False:
            p["selectable"] = False
        else:
            p.pop("selectable", None)
        if p["kind"] != "caption":
            continue
        p["rects"] = matches[0]["rects"]
        if matches[0].get("figure_rects"):
            p["figure_rects"] = matches[0]["figure_rects"]
        else:
            p.pop("figure_rects",None)
    parsed["geometry_version"] = GEOMETRY_VERSION
    return True

TABLE_CAP = re.compile(r"^\s*(?:Table|TABLE)\s*(?:\d+|[IVX]+)\s*[:.]", re.A)


def page_tables(blocks, page):
    """Run PyMuPDF table detection only on pages containing a table caption."""
    if not any(TABLE_CAP.match(b["text"]) for b in blocks):
        return []
    try:
        found = page.find_tables()
    except Exception:
        return []
    return [tuple(t.bbox) for t in getattr(found, "tables", [])]


def drop_table_blocks(blocks, tables):
    """Drop short blocks enclosed within detected table bounds while preserving captions."""
    if not tables:
        return blocks
    out = []
    for b in blocks:
        x0, y0, x1, y1 = b["bbox"]
        area = max(1.0, (x1 - x0) * (y1 - y0))
        cover = 0.0
        for tx0, ty0, tx1, ty1 in tables:
            ix = max(0.0, min(x1, tx1) - max(x0, tx0))
            iy = max(0.0, min(y1, ty1) - max(y0, ty0))
            cover = max(cover, ix * iy / area)
        if cover > 0.8 and len(b["text"]) < 240 and not TABLE_CAP.match(b["text"]):
            continue
        out.append(b)
    if not out:
        return blocks
    return out


HEAD_NUM = re.compile(r"^\d{1,2}(?:\.\d{1,2})?\s+[A-Z]")


def looks_like_heading_num(t):
    if re.match(r"^\d{2,}\.\d", t):
        return False
    return bool(HEAD_NUM.match(t))


def drop_table_rows(blocks):
    """Drop short non-heading blocks trapped between a table caption and the next long prose paragraph."""
    caps = [b for b in blocks if TABLE_CAP.match(b["text"])]
    if not caps:
        return blocks
    out = []
    for b in blocks:
        if TABLE_CAP.match(b["text"]):
            out.append(b)
            continue
        y0, y1 = b["bbox"][1], b["bbox"][3]
        in_band = False
        for c in caps:
            cy1 = c["bbox"][3]
            if y0 < cy1 - 2:
                continue
            below = [q["bbox"][1] for q in blocks
                     if q["bbox"][1] > cy1 + 2 and q is not b and len(q["text"]) >= 200]
            limit = min(below, default=10 ** 9)
            if y1 <= limit:
                in_band = True
                break
        if in_band and len(b["text"]) < 120 and not looks_like_heading_num(b["text"]):
            # Preserve valid section headings inside table bands.
            if kind_of(b["text"]) == "heading":
                out.append(b)
                continue
            continue
        out.append(b)
    if not out:
        return blocks
    return out


APPENDIX_HEAD = re.compile(
    r"^\s*(?:Appendix|Appendices|Supplementary|Supporting Information|"
    r"Additional (?:Results|Experiments|Details|Analysis)|Detailed (?:Results|Experiments|Setup))",
    re.I)


BOILERPLATE = re.compile(
    r"(?:^|\b)(?:downloaded from|view the article online|use of this article is subject to"
    r"|terms of service|all rights reserved|published by the american association"
    r"|american association for the advancement of science|reprints? and permissions"
    r"|this article is subject to|copyright\s*©)",
    re.I)

REF_ENTRY = re.compile(r"^\s*(?:\d+\.|[A-Z][a-z]+,\s+[A-Z]\.)\s*.{0,200}?\((?:19|20)\d{2}\)")


def is_boilerplate(text):
    return bool(BOILERPLATE.search((text or "")[:300]))


def is_appendix_start(text, fs, body_fs):
    """Return True for appendix headings or large-font short section titles after references."""
    t = (text or "").strip()
    if APPENDIX_HEAD.match(t[:80]):
        return True
    if fs and body_fs and fs >= max(12.5, body_fs * 1.15) and 2 <= len(t) <= 100:
        return True
    return False


def detect_body_fs(doc):
    """Find dominant body font size weighted by character count across the document."""
    weight = {}
    for page in doc:
        for b in page.get_text("dict").get("blocks", []):
            if b.get("type") != 0:
                continue
            for l in b.get("lines", []):
                for s in l.get("spans", []):
                    n = len((s.get("text") or "").strip())
                    if n < 2:
                        continue
                    sz = round((s.get("size") or 0) * 2) / 2
                    if sz < 5 or sz > 40:
                        continue
                    weight[sz] = weight.get(sz, 0) + n
    if not weight:
        return 0.0
    return max(weight.items(), key=lambda kv: kv[1])[0]


def parse_pdf(path, only_page=None):
    with PARSE_LOCK, pymupdf.open(path) as doc:
        return _parse_pdf(doc, only_page)


def _ocr_continuation(recent, box, text, kind="body"):
    for previous, para in reversed(recent):
        if min(previous.x1, box.x1) <= max(previous.x0, box.x0):
            continue
        if para["kind"] != kind:
            break
        if kind == "footnote":
            if (not re.match(r"^[①-⑳*†‡※○⊙⓪]", text)
                    and 0 < box.y0 - previous.y0 < 1.55 * previous.height
                    and -previous.height <= box.x0 - previous.x0 <= 2.5 * previous.height
                    and not para["text"].endswith(("。", "！", "？", "!", "?"))):
                return para
            break
        # Raised references can enlarge one OCR line or make its box overlap the next.
        prose = ocr_layout.prose(para["text"]) and ocr_layout.CJK.search(text)
        height = min(box.height, previous.height) if prose else box.height
        if (-(.75 if prose else .3)*height < box.y0 - previous.y1 < .85*height
                and box.y0 - previous.y0 > .42*height
                and -3*height < box.x0 - previous.x0 < height
                and ((.5 < previous.height / box.height < 2) if prose else
                     (.65 < previous.height / box.height < 1.5))
                and previous.width > 7*height and len(para["text"]) < 850):
            return para
        break
    return None


def _ocr_book(doc, only_page):
    """Build selectable text from OCR lines and use layout evidence to keep reading blocks separate."""
    result = []
    cache = ocr_layout.layout_cache(doc)
    for number, page in enumerate(doc, 1):
        if only_page and number != only_page:
            continue
        LAST_PAGE_SIZES[number] = [round(page.rect.width, 1), round(page.rect.height, 1)]
        LAST_PAGE_COLS[number] = 1
        lines = ocr_layout.clean_lines(ocr_layout.split_columns(page, ocr_layout.page_lines(page)))
        predictions = ocr_layout.model_boxes(cache, number)
        recent = []
        for text, box in lines:
            rect = {"page": number, "bbox": list(box)}
            kind = ocr_layout.line_kind(text, box, predictions, page)
            para = _ocr_continuation(recent, box, text, kind) if kind in {"body", "footnote"} else None
            if para is not None:
                para["text"] = join_cjk_aware(para["text"], text)
                para["rects"].append(rect)
            else:
                para = {"page": number, "kind": kind, "col": "full",
                        "text": text, "rects": [rect], "ocr_book": True}
                if kind == "label":
                    para["selectable"] = False
                result.append(para)
            para["chars"] = len(para["text"])
            if kind != "label":
                recent = recent[-11:] + [(box, para)]
    return result



def _parse_pdf(doc, only_page, *, scan=None):
    math_subscripts = []
    global HYPHEN_VOCAB, LAST_EMPTY_REASON
    LAST_EMPTY_REASON = None
    LAST_PAGE_SIZES.clear()
    LAST_PAGE_COLS.clear()
    if scan is None:
        scan = ocr_layout.is_scan(doc)
    if scan:
        HYPHEN_VOCAB = set()
        return _ocr_book(doc, only_page)
    HYPHEN_VOCAB = build_hyphen_vocab(doc)
    result = []
    nonreading = {}
    in_refs = False
    refs_by_hint = False
    seen_refs_heading = False
    body_fs = detect_body_fs(doc)
    npages = doc.page_count
    raw_chars = 0
    for pno, page in enumerate(doc, start=1):
        if only_page and pno != only_page:
            continue
        page = PageGeometry(page)
        raw_chars += len(page.get_text("text"))
        nonreading[pno] = nonreading_regions(page)
        regions = _figure_regions(page)
        grid_regions = _absorb_labels(page, _figure_regions_grid(page))
        blocks = page_blocks(page, regions, math_subscripts)
        tables = page_tables(blocks, page)
        if tables:
            blocks = drop_table_blocks(blocks, tables)
        blocks = drop_table_rows(blocks)
        _rest, _code = group_code_blocks(blocks)
        blocks = _rest
        LAST_PAGE_SIZES[pno] = [round(page.rect.width, 1), round(page.rect.height, 1)]
        if pno == 1:
            hint = detect_columns(blocks)
            blocks = [b for b in drop_above_title(blocks) if not is_front_matter(b["text"])]
            blocks = blocks + _code
            LAST_PAGE_COLS[pno] = hint[0]
            ordered = move_pre_title_tail(
                attach_dropcaps(order_blocks(blocks, page.rect.width, hint)))
        else:
            LAST_PAGE_COLS[pno] = detect_columns(blocks)[0]
            blocks = blocks + _code
            ordered = attach_dropcaps(order_blocks(blocks, page.rect.width))
        for b in ordered:
            b["page"] = pno
        where = (pno - 1) / max(npages - 1, 1)
        for para in merge_paragraphs(ordered):
            pfs = para.get("fs") or 0.0
            k = "title" if para.get("title") else kind_of(para["text"], pfs, body_fs)
            if para.get("code"):
                k = "code"
            t = para["text"]
            if is_boilerplate(t):
                continue
            if is_refs_heading(t):
                in_refs = True
                refs_by_hint = False
                seen_refs_heading = True
                continue
            if in_refs:
                if is_appendix_start(t, pfs, body_fs):
                    in_refs = False
                elif refs_by_hint and refs_should_exit(t, pfs, body_fs):
                    in_refs = False
                    refs_by_hint = False
                else:
                    continue
            # Guard against 0.9*fs float rounding error dropping 9pt captions.
            if k == "code":
                pass
            elif k == "caption":
                pass
            elif body_fs and pfs and pfs < body_fs * 0.9 - 0.05:
                # Delay font-size reference heuristic until REFS_HINT_AFTER to avoid front-page footnotes.
                if REFS_BY_FONT_HINT and (seen_refs_heading or where >= REFS_HINT_AFTER):
                    if REF_ENTRY.match(t) or re.search(r"\((?:19|20)\d{2}\)", t[:200]):
                        in_refs = True
                        refs_by_hint = not seen_refs_heading
                continue
            if k != "code" and not keep(t, k):
                continue
            if k == "body" and not body_fs:
                body_fs = para.get("fs") or 0.0
            rects = para["rects"]
            table_rects = table_caption_rects(page,t) if k == "caption" else None
            if table_rects:
                rects = [{"page":pno,"bbox":b} for b in table_rects]
            elif k == "caption" and regions:
                # Pair caption rects with cut-out adjacent figure regions without merging into one oversized bbox.
                bands = [[round(v, 1) for v in tuple(r["bbox"])] for r in rects]
                cb = list(bands[0])
                for b in bands[1:]:
                    cb = [min(cb[0], b[0]), min(cb[1], b[1]),
                          max(cb[2], b[2]), max(cb[3], b[3])]
                # Exclude regions overlapping other captions or separated by prose.
                norm = lambda text: re.sub(r'\s+', '',text).lower()
                other_captions = [pymupdf.Rect(b[:4]) for b in page.get_text("blocks")
                                  if re.match(r'^\s*(?:Fig(?:ure)?\.?|Table)\s*\d+\b',b[4],re.I)
                                  and norm(t)[:50] not in norm(b[4])]
                pool = []
                for rr in regions + grid_regions:
                    region = pymupdf.Rect(rr)
                    if any((region & other).get_area() > other.get_area()*.1 for other in other_captions):
                        continue
                    if region.y1 < cb[1] and any(b[1] >= region.y1 and b[3] <= cb[1]
                            and len(b[4]) > 180 and prose_score(b[4]) > .8 for b in page.get_text('blocks')):
                        continue
                    pool.append([round(v,1) for v in rr])

                def _cut(g, hole):
                    """Subtract hole rect from g, discarding tiny fragments."""
                    gx0, gy0, gx1, gy1 = g
                    hx0, hy0, hx1, hy1 = hole
                    if gx1 <= hx0 or gx0 >= hx1 or gy1 <= hy0 or gy0 >= hy1:
                        return [g]
                    out = []
                    if hx0 - gx0 >= 4:
                        out.append([gx0, gy0, hx0, gy1])
                    if gx1 - hx1 >= 4:
                        out.append([hx1, gy0, gx1, gy1])
                    if hy0 - gy0 >= 4:
                        out.append([max(gx0, hx0), gy0, min(gx1, hx1), hy0])
                    if gy1 - hy1 >= 4:
                        out.append([max(gx0, hx0), hy1, min(gx1, hx1), gy1])
                    return [r for r in out
                            if (r[2] - r[0]) >= 10 and (r[3] - r[1]) >= 10
                            and (r[2] - r[0]) * (r[3] - r[1]) >= 2500]

                def _related(a, b, gap=CAP_UNION_GAP + 40):
                    y_ov = min(a[3], b[3]) - max(a[1], b[1])
                    x_ov = min(a[2], b[2]) - max(a[0], b[0])
                    same_row = y_ov >= 0.6 * min(a[3] - a[1], b[3] - b[1])
                    same_col = x_ov >= 0.6 * min(a[2] - a[0], b[2] - b[0]) and -gap <= y_ov
                    return same_row or same_col

                # Transitive closure of figure panels related to this caption.
                near, seen_box = [cb], {tuple(cb)}
                added = True
                while added:
                    added = False
                    for g in pool:
                        key = tuple(g)
                        if key in seen_box:
                            continue
                        if any(_related(g, h) for h in near):
                            seen_box.add(key)
                            near.append(g)
                            added = True

                figs = []
                for g in near[1:]:
                    figs.extend(_cut(g, cb))
                figs.extend(figure_label_boxes(page, figs, cb, para.get('fs', 0)))
                # Merge adjacent figure panels without merging into the caption rect.
                merged = True
                while merged:
                    merged = False
                    for i in range(len(figs)):
                        for j in range(i + 1, len(figs)):
                            a, b = figs[i], figs[j]
                            if (a[0] - 40 <= b[2] and a[2] + 40 >= b[0]
                                    and a[1] - 34 <= b[3] and a[3] + 34 >= b[1]):
                                figs[i] = [min(a[0], b[0]), min(a[1], b[1]),
                                           max(a[2], b[2]), max(a[3], b[3])]
                                figs.pop(j)
                                merged = True
                                break
                        if merged:
                            break
                cut_figs = []
                for g in figs:
                    cut_figs.extend(_cut(g, cb))
                figs = cut_figs

                # Cut figure regions out of caption bands.
                pieces = []
                for b in bands:
                    cur = [b]
                    for g in figs:
                        cur = [x for c in cur for x in _cut(c, g)]
                    pieces.extend(cur)
                if not pieces:
                    pieces = bands
                nxt = pieces + figs
                kept = [g for g in nxt
                        if not any(h != g and h[0] <= g[0] + 1 and h[1] <= g[1] + 1
                                   and h[2] >= g[2] - 1 and h[3] >= g[3] - 1 for h in nxt)]
                rects = [{"page": rects[0]["page"], "bbox": b} for b in kept] or rects
            item = {
                "page": pno,
                "col": para["col"],
                "kind": k,
                "fs": round(para.get("fs", 0.0), 1),
                "rects": rects,
                "text": para["text"],
            }
            if table_rects:
                item["figure_rects"] = [{"page":pno,"bbox":table_rects[1]}]
            if k == "heading":
                item["level"] = heading_level(para["text"])
            result.append(item)
    # Drop TOC headings before merging/metadata filtering so they are not joined into body prose.
    final = rejoin_unfinished(rejoin_fragments(drop_metadata(
        merge_across_pages(drop_toc_headings(result)))))
    for para in final:
        rects = para.get("rects", [])
        if rects and all(any((pymupdf.Rect(r["bbox"]) & excluded).get_area() >= pymupdf.Rect(r["bbox"]).get_area() * .8
                             for excluded in nonreading.get(r["page"], [])) for r in rects):
            para["selectable"] = False
        para["rects"] = merge_overlapping_rects(coalesce_rects(para.get("rects", [])))
        for page_no, original, marked, bbox in math_subscripts:
            if any(r['page'] == page_no and r['bbox'][0] <= bbox[0] + 1 and r['bbox'][2] >= bbox[2] - 1
                   and r['bbox'][1] <= bbox[1] + 1 and r['bbox'][3] >= bbox[3] - 1 for r in para['rects']):
                para['text'] = re.sub(r'(?<![\w])' + re.escape(original) + r'(?![\w])', marked, para['text'])
        para["chars"] = len(para.get("text") or "")
    if not final:
        if npages == 0:
            LAST_EMPTY_REASON = "empty_pdf"
        elif raw_chars < max(npages * 40, 80):
            LAST_EMPTY_REASON = "no_text_layer"
        else:
            LAST_EMPTY_REASON = "all_filtered"
    return final


def merge_across_pages(paras):
    """Join unfinished page-end body paragraphs with continuation heads across up to 3 caption-only pages."""
    out = []
    last_body = -1
    for p in paras:
        if p["kind"] == "body" and last_body >= 0:
            a = out[last_body]
            gap = p["page"] - a["page"]
            between = out[last_body + 1:]
            if (not a.get("page_end") and 1 <= gap <= 3
                    and all(b["kind"] == "caption" for b in between)
                    and not _ends_sentence(a["text"])
                    and _continuation_head(p["text"])):
                a["text"] = a["text"].rstrip() + " " + p["text"]
                a["page_end"] = p["page"]
                a["rects"] = a.get("rects", []) + p.get("rects", [])
                continue
        out.append(dict(p))
        if p["kind"] == "body":
            last_body = len(out) - 1
    return out


def main():
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--full", action="store_true", help="打印每段全文")
    ap.add_argument("--page", type=int, default=None, help="只看第 N 页")
    ap.add_argument("--json", default=None, help="把结果写到 json 文件")
    args = ap.parse_args()

    paras = parse_pdf(args.pdf, args.page)

    lengths = [len(p["text"]) for p in paras]
    print(f"=== {Path(args.pdf).name} ===")
    print(f"段落数 {len(paras)}  平均长度 {sum(lengths)//max(len(lengths),1)} 字符  "
          f"最短 {min(lengths) if lengths else 0}  最长 {max(lengths) if lengths else 0}")
    kinds = {}
    for p in paras:
        kinds[p["kind"]] = kinds.get(p["kind"], 0) + 1
    print("类型分布", kinds)
    print()

    for i, p in enumerate(paras, start=1):
        text = p["text"] if args.full else p["text"][:80].replace("\n", " ")
        tail = "" if args.full else ("…" if len(p["text"]) > 80 else "")
        print(f"[p{p['page']}] #{i} ({p['col']},{p['kind']}) {len(p['text'])}字  {text}{tail}")

    if args.json:
        Path(args.json).write_text(json.dumps(paras, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n已写入 {args.json}")


if __name__ == "__main__":
    main()

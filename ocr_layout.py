"""Layout evidence for scanned books. The underlying page image is never a figure."""
import re
import json
import hashlib
from pathlib import Path
from statistics import median

import pymupdf as pdf

VERSION = 3


def is_scan(doc):
    if "PaperPrism-OCR-v1" in ((doc.metadata or {}).get("keywords") or "").split():
        return True
    if not len(doc):
        return False
    samples = {round(i * (len(doc) - 1) / 4) for i in range(5)}
    scans = 0
    for index in samples:
        page = doc[index]
        bounds = page.rect
        images = page.get_image_info()
        if not any(((pdf.Rect(image["bbox"]) * page.rotation_matrix) & bounds).get_area()
                   >= .85 * bounds.get_area() for image in images):
            continue
        # An embedded full-page image also occurs in native slide decks. A
        # substantial visible text layer distinguishes those from OCR overlays.
        visible = sum(len(span["chars"]) for span in page.get_texttrace() if span["type"] == 0
                      and span.get("opacity", 1) > .01)
        if visible < 40:
            scans += 1
    return scans * 2 > len(samples)


def book_outline(doc):
    """Keep valid internal destinations. Recover wrapped titles only from the target page."""
    rows = []
    for level, title, page in doc.get_toc():
        title = " ".join(title.split())
        if not title:
            continue
        rows.append({"level": level, "title": title, "page": page if 1 <= page <= len(doc) else None})
    clean = []
    for row in rows:
        if clean:
            prev = clean[-1]
            page = row["page"]
            if (page and page == prev["page"] and row["level"] == prev["level"]
                    and re.match(r"^\d+(?:\.\d+)+", prev["title"])
                    and re.fullmatch(r"[\u3400-\u9fff]{1,12}", row["title"])):
                joined = re.sub(r"\s+", "", prev["title"] + row["title"])
                if any(re.sub(r"\s+", "", text) == joined for text in doc[page - 1].get_text().splitlines()):
                    prev["title"] += row["title"]
                    continue
        clean.append(row)
    # A part without its own destination can still group internal links.
    result = []
    for row in reversed(clean):
        if row["page"] or (result and result[-1]["level"] > row["level"]):
            result.append(row)
    return list(reversed(result))


def layout_cache(doc):
    root = Path(__file__).resolve().parent / "store" / "layout-cdla-v1"
    if not doc.name or not root.is_dir():
        return None
    h = hashlib.sha256()
    with open(doc.name, "rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            h.update(chunk)
    folder = root / h.hexdigest()
    return folder if (folder / 'complete').exists() else None


def model_boxes(folder, number):
    if folder is None:
        return []
    try:
        data = json.loads((folder / f"{number}.json").read_text(encoding="utf8"))
        return [(kind, pdf.Rect(rect)) for kind, rect, score in data if score >= .55]
    except (OSError, ValueError, TypeError):
        return []


def refine(found, lines, predictions, page):
    for i, old in found.items():
        text, cap = lines[i]
        kind = 'table' if text.startswith('表') else 'figure'
        for label, rect in predictions:
            if label != kind:
                continue
            box = rect & page.rect
            if box.is_empty or box.get_area() >= page.rect.get_area()*.66:
                continue
            if kind == 'figure':
                if abs(cap.y0-box.y1) > 18:
                    continue
                box.y1 = min(box.y1, cap.y0)
            else:
                if abs(cap.y1-box.y0) > 15:
                    continue
                box.y0 = max(box.y0, cap.y1)
            if (box & old).get_area() < .52*min(box.get_area(), old.get_area()):
                continue
            if any(j != i and (box & other).get_area() > .01*other.get_area()
                   for j, other in found.items()):
                continue
            found[i] = box
            break
LABEL = re.compile(r"^([图表])\s*(\d+)\s*[-—–－一.]\s*(\d+)")
REFERENCE = re.compile(r"^[a-z]?(?:所示|表示出了|中[的所，画矢未]|给出|说明了|反映了|表示每|表示相|列出|可见|示出|描绘了|为一|是一|显示接触|[，。])")
CJK = re.compile(r"[\u3400-\u9fff]")
MARKER = re.compile(r"^(?:[①-⑳*†‡※○⊙⓪]|[\[（(]?\d{1,3}[]）)]?)$")


def page_lines(page):
    lines = []
    for block in page.get_text("dict", flags=0)["blocks"]:
        for line in block.get("lines", []):
            text = "".join(s["text"] for s in line["spans"]).strip()
            box = (pdf.Rect(line["bbox"]) * page.rotation_matrix) & page.rect
            if text and not box.is_empty:
                lines.append((text, box))
    return lines


def prose(text):
    return len(CJK.findall(text)) >= 7 or len(re.findall("[a-zA-Z]", text)) >= 20


def line_kind(text, box, predictions, page):
    if (MARKER.fullmatch(text) or re.fullmatch(r"[(（]\d+\.\d+[)）]", text)):
        return "label"
    for kind, region in predictions:
        if (kind in {"figure", "table", "equation", "title", "figure_caption", "table_caption", "header", "footer"}
                or (kind in {"reference", "footnote"} and region.y0 > .78 * page.rect.height)):
            if (region & box).get_area() >= .52 * box.get_area():
                if kind in {"reference", "footnote"}:
                    return "footnote"
                if kind.endswith("_caption"):
                    return "caption"
                if kind == "title":
                    return "heading"
                return "label"
    if re.match(r"^[①-⑳*†‡※○⊙⓪]", text) and box.y0 > .82 * page.rect.height:
        return "footnote"
    if (len(text) < 38 and re.match(r"^\d+(?:[.．]\d+)+\s*[^节\d\s.．]", text)
            and not text.endswith(("。", "！", "？", ","))):
        return "heading"
    if LABEL.match(text) and not REFERENCE.match(text[LABEL.match(text).end():]) and box.width < .38 * page.rect.width:
        return "caption"
    return "body"


def split_columns(page, lines):
    """Recover a right-hand caption fused to prose, only with visible gutter evidence."""
    result = []
    for text, box in lines:
        matches = list(re.finditer(r"图\s*\d+[-—–－.]\d+", text))
        mark = matches[-1] if matches else None
        if (not mark or not mark.start() or box.x1 < .78*page.rect.width
                or text[mark.start()-1] in "如见与和对由从（(、，。"
                or (len(matches) > 1 and matches[-2].end()+3 >= mark.start() and "所示" in text)
                or len(text)-mark.end() < 5 or REFERENCE.match(text[mark.end():])):
            result.append((text, box))
            continue
        tail = text[mark.start():]
        # Estimate where a smaller caption starts, then snap to the printed gap.
        expected = box.x1 - sum(5.4 if c.isascii() else 10 for c in tail)
        if expected < .48*page.rect.width or expected < box.x0+22:
            result.append((text, box))
            continue
        clip = pdf.Rect(expected-23, box.y0+1, expected+17, box.y1-1) & page.rect
        if clip.is_empty:
            result.append((text, box))
            continue
        pix = page.get_pixmap(clip=clip, colorspace=pdf.csGRAY, annots=False)
        data, w = pix.samples, pix.width
        light = bytes(min(data[x::w]) for x in range(w))
        gaps = [m for m in re.finditer(b"[\xd0-\xff]{7,}", light)
                if abs(m.end()+pix.x-expected) < 16]
        if not gaps:
            result.append((text, box))
            continue
        gap = min(gaps, key=lambda m: abs(m.end()+pix.x-expected))
        result.append((text[:mark.start()].strip(), pdf.Rect(box.x0, box.y0, pix.x+gap.start(), box.y1)))
        result.append((tail, pdf.Rect(pix.x+gap.end(), box.y0, box.x1, box.y1)))
    return result


def clean_lines(lines):
    """Keep superscript markers with their host; ignore standalone margin numbers for joining."""
    result = []
    for text, box in lines:
        if result and CJK.search(text):
            prev, host = result[-1]
            if (re.search(r"(?:[①-⑳*†‡※○⊙⓪]|\[\d{1,3}\])$", prev)
                    and CJK.search(prev) and -.3*box.height <= box.x0-host.x1 <= .8*box.height
                    and abs(host.y1-box.y1) < .5*box.height):
                result[-1] = (prev + text, host | box)
                continue
        if MARKER.fullmatch(text):
            for i in range(len(result)-1, max(-1, len(result)-5), -1):
                prev, host = result[i]
                if (CJK.search(prev) and -.2*host.height <= box.x0-host.x1 <= .45*host.height
                        and host.y0-.6*host.height < box.y0 < host.y0+.35*host.height
                        and (not text.isdigit() or box.height < .83*host.height)):
                    result[i] = (prev + text, host | box)
                    break
            else:
                result.append((text, box))
        else:
            result.append((text, box))
    return result


def caption_candidates(lines, width):
    candidates = {}
    for i, (text, box) in enumerate(lines):
        match = LABEL.match(text)
        if not match or REFERENCE.match(text[match.end():]) or box.width > .84*width:
            continue
        # A reference mid-sentence can start a physical line.
        if any(prose(t) and abs(r.x0-box.x0) < box.height*.65
               and -.25*box.height < box.y0-r.y1 < .45*box.height
               and not t.endswith(('。','：','！','？')) and not LABEL.match(t)
               for t, r in lines[:i]):
            continue
        candidates[i] = match[1]
    return candidates


def table_area(page, pix, cap):
    # Require at least two long printed rules enclosing rows below a table heading.
    w, h = pix.width, pix.height
    sx, sy = page.rect.width/w, page.rect.height/h
    data = pix.samples
    rules = []
    for y in range(int(cap.y1/sy), min(h, int(cap.y1/sy + .55*h))):
        row = data[y*w:(y+1)*w]
        if row.translate(INK).count(1) > .58*w:
            xs = [x for x, value in enumerate(row) if value < 215]
            rules.append((y, xs[0], xs[-1]))
        elif (not rules and y-cap.y1/sy > 12) or (rules and y-rules[-1][0] > .14*h):
            break
    if rules and rules[-1][0]-rules[0][0] > 24:
        return pdf.Rect(max(0, (min(r[1] for r in rules)-2)*sx), cap.y1,
                        min(page.rect.width, (max(r[2] for r in rules)+3)*sx), (rules[-1][0]+2)*sy)


INK = bytes(int(i < 215) for i in range(256))


def figure_area(page, pix, lines, candidates, idx, found):
    width, height = page.rect.width, page.rect.height
    _, cap = lines[idx]
    center = (cap.x0+cap.x1)/2
    left, right = width*.045, width*.955
    paired = False
    for j in candidates:
        other = lines[j][1]
        if j == idx or abs(other.y0-cap.y0) > cap.height:
            continue
        if other.x1 < cap.x0:
            left = (other.x1+cap.x0)/2
            paired = True
        elif other.x0 > cap.x1:
            right = (other.x0+cap.x1)/2
            paired = True
    if not paired:
        # Text can wrap alongside a figure. Follow the edge of that text column.
        near = [r for t, r in lines if prose(t) and cap.y0-180 < r.y0 < cap.y0+4]
        if center > width*.62:
            ends = [r.x1 for r in near if r.x1 < cap.x0+6 and r.x0 < width*.25]
            if ends:
                left = max(width*.48, median([x for x in ends if x >= max(ends)-12])+3)
            else:
                left = min(cap.x0-4, width*.55)
        elif center < width*.38:
            starts = [r.x0 for r in near if r.x0 > cap.x1-6 and r.x1 > width*.75]
            if starts:
                right = median(starts)-3
    top = height*.069
    for j, (text, r) in enumerate(lines):
        if j in found and r.y1 < cap.y0 and abs(r.x1-left) < width*.08:
            top = max(top, r.y1+1)
        if r.y1 > cap.y0+1 or min(r.x1,right)-max(r.x0,left) < 6:
            continue
        if left > width*.4 and r.x0 < width*.24 and r.x1 < left+26:
            continue
        if (j in candidates or (prose(text) and r.height < 24 and (r.width > width*.31 or r.x0 < width*.18) and not (r.x0 > width*.24 and r.height < 14 and not text.endswith("。")))
                or (r.x0 < width*.15 and len(CJK.findall(text)) >= 3)
                or (r.x0 > width*.8 and re.fullmatch(r"[(（]\d+\.\d+[)）]", text))):
            top = max(top, r.y1+1)
    if cap.y0-top < 32 or right-left < 36:
        return None
    # Trim whitespace on the scan, ignoring isolated speckles and the page border.
    sx, sy = pix.width/width, pix.height/height
    x0, x1 = int(left*sx), int(right*sx)
    y0, y1 = int(top*sy), int(cap.y0*sy)
    data, stride = pix.samples, pix.width
    rows = [data[y*stride+x0:y*stride+x1].translate(INK) for y in range(y0,y1)]
    ys = [y for y,row in enumerate(rows) if row.count(1) >= 3]
    if not ys or ys[-1]-ys[0] < 26 or len(ys) < 14 or len(rows)-ys[-1] > 36:
        return None
    xs = [x for x,col in enumerate(zip(*rows)) if sum(col) >= 3]
    if not xs or xs[-1]-xs[0] < 30:
        return None
    box = pdf.Rect(max(left,(x0+xs[0]-4)/sx), max(top,(y0+ys[0]-4)/sy),
                   min(right,(x0+xs[-1]+5)/sx), min(cap.y0,(y0+ys[-1]+5)/sy))
    if box.get_area() < .66*width*height:
        return box


def regions(page, lines):
    candidates = caption_candidates(lines, page.rect.width)
    if not candidates:
        return {}
    pix = page.get_pixmap(colorspace=pdf.csGRAY, annots=False)
    found = {}
    for i, kind in candidates.items():
        area = (table_area(page, pix, lines[i][1]) if kind == '表'
                else figure_area(page, pix, lines, candidates, i, found))
        if area and not area.is_empty:
            found[i] = area & page.rect
    return found


def table_rows(page, bounds):
    """Read an aligned OCR grid only if column assignments are unambiguous."""
    clip = pdf.Rect([v*(page.rect.width if i % 2 == 0 else page.rect.height)
                     for i, v in enumerate(bounds)])
    cells = [(t, b) for t, b in page_lines(page) if (b & clip).get_area() > .95*b.get_area()
             and not re.match(r"^(?:表\s*\d+\s*[-—–－.．]|Table\s+\d+[. :])", t, re.I)]
    if len(cells) < 6:
        return [], []
    h = median(b.height for _, b in cells)
    bands = []
    for text, box in sorted(cells, key=lambda v: v[1].y0):
        if not bands or box.y0-bands[-1][0][1].y0 > h*.7:
            bands.append([])
        bands[-1].append((text, box))
    bands = [sorted(band, key=lambda v: v[1].x0) for band in bands]
    count = max(map(len, bands))
    full = [band for band in bands if len(band) == count]
    if not 2 <= count <= 24 or len(full) < 2:
        return [], []
    centers = [median((r.x0+r.x1)/2 for _, r in col) for col in zip(*full)]
    if any(b-a < h for a, b in zip(centers, centers[1:])):
        return [], []
    header = []
    if len(bands[0]) < count and all(CJK.search(t) for t, _ in bands[0]):
        # A fused heading stays intact. Never invent boundaries inside its text.
        header = [""] * count
        for text, r in bands.pop(0):
            cols = [i for i, x in enumerate(centers) if r.x0-h*.4 <= x <= r.x1+h*.4]
            if not cols or any(header[i] for i in cols):
                return [], []
            for i in cols:
                header[i] = text if len(cols) == 1 else text+"（合并表头）"
    records = []
    for band in bands:
        if len(band) == count:
            records.append(([""]*count, pdf.Rect(band[0][1])))
        elif not records:
            return [], []
        values, box = records[-1]
        used = set()
        for text, r in band:
            x = (r.x0+r.x1)/2
            col = min(range(count), key=lambda i: abs(centers[i]-x))
            if col in used or abs(centers[col]-x) > 1.5*h:
                return [], []
            used.add(col)
            values[col] = (values[col]+"\n"+text).strip()
            box |= r
        records[-1] = (values, box)
    if any(not all(values) for values, _ in records):
        return [], []
    if not header and all(CJK.search(t) for t in records[0][0]):
        header = records.pop(0)[0]
    return header, records

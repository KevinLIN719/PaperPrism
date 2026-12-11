"""基于图注及已有几何信息生成候选目录，子图仅定位可识别标签。"""
import re
import copy
import hashlib
import math
from functools import lru_cache
from contextlib import contextmanager
from pathlib import Path
import m1_parse

INDEX_VERSION = 1
CAPTION = re.compile(r'^\s*(Fig(?:ure)?\.?|Table|图|表)\s*((?:[A-Z]\.?\s*)?\d+(?:\.\d+)?[a-z]?|[IVX]+)(?=\s|[:：.|、(（]|$)', re.I)


def caption_key(text):
    match = CAPTION.match(text)
    if not match:
        return None
    kind = 'table' if match[1].lower().startswith('table') or match[1] == '表' else 'figure'
    return kind, re.sub(r'\s+', '', match[2]).upper()


def compact(text):
    return re.sub(r'[\W_]+', '', text).lower()


def normalized(box, page):
    return [max(0, min(1, value/(page.rect.width if i % 2 == 0 else page.rect.height)))
            for i, value in enumerate(box)]


def parsed_regions(raw, doc):
    result = []
    for region in raw:
        number, box = region.get('page'), region.get('bbox')
        if (type(number) is not int or not 1 <= number <= len(doc)
                or not isinstance(box, (list, tuple)) or len(box) != 4
                or any(type(v) not in (int, float) or not math.isfinite(v) for v in box)
                or box[0] >= box[2] or box[1] >= box[3]):
            continue
        bounds = normalized(box, doc[number-1])
        if bounds[0] < bounds[2] and bounds[1] < bounds[3]:
            result.append({'page': number, 'bounds': bounds})
    return result


def native_captions(page):
    """Read caption blocks on every physical page, including pages after references."""
    result = []
    excluded = m1_parse.nonreading_regions(page)
    blocks = page.get_text('dict').get('blocks', [])
    body_size = max((s['size'] for b in blocks for line in b.get('lines', []) for s in line['spans']
                     if len(s['text'].strip()) + len(re.findall(r'[\u4e00-\u9fff]', s['text'])) >= 40
                     and s['size'] <= 18), default=0)
    for block in blocks:
        lines = block.get('lines', [])
        starts = []
        for index, line in enumerate(lines):
            text = ''.join(span['text'] for span in line['spans']).strip()
            match = CAPTION.match(text)
            tail = text[match.end():].strip() if match else ''
            size = max((s['size'] for s in line['spans']), default=0)
            # Some publishers omit punctuation after the number. Require an
            # independently smaller caption style and a title-like beginning.
            styled_title = bool(tail and (tail[0].isupper() or '\u4e00' <= tail[0] <= '\u9fff')
                                and 0 < size <= 12 and size*1.08 < body_size)
            # A caption label needs punctuation or its own line. Prose such as
            # "Figure 2 shows ..." does not create a new index entry.
            if match and (not tail or re.match(r'^\s*[:：.|、(（]', text[match.end():]) or styled_title):
                starts.append(index)
        for position, start in enumerate(starts):
            end = starts[position+1] if position+1 < len(starts) else len(lines)
            selected = lines[start:end]
            text = ' '.join(''.join(s['text'] for s in line['spans']).strip() for line in selected)
            box = m1_parse.pymupdf.Rect(selected[0]['bbox'])
            for line in selected[1:]:
                box |= m1_parse.pymupdf.Rect(line['bbox'])
            if any((box & region).get_area() >= box.get_area()*.8 for region in excluded):
                continue
            sizes = [s['size'] for line in selected for s in line['spans']]
            direction = selected[0].get('dir', (1, 0))
            rotation = 270 if direction[1] < -.8 else 90 if direction[1] > .8 else 180 if direction[0] < -.8 else 0
            result.append({'text': text, 'bbox': list(box), 'size': max(sizes, default=0), 'rotation': rotation})
    merged = []
    for caption in result:
        previous = merged[-1] if merged else None
        if previous and caption_key(previous['text']) == caption_key(caption['text']):
            a, b = m1_parse.pymupdf.Rect(previous['bbox']), m1_parse.pymupdf.Rect(caption['bbox'])
            scripts_differ = ((CAPTION.match(previous['text'])[1] in ('图', '表')) !=
                              (CAPTION.match(caption['text'])[1] in ('图', '表')))
            if (scripts_differ and previous['rotation'] == caption['rotation'] == 0
                    and 0 <= b.y0-a.y1 <= 12 and min(a.x1,b.x1) > max(a.x0,b.x0)):
                previous['text'] += ' ' + caption['text']
                previous['bbox'] = list(a | b)
                continue
        merged.append(caption)
    return merged


def native_regions(page, caption, captions, graphics):
    """Find candidate geometry without depending on body-paragraph classification."""
    if caption_key(caption['text'])[0] == 'table':
        table = m1_parse.table_caption_rects(page, caption['text'])
        if table:
            return [table[1]]
        anchor = m1_parse.pymupdf.Rect(caption['bbox'])
        nearby = []
        try:
            found = page.find_tables()
            for candidate in found.tables:
                box = m1_parse.pymupdf.Rect(candidate.bbox)
                gap = max(box.y0-anchor.y1, anchor.y0-box.y1, 0)
                overlap = min(box.x1, anchor.x1)-max(box.x0, anchor.x0)
                if (gap <= 80 and overlap >= .7*min(box.width, anchor.width)
                        and not any((box & m1_parse.pymupdf.Rect(c['bbox'])).get_area() > 1
                                    for c in captions if c is not caption)):
                    nearby.append(box)
        except (ValueError, RuntimeError, AttributeError, IndexError, TypeError):
            pass
        if len(nearby) == 1:
            return [list(nearby[0])]
    cap = m1_parse.pymupdf.Rect(caption['bbox'])
    other_captions = [m1_parse.pymupdf.Rect(c['bbox']) for c in captions if c is not caption]
    candidates = []
    for box in graphics:
        region = m1_parse.pymupdf.Rect(box)
        if any((region & other).get_area() > 1 for other in other_captions):
            continue
        candidates.append(region)
    selected = [cap]
    remaining = candidates[:]
    while remaining:
        added = []
        for region in remaining:
            for anchor in selected:
                x_overlap = min(region.x1, anchor.x1)-max(region.x0, anchor.x0)
                y_overlap = min(region.y1, anchor.y1)-max(region.y0, anchor.y0)
                x_gap = max(region.x0-anchor.x1, anchor.x0-region.x1, 0)
                y_gap = max(region.y0-anchor.y1, anchor.y0-region.y1, 0)
                if ((x_overlap >= .35*min(region.width, anchor.width) and y_gap <= 80)
                        or (y_overlap >= .5*min(region.height, anchor.height) and x_gap <= 40)):
                    # Never bridge a substantial paragraph to reach a distant graphic.
                    lo, hi = ((region.y1, anchor.y0) if region.y1 <= anchor.y0
                              else (anchor.y1, region.y0))
                    if y_gap and any(b[1] >= lo and b[3] <= hi and len(b[4]) > 180
                                     and m1_parse.prose_score(b[4]) > .8 for b in page.get_text('blocks')):
                        continue
                    added.append(region)
                    break
        if not added:
            break
        selected.extend(added)
        remaining = [r for r in remaining if r not in added]
    if len(selected) == 1:
        return []
    labels = m1_parse.figure_label_boxes(page, [list(r) for r in selected[1:]], list(cap), caption['size'])
    area = m1_parse.pymupdf.Rect(selected[1])
    for region in selected[2:]:
        area |= region
    for block in page.get_text('dict').get('blocks', []):
        for line in block.get('lines', []):
            spans = line['spans']
            text = ''.join(s['text'] for s in spans).strip()
            box = m1_parse.pymupdf.Rect(line['bbox'])
            if (re.match(r'^[A-Z][.)]\s+\S', text) and len(text) <= 160
                    and max(s['size'] for s in spans) <= caption['size']*1.05
                    and area.x0-40 <= box.x0 and box.x1 <= area.x1+40
                    and area.y0-40 <= box.y0 and box.y1 <= area.y1+40
                    and not (box & cap).get_area()):
                labels.append(list(box))
    # Include the native caption in a newly indexed figure's selectable crop, so
    # existing image interpretation can see it without fabricated paragraph IDs.
    union = m1_parse.pymupdf.Rect(cap)
    for region in selected[1:]:
        union |= region
    for label in labels:
        union |= m1_parse.pymupdf.Rect(label)
    if any((union & other).get_area() > 1 for other in other_captions):
        return [list(r) for r in selected[1:]]
    return [list(union)]


def item_id(page, text, box):
    kind, number = caption_key(text)
    anchor = [page, compact(text), [round(v, 1) for v in box[:2]]]
    digest = hashlib.sha256(repr(anchor).encode('utf-8')).hexdigest()[:16]
    return f'{kind}-{number}-p{page}-{digest}'


@contextmanager
def upright_page(page, rotation):
    """Temporarily rotate embedded sideways content while preserving source coordinates."""
    matrices = {0: m1_parse.pymupdf.Matrix(1, 0, 0, 1, 0, 0),
                270: m1_parse.pymupdf.Matrix(0, 1, -1, 0, page.rect.height, 0),
                90: m1_parse.pymupdf.Matrix(0, -1, 1, 0, 0, page.rect.width),
                180: m1_parse.pymupdf.Matrix(-1, 0, 0, -1, page.rect.width, page.rect.height)}
    matrix = matrices[rotation]
    if not rotation:
        yield page, matrix
        return
    with m1_parse.pymupdf.open() as document:
        width, height = (page.rect.height, page.rect.width) if rotation in (90, 270) else (page.rect.width, page.rect.height)
        view = document.new_page(width=width, height=height)
        view.show_pdf_page(view.rect, page.parent, page.number, rotate=rotation)
        yield view, matrix


@lru_cache(maxsize=8)
def native_index(path, size, modified, version, geometry_version):
    result = []
    with m1_parse.pymupdf.open(path) as doc:
        for page in doc:
            captions = native_captions(page)
            if not captions:
                continue
            graphics = m1_parse._absorb_labels(page, m1_parse._figure_regions_grid(page))
            for caption in captions:
                rotation = caption['rotation']
                if rotation:
                    with upright_page(page, rotation) as (view, matrix):
                        transformed = [{**c, 'bbox': list(m1_parse.pymupdf.Rect(c['bbox'])*matrix)} for c in captions]
                        target = transformed[captions.index(caption)]
                        regions = native_regions(view, target, transformed,
                                                 m1_parse._absorb_labels(view, m1_parse._figure_regions_grid(view)))
                        boxes = [list(m1_parse.pymupdf.Rect(box)*(~matrix)) for box in regions]
                else:
                    boxes = native_regions(page, caption, captions, graphics)
                result.append({'id': item_id(page.number+1, caption['text'], caption['bbox']),
                               'page': page.number+1, 'caption': caption['text'],
                               'rotation': rotation,
                               'caption_bounds': normalized(caption['bbox'], page),
                               'native_regions': [{'page': page.number+1, 'bounds': normalized(box, page)}
                                                  for box in boxes]})
    return result


def catalogue(path, parsed):
    path = str(Path(path).resolve())
    stat = Path(path).stat()
    native = copy.deepcopy(native_index(path, stat.st_size, stat.st_mtime_ns, INDEX_VERSION, m1_parse.GEOMETRY_VERSION))
    paragraphs = [(idx, p) for idx, p in enumerate(parsed.get('paras', []))
                  if p.get('kind') == 'caption' and p.get('selectable') is not False and caption_key(p.get('text', ''))]
    used = set()
    items = []
    with m1_parse.pymupdf.open(path) as doc:
        for entry in native:
            page = doc[entry['page']-1]
            cap = m1_parse.pymupdf.Rect([v*(page.rect.width if n % 2 == 0 else page.rect.height)
                                       for n, v in enumerate(entry['caption_bounds'])])
            matches = []
            for idx, para in paragraphs:
                if idx in used or para['page'] != entry['page'] or caption_key(para['text']) != caption_key(entry['caption']):
                    continue
                texts = compact(para['text']), compact(entry['caption'])
                same_text = texts[0].startswith(texts[1]) or texts[1].startswith(texts[0])
                overlap = any(r['page'] == entry['page'] and (m1_parse.pymupdf.Rect([
                    v*(page.rect.width if n % 2 == 0 else page.rect.height)
                    for n, v in enumerate(r['bounds'])]) & cap).get_area() > cap.get_area()*.5
                              for r in parsed_regions(para.get('rects', []), doc))
                if same_text or overlap:
                    matches.append((idx, para))
            idx, para = matches[0] if len(matches) == 1 else (None, None)
            if para:
                used.add(idx)
                regions = parsed_regions(para.get('figure_rects') or para.get('rects') or [], doc)
            else:
                regions = entry['native_regions']
            text = para['text'] if para else entry['caption']
            item = make_item(entry['id'], idx, entry['page'], text, entry['caption_bounds'], regions, 'parsed' if para else 'native')
            item['rotation'] = entry['rotation']
            items.append(item)
        # Preserve existing callers and less conventional captions already parsed.
        for idx, para in paragraphs:
            if idx in used or not 1 <= para['page'] <= len(doc):
                continue
            raw = para.get('figure_rects') or para.get('rects') or []
            page = doc[para['page']-1]
            regions = parsed_regions(raw, doc)
            captions = parsed_regions(para.get('rects') or [], doc)
            anchor = next((r for r in captions if r['page'] == para['page']), None)
            box = [v*(page.rect.width if n % 2 == 0 else page.rect.height)
                   for n, v in enumerate(anchor['bounds'])] if anchor else list(page.rect)
            items.append(make_item(item_id(para['page'], para['text'], box), idx, para['page'], para['text'], normalized(box, page), regions, 'parsed'))
        items.sort(key=lambda item: (item['page'], item['caption_bounds'][1], item['caption_bounds'][0]))
        for item in items:
            item['panels'] = panel_labels(doc, item['regions'])
    for item in items:
        linked = [other for other in items if other is not item and item['kind'] == other['kind'] == 'table'
                  and item['number'] == other['number'] and abs(item['page']-other['page']) == 1
                  and (item if item['page'] > other['page'] else other)['continued']]
        item['continuation_ids'] = [other['id'] for other in linked]
        item['continuations'] = [other['idx'] for other in linked if other['idx'] is not None]
    return items


def make_item(identifier, idx, page, text, caption_bounds, regions, source):
    kind, number = caption_key(text)
    status = continuation_status(text)
    return {'id': identifier, 'idx': idx, 'kind': kind, 'number': number,
            'label': ('Table ' if kind == 'table' else 'Fig ')+number,
            'page': page, 'caption': text, 'caption_bounds': caption_bounds,
            'regions': regions, 'pages': sorted({r['page'] for r in regions} | {page}),
            'panels': [], 'continued': status == 'continued', 'continuation_status': status,
            'source': source, 'geometry_status': 'located' if regions else 'caption_only'}


def panel_labels(doc, regions):
    panels = []
    for region in regions:
        page = doc[region['page']-1]
        box = [v*(page.rect.width if n % 2 == 0 else page.rect.height) for n, v in enumerate(region['bounds'])]
        for block in page.get_text('dict', clip=m1_parse.pymupdf.Rect(box)).get('blocks', []):
            text = ' '.join(s['text'] for line in block.get('lines', []) for s in line['spans']).strip()
            if caption_key(text):
                continue
            for line in block.get('lines', []):
                line_text = ''.join(s['text'] for s in line['spans']).strip('(). ')
                for span in line['spans']:
                    label = span['text'].strip('(). ')
                    if (line_text == label and re.fullmatch('[A-Z]', label) and span.get('flags', 0) & 16
                            and not any(p['label'] == label and p['page'] == region['page'] for p in panels)):
                        panels.append({'label': label, 'page': region['page'], 'bbox': list(span['bbox'])})
    return sorted(panels, key=lambda p: (p['page'], p['label'])) if len(panels) >= 2 else []


def continuation_status(caption):
    """只接受表注中的明确续表标记；否定或含混表达不作为关联依据。"""
    text = re.sub(r'\s+', ' ', caption)
    marker = r'\b(?:continued|continuation)\b'
    negative = r"\b(?:not|never|no|cannot|can't|isn't|isn’t|isnt)\b(?:[\s\W]+\w+){0,6}[\s\W]+(?:continued|continuation)\b"
    if (re.search(negative, text, re.I)
            or re.search(r'(?:非|不是|并非|不属于|未|不).{0,6}(?:续表|接上页)', text)):
        return 'independent'
    match = CAPTION.match(text)
    rest = text[match.end():].lstrip(' .:：、|') if match else text
    if (re.match(r'[（(\[]?\s*'+marker, rest, re.I)
            or re.search(r'[（(\[]\s*'+marker+r'\s*[）)\]]', rest, re.I)
            or re.match(r'[（(\[]?\s*(?:续表|接上页)', rest)):
        return 'continued'
    return 'unmarked'

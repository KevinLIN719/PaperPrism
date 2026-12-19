import re
import copy
import hashlib
import math
from functools import lru_cache
from contextlib import contextmanager
from pathlib import Path
import m1_parse

import table_segmented_rules
import table_centered_metrics
import table_measurement_panels
import table_direction_panels
import table_text_lists
import table_dense_settings
import table_grouped_bands
import table_math_layout
import table_reference_rows
import figure_isolation
import figure_conflicts
import table_above_caption

import table_prose
import table_matrix
import table_banded_text
import table_mask_grid
import table_section_matrix

INDEX_VERSION = 19
CAPTION = re.compile(r'^\s*(Fig(?:ure)?\.?|Table|图|表)\s*((?:[A-Z]\.?\s*)?\d+(?:\.\d+)?[a-z]?|[IVX]+)(?=\s|[:：.|、(（]|$)', re.I)


BOOK_CAPTION = re.compile(r'^\s*([图表])\s*(\d+\s*[-—–－一.]\s*\d+?)(?=\d[RP](?![A-Z]{2})|\D|$)')


def caption_key(text):
    match = BOOK_CAPTION.match(text) or CAPTION.match(text)
    if not match:
        return None
    kind = 'table' if match[1].lower().startswith('table') or match[1] == '表' else 'figure'
    number = re.sub(r'\s+', '', match[2]).upper()
    return kind, re.sub('[—–－一]', '-', number)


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


def _text_blocks(page):
    # MuPDF uses image masks as block boundaries. Removing images via flags
    # before layout can join a caption to its data. Discard payloads afterwards.
    return [b for b in page.get_text('dict').get('blocks', []) if b.get('lines')]


def native_captions(page, blocks=None):
    result = []
    excluded = m1_parse.nonreading_regions(page)
    if blocks is None:
        blocks = _text_blocks(page)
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
            if match and index and tail.startswith('.'):
                previous=lines[index-1]
                lead=''.join(s['text'] for s in previous['spans']).rstrip()
                if (re.search(r'\b(?:in|see|from|of|to|as)\s*$',lead,re.I)
                        and 0<=line['bbox'][1]-previous['bbox'][1]<=1.5*size):
                    continue
            # Some publishers omit punctuation after the number. Require an
            # independently smaller caption style and a title-like beginning.
            styled_title = bool(tail and (tail[0].isupper() or '\u4e00' <= tail[0] <= '\u9fff')
                                and 0 < size <= 12 and size*1.08 < body_size)
            parenthetical_label = bool(re.match(r'^\s*\((?:continued|continuation|续表)\b',tail,re.I)
                                       or re.match(r'^\s*\([a-z]\)\s*[:：.]',tail,re.I))
            geometric_title = False
            if (match and not styled_title and tail and tail[0].isupper()
                    and caption_key(text)[0]=='table'):
                direction = line.get('dir',(1,0))
                rotation = 270 if direction[1]<-.8 else 90 if direction[1]>.8 else 180 if direction[0]<-.8 else 0
                with upright_page(page,rotation) as (view,_):
                    geometric_title = bool(m1_parse.table_caption_rects(view,text))
            if match and index>0:
                previous=lines[index-1]
                previous_text=''.join(s['text'] for s in previous['spans']).rstrip()
                if (previous_text and previous_text[-1] not in '.。!?！？:：;；'
                        and abs(line['bbox'][0]-previous['bbox'][0])<3
                        and line['bbox'][1]-previous['bbox'][3]<max(3, .45*size)):
                    # A wrapped reference inside an existing caption does not
                    # begin a second table (e.g. "settings from / Table 1.").
                    continue
            # A caption label needs punctuation or its own line. Prose such as
            # "Figure 2 shows ..." does not create a new index entry.
            if match and (not tail or re.match(r'^\s*[:：.|、]', text[match.end():])
                          or parenthetical_label or styled_title or geometric_title):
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
            if scripts_differ and previous['rotation']==caption['rotation']==0 and 12<b.y0-a.y1<=36:
                fillers=[]
                for block in blocks:
                    lines=block.get('lines',[])
                    spans=[s for line in lines for s in line['spans'] if s['text'].strip()]
                    tail=' '.join(s['text'] for s in spans).strip()
                    if not spans:
                        continue
                    box=m1_parse.pymupdf.Rect(spans[0]['bbox'])
                    for span in spans[1:]:
                        box |= m1_parse.pymupdf.Rect(span['bbox'])
                    if (tail and len(tail)<=100 and not caption_key(tail) and spans
                            and a.y1<=box.y0<box.y1<=b.y0 and a.x0-4<=box.x0<=a.x0+45
                            and box.x1<=a.x1+5 and all(abs(s['size']-previous['size'])<=.5 for s in spans)):
                        fillers.append((box,tail))
                fillers.sort(key=lambda p:p[0].y0)
                for box,tail in fillers:
                    if box.y0-a.y1>8:break
                    previous['text']+=' '+tail;a|=box
                    previous['bbox']=list(a)
            if (scripts_differ and previous['rotation'] == caption['rotation'] == 0
                    and -1 <= b.y0-a.y1 <= 12 and min(a.x1,b.x1) > max(a.x0,b.x0)):
                previous['text'] += ' ' + caption['text']
                previous['bbox'] = list(a | b)
                continue
        merged.append(caption)
    return merged


def native_regions(page, caption, captions, graphics, blocks=None):
    if caption_key(caption['text'])[0] == 'figure':
        import code_figure_geometry
        code=code_figure_geometry.locate(page,caption)
        if code:return [code]
    if caption_key(caption['text'])[0] == 'table':
        import table_ruled_text
        text_grid=table_ruled_text.locate(page,caption['bbox'],[c['bbox'] for c in captions if c is not caption])
        if text_grid:
            return [text_grid]
        import table_math_geometry
        math_grid=table_math_geometry.locate(page,caption['bbox'],[c['bbox'] for c in captions if c is not caption])
        if math_grid:
            return [math_grid]
        import table_open_grid
        open_grid = table_open_grid.locate(page,caption['bbox'],
            [c['bbox'] for c in captions if c is not caption])
        if open_grid:
            return [open_grid]
        table = m1_parse.table_caption_rects(page, caption['text'],min_numbers=3,
            other_captions=[m1_parse.pymupdf.Rect(c['bbox']) for c in captions if c is not caption])
        if table:
            return [table[1]]
        anchor = m1_parse.pymupdf.Rect(caption['bbox'])
        nearby = []
        try:
            found = page.find_tables()
            for candidate in found.tables:
                if candidate.row_count<2 or candidate.col_count<2:
                    continue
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
    panel_notes = []
    if blocks is None:
        blocks = _text_blocks(page)
    for block in blocks:
        text = ' '.join(''.join(s['text'] for s in line['spans']) for line in block.get('lines',[])).strip()
        match = re.match(r'^\(([a-z])\)\s+\S',text)
        spans = [s for line in block.get('lines',[]) for s in line['spans']]
        if (match and spans and len(text)<=800 and max(s['size'] for s in spans)<=caption['size']*.98
                and block['bbox'][3]<=cap.y0+1):
            panel_notes.append((match[1],m1_parse.pymupdf.Rect(block['bbox'])))
    if len({label for label,_ in panel_notes})<2:
        panel_notes = []

    def panel_note_after_graphic(note,graphic):
        overlap = min(note.x1,graphic.x1)-max(note.x0,graphic.x0)
        return (-2<=note.y0-graphic.y1<=15 and overlap>=.5*min(note.width,graphic.width))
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
                                     and min(b[2],region.x1)>max(b[0],region.x0)
                                     and m1_parse.prose_score(b[4]) > .8
                                     and not any((m1_parse.pymupdf.Rect(b[:4]) & note).get_area()>=note.get_area()*.95
                                                 and panel_note_after_graphic(note,region) for _,note in panel_notes)
                                     for b in page.get_text('blocks')):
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
    labels.extend(list(note) for _,note in panel_notes
                  if any(panel_note_after_graphic(note,graphic) for graphic in selected[1:]))
    area = m1_parse.pymupdf.Rect(selected[1])
    for region in selected[2:]:
        area |= region
    for block in blocks:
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
    return _scan(path)


@lru_cache(maxsize=96)
def native_page_index(path, size, modified, version, geometry_version, page_no):
    return _scan(path, page_no)


def _scan(path, page_no=None):
    result = []
    with m1_parse.pymupdf.open(path) as doc:
        if page_no is not None and (type(page_no) is not int or not 1 <= page_no <= len(doc)):
            raise ValueError('图表页码无效')
        for source_page in doc if page_no is None else [doc[page_no-1]]:
            page = m1_parse.PageGeometry(source_page)
            # Reuse the page's text across captions. Images are located separately.
            blocks = _text_blocks(page)
            captions = native_captions(page, blocks)
            if not captions:
                continue
            reference_tables = {}
            if any(table_reference_rows.REFERENCE.match(c['text']) for c in captions):
                for c in captions:
                    if c['rotation'] or caption_key(c['text'])[0] != 'table':
                        continue
                    matched_table = table_reference_rows.detect(page, c['bbox'])
                    if matched_table:
                        reference_tables[tuple(c['bbox'])] = matched_table[0]
                captions = [c for c in captions if not (
                    table_reference_rows.REFERENCE.match(c['text']) and
                    any(m1_parse.pymupdf.Rect(box).contains(m1_parse.pymupdf.Rect(c['bbox']))
                        for box in reference_tables.values()))]
            page_start = len(result)
            graphics = m1_parse._absorb_labels(page, m1_parse._figure_regions_grid(page))
            for caption in captions:
                rotation = caption['rotation']
                reference_box = reference_tables.get(tuple(caption['bbox']))
                grid = metrics = prose = measurements = directions = None
                if not rotation and caption_key(caption['text'])[0]=='table':
                    grid = table_segmented_rules.locate(page,caption,captions)
                    if not grid:
                        metrics = table_centered_metrics.detect(page,caption['bbox'],
                            [c['bbox'] for c in captions if c is not caption])
                    if not grid and not metrics:
                        prose = table_prose.detect(page,caption['bbox'],
                            [c['bbox'] for c in captions if c is not caption])
                    if not (grid or metrics or prose) and any(
                        '±' in span['text'] for block in blocks
                        for line in block['lines'] for span in line['spans']
                    ):
                        measurements = table_measurement_panels.detect(page,caption['bbox'],
                            [c['bbox'] for c in captions if c is not caption])
                    if not (grid or metrics or prose or measurements) and any(
                        '↑' in span['text'] or '↓' in span['text'] for block in blocks
                        for line in block['lines'] for span in line['spans']
                    ):
                        directions = table_direction_panels.detect(page,caption['bbox'],
                            [c['bbox'] for c in captions if c is not caption])
                if reference_box:
                    boxes = [reference_box]
                elif directions:
                    boxes = [directions[0]]
                elif measurements:
                    boxes = [measurements[0]]
                elif prose:
                    boxes = [prose[0]]
                elif metrics:
                    boxes = [metrics[0]]
                elif grid:
                    boxes = [grid]
                elif rotation:
                    with upright_page(page, rotation) as (view, matrix):
                        transformed = [{**c, 'bbox': list(m1_parse.pymupdf.Rect(c['bbox'])*matrix)} for c in captions]
                        target = transformed[captions.index(caption)]
                        if rotation == 90 and caption_key(caption['text'])[0]=='table':
                            grid = table_section_matrix.locate(view, target['bbox'],
                                [c['bbox'] for c in transformed if c is not target], normalized, page.number+1)
                        regions = [grid] if grid else native_regions(view, target, transformed,
                                                 m1_parse._absorb_labels(view, m1_parse._figure_regions_grid(view)))
                        boxes = [list(m1_parse.pymupdf.Rect(box)*(~matrix)) for box in regions]
                else:
                    boxes = native_regions(page, caption, captions, graphics, blocks)
                text_grid_proven=bool(grid or metrics or prose or measurements or directions or reference_box)
                if not rotation and caption_key(caption['text'])[0]=='figure':
                    isolated = figure_isolation.recover(page, caption, captions, boxes, blocks)
                    if isolated:
                        boxes=[isolated]
                        text_grid_proven=True
                parallel = matrix = None
                layout_kind = None
                matrix_candidate = False
                if not text_grid_proven and not rotation and caption_key(caption['text'])[0]=='table':
                    if not boxes:
                        parallel = table_matrix.parallel_lists(page,caption['bbox'])
                        matrix = parallel or table_banded_text.double_rule(page,caption['bbox'])
                        if matrix and not parallel:
                            layout_kind='side'
                        if not matrix:
                            mask = table_mask_grid.locate(page,caption['bbox'])
                            if mask:
                                matrix=(mask,)
                                layout_kind='mask'
                    elif len(boxes)==1:
                        matrix = table_matrix.detect(page,boxes[0],caption['bbox'])
                        if not matrix:
                            matrix = table_banded_text.compound_grid(page,caption['bbox'])
                            if matrix:
                                layout_kind='compound'
                            else:
                                matrix = table_banded_text.read(page,boxes[0],caption['bbox'])
                                if matrix:
                                    layout_kind='bands'
                    if matrix:
                        body=m1_parse.pymupdf.Rect(matrix[0])
                        if any(body.intersects(m1_parse.pymupdf.Rect(c['bbox'])) for c in captions if c is not caption):
                            parallel = matrix = None
                        else:
                            matrix_candidate = True
                            if layout_kind or not boxes or any(abs(a-b)>3 for a,b in zip(matrix[0],boxes[0])):
                                boxes=[matrix[0]]
                                text_grid_proven=True
                            else:
                                matrix = None
                grouped_bands = None
                if not text_grid_proven and not rotation and caption_key(caption['text'])[0]=='table' and len(boxes)==1:
                    import table_ruled_text
                    probe={'idx':None,'page':page.number+1,'caption':caption['text'],
                           'regions':[{'page':page.number+1,'bounds':normalized(boxes[0],page)}]}
                    text_grid_proven=bool(table_ruled_text.read(page,probe,normalized))
                    if not text_grid_proven and not matrix_candidate:
                        grouped_bands = table_grouped_bands.detect(page,boxes[0],caption['bbox'],
                            [c['bbox'] for c in captions if c is not caption])
                        if grouped_bands:
                            boxes=[grouped_bands[0]]
                            text_grid_proven=True
                        else:
                            others=[c['bbox'] for c in captions if c is not caption]
                            extended = (table_math_layout.extend_grid(page,boxes[0],caption['bbox'],others)
                                or table_math_layout.numbered_grid(page,boxes[0],caption['bbox'],others))
                            if extended:
                                boxes=[extended]
                                text_grid_proven=True
                lists = dense = above_caption = None
                if not boxes and not rotation and caption_key(caption['text'])[0]=='table':
                    others = [c['bbox'] for c in captions if c is not caption]
                    dense = table_dense_settings.locate(page,caption['bbox'],others)
                    if not dense:
                        lists = table_text_lists.locate(page,caption['bbox'],others)
                    if dense or lists:
                        boxes=[dense or lists[0]]
                        text_grid_proven=True
                    else:
                        above_caption = table_above_caption.locate(page,caption['bbox'],others)
                        if above_caption:
                            boxes=[above_caption]
                            text_grid_proven=True
                result.append({'id': item_id(page.number+1, caption['text'], caption['bbox']),
                               'page': page.number+1, 'caption': caption['text'],
                               'rotation': rotation,
                               'text_grid_proven':text_grid_proven,
                               'segmented_rules':bool(grid and not rotation),
                               'centered_metrics':bool(metrics),
                               'measurement_panels':bool(measurements),
                               'direction_panels':bool(directions),
                               'text_lists':bool(lists),
                               'dense_grid':bool(dense),
                               'grouped_bands':bool(grouped_bands),
                               'reference_rows':bool(reference_box),
                               'above_caption':bool(above_caption),
                               'prose_table':bool(prose),
                               'matrix':bool(matrix),
                               'matrix_layout':layout_kind if matrix else None,
                               'matrix_candidate':matrix_candidate,
                               'parallel_lists':bool(parallel),
                               'caption_bounds': normalized(caption['bbox'], page),
                               'native_regions': [{'page': page.number+1, 'bounds': normalized(box, page)}
                                                  for box in boxes]})
            figure_conflicts.correct(page,result[page_start:],blocks,caption_key,normalized)
    return result


def _book_catalogue(path, parsed, page_no):
    items = []
    with m1_parse.pymupdf.open(path) as doc:
        for idx, para in enumerate(parsed.get('paras', [])):
            n = para['page']
            if para['kind'] != 'caption' or (page_no is not None and n != page_no):
                continue
            text = para['text']
            if not caption_key(text) or not para.get('rects'):
                continue
            box = m1_parse.pymupdf.Rect(para['rects'][0]['bbox'])
            for line in para['rects'][1:]:
                box |= m1_parse.pymupdf.Rect(line['bbox'])
            regions = parsed_regions(para.get('figure_rects', []), doc)
            regions = [r for r in regions if r['page'] == n and
                       (r['bounds'][2]-r['bounds'][0])*(r['bounds'][3]-r['bounds'][1]) < .66]
            item = make_item(item_id(n, text, box), idx, n, text, normalized(box, doc[n-1]), regions, 'ocr')
            item.update(continuations=[], continuation_ids=[], rotation=0)
            items.append(item)
    return items


def catalogue(path, parsed, page_no=None, *, include_panels=True):
    if parsed.get('ocr_book'):
        return _book_catalogue(path, parsed, page_no)
    path = str(Path(path).resolve())
    stat = Path(path).stat()
    key = (path, stat.st_size, stat.st_mtime_ns, INDEX_VERSION, m1_parse.GEOMETRY_VERSION)
    native = copy.deepcopy(native_index(*key) if page_no is None else native_page_index(*key,page_no))
    paragraphs = [(idx, p) for idx, p in enumerate(parsed.get('paras', []))
                  if p.get('kind') == 'caption' and p.get('selectable') is not False
                  and (page_no is None or p.get('page')==page_no) and caption_key(p.get('text', ''))]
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
                # A caption text box is not evidence of a graphical/table body.
                # Upgrade only this narrow legacy case; retain established body geometry.
                caption_box = entry['caption_bounds']
                margin = 4/page.rect.height
                caption_only = bool(regions) and all(
                    r['page']==entry['page'] and r['bounds'][1]>=caption_box[1]-margin
                    and r['bounds'][3]<=caption_box[3]+margin
                    and min(r['bounds'][2],caption_box[2])>max(r['bounds'][0],caption_box[0])
                    for r in regions)
                if not regions or caption_only or entry.get('text_grid_proven'):
                    regions = entry['native_regions']
            else:
                regions = entry['native_regions']
            text = para['text'] if para and not entry['segmented_rules'] else entry['caption']
            item = make_item(entry['id'], idx, entry['page'], text, entry['caption_bounds'], regions, 'parsed' if para else 'native')
            item['rotation'] = entry['rotation']
            if page_no is not None:
                item['verified_grid'] = entry['text_grid_proven'] or bool(entry.get('matrix_candidate'))
            if entry['segmented_rules']:
                item['segmented_rules']=True
            if entry['centered_metrics']:
                item['centered_metrics']=True
            if entry.get('measurement_panels'):
                item['measurement_panels']=True
            if entry.get('direction_panels'):
                item['direction_panels']=True
            if entry.get('text_lists'):
                item['text_lists']=True
            if entry.get('dense_grid'):
                item['dense_grid']=True
            if entry.get('grouped_bands'):
                item['grouped_bands']=True
            if entry.get('reference_rows'):
                item['reference_rows']=True
            if entry.get('above_caption'):
                item['above_caption']=True
            if entry.get('prose_table'):
                item['prose_table']=True
            if entry.get('matrix'):
                item['matrix']=True
            if entry.get('matrix_layout'):
                item['matrix_layout']=entry['matrix_layout']
            if entry.get('parallel_lists'):
                item['parallel_lists']=True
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
            if anchor and table_reference_rows.REFERENCE.match(para['text']) and any(
                    it.get('reference_rows') and it['page']==para['page'] and
                    m1_parse.pymupdf.Rect(it['regions'][0]['bounds']).contains(m1_parse.pymupdf.Rect(anchor['bounds']))
                    for it in items):
                continue
            box = [v*(page.rect.width if n % 2 == 0 else page.rect.height)
                   for n, v in enumerate(anchor['bounds'])] if anchor else list(page.rect)
            items.append(make_item(item_id(para['page'], para['text'], box), idx, para['page'], para['text'], normalized(box, page), regions, 'parsed'))
        items.sort(key=lambda item: (item['page'], item['caption_bounds'][1], item['caption_bounds'][0]))
        if page_no is not None:
            return items
        # Reading a table or equation needs geometry and continuation links,
        # without a second text extraction for every figure in the document.
        if include_panels:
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
    # Accept only explicit continuation markers; ignore negated or ambiguous phrasing.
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

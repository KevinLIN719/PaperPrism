import re

from figure import validate_region
import figure_catalogue
import table_prose
import table_matrix
import table_banded_text
import m1_parse
import table_text_layout
import table_regression_layout
import table_below_caption
import table_open_grid
import table_aligned_composite
import table_ruled_text
import table_segmented_rules
import table_centered_metrics
import table_numeric_panels
import table_partial_grid
import table_uncertainty
import table_section_matrix
import table_measurement_panels
import table_feature_grid
import table_dense_settings
import table_grouped_bands
import table_math_layout
import table_reference_rows
import table_caption_rows
import table_direction_panels
import table_text_lists


def normalized(box, page):
    return [max(0, min(1, value / (page.rect.width if n % 2 == 0 else page.rect.height)))
            for n, value in enumerate(box)]


def clean(value):
    return str(value or '').strip()


def header_key(cells):
    # Preserve case and units; collapse layout whitespace only.
    return [re.sub(r'\s+', '', cell) for cell in cells]


def extract_segment(page, item, tables, *, allow_external_header=True):
    segment = {'idx':item['idx'], 'page':item['page'], 'caption':item['caption'],
               'header':[], 'rows':[], 'bounds':None, 'warning':''}
    regions = [m1_parse.pymupdf.Rect([
        value * (page.rect.width if n % 2 == 0 else page.rect.height)
        for n, value in enumerate(region['bounds'])])
        for region in item['regions'] if region['page'] == item['page']]
    candidates = []
    for table in tables:
        box = m1_parse.pymupdf.Rect(table.bbox)
        coverage = max(((box & region).get_area() / max(1, box.get_area()) for region in regions), default=0)
        if coverage >= .9:
            candidates.append(table)
    if not candidates:
        # Some parsers keep only the caption box; accept a single adjacent same-column table.
        nearby = []
        for table in tables:
            box = m1_parse.pymupdf.Rect(table.bbox)
            for region in regions:
                gap = min(abs(box.y0-region.y1), abs(region.y0-box.y1))
                if (region.height < 80 and gap <= 60 and abs(box.x0-region.x0) <= 12
                        and min(box.x1,region.x1)-max(box.x0,region.x0) >= .8*region.width):
                    nearby.append(table)
                    break
        if len(nearby) == 1:
            candidates = nearby
    if len(candidates) != 1:
        segment['warning'] = '当前范围未定位到唯一的原生文字表格，请查看原页。'
        return segment
    table = candidates[0]
    segment['bounds'] = normalized(table.bbox, page)
    cells = [[clean(cell) for cell in row] for row in table.extract()]
    if not cells or sum(len(row) for row in cells) > 5000:
        segment['warning'] = '表格为空或结构过大，请查看原页。'
        return segment
    names = [clean(name) for name in table.header.names]
    # Numeric first rows may be misread as headers; require letters and distinct keys.
    reliable = ((allow_external_header or not table.header.external) and len(names) >= 2
                and all(name and re.search(r'[^\W\d_]', name, re.UNICODE) for name in names)
                and len(set(header_key(names))) == len(names))
    offset = 0
    if reliable:
        segment['header'] = names
        if not table.header.external and header_key(cells[0]) == header_key(names):
            offset = 1
    for position, row in enumerate(cells[offset:], offset):
        boxes = [box for box in table.rows[position].cells if box]
        box = [min(b[0] for b in boxes), min(b[1] for b in boxes),
               max(b[2] for b in boxes), max(b[3] for b in boxes)] if boxes else table.bbox
        segment['rows'].append({'cells':row, 'page':item['page'], 'bounds':normalized(box, page)})
    # Keep merged-cell blanks per page without inferring row/column span inheritance.
    merged_cells = any(cell is None for row in table.extract() for cell in row)
    if not reliable:
        segment['warning'] = '未确认完整列标题，保留本页原始行。'
    elif merged_cells or any(len(row) != len(names) for row in cells):
        segment['warning'] = '存在合并单元格或不规则列，保留分页面貌。'
    elif any(sum('\n' in cell for cell in row) >= 2 for row in cells[offset:]):
        segment['warning'] = '多个单元格包含多行内容，可能挤入多条数据；保留分页面貌，请对照原页。'
    return segment


def guard_numeric_symbols(page, segment, regions):
    if segment.get('extraction') == 'native_numeric_outlines':
        # This extractor checks every replacement character in the expanded clip.
        return
    bounds = segment.get('bounds') or (regions[0]['bounds'] if len(regions) == 1 else None)
    if not bounds:
        return
    clip = m1_parse.pymupdf.Rect([
        value * (page.rect.width if i % 2 == 0 else page.rect.height)
        for i, value in enumerate(bounds)])
    # Without flags=0 some fonts silently drop invalid Unicode mappings.
    words = page.get_text('words', clip=clip, flags=0)
    if not any(re.match(r'^[\[(]?\ufffd+\s*\d', word[4]) for word in words):
        return
    segment.update(header=[], rows=[], extraction=None, issue='unmapped_numeric_symbol',
                   warning='数字前有无法解码的符号，可能影响正负号或比较关系。请查看原表，暂不按行提取。')


def assemble(segments):
    if not segments:
        raise ValueError('未找到表格页面')
    header = segments[0]['header']
    compatible = bool(header) and all(
        not segment['warning'] and header_key(segment['header']) == header_key(header)
        and segment.get('header_note','')==segments[0].get('header_note','')
        for segment in segments)
    result = {'segments':segments, 'mode':'merged' if compatible else 'separate',
              'header':header if compatible else [],
              'rows':[row for segment in segments for row in segment['rows']] if compatible else []}
    result['message'] = ('已按原文列标题整理，重复表头仅显示一次；数据行均保留。' if compatible else
                         '各页列标题、单位或提取结构未能确认一致，已分开显示。')
    if len(segments)==1 and segments[0].get('extraction')=='native_sparse_numbered_regression':
        result['message'] = '已按原文模型列整理；空白位置保留，请对照原页核对。'
    elif len(segments)==1:
        result['message'] = (f'已提取 {len(segments[0]["rows"])} 行，可按行查看原文。'
                             if segments[0]['rows'] else '未能可靠提取表格数据，请查看原页。')
    return result


def read_region(path, payload):
    with m1_parse.pymupdf.open(path) as doc:
        number, bounds = validate_region(payload, len(doc))
        page = doc[number - 1]
        clip = m1_parse.pymupdf.Rect([v * (page.rect.height if i % 2 else page.rect.width)
                                     for i, v in enumerate(bounds)])
        item = {'idx': None, 'page': number, 'caption': '',
                'regions': [{'page': number, 'bounds': bounds}]}
        if m1_parse.ocr_layout.is_scan(doc):
            header, records = m1_parse.ocr_layout.table_rows(page, bounds)
            segment = {'idx': None, 'page': number, 'caption': '', 'header': header,
                       'rows': [{'page': number, 'cells': cells, 'bounds': normalized(rect & clip, page)}
                                for cells, rect in records],
                       'bounds': bounds, 'extraction': 'ocr_grid' if records else None,
                       'warning': '请对照原图核实 OCR 数字、上下标和单位。' if records else
                                  '选区内未能确认表格行列，请查看原图或调整选区。'}
            note = '文字来自本地 OCR 文字层。'
        else:
            view = m1_parse.PageGeometry(page)
            with m1_parse.PARSE_LOCK:
                tables = view.find_tables(clip=clip).tables
                segment = extract_segment(view, item, tables, allow_external_header=False)
            guard_numeric_symbols(view, segment, item['regions'])
            note = '文字来自 PDF 原生文字层。'
        segment.update(original_bounds=bounds, rotation=0, item_id=None, caption_bounds=None)
    return {'label': f'第{number}页表格选区', **assemble([segment]), 'note': note}


def read_table(path, parsed, idx=None, item_id=None):
    items = figure_catalogue.catalogue(path, parsed, include_panels=False)
    by_id = {item['id']:item for item in items}
    if item_id is not None:
        target = by_id.get(item_id)
    else:
        matches = [item for item in items if type(idx) is int and item['idx'] == idx]
        target = matches[0] if len(matches) == 1 else None
    if target is None or target['kind'] != 'table':
        raise ValueError('请选择自动目录中的表格')
    if target.get('source') == 'ocr':
        bounds = target['regions'][0]['bounds'] if target['regions'] else None
        with m1_parse.pymupdf.open(path) as doc:
            page = doc[target['page'] - 1]
            header, records = m1_parse.ocr_layout.table_rows(page, bounds) if bounds else ([], [])
            rows = [{'page': target['page'], 'cells': cells, 'bounds': normalized(box, page)}
                    for cells, box in records]
        segment = dict(idx=target['idx'], item_id=target['id'], page=target['page'],
                       caption=target['caption'], caption_bounds=target['caption_bounds'], rotation=0,
                       bounds=bounds, original_bounds=bounds, header=header, rows=rows,
                       extraction='ocr_grid', warning='请对照原图核实 OCR 数字、上下标和单位。')
        return {'label': target['label'], **assemble([segment]), 'note': '文字来自本地 OCR。'}
    group = {target['id']}
    pending = [target['id']]
    while pending:
        current = by_id[pending.pop()]
        for other in current['continuation_ids']:
            if other not in group:
                group.add(other)
                pending.append(other)
    selected = sorted((by_id[key] for key in group), key=lambda item:(item['page'], item['id']))
    if len(selected) > 12:
        raise ValueError('续表超过12页，请分段查看原页')
    # Reject ambiguous same-number captions on the same page.
    if len({item['page'] for item in selected}) != len(selected):
        raise ValueError('同页存在多处同号表注，请分别查看原页确认')
    segments = []
    with m1_parse.pymupdf.open(path) as doc:
        for item in selected:
            page = doc[item['page'] - 1]
            try:
                with figure_catalogue.upright_page(page, item.get('rotation', 0)) as (view, matrix):
                    view = m1_parse.PageGeometry(view)
                    view_item = dict(item)
                    view_item['regions'] = []
                    for region in item['regions']:
                        if region['page'] != item['page']:
                            continue
                        box = m1_parse.pymupdf.Rect([v*(page.rect.width if n % 2 == 0 else page.rect.height)
                                                   for n, v in enumerate(region['bounds'])]) * matrix
                        view_item['regions'].append({'page': item['page'], 'bounds': normalized(box, view)})
                    has_body = bool(view_item['regions'])
                    if not has_body:
                        anchor = m1_parse.pymupdf.Rect([v*(page.rect.width if n%2==0 else page.rect.height)
                                                       for n,v in enumerate(item['caption_bounds'])])*matrix
                        view_item['regions']=[{'page':item['page'],'bounds':normalized(anchor,view)}]
                    proven = (table_caption_rows.read(view,view_item,normalized,extract_segment)
                              or table_reference_rows.read(view,view_item,normalized)
                              or table_measurement_panels.read(view,view_item,normalized)
                              or table_grouped_bands.read(view,view_item,normalized)
                              or table_direction_panels.read(view,view_item,normalized)
                              or table_text_lists.read(view,view_item,normalized)
                              or (table_dense_settings.read(view,view_item,normalized) if item.get('dense_grid') else None)
                              or table_segmented_rules.read(view,view_item,normalized)
                              or table_prose.read(view,view_item,normalized)
                              or (table_matrix.read(view,view_item,normalized,table_banded_text.read) if item.get('matrix') else None)
                              or table_centered_metrics.read(view,view_item,normalized))
                    # Caption anchors can seed strict text alignment, but cannot
                    # turn a nearby partial native grid into a confirmed body.
                    segment = proven or extract_segment(view, view_item, view.find_tables().tables if has_body else [])
                    if not proven and (not segment['rows'] or segment['warning']):
                        recovered = (table_open_grid.read(view,view_item,normalized)
                                     or table_ruled_text.read(view,view_item,normalized)
                                     or table_aligned_composite.read(view,view_item,normalized)
                                     or table_below_caption.read(view,view_item,normalized))
                        if recovered:
                            segment = recovered
                    if (has_body and not proven and segment['warning'] and not segment.get('extraction')
                            and any(sum('\n' in c for c in row['cells']) >= 2 for row in segment['rows'])):
                        recovered = table_partial_grid.read(view, view_item, normalized)
                        if recovered:
                            segment = recovered
                    if not segment['rows'] and not view_item.get('above_caption'):
                        recovered = ((table_math_layout.read(view, view_item, normalized) if has_body else None)
                                     or table_text_layout.read_ruled(view, view_item, normalized)
                                     or table_text_layout.read_multiline_numeric(view, view_item, normalized)
                                     or table_regression_layout.read(view, view_item, normalized)
                                     or table_regression_layout.read_sparse(view, view_item, normalized)
                                     or table_text_layout.read(view, view_item, normalized)
                                     or (table_matrix.read(view,view_item,normalized,table_banded_text.read) if has_body else None)
                                     or (table_numeric_panels.read(view, view_item, normalized) if has_body else None)
                                     or (table_partial_grid.read(view,view_item,normalized,horizontal=True) if has_body else None)
                                     or (table_uncertainty.read(view,view_item,normalized) if has_body else None)
                                     or (table_section_matrix.read(view,view_item,normalized) if has_body else None)
                                     or (table_feature_grid.read(view,view_item,normalized) if has_body else None)
                                     or (table_dense_settings.read(view,view_item,normalized) if has_body else None))
                        if recovered:
                            segment = recovered
                    if has_body or segment['rows']:
                        guard_numeric_symbols(view,segment,view_item['regions'])
                    if has_body and not segment['rows'] and len(view_item['regions']) == 1:
                        segment['preview_targets'] = table_math_layout.preview_targets(
                            view, view_item['regions'][0]['bounds'])
                    # Return all source-jump bounds in the original PDF coordinates.
                    for record in [segment, *segment['rows']]:
                        if record.get('bounds'):
                            box = m1_parse.pymupdf.Rect([v*(view.rect.width if n % 2 == 0 else view.rect.height)
                                                       for n, v in enumerate(record['bounds'])]) * (~matrix)
                            record['bounds'] = normalized(box, page)
            except (ValueError, RuntimeError, AttributeError, IndexError, TypeError):
                segment = {'idx':item['idx'], 'page':item['page'], 'caption':item['caption'],
                           'header':[], 'rows':[], 'bounds':None,
                           'warning':'本页原生表格提取未完成，请查看原页。'}
            segment.update(item_id=item['id'], caption_bounds=item['caption_bounds'])
            # Keep the catalogue crop separate from the verified row geometry.
            regions = [r['bounds'] for r in item['regions'] if r['page'] == item['page']]
            if len(regions) == 1:
                segment['original_bounds'] = regions[0]
            segment['rotation'] = item.get('rotation', 0)
            segments.append(segment)
    return {'label':target['label'], **assemble(segments),
            'note':'仅提取PDF原生文字，不调用模型或OCR。空单元格按原样保留，表下注释及复杂结构请查看原页。'}

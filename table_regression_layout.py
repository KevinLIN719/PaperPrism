"""Conservative numbered-model tables with explicit parenthetical source rows."""
import re

import m1_parse


def read(page, item, normalize, allow_sparse=False):
    regions = [m1_parse.pymupdf.Rect([v*(page.rect.width if n%2==0 else page.rect.height)
                                     for n,v in enumerate(r['bounds'])])
               for r in item['regions'] if r['page']==item['page']]
    if len(regions) != 1:
        return None
    region = regions[0]
    rules = []
    for drawing in page.get_drawings():
        for primitive in drawing.get('items',[]):
            if primitive[0] != 'l':
                continue
            a,b = primitive[1:3]
            x0,x1 = sorted((a.x,b.x))
            if (abs(a.y-b.y)<=1 and abs(x0-region.x0)<=4 and abs(x1-region.x1)<=4
                    and x1-x0 >= region.width*.9 and region.y0-2 <= a.y <= region.y1+2):
                rules.append(a.y)
    distinct = []
    for y in sorted(set(rules)):
        if not distinct or y-distinct[-1]>4:
            distinct.append(y)
    if len(distinct)!=3:
        return None
    top,separator,bottom = distinct
    # An internal midrule must not masquerade as the table's bottom border.
    if abs(top-region.y0)>4 or abs(bottom-region.y1)>4:
        return None
    words = [w for w in page.get_text('words',clip=region) if top<(w[1]+w[3])/2<bottom]
    lines = []
    for word in sorted(words,key=lambda w:((w[1]+w[3])/2,w[0])):
        center = (word[1]+word[3])/2
        if not lines or abs(lines[-1][0]-center)>2:
            lines.append((center,[]))
        lines[-1][1].append(word)
    heads = [sorted(row,key=lambda w:w[0]) for center,row in lines if center<separator]
    body = [sorted(row,key=lambda w:w[0]) for center,row in lines if center>=separator]
    if (len(heads)!=2 or len(body)<3 or any(w[3]>separator+.5 for row in heads for w in row)
            or any(w[1]<separator-.5 for row in body for w in row)):
        return None
    models = heads[0]
    if not 2<=len(models)<=10 or [w[4] for w in models]!=[f'({n+1})' for n in range(len(models))]:
        return None
    if allow_sparse and len(models)<4:
        return None
    centers = [(w[0]+w[2])/2 for w in models]
    if any(b-a<40 for a,b in zip(centers,centers[1:])):
        return None
    midpoints = [(a+b)/2 for a,b in zip(centers,centers[1:])]
    # The title above the first model must be distinct from the left stub title.
    titles = heads[1]
    first = [w for w in titles if centers[0]-40<=(w[0]+w[2])/2<midpoints[0]]
    if not first:
        return None
    stub_end = min(w[0] for w in first)-4
    number = r'[+−\-]?(?:\d[\d,]*(?:\.\d+)?|\.\d+)(?:[eE][+−\-]?\d+)?'
    value = re.compile(number+r'\**')
    parentheses = re.compile(r'\('+number+r'\)')
    if allow_sparse:
        # Freeze the stub edge from complete coefficient/parenthetical pairs,
        # never from an arbitrary numeric token in a potentially textual label.
        anchors = []
        for coefficient,parenthetical in zip(body,body[1:]):
            values_by_model = [[w for w in coefficient if value.fullmatch(str(w[4]))
                                and abs((w[0]+w[2])/2-center)<=3] for center in centers]
            parens_by_model = [[w for w in parenthetical if parentheses.fullmatch(str(w[4]))
                                and abs((w[0]+w[2])/2-center)<=3] for center in centers]
            if (all(len(v)==1 for v in [*values_by_model,*parens_by_model])
                    and len(parenthetical)==len(models)
                    and min(w[1] for w in parenthetical)-max(w[3] for w in coefficient)<=12):
                anchors.extend([values_by_model[0][0],parens_by_model[0][0]])
        if not anchors:
            return None
        stub_end = min(stub_end,min(w[0] for w in anchors)-4)
    edges = [region.x0,stub_end,*midpoints,region.x1]
    if not edges[0]<stub_end<centers[0]:
        return None

    def cells_of(row):
        cells = [[] for _ in range(len(models)+1)]
        for word in row:
            center = (word[0]+word[2])/2
            slots = [n for n in range(len(cells)) if edges[n]<=center<edges[n+1]]
            if len(slots)!=1 or word[0]<edges[slots[0]]-2 or word[2]>edges[slots[0]+1]+2:
                return None
            cells[slots[0]].append(word)
        return cells

    text = lambda cell:' '.join(str(w[4]) for w in cell)
    header_cells = cells_of(titles)
    if not header_cells or not all(cell and re.search(r'[^\W\d_]',text(cell)) for cell in header_cells):
        return None
    if text(header_cells[0]).casefold() not in ('variable','variables'):
        return None
    owners = {}
    for column,cell in enumerate(header_cells):
        for word in cell:
            source_line = tuple(word[5:7])
            if source_line in owners and owners[source_line]!=column:
                return None
            owners[source_line] = column
    if any(b[0]-a[2]>max(10,a[3]-a[1]) for a,b in zip(header_cells[0],header_cells[0][1:])):
        return None
    # Refuse a title made from two independent headings collapsed into one column.
    if any(abs((cell[0][0]+cell[-1][2])/2-centers[n])>12
           or any(b[0]-a[2]>max(10,a[3]-a[1]) for a,b in zip(cell,cell[1:]))
           for n,cell in enumerate(header_cells[1:])):
        return None
    header = [text(header_cells[0]),*[f'{model[4]}\n{text(cell)}' for model,cell in zip(models,header_cells[1:])]]
    rows = []
    saw_parenthetical = False
    complete_pair = False
    sparse_cells = False
    previous_bottom = region.y0
    for row in body:
        cells = cells_of(row)
        if not cells or any(len(cell)>1 or (not allow_sparse and not cell) for cell in cells[1:]):
            return None
        tolerance = 3 if allow_sparse else 12
        if any(cell and abs((cell[0][0]+cell[0][2])/2-centers[n])>tolerance for n,cell in enumerate(cells[1:])):
            return None
        if allow_sparse and any(abs((w[0]+w[2])/2-centers[0])<=12
                                and (value.fullmatch(str(w[4])) or str(w[4]) in ('-','−','–','YES','NO'))
                                for w in cells[0]):
            return None
        values = [text(cell) for cell in cells]
        if not any(values[1:]):
            return None
        blank = [n for n,v in enumerate(values[1:],1) if not v]
        sparse_cells |= bool(blank)
        if not values[0]:
            if (not rows or rows[-1]['row_kind']!='value'
                    or [bool(v) for v in values[1:]]!=[bool(v) for v in rows[-1]['cells'][1:]]
                    or not all(value.fullmatch(v) for v in rows[-1]['cells'][1:] if v)
                    or not all(parentheses.fullmatch(v) for v in values[1:] if v)
                    or min(w[1] for w in row)-previous_bottom>12):
                return None
            kind = 'parenthetical'
            saw_parenthetical = True
            complete_pair |= not blank
        elif (re.search(r'[^\W\d_]',values[0])
              and all(value.fullmatch(v) or v in ('YES','NO')
                      or allow_sparse and v in ('','-','−','–') for v in values[1:])):
            kind = 'value'
        else:
            return None
        box = [min(w[0] for w in row),min(w[1] for w in row),max(w[2] for w in row),max(w[3] for w in row)]
        rows.append({'cells':values,'page':item['page'],'bounds':normalize(box,page),'row_kind':kind})
        if allow_sparse:
            rows[-1]['blank_columns'] = blank
        previous_bottom = box[3]
    if not saw_parenthetical or allow_sparse and (not complete_pair or not sparse_cells):
        return None
    return {'idx':item['idx'],'page':item['page'],'caption':item['caption'],
            'header':header,'rows':rows,'bounds':normalize(region,page),
            'warning':('部分位置没有原生文字，已保留空白及原文横杠；空白不代表零，请对照原页。' if allow_sparse else ''),
            'extraction':'native_sparse_numbered_regression' if allow_sparse else 'native_numbered_regression'}


def read_sparse(page, item, normalize):
    """Keep absent native text as explicit blanks; never silently merge sparse tables."""
    return read(page,item,normalize,allow_sparse=True)

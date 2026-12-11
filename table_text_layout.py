"""保守读取紧邻表注、列对齐且单行单元格的原生文字表，不猜测缺列。"""
import re
from statistics import median


def read_multiline_numeric(page, item, normalize):
    """Recover wrapped column names over complete numeric rows, without spanning headers.

    A native full-width rule must separate every header word from every data row.
    Numeric columns must agree across all rows; ambiguous/empty cells reject the table.
    An originally empty stub heading remains empty.
    """
    import m1_parse
    regions = [m1_parse.pymupdf.Rect([v*(page.rect.width if n % 2 == 0 else page.rect.height)
                                     for n, v in enumerate(r['bounds'])])
               for r in item['regions'] if r['page'] == item['page']]
    if len(regions) != 1:
        return None
    region = regions[0]
    rules = []
    for drawing in page.get_drawings():
        for primitive in drawing.get('items', []):
            if primitive[0] != 'l':
                continue
            a, b = primitive[1:3]
            x0, x1 = sorted((a.x,b.x))
            if (abs(a.y-b.y) <= 1 and abs(x0-region.x0) <= 4 and abs(x1-region.x1) <= 4
                    and x1-x0 >= region.width*.9 and region.y0-2 <= a.y <= region.y1+2):
                rules.append(a.y)
    rules = sorted(set(rules))
    if len(rules) < 3:
        return None
    words = [w for w in page.get_text('words', clip=region)
             if rules[0] < (w[1]+w[3])/2 < rules[-1]]
    numeric = re.compile(r'[+−\-]?(?:\d[\d,]*(?:\.\d+)?|\.\d+)(?:%|[eE][+−\-]?\d+)?\**')
    text = lambda group: ' '.join(str(w[4]) for w in sorted(group,key=lambda w:w[0]))

    def lines_of(selected):
        lines = []
        for word in sorted(selected,key=lambda w:((w[1]+w[3])/2,w[0])):
            center = (word[1]+word[3])/2
            if not lines or abs(lines[-1][0]-center) > 2:
                lines.append((center,[]))
            lines[-1][1].append(word)
        return [sorted(line,key=lambda w:w[0]) for _,line in lines]

    candidates = []
    for separator in rules:
        if not rules[0]+8 < separator < rules[-1]-8:
            continue
        heads = [w for w in words if (w[1]+w[3])/2 < separator]
        data = lines_of([w for w in words if (w[1]+w[3])/2 >= separator])
        if (not heads or len(data) < 2 or any(w[3] > separator+.5 for w in heads)
                or any(w[1] < separator-.5 for row in data for w in row)
                or any(numeric.fullmatch(str(w[4])) and not str(w[4]).endswith('%') for w in heads)):
            continue
        split_rows = []
        for row in data:
            split = len(row)
            while split and numeric.fullmatch(str(row[split-1][4])):
                split -= 1
            label, values = row[:split], row[split:]
            if not label or not re.search(r'[^\W\d_]', text(label)) or not 2 <= len(values) <= 10:
                break
            split_rows.append((label,values))
        if len(split_rows) != len(data):
            continue
        count = len(split_rows[0][1])
        if any(len(values) != count for _,values in split_rows):
            continue
        centers = [median((values[n][0]+values[n][2])/2 for _,values in split_rows) for n in range(count)]
        gap = min(centers[n+1]-centers[n] for n in range(count-1))
        if gap < 18 or any(abs((w[0]+w[2])/2-centers[n]) > min(12,gap*.2)
                           for _,values in split_rows for n,w in enumerate(values)):
            continue
        stub_end = max(w[2] for label,_ in split_rows for w in label)+4
        edges = [region.x0,stub_end,*[(a+b)/2 for a,b in zip(centers,centers[1:])],region.x1]
        if stub_end >= min(values[0][0] for _,values in split_rows):
            continue
        cells = [[] for _ in range(count+1)]
        for word in heads:
            center = (word[0]+word[2])/2
            columns = [n for n in range(count+1) if edges[n] <= center < edges[n+1]]
            if (len(columns) != 1 or word[0] < edges[columns[0]]-4
                    or word[2] > edges[columns[0]+1]+4):
                break
            cells[columns[0]].append(word)
        else:
            header_lines = [lines_of(cell) for cell in cells]
            # A wholly missing data column must not collapse two independent
            # headings into the nearest remaining numeric column.
            if any(abs((line[0][0]+line[-1][2])/2-centers[n]) > min(12,gap*.2)
                   or any(b[0]-a[2] > max(10,a[3]-a[1]) for a,b in zip(line,line[1:]))
                   for n,cell in enumerate(header_lines[1:]) for line in cell):
                continue
            header = ['\n'.join(text(line) for line in cell) for cell in header_lines]
            if (not all(re.search(r'[^\W\d_]', h) for h in header[1:])
                    or len(set(header[1:])) != count or not any('\n' in h for h in header[1:])):
                continue
            heights = median(w[3]-w[1] for row in data for w in row)
            if any(min(w[1] for w in b)-max(w[3] for w in a) > heights*1.5
                   for a,b in zip(data,data[1:])):
                continue
            rows = []
            for row,(label,values) in zip(data,split_rows):
                box = [min(w[0] for w in row),min(w[1] for w in row),
                       max(w[2] for w in row),max(w[3] for w in row)]
                rows.append({'cells':[text(label),*[str(w[4]) for w in values]],
                             'page':item['page'],'bounds':normalize(box,page)})
            candidates.append({'idx':item['idx'],'page':item['page'],'caption':item['caption'],
                               'header':header,'rows':rows,'warning':'','bounds':normalize(region,page),
                               'extraction':'native_wrapped_header_numeric'})
    return candidates[0] if len(candidates) == 1 else None


def read_ruled(page, item, normalize):
    """Single header row and fully populated numeric columns bounded by native rules.

    Unlike the left-aligned fallback, numeric cells may be centered/right-aligned.
    Multilevel headers, standard-error rows and missing cells are refused as a whole.
    """
    import m1_parse
    regions = [m1_parse.pymupdf.Rect([v*(page.rect.width if n % 2 == 0 else page.rect.height)
                                     for n, v in enumerate(r['bounds'])])
               for r in item['regions'] if r['page'] == item['page']]
    if len(regions) != 1:
        return None
    region = regions[0]
    rules = []
    for drawing in page.get_drawings():
        for primitive in drawing.get('items', []):
            if primitive[0] != 'l':
                continue
            a, b = primitive[1:3]
            x0, x1 = sorted((a.x, b.x))
            if (abs(a.y-b.y) <= 1 and x1-x0 >= region.width*.9
                    and region.y0-2 <= a.y <= region.y1+2
                    and abs(x0-region.x0) <= 4 and abs(x1-region.x1) <= 4):
                rules.append(a.y)
    rules = sorted(set(round(y, 1) for y in rules))
    if len(rules) < 3:
        return None
    words = sorted(page.get_text('words', clip=region), key=lambda w: ((w[1]+w[3])/2, w[0]))
    lines = []
    for word in words:
        center = (word[1]+word[3])/2
        if not lines or abs(lines[-1]['center']-center) > 2:
            lines.append({'center': center, 'words': []})
        lines[-1]['words'].append(word)
    # Caption text is outside the rules; annotations inside them invalidate extraction.
    lines = [line for line in lines if rules[0] < line['center'] < rules[-1]]
    if len(lines) < 3:
        return None
    first = sorted(lines[0]['words'], key=lambda w: w[0])
    groups = []
    for word in first:
        if not groups or word[0]-groups[-1][-1][2] > max(10, word[3]-word[1]):
            groups.append([])
        groups[-1].append(word)
    text = lambda group: ' '.join(str(w[4]) for w in group)
    header = [text(group) for group in groups]
    if (not 2 <= len(header) <= 12 or len(set(header)) != len(header)
            or not all(re.search(r'[^\W\d_]', value) for value in header)):
        return None
    if not any(max(w[3] for w in first) <= y <= min(w[1] for w in lines[1]['words']) for y in rules):
        return None
    centers = [(group[0][0]+group[-1][2])/2 for group in groups]
    tolerance = min(centers[i+1]-centers[i] for i in range(len(centers)-1))*.45
    numeric = re.compile(r'[+−\-]?(?:\d[\d,]*(?:\.\d+)?|\.\d+)(?:%|[eE][+−\-]?\d+)?\**')
    rows = []
    for line in lines[1:]:
        data = sorted(line['words'], key=lambda w: w[0])
        count = len(header)-1
        label, values = data[:-count], data[-count:]
        if (not label or not re.search(r'[^\W\d_]', text(label))
                or numeric.fullmatch(str(label[-1][4]))
                or not all(numeric.fullmatch(str(w[4])) for w in values)
                or any(abs((w[0]+w[2])/2-centers[i+1]) > tolerance for i, w in enumerate(values))
                or label[-1][2] >= values[0][0]):
            return None
        box = [min(w[0] for w in data), min(w[1] for w in data),
               max(w[2] for w in data), max(w[3] for w in data)]
        rows.append({'cells': [text(label), *[str(w[4]) for w in values]],
                     'page': item['page'], 'bounds': normalize(box, page)})
    return {'idx': item['idx'], 'page': item['page'], 'caption': item['caption'],
            'header': header, 'rows': rows, 'warning': '', 'bounds': normalize(region, page),
            'extraction': 'native_ruled_numeric'}


def read(page, item, normalize):
    compact=lambda text:re.sub(r'\s+','',text)
    caps=[b for b in page.get_text('blocks') if compact(b[4]).startswith(compact(item['caption'])[:50])]
    if len(caps)!=1:
        return None
    cap=caps[0]
    regions=[[v*(page.rect.width if n%2==0 else page.rect.height) for n,v in enumerate(r['bounds'])]
             for r in item['regions'] if r['page']==item['page']]
    if not any(min(abs(r[1]-cap[3]),abs(cap[1]-r[3]))<=80
               and max(r[0],cap[0])<min(r[2],cap[2]) for r in regions):
        return None
    words=sorted(page.get_text('words'),key=lambda w:(w[1],w[0]))
    lines=[]
    for word in words:
        if not str(word[4]).strip():continue
        center=(word[1]+word[3])/2
        line=next((line for line in reversed(lines[-8:]) if abs(line['center']-center)<=2),None)
        if line is None:
            line={'center':center,'words':[]};lines.append(line)
        line['words'].append(word)
    lines.sort(key=lambda line:line['center'])
    for line in lines:
        groups=[]
        for word in sorted(line['words'],key=lambda w:w[0]):
            if not groups or word[0]-groups[-1][-1][2]>max(10,(word[3]-word[1])):
                groups.append([])
            groups[-1].append(word)
        line['groups']=groups
        line['top']=min(w[1] for w in line['words'])
        line['bottom']=max(w[3] for w in line['words'])
    text=lambda group:' '.join(str(w[4]) for w in group)
    candidates=[]
    for pos,line in enumerate(lines):
        groups=line['groups']
        if not 2<=len(groups)<=12:continue
        if not all(re.search(r'[^\W\d_]',text(g)) for g in groups):continue
        below=0<=line['top']-cap[3]<=65
        above=0<=cap[1]-line['bottom']<=65
        # 本轮只支持表注在上、单层完整表头；表注在下需另做顶部边界验证。
        if not below:continue
        x0,x1=groups[0][0][0],groups[-1][-1][2]
        if max(x0,cap[0])>=min(x1,cap[2]):continue
        if below and any(other['top']>=cap[3] and other['bottom']<line['top']
                         and any(w[0]<x1 and w[2]>x0 for w in other['words'])
                         for other in lines[:pos]):
            # 不跳过第一层表头再把第二层误当完整列名。
            continue
        anchors=[g[0][0] for g in groups]
        rows=[];previous=line;invalid=False
        for data in lines[pos+1:]:
            if above and data['top']>=cap[1]-2:break
            height=median(w[3]-w[1] for w in previous['words'])
            if data['top']-previous['bottom']>max(14,height*1.3):
                # 大间隔后仍有对齐数值行，可能是表内分组，不能静默交付前半张表。
                if any(re.fullmatch(r'[\d.,%−+\-]+',str(w[4])) and
                       abs(w[0]-anchor)<=12 for w in data['words'] for anchor in anchors[1:]):
                    invalid=True
                break
            # 只检查同一水平范围，邻栏正文不作为表格数据。
            selected=[w for w in data['words'] if w[0]>=x0-12 and w[2]<=x1+12]
            if not selected:break
            if len(selected)!=len(data['words']):
                # 不静默丢掉无标题的首列或超出表头宽度的数据列。
                invalid=True;break
            cells=[[] for _ in anchors]
            for word in selected:
                col=min(range(len(anchors)),key=lambda i:abs(word[0]-anchors[i]))
                cells[col].append(word)
            values=[text(sorted(cell,key=lambda w:w[0])) for cell in cells]
            aligned=all(cell and abs(min(w[0] for w in cell)-anchors[i])<=12 for i,cell in enumerate(cells))
            if not aligned or not all(re.search(r'\d',value) and
                    re.fullmatch(r'[\d\s.,%()+−\-eE×/*±†‡]+',value) for value in values[1:]):
                invalid=True;break
            box=[min(w[0] for w in selected),min(w[1] for w in selected),max(w[2] for w in selected),max(w[3] for w in selected)]
            rows.append({'cells':values,'page':item['page'],'bounds':normalize(box,page)})
            previous=data
        if invalid or len(rows)<2:continue
        candidates.append({'idx':item['idx'],'page':item['page'],'caption':item['caption'],
                           'header':[text(g) for g in groups],'rows':rows,'warning':'',
                           'bounds':normalize([x0,line['top'],x1,previous['bottom']],page),
                           'extraction':'native_text_alignment'})
    return candidates[0] if len(candidates)==1 else None

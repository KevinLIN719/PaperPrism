import re
from statistics import median

import m1_parse


def locate(page, caption, other_captions=()):
    cap = m1_parse.pymupdf.Rect(caption)
    horizontal, vertical = [], []
    for drawing in page.get_drawings():
        for part in drawing.get('items', []):
            if part[0] != 'l':
                continue
            a, b = part[1:3]
            if abs(a.y-b.y) < 1 and abs(a.x-b.x) >= 100:
                horizontal.append((min(a.x,b.x), (a.y+b.y)/2, max(a.x,b.x)))
            if abs(a.x-b.x) < 1 and abs(a.y-b.y) >= 5:
                vertical.append(((a.x+b.x)/2, min(a.y,b.y), max(a.y,b.y)))
    candidates = []
    for left, y, right in horizontal:
        if (not 0 < cap.y0-y < 100 or right-left < cap.width*.45
                or right-left > page.rect.width*.9
                or (abs((left+right-cap.x0-cap.x1)/2) > 15 and abs(left-cap.x0)>3)):
            continue
        spans = [v for v in vertical if left+3 < v[0] < right-3 and v[2] < cap.y0]
        selected = [v for v in spans if v[1]-2 <= y <= v[2]+2]
        if len({round(v[0],1) for v in selected}) < 2:
            continue
        while True:
            top, bottom = min(v[1] for v in selected), max(v[2] for v in selected)
            added = [v for v in spans if v not in selected and v[1] <= bottom+13 and v[2] >= top-13
                     and any(abs(v[0]-s[0]) < 1 for s in selected)]
            if not added:
                break
            selected.extend(added)
        top, bottom = min(v[1] for v in selected), max(v[2] for v in selected)
        if not 20 < bottom-top < page.rect.height*.45 or cap.y0-bottom > 35:
            continue
        coverage = {}
        for x,a,b in selected:
            coverage[round(x,1)] = coverage.get(round(x,1),0)+b-a
        persistent=sum(length >= (bottom-top)*.65 for length in coverage.values())
        if persistent < 2:
            continue
        body = m1_parse.pymupdf.Rect(left,top,right,bottom)
        if any((body & m1_parse.pymupdf.Rect(c)).get_area() > 1 for c in other_captions):
            continue
        words = page.get_text('words', clip=body)
        if persistent==2 and (y-top>30 or len({w[5:7] for w in words if w[3]<=y+1})<3):
            continue
        if len(words) < 12 or sum(bool(re.fullmatch(r'\d+(?:\.\d+)?',w[4])) for w in words) < 6:
            continue
        if sum(bool(re.fullmatch(r'[+−\-]?\d+(?:\.\d+)?',w[4]))
               for w in words if w[3]>=bottom-15)<2:
            continue
        candidates.append(body)
    unique = {tuple(round(v,1) for v in b):b for b in candidates}
    return list(next(iter(unique.values()))) if len(unique)==1 else None


def read(page, item, normalize):
    if len(item['regions']) != 1:
        return None
    region = item['regions'][0]
    box = m1_parse.pymupdf.Rect([v*(page.rect.width if n%2==0 else page.rect.height)
                                for n,v in enumerate(region['bounds'])])
    # Revalidate the geometry after rotation and normalization.
    captions = [b for b in page.get_text('blocks') if re.sub(r'\s+','',b[4]).startswith(
        re.sub(r'\s+','',item['caption'])[:50])]
    if len(captions)!=1:
        return None
    confirmed = locate(page,captions[0][:4])
    if not confirmed or max(abs(a-b) for a,b in zip(box,confirmed)) > 3:
        return None
    words = page.get_text('words',clip=box)
    lines = []
    for word in sorted(words,key=lambda w:((w[1]+w[3])/2,w[0])):
        center = (word[1]+word[3])/2
        if not lines or abs(center-median((w[1]+w[3])/2 for w in lines[-1])) > 3:
            lines.append([])
        lines[-1].append(word)
    rules = sorted({a[1].y for d in page.get_drawings() for a in d['items']
                    if a[0]=='l' and abs(a[1].y-a[2].y)<1
                    and abs(min(a[1].x,a[2].x)-box.x0)<2
                    and abs(max(a[1].x,a[2].x)-box.x1)<2
                    and box.y0<a[1].y<box.y1})
    if not rules:
        return None
    separator = rules[0]
    initial = [w for w in words if w[3]<=separator+.5]
    if (len(rules)>1 and len({w[5:7] for w in initial})<3
            and initial and not any(re.fullmatch(r'\d+(?:\.\d+)?',w[4]) for w in initial)
            and rules[1]-separator<30):
        separator=rules[1]
    header_words = [w for w in words if w[3] <= separator+.5]
    if not header_words:
        return None
    last_bottom = max(w[3] for w in header_words)
    bottom_header = [w for w in header_words if w[3] >= last_bottom-1.5]
    groups = {}
    for w in bottom_header:
        groups.setdefault(tuple(w[5:7]),[]).append(w)
    groups = sorted(groups.values(),key=lambda g:min(w[0] for w in g))
    if len(groups)<3:
        # MuPDF can place an entire compact header in one native line. Only
        # split clear word gaps; cell-boundary and one-number checks below
        # still have to confirm every resulting column.
        separated=[]
        for group in groups:
            for w in sorted(group,key=lambda w:w[0]):
                if not separated or w[0]-separated[-1][-1][2]>max(3,(w[3]-w[1])*.45):
                    separated.append([])
                separated[-1].append(w)
        groups=separated
    merged = []
    for group in groups:
        if merged and min(w[0] for w in group) < max(w[2] for w in merged[-1]):
            # Native superscripts/subscripts may be separate text lines.
            if max(w[2] for w in group) > max(w[2] for w in merged[-1])+1:
                return None
            merged[-1].extend(group)
        else:
            merged.append(group)
    groups = merged
    if not 3 <= len(groups) <= 25:
        return None
    groups = [sorted(g,key=lambda w:w[0]) for g in groups]
    if groups[0][0][0]-box.x0>=50:
        # Some tables leave the row-label heading blank. Require a real
        # divider before the first printed heading instead of inventing a name.
        dividers = sorted({a[1].x for d in page.get_drawings() for a in d['items']
            if a[0]=='l' and abs(a[1].x-a[2].x)<1 and box.x0+30<a[1].x<groups[0][0][0]
            and min(a[1].y,a[2].y)<=separator<=max(a[1].y,a[2].y)+1})
        if len(dividers)!=1:
            return None
        groups.insert(0,[(box.x0+4,groups[0][0][1],dividers[0]-4,groups[0][0][3],'',-1,-1,0)])
    edges = [box.x0,*[(max(w[2] for w in a)+min(w[0] for w in b))/2
                      for a,b in zip(groups,groups[1:])],box.x1]
    verticals = [a[1].x for d in page.get_drawings() for a in d['items']
                 if a[0]=='l' and abs(a[1].x-a[2].x)<1
                 and min(a[1].y,a[2].y)<=separator and max(a[1].y,a[2].y)>=separator-3]
    for n,(a,b) in enumerate(zip(groups,groups[1:]),1):
        between = sorted({round(x,2) for x in verticals if max(w[2] for w in a)<x<min(w[0] for w in b)})
        if len(between)==1:
            edges[n]=between[0]
    text = lambda ws:' '.join(w[4] for w in sorted(ws,key=lambda w:w[0]))
    header = [];above_by_column=[]
    for n,g in enumerate(groups):
        above = [w for w in header_words if w not in bottom_header
                 and w[0]>=edges[n] and w[2]<=edges[n+1]]
        if above and abs((min(w[0] for w in above)+max(w[2] for w in above)
                          -min(w[0] for w in g)-max(w[2] for w in g))/2)>3:
            above=[]
        above_by_column.append(above)
        header.append(' '.join([text(above),text(g)]).strip())
    parents = {}
    for w in header_words:
        if w not in bottom_header:
            parents.setdefault(w[5:7],[]).append(w)
    for parent in parents.values():
        middle=median((w[1]+w[3])/2 for w in parent)
        dividers=sorted({box.x0,box.x1,*[a[1].x for d in page.get_drawings() for a in d['items']
            if a[0]=='l' and abs(a[1].x-a[2].x)<1
            and min(a[1].y,a[2].y)<=middle<=max(a[1].y,a[2].y)
            and box.x0<a[1].x<box.x1]})
        spans=[(a,b) for a,b in zip(dividers,dividers[1:])
               if a<=min(w[0] for w in parent) and max(w[2] for w in parent)<=b]
        if len(spans)!=1:
            continue
        a,b=spans[0]
        children=[n for n,g in enumerate(groups) if a<=min(w[0] for w in g) and max(w[2] for w in g)<=b]
        if len(children)>=2 and len(dividers)>2:
            for n in children:
                extra=[w for w in above_by_column[n] if w not in parent]
                header[n]=text(parent)+'\n'+' '.join([text(extra),text(groups[n])]).strip()
    rows = []
    for line in lines:
        if max(w[3] for w in line) <= separator+.5:
            continue
        if min(w[1] for w in line)<separator-.5:
            return None
        bounds = [min(w[0] for w in line),min(w[1] for w in line),max(w[2] for w in line),max(w[3] for w in line)]
        if (len({tuple(w[5:7]) for w in line})==1 and not any(re.search(r'\d',w[4]) for w in line)
                and not any(a[0]=='l' and abs(a[1].x-a[2].x)<1
                    and bounds[0]<a[1].x<bounds[2]
                    and min(a[1].y,a[2].y)<(bounds[1]+bounds[3])/2<max(a[1].y,a[2].y)
                    for d in page.get_drawings() for a in d['items'])):
            rows.append({'cells':[text(line),*['']*(len(groups)-1)],'page':item['page'],'bounds':normalize(bounds,page)})
            continue
        cells = [[] for _ in groups]
        for w in line:
            n = next((n for n in range(len(groups)) if edges[n] <= (w[0]+w[2])/2 <= edges[n+1]),None)
            if n is None:
                return None
            # A section label occupies its own source row; do not propagate it.
            if w[0]<edges[n]-.5 or w[2]>edges[n+1]+.5:
                return None
            cells[n].append(w)
        number=r'[+−\-]?(?:\d+(?:\.\d+)?|\.\d+)'
        if any(sum(bool(re.fullmatch(r'\d+(?:\.\d+)?',w[4])) for w in cell)>1
               and not re.fullmatch(number+r'\s*±\s*'+number,text(cell)) for cell in cells[1:]):
            return None
        rows.append({'cells':[text(c) for c in cells],'page':item['page'],'bounds':normalize(bounds,page)})
    if len(rows)<2:
        return None
    if any(not any(row['cells'][n] for row in rows) for n in range(1,len(groups))):
        return None
    return {'idx':item['idx'],'page':item['page'],'caption':item['caption'],
            'header':header,'header_note':' / '.join(text(line) for line in lines if max(w[3] for w in line)<=separator+.5),
            'rows':rows,'bounds':normalize(box,page),'extraction':'native_open_grid',
            'warning':'按原页物理行与空格显示；分组表头和脚注请对照原页，不自动合并续表。'}

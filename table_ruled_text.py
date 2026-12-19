import re

import m1_parse


def locate(page,caption,other_captions=()):
    cap=m1_parse.pymupdf.Rect(caption)
    lines=[]
    for d in page.get_drawings():
        for p in d.get('items',[]):
            if p[0]=='l' and abs(p[1].y-p[2].y)<1:
                a,b=sorted((p[1].x,p[2].x));y=(p[1].y+p[2].y)/2
                if (a>=cap.x0-12 and (b<=cap.x1+12 or abs(a-cap.x0)<3 and b-a<page.rect.width*.9)
                        and b-a>=cap.width*.8 and y<cap.y0):
                    lines.append((a,y,b))
    candidates={}
    for end in lines:
        if not 0<cap.y0-end[1]<40:
            continue
        for top in lines:
            if not 60<end[1]-top[1]<page.rect.height*.8 or abs(top[0]-end[0])>3 or abs(top[2]-end[2])>3:
                continue
            box=m1_parse.pymupdf.Rect(top[0],top[1],end[2],end[1])
            if any((box & m1_parse.pymupdf.Rect(c)).get_area()>1 for c in other_captions):
                continue
            bounds=[v/(page.rect.width if n%2==0 else page.rect.height) for n,v in enumerate(box)]
            item={'idx':None,'page':1,'caption':'','regions':[{'page':1,'bounds':bounds}]}
            if read(page,item,lambda b,p:list(b)):
                candidates[tuple(box)]=list(box)
    return next(iter(candidates.values())) if len(candidates)==1 else None


def cited_entries(cells, text, page, item, normalize):
    if len(cells) != 3:
        return None
    label, methods, descriptions = cells
    def lines(words):
        grouped = {}
        for word in words:
            grouped.setdefault(word[5:7], []).append(word)
        return sorted(grouped.values(), key=lambda line: min(w[1] for w in line))

    left, right = lines(methods), lines(descriptions)
    if len(left) < 3 or len(left) != len(right) or len(lines(label)) > 2:
        return None
    center = (min(w[1] for w in methods) + max(w[3] for w in methods)) / 2
    if abs((min(w[1] for w in label) + max(w[3] for w in label)) / 2 - center) > 2:
        return None
    result = []
    previous = None
    for method, description in zip(left, right):
        words = method + description
        y = [(w[1] + w[3]) / 2 for w in words]
        if (not re.search(r'\S.*\[\d+\]$', text(method)) or max(y) - min(y) > 2
                or previous is not None and min(y) - previous < 3):
            return None
        previous = max(y)
        bounds = [min(w[0] for w in words), min(w[1] for w in words),
                  max(w[2] for w in words), max(w[3] for w in words)]
        result.append({'cells': [text(label).replace('\n',' '), text(method), text(description)],
                       'page': item['page'], 'bounds': normalize(bounds, page)})
    return result


def read(page,item,normalize):
    regions=[r for r in item['regions'] if r['page']==item['page']]
    if len(regions)!=1:
        return None
    box=m1_parse.pymupdf.Rect([v*(page.rect.width if n%2==0 else page.rect.height)
                              for n,v in enumerate(regions[0]['bounds'])])
    rules=[]
    for drawing in page.get_drawings():
        for p in drawing.get('items',[]):
            if p[0]!='l' or abs(p[1].y-p[2].y)>1:
                continue
            x0,x1=sorted((p[1].x,p[2].x));y=(p[1].y+p[2].y)/2
            if (abs(x0-box.x0)<=3 and abs(x1-box.x1)<=3 and box.y0-2<=y<=box.y1+2
                    and not any(abs(y-r)<2 for r in rules)):
                rules.append(y)
    rules.sort()
    if not 4<=len(rules)<=40 or abs(rules[0]-box.y0)>3 or abs(rules[-1]-box.y1)>3:
        return None
    words=[w for w in page.get_text('words') if (m1_parse.pymupdf.Rect(w[:4]) & box).get_area()>0]
    if any(w[1]<y and w[3]>y for y in rules for w in words):
        return None
    bands=[[w for w in words if top<=w[1] and w[3]<=bottom] for top,bottom in zip(rules,rules[1:])]
    if sum(map(len,bands))!=len(words):
        return None
    heads=bands[0]
    groups={}
    for w in heads:groups.setdefault(w[5:7],[]).append(w)
    groups=sorted(groups.values(),key=lambda g:min(w[0] for w in g))
    if not 2<=len(groups)<=6:
        return None
    data=[w for band in bands[1:] for w in band]
    # Find actual whitespace over the entire body, not a midpoint between
    # short headings that could cut through a paragraph.
    edges=[box.x0]
    for left,right in zip(groups,groups[1:]):
        lo,hi=max(w[2] for w in left),min(w[0] for w in right)
        if hi-lo<6:
            return None
        intervals=sorted((max(lo,w[0]),min(hi,w[2])) for w in data if w[2]>lo and w[0]<hi)
        cursor=lo;gaps=[]
        for a,b in intervals:
            if a>cursor:gaps.append((cursor,a))
            cursor=max(cursor,b)
        if cursor<hi:gaps.append((cursor,hi))
        gaps=sorted((g for g in gaps if g[1]-g[0]>=6),key=lambda g:g[1]-g[0],reverse=True)
        if not gaps or len(gaps)>1 and gaps[0][1]-gaps[0][0] < gaps[1][1]-gaps[1][0]+2:
            return None
        edges.append(sum(gaps[0])/2)
    edges.append(box.x1)

    def text(ws):
        lines={}
        for w in ws:lines.setdefault(w[5:7],[]).append(w)
        return '\n'.join(' '.join(w[4] for w in sorted(line,key=lambda w:w[0]))
                         for line in sorted(lines.values(),key=lambda line:(min(w[1] for w in line),min(w[0] for w in line))))

    header=[text(g) for g in groups]
    if (len(set(header))!=len(header) or any(len(h)>120 for h in header)
            or not all(re.search(r'[^\W\d_]',h) for h in header)):
        return None
    rows=[]
    entries=[]
    for row in bands[1:]:
        cells=[]
        for n,(a,b) in enumerate(zip(edges,edges[1:])):
            cell=[w for w in row if a<=w[0] and w[2]<=b]
            if not cell or min(w[0] for w in cell)<min(w[0] for w in groups[n])-3:
                return None
            cells.append(cell)
        if sum(map(len,cells))!=len(row):
            return None
        if not any(len({w[5:7] for w in c})>=2 and len(text(c))>=50 for c in cells):
            return None
        bounds=[min(w[0] for w in row),min(w[1] for w in row),max(w[2] for w in row),max(w[3] for w in row)]
        rows.append({'cells':[text(c) for c in cells],'page':item['page'],'bounds':normalize(bounds,page)})
        entries.append(cited_entries(cells, text, page, item, normalize))
    if sum(len(w[4]) for w in data)<200:
        return None
    if all(entries):
        return {'idx':item['idx'],'page':item['page'],'caption':item['caption'],'header':header,
                'rows':[entry for group in entries for entry in group],
                'bounds':normalize(box,page),'extraction':'native_cited_entries',
                'warning':'按引用编号和同行说明拆分条目。组内各行共用原表左侧的分类。'}
    return {'idx':item['idx'],'page':item['page'],'caption':item['caption'],'header':header,
            'rows':rows,'bounds':normalize(box,page),'extraction':'native_ruled_text',
            'warning':'按原表横线逐行保留多行文本与行末连字符，未补写或合并续页。'}

import re

import m1_parse


def read(page,item,normalize):
    compact=lambda s:re.sub(r'\s+','',s)
    captions=[b for b in page.get_text('blocks') if compact(b[4]).startswith(compact(item['caption'])[:50])]
    if len(captions)!=1:
        return None
    cap=m1_parse.pymupdf.Rect(captions[0][:4])
    rules=[]
    for d in page.get_drawings():
        for a in d['items']:
            if a[0]=='l' and abs(a[1].y-a[2].y)<1:
                left,right=sorted((a[1].x,a[2].x));y=(a[1].y+a[2].y)/2
                if right-left>page.rect.width*.65 and cap.y1<y and abs(left-cap.x0)<8:
                    if not any(abs(y-r[1])<2 for r in rules):rules.append((left,y,right))
    rules.sort(key=lambda r:r[1])
    if len(rules)<3:
        return None
    top,sep,end=rules[:3]
    if not (0<top[1]-cap.y1<20 and 12<sep[1]-top[1]<40 and 30<end[1]-sep[1]<page.rect.height*.7
            and all(abs(r[0]-top[0])<6 and abs(r[2]-top[2])<6 for r in (sep,end))):
        return None
    heads=page.get_text('words',clip=m1_parse.pymupdf.Rect(top[0],top[1],top[2],sep[1]))
    groups={}
    for w in heads:
        groups.setdefault(w[5:7],[]).append(w)
    groups=sorted(groups.values(),key=lambda g:min(w[0] for w in g))
    # Only vertically wrapped labels sharing the same left edge may combine.
    merged=[]
    for g in groups:
        if merged and abs(min(w[0] for w in g)-min(w[0] for w in merged[-1]))<2:
            merged[-1].extend(g)
        else:merged.append(g)
    groups=merged
    if not 8<=len(groups)<=24:
        return None
    for group in groups:
        ordered=sorted(group,key=lambda w:(round(w[1]/4),w[0]))
        if any(abs(a[1]-b[1])<2 and b[0]-a[2]>max(10,a[3]-a[1]) for a,b in zip(ordered,ordered[1:])):
            return None
    starts=[min(w[0] for w in g) for g in groups]
    if any(b-a<25 for a,b in zip(starts,starts[1:])):
        return None
    edges=[top[0],*[x-2 for x in starts[1:]],top[2]]
    text=lambda ws:' '.join(w[4] for w in sorted(ws,key=lambda w:(round(w[1]/4),w[0])))
    header=[text(g) for g in groups]
    if any(not re.search(r'[^\W\d_]',h) for h in header) or len(set(header))!=len(header):
        return None
    words=page.get_text('words',clip=m1_parse.pymupdf.Rect(top[0],sep[1]+.5,top[2],end[1]))
    lines=[]
    for w in sorted(words,key=lambda w:((w[1]+w[3])/2,w[0])):
        # Raised footnote glyphs remain attached to the intersecting baseline.
        if not lines or not any(min(w[3],o[3])-max(w[1],o[1])>=.4*min(w[3]-w[1],o[3]-o[1]) for o in lines[-1]):
            lines.append([])
        lines[-1].append(w)
    rows=[]
    for line in lines:
        cells=[[] for _ in groups]
        for w in line:
            col=next((n for n in range(len(groups)) if edges[n]<=w[0]<edges[n+1]),None)
            if col is None or w[2]>edges[col+1]+.5:
                return None
            cells[col].append(w)
        if any(c and abs(min(w[0] for w in c)-starts[n])>4 for n,c in enumerate(cells)):
            return None
        values=[text(c) for c in cells]
        bounds=[min(w[0] for w in line),min(w[1] for w in line),max(w[2] for w in line),max(w[3] for w in line)]
        if values[0] and not any(values[1:]):
            if not rows or rows[-1]['cells'][1] or bounds[1]-rows[-1]['_box'][3]>6:
                return None
            rows[-1]['cells'][0]+=' '+values[0];rows[-1]['_box'][3]=bounds[3]
            continue
        if not values[0] or sum(bool(v) for v in values)<len(groups)-2:
            return None
        if any(v and not re.fullmatch(r'(?:[−\-–]|\d+(?:\.\d+)?[a-z]?(?:\s*\(\d+;\s*\d+\))?)',v) for v in values[2:]):
            return None
        rows.append({'cells':values,'page':item['page'],'_box':bounds})
    if len(rows)<3:
        return None
    for row in rows:row['bounds']=normalize(row.pop('_box'),page)
    return {'idx':item['idx'],'page':item['page'],'caption':item['caption'],'header':header,
            'rows':rows,'bounds':normalize((top[0],top[1],top[2],end[1]),page),
            'extraction':'native_aligned_composite',
            'warning':'复合单元格、空白和脚注按原页保留；未推断括号含义，请对照原页。'}

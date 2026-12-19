import re

import m1_parse


def locate(page,caption,other_captions=()):
    cap=m1_parse.pymupdf.Rect(caption);rules=[]
    for d in page.get_drawings():
        for a in d.get('items',[]):
            if a[0]!='l' or abs(a[1].y-a[2].y)>1:
                continue
            left,right=sorted((a[1].x,a[2].x));y=(a[1].y+a[2].y)/2
            if (right-left>=cap.width*.6 and right-left<page.rect.width*.9
                    and abs((left+right-cap.x0-cap.x1)/2)<15):rules.append((left,y,right))
    candidates={}
    for top in rules:
        for end in rules:
            if (not 35<end[1]-top[1]<page.rect.height*.35
                    or abs(top[0]-end[0])>2 or abs(top[2]-end[2])>2):continue
            if not (0<top[1]-cap.y1<35 or 0<cap.y0-end[1]<40):continue
            matching=sorted((r for r in rules if top[1]<=r[1]<=end[1]
                             and abs(r[0]-top[0])<2 and abs(r[2]-top[2])<2),key=lambda r:r[1])
            if len(matching)!=3 or not 10<matching[1][1]-top[1]<40:continue
            box=m1_parse.pymupdf.Rect(top[0],top[1],end[2],end[1]);sep=matching[1][1]
            if any((box & m1_parse.pymupdf.Rect(c)).get_area()>1 for c in other_captions):continue
            heads=page.get_text('words',clip=m1_parse.pymupdf.Rect(box.x0,box.y0,box.x1,sep))
            columns={round(w[0]/12) for w in heads if len(w[4])>=3 and re.search('[A-Za-z]',w[4])}
            if len(columns)<3:continue
            body=page.get_text('dict',clip=m1_parse.pymupdf.Rect(box.x0,sep,box.x1,box.y1))
            spans=[s for b in body.get('blocks',[]) for line in b.get('lines',[]) for s in line['spans']]
            math_chars=sum(len(s['text'].strip()) for s in spans
                           if re.search(r'(?:CMMI|CMSY|CMEX|STIX.*Math|CambriaMath)',s['font'],re.I))
            if math_chars<8 or sum(len(s['text']) for s in spans)>800:continue
            candidates[tuple(box)]=list(box)
    return next(iter(candidates.values())) if len(candidates)==1 else None

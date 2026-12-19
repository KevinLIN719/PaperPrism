import hashlib
import re

import m1_parse


def catalogue(path,excluded=()):
    result=[]
    with m1_parse.pymupdf.open(path) as doc:
        for page in doc:
            if getattr(page,'rotation',0):
                continue
            blocks=[]
            for b in page.get_text('dict').get('blocks',[]):
                spans=[s for line in b.get('lines',[]) for s in line['spans']]
                text=' '.join(s['text'] for s in spans).strip()
                if not text:continue
                math=sum(len(s['text'].strip()) for s in spans if re.search(r'(?:CMMI|CMSY|CMEX|STIX.*Math|CambriaMath)',s['font'],re.I))
                box=m1_parse.pymupdf.Rect(b['bbox'])
                occupied=False
                for item in excluded:
                    for region in item.get('regions',[]):
                        if region['page']!=page.number+1:continue
                        other=m1_parse.pymupdf.Rect([v*(page.rect.width if n%2==0 else page.rect.height) for n,v in enumerate(region['bounds'])])
                        if (box & other).get_area()>.3*box.get_area():occupied=True
                if occupied:continue
                ratio=math/max(1,len(text.replace(' ','')))
                blocks.append({'box':box,'text':text,'math':math,'ratio':ratio})
            seeds=[b for b in blocks if '=' in b['text'] and b['math']>=3 and b['ratio']>=.25
                   and len(b['text'])<=300 and len(re.findall(r'\b[A-Za-z]{3,}\b',b['text']))<=12
                   and b['box'].width<page.rect.width*.85 and b['box'].height<70
                   and abs((b['box'].x0+b['box'].x1)/2-page.rect.width/2)<page.rect.width*.22]
            for seed in seeds:
                box=m1_parse.pymupdf.Rect(seed['box']);parts=[seed]
                for b in blocks:
                    if (b in seeds or len(b['text'])>100 or b['ratio']<.35 or b['box'].height>30
                            or len(re.findall(r'\b[A-Za-z]{3,}\b',b['text']))>2):continue
                    gap=max(box.y0-b['box'].y1,b['box'].y0-box.y1,0)
                    overlap=min(box.x1,b['box'].x1)-max(box.x0,b['box'].x0)
                    if gap<=10 and overlap>0 and (box | b['box']).height<=80:
                        # A fraction fragment must have a unique nearby seed.
                        owners=[s for s in seeds if max(s['box'].y0-b['box'].y1,b['box'].y0-s['box'].y1,0)<=10
                                and min(s['box'].x1,b['box'].x1)>max(s['box'].x0,b['box'].x0)]
                        if (len(owners)==1 and owners[0] is seed
                                and (box | b['box']).width<=max(seed['box'].width*2.5,page.rect.width*.55)):
                            box|=b['box'];parts.append(b)
                text=' '.join(p['text'] for p in parts)
                identifier=hashlib.sha256((str(page.number+1)+text+str(tuple(round(v,2) for v in box))).encode()).hexdigest()[:16]
                bounds=[max(0,min(1,v/(page.rect.width if n%2==0 else page.rect.height))) for n,v in enumerate(box)]
                result.append({'id':'equation-'+identifier,'page':page.number+1,'bounds':bounds,
                               'text':text,'label':'公式候选','kind':'equation'})
    return sorted(result,key=lambda r:(r['page'],r['bounds'][1],r['bounds'][0]))

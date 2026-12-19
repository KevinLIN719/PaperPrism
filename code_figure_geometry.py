"""Locate explicit pseudocode figures using native monospaced text evidence."""
import re
import m1_parse


def locate(page,caption):
    if not re.search(r'pseudocode|pseudo-code|伪代码',caption['text'],re.I):return None
    cap=m1_parse.pymupdf.Rect(caption['bbox']);blocks=[]
    for block in page.get_text('dict').get('blocks',[]):
        spans=[s for line in block.get('lines',[]) for s in line['spans']]
        text=' '.join(s['text'] for s in spans);box=m1_parse.pymupdf.Rect(block['bbox'])
        total=sum(len(s['text']) for s in spans)
        is_mono=lambda s:bool(re.search(r'Mono|Courier|Consolas|Menlo|Hack',s['font'],re.I))
        mono=sum(len(s['text']) for s in spans if is_mono(s))
        pure_lines=all(sum(len(s['text']) for s in line['spans'] if is_mono(s))>=.9*sum(len(s['text']) for s in line['spans']) for line in block.get('lines',[]))
        if (total>=15 and mono>=total*.9 and pure_lines and box.y1<=cap.y0 and 0<cap.y0-box.y1<page.rect.height*.5
                and abs(box.x0-cap.x0)<12 and box.x1<=cap.x1+12):blocks.append((box,text,len(block.get('lines',[]))))
    if not blocks:return None
    blocks.sort(key=lambda b:b[0].y1,reverse=True);selected=[blocks[0]]
    if cap.y0-blocks[0][0].y1>25:return None
    for block in blocks[1:]:
        if selected[-1][0].y0-block[0].y1>18:break
        selected.append(block)
    text=' '.join(t for _,t,_ in reversed(selected))
    if sum(n for _,_,n in selected)<5 or len(text)<150 or not re.search(r'=|\b(?:for|def|return)\b',text):return None
    box=m1_parse.pymupdf.Rect(selected[0][0])
    for b,_,_ in selected[1:]:box|=b
    return list(box)

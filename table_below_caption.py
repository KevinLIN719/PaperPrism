import re
from statistics import median

import m1_parse
import figure_catalogue


def read(page,item,normalize):
    compact = lambda text: re.sub(r'[\W_]+','',text).lower()
    captions = [b for b in page.get_text('blocks') if compact(b[4]).startswith(compact(item['caption'])[:40])]
    regions = [m1_parse.pymupdf.Rect([v*(page.rect.width if n%2==0 else page.rect.height)
                                     for n,v in enumerate(r['bounds'])])
               for r in item['regions'] if r['page']==item['page']]
    if len(captions)!=1 or len(regions)!=1:
        return None
    cap,region = m1_parse.pymupdf.Rect(captions[0][:4]),regions[0]
    if not 0<=cap.y0-region.y1<=60 or min(cap.x1,region.x1)<=max(cap.x0,region.x0):
        return None
    for other in figure_catalogue.native_captions(page):
        if compact(other['text']).startswith(compact(item['caption'])[:40]):
            continue
        box=m1_parse.pymupdf.Rect(other['bbox'])
        if (min(box.x1,region.x1)-max(box.x0,region.x0)>=.7*min(box.width,region.width)
                and max(region.y0-box.y1,box.y0-region.y1,0)+2<cap.y0-region.y1):
            return None
    rules = []
    for drawing in page.get_drawings():
        for primitive in drawing.get('items',[]):
            if primitive[0]!='l':
                continue
            a,b = primitive[1:3]
            x0,x1 = sorted((a.x,b.x))
            if (abs(a.y-b.y)<=1 and abs(x0-region.x0)<=3 and abs(x1-region.x1)<=3
                    and region.y0-2<=a.y<=region.y1+2):
                rules.append(a.y)
    distinct = []
    for y in sorted(set(rules)):
        if not distinct or y-distinct[-1]>3:
            distinct.append(y)
    open_edges=False
    if len(distinct)==2:
        blocks=[b for b in page.get_text('blocks') if b[0]>=region.x0-1 and b[2]<=region.x1+1
                and b[1]>=region.y0-1 and b[3]<=region.y1+1]
        dominant=max(blocks,key=lambda b:(b[2]-b[0])*(b[3]-b[1]),default=None)
        if (dominant and len(blocks)<=3 and dominant[3]-dominant[1]>=region.height*.6
                and dominant[2]-dominant[0]>=region.width*.8
                and all(b is dominant or b[3]<=distinct[0] and len(b[4])<=80 for b in blocks)
                and 0<distinct[0]-region.y0<35 and 0<region.y1-distinct[-1]<20):
            distinct=[region.y0,*distinct,region.y1];open_edges=True
    if not 3<=len(distinct)<=5:
        return None
    top,separator,bottom = distinct[0],distinct[1],distinct[-1]
    if abs(top-region.y0)>3 or abs(bottom-region.y1)>3:
        return None
    native_words = page.get_text('words',clip=region)
    if any(w[1]<bottom and w[3]>bottom+.5 or w[1]<top-.5 and w[3]>top for w in native_words):
        return None
    words = [w for w in native_words if top<(w[1]+w[3])/2<bottom]
    if any(w[1]<rule-.5 and w[3]>rule+.5 for rule in distinct[2:-1] for w in words):
        return None
    heads = [w for w in words if (w[1]+w[3])/2<separator]
    data = [w for w in words if (w[1]+w[3])/2>=separator]
    if (not heads or not data or any(w[3]>separator+.5 for w in heads)
            or any(w[1]<separator-.5 for w in data)):
        return None

    def lines_of(selected):
        lines = []
        for word in sorted(selected,key=lambda w:((w[1]+w[3])/2,w[0])):
            center = (word[1]+word[3])/2
            overlap = bool(lines) and any(
                min(word[3],other[3])-max(word[1],other[1])>=.5*min(word[3]-word[1],other[3]-other[1])
                for other in lines[-1][1])
            if not lines or abs(lines[-1][0]-center)>2 and not overlap:
                lines.append((center,[]))
            lines[-1][1].append(word)
        return [sorted(line,key=lambda w:w[0]) for _,line in lines]

    rows = lines_of(data)
    if len(rows)<2:
        return None
    atom = r'(?:[+−\-]?(?:\d[\d,]*(?:\.\d+)?|\.\d+)(?:%|[kKmMbB]|[eE][+−\-]?\d+)?\**|-)'
    number = re.compile(atom+r'(?:/'+atom+r')?')
    count = 0
    for word in reversed(rows[0]):
        if not number.fullmatch(str(word[4])):
            break
        count+=1
    suffix_counts=[]
    for row in rows:
        n=0
        for word in reversed(row):
            if not number.fullmatch(str(word[4])):break
            n+=1
        if n:suffix_counts.append(min(n,len(row)-1))
    if suffix_counts:count=min(suffix_counts)
    if not 1<=count<=10:
        return None
    text = lambda group:' '.join(str(w[4]) for w in group)
    is_data = lambda row: len(row)>count and all(number.fullmatch(str(w[4])) for w in row[-count:])
    data_rows = [row for row in rows if is_data(row)]
    sections = [row for row in rows if not is_data(row)]
    if not data_rows or len(sections)>3:
        return None
    first_numeric = min(row[-count][0] for row in data_rows)
    for row in sections:
        preceding = [y for y in distinct[1:-1] if y<=min(w[1] for w in row)]
        if (len({w[5:7] for w in row})!=1 or len(text(row))>80
                or row[-1][2]+4>=first_numeric or not preceding
                or min(w[1] for w in row)-max(preceding)>8
                or rows.index(row)+1==len(rows) or not is_data(rows[rows.index(row)+1])):
            return None
    split = [(row[:-count],row[-count:]) for row in data_rows]
    if any(not label or not re.search(r'[^\W\d_]',text(label))
           or not all(number.fullmatch(str(w[4])) for w in values)
           for label,values in split):
        return None
    centers = [median((values[n][0]+values[n][2])/2 for _,values in split) for n in range(count)]
    lefts = [median(values[n][0] for _,values in split) for n in range(count)]
    left_aligned = [all(abs(values[n][0]-lefts[n])<=1.5 for _,values in split) for n in range(count)]
    rights = [median(values[n][2] for _,values in split) for n in range(count)]
    right_aligned = [all(abs(values[n][2]-rights[n])<=1.5 for _,values in split) for n in range(count)]
    aligned = lambda g,n: (abs((g[0][0]+g[-1][2])/2-centers[n])<=3
        or left_aligned[n] and abs(g[0][0]-lefts[n])<=1.5 or right_aligned[n] and abs(g[-1][2]-rights[n])<=1.5)
    if (any(b-a<18 for a,b in zip(centers,centers[1:]))
            or any(abs((w[0]+w[2])/2-centers[n])>3 and not (left_aligned[n] or right_aligned[n]) for _,values in split for n,w in enumerate(values))
            or any(label[-1][2]+4>values[0][0] for label,values in split)):
        return None
    header_lines = lines_of(heads)
    if len(header_lines)>2:
        return None
    groups = {}
    for word in header_lines[-1]:
        groups.setdefault(tuple(word[5:7]),[]).append(word)
    groups = sorted(groups.values(),key=lambda g:g[0][0])
    if len(groups) not in (count,count+1,count+2):
        return None
    stub = groups[0] if len(groups)>count else []
    two_stubs = groups[:2] if len(groups)==count+2 else None
    metrics = groups[-count:]
    edges = [region.x0,*[(a+b)/2 for a,b in zip(centers,centers[1:])],region.x1]
    if (any(not re.search(r'[^\W\d_]',text(g)) or not aligned(g,n)
            or g[0][0]<edges[n]-3 or g[-1][2]>edges[n+1]+3 for n,g in enumerate(metrics))
            or stub and (stub[-1][2]+4>metrics[0][0][0]
                         or abs(stub[0][0]-min(label[0][0] for label,_ in split))>12)):
        return None
    note = ''
    names = [text(g) for g in metrics]
    if len(header_lines)==2:
        title = header_lines[0]
        title_groups = {}
        for word in title:
            title_groups.setdefault(tuple(word[5:7]),[]).append(word)
        title_groups = sorted(title_groups.values(),key=lambda g:g[0][0])
        if (not stub and len(title_groups)==count+1
                and abs(title_groups[0][0][0]-min(label[0][0] for label,_ in split))<=12
                and title_groups[0][-1][2]+4<first_numeric):
            stub=title_groups.pop(0)
            title=[w for g in title_groups for w in g]
        if 1<len(title_groups)<count and count%len(title_groups)==0:
            width=count//len(title_groups)
            chunks=[names[n:n+width] for n in range(0,count,width)]
            if (all(chunk==chunks[0] for chunk in chunks) and all(
                    abs((g[0][0]+g[-1][2])/2-(centers[n*width]+centers[(n+1)*width-1])/2)<=3
                    for n,g in enumerate(title_groups))):
                names=[text(title_groups[n//width])+'\n'+name for n,name in enumerate(names)]
                title=[]
        if title and (len(title_groups)==count and all(
                aligned(g,n)
                and g[0][0]>=edges[n]-3 and g[-1][2]<=edges[n+1]+3
                for n,g in enumerate(title_groups))):
            names = [text(g)+'\n'+name for g,name in zip(title_groups,names)]
            title = []
        if title and (len({tuple(w[5:7]) for w in title})!=1 or len(text(title))>80
                or not re.search(r'[^\W\d_]',text(title))
                or any(b[0]-a[2]>max(10,a[3]-a[1]) for a,b in zip(title,title[1:]))
                or title[0][0]<metrics[0][0][0]-3 or title[-1][2]>metrics[-1][-1][2]+3
                or not centers[0]-3 <= (title[0][0]+title[-1][2])/2 <= centers[-1]+3):
            return None
        note = text(title)
    if len(set(names))!=count:
        return None
    prefix_names=[text(stub)]
    label_cells={}
    if two_stubs:
        second_starts=[]
        divider=(two_stubs[0][-1][2]+two_stubs[1][0][0])/2
        if any(w[0]<divider<w[2] for label,_ in split for w in label):
            lo,hi=two_stubs[0][-1][2],two_stubs[1][0][0]
            intervals=sorted((max(lo,w[0]),min(hi,w[2])) for label,_ in split for w in label if w[2]>lo and w[0]<hi)
            cursor=lo;gaps=[]
            for a,b in intervals:
                if a-cursor>=4:gaps.append((cursor,a))
                cursor=max(cursor,b)
            if hi-cursor>=4:gaps.append((cursor,hi))
            if len(gaps)!=1:return None
            divider=sum(gaps[0])/2
        if two_stubs[1][-1][2]+4>=min(values[0][0] for _,values in split):return None
        for row in data_rows:
            label=row[:-count]
            first=[w for w in label if w[2]<=divider];second=[w for w in label if w[0]>=divider]
            if (not first or len(first)+len(second)!=len(label)
                    or abs(first[0][0]-two_stubs[0][0][0])>12
                    or second and abs(second[0][0]-two_stubs[1][0][0])>12):return None
            if second and not re.search(r'[^\W\d_]',text(second)) and text(second) not in ('-','–','—'):return None
            if second:second_starts.append(second[0][0])
            label_cells[id(row)]=[text(first),text(second)]
        if (len(second_starts)<2 or max(second_starts)-min(second_starts)>3
                or abs(median(second_starts)-two_stubs[1][0][0])>3):return None
        if not any(re.search(r'[^\W\d_]',cells[1]) for cells in label_cells.values()):return None
        prefix_names=[text(g) for g in two_stubs]
    output = []
    for row in rows:
        box = [min(w[0] for w in row),min(w[1] for w in row),max(w[2] for w in row),max(w[3] for w in row)]
        cells = ([text(row),*['']*(count+len(prefix_names)-1)] if row in sections else
                 [*(label_cells[id(row)] if two_stubs else [text(row[:-count])]),*[str(w[4]) for w in row[-count:]]])
        output.append({'cells':cells,'page':item['page'],'bounds':normalize(box,page)})
    return {'idx':item['idx'],'page':item['page'],'caption':item['caption'],
            'header':[*prefix_names,*names],'header_note':note,
            'rows':output,'bounds':normalize(region,page),
            'warning':'原表开放边界、标签列或分节标题按原行保留，请对照原页。' if sections or two_stubs or open_edges else '',
            'extraction':'native_caption_below'}

"""Local development-batch census with reviewed labels/cells; no model or store writes."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import figure_catalogue
import m1_parse
import table_reader


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',default='test-results/cross-paper-batch3/after.json')
    args=parser.parse_args()
    gold=json.loads((ROOT/'tools/fixtures/cross_paper_batch1.json').read_text(encoding='utf-8'))
    records=[]
    for paper in gold['papers']:
        path=ROOT/'papers_audit'/paper['file']
        if not path.is_file():raise SystemExit('Missing optional local sample: '+paper['file'])
        digest=hashlib.sha256(path.read_bytes()).hexdigest()
        if digest!=paper['sha256']:raise SystemExit('Source version differs from reviewed PDF: '+paper['file'])
        paras=m1_parse.parse_pdf(str(path));parsed={'paras':paras}
        snapshot=json.dumps(parsed,ensure_ascii=False,sort_keys=True)
        items=figure_catalogue.catalogue(path,parsed)
        checks={'caption_labels_pages_exact':sorted((i['kind'],i['number'],i['page']) for i in items)==sorted(map(tuple,paper['captions']))}
        tables=[]
        for item in items:
            if item['kind']!='table':continue
            result=table_reader.read_table(path,parsed,item_id=item['id'])
            tables.append({'number':item['number'],'page':item['page'],'mode':result['mode'],'segments':result['segments']})
        for expected in paper['tables']:
            actual=next(t['segments'][0] for t in tables if t['number']==expected['number'])
            checks['table_'+expected['number']+'_header_and_cells_exact']=(
                actual['header']==expected['header'] and actual.get('header_note','')==expected['header_note']
                and [row['cells'] for row in actual['rows']]==expected['rows'])
        checks['input_parse_not_mutated']=snapshot==json.dumps(parsed,ensure_ascii=False,sort_keys=True)
        old=ROOT/'test-results/cross-paper-batch1'/(path.stem+'-parse.json')
        if old.exists():
            previous=json.loads(old.read_text(encoding='utf-8'))['paras']
            checks['pre_fix_text_page_kind_order_unchanged']=[(p['text'],p['page'],p['kind']) for p in previous]==[(p['text'],p['page'],p['kind']) for p in paras]
        checks['valid_bounds']=all(0<=r['bounds'][0]<r['bounds'][2]<=1 and 0<=r['bounds'][1]<r['bounds'][3]<=1 for i in items for r in i['regions'])
        with m1_parse.pymupdf.open(path) as doc:pages=len(doc)
        records.append({'file':paper['file'],'sha256':digest,'pages':pages,'paras':len(paras),'checks':checks,
                        'items':items,'tables':tables})
        print(paper['file'],len(items),'captions;',[(t['number'],sum(len(s['rows']) for s in t['segments'])) for t in tables])
    result={'scope':'Reviewed development batch, not held-out accuracy. Geometry checks are targeted, not all-page pixel gold.',
            'index_version':figure_catalogue.INDEX_VERSION,'papers':records,
            'implementation_sha256':{name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in
                ('figure_catalogue.py','m1_parse.py','table_below_caption.py','table_open_grid.py',
                 'table_aligned_composite.py','table_ruled_text.py','table_math_geometry.py',
                 'table_reader.py','web/figure-catalogue.js')},
            'passed':all(all(p['checks'].values()) for p in records)}
    out=ROOT/args.output;out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    raise SystemExit(0 if result['passed'] else 1)


if __name__=='__main__':main()

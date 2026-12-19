"""Offline expanded development regressions; no downloads, model calls or store writes."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import m1_parse
import figure_catalogue
import table_reader


def evaluate(paper):
    path=ROOT/paper['path']
    if hashlib.sha256(path.read_bytes()).hexdigest()!=paper['sha256']:
        raise ValueError('Reviewed source version changed: '+paper['path'])
    parsed={'paras':m1_parse.parse_pdf(str(path))};snapshot=json.dumps(parsed,sort_keys=True)
    items=figure_catalogue.catalogue(path,parsed)
    checks={'caption_page_snapshot':sorted((i['kind'],i['number'],i['page']) for i in items)==sorted(map(tuple,paper['captions'])),
            'paragraph_count':len(parsed['paras'])==paper['paras']}
    tables=[]
    for expected in paper['tables']:
        item=next(i for i in items if i['kind']=='table' and i['number']==expected['number'])
        segment=table_reader.read_table(path,parsed,item_id=item['id'])['segments'][0]
        checks['table_'+expected['number']+'_cells_and_headers']=(segment['header']==expected['header']
            and [row['cells'] for row in segment['rows']]==expected['rows'])
        tables.append(segment)
    if 'transformer' in path.name or path.name.startswith('attention'):
        one=next(i for i in items if i['kind']=='table' and i['number']=='1')
        checks['math_table1_body']=bool(one['regions']) and one['regions'][0]['bounds'][1]<.15 and one['regions'][0]['bounds'][3]>.23
    checks['parsed_input_unchanged']=snapshot==json.dumps(parsed,sort_keys=True)
    return {'file':paper['path'],'sha256':paper['sha256'],'pages':paper['pages'],'checks':checks,
            'captions':items,'reviewed_tables':tables,'passed':all(checks.values())}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',default='test-results/cross-paper-batch3/expanded-after.json')
    args=parser.parse_args()
    gold=json.loads((ROOT/'tools/fixtures/cross_paper_expanded.json').read_text(encoding='utf-8'))
    missing=[p['path'] for p in gold['papers'] if not (ROOT/p['path']).is_file()]
    if missing:raise SystemExit('Optional local sources missing: '+', '.join(missing))
    records=[]
    for paper in gold['papers']:
        record=evaluate(paper);records.append(record)
        print(paper['path'],len(record['captions']),'catalogue entries;',record['checks'],flush=True)
    result={'scope':gold['scope'],'papers':records,'passed':all(r['passed'] for r in records),
            'implementation_sha256':{name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in
                ('figure_catalogue.py','table_below_caption.py','table_open_grid.py','table_ruled_text.py','table_math_geometry.py','table_reader.py')}}
    out=ROOT/args.output;out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    raise SystemExit(0 if result['passed'] else 1)


if __name__=='__main__':main()

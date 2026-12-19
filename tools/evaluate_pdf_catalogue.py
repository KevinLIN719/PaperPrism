"""Run offline real-PDF caption/table smoke census and reviewed NBER regression with no store writes, model calls, or OCR."""
import argparse
import hashlib
from itertools import combinations
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import figure_catalogue
from figure_conflicts import Rect, conflict
import m1_parse
import table_reader


NBER_ROWS = [
    ['Chats','3,007,501','945,954','882,105','1,180,446'],
    ['Agents','5,179','3,523','1,341','1,636'],
    ['Number of Teams','133','111','80','81'],
    ['Share US Agents','.11','.15','.081','.072'],
    ['Distinct Locations','25','25','18','17'],
    ['Average Chats per Month','127','83','147','188'],
    ['Average Handle Time (Min)','41','43','43','35'],
    ['St. Average Handle Time (Min)','23','24','24','22'],
    ['Resolution Rate','.82','.78','.82','.84'],
    ['Resolutions Per Hour','2.1','1.7','2','2.5'],
    ['Customer Satisfaction (NPS)','79','78','80','80'],
]


def nber_regression(path, items):
    expected = ([('figure', str(n), 35+n) for n in range(1,18)]
                + [('table', str(n), 52+n) for n in range(1,5)]
                + [('figure', 'A.'+str(n), 57+n) for n in range(1,10)]
                + [('table', 'A.1', 67)])
    actual = [(item['kind'], item['number'], item['page']) for item in items]
    target = next((item for item in items if item['kind']=='table' and item['number']=='1'), None)
    table = table_reader.read_table(path, {'paras':[]}, item_id=target['id']) if target else {}
    gold = {'caption_labels_and_pages': actual == expected,
            'all_31_have_geometry': len(items)==31 and all(item['regions'] for item in items),
            'table1_header_exact': table.get('header') == ['Variable','All','Never Treated','Treated, Pre','Treated, Post'],
            'table1_55_cells_exact': [row['cells'] for row in table.get('rows',[])] == NBER_ROWS}
    appendix = next((item for item in items if item['kind']=='table' and item['number']=='A.1'),None)
    appendix_table = table_reader.read_table(path,{'paras':[]},item_id=appendix['id']) if appendix else {}
    gold['table_a1_wrapped_headers_exact'] = appendix_table.get('header') == [
        '', 'Point\nEstimate', 'Standard\nError', 'Lower Bound\n95% Confidence\nInterval',
        'Upper Bound\n95% Confidence\nInterval']
    gold['table_a1_25_cells_exact'] = [row['cells'] for row in appendix_table.get('rows',[])] == [
        ['TWFE-OLS','0.137','0.014','0.108','0.165'],
        ['Borusyak-Jaravel-Spiess','0.257','0.028','0.203','0.311'],
        ['Callaway-Sant\u2019Anna','0.239','0.025','0.189','0.289'],
        ['DeChaisemartin-D\u2019Haultfoeuille','0.116','0.021','0.075','0.156'],
        ['Sun-Abraham','0.237','0.037','0.165','0.308']]
    regression = next((item for item in items if item['kind']=='table' and item['number']=='4'),None)
    regression_table = table_reader.read_table(path,{'paras':[]},item_id=regression['id']) if regression else {}
    gold['table4_model_headers_exact'] = regression_table.get('header') == [
        'VARIABLES','(1)\nMean(Customer Sentiment)','(2)\nMean(Agent Sentiment)']
    gold['table4_27_cells_exact'] = [row['cells'] for row in regression_table.get('rows',[])] == [
        ['Post AI X Ever Treated','0.177***','0.0198***'],['','(0.0133)','(0.00315)'],
        ['Observations','21,218','21,218'],['R-squared','0.485','0.596'],
        ['Year Month FE','YES','YES'],['Location FE','YES','YES'],['Agent FE','YES','YES'],
        ['Agent Tenure FE','YES','YES'],['DV Mean','0.141','0.896']]
    tables = []
    for item in items:
        if item['kind'] != 'table':
            continue
        result = table_reader.read_table(path, {'paras':[]}, item_id=item['id'])
        tables.append({'label':item['label'],'page':item['page'],'rotation':item['rotation'],
                       'mode':result['mode'],'rows':sum(len(s['rows']) for s in result['segments']),
                       'warnings':[s['warning'] for s in result['segments'] if s['warning']]})
    sparse_gold = json.loads((ROOT/'tools/fixtures/nber_sparse_tables.json').read_text(encoding='utf-8'))
    for expected_table in sparse_gold['tables']:
        target = next((i for i in items if i['kind']=='table' and i['number']==expected_table['number']),None)
        result = table_reader.read_table(path,{'paras':[]},item_id=target['id']) if target else {}
        segment = result.get('segments',[{}])[0]
        prefix = 'table'+expected_table['number']
        gold[prefix+'_sparse_headers_exact'] = segment.get('header')==expected_table['header']
        gold[prefix+'_sparse_cells_exact'] = [r['cells'] for r in segment.get('rows',[])]==expected_table['rows']
        gold[prefix+'_blank_warning_and_no_auto_merge'] = bool(segment.get('warning')) and result.get('mode')=='separate'
    return {'reviewed_checks':gold, 'passed':all(gold.values()), 'tables':tables}


def overlapping_items(items):
    """Flag each pair once per physical page, considering every candidate region."""
    pages = {}
    for item in items:
        for region in item['regions']:
            groups = pages.setdefault(region['page'], {})
            groups.setdefault(item['id'], []).append(Rect(region['bounds']))
    return [
        {'page': page, 'ids': [first, second]}
        for page, groups in pages.items()
        for (first, a), (second, b) in combinations(groups.items(), 2)
        if any(conflict(x, y) for x in a for y in b)
    ]


def evaluate(paths):
    seen, papers = set(), []
    for path in paths:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest in seen:
            continue
        seen.add(digest)
        started = time.perf_counter()
        entry = {'path':path.relative_to(ROOT).as_posix(),'sha256':digest,'gold_status':'unreviewed_smoke'}
        try:
            with m1_parse.pymupdf.open(path) as doc:
                entry['pages'] = len(doc)
                entry['pages_without_native_text'] = [p.number+1 for p in doc if not p.get_text().strip()]
                entry['page_rotation_flags'] = [p.number+1 for p in doc if p.rotation]
            items = figure_catalogue.catalogue(path, {'paras':[]})
            entry.update(captions=len(items), located=sum(bool(i['regions']) for i in items),
                         caption_only=sum(not i['regions'] for i in items),
                         sideways_captions=sum(bool(i['rotation']) for i in items),
                         invalid_bounds=sum(not(0<=r['bounds'][0]<r['bounds'][2]<=1 and
                                                0<=r['bounds'][1]<r['bounds'][3]<=1)
                                            for i in items for r in i['regions']),
                         overlapping_items=overlapping_items(items), items=items)
            if path.name == 'c4_nber_w31161.pdf':
                entry['gold_status'] = 'reviewed_caption_labels_pages_and_table1_cells'
                entry['regression'] = nber_regression(path, items)
        except Exception as error:
            entry['error'] = f'{type(error).__name__}: {error}'
        entry['seconds'] = round(time.perf_counter()-started,3)
        papers.append(entry)
        print(f"{entry['path']}: {entry.get('captions','ERROR')} captions, {entry['seconds']}s", flush=True)
    return {'index_version':figure_catalogue.INDEX_VERSION,
            'implementation_sha256':hashlib.sha256((ROOT/'figure_catalogue.py').read_bytes()).hexdigest(),
            'table_implementation_sha256':{name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest()
                                           for name in sorted(p.name for p in ROOT.glob('table_*.py'))},
            'scope':'Native-only discovery smoke census. Counts/located are not recall/geometry accuracy. No held-out gold accuracy claim.',
            'summary':{'papers':len(papers),'pages':sum(p.get('pages',0) for p in papers),
                       'captions':sum(p.get('captions',0) for p in papers),
                       'located':sum(p.get('located',0) for p in papers),
                       'caption_only':sum(p.get('caption_only',0) for p in papers),
                       'overlapping_pairs':sum(len(p.get('overlapping_items',[])) for p in papers),
                       'errors':sum('error' in p for p in papers),
                       'invalid_bounds':sum(p.get('invalid_bounds',0) for p in papers)},
            'papers':papers}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output')
    parser.add_argument('--nber-only',action='store_true',help='Run the focused NBER regression without the full discovery corpus.')
    args = parser.parse_args()
    paths = sorted((ROOT/'papers_audit').glob('*.pdf'))
    paths += [ROOT/p for p in ('papers/imported/c4_nber_w31161.pdf',
                              'papers/ScalingOnlineExploration_2610.22496.pdf') if (ROOT/p).exists()]
    if args.nber_only:
        paths = [path for path in paths if path.name == 'c4_nber_w31161.pdf']
    if not paths:
        raise SystemExit('No local corpus; populate papers_audit with real PDFs first.')
    report = evaluate(paths)
    out = ROOT/(args.output or ('test-results/pdf-catalogue/nber-wrapped-header.json' if args.nber_only
                               else 'test-results/pdf-catalogue/report.json'))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report['summary']))
    raise SystemExit(int(bool(report['summary']['errors'] or report['summary']['invalid_bounds'] or
                              any(not p['regression']['passed'] for p in report['papers'] if 'regression' in p))))


if __name__ == '__main__':
    main()

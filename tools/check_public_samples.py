"""Offline checks using only the four PDF samples tracked in the repository."""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/'tools'))
import m1_parse
import figure_catalogue
from evaluate_pdf_catalogue import nber_regression


def main():
    baseline = json.loads((ROOT/'tools/public_parse_baseline.json').read_text(encoding='utf-8'))
    for name,expected in baseline['papers'].items():
        path = ROOT/name
        paras = m1_parse.parse_pdf(str(path))
        actual = {
            'paras':len(paras),
            'body_chars':sum(len(p['text']) for p in paras if p['kind']=='body'),
            'text_sha256':hashlib.sha256(json.dumps([p['text'] for p in paras],ensure_ascii=False,separators=(',',':')).encode()).hexdigest()}
        if actual != expected:
            raise SystemExit(f'FAIL {name}: {actual} != {expected}')
        print(f'PASS {name}: {len(paras)} paragraphs and exact text digest')
    path = ROOT/'demo_papers/c4_nber_w31161.pdf'
    result = nber_regression(path,figure_catalogue.catalogue(path,{'paras':[]}))
    if not result['passed']:
        raise SystemExit('FAIL NBER gold: '+json.dumps(result['reviewed_checks']))
    print('PASS NBER gold:',len(result['reviewed_checks']),'checks')
    print('No local store, model configuration, network or paid model calls used.')


if __name__=='__main__':
    main()

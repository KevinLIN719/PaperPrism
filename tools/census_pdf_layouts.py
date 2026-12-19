"""Bounded offline layout census; observed candidates, never a recall benchmark."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import m1_parse
import figure_catalogue

SAMPLES=['c1_pmlr_clip.pdf','c1_jmlr.pdf','c2_aps_ligo.pdf','c2_nature_alphafold.pdf',
         'c3_plos_cb.pdf','c3_plos_one.pdf','c5_opt.pdf','c6_two_in_one_acl.pdf',
         'c7_scan_bstj.pdf','c8_arxiv_cjk.pdf','c8_crad_202330746.pdf','c9_arxiv_gan.pdf']


def census(path):
    result={'file':path.name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'pages':[]}
    with m1_parse.pymupdf.open(path) as doc:
        result['total_pages']=len(doc)
        selected=sorted(set(range(min(6,len(doc))))|set(range(max(0,len(doc)-2),len(doc))))
        for n in selected:
            page=doc[n];record={'page':n+1,'text_chars':len(page.get_text().strip()),'candidates':[]}
            try:
                captions=figure_catalogue.native_captions(page)
                graphics=m1_parse._absorb_labels(page,m1_parse._figure_regions_grid(page)) if captions else []
                for cap in captions:
                    if cap['rotation']:
                        record['candidates'].append({'kind':figure_catalogue.caption_key(cap['text'])[0],'rotation':cap['rotation'],'geometry':'rotation_not_evaluated'})
                        continue
                    boxes=figure_catalogue.native_regions(page,cap,captions,graphics)
                    kind,number=figure_catalogue.caption_key(cap['text'])
                    record['candidates'].append({'kind':kind,'number':number,'geometry_present':bool(boxes),
                        'bounds':[figure_catalogue.normalized(box,page) for box in boxes]})
                record['low_native_text']=record['text_chars']<40
            except (ValueError,RuntimeError,TypeError,AttributeError,IndexError) as exc:
                record['error']=type(exc).__name__
            result['pages'].append(record)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',default='test-results/layout-census-batch1/report.json')
    args=parser.parse_args();out=ROOT/args.output;out.parent.mkdir(parents=True,exist_ok=True)
    report={'scope':'Twelve stratified local PDFs; first six and last two physical pages only. Observed candidates are not ground truth, recall, boundary accuracy or successful cell extraction.',
            'index_version':figure_catalogue.INDEX_VERSION,'papers':[],'missing':[]}
    for name in SAMPLES:
        path=ROOT/'papers_audit'/name
        if not path.exists():report['missing'].append(name);continue
        try:paper=census(path)
        except (ValueError,RuntimeError,TypeError) as exc:paper={'file':name,'error':type(exc).__name__,'pages':[]}
        report['papers'].append(paper)
        out.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print(name,len(paper['pages']),'sampled pages;',sum(len(p.get('candidates',[])) for p in paper['pages']),'candidates',flush=True)


if __name__=='__main__':main()

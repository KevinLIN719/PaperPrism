"""Build v2 offline discussions from public-only seeds using the live discussion engine.

Default is reproducible offline packaging. --refresh-models explicitly regenerates
three turns per public paper through the configured text and vision subscriptions.
No application store, user notes, model settings or credentials are exported.
"""
import argparse
import base64
import json
from pathlib import Path
import sys
import threading
import hashlib
import re

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import discussion
import m1_parse

SOURCES = ROOT / 'tools/demo/sources'
GENERATED = ROOT / 'tools/demo/discussions'


def load_seed(path):
    seed = json.loads(path.read_text(encoding='utf-8'))
    allowed = {'id','field','title','file','parse','summary','annots','idx','question','explanation','image_region','pdf_sha256'}
    if set(seed) - allowed or path.stem != seed['id'] or not re.fullmatch(r'[a-f0-9]{12}', seed['id']):
        raise ValueError('Invalid public seed schema or identity')
    if '/' in seed['file'] or '\\' in seed['file']:
        raise ValueError('Public PDF must be a bare filename')
    sample = (ROOT / 'demo_papers' / seed['file']).resolve()
    if not sample.is_relative_to(ROOT / 'demo_papers') or hashlib.sha256(sample.read_bytes()).hexdigest() != seed['pdf_sha256']:
        raise ValueError('Public PDF content changed: ' + seed['file'])
    return seed


def caption_bounds(parsed, page):
    caption = next(p for p in parsed['paras'] if p['page'] == page and p['kind'] == 'caption')
    regions = [r['bbox'] for r in caption.get('figure_rects', caption.get('rects', [])) if int(r['page']) == page]
    if not any(box[3] - box[1] > 40 for box in regions):
        raise ValueError('The demo figure needs a verified graphical region')
    width, height = parsed['page_sizes'][str(page)]
    box = [min(r[0] for r in regions), min(r[1] for r in regions), max(r[2] for r in regions), max(r[3] for r in regions)]
    return [max(0, box[0]-2)/width, max(0, box[1]-2)/height, min(width, box[2]+2)/width, min(height, box[3]+2)/height]


def image_for(seed):
    region = seed['image_region']
    with m1_parse.pymupdf.open(ROOT / 'demo_papers' / seed['file']) as doc:
        if type(region['page']) is not int or not 1 <= region['page'] <= len(doc):
            raise ValueError('Invalid public sample page')
        page = doc[region['page']-1]
        bounds = region['bounds']
        if (len(bounds) != 4 or not all(type(v) in (int, float) and 0 <= v <= 1 for v in bounds)
                or bounds[2] <= bounds[0] or bounds[3] <= bounds[1]):
            raise ValueError('Invalid public sample image bounds')
        clip = m1_parse.pymupdf.Rect([v * (page.rect.width if i % 2 == 0 else page.rect.height) for i, v in enumerate(bounds)])
        pix = page.get_pixmap(matrix=m1_parse.pymupdf.Matrix(1.5, 1.5), clip=clip, alpha=False)
        url = 'data:image/png;base64,' + base64.b64encode(pix.tobytes('png')).decode()
    return discussion.validate_images([{'url': url, 'label': f"Public sample page {region['page']}", **region}])


def generate(seed):
    GENERATED.mkdir(exist_ok=True)
    target = GENERATED / (seed['id'] + '.json')
    session = {'id': 'demo-' + seed['id'], 'title': seed['title'], 'messages': []}
    questions = [seed['question'], '请进一步解释你刚才回答中的关键机制，并指出原文证据和适用边界。',
                 '请结合这张图解释它与前面讨论的关系，区分图中可见信息和推测。']
    for index, question in enumerate(questions):
        print(seed['id'], f'turn {index+1}/3', flush=True)
        record = discussion.answer(seed['parse'], question, seed['idx'], session['messages'],
                                   lambda **event: None, threading.Event(), images=image_for(seed) if index == 2 else [])
        record.update(discussion_id=session['id'], discussion_title=session['title'])
        session['messages'].append(record)
    # Publish only after all turns succeed; a failed build preserves the last demo.
    temporary = target.with_suffix('.tmp')
    temporary.write_text(json.dumps({'version': 2, 'session': session}, ensure_ascii=False), encoding='utf-8')
    temporary.replace(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--refresh-models', action='store_true')
    args = parser.parse_args()
    if args.refresh_models:
        for source in sorted(SOURCES.glob('*.json')):
            generate(load_seed(source))
    from package_browser_demo import package
    package()


if __name__ == '__main__':
    main()

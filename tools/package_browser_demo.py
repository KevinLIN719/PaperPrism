"""Package the original reader unchanged in style, with a browser-local API adapter."""
from pathlib import Path
import shutil
import json
import re

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'browser-demo' / 'dist'


def package():
    from build_browser_demo import SOURCES, GENERATED, load_seed
    # Build the new payload from an allowlisted public seed, never from app store.
    payloads = []
    known_pdfs = set()
    for source in sorted(SOURCES.glob('*.json')):
        data = load_seed(source)
        known_pdfs.add(data['file'])
        if not (GENERATED / source.name).exists():
            continue  # Never fill missing new results with the retired answers.
        generated = json.loads((GENERATED / source.name).read_text(encoding='utf-8'))
        if generated.get('version') != 2 or len(generated['session']['messages']) != 3:
            raise ValueError('Missing v2 generated discussion: ' + source.name)
        data.update(version=2, discussion=generated['session'])
        payloads.append(data)
    if not payloads:
        raise ValueError('No completed v2 public discussions; generate them explicitly first')
    # Explicitly scoped stale generated files only; never remove public PDFs.
    OUT.mkdir(parents=True, exist_ok=True)
    reader = (ROOT / 'web/reader.html').read_text(encoding='utf-8')
    live = {name for name in re.findall(r'(?:src|href)="/([^"/]+\.(?:js|css))"', reader)}
    for path in OUT.iterdir():
        if path.is_file() and ((path.suffix == '.json') or (path.suffix == '.png') or (path.suffix in ('.js', '.css') and path.name not in live)):
            path.unlink()
        elif path.is_file() and path.name in known_pdfs and path.name not in {d['file'] for d in payloads}:
            path.unlink()  # Retired bundle copy only, not demo_papers originals.
    catalog = []
    for data in payloads:
        shutil.copy2(ROOT / 'demo_papers' / data['file'], OUT / data['file'])
        (OUT / (data['id']+'.json')).write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
        catalog.append({k:data[k] for k in ('id','field','title')})
        catalog[-1]['kb'] = round((OUT / data['file']).stat().st_size / 1024)
    (OUT / 'catalog.json').write_text(json.dumps(catalog,ensure_ascii=False),encoding='utf-8')
    for name in ('demo-adapter.js','demo-controls.js'):
        shutil.copy2(ROOT / 'tools/demo' / name, OUT / name)
    for source in (ROOT / 'web').iterdir():
        if source.is_dir():
            shutil.copytree(source, OUT / source.name, dirs_exist_ok=True)
        elif source.suffix in ('.css', '.js') and source.name in live:
            text = source.read_text(encoding='utf-8').replace("'/assets/", "'./assets/").replace('"/assets/', '"./assets/')
            (OUT / source.name).write_text(text, encoding='utf-8')
    html = re.sub(r'<a\b[^>]*href="/study.html"[^>]*>.*?</a>', '', reader)
    html = html.replace('src="/', 'src="./').replace('href="/', 'href="./')
    html = html.replace('"/vendor/', '"./vendor/').replace('"/pdf/" + pdfRel', '"./" + encodeURIComponent(window.demoCurrent.file)')
    html, count = re.subn(r'  const pdfTarget = .*?;\n', '  const pdfTarget = new URL("./" + encodeURIComponent(window.demoCurrent.file), document.baseURI).href;\n', html, flags=re.S)
    if count != 1:
        raise ValueError('Reader PDF target changed; update static adapter')
    html = html.replace('<title>', '<title>浏览器体验版 · ')
    html = html.replace('</head>', '<script src="./demo-adapter.js"></script></head>')
    html = html.replace('if (annoLeft) pending.set', 'if (false && annoLeft) pending.set')
    html = html.replace('  if (state.summary) maybeZhihu();', '  // Skip external Zhihu requests in the static demo.')
    html = html.replace('  loadList();\n  bindDrop();\n  initDemo();', '  loadList().then(run);\n  initDemo();')
    html = html.replace('</body>', '<script src="./demo-controls.js"></script></body>')
    html = html.replace('点击解读后，选区截图与相关正文会发送给配置的视觉模型。解读记录保存到本地书库，仅保留选区坐标与文字，不保存截图。', '浏览器体验版已锁定实时图表解读。下方预生成记录可展开查看，并回到原文选区核对；不会发送截图或调用模型。')
    html = '\n'.join(line.rstrip() for line in html.splitlines()) + '\n'
    (OUT / 'index.html').write_text(html, encoding='utf-8')
    print('Packaged original reader with static adapter')


if __name__ == '__main__':
    package()

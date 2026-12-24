"""Build the B style preview from the complete offline reader and cached demo."""
from pathlib import Path
import shutil

from package_browser_demo import package


ROOT = Path(__file__).resolve().parents[1]
PREVIEW = ROOT / 'docs' / 'frontend-style-preview'


def main():
    package()
    demo = ROOT / 'browser-demo' / 'dist'
    target = PREVIEW / 'reader-minimal'
    target.mkdir(parents=True, exist_ok=True)
    current = {path.name for path in demo.iterdir() if path.is_file()}
    for path in target.iterdir():
        if path.is_file() and path.suffix in ('.js', '.css', '.json', '.png', '.pdf') and path.name not in current:
            path.unlink()
    for directory in ('assets', 'vendor'):
        shutil.copytree(demo / directory, target / directory, dirs_exist_ok=True)
    for source in demo.iterdir():
        if source.is_file() and source.suffix in ('.js', '.css', '.json', '.pdf', '.png'):
            shutil.copy2(source, target / source.name)
    html = (demo / 'index.html').read_text(encoding='utf-8')
    html = html.replace('<head>', '<head>\n<base href="./reader-minimal/">')
    html = html.replace('workerSrc = "./vendor/pdf.worker.min.js";',
                        'workerSrc = new URL("./vendor/pdf.worker.min.js", document.baseURI).href;')
    html = html.replace('renderPdf("./" + encodeURIComponent(window.demoCurrent.file),',
                        'renderPdf(new URL("./" + encodeURIComponent(window.demoCurrent.file), document.baseURI).href,')
    html = html.replace('<div id="bar">', '<div id="bar"><a class="style-preview-back" href="../index.html">风格对比</a>')
    (PREVIEW / 'minimal.html').write_text(html, encoding='utf-8')
    print('Built complete B reader preview with original modules')


if __name__ == '__main__':
    main()

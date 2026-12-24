"""Validate static HTML resources and ensure demo caches contain only public samples."""
import hashlib
import json
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit, unquote

ROOT = Path(__file__).resolve().parents[1]


class References(HTMLParser):
    def __init__(self):
        super().__init__()
        self.base = None
        self.links = []
    def handle_starttag(self,tag,attrs):
        attrs = dict(attrs)
        if tag=='base':
            self.base = attrs.get('href')
        else:
            self.links.extend(attrs[k] for k in ('src','href') if attrs.get(k))


def main():
    count = 0
    for directory in ('browser-demo/dist','docs/frontend-style-preview'):
        for path in (ROOT/directory).rglob('*.html'):
            parser = References()
            parser.feed(path.read_text(encoding='utf-8'))
            page = 'https://local.invalid/'+path.relative_to(ROOT).as_posix()
            base = urljoin(page,parser.base) if parser.base else page
            for link in parser.links:
                if link.startswith('#'):
                    continue
                target = urlsplit(urljoin(base,link))
                if target.scheme in ('data','mailto','tel') or target.netloc!='local.invalid':
                    continue
                resource = (ROOT/unquote(target.path.lstrip('/'))).resolve()
                if not resource.is_relative_to(ROOT) or not resource.exists():
                    raise SystemExit(f'Missing resource: {path.relative_to(ROOT)} -> {link}')
                count += 1
    for directory in ('browser-demo/dist','docs/frontend-style-preview/reader-minimal'):
        base = ROOT/directory
        entries = json.loads((base/'catalog.json').read_text(encoding='utf-8'))
        for entry in entries:
            data = json.loads((base/(entry['id']+'.json')).read_text(encoding='utf-8'))
            if any(key in data for key in ('notes','bookmarks','settings','key','asks')):
                raise SystemExit('Personal data key in static cache: '+entry['id'])
            if data.get('version') != 2 or any(key in data for key in ('ask', 'figure')):
                raise SystemExit('Legacy demo payload: ' + entry['id'])
            messages = data['discussion']['messages']
            if len(messages) != 3 or not any(message.get('images') for message in messages):
                raise SystemExit('Missing v2 multimodal conversation: ' + entry['id'])
            sample = ROOT/'demo_papers'/data['file']
            bundled = base/data['file']
            if not sample.is_file() or hashlib.sha256(sample.read_bytes()).digest()!=hashlib.sha256(bundled.read_bytes()).digest():
                raise SystemExit('Bundled PDF is not an unchanged public sample: '+data['file'])
    print(f'PASS static resources: {count}; both demo bundles use unchanged public sample PDFs')


if __name__=='__main__':
    main()

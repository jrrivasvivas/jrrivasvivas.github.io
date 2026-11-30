#!/usr/bin/env python3
"""Offline checks for the portfolio's public discovery metadata and links."""
import json
import re
import sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse

ROOT = Path(__file__).resolve().parent.parent
BASE = 'https://joseroberto.net'
PAGES = {'/': 'index.html', '/projects/': 'projects/index.html', **{f'/projects/{s}.html': f'projects/{s}.html' for s in ('network-analytics', 'infrastructure-observability', 'applied-ml')}}
errors = []
def check(condition, message):
    if not condition:
        errors.append(message)

class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.canonicals, self.ids, self.refs, self.jsonld, self.text = [], [], [], [], []
        self.in_json = False
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get('id'): self.ids.append(a['id'])
        if tag == 'link' and 'canonical' in a.get('rel', '').lower().split(): self.canonicals.append(a.get('href'))
        if tag == 'script' and a.get('type') == 'application/ld+json': self.in_json = True; self.jsonld.append('')
        for key in ('href', 'src'):
            if a.get(key): self.refs.append(a[key])
    def handle_endtag(self, tag):
        if tag == 'script': self.in_json = False
    def handle_data(self, data):
        if self.in_json: self.jsonld[-1] += data
        else: self.text.append(data)

parsed = {}
for path, filename in PAGES.items():
    page = Page(); page.feed((ROOT / filename).read_text()); parsed[path] = page
    check(page.canonicals == [BASE + path], f'{filename}: canonical must be unique and correct')
    check(len(page.ids) == len(set(page.ids)), f'{filename}: duplicate ID')
    check(len(page.jsonld) == 1, f'{filename}: expected one JSON-LD block')
    for block in page.jsonld:
        try:
            doc = json.loads(block)
            check(doc.get('@context') == 'https://schema.org' and bool(doc.get('@graph')), f'{filename}: invalid JSON-LD structure')
        except (ValueError, AttributeError) as exc: errors.append(f'{filename}: invalid JSON-LD: {exc}')
    check(not re.search(r'<meta\s+[^>]*name=["\']robots["\'][^>]*content=["\'][^"\']*noindex', (ROOT / filename).read_text(), re.I), f'{filename}: noindex')
for path, page in parsed.items():
    for ref in page.refs:
        u = urlparse(urljoin(BASE + path, ref))
        if u.scheme not in ('http', 'https') or u.netloc != 'joseroberto.net': continue
        target = unquote(u.path)
        if target in parsed:
            if u.fragment: check(unquote(u.fragment) in parsed[target].ids, f'{path}: broken anchor {ref}')
        elif target == '/index.html':
            if u.fragment: check(unquote(u.fragment) in parsed['/'].ids, f'{path}: broken anchor {ref}')
        else:
            file = (ROOT / target.lstrip('/')).resolve()
            check(file.is_relative_to(ROOT) and file.is_file(), f'{path}: missing resource {ref}')
try:
    root = ET.parse(ROOT / 'sitemap.xml').getroot()
    locs = [x.text for x in root.findall('{http://www.sitemaps.org/schemas/sitemap/0.9}url/{http://www.sitemaps.org/schemas/sitemap/0.9}loc')]
    check(len(locs) == len(set(locs)) and set(locs) == {BASE + x for x in PAGES}, 'sitemap: URLs do not match canonical pages')
except ET.ParseError as exc: errors.append(f'sitemap: {exc}')
try:
    profile = json.loads((ROOT / 'data/profile.json').read_text())
    catalog = json.loads((ROOT / 'data/projects.json').read_text())
    check(profile['schema_version'] == '1.0' and profile['url'] == BASE + '/' and profile['name'] in ' '.join(parsed['/'].text), 'profile: invalid or inconsistent')
    projects = catalog['projects']; check(catalog['schema_version'] == '1.0' and len(projects) == 3, 'catalog: invalid version/count')
    check(len({x['id'] for x in projects}) == len(projects), 'catalog: duplicate IDs')
    check({x['url'] for x in projects} == {BASE + x for x in PAGES if x.endswith('.html')}, 'catalog: project URLs mismatch')
    for x in projects:
        page = parsed[urlparse(x['url']).path]; visible = ' '.join(' '.join(page.text).split())
        for key in ('title', 'summary', 'status'):
            check(isinstance(x[key], str) and x[key] in visible, f"{x['id']}: {key} differs from visible content")
        check(isinstance(x['technologies'], list) and all(t in visible for t in x['technologies']), f"{x['id']}: technologies differ from visible content")
except (ValueError, KeyError, TypeError) as exc: errors.append(f'data: {exc}')
robots = (ROOT / 'robots.txt').read_text()
check('Sitemap: '+BASE+'/sitemap.xml' in robots and not re.search(r'^\s*Disallow:\s*/', robots, re.M | re.I), 'robots: unexpected policy or sitemap')
if errors:
    print('\n'.join('FAIL: '+e for e in errors)); sys.exit(1)
print(f'PASS: {len(PAGES)} pages, canonical URLs, JSON-LD, local links/anchors, sitemap, robots, profile and {len(projects)} catalog entries')

"""Deterministic retrieval smoke tests over static HTML; no JS or network required.

These exercises check that a simple extractor can find source-backed answers;
they do not emulate a search engine or guarantee indexing or AI citations.
"""
import json
import re
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = 'https://joseroberto.net'
VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'param', 'source', 'track', 'wbr'}
STOP = {'a', 'an', 'and', 'are', 'as', 'at', 'by', 'can', 'do', 'for', 'how', 'in', 'is', 'of', 'on', 'or', 'the', 'to', 'what', 'which', 'with', 'you'}

class VisibleMain(HTMLParser):
    """Extract text from main, excluding script, style, navigation, and hidden content."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.in_main = False
        self.skip = 0
        self.parts = []
        self.ids = set()
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'main': self.in_main = True
        if not self.in_main: return
        if self.skip:
            if tag not in VOID: self.skip += 1
            return
        if tag in ('script', 'style', 'nav', 'template') or 'hidden' in attrs or attrs.get('aria-hidden') == 'true':
            if tag not in VOID: self.skip = 1
            return
        if attrs.get('id'): self.ids.add(attrs['id'])
    def handle_endtag(self, tag):
        if not self.in_main: return
        if self.skip:
            self.skip -= 1
            return
        if tag == 'main': self.in_main = False
    def handle_data(self, text):
        if self.in_main and not self.skip: self.parts.append(text)
    def text(self): return ' '.join(' '.join(self.parts).split())

class LinkedData(HTMLParser):
    def __init__(self):
        super().__init__(); self.collect = False; self.blocks = []
    def handle_starttag(self, tag, attrs):
        if tag == 'script' and dict(attrs).get('type') == 'application/ld+json':
            self.collect = True; self.blocks.append('')
    def handle_endtag(self, tag):
        if tag == 'script': self.collect = False
    def handle_data(self, text):
        if self.collect: self.blocks[-1] += text

def graph_for(path):
    parser = LinkedData(); parser.feed(path.read_text(encoding='utf-8'))
    if len(parser.blocks) != 1: raise ValueError('Expected one JSON-LD block')
    document = json.loads(parser.blocks[0])
    if document.get('@context') != 'https://schema.org': raise ValueError('Unexpected JSON-LD context')
    return document['@graph']

def by_type(graph, kind):
    return next(item for item in graph if item.get('@type') == kind)

def terms(text): return {x for x in re.findall(r'[a-z0-9]+', text.lower()) if x not in STOP}
def parse_html(raw):
    parser = VisibleMain(); parser.feed(raw); return parser

def project_documents():
    projects = json.loads((ROOT / 'data/projects.json').read_text())['projects']
    docs = []
    for project in projects:
        path = ROOT / 'projects' / (project['id'] + '.html')
        parsed = parse_html(path.read_text(encoding='utf-8'))
        docs.append((project, parsed))
    return docs

def retrieve(query, docs):
    """Rank project pages by distinct query terms in their extracted main text."""
    query_terms = terms(query)
    ranked = sorted(((len(query_terms & terms(doc.text())), project['id']) for project, doc in docs), reverse=True)
    return ranked

class RetrievalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.docs = project_documents()
    def test_three_concrete_questions_retrieve_correct_case(self):
        questions = [
            ('Which network alarms should an analyst investigate together?', 'network-analytics'),
            ('What can service logs tell you when access fails?', 'infrastructure-observability'),
            ('How do you evaluate a model against a baseline?', 'applied-ml'),
        ]
        for question, expected in questions:
            with self.subTest(question=question):
                ranked = retrieve(question, self.docs)
                self.assertEqual(ranked[0][1], expected)
                self.assertGreater(ranked[0][0], ranked[1][0], 'query must distinguish the source')
    def test_answers_include_status_scope_limitations_and_citable_anchor(self):
        for project, page in self.docs:
            with self.subTest(project=project['id']):
                text = page.text()
                self.assertIn(project['title'], text)
                self.assertIn(project['status'], text)
                self.assertIn(project['methodology'], text)
                self.assertIn(project['contribution'], text)
                for limit in project['limitations']: self.assertIn(limit, text)
                self.assertIn('not independently verified', text.lower())
                self.assertIn('verification-scope', page.ids)
                self.assertTrue(project['url'].startswith(BASE + '/projects/'))
                self.assertEqual(project['results'], [])
    def test_home_identity_is_recoverable_without_javascript(self):
        raw = (ROOT / 'index.html').read_text(encoding='utf-8')
        page = parse_html(raw)
        profile = json.loads((ROOT / 'data/profile.json').read_text(encoding='utf-8'))
        self.assertIn(profile['name'], page.text())
        self.assertIn(profile['summary'], page.text())
        self.assertIn('main', page.ids)
    def test_linked_data_references_match_visible_catalog(self):
        profile = json.loads((ROOT / 'data/profile.json').read_text(encoding='utf-8'))
        home = graph_for(ROOT / 'index.html')
        person = by_type(home, 'Person')
        self.assertEqual((person['name'], person['jobTitle'], person['url'], person['sameAs']),
                         (profile['name'], profile['title'], profile['url'], profile['profiles']))
        webpage = by_type(home, 'ProfilePage')
        self.assertEqual(webpage['mainEntity']['@id'], person['@id'])
        self.assertEqual(webpage['isPartOf']['@id'], by_type(home, 'WebSite')['@id'])
        collection = by_type(graph_for(ROOT / 'projects/index.html'), 'CollectionPage')
        entries = collection['mainEntity']['itemListElement']
        self.assertEqual([(e['position'], e['name'], e['url']) for e in entries],
                         [(i, p['title'], p['url']) for i, (p, _) in enumerate(self.docs, 1)])
        for project, _ in self.docs:
            with self.subTest(project=project['id']):
                graph = graph_for(ROOT / 'projects' / (project['id'] + '.html'))
                work = by_type(graph, 'CreativeWork')
                self.assertEqual((work['name'], work['url'], work['description']),
                                 (project['title'], project['url'], project['summary']))
                self.assertEqual(work['author']['@id'], person['@id'])
                crumbs = by_type(graph, 'BreadcrumbList')['itemListElement']
                self.assertEqual([(e['position'], e['item']) for e in crumbs],
                                 [(1, BASE + '/'), (2, BASE + '/projects/'), (3, project['url'])])
    def test_llms_navigation_agrees_with_catalog(self):
        llms = (ROOT / 'llms.txt').read_text(encoding='utf-8')
        for project, _ in self.docs:
            with self.subTest(project=project['id']):
                line = next(line for line in llms.splitlines() if project['url'] in line)
                for key in ('title', 'status', 'summary'): self.assertIn(project[key], line)
    def test_scripts_navigation_and_hidden_content_cannot_satisfy_retrieval(self):
        page = parse_html('<main><nav>navigation-only</nav><script>script-only</script><div hidden>hidden-only</div><img hidden><p>visible answer</p></main>')
        self.assertEqual(page.text(), 'visible answer')
        self.assertNotIn('script', terms(page.text()))
    def test_losing_source_text_makes_question_unanswerable(self):
        question = 'Which network alarms should an analyst investigate together?'
        project, page = next((p, d) for p, d in self.docs if p['id'] == 'network-analytics')
        self.assertIn(project['business_question'], page.text())
        removed = parse_html('<main><h1>Network Fault Analytics</h1></main>')
        self.assertNotIn(project['business_question'], removed.text())
        self.assertLess(len(terms(question) & terms(removed.text())), len(terms(question) & terms(page.text())))

if __name__ == '__main__': unittest.main()

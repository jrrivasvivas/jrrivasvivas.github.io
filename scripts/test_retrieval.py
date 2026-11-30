"""Deterministic retrieval smoke tests over static HTML; no JS or network required.

These exercises check that a simple extractor can find source-backed answers;
they do not emulate a search engine or guarantee indexing or AI citations.
"""
import json
import re
import unittest
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urldefrag, urljoin

ROOT = Path(__file__).resolve().parent.parent
BASE = 'https://joseroberto.net'
VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'param', 'source', 'track', 'wbr'}
# Reviewed, verbatim source excerpts from the specific evidence targets.
# These constrain citation scope; they are not semantic-entailment judgments.
EVIDENCE_EXCERPTS = {
    'network-analytics': 'Use synthetic events with a timestamp, site identifier, and alarm category.',
    'infrastructure-observability': 'Linux/Ubuntu, LXD, WireGuard, segmentation, and logging support experiments in service isolation, access, and troubleshooting.',
    'applied-ml': 'Frame a bounded task, prepare a suitable dataset, and separate training, validation, and test partitions.',
}
STOP = {'a', 'an', 'and', 'are', 'as', 'at', 'by', 'can', 'do', 'for', 'how', 'in', 'is', 'of', 'on', 'or', 'the', 'to', 'what', 'which', 'with', 'you'}

class VisibleMain(HTMLParser):
    """Extract source text and fragment contents without JS or computed CSS.

    This is a conservative source parser, not a full HTML5 browser renderer.
    """
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.in_main = False
        self.stack = []
        self.parts = []
        self.ids = set()
        self.id_counts = {}
        self.fragments = {}
        self.evidence_links = {}
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'main' and not self.in_main: self.in_main = True
        if not self.in_main: return
        parent_hidden = bool(self.stack and self.stack[-1][1])
        hidden = parent_hidden or tag in ('script', 'style', 'nav', 'template') or 'hidden' in attrs or attrs.get('aria-hidden', '').lower() == 'true'
        element_id = attrs.get('id') if not hidden else None
        if element_id:
            self.ids.add(element_id)
            self.id_counts[element_id] = self.id_counts.get(element_id, 0) + 1
            self.fragments.setdefault(element_id, [])
        if tag == 'a' and not hidden and attrs.get('data-evidence-id'):
            scope_ids = [frame[2] for frame in self.stack if frame[2]]
            self.evidence_links.setdefault(attrs['data-evidence-id'], []).append((attrs.get('href', ''), scope_ids))
        # Void HTML elements never enter the open-element stack, regardless of
        # whether their source uses <img> or <img/>.
        if tag not in VOID: self.stack.append((tag, hidden, element_id))
    def handle_startendtag(self, tag, attrs):
        # HTML ignores a trailing slash on non-void elements; <div/> remains open.
        self.handle_starttag(tag, attrs)
    def handle_endtag(self, tag):
        if not self.in_main or tag in VOID: return
        # Match the named open element rather than changing visibility for an
        # unrelated or stray closing tag. Pop descendants on an explicit close.
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                if tag == 'main': self.in_main = False
                return
    def handle_data(self, text):
        if not self.in_main or (self.stack and self.stack[-1][1]): return
        self.parts.append(text)
        for _, _, element_id in self.stack:
            if element_id: self.fragments[element_id].append(text)
    def text(self): return ' '.join(' '.join(self.parts).split())
    def fragment_text(self, element_id):
        return ' '.join(' '.join(self.fragments.get(element_id, [])).split())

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
                self.assertEqual(page.id_counts.get('verification-scope'), 1)
                scope = page.fragment_text('verification-scope')
                self.assertIn(project['business_question'], scope)
                self.assertIn(project['methodology'], scope)
                self.assertIn(project['contribution'], scope)
                for limit in project['limitations']: self.assertIn(limit, scope)
                self.assertIn('not independently verified', scope.lower())
                self.assertTrue(project['url'].startswith(BASE + '/projects/'))
                for evidence in project['evidence']:
                    target, fragment = urldefrag(evidence['url'])
                    self.assertEqual(target, project['url'])
                    self.assertTrue(fragment)
                    self.assertEqual(page.id_counts.get(fragment), 1)
                    links = page.evidence_links.get(evidence['id'], [])
                    self.assertEqual(len(links), 1)
                    href, scope_ids = links[0]
                    self.assertIn('verification-scope', scope_ids)
                    self.assertEqual(urljoin(project['url'], href), evidence['url'])
                    # The wording is checked against a reviewed source excerpt;
                    # literal presence is not proof of real-world or semantic truth.
                    self.assertIn(EVIDENCE_EXCERPTS[project['id']], page.fragment_text(fragment))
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


class AdversarialRetrievalTests(unittest.TestCase):
    def test_void_self_closing_inside_hidden_container(self):
        for tag in ('meta', 'link', 'img', 'br', 'input'):
            with self.subTest(tag=tag):
                html = f'<main><div hidden><{tag}/>secret</div><p>visible</p></main>'
                self.assertEqual(parse_html(html).text(), 'visible')
    def test_void_explicit_end_does_not_close_hidden_container(self):
        for tag in ('img', 'br', 'input'):
            with self.subTest(tag=tag):
                html = f'<main><div hidden><{tag}></{tag}>secret</div><p>visible</p></main>'
                self.assertEqual(parse_html(html).text(), 'visible')
    def test_nonvoid_self_closing_syntax_does_not_end_html_element(self):
        html = '<main><div hidden/><span>secret</span></div><p>visible</p></main>'
        self.assertEqual(parse_html(html).text(), 'visible')
    def test_unrelated_closing_tag_does_not_unhide_text(self):
        page = parse_html('<main><div hidden></article>secret</div><p>visible</p></main>')
        self.assertEqual(page.text(), 'visible')
    def test_regular_closed_and_nested_visible_elements(self):
        page = parse_html('<main><section><p>first <strong>answer</strong></p><p>second</p></section></main>')
        self.assertEqual(page.text(), 'first answer second')
    def _check_modified_case_rejected(self, edit=None, evidence_url=None):
        project, _ = next((p, d) for p, d in project_documents() if p['id'] == 'network-analytics')
        project = json.loads(json.dumps(project))
        if evidence_url is not None: project['evidence'][0]['url'] = evidence_url
        raw = (ROOT / 'projects/network-analytics.html').read_text(encoding='utf-8')
        if edit is not None: raw = edit(raw)
        case = RetrievalTests('test_answers_include_status_scope_limitations_and_citable_anchor')
        case.docs = [(project, parse_html(raw))]
        with self.assertRaises(AssertionError):
            case.test_answers_include_status_scope_limitations_and_citable_anchor()
    def test_empty_citation_target_rejected(self):
        def edit(raw):
            return raw.replace('id="verification-scope"', 'id="other-scope"', 1).replace('</main>', '<section id="verification-scope"></section></main>', 1)
        self._check_modified_case_rejected(edit=edit)
    def test_claim_only_elsewhere_does_not_support_citation(self):
        project, _ = next((p, d) for p, d in project_documents() if p['id'] == 'network-analytics')
        claim = project['contribution']
        def edit(raw):
            return raw.replace(claim, 'Unrelated scope.', 1).replace('</main>', '<p>' + claim + '</p></main>', 1)
        self._check_modified_case_rejected(edit=edit)
    def test_citation_target_with_unrelated_content_rejected(self):
        def edit(raw):
            return raw.replace('id="verification-scope"', 'id="other-scope"', 1).replace('</main>', '<section id="verification-scope"><p>Unrelated information.</p></section></main>', 1)
        self._check_modified_case_rejected(edit=edit)
    def test_absent_citation_target_rejected(self):
        self._check_modified_case_rejected(edit=lambda raw: raw.replace('id="verification-scope"', 'id="other-scope"', 1))
    def test_missing_evidence_reference_rejected(self):
        self._check_modified_case_rejected(evidence_url=BASE+'/projects/network-analytics.html#missing')
    def test_hidden_evidence_target_rejected(self):
        self._check_modified_case_rejected(edit=lambda raw: raw.replace('<section id="proposed-data-method">', '<section id="proposed-data-method" hidden>', 1))
    def test_duplicate_evidence_target_rejected(self):
        self._check_modified_case_rejected(edit=lambda raw: raw.replace('</main>', '<section id="proposed-data-method">Duplicate.</section></main>', 1))
    def test_mismatched_evidence_link_rejected(self):
        self._check_modified_case_rejected(edit=lambda raw: raw.replace('data-evidence-id="network-analytics-case-study" href="#proposed-data-method"', 'data-evidence-id="network-analytics-case-study" href="#problem"', 1))
    def test_existing_but_unsupported_evidence_target_rejected(self):
        def edit(raw):
            return raw.replace('id="proposed-data-method"', 'id="other-method"', 1).replace('</main>', '<section id="proposed-data-method"><p>Unrelated information.</p></section></main>', 1)
        self._check_modified_case_rejected(edit=edit)

if __name__ == '__main__': unittest.main()

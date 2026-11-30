"""Negative tests for material F1 integrity regressions."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from validate_ai_verifiable import validate, ROOT

class ContractTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)
        for entry in ('data','projects'):
            shutil.copytree(ROOT/entry,self.root/entry)
        shutil.copy2(ROOT/'index.html',self.root/'index.html')
    def tearDown(self): self.tmp.cleanup()
    def mutate_project(self, mutate):
        f=self.root/'data/projects.json'; data=json.loads(f.read_text());mutate(data['projects'][0]);f.write_text(json.dumps(data))
    def test_baseline_passes(self): self.assertEqual(validate(self.root),[])
    def test_f0_legacy_field_types_and_identity_are_preserved(self):
        profile = json.loads((self.root/'data/profile.json').read_text())
        projects = json.loads((self.root/'data/projects.json').read_text())
        for field in ('schema_version', 'id', 'name', 'title', 'url', 'summary'):
            self.assertIsInstance(profile[field], str)
        self.assertIsInstance(profile['profiles'], list)
        self.assertTrue(all(isinstance(value, str) for value in profile['profiles']))
        expected = {
            'network-analytics': ('https://joseroberto.net/projects/network-analytics.html', 'Concept · Case study'),
            'infrastructure-observability': ('https://joseroberto.net/projects/infrastructure-observability.html', 'Personal engineering project'),
            'applied-ml': ('https://joseroberto.net/projects/applied-ml.html', 'Learning lab'),
        }
        self.assertEqual({p['id'] for p in projects['projects']}, set(expected))
        for project in projects['projects']:
            for field in ('id', 'title', 'url', 'summary', 'status'):
                self.assertIsInstance(project[field], str)
            self.assertEqual((project['url'], project['status']), expected[project['id']])
            self.assertIsInstance(project['technologies'], list)
            self.assertTrue(all(isinstance(value, str) for value in project['technologies']))
    def test_invalid_lifecycle_fails(self):
        self.mutate_project(lambda p:p.update(lifecycle='deployed')); self.assertTrue(any('lifecycle' in e for e in validate(self.root)))
    def test_unbacked_result_fails(self):
        self.mutate_project(lambda p:p['results'].append({'accuracy':99})); self.assertTrue(any('results' in e for e in validate(self.root)))
    def test_nonexistent_evidence_anchor_fails(self):
        self.mutate_project(lambda p:p['evidence'][0].update(url=p['url']+'#missing'));self.assertTrue(any('evidence URL' in e for e in validate(self.root)))
    def test_changed_visible_claim_fails(self):
        path=self.root/'projects/network-analytics.html';s=path.read_text().replace('Which network alarms should an analyst investigate together?','A different question?');path.write_text(s);self.assertTrue(any('business_question' in e for e in validate(self.root)))
    def test_quantitative_claim_fails(self):
        self.mutate_project(lambda p:p.update(contribution='I achieved 99% accuracy.'));self.assertTrue(any('quantitative' in e for e in validate(self.root)))
    def test_private_address_fails(self):
        f=self.root/'data/profile.json';s=f.read_text().replace('Telecommunications Engineer','Telecommunications Engineer 192.168.1.20');f.write_text(s);self.assertTrue(any('private IP' in e for e in validate(self.root)))
    def test_json_ld_conflict_fails(self):
        f=self.root/'projects/network-analytics.html';s=f.read_text().replace('"name": "Network Fault Analytics"','"name": "Another project"',1);f.write_text(s);self.assertTrue(any('JSON-LD conflict' in e for e in validate(self.root)))
if __name__=='__main__': unittest.main()

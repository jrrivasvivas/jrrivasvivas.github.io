#!/usr/bin/env python3
"""Validate the F1 data contract and its visible, static portfolio claims."""
import ipaddress
import json
import re
import sys
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
BASE = 'https://joseroberto.net'
LIFECYCLES = {'Concept · Case study': 'concept', 'Personal engineering project': 'personal_project', 'Learning lab': 'learning_lab'}
LEVELS = {'planned', 'self_reported', 'public_documented', 'public_reproducible'}
FIELDS = ('business_question', 'methodology', 'contribution', 'tool_scope')
SECRET = re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|\bgh[pousr]_[A-Za-z0-9]{20,}|\bgithub_pat_[A-Za-z0-9_]{20,}|\bAKIA[0-9A-Z]{16}\b')

class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids, self.fields, self.evidence, self.text = set(), {}, {}, []
        self.active, self.depth, self.jsonld, self.in_json = None, 0, [], False
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get('id'): self.ids.add(a['id'])
        if a.get('data-evidence-id'): self.evidence[a['data-evidence-id']] = a.get('href')
        if a.get('data-f1-field'):
            self.active = a['data-f1-field']; self.depth = 1; self.fields.setdefault(self.active, []).append('')
        elif self.active: self.depth += 1
        if tag == 'script' and a.get('type') == 'application/ld+json': self.in_json = True; self.jsonld.append('')
    def handle_endtag(self, tag):
        if self.active:
            self.depth -= 1
            if not self.depth: self.active = None
        if tag == 'script': self.in_json = False
    def handle_data(self, data):
        if self.in_json: self.jsonld[-1] += data
        else: self.text.append(data)
        if self.active: self.fields[self.active][-1] += data

def norm(s): return ' '.join(s.split())
def validate(root=ROOT):
    errors=[]
    def check(condition, msg):
        if not condition: errors.append(msg)
    def get_json(path):
        try: return json.loads((root/path).read_text(encoding='utf-8'))
        except (OSError, ValueError) as exc: errors.append(f'{path}: {exc}'); return {}
    profile=get_json('data/profile.json'); catalog=get_json('data/projects.json')
    check(profile.get('schema_version') == catalog.get('schema_version') == '1.1', 'schema version mismatch')
    home=Page(); home.feed((root/'index.html').read_text(encoding='utf-8')); visible=norm(' '.join(home.text)).lower()
    for field in ('name','title','summary'):
        check(isinstance(profile.get(field),str) and profile[field].lower() in visible, f'profile: {field} absent from homepage')
    check(profile.get('url') == BASE+'/' and profile.get('id') == 'jose-roberto-rivas', 'profile: identity mismatch')
    competencies=profile.get('competencies',[])
    check(isinstance(competencies,list) and bool(competencies), 'profile: competencies required')
    if isinstance(competencies,list):
        check(len({x.get('id') for x in competencies if isinstance(x,dict)}) == len(competencies), 'profile: duplicate competency ids')
        for x in competencies:
            check(isinstance(x,dict) and isinstance(x.get('name'),str) and x['name'].lower() in visible and x.get('basis') == 'self_reported', 'profile: unsupported competency')
    projects=catalog.get('projects',[])
    check(isinstance(projects,list) and len(projects)==3,'catalog: expected three projects')
    if not isinstance(projects,list): return errors
    seen=set()
    for project in projects:
        if not isinstance(project,dict): errors.append('catalog: project not an object'); continue
        pid=project.get('id',''); prefix=f'{pid}: '
        check(bool(re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*',pid)) and pid not in seen,prefix+'invalid or duplicate id');seen.add(pid)
        url=project.get('url','');parsed=urlparse(url)
        check(parsed.scheme=='https' and parsed.netloc=='joseroberto.net' and parsed.path==f'/projects/{pid}.html' and not parsed.query and not parsed.fragment,prefix+'invalid canonical URL')
        check(project.get('status') in LIFECYCLES and LIFECYCLES.get(project.get('status')) == project.get('lifecycle'),prefix+'invalid lifecycle mapping')
        check(project.get('results') == [],prefix+'results require a separate sourced measurement contract')
        try: date.fromisoformat(project.get('last_reviewed',''))
        except (TypeError, ValueError): errors.append(prefix+'invalid review date')
        path=root/'projects'/f'{pid}.html'
        if not path.is_file(): errors.append(prefix+'missing page');continue
        raw=path.read_text(encoding='utf-8');page=Page();page.feed(raw);text=norm(' '.join(page.text))
        for key in ('title','summary','status'):
            check(isinstance(project.get(key),str) and project[key] in text,prefix+key+' differs from HTML')
        tech=project.get('technologies',[])
        check(isinstance(tech,list) and bool(tech) and all(isinstance(t,str) and t in text for t in tech),prefix+'technologies differ from HTML')
        for field in FIELDS:
            value=project.get(field)
            rendered=page.fields.get(field,[])
            check(isinstance(value,str) and bool(value.strip()) and len(rendered)==1 and norm(rendered[0]).endswith(value),prefix+field+' differs from HTML')
            if isinstance(value,str): check(not re.search(r'\d',value),prefix+field+' contains unsupported quantitative claim')
        limits=project.get('limitations',[])
        check(isinstance(limits,list) and bool(limits) and all(isinstance(x,str) and x.strip() and not re.search(r'\d',x) for x in limits),prefix+'invalid limitations')
        check(isinstance(limits,list) and [norm(x) for x in page.fields.get('limitations',[])]==limits,prefix+'limitations differ from HTML')
        evidence=project.get('evidence',[])
        check(isinstance(evidence,list) and bool(evidence),prefix+'evidence required')
        if isinstance(evidence,list):
            ids=set()
            for e in evidence:
                if not isinstance(e,dict): errors.append(prefix+'invalid evidence');continue
                eid=e.get('id'); check(isinstance(eid,str) and bool(eid) and eid not in ids,prefix+'invalid or duplicate evidence id'); ids.add(eid); u=urlparse(e.get('url',''))
                check(e.get('type')=='case_study' and e.get('level') in LEVELS and e.get('verification')=='not_independently_verified',prefix+'invalid evidence classification')
                label={'planned':'Planned method; not independently verified.','self_reported':'Self-reported description; not independently verified.'}.get(e.get('level'))
                check(label is not None and label in text,prefix+'evidence level differs from HTML')
                check(e.get('claim_ids')==['methodology'] and isinstance(e.get('title'),str) and e['title'] in text,prefix+'unsupported claim reference')
                check(u.scheme=='https' and u.netloc=='joseroberto.net' and u.path==parsed.path and not u.query and u.fragment in page.ids,prefix+'invalid evidence URL')
                check(page.evidence.get(eid)=='#'+u.fragment,prefix+'evidence link differs from HTML')
            check(set(page.evidence)==ids,prefix+'HTML evidence set mismatch')
        try:
            graph=json.loads(page.jsonld[0])['@graph'];work=next(x for x in graph if x.get('@type')=='CreativeWork')
            check(work.get('url')==url and work.get('name')==project.get('title') and work.get('description')==project.get('summary'),prefix+'JSON-LD conflict')
            check('codeRepository' not in raw and not re.search(r'"@type"\s*:\s*"(?:Dataset|SoftwareSourceCode)"',raw),prefix+'unsupported JSON-LD type or repository')
        except (IndexError,KeyError,ValueError,StopIteration,TypeError): errors.append(prefix+'invalid JSON-LD')
    for rel in ['data/profile.json','data/projects.json','index.html',*[f'projects/{x}.html' for x in seen]]:
        path=root/rel
        if not path.is_file(): continue
        content=path.read_text(encoding='utf-8');check(not SECRET.search(content),f'{rel}: possible credential')
        for addr in re.findall(r'(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])',content):
            try: check(not ipaddress.ip_address(addr).is_private,f'{rel}: private IP address')
            except ValueError: pass
    return errors

if __name__=='__main__':
    issues=validate()
    if issues: print('\n'.join('FAIL: '+x for x in issues));sys.exit(1)
    print('PASS: F1 profile, three project contracts, visible claims, evidence, JSON-LD and security checks')

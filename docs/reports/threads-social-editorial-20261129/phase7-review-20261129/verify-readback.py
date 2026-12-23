from pathlib import Path
import json,hashlib
r=Path('/home/vu/toolsauto')
e=r/'reports/threads-social-editorial-20261129/phase7-review-20261129'
p=json.loads((e/'review-cases.json').read_text())
assert len(p['cases'])==80
assert len({c['target_code'] for c in p['cases']})==80
assert all(all(v is None for v in c['human_review'].values()) for c in p['cases'])
assert all(c['model_shadow'] is None for c in p['cases'])
assert all(hashlib.sha256((r/f).read_bytes()).hexdigest()==h for f,h in p['source_hashes'].items())
d=json.loads((e/'draft-review.json').read_text())
assert [x['draft_id'] for x in d['drafts']]==['C05','C01','C03','C07']
assert all(all(v is None for v in x['human_review'].values()) for x in d['drafts'])
print('CASES=80 UNIQUE=80 HUMAN_LABELS=0 SHADOW_RESULTS=0')
print('DRAFTS=C05,C01,C03,C07 OWNER_RATINGS=0')
print('SOURCE_HASHES=5/5 MATCH')
print('REVIEW_READBACK=PASS')

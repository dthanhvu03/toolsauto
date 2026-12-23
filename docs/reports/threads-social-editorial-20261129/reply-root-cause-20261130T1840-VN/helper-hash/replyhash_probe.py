from pathlib import Path
from datetime import datetime, timezone
import copy
import json
import sqlite3
import sys
from types import SimpleNamespace

ROOT = Path('/home/vu/toolsauto')
sys.path.insert(0, str(ROOT))
from app.features.threads.growth.browser import thread_context_from_payloads
from app.features.threads.growth.worker import GrowthWorker
from app.features.threads.growth.config import load_account_roles

conn = sqlite3.connect('file:/home/vu/toolsauto/data/threads_growth.sqlite?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
actions = []
for row in conn.execute("SELECT * FROM growth_public_actions WHERE account='us28qt' AND lane='opener' AND state='approved'"):
    action = dict(row)
    for key in ['receipt', 'bindings']:
        action[key] = json.loads(action[key])
    actions.append(action)

checks = []
for action in actions:
    r = action['receipt']
    memory = conn.execute('SELECT turns FROM growth_conversations WHERE account=? AND root_thread=?', ('us28qt', action['root_thread'])).fetchone()
    turns = json.loads(memory['turns'])
    root = next(t for t in turns if t['thread_id'] == action['root_thread'])
    raw = {'code': action['root_thread'], 'user': {'username': root['author']},
           'caption': {'text': r['root']}, 'taken_at': root['created_at'],
           'text_post_app_info': {'is_reply': False}}
    snapshot = thread_context_from_payloads([raw], r['target_url'], own_handle='us28qt',
                                           focus_thread_id=action['parent_thread'], expected_root_id=action['root_thread'])
    worker = GrowthWorker.__new__(GrowthWorker)
    worker.now = lambda: datetime.now(timezone.utc)
    role = load_account_roles()['us28qt']
    material = worker._social_context(snapshot, 'us28qt', role)
    checks.append({'key': action['action_key'], 'reconstructed_status': snapshot.status,
                   'root_match': snapshot.root.content == r['root'],
                   'reconstructed_missing_media_hash_matches_saved': snapshot.context_hash == r['reader_hash'],
                   'reconstructed_receipt_valid': worker._social_receipt_valid(action, role, snapshot),
                   'material_context_equal': worker._receipt_hash(material[1]) == worker._receipt_hash(r['context']),
                   'saved_reader_hash': r['reader_hash'], 'reconstructed_reader_hash': snapshot.context_hash})
conn.close()

fixed = {'code': 'ExampleRoot123', 'user': {'username': 'example_author'},
         'caption': {'text': 'Mẫu chữ tự đủ nghĩa để kiểm tra fingerprint metadata.'},
         'taken_at': '2026-11-30T11:00:00+00:00',
         'text_post_app_info': {'is_reply': False}, 'media_type': 1,
         'image_versions2': {'candidates': [{'url': 'https://cdn.example/image.jpg?expires=100&signature=aaa', 'width': 1200, 'height': 800}]}}
changed = copy.deepcopy(fixed)
changed['image_versions2']['candidates'][0]['url'] = 'https://cdn.example/image.jpg?expires=200&signature=bbb'
url = 'https://www.threads.com/@example_author/post/ExampleRoot123'
a = thread_context_from_payloads([fixed], url, own_handle='us28qt', focus_thread_id='ExampleRoot123', expected_root_id='ExampleRoot123')
b = thread_context_from_payloads([changed], url, own_handle='us28qt', focus_thread_id='ExampleRoot123', expected_root_id='ExampleRoot123')
worker = GrowthWorker.__new__(GrowthWorker)
worker.now = lambda: datetime.now(timezone.utc)
role = load_account_roles()['us28qt']
ma = worker._social_context(a, 'us28qt', role)
mb = worker._social_context(b, 'us28qt', role)
counter_changed = copy.deepcopy(fixed)
counter_changed['like_count'] = 500
counter_changed['user']['follower_count'] = 1200
counter_changed['text_post_app_info']['direct_reply_count'] = 40
c = thread_context_from_payloads([counter_changed], url, own_handle='us28qt', focus_thread_id='ExampleRoot123', expected_root_id='ExampleRoot123')
result = {'read_only_approved_reconstruction': checks,
          'synthetic_media_url_change': {'statuses': [a.status, b.status],
             'same_root_author_text_parent': (a.root.author, a.root.content, a.target.parent_thread_id) == (b.root.author, b.root.content, b.target.parent_thread_id),
             'same_worker_material': ma == mb, 'reader_hash_changed': a.context_hash != b.context_hash,
             'post_media_hash_changed': a.root.media_context_sha256 != b.root.media_context_sha256,
             'limitation': 'Synthetic CDN URL change proves raw metadata participates in hash, not actual live approved-hold cause.'},
          'synthetic_counter_change': {'same_hash': a.context_hash == c.context_hash,
             'observed_counts': [c.root.likes, c.root.replies, c.root.author_followers],
             'note': 'Reader strips counters before snapshot, so not a demonstrated hash drift source.'}}
noise_payloads = [fixed] + [{'viewer_manifest': {'sequence': i, 'settings': 'not a post'}} for i in range(23)]
screened = []
for payload in noise_payloads:
    encoded = json.dumps(payload, separators=(',', ':'), allow_nan=False)
    if all(key in encoded for key in ('"code":', '"user":', '"caption":')):
        screened.append(payload)
reader_snapshot = thread_context_from_payloads(screened, url, own_handle='us28qt',
    focus_thread_id='ExampleRoot123', expected_root_id='ExampleRoot123', max_turns=6)
fake_browser = SimpleNamespace(_payloads=noise_payloads, _embedded_payloads=lambda **kwargs: [])
action_for_visible = {'account': 'us28qt', 'parent_thread': 'ExampleRoot123', 'root_thread': 'ExampleRoot123',
                      'receipt': {'target_url': url}}
visible_snapshot = worker._visible_social_context(fake_browser, action_for_visible)
result['exact_worker_visible_path_unfiltered_repro'] = {
    'captured_payloads': len(noise_payloads), 'screened_payloads': len(screened),
    'read_thread_context_equivalent_filtered_status': reader_snapshot.status,
    'read_thread_context_equivalent_filtered_reason': reader_snapshot.reason,
    'actual_worker_visible_social_context_status': visible_snapshot.status,
    'actual_worker_visible_social_context_reason': visible_snapshot.reason,
    'actual_worker_context_hold_reason': worker._social_context_hold_reason(visible_snapshot, 'us28qt'),
    'scope': 'Exact worker preflight method called with fake browser and same payloads, no browser/network/DB mutation.',
}
out = Path('/mnt/c/Users/Admin/Documents/Codex/2026-11-30/t-o-n-i-dung-review-2/work/replyhash-result.json')
out.write_text(json.dumps(result, ensure_ascii=False, indent=2))
print(json.dumps(result, ensure_ascii=False, indent=2))

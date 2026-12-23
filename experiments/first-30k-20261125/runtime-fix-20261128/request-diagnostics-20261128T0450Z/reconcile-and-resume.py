import copy
import hashlib
import importlib
import importlib.util
import json
import os
import sqlite3
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import psutil


ROOT = Path('/home/vu/toolsauto')
OUT = Path(__file__).resolve().parent
MORNING = ROOT / 'storage/db/config/morning_shift_state.json'
CONTINUOUS = ROOT / 'experiments/first-30k-20261125/continuous-state.json'
POLICY = ROOT / 'experiments/first-30k-20261125/continuous-policy.json'
EXPECTED_WINDOW = ('2026-11-28T02:13:17.004947+00:00', '2026-11-28T06:13:17.004947+00:00')
REPLY = 'https://www.threads.com/@us28qt/post/DgRRQgxmN_C'
TARGET = 'https://www.threads.com/@_ngt.fank/post/DgROceHH0Ts'


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def save(name, data):
    (OUT / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def writer_pids():
    return [p.pid for p in psutil.process_iter(['cmdline'])
            if any(str(arg).endswith('/morning_shift.py') or str(arg) == 'morning_shift.py'
                   for arg in p.info['cmdline'] or [])]


assert not writer_pids(), 'Morning writer active'
assert read(OUT / 'suite-result.json')['exit_code'] == 0
assert read(OUT / 'suite-result.json')['socket_attempts'] == 0
for name, expected in read(OUT / 'source-hashes.json').items():
    assert sha(ROOT / name) == expected, f'Source drift: {name}'
manifest = read(OUT / 'backup-verification.json')
for entry in manifest['files']:
    assert sha(ROOT / entry['backup']) == entry['sha256']
    assert sha(ROOT / entry['source']) == entry['sha256'], f'Runtime state drift: {entry["source"]}'
assert manifest['sqlite']['quick_check'] == 'ok'
state = read(MORNING)
before = copy.deepcopy(state)
assert (state['started_at'], state['ends_at']) == EXPECTED_WINDOW
assert datetime.now(timezone.utc) < datetime.fromisoformat(state['ends_at']), 'Window expired'
item = state['ready']
assert item['phase'] == 'unknown' and item['post_url'] == TARGET
assert item['lane'] == 'shopee' and item['action'] == 'tuong_tac'
proof = read(OUT / 'public-readback.json')
assert proof['post_url'] == REPLY and proof['target_url'] == TARGET
assert proof['parent_content'] == item['content']
assert proof['content'] == item['text']
assert 0 <= (datetime.now(timezone.utc) - datetime.fromisoformat(proof['readback_at'])).total_seconds() < 900
spec = importlib.util.spec_from_file_location('morning_reconciliation', ROOT / 'experiments/first-30k-20261125/morning_shift.py')
morning = importlib.util.module_from_spec(spec)
spec.loader.exec_module(morning)
agents = importlib.import_module('morning_agents')
assert morning.verified(item, REPLY, proof), 'Public readback failed existing verifier'
continuous = morning.plan194()
ledger_before = read(CONTINUOUS)
entry = next(x for x in ledger_before['history'] if x['slot'] == item['claim_slot'])
assert entry['status'] == 'unknown' and entry['target_url'] == TARGET
job = next(x for x in state['agent_runs'] if x['run_id'] == item['agent_run_id'])
assert job['status'] == 'unknown' and job['consumed'] is True
agents._validate_job(job, datetime.now(timezone.utc))
assert TARGET not in state['replied'], 'Already counted; inspect instead of increment'
prior_job = copy.deepcopy(job)
receipt = continuous.record(item['claim_slot'], {
    'post_url': REPLY, 'author': 'us28qt', 'author_verified': True, 'body_matches': True,
    'caption_sha256': hashlib.sha256(proof['content'].encode()).hexdigest(),
    'readback_at': proof['readback_at'], 'parent_matches': True, 'target_url': TARGET,
    'parent_sha256': hashlib.sha256(proof['parent_content'].encode()).hexdigest(),
})
assert receipt['status'] == 'posted_verified' and receipt['submit_again'] is False
save('plan194-receipt.json', receipt)
state['replied'].append(TARGET)
state['shopee_sent'] += 1
job['reconciliation'] = {
    'prior_job': prior_job,
    'prior_ready': copy.deepcopy(item), 'evidence': str((OUT / 'public-readback.json').relative_to(ROOT)),
}
job.update(status='posted_verified', consumed=True, updated_at=datetime.now(timezone.utc).isoformat(),
           receipt={'outcome': 'posted_verified', 'at': proof['readback_at'],
                    'post_url': REPLY, 'claim_slot': item['claim_slot'], 'submit_again': False,
                    'reconciled_after_stop': True})
state['ready'] = None
state['agent_last_outcome'] = 'posted_verified'
assert state['closed'] == before['closed'], 'Unknown closure history must remain'
assert state['replied'][:-1] == before['replied'] and state['store_sent'] == before['store_sent']
assert (state['started_at'], state['ends_at']) == EXPECTED_WINDOW
reconciled_at = datetime.now(timezone.utc)
agents._save(job, lambda: None, reconciled_at)
agents._validate_job(job, reconciled_at)
morning.save_state(state)
assert read(MORNING) == state
ledger = read(CONTINUOUS)
assert len(ledger['history']) == len(ledger_before['history'])
for old, new in zip(ledger_before['history'], ledger['history']):
    if old['slot'] != item['claim_slot']:
        assert old == new
with sqlite3.connect(f'file:{ROOT / "storage/data/threads_growth.sqlite"}?mode=ro', uri=True) as db:
    row = db.execute('SELECT status,post_url FROM own_posts WHERE slot=?', (item['claim_slot'],)).fetchone()
    unknown = db.execute("SELECT COUNT(*) FROM own_posts WHERE status='unknown'").fetchone()[0]
assert row == ('posted', REPLY) and unknown == 0
policy_hash = next(x['sha256'] for x in manifest['files'] if x['source'].endswith('continuous-policy.json'))
assert sha(POLICY) == policy_hash
save('reconciliation.json', {
    'at': datetime.now(timezone.utc).isoformat(), 'receipt': receipt,
    'replied_before': len(before['replied']), 'replied_after': len(state['replied']),
    'shopee_sent_before': before['shopee_sent'], 'shopee_sent_after': state['shopee_sent'],
    'closed_preserved': state['closed'] == before['closed'], 'ready': state['ready'],
    'prior_ready_preserved_in_job': True, 'db_unknown_count': unknown,
    'window_preserved': True, 'policy_sha256': policy_hash, 'public_submissions': 0,
})
checks = continuous.status()
save('preflight-status.json', checks)
assert checks['status'] == 'ready', f'PLAN194 not ready: {checks.get("blocked")}'
assert not state.get('pending_context')
unsafe = [x for x in state['agent_runs']
          if x.get('status') in {'active', 'complete', 'bound', 'blocked', 'executing', 'unknown'}
          and not x.get('consumed')]
assert not unsafe
assert not writer_pids()
assert datetime.now(timezone.utc) < datetime.fromisoformat(state['ends_at'])
runtime_log = OUT / 'runtime.stdout.log'
command = [str(ROOT / 'venv/bin/python'), '-B', str(ROOT / 'experiments/first-30k-20261125/morning_shift.py')]
with runtime_log.open('ab') as stream:
    process = subprocess.Popen(command, cwd=ROOT, stdin=subprocess.DEVNULL,
                               stdout=stream, stderr=subprocess.STDOUT, start_new_session=True,
                               env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})
launch = {'pid': process.pid, 'at': datetime.now(timezone.utc).isoformat(), 'command': command,
          'create_time': psutil.Process(process.pid).create_time(),
          'window': {'started_at': state['started_at'], 'ends_at': state['ends_at']},
          'source_sha256': read(OUT / 'source-hashes.json'), 'stdout_log': str(runtime_log)}
save('launch.json', launch)
print(json.dumps({'RECONCILIATION': 'PASS', 'receipt': receipt, 'replied': len(state['replied']),
                  'closed': len(state['closed']), 'LAUNCH_PID': process.pid,
                  'ends_at': state['ends_at'], 'public_submissions_by_reconciliation': 0}))

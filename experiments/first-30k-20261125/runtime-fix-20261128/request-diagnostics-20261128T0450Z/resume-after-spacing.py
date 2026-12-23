import hashlib
import importlib
import importlib.util
import json
import os
import sqlite3
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

import psutil


ROOT = Path('/home/vu/toolsauto')
OUT = Path(__file__).resolve().parent
STATE = ROOT / 'storage/db/config/morning_shift_state.json'
WINDOW = ('2026-11-28T02:13:17.004947+00:00', '2026-11-28T06:13:17.004947+00:00')


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def save(name, value):
    (OUT / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def writers():
    return [p.pid for p in psutil.process_iter(['cmdline'])
            if any(str(arg).endswith('/morning_shift.py') or str(arg) == 'morning_shift.py'
                   for arg in p.info['cmdline'] or [])]


assert not (OUT / 'launch.json').exists(), 'Already launched; do not duplicate'
assert not writers()
assert read(OUT / 'reconciliation.json')['db_unknown_count'] == 0
spec = importlib.util.spec_from_file_location('morning_resume', ROOT / 'experiments/first-30k-20261125/morning_shift.py')
morning = importlib.util.module_from_spec(spec)
spec.loader.exec_module(morning)
agents = importlib.import_module('morning_agents')
continuous = morning.plan194()
state = read(STATE)
assert (state['started_at'], state['ends_at']) == WINDOW
checks = continuous.status()
save('spacing-status.json', checks)
if checks['blocked'] == ['campaign_spacing']:
    eligible = datetime.fromisoformat(checks['next_spacing_eligible_at'])
    print(json.dumps({'WAITING_UNTIL_UTC': eligible.isoformat(), 'original_end': state['ends_at']}), flush=True)
    # A bounded foreground wait in this execution; no service/scheduler/automation.
    while datetime.now(timezone.utc) < eligible:
        assert not writers()
        assert datetime.now(timezone.utc) < datetime.fromisoformat(WINDOW[1])
        time.sleep(min(30, max(0.01, (eligible - datetime.now(timezone.utc)).total_seconds())))
elif checks['status'] != 'ready':
    raise AssertionError(f'Changed gate: {checks["blocked"]}')
checks = continuous.status()
save('resume-preflight-status.json', checks)
assert checks['status'] == 'ready'
for name, expected in read(OUT / 'source-hashes.json').items():
    assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == expected
policy = ROOT / 'experiments/first-30k-20261125/continuous-policy.json'
assert hashlib.sha256(policy.read_bytes()).hexdigest() == read(OUT / 'reconciliation.json')['policy_sha256']
state = read(STATE)
assert (state['started_at'], state['ends_at']) == WINDOW
assert datetime.now(timezone.utc) < datetime.fromisoformat(state['ends_at'])
assert state['ready'] is None and not state.get('pending_context')
assert len(state['replied']) == 4 and state['shopee_sent'] == 4 and state['store_sent'] == 0
assert len(state['closed']) == 220
assert not any(x.get('status') in {'active', 'complete', 'bound', 'blocked', 'executing', 'unknown'}
               and not x.get('consumed') for x in state['agent_runs'])
job = next(x for x in state['agent_runs'] if x.get('run_id') == '10b72a5b01c74d6f8efe259046c1b4af')
agents._validate_job(job, datetime.now(timezone.utc))
assert job['status'] == 'posted_verified' and job['consumed'] is True
with sqlite3.connect(f'file:{ROOT / "storage/data/threads_growth.sqlite"}?mode=ro', uri=True) as db:
    assert db.execute("SELECT COUNT(*) FROM own_posts WHERE status='unknown'").fetchone()[0] == 0
assert not writers()
assert not (OUT / 'launch.json').exists()
assert (datetime.fromisoformat(state['ends_at']) - datetime.now(timezone.utc)).total_seconds() >= 60
command = [str(ROOT / 'venv/bin/python'), '-B', str(ROOT / 'experiments/first-30k-20261125/morning_shift.py')]
runtime_log = OUT / 'runtime.stdout.log'
with runtime_log.open('ab') as stream:
    process = subprocess.Popen(command, cwd=ROOT, stdin=subprocess.DEVNULL,
                               stdout=stream, stderr=subprocess.STDOUT, start_new_session=True,
                               env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})
launch = {'pid': process.pid, 'at': datetime.now(timezone.utc).isoformat(), 'command': command,
          'create_time': psutil.Process(process.pid).create_time(),
          'window': {'started_at': state['started_at'], 'ends_at': state['ends_at']},
          'source_sha256': read(OUT / 'source-hashes.json'), 'stdout_log': str(runtime_log),
          'preflight': checks}
save('launch.json', launch)
print(json.dumps({'LAUNCHED': process.pid, 'window': WINDOW, 'status': checks['status']}), flush=True)

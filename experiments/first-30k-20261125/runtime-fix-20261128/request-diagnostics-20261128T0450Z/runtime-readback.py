import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import psutil


ROOT = Path('/home/vu/toolsauto')
OUT = Path(__file__).resolve().parent
launch = json.loads((OUT / 'launch.json').read_text(encoding='utf-8'))
process = psutil.Process(launch['pid'])
assert abs(process.create_time() - launch['create_time']) < 1
assert process.cmdline() == launch['command']
writers = [p.pid for p in psutil.process_iter(['cmdline'])
           if any(str(arg).endswith('/morning_shift.py') or str(arg) == 'morning_shift.py'
                  for arg in p.info['cmdline'] or [])]
assert writers == [launch['pid']]
state = json.loads((ROOT / 'storage/db/config/morning_shift_state.json').read_text(encoding='utf-8'))
assert state['started_at'] == launch['window']['started_at']
assert state['ends_at'] == launch['window']['ends_at']
assert datetime.now(timezone.utc) < datetime.fromisoformat(state['ends_at'])
target = 'https://www.threads.com/@_ngt.fank/post/DgROceHH0Ts'
assert state['replied'].count(target) == 1
assert state['shopee_sent'] >= 4
for name, expected in launch['source_sha256'].items():
    assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == expected
policy = ROOT / 'experiments/first-30k-20261125/continuous-policy.json'
reconciliation = json.loads((OUT / 'reconciliation.json').read_text(encoding='utf-8'))
assert hashlib.sha256(policy.read_bytes()).hexdigest() == reconciliation['policy_sha256']
new_runs = [job for job in state.get('agent_runs', []) if job['created_at'] >= launch['at']]
summary = {
    'at': datetime.now(timezone.utc).isoformat(), 'pid': process.pid,
    'process_create_time': process.create_time(), 'process_cmdline': process.cmdline(),
    'morning_writer_count': len(writers), 'window': launch['window'],
    'window_preserved': True, 'source_hashes_match_verified': True, 'policy_hash_unchanged': True,
    'reconciled_target_count': state['replied'].count(target), 'replied_count': len(state['replied']),
    'shopee_sent': state['shopee_sent'], 'store_sent': state['store_sent'],
    'closed_count': len(state['closed']), 'ready_phase': (state.get('ready') or {}).get('phase'),
    'pending_context_count': len(state.get('pending_context') or {}),
    'new_run_status_counts': dict(Counter(job['status'] for job in new_runs)),
    'new_runs': [{'run_id': job['run_id'], 'status': job['status'],
                  'calls': [{key: call.get(key) for key in ('role', 'state', 'max_output_tokens')}
                            for call in job['calls']],
                  'error_status': (job.get('error') or {}).get('status'),
                  'route_failure': ((job.get('error') or {}).get('diagnostic') or {}).get('route_failure')}
                 for job in new_runs],
}
stamp = datetime.now(timezone.utc).strftime('%H%M%SZ')
(OUT / f'runtime-readback-{stamp}.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
log = (OUT / 'runtime.stdout.log').read_text(encoding='utf-8')
(OUT / f'runtime-log-{stamp}.txt').write_text(log, encoding='utf-8')
print(json.dumps(summary, ensure_ascii=True))
print(log[-6000:])

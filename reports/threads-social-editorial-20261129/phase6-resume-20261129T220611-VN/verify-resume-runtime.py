from pathlib import Path
from datetime import datetime, timezone, timedelta
from dataclasses import asdict
import ast
import hashlib
import json
import sqlite3
import subprocess
import sys

ROOT = Path('/home/vu/toolsauto')
sys.path.insert(0, str(ROOT))
from app.features.threads.growth.config import load_worker_config, load_account_roles, load_limits

EVIDENCE = ROOT / (ROOT / 'reports/threads-social-editorial-20261129/CURRENT-PHASE6-EVIDENCE.txt').read_text().strip()
NOW = datetime.now(timezone.utc)
VN = timezone(timedelta(hours=7))

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

verification = json.loads((EVIDENCE / 'verification.json').read_text())
release = {name: digest(ROOT / name) == expected for name, expected in verification['release_hashes'].items()}
baseline = json.loads((EVIDENCE / 'baseline-hashes.json').read_text())
protected = {
    name: digest(ROOT / name) == expected if expected is not None else not (ROOT / name).exists()
    for name, expected in baseline.items() if name not in verification['release_hashes']
}
raw = subprocess.check_output(['pm2', 'jlist'], cwd=ROOT, text=True)
processes = []
for item in json.loads(raw[raw.index('['):]):
    env = item['pm2_env']
    processes.append(dict(name=item['name'], pid=item.get('pid'), status=env.get('status'),
                          restart_time=env.get('restart_time'), pm_uptime=env.get('pm_uptime'),
                          script=env.get('pm_exec_path'), out_log=env.get('pm_out_log_path'),
                          err_log=env.get('pm_err_log_path')))
growth = next(item for item in processes if item['name'] == 'Threads_Growth')
before_processes = {item['name']: item for item in json.loads((EVIDENCE / 'before-processes.json').read_text())}
other_processes_unchanged = {
    item['name']: all(item.get(key) == before_processes[item['name']].get(key)
                      for key in ('pid', 'status', 'restart_time', 'pm_uptime', 'script'))
    for item in processes if item['name'] != 'Threads_Growth'
}
status = json.loads((ROOT / 'reports/customer-agents/status.json').read_text())
heartbeat = {key: status.get(key) for key in ('worker_pid', 'worker_started_at', 'heartbeat_at', 'phase', 'error_type', 'stale_after_seconds')}
heartbeat['age_seconds'] = (NOW - datetime.fromisoformat(status['heartbeat_at'].replace('Z', '+00:00'))).total_seconds()
config = asdict(load_worker_config())
effective = {
    'config': {key: config[key] for key in ('enabled', 'scan_interval_min', 'quiet_hours', 'social_enabled', 'editorial_enabled', 'social_pilot_start', 'social_pilot_end')},
    'roles': {account: {key: asdict(role)[key] for key in ('enabled', 'bots', 'max_per_day', 'max_per_hour', 'own_posts', 'dm')}
              for account, role in load_account_roles().items()},
    'limits': asdict(load_limits()),
}
effective = json.loads(json.dumps(effective))
before_config = json.loads((EVIDENCE / 'before-effective-config.json').read_text())
connection = sqlite3.connect((ROOT / 'data/threads_growth.sqlite').resolve().as_uri() + '?mode=ro', uri=True)
connection.execute('PRAGMA query_only=ON')
connection.row_factory = sqlite3.Row
try:
    held = dict(connection.execute('SELECT * FROM growth_posts WHERE id=2622').fetchone())
    held_hash = hashlib.sha256(json.dumps(held, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    schema = [row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND name IN ('growth_conversations','growth_public_actions')")]
    counts = {row[0]: row[1] for row in connection.execute('SELECT status, count(*) FROM growth_posts GROUP BY status')}
finally:
    connection.close()
before_hold = json.loads((EVIDENCE / 'before-growth-readonly.json').read_text())
logs = {}
cycles = []
offsets = json.loads((EVIDENCE / 'log-offsets.json').read_text())
for filename, old in offsets.items():
    path = Path(filename)
    stat = path.stat()
    same_file = stat.st_ino == old['inode'] and stat.st_size >= old['size']
    with path.open('rb') as handle:
        handle.seek(old['size'] if same_file else 0)
        delta = handle.read().decode(errors='replace')
    selected = [line for line in delta.splitlines() if any(marker in line for marker in (
        'bot tìm khách đã bắt đầu hoạt động', 'xong lượt xử lý', 'growth: vòng xong',
        'bắt đầu tìm bài với', 'KeyboardInterrupt', 'SyntaxError', 'ImportError', 'ModuleNotFoundError'))]
    logs[filename] = dict(before=old, after={'size': stat.st_size, 'inode': stat.st_ino},
                          continuous=same_file, delta_bytes=stat.st_size - old['size'], markers=selected)
    if filename == str(ROOT / 'logs/app.log'):
        for line in delta.splitlines():
            if 'growth: vòng xong ' not in line:
                continue
            payload = ast.literal_eval(line.split('growth: vòng xong ', 1)[1])
            cycles.append(dict(log_timestamp_utc=line[:19], counts={key: payload.get(key) for key in (
                'scanned', 'ingested', 'posted', 'failed', 'opportunities_reviewed', 'opportunities_blocked',
                'dm_checks', 'followup_checks', 'social_candidates', 'social_drafts', 'social_posted', 'social_held')},
                errors=payload.get('errors'), quota_note=payload.get('quota_note'),
                customers=payload.get('customers'), own_posts=len(payload.get('own_posts', [])),
                followups=len(payload.get('followups', [])), dm_sent=sum(item.get('sent', 0) for item in payload.get('dms', []))))
    if filename == growth['err_log']:
        logs[filename]['restart_interrupts'] = delta.count('KeyboardInterrupt')
        logs[filename]['fatal_import_markers'] = [token for token in ('SyntaxError', 'ImportError', 'ModuleNotFoundError') if token in delta]
        logs[filename]['other_tracebacks'] = max(0, delta.count('Traceback (most recent call last)') - delta.count('KeyboardInterrupt'))
scans = [cycle for cycle in cycles if (cycle['counts']['scanned'] or 0) > 0]
checks = dict(
    release_hashes_match=all(release.values()), protected_hashes_match=all(protected.values()),
    same_authorized_process=growth['pid'] == 3863029 and growth['restart_time'] == 8 and growth['status'] == 'online',
    heartbeat_matches=heartbeat['worker_pid'] == growth['pid'] and heartbeat['error_type'] is None
                      and 0 <= heartbeat['age_seconds'] < heartbeat['stale_after_seconds'],
    effective_config_unchanged=effective == before_config,
    unresolved_row_unchanged=held_hash == before_hold['row2622']['sha256'] and held['status'] == 'unconfirmed',
    new_schema_not_activated=schema == before_hold['social_schema'] == [],
    other_processes_unchanged=all(other_processes_unchanged.values()),
    completed_scan_observed=bool(scans),
    completed_scans_error_free=bool(scans) and all(cycle['errors'] == [] and cycle['counts']['failed'] == 0 for cycle in scans),
    no_completed_scan_public_sends=bool(scans) and all(cycle['counts']['posted'] == 0 and cycle['own_posts'] == 0
                                                  and cycle['followups'] == 0 and cycle['counts']['social_posted'] == 0 for cycle in scans),
)
snapshot = dict(observed_at=NOW.isoformat(), observed_at_vn=NOW.astimezone(VN).isoformat(),
                scope='Read-only resume verification; no process/config/schema/public mutation', checks=checks,
                growth=growth, heartbeat=heartbeat, effective=effective, release_hashes_match=release,
                protected_hashes_match=protected, other_processes_unchanged=other_processes_unchanged,
                row2622=dict(id=held['id'], status=held['status'], account=held['account'], posted_at=held['posted_at'], sha256=held_hash),
                schema=schema, growth_counts=counts, cycles=cycles, logs=logs,
                tests=dict(reused_verified_release=True, modules=verification['modules'], failures=verification['failures']),
                limitations=['Flags off: new social/editorial lanes have no live execution proof.',
                             'No customer/order database queried; customers=null is unmeasured.',
                             'No human corpus review, live-model shadow, role expansion, or public pilot claimed.'])
(EVIDENCE / 'runtime-verification.json').write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + '\n')
print(json.dumps(dict(observed_at_vn=snapshot['observed_at_vn'], checks=checks, growth=growth,
                      heartbeat=heartbeat, completed_scans=scans, stderr=logs[growth['err_log']]), ensure_ascii=False, indent=2))
raise SystemExit(0 if all(checks.values()) else 1)

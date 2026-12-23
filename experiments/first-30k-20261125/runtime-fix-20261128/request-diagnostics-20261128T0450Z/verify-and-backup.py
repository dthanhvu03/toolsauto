import ast
import contextlib
import hashlib
import io
import json
import shutil
import socket
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import psutil
import pytest


ROOT = Path('/home/vu/toolsauto')
OUT = Path(__file__).resolve().parent
SOURCES = [
    'experiments/first-30k-20261125/agent_tick.py',
    'experiments/first-30k-20261125/morning_agents.py',
    'tests/test_morning_shift.py',
    'experiments/first-30k-20261125/morning_shift.py',
    'experiments/first-30k-20261125/continuous.py',
]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(name, value):
    (OUT / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def morning_processes():
    found = []
    for process in psutil.process_iter(['pid', 'cmdline', 'create_time']):
        if any(str(arg).endswith('/morning_shift.py') or str(arg) == 'morning_shift.py'
               for arg in process.info['cmdline'] or []):
            found.append(process.info)
    return found


source_hashes = {name: sha(ROOT / name) for name in SOURCES}
save('source-hashes.json', source_hashes)
for name in SOURCES:
    ast.parse((ROOT / name).read_text(encoding='utf-8'))
attempts = []


def deny_connection(*args, **kwargs):
    attempts.append('socket')
    raise AssertionError('socket connection denied by verification runner')


socket.socket.connect = deny_connection
socket.socket.connect_ex = deny_connection
captured = io.StringIO()
with contextlib.redirect_stdout(captured):
    result = pytest.main([
        'tests/test_morning_shift.py', 'tests/test_threads_growth.py',
        'tests/test_first30k_continuous.py', '-q', '-p', 'no:cacheprovider', '--tb=short',
    ])
output = captured.getvalue() + f'SOCKET_ATTEMPTS={len(attempts)}\nAST_PARSE=PASS\n'
(OUT / 'suite-output.txt').write_text(output, encoding='utf-8')
save('suite-result.json', {'exit_code': int(result), 'socket_attempts': len(attempts),
                          'source_hashes': source_hashes})
print(output, end='')
assert int(result) == 0 and not attempts
assert source_hashes == {name: sha(ROOT / name) for name in SOURCES}
assert not morning_processes(), 'Morning writer is active'
backup = OUT / 'backup'
backup.mkdir(exist_ok=False)
manifest = {'at': datetime.now(timezone.utc).isoformat(), 'processes': [], 'files': []}
for name in ['storage/db/config/morning_shift_state.json',
             'experiments/first-30k-20261125/continuous-state.json',
             'experiments/first-30k-20261125/continuous-policy.json']:
    source = ROOT / name
    target = backup / source.name
    shutil.copyfile(source, target)
    assert source.read_bytes() == target.read_bytes()
    json.loads(target.read_text(encoding='utf-8'))
    manifest['files'].append({'source': name, 'backup': str(target.relative_to(ROOT)),
                              'bytes': target.stat().st_size, 'sha256': sha(target)})
source_db = ROOT / 'storage/data/threads_growth.sqlite'
target_db = backup / source_db.name
with sqlite3.connect(f'file:{source_db}?mode=ro', uri=True) as source:
    with sqlite3.connect(target_db) as target:
        source.backup(target)
with sqlite3.connect(f'file:{target_db}?mode=ro', uri=True) as check:
    quick = check.execute('PRAGMA quick_check').fetchone()[0]
    tables = check.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
assert quick == 'ok'
assert not morning_processes()
manifest['sqlite'] = {'source': str(source_db.relative_to(ROOT)),
                      'backup': str(target_db.relative_to(ROOT)), 'sha256': sha(target_db),
                      'bytes': target_db.stat().st_size, 'quick_check': quick, 'tables': tables}
save('backup-verification.json', manifest)
print(json.dumps({'BACKUP': 'PASS', 'sqlite_quick_check': quick, 'tables': tables,
                  'morning_processes': [], 'source_hashes_unchanged': True}))

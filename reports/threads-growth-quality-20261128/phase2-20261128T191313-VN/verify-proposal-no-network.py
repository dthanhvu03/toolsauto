"""Phase2: tests with real socket connections forbidden; temporary SQLite/browser fakes only."""
import os
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))
attempts = []

def deny_connection(*args, **kwargs):
    attempts.append("socket connection attempted")
    raise AssertionError("real socket connections forbidden in phase2 verification")

socket.socket.connect = deny_connection
socket.socket.connect_ex = deny_connection
socket.create_connection = deny_connection
import importlib
import importlib.util
proposal = Path(__file__).resolve().parent / "proposal-only"
package = importlib.import_module("app.features.threads.growth")
for short in ("browser", "worker"):
    name = "app.features.threads.growth." + short
    spec = importlib.util.spec_from_file_location(name, proposal / (short + ".py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    setattr(package, short, module)
    spec.loader.exec_module(module)
print("PROPOSAL_ONLY_OVERLAY=browser.py,worker.py; APPLICATION_BROWSER_UNCHANGED", flush=True)

import pytest

args = sys.argv[1:] or ["tests/test_threads_growth.py", "-q", "-p", "no:cacheprovider", "--tb=short"]
result = pytest.main(args)
print("SOCKET_CONNECT_ATTEMPTS=" + str(len(attempts)))
print("VERIFY_EXIT=" + str(int(result)))
sys.exit(int(result) if result else bool(attempts))

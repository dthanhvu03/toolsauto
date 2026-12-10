import contextlib
import io
import json
import socket
from pathlib import Path

import pytest


PROOF = Path("experiments/first-30k-20261125/runtime-fix-20261128")
attempts = []


def deny_connection(*args, **kwargs):
    attempts.append(type(args[0]).__name__ if args else "socket")
    raise AssertionError("socket connection denied by verification runner")


socket.socket.connect = deny_connection
socket.socket.connect_ex = deny_connection
captured = io.StringIO()
with contextlib.redirect_stdout(captured):
    result = pytest.main([
        "tests/test_morning_shift.py",
        "tests/test_threads_growth.py",
        "tests/test_first30k_continuous.py",
        "-q", "-p", "no:cacheprovider", "--tb=short",
    ])
output = captured.getvalue()
(PROOF / "suite-output.txt").write_text(output + f"SOCKET_ATTEMPTS={len(attempts)}\n", encoding="utf-8")
(PROOF / "suite-result.json").write_text(json.dumps({
    "pytest_args": [
        "tests/test_morning_shift.py", "tests/test_threads_growth.py",
        "tests/test_first30k_continuous.py", "-q", "-p", "no:cacheprovider", "--tb=short",
    ],
    "exit_code": int(result),
    "socket_attempts": len(attempts),
}, separators=(",", ":")) + "\n", encoding="utf-8")
print(output, end="")
print(f"SOCKET_ATTEMPTS={len(attempts)}")
raise SystemExit(int(result) or bool(attempts))

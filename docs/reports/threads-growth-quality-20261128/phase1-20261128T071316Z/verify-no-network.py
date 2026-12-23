from pathlib import Path
import socket
import sys
import pytest
attempts = []
def blocked(*args, **kwargs):
    attempts.append('connect')
    raise AssertionError('Network blocked during PLAN-200 software verification')
socket.socket.connect = blocked
socket.socket.connect_ex = blocked
socket.create_connection = blocked
args = ['tests/test_threads_growth.py', '-q', '-p', 'no:cacheprovider', '--tb=short']
print('PYTEST_ARGS=' + ' '.join(args), flush=True)
code = pytest.main(args)
print('SOCKET_CONNECT_ATTEMPTS=' + str(len(attempts)), flush=True)
sys.exit(code if code else (1 if attempts else 0))

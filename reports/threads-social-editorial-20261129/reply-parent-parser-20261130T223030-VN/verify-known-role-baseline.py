from pathlib import Path
import ast,os,socket,sys
R=Path('/home/vu/toolsauto');os.chdir(R);sys.path.insert(0,str(R));attempts=[]
def deny(*args,**kwargs):
 attempts.append(1);raise AssertionError('Real socket forbidden')
socket.socket.connect=deny;socket.socket.connect_ex=deny;socket.create_connection=deny
from app.features.threads.growth import browser
import pytest
E=Path(__file__).parent;tree=ast.parse((E/'before/browser.py').read_text());old=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='_reply_observation');ns=dict(browser.__dict__);exec(compile(ast.fix_missing_locations(ast.Module(body=[old],type_ignores=[])),'original-method-baseline','exec'),ns);browser.GrowthBrowser._reply_observation=ns['_reply_observation'];result=pytest.main(['tests/test_threads_growth.py::test_checkpoint_safeguards_1411','-q','-p','no:cacheprovider','--tb=short']);print('PREPATCH_METHOD_BASELINE=True');print('SOCKET_CONNECT_ATTEMPTS='+str(len(attempts)));print('VERIFY_EXIT='+str(int(result)));sys.exit(int(result) if result else bool(attempts))

from pathlib import Path
import importlib
import importlib.util
import socket
from types import SimpleNamespace
import sys
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
attempts = []
def deny(*args, **kwargs):
    attempts.append(True)
    raise AssertionError("network forbidden")
socket.socket.connect = deny
socket.socket.connect_ex = deny
socket.create_connection = deny
name = "app.features.threads.growth.browser"
spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parent / "proposal-only/browser.py")
module = importlib.util.module_from_spec(spec)
sys.modules[name] = module
setattr(importlib.import_module("app.features.threads.growth"), "browser", module)
spec.loader.exec_module(module)
class Page:
    def __init__(self, failure):
        self.failure = failure
        self.mouse = self
    def read(self, operation):
        if self.failure == operation:
            raise RuntimeError("simulated " + operation)
        return []
    def goto(self, *args, **kwargs):
        return self.read("goto")
    def evaluate(self, *args, **kwargs):
        return self.read("dom")
    def eval_on_selector_all(self, *args, **kwargs):
        return ['{"text_post_app_info":'] if self.failure == "json" else self.read("embedded")
    def wheel(self, *args):
        return self.read("scroll")
def reader(failure):
    b = module.GrowthBrowser.__new__(module.GrowthBrowser)
    b._payloads = []
    b.adapter = SimpleNamespace(page=Page(failure))
    b.own_handle = lambda: "us28qt"
    b._pause = lambda *args: None
    return b
for failure in ("goto", "embedded", "dom", "json", "scroll"):
    assert reader(failure)._find_own_post("toan bo noi dung hop le") is None
    try:
        reader(failure)._find_own_post("toan bo noi dung hop le", strict=True)
    except (RuntimeError, ValueError):
        pass
    else:
        raise AssertionError("strict reader swallowed " + failure)
assert reader(None)._find_own_post("toan bo noi dung hop le", strict=True) is None
assert not attempts
print("DEFAULT_READER_FALLBACKS_PRESERVED=5/5")
print("STRICT_SYNCHRONOUS_ERRORS_PROPAGATE=5/5")
print("SUCCESSFUL_EMPTY_READ_STILL_NONE=PASS")
print("SOCKET_CONNECT_ATTEMPTS=0")

"""Xem một module đã chia nhiều file như một module (PLAN-301): đọc tên ở file nào cũng được, monkeypatch thì thay ở
mọi file đang dùng tên đó."""
import importlib
import pkgutil


class Parts:
    def __init__(self, entry: str, package: str):
        pkg = importlib.import_module(package)
        found = [importlib.import_module(entry), *(importlib.import_module(f"{package}.{m.name}") for m in pkgutil.iter_modules(pkg.__path__))]
        object.__setattr__(self, "_modules", found)

    def _having(self, name: str) -> list:
        found = [m for m in self._modules if name in vars(m)]
        if not found:
            raise AttributeError(f"không file nào có {name}")
        return found

    def __getattr__(self, name: str):
        return vars(self._having(name)[0])[name]

    def __setattr__(self, name: str, value) -> None:
        for module in self._having(name):
            setattr(module, name, value)

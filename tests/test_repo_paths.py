"""PLAN-262: package nằm trong ``apps/`` — đường dẫn tính theo ``__file__`` phải ra đúng chỗ.

Lỗi dễ gặp nhất khi đổi cấu trúc: ``Path(__file__).parents[N]`` trước đây ra gốc kho, nay dừng ở ``apps/``
(thiếu một cấp) ⇒ bot đọc / tạo ``apps/storage/…`` — DB rỗng, như mất hết dữ liệu khách.
Test đọc tĩnh mọi file trong ``apps/``: đích phải nằm trong package của file, hoặc đúng gốc kho.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APPS = ROOT / "apps"

PATH_RE = re.compile(r"Path\(\s*__file__\s*\)((?:\.(?:resolve|absolute)\(\))*)((?:\.parent(?![s\w]))*)(?:\.parents\[(\d+)\])?")
DIRNAME_RE = re.compile(r"((?:os\.path\.dirname\(\s*)+)(?:os\.path\.(?:abspath|realpath)\(\s*__file__\s*\)|__file__)")


def _targets(py: Path):
    src = py.read_text(encoding="utf-8")
    for m in PATH_RE.finditer(src):
        up = m.group(2).count(".parent") + (int(m.group(3)) + 1 if m.group(3) is not None else 0)
        if up:
            yield m.group(0), py.parents[up - 1] if up - 1 < len(py.parents) else None
    for m in DIRNAME_RE.finditer(src):
        up = m.group(1).count("os.path.dirname(")
        yield m.group(0), py.parents[up - 1] if up - 1 < len(py.parents) else None


def test_paths_from_file_land_inside_package_or_at_repo_root():
    bad = []
    for py in APPS.rglob("*.py"):
        if "node_modules" in py.parts:
            continue
        package = APPS / py.relative_to(APPS).parts[0]
        for expr, target in _targets(py):
            ok = target is not None and (target == ROOT or target == package or package in target.parents)
            # ``apps/`` chỉ hợp lệ khi để chèn vào sys.path (script chạy thẳng không cần PYTHONPATH=apps).
            ok = ok or (target == APPS and "sys.path.insert(0, str(_root))" in py.read_text(encoding="utf-8"))
            if not ok:
                bad.append(f"{py.relative_to(ROOT)}: {expr} → {target}")
    assert not bad, "đường dẫn theo __file__ lệch cấp:\n" + "\n".join(bad)


def test_no_package_left_at_repo_root():
    for old in ("app", "cashback_bot", "store_bot", "xe_tet", "web", "frontend", "chrome_extension"):
        assert not (ROOT / old / "__init__.py").exists() and not (ROOT / old / "package.json").exists(), old


def test_adapter_class_cu_trong_db_van_nap_duoc():
    """DB thật còn ``app.features.*.adapter.*`` (migration P037) — bộ nạp phải đổi sang ``toolsauto.``."""
    from toolsauto.core.workflow_registry import _module_path

    assert _module_path("app.features.facebook.adapter.FacebookAdapter") == "toolsauto.features.facebook.adapter.FacebookAdapter"
    assert _module_path("toolsauto.adapters.generic.GenericAdapter") == "toolsauto.adapters.generic.GenericAdapter"


def test_runtime_data_paths_live_under_storage():
    """PLAN-263: DB bot, sao lưu và log nằm trong ``storage/`` — code còn trỏ ``data/…`` / ``logs/…`` ở gốc kho sẽ
    tạo DB rỗng ở chỗ cũ (như mất dữ liệu khách) hoặc ghi log ra nơi không ai xoay."""
    import re

    old = re.compile(
        r"(?<![\w/\-])(?:\./)?data/(?:cashback|store\.sqlite|threads_growth|backups|auto_publisher)"
        r"|(?<![\w/\-.])(?:\./)?logs/[a-z_]+\.log"
        r"|(?<!\"storage\" )/ \"data\"(?: /|\))|(?<!\"storage\" )(?<!\"\.pm2\" )/ \"logs\"(?: /|\)|$)"
    )
    bad = []
    for base in (APPS, ROOT / "scripts", ROOT / "deploy"):
        for path in base.rglob("*"):
            rel = path.relative_to(ROOT).as_posix()
            if (not path.is_file() or path.suffix not in {".py", ".sh", ".service", ".timer", ".js", ".mjs"}
                    or "node_modules" in path.parts or "/archive/" in rel or "/legacy/" in rel or "/static/" in rel
                    or rel.startswith(("apps/xe_tet/", "deploy/cutover_"))):  # xe_tet có data/ riêng trong package
                continue
            for number, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                if old.search(line) and "LEGACY_" not in line:
                    bad.append(f"{rel}:{number}: {line.strip()[:120]}")
    assert not bad, "đường dẫn dữ liệu chạy còn ở gốc kho:\n" + "\n".join(bad)

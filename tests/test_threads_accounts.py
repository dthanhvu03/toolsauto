"""Tài khoản Threads khai trong một file, chốt an toàn theo quyền của tài khoản (PLAN-299). Không gọi mạng."""
import ast
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from toolsauto.features.threads.growth import config, customer_agents, editorial, floor_agent

ROOT = Path(__file__).resolve().parents[1]
GROWTH = ROOT / "apps/toolsauto/features/threads/growth"


def _fresh(path, code: str):
    """Nạp config trong tiến trình mới với file tài khoản khác."""
    env = {**os.environ, "THREADS_GROWTH_ROLES_FILE": str(path), "PYTHONPATH": str(ROOT / "apps")}
    run = subprocess.run([sys.executable, "-c", "import json\nfrom toolsauto.features.threads.growth import config as c\n" + code],
                         env=env, capture_output=True, text=True, cwd=ROOT, timeout=60)
    assert run.returncode == 0, run.stderr[-800:]
    return json.loads(run.stdout.strip().splitlines()[-1])


SHOW = ("print(json.dumps([list(c.ACCOUNTS), c.DEFAULT_ACCOUNT, c.SOCIAL_ACCOUNT, c.FLOOR_ACCOUNT, "
        "[r.enabled for r in c.load_account_roles().values()]]))")


def test_ten_khai_trong_file_quyet_dinh_tai_khoan(tmp_path):
    path = tmp_path / "a.json"
    path.write_text(json.dumps({"ti": {"handle": "@shop.ti", "profile": "threads_ti", "enabled": True},
                                "teo": {"handle": "teo_89", "profile": "threads_teo", "primary": True, "social": True}}))
    assert _fresh(path, SHOW) == [["ti", "teo"], "teo", "teo", "", [True, False]]


@pytest.mark.parametrize("text", [None, "{hỏng", "[]", '{"ti": {"enabled": true}}'])
def test_chua_khai_hoac_khai_hong_thi_khong_tai_khoan_nao_chay(tmp_path, text):
    path = tmp_path / "a.json"
    if text is not None:
        path.write_text(text)
    assert _fresh(path, SHOW) == [["main"], "main", "", "", [False]]


def test_hai_tai_khoan_cung_co_quyen_thi_khong_ai_duoc(tmp_path):
    path = tmp_path / "a.json"
    path.write_text(json.dumps({k: {"handle": k, "profile": f"p_{k}", "social": True, "floor": True} for k in ("a1", "b2")}))
    assert _fresh(path, SHOW)[1:4] == ["a1", "", ""]


def test_khai_sai_hoac_trung_thi_bo_dong_do():
    good = {"handle": "ti", "profile": "p1"}
    got = config.parse_accounts({
        "ti": good, "trunghandle": {"handle": "TI", "profile": "p2"}, "trungprofile": {"handle": "x", "profile": "p1"},
        "Hoa": {"handle": "h", "profile": "p3"}, "leo": {"handle": "leo", "profile": "../p4"}, "thieu": {"handle": "t"}, "rac": 5,
        "chu": {"handle": "chu", "profile": "p5", "social": "true"}})
    assert list(got) == ["ti", "chu"]
    assert got["chu"].social is False, "chỉ true thật mới là có quyền"


def test_luu_vai_giu_nguyen_phan_khai_va_giu_lai_file_hong(tmp_path):
    path = tmp_path / "roles.json"
    config.save_account_role("anlinh", {"enabled": True}, path)
    data = json.loads(path.read_text())
    assert data["us28qt"] | {"handle": "us28qt", "profile": "instagram_5", "primary": True, "social": True} == data["us28qt"]
    assert data["anlinh"]["handle"] == "anlinh_08_10" and data["anlinh"]["floor"] is True and "social" not in data["anlinh"]
    assert config.parse_accounts(data) == config.ACCOUNTS
    path.write_text("{đang sửa dở")
    config.save_account_role("anlinh", {"enabled": False}, path)
    assert path.with_suffix(".hong").read_text() == "{đang sửa dở" and json.loads(path.read_text())["anlinh"]["enabled"] is False


def test_luu_vai_khong_xoa_tai_khoan_vua_them_tay(tmp_path):
    path = tmp_path / "roles.json"
    moi = {"handle": "teo_89", "profile": "threads_teo", "ghi_chu": "chờ restart"}
    path.write_text(json.dumps({"anlinh": {"handle": "anlinh_moi", "profile": "threads_anlinh"}, "teo": moi}))
    config.save_account_role("anlinh", {"enabled": True}, path)
    data = json.loads(path.read_text())
    assert data["teo"] == moi and data["anlinh"]["handle"] == "anlinh_moi" and data["anlinh"]["enabled"] is True


def test_ma_link_cu_khong_doi():
    assert config.account_code("threads_cb_save") == "threads_cb_save"
    assert config.code_map()["threads_ai_auto_anlinh"][2] == config.code_map()[config.CAPCUT_TRIAL_SOURCE][2] == "anlinh"
    assert floor_agent.ACCOUNT == "anlinh" and floor_agent.LINK.endswith("?start=threads_ai_auto_anlinh")
    assert floor_agent.OWN == {"us28qt", "anlinh", "anlinh_08_10"}
    assert customer_agents.ACCOUNT_LABELS == {"us28qt": "primary", "anlinh": "store"}


async def _editorial(account):
    return await editorial.generate_editorial(editorial.IDEAS[0], account=account)


def test_tai_khoan_khong_co_quyen_khong_viet_bai_duoc():
    import asyncio

    assert asyncio.run(_editorial("anlinh")) == (None, "editorial_not_authorized")


def test_khong_ghi_ten_tai_khoan_trong_code():
    found = []
    for path in GROWTH.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        docs = {id(node.body[0].value) for node in ast.walk(tree)
                if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body
                and isinstance(node.body[0], ast.Expr)}
        found += [f"{path.name}:{node.lineno}" for node in ast.walk(tree)
                  if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs
                  and any(name in node.value for name in ("us28qt", "anlinh", "instagram_5"))
                  and node.value != config.CAPCUT_TRIAL_SOURCE]
    assert not found

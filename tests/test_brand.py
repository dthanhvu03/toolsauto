"""PLAN-297: tên shop, tên miền, tên bot, link Zalo khai một lần trong .env."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import brand
from cashback import messages
from store.config import load_settings
from toolsauto.features.buffer import video_page
from toolsauto.features.threads.growth import config as growth

ROOT = Path(__file__).resolve().parents[1]
KEYS = ("STORE_SHOP_NAME", "STORE_BOT_USERNAME", "CASHBACK_BOT_USERNAME", "STORE_CASHBOT_USERNAME", "CASHBACK_ZALO_URL",
        "STORE_CASHBOT_ZALO_URL", "CASHBACK_ZALO_NAME", "SITE_NAME", "STORE_SITE_NAME", "SITE_DOMAIN")
BASE = {"STORE_BOT_TOKEN": "t", "STORE_ADMIN_IDS": "1"}


def _fresh(tmp_path: Path, dotenv: str = "", **env: str) -> dict:
    """Nạp lại brand.py ở thư mục riêng có .env riêng, không dính tên của máy này."""
    (tmp_path / "apps").mkdir(exist_ok=True)
    (tmp_path / "apps/brand.py").write_text((ROOT / "apps/brand.py").read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / ".env").write_text(dotenv, encoding="utf-8")
    code = ("import json, brand; print(json.dumps({k: sorted(v) if isinstance(v, frozenset) else v "
            "for k, v in vars(brand).items() if k.isupper() and not k.startswith('_')}))")
    clean = {k: v for k, v in os.environ.items() if k not in KEYS}
    out = subprocess.run([sys.executable, "-c", code], env={**clean, "PYTHONPATH": str(tmp_path / "apps"), **env},
                         capture_output=True, text=True, check=True, cwd=tmp_path)
    return json.loads(out.stdout)


def test_env_file_feeds_every_name(tmp_path):
    got = _fresh(tmp_path, "STORE_SHOP_NAME=Shop A & B\nSTORE_BOT_USERNAME=@shop_a_bot\nCASHBACK_BOT_USERNAME=hoan_a_bot\n"
                           "CASHBACK_ZALO_URL=https://zalo.me/123\nSITE_NAME=Deal A\nSITE_DOMAIN=https://A.example/x\n")
    assert got["SHOP_NAME"] == "Shop A & B" and got["SHOP_NAME_HTML"] == "Shop A &amp; B"
    assert got["STORE_BOT"] == "shop_a_bot" and got["CASHBACK_BOT"] == "hoan_a_bot"
    assert got["CASHBACK_ZALO_URL"] == "https://zalo.me/123" and got["SITE_NAME"] == "Deal A"
    assert got["SITE_URL"] == "https://a.example" and got["SITE_HOSTS"] == ["a.example", "www.a.example"]


def test_old_names_still_read_and_new_name_wins(tmp_path):
    old = "STORE_CASHBOT_USERNAME=cu_bot\nSTORE_SITE_NAME=Deal Cũ\n"
    assert _fresh(tmp_path, old)["CASHBACK_BOT"] == "cu_bot" and _fresh(tmp_path, old)["SITE_NAME"] == "Deal Cũ"
    assert _fresh(tmp_path, old + "CASHBACK_BOT_USERNAME=moi_bot\n")["CASHBACK_BOT"] == "moi_bot"
    assert _fresh(tmp_path, old, CASHBACK_BOT_USERNAME="env_bot")["CASHBACK_BOT"] == "env_bot"


def test_empty_env_has_sample_names_and_no_zalo(tmp_path):
    got = _fresh(tmp_path)
    assert got["SITE_URL"] == "https://example.com" and got["CASHBACK_ZALO_URL"] == "" and got["SHOP_NAME"]


def test_all_apps_share_one_source():
    settings = load_settings(dict(BASE))
    assert settings.cashbot_username == brand.CASHBACK_BOT and settings.bot_username == brand.STORE_BOT
    assert settings.site_hosts == brand.SITE_HOSTS and settings.site_name == brand.SITE_NAME
    assert load_settings({**BASE, "CASHBACK_BOT_USERNAME": "moi_bot", "STORE_CASHBOT_USERNAME": "cu_bot"}).cashbot_username == "moi_bot"
    assert messages.WEB_URL == video_page.SITE == brand.SITE_URL
    assert growth.STORE_WEB_URL == brand.SITE_URL + "/ai-store" and growth.CASHBOT_ZALO_URL == brand.CASHBACK_ZALO_URL


def test_no_brand_name_written_in_running_code():
    """Tên của chủ bot chỉ được nằm ở chú thích; code chạy phải lấy từ brand.py / .env."""
    names = re.compile("|".join(map(re.escape, (brand.STORE_BOT, brand.CASHBACK_BOT, brand.SITE_DOMAIN, brand.CASHBACK_ZALO_URL))))
    bad = []
    for path in [*ROOT.glob("apps/store/**/*.py"), *ROOT.glob("apps/cashback/**/*.py"), *ROOT.glob("apps/toolsauto/**/*.py"),
                 *(p for d in ("app", "components", "lib") for p in ROOT.glob(f"apps/web/{d}/**/*.ts*"))]:
        for line in path.read_text(encoding="utf-8").splitlines():
            if re.search(r"""["'`][^"'`]*(?:%s)""" % names.pattern, line) and not line.lstrip().startswith(("#", "//", '"""', "*")):
                bad.append(f"{path.relative_to(ROOT)}: {line.strip()[:80]}")
    assert bad == []


def test_ma_trang_khai_trong_env():
    assert brand.page_codes("tod:Tin Ở Đây, AL: An Linh,,thieu-ten:,khong-dau-hai-cham") == {"tod": "Tin Ở Đây", "al": "An Linh"}
    assert brand.page_codes("") == {}

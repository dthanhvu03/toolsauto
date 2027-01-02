"""
Cấu hình chung cho toàn bộ test.

Hai bức tường, cùng một lý do: **test không được chạm vào thế giới thật của Owner.**

1. ``LOG_DIR`` ra thư mục tạm — 2026-09-11 sáng, lần log tìm lỗi quét TikTok thì gặp toàn dòng
   ``@a: ERROR: boom`` do test sinh ra.
2. Telegram bị cắt hẳn — 2026-09-11 chiều, Owner nhận liên tiếp "Video sẵn sàng đăng tay
   #1 · 1,234 lượt xem · 4 KB" kèm nút Đã đăng: test import ``toolsauto.main`` ⇒ đăng ký kênh
   Telegram THẬT từ ``.env`` ⇒ mọi ``notify_*`` sau đó bắn thẳng vào chat Owner, kể cả file
   giả 4096 byte. Chặn ở HAI tầng: token rỗng trước khi ``toolsauto.config`` đọc ``.env``, và autouse
   fixture xoá kênh + chặn ``httpx`` trong ``telegram_client`` — phòng test nào đó tự
   ``register`` hay DB test có token.
3. File cookie Shopee ra thư mục tạm — 2026-10-23, test dán cookie của PLAN-065 gọi
   ``save_cookies()`` đường dẫn mặc định, ghi ``my_secret_token`` đè cookie Affiliate thật
   của Owner, bot báo ``30001 no login``.
"""
import ipaddress
import json
import logging
import os
import shutil
import socket
import tempfile

import pytest
from sqlalchemy import BigInteger
from sqlalchemy.ext.compiler import compiles

os.environ.setdefault("LOG_DIR", tempfile.mkdtemp(prefix="toolsauto-test-logs-"))
# `load_dotenv(override=False)` ⇒ đặt trước là .env không đè được.
os.environ["TELEGRAM_BOT_TOKEN"] = ""
os.environ["TELEGRAM_CHAT_ID"] = ""
# Khoá Buffer thật cũng không vào test (PLAN-261): test cần khoá thì tự đặt khoá giả.
os.environ["BUFFER_API_KEY"] = ""
os.environ["BUFFER_API_KEYS"] = ""
# Tên thương hiệu cố định cho test, không theo .env của máy (PLAN-297).
os.environ.update({
    "SHOPEE_AFFILIATE_ID": "12345678901", "CASHBACK_PAGE_CODES": "tod:Tin Ở Đây, al:An Linh", "STORE_SHOP_NAME": "AI Pass Store", "STORE_BOT_USERNAME": "aipass_shop_bot", "CASHBACK_BOT_USERNAME": "zt_shopee_bot",
    "CASHBACK_ZALO_URL": "https://zalo.me/2175525805361761559", "CASHBACK_ZALO_NAME": "Bot Săn Hoàn Tiền",
    "SITE_NAME": "Mộc Deal", "SITE_DOMAIN": "chondogiadung.id.vn",
})
# 5. DB ra file SQLite tạm — trước 23/12 (PLAN-261) test nào dùng thẳng `SessionLocal` là đọc / ghi Postgres
#    PRODUCTION trong .env. Gán cứng (không setdefault): shell có DATABASE_URL thật cũng không lọt vào test.
_TEST_DB_DIR = tempfile.mkdtemp(prefix="toolsauto-test-db-")
os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DB_DIR}/app.db"
# 6. storage/ ra thư mục tạm — file trạng thái thật (khoá / giờ nghỉ Buffer, cookie, cấu hình 9Router…) trong
#    storage/db/config từng lọt vào test và bị test ghi đè (PLAN-261). Máy CI không có storage/: nay hai bên giống nhau.
os.environ["STORAGE_DIR"] = os.path.join(_TEST_DB_DIR, "storage")

# 7. Hai tài khoản Threads cố định cho test, không theo file khai thật (PLAN-299).
_THREADS_ACCOUNTS = os.path.join(_TEST_DB_DIR, "threads_accounts.json")
with open(_THREADS_ACCOUNTS, "w", encoding="utf-8") as _f:
    json.dump({
        "us28qt": {"handle": "us28qt", "profile": "instagram_5", "primary": True, "social": True,
                   "enabled": True, "bots": ["cashbot", "ai_store"], "own_posts": True},
        "anlinh": {"handle": "anlinh_08_10", "profile": "threads_anlinh", "floor": True,
                   "enabled": False, "bots": ["ai_store"], "max_per_day": 8, "max_per_hour": 2},
    }, _f)
os.environ["THREADS_GROWTH_ROLES_FILE"] = _THREADS_ACCOUNTS

# Import sau khi đặt biến môi trường. Môi trường thiếu lõi app (venv riêng của bot trước PLAN-263): bỏ qua.
try:
    import toolsauto.core.database.models  # noqa: E402,F401  (đăng ký mọi bảng)
    from toolsauto.core.database.core import Base as _AppBase, engine as _app_engine  # noqa: E402
except ImportError:
    _AppBase = _app_engine = None


# Khoá chính BigInteger: Postgres tự tăng (BIGSERIAL), SQLite chỉ tự tăng khi cột là đúng «INTEGER PRIMARY KEY».
# DB test là SQLite nên dịch BigInteger thành INTEGER — chỉ trong tiến trình test, không đổi model (PLAN-261).
@compiles(BigInteger, "sqlite")
def _sqlite_bigint_as_integer(type_, compiler, **kw):
    return "INTEGER"


def pytest_sessionstart(session):
    """Tạo bảng trong DB tạm (bức tường 5)."""
    if _app_engine is None:
        return
    assert str(_app_engine.url).startswith("sqlite"), f"test không được chạy trên DB thật: {_app_engine.url!r}"
    _AppBase.metadata.create_all(_app_engine)


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(_TEST_DB_DIR, ignore_errors=True)


# 4. Mạng ra ngoài bị chặn ở tầng socket — test Buffer từng gọi API thật bằng key trong .env, đốt suất
#    của Owner. Chỉ cho loopback (Postgres/TestClient local) và unix socket. Test cần mạng thật:
#    đánh dấu `@pytest.mark.live` VÀ đặt RUN_LIVE_TESTS=1, không thì bị skip.
_REAL_CONNECT = socket.socket.connect
_REAL_CONNECT_EX = socket.socket.connect_ex
_NETWORK_ALLOWED = False


def _is_local(address) -> bool:
    if not isinstance(address, tuple) or not address:
        return True  # AF_UNIX path
    host = str(address[0]).split("%")[0]
    if host in ("localhost", ""):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class BlockedNetworkError(ConnectionRefusedError):
    """Lỗi kết nối như mất mạng thật (OSError): requests / httpx gói thành lỗi mạng, mã chạy thật xử lý như ngoài đời
    thay vì vỡ 500 vì RuntimeError lạ (PLAN-261)."""


def _check(address) -> None:
    if not _NETWORK_ALLOWED and not _is_local(address):
        raise BlockedNetworkError(
            f"Test đang gọi mạng THẬT tới {address!r} — mock lại, hoặc đánh dấu @pytest.mark.live."
        )


def _guarded_connect(self, address):
    _check(address)
    return _REAL_CONNECT(self, address)


def _guarded_connect_ex(self, address):
    _check(address)
    return _REAL_CONNECT_EX(self, address)


socket.socket.connect = _guarded_connect
socket.socket.connect_ex = _guarded_connect_ex


@pytest.fixture(autouse=True)
def _app_logs_reach_caplog(monkeypatch):
    """Import worker (maintenance, ai_reporter…) gọi ``setup_shared_logger("toolsauto")`` ⇒ ``propagate = False``:
    đúng khi chạy thật (log thẳng ra stdout PM2), nhưng trong test thì từ lúc đó ``caplog`` mất mọi log ``toolsauto.*``
    và test kiểm log đỏ tuỳ thứ tự chạy (PLAN-261). Bật lại propagate trong từng test; hết test tự trả về."""
    for name, item in list(logging.root.manager.loggerDict.items()):
        if (name == "toolsauto" or name.startswith("toolsauto.")) and isinstance(item, logging.Logger) and not item.propagate:
            monkeypatch.setattr(item, "propagate", True)
    yield


@pytest.fixture(autouse=True)
def _chan_mang_that(request):
    global _NETWORK_ALLOWED
    if request.node.get_closest_marker("live") is None:
        yield
        return
    if os.environ.get("RUN_LIVE_TESTS") != "1":
        pytest.skip("test gọi mạng thật — đặt RUN_LIVE_TESTS=1 để chạy")
    _NETWORK_ALLOWED = True
    try:
        yield
    finally:
        _NETWORK_ALLOWED = False


@pytest.fixture(autouse=True)
def _khong_gui_telegram_that(monkeypatch):
    from toolsauto.core.notifier import telegram_client
    from toolsauto.core.notifier.service import NotifierService

    monkeypatch.setattr(NotifierService, "_channels", [])

    def _chan(*a, **k):
        raise AssertionError("Test đang cố gọi Telegram THẬT — mock NotifierService/TelegramClient lại.")

    monkeypatch.setattr(telegram_client.httpx, "post", _chan)
    monkeypatch.setattr(telegram_client.httpx, "get", _chan)


@pytest.fixture(autouse=True)
def _viral_source_rest_file_tam(monkeypatch, tmp_path):
    """PLAN-161: trạng thái nghỉ của nguồn ghi vào file tạm, không đụng storage/db/config thật."""
    import toolsauto.config as app_config

    monkeypatch.setattr(app_config, "VIRAL_SOURCE_REST_FILE", tmp_path / "viral_source_rest.json")


@pytest.fixture(autouse=True)
def _buffer_cooldown_file_tam(monkeypatch, tmp_path):
    """Mốc 429 ghi vào file tạm; không để test khóa key thật trong storage/db/config."""
    from toolsauto.features.buffer import client as buffer_client
    from toolsauto.features.buffer import cooldown_store
    from toolsauto.features.buffer import manager as buffer_manager

    monkeypatch.setattr(cooldown_store, "PATH", tmp_path / "buffer_cooldown.json")
    monkeypatch.setattr(buffer_manager, "CHANNELS_FILE", tmp_path / "buffer_channels.json")
    # Guard sạch thì request mock đi qua thật; bỏ giãn 5 giây. Test cần giãn tự đặt lại.
    monkeypatch.setattr(buffer_client, "MIN_REQUEST_INTERVAL_SEC", 0)
    buffer_client._KEY_GUARD.clear()
    yield
    buffer_client._KEY_GUARD.clear()


@pytest.fixture(autouse=True)
def _clean_buffer_cluster_state():
    """Autouse fixture ensuring clean in-memory buffer cluster state across all test suites."""
    import requests

    orig_post = requests.post
    orig_get = requests.get
    try:
        from toolsauto.features.buffer.cluster_router import reset_cluster_cache
        from toolsauto.features.buffer.manager import reset_buffer_manager
        reset_cluster_cache()
        reset_buffer_manager()
    except (ImportError, AttributeError):
        pass
    try:
        yield
    finally:
        requests.post = orig_post
        requests.get = orig_get
        try:
            from toolsauto.features.buffer.cluster_router import reset_cluster_cache
            from toolsauto.features.buffer.manager import reset_buffer_manager
            reset_cluster_cache()
            reset_buffer_manager()
        except (ImportError, AttributeError):
            pass


@pytest.fixture(autouse=True)
def _khong_ghi_cookie_shopee_that(monkeypatch, tmp_path):
    from cashback import shopee_cookie

    monkeypatch.setattr(shopee_cookie, "DEFAULT_COOKIE_PATH", tmp_path / "shopee_affiliate_cookies.json")


# PLAN-261: trên CI (máy sạch, không .env / dữ liệu thật) các test trong ci_known_failures.txt đang đỏ sẵn.
# Đánh xfail không strict: vẫn chạy, đỏ không chặn CI, test MỚI đỏ vẫn chặn. Máy thật không đổi gì.
_KNOWN_FAILURES_FILE = os.path.join(os.path.dirname(__file__), "ci_known_failures.txt")


def pytest_collection_modifyitems(config, items):
    if os.environ.get("CI", "").lower() != "true" or not os.path.isfile(_KNOWN_FAILURES_FILE):
        return
    with open(_KNOWN_FAILURES_FILE, encoding="utf-8") as handle:
        known = {line.strip() for line in handle if line.strip() and not line.startswith("#")}
    mark = pytest.mark.xfail(reason="đỏ sẵn trên CI sạch (tests/ci_known_failures.txt)", strict=False)
    for item in items:
        if item.nodeid.split("[", 1)[0] in known:
            item.add_marker(mark)

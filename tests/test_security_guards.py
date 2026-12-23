"""Guards for health/auth hardening."""
from pathlib import Path

MAIN_PY = Path(__file__).resolve().parents[1] / "apps" / "toolsauto" / "main.py"
HEALTH_PY = Path(__file__).resolve().parents[1] / "apps" / "toolsauto" / "platform" / "health" / "router.py"
STRATEGIC_PY = Path(__file__).resolve().parents[1] / "apps" / "toolsauto" / "core" / "strategic.py"


def test_health_prefix_not_fully_public():
    src = MAIN_PY.read_text(encoding="utf-8")
    assert 'allowed_prefixes = ("/health"' not in src
    assert "/health/gemini/cookie-sync" in src
    assert 'public_exact' in src


def test_cookie_sync_has_no_hardcoded_default_secret():
    src = HEALTH_PY.read_text(encoding="utf-8")
    assert "vuxuandao2026" not in src
    assert "COOKIE_SYNC_SECRET is not configured" in src


def test_strategic_platform_filter_parameterized():
    src = STRATEGIC_PY.read_text(encoding="utf-8")
    assert "WHERE platform = '{platform}'" not in src
    assert 'platform_filter = "WHERE platform = :platform"' in src


def test_health_details_need_a_session_but_liveness_stays_public(monkeypatch):
    """PLAN-261: /health/json và /health/ui lộ tên tài khoản, trạng thái đăng nhập → cần phiên.
    /health chưa đăng nhập chỉ trả {"status": "ok"} (scripts/ta.sh dùng để đo sống)."""
    from fastapi.testclient import TestClient

    from toolsauto.core.observability.health import HealthService
    from toolsauto.main import app
    from tests.auth_helpers import login

    calls = []
    monkeypatch.setattr(HealthService, "get_system_health", lambda db: calls.append(1) or {"status": "ok", "accounts": ["secret"]})
    client = TestClient(app)
    assert client.get("/health/json").status_code == 401
    assert client.get("/health/ui", headers={"accept": "application/json"}).status_code == 401
    bare = client.get("/health")
    assert bare.status_code == 200 and bare.json() == {"status": "ok"}
    assert calls == [], "chưa đăng nhập thì không chạy truy vấn sức khoẻ"

    login(client)
    assert client.get("/health/json").json()["accounts"] == ["secret"]
    monkeypatch.setattr("toolsauto.platform.health.router.templates.TemplateResponse",
                        lambda name, ctx: __import__("fastapi").responses.HTMLResponse("<p>trang sức khoẻ</p>"))
    assert client.get("/health").text == "<p>trang sức khoẻ</p>"

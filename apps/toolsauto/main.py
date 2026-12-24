from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles



# Ensure models are loaded (relationships, mappers)
from toolsauto.core.database import models  # noqa: F401

# Schema: apply migrations with `python manage.py db upgrade` (Alembic), not at startup.

# Setup Logging
from toolsauto.utils.logger import setup_shared_logger
logger = setup_shared_logger(__name__ if __name__ != "__main__" else "fastapi")

# Import routers
# Core & Platform Routers
from toolsauto.platform.auth import router as auth
from toolsauto.platform.dashboard_shell import router as dashboard
from toolsauto.platform.dashboard_shell.old_links import new_address
from toolsauto.platform import settings_api
from toolsauto.platform import admin_api
from toolsauto.platform.doctype_api import router as doctype_api
from toolsauto.platform.health import router as health
from toolsauto.core.db_admin import router as database
from toolsauto.core.compliance import router as compliance
from toolsauto.core.ai import router as ai

# Feature Routers
from toolsauto.features.jobs import router as jobs
from toolsauto.features.cashback_insights import router as cashback_insights
from toolsauto.features.bot_users import router as bot_users
from toolsauto.features.bots_finance import router as bots_finance
from toolsauto.features.system_panel import router as system_panel
from toolsauto.features.system_panel import worker_router as worker
from toolsauto.features.system_panel import ai_studio_router as ai_studio
from toolsauto.features.telegram_bot import router as telegram
from toolsauto.features.buffer import router as buffer_media
from toolsauto.features.buffer.cluster_router import router as buffer_cluster
from toolsauto.features.buffer.keys_ui import router as buffer_keys
from toolsauto.features.viral_intake import router as viral
from toolsauto.features.viral_intake import intro_router as viral_intros
from toolsauto.features.studio import router as studio
from toolsauto.features.threads.growth import router as threads_growth
from toolsauto.core.notifier.service import NotifierService, TelegramNotifier
import toolsauto.config as config
from toolsauto.bootstrap_hooks import register_feature_hooks

register_feature_hooks()

app = FastAPI(
    title="Auto Publisher Dashboard",
    docs_url=None,
    redoc_url=None,
    openapi_url=None
)

# Register Telegram Notifier when configured (no default secrets in config)
if config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID:
    NotifierService.register(TelegramNotifier(config.TELEGRAM_BOT_TOKEN, config.TELEGRAM_CHAT_ID))


@app.on_event("startup")
def _load_runtime_settings_on_startup():
    """Apply DB overrides (Telegram / Gemini / …) so web process matches Settings UI."""
    try:
        from toolsauto.core.database.core import SessionLocal
        from toolsauto.core.settings import load_runtime_settings_into_process

        with SessionLocal() as db:
            load_runtime_settings_into_process(db)
    except Exception:
        logger.exception("startup: load_runtime_settings_into_process failed")

# Include routers
app.include_router(auth.router)
app.include_router(dashboard.router)
app.include_router(settings_api.router)
app.include_router(admin_api.router)
app.include_router(jobs.router)
app.include_router(worker.router)
app.include_router(health.router)
app.include_router(telegram.router)
app.include_router(viral_intros.router)
app.include_router(viral.router)
app.include_router(studio.router)
app.include_router(threads_growth.router)
app.include_router(doctype_api.router)
app.include_router(buffer_media.router)
app.include_router(buffer_cluster)
app.include_router(buffer_keys)
app.include_router(system_panel.router)
app.include_router(cashback_insights.router)
app.include_router(bot_users.router)
app.include_router(bots_finance.router)
app.include_router(compliance.router)
app.include_router(database.router)
app.include_router(ai.router)
app.include_router(ai_studio.router)

# Static assets (SaaS UI CSS, etc.)
app.mount("/static", StaticFiles(directory=str(config.BASE_DIR / "apps" / "toolsauto" / "static")), name="static")
config.THUMB_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/thumbnails", StaticFiles(directory=str(config.THUMB_DIR)), name="thumbnails")

from fastapi.responses import JSONResponse, RedirectResponse
from fastapi import Request
from itsdangerous import URLSafeTimedSerializer

@app.middleware("http")
async def old_links_middleware(request: Request, call_next):
    """Link trang cũ mở thẳng màn mới. Khai báo trước lớp đăng nhập nên chỉ chạy khi đã có phiên."""
    if request.method == "GET" and "text/html" in request.headers.get("accept", ""):
        target = new_address(request.url.path, request.query_params)
        if target:
            return RedirectResponse(url=target, status_code=302)
    return await call_next(request)

@app.middleware("http")
async def cookie_auth_middleware(request: Request, call_next):
    path = request.url.path
    
    # Public paths (no session). Gemini login/ping require auth; cookie-sync uses X-Api-Secret.
    # PLAN-261: /health/json và /health/ui lộ tên tài khoản, trạng thái đăng nhập, số job → cần phiên.
    # Riêng /health: chưa đăng nhập chỉ nhận {"status": "ok"} (scripts/ta.sh, máy đo sống/chết).
    public_exact = {
        "/health/gemini/cookie-sync",
        "/logout",  # chỉ xoá cookie — phiên hết hạn vẫn đăng xuất được (trước bị 401, nút bấm không làm gì)
        "/manifest.json",
        "/sw.js",
    }
    public_prefixes = (
        "/static",
        "/login",
        "/favicon.ico",
        "/buffer-media/",  # signed per-file URL (buffer/router.py) — Buffer servers fetch it without a session
        "/manifest.json",
        "/sw.js",
    )
    if path in public_exact or any(path.startswith(p) for p in public_prefixes):
        return await call_next(request)
        
    token = request.cookies.get("session_token")
    is_authenticated = False
    
    if token:
        try:
            # Re-read secret key from config directly inside middleware 
            signer = URLSafeTimedSerializer(config.SECRET_KEY)
            # max_age=604800 (7 days)
            payload = signer.loads(token, max_age=604800)
            if payload.get("user") == "admin":
                is_authenticated = True
                request.state.user = payload
        except Exception:
            # Invalid or expired token
            pass
            
    if is_authenticated:
        return await call_next(request)

    if path == "/health":
        return JSONResponse(content={"status": "ok"})

    # Unauthenticated handling
    accept = request.headers.get("accept", "")
    if "text/html" in accept and request.method == "GET":
        return RedirectResponse(url="/login")
        
    return JSONResponse(
        content={"ok": False, "message": "Unauthorized or Session Expired"},
        status_code=401
    )
@app.middleware("http")
async def _inject_now_ts(request, call_next):
    import time as _time
    request.state.now_ts = int(_time.time())
    return await call_next(request)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)

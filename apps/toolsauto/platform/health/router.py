from fastapi import APIRouter, Depends, Request, HTTPException, Header
from sqlalchemy.orm import Session
import time
import logging
import secrets
from toolsauto.core.database.core import get_db
from toolsauto.core.observability.health import HealthService
import toolsauto.config as config

router = APIRouter(prefix="/health", tags=["health"])
logger = logging.getLogger(__name__)

_last_worker_down_alert = 0

@router.get("/json")
def health_check_json(db: Session = Depends(get_db)):
    global _last_worker_down_alert
    try:
        health = HealthService.get_system_health(db)
        worker_hb_age = health.get("worker", {}).get("heartbeat_age_seconds", 0)
        now_ts = int(time.time())
        if worker_hb_age > 300 and (now_ts - _last_worker_down_alert) > 1800:
            HealthService.notify_worker_down()
            _last_worker_down_alert = now_ts
        return health
    except Exception as e:
        logger.error(f"Health check failed: {e}")
        return {"status": "error", "error": str(e)}

@router.post("/gemini/cookie-sync")
async def cookie_sync(request: Request, x_api_secret: str = Header(None)):
    expected_secret = getattr(config, "COOKIE_SYNC_SECRET", "") or ""
    if not expected_secret:
        raise HTTPException(
            status_code=503,
            detail="COOKIE_SYNC_SECRET is not configured",
        )
    if not x_api_secret or not secrets.compare_digest(x_api_secret, expected_secret):
        raise HTTPException(status_code=403, detail="Invalid API Secret")
    try:
        cookies = await request.json()
        HealthService.sync_cookies(cookies)
        logger.info("✅ Đã nhận và cập nhật Cookie Gemini mới từ Chrome Extension!")
        return {"status": "success", "message": "Cookies synced successfully"}
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Lỗi khi xử lý cookie sync từ Extension: %s", e)
        raise HTTPException(status_code=400, detail=str(e))

@router.get("")
def liveness() -> dict:
    """Máy đo sống / chết (scripts/ta.sh, scripts/ops_alert.py). Chi tiết ở /health/json và màn «Máy chủ»."""
    return {"status": "ok"}

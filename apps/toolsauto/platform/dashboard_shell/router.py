"""Trang quản trị /console (bản dựng của apps/console). Trang cũ /app/... đã gỡ (PLAN-301): old_links.py đưa sang màn mới."""
from fastapi import APIRouter
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse

import toolsauto.config as config

router = APIRouter()

_CONSOLE_INDEX = config.BASE_DIR / "apps" / "toolsauto" / "static" / "console" / "index.html"


@router.get("/")
@router.get("/app")
@router.get("/app/dashboard")
def home() -> RedirectResponse:
    return RedirectResponse(url="/console", status_code=302)


@router.get("/console", response_class=HTMLResponse)
@router.get("/console/{rest:path}", response_class=HTMLResponse)
def console_spa(rest: str = ""):
    """Mọi đường con đều trả cùng một trang; React Router lo phần còn lại."""
    if not _CONSOLE_INDEX.is_file():
        return HTMLResponse(
            "<p>Trang quản trị chưa được build. Chạy <code>npm run build</code> trong <code>apps/console</code>.</p>",
            status_code=503,
        )
    return FileResponse(_CONSOLE_INDEX, media_type="text/html", headers={"Cache-Control": "no-cache"})

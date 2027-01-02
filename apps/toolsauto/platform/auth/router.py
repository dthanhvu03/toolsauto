from fastapi import APIRouter, Request, Form
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from itsdangerous import URLSafeTimedSerializer
import toolsauto.config as config
import secrets
import threading
import time

router = APIRouter(tags=["auth"])

# Màn đăng nhập nằm trong bản dựng của apps/console (pages/Login.tsx), chung nút và màu với trang quản trị.
_CONSOLE_INDEX = config.BASE_DIR / "apps" / "toolsauto" / "static" / "console" / "index.html"

# Chưa có bản dựng thì vẫn phải đăng nhập được.
_LOGIN_FORM = """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Đăng nhập</title>
<form method="post" action="/login"><p><label>Tên đăng nhập <input name="username" autocomplete="username"></label></p>
<p><label>Mật khẩu <input type="password" name="password" autocomplete="current-password"></label></p>
<button>Đăng nhập</button></form><p>Trang quản trị chưa được build: chạy <code>npm run build</code> trong <code>apps/console</code>.</p>"""

# Brute-force guard: per client IP, at most LOGIN_MAX_FAILURES wrong passwords in LOGIN_WINDOW_SECONDS.
LOGIN_MAX_FAILURES = 5
LOGIN_WINDOW_SECONDS = 15 * 60
_login_failures: dict = {}
_login_lock = threading.Lock()


def _client_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _recent_failures(key: str, now: float) -> list:
    stamps = [t for t in _login_failures.get(key, []) if now - t < LOGIN_WINDOW_SECONDS]
    if stamps:
        _login_failures[key] = stamps
    else:
        _login_failures.pop(key, None)
    return stamps


def _login_blocked(key: str) -> int:
    """Seconds until the client may try again; 0 when allowed."""
    now = time.monotonic()
    with _login_lock:
        stamps = _recent_failures(key, now)
        if len(stamps) < LOGIN_MAX_FAILURES:
            return 0
        return int(LOGIN_WINDOW_SECONDS - (now - stamps[0])) + 1


def _record_login_failure(key: str) -> None:
    now = time.monotonic()
    with _login_lock:
        _recent_failures(key, now)
        _login_failures.setdefault(key, []).append(now)


def _clear_login_failures(key: str) -> None:
    with _login_lock:
        _login_failures.pop(key, None)

def get_signer():
    if not config.SECRET_KEY:
        raise Exception("SECRET_KEY must be set in .env")
    return URLSafeTimedSerializer(config.SECRET_KEY)

@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request, username: str = None, password: str = None):
    """
    Trang đăng nhập nằm trong bản dựng của apps/console.
    Query-param login is opt-in via ALLOW_QUERY_LOGIN (off by default — credentials leak to logs/Referer).
    """
    if username and password and getattr(config, "ALLOW_QUERY_LOGIN", False):
        if secrets.compare_digest(username.strip(), config.ADMIN_USERNAME) and \
           secrets.compare_digest(password.strip(), config.ADMIN_PASSWORD):
            
            signer = get_signer()
            token = signer.dumps({"user": "admin", "role": "superuser"})
            
            response = RedirectResponse(url="/")
            response.set_cookie(
                key="session_token",
                value=token,
                max_age=604800,
                path="/",
                httponly=True,
                samesite="lax",
                secure=True if request.url.scheme == "https" else False
            )
            return response

    if _CONSOLE_INDEX.is_file():
        return FileResponse(_CONSOLE_INDEX, media_type="text/html", headers={"Cache-Control": "no-cache"})
    return HTMLResponse(_LOGIN_FORM)

@router.post("/login")
async def login_api(request: Request, username: str = Form(...), password: str = Form(...)):
    """Handle login and set secure cookie"""
    if not config.ADMIN_USERNAME or not config.ADMIN_PASSWORD:
        return JSONResponse({"ok": False, "message": "System not configured correctly"}, status_code=500)

    client_key = _client_key(request)
    retry_after = _login_blocked(client_key)
    if retry_after:
        return JSONResponse(
            {"ok": False, "message": f"Sai mật khẩu quá nhiều lần. Thử lại sau {retry_after // 60 + 1} phút."},
            status_code=429,
            headers={"Retry-After": str(retry_after)},
        )

    try:
        correct_username = secrets.compare_digest(username.strip(), config.ADMIN_USERNAME)
        correct_password = secrets.compare_digest(password.strip(), config.ADMIN_PASSWORD)
        
        if correct_username and correct_password:
            _clear_login_failures(client_key)
            signer = get_signer()
            # Encoded token with user reference
            token = signer.dumps({"user": "admin", "role": "superuser"})
            
            response = JSONResponse({"ok": True, "redirect": "/"})
            
            # Set cookie: HttpOnly, Secure if https, Lax for CSRF defense
            # 7 days = 604800 seconds
            response.set_cookie(
                key="session_token",
                value=token,
                max_age=604800,
                path="/",
                httponly=True,
                samesite="lax",
                secure=True if request.url.scheme == "https" else False
            )
            return response
            
    except Exception:
        pass

    _record_login_failure(client_key)
    return JSONResponse(
        {"ok": False, "message": "Thông tin đăng nhập không hợp lệ"},
        status_code=401
    )

def _clear_session(request: Request, response):
    response.delete_cookie(
        key="session_token",
        path="/",
        httponly=True,
        samesite="lax",
        secure=True if request.url.scheme == "https" else False
    )
    return response


@router.get("/logout")
async def logout_link(request: Request):
    """Nút Đăng xuất của giao diện mới là link thường (GET) — trước chỉ có POST nên bấm ra lỗi."""
    return _clear_session(request, RedirectResponse(url="/login", status_code=303))


@router.post("/logout")
async def logout(request: Request):
    """Clear session cookie and redirect"""
    return _clear_session(request, JSONResponse({"ok": True, "redirect": "/login"}))

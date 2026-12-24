"""Link trang cũ → màn tương ứng ở /console (PLAN-265 đợt 10).

Chỉ đổi khi người dùng mở trang bằng trình duyệt; lệnh gọi dữ liệu của trang cũ không bị đụng. Thêm ``?ban-cu=1``
vào link để vẫn mở trang cũ.
"""
from __future__ import annotations

from collections.abc import Mapping
from urllib.parse import quote, urlencode

_SCREENS = {
    "/app/jobs": "lich-dang",
    "/app/go/jobs": "lich-dang",
    "/app/go/buffer-keys": "kenh-buffer",
    "/app/viral": "kho-video",
    "/app/go/viral": "kho-video",
    "/app/viral/sources": "nguon-video",
    "/app/go/viral-sources": "nguon-video",
    "/app/go/studio": "du-an-dung",
    "/app/go/studio-assets": "nguyen-lieu",
    "/app/go/studio-setup": "mau-dung",
    "/app/go/studio-tiktok": "lay-tiktok",
    "/app/go/studio-doc": "phim-tai-lieu",
    "/app/go/threads-growth": "threads",
    "/app/go/bot-users": "khach-bot",
    "/app/go/bots-finance": "so-tien",
    "/app/go/compliance": "tu-khoa-cam",
    "/compliance": "tu-khoa-cam",
    "/app/go/logs": "nhat-ky",
    "/app/go/ai-studio": "prompt-ai",
    "/app/ai-studio": "prompt-ai",
    "/app/logs": "nhat-ky",
    "/app/go/syspanel": "may-chu",
    "/syspanel": "may-chu",
    "/health": "may-chu",
    "/health/ui": "may-chu",
    "/app/go/database": "co-so-du-lieu",
    "/database": "co-so-du-lieu",
    "/app/go/telegram": "lenh-telegram",
    "/app/go/doctype": "loai-du-lieu",
    "/app/settings": "cai-dat",
    "/app/settings/classic": "cai-dat",
    "/cashback": "cashbot-khach",
    "/cashback/users": "cashbot-khach?xem=khach",
    "/cashback/search": "cashbot-khach?xem=tim-ma",
}
# Tên bộ lọc cũ → mới, chỉ với màn dùng đúng nghĩa đó.
_FILTERS = {"/app/viral": {"q": "tim", "status": "loc"}, "/app/jobs": {"q": "tim"},
            "/cashback/users": {"q": "tim"}, "/cashback/search": {"q": "tim"}}


def _nested(parts: list[str]) -> str | None:
    """Trang có mã ở cuối: dự án dựng, loại dữ liệu, bản ghi, hồ sơ khách."""
    match parts:
        case ["app", "go", "studio", project]:
            return f"du-an-dung/{quote(project, safe='')}"
        case ["app", "go", "doctype", name]:
            return "loai-du-lieu/tao-moi" if name == "new" else f"loai-du-lieu/{quote(name, safe='')}"
        case ["app", "go", "doc", name]:
            return f"loai-du-lieu/{quote(name, safe='')}/ban-ghi"
        case ["app", "go", "doc", name, record]:
            return f"loai-du-lieu/{quote(name, safe='')}/ban-ghi/" + ("them" if record == "new" else quote(record, safe=""))
        case ["cashback", "users", user]:
            return "cashbot-khach?" + urlencode({"xem": "khach", "tim": user})
        case ["cashback", "links", link]:
            return "cashbot-khach?" + urlencode({"xem": "tim-ma", "tim": link})
        case ["app", "go", *_]:
            return ""  # trang con lạ của bản React cũ vốn cũng về trang chính
    return None


def new_address(path: str, query: Mapping[str, str]) -> str | None:
    """Địa chỉ mới của một trang cũ; ``None`` là không có / không đổi."""
    if "ban-cu" in query:
        return None
    path = path.rstrip("/")
    screen = _SCREENS.get(path)
    if screen is None:
        screen = _nested(path.strip("/").split("/"))
        if screen is None:
            return None
    extra = {new: query[old] for old, new in _FILTERS.get(path, {}).items() if query.get(old)}
    target = f"/console/{screen}".rstrip("/")
    return target + (("&" if "?" in target else "?") + urlencode(extra) if extra else "")

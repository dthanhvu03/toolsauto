"""Link TikTok mở thẳng app (PLAN-283): khách bấm là vào trang món trong app, khỏi qua web rồi bị đòi đăng nhập.

RioHub `/general-links` trả `deep_link` (snssdk…://) KHÔNG mang sub_id: mã khách đặt vào chỗ `o_event_id`, đơn về báo lại
ở `trace_id` với `trace_type = GENERAL` (`riohub_client.parse_order` đổi về sub_id). Nút Telegram và tin Zalo không nhận
link `snssdk…`, nên khách nhận link web `/tiktok/mua/<sub_id>`: trang đó mở app, kèm nút link thường.

Chế độ ở `bot_state.tiktok_app_link`: off (mặc định) · admin (chỉ link của admin) · all. Tắt thì trang đã gửi vẫn chạy,
chỉ còn link thường. Không lấy được deep link thì khách nhận link thường như cũ.
"""

from __future__ import annotations

import logging
import re

from cashback.db import TrackingRepository
from cashback.messages import WEB_URL
from cashback.riohub_client import RioHubClient, RioHubError

logger = logging.getLogger("cashback")

MODE_KEY = "tiktok_app_link"
MODES = {"off": "⚪ Tắt", "admin": "🧪 Chỉ admin thử", "all": "🟢 Mọi khách"}
LINK_PREFIX = "tt_app:"  # bot_state: tt_app:<sub_id> → deep link đã gắn mã
SLOT = "o_event_id"
APP_LINK = re.compile(r"snssdk\d{1,8}://[^\s\"'<>\\]{1,8000}")
CODE = re.compile(r"[A-Za-z0-9_-]{4,64}")


def mode(repo: TrackingRepository) -> str:
    value = repo.get_state(MODE_KEY)
    return value if value in MODES else "off"


def with_code(deep_link: str, code: str) -> str | None:
    """Gắn mã khách vào mọi chỗ giữ chỗ. Link lạ hay thiếu chỗ giữ chỗ → None: đơn sẽ không biết của ai."""
    if not APP_LINK.fullmatch(deep_link or "") or SLOT not in deep_link or not CODE.fullmatch(code):
        return None
    return deep_link.replace(SLOT, code)


def prepare(repo: TrackingRepository, client: RioHubClient, sub_id: str, product_id: str | None, user_id: int,
            admin_ids: frozenset[int]) -> None:
    """Lấy và nhớ deep link cho một link vừa tạo. Lỗi gì cũng bỏ qua: khách vẫn có link thường."""
    now = mode(repo)
    if now == "off" or (now == "admin" and user_id not in admin_ids) or not (product_id or "").isdigit():
        return
    try:
        link = with_code(client.deep_link(product_id) or "", sub_id)
    except RioHubError as exc:
        logger.warning("[Cashback] không lấy được link mở app TikTok kind=%s code=%s", exc.kind, exc.code or "-")
        return
    if link is None:
        logger.warning("[Cashback] RioHub không trả link mở app TikTok dùng được")
        return
    repo.set_state(LINK_PREFIX + sub_id, link)


def buy_url(repo: TrackingRepository, sub_id: str | None, affiliate_url: str) -> str:
    """Link đưa cho khách: trang mở app nếu có deep link và đang bật, không thì link thường."""
    if sub_id and mode(repo) != "off" and repo.get_state(LINK_PREFIX + sub_id):
        return f"{WEB_URL}/tiktok/mua/{sub_id}"
    return affiliate_url


def targets(repo: TrackingRepository, sub_id: str) -> dict | None:
    """Trang /tiktok/mua/<mã>: {app, web}; không có link này → None."""
    if not CODE.fullmatch(sub_id):
        return None
    with repo.connect() as conn:
        row = conn.execute("SELECT affiliate_url FROM link_requests WHERE sub_id = ? AND platform = 'tiktok' "
                           "AND link_status = 'created' ORDER BY id DESC LIMIT 1", (sub_id,)).fetchone()
    if row is None or not str(row["affiliate_url"] or "").startswith("https://"):
        return None
    link = repo.get_state(LINK_PREFIX + sub_id) if mode(repo) != "off" else None
    return {"app": link or "", "web": row["affiliate_url"]}

"""Nhắc giờ Flash Sale (PLAN-205 Đợt 4, chủ bot 08/12/2026: «làm tiếp bot nhắc giờ flash sale»).

- Trang chondogiadung.id.vn/flash-sale: món ở khung sắp mở có nút 🔔 Nhắc tôi, mở `t.me/<bot>?start=f_<giờ>_<shop>_<item>`.
  `<giờ>` là epoch giây đầu khung, phải là giờ tròn và nằm trong 48 giờ tới.
- Bot trả thẻ link của món (như khách tự dán link) kèm dòng xác nhận và nút huỷ. Mỗi khách tối đa MAX_PENDING lịch còn
  chờ; hẹn trùng món + khung thì không thêm.
- Trước giờ mở LEAD phút: một tin / khách / khung (gom các món), nút «Lấy link» mỗi món (`u:dl:`, tạo link như thẻ
  thường), kèm lưu ý xoá giỏ → mở lại bằng link bot → thêm giỏ. Bot tắt quá giờ mở GRACE thì bỏ, không gửi muộn.
- Tin qua hàng đợi chung (category `flash`): khách chặn bot thì không gửi. Tên món đọc từ link khách đã tạo, không gọi API.
Lịch lưu ở `bot_state.flash_reminders` (JSON: u, s, shop, item).
"""

from __future__ import annotations

import html
import json
import threading
from datetime import datetime, timedelta, timezone

from cashback_bot import start_links
from cashback_bot.db import TrackingRepository, enqueue_event
from cashback_bot.messages import BotReply, buyer_name
from cashback_bot.sale_calendar import ICT

KEY = "flash_reminders"
CATEGORY = "flash"
EVENT_TYPE = "FLASH_REMIND"
CANCEL = "u:fr:x:"
LEAD = timedelta(minutes=5)
GRACE = timedelta(minutes=10)
AHEAD = timedelta(hours=48)
MAX_PENDING = 10
START = start_links.REMIND_RE  # PLAN-206: quy ước mã ở cashback_bot.start_links
_lock = threading.Lock()


def parse_start(text: str) -> tuple[int, int, int] | None:
    """`/start f_<giờ>_<shop>_<item>` → (giờ, shop, item)."""
    parts = (text or "").split()
    if len(parts) != 2 or parts[0].split("@", 1)[0].lower() != "/start":
        return None
    found = START.fullmatch(parts[1])
    return (int(found.group(1)), int(found.group(2)), int(found.group(3))) if found else None


def _load(repo: TrackingRepository) -> list[dict]:
    try:
        value = json.loads(repo.get_state(KEY) or "[]")
    except ValueError:
        return []
    return [r for r in value if isinstance(r, dict)] if isinstance(value, list) else []


def _save(repo: TrackingRepository, rows: list[dict]) -> None:
    repo.set_state(KEY, json.dumps(rows, separators=(",", ":")))


def _clock(slot: int) -> str:
    return datetime.fromtimestamp(slot, ICT).strftime("%H:%M %d/%m")


def add(repo: TrackingRepository, user: int, slot: int, shop: int, item: int, now: datetime) -> str:
    """Thêm lịch. Trả dòng báo cho khách (HTML)."""
    moment = int(now.timestamp())
    if slot % 3600 or not moment < slot <= moment + int(AHEAD.total_seconds()):
        return "⏰ Khung Flash Sale này đã mở hoặc không hợp lệ nên bot không hẹn nhắc. Món vẫn mua được bằng link dưới."
    with _lock:
        rows = [r for r in _load(repo) if r.get("s", 0) > moment]
        mine = [r for r in rows if r.get("u") == user]
        if any(r.get("s") == slot and r.get("item") == item for r in mine):
            return f"🔔 Bạn đã hẹn nhắc món này lúc <b>{_clock(slot)}</b> rồi nha."
        if len(mine) >= MAX_PENDING:
            return f"🔔 Bạn đang hẹn {MAX_PENDING} món, đủ giới hạn. Huỷ bớt bằng nút 🔕 trong tin hẹn cũ rồi hẹn lại nha."
        rows.append({"u": user, "s": slot, "shop": shop, "item": item})
        _save(repo, rows)
    lead = int(LEAD.total_seconds() // 60)
    return (f"🔔 <b>Đã hẹn nhắc Flash Sale {_clock(slot)}</b>. Bot nhắn bạn trước {lead} phút.\n"
            "Giá Flash Sale chỉ hiện khi tới giờ; giá trên thẻ dưới là giá lúc này.")


def cancel_keyboard(slot: int, item: int) -> tuple[tuple[tuple[str, str], ...], ...]:
    return ((("🔕 Huỷ nhắc món này", f"{CANCEL}{slot}:{item}"),),)


def cancel(repo: TrackingRepository, user: int, data: str) -> BotReply:
    parts = data.removeprefix(CANCEL).split(":")
    if len(parts) != 2 or not all(p.isdigit() for p in parts):
        return BotReply("", toast="Nút đã cũ.")
    slot, item = int(parts[0]), int(parts[1])
    with _lock:
        rows = _load(repo)
        kept = [r for r in rows if not (r.get("u") == user and r.get("s") == slot and r.get("item") == item)]
        _save(repo, kept)
    return BotReply("", toast="Đã huỷ nhắc món này." if len(kept) < len(rows) else "Lịch này đã không còn.")


def _name(conn, user: int, item: int) -> str:
    row = conn.execute("SELECT product_name FROM link_requests WHERE telegram_user_id = ? AND item_id = ? "
                       "AND product_name IS NOT NULL ORDER BY id DESC LIMIT 1", (user, item)).fetchone()
    return buyer_name(row[0]) if row and row[0] else ""


def message_for(slot: int, items: list[tuple[int, int, str]]) -> tuple[str, list[list[dict]]]:
    lead = int(LEAD.total_seconds() // 60)
    lines = [f"⚡ <b>Còn {lead} phút nữa Flash Sale {datetime.fromtimestamp(slot, ICT):%H:%M} mở bán!</b>", "",
             "Món bạn hẹn:"]
    keyboard = []
    for number, (shop, item, name) in enumerate(items, start=1):
        short = name if len(name) <= 60 else name[:59].rstrip() + "…"
        lines.append(f"{number}. {html.escape(short) or 'Món bạn đã chọn'}")
        keyboard.append([{"text": f"🛒 Lấy link món {number}", "callback_data": f"u:dl:{shop}:{item}"}])
    lines += ["", "👉 Bấm nút để lấy link mua có hoàn, chọn đúng phân loại có nhãn Flash Sale, vào sẵn trang thanh toán.",
              "🛒 Món đã có trong giỏ thì xoá khỏi giỏ, mở lại bằng link của bot rồi mới thêm giỏ, để được ghi nhận hoàn."]
    return "\n".join(lines), keyboard


def tick(repo: TrackingRepository, now: datetime | None = None) -> int:
    """Xếp hàng tin nhắc tới hạn, bỏ lịch quá hạn. Trả số tin đã xếp."""
    moment = now or datetime.now(timezone.utc)
    stamp = int(moment.timestamp())
    lead, grace = int(LEAD.total_seconds()), int(GRACE.total_seconds())
    with _lock:
        rows = _load(repo)
        due = [r for r in rows if r.get("s", 0) - lead <= stamp < r.get("s", 0) + grace]
        keep = [r for r in rows if stamp < r.get("s", 0) - lead]
        if len(keep) == len(rows):
            return 0
        sent = 0
        groups: dict[tuple[int, int], list[dict]] = {}
        for r in due:
            groups.setdefault((r["u"], r["s"]), []).append(r)
        with repo.connect() as conn:
            for (user, slot), picked in groups.items():
                items = [(r["shop"], r["item"], _name(conn, user, r["item"])) for r in picked]
                text, keyboard = message_for(slot, items)
                ref = ",".join(str(r["item"]) for r in picked)
                sent += enqueue_event(
                    conn, event_key=f"flash:{user}:{slot}:{ref}", event_type=EVENT_TYPE, chat_id=user, message_html=text,
                    audience="customer", category=CATEGORY,
                    reply_markup_json=json.dumps({"inline_keyboard": keyboard}, ensure_ascii=False),
                    source_ref=f"flash:{ref}",
                )
        _save(repo, keep)
    return sent

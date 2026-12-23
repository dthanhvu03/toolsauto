"""Tin báo việc chạy nền: Buffer (đã đăng, từ chối, trang nghỉ), hàng chờ, máy, video hỏng.

Trước đây mỗi tin soạn thẳng trong file gửi nó, mỗi nơi một kiểu. Nay nơi gửi chỉ gom dữ liệu rồi gọi hàm ở đây,
để mọi tin cùng giọng: tiêu đề in đậm nói việc gì, dòng nhận diện video / trang, rồi «👉» việc anh cần làm (nếu có).
Thuần dựng chuỗi — không đọc DB, không gọi mạng.
"""
from __future__ import annotations

import html
from dataclasses import dataclass

from toolsauto.core.notifier.parts import cut, link, title_line

CAPTION_CHARS = 90


@dataclass(frozen=True)
class SentPage:
    """Một trang Buffer đã đăng video: tên trang, giờ đăng (giờ VN, có thể rỗng), link bài (có thể rỗng)."""
    name: str
    when: str = ""
    url: str = ""


def _page_line(page: SentPage) -> str:
    line = f"📄 <b>{html.escape(page.name)}</b>" + (f" · {page.when}" if page.when else "")
    xem = link(page.url, "Xem bài")
    return line + (f" · {xem}" if xem != "Xem bài" else "")


def posted(material_id: int, pages: list[SentPage], *, part: str = "", caption: str = "",
           file_not_moved: bool = False) -> str:
    """Một video vừa lên trang: video nào, trang nào, giờ nào, link bài, đầu lời đăng."""
    lines = [f"✅ <b>Đã đăng video #{material_id}</b>{part}"]
    lines += [_page_line(page) for page in pages]
    caption = cut(caption, CAPTION_CHARS)
    if caption:
        lines.append(f"📝 {html.escape(caption)}")
    if file_not_moved:
        lines.append("⚠️ Chưa dời được file trên máy (xem log).")
    return "\n".join(lines)


def posted_summary(items: list[tuple[int, list[SentPage], bool]]) -> str:
    """Nhiều video một lượt: một tin gộp, mỗi trang một dòng có giờ và link. ``items``: (video, trang, chưa dời file)."""
    lines = [f"✅ <b>[Buffer] {len(items)} video đã đăng</b>"]
    for material_id, pages, file_not_moved in items:
        if not pages:
            lines.append(f"• #{material_id}")
        for page in pages:
            line = f"• #{material_id} — {html.escape(page.name)}" + (f" · {page.when}" if page.when else "")
            xem = link(page.url, "xem")
            lines.append(line + (f" · {xem}" if xem != "xem" else ""))
        if file_not_moved:
            lines.append(f"  ⚠️ #{material_id} chưa dời được file trên máy")
    return "\n".join(lines)


def page_paused(page_name: str, detail: str) -> str:
    """Trang bị Buffer từ chối liên tiếp nên bot tạm ngừng xếp bài."""
    return (
        f"⏸ <b>[Buffer] Trang {html.escape(page_name)} tạm ngừng xếp bài</b>\n"
        f"{html.escape(detail)}\n"
        "👉 Anh mở Buffer xem trang này còn kết nối không. Hết giờ nghỉ bot tự thử lại một bài."
    )


def video_rejected(material_id: int, page_name: str, title: str, times: int, reason: str) -> str:
    """Một video bị Buffer từ chối đủ số lần nên bot thôi tự gửi lên trang đó."""
    return (
        f"⚠️ <b>[Buffer] Video #{material_id} không lên được trang {html.escape(page_name)}</b>\n"
        f"{title_line(title, 100)}"
        f"Buffer từ chối {times} lần nên bot không tự gửi video này lên trang đó nữa.\n"
        f"Lý do Buffer báo: {html.escape(reason)}\n"
        "👉 Đăng tay video này, hoặc xếp nó sang trang khác."
    )


def stuck_reset(threshold_seconds: int, sending: int, ai_writing: int, ids: list[int]) -> str:
    """Bot tự đặt lại việc chạy quá lâu."""
    lines = ["🧯 <b>Bot tự gỡ việc bị kẹt</b>",
             f"Có việc chạy quá {max(1, threshold_seconds // 60)} phút không xong, bot đã đặt lại:"]
    if sending:
        lines.append(f"• <b>{sending}</b> lệnh đăng đang gửi dở → xếp lại để gửi lần nữa")
    if ai_writing:
        lines.append(f"• <b>{ai_writing}</b> bài AI viết dở → về chờ anh duyệt")
    if ids:
        lines.append("Mã việc: " + ", ".join(f"#{i}" for i in ids))
    lines.append("Anh không cần làm gì; lặp lại nhiều lần thì báo để kiểm tra.")
    return "\n".join(lines)


def queue_high(*, pending: int, running: int, drafts: int, ai: int, viral_new: int,
               th_pending: int, th_drafts: int, th_viral: int) -> str:
    return (
        "🚦 <b>Việc chờ đang dồn nhiều</b>\n"
        f"• Lệnh đăng chờ gửi: <b>{pending}</b> (báo khi từ {th_pending})\n"
        f"• Đang gửi: <b>{running}</b>\n"
        f"• Bài chờ anh duyệt: <b>{drafts}</b> (báo khi từ {th_drafts})\n"
        f"• Bài AI đang viết: <b>{ai}</b>\n"
        f"• Video mới bốc về chưa xử lý: <b>{viral_new}</b> (báo khi từ {th_viral})\n"
        "👉 Gõ /queue xem chi tiết. Bài chờ duyệt nhiều thì duyệt bớt; video mới dồn thì bot sẽ xử lý dần."
    )


def resources_high(ram_pct: float, chrome_toolsauto: int, chrome_total: int) -> str:
    return (
        "🧠 <b>Máy đang nặng</b>\n"
        f"• Bộ nhớ RAM đã dùng: <b>{ram_pct:.1f}%</b>\n"
        f"• Cửa sổ Chrome của ToolsAuto: <b>{chrome_toolsauto}</b>\n"
        f"• Cửa sổ Chrome cả máy: <b>{chrome_total}</b>\n"
        "👉 Đóng bớt Chrome / ứng dụng không dùng. Kéo dài thì restart tiến trình đang mở nhiều Chrome."
    )


def video_failed(material_id, title: str, url: str, reason: str, *, may_retry: bool) -> str:
    """Video anh gửi tay không xử lý được. ``may_retry``: lỗi chưa rõ nên gợi ý gửi lại."""
    shown = html.escape(str(url or ""))
    msg = (
        f"❌ <b>Không xử lý được video #{material_id}</b>\n"
        f"{title_line(title, 100)}"
        f"🔗 {link(url, 'mở video gốc') if str(url or '').startswith(('https://', 'http://')) else shown}\n"
        f"Lý do: {html.escape(reason)}"
    )
    return msg + ("\n👉 Gửi lại link để thử lần nữa; vẫn hỏng thì chọn video khác." if may_retry else "")

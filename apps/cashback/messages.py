"""Tin nhắn người mua đọc được. Không đưa hoa hồng, tỷ lệ chiết hay URL thô.

Khuôn chung (PLAN-060): tiêu đề `<emoji> <b>Viết hoa đầu câu</b>`, câu ngắn,
tối đa một dòng cảnh báo `ⓘ` ở cuối. Khách đọc "hoàn dự kiến", không đọc "cashback".
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import brand
from cashback import offers, platforms
from cashback.affipad import is_meta_signed, meta_channel
from cashback.commission_validation import is_cancelled
from cashback.money import format_vnd
from cashback.money_flow import IN_WALLET, OWED_BACK, PAID_OUT, RESERVED, WAIT_PLATFORM, WAIT_SHOPEE

Keyboard = tuple[tuple[tuple[str, str], ...], ...]

HOME = (
    "🎁 <b>Xem món Shopee được hoàn bao nhiêu</b>\n\n"
    "Dán link sản phẩm Shopee vào đây. "
    "Bot gửi lại link mua và số tiền hoàn dự kiến.\n\n"
    "ⓘ Bot đang thử nghiệm. Số hoàn là ước tính. Chưa mở rút tiền, bot chưa chi trả."
)
# Khi admin bật ví (PLAN-066) thì bot đã theo dõi đơn và chi trả; câu ⓘ phải đổi theo.
HOME_WALLET = (
    "🎁 <b>Xem món Shopee được hoàn bao nhiêu</b>\n\n"
    "Dán link sản phẩm Shopee vào đây. "
    "Bot gửi lại link mua và số tiền hoàn dự kiến.\n\n"
    "Mua qua link của bot, bot tự theo dõi đơn và báo khi tiền hoàn vào ví."
)
START_MESSAGE = HOME
# Khách mới bấm link trong reply Threads (`?start=threads_…`, PLAN-158): họ vừa đọc một bài về món đang muốn mua,
# nên chỉ ngay cách lấy link thay vì để họ tự đọc trang chủ.
THREADS_WELCOME = (
    "👋 <b>Chào bạn ghé từ Threads!</b>\n"
    "Đang định mua món nào trên Shopee thì mở món đó → bấm <b>Chia sẻ</b> → <b>Sao chép liên kết</b>, "
    "rồi dán vào đây là bot báo ngay được hoàn bao nhiêu."
)
HELP = HOME
PAGE_KEYBOARD: Keyboard = ((("◀️ Trang chủ", "u:p:home"),),)
# Nút Lưu ý trên thẻ link: u:tip:<cờ> (2 = V1.2, t = TikTok, c = món giá cao) để trang Lưu ý nói đúng link đó.
TIP_LABEL = "🛡️ Lưu ý trước khi mua"
TIP = "u:tip"
TIP_KEYBOARD: Keyboard = (((TIP_LABEL, TIP),),)
GUIDE_KEYBOARD: Keyboard = ((("📖 Cách dùng", "u:p:guide"),),)
# Trang mẹo «Để được ghi nhận» luôn mở được, kể cả khi /dieukien đã chuyển sang điều khoản theo phiên bản.
TIPS_KEYBOARD: Keyboard = ((("📋 Điều khoản", "u:p:rules"),), (("◀️ Trang chủ", "u:p:home"),))
CLOSED_ALERT = "Tài khoản này chưa được mở. Bot đang mở thử cho một số tài khoản."
STALE_BUTTON = "Nút này không còn hiệu lực."
# Hiện ở màn "What can this bot do?" trước khi bấm Start. Tối đa 512 và 120 ký tự.
DESCRIPTION = (
    "Dán link sản phẩm Shopee, bot gửi lại link mua và số tiền hoàn dự kiến.\n\n"
    "Bot đang thử nghiệm: số hoàn là ước tính, chưa mở rút tiền và bot chưa chi trả. "
    "Bot không thu phí sử dụng."
)
SHORT_DESCRIPTION = "Dán link Shopee, xem số tiền hoàn dự kiến. Bot đang thử nghiệm."
DESCRIPTION_WALLET = (
    "Dán link sản phẩm Shopee, bot gửi lại link mua và số tiền hoàn dự kiến.\n\n"
    "Mua qua link của bot: bot theo dõi đơn, tiền hoàn vào ví khi Shopee đã duyệt và thanh toán hoa hồng. "
    "Bot không thu phí sử dụng."
)


def _pairs(buttons: list[tuple[str, str]]) -> Keyboard:
    return tuple(tuple(buttons[i : i + 2]) for i in range(0, len(buttons), 2))


def home_keyboard(show_rank: bool = False, show_wallet: bool = False, show_deals: bool = False,
                  show_voucher: bool = False, show_invite: bool = False) -> Keyboard:
    """Trang chủ gọn (chủ bot 2026-11-13: «càng gọn càng tốt»): tối đa 7 nút, 2 nút / hàng.
    Cách dùng · Để được ghi nhận · Cách tính nằm trong 📖 Hướng dẫn; Danh mục deal trong 🔥 Deal hôm nay;
    🏅 Hạng thành viên trong 👛 Ví (show_rank giữ tham số cho chỗ gọi cũ, không còn hiện ở đây)."""
    buttons: list[tuple[str, str]] = []
    if show_wallet:
        buttons.append(("👛 Ví của tôi", "u:p:wallet"))
    buttons.append(("📦 Đơn hàng", "u:p:orders"))
    if show_deals:
        buttons.append(("🔥 Deal hôm nay", "u:dh"))
    if show_voucher:
        # 🎟 Mã giảm giá AddLiveTag (PLAN-104): chỉ hiện khi admin đã gắn kênh báo mã.
        buttons.append(("🎟 Mã giảm giá", "u:vc:l"))
    if show_invite:
        buttons.append(("🤝 Mời bạn", "u:p:invite"))
    buttons += [("📖 Hướng dẫn", "u:p:guide"), ("📩 Hỗ trợ", "u:p:support")]
    return _pairs(buttons)


# 📖 Hướng dẫn: trang Cách dùng kèm hai trang con trước đây nằm ở trang chủ.
GUIDE_PAGE_KEYBOARD: Keyboard = (
    (("🛡️ Để được ghi nhận", "u:p:tips"), ("💰 Cách tính", "u:p:calc")),
    (("◀️ Trang chủ", "u:p:home"),),
)
RANK_BUTTON = ("🏅 Hạng thành viên", "u:p:rank")
CLOSED = (
    "🔒 <b>Tài khoản này chưa được mở</b>\n"
    "Bot đang mở thử cho một số tài khoản."
)
HUONGDAN = (
    "📖 <b>Cách dùng</b>\n\n"
    "1. Mở sản phẩm trên Shopee, bấm Chia sẻ.\n"
    "2. Chọn Telegram rồi chọn bot này là gửi xong, khỏi sao chép. "
    "Không thấy Telegram thì bấm Sao chép liên kết rồi dán vào đây.\n"
    f"3. Bot gửi tên món, số hoàn dự kiến và hai nút mã giảm {offers.BOTH}.\n"
    "4. Bấm một nút. Bot gửi lưu ý mã giảm giá và link mua. Đặt hàng qua link đó.\n\n"
    "Bot không thu phí sử dụng. Bạn thanh toán trực tiếp trên Shopee.\n\n"
    "ⓘ Số hoàn là ước tính, không bảo đảm đơn hàng được ghi nhận hay được hoàn tiền."
)
DIEUKIEN = (
    "🛡️ <b>Để đơn được ghi nhận</b>\n\n"
    "1. Sản phẩm đã có sẵn trong giỏ: xóa đi, rồi mở lại bằng link của bot.\n"
    "2. Sau khi mở link của bot, đừng bấm sang quảng cáo, livestream "
    "hay link giới thiệu khác trước khi đặt hàng.\n"
    "3. Mỗi lần mua, lấy link mới từ bot.\n"
    "4. Mua tự nhiên. Không bấm link hay đặt hàng lặp lại bất thường.\n"
    "5. Đơn bị hủy, trả hàng hoặc không phát sinh hoa hồng thì không được xét hoàn.\n\n"
    "ⓘ Các bước trên giảm rủi ro mất ghi nhận, "
    "<b>không bảo đảm Shopee sẽ ghi nhận hoa hồng</b>."
)
BOT_COMMANDS = (
    ("start", "Trang chủ"),
    ("huongdan", "Cách dùng"),
    ("dieukien", "Để đơn được ghi nhận"),
    ("cachtinh", "Cách tính tiền hoàn"),
    ("donhang", "Đơn hàng của tôi"),
    ("deal", "Deal hời hôm nay"),
    ("theodoi", "Món đang theo dõi giá"),
    ("magiam", "Mã giảm giá Shopee"),
    ("hotro", "Hỗ trợ & khiếu nại"),
    ("thongbao", "Cài đặt thông báo"),
    ("help", "Trợ giúp"),
)
# Chỉ đăng ký với scope chat của từng admin.
ADMIN_COMMANDS = BOT_COMMANDS + (("tim", "Tìm mã link, đơn, khách"), ("users", "Tổng khách các bot"), ("tamly", "Hỏi tâm lý khách"), ("admin", "Quản trị"))
# Thêm vào menu lệnh lúc khởi động nếu ví đang bật (PLAN-066).
WALLET_COMMAND = ("vi", "Ví hoàn tiền")


def how_to_calc(v12: bool, wallet_hold_days: int | None = None, wallet_min_vnd: int | None = None) -> str:
    """Giải thích cho khách, không đưa tỷ lệ chia, phí hay thuế (đó là số nội bộ).

    v12: cách tính đang báo giá cho link mới. Link cũ giữ cách tính lúc tạo (PLAN-076).
    """
    deduction = (
        "• Số dự kiến đã trừ trước dự phòng phí và thuế. Đây là mức bot tự đặt để ước tính, "
        "không phải số thuế bạn phải nộp.\n"
        if v12
        else "• Bot không trừ thêm thuế hay phí từ số này khi chi trả.\n"
    )
    return (
        "💰 <b>Cách tính tiền hoàn</b>\n\n"
        "Khi bạn mua qua link của bot, Shopee trả cho chương trình một khoản hoa hồng. "
        "Bot chia lại một phần khoản đó cho bạn. Số tiền hiện trên mỗi link là phần bạn dự kiến nhận.\n\n"
        + deduction
        + "• Số trên link tính theo giá tham khảo. Shopee tính trên số tiền bạn thực trả "
        "(sau voucher, xu, giảm giá), nên số thật thường thấp hơn.\n"
        "• Hoa hồng có thể thay đổi, hoặc bằng 0 nếu đơn bị huỷ, trả hàng hay không đủ điều kiện.\n"
        "• Số cuối chỉ được xác nhận khi Shopee đối soát xong.\n"
        "• Số dự kiến chưa phải tiền đã duyệt hay có thể rút.\n"
        "• Mỗi link giữ cách tính lúc bot tạo link. Bot đổi cách tính thì chỉ áp dụng cho link tạo sau đó.\n\n"
        + (
            "ⓘ Chưa mở rút tiền, bot chưa chi trả."
            if wallet_hold_days is None
            else "ⓘ Tiền hoàn vào ví khi Shopee đã duyệt và thanh toán hoa hồng, sớm nhất "
            f"{wallet_hold_days} ngày sau khi đơn hoàn thành. "
            f"Rút từ {format_vnd(wallet_min_vnd or 0)}, chuyển khoản về tài khoản bạn khai."
        )
    )


RANK_NAMES = {"BRONZE": "🥉 Đồng", "SILVER": "🥈 Bạc", "GOLD": "🥇 Vàng"}


def _need_text(orders: int, vnd: int) -> str:
    parts = []
    if orders:
        parts.append(f"<b>{orders}</b> đơn")
    if vnd:
        parts.append(f"<b>{format_vnd(vnd)}</b> tiền hoàn")
    return " và ".join(parts) or "rất ít"


def hang_message(progress=None, values: dict | None = None) -> str:
    """progress None: hạng chưa bật. Có progress (membership.Progress) + values (ngưỡng đang áp dụng).

    Không đưa tỷ lệ chia (số nội bộ), chỉ nói hạng cao hơn thì mỗi đơn hoàn nhiều hơn.
    """
    if progress is None or values is None:
        return (
            "🏅 <b>Hạng thành viên</b>\n\n"
            "Chương trình <b>Đồng · Bạc · Vàng</b> đang được phát triển, chưa chính thức áp dụng.\n\n"
            "Hiện mọi khách dùng chung một cách tính, xem /cachtinh. "
            "Bạn chưa cần đăng ký gì.\n\n"
            "ⓘ Khi ra mắt, bot sẽ báo rõ điều kiện lên hạng, quyền lợi và thời điểm áp dụng."
        )
    lines = [
        "🏅 <b>Hạng thành viên</b>\n",
        f"Hạng của bạn: <b>{RANK_NAMES[progress.rank_code]}</b>",
        f"Đơn hoàn thành {progress.window}: <b>{progress.orders}</b> đơn · "
        f"<b>{format_vnd(progress.cashback_vnd)}</b> tiền hoàn\n",
    ]
    if progress.protected_until:
        lines.append(f"🎁 Bạn là khách quen nên được giữ hạng Vàng tới hết <b>{progress.protected_until}</b>.")
    elif progress.keep_orders or progress.keep_vnd:
        lines.append(f"⏳ Cần thêm {_need_text(progress.keep_orders, progress.keep_vnd)} trước cuối tháng để "
                     f"giữ hạng {RANK_NAMES[progress.rank_code]}.")
    if progress.next_code is None:
        lines.append("Bạn đang ở hạng cao nhất, mỗi đơn được hoàn mức cao nhất. 🎉\n")
    else:
        lines.append(f"Còn {_need_text(progress.need_orders, progress.need_vnd)} nữa là lên "
                     f"<b>{RANK_NAMES[progress.next_code]}</b>.\n")
    lines += [
        "<b>Cách lên hạng</b> (tính trong tháng trước + tháng này)",
        "• 🥉 Đồng: hạng khi mới dùng bot.",
        f"• 🥈 Bạc: {values['silver_orders']} đơn và {format_vnd(values['silver_vnd'])} tiền hoàn.",
        f"• 🥇 Vàng: {values['gold_orders']} đơn và {format_vnd(values['gold_vnd'])} tiền hoàn.",
        "Hạng càng cao, mỗi đơn được hoàn càng nhiều.\n",
        "ⓘ Đủ điều kiện là lên hạng ngay. Đầu mỗi tháng bot xét lại theo 2 tháng vừa qua; không đủ thì "
        "xuống một bậc. Chỉ tính đơn đã hoàn thành (đã nhận hàng), đơn huỷ hay trả hàng không tính. "
        "Hạng mới áp dụng cho link tạo sau đó, link đã tạo giữ số đã báo.",
    ]
    return "\n".join(lines)


def rank_card_line(rank_code: str, bonus_vnd: int, gold_extra_vnd: int) -> str | None:
    """Dòng hạng trên thẻ link (PLAN-154): lợi ích bằng tiền của món này, không đưa tỷ lệ.

    Đồng: món này lên Vàng hoàn thêm bao nhiêu. Bạc / Vàng: đã được thêm bao nhiêu so với Đồng.
    """
    if rank_code == "BRONZE":
        return f"🏅 Lên 🥇 Vàng, món này hoàn thêm {format_vnd(gold_extra_vnd)} · /hang" if gold_extra_vnd > 0 else None
    if bonus_vnd > 0:
        # Chủ bot 12/11: «đã cộng thêm» khiến khách tưởng hoàn = số trên + số này → nói rõ đã nằm trong số hoàn.
        return f"🏅 Hạng {RANK_NAMES[rank_code]}: số hoàn trên <b>đã gồm</b> {format_vnd(bonus_vnd)} thưởng hạng"
    return None


# --- Mời bạn (PLAN-155) ------------------------------------------------------------------------------

INVITE_RESULTS = {
    "ok": "🤝 Đã ghi nhận bạn được bạn bè mời. Bạn vẫn nhận đủ tiền hoàn như mọi người, không bị trừ gì. "
          "Gửi link sản phẩm Shopee cho bot để bắt đầu nhé!",
    "unknown": "⚠️ Mã mời không đúng. Kiểm tra lại mã (6 ký tự) với người mời bạn.",
    "self": "⚠️ Đây là mã mời của chính bạn. Gửi mã này cho bạn bè nhé, xem ở 🤝 Mời bạn.",
    "already": "ⓘ Bạn đã nhập mã mời trước đó rồi, mỗi người chỉ nhập một lần.",
    "old_user": "ⓘ Mã mời chỉ dành cho người mới (chưa tạo link nào và vào bot chưa quá 7 ngày).",
    "mutual": "ⓘ Bạn đã mời người này rồi nên không nhập mã của họ được.",
}


def invite_link(code: str) -> str:
    """Link mời dạng web (trang Next `app/vi/moi`)."""
    return f"{WEB_URL}/vi/moi?ma={code}"


def invite_page(stats, bot_username: str, share_percent: int, months: int) -> str:
    """stats: referral.Stats. Thưởng tính theo % hoa hồng sàn trả (không phải tỷ lệ chia của khách)."""
    link = f"https://t.me/{bot_username}?start=ref_{stats.code}"
    return "\n".join([
        "🤝 <b>Mời bạn — nhận thưởng mỗi đơn của bạn bè</b>\n",
        f"Mã mời của bạn: <code>{stats.code}</code>",
        f"• Telegram: gửi bạn link {link}",
        f"• Zalo: bạn nhắn bot Zalo <b>ref {stats.code}</b>",
        f"• Web: gửi bạn link {invite_link(stats.code)}\n",
        f"Mỗi đơn bạn bè mua qua bot trong <b>{months} tháng</b> đầu, bạn nhận thêm <b>{share_percent}% hoa hồng</b> "
        "của đơn đó. Bạn bè vẫn nhận đủ tiền hoàn của họ, không bị trừ gì.\n",
        f"Đã mời: <b>{stats.invited}</b> người",
        f"Thưởng đang chờ sàn trả: <b>{format_vnd(stats.waiting_vnd)}</b>",
        f"Thưởng đã vào ví: <b>{format_vnd(stats.in_wallet_vnd)}</b>\n",
        "ⓘ Chỉ tính người mới (chưa tạo link nào). Thưởng vào 👛 Ví cùng lúc với đơn của bạn bè; đơn huỷ "
        "hoặc trả hàng thì không có thưởng. Không tính vào hạng thành viên của bạn.",
    ])


def invite_notice(kind: str, reward_vnd: int) -> str:
    if kind == "order":
        return (f"🤝 <b>Bạn bè bạn mời vừa có đơn!</b>\n\nThưởng mời bạn khoảng <b>{format_vnd(reward_vnd)}</b>, "
                "vào ví khi Shopee trả hoa hồng của đơn. Xem ở 🤝 Mời bạn.")
    if kind == "paid":
        return f"🤝 Thưởng mời bạn <b>{format_vnd(reward_vnd)}</b> đã vào 👛 Ví của bạn."
    if kind == "clawback":
        return (f"🤝 Shopee giảm hoa hồng một đơn của bạn bè nên thưởng mời bạn được trừ "
                f"<b>{format_vnd(reward_vnd)}</b> trong 👛 Ví.")
    return f"🤝 Một đơn của bạn bè đã huỷ hoặc trả hàng nên khoản thưởng {format_vnd(reward_vnd)} không còn."


def rank_up_notice(rank_code: str) -> str:
    return (
        f"🎉 <b>Chúc mừng, bạn đã lên hạng {RANK_NAMES[rank_code]}!</b>\n\n"
        "Từ giờ, link bạn tạo mới được hoàn nhiều hơn mỗi đơn. Link đã tạo trước đó giữ số đã báo.\n"
        "Xem hạng của bạn ở 🏅 Hạng thành viên (/hang)."
    )


def rank_down_notice(rank_code: str) -> str:
    return (
        f"🏅 <b>Hạng tháng này của bạn: {RANK_NAMES[rank_code]}</b>\n\n"
        "2 tháng vừa qua chưa đủ đơn để giữ hạng cũ, nên hạng xuống một bậc. Link đã tạo vẫn giữ số đã báo.\n"
        "Mua thêm qua bot là lên lại ngay khi đủ điều kiện, xem ở /hang."
    )


def rank_keep_notice(rank_code: str, need_orders: int, need_vnd: int) -> str:
    return (
        f"⏳ <b>Giữ hạng {RANK_NAMES[rank_code]}</b>\n\n"
        f"Còn {_need_text(need_orders, need_vnd)} (đơn hoàn thành trong tháng này) để giữ hạng khi bot xét "
        "đầu tháng sau.\n"
        "Gửi link sản phẩm cho bot trước khi mua để đơn được tính. Xem chi tiết ở /hang."
    )


INVALID_LINK = (
    "⚠️ <b>Chưa nhận ra link</b>\n"
    "Mình cần link sản phẩm Shopee: shopee.vn hoặc link rút gọn s.shopee.vn.\n"
    "Bấm nút dưới hoặc gõ /huongdan để xem cách lấy link."
)
# Tin chữ không giống link (ok, cảm ơn, alo…): không cảnh báo ⚠️, chỉ nhắc bot tự động đọc được gì.
CHAT_TEXT = (
    "🤖 Mình là bot tự động nên chỉ đọc được link sản phẩm.\n"
    "Dán link vào đây, bot gửi lại link mua và số tiền hoàn dự kiến nha.\n"
    "Bấm nút dưới hoặc gõ /huongdan để xem cách lấy link."
)
_LOOKS_LIKE_LINK = re.compile(r"https?://|www\.|\w\.(?:vn|com|net|me)\b|/", re.I)
FOOD_LINK = (
    "🍜 <b>Hoàn tiền ShopeeFood sắp có</b>\n"
    "Bot đang chuẩn bị hoàn tiền cho đơn ShopeeFood. Hiện đơn ShopeeFood <b>chưa được hoàn tiền</b>.\n"
    "Bạn vẫn có thể đặt món qua nút dưới nếu muốn.\n\n"
    "Muốn được hoàn tiền ngay: gửi link sản phẩm shopee.vn hoặc s.shopee.vn. Gõ /huongdan để xem cách lấy link."
)
FOOD_BUTTON = "🛵 Đặt trên ShopeeFood"
STALE = (
    "⏳ <b>Chưa lấy được dữ liệu sản phẩm</b>\n"
    "Thông tin hoàn tiền của món này chưa sẵn sàng.\n"
    "Bạn thử gửi lại sau ít phút nhé."
)
# PLAN-177: tạo link khi Product Data chết — không bịa số hoàn.
DEGRADED_UNQUOTED = (
    "✅ <b>Đã tạo link mua</b>\n"
    "Chưa ước tính được hoàn tiền lúc này (dữ liệu tạm chưa sẵn).\n"
    "Bạn vẫn mua qua nút dưới — đơn hợp lệ vẫn được ghi nhận.\n"
    "👉 Bấm <b>🛒 Mua trên Shopee</b> rồi đặt hàng."
)
# Link rút gọn AddLiveTag không đọc ra sản phẩm (chủ bot 12/11: link vn.shp.ee…?fromSource=copy_link mở ra video Shopee).
SHORT_LINK_UNREADABLE = (
    "⚠️ <b>Bot chưa đọc được link này</b>\n"
    "Link chia sẻ từ <b>video, livestream hoặc trang shop</b> chưa dùng được.\n"
    "Bạn bấm vào món trong video để mở <b>trang sản phẩm</b> → <b>Chia sẻ</b> → <b>Sao chép liên kết</b>, "
    "rồi gửi lại link đó nhé.\n"
    "Đã là link trang sản phẩm thì bạn thử lại sau ít phút."
)
NOT_FOUND = (
    "⚠️ <b>Không tìm thấy sản phẩm</b>\n"
    "Mình không thấy sản phẩm nào từ link này.\n"
    "Bạn mở lại sản phẩm trên Shopee, sao chép link mới rồi gửi lại."
)
GENERIC_FAIL = (
    "⚠️ <b>Chưa tạo được link</b>\n"
    "Hệ thống gặp lỗi khi tạo link mua.\n"
    "Bạn thử lại sau ít phút nhé."
)
BUY_BUTTON = "🛒 Mua trên Shopee"
TIKTOK_BUY_BUTTON = "🛒 Mua trên TikTok Shop"
# PLAN-095: đơn TikTok Shop nằm chung bảng đơn với Shopee, mã đơn bắt đầu bằng tiền tố này.
TIKTOK_CONVERSION_PREFIX = platforms.CONVERSION_PREFIX


def source_text(text: str, conversion_id: str | None) -> str:
    """Tin về một đơn chỉ nhắc «Shopee» với nghĩa nơi ghi nhận đơn; đơn TikTok Shop thì đổi thành «TikTok»."""
    return platforms.of_conversion(conversion_id).named(text)
# Phễu link → click thấp: khách hay xem số hoàn rồi mua thẳng trong app, mất ghi nhận (chủ bot duyệt 2026-10-26).
BUY_HINT = "👉 Bấm <b>🛒 Mua trên Shopee</b> bên dưới rồi đặt hàng."
TIKTOK_BUY_HINT = "👉 Bấm <b>🛒 Mua trên TikTok Shop</b> bên dưới rồi đặt hàng."
# PLAN-174: link đã ký Meta — nhắc giống bot voucher FB/IG (chủ bot 17/11).
FB_VOUCHER_LEAD = "✅ Link kèm voucher FB — bấm <b>🛒 Mua trên Shopee</b> ngay để nhận."
IG_VOUCHER_LEAD = "✅ Link kèm voucher IG — bấm <b>🛒 Mua trên Shopee</b> ngay để nhận."
FB_VOUCHER_HINT = (
    "⚠️ <b>Lưu ý voucher FB/IG</b>\n"
    "• Không thấy voucher: món có thể bị lọc hoặc hết lượt. Thêm lượt ~0h / 9h / 15h / 20h mỗi ngày.\n"
    "• Mã có thể về trễ 30–40 giây.\n"
    "• Link hết hạn nhanh — dùng ngay. Đừng gửi lại cùng món liên tiếp để săn voucher."
)
# Chặn farm: cùng khách gửi lại đúng món vừa tạo link (khi AffiPad bật).
SAME_ITEM_VOUCHER = (
    "⚠️ <b>Bạn vừa tạo link món này rồi</b>\n"
    "Gửi lại liên tiếp không tạo voucher mới. Dùng nút Mua bên dưới (link lần trước).\n"
    "Muốn thử voucher kênh khác / món khác thì gửi <b>link món khác</b> trước, rồi quay lại."
)
# Chủ bot 2026-11-03: món đã nằm trong giỏ trước khi bấm link thì sàn không tính hoa hồng → nhắc ngay trên thẻ link.
# 12/11: Telegram không đổi được cỡ chữ → khung trích dẫn (ô nền có vạch trái) + ⚠️ để khách để ý; 🛒 cũ lẫn với nút Mua.
# Zalo bỏ khung, giữ chữ đậm. Giữ một dòng (test đếm dòng thẻ).
CART_HINT = ("<blockquote>⚠️ <b>MÓN ĐÃ CÓ TRONG GIỎ: XOÁ KHỎI GIỎ TRƯỚC</b> rồi mới bấm link. "
             "Không xoá thì có thể <b>không được hoàn</b>.</blockquote>")
# PLAN-169 C: món có phần shop góp (XTRA) — mua món / shop khác thì phần này mất, chỉ còn hoa hồng Shopee.
XTRA_HINT = "📌 Mức hoàn này chỉ có khi mua <b>đúng món, đúng shop này</b>."
# Trang 🛡️ Lưu ý (chủ bot 2026-10-31: thẻ link chỉ còn tên, giá, số hoàn, nút mua; mọi lưu ý gom về đây). Gửi thành tin
# riêng, không đè thẻ link: popup Telegram tối đa 200 ký tự, không đủ chỗ.
BUY_RULE = "• Bấm nút <b>🛒 Mua</b> của bot rồi đặt hàng. Mua thẳng trong app sẽ không được hoàn."
CART_RULE = "• Món đã có trong giỏ: xoá đi rồi mở lại bằng link của bot."
ITEM_RULE = "• Mua đúng món trong link. Không bấm sang quảng cáo, livestream hay link khác trước khi đặt."
# Voucher: nhận số thấp hơn mà không biết vì sao thì khách tưởng bị bớt (2026-10-27).
VOUCHER_RULE = "• Dùng voucher, xu hoặc mua lúc giảm giá thì số hoàn giảm theo."
TIKTOK_VOUCHER_RULE = "• Dùng voucher hoặc mua lúc giảm giá thì số hoàn giảm theo."
# PLAN-174: trang 🛡️ khi thẻ có link Meta.
FB_VOUCHER_RULE = (
    "• Voucher FB/IG: hết lượt / món bị lọc thì không hiện. Thêm lượt ~0h / 9h / 15h / 20h. "
    "Mã có thể về trễ 30–40s. Link ngắn hạn — dùng ngay; đừng gửi lại cùng món liên tiếp để săn voucher."
)
# AddLiveTag gắn cờ isCapped: phần Shopee trả đã chạm trần mỗi lần thanh toán (tài khoản chủ bot: checkout_cap 40.000đ
# trong dữ liệu đơn). Gộp món khác / mua 2 cái cùng lần thanh toán thì phần Shopee không tăng. Không ghi số: trần đổi
# theo tài khoản và thời gian (chủ bot duyệt 2026-10-27).
CAPPED_RULE = ("• <b>Món giá cao:</b> Shopee giới hạn phần hoàn mỗi lần thanh toán. "
               "<b>Thanh toán riêng món này, mỗi lần 1 cái.</b>")
ORDER_DELAY_RULE = "• Sàn báo đơn cho bot sau khoảng 1 ngày. Bot nhắn bạn khi thấy đơn."
# Câu trấn an «link này có lừa không» (khách quen của chủ bot từng sợ lừa đảo).
TRUST_LINE = "🔒 Link mở thẳng Shopee. Bạn thanh toán trên Shopee như bình thường, bot không thu tiền gì."
TIKTOK_TRUST_LINE = "🔒 Link mở thẳng TikTok Shop. Bạn thanh toán trên TikTok như bình thường, bot không thu tiền gì."
_NOTE_V11 = (
    "Số hoàn tính theo giá tham khảo. "
    "Chỉ được hoàn khi Shopee xác nhận đơn hợp lệ. Chưa phải tiền có thể rút."
)
_NOTE_V12 = (
    "Số hoàn tính theo giá tham khảo, sau dự phòng phí và thuế. "
    "Chỉ được hoàn khi Shopee xác nhận đơn hợp lệ. Chưa phải tiền có thể rút."
)
# PLAN-085 A6: TikTok Shop dùng chung cách tính với Shopee (chủ bot 2026-10-26: «giống với shopee»).
_NOTE_TIKTOK_V11 = (
    "Số hoàn là ước tính theo giá tham khảo; TikTok tính hoa hồng thật khi có đơn, có thể thấp hơn. "
    "Chỉ được hoàn khi TikTok xác nhận đơn hợp lệ. Chưa phải tiền có thể rút."
)
_NOTE_TIKTOK_V12 = (
    "Số hoàn là ước tính theo giá tham khảo, sau dự phòng phí và thuế; TikTok tính hoa hồng thật khi có đơn, "
    "có thể thấp hơn. "
    "Chỉ được hoàn khi TikTok xác nhận đơn hợp lệ. Chưa phải tiền có thể rút."
)
# Rà soát P3: tạo link TikTok chạy nền, thẻ link tới sau vài giây qua hàng đợi chung.
TIKTOK_WORKING = (
    "⏳ <b>Đang tạo link TikTok Shop…</b>\n"
    "Vài giây nữa bot gửi link và số hoàn nhé. Quá 1 phút chưa thấy thì bạn gửi lại link."
)
TIKTOK_NOT_OPEN = (
    "🎵 <b>Bot chưa hỗ trợ link TikTok Shop</b>\n"
    "Hiện bot chỉ hoàn tiền cho sản phẩm Shopee. Bạn gửi link shopee.vn hoặc s.shopee.vn nhé."
)
TIKTOK_NOT_PROMOTABLE = (
    "⚠️ <b>Sản phẩm này không có hoa hồng TikTok</b>\n"
    "TikTok không trả hoa hồng cho món này nên bot không tạo được link hoàn tiền. Bạn thử món khác nhé."
)
TIKTOK_NO_INFO = (
    "⏳ <b>Chưa lấy được thông tin sản phẩm TikTok</b>\n"
    "Bot chưa tính được số hoàn cho món này. Bạn thử gửi lại sau ít phút nhé."
)


_TAG = re.compile(r"<(/?)(b|i|u|s|code|pre)>")
_ANY_TAG = re.compile(r"<[^>]+>")


def visible_len(text: str) -> int:
    """Độ dài Telegram tính cho giới hạn tin: chữ hiện ra sau khi bỏ thẻ (URL trong <a href> không tính), UTF-16."""
    return len(html.unescape(_ANY_TAG.sub("", text)).encode("utf-16-le")) // 2


def fit_html(text: str, limit: int = 4000) -> str:
    """Cắt tin HTML Telegram cho vừa giới hạn: cắt ở cuối dòng, đóng thẻ còn mở (cắt thô làm Telegram từ chối tin).

    Đo theo visible_len (chủ bot 2026-10-31: bài relay 21 link an_redir bị cắt mất mục cuối dù chữ chỉ ~2.300 ký tự).
    """
    if visible_len(text) <= limit:
        return text
    cut = text
    while True:
        cut = cut[: cut.rfind("\n")] if "\n" in cut else cut[: max(0, len(cut) - 40)]
        cut = cut[: cut.rfind("<")] if cut.rfind("<") > cut.rfind(">") else cut
        opened: list[str] = []
        for closing, tag in _TAG.findall(cut):
            if closing and opened and opened[-1] == tag:
                opened.pop()
            elif not closing:
                opened.append(tag)
        result = cut + "".join(f"</{tag}>" for tag in reversed(opened)) + "\n…"
        if visible_len(result) <= limit or not cut:
            return result

@dataclass(frozen=True)
class BotReply:
    """text rỗng: chỉ trả lời callback (toast/popup), không gửi hay sửa tin."""

    text: str
    button_url: str | None = None
    inline_keyboard: Keyboard | None = None
    callback_query_id: str | None = None
    # Chữ trên nút mở `button_url`; None: «🛒 Mua trên Shopee».
    button_label: str | None = None
    edit_message_id: int | None = None
    delete_message_id: int | None = None
    toast: str | None = None
    show_alert: bool = False
    # (tên file, nội dung): gửi kèm một file, ví dụ CSV đơn hàng cho admin.
    document: tuple[str, bytes] | None = None
    # (tên file, ảnh PNG, chú thích): gửi kèm một ảnh, ví dụ mã QR chuyển khoản.
    photo: tuple[str, bytes, str] | None = None

    def markup(self) -> dict | None:
        rows: list[list[dict]] = []
        if self.button_url and _is_safe_button_url(self.button_url):
            rows.append([{"text": self.button_label or BUY_BUTTON, "url": self.button_url.strip()}])
        for row in self.inline_keyboard or ():
            btn_row = []
            for label, data in row:
                if _is_safe_button_url(data):
                    btn_row.append({"text": label, "url": data.strip()})
                else:
                    btn_row.append({"text": label, "callback_data": data})
            rows.append(btn_row)
        return {"inline_keyboard": rows} if rows else None


def _is_safe_button_url(url: str | None) -> bool:
    """Kiểm tra URL nút bấm hợp lệ cho Telegram inline keyboard.

    Chỉ chấp nhận các scheme an toàn: https://, http://, tg://.
    Từ chối các scheme nguy hiểm (javascript:, data:) và khoảng trắng/newline.
    """
    if not url or not isinstance(url, str):
        return False
    url_stripped = url.strip()
    if not url_stripped:
        return False
    if any(c in url_stripped for c in (" ", "\t", "\r", "\n")):
        return False
    return url_stripped.startswith(("https://", "http://", "tg://"))


def rate_limited_reply(cooldown_sec: int) -> BotReply:
    minutes = max(1, (max(0, cooldown_sec) + 59) // 60)
    return BotReply(
        "⏳ <b>Bạn gửi hơi nhiều link</b>\n"
        f"Mình tạm dừng nhận link mới khoảng {minutes} phút để bot không bị quá tải.\n"
        "Link đã tạo trước đó vẫn dùng được."
    )


def same_item_voucher_reply(affiliate_url: str | None) -> BotReply:
    """Khách gửi lại đúng món vừa tạo (AffiPad bật) — không tạo chữ ký mới, giữ nút Mua link cũ."""
    return BotReply(SAME_ITEM_VOUCHER, button_url=affiliate_url if affiliate_url else None)


# Nhãn khuyến mãi shop gắn ở đầu tên («[MUA 2 TẶNG 1]», «【DAILY】»): bỏ khi hiện tên món cho khách.
PROMO_TAG = re.compile(r"^\s*(?:[\[【(][^\]】)]{0,40}[\]】)]\s*)+")


def buyer_name(name: str) -> str:
    text = " ".join(PROMO_TAG.sub("", name or "").split()) or " ".join((name or "").split())
    head = re.split(r"[,|]", text, maxsplit=1)[0].strip(" .-")
    if 8 <= len(head) <= 52:
        return head
    if len(text) <= 52:
        return text
    cut = text[:51].rsplit(" ", 1)[0]
    return (cut or text[:51]).rstrip(" ,.-") + "…"


# Đối chiếu AMS 2026-10-27: Shopee Comm AddLiveTag báo trên 2,5% không phải đơn nào cũng được. Bot báo mức thận trọng;
# không ghi số «thêm tới Xđ» vì khách cộng lại và lấy tổng làm mốc (tâm lý neo số, chủ bot duyệt 2026-10-27).
EXTRA_NOTE = " · <i>có thể cao hơn</i>"
# PLAN-225: 3 trong 4 món TikTok đầu tiên có tỷ lệ hoa hồng thật thấp hơn tỷ lệ RioHub báo lúc tạo link.
TIKTOK_LOWER_NOTE = " · <i>có thể thấp hơn</i>"


def _tip_data(v12: bool, tiktok: bool, capped: bool, fb: bool = False) -> str:
    flags = ("2" if v12 else "") + ("t" if tiktok else "") + ("c" if capped else "") + ("f" if fb else "")
    return f"{TIP}:{flags}" if flags else TIP


def _render_card(name: str, price_vnd: int, cashback_vnd: int, affiliate_url: str, v12: bool = False,
                 tiktok: bool = False, extra_vnd: int = 0, capped: bool = False,
                 rank_line: str | None = None, xtra: bool = False) -> BotReply:
    """Thẻ link: tên, giá tham khảo, số hoàn, nhắc xoá món trong giỏ (khi có hoàn), lời bấm nút ngay trên nút.
    Link Meta (PLAN-174): hiện lưu ý voucher FB trên thẻ. Lưu ý khác ở nút 🛡️ (tip_reply)."""
    safe_name = html.escape(buyer_name(name))
    fb = (not tiktok) and is_meta_signed(affiliate_url)
    amount = (f"💰 <b>Hoàn dự kiến: khoảng</b> <b>{format_vnd(cashback_vnd)}</b>" + (TIKTOK_LOWER_NOTE if tiktok else EXTRA_NOTE if extra_vnd > 0 else "")
              if cashback_vnd > 0 else "💰 Món này hiện không có tiền hoàn.")
    if tiktok:
        buy_line = TIKTOK_BUY_HINT
    elif fb:
        buy_line = IG_VOUCHER_LEAD if meta_channel(affiliate_url) == "ig" else FB_VOUCHER_LEAD
    else:
        buy_line = BUY_HINT
    lines = [
        f"🛍️ <b>{safe_name}</b>" + (" · 🎵 TikTok Shop" if tiktok else ""),
        f"🏷️ Giá tham khảo: {format_vnd(price_vnd)}",
        amount,
        *([rank_line] if rank_line and cashback_vnd > 0 else []),
        *([XTRA_HINT] if xtra and cashback_vnd > 0 else []),
        *([CART_HINT] if cashback_vnd > 0 else []),
        buy_line,
        *([FB_VOUCHER_HINT] if fb else []),
    ]
    tip = _tip_data(v12, tiktok, capped and cashback_vnd > 0, fb and cashback_vnd > 0)
    keyboard = (((TIP_LABEL, tip),),) if cashback_vnd > 0 else None
    return BotReply(text="\n".join(lines), button_url=affiliate_url, inline_keyboard=keyboard,
                    button_label=TIKTOK_BUY_BUTTON if tiktok else None)


def tip_reply(data: str) -> BotReply:
    """Trang 🛡️ Lưu ý của một thẻ link (cờ trong callback u:tip:<cờ>). Thẻ cũ «u:tip» không cờ: bản Shopee V1.1."""
    flags = data.removeprefix(TIP).removeprefix(":")
    tiktok = "t" in flags
    note = (_NOTE_TIKTOK_V12 if tiktok else _NOTE_V12) if "2" in flags else (_NOTE_TIKTOK_V11 if tiktok else _NOTE_V11)
    lines = ["🛡️ <b>Lưu ý trước khi mua</b>", "", BUY_RULE, CART_RULE, ITEM_RULE,
             TIKTOK_VOUCHER_RULE if tiktok else VOUCHER_RULE]
    lines += [FB_VOUCHER_RULE] if ("f" in flags and not tiktok) else []
    lines += [CAPPED_RULE] if "c" in flags else []
    lines += [ORDER_DELAY_RULE, "", TIKTOK_TRUST_LINE if tiktok else TRUST_LINE, "", f"ⓘ <i>{note}</i>"]
    return BotReply("\n".join(lines))


# Khi admin mở TikTok Shop cho khách (🎵 chế độ «all»), các trang chung nhắc cả hai sàn. Chưa mở thì giữ nguyên chữ
# Shopee để không hứa điều bot chưa làm. Câu gốc phải còn nguyên văn trong messages.py / zalo_render.py (test canh).
TIKTOK_OPEN_PHRASES = (
    ("Xem món Shopee được hoàn bao nhiêu", "Xem món Shopee, TikTok Shop được hoàn bao nhiêu"),
    ("Dán link sản phẩm Shopee", "Dán link sản phẩm Shopee hoặc TikTok Shop"),
    ("Mở sản phẩm trên Shopee,", "Mở sản phẩm trên Shopee hoặc TikTok Shop,"),
    ("và nút <b>🛒 Mua trên Shopee</b>.", "và nút <b>🛒 Mua</b>."),
    ("và link <b>🛒 Mua trên Shopee</b>.", "và link <b>🛒 Mua</b>."),
    ("Bạn thanh toán trực tiếp trên Shopee.", "Bạn thanh toán trực tiếp trên Shopee hoặc TikTok Shop."),
    ("<b>không bảo đảm Shopee sẽ ghi nhận hoa hồng</b>", "<b>không bảo đảm sàn sẽ ghi nhận hoa hồng</b>"),
    ("Shopee trả cho chương trình một khoản hoa hồng", "sàn (Shopee, TikTok Shop) trả cho chương trình một khoản hoa hồng"),
    ("Shopee tính trên số tiền bạn thực trả", "Sàn tính trên số tiền bạn thực trả"),
    ("khi Shopee đối soát xong", "khi sàn đối soát xong"),
    ("khi Shopee đã duyệt và thanh toán hoa hồng", "khi sàn đã duyệt và thanh toán hoa hồng"),
    ("Mình cần link sản phẩm Shopee: shopee.vn hoặc link rút gọn s.shopee.vn.",
     "Mình cần link sản phẩm Shopee (shopee.vn, s.shopee.vn) hoặc TikTok Shop (vt.tiktok.com)."),
)


def with_tiktok(text: str) -> str:
    for old, new in TIKTOK_OPEN_PHRASES:
        text = text.replace(old, new)
    return text


def home_reply(show_rank: bool = False, show_wallet: bool = False, show_deals: bool = False,
               wallet_open: bool | None = None, show_voucher: bool = False, show_invite: bool = False) -> BotReply:
    """wallet_open: ví mở rút thật (đổi câu ⓘ); None thì theo show_wallet. Ví xem trước: show_wallet, chưa mở."""
    open_ = show_wallet if wallet_open is None else wallet_open
    return BotReply(HOME_WALLET if open_ else HOME,
                    inline_keyboard=home_keyboard(show_rank, show_wallet, show_deals, show_voucher, show_invite))


def page_reply(text: str) -> BotReply:
    return BotReply(text, inline_keyboard=PAGE_KEYBOARD)


def invalid_link_reply(text: str = "") -> BotReply:
    """Không phải link sản phẩm. Tin có dáng link (sai sàn, thiếu mã món) thì cảnh báo; tin chữ thường thì nhắc nhẹ."""
    if text and not _LOOKS_LIKE_LINK.search(text):
        return BotReply(CHAT_TEXT, inline_keyboard=GUIDE_KEYBOARD)
    return BotReply(INVALID_LINK, inline_keyboard=GUIDE_KEYBOARD)


def food_link_reply(affiliate_url: str | None = None) -> BotReply:
    return BotReply(FOOD_LINK, button_url=affiliate_url, button_label=FOOD_BUTTON if affiliate_url else None,
                    inline_keyboard=GUIDE_KEYBOARD)


def render_success(name: str, price_vnd: int, cashback_vnd: int, affiliate_url: str, tiktok: bool = False,
                   extra_vnd: int = 0, capped: bool = False, rank_line: str | None = None,
                   xtra: bool = False) -> BotReply:
    return _render_card(name, price_vnd, cashback_vnd, affiliate_url, False, tiktok, extra_vnd, capped, rank_line, xtra)


def render_success_v12(name: str, price_vnd: int, cashback_vnd: int, affiliate_url: str,
                       tiktok: bool = False, extra_vnd: int = 0, capped: bool = False,
                       rank_line: str | None = None, xtra: bool = False) -> BotReply:
    return _render_card(name, price_vnd, cashback_vnd, affiliate_url, True, tiktok, extra_vnd, capped, rank_line, xtra)


def render_degraded_unquoted(affiliate_url: str) -> BotReply:
    """PLAN-177: link tạo được nhưng chưa có số hoàn — không bịa giá/HH."""
    return BotReply(DEGRADED_UNQUOTED, button_url=affiliate_url, button_label=BUY_BUTTON)


CHOICE_FB = f"🎟 Mã giảm {offers.FB.short}"
CHOICE_IG = f"🎟 Mã giảm {offers.IG.short}"
CHOICE_NO_AMOUNT = "💰 <b>Chưa xem được số tiền hoàn.</b> Đơn hợp lệ mua qua link vẫn được tính hoàn."
CHOICE_LEAD = "👉 Chọn mã giảm để lấy link mua"
VOUCHER_NOTE = (
    "⚠️ <b>Lưu ý mã giảm giá</b>\n"
    "• Không thấy mã: món có thể bị lọc hoặc hết lượt. Thêm lượt khoảng 0h, 9h, 15h, 20h.\n"
    "• Mã có thể về trễ 30–40 giây.\n"
    "• Link hết hạn nhanh, dùng ngay."
)
CHOICE_EXPIRED = (
    "⏳ <b>Tin chọn mã đã cũ</b>\n"
    "Gửi lại link món để lấy mã mới."
)
CHOICE_NOT_YOURS = "Nút này không phải của bạn."
UNSIGNED_NOTE = "Chưa gắn được mã kênh này. Link bên dưới vẫn mua được và vẫn được tính hoàn."


def channel_choice_reply(
    name: str,
    choice_id: int,
    price_vnd: int | None = None,
    cashback_vnd: int | None = None,
    rank_line: str | None = None,
    *,
    extra_vnd: int = 0,
    capped: bool = False,
    v12: bool = False,
    price_day: str | None = None,
) -> BotReply:
    """Tin 1: tên, giá, hoàn dự kiến (kèm «có thể cao hơn», dòng hạng), nhắc xoá giỏ, hai nút mã, nút 🛡️ lưu ý.
    Chưa có link mua. PLAN-261: thẻ hai bước giữ lại các dòng của thẻ cũ (chủ bot 2026-11-03, duyệt lại 23/12)."""
    has_cashback = cashback_vnd is not None and cashback_vnd > 0
    lines = [f"🛍️ <b>{html.escape(buyer_name(name))}</b>"]
    if price_vnd is not None:
        lines.append(f"🏷️ Giá tham khảo: {format_vnd(price_vnd)}" + (f" <i>(giá ngày {price_day})</i>" if price_day else ""))
    if has_cashback:
        lines.append(f"💰 <b>Hoàn thêm dự kiến: khoảng</b> <b>{format_vnd(cashback_vnd)}</b>"
                     + (EXTRA_NOTE if extra_vnd > 0 else ""))
        if rank_line:
            lines.append(rank_line)
        lines.append(CART_HINT)
    elif cashback_vnd == 0:
        lines.append("💰 Món này hiện không có tiền hoàn.")
    else:
        lines += [CHOICE_NO_AMOUNT, CART_HINT]
    lines += ["", CHOICE_LEAD]
    keyboard = (
        ((CHOICE_FB, f"u:ch:fb:{choice_id}"),),
        ((CHOICE_IG, f"u:ch:ig:{choice_id}"),),
    ) + ((((TIP_LABEL, _tip_data(v12, False, capped)),),) if has_cashback else ())
    return BotReply("\n".join(lines), inline_keyboard=keyboard)


def channel_buy_reply(name: str, channel: str, affiliate_url: str, *, voucher: bool) -> BotReply:
    """Tin 2: lưu ý mã giảm giá và một nút mua. Không lặp số hoàn."""
    title = "Facebook" if channel == "fb" else "Instagram"
    head = f"✅ Đã gắn mã giảm {title}" if voucher else f"⚠️ Chưa gắn được mã giảm {title}"
    lines = [head, f"🛍️ <b>{html.escape(buyer_name(name))}</b>", "", VOUCHER_NOTE]
    if not voucher:
        lines += ["", UNSIGNED_NOTE]
    return BotReply("\n".join(lines), button_url=affiliate_url, button_label=BUY_BUTTON)


# --- Ví hoàn tiền (PLAN-066) -------------------------------------------------

ICT = ZoneInfo("Asia/Ho_Chi_Minh")
WALLET_CLOSED = (
    "⏳ <b>Chưa mở rút tiền</b>\n"
    "Bot chưa chi trả tiền hoàn. Đơn mua qua link vẫn được ghi lại, xem ở /donhang."
)
WALLET_CLOSED_ALERT = "Chưa mở rút tiền."
# Ví xem trước (chủ bot duyệt 2026-10-28): khoá tài chính chưa mở thì khách vẫn xem tiền hoàn của mình, không rút.
WALLET_PREVIEW = "⏳ Chưa mở rút tiền: bot chỉ chi khi sàn đã duyệt và thanh toán hoa hồng. Các số dưới đây là tạm tính."
WALLET_BACK: Keyboard = ((("◀️ Ví của tôi", "u:p:wallet"),),)
def _lower(label: str) -> str:
    """Tên gọi đặt giữa câu: hạ chữ đầu («Chờ Shopee trả» → «chờ Shopee trả»)."""
    return label[:1].lower() + label[1:]


# Trạng thái tiền hoàn của một đơn (cùng tên gọi với admin, money_flow.py).
ENTRY_LABELS = {
    "pending": "Đơn đang xử lý",
    "holding": WAIT_PLATFORM,
    "available": IN_WALLET,
    "cancelled": "Không được hoàn",
}
# Shopee trả hoa hồng theo kỳ thanh toán; tiền hoàn của đơn vào ví khi kỳ đó Shopee đã trả.
WALLET_RULE = "Tiền hoàn vào ví khi sàn trả hoa hồng của đơn (thường 3–7 ngày sau khi đơn hoàn thành, có thể lâu hơn)"
BANK_PICK = (
    "🏦 <b>Tài khoản nhận tiền</b>\n\n"
    "Bấm chọn ngân hàng của bạn.\n\n"
    "ⓘ Không thấy ngân hàng của bạn thì chưa hỗ trợ; bạn dùng một tài khoản ngân hàng khác nhé."
)
BANK_ERRORS = {
    "format": "Thiếu thông tin. Gửi số tài khoản rồi tới tên chủ tài khoản.",
    "bank": "Bạn bấm chọn ngân hàng trước, rồi gửi số tài khoản và tên.",
    "account": "Số tài khoản chỉ gồm 6–19 chữ số, đặt trước tên.",
    "name": "Tên chủ tài khoản chỉ gồm chữ cái và khoảng trắng, không có số.",
}
WITHDRAW_ERRORS = {
    "disabled": WALLET_CLOSED,
    "no_bank": "🏦 <b>Chưa có tài khoản nhận tiền</b>\nBấm Tài khoản nhận tiền để khai trước khi rút.",
    "pending_exists": "📤 <b>Bạn đang có một yêu cầu rút chờ chuyển</b>\nYêu cầu này xong bạn mới tạo được yêu cầu mới. Bot sẽ báo khi admin chuyển xong.",
    "below_min": "⏳ <b>Chưa đủ số tối thiểu để rút</b>\nTiền hoàn cộng dần khi sàn trả hoa hồng các đơn tiếp theo.",
    # Khoá tài chính (hardening V1): chưa có bằng chứng Shopee đã trả hoặc vượt số Shopee đã trả.
    "locked": "⏳ <b>Chưa mở rút tiền</b>\nBot chỉ chi khi sàn đã duyệt và thanh toán hoa hồng. Tiền hoàn của bạn vẫn được ghi lại.",
    "fund": "⏳ <b>Chưa rút được lúc này</b>\nTiền sàn thanh toán chưa về đủ. Bạn thử lại sau vài ngày nhé.",
    # PLAN-078
    "terms": "📋 <b>Cần đồng ý điều khoản chi trả</b>\nMở /dieukien, đọc và bấm đồng ý bản hiện hành rồi rút lại.",
    "insufficient": "⏳ <b>Số tiền lớn hơn số đang rút được</b>\nMở lại ví để xem số rút được.",
    "limits_missing": "⏳ <b>Chưa mở rút tiền</b>\nHạn mức rút chưa được duyệt.",
    "over_request_limit": "⏳ <b>Vượt hạn mức một lần rút</b>\nMở lại 👛 Ví: dòng Rút đã ghi đúng số tối đa được rút lần này.",
    "over_daily_limit": "⏳ <b>Hôm nay bạn đã rút tới hạn mức ngày</b>\nBạn rút tiếp từ ngày mai nhé.",
    "over_monthly_limit": "⏳ <b>Tháng này bạn đã rút tới hạn mức tháng</b>\nBạn rút tiếp từ tháng sau nhé.",
    # ADR-059: đổi tài khoản thì chờ 7 ngày, admin xác minh được thì rút sớm hơn.
    "bank_cooldown": (
        "🏦 <b>Bạn vừa đổi tài khoản nhận tiền</b>\n"
        "Để an toàn, bot chờ 7 ngày rồi mới chuyển về tài khoản mới. Cần rút sớm hơn, nhắn /hotro để admin xác minh."
    ),
}
PAYOUT_CUSTOMER_STATUS = {
    "requested": "đã gửi, chờ kiểm tra",
    "under_review": "đang kiểm tra",
    "approved_for_payment": "đã duyệt, chờ chuyển",
    "processing": "đang chuyển",
    "sent_unconfirmed": "đã chuyển, chờ ngân hàng xác nhận",
    "needs_review": "cần kiểm tra thêm",
}


def vn_date(stamp: str | None) -> str:
    if not stamp:
        return "-"
    try:
        moment = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return stamp
    return moment.astimezone(ICT).strftime("%d/%m/%Y")


def _entry_line(entry) -> str:
    label = ENTRY_LABELS.get(entry["status"], entry["status"])
    if int(entry["cashback_vnd"]) < 0:
        label = "Sàn giảm hoa hồng, trừ lại"
    elif entry["status"] == "holding" and entry["available_at"]:
        label = f"Vào ví ngày {vn_date(entry['available_at'])}"
    return f"• {html.escape(buyer_name(entry['item_name'] or '-'))} · <b>{format_vnd(int(entry['cashback_vnd']))}</b> · {label}"


def wallet_reply(settings, balance, entries, bank, open_request, notice: str = "", limits=None,
                 request_vnd: int | None = None, preview: bool = False) -> BotReply:
    """settings, balance, bank: kiểu trong wallet.py; entries, open_request: dòng SQLite; limits: payouts.LimitPolicy.
    request_vnd: số nút Rút sẽ tạo (cắt theo hạn mức còn lại); None thì bằng số có thể rút.
    preview: ví chưa mở rút: chỉ xem số tiền và đơn, không có nút Rút / tài khoản nhận tiền."""
    if preview:
        notice = WALLET_PREVIEW
    withdrawable = max(0, balance.withdrawable_vnd)
    request = withdrawable if request_vnd is None else max(0, min(request_vnd, withdrawable))
    lines = ["👛 <b>Ví hoàn tiền</b>", ""]
    if notice:
        lines += [notice, ""]
    lines += [
        f"✅ {IN_WALLET} (rút được): <b>{format_vnd(withdrawable)}</b>",
        f"⏳ {WAIT_PLATFORM}: <b>{format_vnd(balance.pending_vnd)}</b>",
    ]
    if open_request is not None:
        label = PAYOUT_CUSTOMER_STATUS.get(open_request["status"], open_request["status"])
        lines.append(f"📤 {RESERVED}: <b>{format_vnd(int(open_request['amount_vnd']))}</b> · {label}")
    lines.append(f"💸 {PAID_OUT} cho bạn: <b>{format_vnd(balance.paid_vnd)}</b>")
    if balance.withdrawable_vnd < 0:
        lines.append(
            f"⚠️ {OWED_BACK}: <b>{format_vnd(-balance.withdrawable_vnd)}</b> (sàn giảm hoặc huỷ hoa hồng đơn đã rút). "
            "Đơn sau sẽ bù vào trước."
        )
    lines += ["", "🧾 <b>Đơn gần đây</b>"]
    lines += [_entry_line(entry) for entry in entries] or ["Chưa có đơn nào qua link của bạn."]
    if not preview:
        lines += ["", f"🏦 Nhận tiền: {html.escape(bank.masked)}" if bank else "🏦 Chưa khai tài khoản nhận tiền."]
    lines += [
        "",
        f"ⓘ {WALLET_RULE}"
        + (f", sau {settings.hold_days} ngày giữ" if settings.hold_days else "")
        + f". Rút từ {format_vnd(settings.min_withdraw_vnd)}.",
    ]
    if limits is not None:
        lines.append(
            f"ⓘ Hạn mức rút: {format_vnd(limits.max_per_request_vnd)} mỗi lần · {format_vnd(limits.daily_total_vnd)} "
            f"mỗi ngày · {format_vnd(limits.monthly_total_vnd)} mỗi tháng."
        )
    if request < withdrawable and request >= settings.min_withdraw_vnd:
        lines.append(f"ⓘ Lần này rút được {format_vnd(request)} theo hạn mức; phần còn lại rút lần sau.")
    if preview:
        return BotReply("\n".join(lines), inline_keyboard=((("📦 Đơn hàng của tôi", "u:p:orders"),),
                                                            (("◀️ Trang chủ", "u:p:home"),)))
    rows: list[tuple[tuple[str, str], ...]] = []
    if open_request is None and bank and request >= settings.min_withdraw_vnd:
        rows.append(((f"💸 Rút {format_vnd(request)}", "u:w:out"),))
    rows.append((("🏦 Tài khoản nhận tiền", "u:w:bank"),))
    rows.append((("◀️ Trang chủ", "u:p:home"),))
    return BotReply("\n".join(lines), inline_keyboard=tuple(rows))


def bank_pick_reply(banks: dict[str, tuple[str, str]], notice: str = "") -> BotReply:
    """banks: wallet.BANKS. Ba ngân hàng một hàng."""
    buttons = [(name, f"u:w:bk:{code}") for code, (_bin, name) in banks.items()]
    rows = [tuple(buttons[i : i + 3]) for i in range(0, len(buttons), 3)]
    text = f"⚠️ {notice}\n\n{BANK_PICK}" if notice else BANK_PICK
    return BotReply(text, inline_keyboard=(*rows, (("✖️ Hủy", "u:p:wallet"),)))


def bank_prompt_reply(bank_name: str, error: str | None = None) -> BotReply:
    text = (
        f"🏦 <b>{html.escape(bank_name)}</b>\n\n"
        "Gửi số tài khoản rồi tới tên chủ tài khoản, ví dụ:\n"
        "<code>0123456789 Nguyen Van A</code>\n\n"
        "ⓘ Tên phải đúng tên chủ tài khoản; nếu sai, ngân hàng sẽ trả lại tiền chuyển."
    )
    if error is not None:
        text = f"⚠️ {BANK_ERRORS.get(error, BANK_ERRORS['format'])}\n\n{text}"
    return BotReply(text, inline_keyboard=((("🔁 Chọn ngân hàng khác", "u:w:bank"),), (("✖️ Hủy", "u:p:wallet"),)))


def withdraw_confirm_reply(amount_vnd: int, bank, balance_vnd: int | None = None) -> BotReply:
    rest = ""
    if balance_vnd is not None and balance_vnd > amount_vnd:
        rest = f"Số dư {format_vnd(balance_vnd)}; phần còn lại rút lần sau (hạn mức).\n"
    text = (
        "💸 <b>Xác nhận rút tiền</b>\n\n"
        f"Số tiền: <b>{format_vnd(amount_vnd)}</b>\n"
        + rest
        + f"Về: {html.escape(bank.masked)}\n"
        f"Chủ tài khoản: {html.escape(bank.account_name)}\n\n"
        "ⓘ Admin kiểm tra tên người nhận rồi chuyển khoản tay trong 3–7 ngày làm việc. Bot báo khi chuyển xong."
    )
    return BotReply(text, inline_keyboard=((("✅ Xác nhận rút", "u:w:out:ok"),), (("◀️ Ví của tôi", "u:p:wallet"),)))


def withdraw_done_reply(payout) -> BotReply:
    text = (
        "📤 <b>Đã gửi yêu cầu rút</b>\n\n"
        f"Số tiền: <b>{format_vnd(int(payout['amount_vnd']))}</b>\n"
        f"Nội dung chuyển khoản: <code>{html.escape(payout['transfer_note'] or '')}</code>\n\n"
        "Bot sẽ báo khi admin chuyển xong."
    )
    return BotReply(text, inline_keyboard=WALLET_BACK)


def withdraw_error_reply(code: str) -> BotReply:
    return BotReply(WITHDRAW_ERRORS.get(code, WITHDRAW_ERRORS["below_min"]), inline_keyboard=WALLET_BACK)


def entry_notice(
    status: str,
    item_name: str,
    cashback_vnd: int,
    available_at: str | None,
    hold_days: int,
    estimated_vnd: int | None = None,
    invite_pct: int | None = None,
) -> str:
    """Tin báo khách khi đơn đổi trạng thái. estimated_vnd: số đã báo lúc tạo link.
    invite_pct: Mời bạn đang bật → tin vui (đơn hoàn thành / tiền vào ví) kèm một dòng rủ bạn (chủ bot 13/11:
    Mời bạn 0 lượt; lúc khách vừa có tiền là lúc dễ rủ bạn nhất)."""
    invite = (f"\n\n🤝 Rủ bạn bè dùng bot: mỗi đơn của bạn ấy, bạn được thêm {invite_pct}% hoa hồng. "
              "Gõ /moiban để lấy link mời.") if invite_pct else ""
    item = html.escape(buyer_name(item_name or "-"))
    if status == "pending":
        lower = ""
        if estimated_vnd and cashback_vnd < estimated_vnd:
            lower = (
                f"Lúc tạo link bot báo khoảng {format_vnd(estimated_vnd)} theo giá tham khảo. "
                f"Sàn tính lại trên số tiền bạn thực trả (sau voucher, xu, giảm giá) nên còn {format_vnd(cashback_vnd)}.\n\n"
            )
        return (
            "🛒 <b>Có đơn mới qua link của bạn</b>\n\n"
            f"🛍️ {item}\n💰 Hoàn tạm tính: <b>{format_vnd(cashback_vnd)}</b>\n\n"
            + lower
            + "ⓘ Sàn đang xử lý đơn. Số hoàn chốt khi đơn hoàn thành, bot sẽ báo tiếp."
        )
    if status == "holding":
        return (
            "✅ <b>Đơn đã hoàn thành</b>\n\n"
            f"🛍️ {item}\n💰 Hoàn tạm tính: <b>{format_vnd(cashback_vnd)}</b>\n\n"
            f"ⓘ Tiền hoàn đang {_lower(WAIT_SHOPEE)} hoa hồng cho đơn này (Shopee trả theo kỳ). Bot báo khi tiền vào ví."
            + invite
        )
    if status == "available":
        return (
            "💰 <b>Tiền hoàn đã vào ví</b>\n\n"
            f"🛍️ {item}\n+<b>{format_vnd(cashback_vnd)}</b>\n\n"
            "Gõ /vi để xem số dư và rút tiền."
            + invite
        )
    return (
        "❌ <b>Đơn không được hoàn</b>\n\n"
        f"🛍️ {item}\n"
        "Đơn bị huỷ hoặc trả hàng nên sàn không trả hoa hồng."
    )


PAYOUT_RELEASED_TITLES = {
    "rejected": "Yêu cầu rút không được duyệt",
    "cancelled": "Yêu cầu rút đã huỷ",
    "failed": "Chuyển tiền không thành công",
    "returned": "Ngân hàng hoàn lại tiền",
}


def payout_notice(payout, paid: bool, status: str | None = None, bank_ref: str | None = None) -> str:
    """paid: đã chuyển (kèm mã giao dịch ngân hàng nếu có); không thì tiền trở lại ví, tiêu đề theo status."""
    amount = format_vnd(int(payout["amount_vnd"]))
    if paid:
        ref = f"Mã giao dịch: <code>{html.escape(bank_ref)}</code>\n" if bank_ref else ""
        return (
            "💸 <b>Đã chuyển tiền hoàn</b>\n\n"
            f"Số tiền: <b>{amount}</b>\n"
            f"Nội dung: <code>{html.escape(payout['transfer_note'] or '')}</code>\n"
            + ref
            + "\nBạn kiểm tra tài khoản giúp mình nhé."
        )
    title = PAYOUT_RELEASED_TITLES.get(status or "", "Yêu cầu rút chưa hoàn tất")
    return (
        f"⚠️ <b>{title}</b>\n\n"
        f"Số tiền {amount} đã trở lại ví. Bạn kiểm tra lại tài khoản nhận tiền rồi rút lại, "
        "hoặc gõ /hotro để hỏi lý do."
    )


# --- Điều khoản theo phiên bản (PLAN-077) ---------------------------------------------------------

def _vn_stamp(stamp: str | None) -> str:
    if not stamp:
        return "-"
    moment = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return moment.astimezone(ICT).strftime("%d/%m/%Y")


def terms_home_reply(version, accepted_at: str | None, wallet_open: bool = False) -> BotReply:
    """/dieukien khi có bản điều khoản đang công bố. Xem không phải đồng ý: nút đồng ý tách riêng."""
    lines = [
        f"📋 <b>{html.escape(version.title)}</b>",
        f"Phiên bản <b>{html.escape(version.version)}</b> · hiệu lực từ {_vn_stamp(version.effective_from)}",
        "",
        "Bấm từng mục để đọc. " + (
            f"✅ Bạn đã đồng ý phiên bản này ngày {_vn_stamp(accepted_at)}."
            if accepted_at
            else "Bạn chưa xác nhận phiên bản này. Đọc xong, nếu đồng ý thì bấm nút cuối."
        ),
        "",
        "ⓘ Số hoàn trên link là dự kiến." if wallet_open else "ⓘ Chưa mở rút tiền và chi trả. Số hoàn trên link là dự kiến.",
    ]
    rows: list[tuple[tuple[str, str], ...]] = [((label, f"u:t:s:{key}"),) for key, label, _body in version.sections]
    if not accepted_at:
        rows.append((("✅ Tôi đã đọc và đồng ý", f"u:t:ok:{version.id}"),))
    rows.append((("📩 Hỗ trợ", "u:p:support"), ("◀️ Trang chủ", "u:p:home")))
    return BotReply("\n".join(lines), inline_keyboard=tuple(rows))


def terms_section_reply(version, key: str) -> BotReply | None:
    found = version.section(key)
    if found is None:
        return None
    _key, label, body = found
    text = f"<b>{html.escape(label)}</b> · phiên bản {html.escape(version.version)}\n\n{body}"
    return BotReply(text, inline_keyboard=((("◀️ Điều khoản", "u:p:rules"),),))


TERMS_REQUIRED = (
    "📋 <b>Cần xác nhận điều khoản</b>\n"
    "Trước khi tạo link mới, bạn đọc điều khoản hiện hành và bấm đồng ý.\n"
    "Đơn và yêu cầu hỗ trợ cũ của bạn vẫn xem được bình thường."
)


# --- Hỗ trợ và khiếu nại (PLAN-077) ---------------------------------------------------------------

SUPPORT_HOME = (
    "📩 <b>Hỗ trợ và khiếu nại</b>\n\n"
    "Chọn vấn đề, rồi mô tả ngắn gọn. Nếu có, ghi kèm mã đơn hoặc <b>Mã link</b> "
    "(8 ký tự, xem trong 📦 Đơn hàng của tôi → chọn đơn).\n\n"
    "ⓘ Bot không bao giờ hỏi mật khẩu, OTP, cookie Shopee hay thông tin thẻ. Đừng gửi những thông tin này."
)
SUPPORT_ASK = (
    "✍️ <b>{category}</b>\n\n"
    "Gửi một tin mô tả vấn đề (tối đa 1.000 ký tự): bạn mua gì, khoảng ngày nào, mã đơn nếu có.\n"
    "Quá 15 phút chưa gửi thì bạn chọn lại vấn đề nhé."
)
SUPPORT_REPLY_ASK = (
    "✍️ <b>Bổ sung cho yêu cầu #{ticket}</b>\nGửi một tin (tối đa 1.000 ký tự). "
    "Quá 15 phút chưa gửi thì mở lại yêu cầu để bổ sung."
)
SUPPORT_LIMIT = (
    "⏳ Bạn đã gửi nhiều yêu cầu trong 24 giờ qua. Admin sẽ trả lời các yêu cầu đang mở; cần thêm thông tin thì "
    "bạn bổ sung vào yêu cầu cũ trong 🗂 Yêu cầu của tôi nhé."
)
SUPPORT_EMPTY = "Chưa đọc được nội dung. Gửi lại một tin bằng chữ nhé."
SUPPORT_CLOSED = "Yêu cầu này đã kết thúc. Nếu cần, gõ /hotro để mở yêu cầu mới."


def support_home_reply(categories: dict[str, str], has_tickets: bool, notice: str = "") -> BotReply:
    rows = [((label, f"u:h:c:{code}"),) for code, label in categories.items()]
    if has_tickets:
        rows.append((("🗂 Yêu cầu của tôi", "u:h:mine"),))
    rows.append((("◀️ Trang chủ", "u:p:home"),))
    text = (f"{notice}\n\n" if notice else "") + SUPPORT_HOME
    return BotReply(text, inline_keyboard=tuple(rows))


def support_prompt_reply(text: str) -> BotReply:
    return BotReply(text, inline_keyboard=((("✖️ Hủy", "u:p:support"),),))


def support_created_reply(ticket, status_label: str, is_new: bool) -> BotReply:
    head = "✅ <b>Đã nhận yêu cầu</b>" if is_new else "ℹ️ <b>Yêu cầu này đã được ghi trước đó</b>"
    text = (
        f"{head} #{ticket.id}\n"
        f"Trạng thái: {status_label}\n\n"
        "Admin sẽ kiểm tra và trả lời qua bot. Việc phụ thuộc sàn có thể mất thời gian; "
        "bot chưa cam kết thời hạn cụ thể."
    )
    return BotReply(text, inline_keyboard=((("🗂 Yêu cầu của tôi", "u:h:mine"), ("◀️ Trang chủ", "u:p:home")),))


def support_list_reply(tickets, categories: dict[str, str], statuses: dict[str, str]) -> BotReply:
    if not tickets:
        return BotReply("🗂 Bạn chưa có yêu cầu nào.", inline_keyboard=((("◀️ Hỗ trợ", "u:p:support"),),))
    lines = ["🗂 <b>Yêu cầu của tôi</b> (5 gần nhất)", ""]
    rows = []
    for ticket in tickets:
        lines.append(f"#{ticket.id} · {categories.get(ticket.category, ticket.category)} · {statuses.get(ticket.status, ticket.status)}")
        rows.append(((f"#{ticket.id} · {statuses.get(ticket.status, ticket.status)}", f"u:h:t:{ticket.id}"),))
    rows.append((("◀️ Hỗ trợ", "u:p:support"),))
    return BotReply("\n".join(lines), inline_keyboard=tuple(rows))


def support_ticket_reply(ticket, categories, statuses, replies: list[tuple[str, str]], can_reply: bool) -> BotReply:
    """replies: (người nói, nội dung) đã làm sạch; chỉ gồm trao đổi với chính khách này."""
    lines = [
        f"🎫 <b>Yêu cầu #{ticket.id}</b>",
        f"{categories.get(ticket.category, ticket.category)} · {statuses.get(ticket.status, ticket.status)}",
        f"Gửi ngày {_vn_stamp(ticket.created_at)}",
        "",
        f"<i>{html.escape(ticket.message[:400])}</i>",
    ]
    if ticket.resolution:
        lines += ["", f"Kết luận: {html.escape(ticket.resolution)}"]
    for who, text in replies[-4:]:
        lines += ["", f"<b>{who}:</b> {html.escape(text[:400])}"]
    rows = []
    if can_reply:
        rows.append((("✍️ Bổ sung thông tin", f"u:h:r:{ticket.id}"),))
    rows.append((("🗂 Yêu cầu của tôi", "u:h:mine"), ("◀️ Trang chủ", "u:p:home")))
    return BotReply("\n".join(lines), inline_keyboard=tuple(rows))


# --- Đơn hàng và thông báo đơn (PLAN-079) ------------------------------------------------------
# Tách bạch: người mua thanh toán đơn ≠ Shopee duyệt hoa hồng ≠ Shopee thanh toán hoa hồng ≠ bot chuyển tiền hoàn.

ORDER_STATUS_LABELS = {
    "UNPAID": "Người mua chưa thanh toán đơn",
    "PENDING": "Đơn đang được xử lý",
    "PAID": "Người mua đã thanh toán đơn",
    "COMPLETED": "Đơn hàng đã hoàn thành",
    "CANCEL": "Đơn đã huỷ",
    "CANCELLED": "Đơn đã huỷ",
    "CANCELED": "Đơn đã huỷ",
}
COMMISSION_LABELS = {
    "APPROVED": "Shopee đã duyệt hoa hồng",
    "REJECTED": "Không đủ điều kiện hoa hồng",
    "FRAUD": "Không đủ điều kiện hoa hồng",
    "NEEDS_REVIEW": "Đang được kiểm tra thêm",
}
COMMISSION_WAITING = "Hoa hồng đang chờ Shopee duyệt và trả (theo kỳ)"
SETTLED_LABEL = "Shopee đã duyệt và trả hoa hồng"
NOT_SETTLED_LABEL = "Chưa có xác nhận Shopee thanh toán hoa hồng"
NOT_WITHDRAWABLE = "Chưa phải tiền có thể rút: tiền hoàn vào ví khi Shopee trả hoa hồng của đơn."
ORDERS_EMPTY = (
    "📦 <b>Đơn hàng của tôi</b>\n\n"
    "Chưa có đơn nào mua qua link bạn đã tạo.\n\n"
    "• Gửi link sản phẩm Shopee vào đây để nhận link hoàn tiền, rồi mua qua link đó.\n"
    "• Đơn mới thường hiện ở đây sau khoảng 1 ngày, vì Shopee báo đơn chậm. "
    "Đặt rồi thì bạn cứ yên tâm, bot sẽ báo khi thấy đơn.\n\n"
    "Đã mua qua link mà chưa thấy đơn? Gõ /hotro để gửi yêu cầu kiểm tra."
)
# Danh sách /donhang: nhãn ngắn cho một dòng trên điện thoại.
ORDER_STATUS_SHORT = {
    "UNPAID": "Chưa thanh toán",
    "PENDING": "Đang xử lý",
    "PAID": "Đã thanh toán",
    "COMPLETED": "Đã hoàn thành",
    "CANCEL": "Đã huỷ",
    "CANCELLED": "Đã huỷ",
    "CANCELED": "Đã huỷ",
}


def order_status_label(status: str | None) -> str:
    return ORDER_STATUS_LABELS.get((status or "").upper(), "Chưa rõ tình trạng đơn")


def commission_label(validation: str | None, order_status: str | None = None) -> str:
    if is_cancelled(order_status):
        return "Không đủ điều kiện hoa hồng"
    return COMMISSION_LABELS.get(validation or "", COMMISSION_WAITING)


def _cashback_line(amount: int | None) -> str:
    return f"Hoàn tạm tính: <b>{format_vnd(amount)}</b>" if amount is not None else "Hoàn tạm tính: chưa xác định được"


def lower_than_link(estimated_vnd: int, *, other_item: bool, paid_vnd: int | None, price_vnd: int | None,
                    rate_lower: bool) -> str:
    """Đoạn giải thích vì sao hoàn thấp hơn số báo lúc tạo link, mỗi lý do một dòng."""
    reasons = []
    if other_item:
        reasons.append("bạn mua món khác món trong link, nên tính theo món đã mua")
    if paid_vnd and price_vnd and paid_vnd < price_vnd:
        reasons.append(f"bạn trả {format_vnd(paid_vnd)} (sau voucher, xu, giảm giá), "
                       f"thấp hơn giá tham khảo {format_vnd(price_vnd)}")
    if rate_lower or not reasons:
        reasons.append("Shopee tính mức hoa hồng thấp hơn lúc tạo link")
    return (f"Lúc tạo link bot báo khoảng {format_vnd(estimated_vnd)}. Số thấp hơn vì:\n"
            + "\n".join(f"• {reason}" for reason in reasons))


# Giữ chân (docs/cashback/CASHBACK_RETENTION_DESIGN_2026-10-27.md, chủ bot duyệt): tin báo đơn kết thúc bằng một câu mời
# quay lại, đổi luân phiên theo mã đơn để khỏi nhàm. Không gửi thêm tin nào.
COME_BACK = (
    "🛒 Lần sau mua gì, dán link vào đây để được hoàn tiếp nha.",
    "🛒 Có món đang ngắm? Gửi link qua bot trước khi chốt đơn nhé.",
)
FIRST_ORDER = "🎉 <b>Đơn đầu tiên của bạn qua bot đó!</b>"


# Nhắc mùa sale (sale_calendar, engagement), khoá (loại câu, lượt). Ngày sale khách hay gom giỏ từ trước rồi mua
# thẳng từ giỏ: mất hoàn.
# Mỗi tin: mốc thời gian · một việc cần làm (gửi link trước khi chốt đơn) · nhắc món trong giỏ. Không hứa số tiền.
SALE_REMINDERS = {
    # Giọng Gen Z đậm (chủ bot chọn 2026-10-27). Vẫn giữ: không hứa số tiền, luôn nhắc món trong giỏ, có cách tắt.
    ("super", "eve"): (
        "🚨 <b>Ét o ét! Mai {label} sale đỉnh nóc kịch trần rồi nè</b> 🔥\n"
        "Chốt đơn qua link bot để còn được hoàn, khum là phí lắm á 🥲\n"
        "🛒 Đồ gom sẵn trong giỏ thì xoá rồi mở lại bằng link bot nha bestie 💅",
        "⏰ <b>0h đêm nay {label} mở màn, ví ơi chuẩn bị tinh thần</b> 💸\n"
        "Lướt trúng món nào thì quăng link cho bot trước nha, chốt xong còn được hoàn 😎\n"
        "🛒 Mua thẳng từ giỏ là toang, mất hoàn liền á!",
    ),
    ("super", "day"): (
        "🔥 <b>{label} còn sale tới hết hôm nay nha mấy bà</b>\n"
        "Khung 12h sắp mở, quăng link cho bot trước rồi hẵng chốt nha, có hoàn mới vui 🫶",
        "🛒 <b>Khung 12h {label} sắp mở rồi nè</b>\n"
        "Chốt gì cũng ghé bot lấy link trước nha bestie, món trong giỏ thì mở lại bằng link bot 💅",
    ),
    ("double", "eve"): (
        "🛒 <b>Mai {label} rồi nè, giỏ hàng đầy chưa</b> 👀\n"
        "Nhớ quăng link cho bot trước khi chốt đơn nha, được hoàn mới là đỉnh 💸\n"
        "Đồ nằm sẵn trong giỏ thì xoá rồi mở lại bằng link bot nha!",
        "⏰ <b>0h đêm nay sale {label} nha mấy bà</b>\n"
        "Chốt đơn qua link bot để còn được hoàn, khum là tiếc hùi hụi á 🥲\n"
        "🛒 Đồ trong giỏ thì mở lại bằng link bot nha!",
    ),
    ("mid", "eve"): (
        "💸 <b>Mai 15 sale giữa tháng nè</b>\n"
        "Món nào đang ngắm thì quăng link cho bot trước khi chốt nha, săn deal mà còn được hoàn thì đỉnh của chóp 😎",
        "👀 <b>Giữa tháng rồi, mai có sale nha bestie</b>\n"
        "Gửi link cho bot trước rồi hẵng chốt, đồ trong giỏ thì mở lại bằng link bot nha 💅",
    ),
    ("payday", "eve"): (
        "💸 <b>Lương về rồi, mai 25 sale nè mấy bà ơi!</b>\n"
        "Gửi link cho bot trước khi chốt để còn được hoàn nha, khum thì tiếc lắm á 🥹",
        "😌 <b>Mai 25 sale cuối tháng, ví dày lên chút rồi đúng hơm</b>\n"
        "Quăng link cho bot trước rồi hẵng chốt nha, đồ trong giỏ thì mở lại bằng link bot 🛒",
    ),
    ("blackfriday", "eve"): (
        "🖤 <b>Mai Black Friday, sale cả ngày luôn nè</b>\n"
        "Chốt gì cũng quăng link cho bot trước nha bestie, được hoàn mới chill 😎\n"
        "🛒 Đồ trong giỏ thì xoá rồi mở lại bằng link bot nha!",
        "🖤 <b>Black Friday tới nơi rồi mấy bà ơi</b> 🔥\n"
        "Lướt trúng món ưng thì gửi link cho bot trước khi chốt nha, khum là mất hoàn á 🥲",
    ),
}
SALE_REMINDER_FOOTER = "Phiền quá thì gõ /thongbao tắt nhắc nha 🫶"


# Khách lâu không tạo link: tin nhắc sale có thêm câu mở đầu, không gửi tin riêng (chủ bot duyệt 2026-10-27).
DORMANT_OPENER = "👋 <b>Lâu rồi hông thấy bạn ghé nè!</b>"


def sale_reminder(kind: str, stage: str, label: str, seed: str, dormant: bool = False) -> str:
    """Tin nhắc một dịp sale; đổi câu theo `seed` (mã lượt nhắc) để các dịp liền nhau không trùng câu."""
    variants = SALE_REMINDERS[(kind, stage)]
    body = variants[sum(map(ord, seed)) % len(variants)].format(label=label)
    return (f"{DORMANT_OPENER}\n" if dormant else "") + f"{body}\n\n{SALE_REMINDER_FOOTER}"


def price_drop(product_name: str, price_vnd: int, percent: int, flash_sale: bool = False) -> str:
    """Món khách từng tạo link đang giảm giá (price_watch). Không ghi số hoàn: giá đổi thì hoàn đổi theo."""
    name = html.escape(buyer_name(product_name or "món này"))
    return (
        f"📉 <b>Món {name} bạn xem hôm trước đang giảm còn {format_vnd(price_vnd)} (−{percent}%) nè!</b>\n"
        + ("⚡ Đang flash sale, nhanh tay kẻo hết nha.\n" if flash_sale else "")
        + "Chốt qua link bot vẫn được hoàn nha 😎\n"
        f"{BUY_HINT}\n\n"
        f"{SALE_REMINDER_FOOTER}"
    )


def link_nudge(product_name: str, tiktok: bool = False) -> str:
    """Nhắc một link đã tạo mà chưa có đơn. Không nói «bạn chưa mua» để khách khỏi thấy bị theo dõi."""
    name = html.escape(buyer_name(product_name or "món này"))
    return (
        f"👀 Món <b>{name}</b> bạn gửi bot hôm trước vẫn còn đó nè.\n"
        "Muốn chốt thì mở lại bằng link bot, vẫn được hoàn nha 😎\n"
        f"{TIKTOK_BUY_HINT if tiktok else BUY_HINT}\n\n"
        f"{SALE_REMINDER_FOOTER}"
    )


def start_nudge() -> str:
    """PLAN-172 T3: khách vào bot mà chưa thử link nào. Một lần duy nhất; chỉ dẫn cách làm, kèm lưu ý giỏ hàng."""
    return (
        "👋 Bạn vào bot hôm trước mà chưa thử món nào nè.\n"
        "Thử ngay 1 món đang định mua: app Shopee → <b>Chia sẻ</b> → <b>Sao chép liên kết</b> → dán vào đây. "
        "Bot báo hoàn bao nhiêu liền, không mất phí 😎\n"
        f"{CART_RULE}\n\n"
        f"{SALE_REMINDER_FOOTER}"
    )


def come_back_line(order: str) -> str:
    return COME_BACK[sum(map(ord, order)) % len(COME_BACK)]


def order_new_notice(order: str, cashback: int | None, order_status: str | None, validation: str | None,
                     lower: str = "", first: bool = False) -> str:
    # Đơn đã huỷ / không đủ điều kiện ngay lần đầu thấy: không hiện số hoàn (khớp /donhang).
    ineligible = validation in ("REJECTED", "FRAUD") or is_cancelled(order_status)
    amount = "Hoàn: không được tính cho đơn này" if ineligible else _cashback_line(cashback)
    footer = (
        "ⓘ Cần kiểm tra thêm thì gõ /hotro." if ineligible
        else "ⓘ Đây là số tạm tính, có thể thay đổi. Chưa phải tiền có thể rút."
    )
    return (
        "📦 <b>Có đơn mới qua link của bạn</b>\n\n"
        + (f"{FIRST_ORDER}\n" if first and not ineligible else "")
        + "Shopee vừa ghi nhận một đơn mua qua link bạn đã tạo.\n\n"
        f"Mã đơn: {html.escape(str(order))}\n"
        f"Tình trạng đơn: {order_status_label(order_status)}\n"
        f"{amount}\n"
        f"{commission_label(validation, order_status)}.\n\n"
        + (f"{lower}\n\n" if lower and not ineligible else "")
        + f"{footer}"
        + ("" if ineligible else f"\n\n{come_back_line(order)}")
    )


def order_update_notice(order: str, *, statuses: list[str], ineligible: bool, approved: bool,
                        old_cashback: int | None, new_cashback: int | None) -> str:
    """Một tin cho mọi thay đổi có ý nghĩa của một đơn trong một lần đồng bộ, tiêu đề theo việc quan trọng nhất."""
    cancelled = any(is_cancelled(s) for s in statuses)
    # Huỷ đơn kéo theo «không đủ điều kiện»: báo việc khách hiểu được (đơn đã huỷ) trước.
    if cancelled:
        title = "⚠️ <b>Đơn đã huỷ</b>"
        body = "Shopee ghi nhận đơn đã huỷ, nên hoàn của đơn này không được tính."
    elif ineligible:
        title = "⚠️ <b>Đơn không đủ điều kiện hoàn</b>"
        body = "Shopee đã ghi nhận trạng thái không đủ điều kiện hoa hồng. Hoàn của đơn này hiện không được tính để chi trả."
    elif approved:
        title = "✅ <b>Hoa hồng đã được Shopee duyệt</b>"
        body = "Shopee chưa thanh toán hoa hồng này cho chương trình; bot sẽ báo tiếp."
    elif new_cashback is not None:
        title = "💰 <b>Hoàn tạm tính thay đổi</b>"
        body = "Shopee đã điều chỉnh hoa hồng ghi nhận. Khoản hoàn vẫn đang chờ xác minh."
    else:
        title = "📦 <b>Cập nhật đơn hàng</b>"
        body = COMMISSION_WAITING + "."
    lines = [title, "", f"Mã đơn: {html.escape(str(order))}"]
    lines += [f"• {order_status_label(s)}" for s in statuses]
    if new_cashback is not None and old_cashback is not None and not (ineligible or cancelled):
        lines.append(f"• Hoàn tạm tính: {format_vnd(old_cashback)} → <b>{format_vnd(new_cashback)}</b>")
    lines += ["", body]
    if ineligible or cancelled:
        lines.append("Cần kiểm tra thêm thì gõ /hotro.")
    lines += ["", "ⓘ " + NOT_WITHDRAWABLE]
    if not (ineligible or cancelled):
        lines += ["", come_back_line(order)]
    return "\n".join(lines)


ORDERS_KEYBOARD_BACK = (("◀️ Trang chủ", "u:p:home"),)


def _order_title(row: dict, limit: int = 52) -> str:
    """Tên sản phẩm của link khách đã gửi (rút gọn); không có thì mã đơn."""
    name = buyer_name(row.get("product") or "")
    if not name:
        return f"Đơn {row['order']}"
    return name if len(name) <= limit else name[: limit - 1].rstrip(" ,.-") + "…"


def _shopee_paid(row: dict) -> bool:
    """Đơn nằm trong kỳ Shopee đã trả và khớp (SETTLED): Shopee chắc chắn đã duyệt và trả hoa hồng (ADR-062)."""
    return row.get("settlement_status") == "SETTLED" or row["validation_status"] == "APPROVED"


def _ineligible(row: dict) -> bool:
    return is_cancelled(row["order_status"]) or row["validation_status"] in ("REJECTED", "FRAUD")


def order_progress(row: dict) -> str:
    """PLAN-107 B4: thanh tiến trình một dòng. ✅ bước dữ liệu sàn đã có, ⏳ bước đang chờ, ⚪ bước sau."""
    done = ((row["order_status"] or "").upper() == "COMPLETED", _shopee_paid(row), row.get("entry_status") == "available")
    marks, waiting = ["✅"], True
    for ok in done:
        marks.append("✅" if ok else "⏳" if waiting else "⚪")
        waiting = waiting and ok
    names = ("Đã mua", "Hoàn thành", "Shopee trả", "Vào ví")
    return " › ".join(f"{mark} {name}" for mark, name in zip(marks, names))


def _order_list_entry(number: int, row: dict) -> list[str]:
    status = ORDER_STATUS_SHORT.get((row["order_status"] or "").upper(), "Chưa rõ tình trạng")
    if _ineligible(row):
        money = "❌ Không đủ điều kiện hoa hồng"
    elif row.get("entry_status") == "available":
        money = f"💰 Tiền hoàn <b>{format_vnd(row['cashback'] or 0)}</b> · đã vào ví"
    else:
        amount = "chưa xác định" if row["cashback"] is None else f"<b>{format_vnd(row['cashback'])}</b>"
        money = f"💰 Hoàn tạm tính {amount}"
    return [
        f"<b>{number}. {html.escape(_order_title(row))}</b>",
        f"🛒 Mua {row['date']} · {status}",
        source_text(money, row.get("conversion_id")),
        *([] if _ineligible(row) else [source_text(order_progress(row), row.get("conversion_id"))]),
    ]


def orders_summary_reply(stats: dict, rows, page: int, pages: int, start: int = 1) -> BotReply:
    """stats: tổng, chờ, duyệt, không đủ điều kiện, hoàn tạm tính. rows: đơn của trang (mới trước); start: số thứ tự đầu."""
    counts = [
        f"{label} {stats[key]} {text}"
        for key, label, text in (("waiting", "⏳", _lower(WAIT_PLATFORM)), ("approved", "✅", "sàn đã trả"),
                                 ("ineligible", "❌", "không đủ điều kiện"))
        if stats[key]
    ]
    lines = [
        "📦 <b>Đơn hàng của tôi</b>",
        "",
        f"Đã ghi nhận <b>{stats['total']}</b> đơn qua link của bạn",
        f"✅ Tiền hoàn đã vào ví: <b>{format_vnd(stats['in_wallet'])}</b>" if stats.get("in_wallet") else None,
        f"💰 Hoàn tạm tính: <b>{format_vnd(stats['estimated'])}</b>" if stats["estimated"]
        else None if stats.get("in_wallet") else "💰 Hoàn tạm tính: chưa có",
        " · ".join(counts),
    ]
    for offset, row in enumerate(rows):
        lines += ["", *_order_list_entry(start + offset, row)]
    if pages > 1:
        lines += ["", f"Trang {page}/{pages}"]
    lines += [
        "",
        ("ⓘ Số tạm tính, có thể thay đổi. " if stats["estimated"] else "ⓘ ")
        + ("Chưa có khoản nào vào ví." if not stats.get("available") else "Xem số dư và rút ở 👛 Ví.")
        + "\nĐơn mới thường hiện sau khoảng 1 ngày."
        + "\nBấm vào đơn để xem tiến trình.",
    ]
    keyboard: list[tuple[tuple[str, str], ...]] = []
    for offset, row in enumerate(rows):
        amount = "" if row["cashback"] is None or _ineligible(row) else f" · {format_vnd(row['cashback'])}"
        keyboard.append(((f"{start + offset}. {_order_title(row, 26)}{amount}", f"u:o:d:{row['conversion_id']}"),))
    nav = []
    if page > 1:
        nav.append(("◀️ Mới hơn", f"u:o:l:{page - 1}"))
    if page < pages:
        nav.append(("Cũ hơn ▶️", f"u:o:l:{page + 1}"))
    if nav:
        keyboard.append(tuple(nav))
    keyboard.append((("🔔 Thông báo", "u:p:notify"), ("◀️ Trang chủ", "u:p:home")))
    return BotReply("\n".join(line for line in lines if line is not None), inline_keyboard=tuple(keyboard))


def _order_steps(row: dict) -> list[str]:
    """Tiến trình của một đơn: chỉ đánh ✅ khi dữ liệu Shopee đã có, không suy đoán bước sau."""
    status = (row["order_status"] or "").upper()
    steps = ["✅ Shopee ghi nhận đơn qua link của bạn"]
    if _ineligible(row):
        steps.append("❌ Đơn đã huỷ" if is_cancelled(status) else "❌ Không đủ điều kiện hoa hồng")
        return steps
    paid = status in ("PAID", "COMPLETED")
    steps.append(
        "✅ Người mua đã thanh toán đơn" if paid
        else "⏳ Đơn đang được xử lý" if status == "PENDING"
        else "⏳ Chờ người mua thanh toán" if status == "UNPAID"
        else "⏳ Chưa rõ tình trạng đơn"
    )
    steps.append("✅ Đơn hàng đã hoàn thành" if status == "COMPLETED" else "⏳ Chờ đơn hàng hoàn thành")
    # Một bước «Shopee trả»: báo cáo đơn không có trường «đã duyệt»; đơn trong kỳ Shopee đã trả là đã duyệt và đã trả.
    steps.append(
        "✅ " + SETTLED_LABEL if _shopee_paid(row)
        else "⏳ Hoa hồng đang được kiểm tra thêm" if row["validation_status"] == "NEEDS_REVIEW"
        else f"⏳ {WAIT_SHOPEE} hoa hồng (Shopee trả theo kỳ)"
    )
    steps.append("✅ Tiền hoàn đã vào ví" if row.get("entry_status") == "available" else "🔒 Tiền hoàn chưa vào ví")
    return steps


STEP_STATES = {"✅": "done", "⏳": "wait", "❌": "stop", "🔒": "later"}


def order_card(row: dict) -> dict:
    """Đơn dạng dữ liệu cho trang web: cùng tên món, tình trạng và các bước như thẻ đơn trong bot."""
    steps = [source_text(step, row.get("conversion_id")).split(" ", 1) for step in _order_steps(row)]
    return {
        "title": _order_title(row, 120),
        "status": "bad" if _ineligible(row) else "in_wallet" if row.get("entry_status") == "available" else "waiting",
        "steps": [{"state": STEP_STATES[mark], "text": text} for mark, text in steps],
    }


def order_detail_reply(row: dict) -> BotReply:
    """row đã chỉ gồm dữ liệu của chính khách. Không có raw Shopee, không có thông tin người mua."""
    if _ineligible(row):
        money = "💰 Hoàn: không được tính cho đơn này"
        note = "Nếu bạn thấy chưa đúng, bấm 📩 Yêu cầu kiểm tra."
    elif row.get("entry_status") == "available":
        money = f"💰 Tiền hoàn: <b>{format_vnd(row['cashback'] or 0)}</b> · đã vào ví"
        note = f"Tiền đã vào ví. Nếu Shopee giảm hoa hồng sau đó, ví {_lower(OWED_BACK)} phần chênh."
    else:
        money = "💰 " + _cashback_line(row["cashback"])
        note = "Số tạm tính có thể đổi nếu Shopee điều chỉnh hoa hồng, hoặc đơn bị huỷ, trả hàng."
    lines = [
        f"📦 <b>{html.escape(_order_title(row, 80))}</b>",
        f"Mã đơn {html.escape(str(row['order']))} · mua {html.escape(str(row['date']))}",
        "",
        money,
        "",
        "<b>Tiến trình</b>",
        *_order_steps(row),
        "",
        "ⓘ " + note,
        f"Mã link: <code>{html.escape(row['sub_id'] or '-')}</code>",
    ]
    if row.get("lookup"):  # mã riêng xem trạng thái trên web (PLAN-223)
        lines.append(f"Mã tra cứu trên web: <code>{html.escape(row['lookup'])}</code>")
    keyboard = (
        (("📩 Yêu cầu kiểm tra", "u:h:c:amount"),),
        (("◀️ Đơn hàng của tôi", "u:o:l:1"), ("◀️ Trang chủ", "u:p:home")),
    )
    return BotReply(source_text("\n".join(lines), row.get("conversion_id")), inline_keyboard=keyboard)


NOTIFY_OPTIONS = (
    ("orders", "📦 Đơn mới được ghi nhận"),
    ("updates", "🔄 Trạng thái đơn / hoa hồng thay đổi"),
    ("support", "📩 Trả lời yêu cầu hỗ trợ"),
    ("wallet", "👛 Ví và chi trả (khi ví mở)"),
    ("reminders", "🛒 Nhắc mùa sale (vài tin mỗi tháng)"),
)


DEAL_PROMPT: Keyboard = ((("🛍️ Nhận deal hời theo danh mục", "u:dc:home"),),)
# Tin giới thiệu tính năng mới, gửi một lần cho khách đã từng tạo link (chủ bot duyệt nội dung trước khi gửi).
DEALS_ANNOUNCE = (
    "🆕 <b>Bot có tính năng mới nè!</b>\n\n"
    "🔥 <b>Deal hời mỗi tối 20:08</b>: chọn danh mục bạn hay săn, tối nào có món rẻ thật (rẻ hơn thường ngày từ 10%) "
    "bot gửi liền, bấm là có link hoàn tiền.\n"
    "📉 Món bạn từng xem mà giảm giá, bot cũng báo luôn.\n"
    "🎵 Giờ dán link <b>TikTok Shop</b> cũng được hoàn rồi nha!\n\n"
    "👉 Bấm nút dưới để chọn danh mục deal.\n"
    "Phiền thì gõ /thongbao tắt nha 🫶"
)
DEALS_ANNOUNCE_KEYBOARD: Keyboard = ((("🛍️ Chọn danh mục deal", "u:dc:home"),),)
# Tin giới thiệu ví xem trước + điều khoản V3 (2026-10-28): rút chưa mở, không hứa ngày mở.
WALLET_ANNOUNCE = (
    "👛 <b>Ví hoàn tiền đã lên bot rồi nè!</b>\n\n"
    "Giờ bạn xem được tiền hoàn của các đơn mua qua link bot ngay trong 👛 Ví:\n"
    f"⏳ {WAIT_PLATFORM} · ✅ {IN_WALLET} · 📤 {RESERVED} · 💸 {PAID_OUT}\n\n"
    f"{WALLET_RULE}. "
    "Rút tiền chưa mở: bot chỉ chi khi sàn đã trả hoa hồng.\n\n"
    "📋 Điều khoản mới có thêm phần ví và rút tiền. Mở /dieukien, đọc rồi bấm đồng ý, "
    "tới lúc mở rút là rút được liền nha 🫶"
)
WALLET_ANNOUNCE_KEYBOARD: Keyboard = ((("👛 Xem ví", "u:p:wallet"),), (("📋 Đọc điều khoản", "u:p:rules"),))
# Tin giới thiệu theo dõi giá + deal gửi liền + ShopeeFood sắp có (chủ bot 2026-10-29). Food chưa hoàn: không hứa ngày.
WATCH_ANNOUNCE = (
    "🆕 <b>Bot có tính năng mới nè!</b>\n\n"
    "🔔 <b>Theo dõi giá</b>: dán link món bạn đang để ý rồi chọn <b>🔔 Báo khi giảm giá</b>. Có giảm là bot nhắn "
    "liền, kèm link mua vẫn được hoàn. Muốn bot kiểm vào giờ riêng (ví dụ 12h, 20h) cũng đặt được luôn.\n"
    "🔥 <b>Deal hời gửi liền</b>: không chờ 20:08 nữa. Bạn đã chọn danh mục thì có món rẻ thật là bot gửi "
    "(8:00–22:00). Gõ /deal xem deal hôm nay.\n"
    "🍜 Hoàn tiền <b>ShopeeFood</b> đang chuẩn bị, sắp có nha!\n\n"
    "Gõ /theodoi xem các món đang theo dõi.\n"
    "Phiền thì gõ /thongbao tắt nha 🫶"
)
WATCH_ANNOUNCE_KEYBOARD: Keyboard = ((("🔥 Deal hôm nay", "u:dh"),), (("📋 Món đang theo dõi", "u:pw:l"),))
# Tin giới thiệu mời bạn (PLAN-155, chủ bot 2026-11-05: chỉ công bố mời bạn, không công bố hạng).
# Thưởng ghi đúng như điều khoản V5.
INVITE_ANNOUNCE = (
    "🤝 <b>Mời bạn bè, nhận thưởng mỗi đơn!</b>\n\n"
    "Gửi link mời của bạn cho bạn bè. Bạn bè vào bot bằng link đó, thì mỗi đơn họ mua qua bot trong "
    "<b>6 tháng</b>, bạn được thưởng thêm <b>10% hoa hồng</b> của đơn.\n\n"
    "✅ Bạn bè vẫn nhận đủ tiền hoàn của họ, không bị trừ gì.\n"
    "👛 Thưởng vào ví cùng lúc với đơn của bạn bè, rút như tiền hoàn.\n"
    "🆕 Áp dụng cho người mới dùng bot.\n\n"
    "👉 Bấm nút dưới (hoặc gõ /moiban) để lấy link mời.\n"
    "Phiền thì gõ /thongbao tắt nha 🫶"
)
INVITE_ANNOUNCE_KEYBOARD: Keyboard = ((("🤝 Lấy link mời bạn", "u:p:invite"),),)
# 12/11 (chủ bot: mục tiêu 20 khách dùng thật / bot tuần này): khách đã vào bot mà chưa gửi link nào. Có lưu ý mua
# (xoá giỏ → mở lại bằng link bot → thêm giỏ) như mọi tin bán hàng.
START_ANNOUNCE = (
    "👋 <b>Bạn đã vào bot hoàn tiền mà chưa thử món nào nè!</b>\n\n"
    "Thử 30 giây: mở món bạn định mua trên Shopee → <b>Chia sẻ</b> → <b>Sao chép liên kết</b> → dán vào đây. "
    "Bot báo luôn món đó được hoàn khoảng bao nhiêu, không cần đăng ký gì.\n\n"
    "🛒 Món đã có trong giỏ thì xoá khỏi giỏ, mở lại bằng link của bot rồi mới thêm giỏ, để được ghi nhận hoàn.\n"
    "Phiền thì gõ /thongbao tắt nha 🫶"
)
START_ANNOUNCE_KEYBOARD: Keyboard = ((("📖 Cách dùng", "u:p:guide"),),)
# Tin giới thiệu web Mộc Deal (chủ bot 19/12: «khách zalo chưa biết gì về web»). Nút mở web là nút link (https).
# Không hứa ngày trả hoàn; tin bán hàng kèm lưu ý mua (mua bằng link bot, món trong giỏ xoá rồi mở lại bằng link bot).
WEB_URL = brand.SITE_URL
WEB_ANNOUNCE = (
    f"🌐 <b>Bot giờ có thêm trang web: {brand.SITE_NAME_HTML}</b>\n\n"
    f"Mở <b>{brand.SITE_DOMAIN}</b> trên điện thoại là dùng được, không cần cài gì:\n"
    "🔍 Dán link món: biết giá đã thấp chưa và được hoàn khoảng bao nhiêu\n"
    "🎟 Mã giảm giá Shopee mới liên tục, bật thông báo là có mã máy báo liền\n"
    "⭐ Món đánh giá cao, bán chạy theo từng ngành hàng\n"
    "👛 Xem ví hoàn tiền trên web: bạn dùng Zalo thì gõ <b>web</b> để nhận link vào ví, "
    "dùng Telegram thì bấm Đăng nhập Telegram trên web\n\n"
    "🛒 Muốn được hoàn: bấm «Mua có hoàn tiền» trên web rồi đặt hàng bằng link bot gửi. "
    "Món đã có trong giỏ thì xoá đi, mở lại bằng link của bot rồi mới thêm giỏ.\n"
    "Phiền thì gõ /thongbao tắt nha 🫶"
)
WEB_ANNOUNCE_KEYBOARD: Keyboard = (((f"🌐 Mở web {brand.SITE_NAME}", WEB_URL),),)
DEALS_PICK_HINT = "👉 Bấm link hoặc nút bên dưới để mở Shopee mua ngay:"
DEALS_CHANGE_HINT = "Đổi danh mục hay tắt deal: bấm ⚙️ Đổi danh mục bên dưới nha 🫶"
DEALS_INFER_HINT = "Chọn danh mục để bot gửi đúng gu hơn, hoặc tắt nếu không cần nha 🫶"
DEALS_OFF_NOTICE = "🔕 Đã tắt deal hời. Muốn nhận lại thì chọn danh mục bên dưới nha."


def deal_categories_reply(labels: dict[str, str], selected: list[str], notice: str = "") -> BotReply:
    """Khách chọn tối đa 3 danh mục để nhận deal hời (deals.py). Bỏ chọn hết là không nhận nữa."""
    lines = ["🛍️ <b>Deal hời theo danh mục</b>", ""]
    if notice:
        lines += [notice, ""]
    lines += [
        "Chọn tối đa 3 danh mục bạn hay săn. Có món mới <b>rẻ hơn giá thường ngày</b> là bot gửi liền (8:00–22:00, "
        "tối đa 4 tin / ngày), món đã gửi thì không lặp lại nha 🔥",
        "Bỏ chọn hết là không nhận nữa.",
        "",
        "Đang chọn: " + (", ".join(labels[k] for k in selected) if selected else "chưa có"),
    ]
    items = [(f"{'✅' if key in selected else '⬜'} {label}", f"u:dc:t:{key}") for key, label in labels.items()]
    rows = tuple(tuple(items[i:i + 2]) for i in range(0, len(items), 2))
    rows += ((("🔔 Cài đặt thông báo", "u:p:notify"), ("◀️ Trang chủ", "u:p:home")),)
    return BotReply("\n".join(lines), inline_keyboard=rows)


def notify_settings_reply(prefs: dict, orders_live: bool, notice: str = "", deals_open: bool = False) -> BotReply:
    lines = ["🔔 <b>Cài đặt thông báo</b>", ""]
    if notice:
        lines += [notice, ""]
    lines += [f"{'✅' if prefs[key] else '⬜'} {label}" for key, label in NOTIFY_OPTIONS]
    lines += [
        "",
        "Bấm để bật / tắt. Chỉ áp dụng cho tài khoản của bạn.",
        "" if orders_live else "ⓘ Bot chưa bật gửi thông báo đơn hàng tự động. Bạn vẫn xem đơn ở /donhang.",
    ]
    keyboard = tuple(((f"{'✅' if prefs[key] else '⬜'} {label}", f"u:n:t:{key}"),) for key, label in NOTIFY_OPTIONS)
    if deals_open:
        keyboard += DEAL_PROMPT
    keyboard += ((("📦 Đơn hàng của tôi", "u:o:l:1"), ("◀️ Trang chủ", "u:p:home")),)
    return BotReply("\n".join(lines).rstrip(), inline_keyboard=keyboard)

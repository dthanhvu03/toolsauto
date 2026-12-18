"""Các trang thông tin của web (PLAN-223): /ma-giam-gia, /hoan-tien, /tin-cay, /tra-cuu, và sitemap / robots.

Mọi con số đọc từ DB hoặc cấu hình; chưa có số thì nói là chưa có. Liên hệ người vận hành chỉ hiện khi đã khai trong .env.
"""

from __future__ import annotations

from html import escape

from cashback_bot import offers, start_links
from cashback_bot.order_lookup import STATUSES, Result
from store_bot.config import Settings, telegram_url
from store_bot.site import UI, _canonical, _icon, _page, _read, _shell, _vnd, apply_offers
from store_bot.site.proof import Proof, Trust

# Trang cho vào sitemap. /tra-cuu không vào (mỗi người một mã).
SITEMAP = ("", "ma-giam-gia", "hoan-tien", "tin-cay", "flash-sale", "tiktok", "tet", "ai-store")
WAIT = "Thường vài tuần sau khi đơn hoàn thành, có đơn lâu hơn, tuỳ lịch trả hoa hồng của sàn."
NOT_PROMISE = "Số hoàn bot báo là dự kiến, không phải cam kết. Số thật theo hoa hồng sàn trả cho đơn."


def _section(title: str, icon: str, body: str) -> str:
    return f'<section class="how"><div class="shead"><h2>{_icon(icon)}{title}</h2></div>{body}</section>'


def _rules(title: str, icon: str, rows: list[str]) -> str:
    items = "".join(f'<li>{_icon("check")}<span>{row}</span></li>' for row in rows)
    return f'<div class="rules"><h3>{_icon(icon)}{title}</h3><ul>{items}</ul></div>'


def _steps(rows: list[tuple[str, str, str]]) -> str:
    return '<div class="steps">' + "".join(
        f'<div class="step"><i>{_icon(icon)}</i><b>{title}</b><p>{text}</p></div>' for icon, title, text in rows) + "</div>"


def _button(href: str, label: str, icon: str, bot: bool = False) -> str:
    extra = ' target="_blank" rel="noopener"' if bot else ""
    return f'<a class="btn main" href="{escape(href)}"{extra}>{_icon(icon)}<span>{label}</span></a>' if href else ""


def _render(settings: Settings, path: str, title: str, lead: str, body: str, *, noindex: bool = False) -> str:
    return _page(
        UI + "info.html", **{**_shell(settings, path), **({"MG_FAB": "", "MG_SHEET": ""} if path == "ma-giam-gia" else {})},
        SITE_NAME=escape(settings.site_name), TITLE=escape(title), LEAD=escape(lead), BODY=body,
        CANONICAL=escape(_canonical(settings) + path),
        ROBOTS='<meta name="robots" content="noindex">' if noindex else "")


def voucher_html(settings: Settings) -> str:
    bot = telegram_url(settings.cashbot_username)
    caps = "; ".join(f"{o.label} {o.cap_text}" for o in offers.CURRENT.values() if o.cap_text)
    body = (
        f'<section class="check">{apply_offers(_read("voucher_box.html"))}</section>'
        + _section("Chọn cách nào?", "circle-help", '<div class="steps">'
            f'<div class="step"><i>{_icon("ticket-percent")}</i><b>Lấy mã trên web</b><p>Giảm ngay lúc thanh toán: '
            f'{offers.BOTH}, khi mã còn lượt và món được áp mã. <b>Đơn này không được hoàn tiền.</b></p></div>'
            f'<div class="step"><i>{_icon("wallet")}</i><b>Mua qua link bot</b><p>Bot cũng có nút lấy mã {offers.BOTH}, và '
            f'đơn hợp lệ được hoàn thêm tiền sau. {WAIT} Dùng mã thì tiền hoàn giảm theo số bạn thực trả.</p></div></div>'
            + _button(start_links.web(bot), "Mua qua bot để được hoàn", "send", True))
        + _rules("Điều kiện dùng mã", "shield-check", [
            "Mỗi kênh là một chương trình riêng của Shopee nên mức giảm khác nhau.",
            f"Mức tối đa: {caps}." if caps else "Mức giảm tối đa và đơn tối thiểu: xem trên mã lúc thanh toán ở Shopee.",
            "Mã có giới hạn lượt. Sàn thường thêm lượt khoảng 0h, 9h, 15h, 20h.",
            "Món đã có trong giỏ: xoá đi, mở lại bằng link vừa lấy rồi mới thêm vào giỏ."]))
    return _render(settings, "ma-giam-gia", "Mã giảm giá Shopee Facebook, Instagram",
                   f"Dán link món để lấy mã {offers.BOTH}. Mã lấy trên web không kèm hoàn tiền.", body)


def cashback_html(settings: Settings, min_withdraw: int) -> str:
    bot = telegram_url(settings.cashbot_username)
    states = "".join(f"<details><summary>{escape(s.label)}</summary><p>{escape(s.next_step)}"
                     f"{' ' + escape(s.eta) + '.' if s.eta else ''}</p></details>" for s in STATUSES.values())
    body = (
        _steps([("link", "Gửi link món cho bot", "Bot báo tên món và số hoàn dự kiến."),
                ("shopping-cart", "Mua bằng link bot gửi", "Giá món không đổi, thanh toán trên sàn như bình thường."),
                ("clock", "Chờ sàn trả hoa hồng", WAIT),
                ("landmark", "Rút về ngân hàng", f"Ví có từ {_vnd(min_withdraw)} là gửi được yêu cầu rút. Không thu phí.")])
        + _button(start_links.web(bot), "Mở bot", "send", True)
        + _rules("Trước khi đặt hàng", "shopping-cart", [
            "Món đã có trong giỏ: xoá đi, mở lại bằng link bot rồi mới thêm vào giỏ.",
            "Mỗi lần mua, lấy link mới từ bot.",
            "Sau khi mở link bot, đừng bấm sang quảng cáo, livestream hay link giới thiệu khác."])
        + _rules("Khi nào không được hoàn", "shield-check", [
            "Đơn huỷ, trả hàng, hoặc sàn không trả hoa hồng cho đơn.",
            "Mua ngoài link bot, gồm cả link lấy mã trên web và nút «Mua ngay, không hoàn».",
            NOT_PROMISE])
        + _section("Các trạng thái của đơn", "package-check", f'<div class="faq">{states}</div>'
                   + _button("/tra-cuu", "Tra cứu đơn", "search")))
    return _render(settings, "hoan-tien", "Mua Shopee, TikTok Shop được hoàn tiền",
                   "Cách nhận tiền hoàn, thời gian chờ, và các trường hợp không được hoàn.", body)


def _span(seconds: float) -> str:
    minutes = max(1, round(seconds / 60))
    if minutes < 60:
        return f"{minutes} phút"
    return f"{round(minutes / 60)} giờ" if minutes < 48 * 60 else f"{round(minutes / 1440)} ngày"


def trust_html(settings: Settings, proof: Proof | None, trust: Trust | None, min_withdraw: int) -> str:
    bot = telegram_url(settings.cashbot_username)
    if trust and trust.payouts:
        facts = [f"Đã chuyển tiền hoàn cho <b>{trust.paid_users}</b> khách, qua {trust.payouts} lần rút.",
                 f"Lần chuyển gần nhất: <b>{trust.last_paid:%d/%m/%Y}</b>.",
                 f"Từ lúc gửi yêu cầu rút tới khi chuyển xong: trung vị <b>{_span(trust.median_seconds)}</b>, "
                 f"lâu nhất <b>{_span(trust.max_seconds)}</b>. Điều khoản ghi 3–7 ngày làm việc."]
        if trust.payouts < 10:
            facts.append("Số lần rút còn ít nên thời gian trên chưa đại diện cho mọi lần sau.")
    else:
        facts = ["Chưa đọc được số liệu chi trả, bạn quay lại sau ít phút nhé."]
    facts.append("Thời gian từ lúc đơn hoàn thành tới khi tiền vào ví: chưa đủ số liệu để công bố. " + WAIT)
    if proof:
        facts.append(f"{proof.users} người đã dùng bot, {proof.links} link mua đã tạo, {proof.orders} đơn hợp lệ đã ghi nhận.")
    contact = [f"{label}: <b>{escape(value)}</b>" for label, value in (
        ("Đơn vị vận hành", settings.site_operator), ("Email", settings.site_email), ("Điện thoại", settings.site_phone)) if value]
    body = (
        _rules("Số liệu chi trả", "hand-coins", facts)
        + '<p class="sub">Số lấy từ dữ liệu của bot, cập nhật 10 phút một lần.</p>'
        + _rules("Tiền hoàn từ đâu", "wallet", [
            "Bạn mua qua link bot, sàn trả hoa hồng giới thiệu cho người vận hành, bot chia lại một phần cho bạn.",
            "Đơn huỷ, trả hàng hoặc không có hoa hồng thì không có tiền hoàn. " + NOT_PROMISE,
            f"Rút từ {_vnd(min_withdraw)}, không thu phí. Tài khoản nhận tiền phải đứng tên bạn."])
        + _section("Không thấy đơn, hoặc số hoàn chưa đúng?", "message-circle", _steps([
            ("clock", "Chờ khoảng 1 ngày", "Sàn thường báo đơn về sau khoảng 1 ngày kể từ lúc đặt."),
            ("package-check", "Chuẩn bị thông tin", "Mã đơn, ngày đặt và Mã link bot đã gửi. Đừng gửi mật khẩu, OTP hay số thẻ."),
            ("send", "Gửi yêu cầu trong bot", "Nên gửi sớm, khi sàn còn giữ dữ liệu đơn. Mỗi yêu cầu có số để theo dõi."),
            ("badge-check", "Nhận trả lời trong bot", "Việc cần sàn kiểm tra có thể lâu hơn nên chưa hứa được số ngày cụ thể.")])
            + _button(start_links.url(bot, start_links.SUPPORT), "Gửi khiếu nại trong bot", "send", True))
        + _rules("Dữ liệu cá nhân", "shield-check", [
            "Bot lưu tài khoản chat, link món, trạng thái đơn; khi rút tiền thì thêm ngân hàng, số tài khoản và tên chủ tài khoản.",
            "Chỉ người vận hành xem được, dùng để tính và chuyển tiền hoàn. Không bán dữ liệu.",
            "Bạn có thể yêu cầu xem, sửa hoặc xoá dữ liệu ở mục Hỗ trợ trong bot.",
            "Điều khoản đầy đủ: gõ /dieukien trong bot."])
        + _rules("Ai vận hành", "users-round", [
            *contact, "Bot không phải dịch vụ của Shopee hay TikTok và không đại diện hai sàn này.",
            "Hỗ trợ: mục Hỗ trợ trong bot."]))
    return _render(settings, "tin-cay", "Có đáng tin không?",
                   "Tình hình chi trả, cách khiếu nại, và cách giữ dữ liệu của bạn.", body)


def lookup_html(settings: Settings) -> str:
    bot = telegram_url(settings.cashbot_username)
    body = (
        '<section class="check" id="tc"><label class="paste">' + _icon("search")
        + '<input id="tc-code" type="text" placeholder="Mã tra cứu, ví dụ ABCD-EFGH-JKMN" aria-label="Mã tra cứu" '
          'autocomplete="off" autocapitalize="characters" maxlength="20" enterkeyhint="search"></label>'
        + f'<button class="go" id="tc-go" type="button">{_icon("search")}Xem trạng thái</button>'
          '<p class="hint" id="tc-hint" aria-live="polite">Mã gồm 12 ký tự, bot chỉ gửi cho người tạo link.</p>'
          '<div id="tc-out" aria-live="polite"></div></section>'
        + _rules("Lấy mã ở đâu", "circle-help", [
            "Gõ /tracuu trong bot Telegram, hoặc mở chi tiết một đơn trong mục Đơn hàng (Telegram và Zalo).",
            "Không tra được bằng mã đơn Shopee, vì người khác có thể biết mã đó.",
            "Ai có mã tra cứu đều xem được trạng thái món, nên bạn giữ riêng nhé."])
        + _button(start_links.url(bot, start_links.LOOKUP), "Lấy mã trong bot", "send", True))
    return _render(settings, "tra-cuu", "Tra cứu đơn hoàn tiền", "Xem đơn đang ở bước nào và bước tiếp theo là gì.", body,
                   noindex=True)


def lookup_json(results: list[Result], settings: Settings) -> dict:
    support = start_links.url(telegram_url(settings.cashbot_username), start_links.SUPPORT)
    return {"ok": bool(results), "support": support, "orders": [
        {"product": r.product, "status": r.status.label, "key": r.status.key, "next": r.status.next_step, "eta": r.status.eta,
         "updated_at": r.updated_at, "cashback_vnd": r.cashback_vnd, "reason": r.reason} for r in results]}


def sitemap_xml(settings: Settings) -> str:
    base = _canonical(settings)
    return ('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            + "".join(f"<url><loc>{escape(base + path)}</loc></url>" for path in SITEMAP) + "</urlset>")


def robots_txt(settings: Settings) -> str:
    return f"User-agent: *\nDisallow: /tiktok/mua/\nDisallow: /danh-gia/\n\nSitemap: {_canonical(settings)}sitemap.xml\n"

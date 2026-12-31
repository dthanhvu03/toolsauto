"""Pure opportunity gate for the two existing Threads Growth offers (PLAN-178).

This is a conservative demand filter, not evidence that an author became a customer.
It does not read storage, call a model, or authorize a message.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from toolsauto.features.threads.growth.config import ACCOUNTS, ABVariant, TargetBot, variant_url


@dataclass(frozen=True)
class OpportunityDecision:
    eligible: bool
    reason: str
    lane: str = "buyer"


def _plain(content: str) -> str:
    text = unicodedata.normalize("NFKD", (content or "").lower().replace("đ", "d"))
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = re.sub(r"https?://\S+", " ", text)
    return " ".join(re.sub(r"[^a-z0-9?%]+", " ", text).split())


_JOBS = re.compile(
    r"\b(?:tuyen dung|tuyen (?:nhan vien|ctv|cong tac vien|editor|content|thanh vien|tts)|"
    r"tim (?:viec|job|cong viec|dong doi)|viec lam|ung tuyen|thuc tap sinh|"
    r"part time|full time|gui cv|nhan jd|xin jd|co job|co jod|luong cung)\b"
)
_SELLER = re.compile(
    r"\b(?:nhan order|nhan don|gia si|gia chi|mua ngay|san ngay|chot don|"
    r"link (?:o |trong )?bio|len don|lien he zalo|ib shop|ib ngay)\b|"
    r"^(?:ban (?:cap\s?cut|shopee|acc|tai khoan|goi|hang)|cung cap\b|phan phoi\b)|"
    r"\b(?:shop|minh|em|toi|tui|ben minh|ben em|chung minh)\s+"
    r"(?:co\s+)?(?:ban|cung cap|phan phoi|nhan order)\b|"
    r"\b(?:san hang|con hang)\b(?!\s+(?:khong|ko|k)\b)(?!\s*\?)"
)
_SUPPORT = re.compile(
    r"\b(?:refund|tra hang|hoan tra|huy don|khieu nai|boc phot|lua dao|bao hanh|"
    r"doi tra|chua nhan (?:duoc )?(?:hang|acc|tai khoan|tien)|"
    r"da (?:chuyen khoan|thanh toan)|mat tien|bi tru tien|giao (?:sai|thieu)|"
    r"acc loi|tai khoan loi|quen mat khau|bi khoa (?:acc|tai khoan))\b"
)
_REFUSAL = re.compile(
    r"\b(?:khong|ko|k|chang|chua)\s+(?:muon|can|dinh)\s+"
    r"(?:mua|dung|xai|nang cap|gia han)\b|"
    r"\b(?:dung|khong|ko) mua\b|\b(?:khong|ko) co nhu cau\b"
)
_CAPCUT = re.compile(r"\bcap\s?cut\b")
_FREE = re.compile(r"\b(?:mien phi|free|crack|mod|khong mat phi|khong ton tien)\b")
_PAID_ACCEPTED = re.compile(
    r"\b(?:khong can (?:mien phi|free)|(?:tra|co|mat) phi (?:cung )?duoc|"
    r"chap nhan tra phi|san sang tra phi)\b|"
    r"\b(?:dang dung|dang xai)\b.{0,35}\b(?:free|mien phi)\b.{0,35}"
    r"\b(?:muon|can|dinh)\b.{0,15}\b(?:mua|nang cap)\b"
)
_OFFER_MISMATCH = re.compile(
    r"\b(?:vinh vien|lifetime|chinh chu|tai khoan ca nhan|acc ca nhan|"
    r"(?:[2-9]|1[0-2]|hai|ba|sau|muoi hai) thang|(?:1|mot) nam|"
    r"(?:[3-9]|ba|bon|nam) thiet bi)\b"
)
_HAS_ACCESS = re.compile(
    r"\b(?:da co|dang co|dang dung|da mua|vua mua|co san)\s+"
    r"(?:(?:goi|tai khoan|acc|ban|cai|mot)\s+){0,3}cap\s?cut\s+pro\b|"
    r"\bcap\s?cut\s+pro\b.{0,25}\b(?:mua roi|con han|dang co)\b"
)
_EXPIRED = re.compile(r"\b(?:het han|het goi|sap het han|can gia han|muon gia han)\b")
_ACCESS_NEED = re.compile(
    r"\b(?:can|muon|dinh|dang tim|tim cho|tim noi|tim nguoi|tim shop)\b.{0,50}"
    r"\b(?:mua|thue|nang cap|gia han|tai khoan|acc|goi|pro)\b|"
    r"\b(?:mua o dau|mua cho nao|(?:cho|ban|shop) nao ban|ai ban|ai co ban|co ai ban|"
    r"xin (?:link|cho|noi) mua|cho (?:minh|em|toi) (?:xin )?(?:link|cho|noi) mua|"
    r"nang cap|gia han|het han)\b"
)
_QUESTION = re.compile(
    r"\?|\b(?:khong a|k a|o dau|cho nao|lam sao|the nao|bao nhieu|"
    r"cach nao|ai co|co ai|ai ban|co ban|nen mua)\b"
)
_AVAILABILITY_QUESTION = re.compile(r"\b(?:con hang|co san)\s*(?:khong|ko|k\b|\?)")
_HELP_TOPIC = re.compile(
    r"\b(?:(?:xuat|luu) (?:duoc )?(?:video|clip)|export|phu de|subtitle|"
    r"tai nguyen pro|hieu ung pro|asset pro|"
    r"bao (?:can |yeu cau )?pro|template (?:(?:yeu cau|can|doi) )?pro|"
    r"watermark|font|tach nen|am thanh|nhac pro)\b"
)
_HELP_QUESTION = re.compile(
    r"\?|\b(?:lam sao|the nao|cach nao|tai sao|vi sao|ai biet|hoi cach|"
    r"khong (?:xuat|luu|export|them|hien|tao|tach|tim)|bi loi|bao loi|"
    r"khong duoc|can giup|giup (?:minh|em|toi))\b"
)
_GENERAL_EDITING = re.compile(r"\b(?:len xu huong|viral|trieu view|edit dep|tang view|tang follow)\b")
_DIRECT_PURCHASE = re.compile(
    r"\b(?:mua|thue|gia han|gia bao nhieu|con hang)\b|"
    r"\b(?:muon|dinh|dang tim)\b.{0,25}\bnang cap\b"
)
_HELP_URL = re.compile(
    r"(?:[a-z][a-z0-9+.-]*://|mailto:|tel:|tg:|www\.|t\.me/|zalo\.me/)|"
    r"(?<![\w.])[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}\b",
    re.IGNORECASE,
)
_HELP_OFFER = re.compile(
    r"\b(?:shop|bot|inbox|lien he|ib|mua|thue|nang cap|dang ky|goi 30 ngay|"
    r"cap san|gia re|gia hien tai|gia chi|xem gia|t\.me|telegram|zalo)\b"
)
_ECOM = re.compile(r"\b(?:shopee|tiktok(?: shop)?)\b")
_SHOPPING_NEED = re.compile(
    r"\b(?:can|muon|dinh|sap|chuan bi|dang tim|tim|xin|san|"
    r"ai co|co ai|lam sao|cach nao|the nao|ma nao|cho nao)\b"
)
_SHOPPING_SUBJECT = re.compile(
    r"\b(?:mua|dat|chot|order|sale|deal|voucher|ma|giam gia|phi ship|"
    r"freeship|hoan tien|hoan xu|cashback|gio hang|tiet kiem)\b"
)
_MUSE = re.compile(r"\bmuse\b")
_GEMINI = re.compile(r"\bgemini\b")
_OTHER_AI_PRODUCT = re.compile(
    r"\b(?:chat\s?gpt|gpt|claude|canva|gemini|midjourney|perplexity|elsa|muse)\b"
)
_CROSS_REPLY = {
    "capcut": re.compile(r"\b(?:muse|gemini|chat\s?gpt|gpt|claude|canva|midjourney|perplexity|elsa)\b"),
    "muse": re.compile(r"\b(?:cap\s?cut|gemini|chat\s?gpt|gpt|claude|canva|midjourney|perplexity|elsa)\b"),
    "gemini": re.compile(r"\b(?:cap\s?cut|muse|chat\s?gpt|gpt|claude|canva|midjourney|perplexity|elsa)\b"),
}
_PRODUCT_NAME = {"capcut": _CAPCUT, "muse": _MUSE, "gemini": _GEMINI}
_CAPCUT_WRONG_REPLY = re.compile(
    r"\b(?:30\s*ngay|30\s*d|6\s*thang|12\s*thang|(?:1|mot)\s*nam|34\s*k)\b"
)
_SEVEN_DAYS = re.compile(r"\b7\s*(?:ngay|d)\b")
_MUSE_WRONG = re.compile(r"\b(?:2\s*ty|2b|31\s*ty|31b|10\s*phut)\b")
_MUSE_SIZE = re.compile(r"\b(?:1\s*ty|1b)\b")
_MUSE_WARRANTY = re.compile(r"\bbao hanh 2 ngay\b")
_MUSE_ASK_MISMATCH = re.compile(r"\b(?:31\s*ty|31b|2\s*ty|2b|10\s*phut|khong bao hanh)\b")
_GEMINI_WRONG = re.compile(r"\b(?:(?:12|18|24)\s*thang|(?:1|mot)\s*nam)\b")
_GEMINI_SPAN = re.compile(r"\b6\s*(?:thang|m)\b")
_GEMINI_ASK_MISMATCH = re.compile(r"\b(?:(?:12|18|24)\s*thang|(?:1|mot)\s*nam|vinh vien)\b")
_TESTIMONIAL = re.compile(
    r"\b(?:minh|toi|tui|tao|em|t)\s+(?:(?:da|vua|tung|dang|thuong|hay)\s+)?"
    r"(?:mua|dung|xai|test|lay|su dung|nhan hoan|nhan tien hoan)\b|"
    r"\b(?:mua|dung|xai|test|nhan hoan) roi\b"
)
_UNSUPPORTED_CLAIM = re.compile(
    r"\b(?:bao hanh|bao dam|cam ket|dam bao|con hang|san hang|het hang|"
    r"giao ngay|nhan ngay|tuc thi|re nhat|tot nhat|giam gia|uu dai)\b|"
    r"\b\d+\s*%"
)
_CASHBOT_GUARANTEE = re.compile(r"\b(?:bao hanh|bao dam|cam ket|dam bao)\b|\b100\s*%")
# PLAN-200: Cashbot knows product links/cashback, not named banking offers.
_CASHBOT_BANK_NAME = re.compile(
    r"\b(?:vib|vp\s*bank|vietcom\s*bank|vietin\s*bank|techcom\s*bank|tp\s*bank|"
    r"sacom\s*bank|agri\s*bank|exim\s*bank|hd\s*bank|sea\s*bank|mb\s*bank|"
    r"lp\s*bank|lienviet\s*post\s*bank|shinhan|hsbc|standard chartered|citi\s*bank|"
    r"uob|cimb|bidv|ocb|msb|pvcom\s*bank|viet\s*bank|nam a bank|bac a bank|"
    r"kienlong\s*bank|bao viet bank)\b"
)
# Short aliases must belong to the adjacent banking/card phrase, not a distant disclaimer or MB unit.
_CASHBOT_AMBIGUOUS_BANK = re.compile(
    r"\b(?:ngan hang(?: tmcp)?|the(?: tin dung| ghi no)?|credit card|debit card|"
    r"tai khoan|chuyen khoan|lai suat|han muc)\s+"
    r"(?:(?:cua|tai|qua)\s+)?(?:ngan hang\s+)?(?:mb|acb|tcb|vcb|scb|ncb)\b|"
    r"\b(?:mb|acb|tcb|vcb|scb|ncb)\s+(?:bank|credit card|debit card|lai suat|han muc)\b"
)
_CASHBOT_CREDIT_CARD = re.compile(r"\b(?:the tin dung|credit card)\b")
_CASHBOT_CARD_NAME = re.compile(
    r"\b(?:online\s*plus(?:\s*2\s*in\s*1)?|step\s*up|platinum|signature|titanium|"
    r"world elite|visa|master\s*card|jcb|amex|sapphire|freedom|shopping rewards)\b"
)
_CASHBOT_SOURCE_URLS = frozenset(
    variant_url(TargetBot.CASHBOT, variant, account)
    for account in ACCOUNTS for variant in ABVariant
)
_SPECIFIC_PRICE = re.compile(
    r"\b\d[\d.,]*\s*(?:k\b|dong\b|vnd\b|usd\b|dola\b|nghin\b|ngan\b|trieu\b)|"
    r"\bgia\s+(?:chi\s+)?\d"
)
_CURRENCY_PRICE = re.compile(r"\d[\d.,]*\s*[đ₫]|\b\d[\d.,]{2,}\s*d\b", re.IGNORECASE)


_SHORT_PRICE = re.compile(r"\b\d+(?:[.,]\d+)?\s*tr\d*\b|\bgia\s*(?:chi|con|la|tu|tam|khoang)?\s*\d")
_QUOTA = re.compile(r"\b\d[\d.,]*\s*(?:k|m|b|tr|triệu|tỷ|nghìn|ngàn)?\s*(?:token|credit)s?\b", re.IGNORECASE)  # dung lượng gói, không phải giá


def is_seller_offer(content: str) -> bool:
    """Specific supply-side language; a buyer saying inbox/freeship is not a seller."""
    return bool(_SELLER.search(_plain(content)))


_AI_TOPIC = re.compile(
    r"\b(?:cap\s?cut|muse|gemini|chatgpt|chat\s?gpt|gpt|claude|midjourney|perplexity)\b|"
    r"tri tue nhan tao|(?:cong cu|tai khoan|ung dung|app|video|lam video|dung|xai|su dung|bang|voi)\s+ai\b"
)


def mentions_ai(content: str) -> bool:
    """Bài nói về công cụ AI. Không lấy chữ «ai» đứng một mình, vì đó là đại từ tiếng Việt."""
    return bool(_AI_TOPIC.search(_plain(content)))


def store_products(content: str) -> list[str]:
    """Một bài chỉ được khớp một món: capcut, muse hoặc gemini."""
    text = _plain(content)
    return [name for name, pattern in _PRODUCT_NAME.items() if pattern.search(text)]


def matched_product(content: str) -> str | None:
    found = store_products(content)
    return found[0] if len(found) == 1 else None


def _purchase_need(text: str) -> bool:
    return bool(
        _ACCESS_NEED.search(text)
        or _AVAILABILITY_QUESTION.search(text)
        or (_QUESTION.search(text) and ("mua" in text.split() or "gia" in text.split()))
    )


def states_price(reply: str) -> bool:
    """Câu có nêu giá không, kể cả viết tắt («470k», «51 ngàn», «1tr2», «giá 470»)."""
    bare = _QUOTA.sub(" ", re.sub(r"https?://\S+", " ", reply or ""))
    return bool(_price_values(bare) or _SPECIFIC_PRICE.search(_plain(bare)) or _CURRENCY_PRICE.search(bare)
                or _SHORT_PRICE.search(_plain(bare)))


def _price_text(reply: str) -> str:
    """Giữ dấu phân tách hàng nghìn để 6.300đ vẫn là 6300, không thành 300."""
    text = unicodedata.normalize("NFKD", (reply or "").lower().replace("đ", "d").replace("₫", "d"))
    text = "".join(char for char in text if not unicodedata.combining(char))
    return re.sub(r"https?://\S+", " ", text)


def _price_values(reply: str) -> list[int]:
    """Các số được viết như giá. Rỗng nếu reply không nêu giá."""
    text = _price_text(reply)
    if not (_SPECIFIC_PRICE.search(text) or _CURRENCY_PRICE.search(text)):
        return []
    found: list[int] = []

    def add(raw: str, unit: str) -> None:
        token = raw.strip()
        if unit == "k" and re.fullmatch(r"\d+\.\d{1,2}", token):
            found.append(int(round(float(token) * 1000)))
            return
        digits = token.replace(".", "").replace(",", "")
        if not digits.isdigit():
            found.append(-1)
            return
        found.append(int(digits) * (1000 if unit == "k" else 1))

    for match in re.finditer(r"\b(\d[\d.,]*)\s*(k|dong|vnd|nghin|ngan)\b", text):
        add(match.group(1), match.group(2))
    for match in re.finditer(r"\b(\d[\d.,]{2,})\s*d\b", text):
        add(match.group(1), "")
    for match in re.finditer(r"\bgia\s+(?:chi\s+)?(\d+(?:[.,]\d{3})+|\d+(?:\.\d{1,2})?)", text):
        add(match.group(1), "")
    return found or [-1]


def qualify_opportunity(content: str, bot_type: TargetBot | str) -> OpportunityDecision:
    """Require an explicit, compatible need before the existing model/sender path."""
    try:
        target = TargetBot(bot_type)
    except (TypeError, ValueError):
        return OpportunityDecision(False, "unknown_target")
    text = _plain(content)
    if not text:
        return OpportunityDecision(False, "empty_content")
    if _JOBS.search(text):
        return OpportunityDecision(False, "recruitment_or_job")
    if _SELLER.search(text):
        return OpportunityDecision(False, "seller_or_promotion")
    if _SUPPORT.search(text):
        return OpportunityDecision(False, "support_or_dispute")
    if _REFUSAL.search(text):
        return OpportunityDecision(False, "purchase_refusal")
    if target == TargetBot.AI_STORE:
        products = store_products(text)
        if not products:
            return OpportunityDecision(False, "no_matching_product")
        if len(products) > 1:
            return OpportunityDecision(False, "ambiguous_product")
        if _FREE.search(text) and not _PAID_ACCEPTED.search(text):
            return OpportunityDecision(False, "free_only")
        product = products[0]
        if product == "muse":
            if _MUSE_ASK_MISMATCH.search(text):
                return OpportunityDecision(False, "offer_mismatch")
            if _purchase_need(text):
                return OpportunityDecision(True, "qualified_muse_need")
            return _engagement_or_blocked(text)
        if product == "gemini":
            if _GEMINI_ASK_MISMATCH.search(text):
                return OpportunityDecision(False, "offer_mismatch")
            if _purchase_need(text):
                return OpportunityDecision(True, "qualified_gemini_need")
            return _engagement_or_blocked(text)
        if _OFFER_MISMATCH.search(text):
            return OpportunityDecision(False, "offer_mismatch")
        if (_HELP_TOPIC.search(text) and _HELP_QUESTION.search(text)
                and not _GENERAL_EDITING.search(text)
                and not _DIRECT_PURCHASE.search(text)):
            return OpportunityDecision(True, "qualified_capcut_help", "help_first")
        if _HAS_ACCESS.search(text) and not _EXPIRED.search(text):
            return OpportunityDecision(False, "already_has_access")
        if _ACCESS_NEED.search(text) or _AVAILABILITY_QUESTION.search(text) or (
            _QUESTION.search(text)
            and ("mua" in text.split() or ("pro" in text.split() and "gia" in text.split()))
        ):
            return OpportunityDecision(True, "qualified_capcut_need")
        return _engagement_or_blocked(text)
    if not _ECOM.search(text):
        return OpportunityDecision(False, "no_matching_platform")
    if _SHOPPING_SUBJECT.search(text) and (
        _SHOPPING_NEED.search(text) or _QUESTION.search(text)
    ):
        return OpportunityDecision(True, "qualified_shopping_need")
    return OpportunityDecision(False, "no_shopping_need")


def _engagement_or_blocked(text: str) -> OpportunityDecision:
    """Bài đúng món nhưng chưa hỏi mua: comment ngắn để đứng top, không chào hàng."""
    if len(text.split()) < 4 or re.search(r"\b(?:tuyen|editor|cong viec)\b", text):
        return OpportunityDecision(False, "no_purchase_need")
    return OpportunityDecision(True, "engagement_on_topic", "engagement")


def qualify_engagement_reply(reply: str) -> OpportunityDecision:
    """Comment dạo không có link, giá, shop hay lời chứng cá nhân."""
    raw = (reply or "").strip()
    text = _plain(raw)
    if not text or len(raw) < 20 or len(raw) > 180:
        return OpportunityDecision(False, "engagement_length", "engagement")
    if _HELP_URL.search(unicodedata.normalize("NFKC", raw)) or _HELP_OFFER.search(text):
        return OpportunityDecision(False, "engagement_sales", "engagement")
    if _SPECIFIC_PRICE.search(text) or _CURRENCY_PRICE.search(text):
        return OpportunityDecision(False, "engagement_sales", "engagement")
    if _TESTIMONIAL.search(text) or _UNSUPPORTED_CLAIM.search(text):
        return OpportunityDecision(False, "engagement_claim", "engagement")
    return OpportunityDecision(True, "qualified_engagement", "engagement")


def qualify_reply(content: str, bot_type: TargetBot | str, reply: str) -> OpportunityDecision:
    """Check the opportunity and the copy without rewriting a persisted queue row."""
    opportunity = qualify_opportunity(content, bot_type)
    if not opportunity.eligible:
        return opportunity
    if opportunity.lane == "help_first":
        return qualify_help_reply_copy(TargetBot(bot_type), reply)
    if opportunity.lane == "engagement":
        return qualify_engagement_reply(reply)
    target = TargetBot(bot_type)
    product = matched_product(content) if target == TargetBot.AI_STORE else None
    return qualify_reply_copy(target, reply, product=product)


def qualify_help_reply_copy(target: TargetBot, reply: str) -> OpportunityDecision:
    """A help-only reply cannot turn a technical question into an offer or URL."""
    if _HELP_URL.search(unicodedata.normalize("NFKC", reply or "")):
        return OpportunityDecision(False, "help_link_not_allowed", "help_first")
    if _HELP_OFFER.search(_plain(reply)):
        return OpportunityDecision(False, "help_offer_not_allowed", "help_first")
    copy = qualify_reply_copy(target, reply)
    return OpportunityDecision(copy.eligible, copy.reason, "help_first")


def _sold_term(product: str, text: str) -> str | None:
    if not _PRODUCT_NAME[product].search(text):
        return "wrong_offer"
    if product == "capcut":
        if _CAPCUT_WRONG_REPLY.search(text) or not _SEVEN_DAYS.search(text):
            return "wrong_offer"
    elif product == "muse":
        if _MUSE_WRONG.search(text) or not _MUSE_SIZE.search(text) or not _MUSE_WARRANTY.search(text):
            return "wrong_offer"
    elif product == "gemini":
        if _GEMINI_WRONG.search(text) or not _GEMINI_SPAN.search(text):
            return "wrong_offer"
    return None


def qualify_reply_copy(
    target: TargetBot, reply: str, product: str | None = None,
) -> OpportunityDecision:
    """Reject ungrounded claims. AI Store prices never go public (chủ bot 31/12: đối thủ đọc được giá)."""
    text = _plain(reply)
    if not text:
        if target == TargetBot.CASHBOT and (reply or "").strip() in _CASHBOT_SOURCE_URLS:
            return OpportunityDecision(True, "qualified_reply")
        return OpportunityDecision(False, "empty_reply")
    if target == TargetBot.CASHBOT and (
        _CASHBOT_BANK_NAME.search(text)
        or _CASHBOT_AMBIGUOUS_BANK.search(text)
        or (_CASHBOT_CREDIT_CARD.search(text) and _CASHBOT_CARD_NAME.search(text))
    ):
        return OpportunityDecision(False, "unsupported_financial_product")
    if target == TargetBot.AI_STORE:
        cross = _CROSS_REPLY.get(product) if product else _OTHER_AI_PRODUCT
        if cross and cross.search(text):
            return OpportunityDecision(False, "cross_product_reply")
    if _TESTIMONIAL.search(text):
        return OpportunityDecision(False, "personal_testimonial")
    claim_text = re.sub(r"\bkhong\s+(?:bao dam|cam ket|dam bao)\b", "", text)
    if product == "muse":
        claim_text = _MUSE_WARRANTY.sub(" ", claim_text)
    claims = _UNSUPPORTED_CLAIM if target == TargetBot.AI_STORE else _CASHBOT_GUARANTEE
    if claims.search(claim_text):
        return OpportunityDecision(False, "unsupported_claim")
    if target == TargetBot.AI_STORE and states_price(reply):
        return OpportunityDecision(False, "public_price")
    if target == TargetBot.AI_STORE and product:
        mismatch = _sold_term(product, text)
        if mismatch:
            return OpportunityDecision(False, mismatch)
    return OpportunityDecision(True, "qualified_reply")

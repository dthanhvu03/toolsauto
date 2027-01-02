"""Agent Threads chạy liên tục trên tài khoản có quyền ``floor`` (xem ``config.GrowthAccount``).

Không trần giờ, không trần ngày, không khóa 3 món. Mỗi vòng: tìm bài mới, khớp món còn hàng
và ví FatCat trả được, reply một lần, nghỉ ngẫu nhiên rồi tìm tiếp.

Chỉ giữ hai sàn để agent không tự chết: một trình duyệt cho profile này, và không chào món
ví không đủ vốn (khách trả tiền mà không giao được hàng).
"""

from __future__ import annotations

import json
import logging
import random
import re
import signal
import sqlite3
import time
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional, Sequence

from toolsauto.core.ai.use_cases import AIPurpose, AIUseCases
from toolsauto.features.threads.adapter import ThreadsSessionInvalidError
from toolsauto.features.threads.growth.acquisition import is_seller_offer
from toolsauto.features.threads.growth.browser import GrowthBrowser
from toolsauto.features.threads.growth.catalog import supplier_wallets
from toolsauto.features.threads.growth.config import (
    ACCOUNTS, FLOOR_ACCOUNT, ABVariant, TargetBot, account_code, profile_code, telegram_url,
)
from toolsauto.features.threads.growth.conversions import store_db
from toolsauto.features.threads.growth.scanner import ScannedPost
from toolsauto.features.threads.growth.storage import GrowthStorage

logger = logging.getLogger("threads_floor")

ACCOUNT = FLOOR_ACCOUNT
PROFILE = Path("storage/profiles") / (ACCOUNTS[ACCOUNT].profile if ACCOUNT else "threads_floor")
LINK = telegram_url(TargetBot.AI_STORE, account_code(profile_code(TargetBot.AI_STORE, ABVariant.VARIANT_A), ACCOUNT))
OWN = {name.lower() for acc in ACCOUNTS.values() for name in (acc.key, acc.handle)}
MAX_AGE = timedelta(hours=36)
AUTHOR_GAP = timedelta(days=1)

QUERIES = (
    "mua capcut pro",
    "capcut không xuất được",
    "capcut báo pro",
    "hết tiền capcut",
    "gemini hết lượt",
    "mua chatgpt plus",
    "claude mắc quá",
    "canva pro hết hạn",
    "mua muse ai",
)

_KEYS = (
    ("capcut", ("capcut",)),
    ("gemini", ("gemini",)),
    ("muse", ("muse",)),
    ("claude", ("claude",)),
    ("gpt", ("chatgpt", "gpt")),
    ("canva", ("canva",)),
    ("office", ("office",)),
    ("cursor", ("cursor",)),
    ("grok", ("grok",)),
)
_PROMO = re.compile(
    r"\b(?:free|mien phi|template|inbox|zalo|tuyen dung|gia si|nhan order)\b|https?://|www\.",
)
_SELF = re.compile(r"\b(?:minh|toi|tui)\b")
_NEED = re.compile(
    r"(?:mua|dat mua|gia han|nang cap|het han|het luot|het token|het tien|"
    r"khong xuat|xuat khong|bao pro|bi pro|bi chan|can pro|xin pro|"
    r"ai ban|gia bao nhieu|bao nhieu|mac qua|het pro)"
)
_NOT_BUYER = re.compile(
    r"\b(?:collab|makeup|hairdo|hanfu|cham diem|huong dan|tuyen dung|"
    r"ung tuyen|black friday|job|nguoi mau)\b"
)
_ASK_7 = re.compile(r"\b7\s*(?:ngay|d)\b")
_ASK_30 = re.compile(r"\b30\s*(?:ngay|d)\b")
_ASK_6M = re.compile(r"\b6\s*thang\b")
_STOP = False


@dataclass(frozen=True)
class Judgment:
    product_id: int
    reason: str
    reply: str
    score: int


@dataclass(frozen=True)
class Offer:
    product_id: int
    name: str
    price: int
    cost: int
    stock: int
    key: str

    @property
    def margin(self) -> int:
        return self.price - self.cost


def plain(value: str) -> str:
    text = unicodedata.normalize("NFKD", (value or "").lower().replace("đ", "d"))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def vnd(amount: int) -> str:
    return f"{amount:,}".replace(",", ".") + "đ"


def product_key(name: str) -> Optional[str]:
    text = plain(name).replace(" ", "")
    tokens = set(plain(name).split())
    for key, words in _KEYS:
        if any(word in tokens or word in text for word in words):
            return key
    return None


def load_offers(path: Optional[Path] = None) -> list[Offer]:
    """Món đang mở, còn hàng, giá vốn không vượt ví nguồn của món."""
    db_path = path or store_db()
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5)
        conn.row_factory = sqlite3.Row
    except sqlite3.Error:
        return []
    try:
        wallets = supplier_wallets(conn)
        rows = conn.execute("SELECT * FROM products").fetchall()
    except sqlite3.Error:
        return []
    finally:
        conn.close()
    offers: list[Offer] = []
    for row in rows:
        key = product_key(row["name"] or "")
        cost = row["upstream_cost"]
        stock = row["upstream_stock"] or 0
        if key is None or not row["active"] or not row["upstream_available"] or stock <= 0:
            continue
        wallet = wallets.get(row["supplier"] if "supplier" in row.keys() else "fatcat")
        if cost is None or wallet is None or int(cost) > wallet or int(row["price"] or 0) <= 0:
            continue
        offers.append(Offer(int(row["id"]), str(row["name"]), int(row["price"]), int(cost), int(stock), key))
    return offers


def _duration_score(text: str, name: str) -> int:
    blob = plain(name)
    score = 0
    if _ASK_7.search(text) and "7d" in blob.split():
        score += 5
    if _ASK_30.search(text) and ("30d" in blob.split() or "30" in blob.split()):
        score += 5
    if _ASK_6M.search(text) and "6" in blob.split():
        score += 5
    return score


def wants_offer(content: str, key: str) -> bool:
    """Chữ tên món không đủ. Người viết phải tự nói mình đang cần mua hoặc đang kẹt món đó."""
    text = plain(content)
    if _NOT_BUYER.search(text) or not _SELF.search(text) or not _NEED.search(text):
        return False
    if key == "muse":
        compact = text.replace(" ", "")
        return "museai" in compact or "token" in text.split()
    if key == "office":
        return "365" in text.split() or "microsoft" in text.split() or "excel" in text.split()
    return True


def match_offer(content: str, offers: Sequence[Offer]) -> Optional[Offer]:
    text = plain(content)
    compact = text.replace(" ", "")
    tokens = set(text.split())
    best: Optional[Offer] = None
    best_score = 0
    for offer in offers:
        if not wants_offer(content, offer.key):
            continue
        words = next(words for key, words in _KEYS if key == offer.key)
        if not any(word in tokens or word in compact for word in words):
            continue
        score = 10 + _duration_score(text, offer.name) + min(offer.margin // 1000, 20)
        if score > best_score or (score == best_score and best is not None and offer.margin > best.margin):
            best, best_score = offer, score
    return best


def reply_text(content: str, offer: Offer) -> str:
    text = plain(content)
    asked_longer = (_ASK_30.search(text) or _ASK_6M.search(text)) and "7d" in plain(offer.name).split()
    if offer.key == "capcut" and asked_longer:
        lead = "Gói dài hơn hiện ví chưa nhập được, lấy 7 ngày xuất tạm cho đỡ cụt hứng."
    elif offer.key == "capcut":
        lead = "Đúng khúc xuất video nó chặn Pro là cụt hứng."
    elif offer.key == "gemini":
        lead = "Hết lượt giữa chừng là đứng hình khó chịu ghê."
    elif offer.key == "gpt":
        lead = "Trả giá web mỗi tháng đau ví thật."
    elif offer.key == "claude":
        lead = "Tháng nào cũng gần giá một chỉ vàng, xót."
    elif offer.key == "canva":
        lead = "Hết Canva giữa bản là cụt hứng."
    elif offer.key == "muse":
        lead = "Hết token giữa chừng là đứng hình."
    else:
        lead = "Mắc hơn lấy gói ngắn ngày bên này."
    return f"{lead} {offer.name} {vnd(offer.price)}, chuyển khoản trong bot là nó gửi. {LINK}"


def acceptable(post: ScannedPost, storage: GrowthStorage, now: datetime) -> bool:
    author = (post.author or "").lower()
    text = plain(post.content)
    if author in OWN or not text:
        return False
    if storage.is_thread_scanned(post.thread_id):
        return False
    if storage.posted_to_author_since(post.author, now - AUTHOR_GAP):
        return False
    if is_seller_offer(post.content or "") or _PROMO.search(text):
        return False
    if post.created_at is None:
        return False
    age = now - post.created_at
    return timedelta(0) <= age <= MAX_AGE


def _request_stop(signum, _frame) -> None:
    global _STOP
    _STOP = True
    logger.info("floor: nhận tín hiệu %s, dừng sau vòng này", signum)


def _pause(lo: float, hi: float) -> None:
    time.sleep(random.uniform(lo, hi))


def judge_prompt(content: str, offers: Sequence[Offer]) -> str:
    lines = "\n".join(f"- {offer.product_id} | {offer.name} | {vnd(offer.price)}" for offer in offers)
    return f"""Đọc bài Threads này. Phân tích người viết đang làm gì, rồi mới quyết định có reply hay không.

Bài:
\"\"\"{(content or "")[:1200]}\"\"\"

Kho đang giao được, chỉ được chọn id trong danh sách:
{lines}

reply=true chỉ khi chính người viết đang cần mua hoặc đang bị kẹt đúng một món trong kho.
reply=false nếu bài là người mẫu, bán quần áo, tuyển việc, hướng dẫn, chấm điểm, tin tức, hỏi người khác đã mua chưa, hoặc chỉ nhắc tên công cụ.

Trả về DUY NHẤT một JSON:
{{"reply": false, "buy_score": 0, "reason": "một câu"}}
hoặc
{{"reply": true, "buy_score": 70-100, "product_id": 0, "reason": "một câu", "reply_text": "một câu đồng cảm, xưng mình, không ghi giá, không ghi link"}}
buy_score dưới 70 thì reply phải là false.
"""


def parse_judgment(raw: str, offers: Sequence[Offer]) -> Optional[Judgment]:
    """JSON của AI → quyết định gửi. Sai JSON, điểm thấp, hoặc món không có trong kho → không gửi."""
    match = re.search(r"\{.*\}", raw or "", re.S)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
        score = int(float(data.get("buy_score", 0)))
        product_id = int(data.get("product_id", 0))
    except (TypeError, ValueError, json.JSONDecodeError):
        return None
    flag = data.get("reply")
    agreed = flag is True or (isinstance(flag, str) and flag.strip().lower() == "true")
    if not agreed or score < 70:
        return None
    offer = next((item for item in offers if item.product_id == product_id), None)
    if offer is None:
        return None
    lead = " ".join(str(data.get("reply_text") or "").split())
    lead = re.sub(r"https?://\S+", "", lead)
    lead = re.sub(r"\d[\d.]*\s*đ", "", lead, flags=re.I)
    lead = " ".join(lead.split()).strip(" ,.")
    if len(lead) < 8:
        return None
    reply = f"{lead}. {offer.name} {vnd(offer.price)}, chuyển khoản trong bot là nó gửi. {LINK}"
    reason = " ".join(str(data.get("reason") or "").split())[:180]
    return Judgment(product_id, reason, reply, min(max(score, 0), 100))


def judge_post(content: str, offers: Sequence[Offer]) -> Optional[Judgment]:
    raw, meta = AIUseCases.generate_text(judge_prompt(content, offers), purpose=AIPurpose.THREADS_REPLY)
    judgment = parse_judgment(raw or "", offers)
    if judgment is None:
        why = " ".join(str((meta or {}).get("fail_reason") or (raw or "")).split())[:160]
        logger.info("floor: AI bỏ qua — %s", why or "không đủ khách")
    return judgment


def run_once(storage: GrowthStorage, query: str, now: Optional[datetime] = None) -> bool:
    """Tìm một từ khóa. AI đọc từng bài, chỉ reply bài AI xác nhận là khách."""
    now = now or datetime.now(timezone.utc)
    offers = load_offers()
    if not offers:
        logger.info("floor: không có món nào ví đang trả được")
        return False
    with GrowthBrowser(str(PROFILE)) as browser:
        posts = browser.search_recent(query, limit=8, max_scrolls=1)
    logger.info("floor: tìm %r → %s bài", query, len(posts))
    best: Optional[tuple[Judgment, ScannedPost, Offer]] = None
    seen = 0
    for post in posts:
        if not acceptable(post, storage, now):
            continue
        seen += 1
        if seen > 4:
            break
        judgment = judge_post(post.content or "", offers)
        if judgment is None:
            logger.info("floor: bỏ @%s", post.author)
            continue
        logger.info("floor: AI chọn @%s điểm %s — %s", post.author, judgment.score, judgment.reason)
        if best is None or judgment.score > best[0].score:
            offer = next(item for item in offers if item.product_id == judgment.product_id)
            best = (judgment, post, offer)
    if best is None:
        return False
    judgment, post, offer = best
    draft = judgment.reply
    with GrowthBrowser(str(PROFILE)) as browser:
        url = browser.reply(post.post_url, draft)
        post_id = storage.save_post(
            post.thread_id,
            post.post_url,
            post.author,
            post.content or "",
            TargetBot.AI_STORE,
            ABVariant.VARIANT_A,
            draft,
            relevance_score=judgment.score,
            ai_analysis=f"floor | {judgment.reason} | điểm {judgment.score}",
            status="approved",
            auto_approved=True,
            post_created_at=post.created_at.isoformat() if post.created_at else None,
            like_count=post.likes,
            reply_count=post.replies,
            author_followers=post.author_followers,
            reach=post.reach,
        )
        if post_id:
            storage.update_status(post_id, "posted", actual_reply=draft, reply_url=url, account=ACCOUNT)
        logger.info("floor: đã reply @%s món %s → %s", post.author, offer.name, url)
        return True


def run_forever() -> None:
    signal.signal(signal.SIGINT, _request_stop)
    signal.signal(signal.SIGTERM, _request_stop)
    logger.info("Threads_Floor started")
    turn = 0
    while not _STOP:
        query = QUERIES[turn % len(QUERIES)]
        turn += 1
        try:
            sent = run_once(GrowthStorage(), query)
        except ThreadsSessionInvalidError:
            logger.exception("floor: mất phiên Threads, nghỉ rồi thử lại")
            _pause(60, 120)
            continue
        except Exception:
            logger.exception("floor: lỗi vòng")
            _pause(30, 60)
            continue
        if _STOP:
            break
        _pause(45, 120) if sent else _pause(20, 45)
    logger.info("Threads_Floor stopped")


def main() -> int:
    from toolsauto.utils.logger import setup_shared_logger

    setup_shared_logger("toolsauto")
    setup_shared_logger("threads_floor")
    if not ACCOUNT:
        logger.error("floor: chưa tài khoản nào có quyền «floor» trong threads_growth_accounts.json")
        return 1
    run_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

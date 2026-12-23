"""Ca sáng 4 tiếng: tìm nhu cầu, rồi mới tham gia nếu policy cho phép.

Số comment không phải mục tiêu. Một lượt không gửi vẫn có giá trị nếu loại được
bài không phù hợp hoặc ghi được hướng tìm tiếp. Chỉ ghi đã gửi khi có bằng chứng
đúng tài khoản, đúng bài cha, đủ câu và đúng link. Kết quả chưa rõ thì giữ unknown.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import logging
import os
import random
import re
import signal
import sys
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from morning_analysis import analysis_instructions, build_observation, parse_analysis, safe_diagnostic, valid_clarification
from morning_agents import ActionAgent, bind_draft, consume_result, resume_snapshot, run_pipeline

from toolsauto.features.threads.growth.acquisition import is_seller_offer
from toolsauto.features.threads.growth.browser import GrowthBrowser, posts_from_payload, relation_parent
from toolsauto.features.threads.growth.content import load_deals
from toolsauto.features.threads.growth.scanner import ThreadsScanner
from toolsauto.features.threads.growth.floor_agent import (
    LINK as STORE_LINK,
    PROFILE as STORE_PROFILE,
    load_offers,
    plain,
)
SHIFT = timedelta(hours=4)
DRAFT_MAX = timedelta(minutes=90)
EXPECTED_HANDLE = {"shopee": "us28qt", "store": "anlinh_08_10"}
US_PROFILE = ROOT / "storage/profiles/instagram_5"
CASHBOT = "https://t.me/zt_shopee_bot?start=p30k_cb_20261125"
STATE = ROOT / "storage/db/config/morning_shift_state.json"
LOG = ROOT / "logs/morning-shift.log"
STOPWORDS = {"shopee", "sale", "hang", "chinh", "black", "friday", "shop", "link"}
URL = re.compile(
    r"(?:https?://|www\.)\S+|\b(?:[a-z0-9-]+\.)+(?:vn|com|net|me)\b\S*",
    re.IGNORECASE,
)
PER_PASS = 1
MAX_CANDIDATES = 6
MAX_PER_QUERY = 2
MAX_FEED = 2
CONTEXT_CHARS = 800
MODEL_MAX_OUTPUT_TOKENS = 2400
MAX_CONTEXT_READS = 1
CONTEXT_TASK_MAX = timedelta(minutes=15)
PUBLIC_ACTIONS = {"hoi_ro", "ho_tro", "de_nghi", "tuong_tac"}
# Câu người đang hỏi, không dùng «link shopee»: Threads đang đầy bài marketer rải link.
SHOP_QUERIES = (
    "mua ở đâu vậy",
    "shop nào uy tín",
    "ai biết chỗ mua",
    "xin review trước khi mua",
    "có nên mua không",
    "hàng này có tốt không",
    "mua hộ giúp với",
    "order giúp mình",
    "giá này ổn không",
    "còn hàng không",
    "ship về tỉnh được không",
    "xin tư vấn trước khi mua",
    "size này có vừa không",
    "áo thun nữ mua ở đâu",
    "giày chạy bộ mua ở đâu",
    "sữa rửa mặt nào dùng ổn",
    "cáp sạc nào bền",
    "túi xách nữ mua ở đâu",
    "nước tẩy trang nào ổn",
    "kem dưỡng ẩm mua ở đâu",
)
STORE_QUERIES = (
    "mua capcut pro",
    "capcut không xuất được",
    "capcut báo pro",
    "hết tiền capcut",
    "capcut không lưu được video",
    "gemini hết lượt",
    "mua chatgpt plus",
    "claude mắc quá",
    "canva pro hết hạn",
    "mua muse ai",
)
_STOP = False


def tick_module():
    spec = importlib.util.spec_from_file_location("morning_agent_tick", Path(__file__).with_name("agent_tick.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ModelReply(str):
    """Preserve upstream completion status without breaking text-only callers."""


def ask_xingchi(prompt: str, *, max_output_tokens=MODEL_MAX_OUTPUT_TOKENS,
                 retry_read_timeout=True, timeout_seconds=None) -> str:
    started = time.monotonic()
    tick = tick_module()
    base, key, model = tick.load_route()
    payload = {
        "model": model,
        "input": [{"role": "user", "content": prompt}],
    }
    if max_output_tokens is not None:
        payload["max_output_tokens"] = max_output_tokens
    body = None
    read_attempts = (45, 90) if retry_read_timeout else (45,)
    for index, read_seconds in enumerate(read_attempts):
        connect_seconds = 5
        if timeout_seconds is not None:
            remaining = timeout_seconds - (time.monotonic() - started)
            if remaining <= 0:
                raise tick.RouteError("agent_deadline_timeout")
            connect_seconds = min(5, remaining / 2)
            read_seconds = min(read_seconds, remaining - connect_seconds)
        try:
            body = tick.post_responses(base, key, payload, timeout=(connect_seconds, read_seconds))
            break
        except tick.RouteError as exc:
            if "ReadTimeout" not in str(exc) or index == len(read_attempts) - 1:
                raise
    output = body.get("output") if isinstance(body, dict) else None
    if not isinstance(output, list):
        raise tick.RouteError("xingchi_unexpected_shape")
    reply = ModelReply(repair_text("\n".join(filter(None, (tick.output_text(item) for item in output)))))
    reply.response_status = str(body.get("status") or "")
    return reply


def repair_text(text: str) -> str:
    """Sửa câu bị đọc nhầm UTF-8 thành Latin-1. Unicode hợp lệ thì giữ nguyên."""
    if not text:
        return text
    try:
        raw = text.encode("latin-1")
    except UnicodeEncodeError:
        return text
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        if any(mark in text for mark in ("áº", "Ã", "Ä")):
            return ""
        return text


def usable_sentence(sentence: str) -> bool:
    body = clean_words(sentence)
    visible = URL.sub("", sentence or "").strip()
    return len(body) >= 15 and visible.endswith((".", "?", "!", "…"))


def clean_words(text: str) -> str:
    return URL.sub("", text or "").replace("\n", " ").strip()


_GENERIC = STOPWORDS | {
    "dau", "nao", "biet", "review", "truoc", "khi", "nay", "tot", "giup", "voi",
    "minh", "muon", "mua", "dat", "gia", "con", "ship", "tinh", "duoc", "van", "size", "vua", "dang",
    "giam", "nguoi", "ban", "cho", "xin", "hoi", "khong", "duoc", "cach",
    "vay", "nha", "nhe", "roi", "em", "anh", "oi", "ma",
}
_PITCH = re.compile(r"\b(?:free|mien phi|template|inbox|zalo|tuyen dung|gia si|nhan order)\b")
_BUY = re.compile(r"\b(?:mua|nang cap|gia han|dat mua)\b")
_HELP = re.compile(r"\b(?:khong xuat|xuat khong|khong luu|bao loi|bi loi|huong dan)\b")
_SETTLED = re.compile(r"\b(?:da mua|mua roi|dat roi|mua xong|xong roi)\b")
_DURATION = re.compile(r"\b(\d+|mot|hai|ba|bon|sau|bay|tam|chin|muoi)\s+(ngay|tuan|thang|nam)\b")
_DURATION_HINT = re.compile(r"\b(?:ngay|tuan|thang)\b|\b(?:mot|\d+)\s+nam\b")
_NUMBER = {"mot": 1, "hai": 2, "ba": 3, "bon": 4, "sau": 6, "bay": 7, "tam": 8, "chin": 9, "muoi": 10}
_UNIT = {"ngay", "tuan", "thang", "nam"}


def _product_words(text: str) -> list[str]:
    words = []
    for word in plain(text).split():
        if len(word) < 2 or word in _GENERIC or word in _UNIT or word.isdigit():
            continue
        words.append(word)
    return words


def names_a_product(content: str) -> bool:
    return bool(_product_words(content))


def _stated_duration(text: str):
    """(số, đơn vị) nếu đọc được một mốc. Có chữ thời hạn mà không đọc được thì 'unclear'."""
    folded = plain(text)
    pairs = []
    for num, unit in _DURATION.findall(folded):
        value = int(num) if num.isdigit() else _NUMBER.get(num)
        if value is None:
            return "unclear"
        pairs.append((value, unit))
    for num in re.findall(r"\b(\d+)\s*d\b", folded):
        pairs.append((int(num), "ngay"))
    if _DURATION_HINT.search(folded) and not pairs:
        return "unclear"
    if not pairs:
        return None
    unique = set(pairs)
    return pairs[0] if len(unique) == 1 else "unclear"


def _contiguous(words, phrase) -> bool:
    size = len(phrase)
    return any(words[index:index + size] == phrase for index in range(len(words) - size + 1))


def _covers(post: str, name: str, others, *, allow_single: bool) -> bool:
    """Khớp cụm đầu của tên món. Từ chỉ có ở món khác thì không được bỏ qua."""
    post_words = _product_words(post)
    name_words = _product_words(name)
    if not post_words or not name_words:
        return False
    matched = 0
    for size in range(len(name_words), 0, -1):
        if _contiguous(post_words, name_words[:size]):
            matched = size
            break
    if matched < 2 and not (allow_single and matched == 1 and len(name_words[0]) >= 5):
        return False
    extra = [word for word in post_words if word not in name_words]
    foreign = [word for word in extra if any(word in _product_words(other) for other in others)]
    return not foreign


def _duration_fits(content: str, name: str) -> bool:
    asked = _stated_duration(content)
    if asked == "unclear":
        return False
    offered = _stated_duration(name)
    if offered == "unclear":
        return False
    if asked is None:
        return True
    return offered == asked


def fit_deal(content: str, deals):
    """Đúng cụm món và thời hạn đã đọc được. Nhiều món còn lại thì không chọn."""
    if _stated_duration(content) == "unclear":
        return None
    names = [deal.name for deal in deals]
    fits = []
    for deal in deals:
        if not str(getattr(deal, "url", "")).startswith("https://"):
            continue
        others = [name for name in names if name != deal.name]
        if _covers(content, deal.name, others, allow_single=False) and _duration_fits(content, deal.name):
            fits.append(deal)
    return fits[0] if len(fits) == 1 else None


def match_deal(content: str, deals):
    return fit_deal(content, deals)


def fit_offer(content: str, offers):
    """Mua/nâng cấp đúng thời hạn. Hỗ trợ kỹ thuật hoặc nhiều món còn mơ hồ thì không chọn."""
    text = plain(content)
    if _HELP.search(text) and not _BUY.search(text):
        return None
    if not _BUY.search(text) or _stated_duration(text) == "unclear":
        return None
    names = [offer.name for offer in offers]
    fits = []
    for offer in offers:
        others = [name for name in names if name != offer.name]
        if _covers(content, offer.name, others, allow_single=True) and _duration_fits(content, offer.name):
            fits.append(offer)
    return fits[0] if len(fits) == 1 else None


def already_settled(content: str) -> bool:
    return _SETTLED.search(plain(content)) is not None


def skipped(content: str) -> bool:
    text = plain(content)
    if not text:
        return True
    return _PITCH.search(text) is not None or is_seller_offer(content or "")


def compose(sentence: str, link: str = "") -> str:
    body = clean_words(sentence)
    if len(body) < 15 or not usable_sentence(sentence) or (link and not str(link).startswith("https://")):
        return ""
    text = f"{body}\n{link}" if link else body
    return text if len(text) <= 470 else ""


class StateCorrupt(RuntimeError):
    """State không đọc được. Không được đổi thành ca trắng rồi gửi."""


def load_state():
    if not STATE.exists():
        data = {}
    else:
        try:
            data = json.loads(STATE.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise StateCorrupt("state hỏng, không gửi") from exc
        if not isinstance(data, dict):
            raise StateCorrupt("state hỏng, không gửi")
    data.setdefault("replied", [])
    data.setdefault("shopee_sent", 0)
    data.setdefault("store_sent", 0)
    data.setdefault("classified", [])
    data.setdefault("ready", None)
    data.setdefault("closed", [])
    data.setdefault("research", [])
    data.setdefault("looks_shopee", 0)
    data.setdefault("looks_store", 0)
    data.setdefault("pending_context", {})
    data.setdefault("query_history", {})
    data.setdefault("context_reads", {})
    for row in data["research"]:
        if isinstance(row, dict):
            row.setdefault("schema_version", 1)
    item = data.get("ready")
    if isinstance(item, dict) and item.get("phase") == "intent":
        item["phase"] = "unknown"
        _remember_closed(data, item.get("post_url"), "unknown")
    return data


def save_state(data):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    blob = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    tmp = STATE.with_suffix(".json.tmp")
    tmp.write_text(blob, encoding="utf-8")
    tmp.replace(STATE)


def _request_stop(signum, _frame):
    global _STOP
    _STOP = True
    logging.getLogger("morning").info("Nhận lệnh dừng, xong vòng này thì nghỉ")


def _sleep(seconds, until=None):
    if until is not None:
        seconds = min(seconds, max(0, (until - datetime.now(timezone.utc)).total_seconds()))
    deadline = time.monotonic() + max(0, seconds)
    while not _STOP and time.monotonic() < deadline:
        time.sleep(min(1, deadline - time.monotonic()))


def honor_rest(state, log):
    raw = state.get("rest_until")
    if not raw:
        return
    try:
        wake = datetime.fromisoformat(raw)
        if wake.tzinfo is None:
            wake = wake.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return
    left = (wake - datetime.now(timezone.utc)).total_seconds()
    if left > 0:
        log.info("nghỉ thêm %.0f giây", left)
        _sleep(left)
    state["rest_until"] = None
    save_state(state)


def keywords_for(pool, sent, take=PER_PASS):
    if not pool:
        return ()
    start = (int(sent) * take) % len(pool)
    spun = pool[start:] + pool[:start]
    return spun[:take]


def _release_dead_profile_lock(profile):
    """Chỉ xóa khóa Chromium khi PID trong SingletonLock đã chết. PID còn sống thì giữ."""
    root = Path(profile)
    lock = root / "SingletonLock"
    if not (lock.is_symlink() or lock.exists()):
        return
    try:
        pid = int(os.readlink(lock).rsplit("-", 1)[-1])
    except (OSError, ValueError):
        return
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        pass
    except OSError:
        return
    else:
        return
    for name in ("SingletonLock", "SingletonSocket", "SingletonCookie"):
        item = root / name
        try:
            if item.is_symlink() or item.exists():
                item.unlink()
        except OSError:
            pass


def _browse(profile, queries, limit):
    feed, found, seen = [], [], set()
    with GrowthBrowser(str(profile)) as browser:
        for post in browser.read_feed(limit=8, max_scrolls=2):
            if post.post_url in seen:
                continue
            seen.add(post.post_url)
            feed.append(post)
        for query in queries:
            for post in browser.search_recent(query, limit=limit, max_scrolls=1):
                if post.post_url in seen:
                    continue
                seen.add(post.post_url)
                found.append(post)
    return feed, found


def look_many(profile, queries, limit=4):
    _release_dead_profile_lock(profile)
    try:
        return _browse(profile, queries, limit)
    except Exception as exc:
        if type(exc).__name__ != "TargetClosedError":
            raise
        logging.getLogger("morning").warning("trình duyệt vừa đóng, mở lại một lần")
        _release_dead_profile_lock(profile)
        try:
            return _browse(profile, queries, limit)
        except Exception as again:
            if type(again).__name__ != "TargetClosedError":
                raise
            logging.getLogger("morning").warning("trình duyệt đóng lần nữa, bỏ qua vòng đọc này")
            return [], []


def _remember_closed(state, post_url, reason):
    if not post_url:
        return
    closed = state.setdefault("closed", [])
    if any(row.get("post_url") == post_url and row.get("reason") == reason for row in closed):
        return
    closed.append({
        "post_url": post_url,
        "reason": reason,
        "at": datetime.now(timezone.utc).isoformat(),
    })


def blocked_urls(state, lane):
    urls = set(state.get("replied") or [])
    urls.update(row.get("post_url") for row in state.get("closed") or [])
    item = state.get("ready") or {}
    if item.get("phase") in {"unknown", "intent"}:
        urls.add(item.get("post_url"))
    for row in state.get("classified") or []:
        if row.get("lane") != lane:
            continue
        if row.get("schema_version") == 2:
            closed = (row.get("state") == "resolved" or row.get("hanh_vi") == "marketing"
                      or (row.get("action") == "bo_qua" and not row.get("can_help")
                          and row.get("state") not in {"open", "unclear"}))
            if closed:
                urls.add(row.get("post_url"))
        elif row.get("hanh_vi") != "hoi_mua":
            urls.add(row.get("post_url"))
    return urls


def context_ready(post) -> tuple[bool, str]:
    if getattr(post, "is_reply", False) and not getattr(post, "parent_text", ""):
        return False, "thieu_bai_cha"
    text = (getattr(post, "content", None) or "").strip()
    if len(text) < 15:
        return False, "thieu_ngu_canh"
    return True, ""


def shortlist(feed, found, state, lane, limit=MAX_CANDIDATES):
    """Bài tìm kiếm đi trước, mỗi truy vấn tối đa hai bài. Feed không chiếm hết suất."""
    done = blocked_urls(state, lane)

    def usable(post) -> bool:
        if not getattr(post, "post_url", "") or post.post_url in done or skipped(post.content or ""):
            return False
        # Incomplete context may reach doc_them; public sending still requires context_ready.
        return bool((post.content or "").strip())

    buckets: dict[str, list] = {}
    for post in found:
        buckets.setdefault(getattr(post, "keyword", "") or "", []).append(post)
    chosen = []
    cursors = {key: 0 for key in buckets}
    while len(chosen) < limit:
        moved = False
        for key, rows in buckets.items():
            if sum(item.keyword == key for item in chosen) >= MAX_PER_QUERY:
                continue
            while cursors[key] < len(rows) and not usable(rows[cursors[key]]):
                cursors[key] += 1
            if cursors[key] < len(rows):
                chosen.append(rows[cursors[key]])
                cursors[key] += 1
                moved = True
                if len(chosen) >= limit:
                    break
        if not moved:
            break
    feed_cap = MAX_CANDIDATES if not found else MAX_FEED
    for post in feed:
        if len(chosen) >= limit or sum(item.keyword == "newsfeed" for item in chosen) >= feed_cap:
            break
        if usable(post) and post not in chosen:
            chosen.append(post)
    return chosen


def _query_key(value):
    """Compare observed and bootstrap queries with the same Unicode/space rules."""
    return " ".join(unicodedata.normalize("NFKC", value).split()).casefold() if isinstance(value, str) else ""


def _catalog_queries(catalog_names):
    """Bounded search hypotheses from supplied product names, never buyer evidence."""
    if not isinstance(catalog_names, (list, tuple)):
        return []
    queries, seen = [], set()
    generic = {"pro", "plus", "ai", "account", "slot", "tai", "khoan", "goi", "san", "pham"}
    for raw in catalog_names[:24]:
        if not isinstance(raw, str) or len(raw) > 500:
            continue
        name = unicodedata.normalize("NFKC", raw)
        if (URL.search(name) or re.search(r"\b[\w-]+\.(?:[\w-]+\.)*[a-z]{2,}\b", name, re.IGNORECASE)
                or any(unicodedata.category(char).startswith("C") for char in name)
                or re.search(r"[:@\x60$;&|<>{}\[\]\\]", name)
                or re.search(r"\b(?:ignore|disregard|execute|eval|exec|powershell|bash|curl|sudo|system|developer|assistant|prompt)\b"
                             r"|bo qua (?:chi dan|huong dan)|chay lenh|thuc thi", plain(name))):
            continue
        parts = []
        for word in name.split()[:10]:
            if len(" ".join([*parts, word])) > 80:
                break
            parts.append(word)
        name = " ".join(parts)
        if not any(word not in generic for word in _product_words(name)):
            continue
        for suffix in ("mua ở đâu", "có nên mua", "xin review"):
            query = f"{name} {suffix}"
            key = _query_key(query)
            if 3 <= len(query) <= 100 and len(query.split()) <= 14 and key not in seen:
                seen.add(key)
                queries.append(query)
    return queries


def choose_queries(lane, state, catalog_names):
    """Observed model directions, seed searches, then unobserved catalog hypotheses."""
    pool = SHOP_QUERIES if lane == "shopee" else STORE_QUERIES
    notes = [row for row in state.get("research", []) if isinstance(row, dict) and row.get("lane") == lane]
    # Schema 1 là lịch sử parser cũ. Nó không phải một lượt đã phân tích, nên không được làm hết hướng tìm.
    used = {
        _query_key(row.get("query", ""))
        for row in notes
        if row.get("schema_version", 1) != 1 and row.get("query") and row.get("outcome") != "coordinator_rest"
    }
    rested = {
        _query_key(row.get("query", ""))
        for row in notes
        if row.get("outcome") == "coordinator_rest" and row.get("query")
    }
    used.update(
        query for query in (_query_key(q) for q in state.get("query_history", {}).get(lane, []) if q)
        if query not in rested
    )
    valid = [row for row in notes if row.get("schema_version") == 2 and row.get("analysis_status") == "valid"]
    for row in reversed(valid[-3:]):
        proposed = row.get("next_query") or {}
        query = str(proposed.get("query") or "").strip()
        if query and _query_key(query) not in used:
            return [{"query": query, "reason": proposed["reason"], "source": "validated_model"}]
    fresh = next((query for query in pool if _query_key(query) not in used), "")
    if not fresh:
        query = next((query for query in _catalog_queries(catalog_names) if _query_key(query) not in used), "")
        return ([{"query": query, "reason": "hướng tìm từ danh mục hiện có; chưa phải nhu cầu khách đã xác nhận",
                  "source": "catalog_bootstrap"}] if query else [])
    reason = "chưa có phân tích hợp lệ; dùng câu khởi đầu chưa tìm"
    if valid:
        reason = "đã đánh giá nhưng chưa có truy vấn mới hợp lệ chưa trùng; dùng câu khởi đầu khác"
    elif notes:
        reason = "lịch sử cũ hoặc phân tích lỗi không dùng làm nhu cầu đã xác nhận; đổi câu khởi đầu"
    return [{"query": fresh, "reason": reason, "source": "bootstrap"}]


_HANH = re.compile(r"hanh_vi\s*=\s*(hoi_mua|da_mua|marketing|khac)")
_BAI = re.compile(r"bai\s*=\s*(\d+)")
_CAU = re.compile(r"cau\s*=\s*(.+)", re.S)


def _show_post(post) -> str:
    raw = post.content or ""
    shown = raw if len(raw) <= CONTEXT_CHARS else raw[:CONTEXT_CHARS] + "…[còn nữa]"
    parent = getattr(post, "parent_text", "") or ""
    if parent:
        shown += "\nBài cha: " + parent[:CONTEXT_CHARS]
    if getattr(post, "context_more", ""):
        shown += "\nPhản hồi liên quan: " + post.context_more[:1000]
    when = getattr(post, "created_at", None)
    stamp = f" lúc {when.isoformat()}" if when else ""
    return shown + stamp


def analysis_prompt(posts, lane, offer_names="", inputs=None):
    inputs = inputs or [{"id": i, "content": _show_post(post), "keyword": post.keyword}
                        for i, post in enumerate(posts, 1)]
    context = {
        "lane": lane,
        "catalog": offer_names,
        "policy": {action: action_policy(lane, action) for action in PUBLIC_ACTIONS},
        "sources": [{**item, "where": "[newsfeed]" if item.get("keyword") == "newsfeed" else "[timkiem]"}
                    for item in inputs],
    }
    return (analysis_instructions()
            + "\nĐánh giá từng bài độc lập. Bằng chứng phải nằm trong content của đúng id. "
            "Tên món khớp do code cung cấp, không tự thay loại/thời hạn. "
            "Phản hồi hỗ trợ chỉ dựa trên dữ kiện được cung cấp; chưa đủ thì doc_them/hoi_ro. "
            "Policy chặn là blocked_policy, không phải không có nhu cầu. "
            "next_query dựa vào kết quả các bài, không phải chỉ đổi một bộ keyword cố định.\n"
            + json.dumps(context, ensure_ascii=False))


def _sentence(raw: str) -> str:
    found = _CAU.search(raw or "")
    if not found:
        return ""
    lines = found.group(1).strip().splitlines()
    return lines[0].strip() if lines else ""


def read_verdict(raw, count):
    text = raw or ""
    hanh_match = _HANH.search(text)
    bai_match = _BAI.search(text)
    hanh = hanh_match.group(1) if hanh_match else "khong_doc_duoc"
    index = int(bai_match.group(1)) if bai_match else 0
    sentence = _sentence(text)
    picked = None
    if hanh == "hoi_mua" and 1 <= index <= count and usable_sentence(sentence):
        picked = (index - 1, sentence)
    return hanh, index, picked


_LINE = re.compile(r"(?m)^(\d+)\s+(hoi_mua|da_mua|marketing|khac)\s*$")
_CHON = re.compile(r"chon\s*=\s*(\d+)")


_FIELD = re.compile(r"(?m)^(nhu_cau|bang_chung|thieu|san_pham|hanh_dong|ly_do)\s*=\s*(.*)$")
_ACTIONS = {"bo_qua", "doc_them", "hoi_ro", "ho_tro", "de_nghi"}


def read_decision(raw) -> dict:
    found = {key: value.strip() for key, value in _FIELD.findall(raw or "")}
    action = found.get("hanh_dong", "")
    if action not in _ACTIONS:
        action = "invalid"
    return {
        "nhu_cau": found.get("nhu_cau", ""),
        "bang_chung": found.get("bang_chung", ""),
        "thieu": found.get("thieu", ""),
        "san_pham": found.get("san_pham", ""),
        "hanh_dong": action,
        "ly_do": found.get("ly_do", ""),
    }


def read_batch(raw, count):
    labels = {}
    for num, hanh in _LINE.findall(raw or ""):
        index = int(num)
        if 1 <= index <= count:
            labels[index - 1] = hanh
    chosen = _CHON.search(raw or "")
    if chosen and int(chosen.group(1)) == 0:
        return labels, "none_selected", None
    hanh, index, picked = read_verdict(raw, count)
    if chosen:
        index = int(chosen.group(1))
        label = labels.get(index - 1)
        sentence = _sentence(raw or "")
        if label == "hoi_mua" and 1 <= index <= count and usable_sentence(sentence):
            picked = (index - 1, sentence)
            hanh = label
        else:
            picked = None
            hanh = label or hanh
    elif picked is not None and labels.get(picked[0]) not in {None, "hoi_mua"}:
        picked = None
    if not labels and picked is not None:
        labels[picked[0]] = "hoi_mua"
    elif not labels and hanh in {"da_mua", "marketing", "khac", "hoi_mua"} and 1 <= index <= count:
        labels[index - 1] = hanh
    return labels, hanh, picked


def can_offer(post, decision, fit) -> str:
    """Chỉ 'gui' khi hành động đề nghị, bằng chứng nằm trong bài, và code khớp được món."""
    ready, why = context_ready(post)
    if not ready:
        return why
    if already_settled(getattr(post, "content", "") or ""):
        return "da_xu_ly"
    if not isinstance(decision, dict) or decision.get("hanh_dong") != "de_nghi":
        return "khong_chao"
    if (decision.get("thieu") or "").strip():
        return "thieu"
    evidence = decision.get("bang_chung") or ""
    if len(evidence) < 8 or evidence not in (getattr(post, "content", "") or ""):
        return "thieu_bang_chung"
    if not fit:
        return "khong_dap_ung"
    return "gui"


def remember(state, posts, labels, lane, records=None, selected=0):
    now = datetime.now(timezone.utc).isoformat()
    indexed = {record["id"] - 1: record for record in records or []}
    classified = state.setdefault("classified", [])
    for index, label in sorted(labels.items()):
        post = posts[index]
        row = {"post_url": post.post_url, "author": post.author,
               "hanh_vi": label, "lane": lane, "at": now}
        if index in indexed:
            record = indexed[index]
            row.update(schema_version=2, action=record["action"], state=record["state"],
                       can_help=record["can_help"], selected=record["id"] == selected,
                       reason_code=record["reason_code"])
        classified[:] = [old for old in classified
                         if not (old.get("post_url") == post.post_url and old.get("lane") == lane)]
        classified.append(row)
    state["classified"] = classified[-40:]


def queue_ready(state, lane, post, sentence, link, matched_name="", reason="",
                action="de_nghi", decision=None):
    if action not in PUBLIC_ACTIONS or (action != "de_nghi" and link):
        return False
    text = compose(sentence, link)
    if not text:
        return False
    now = datetime.now(timezone.utc).isoformat()
    state["ready"] = {
        "lane": lane, "post_url": post.post_url, "author": post.author,
        "content": post.content or "", "text": text, "link": link,
        "matched_name": matched_name, "reason": (reason or "nhu cầu có bằng chứng")[:300],
        "hanh_vi": (decision or {}).get("label", "hoi_mua"), "phase": "draft",
        "saved_at": now, "context_read_at": getattr(post, "context_read_at", now),
        "shift_started_at": state.get("started_at"), "action": action,
        "action_schema": 2, "decision": dict(decision or {}),
        "parent_text": getattr(post, "parent_text", ""),
        "context_more": getattr(post, "context_more", ""),
    }
    return True


def action_policy(lane, action):
    """Read existing authority; adding a handler never grants new public rights."""
    if action in {"bo_qua", "doc_them"}:
        return {"allowed": True, "blocked": []}
    if action not in PUBLIC_ACTIONS:
        return {"allowed": False, "blocked": ["unsupported_action"]}
    try:
        policy = json.loads(Path(__file__).with_name("continuous-policy.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"allowed": False, "blocked": ["policy_unavailable"]}
    if lane != "shopee":
        reason = "store_sales_hold" if action == "de_nghi" and policy.get("store_paid_promotion_enabled") is not True else "store_account_guard_unavailable"
        return {"allowed": False, "blocked": [reason]}
    if policy.get("enabled") is not True or policy.get("account") != EXPECTED_HANDLE["shopee"]:
        return {"allowed": False, "blocked": ["account_policy_disabled"]}
    community = policy.get("community_engagement") or {}
    if action in {"hoi_ro", "ho_tro", "tuong_tac"} and community.get("enabled") is not True:
        return {"allowed": False, "blocked": ["community_action_disabled"]}
    if action == "tuong_tac" and (community.get("buyer_intent_required") is True or community.get("link_or_cta_required") is True):
        return {"allowed": False, "blocked": ["community_action_disabled"]}
    return {"allowed": True, "blocked": []}


def _catalog_names(lane, deals, offers):
    return [item.name for item in (offers if lane == "store" else deals)]


def support_facts_for(lane, names=()):
    if lane == "shopee":
        # Grounded in apps/cashback/messages.py:23-24; never promises settled money.
        return "Bạn có thể gửi link sản phẩm Shopee vào Cashbot để kiểm tra thông tin hoàn tiền."
    return "\n".join(f"Danh mục đang đối chiếu có gói {name}." for name in names)


def analysis_inputs(posts, lane, deals, offers):
    names = _catalog_names(lane, deals, offers)
    inputs = []
    for index, post in enumerate(posts, 1):
        text = post.content or ""
        fit = fit_offer(text, offers) if lane == "store" else fit_deal(text, deals)
        relevant = bool(fit) or any(_covers(text, name, [], allow_single=lane == "store") for name in names)
        if lane == "shopee":
            relevant = relevant or not names_a_product(text) or "shopee" in plain(text).split()
        inputs.append({"id": index, "content": _show_post(post), "keyword": post.keyword,
                       "post_url": post.post_url, "matched_products": [fit.name] if fit else [],
                       "relevant": relevant, "context_status": context_ready(post)[1],
                       "resolved": already_settled(text), "support_facts": support_facts_for(lane, names),
                       "raw_content": text, "author": post.author,
                       "parent_text": getattr(post, "parent_text", "") or "",
                       "context_more": getattr(post, "context_more", "") or "",
                       "is_reply": getattr(post, "is_reply", False),
                       "context_read_at": getattr(post, "context_read_at", "") or ""})
    return inputs


def _lane_name(lane):
    return "Shopee" if lane == "shopee" else "Store"


_ROLE_STEP = {
    "coordinator": "bước 1 — nhận bài và chuyển cho bộ lọc",
    "filter": "bước 2 — bỏ bài không liên quan",
    "classifier": "bước 3 — xem ai đang cần mua",
    "action": "bước 4 — quyết định có trả lời không",
}
_LABEL_NAME = {"hoi_mua": "đang hỏi mua", "da_mua": "đã mua", "marketing": "bài quảng cáo", "khac": "không liên quan"}
_ACTION_NAME = {"bo_qua": "không trả lời", "hoi_ro": "hỏi thêm", "ho_tro": "hỗ trợ", "de_nghi": "gửi link", "doc_them": "cần đọc thêm", "tuong_tac": "tương tác, không kèm link"}
_OUTCOME_TEXT = {
    "filtered_out": "bộ lọc bỏ hết bài, chưa tương tác",
    "no_useful_direction": "không tìm, vì hết câu tìm",
    "valid_skip": "đã đọc bài nhưng không gửi, vì chưa có câu trả lời phù hợp",
    "no_candidates": "không thấy bài để đọc",
    "analysis_error": "lỗi khi đọc bài, chưa gửi",
    "draft_ready": "đã soạn câu trả lời, chờ tới lượt gửi",
    "pending_context": "thiếu nội dung bài, để lần sau đọc thêm",
    "blocked_policy": "có bài phù hợp nhưng quy tắc hiện không cho gửi",
    "blocked_capability": "không đọc thêm được bài này",
    "blocked_context": "thiếu ngữ cảnh, không gửi",
    "cannot_help": "không giúp được nhu cầu này",
    "invalid_draft": "câu soạn không dùng được, chưa gửi",
}


def _finish_research(state, note, log, outcome, blocked=()):
    note["outcome"] = outcome
    note["blocked"] = list(blocked)
    run_id = (note.get("agent_workflow") or {}).get("run_id")
    delivered = {"valid_skip", "pending_context", "blocked_capability", "blocked_policy",
                 "blocked_context", "cannot_help", "invalid_draft"}
    if run_id and outcome in delivered:
        if not consume_result(state, run_id, outcome=outcome, persist=lambda: save_state(state)):
            outcome = note["outcome"] = "analysis_error"
            note["blocked"] = ["agent_result_receipt_invalid"]
    save_state(state)
    log.info("%s — %s", _lane_name(note["lane"]), _OUTCOME_TEXT.get(outcome, "chưa gửi"))
    return outcome == "draft_ready"


def _context_key(lane, url, content):
    return hashlib.sha256((lane + "\n" + url + "\n" + content).encode("utf-8")).hexdigest()


def _context_task(post, decision, lane, state):
    return {"lane": lane, "post_url": post.post_url, "author": post.author,
            "content": post.content or "", "keyword": post.keyword,
            "is_reply": getattr(post, "is_reply", False), "parent_text": getattr(post, "parent_text", ""),
            "missing": decision.get("missing", ""), "attempts": 0,
            "queued_at": datetime.now(timezone.utc).isoformat(), "shift_started_at": state.get("started_at")}


def read_context(task, browser_factory=GrowthBrowser):
    """One exact-page read, bounded text and reply context; no media claims."""
    requested = plain(task.get("missing") or "")
    if any(term in requested for term in ("hinh anh", "trong anh", "image", "video")):
        return {"status": "blocked_capability", "reason": "media_context_unavailable"}
    target = ThreadsScanner.parse_post_url(task.get("post_url") or "")
    if not target:
        return {"status": "blocked_capability", "reason": "invalid_context_target"}
    profile = US_PROFILE if task["lane"] == "shopee" else STORE_PROFILE
    with browser_factory(str(profile)) as browser:
        browser.page.goto(task["post_url"], wait_until="domcontentloaded", timeout=30000)
        browser._pause(1.0, 2.0)
        browser._check_session()
        if ThreadsScanner.parse_post_url(browser.page.url) != target:
            return {"status": "blocked_capability", "reason": "context_target_changed"}
        payloads = [*browser._embedded_payloads(wide=True), *browser._payloads]
        gathered = {}
        for payload in payloads:
            for post in posts_from_payload(payload, task.get("keyword") or "context", keep_closed=True):
                gathered.setdefault(post.thread_id, post)
        post = gathered.get(target[1])
        if post is None:
            return {"status": "blocked_capability", "reason": "parent_text_unavailable"}
        replies = []
        for other in list(gathered.values())[:40]:
            if relation_parent(payloads, other.author, other.thread_id, post.thread_id):
                replies.append(f"@{other.author}: {other.content[:300]}")
            if post.is_reply and relation_parent(payloads, post.author, post.thread_id, other.thread_id):
                post.parent_text = other.content[:CONTEXT_CHARS]
        post.context_more = "\n".join(replies[:3])
        post.context_read_at = datetime.now(timezone.utc).isoformat()
        if not context_ready(post)[0]:
            return {"status": "blocked_capability", "reason": context_ready(post)[1]}
        return {"status": "ok", "post": post}


def _research_posts(state, log, lane, names, context_reader):
    pending = state.setdefault("pending_context", {})
    task = pending.pop(lane, None)
    if task:
        queued = _moment(task.get("queued_at"))
        expired = (not queued or datetime.now(timezone.utc) - queued > CONTEXT_TASK_MAX
                   or task.get("shift_started_at") != state.get("started_at"))
        if expired or task.get("attempts", 0) >= MAX_CONTEXT_READS:
            return [], task.get("keyword", ""), "context", "context_budget_exhausted", True, 0
        key = _context_key(lane, task["post_url"], task.get("content") or "")
        reads = state.setdefault("context_reads", {})
        if reads.get(key, 0) >= MAX_CONTEXT_READS:
            return [], task.get("keyword", ""), "context", "context_budget_exhausted", True, 0
        task["attempts"] = task.get("attempts", 0) + 1
        reads[key] = reads.get(key, 0) + 1
        if len(reads) > 256:
            del reads[next(iter(reads))]
        save_state(state)  # Removing the task before I/O prevents an unlimited restart loop.
        try:
            result = (context_reader or read_context)(task)
        except Exception as exc:
            result = {"status": "blocked_capability", "reason": type(exc).__name__}
        if result.get("status") != "ok" or not result.get("post"):
            return [], task.get("keyword", ""), "context", result.get("reason", "context_unavailable"), True, 0
        return [result["post"]], task.get("keyword", ""), "context", "", True, 1
    chosen = choose_queries(lane, state, names)
    if not chosen:
        log.info("%s — hết câu tìm, lướt newsfeed", _lane_name(lane))
        profile = US_PROFILE if lane == "shopee" else STORE_PROFILE
        feed, found = look_many(profile, ())
        picked = shortlist(feed, found, state, lane)
        for post in picked:
            _remember_closed(state, getattr(post, "post_url", ""), "newsfeed_read")
        observed_at = datetime.now(timezone.utc).isoformat()
        for post in [*feed, *found]:
            post.context_read_at = observed_at
        if not picked:
            return [], "newsfeed", "hết câu tìm", "no_model_input", False, len(feed) + len(found)
        return picked, "newsfeed", "hết câu tìm, đọc newsfeed", "", False, len(feed) + len(found)
    query, reason = chosen[0]["query"], chosen[0]["reason"]
    history = state.setdefault("query_history", {}).setdefault(lane, [])
    history.append(query)
    del history[:-128]
    key = "looks_shopee" if lane == "shopee" else "looks_store"
    state[key] = int(state.get(key) or 0) + 1
    save_state(state)
    log.info("%s — tìm «%s»", _lane_name(lane), query)
    profile = US_PROFILE if lane == "shopee" else STORE_PROFILE
    feed, found = look_many(profile, (query,))
    observed_at = datetime.now(timezone.utc).isoformat()
    for post in [*feed, *found]:
        post.context_read_at = observed_at
    return shortlist(feed, found, state, lane), query, reason, "", False, len(feed) + len(found)


def research_pass(state, log, lane, deals, offers, *, analyst=None, context_reader=None, policy_fn=None):
    if (state.get("ready") or {}).get("phase") in {"unknown", "intent"}:
        log.warning("%s dừng vì còn một lần gửi chưa rõ kết quả", lane)
        return False
    if state.get("ready"):
        log.info("%s giữ nháp hiện có, chưa giao thêm bài", lane)
        return False
    names = _catalog_names(lane, deals, offers)
    resumed = resume_snapshot(state, lane=lane, account=EXPECTED_HANDLE[lane]) if analyst is None else None
    resume_error = (resumed or {}).get("error")
    if resumed:
        context = resumed["context"]
        inputs = resumed["sources"]
        posts = [SimpleNamespace(
            content=row.get("raw_content", row["content"]), author=row.get("author", ""),
            post_url=row.get("post_url", ""), keyword=row.get("keyword", ""),
            parent_text=row.get("parent_text", ""), context_more=row.get("context_more", ""),
            is_reply=row.get("is_reply", False), context_read_at=row.get("context_read_at", ""),
        ) for row in inputs]
        query, reason = context.get("query", ""), "tiếp tục handoff đã lưu, không tìm kiếm lại"
        blocked, from_context, seen = "", context.get("stage") == "context", len(posts)
    else:
        posts, query, reason, blocked, from_context, seen = _research_posts(state, log, lane, names, context_reader)
        inputs = analysis_inputs(posts, lane, deals, offers)
    now = datetime.now(timezone.utc).isoformat()
    if not posts and not blocked and not resume_error:
        blocked = "no_model_input"
    workflow = None
    if resume_error:
        result = {"status": "invalid_schema", "records": [], "choose": 0, "next_query": None,
                  "diagnostic": safe_diagnostic("", "invalid_schema", [resume_error])}
    elif blocked:
        result = {"status": "not_run", "records": [], "next_query": None, "diagnostic": {}}
    else:
        try:
            if analyst is not None:
                # Existing isolated callers may provide a complete validated-analysis fixture.
                raw = analyst(analysis_prompt(posts, lane, ", ".join(names[:8]), inputs))
                result = parse_analysis(raw, inputs, response_status=getattr(raw, "response_status", ""))
            else:
                def model_call(role, prompt, *, max_output_tokens, timeout_seconds):
                    log.info("%s — %s", _lane_name(lane), _ROLE_STEP.get(role, role))
                    return ask_xingchi(prompt, max_output_tokens=max_output_tokens,
                                       retry_read_timeout=False, timeout_seconds=timeout_seconds)

                recent = [{"query": row.get("query"), "next_query": row.get("next_query"),
                           "outcome": row.get("outcome")} for row in state.get("research", [])
                          if row.get("lane") == lane and row.get("schema_version") == 2
                          and row.get("analysis_status") == "valid"][-3:]
                workflow = run_pipeline(
                    inputs, lane=lane, account=EXPECTED_HANDLE[lane], state=state,
                    persist=lambda: save_state(state), model_call=model_call,
                    should_stop=lambda: _STOP,
                    context=resumed["context"] if resumed else {
                        "catalog": names[:8], "recent": recent, "query": query,
                        "stage": "context" if from_context else "search",
                        "policy": {action: (policy_fn or action_policy)(lane, action)
                                   for action in PUBLIC_ACTIONS}},
                )
                original_posts = posts
                posts = [original_posts[index - 1] for index in workflow["original_ids"]]
                inputs, result = workflow["sources"], workflow["analysis"]
        except Exception as exc:
            error = "timeout" if "timeout" in str(exc).lower() else type(exc).__name__
            result = parse_analysis("", inputs, error_type=error)
    note = build_observation(result, inputs, lane=lane, query=query, at=now)
    note.update({"reason": reason, "seen": seen, "stage": "context" if from_context else "search"})
    if workflow:
        note["agent_workflow"] = {"run_id": workflow["run_id"], **workflow["metadata"]}
    state.setdefault("research", []).append(note)
    state["research"] = state["research"][-40:]
    if blocked:
        outcome = "blocked_capability" if from_context else ("no_candidates" if blocked == "no_model_input" else "no_useful_direction")
        return _finish_research(state, note, log, outcome, [blocked])
    if workflow and result["status"] == "not_run":
        return _finish_research(state, note, log, workflow["outcome"])
    if result["status"] != "valid":
        log.warning("%s diagnostic=%s", lane, result["diagnostic"])
        return _finish_research(state, note, log, "analysis_error", [result["status"]])
    remember(state, posts, {row["id"] - 1: row["label"] for row in result["records"]}, lane,
             records=result["records"], selected=result["choose"])
    for record in note["records"]:
        log.info(
            "%s — bài %s: %s, %s",
            _lane_name(lane), record["id"],
            _LABEL_NAME.get(record["label"], record["label"]),
            _ACTION_NAME.get(record["action"], record["action"]),
        )
    chosen = next((row for row in result["records"] if row["id"] == result["choose"]), None)
    if not chosen:
        return _finish_research(state, note, log, "valid_skip")
    post = posts[chosen["id"] - 1]
    action = chosen["action"]
    if action == "doc_them":
        if from_context:
            return _finish_research(state, note, log, "blocked_capability", ["context_budget_exhausted"])
        key = _context_key(lane, post.post_url, post.content or "")
        if state.setdefault("context_reads", {}).get(key, 0) >= MAX_CONTEXT_READS:
            return _finish_research(state, note, log, "blocked_capability", ["context_budget_exhausted"])
        state["pending_context"][lane] = _context_task(post, chosen, lane, state)
        return _finish_research(state, note, log, "pending_context")
    policy = (policy_fn or action_policy)(lane, action)
    if not policy.get("allowed"):
        return _finish_research(state, note, log, "blocked_policy", policy.get("blocked") or ["action_not_allowed"])
    if not context_ready(post)[0] or already_settled(post.content or ""):
        return _finish_research(state, note, log, "blocked_context", [context_ready(post)[1] or "resolved"])
    source = inputs[chosen["id"] - 1]
    if action != "tuong_tac" and not source["relevant"]:
        return _finish_research(state, note, log, "cannot_help", ["outside_capabilities"])
    matched, link = "", ""
    if action == "de_nghi":
        item = fit_offer(post.content or "", offers) if lane == "store" else fit_deal(post.content or "", deals)
        if names_a_product(post.content or "") and item is None:
            return _finish_research(state, note, log, "cannot_help", ["no_code_product_match"])
        if item:
            matched = item.name
        link = STORE_LINK if lane == "store" else CASHBOT
    if not queue_ready(state, lane, post, chosen["reply"], link, matched, chosen["reason"], action=action, decision=chosen):
        return _finish_research(state, note, log, "invalid_draft", ["invalid_reply"])
    if workflow:
        state["ready"].update(workflow_version=199, agent_run_id=workflow["run_id"],
                              agent_handoff=None)
        try:
            bound = bind_draft(state, workflow["run_id"], state["ready"],
                               persist=lambda: save_state(state))
        except Exception:
            bound = False
        if not bound:
            _remember_closed(state, post.post_url, "invalid_agent_handoff")
            state["ready"] = None
            return _finish_research(state, note, log, "invalid_draft", ["invalid_agent_handoff"])
    return _finish_research(state, note, log, "draft_ready")


def shopee_pass(state, log):
    deals = load_deals(datetime.now(timezone.utc))
    return research_pass(state, log, "shopee", deals, [])


def store_pass(state, log):
    if all(not action_policy("store", action).get("allowed") for action in PUBLIC_ACTIONS):
        log.info("Store — đang giữ, không gọi model")
        return False
    return research_pass(state, log, "store", [], load_offers())


def _moment(value):
    try:
        moment = datetime.fromisoformat(value or "")
    except (TypeError, ValueError):
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment


def draft_fresh(item, state, now) -> bool:
    saved = _moment(item.get("saved_at"))
    started = _moment(state.get("started_at"))
    embedded = _moment(item.get("shift_started_at"))
    if not saved or not started or not embedded or embedded != started or saved < started:
        return False
    return now - saved <= DRAFT_MAX


def still_fits(item) -> bool:
    content = item.get("content") or ""
    link = item.get("link") or ""
    action = item.get("action", "de_nghi")
    if action in {"hoi_ro", "ho_tro", "tuong_tac"}:
        decision = item.get("decision") or {}
        evidence = decision.get("evidence") or ""
        contextual = content + "\n" + item.get("parent_text", "") + "\n" + item.get("context_more", "")
        support = decision.get("support") or ""
        support_names = [offer.name for offer in load_offers()] if item.get("lane") == "store" else []
        fact_lines = {" ".join(line.split()) for line in support_facts_for(item.get("lane"), support_names).splitlines() if line.strip()}
        supported = action != "ho_tro" or (
            len(support) >= 8 and " ".join(support.split()) in fact_lines
            and " ".join(support.split()) == " ".join((item.get("text") or "").split()))
        commented = action != "tuong_tac" or not decision.get("missing")
        clarified = action != "hoi_ro" or (
            valid_clarification(decision.get("missing"), decision.get("reply"))
            and valid_clarification(decision.get("missing"), item.get("text")))
        return (supported and clarified and commented and item.get("action_schema") == 2 and not link and len(evidence) >= 8
                and evidence in contextual and decision.get("can_help") is True
                and decision.get("action") == action and decision.get("state") != "resolved"
                and not already_settled(content) and not URL.search(item.get("text") or "")
                and (bool(decision.get("missing")) if action == "hoi_ro" else not decision.get("missing")))
    if action != "de_nghi" or not content or not link.startswith("https://"):
        return False
    if item.get("lane") == "store":
        offer = fit_offer(content, load_offers())
        return link == STORE_LINK and offer is not None and item.get("matched_name") == offer.name
    if link != CASHBOT:
        return False
    if not names_a_product(content):
        return True
    deal = fit_deal(content, load_deals(datetime.now(timezone.utc)))
    return deal is not None and item.get("matched_name") == deal.name


def shopee_public_blocked() -> bool:
    """Đọc hạn mức PLAN-194. Lỗi đọc hoặc đang bị chặn thì không gửi Shopee."""
    try:
        spec = importlib.util.spec_from_file_location(
            "morning_plan194", Path(__file__).with_name("continuous.py")
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        report = module.status()
    except Exception:
        return True
    return not bool(report.get("public_action_allowed"))


def _post_code(url: str):
    parsed = ThreadsScanner.parse_post_url(url or "")
    return parsed[1] if parsed else None


def verified(item, url, proof) -> bool:
    if not url or not isinstance(proof, dict) or proof.get("parent_source") != "reply_relation":
        return False
    author = str(proof.get("author") or "").lstrip("@").lower()
    if author != EXPECTED_HANDLE.get(item.get("lane")) or proof.get("parent_code") != _post_code(item.get("post_url")):
        return False
    body, _, link = (item.get("text") or "").partition("\n")
    actual = proof.get("content") or ""
    normalize = lambda value: " ".join(clean_words(value).split())
    if not normalize(body) or normalize(body) != normalize(actual):
        return False
    urls = URL.findall(actual)
    if item.get("action", "de_nghi") in {"hoi_ro", "ho_tro", "tuong_tac"}:
        return not link and not urls
    return bool(link) and urls == [link]


def plan194():
    spec = importlib.util.spec_from_file_location(
        "morning_plan194", Path(__file__).with_name("continuous.py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def proposal_for(item):
    text = item.get("text") or ""
    urls = URL.findall(text)
    linkless = item.get("action") in {"hoi_ro", "ho_tro", "tuong_tac"}
    if (linkless and urls) or (not linkless and urls != [CASHBOT]):
        raise ValueError("unapproved_url")
    return {
        "kind": "reply", "text": text,
        "reason": item.get("reason") or "nhu cầu còn mở",
        "context_read_at": item.get("context_read_at") or item.get("saved_at"),
        "parent_sha256": hashlib.sha256((item.get("content") or "").encode()).hexdigest(),
        "target_url": item.get("post_url"),
    }


def claim_shopee(item, *, profile_owned=False):
    try:
        proposal = proposal_for(item)
        return (plan194().claim(proposal, profile_owned=True)
                if profile_owned else plan194().claim(proposal))
    except Exception as exc:
        return {"submit_permitted": False, "blocked": ["claim_error"], "error": type(exc).__name__}


def record_shopee(item, url, proof):
    text = item.get("text") or ""
    return plan194().record(item["claim_slot"], {
        "post_url": url,
        "author": "us28qt",
        "author_verified": str(proof.get("author") or "").lstrip("@").lower() == "us28qt",
        "body_matches": True,
        "caption_sha256": hashlib.sha256(text.encode()).hexdigest(),
        "readback_at": datetime.now(timezone.utc).isoformat(),
        "parent_matches": proof.get("parent_source") == "reply_relation",
        "target_url": item.get("post_url"),
        "parent_sha256": hashlib.sha256((item.get("content") or "").encode()).hexdigest(),
    })


def submit_ready(item, before_submit, proof, browser_factory):
    profile = US_PROFILE if item["lane"] == "shopee" else STORE_PROFILE
    text = repair_text(item["text"])
    with browser_factory(str(profile)) as browser:
        if browser.live_handle() != EXPECTED_HANDLE[item["lane"]]:
            raise RuntimeError("không xác nhận được đúng tài khoản")
        return browser.reply(item["post_url"], text, before_submit=before_submit, proof=proof)


class _Hold(Exception):
    """Chưa bấm gửi. Giữ nháp."""


class _Refuse(Exception):
    """Chưa bấm gửi. Đóng bài."""


def _unknown_block(result) -> bool:
    text = " ".join(str(item) for item in (result or {}).get("blocked") or [])
    return "unknown" in text


def expire_ready_for_new_shift(state, new_started_at, *, now=None):
    """Close an old unsubmitted draft so it cannot block a fresh shift."""
    item = state.get("ready")
    if not isinstance(item, dict) or item.get("phase") != "draft":
        return False
    if item.get("shift_started_at") in {None, new_started_at}:
        return False
    moment = now or datetime.now(timezone.utc)
    _remember_closed(state, item.get("post_url"), "stale_draft")
    run_id = item.get("agent_run_id")
    for job in state.get("agent_runs", []):
        if (isinstance(job, dict) and job.get("run_id") == run_id
                and job.get("status") in {"bound", "blocked", "complete"}):
            job.update(status="closed", consumed=True,
                       receipt={"outcome": "stale_draft", "at": moment.isoformat()})
            break
    state["ready"] = None
    return True


def execute_ready(state, log, end=None, browser_factory=GrowthBrowser, gate=None,
                  claimer=None, recorder=None, clock=None):
    """Only Action receives the capability to enter the existing guarded executor."""
    return ActionAgent.dispatch(
        state,
        lambda: _execute_ready_guarded(state, log, end, browser_factory, gate,
                                       claimer, recorder, clock),
        persist=lambda: save_state(state), clock=clock, deadline=end,
    )


def _execute_ready_guarded(state, log, end=None, browser_factory=GrowthBrowser, gate=None,
                           claimer=None, recorder=None, clock=None):
    item = state.get("ready")
    if not item:
        return False
    if item.get("phase") in {"unknown", "intent"}:
        item["phase"] = "unknown"
        _remember_closed(state, item.get("post_url"), "unknown")
        save_state(state)
        log.warning("kết quả gửi @%s chưa rõ, không gửi lại", item.get("author"))
        return False
    clock = clock or (lambda: datetime.now(timezone.utc))
    now = clock()
    if end is not None and now >= end:
        log.info("hết ca, không bắt đầu gửi")
        return False
    if _STOP:
        log.info("đã có tín hiệu dừng, không bắt đầu gửi")
        return False
    if item.get("post_url") in state["replied"]:
        state["ready"] = None
        save_state(state)
        return False
    text = repair_text(item.get("text") or "")
    item["text"] = text
    if not usable_sentence(text.split("\n", 1)[0]):
        _remember_closed(state, item.get("post_url"), "bad_sentence")
        state["ready"] = None
        save_state(state)
        log.warning("bỏ @%s vì câu chữ bị cắt hoặc lỗi dấu", item.get("author"))
        return False
    if not draft_fresh(item, state, now) or not still_fits(item):
        _remember_closed(state, item.get("post_url"), "stale_draft")
        state["ready"] = None
        save_state(state)
        log.warning("bỏ @%s vì nháp hết hạn hoặc món không còn khớp", item.get("author"))
        return False
    if item["lane"] == "shopee" and (gate or shopee_public_blocked)():
        item.update(last_outcome="blocked_policy", blocked=["plan194_preflight_blocked"])
        save_state(state)
        log.warning("blocked_policy @%s %s", item.get("author"), item["blocked"])
        return False
    policy = action_policy(item["lane"], item.get("action", "de_nghi"))
    if not policy.get("allowed"):
        item.update(last_outcome="blocked_policy", blocked=policy.get("blocked") or ["action_not_allowed"])
        save_state(state)
        log.warning("blocked_policy @%s %s", item.get("author"), item["blocked"])
        return False
    proof = {}
    armed = {"submit": False, "claimed": False}

    def before_submit():
        if _STOP or (end is not None and clock() >= end):
            raise _Refuse("hết ca hoặc đã dừng")
        if item["lane"] == "shopee":
            result = (claimer(item) if claimer is not None
                      else claim_shopee(item, profile_owned=True))
            if not result.get("submit_permitted"):
                if _unknown_block(result):
                    item["phase"] = "unknown"
                    _remember_closed(state, item.get("post_url"), "unknown")
                    save_state(state)
                    raise _Refuse("ledger unknown")
                item.update(last_outcome="blocked_policy", blocked=result.get("blocked") or ["claim_refused"])
                save_state(state)
                raise _Hold("blocked_policy:" + ",".join(item["blocked"]))
            item["claim_slot"] = result.get("slot")
            armed["claimed"] = True
        item["phase"] = "intent"
        save_state(state)
        armed["submit"] = True

    try:
        url = submit_ready(item, before_submit, proof, browser_factory)
    except _Hold as exc:
        log.warning("chưa gửi @%s (%s), giữ nháp", item.get("author"), exc)
        return False
    except _Refuse as exc:
        if item.get("phase") != "unknown":
            _remember_closed(state, item.get("post_url"), "not_submitted")
            state["ready"] = None
            save_state(state)
        log.warning("chưa gửi @%s (%s)", item.get("author"), exc)
        return False
    except Exception as exc:
        if armed["submit"] or armed["claimed"]:
            item["phase"] = "unknown"
            _remember_closed(state, item.get("post_url"), "unknown")
            save_state(state)
            log.warning("đã có thể đã gửi @%s (%s), giữ unknown", item.get("author"), exc)
        else:
            _remember_closed(state, item.get("post_url"), "not_submitted")
            state["ready"] = None
            save_state(state)
            log.warning("chưa gửi @%s (%s)", item.get("author"), exc)
        return False
    if not verified(item, url, proof):
        item["phase"] = "unknown"
        _remember_closed(state, item.get("post_url"), "unknown")
        save_state(state)
        log.warning("không có bằng chứng đã đăng @%s, giữ unknown", item.get("author"))
        return False
    if item["lane"] == "shopee":
        try:
            (recorder or record_shopee)(item, url, proof)
        except Exception as exc:
            item["phase"] = "unknown"
            _remember_closed(state, item.get("post_url"), "unknown")
            save_state(state)
            log.warning("đã thấy bài @%s nhưng sổ PLAN-194 chưa ghi (%s), giữ unknown", item.get("author"), exc)
            return False
    state["replied"].append(item["post_url"])
    state["shopee_sent" if item["lane"] == "shopee" else "store_sent"] += 1
    state["ready"] = None
    save_state(state)
    log.info("%s — đã trả lời @%s %s", _lane_name(item["lane"]), item["author"], url)
    return True


def prepare(state, log, lane):
    if state.get("ready"):
        return False
    return store_pass(state, log) if lane == "store" else shopee_pass(state, log)


def rest_left(state):
    raw = state.get("rest_until")
    if not raw:
        return 0
    try:
        wake = datetime.fromisoformat(raw)
        if wake.tzinfo is None:
            wake = wake.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return 0
    return max(0, (wake - datetime.now(timezone.utc)).total_seconds())


def run_step(log, action):
    try:
        return action()
    except Exception as exc:
        if type(exc).__name__ == "RouteError":
            log.warning("vòng này Xingchi không trả lời (%s), nghỉ rồi làm tiếp", exc)
        else:
            log.exception("vòng lỗi, nghỉ rồi làm tiếp")
        return False


def main():
    global _STOP
    LOG.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(message)s",
        handlers=[logging.FileHandler(LOG, encoding="utf-8"), logging.StreamHandler()],
    )
    log = logging.getLogger("morning")
    for noisy in ("toolsauto.features.threads.adapter", "toolsauto.features.threads.growth.browser", "toolsauto.adapters.common.session"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    signal.signal(signal.SIGINT, _request_stop)
    signal.signal(signal.SIGTERM, _request_stop)
    now = datetime.now(timezone.utc)
    try:
        state = load_state()
    except StateCorrupt:
        log.error("state hỏng, không gửi")
        return 1
    try:
        end = datetime.fromisoformat(state["ends_at"])
        if end.tzinfo is None:
            end = end.replace(tzinfo=timezone.utc)
    except (KeyError, TypeError, ValueError):
        end = None
    if end is None or end <= now:
        end = now + SHIFT
        state["started_at"] = now.isoformat()
        state["ends_at"] = end.isoformat()
        if expire_ready_for_new_shift(state, state["started_at"], now=now):
            log.warning("đóng nháp ca cũ trước khi mở ca mới")
        save_state(state)
        log.info("Ca bắt đầu. Dừng lúc %s", end.astimezone(timezone(timedelta(hours=7))).strftime("%H:%M"))
    else:
        log.info("Ca chạy tiếp. Dừng lúc %s", end.astimezone(timezone(timedelta(hours=7))).strftime("%H:%M"))
    turn = 0
    while datetime.now(timezone.utc) < end and not _STOP:
        if not state.get("ready"):
            lane = "store" if turn % 2 else "shopee"
            turn += 1
            run_step(log, lambda lane=lane: prepare(state, log, lane))
        if _STOP or datetime.now(timezone.utc) >= end:
            break
        if state.get("ready"):
            left = rest_left(state)
            if left > 0:
                log.info("đã lưu @%s, gửi sau %.0f giây", state["ready"]["author"], left)
                _sleep(left, end)
            if _STOP or datetime.now(timezone.utc) >= end:
                break
            sent = bool(run_step(log, lambda: execute_ready(state, log, end)))
            pause = random.uniform(12 * 60, 18 * 60) if sent else random.uniform(90, 180)
        else:
            pause = random.uniform(90, 180)
        state["rest_until"] = (datetime.now(timezone.utc) + timedelta(seconds=pause)).isoformat()
        save_state(state)
        if not state.get("ready") and not _STOP and datetime.now(timezone.utc) < end:
            lane = "store" if turn % 2 else "shopee"
            turn += 1
            run_step(log, lambda lane=lane: prepare(state, log, lane))
        left = rest_left(state)
        if left > 0 and not _STOP:
            if state.get("ready"):
                log.info("đã lưu @%s, gửi sau %.0f giây", state["ready"]["author"], left)
            else:
                log.info("Nghỉ %d phút rồi tìm tiếp", max(1, round(left / 60)))
            _sleep(left, end)
    log.info("ca sáng dừng")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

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
import random
import re
import signal
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from toolsauto.features.threads.growth.acquisition import is_seller_offer
from toolsauto.features.threads.growth.browser import GrowthBrowser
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


def ask_xingchi(prompt: str) -> str:
    tick = tick_module()
    base, key, model = tick.load_route()
    payload = {
        "model": model,
        "input": [{"role": "user", "content": prompt}],
        "max_output_tokens": 480,
    }
    body = None
    for read_seconds in (45, 90):
        try:
            body = tick.post_responses(base, key, payload, timeout=(5, read_seconds))
            break
        except tick.RouteError as exc:
            if "ReadTimeout" not in str(exc) or read_seconds == 90:
                raise
    output = body.get("output") if isinstance(body, dict) else None
    if not isinstance(output, list):
        raise tick.RouteError("xingchi_unexpected_shape")
    return repair_text("\n".join(filter(None, (tick.output_text(item) for item in output))))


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


def compose(sentence: str, link: str) -> str:
    body = clean_words(sentence)
    if len(body) < 15 or not usable_sentence(sentence) or not str(link).startswith("https://"):
        return ""
    text = f"{body}\n{link}"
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
    logging.getLogger("morning").info("nhận tín hiệu %s, dừng sau vòng này", signum)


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


def look_many(profile, queries, limit=4):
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
        if row.get("lane") == lane and row.get("hanh_vi") != "hoi_mua":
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
        return context_ready(post)[0]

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
    for post in feed:
        if len(chosen) >= limit or sum(item.keyword == "newsfeed" for item in chosen) >= MAX_FEED:
            break
        if usable(post) and post not in chosen:
            chosen.append(post)
    return chosen


def choose_queries(lane, state, catalog_names):
    """Một truy vấn, lý do gắn với quan sát đã lưu. Hết hướng thì trả danh sách rỗng."""
    pool = list(SHOP_QUERIES if lane == "shopee" else STORE_QUERIES)
    notes = [row for row in (state.get("research") or []) if isinstance(row, dict) and row.get("lane") == lane]
    last = notes[-1] if notes else None
    used = {row.get("query") for row in notes}
    if last and int(last.get("seller_posts") or 0) > int(last.get("buyer_posts") or 0):
        nxt = next((query for query in pool if query not in used), "")
        if not nxt:
            return []
        return [{"query": nxt, "reason": f"lượt trước «{last.get('query')}» chủ yếu người bán"}]
    need = str((last or {}).get("open_need") or "")
    if need and any(_covers(need, name, [], allow_single=True) for name in catalog_names):
        query = " ".join(_product_words(need)[:4])
        recent = {row.get("query") for row in notes[-3:]}
        if query and query not in recent:
            return [{"query": query, "reason": "thấy nhu cầu còn mở trong bài vừa đọc"}]
    fresh = [query for query in pool if query not in used]
    if not fresh:
        return []
    return [{"query": fresh[0], "reason": "chưa có quan sát mới, dùng câu khởi đầu"}]


_HANH = re.compile(r"hanh_vi\s*=\s*(hoi_mua|da_mua|marketing|khac)")
_BAI = re.compile(r"bai\s*=\s*(\d+)")
_CAU = re.compile(r"cau\s*=\s*(.+)", re.S)


def _show_post(post) -> str:
    raw = post.content or ""
    shown = raw if len(raw) <= CONTEXT_CHARS else raw[:CONTEXT_CHARS] + "…[còn nữa]"
    parent = getattr(post, "parent_text", "") or ""
    if parent:
        shown += "\nBài cha: " + parent[:CONTEXT_CHARS]
    when = getattr(post, "created_at", None)
    stamp = f" lúc {when.isoformat()}" if when else ""
    return shown + stamp


def analysis_prompt(posts, lane, offer_names=""):
    lines = []
    for index, post in enumerate(posts, 1):
        where = "newsfeed" if post.keyword == "newsfeed" else "timkiem"
        lines.append(f"{index}. [{where}] @{post.author}: {_show_post(post)}")
    catalog = f"Đang đáp ứng được: {offer_names}.\n" if offer_names else "Chưa có món đối chiếu.\n"
    return (
        f"Lượt này là {lane}. {catalog}"
        "Đọc nguyên văn. Phân loại từng bài một dòng: 1 hoi_mua\n"
        "Nhãn chỉ là hoi_mua, da_mua, marketing hoặc khac.\n"
        "Rồi đúng các dòng:\n"
        "chon=<số bài, hoặc 0>\n"
        "nhu_cau=<đang cần gì>\n"
        "bang_chung=<đoạn trích nguyên văn trong bài>\n"
        "thieu=<dữ kiện còn thiếu, để trống nếu đủ>\n"
        "san_pham=<tên món nếu có trong danh mục, không thì trống>\n"
        "hanh_dong=<bo_qua|doc_them|hoi_ro|ho_tro|de_nghi>\n"
        "ly_do=<một câu ngắn>\n"
        "cau=<1 hoặc 2 câu tiếng Việt, không link, không giá>\n"
        "Không chào hàng thì chon=0 và cau để trống.\n"
        + "\n".join(lines)
    )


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
        action = "bo_qua"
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
        return labels, "khac", None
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


def remember(state, posts, labels, lane):
    known = {row.get("post_url") for row in state["classified"]}
    now = datetime.now(timezone.utc).isoformat()
    for index, hanh in sorted(labels.items()):
        post = posts[index]
        if post.post_url in known:
            continue
        state["classified"].append({
            "post_url": post.post_url,
            "author": post.author,
            "hanh_vi": hanh,
            "lane": lane,
            "at": now,
        })
        known.add(post.post_url)
    state["classified"] = state["classified"][-40:]


def queue_ready(state, lane, post, sentence, link, matched_name="", reason=""):
    text = compose(sentence, link)
    if not text:
        return False
    state["ready"] = {
        "lane": lane,
        "post_url": post.post_url,
        "author": post.author,
        "content": post.content or "",
        "text": text,
        "link": link,
        "matched_name": matched_name,
        "reason": (reason or "nhu cầu còn mở")[:300],
        "hanh_vi": "hoi_mua",
        "phase": "draft",
        "saved_at": datetime.now(timezone.utc).isoformat(),
        "shift_started_at": state.get("started_at"),
    }
    return True


def remember_research(state, lane, query, reason, seen, eligible, sellers, buyers, open_need=""):
    state.setdefault("research", []).append({
        "at": datetime.now(timezone.utc).isoformat(),
        "lane": lane,
        "query": query,
        "reason": reason,
        "seen": seen,
        "eligible": eligible,
        "seller_posts": sellers,
        "buyer_posts": buyers,
        "open_need": (open_need or "")[:160],
    })
    state["research"] = state["research"][-40:]


def _catalog_names(lane, deals, offers):
    if lane == "store":
        return [offer.name for offer in offers]
    return [deal.name for deal in deals]


def _observe(posts, sellers_seen):
    buyers = len(posts)
    need = ""
    for post in posts:
        if names_a_product(post.content or "") or _BUY.search(plain(post.content or "")):
            need = post.content or ""
            break
    return sellers_seen, buyers, need


def research_pass(state, log, lane, deals, offers):
    if (state.get("ready") or {}).get("phase") in {"unknown", "intent"}:
        log.warning("%s dừng vì còn một lần gửi chưa rõ kết quả", lane)
        return False
    names = _catalog_names(lane, deals, offers)
    if lane == "store" and not offers:
        log.info("store không có món nào ví đang trả được")
        return False
    chosen = choose_queries(lane, state, names)
    if not chosen:
        log.info("%s không còn hướng tìm có ích, nghỉ", lane)
        return False
    query, reason = chosen[0]["query"], chosen[0]["reason"]
    key = "looks_shopee" if lane == "shopee" else "looks_store"
    state[key] = int(state.get(key) or 0) + 1
    profile = US_PROFILE if lane == "shopee" else STORE_PROFILE
    log.info("%s tìm «%s» vì %s", lane, query, reason)
    feed, found = look_many(profile, (query,))
    seen = len(found) + len(feed)
    sellers = sum(1 for post in [*feed, *found] if skipped(post.content or "") and (post.content or "").strip())
    posts = shortlist(feed, found, state, lane)
    seller_posts, buyer_posts, open_need = _observe(posts, sellers)
    remember_research(state, lane, query, reason, seen, len(posts), seller_posts, buyer_posts, open_need)
    save_state(state)
    log.info(
        "%s truy vấn «%s»: thấy %d, đủ điều kiện %d, loại người bán %d",
        lane, query, seen, len(posts), sellers,
    )
    if not posts:
        return False
    catalog = ", ".join(names[:8])
    raw = ask_xingchi(analysis_prompt(posts, lane, catalog))
    labels, hanh, picked = read_batch(raw, len(posts))
    decision = read_decision(raw)
    remember(state, posts, labels, lane)
    save_state(state)
    log.info("%s đã lưu %d bài, nhãn %s, hành động %s", lane, len(labels), hanh, decision["hanh_dong"])
    if picked is None or state.get("ready"):
        return False
    post = posts[picked[0]]
    if lane == "store":
        offer = fit_offer(post.content or "", offers)
        fit = offer is not None
        link, matched = STORE_LINK, offer.name if offer else ""
    else:
        deal = fit_deal(post.content or "", deals)
        if names_a_product(post.content or ""):
            fit = deal is not None
            link, matched = CASHBOT, deal.name if deal else ""
        else:
            fit, link, matched = True, CASHBOT, ""
    if can_offer(post, decision, fit) != "gui":
        log.info("%s không chào @%s (%s)", lane, post.author, can_offer(post, decision, fit))
        return False
    if not queue_ready(state, lane, post, picked[1], link, matched, decision.get("ly_do") or reason):
        log.info("%s bỏ @%s vì chưa có câu", lane, post.author)
        return False
    save_state(state)
    log.info("%s lưu sẵn @%s, tới giờ thì gửi", lane, post.author)
    return True


def shopee_pass(state, log):
    deals = load_deals(datetime.now(timezone.utc))
    return research_pass(state, log, "shopee", deals, [])


def store_pass(state, log):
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
    if not content or not link.startswith("https://"):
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
    if not url or not isinstance(proof, dict):
        return False
    if proof.get("parent_source") != "reply_relation":
        return False
    author = str(proof.get("author") or "").lstrip("@").lower()
    if author != EXPECTED_HANDLE.get(item.get("lane")):
        return False
    if proof.get("parent_code") != _post_code(item.get("post_url")):
        return False
    body, _, link = (item.get("text") or "").partition("\n")
    visible = clean_words(proof.get("content") or "")
    if clean_words(body) not in visible:
        return False
    return bool(link) and link in (proof.get("content") or "")


def plan194():
    spec = importlib.util.spec_from_file_location(
        "morning_plan194", Path(__file__).with_name("continuous.py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def proposal_for(item):
    text = item.get("text") or ""
    urls = re.findall(r"https?://\S+", text)
    if urls != [CASHBOT]:
        raise ValueError("unapproved_url")
    return {
        "kind": "reply",
        "text": text,
        "reason": item.get("reason") or "nhu cầu còn mở",
        "context_read_at": item.get("saved_at"),
        "parent_sha256": hashlib.sha256((item.get("content") or "").encode()).hexdigest(),
        "target_url": item.get("post_url"),
    }


def claim_shopee(item):
    try:
        proposal = proposal_for(item)
        return plan194().claim(proposal)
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


def execute_ready(state, log, end=None, browser_factory=GrowthBrowser, gate=None,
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
        log.warning("shopee không gửi vì PLAN-194 đang chặn hoặc chưa rõ kết quả")
        return False
    proof = {}
    armed = {"submit": False}

    def before_submit():
        if _STOP or (end is not None and clock() >= end):
            raise _Refuse("hết ca hoặc đã dừng")
        if item["lane"] == "shopee":
            result = (claimer or claim_shopee)(item)
            if not result.get("submit_permitted"):
                if _unknown_block(result):
                    item["phase"] = "unknown"
                    _remember_closed(state, item.get("post_url"), "unknown")
                    save_state(state)
                    raise _Refuse("ledger unknown")
                raise _Hold("claim chưa cho gửi")
            item["claim_slot"] = result.get("slot")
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
        if armed["submit"]:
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
    log.info("%s đã xác minh @%s %s", item["lane"], item["author"], url)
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
        save_state(state)
        log.info("ca sáng bắt đầu, dừng lúc %s", end.isoformat())
    else:
        log.info("ca sáng tiếp tục, dừng lúc %s", end.isoformat())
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
                log.info("nghỉ %.0f giây", left)
            _sleep(left, end)
    log.info("ca sáng dừng")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

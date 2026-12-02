"""Trình duyệt Threads cho Growth Agent: tìm bài mới theo từ khóa + đăng reply (PLAN-158).

Dùng lại ``ThreadsAdapter`` (mở profile, nhận diện checkpoint / mất đăng nhập, selector ô soạn + nút Đăng).
Lấy bài ưu tiên từ JSON mà trang tải về (``thread_items`` → code / user.username / caption.text / taken_at),
DOM chỉ là dự phòng. Gặp checkpoint → ``ThreadsSessionInvalidError``; KHÔNG thử vượt.
Luôn đóng trình duyệt trong ``finally`` (dùng ``with GrowthBrowser(...) as b``).
"""

from __future__ import annotations

import json
import logging
import random
import re
import time
from datetime import datetime, timezone
from typing import Any, Callable, Iterable, List, Optional

from app.features.threads.adapter import ThreadsAdapter, ThreadsSessionInvalidError
from app.features.threads.growth.scanner import THREADS_HOST, ScannedPost, ThreadsScanner

logger = logging.getLogger(__name__)

COMPOSER_PROMPT_RE = re.compile(r"^(What[’']s new\?|Có gì mới\?)$")
POST_BUTTON_RE = re.compile(r"^(Post|Đăng)$")
POSTED_TOAST_RE = re.compile(r"^(Posted|Đã đăng)$")

REPLY_BUTTON_SELECTORS = (
    'svg[aria-label="Reply"]',
    'svg[aria-label="Trả lời"]',
    'div[role="button"]:has(svg[aria-label="Reply"])',
    'div[role="button"]:has(svg[aria-label="Trả lời"])',
)
INLINE_REPLY_SELECTORS = (
    'div[role="textbox"][aria-placeholder^="Reply to"]',
    'div[role="textbox"][aria-placeholder^="Trả lời"]',
    'div[contenteditable="true"][aria-placeholder^="Reply to"]',
)
# Nút gửi: chữ Post / Đăng (hộp thoại) hoặc mũi tên tròn svg aria-label="Reply" (ô reply dưới bài, 06/11).
_POST_LABEL_XPATH = (
    "normalize-space(.)='Post' or normalize-space(.)='Đăng'"
    " or .//*[local-name()='svg'][@aria-label='Reply' or @aria-label='Trả lời']"
)
OWN_POST_LOOKUPS = 6  # 17/11: bài feed chậm / XHR trễ — thử lại nhiều hơn trước khi kết luận fail

DIALOG_POST_SELECTORS = (
    'div[role="dialog"] div[role="button"]:has-text("Post")',
    'div[role="dialog"] div[role="button"]:has-text("Đăng")',
    'div[role="dialog"] button:has-text("Post")',
    'div[role="dialog"] button:has-text("Đăng")',
)

# DOM dự phòng: mỗi bài là một khối có link /@user/post/<code> chứa <time>.
_DOM_EXTRACT_JS = """
() => {
  const out = [];
  const seen = new Set();
  for (const t of document.querySelectorAll('a[href*="/post/"] time')) {
    const a = t.closest('a');
    const href = a ? a.getAttribute('href') : '';
    if (!href || seen.has(href)) continue;
    seen.add(href);
    let box = a;
    for (let i = 0; i < 12 && box && box.parentElement; i++) {
      box = box.parentElement;
      if (box.getAttribute && box.getAttribute('data-pressable-container') === 'true') break;
    }
    out.push({href, datetime: t.getAttribute('datetime') || '', text: box ? box.innerText : ''});
  }
  return out;
}
"""


def _as_dt(value: Any) -> Optional[datetime]:
    if value in (None, ""):
        return None
    try:
        if isinstance(value, (int, float)) or str(value).isdigit():
            return datetime.fromtimestamp(int(value), tz=timezone.utc)
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (ValueError, OverflowError, OSError):
        return None


def _int(value: Any) -> int:
    try:
        return max(int(value or 0), 0)
    except (TypeError, ValueError):
        return 0


def posts_from_payload(payload: Any, keyword: str, keep_closed: bool = False) -> List[ScannedPost]:
    """Đi khắp JSON, nhặt mọi nút giống bài Threads: có ``code`` + ``user.username`` + ``caption.text``.

    ``keep_closed`` = giữ cả bài khoá reply — dùng khi tìm bài của chính mình (trang cá nhân trả ``can_reply: False``
    cho bài của mình, 12/11: bài riêng lên trang mà bị báo «không thấy bài»).
    """
    found: dict[str, ScannedPost] = {}

    def visit(node: Any) -> None:
        if isinstance(node, dict):
            user = node.get("user")
            caption = node.get("caption")
            code = node.get("code")
            if isinstance(code, str) and isinstance(user, dict) and user.get("username"):
                text = caption.get("text") if isinstance(caption, dict) else None
                info = node.get("text_post_app_info") or {}
                # Bài khoá reply / mình đã reply rồi → bỏ.
                closed = not keep_closed and (info.get("can_reply") is False or info.get("has_viewer_replied") is True)
                if text and code not in found and not closed:
                    author = str(user["username"])
                    found[code] = ScannedPost(
                        thread_id=code,
                        post_url=f"{THREADS_HOST}/@{author}/post/{code}",
                        author=author,
                        content=str(text),
                        keyword=keyword,
                        created_at=_as_dt(node.get("taken_at")),
                        is_reply=bool(info.get("is_reply")),
                        likes=_int(node.get("like_count")),
                        replies=_int(info.get("direct_reply_count")),
                        author_followers=_int(user.get("follower_count")),
                    )
            for v in node.values():
                visit(v)
        elif isinstance(node, list):
            for v in node:
                visit(v)

    visit(payload)
    return list(found.values())


def parent_code_from_relation(node, target_code):
    """Mã bài cha chỉ khi payload của reply trỏ tới đúng bài. Không lấy từ URL trang đang mở."""
    if not isinstance(node, dict) or not target_code:
        return None
    info = node.get("text_post_app_info") if isinstance(node.get("text_post_app_info"), dict) else {}
    refs = []
    for owner in (node, info):
        for key in ("reply_to_id", "reply_to_media_id", "reply_to_post", "replied_to_post"):
            value = owner.get(key)
            values = [value] if not isinstance(value, dict) else [value.get(item) for item in ("code", "id", "pk")]
            for item in values:
                if item is not None and re.fullmatch(r"[A-Za-z0-9_-]{1,80}", str(item)):
                    refs.append(str(item))
    return target_code if target_code in refs else None


def relation_parent(payloads, author, code, target_code):
    author = (author or "").lower()

    def walk(node):
        if isinstance(node, dict):
            user = node.get("user") if isinstance(node.get("user"), dict) else {}
            if node.get("code") == code and str(user.get("username") or "").lower() == author:
                parent = parent_code_from_relation(node, target_code)
                if parent:
                    return parent
            for value in node.values():
                found = walk(value)
                if found:
                    return found
        elif isinstance(node, list):
            for value in node:
                found = walk(value)
                if found:
                    return found
        return None

    for payload in payloads:
        found = walk(payload)
        if found:
            return found
    return None


def posts_from_dom_rows(rows: Iterable[dict], keyword: str) -> List[ScannedPost]:
    posts: List[ScannedPost] = []
    for row in rows:
        parsed = ThreadsScanner.parse_post_url(row.get("href", ""))
        if not parsed:
            continue
        author = parsed[0]
        # innerText khối bài: dòng đầu = tên, dòng thời gian ngắn ("2h", "3 giờ") — bỏ các dòng ≤ 3 ký tự + tên.
        lines = [ln.strip() for ln in str(row.get("text", "")).splitlines() if ln.strip()]
        body = [ln for ln in lines if ln != author and len(ln) > 3]
        if not body:
            continue
        post = ThreadsScanner.parse_thread_element(
            author, "\n".join(body), row["href"], keyword, _as_dt(row.get("datetime"))
        )
        if body[0].lower().startswith(("replying to", "đang trả lời", "trả lời")):
            post.is_reply = True
            post.content = "\n".join(body[1:]) or post.content
        posts.append(post)
    return posts


def replies_to_me(payload: Any, me: str) -> List[ScannedPost]:
    """Reply mà người khác gửi THẲNG cho ``me`` (``reply_to_author`` = mình) và mình chưa trả lời lại."""
    me = (me or "").lstrip("@").lower()
    found: dict[str, ScannedPost] = {}

    def visit(node: Any) -> None:
        if isinstance(node, dict):
            user, code = node.get("user"), node.get("code")
            if isinstance(code, str) and isinstance(user, dict) and user.get("username"):
                info = node.get("text_post_app_info") or {}
                target = ((info.get("reply_to_author") or {}).get("username") or "").lower()
                author = str(user["username"])
                text = (node.get("caption") or {}).get("text") if isinstance(node.get("caption"), dict) else None
                if (me and target == me and author.lower() != me and text and code not in found
                        and info.get("has_viewer_replied") is not True and info.get("can_reply") is not False):
                    found[code] = ScannedPost(
                        thread_id=code, post_url=f"{THREADS_HOST}/@{author}/post/{code}", author=author,
                        content=str(text), keyword="", created_at=_as_dt(node.get("taken_at")), is_reply=True,
                    )
            for v in node.values():
                visit(v)
        elif isinstance(node, list):
            for v in node:
                visit(v)

    visit(payload)
    return list(found.values())


class GrowthBrowser:
    """Bọc ``ThreadsAdapter`` (Playwright sync). Dùng: ``with GrowthBrowser(profile) as b: ...``."""

    def __init__(self, profile_path: str, adapter_factory: Callable[[], ThreadsAdapter] = ThreadsAdapter):
        self.profile_path = profile_path
        self.adapter = adapter_factory()
        self._payloads: list[Any] = []

    # ── vòng đời ───────────────────────────────────────────────
    def __enter__(self) -> "GrowthBrowser":
        if not self.adapter.open_session(self.profile_path):
            raise ThreadsSessionInvalidError("Không mở được trình duyệt Threads")
        try:
            self._check_session()
            self.adapter.page.on("response", self._capture)
        except BaseException:
            # Lỗi trong __enter__ thì __exit__ KHÔNG chạy: phải tự đóng, không thì Playwright kẹt lại vòng lặp của nó
            # trong luồng → mọi lần mở sau báo «Sync API inside the asyncio loop» (14/11: checkpoint @us28qt 09:40
            # làm cả @anlinh bị tự tắt oan).
            self.adapter.close_session()
            raise
        return self

    def __exit__(self, *exc) -> None:
        self.adapter.close_session()

    @property
    def page(self):
        return self.adapter.page

    def live_handle(self) -> Optional[str]:
        """Handle đang đăng nhập trên trang, không dùng cache trong profile."""
        found = self.adapter._discover_own_handle()
        return (found or "").lstrip("@").lower() or None

    def own_handle(self) -> Optional[str]:
        return (self.adapter._own_handle or "").lstrip("@").lower() or None

    def _check_session(self) -> None:
        if self.adapter._page_needs_login():
            raise ThreadsSessionInvalidError(f"Mất đăng nhập / checkpoint ({self.page.url})")

    def _capture(self, response) -> None:
        try:
            ctype = (response.headers or {}).get("content-type", "")
            if "json" not in ctype and "graphql" not in response.url:
                return
            text = response.text()
            # GraphQL Threads đôi khi trả nhiều dòng JSON nối nhau.
            for chunk in text.splitlines() if "\n" in text else [text]:
                chunk = chunk.strip()
                if chunk.startswith("for (;;);"):
                    chunk = chunk[len("for (;;);"):]
                if chunk[:1] in "{[":
                    self._payloads.append(json.loads(chunk))
        except Exception:
            pass  # ảnh / stream / body đã giải phóng

    def _embedded_payloads(self, wide: bool = False, *, strict: bool = False) -> list[Any]:
        try:
            raw = self.page.eval_on_selector_all(
                'script[type="application/json"]', "els => els.map(e => e.textContent)"
            )
        except Exception:
            if strict:
                raise
            return []
        out = []
        for txt in raw or []:
            # Trang tìm kiếm / ẩn danh: bài nằm trong khối có ``thread_items``. Đã đăng nhập, trang một bài nhúng các
            # reply trong khối KHÔNG có ``thread_items`` (PLAN-167: lỗi bỏ sót người trả lời #646) → ``wide`` nhận cả
            # khối có ``text_post_app_info``. Trang tìm kiếm giữ hẹp (không lẫn bài gợi ý ngoài từ khoá).
            if txt and ("thread_items" in txt or (wide and "text_post_app_info" in txt)):
                try:
                    out.append(json.loads(txt))
                except ValueError:
                    if strict:
                        raise
                    continue
        return out

    def _pause(self, lo: float, hi: float) -> None:
        self.page.wait_for_timeout(int(random.uniform(lo, hi) * 1000))

    # ── tìm bài ────────────────────────────────────────────────
    def search_recent(self, keyword: str, limit: int = 10, max_scrolls: int = 4, top: bool = False) -> List[ScannedPost]:
        """Tìm bài theo từ khóa — tab «Mới nhất», hoặc «Hàng đầu» khi ``top=True``."""
        self._payloads.clear()
        self.page.goto(ThreadsScanner.build_search_url(keyword, top=top), wait_until="domcontentloaded", timeout=60000)
        self._pause(3.0, 5.0)
        self._check_session()

        posts: dict[str, ScannedPost] = {}

        def harvest() -> None:
            for payload in [*self._embedded_payloads(), *self._payloads]:
                for p in posts_from_payload(payload, keyword):
                    posts.setdefault(p.thread_id, p)
            if not posts:
                try:
                    rows = self.page.evaluate(_DOM_EXTRACT_JS)
                except Exception:
                    rows = []
                for p in posts_from_dom_rows(rows, keyword):
                    posts.setdefault(p.thread_id, p)

        harvest()
        for _ in range(max_scrolls):
            if len(posts) >= limit:
                break
            self.page.mouse.wheel(0, random.randint(1400, 2200))
            self._pause(1.8, 3.2)
            harvest()

        me = self.own_handle()
        result = [p for p in posts.values() if not me or p.author.lower() != me]
        logger.info("growth.search %r%s → %d bài", keyword, " (hàng đầu)" if top else "", len(result))
        return result[:limit]

    def read_feed(self, limit: int = 6, max_scrolls: int = 1) -> List[ScannedPost]:
        """Đọc newsfeed trang chủ, cùng cách lấy bài với tìm kiếm."""
        self._payloads.clear()
        self.page.goto(f"{THREADS_HOST}/", wait_until="domcontentloaded", timeout=60000)
        self._pause(3.0, 5.0)
        self._check_session()
        posts: dict[str, ScannedPost] = {}

        def harvest() -> None:
            for payload in [*self._embedded_payloads(wide=True), *self._payloads]:
                for post in posts_from_payload(payload, "newsfeed"):
                    posts.setdefault(post.thread_id, post)
            if not posts:
                try:
                    rows = self.page.evaluate(_DOM_EXTRACT_JS)
                except Exception:
                    rows = []
                for post in posts_from_dom_rows(rows, "newsfeed"):
                    posts.setdefault(post.thread_id, post)

        harvest()
        for _ in range(max_scrolls):
            if len(posts) >= limit:
                break
            self.page.mouse.wheel(0, random.randint(1400, 2200))
            self._pause(1.8, 3.2)
            harvest()
        me = self.own_handle()
        result = [
            post for post in posts.values()
            if (not me or post.author.lower() != me) and not post.is_reply
        ]
        logger.info("growth.feed → %d bài", len(result))
        return result[:limit]

    # ── trả lời lại / bài riêng (PLAN-159) ─────────────────────
    def replies_to_me(self, reply_url: str) -> List[ScannedPost]:
        """Mở reply của mình, lấy các reply người khác gửi cho mình."""
        me = self.own_handle()
        if not me:
            return []
        self._payloads.clear()
        self.page.goto(reply_url, wait_until="domcontentloaded", timeout=60000)
        self._pause(3.0, 5.0)
        self._check_session()
        self.page.mouse.wheel(0, random.randint(900, 1500))
        self._pause(1.5, 2.5)
        found: dict[str, ScannedPost] = {}
        for payload in [*self._embedded_payloads(wide=True), *self._payloads]:
            for p in replies_to_me(payload, me):
                found.setdefault(p.thread_id, p)
        return list(found.values())

    def _dismiss_blocking_ui(self) -> None:
        """Đóng overlay / cookie / hộp thoại chắn nút New thread (14–16/11: ``__fb-light-mode`` chặn click)."""
        pg = self.page
        for sel in (
            '[aria-label="Close"]',
            '[aria-label="Đóng"]',
            'div[role="dialog"] [aria-label="Close"]',
            'div[role="dialog"] [aria-label="Đóng"]',
        ):
            try:
                loc = pg.locator(sel).first
                if loc.count() and loc.is_visible():
                    loc.click(timeout=2000, force=True)
                    self._pause(0.4, 0.8)
            except Exception:
                pass
        try:
            pg.keyboard.press("Escape")
            self._pause(0.3, 0.6)
        except Exception:
            pass

    @staticmethod
    def _own_text_needles(text: str) -> list[str]:
        """Chuỗi ngắn để khớp bài vừa đăng — tránh lệch vì Threads đổi xuống dòng / rút URL.

        Ưu tiên dòng đầu (không URL), rồi 24 ký tự đầu toàn bài đã gộp khoảng trắng.
        """
        raw = (text or "").strip()
        lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
        first = next((ln for ln in lines if not re.search(r"https?://|t\.me/|s\.shopee", ln, re.I)), lines[0] if lines else "")
        first = re.sub(r"https?://\S+|t\.me/\S+", "", first).strip()
        collapsed = " ".join(raw.split())
        needles: list[str] = []
        for cand in (first[:28], collapsed[:24], first[:18]):
            cand = " ".join(cand.split()).strip()
            if len(cand) >= 10 and cand not in needles:
                needles.append(cand)
        return needles

    def _content_matches_own(self, content: str, text: str) -> bool:
        hay = " ".join((content or "").split())
        if not hay:
            return False
        return any(n.lower() in hay.lower() or hay.lower().startswith(n.lower()) for n in self._own_text_needles(text))

    def _wait_composer_box(self, timeout_s: float = 8.0):
        """Chờ hộp soạn (dialog + textbox) xuất hiện sau khi bấm New thread."""
        pg = self.page
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            dialog = pg.locator('div[role="dialog"]:has(div[role="textbox"][contenteditable="true"])').last
            box = dialog.locator('div[role="textbox"][contenteditable="true"]').first
            if dialog.count() and box.count() and box.is_visible():
                return dialog, box
            box = pg.locator('div[role="dialog"] div[role="textbox"][contenteditable="true"]').last
            if box.count() and box.is_visible():
                return pg.locator('div[role="dialog"]').last, box
            self._pause(0.4, 0.7)
        return None, None

    def _open_composer(self):
        """Mở hộp soạn bài mới → locator ô textbox. Thử New thread (force) rồi «What’s new?»."""
        pg = self.page
        self._dismiss_blocking_ui()
        opener = pg.locator('[aria-label="New thread"]').first
        opened = False
        if opener.count() and opener.is_visible():
            try:
                opener.click(timeout=8000)
                opened = True
            except Exception:
                try:
                    opener.click(timeout=8000, force=True)
                    opened = True
                except Exception:
                    opened = False
        if not opened:
            prompt = pg.get_by_text(COMPOSER_PROMPT_RE).first
            if prompt.count():
                try:
                    prompt.click(timeout=8000)
                    opened = True
                except Exception:
                    prompt.click(timeout=8000, force=True)
                    opened = True
        if not opened:
            for sel in (
                'div[role="button"]:has-text("New thread")',
                'div[role="button"]:has-text("What’s new?")',
                'div[role="button"]:has-text("What\'s new?")',
                'svg[aria-label="New thread"]',
            ):
                cand = pg.locator(sel).first
                if cand.count() and cand.is_visible():
                    try:
                        cand.click(timeout=5000, force=True)
                        opened = True
                        break
                    except Exception:
                        continue
        if not opened:
            raise RuntimeError("Không thấy nút soạn bài (New thread / What’s new?)")
        dialog, box = self._wait_composer_box(10.0)
        if box is not None:
            return dialog, box
        box = pg.locator('div[role="textbox"][contenteditable="true"]').last
        if box.count() and box.is_visible():
            return pg.locator("body"), box
        raise RuntimeError("Không thấy ô soạn bài")

    def create_post(self, text: str, dry_run: bool = False) -> Optional[str]:
        """Đăng bài mới trên tường. Trả link bài nếu tìm thấy, None nếu đăng được mà không rõ link.

        Mở ô soạn bằng nút ``[aria-label="New thread"]`` (@us28qt, 06/11) hoặc chữ «What’s new?» đầu feed (@anlinh_08_10,
        09/11 — không có nút New thread) → hộp thoại → gõ → nút «Post». Đăng xong = (1) JSON Threads trả về có bài mới của
        mình, hoặc (2) thông báo «Posted», hoặc (3) hộp soạn đóng — không dựa riêng vào hộp đóng (PLAN-167: 6/6 lần báo
        «hộp soạn không đóng» ở @us28qt và bài KHÔNG lên). Hết giờ chờ → mở trang cá nhân tìm bài rồi mới báo lỗi
        (không đăng lại lần 2). ``dry_run`` = gõ xong thì huỷ, không bấm Post (để chẩn đoán).

        Lỗi trước khi bấm Post → ``RuntimeError`` (chưa đăng gì). Bấm rồi mà không thấy bài → ``RuntimeError``.
        """
        pg = self.page
        if (pg.viewport_size or {}).get("width", 0) < 1100:
            pg.set_viewport_size({"width": 1280, "height": 900})  # khổ hẹp không có nút «New thread»
        self._payloads.clear()
        pg.goto(f"{THREADS_HOST}/", wait_until="domcontentloaded", timeout=60000)
        self._pause(3.0, 5.0)
        self._check_session()
        try:
            dialog, box = self._open_composer()
        except RuntimeError:
            # 17/11: overlay / feed chậm — reload 1 lần rồi mở lại
            self._dismiss_blocking_ui()
            pg.goto(f"{THREADS_HOST}/", wait_until="domcontentloaded", timeout=60000)
            self._pause(3.0, 5.0)
            self._check_session()
            dialog, box = self._open_composer()
        box.click(force=True)
        for i, line in enumerate(text.split("\n")):
            if i:
                pg.keyboard.press("Enter")
            if line:
                pg.keyboard.type(line, delay=random.randint(12, 35))
        self._pause(1.0, 2.0)
        head = (text.strip().split("\n")[0] or "")[:20]
        typed = " ".join((box.inner_text() or "").split())
        if head and head not in typed:
            # Dự phòng: gõ lại bằng insert_text (một số layout nuốt keyboard.type)
            try:
                box.fill("")
            except Exception:
                pg.keyboard.press("Control+A")
                pg.keyboard.press("Backspace")
            box.click(force=True)
            pg.keyboard.insert_text(text)
            self._pause(0.8, 1.2)
            typed = " ".join((box.inner_text() or "").split())
            if head and head not in typed:
                pg.keyboard.press("Escape")
                raise RuntimeError("Gõ nội dung không vào ô soạn")
        buttons = dialog.get_by_role("button", name=POST_BUTTON_RE)
        if not buttons.count():
            buttons = pg.get_by_role("button", name=POST_BUTTON_RE)
        if not buttons.count():
            raise RuntimeError("Không thấy nút Post trong hộp soạn")
        button = buttons.last
        deadline = time.time() + 10
        while time.time() < deadline and button.get_attribute("aria-disabled") == "true":
            time.sleep(0.5)
        if button.get_attribute("aria-disabled") == "true":
            raise RuntimeError("Nút Post vẫn khoá sau 10s — chưa đăng")
        if dry_run:
            pg.keyboard.press("Escape")
            return None
        self._payloads.clear()
        try:
            button.click(timeout=10000)
        except Exception:
            button.click(timeout=10000, force=True)

        deadline = time.time() + 45
        url: Optional[str] = None
        confirmed = False
        while time.time() < deadline:
            self._pause(1.0, 1.5)
            if self.adapter._page_has_publish_error():
                raise RuntimeError("Threads báo lỗi khi đăng bài")
            url = self._own_post_in_payloads(text)
            if url or pg.get_by_text(POSTED_TOAST_RE).count():
                confirmed = True
                break
            if not pg.locator('div[role="dialog"]:has(div[role="textbox"][contenteditable="true"])').count():
                break  # hộp đóng: chưa chắc đã đăng — phải thấy bài trên trang cá nhân
        if url:
            return url
        found = self._find_own_post(text)  # mở trang cá nhân kiểm — tránh báo lỗi oan / đăng lại lần 2
        if found or confirmed:
            return found
        raise RuntimeError("Đã bấm Post nhưng không thấy bài trên trang cá nhân — kiểm tra tay trên Threads")

    def _own_post_in_payloads(self, text: str) -> Optional[str]:
        """Bài vừa đăng có trong JSON Threads trả về cho trang (response mutation tạo bài / feed) chưa."""
        me = self.own_handle()
        if not me:
            return None
        for payload in list(self._payloads):
            for p in posts_from_payload(payload, "", keep_closed=True):
                if p.author.lower() == me and self._content_matches_own(p.content, text):
                    return p.post_url
        return None

    def _find_own_post(self, text: str, *, strict: bool = False) -> Optional[str]:
        """Link bài vừa đăng: tìm trong JSON đã bắt, không có thì mở trang cá nhân."""
        me = self.own_handle()
        if not me:
            return None

        def lookup() -> Optional[str]:
            for payload in [*self._payloads, *self._embedded_payloads(wide=True, strict=strict)]:
                for p in posts_from_payload(payload, "", keep_closed=True):
                    if p.author.lower() == me and self._content_matches_own(p.content, text):
                        return p.post_url
            try:
                rows = self.page.evaluate(_DOM_EXTRACT_JS)
            except Exception:
                if strict:
                    raise
                rows = []
            for p in posts_from_dom_rows(rows or [], ""):
                if p.author.lower() == me and self._content_matches_own(p.content, text):
                    return p.post_url
            return None

        url = lookup()
        if url:
            return url
        try:
            self._payloads.clear()
            self.page.goto(f"{THREADS_HOST}/@{me}", wait_until="domcontentloaded", timeout=60000)
        except Exception:
            if strict:
                raise
            return None
        for i in range(OWN_POST_LOOKUPS):
            self._pause(3.0, 4.0)
            if i and i % 2 == 0:
                try:
                    self.page.mouse.wheel(0, random.randint(400, 900))
                except Exception:
                    if strict:
                        raise
                    pass
            url = lookup()
            if url:
                return url
        return None

    def _composer_cleared(self, box) -> bool:
        try:
            return not (box.inner_text() or "").strip()
        except Exception:
            return True

    def _box_has_text(self, box, text: str) -> bool:
        head = ((text or "").strip().split("\n")[0] or "")[:20]
        if not head:
            return True
        try:
            typed = " ".join((box.inner_text() or "").split())
        except Exception:
            return False
        return head in typed

    def _fill_reply_box(self, box, text: str) -> None:
        """Gõ reply. ``keyboard.type`` bị nuốt thì ``insert_text`` — cùng cách đăng bài riêng."""
        pg = self.page
        box.click(force=True)
        self._pause(0.4, 0.8)
        pg.keyboard.type(text, delay=random.randint(35, 90))
        self._pause(0.6, 1.0)
        if self._box_has_text(box, text):
            return
        try:
            box.fill("")
        except Exception:
            pg.keyboard.press("Control+A")
            pg.keyboard.press("Backspace")
        box.click(force=True)
        pg.keyboard.insert_text(text)
        self._pause(0.6, 1.0)
        if not self._box_has_text(box, text):
            raise RuntimeError("Gõ nội dung không vào ô soạn")

    def _click_inline_send(self, box) -> bool:
        """Nút gửi reply 24/11 là vòng tròn mũi tên, không chữ Đăng và không aria-label.

        Chỉ hiện sau khi ô đã có chữ, nằm sát mép phải ô soạn. Trả False nếu không thấy.
        """
        evaluate = getattr(box, "evaluate", None)
        mouse = getattr(getattr(self, "page", None), "mouse", None)
        if not callable(evaluate) or mouse is None:
            return False
        try:
            point = evaluate(
                """el => {
                  let node = el;
                  for (let i = 0; i < 8 && node && node.parentElement; i++) node = node.parentElement;
                  const skip = new Set(['Attach media','Add a GIF','Expand composer','Sort','New thread']);
                  const buttons = [...node.querySelectorAll('[role="button"]')].filter(btn => {
                    const r = btn.getBoundingClientRect();
                    const label = btn.getAttribute('aria-label') || '';
                    if (skip.has(label) || btn.getAttribute('aria-disabled') === 'true') return false;
                    return r.width >= 30 && r.width <= 48 && r.height >= 30 && r.height <= 48 && r.bottom > 0;
                  });
                  if (!buttons.length) return null;
                  buttons.sort((a, b) => a.getBoundingClientRect().x - b.getBoundingClientRect().x);
                  const r = buttons[buttons.length - 1].getBoundingClientRect();
                  return {x: r.x + r.width / 2, y: r.y + r.height / 2};
                }"""
            )
        except Exception:
            return False
        if not isinstance(point, dict) or "x" not in point or "y" not in point:
            return False
        mouse.click(point["x"], point["y"])
        return True

    def _reply_post_button(self, box):
        """Nút gửi trong khung ô soạn. Bỏ nút Reply của bài gốc khi nó còn khoá."""
        scope = box.locator(f"xpath=ancestor::div[.//div[@role='button'][{_POST_LABEL_XPATH}]][1]")
        enabled = None
        fallback = None
        if scope.count():
            cand = scope.first.locator(f"xpath=.//div[@role='button'][{_POST_LABEL_XPATH}]")
            for i in range(cand.count()):
                item = cand.nth(i)
                try:
                    if not item.is_visible():
                        continue
                except Exception:
                    continue
                fallback = item
                try:
                    disabled = item.get_attribute("aria-disabled") == "true"
                except Exception:
                    disabled = False
                if not disabled:
                    enabled = item
        if enabled is not None:
            return enabled
        dialog = self.adapter._find_first_visible(DIALOG_POST_SELECTORS, timeout_ms=4000)
        return dialog or fallback

    # ── đăng reply ─────────────────────────────────────────────
    def reply(self, post_url: str, text: str, *, before_submit=None, proof=None) -> Optional[str]:
        """Đăng ``text`` làm reply cho ``post_url``. Trả link reply nếu bắt được, None nếu không rõ.

        ``before_submit`` chạy sau khi chữ đã vào ô và ngay trước cú bấm gửi. Lỗi trước đó
        chưa gửi. Lỗi (không thấy nút / ô soạn / nút Đăng, trang báo lỗi, sai bài) → ``RuntimeError``.
        """
        self._payloads.clear()
        self.page.goto(post_url, wait_until="domcontentloaded", timeout=60000)
        self._pause(3.0, 5.0)
        self._check_session()

        target = ThreadsScanner.parse_post_url(post_url)
        # Trang bài có sẵn ô «Reply to @…» ngay dưới bài (06/11); không có thì mở hộp reply bằng nút.
        box = self.adapter._find_first_visible(INLINE_REPLY_SELECTORS, timeout_ms=8000)
        if box is None:
            button = self.adapter._find_first_visible(REPLY_BUTTON_SELECTORS, timeout_ms=5000)
            if button is None:
                here = ThreadsScanner.parse_post_url(self.page.url)
                if target and (not here or here[1] != target[1]):  # Threads chuyển về trang chủ = bài đã xoá / ẩn
                    raise RuntimeError("Bài gốc đã bị xoá hoặc ẩn (Threads chuyển về trang chủ)")
                raise RuntimeError("Không thấy ô / nút Trả lời trên bài")
            button.click()
            self._pause(1.2, 2.2)
            box = self.adapter._find_first_visible(tuple(self.adapter.TEXTBOX_SELECTORS), timeout_ms=10000)
        if box is None:
            raise RuntimeError("Không mở được ô soạn reply")
        here = ThreadsScanner.parse_post_url(self.page.url)
        if target and (not here or here[1] != target[1]):
            raise RuntimeError("Trang không còn đúng bài đích")
        self._fill_reply_box(box, text)
        if before_submit is not None:
            before_submit()
        # Nút tròn cạnh ô đôi khi không phải nút gửi. Còn chữ thì bấm nút Đăng, rồi Ctrl+Enter một lần.
        self._click_inline_send(box)
        self._pause(0.4, 0.8)
        if not self._composer_cleared(box):
            post_btn = self._reply_post_button(box)
            if post_btn is not None and self.adapter._wait_for_post_button_ready(post_btn):
                post_btn.click()
            self._pause(0.4, 0.8)
        if not self._composer_cleared(box):
            self.page.keyboard.press("Control+Enter")
            self._pause(1.0, 1.6)
        if not self._composer_cleared(box) and not self._own_post_in_payloads(text):
            deadline = time.time() + 25
            while time.time() < deadline:
                self._pause(1.0, 1.5)
                if self.adapter._page_has_publish_error():
                    raise RuntimeError("Threads báo lỗi khi đăng reply")
                if self._composer_cleared(box) or self._own_post_in_payloads(text):
                    break
            else:
                if not self._find_own_post(text):
                    raise RuntimeError("Ô soạn vẫn còn chữ sau 25s — chưa đăng được")

        snippet = " ".join(text.split())[:40]
        self._check_session()

        me = self.own_handle()
        for payload in self._payloads:
            for p in posts_from_payload(payload, ""):
                if snippet and snippet in p.content and (not me or p.author.lower() == me):
                    if not target or p.thread_id != target[1]:
                        parent = relation_parent(
                            self._payloads, p.author, p.thread_id, target[1] if target else None,
                        )
                        if isinstance(proof, dict):
                            proof.clear()
                            proof.update({
                                "author": p.author,
                                "content": p.content,
                                "post_url": p.post_url,
                                "parent_code": parent,
                                "parent_source": "reply_relation" if parent else None,
                            })
                        return p.post_url
        return None

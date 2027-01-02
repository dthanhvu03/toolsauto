"""Trình duyệt Threads cho Growth Agent: tìm bài mới theo từ khóa + đăng reply (PLAN-158).

Dùng lại ``ThreadsAdapter`` (mở profile, nhận diện checkpoint / mất đăng nhập, selector ô soạn + nút Đăng).
Lấy bài ưu tiên từ JSON mà trang tải về (``thread_items`` → code / user.username / caption.text / taken_at),
DOM chỉ là dự phòng. Gặp checkpoint → ``ThreadsSessionInvalidError``; KHÔNG thử vượt.
Luôn đóng trình duyệt trong ``finally`` (dùng ``with GrowthBrowser(...) as b``).
"""

from __future__ import annotations

import hashlib
import json
import logging
import random
import re
import time
from dataclasses import asdict, replace
from datetime import datetime, timezone
from typing import Any, Callable, Iterable, List, Optional
from urllib.parse import urlsplit

from toolsauto.features.threads.adapter import ThreadsAdapter, ThreadsSessionInvalidError
from toolsauto.features.threads.growth.scanner import (
    THREADS_HOST, ScannedPost, ThreadContext, ThreadContextTurn, ThreadsScanner,
)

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


_CONTEXT_ID = re.compile(r"[A-Za-z0-9_-]{1,80}")
_PARENT_KEYS = ("reply_to_post", "replied_to_post", "reply_to_id", "reply_to_media_id")
_ROOT_KEYS = ("root_post", "root_thread", "thread_root", "root_post_id", "root_thread_id")


def _relation_refs(node: dict, keys: tuple[str, ...]) -> tuple[str, ...]:
    info = node.get("text_post_app_info")
    owners = (node, info if isinstance(info, dict) else {})
    refs = []
    for owner in owners:
        for key in keys:
            value = owner.get(key)
            values = [value.get("code") or value.get("id") or value.get("pk")] if isinstance(value, dict) else [value]
            for ref in values:
                if isinstance(ref, (str, int)) and not isinstance(ref, bool) and _CONTEXT_ID.fullmatch(str(ref)):
                    if str(ref) not in refs:
                        refs.append(str(ref))
    return tuple(refs)


def _media_context_signature(node: dict) -> Optional[str]:
    metadata = {key: node[key] for key in ("image_versions2", "video_versions", "carousel_media", "media_type") if key in node}
    if not metadata:
        return None
    stack, count, characters = [(metadata, 0)], 0, 0
    while stack:
        value, depth = stack.pop()
        count += 1
        if count > 1024 or depth > 12:
            return None
        if isinstance(value, dict):
            if len(value) > 1024 - count or any(not isinstance(key, str) for key in value):
                return None
            characters += sum(len(key) for key in value)
            stack.extend((item, depth + 1) for item in value.values())
        elif isinstance(value, (list, tuple)):
            if len(value) > 1024 - count:
                return None
            stack.extend((item, depth + 1) for item in value)
        elif isinstance(value, str):
            characters += len(value)
        elif value is not None and type(value) not in (bool, int, float):
            return None
        if characters > 16000:
            return None
    try:
        encoded = json.dumps(metadata, ensure_ascii=False, sort_keys=True, allow_nan=False)
    except (ValueError, TypeError, RecursionError):
        return None
    return hashlib.sha256(encoded.encode()).hexdigest()


def _post_context_fields(node: dict) -> dict:
    info = node.get("text_post_app_info")
    info = info if isinstance(info, dict) else {}
    signals = []
    for key in ("video_versions", "carousel_media"):
        if isinstance(node.get(key), list):
            signals.append(bool(node[key]))
    images = node.get("image_versions2")
    if isinstance(images, dict) and isinstance(images.get("candidates"), list):
        signals.append(bool(images["candidates"]))
    if type(node.get("media_type")) is int and node["media_type"] in (1, 2, 8):
        signals.append(True)
    elif type(node.get("media_type")) is int and node["media_type"] == 19:
        signals.append(False)
    presence = True if any(signals) else (False if signals else None)
    parent_refs, root_refs = _relation_refs(node, _PARENT_KEYS), _relation_refs(node, _ROOT_KEYS)
    parent = parent_refs[0] if len(parent_refs) == 1 and not parent_refs[0].isdigit() else None
    root = root_refs[0] if len(root_refs) == 1 and not root_refs[0].isdigit() else None
    if info.get("is_reply") is False and not parent_refs:
        root = str(node.get("code") or "") or None
    to_author = info.get("reply_to_author")
    to_author = to_author.get("username") if isinstance(to_author, dict) else None
    return {
        "media_presence": presence,
        "media_understanding": "unread" if presence else ("not_applicable" if presence is False else "unknown"),
        "media_context_sha256": _media_context_signature(node),
        "parent_thread_id": parent, "root_thread_id": root,
        "reply_to_author": to_author.lower().lstrip("@") if isinstance(to_author, str) else None,
    }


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
                        **_post_context_fields(node),
                    )
            for v in node.values():
                visit(v)
        elif isinstance(node, list):
            for v in node:
                visit(v)

    visit(payload)
    return list(found.values())


_CODE_ALPHABET = {char: i for i, char in enumerate(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")}


def native_post_id(code: Any) -> Optional[str]:
    """Mã bài trên link (``Dhk1CBMEtlV``) → số bài Threads dùng trong ``reply_to_post_id`` (PLAN-279)."""
    if not isinstance(code, str) or not 8 <= len(code) <= 14 or any(char not in _CODE_ALPHABET for char in code):
        return None
    value = 0
    for char in code:
        value = value * 64 + _CODE_ALPHABET[char]
    return str(value)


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
    if target_code in refs:
        return target_code
    native = native_post_id(target_code)
    parents = {str(owner["reply_to_post_id"]).split("_", 1)[0]
               for owner in (node, info) if owner.get("reply_to_post_id") is not None}
    return target_code if native and parents == {native} else None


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
                        **_post_context_fields(node),
                    )
            for v in node.values():
                visit(v)
        elif isinstance(node, list):
            for v in node:
                visit(v)

    visit(payload)
    return list(found.values())


CONTEXT_MAX_NODES = 12000
CONTEXT_MAX_POSTS = 128
CONTEXT_MAX_CHARS = 16000
PUBLICATION_MAX_SCREEN_CHARS = 4 * 1024 * 1024
CONTEXT_MAX_SCREEN_CHARS = 4 * 1024 * 1024
SOCIAL_CONTEXT_BINDING_VERSION = "threads-social-context-v1"


def _context_url(url: str) -> Optional[tuple[str, str, str]]:
    if not isinstance(url, str):
        return None
    try:
        parts = urlsplit(url)
        valid = (parts.scheme == "https" and parts.hostname in
                 {"threads.com", "www.threads.com", "threads.net", "www.threads.net"}
                 and parts.port in (None, 443) and not parts.username and not parts.password)
    except ValueError:
        return None
    match = re.fullmatch(r"/@([A-Za-z0-9._]+)/post/([A-Za-z0-9_-]{1,80})/?", parts.path)
    if not valid or not match:
        return None
    author, code = match.groups()
    return f"{THREADS_HOST}/@{author}/post/{code}", author.lower(), code


def _context_snapshot(status: str, reason: str, url: str, own_handle: Optional[str], **values) -> ThreadContext:
    context = ThreadContext(status, reason, url, own_handle=own_handle,
                            observed_at=datetime.now(timezone.utc), **values)
    payload = asdict(context)
    payload.pop("observed_at")
    payload.pop("context_hash")
    digest = hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True,
                                      default=lambda value: value.isoformat()).encode()).hexdigest()
    return replace(context, context_hash=digest)


def social_context_binding(snapshot: ThreadContext, *, media_required: bool = True) -> str:
    """Bind meaningful context; callers must prove text sufficiency before ignoring media bytes.

    The raw reader hash remains unchanged. Media-dependent decisions retain its
    strict metadata fingerprint; text-sufficient decisions bind media presence
    and understanding but do not depend on transient signed CDN URLs.
    """
    if not isinstance(snapshot, ThreadContext) or type(media_required) is not bool:
        raise TypeError("invalid social context binding input")

    def post_binding(post):
        if post is None:
            return None
        stamp = post.created_at
        stamp = stamp.astimezone(timezone.utc).isoformat() if stamp is not None and stamp.utcoffset() is not None else (
            stamp.isoformat() if stamp is not None else None)
        fields = {"thread_id": post.thread_id, "post_url": post.post_url, "author": post.author,
                  "content": post.content, "created_at": stamp, "is_reply": post.is_reply,
                  "parent_thread_id": post.parent_thread_id, "root_thread_id": post.root_thread_id,
                  "reply_to_author": post.reply_to_author, "media_presence": post.media_presence,
                  "media_understanding": post.media_understanding}
        if media_required:
            fields["media_context_sha256"] = post.media_context_sha256
        return fields

    material = {"version": SOCIAL_CONTEXT_BINDING_VERSION, "media_required": media_required,
                "status": snapshot.status, "reason": snapshot.reason, "source_url": snapshot.source_url,
                "own_handle": snapshot.own_handle, "scope": snapshot.scope,
                "root": post_binding(snapshot.root), "target": post_binding(snapshot.target),
                "parent": post_binding(snapshot.parent), "order_basis": snapshot.order_basis,
                "truncated": snapshot.truncated, "media_presence": snapshot.media_presence,
                "media_understanding": snapshot.media_understanding,
                "turns": [{"post": post_binding(turn.post), "speaker_role": turn.speaker_role,
                           "parent_thread_id": turn.parent_thread_id, "order": turn.order,
                           "is_self_continuation": turn.is_self_continuation,
                           "is_author_continuation": turn.is_author_continuation,
                           "directed_to_self": turn.directed_to_self} for turn in snapshot.turns]}
    return hashlib.sha256(json.dumps(material, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _context_budget_hold(reason: str, url: str, own: Optional[str], *, payloads: int = 0,
                         nodes: int = 0, depth: int = 0, posts: int = 0, children: int = 0) -> ThreadContext:
    logger.info("Threads context held (%s): payloads=%d nodes=%d depth=%d posts=%d children=%d",
                reason, payloads, nodes, depth, posts, children)
    return _context_snapshot("held", reason, url, own)


def thread_context_from_payloads(
    payloads: list[Any], post_url: str, *, own_handle: Optional[str] = None,
    focus_thread_id: Optional[str] = None, expected_root_id: Optional[str] = None,
    max_turns: int = 6, max_nodes: int = CONTEXT_MAX_NODES,
) -> ThreadContext:
    """Resolve a bounded visible branch; missing identity, topology or order never becomes complete.

    The root is separate from at most six oldest-to-newest selected turns. A bounded
    snapshot is not the entire server-side conversation, and never interprets media.
    """
    parsed = _context_url(post_url)
    own = own_handle.lower().lstrip("@") if isinstance(own_handle, str) else None
    if parsed is None:
        return _context_snapshot("held", "invalid_context_url", "", own)
    url, url_author, url_code = parsed
    if type(max_turns) is not int or not 1 <= max_turns <= 6 or type(max_nodes) is not int or not 1 <= max_nodes <= CONTEXT_MAX_NODES:
        return _context_snapshot("held", "invalid_context_bounds", url, own)
    if any(value is not None and (not isinstance(value, str) or not _CONTEXT_ID.fullmatch(value))
           for value in (focus_thread_id, expected_root_id)):
        return _context_snapshot("held", "invalid_context_identity", url, own)
    if not isinstance(payloads, (list, tuple)):
        return _context_snapshot("held", "invalid_context_payloads", url, own)
    if len(payloads) > 16:
        return _context_budget_hold("context_budget_payloads", url, own, payloads=len(payloads))
    stack, visited, records, aliases, direct = [(item, 0) for item in payloads], 0, {}, {}, set()
    while stack:
        node, depth = stack.pop()
        visited += 1
        if visited > max_nodes or depth > 40:
            reason = "context_budget_nodes" if visited > max_nodes else "context_budget_depth"
            return _context_budget_hold(reason, url, own, payloads=len(payloads), nodes=visited,
                                        depth=depth, posts=len(records))
        if isinstance(node, dict):
            user, caption, code = node.get("user"), node.get("caption"), node.get("code")
            if (isinstance(code, str) and _CONTEXT_ID.fullmatch(code) and isinstance(user, dict)
                    and isinstance(user.get("username"), str) and user["username"]
                    and isinstance(caption, dict) and isinstance(caption.get("text"), str) and caption["text"]):
                info = node.get("text_post_app_info")
                info = info if isinstance(info, dict) else {}
                flat_info = {key: info.get(key) if type(info.get(key)) is bool else None
                             for key in ("is_reply", "has_viewer_replied", "can_reply")}
                reply_author = info.get("reply_to_author")
                if isinstance(reply_author, dict) and isinstance(reply_author.get("username"), str):
                    flat_info["reply_to_author"] = {"username": reply_author["username"]}
                taken_at = node.get("taken_at")
                flat = {"code": code, "user": {"username": user["username"]},
                        "caption": {"text": caption["text"]},
                        "taken_at": taken_at if type(taken_at) in (str, int, float) else None,
                        "text_post_app_info": flat_info}
                post = replace(posts_from_payload(flat, "context", keep_closed=True)[0], **_post_context_fields(node))
                previous = records.get(code)
                parents, roots = _relation_refs(node, _PARENT_KEYS), _relation_refs(node, _ROOT_KEYS)
                kind = info.get("is_reply") if type(info.get("is_reply")) is bool else None
                if len(post.content) > CONTEXT_MAX_CHARS:
                    return _context_snapshot("held", "context_text_budget_exceeded", url, own)
                if post.media_presence is True and post.media_context_sha256 is None:
                    return _context_snapshot("held", "media_metadata_unavailable", url, own)
                if previous:
                    old = previous["post"]
                    if (old.author.lower(), old.content) != (post.author.lower(), post.content):
                        return _context_snapshot("ambiguous", "conflicting_post_identity", url, own)
                    if kind is not None and previous["kind"] is not None and kind != previous["kind"]:
                        return _context_snapshot("ambiguous", "conflicting_post_kind", url, own)
                    if old.media_context_sha256 and post.media_context_sha256 and old.media_context_sha256 != post.media_context_sha256:
                        return _context_snapshot("ambiguous", "media_changed_during_read", url, own)
                    if post.media_context_sha256 is None:
                        post = replace(post, media_context_sha256=old.media_context_sha256)
                    parents = tuple(dict.fromkeys((*previous["parents"], *parents)))
                    roots = tuple(dict.fromkeys((*previous["roots"], *roots)))
                    kind = kind if kind is not None else previous["kind"]
                    if old.media_presence is True or post.media_presence is True:
                        post = replace(post, media_presence=True, media_understanding="unread")
                    elif post.media_presence is None:
                        post = replace(post, media_presence=old.media_presence, media_understanding=old.media_understanding)
                    if post.created_at is None:
                        post = replace(post, created_at=old.created_at)
                records[code] = {"post": post, "parents": parents, "roots": roots, "kind": kind}
                direct.update(item.thread_id for item in replies_to_me(flat, own or ""))
                for raw in (code, node.get("id"), node.get("pk")):
                    if isinstance(raw, (str, int)) and not isinstance(raw, bool) and _CONTEXT_ID.fullmatch(str(raw)):
                        if str(raw) in aliases and aliases[str(raw)] != code:
                            return _context_snapshot("ambiguous", "conflicting_native_identity", url, own)
                        aliases[str(raw)] = code
                if len(records) > CONTEXT_MAX_POSTS:
                    return _context_budget_hold("context_budget_posts", url, own, payloads=len(payloads),
                                                nodes=visited, depth=depth, posts=len(records))
                # These fields were read above, including the bounded media fingerprint.
                # Their descendants are metadata, not additional conversation posts;
                # relation objects elsewhere still need discovery for parent/root IDs.
                values = [value for key, value in node.items() if key not in
                          {"user", "caption", "image_versions2", "video_versions", "carousel_media"}]
            else:
                values = list(node.values())
        elif isinstance(node, (list, tuple)):
            values = node
        else:
            continue
        if len(values) > max_nodes - visited:
            return _context_budget_hold("context_budget_fanout", url, own, payloads=len(payloads),
                                        nodes=visited, depth=depth, posts=len(records), children=len(values))
        stack.extend((value, depth + 1) for value in values)
    if url_code not in records:
        return _context_snapshot("held", "target_unavailable", url, own)
    if records[url_code]["post"].author.lower() != url_author:
        return _context_snapshot("ambiguous", "target_identity_mismatch", url, own)
    focus = focus_thread_id or url_code
    if focus not in records:
        return _context_snapshot("held", "focus_unavailable", url, own)

    def chain(code):
        path, seen = [], set()
        while code:
            if code in seen:
                return None, "parent_cycle"
            if code not in records:
                return None, "parent_unavailable"
            seen.add(code)
            path.append(code)
            item = records[code]
            resolved = {aliases.get(ref) for ref in item["parents"]}
            if None in resolved:
                return None, "parent_unavailable"
            if len(resolved) > 1 or (resolved and item["kind"] is False):
                return None, "parent_ambiguous"
            if not resolved:
                if item["kind"] is True:
                    return None, "parent_unavailable"
                roots = {aliases.get(ref) for ref in item["roots"]}
                if item["kind"] is not False and roots != {code}:
                    return None, "root_kind_unknown"
                return path, ""
            code = next(iter(resolved))
        return None, "root_unavailable"

    path, reason = chain(focus)
    target = records[focus]["post"]
    if path is None:
        return _context_snapshot("ambiguous" if reason in {"parent_cycle", "parent_ambiguous"} else "held",
                                 reason, url, own, target=target)
    root_id = path[-1]
    if url_code not in path or (expected_root_id is not None and expected_root_id != root_id):
        return _context_snapshot("ambiguous", "root_or_branch_mismatch", url, own, target=target)
    related, paths = set(path[:-1]), {focus: path}
    for code, item in records.items():
        candidate, why = chain(code)
        roots = {aliases.get(ref) for ref in item["roots"]}
        if candidate is None:
            if (root_id in roots or any(aliases.get(ref) in related | {root_id} for ref in item["parents"])
                    or code in direct):
                return _context_snapshot("ambiguous", why, url, own, target=target)
            continue
        if candidate[-1] != root_id:
            continue
        if roots and roots != {root_id}:
            return _context_snapshot("ambiguous", "root_relation_mismatch", url, own, target=target)
        if focus_thread_id is None and url_code in candidate:
            related.add(code)
            paths[code] = candidate
    related.discard(root_id)
    parents = {code: paths.get(code, chain(code)[0])[1] for code in related}
    ordered, basis = [], "parent_chain"
    while len(ordered) < len(related):
        available = [code for code in related - set(ordered) if parents[code] == root_id or parents[code] in ordered]
        if not available:
            return _context_snapshot("ambiguous", "turn_order_ambiguous", url, own, target=target)
        if len(available) > 1:
            stamps = [records[code]["post"].created_at for code in available]
            if any(stamp is None or stamp.utcoffset() is None for stamp in stamps) or len(set(stamps)) != len(stamps):
                return _context_snapshot("ambiguous", "turn_order_ambiguous", url, own, target=target)
            available.sort(key=lambda code: records[code]["post"].created_at)
            basis = "parent_chain_and_timestamp"
        code = available[0]
        post, parent = records[code]["post"], records[parents[code]]["post"]
        if post.reply_to_author and post.reply_to_author != parent.author.lower():
            return _context_snapshot("ambiguous", "parent_author_mismatch", url, own, target=target)
        if (post.created_at and parent.created_at and post.created_at.utcoffset() is not None
                and parent.created_at.utcoffset() is not None and post.created_at < parent.created_at):
            return _context_snapshot("ambiguous", "turn_time_conflict", url, own, target=target)
        ordered.append(code)
    root = replace(records[root_id]["post"], root_thread_id=root_id, parent_thread_id=None)
    chosen, truncated = ordered[-max_turns:], len(ordered) > max_turns
    posts = {root_id: root}
    for code in set(chosen) | {focus} | ({path[1]} if len(path) > 1 else set()):
        posts[code] = replace(records[code]["post"], root_thread_id=root_id,
                              parent_thread_id=chain(code)[0][1] if code != root_id else None)
    turns = []
    for order, code in enumerate(chosen):
        post, parent_post = posts[code], records[parents[code]]["post"]
        role = "self" if own and post.author.lower() == own else ("root_author" if post.author.lower() == root.author.lower() else "other")
        turns.append(ThreadContextTurn(post, role, parents[code], order,
                     bool(own and post.author.lower() == own and parent_post.author.lower() == own),
                     post.author.lower() == parent_post.author.lower(), code in direct or bool(own and parent_post.author.lower() == own)))
    selected = [root, *[turn.post for turn in turns]]
    if sum(len(post.content) for post in selected) > CONTEXT_MAX_CHARS:
        return _context_snapshot("held", "context_text_budget_exceeded", url, own)
    presence = True if any(post.media_presence is True for post in selected) else (
        False if all(post.media_presence is False for post in selected) else None)
    return _context_snapshot("complete", "bounded_visible_context", url, own, root=root, target=posts[focus],
                             parent=posts.get(path[1]) if len(path) > 1 else None, turns=tuple(turns),
                             order_basis=basis, truncated=truncated, media_presence=presence,
                             media_understanding="unread" if presence else ("not_applicable" if presence is False else "unknown"))


def screened_thread_context(
    payloads: list[Any], post_url: str, *, own_handle: Optional[str] = None,
    focus_thread_id: Optional[str] = None, expected_root_id: Optional[str] = None,
    max_turns: int = 6, max_nodes: int = CONTEXT_MAX_NODES,
) -> ThreadContext:
    """Use the same bounded relevance screen for initial and pre-submit reads.

    Keep complete original payloads, including incomplete and late conflicting
    observations. Only clearly unrelated JSON is excluded from the strict walk.
    """
    kwargs = dict(own_handle=own_handle, focus_thread_id=focus_thread_id,
                  expected_root_id=expected_root_id, max_turns=max_turns, max_nodes=max_nodes)
    if not isinstance(payloads, (list, tuple)):
        return thread_context_from_payloads(payloads, post_url, **kwargs)
    own = own_handle.lower().lstrip("@") if isinstance(own_handle, str) else None
    selected, characters = [], 0
    encoder = json.JSONEncoder(separators=(",", ":"), allow_nan=False)
    markers = ('"code":', '"user":')
    for payload in payloads:
        found, tail = set(), ""
        try:
            for chunk in encoder.iterencode(payload):
                characters += len(chunk)
                if characters > CONTEXT_MAX_SCREEN_CHARS:
                    return _context_budget_hold("context_budget_screen_chars", post_url, own,
                                                payloads=len(payloads))
                window = tail + chunk
                found.update(marker for marker in markers if marker in window)
                tail = window[-6:]
        except (TypeError, ValueError, OverflowError, RecursionError):
            return _context_budget_hold("context_screen_encoding", post_url, own, payloads=len(payloads))
        if len(found) == len(markers):
            selected.append(payload)
    logger.debug("Threads context payload selection: captured=%d candidates=%d", len(payloads), len(selected))
    return thread_context_from_payloads(selected, post_url, **kwargs)


def _publication_budget_error(reason: str, *, payloads: int = 0, nodes: int = 0,
                              depth: int = 0, posts: int = 0, children: int = 0, characters: int = 0) -> ValueError:
    logger.info("Threads publication held (%s): payloads=%d nodes=%d depth=%d posts=%d children=%d characters=%d",
                reason, payloads, nodes, depth, posts, children, characters)
    return ValueError(reason)


def _publication_nodes(payloads: list[Any]) -> list[dict]:
    """Keep all possible post observations; unrelated JSON does not spend the payload cap."""
    selected, characters = [], 0
    encoder = json.JSONEncoder(separators=(",", ":"), allow_nan=False)
    markers = ('"code":', '"user":')
    for payload in payloads:
        found, tail, exceeded = set(), "", False
        try:
            for chunk in encoder.iterencode(payload):
                characters += len(chunk)
                if characters > PUBLICATION_MAX_SCREEN_CHARS:
                    exceeded = True
                    break
                # JSONEncoder splits keys from colons. Preserve enough trailing
                # characters to recognize either key across chunk boundaries.
                window = tail + chunk
                found.update(marker for marker in markers if marker in window)
                tail = window[-6:]
        except (TypeError, ValueError, OverflowError, RecursionError):
            raise _publication_budget_error("publication_budget_screen_encoding", payloads=len(payloads),
                                            characters=characters) from None
        if exceeded:
            raise _publication_budget_error("publication_budget_screen_chars", payloads=len(payloads),
                                            characters=characters)
        if len(found) == len(markers):
            # Do not require a caption or prune any metadata: incomplete and late
            # conflicting observations must reach the full strict walk below.
            selected.append(payload)
    if len(selected) > 16:
        raise _publication_budget_error("publication_budget_payloads", payloads=len(selected))
    stack, seen, posts = [(item, 0) for item in selected], 0, []
    while stack:
        item, depth = stack.pop()
        seen += 1
        if seen > CONTEXT_MAX_NODES or depth > 40:
            reason = "publication_budget_nodes" if seen > CONTEXT_MAX_NODES else "publication_budget_depth"
            raise _publication_budget_error(reason, payloads=len(selected), nodes=seen, depth=depth, posts=len(posts))
        if isinstance(item, dict):
            if isinstance(item.get("code"), str) and isinstance(item.get("user"), dict):
                posts.append(item)
                if len(posts) > 128:
                    raise _publication_budget_error("publication_budget_posts", payloads=len(selected),
                                                    nodes=seen, depth=depth, posts=len(posts))
            values = item.values()
        elif isinstance(item, list):
            values = item
        else:
            continue
        if len(values) > CONTEXT_MAX_NODES - seen:
            raise _publication_budget_error("publication_budget_fanout", payloads=len(selected), nodes=seen,
                                            depth=depth, posts=len(posts), children=len(values))
        stack.extend((value, depth + 1) for value in values)
    return posts


def _publication_conflicts(nodes: list[dict]) -> set[str]:
    """Conflicting observed identities cannot be spliced into one proof."""
    known, conflicting = {}, set()
    for node in nodes:
        user, caption, info = node.get("user"), node.get("caption"), node.get("text_post_app_info")
        info = info if isinstance(info, dict) else {}
        facts = {"author": str(user.get("username")).lower() if isinstance(user, dict) and user.get("username") else None,
                 "text": " ".join(caption["text"].split()) if isinstance(caption, dict) and isinstance(caption.get("text"), str) else None,
                 "kind": info.get("is_reply") if type(info.get("is_reply")) is bool else None,
                 "created": _as_dt(node.get("taken_at")),
                 "parent": tuple(sorted(_relation_refs(node, _PARENT_KEYS))) or None}
        prior = known.setdefault(node["code"], {})
        for key, value in facts.items():
            if value is not None:
                if key in prior and prior[key] != value:
                    conflicting.add(node["code"])
                prior[key] = value
    return conflicting


class ThreadsBrowserUnavailableError(ThreadsSessionInvalidError):
    """Chromium không mở được / trang chủ không tải được — KHÔNG phải mất đăng nhập (PLAN-261).

    Kế thừa lỗi phiên để mọi chỗ đang «gặp lỗi phiên thì dừng vòng, không đánh hỏng từng bài» vẫn dừng đúng;
    riêng vòng chính bắt lớp này trước và không tắt tài khoản.
    """


class ReplyUnavailableError(RuntimeError):
    """Bài không có ô / nút trả lời: chủ bài khoá bình luận, đã xoá bài, hoặc trang chưa tải đủ. Chưa gửi gì."""


class GrowthBrowser:
    """Bọc ``ThreadsAdapter`` (Playwright sync). Dùng: ``with GrowthBrowser(profile) as b: ...``."""

    def __init__(self, profile_path: str, adapter_factory: Callable[[], ThreadsAdapter] = ThreadsAdapter):
        self.profile_path = profile_path
        self.adapter = adapter_factory()
        self._payloads: list[Any] = []
        # Gọi ngay trước cú bấm Đăng của ``create_post`` (PLAN-261) — nơi gọi biết chắc đã bấm hay chưa.
        self.on_submit: Optional[Callable[[], None]] = None

    # ── vòng đời ───────────────────────────────────────────────
    def __enter__(self) -> "GrowthBrowser":
        if not self.adapter.open_session(self.profile_path):
            raise ThreadsBrowserUnavailableError("Không mở được trình duyệt Threads")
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
        """Read current global navigation identity without leaving the composer."""
        try:
            self._check_session()
            page = self.page
            before_url = page.url
            origin = urlsplit(before_url)
            if (origin.scheme != "https" or origin.hostname not in
                    {"threads.com", "www.threads.com", "threads.net", "www.threads.net"}
                    or origin.username or origin.password or origin.port not in (None, 443)):
                return None
            navigation = page.evaluate("""() =>
                [...document.querySelectorAll('nav,[role="navigation"]')]
                .filter(n => !n.closest('main,article,[role="article"],[role="dialog"]'))
                .slice(0, 17).map(n => ({hrefs:
                    [...n.querySelectorAll('a[href]')].slice(0, 65)
                    .map(a => a.getAttribute('href'))}))
            """)
            if (page.url != before_url or not isinstance(navigation, list)
                    or not 1 <= len(navigation) <= 16):
                return None
            handles = set()
            for landmark in navigation:
                hrefs = landmark.get("hrefs") if isinstance(landmark, dict) else None
                if not isinstance(hrefs, list) or len(hrefs) > 64:
                    return None
                paths = []
                for href in hrefs:
                    if not isinstance(href, str) or not 1 <= len(href) <= 2048:
                        return None
                    parsed = urlsplit(href)
                    if parsed.query or parsed.fragment or parsed.username or parsed.password:
                        return None
                    if parsed.scheme or parsed.netloc:
                        if (parsed.scheme != "https" or parsed.hostname != origin.hostname
                                or parsed.port not in (None, 443)):
                            return None
                    elif not href.startswith("/") or href.startswith("//"):
                        return None
                    paths.append(parsed.path.rstrip("/") or "/")
                # Real global navigation has all three destinations. Content-side
                # author/recommendation links and local navigation are not identity.
                if not {"/", "/search", "/activity"}.issubset(paths):
                    continue
                roots = set()
                for path in paths:
                    match = re.fullmatch(r"/@([A-Za-z0-9._]+)", path)
                    if match:
                        roots.add(match.group(1).lower())
                    elif path.startswith("/@"):
                        return None
                if len(roots) != 1:
                    return None
                handles.update(roots)
            return next(iter(handles)) if len(handles) == 1 else None
        except ThreadsSessionInvalidError:
            raise
        except Exception:
            return None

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
    def search_recent(self, keyword: str, limit: int = 10, max_scrolls: int = 4, top: bool = False,
                      usable: Optional[Callable[[ScannedPost], bool]] = None) -> List[ScannedPost]:
        """Tìm bài theo từ khóa — tab «Mới nhất», hoặc «Hàng đầu» khi ``top=True``.

        Có ``usable`` thì cuộn tới khi đủ ``limit`` bài dùng được (vẫn tối đa ``max_scrolls``) và trả mọi bài đã thấy."""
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
            if sum(map(usable, posts.values())) >= limit if usable else len(posts) >= limit:
                break
            self.page.mouse.wheel(0, random.randint(1400, 2200))
            self._pause(1.8, 3.2)
            harvest()

        me = self.own_handle()
        result = [p for p in posts.values() if not me or p.author.lower() != me]
        logger.info("growth.search %r%s → %d bài", keyword, " (hàng đầu)" if top else "", len(result))
        return result if usable else result[:limit]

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

    def read_thread_context(
        self, post_url: str, *, own_handle: Optional[str] = None,
        focus_thread_id: Optional[str] = None, expected_root_id: Optional[str] = None,
        max_turns: int = 6,
    ) -> ThreadContext:
        """Read one canonical page in the existing session; never open media or send.

        Complete describes only the bounded visible text branch. Callers must still
        check topic/fact policy and media dependency, and reread before publication.
        """
        parsed = _context_url(post_url)
        own = own_handle if own_handle is not None else self.own_handle()
        if parsed is None:
            return _context_snapshot("held", "invalid_context_url", "", own)
        if type(max_turns) is not int or not 1 <= max_turns <= 6:
            return _context_snapshot("held", "invalid_context_bounds", parsed[0], own)
        url = parsed[0]
        self._payloads.clear()
        try:
            self.page.goto(url, wait_until="domcontentloaded", timeout=60000)
            self._pause(3.0, 5.0)
            self._check_session()
            actual = _context_url(self.page.url)
            if actual is None or actual[1:] != parsed[1:]:
                return _context_snapshot("held", "context_redirected", url, own)
            captured = [*self._embedded_payloads(wide=True, strict=True), *self._payloads]
        except ThreadsSessionInvalidError:
            raise
        except Exception:
            return _context_snapshot("held", "context_read_error", url, own)
        result = screened_thread_context(captured, url, own_handle=own,
                                         focus_thread_id=focus_thread_id,
                                         expected_root_id=expected_root_id, max_turns=max_turns)
        # Preserve the initial reader's public error contract; the shared
        # preflight helper still exposes the precise encoding hold diagnostic.
        if result.reason == "context_screen_encoding":
            return _context_snapshot("held", "context_read_error", url, own)
        return result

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

    def _original_observation(self, text: str, baseline: set[str], submitted: datetime) -> Optional[dict]:
        now = datetime.now(timezone.utc)
        response_nodes = _publication_nodes(list(self._payloads))
        response_ids = {node.get("code") for node in response_nodes}
        nodes = _publication_nodes([*self._payloads, *self._embedded_payloads(wide=True, strict=True)])
        conflicting = _publication_conflicts(nodes)
        matches = {}
        for node in nodes:
            info = node.get("text_post_app_info")
            info = info if isinstance(info, dict) else {}
            user, caption, code = node.get("user") or {}, node.get("caption") or {}, node.get("code")
            author = user.get("username") if isinstance(user, dict) else None
            content = caption.get("text") if isinstance(caption, dict) else None
            created = _as_dt(node.get("taken_at"))
            if (not isinstance(code, str) or not _CONTEXT_ID.fullmatch(code) or code in baseline or code in conflicting
                    or not isinstance(author, str) or author.lower() != self.own_handle()
                    or not isinstance(content, str) or " ".join(content.split()) != " ".join(text.split())
                    or info.get("is_reply") is not False
                    or any(owner.get(key) not in (None, "", False) for owner in (node, info) for key in _PARENT_KEYS)
                    or info.get("reply_to_author") or created is None or created.utcoffset() is None):
                continue
            floor = datetime.fromtimestamp(int(submitted.timestamp()), timezone.utc)
            if not floor <= created <= now:
                continue
            matches[code] = dict(author=author, content=content, thread_id=code,
                post_url=f"{THREADS_HOST}/@{author}/post/{code}", parent_code=None,
                is_original=True, created_at=created.isoformat(), observed_at=now.isoformat(),
                baseline_ids=sorted(baseline), baseline_read=True, fresh=True,
                source="response_payload" if code in response_ids else "fresh_page_payload")
        return next(iter(matches.values())) if len(matches) == 1 else None

    def _reply_observation(self, payloads: list[Any], text: str, parent: str) -> Optional[dict]:
        nodes = _publication_nodes(payloads)
        conflicting = _publication_conflicts(nodes)
        aliases, identities, full_ids, user_ids = {}, {}, {}, {}
        native_parents, legacy_parents = {}, {}
        observed, malformed = set(), set()

        def native_id(value):
            if type(value) is int:
                value = str(value)
            if (not isinstance(value, str) or len(value) > 80
                    or re.fullmatch(r"[1-9][0-9]*(?:_[1-9][0-9]*)?", value) is None):
                return None
            return value

        # Preserve every identity and relation observation before selecting a reply.
        # A duplicate/partial record must not overwrite a conflicting native ID.
        for node in nodes:
            code = node.get("code")
            if not isinstance(code, str) or not _CONTEXT_ID.fullmatch(code):
                continue
            user, caption, info = node.get("user"), node.get("caption"), node.get("text_post_app_info")
            info = info if isinstance(info, dict) else {}
            if (isinstance(user, dict) and isinstance(user.get("username"), str) and user["username"].strip()
                    and isinstance(caption, dict) and isinstance(caption.get("text"), str)
                    and type(info.get("is_reply")) is bool):
                observed.add(code)
            if isinstance(user, dict):
                for key in ("id", "pk"):
                    if user.get(key) is None:
                        continue
                    owner = native_id(user[key])
                    if owner is None or "_" in owner:
                        conflicting.add(code)
                    else:
                        user_ids.setdefault(code, set()).add(owner)
            for key in ("id", "pk"):
                if node.get(key) is None:
                    continue
                ref = native_id(node[key])
                if ref is None or (key == "pk" and "_" in ref):
                    conflicting.add(code)
                    continue
                identity = ref.split("_", 1)[0]
                identities.setdefault(code, set()).add(identity)
                if key == "id" and "_" in ref:
                    full_ids.setdefault(code, set()).add(ref)
                for alias in (ref, identity):
                    aliases.setdefault(alias, set()).add(code)
            legacy_parents.setdefault(code, set()).update(_relation_refs(node, _PARENT_KEYS))
            for owner in (node, info):
                if owner.get("reply_to_post_id") is None:
                    continue
                ref = native_id(owner["reply_to_post_id"])
                if ref is None:
                    malformed.add(code)
                else:
                    native_parents.setdefault(code, set()).add(ref)
        conflicting.update(code for code, values in identities.items() if len(values) != 1)
        conflicting.update(code for code, values in user_ids.items() if len(values) != 1)
        for code, values in full_ids.items():
            owners = {value.split("_", 1)[1] for value in values}
            if len(values) != 1 or (user_ids.get(code) and owners != user_ids[code]):
                conflicting.add(code)
        for codes in aliases.values():
            if len(codes) > 1:
                conflicting.update(codes)

        def resolved_parents(code):
            if code in malformed:
                return None
            relations = set(legacy_parents.get(code, ()))
            for ref in native_parents.get(code, ()):
                codes = aliases.get(ref, set())
                if not codes and native_post_id(parent) == ref.split("_", 1)[0]:
                    relations.add(parent)  # bài cha không nằm trong payload: số bài vẫn chỉ đúng một bài (PLAN-279)
                    continue
                if len(codes) != 1:
                    return None
                target = next(iter(codes))
                if target not in observed or target in conflicting:
                    return None
                relations.add(target)
            return relations

        matches = {}
        for node in nodes:
            code = node.get("code")
            user, caption, info = node.get("user"), node.get("caption"), node.get("text_post_app_info")
            info = info if isinstance(info, dict) else {}
            author = user.get("username") if isinstance(user, dict) else None
            content = caption.get("text") if isinstance(caption, dict) else None
            if (not isinstance(code, str) or not _CONTEXT_ID.fullmatch(code) or code == parent or code in conflicting
                    or not isinstance(author, str) or author.lower() != self.own_handle()
                    or not isinstance(content, str) or " ".join(content.split()) != " ".join(text.split())
                    or info.get("is_reply") is not True or resolved_parents(code) != {parent}):
                continue
            matches[code] = dict(author=author, content=content, thread_id=code,
                post_url=f"{THREADS_HOST}/@{author}/post/{code}", parent_code=parent,
                parent_source="reply_relation", is_original=False,
                observed_at=datetime.now(timezone.utc).isoformat())
        return next(iter(matches.values())) if len(matches) == 1 else None

    def create_post(self, text: str, dry_run: bool = False, *, before_submit=None, proof=None) -> Optional[str]:
        """Compose exact text and attempt one submit. Guarded callers require fresh original proof."""
        state = proof if isinstance(proof, dict) else {}
        state.clear()
        state.update(submit_attempted=False, before_submit_called=False)
        guarded = before_submit is not None or isinstance(proof, dict)
        pg = self.page
        if (pg.viewport_size or {}).get("width", 0) < 1100:
            pg.set_viewport_size({"width": 1280, "height": 900})
        self._payloads.clear()
        pg.goto(f"{THREADS_HOST}/", wait_until="domcontentloaded", timeout=60000)
        self._pause(3.0, 5.0)
        self._check_session()
        try:
            dialog, box = self._open_composer()
        except RuntimeError:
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
        if " ".join((box.inner_text() or "").split()) != " ".join(text.split()):
            box.fill("")
            box.click(force=True)
            pg.keyboard.insert_text(text)
            self._pause(0.8, 1.2)
            if " ".join((box.inner_text() or "").split()) != " ".join(text.split()):
                raise RuntimeError("Exact composer text mismatch")
        buttons = dialog.get_by_role("button", name=POST_BUTTON_RE)
        if not buttons.count():
            buttons = pg.get_by_role("button", name=POST_BUTTON_RE)
        if buttons.count() != 1:
            raise RuntimeError("Post button missing or ambiguous")
        button = buttons.first
        deadline = time.time() + 10
        while time.time() < deadline and button.get_attribute("aria-disabled") == "true":
            time.sleep(0.5)
        if button.get_attribute("aria-disabled") == "true":
            raise RuntimeError("Post button disabled before submit")
        if dry_run:
            pg.keyboard.press("Escape")
            return None
        baseline = set()
        if guarded:
            nodes = _publication_nodes([*self._payloads, *self._embedded_payloads(wide=True, strict=True)])
            baseline = {node["code"] for node in nodes if isinstance(node.get("code"), str)
                        and str((node.get("user") or {}).get("username", "")).lower() == self.own_handle()}
            state.update(baseline_ids=sorted(baseline), baseline_read=True,
                         baseline_read_at=datetime.now(timezone.utc).isoformat())
        if before_submit is not None:
            state["before_submit_called"] = True
            before_submit()
        submitted = _as_dt(state.get("submitted_at")) or datetime.now(timezone.utc)
        self._payloads.clear()
        if self.on_submit is not None:
            self.on_submit()
        state["submit_attempted"] = True
        button.click(timeout=10000)  # Never retry a possibly successful click.
        deadline, url, confirmed = time.time() + 45, None, False
        while time.time() < deadline:
            self._pause(1.0, 1.5)
            if self.adapter._page_has_publish_error():
                raise RuntimeError("Threads reported a publish error")
            if guarded:
                observation = self._original_observation(text, baseline, submitted)
                if observation:
                    state.update(observation)
                    return observation["post_url"]
            else:
                url = self._own_post_in_payloads(text)
                if url or pg.get_by_text(POSTED_TOAST_RE).count():
                    confirmed = True
                    break
            if not pg.locator('div[role="dialog"]:has(div[role="textbox"][contenteditable="true"])').count():
                break
        found = self._find_own_post(text, strict=guarded)
        if guarded:
            observation = self._original_observation(text, baseline, submitted)
            if observation:
                state.update(observation)
                return observation["post_url"]
            raise RuntimeError("Original submission is unconfirmed; no fresh exact original proof")
        if found or confirmed:
            return found or url
        raise RuntimeError("Submission is unconfirmed; do not retry")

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

    def load_own_replies(self, scrolls: int = 2) -> None:
        """Mở trang trả lời của chính mình để payload có các câu vừa gửi. Trang cá nhân chỉ có bài gốc (PLAN-279)."""
        me = self.own_handle()
        if not me:
            return
        self._payloads.clear()
        self.page.goto(f"{THREADS_HOST}/@{me}/replies", wait_until="domcontentloaded", timeout=60000)
        self._pause(3.0, 4.5)
        self._check_session()
        for _ in range(max(0, scrolls)):
            self.page.mouse.wheel(0, random.randint(1800, 2800))
            self._pause(1.2, 2.0)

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
        """Compose exact copy and make at most one actual submit; no click/key replay."""
        state = proof if isinstance(proof, dict) else {}
        state.clear()
        state.update(submit_attempted=False, before_submit_called=False)
        target = _context_url(post_url)
        if target is None:
            raise RuntimeError("Invalid Threads parent URL")
        self._payloads.clear()
        self.page.goto(target[0], wait_until="domcontentloaded", timeout=60000)
        self._pause(3.0, 5.0)
        self._check_session()
        box = self.adapter._find_first_visible(INLINE_REPLY_SELECTORS, timeout_ms=8000)
        if box is None:
            button = self.adapter._find_first_visible(REPLY_BUTTON_SELECTORS, timeout_ms=5000)
            if button is None:
                raise ReplyUnavailableError("Reply composer unavailable")
            button.click()
            self._pause(1.2, 2.2)
            box = self.adapter._find_first_visible(tuple(self.adapter.TEXTBOX_SELECTORS), timeout_ms=10000)
        if box is None:
            raise RuntimeError("Reply textbox unavailable")
        here = _context_url(self.page.url)
        if here is None or here[1:] != target[1:]:
            raise RuntimeError("Trang không còn đúng bài đích")
        self._fill_reply_box(box, text)
        if " ".join((box.inner_text() or "").split()) != " ".join(text.split()):
            raise RuntimeError("Exact reply composer text mismatch")
        if before_submit is not None:
            state["before_submit_called"] = True
            before_submit()
        self._payloads.clear()
        state["submit_attempted"] = True
        if not self._click_inline_send(box):  # False guarantees no inline click occurred.
            state["submit_attempted"] = False
            button = self._reply_post_button(box)
            if button is None or not self.adapter._wait_for_post_button_ready(button):
                raise RuntimeError("Reply submit unavailable before click")
            state["submit_attempted"] = True
            button.click(timeout=10000)
        deadline = time.time() + 25
        while time.time() < deadline:
            self._pause(0.5, 1.0)
            if self.adapter._page_has_publish_error():
                raise RuntimeError("Threads reported a reply error")
            if isinstance(proof, dict):
                # Composer clearance is not evidence that the exact reply was observed.
                self._check_session()
                observed_payloads = [*self._payloads, *self._embedded_payloads(wide=True, strict=True)]
                if self._reply_observation(observed_payloads, text, target[2]) is not None:
                    break
            elif self._composer_cleared(box) or self._own_post_in_payloads(text):
                break
        self._check_session()
        payloads = [*self._payloads]
        if isinstance(proof, dict):
            payloads.extend(self._embedded_payloads(wide=True, strict=True))
            observation = self._reply_observation(payloads, text, target[2])
            if observation is None:
                return None
            state.update(observation)
            return observation["post_url"]
        matches = {}
        for payload in payloads:
            for post in posts_from_payload(payload, "", keep_closed=True):
                if (post.author.lower() == self.own_handle()
                        and " ".join(post.content.split()) == " ".join(text.split())
                        and post.thread_id != target[2]):
                    parent = relation_parent(payloads, post.author, post.thread_id, target[2])
                    if parent:
                        matches[post.thread_id] = (post, parent)
        if len(matches) != 1:
            return None
        post, parent = next(iter(matches.values()))
        state.update(author=post.author, content=post.content, post_url=post.post_url,
                     thread_id=post.thread_id, parent_code=parent, parent_source="reply_relation",
                     is_original=False, observed_at=datetime.now(timezone.utc).isoformat())
        return post.post_url

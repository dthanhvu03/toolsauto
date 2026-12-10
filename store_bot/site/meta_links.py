"""Mã giảm Facebook / Instagram lấy ngay trên web (PLAN-214, chủ bot 10/12/2026).

Khách dán link món, chọn kênh; web trả link Shopee đã gắn mã giảm của kênh đó. Link web KHÔNG hoàn tiền (chủ bot:
«tạo ở trên này thì không phải hoàn, vào tele thì mới tính hoàn»): sub_id chung `WEBMAGIA`, không gắn khách.

Chống spam (chủ bot: «anh sợ chống spam»):
- Link không gắn ai nên dùng chung theo (món, kênh, ngày VN): hỏi lại món đã có link không tốn lượt ký AffiPad.
- Mỗi IP: ASK lượt hỏi / cửa sổ, NEW link mới / cửa sổ, NEW_DAY link mới / ngày.
- Trần chung DAILY_CAP link mới / ngày, đếm trong tệp đệm (restart không xoá) để AffiPad còn lượt cho khách bot.
- Ký lần lượt, cách nhau GAP giây; chờ hàng quá WAIT giây thì báo đông.
- Link ngắn như bot (chủ bot 10/12: «trên web vẫn dùng an_redir»): rút gọn qua cầu nối shopee-mcp (`shorten`) rồi mới
  ký; cầu nối bận / lỗi thì ký thẳng an_redir. Web gọi cầu nối tối đa DAILY_CAP lần / ngày, cách nhau GAP giây.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cashback_bot.affiliate import build_an_redir
from cashback_bot.affipad import is_meta_signed
from cashback_bot.shopee_resolve import from_target
from cashback_bot.shopee_url import canonical_product_url, parse_shopee_target
from store_bot.site.guard import RateLimiter

logger = logging.getLogger("store_bot")

SUB_ID = "WEBMAGIA"  # đúng 8 ký tự; xem riêng trong báo cáo Shopee như WEBFLASH
PRESETS = {"fb": "fb_reels", "ig": "ig_reels"}
ASK = (20, 600)
NEW = (5, 600)
NEW_DAY = 20
DAILY_CAP = 300
GAP = 2.0
WAIT = 15.0
RESOLVED_MAX = 2000
ICT = timezone(timedelta(hours=7))
CACHE_PATH = Path(__file__).resolve().parents[2] / "storage/db/config/site_meta_links.json"


@dataclass(frozen=True)
class MetaLink:
    status: str  # ok | bad_link | limit | full | busy | off | fail
    url: str = ""
    voucher: bool = False
    shop_id: int = 0
    item_id: int = 0


class MetaLinks:
    def __init__(self, sign: Callable[[str, str], str | None] | None, affiliate_id: str,
                 resolve: Callable[[str], tuple[int, int] | None] | None = None,
                 cache_path: Path | None = CACHE_PATH, clock: Callable[[], float] = time.time,
                 sleep: Callable[[float], None] = time.sleep,
                 shorten: Callable[[str, str], str | None] | None = None):
        self._sign, self._affiliate_id, self._resolve, self._shorten = sign, affiliate_id, resolve, shorten
        self._cache_path, self._clock, self._sleep = cache_path, clock, sleep
        self._ask = RateLimiter(*ASK, clock=clock)
        self._new = RateLimiter(*NEW, clock=clock)
        self._new_day = RateLimiter(NEW_DAY, 86400, clock=clock)
        self._lock = threading.Lock()  # sổ link + đếm ngày
        self._signing = threading.Lock()  # ký lần lượt
        self._last_sign = 0.0
        self._resolved: dict[str, tuple[int, int]] = {}
        self._day, self._count, self._links = self._read()

    @property
    def enabled(self) -> bool:
        return self._sign is not None and self._affiliate_id.isdigit()

    def _short(self, product: str) -> str | None:
        """Link s.shopee.vn từ cầu nối (sub_id WEBMAGIA); None khi không có cầu nối hoặc cầu nối lỗi."""
        if self._shorten is None:
            return None
        try:
            short = self._shorten(product, SUB_ID)
        except Exception:  # cầu nối lỗi gì cũng không được làm hỏng lượt lấy mã
            logger.exception("[Site] rút gọn link mã giảm lỗi")
            return None
        return short if short and short.startswith("https://s.shopee.vn/") else None

    def _today(self) -> str:
        return datetime.fromtimestamp(self._clock(), ICT).strftime("%Y%m%d")

    def _read(self) -> tuple[str, int, dict[str, list]]:
        today = self._today()
        if self._cache_path is None or not self._cache_path.exists():
            return today, 0, {}
        try:
            data = json.loads(self._cache_path.read_text(encoding="utf-8"))
            if data.get("day") != today:
                return today, 0, {}
            links = {str(k): v for k, v in data.get("links", {}).items() if isinstance(v, list) and len(v) == 2}
            return today, int(data.get("count") or 0), links
        except (OSError, ValueError, AttributeError, TypeError) as exc:
            logger.warning("[Site] tệp đệm link mã giảm hỏng: %s", type(exc).__name__)
            return today, 0, {}

    def _roll(self) -> None:
        """Sang ngày mới (giờ VN): xoá link cũ, đếm lại từ 0. Gọi khi đang giữ self._lock."""
        today = self._today()
        if today != self._day:
            self._day, self._count, self._links = today, 0, {}

    def _write(self) -> None:
        if self._cache_path is None:
            return
        with self._lock:
            snapshot = {"day": self._day, "count": self._count, "links": dict(self._links)}
        try:
            self._cache_path.parent.mkdir(parents=True, exist_ok=True)
            self._cache_path.write_text(json.dumps(snapshot), encoding="utf-8")
        except OSError as exc:
            logger.warning("[Site] không ghi được tệp đệm link mã giảm: %s", exc)

    def _ids(self, text: str, ip: str) -> tuple[int, int] | None | str:
        target = parse_shopee_target(text[:500])
        if target is None:
            return None
        found = from_target(target)
        if found is not None:
            return found.shop_id, found.item_id
        short = target.short_url or ""
        if short in self._resolved:
            return self._resolved[short]
        if self._resolve is None:
            return None
        if not self._new.allow(ip):  # đọc link rút gọn cũng gọi mạng: tính như một lượt mới
            return "limit"
        ids = self._resolve(short)
        if ids is not None:
            if len(self._resolved) >= RESOLVED_MAX:
                self._resolved.clear()
            self._resolved[short] = ids
        return ids

    def make(self, ip: str, text: str, channel: str) -> MetaLink:
        if not self.enabled:
            return MetaLink("off")
        if channel not in PRESETS or not text:
            return MetaLink("bad_link")
        if not self._ask.allow(ip):
            return MetaLink("limit")
        ids = self._ids(text, ip)
        if ids == "limit":
            return MetaLink("limit")
        if ids is None:
            return MetaLink("bad_link")
        shop_id, item_id = ids
        key = f"{shop_id}:{item_id}:{channel}"
        with self._lock:
            self._roll()
            hit = self._links.get(key)
            full = self._count >= DAILY_CAP
        if hit:
            return MetaLink("ok", str(hit[0]), bool(hit[1]), shop_id, item_id)
        if full:
            return MetaLink("full", shop_id=shop_id, item_id=item_id)
        if not self._new.allow(ip) or not self._new_day.allow(ip):
            return MetaLink("limit", shop_id=shop_id, item_id=item_id)
        if not self._signing.acquire(timeout=WAIT):
            return MetaLink("busy", shop_id=shop_id, item_id=item_id)
        try:
            with self._lock:
                self._roll()
                hit = self._links.get(key)
                if not hit and self._count >= DAILY_CAP:
                    return MetaLink("full", shop_id=shop_id, item_id=item_id)
                if not hit:
                    self._count += 1  # tính cả lượt ký lỗi: lỗi dồn dập cũng không vượt trần
            if hit:
                return MetaLink("ok", str(hit[0]), bool(hit[1]), shop_id, item_id)
            wait = GAP - (self._clock() - self._last_sign)
            if wait > 0:
                self._sleep(wait)
            self._last_sign = self._clock()
            product = canonical_product_url(shop_id, item_id)
            try:
                plain = build_an_redir(product, self._affiliate_id, SUB_ID)
            except ValueError:
                return MetaLink("fail", shop_id=shop_id, item_id=item_id)
            short = self._short(product)
            signed = self._sign(short or plain, PRESETS[channel])
            voucher = bool(signed and signed.startswith("https://") and is_meta_signed(signed))
            if not voucher:
                logger.warning("[Site] ký mã %s lỗi item=%s", channel, item_id)
                self._write()
                return MetaLink("ok", plain, False, shop_id, item_id)  # vẫn mua được, chỉ chưa có mã
            with self._lock:
                self._links[key] = [signed, True]
            self._write()
            return MetaLink("ok", signed, True, shop_id, item_id)
        finally:
            self._signing.release()

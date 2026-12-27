"""Deal hời tự động (PLAN-100, chủ bot 2026-10-28: «tự update tự gửi, cứ có là gửi, 1 deal cũng gửi»).

Thay hai lượt cố định 12:08 / 20:08 (chủ bot duyệt 2026-10-27; docs/cashback/CASHBACK_ADDLIVETAG_EXTRA_INCOME.md mục 2B, 7).

- Khách tự chọn tối đa 3 danh mục ở /thongbao → 🛍️ Deal hời. Chọn danh mục là đồng ý nhận.
- Tắt mặc định: admin bật ở ⚙️ Cài đặt → 📣 Nhắc mùa sale → 🔥 Deal hời (`bot_state.deals_enabled`).
- Quét mỗi giờ tròn 7:00–21:00 giờ VN, luồng nền. Giờ chẵn 5 từ khoá đầu của danh mục, giờ lẻ phần còn lại; đủ 10
  danh mục. Với mỗi từ khoá lấy top món bán chạy (AddLiveTag Market Search), kiểm lịch sử giá 30 ngày; «hời thật» =
  giá hôm nay rẻ hơn giá thường ngày (trung vị 30 ngày) từ 10%, đánh giá ≥ 4,5, bán ≥ 100 / 30 ngày. Từ 08/12
  (PLAN-206, chủ bot «sao deal ít vậy») bỏ điều kiện «thấp nhất 30 ngày» (chỉ còn là nhãn) và giữ 10 món / danh mục.
  Không dùng % giảm shop tự ghi (dữ liệu thật: «giảm 36%» mà đắt hơn thường ngày). Số hoàn tính như thẻ link.
- Kho deal `bot_state.deals_pool`: món đạt chuẩn với lần thấy đầu (`first`) và lần gần nhất còn hời (`seen`); 24 giờ
  không thấy lại thì bỏ. Admin ❌ bỏ món (`deals_removed`): không gửi, không hiện ở 🔥 Deal hôm nay.
- Trước khi lưu kho, soát giá Shopee hiện tại mọi món còn hiện (PLAN-206, `verify_prices`): lên giá hay hết hàng thì bỏ,
  giảm thêm thì lấy giá mới. Tin deal, 🔥 Deal hôm nay và web chondogiadung cùng đọc kho đã soát.
- Sau mỗi lượt quét, trong 8:00–22:00 và không có tin nhắc sale trong 3 giờ: khách có món mới (thấy lại trong 2 giờ 30,
  chưa gửi khách đó trong 3 ngày) thuộc danh mục của mình thì gửi, 1 món cũng gửi, tối đa 3 món / tin. Mỗi khách tối đa
  4 tin / ngày, cách nhau ≥ 2 giờ. Không duyệt từng lượt (chủ bot muốn tự gửi).
- Gửi qua hàng đợi chung (category `deal`). Khách bấm món (`u:dl:<shop>:<item>`) thì bot tạo link như khi khách tự
  dán link: cùng thẻ, cùng cách tính, đơn tính đúng người. Không tạo sẵn link hàng loạt.
Lượt quét gần nhất ở `bot_state.deals_scan` (JSON): hour · status (building · done · error) · found · new · sent ·
checked (nguồn soát giá, số món bỏ / đổi giá).
"""

from __future__ import annotations

import html
import json
import logging
import re
import sqlite3
import threading
import time as clock
import unicodedata
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime, time, timedelta, timezone
from urllib.parse import urlsplit

import requests

from cashback import engagement, gu_scan, sale_calendar, upsell
from cashback.affiliate import build_an_redir
from cashback.config import load_settings
from cashback.db import TrackingRepository, enqueue_event
from cashback.messages import DEALS_CHANGE_HINT, DEALS_INFER_HINT, DEALS_PICK_HINT, PROMO_TAG
from cashback.money import format_vnd
from cashback.notify_dispatch import NotifyConfig, customer_block_reason
from cashback.chocode import BATCH as CHOCODE_BATCH
from cashback.chocode import ChoCodePrices
from cashback.price_watch import PriceHistoryClient, PricePoint, PriceWatchError
from cashback.pricing import cashback_for
from cashback.product_data import ProductDataError, quote_from_payload
from cashback.sale_calendar import ICT
from cashback.shopee_shortener import shorten_shopee_url
from cashback.shopee_url import ShopeeTarget

logger = logging.getLogger("cashback")

MARKET_URL = "https://data.addlivetag.com/search/market.php"
ENABLED_KEY = "deals_enabled"
CATS_PREFIX = "deal_cats:"
CATEGORY = "deal"
REPEAT_GAP = timedelta(days=3)
MAX_CATS = 3
PER_CAT = 10  # PLAN-206: 5 → 10 (chủ bot thấy deal ít)
PER_MESSAGE = 3
MIN_DROP = 0.10
MIN_RATING = 4.5
MIN_SOLD = 100
# Dữ liệu thật 2026-10-27: 15 món / từ khoá chỉ ra 0–2 deal mỗi danh mục; 30 món ra khoảng 3.
# Từ khoá: 5 đầu cho lượt giờ chẵn, phần sau cho lượt giờ lẻ (`keywords_for`).
PER_KEYWORD = 30
# AddLiveTag lịch sử giá giới hạn 600 món / phút / IP (vượt là 429): giãn nhịp ở mức 500 món / phút.
HISTORY_ITEMS_PER_MIN = 500
CATEGORIES = {
    "nu": ("👗 Thời trang nữ", ("áo thun nữ", "váy nữ", "quần jean nữ", "áo khoác nữ", "chân váy",
                               "áo sơ mi nữ", "đầm công sở", "quần ống rộng nữ", "áo croptop", "túi xách nữ")),
    "nam": ("👕 Thời trang nam", ("áo thun nam", "quần jean nam", "áo polo nam", "áo khoác nam", "quần short nam",
                                 "áo sơ mi nam", "quần kaki nam", "quần jogger nam", "ví nam", "dép nam")),
    "dep": ("💄 Làm đẹp", ("kem chống nắng", "sữa rửa mặt", "serum", "son môi", "tẩy trang",
                          "toner", "kem dưỡng ẩm", "mặt nạ", "dầu gội", "sữa tắm")),
    "be": ("🍼 Mẹ & Bé", ("bỉm", "sữa bột", "quần áo trẻ em", "bình sữa", "khăn ướt",
                         "sữa tắm cho bé", "xe đẩy em bé", "giày trẻ em", "balo trẻ em", "yếm ăn dặm")),
    "nha": ("🏠 Nhà cửa", ("chăn ga gối", "đồ dùng nhà bếp", "hộp đựng thực phẩm", "đèn ngủ", "kệ để đồ",
                          "cây lau nhà", "móc treo quần áo", "khăn tắm", "giỏ đựng đồ", "rèm cửa")),
    "dien": ("📱 Điện tử & phụ kiện", ("tai nghe bluetooth", "sạc dự phòng", "cáp sạc", "ốp lưng điện thoại",
                                      "loa bluetooth", "chuột không dây", "bàn phím", "giá đỡ điện thoại",
                                      "đồng hồ thông minh", "củ sạc nhanh")),
    "thethao": ("🏃 Thể thao", ("giày thể thao", "thảm yoga", "quần áo thể thao", "bình nước thể thao", "dây nhảy",
                               "tạ tay", "găng tay tập gym", "balo thể thao", "vợt cầu lông", "tất thể thao")),
    "anvat": ("🍪 Bách hoá & ăn vặt", ("đồ ăn vặt", "bánh kẹo", "cà phê", "mì ăn liền", "nước giặt",
                                      "hạt dinh dưỡng", "trà", "khô gà", "nước xả vải", "giấy vệ sinh")),
    "thucung": ("🐾 Thú cưng", ("thức ăn cho mèo", "cát vệ sinh mèo", "thức ăn cho chó", "đồ chơi thú cưng",
                               "pate cho mèo", "sữa tắm cho chó", "vòng cổ thú cưng", "nhà cho mèo")),
    "dochoi": ("🧸 Đồ chơi", ("đồ chơi lắp ráp", "gấu bông", "mô hình", "đồ chơi giáo dục", "xe đồ chơi",
                             "búp bê", "đồ chơi xếp hình", "slime", "xe điều khiển từ xa", "bộ đồ chơi nấu ăn")),
    # Theo mùa (chủ bot 10/12/2026 duyệt ý 5): chỉ quét trong mùa Tết (`SEASONAL`), dọn nhà đón Tết gộp ở đây để không
    # thêm lượt cho «Nhà cửa». Chủ bot 10/12 «tăng món Tết»: 16 từ khoá, mỗi lượt quét một nửa (`category_keywords`),
    # tức +8 lượt Market Search, ≤240 món lịch sử giá, ≤10 lượt product-data mỗi danh mục Tết.
    "tet": ("🧧 Sắm Tết", ("hộp quà tết", "bánh kẹo tết", "giỏ quà tết", "đồ trang trí tết", "hạt dưa",
                         "mứt tết", "bao lì xì", "hoa mai giả",
                         "hạt điều rang muối", "bánh quy hộp thiếc", "khay đựng mứt tết", "câu đối tết", "cành đào giả",
                         "đèn lồng tết", "trà quà biếu", "dây treo trang trí tết")),
    # Chủ bot 10/12/2026: «danh mục đồ tết nữ và đồ tết nam». Cũng theo mùa, cũng 16 từ khoá chia hai nửa.
    "tetnu": ("🌸 Đồ Tết nữ", ("áo dài nữ", "áo dài cách tân nữ", "váy tết", "đầm dự tiệc", "áo len nữ",
                             "set áo dài", "áo khoác dạ nữ", "chân váy dài",
                             "túi xách dự tiệc", "giày cao gót", "áo dài cho mẹ", "áo dài trơn nữ", "khăn choàng nữ",
                             "bông tai nữ", "áo dài bé gái", "váy len nữ")),
    "tetnam": ("👔 Đồ Tết nam", ("áo dài nam", "áo dài cách tân nam", "áo sơ mi nam dài tay", "quần âu nam",
                               "áo len nam", "áo khoác dạ nam", "bộ vest nam", "giày tây nam",
                               "thắt lưng nam", "áo polo nam", "áo dài bé trai", "giày lười nam", "đồng hồ nam",
                               "ví da nam", "áo khoác nam mùa đông", "quần kaki nam")),
    # Chủ bot 10/12/2026: «công cụ dụng cụ tết». Dọn nhà, gói bánh chưng, trang trí; đồ lau dọn chuyển từ «Sắm Tết» sang.
    "tetdc": ("🧹 Dụng cụ Tết", ("nồi luộc bánh chưng", "khuôn gói bánh chưng", "lá dong", "nước lau sàn",
                               "bình xịt tẩy rửa", "nước lau kính", "cây lau nhà", "chổi quét nhà",
                               "găng tay cao su", "khăn lau đa năng", "thang nhôm gấp", "bàn chải cọ nhà vệ sinh",
                               "dây đèn led trang trí", "chậu cây cảnh", "bình hoa", "túi đựng rác")),
}
POOL_KEY = "deals_pool"
# Danh mục theo mùa: ngoài mùa thì không quét (khách đã chọn thì chỉ không có món mới).
SEASONAL = {"tet": sale_calendar.tet_season, "tetnu": sale_calendar.tet_season, "tetnam": sale_calendar.tet_season,
            "tetdc": sale_calendar.tet_season}
# Danh mục theo mùa nới lượt bán (chủ bot 10/12 «tăng món Tết»): đồ Tết chỉ bán mạnh vài tuần, 30 ngày qua ít đơn hơn đồ
# quanh năm. Mức rẻ hơn thường ngày vẫn từ MIN_DROP: deal vẫn phải rẻ thật.
SEASONAL_MIN_SOLD = 30
# Trưng bày Tết (trang /tet của chondogiadung, chủ bot 10/12: «không gian trưng bày tết không cần món giảm giá»): món
# Tết đánh giá tốt, bán chạy, còn hàng, có ảnh, giá nào cũng được. Lấy từ chính dữ liệu lượt quét, không gọi thêm API.
SHOWCASE_KEY = "deals_tet_showcase"
SHOWCASE_KEEP = timedelta(hours=26)  # hai nửa từ khoá xen kẽ, qua đêm (không quét 22:00–7:00) vẫn còn món
SHOWCASE_PER_CAT = 150  # mỗi danh mục Tết giữ bấy nhiêu món, chia đều theo góc (chủ bot 10/12: «get hết»)
# Chủ bot 10/12: «get hết đồ nữ và đồ nam»: trong mùa Tết, món của «Thời trang nữ / nam» quanh năm (đã quét sẵn mỗi giờ)
# cũng lên góc «Đồ Tết nữ / nam». Không gọi thêm API.
SHELF_FROM = {"nu": "tetnu", "nam": "tetnam"}
# Món bán chạy đang đắt hơn thường ngày (ý 6, chủ bot 10/12/2026): lấy từ chính dữ liệu lượt quét, không gọi thêm API.
# PLAN-241 (chủ bot 19/12: «hiển thị sản phẩm Shopee đánh giá cao lên web, các ngành hàng luôn»): món ngành quanh năm
# đánh giá cao, bán chạy, không cần giảm giá, cho trang /danh-muc của web. Lấy từ chính dữ liệu lượt quét, không gọi thêm API.
TOP_KEY = "deals_top_rated"
TOP_MIN_RATING = 4.8
TOP_MIN_SOLD = MIN_SOLD
TOP_PER_CAT = 150
TOP_KEEP = SHOWCASE_KEEP  # hai nửa từ khoá xen kẽ + nghỉ đêm như trưng bày Tết
GU_KEY = "deals_gu"  # PLAN-246: món theo gu cho web, `gu_scan` ghi: {gu: {item_id: món}}
PRICEY_KEY = "deals_pricey"
PRICEY_MIN_UP = 0.10  # giá hôm nay cao hơn trung vị 30 ngày từ 10%
PRICEY_MAX_UP = 2.0  # cao hơn 200%: thường do đổi phân loại / giá ảo trong dữ liệu, bỏ
PRICEY_KEEP = 30  # giữ tối đa bấy nhiêu món, ưu tiên bán chạy
REMOVED_KEY = "deals_removed"
SCAN_KEY = "deals_scan"
# Dự phòng khi AddLiveTag ngừng tìm kiếm (503 «search_unavailable», 21/12/2026): quét lại món đã biết, xem StoredMarket.
MARKET_OK_KEY = "deals_market_ok"
STORED_MAX = timedelta(hours=72)  # sao / lượt bán lấy từ lần tìm thật gần nhất: quá hạn này thì thôi, không trưng số cũ
SCAN_HOURS = range(7, 22)  # 7:00 … 21:00 giờ VN, mỗi giờ một lượt
SEND_FROM, SEND_UNTIL = time(8), time(22)
DAILY_MAX = 4
USER_GAP = timedelta(hours=2)
FRESH = timedelta(hours=2, minutes=30)  # hai nửa từ khoá chạy xen kẽ: món được kiểm lại ít nhất 2 giờ / lần
FEED_FRESH = timedelta(hours=12)  # 🔥 Deal hôm nay ban đêm vẫn còn deal của lượt 21:00
POOL_KEEP = timedelta(hours=24)
HEADER = "🔥 <b>Deal mới vừa lên! Món rẻ thật cho bạn nè</b>"
INFER_HEADER = "🔥 <b>Deal mới vừa lên! Vài món hợp gu bạn</b>"
# Trạng thái lượt quét, và trạng thái lượt trưa / tối cũ (📊 Lịch sử cũ còn ghi).
STATUS_LABELS = {
    "building": "⏳ Đang quét", "done": "✅ Xong", "error": "🔴 Lỗi lấy dữ liệu",
    "draft": "📝 Chờ giờ gửi", "empty": "⚪ Không có deal đạt chuẩn", "skipped": "⏭ Bỏ hôm nay", "sent": "📤 Đã gửi",
    "missed": "⚪ Lỡ giờ, không gửi", "sale": "⏭ Nhường tin nhắc sale",
}
_running = threading.Lock()
# Soát giá giữa các lượt quét (PLAN-206 bổ sung, chủ bot 08/12: «phải theo shopee … kết hợp cả 2 nền tảng api»).
PRICE_KEY = "deals_price_check"
CHECK_EVERY = timedelta(minutes=15)  # AddLiveTag (không tốn lượt): tìm món vừa đổi giá
# Khoá ChoCode của chủ bot có 10.000 lượt (ảnh bảng điều khiển 08/12), nên soát thẳng giá Shopee mỗi 15 phút, cả ngày
# đêm: 96 lượt soát + 15 lượt quét ≈ 111 lượt / ngày, ≈ 3.300 / tháng. AddLiveTag vẫn đọc (không tốn lượt): món đổi
# giá thì soát ngay (cách lượt trước ≥ LIVE_GAP), và là nguồn dự phòng khi ChoCode lỗi hay hết hạn mức.
LIVE_EVERY = timedelta(minutes=15)
LIVE_GAP = timedelta(minutes=15)
LIVE_DAILY_CAP = 120  # chặn trên lượt ChoCode / ngày (kể cả lượt quét), phòng vòng lặp lỗi đốt hết lượt


@dataclass(frozen=True)
class Deal:
    item_id: int
    shop_id: int
    name: str
    price: int
    usual: int
    lowest_30d: bool
    cashback: int
    rating: float
    sold_30d: int
    # PLAN-205 Đợt 2: ảnh và tên shop từ Market Search, cho trang chondogiadung.id.vn.
    image: str = ""
    shop: str = ""

    @property
    def drop_percent(self) -> int:
        return round((self.usual - self.price) * 100 / self.usual) if self.usual else 0


class MarketSearchClient:
    def __init__(self, api_key: str, url: str = MARKET_URL, timeout: float = 30):
        self._api_key = api_key
        self._url = url
        self._timeout = timeout

    def top(self, keyword: str, limit: int = PER_KEYWORD) -> list[dict]:
        params = {"q": keyword, "sort": "sold_30d", "limit": limit, "price_min": 30000}
        try:
            response = requests.get(self._url, params=params, headers={"X-API-Key": self._api_key},
                                    timeout=self._timeout)
            payload = response.json()
        except (requests.RequestException, ValueError) as exc:
            raise PriceWatchError(type(exc).__name__) from exc
        if response.status_code != 200 or not isinstance(payload.get("products"), list):
            raise PriceWatchError(f"market_http_{response.status_code}")
        return [p for p in payload["products"] if isinstance(p, dict)]


def _stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def enabled(repo: TrackingRepository) -> bool:
    return repo.get_state(ENABLED_KEY) == "1"


# --- Danh mục khách chọn ----------------------------------------------------------------------------------------


def user_categories(repo: TrackingRepository, user: int) -> list[str]:
    raw = repo.get_state(f"{CATS_PREFIX}{user}") or ""
    return [key for key in raw.split(",") if key in CATEGORIES]


def toggle_category(repo: TrackingRepository, user: int, key: str) -> tuple[list[str], str]:
    """Bật / tắt một danh mục. Trả (danh mục sau khi đổi, lời nhắn)."""
    current = user_categories(repo, user)
    if key in current:
        current.remove(key)
        notice = f"Đã bỏ {CATEGORIES[key][0]}."
    elif len(current) >= MAX_CATS:
        return current, f"Chọn tối đa {MAX_CATS} danh mục thôi nha, bỏ bớt một mục trước đã."
    else:
        current.append(key)
        notice = f"Đã chọn {CATEGORIES[key][0]}. Có món mới rẻ thật là bot gửi bạn liền nha 🔥"
    repo.set_state(f"{CATS_PREFIX}{user}", ",".join(current))
    return current, notice


def subscribers(conn: sqlite3.Connection, now: datetime) -> dict[int, list[str]]:
    """Khách Telegram đã chọn danh mục, chưa chặn bot. Không blast deal sang Zalo (ID âm) — 2026-11-20."""
    rows = conn.execute("SELECT key, value FROM bot_state WHERE key LIKE ? AND value != ''", (CATS_PREFIX + "%",))
    cfg = NotifyConfig(True)
    found: dict[int, list[str]] = {}
    for key, value in rows:
        try:
            user = int(key.removeprefix(CATS_PREFIX))
        except ValueError:
            continue
        if user <= 0:
            continue
        cats = [c for c in value.split(",") if c in CATEGORIES]
        if cats and customer_block_reason(conn, {"category": CATEGORY, "chat_id": user}, cfg, now) is None:
            found[user] = cats
    return found


# --- Khách chưa chọn: bot đoán gu (chủ bot 2026-10-27: «khách chưa chọn thì gửi luôn, mà gửi phải thông minh») ----
# Thưa hơn và chặt hơn khách đã chọn: tối đa 2 tin / tuần, món rẻ hơn thường ngày ≥ 12%, tối đa 3 món, nói rõ vì sao
# đoán, có nút chọn danh mục / không nhận. Nhận 3 tin không tạo link nào thì dừng tới khi khách tạo link mới.
# Không gửi: khách đã chọn hay đã bỏ hết danh mục (`deal_cats:<id>` có mặt, kể cả rỗng), tắt 🛒 Nhắc ở /thongbao,
# chặn bot, 60 ngày không tạo link.
INFER_KEY = "deals_infer_enabled"  # bật mặc định; admin tắt thì = "0"
INFER_ACTIVE = timedelta(days=60)
INFER_GAP = timedelta(days=3)
INFER_MIN_DROP = 0.12
INFER_ITEMS = 3
INFER_STOP_AFTER = 3
HINTS = {
    "nu": ("nữ", "váy", "đầm", "croptop"),
    "nam": ("nam", "polo", "quần âu"),
    "dep": ("kem", "son", "serum", "trang điểm", "tẩy trang", "dưỡng", "cọ", "mặt nạ", "rửa mặt", "nước hoa", "phấn"),
    "be": ("bé", "trẻ em", "bỉm", "sơ sinh"),
    "nha": ("nhà", "bếp", "chăn ga", "gối nằm", "gối ngủ", "nệm", "topper", "đèn ngủ", "đèn bàn", "quạt", "nồi", "chảo",
            "kệ", "khung", "trải giường", "tủ lạnh"),
    "dien": ("điện thoại", "tai nghe", "sạc", "cáp", "loa", "bàn phím", "chuột", "ốp lưng", "laptop", "máy tính"),
    "thethao": ("thể thao", "giày", "yoga", "gym", "chạy bộ"),
    "anvat": ("ăn vặt", "bánh", "kẹo", "cà phê", "snack", "gà rán"),
    "thucung": ("chó", "mèo", "thú cưng"),
    "dochoi": ("đồ chơi", "lắp ráp", "mô hình", "gấu bông", "lego"),
}


def infer_enabled(repo: TrackingRepository) -> bool:
    return repo.get_state(INFER_KEY) != "0"


def _words(text: str | None) -> str:
    return " " + re.sub(r"[^\w]+", " ", (text or "").lower()) + " "


def guess(names: list[tuple[str | None, str | None]]) -> tuple[list[str], str]:
    """(danh mục đoán, tên món làm lý do) từ các link khách đã tạo (mới nhất trước). Món mới nặng ký hơn."""
    scores: dict[str, float] = {}
    reason: dict[str, str] = {}
    for rank, (product, category) in enumerate(names):
        text = _words(f"{product} {category}")
        unisex = " nam " in text and " nữ " in text  # «cho nam nữ»: không nói được gu theo giới tính
        for key, words in HINTS.items():
            if unisex and key in ("nam", "nu"):
                continue
            hits = sum(f" {w} " in text for w in words)  # khớp nhiều từ (sạc + cáp) nặng hơn một từ lẻ
            if hits:
                scores[key] = scores.get(key, 0) + hits / (1 + rank)
                reason.setdefault(key, product or category or "")
    top = sorted(scores, key=scores.get, reverse=True)[:2]
    return top, (reason[top[0]] if top else "")


def inferred(conn: sqlite3.Connection, now: datetime) -> dict[int, tuple[list[str], str]]:
    """Khách chưa chọn danh mục mà lượt này được gửi theo gu bot đoán."""
    since = _stamp(now - INFER_ACTIVE)
    users = [int(r[0]) for r in conn.execute(
        "SELECT DISTINCT telegram_user_id FROM link_requests WHERE link_status IN ('created', 'choice') AND created_at >= ?", (since,))]
    cfg = NotifyConfig(True)
    found: dict[int, tuple[list[str], str]] = {}
    for user in users:
        if user <= 0:
            continue  # Zalo: không blast deal (2026-11-20)
        if conn.execute("SELECT 1 FROM bot_state WHERE key = ?", (f"{CATS_PREFIX}{user}",)).fetchone():
            continue
        if customer_block_reason(conn, {"category": engagement.CATEGORY, "chat_id": user}, cfg, now) is not None:
            continue
        last_link = conn.execute("SELECT MAX(created_at) FROM link_requests WHERE telegram_user_id = ? "
                                 "AND link_status IN ('created', 'choice')", (user,)).fetchone()[0]
        sent = conn.execute("SELECT COUNT(*), MAX(created_at) FROM admin_notifications WHERE event_type = 'DEALS' "
                            "AND chat_id = ? AND created_at >= ?", (user, last_link)).fetchone()
        if sent[0] >= INFER_STOP_AFTER:
            continue
        recent = conn.execute("SELECT MAX(created_at) FROM admin_notifications WHERE event_type = 'DEALS' AND chat_id = ?",
                              (user,)).fetchone()[0]
        if recent and recent >= _stamp(now - INFER_GAP):
            continue
        names = conn.execute("SELECT product_name, cat_name FROM link_requests WHERE telegram_user_id = ? "
                             "AND link_status IN ('created', 'choice') ORDER BY created_at DESC LIMIT 10", (user,)).fetchall()
        cats, reason = guess([(r[0], r[1]) for r in names])
        if cats:
            found[user] = (cats, reason)
    return found


# --- Soạn deal --------------------------------------------------------------------------------------------------


def _load(repo: TrackingRepository, key: str, default):
    try:
        value = json.loads(repo.get_state(key) or "null")
    except ValueError:
        return default
    return value if isinstance(value, type(default)) else default


def _save(repo: TrackingRepository, key: str, value) -> None:
    repo.set_state(key, json.dumps(value, ensure_ascii=False, sort_keys=True))


def pool(repo: TrackingRepository) -> dict[str, dict]:
    """Kho deal: mã món → deal + `cat`, `first`, `seen`."""
    return _load(repo, POOL_KEY, {})


def removed_items(repo: TrackingRepository) -> set[int]:
    return {int(i) for i in _load(repo, REMOVED_KEY, []) if str(i).isdigit()}


def set_removed(repo: TrackingRepository, item: int, removed: bool) -> None:
    items = removed_items(repo)
    _save(repo, REMOVED_KEY, sorted(items | {item} if removed else items - {item}))


def scan_record(repo: TrackingRepository) -> dict:
    return _load(repo, SCAN_KEY, {})


def merge(current: dict[str, dict], found: dict[str, list[dict]], now: datetime) -> tuple[dict[str, dict], int]:
    """Gộp kết quả một lượt quét vào kho. Trả (kho mới, số món mới). Món 24 giờ không thấy lại thì bỏ."""
    stamp = _stamp(now)
    keep = _stamp(now - POOL_KEEP)
    merged = {key: deal for key, deal in current.items() if deal.get("seen", "") >= keep}
    new = 0
    for cat, deals in found.items():
        for deal in deals:
            key = str(deal["item_id"])
            old = merged.get(key)
            new += old is None
            merged[key] = {**deal, "cat": old["cat"] if old else cat, "first": old["first"] if old else stamp,
                           "seen": stamp}
            if old and old.get("url"):
                # Link rút gọn của món (cùng shop_id/item_id) không đổi: giữ, khỏi rút gọn lại (rà soát 2026-11-05).
                merged[key]["url"] = old["url"]
    return merged, new


def recheck(deal: dict, point: PricePoint | None) -> dict | None:
    """Món theo giá mới nhất (PLAN-206): hết hàng hay không còn rẻ hơn thường ngày MIN_DROP thì bỏ; giá đổi thì lấy
    giá mới, tiền hoàn đổi cùng tỉ lệ (hoa hồng tính trên giá). Chưa có giá thì giữ nguyên."""
    if point is None:
        return deal
    if point.in_stock is False or point.price > deal["usual"] * (1 - MIN_DROP):
        return None
    if point.price == deal["price"]:
        return deal
    return {**deal, "price": point.price, "cashback": deal.get("cashback", 0) * point.price // deal["price"],
            "lowest_30d": bool(deal.get("lowest_30d")) and point.price < deal["price"]}


def verify_prices(merged: dict[str, dict], live: ChoCodePrices | None, history: PriceHistoryClient | None,
                  now: datetime) -> tuple[dict[str, dict], dict]:
    """Soát giá mọi món còn hiện (thấy lại trong FEED_FRESH) trước khi lưu kho, để tin 🔥 Deal và web cùng một giá.

    Lịch sử giá AddLiveTag lúc chọn món có thể cũ (shop kéo giá lên lại trong ngày) hay sai thang (08/12: rèm ghi
    22.000đ, Shopee bán 149.999đ), nên soát bằng giá Shopee hiện tại qua ChoCode; ChoCode lỗi thì điểm giá mới nhất
    của AddLiveTag; cả hai lỗi thì giữ kho như cũ. Trả (kho, tóm tắt cho bản ghi lượt quét)."""
    since = _stamp(now - FEED_FRESH)
    shown = {key: deal for key, deal in merged.items() if deal.get("seen", "") >= since}
    if not shown:
        return merged, {"source": "none", "items": 0}
    points, source = None, "none"
    if live is not None:
        try:
            points, source = live.latest([(int(d["shop_id"]), int(d["item_id"])) for d in shown.values()]), "chocode"
        except PriceWatchError as exc:
            logger.warning("[Cashback] deal hời: ChoCode lỗi %s, soát bằng AddLiveTag", exc)
    if points is None and history is not None:
        try:
            points, source = history.latest([int(d["item_id"]) for d in shown.values()]), "addlivetag"
        except PriceWatchError as exc:
            logger.warning("[Cashback] deal hời: không soát được giá (%s)", exc)
    if points is None:
        return merged, {"source": "none", "items": len(shown)}
    result, dropped, changed, stamp = dict(merged), 0, 0, _stamp(now)
    for key, deal in shown.items():
        point = points.get(int(deal["item_id"]))
        fresh = recheck(deal, point)
        if fresh is None:
            del result[key]
            dropped += 1
            continue
        changed += fresh is not deal
        if point is not None:  # giờ soát: web và tin deal ghi «giá tham khảo lúc …»
            result[key] = {**fresh, "checked": stamp, "checked_by": source}
    return result, {"source": source, "items": len(shown), "priced": len(points), "dropped": dropped,
                    "changed": changed}


def current_deals(repo: TrackingRepository, now: datetime, fresh: timedelta = FRESH) -> tuple[dict[str, list[dict]],
                                                                                                str | None]:
    """Món còn hời (thấy lại trong `fresh`), admin chưa bỏ, theo danh mục; kèm lần thấy gần nhất.
    Thứ tự: tổng tiết kiệm (giảm + hoàn) cao trước (PLAN-169 B), admin tắt thì rẻ nhất trước như cũ."""
    rows = visible(pool(repo), removed_items(repo), now, fresh, upsell.saving_rank_enabled(repo))
    by_cat: dict[str, list[dict]] = {}
    for deal in rows:
        by_cat.setdefault(deal["cat"], []).append(deal)
    return by_cat, max((deal.get("checked") or deal["seen"] for deal in rows), default=None)


def visible(raw_pool: dict, removed: set[int], now: datetime, fresh: timedelta, by_saving: bool) -> list[dict]:
    """Món còn hiện, một luật cho tin deal, 🔥 Deal hôm nay và web chondogiadung (PLAN-206 mục 3): thấy lại trong
    `fresh`, admin chưa bỏ, danh mục hợp lệ, giá đọc được. Thứ tự `upsell.deal_rank`: tổng tiết kiệm (giảm + hoàn) cao
    trước (PLAN-169 B), admin tắt thì rẻ nhất trước. Web đọc thẳng DB nên dòng hỏng bị bỏ qua, không làm hỏng trang."""
    since = _stamp(now - fresh)
    rows = []
    for deal in raw_pool.values():
        try:
            ok = (deal.get("seen", "") >= since and deal.get("cat") in CATEGORIES
                  and int(deal["item_id"]) not in removed and int(deal["usual"]) >= int(deal["price"]) > 0)
            # Danh mục Tết: món phải khớp một từ khoá của danh mục (on_topic), kể cả món lưu trước khi bot lọc lúc quét
            # (kho không lưu từ khoá; rà web 10/12/2026: «Combo bánh Karo» nằm ở «Dụng cụ Tết»).
            if ok and deal["cat"] in SEASONAL:
                ok = any(on_topic(str(deal.get("name") or ""), kw) for kw in CATEGORIES[deal["cat"]][1])
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
        if ok:
            rows.append(deal)
    rows.sort(key=lambda d: upsell.deal_rank(d, by_saving))
    return rows


def _clock(stamp: str | None) -> str:
    """«2026-10-28T07:00:00Z» → «14:00» giờ VN."""
    try:
        return datetime.strptime(stamp or "", "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).astimezone(ICT) \
            .strftime("%H:%M")
    except ValueError:
        return ""


_SHOWN = re.compile(r'(?:u:dl:\d+:|"deal_id":\s*)(\d+)')


def recently_shown(conn: sqlite3.Connection, user: int, now: datetime) -> set[int]:
    """Món đã gửi cho khách trong REPEAT_GAP (đọc từ nút của các tin deal đã xếp hàng)."""
    rows = conn.execute("SELECT reply_markup_json, source_ref FROM admin_notifications WHERE event_type = 'DEALS' AND chat_id = ? "
                        "AND created_at >= ?", (user, _stamp(now - REPEAT_GAP)))
    items = set()
    for markup, source_ref in rows:
        for item in _SHOWN.findall(markup or ""):
            items.add(int(item))
        if source_ref and source_ref.startswith("deals:"):
            for part in source_ref[6:].split(","):
                if part.isdigit():
                    items.add(int(part))
    return items


def pick(products: list[dict], stats: dict, min_sold: int = MIN_SOLD) -> list[dict]:
    """Món «hời thật» của một danh mục, sắp theo % rẻ hơn thường ngày."""
    chosen, seen = [], set()
    for product in products:
        try:
            item_id, shop_id = int(product.get("itemId")), int(product.get("shopId"))
            rating, sold = float(product.get("rating") or 0), int(product.get("sold30d") or 0)
        except (TypeError, ValueError):
            continue
        stat = stats.get(item_id)
        if item_id in seen or stat is None or rating < MIN_RATING or sold < min_sold or stat.in_stock is False:
            continue
        if stat.price > stat.usual * (1 - MIN_DROP):  # «thấp nhất 30 ngày» chỉ còn là nhãn (PLAN-206)
            continue
        seen.add(item_id)
        chosen.append({"item_id": item_id, "shop_id": shop_id, "name": str(product.get("productName") or ""),
                       "price": stat.price, "usual": stat.usual, "lowest_30d": stat.price <= stat.lowest,
                       "rating": rating, "sold_30d": sold, "image": shopee_image(product.get("imageUrl")),
                       "shop": str(product.get("shopName") or "")[:80]})
    chosen.sort(key=lambda d: (d["usual"] - d["price"]) / d["usual"], reverse=True)
    return chosen


def shopee_image(raw: object) -> str:
    """Chỉ giữ ảnh https trên CDN Shopee (cf.shopee.vn, down-*.img.susercontent.com…); web cũng dùng (PLAN-206)."""
    url = str(raw or "")
    host = urlsplit(url).hostname or ""
    ok = url.startswith("https://") and (host.endswith(".shopee.vn") or host.endswith(".susercontent.com"))
    return url if ok and '"' not in url else ""


def active_categories(now: datetime) -> list[str]:
    """Danh mục quét lượt này: bỏ danh mục theo mùa khi ngoài mùa."""
    today = now.astimezone(ICT).date()
    return [key for key in CATEGORIES if key not in SEASONAL or SEASONAL[key](today)]


def pricey(products: list[dict], stats: dict, cat: str) -> list[dict]:
    """Món bán chạy, đánh giá tốt, còn hàng nhưng giá hôm nay cao hơn thường ngày từ PRICEY_MIN_UP («khoan mua»)."""
    found = []
    for product in products:
        try:
            item_id, shop_id = int(product.get("itemId")), int(product.get("shopId"))
            rating, sold = float(product.get("rating") or 0), int(product.get("sold30d") or 0)
        except (TypeError, ValueError):
            continue
        stat = stats.get(item_id)
        if stat is None or rating < MIN_RATING or sold < MIN_SOLD or stat.in_stock is False or stat.usual <= 0:
            continue
        up = (stat.price - stat.usual) / stat.usual
        if PRICEY_MIN_UP <= up <= PRICEY_MAX_UP:
            found.append({"item_id": item_id, "shop_id": shop_id, "name": str(product.get("productName") or "")[:200],
                          "price": stat.price, "usual": stat.usual, "lowest": stat.lowest, "rating": rating,
                          "sold_30d": sold, "cat": cat, "image": shopee_image(product.get("imageUrl"))})
    return found


def merge_pricey(current: dict[str, dict], found: list[dict], scanned: set[int], now: datetime) -> dict[str, dict]:
    """Món vừa quét lại mà hết đắt thì bỏ ngay; món của nửa từ khoá kia giữ trong FRESH; tối đa PRICEY_KEEP món."""
    keep = _stamp(now - FRESH)
    merged = {key: row for key, row in current.items()
              if row.get("seen", "") >= keep and int(row.get("item_id") or 0) not in scanned}
    for row in found:
        merged[str(row["item_id"])] = {**row, "seen": _stamp(now)}
    best = sorted(merged.items(), key=lambda kv: -int(kv[1].get("sold_30d") or 0))[:PRICEY_KEEP]
    return dict(best)


def _plain(text: str) -> str:
    """Chữ thường, bỏ dấu, chỉ chữ số cách nhau một dấu cách (người bán hay viết không dấu: «li xi», «ao dai»)."""
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return " ".join(re.findall(r"[a-z0-9]+", text))


def on_topic(name: str, keyword: str) -> bool:
    """Món có đúng là thứ từ khoá tìm? Tìm trên sàn trả cả món lạc đề (rà web 10/12/2026: góc «Nồi luộc bánh chưng» 13/13
    món là bánh kẹo, góc «Áo dài trơn nữ» 7/7 là áo thun dài tay). Tên phải chứa ít nhất một cụm 2 chữ liền nhau của
    từ khoá («luộc bánh», «áo dài»); từ khoá một chữ thì chứa chữ đó. Không có từ khoá thì không xét."""
    words = _plain(keyword).split()
    if not words:
        return True
    pairs = [" ".join(words[i:i + 2]) for i in range(len(words) - 1)] or words
    padded = f" {_plain(name)} "
    return any(f" {pair} " in padded for pair in pairs)


def showcase(products: dict[int, dict], stats: dict, cat: str, keyword_of: dict[int, str],
             min_rating: float = MIN_RATING, min_sold: int = SEASONAL_MIN_SOLD) -> list[dict]:
    """Món trưng bày Tết (SHOWCASE_KEY): đánh giá ≥ MIN_RATING, bán ≥ SEASONAL_MIN_SOLD, còn hàng, có ảnh và giá.
    Kho đánh giá cao (TOP_KEY, PLAN-241) dùng chung, mức lọc riêng (`min_rating`, `min_sold`).
    Không xét giảm giá; giá thường ngày giữ để web gắn nhãn «đang rẻ» / «đang đội giá». `kw`: từ khoá tìm ra món."""
    found = []
    for item_id, product in products.items():
        try:
            shop_id = int(product.get("shopId"))
            rating, sold = float(product.get("rating") or 0), int(product.get("sold30d") or 0)
        except (TypeError, ValueError):
            continue
        stat = stats.get(item_id)
        image = shopee_image(product.get("imageUrl"))
        name = str(product.get("productName") or "")[:200]
        if stat is None or not image or stat.price <= 0 or rating < min_rating or sold < min_sold \
                or stat.in_stock is False or not on_topic(name, keyword_of.get(item_id, "")):
            continue
        found.append({"item_id": item_id, "shop_id": shop_id, "name": name,
                      "price": stat.price, "usual": stat.usual, "lowest_30d": stat.price <= stat.lowest,
                      "rating": rating, "sold_30d": sold, "cat": cat, "kw": keyword_of.get(item_id, ""),
                      "image": image, "shop": str(product.get("shopName") or "")[:80]})
    return found


def merge_showcase(current: dict[str, dict], found: list[dict], now: datetime,
                   per_cat: int | None = None, keep_for: timedelta | None = None) -> dict[str, dict]:
    """Món vừa quét ghi đè bản cũ; bản cũ giữ trong SHOWCASE_KEEP; mỗi danh mục tối đa SHOWCASE_PER_CAT, bán chạy trước.
    Kho đánh giá cao (PLAN-241) truyền mức riêng `per_cat`, `keep_for`."""
    per_cat = SHOWCASE_PER_CAT if per_cat is None else per_cat
    keep = _stamp(now - (SHOWCASE_KEEP if keep_for is None else keep_for))
    merged = {key: row for key, row in current.items() if isinstance(row, dict) and row.get("seen", "") >= keep}
    for row in found:
        merged[str(row["item_id"])] = {**row, "seen": _stamp(now)}
    # Chia đều theo góc (từ khoá): lấy lần lượt món bán chạy nhất của từng góc. Lấy thẳng theo lượt bán thì đồ quanh năm
    # (nước lau sàn, quần âu) chiếm hết chỗ của hộp quà, mứt, áo dài (lượt quét 14:00 ngày 10/12).
    corners: dict[str, dict[str, list[tuple[str, dict]]]] = {}
    for key, row in sorted(merged.items(), key=lambda kv: -int(kv[1].get("sold_30d") or 0)):
        corners.setdefault(str(row.get("cat")), {}).setdefault(str(row.get("kw") or ""), []).append((key, row))
    kept: dict[str, dict] = {}
    for groups in corners.values():
        queues, taken = list(groups.values()), 0
        while taken < per_cat and any(queues):
            for queue in queues:
                if queue and taken < per_cat:
                    key, row = queue.pop(0)
                    kept[key] = row
                    taken += 1
    return kept


def keywords_for(now: datetime) -> slice:
    """Giờ chẵn 5 từ khoá đầu, giờ lẻ phần còn lại: hai lượt liền nhau ra món khác nhau."""
    return slice(0, 5) if now.astimezone(ICT).hour % 2 == 0 else slice(5, None)


def category_keywords(key: str, now: datetime) -> tuple[str, ...]:
    """Từ khoá của lượt này. Danh mục theo mùa (16 từ khoá) chia đôi đều thay vì 5 / phần còn lại."""
    words = CATEGORIES[key][1]
    if key not in SEASONAL:
        return words[keywords_for(now)]
    half = (len(words) + 1) // 2
    return words[:half] if now.astimezone(ICT).hour % 2 == 0 else words[half:]


def build(repo: TrackingRepository, service, market: MarketSearchClient, history: PriceHistoryClient,
          now: datetime, pause: Callable[[float], None] = clock.sleep,
          dear: tuple[list[dict], set[int]] | None = None,
          shelf: list[dict] | None = None, top: list[dict] | None = None) -> dict[str, list[dict]]:
    """Deal của mọi danh mục trong một lượt quét. Số hoàn tính như thẻ link, theo chính sách lúc quét.
    `dear`: (món đang đắt hơn thường ngày, mọi món đã có lịch sử giá) gom thêm từ cùng dữ liệu, cho PRICEY_KEY.
    `shelf`: món trưng bày Tết của các danh mục theo mùa, gom từ cùng dữ liệu, cho SHOWCASE_KEY.
    `top`: món đánh giá cao của các ngành quanh năm, gom từ cùng dữ liệu, cho TOP_KEY (PLAN-241)."""
    # Tin deal gửi chung nhiều khách: tính theo mức Đồng (thấp nhất) để không báo cao hơn link khách sẽ nhận (PLAN-154).
    resolution = service._resolve_for(None, now)
    result: dict[str, list[dict]] = {}
    for key in active_categories(now):
        products: dict[int, dict] = {}
        keyword_of: dict[int, str] = {}
        for keyword in category_keywords(key, now):
            for product in market.top(keyword):
                try:
                    item_id = int(product.get("itemId"))
                except (TypeError, ValueError):
                    continue
                products.setdefault(item_id, product)
                keyword_of.setdefault(item_id, keyword)
        stats = history.stats(sorted(products), days=30)
        pause(len(products) * 60 / HISTORY_ITEMS_PER_MIN)
        if dear is not None:
            dear[0].extend(pricey(list(products.values()), stats, key))
            dear[1].update(stats)
        if shelf is not None and (key in SEASONAL or key in SHELF_FROM and sale_calendar.tet_season(
                now.astimezone(ICT).date())):
            shelf.extend(showcase(products, stats, SHELF_FROM.get(key, key), keyword_of))
        if top is not None and key not in SEASONAL:
            top.extend(showcase(products, stats, key, keyword_of, TOP_MIN_RATING, TOP_MIN_SOLD))
        deals: list[dict] = []
        # Danh mục mùa (Tết) tìm theo món cụ thể («nồi luộc bánh chưng»): bỏ món lạc đề như kệ trưng bày.
        candidates = [p for item_id, p in products.items()
                      if key not in SEASONAL or on_topic(str(p.get("productName") or ""), keyword_of.get(item_id, ""))]
        for deal in pick(candidates, stats, SEASONAL_MIN_SOLD if key in SEASONAL else MIN_SOLD):
            try:
                payload = service.client.fetch(ShopeeTarget("", deal["item_id"], deal["shop_id"], None))
                quote = quote_from_payload(payload, now, service.settings.product_max_age_hours)
            except ProductDataError:
                continue
            cashback = cashback_for(quote.sure_commission_vnd, resolution).cashback_vnd
            if cashback <= 0:
                continue
            if not deal["image"]:
                # Market Search thiếu ảnh: dùng ảnh product-data vừa đọc (PLAN-205), không gọi thêm API.
                deal["image"] = shopee_image((payload.get("productInfo") or {}).get("imageUrl"))
            deals.append(asdict(Deal(cashback=cashback, **deal)))
            if len(deals) >= PER_CAT:
                break
        result[key] = deals
    return result


# --- Tin gửi khách ----------------------------------------------------------------------------------------------


def _badge(deal: dict, on: bool) -> str:
    return upsell.HIGH_BADGE if on and upsell.high_cashback(deal) else ""


def _short(name: str, limit: int = 42) -> str:
    """Bỏ nhãn khuyến mãi shop gắn ở đầu tên («[MUA 2 TẶNG 1]», «【DAILY】») rồi cắt gọn."""
    text = " ".join(PROMO_TAG.sub("", name).split()) or " ".join(name.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip(" ,.-") + "…"


def _k(vnd: int) -> str:
    """64.500đ → «64,5k» (không làm tròn xuống thành 64k, thấp hơn giá thật)."""
    if vnd < 1000:
        return format_vnd(vnd)
    thousands = round(vnd / 1000, 1)
    return (f"{thousands:.0f}" if thousands == int(thousands) else f"{thousands:.1f}".replace(".", ",")) + "k"


# Rút gọn sẵn tối đa bấy nhiêu món mỗi lượt quét (luồng nền, ~2,2 giây / món).
PREFILL_MAX = 40


def _clean_url(deal: dict) -> str:
    return f"https://shopee.vn/product/{deal.get('shop_id')}/{deal.get('item_id')}"


def _shorten(deal: dict) -> str | None:
    try:
        return shorten_shopee_url(_clean_url(deal), sub_id="AUTOSALE", timeout=6.0) or None
    except Exception:
        return None


def deal_link(deal: dict, affiliate_id: str | None = None, shorten: bool = True) -> str:
    """Link affiliate của deal: link rút gọn đã lưu → (shorten) rút gọn s.shopee.vn → an_redir đầy đủ.

    shorten=False (khách bấm 🔥 Deal hôm nay): không gọi mạng, không bắt khách chờ; món chưa có link rút gọn dùng
    an_redir. Link rút gọn được làm sẵn ở luồng quét (prefill_links) — rà soát 2026-11-05: trước đây mỗi lần bấm
    rút gọn tới 8 món × 2,2 giây ngay trong vòng trả lời khách.
    """
    cached = deal.get("url")
    if cached:
        return cached
    if shorten:
        short = _shorten(deal)
        if short:
            deal["url"] = short
            return short
    if not affiliate_id:
        try:
            affiliate_id = load_settings().affiliate_id
        except Exception:
            affiliate_id = "17315920094"
    try:
        return build_an_redir(_clean_url(deal), str(affiliate_id), sub_id="AUTOSALE")
    except Exception:
        return _clean_url(deal)


def prefill_links(deals_by_id: dict[str, dict], seen: str, limit: int = PREFILL_MAX) -> int:
    """Rút gọn sẵn link các món vừa thấy trong lượt quét mà chưa có link (rẻ nhất trước). Chỉ lưu khi rút gọn được."""
    todo = sorted((d for d in deals_by_id.values() if d.get("seen") == seen and not d.get("url")),
                  key=lambda d: d["price"] / d["usual"])[:limit]
    done = 0
    for deal in todo:
        short = _shorten(deal)
        if short:
            deal["url"] = short
            done += 1
    return done


def message_for(cats: list[str], deals: dict[str, list[dict]], removed: set[int], *, limit: int = PER_MESSAGE,
                min_drop: float = 0.0, reason: str | None = None, at: str = "",
                badge: bool = False) -> tuple[str, list[dict]] | None:
    """Tin của một khách: chia đều các danh mục, tối đa `limit` món. Không có món nào thì None.
    `removed`: món admin bỏ và món đã gửi khách này trong 3 ngày. `at`: giờ dữ liệu giá («14:00»).

    `badge`: món hoàn cao có nhãn 🔥 (PLAN-169 B).
    `reason` có giá trị: khách chưa chọn danh mục, bot đoán gu từ món khách từng xem (thưa hơn, chặt hơn, có nút tắt)."""
    def strong(deal: dict) -> bool:
        return deal["item_id"] not in removed and deal["price"] <= deal["usual"] * (1 - min_drop)

    pools = {c: [d for d in deals.get(c, []) if strong(d)] for c in cats}
    picked: list[tuple[str, dict]] = []
    while len(picked) < limit and any(pools.values()):
        for cat in cats:
            if pools[cat] and len(picked) < limit:
                picked.append((cat, pools[cat].pop(0)))
    if not picked:
        return None
    if reason is None:
        lines = [HEADER]
    else:
        guessed = ", ".join(CATEGORIES[c][0] for c in cats)
        lines = [INFER_HEADER,
                 f"Bot đoán bạn thích {guessed} vì bạn từng xem <i>{html.escape(_short(reason, 40))}</i>"
                 + ("" if _short(reason, 40).endswith("…") else ".")]
    buttons, number = [], 0
    for cat in cats:
        rows = [d for c, d in picked if c == cat]
        if not rows:
            continue
        lines += ["", f"<b>{CATEGORIES[cat][0]}</b>"]
        for deal in rows:
            number += 1
            low = " · thấp nhất 30 ngày" if deal["lowest_30d"] else ""
            name = html.escape(_short(deal["name"]))
            link = deal_link(deal)
            lines.append(f"{number}. {name}: <b>{_k(deal['price'])}</b> (thường {_k(deal['usual'])}{low}) "
                         f"· hoàn ~{_k(deal['cashback'])}{_badge(deal, badge)} · <a href=\"{html.escape(link, quote=True)}\">🔗 Mua ngay</a>")
            buttons.append([{"text": f"{number}. 🛒 {_short(deal['name'], 24)} ↗",
                             "url": link, "deal_id": deal["item_id"]}])
    lines += ["", DEALS_PICK_HINT, f"Giá tham khảo lúc {at}, Shopee có thể đổi khi bạn mở." if at else
              "Giá tham khảo, Shopee có thể đổi khi bạn mở."]
    if reason is None:
        lines.append(DEALS_CHANGE_HINT)
        # Nút cuối: đổi danh mục ngay từ tin deal (Zalo: một số trong danh sách).
        return "\n".join(lines), buttons + [[{"text": "⚙️ Đổi danh mục", "callback_data": "u:dc:home"}]]
    lines.append(DEALS_INFER_HINT)
    return "\n".join(lines), buttons + [[{"text": "🛍️ Chọn danh mục chuẩn hơn", "callback_data": "u:dc:home"}],
                                         [{"text": "🔕 Không nhận deal", "callback_data": "u:dc:off"}]]


def _today_start(now: datetime) -> str:
    local = now.astimezone(ICT)
    return _stamp(datetime.combine(local.date(), time(0), ICT))


def quota_ok(conn: sqlite3.Connection, user: int, now: datetime) -> bool:
    """Tối đa DAILY_MAX tin deal / ngày (giờ VN), hai tin cách nhau ít nhất USER_GAP."""
    count, last = conn.execute("SELECT COUNT(*), MAX(created_at) FROM admin_notifications WHERE event_type = 'DEALS' "
                               "AND chat_id = ? AND created_at >= ?", (user, _today_start(now))).fetchone()
    return count < DAILY_MAX and not (last and last > _stamp(now - USER_GAP))


def in_send_window(now: datetime) -> bool:
    return SEND_FROM <= now.astimezone(ICT).time() < SEND_UNTIL


def send_round(repo: TrackingRepository, now: datetime) -> int:
    """Gửi món mới cho từng khách theo danh mục; trả số tin đã xếp hàng."""
    if not in_send_window(now) or _sale_soon(repo, now):
        return 0
    deals, latest = current_deals(repo, now)
    if not deals:
        return 0
    stamp, at = _stamp(now), _clock(latest)
    badge = upsell.saving_rank_enabled(repo)
    ready: list[tuple[int, str, list]] = []
    with repo.connect() as conn:
        targets = {user: (cats, None) for user, cats in subscribers(conn, now).items()}
        if infer_enabled(repo):
            targets.update({user: guessed for user, guessed in inferred(conn, now).items() if user not in targets})
        for user, (cats, reason) in targets.items():
            if not quota_ok(conn, user, now):
                continue
            skip = recently_shown(conn, user, now)
            built = (message_for(cats, deals, skip, at=at, badge=badge) if reason is None else
                     message_for(cats, deals, skip, limit=INFER_ITEMS, min_drop=INFER_MIN_DROP, reason=reason, at=at,
                                 badge=badge))
            if built is None:
                continue
            ready.append((user, *built))
        # Soạn tin có rút gọn link (gọi mạng). Ghi sau khi soạn xong hết: ghi xen kẽ thì khoá ghi bị giữ suốt các lần
        # gọi mạng sau tin đầu, tiến trình khác báo «database is locked».
        for user, text, keyboard in ready:
            ref_items = ",".join(str(b["deal_id"]) for row in keyboard for b in row if "deal_id" in b)
            enqueue_event(conn, event_key=f"deals:{stamp}:{user}", event_type="DEALS", chat_id=user,
                          message_html=text, audience="customer", category=CATEGORY,
                          reply_markup_json=json.dumps({"inline_keyboard": keyboard}, ensure_ascii=False),
                          source_ref=f"deals:{ref_items}" if ref_items else SCAN_KEY, now=stamp)
    return len(ready)


# --- 🔥 Deal hôm nay ngay trong bot (PLAN-099, chủ bot 2026-10-28: «làm kênh deal ngay trong bot») ---------------
# Khách mở xem lúc nào cũng được (nút trang chủ, /deal): món trong kho thấy lại trong 12 giờ, admin chưa bỏ.
FEED = "u:dh"
FEED_ITEMS = 8
FEED_PER_CAT = 2


def feed_message(pools: dict[str, list[dict]], mine: list[str], only: str | None, at: str = "",
                 by_saving: bool = False) -> tuple[str, list]:
    """Tin 🔥 Deal hôm nay. `pools`: món theo danh mục (đã xếp). `mine`: danh mục khách đã chọn (xếp trước).
    `only`: chỉ xem một danh mục. `at`: giờ dữ liệu giá. `by_saving`: xếp theo tổng tiết kiệm, có nhãn hoàn cao."""
    tail = [[{"text": "⚙️ Chọn danh mục nhận tin", "callback_data": "u:dc:home"},
             {"text": "◀️ Trang chủ", "callback_data": "u:p:home"}]]
    pools = {key: rows for key, rows in pools.items() if rows and key in CATEGORIES}
    if not pools:
        return ("🔥 <b>Deal hời hôm nay</b>\n\nChưa có deal đạt chuẩn. Bot quét deal mới mỗi giờ từ 7:00 tới 21:00, "
                "bạn ghé lại sau nha 🫶", tail)
    if only in pools:
        picked = [(only, d) for d in pools[only]]
        title = f"🔥 <b>Deal hời hôm nay: {html.escape(CATEGORIES[only][0])}</b>"
    else:
        only = None
        ranked = sorted(((key, d) for key, rows in pools.items() for d in rows),
                        key=lambda pair: (pair[0] not in mine, upsell.deal_rank(pair[1], by_saving)))
        picked, per_cat, seen = [], {}, set()
        for key, deal in ranked:
            if deal["item_id"] in seen or per_cat.get(key, 0) >= FEED_PER_CAT or len(picked) >= FEED_ITEMS:
                continue
            seen.add(deal["item_id"])
            per_cat[key] = per_cat.get(key, 0) + 1
            picked.append((key, deal))
        title = "🔥 <b>Deal hời hôm nay</b>"
    lines = [title, "Rẻ hơn giá thường ngày từ 10%, bot đã kiểm lịch sử giá và soát lại với Shopee.", ""]
    buttons = []
    for number, (key, deal) in enumerate(picked, 1):
        icon = CATEGORIES[key][0].split()[0]
        drop = round((deal["usual"] - deal["price"]) * 100 / deal["usual"])
        link = deal_link(deal, shorten=False)
        lines.append(f"{number}. {icon} {html.escape(_short(deal['name']))}: <b>{_k(deal['price'])}</b> "
                     f"(thường {_k(deal['usual'])}, −{drop}%) · hoàn ~{_k(deal['cashback'])}{_badge(deal, by_saving)} · <a href=\"{html.escape(link, quote=True)}\">🔗 Mua ngay</a>")
        buttons.append([{"text": f"{number}. 🛒 {_short(deal['name'], 24)} ↗",
                         "url": link, "deal_id": deal["item_id"]}])
    lines += ["", DEALS_PICK_HINT, f"Giá tham khảo lúc {at}, Shopee có thể đổi khi bạn mở." if at else
              "Giá tham khảo, Shopee có thể đổi khi bạn mở.", "Xem theo danh mục: bấm nút bên dưới."]
    chips = [{"text": CATEGORIES[key][0], "callback_data": f"{FEED}:{key}"} for key in pools if key != only]
    if only:
        chips.insert(0, {"text": "🔥 Tất cả", "callback_data": FEED})
    rows = [chips[i:i + 2] for i in range(0, len(chips), 2)]
    return "\n".join(lines), buttons + rows + tail


def feed_for(repo: TrackingRepository, user: int, only: str | None, now: datetime) -> tuple[str, list]:
    pools, latest = current_deals(repo, now, FEED_FRESH)
    return feed_message(pools, user_categories(repo, user), only, _clock(latest), upsell.saving_rank_enabled(repo))


# --- Lịch chạy --------------------------------------------------------------------------------------------------


def _sale_soon(repo: TrackingRepository, now: datetime) -> bool:
    if not engagement.enabled(repo):
        return False
    return any(abs(slot.at - now) < timedelta(hours=3) for slot in sale_calendar.upcoming(now - timedelta(days=1), 2))


def _hour_key(now: datetime) -> str:
    return now.astimezone(ICT).strftime("%Y-%m-%dT%H")


def scan(repo: TrackingRepository, service, market: MarketSearchClient, history: PriceHistoryClient, now: datetime,
         pause: Callable[[float], None] = clock.sleep, live: ChoCodePrices | None = None) -> dict:
    """Một lượt quét: soạn, gộp kho, gửi. Trả bản ghi lượt (cũng lưu ở SCAN_KEY)."""
    hour = _hour_key(now)
    dear: tuple[list[dict], set[int]] = ([], set())
    shelf: list[dict] = []
    top: list[dict] = []
    try:
        found = build(repo, service, market, history, now, pause, dear, shelf, top)
        source = "market"
        repo.set_state(MARKET_OK_KEY, _stamp(now))
    except PriceWatchError as exc:
        logger.warning("[Cashback] deal hời: AddLiveTag lỗi %s", exc)
        error, source = str(exc), "stored"
        # Lỗi «http_…» là của lịch sử giá: không có giá thì kho dự phòng cũng không dùng được.
        stored = None if error.startswith("http_") else _stored_market(repo, now)
        try:
            if stored is None:
                raise
            dear, shelf, top = ([], set()), [], []
            found = build(repo, service, stored, history, now, pause, dear, shelf, top)
            logger.info("[Cashback] deal hời: tìm kiếm hỏng, quét lại %d món đã biết", len(stored))
        except PriceWatchError as again:
            logger.warning("[Cashback] deal hời: không quét được lượt này (%s)", again)
            result = {"hour": hour, "status": "error", "error": error, "at": _stamp(now)}
            _save(repo, SCAN_KEY, result)
            return result
    before = pool(repo)
    merged, _ = merge(before, found, now)
    merged, checked = verify_prices(merged, live, history, now)
    if checked.get("source") == "chocode":
        note_live(repo, now, checked["items"])
    new = len(merged.keys() - before.keys())
    prefill_links(merged, _stamp(now))
    _save(repo, POOL_KEY, merged)
    _save(repo, PRICEY_KEY, merge_pricey(_load(repo, PRICEY_KEY, {}), dear[0], dear[1], now))
    if shelf:
        _save(repo, SHOWCASE_KEY, merge_showcase(_load(repo, SHOWCASE_KEY, {}), shelf, now))
    if top:
        _save(repo, TOP_KEY, merge_showcase(_load(repo, TOP_KEY, {}), top, now, TOP_PER_CAT, TOP_KEEP))
    sent = send_round(repo, now)
    result = {"hour": hour, "status": "done", "at": _stamp(now), "found": sum(len(v) for v in found.values()),
              "new": new, "sent": sent, "checked": checked, "source": source}
    _save(repo, SCAN_KEY, result)
    return result


class StoredMarket:
    """Thay MarketSearchClient khi nguồn tìm kiếm hỏng: `top(từ khoá)` trả món các kho đã lưu cho từ khoá đó, cùng dạng
    phản hồi Market Search. Giá không lấy từ đây: `build` luôn đọc lịch sử giá hôm nay, món hết hàng / hết rẻ tự rơi."""

    def __init__(self, repo: TrackingRepository):
        self._by_keyword: dict[str, dict[int, dict]] = {}
        shelves = [*_load(repo, TOP_KEY, {}).values(), *_load(repo, SHOWCASE_KEY, {}).values(),
                   *(row for rows in _load(repo, GU_KEY, {}).values() for row in rows.values())]
        for row in [*shelves, *pool(repo).values()]:
            try:
                item_id, name = int(row["item_id"]), str(row["name"])
                words = CATEGORIES[row["cat"]][1]
                # Kho deal không lưu từ khoá: lấy từ khoá đầu tiên của danh mục khớp tên món.
                keyword = row.get("kw") or next(kw for kw in words if on_topic(name, kw))
                product = {"itemId": item_id, "shopId": int(row["shop_id"]), "productName": name, "rating": row["rating"],
                           "sold30d": row["sold_30d"], "imageUrl": row.get("image"), "shopName": row.get("shop")}
            except (AttributeError, KeyError, StopIteration, TypeError, ValueError):
                continue
            self._by_keyword.setdefault(keyword, {}).setdefault(item_id, product)

    def __len__(self) -> int:
        return len({item for items in self._by_keyword.values() for item in items})

    def top(self, keyword: str, limit: int | None = None) -> list[dict]:
        return list(self._by_keyword.get(keyword, {}).values())[:limit]


def _stored_market(repo: TrackingRepository, now: datetime) -> StoredMarket | None:
    last = repo.get_state(MARKET_OK_KEY) or ""
    if not last:  # lần đầu chạy bản này: lần tìm thật gần nhất = lúc thấy món mới nhất trong kho
        last = max((str(row.get("seen") or "") for row in _load(repo, TOP_KEY, {}).values()), default="")
        repo.set_state(MARKET_OK_KEY, last)
    if last < _stamp(now - STORED_MAX):
        return None
    return StoredMarket(repo) or None


def _start_scan(repo: TrackingRepository, service, market, history, now: datetime,
                pause: Callable[[float], None], live: ChoCodePrices | None = None) -> None:
    def work() -> None:
        try:
            result = scan(repo, service, market, history, now, pause, live)
        except Exception:
            logger.exception("[Cashback] deal hời lỗi bất ngờ")
            result = {"hour": _hour_key(now), "status": "error", "error": "unexpected", "at": _stamp(now)}
            _save(repo, SCAN_KEY, result)
        try:
            # Món theo gu (PLAN-246) chạy sau cùng: lỗi ở đây không ảnh hưởng deal đã lưu, tin đã gửi.
            source = _stored_market(repo, now) if result.get("source") == "stored" else market
            if result["status"] == "done" and source is not None:
                gu_scan.scan(repo, source, history, now, pause)
        except Exception:
            logger.exception("[Cashback] món theo gu lỗi bất ngờ")
        finally:
            _running.release()

    threading.Thread(target=work, name="deals", daemon=True).start()


def _day(now: datetime) -> str:
    return now.astimezone(ICT).strftime("%Y-%m-%d")


def _calls(items: int) -> int:
    return -(-items // CHOCODE_BATCH)


def note_live(repo: TrackingRepository, now: datetime, items: int) -> None:
    """Ghi một lượt soát bằng ChoCode (lượt quét hay lượt soát giữa giờ) vào hạn mức ngày."""
    state = _load(repo, PRICE_KEY, {})
    used = state.get("live_calls", 0) if state.get("live_day") == _day(now) else 0
    _save(repo, PRICE_KEY, {**state, "live_at": _stamp(now), "live_day": _day(now), "live_calls": used + _calls(items)})


def price_check(repo: TrackingRepository, live: ChoCodePrices | None, history: PriceHistoryClient | None,
                now: datetime) -> dict:
    """Soát giá giữa các lượt quét, cả ban đêm (gọi khi giữ `_running`, để không ghi kho chồng lượt quét).

    Kết hợp hai nguồn: AddLiveTag mỗi CHECK_EVERY (không tốn lượt) để tìm món vừa đổi giá; có món đổi (cách lượt
    ChoCode trước ≥ LIVE_GAP) hay quá LIVE_EVERY chưa soát bằng ChoCode thì soát cả kho bằng giá Shopee (ChoCode),
    trong hạn mức LIVE_DAILY_CAP lượt / ngày. Không có khoá ChoCode thì lấy luôn giá AddLiveTag cho món đổi giá.
    Giá AddLiveTag không tự ghi đè giá đã soát bằng ChoCode (một số món AddLiveTag ghi sai thang)."""
    state = _load(repo, PRICE_KEY, {})
    current = pool(repo)
    since = _stamp(now - FEED_FRESH)
    shown = [deal for deal in current.values() if deal.get("seen", "") >= since]
    record = {**state, "at": _stamp(now), "items": len(shown)}
    alt: dict[str, int] = {}
    if shown and history is not None:
        try:
            alt = {str(item): point.price for item, point in history.latest([int(d["item_id"]) for d in shown]).items()}
        except PriceWatchError as exc:
            logger.warning("[Cashback] deal hời: soát giá AddLiveTag lỗi %s", exc)
    before = state.get("alt") or {}
    changed = [item for item, price in alt.items() if item in before and before[item] != price]
    used = state.get("live_calls", 0) if state.get("live_day") == _day(now) else 0
    last_live = state.get("live_at", "")
    want_live = bool(shown) and ((changed and last_live < _stamp(now - LIVE_GAP)) or last_live <= _stamp(now - LIVE_EVERY))
    record.update(alt=alt or before, changed=len(changed), result=None)
    if live is not None and want_live and used + _calls(len(shown)) <= LIVE_DAILY_CAP:
        merged, info = verify_prices(current, live, history, now)
        _save(repo, POOL_KEY, merged)
        record.update(result=info)
        if info.get("source") == "chocode":
            record.update(live_at=_stamp(now), live_day=_day(now), live_calls=used + _calls(len(shown)))
    elif live is None and changed:
        merged, info = verify_prices({k: d for k, d in current.items()}, None, history, now)
        _save(repo, POOL_KEY, merged)
        record.update(result=info)
    _save(repo, PRICE_KEY, record)
    return record


def _price_due(repo: TrackingRepository, now: datetime) -> bool:
    return _load(repo, PRICE_KEY, {}).get("at", "") < _stamp(now - CHECK_EVERY)


def _start_price_check(repo: TrackingRepository, live, history, now: datetime) -> None:
    def work() -> None:
        try:
            price_check(repo, live, history, now)
        except Exception:
            logger.exception("[Cashback] deal hời: soát giá lỗi bất ngờ")
        finally:
            _running.release()

    threading.Thread(target=work, name="deal-prices", daemon=True).start()


def tick(repo: TrackingRepository, service, admin_notifier=None, now: datetime | None = None,
         market: MarketSearchClient | None = None, history: PriceHistoryClient | None = None,
         pause: Callable[[float], None] = clock.sleep, live: ChoCodePrices | None = None) -> None:
    """Gọi mỗi vòng poll của bot Telegram: giờ tròn 7:00–21:00 chưa quét thì quét (luồng nền, một lượt / giờ);
    ngoài lúc quét thì cứ CHECK_EVERY soát giá kho một lượt (`price_check`, cả ban đêm)."""
    if not enabled(repo):
        return
    moment = now or datetime.now(timezone.utc)
    key = getattr(service.settings, "chocode_api_key", None)
    live = live or (ChoCodePrices(key) if key else None)
    history = history or service.price_history
    scan_due = moment.astimezone(ICT).hour in SCAN_HOURS and scan_record(repo).get("hour") != _hour_key(moment)
    if not scan_due and not _price_due(repo, moment):
        return
    if not _running.acquire(blocking=False):
        return
    if not scan_due:
        _save(repo, PRICE_KEY, {**_load(repo, PRICE_KEY, {}), "at": _stamp(moment)})  # không mở lượt thứ hai
        _start_price_check(repo, live, history, moment)
        return
    _save(repo, SCAN_KEY, {**scan_record(repo), "hour": _hour_key(moment), "status": "building", "at": _stamp(moment)})
    _start_scan(repo, service, market or MarketSearchClient(service.settings.api_key), history, moment, pause, live)

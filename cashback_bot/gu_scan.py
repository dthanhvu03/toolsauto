"""Món theo gu cho trang «Chọn gu» của web (PLAN-246, chủ bot 21/12/2026: «muốn sản phẩm lên, user có sự lựa chọn»).

Chạy ngay sau lượt quét deal mỗi giờ, trong cùng luồng nền: mỗi giờ GU_PER_SCAN gu luân phiên, mỗi lần nửa số từ khoá,
nên thêm khoảng 15 lượt Market Search / giờ. Chỉ ghi kho `bot_state.deals_gu`; không gửi tin, không đụng kho deal.
Tìm kiếm hỏng thì quét lại món gu đã biết (`deals.StoredMarket`) để giá trên web vẫn là giá mới.
"""

from __future__ import annotations

import logging
import time as clock
import unicodedata
from collections.abc import Callable
from datetime import datetime

from cashback_bot import deals
from cashback_bot.db import TrackingRepository
from cashback_bot.price_watch import PriceHistoryClient, PriceWatchError

logger = logging.getLogger("cashback_bot")

GU_PER_SCAN = 3
PER_CAT = 150  # mỗi gu giữ bấy nhiêu món cho mỗi ngành (nữ / nam)

# slug (khớp `web/lib/gu-list.ts`) → ngành → từ khoá tìm trên sàn.
GUS: dict[str, dict[str, tuple[str, ...]]] = {
    "banh-beo": {"nu": ("váy bánh bèo", "váy tiểu thư", "áo babydoll nữ", "váy công chúa nữ", "áo tiểu thư nữ",
                        "chân váy xòe", "áo bèo nữ", "váy ren nữ", "áo ren nữ", "áo tay phồng nữ")},
    "sexy": {"nu": ("đầm ôm body", "áo hai dây nữ", "váy hai dây", "áo hở lưng nữ", "váy hở lưng",
                    "váy trễ vai", "áo trễ vai nữ", "chân váy xẻ tà", "áo cúp ngực", "áo ôm body nữ")},
    "nang-tho": {"nu": ("váy nàng thơ", "váy hoa nhí", "áo hoa nhí nữ", "váy maxi", "chân váy midi",
                        "áo đũi nữ", "váy linen nữ", "chân váy voan", "đầm dáng dài", "áo nàng thơ")},
    "y2k": {"nu": ("áo y2k nữ", "áo baby tee", "chân váy cạp trễ", "quần cạp trễ nữ", "quần ống loe nữ",
                   "áo croptop nữ", "váy y2k", "áo babytee", "quần y2k nữ", "áo crop nữ")},
    "vintage": {"nu": ("áo vintage nữ", "váy vintage", "chân váy caro", "áo caro nữ", "túi vintage nữ"),
                "nam": ("áo vintage nam", "sơ mi caro nam", "quần jean retro nam", "áo khoác vintage nam", "áo retro nam")},
    "street": {"nu": ("áo local brand nữ", "áo oversize nữ", "quần cargo nữ", "áo hoodie nữ", "quần baggy nữ"),
               "nam": ("áo local brand nam", "áo oversize nam", "quần cargo nam", "áo hoodie nam", "quần baggy nam")},
    "han-quoc": {"nu": ("áo hàn quốc nữ", "áo cardigan nữ", "váy hàn quốc", "áo ulzzang nữ", "chân váy hàn quốc"),
                 "nam": ("áo hàn quốc nam", "áo cardigan nam", "quần hàn quốc nam", "sơ mi hàn quốc nam")},
    "di-tiec": {"nu": ("đầm dự tiệc", "váy đi tiệc", "đầm sang chảnh", "váy lụa nữ", "váy nhung nữ",
                       "áo lụa nữ", "đầm dạ hội", "váy sang trọng", "túi dự tiệc", "váy satin")},
    "cong-so": {"nu": ("đầm công sở", "áo công sở nữ", "chân váy công sở", "quần công sở nữ", "áo blazer nữ",
                       "váy thanh lịch", "áo vest nữ", "áo thanh lịch nữ")},
    "lich-lam": {"nam": ("áo polo nam", "quần âu nam", "quần tây nam", "áo blazer nam", "áo vest nam",
                         "quần kaki nam", "áo công sở nam", "áo polo len nam")},
    "basic": {"nu": ("áo thun trơn nữ", "áo basic nữ", "quần suông nữ", "áo cổ tròn nữ"),
              "nam": ("áo thun trơn nam", "áo basic nam", "quần suông nam", "áo cổ tròn nam")},
    "am-ap": {"nu": ("áo khoác lông nữ", "áo phao nữ", "áo giữ nhiệt nữ", "áo khoác nỉ nữ", "áo cổ lọ nữ"),
              "nam": ("áo khoác lông nam", "áo phao nam", "áo giữ nhiệt nam", "áo khoác nỉ nam", "áo cổ lọ nam")},
    "tet": {"nu": ("áo dài cách tân nữ", "áo gấm nữ", "váy gấm nữ", "áo yếm cách tân nữ"),
            "nam": ("áo dài cách tân nam", "áo gấm nam")},
    "goc-ban": {"nha": ("decor phòng", "đèn để bàn", "kệ để bàn", "lọ hoa decor", "khay để bàn"),
                "dien": ("lót chuột", "bàn phím cơ", "đèn led để bàn", "loa để bàn")},
    "de-thuong": {"nu": ("túi dễ thương nữ", "kẹp tóc dễ thương"), "nha": ("cốc dễ thương", "đèn ngủ dễ thương"),
                  "dien": ("ốp lưng dễ thương", "quạt mini dễ thương"), "dochoi": ("gấu bông capybara", "móc khóa dễ thương")},
    # Không phải gu: giày dép, túi để ghép bộ ở «Phối với món này» (PLAN-252, `phoi_do`). Web không hiện thành gu riêng.
    "giay-tui": {"nu": ("giày cao gót nữ", "giày búp bê nữ", "giày sneaker nữ", "giày loafer nữ", "sandal nữ", "boot nữ",
                        "túi đeo vai nữ", "túi tote nữ"),
                 "nam": ("giày sneaker nam", "giày tây nam", "giày lười nam", "túi đeo chéo nam")},
}
FASHION = {"nu", "nam"}
# Chữ chỉ loại đồ / giới: không nói lên gu nên không tính khi xét món có đúng gu.
PLAIN_WORDS = {"áo", "quần", "váy", "đầm", "chân", "nữ", "nam", "túi", "khoác", "thun", "sơ", "mi", "jean", "set"}
# Đồ trẻ em không vào gu ăn mặc (đã có gu «Mẹ và bé»); dây chun là quà tặng kèm. Đồ lót, đồ ngủ, đồ bầu vẫn lấy
# (chủ bot 21/12/2026: «shopee bán thì mình lấy»).
OFF = ("bé", "trẻ em", "em bé", "thiếu nhi", "sơ sinh", "mầm non", "tiểu học", "học sinh", "kid", "kids", "dây chun")


def _words(text: str) -> str:
    """Chữ thường, giữ dấu («bé» khác «be»), bỏ ký hiệu, gộp cách viết «xoè / xòe», «2 dây / hai dây»."""
    text = unicodedata.normalize("NFC", unicodedata.normalize("NFKC", text)).lower()
    text = " ".join("".join(c if c.isalnum() else " " for c in text).split())
    return f" {text} ".replace("xoè", "xòe").replace(" 2 dây ", " hai dây ")


def wearable(name: str) -> bool:
    text = _words(name)
    return not any(f" {word} " in text for word in OFF)


def fits(name: str, keyword: str) -> bool:
    """Tên món phải có đúng phần chỉ gu của từ khoá: «váy bánh bèo» → «bánh bèo». Sàn trả cả món lạc gu."""
    style = " ".join(word for word in _words(keyword).split() if word not in PLAIN_WORDS)
    return f" {style} " in _words(name) if style else deals.on_topic(name, keyword)


def turn(now: datetime) -> list[tuple[str, int]]:
    """(gu, nửa từ khoá) của giờ này: đi vòng qua mọi gu, hết một vòng thì đổi nửa còn lại."""
    names = list(GUS)
    start = int(now.timestamp() // 3600) * GU_PER_SCAN
    return [(names[at % len(names)], at // len(names) % 2) for at in range(start, start + GU_PER_SCAN)]


def load(repo: TrackingRepository) -> dict[str, dict[str, dict]]:
    return deals._load(repo, deals.GU_KEY, {})


def scan(repo: TrackingRepository, market, history: PriceHistoryClient, now: datetime,
         pause: Callable[[float], None] = clock.sleep) -> dict[str, int]:
    """Quét các gu của giờ này. Trả số món vừa thấy của từng gu; gu nào xong thì lưu ngay gu đó."""
    counts: dict[str, int] = {}
    for slug, half in turn(now):
        found: list[dict] = []
        try:
            for cat, keywords in GUS[slug].items():
                products: dict[int, dict] = {}
                keyword_of: dict[int, str] = {}
                for keyword in keywords[half::2]:
                    for product in market.top(keyword):
                        name = str(product.get("productName") or "")
                        try:
                            item_id = int(product.get("itemId"))
                        except (TypeError, ValueError):
                            continue
                        if item_id not in products and fits(name, keyword) and (cat not in FASHION or wearable(name)):
                            products[item_id], keyword_of[item_id] = product, keyword
                if not products:
                    continue
                stats = history.stats(sorted(products), days=30)
                pause(len(products) * 60 / deals.HISTORY_ITEMS_PER_MIN)
                # `fits` đã xét đúng gu; showcase chỉ lọc sao, lượt bán, còn hàng, ảnh, giá.
                rows = deals.showcase(products, stats, cat, {})
                found += [{**row, "kw": keyword_of[row["item_id"]]} for row in rows]
        except PriceWatchError as exc:
            logger.warning("[Cashback] món theo gu: dừng ở «%s» (%s)", slug, exc)
            break
        counts[slug] = len(found)
        if found:
            stock = load(repo)
            stock[slug] = deals.merge_showcase(stock.get(slug) or {}, found, now, PER_CAT)
            deals._save(repo, deals.GU_KEY, stock)
    logger.info("[Cashback] món theo gu: %s", counts)
    return counts

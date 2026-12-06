"""Anh Tư bình luận trận «Đua 3 Miền» (PLAN-204 §9).

`RaceGame` báo diễn biến qua `observe(kind, now, **fields)`; `tick(now)` trả tối đa một câu mỗi GAP giây, câu quan trọng
trước, câu quá hạn sống thì bỏ (tiếng luôn khớp hình — không đọc chuyện đã qua). Kho câu không bao giờ xin quà.
"""

import random
import re
from dataclasses import dataclass, field

from ..voice import ADMIN, BOARD, DROPOFF, GIFT, LOXE

GAP = 4.0  # giây giữa hai câu
IDLE_S = 8.0  # im chừng này giây thì tả trận
HORN_GAP = 15.0
LEAD_GAP = 8.0
CLOSE_GAP = 20.0
SAME_NAME_S = 6.0  # chặn: cùng người trong 6 giây → một câu
MERGE_S = 6.0  # tiếp lửa: nhiều người cùng đội trong 6 giây → một câu gộp tên
ROLE_GAP = 20.0  # câu nhập vai: mỗi người tối đa một câu trả lời / 20 giây
BANNED = ("tặng", "donate", "quà đi", "xin")  # T4: kho câu không câu nào xin quà

# kind → (mức ưu tiên giọng đọc, hạn sống giây; None = luôn đọc)
RULES: dict[str, tuple[int, float | None]] = {
    "finish_countdown": (ADMIN, None), "finish_win": (ADMIN, None),
    "grand": (DROPOFF, 10.0),
    "lion": (GIFT, 6.0), "toll": (GIFT, 6.0), "blocked_shield": (GIFT, 6.0), "shield": (GIFT, 6.0),
    "bao": (GIFT, 6.0), "lane": (GIFT, 6.0), "boost": (GIFT, 6.0),
    "horn": (LOXE, 4.0),
    "lead_change": (GIFT, 5.0), "close_gap": (LOXE, 5.0),
    "deo_start": (BOARD, 5.0), "sprint_start": (BOARD, 5.0), "start": (BOARD, 5.0),
    "idle": (LOXE, 3.0),
    "bag": (GIFT, 6.0), "eta": (GIFT, 6.0),
    "owner": (GIFT, 8.0),
}
SAME_NAME = {"lion", "toll", "blocked_shield", "shield"}
MERGE_TEAM = {"bao", "lane", "boost"}

LINES: dict[str, tuple[str, ...]] = {
    "owner": (
        "{name} lên làm chủ xe {team} rồi bà con ơi, xe giờ mang tên {name}!",
        "Xe {team} có chủ mới: nhà xe {name}! Bảng tên đầu xe đổi rồi đó.",
        "Chúc mừng {name}, từ giờ xe {team} chạy dưới tên nhà xe {name}.",
        "Đổi chủ rồi! {name} nắm tay lái xe {team}.",
        "Nhà xe {name} chính thức tiếp quản xe {team}, bà con miền {team} chạy theo chủ mới nào.",
    ),
    "finish_countdown": ("Ba. Hai. Một.",),
    "finish_win": ("Chúc mừng năm mới bà con {team}!",),
    "start": (
        "Xuất bến! Ba xe Tết lăn bánh, bà con thả tim tiếp xăng cho xe miền mình nha.",
        "Đèn xanh rồi bà con ơi, ba xe cùng chạy, coi xe nào về quê trước.",
        "Lên đường! Xe Bắc, xe Trung, xe Nam cùng rời bến Miền Đông.",
        "Chạy thôi bà con, đường về quê còn dài, giữ tim đều tay nha.",
        "Ba xe xuất phát cùng lúc, ai về quê trước thì đón giao thừa trước.",
    ),
    "deo_start": (
        "Lên đèo rồi bà con, đoạn này tim tính gấp đôi đó.",
        "Tới khúc đèo, dốc cao, tim bà con giờ là xăng gấp đôi.",
        "Đèo tới rồi! Hai chục giây này thả tim là xe bò lên lẹ gấp đôi.",
        "Đường đèo quanh co, bà con thả tim đỡ xe miền mình qua dốc nha.",
        "Xe đang leo đèo, tim lúc này nặng ký gấp đôi, đừng để xe tụt dốc.",
    ),
    "sprint_start": (
        "Nước rút rồi bà con ơi, khúc cuối này mọi thứ tính gấp đôi.",
        "Còn chút xíu là tới quê, nước rút, xe nào bứt lên đây!",
        "Vô khúc nước rút! Ai đang dẫn ráng giữ, ai đang sau ráng đuổi.",
        "Thấy cổng làng rồi bà con, nước rút, gấp đôi hết nha.",
        "Đoạn cuối rồi, ba xe dồn sức về đích, bà con hô to lên.",
    ),
    "horn": (
        "{names} bóp còi cho xe {team}, bim bim!",
        "Còi xe {team} kêu vang, nhờ {names} đó bà con.",
        "{names} nhấn còi giục xe {team} chạy lẹ.",
        "Bim bim, {names} đang hối xe {team} kìa.",
        "Xe {team} nghe còi của {names} là chạy hăng liền.",
    ),
    "boost": (
        "{names} tiếp nước tăng lực, xe {team} bốc lên rồi!",
        "Xe {team} uống nước tăng lực của {names}, chạy như bay.",
        "Có {names} tiếp sức, xe {team} vọt lên liền.",
        "{names} châm thêm lửa, xe {team} gầm máy rồi kìa.",
        "Xe {team} được {names} bơm sức, đang lao tới {place}.",
    ),
    "lane": (
        "{names} mở làn ưu tiên, xe {team} phóng vụt lên!",
        "Làn ưu tiên mở rồi, xe {team} nhờ {names} vượt một khúc dài.",
        "{names} dọn đường cho xe {team}, xe vọt qua liền.",
        "Xe {team} lách làn ưu tiên, cảm ơn {names} nha.",
        "Nhờ {names} mà xe {team} được chạy làn riêng, nhanh hết cỡ.",
    ),
    "bao": (
        "{names} bao nguyên xe {team}, băng rôn treo trên nóc rồi kìa!",
        "Xe {team} giờ là xe của {names}, chạy hết ga bà con ơi.",
        "{names} bao xe {team}, cả xe cảm ơn rần rần.",
        "Băng rôn {names} bay phấp phới trên xe {team}.",
        "Bà con xe {team} có chủ xe rồi, là {names} đó.",
    ),
    "toll": (
        "Ối, {name} cho xe {team} kẹt trạm thu phí rồi!",
        "{name} hạ barie, xe {team} đang dẫn phải dừng trạm chút xíu.",
        "Xe {team} kẹt trạm thu phí, {name} chơi chiêu này hay nè.",
        "Trạm thu phí đóng trước mặt xe {team}, công của {name} đó.",
        "{name} chặn xe {team} ở trạm, mấy xe sau tranh thủ đuổi theo.",
    ),
    "lion": (
        "Đoàn lân ra chặn đầu xe {team}, quà của {name} đó bà con!",
        "Tùng tùng tùng, {name} cho lân múa trước mũi xe {team}.",
        "Xe {team} phải dừng coi lân, {name} chơi lớn quá.",
        "{name} mời đoàn lân ra đường, xe {team} đứng hình luôn.",
        "Lân múa chặn xe {team}, ba giây này xe sau đuổi lẹ nha.",
    ),
    "blocked_shield": (
        "Xe {team} có khiên rồi, chặn hổng được đâu {name} ơi.",
        "Khiên xe {team} còn đó, quà của {name} thành tiếng còi cho xe mình.",
        "{name} muốn chặn mà xe {team} đang có khiên, đành bóp còi vậy.",
        "Xe {team} vừa bị chặn nên có khiên, {name} để chút nữa nha.",
        "Khiên sáng lên, xe {team} né được, {name} hú còi thay.",
    ),
    "shield": (
        "Xe {team} đang dẫn, {name} lắp khiên giữ ngôi đầu!",
        "{name} che khiên cho xe {team}, ai muốn chặn cũng chịu.",
        "Khiên bật lên quanh xe {team}, nhờ {name} đó bà con.",
        "{name} bảo vệ xe {team}, mười hai giây này không ai chặn được.",
        "Xe {team} có {name} giữ khiên, yên tâm chạy.",
    ),
    "grand": (
        "Cả đoàn dừng lại chúc Tết {name}! Năm mới phát tài phát lộc.",
        "{name} bao cả đoàn xe Tết, ba xe cùng dừng chúc Tết nè bà con.",
        "Pháo hoa rợp trời, cả đoàn cảm ơn {name}, chúc năm mới an khang.",
        "Ba xe cùng bóp còi chúc Tết {name}, năm mới vạn sự như ý.",
        "Chúc {name} năm mới sức khỏe dồi dào, cả đoàn xe Tết cảm ơn.",
    ),
    "lead_change": (
        "Xe {team} vượt lên dẫn đầu rồi bà con ơi!",
        "Đổi ngôi! Xe {team} qua mặt xe {rival}.",
        "Xe {team} lên đầu đoàn, xe {rival} phải đuổi theo rồi.",
        "Ngôi đầu đổi chủ, giờ xe {team} dẫn trước.",
        "Xe {team} vượt xe {rival} ngay khúc {place}!",
    ),
    "close_gap": (
        "Xe {team} với xe {rival} đang sát nút, chỉ cách nhau chút xíu.",
        "Hai xe đầu dí sát nhau, bà con miền nào thả tim mạnh hơn đây.",
        "Gay cấn quá, xe {team} và xe {rival} gần như ngang hàng.",
        "Xe {rival} bám đuôi xe {team}, sắp vượt tới nơi rồi.",
        "Sát nút luôn bà con, xe {team} chỉ nhỉnh hơn xe {rival} một chút.",
    ),
    "idle": (
        "Xe {team} đang dẫn, được {pct} phần trăm, xe {rival} bám theo sau.",
        "Xe {team} đang qua {place}, bà con miền mình thả tim tiếp xăng nha.",
        "Ba xe vẫn chạy đều, xe {team} đang nhỉnh hơn, xe {rival} chưa chịu thua.",
        "Đường về quê còn dài, xe {team} dẫn {pct} phần trăm, chưa có gì chắc đâu.",
        "Ai chưa lên xe thì gõ tên quê, thả tim là xe miền mình chạy nhanh hơn.",
    ),
    "bag": (
        "Bọc nè {name}, ráng chút sắp tới {place} rồi!",
        "Anh Tư đưa bọc liền nè {name}, sắp tới {place} rồi ráng chút.",
        "{name} cầm bọc đi, ngồi thẳng lưng, tới {place} là nghỉ.",
        "Bọc đây {name}, uống miếng nước, sắp qua {place} rồi.",
        "Có bọc liền {name} ơi, mở cửa sổ hít gió chút, sắp tới {place}.",
    ),
    "eta": (
        "Xe {team} được {pct} phần trăm rồi {name}, sắp tới {place}.",
        "{name} ơi, xe {team} đi được {pct} phần trăm, kế tới là {place}.",
        "Xe {team} đang chạy {pct} phần trăm đường, tới {place} nữa nè {name}.",
        "Gần lắm rồi {name}, xe {team} {pct} phần trăm, sắp qua {place}.",
        "{name} ráng ngồi chút, xe {team} mới {pct} phần trăm, tới {place} đã.",
    ),
}


def fixed_lines() -> list[str]:
    """Câu không có tên người xem → tạo sẵn giọng đọc khi bật chế độ đua (§9.4)."""
    out = list(LINES["finish_countdown"]) + [LINES["finish_win"][0].format(team=t) for t in ("miền Bắc", "miền Trung", "miền Nam")]
    for kind in ("start", "deo_start", "sprint_start"):
        out += list(LINES[kind])
    return out


def names_of(names: list[str]) -> str:
    """«Minh Anh», «Minh Anh và Hùng», «Minh Anh, Hùng và 3 người nữa»."""
    if len(names) <= 1:
        return names[0] if names else "bà con"
    if len(names) == 2:
        return f"{names[0]} và {names[1]}"
    return f"{names[0]}, {names[1]} và {len(names) - 2} người nữa"


@dataclass
class Item:
    kind: str
    prio: int
    at: float
    expires: float | None
    fields: dict
    names: list[str] = field(default_factory=list)


class Commentator:
    def __init__(self, rng: random.Random | None = None) -> None:
        self.rng = rng or random.Random()
        self.queue: list[Item] = []
        self.last_said = -1e9
        self.last_kind_at: dict[str, float] = {}
        self.last_text: dict[str, str] = {}
        self.name_at: dict[tuple[str, str], float] = {}  # (nhóm, tên) → lần cuối nói về người này
        self.role_at: dict[str, float] = {}

    def role_ok(self, uid: str, now: float) -> bool:
        """Câu nhập vai: mỗi người một câu trả lời / ROLE_GAP giây (T5)."""
        if now - self.role_at.get(uid, -1e9) < ROLE_GAP:
            return False
        self.role_at[uid] = now
        return True

    def observe(self, kind: str, now: float, **fields) -> None:
        prio, ttl = RULES[kind]
        name = fields.get("name") or ""
        if kind in SAME_NAME:
            if now - self.name_at.get(("block", name), -1e9) < SAME_NAME_S:
                return
            self.name_at[("block", name)] = now
        if kind == "horn":
            if now - self.last_kind_at.get("horn", -1e9) < HORN_GAP:
                return
        if kind == "lead_change" and now - self.last_kind_at.get(kind, -1e9) < LEAD_GAP:
            return
        if kind == "close_gap" and now - self.last_kind_at.get(kind, -1e9) < CLOSE_GAP:
            return
        if kind in MERGE_TEAM:  # gộp tên vào câu đang chờ cùng đội
            for item in self.queue:
                if item.kind in MERGE_TEAM and item.fields.get("team") == fields.get("team") and now - item.at < MERGE_S:
                    if name and name not in item.names:
                        item.names.append(name)
                    if kind == "bao":  # bao xe là chuyện lớn nhất: câu gộp đọc theo bao
                        item.kind = "bao"
                    return
        if kind in ("horn", "lead_change", "close_gap"):
            self.last_kind_at[kind] = now
        self.queue.append(Item(kind, prio, now, None if ttl is None else now + ttl, fields, [name] if name else []))

    def tick(self, now: float, idle: dict | None = None) -> tuple[str, int] | None:
        """(câu, mức ưu tiên) tới lượt đọc, hoặc None. `idle`: trường điền câu tả trận khi im lâu."""
        self.queue = [i for i in self.queue if i.expires is None or i.expires >= now]
        if now - self.last_said < GAP:
            return None
        if not self.queue:
            if idle is None or now - self.last_said < IDLE_S:
                return None
            item = Item("idle", RULES["idle"][0], now, None, idle)
        else:
            item = min(self.queue, key=lambda i: (i.prio, i.at))
            self.queue.remove(item)
        self.last_said = now
        return self.render(item), item.prio

    def render(self, item: Item) -> str:
        options = LINES[item.kind]
        last = self.last_text.get(item.kind)
        pool = [t for t in options if t != last] or list(options)
        template = self.rng.choice(pool)
        self.last_text[item.kind] = template
        fields = {"name": "bà con", "team": "", "rival": "", "pct": 0, "place": "quê", **item.fields}
        fields["names"] = names_of(item.names) if item.names else fields["name"]
        text = template.format(**fields)
        return re.sub(r"\s+", " ", text).strip()

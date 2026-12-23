"""Người xem dùng chung cho mọi chế độ chơi (PLAN-204 §3.3): `Viewer`, màu tên, tạo / nạp hồ sơ buổi trước.

Tách khỏi engine.py để chế độ cổ điển (`Engine`) và chế độ đua (`RaceGame`) cùng tạo người xem một kiểu — hồ sơ lưu
SQLite (`store.py`) đọc / ghi giống nhau, khách đổi chế độ giữa buổi không mất số chuyến, ngày ghé.
"""

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from .moderation import clean_name


def hue_of(uid: str) -> int:
    return int(hashlib.md5(uid.encode()).hexdigest()[:4], 16) % 360


@dataclass
class Viewer:
    uid: str
    name: str
    hue: int
    province: str | None = None
    stay: bool = False
    vip: bool = False
    fireworks: bool = False
    likes_trip: int = 0
    vs_at: float = -1e9  # lần cuối bình luận được điểm đối kháng
    vs_likes: int = 0  # tim lẻ chưa đủ một điểm đối kháng
    trips: int = 0
    followed: bool = False
    switched: bool = False
    last_chat: float = -1e9
    last_rest: float = -1e9
    last_where: float = -1e9
    last_ask: float = -1e9
    last_care: float = -1e9
    home_now: bool = False  # buổi này vừa được thả về quê (đặt vé tiếp → lơ xe trêu «mới về đã quay ra bến»)
    parcels: int = 0  # thùng quà Tết đi theo vé (PLAN-134 C): tặng quà lúc có vé → lên gầm xe, tới quê ôm vào cổng
    # hồ sơ nhớ qua các buổi live (PLAN-134 D, store.py): quê đã về, tổng tim / xu / comment, ngày đầu / cuối gặp, số ngày ghé
    home: str | None = None
    likes: int = 0
    gifts: int = 0
    comments: int = 0
    first_day: str = ""
    last_day: str = ""
    days: int = 0
    streak: int = 0  # số ngày ghé live liên tiếp (rank.py)
    returning: bool = False  # đã gặp ở buổi live trước → lơ xe chào lại (một lần mỗi buổi)
    gift_trip: int = 0  # xu cộng dồn trong chuyến này → tính bậc quà
    last_seen: float = 0.0  # lần cuối có bất kỳ tương tác nào (TikTok không báo ai rời phòng)
    last_share: float = -1e9
    last_notice: float = -1e9
    invited: bool = False  # buổi này lơ xe đã mời lên xe (thả tim nhiều mà chưa có vé)
    stage: float = 0.0  # điểm lên sóng trong buổi (quà / bình luận / tim) — xe tăng cường của người này được chiếu lâu hơn
    stage_comments: int = 0
    gift_session: int = 0  # xu tặng trong buổi (bảng «Chủ nhà xe»)
    prio_credit: bool = False  # tặng quà lúc chưa có vé → lần giữ chỗ kế tiếp được lên đầu hàng (một lần)
    avatar: str = ""  # ảnh đại diện TikTok (https)
    full: float = 100.0  # % no bụng lúc đang trên xe (anh 03/11: «% cơ thể … sắp đói»)
    hungry_told: bool = False
    snack: str | None = None  # món mua của cô bán hàng chuyến này (nem / bì / bánh mì) — hiện cạnh tên trên xe
    roll_missed: int = 0  # số lần lỡ điểm danh liên tiếp (có tương tác lại thì về 0)
    roll_skip: int = -1  # lỡ điểm danh ở chuyến số này → chuyến đó không xếp giường nữa (lùi xuống chuyến sau)
    last_chatter: float = -1e9  # lần cuối được AI đáp chuyện phiếm
    quiz_score: int = 0  # số câu đố trả lời đúng trong buổi
    priority: bool = False  # đang chờ chuyến sau đã tặng quà → đã được lên đầu hàng (một lần tới khi lên xe — PLAN-144)


def get_viewer(viewers: dict[str, Viewer], uid: str, name: str, recall: Callable[[str], dict | None] | None,
               today: Callable[[], date]) -> Viewer:
    """Người xem `uid` (tạo mới nếu chưa có; khách đã gặp ở buổi trước thì nạp hồ sơ qua `recall` — PLAN-134 D)."""
    name = clean_name(name) if name else name
    v = viewers.get(uid)
    if v is None:
        v = viewers[uid] = Viewer(uid, name or uid, hue_of(uid))
        row = recall(uid) if recall else None
        if row:
            v.home, v.trips, v.likes, v.gifts, v.comments = row["home"], row["trips"], row["likes"], row["gifts"], row["comments"]
            v.first_day, v.last_day, v.days = row["first_day"], row["last_day"], row["days"]
            v.streak = row.get("streak") or (1 if v.days else 0)
            v.returning = v.last_day < today().isoformat()
    elif name:
        v.name = name
    return v

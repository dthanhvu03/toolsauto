"""Chế độ «Đua 3 Miền» (PLAN-204): ba xe Tết Bắc / Trung / Nam đua về quê theo %, người xem chọn đội bằng tên tỉnh,
thả tim tiếp xăng, quà là quyền năng (5 cho xe mình, 2 chặn xe dẫn), khiên chống bị dí liên tục.

Vòng: BEN (chọn đội) → RACE (đua) → FINISH (đếm ngược giao thừa, đọc tên) → BEN. Máy trạng thái thuần: thời gian truyền vào
từ ngoài (`now`), không gọi mạng / ổ đĩa — test chạy bằng đồng hồ giả. Hub dùng `RaceGame` y như `Engine` (§3.2).
"""

import math
import random
from collections import Counter, deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from types import SimpleNamespace

from . import season
from .answers import asks, faq, is_question
from .engine import LIKE_MAX, MONEY_WINDOW, VN, as_int, avatar_url
from .moderation import allow_chat
from .parser import normalize, parse, words_of
from .provinces import BY_KEY
from .race_routes import ROUTE_DEST, place_at
from .race_talk import Commentator, fixed_lines
from .viewers import Viewer, get_viewer

TEAMS = ("bac", "trung", "nam")
TEAM_LABEL = {"bac": "MIỀN BẮC", "trung": "MIỀN TRUNG", "nam": "MIỀN NAM"}
TEAM_SPOKEN = {"bac": "miền Bắc", "trung": "miền Trung", "nam": "miền Nam"}
TEAM_SHORT = {"bac": "Bắc", "trung": "Trung", "nam": "Nam"}
TEAM_COLOR = {"bac": "#d64545", "trung": "#e8b923", "nam": "#2e9e5b"}
# Tên xe (anh 07/12): xe chạy bằng tên nhà xe, Bắc / Trung / Nam chỉ ở băng rôn. Người tặng nhiều xu nhất cho đội trong buổi
# là chủ xe → «Nhà xe <tên>»; tặng vượt thì giành quyền. Chưa có chủ: tên vui ngày Tết (không dùng tên nhà xe thật).
DEFAULT_BUS = {"bac": "Xe Bánh Chưng", "trung": "Xe Cành Mai", "nam": "Xe Mứt Dừa"}
REGION_TEAM = {"bac": "bac", "trung": "trung", "taynguyen": "trung", "nam": "nam"}

# §18 hằng số khởi điểm (chốt ở W3 / W11)
HEART_MAX = 0.6
HEART_REF = 150.0  # tim / 6 s của cả phòng để phần tim đạt đủ
HEART_CAP_PER_USER = 60  # tim / 6 s một người
HEART_WINDOW = 6.0
SIZE_EXP = 0.75  # tim đội chia cho (số người đang hoạt động) ** SIZE_EXP trước khi tính phần — đội đông không mặc định thắng (W3)
CHEER_STEP, CHEER_MAX, CHEER_GAP, CHEER_WINDOW = 0.05, 0.2, 10.0, 10.0
CHEER_REF_TEAM = 5  # đội đông hơn chừng này người thì mỗi câu cổ vũ nhẹ đi theo quân số (W3)
NATURAL_CAP, TOTAL_CAP = 2.0, 4.0
RUBBER_GAP, RUBBER_STEP, RUBBER_FLOOR, DRAFT_MULT = 15.0, 0.02, 0.75, 1.10
DRAFT_RANGE = (2.0, 10.0)
SHIELD_S = 12.0
DEO_AT, DEO_S = 40.0, 20.0
SPRINT_AT = 80.0
RIVAL_IDLE_MULT = 0.8
ACTIVE_S = 120.0
LANE_PCT, LANE_CAP = 6.0, 97.0
BEDS = 24
QUEUE_MAX = 3  # quyền năng xếp hàng ở bến mỗi đội
START_BONUS_STEP, START_BONUS_MAX = 1.0, 5.0
COMBO_S = 3.0
DT_MAX = 0.5
GRAND_S = 12.0
CAPTAIN_GAP = 5.0
HINT_GAP = 60.0
CHAT_GAP = 5.0
VOTE_S = 20.0
TIERS_CARD_GAP = 30.0
CLOSE_PCT = 2.0
UPGRADE_XU = 30
DEFAULT_TIERS = (1, 5, 10, 30, 100, 300, 1000)
NAMES_PER_TEAM = 60  # danh sách tên lướt khi về đích

# bậc → (kind, nhãn, icon, đích, mult, giây)
POWERS = (
    ("horn", "Bóp còi", "📯", "own", 1.5, 2.0),
    ("boost", "Nước tăng lực", "⚡", "own", 2.0, 6.0),
    ("toll", "Kẹt trạm thu phí", "🚧", "leader", 0.5, 2.0),
    ("lane", "Làn ưu tiên", "🛣️", "own", 1.0, 0.0),
    ("bao", "Bao xe", "🚌", "own", 1.8, 8.0),
    ("lion", "Đoàn múa lân", "🦁", "leader", 0.0, 3.0),
    ("grand", "Bao cả đoàn", "🎆", "all", 1.0, GRAND_S),
)
POWER_BY_KIND = {p[0]: p for p in POWERS}
HORN_STACK, HORN_MAX = 2.0, 10.0
GRAND_BOOST = (2.0, 8.0)
GRAND_SLOW = (0.5, 3.0)
SABOTAGE = ("toll", "lion")

CHEER_WORDS = ("nhanh", "nhanh len", "chay di", "chay le", "len", "go", "bac oi", "trung oi", "nam oi", "co len", "toi",
               "toi di", "vuot", "vuot di", "dua", "dua di", "can het", "ga", "tang ga", "bac", "trung", "nam")
# Từ cổ vũ trùng nghĩa khác khi bỏ dấu: gõ có dấu thì phải đúng dấu («tôi», «năm», «bác», «gà» không phải cổ vũ)
CHEER_MARKS = {"toi": "tới", "nam": "nam", "bac": "bắc", "trung": "trung", "ga": "ga", "dua": "đua", "go": "go"}
NOT_CHEER = ("nam nay", "nam sau", "nam ngoai", "nam moi", "toi nay", "bac tai", "con ga")  # gõ không dấu mà rõ nghĩa khác
ROLE_BAG = ("say xe", "mac oi", "co boc", "oi qua")
ROLE_ETA = ("bao lau", "toi chua", "con xa")
ROLE_TIERS = ("bao tai xe", "bao xe", "bao nhieu")
RULES_TEXT = "Comment tên quê → thả tim tiếp xăng cho xe miền mình"


@dataclass
class Effect:
    kind: str
    mult: float
    until: float
    by: str


@dataclass
class TeamState:
    key: str
    progress: float = 0.0
    members: list[str] = field(default_factory=list)
    effects: list[Effect] = field(default_factory=list)
    shield_until: float = 0.0
    points: Counter = field(default_factory=Counter)
    points_at: dict = field(default_factory=dict)  # uid → lúc điểm đổi lần cuối (hoà điểm: ai đạt trước)
    cheers: deque = field(default_factory=deque)
    hearts: deque = field(default_factory=deque)
    xu: int = 0
    banner: str | None = None
    finished_at: float | None = None
    active: bool = True
    beds: dict = field(default_factory=dict)  # uid → số giường 1..24
    captain: str | None = None  # uid
    captain_at: float = -1e9
    cheer_pending: int = 0
    cheer_name: str = ""
    cheer_emit_at: float = -1e9
    start_bonus: float = 0.0
    shown: float = 0.0  # tiến độ hiện trên màn (tua nhanh khi về đích)


@dataclass
class RoundState:
    no: int
    phase: str
    phase_until: float
    race_started: float = 0.0
    deo_until: float = 0.0
    deo_done: bool = False
    sprint: bool = False
    winner: str | None = None
    order: list[str] = field(default_factory=list)
    solo: bool = False
    empty: bool = False
    leader: str | None = None
    lead_changes: int = 0
    powers: Counter = field(default_factory=Counter)
    race_ended: float = 0.0


def team_of_province(key: str | None) -> str | None:
    return REGION_TEAM.get(BY_KEY[key].region) if key in BY_KEY else None


def valid_tiers(value) -> tuple[int, ...] | None:
    """7 mốc xu tăng dần, mốc đầu = 1 (tối đa 100.000); sai thì None."""
    try:
        tiers = tuple(int(x) for x in value)
    except (TypeError, ValueError):
        return None
    if len(tiers) != len(DEFAULT_TIERS) or tiers[0] != 1 or tiers[-1] > 100_000 or any(b <= a for a, b in zip(tiers, tiers[1:])):
        return None
    return tiers


def clean_tiers(value) -> tuple[int, ...]:
    return valid_tiers(value) or DEFAULT_TIERS


class RaceGame:
    mode = "race"

    def __init__(self, now: float = 0.0, settings: dict | None = None, recall: Callable[[str], dict | None] | None = None,
                 today: date | None = None, rng: random.Random | None = None):
        s = settings or {}
        self.today = today
        self.rng = rng or random.Random()
        self.recall = recall
        self.ben_s = float(s.get("race_ben_s", 30))
        self.base_s = float(s.get("race_base_s", 150))
        self.finish_s = float(s.get("race_finish_s", 30))
        self.max_s = float(s.get("race_max_s", 200))
        self.sabotage = bool(s.get("race_sabotage", True))
        self.rubber_on = bool(s.get("race_rubber", True))
        self.tiers = clean_tiers(s.get("race_tiers", DEFAULT_TIERS))
        self.ai_reply = bool(s.get("ai_reply", False))
        # thành viên Hub đọc / ghi (§3.2)
        self.viewers: dict[str, Viewer] = {}
        self.avatars: dict[str, str] = {}
        self.outbox: list[dict] = []
        self.dirty: set[str] = set()
        self.questions: list[dict] = []
        self.featured = None
        self.names_pending = False
        self.videos: list[dict] = []
        self.paused = False
        self.network = SimpleNamespace(departure=SimpleNamespace(key=s.get("departure", "hcm_miendong")))
        self.track_titles: list[str] = []
        self.music = {"index": 0, "on": True, "since": now}
        self.money_log: list[tuple[float, int, str]] = []
        self.started_at = now
        self.last_now = now
        self.talk = Commentator(self.rng)
        self.teams = {k: TeamState(k) for k in TEAMS}
        self.queued: list[dict] = []  # quyền năng tặng ở bến / lúc về đích → chạy đầu RACE kế tiếp
        self.pending_gift: dict[str, dict] = {}  # uid → combo đang gộp {xu, tier, last}
        self.grand: dict | None = None
        self.grand_queue: list[dict] = []
        self.last_hint = -1e9
        self.last_tiers_card = -1e9
        self.vote: dict | None = None
        self.last_result: dict | None = None
        self.wins_day = ""
        self.wins: Counter = Counter()
        self.streak = {"team": None, "count": 0}
        self.owner_xu: dict[str, Counter] = {k: Counter() for k in TEAMS}  # xu mỗi người tặng cho đội trong buổi (qua các vòng)
        self.owners: dict[str, str | None] = {k: None for k in TEAMS}  # uid chủ xe
        self.finished_rounds: list[dict] = []  # Hub lấy để ghi race_rounds
        self.last_chat: dict[str, float] = {}
        self._hearts_cache: dict[str, tuple] = {}
        self._crowd_cache: dict[str, tuple] = {}
        self.pending_times: tuple[float, float, float, float] | None = None
        self.round = RoundState(0, "BEN", now)
        self._enter_ben(now)

    # ---- tiện ích -------------------------------------------------------

    def emit(self, type_: str, **data) -> None:
        if "avatar" not in data and (url := self.avatars.get(data.get("name") or "")):
            data["avatar"] = url
        self.outbox.append({"type": type_, **data})

    def loxe(self, text: str, speak: bool = True, prio: int | None = None) -> None:
        data = {"text": text, "speak": speak}
        if prio is not None:
            data["prio"] = prio
        self.emit("loxe", **data)

    def drain(self) -> list[dict]:
        out, self.outbox = self.outbox, []
        return out

    def _today(self) -> date:
        return self.today or datetime.now(VN).date()

    def viewer(self, uid: str, name: str) -> Viewer:
        return get_viewer(self.viewers, uid, name, self.recall, self._today)

    @property
    def phase(self) -> str:
        return self.round.phase

    @property
    def log_phase(self) -> str:
        """Pha ghi vào báo cáo live (§14): tách khỏi pha của chế độ cổ điển."""
        return {"BEN": "RACE_BEN", "RACE": "RACE", "FINISH": "RACE_FINISH"}[self.round.phase]

    def team_of(self, v: Viewer) -> str | None:
        return team_of_province(v.province) or team_of_province(v.home)

    def member_team(self, uid: str) -> str | None:
        return next((k for k, t in self.teams.items() if uid in t.members), None)

    def participating(self) -> list[TeamState]:
        return [t for t in self.teams.values() if t.active]

    def leader(self) -> TeamState | None:
        teams = self.participating()
        if not teams:
            return None
        return max(teams, key=lambda t: (t.progress, -TEAMS.index(t.key)))

    def losing(self) -> TeamState:
        teams = self.participating() or list(self.teams.values())
        return min(teams, key=lambda t: (t.progress, len(t.members), TEAMS.index(t.key)))

    def tier_of(self, xu: int) -> int:
        """Bậc (0..6) cao nhất có xu ≥ mốc."""
        return max(i for i, m in enumerate(self.tiers) if xu >= m) if xu >= self.tiers[0] else -1

    def _active_viewer(self, uid: str, now: float) -> bool:
        v = self.viewers.get(uid)
        return v is not None and now - v.last_seen <= ACTIVE_S

    def _seen_today(self, v: Viewer) -> None:
        """Ghi ngày ghé (hồ sơ dùng chung với chế độ cổ điển, store.py)."""
        today = self._today()
        if v.last_day != today.isoformat():
            yesterday = (today - timedelta(days=1)).isoformat()
            v.streak = v.streak + 1 if v.last_day == yesterday else 1
            v.first_day = v.first_day or today.isoformat()
            v.last_day = today.isoformat()
            v.days += 1
        self.dirty.add(v.uid)

    # ---- vòng ----------------------------------------------------------

    def _enter_ben(self, now: float) -> None:
        if self.pending_times:  # giờ các pha đổi trên /control: áp dụng từ vòng này
            self.ben_s, self.base_s, self.finish_s, self.max_s = self.pending_times
            self.pending_times = None
        r = self.round
        self.round = RoundState(r.no + 1, "BEN", now + self.ben_s)
        for t in self.teams.values():
            keep = [u for u in t.members if self._active_viewer(u, now) and self.team_of(self.viewers[u]) == t.key]
            self.teams[t.key] = nt = TeamState(t.key)
            for uid in keep:
                self._seat(nt, uid)
        for v in self.viewers.values():
            v.gift_trip = 0
            v.switched = False
        self.emit("race_round", no=self.round.no, teams=list(TEAMS), last_result=self.last_result)

    def _start_race(self, now: float) -> None:
        r = self.round
        live = [k for k in TEAMS if any(self._active_viewer(u, now) for u in self.teams[k].members)]
        if len(live) >= 2:
            for k, t in self.teams.items():
                t.active = k in live
        else:
            r.solo = True
            if not live:
                r.empty = True
                live = [self.last_result["winner"] if self.last_result else TEAMS[0]]
            for k, t in self.teams.items():
                t.active = k in live
        r.phase = "RACE"
        r.race_started = now
        r.leader = None
        for t in self.teams.values():
            t.progress = t.shown = min(t.start_bonus, START_BONUS_MAX)
        self.emit("race_start", teams_active=[t.key for t in self.participating()], solo=r.solo, empty=r.empty)
        self.talk.observe("start", now)
        queued, self.queued = self.queued, []
        for q in queued:
            if q["kind"] == "grand_speed":
                self._grand_speed(q["team"], q["name"], now)
            else:
                self._apply(q["kind"], q["name"], q["uid"], q["team"], now, q["xu"])

    def _finish(self, now: float, winner: TeamState) -> None:
        r = self.round
        r.phase = "FINISH"
        r.phase_until = now + self.finish_s
        r.winner = winner.key
        r.race_ended = now
        winner.finished_at = now
        part = sorted(self.participating(), key=lambda t: (t is not winner, -t.progress, TEAMS.index(t.key)))
        rest = [t for t in self.teams.values() if not t.active]
        r.order = [t.key for t in part] + [t.key for t in rest]
        second = part[1].progress if len(part) > 1 else winner.progress
        final_gap = round(min(100.0, winner.progress) - min(100.0, second), 2)
        winner.progress = winner.shown = 100.0
        captains, names = {}, {}
        for t in self.teams.values():
            for uid in t.members:
                v = self.viewers.get(uid)
                if v is None:
                    continue
                v.trips += 1
                if t.key == winner.key and v.province:
                    v.home = v.province
                self.dirty.add(uid)
            cap = self._captain(t)
            captains[t.key] = self.viewers[cap].name if cap else None
            ordered = sorted(t.members, key=lambda u: (u != cap, -t.points.get(u, 0)))
            names[t.key] = [{"name": self.viewers[u].name, "avatar": self.viewers[u].avatar} for u in ordered][:NAMES_PER_TEAM]
        day = self._today().isoformat()
        if day != self.wins_day:
            self.wins_day, self.wins, self.streak = day, Counter(), {"team": None, "count": 0}
        if not r.empty:
            self.wins[winner.key] += 1
            self.streak = {"team": winner.key, "count": self.streak["count"] + 1 if self.streak["team"] == winner.key else 1}
        self.last_result = {"winner": winner.key, "order": r.order, "captain": captains.get(winner.key)}
        self.emit("race_finish", winner=winner.key, order=r.order, captain_by_team=captains, names_by_team=names,
                  empty=r.empty)
        self.talk.observe("finish_countdown", now)
        self.talk.observe("finish_win", now, team=TEAM_SPOKEN[winner.key])
        self.finished_rounds.append({
            "round": r.no, "started": r.race_started, "ended": now, "race_seconds": round(now - r.race_started, 1),
            "winner": winner.key, "order": r.order, "solo": r.solo,
            "members": {k: len(t.members) for k, t in self.teams.items()},
            "xu": {k: t.xu for k, t in self.teams.items()}, "powers": dict(r.powers), "final_gap": final_gap,
            "lead_changes": r.lead_changes, "captain": captains})

    def tick(self, now: float) -> None:
        last = self.last_now
        self.last_now = now
        frozen = self.paused or self.grand is not None
        if frozen and now > last:
            self._shift(now - last, include_grand=self.paused)
        if self.paused:
            return
        self._grand_tick(now)
        r = self.round
        if r.phase == "BEN":
            if now >= r.phase_until and self.grand is None:
                self._start_race(now)
        elif r.phase == "RACE":
            if self.grand is None:
                self._race_tick(now, min(DT_MAX, max(0.0, now - last)))
        elif r.phase == "FINISH":
            for t in self.teams.values():  # xe chưa về: overlay tua nhanh về đích trong ~4 s
                t.shown = min(100.0, t.shown + 25.0 * max(0.0, now - last))
            if now >= r.phase_until:
                self._enter_ben(now)
        self._combo_tick(now)
        self._cheer_flush(now)
        self._captain_tick(now)
        self._vote_tick(now)
        said = self.talk.tick(now, self._idle_fields() if r.phase == "RACE" and not r.solo else None)
        if said:
            self.loxe(said[0], prio=said[1])

    def _shift(self, dt: float, include_grand: bool) -> None:
        """Tạm dừng / cảnh Bao cả đoàn: mọi đồng hồ của trận đứng yên (§5.4)."""
        r = self.round
        r.phase_until += dt
        r.race_started += dt
        if r.deo_until:
            r.deo_until += dt
        for t in self.teams.values():
            for e in t.effects:
                e.until += dt
            if t.shield_until:
                t.shield_until += dt
        if include_grand and self.grand:
            self.grand["until"] += dt
        if self.vote:
            self.vote["until"] += dt

    def _race_tick(self, now: float, dt: float) -> None:
        r = self.round
        for t in self.teams.values():
            t.effects = [e for e in t.effects if e.until > now]
            self._prune(t, now)
        reach = {}  # % chưa cắt ở 100: hai xe cùng cán đích trong một nhịp thì xe vượt vạch xa hơn về trước
        for t in self.teams.values():
            if r.solo and not t.active:
                continue
            reach[t.key] = max(0.0, t.progress + 100.0 / self.base_s * self.mult(t, now) * dt)
            t.progress = min(100.0, reach[t.key])
            if not t.active:
                t.progress = min(t.progress, 99.0)  # xe chạy nền không bao giờ về nhất
            t.shown = t.progress
        lead = self.leader()
        if lead is None:
            return
        if not r.deo_done and lead.progress >= DEO_AT:
            r.deo_done = True
            r.deo_until = now + DEO_S
            self.emit("race_deo", seconds=DEO_S)
            self.talk.observe("deo_start", now)
        if not r.sprint and lead.progress >= SPRINT_AT:
            r.sprint = True
            self.emit("race_sprint")
            self.talk.observe("sprint_start", now)
        if r.leader != lead.key:
            if r.leader is not None and not r.solo:
                r.lead_changes += 1
                place, _ = place_at(lead.key, lead.progress)
                self.talk.observe("lead_change", now, team=TEAM_SHORT[lead.key], rival=TEAM_SHORT[r.leader], place=place)
            r.leader = lead.key
        part = sorted(self.participating(), key=lambda t: -t.progress)
        if len(part) >= 2 and part[0].progress - part[1].progress < CLOSE_PCT and part[0].progress > 10:
            self.talk.observe("close_gap", now, team=TEAM_SHORT[part[0].key], rival=TEAM_SHORT[part[1].key])
        done = [t for t in self.participating() if t.progress >= 100.0]
        if done:
            best = max(reach[t.key] for t in done)
            self._finish(now, self.rng.choice([t for t in done if reach[t.key] == best]))  # bằng hệt nhau: bốc thăm
        elif now - r.race_started >= self.max_s:
            self._finish(now, lead)

    def _prune(self, t: TeamState, now: float) -> None:
        while t.hearts and now - t.hearts[0][0] > HEART_WINDOW:
            t.hearts.popleft()
        while t.cheers and now - t.cheers[0][0] > CHEER_WINDOW:
            t.cheers.popleft()

    # ---- tốc độ (§7.3, §7.5) --------------------------------------------

    def hearts_of(self, t: TeamState) -> float:
        """Tim 6 s gần nhất của đội, mỗi người tính tối đa HEART_CAP_PER_USER (gọi nhiều lần trong một nhịp: lưu tạm)."""
        key = (t.key, len(t.hearts), t.hearts[-1][0] if t.hearts else 0.0, t.hearts[0][0] if t.hearts else 0.0)
        hit = self._hearts_cache.get(t.key)
        if hit and hit[0] == key:
            return hit[1]
        per: Counter = Counter()
        for _, uid, n in t.hearts:
            per[uid] += n
        total = float(sum(min(HEART_CAP_PER_USER, n) for n in per.values()))
        self._hearts_cache[t.key] = (key, total)
        return total

    def crowd(self, t: TeamState) -> int:
        """Quân số đội: thành viên còn hoạt động (tương tác trong ACTIVE_S giây) — lưu tạm mỗi giây."""
        now = self.last_now
        hit = self._crowd_cache.get(t.key)
        if hit and now - hit[0] < 1.0 and hit[1] == len(t.members):
            return hit[2]
        n = sum(1 for u in t.members if self._active_viewer(u, now))
        self._crowd_cache[t.key] = (now, len(t.members), n)
        return n

    def fuel(self, t: TeamState) -> float:
        """Tim đội đã quy theo quân số (SIZE_EXP) — dùng để chia phần xăng giữa các đội."""
        if not SIZE_EXP:
            return self.hearts_of(t)
        return self.hearts_of(t) / max(1, self.crowd(t)) ** SIZE_EXP

    def share(self, t: TeamState) -> float:
        total = sum(self.fuel(x) for x in self.participating())
        return self.fuel(t) / total if total > 0 else 0.0

    def activity(self) -> float:
        return min(1.0, sum(self.hearts_of(x) for x in self.participating()) / HEART_REF)

    def mult(self, t: TeamState, now: float) -> float:
        if not t.active:
            return RIVAL_IDLE_MULT
        m_fuel = 1 + HEART_MAX * self.share(t) * self.activity()
        if now < self.round.deo_until:
            m_fuel = 1 + 2 * (m_fuel - 1)
        m_cheer = 1 + min(CHEER_MAX, CHEER_STEP * len(t.cheers) * CHEER_REF_TEAM / max(CHEER_REF_TEAM, self.crowd(t)))
        m = min(m_fuel * m_cheer, NATURAL_CAP)
        for e in t.effects:
            if e.until > now:
                m *= e.mult
        m *= self.rubber(t)
        return max(0.0, min(TOTAL_CAP, m))

    def rubber(self, t: TeamState) -> float:
        if not self.rubber_on or self.round.solo:
            return 1.0
        part = sorted(self.participating(), key=lambda x: (-x.progress, TEAMS.index(x.key)))
        if len(part) < 2:
            return 1.0
        lead = part[0]
        gap = lead.progress - part[1].progress
        if t is lead and gap > RUBBER_GAP:
            return max(RUBBER_FLOOR, 1 - RUBBER_STEP * (gap - RUBBER_GAP))
        if t is not lead and DRAFT_RANGE[0] <= lead.progress - t.progress <= DRAFT_RANGE[1]:
            return DRAFT_MULT
        return 1.0

    # ---- sự kiện vào (§6) ---------------------------------------------------

    def handle(self, event: dict, now: float) -> bool:
        kind = event.get("type")
        name = str(event.get("name") or "").strip()[:32]
        uid = str(event.get("uid") or name.lower())
        if not uid:
            return False
        v = self.viewer(uid, name)
        if (url := avatar_url(event.get("avatar"))) and v.avatar != url:
            v.avatar = url
            self.avatars[v.name] = url
        if kind != "join" or self.member_team(uid):
            v.last_seen = now
            self._seen_today(v)
        if kind == "comment":
            v.comments += 1
            self._on_comment(v, str(event.get("text") or ""), now)
        elif kind == "like":
            count = max(1, min(LIKE_MAX, as_int(event.get("count"))))
            v.likes += count
            self._on_like(v, count, now)
        elif kind == "gift":
            xu = max(1, as_int(event.get("diamonds")))
            v.gifts += xu
            v.gift_session += xu
            self._on_gift(v, xu, now)
        elif kind == "follow":
            if not v.followed:
                v.followed = True
                self.emit("follow", name=v.name, hue=v.hue)
        elif kind == "share":
            if now - v.last_share >= 60.0:
                v.last_share = now
                self.emit("share", name=v.name, province=BY_KEY[v.province].name if v.province in BY_KEY else None)
        elif kind == "join":
            self.emit("join", name=v.name)
        return True

    def _on_comment(self, v: Viewer, text: str, now: float) -> None:
        norm = normalize(text)
        if self._vote_answer(v, norm):
            return
        if self._role_play(v, norm, now):
            return
        cmd = parse(text)
        if cmd.kind == "province" and cmd.province:
            self._join(v, cmd.province.key, now)
            return
        if cmd.kind == "board" and not self.member_team(v.uid) and v.home in BY_KEY:
            self._join(v, v.home, now)  # khách quen gõ «lên xe»: về quê cũ
            return
        if cmd.kind == "stay":
            self._leave(v)
            self.emit("race_stay", name=v.name)
            return
        team = self.member_team(v.uid)
        if team and self._is_cheer(text):
            self._cheer(v, team, now)
            return
        if faq(text) or is_question(text):
            if self.ai_reply and allow_chat(text) and now - v.last_ask >= 30.0:
                v.last_ask = now
                self.questions = [*self.questions, {"uid": v.uid, "name": v.name, "text": text.strip()[:200], "at": now}][-10:]
            return
        if text.strip() and allow_chat(text) and now - self.last_chat.get(v.uid, -1e9) >= CHAT_GAP:
            self.last_chat[v.uid] = now
            self.emit("chat", name=v.name, text=text.strip()[:40], team=team, hue=v.hue)

    @staticmethod
    def _is_cheer(text: str) -> bool:
        words = words_of(text)
        if len(words) > 6:
            return False
        line = " " + " ".join(p if raw in (p, CHEER_MARKS.get(p, raw)) else "_" for raw, p in words) + " "
        for phrase in NOT_CHEER:
            line = line.replace(f" {phrase} ", " _ ")
        hits = [w for w in CHEER_WORDS if f" {w} " in line]
        # chỉ có từ dễ nhầm («nam», «toi», «bac oi») mà là câu hỏi thì để phần hỏi đáp lo
        return any(w.split()[0] not in CHEER_MARKS for w in hits) or bool(hits) and not asks(text)

    def _join(self, v: Viewer, province: str, now: float) -> None:
        team = team_of_province(province)
        old = self.member_team(v.uid)
        if old and old != team:
            if v.switched:
                self.emit("race_refused", name=v.name, reason="switch_once")
                return
            v.switched = True
        v.province = province
        if old != team:
            if old:
                self._unseat(self.teams[old], v.uid)
            t = self.teams[team]
            self._seat(t, v.uid)
            if self.round.phase == "RACE" and not t.active:
                t.active = True  # người mới vào đội đang chạy nền: xe đó vào cuộc (còn kịp đuổi nhờ hút gió / quà)
                self.round.solo = len(self.participating()) < 2
            if self.round.phase == "RACE":
                self.round.empty = False
        t = self.teams[team]
        bed = t.beds.get(v.uid)
        self.emit("race_board", name=v.name, avatar=v.avatar, team=team, province=BY_KEY[province].name, bed=bed)
        if old != team:
            self.emit("ticket", name=v.name, province=BY_KEY[province].name)  # giọng đọc gom tên lên xe như cũ

    def _leave(self, v: Viewer) -> None:
        old = self.member_team(v.uid)
        if old:
            self._unseat(self.teams[old], v.uid)
        v.province = None

    def _seat(self, t: TeamState, uid: str) -> None:
        if uid not in t.members:
            t.members.append(uid)
        used = set(t.beds.values())
        free = next((b for b in range(1, BEDS + 1) if b not in used), None)
        if free is not None:
            t.beds[uid] = free

    def _unseat(self, t: TeamState, uid: str) -> None:
        if uid in t.members:
            t.members.remove(uid)
        t.beds.pop(uid, None)
        t.points.pop(uid, None)

    def _upgrade_bed(self, t: TeamState, uid: str, now: float) -> None:
        """Người ở ghế phụ tặng ≥ 30 xu: lên giường của người không hoạt động lâu nhất (§8.1)."""
        if uid in t.beds:
            return
        idle = [u for u in t.beds if not self._active_viewer(u, now)]
        if not idle:
            return
        out = min(idle, key=lambda u: self.viewers[u].last_seen if u in self.viewers else -1e9)
        t.beds[uid] = t.beds.pop(out)

    def _add_points(self, t: TeamState, uid: str, pts: float, now: float) -> None:
        if pts <= 0:
            return
        t.points[uid] += pts
        t.points_at[uid] = now

    def _cheer(self, v: Viewer, team: str, now: float) -> None:
        t = self.teams[team]
        if any(u == v.uid and now - at < CHEER_GAP for at, u in t.cheers):
            return
        t.cheers.append((now, v.uid))
        self._add_points(t, v.uid, 2, now)
        t.cheer_pending += 1
        t.cheer_name = v.name

    def _cheer_flush(self, now: float) -> None:
        for t in self.teams.values():
            if t.cheer_pending and now - t.cheer_emit_at >= 1.0:
                self.emit("race_cheer", team=t.key, name=t.cheer_name, count=t.cheer_pending)
                t.cheer_pending = 0
                t.cheer_emit_at = now

    def _on_like(self, v: Viewer, count: int, now: float) -> None:
        team = self.member_team(v.uid)
        if team is None:
            if now - self.last_hint >= HINT_GAP:
                self.last_hint = now
                self.emit("race_hint", name=v.name, hint="pick_team")
            return
        t = self.teams[team]
        t.hearts.append((now, v.uid, count))
        self._add_points(t, v.uid, count / 10, now)

    # ---- quà → quyền năng (§6.3, §7) ------------------------------------

    def _on_gift(self, v: Viewer, xu: int, now: float) -> None:
        sprint = self.round.phase == "RACE" and self.round.sprint
        eff = xu * 2 if sprint else xu
        v.gift_trip += xu
        team = self.member_team(v.uid)
        self.money_log = [m for m in self.money_log if m[0] >= now - MONEY_WINDOW] + [(now, xu, v.name)]
        if team:
            t = self.teams[team]
            t.xu += xu
            self._add_points(t, v.uid, eff * 20, now)
            self.owner_xu[team][v.uid] += xu
            self._owner_check(team, now)
            if xu >= UPGRADE_XU:
                self._upgrade_bed(t, v.uid, now)
        combo = self.pending_gift.get(v.uid)
        if combo and now - combo["last"] < COMBO_S:
            combo["xu"] += eff
            combo["last"] = now
            tier = self.tier_of(combo["xu"])
            if tier > combo["tier"]:
                combo["tier"] = tier
                self._power(v, tier, team, now, xu)
        else:
            tier = self.tier_of(eff)
            self.pending_gift[v.uid] = {"xu": eff, "tier": tier, "last": now}
            if tier >= 0:
                self._power(v, tier, team, now, xu)

    def _combo_tick(self, now: float) -> None:
        for uid in [u for u, c in self.pending_gift.items() if now - c["last"] >= COMBO_S]:
            del self.pending_gift[uid]

    def _next_tier(self, uid: str) -> dict | None:
        combo = self.pending_gift.get(uid)
        have = combo["xu"] if combo else 0
        tier = self.tier_of(have)
        if tier + 1 >= len(self.tiers):
            return None
        kind, label, icon, *_ = POWERS[tier + 1]
        need = self.tiers[tier + 1] - have
        if self.round.phase == "RACE" and self.round.sprint:
            need = math.ceil(need / 2)
        return {"name": f"{icon} {label}", "kind": kind, "need_xu": max(1, need)}

    def _power(self, v: Viewer, tier: int, team: str | None, now: float, xu: int) -> None:
        kind = POWERS[tier][0]
        if self.round.phase != "RACE":
            self._queue_power(v, kind, team, now, xu, tier)
            return
        self._apply(kind, v.name, v.uid, team, now, xu)

    def _queue_power(self, v: Viewer, kind: str, team: str | None, now: float, xu: int, tier: int) -> None:
        if kind == "grand":
            self._grand_start(v.name, team, now, xu)
            return
        key = team or "_cheer"
        mine = [q for q in self.queued if (q["team"] or "_cheer") == key]
        if len(mine) >= QUEUE_MAX:
            target = self.teams[team] if team else self.losing()
            target.start_bonus = min(START_BONUS_MAX, target.start_bonus + START_BONUS_STEP * (tier + 1))
        else:
            self.queued.append({"kind": kind, "name": v.name, "uid": v.uid, "team": team, "xu": xu})
        self.emit("race_power", power=kind, team=team, name=v.name, avatar=v.avatar, xu=xu, seconds=0, queued=True,
                  next_tier=self._next_tier(v.uid))

    def _apply(self, kind: str, name: str, uid: str, team: str | None, now: float, xu: int) -> None:
        r = self.round
        own = self.teams[team] if team and self.teams[team].active else self.losing()
        if team is None or not self.teams[team].active:
            self.emit("race_assist", name=name, team=own.key)
        if kind in SABOTAGE and (not self.sabotage or r.solo):
            kind = "boost"
        place = place_at(own.key, own.progress)[1] or place_at(own.key, own.progress)[0]
        base = {"name": name, "avatar": self.avatars.get(name, ""), "xu": xu, "next_tier": self._next_tier(uid)}
        if kind == "grand":
            self._grand_start(name, own.key, now, xu)
            return
        if kind in SABOTAGE:
            lead = self.leader()
            if lead is None:
                return
            if lead is own and team is not None:
                own.shield_until = max(own.shield_until, now + SHIELD_S)
                r.powers["shield"] += 1
                self.emit("race_power", power="shield", team=own.key, converted_from=kind, seconds=SHIELD_S, **base)
                self.talk.observe("shield", now, name=name, team=TEAM_SHORT[own.key])
                return
            if now < lead.shield_until:
                self._horn(own, name, now)
                r.powers["blocked"] += 1
                self.emit("race_power", power="blocked", team=own.key, target=lead.key, converted_from=kind, seconds=2.0,
                          **base)
                self.talk.observe("blocked_shield", now, name=name, team=TEAM_SHORT[lead.key])
                return
            _, _, _, _, m, secs = POWER_BY_KIND[kind]
            old = next((e for e in lead.effects if e.kind in (*SABOTAGE, "grand_slow")), None)
            until = now + secs
            if old:  # một xe chỉ chịu một hiệu ứng chặn: cái mới thay, giữ hạn dài hơn
                lead.effects.remove(old)
                until = max(until, old.until)
            lead.effects.append(Effect(kind, m, until, name))
            lead.shield_until = now + secs + SHIELD_S
            r.powers[kind] += 1
            self.emit("race_power", power=kind, team=own.key if team else None, target=lead.key, seconds=secs, **base)
            self.talk.observe(kind, now, name=name, team=TEAM_SHORT[lead.key])
            return
        r.powers[kind] += 1
        if kind == "horn":
            self._horn(own, name, now)
            secs = 2.0
        elif kind == "lane":
            own.progress = max(own.progress, min(LANE_CAP, own.progress + LANE_PCT))
            secs = 1.5
        else:
            _, _, _, _, m, secs = POWER_BY_KIND[kind]
            cur = next((e for e in own.effects if e.kind == kind), None)
            if cur:
                cur.until = max(cur.until, now + secs)
                cur.by = name
            else:
                own.effects.append(Effect(kind, m, now + secs, name))
            if kind == "bao":
                own.banner = name
        self.emit("race_power", power=kind, team=own.key, seconds=secs, **base)
        self.talk.observe(kind, now, name=name, team=TEAM_SHORT[own.key], place=place)

    def _horn(self, t: TeamState, name: str, now: float) -> None:
        cur = next((e for e in t.effects if e.kind == "horn" and e.until > now), None)
        if cur:
            cur.until = min(now + HORN_MAX, cur.until + HORN_STACK)
            cur.by = name
        else:
            t.effects.append(Effect("horn", POWER_BY_KIND["horn"][4], now + HORN_STACK, name))

    def _grand_start(self, name: str, team: str | None, now: float, xu: int) -> None:
        key = team or self.losing().key
        if self.grand is not None:
            self.grand_queue.append({"name": name, "team": key, "xu": xu})
            return
        self.grand = {"name": name, "team": key, "until": now + GRAND_S, "xu": xu}
        self.round.powers["grand"] += 1
        self.emit("race_grand", name=name, team=key, seconds=GRAND_S)
        self.emit("race_power", power="grand", team=key, name=name, avatar=self.avatars.get(name, ""), xu=xu,
                  seconds=GRAND_S, next_tier=None)
        self.talk.observe("grand", now, name=name)

    def _grand_tick(self, now: float) -> None:
        g = self.grand
        if g is None or now < g["until"]:
            return
        self.grand = None
        if self.round.phase == "RACE":
            self._grand_speed(g["team"], g["name"], now)
        else:
            self.queued.append({"kind": "grand_speed", "name": g["name"], "uid": "", "team": g["team"], "xu": 0})
        if self.grand_queue:
            nxt = self.grand_queue.pop(0)
            self._grand_start(nxt["name"], nxt["team"], now, nxt["xu"])

    def _grand_speed(self, team: str, name: str, now: float) -> None:
        for t in self.teams.values():
            if not t.active:
                continue
            if t.key == team:
                t.effects.append(Effect("grand_boost", GRAND_BOOST[0], now + GRAND_BOOST[1], name))
            else:
                t.effects = [e for e in t.effects if e.kind not in (*SABOTAGE, "grand_slow")]
                t.effects.append(Effect("grand_slow", GRAND_SLOW[0], now + GRAND_SLOW[1], name))

    # ---- Chủ xe: người tặng nhiều xu nhất cho đội trong buổi ------------------

    def bus_name(self, team: str) -> str:
        uid = self.owners[team]
        return f"Nhà xe {self.viewers[uid].name}" if uid in self.viewers else DEFAULT_BUS[team]

    def _owner_check(self, team: str, now: float) -> None:
        """Tặng *vượt* chủ xe hiện tại (bằng thì chủ cũ giữ) thì lên làm chủ; báo màn hình + Anh Tư."""
        gifts = self.owner_xu[team]
        cur = self.owners[team]
        uid, xu = gifts.most_common(1)[0]
        if uid == cur or (cur is not None and xu <= gifts[cur]):
            return
        prev = self.viewers[cur].name if cur in self.viewers else None
        self.owners[team] = uid
        name = self.viewers[uid].name
        self.emit("race_owner", team=team, name=name, xu=xu, prev=prev, bus=self.bus_name(team))
        self.talk.observe("owner", now, name=name, team=TEAM_SHORT[team])

    # ---- Trưởng đoàn (§8.4) ------------------------------------------------

    def _captain(self, t: TeamState) -> str | None:
        best = [(p, -t.points_at.get(u, 0.0), u) for u, p in t.points.items() if p > 0 and u in t.members]
        return max(best)[2] if best else None

    def _captain_tick(self, now: float) -> None:
        for t in self.teams.values():
            cap = self._captain(t)
            if cap != t.captain and now - t.captain_at >= CAPTAIN_GAP:
                t.captain = cap
                t.captain_at = now
                if cap:
                    self.emit("race_captain", team=t.key, name=self.viewers[cap].name)

    # ---- câu nhập vai (§9.3) ----------------------------------------------

    def _role_play(self, v: Viewer, norm: str, now: float) -> bool:
        words = f" {norm} "
        hit = lambda phrases: any(f" {p} " in words for p in phrases)  # noqa: E731
        team = self.member_team(v.uid)
        t = self.teams[team] if team else self.leader() or self.teams[TEAMS[0]]
        place = place_at(t.key, t.progress)[1] or place_at(t.key, t.progress)[0]
        if hit(ROLE_BAG):
            if self.talk.role_ok(v.uid, now):
                self.emit("race_bag", name=v.name, team=team)
                self.talk.observe("bag", now, name=v.name, place=place)
            return True
        if ("nhac" in norm.split()) and ("doi" in norm.split() or "tat" in norm.split()):
            if self.vote is None and self.track_titles and self.talk.role_ok(v.uid, now):
                n = len(self.track_titles)
                idx = [(self.music["index"] + k) % n for k in range(1, min(3, n) + 1)]
                titles = [self.track_titles[i] for i in idx]  # nhớ tên bài: nhạc bị xoá giữa lúc bầu thì số thứ tự lệch
                self.vote = {"options": titles, "counts": Counter(), "voters": set(), "until": now + VOTE_S}
                self.emit("race_vote", options=titles, seconds=VOTE_S)
            return True
        if hit(ROLE_ETA):
            if self.talk.role_ok(v.uid, now):
                self.talk.observe("eta", now, name=v.name, team=TEAM_SHORT[t.key], pct=round(t.progress), place=place)
            return True
        if hit(ROLE_TIERS):
            if now - self.last_tiers_card >= TIERS_CARD_GAP:
                self.last_tiers_card = now
                self.emit("race_tiers_card")
            return True
        return False

    def _vote_answer(self, v: Viewer, norm: str) -> bool:
        if self.vote is None or norm not in ("1", "2", "3"):
            return False
        i = int(norm) - 1
        if i < len(self.vote["options"]) and v.uid not in self.vote["voters"]:
            self.vote["voters"].add(v.uid)
            self.vote["counts"][i] += 1
        return True

    def _vote_tick(self, now: float) -> None:
        if self.vote is None or now < self.vote["until"]:
            return
        vote, self.vote = self.vote, None
        best = max(vote["counts"].items(), key=lambda kv: (kv[1], -kv[0]))[0] if vote["counts"] else None
        if best is None or (title := vote["options"][best]) not in self.track_titles:  # không ai bầu / bài vừa bị xoá
            self.emit("race_vote_end", index=None)
            return
        self.music["index"] = self.track_titles.index(title)
        self.music["since"] = now
        self.emit("race_vote_end", index=best, title=title)

    # ---- bình luận ---------------------------------------------------------

    def _idle_fields(self) -> dict | None:
        part = sorted(self.participating(), key=lambda t: (-t.progress, TEAMS.index(t.key)))
        if len(part) < 2:
            return None
        lead, second = part[0], part[1]
        return {"team": TEAM_SHORT[lead.key], "rival": TEAM_SHORT[second.key], "pct": round(lead.progress),
                "place": place_at(lead.key, lead.progress)[0]}

    @staticmethod
    def voice_lines() -> list[str]:
        return fixed_lines()

    # ---- điều khiển (§15) ----------------------------------------------------

    def start_now(self) -> None:
        if self.round.phase != "BEN":
            raise ValueError("Chỉ xuất bến được khi đang ở bến.")
        self.round.phase_until = self.last_now

    def end_round(self) -> None:
        if self.round.phase != "RACE":
            raise ValueError("Chỉ kết thúc được khi đang đua.")
        self._finish(self.last_now, self.leader() or self.teams[TEAMS[0]])

    def new_round(self) -> None:
        self._enter_ben(self.last_now)

    def skip(self) -> None:
        {"BEN": self.start_now, "RACE": self.end_round, "FINISH": self.new_round}[self.round.phase]()

    def apply_settings(self, s: dict) -> None:
        """Đổi trên /control: mốc quà, chặn, giữ sát nút có hiệu lực ngay; giờ các pha áp dụng từ vòng sau (§11)."""
        times = (float(s["race_ben_s"]), float(s["race_base_s"]), float(s["race_finish_s"]), float(s["race_max_s"]))
        if times != (self.ben_s, self.base_s, self.finish_s, self.max_s):
            self.pending_times = times
        self.sabotage, self.rubber_on = bool(s["race_sabotage"]), bool(s["race_rubber"])
        self.tiers = clean_tiers(s["race_tiers"])
        self.ai_reply = bool(s.get("ai_reply", False))

    # ---- nhạc: một đài cho cả trận ------------------------------------------

    def advance_music(self, lengths: list[float], auto: bool) -> None:
        if not auto or not lengths:
            return
        st = self.music
        length = lengths[st["index"] % len(lengths)]
        if st["on"] and self.last_now - st["since"] >= length:
            st["index"] += 1
            st["since"] += length
            if self.last_now - st["since"] > length:
                st["since"] = self.last_now

    def music_step(self, _no=None, step: int = 1) -> None:
        self.music["index"] += step
        self.music["since"] = self.last_now

    def music_set(self, _no=None, index: int = 0) -> None:
        if index < 0:
            raise ValueError("Không có bài này.")
        self.music["index"] = index
        self.music["since"] = self.last_now

    def music_toggle(self, _no=None) -> None:
        self.music["on"] = not self.music["on"]
        self.music["since"] = self.last_now

    def auto_feature(self, *_args) -> None:
        """Chế độ đua không có xe tăng cường để chiếu."""

    # ---- Hub đọc -------------------------------------------------------------

    def next_question(self, now: float, max_age: float) -> dict | None:
        self.questions = [q for q in self.questions if now - q["at"] <= max_age]
        return self.questions.pop(0) if self.questions else None

    def ai_context(self, uid: str) -> dict:
        """Tình hình cho AI trả lời (cùng khoá với Engine.ai_context để ai_reply.prompt dùng được)."""
        v = self.viewers.get(uid)
        team = self.member_team(uid)
        t = self.teams[team] if team else self.leader() or self.teams[TEAMS[0]]
        here, nxt = place_at(t.key, t.progress)
        ticket = ({"status": "seat", "bus_no": f"xe {TEAM_SPOKEN[team]}", "province": BY_KEY[v.province].name}
                  if team and v and v.province in BY_KEY else {"status": "home" if v and v.trips else "none"})
        return {"mode": "race", "phase": {"BEN": "BOARDING", "RACE": "DRIVING", "FINISH": "FINISH"}[self.round.phase],
                "bus_no": f"đua 3 miền vòng {self.round.no}", "lane": f"xe {TEAM_SPOKEN[t.key]} {round(t.progress)}%",
                "departure": "Miền Đông", "riders": len(t.members), "next": nxt or here, "waiting": 0,
                "days_to_tet": max(0, (season.TET_DAY - self._today()).days), "ticket": ticket}

    def money(self) -> dict:
        now = self.last_now
        hour = [m for m in self.money_log if m[0] >= now - MONEY_WINDOW]
        ten = sum(x for t, x, _ in hour if t >= now - 600)
        by: dict[str, int] = {}
        for _, x, name in hour:
            by[name] = by.get(name, 0) + x
        span = min(MONEY_WINDOW, max(60.0, now - self.started_at))
        xu = sum(x for _, x, _ in hour)
        return {"hour_xu": xu, "ten_xu": ten, "gifts": len(hour), "gifters": len(by), "span_min": round(span / 60),
                "pace_xu": round(xu * MONEY_WINDOW / max(600.0, span)),
                "top": [{"name": n, "xu": x} for n, x in sorted(by.items(), key=lambda kv: -kv[1])[:5]]}

    def take_dirty(self) -> list[dict]:
        rows = [{"uid": v.uid, "name": v.name, "home": v.home, "trips": v.trips, "likes": v.likes, "gifts": v.gifts,
                 "comments": v.comments, "first_day": v.first_day, "last_day": v.last_day, "days": v.days,
                 "streak": v.streak}
                for uid in self.dirty if (v := self.viewers.get(uid))]
        self.dirty = set()
        return rows

    def take_rounds(self) -> list[dict]:
        out, self.finished_rounds = self.finished_rounds, []
        return out

    def manifest(self) -> dict:
        buses = []
        for k, t in self.teams.items():
            riders = [{"name": self.viewers[u].name, "province": BY_KEY[self.viewers[u].province].name
                       if self.viewers[u].province in BY_KEY else "", "seat": t.beds.get(u)} for u in t.members]
            buses.append({"no": self.round.no, "main": True, "label": TEAM_LABEL[k], "arrow": "🏁", "phase": self.phase,
                          "featured": False, "riders": riders})
        return {"buses": buses, "queues": []}

    # ---- snapshot (§12.1) -------------------------------------------------

    def _team_view(self, t: TeamState, now: float) -> dict:
        here, nxt = place_at(t.key, t.shown)
        beds = sorted(((b, u) for u, b in t.beds.items()), key=lambda x: x[0])
        cap = t.captain
        return {
            "key": t.key, "label": TEAM_LABEL[t.key], "color": TEAM_COLOR[t.key], "active": t.active,
            "progress": round(t.shown, 2),
            "mult": round(self.mult(t, now), 2) if self.round.phase == "RACE" and self.grand is None else 0.0,
            "place": here, "next_place": nxt, "members": len(t.members),
            "extra": max(0, len(t.members) - len(t.beds)),
            "beds": [{"bed": b, "name": self.viewers[u].name, "avatar": self.viewers[u].avatar,
                      "province": BY_KEY[self.viewers[u].province].name if self.viewers[u].province in BY_KEY else "",
                      "vip": self.viewers[u].gift_trip > 0} for b, u in beds if u in self.viewers],
            "captain": self.viewers[cap].name if cap in self.viewers else None,
            "owner": self.viewers[self.owners[t.key]].name if self.owners[t.key] in self.viewers else None,
            "owner_xu": self.owner_xu[t.key][self.owners[t.key]] if self.owners[t.key] else 0,
            "bus_name": self.bus_name(t.key),
            "banner": t.banner,
            "shield_left": round(max(0.0, t.shield_until - now), 1),
            "effects": [{"kind": e.kind, "left": round(e.until - now, 1), "by": e.by} for e in t.effects if e.until > now],
            "xu": t.xu,
        }

    def snapshot(self) -> dict:
        r = self.round
        now = self.last_now
        lead = self.leader()
        return {
            "mode": "race",
            "phase": r.phase,
            "paused": self.paused,
            "phase_left": round(max(0.0, r.phase_until - now), 1) if r.phase != "RACE" else None,
            "round": r.no,
            "solo": r.solo,
            "empty": r.empty,
            "deo": {"on": now < r.deo_until, "left": round(max(0.0, r.deo_until - now), 1)},
            "sprint": r.sprint,
            "leader": lead.key if lead and r.phase != "BEN" else None,
            "grand": {"name": self.grand["name"], "team": self.grand["team"],
                      "left": round(max(0.0, self.grand["until"] - now), 1)} if self.grand else None,
            "race_elapsed": round(now - r.race_started, 1) if r.phase == "RACE" else None,
            "teams": [self._team_view(self.teams[k], now) for k in TEAMS],
            "today": {"wins": {k: self.wins.get(k, 0) for k in TEAMS}, "streak": dict(self.streak)},
            "last_result": self.last_result,
            "tiers": [{"min": m, "kind": p[0], "label": p[1], "icon": p[2]} for m, p in zip(self.tiers, POWERS)],
            "rules": RULES_TEXT,
            "music": {**self.music, "pos": round(now - self.music["since"], 1)},
            "vote": {"options": self.vote["options"],
                     "counts": [self.vote["counts"].get(i, 0) for i in range(len(self.vote["options"]))],
                     "left": round(max(0.0, self.vote["until"] - now), 1)} if self.vote else None,
            "days_to_tet": max(0, (season.TET_DAY - self._today()).days),
            "dest": {k: BY_KEY[ROUTE_DEST[k]].name for k in TEAMS},
        }

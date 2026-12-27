"""Chế độ «Đua 3 Miền» (PLAN-204 §16.1, R1–R20): đồng hồ giả, không ngủ, không mạng."""

import os
import random
from datetime import date

import pytest

from xe_tet.server.game import race as race_mod
from xe_tet.server.game.race import (DEFAULT_TIERS, HEART_CAP_PER_USER, LANE_CAP, POWERS, QUEUE_MAX, SHIELD_S,
                                     START_BONUS_MAX, TEAMS, RaceGame)

SETTINGS = {"race_ben_s": 30, "race_base_s": 150, "race_finish_s": 30, "race_max_s": 200, "race_sabotage": True,
            "race_rubber": True, "race_tiers": list(DEFAULT_TIERS)}
PROV = {"bac": "Hà Nội", "trung": "Nghệ An", "nam": "Cà Mau"}
# R18 đủ 30 lượt × 20.000 bước mất ~1,5 phút: chạy thường 2.000 bước / lượt; đủ bước: XE_TET_FUZZ_STEPS=20000
FUZZ_STEPS = int(os.getenv("XE_TET_FUZZ_STEPS", "2000"))


def game(**over) -> RaceGame:
    return RaceGame(0.0, {**SETTINGS, **over}, today=date(2026, 12, 10), rng=random.Random(7))


def say(g, name, text, t):
    g.handle({"type": "comment", "name": name, "text": text}, t)


def like(g, name, n, t):
    g.handle({"type": "like", "name": name, "count": n}, t)


def gift(g, name, xu, t):
    g.handle({"type": "gift", "name": name, "diamonds": xu, "gift": "quà"}, t)


def run(g, t0, t1, step=0.1):
    t = t0
    while t < t1 - 1e-9:
        t = round(t + step, 6)
        g.tick(t)
    return t


def to_race(g, teams=("bac", "trung", "nam"), t=1.0):
    """Mỗi đội một người (tên = khoá đội), chạy tới đầu RACE."""
    for k in teams:
        say(g, k, PROV[k], t)
    t = run(g, t, g.round.phase_until + 0.05)
    assert g.phase == "RACE"
    return t


def events(g, type_=None):
    out = g.drain()
    return [e for e in out if type_ is None or e["type"] == type_]


# ---- R1, R2: chọn đội -------------------------------------------------------

@pytest.mark.parametrize("text,team", [("Nghệ An", "trung"), ("na", "trung"), ("37", "trung"), ("Hà Nội", "bac"),
                                       ("Đắk Lắk", "trung"), ("Cà Mau", "nam"), ("Huế", "trung"), ("Sài Gòn", "nam")])
def test_r1_province_to_team(text, team):
    g = game()
    say(g, "Lan", text, 1.0)
    assert g.member_team("lan") == team
    board = events(g, "race_board")
    assert board and board[0]["team"] == team and board[0]["bed"] == 1


def test_r2_switch_once_per_round():
    g = game()
    say(g, "Lan", "Hà Nội", 1.0)
    say(g, "Lan", "Cà Mau", 2.0)
    assert g.member_team("lan") == "nam"
    say(g, "Lan", "Huế", 3.0)
    assert g.member_team("lan") == "nam"
    assert [e["reason"] for e in events(g, "race_refused")] == ["switch_once"]
    say(g, "Lan", "Hải Phòng", 4.0)  # cùng đội Bắc? không: đang ở Nam → đổi lần 2 bị chặn
    assert g.member_team("lan") == "nam"
    # vòng sau đổi được
    t = run(g, 4.0, 31.0)
    like(g, "Lan", 1, t)
    g.round.phase_until = t
    t = run(g, t, t + 400, step=0.5)
    while g.phase != "BEN":
        t = run(g, t, t + 1, step=0.5)
    say(g, "Lan", "Huế", t)
    assert g.member_team("lan") == "trung"


def test_stay_leaves_team():
    g = game()
    say(g, "Lan", "Hà Nội", 1.0)
    say(g, "Lan", "không về", 2.0)
    assert g.member_team("lan") is None
    assert events(g, "race_stay")


# ---- R3, R4: chạy nền ------------------------------------------------------------

def test_r3_no_interaction_round_length():
    g = game()
    t = run(g, 0.0, 30.05)
    assert g.phase == "RACE"
    start = g.round.race_started
    while g.phase == "RACE":
        t = run(g, t, t + 0.1)
    assert abs((g.round.race_ended - start) - 150) <= 1
    finish = events(g, "race_finish")
    assert len(finish) == 1 and finish[0]["winner"] in TEAMS


def test_r3_two_idle_teams_one_winner():
    g = game()
    t = to_race(g, ("bac", "nam"))
    while g.phase == "RACE":
        t = run(g, t, t + 0.1)
    assert abs((g.round.race_ended - g.round.race_started) - 150) <= 1
    assert len(events(g, "race_finish")) == 1


def test_r4_progress_bounds_and_lane_cap():
    g = game()
    t = to_race(g)
    g.teams["bac"].progress = 95.0
    gift(g, "bac", 30, t)
    assert g.teams["bac"].progress == LANE_CAP
    g.teams["bac"].progress = 98.0
    gift(g, "bac", 30, t + 5)
    assert g.teams["bac"].progress == 98.0
    for k in TEAMS:
        assert 0.0 <= g.teams[k].progress <= 100.0


# ---- R5: tim ------------------------------------------------------------------------

def test_r5_heart_cap_per_user():
    g = game()
    for i in range(10):
        say(g, f"a{i}", "Hà Nội", 1.0)
    say(g, "b0", "Cà Mau", 1.0)
    t = to_race(g, ("trung",), t=1.0)
    for i in range(10):
        like(g, f"a{i}", 60, t)
    like(g, "b0", 60, t)
    bac, nam = g.teams["bac"], g.teams["nam"]
    assert g.hearts_of(bac) == 600 and g.hearts_of(nam) == 60
    like(g, "b0", 5000, t + 0.1)  # vượt trần không tăng thêm
    assert g.hearts_of(nam) == HEART_CAP_PER_USER
    share_a = g.share(bac)
    assert share_a <= 1.0 and g.share(nam) > 0
    m = g.mult(bac, t + 0.2)
    assert m <= race_mod.NATURAL_CAP


def test_like_without_team_hints_once_per_minute():
    g = game()
    like(g, "Lan", 10, 1.0)
    like(g, "Lan", 10, 2.0)
    like(g, "Minh", 10, 61.5)
    assert [e["name"] for e in events(g, "race_hint")] == ["Lan", "Minh"]


# ---- R6–R11: quyền năng -----------------------------------------------------------

def lead(g, key, t):
    g.teams[key].progress = 50.0
    for k in TEAMS:
        if k != key:
            g.teams[k].progress = 30.0
    g.tick(t)


def test_r6_sabotage_targets_leader_only_and_leader_team_gets_shield():
    g = game()
    t = to_race(g)
    lead(g, "bac", t)
    events(g)
    gift(g, "nam", 10, t)  # trạm thu phí → xe Bắc (đang dẫn)
    p = events(g, "race_power")[-1]
    assert p["power"] == "toll" and p["target"] == "bac"
    assert any(e.kind == "toll" for e in g.teams["bac"].effects)
    assert not any(e.kind == "toll" for e in g.teams["trung"].effects + g.teams["nam"].effects)
    g2 = game()
    t = to_race(g2)
    lead(g2, "bac", t)
    events(g2)
    gift(g2, "bac", 10, t)  # người đội đang dẫn → khiên cho đội mình
    p = events(g2, "race_power")[-1]
    assert p["power"] == "shield" and p["converted_from"] == "toll"
    assert g2.teams["bac"].shield_until == pytest.approx(t + SHIELD_S)
    assert not any(e.kind == "toll" for tm in g2.teams.values() for e in tm.effects)


def test_r7_auto_shield_then_blocked_becomes_horn():
    g = game()
    t = to_race(g)
    lead(g, "bac", t)
    gift(g, "nam", 10, t)
    assert g.teams["bac"].shield_until == pytest.approx(t + 2 + SHIELD_S)
    events(g)
    gift(g, "trung", 10, t + 4)
    p = events(g, "race_power")[-1]
    assert p["power"] == "blocked" and p["target"] == "bac" and p["team"] == "trung"
    assert any(e.kind == "horn" for e in g.teams["trung"].effects)


def test_r8_cheer_squad_helps_losing_team():
    g = game()
    t = to_race(g)
    g.teams["bac"].progress, g.teams["trung"].progress, g.teams["nam"].progress = 40, 20, 30
    events(g)
    gift(g, "Khách", 5, t)
    p = events(g, "race_power")[-1]
    assert p["power"] == "boost" and p["team"] == "trung"


@pytest.mark.parametrize("tier", range(7))
def test_r9_each_tier(tier):
    g = game()
    t = to_race(g)
    lead(g, "bac", t)
    xu = DEFAULT_TIERS[tier]
    kind, _, _, target, mult, secs = POWERS[tier]
    before = g.teams["nam"].progress
    gift(g, "nam", xu, t)
    if kind == "grand":
        assert g.grand and g.grand["team"] == "nam"
        run(g, t, t + 12.2)
        assert any(e.kind == "grand_boost" and e.mult == 2.0 for e in g.teams["nam"].effects)
        assert any(e.kind == "grand_slow" and e.mult == 0.5 for e in g.teams["bac"].effects)
        return
    if kind == "lane":
        assert g.teams["nam"].progress == pytest.approx(before + 6)
        return
    tgt = g.teams["bac"] if target == "leader" else g.teams["nam"]
    e = next(e for e in tgt.effects if e.kind == kind)
    assert e.mult == mult and e.until == pytest.approx(t + secs)
    if kind == "bao":
        assert g.teams["nam"].banner == "nam"


def test_r9_horn_stacks_to_cap():
    g = game()
    t = to_race(g)
    for i in range(10):
        gift(g, "nam", 1, t + i * 3.5)  # cách nhau > 3 s: mỗi lần một bóp còi riêng
    t2 = t + 9 * 3.5
    horn = next(e for e in g.teams["nam"].effects if e.kind == "horn")
    assert horn.until - t2 <= 10.0 + 1e-6
    g2 = game()
    t = to_race(g2)
    for i in range(8):  # cùng lúc nhiều bóp còi (khác người) → cộng dồn tới trần 10 s
        g2._apply("horn", f"x{i}", f"x{i}", "nam", t, 1)
    horn = next(e for e in g2.teams["nam"].effects if e.kind == "horn")
    assert horn.until == pytest.approx(t + 10.0)


def test_r10_sprint_doubles_gift():
    g = game()
    t = to_race(g)
    lead(g, "bac", t)
    g.round.sprint = True
    events(g)
    gift(g, "nam", 5, t)
    assert events(g, "race_power")[-1]["power"] == "toll"
    assert g.teams["nam"].points["nam"] == 5 * 20 * 2


def test_r11_combo_merges_increments():
    g = game()
    t = to_race(g)
    events(g)
    for i in range(5):
        gift(g, "nam", 1, t + i * 0.4)
    kinds = [e["power"] for e in events(g, "race_power")]
    assert kinds == ["horn", "boost"]


def test_next_tier_hint():
    g = game()
    t = to_race(g)
    events(g)
    gift(g, "nam", 1, t)
    p = events(g, "race_power")[-1]
    assert p["next_tier"]["kind"] == "boost" and p["next_tier"]["need_xu"] == 4


# ---- R12: quà ở bến ----------------------------------------------------------------

def test_r12_gifts_at_ben_queue_then_bonus():
    g = game()
    say(g, "nam", "Cà Mau", 1.0)
    say(g, "bac", "Hà Nội", 1.0)
    for i in range(QUEUE_MAX + 4):
        gift(g, "nam", 5, 2.0 + i * 4)  # mỗi lần một boost (cách > 3 s)
    assert len(g.queued) == QUEUE_MAX
    assert g.teams["nam"].start_bonus == START_BONUS_MAX
    assert not g.teams["nam"].effects
    run(g, 30.0, 30.2)
    assert g.phase == "RACE"
    assert g.teams["nam"].progress >= START_BONUS_MAX
    assert any(e.kind == "boost" for e in g.teams["nam"].effects)


# ---- R13: tạm dừng --------------------------------------------------------------------

def test_r13_pause_freezes_everything():
    g = game()
    t = to_race(g)
    gift(g, "nam", 5, t)
    t = run(g, t, t + 1)
    p0 = {k: g.teams[k].progress for k in TEAMS}
    until = next(e.until for e in g.teams["nam"].effects if e.kind == "boost")
    g.paused = True
    t2 = run(g, t, t + 30)
    assert {k: g.teams[k].progress for k in TEAMS} == p0
    g.paused = False
    g.tick(t2 + 0.1)
    new_until = next(e.until for e in g.teams["nam"].effects if e.kind == "boost")
    assert new_until == pytest.approx(until + 30, abs=0.15)


def test_pause_at_ben_holds_timer():
    g = game()
    g.tick(1.0)
    left = g.round.phase_until - 1.0
    g.paused = True
    run(g, 1.0, 61.0)
    g.paused = False
    g.tick(61.1)
    assert g.phase == "BEN" and g.round.phase_until - 61.1 == pytest.approx(left - 0.1, abs=0.15)


# ---- R14: phòng vắng ----------------------------------------------------------------

def test_r14_solo_converts_sabotage():
    g = game()
    t = to_race(g, ("nam",))
    assert g.round.solo and [x.key for x in g.participating()] == ["nam"]
    events(g)
    gift(g, "nam", 10, t)
    assert events(g, "race_power")[-1]["power"] == "boost"


def test_r14_two_teams_third_inactive_cannot_win():
    g = game()
    t = to_race(g, ("bac", "nam"))
    assert not g.teams["trung"].active and not g.round.solo
    g.teams["trung"].progress = 99.5
    t = run(g, t, t + 5)
    assert g.phase == "RACE" and g.teams["trung"].progress <= 99.0
    assert g.mult(g.teams["trung"], t) == race_mod.RIVAL_IDLE_MULT


def test_empty_room_runs_empty_bus():
    g = game()
    run(g, 0.0, 30.2)
    assert g.round.solo and g.round.empty and len(g.participating()) == 1


def test_join_inactive_team_mid_race_activates_it():
    g = game()
    t = to_race(g, ("bac", "nam"))
    say(g, "Hoa", "Huế", t)
    assert g.teams["trung"].active


# ---- R16, R17: về đích ---------------------------------------------------------------

def test_r16_finish_trips_home_dirty():
    g = game()
    t = to_race(g, ("bac", "nam"))
    g.take_dirty()
    g.teams["nam"].progress = 99.9
    t = run(g, t, t + 1)
    assert g.phase == "FINISH" and g.round.winner == "nam"
    nam, bac = g.viewers["nam"], g.viewers["bac"]
    assert nam.trips == 1 and nam.home == "camau"
    assert bac.trips == 1 and bac.home is None
    rows = {r["uid"]: r for r in g.take_dirty()}
    assert rows["nam"]["home"] == "camau" and rows["nam"]["trips"] == 1 and rows["bac"]["trips"] == 1
    fin = events(g, "race_finish")[-1]
    assert fin["order"][0] == "nam" and set(fin["names_by_team"]) == set(TEAMS)
    assert len(g.take_rounds()) == 1


def test_r17_captain_highest_then_earliest():
    g = game()
    t = to_race(g, ("bac", "nam"))
    say(g, "Hai", "Hải Phòng", t)
    like(g, "bac", 50, t + 1)  # 5 điểm
    like(g, "Hai", 50, t + 2)  # 5 điểm, đạt sau
    g.tick(t + 10)
    assert g._captain(g.teams["bac"]) == "bac"
    like(g, "Hai", 10, t + 11)
    assert g._captain(g.teams["bac"]) == "hai"
    caps = [e for e in events(g, "race_captain") if e["team"] == "bac"]
    assert caps[0]["name"] == "bac"


def test_finish_then_new_round_keeps_active_members():
    g = game()
    t = to_race(g, ("bac", "nam"))
    g.teams["bac"].progress = 99.95
    t = run(g, t, t + 0.5)
    assert g.phase == "FINISH"
    t = run(g, t, t + 31)
    assert g.phase == "BEN" and g.round.no == 2
    assert "bac" in g.teams["bac"].members and g.teams["bac"].progress == 0


# ---- R18: fuzz ------------------------------------------------------------------------

def test_r18_fuzz_never_stuck_and_rules_hold():
    rng = random.Random(2026)
    names = [f"u{i}" for i in range(40)]
    provinces = ["Hà Nội", "Nghệ An", "Cà Mau", "Huế", "Đắk Lắk", "Cần Thơ", "Hải Phòng", "không về"]
    for _ in range(30):
        g = RaceGame(0.0, dict(SETTINGS), today=date(2026, 12, 10), rng=random.Random(rng.random()))
        t = 0.0
        for _ in range(FUZZ_STEPS):
            t += rng.choice((0.05, 0.1, 0.2, 0.5))
            roll = rng.random()
            n = rng.choice(names)
            if roll < 0.15:
                say(g, n, rng.choice(provinces), t)
            elif roll < 0.25:
                say(g, n, rng.choice(("nhanh lên", "Bắc ơi", "say xe quá", "bao lâu tới", "1", "hihi")), t)
            elif roll < 0.6:
                like(g, n, rng.choice((1, 5, 30, 200)), t)
            elif roll < 0.68:
                gift(g, n, rng.choice((1, 1, 1, 5, 10, 30, 100, 300, 1000)), t)
            elif roll < 0.69:
                g.paused = not g.paused
            elif roll < 0.695:
                g.apply_settings({**SETTINGS, "race_sabotage": rng.random() < 0.5, "race_rubber": rng.random() < 0.5})
            g.tick(t)
            if g.paused and rng.random() < 0.3:
                g.paused = False
            r = g.round
            if r.phase == "RACE":
                for k in TEAMS:
                    tm = g.teams[k]
                    assert 0.0 <= tm.progress <= 100.0
                    blocks = [e for e in tm.effects if e.kind in ("toll", "lion") and e.until > t]
                    assert len(blocks) <= 1
                    assert not blocks or tm.active
                assert t - r.race_started <= g.max_s + 1.0
            for e in g.drain():
                if e["type"] == "race_power" and e["power"] in ("toll", "lion") and not e.get("queued"):
                    assert e["target"] in TEAMS


def test_r18_every_phase_has_finite_deadline():
    g = game()
    t = 0.0
    seen = set()
    for _ in range(3000):
        t += 0.5
        g.tick(t)
        seen.add(g.phase)
        if g.phase != "RACE":
            assert g.round.phase_until - t <= max(g.ben_s, g.finish_s) + 0.01
    assert seen == {"BEN", "RACE", "FINISH"}


# ---- R20: snapshot ---------------------------------------------------------------------

def test_r20_snapshot_schema():
    g = game()
    to_race(g)
    s = g.snapshot()
    for key, typ in (("mode", str), ("phase", str), ("paused", bool), ("round", int), ("solo", bool), ("deo", dict),
                     ("sprint", bool), ("teams", list), ("today", dict), ("tiers", list), ("rules", str), ("music", dict)):
        assert isinstance(s[key], typ), key
    assert s["mode"] == "race" and s["phase_left"] is None
    assert [tm["key"] for tm in s["teams"]] == list(TEAMS)
    for tm in s["teams"]:
        for key in ("label", "color", "active", "progress", "mult", "place", "next_place", "members", "extra", "beds",
                    "captain", "banner", "shield_left", "effects", "xu"):
            assert key in tm, key
        assert 0 <= tm["progress"] <= 100
    assert len(s["tiers"]) == 7 and s["tiers"][0]["kind"] == "horn"
    assert "km" not in str(s["teams"])  # không lộ km


# ---- R19: cân bằng ---------------------------------------------------------------------

# tim / phút của phòng: mẫu cố định lấy từ live_minutes tháng 11 (251 phút, mỗi 8 phút một mẫu theo thứ tự tăng dần)
LIKES_PER_MIN = (0, 0, 0, 2, 8, 16, 25, 37, 53, 62, 91, 102, 117, 148, 184, 205, 233, 242, 256, 262, 287, 305, 330, 351,
                 375, 398, 425, 482, 549, 630, 663, 737)
# R19 đủ 500 vòng mất ~1 phút: chạy thường 200 vòng; đủ vòng: XE_TET_BALANCE_ROUNDS=500
BALANCE_ROUNDS = int(os.getenv("XE_TET_BALANCE_ROUNDS", "200"))


def simulate(rounds: int, seed: int = 1):
    rng = random.Random(seed)
    g = RaceGame(0.0, dict(SETTINGS), today=date(2026, 12, 10), rng=random.Random(seed))
    t, uid = 0.0, 0
    wins, gaps = {k: 0 for k in TEAMS}, []
    while len(gaps) < rounds:
        members = []
        for _ in range(rng.randint(6, 40)):  # phòng 6–40 người chọn đội: Nam 41 / Bắc 27 / Trung 32 %
            uid += 1
            team = rng.choices(("nam", "bac", "trung"), (41, 27, 32))[0]
            say(g, f"v{uid}", PROV[team], t)
            members.append((f"v{uid}", rng.expovariate(1.0)))  # người thả tim nhiều / ít
        names, weights = [m for m, _ in members], [w for _, w in members]
        rate = rng.choice(LIKES_PER_MIN) / 60.0
        gifts = {n: rng.uniform(0, 160) for n in names if rng.random() < 0.01}  # 1 % người tặng một lần
        g.round.phase_until = t
        t += 0.5
        g.tick(t)
        start = t
        while g.phase == "RACE":
            t += 1.0
            hearts = rng.random() * 2 * rate
            if hearts >= 1:
                for n in rng.choices(names, weights, k=max(1, int(hearts // 5))):
                    like(g, n, 5, t)
            for n in names:
                if rng.random() < 0.01:
                    say(g, n, "nhanh lên", t)
            for n, at in list(gifts.items()):
                if t - start >= at:
                    del gifts[n]
                    gift(g, n, rng.choice((1, 1, 1, 5, 10, 30, 100)), t)
            g.tick(t - 0.5)
            g.tick(t)
            g.drain()
        row = g.take_rounds()[-1]
        wins[row["winner"]] += 1
        gaps.append(row["final_gap"])
        g.new_round()
        g.drain()
        for n in names:  # vòng sau là phòng khác
            g.viewers[n].last_seen = -1e9
    return wins, sorted(gaps)[len(gaps) // 2]


def test_r19_balance():
    wins, median_gap = simulate(BALANCE_ROUNDS)
    total = sum(wins.values())
    assert max(wins.values()) / total <= 0.45, wins
    assert median_gap <= 8.0


# ---- chủ xe (anh 07/12): người tặng nhiều xu nhất cho đội trong buổi; tặng vượt mới giành --------------------------------

def test_bus_owner_takeover_and_name():
    g = game()
    say(g, "An", "Hà Nội", 1.0)
    say(g, "Bình", "Hải Phòng", 1.0)
    say(g, "Chi", "Cà Mau", 1.0)
    view = {t["key"]: t for t in g.snapshot()["teams"]}
    assert view["bac"]["bus_name"] == race_mod.DEFAULT_BUS["bac"] and view["bac"]["owner"] is None
    events(g)
    gift(g, "An", 5, 2.0)
    own = events(g, "race_owner")
    assert [(e["team"], e["name"], e["xu"], e["prev"]) for e in own] == [("bac", "An", 5, None)]
    assert g.snapshot()["teams"][0]["bus_name"] == "Nhà xe An"
    gift(g, "Bình", 5, 10.0)  # bằng xu: chủ cũ giữ
    assert not events(g, "race_owner") and g.bus_name("bac") == "Nhà xe An"
    gift(g, "Bình", 1, 20.0)  # vượt: giành quyền
    own = events(g, "race_owner")
    assert own[-1]["name"] == "Bình" and own[-1]["prev"] == "An" and g.bus_name("bac") == "Nhà xe Bình"
    assert g.bus_name("nam") == race_mod.DEFAULT_BUS["nam"]  # quà đội khác không đổi xe Nam
    g.new_round()  # giữ qua các vòng
    assert g.bus_name("bac") == "Nhà xe Bình" and g.snapshot()["teams"][0]["owner_xu"] == 6


# ---- rà soát 26/12 (PLAN-271) ------------------------------------------------

def cheered(text):
    """Người có đội gõ `text` lúc đang đua: có tính là cổ vũ không."""
    g = game()
    t = to_race(g)
    say(g, "bac", text, t + 1)
    return bool(g.teams["bac"].cheers)


@pytest.mark.parametrize("text", ["tôi mệt quá", "năm nay buồn", "tối nay lạnh ghê", "con gà", "bác tài ơi mấy giờ rồi",
                                  "năm nay tôi nghỉ mấy ngày?", "nam nay buon", "bac tai oi may gio roi", "dưa hấu"])
def test_chat_that_only_looks_like_a_cheer(text):
    assert not cheered(text)


@pytest.mark.parametrize("text", ["toi", "nam", "bac", "tới", "Nam", "Bắc ơi", "bac oi", "toi luon bac tai", "tới luôn bác tài",
                                  "tăng ga đi bác tài", "miền Nam", "đua đi", "ga", "cố lên", "trung oi co len", "chạy đi"])
def test_real_cheers_with_or_without_accents(text):
    assert cheered(text)


def test_question_with_nam_reaches_ai_instead_of_cheering():
    g = game()
    g.ai_reply = True
    t = to_race(g)
    say(g, "bac", "năm nay tôi nghỉ mấy ngày?", t + 40)
    assert [q["text"] for q in g.questions] == ["năm nay tôi nghỉ mấy ngày?"] and not g.teams["bac"].cheers


def test_two_buses_crossing_in_one_tick_furthest_wins(monkeypatch):
    g = game()
    t = to_race(g)
    monkeypatch.setattr(g, "mult", lambda team, now: {"bac": 1.0, "trung": 1.0, "nam": 1.5}[team.key])
    for k in TEAMS:
        g.teams[k].progress = 99.99
    g.tick(t + 0.1)
    assert g.round.winner == "nam" and g.round.order[0] == "nam"


def test_exact_tie_is_drawn_not_always_bac(monkeypatch):
    winners = set()
    for seed in range(20):
        g = game()
        t = to_race(g)
        g.rng = random.Random(seed)
        monkeypatch.setattr(g, "mult", lambda team, now: 1.0)
        for k in TEAMS:
            g.teams[k].progress = 99.99
        g.tick(t + 0.1)
        winners.add(g.round.winner)
    assert len(winners) > 1


def test_track_deleted_during_vote_does_not_crash():
    g = game()
    g.track_titles = ["A", "B", "C"]
    t = to_race(g)
    say(g, "bac", "đổi nhạc", t)
    options = g.vote["options"]
    say(g, "nam", "2", t + 1)
    g.track_titles = ["A"]
    g.snapshot()
    run(g, t, t + 21)
    end = events(g, "race_vote_end")[-1]
    assert options == ["B", "C", "A"] and g.vote is None and end["index"] is None

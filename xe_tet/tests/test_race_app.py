"""Hub chạy hai chế độ (PLAN-204 §16.3, A1–A4 + R15)."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from xe_tet.server import app as app_module
from xe_tet.server import live_log, settings, voice
from xe_tet.server.game.engine import Engine
from xe_tet.server.game.race import RaceGame


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "PATH", tmp_path / "xe_tet.json")
    monkeypatch.setattr(app_module, "hub", app_module.Hub())
    with TestClient(app_module.app) as c:
        yield c


def admin(client, **body):
    return client.post("/api/admin", json=body)


# ---- A1: hai chế độ, đổi giữa chừng --------------------------------------------------

def test_a1_switch_modes_mid_game_flushes_first(client, monkeypatch):
    hub = app_module.hub
    calls = []
    real_flush = hub.flush

    async def spy():
        calls.append(type(hub.engine).__name__)
        await real_flush()
    monkeypatch.setattr(hub, "flush", spy)
    client.post("/api/event", json={"type": "comment", "name": "An", "text": "Huế"})
    assert admin(client, action="mode", mode="race").json()["ok"]
    assert isinstance(hub.engine, RaceGame) and calls == ["Engine"]
    state = client.get("/api/state").json()
    assert state["mode"] == "race" and len(state["teams"]) == 3 and state["mode_locked"] is True
    client.post("/api/event", json={"type": "comment", "name": "An", "text": "Huế"})
    assert hub.engine.member_team("an") == "trung"
    assert admin(client, action="race_start").json()["ok"]
    hub.engine.tick(hub.engine.last_now + 0.1)
    assert hub.engine.phase == "RACE"
    assert admin(client, action="pause", paused=True).json()["ok"] and hub.engine.paused
    assert admin(client, action="pause", paused=False).json()["ok"]
    assert admin(client, action="race_end").json()["ok"] and hub.engine.phase == "FINISH"
    assert admin(client, action="mode", mode="classic").json()["ok"]
    assert isinstance(hub.engine, Engine) and calls == ["Engine", "RaceGame"]
    assert "teams" not in client.get("/api/state").json()


def test_a1_classic_only_actions_refused_in_race(client):
    admin(client, action="mode", mode="race")
    r = admin(client, action="quiz")
    assert r.status_code == 409 and "Cổ điển" in r.json()["error"]
    assert admin(client, action="music_next", bus_no=0, step=1).json()["ok"]
    assert client.get("/api/passengers").json()["buses"][0]["label"] == "MIỀN BẮC"


def test_a1_test_gift_and_settings_apply(client):
    admin(client, action="mode", mode="race")
    assert admin(client, action="settings", changes={"race_sabotage": False, "race_tiers": [1, 2, 3, 4, 5, 6, 7]}).json()["ok"]
    g = app_module.hub.engine
    assert g.sabotage is False and g.tiers == (1, 2, 3, 4, 5, 6, 7)
    assert admin(client, action="race_test_gift", team="nam", xu=5).json()["ok"]
    assert g.member_team("thử nam") == "nam"
    assert any(q["kind"] == "bao" for q in g.queued)  # ở bến: xếp hàng, 5 xu = bậc 5 theo mốc mới


def test_a1_loop_runs_in_race_mode(client):
    hub = app_module.hub
    admin(client, action="mode", mode="race")
    hub.sim_rate = 20

    async def few_ticks():
        task = asyncio.create_task(hub._loop())
        await asyncio.sleep(0.6)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    asyncio.run(few_ticks())
    assert hub.engine.viewers  # giả lập đã đổ người xem vào chế độ đua


# ---- A2: giọng đọc theo mức ưu tiên ------------------------------------------------------

def test_a2_voice_prio():
    a = voice.Announcer(emit=lambda _m: None, settings=lambda: {"voice_on": True})
    a.observe({"type": "loxe", "text": "câu thường"}, 0.0)
    a.observe({"type": "loxe", "text": "đếm ngược", "prio": voice.ADMIN}, 0.0)
    a.observe({"type": "loxe", "text": "sai mức", "prio": 99}, 0.0)
    prios = {item[2]: item[0] for item in a.queue}
    assert prios["đếm ngược"] == voice.ADMIN and prios["câu thường"] == voice.LOXE
    assert prios.get("sai mức", voice.LOXE) == voice.LOXE
    assert a.queue[0][2] == "đếm ngược"


# ---- A3: cài đặt --------------------------------------------------------------------------

def test_a3_settings_clean_race_keys():
    s = settings.clean({"mode": "turbo", "race_ben_s": 1, "race_base_s": 1000, "race_tiers": [1, 5, 5, 6, 7, 8, 9],
                        "race_min_viewers": -5, "race_sabotage": 0})
    assert s["mode"] == "classic"
    assert s["race_ben_s"] == 10 and s["race_base_s"] == 300 and s["race_max_s"] >= 320
    assert s["race_tiers"] == [1, 5, 10, 30, 100, 300, 1000]
    assert s["race_min_viewers"] == 0 and s["race_sabotage"] is False
    assert settings.clean({"race_tiers": "abc"})["race_tiers"] == [1, 5, 10, 30, 100, 300, 1000]


# ---- A4: race_rounds ------------------------------------------------------------------------

def test_a4_one_row_per_round(tmp_path):
    store = live_log.LiveStore(tmp_path / "x.db")
    g = RaceGame(0.0, {})
    g.handle({"type": "comment", "name": "A", "text": "Hà Nội"}, 1.0)
    g.handle({"type": "comment", "name": "B", "text": "Cà Mau"}, 1.0)
    t = 1.0
    while len(g.finished_rounds) < 2:
        t += 0.5
        g.tick(t)
        if g.phase == "BEN":
            for n in ("A", "B"):
                g.handle({"type": "like", "name": n, "count": 1}, t)
    store.save_race_rounds(7, g.take_rounds())
    rows = store.race_rounds(7)
    assert [r["round"] for r in rows] == [1, 2]
    assert rows[0]["winner"] in ("bac", "nam") and '"bac": 1' in rows[0]["members_json"]
    from xe_tet.server import report
    assert "Đua 3 Miền" in report._race_html(rows)


# ---- R15: tự đổi khi phòng vắng ---------------------------------------------------------------

def connected(hub, viewers):
    hub.bridge.status = {**hub.bridge.status, "state": "connected", "viewers": viewers}


def test_r15_auto_fallback_only_at_ben_and_not_when_locked(client):
    hub = app_module.hub
    hub.settings["mode"] = "race"
    hub.mode = "race"
    hub.engine = hub.new_game()
    connected(hub, 3)
    hub.engine.round.phase = "RACE"
    assert hub.auto_mode(0, [{"type": "race_round", "no": 2}]) is None  # 1 vòng vắng
    assert hub.auto_mode(0, [{"type": "race_round", "no": 3}]) is None  # 2 vòng nhưng đang đua: chờ về bến
    hub.engine.round.phase = "BEN"
    assert hub.auto_mode(0, []) == "classic"
    # vòng có đông người: đếm lại từ đầu
    hub.low_rounds = 0
    connected(hub, 50)
    hub.auto_mode(0, [{"type": "race_round", "no": 4}])
    assert hub.low_rounds == 0
    # anh chọn tay race → không tự đổi
    hub.mode_locked = True
    connected(hub, 1)
    for no in (5, 6, 7):
        assert hub.auto_mode(0, [{"type": "race_round", "no": no}]) is None
    # chưa nối TikTok (đang thử / giả lập): không tự đổi
    hub.mode_locked = False
    hub.low_rounds = 0
    hub.bridge.status = {**hub.bridge.status, "state": "idle", "viewers": 0}
    for no in (8, 9, 10):
        assert hub.auto_mode(0, [{"type": "race_round", "no": no}]) is None


def test_r15_auto_back_to_race_after_crowd(client):
    hub = app_module.hub
    asyncio.run(hub.set_mode("classic", auto=True))
    connected(hub, 40)
    hub.engine.phase = "BOARDING"
    assert hub.auto_mode(0.0, []) is None
    assert hub.auto_mode(100.0, []) is None
    assert hub.auto_mode(181.0, []) == "race"
    connected(hub, 5)
    assert hub.auto_mode(200.0, []) is None and hub.crowd_since is None
    hub.mode_auto = False  # anh chọn tay cổ điển: không tự đua
    connected(hub, 40)
    hub.auto_mode(300.0, [])
    assert hub.auto_mode(600.0, []) is None

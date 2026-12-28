"""PLAN-273 — bộ canh bất thường: báo đúng lúc, không lặp, không mất tin."""
from __future__ import annotations

import os

import pytest

from scripts import ops_alert as oa

T0 = 1_800_000_000.0
STEP = 300
BAD = {"unit:store-bot": "Bot AI Store đang ngừng (failed). Mở lại: systemctl restart store-bot"}


def _walk(runs, state=None):
    """Chạy liền nhiều lượt; mỗi lượt là (lỗi, phần không đo được). Trả các dòng báo của từng lượt."""
    state, out = state or {}, []
    for i, (problems, unmeasured) in enumerate(runs):
        lines, state = oa.decide(problems, unmeasured, {}, state, T0 + i * STEP)
        out.append(lines)
    return out, state


def test_quiet_when_healthy_and_blip_is_ignored():
    out, state = _walk([({}, set()), (BAD, set()), ({}, set()), (BAD, set()), ({}, set())])
    assert out == [[]] * 5 and state["items"] == {}


def test_alerts_once_on_second_sight_then_reports_recovery_once():
    out, state = _walk([(BAD, set())] * 4 + [({}, set())] * 3)
    assert [len(x) for x in out] == [0, 1, 0, 0, 0, 1, 0]
    assert out[1][0].startswith("🔴 Bot AI Store") and out[5][0].startswith("✅ Hết lỗi") and state["items"] == {}


def test_still_broken_is_reminded_after_a_day():
    _, state = _walk([(BAD, set())] * 2)
    state["last_run"] = T0 + oa.REMIND_SEC
    lines, state = oa.decide(BAD, set(), {}, state, T0 + STEP + oa.REMIND_SEC)
    assert len(lines) == 1 and "vẫn còn" in lines[0]
    assert oa.decide(BAD, set(), {}, state, T0 + 2 * STEP + oa.REMIND_SEC)[0] == []


def test_unmeasured_part_is_not_called_recovered():
    out, state = _walk([(BAD, set())] * 2 + [({}, {"unit"})] * 5)
    assert out[2:] == [[]] * 5 and state["items"]["unit:store-bot"]["alerted"]


def test_crash_is_reported_but_first_run_and_manual_restart_are_not():
    key = "pm2:Threads_Growth"
    lines, state = oa.decide({}, set(), {key: [4, 1]}, {}, T0)
    assert lines == []
    lines, state = oa.decide({}, set(), {key: [5, 1]}, state, T0 + STEP)
    assert len(lines) == 1 and "tự sập" in lines[0] and "(1 lần)" in lines[0]
    lines, state = oa.decide({}, set(), {key: [6, 0]}, state, T0 + 2 * STEP)  # chủ bot restart tay
    assert lines == []
    assert oa.decide({}, set(), {}, state, T0 + 3 * STEP)[1]["crashes"] == {key: 6}  # không đọc được thì giữ số cũ


def test_machine_sleep_is_reported():
    _, state = _walk([({}, set())])
    lines, _ = oa.decide({}, set(), {}, state, T0 + 3 * 3600)
    assert len(lines) == 1 and "3 giờ 0 phút" in lines[0]


def test_failed_send_is_kept_and_sent_next_time():
    state, sent = {"outbox": []}, []
    oa.deliver(["🔴 A <b>"], state, T0, lambda text: None)
    assert len(state["outbox"]) == 1
    oa.deliver([], state, T0 + STEP, lambda text: sent.append(text) or {"message_id": 1})
    assert state["outbox"] == [] and len(sent) == 1 and "A &lt;b&gt;" in sent[0]
    oa.deliver([], state, T0 + 2 * STEP, lambda text: pytest.fail("không có gì để gửi"))


def test_one_broken_check_does_not_silence_the_rest(monkeypatch):
    def boom():
        raise RuntimeError("hỏng")

    monkeypatch.setattr(oa, "CHECKS", {"disk": ("ổ đĩa", boom), "unit": ("dịch vụ", lambda: BAD)})
    monkeypatch.setattr(oa, "crash_counts", boom)
    problems, unmeasured, crashes = oa.measure()
    assert unmeasured == {"disk"} and crashes == {} and set(problems) == {"measure:disk", *BAD}


def test_ai_down_needs_repeated_failures_since_last_answer():
    fail = "2026-12-28 05:00:00 [ERROR] x: [AI FALLBACK ASYNC] All API tiers failed (primary=circuit_open)"
    good = "2026-12-28 05:00:01 [INFO] x: [AI FALLBACK ASYNC] gemini-3.1-flash-lite succeeded in 900ms"
    assert oa.ai_down([good] + [fail] * 5)
    assert not oa.ai_down([fail] * 9 + [good] + [fail] * 4)


@pytest.mark.parametrize("codes,all_down,want", [
    (["200", "504", "504", "504"], True, {"ai:muse", "ai:all"}), (["504", "504", "504", "200"], True, set()),
    (["504", "504"], False, set()), ([], True, {"ai:all"}),
])
def test_muse_and_total_outage(monkeypatch, codes, all_down, want):
    log = "\n".join(f'INFO: 127.0.0.1:1 - "POST /v1/chat/completions HTTP/1.1" {c} X' for c in codes)
    monkeypatch.setattr(oa, "_run", lambda *a: log)
    monkeypatch.setattr(oa, "_recent_app_log", lambda now: [])
    monkeypatch.setattr(oa, "ai_down", lambda lines: all_down)
    assert set(oa.check_ai()) == want


def test_old_or_missing_backup_is_flagged(tmp_path, monkeypatch):
    fresh, old = tmp_path / "new.gz", tmp_path / "old.sqlite"
    fresh.touch()
    old.touch()
    os.utime(old, (T0 - 40 * 3600,) * 2)
    os.utime(fresh, (T0 - 3600,) * 2)
    monkeypatch.setattr(oa, "BACKUPS", {"A": (tmp_path, "*.gz"), "B": (tmp_path, "*.sqlite"), "C": (tmp_path, "*.x")})
    assert set(oa.check_backup(T0)) == {"backup:B", "backup:C"}


def test_state_file_survives_damage(tmp_path):
    path = tmp_path / "s.json"
    assert oa.load_state(path) == {}
    oa.save_state(path, {"last_run": 1})
    assert oa.load_state(path) == {"last_run": 1}
    path.write_text("{hỏng")
    assert oa.load_state(path) == {}

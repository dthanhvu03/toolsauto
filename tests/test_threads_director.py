"""PLAN-279: Muse điều hành Threads_Growth — chọn bài theo lô, viết câu, từ khoá, xem lại buổi tối."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from toolsauto.features.threads.growth import director, worker
from toolsauto.features.threads.growth.config import ABVariant, GrowthLimits, TargetBot, WorkerConfig, variant_url
from toolsauto.features.threads.growth.runner import GrowthRunner
from toolsauto.features.threads.growth.scanner import ScannedPost
from toolsauto.features.threads.growth.storage import GrowthStorage

NOW = datetime(2026, 12, 31, 8, 0, tzinfo=timezone.utc)  # 15 giờ VN
CANVA = director.Offer(94, "slot-canva-pro-1-thang-bhf-94", "Slot Canva Pro 1 tháng", 12000, "suốt thời hạn gói")
ROLE = worker.AccountRole(enabled=True, bots=("cashbot", "ai_store"), max_per_day=16, max_per_hour=3, comment_replies=True)


def _post(code, text="có ai bán canva pro không ạ mình cần gấp", author=None, **kw):
    return ScannedPost(code, f"https://www.threads.com/@{author or code.lower()}/post/{code}", author or code.lower(), text,
                       kw.pop("keyword", "mua canva pro"), created_at=NOW - timedelta(hours=2), **kw)


@pytest.fixture(autouse=True)
def _catalog(monkeypatch, tmp_path):
    monkeypatch.setattr(director, "load_catalog", lambda: (CANVA,))
    monkeypatch.setattr(director, "STATE_FILE", tmp_path / "director.json")


@pytest.fixture
def muse(monkeypatch):
    """Muse giả: trả lần lượt các câu trong ``answers``; ``prompts`` giữ lời hỏi."""
    box = SimpleNamespace(answers=[], prompts=[])

    async def fake(prompt, *, purpose="generic"):
        box.prompts.append(prompt)
        answer = box.answers.pop(0) if box.answers else None
        return (answer if isinstance(answer, str) or answer is None else "```json\n" + json.dumps(answer) + "\n```"), {}

    monkeypatch.setattr(director.AIUseCases, "generate_text_async", staticmethod(fake))
    return box


def _raw(n=1, **kw):
    return {"n": n, "action": "reply", "topic": "none", "offer": "ai:94", "link": "web", "score": 80,
            "quote": "canva pro", "angle": "nói thẳng", "why": "đang hỏi mua", **kw}


def _select(posts, **kw):
    return asyncio.run(director.select(posts, bots=("cashbot", "ai_store"), now=NOW, slots_left=9, state={}, **kw))


def test_select_reads_ten_posts_in_one_call_and_keeps_unanswered_for_later(muse):
    muse.answers = [{"bai": [_raw(n) for n in range(1, 10)] + [_raw(1, action="skip"), {"n": "x"}, _raw(99)]}]
    picks = _select([_post(f"P{i}") for i in range(12)])
    assert len(muse.prompts) == 1 and len(picks) == 9 and "P9" not in picks
    assert picks["P0"].offer_id == 94 and picks["P0"].link == "web"
    assert "ai:94 | Slot Canva Pro 1 tháng | 12000đ" in muse.prompts[0]


@pytest.mark.parametrize("change,content", [
    ({"quote": "chữ không có trong bài"}, None), ({"offer": "ai:777"}, None), ({"offer": "ai:x"}, None),
    ({"topic": "illness"}, None), ({"topic": "lạ"}, None), ({}, "cần canva pro làm bảng kêu gọi viện phí cho bé"),
])
def test_select_turns_ungrounded_or_sensitive_choice_into_skip(muse, change, content):
    muse.answers = [{"bai": [_raw(**change)]}]
    pick = _select([_post("P1", content) if content else _post("P1")])["P1"]
    assert not pick.reply and pick.why


def test_select_respects_account_role_and_broken_output(muse):
    muse.answers = [{"bai": [_raw()]}, "không phải json", None]
    only_cash = asyncio.run(director.select([_post("P1")], bots=("cashbot",), now=NOW, slots_left=1, state={}))
    assert not only_cash["P1"].reply and "ai:94" not in muse.prompts[0]
    assert _select([_post("P2")]) == {} and _select([_post("P3")]) == {}


PICK = director.Pick(True, "ai:94", "web", 80, "canva pro", "nói thẳng", "đang hỏi mua")
URL = ("https://chondogiadung.id.vn/ai-store/slot-canva-pro-1-thang-bhf-94"
       "?utm_source=threads&utm_medium=social&utm_campaign=threads_ai_auto_anlinh")


def test_write_builds_link_in_code_and_retries_once_with_the_reason(muse):
    muse.answers = [{"reply": "bên shop có slot canva pro 1 tháng 9.000đ nha [LINK]"},
                    {"reply": "bên shop có slot canva pro 1 tháng 12.000đ, b xem ở [LINK]."}]
    text, reason = asyncio.run(director.write("cần canva pro", PICK, ABVariant.VARIANT_A, "anlinh", state={}))
    assert reason == "" and text == f"bên shop có slot canva pro 1 tháng 12.000đ, b xem ở {URL}"
    assert "giá đúng là 12000đ" in muse.prompts[1]


@pytest.mark.parametrize("reply", [
    "vào https://evil.example mua nha", "vào [LINK] với [LINK]", "không có chỗ link gì cả nha bạn ơi",
    "mình mua rồi xài ngon lắm [LINK]", "giảm giá 50% nhanh tay [LINK]", "hỏi @shop nha [LINK]", "xem shop.vn [LINK]",
    "bảo hành 1 năm luôn nha [LINK]",
])
def test_write_drops_unsafe_copy(muse, reply):
    muse.answers = [{"reply": reply}, {"reply": reply}]
    text, reason = asyncio.run(director.write("cần canva pro", PICK, ABVariant.VARIANT_A, "anlinh", state={}))
    assert text == "" and reason and len(muse.prompts) == 2


def test_warranty_only_as_listed():
    offers = {94: CANVA}
    assert director.check_reply("canva pro 1 tháng, bảo hành suốt thời hạn gói nha", "ai:94", "", offers) == ""
    assert director.check_reply("canva pro 1 tháng, bảo hành 2 năm nha", "ai:94", "", offers)


def test_bot_is_not_mentioned_without_a_link():
    link = variant_url(TargetBot.CASHBOT, ABVariant.VARIANT_A, "anlinh")
    assert "không có link" in director.check_reply("dán link vào bot xem hoàn trước nha", "cashbot", "", {})
    assert director.check_reply(f"dán link món vào {link} xem hoàn dự kiến nha", "cashbot", link, {}) == ""


def test_queued_row_is_rechecked_against_live_price_and_account(monkeypatch):
    text = f"slot canva pro 12.000đ nha {URL}"
    row = {"content": "cần canva pro", "suggested_reply": text,
           "ai_analysis": director.pack(PICK, "cần canva pro", "anlinh", ABVariant.VARIANT_A)}
    assert director.is_muse(row) and director.queued_ok(row, "anlinh")
    assert not director.queued_ok(row, "us28qt")
    assert not director.queued_ok({**row, "content": "bài đã sửa"}, "anlinh")
    assert not director.queued_ok({**row, "ai_analysis": director.MARKER + "{hỏng"}, "anlinh")
    monkeypatch.setattr(director, "load_catalog", lambda: (director.Offer(94, CANVA.slug, CANVA.name, 15000),))
    assert not director.queued_ok(row, "anlinh"), "giá đã đổi"
    monkeypatch.setattr(director, "load_catalog", lambda: ())
    assert not director.queued_ok(row, "anlinh"), "hết hàng"


# ── worker ────────────────────────────────────────────────────

@pytest.fixture
def make(tmp_path, monkeypatch):
    storage = GrowthStorage(db_path=tmp_path / "growth.sqlite")
    runner = GrowthRunner(storage=storage, limits=lambda: GrowthLimits(min_delay_sec=0, max_delay_sec=0))

    async def clean(content):
        return ""

    monkeypatch.setattr(worker.comment_topic, "blocked_topic", clean)
    monkeypatch.setattr(worker, "poke_watchdog", lambda: None)
    monkeypatch.setattr(worker.conversions, "report", lambda: {"total": 5, "last_24h": 1, "by_channel": {}})

    def build(run_mode):
        sent = []
        notifier = SimpleNamespace(send=lambda text, buttons=None: sent.append(text) or True,
                                   director_text=worker.notify.director_text)
        w = worker.GrowthWorker(runner=runner, notifier=notifier, sleep=lambda s: None, now=lambda: NOW)
        w.director_mode = run_mode
        return w, storage, sent
    return build


def test_shadow_writes_but_never_queues_and_old_flow_still_runs(make, muse, monkeypatch):
    w, storage, _ = make("shadow")
    seen = []

    async def old_flow(post, bot, auto_post_min=None):
        seen.append(post.thread_id)
        return None, None, ""

    monkeypatch.setattr(w.runner, "ingest_contextual_post", old_flow)
    muse.answers = [{"bai": [_raw(1), _raw(2, action="skip")]}, {"reply": "slot canva pro 12.000đ nha [LINK]"}]
    report = worker.CycleReport()
    w.ingest([(_post("A1"), TargetBot.AI_STORE), (_post("A2"), TargetBot.AI_STORE)], WorkerConfig(), report, "anlinh", ROLE)
    w.direct_write(WorkerConfig(), report, "anlinh", ROLE)
    assert seen == ["A1", "A2"] and storage.list_posts() == []
    assert w.picks.written_since("anlinh", NOW - timedelta(hours=1)) == 1


def test_shadow_failure_never_stops_the_old_flow(make, monkeypatch):
    w, _, _ = make("shadow")
    seen = []

    async def old_flow(post, bot, auto_post_min=None):
        seen.append(post.thread_id)
        return None, None, ""

    async def boom(*a, **k):
        raise RuntimeError("Muse hỏng")

    monkeypatch.setattr(w.runner, "ingest_contextual_post", old_flow)
    monkeypatch.setattr(director, "select", boom)
    report = worker.CycleReport()
    w.ingest([(_post("A1"), TargetBot.AI_STORE)], WorkerConfig(), report, "anlinh", ROLE)
    assert seen == ["A1"] and report.errors


def test_live_queues_muse_reply_and_leaves_old_rows_alone(make, muse, monkeypatch):
    w, storage, _ = make("live")

    async def old_flow(*a, **k):
        raise AssertionError("live không chạy luồng cũ")

    monkeypatch.setattr(w.runner, "ingest_contextual_post", old_flow)
    old = storage.save_post("OLD", "https://www.threads.com/@x/post/OLD", "x", "mua áo Shopee có mã nào không", TargetBot.CASHBOT,
                            ABVariant.VARIANT_A, "dán link vào bot xem số hoàn dự kiến nha", status="approved")
    muse.answers = [{"bai": [_raw(1)]}, {"reply": "slot canva pro 12.000đ nha [LINK]"}]
    report = worker.CycleReport()
    w.ingest([(_post("A1"), TargetBot.AI_STORE)], WorkerConfig(), report, "anlinh", ROLE)
    assert not w._fresh(_post("A1"), WorkerConfig()), "bài Muse đã đọc không đọc lại"
    w.direct_write(WorkerConfig(), report, "anlinh", ROLE)
    queue = w._eligible_queue("anlinh", ROLE, report)
    assert [p["thread_id"] for p in queue] == ["A1"] and queue[0]["suggested_reply"].endswith(URL)
    assert w._eligible_queue("anlinh", ROLE, report, kind="comment") == []
    assert storage.get_post_by_id(old)["status"] == "approved"
    assert w._write_slots("anlinh", ROLE) == 15


def test_no_quota_means_no_writing_calls(make, muse):
    w, _, _ = make("live")
    w.picks.add(_post("A1"), PICK, "anlinh", "live", NOW)
    w.direct_write(WorkerConfig(), worker.CycleReport(), "anlinh", worker.AccountRole(enabled=True, max_per_day=0))
    assert muse.prompts == [] and len(w.picks.waiting("anlinh", "live", NOW - timedelta(days=1), 5)) == 1


def test_sensitive_or_unchecked_topic_is_not_written(make, muse, monkeypatch):
    w, _, _ = make("shadow")
    w.picks.add(_post("A1"), PICK, "anlinh", "shadow", NOW)
    results = [None, "hardship"]

    async def topic(content):
        return results.pop(0)

    monkeypatch.setattr(worker.comment_topic, "blocked_topic", topic)
    for left in (1, 0):
        w.direct_write(WorkerConfig(), worker.CycleReport(), "anlinh", ROLE)
        assert len(w.picks.waiting("anlinh", "shadow", NOW - timedelta(days=1), 5)) == left
    assert muse.prompts == []


def test_evening_review_once_a_day_changes_keywords_and_reports(make, muse):
    w, _, sent = make("shadow")
    w.evening_review()
    assert sent == [] and muse.prompts == [], "chưa tới 21 giờ"
    w.now = lambda: NOW.replace(hour=14, minute=5)
    w.picks.add(_post("A1"), PICK, "anlinh", "shadow", NOW)
    w.picks.finish("A1", "written", NOW, reply="câu <thử>")
    w.evening_review()
    assert sent == [] and director.load_state() == {}, "Muse chưa trả lời thì chờ vòng sau"
    words = [{"q": f"từ khoá {i}", "tab": "top" if i == 0 else "new"} for i in range(8)]
    muse.answers = [{"keywords": words + [{"q": "từ khoá 1"}, {"q": "https://x.vn"}], "lessons": ["nói ngắn"], "summary": "Còn ít số."}]
    w.evening_review()
    w.evening_review()
    assert len(sent) == 1 and "chưa đăng" in sent[0] and "câu &lt;thử&gt;" in sent[0] and "từ khoá 7" in sent[0]
    assert director.planned_searches(0, 3) == [("từ khoá 0", True), ("từ khoá 1", False), ("từ khoá 2", False)]
    assert len(director.planned_searches(5, 20)) == 8


def test_evening_review_reports_numbers_when_muse_stays_silent(make, muse):
    w, _, sent = make("live")
    w.now = lambda: NOW.replace(hour=16, minute=10)  # 23:10 VN
    director.save_state({"keywords": [{"q": "giữ nguyên", "top": False}]})
    w.evening_review()
    assert len(sent) == 1 and "từ khoá cũ" in sent[0]
    assert director.planned_searches(0, 5) == [("giữ nguyên", False)]


def test_mode_defaults_off_and_rejects_unknown(monkeypatch):
    for value, expected in ((None, "off"), ("LIVE ", "live"), ("bậy", "off")):
        monkeypatch.setattr(director.settings, "get", lambda key, v=value: v)
        assert director.mode() == expected


def test_followup_facts_follow_the_offered_item():
    row = {"content": "x", "ai_analysis": director.pack(PICK, "x", "anlinh", ABVariant.VARIANT_A)}
    offer, facts = director.followup_facts(row)
    assert offer == "ai:94" and "12000đ" in facts and "Zalo" in facts
    assert director.followup_facts({"ai_analysis": "AI [A]"}) == ("", "")
    assert director.followup_ok(offer, "còn nha, 12.000đ", "") and not director.followup_ok(offer, "10.000đ nha bạn", "")
    assert director.link_url("cashbot", "telegram", ABVariant.VARIANT_A, "anlinh", {}) == variant_url(
        TargetBot.CASHBOT, ABVariant.VARIANT_A, "anlinh")

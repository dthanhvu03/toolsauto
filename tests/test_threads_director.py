"""PLAN-279: Muse điều hành Threads_Growth — chọn bài theo lô, viết câu, từ khoá, xem lại buổi tối."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from toolsauto.features.threads.growth import browser as growth_browser
from toolsauto.features.threads.growth import content, director
from toolsauto.features.threads.growth.config import ABVariant, GrowthLimits, TargetBot, WorkerConfig, variant_url
from toolsauto.features.threads.growth.runner import GrowthRunner
from toolsauto.features.threads.growth.scanner import ScannedPost
from toolsauto.features.threads.growth.storage import GrowthStorage
from tests.parts import Parts

worker = Parts("toolsauto.features.threads.growth.worker", "toolsauto.features.threads.growth.cycle")

NOW = datetime(2026, 12, 31, 8, 0, tzinfo=timezone.utc)  # 15 giờ VN
LOAD_CATALOG = director.load_catalog
CANVA = director.Offer(94, "slot-canva-pro-1-thang-bhf-94", "Slot Canva Pro 1 tháng", 12000, "suốt thời hạn gói")
ROLE = worker.AccountRole(enabled=True, bots=("cashbot", "ai_store"), max_per_day=16, max_per_hour=3, comment_replies=True)


def _post(code, text="có ai bán canva pro không ạ mình cần gấp", author=None, **kw):
    return ScannedPost(code, f"https://www.threads.com/@{author or code.lower()}/post/{code}", author or code.lower(), text,
                       kw.pop("keyword", "slot canva"), created_at=NOW - timedelta(hours=2), **kw)


@pytest.fixture(autouse=True)
def _catalog(monkeypatch, tmp_path):
    monkeypatch.setattr(director, "load_catalog", lambda: (CANVA,))
    monkeypatch.setattr(director, "STATE_FILE", tmp_path / "director.json")
    monkeypatch.setattr(director, "public_links", lambda: True)


@pytest.fixture
def muse(monkeypatch):
    """Muse giả: trả lần lượt các câu trong ``answers``; ``prompts`` giữ lời hỏi."""
    box = SimpleNamespace(answers=[], prompts=[], checks=[], unsupported=[])

    async def fake(prompt, *, purpose="generic"):
        if prompt.startswith("SOÁT CÂU"):
            box.checks.append(prompt)
            found = box.unsupported.pop(0) if box.unsupported else []
            return (None if found is None else json.dumps({"khong_can_cu": found})), {}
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
    muse.answers = [{"reply": "bên shop có slot canva pro 1 tháng 12.000đ nha [LINK]"},
                    {"reply": "bên shop có slot canva pro 1 tháng, b xem ở [LINK]."}]
    text, reason = asyncio.run(director.write("cần canva pro", PICK, ABVariant.VARIANT_A, "anlinh", state={}))
    assert reason == "" and text == f"bên shop có slot canva pro 1 tháng, b xem ở {URL}"
    assert "không nêu giá công khai" in muse.prompts[1] and "12000" not in muse.prompts[0]


@pytest.mark.parametrize("reply", [
    "vào https://evil.example mua nha", "vào [LINK] với [LINK]", "không có chỗ link gì cả nha bạn ơi",
    "mình mua rồi xài ngon lắm [LINK]", "giảm giá 50% nhanh tay [LINK]", "hỏi @shop nha [LINK]", "xem shop.vn [LINK]",
    "bảo hành 1 năm luôn nha [LINK]",
])
def test_write_drops_unsafe_copy(muse, reply):
    muse.answers = [{"reply": reply}] * director.WRITE_TRIES
    text, reason = asyncio.run(director.write("cần canva pro", PICK, ABVariant.VARIANT_A, "anlinh", state={}))
    assert text == "" and reason and len(muse.prompts) == director.WRITE_TRIES


TIP = director.Pick(True, "none", "none", 70, "voucher", "góp ý", "than hết mã")


def _tip(content="ví voucher trống trơn", **kw):
    return asyncio.run(director.write(content, TIP, ABVariant.VARIANT_A, "anlinh", state={}, **kw))


def test_write_drops_facts_nobody_gave(muse):
    muse.answers = [{"reply": "bạn canh 0h, 12h, 21h xem, nhiều mã lắm"}, {"reply": "freeship không còn tự áp nữa đâu á"},
                    {"reply": "trống trơn nhìn tức ghê, thử mở lại ví xem sao"}]
    muse.unsupported = [["freeship không còn tự áp"], []]
    text, reason = _tip()
    assert reason == "" and text.startswith("trống trơn")
    assert len(muse.checks) == 2, "câu nêu giờ bị chặn bằng code, không tốn lượt soát"
    assert "nêu giờ cụ thể" in muse.prompts[1] and "freeship không còn tự áp" in muse.prompts[2]


def test_hour_from_the_post_itself_is_fine(muse):
    muse.answers = [{"reply": "21h mới bắt đầu thì còn kịp chán á"}]
    assert _tip("sale 21h tối nay có ai canh không")[1] == ""


def test_unchecked_reply_waits_instead_of_going_out(muse):
    muse.answers, muse.unsupported = [{"reply": "trống trơn nhìn tức ghê á"}], [None]
    assert _tip() == ("", "Muse không trả lời")


@pytest.mark.parametrize("text, reason", [
    ("váy suông dễ mặc hơn đó, ngân sách tầm bao nhiêu nè?", "ngân sách"),
    ("Bà thích style tối giản thì set linen nha", "mở đầu"),
    ("hộp cứng nhìn sang hơn, rồi dán link vào bot xem hoàn dự kiến nha", "lặp nguyên cụm"),
    ("m55 thì chọn dáng chữ A trên gối cho gọn", ""),
])
def test_reply_must_differ_from_the_recent_ones(text, reason):
    recent = ["Bà thích style nào, ngân sách khoảng nhiêu? Ưng món nào thì dán link vào bot xem hoàn dự kiến trước"]
    got = director.repeats(text, recent)
    assert reason in got and bool(got) == bool(reason)


def test_recent_replies_reach_the_prompt(muse):
    muse.answers = [{"reply": "trống trơn nhìn tức ghê á"}]
    assert _tip(recent=["Ừ xót ví thật https://t.me/x?start=1"])[1] == ""
    assert "Ừ xót ví thật [link]" in muse.prompts[0]


def test_warranty_only_as_listed():
    offers = {94: CANVA}
    assert director.check_reply("canva pro 1 tháng, bảo hành suốt thời hạn gói nha", "ai:94", "", offers) == ""
    assert director.check_reply("canva pro 1 tháng, bảo hành 2 năm nha", "ai:94", "", offers)


def test_bot_is_not_mentioned_without_a_link():
    link = variant_url(TargetBot.CASHBOT, ABVariant.VARIANT_A, "anlinh")
    assert "không có link" in director.check_reply("dán link vào bot xem hoàn trước nha", "cashbot", "", {})
    assert director.check_reply(f"dán link món vào {link} xem hoàn dự kiến nha", "cashbot", link, {}) == ""


def test_queued_row_is_rechecked_against_the_catalog_and_account(monkeypatch):
    text = f"slot canva pro nha {URL}"
    row = {"content": "cần canva pro", "suggested_reply": text,
           "ai_analysis": director.pack(PICK, "cần canva pro", "anlinh", ABVariant.VARIANT_A)}
    assert director.is_muse(row) and director.queued_ok(row, "anlinh")
    assert not director.queued_ok(row, "us28qt")
    assert not director.queued_ok({**row, "content": "bài đã sửa"}, "anlinh")
    assert not director.queued_ok({**row, "ai_analysis": director.MARKER + "{hỏng"}, "anlinh")
    assert not director.queued_ok({**row, "suggested_reply": f"slot canva pro 12.000đ nha {URL}"}, "anlinh"), "nêu giá"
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
    monkeypatch.setattr(worker, "poke_watchdog", lambda *_a: None)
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
    muse.answers = [{"bai": [_raw(1), _raw(2, action="skip")]}, {"reply": "slot canva pro nha [LINK]"}]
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
    muse.answers = [{"bai": [_raw(1)]}, {"reply": "slot canva pro nha [LINK]"}]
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
    assert offer == "ai:94" and "12000" not in facts and "nhắn riêng" in facts and "Zalo" in facts
    assert director.followup_facts({"ai_analysis": "AI [A]"}) == ("", "")
    assert director.followup_ok(offer, "còn nha, b nhắn riêng mình gửi giá", "") and not director.followup_ok(offer, "12.000đ nha bạn", "")
    assert director.link_url("cashbot", "telegram", ABVariant.VARIANT_A, "anlinh", {}) == variant_url(
        TargetBot.CASHBOT, ABVariant.VARIANT_A, "anlinh")


def test_weak_phrases_become_buyer_phrases_only_with_muse(make, monkeypatch):
    jobs = [(TargetBot.CASHBOT, "xin mã freeship", False), (TargetBot.AI_STORE, "capcut báo pro khi xuất", False),
            (TargetBot.AI_STORE, "muse ai", False)]
    monkeypatch.setattr(worker, "plan_searches", lambda *a, **k: list(jobs))
    monkeypatch.setattr(worker, "account_for_profile", lambda path: "anlinh")

    class Browser:
        def __init__(self, log): self.log = log
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def search_recent(self, kw, **options):
            assert ("usable" in options) == (kw in director.SEED_QUERIES)
            self.log.append(kw)
            return []

    for run_mode, expected in (("off", [q for _b, q, _t in jobs]),
                               ("shadow", ["xin mã freeship", *director.SEED_QUERIES[:2]])):
        w, _storage, _sent = make(run_mode)
        log = []
        w.browser_factory = lambda _path, log=log: Browser(log)
        monkeypatch.setattr(w, "_collect_hot_feed", lambda *a, **k: None)
        w.scan("profile", WorkerConfig(), worker.CycleReport())
        assert log == expected


def test_old_rules_do_not_read_posts_found_for_muse(make, muse, monkeypatch):
    w, _storage, _sent = make("shadow")
    seen = []

    async def old_flow(post, bot, auto_post_min=None):
        seen.append(post.thread_id)
        return None, None, ""

    monkeypatch.setattr(w.runner, "ingest_contextual_post", old_flow)
    muse.answers = [{"bai": [_raw(1, action="skip"), _raw(2, action="skip")]}]
    w.ingest([(_post("A1"), TargetBot.AI_STORE), (_post("A2", keyword=director.SEED_QUERIES[0]), TargetBot.AI_STORE)],
             WorkerConfig(), worker.CycleReport(), "anlinh", ROLE)
    assert seen == ["A1"] and w.picks.seen("A2")


def test_scan_can_say_why_a_post_was_skipped(make):
    w, storage, _sent = make("shadow")
    cfg = WorkerConfig(max_post_age_hours=48, vietnamese_only=True)
    old = ScannedPost("OLD", "https://www.threads.com/@a/post/OLD", "a", "có ai bán canva pro không ạ", "slot canva",
                      created_at=NOW - timedelta(hours=49))
    assert w._skip_reason(old, cfg) == "quá cũ"
    assert w._skip_reason(_post("EN", text="anyone selling canva pro here"), cfg) == "không phải tiếng Việt"
    assert w._skip_reason(_post("OK"), cfg) == "" and w._fresh(_post("OK"), cfg) and not w._fresh(old, cfg)


def test_search_scrolls_until_enough_usable_posts(monkeypatch):
    pages = [[_post(f"R{i}", is_reply=True) for i in range(10)], [_post(f"P{i}") for i in range(3)], [_post("LATE")]]
    seen = {"n": 0}
    page = SimpleNamespace(goto=lambda *a, **k: None, mouse=SimpleNamespace(wheel=lambda *a: seen.update(n=seen["n"] + 1)))
    browser = object.__new__(growth_browser.GrowthBrowser)
    browser._payloads = []
    monkeypatch.setattr(growth_browser.GrowthBrowser, "page", page)
    for name, value in (("_pause", lambda *a: None), ("_check_session", lambda: None), ("own_handle", lambda: "me"),
                        ("_embedded_payloads", lambda **k: [seen["n"]])):
        monkeypatch.setattr(browser, name, value, raising=False)
    monkeypatch.setattr(growth_browser, "posts_from_payload", lambda n, _kw: pages[min(n, 2)])
    assert len(browser.search_recent("mua canva pro", limit=10)) == 10 and seen["n"] == 0
    got = browser.search_recent("mua canva pro", limit=3, usable=lambda p: not p.is_reply)
    assert seen["n"] == 1 and len(got) == 13


def test_ai_searches_only_keep_posts_naming_an_ai_product(make):
    w, _storage, _sent = make("shadow")
    job = _post("JOB", text="tuyển bạn mở tài khoản ngân hàng, thưởng nóng nha")
    assert w._skip_reason(job, WorkerConfig(), director.SEED_QUERIES[0]) == "không nhắc món AI"
    assert w._skip_reason(job, WorkerConfig(), "xin mã freeship") == ""
    assert w._skip_reason(_post("BUY"), WorkerConfig(), director.SEED_QUERIES[0]) == ""


def test_each_search_has_a_short_watchdog_and_rounds_continue_after_restart(make, monkeypatch):
    w, _storage, _sent = make("off")
    w.first_round = 7
    alarms, turns = [], []

    class Browser:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def search_recent(self, *_a, **_k):
            assert alarms[-1] == worker.SEARCH_WATCHDOG_SEC
            return []

    monkeypatch.setattr(worker, "poke_watchdog", lambda s=worker.WATCHDOG_SEC: alarms.append(s))
    monkeypatch.setattr(worker, "plan_searches",
                        lambda *a, turn, **k: turns.append(turn) or [(TargetBot.CASHBOT, "xin mã freeship", False)])
    monkeypatch.setattr(worker, "account_for_profile", lambda path: "anlinh")
    monkeypatch.setattr(w, "_collect_hot_feed", lambda *a, **k: None)
    w.browser_factory = lambda _path: Browser()
    for _ in range(2):
        w.scan("profile", WorkerConfig(), worker.CycleReport())
    assert turns == [7, 8] and alarms[-1] == worker.WATCHDOG_SEC


def test_ask_first_items_are_offered_but_never_promised_in_stock(monkeypatch):
    items = [{"id": 37, "slug": "claude-pro-37", "name": "Claude Pro 1 tháng", "price": 470000, "state": "ask", "warranty": "15 ngày"},
             {"id": 38, "slug": "het-38", "name": "Hết hàng", "price": 1000, "state": "out"}]
    monkeypatch.setattr(director, "_fetch_catalog", lambda: {"groups": [{"items": items}]})
    monkeypatch.setattr(director, "_catalog", (0.0, ()))
    offers = LOAD_CATALOG()
    assert [(o.id, o.ask) for o in offers] == [(37, True)] and "hỏi trước xem còn không" in director._catalog_lines(offers)
    by_id = {37: offers[0]}
    assert "hỏi shop trước" in director.check_reply("bên mình có sẵn claude pro nha", "ai:37", "", by_id)
    assert director.check_reply("claude pro 1 tháng, nhắn shop hỏi trước xem còn không nha", "ai:37", "", by_id) == ""


def test_first_reply_has_no_link_unless_switched_on(muse, monkeypatch):
    monkeypatch.setattr(director, "public_links", lambda: False)
    muse.answers = [{"bai": [_raw(1)]}, {"reply": "bên mình có slot canva pro, cần thì đáp lại đây mình gửi chỗ xem nha"},
                    {"reply": "shop có slot canva pro á, thích thì nhắn tin riêng để mình đưa chỗ xem nha"}]
    pick = _select([_post("P1")])["P1"]
    assert pick.reply and pick.offer == "ai:94" and pick.link == "none" and "Threads gỡ" in muse.prompts[0]
    text, reason = asyncio.run(director.write("cần canva pro", pick, ABVariant.VARIANT_A, "anlinh", state={}))
    assert reason == "" and "http" not in text and "nhắn tin riêng" in text
    assert any("Câu trước bị trả lại: link không gửi được ở bình luận" in p for p in muse.prompts)


@pytest.mark.parametrize("text, ok", [
    ("Có mẫu rồi thì nhắn lại đây, mình hướng dẫn cách xem hoàn dự kiến", False),
    ("Tìm được chiếc hợp gu thì cứ để lại bình luận, mình gửi chỗ xem", False),
    ("cần chỗ đó cứ thả dấu chấm ở đây mình gửi ngay", False),
    ("Bên mình có Claude Pro 470k, bạn nhớ hỏi trước xem còn không nhé", False),
    ("Ưng mẫu nào thì nhắn riêng cho mình, mình gửi chỗ xem hoàn dự kiến nha", True),
    ("Chốt được mẫu thì ib mình, mình chỉ chỗ xem khoản hoàn ước tính", True),
])
def test_invites_go_to_private_messages(text, ok):
    assert (director.wrong_place(text) == "") is ok
    if ok:
        assert director.check_reply(text, "cashbot", "", {}) == ""


def test_no_daily_cap_uses_a_score_floor(muse):
    muse.answers = [{"bai": []}]
    asyncio.run(director.select([_post("P1")], bots=("ai_store",), now=NOW, slots_left=director.UNLIMITED, state={}))
    assert "Không giới hạn số câu" in muse.prompts[0] and "60 điểm" in muse.prompts[0]


def test_low_scores_wait_forever_below_the_floor(tmp_path):
    store = director.PickStore(tmp_path / "p.sqlite")
    for code, score in (("LOW", 59), ("OK", 60)):
        store.add(_post(code), director.Pick(True, "none", "none", score), "anlinh", "live", NOW)
    assert [r["thread_id"] for r in store.waiting("anlinh", "live", NOW - timedelta(days=1), 5, director.MIN_SCORE)] == ["OK"]


def test_followup_sends_people_to_private_messages_instead_of_a_link(monkeypatch):
    asked = []

    async def ai(prompt, **_kw):
        asked.append(prompt)
        return "b nhắn riêng mình gửi nha https://chondogiadung.id.vn/ai-store"

    monkeypatch.setattr(content, "_ai", ai)
    verdict, text = asyncio.run(content.write_followup(TargetBot.AI_STORE, "có canva nha", "ok", public_link=False))
    assert verdict == "answer" and text == "b nhắn riêng mình gửi nha"
    assert "KHÔNG đưa link" in asked[0] and "Cần link thì đưa" not in asked[0]


def test_fresh_replies_are_rechecked_sooner(make):
    _w, storage, _sent = make("live")
    for code, hours in (("NEW", 1), ("OLD", 20)):
        pid = storage.save_post(thread_id=code, post_url=f"https://www.threads.com/@a/post/{code}", author=code, content="x",
                                target_bot=TargetBot.AI_STORE, variant=ABVariant.VARIANT_A, suggested_reply="y",
                                relevance_score=80, ai_analysis="", status="approved")
        with storage._connection() as conn:
            conn.execute("UPDATE growth_posts SET status='posted', reply_url='u', account='anlinh', posted_at=?, followup_checked_at=?"
                         " WHERE id=?", ((NOW - timedelta(hours=hours)).isoformat(), (NOW - timedelta(minutes=40)).isoformat(), pid))
    args = (NOW - timedelta(hours=48), NOW - timedelta(hours=3), 6)
    assert storage.followup_targets(*args, account="anlinh") == []
    fresh = (NOW - timedelta(hours=6), NOW - timedelta(minutes=30))
    assert [r["thread_id"] for r in storage.followup_targets(*args, account="anlinh", fresh=fresh)] == ["NEW"]


def test_measured_dead_phrases_give_their_turn_to_buyer_phrases():
    assert {"capcut pro 7 ngày", "gemini 6 tháng", "tài khoản capcut", "sale 12.12"} <= director.WEAK_QUERIES
    assert not director.WEAK_QUERIES & {*director.SEED_QUERIES, "mua capcut pro", "có nên mua shopee"}


@pytest.mark.parametrize("text, found", [
    ("Claude Pro chính chủ 1 tháng 470k", True), ("gói Team 30 ngày, giá 51.000đ", True), ("có 51 ngàn à", True),
    ("chỉ 1tr2 thôi", True), ("gói đó giá 470 nha bạn", True), ("Claude Pro 1 tháng, bảo hành 15 ngày, nhắn riêng mình gửi giá nha", False),
    ("Veo3 45K credits dùng 30 ngày", False), ("Muse AI 1 tỷ token", False),
])
def test_shop_prices_never_go_public(text, found):
    from toolsauto.features.threads.growth import acquisition
    assert acquisition.states_price(text) is found
    assert not (found and acquisition.qualify_reply_copy(TargetBot.AI_STORE, text).eligible)
    assert ("giá công khai" in director.check_reply(text, "ai:94", "", {94: CANVA})) is found


def test_followup_that_states_a_price_is_rewritten(monkeypatch):
    asked, answers = [], ["12.000đ nha b", "b nhắn riêng mình gửi giá nha"]

    async def ai(prompt, **_kw):
        asked.append(prompt)
        return answers.pop(0)

    monkeypatch.setattr(content, "_ai", ai)
    verdict, text = asyncio.run(content.write_followup(TargetBot.AI_STORE, "có canva nha", "bao nhiêu á", public_link=False))
    assert (verdict, text) == ("answer", "b nhắn riêng mình gửi giá nha") and "Câu vừa rồi nêu giá" in asked[1]

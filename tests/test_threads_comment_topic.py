"""PLAN-272 — bot không comment vào bài nhạy cảm, cả bài mới lẫn bài đang chờ gửi."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from tests.test_customer_agent_runtime import setup  # noqa: F401 — fixture
from tests.test_plan271_media_threads import _comment, _post, growth  # noqa: F401 — fixture
from toolsauto.features.threads.growth import comment_topic, contextual
from toolsauto.features.threads.growth.config import TargetBot
from toolsauto.features.threads.growth.evaluator import GrowthEvaluator
from toolsauto.features.threads.growth.runner import GrowthRunner
from toolsauto.features.threads.growth.scanner import ScannedPost
from toolsauto.features.threads.growth.storage import GrowthStorage

OLD_STYLE = "comment_style:ask_permission · no_link · test"
REPLY = "Clip này xem cuốn thật. Cho mình xin phép quảng cáo một câu được không, không tiện thì thôi nha"


@pytest.fixture
def ai(monkeypatch):
    """AI giả: ``ai.answer`` là câu trả lời, hoặc lỗi để ném ra."""
    class Fake:
        answer = '{"topic":"none"}'
        calls = 0

    async def generate(_prompt, **_kwargs):
        Fake.calls += 1
        if isinstance(Fake.answer, Exception):
            raise Fake.answer
        return Fake.answer, {}

    monkeypatch.setattr(comment_topic.AIUseCases, "generate_text_async", generate)
    return Fake


def _topic(text):
    return asyncio.run(comment_topic.blocked_topic(text))


@pytest.mark.parametrize("text,topic", [
    ("Cần tiền gấp đóng VIỆN PHÍ cho bà ạ", "illness"),
    ("20 tuổi mồ côi mẹ, làm đủ nghề", "mourning"),
    ("lên bài cảm ơn đảng và nhà nước", "politics"),
])
def test_clear_phrase_is_blocked_without_ai(ai, text, topic):
    assert _topic(text) == topic and ai.calls == 0


def test_everyday_words_still_go_to_ai(ai):
    for text in ("cười chết mất, xem mà đau ví", "bài đạo hàm này khó quá", "Cái tủ lạnh hết chỗ gắn rồi"):
        assert _topic(text) == ""
    assert ai.calls == 3


@pytest.mark.parametrize("answer,want", [
    ('{"topic":"family"}', "family"), ('```json\n{"topic":"uncertain"}\n```', "uncertain"),
    ("bài này ổn", None), ('{"topic":"khác"}', None), ('{"topic":["none"]}', None), ("{hỏng}", None), (None, None),
    (RuntimeError("AI tịt"), None),
])
def test_only_a_valid_none_lets_a_comment_through(ai, answer, want):
    ai.answer = answer
    assert _topic("Bài nào đó") == want


def _queued(store, code):
    pid = _comment(store, code)
    with store._connection() as conn:
        conn.execute("UPDATE growth_posts SET ai_analysis = ? WHERE id = ?", (OLD_STYLE, pid))
    return pid


def test_queued_sensitive_comment_is_rejected_before_browser(growth, ai):  # noqa: F811
    w, store, browser = growth
    pid = _queued(store, "OLD")
    ai.answer = '{"topic":"politics"}'
    _post(w)
    row = store.get_post_by_id(pid)
    assert browser.sent == [] and row["status"] == "rejected" and "chính trị" in row["error_message"]


def test_queued_comment_waits_when_ai_fails_then_goes_when_cleared(growth, ai):  # noqa: F811
    w, store, browser = growth
    pid = _queued(store, "OLD")
    ai.answer = RuntimeError("AI tịt")
    _post(w)
    assert browser.sent == [] and store.get_post_by_id(pid)["status"] == "approved"
    ai.answer = '{"topic":"none"}'
    _post(w)
    assert len(browser.sent) == 1 and store.get_post_by_id(pid)["status"] == "posted"


def test_queue_checks_are_bounded_per_pass(growth, ai):  # noqa: F811
    w, store, _ = growth
    for i in range(6):
        _queued(store, f"Q{i}")
    ai.answer = RuntimeError("AI tịt")
    _post(w)
    assert ai.calls == 3


def _ingest(tmp_path, monkeypatch, *, accepted=False):
    store = GrowthStorage(tmp_path / "g.sqlite")
    decision = contextual.ContextDecision(
        "buyer" if accepted else "uncertain", TargetBot.AI_STORE, None, False, "x", (), (), "x", "x", 90)

    async def analyze(*_args, **_kwargs):
        return decision, ""

    drafted = []

    async def reply(*_args, comment_style=None, **_kwargs):
        drafted.append(comment_style)
        return REPLY, OLD_STYLE

    monkeypatch.setattr(contextual, "analyze_post", analyze)
    monkeypatch.setattr(GrowthEvaluator, "generate_reply", reply)
    post = ScannedPost(
        thread_id="T", post_url="https://www.threads.com/@a/post/T", author="a", content="Hôm nay mình kể chuyện này",
        created_at=datetime.now(timezone.utc) - timedelta(hours=1), likes=500, replies=90, keyword="demo")
    result = asyncio.run(GrowthRunner(storage=store).ingest_contextual_post(post, TargetBot.AI_STORE, auto_post_min=60))
    return store, drafted, result


@pytest.mark.parametrize("accepted", [False, True])
def test_new_sensitive_post_gets_neither_comment_nor_offer(tmp_path, monkeypatch, ai, accepted):
    ai.answer = '{"topic":"mourning"}'
    store, drafted, (pid, decision, error) = _ingest(tmp_path, monkeypatch, accepted=accepted)
    assert drafted == [] and pid is None and not decision.accepted and error == ""
    assert store.is_thread_scanned("T") and store.approved_queue(limit=5) == []


def test_new_ordinary_post_is_marked_and_not_checked_again(tmp_path, monkeypatch, ai):
    store, drafted, (pid, decision, _) = _ingest(tmp_path, monkeypatch)
    assert drafted == ["ask_permission"] and decision.decision == "comment"
    assert comment_topic.PASSED in store.get_post_by_id(pid)["ai_analysis"]


def test_new_post_gets_no_comment_when_ai_fails(tmp_path, monkeypatch, ai):
    ai.answer = RuntimeError("AI tịt")
    store, drafted, (pid, _, _) = _ingest(tmp_path, monkeypatch)
    assert drafted == [] and pid is None and store.approved_queue(limit=5) == []

"""PLAN-201 editorial wire/hold contracts; synthetic policy fixtures are not human labels."""
import asyncio
import hashlib
import json
import socket
from dataclasses import dataclass
from types import SimpleNamespace

import pytest

from app.features.threads.growth import content, editorial


@dataclass(frozen=True)
class FakePolicy:
    status: str = "allowed"
    reason: str = "synthetic editorial unit fixture"
    policy_version: str = "test-policy"

    @property
    def allowed(self):
        return self.status == "allowed"


@pytest.fixture(autouse=True)
def no_connections(monkeypatch):
    def denied(*_args, **_kwargs):
        raise AssertionError("editorial unit test attempted a real connection")
    monkeypatch.setattr(socket.socket, "connect", denied)
    monkeypatch.setattr(socket.socket, "connect_ex", denied)
    monkeypatch.setattr(socket, "create_connection", denied)


@pytest.fixture
def fake_editor(monkeypatch):
    state = {"text": "một góc bàn gọn mắt hay một góc bàn lấy món nào cũng tiện?", "mechanic": "hỏi",
             "raw": None, "source": "allowed", "output": "allowed", "policies": [], "calls": [],
             "outage": False, "voice_changed": False, "voice_calls": 0}
    def voice(_path=None):
        state["voice_calls"] += 1
        sha = "b" * 64 if state["voice_changed"] and state["voice_calls"] > 1 else "a" * 64
        return SimpleNamespace(prompt="synthetic natural Threads voice", source_sha256=sha, schema_version="test-v1")
    async def assess(root, **kwargs):
        state["policies"].append((root, kwargs))
        return FakePolicy(state["output"] if kwargs.get("draft") else state["source"]), ""
    async def generate(prompt, *, purpose):
        state["calls"].append((prompt, purpose))
        if state["outage"]:
            raise RuntimeError("synthetic provider outage")
        raw = state["raw"]
        if raw is None:
            raw = json.dumps({"text": state["text"], "mechanic": state["mechanic"],
                              "idea_key": editorial.IDEAS[0].key}, ensure_ascii=False)
        return raw, {"provider": "fake"}
    monkeypatch.setattr(editorial, "load_voice", voice)
    monkeypatch.setattr(editorial, "assess_policy", assess)
    monkeypatch.setattr(editorial.AIUseCases, "generate_text_async", staticmethod(generate))
    return state


def run_editor(**kwargs):
    return asyncio.run(editorial.generate_editorial(editorial.IDEAS[0], **kwargs))


def test_editorial_natural_draft_has_context_voice_policy_and_text_binding(fake_editor):
    draft, error = run_editor()
    assert not error and draft.text == fake_editor["text"] and draft.account == "us28qt"
    assert set(draft.bindings) == {"context_sha256", "voice_sha256", "policy_sha256", "draft_sha256"}
    assert draft.bindings["draft_sha256"] == hashlib.sha256(draft.text.encode()).hexdigest()
    assert draft.bindings["voice_sha256"] == "a" * 64
    assert draft.source_ids and draft.receipt["bindings"] == draft.bindings
    assert len(fake_editor["policies"]) == 2 and len(fake_editor["calls"]) == 1
    assert fake_editor["policies"][1][1]["draft"] == draft.text
    assert "http" not in draft.text and "giỏ" not in draft.text


@pytest.mark.parametrize("stage,status", [("source", "blocked_politics"), ("source", "blocked_religion"),
                                           ("source", "uncertain"), ("output", "blocked_politics"),
                                           ("output", "blocked_religion"), ("output", "uncertain")])
def test_editorial_topic_and_uncertainty_holds_at_both_stages(fake_editor, stage, status):
    fake_editor[stage] = status
    draft, error = run_editor()
    assert draft is None and error.endswith("held")
    assert len(fake_editor["calls"]) == (0 if stage == "source" else 1)


@pytest.mark.parametrize("raw", [None, "not JSON", '~~~json\n{}\n~~~', '{"text":"x","text":"y"}',
                                  '{"text":true,"mechanic":"hỏi","idea_key":"work_revision"}',
                                  '{"text":"một câu đủ dài để viết","mechanic":[],"idea_key":"work_revision"}',
                                  '{"text":"một câu đủ dài để viết","mechanic":"hỏi","idea_key":"wrong"}',
                                  '{"text":"một câu đủ dài để viết","mechanic":"hỏi","idea_key":"work_revision","extra":1}'])
def test_editorial_invalid_model_response_cannot_create_a_draft(fake_editor, raw):
    fake_editor["raw"] = raw if raw is not None else "null"
    draft, error = run_editor()
    assert draft is None and error == "editorial_invalid_draft"
    assert len(fake_editor["calls"]) == 1


@pytest.mark.parametrize("text", ["x", "x" * 501])
def test_editorial_native_text_bounds_fail_closed(fake_editor, text):
    fake_editor["text"] = text
    assert run_editor()[1] == "editorial_invalid_draft"


@pytest.mark.parametrize("text", ["xem ở https://evil.example để lấy quà", "nhắn qua t.me/anything để xem nhé"])
def test_editorial_does_not_accept_or_append_commercial_links(fake_editor, text):
    fake_editor["text"] = text
    assert run_editor()[1] == "editorial_unrequested_link"


def test_editorial_own_history_duplicate_held_even_with_case_and_space_changes(fake_editor):
    text = fake_editor["text"]
    draft, error = run_editor(history=("  " + text.upper() + "  ",))
    assert draft is None and error == "editorial_duplicate"


def test_editorial_provider_error_is_not_a_fallback_post(fake_editor):
    fake_editor["outage"] = True
    assert run_editor() == (None, "editorial_provider_error")


def test_editorial_voice_change_during_generation_invalidates_draft(fake_editor):
    fake_editor["voice_changed"] = True
    assert run_editor() == (None, "editorial_voice_changed")


def test_editorial_missing_voice_holds_before_model(fake_editor, monkeypatch):
    def unavailable(_path=None):
        raise editorial.VoiceLoadError("synthetic missing voice")
    monkeypatch.setattr(editorial, "load_voice", unavailable)
    assert run_editor() == (None, "editorial_voice_unavailable")
    assert fake_editor["calls"] == []


def test_editorial_not_authorized_account_never_calls_provider(fake_editor):
    assert run_editor(account="anlinh") == (None, "editorial_not_authorized")
    assert fake_editor["calls"] == []


@pytest.mark.parametrize("history", [None, ("x",) * 101, (True,)])
def test_editorial_invalid_history_is_held(fake_editor, history):
    assert run_editor(history=history) == (None, "editorial_invalid_history")
    assert fake_editor["calls"] == []


def test_editorial_idea_selection_is_stable_and_respects_used_keys():
    first = editorial.pick_idea("2026-11-30 11:45")
    assert editorial.pick_idea("2026-11-30 11:45") == first
    assert editorial.pick_idea("2026-11-30 11:45", (first.key,)).key != first.key


def test_content_exposes_separate_editorial_path_without_sale_cleaner(fake_editor, monkeypatch):
    def forbidden(*_args, **_kwargs):
        raise AssertionError("editorial went through legacy commercial formatter")
    monkeypatch.setattr(content, "clean_post", forbidden)
    monkeypatch.setattr(content, "with_buy_note", forbidden)
    draft, error = asyncio.run(content.write_editorial_post(editorial.IDEAS[0]))
    assert not error and draft.text == fake_editor["text"]

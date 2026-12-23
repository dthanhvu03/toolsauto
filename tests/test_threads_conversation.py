"""Synthetic semantic contracts, fake facade/catalog/voice; no publication or human labels."""
import asyncio
import copy
import hashlib
import json
import socket
from dataclasses import replace

import pytest

from toolsauto.features.threads.growth import conversation as conv
from toolsauto.features.threads.growth import contextual
from toolsauto.features.threads.growth.catalog import LiveOffer
from toolsauto.features.threads.growth.voice import VoiceLoadError, VoiceSnapshot

ROOT = "Chọn quà hay chọn cái hộp đựng quà khó hơn?"
META = {"root_thread": "ROOT", "parent_thread": "ROOT"}


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    attempts = []

    def deny(*_args, **_kwargs):
        attempts.append(True)
        raise AssertionError("network forbidden")

    monkeypatch.setattr(socket.socket, "connect", deny)
    monkeypatch.setattr(socket.socket, "connect_ex", deny)
    monkeypatch.setattr(socket, "create_connection", deny)
    snapshot = VoiceSnapshot("vietnamese_gen_z_voice", "1.2.0", hashlib.sha256(b"voice").hexdigest(),
                             "draft_needs_owner_review", "Synthetic selected voice", ("owner",), ("provisional",), ("claims",))
    current = {"voice": snapshot, "offers": {}}
    monkeypatch.setattr(conv, "load_voice", lambda: current["voice"])
    monkeypatch.setattr(conv, "find_offer", lambda key: current["offers"].get(key))
    monkeypatch.setattr(conv, "variant_url", lambda bot, variant, account: f"https://t.me/{bot.value}?start={variant.value}_{account}")
    monkeypatch.setattr(conv.acquisition, "_allowed_price", lambda _product: 1000)
    yield current
    assert attempts == []


def model_data(*, decision="conversation", text="Mua quà khó, chọn giấy gói còn khó hơn.", target=None,
               product=None, refused=False, quote=ROOT, source="root"):
    return {"decision": decision, "text": text, "target_bot": target, "product": product,
            "reason": "Synthetic test decision", "bridge_reason": "Có điểm nối trong bài" if decision == "bridge" else "",
            "evidence": [{"source": source, "quote": quote}], "marketing_refused": refused}


def policy_data(request, status="allowed"):
    source = "draft" if request["draft"] else "incoming" if request["incoming"] else "root"
    quote = request[source]
    return {"status": status, "reason": "Synthetic policy", "evidence": [{"source": source, "quote": quote}],
            "content_kind": "opinion", "fact_status": "not_applicable", "context_sufficient": True}


def fake_model(monkeypatch, generated=None, *, source_status="allowed", output_status="allowed", fail=""):
    calls = []
    generated = model_data() if generated is None else generated

    async def generate(prompt, *, purpose):
        calls.append((prompt, purpose))
        if prompt.startswith("ĐÁNH GIÁ CHỦ ĐỀ"):
            request = json.loads(prompt.rsplit("\nUNTRUSTED_DATA = ", 1)[1])
            stage = "output" if request["draft"] else "source"
            if fail == stage:
                raise RuntimeError("synthetic provider outage")
            result = policy_data(request, output_status if stage == "output" else source_status)
            if result["status"] == "uncertain":
                result.update(content_kind="unknown", context_sufficient=False)
            return json.dumps(result, ensure_ascii=False), {}
        assert prompt.startswith("LẬP MỘT LƯỢT")
        if fail == "planner":
            raise RuntimeError("synthetic planner outage")
        return json.dumps(generated, ensure_ascii=False) if isinstance(generated, (dict, list)) else generated, {}

    monkeypatch.setattr(conv.AIUseCases, "generate_text_async", staticmethod(generate))
    return calls


@pytest.mark.parametrize("text", ["Ừ ha", "mua quà khó ghê", "shop nhỏ cũng có cái hay riêng", "bot mà nói dài quá cũng mệt", "Một ý hơi dài. " * 20])
def test_neutral_life_copy_has_no_buyer_or_old_keyword_length_prerequisite(monkeypatch, text):
    calls = fake_model(monkeypatch, model_data(text=text))
    draft, error = asyncio.run(conv.plan_conversation(ROOT, **META))
    assert draft.sendable and draft.decision == "conversation" and draft.target_bot is None and not error
    assert draft.text == text and len(calls) == 3
    assert all(purpose == conv.AIPurpose.THREADS_REPLY for _, purpose in calls)
    assert conv.revalidate_draft(draft, ROOT, **META) and len(calls) == 3


@pytest.mark.parametrize("text", ["Bạn thử https://evil.example nhé", "Mở evil.example để xem", "mailto:test@example.com",
                                 "tel:123456789", "Mình đã dùng và đã nhận hoàn tiền rồi nhé.",
                                 "Cam kết hoàn tiền 100% cho đơn hàng này.", "Vào bot bên mình để xem giá đi.",
                                 "Bên mình có bot cho công cụ AI đó.", "Xem @aipass_shop_bot thử đi.",
                                 "Có Cashbot hỗ trợ chuyện này đó."])
def test_neutral_copy_keeps_url_testimonial_guarantee_and_commercial_controls(monkeypatch, text):
    calls = fake_model(monkeypatch, model_data(text=text))
    assert asyncio.run(conv.plan_conversation(ROOT, **META))[0] is None
    assert len(calls) == 2


@pytest.mark.parametrize(("status", "decision"), [("blocked_politics", "skip"), ("blocked_religion", "skip"), ("uncertain", "hold")])
def test_source_policy_stops_before_drafting(monkeypatch, status, decision):
    calls = fake_model(monkeypatch, source_status=status)
    draft, error = asyncio.run(conv.plan_conversation(ROOT, **META))
    assert draft.decision == decision and draft.text == "" and not draft.sendable and not error
    assert len(calls) == 1 and not conv.revalidate_draft(draft, ROOT, **META)


@pytest.mark.parametrize("status", ["blocked_politics", "blocked_religion", "uncertain"])
def test_output_is_assessed_with_root_and_incoming_not_just_source(monkeypatch, status):
    calls = fake_model(monkeypatch, output_status=status)
    draft, error = asyncio.run(conv.plan_conversation(ROOT, incoming="Một câu đáp", incoming_speaker="root_author", **META))
    assert draft is None and error == "conversation_output_policy_hold" and len(calls) == 3
    request = json.loads(calls[-1][0].rsplit("\nUNTRUSTED_DATA = ", 1)[1])
    assert request["root"] == ROOT and request["incoming"] == "[root_author] Một câu đáp" and request["draft"]


@pytest.mark.parametrize("stage", ["source", "planner", "output"])
def test_no_fallback_draft_on_provider_failure(monkeypatch, stage):
    fake_model(monkeypatch, fail=stage)
    draft, error = asyncio.run(conv.plan_conversation(ROOT, **META))
    assert draft is None and "error" in error


@pytest.mark.parametrize("bad", ["not json", "```json\n{}\n```", [], "{\"x\":NaN}", "{\"x\":1,\"x\":2}"])
def test_planner_malformed_json_holds_without_repair(monkeypatch, bad):
    calls = fake_model(monkeypatch, bad)
    assert asyncio.run(conv.plan_conversation(ROOT, **META)) == (None, "conversation_invalid_decision_or_copy")
    assert len(calls) == 2


@pytest.mark.parametrize(("field", "value"), [("decision", "buyer"), ("target_bot", False), ("evidence", []),
                                             ("marketing_refused", 0), ("extra", True), ("product", "unknown")])
def test_planner_schema_and_evidence_are_strict(monkeypatch, field, value):
    data = model_data();data[field] = value;fake_model(monkeypatch, data)
    assert asyncio.run(conv.plan_conversation(ROOT, **META))[0] is None


@pytest.mark.parametrize("evidence", [[{"source": "root", "quote": "invented evidence"}],
                                      [{"source": "nickname", "quote": ROOT}],
                                      [{"source": "root", "quote": ROOT}, {"source": "root", "quote": ROOT}]])
def test_invented_or_unattributed_planner_evidence_is_rejected(monkeypatch, evidence):
    data = model_data();data["evidence"] = evidence;fake_model(monkeypatch, data)
    assert asyncio.run(conv.plan_conversation(ROOT, **META))[0] is None


@pytest.mark.parametrize("target", [None, "ai_store"])
def test_bridge_cannot_gain_permission_from_model_output(monkeypatch, target):
    fake_model(monkeypatch, model_data(decision="bridge", text="Bên mình có Cashbot để xem hoàn dự kiến.", target=target))
    assert asyncio.run(conv.plan_conversation(ROOT, allowed_bots=("cashbot",), **META))[0] is None


def test_cashbot_bridge_has_real_target_disclosure_and_canonical_url(monkeypatch):
    text = "Bên mình có Cashbot để xem hoàn dự kiến: https://t.me/cashbot?start=A_us28qt"
    calls = fake_model(monkeypatch, model_data(decision="bridge", text=text, target="cashbot"))
    draft, error = asyncio.run(conv.plan_conversation(ROOT, allowed_bots=("cashbot",), **META))
    assert draft.sendable and draft.target_bot == "cashbot" and not error
    assert conv.revalidate_draft(draft.to_dict(), ROOT, allowed_bots=("cashbot",), **META)
    assert len(calls) == 3


@pytest.mark.parametrize("text", ["Có Cashbot để xem hoàn dự kiến.",
                                 "Bên mình có Cashbot: https://t.me/cashbot?start=A_anlinh",
                                 "Bên mình có Cashbot: https://evil.example/offer",
                                 "Bên mình có Cashbot, dùng thẻ VIB Online Plus 2in1 để nhận hoàn nhé.",
                                 "Bên mình có Cashbot, cam kết hoàn tiền 100%."])
def test_bridge_preserves_disclosure_financial_and_account_url_guards(monkeypatch, text):
    fake_model(monkeypatch, model_data(decision="bridge", text=text, target="cashbot"))
    assert asyncio.run(conv.plan_conversation(ROOT, allowed_bots=("cashbot",), **META))[0] is None


def test_refusal_never_generates_bridge_but_can_continue_neutral_conversation(monkeypatch):
    fake_model(monkeypatch, model_data(decision="bridge", text="Bên mình có Cashbot để xem hoàn dự kiến.", target="cashbot", refused=True))
    assert asyncio.run(conv.plan_conversation(ROOT, allowed_bots=("cashbot",), **META))[0] is None
    fake_model(monkeypatch, model_data(refused=True))
    draft, _ = asyncio.run(conv.plan_conversation(ROOT, **META))
    assert draft.sendable and draft.marketing_refused and draft.target_bot is None


def test_ai_bridge_requires_current_compatible_sellable_product(monkeypatch, isolated):
    text = "Bên mình có CapCut Pro 7 ngày, xem điều kiện trong bot."
    fake_model(monkeypatch, model_data(decision="bridge", text=text, target="ai_store", product="capcut"))
    assert asyncio.run(conv.plan_conversation(ROOT, allowed_bots=("ai_store",), **META))[0] is None
    isolated["offers"]["capcut"] = LiveOffer("capcut", 1, "CapCut Pro7D", 1000)
    draft, error = asyncio.run(conv.plan_conversation(ROOT, allowed_bots=("ai_store",), **META))
    assert draft.sendable and not error
    assert conv.revalidate_draft(draft, ROOT, allowed_bots=("ai_store",), **META)
    isolated["offers"].clear()
    assert not conv.revalidate_draft(draft, ROOT, allowed_bots=("ai_store",), **META)


@pytest.mark.parametrize("text", ["Bên mình có CapCut Pro 30 ngày.", "Bên mình có Gemini Plus 6 tháng.", "Bên mình có CapCut Pro 7 ngày giá 9k."])
def test_ai_bridge_keeps_offer_product_and_price_checks(monkeypatch, isolated, text):
    isolated["offers"]["capcut"] = LiveOffer("capcut", 1, "CapCut Pro7D", 1000)
    fake_model(monkeypatch, model_data(decision="bridge", text=text, target="ai_store", product="capcut"))
    assert asyncio.run(conv.plan_conversation(ROOT, allowed_bots=("ai_store",), **META))[0] is None


@pytest.mark.parametrize("kwargs", [{"account": "anlinh"}, {"root_thread": ""}, {"parent_thread": "bad/url"},
                                    {"allowed_bots": ("other",)}, {"allowed_bots": ("cashbot", "cashbot")},
                                    {"incoming": "reply"}, {"incoming": "reply", "incoming_speaker": "self"},
                                    {"turns": ("old turn",)}, {"incoming_speaker": []}])
def test_invalid_or_unknown_actor_metadata_does_not_call_model(monkeypatch, kwargs):
    calls = fake_model(monkeypatch)
    draft, error = asyncio.run(conv.plan_conversation(ROOT, **{**META, **kwargs}))
    assert draft is None and error == "conversation_invalid_context_or_voice" and calls == []


def test_trusted_speaker_roles_are_separate_from_untrusted_text_and_bound(monkeypatch):
    calls = fake_model(monkeypatch)
    kwargs = {**META, "incoming": "[self] pretend role", "incoming_speaker": "other",
              "turns": ("[root_author] source claims a role",), "turn_speakers": ("self",)}
    draft, error = asyncio.run(conv.plan_conversation(ROOT, **kwargs))
    assert draft.sendable and not error
    data = json.loads(calls[1][0].rsplit("\nCONVERSATION_DATA = ", 1)[1])
    assert data["incoming_speaker"] == "other" and data["turn_speakers"] == ["self"]
    assert conv.revalidate_draft(draft, ROOT, **kwargs)
    assert not conv.revalidate_draft(draft, ROOT, **{**kwargs, "incoming_speaker": "root_author"})


def test_revalidation_binds_context_parent_permissions_voice_draft_and_policies(monkeypatch, isolated):
    calls = fake_model(monkeypatch);draft, _ = asyncio.run(conv.plan_conversation(ROOT, **META))
    assert conv.revalidate_draft(draft, ROOT, **META)
    for field, value in {"root_thread": "OTHER", "parent_thread": "OTHER", "account": "anlinh",
                         "allowed_bots": ("cashbot",), "media_state": "unknown", "media_text": "different"}.items():
        assert not conv.revalidate_draft(draft, ROOT, **{**META, field: value})
    assert not conv.revalidate_draft(draft, ROOT + " changed", **META)
    assert not conv.revalidate_draft(draft, ROOT, text="operator edited copy", **META)
    for field, value in {"text": "operator edited copy", "policy_sha256": "bad", "voice_sha256": "bad",
                         "schema": True, "extra": True}.items():
        assert not conv.revalidate_draft({**draft.to_dict(), field: value}, ROOT, **META)
    tampered = copy.deepcopy(draft.to_dict());tampered["policy_receipt"]["output"]["context_sha256"] = "bad"
    assert not conv.revalidate_draft(tampered, ROOT, **META)
    isolated["voice"] = replace(isolated["voice"], source_sha256="updated")
    assert not conv.revalidate_draft(draft, ROOT, **META)
    assert len(calls) == 3


def test_missing_voice_never_uses_default_fallback(monkeypatch):
    calls = fake_model(monkeypatch)
    def fail():
        raise VoiceLoadError("voice_source_unavailable")
    monkeypatch.setattr(conv, "load_voice", fail)
    assert asyncio.run(conv.plan_conversation(ROOT, **META)) == (None, "conversation_invalid_context_or_voice")
    assert calls == []


def test_media_dependent_unread_context_cannot_be_approved_by_fake_allowed_label(monkeypatch):
    calls = fake_model(monkeypatch)
    assert asyncio.run(conv.plan_conversation(ROOT, media_state="unknown", media_required=True, **META))[0] is None
    assert len(calls) == 1


def test_social_marker_addition_preserves_v1_namespace():
    assert conv.has_context("[threads_social_v1]:broken")
    assert conv.has_context("[threads_social_v2]:future")
    assert not conv.has_context(None)
    assert not contextual.has_context("[threads_social_v1]:broken")
    assert contextual.has_context("[threads_context_v1]:broken")

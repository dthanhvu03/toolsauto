"""PLAN-201 phase1B: bounded text context with fake pages and no media inference."""

import json
from copy import deepcopy
from datetime import timezone

import pytest

from toolsauto.features.threads.adapter import ThreadsSessionInvalidError
from toolsauto.features.threads.growth import browser
from toolsauto.features.threads.growth.scanner import ScannedPost


BASE = 1764374400
ROOT_URL = "https://www.threads.com/@alice/post/ROOT"


def node(code="ROOT", author="alice", parent=None, at=0, text=None, **extra):
    info = {"is_reply": parent is not None, "can_reply": True}
    if parent is not None:
        info["reply_to_post"] = {"code": parent}
    result = {"code": code, "user": {"username": author},
              "caption": {"text": text or f"Nội dung cụ thể {code}"},
              "text_post_app_info": info}
    if at is not None:
        result["taken_at"] = BASE + at
    result.update(extra)
    return result


def context(nodes, **kwargs):
    return browser.thread_context_from_payloads(
        [{"thread_items": [{"post": p} for p in nodes]}], ROOT_URL,
        own_handle="us28qt", **kwargs,
    )


def test_scanned_post_legacy_positional_contract_keeps_defaults():
    post = ScannedPost("X", "url", "alice", "bài cũ", "k")
    assert post.thread_id == "X" and post.reach == 0
    assert post.media_presence is None and post.media_understanding == "unknown"
    assert post.parent_thread_id is post.root_thread_id is post.reply_to_author is None


@pytest.mark.parametrize(("extra", "presence", "understanding"), [
    ({}, None, "unknown"),
    ({"image_versions2": {"candidates": []}}, False, "not_applicable"),
    ({"image_versions2": {"candidates": [{"url": "https://image.invalid/a"}]}}, True, "unread"),
    ({"image_versions2": None}, None, "unknown"),
    ({"video_versions": [{"url": "https://video.invalid/a"}]}, True, "unread"),
    ({"video_versions": []}, False, "not_applicable"),
    ({"carousel_media": [{}]}, True, "unread"),
    ({"media_type": 19}, False, "not_applicable"),
    ({"media_type": 1}, True, "unread"),
    ({"media_type": False}, None, "unknown"),
    ({"media_type": "image"}, None, "unknown"),
    ({"media_type": 19, "video_versions": [{}]}, True, "unread"),
])
def test_payload_metadata_never_infers_media_meaning(extra, presence, understanding):
    post = browser.posts_from_payload(node(**extra), "k")[0]
    assert post.media_presence is presence and post.media_understanding == understanding
    assert post.root_thread_id == "ROOT"


def test_parsers_preserve_closed_seen_and_direct_reply_contracts():
    closed = node("C", "bob", "ROOT")
    closed["text_post_app_info"].update(can_reply=False, reply_to_author={"username": "us28qt"})
    seen = node("S", "bob", "ROOT")
    seen["text_post_app_info"].update(has_viewer_replied=True, reply_to_author={"username": "us28qt"})
    fresh = node("F", "bob", "ROOT")
    fresh["text_post_app_info"]["reply_to_author"] = {"username": "us28qt"}
    own = node("O", "us28qt", "ROOT")
    own["text_post_app_info"]["reply_to_author"] = {"username": "us28qt"}
    payload = [closed, seen, fresh, own]
    assert [p.thread_id for p in browser.posts_from_payload(payload, "k")] == ["F", "O"]
    assert len(browser.posts_from_payload(payload, "k", keep_closed=True)) == 4
    replies = browser.replies_to_me(payload, "@US28QT")
    assert [p.thread_id for p in replies] == ["F"]
    assert replies[0].parent_thread_id == "ROOT" and replies[0].reply_to_author == "us28qt"


def test_dom_fallback_keeps_unknown_media_and_legacy_reply_detection():
    posts = browser.posts_from_dom_rows([{"href": "https://www.threads.com/@bob/post/CHILD",
                                        "text": "bob\nReplying to alice\nNội dung đủ hiểu"}], "k")
    assert len(posts) == 1 and posts[0].is_reply
    assert posts[0].media_presence is None and posts[0].media_understanding == "unknown"


def test_context_distinguishes_root_author_other_and_account_continuations():
    nodes = [node(), node("B1", "bob", "ROOT", 1), node("B2", "bob", "B1", 2),
             node("A3", "alice", "B2", 3), node("U4", "us28qt", "A3", 4),
             node("U5", "us28qt", "U4", 5)]
    result = context(list(reversed(nodes)), focus_thread_id="U5")
    assert result.status == "complete" and result.root.thread_id == "ROOT"
    assert result.target.thread_id == "U5" and result.parent.thread_id == "U4"
    assert [t.post.thread_id for t in result.turns] == ["B1", "B2", "A3", "U4", "U5"]
    assert [t.speaker_role for t in result.turns] == ["other", "other", "root_author", "self", "self"]
    assert result.turns[1].is_author_continuation and not result.turns[1].is_self_continuation
    assert result.turns[-1].is_self_continuation and result.turns[-1].directed_to_self
    assert [t.order for t in result.turns] == list(range(5))
    assert result.order_basis == "parent_chain"


def test_own_original_can_include_incoming_comments_and_their_continuations():
    root = node(author="us28qt")
    root["text_post_app_info"]["can_reply"] = False
    child = node("B", "bob", "ROOT", 1)
    child["text_post_app_info"]["reply_to_author"] = {"username": "us28qt"}
    result = browser.thread_context_from_payloads([root, child, node("B2", "bob", "B", 2)],
                "https://www.threads.com/@us28qt/post/ROOT", own_handle="us28qt")
    assert result.status == "complete" and result.root.author == "us28qt"
    assert [x.post.thread_id for x in result.turns] == ["B", "B2"]
    assert result.turns[0].directed_to_self and result.turns[0].speaker_role == "other"
    assert result.turns[1].is_author_continuation and result.turns[1].speaker_role == "other"


def test_context_can_start_at_our_reply_and_focus_on_a_new_response():
    result = browser.thread_context_from_payloads(
        [node(), node("US", "us28qt", "ROOT", 1), node("B", "bob", "US", 2)],
        "https://www.threads.com/@us28qt/post/US", own_handle="us28qt", focus_thread_id="B", expected_root_id="ROOT")
    assert result.status == "complete" and result.target.thread_id == "B"
    assert result.parent.thread_id == "US" and result.root.thread_id == "ROOT"
    assert [x.post.thread_id for x in result.turns] == ["US", "B"]


@pytest.mark.parametrize("kind", ["missing_time", "same_time", "naive_time"])
def test_sibling_order_is_ambiguous_without_distinct_aware_timestamps(kind):
    a, b = node("A", "bob", "ROOT", 1), node("B", "carol", "ROOT", 2)
    if kind == "missing_time":
        b.pop("taken_at")
    elif kind == "same_time":
        b["taken_at"] = a["taken_at"]
    else:
        b["taken_at"] = "2025-11-29T10:00:00"
    result = context([node(), a, b])
    assert result.status == "ambiguous" and result.reason == "turn_order_ambiguous"


def test_distinct_sibling_times_determine_order_instead_of_payload_position():
    result = context([node("B", "carol", "ROOT", 2), node(), node("A", "bob", "ROOT", 1)])
    assert result.status == "complete"
    assert [x.post.thread_id for x in result.turns] == ["A", "B"]
    assert result.order_basis == "parent_chain_and_timestamp"


def test_parent_chain_can_order_without_timestamps():
    result = context([node(at=None), node("B", "bob", "ROOT", None), node("A", "alice", "B", None)])
    assert result.status == "complete" and result.order_basis == "parent_chain"


@pytest.mark.parametrize(("change", "status", "reason"), [
    ("missing_parent", "held", "parent_unavailable"),
    ("unknown_root", "held", "root_kind_unknown"),
    ("parent_conflict", "ambiguous", "parent_ambiguous"),
    ("parent_cycle", "ambiguous", "parent_cycle"),
    ("wrong_parent_author", "ambiguous", "parent_author_mismatch"),
    ("time_conflict", "ambiguous", "turn_time_conflict"),
])
def test_unclear_topology_is_never_complete(change, status, reason):
    root, child = node(), node("B", "bob", "ROOT", 1)
    if change == "missing_parent":
        child["text_post_app_info"].pop("reply_to_post")
    elif change == "unknown_root":
        root["text_post_app_info"].pop("is_reply")
    elif change == "parent_conflict":
        child["reply_to_post"] = {"code": "OTHER"}
    elif change == "parent_cycle":
        root["text_post_app_info"].update(is_reply=True, reply_to_post={"code": "B"})
    elif change == "wrong_parent_author":
        child["text_post_app_info"]["reply_to_author"] = {"username": "someone_else"}
    else:
        child["taken_at"] = BASE - 1
    result = context([root, child, node("OTHER", "other")], focus_thread_id="B")
    assert result.status == status and result.reason == reason


def test_native_parent_ids_resolve_only_against_observed_post_identity():
    root = node(id="12345")
    child = node("B", "bob", "ROOT", 1)
    child["text_post_app_info"] = {"is_reply": True, "reply_to_id": "12345"}
    assert browser.posts_from_payload(child, "k")[0].parent_thread_id is None
    result = context([root, child], focus_thread_id="B")
    assert result.status == "complete" and result.parent.thread_id == "ROOT"
    assert result.turns[0].post.parent_thread_id == "ROOT"


@pytest.mark.parametrize(("kwargs", "reason"), [
    ({"focus_thread_id": "ABSENT"}, "focus_unavailable"),
    ({"expected_root_id": "OTHER"}, "root_or_branch_mismatch"),
    ({"focus_thread_id": "bad/id"}, "invalid_context_identity"),
])
def test_expected_identity_must_match_observed_context(kwargs, reason):
    result = context([node()], **kwargs)
    assert result.status != "complete" and result.reason == reason


def test_requested_url_author_is_checked_and_other_branch_cannot_be_substituted():
    wrong = browser.thread_context_from_payloads([node(author="bob")], ROOT_URL)
    assert wrong.reason == "target_identity_mismatch"
    result = context([node(), node("OTHER", "other"), node("B", "bob", "OTHER", 1)], focus_thread_id="B")
    assert result.reason == "root_or_branch_mismatch" and result.status == "ambiguous"


@pytest.mark.parametrize("change", ["text", "author", "kind", "native_id"])
def test_conflicting_duplicate_identity_is_not_silently_selected(change):
    original, duplicate = node(id="77"), node(id="77")
    if change == "text":
        duplicate["caption"]["text"] = "Đây là nội dung bị sửa"
    elif change == "author":
        duplicate["user"]["username"] = "bob"
    elif change == "kind":
        duplicate["text_post_app_info"]["is_reply"] = True
    else:
        duplicate["code"] = "OTHER"
    result = context([original, duplicate])
    assert result.status == "ambiguous"


def test_duplicate_reads_merge_media_presence_without_claiming_understanding():
    first, second = node(), node(video_versions=[{}])
    result = context([first, second])
    assert result.status == "complete" and result.media_presence is True
    assert result.media_understanding == result.root.media_understanding == "unread"


def test_context_keeps_at_most_six_turns_and_marks_bounded_truncation():
    nodes, parent = [node()], "ROOT"
    for i in range(1, 10):
        code = f"C{i}"
        nodes.append(node(code, "bob", parent, i))
        parent = code
    result = context(nodes, focus_thread_id="C9")
    assert result.status == "complete" and result.truncated
    assert len(result.turns) == 6 and result.turns[0].post.thread_id == "C4"
    assert result.root.thread_id == "ROOT" and result.target.thread_id == "C9"
    assert result.scope == "bounded_visible_branch"


@pytest.mark.parametrize("max_turns", [0, 7, True, "6"])
def test_invalid_turn_limits_are_held(max_turns):
    result = context([node()], max_turns=max_turns)
    assert result.status == "held" and result.reason == "invalid_context_bounds"


def test_node_depth_post_and_text_budgets_are_explicit():
    assert context([node()], max_nodes=1).reason == "context_budget_fanout"
    deep = node()
    for _ in range(45):
        deep = {"wrapper": deep}
    assert browser.thread_context_from_payloads([deep], ROOT_URL).reason == "context_budget_depth"
    assert browser.thread_context_from_payloads([{}] * 17, ROOT_URL).reason == "context_budget_payloads"
    many = [node(str(i), "bob") for i in range(130)]
    assert context(many).reason == "context_budget_posts"
    assert context([node(text="x" * 16001)]).reason == "context_text_budget_exceeded"
    assert context([node(text="x" * 9000), node("B", "bob", "ROOT", 1, text="y" * 9000)]).reason == "context_text_budget_exceeded"


def test_context_hash_binds_content_identity_media_and_parent_not_read_time():
    nodes = [node(), node("B", "bob", "ROOT", 1)]
    first, again = context(nodes), context(list(reversed(nodes)))
    assert first.context_hash == again.context_hash and len(first.context_hash) == 64
    assert first.observed_at.tzinfo == timezone.utc
    changed = deepcopy(nodes)
    changed[1]["caption"]["text"] = "Nội dung khác"
    assert context(changed).context_hash != first.context_hash
    changed = deepcopy(nodes)
    changed[1]["video_versions"] = [{}]
    assert context(changed).context_hash != first.context_hash


class FakePage:
    def __init__(self, payloads, *, failure=None, redirect=None):
        self.payloads, self.failure, self.redirect = payloads, failure, redirect
        self.url, self.visits, self.waits = "https://www.threads.com/", [], []

    def goto(self, url, **kwargs):
        self.visits.append(url)
        self.url = self.redirect or url

    def wait_for_timeout(self, milliseconds):
        self.waits.append(milliseconds)

    def eval_on_selector_all(self, selector, script):
        if self.failure:
            raise self.failure
        return [json.dumps({"thread_items": p}) for p in self.payloads]


class FakeAdapter:
    def __init__(self, page, checkpoint=False):
        self.page, self._own_handle, self.checkpoint = page, "us28qt", checkpoint

    def _page_needs_login(self):
        return self.checkpoint


def fake_browser(payloads, **kwargs):
    page = FakePage(payloads, **kwargs)
    return browser.GrowthBrowser("unused", adapter_factory=lambda: FakeAdapter(page)), page


def test_facade_reads_one_page_with_existing_strict_payload_reader_and_no_media_download():
    reader, page = fake_browser([[node(media_type=1), node("B", "bob", "ROOT", 1)]])
    result = reader.read_thread_context(ROOT_URL, focus_thread_id="B")
    assert result.status == "complete" and result.media_understanding == "unread"
    assert page.visits == [ROOT_URL] and len(page.waits) == 1


@pytest.mark.parametrize("url", ["http://www.threads.com/@alice/post/ROOT", "https://evil.invalid/@alice/post/ROOT",
                                 "https://www.threads.com/@alice/post/ROOT/extra", "not a url",
                                 "https://user:secret@www.threads.com/@alice/post/ROOT"])
def test_invalid_urls_never_navigate(url):
    reader, page = fake_browser([])
    assert reader.read_thread_context(url).status == "held" and page.visits == []


def test_facade_holds_reader_error_but_keeps_legacy_default_and_strict_contracts():
    reader, _ = fake_browser([], failure=RuntimeError("synthetic DOM failure"))
    assert reader._embedded_payloads(wide=True) == []
    with pytest.raises(RuntimeError):
        reader._embedded_payloads(wide=True, strict=True)
    result = reader.read_thread_context(ROOT_URL)
    assert result.status == "held" and result.reason == "context_read_error"


def test_facade_propagates_checkpoint_for_existing_account_shutdown_policy():
    reader, _ = fake_browser([])
    reader.adapter.checkpoint = True
    with pytest.raises(ThreadsSessionInvalidError):
        reader.read_thread_context(ROOT_URL)


@pytest.mark.parametrize("redirect", ["https://www.threads.com/@alice/post/root", "https://www.threads.com/@bob/post/OTHER"])
def test_facade_holds_redirect_or_case_changed_thread_identity(redirect):
    reader, page = fake_browser([[node()]], redirect=redirect)
    assert reader.read_thread_context(ROOT_URL).reason == "context_redirected"
    assert page.visits == [ROOT_URL]


def test_own_original_discovery_holds_unresolved_direct_reply_parent():
    root = node(author="us28qt")
    child = node("B", "bob", "ROOT", 1)
    child["text_post_app_info"].pop("reply_to_post")
    child["text_post_app_info"]["reply_to_author"] = {"username": "us28qt"}
    result = browser.thread_context_from_payloads([root, child],
                "https://www.threads.com/@us28qt/post/ROOT", own_handle="us28qt")
    assert result.status == "ambiguous" and result.reason == "parent_unavailable"


def test_invalid_facade_bounds_never_navigate():
    reader, page = fake_browser([[node()]])
    assert reader.read_thread_context(ROOT_URL, max_turns=99).reason == "invalid_context_bounds"
    assert page.visits == []


def test_same_presence_different_media_metadata_changes_context_binding():
    first = context([node(image_versions2={"candidates": [{"url": "https://image.invalid/one"}]})])
    second = context([node(image_versions2={"candidates": [{"url": "https://image.invalid/two"}]})])
    assert first.status == second.status == "complete"
    assert first.media_presence is second.media_presence is True
    assert first.root.media_context_sha256 != second.root.media_context_sha256
    assert first.context_hash != second.context_hash
    assert first.media_understanding == second.media_understanding == "unread"


def test_media_changed_across_duplicate_payloads_is_ambiguous():
    first = node(video_versions=[{"url": "https://video.invalid/one"}])
    second = node(video_versions=[{"url": "https://video.invalid/two"}])
    result = context([first, second])
    assert result.status == "ambiguous" and result.reason == "media_changed_during_read"


def test_media_metadata_fingerprint_is_bounded_and_unknown_media_is_not_claimed_read():
    result = context([node(video_versions=[{"url": "x" * 16001}])])
    assert result.status == "held" and result.reason == "media_metadata_unavailable"
    post = browser.posts_from_payload(node(video_versions=[{"url": "x" * 16001}]), "k")[0]
    assert post.media_presence is True and post.media_context_sha256 is None
    assert post.media_understanding == "unread"


def test_context_reader_does_not_walk_unrelated_metadata_inside_a_recognized_post():
    root = node(media_type=1, image_versions2={
        "candidates": [{"url": "https://image.invalid/a", "width": 320, "height": 240}],
    })
    root["user"]["profile_metadata"] = {"values": list(range(browser.CONTEXT_MAX_NODES + 1))}
    result = context([root], focus_thread_id="ROOT", expected_root_id="ROOT")
    assert result.status == "complete"
    assert result.root.thread_id == result.target.thread_id == "ROOT"
    assert result.parent is None and result.turns == ()
    assert result.media_presence is True and result.media_understanding == "unread"
    assert len(result.root.media_context_sha256) == 64


def test_context_reader_ignores_unrelated_captured_json_responses(monkeypatch):
    reader, page = fake_browser([[node(media_type=19)]])
    navigate = page.goto

    def capture_metadata(url, **kwargs):
        navigate(url, **kwargs)
        reader._payloads.extend({"data": {"viewer": {"sequence": i}}} for i in range(24))

    monkeypatch.setattr(page, "goto", capture_metadata)
    result = reader.read_thread_context(ROOT_URL, focus_thread_id="ROOT", expected_root_id="ROOT")
    assert result.status == "complete" and result.root.thread_id == "ROOT"
    assert result.target.thread_id == "ROOT" and result.turns == ()
    assert result.media_presence is False and page.visits == [ROOT_URL]


def test_context_reader_still_rejects_changed_root_in_a_late_captured_response(monkeypatch):
    reader, page = fake_browser([[node(id="777", media_type=19)]])
    navigate = page.goto
    changed = node(id="777", media_type=19, text="Nội dung đã thay đổi trong lần đọc này")

    def capture_late_duplicate(url, **kwargs):
        navigate(url, **kwargs)
        reader._payloads.extend({"data": {"viewer": {"sequence": i}}} for i in range(24))
        reader._payloads.append({"thread_items": [{"post": changed}]})

    monkeypatch.setattr(page, "goto", capture_late_duplicate)
    result = reader.read_thread_context(ROOT_URL, focus_thread_id="ROOT", expected_root_id="ROOT")
    assert result.status == "ambiguous" and result.reason == "conflicting_post_identity"


@pytest.mark.parametrize("relation", ["reply_to_post", "root_post"])
def test_context_reader_preserves_inline_parent_objects_and_native_aliases(relation):
    root = node(id="12345", media_type=19)
    child = node("CHILD", "bob", "ROOT", 1, media_type=19)
    child["text_post_app_info"] = {"is_reply": True, "reply_to_id": "12345", relation: root}
    result = browser.thread_context_from_payloads(
        [{"thread_items": [{"post": child}]}], ROOT_URL,
        own_handle="us28qt", focus_thread_id="CHILD", expected_root_id="ROOT",
    )
    assert result.status == "complete" and result.root.thread_id == "ROOT"
    assert result.target.thread_id == "CHILD" and result.parent.thread_id == "ROOT"
    assert len(result.turns) == 1 and result.turns[0].post.parent_thread_id == "ROOT"
    assert result.turns[0].speaker_role == "other" and not result.truncated


def test_context_reader_keeps_the_relevant_post_budget_fail_closed():
    nodes = [node(media_type=19), *[
        node(f"REPLY{i}", "bob", "ROOT", i + 1, media_type=19)
        for i in range(browser.CONTEXT_MAX_POSTS)
    ]]
    result = context(nodes)
    assert result.status == "held"
    assert result.root is None and result.target is None and result.turns == ()


@pytest.mark.parametrize("change", ["author", "kind", "native_id", "media"])
def test_context_reader_late_observation_still_checks_identity_and_media(monkeypatch, change):
    original = node(id="777", media_type=19)
    duplicate = deepcopy(original)
    if change == "author":
        duplicate["user"]["username"] = "bob"
    elif change == "kind":
        duplicate["text_post_app_info"]["is_reply"] = True
    elif change == "native_id":
        duplicate["code"] = "OTHER"
    else:
        duplicate["media_type"] = 1
    reader, page = fake_browser([[original]])
    navigate = page.goto

    def capture_duplicate(url, **kwargs):
        navigate(url, **kwargs)
        reader._payloads.extend({"data": {"viewer": {"sequence": i}}} for i in range(24))
        reader._payloads.append({"data": {"observed_post": duplicate}})

    monkeypatch.setattr(page, "goto", capture_duplicate)
    result = reader.read_thread_context(ROOT_URL, focus_thread_id="ROOT")
    assert result.status == "ambiguous"
    assert result.root is None and result.turns == ()


def test_context_reader_retains_post_with_missing_kind_for_strict_validation():
    root = node(media_type=19)
    root.pop("text_post_app_info")
    reader, _ = fake_browser([[root]])
    result = reader.read_thread_context(ROOT_URL, focus_thread_id="ROOT")
    assert result.status == "held" and result.reason == "root_kind_unknown"


def test_context_reader_serialization_failure_never_discards_possible_evidence(monkeypatch):
    reader, page = fake_browser([[node(media_type=19)]])
    navigate = page.goto

    def capture_invalid(url, **kwargs):
        navigate(url, **kwargs)
        invalid = {"data": []}
        invalid["data"].append(invalid)
        reader._payloads.append(invalid)

    monkeypatch.setattr(page, "goto", capture_invalid)
    result = reader.read_thread_context(ROOT_URL, focus_thread_id="ROOT")
    assert result.status == "held" and result.reason == "context_read_error"


def test_context_reader_reports_budget_category_and_counts_without_content(caplog):
    with caplog.at_level("INFO", logger=browser.__name__):
        result = browser.thread_context_from_payloads([{}] * 17, ROOT_URL)
    assert result.reason == "context_budget_payloads"
    assert "payloads=17 nodes=0 depth=0 posts=0 children=0" in caplog.text
    assert "alice" not in caplog.text and "ROOT" not in caplog.text and "https://" not in caplog.text

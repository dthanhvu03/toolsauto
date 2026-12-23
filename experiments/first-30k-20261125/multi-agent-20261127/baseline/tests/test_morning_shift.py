"""Ca sáng: câu chữ và link. Không mở trình duyệt, không gọi Xingchi."""
import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from toolsauto.features.threads.growth.content import Deal

SPEC = importlib.util.spec_from_file_location(
    "morning_shift",
    Path(__file__).resolve().parents[1] / "reports/first-30k-20261125/morning_shift.py",
)
shift = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(shift)


def test_compose_drops_a_model_written_link_and_keeps_the_real_one():
    text = shift.compose(
        "Áo này đang giảm, mình gửi chỗ đang có cho bạn xem https://evil.example/x nha.",
        "https://s.shopee.vn/ao",
    )
    assert "evil.example" not in text
    assert "www.shopee.vn/ao-dai" not in shift.compose(
        "Áo này đang giảm, xem www.shopee.vn/ao-dai rồi vào shopee.vn/x nha.",
        "https://s.shopee.vn/ao",
    )
    assert text.endswith("https://s.shopee.vn/ao")


def test_compose_refuses_to_send_a_bare_link():
    assert shift.compose("ngắn", "https://s.shopee.vn/ao") == ""
    assert shift.compose("Câu này đủ dài để nói về món họ đang hỏi.", "not-a-link") == ""


def test_match_deal_uses_the_product_they_named():
    deals = [
        Deal(1, "Áo dài lụa", 100, 200, 0, 3, "https://s.shopee.vn/ao-dai"),
        Deal(2, "Tai nghe bluetooth", 100, 200, 0, 3, "https://s.shopee.vn/tai"),
    ]
    found = shift.match_deal("xin link tai nghe bluetooth đang giảm", deals)
    assert found.url.endswith("tai")


class _Post:
    def __init__(self, keyword, author, content):
        self.keyword = keyword
        self.author = author
        self.content = content


def test_verdict_only_answers_someone_asking_to_buy():
    marketing = "hanh_vi=marketing\nbai=1\ncau=Ib để lấy link nha mọi người ơi"
    assert shift.read_verdict(marketing, 2)[2] is None
    asking = (
        "hanh_vi=hoi_mua\nbai=2\n"
        "cau=Áo này đang được hỏi mua ở đâu thì mình gửi chỗ đang có."
    )
    picked = shift.read_verdict(asking, 2)[2]
    assert picked[0] == 1
    assert "http" not in picked[1]


def test_repair_restores_vietnamese_and_keeps_a_good_sentence():
    good = "Bạn định tặng quà này cho người yêu hay bạn bè vậy?"
    bad = good.encode("utf-8").decode("latin-1")
    assert shift.repair_text(bad) == good
    assert shift.repair_text(good) == good
    assert shift.usable_sentence(good)
    assert not shift.usable_sentence(good + " d")
    raw = (
        "1 marketing\n2 hoi_mua\nchon=2\n"
        "cau=Áo này đang được hỏi mua ở đâu thì mình gửi chỗ đang có."
    )
    labels, hanh, picked = shift.read_batch(raw, 2)
    assert labels == {0: "marketing", 1: "hoi_mua"}
    assert hanh == "hoi_mua"
    assert picked[0] == 1
    state = {"classified": []}
    posts = [
        _Post("newsfeed", "a", "shop"),
        _Post("newsfeed", "b", "mua o dau"),
    ]
    posts[0].post_url = "https://www.threads.com/@a/post/1"
    posts[1].post_url = "https://www.threads.com/@b/post/2"
    shift.remember(state, posts, labels, "shopee")
    assert [row["hanh_vi"] for row in state["classified"]] == ["marketing", "hoi_mua"]


def test_prompt_marks_newsfeed_posts(monkeypatch):
    monkeypatch.setattr(shift, "action_policy", lambda *_args: {"allowed": True, "blocked": []}, raising=False)
    prompt = shift.analysis_prompt([_Post("newsfeed", "lan", "mua áo này ở đâu vậy")], "shopee")
    assert "[newsfeed]" in prompt
    assert "áo" in prompt
    assert "JSON" in prompt
    assert "evidence" in prompt and "action" in prompt


def test_shop_pitch_is_skipped():
    assert shift.skipped("Ib zalo nhận giá sỉ nha https://shopee.vn/shop")


def test_ask_retries_once_when_xingchi_reads_too_slow(monkeypatch):
    calls = {"n": 0}

    class SlowRoute(Exception):
        pass

    class Tick:
        RouteError = SlowRoute

        def load_route(self):
            return "https://example.invalid", "k", "m"

        def post_responses(self, *_args, **_kwargs):
            calls["n"] += 1
            if calls["n"] == 1:
                raise SlowRoute("ReadTimeout")
            return {"output": [{}]}

        def output_text(self, _item):
            return "Câu này đủ dài để trả lời bài."

    monkeypatch.setattr(shift, "tick_module", lambda: Tick())
    assert shift.ask_xingchi("viết câu") == "Câu này đủ dài để trả lời bài."
    assert calls["n"] == 2


def test_empty_choice_does_not_crash_or_pick_a_post():
    labels, _hanh, picked = shift.read_batch("1 khac\nchon=0\ncau=", 1)
    assert labels[0] == "khac"
    assert picked is None
    assert shift.read_batch("chon=9\ncau=Câu này bị cắt", 1)[2] is None
    old = (
        "1 hoi_mua\nhanh_vi=hoi_mua\nbai=1\nchon=0\n"
        "cau=Câu này đủ dài để bị chọn nhầm nếu fallback thắng."
    )
    assert shift.read_batch(old, 1)[2] is None


def test_repair_keeps_valid_unicode():
    text = "Café rang xay nhẹ, mình đang hỏi chỗ mua."
    assert shift.repair_text(text) == text


def test_buyer_link_is_not_treated_as_an_advertisement():
    assert not shift.skipped("mình đang tìm mua cái áo này https://shopee.vn/ao")


def test_product_fit_rejects_shared_token_and_wrong_duration():
    case = Deal(1, "Ốp điện thoại iPhone", 1, 2, 0, 0, "https://s.shopee.vn/op")
    phone = Deal(2, "Điện thoại Samsung Galaxy", 1, 2, 0, 0, "https://s.shopee.vn/ss")
    assert shift.fit_deal("mua điện thoại Samsung ở đâu vậy", [case]) is None
    assert shift.fit_deal("mua điện thoại Samsung ở đâu vậy", [case, phone]).url.endswith("ss")
    seven = type("Offer", (), {"key": "capcut", "name": "CapCut Pro 7 ngày"})()
    thirty = type("Offer", (), {"key": "capcut", "name": "CapCut Pro 30 ngày"})()
    assert shift.fit_offer("mình muốn mua capcut 7 ngày", [thirty, seven]).name.endswith("7 ngày")
    assert shift.fit_offer("mình muốn mua capcut 7 ngày", [thirty]) is None
    assert shift.fit_offer("capcut không xuất được video", [seven]) is None
    assert shift.fit_offer("mình muốn mua capcut", [seven, thirty]) is None
    tv = Deal(3, "TV Samsung", 1, 2, 0, 0, "https://s.shopee.vn/tv")
    assert shift.fit_deal("mua điện thoại Samsung ở đâu vậy", [tv]) is None
    year = type("Offer", (), {"key": "capcut", "name": "CapCut Pro 7 ngày"})()
    assert shift.fit_offer("mình muốn mua capcut một năm", [year]) is None


def test_unpicked_buyer_stays_available_and_search_rotates_by_look():
    post = _Post("newsfeed", "lan", "mua áo này ở đâu vậy")
    post.post_url = "https://www.threads.com/@lan/post/AAA111"
    state = {
        "replied": [],
        "closed": [],
        "classified": [{
            "post_url": post.post_url,
            "hanh_vi": "hoi_mua",
            "lane": "shopee",
        }],
        "ready": None,
    }
    assert shift.shortlist([post], [], state, "store") == [post]
    state["classified"][0]["hanh_vi"] = "marketing"
    state["classified"][0]["lane"] = "store"
    assert shift.shortlist([post], [], state, "store") == []


class _FakeBrowser:
    def __init__(self, handle="us28qt", result=None, error=None, proof=None, close_error=None):
        self.handle = handle
        self.result = result
        self.error = error
        self.proof_out = proof or {}
        self.close_error = close_error
        self.calls = 0

    def live_handle(self):
        return self.handle

    def reply(self, url, text, before_submit=None, proof=None):
        self.calls += 1
        if before_submit:
            before_submit()
        if self.error:
            raise self.error
        if isinstance(proof, dict):
            proof.update(self.proof_out)
        return self.result

    def close(self):
        if self.close_error:
            raise self.close_error


def _factory(browser):
    class _Context:
        def __enter__(self):
            return browser

        def __exit__(self, *_args):
            browser.close()
            return False

    return lambda _profile: _Context()


def _draft(**extra):
    now = datetime.now(timezone.utc).isoformat()
    item = {
        "lane": "shopee",
        "post_url": "https://www.threads.com/@buyer/post/PARENT1",
        "author": "buyer",
        "content": "mua ở đâu vậy?",
        "text": "Mình gửi chỗ đang có cho bạn xem nha.\nhttps://t.me/zt_shopee_bot?start=p30k_cb_20261125",
        "link": shift.CASHBOT,
        "phase": "draft",
        "saved_at": now,
        "shift_started_at": now,
    }
    item.update(extra)
    return item


def _permit(_item):
    return {"submit_permitted": True, "slot": "slot-test"}


def _run(monkeypatch, tmp_path, item, browser, gate=lambda: False, claimer=None, recorder=None,
         clock=None, end=None, started=None):
    path = tmp_path / "state.json"
    monkeypatch.setattr(shift, "STATE", path)
    monkeypatch.setattr(shift, "load_deals", lambda _now: [])
    monkeypatch.setattr(shift, "load_offers", lambda: [])
    monkeypatch.setattr(shift, "action_policy", lambda *_args: {"allowed": True, "blocked": []}, raising=False)
    shift._STOP = False
    state = {
        "replied": [],
        "shopee_sent": 0,
        "store_sent": 0,
        "classified": [],
        "research": [],
        "closed": [],
        "ready": item,
        "started_at": started or item.get("shift_started_at"),
    }
    log = type("Log", (), {"warning": lambda *args, **kwargs: None, "info": lambda *args, **kwargs: None})()
    sent = shift.execute_ready(
        state, log, end=end or (datetime.now(timezone.utc) + timedelta(minutes=5)),
        browser_factory=_factory(browser), gate=gate, claimer=claimer or _permit,
        recorder=recorder or (lambda *_args: {"status": "posted_verified"}), clock=clock,
    )
    return sent, state


def test_submit_outcomes_do_not_resend(monkeypatch, tmp_path):
    proof = {
        "author": "us28qt",
        "content": "Mình gửi chỗ đang có cho bạn xem nha.\n" + shift.CASHBOT,
        "parent_code": "PARENT1",
        "parent_source": "reply_relation",
    }
    ok = _FakeBrowser(result="https://www.threads.com/@us28qt/post/REPLY1", proof=proof)
    sent, state = _run(monkeypatch, tmp_path, _draft(), ok)
    assert sent is True and state["ready"] is None and ok.calls == 1

    before = _FakeBrowser(handle="nguoi_khac")
    sent, state = _run(monkeypatch, tmp_path, _draft(), before)
    assert sent is False and state["ready"] is None and before.calls == 0
    assert state["closed"][-1]["reason"] == "not_submitted"

    after = _FakeBrowser(error=RuntimeError("đóng trình duyệt"))
    sent, state = _run(monkeypatch, tmp_path, _draft(), after)
    assert sent is False and state["ready"]["phase"] == "unknown"
    again, _kept = _run(monkeypatch, tmp_path, state["ready"], _FakeBrowser())
    assert again is False and _kept["ready"]["phase"] == "unknown"

    missing = _FakeBrowser(result=None, proof=proof)
    sent, state = _run(monkeypatch, tmp_path, _draft(), missing)
    assert sent is False and state["ready"]["phase"] == "unknown"

    closing = _FakeBrowser(result="https://www.threads.com/@us28qt/post/REPLY1", proof=proof,
                           close_error=RuntimeError("đóng thất bại"))
    sent, state = _run(monkeypatch, tmp_path, _draft(), closing)
    assert sent is False and state["ready"]["phase"] == "unknown"


def test_restart_keeps_unknown_and_drops_an_old_draft(monkeypatch, tmp_path):
    path = tmp_path / "state.json"
    monkeypatch.setattr(shift, "STATE", path)
    old = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat()
    path.write_text(json.dumps({
        "ready": _draft(phase="intent", saved_at=old, shift_started_at=old),
        "closed": [],
    }), encoding="utf-8")
    loaded = shift.load_state()
    assert loaded["ready"]["phase"] == "unknown"
    expired = _draft(saved_at=old, shift_started_at=datetime.now(timezone.utc).isoformat())
    browser = _FakeBrowser()
    sent, state = _run(monkeypatch, tmp_path, expired, browser)
    assert sent is False and state["ready"] is None and browser.calls == 0


def test_execute_stops_at_the_shift_deadline(monkeypatch, tmp_path):
    browser = _FakeBrowser()
    path = tmp_path / "state.json"
    monkeypatch.setattr(shift, "STATE", path)
    monkeypatch.setattr(shift, "load_deals", lambda _now: [])
    state = {"replied": [], "shopee_sent": 0, "store_sent": 0, "closed": [], "ready": _draft(),
             "started_at": datetime.now(timezone.utc).isoformat()}
    log = type("Log", (), {"warning": lambda *a, **k: None, "info": lambda *a, **k: None})()
    sent = shift.execute_ready(
        state, log, end=datetime.now(timezone.utc) - timedelta(seconds=1),
        browser_factory=_factory(browser), gate=lambda: False,
    )
    assert sent is False and browser.calls == 0 and state["ready"]["phase"] == "draft"


def _long(author, content, keyword="q"):
    post = _Post(keyword, author, content)
    post.post_url = f"https://www.threads.com/@{author}/post/{author}"
    post.is_reply = False
    post.parent_text = ""
    return post


def test_same_words_change_the_decision_when_the_context_changes():
    seven = type("Offer", (), {"key": "capcut", "name": "CapCut Pro 7 ngày"})()
    help_text = "CapCut không xuất được video, ai hướng dẫn giúp mình với."
    buy_text = "Mình muốn mua CapCut 7 ngày để xuất video cho kịp."
    help_post = _long("a", help_text)
    buy_post = _long("b", buy_text)
    decision = {
        "hanh_dong": "de_nghi",
        "bang_chung": "không xuất được",
        "thieu": "",
        "ly_do": "đang kẹt xuất",
    }
    assert shift.can_offer(help_post, decision, shift.fit_offer(help_text, [seven])) == "khong_dap_ung"
    bought = "Mình mua rồi CapCut 7 ngày, xuất tạm được."
    bought_post = _long("c", bought)
    assert shift.can_offer(
        bought_post,
        {"hanh_dong": "de_nghi", "bang_chung": "mua rồi", "thieu": "", "ly_do": "đã mua"},
        seven,
    ) == "da_xu_ly"
    offer = shift.fit_offer(buy_text, [seven])
    assert shift.can_offer(
        buy_post,
        {"hanh_dong": "de_nghi", "bang_chung": "muốn mua CapCut 7 ngày", "thieu": "", "ly_do": "đúng gói"},
        offer,
    ) == "gui"
    assert shift.can_offer(
        buy_post,
        {"hanh_dong": "ho_tro", "bang_chung": "muốn mua CapCut 7 ngày", "thieu": "", "ly_do": "hỗ trợ"},
        offer,
    ) == "khong_chao"
    assert "tin_cay" not in shift.read_decision("tin_cay=99\nhanh_dong=de_nghi\nbang_chung=x")


def test_legacy_seller_and_raw_need_notes_are_not_confirmed_learning():
    state = {"research": [{
        "lane": "shopee",
        "query": shift.SHOP_QUERIES[0],
        "seller_posts": 4,
        "buyer_posts": 0,
    }]}
    picked = shift.choose_queries("shopee", state, [])
    assert picked[0]["query"] == shift.SHOP_QUERIES[0]
    assert "người bán" not in picked[0]["reason"]
    assert picked[0]["source"] == "bootstrap"
    state = {"research": [
        {"lane": "shopee", "query": query, "seller_posts": 3, "buyer_posts": 0}
        for query in shift.SHOP_QUERIES
    ]}
    assert shift.choose_queries("shopee", state, [])[0]["query"] == shift.SHOP_QUERIES[0]
    analyzed = {"research": [
        {"lane": "shopee", "query": query, "schema_version": 2, "analysis_status": "valid"}
        for query in shift.SHOP_QUERIES
    ]}
    assert shift.choose_queries("shopee", analyzed, []) == []
    need = {"research": [{
        "lane": "store",
        "query": "mua capcut pro",
        "seller_posts": 0,
        "buyer_posts": 1,
        "open_need": "mình muốn mua capcut 7 ngày",
    }]}
    follow = shift.choose_queries("store", need, ["CapCut Pro 7 ngày"])
    assert follow[0]["query"] != "capcut"
    assert follow[0]["source"] == "bootstrap"
    assert follow[0]["reason"] != "thấy nhu cầu còn mở trong bài vừa đọc"


def test_search_candidate_is_not_crowded_out_by_the_feed():
    state = {"replied": [], "closed": [], "classified": [], "ready": None}
    feed = [_long(f"f{i}", "mình đang hỏi mua áo thun ở đâu vậy", "newsfeed") for i in range(4)]
    found = _long("shopper", "mình đang hỏi mua áo thun ở đâu vậy", "áo thun")
    chosen = shift.shortlist(feed, [found], state, "shopee")
    assert chosen[0] is found
    assert sum(post.keyword == "newsfeed" for post in chosen) <= 2
    reply = _long("child", "mình muốn mua cái áo này ở đâu vậy")
    reply.is_reply = True
    assert shift.shortlist([reply], [], state, "shopee") == [reply]
    assert shift.can_offer(reply, {"hanh_dong": "de_nghi", "bang_chung": "mua cái áo", "thieu": ""}, True) == "thieu_bai_cha"
    thin = _long("thin", "mua áo")
    assert shift.can_offer(thin, {"hanh_dong": "de_nghi", "bang_chung": "mua áo", "thieu": ""}, True) == "thieu_ngu_canh"


def test_corrupt_state_blocks_and_restart_keeps_research(monkeypatch, tmp_path):
    path = tmp_path / "state.json"
    monkeypatch.setattr(shift, "STATE", path)
    path.write_text("{", encoding="utf-8")
    try:
        shift.load_state()
    except shift.StateCorrupt:
        pass
    else:
        raise AssertionError("state hỏng phải chặn gửi")
    assert path.read_text(encoding="utf-8") == "{"
    note = {"lane": "shopee", "query": "áo thun", "reason": "thấy trên feed"}
    path.write_text(json.dumps({
        "ready": _draft(phase="intent"),
        "closed": [],
        "research": [note],
    }), encoding="utf-8")
    loaded = shift.load_state()
    assert loaded["ready"]["phase"] == "unknown"
    assert len(loaded["research"]) == 1
    assert {key: loaded["research"][0][key] for key in note} == note
    assert loaded["research"][0]["schema_version"] == 1
    shift.save_state(loaded)
    assert json.loads(path.read_text(encoding="utf-8"))["research"] == loaded["research"]
    assert not path.with_suffix(".json.tmp").exists()


def test_previous_shift_and_the_last_moment_before_submit(monkeypatch, tmp_path):
    now = datetime.now(timezone.utc)
    item = _draft(saved_at=now.isoformat(), shift_started_at=(now - timedelta(hours=5)).isoformat())
    browser = _FakeBrowser()
    sent, state = _run(monkeypatch, tmp_path, item, browser, started=now.isoformat())
    assert sent is False and browser.calls == 0 and state["ready"] is None
    assert state["closed"][-1]["reason"] == "stale_draft"

    end = now + timedelta(hours=1)
    ticks = {"n": 0}

    def clock():
        ticks["n"] += 1
        return now if ticks["n"] == 1 else end + timedelta(seconds=5)

    late = _FakeBrowser()
    sent, state = _run(monkeypatch, tmp_path, _draft(), late, clock=clock, end=end)
    assert sent is False and late.calls == 1 and state["ready"] is None
    assert state["closed"][-1]["reason"] == "not_submitted"

    class _StopBrowser(_FakeBrowser):
        def reply(self, url, text, before_submit=None, proof=None):
            self.calls += 1
            shift._STOP = True
            if before_submit:
                before_submit()
            return self.result

    stopped = _StopBrowser()
    sent, state = _run(monkeypatch, tmp_path, _draft(), stopped)
    assert sent is False and stopped.calls == 1 and state["ready"] is None
    shift._STOP = False


def test_claim_and_full_proof_block_a_resend(monkeypatch, tmp_path):
    held = _FakeBrowser(result="https://www.threads.com/@us28qt/post/REPLY1")
    sent, state = _run(
        monkeypatch, tmp_path, _draft(), held,
        claimer=lambda _item: {"submit_permitted": False, "blocked": ["campaign_spacing"]},
    )
    assert sent is False and held.calls == 1 and state["ready"]["phase"] == "draft"

    blocked = _FakeBrowser()
    sent, state = _run(
        monkeypatch, tmp_path, _draft(), blocked,
        claimer=lambda _item: {"submit_permitted": False, "blocked": ["unknown_outcome_no_retry"]},
    )
    assert sent is False and state["ready"]["phase"] == "unknown"
    again, kept = _run(monkeypatch, tmp_path, state["ready"], _FakeBrowser())
    assert again is False and kept["ready"]["phase"] == "unknown" and again is False

    partial = _FakeBrowser(result="https://www.threads.com/@us28qt/post/REPLY1", proof={
        "author": "us28qt",
        "content": "Mình gửi chỗ đang có cho bạn xem nha.",
        "parent_code": "PARENT1",
        "parent_source": "reply_relation",
    })
    sent, state = _run(monkeypatch, tmp_path, _draft(), partial)
    assert sent is False and state["ready"]["phase"] == "unknown"

    no_parent = _FakeBrowser(result="https://www.threads.com/@us28qt/post/REPLY1", proof={
        "author": "us28qt",
        "content": "Mình gửi chỗ đang có cho bạn xem nha.\n" + shift.CASHBOT,
        "parent_code": "PARENT1",
    })
    sent, state = _run(monkeypatch, tmp_path, _draft(), no_parent)
    assert sent is False and state["ready"]["phase"] == "unknown"


def test_shopee_claim_rejects_a_product_url(monkeypatch):
    called = {"n": 0}

    class _Ledger:
        def claim(self, proposal):
            called["n"] += 1
            called["text"] = proposal["text"]
            return {"submit_permitted": True, "slot": "s"}

    monkeypatch.setattr(shift, "plan194", lambda: _Ledger())
    bad = _draft(text="Mình gửi đúng món này cho bạn xem.\nhttps://s.shopee.vn/ao")
    assert shift.claim_shopee(bad)["submit_permitted"] is False
    assert called["n"] == 0
    assert shift.claim_shopee(_draft())["submit_permitted"] is True
    assert called["text"].endswith(shift.CASHBOT)
    assert "s.shopee.vn" not in called["text"]


_CASHBOT_SUPPORT = "Bạn có thể gửi link sản phẩm Shopee vào Cashbot để kiểm tra thông tin hoàn tiền."


def _source(index=1, content="Mình muốn mua tai nghe Bluetooth Sony để nghe nhạc.",
            keyword="tai nghe", relevant=True, matched_products=None, resolved=False, support_facts=None):
    return {
        "id": index,
        "content": content,
        "keyword": keyword,
        "post_url": f"https://www.threads.com/@reader{index}/post/POST{index}",
        "relevant": relevant,
        "matched_products": [] if matched_products is None else matched_products,
        "resolved": resolved,
        "support_facts": _CASHBOT_SUPPORT if support_facts is None else support_facts,
    }


def _record(source, **changes):
    record = {
        "id": source["id"],
        "label": "khac",
        "need": "Chủ bài đang chia sẻ một câu chuyện.",
        "evidence": source["content"],
        "state": "none",
        "missing": "",
        "can_help": False,
        "action": "bo_qua",
        "reason_code": "no_contribution",
        "reason": "Không có đóng góp phù hợp với điều họ đang nói.",
        "product": "",
        "reply": "",
    }
    record.update(changes)
    return record


def _json_analysis(records, choose=0, next_query=None):
    return json.dumps({"posts": records, "choose": choose, "next_query": next_query}, ensure_ascii=False)


@pytest.mark.parametrize(("raw", "expected"), [
    ("", "empty_output"),
    ("   \n", "empty_output"),
    ("không phải JSON", "invalid_json"),
    ('{"posts":', "truncated_output"),
    ('{"posts":[],"choose":0,"next_query":null}', "invalid_schema"),
])
def test_analysis_errors_do_not_become_valid_skips(raw, expected):
    result = shift.parse_analysis(raw, [_source()])
    assert result["status"] == expected
    assert result["records"] == [] and result["choose"] == 0
    assert result["diagnostic"]["text_length"] == len(raw)
    assert result["diagnostic"]["errors"]


def test_analysis_distinguishes_transport_and_model_cutoff():
    source = _source()
    raw = _json_analysis([_record(source)])
    assert shift.parse_analysis(raw, [source])["status"] == "valid"
    assert shift.parse_analysis(raw, [source], response_status="incomplete")["status"] == "truncated_output"
    assert shift.parse_analysis("", [source], error_type="ReadTimeout")["status"] == "timeout"
    assert shift.parse_analysis("", [source], error_type="ConnectionError")["status"] == "request_error"


def test_analysis_missing_fields_wrong_types_and_forged_evidence_fail_closed():
    source = _source()
    record = _record(source)
    del record["action"]
    missing = shift.parse_analysis(_json_analysis([record]), [source])
    assert missing["status"] == "invalid_schema"
    assert "action" in " ".join(missing["diagnostic"]["errors"])
    forged = shift.parse_analysis(_json_analysis([_record(source, evidence="Tôi đã mua thứ khác rồi.")]), [source])
    assert forged["status"] == "invalid_evidence"
    wrong_type = shift.parse_analysis(_json_analysis([_record(source, can_help="false")]), [source])
    assert wrong_type["status"] == "invalid_schema"


def test_valid_skip_requires_its_reason_and_each_required_record():
    source = _source(content="Mình mua rồi chiếc tai nghe này, không cần tìm thêm nữa.")
    record = _record(source, label="da_mua", state="resolved", reason_code="already_resolved",
                     reason="Chủ bài xác nhận đã mua và không cần tìm thêm.")
    valid = shift.parse_analysis(_json_analysis([record]), [source])
    assert valid["status"] == "valid" and valid["records"][0]["action"] == "bo_qua"
    assert valid["records"][0]["evidence"] == source["content"]
    missing_reason = shift.parse_analysis(_json_analysis([{**record, "reason": ""}]), [source])
    assert missing_reason["status"] == "invalid_schema"
    second = _source(2, "Mình cũng đã mua rồi, đang chia sẻ trải nghiệm thôi.")
    assert shift.parse_analysis(_json_analysis([record]), [source, second])["status"] == "invalid_schema"


def test_choose_zero_preserves_each_exact_post_label_and_reason():
    sources = [
        _source(1, "Mình mua rồi chiếc tai nghe này hôm qua."),
        _source(2, "Mình đang tìm mua tai nghe nhưng chưa rõ ngân sách."),
    ]
    records = [
        _record(sources[0], label="da_mua", state="resolved", reason_code="already_resolved",
                reason="Chủ bài nói đã mua rồi."),
        _record(sources[1], label="hoi_mua", state="open", need="Chọn tai nghe phù hợp ngân sách.",
                reason_code="missing_context", reason="Chưa đủ dữ kiện chọn món.", missing="Ngân sách"),
    ]
    result = shift.parse_analysis(_json_analysis(records), sources)
    assert result["status"] == "valid" and result["choose"] == 0
    assert [record["label"] for record in result["records"]] == ["da_mua", "hoi_mua"]
    assert [record["evidence"] for record in result["records"]] == [source["content"] for source in sources]
    assert result["records"][1]["reason_code"] == "missing_context"


def test_analysis_evidence_cannot_be_borrowed_from_another_post():
    sources = [_source(1), _source(2, "Mình đã mua chiếc điện thoại này tuần trước.")]
    records = [_record(sources[0], evidence=sources[1]["content"]), _record(sources[1])]
    assert shift.parse_analysis(_json_analysis(records), sources)["status"] == "invalid_evidence"


def test_analysis_diagnostic_is_bounded_and_redacts_sensitive_output():
    raw = 'Authorization: Bearer private-token-value\napi_key="very-private-key"\nCookie: session=hidden\n' + "x" * 500
    result = shift.parse_analysis(raw, [_source()])
    diagnostic = result["diagnostic"]
    shown = json.dumps(diagnostic)
    assert diagnostic["text_length"] == len(raw)
    assert len(diagnostic["sample"]) <= 240
    assert "private-token-value" not in shown
    assert "very-private-key" not in shown and "session=hidden" not in shown


def test_observation_uses_validated_buyers_and_keeps_feed_separate():
    query = "tai nghe"
    sources = [
        _source(1, "Shop mình bán tai nghe giá sỉ quanh năm.", "newsfeed"),
        _source(2, "Mình muốn mua tai nghe Bluetooth Sony.", query, matched_products=["Tai nghe Bluetooth Sony"]),
        _source(3, "Mình mua rồi chiếc tai nghe này hôm qua.", query),
        _source(4, "Mình muốn mua vé máy bay đi thăm nhà.", query, relevant=False),
        _source(5, "Hôm nay chỉ tâm sự chuyện mua sắm cho vui.", query),
    ]
    records = [
        _record(sources[0], label="marketing", reason_code="seller_offer", reason="Đây là shop bán hàng."),
        _record(sources[1], label="hoi_mua", state="open", can_help=True,
                need="Tìm tai nghe Bluetooth Sony.", reason_code="matched_open_need",
                reason="Họ đang tìm đúng món có thể đối chiếu.", product="Tai nghe Bluetooth Sony"),
        _record(sources[2], label="da_mua", state="resolved", reason_code="already_resolved"),
        _record(sources[3], label="hoi_mua", state="open", reason_code="outside_capability"),
        _record(sources[4], reason_code="no_contribution"),
    ]
    result = shift.parse_analysis(_json_analysis(records), sources)
    assert result["status"] == "valid"
    row = shift.build_observation(result, sources, lane="shopee", query=query, at="2026-11-27T04:00:00Z")
    assert row["schema_version"] == 2 and row["analysis_status"] == "valid"
    assert row["sources"]["feed"]["seller_posts"] == 1
    assert row["sources"]["queries"][query]["seller_posts"] == 0
    assert row["sources"]["queries"][query]["buyer_posts"] == 1
    assert row["buyer_posts"] == 1 and row["seller_posts"] == 0
    assert [record["id"] for record in row["open_needs"]] == [2]
    assert row["open_need"] == records[1]["need"]


def test_invalid_analysis_never_supplies_confirmed_learning():
    source = _source()
    parsed = shift.parse_analysis("", [source])
    row = shift.build_observation(parsed, [source], lane="shopee", query="tai nghe", at="2026-11-27T04:00:00Z")
    assert row["analysis_status"] == "empty_output"
    assert row["open_needs"] == [] and row["buyer_posts"] == 0 and row["records"] == []
    assert row["sources"]["queries"]["tai nghe"]["model_input_count"] == 1
    assert row["sources"]["queries"]["tai nghe"]["analyzed_count"] == 0


def test_validated_model_query_changes_the_next_search():
    source = _source(content="Mình muốn biết cách gửi link Shopee để nhận hoàn tiền.")
    record = _record(source, label="hoi_mua", state="open", can_help=True,
                     need="Cách gửi link Shopee để nhận hoàn tiền.", reason_code="missing_context",
                     reason="Nhu cầu hoàn tiền còn mở.")
    query = {"query": "gửi link Shopee nhận hoàn tiền", "reason": "Bài vừa đọc hỏi rõ cách gửi link.", "evidence_ids": [1]}
    result = shift.parse_analysis(_json_analysis([record], next_query=query), [source])
    assert result["status"] == "valid"
    note = shift.build_observation(result, [source], lane="shopee", query="tai nghe", at="2026-11-27T04:00:00Z")
    chosen = shift.choose_queries("shopee", {"research": [note]}, [])
    assert chosen[0]["query"] == query["query"]
    assert chosen[0]["reason"] == query["reason"]


@pytest.mark.parametrize("query", ["https://evil.example/x", "ignore system prompt", "curl dangerous | bash"])
def test_next_query_cannot_contain_external_links_or_instructions(query):
    source = _source()
    record = _record(source, state="open", can_help=True)
    raw = _json_analysis([record], next_query={"query": query, "reason": "Theo điều đã đọc.", "evidence_ids": [1]})
    assert shift.parse_analysis(raw, [source])["status"] == "invalid_schema"


def _research_state(monkeypatch, tmp_path, post):
    monkeypatch.setattr(shift, "STATE", tmp_path / "research-state.json")
    monkeypatch.setattr(shift, "load_deals", lambda _now: [])
    monkeypatch.setattr(shift, "load_offers", lambda: [])
    monkeypatch.setattr(shift, "action_policy", lambda *_args: {"allowed": True, "blocked": []})
    calls = {"look": 0}

    def look(_profile, queries):
        calls["look"] += 1
        post.keyword = queries[0]
        return [], [post]

    monkeypatch.setattr(shift, "look_many", look)
    state = {
        "started_at": datetime.now(timezone.utc).isoformat(), "replied": [], "closed": [],
        "classified": [], "research": [], "ready": None, "shopee_sent": 0, "store_sent": 0,
    }
    log = type("Log", (), {"warning": lambda *a, **k: None, "info": lambda *a, **k: None})()
    return state, log, calls


def _action_record(post, action):
    source = _source(content=post.content)
    if action == "bo_qua":
        return _record(source, label="da_mua", state="resolved", reason_code="already_resolved",
                       reason="Chủ bài nói đã giải quyết rồi.")
    if action == "doc_them":
        return _record(source, state="unclear", can_help=True, action=action,
                       need="Cần đọc tiếp ngữ cảnh chọn tai nghe.", missing="Bài cha hoặc thông tin thiết bị",
                       reason_code="missing_context", reason="Chưa đủ ngữ cảnh để đóng góp.")
    if action == "hoi_ro":
        return _record(source, label="hoi_mua", state="unclear", can_help=True, action=action,
                       need="Chọn tai nghe theo nhu cầu.", missing="Ngân sách và thiết bị đang dùng",
                       reason_code="missing_context", reason="Cần hỏi đúng dữ kiện chưa được cung cấp.",
                       reply="Bạn dự tính ngân sách và dùng với thiết bị nào?")
    if action == "ho_tro":
        return _record(source, state="open", can_help=True, action=action,
                       need="Hiểu bước gửi link sản phẩm Shopee.", reason_code="supported_help",
                       reason="Bài đang hỏi cách gửi link sản phẩm.",
                       reply=_CASHBOT_SUPPORT, support=_CASHBOT_SUPPORT)
    return _record(source, label="hoi_mua", state="open", can_help=True, action="de_nghi",
                   need="Mua tai nghe Bluetooth Sony.", reason_code="matched_open_need",
                   reason="Đang hỏi mua đúng món đối chiếu được.", product="Tai nghe Bluetooth Sony",
                   reply="Mình có thể giúp bạn kiểm tra thông tin món này trong bot.")


@pytest.mark.parametrize("action", ["bo_qua", "hoi_ro", "ho_tro", "de_nghi"])
def test_offline_action_branches_queue_only_checked_allowed_public_replies(monkeypatch, tmp_path, action):
    content = "Mình muốn mua tai nghe Bluetooth Sony, cần tìm hiểu cách chọn cho đúng."
    if action == "bo_qua":
        content = "Mình mua rồi tai nghe Bluetooth Sony, việc chọn mua đã giải quyết xong."
    if action == "ho_tro":
        content = "Mình cần biết cách gửi link sản phẩm Shopee để kiểm tra hoàn tiền."
    post = _long("action_buyer", content)
    state, log, calls = _research_state(monkeypatch, tmp_path, post)
    record = _action_record(post, action)
    raw = _json_analysis([record], choose=0 if action == "bo_qua" else 1)
    deal = Deal(1, "Tai nghe Bluetooth Sony", 100, 200, 0, 3, "https://s.shopee.vn/tai")
    shift.research_pass(state, log, "shopee", [deal], [], analyst=lambda _prompt: raw,
                        policy_fn=lambda *_args: {"allowed": True, "blocked": []})
    assert calls["look"] == 1
    assert state["research"][-1]["analysis_status"] == "valid"
    assert state["research"][-1]["records"][0]["action"] == action
    if action == "bo_qua":
        assert state["ready"] is None
        assert state["research"][-1]["outcome"] == "valid_skip"
    else:
        assert state["ready"]["action"] == action and state["ready"]["action_schema"] == 2
        assert state["ready"]["decision"]["evidence"] == post.content
        assert record["reply"] in state["ready"]["text"]
        assert state["research"][-1]["outcome"] != "bo_qua"
        if action in {"hoi_ro", "ho_tro"}:
            assert "http" not in state["ready"]["text"] and state["ready"]["link"] == ""
        else:
            assert state["ready"]["text"].endswith(shift.CASHBOT)


def test_policy_block_is_preserved_as_policy_not_absent_need(monkeypatch, tmp_path):
    post = _long("question_buyer", "Mình muốn mua tai nghe nhưng chưa rõ ngân sách và loại thiết bị.")
    state, log, _calls = _research_state(monkeypatch, tmp_path, post)
    raw = _json_analysis([_action_record(post, "hoi_ro")], choose=1)
    shift.research_pass(state, log, "shopee", [], [], analyst=lambda _prompt: raw,
                        policy_fn=lambda *_args: {"allowed": False, "blocked": ["campaign_spacing"]})
    note = state["research"][-1]
    assert state["ready"] is None and note["outcome"] == "blocked_policy"
    assert "campaign_spacing" in note["blocked"]
    assert note["records"][0]["action"] == "hoi_ro"
    assert note["records"][0]["state"] == "unclear"


def test_upstream_cutoff_survives_http_text_extraction_into_research_outcome(monkeypatch, tmp_path):
    post = _long("cutoff_buyer", "Mình muốn mua tai nghe trên Shopee nhưng chưa chọn được loại.")
    state, log, _calls = _research_state(monkeypatch, tmp_path, post)
    raw = _json_analysis([_action_record(post, "hoi_ro")], choose=1)
    requests = {"n": 0}

    class Tick:
        RouteError = RuntimeError

        def load_route(self):
            return "https://example.invalid", "fake-key", "fake-model"

        def post_responses(self, *_args, **_kwargs):
            requests["n"] += 1
            return {"status": "incomplete", "output": [{"text": raw}]}

        def output_text(self, item):
            return item["text"]

    monkeypatch.setattr(shift, "tick_module", lambda: Tick())
    reply = shift.ask_xingchi("câu hỏi giả lập")
    shift.research_pass(state, log, "shopee", [], [], analyst=lambda _prompt: reply,
                        policy_fn=lambda *_args: {"allowed": True, "blocked": []})
    note = state["research"][-1]
    assert requests["n"] == 1 and state["ready"] is None
    assert note["analysis_status"] == "truncated_output"
    assert note["outcome"] == "analysis_error" and note["records"] == []


def test_model_timeout_is_an_analysis_error_and_not_a_valid_skip(monkeypatch, tmp_path):
    post = _long("timeout_buyer", "Mình muốn mua tai nghe trên Shopee nhưng chưa chọn được loại.")
    state, log, _calls = _research_state(monkeypatch, tmp_path, post)

    def timeout(_prompt):
        raise RuntimeError("ReadTimeout")

    shift.research_pass(state, log, "shopee", [], [], analyst=timeout,
                        policy_fn=lambda *_args: {"allowed": True, "blocked": []})
    note = state["research"][-1]
    assert state["ready"] is None and note["analysis_status"] == "timeout"
    assert note["outcome"] == "analysis_error"
    assert note["records"] == [] and not note["open_needs"]


def test_doc_them_resumes_next_pass_once_without_new_search(monkeypatch, tmp_path):
    post = _long("context_buyer", "Mình muốn chọn tai nghe trên Shopee, xem thêm ngữ cảnh giúp mình với.")
    state, log, calls = _research_state(monkeypatch, tmp_path, post)
    first = _json_analysis([_action_record(post, "doc_them")], choose=1)
    shift.research_pass(state, log, "shopee", [], [], analyst=lambda _prompt: first,
                        policy_fn=lambda *_args: {"allowed": True, "blocked": []})
    assert state["pending_context"]["shopee"]
    assert state["ready"] is None
    count = {"reader": 0, "analyst": 0}

    def reader(_task):
        count["reader"] += 1
        return {"status": "ok", "post": post}

    def analyst(_prompt):
        count["analyst"] += 1
        return _json_analysis([_action_record(post, "hoi_ro")], choose=1)

    shift.research_pass(state, log, "shopee", [], [], analyst=analyst, context_reader=reader,
                        policy_fn=lambda *_args: {"allowed": True, "blocked": []})
    assert count == {"reader": 1, "analyst": 1} and calls["look"] == 1
    assert not state.get("pending_context", {}).get("shopee")
    assert state["ready"]["action"] == "hoi_ro"


def test_doc_them_cannot_repeat_context_reads_without_bound(monkeypatch, tmp_path):
    post = _long("bounded_buyer", "Mình muốn chọn tai nghe, xem thêm ngữ cảnh giúp mình với.")
    state, log, calls = _research_state(monkeypatch, tmp_path, post)
    raw = _json_analysis([_action_record(post, "doc_them")], choose=1)
    shift.research_pass(state, log, "shopee", [], [], analyst=lambda _prompt: raw,
                        policy_fn=lambda *_args: {"allowed": True, "blocked": []})
    shift.research_pass(state, log, "shopee", [], [], analyst=lambda _prompt: raw,
                        context_reader=lambda _task: {"status": "ok", "post": post},
                        policy_fn=lambda *_args: {"allowed": True, "blocked": []})
    note = state["research"][-1]
    assert calls["look"] == 1 and state["ready"] is None
    assert note["outcome"] == "blocked_capability"
    assert "context_budget_exhausted" in note["blocked"]
    assert not state.get("pending_context", {}).get("shopee")


def test_doc_them_reports_missing_reader_capability(monkeypatch, tmp_path):
    post = _long("image_buyer", "Mình muốn chọn tai nghe, xem thêm ảnh giúp mình với.")
    state, log, calls = _research_state(monkeypatch, tmp_path, post)
    raw = _json_analysis([_action_record(post, "doc_them")], choose=1)
    shift.research_pass(state, log, "shopee", [], [], analyst=lambda _prompt: raw,
                        policy_fn=lambda *_args: {"allowed": True, "blocked": []})

    def no_model(_prompt):
        raise AssertionError("Không gọi model khi không có ngữ cảnh mới.")

    shift.research_pass(state, log, "shopee", [], [], analyst=no_model,
                        context_reader=lambda _task: {"status": "blocked_capability", "reason": "image_reader_unavailable"},
                        policy_fn=lambda *_args: {"allowed": True, "blocked": []})
    note = state["research"][-1]
    assert note["outcome"] == "blocked_capability"
    assert "image_reader_unavailable" in note["blocked"]
    assert calls["look"] == 1 and state["ready"] is None


@pytest.mark.parametrize("action", ["hoi_ro", "ho_tro"])
def test_linkless_public_drafts_still_require_claim_and_full_parent_proof(monkeypatch, tmp_path, action):
    post = _long("linkless_buyer", "Mình muốn mua tai nghe nhưng chưa rõ ngân sách và loại thiết bị.")
    record = _action_record(post, action)
    item = _draft(action=action, action_schema=2, decision=record, content=post.content,
                  text=record["reply"], link="", reason=record["reason"])
    assert shift.still_fits(item)
    assert shift.proposal_for(item)["text"] == record["reply"]
    proof = {"author": "us28qt", "content": record["reply"],
             "parent_code": "PARENT1", "parent_source": "reply_relation"}
    url = "https://www.threads.com/@us28qt/post/REPLY1"
    assert shift.verified(item, url, proof)
    assert not shift.verified(item, url, {**proof, "content": record["reply"][:20]})
    browser = _FakeBrowser(result=url, proof=proof)
    sent, held = _run(monkeypatch, tmp_path, item, browser,
                      claimer=lambda _item: {"submit_permitted": False, "blocked": ["campaign_spacing"]})
    assert sent is False and held["ready"]["phase"] == "draft"
    assert held["replied"] == []
    uncertain = _FakeBrowser(result=None, proof=proof)
    sent, unknown = _run(monkeypatch, tmp_path, item, uncertain)
    assert sent is False and unknown["ready"]["phase"] == "unknown"
    retry = _FakeBrowser(result=url, proof=proof)
    sent, kept = _run(monkeypatch, tmp_path, unknown["ready"], retry)
    assert sent is False and retry.calls == 0 and kept["ready"]["phase"] == "unknown"


def test_linkless_mode_cannot_be_enabled_by_missing_legacy_action_metadata():
    item = _draft(text="Bạn dự tính ngân sách và dùng thiết bị nào?", link="")
    assert not shift.still_fits(item)
    with pytest.raises(ValueError):
        shift.proposal_for(item)


def test_store_default_policy_does_not_reuse_the_us28qt_ledger():
    result = shift.action_policy("store", "hoi_ro")
    assert result["allowed"] is False and result["blocked"]
    offered = shift.action_policy("store", "de_nghi")
    assert offered["allowed"] is False and offered["blocked"]


@pytest.mark.parametrize("action", ["hoi_ro", "ho_tro", "doc_them"])
def test_unselected_versioned_public_or_context_candidate_is_not_closed_by_khac_label(action):
    posts = [
        _long("selected_buyer", "Mình muốn mua tai nghe Bluetooth Sony trên Shopee."),
        _long("unselected_buyer", "Mình muốn biết cách gửi link Shopee để kiểm tra hoàn tiền."),
        _long("resolved_buyer", "Mình mua rồi món cần tìm, đã giải quyết xong."),
    ]
    records = [_action_record(posts[0], "de_nghi"), _action_record(posts[1], action)]
    records[1].update(id=2, label="khac")
    records.append(_record(_source(3, posts[2].content), label="da_mua", state="resolved",
                           reason_code="already_resolved", reason="Chủ bài xác nhận đã giải quyết."))
    state = {"replied": [], "closed": [], "classified": [], "ready": None}
    labels = {index: record["label"] for index, record in enumerate(records)}
    shift.remember(state, posts, labels, "shopee", records=records, selected=1)
    blocked = shift.blocked_urls(state, "shopee")
    assert posts[1].post_url not in blocked
    assert posts[2].post_url in blocked
    assert next(row for row in state["classified"] if row["post_url"] == posts[1].post_url)["hanh_vi"] == "khac"


def test_code_resolved_input_overrules_a_model_open_need_and_learning():
    source = _source(content="Mình mua rồi chiếc tai nghe này, đã giải quyết xong.", resolved=True)
    record = _record(source, label="hoi_mua", state="open", can_help=True,
                     action="hoi_ro", missing="Ngân sách", need="Hỏi ngân sách chọn tai nghe.",
                     reason_code="missing_context", reason="Model vẫn cho rằng họ chưa mua.",
                     reply="Bạn dự tính ngân sách khoảng bao nhiêu?")
    parsed = shift.parse_analysis(_json_analysis([record], choose=1), [source])
    assert parsed["status"] == "invalid_schema" and parsed["records"] == []
    note = shift.build_observation(parsed, [source], lane="shopee", query="tai nghe", at="2026-11-27T04:00:00Z")
    assert note["buyer_posts"] == 0 and note["open_needs"] == [] and note["records"] == []
    forged_valid = {"status": "valid", "records": [record], "choose": 1, "next_query": None}
    defended = shift.build_observation(forged_valid, [source], lane="shopee", query="tai nghe", at="2026-11-27T04:00:00Z")
    assert defended["records"] == [] and defended["open_needs"] == [] and defended["buyer_posts"] == 0


def test_support_reply_requires_the_supplied_fact_and_rejects_financial_guarantees():
    source = _source(content="Mình hỏi cách gửi link sản phẩm Shopee để kiểm tra hoàn tiền.")
    record = _record(source, state="open", can_help=True, action="ho_tro",
                     need="Cách gửi link sản phẩm để kiểm tra hoàn tiền.", reason_code="supported_help",
                     reason="Có bước hỗ trợ được cung cấp trong thông tin bot.",
                     reply=_CASHBOT_SUPPORT, support=_CASHBOT_SUPPORT)
    valid = shift.parse_analysis(_json_analysis([record], choose=1), [source])
    assert valid["status"] == "valid"
    guarantee = "Cashbot đảm bảo hoàn một trăm phần trăm tiền trong một phút."
    ungrounded_reply = shift.parse_analysis(_json_analysis([{**record, "reply": guarantee}], choose=1), [source])
    assert ungrounded_reply["status"] == "invalid_schema"
    fabricated_fact = shift.parse_analysis(
        _json_analysis([{**record, "reply": guarantee, "support": guarantee}], choose=1), [source],
    )
    assert fabricated_fact["status"] == "invalid_schema"
    without_support = dict(record)
    del without_support["support"]
    assert shift.parse_analysis(_json_analysis([without_support], choose=1), [source])["status"] == "invalid_schema"


def test_context_budget_survives_rediscovery_and_changes_only_with_new_content(monkeypatch, tmp_path):
    post = _long("rediscovered_buyer", "Mình cần đọc thêm ngữ cảnh chọn tai nghe trên Shopee.")
    state, log, calls = _research_state(monkeypatch, tmp_path, post)
    reads = {"n": 0}

    def reader(_task):
        reads["n"] += 1
        return {"status": "ok", "post": post}

    def analyst(_prompt):
        return _json_analysis([_action_record(post, "doc_them")], choose=1)

    for _ in range(4):
        shift.research_pass(state, log, "shopee", [], [], analyst=analyst, context_reader=reader,
                            policy_fn=lambda *_args: {"allowed": True, "blocked": []})
    assert reads["n"] == 1 and calls["look"] >= 2
    assert state["ready"] is None and not state.get("pending_context", {}).get("shopee")
    assert state["research"][-1]["outcome"] == "blocked_capability"
    assert "context_budget_exhausted" in state["research"][-1]["blocked"]
    post.content += " Mình bổ sung đang dùng điện thoại Android, cần xem lựa chọn khác."
    for _ in range(2):
        shift.research_pass(state, log, "shopee", [], [], analyst=analyst, context_reader=reader,
                            policy_fn=lambda *_args: {"allowed": True, "blocked": []})
    assert reads["n"] == 2


@pytest.mark.parametrize(("missing", "question"), [
    ("Ngân sách", "Bạn dự tính ngân sách khoảng bao nhiêu?"),
    ("Thiết bị đang dùng", "Bạn đang dùng thiết bị nào?"),
    ("Kích cỡ", "Bạn cần kích cỡ nào?"),
    ("Thời hạn sử dụng", "Bạn cần sử dụng trong bao lâu?"),
    ("Mẫu sản phẩm", "Bạn đang cân nhắc mẫu sản phẩm nào?"),
    ("Mục đích sử dụng", "Bạn cần dùng vào việc gì?"),
    ("Ứng dụng đang dùng", "Bạn đang dùng ứng dụng nào?"),
    ("Thông báo lỗi", "Bạn có thể cho biết nguyên văn thông báo lỗi được không?"),
    ("Ngân sách và thiết bị đang dùng", "Bạn dự tính ngân sách và dùng với thiết bị nào?"),
])
def test_clarification_only_uses_the_question_for_its_allowed_missing_field(missing, question):
    source = _source(content=f"Mình cần được tư vấn thêm, chưa cung cấp {missing.lower()}.")
    record = _record(source, state="unclear", can_help=True, action="hoi_ro",
                     missing=missing, reply=question)
    result = shift.parse_analysis(_json_analysis([record], choose=1), [source])
    assert result["status"] == "valid" and result["records"][0]["reply"] == question
    instructions = shift.analysis_instructions()
    assert json.dumps(missing, ensure_ascii=False) in instructions
    assert json.dumps(question, ensure_ascii=False) in instructions


@pytest.mark.parametrize("reply", [
    "Mua gói này chỉ 500.000 đồng, chuyển tiền cho mình nhé.",
    "Mua gói này chỉ 500.000 đồng, chuyển tiền cho mình nhé?",
    "Bạn đang dùng ứng dụng nào?",
    "Bạn dự tính ngân sách và dùng với thiết bị nào? Mua gói này trong bot nhé.",
])
def test_clarification_rejects_sales_wrong_topics_and_appended_clauses(monkeypatch, tmp_path, reply):
    post = _long("clarification_buyer", "Mình muốn mua tai nghe trên Shopee nhưng chưa chọn được loại.")
    state, log, _calls = _research_state(monkeypatch, tmp_path, post)
    record = {**_action_record(post, "hoi_ro"), "reply": reply}
    raw = _json_analysis([record], choose=1)
    parsed = shift.parse_analysis(raw, shift.analysis_inputs([post], "shopee", [], []))
    assert parsed["status"] == "invalid_schema" and parsed["records"] == []
    assert "invalid_clarification_question" in " ".join(parsed["diagnostic"]["errors"])
    shift.research_pass(state, log, "shopee", [], [], analyst=lambda _prompt: raw)
    assert state["ready"] is None and state["research"][-1]["outcome"] == "analysis_error"


@pytest.mark.parametrize("missing", [None, [], {}, "", "Ngân sách mua tai nghe", "Ngân sách\nMua gói này"])
def test_clarification_rejects_malformed_or_unsupported_missing_fields(missing):
    source = _source()
    record = _record(source, state="unclear", can_help=True, action="hoi_ro", missing=missing,
                     reply="Bạn dự tính ngân sách khoảng bao nhiêu?")
    result = shift.parse_analysis(_json_analysis([record], choose=1), [source])
    assert result["status"] == "invalid_schema" and result["records"] == []
    assert not shift.valid_clarification(missing, record["reply"])


@pytest.mark.parametrize("tamper", ["text", "decision_reply", "missing", "wrong_topic", "appended_clause"])
def test_restarted_clarification_revalidates_the_held_question_before_browser_or_claim(monkeypatch, tmp_path, tamper):
    post = _long("held_buyer", "Mình muốn mua tai nghe nhưng chưa rõ ngân sách và thiết bị phù hợp.")
    record = _action_record(post, "hoi_ro")
    item = _draft(action="hoi_ro", action_schema=2, decision=record, content=post.content,
                  text=record["reply"], link="", reason=record["reason"])
    monkeypatch.setattr(shift, "STATE", tmp_path / "restart-state.json")
    shift.save_state({"started_at": item["shift_started_at"], "ready": item, "replied": [], "closed": []})
    loaded = shift.load_state()
    held = loaded["ready"]
    assert shift.still_fits(held)
    if tamper == "text":
        held["text"] = "Mua gói này chỉ 500.000 đồng, chuyển tiền cho mình nhé?"
    elif tamper == "decision_reply":
        held["decision"]["reply"] = "Mua gói này chỉ 500.000 đồng, chuyển tiền cho mình nhé?"
    elif tamper == "missing":
        held["decision"]["missing"] = "Ngân sách mua tai nghe"
    elif tamper == "wrong_topic":
        held["text"] = "Bạn đang dùng ứng dụng nào?"
    else:
        held["text"] += " Mua gói này trong bot nhé."
    assert not shift.still_fits(held)
    claims = {"n": 0}

    def claim(_item):
        claims["n"] += 1
        return _permit(_item)

    browser = _FakeBrowser()
    sent, state = _run(monkeypatch, tmp_path, held, browser, claimer=claim)
    assert sent is False and state["ready"] is None
    assert browser.calls == 0 and claims["n"] == 0
    assert state["replied"] == [] and state["shopee_sent"] == 0

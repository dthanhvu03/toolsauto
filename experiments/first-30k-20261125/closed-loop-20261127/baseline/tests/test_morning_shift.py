"""Ca sáng: câu chữ và link. Không mở trình duyệt, không gọi Xingchi."""
import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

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


def test_prompt_marks_newsfeed_posts():
    prompt = shift.analysis_prompt([_Post("newsfeed", "lan", "mua áo này ở đâu vậy")], "shopee")
    assert "[newsfeed]" in prompt
    assert "áo" in prompt
    assert "hanh_dong=" in prompt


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
    from toolsauto.features.threads.growth.content import Deal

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


def test_seller_heavy_query_changes_the_next_search_and_then_stops():
    state = {"research": [{
        "lane": "shopee",
        "query": shift.SHOP_QUERIES[0],
        "seller_posts": 4,
        "buyer_posts": 0,
    }]}
    picked = shift.choose_queries("shopee", state, [])
    assert picked[0]["query"] != shift.SHOP_QUERIES[0]
    assert "người bán" in picked[0]["reason"]
    state = {"research": [
        {"lane": "shopee", "query": query, "seller_posts": 3, "buyer_posts": 0}
        for query in shift.SHOP_QUERIES
    ]}
    assert shift.choose_queries("shopee", state, []) == []
    need = {"research": [{
        "lane": "store",
        "query": "mua capcut pro",
        "seller_posts": 0,
        "buyer_posts": 1,
        "open_need": "mình muốn mua capcut 7 ngày",
    }]}
    follow = shift.choose_queries("store", need, ["CapCut Pro 7 ngày"])
    assert follow[0]["query"] == "capcut"
    assert "nhu cầu" in follow[0]["reason"]


def test_search_candidate_is_not_crowded_out_by_the_feed():
    state = {"replied": [], "closed": [], "classified": [], "ready": None}
    feed = [_long(f"f{i}", "mình đang hỏi mua áo thun ở đâu vậy", "newsfeed") for i in range(4)]
    found = _long("shopper", "mình đang hỏi mua áo thun ở đâu vậy", "áo thun")
    chosen = shift.shortlist(feed, [found], state, "shopee")
    assert chosen[0] is found
    assert sum(post.keyword == "newsfeed" for post in chosen) <= 2
    reply = _long("child", "mình muốn mua cái áo này ở đâu vậy")
    reply.is_reply = True
    assert shift.shortlist([reply], [], state, "shopee") == []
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
    assert loaded["research"] == [note]
    shift.save_state(loaded)
    assert json.loads(path.read_text(encoding="utf-8"))["research"] == [note]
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

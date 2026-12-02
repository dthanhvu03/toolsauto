"""PLAN-201 phase5A: no-network publication fences and browser proof contracts."""

from datetime import datetime, timedelta, timezone
import sqlite3
from types import SimpleNamespace

import pytest

from app.features.threads.growth import browser as driver
from app.features.threads.growth.config import ABVariant
from app.features.threads.growth.public_actions import PublicationGate, PublicActionPublisher, strict_public_proof
from app.features.threads.growth.social_storage import SocialStorage, text_sha256
from app.features.threads.growth.storage import GrowthStorage


NOW = datetime(2026, 11, 29, 12, 20, tzinfo=timezone(timedelta(hours=7)))
PARENT_URL = "https://www.threads.com/@alice/post/PARENT"
SLOT = "2026-11-29 11:45"
COPY = "Góp thêm một chi tiết cụ thể, đúng ngữ cảnh này."


@pytest.fixture
def stores(tmp_path):
    native = GrowthStorage(tmp_path / "growth.sqlite")
    social = SocialStorage(native.db_path)
    social.initialize_schema()
    return social, native


def prepared(stores, key="a", *, lane="opener", projection=None, account="us28qt", slot=SLOT):
    social, native = stores
    text = COPY + " " + key
    ref = None
    with sqlite3.connect(native.db_path) as conn:
        if projection == "growth":
            cur = conn.execute("INSERT INTO growth_posts(thread_id,post_url,author,content,target_bot,variant,suggested_reply,actual_reply,status,created_at,account) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                               ("PARENT" + key,PARENT_URL,"alice","public context","cashbot","A",text,text,"approved",NOW.isoformat(),account))
            ref = "growth_posts:" + str(cur.lastrowid)
        elif projection == "own":
            cur = conn.execute("INSERT INTO own_posts(slot,kind,ref,text,status,created_at,account) VALUES(?,?,?,?,?,?,?)",
                               (slot,"editorial","",text,"approved",NOW.isoformat(),account))
            ref = "own_posts:" + str(cur.lastrowid)
        elif projection == "followup":
            parent = conn.execute("INSERT INTO growth_posts(thread_id,post_url,author,content,target_bot,variant,suggested_reply,status,created_at,account) VALUES(?,?,?,?,?,?,?,?,?,?)",
                                  ("ROOT" + key,PARENT_URL,"alice","context","cashbot","A","old","pending",NOW.isoformat(),account))
            cur = conn.execute("INSERT INTO followups(code,growth_post_id,author,comment,post_url,reply_text,status,created_at) VALUES(?,?,?,?,?,?,?,?)",
                               ("IN"+key,parent.lastrowid,"alice","incoming",PARENT_URL,text,"approved",NOW.isoformat()))
            ref = "followups:" + str(cur.lastrowid)
    bindings = {name:text_sha256(name+key) for name in ["context_sha256","voice_sha256","policy_sha256"]}
    bindings["draft_sha256"] = text_sha256(text)
    action = social.create_action(key,account=account,lane=lane,text=text,bindings=bindings,
        parent_thread=None if lane=="original" else "PARENT",root_thread=None if lane=="original" else "ROOT",
        slot=slot if lane=="original" else None,native_ref=ref,receipt={"target_url":PARENT_URL},now=NOW)
    assert social.approve_action(key,bindings=bindings,now=NOW)
    return action


def raw_proof(action, *, original=False):
    code = "NEW_" + action["action_key"]
    url = f"https://www.threads.com/@{action['account']}/post/{code}"
    value = dict(author=action["account"],content=action["text"],thread_id=code,post_url=url,
                 parent_code=None if original else action["parent_thread"],parent_source="reply_relation",
                 is_original=original,submit_attempted=True,submitted_at=action["submitted_at"],
                 observed_at=NOW.isoformat())
    if original:
        snapshot=action["proof"]
        value.update(created_at=NOW.isoformat(),baseline_ids=snapshot["baseline_ids"],
                     baseline_read=snapshot["baseline_read"],baseline_read_at=snapshot["baseline_read_at"],
                     fresh=True,source="response_payload")
    return value


class Driver:
    def __init__(self, social, *, mode="ok", change=None, identity=None):
        self.social,self.mode,self.change = social,mode,change
        self.identity = iter(identity or ["us28qt","us28qt"])
        self.clicks,self.composes,self.live_reads = 0,0,0
        self.snapshots = []

    def live_handle(self):
        self.live_reads += 1
        return next(self.identity)

    def _send(self,text,*,before_submit,proof,original=False):
        self.composes += 1
        proof.update(submit_attempted=False)
        if original:
            proof.update(baseline_ids=["OLD_BASELINE"], baseline_read=True,
                         baseline_read_at=NOW.isoformat())
        if self.mode == "before_hook":
            raise ValueError("composer failure")
        if self.mode != "skip_hook":
            before_submit()
        if self.mode == "double_hook":
            before_submit()
        if self.mode == "no_submit":
            raise ValueError("button disappeared before any click")
        proof["submit_attempted"] = True
        self.clicks += 1
        action = self.social.get_action("a")
        self.snapshots.append(action)
        if action["native_ref"]:
            table,row = action["native_ref"].split(":")
            with sqlite3.connect(self.social.db_path) as conn:
                status=conn.execute(f"SELECT status FROM {table} WHERE id=?",(row,)).fetchone()[0]
            assert status == "submitting"
        if self.mode == "timeout":
            raise TimeoutError("possible successful click")
        if self.mode == "interrupt":
            raise KeyboardInterrupt()
        if self.mode == "exit":
            raise SystemExit(3)
        evidence = raw_proof(action,original=original)
        if self.change:
            evidence.update(self.change)
        proof.update(evidence)
        return evidence.get("post_url")

    def reply(self,url,text,*,before_submit,proof):
        assert url == PARENT_URL
        return self._send(text,before_submit=before_submit,proof=proof)

    def create_post(self,text,*,before_submit,proof):
        return self._send(text,before_submit=before_submit,proof=proof,original=True)


def publish(social,action,browser,**updates):
    args=dict(account=action["account"],bindings=action["bindings"],identity_account=action["account"],
              role_allowed=True,enabled=True,quiet=False,
              preflight=lambda row:PublicationGate(True,row["bindings"],row["account"],True,True,False))
    args.update(updates)
    return PublicActionPublisher(social,now=lambda:NOW).publish(action["action_key"],browser,**args)


@pytest.mark.parametrize("lane,projection",[("opener",None),("acquisition","growth"),("followup","followup"),("original","own")])
def test_real_sqlite_fences_ledger_and_projection_before_click_and_finishes_both(stores,lane,projection):
    social,native=stores
    action=prepared(stores,lane=lane,projection=projection)
    browser=Driver(social)
    result=publish(social,action,browser)
    assert result.status == "posted" and result.submitted and browser.clicks == 1
    assert browser.snapshots[0]["state"] == "submitting" and browser.live_reads == 2
    saved=social.get_action("a")
    assert saved["proof"]["verified"] is True and saved["proof"]["draft_sha256"] == action["draft_sha256"]
    assert not social.unsettled("us28qt")
    if action["native_ref"]:
        table,row=action["native_ref"].split(":")
        with sqlite3.connect(native.db_path) as conn:
            assert conn.execute(f"SELECT status FROM {table} WHERE id=?",(row,)).fetchone()[0] == ("answered" if table=="followups" else "posted")
    assert publish(social,action,browser).status == "held" and browser.clicks == 1


@pytest.mark.parametrize("which",["policy","bindings","identity","role","enabled","quiet"])
def test_fresh_second_preflight_or_live_identity_can_stop_before_claim(stores,which):
    social,_=stores
    action=prepared(stores)
    browser=Driver(social,identity=["us28qt","other"] if which=="identity" else None)
    calls=[]
    def gate(row):
        calls.append(row)
        data=dict(allowed=True,bindings=row["bindings"],identity_account="us28qt",role_allowed=True,enabled=True,quiet=False)
        if len(calls)==2:
            if which=="policy": data.update(allowed=False,reason="new_blocked_topic")
            elif which=="bindings": data["bindings"]={**row["bindings"],"voice_sha256":text_sha256("changed")}
            elif which=="role": data["role_allowed"]=False
            elif which=="enabled": data["enabled"]=False
            elif which=="quiet": data["quiet"]=True
        return data
    result=publish(social,action,browser,preflight=gate)
    assert result.status == "held" and browser.clicks == 0 and len(calls)==2
    assert social.get_action("a")["state"] == "approved" and not social.unsettled("us28qt")


@pytest.mark.parametrize("change,reason",[(dict(preflight=None),"preflight_required"),(dict(enabled=False),"authorization"),
    (dict(enabled=1),"authorization"),(dict(role_allowed=1),"authorization"),(dict(quiet=0),"authorization"),
    (dict(identity_account="other"),"identity"),(dict(target_url="https://www.threads.com/@alice/post/OTHER"),"parent_url_mismatch")])
def test_missing_callback_or_initial_gates_never_compose(stores,change,reason):
    social,_=stores;action=prepared(stores);browser=Driver(social)
    result=publish(social,action,browser,**change)
    assert result.reason==reason and browser.composes==0 and browser.clicks==0


@pytest.mark.parametrize("mode,expected",[("before_hook","held"),("no_submit","failed_before_submit"),
    ("timeout","unconfirmed"),("double_hook","failed_before_submit")])
def test_pre_click_and_ambiguous_failures_are_distinct_and_never_auto_retry(stores,mode,expected):
    social,_=stores;action=prepared(stores);browser=Driver(social,mode=mode)
    result=publish(social,action,browser)
    assert result.status==expected
    assert social.get_action("a")["state"] == ("approved" if expected=="held" else expected)
    if expected!="held":
        again=Driver(social)
        assert publish(social,action,again).status == "held" and again.clicks==again.composes==0
    if expected=="failed_before_submit":
        assert social.approve_action("a",bindings=action["bindings"],now=NOW)
        assert publish(social,action,Driver(social)).status=="posted"


@pytest.mark.parametrize("mode,exception",[("interrupt",KeyboardInterrupt),("exit",SystemExit)])
def test_process_interrupt_after_possible_click_persists_unknown_hold(stores,mode,exception):
    social,_=stores;action=prepared(stores);browser=Driver(social,mode=mode)
    with pytest.raises(exception):publish(social,action,browser)
    assert browser.clicks==1 and social.get_action("a")["state"]=="unconfirmed"
    assert SocialStorage(social.db_path).unsettled("us28qt")


@pytest.mark.parametrize("native_kind,status",[("growth","unconfirmed"),("growth","unknown"),("own","unknown"),("followup","submitting")])
@pytest.mark.parametrize("lane",["opener","original","legacy_followup"])
def test_legacy_unknown_2622_blocks_every_lane_even_flags_off(stores,native_kind,status,lane):
    social,native=stores
    with sqlite3.connect(native.db_path) as conn:
        conn.execute("INSERT INTO growth_posts(id,thread_id,post_url,author,content,target_bot,variant,suggested_reply,status,created_at,account) VALUES(2622,'OLD',?,'old','old','cashbot','A','old',?,?,NULL)",
                     (PARENT_URL,status if native_kind=="growth" else "pending",(NOW-timedelta(days=30)).isoformat()))
        if native_kind=="own":conn.execute("INSERT INTO own_posts(slot,kind,text,status,created_at) VALUES('2026-10-29 11:45','old','old',?,?)",(status,NOW.isoformat()))
        if native_kind=="followup":conn.execute("INSERT INTO followups(code,growth_post_id,author,comment,post_url,status,created_at) VALUES('OLD_REPLY',2622,'old','old',?,?,?)",(PARENT_URL,status,NOW.isoformat()))
        before=conn.execute("SELECT * FROM growth_posts WHERE id=2622").fetchone()
    action=prepared(stores,lane=lane);browser=Driver(social)
    result=publish(social,action,browser,enabled=False)
    assert result.reason=="unsettled" and browser.composes==browser.clicks==0
    with sqlite3.connect(native.db_path) as conn:assert conn.execute("SELECT * FROM growth_posts WHERE id=2622").fetchone()==before


@pytest.mark.parametrize("field,value",[("author","other"),("content",COPY[:15]),("parent_code","OTHER"),
    ("parent_source","guessed"),("is_original",True),("post_url",None),("thread_id","different"),
    ("submit_attempted",False),("observed_at",None),("observed_at",(NOW-timedelta(seconds=1)).isoformat()),
    ("observed_at",(NOW+timedelta(seconds=1)).isoformat()),("submitted_at","stale")])
def test_fuzzy_wrong_or_missing_reply_proof_holds_with_no_reclick(stores,field,value):
    social,_=stores;action=prepared(stores);browser=Driver(social,change={field:value})
    result=publish(social,action,browser)
    assert result.status=="unconfirmed" and browser.clicks==1
    assert publish(social,action,browser).reason=="unsettled" and browser.clicks==1


@pytest.mark.parametrize("change",[dict(fresh=False),dict(baseline_read=False),dict(baseline_ids=["NEW_a"]),
    dict(is_original=False),dict(created_at=(NOW-timedelta(days=1)).isoformat()),dict(created_at=None),
    dict(created_at=(NOW+timedelta(seconds=1)).isoformat()),dict(parent_code="OLD"),dict(source="toast"),
    dict(baseline_ids="not-read"),dict(baseline_ids=[str(i) for i in range(129)])])
def test_old_identical_reply_or_toast_cannot_prove_a_new_original(stores,change):
    social,_=stores;action=prepared(stores,lane="original");browser=Driver(social,change=change)
    assert publish(social,action,browser).status=="unconfirmed" and browser.clicks==1


@pytest.mark.parametrize("when",[NOW.replace(hour=11,minute=44),NOW.replace(hour=13,minute=45),NOW-timedelta(days=1)])
def test_original_requires_current_vn_slot_jitter_and_window(stores,when):
    social,_=stores;action=prepared(stores,lane="original");browser=Driver(social)
    gate=lambda row:PublicationGate(True,row["bindings"],"us28qt",True,True,False)
    result=PublicActionPublisher(social,now=lambda:when).publish("a",browser,account="us28qt",bindings=action["bindings"],identity_account="us28qt",role_allowed=True,enabled=True,quiet=False,preflight=gate)
    assert result.reason=="slot_not_due" and browser.clicks==browser.composes==0


@pytest.mark.parametrize("state",["approved","submitting","unconfirmed","posted"])
def test_legacy_native_mutators_cannot_overwrite_managed_growth_row(stores,state):
    social,native=stores;action=prepared(stores,projection="growth")
    row_id=int(action["native_ref"].split(":")[1])
    if state!="approved":
        with sqlite3.connect(native.db_path) as conn:
            conn.execute("UPDATE growth_public_actions SET state=? WHERE action_key='a'",(state,))
            conn.execute("UPDATE growth_posts SET status=? WHERE id=?",(state,row_id))
    before=native.get_post_by_id(row_id)
    assert native.begin_submission(row_id,"changed","us28qt") is False
    assert native.finish_submission(row_id,"us28qt","posted",reply_url="https://www.threads.com/@us28qt/post/UNVERIFIED") is False
    assert native.update_status(row_id,"approved",actual_reply="changed") is False
    assert native.switch_variant(row_id,ABVariant.VARIANT_B,"changed") is False
    assert native.get_post_by_id(row_id)==before and social.get_action("a")["state"]==state
    if state in {"submitting","unconfirmed"}:
        holds=native.unsettled_replies("us28qt")
        assert len(holds)==1 and holds[0]["safety_only"] is True


def test_legacy_own_projection_writer_cannot_release_ledger_fence(stores):
    social,native=stores;action=prepared(stores,lane="original",projection="own")
    before=native.list_own_posts()
    assert native.save_own_post(SLOT,"deal","fake","changed","posted",post_url="fake") == 0
    assert native.list_own_posts()==before and social.get_action(action["action_key"])["state"]=="approved"


def test_cross_lane_safety_reader_blocks_legacy_claim_and_never_initializes_schema(tmp_path):
    native=GrowthStorage(tmp_path/"legacy.sqlite")
    with sqlite3.connect(native.db_path) as conn:
        conn.execute("INSERT INTO own_posts(slot,kind,text,status,created_at,account) VALUES(?,'old','old','unknown',?,'us28qt')",(SLOT,NOW.isoformat()))
        conn.execute("INSERT INTO growth_posts(id,thread_id,post_url,author,content,target_bot,variant,suggested_reply,status,created_at,account) VALUES(1,'ROOT',?,'a','c','cashbot','A','draft','approved',?,'us28qt')",(PARENT_URL,NOW.isoformat()))
        tables={r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert native.begin_submission(1,"draft","us28qt") is False
    holds=native.unsettled_replies("us28qt")
    assert len(holds)==1 and holds[0]["safety_only"] and "id" not in holds[0]
    assert native.public_action_holds("us28qt") and native.public_budget("us28qt",NOW)["reservations"]==1
    with sqlite3.connect(native.db_path) as conn:
        assert tables=={r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert conn.execute("SELECT status FROM growth_posts WHERE id=1").fetchone()[0]=="approved"


class FrozenDatetime(datetime):
    @classmethod
    def now(cls,tz=None):return NOW.astimezone(tz or timezone.utc)


def node(code="NEW",*,original=True,author="us28qt",text=COPY,when=NOW,parent="PARENT"):
    info=dict(is_reply=not original,can_reply=True)
    if not original:info["reply_to_post"]={"code":parent}
    return dict(code=code,user={"username":author},caption={"text":text},taken_at=when.isoformat(),text_post_app_info=info)


class Element:
    def __init__(self,page,*,role="box",count=1):self.page,self.role,self.n=page,role,count
    @property
    def first(self):return self
    def count(self):return self.n
    def inner_text(self):return self.page.composer
    def fill(self,value):self.page.composer=value
    def click(self,**kwargs):
        if self.role=="submit":
            self.page.clicks.append(kwargs)
            if self.page.click_error:raise self.page.click_error
            if self.page.on_click:self.page.on_click()
    def get_attribute(self,name):return "false"
    def get_by_role(self,*args,**kwargs):return Element(self.page,role="submit",count=self.page.buttons)


class Page:
    def __init__(self):
        self.url="https://www.threads.com/";self.viewport_size={"width":1280};self.composer=""
        self.clicks=[];self.presses=[];self.visits=[];self.buttons=1;self.click_error=None;self.on_click=None
        self.keyboard=SimpleNamespace(type=self.type,insert_text=self.insert_text,press=self.press)
    def type(self,text,**kwargs):self.composer+=text
    def insert_text(self,text):self.composer+=text
    def press(self,key):
        self.presses.append(key)
        if key=="Enter":self.composer+="\n"
    def goto(self,url,**kwargs):self.url=url;self.visits.append(url)
    def get_by_role(self,*args,**kwargs):return Element(self,role="submit",count=self.buttons)
    def locator(self,*args,**kwargs):return Element(self,count=0)
    def get_by_text(self,*args,**kwargs):return Element(self,count=1)
    def wait_for_timeout(self,*args):pass


def browser_fixture(monkeypatch,*,original=True):
    monkeypatch.setattr(driver,"datetime",FrozenDatetime)
    page=Page()
    box=Element(page)
    adapter=SimpleNamespace(page=page,_own_handle="us28qt",_page_needs_login=lambda:False,
        _page_has_publish_error=lambda:False,_find_first_visible=lambda *args,**kwargs:box,
        _wait_for_post_button_ready=lambda button:True,_discover_own_handle=lambda:"us28qt")
    browser=driver.GrowthBrowser("unused",adapter_factory=lambda:adapter)
    browser._open_composer=lambda:(Element(page,role="dialog"),box)
    browser._embedded_payloads=lambda **kwargs:[]
    browser._find_own_post=lambda *args,**kwargs:None
    browser._fill_reply_box=lambda box,text:setattr(page,"composer",text)
    browser._composer_cleared=lambda box:True
    browser._click_inline_send=lambda box:False
    browser._reply_post_button=lambda box:Element(page,role="submit") if page.buttons else None
    page.on_click=lambda:browser._payloads.append(node(original=original))
    return browser,page,box


@pytest.mark.parametrize("original",[True,False])
def test_real_driver_hooks_after_exact_copy_before_one_click(monkeypatch,original):
    browser,page,_=browser_fixture(monkeypatch,original=original)
    proof={};events=[]
    def hook():
        assert page.composer==COPY and not page.clicks
        events.append("hook");proof["submitted_at"]=NOW.astimezone(timezone.utc).isoformat()
    url=browser.create_post(COPY,before_submit=hook,proof=proof) if original else browser.reply(PARENT_URL,COPY,before_submit=hook,proof=proof)
    assert url=="https://www.threads.com/@us28qt/post/NEW" and events==["hook"] and len(page.clicks)==1
    assert proof["submit_attempted"] is True and proof["submitted_at"]==NOW.astimezone(timezone.utc).isoformat()
    assert not any(key in {"Control+Enter","Meta+Enter"} for key in page.presses)
    assert "force" not in page.clicks[0]


@pytest.mark.parametrize("original",[True,False])
def test_real_driver_click_timeout_never_force_retries_or_key_sends(monkeypatch,original):
    browser,page,_=browser_fixture(monkeypatch,original=original);page.click_error=TimeoutError("click ambiguous")
    proof={}
    with pytest.raises(TimeoutError):
        if original:browser.create_post(COPY,before_submit=lambda:None,proof=proof)
        else:browser.reply(PARENT_URL,COPY,before_submit=lambda:None,proof=proof)
    assert len(page.clicks)==1 and proof["submit_attempted"] is True and not page.presses


def test_real_inline_click_failure_never_falls_back_to_post(monkeypatch):
    browser,page,_=browser_fixture(monkeypatch,original=False)
    def inline(box):
        page.clicks.append({"inline":True})
        raise TimeoutError("inline ambiguous")
    browser._click_inline_send=inline
    with pytest.raises(TimeoutError):browser.reply(PARENT_URL,COPY,before_submit=lambda:None,proof={})
    assert page.clicks==[{"inline":True}] and not page.presses


@pytest.mark.parametrize("original",[True,False])
def test_exact_composer_mismatch_blocks_hook_and_submit(monkeypatch,original):
    browser,page,box=browser_fixture(monkeypatch,original=original)
    box.inner_text=lambda:COPY[:20]
    calls=[]
    with pytest.raises(RuntimeError,match="composer text mismatch"):
        if original:browser.create_post(COPY,before_submit=lambda:calls.append(1),proof={})
        else:browser.reply(PARENT_URL,COPY,before_submit=lambda:calls.append(1),proof={})
    assert not calls and not page.clicks


def test_guarded_original_ignores_toast_and_old_identical_fuzzy_candidate(monkeypatch):
    browser,page,_=browser_fixture(monkeypatch)
    old=node("OLD",when=NOW-timedelta(days=1))
    browser._embedded_payloads=lambda **kwargs:[old]
    browser._find_own_post=lambda *args,**kwargs:"https://www.threads.com/@us28qt/post/OLD"
    page.on_click=lambda:None
    proof={}
    with pytest.raises(RuntimeError,match="unconfirmed"):
        browser.create_post(COPY,before_submit=lambda:None,proof=proof)
    assert len(page.clicks)==1 and proof["baseline_ids"]==["OLD"] and proof["submit_attempted"] is True


@pytest.mark.parametrize("change",[dict(original=False),dict(author="other"),dict(text=COPY[:20]),dict(when=NOW-timedelta(days=1)),dict(when=NOW+timedelta(seconds=1))])
def test_original_raw_observation_demands_exact_new_original(monkeypatch,change):
    browser,_,_=browser_fixture(monkeypatch)
    browser._payloads=[node(**change)]
    assert browser._original_observation(COPY,set(),NOW) is None


def test_original_observation_uses_baseline_and_unique_match_and_bounded_payloads(monkeypatch):
    browser,_,_=browser_fixture(monkeypatch)
    browser._payloads=[node()]
    assert browser._original_observation(COPY,{"NEW"},NOW) is None
    browser._payloads=[node(),node("SECOND")]
    assert browser._original_observation(COPY,set(),NOW) is None
    browser._payloads=[node(str(i)) for i in range(17)]
    with pytest.raises(ValueError,match="budget"):browser._original_observation(COPY,set(),NOW)


def test_failed_before_click_from_actual_driver_preserves_explicit_false(monkeypatch):
    browser,page,_=browser_fixture(monkeypatch,original=False);page.buttons=0;proof={}
    calls=[]
    with pytest.raises(RuntimeError,match="before click"):
        browser.reply(PARENT_URL,COPY,before_submit=lambda:calls.append(1),proof=proof)
    assert calls==[1] and proof["submit_attempted"] is False and not page.clicks


def test_dry_run_never_runs_hook_and_never_clicks(monkeypatch):
    browser,page,_=browser_fixture(monkeypatch);calls=[]
    assert browser.create_post(COPY,dry_run=True,before_submit=lambda:calls.append(1),proof={}) is None
    assert calls==[] and not page.clicks and page.presses==["Escape"]


def test_strict_proof_rejects_untrusted_permalink_even_matching_body(stores):
    social,_=stores;action=prepared(stores)
    claimed=social.claim_action("a",account="us28qt",bindings=action["bindings"],identity_account="us28qt",enabled=True,role_allowed=True,quiet=False,now=NOW).action
    evidence=raw_proof(claimed)
    for url in ["http://www.threads.com/@us28qt/post/NEW_a","https://evil.test/@us28qt/post/NEW_a", "https://user:secret@www.threads.com/@us28qt/post/NEW_a","https://www.threads.com/@us28qt/post/NEW_a/extra"]:
        assert strict_public_proof(claimed,{**evidence,"post_url":url},url,NOW) is None


@pytest.mark.parametrize("changed",["author","text","kind","created","malformed_parent"])
def test_original_conflicting_or_malformed_raw_identity_is_held(monkeypatch,changed):
    browser,_,_=browser_fixture(monkeypatch)
    duplicate=node()
    if changed=="author":duplicate["user"]["username"]="someone_else"
    elif changed=="text":duplicate["caption"]["text"]="Nội dung khác"
    elif changed=="kind":duplicate["text_post_app_info"]["is_reply"]=True
    elif changed=="created":duplicate["taken_at"]=(NOW-timedelta(days=1)).isoformat()
    else:duplicate["text_post_app_info"]["reply_to_post"]={"code":"bad/path"}
    browser._payloads=[duplicate] if changed=="malformed_parent" else [node(),duplicate]
    assert browser._original_observation(COPY,set(),NOW) is None


@pytest.mark.parametrize("changed",["wrong_parent","conflicting_parent","cross_record_parent","same_code_wrong_body","same_code_wrong_author","not_reply","two_ids","parent_is_self"])
def test_guarded_reply_cannot_mix_fuzzy_or_conflicting_raw_relations(monkeypatch,changed):
    browser,page,_=browser_fixture(monkeypatch,original=False)
    first=node(original=False)
    payloads=[first]
    if changed=="wrong_parent":first["text_post_app_info"]["reply_to_post"]={"code":"OTHER"}
    elif changed=="conflicting_parent":first["reply_to_post"]={"code":"OTHER"}
    elif changed=="cross_record_parent":payloads.append(node(original=False,parent="OTHER"))
    elif changed=="same_code_wrong_body":payloads.append(node(original=False,text="Different public body"))
    elif changed=="same_code_wrong_author":payloads.append(node(original=False,author="someone_else"))
    elif changed=="not_reply":first["text_post_app_info"]["is_reply"]=False
    elif changed=="two_ids":payloads.append(node("OTHER_ID",original=False))
    else:first["code"]="PARENT"
    page.on_click=lambda:browser._payloads.extend(payloads)
    proof={}
    assert browser.reply(PARENT_URL,COPY,before_submit=lambda:None,proof=proof) is None
    assert len(page.clicks)==1 and proof["submit_attempted"] is True and "parent_source" not in proof


@pytest.mark.parametrize("noisy_at", ["before", "after", "both"])
def test_original_real_driver_ignores_nonpost_captures_and_fences_once(stores, monkeypatch, noisy_at):
    social, native = stores
    action = prepared(stores, lane="original", projection="own")
    browser, page, _ = browser_fixture(monkeypatch)
    browser.live_handle = lambda: "us28qt"
    old = node("OLD", text=action["text"], when=NOW - timedelta(days=1))
    browser._embedded_payloads = lambda **kwargs: [old]
    noise = [{"data": {"viewer": {"sequence": i}}} for i in range(24)]
    navigate = page.goto

    def capture_before(url, **kwargs):
        navigate(url, **kwargs)
        if noisy_at in {"before", "both"}:
            browser._payloads.extend(noise)

    page.goto = capture_before
    clicks = []

    def capture_after():
        saved = social.get_action("a")
        assert saved["state"] == "submitting" and saved["proof"]["baseline_ids"] == ["OLD"]
        with sqlite3.connect(native.db_path) as conn:
            assert conn.execute("SELECT status FROM own_posts WHERE id=1").fetchone()[0] == "submitting"
        clicks.append(saved["submitted_at"])
        if noisy_at in {"after", "both"}:
            browser._payloads.extend(noise)
        browser._payloads.append(node(text=action["text"]))

    page.on_click = capture_after
    result = publish(social, action, browser)
    assert result.status == "posted" and result.submitted and len(clicks) == len(page.clicks) == 1
    saved = social.get_action("a")
    assert saved["proof"]["verified"] is True and saved["proof"]["thread_id"] == "NEW"
    assert saved["proof"]["baseline_ids"] == ["OLD"] and not social.unsettled("us28qt")
    assert publish(social, action, browser).status == "held" and len(page.clicks) == 1


@pytest.mark.parametrize("changed", ["author", "text", "kind", "created", "missing_caption"])
def test_original_noisy_late_conflicts_stay_unconfirmed_without_retry(stores, monkeypatch, changed):
    social, _ = stores
    action = prepared(stores, lane="original", projection="own")
    browser, page, _ = browser_fixture(monkeypatch)
    browser.live_handle = lambda: "us28qt"
    duplicate = node(text=action["text"])
    if changed == "author":
        duplicate["user"]["username"] = "someone_else"
    elif changed == "text":
        duplicate["caption"]["text"] = "A conflicting public body"
    elif changed == "kind":
        duplicate["text_post_app_info"]["is_reply"] = True
    elif changed == "created":
        duplicate["taken_at"] = (NOW - timedelta(days=1)).isoformat()
    else:
        duplicate.pop("caption")
        duplicate["user"]["username"] = "someone_else"
    noise = [{"data": {"viewer": {"sequence": i}}} for i in range(24)]
    page.on_click = lambda: browser._payloads.extend([node(text=action["text"]), *noise, duplicate])
    result = publish(social, action, browser)
    assert result.status == "unconfirmed" and result.submitted and len(page.clicks) == 1
    assert social.get_action("a")["state"] == "unconfirmed" and social.unsettled("us28qt")
    assert publish(social, action, browser).reason == "unsettled" and len(page.clicks) == 1


def test_publication_payload_selection_keeps_nested_and_incomplete_post_observations():
    first = node()
    conflict = node(author="someone_else")
    conflict.pop("caption")
    payloads = [{"viewer": {"sequence": i}} for i in range(24)]
    payloads.extend([first, {"metadata": {"nested_observation": conflict}}])
    observations = driver._publication_nodes(payloads)
    assert len(observations) == 2 and driver._publication_conflicts(observations) == {"NEW"}


@pytest.mark.parametrize("which", ["payloads", "nodes", "depth", "posts", "fanout", "uncertain_screen"])
def test_publication_payload_selection_retains_fail_closed_budgets(which, caplog):
    caplog.set_level("INFO", logger=driver.__name__)
    if which == "payloads":
        payloads = [node(str(i)) for i in range(17)]
    elif which == "nodes":
        payloads = [{"post": node(), "metadata": [0] * 6000}, {"post": node("OTHER"), "metadata": [0] * 6000}]
    elif which == "depth":
        payload = node()
        for _ in range(41):
            payload = [payload]
        payloads = [payload]
    elif which == "posts":
        payloads = [[node(str(i)) for i in range(129)]]
    elif which == "fanout":
        payloads = [{"post": node(), "metadata": [0] * (driver.CONTEXT_MAX_NODES + 1)}]
    else:
        payloads = [{"metadata": "x" * (driver.PUBLICATION_MAX_SCREEN_CHARS + 1)}, node()]
    with pytest.raises(ValueError, match="publication_budget"):
        driver._publication_nodes(payloads)
    assert "Threads publication held (publication_budget" in caplog.text
    assert COPY not in caplog.text and "someone_else" not in caplog.text


@pytest.mark.parametrize("overflow_at", ["before", "after"])
def test_original_relevant_payload_overflow_never_retries_or_releases_fence(stores, monkeypatch, overflow_at):
    social, _ = stores
    action = prepared(stores, lane="original", projection="own")
    browser, page, _ = browser_fixture(monkeypatch)
    browser.live_handle = lambda: "us28qt"
    payloads = [node(str(i), text=action["text"]) for i in range(17)]
    if overflow_at == "before":
        browser._embedded_payloads = lambda **kwargs: payloads
    else:
        page.on_click = lambda: browser._payloads.extend(payloads)
    result = publish(social, action, browser)
    expected = "approved" if overflow_at == "before" else "unconfirmed"
    assert social.get_action("a")["state"] == expected
    assert len(page.clicks) == (0 if overflow_at == "before" else 1)
    assert result.status == ("held" if overflow_at == "before" else "unconfirmed")
    if overflow_at == "after":
        assert publish(social, action, browser).reason == "unsettled" and len(page.clicks) == 1


def test_publication_existing_payload_and_post_limits_remain_usable_at_boundary():
    assert len(driver._publication_nodes([node(str(i)) for i in range(16)])) == 16
    assert len(driver._publication_nodes([[node(str(i)) for i in range(128)]])) == 128


@pytest.mark.parametrize("noisy_at", ["before", "after", "both"])
def test_original_real_driver_large_nonpost_background_json_keeps_fence_and_proof(stores, monkeypatch, noisy_at):
    social, _ = stores
    action = prepared(stores, lane="original", projection="own")
    browser, page, _ = browser_fixture(monkeypatch)
    browser.live_handle = lambda: "us28qt"
    noise = {"data": {"viewer": {"edges": list(range(driver.CONTEXT_MAX_NODES + 1))}}}
    navigate = page.goto

    def capture_before(url, **kwargs):
        navigate(url, **kwargs)
        if noisy_at in {"before", "both"}:
            browser._payloads.append(noise)

    page.goto = capture_before
    clicks = []

    def capture_after():
        assert social.get_action("a")["state"] == "submitting"
        clicks.append(1)
        if noisy_at in {"after", "both"}:
            browser._payloads.append(noise)
        browser._payloads.append(node(text=action["text"]))

    page.on_click = capture_after
    result = publish(social, action, browser)
    assert result.status == "posted" and result.submitted and len(clicks) == len(page.clicks) == 1
    assert social.get_action("a")["proof"]["verified"] is True and not social.unsettled("us28qt")
    assert publish(social, action, browser).status == "held" and len(page.clicks) == 1


@pytest.mark.parametrize("bad", [float("nan"), object(), {"cycle": None}])
def test_publication_json_screen_encoding_uncertainty_never_drops_payload(bad):
    if isinstance(bad, dict):
        bad["cycle"] = bad
    with pytest.raises(ValueError, match="publication_budget_screen_encoding"):
        driver._publication_nodes([node(), {"background": bad}])


def test_publication_json_screen_has_total_character_budget(monkeypatch):
    monkeypatch.setattr(driver, "PUBLICATION_MAX_SCREEN_CHARS", 200)
    with pytest.raises(ValueError, match="publication_budget_screen_chars"):
        driver._publication_nodes([{"background": "x" * 120}, {"background": "y" * 120}])

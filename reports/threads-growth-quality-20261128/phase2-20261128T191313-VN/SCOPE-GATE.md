# PLAN-200 phase 2 — preflight and scope gate

Observed: 2026-11-28T19:15:14.632807+07:00. Status: **Preflight verified; implementation not started. Stop for the new quota risk under owner AGENTS instructions.**

## Actual baseline

Command: venv/bin/python -B -c <pytest runner with socket.socket.connect/connect_ex and socket.create_connection denied>
Pytest args: tests/test_threads_growth.py -q -p no:cacheprovider --tb=short

```text
132 passed in 6.92s
SOCKET_CONNECT_ATTEMPTS=0
BASELINE_EXIT=0
```

Full stdout/stderr: baseline-no-network.txt. This is the existing-source baseline, not proof of a new implementation.

## Source evidence and new risk

- worker.py:559–574 currently calls reply without before_submit then mark_posted even if reply returns None. runner.py:251–254 delegates that to status posted.
- storage.py:489–505 only counts posted for rolling quotas and spacing. PLAN phase2 correctly requires unknown results to remain submitting/unconfirmed, but does not define a quota reservation or a hold for other new replies of that account.
- Consequently implementing the phase literally could remove a possibly-sent reply from the quota while continuing to send other approved rows. The cap must not be bypassed and posted KPI must not be fabricated to reserve a slot.
- browser.py:747–822 already exposes before_submit and evidence. Existing _find_own_post (610–648) is fuzzy and must only find candidates; posts_from_payload + full normalized text/account + relation_parent are needed before accepting recovered proof. No browser edit is currently required.
- Read-only independent reviewer agrees: the smallest conservative guard fits the existing three-file boundary, but account acquisition-queue hold is additional behavior and the new risk requires Anti/owner scope approval under the user's explicit AGENTS escalation rule.

## Concrete proposed amendment — owner approved; implementation partial at reader gate

Scope remains storage.py, worker.py, tests/test_threads_growth.py. No new table/column/framework or process.

1. Persist submitting atomically in before_submit with exact final text and account; failure to save means abort the send. Never retry without the hook.
2. At the start of post_queue reconcile only that account's submitting rows using existing readers, even if approved queue is empty or current confirmed-post quota is exhausted.
3. Only strict matching proof records posted. Missing proof becomes unconfirmed. Reader failure leaves the fence intact. No automatic reset/retry of failed or unconfirmed rows.
4. If any submitting/unconfirmed acquisition reply remains for that account, hold new acquisition replies in post_queue with reason 'chờ xác minh lần gửi trước'. Also stop the current queue immediately when a new attempt becomes uncertain.
5. Scope of hold is acquisition post_queue only. DM, post_own and follow-up retain existing paths/limits; other accounts retain their role/limits. Do not inflate posted counts or invent public posting timestamps. Recovery's stored posted_at is confirmation time if exact public send time is unknown, conservatively affecting rolling limits.
6. No restart, live send, provider call, production DB write, quota/account/quiet-hours change, commit or push at this stage. PLAN phase3/4 remain unstarted and Data Foundation/product-link scope still awaits Anti.

Required regressions: crash after hook/restart no resend; valid proof posted once; before-hook failure approved; unknown blocks next approved row and future same-account calls; unknown not counted as posted; another account unaffected; recovery still runs with empty queue/exhausted quota; absent/wrong-account/wrong-parent/partial-text proof never posted; reconciliation failure preserves fence; time alone never reopens unconfirmed.

## Gate status

Await Anti approval or direct owner exception specifically for the acquisition-queue hold above. No self-assignment/approval, no phase2 implementation or new tests claimed. Existing source files/protected hashes remain unchanged. Baseline verification and evidence gathering are complete; do not repeat them unless inputs drift.


## Direct owner approval — 2026-11-28T23:29:28.048745+07:00

Owner explicitly approved the proposed supplement: "anh duyệt em chỗ sung nha". This supersedes the pending guard-approval status above only for the concrete amendment and regressions recorded here. Codex may implement phase2 in storage.py, worker.py and tests/test_threads_growth.py. The same-account acquisition-queue hold is approved; no new quota/schema/provider/runtime/process action or Data Foundation scope is implied. Anti sign-off remains unfilled.


Current checkpoint: owner approval above supersedes the original pending guard approval only. A distinct4th-file reader gate now applies; see READER-SCOPE-GATE.md. Current application suite171passed/5requiredregressionsfailed; proposal-only176passed. Do not treat the staged patch as applied.


## Direct owner fourth-file approval — 2026-11-29T00:28:00.332582+07:00

Owner explicitly approved the concrete previous request: “a duyệt em nhé”. This authorizes adding browser.py as the fourth file for the exact opt-in strict-reader patch already staged/reviewed/tested. No restart, production DB write, public/provider action, new architecture or Data Foundation scope is implied. Source/proposal/protected hashes matched before application.

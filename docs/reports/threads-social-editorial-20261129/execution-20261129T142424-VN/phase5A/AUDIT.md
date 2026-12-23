# PLAN-201 Phase 5A — scope blocker found before integration

Read-only audit only. No source, production DB, config, role, process, browser, provider, or public action was changed in Phase 5A.

The planned Phase 5A source/test list is four files: new `public_actions.py`, `storage.py`, `browser.py`, and new `tests/test_threads_public_actions.py`. The reusable `social_storage.py` proof validator was created in Phase 2 and now needs an invariant-level correction before any caller wires its APIs into a sender.

Actual isolated reproduction using `venv/bin/python -B -c ...`:

```text
EXIT 0
ACCEPTS_PROOF_MISSING_OBSERVED_AUTHOR_AND_BODY= True
PROOF_HAS_AUTHOR= False BODY= False
NATIVE_TIMESTAMP_OVERWRITE_PRESENT= True
5A_PLAN_SCOPE=public_actions.py,storage.py,browser.py,tests/test_threads_public_actions.py
REQUIRED_CORE_FIX= social_storage.py + regression coverage
```

`SocialStorage._valid_proof()` accepts a reply receipt containing caller-supplied `verified`, action/account/draft hashes, parent, URL/thread ID, and observation time even when no observed author or body is supplied. A wrapper-only check in `public_actions.py` would leave the lower-level canonical `finish_action()` able to accept the same incomplete proof. Strict binding must be enforced at the ledger transition boundary: observed exact body/hash, author/account identity, actual reply parent, and for originals baseline-read/freshness/source evidence plus a created-at bound. The current `_move_native()` also writes `created_at` on own-post/follow-up terminal transitions, which needs a deliberate timestamp-preservation rule so pre-submit rows do not rewrite creation time.

This is an implementation/plan-scope conflict: safe closure requires an additional source file (`social_storage.py`) and its regression tests beyond the Phase 5A declared list. Stop before Phase 5A integration; ask Antigravity to amend the exact scope and proof contract, then resume with isolated baseline/diff/tests. Do not route any lane through the weak validator or bypass the ledger.

Existing Phase 1A/1B/2/3/4/5B helper evidence remains valid for those helper scopes only. Flags remain defaultoff; no runtime schema/role activation; #2622 and legacy unknown evidence remain unchanged.

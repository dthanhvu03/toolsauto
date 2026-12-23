# Independent Codex final review — bounded strict reply confirmation polling

Reviewed 2026-12-01T10:22:32.166841+07:00. **No remaining source/test blocker found in this two-file repair.** This is independent Codex review, not Anti/Claude sign-off. Broader verification, safe reload and future natural automatic confirmation remain root's separate proof gates.

## Exact release and protected behavior

- Independently hashed all38 paths in source-baseline.json: exactly app/features/threads/growth/browser.py and tests/test_threads_public_actions.py changed. The prior opener-subcap removal and all worker/storage/config/role/provider paths are preserved.
- Independently compared full browser module AST after excluding only GrowthBrowser.reply: every other method/global/import is unchanged. Also reconstructed the single expected text replacement and required the complete current text to equal it. The only production change replaces guarded composer-clear/weak-own-candidate exit with strict observation polling.
- The existing25second polling deadline is unchanged. When proof is a dict, each poll checks session and combines captured plus strict embedded payloads; it exits early only after unchanged _reply_observation recognizes exact own author/body/parent and unambiguous relation. The final session check and independent final strict read remain intact, so a conflict arriving after a preliminary match still prevents confirmation.
- Non-dict/legacy proof behavior retains its former composer-clear/weak-candidate shortcut. Original-post behavior, proof validators, native-parent identity/conflict handling, budgets and payload guards are unchanged.
- No additional compose, hook, claim, click, key-send, force-click, navigation or replay path was added. The one claim/click remains before the polling loop. Missing/weak/ambiguous evidence times out into canonical unconfirmed; account-wide unknown hold continues to block subsequent lanes. Session/publish errors retain their existing fail-closed handling.

## Regression evidence examined

Fail-before: **14 failed,1passed,185deselected in4.81s**, zero socket attempts. Failures cover delayed proof at2nd/24thpoll, response/embedded sources, early UI/weak candidates, full timeout, late conflict and error propagation.

Full public-actions module after repair:

```text
COMMAND ["venv/bin/python", "reports/threads-growth-quality-20261128/phase4-20261129T004350-VN/verify-no-network.py", "tests/test_threads_public_actions.py", "-q", "-p", "no:cacheprovider", "--tb=short"]
........................................................................ [ 36%]
........................................................................ [ 72%]
........................................................                 [100%]
200 passed in 10.70s
SOCKET_CONNECT_ATTEMPTS=0
VERIFY_EXIT=0
```

All existing top-level test functions/classes other than the intentionally enhanced browser_fixture are independently AST-identical. The fixture now advances a fake clock, allowing bounded polling/timeout tests with no real wait/network; FrozenDatetime still provides canonical evidence time. New tests prove one hook/claim/click, delayed strict proof,25poll timeout, no resend after unknown, cross-lane holds, final-read conflict rejection, session/publish errors and legacy compatibility. Broader tests were not rerun by this reviewer.

## Actual already-sent reply proof and reconciliation

The persisted native parent/reply capture was replayed again against this final source. Unchanged _reply_observation matched the saved author/body/parent/permalink, and both unchanged strict_public_proof and SocialStorage._valid_proof passed using the original saved fresh observation timestamp. Offline replay did not manufacture a new observation time for persistence.

Earlier independent-live-proof-review.md/json document nine adversarial rejections and exact native relation. Genuine reply DgY7NVWmDAi was created09:38:27VN after claim09:38:26.038VN, under observed parent DgXiUPGk9sd. Root's strict-reconciliation.json records single canonical unconfirmed→posted at10:17:22VN, saved=true/unsettled0, with equal protected_before/protected_after dictionaries for every other Growth row. Reviewer made no production state transition, browser or runtime call.

## Limits that must remain explicit

- early-exit-reproduction.json/txt preserve the actual prior offline reproduction: current old method returned after1pause/1strictread/1fakeclick, while the unchanged parser accepted the exact proof on the2nd simulatedpause. This proves a source timing defect, not that it was the sole historical cause of the09:38 unknown.
- The historical immediate-send payload was not retained. The fresh proof demonstrates the reply really existed and the parser can recognize it, but does not reconstruct the original response timing.
- No future natural reply immediate-confirmation or post-reload health result is claimed by this software review. Other preflight/context holds, oldest20 batching and stale approved receipts are outside this patch.

## Final reviewed hashes

- browser.py: db89104cc0a5cb3122c09e499781f3a76ea4c5dae34c99992f60baf6ddedfe11
- tests/test_threads_public_actions.py: 40fc954ffd755555c13b04850f3b5da3cb5b2ba5ed8336cd2a0d82a68f3a2d9b


## Dated addendum 2026-12-01T10:25:32.473149+07:00 — third test-only file, historical role fixture isolation

The current authoritative repair-scope.json and pre-write PLAN/current-status addendum now name **three** source/test files: browser.py, tests/test_threads_public_actions.py and tests/test_threads_growth.py. This supersedes only the earlier two-file scope count in this review. Production behavior remains limited to the reviewed GrowthBrowser.reply strict-poll repair; its hash and the public-actions test hash are unchanged.

**Independent addendum verdict: no remaining blocker.**

- Read the entire old/current test_checkpoint_safeguards_1411 and the existing config.load_account_roles(path=...) implementation. The historical14/11 test previously opened the live runtime roles JSON, so owner-approved later account permissions caused an unrelated assertion failure. It now supplies an explicit historical JSON fixture through tmp_path and the existing path parameter. No role assertion is rewritten to match current live permissions.
- Independently compared ASTs: all 10 original Assert nodes remain identical and ordered; the full test module AST outside this single test function is unchanged. Signature only adds tmp_path; existing global json import is reused. No new function-local import is introduced. The existing local config/dm_agent import is unchanged, and the obsolete local Path import was removed with the runtime-path access.
- The fixture writes only tmp_path/checkpoint-1411-roles.json. The loader reads that explicit path into a local roles dict without modifying global defaults or writing any file. No loader monkeypatch or production config/role edit is present. DM limits, no-link generation/worker checks and every original historical role assertion remain in place.
- Independently hashed all38 baseline paths: exactly these three authorized files changed. All35 other paths, including worker.py, social_storage.py, config.py and role/claim/proof code in the source baseline, remain unchanged. Browser/public-actions hashes equal the prior reviewed release.
- Actual target evidence examined: pytest-role-fixture-before.txt **1failed/0sockets**; pytest-role-fixture-after.txt **1passed in9.70s/0sockets/exit0**. The reviewer did not rerun broad tests; root's new nine-module result remains a separate software gate.

Final growth-test SHA: 751cde68198680cf2ccf6ea21956be53663f7a4313c5b53c93658bad3d953e95. This addendum corrects the scope count and isolates test data; it does not claim runtime reload, future natural confirmation or Anti/Claude sign-off.

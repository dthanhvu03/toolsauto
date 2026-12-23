# PLAN-201 — Publication repair and missed-slot catch-up

Final checkpoint: 2026-11-30T18:09:28.278136+07:00. The missed11:45 editorial is **posted and strictly reconciled**. Threads_Growth is online with final repaired source, PID246423. Full PLAN201/TASK086 remain In Progress for pilot/review gates.

## Confirmed public result

- Target: original:us28qt:2026-11-30 11:45; unchanged approved text/draft hash519889c1b0f7b7cbf909e972b9c0087569aa00362ff54e86a9172b59cec370f1.
- Actual send:18:02:48.582943VN30/11/2026. Native created_at:18:02:49VN. One fenced create_post invocation and one actual submit; no second send.
- Public post: https://www.threads.com/@us28qt/post/DgXQIgkkhf8
- Immediate browser confirmation returned RuntimeError, so the canonical action correctly became unconfirmed. Read-only profile/detail inspection found the exact own original, explicit is_reply=false, same exact body, fresh native timestamp and new ID outside the pre-submit baseline.
- The unchanged strict_public_proof and SocialStorage._valid_proof both passed. finish_action performed the canonical unconfirmed→posted transition at18:06:27.853020VN; this posted_at is reconciliation time, not the native creation time. Unsettled count0. Proof catchup-strict-reconciliation.json. No resend, reset or reapproval.

## Scope and root cause

Continued the unfinished PLAN201 work, not Draft PLAN202. Preserved the earlier worker.py+growth-test ordering patch: due editorial drafting runs before the same publish pass.

Only two source/test files changed during this continuation: browser.py and tests/test_threads_public_actions.py. Raw non-post JSON was spending the publication traversal budget. Initial home differential:23captured+1embedded, oldhelperValueError/newhelper21observations. Composer later exposed a second prescreen fanout issue:40payloads,36clearlynon-post and4potentialpostpayloads; the latter alone produced45observations.

Final repair streams compact JSON key screening for code+user, preserves entire potentially relevant payloads and incomplete/late/nested conflicts, holds on encoding uncertainty, and bounds total screening at4,194,304encodedcharacters. Existing16relevantpayload/12000node/depth40/128post/fanout limits and all strict proof/fence/composer/single-click functions remain.49existingbrowserfunctions unchanged. No persistent schedule/role/config change.

## Actual verification

- First regression-before4failed; second targeted regression-before7failed.
- Final publication/context-reader/ledger suites:281passed/zero socket attempts.
- Fresh final worker/editorial/policy/conversation/config/customer integration:790passed,1unchanged baselinefixture failure;zero socket attempts. Solefailure test_checkpoint_safeguards_1411 still expects Cashbot-only while the owner-approved role explicitly includes bothbots.
- Ruff/AST/scoped whitespace PASS; independent Codex reviews found no material blocker. This is not Anti/Claude sign-off.
- Final no-submit live validation completed composer and baseline then deliberately stopped before canonical claim; untouchedapproved/noattempt proved before the one authorized actual send.

## Owner authority and runtime

Owner requested “đăng lịch bị miss hany đi em”, interpreted and stated as catch up the existing11:45 original. A short per-process timing exception was pinned to that exact key/account/lane/slot/draft hash/sameVNday. All fresh authorization, quiet/pilot, daily cap, spacing, receipt/duplicate, baseline, atomicclaim and strictproof guards remained. No general scheduler change or newaction.

OnlyThreads_Growth was paused at browser-free/no-unsettled boundaries. After reconciliation the profile was closed/unlocked and pm2restart exited0 at18:07:33VN; finalPID246423, matching freshheartbeat/errornull. All12finalchecksPASS: exact sourcehashes, config/roles/#2622/nineotherprocesses unchanged, no unsettled, strict posted proof and no new non-stop PM2stderr exception. Intentional stop KeyboardInterrupts are recorded separately.

## Remaining limits and handoff

Immediate automatic confirmation did not succeed for this send; success was established by strict fresh-page reconciliation. No claim that this was fully automatic end-to-end confirmation or a completed natural cycle after final resume. Monitor later scheduled sends/pilot outcomes separately. Corpus/voice human review and Anti/Claude gate remain pending. No Done/archive/commit/push.

**Execution Done. Cần Claude Code verify + handoff.** Publication software repair, authorized catch-up and final resume verification only.

## Evidence

pytest-second-regression-before.txt;pytest-second-relevant-after.txt;pytest-worker-integration-second-final.txt;helper-second-verification.json;independent-review.md;before-root/;before-second-patch/;owner-catchup-authorization.json;catchup-no-submit-diagnostic.json;catchup-payload-diagnostic.json;catchup-no-submit-after-second-fix.json;owner-catchup-final-result.json;catchup-readonly-reconciliation.json;catchup-strict-reconciliation.json;final-release.json;catchup-resume.json;runtime-final.json.

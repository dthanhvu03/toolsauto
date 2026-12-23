# PLAN-201 worker reply repair — software proof

Owner-authorized repair addresses the three observed blockers. Helper-owned source scope is exactly worker.py + tests/test_threads_growth.py; browser.py APIs are implemented by the separate browser helper. No production DB/config/process/browser/model/public-send action was performed by this helper.

## Final behavior

1. Real social discovery and own-post/legacy reply followup drafting pass an optional refresh callback into `_save_social_draft`. It opens one bounded exclusive browser context after AI returns, verifies own and live identity, rereads the original target/root, then closes through the context manager. The callback executes before the SQLite action transaction. A checkpoint propagates; no caller retries a send.
2. The original semantic root/context and original stable reader fingerprint remain in the newly created receipt. Fresh observation only supplies the snapshot for the existing approval check. Same semantic data with a fresh read can therefore pass after90s AI generation; changed text/author/parent/missing context stays draft. No refresh is performed for preexisting action keys, and no backlog is approved.
3. New conversation receipts store reader_binding_version=threads-social-context-v1 and a semantic reader_binding alongside their diagnostic legacy reader_hash. The canonical conversation record is revalidated before allowing the stable binding to ignore raw media signatures. This exception requires media_required=False plus source/output allowed and context_sufficient=True; otherwise raw media fingerprint remains required. Reader identity/topology/order/media presence/meaningful text remain bound by the shared browser helper.
4. Legacy reader_hash-only receipts keep the previous exact raw-reader-hash comparison. Partial/unknown versioned bindings fail closed. Existing approved backlog is not migrated or reapproved by the worker.
5. The live visible-context preflight now calls the same bounded conservative screened_thread_context API as the initial reader.24irrelevantJSONpayloads no longer consume the16relevantpayload allowance. Late conflicting/incomplete potential-post payloads remain retained and can hold; original limits remain.

## Actual verification

- Three critical regressions before worker repair:3failed,406deselected,0sockets. Failures reproduce90sAI leaving draft, raw preflight background noise holding an otherwise valid reply, and CDNsignedURL-only change holding text-sufficient content.
- Focused phase6/activation/diagnostics/repair tests after:62passed,347deselected,0sockets.
- Full growth suite after:408passed,1unchangedknown role-fixture failure,0sockets. Only test_checkpoint_safeguards_1411 still expects Cashbot-only while the owner-approved runtime role includes Cashbot+AIStore. No fixture or guard was changed to hide this failure.
- New coverage includes fresh reread after slow generation; changed root text/author/parent/missing/checkpoint holds; one browser at a time and browser closure; raw preflight screening; late conflicts and incomplete candidates; required-media raw fingerprint changes; text-sufficient CDNsignature stability; semantic text/author/media-presence/parent/order changes; unknown version and binding tamper; legacy exact hash compatibility.
- Old60s stale-context behavior remains tested for callers without a refresh callback. The fake browser uses its explicit observation clock so tests measure genuinely fresh rereads rather than reusing the initial timestamp.
- AST/Ruff/scoped whitespace PASS. `_social_context_hold_reason`, `_approve_generated_social_action`, `_public_send_held`, `_draft_editorial_actions` and `post_queue` AST remain unchanged from the diagnostic release.60s freshness, live role/flags/pilot/quiet/unsettled/caps, exact composer, durable claim and one-submit proof boundaries remain.

Evidence: worker/worker.py.diff;worker/static-verification.json;worker/verification.json;worker/ruff.txt;worker/git-diff-check.txt;tests/test_threads_growth.py.diff;tests/pytest-before-worker-repair.txt;tests/pytest-focused-after.txt;tests/pytest-growth-after.txt;both before-source.json and backup files.

This is software proof only. Parent owns independent review, safe-boundary runtime handling, any explicit single-action legacy receipt repair and the authorized exactly-one actual reply. No live reply success is claimed by these tests. Full PLAN-201/TASK-086 remain In Progress; no Done/archive/commit or Anti/Claude sign-off.

**Execution Done. Cần Claude Code verify + handoff.** Worker software repair milestone only.

# PLAN-201 phase5A integration contract

## Coordinator

`PublicActionPublisher(social_store, *, now=aware_UTC_clock).publish(action_key, browser, *, account, bindings, identity_account, role_allowed, enabled, quiet, min_spacing_seconds=0, target_url=None, preflight=None) -> PublishResult`.

`PublicationGate(allowed,bindings,identity_account,role_allowed,enabled,quiet,reason="")`; a mapping with exactly these dataclass-compatible fields is also accepted. `PublishResult(status,reason,action_key,url=None,submitted=False)` statuses are held, failed_before_submit, unconfirmed, posted. `submitted` means a submit may have occurred; it is not delivery proof.

`preflight` is REQUIRED for send. It receives a deep copy of the approved action. It runs once before composition and once immediately before the claim/submit. Caller must freshly validate policy for all source/selected turns/output, exact copy, current context and Foundation hash, pilot deadline, effective flags/role and any author/cooldown restrictions. Do not navigate or make a model/provider call while the composer is open. The callback can use already refreshed bounded context and current local state; do not blindly return its stored hashes if they have changed. Initial bindings and callback bindings must match the approved current text and immutable receipt.

Coordinator independently reads same-account unsettled evidence BEFORE feature/role flags, requires the approved us28qt pilot identity, refreshes browser.live_handle() before composition and at before_submit, validates reply parent URL, and checks original slot VN day + existing md5 jitter 0–25 minutes + 2-hour window. It never opens a browser, initializes schema or changes flags.

The hook calls SocialStorage.claim_action exactly once. That store atomically fences canonical and any applicable native row to submitting. Claimed submitted_at is copied into the driver proof immediately. Only strict observed exact full text/author/parent/permalink proof may finish posted. The driver must not clear that timestamp or replace submit flags from unrelated observations. Normal driver return with bad/missing proof is always unconfirmed, even if a returned observation claims submit_attempted=False. A definitely-pre-submit exception after claim can finish failed_before_submit only with explicit raw submit_attempted=False and matching attempt identity. KeyboardInterrupt/SystemExit preserve the fence/terminal unknown then re-raise. No unknown is auto-approved or resent; explicit approval is needed even after failed_before_submit.

## Browser

`create_post(text,dry_run=False,*,before_submit=None,proof=None)` adds optional compatible args; `reply(post_url,text,*,before_submit=None,proof=None)` keeps its existing signature. Exact full normalized composer text is checked before the hook. Each makes at most one actual submit attempt; no force retry, Control+Enter or second click following a possibly successful click. An inline-send helper returning False guarantees no inline click; only then may one ordinary Post button be selected.

Guarded original requires a bounded baseline read before the hook; observed new ID absent baseline, exact own full text, explicitly original-not-reply, no parent refs, aware created timestamp at/after the claimed second floor, observed after claim, and response/fresh-page payload evidence. Old identical profile candidates, replies, toast, missing URL, conflicting raw identity/kind/text/time, ambiguous multiple IDs and excessive payloads fail closed. Guarded reply uses bounded raw nodes and unambiguous explicit parent relation; it cannot splice a body from one record with a parent from another. Original freshness uses strict identity+baseline+time evidence, not a promise of exactly-once delivery.

## GrowthStorage compatibility

`public_action_holds(account)` and `public_budget(account,now=None)` delegate to lazy SocialStorage readers and never initialize canonical schema. `unsettled_replies(account)` preserves native legacy recovery rows; cross-lane/canonical holds are safety_only=True. A native growth row already managed by the canonical ledger is also safety_only=True and MUST NOT pass through legacy fuzzy recovery. Some safety-only dictionaries have no native id; never index id before checking safety_only. Flags off/expiry do not disable these reads.

Legacy begin_submission,finish_submission,update_status,switch_variant cannot modify a ledger-managed native growth row. The check and any allowed native update share BEGIN IMMEDIATE. Legacy begin_submission additionally blocks on cross-lane unknown/submitting/unconfirmed holds. save_own_post cannot overwrite a ledger-managed own row. Prepare a native approved row before creating its canonical action; after linking, transition through the canonical store. Existing followup insert-or-ignore does not overwrite an existing projection; phase6 still must gate the actual send and use canonical claim/outcome.

All public lanes in phase6 must call the safety reader before any feature toggle/expiry branch or old sender. Unresolved canonical/legacy evidence stays protected after rollback or disabled flags. Do not reconcile #2622 or remove it to activate the pilot.

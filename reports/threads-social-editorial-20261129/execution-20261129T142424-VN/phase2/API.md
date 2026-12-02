# SocialStorage integration contract — PLAN201 phase2

Constructor `SocialStorage(db_path=None)` stores a path only: no connect, mkdir, DDL or migration. `initialize_schema()` is the sole schema entry point; invoke only at the approved runtime/backup gate. It creates exactly growth_conversations and growth_public_actions in the existing SQLite file (tests used temporary files). Existing operations never initialize missing tables implicitly. `unsettled()` and `budget()` can read legacy-only DBs before those two tables exist; SQLite read failures are not treated as empty evidence.

## Shared transaction and native projections

`with store.transaction() as conn:` yields one BEGIN IMMEDIATE connection. Every writer accepts `conn=`; supplied write connections must already be in an explicit transaction. Savepoints roll back an individual ledger/native operation together and never commit the caller's outer transaction. Future GrowthStorage compatibility shims must use this same connection, not a second SQLite connection.

`native_ref` is optional, exactly `growth_posts:<positive_id>`, `own_posts:<positive_id>` or `followups:<positive_id>`. An applicable native row must already be prepared as approved, have this account and the exact draft. claim_action fences native and canonical state to submitting atomically; finish_action transitions both atomically, mapping posted→answered for legacy followups. New canonical-only lanes remain protected by unsettled(). Parent phase5A must wire every public sender through the safety reader even when new flags are off/expired. The store does not activate this integration itself.

Legacy status alias **unknown** is treated as unresolved alongside submitting/unconfirmed. It is actually used by PLAN186/188 publishers and PLAN189agent; it must not be bypassed by the new sender. No legacy unknown row is rewritten, cleared or retried here.

## Action APIs

- create_action(action_key, *, account,lane,text,bindings,root_thread=None,parent_thread=None,target_bot=None,slot=None,native_ref=None,receipt=None,now=None,conn=None)→dict. Same canonical/native identity and payload dedupe; conflicting payload raises ValueError. Native reference dedupe may return the existing canonical action_key, which callers must use.
- approve_action(action_key, *, bindings,now=None,conn=None)→bool. Explicit CAS draft/failed_before_submit→approved with matching current immutable hashes; no automatic retry of unknown.
- get_action(action_key, *,conn=None)→dict|None; list_actions(account,states=(approved,),limit=20,*,conn=None)→list.
- claim_action(action_key, *,account,bindings,identity_account,role_allowed,enabled,quiet,now=None,min_spacing_seconds=0,conn=None)→ClaimResult(allowed,reason,action). Flags/role/identity are trusted publisher inputs and must be current; bool1 is not accepted as True. The store does not perform browser identity or policy/model calls.
- finish_action(action_key,outcome,*,account,proof=None,error=None,now=None,conn=None)→bool. Outcomes posted/unconfirmed/failed_before_submit. Invalid posted proof leaves the hold intact. An existing unconfirmed record is immutable except strict posted reconciliation; repeated read failure cannot erase its first evidence.
- unsettled(account,*,conn=None)→list covering canonical and legacy unresolved records, without any flag/expiry argument.
- budget(account,now=None,*,conn=None)→dict: reply_24h,reply_1h,opener_24h,followup_24h,original_vn_day,last_public_at,unknown_history,reservations. Native_ref and normalized Threads permalink prevent ledger/projection double counting. Unknown/future/missing confirmed timestamps hold rather than become zero.

`bindings` must contain exactly context_sha256,voice_sha256,policy_sha256,draft_sha256 as64hex SHA256. Draft text is recomputed on create/approve/claim. Lanes: acquisition,opener,followup(new),legacy_followup,original. A bridge is a decision/receipt, not a separate quota lane. Null target_bot is allowed for neutral content; the future publisher authorizes that lane separately from concrete bot capability.

Reply limits are20rolling24h/3rolling1h; new opener3/24h and new followup2/24h are subcaps. Original limit3/dayVN and unique11:45/17:30/20:15 slots, formatted YYYY-MM-DD HH:MM. claim verifies sameVNday and not before slotbase; **publisher still enforces the approved jitter/window** and all pilot deadlines/author cooldown/policy/copy review. Same-account unresolved holds have no age expiry and apply before any lane budget.

## Publisher-supplied strict proof

posted proof fields: verified=True,action_key,account,draft_sha256,submitted_at(exact claimed timestamp),parent_thread(None for original),is_original(strictbool),url(HTTPS Threads permalink matching account/thread_id, no credentials),thread_id(single post code),observed_at(submitted_at≤observed_at≤finish now). Original additionally needs fresh=True and baseline_ids:list that does not contain thread_id. These are the future publisher's observed/verified evidence, not model claims or a toast. The store validates bindings and does not infer public success.

failed_before_submit requires not_submitted=True plus matching action_key/account/draft_sha256/submitted_at. It is accepted only while submitting; an unconfirmed action cannot be released this way. Only an explicit matching approval can reopen a definitely-pre-submit failed action.

## Conversation APIs

save_conversation(account,root_thread,turns,*,stage=conversation,bindings=None,bridge_state='',now=None,conn=None)→dict; load_conversation(account,root_thread,*,now=None,conn=None)→dict|None. Caller supplies the context list, merging prior relevant turns explicitly. Turn fields allowed: thread_id,parent_thread,speaker,author,text,created_at. No enrichment/contact/demographic fields; optional values are bounded strings. Bindings allow only known hash keys. Storage bounds to latest6publicturns in7days, read expiry never deletes rows or action proof. Stale writes/future or naive timestamps fail closed. All times are timezone aware and normalizedUTC; VN day logic usesUTC+07:00.

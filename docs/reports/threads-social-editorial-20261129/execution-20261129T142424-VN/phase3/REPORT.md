# PLAN201 phase3 — bounded conversation planner and receipts

Scope: new conversation.py, additive contextual.py namespace, new tests/test_threads_conversation.py. No other source/config/DB/process/public mutation by this phase. Phase1A87pass/0socket proof was complete before phase3 began.

Actual initial targeted result:62passed in3.58s,SOCKET_CONNECT_ATTEMPTS=0,VERIFY_EXIT=0. Ruff found one unused testimport. Review then found target=None could smuggle owned bot names/disclosed self-promotion through a generic neutral lane. Removed unused import, added targeted owned-identity/disclosure rejection and3regressions; ordinary mua/shop/bot topics remain allowed.

Final actual targeted command is recorded verbatim in pytest-no-network-final.txt:
65passed in2.45s
SOCKET_CONNECT_ATTEMPTS=0
VERIFY_EXIT=0
RuffF/E9all3PASS;AST3PASS;gitdiffcheck0;sourcehashesbefore/afterunchanged.

APIs:
- async plan_conversation(root,*,incoming='',turns=(),account='us28qt',root_thread,parent_thread,allowed_bots=(),media_state='none',media_required=False,media_text='',incoming_speaker='unknown',turn_speakers=())->(ConversationDraft|None,error).
- Pure context_fingerprint(root,**same_context_kwargs)->SHA256. Explicit root/parent/account/current-permission/speaker/media/text bindings. Only accountus28qt; actor roles root_author/other/self/unknown. Incoming unknown/self and unlabelled/unknown history hold. Opener with empty incoming/history uses defaults.
- ConversationDraft.sendable, .to_dict(), .policy_receipt and requested context/voice/policy/draft hashes. No permission granted by sendable: actual role/flag/identity/budget/fence remain publisher/worker requirements.
- revalidate_draft(record_or_dataclass,root,*,current_voice=None,text=None,**same_context_kwargs)->bool. No model call; current voice/catalog read unless current_voice is supplied. Revalidates schema/text/current context/parents/permissions/voice/version/catalog and both strict policy receipts. Manual edit requires new semantic assessment.
- contextual.SOCIAL_CONTEXT_MARKER / has_social_context (also conversation.has_context) recognize a separate social namespace including malformed/future markers. All22prior contextual functionASTsunchanged; receiptv1 has no changed behavior.

Sendable path uses at most3existingAIUseCases/AIPurpose.THREADS_REPLY calls: sourcepolicy,planner,outputpolicy. Sourceblocked/uncertain stops early. Model/provider/malformed output never creates fallback copy. Model selects skip/hold/conversation/bridge; neutral target/productNone, natural2..500length, no forcedquestion/buyerkeyword. Neutral only reuses existing hardtestimonial/unsupportedclaim patterns plus finite URL/commercial/owned-bot controls; not the old broad engagement keyword gate. Concrete bridges need allowed bot, disclosed ownership, realcontextquote, current compatiblecatalog and original copy/financial/canonicalURL checks. Refused marketing blocks bridge.

Tests cover broad/short/long neutral copy; all topic-policy outcomes; source+draft evaluation; metadata and quoted-evidence integrity; provider/malformed/schema errors; parent/role/voice/policy/draft tamper; media unknown; botpermission/catalogstock/price/offer/URL/financial controls; explicitrefusal; unknown/selfspeakers; legacy namespace; no extra model call in revalidation. Fake model/catalog/voice and networkdenial only. Synthetic labels are not human groundtruth or real-model topic/fact accuracy; no public activation or customer outcome claimed. Finite copy patterns may conservatively hold quoted CTA/owned-brand discussion. Runtime flag/role/readers/ledger integration and corpus review remain separate gates.

Execution Done. Cần Claude Code verify + handoff. Software helper only; no runtime/schema/role/public activation.

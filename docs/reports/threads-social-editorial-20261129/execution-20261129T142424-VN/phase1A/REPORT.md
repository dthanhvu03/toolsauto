# PLAN201 phase1A — semantic policy and voice adapter

Source scope only: new social_policy.py, voice.py, tests/test_threads_social_policy.py. No other source/config/DB/process mutation.

Actual first pass:85passed in6.37s,SOCKET_CONNECT_ATTEMPTS=0,VERIFY_EXIT=0; RuffF/E9PASS. Added explicit source-vs-own-experience prompt case and stored-receipt revalidation after parent integration request; final output follows in pytest-no-network-final.txt, Ruff and hashes in verification-final.json. These are synthetic-label contract tests, not human ground truth or real-model classification accuracy.

APIs: async assess_policy(root,*,incoming='',draft='',turns=(),media_state='none',media_required=False,media_text='',supported_facts=())->(PolicyDecision|None,error); parse_policy(raw_or_dict,root,**same_kwargs)->PolicyDecision|None; restore_policy(receipt,root,**kwargs) revalidates current context/version without model. PolicyDecision.allowed/matches/to_dict. policy errors are fixed invalid_input/provider_error/invalid_decision holds; source and draft assessed together. Media required needs understood plus nonempty description. No token-only topic blocking. One existing AIUseCases/AIPurpose.THREADS_REPLY call, no routing changes.

load_voice(path=None)->immutable VoiceSnapshot with foundation_id,schema_version/source version aliases,source_sha256/hash alias,source_status,prompt,owner_approved,provisional,guardrails. Reads current bounded bytes before content-keyed8entry cache; invalid/missing/oversize source raises VoiceLoadError, never stale fallback. Includes only selected Thread/addressing/voice-principle/rubric guidance; keeps declared authority and never loads feed examples or catalog overlay. Hash uses whole source bytes so any source edit requires fresh receipt.

Execution Done. Cần Claude Code verify + handoff. Software helper only; new feature remains unintegrated/defaultoff.

Final actual targeted output:87passed in3.25s;SOCKET_CONNECT_ATTEMPTS=0;VERIFY_EXIT=0;RuffF/E9all3PASS;AST3PASS. Source hashes stable during verification.

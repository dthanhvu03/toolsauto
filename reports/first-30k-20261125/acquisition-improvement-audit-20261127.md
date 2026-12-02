# Acquisition improvement audit — 2026-11-27 Asia/Saigon

Status: Read-only code audit and isolated verification completed; implementation stopped at the owner's explicit PLAN/code-conflict gate. No source edits or live application.

Owner request: "em cải tiến đi em, chứ token mình nhiều mà me".

## Verified findings
- PLAN-199 and latest handoff describe 400/1200/2400/1400 role caps (5400 total), Coordinator process/rest, and unchanged shared parser.
- Current source has ROLE_CAPS all None, Coordinator prompt requiring process, newsfeed/tuong_tac behavior, and an already-changed morning_analysis.py. Existing WIP is preserved; this audit does not approve, revert, or attribute those changes.
- choose_queries at morning_shift.py:537 discards catalog_names. Exhausted seed/query history returns []; _research_posts then falls back to generic newsfeed.
- Pure reproduction (real current function, example names, no catalog/customer DB access):
  shopee: seed_queries_used=20; catalog=["Micro Boya BY-V"]; actual_queries=[]
  store: seed_queries_used=10; catalog=["CapCut Pro"]; actual_queries=[]
- Action prompt schema omits tuong_tac while later guidance and current action validator include it.

## Actual verification
From /home/vu/toolsauto, WSL:
PYTHONDONTWRITEBYTECODE=1 venv/bin/python -B -
The stdin runner imports socket and pytest, overrides socket.socket.connect and connect_ex with a function that records and rejects attempts, then calls:
pytest.main(['tests/test_morning_shift.py', 'tests/test_threads_growth.py', 'tests/test_first30k_continuous.py', '-q', '-p', 'no:cacheprovider', '--tb=short'])

Actual output:
301 passed in 7.70s
SOCKET_ATTEMPTS=0
Process exit_code=0.

The separate pure reproduction uses runpy.run_path('tests/test_morning_shift.py')['shift'], query_history initialized to the lane's existing seed pool, and shift.choose_queries(lane, state, catalog). It returned the empty lists above, exit_code=0.

These are baseline tests and a reproduced acquisition gap, not proof of a new implementation, publication, customer acquisition, or business outcome.

## Concrete proposed bounded change for Anti/owner decision
1. Keep validated observed v2 next_query highest priority.
2. Add bounded, sanitized queries derived from the current lane's actual supplied catalog_names before falling back to generic newsfeed. Mark them catalog_bootstrap, never confirmed customer demand. Reuse casefold/history deduplication; no extra model request.
3. Tests cover exhausted seeds plus catalog, duplicate prevention, invalid/URL-only catalog, validated-model priority and lane isolation.
4. Reconcile the Action prompt schema with current allowed actions only after the plan's WIP boundaries are explicitly reconciled.
5. Expected source/test scope: morning_shift.py and tests/test_morning_shift.py; optional prompt-only morning_agents.py fix (maximum three files). Preserve public-action guards and current WIP.

## Escalation / next action
AGENTS instructions supplied by owner explicitly require stopping when PLAN conflicts with actual code. PLAN-199 must be reconciled by Antigravity, or the owner must explicitly waive that gate for this bounded follow-up, before source implementation. No implicit approval of unrestricted tokens, new public-action rights, new shift/window, Store hold lift, provider/account/schedule/money/customer DB changes, restart, commit/push/archive.

Source SHA256 at audit and documentation write:
morning_agents.py: abd3c9f9d2bb767e8497fe0dbafa2ffcfac88880b711806d87173fc0af4545dc
morning_shift.py: 6e8933e20365c6aa37009d89d92f9483f7cb99a598b9c75d0ed67dfc8a965d27
morning_analysis.py: 14617de0a2278d1f115e2c5d73af1eadc41b2617d10acc763e4b879e1f7e44fe

# PLAN-201 Phase 4 — editorial generation helper

Scope: `editorial.py`, additive `write_editorial_post()` in `content.py`, and `tests/test_threads_editorial.py`.

Final targeted command: `venv/bin/python -B reports/threads-growth-quality-20261128/phase4-20261129T004350-VN/verify-no-network.py tests/test_threads_editorial.py -q -p no:cacheprovider --tb=short`

Actual output: `34 passed`; `SOCKET_CONNECT_ATTEMPTS=0`; `VERIFY_EXIT=0`. Ruff F/E9 passed for all 3 files; AST parse passed for all 3; scoped `git diff --check` exit 0. Before/after source hashes matched during tests. Full output and hashes are in `pytest-final.txt`, `ruff-final.txt`, `diff-check.txt`, and `verification-final.json`.

Independent review caught and the final tests cover forged noncanonical idea definitions, plus receipt pillar/mechanic tampering. Generation remains draft-only: it calls the existing AI use case, validates voice/policy/deduplication and stores bindings; it never approves, writes the production DB, or sends. Tests use fakes and network denial, not human labels or real-model quality evidence.

No browser/provider/public/customer action or runtime/config/role/production-schema change occurred.

Execution Done. Cần Claude Code verify + handoff. Phase 4 helper only; rollout gates remain.

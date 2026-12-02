# Publication extraction repair — independent helper proof

Scope: only `app/features/threads/growth/browser.py` and `tests/test_threads_public_actions.py`; exact pre-edit WIP copied under `before/`. No real browser/model, production DB/config/process or public-send operation was run. This is software proof, not confirmation that a live post has succeeded.

## Finding

`GrowthBrowser.create_post()` reads raw captured + embedded JSON through `_publication_nodes()` before calling `before_submit`. The previous raw >16-payload check rejected ordinary non-post JSON response noise. `_original_observation()` uses the same helper after the click, where the same noise can instead prevent strict confirmation. Live historical logs preserve only `ValueError`, so the precise historical throw is not traceable from those logs alone. The realistic no-network driver+ledger reproduction establishes both failure modes deterministically.

## Repair

A bounded conservative relevance scan retains an entire payload whenever the existing candidate shape (string `code` + dictionary `user`) appears anywhere within it. Caption is deliberately not required, so incomplete late observations can still invalidate proof. No subtree is pruned. Every selected payload is processed by the existing strict full traversal. Relevant payload cap16, node12000, depth40, post128 and fanout guards remain. Screening itself fails closed at node12000/depth40/fanout. Diagnostic reason codes and numeric counts contain no post body, author, ID or URL.

Only `_publication_nodes` changed among existing browser functions; `_publication_budget_error` added. AST comparison confirms49 existing functions, including composition, one-click, identity, original/reply proof and context reader functions, unchanged. Source hashes and AST results: `helper-verification.json`.

## Actual verification

Before source repair, new regressions: `4 failed, 11 passed, 97 deselected in 22.24s`; `SOCKET_CONNECT_ATTEMPTS=0`, `VERIFY_EXIT=1`. The three driver modes reproduced before-noise held/no click, after-noise unconfirmed/one click and both-noise held/no click. Full output: `pytest-regression-before.txt`.

Initial full public action suite after repair: `112 passed in 26.43s`; `SOCKET_CONNECT_ATTEMPTS=0`, `VERIFY_EXIT=0`. Full output: `pytest-public-actions-after.txt`.

Final command:

```
./venv/bin/python -B reports/threads-growth-quality-20261128/phase4-20261129T004350-VN/verify-no-network.py tests/test_threads_public_actions.py tests/test_threads_context_reader.py tests/test_threads_social_storage.py -q -p no:cacheprovider --tb=short
```

Final actual output: `274 passed in 30.35s`; `SOCKET_CONNECT_ATTEMPTS=0`, `VERIFY_EXIT=0`. Full output: `pytest-relevant-after.txt`.

The final tests cover noisy captures before/after submit, ledger+native fencing before the single click, strict successful original proof, late conflicts (author/text/kind/time/incomplete caption), nested metadata observations,17 relevant payloads both before/after click, retained unknown holds/no retry, all budget guards and usable16-payload/128-post boundaries.

`./venv/bin/ruff check app/features/threads/growth/browser.py tests/test_threads_public_actions.py`: `All checks passed!`. AST parse both files: PASS. Scoped `git diff --check`: exit0, no output. Narrow before-WIP diffs saved as `browser.py.publication-fix.diff` and `test_threads_public_actions.py.publication-fix.diff`.

Runtime reload and a natural-slot public proof remain the parent task's responsibility. No claim of live resolution, Anti/Claude verification, Done or archive is made.


## Second repair after actual no-submit diagnostic

The first bounded tree prescreen still rejected large but provably non-post background JSON (actual runtime `publication_budget_screen_fanout` before the submit hook/click). It is superseded by streaming canonical compact JSON key-presence screening. `JSONEncoder.iterencode(..., allow_nan=False)` is fully consumed, with a rolling six-character tail to match both code/user keys across chunk boundaries. All payloads share a new4MiB encoded-character screen bound; oversize, unsupported values, NaN/cycles/serialization failures hold. Every candidate payload is retained whole, without requiring caption or pruning metadata. The relevant16-payload/node12000/depth40/post128/fanout strict walk is unchanged.

Separate exact WIP backup: `before-second-patch/`. The initial `before/` backup remains unchanged.

New regression-before output: `7 failed, 115 deselected in 2.60s`, zero sockets, `VERIFY_EXIT=1`; file `pytest-second-regression-before.txt`. Failures reproduce realistic large background JSON both before and after composer submission, and missing fail-closed serialization/total-character bounds.

Final combined actual output: .................................................................        [100%]; 281 passed in 75.69s (0:01:15); SOCKET_CONNECT_ATTEMPTS=0; VERIFY_EXIT=0. File `pytest-second-relevant-after.txt`. Ruff: `All checks passed!`. Both AST parses PASS, scoped whitespace exit0. Relative to the original before-WIP,49 existing browser functions remain unchanged; only `_publication_nodes` changes and `_publication_budget_error` is added, plus the new screen character constant. Details: `helper-second-verification.json`, both `*.second-publication-fix.diff` files and refreshed total fix diffs.

No live browser, model, production DB/config/process mutation or public action was performed by the helper. Parent must rerun the no-submit live diagnostic before any separately authorized action.

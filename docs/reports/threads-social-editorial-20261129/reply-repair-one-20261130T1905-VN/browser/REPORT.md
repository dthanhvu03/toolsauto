# Browser helper repair verification

Changed source scope: app/features/threads/growth/browser.py only.

- Added screened_thread_context shared by initial reader and worker preflight API. It streams a bounded4MiB encoding screen, retains complete potentially relevant code+user payloads including incomplete and late observations, then uses the unchanged strict parser/caps. No16-payload cap increase. Encoding uncertainty and screen overflow hold.
- Added versioned social_context_binding(snapshot, media_required=True). Default retains raw media metadata hash. ExplicitFalse binds semantic text/identity/timestamps/topology/order/completeness/media-presence/understanding while excluding raw CDN metadata; caller must first prove both policies allow self-sufficient text and canonical receipt validation. No policy/media understanding is inferred in this helper.
- Kept _context_snapshot/rawcontext_hash and strict parser/publication/composer/single-click functions unchanged. 46 existing top-level/class functions AST-identical; only read_thread_context changed to reuse shared screening. Two new top-level helpers.

Actual commands and output:

```text
venv/bin/python -B /mnt/c/Users/Admin/Documents/Codex/2026-11-30/t-o-n-i-dung-review-2/work/replyhash_verify_browser.py
helper_contract_checks: PASS
late_conflict_preserved: conflicting_post_identity
incomplete_payload_cap_preserved: context_budget_payloads
encoding_uncertainty_held: context_screen_encoding
required_media_raw_hash_still_bound: true
text_sufficient_binding_excludes_cdn_only_change: true
protected_existing_functions_unchanged:46
changed_existing_functions:[GrowthBrowser.read_thread_context]

venv/bin/ruff check app/features/threads/growth/browser.py
All checks passed!

git diff --check -- app/features/threads/growth/browser.py
exit0; no output
```

No real browser, network/model call, production DB, process/restart, config, send, commit or archive. Worker/test integration and independent root review remain separate.

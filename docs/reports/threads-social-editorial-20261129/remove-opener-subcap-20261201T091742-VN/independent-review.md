# Independent Codex review — opener-only subcap removal

Reviewed 2026-12-01T09:22:59.938882+07:00. Reviewer is a separate Codex agent, not Anti/Claude sign-off. **No remaining source/test blocker found for the bounded amendment.** Runtime reload and any natural public-send result remain separate proof gates; this review does not claim them.

## Independently checked scope and exact behavior

- All38 protected release paths were hashed against before-runtime.json. Exactly the three authorized paths changed: worker.py, social_storage.py, tests/test_threads_social_storage.py.
- Independently parsed both production modules with AST, removed only GrowthWorker.publish_social_actions or SocialStorage.claim_action from both before/current trees, and required full remaining module AST equality. Reconstructed the exact intended textual transformation and required full current text equality. Both checks passed in the reviewer audit; no unrelated method/global/import drift.
- Worker removes only usage[opener_24h] < social_openers_per_day. Explicit social_openers_per_day >0 lane enablement preserves zero/negative-off behavior. Current config/role/quiet/pilot/context/receipt/bridge/refusal checks, posting_quota, followup subcap, and publisher preflight callback remain intact.
- Atomic claim removes only opener3/24h branch. Shared reply20/24h and3/1h, followup2/24h, original3/VNday/slots/fresh baseline, spacing, unknown-history/unsettled holds, strict authorization/bindings, native projection move and CAS submitting remain unchanged. Budget metrics retain opener_24h. Proof validators and sender/composer logic are untouched.
- All preexisting test function bodies/class definitions are independently AST-identical. The one intended decorator change replaces obsolete opener3cap expectation with opener shared20cap. Four regression functions were added: fourth-opener claim, shared hourly cap, unknown hold preservation, and isolated worker positive1/3/zero-off preflight.

## Test evidence examined

New focused regressions before source patch: **3 failed, 1 passed, 87 deselected in4.37s**, zero socket attempts, exit1. Failures were actual opener_cap on the fourth claim and blocked publisher calls at positive1/3; zero-off case already passed.

Actual full storage-module after-patch output:

```text
COMMAND ["venv/bin/python", "reports/threads-growth-quality-20261128/phase4-20261129T004350-VN/verify-no-network.py", "tests/test_threads_social_storage.py", "-q", "-p", "no:cacheprovider", "--tb=short"]
........................................................................ [ 79%]
...................                                                      [100%]
91 passed in 5.07s
SOCKET_CONNECT_ATTEMPTS=0
VERIFY_EXIT=0
```

Tests use real temporary SQLite. The fake worker test invokes both outer and publisher callback preflight with usage3, configured positive1/3, and zero-off. Fake publisher returns held, with no browser network or public submit. Broader tests/static checks are handled by root and are not duplicated or claimed here. An initial reviewer formatting assertion expected a6-case focused output, but the helper had produced the stronger full91-pass module result; only that evidence-format assertion failed, with no source/test failure or file write.

## Reviewed source hashes

- worker.py: 92e6f90e5e784c58e38091be5f887c5ecb478d11597580ebb81e4c197ac147b8
- social_storage.py: 4518ff854d802de509023a612750c13614c856419f988c475bf7e8254837a5c0
- tests/test_threads_social_storage.py: 484aec1a14c92825c93974624d572cb1626c1969415bfa2aca4111e3d963f974

Positive compatibility config still appears numerically as3 but no longer acts as a ceiling, as documented by source comment and owner amendment. No fourth source/config/UI file is required. Existing oldest20 batching and old receipt behavior are outside this change. Do not claim31approved will all send or that shared20/3 limits were removed.

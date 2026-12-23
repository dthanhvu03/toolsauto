# PLAN-201 owner-authorized activation — newly generated action approval

User directly requested enabling and running social/editorial. Parent recorded the bounded two-file scope amendment before these edits. This helper only changed worker.py and tests/test_threads_growth.py; it did not operate production DB/config/roles/processes/browser/model/network or update governance documents.

## Change

Fresh conversation/opener/follow-up and editorial actions may become approved during creation when the current runtime config enables the correct lane within the valid seven-day pilot and the current account role permits it. Approval revalidates the canonical source/body/parent/context, policy, voice/catalog and exact text bindings. Quiet hours, global enabled, own-post permission, subcaps and shared unresolved-send hold are checked again after model generation.

Creation and approval share one SQLite transaction. A second nonexistence check prevents approving an action created during generation; there is no backlog sweep. Existing drafts remain drafts when a later enable occurs. Existing publisher preflight, account identity, atomic quota/native fencing, strict proof and single-submit handling were not changed.

A snapshot older than60seconds after generation fails approval safely; it is retained as a draft. This is an availability limit, not permission to weaken context or proof guards. #2622 remains a blocker to any fresh public send.

## Actual verification

Targeted command and output: targeted-final.txt.
```text
39 passed,347 deselected in5.93s
SOCKET_CONNECT_ATTEMPTS=0
VERIFY_EXIT=0
```

The first targeted run (targeted.txt) was38passed/1failed: an existing own-post follow-up test still expected draft-only behavior. Its expectation was updated to owner-authorized approval; no safety assertion or publisher guard was weakened.

Full ten-module suite command and output: pytest-final.txt and pytest-final.xml; module counts/hashes in verification.json.
```text
3 failed,1037 passed in28.81s
SOCKET_CONNECT_ATTEMPTS=0
VERIFY_EXIT=1
```

Required subset Growth386 + customer acquisition140 =526passed,0failed. The three wider runtime-fixture failures match the previous verified baseline exactly (per-keyword close count and two profile-identity fixtures). All other modules have zero failures. The wider suite is not fully green.

AST:2passed. Ruff:exit0,All checks passed! Scoped git diff --check:exit0. static-checks.json contains actual commands/output. Eighteen regressions cover late global/flag/role/pilot/quiet/cap changes, new unresolved native rows, stale context and leaving preexisting drafts unapproved after enabling.

Source backups and baseline-hashes.json preserve preexisting WIP. delta.patch shows only this helper's logical delta. Release hashes follow in verification.json; release_ready means these software checks pass with the three declared baseline exceptions, not actual public-send/runtime success or human review.

Independent read-only review by Codex helper `/root/unconfirmed_evidence` found no remaining blocker in this delta: creation/approval transaction and fresh existence check prevent backlog promotion; all live authorization/expiry/quiet/unresolved/context checks are preserved and existing publisher guards are unchanged. This is not Claude/Antigravity sign-off.

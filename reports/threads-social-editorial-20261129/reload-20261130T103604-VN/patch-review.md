# PLAN-201 reload patch review

Reviewer: independent Codex helper; read-only source audit and focused local fake verification. Review timestamp: 2026-11-30T10:37:00+07:00.

## Verdict

No material blocker found for the owner-authorized safe-idle reload of Threads_Growth. This is a bounded patch review, not Antigravity or Claude sign-off and not proof of a real public send or pilot outcome.

- `app/features/threads/growth/worker.py:176-180` accepts only bounded lowercase internal reason codes and otherwise returns `unknown`. The hold logger at lines855-857 records the code rather than raw post text, ID, URL, handle or model explanation. Reader, context-material and planner hold paths now supply categories.
- Worker media mapping at lines847-851 separates media presence from semantic dependency: absent or unread media can be assessed as unknown and optional. The unchanged `social_policy.py:211-223` prompt explicitly requires uncertain when the meaning depends on unread image/video; policy parser and ConversationDraft.sendable continue to reject uncertain decisions. The change does not open or infer media.
- `test_checkpoint_safeguards_1411` still has the prior Cashbot-only role assertion at current line2160; the same assertion appears at HEAD line1464. This explains the previously reported wider Growth test mismatch with the owner-approved live role for both bots. This helper did not rerun or change that broader suite.

## Exact focused verification

Executed from PowerShell through WSL Ubuntu (no report redirection during the run):

```text
wsl.exe -d Ubuntu -- bash -lc 'cd /home/vu/toolsauto && PYTHONDONTWRITEBYTECODE=1 ./venv/bin/python -B reports/threads-growth-quality-20261128/phase4-20261129T004350-VN/verify-no-network.py tests/test_threads_growth.py -q -p no:cacheprovider --tb=short -k "phase6_text_sufficient_opener_allows_unread_or_unknown_media or phase6_media_dependent_unknown_context_stays_held or phase6_context_reader_hold_logs_bounded_reason_without_post_content or phase6_new_opener_autoapproved_then_real_guarded_publisher_confirms"'
```

Actual terminal output, command exit code0:

```text
.....                                                                    [100%]
5 passed, 385 deselected in 5.78s
SOCKET_CONNECT_ATTEMPTS=0
VERIFY_EXIT=0
```

The selection is five cases: two parameterized text-sufficient cases (missing metadata, attached media), one uncertain media-dependent hold, one bounded reader-reason log, and the existing guarded new-opener publication integration test. Models, browser and database are local fakes/temporary fixtures. Socket connections were denied by the existing verification wrapper. No further tests were run by this helper.

## Runtime checks to perform after safe idle reload

Verify new PID and matching fresh heartbeat, unchanged enabled pilot/roles/caps and other process metadata, and inspect newly appended stderr/log bytes rather than historical lines. On the next complete cycle, find `Threads social candidate held (<reason>)` and reconcile hold-category totals with `growth: vòng xong` counts. Preserve all unresolved-action holds and do not force a post outside the approved slots. This helper did not stop/restart a process, modify source/configuration/production data, or invoke a live browser, provider or public action. Runtime results belong in the main reload report.

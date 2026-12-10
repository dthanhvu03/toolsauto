# Catalog acquisition improvement

## Verified acquisition follow-up — 2026-11-27 17:35 VN

- Exactly three source/test files changed relative to the owner-approved input baseline: morning_shift.py, morning_agents.py, test_morning_shift.py. Existing WIP preserved.
- Selection order: validated observed model query > unchanged unused seed > bounded catalog bootstrap > existing newsfeed fallback. Catalog bootstrap is not evidence of customer demand and does not invent evidence_ids.
- Catalog handling: at most24 supplied names,500raw chars/name; Unicode/whitespace normalization; URL/control/command-like/generic-only rejection; whole-word product prefix at most80chars/10words; three finite suffixes; final query at most100chars/14words. Query history and duplicates use the same normalized key. No extra model call or state namespace.
- Action schema now explicitly lists existing tuong_tac. This changes guidance only, not action permissions.
- Actual final combined suite: **328 passed in8.22s; SOCKET_ATTEMPTS=0**, exit0 (baseline301;27newparameterizedcases). Ruff, AST and scoped whitespace pass.74existing Morning functions unchanged; shared parser/browser/PLAN194/policy hashes unchanged. Incremental diff and hashes retained.
- Before/after synthetic examples: exhausted seeds returned[] before; now Micro Boya BY-V/CapCut Pro receive catalog queries, three variants each without replay; invalid command-like name rejected. These are fixtures, not actual inventory research or buyer demand.
- Independent review found one raw '&' rejection gap, repaired with regression; final read-back found no remaining actionable finding. This is not Anti/Claude sign-off.
- Proof: experiments/first-30k-20261125/catalog-acquisition-20261127/{verification.json,suite-output.txt,baseline.json,scoped-source.diff,examples.json,REVIEW.md,*-runner.txt}. Commands below reproduce verification; model/browser/public actions are fake or absent.
- No live application, restart/new shift, real model/browser/vendor/public action, policy/account/provider/schedule/product/price/wallet/customer DB change, commit/push/archive. Existing guards and token WIP unchanged.
- Next: Claude Code verify + handoff; owner-authorized runtime application remains separate, with existing ready/intent/unknown/deadline/profile/Store gates retained. Software is Verified, not task Done/archive or business-goal completion.

Actual commands from /home/vu/toolsauto (WSL):

    PYTHONDONTWRITEBYTECODE=1 venv/bin/python -B - < experiments/first-30k-20261125/catalog-acquisition-20261127/suite-runner.txt
    PYTHONDONTWRITEBYTECODE=1 venv/bin/python -B - < experiments/first-30k-20261125/catalog-acquisition-20261127/lint-runner.txt
    PYTHONDONTWRITEBYTECODE=1 venv/bin/python -B - < experiments/first-30k-20261125/catalog-acquisition-20261127/examples-runner.txt

Actual suite output:

    328 passed in 8.22s
    SOCKET_ATTEMPTS=0

Actual Ruff/AST output:

    All checks passed!
    AST_PARSE=PASS
    UNCHANGED_MORNING_FUNCTIONS=74
    ONLY_ACTION_CLASS_PROMPT_CHANGED=PASS
    SHARED_GUARD_HASHES_UNCHANGED=PASS
    SCOPED_WHITESPACE=PASS

**Execution Done. Cần Claude Code verify + handoff.**

## Runtime application — 2026-11-27 18:07:22 VN

Owner explicitly requested loading the code into the running shift. The old shift had already ended17:47:53VN27Nov2026 and no Morning process remained. The existing main was started once and opened its standard four-hour window.

- Live PID192253; correct venv Python -B morning_shift.py; process start identity verified.
- New shift **18:04:00–22:04:00 on27November2026 Asia/Saigon**.
- Before launch: ready=null, no pending context or unsafe active/complete/bound/blocked/executing/unknown Morning jobs, no profile owner/lock, shared own_posts unknown count0.
- Verified source hashes matched the328-test build before/after launch. All three old replied records and217closed records remained; counters3/0 unchanged at first-pass readback. Nothing was reset to force progress.
- Byte backups of Morning state, PLAN194 continuous state and policy were read back; growth SQLite backup quick_check=ok. Backup/application artifacts in experiments/first-30k-20261125/catalog-acquisition-20261127/apply-20261127T110359Z.
- Actual runtime log11:04:00Z: catalog query 'Tai nghe Bluetooth Lenovo LE302 với chất lượng âm thanh mua ở đâu'. Coordinator completed. Thus the new catalog-selection path and live model dispatch were exercised.
- **First-pass limitation:** Filter request timed out at18:05:27VN with zero text; job terminal_error. Classifier/Action were not called, ready stayed null and log states 'lỗi khi đọc bài, chưa gửi'. Store logged 'đang giữ, không gọi model', then runtime rested two minutes. This is not a successful four-role pass or a new posting/customer/order.
- Independent read-only verification confirmed PID/window/history/query/Coordinator completion/Filter timeout/no-send.
- Existing Store hold, quota/claim/unknown/deadline/profile guards remain; no source/policy/provider/account/schedule/product/price/wallet/customer DB changes, guard bypass, commit/push/archive. No old-state restoration.
- Software application is complete. Provider timeout and known submit/profile guard integration remain operational limitations; no complete pipeline/live posting/business proof claimed.

Actual launch used subprocess.Popen([venv/bin/python,'-B',morning_shift.py],cwd=/home/vu/toolsauto,start_new_session=True,stdin=DEVNULL,stdout=runtime.stdout.log,stderr=STDOUT), PYTHONDONTWRITEBYTECODE=1. Source/state readbacks and exact fresh log lines are retained in launch.json, startup-verification.json, progress-verification.json and application-result.json.

**Execution Done. Cần Claude Code verify + handoff.** Runtime loaded; first full pass/business outcome pending.

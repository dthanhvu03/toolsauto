## Baseline comparison before feature edits

Command: venv/bin/python -B reports/threads-growth-quality-20261128/phase4-20261129T004350-VN/verify-no-network.py tests/test_threads_growth.py tests/test_customer_acquisition.py tests/test_customer_agent_runtime.py -q -p no:cacheprovider --tb=short

Actual result: 399 passed, 3 failed in14.21s; SOCKET_CONNECT_ATTEMPTS=0; VERIFY_EXIT=1.

The three additional runtime tests already failed before feature source edits:
1. test_scan_stops_after_two_consecutive_page_errors_and_closes_browser expects one close, while existing phase1 opens/closes per keyword (two closes).
2. test_queue_reaches_eligible_row_after_hold_and_does_not_mutate_held_rows: existing fake profile identity does not match; sender fails closed.
3. test_help_reply_without_legacy_metadata_never_gets_sales_link: same existing profile identity mismatch.

Required Growth+customer tests contribute391passes in this baseline. Preserve these failures in final comparison; do not alter account identity or per-keyword browser behavior to make outdated fixtures pass. Full baseline output baseline.txt. New feature must pass its actual required suite and introduce no additional failures in wider comparison.

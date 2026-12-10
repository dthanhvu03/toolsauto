# PLAN-196 — Morning shift submit safety

Executor: Cursor. Không restart ca đang chạy, không gọi Xingchi/vendor, không đổi lịch Codex, giá, ví hay dữ liệu khách. Không commit.

## Phạm vi đã sửa
- `experiments/first-30k-20261125/morning_shift.py`
- `app/features/threads/growth/browser.py` — kiểm tra đúng bài trước khi gõ, kể cả khi ô soạn còn hiện; callback ngay trước cú bấm; `live_handle()` đọc DOM, không dùng cache.
- `tests/test_morning_shift.py`
- `tests/test_threads_growth.py`
- `experiments/first-30k-20261125/MORNING-SHIFT-SPEC.md`

`floor_agent.match_offer` không đổi. Ca sáng dùng `fit_deal` / `fit_offer` riêng.

## Proof

Lệnh:

```
/home/vu/toolsauto/venv/bin/python -m pytest tests/test_morning_shift.py tests/test_threads_growth.py::test_reply_refuses_a_composer_on_the_wrong_post tests/test_threads_growth.py::test_reply_reports_deleted_post_when_threads_redirects_home tests/test_threads_growth.py::test_reply_clicks_unlabeled_round_send_button -q --tb=short
```

Output:

```
....................                                                     [100%]
20 passed in 4.13s
```

Lệnh bổ sung cho reply cũ vẫn trả None khi không có bằng chứng permalink:

```
/home/vu/toolsauto/venv/bin/python -m pytest tests/test_threads_growth.py::test_reply_inserts_text_when_keyboard_type_is_swallowed -q --tb=short
```

Output:

```
.                                                                        [100%]
1 passed in 4.64s
```

Ruff trên bốn file code/test: `All checks passed!`

Không mở Threads, không POST Xingchi, không ghi state sản xuất trong các test này. State nằm ở file tạm của pytest.

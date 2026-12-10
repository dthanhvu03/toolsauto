# PLAN-197 — Morning shift hiểu nhu cầu rồi mới tham gia

Executor: Cursor, theo yêu cầu trực tiếp của chủ bot trong cùng lượt. Không restart ca, không gọi Xingchi/vendor, không đổi lịch Codex, giá, ví, dữ liệu khách. Không commit.

## Phạm vi

- `experiments/first-30k-20261125/morning_shift.py` — tìm theo quan sát, đọc ngữ cảnh, quyết định theo schema, khớp món trước khi gắn link.
- `app/features/threads/growth/browser.py` — bằng chứng bài cha lấy từ quan hệ reply trong payload.
- `tests/test_morning_shift.py`, `tests/test_threads_growth.py`
- `experiments/first-30k-20261125/MORNING-SHIFT-SPEC.md`

Giữ nguyên các chốt PLAN-196 đã đúng: `None` không phải thành công, lỗi sau khả năng submit giữ `unknown`, handle đọc trên trang, sai bài đích thì chưa bấm.

## Không làm

- Không thêm framework, daemon, hàng đợi.
- Không sửa `floor_agent.match_offer`.
- Không đổi policy/lịch PLAN-194. Lane Shopee dùng `claim`/`record` sẵn có. Lane Store là tài khoản khác, không ghi sổ `us28qt`.
- Không dán URL Shopee. Policy chỉ cho đúng URL Cashbot.

## Việc sửa

1. Truy vấn: một câu mỗi lượt, có lý do từ quan sát. Hết hướng thì nghỉ. Feed không chiếm suất trước bài tìm kiếm.
2. Model nhận nguyên văn. Schema: nhu cầu, bằng chứng, dữ kiện thiếu, sản phẩm, hành động, lý do. Chỉ `de_nghi` đã được code kiểm mới có thể gửi.
3. Khớp món: token chung hoặc thương hiệu chung không đủ. Thời hạn không đọc được thì chưa rõ, không coi là không yêu cầu.
4. State ghi qua file tạm rồi thay. File hỏng thì không gửi. `chon=0` thắng fallback cũ. Nháp phải thuộc đúng `started_at` của ca hiện tại.
5. Ngay trước cú bấm: hết ca, tín hiệu dừng, rồi `claim` của PLAN-194. Sau đó mới ghi `intent`.
6. Thành công chỉ khi đủ câu, đúng link và `parent_code` từ quan hệ reply.

## Kiểm chứng

Pytest cô lập trên state tạm và browser giả. Không mở Threads, không POST Xingchi, không ghi state sản xuất.

## Proof

Lệnh:

```
/home/vu/toolsauto/venv/bin/python -m pytest tests/test_morning_shift.py tests/test_threads_growth.py::test_parent_code_comes_from_the_reply_relation tests/test_threads_growth.py::test_reply_refuses_a_composer_on_the_wrong_post tests/test_threads_growth.py::test_reply_reports_deleted_post_when_threads_redirects_home tests/test_threads_growth.py::test_reply_inserts_text_when_keyboard_type_is_swallowed -q --tb=line
```

Output:

```
...........................                                              [100%]
27 passed in 1.83s
```

Ruff trên `morning_shift.py`, `browser.py`, `test_morning_shift.py`, `test_threads_growth.py`: `All checks passed!`

Tiến trình ca đang chạy là pid 4035942, khởi động 2026-11-27T02:12:02Z, trước bản này. Không tắt.

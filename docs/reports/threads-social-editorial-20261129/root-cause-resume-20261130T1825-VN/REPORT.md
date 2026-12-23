# Nguyên nhân gốc rễ và bằng chứng tiếp tục PLAN-201

Kiểm tra lúc 2026-11-30T18:29:34.232301+07:00. Tiếp tục từ câu hỏi chưa được trả lời trong chat trước. Không triển khai PLAN-202 review Shopee.

## Hai lỗi đã xác nhận

1. **Thứ tự tạo nháp và đăng bài ngược nhau.** Worker kiểm tra đăng trước, sau đó mới tạo editorial. Nháp mới phải chờ thêm vòng, có thể hết cửa sổ slot hai giờ. Bản sửa đã tạo nháp đến hạn trước lượt publish trong cùng vòng. Regression tương ứng: `test_phase6_post_queue_publishes_new_due_editorial_same_cycle`.
2. **Bộ đọc bằng chứng tính dữ liệu nền vào ngân sách đọc bài.** Tái hiện trên trang thực: 24 JSON payload làm helper cũ ném ValueError; helper mới lấy được 21 quan sát bài. Bản lọc đầu còn vướng fanout do vẫn duyệt JSON nền lớn để tìm dấu hiệu bài. Chẩn đoán composer có 40 payload nhưng 36 không chứa bài; chỉ 4 payload liên quan đã cung cấp 45 quan sát. Trace thực xác nhận dừng ở bước baseline trước claim/click, action vẫn approved. Bản cuối sửa cả việc chọn payload và việc sàng lọc dữ liệu nền, giữ giới hạn và các guard xác minh.

Log lịch sử của slot sáng chỉ lưu tên ValueError, nên không thể gán chính xác mọi lần miss cho cùng một stack. Hai lỗi trên được xác nhận bằng code, regression và tái hiện trực tiếp.

## Lỗi sau gửi còn thiếu thông tin

Lần gửi bù 18:02:48 có đúng một submit. Bài thực được tạo 18:02:49, nhưng bước xác nhận tức thời trả RuntimeError. `PublicActionPublisher` chỉ giữ tên loại exception, bỏ message/trace; bằng chứng lưu lại không đủ xác định nhánh lỗi cụ thể. Không gán lỗi này cho timeout, thiếu proof hoặc lỗi Threads khi chưa có căn cứ. Sau đó bài đã được đối chiếu bằng exact fresh-page proof và chuyển posted, không gửi lại.

## Bằng chứng mới từ worker tự chạy

- Slot 17:30: worker tự tạo action lúc 18:21:17, gửi 18:22:20.101438, xác nhận posted 18:22:23.058771 ngày 30/11/2026 giờ VN.
- Link: https://www.threads.com/@us28qt/post/DgXSXgzCT1-
- Proof lấy ngay từ `response_payload`, đúng author, exact content/hash, bài gốc mới ngoài baseline; canonical validator hiện kiểm tra PASS. Đây là một lượt gửi và tự xác nhận tự nhiên sau sửa, không phải lượt gửi bù/thủ công trong phiên này. Không gọi đây là đăng đúng 17:30.
- Bài bù slot 11:45 cũng còn posted và canonical proof hợp lệ.
- PID 246423 online, heartbeat khớp và không có error; không có action submitting/unconfirmed. Tất cả hash source khớp final-release.
- Kiểm tra hiện tại: 7/7 PASS. Chi tiết trong `verification.json`.

## Kiểm thử đã có, không chạy lại code không đổi

Bản cuối của phiên trước: 281 passed cho publication/context/ledger; 790 passed và 1 lỗi fixture role cũ đã ghi nhận ở integration; zero socket attempts. Phiên này chỉ kiểm tra bằng chứng đọc, không tạo một public action mới.

## Bằng chứng nguồn

`publication-budget-fix-20261130T172300-VN/`: REPORT.md, live-readonly-differential.json, catchup-no-submit-diagnostic.json, catchup-payload-diagnostic.json, catchup-no-submit-after-second-fix.json, owner-catchup-final-result.json, catchup-strict-reconciliation.json, final-release.json, pytest-second-relevant-after.txt, pytest-worker-integration-second-final.txt.

Source đọc: worker.py dòng 607–612; public_actions.py dòng 248–267; browser.py `_publication_nodes` và `create_post`. Independent Codex audit đồng ý các kết luận và giới hạn; không phải Anti/Claude sign-off.

PLAN-201/TASK-086 giữ In Progress cho review/pilot/outcomes. Nguyên nhân chi tiết RuntimeError 18:02 vẫn chưa xác định; một lượt tự xác nhận thành công không chứng minh không bao giờ tái phát. Không sửa source, config, production DB; không restart, mở browser, gửi bài, commit hoặc archive trong phiên này.

**Execution Done. Cần Claude Code verify + handoff.** Milestone chẩn đoán và đọc proof tự động mới.

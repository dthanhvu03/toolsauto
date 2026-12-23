# Reply đã xác minh và worker tiếp tục — 30/11/2026

Cập nhật 21:56:19 giờ Việt Nam.

## Kết quả

Reply `opener:us28qt:DgXBHbFNgY5` **đã đăng thật lúc 20:55:07 ngày 30/11/2026**.

Bài reply: https://www.threads.com/@us28qt/post/DgXj2dqGCoY

Bài cha: https://www.threads.com/@rosie.nthn/post/DgXBHbFNgY5

Đã xác minh đúng tác giả us28qt, nguyên văn, ID mới, thời gian tạo sau claim và quan hệ reply–bài cha bằng dữ liệu máy chủ. Native `reply_to_post_id=4041704098749613625` khớp chính xác `pk` của bài cha xuất hiện trên cùng trang. Không suy quan hệ chỉ từ URL hay vị trí hiển thị. `reply_level` không có trong dữ liệu; giữ nguyên null, không tự điền.

Cả `strict_public_proof` và `SocialStorage._valid_proof` hiện có đều đạt; independent Codex review16/16 đạt. Sau đó chỉ chuyển action này từ unconfirmed sang posted qua API canonical lúc 21:54:43; không gửi lại, reset hoặc duyệt lại. Hash tất cả hàng Growth khác giữ nguyên trong thao tác này.

Worker được khôi phục lúc 21:54:44, PID 350483, đang online. Kiểm tra runtime **11/11 PASS**; heartbeat khớp PID, error null, không còn lượt canonical/legacy chờ xác minh. Cấu hình, role, lịch, quota,32source/test hashes và9process khác giữ nguyên. Chưa coi một vòng hoàn chỉnh sau restart là đã được verify.

## Nguyên nhân đã tái hiện

Parser xác nhận reply hiện không nhận native field `reply_to_post_id`. Với chính các node reply/bài cha đã đọc được từ trang thật, `_reply_observation` hiện tại trả null; trong khi quan hệ native FK–PK thực tế đủ để cả hai validator canonical nhận proof sau chuẩn hóa đúng.

Đây là bằng chứng trực tiếp cho khoảng trống parser trên dạng dữ liệu thật của reply này. Không có raw payload ngay tại20:55 được lưu, nên không khẳng định đây là nguyên nhân duy nhất của lần xác nhận tức thời. Không phải bằng chứng model hay đăng nhập hỏng.

**Chưa sửa parser ở lượt đối chiếu này.** Các lần gửi tương lai vẫn có thể gặp lại hold cho đến khi được giao phạm vi vá. Giữ nguyên cơ chế chặn khi kết quả chưa rõ, không bỏ guard để chạy tiếp.

## Điều chỉnh cách đọc mốc thời gian

| Nội dung | Giờ đăng thật ngày30/11/2026 | Mốc ghi nhận/xác minh được nhắc trước đó |
|---|---|---|
| Bài riêng DgXhP4BiVEo |20:32:22VN |Khoảng20:42VN là đối chiếu/khôi phục worker |
| Reply DgXeBAMGNYI |20:04:07VN |Khoảng20:12VN là đối chiếu xác nhận |
| Reply DgXj2dqGCoY vừa xử lý |20:55:07VN |21:54:43VN là lúc lưu xác nhận |

`posted_at` trong ledger có thể là thời điểm đối chiếu; giờ đăng thật lấy từ timestamp native của Threads.

## Phạm vi sửa đề xuất để tránh lặp lại — chưa được giao

Chỉ hai file:

1. `app/features/threads/growth/browser.py`: cho bước xác nhận reply giải native `reply_to_post_id` bằng mapping ID/PK sang code từ đúng bài cha quan sát được. Giữ kiểm tra tài khoản, nguyên văn, kind, parent, ambiguity/conflicts và một lần submit; không suy parent từ URL hoặc chỉ tin một ID không có bài cha để đối chiếu.
2. `tests/test_threads_public_actions.py`: thêm regression từ cấu trúc dữ liệu thực tế, gồm field level thiếu, đúng/sai FK, thiếu root, xung đột ID/code, sai tài khoản/nội dung và nhiều candidate; giữ hành vi fail closed. Chạy bộ liên quan bằng fake/tempDB/no-network trước khi reload.

Không cần sửa worker, quota, roles/config, source model, schema hoặc đường gửi. Cần phê duyệt phạm vi mới theo quy tắc dự án trước khi áp dụng source patch; chưa thực hiện patch hoặc test tương lai.

## Proof và các bước không đạt

Evidence: `reports/threads-social-editorial-20261129/reply-unconfirmed-20261130T214648-VN`.

- before-runtime.json; safe-stop.json; safe-stop-command.txt.
- strict-reply-observation.json: đọc trang bài cha không thấy own reply, không được dùng làm proof thất bại hay proof posted.
- strict-reply-own-permalink-observation.json: tìm được permalink qua lịch sử tài khoản, nhưng helper thêm điều kiện level==1 bị dừng vì level absent. Đây không phải yêu cầu của canonical validator.
- native-reply-relation-diagnostics.json: dữ liệu fresh direct permalink chứa exactreply và đúng bài cha trên cùng trang; profile-Replies fanout failure riêng biệt không được dùng làm proof.
- strict-reply-proof.json; independent-reconciliation-review.md; parser-gap-reproduction.json.
- strict-reply-reconciled.json; resume-command.txt; runtime-restored.json; resumed-stdout.log; resumed-stderr.log.

Không gửi công khai mới bằng operator, không sửa source/config/khách/tiền/provider, không duyệt backlog hoặc xóa dữ liệu, không commit/archive/sign-off. FullPLAN-201/TASK-086 vẫn In Progress.

**Execution Done. Cần Claude Code verify + handoff.** Mốc đối chiếu reply thật và khôi phục runtime hoàn thành; sửa xác nhận tự động còn chờ scope riêng.

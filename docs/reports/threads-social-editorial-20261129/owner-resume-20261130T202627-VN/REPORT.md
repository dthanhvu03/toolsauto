# Threads Growth đã chạy lại — 30/11/2026

Cập nhật 20:44:08 ngày 30/11/2026 giờ Việt Nam.

## Kết quả hiện tại

- Worker `Threads_Growth` đang online, PID 316760; lần khôi phục cuối lúc 20:42:17. Heartbeat khớp PID, phase `working`, error null.
- **Bài của slot 20:15 đã thực sự đăng lúc 20:32:22 ngày 30/11/2026.** Đây là bài do worker tự tạo và gửi sau khi bật lại, không phải lượt đăng ép bằng operator.
- Bài công khai: https://www.threads.com/@us28qt/post/DgXhP4BiVEo
- Đã đọc lại dữ liệu máy chủ: đúng tác giả us28qt, nguyên văn, bài gốc chứ không phải reply, ID mới không thuộc baseline, thời gian tạo sau thời điểm claim. Cả hai bộ kiểm tra strict proof hiện có đều đạt.
- Khâu xác nhận ngay sau gửi ghi RuntimeError nên action giữ unconfirmed. Sau đối chiếu, chỉ chuyển đúng action này sang posted qua API canonical; không gửi lại, reset hoặc duyệt lại. Tất cả hàng Growth khác được đối chiếu hash và giữ nguyên trong thao tác này.
- Kiểm tra cuối khôi phục **11/11 PASS**; kiểm tra lại trước ghi báo cáo vẫn online, heartbeat khớp và **không còn lượt canonical/legacy chưa đối chiếu**. Cả 9 process khác giữ nguyên.

Nội dung bài:

> đi làm mang đủ laptop, sạc, tai nghe mà quên cây bút thì tới lúc cần ký giấy vẫn phải đi mượn.
>
> nguyên balo đồ công nghệ chịu thua ô “ký và ghi rõ họ tên” =)))

## Lịch tiếp tục sử dụng

Chỉ us28qt; anlinh vẫn disabled. Các nhánh đăng bài, tìm bài tương tác, theo hội thoại và kiểm tra tin nhắn inbound sử dụng worker hiện có.

- Ba slot 11:45, 17:30, 20:15 giờ Việt Nam, có jitter hiện tại; tối đa 3 bài gốc/ngày.
- Shared reply cap 20 trong rolling 24 giờ, 3 trong rolling 1 giờ; opener 3 và follow-up mới 2 là trần con.
- Quét mỗi 20 phút; giờ nghỉ 00:30–06:30.
- Pilot giữ hạn đến 23:49:02 ngày 06/12/2026.

## Vì sao trước đó chưa chạy và phần còn tồn tại

1. Sau lần kiểm chứng một reply trước đó, worker được giữ dừng theo chỉ đạo. Chat cũ sau đó lỗi giới hạn 100 lượt, nên yêu cầu bật lại chưa thực hiện. Lượt này đã khôi phục thực tế.
2. Các lỗi reply đã có proof và bản vá trước đó: dùng lại ngữ cảnh quá 60 giây sau AI; hash ngữ cảnh nhạy với metadata; một đường preflight chưa lọc JSON nên vướng ngân sách payload; kiểm tra danh tính điều hướng khỏi composer. Bản release hiện tại khớp đủ 32 hash đã kiểm thử. Không sửa lại các phần đã hoàn thành.
3. **Xác nhận tự động vẫn chưa ổn định.** Lượt bài gốc mới có kết quả thật nhưng bước xác nhận tức thời ghi RuntimeError. Log chỉ lưu loại lỗi nên chưa xác định được nhánh/stack chính xác; không gán lỗi này cho parser reply. Riêng parser reply vẫn chưa nhận field `reply_to_post_id`. Lượt này chỉ đối chiếu kết quả thật, chưa sửa hai điểm đó.
4. Nếu lần gửi sau có kết quả chưa rõ, hệ thống tiếp tục giữ unconfirmed và chặn gửi công khai mới của account để tránh đăng trùng. Việc bật lại không bỏ guard này.

## Phạm vi và giới hạn proof

Không sửa source/config/roles/limits, không duyệt lại backlog hoặc ép đăng ngoài lịch. Chỉ có một lần cập nhật trạng thái bằng chứng của action mới qua canonical API sau khi xác minh thật. Không bật worker cũ hay CapCut, không chạm luồng khách/tiền/provider, không commit/push/archive/sign-off.

Preflight 9/9 và startup 6/6 đạt trước lượt chạy đầu. Sau khi bài mới giữ unconfirmed, đã tạm dừng worker tại một ranh giới không có browser con/profile mở, bảo toàn action, đọc lại bài, ghi bằng chứng rồi khôi phục. **Chưa nhận là đã hoàn tất một vòng tự nhiên đầy đủ sau lần restart cuối**; vòng trước được ngắt có kiểm soát để đối chiếu bài. Bộ 866 test pass thuộc release trước và được tái sử dụng nhờ hash khớp, không phải test mới chạy ở lượt này. Full PLAN-201/TASK-086 vẫn In Progress cho pilot/review/outcomes; chưa suy ra số khách/đơn/doanh thu.

## Bằng chứng đã lưu

`reports/threads-social-editorial-20261129/owner-resume-20261130T202627-VN`:

- before-runtime.json; pm2-resume.txt; runtime-initial.json.
- natural-original-unconfirmed.json; reconcile-safe-stop.json.
- natural-original-strict-observation.json; natural-original-public-proof.png.
- natural-original-reconciled.json; pm2-restore-after-reconciliation.txt; runtime-restored.json.
- independent-resume-audit.md; restored-stdout.log; restored-stderr.log.

**Execution Done. Cần Claude Code verify + handoff.** Hoàn thành mốc khôi phục runtime và đối chiếu bài gốc thật; không mark Done toàn PLAN/TASK.

# Threads Growth — kiểm tra hoạt động 2026-11-28 17:32:17 VN

## Kết luận

Process Threads_Growth online, PID2632916, đúng worker.py trong /home/vu/toolsauto. Heartbeat còn mới và PID khớp. Có hoạt động inbox mới sau khoảng yên lặng theo lịch; không có căn cứ từ lát cắt này để kết luận worker bị treo. Không restart hoặc tạo tương tác thử.

## Bằng chứng

- Snapshot17:31VN: PM2onlinePID2632916, restart_count5, started16:48:25VN;173.2MB. Final-readback.json chứa state/log đọc mới hơn. Không suy lần restart16:48do ai gây ra; phiên kiểm tra này không thực hiện process control.
- Cấu hình được worker công bố: scan20phút, quiet00:30–06:30VN. Vai us28qt bậtCashbot/DM/own_posts,20reply/24h và3reply/h; anlinh tắt. Heartbeat waiting17:29:42VN đã tiến sangworking17:30:49VN.
- Hai vòng sau startup16:48: vòng16:50–16:52 và17:11–17:13; mỗi vòng6search,60lượt bài;34opportunities_reviewed,34blocked,ingested0,posted0,failed0,errors[],quota_note rỗng.60là lượt bài tìm trả về, không phải60khách duy nhất. Blocked stage trước AI; không đủ log lý do từng bài để kết luận bộ lọc quá chặt hay từ khóa sai.
- SQLite mởmode=ro vàPRAGMAquery_only: ngàyVN28/11 ghi2posted;rolling24h2,rolling1h0. Cộtposted_at13:33:46VN(id2595),15:33:01VN(id2600); không tái kiểm permalink trên Threads để tránh chiếm profile đang chạy.
- Không có approved/submitting/unconfirmed trong DB lúc đọc.31pending cũ từ06–18/11, không phải hàng đã duyệt tự đăng; không tự duyệt/xóa. Quota20/3chưa dùng hết qua số đãposted.
- Inbox hoàn thành17:20:38VN,gửi0; lượt17:30:49VNđãhoànthành17:31:17VN,gửi0theofinal-readback17:32:17VN. DBkhông códm_messagesngàyVNhiện tại;28dm_threadsopenlà trạng thái lịch sử, không được suy thành28khách đang đợi trả lời.
- LogAItrước đó16:16:47VN cóHTTP400chat_completions_disabled,xingchi được gắn temporary_network_error rồi fallback9router. Không gán lỗi đó cho hai vòng gần nhất, vì cả34cơ hội bị lọc trước khi cần AI. SourcecủaAIgateway nằm ngoàiPLAN200. FilePM2stderrmtime16:48:23VN,tailKeyboardInterrupt từstop/restartcũ; không cóstderrghi mới ởsnapshot17:28.

## Đối chiếu code độc lập

Worker tick rồi ngủ60–75s, chỉ ghi tổng kết khi scan đến hạn hoặc có hành động. Scan interval tính từbắt đầu, nằm trongRAM; DM10phút/followup20phút; followuptarget còn gate3giờ/bản vàlookback. Gapsvài phút củaINFO không đủ chứng minh treo. Queryapprovedkhácpending. Duplicate/fresh/opportunity/AI-reject đều có thể làm ingested0; trường hợp hai vòng cuối cụ thể là34blocked/34reviewed.

## Giới hạn và bước sau

Chưa audit mẫu34bài và lý doqualify_opportunity từng bài, chưa đo khách mới/đơn, chưa xác minh publicpermalink mới. Muốn tăng hiệu quả cần xem mẫu candidate/bộlọc có bằng chứng, không tự nới quota hoặc chạy lại bài. Pha2–5 không execute. Không source/config/DBwrite/customeraction/restart/commit/push trong lần kiểm tra này.

Proof: runtime-snapshot.json,final-readback.json,growth-log-slice.txt. Dữ liệu processđã chọn trường an toàn; không lưu environment/credentials.

# Threads Growth — nguyên nhân hàng chờ approved ngày 01/12/2026

Đối chiếu lúc 09:13:26 ngày 01/12/2026 giờ Việt Nam, PLAN-201 / TASK-086. Chỉ chẩn đoán; không thay source, cấu hình, quota, DB sản xuất, tiến trình hoặc gửi công khai.

## Điểm chặn chính đã chứng minh

Nhánh opener có trần riêng **3 trong rolling 24 giờ**. Bộ đếm thực tế hiện là **3/3**; điều kiện ở worker.py:1103–1104 là `3 < 3`, kết quả False. Qua 0 giờ không reset trần này. Trần chung 20 reply/24h và 3 reply/1h là các giới hạn khác; hiện reply_24h=3, reply_1h=0, reservations=0, unknown_history=0.

Đây là đủ để chặn mọi opener mới dù receipt hiện tại hợp lệ. SocialStorage.claim_action còn kiểm tra opener_cap riêng ở social_storage.py:370–371. Các lượt bị giữ ở đây chưa qua claim/submit và chưa tới parser xác nhận sau gửi đã vá tối qua.

Lệnh đọc thật và output budget:

```text
SocialStorage.budget('us28qt', now, conn=read_only_sqlite)
{
  "reply_24h": 3,
  "reply_1h": 0,
  "opener_24h": 3,
  "followup_24h": 0,
  "original_vn_day": 0,
  "last_public_at": "2026-11-30T16:05:09.905280+00:00",
  "unknown_history": 0,
  "reservations": 0
}
```

## Ba lượt còn chiếm suất

Tất cả thuộc ngày 30/11 ở hai cột giữa. Bộ đếm dùng **canonical posted_at**, tức lúc ghi nhận confirmed; không dùng submitted_at hoặc thời gian tạo thật trên Threads.

| Mã reply cha | submitted_at VN 30/11 | confirmed posted_at VN 30/11 | Ra khỏi cửa sổ sau |
|---|---|---|---|
| DgXMtCoGBD5 | 20:04:06 | 20:12:41 | 20:12:41 ngày 01/12 |
| DgXBHbFNgY5 | 20:55:05 | 21:54:43 | 21:54:43 ngày 01/12 |
| DgXibnZkwMY | 22:05:51 | 23:05:09 | 23:05:09 ngày 01/12 |

Theo trạng thái hiện tại, suất đầu tiên chỉ trở lại **sau 20:12:41 ngày 01/12/2026**. Điều kiện so sánh dùng >= cho cửa sổ 24h nên ngay đúng mốc vẫn còn tính. Đây không phải lời hứa gửi lúc đó: còn nhịp quét, nội dung/ngữ cảnh mới, identity, policy, quota khác và mọi guard gửi.

## Vì sao approved tăng lên 31

`_approve_generated_social_action` (worker.py:1153–1183) kiểm tra flags, quyền, pilot, giờ nghỉ, unsettled và receipt. Ở nhánh opener chỉ kiểm tra cap được cấu hình >0; không so remaining budget. Nội dung mới vì thế vẫn có thể được duyệt khi quota gửi đã hết. `approved` là phê duyệt draft/bindings, không bảo đảm có suất gửi ngay.

Snapshot hiện có **31 approved**, cả 31 chưa có submitted_at. Trong đó 2 receipt cũ không có reader_binding và 29 có reader binding mới. Hai receipt cũ dùng so sánh raw reader_hash theo worker.py:893–900; log có reader_snapshot_changed, nhưng log không chứa action IDs nên chưa thể quy hai dòng log vào chính xác hai hàng này chỉ bằng bằng chứng hiện có. Không nhận cả 31 cùng lỗi hash và không bảo đảm mọi receipt sẽ hợp lệ khi có suất.

Mỗi lần publish chỉ đọc **20 approved cũ nhất**, được sort theo created_at/action_key (worker.py:1048; social_storage.py:163–169). Do đó 11 hàng mới nhất hiện nằm ngoài batch xét gửi này. Đây là yếu tố hàng chờ riêng, không thay thế nguyên nhân quota đã đầy.

## Vì sao log gây nhầm

Worker.py:1110–1114 gộp trường hợp receipt hợp lệ nhưng quota/subcap không đạt thành `stage=publish_preflight reason=preflight_invalid`. Vì vậy nhãn này không đồng nghĩa đã lỗi bấm gửi hoặc lỗi xác nhận. Đọc source cùng actual budget mới xác định được điểm chặn opener hiện tại. Không suy ngược mọi log lịch sử đều do quota.

## Phạm vi kết luận và bước tiếp theo

Bản vá tối qua xử lý quan hệ cha trong bước xác nhận sau gửi. Hàng approved hiện đang dừng trước gửi. Không restart hay tăng quota để vượt guard. Giữ nguyên pilot và trần chủ bot đã duyệt.

Nếu được giao sửa phần vận hành tiếp: trước hết tách log/hiển thị `opener_cap` kèm used/cap/thời điểm có thể có suất; xem xét chính sách draft/backlog và batch cũ nhất trong scope riêng. Không tự reset/reapprove/cập nhật hàng cũ hoặc đổi rolling window. Việc tăng trần opener là quyết định tần suất riêng, không nằm trong lượt chẩn đoán này.

Đã đối chiếu độc lập bằng một agent Codex: cùng kết luận quota3/3; không phải Anti/Claude sign-off. Full PLAN/TASK vẫn In Progress cho pilot/review/outcomes. Proof: `reports/threads-social-editorial-20261129/approved-backlog-diagnosis-20261201T091326-VN/verification.json`, source-evidence.txt và observed-log-tail.txt. Đủ 38 hash release giữ nguyên.

**Execution Done. Cần Claude Code verify + handoff.** Mốc chẩn đoán hàng chờ; chưa triển khai sửa source hoặc đổi quota.

# PLAN-198 — ví dụ và trace chạy cô lập

Đây là model/browser/claim/record giả, state trong TemporaryDirectory và socket.connect/connect_ex bị chặn. posted_verified/execute_ready_result trong dữ liệu chỉ là mô phỏng. Không có bài đăng hoặc khách/doanh thu thật.

## Command và output thực tế

```sh
PYTHONDONTWRITEBYTECODE=1 venv/bin/python -B - < experiments/first-30k-20261125/closed-loop-20261127/examples-runner.txt
```

```text
OFFLINE_EXAMPLES=7
bo_qua: valid_skip
doc_them: pending_context -> draft_ready
hoi_ro: draft_ready
ho_tro: draft_ready
de_nghi: draft_ready
blocked_policy: blocked_policy
blocked_capability: pending_context -> blocked_capability
ERROR_STATUSES=empty_output,invalid_json,truncated_output,timeout
SOCKET_ATTEMPTS=0
```

Trace dưới đây được trích từ state và console thật của lần chạy giả. State lưu nhu cầu/bằng chứng/lý do; console chỉ ghi id/nhãn/action/reason_code/status/outcome. Đây không phải tuyên bố console sản xuất tự in đủ toàn bộ trace.

## bo_qua

first_pass:

```json
{
  "need": "Chủ bài đang chia sẻ một câu chuyện.",
  "evidence": "Mình mua rồi tai nghe Bluetooth Sony, việc chọn mua đã giải quyết xong.",
  "state": "resolved",
  "missing": "",
  "action": "bo_qua",
  "reason": "Chủ bài nói đã giải quyết rồi.",
  "analysis_status": "valid",
  "outcome": "valid_skip",
  "blocked": [],
  "draft_text": null,
  "next_search": [
    {
      "query": "shop nào uy tín",
      "reason": "đã đánh giá nhưng chưa có truy vấn mới hợp lệ chưa trùng; dùng câu khởi đầu khác",
      "source": "bootstrap"
    }
  ]
}
```

search_calls=1; context_reads=0.

## doc_them

first_pass:

```json
{
  "need": "Cần đọc tiếp ngữ cảnh chọn tai nghe.",
  "evidence": "Mình muốn chọn tai nghe trên Shopee, xem thêm ngữ cảnh giúp mình với.",
  "state": "unclear",
  "missing": "Bài cha hoặc thông tin thiết bị",
  "action": "doc_them",
  "reason": "Chưa đủ ngữ cảnh để đóng góp.",
  "analysis_status": "valid",
  "outcome": "pending_context",
  "blocked": [],
  "draft_text": null,
  "next_search": [
    {
      "query": "shop nào uy tín",
      "reason": "đã đánh giá nhưng chưa có truy vấn mới hợp lệ chưa trùng; dùng câu khởi đầu khác",
      "source": "bootstrap"
    }
  ]
}
```

continuation:

```json
{
  "need": "Chọn tai nghe theo nhu cầu.",
  "evidence": "Mình muốn chọn tai nghe trên Shopee, xem thêm ngữ cảnh giúp mình với.",
  "state": "unclear",
  "missing": "Ngân sách và thiết bị đang dùng",
  "action": "hoi_ro",
  "reason": "Cần hỏi đúng dữ kiện chưa được cung cấp.",
  "analysis_status": "valid",
  "outcome": "draft_ready",
  "blocked": [],
  "draft_text": "Bạn dự tính ngân sách và dùng với thiết bị nào?",
  "next_search": [
    {
      "query": "shop nào uy tín",
      "reason": "đã đánh giá nhưng chưa có truy vấn mới hợp lệ chưa trùng; dùng câu khởi đầu khác",
      "source": "bootstrap"
    }
  ]
}
```

search_calls=1; context_reads=1.

Kết quả gửi giả (không có submit thật):

```json
{
  "simulated_only": true,
  "execute_ready_result": true,
  "browser_calls": 1,
  "claims": 1,
  "records": 1
}
```

## hoi_ro

first_pass:

```json
{
  "need": "Chọn tai nghe theo nhu cầu.",
  "evidence": "Mình muốn mua tai nghe Bluetooth Sony trên Shopee, cần chọn cho đúng.",
  "state": "unclear",
  "missing": "Ngân sách và thiết bị đang dùng",
  "action": "hoi_ro",
  "reason": "Cần hỏi đúng dữ kiện chưa được cung cấp.",
  "analysis_status": "valid",
  "outcome": "draft_ready",
  "blocked": [],
  "draft_text": "Bạn dự tính ngân sách và dùng với thiết bị nào?",
  "next_search": [
    {
      "query": "tai nghe Bluetooth Sony",
      "reason": "Bài đang cần chọn tai nghe Bluetooth Sony.",
      "source": "validated_model"
    }
  ]
}
```

search_calls=1; context_reads=0.

Kết quả gửi giả (không có submit thật):

```json
{
  "simulated_only": true,
  "execute_ready_result": true,
  "browser_calls": 1,
  "claims": 1,
  "records": 1
}
```

## ho_tro

first_pass:

```json
{
  "need": "Hiểu bước gửi link sản phẩm Shopee.",
  "evidence": "Mình cần biết cách gửi link sản phẩm Shopee để kiểm tra hoàn tiền.",
  "state": "open",
  "missing": "",
  "action": "ho_tro",
  "reason": "Bài đang hỏi cách gửi link sản phẩm.",
  "analysis_status": "valid",
  "outcome": "draft_ready",
  "blocked": [],
  "draft_text": "Bạn có thể gửi link sản phẩm Shopee vào Cashbot để kiểm tra thông tin hoàn tiền.",
  "next_search": [
    {
      "query": "shop nào uy tín",
      "reason": "đã đánh giá nhưng chưa có truy vấn mới hợp lệ chưa trùng; dùng câu khởi đầu khác",
      "source": "bootstrap"
    }
  ]
}
```

search_calls=1; context_reads=0.

Kết quả gửi giả (không có submit thật):

```json
{
  "simulated_only": true,
  "execute_ready_result": true,
  "browser_calls": 1,
  "claims": 1,
  "records": 1
}
```

## de_nghi

first_pass:

```json
{
  "need": "Mua tai nghe Bluetooth Sony.",
  "evidence": "Mình muốn mua tai nghe Bluetooth Sony trên Shopee, cần chọn cho đúng.",
  "state": "open",
  "missing": "",
  "action": "de_nghi",
  "reason": "Đang hỏi mua đúng món đối chiếu được.",
  "analysis_status": "valid",
  "outcome": "draft_ready",
  "blocked": [],
  "draft_text": "Mình có thể giúp bạn kiểm tra thông tin món này trong bot.\nhttps://t.me/zt_shopee_bot?start=p30k_cb_20261125",
  "next_search": [
    {
      "query": "tai nghe Bluetooth Sony",
      "reason": "Bài đang cần chọn tai nghe Bluetooth Sony.",
      "source": "validated_model"
    }
  ]
}
```

search_calls=1; context_reads=0.

Kết quả gửi giả (không có submit thật):

```json
{
  "simulated_only": true,
  "execute_ready_result": true,
  "browser_calls": 1,
  "claims": 1,
  "records": 1
}
```

## blocked_policy

first_pass:

```json
{
  "need": "Chọn tai nghe theo nhu cầu.",
  "evidence": "Mình muốn mua tai nghe Bluetooth Sony trên Shopee, cần chọn cho đúng.",
  "state": "unclear",
  "missing": "Ngân sách và thiết bị đang dùng",
  "action": "hoi_ro",
  "reason": "Cần hỏi đúng dữ kiện chưa được cung cấp.",
  "analysis_status": "valid",
  "outcome": "blocked_policy",
  "blocked": [
    "campaign_spacing"
  ],
  "draft_text": null,
  "next_search": [
    {
      "query": "tai nghe Bluetooth Sony",
      "reason": "Bài đang cần chọn tai nghe Bluetooth Sony.",
      "source": "validated_model"
    }
  ]
}
```

search_calls=1; context_reads=0.

## blocked_capability

first_pass:

```json
{
  "need": "Cần đọc tiếp ngữ cảnh chọn tai nghe.",
  "evidence": "Mình muốn chọn tai nghe trên Shopee, xem thêm ngữ cảnh giúp mình với.",
  "state": "unclear",
  "missing": "Bài cha hoặc thông tin thiết bị",
  "action": "doc_them",
  "reason": "Chưa đủ ngữ cảnh để đóng góp.",
  "analysis_status": "valid",
  "outcome": "pending_context",
  "blocked": [],
  "draft_text": null,
  "next_search": [
    {
      "query": "shop nào uy tín",
      "reason": "đã đánh giá nhưng chưa có truy vấn mới hợp lệ chưa trùng; dùng câu khởi đầu khác",
      "source": "bootstrap"
    }
  ]
}
```

continuation:

```json
{
  "need": null,
  "evidence": null,
  "state": null,
  "missing": null,
  "action": null,
  "reason": null,
  "analysis_status": "not_run",
  "outcome": "blocked_capability",
  "blocked": [
    "media_context_unavailable"
  ],
  "draft_text": null,
  "next_search": [
    {
      "query": "shop nào uy tín",
      "reason": "đã đánh giá nhưng chưa có truy vấn mới hợp lệ chưa trùng; dùng câu khởi đầu khác",
      "source": "bootstrap"
    }
  ]
}
```

search_calls=1; context_reads=1.

## Diagnostic lỗi

```json
{
  "empty": {
    "status": "empty_output",
    "text_length": 0,
    "output_type": "str",
    "errors": [
      "no_output_text"
    ],
    "sample": ""
  },
  "malformed": {
    "status": "invalid_json",
    "text_length": 8,
    "output_type": "str",
    "errors": [
      "json_error_at:0"
    ],
    "sample": "not JSON"
  },
  "cutoff": {
    "status": "truncated_output",
    "text_length": 9,
    "output_type": "str",
    "errors": [
      "json_error_at:9"
    ],
    "sample": "{\"posts\":"
  },
  "timeout": {
    "status": "timeout",
    "text_length": 0,
    "output_type": "str",
    "errors": [
      "timeout"
    ],
    "sample": ""
  }
}
```

Source hashes, record đầy đủ và console bắt được ở examples.json.

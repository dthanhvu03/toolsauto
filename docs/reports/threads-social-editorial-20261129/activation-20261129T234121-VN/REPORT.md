# PLAN-201 — đã bật và áp chạy

Ghi lúc 2026-11-30T00:02:46.807686+07:00. Runtime checkpoint: 2026-11-30T00:02:26.066069+07:00.

## Trạng thái hiện tại

- Social/conversation **bật**; editorial/content **bật**; pilot hợp lệ từ 2026-11-29T23:49:02.854543+07:00 đến 2026-12-06T23:49:02.854543+07:00.
- Chỉ us28qt hoạt động, được giới thiệu cả Cashbot và AI Pass Store theo ngữ cảnh. Anlinh giữ disabled.
- Tối đa 3 bài gốc/ngày VN, trong các slot 11:45, 17:30, 20:15 và jitter hiện có; không ép đăng ngoài khung hoặc đăng đủ số khi nội dung không đạt.
- Reply chung giữ 20 trong rolling24h, 3 trong rolling1h; opener3/ngày và continuation2/ngày là trần con. Quiet hours00:30–06:30 giữ nguyên.
- Worker PID3915557 online, heartbeat khớp PID/errornull; source khớp bản đã kiểm thử. Các tiến trình khác không thay đổi.
- Đã có **2 lượt tìm thuộc nhánh social** trong log, gồm query đời thường “đi làm” và “bàn làm việc”. Đây là bằng chứng nhánh mới đang chạy, không chỉ bật cờ.
- Ledger/action state tại checkpoint: []; số conversation records 0. Không suy số khách hoặc đơn từ lượt quét.

## Quyền bật và phần bổ sung cần thiết

Chủ bot trực tiếp yêu cầu “em bật đi em cho chạy đi em” sau khi được giải thích code mới vẫn chưa bật nhánh mới. Đây là quyền bật pilot và áp chạy. Corpus80case/fourdrafts vẫn chưa có nhãn/review người thật; không bịa rằng chủ bot đã chấm từng mẫu hoặc Claude/Anti đã sign-off. Immediateactivation là quyết định của owner; accuracy/human review còn chưa đo.

Audit phát hiện worker chỉ tạo draft, không có bước tựapprove cho nhánh mới. Đã bổ sung đúng hai file worker.py và tests/test_threads_growth.py: chỉ action mới tạo được phê duyệt sau khi đọc lại role/flags/pilot/quiet/caps và revalidate receipt/context; tạo+approve cùng transaction, kiểm tra lại không có action cũ hoặc unresolved. Không duyệt backlog cũ. Publisher/fence/strictproof/identity/spacing/quota giữ nguyên.

Actual proof:39targetedpass; Growth386+acquisition140=526/526pass; bộ rộng1037pass/3lỗi fixture khớp baseline trong28.81s; SOCKET_CONNECT_ATTEMPTS=0. AST2/Ruff/scoped diffcheckpass. Independent Codex review không thấy blocker; không thay Claude/Anti sign-off. Lệnh/output/hashes ở autopublish/REPORT.md vàverification.json. Chưa commit/push.

## #2622 được đối chiếu bằng bằng chứng thật

Tìm thấy reply thật **DgT7cCiiSgL** của us28qt, exactbody/hash khớp draft, is_replytrue, timestamp thật11:04:15VN29/11. Canonical replypage chứa root **DgT6ZX9I2C1** trong server `containing_thread`, `reply_level=1`, một ancestor; ảnh fulltop cho thấy bài cha và reply nối trực tiếp, hai permalink khớp.

Sau independent read-only review, đã CAS đúng một dòng #2622 từ unconfirmed→posted, ghi timestamp lịch sử thật và reply URL. Chỉ ba trường status/posted_at/reply_url thay đổi; created_at và nội dung giữ nguyên. Không gửi lại, không xóa/approve giả và không gắn parent_source=reply_relation khi server không cung cấp field đó. Đây là manual historicalreconciliation với server-topology+visualchain; automaticvalidator không bị nới.

Reply đã xác minh: https://www.threads.com/@us28qt/post/DgT7cCiiSgL . Evidence: row2622-reconciliation.json, row2622-readonly-proof.json, row2622-relation-diagnostic.json, row2622-visible-parent-chain.png. Không còn unresolved của us28qt tại checkpoint.

Lần đọc đầu bị payloadbudgetexceeded; lần đọc tiếp tìm đúng ownreply nhưng thiếu parentfield. Đã giữ các attempt như bằng chứng thiếu, sau đó dùng topology thực và ảnh để xác minh; không biến thiếu bằng chứng thành thành công.

## Triển khai và bằng chứng runtime

1. Dừng riêng Threads_Growth tại heartbeatwaiting an toàn; stop exit0. Không mở hai browser cùngprofile.
2. SQLite backup bằng onlinebackup API trước schema, integrity_check=ok; file/hash trong activation-authorization.json. Thêm đúng growth_conversations/growth_public_actions vàindex, không DELETE/DROP.
3. Đổi roleus28qt cho hai bot, giữ nguyên các cap/DM/ownposts/anlinh; upsert đúng settingspilot với auditupdated_byowner. Flagsbật vàwindow7ngày hợp lệ.
4. Đối chiếu #2622 như trên, kiểm tra no_unsettled rồi start lại riêng worker với source đã test. Restart exit0, PID3915557. PM2 restart counter vẫn8 sau stop→start; không tự suy counterphải tăng.
5. Verification read-only: toàn bộ 13checksPASS; flags/pilot/schema/roles/caps/PID/heartbeat/otherprocess/source/reconciliation kiểm tra thực. Log cho thấy querysocialmới đang chạy.

Kết quả vòng sau bật:

```text
[
  {
    "log_utc": "2026-11-29 17:03:40",
    "counts": {
      "scanned": 20,
      "ingested": 0,
      "posted": 0,
      "failed": 0,
      "social_candidates": 10,
      "social_drafts": 0,
      "social_posted": 0,
      "social_held": 10,
      "dm_checks": 1,
      "followup_checks": 6
    },
    "errors": [],
    "quota_note": "",
    "customers_measured": false,
    "own_posts": 0
  }
]
```

Các record/thống kê thiếu giữ null/không đo; chưa có tuyên bố tăng trưởng hay thành công21bài. Lượt đăng đầu chỉ đến trong slot hợp lệ với nội dung đạt; không ép một publicsend chỉ để làm proof.

## Theo dõi tiếp

Pilot đã bật và đang chạy. Theo kết quả thực của từng vòng/slot, giữ hold khi proof không chắc, chấm nội dung thật và đánh giá sau24h/72h. Hếtdeadline tự dừng nhánh mới; không tự khôi phục lịch sales cũ. PLAN/TASK tiếp tục là hồ sơ pilot và kết quả; không cần đóng hồ sơ mới chạy được.

**Execution Done. Cần Claude Code verify + handoff.** Phần kích hoạt đã thực hiện; pilot/businessoutcomes và independent sign-off còn chờ bằng chứng theo thời gian.

Final live checkpoint 2026-11-30T00:03:52.691990+07:00: first complete cycle at00:03:40VN30/11 scanned20occurrences,10socialcandidates,0drafts/posted,10held,6followupchecks,errors[]. Fresh waitingheartbeat12.6s/PID3915557; flagsstaytrue, nounsettled. The runtime has executed socialdiscovery but no new-lane successful publicsend is claimed. Context/policy holds must not be bypassed just to obtain a send.

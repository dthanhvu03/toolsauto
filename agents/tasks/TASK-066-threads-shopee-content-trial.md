# TASK-066 — Nội dung + link Shopee trên Threads

- Executor: Codex, chủ bot giao thử thật; ngoại lệ lập PLAN đã có.
- PLAN: PLAN-180.
- Trạng thái: Execution Done, một bài thật; kết quả/Claude/Anti pending.
- [x] Chọn2món/giá/link có provenance, dưới200k, không trùng món đã đăng3ngày.
- [x] Manifest339ký tự và2link campaign riêngTH180A02/TH180A01.
- [x] Preflight/fence/không lặp/identity/quota,21tests2,40s, Ruff/compile/diffpass.
- [x] Một bài thật00:06–00:08VN20/11: https://www.threads.com/@us28qt/post/Df7lHTTnRXl ; exactcopy/2linksverified; workerPID3563054online restored.
- [x] Đo importedaggregate readonly, thiếu liveclick/impressions/cashreceived rõ; heartbeatcũđãthêmtrial,15phút/cùngchat.
- [x] Đọc post-attempt natural-import snapshot: window covers attempt; hai mã không có imported click/conversion/order/net-commission records trong snapshot. Đây không chứng minh không có lượt bấm thực.
- [ ] Hiệu quả thực (impressions/cash/customer attribution unavailable); Claude/Anti verify + handoff.

Không coi đăng bài là đã có khách/đơn/hoa hồng thực nhận.

Proof: experiments/threads-shopee-20261119/REPORT.md, trial-publication.json và measurement.json. Latest read-only post-attempt snapshot observed 2026-11-25T03:11:53Z; successful natural import window covers the post; both sub IDs have zero imported click/conversion/order/net-commission records. Actual clicks/impressions/cash/customer attribution remain unavailable.

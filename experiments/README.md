# Thử nghiệm đã dừng

Code và bằng chứng của các đợt thử đã chạy xong hoặc đã dừng (PLAN-185 dừng các agent kéo khách). Không tiến trình nào chạy code ở đây; test trong `tests/` vẫn chạy để code còn dùng lại được.

Mỗi thư mục giữ nguyên cấu trúc lúc chạy: script đọc và ghi file trạng thái ngay cạnh nó, nên dời file lẻ ra ngoài sẽ hỏng.

| Thư mục | Thử gì | PLAN | Test |
|---|---|---|---|
| `first-30k-20261125/` | agent kéo khách tự chạy theo ca sáng (bốn agent, vòng lặp liên tục) | 193–199 | `test_acquisition_agent`, `test_first30k_continuous`, `test_morning_shift` |
| `threads-conversation-20261121/` | agent bình luận Threads | 189 | `test_threads_conversation_agent` |
| `threads-genz-20261121/` | đăng hai bài Threads giọng Gen Z | 188 | (agent bình luận dùng lại script đăng bài ở đây) |
| `threads-shopee-20261119/` | một bài Threads bán Shopee và đo kết quả | 180 | `test_threads_shopee_trial`, `test_threads_shopee_measurement` |
| `zt-blackfriday-20261120/` | kênh và bài Black Friday | 181–182 | `test_zt_blackfriday_*` |
| `capcut-20261118/` | bài và reply mẫu cho CapCut (nháp, chưa đăng) | 173 | — |
| `plan177-shopee-native-quote/` | đo giá và hoa hồng từ cổng affiliate Shopee | 177 | `scripts/shopee_bridge/quote.test.mjs` đọc dữ liệu ở đây |
| `ui175/` | bằng chứng làm lại giao diện mobile | 175 | — |

Muốn chạy lại một thử nghiệm: đọc README/REPORT trong thư mục và PLAN tương ứng trong `agents/plans/`. Mọi thao tác đăng bài hay nhắn khách cần chủ bot duyệt lại.

`shopee_conversion_v2/` (ngoài git) là dữ liệu SQLite sót lại của thử nghiệm đã xoá code ở PLAN-165, không ai dùng.

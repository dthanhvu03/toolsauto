# PLAN-275 — AI Store: kiểm acc Muse trắng trước khi giao

**Executor:** Claude Code (chủ bot giao trực tiếp 29/12/2026) · **Trạng thái:** đang chạy từ 29/12 03:53Z

- **Lý do:** 29/12 soát 31 acc món #55 trong kho, 16 acc đã chết (401). Bot giao acc cũ trước nên khách sẽ nhận trúng.
- **Cách làm:** sắp giao acc dự trữ của món cần kiểm thì `repo.buy` dừng lại (chưa trừ tiền), bot hỏi `muse.ai/api/session` bằng cookie của acc qua `MUSE_CHECK_PROXY`, rồi mua lại. 200 = sống, giao. 401 hai lần = chết, chuyển `removed` và lấy acc kế; hết acc sống thì sang nguồn hoặc báo hết hàng.
- **Không kiểm được** (proxy hỏng, Muse chặn, quá 12 giây): vẫn giao như trước, báo admin tối đa mỗi giờ một lần.
- **Phạm vi:** Telegram, API đại lý, đơn chờ nạp ví. Món kiểm: `STORE_MUSE_CHECK_PRODUCTS` (mặc định 55). Hàng lấy thẳng từ nguồn lúc khách mua thì không kiểm.
- **Proof:** hỏi lại 12 acc sống bằng cookie cũ vẫn 200, nên kiểm không làm hỏng acc. Chạy thật 3 sống + 3 chết: đúng 6/6, 4,8 giây. `tests/test_store_live_check.py` 20 test đạt, cả bộ test store đạt; trừ `test_coupon_on_reserve_goods` vốn lúc được lúc không vì tung đồng xu 50/50.
- **Tắt:** bỏ `MUSE_CHECK_PROXY` khỏi `.env`, restart hai dịch vụ.

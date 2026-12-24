# PLAN-267 — AI Store: hàng dự trữ cho món nguồn ngoài

**Executor:** Claude Code (chủ bot yêu cầu trực tiếp 24/12/2026) · **Trạng thái:** đã nạp 24/12 (08:01Z, bản sửa nhận tên file có dấu 08:05Z)

- **Mục tiêu:** hàng TunoShop hay bị mua hết; app TunoShop Sniper canh mua sẵn, bot tự nhập kho và giao cho khách.
- **Luồng:** app lưu file vào `D:\AI-Store-Du-Tru` (`STORE_RESERVE_DIR`, `off` = tắt) → vòng nền của bot nhập kho → khách mua là giao ngay → hết dự trữ thì lấy ở nguồn như cũ. File nhập xong sang `da-nhap/`.
- **Nhận file (`apps/store/reserve.py`):** tên `<tên / mã món>_x<số>_….txt`, số dòng phải bằng số trên tên. Không chắc thì chuyển sang `CAN-XEM`, báo admin một lần. Cách chắc chắn: thư mục con tên là số món (`39`).
- **Mỗi tài khoản một file (bổ sung 24/12, chủ bot yêu cầu; đã nạp 08:15Z):** `reserve.mirror` tách lô thành từng file `<món>-<tên>_<số kho>_<email>.txt`, nằm theo trạng thái: `CON-HANG`, `DA-GIAO` (tên có số đơn), `LOI-NGUNG-BAN`; lô gốc ở `da-nhap`. DB là sổ chính, xoá / sửa file không đổi hàng trong bot.
- **Ngoại lệ:** lô không rõ món / sai số lượng → `CAN-XEM` + tin admin, bỏ vào thư mục số món thì nhập (không so số lượng nữa); tài khoản chết hoặc giữ lại → kéo sang `LOI-NGUNG-BAN`, bot ngừng bán; đã giao rồi mới kéo thì không đổi gì; quá hạn bảo hành của nguồn → báo admin một lần mỗi đợt, vẫn bán.
- **Giao hàng:** một đơn lấy ở một nơi: đủ dự trữ thì lấy dự trữ (cũ trước), không đủ thì cả đơn lấy ở nguồn. Đơn đang chờ nạp ví được giao từ dự trữ trước khi báo «hàng mới về».
- **Tiền:** `stock_items.cost` = giá nguồn lúc nhập; `orders.from_stock = 1` tính vào lãi nhưng không tính vào đối chiếu ví (`WALLET_SQL`), vì ví đã trừ lúc mua dự trữ (sổ vốn tự ghi dòng âm). Khách không bao giờ trả quá giá niêm yết.
- **Chống giao trùng:** tài khoản đã giao cho khách, đã gỡ, hoặc đang ở món khác thì không nhập lại.
- **Trong bot:** màn món nguồn ngoài có «➕ Nhập dự trữ», «🗑 Gỡ dự trữ», số lượng và tuổi món cũ nhất.
- **Tên file thật (24/12):** `MUSE_AI_TK_TR_NG___CH_A_REDEEM_M_x10_927c336f.txt`: app bỏ hẳn chữ có dấu; trong file mỗi dòng một tài khoản, không có tiêu đề.
- **Proof:** `tests/test_store_reserve.py` 23 đạt; toàn bộ test store + bots_finance 584 đạt; nâng cấp thử trên bản sao DB thật không đổi số liệu; nhập / chuyển file chạy trên ổ D thật.
- **Nạp:** `ta restart store` trước (tạo cột), rồi `ta restart web`.
- **Rollback:** `STORE_RESERVE_DIR=off` + gỡ dự trữ trong bot; nếu quay về code cũ thì đơn `from_stock` bị tính nhầm vào ví nguồn.

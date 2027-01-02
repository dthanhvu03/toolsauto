# PLAN-294: Sắp xếp, căn lề, hiển thị trên bot và web

- Ngày: 02/01/2027 · Người làm: Claude Code (chủ bot giao trực tiếp: «ui ux trên tele và web luôn nhé em, cách sắp xếp, sort, căn lề, hiển thị»)
- Trạng thái: ĐANG CHẠY từ 03:10Z 02/01/2027 (chủ bot duyệt)

## Bot + web (chung `store/messages.py`)
- Nhóm ChatGPT & Codex xếp thẳng theo giá (trước đây 858.700đ đứng trước 11.700đ); món hết hàng cuối.
- Nhóm mới «API DeepSeek» (13 món) tách khỏi «Khác»; FPT Play về Phim & nhạc; Clone về Facebook.
- Tên món: bỏ «BH 30 ngày» thừa, «SLOT / TEAM / PRO» → «Slot / Team / Pro».

## Web
- `/ai-store`: kệ «Bán chạy» (API thêm `hot`: id, không đưa số bán); mỗi nhóm hiện 4 món (điện thoại) / 8 món (máy tính) rồi «Xem cả N món» (`AiShelf`). Điện thoại 31.902px → 9.724px. HTML vẫn đủ món cho Google.
- Thẻ món trên điện thoại gọn một khối, bấm cả thẻ; bảo hành một dòng; thẻ hết hàng cao bằng thẻ khác.
- Trang chủ lấy món AI bán chạy thay vì 4 món đầu nhóm ChatGPT; dòng cam kết một hàng; dòng đánh giá không còn bị cắt «…».
- Đầu trang món: kính lúp nằm cạnh menu. Tên mã giảm giá bỏ dấu thừa ở cuối («70k/0đ: ,»).

## Nạp / rollback
Build web, restart `store-bot store-api store-web` / trả code cũ, build, restart.

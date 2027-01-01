# PLAN-285: «Tạo lại bằng Muse» trong Studio

- Ngày: 01/01/2027 · Người làm: Claude Code (chủ bot giao trực tiếp: «restart muse rồi làm phần Studio luôn đi em»)
- Trạng thái: đã nạp 01/01/2027 09:22Z (console + hai tiến trình Studio).

## Làm gì
Trang console `/tao-lai-muse`: video mẫu (link TikTok hoặc file) + nhân vật + trang phục + bối cảnh → Muse tạo video mới cùng nhịp cảnh, góc máy, động tác → đi tiếp luồng dựng sẵn có → Telegram chờ duyệt.

Bước mới `remake` (làn light), flow `remake` / `remake_link`:
1. Đo video mẫu, chia đoạn theo chỗ đổi cảnh, mỗi đoạn ≤ 5 giây, tối đa 30 giây đầu.
2. AI đọc dải 8 khung hình mỗi đoạn, chỉ ghi động tác, góc máy, kiểu nơi chốn. Cổng AI chính hỏng thì hỏi Muse.
3. Mỗi lượt tạo một đoạn (`StageResult.again`), hỏng giữa chừng thì làm tiếp đoạn dở. Đoạn cùng cảnh bắt đầu từ khung cuối của đoạn AI trước.
4. Ghép, lấy nhạc video mẫu nếu chọn, xoá file tạm. Hỏng hẳn thì báo Telegram.

## Quyết định
- Nhân vật luôn là người mới do AI tạo, đã trưởng thành, chọn trong danh sách. Không gửi khung hình người thật làm ảnh đầu vào tạo video, không nhận mô tả người tự gõ. Chưa nhận ảnh nhân vật tải lên.
- Không nghe lời thoại video mẫu, không phụ đề.

## Dịch vụ Muse (`/home/vu/muse2api`, kho người khác, không push)
- `dom.OPEN_VIDEO` + `_step_media`: Muse giao video dạng thẻ bấm mới tải. Đã nạp, chạy thật được.
- `undelivered`: tin không tới Muse thì báo lỗi ngay (Studio tự gửi lại). Cổng vừa đóng (TIME_WAIT) không còn bị coi là đang dùng. Hai phần này đã test, chờ lần restart sau mới có hiệu lực.

## Kiểm chứng
- 14 test mới (`tests/test_studio_remake.py`), import-linter 4/4, `tsc` sạch, build thử được, chụp màn hình máy tính + điện thoại không lỗi.
- Test Studio cũ: 153 + 33 qua.
- Muse service: 317 test qua.
- Chạy thật một đoạn 5 giây: đọc mẫu 49 giây, tạo 111 giây, ra 720×1280 có nhạc.

## Nạp
build console → restart `Web_Dashboard` → bật `Studio_Heavy`, `Studio_Light` (đang không chạy trong PM2) → thử một video thật từ trang.

## Rút ngắn thời gian (01/01, chủ bot: «1 video như vậy lâu quá»)
- Đọc mẫu: 2 đoạn một lúc thay vì lần lượt (mỗi đoạn 22 đến 49 giây, đi qua Muse).
- Tạo: hai cảnh khác nhau chạy song song trên hai tài khoản. Đoạn nối cùng cảnh vẫn phải chờ khung cuối đoạn trước.
- Chạy thật trọn quy trình, mẫu 14,9 giây một cảnh: 595 giây tới lúc chờ duyệt. Đọc mẫu 42, tạo + ghép 3 đoạn 282, render 104, caption 120, gửi duyệt 17, còn lại là chờ giữa các bước.
- Caption: video loại này chỉ có nhạc nên không chạy Whisper (`listen: False`). Đo lại: 120 → 41 giây.
- Render: video cùng tỉ lệ với khung (lệch dưới 1%) thì không tính nền mờ; áp dụng cho mọi video dọc của Studio. Đo lại: 104 → 58 giây.
- Test: 181 + 33 + 25 (Studio, notify) và 91 (caption, graph) qua.
- Đã đo và bỏ: một đoạn 10 giây mất 245 giây, không nhanh hơn hai đoạn 5 giây (111 giây mỗi đoạn).

## Thêm nguồn link (01/01, chủ bot: «mở thêm link YouTube Shorts với Facebook Reels»)
`source.one_video` nhận link một video: TikTok, YouTube Shorts, Facebook Reels (cả link chia sẻ `share/r`, `share/v`, `fb.watch`). Bước `fetch` không đổi lệnh tải. Tải thử thật: Reel 19 giây, Shorts 32 giây.

## Chịu lỗi của Muse (01/01, chủ bot: «em code cho muse đi»)
Lý do: việc #102 (Reel 12 giây) hỏng ba lần, mỗi lần 11 phút, đều kẹt ở `acc_7d8f124cc0`. Nguyên nhân thật: tài khoản đó hết hạn mức tuần (mở lại 05/01) mà dịch vụ không nhận ra câu báo; đoạn 1 đã xong bị xoá theo.
- Muse (`/home/vu/muse2api`, không push): `MUSE2API_VIDEO_TIMEOUT=300`; hết 5 phút thì đổi tài khoản, chỉ chờ thêm tới 7 phút khi thẻ video đã hiện. Trả lời «Video generation is busy» thì đổi ngay. Câu «You've reached your usage limit» được nhận ngay trong câu trả lời: đổi tài khoản tức thì, cho tài khoản đó nghỉ 1 giờ. Tài khoản mang dấu «vm wake» vẫn được dùng khi chỉ còn nó.
- Studio: `CLIP_TIMEOUT_SEC` 11 → 19 phút, đủ cho hai tài khoản, dưới mốc coi là treo 30 phút.
- Hỏng hẳn thì giữ video mẫu và các đoạn đã xong 7 ngày (`remake.KEEP_SEC`), nút «Làm tiếp» ở trang Dự án dựng (`POST /studio/api/remake/{id}/resume`), tin Telegram có nhắc. Quá 7 ngày thì lần tạo sau tự dọn. Lỗi do chính video mẫu thì vẫn xoá ngay.
- Chạy thật lại đúng Reel đó (việc 103–114, dự án #16): ra video 12 giây, tự đổi tài khoản 2 lần. Mất 48 phút vì lúc đó chưa nhận ra hết hạn mức, máy nặng (load 16) làm đọc mẫu hỏng 2 lượt và render quá 10 phút 1 lượt. Chưa chạy lại video thật sau bản nhận hạn mức.
- Test: Muse 322 qua; Studio 88 qua; import-linter 4/4; tsc sạch.

## Còn lại
- Video có nhiều cảnh: mỗi cảnh mới tạo từ lời mô tả nên mặt nhân vật có thể hơi khác giữa các cảnh.
- RAM máy 4,9 GB: theo dõi khi Studio_Heavy render cùng lúc Threads quét.

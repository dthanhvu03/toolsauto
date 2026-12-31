# PLAN-279 — Threads_Growth do Muse điều hành

**Executor:** Claude Code (chủ bot duyệt 31/12/2026: «oke em triển khai đi e») · **Trạng thái:** chạy thật (`live`) từ 08:17Z 31/12

**Lý do:** chủ bot muốn Muse tự chọn bài, từ khoá, cách nói; không chạy theo luật viết cứng.

## Bước 1 — Sửa 3 lỗi có sẵn
- **59% câu trả lời ghi «chưa xác minh»:** 38/38 câu trong khoảng đọc được (27–31/12) đều đã lên trang @anlinh_08_10. Nguyên nhân: Threads ghi bài cha bằng `reply_to_post_id` (số), code chỉ đọc khoá cũ; tìm lại thì mở trang cá nhân (chỉ có bài gốc), không mở `/replies`. Sửa: đổi mã bài ↔ số để so, tìm ở `/replies`, soát lại các câu «chưa xác minh» trong 7 ngày. Không bao giờ gửi lại.
- **Tin nhắn chờ không trả lời được:** hộp «How message requests work» che nút Accept và bị đọc nhầm thành tin của khách. Sửa: bấm OK trước, bỏ chữ trong hộp thông báo.
- **Link AI Store:** sang trang web (mua qua Zalo, PLAN-278) thay cho bot Telegram.

## Bước 2 — Muse chọn bài theo lô
Mỗi lượt gọi ~10 bài. Muse tự chọn: trả lời hay bỏ, mời gì, có link không, giọng nào. Món AI lấy từ danh mục đang bán, không khoá 3 món. Chỉ viết câu khi còn suất.

## Bước 3 — Muse chọn từ khoá, tự xem lại mỗi tối
Đọc số liệu 7 ngày, chọn từ khoá mới, rút kinh nghiệm cho hôm sau, nhắn Telegram vài dòng.

## Bước 4 — Chạy thử 1 ngày
`growth.director_mode`: `off` / `shadow` (Muse chọn, không đăng) / `live`. Chủ bot xem rồi mới chuyển `live`.

## Giữ trong code
Thao tác trình duyệt, 16 câu/ngày, lọc chủ đề nhạy cảm, kiểm giá và link trước khi gửi, không gửi lại câu đã bấm gửi.

## Proof 31/12
- 1.918 test liên quan đạt (28 test mới ở `tests/test_threads_director.py`, 5 test mới cho xác nhận câu và tin chờ).
- Muse thật, 20 bài thật trong ngày: 2 lượt gọi, 38 giây, đọc đủ 20, chọn 3; viết 3 câu đều qua kiểm. Không đăng.
- Trang tin chờ thật: trước khi bấm OK không thấy Accept, sau khi bấm thì thấy; chỉ đọc đúng tin của khách. Không bấm Accept.
- `growth.director_mode=shadow` đã ghi vào cài đặt.
- Chưa chạy thật: soát lại câu «chưa xác minh» trong worker, tin Telegram 21 giờ (có sau khi restart).

## File
`growth/director.py` (mới), `worker.py`, `browser.py`, `dm.py`, `storage.py`, `config.py`, `content.py`, `evaluator.py`, `conversation.py`, `dm_agent.py`, `notify.py`, `core/settings_catalog.py`. Bảng mới `director_picks` trong `threads_growth.sqlite`; kế hoạch từ khoá ở `storage/db/config/threads_director.json`.

## Lưu ý
- Khách AI Store từ Threads nay vào web rồi sang Zalo nên không còn đếm được bằng mã bot; xem GA theo `utm_campaign=threads_ai_*`.
- `floor_agent.py` không chạy, vẫn giữ link bot cũ.

## Sửa sau lượt chạy thử đầu (31/12, chủ bot duyệt)
Muse đọc 123 bài, chọn 11, viết 8. Ba điểm chưa đạt và cách sửa:
1. **Nói chắc điều không có căn cứ** (2/8 câu: «canh 0h, 12h, 21h», «freeship không còn tự áp»): nêu giờ không có trong bài thì code chặn; các điều khác có một lượt Muse soát riêng. Chưa soát được thì để vòng sau.
2. **Lặp câu** (4/8 hỏi ngân sách): đưa 8 câu gần nhất vào lời dặn; code chặn hỏi ngân sách lặp, trùng 3 từ mở đầu, trùng 6 từ liền nhau. Viết lại tối đa 2 lần.
3. **Không có bài AI Store:** Muse bỏ đúng, từ khoá sai. 60 ngày: cụm dài kiểu «capcut không xuất được video» 2–3% đúng chủ đề, «gemini plus» 81%, «mua capcut pro» 60%. Khi Muse chạy, 2 lượt tìm cụm dài mỗi vòng đổi sang tên món ngắn (`director.SEED_QUERIES`); luật cũ không đọc các bài này. Buổi tối Muse phải giữ ít nhất 4 từ khoá món AI, viết ngắn.
   Đo thật: 10 bài đầu của tên món đều hỏng (5–6 câu trả lời của người khác, 4–5 bài tiếng nước ngoài), nên lượt tìm này cuộn tới khi đủ 10 bài dùng được, tối đa 4 lần cuộn (`search_recent(usable=…)`). Nhật ký nay ghi lý do bỏ bài theo từng từ khoá.

### Tìm khách AI Store (31/12 chiều, chủ bot duyệt «quét liên tục», «tìm đúng khách hỏi mua AI Store»)
- **Từ khoá:** 06–18/11 gặp nhiều người hỏi mua thật nhất là Claude, ChatGPT (17 bài mỗi món), CapCut 10, Canva 8. Đo 31/12, số bài dùng được: «tài khoản canva pro» 0/57, «chatgpt giá rẻ» 0/38, «tài khoản gemini» 0/35, «mua chatgpt plus» 0/28; «cần mua claude pro» 3/62, trong đó 1 khách hỏi mua thật. `SEED_QUERIES` đổi sang kiểu «cần mua …», «ai bán …», chỉ giữ bài nhắc tên món AI. Bỏ «muse ai» (307 lượt, 0 bài).
- **Món bị giấu:** Claude Pro (web ghi «Hỏi shop còn hàng») không vào danh mục của Muse nên khách thật bị bỏ qua. Nay có, kèm lời nhắn hỏi shop trước, không được nói có sẵn. Thử lại đúng bài đó: chọn 92 điểm, câu viết đạt.
- **Treo trình duyệt:** 67 lần trong nhật ký, mỗi lần đứng 40 phút. Lượt tìm nay quá 4 phút là tự chạy lại, đi tiếp cụm khác. Chưa rõ vì sao trình duyệt treo.
- **Nhịp quét:** `growth.scan_interval_min` 20 → 10 (mức thấp nhất).
- **Còn lại:** đo các cụm mới, mỗi cụm 3 lượt; cụm nào 3 lượt không có khách thì bỏ.

Proof: 1.748 test liên quan đạt. Muse viết lại 6 bài cũ, không đăng: 6/6 qua, không còn điều bịa, hỏi ngân sách 1 lần. Restart lần cuối 06:38Z 31/12.

## Chạy thật (31/12, chủ bot duyệt: «để muse làm luôn đi», «k trần đi»)
- `growth.director_mode=live` từ 08:17Z 31/12.
- Bỏ trần: `threads_growth_accounts.json` anlinh 16/ngày, 3/giờ → 9999 (bản cũ `.bak-20261231`); trả lời lại khách 15 → 100/ngày. Thay bằng ngưỡng 60 điểm. Giữ khoảng nghỉ 3–7 phút giữa hai câu và 14 ngày không trả lời lại cùng người.
- Bình luận không có link (`growth.public_links=False`): chủ bot báo Threads gỡ bình luận có link. Khách quan tâm thì mời nhắn riêng, `dm_agent` gửi link trong tin nhắn (đọc hộp tin 10 phút / lần). Câu đăng trong 6 giờ được xem lại mỗi 30 phút (trước 3 giờ).
- Câu mời phải gọi khách nhắn tin riêng: `director.wrong_place` trả lại câu bảo «đáp lại đây», «để lại bình luận», «thả dấu chấm» (5 câu đầu 31/12 còn viết vậy).
- Từ khoá: bỏ «capcut pro 7 ngày» (Muse đọc 50 bài), «gemini 6 tháng» (39), «tài khoản capcut» (16), «tài khoản muse» (14) và cụm 12.12 / Black Friday; nhường lượt cho cụm «cần mua / ai bán». Gần nửa lượt tìm là cụm người mua AI.
- Dữ liệu cũ: @us28qt bị bắt xác minh sau đợt 17–25 câu/ngày, phần lớn có link.

### 31/12 tối: không nêu giá công khai
- Chủ bot: «đừng công khai giá nhé, bị canh tranh». Câu trả lời / bình luận AI Store không còn số tiền; ai hỏi giá thì mời nhắn riêng, agent tin nhắn riêng vẫn báo giá.
- Chặn ở code (`acquisition.states_price`): 470k, 51.000đ, 51 ngàn, 1tr2, «giá 470»; dung lượng gói («1 tỷ token», «45K credits») không tính là giá. Giá cũng không còn đưa vào lời dặn cho AI. Áp cho cả luồng cũ và câu đang chờ.
- Bỏ từ khoá «ai bán claude pro» (3 lượt, 0 khách).
- Còn 2 câu gần nhất đã đăng có giá: #17807 (Claude Pro 470k), #17816 (CapCut 51.000đ); chờ chủ bot quyết gỡ.

## Rollback
`growth.director_mode=off` về luồng cũ; trần thì chép lại file `.bak-20261231`; bước 1 thì revert commit.

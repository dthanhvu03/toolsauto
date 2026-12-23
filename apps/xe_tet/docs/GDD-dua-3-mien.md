# Xe Tết — Đua 3 Miền: tài liệu thiết kế (bản 3, 06/12/2026)

Bản 3 thay bản 1–2. Đổi chính so với bản 2: một con đường cho cả 3 xe, không dừng giữa cao tốc, có quà tác động lên xe đối thủ, Anh Tư bình luận trận, mỗi lần về đích là một lần giao thừa nhỏ. Kế hoạch làm: `agents/plans/active/PLAN-204-xe-tet-dua-3-mien.md`.

## 1. Vì sao phải đổi

Số liệu 5 buổi live thật (02–04/11, @twot283, tổng khoảng 4 giờ, `storage/db/xe_tet.db`):

| Chỉ số | Thực tế |
|---|---|
| Thời gian ở lại trung bình | **2–3 phút** |
| Một chuyến xe | **12–18 phút**, người xem rời đi trước khi được gọi tên ở quê |
| Người comment rồi im trong 3 phút | 68% |
| Quà | **77 xu / 4 giờ**, gần như toàn 1 xu; khoảng 1% lượt vào phòng có tặng |
| Quay lại hôm khác | 7% |
| Người xem theo miền | Nam 41% · Bắc 27% · Trung 24% · Tây Nguyên 8% |
| Nhịp tương tác | khoảng 7 người comment / phút; tim khoảng 300 / phút ở buổi đông |

Người xem tự nhập vai: «nhanh lên bác tài», «đổi nhạc đi anh Tư», «say xe quá có bọc không», «**bao tài xế bao nhiêu báo giá**». Hai lần thử trước không kéo được quà: đua 63 tỉnh (PLAN-150) có quá nhiều đội và điểm thì vô hình; đối kháng ở bến (PLAN-151/152) chỉ diễn ra lúc đón khách, phần thưởng trừu tượng.

## 2. Game là gì

> **Ba xe khách Tết đua nhau đưa bà con về quê.** Người xem comment tên quê để lên xe miền mình, thả tim để tiếp xăng, tặng quà để tăng tốc hoặc chặn xe đối thủ. Xe về trước được đón giao thừa (đếm ngược, pháo hoa) và Anh Tư đọc tên cả xe.

- **Xe:** xe khách giường nằm 24 chỗ đang có (`bus_coach.glb`), sơn 3 màu: 🔴 XE TẾT MIỀN BẮC · 🟡 XE TẾT MIỀN TRUNG · 🟢 XE TẾT MIỀN NAM.
- **Đường:** một cao tốc 3 làn, 3 xe chạy song song, camera luôn thấy đủ 3 xe vượt nhau. Biển báo bên đường và nhãn trên xe ghi tỉnh sắp tới của từng xe theo tuyến thật (`routes.json`), chỉ là chữ, không đổi cảnh.
- **Không dừng xe giữa cao tốc.** Tên người xem được gọi lúc lên xe và lúc về đích.

## 3. Đội

| Đội | Tỉnh | Tỉ lệ người xem |
|---|---|---|
| 🔴 Miền Bắc | `region = bac` | 27% |
| 🟡 Miền Trung | `trung` + `taynguyen` | 32% |
| 🟢 Miền Nam | `nam` | 41% |

- Comment tên tỉnh thì vào đội của tỉnh đó. Dùng bộ hiểu tên tỉnh đang có: tên cũ / mới, không dấu, viết tắt, đầu biển số. Đội được giữ qua các vòng và qua các ngày (`viewers.home`); đổi quê 1 lần mỗi vòng.
- Người chưa chọn quê, hoặc comment «không về», thuộc **Đội cổ vũ**: quà của họ tiếp sức đội đang thua.

## 4. Một vòng (3 phút 30, chỉnh được trên `/control`)

```
BẾN XE (30 s)    3 xe đỗ 3 làn · bảng điểm vòng trước · comment quê → tên hiện trên giường xe miền mình
ĐUA (150 s)      3 xe song song trên cao tốc · tim = xăng · quà = tăng tốc / chặn đối thủ
                 Anh Tư bình luận liên tục: vượt, bám đuôi, ai vừa tặng gì
                 khoảng giây 70: SỰ KIỆN GIỮA TRẬN 20 s, luân phiên mỗi vòng:
                   TRẠM DỪNG CHÂN: comment `phở` / `WC` / `mua quà` = nạp năng lượng cho đội
                   ĐÈO / HẦM: tim x2
                 30 s cuối: NƯỚC RÚT, quà x2, đồng hồ đếm ngược
VỀ ĐÍCH (30 s)   xe đầu tiên tới 100% vào cổng làng → ĐẾM NGƯỢC GIAO THỪA 3-2-1 → pháo hoa
                 «Chúc mừng năm mới bà con miền Trung!» · camera lướt qua các giường có tên + câu chúc theo quê
                 2 xe sau tua nhanh về đích, đọc tên nhanh · rồi cắt về bến, vòng mới
```

- **Vì sao 3 phút 30:** người xem ở lại 2–3 phút. Vào phòng lúc bất kỳ thì chờ trung bình khoảng 1 phút 45 là thấy một lần về đích.
- **Lên xe giữa trận:** vẫn được, tên hiện ngay và người đó được tính cho đội từ lúc lên.
- **Thanh đua** tính bằng **% đường về quê**, không hiện km (3 tuyến thật dài 325 / khoảng 1.400 / 1.676 km).

## 5. Tốc độ

```
tốc độ đội = tốc độ nền × (1 + xăng tim + cổ vũ + quyền năng đang chạy) × hệ số giữ sát nút
```

| Hành động | Tác dụng |
|---|---|
| Thả tim | Xăng cho đội. Tính bằng **phần của đội trong tổng tim 6 s gần nhất**, có trần mỗi người, để miền Nam đông người không mặc định thắng |
| Comment cổ vũ (`Bắc ơi`, `nhanh lên`, `chạy đi anh Tư`…) | Tăng tốc nhỏ, mỗi người tối đa 1 lần / 10 s; tên bay ngang xe |
| Comment hỏi | Không cộng điểm; Anh Tư trả lời |

**Giữ sát nút:** xe dẫn hơn 15% thì chậm lại một chút, ngụy trang thành «đoạn đường đông»; xe sau «bám hút gió». Không bao giờ hiện chữ «bị làm chậm». Mục tiêu: không miền nào thắng quá 45% số vòng trong ngày; số liệu live ghi tỉ lệ thắng theo miền để chỉnh.

## 6. Quà: mỗi mốc xu một quyền năng

Tính theo **giá trị xu**, không theo tên quà. Mốc đặt trùng giá các quà phổ biến: Hoa hồng 1, Finger Heart 5, Doughnut 30, Hand Hearts 100, Galaxy 1.000. Quà combo cộng dồn trong 3 s rồi lấy bậc theo tổng. Mọi thứ cố định, **không ngẫu nhiên**.

### 6a. Cho xe mình

| Xu | Quyền năng | Tác dụng | Trên màn hình |
|---|---|---|---|
| 1–4 | 📯 **Bóp còi** | Tăng tốc 2 s, cộng dồn | Tên người tặng bật trên nóc xe, tiếng còi |
| 5–9 | ⚡ **Nước tăng lực** | Tăng tốc mạnh 6 s | Lửa ống xả, Anh Tư gọi tên |
| 30–99 | 🛣️ **Làn ưu tiên** | Vọt lên một đoạn cố định (không vượt vạch đích) | Xe chuyển sang làn trống phóng vụt lên |
| 100–299 | 🚌 **Bao xe** | Tăng tốc 8 s + tên trên băng rôn xe cả vòng + chọn nhạc + Anh Tư đọc lời nhắn (qua bộ lọc) | Băng rôn «Xe Tết của [tên]» |
| ≥ 1.000 | 🎆 **Bao cả đoàn** | Cảnh riêng 12 s: pháo hoa, chúc Tết đích danh; sau đó đội mình tăng tốc mạnh, hai xe kia chậm 3 s | Dùng lại cảnh chúc Tết 1.000 xu đang có |

### 6b. Chặn xe đối thủ

| Xu | Quyền năng | Tác dụng | Trên màn hình |
|---|---|---|---|
| 10–29 | 🚧 **Kẹt trạm thu phí** | Xe bị nhắm chạy chậm còn một nửa trong 2 s | Barie trạm thu phí hạ xuống trước xe đó |
| 300–999 | 🦁 **Đoàn múa lân chặn đường** | Xe bị nhắm dừng 3 s «lì xì cho lân mới được qua» | Đoàn lân múa trước đầu xe, trống chiêng; xe đó chỉ đi tiếp khi lân nhận lì xì |

**Luật chặn, để vui chứ không thành bắt nạt:**
1. **Chỉ nhắm xe đang dẫn**, không bao giờ nhắm xe đang thua.
2. **Đội mình đang dẫn mà tặng quà chặn** thì quà đổi thành 🛡️ **khiên** cho xe mình (12 s không bị chặn). Không quà nào phí.
3. **Xe vừa bị chặn có khiên tự động 12 s**, để không bị khoá liên tục.
4. **Không có va chạm, không có tai nạn, không có cảnh xe hỏng.** Chỉ có kẹt trạm thu phí, múa lân, những thứ gặp thật ngày Tết. Giữ nguyên tắc cũ của Xe Tết: Tết nhạy cảm về an toàn giao thông.

### 6c. Ghi nhận người tặng

- **Trưởng đoàn:** người góp nhiều nhất của mỗi xe trong vòng (tim quy đổi + xu). Tên ghim trên xe, được đọc đầu tiên khi về đích.
- Mỗi lần tặng kèm dòng «🎯 thêm X xu → [quyền năng kế]» (dùng lại gợi ý bậc đang có).
- Lời Anh Tư **không xin quà**: game chơi đủ bằng tim và comment. Anh Tư chỉ cảm ơn và bình luận điều vừa xảy ra.

## 7. Anh Tư bình luận trận (thứ làm cuộc đua gay cấn)

Một cuộc đua không ai bình luận thì giống xem thanh tải dữ liệu. Anh Tư nói theo diễn biến, có hàng đợi ưu tiên và khoảng nghỉ (tối đa khoảng 1 câu / 4 s; quà lớn và lật kèo được chen lên trước):

| Diễn biến | Ví dụ |
|---|---|
| Lật kèo | «Miền Trung vượt lên rồi bà con ơi!» |
| Bám sát | «Xe Nam bám đuôi xe Bắc, cách có một gang tay!» |
| Quà | «Hoa hồng của Minh Anh, xe Bắc bốc lên rồi!» |
| Bị chặn | «Đoàn lân của anh Hùng chặn xe Nam, lì xì đi rồi mới qua nha!» |
| Nước rút | «30 giây cuối, quà nhân đôi, chưa biết ai về trước đâu!» |
| Về đích | «3… 2… 1… Chúc mừng năm mới bà con miền Trung!» |

Nhập vai giữ như bản cũ: «say xe» thì đưa bọc, «đổi nhạc» thì mở bình chọn, «bao lâu tới» thì báo % và tỉnh sắp tới. Riêng «bao tài xế bao nhiêu» thì hiện bảng quyền năng 5 s.

**Giọng:** câu cố định (lật kèo, nước rút, đếm ngược) được tạo sẵn bằng VieNeu và lưu tạm khi khởi động, nên không trễ. Câu có tên người thì tạo lúc chạy; quá 2 s chưa xong thì bỏ, chỉ hiện chữ.

## 8. Lý do quay lại

- **Bảng tỉnh cả mùa:** mỗi vòng thắng cộng «lượt về quê» cho các tỉnh có người trên xe thắng; bảng «Tỉnh về quê đông nhất mùa Tết 2027».
- **Chuỗi thắng của miền:** «Miền Trung thắng 3 vòng liền, ai chặn?»
- **Cá nhân:** số chuyến, ngày liên tiếp, danh hiệu (đã có trong `viewers`).
- **Mở live:** Anh Tư đọc kết quả hôm qua và tỉnh dẫn đầu mùa.

## 9. Khi phòng vắng

| Tình huống | Cách chạy |
|---|---|
| Chỉ một đội có người | Không đua: một xe chạy về quê như thường, về đích vẫn có giao thừa nhỏ |
| Dưới 10 người xem (cài được) | Tự chuyển sang chế độ cũ (một xe về quê), có người thì đua lại ở vòng sau |
| Hai đội có người | Đua 2 xe; xe thứ ba chạy nền phía sau, không tính |

## 10. Giữ gì, thay gì

| Phần | Quyết định |
|---|---|
| Kết nối TikTok, ghép combo, lọc bậy, hiểu tên tỉnh, giọng VieNeu, `viewers`, số liệu live | **Giữ nguyên** |
| Điểm đối kháng, giờ vàng, tiếp sức (PLAN-151) | **Tái dùng** cho đua 3 đội |
| Xe, đường, pháo hoa, cổng làng, cảnh chúc Tết 1.000 xu | **Tái dùng**; thêm xe thứ ba, đường 3 làn, sơn màu đội |
| Máy trạng thái chuyến (đón → chạy → trạm → thả khách) | **Giữ làm chế độ cũ.** Chế độ đua là module riêng (`game/race.py`), chọn trên `/control` |
| Thả khách giữa đường, xe tăng cường, hàng chờ 24 ghế | **Không dùng trong chế độ đua** (xe không giới hạn chỗ: thêm ghế phụ) |
| Chip kéo người xem về bot hoàn tiền | **Giữ**, hiện ở màn bến xe |

`engine.py` đã dài 3.228 dòng, nên **không nhét thêm** vào đó.

## 11. Năm điểm đã chốt theo nghiên cứu

| # | Chốt | Căn cứ ngắn |
|---|---|---|
| 1 | Có quà chặn đối thủ, nhưng chỉ nhắm xe dẫn, có khiên, chặn bằng thứ vui ngày Tết | Game TikTok trả phí đều có quà phá đối thủ; khảo sát Ipsos: 34% tặng quà để được chú ý, 34% để được tham gia |
| 2 | Tây Nguyên gộp miền Trung | Tây Nguyên chỉ 8% người xem |
| 3 | Vòng 3 phút 30 | Người xem ở lại 2–3 phút |
| 4 | Trạm dừng chân thành sự kiện 20 s giữa trận | Trạm là pha nhiều comment nhất (khoảng 15 / phút so với 10 lúc chạy) |
| 5 | Mốc xu 1 / 5 / 10 / 30 / 100 / 300 / 1.000 trùng giá quà phổ biến | Dễ nhớ; chỉnh sau buổi thử |

## 12. Nghiên cứu đã dùng

- **Thể loại đã có người làm và đang bán:** game đua theo đội trên TikTok LIVE, người xem comment mã đội để chọn phe, quà đẩy phe mình lên ([Country Race](https://interactivetikgames.itch.io/country-race), [Big TikTok Animal Race](https://fartisart.itch.io/tiktok-animal-race/devlog/986280/how-to-earn-money-on-tiktok-with-interactive-live-games-hint-try-big-tiktok-animal-race)). Họ chỉ nói chung chung là «người xem ở lại lâu hơn để xem ai thắng», không có số liệu. **Điểm khác của mình:** bản sắc Tết và quê hương, quyền năng có tên người tặng, giọng Anh Tư nhập vai, bảng tỉnh cả mùa.
- **Quà phá đối thủ** có trong game trả phí ([Devign LIVE Games](https://gaming.devignlb.com/games)).
- **Động lực tặng quà** ([Ipsos, khảo sát do TikTok đặt, Mỹ, 500 người](https://www.ipsos.com/en-us/creator-economy-redefined-how-interactive-livestream-gifting-transforming-entertainment); [Tubefilter tóm tắt](https://www.tubefilter.com/2025/12/02/tiktok-live-ipsos-virtual-gifting-data-study/amp/)): cảm ơn người làm nội dung 35%, muốn phần tương tác 34%, muốn nổi bật / được thấy 34%, giao lưu với người xem khác 32%. Nghiên cứu học thuật về Douyu và Twitch: hoà nhập cộng đồng là động lực lớn ([Frontiers 2022](https://www.frontiersin.org/articles/10.3389/fpsyg.2022.953484/full), [arXiv 2025](https://arxiv.org/html/2501.09235v1)). Từ đó: quyền năng ghi tên người tặng, có Trưởng đoàn, có đội.
- **Nhịp PK của TikTok** thường được các trang hướng dẫn nói là 5 phút, nhưng trang chính thức của TikTok không ghi ([streamer.guide](https://streamer.guide/guides/tiktok-live-battles)).
- **Giữ sát nút** giúp trận gay cấn trong game giải trí, nhưng phải kín đáo, lộ ra thì người chơi bực ([Game Developer](https://gamedeveloper.com/design/the-value-of-rubber-banding-an-engagement-driver-), [Law of Game Design](https://lawofgamedesign.com/tag/mario-kart/)).
- **Giá quà phổ biến:** Hoa hồng 1, Finger Heart 5, Doughnut 30, Hand Hearts 100, Galaxy 1.000 xu ([Fourthwall](https://fourthwall.com/blog/a-guide-to-tiktok-gift-values-how-much-are-they-worth)). Giá thật phải xem trong bảng quà của app.
- **Số liệu kênh** (`storage/db/xe_tet.db`, 5 buổi tháng 11): chia miền, nhịp comment theo pha, khoảng 7 người comment mỗi phút. Vì ít người comment nên **tim** (khoảng 300 tim/phút ở buổi đông) mới là nguồn xăng chính, còn comment chỉ cộng thêm.
- **Chưa có số liệu chứng minh** thể loại này giữ chân người xem tốt hơn. Phải đo bằng chính live của kênh (mục 11): xen kẽ buổi chế độ đua với buổi chế độ cũ.

## 13. Cách biết đổi có hiệu quả

Đo bằng phần ghi số liệu live đang có (`live_minutes`, `live_phases`, thêm pha đua), so với 5 buổi tháng 11:

| Chỉ số | Hiện tại | Mục tiêu bản thử |
|---|---|---|
| Thời gian ở lại trung bình | 2–3 phút | ≥ 5 phút |
| Xu / giờ | khoảng 19 | ≥ 200 |
| Người tặng / lượt vào phòng | khoảng 1% | ≥ 3% |
| Người comment rồi im trong 3 phút | 68% | ≤ 50% |
| Tỉ lệ thắng của miền mạnh nhất trong ngày | — | ≤ 45% |

Tuần đầu mùa: xen kẽ buổi chế độ đua với buổi chế độ cũ, cùng khung giờ.

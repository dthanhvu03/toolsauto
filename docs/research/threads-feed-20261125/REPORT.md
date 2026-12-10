# Đọc feed Threads và cách người dùng nối chuyện — 25/11/2026

Chủ bot yêu cầu mở rộng ngoài Canva, đọc news feed thật để hiểu cách người dùng nói chuyện trên Threads. Đây là nghiên cứu đọc trực tiếp UI và cập nhật data foundation; không phải thử nghiệm phân phối hoặc triển khai agent.

## Cách thu thập

- Phiên đăng nhập: @us28qt, tab Threads có sẵn. Bắt đầu từ Search trước đó rồi mở Home → For you; không tìm thêm keyword để chọn mẫu chính.
- Lượt For you đầu: 28 card qua phần đầu và bốn lượt scroll. Khi quay lại Home: 9 card mới. Tổng **37 permalink khác nhau**, **36 có chữ tiếng Việt**, 1 tiếng Anh. Ghi cả bài ít/nhiều tương tác, không chỉ chọn viral.
- Mở có chủ đích sáu permalink để so sánh kiểu hội thoại: hỏi món ăn, hỏi AI công việc, chuyện mua sắm, mở chuyện đời sống, meme ngành học và xin gợi ý quà.
- Đọc **42 reply đang hiển thị**, **9 reply có nhãn tác giả gốc**. Cả sáu trang đều sort **Top**. Có mở một nhánh Show replies ở bài AI; nhánh đó là người bình luận nối lời, không phải chủ bài hỏi tiếp.
- Đối chiếu thêm: Following 4 card; profile công khai @_wlowii 6 card. Số được giữ riêng theo surface, không cộng thành tổng unique của For you.
- Hoàn tất quan sát lúc **19:03:41 ngày 25/11/2026 (Asia/Saigon)**, tương ứng 2026-11-25T12:03:40.997Z. Timestamp này là cuối lượt thu thập; counters từng bài đã đọc trước đó trong cùng buổi, không phải cùng một giây.
- Chỉ điều hướng, scroll và mở nhánh. Không like/follow/reply/DM, không gửi form, không truy cập inbox, không mở link ngoài, không bật worker hoặc lịch.

## Những gì quan sát được

1. **Feed hiện tại không xếp đơn thuần từ mới đến cũ.** Phần đầu For you xen tuổi bài 32 phút, 3 giờ, 9 giờ, 21 giờ rồi 24 phút; có card nhãn First thread, nhiều tác giả có nút Follow. Điều này chỉ mô tả UI của phiên, chưa giải thích lý do đề xuất từng bài.
2. **Không có một văn phong Threads duy nhất.** Có caption vài từ, câu hỏi một đoạn, kể chuyện dài, chữ thường, viết hoa và ngôn ngữ nghề nghiệp. Bài viết hoa tự nhắc chi tiêu ở lượt Home sau cũng có tương tác; không lấy lowercase làm điều kiện đúng/sai.
3. **Reply là phần tiếp của nội dung.** Người đọc gợi ý, cảm ơn, bổ sung chi tiết, kể chuyện hoặc nối đùa. Chủ bài có thể trả lời nhiều lần; số reply không phải số người và càng không phải số khách.
4. **Meme có thể để ngỏ cho người đọc tự nối.** Mẫu ngành học dùng một caption + ảnh, không hỏi/CTA, nhưng phần trả lời vẫn có câu đùa và liên hệ trải nghiệm. Phải đọc ảnh/ngữ cảnh trước khi học kiểu caption.
5. **Lời chào hàng có mặt nhưng không chứng minh hiệu quả.** Năm reply đầu mẫu quà tặng đều giới thiệu hàng/dịch vụ/bài khác; một reply ghim ở mẫu đời sống chuyển sang giới thiệu app. Không suy đó là spam, paid placement, được tin tưởng hay có đơn.
6. **Profile giúp tránh học giọng từ một bài nổi.** @_wlowii có cả meme, đùa về game và bài nhờ giúp thực tế ở các thời điểm khác nhau. Cùng một tài khoản không dùng một giọng cho mọi chuyện.

## Hướng áp dụng vào foundation

- Bỏ ví dụ tập san/Canva khỏi hướng dẫn Threads chung; giữ hook Canva ở overlay riêng.
- Chọn theo việc muốn nói: hỏi cụ thể, quan sát, kể chuyện, chia sẻ hữu ích, đùa hoặc reply. Câu hỏi và CTA là tùy ngữ cảnh.
- Giọng tự nhiên cần chi tiết đúng chuyện và nhịp câu hợp lý. Lowercase, slang, emoji, kéo dài chữ là công cụ, không phải checklist Gen Z.
- Reply trả lời một chỗ cụ thể hoặc thêm điều có ích. Không khen chung rồi bẻ sang bot/link; offer được ghi thành nhóm riêng.
- Học cấu trúc/nhịp, không mượn chuyện mua hàng, cảm xúc hay kết quả AI của người khác làm trải nghiệm của mình.
- Chấm sự rõ ràng/tự nhiên và đo hiệu quả thành hai việc riêng. Để giả thuyết thuật toán ở trạng thái chưa xác định.

## Inventory For you — lượt đầu

Nhãn đếm giữ nguyên như UI; **—** nghĩa là nút không hiển thị con số, không đồng nghĩa 0. K là nhãn làm tròn. Không có post views. Những đoạn chưa mở permalink chỉ có mức bằng chứng feed card. Claim trong bài không được kiểm chứng ở đây.

| # | Nguồn | Tuổi bài trên UI | Ngôn ngữ | Dạng bài / ghi chú | Like | Reply | Repost | Share |
|---|---|---|---|---|---|---|---|---|
| 1 | [@hcdi_07](https://www.threads.com/@hcdi_07/post/DgKavzKk0bL) | 32m | vi | hỏi chuyện đời sống | 2 | 2 | — | — |
| 2 | [@_nghiepdata.ai](https://www.threads.com/@_nghiepdata.ai/post/DgKGFZREzh3) | 3h | vi | hỏi kinh nghiệm AI/video | 2 | 6 | — | — |
| 3 | [@timabcdcs](https://www.threads.com/@timabcdcs/post/DgJbxdmo3Kc) | 9h | vi | quan điểm chính trị; không phân tích sâu | 462 | 229 | 7 | 10 |
| 4 | [@baro.kl](https://www.threads.com/@baro.kl/post/DgIJO3hI2sD) | 21h | vi | ảnh/sự kiện pháo hoa | 8.3K | 78 | 505 | 1.5K |
| 5 | [@khongbiet_nx](https://www.threads.com/@khongbiet_nx/post/DgKbohlE38p) | 24m | vi | xin gợi ý máy nghe nhạc, có giới hạn chi phí | 1 | 1 | — | — |
| 6 | [@bbi_iu.06](https://www.threads.com/@bbi_iu.06/post/DgH-Ay6E5eH) | 23h | vi | hỏi món ăn lần đầu, có ngân sách | 6.7K | 163 | 268 | 752 |
| 7 | [@pduonng](https://www.threads.com/@pduonng/post/DgKP_I5ETLT) | 2h | vi | kể chuyện mua sắm dài, cảm xúc mạnh | 169 | 41 | 2 | 28 |
| 8 | [@_nthvh](https://www.threads.com/@_nthvh/post/DgJ9Fd1Eplc) | 4h | vi | caption ngắn + ảnh đùa về thuyết trình | 12.6K | 210 | 1.4K | 1.3K |
| 9 | [@kelwithoutth](https://www.threads.com/@kelwithoutth/post/DgJ99rJStA_) | 4h | vi | xung đột và công kích vùng miền; không dùng làm giọng mẫu | 114 | 39 | 1 | 4 |
| 10 | [@_wlowii](https://www.threads.com/@_wlowii/post/DgIqDcIEo8e) | 16h | vi | meme về ngành học/nghề nghiệp | 11.2K | 35 | 2.7K | 993 |
| 11 | [@huy507149](https://www.threads.com/@huy507149/post/DgKeTEHAeAW) | ~1m | vi | lời rủ liên kết Shopee + ảnh | — | — | — | — |
| 12 | [@game.garden_vn](https://www.threads.com/@game.garden_vn/post/DgJ8_57EhqO) | 4h | vi | hỏi mua CapCut cho thiết bị cụ thể | 5 | 18 | — | 2 |
| 13 | [@engfa.xing](https://www.threads.com/@engfa.xing/post/DgKYgBbkYki) | 52m | vi | xin gợi ý quà sinh nhật | 11 | 48 | — | — |
| 14 | [@callmepy._](https://www.threads.com/@callmepy._/post/DgKddkDgVS4) | 9m | vi | hỏi xử lý giao hàng + ảnh | — | — | — | — |
| 15 | [@khoivu3750](https://www.threads.com/@khoivu3750/post/DgKbf-skidj) | 26m | vi | xin lời chúc sinh nhật; không đào sâu thông tin cá nhân | 13 | 14 | — | — |
| 16 | [@d4ydx0](https://www.threads.com/@d4ydx0/post/DgKdg-vIP-E) | 8m | vi | than giá giảm sau khi nhận hàng + ảnh | 1 | — | — | — |
| 17 | [@ptp.phucpham](https://www.threads.com/@ptp.phucpham/post/DgKMvYtEyiD) | 2h | vi | caption rất ngắn + ảnh meme | 930 | 20 | 22 | 288 |
| 18 | [@too_uynee.ig](https://www.threads.com/@too_uynee.ig/post/DgKdUJTha4i) | 10m | vi | xin game iPad, viết HOA và nêu loại không thích | — | — | — | — |
| 19 | [@vynghene](https://www.threads.com/@vynghene/post/DgICdhdn5Rp) | 22h | vi | hỏi Claude làm slide bằng giọng thân mật | 889 | 29 | 165 | 210 |
| 20 | [@my_nhi_2210](https://www.threads.com/@my_nhi_2210/post/DgKdY9Gny_L) | 10m | vi | kể vấn đề giao hàng + ảnh | — | — | — | — |
| 21 | [@itsellera__](https://www.threads.com/@itsellera__/post/DgH7iDEgcht) | 23h | vi | mời chia sẻ giai đoạn khó khăn; không lưu chuyện riêng của replies | 2K | 381 | 164 | 71 |
| 22 | [@hanhphrv_](https://www.threads.com/@hanhphrv_/post/DgKRkF0GIvp) | ~1h | vi | xin cách xử lý vết ố + ảnh | 1 | — | — | — |
| 23 | [@myqnam](https://www.threads.com/@myqnam/post/DgKGiD8EiuO) | 3h | vi | xin tư vấn makeup cho show diễn | 19.1K | 651 | 1K | — |
| 24 | [@_jennier20_](https://www.threads.com/@_jennier20_/post/DgKdVk5E6RX) | 10m | vi | đùa về xu mua sắm + ảnh; không xác nhận claim tiền | 1 | — | — | — |
| 25 | [@lalatoi15](https://www.threads.com/@lalatoi15/post/DgIcQ9RsSFA) | 18h | vi | mở chuyện về cảm giác tự do ở nơi lạ | 16.1K | 197 | 1.4K | 105 |
| 26 | [@nguyenhanh11_](https://www.threads.com/@nguyenhanh11_/post/DgKZuJ1gUvt) | 42m | vi | hỏi nhờ xem tình huống trong ảnh | — | — | — | — |
| 27 | [@thuloan.01](https://www.threads.com/@thuloan.01/post/DgIZVD9ksww) | 19h | vi | câu khẳng định tín ngưỡng; không xác nhận nội dung đúng | 12K | 40 | 493 | 26 |
| 28 | [@itstressrelief_711](https://www.threads.com/@itstressrelief_711/post/DgH6zpnD_jO) | 23h | vi | caption tình huống + video hài | 8.5K | 125 | 2.7K | 390 |

## Inventory For you — quay lại Home

| # | Nguồn | Tuổi bài trên UI | Ngôn ngữ | Dạng bài / ghi chú | Like | Reply | Repost | Share |
|---|---|---|---|---|---|---|---|---|
| 1 | [@muse](https://www.threads.com/@muse/post/DgIm7qboEws) | 17h | en | caption tiếng Anh; loại khỏi mẫu giọng Việt | 854 | 22 | 15 | — |
| 2 | [@tuantnw](https://www.threads.com/@tuantnw/post/DgKV3I6j1fL) | ~1h | vi | cần tìm người làm slide | 2 | 8 | — | — |
| 3 | [@wss.genz](https://www.threads.com/@wss.genz/post/DgKeuxDgJlC) | 2m | vi | caption hai ký hiệu + ảnh meme | — | — | — | — |
| 4 | [@pntkjie](https://www.threads.com/@pntkjie/post/DgJ5JFIEns3) | 5h | vi | xin quà Giáng sinh số lượng khoảng 20 người | 31 | 115 | — | 3 |
| 5 | [@000a0.001](https://www.threads.com/@000a0.001/post/DgKZ9Ebk5Nf) | 44m | vi | hỏi công cụ dựng video miễn phí | 2 | 5 | — | — |
| 6 | [@jerrycherry.luv](https://www.threads.com/@jerrycherry.luv/post/DgKZyA0E4BR) | 45m | vi | hỏi về đơn hàng bị giữ trong kho | — | — | — | — |
| 7 | [@_sabineeya](https://www.threads.com/@_sabineeya/post/DgJ13gSpYzw) | 5h | vi | hỏi cách học với Claude mà không phụ thuộc | 11 | 14 | — | — |
| 8 | [@sochill.100](https://www.threads.com/@sochill.100/post/DgIIblsk38U) | 21h | vi | tự nhắc tiêu tiền bằng chữ HOA | 12.7K | 81 | 5.1K | 526 |
| 9 | [@vng.ng0406](https://www.threads.com/@vng.ng0406/post/DgJ9twViRQV) | 4h | vi | kể mua thiết bị dài, có ảnh; không kiểm chứng giá | 19 | 6 | — | — |

## Sáu mẫu hội thoại

### Hỏi món ăn có ngân sách

Nguồn: [bài gốc](https://www.threads.com/@bbi_iu.06/post/DgH-Ay6E5eH). Nhãn khi mở: like 6.7K, reply 163, repost 270, share 755. Sort: **Top**.

Mẫu đọc: **12 reply**, trong đó **6 của tác giả gốc**. Sáu phản hồi gợi ý món, lưu ý hoặc nêu ý kiến; chủ bài có sáu câu cảm ơn ngắn xen giữa.

Đặc điểm câu chữ: câu hỏi có ràng buộc; em/ạ/thui.

Đối chiếu nhánh: [reply 1](https://www.threads.com/@pahnmyu/post/DgIcf4MtD8_), [reply 2](https://www.threads.com/@bbi_iu.06/post/DgIdjAPk-Up), [reply 3](https://www.threads.com/@moniuoi_3/post/DgKILssvQYC).

Giới hạn: Chưa xác minh menu, giá hay trải nghiệm ăn. Không tính 163 reply thành 163 người.

### Hỏi học dựng video bằng AI

Nguồn: [bài gốc](https://www.threads.com/@_nghiepdata.ai/post/DgKGFZREzh3). Nhãn khi mở: like 2, reply 6, repost —, share —. Sort: **Top**.

Mẫu đọc: **4 reply**, trong đó **0 của tác giả gốc**. Ba reply ban đầu gồm lời chào bán và lời khuyên. Mở một Show replies thấy người bình luận tự nối thêm các bước, không phải tác giả gốc hỏi tiếp.

Đặc điểm câu chữ: câu dài; từ nghề nghiệp lẫn lời hỏi thân mật.

Đối chiếu nhánh: [reply 1](https://www.threads.com/@vinclair.93/post/DgKInHFGIae), [reply 2](https://www.threads.com/@vinclair.93/post/DgKInEmmEOy).

Giới hạn: Bốn reply nhìn thấy, không phải toàn bộ sáu reply. Không kiểm chứng lời tự giới thiệu, performance hay khóa học; không lưu số điện thoại.

### Kể chuyện mua sắm

Nguồn: [bài gốc](https://www.threads.com/@pduonng/post/DgKP_I5ETLT). Nhãn khi mở: like 170, reply 41, repost 2, share 28. Sort: **Top**.

Mẫu đọc: **6 reply**, trong đó **3 của tác giả gốc**. Ba người khác bổ sung ý kiến; chủ bài đáp ba lần với chi tiết mới. Nội dung mua sắm không chỉ là xin link hoặc chào hàng.

Đặc điểm câu chữ: một đoạn dài; t/nhg/hq; so sánh gây hình dung.

Đối chiếu nhánh: [reply 1](https://www.threads.com/@gem_starlight/post/DgKQ0oShUrD), [reply 2](https://www.threads.com/@pduonng/post/DgKRatqEb34).

Giới hạn: Chỉ phân tích cách kể và đối đáp; không xác nhận cáo buộc về cửa hàng, nhân viên hay người mua.

### Mở chuyện đời sống

Nguồn: [bài gốc](https://www.threads.com/@lalatoi15/post/DgIcQ9RsSFA). Nhãn khi mở: like 16.2K, reply 197, repost 1.4K, share 105. Sort: **Top**.

Mẫu đọc: **5 reply**, trong đó **0 của tác giả gốc**. Bốn reply chia sẻ quan điểm/chuyện riêng; một reply có nhãn Pinned và chuyển sang giới thiệu app. Nhãn ghim ảnh hưởng thứ tự đọc mẫu.

Đặc điểm câu chữ: lời dẫn trò chuyện; câu hỏi suy ngẫm.

Đối chiếu nhánh: [reply 1](https://www.threads.com/@lion.21026041/post/DgIfUkAk5PO), [reply 2](https://www.threads.com/@xavia.25/post/DgIh-hvk9PR).

Giới hạn: Không lưu lại nội dung đời tư chi tiết. Không suy ra reply ghim là uy tín, được trả tiền hoặc hiệu quả.

### Meme ngành học/nghề nghiệp

Nguồn: [bài gốc](https://www.threads.com/@_wlowii/post/DgIqDcIEo8e). Nhãn khi mở: like 11.3K, reply 35, repost 2.8K, share 998. Sort: **Top**.

Mẫu đọc: **10 reply**, trong đó **0 của tác giả gốc**. Mười reply nối bằng câu đùa, chuyện học/làm hoặc liên hệ ngữ cảnh ảnh. Người đọc tự đem câu chuyện của họ vào.

Đặc điểm câu chữ: một câu + ảnh; mỉa nhẹ bằng ngoặc kép; không có câu hỏi hoặc CTA.

Đối chiếu nhánh: [reply 1](https://www.threads.com/@joycephamnehe/post/DgJk-T8DzaU), [reply 2](https://www.threads.com/@this_is_vanhhh/post/DgJzWlgE-T0).

Giới hạn: Ảnh đã xem trực tiếp. Nhiều repost trong snapshot không chứng minh thuật toán thưởng meme; không mượn chuyện của người khác làm trải nghiệm của mình.

### Xin gợi ý quà sinh nhật

Nguồn: [bài gốc](https://www.threads.com/@engfa.xing/post/DgKYgBbkYki). Nhãn khi mở: like 13, reply 48, repost —, share —. Sort: **Top**.

Mẫu đọc: **5 reply**, trong đó **0 của tác giả gốc**. Cả năm reply đầu đang hiển thị đều giới thiệu hàng/dịch vụ hoặc bài quà tặng. Một reply chứa quote card; card đó không được đếm thành reply thứ sáu.

Đặc điểm câu chữ: câu ngắn; các bác/e; lỗi gõ không cản hiểu.

Đối chiếu nhánh: [reply 1](https://www.threads.com/@ourwatches.2hand/post/DgKdArqk3s_), [reply 2](https://www.threads.com/@lailalanday0/post/DgKZqOnmDwZ).

Giới hạn: Không gọi các offer là spam hay giao dịch thành công. Không suy ra 48 reply là 48 khách có nhu cầu.

## Following và profile

Following hiển thị bốn card đầu thuộc hai tài khoản; không kết luận thứ tự toàn feed hoặc tỷ lệ chủ đề/ngôn ngữ chỉ từ đoạn này.

| # | Nguồn | Tuổi bài trên UI | Ngôn ngữ | Dạng bài / ghi chú | Like | Reply | Repost | Share |
|---|---|---|---|---|---|---|---|---|
| 1 | [@wss.genz](https://www.threads.com/@wss.genz/post/DgKeuxDgJlC) | 3m | vi | caption ngắn + ảnh; trùng For you | — | — | — | — |
| 2 | [@wss.genz](https://www.threads.com/@wss.genz/post/DgKX8TNgRTm) | ~1h | vi | caption chơi chữ + ảnh | 1 | — | — | — |
| 3 | [@wss.genz](https://www.threads.com/@wss.genz/post/DgKRCvNCJPM) | 2h | vi | caption tình huống CV + ảnh | 1 | — | — | — |
| 4 | [@chiitan7407](https://www.threads.com/@chiitan7407/post/DgKQJj7D9LG) | 2h | en/ja | video + caption ngoại ngữ; không dùng học giọng Việt | 146 | 5 | 7 | — |

Profile [@_wlowii](https://www.threads.com/@_wlowii) hiển thị nhãn **11 followers**, **102K recent views** lúc đọc. Đây là số của profile ở thời điểm đọc; recent views không phải views của riêng bài meme, số follower hiện tại không cho biết số lúc đăng. Không suy tỷ lệ reach/follower hoặc quy luật viral.

| Nguồn trên profile | Tuổi/ngày hiển thị | Dạng bài | Like | Reply |
|---|---|---|---|---|
| [bài](https://www.threads.com/@_wlowii/post/DgIqDcIEo8e) | 17h | meme đã gặp trên For you | 11.3K | 35 |
| [bài](https://www.threads.com/@_wlowii/post/DfVvnrIEgCt) | 05/11/2026 | câu đùa + ảnh minh họa | 17 | — |
| [bài](https://www.threads.com/@_wlowii/post/Ddga1Drkt_I) | 20/09/2026 | chuyện game + ảnh | — | — |
| [bài](https://www.threads.com/@_wlowii/post/DcGUajQkv4j) | 16/08/2026 | bài nhờ tìm chỗ ở | — | — |
| [bài](https://www.threads.com/@_wlowii/post/DcDiS21Es33) | 15/08/2026 | bài nhờ giúp thực tế | 7 | 13 |
| [bài](https://www.threads.com/@_wlowii/post/Db9BUabkjwH) | 13/08/2026 | đùa bằng lặp câu + ảnh | — | — |

## Giới hạn và cách kiểm tra tiếp

- Đây là một phiên/account trong một buổi, có cá nhân hóa và lịch sử trước đó. 36/37 bài tiếng Việt là tỷ lệ của mẫu, không phải tỷ lệ nền tảng.
- Không xác minh tuổi, quốc tịch hoặc danh tính bằng tiếng Việt, nickname hay chủ đề; không gắn nhãn người dùng là Gen Z.
- Mẫu reply sort Top có thể thiên lệch; một reply Pinned và một quote card được ghi riêng. Không gọi 33 reply còn lại là 33 người khác nhau. Các nhánh chưa mở không được coi đã đọc.
- Không giữ nội dung nhạy cảm/đời tư chi tiết, số điện thoại hay email từ reply. Bài chính trị, công kích và tâm sự khó khăn chỉ được inventory theo chủ đề, không dùng làm mẫu khai thác thương mại.
- Tương tác tích lũy khác tuổi bài, tác giả và chủ đề; không so sánh thẳng để kết luận style gây ra nhiều reach.
- Chưa có post views, attribution, lượt vào profile hoặc chuyển đổi bot. Chưa xác định giờ vàng, tác động của link/hashtag hoặc hệ số ranking. Cần nguồn nền tảng/Insights và phép đo có căn cứ cho các câu hỏi đó.
- Việc thử nội dung công khai hoặc tích hợp runtime là bước khác. Lượt này chỉ tạo dữ liệu/tài liệu trong repo; giữ các nội dung WIP khác.

## Verification

Các tổng số dưới đây là tính lại từ inventory được chép thủ công từ UI; không phải truy vấn backend Threads. Kết quả kiểm tra file/JSON/reference thực tế ở dưới.

Kiểm tra dữ liệu bằng Node.js (JSON.parse, kiểm tra đường dẫn nguồn, authority và evidence/example refs); output thực tế:

```json
{
  "JSON_VALID": true,
  "sources": 8,
  "source_files": 15,
  "feed_examples": 6,
  "behavior_observations": 6,
  "for_you_unique": 37,
  "for_you_vietnamese": 36,
  "reply_sample": 42,
  "original_author_reply_sample": 9,
  "missing_source_files": [],
  "bad_authorities": [],
  "bad_evidence_refs": [],
  "bad_example_refs": [],
  "absent_feed_inventory_rows": [],
  "invite_token_patterns_found": 0
}
```

git diff --check -- docs/GENZ_VOICE_FOUNDATION_V1.json agents/handoffs/current-status.md docs/research/threads-feed-20261125/REPORT.md → exit 0, output rỗng. Hai artifact mới còn untracked; kiểm tra whitespace trực tiếp cũng được chạy để bao phủ chúng.

Rà soát độc lập bằng Codex: số đếm và tham chiếu khớp; không thấy lỗi chặn. Đã sửa rubric CTA thành điều kiện chỉ áp dụng khi có CTA/ưu đãi. Kiểm tra whitespace trực tiếp hai artifact mới: direct_artifact_whitespace_errors=[].

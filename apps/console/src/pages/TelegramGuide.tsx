import { useState } from "react";
import { CircleAlert } from "lucide-react";
import { Page } from "@/shell/Page";
import { Card, CardHead } from "@/ui/Card";
import { Copy } from "@/ui/Copy";
import { Field } from "@/ui/Field";
import { Empty } from "@/ui/States";

/**
 * Bảng tra lệnh của bot Telegram điều khiển tool. Chép tay từ `CommandHandler.MENU`
 * (apps/toolsauto/features/telegram_bot/command_handler.py) ngày 24/12/2026: máy chủ chưa có API trả danh sách này,
 * thêm / bớt lệnh ở bot thì phải sửa ở đây.
 */
const GROUPS: { title: string; hint: string; commands: [string, string][] }[] = [
  {
    title: "Luồng video", hint: "Dùng hằng ngày",
    commands: [
      ["/sansang", "Video chờ đăng tay: gửi lại, chọn đoạn, chia phần, đánh dấu đã đăng"],
      ["/moi", "Video mới quét về, kèm nút Xử lý"],
      ["/nguon", "Xem nguồn. Gõ /nguon <id> <min> <max> để đổi ngưỡng, /nguon <id> xoa để xoá"],
      ["/dadang", "Video đã đăng gần nhất, lùi lại được nếu bấm nhầm"],
      ["/tai", "Gõ /tai <link>: chỉ tải bản gốc về máy, không dựng lại"],
      ["/caidat", "Xem và đổi cài đặt luồng video ngay trong Telegram"],
    ],
  },
  {
    title: "Buffer", hint: "Hạn đăng, giờ đăng và chỉ số",
    commands: [
      ["/han", "Còn đăng được bao nhiêu bài: tuần, hôm nay, tháng"],
      ["/hen", "Gõ /hen <mã> 25/09 20:30: hẹn hoặc đổi giờ bài đang chờ"],
      ["/so", "Chỉ số từng kênh. Bấm tên page để xem bài của page đó"],
    ],
  },
  { title: "Threads kéo khách", hint: "Tài khoản tìm khách cho hai bot", commands: [["/keokhach", "Thử A/B, hạn mức trả lời, bật hoặc tắt"]] },
  {
    title: "Hệ thống", hint: "Máy chủ và tiến trình chạy nền",
    commands: [
      ["/status", "Tiến trình chạy nền đang chạy hay tạm dừng"],
      ["/health", "Sức khoẻ hệ thống"],
      ["/tainguyen", "RAM, CPU, ổ đĩa và các tiến trình PM2"],
      ["/donrac", "Kiểm tra rác ổ đĩa. Gõ /donrac don để dọn"],
      ["/pause", "Tạm dừng tiến trình chạy nền"],
      ["/resume", "Cho chạy tiếp"],
      ["/help", "Danh sách lệnh và cách dùng"],
    ],
  },
  {
    title: "Luồng đăng bằng tài khoản Facebook", hint: "Chỉ dùng khi tool có tài khoản Facebook",
    commands: [
      ["/jobs", "Đếm bài đang chạy, đang chờ, bản nháp"],
      ["/drafts", "Bản nháp chờ duyệt"],
      ["/retry", "Gõ /retry <id>: cho một bài chạy lại"],
      ["/viral", "Gõ /viral <min_views> <max_videos>: đổi ngưỡng quét chung"],
      ["/discovery", "Quét tìm kênh mới, chạy nền"],
    ],
  },
];

const BUTTONS: { title: string; hint: string; rows: [string, string][]; note: string }[] = [
  {
    title: "Tin «Video đã chọn page» (lệnh /sansang)", hint: "Hàng trên là việc chính, hàng dưới là việc phụ.",
    rows: [
      ["Xếp vào <tên page>", "Đưa video vào hàng chờ đăng của page đó"],
      ["Đổi page · Đã đăng", "Chọn page khác, hoặc đánh dấu anh đã tự đăng"],
      ["Gửi lại · Chọn đoạn · Chia phần", "Nhận lại file, cắt lấy một đoạn, hoặc chia video thành nhiều phần"],
    ],
    note: "Video chưa chọn page thì hàng đầu là «Chọn page», không có «Đổi page».",
  },
  {
    title: "Tin từng bài trong /han", hint: "Việc hay dùng ở ngoài, việc ít dùng nằm sau nút «Thêm».",
    rows: [
      ["Đăng ngay · Chi tiết", "Đăng luôn không chờ giờ hẹn, hoặc mở đủ số của bài"],
      ["Thêm", "Mở các nút bên dưới"],
      ["Lên đầu · Xuống cuối", "Đổi chỗ bài trong hàng chờ"],
      ["Nháp · Nhân bản", "Đưa bài về bản nháp, hoặc tạo một bài giống hệt"],
      ["Xóa · Xóa hẳn", "Gỡ bài chưa gửi; phải bấm xác nhận lần nữa"],
    ],
    note: "Bài lỗi hiện «Đăng lại» thay cho «Đăng ngay».",
  },
];

export function TelegramGuide() {
  const [text, setText] = useState("");
  const find = text.trim().toLowerCase();
  const shown = GROUPS.map((g) => ({ ...g, commands: g.commands.filter(([c, d]) => !find || c.includes(find) || d.toLowerCase().includes(find)) })).filter((g) => g.commands.length);
  const total = GROUPS.reduce((n, g) => n + g.commands.length, 0);

  return (
    <Page title="Lệnh bot Telegram" about="Bảng tra các lệnh anh gõ cho bot Telegram điều khiển tool, và các nút bot gửi kèm tin. Trang này chỉ để tra, không gửi gì đi.">
      <p className="flex items-start gap-2.5 rounded-xl bg-warn-soft px-4 py-3 text-[14.5px] text-warn">
        <CircleAlert size={18} className="mt-0.5 shrink-0" aria-hidden />
        <span>Bài đã lên Facebook thì nút «Xóa» không gỡ được: Buffer từ chối xoá bài đã đăng, nên reel trùng phải gỡ trên page.</span>
      </p>

      <Card>
        <CardHead title={`Lệnh gõ cho bot (${total})`} hint="Gõ dấu / trong khung chat với bot cũng ra danh sách này." />
        <div className="px-5 py-3 sm:max-w-sm">
          <Field label="Tìm lệnh" hideLabel search placeholder="Tìm lệnh hoặc việc cần làm" value={text} onChange={(e) => setText(e.target.value)} />
        </div>
        {shown.length === 0 ? <Empty title="Không có lệnh nào khớp" /> : shown.map((g) => (
          <section key={g.title} className="border-t border-line">
            <h3 className="flex flex-wrap items-baseline gap-x-3 bg-paper px-5 py-2.5 text-[14px] font-extrabold">{g.title} <span className="font-normal text-muted">{g.hint}</span></h3>
            <ul>
              {g.commands.map(([c, d]) => (
                <li key={c} className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-line px-5 py-2.5">
                  <code className="w-28 shrink-0 rounded-lg bg-soft px-2.5 py-1 text-[14.5px] font-bold text-navy">{c}</code>
                  <span className="min-w-0 flex-1 basis-56 text-[14.5px] wrap-anywhere">{d}</span>
                  <Copy value={c} what={`lệnh ${c}`} />
                </li>
              ))}
            </ul>
          </section>
        ))}
      </Card>

      <div className="grid gap-5 xl:grid-cols-2">
        {BUTTONS.map((b) => (
          <Card key={b.title}>
            <CardHead title={b.title} hint={b.hint} />
            <dl>
              {b.rows.map(([k, v]) => (
                <div key={k} className="border-t border-line px-5 py-2.5 first:border-t-0">
                  <dt className="text-[15px] font-extrabold">{k}</dt>
                  <dd className="text-[14px] text-muted">{v}</dd>
                </div>
              ))}
            </dl>
            <p className="border-t border-line bg-paper px-5 py-3 text-[14px] text-muted">{b.note}</p>
          </Card>
        ))}
      </div>
    </Page>
  );
}

import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { LoginButtons } from "@/components/LoginButtons";
import { getMe } from "@/lib/account";
import { loginConfig } from "@/lib/login-config";

export const dynamic = "force-dynamic";
export const metadata: Metadata = { title: "Đăng nhập ví hoàn tiền", robots: { index: false, follow: false }, alternates: { canonical: "/dang-nhap" } };

export default async function LoginPage() {
  const me = await getMe();
  if (me && me !== "closed") redirect("/vi");
  const { googleClientId, telegramBot, botUrl } = await loginConfig();
  return (
    <main>
      <section className="band"><div className="wrap band-row">
        <span className="eyebrow">Ví hoàn tiền</span>
        <h1>Đăng nhập <em>một chạm</em></h1>
        <p>Đơn mua qua link web tạo cho bạn sẽ tự vào ví. Dùng bot rồi? Đăng nhập cùng tài khoản là thấy ví cũ.</p>
      </div></section>
      <div className="wrap page narrow">
        <section className="panel login-card">
          {me === "closed" ? <p className="hint bad">Ví trên web đang tạm đóng. Bạn vẫn dùng ví trong bot như thường.</p> : null}
          <LoginButtons googleClientId={googleClientId} telegramBot={telegramBot} />
          <div className="login-zalo">
            <b>Dùng bot Zalo?</b>
            <span>Mở bot Zalo, gõ <code>web</code>. Bot gửi link đăng nhập dùng một lần (10 phút), mở ra là thấy đúng ví Zalo của bạn.</span>
          </div>
          <p className="fine">Web chỉ lưu mã tài khoản để nhận ra bạn, không lưu email, tên hay ảnh. Không đăng nhập vẫn mua được:
            {botUrl ? <> <a href={botUrl} target="_blank" rel="noopener">dùng bot Telegram</a>.</> : " dùng bot."}</p>
        </section>
      </div>
    </main>
  );
}

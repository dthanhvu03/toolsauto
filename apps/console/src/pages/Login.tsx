import { useEffect, useState, type FormEvent } from "react";
import { CircleAlert, Eye, EyeOff, Sprout } from "lucide-react";
import { takeReturnPath } from "@/lib/returnPath";
import { Button } from "@/ui/Button";
import { Card } from "@/ui/Card";
import { Field } from "@/ui/Field";

/** Đăng nhập. Chạy ngoài khung menu, trước khi có phiên. */
export function Login() {
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    document.title = "Đăng nhập · ToolsAuto";
    // Lỡ có tên / mật khẩu trên địa chỉ thì xoá khỏi lịch sử trình duyệt.
    if (window.location.search) window.history.replaceState(null, "", window.location.pathname);
  }, []);

  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (busy) return;
    const body = new FormData(e.currentTarget);
    setBusy(true);
    setError("");
    try {
      const r = await fetch("/login", { method: "POST", body, credentials: "same-origin", headers: { Accept: "application/json" } });
      const d = (await r.json().catch(() => null)) as { ok?: boolean; message?: string } | null;
      if (r.ok && d?.ok) {
        window.location.replace(takeReturnPath());
        return; // giữ nút bận tới khi trang mới hiện
      }
      setError(d?.message || `Máy chủ trả lỗi ${r.status}. Thử lại sau ít phút.`);
    } catch {
      setError("Không nối được máy chủ. Kiểm tra mạng rồi thử lại.");
    }
    setBusy(false);
  };

  return (
    <main className="grid min-h-dvh place-items-center bg-navy px-4 py-8">
      <div className="w-full max-w-[400px]">
        <div className="mb-6 flex items-center justify-center gap-3">
          <span className="grid h-12 w-12 place-items-center rounded-xl bg-leaf text-white"><Sprout size={26} aria-hidden /></span>
          <span className="text-[24px] font-extrabold tracking-tight text-white">ToolsAuto</span>
        </div>
        <Card>
          <form onSubmit={submit} className="space-y-4 p-5 sm:p-6">
            <h1 className="text-[22px]">Đăng nhập</h1>
            <Field label="Tên đăng nhập" name="username" autoComplete="username" autoCapitalize="none" autoCorrect="off" spellCheck={false} required />
            <div className="relative">
              <Field label="Mật khẩu" name="password" type={show ? "text" : "password"} autoComplete="current-password" autoCapitalize="none" autoCorrect="off" spellCheck={false} required className="pr-12" />
              <button type="button" onClick={() => setShow(!show)} aria-label={show ? "Ẩn mật khẩu" : "Hiện mật khẩu"} className="absolute bottom-0 right-0 grid h-11 w-11 place-items-center rounded-xl text-muted hover:text-ink">
                {show ? <EyeOff size={19} aria-hidden /> : <Eye size={19} aria-hidden />}
              </button>
            </div>
            {error ? (
              <p role="alert" className="flex items-start gap-2 rounded-xl bg-danger-soft px-3.5 py-3 text-[14.5px] font-semibold text-danger">
                <CircleAlert size={18} className="mt-0.5 shrink-0" aria-hidden /> {error}
              </p>
            ) : null}
            <Button type="submit" busy={busy} className="w-full">Đăng nhập</Button>
          </form>
        </Card>
      </div>
    </main>
  );
}

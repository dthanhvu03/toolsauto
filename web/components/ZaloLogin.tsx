"use client";
import { useState } from "react";

/** Trang link bot Zalo gửi: chỉ đăng nhập khi khách bấm (công cụ xem trước link của app chat không làm mất link). */
export function ZaloLogin({ token }: { token: string }) {
  const [state, setState] = useState<"" | "busy" | "bad" | "closed">("");
  async function go() {
    setState("busy");
    try {
      const res = await fetch("/api/tai-khoan/link", { method: "POST", headers: { "content-type": "application/json" }, credentials: "same-origin", body: JSON.stringify({ token }) });
      if (res.ok) { location.href = "/vi"; return; }
      setState(res.status === 503 ? "closed" : "bad");
    } catch { setState("bad"); }
  }
  return (
    <>
      <button type="button" className="btn main big" onClick={go} disabled={state === "busy" || !token}>Vào ví bằng tài khoản Zalo</button>
      {state === "bad" ? <p className="hint bad">Link đã dùng hoặc hết hạn (10 phút). Gõ «web» trong bot Zalo để lấy link mới.</p> : null}
      {state === "closed" ? <p className="hint bad">Ví trên web đang tạm đóng, bạn dùng ví trong bot Zalo nhé.</p> : null}
    </>
  );
}

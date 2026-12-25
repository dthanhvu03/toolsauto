"use client";
import { useState } from "react";
import { onWeb } from "@/lib/format";
import { Icon } from "./Icon";

type Order = { product: string; status: string; key: string; next: string; eta: string; updated_at: string; cashback_vnd: number; reason: string };
type Result = { ok: boolean; support?: string; orders?: Order[] };

export function Lookup() {
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [hint, setHint] = useState("Mã gồm 12 ký tự, bot chỉ gửi cho người tạo link.");
  const [orders, setOrders] = useState<Order[]>([]);

  async function run(e: React.FormEvent) {
    e.preventDefault();
    const clean = code.replace(/[^0-9a-z]/gi, "").toUpperCase();
    if (clean.length !== 12) { setHint("Mã chưa đủ 12 ký tự, bạn xem lại nhé."); return; }
    setBusy(true); setOrders([]);
    try {
      const res = await fetch("/api/tra-cuu", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ code: clean }) });
      const data: Result = await res.json().catch(() => ({ ok: false }));
      if (res.status === 429) setHint("Bạn tra nhanh quá, thử lại sau ít phút nhé.");
      else if (data.ok && data.orders?.length) { setOrders(data.orders); setHint(""); }
      else setHint("Không thấy mã này. Bạn kiểm tra lại, hoặc gõ /tracuu trong bot để lấy mã.");
    } catch {
      setHint("Chưa tra được lúc này, bạn thử lại sau nhé.");
    } finally { setBusy(false); }
  }

  return (
    <section className="panel">
      <form className="paste light" onSubmit={run}>
        <label><Icon name="link" size={20} /><span className="sr">Mã tra cứu</span>
          <input value={code} onChange={(e) => setCode(e.target.value)} placeholder="Mã tra cứu, ví dụ ABCD-EFGH-JKMN"
            autoComplete="off" autoCapitalize="characters" maxLength={20} enterKeyHint="search" /></label>
        <button type="submit" disabled={busy}>{busy ? "Đang tra…" : "Xem trạng thái"}</button>
      </form>
      <p className="hint" aria-live="polite">{hint}</p>
      <div aria-live="polite" className="lookup-out">
        {orders.map((o, i) => (
          <article key={i} className="order">
            <b>{o.product}</b>
            <span className={`state ${o.key}`}>{o.status}</span>
            {o.cashback_vnd ? <span>Hoàn dự kiến: <b>{o.cashback_vnd.toLocaleString("vi-VN")}đ</b></span> : null}
            <p>{onWeb(o.next)}{o.eta ? ` ${o.eta}.` : ""}{o.reason ? ` ${o.reason}` : ""}</p>
          </article>
        ))}
      </div>
    </section>
  );
}

"use client";
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { short, vnd } from "@/lib/format";
import type { OutfitSet } from "@/lib/outfit";
import { track } from "@/lib/track";
import { BuyLink } from "./CashbackLink";

export function OutfitList({ id, price, image, start }: { id: string; price: number; image: string; start: OutfitSet[] }) {
  const [sets, setSets] = useState(start);
  const [busy, setBusy] = useState(false);
  const [bad, setBad] = useState(false);
  const turn = useRef(0), box = useRef<HTMLElement>(null);

  useEffect(() => {
    const el = box.current;
    if (!el || !("IntersectionObserver" in window)) return;
    const seen = new IntersectionObserver((hits) => { if (hits.some((h) => h.isIntersecting)) { track("outfit_view", {}); seen.disconnect(); } }, { threshold: 0.2 });
    seen.observe(el);
    return () => seen.disconnect();
  }, []);

  async function change() {
    setBusy(true); setBad(false);
    track("outfit_change", {});
    try {
      const res = await fetch(`/danh-muc/phoi-do?mon=${id}&lan=${(turn.current % 12) + 1}`);
      const next = res.ok ? ((await res.json()) as { sets: OutfitSet[] }).sets : [];
      if (next.length) { turn.current += 1; setSets(next); } else setBad(true);
    } catch { setBad(true); }
    setBusy(false);
  }

  return (
    <section className="panel outfits" ref={box} aria-labelledby="outfit-h" aria-busy={busy}>
      <div className="outfit-top"><h2 id="outfit-h">Phối với món này</h2>
        <button type="button" className="btn ghost small" onClick={change} disabled={busy}>{busy ? "Đang đổi…" : "Đổi bộ khác"}</button></div>
      {bad ? <p className="hint bad" role="alert">Chưa đổi được, bạn thử lại nhé.</p> : null}
      <ol className="outfit-sets">{sets.map((s, i) => (
        <li key={s.pieces.map((p) => p.id).join("-")} className="outfit">
          <p className="outfit-sum"><b>Bộ {i + 1}</b><span>{price ? "Cả món của bạn" : "Các món này"} ≈ <strong>{vnd(s.total + price)}</strong></span></p>
          <ul>
            {image ? <li className="outfit-mine"><img src={image} alt="" width={120} height={120} loading="lazy" referrerPolicy="no-referrer" />
              <small>Món của bạn</small>{price ? <strong>{vnd(price)}</strong> : null}</li> : null}
            {s.pieces.map((p) => (
            <li key={p.id}>
              <Link href={p.href} prefetch={false} rel="nofollow" onClick={() => track("outfit_pick", { position: i + 1 })}>
                <img src={p.thumb} alt="" width={120} height={120} loading="lazy" referrerPolicy="no-referrer" />
                <small>{p.kind}</small><span className="outfit-name">{p.name}</span></Link>
              <strong>{vnd(p.price)}</strong>
              <BuyLink cash={p.cash} link={p.link} direct={p.direct} item={p} className="btn main small" amount={p.cashback ? `≈${short(p.cashback)}` : ""}>
                {p.cash ? <>Mua có hoàn{p.cashback ? ` ${short(p.cashback)}` : ""}</> : "Mua"}</BuyLink>
            </li>))}</ul>
        </li>))}</ol>
      <p className="fine">Gợi ý theo màu, gu và giá. Màu, size bạn chọn lại khi mua.</p>
    </section>
  );
}

"use client";
import { useEffect, useRef, useState } from "react";
import { track } from "@/lib/track";
import { CashbackLink } from "./CashbackLink";
import { Icon } from "./Icon";
import { PasteButton } from "./PasteButton";

// Ô lấy mã giảm Facebook / Instagram (PLAN-214): link KHÔNG hoàn tiền. Câu chữ như trang Python (ui/app.js).
const NAME = { fb: "Facebook", ig: "Instagram" } as const;
type Kenh = keyof typeof NAME;
const MSG: Record<string, string> = {
  bad_link: "Chưa nhận ra link món Shopee. Trong app Shopee, mở món → Chia sẻ → Sao chép liên kết rồi dán vào ô phía trên.",
  limit: "Bạn lấy mã hơi nhanh, đợi vài phút rồi thử lại nha.", busy: "Đang đông, thử lại sau vài giây nha.",
  full: "Hôm nay web đã hết lượt tạo mã. Tạo link mua có hoàn bên dưới nha, vẫn chọn được mã.",
  off: "Web tạm chưa gắn được mã ở đây. Tạo link mua có hoàn bên dưới nha, vẫn chọn được mã.", fail: "Chưa tạo được link, bạn thử lại nha.",
  cf: "Bạn bấm hơi nhanh nên mạng tạm chặn. Đợi khoảng 1 phút rồi bấm lại, không cần tải lại trang.",
  slow: "Shopee phản hồi chậm quá, bạn bấm lại nha.",
};
const KEEP = "md_lay_ma";
const RESULT_MS = 10 * 60000; // link gắn mã hết hạn nhanh
type Result = { ok: boolean; code?: string; url?: string; voucher?: boolean; bot?: string };

// `item`: link món có sẵn (trang /deal): không cần dán, chỉ bấm Facebook / Instagram.
export function VoucherBox({ offers, item }: { offers: { fb: string; ig: string }; item?: string }) {
  const [link, setLink] = useState(item ?? "");
  const [busy, setBusy] = useState<Kenh | null>(null);
  const [hint, setHint] = useState<{ text: string; bad?: boolean }>({ text: "" });
  const [result, setResult] = useState<(Result & { kenh: Kenh }) | null>(null);
  const hp = useRef<HTMLInputElement>(null);

  // Mở Shopee rồi quay lại (trình duyệt trong app hay tải lại trang) vẫn còn link đã dán và mã vừa lấy.
  useEffect(() => {
    if (item) return;
    try {
      const old = JSON.parse(sessionStorage.getItem(KEEP) || "null") as { link: string; at: number; result: (Result & { kenh: Kenh }) | null } | null;
      if (!old?.link) return;
      setLink(old.link);
      if (old.result && Date.now() - old.at < RESULT_MS) setResult(old.result);
    } catch { /* chế độ riêng tư */ }
  }, [item]);
  const keep = (value: string, r: (Result & { kenh: Kenh }) | null) => {
    if (item) return;
    try { sessionStorage.setItem(KEEP, JSON.stringify({ link: value.slice(0, 2000), at: Date.now(), result: r })); } catch { /* bỏ qua */ }
  };

  async function get(kenh: Kenh) {
    if (busy) return;
    const value = link.trim();
    if (!value) { setHint({ text: "Dán link món Shopee vào ô phía trên trước nha.", bad: true }); return; }
    if (/tiktok/i.test(value) && !/shopee|shp\.ee/i.test(value)) {
      setHint({ text: "Mã Facebook / Instagram chỉ dùng cho món Shopee. Món TikTok thì bấm «Kiểm tra hoàn tiền».", bad: true }); return;
    }
    setBusy(kenh); setResult(null); setHint({ text: `Đang gắn mã ${NAME[kenh]}… thường mất 5–15 giây.` });
    const ctl = new AbortController(), timer = setTimeout(() => ctl.abort(), 40000);
    let data: Result;
    try {
      const r = await fetch("/api/ma-giam", { method: "POST", headers: { "Content-Type": "application/json" }, signal: ctl.signal,
        body: JSON.stringify({ link: value, kenh, hp: hp.current?.value ?? "" }) });
      data = (r.headers.get("content-type") ?? "").includes("application/json") ? await r.json() : { ok: false, code: r.status === 429 || r.status === 403 ? "cf" : "fail" };
    } catch (e) {
      data = { ok: false, code: e instanceof DOMException && e.name === "AbortError" ? "slow" : "fail" };
    }
    clearTimeout(timer); setBusy(null);
    if (data.ok && /^https:\/\//.test(data.url ?? "")) {
      setHint({ text: "" }); setResult({ ...data, kenh }); keep(value, { ...data, kenh });
      // Lấy được mã thật mới tính; link không gắn được mã thì không phải lượt lấy mã.
      if (data.voucher) track("voucher_get", { voucher_id: `kenh-${kenh}`, voucher_type: NAME[kenh], marketplace: "shopee",
        ...(parseInt(offers[kenh]) ? { discount_percent: parseInt(offers[kenh]) } : {}) });
    }
    else { setHint({ text: MSG[data.code ?? "fail"] ?? MSG.fail, bad: true }); if (data.bot && ["full", "off"].includes(data.code ?? "")) setResult({ ...data, ok: false, kenh }); }
  }

  return (
    <section className="panel mg" aria-label="Lấy mã giảm Facebook, Instagram">
      {item ? (
        <div className="mg-item"><h2><Icon name="tag" size={19} />Lấy mã giảm cho món này</h2>
          <p className="fine">Chọn mã, web gắn sẵn vào link món, bạn chỉ việc mở Shopee. Mua bằng mã này <b>không được hoàn tiền</b>.</p></div>
      ) : (<>
        <p className="mg-or"><Icon name="link" size={17} />Dán link món Shopee để lấy mã giảm ngay. Đơn này <b>không hoàn tiền</b>.</p>
        <label className="paste light"><Icon name="link" size={20} /><span className="sr">Link món Shopee để lấy mã giảm</span>
          <input value={link} onChange={(e) => { setLink(e.target.value); keep(e.target.value, null); }} type="url" inputMode="url" placeholder="Dán link món Shopee"
            autoComplete="off" enterKeyHint="go" readOnly={!!busy} /><PasteButton /></label></>
      )}
      <input ref={hp} className="hp" type="text" tabIndex={-1} autoComplete="off" aria-hidden="true" />
      <div className="mg-codes">
        {(Object.keys(NAME) as Kenh[]).map((k) => (
          <button key={k} type="button" className={`mgq ${k}`} disabled={!!busy} aria-busy={busy === k} onClick={() => get(k)}>
            {NAME[k]} <b>{offers[k]}</b>{busy === k ? <i className="spin" aria-hidden="true" /> : null}</button>
        ))}
      </div>
      <p className="fine">Mã giới hạn lượt, có thể hết hoặc món bị lọc.</p>
      <p className={`hint${hint.bad ? " bad" : ""}`} aria-live="polite">{hint.text}</p>
      {result ? (
        <div className={`mg-out${result.ok && !result.voucher ? " warn" : ""}`}>
          {result.ok ? (
            <>
              <h3>{result.voucher ? `Đã gắn mã giảm ${NAME[result.kenh]}` : `Chưa gắn được mã ${NAME[result.kenh]}`}</h3>
              {!result.voucher ? <p>Link vẫn mở đúng món, chỉ chưa có mã. Thử lại sau ít phút nha.</p> : null}
              <div className="mg-act">
                <a className="btn main" href={result.url} data-dest={result.voucher ? "voucher" : "product"} target="_blank" rel="noopener nofollow">Mở Shopee{result.voucher ? ` với mã ${NAME[result.kenh]}` : ""}</a>
                <button type="button" className="btn ghost" onClick={() => navigator.clipboard?.writeText(result.url ?? "").then(
                  () => setHint({ text: "Đã chép link, dán vào trình duyệt hoặc app Shopee nha." }),
                  () => setHint({ text: "Chưa chép được, bấm giữ nút Mở Shopee để chép.", bad: true }))}>Chép link</button>
              </div>
            </>
          ) : null}
          {result.bot ? <CashbackLink className="mg-bot" link={link.trim()}><Icon name="wallet" size={16} />
            {result.ok ? "Link này không hoàn tiền. Muốn được hoàn, bấm đây tạo link mua có hoàn" : "Tạo link mua có hoàn, có cả mã giảm"}</CashbackLink> : null}
        </div>
      ) : null}
      <details className="mg-notes"><summary>Lưu ý khi dùng mã giảm</summary><ul>
        <li>Không thấy mã: món có thể bị lọc hoặc hết lượt. Sàn thêm lượt khoảng 0h, 9h, 15h, 20h mỗi ngày.</li>
        <li>Mã có thể về trễ 30–40 giây. Link hết hạn nhanh, dùng ngay sau khi lấy.</li>
        <li>Món đã có trong giỏ: xoá đi rồi mở lại bằng link lấy mã.</li>
        <li>Muốn được hoàn tiền: bấm «Mua có hoàn» trên thẻ món.</li></ul></details>
    </section>
  );
}

"use client";
// PLAN-242: tờ «Mua có hoàn» dùng chung cho mọi trang. Đã đăng nhập → tạo link riêng của khách ngay tại chỗ;
// chưa đăng nhập → nút Google / Telegram, xong thì tự tạo tiếp link món đang chọn. Lõi vẫn là bot (PLAN-235).
import { useEffect, useRef, useState } from "react";
import { marketIn, readTag, track, type BuyTag } from "@/lib/track";
import { Icon } from "./Icon";
import { LoginButtons, type LoginConfig } from "./LoginButtons";
import { Sheet } from "./Sheet";
import { ReplyCard, useBot } from "./WalletBot";

function Maker({ link, direct, amount, tag, login }: { link: string; direct: string; amount: string; tag: BuyTag | null; login: LoginConfig }) {
  const [need, setNeed] = useState(false);
  const bot = useBot(() => setNeed(true), tag);
  const started = useRef(false);
  const make = () => { setNeed(false); bot.act({ text: link }); };
  useEffect(() => { if (!started.current) { started.current = true; make(); } });

  const skip = direct ? <a className="btn big choice cb-skip" href={direct} target="_blank" rel="nofollow sponsored noopener"
    data-item={tag ? JSON.stringify({ ...tag, cta_type: "direct_skip" }) : undefined}>Mua luôn, không nhận hoàn tiền</a> : null;
  if (need) return (
    <div className="cb-login">
      <div className="cb-hello"><span className="cb-ic"><Icon name="wallet" size={24} /></span>
        <b>{amount ? <>Đăng nhập để nhận lại <em>{amount}</em></> : "Đăng nhập để nhận tiền hoàn"}</b>
        <span>Chỉ cần một lần. Xong là link mua hiện ngay tại đây.</span></div>
      <LoginButtons {...login} next={`/vi?link=${encodeURIComponent(link)}`} onDone={make} />
      {skip}
    </div>
  );
  const buttons = bot.reply?.buttons.flat() ?? [];
  const usable = buttons.some((b) => b.url || b.data?.startsWith("u:ch:"));
  return (<>
    {bot.reply ? <ReplyCard reply={bot.reply} tag={tag} busy={bot.busy} onPick={(data) => bot.act({ data })} /> : null}
    {bot.busy ? <div className="sheet-loading"><i className="spin" aria-hidden="true" />{bot.reply ? "Đang làm…" : "Đang tạo link mua có hoàn…"}</div> : null}
    {bot.toast ? <p className="maker-toast" role="status">{bot.toast}</p> : null}
    {!bot.busy && !usable ? <button type="button" className="btn ghost big" onClick={make}>Thử tạo link lại</button> : null}
    {usable ? <p className="check-warn" role="note"><Icon name="shield" size={20} />
      <span>Món đã có trong giỏ thì <b>xoá đi</b>, mở link ở đây rồi mới thêm lại. Tiền hoàn về sau khi đơn hoàn thành, thường 3–7 ngày, có đơn lâu hơn.</span></p> : null}
    {!bot.busy ? skip : null}
  </>);
}

export function CashbackSheet(login: LoginConfig) {
  // `item` giữ nguyên lúc đang đóng để tờ trượt xuống còn nội dung.
  const [item, setItem] = useState<{ link: string; direct: string; amount: string; tag: BuyTag | null; n: number } | null>(null);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    const click = (e: MouseEvent) => {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      const a = (e.target as Element | null)?.closest?.("a[data-cashback]");
      const link = a?.getAttribute("data-cashback");
      if (!link) return;
      e.preventDefault();
      const tag = readTag(a?.getAttribute("data-item"));
      track("cashback_open", { marketplace: marketIn(link) || "unknown", ...tag });
      setItem((o) => ({ link, direct: a?.getAttribute("data-direct") ?? "", amount: a?.getAttribute("data-amount") ?? "", tag, n: (o?.n ?? 0) + 1 }));
      setOpen(true);
    };
    document.addEventListener("click", click);
    return () => document.removeEventListener("click", click);
  }, []);

  return (
    <Sheet open={open && !!item} onClose={() => setOpen(false)} title="Mua có hoàn" className="wallet-sheet"
      onFail={() => { if (item) location.href = `/vi?link=${encodeURIComponent(item.link)}`; }}>
      {item ? <div aria-live="polite" className="sheet-body"><Maker key={item.n} link={item.link} direct={item.direct} amount={item.amount} tag={item.tag} login={login} /></div> : null}
    </Sheet>
  );
}

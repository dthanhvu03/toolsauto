"use client";
// PLAN-242: tờ «Mua có hoàn» dùng chung cho mọi trang. Đã đăng nhập → tạo link riêng của khách ngay tại chỗ;
// chưa đăng nhập → nút Google / Telegram, xong thì tự tạo tiếp link món đang chọn. Lõi vẫn là bot (PLAN-235).
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { marketIn, track } from "@/lib/track";
import { Icon } from "./Icon";
import { LoginButtons, type LoginConfig } from "./LoginButtons";
import { ReplyCard, useBot } from "./WalletBot";

function Maker({ link, direct, amount, login }: { link: string; direct: string; amount: string; login: LoginConfig }) {
  const [need, setNeed] = useState(false);
  const bot = useBot(() => setNeed(true));
  const started = useRef(false);
  const make = () => { setNeed(false); bot.act({ text: link }); };
  useEffect(() => { if (!started.current) { started.current = true; make(); } });

  const skip = direct ? <a className="cb-skip" href={direct} target="_blank" rel="nofollow sponsored noopener">Mua luôn, không nhận hoàn tiền</a> : null;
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
    {bot.reply ? <ReplyCard reply={bot.reply} busy={bot.busy} onPick={(data) => bot.act({ data })} /> : null}
    {bot.busy ? <div className="sheet-loading"><i className="spin" aria-hidden="true" />{bot.reply ? "Đang làm…" : "Đang tạo link mua có hoàn…"}</div> : null}
    {bot.toast ? <p className="maker-toast" role="status">{bot.toast}</p> : null}
    {!bot.busy && !usable ? <button type="button" className="btn ghost big" onClick={make}>Thử tạo link lại</button> : null}
    {!bot.busy && !usable ? skip : null}
    {usable ? <p className="check-warn" role="note"><Icon name="shield" size={20} />
      <span>Món đã có trong giỏ thì <b>xoá đi</b>, mở link ở đây rồi mới thêm lại. Tiền hoàn về sau khi đơn hoàn thành, thường vài tuần, có đơn lâu hơn.</span></p> : null}
  </>);
}

export function CashbackSheet(login: LoginConfig) {
  const [open, setOpen] = useState<{ link: string; direct: string; amount: string; n: number } | null>(null);

  useEffect(() => {
    const click = (e: MouseEvent) => {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      const a = (e.target as Element | null)?.closest?.("a[data-cashback]");
      const link = a?.getAttribute("data-cashback");
      if (!link) return;
      e.preventDefault();
      track("cashback_open", { marketplace: marketIn(link) || "unknown" });
      setOpen((o) => ({ link, direct: a?.getAttribute("data-direct") ?? "", amount: a?.getAttribute("data-amount") ?? "", n: (o?.n ?? 0) + 1 }));
    };
    document.addEventListener("click", click);
    return () => document.removeEventListener("click", click);
  }, []);

  useEffect(() => {
    if (!open) return;
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(null); };
    document.body.classList.add("sheet-open");
    addEventListener("keydown", esc);
    return () => { document.body.classList.remove("sheet-open"); removeEventListener("keydown", esc); };
  }, [open]);

  if (!open) return null;
  return createPortal(
    <div className="sheet-wrap" onClick={() => setOpen(null)}>
      <div className="sheet wallet-sheet" role="dialog" aria-modal="true" aria-label="Mua có hoàn" onClick={(e) => e.stopPropagation()}>
        <div className="sheet-grip" aria-hidden="true" />
        <div className="sheet-head"><b>Mua có hoàn</b>
          <button type="button" onClick={() => setOpen(null)} aria-label="Đóng"><Icon name="close" size={20} /></button></div>
        <div aria-live="polite" className="sheet-body"><Maker key={open.n} link={open.link} direct={open.direct} amount={open.amount} login={login} /></div>
      </div>
    </div>, document.body,
  );
}

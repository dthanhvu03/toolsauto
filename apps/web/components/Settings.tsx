"use client";
// Tờ «Cài đặt»: nơi duy nhất chỉnh thông báo, gu, cài app, tài khoản. Mở bằng nút bất kỳ có data-settings (menu Thêm, ví, chân trang).
import { Switch } from "@ark-ui/react/switch";
import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import { guBySlug } from "@/lib/gu-list";
import { denied, sample, unseen } from "@/lib/push";
import { EVENT, current as voucherNow, turnOff as voucherOff, turnOn as voucherOn, type PushState } from "@/lib/voucherPush";
import { current as walletNow, turnOff as walletOff, turnOn as walletOn } from "@/lib/walletPush";
import { Icon } from "./Icon";
import { InstallItem } from "./Install";
import { LogoutButton } from "./LogoutButton";
import { SITE_NAME } from "@/lib/site";

type Info = { channel: "" | "telegram" | "zalo" | "web_google"; walletKey: string; voucherKey: string };
const CHANNEL = { telegram: "Telegram", zalo: "Zalo", web_google: "Google" } as const;

function Row({ icon, title, note, children }: { icon: string; title: string; note: ReactNode; children?: ReactNode }) {
  return <li className="set-row"><span className="sheet-ic"><Icon name={icon} size={20} /></span><div><b>{title}</b><small>{note}</small></div>{children}</li>;
}

const why = (s: PushState, plain: string) => s === "denied" ? denied()
  : s === "ios-install" ? "iPhone cần cài app trước, rồi mở app để bật." : s === "unsupported" ? "Trình duyệt này không nhận được thông báo." : plain;

function Toggle({ state, label, onChange }: { state: PushState; label: string; onChange: (on: boolean) => void }) {
  if (state === "denied" || state === "ios-install" || state === "unsupported") return null;
  return (
    <Switch.Root className="set-switch" checked={state === "on"} disabled={state === "busy" || state === "loading"} onCheckedChange={(d) => onChange(d.checked)}>
      <Switch.Control><Switch.Thumb /></Switch.Control><Switch.HiddenInput aria-label={label} />
    </Switch.Root>
  );
}

export default function Settings({ onLeave }: { onLeave: () => void }) {
  const [info, setInfo] = useState<Info | null>(null);
  const [failed, setFailed] = useState(false);
  const [code, setCode] = useState<PushState>("loading");
  const [wallet, setWallet] = useState<PushState>("loading");
  const [codeNote, setCodeNote] = useState("");
  const [walletNote, setWalletNote] = useState("");
  const [tried, setTried] = useState(false);
  const [gus, setGus] = useState<string[]>([]);

  useEffect(() => {
    fetch("/danh-muc/cai-dat", { credentials: "same-origin", cache: "no-store" }).then((r) => (r.ok ? r.json() : Promise.reject())).then(setInfo, () => setFailed(true));
    voucherNow().catch((): PushState => "unsupported").then((v) => { setCode(v); return walletNow(v); }).then(setWallet, () => setWallet("unsupported"));
    try { setGus((localStorage.getItem("md_gu") ?? "").split(",").filter(guBySlug)); } catch { /* chế độ riêng tư */ }
    const sync = (e: Event) => setCode((e as CustomEvent<PushState>).detail);
    addEventListener(EVENT, sync);
    return () => removeEventListener(EVENT, sync);
  }, []);

  if (failed) return <p className="hint bad" role="alert">Chưa tải được cài đặt. Bạn đóng lại rồi mở lần nữa nhé.</p>;
  if (!info) return <div className="sheet-loading"><i className="spin" aria-hidden="true" />Đang mở…</div>;
  const setCodes = async (on: boolean) => { setCode("busy"); setCodeNote(""); const s = on ? await voucherOn(info.voucherKey, setCodeNote) : await voucherOff(); setCode(s); if (on && s === "on") setTried(true); };
  const setMoney = async (on: boolean) => { setWallet("busy"); setWalletNote(""); const s = on ? await walletOn(info.walletKey, setWalletNote) : await walletOff(); setWallet(s); if (on && s === "on") setTried(true); };
  return (
    <div className="set">
      <h3>Thông báo</h3>
      <ul>
        {info.voucherKey ? <Row icon="tag" title="Báo mã giảm giá mới" note={codeNote || why(code, "Có mã là máy báo ngay, không cần đăng nhập.")}>
          <Toggle state={code} label="Báo mã giảm giá mới" onChange={setCodes} /></Row> : null}
        {info.walletKey ? <Row icon="wallet" title="Báo đơn và tiền hoàn" note={walletNote || why(wallet, "Khi đơn được ghi nhận, tiền vào ví, rút xong.")}>
          <Toggle state={wallet} label="Báo đơn và tiền hoàn" onChange={setMoney} /></Row>
          : info.channel === "telegram" || info.channel === "zalo" ? <Row icon="wallet" title="Báo đơn và tiền hoàn" note={`Bot ${CHANNEL[info.channel]} đang nhắn cho bạn.`} />
          : info.channel ? null : <Row icon="wallet" title="Báo đơn và tiền hoàn" note="Đăng nhập Google để nhận trên máy này." />}
      </ul>
      {code === "on" || wallet === "on" ? <p className="set-try" role="status">{tried ? <>Vừa gửi một thông báo thử. {unseen()} </> : null}
        <button type="button" onClick={() => { setTried(true); void sample("Thông báo thử", `Máy này nhận được thông báo của ${SITE_NAME}.`, "/ma-giam-gia"); }}>{tried ? "Gửi lại" : "Gửi thông báo thử"}</button></p> : null}
      <h3>Cá nhân</h3>
      <ul>
        <Row icon="star" title="Gu của bạn" note={gus.length ? gus.map((g) => guBySlug(g)!.label).join(", ") : "Chưa chọn. Chọn để web gợi ý món hợp gu."}>
          <Link className="btn ghost small" href="/danh-muc/gu" onClick={onLeave}>{gus.length ? "Đổi" : "Chọn"}</Link></Row>
        <Row icon="shield" title="Tài khoản" note={info.channel ? `Đang đăng nhập bằng ${CHANNEL[info.channel]}.` : "Chưa đăng nhập."}>
          {info.channel ? <LogoutButton /> : <Link className="btn main small" href="/vi" prefetch={false} onClick={onLeave}>Đăng nhập</Link>}</Row>
      </ul>
      <InstallItem />
    </div>
  );
}

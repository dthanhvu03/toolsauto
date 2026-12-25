"use client";
// Rút tiền: xem lại số tiền và tài khoản → xác nhận. Mỗi lần mở trang có một khoá riêng nên bấm đúp hay mạng gửi lại
// cũng chỉ tạo một yêu cầu (máy chủ trả lại yêu cầu cũ khi trùng khoá).
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { vnd } from "@/lib/format";
import { explain, send } from "@/lib/wallet-send";
import { WITHDRAW_WHY } from "@/lib/wallet-text";

type Props = { amount: number; withdrawable: number; bank: { name: string; tail: string; owner: string } };

const newKey = () => Array.from(crypto.getRandomValues(new Uint8Array(12)), (b) => b.toString(16).padStart(2, "0")).join("");

export function WithdrawForm({ amount, withdrawable, bank }: Props) {
  const router = useRouter();
  const key = useRef("");
  const [step, setStep] = useState<"view" | "sure" | "busy">("view");
  const [note, setNote] = useState("");

  async function go() {
    if (step === "busy") return;
    setStep("busy"); setNote("");
    key.current ||= newKey();
    const res = await send("rut-tien", { key: key.current, amount });
    if (res.ok) { router.refresh(); return; } // trang tải lại hiện yêu cầu vừa tạo
    setNote(explain(res.error, WITHDRAW_WHY)); setStep("view");
    // Máy chủ đã trả lời từ chối thì lần sau là lượt mới; mất mạng thì giữ khoá vì yêu cầu có thể đã tạo.
    if (res.error !== "network" && res.error !== "server") { key.current = ""; router.refresh(); }
  }

  return (
    <div className="wd">
      <dl className="wd-rows">
        <div><dt>Số tiền rút</dt><dd>{vnd(amount)}</dd></div>
        <div><dt>Về tài khoản</dt><dd>{bank.name} ••••{bank.tail}</dd></div>
        <div><dt>Chủ tài khoản</dt><dd>{bank.owner}</dd></div>
      </dl>
      {withdrawable > amount ? <p className="fine">Theo hạn mức, lần này rút được {vnd(amount)}. Còn {vnd(withdrawable - amount)} rút lần sau.</p> : null}
      {step === "view" ? <button type="button" className="btn main big" onClick={() => setStep("sure")}>Rút {vnd(amount)}</button> : (
        <div className="wd-sure" role="group" aria-label="Xác nhận rút tiền">
          <p>Tên và số tài khoản đã đúng chưa? Gửi rồi thì shop chuyển về đúng tài khoản này.</p>
          <div><button type="button" className="btn ghost" disabled={step === "busy"} onClick={() => setStep("view")}>Xem lại</button>
            <button type="button" className="btn main" disabled={step === "busy"} onClick={go}>{step === "busy" ? <><i className="spin" aria-hidden="true" />Đang gửi…</> : "Xác nhận rút"}</button></div>
        </div>
      )}
      {note ? <p className="form-note bad" role="alert">{note}</p> : null}
    </div>
  );
}

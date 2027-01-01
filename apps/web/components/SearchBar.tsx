"use client";
// Ô duy nhất của web: gõ tên món → tìm; dán link → kiểm tra hoàn tiền. Có gợi ý khi gõ (SearchSuggest, tải lúc trang rảnh);
// chưa tải xong hay không có JavaScript thì vẫn là form thường: /tim-kiem tự chuyển link sang /kiem-tra.
import NextForm from "next/form";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type ComponentType, type InputHTMLAttributes } from "react";
import { isLink } from "@/lib/link";
import { Icon } from "./Icon";
import { PasteButton } from "./PasteButton";
import { SubmitPending } from "./SubmitPending";

export type FieldProps = { text: string; onText: (s: string) => void; input: InputHTMLAttributes<HTMLInputElement> };

export function SearchBar({ q = "", focus = false, light = false, id = "tim-mon" }: { q?: string; focus?: boolean; light?: boolean; id?: string }) {
  const [text, setText] = useState(q);
  const [Rich, setRich] = useState<ComponentType<FieldProps> | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const back = useRef(false); // còn nợ khách việc đặt con trỏ vào ô
  const router = useRouter();
  const link = isLink(text);

  // Chỉ máy tính tự đặt con trỏ: trên điện thoại ô được chọn là menu đáy bị ẩn (globals.css), khách tưởng mất menu.
  useEffect(() => { if (focus && matchMedia("(min-width:761px)").matches) box.current?.querySelector("input")?.focus(); }, [focus]);
  // Sau khi đổi sang ô có gợi ý: đặt lại con trỏ nếu trước đó đang ở trong ô.
  useEffect(() => { if (back.current) { back.current = false; box.current?.querySelector("input")?.focus(); } }, [Rich]);

  useEffect(() => {
    let live = true, ready: ComponentType<FieldProps> | null = null;
    // Đổi ô lúc khách đang gõ sẽ làm bàn phím điện thoại thụt xuống: chờ khách rời ô.
    // Trang tìm kiếm tự đặt con trỏ sẵn: khách chưa gõ gì thì đổi luôn rồi đặt lại con trỏ.
    const swap = () => {
      if (!live || !ready) return;
      const field = box.current?.querySelector("input"), here = document.activeElement === field;
      if (here && !(focus && !field?.value)) return;
      const next = ready;
      ready = null; // gỡ ô cũ cũng phát «focusout»: chỉ đổi một lần
      back.current = here;
      setRich(() => next);
    };
    const load = () => { import("./SearchSuggest").then((m) => { ready = m.default; swap(); }, () => undefined); };
    const el = box.current;
    const left = () => setTimeout(swap, 0);
    el?.addEventListener("focusout", left);
    const idle = "requestIdleCallback" in window ? requestIdleCallback(load, { timeout: 2500 }) : (setTimeout(load, 800) as unknown as number);
    return () => { live = false; el?.removeEventListener("focusout", left); if ("cancelIdleCallback" in window) cancelIdleCallback(idle); else clearTimeout(idle); };
  }, [focus]);

  const input: InputHTMLAttributes<HTMLInputElement> = { name: "q", type: "text", placeholder: "Tìm món hoặc dán link", "aria-label": "Tìm món hoặc dán link sản phẩm",
    autoComplete: "off", autoCorrect: "off", spellCheck: false, enterKeyHint: "search", maxLength: 2000, required: true };
  return (
    <NextForm id={id} className={`paste one-box${light ? " light" : ""}`} action="/tim-kiem" role="search"
      onSubmit={(e) => { if (link) { e.preventDefault(); router.push(`/kiem-tra?link=${encodeURIComponent(text.trim())}`); } }}>
      <div className="one-field" ref={box}><Icon name={link ? "link" : "search"} size={20} />
        {Rich ? <Rich text={text} onText={setText} input={input} /> : <input {...input} value={text} onChange={(e) => setText(e.target.value)} />}
        {text ? <button type="button" className="one-clear" aria-label="Xoá" onClick={() => { setText(""); box.current?.querySelector("input")?.focus(); }}><Icon name="close" size={16} /></button> : <PasteButton submit />}
      </div>
      <SubmitPending label={link ? "Kiểm tra hoàn tiền" : "Tìm món"} busy={link ? "Đang kiểm tra…" : "Đang tìm…"} note={link ? "Đang lấy giá và tiền hoàn, thường vài giây…" : "Đang tìm món…"} />
    </NextForm>
  );
}

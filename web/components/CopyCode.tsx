"use client";
import { useState } from "react";

export function CopyCode({ code }: { code: string }) {
  const [done, setDone] = useState(false);
  return (
    <button type="button" className="copy" aria-label={`Chép mã ${code}`}
      onClick={() => navigator.clipboard?.writeText(code).then(() => { setDone(true); setTimeout(() => setDone(false), 1800); })}>
      <span>{code}</span><b aria-live="polite">{done ? "Đã chép" : "Chép mã"}</b>
    </button>
  );
}

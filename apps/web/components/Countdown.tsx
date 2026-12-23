"use client";
import { useEffect, useState } from "react";

const pad = (n: number) => String(n).padStart(2, "0");

/** Đếm ngược tới `until` (epoch giây). Máy chủ in sẵn số lúc dựng; máy khách đếm tiếp. */
export function Countdown({ until, initial }: { until: number; initial: number }) {
  const [now, setNow] = useState(initial);
  useEffect(() => {
    setNow(Date.now() / 1000);
    const id = setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => clearInterval(id);
  }, []);
  const left = Math.max(0, Math.floor(until - now));
  const h = Math.floor(left / 3600), m = Math.floor((left % 3600) / 60), s = left % 60;
  return <span className="clock" role="timer">{h > 47 ? `${Math.floor(h / 24)} ngày` : <><b>{pad(h)}</b>:<b>{pad(m)}</b>:<b>{pad(s)}</b></>}</span>;
}

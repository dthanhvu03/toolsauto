import { useEffect, useRef, useState } from "react";
import { useLocation } from "react-router-dom";

const SCRIPT = /\/static\/console\/assets\/index-[\w-]+\.js/;
const EVERY = 60_000;

/** Tab mở lâu (nhất là trên điện thoại) chạy mãi bản cũ. Hỏi máy chủ khi quay lại tab hoặc sang màn khác:
 *  có bản mới thì trả true để hiện nút tải lại; anh sang màn khác thì tự tải lại, vì lúc đó không còn chữ đang gõ dở. */
export function useNewBuild(): boolean {
  const { pathname } = useLocation();
  const [stale, setStale] = useState(false);
  const last = useRef(0);
  const at = useRef(pathname);

  useEffect(() => {
    const mine = document.querySelector<HTMLScriptElement>('script[src*="/static/console/assets/index-"]')?.src.match(SCRIPT)?.[0];
    const check = async () => {
      if (!mine || document.visibilityState !== "visible" || Date.now() - last.current < EVERY) return;
      last.current = Date.now();
      try {
        const page = await fetch("/console", { credentials: "same-origin", cache: "no-store" });
        const now = page.ok ? (await page.text()).match(SCRIPT)?.[0] : undefined;
        if (now && now !== mine) setStale(true);
      } catch {
        /* mất mạng: lần sau hỏi lại */
      }
    };
    void check();
    document.addEventListener("visibilitychange", check);
    return () => document.removeEventListener("visibilitychange", check);
  }, [pathname]);

  useEffect(() => {
    if (stale && at.current !== pathname) window.location.reload();
    at.current = pathname;
  }, [stale, pathname]);

  return stale;
}

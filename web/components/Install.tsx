"use client";
// PLAN-236: cài web như app. Đăng ký service worker (chỉ đệm file tĩnh, xem public/sw.js), giữ sự kiện cài của
// Android Chrome, hướng dẫn iPhone (Chia sẻ → Thêm vào MH chính), nhắc mở trình duyệt khi khách đang trong Zalo /
// Facebook (trình duyệt trong app không cài được). Thẻ gợi ý chỉ hiện từ trang thứ 2, tắt thì im 30 ngày.
import { useEffect, useState, useSyncExternalStore } from "react";
import { Icon } from "./Icon";

type PromptEvent = Event & { prompt: () => Promise<void>; userChoice: Promise<{ outcome: string }> };

let deferred: PromptEvent | null = null;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((f) => f());
const subscribe = (f: () => void) => { listeners.add(f); return () => { listeners.delete(f); }; };

const HIDE_KEY = "app_cai_an_den";
const HIDE_DAYS = 30;

type Kind = "installed" | "prompt" | "ios" | "inapp" | "none";

function kind(): Kind {
  if (typeof window === "undefined") return "none";
  const nav = navigator as Navigator & { standalone?: boolean };
  if (matchMedia("(display-mode: standalone)").matches || nav.standalone) return "installed";
  if (deferred) return "prompt";
  const ua = navigator.userAgent;
  if (/Zalo|FBAN|FBAV|Instagram|Line\//i.test(ua)) return "inapp";
  if (/iPhone|iPad|iPod/i.test(ua) && /Safari/i.test(ua) && !/CriOS|FxiOS|EdgiOS/i.test(ua)) return "ios";
  return "none";
}

function useKind(): Kind {
  return useSyncExternalStore(subscribe, kind, () => "none");
}

function track(name: string) {
  (window as Window & { gtag?: (...a: unknown[]) => void }).gtag?.("event", name);
}

async function install() {
  if (!deferred) return;
  track("app_install_click");
  await deferred.prompt();
  const { outcome } = await deferred.userChoice;
  if (outcome === "accepted") track("app_installed");
  deferred = null;
  emit();
}

/** Gắn một lần ở layout: đăng ký service worker, bắt sự kiện cài, hiện thẻ gợi ý trên điện thoại. */
export function InstallHint() {
  const k = useKind();
  const [show, setShow] = useState(false);

  useEffect(() => {
    if ("serviceWorker" in navigator && location.protocol === "https:") {
      navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => null);
    }
    const onPrompt = (e: Event) => { e.preventDefault(); deferred = e as PromptEvent; emit(); };
    const onInstalled = () => { deferred = null; track("app_installed"); emit(); };
    addEventListener("beforeinstallprompt", onPrompt);
    addEventListener("appinstalled", onInstalled);
    try {
      const views = Number(sessionStorage.getItem("app_luot") ?? "0") + 1;
      sessionStorage.setItem("app_luot", String(views));
      const until = Number(localStorage.getItem(HIDE_KEY) ?? "0");
      setShow(views >= 2 && Date.now() > until);
    } catch { /* chế độ riêng tư: không nhắc */ }
    return () => { removeEventListener("beforeinstallprompt", onPrompt); removeEventListener("appinstalled", onInstalled); };
  }, []);

  if (!show || (k !== "prompt" && k !== "ios")) return null;
  const hide = () => {
    try { localStorage.setItem(HIDE_KEY, String(Date.now() + HIDE_DAYS * 86400000)); } catch { /* bỏ qua */ }
    setShow(false);
  };
  return (
    <div className="install-card" role="region" aria-label="Cài app">
      <span className="install-logo" aria-hidden="true"><Icon name="bag" size={22} /></span>
      <div className="install-text">
        <b>Cài Chợ Đồ Gia Dụng như app</b>
        <small>{k === "ios" ? <>Bấm <Icon name="share" size={14} /> Chia sẻ rồi «Thêm vào MH chính».</> : "Mở nhanh từ màn hình chính, không cần tải từ kho ứng dụng."}</small>
      </div>
      {k === "prompt" ? <button type="button" className="install-go" onClick={() => install().then(hide)}>Cài</button> : null}
      <button type="button" className="install-x" onClick={hide} aria-label="Để sau"><Icon name="close" size={18} /></button>
    </div>
  );
}

/** Mục trong tờ «Thêm»: luôn có, nói đúng cách cài theo máy đang dùng. */
export function InstallItem() {
  const k = useKind();
  if (k === "installed") return null;
  return (
    <div className="sheet-install">
      {k === "prompt" ? (
        <button type="button" className="btn main big" onClick={() => install()}><Icon name="install" />Cài app vào điện thoại</button>
      ) : k === "ios" ? (
        <p><b>Cài như app:</b> bấm <Icon name="share" size={15} /> <b>Chia sẻ</b> ở thanh dưới Safari, chọn <b>Thêm vào MH chính</b>.</p>
      ) : k === "inapp" ? (
        <p><b>Cài như app:</b> bấm ⋯ ở góc trên, chọn <b>Mở bằng trình duyệt</b> (Chrome / Safari) rồi cài từ đó.</p>
      ) : (
        <p><b>Cài như app:</b> mở menu trình duyệt, chọn <b>Cài đặt ứng dụng</b> hoặc <b>Thêm vào màn hình chính</b>.</p>
      )}
    </div>
  );
}

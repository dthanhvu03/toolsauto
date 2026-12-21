"use client";
// PLAN-236: cài web như app. Đăng ký service worker (chỉ đệm file tĩnh, xem public/sw.js), giữ sự kiện cài của
// Android Chrome, hướng dẫn iPhone có hình (Chia sẻ → Thêm vào MH chính), và khi khách đang trong Zalo / Facebook /
// Threads (trình duyệt trong app không cài được) thì có nút mở thẳng Chrome (Android, intent://) hoặc Safari
// (iOS 17+, x-safari-https://). Thẻ gợi ý hiện từ trang đầu sau vài giây; tắt thì im 30 ngày.
import { useEffect, useState, useSyncExternalStore } from "react";
import { createPortal } from "react-dom";
import { campaign, track } from "@/lib/track";
import { Icon } from "./Icon";

type PromptEvent = Event & { prompt: () => Promise<void>; userChoice: Promise<{ outcome: string }> };

let deferred: PromptEvent | null = null;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((f) => f());
const subscribe = (f: () => void) => { listeners.add(f); return () => { listeners.delete(f); }; };

const HIDE_KEY = "app_cai_an_den";
const HIDE_DAYS = 30;
const SHOW_AFTER_MS = 3500; // để khách nhìn trang trước, rồi mới nhắc
const SHOW_AFTER_CODES_MS = 45000; // trang mã: để khách lưu mã xong đã, thẻ này che nút (PLAN-244)
const FROM_INAPP = "cai"; // ?cai=1: vừa mở từ Zalo / Facebook sang trình duyệt để cài → nhắc ngay

type Kind = "installed" | "prompt" | "ios" | "inapp" | "none";

const isIOS = (ua: string) => /iPhone|iPad|iPod/i.test(ua) || (/Macintosh/i.test(ua) && navigator.maxTouchPoints > 1);
export const isInApp = (ua: string) => /Zalo|FBAN|FBAV|FB_IAB|Instagram|Barcelona|Line\/|musical_ly|BytedanceWebview|; wv\)/i.test(ua);

function kind(): Kind {
  if (typeof window === "undefined") return "none";
  const nav = navigator as Navigator & { standalone?: boolean };
  if (matchMedia("(display-mode: standalone)").matches || nav.standalone) return "installed";
  if (deferred) return "prompt";
  const ua = navigator.userAgent;
  if (isInApp(ua)) return "inapp";
  if (isIOS(ua)) return "ios"; // Safari, và Chrome iOS 16.4+ cũng thêm được vào MH chính qua Chia sẻ
  return "none";
}

function useKind(): Kind {
  return useSyncExternalStore(subscribe, kind, () => "none");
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

/** Đường dẫn trang hiện tại, thêm ?cai=1 để sang trình duyệt là nhắc cài ngay. */
function hereForInstall(): URL {
  const url = new URL(location.href);
  url.searchParams.set(FROM_INAPP, "1");
  return url;
}

/** Mở trang này bằng Chrome (Android) / Safari (iOS) từ trình duyệt trong app. App chặn thì không có gì xảy ra:
 * khách vẫn thấy hướng dẫn «⋯ → Mở bằng trình duyệt» bên dưới nút. */
function openInBrowser() {
  track("app_open_browser_click", { os: isIOS(navigator.userAgent) ? "ios" : "android" });
  leaveApp(hereForInstall());
}

/** Từ trình duyệt trong Zalo / Facebook sang Safari / Chrome, tới đúng địa chỉ `url` (cài app, đăng nhập). */
export function leaveApp(url: URL) {
  // Sang trình duyệt khác là phiên mới: mang theo nguồn khách (UTM) để GA không mất dấu.
  for (const [k, v] of Object.entries(campaign())) if (!url.searchParams.has(k)) url.searchParams.set(k, v);
  if (isIOS(navigator.userAgent)) {
    location.href = `x-safari-${url.href}`;
  } else {
    const fallback = encodeURIComponent(url.href);
    location.href = `intent://${url.host}${url.pathname}${url.search}#Intent;scheme=https;package=com.android.chrome;S.browser_fallback_url=${fallback};end`;
  }
}

/** Hướng dẫn có hình cho iPhone: mũi tên nhấp nháy chỉ vào nút Chia sẻ, 3 bước. */
function IosGuide({ onClose }: { onClose: () => void }) {
  const ua = navigator.userAgent;
  // Safari iPhone: nút Chia sẻ ở thanh dưới; iPad và Chrome iOS: ở góc trên bên phải.
  const top = /iPad|Macintosh/i.test(ua) || /CriOS|EdgiOS|FxiOS/i.test(ua);
  useEffect(() => { track("app_ios_guide_open"); }, []);
  return createPortal(
    <div className="ios-guide" role="dialog" aria-modal="true" aria-label="Cách cài app trên iPhone" onClick={onClose}>
      <div className={`ios-arrow ${top ? "top" : "bottom"}`} aria-hidden="true">
        <span>Nút Chia sẻ {top ? "ở trên" : "ở dưới"}</span><Icon name="back" size={40} /></div>
      <div className="ios-card" onClick={(e) => e.stopPropagation()}>
        <div className="sheet-head"><b>Cài app trên iPhone</b>
          <button type="button" onClick={onClose} aria-label="Đóng"><Icon name="close" size={20} /></button></div>
        <ol className="ios-steps">
          <li><span className="ios-key"><Icon name="share" size={20} /></span>
            <div><b>Bấm nút Chia sẻ</b><small>{top ? "Ở góc trên bên phải (mũi tên đang chỉ)." : "Ở thanh dưới cùng của Safari (mũi tên đang chỉ). Không thấy thì bấm ⋯ trước."}</small></div></li>
          <li><span className="ios-key"><svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round"><rect x="3" y="3" width="18" height="18" rx="4" /><path d="M12 8v8M8 12h8" /></svg></span>
            <div><b>Chọn «Thêm vào MH chính»</b><small>Kéo danh sách lên một chút nếu chưa thấy.</small></div></li>
          <li><span className="ios-key ok">Thêm</span>
            <div><b>Bấm «Thêm» ở góc phải</b><small>Icon túi xanh hiện trên màn hình chính, mở như app.</small></div></li>
        </ol>
        <button type="button" className="btn main big" onClick={onClose}>Đã hiểu</button>
      </div>
    </div>,
    document.body,
  );
}

/** Nút / chữ theo máy: Android cài, iPhone mở hướng dẫn có hình, trong app thì mở trình duyệt. */
function Actions({ k, compact }: { k: Kind; compact?: boolean }) {
  const [guide, setGuide] = useState(false);
  if (k === "prompt") return <button type="button" className={compact ? "install-go" : "btn main big"} onClick={() => install()}>
    {compact ? "Cài" : <><Icon name="install" />Cài app vào điện thoại</>}</button>;
  if (k === "ios") return (
    <>
      <button type="button" className={compact ? "install-go" : "btn main big"} onClick={() => setGuide(true)}>
        {compact ? "Cách cài" : <><Icon name="share" />Xem cách cài (2 bước)</>}</button>
      {guide ? <IosGuide onClose={() => setGuide(false)} /> : null}
    </>
  );
  if (k === "inapp") return <button type="button" className={compact ? "install-go" : "btn main big"} onClick={openInBrowser}>
    {compact ? "Mở" : <><Icon name="link" />Mở bằng {isIOS(navigator.userAgent) ? "Safari" : "Chrome"} để cài</>}</button>;
  return null;
}

function blurb(k: Kind): string {
  if (k === "inapp") return `Bạn đang xem trong app khác. Mở bằng ${isIOS(navigator.userAgent) ? "Safari" : "Chrome"} để cài.`;
  if (k === "ios") return "Mở nhanh từ màn hình chính.";
  return "Mở nhanh từ màn hình chính, không cần CH Play.";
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
    let timer: ReturnType<typeof setTimeout> | undefined;
    try {
      const fromInApp = new URLSearchParams(location.search).has(FROM_INAPP);
      const until = Number(localStorage.getItem(HIDE_KEY) ?? "0");
      if (fromInApp || Date.now() > until) timer = setTimeout(() => setShow(true), fromInApp ? 300 : location.pathname === "/ma-giam-gia" ? SHOW_AFTER_CODES_MS : SHOW_AFTER_MS);
    } catch { /* chế độ riêng tư: không nhắc */ }
    return () => {
      removeEventListener("beforeinstallprompt", onPrompt); removeEventListener("appinstalled", onInstalled);
      if (timer) clearTimeout(timer);
    };
  }, []);

  if (!show || (k !== "prompt" && k !== "ios" && k !== "inapp")) return null;
  const hide = () => {
    try { localStorage.setItem(HIDE_KEY, String(Date.now() + HIDE_DAYS * 86400000)); } catch { /* bỏ qua */ }
    setShow(false);
  };
  return (
    <div className="install-card" role="region" aria-label="Cài app">
      <span className="install-logo" aria-hidden="true"><Icon name="bag" size={22} /></span>
      <div className="install-text">
        <b>Cài app Mộc Deal</b>
        <small>{blurb(k)}</small>
      </div>
      <Actions k={k} compact />
      <button type="button" className="install-x" onClick={hide} aria-label="Để sau"><Icon name="close" size={18} /></button>
    </div>
  );
}

/** Mục trong tờ «Thêm» và khung trên trang Ví: nói đúng cách cài theo máy đang dùng. */
export function InstallItem({ panel }: { panel?: boolean }) {
  const k = useKind();
  if (k === "installed" || (panel && k === "none")) return null;
  const body = (
    <>
      {panel ? <h2>Cài app để mở ví nhanh</h2> : null}
      {k === "none" ? (
        <p><b>Cài như app:</b> mở menu trình duyệt, chọn <b>Cài đặt ứng dụng</b> hoặc <b>Thêm vào màn hình chính</b>.</p>
      ) : <p className="fine">{blurb(k)}</p>}
      <Actions k={k} />
      {k === "inapp" ? <p className="fine">Không mở được? Bấm <b>⋯</b> ở góc trên, chọn <b>Mở bằng trình duyệt</b>.</p> : null}
    </>
  );
  return panel ? <section className="panel install-panel">{body}</section> : <div className="sheet-install">{body}</div>;
}

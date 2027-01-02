// PLAN-236: service worker tối giản để cài như app.
// - File tĩnh có mã băm (/_next/static/, /pwa/): đệm lâu, lấy từ đệm trước.
// - Trang HTML, /api/: luôn lấy mạng (giá, ví, đơn phải mới); mất mạng mới hiện /pwa/offline.html.
// Gỡ khẩn cấp: thay nội dung file này bằng `self.registration.unregister()`.
const STATIC = "cdgd-static-v3"; // v3: trang offline tự mở lại khi có mạng (PLAN-287)
const KEEP = 150; // mỗi lần web cập nhật là một loạt file mới: bỏ bớt file cũ nhất, khỏi đầy máy khách
const OFFLINE = "/pwa/offline.html";

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(STATIC).then((c) => c.addAll([OFFLINE, "/pwa/icon-192.png"])).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== STATIC).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

/** Giữ KEEP file mới nhất (cache.keys theo thứ tự thêm vào); không đụng /pwa/ (trang mất mạng, icon). */
const trim = (c) => c.keys().then((keys) => {
  const old = keys.filter((k) => !new URL(k.url).pathname.startsWith("/pwa/"));
  return Promise.all(old.slice(0, Math.max(0, old.length - KEEP)).map((k) => c.delete(k)));
});

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== location.origin) return;
  if (url.pathname.startsWith("/_next/static/") || url.pathname.startsWith("/pwa/")) {
    e.respondWith(caches.match(req).then((hit) => hit || fetch(req).then((res) => {
      if (res.ok) { const copy = res.clone(); e.waitUntil(caches.open(STATIC).then((c) => c.put(req, copy).then(() => trim(c)))); }
      return res;
    })));
    return;
  }
  if (req.mode === "navigate") {
    e.respondWith(fetch(req).catch(() => caches.match(OFFLINE)));
  }
});

// PLAN-237: thông báo đẩy (ví web, khách Google). Nội dung {title, body, url, tag, at?, icon?, image?, go?}; bấm mở / chuyển tới trang đó.
// `go` {title, url}: nút mở thẳng Shopee (Android, máy tính; iPhone không có nút nên chỉ bấm được vào thông báo).
self.addEventListener("push", (e) => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch { d = { body: e.data ? e.data.text() : "" }; }
  e.waitUntil(self.registration.showNotification(d.title || "Thông báo mới", {
    body: d.body || "", icon: d.icon || "/pwa/icon-192.png", badge: "/pwa/badge-96.png", tag: d.tag || undefined,
    ...(d.image ? { image: d.image } : {}),
    ...(d.at ? { timestamp: d.at } : {}),
    ...(d.go ? { actions: [{ action: "go", title: d.go.title }] } : {}),
    data: { url: d.url || "/vi", go: d.go ? d.go.url : "" }, lang: "vi",
  }));
});

self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const data = e.notification.data || {};
  if (e.action === "go" && /^https:\/\//.test(data.go || "")) { e.waitUntil(self.clients.openWindow(data.go)); return; }
  const url = new URL(data.url || "/vi", self.location.origin).href;
  // Tab của web đang mở: đưa lên trước rồi chuyển tới trang tin (tab chưa do sw.js quản lý thì mở cửa sổ mới).
  e.waitUntil(self.clients.matchAll({ type: "window" }).then((list) => {
    const c = list.find((w) => w.url.startsWith(self.location.origin));
    if (c) return c.focus().then((w) => (w || c).navigate(url)).catch(() => self.clients.openWindow(url));
    return self.clients.openWindow(url);
  }));
});

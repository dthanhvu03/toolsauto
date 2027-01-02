/* Trang Buffer 3D đã gỡ. Trình duyệt từng mở trang đó còn giữ service worker cũ, vốn trả mọi trang từ bộ nhớ đệm.
   Bản này xoá bộ nhớ đệm đó rồi tự gỡ mình. */
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((names) => Promise.all(names.filter((name) => name.startsWith('buffer-cluster')).map((name) => caches.delete(name))))
      .then(() => self.registration.unregister())
  );
});

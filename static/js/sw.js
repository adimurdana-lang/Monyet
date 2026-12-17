// Service worker SiPawang: halaman cadangan saat offline dan notifikasi untuk pawang.
// Halaman lain sengaja tidak disimpan, karena status laporan harus selalu yang terbaru.
const SIMPANAN = "sipawang-v1";
const HALAMAN_OFFLINE = "/static/offline.html";

self.addEventListener("install", (e) => {
    e.waitUntil(caches.open(SIMPANAN).then((c) => c.add(new Request(HALAMAN_OFFLINE, { cache: "reload" }))));
    self.skipWaiting();
});

self.addEventListener("activate", (e) => {
    e.waitUntil(
        caches
            .keys()
            .then((nama) => Promise.all(nama.filter((n) => n !== SIMPANAN).map((n) => caches.delete(n))))
            .then(() => self.clients.claim())
    );
});

self.addEventListener("fetch", (e) => {
    if (e.request.mode !== "navigate") return;
    e.respondWith(fetch(e.request).catch(() => caches.match(HALAMAN_OFFLINE)));
});

self.addEventListener("push", (e) => {
    let pesan = {};
    try {
        pesan = e.data.json();
    } catch (err) {}
    e.waitUntil(
        self.registration.showNotification(pesan.judul || "SiPawang", {
            body: pesan.isi || "",
            icon: "/static/icons/icon-192.png",
            badge: "/static/icons/badge-96.png",
            tag: pesan.tag || "sipawang",
            renotify: true,
            requireInteraction: pesan.tag !== "tes",
            vibrate: [350, 120, 350, 120, 500],
            data: { url: pesan.url || "/petugas" },
        })
    );
});

self.addEventListener("notificationclick", (e) => {
    e.notification.close();
    const url = e.notification.data.url;
    e.waitUntil(
        self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((jendela) => {
            const terbuka = jendela.find((j) => new URL(j.url).pathname === url);
            return terbuka ? terbuka.focus() : self.clients.openWindow(url);
        })
    );
});

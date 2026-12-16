/* My Replit PWA service worker: offline shell + fast static assets. */
const CACHE = "mr-ide-v3";
const SHELL = [
  "/",
  "/manifest.json",
  "/icon.png",
  "/icon512.png",
  "/cm/codemirror.min.css",
  "/cm/theme/material-darker.min.css",
  "/cm/codemirror.min.js",
  "/cm/ed12.js?v=2",
  "/cm/s13.js?v=1",
  "/cm/s14.js?v=1",
  "/cm/s15.js?v=2",
  "/cm/s16.js?v=1",
  "/cm/s17.js?v=1",
  "/cm/s21.js?v=4"
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE)
      .then((cache) => Promise.allSettled(SHELL.map((url) => cache.add(url))))
      .then(() => self.skipWaiting())
      .catch(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key))))
      .then(() => self.clients.claim())
  );
});

function isBypassed(url) {
  return url.origin !== self.location.origin ||
    url.pathname.startsWith("/api/") ||
    url.pathname.startsWith("/ws/") ||
    url.pathname.startsWith("/proxy/") ||
    url.pathname.startsWith("/preview/") ||
    url.pathname.startsWith("/live/");
}

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;

  const url = new URL(request.url);
  if (isBypassed(url)) return;

  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request)
        .then((response) => {
          if (response && response.status === 200) {
            const copy = response.clone();
            caches.open(CACHE).then((cache) => cache.put("/", copy)).catch(() => {});
          }
          return response;
        })
        .catch(async () => {
          return (await caches.match(request)) || (await caches.match("/")) || new Response(
            "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>" +
            "<body style='margin:0;background:#0b1120;color:#e2e8f0;font-family:system-ui;padding:24px'>" +
            "<h2>Нет соединения</h2><p>Откройте приложение снова, когда сервер будет доступен.</p></body>",
            { headers: { "Content-Type": "text/html; charset=utf-8" } }
          );
        })
    );
    return;
  }

  event.respondWith(
    caches.match(request).then((cached) => {
      const network = fetch(request)
        .then((response) => {
          if (response && response.status === 200 && response.type === "basic") {
            const copy = response.clone();
            caches.open(CACHE).then((cache) => cache.put(request, copy)).catch(() => {});
          }
          return response;
        })
        .catch(() => cached);
      return cached || network;
    })
  );
});

self.addEventListener("message", (event) => {
  if (event.data === "SKIP_WAITING") self.skipWaiting();
});

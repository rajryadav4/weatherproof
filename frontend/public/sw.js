// Weatherproof's service worker: it lets the installed app open without a connection.
// It only keeps the app's own files: the page, its scripts and styles (their names carry a hash), the icons, the landmark
// list and the saved demo answers. It never touches the Weatherproof API, the map tiles, place search, routing or Juno's
// voice model (all on other sites, which the browser and their own caches handle), so live data is always live.

const CACHE = 'weatherproof-app-v1';
const SHELL = ['./', './index.html', './manifest.webmanifest', './favicon.svg', './icons/apple-touch-icon.png', './icons/icon-192.png', './icons/icon-512.png'];

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k.startsWith('weatherproof-app-') && k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return; // other sites: not ours to keep

  // Pages: the newest from the network; the kept copy when offline.
  if (req.mode === 'navigate') {
    event.respondWith(
      fetch(req)
        .then((res) => { const copy = res.clone(); caches.open(CACHE).then((c) => c.put(req, copy)); return res; })
        .catch(() => caches.match(req).then((hit) => hit || caches.match('./index.html'))),
    );
    return;
  }

  // Files with a hash in the name never change: the kept copy first. Everything else of ours: the network first.
  const hashed = /\/assets\/[^/]+-[A-Za-z0-9_-]{8,}\.[a-z0-9]+$/.test(url.pathname);
  event.respondWith(
    hashed
      ? caches.match(req).then((hit) => hit || fetch(req).then((res) => { if (res.ok) { const copy = res.clone(); caches.open(CACHE).then((c) => c.put(req, copy)); } return res; }))
      : fetch(req).then((res) => { if (res.ok) { const copy = res.clone(); caches.open(CACHE).then((c) => c.put(req, copy)); } return res; })
          .catch(() => caches.match(req).then((hit) => hit || Response.error())),
  );
});

// A notification about an event happening near you (src/lib/liveStore.ts notifyEvent): a click opens its simulation,
// in the app's open tab if there is one, else in a new window.
self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const url = event.notification.data && event.notification.data.url;
  if (!url) return;
  event.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((list) => {
      const tab = list.find((c) => new URL(c.url).origin === self.location.origin && 'navigate' in c);
      return tab ? tab.focus().then(() => tab.navigate(url)) : self.clients.openWindow(url);
    }),
  );
});

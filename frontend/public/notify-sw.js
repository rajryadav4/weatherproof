// Notification clicks for Weatherproof (src/lib/liveStore.ts notifyEvent). Shared by the app's service worker (sw.js
// imports it) and registered on its own by the dev server, which has no caching worker. It touches no requests.
//
// A click opens the event's simulation: it reuses a Weatherproof tab (focused, then sent to the simulation), and opens a
// new window when there is none or the tab can't be steered. The notification outlives the page that raised it, so
// this works after that page has moved on (e.g. to the simulator) or was closed.

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const data = event.notification.data || {};
  const url = new URL(data.url || './', self.registration.scope).href;
  event.waitUntil((async () => {
    const tabs = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    const ours = tabs.filter((c) => new URL(c.url).origin === self.location.origin);
    const same = ours.find((c) => c.url === url);
    if (same) return same.focus();
    for (const tab of ours) {
      // Focus when allowed, but steer the tab even when focusing is refused: a tab we can't bring forward should
      // still show the simulation.
      let client = tab;
      try { client = (await tab.focus()) || tab; } catch { /* focus refused: navigate anyway */ }
      try {
        if ('navigate' in client) { const moved = await client.navigate(url); if (moved) return moved; }
      } catch { /* not controlled by this worker: try the next tab, then a new window */ }
    }
    try { return await self.clients.openWindow(url); } catch { return undefined; /* not allowed without a user click */ }
  })());
});

// Let a freshly registered worker take over open tabs at once, so the first notification's click is handled.
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()));

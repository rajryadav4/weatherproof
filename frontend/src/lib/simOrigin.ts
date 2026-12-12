// Where the user is, handed from the app to the simulator page without putting it in the link or sending it anywhere:
// the app keeps it in this browser's storage under a random one-time key, and the link carries only the key (`k=`).
// Entries expire after a day. Used for the simulation of an event happening near you (App.tsx -> simulator.html).

import type { LatLng } from './geo';

const PREFIX = 'wp:simOrigin:';
const TTL_MS = 24 * 3600 * 1000;

function prune(now = Date.now()) {
  try {
    for (const key of Object.keys(localStorage)) {
      if (!key.startsWith(PREFIX)) continue;
      const at = Number(JSON.parse(localStorage.getItem(key) ?? '{}').at);
      if (!Number.isFinite(at) || now - at > TTL_MS) localStorage.removeItem(key);
    }
  } catch { /* storage off: nothing kept */ }
}

/** Keep `p` for the simulator; returns the key to put in the link. */
export function keepSimOrigin(p: LatLng): string {
  const key = Math.random().toString(36).slice(2, 10) + Date.now().toString(36).slice(-4);
  prune();
  try { localStorage.setItem(PREFIX + key, JSON.stringify({ lat: p.lat, lng: p.lng, at: Date.now() })); } catch { /* private mode */ }
  return key;
}

/** The position kept under `key`, or null (unknown, expired or another browser). */
export function readSimOrigin(key: string | null): LatLng | null {
  if (!key) return null;
  try {
    const v = JSON.parse(localStorage.getItem(PREFIX + key) ?? 'null') as { lat: number; lng: number; at: number } | null;
    if (!v || Date.now() - v.at > TTL_MS || !Number.isFinite(v.lat) || !Number.isFinite(v.lng)) return null;
    return { lat: v.lat, lng: v.lng };
  } catch { return null; }
}

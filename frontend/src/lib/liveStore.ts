// One connection to GET /api/stream for the whole app (EventSource reconnects by itself and sends Last-Event-ID, so the
// server replays what was missed). Screens read it with useLive(); App reacts to each event with onLiveEvent().

import { useSyncExternalStore } from 'react';
import { API_BASE, DEMO_FORCED } from '../api';
import type { LiveEvent, LiveKind } from './live';

export type LiveStatus = 'off' | 'connecting' | 'live' | 'retrying';
interface LiveState { status: LiveStatus; events: LiveEvent[]; since: number }

const KEEP = 40;
const KINDS: LiveKind[] = ['alert', 'incident', 'page', 'news', 'list'];
let state: LiveState = { status: 'off', events: [], since: 0 };
let source: EventSource | null = null;
const listeners = new Set<() => void>();
const handlers = new Set<(ev: LiveEvent) => void>();

function set(next: Partial<LiveState>) {
  state = { ...state, ...next };
  listeners.forEach((l) => l());
}

export function startLive() {
  if (source || DEMO_FORCED || typeof EventSource === 'undefined') return;
  set({ status: 'connecting', since: Date.now() });
  source = new EventSource(`${API_BASE}/api/stream`);
  source.onopen = () => set({ status: 'live' });
  source.onerror = () => set({ status: source?.readyState === EventSource.CLOSED ? 'off' : 'retrying' });
  for (const kind of KINDS) {
    source.addEventListener(kind, (msg) => {
      let ev: LiveEvent;
      try { ev = JSON.parse((msg as MessageEvent).data) as LiveEvent; } catch { return; }
      if (state.events.some((e) => e.id === ev.id)) return;
      set({ events: [ev, ...state.events].slice(0, KEEP) });
      handlers.forEach((h) => h(ev));
    });
  }
}

/** Run an event through the app as if it had arrived on the stream (the "Test an event" button). Never sent anywhere. */
export function injectLocal(ev: LiveEvent) {
  set({ events: [ev, ...state.events].slice(0, KEEP) });
  handlers.forEach((h) => h(ev));
}

export function stopLive() {
  source?.close();
  source = null;
  set({ status: 'off' });
}

/** Call `fn` for every live event; returns the unsubscribe function. */
export function onLiveEvent(fn: (ev: LiveEvent) => void): () => void {
  handlers.add(fn);
  return () => { handlers.delete(fn); };
}

export function useLive(): LiveState {
  return useSyncExternalStore(
    (cb) => { listeners.add(cb); return () => { listeners.delete(cb); }; },
    () => state,
    () => state,
  );
}

// ---- system notifications (opt-in) ----

export const notifySupported = () => typeof Notification !== 'undefined';
export const notifyAllowed = () => notifySupported() && Notification.permission === 'granted';

export async function askNotify(): Promise<boolean> {
  if (!notifySupported()) return false;
  if (Notification.permission === 'granted') return true;
  return (await Notification.requestPermission()) === 'granted';
}

/** Ask for "start the simulation automatically" (on unless turned off). */
const AUTO_KEY = 'wp:autoSimulate';
export const autoSimulate = () => { try { return localStorage.getItem(AUTO_KEY) !== '0'; } catch { return true; } };
export const setAutoSimulate = (on: boolean) => { try { localStorage.setItem(AUTO_KEY, on ? '1' : '0'); } catch { /* private mode */ } };

/** A system notification that opens `url` when clicked: through the service worker when there is one (it works while the
 *  tab is in the background and can open a window), else a page notification. Shown whether or not the tab is visible. */
export async function notifyEvent(title: string, body: string, tag: string, url: string): Promise<boolean> {
  if (!notifyAllowed()) return false;
  const options: NotificationOptions & { renotify?: boolean; requireInteraction?: boolean } = {
    body, tag, data: { url }, requireInteraction: true, renotify: true, icon: `${import.meta.env.BASE_URL}icons/icon-192.png`,
  };
  try {
    const reg = 'serviceWorker' in navigator ? await navigator.serviceWorker.getRegistration() : undefined;
    if (reg?.active) {
      try { await reg.showNotification(title, options); return true; } catch { /* fall back to a page notification */ }
    }
    const n = new Notification(title, options);
    n.onclick = () => { window.focus(); location.assign(url); n.close(); };
    return true;
  } catch { return false; }
}

export function notify(title: string, body: string, tag: string) {
  if (!notifyAllowed() || document.visibilityState === 'visible') return;
  try { new Notification(title, { body, tag, icon: `${import.meta.env.BASE_URL}icons/icon-192.png` }); } catch { /* not allowed here */ }
}

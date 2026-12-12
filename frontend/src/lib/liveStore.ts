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

export function notify(title: string, body: string, tag: string) {
  if (!notifyAllowed() || document.visibilityState === 'visible') return;
  try { new Notification(title, { body, tag, icon: `${import.meta.env.BASE_URL}icons/icon-192.png` }); } catch { /* not allowed here */ }
}

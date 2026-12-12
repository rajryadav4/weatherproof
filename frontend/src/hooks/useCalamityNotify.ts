// Calamity notifications: when a new official alert covers your location, show a system notification (if allowed)
// and call onNew so the app can show it too. Works while Weatherproof is open, including in a background tab.

import { useEffect, useRef } from 'react';
import type { Alert } from '../api';
import { readJson, writeJson } from '../lib/storage';

export type NotifyState = 'granted' | 'denied' | 'default' | 'unsupported';
const SEEN_KEY = 'weatherproof.notified.v1';

export const notifyState = (): NotifyState =>
  typeof window === 'undefined' || !('Notification' in window) ? 'unsupported' : Notification.permission as NotifyState;

export async function requestNotify(): Promise<NotifyState> {
  if (notifyState() === 'unsupported') return 'unsupported';
  try { return await Notification.requestPermission() as NotifyState; } catch { return notifyState(); }
}

/** A system notification, when the person allowed them. */
export function notify(title: string, body: string, tag: string) {
  if (notifyState() !== 'granted') return;
  try {
    const n = new Notification(title, { body: body.slice(0, 240), tag, icon: `${import.meta.env.BASE_URL}favicon.svg` });
    n.onclick = () => { window.focus(); n.close(); };
  } catch { /* some browsers only allow notifications from a service worker */ }
}

export function useCalamityNotify(alerts: Alert[], onNew: (a: Alert) => void) {
  const seen = useRef<Set<string>>(new Set(readJson<string[]>(SEEN_KEY, [])));
  const cb = useRef(onNew);
  cb.current = onNew;
  useEffect(() => {
    const fresh = alerts.filter((a) => !a.demo && !seen.current.has(String(a.id)));
    if (!fresh.length) return;
    for (const a of fresh) seen.current.add(String(a.id));
    writeJson(SEEN_KEY, [...seen.current].slice(-200));
    const top = fresh[0];
    cb.current(top);
    notify(`${top.event}: Weatherproof`, `${top.headline || top.hazardLabel}${top.instruction ? `\n${top.instruction}` : ''}`, `wp-${top.id}`);
  }, [alerts]);
}

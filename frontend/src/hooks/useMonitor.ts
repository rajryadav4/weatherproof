// Tavily Monitor in the app: checks the server's web monitors every 2 minutes and announces pages that are new since
// the last check (a notification when allowed, and a toast).

import { useEffect, useRef, useState } from 'react';
import { api, type MonitorEvent, type MonitorState } from '../api';
import { readJson, writeJson } from '../lib/storage';
import { notify } from './useCalamityNotify';

const SEEN_KEY = 'weatherproof.monitorSeen.v1';

export function useMonitor(onNew: (e: MonitorEvent) => void) {
  const [state, setState] = useState<MonitorState | null>(null);
  const seen = useRef<Set<string> | null>(null);
  const cb = useRef(onNew);
  cb.current = onNew;
  useEffect(() => {
    const c = new AbortController();
    const load = () => api.monitor(c.signal).then((m) => {
      setState(m);
      const known = seen.current;
      // The first answer in this browser is the baseline: nothing to announce yet.
      const stored = readJson<string[] | null>(SEEN_KEY, null);
      if (!known) seen.current = new Set(stored ?? m.events.map((e) => e.id));
      const fresh = stored === null && !known ? [] : m.events.filter((e) => !seen.current!.has(e.id));
      for (const e of m.events) seen.current!.add(e.id);
      writeJson(SEEN_KEY, [...seen.current!].slice(-300));
      if (fresh.length) {
        cb.current(fresh[0]);
        notify(`${fresh[0].monitorName}: new report`, fresh[0].title, `wpm-${fresh[0].id}`);
      }
    }).catch(() => undefined);
    void load();
    const t = window.setInterval(load, 120_000);
    return () => { c.abort(); window.clearInterval(t); };
  }, []);
  return state;
}

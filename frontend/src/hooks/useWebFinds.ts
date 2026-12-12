// Everything Tavily found that belongs on the map (help centers, road closures, outages, storm reports), refreshed every
// 5 minutes. The app pins them, suggests help when something is near you, and routes around closures.

import { useEffect, useState } from 'react';
import { api, type WebFind } from '../api';
import { useLang } from '../lib/lang';

export function useWebFinds(): WebFind[] {
  const lang = useLang();
  const [items, setItems] = useState<WebFind[]>([]);
  useEffect(() => {
    const c = new AbortController();
    const load = () => api.webFinds(lang, c.signal).then((r) => setItems(r.items)).catch(() => undefined);
    void load();
    const t = window.setInterval(load, 300_000);
    return () => { c.abort(); window.clearInterval(t); };
  }, [lang]);
  return items;
}

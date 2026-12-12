// Help centers open now, found on official sites: the Tavily List of cooling and warming centers and shelters, built from
// pages the Tavily crawler keeps current, with addresses put on the map. Shown in Safe places next to the OSM/City places.

import { useEffect, useState } from 'react';
import { api, type LiveHelpCenters as Live } from '../../api';
import { useApp } from '../../context';
import { formatDistance, relativeTime } from '../../lib/format';
import { useLive } from '../../lib/liveStore';
import { distM, type LatLng } from '../../lib/geo';
import More from '../More';
import { CapTag } from '../tavily/TavilyView';
import { Icon } from '../ui';

interface Props { onRoute: (to: LatLng & { name: string; detail: string }) => void }

export default function LiveHelpCenters({ onRoute }: Props) {
  const { location, ctrl } = useApp();
  const [data, setData] = useState<Live | null>(null);
  // Reload when the help-centers list is rebuilt (pushed over GET /api/stream).
  const rebuilt = useLive().events.find((e) => e.kind === 'list' && e.data.slug === 'help-centers')?.id;
  useEffect(() => {
    const c = new AbortController();
    api.liveHelpCenters(c.signal).then(setData).catch(() => setData(null));
    return () => c.abort();
  }, [rebuilt]);
  if (!data || data.rows.length === 0) return null;
  const rows = location
    ? [...data.rows].map((r) => ({ ...r, d: distM(location, r) })).sort((a, b) => a.d - b.d)
    : data.rows.map((r) => ({ ...r, d: null as number | null }));
  return (
    <div className="section live-help">
      <div className="section-title"><span>Open now, from official sites</span><CapTag cap="list" /></div>
      <ul className="safe-list">
        {rows.slice(0, 5).map((r) => (
          <li key={`${r.name}|${r.address}`}>
            <button className="safe-item" type="button" onClick={() => ctrl.flyTo(r.lat, r.lng, 16)}>
              <span className="place-sum">
                <span className="place-name">{r.name}</span>
                <span className="place-meta">{r.kind.replace('_', ' ')}{r.d != null ? ` · ${formatDistance(r.d)}` : ''}</span>
                <span className="place-extra">{[r.address, r.hours && `Hours: ${r.hours}`].filter(Boolean).join(' · ')}</span>
              </span>
            </button>
            <button className="btn btn-secondary btn-sm" type="button" onClick={() => onRoute({ lat: r.lat, lng: r.lng, name: r.name, detail: `${r.kind.replace('_', ' ')} · from ${new URL(r.source).hostname}` })}>
              <Icon name="route" className="icon-sm" />Route
            </button>
          </li>
        ))}
      </ul>
      <More label={`From official pages, as of ${data.asOf ? relativeTime(data.asOf.replace(' ', 'T')) : 'unknown'}`}>
        <p className="hint">{data.inclusion} Each place links to the page it came from in the Tavily tab. Call ahead: hours can change.</p>
        {!!data.unmapped && <p className="hint">{data.unmapped} more place(s) had no address to map.</p>}
      </More>
    </div>
  );
}

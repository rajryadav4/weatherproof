// Open help centers: a live list of cooling and warming centers, shelters and clean-air spaces (Tavily List pattern:
// several searches, one row per place, duplicates merged, every row cites its page). Loaded on request.

import { useEffect, useState } from 'react';
import { api, errorMessage, type HelpCenter } from '../../api';
import { useApp } from '../../context';
import { useLang } from '../../lib/lang';
import { Icon } from '../ui';

const KIND: Record<string, string> = { cooling: 'Cooling center', warming: 'Warming center', shelter: 'Shelter', clean_air: 'Clean-air space', resource: 'Resource center', other: 'Help center' };

export default function HelpCenters({ onNavigate }: { onNavigate: (to: { name: string; lat: number; lng: number; reason: string }) => void }) {
  const { ctrl } = useApp();
  const lang = useLang();
  const [rows, setRows] = useState<HelpCenter[] | null>(null);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = () => {
    setBusy(true); setError(null);
    api.helpCenters(lang).then((r) => { setRows(r.centers); setNote(`${r.note} Found from ${r.sourceCount} pages across ${r.angles} searches.`); })
      .catch((e) => setError(errorMessage(e, 'help centers'))).finally(() => setBusy(false));
  };

  useEffect(() => {
    if (!rows) return;
    ctrl.setLive(rows.filter((r) => r.lat != null && r.lng != null).map((r) => ({
      id: `help:${r.name}`, lat: r.lat!, lng: r.lng!, kind: 'help', title: r.name,
      lines: [KIND[r.kind] ?? 'Help center', r.hours || 'Hours not listed', r.address].filter(Boolean),
    })));
    return () => ctrl.setLive([]);
  }, [ctrl, rows]);

  return (
    <div className="section help-centers">
      <div className="section-title"><span>Open help centers</span>{rows && <small>{rows.length}</small>}</div>
      {!rows && (
        <>
          <p className="hint">Cooling and warming centers, shelters and clean-air spaces the web says are open now. Takes about 30 seconds.</p>
          <button className="btn btn-primary btn-block" type="button" onClick={load} disabled={busy}>
            <Icon name="search" className="icon-sm" />{busy ? 'Searching the web…' : 'Find open help centers'}
          </button>
        </>
      )}
      {error && <p className="form-error">{error}</p>}
      {rows && rows.length === 0 && <p className="hint">No open centers found in today's sources. Call 211 for help finding one.</p>}
      {rows && rows.length > 0 && (
        <ul>
          {rows.map((r) => (
            <li key={r.name + r.address} className="center">
              <b>{r.name}</b>
              <small>{KIND[r.kind] ?? 'Help center'}{r.address ? ` · ${r.address}` : ''}</small>
              {r.hours && <small>Hours: {r.hours}</small>}
              {r.description && <span className="hint" style={{ margin: 0 }}>{r.description}</span>}
              <div className="center-actions">
                {r.lat != null && r.lng != null && (
                  <button className="btn btn-secondary btn-sm" type="button" onClick={() => onNavigate({ name: r.name, lat: r.lat!, lng: r.lng!, reason: KIND[r.kind] ?? '' })}>
                    <Icon name="nav" className="icon-sm" />Navigate
                  </button>
                )}
                <a href={r.sourceUrl} target="_blank" rel="noreferrer">Source</a>
                {r.website && <a href={r.website} target="_blank" rel="noreferrer">Website</a>}
              </div>
            </li>
          ))}
        </ul>
      )}
      {rows && <p className="hint">{note}</p>}
    </div>
  );
}

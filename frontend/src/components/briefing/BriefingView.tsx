// Now: a live briefing for where you are. The backend gathers official alerts and Tavily web search results on storms and
// heat, wildfire and smoke, outages, road closures and where to get help; Claude writes it up, and every point links its source.
// Three Tavily capabilities stack into it: Search (with Extract), Monitor (what changed) and List (open help centers).
// Below it, Tavily live updates: the live feed, what changed (Monitor) and official pages kept current (Crawl).

import { useCallback, useEffect, useRef, useState } from 'react';
import { api, errorMessage, type Briefing, type NewsPin } from '../../api';
import { useApp } from '../../context';
import { useLang } from '../../lib/lang';
import { DEMO_START } from '../../lib/geo';
import { relativeTime } from '../../lib/format';
import { affectsBriefing, describe } from '../../lib/live';
import { useLive } from '../../lib/liveStore';
import LocationBar from '../LocationBar';
import { CapTag } from '../tavily/parts';
import TavilyLive from './TavilyLive';
import { Icon } from '../ui';

const STATUS: Record<Briefing['status'], { label: string; icon: string }> = {
  all_clear: { label: 'All clear', icon: 'shield' },
  stay_alert: { label: 'Stay alert', icon: 'bell' },
  act_now: { label: 'Act now', icon: 'bolt' },
};

const SOURCE_LABEL: Record<string, string> = { web: 'Web', official_web: 'Official site', changed: 'Changed', help_center: 'Help center' };

export default function BriefingView({ onAlerts, onPlaces, onAsk }: { onAlerts: () => void; onPlaces: () => void; onAsk: () => void }) {
  const { location, ctrl: map } = useApp();
  const lang = useLang();
  const here = location ?? { lat: DEMO_START.lat, lng: DEMO_START.lng };
  const [data, setData] = useState<Briefing | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const ctrl = useRef<AbortController | null>(null);

  const load = useCallback(() => {
    ctrl.current?.abort();
    const c = new AbortController();
    ctrl.current = c;
    setLoading(true);
    setError(null);
    api.briefing(here.lat, here.lng, lang, c.signal)
      .then((b) => { setData(b); setLoading(false); })
      .catch((e) => { if (!c.signal.aborted) { setError(errorMessage(e, 'briefing')); setLoading(false); } });
  }, [here.lat, here.lng, lang]);

  useEffect(() => { load(); return () => ctrl.current?.abort(); }, [load]);

  // Live updates that arrived after this briefing was written and would change it.
  const live = useLive();
  const written = data ? Date.parse(data.generatedAt.replace(/([+-]\d\d)(\d\d)$/, '$1:$2')) : Date.now();
  const newer = live.events.filter((e) => Date.parse(e.at) > written && affectsBriefing(e, location));
  // News to map: Claude reads Tavily's current news and pins each outage, closure or storm report where it happened.
  const [pins, setPins] = useState<NewsPin[] | null>(null);
  const [pinsErr, setPinsErr] = useState<string | null>(null);
  useEffect(() => {
    const c = new AbortController();
    setPins(null); setPinsErr(null);
    api.newsPins(lang, c.signal).then((r) => setPins(r.pins)).catch((e) => { if (!c.signal.aborted) setPinsErr(errorMessage(e, 'news map')); });
    return () => c.abort();
  }, [lang]);
  useEffect(() => {
    if (!pins) return;
    map.setLive(pins.map((p) => ({ id: p.id, lat: p.lat, lng: p.lng, kind: p.kind === 'fire' ? 'fire' : p.kind === 'other' ? 'other' : p.kind,
      title: p.title, lines: [p.detail, `${p.when} · ${p.source.title}`], fresh: true })));
    return () => map.setLive([]);
  }, [map, pins]);

  const status = data ? STATUS[data.status] : null;
  const firstLine = (t: string) => (t.split(/(?<=[.!?])\s/)[0] ?? t).slice(0, 110);
  const quiet = (t: string, n: number) => n === 0 || /^(no\b|nothing|none)/i.test(t.trim());
  return (
    <section aria-label="Live briefing" className="briefing simple">
      <div className="section"><LocationBar compact /></div>

      <div className="section">
        {loading && !data && (
          <>
            <p className="hint">Checking official alerts and the web for you…</p>
            <div className="skeleton" aria-hidden="true" />
          </>
        )}
        {error && <p className="form-error">{error}</p>}
        {data && status && (
          <div className={`brief-status is-${data.status}`} role="status">
            <Icon name={status.icon} />
            <div><b>{status.label}</b><p>{data.headline}</p></div>
            <button className="link" type="button" onClick={load} disabled={loading} style={{ marginLeft: 'auto' }}>{loading ? 'Checking…' : 'Refresh'}</button>
          </div>
        )}
        {!location && <p className="hint" style={{ marginBottom: 0 }}>Showing downtown Seattle. Set your location for a briefing where you are.</p>}
      </div>

      {data && newer.length > 0 && (
        <div className="section brief-newer" role="status">
          <span className="live-dot" aria-hidden="true" />
          <span><b>{newer.length} new update{newer.length > 1 ? 's' : ''}.</b> {describe(newer[0])}</span>
          <button className="btn btn-secondary btn-sm" type="button" onClick={load} disabled={loading}>{loading ? 'Updating…' : 'Update'}</button>
        </div>
      )}

      <div className="section fold-list">
        {data?.sections.map((s) => {
          const calm = quiet(s.summary, s.sources.length);
          return (
            <details key={s.topic} className={`fold-card${calm ? ' is-calm' : ' is-note'}`}>
              <summary>
                <span className="fold-dot" aria-hidden="true" />
                <span className="fold-text"><b>{s.label}</b><small>{firstLine(s.summary)}</small></span>
                <Icon name="chevron" className="icon-sm fold-chev" />
              </summary>
              <div className="fold-body">
                <p>{s.summary}</p>
                {s.actions.length > 0 && <ul className="brief-actions">{s.actions.map((x) => <li key={x}>{x}</li>)}</ul>}
                {s.sources.length > 0 && (
                  <p className="brief-sources">
                    {s.sources.map((src) => (
                      src.url
                        ? <a key={src.id} href={src.url} target="_blank" rel="noreferrer" className={`src-chip kind-${src.kind}`}>{SOURCE_LABEL[src.kind] ?? (src.kind.startsWith('web') ? 'Web' : 'Official')}: {src.title}</a>
                        : <span key={src.id} className={`src-chip kind-${src.kind}`}>Official: {src.title}</span>
                    ))}
                  </p>
                )}
              </div>
            </details>
          );
        })}

        <details className={`fold-card${pins && pins.length ? ' is-note' : ' is-calm'}`}>
          <summary>
            <span className="fold-dot" aria-hidden="true" />
            <span className="fold-text"><b>On the map now</b>
              <small>{!pins && !pinsErr ? 'Reading today\'s news…' : pinsErr ? 'Not available right now' : pins!.length ? `${pins!.length} report${pins!.length > 1 ? 's' : ''} pinned: ${pins!.slice(0, 2).map((x) => x.title).join(', ')}` : 'No outages or closures in today\'s news'}</small>
            </span>
            <Icon name="chevron" className="icon-sm fold-chev" />
          </summary>
          <div className="fold-body">
            {pinsErr && <p className="hint">{pinsErr}</p>}
            {pins && pins.length > 0 && (
              <ul className="pin-list">
                {pins.map((x) => (
                  <li key={x.id}>
                    <button type="button" className="pin-item" onClick={() => map.flyTo(x.lat, x.lng, 15)}>
                      <span className={`pin-dot kind-${x.kind}`} aria-hidden="true" />
                      <span><b>{x.title}</b><small>{x.place} · {x.when}</small></span>
                    </button>
                    <a href={x.source.url} target="_blank" rel="noreferrer" className="pin-src">Source</a>
                  </li>
                ))}
              </ul>
            )}
            <p className="hint">Claude reads Tavily news results and places each report on the map. News is not an official alert.</p>
          </div>
        </details>

        <details className="fold-card is-calm" id="tavily-live">
          <summary>
            <span className="fold-dot" aria-hidden="true" />
            <span className="fold-text"><b>Live updates from the web</b><small>What changed on official pages and in the news</small></span>
            <Icon name="chevron" className="icon-sm fold-chev" />
          </summary>
          <div className="fold-body"><TavilyLive onAlerts={onAlerts} /></div>
        </details>
      </div>

      <div className="section brief-links">
        <button className="btn btn-secondary btn-sm" type="button" onClick={onAlerts}><Icon name="bell" className="icon-sm" />Alerts</button>
        <button className="btn btn-secondary btn-sm" type="button" onClick={onPlaces}><Icon name="shield" className="icon-sm" />Safe places</button>
        <button className="btn btn-secondary btn-sm" type="button" onClick={onAsk}><Icon name="message" className="icon-sm" />Ask</button>
      </div>

      {data && (
        <details className="section about-brief">
          <summary>About this briefing</summary>
          {data.stack && (
            <p className="brief-stack">
              {data.stack.map((x) => <span key={x.capability} title={x.detail}><CapTag cap={x.capability} used={x.used} /></span>)}
              <small>→ Claude</small>
            </p>
          )}
          {data.note && <p className="hint">{data.note}</p>}
          <p className="hint">
            Written by Claude ({data.model}) from official feeds{data.webSearch ? ', Tavily Search and Extract' : ''}{data.stack?.find((x) => x.capability === 'monitor')?.used ? ', Tavily Monitor' : ''}{data.stack?.find((x) => x.capability === 'list')?.used ? ', Tavily List' : ''}, {relativeTime(data.generatedAt)}{data.cached ? ' (cached)' : ''}.
            {data.droppedCitations > 0 && ` ${data.droppedCitations} unsupported citation${data.droppedCitations > 1 ? 's were' : ' was'} removed.`}
          </p>
          <p className="hint"><b>{data.disclaimer}</b></p>
        </details>
      )}
    </section>
  );
}

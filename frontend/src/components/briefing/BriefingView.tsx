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
  return (
    <section aria-label="Live briefing" className="briefing">
      <div className="section"><LocationBar compact /></div>
      {!location && <p className="hint section">Showing downtown Seattle. Set your location for a briefing where you are.</p>}

      <div className="section">
        <div className="section-title"><span>Right now</span>
          <button className="link" type="button" onClick={load} disabled={loading}>{loading ? 'Checking…' : 'Refresh'}</button>
        </div>
        {loading && !data && (
          <>
            <p className="hint">Searching the web with Tavily and reading official alerts. Claude is writing your briefing…</p>
            <div className="skeleton" aria-hidden="true" />
          </>
        )}
        {error && <p className="form-error">{error}</p>}
        {data && status && (
          <div className={`brief-status is-${data.status}`} role="status">
            <Icon name={status.icon} />
            <div><b>{status.label}</b><p>{data.headline}</p></div>
          </div>
        )}
        {data?.stack && (
          <a className="brief-stack" href="#tavily-live" title="How Tavily feeds this briefing: live updates below">
            {data.stack.map((s) => <span key={s.capability} title={s.detail}><CapTag cap={s.capability} used={s.used} /></span>)}
            <small>→ Claude</small>
          </a>
        )}
      </div>

      {data && newer.length > 0 && (
        <div className="section brief-newer" role="status">
          <span className="live-dot" aria-hidden="true" />
          <span><b>{newer.length} live update{newer.length > 1 ? 's' : ''} since this briefing.</b> {describe(newer[0])}</span>
          <button className="btn btn-secondary btn-sm" type="button" onClick={load} disabled={loading}>{loading ? 'Updating…' : 'Update'}</button>
        </div>
      )}

      {data?.sections.map((s) => (
        <article key={s.topic} className="section brief-card">
          <h3>{s.label}</h3>
          <p>{s.summary}</p>
          {s.actions.length > 0 && <ul className="brief-actions">{s.actions.map((a) => <li key={a}>{a}</li>)}</ul>}
          {s.sources.length > 0 && (
            <p className="brief-sources">
              {s.sources.map((src) => (
                src.url
                  ? <a key={src.id} href={src.url} target="_blank" rel="noreferrer" className={`src-chip kind-${src.kind}`}>{SOURCE_LABEL[src.kind] ?? 'Official'}: {src.title}</a>
                  : <span key={src.id} className={`src-chip kind-${src.kind}`}>Official: {src.title}</span>
              ))}
            </p>
          )}
        </article>
      ))}

      <div className="section news-pins">
        <div className="section-title"><span>On the map now</span>{pins && <small>{pins.length}</small>}</div>
        {!pins && !pinsErr && <p className="hint">Reading today's news for outages, closures and storm damage…</p>}
        {pinsErr && <p className="hint">{pinsErr}</p>}
        {pins && pins.length === 0 && <p className="ok-note"><Icon name="shield" className="icon-sm" />No current outages or closures found in today's news.</p>}
        {pins && pins.length > 0 && (
          <ul className="pin-list">
            {pins.map((p) => (
              <li key={p.id}>
                <button type="button" className="pin-item" onClick={() => map.flyTo(p.lat, p.lng, 15)}>
                  <span className={`pin-dot kind-${p.kind}`} aria-hidden="true" />
                  <span><b>{p.title}</b><small>{p.place} · {p.when}</small></span>
                </button>
                <a href={p.source.url} target="_blank" rel="noreferrer" className="pin-src">Source</a>
              </li>
            ))}
          </ul>
        )}
        <p className="hint">Claude reads Tavily news results and places each report on the map. News is not an official alert.</p>
      </div>

      <div id="tavily-live"><TavilyLive onAlerts={onAlerts} /></div>

      {data && (
        <div className="section brief-foot">
          <div className="brief-links">
            <button className="btn btn-secondary btn-sm" type="button" onClick={onAlerts}><Icon name="bell" className="icon-sm" />Official alerts</button>
            <button className="btn btn-secondary btn-sm" type="button" onClick={onPlaces}><Icon name="shield" className="icon-sm" />Safe places</button>
            <button className="btn btn-secondary btn-sm" type="button" onClick={onAsk}><Icon name="message" className="icon-sm" />Ask Tavily: rumors, lists, research</button>
          </div>
          {data.note && <p className="hint">{data.note}</p>}
          <p className="hint">
            Written by Claude ({data.model}) from official feeds{data.webSearch ? ', Tavily Search and Extract' : ''}{data.stack?.find((s) => s.capability === 'monitor')?.used ? ', Tavily Monitor' : ''}{data.stack?.find((s) => s.capability === 'list')?.used ? ', Tavily List' : ''}, {relativeTime(data.generatedAt)}{data.cached ? ' (cached)' : ''}.
            {data.droppedCitations > 0 && ` ${data.droppedCitations} unsupported citation${data.droppedCitations > 1 ? 's were' : ' was'} removed.`}
          </p>
          <p className="hint"><b>{data.disclaimer}</b></p>
        </div>
      )}
    </section>
  );
}

// Now: Tavily live updates. What the server pushes the moment it sees it (official alerts, 911 calls near you, new
// official pages, news), the official pages Tavily Crawl keeps current, and what Tavily Monitor found changed.
// Notification settings for these live in Alerts.

import { useCallback, useEffect, useState } from 'react';
import { api, errorMessage, type CrawlStatus, type MonitorStatus } from '../../api';
import { relativeTime } from '../../lib/format';
import { describe, linkOf } from '../../lib/live';
import { useLive } from '../../lib/liveStore';
import More from '../More';
import { Card, useReloadOn } from '../tavily/parts';

const LIVE_WORD = { off: 'Off', connecting: 'Connecting…', live: 'Live', retrying: 'Reconnecting…' } as const;
const KIND_TAG = { alert: 'Official alert', incident: 'Seattle Fire 911', page: 'Official page', news: 'News', list: 'List' } as const;

function LiveFeed({ onAlerts }: { onAlerts: () => void }) {
  const live = useLive();
  return (
    <article className="section tv-card tv-live" aria-label="Live updates">
      <div className="tv-card-head">
        <span className={`live-state is-${live.status}`}><span className={live.status === 'live' ? 'live-dot' : 'live-dot is-offline'} aria-hidden="true" />{LIVE_WORD[live.status]}</span>
        <button className="link" type="button" onClick={onAlerts}>Notifications</button>
      </div>
      <h3>Live updates</h3>
      <p className="hint">Official alerts, 911 calls near you, new official pages and news arrive here the moment the server sees them. No refresh needed.</p>
      {live.events.length === 0
        ? <p className="ok-note">{live.status === 'live' ? 'Listening. Nothing new since you opened the app.' : 'Not connected.'}</p>
        : (
          <ul className="tv-changes">
            {live.events.slice(0, 8).map((e) => {
              const link = linkOf(e);
              return (
                <li key={e.id}>
                  <span className={`tv-kind live-${e.kind}`}>{KIND_TAG[e.kind]}</span>{' '}
                  {link ? <a href={link} target="_blank" rel="noreferrer">{describe(e)}</a> : <span>{describe(e)}</span>}
                  <small> · {relativeTime(e.at)}</small>
                </li>
              );
            })}
          </ul>
        )}
    </article>
  );
}

// ---------------------------------------------------------------- Crawl

const KIND_WORD = { feed: 'Follows new posts', page: 'Re-reads the page', site: 'Maps the site' } as const;

function CrawlCard() {
  const [data, setData] = useState<CrawlStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => { api.crawl().then(setData).catch((e) => setError(errorMessage(e, 'the crawler'))); }, []);
  useEffect(() => { load(); }, [load]);
  useReloadOn(['page'], load);  // pushed when the crawler finds a new or changed page
  const runNow = () => {
    setBusy(true); setError(null);
    api.crawlRun().then(setData).catch((e) => setError(errorMessage(e, 'the crawler'))).finally(() => setBusy(false));
  };
  const lastRun = data?.sources.map((s) => s.lastRun).filter(Boolean).sort().pop();
  return (
    <Card cap="crawl" title="Official pages, kept current" sub="The crawler follows official Seattle sites to their newest posts and re-reads live status pages, each on its own schedule."
      action={<button className="link" type="button" onClick={runNow} disabled={busy || data?.enabled === false}>{busy ? 'Crawling…' : 'Crawl now'}</button>}>
      {error && <p className="form-error">{error}</p>}
      {!data && !error && <div className="skeleton skeleton-sm" aria-hidden="true" />}
      {data && (
        <>
          {!data.enabled && <p className="form-error">{data.note}</p>}
          <p className="tv-stat"><b>{data.pages}</b> official pages kept · <b>{data.freshThisWeek}</b> new or changed this week{lastRun ? ` · last crawl ${relativeTime(lastRun)}` : ''}</p>
          {(data.fresh ?? []).length > 0 && (
            <ul className="tv-changes">
              {data.fresh.slice(0, 6).map((p) => (
                <li key={p.url}>
                  <a href={p.url} target="_blank" rel="noreferrer"><b>{p.title}</b></a>
                  <small> · {p.site} · {p.published ? `posted ${relativeTime(p.published)}` : `updated ${relativeTime(p.last_changed)}`}</small>
                </li>
              ))}
            </ul>
          )}
          <More label={`${(data.sources ?? []).length} official sources`}>
            <ul className="tv-monitors">
              {data.sources.map((s) => (
                <li key={s.id}>
                  <b>{s.name}</b> <span className={`tv-state is-${s.status}`}>{s.status.replace('_', ' ')}</span>
                  <br /><small>{KIND_WORD[s.kind]} every {s.cadenceMinutes >= 60 ? `${Math.round(s.cadenceMinutes / 60)} h` : `${s.cadenceMinutes} min`} · {s.pages} pages{s.lastRun ? ` · ${relativeTime(s.lastRun)}` : ''}</small>
                  <br /><small><a href={s.url} target="_blank" rel="noreferrer">{s.url}</a></small>
                  {s.error && <><br /><small className="form-error">{s.error}</small></>}
                </li>
              ))}
            </ul>
          </More>
        </>
      )}
    </Card>
  );
}

// ---------------------------------------------------------------- Monitor

function MonitorCard() {
  const [data, setData] = useState<MonitorStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const reload = useCallback(() => { api.monitor().then(setData).catch((e) => setError(errorMessage(e, 'the monitor'))); }, []);
  useEffect(() => { reload(); }, [reload]);
  useReloadOn(['page', 'news'], reload);
  const runNow = () => {
    setBusy(true); setError(null);
    api.monitorRun().then(setData).catch((e) => setError(errorMessage(e, 'the monitor'))).finally(() => setBusy(false));
  };
  const lastRun = (data?.monitors ?? []).map((m) => m.lastRun).filter(Boolean).sort().pop();
  const changes = data?.changes ?? [];
  return (
    <Card cap="monitor" title="What changed" sub="New and changed official pages from the crawler, plus news searches, flagging only what is new since the last check."
      action={<button className="link" type="button" onClick={runNow} disabled={busy || data?.enabled === false}>{busy ? 'Checking…' : 'Check now'}</button>}>
      {error && <p className="form-error">{error}</p>}
      {!data && !error && <div className="skeleton skeleton-sm" aria-hidden="true" />}
      {data && (
        <>
          {changes.length === 0
            ? <p className="ok-note">{lastRun ? 'No changes on watched sources since the baseline.' : 'Not checked yet: the first check saves a baseline.'}</p>
            : (
              <ul className="tv-changes">
                {changes.slice(0, 8).map((c) => (
                  <li key={`${c.url}-${c.at}`}>
                    <a href={c.url} target="_blank" rel="noreferrer"><b>{c.title}</b></a>
                    <small> · {c.monitor} · {relativeTime(c.at)}</small>
                    {c.excerpt && <p>{c.excerpt}</p>}
                  </li>
                ))}
              </ul>
            )}
          <p className="hint">Every {data.cadenceMinutes} min{lastRun ? `, last ${relativeTime(lastRun)}` : ''}. Changes go into the live briefing.</p>
          <More label={`Watching ${(data.monitors ?? []).length} sources`}>
            <ul className="tv-monitors">
              {(data.monitors ?? []).map((m) => (
                <li key={m.id}>
                  <b>{m.name}</b> <span className={`tv-state is-${m.status ?? 'unknown'}`}>{(m.status ?? 'watching').replace('_', ' ')}</span>
                  <br /><small>{m.kind === 'search' ? `Search “${m.query}” (max_age_hours ${m.maxAgeHours})` : (m.urls ?? []).join(', ')}</small>
                  <br /><small>Alert when: {m.alertWhen}</small>
                  {m.error && <><br /><small className="form-error">{m.error}</small></>}
                </li>
              ))}
            </ul>
          </More>
        </>
      )}
    </Card>
  );
}

export default function TavilyLive({ onAlerts }: { onAlerts: () => void }) {
  return (
    <div className="tavily tv-live-group" aria-label="Live from Tavily">
      <div className="section-title section"><span>Live from Tavily</span></div>
      <LiveFeed onAlerts={onAlerts} />
      <MonitorCard />
      <CrawlCard />
    </div>
  );
}

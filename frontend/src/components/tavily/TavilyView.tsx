// The Tavily screen: the Tavily capabilities this app uses, and how they stack.
//   Crawl    -> official pages kept current on a schedule; feeds the briefing, Monitor and List
//   Search   -> feeds the live briefing (Now), with Extract for clean page text
//   Monitor  -> watched official pages and searches; what changed feeds the briefing
//   List     -> current help centers and road closures; rows feed the briefing and open Entity profiles
//   Entity   -> a sourced profile of a help center, agency or utility
//   Rumor check -> a verdict on something people are saying, with the evidence for and against
//   Research -> a deep, cited preparedness report for where you are
// Styles: styles/tavily.css.

import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import {
  api, errorMessage, type CrawlStatus, type EntityProfile, type ListRow, type ListSlug, type MonitorStatus, type ResearchResult, type RumorCheck,
  type RumorVerdict,
  type ResearchTopic, type TavilyCapabilityKey, type TavilyList, type TavilyStatus,
} from '../../api';
import { useApp } from '../../context';
import { DEMO_START } from '../../lib/geo';
import { relativeTime } from '../../lib/format';
import { describe, linkOf } from '../../lib/live';
import { askNotify, autoSimulate, injectLocal, notifyAllowed, notifySupported, setAutoSimulate, useLive } from '../../lib/liveStore';
import { parseMarkdown, type Inline } from '../../lib/markdown';
import More from '../More';
import { Icon } from '../ui';

export const CAP_ICON: Record<TavilyCapabilityKey, string> = {
  crawl: 'map', search: 'search', monitor: 'bell', list: 'layers', entity: 'user', factcheck: 'check', research: 'info',
};
const CAP_LABEL: Record<TavilyCapabilityKey, string> = {
  crawl: 'Crawl', search: 'Search', monitor: 'Monitor', list: 'List', entity: 'Entity', factcheck: 'Rumor check', research: 'Research',
};

/** A small "Tavily <capability>" tag, used on every card here and on the briefing. */
export function CapTag({ cap, used = true }: { cap: TavilyCapabilityKey; used?: boolean }) {
  return (
    <span className={`cap-tag cap-${cap}${used ? '' : ' is-off'}`}>
      <Icon name={CAP_ICON[cap]} className="icon-sm" />Tavily {CAP_LABEL[cap]}
    </span>
  );
}

function Card({ cap, title, sub, children, action }: { cap: TavilyCapabilityKey; title: string; sub: string; children: ReactNode; action?: ReactNode }) {
  return (
    <article className={`section tv-card cap-${cap}`} aria-label={`Tavily ${CAP_LABEL[cap]}: ${title}`}>
      <div className="tv-card-head">
        <CapTag cap={cap} />
        {action}
      </div>
      <h3>{title}</h3>
      <p className="hint">{sub}</p>
      {children}
    </article>
  );
}

// ---------------------------------------------------------------- the stack

function StackHero({ status }: { status: TavilyStatus | null }) {
  return (
    <div className="section tv-hero">
      <h2>Powered by Tavily, written by Claude</h2>
      <p className="hint">Seven Tavily capabilities, stacked so each one feeds the next. The crawler keeps the data current:</p>
      <div className="tv-flow" aria-label="Crawl feeds Monitor and List">
        <div className="tv-flow-in"><CapTag cap="crawl" /></div>
        <span className="tv-arrow" aria-hidden="true">→</span>
        <div className="tv-flow-in"><CapTag cap="monitor" /><CapTag cap="list" /></div>
        <span className="tv-arrow" aria-hidden="true">→</span>
        <div className="tv-flow-out"><Icon name="shield" className="icon-sm" /><b>Safe places map</b></div>
      </div>
      <div className="tv-flow" aria-label="How the capabilities stack">
        <div className="tv-flow-in">
          <CapTag cap="crawl" /><CapTag cap="search" /><CapTag cap="monitor" /><CapTag cap="list" />
        </div>
        <span className="tv-arrow" aria-hidden="true">→</span>
        <div className="tv-flow-out"><Icon name="bolt" className="icon-sm" /><b>Live briefing</b><small>Claude {status?.model ?? 'Opus'}</small></div>
      </div>
      <div className="tv-flow" aria-label="List rows open Entity profiles">
        <div className="tv-flow-in"><CapTag cap="list" /></div>
        <span className="tv-arrow" aria-hidden="true">→</span>
        <div className="tv-flow-in"><CapTag cap="entity" /></div>
        <span className="tv-plus" aria-hidden="true">+</span>
        <div className="tv-flow-in"><CapTag cap="factcheck" /></div>
        <span className="tv-plus" aria-hidden="true">+</span>
        <div className="tv-flow-in"><CapTag cap="research" /></div>
      </div>
      {status && !status.enabled && <p className="form-error">{status.note}</p>}
      {status && (
        <More label="What each capability does here">
          <ul className="tv-caps">
            {status.capabilities.map((c) => (
              <li key={c.capability}><CapTag cap={c.capability} /> <b>{c.what}.</b> {c.here}</li>
            ))}
          </ul>
        </More>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- Live feed (pushed from GET /api/stream)

const LIVE_WORD = { off: 'Off', connecting: 'Connecting…', live: 'Live', retrying: 'Reconnecting…' } as const;
const KIND_TAG = { alert: 'Official alert', incident: 'Seattle Fire 911', page: 'Official page', news: 'News', list: 'List' } as const;

/** A pretend earthquake 1.5 km from you, run through the app as if it came from the stream (never sent anywhere). */
function testEvent(here: { lat: number; lng: number }) {
  injectLocal({
    id: -Date.now(), kind: 'alert', at: new Date().toISOString(),
    data: { id: -1, source: 'usgs', event: 'Earthquake', headline: 'M 6.2 earthquake near you', severity: 'Severe',
      urgency: 'Immediate', sender: 'Weatherproof test', bbox: [here.lng - 0.5, here.lat - 0.5, here.lng + 0.5, here.lat + 0.5],
      ended: false, reason: null, expires: null, hazard: 'earthquake', demo: true,
      simulate: { hazard: 'earthquake', at: 'point', lat: here.lat + 0.0135, lng: here.lng, size: 6.2 } },
  });
}

function LiveCard() {
  const live = useLive();
  const { location } = useApp();
  const [allowed, setAllowed] = useState(notifyAllowed());
  const [auto, setAuto] = useState(autoSimulate());
  return (
    <article className="section tv-card tv-live" aria-label="Live updates">
      <div className="tv-card-head">
        <span className={`live-state is-${live.status}`}><span className={live.status === 'live' ? 'live-dot' : 'live-dot is-offline'} aria-hidden="true" />{LIVE_WORD[live.status]}</span>
        {notifySupported() && (allowed
          ? <small className="hint">Notifications on</small>
          : Notification.permission === 'denied'
            ? <small className="form-error">Notifications blocked in browser settings</small>
            : <button className="link" type="button" onClick={() => askNotify().then(setAllowed)}>Notify me about alerts</button>)}
      </div>
      <h3>Live updates</h3>
      <p className="hint">Official alerts, 911 calls near you and new official pages arrive here the moment the server sees them. No refresh needed.
        When an alert covers you, or a fire or hazmat call is near you, you get a notification and the simulation of that event starts from where you are.</p>
      <label className="tv-check"><input type="checkbox" checked={auto} onChange={(e) => { setAuto(e.target.checked); setAutoSimulate(e.target.checked); }} /> Start the simulation automatically (after a 10 s countdown)</label>
      <button className="btn btn-secondary btn-sm" type="button" onClick={async () => { if (notifySupported() && !allowed) setAllowed(await askNotify()); testEvent(location ?? DEMO_START); }}>
        <Icon name="test" className="icon-sm" />Test an event near me
      </button>
      {!location && <p className="hint">No location set: the test uses Pike Place Market.</p>}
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

/** Reload `load` when a live event of one of these kinds arrives. */
function useReloadOn(kinds: string[], load: () => void) {
  const live = useLive();
  const top = live.events.find((e) => kinds.includes(e.kind))?.id;
  const first = useRef(true);
  useEffect(() => { if (first.current) { first.current = false; return; } if (top) load(); }, [top]); // eslint-disable-line react-hooks/exhaustive-deps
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
          {data.fresh.length > 0 && (
            <ul className="tv-changes">
              {data.fresh.slice(0, 6).map((p) => (
                <li key={p.url}>
                  <a href={p.url} target="_blank" rel="noreferrer"><b>{p.title}</b></a>
                  <small> · {p.site} · {p.published ? `posted ${relativeTime(p.published)}` : `updated ${relativeTime(p.last_changed)}`}</small>
                </li>
              ))}
            </ul>
          )}
          <More label={`${data.sources.length} official sources`}>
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
  const lastRun = data?.monitors.map((m) => m.lastRun).filter(Boolean).sort().pop();
  return (
    <Card cap="monitor" title="What changed" sub="New and changed official pages from the crawler, plus news searches, flagging only what is new since the last check."
      action={<button className="link" type="button" onClick={runNow} disabled={busy || data?.enabled === false}>{busy ? 'Checking…' : 'Check now'}</button>}>
      {error && <p className="form-error">{error}</p>}
      {!data && !error && <div className="skeleton skeleton-sm" aria-hidden="true" />}
      {data && (
        <>
          {data.changes.length === 0
            ? <p className="ok-note">{lastRun ? 'No changes on watched sources since the baseline.' : 'Not checked yet: the first check saves a baseline.'}</p>
            : (
              <ul className="tv-changes">
                {data.changes.slice(0, 8).map((c) => (
                  <li key={`${c.url}-${c.at}`}>
                    <a href={c.url} target="_blank" rel="noreferrer"><b>{c.title}</b></a>
                    <small> · {c.monitor} · {relativeTime(c.at)}</small>
                    {c.excerpt && <p>{c.excerpt}</p>}
                  </li>
                ))}
              </ul>
            )}
          <p className="hint">Every {data.cadenceMinutes} min{lastRun ? `, last ${relativeTime(lastRun)}` : ''}. Changes go into the live briefing.</p>
          <More label={`Watching ${data.monitors.length} sources`}>
            <ul className="tv-monitors">
              {data.monitors.map((m) => (
                <li key={m.id}>
                  <b>{m.name}</b> <span className={`tv-state is-${m.status}`}>{m.status.replace('_', ' ')}</span>
                  <br /><small>{m.kind === 'search' ? `Search “${m.query}” (max_age_hours ${m.maxAgeHours})` : m.urls.join(', ')}</small>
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

// ---------------------------------------------------------------- Entity

function EntityCard({ profile, onClose }: { profile: EntityProfile; onClose?: () => void }) {
  return (
    <div className="tv-entity" role="region" aria-label={`Profile: ${profile.name ?? profile.query}`}>
      <div className="tv-card-head"><CapTag cap="entity" />{onClose && <button className="link" type="button" onClick={onClose}>Close</button>}</div>
      {profile.status === 'identified' && (
        <>
          <h4>{profile.name}</h4>
          <p className="hint">{profile.type} · identified by {profile.identifiedBy}</p>
          <dl className="tv-fields">
            {profile.fields?.map((f) => (
              <div key={f.field}>
                <dt>{f.field}</dt>
                <dd>{f.field === 'website' && /^https?:/.test(f.value) ? <a href={f.value} target="_blank" rel="noreferrer">{f.value}</a> : f.value}
                  {' '}<a className="tv-src" href={f.source} target="_blank" rel="noreferrer" title={f.source}>source</a></dd>
              </div>
            ))}
          </dl>
          {profile.signals && profile.signals.length > 0 && (
            <ul className="tv-signals">{profile.signals.map((s) => <li key={s.fact}><b>{s.date}</b> {s.fact} <a className="tv-src" href={s.source} target="_blank" rel="noreferrer">source</a></li>)}</ul>
          )}
          {profile.unknown && profile.unknown.length > 0 && <p className="hint">Not stated by any page read: {profile.unknown.map((u) => u.field).join(', ')}.</p>}
        </>
      )}
      {profile.status === 'ambiguous' && (
        <>
          <p>More than one organization matches “{profile.query}”. Pick the right one:</p>
          <ul>{profile.candidates?.map((c) => <li key={c.website}><b>{c.name}</b> <a href={c.website} target="_blank" rel="noreferrer">{c.website}</a> — {c.differs_by}</li>)}</ul>
        </>
      )}
      {profile.status === 'not_found' && <p>Could not identify “{profile.query}” from the web.</p>}
    </div>
  );
}

function useEntity() {
  const [profile, setProfile] = useState<EntityProfile | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const lookup = useCallback((body: { name: string; hint?: string; website?: string }) => {
    setBusy(body.name); setError(null); setProfile(null);
    api.entity(body).then(setProfile).catch((e) => setError(errorMessage(e, 'the profile'))).finally(() => setBusy(null));
  }, []);
  return { profile, busy, error, lookup, clear: () => setProfile(null) };
}

function EntityLookup() {
  const { profile, busy, error, lookup, clear } = useEntity();
  const [name, setName] = useState('');
  return (
    <Card cap="entity" title="Who runs it?" sub="Profile a shelter, utility, agency or hospital. The name is checked against its own website before anything is filled in.">
      <form className="tv-form" onSubmit={(e) => { e.preventDefault(); if (name.trim().length > 1) lookup({ name: name.trim() }); }}>
        <input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Seattle City Light, Mary's Place" aria-label="Organization name" />
        <button className="btn btn-secondary btn-sm" type="submit" disabled={!!busy}>{busy ? 'Profiling…' : 'Profile'}</button>
      </form>
      {busy && <p className="hint">Searching, confirming the right organization, then reading its own pages…</p>}
      {error && <p className="form-error">{error}</p>}
      {profile && <EntityCard profile={profile} onClose={clear} />}
    </Card>
  );
}

// ---------------------------------------------------------------- List (rows open Entity)

const LISTS: { slug: ListSlug; label: string }[] = [
  { slug: 'help-centers', label: 'Help centers' },
  { slug: 'road-closures', label: 'Road closures' },
];

function ListCard() {
  const [slug, setSlug] = useState<ListSlug>('help-centers');
  const [data, setData] = useState<Partial<Record<ListSlug, TavilyList>>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const entity = useEntity();
  const [openRow, setOpenRow] = useState<string | null>(null);
  const load = (refresh = false) => {
    setBusy(true); setError(null);
    api.list(slug, refresh).then((l) => setData((d) => ({ ...d, [slug]: l }))).catch((e) => setError(errorMessage(e, 'the list'))).finally(() => setBusy(false));
  };
  const list = data[slug];
  const profileRow = (r: ListRow) => {
    setOpenRow(r.name);
    entity.lookup({ name: r.name, hint: [r.kind, r.address].filter(Boolean).join(', '), website: r.website });
  };
  return (
    <Card cap="list" title="Current lists" sub="One row per place, deduplicated, each with its source. Not exhaustive: it shows what the searches found."
      action={list && <button className="link" type="button" onClick={() => load(true)} disabled={busy}>Refresh</button>}>
      <div className="tv-tabs" role="tablist">
        {LISTS.map((l) => (
          <button key={l.slug} role="tab" type="button" aria-selected={slug === l.slug} className={`tv-chip${slug === l.slug ? ' is-on' : ''}`}
            onClick={() => { setSlug(l.slug); setOpenRow(null); }}>{l.label}</button>
        ))}
      </div>
      {!list && !busy && <button className="btn btn-secondary btn-sm" type="button" onClick={() => load()}>Build the list</button>}
      {busy && <p className="hint">Searching from five angles and reading the list pages… (about a minute)</p>}
      {error && <p className="form-error">{error}</p>}
      {list && (
        <>
          <p className="hint">{list.inclusion}</p>
          {list.rows.length === 0 && <p className="ok-note">Nothing matched right now.</p>}
          <ul className="tv-rows">
            {list.rows.map((r) => (
              <li key={`${r.name}|${r.address}`}>
                <div className="tv-row-main">
                  <b>{r.name}</b> <span className="tv-kind">{r.kind.replace('_', ' ')}</span>
                  {r.address && <div><small>{r.address}</small></div>}
                  {r.hours && <div><small>{r.hours}</small></div>}
                  {r.description && <div><small>{r.description}</small></div>}
                </div>
                <div className="tv-row-acts">
                  <a className="tv-src" href={r.source} target="_blank" rel="noreferrer">source</a>
                  {slug === 'help-centers' && (
                    <button className="link" type="button" onClick={() => profileRow(r)} disabled={!!entity.busy}>
                      {entity.busy === r.name ? 'Profiling…' : 'Profile'}
                    </button>
                  )}
                </div>
                {openRow === r.name && entity.error && <p className="form-error">{entity.error}</p>}
                {openRow === r.name && entity.profile && <EntityCard profile={entity.profile} onClose={() => { entity.clear(); setOpenRow(null); }} />}
              </li>
            ))}
          </ul>
          <More label={`${list.rows.length} rows, ${list.stop}, as of ${list.asOf}`}>
            <p><b>Coverage:</b> {list.coverage.note}</p>
            <p><b>Angles:</b> {list.coverage.angles.join('; ')}</p>
            <p><b>Pages read in full:</b> {list.coverage.pagesRead.length} of {list.coverage.sources} sources</p>
            {list.merged.length > 0 && <p><b>Merged:</b> {list.merged.map((m) => `${m.kept} ← ${m.folded.join(', ')}`).join('; ')}</p>}
            {list.droppedRows > 0 && <p>{list.droppedRows} row(s) without a real source were removed.</p>}
            <p><b>Likely gaps:</b> {list.coverage.likelyGaps}</p>
          </More>
        </>
      )}
    </Card>
  );
}

// ---------------------------------------------------------------- Rumor check

const VERDICT: Record<RumorVerdict, { word: string; icon: string }> = {
  true: { word: 'True', icon: 'check' }, false: { word: 'False', icon: 'alert' }, misleading: { word: 'Misleading', icon: 'alert' },
  outdated: { word: 'Outdated', icon: 'info' }, unverified: { word: 'Unverified', icon: 'info' },
};
const STANCE = { supports: 'Supports', contradicts: 'Contradicts', context: 'Context' } as const;
const RUMOR_EXAMPLES = ['The West Seattle Bridge is closed', 'Tap water in Seattle is unsafe to drink', 'Seattle libraries are open as cooling centers today'];

function RumorCard() {
  const { location } = useApp();
  const [claim, setClaim] = useState('');
  const [result, setResult] = useState<RumorCheck | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = (text: string) => {
    const c = text.trim();
    if (c.length < 8) { setError('Type a little more: what did you hear?'); return; }
    setClaim(c); setBusy(true); setError(null); setResult(null);
    api.rumorCheck(c, location ?? undefined).then(setResult).catch((e) => setError(errorMessage(e, 'the rumor check'))).finally(() => setBusy(false));
  };
  const v = result ? VERDICT[result.verdict] : null;
  return (
    <Card cap="factcheck" title="Heard something? Check it" sub="Checks a claim against official alerts, official pages the crawler keeps current, and the web. True or false needs an official source or two independent sites.">
      <form className="tv-form" onSubmit={(e) => { e.preventDefault(); run(claim); }}>
        <input className="input" value={claim} maxLength={300} onChange={(e) => setClaim(e.target.value)} placeholder="e.g. I-5 is closed at the ship canal" aria-label="What did you hear?" />
        <button className="btn btn-secondary btn-sm" type="submit" disabled={busy}>{busy ? 'Checking…' : 'Check'}</button>
      </form>
      {!result && !busy && (
        <div className="tv-tabs">{RUMOR_EXAMPLES.map((ex) => <button key={ex} type="button" className="tv-chip" onClick={() => run(ex)}>{ex}</button>)}</div>
      )}
      {busy && <p className="hint">Reading official alerts and pages, searching news and the web, then weighing the evidence…</p>}
      {busy && <div className="skeleton skeleton-sm" aria-hidden="true" />}
      {error && <p className="form-error">{error}</p>}
      {result && v && (
        <div className={`tv-rumor is-${result.verdict}`} role="region" aria-label={`Verdict: ${v.word}`}>
          <p className="tv-verdict"><Icon name={v.icon} className="icon-sm" /><b>{v.word}</b><span>“{result.claim}”</span></p>
          <p>{result.summary}</p>
          <p><b>What to do:</b> {result.whatToDo}</p>
          {result.downgraded && <p className="hint">{result.downgraded}</p>}
          <p className="hint">{result.grounding.independentSites} independent site{result.grounding.independentSites === 1 ? '' : 's'} take a side
            {' '}({result.grounding.official} official) · {result.grounding.sourcesRead} sources read
            {result.stack.alerts ? ` · ${result.stack.alerts} active alerts` : ''}{result.stack.crawled ? ` · ${result.stack.crawled} crawled official pages` : ''}
            {result.cached ? ' · cached' : ''}</p>
          {result.evidence.length > 0 && (
            <ul className="tv-evidence">
              {result.evidence.map((e, i) => (
                <li key={`${e.url}-${i}`} className={`is-${e.stance}`}>
                  <span className="tv-kind">{STANCE[e.stance]}</span>{e.official && <span className="tv-kind is-official">Official</span>}{' '}
                  “{e.quote}”{' '}
                  {e.url ? <a className="tv-src" href={e.url} target="_blank" rel="noreferrer" title={e.title}>{e.site || 'source'}</a> : <small>{e.site}</small>}
                  {e.published && <small> · {relativeTime(e.published)}</small>}
                </li>
              ))}
            </ul>
          )}
          {result.note && <p className="hint">{result.note}</p>}
          <button className="link" type="button" onClick={() => { setResult(null); setClaim(''); }}>Check something else</button>
        </div>
      )}
    </Card>
  );
}

// ---------------------------------------------------------------- Research

const TOPICS: { topic: ResearchTopic; label: string }[] = [
  { topic: 'earthquake', label: 'Earthquake' }, { topic: 'heat', label: 'Heat' }, { topic: 'smoke', label: 'Smoke' },
  { topic: 'outage', label: 'Power outage' }, { topic: 'flood', label: 'Flood' }, { topic: 'winter_storm', label: 'Snow and ice' },
];

function InlineParts({ parts, sources }: { parts: Inline[]; sources: { url: string }[] }) {
  return (
    <>
      {parts.map((p, i) => {
        if (p.t === 'bold') return <b key={i}>{p.v}</b>;
        if (p.t === 'link') return <a key={i} href={p.href} target="_blank" rel="noreferrer">{p.v}</a>;
        if (p.t === 'cite') {
          const src = sources[p.n - 1];
          return src ? <a key={i} className="tv-cite" href={src.url} target="_blank" rel="noreferrer">[{p.n}]</a> : <sup key={i}>[{p.n}]</sup>;
        }
        return <span key={i}>{p.v}</span>;
      })}
    </>
  );
}

function Report({ result }: { result: ResearchResult }) {
  const sources = result.sources ?? [];
  const blocks = parseMarkdown(result.content ?? '');
  return (
    <div className="tv-report">
      {blocks.map((b, i) => {
        if (b.t === 'h') { const H = (`h${b.level + 2}`) as 'h3' | 'h4' | 'h5'; return <H key={i}><InlineParts parts={b.parts} sources={sources} /></H>; }
        if (b.t === 'p') return <p key={i}><InlineParts parts={b.parts} sources={sources} /></p>;
        const L = b.t;
        return <L key={i}>{b.items.map((it, j) => <li key={j}><InlineParts parts={it} sources={sources} /></li>)}</L>;
      })}
      {sources.length > 0 && (
        <More label={`${sources.length} sources`}>
          <ol className="tv-sources">{sources.map((s) => <li key={s.url}><a href={s.url} target="_blank" rel="noreferrer">{s.title}</a></li>)}</ol>
        </More>
      )}
    </div>
  );
}

function ResearchCard() {
  const { location } = useApp();
  const here = location ?? { lat: DEMO_START.lat, lng: DEMO_START.lng };
  const [topic, setTopic] = useState<ResearchTopic | null>(null);
  const [deep, setDeep] = useState(false);
  const [result, setResult] = useState<ResearchResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [startedAt, setStartedAt] = useState(0);
  const poll = useRef<number | null>(null);
  useEffect(() => () => { if (poll.current) window.clearTimeout(poll.current); }, []);

  const start = (t: ResearchTopic) => {
    if (poll.current) window.clearTimeout(poll.current);
    setTopic(t); setResult(null); setError(null); setStartedAt(Date.now());
    api.researchStart(t, here.lat, here.lng, deep ? 'pro' : 'mini').then((s) => {
      const tick = () => api.research(s.requestId).then((r) => {
        setResult(r);
        if (r.status === 'failed') setError(r.error ?? 'The research task failed.');
        else if (r.status !== 'completed') poll.current = window.setTimeout(tick, 5000);
      }).catch((e) => setError(errorMessage(e, 'the research report')));
      tick();
    }).catch((e) => setError(errorMessage(e, 'the research report')));
  };
  const running = topic && !error && result?.status !== 'completed';
  return (
    <Card cap="research" title="Get ready: a cited report" sub="Deep research across official sources for where you are, building on the alerts already active here.">
      <div className="tv-tabs">
        {TOPICS.map((t) => (
          <button key={t.topic} type="button" className={`tv-chip${topic === t.topic ? ' is-on' : ''}`} onClick={() => start(t.topic)} disabled={!!running}>{t.label}</button>
        ))}
      </div>
      <label className="tv-check"><input type="checkbox" checked={deep} onChange={(e) => setDeep(e.target.checked)} disabled={!!running} /> Deeper research (pro, multi-agent, slower)</label>
      {running && <p className="hint">Researching… {Math.round((Date.now() - startedAt) / 1000)}s. Reports take one to a few minutes.</p>}
      {running && <div className="skeleton" aria-hidden="true" />}
      {error && <p className="form-error">{error}</p>}
      {result?.status === 'completed' && <Report result={result} />}
    </Card>
  );
}

// ---------------------------------------------------------------- the screen

export default function TavilyView() {
  const [status, setStatus] = useState<TavilyStatus | null>(null);
  useEffect(() => {
    const c = new AbortController();
    api.tavilyStatus(c.signal).then(setStatus).catch(() => undefined);
    return () => c.abort();
  }, []);
  return (
    <section aria-label="Tavily" className="tavily">
      <StackHero status={status} />
      <LiveCard />
      <CrawlCard />
      <MonitorCard />
      <ListCard />
      <EntityLookup />
      <RumorCard />
      <ResearchCard />
    </section>
  );
}

// Shared pieces of the Tavily features: the capability tags and cards, Entity profiles, Rumor check verdicts and Lists.
// Used by Now (live: Crawl, Monitor), Ask Tavily (Rumor check, Entity, List, Research) and Safe places. Styles: styles/tavily.css.

import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { api, errorMessage, isRefusal, type EntityProfile, type ListRow, type ListSlug, type RumorCheck, type RumorVerdict, type TavilyCapabilityKey, type TavilyList, type TavilyStatus } from '../../api';
import { relativeTime } from '../../lib/format';
import { useLive } from '../../lib/liveStore';
import More from '../More';
import { Icon } from '../ui';

export const CAP_ICON: Record<TavilyCapabilityKey, string> = {
  crawl: 'map', search: 'search', monitor: 'bell', list: 'layers', entity: 'user', factcheck: 'check', research: 'info',
};
export const CAP_LABEL: Record<TavilyCapabilityKey, string> = {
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

export function Card({ cap, title, sub, children, action }: { cap: TavilyCapabilityKey; title: string; sub: string; children: ReactNode; action?: ReactNode }) {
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

/** Reload `load` when a live event of one of these kinds arrives. */
export function useReloadOn(kinds: string[], load: () => void) {
  const live = useLive();
  const top = live.events.find((e) => kinds.includes(e.kind))?.id;
  const first = useRef(true);
  useEffect(() => { if (first.current) { first.current = false; return; } if (top) load(); }, [top]); // eslint-disable-line react-hooks/exhaustive-deps
}

// ---------------------------------------------------------------- how the capabilities stack

export function StackHero({ status }: { status: TavilyStatus | null }) {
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

// ---------------------------------------------------------------- Entity

export function EntityCard({ profile, onClose }: { profile: EntityProfile; onClose?: () => void }) {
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

export function useEntity() {
  const [profile, setProfile] = useState<EntityProfile | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const lookup = useCallback((body: { name: string; hint?: string; website?: string }) => {
    setBusy(body.name); setError(null); setProfile(null);
    api.entity(body).then((r) => (isRefusal(r) ? setError(r.reply) : setProfile(r))).catch((e) => setError(errorMessage(e, 'the profile'))).finally(() => setBusy(null));
  }, []);
  return { profile, busy, error, lookup, clear: () => setProfile(null) };
}

// ---------------------------------------------------------------- List

export const LISTS: { slug: ListSlug; label: string }[] = [
  { slug: 'help-centers', label: 'Help centers' },
  { slug: 'road-closures', label: 'Road closures' },
];

/** A built Tavily List: one row per place with its source; help-center rows open an Entity profile. */
export function ListResult({ list }: { list: TavilyList }) {
  const slug = list.slug;
  const entity = useEntity();
  const [openRow, setOpenRow] = useState<string | null>(null);
  const profileRow = (r: ListRow) => {
    setOpenRow(r.name);
    entity.lookup({ name: r.name, hint: [r.kind, r.address].filter(Boolean).join(', '), website: r.website });
  };
  return (
    <div className="tv-list">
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
    </div>
  );
}

// ---------------------------------------------------------------- Rumor check

const VERDICT: Record<RumorVerdict, { word: string; icon: string }> = {
  true: { word: 'True', icon: 'check' }, false: { word: 'False', icon: 'alert' }, misleading: { word: 'Misleading', icon: 'alert' },
  outdated: { word: 'Outdated', icon: 'info' }, unverified: { word: 'Unverified', icon: 'info' },
};
const STANCE = { supports: 'Supports', contradicts: 'Contradicts', context: 'Context' } as const;
export const RUMOR_EXAMPLES = ['The West Seattle Bridge is closed', 'Tap water in Seattle is unsafe to drink', 'Seattle libraries are open as cooling centers today'];

/** The verdict on a rumor, with the evidence for and against (Tavily Search + Extract, crawled pages, alerts; Claude judges). */
export function RumorResult({ result }: { result: RumorCheck }) {
  const v = VERDICT[result.verdict];
  return (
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
    </div>
  );
}

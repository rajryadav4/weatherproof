// Ask Tavily: one place for every question to the web. Talk or type; pick what kind of answer you want:
//   Ask           Claude answers with live tools (official alerts, the outlook, safe places, Tavily web search) and can
//                 hand back a place to walk to, which opens turn-by-turn directions.
//   Check a rumor Tavily Rumor check: a verdict on something people are saying, with the evidence for and against.
//   Who runs it?  Tavily Entity: a sourced profile of a shelter, utility, agency or hospital.
//   Lists         Tavily List: open help centers and current road closures, one row per place, each with its source.
//   Deep research Tavily Research: a cited report from many sources (about a minute).
// Every answer lands in the same conversation. Live Tavily updates (Crawl, Monitor) are on Now.
// Every mode is kept on Weatherproof's subject by the server's topic guard (backend/app/guard.py): an off-topic
// question comes back as a refusal, shown as a friendly note with example questions to tap.

import { useEffect, useRef, useState } from 'react';
import {
  api, errorMessage, isRefusal, type AskTurn, type EntityProfile, type ListSlug, type NavigateAction, type Refusal, type RumorCheck, type TavilyCapabilityKey,
  type TavilyList, type TavilyStatus,
} from '../../api';
import { useApp } from '../../context';
import { canListen, canSpeak, hush, listen, say } from '../../lib/voice';
import { speechLang, useLang } from '../../lib/lang';
import More from '../More';
import { CapTag, EntityCard, LISTS, ListResult, RUMOR_EXAMPLES, RumorResult, StackHero } from '../tavily/parts';
import { Icon } from '../ui';
import TavilyLive from '../briefing/TavilyLive';
import { HELPS_WITH } from '../../lib/refusal';
import Rich from './Rich';

type Mode = 'ask' | 'rumor' | 'entity' | 'list' | 'research';

interface Msg extends AskTurn {
  id: number; actions?: NavigateAction[]; sources?: { title: string; url: string }[]; error?: boolean; pending?: boolean;
  cap?: TavilyCapabilityKey; rumor?: RumorCheck; entity?: EntityProfile; list?: TavilyList;
  /** Example questions under a topic-guard refusal. */
  examples?: string[];
}

const MODES: { mode: Mode; label: string; cap: TavilyCapabilityKey; placeholder: string; hint: string; starters: string[] }[] = [
  { mode: 'ask', label: 'Ask', cap: 'search', placeholder: 'Ask anything…',
    hint: 'Storms, heat, smoke, outages, closures or where to go. Claude answers from official feeds and Tavily web search.',
    starters: ['Is there any storm or heat warning near me?', 'Are there power outages in Seattle right now?',
      'Take me to the nearest safe place for an earthquake', 'Where can I find a cooling center today?'] },
  { mode: 'rumor', label: 'Check a rumor', cap: 'factcheck', placeholder: 'What did you hear?',
    hint: 'A verdict from official alerts, official pages and the web. True or false needs an official source or two independent sites.',
    starters: RUMOR_EXAMPLES },
  { mode: 'entity', label: 'Who runs it?', cap: 'entity', placeholder: 'A shelter, utility, agency or hospital',
    hint: 'A sourced profile. The name is checked against its own website before anything is filled in.',
    starters: ['Seattle City Light', "Mary's Place", 'Seattle Office of Emergency Management'] },
  { mode: 'list', label: 'Lists', cap: 'list', placeholder: '',
    hint: 'One row per place, deduplicated, each with its source. Building a list takes about a minute.', starters: [] },
  { mode: 'research', label: 'Deep research', cap: 'research', placeholder: 'What should Tavily research?',
    hint: 'A cited report from many sources by Tavily Research. Takes about a minute.',
    starters: ['How ready is my neighborhood for a major earthquake?', 'How do I prepare for wildfire smoke in Seattle?',
      'How do I get through a multi-day power outage here?'] },
];
const BY_MODE = Object.fromEntries(MODES.map((m) => [m.mode, m])) as Record<Mode, (typeof MODES)[number]>;

let seq = 0;

export default function AskView({ onNavigate, onAlerts }: { onNavigate: (a: NavigateAction) => void; onAlerts: () => void }) {
  const { location } = useApp();
  const lang = useLang();
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [hearing, setHearing] = useState<string | null>(null);
  const [speakOn, setSpeakOn] = useState(false);
  const [voiceErr, setVoiceErr] = useState<string | null>(null);
  const [mode, setMode] = useState<Mode>('ask');
  const [status, setStatus] = useState<TavilyStatus | null>(null);
  const stopped = useRef(false);
  const ear = useRef<{ stop: () => void; cancel: () => void } | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const m = BY_MODE[mode];

  useEffect(() => { end.current?.scrollIntoView({ block: 'end', behavior: 'smooth' }); }, [msgs, busy]);
  useEffect(() => () => { stopped.current = true; ear.current?.cancel(); hush(); }, []);
  useEffect(() => {
    const c = new AbortController();
    api.tavilyStatus(c.signal).then(setStatus).catch(() => undefined);
    return () => c.abort();
  }, []);

  const add = (msg: Omit<Msg, 'id'>) => { const id = ++seq; setMsgs((l) => [...l, { id, ...msg }]); return id; };
  const update = (id: number, patch: Partial<Msg>) => setMsgs((l) => l.map((x) => (x.id === id ? { ...x, ...patch } : x)));

  // Deep research: Tavily Research gathers and weighs many sources and writes a cited report (about a minute).
  const research = async (question: string) => {
    const id = add({ role: 'assistant', text: 'Researching with Tavily… this takes about a minute.', cap: 'research', pending: true });
    try {
      const started = await api.startResearch(question);
      if (isRefusal(started)) { update(id, { text: started.reply, examples: started.examples, cap: undefined, pending: false }); return; }
      const rid = started.id;
      for (let i = 0; i < 60 && !stopped.current; i++) {
        await new Promise((r) => setTimeout(r, 5000));
        const r = await api.research(rid);
        if (r.status === 'completed') { update(id, { text: r.report || 'The research finished without a report.', sources: r.sources, pending: false }); return; }
        if (r.status === 'failed') { update(id, { text: `The research failed: ${r.error ?? 'unknown error'}.`, error: true, pending: false }); return; }
      }
      update(id, { text: 'The research is taking too long. Try a narrower question.', error: true, pending: false });
    } catch (e) {
      update(id, { text: errorMessage(e, 'Research'), error: true, pending: false });
    }
  };

  /** One Tavily tool call shown as a pending answer, then its result (or the error). */
  const tool = async <T,>(cap: TavilyCapabilityKey, working: string, what: string, call: () => Promise<T | Refusal>, done: (r: T) => Partial<Msg>) => {
    const id = add({ role: 'assistant', text: working, cap, pending: true });
    try {
      const r = await call();
      update(id, isRefusal(r) ? { pending: false, cap: undefined, text: r.reply, examples: r.examples } : { pending: false, ...done(r) });
    } catch (e) {
      update(id, { text: errorMessage(e, what), error: true, pending: false });
    }
  };

  const send = async (raw: string, spoken = false, as: Mode = mode) => {
    const message = raw.trim();
    if (!message || busy) return;
    const mode = as;
    const m = BY_MODE[mode];
    if (mode === 'rumor' && message.length < 8) { setVoiceErr('Type a little more: what did you hear?'); return; }
    setVoiceErr(null);
    const history: AskTurn[] = msgs.filter((x) => !x.error && !x.cap && !x.examples).map(({ role, text: t }) => ({ role, text: t }));
    add({ role: 'user', text: message, cap: mode === 'ask' ? undefined : m.cap });
    setText('');
    setBusy(true);
    try {
      if (mode === 'research') await research(message);
      else if (mode === 'rumor') {
        await tool('factcheck', 'Reading official alerts and pages, searching news and the web, then weighing the evidence…', 'the rumor check',
          () => api.rumorCheck(message, location ?? undefined),
          (r) => ({ text: `${r.verdict}: ${r.summary}`, rumor: r }));
      } else if (mode === 'entity') {
        await tool('entity', 'Searching, confirming the right organization, then reading its own pages…', 'the profile',
          () => api.entity({ name: message }), (r) => ({ text: r.name ?? r.query, entity: r }));
      } else {
        const r = await api.ask({ message, history, lang, ...(location ? { lat: location.lat, lng: location.lng } : {}) });
        add({ role: 'assistant', text: r.reply, actions: r.actions, sources: r.sources, examples: r.refused ? r.examples : undefined });
        if (speakOn || spoken) say(r.reply, undefined, speechLang(lang));
      }
    } catch (e) {
      add({ role: 'assistant', text: errorMessage(e, 'Ask'), error: true });
    } finally {
      setBusy(false);
    }
  };

  const openList = async (slug: ListSlug, label: string) => {
    if (busy) return;
    add({ role: 'user', text: `List: ${label}`, cap: 'list' });
    setBusy(true);
    await tool('list', 'Searching from five angles and reading the list pages… (about a minute)', 'the list',
      () => api.list(slug), (r) => ({ text: r.title, list: r }));
    setBusy(false);
  };

  const mic = () => {
    setVoiceErr(null);
    if (ear.current) { ear.current.stop(); return; }
    setHearing('');
    ear.current = listen({
      onText: (t) => setHearing(t),
      onDone: (t) => { ear.current = null; setHearing(null); if (t) void send(t, true); },
      onError: (msg) => { ear.current = null; setHearing(null); setVoiceErr(msg); },
      lang: speechLang(lang),
    });
    if (!ear.current) setHearing(null);
  };

  const listButtons = (
    <div className="chat-chips">
      {LISTS.map((l) => (
        <button key={l.slug} className="quick-btn" type="button" disabled={busy} onClick={() => void openList(l.slug, l.label)}>
          <Icon name="layers" className="icon-sm" />{l.slug === 'help-centers' ? 'Open help centers and shelters' : 'Current road closures'}
        </button>
      ))}
    </div>
  );

  return (
    <section aria-label="Ask Tavily" className="ask tavily">
      <div className="section fold-list">
        <details className="fold-card is-note" open>
          <summary>
            <span className="fold-dot" aria-hidden="true" />
            <span className="fold-text"><b>Live updates from the web</b><small>What Tavily just found on official pages and in the news</small></span>
            <Icon name="chevron" className="icon-sm fold-chev" />
          </summary>
          <div className="fold-body"><TavilyLive onAlerts={onAlerts} /></div>
        </details>
      </div>
      <div className="section ask-head">
        <div className="ask-modes" role="tablist" aria-label="What kind of answer">
          {MODES.map((x) => (
            <button key={x.mode} role="tab" type="button" aria-selected={mode === x.mode} className={`tv-chip cap-${x.cap}${mode === x.mode ? ' is-on' : ''}`}
              onClick={() => { setMode(x.mode); setVoiceErr(null); }}>{x.label}</button>
          ))}
        </div>
        <p className="hint" style={{ margin: 0 }}>
          <CapTag cap={m.cap} /> {m.hint}{mode === 'ask' || mode === 'rumor' ? (location ? ' Answers use your location.' : ' Set your location for local answers.') : ''}
        </p>
        <More label="What I can help with">
          <p className="hint" style={{ margin: '0 0 4px' }}>Ask Tavily answers questions about staying safe in Seattle and King County:</p>
          <ul className="ask-helps">{HELPS_WITH.map((h) => <li key={h}>{h}</li>)}</ul>
          <p className="hint" style={{ margin: '4px 0 0' }}>Other questions (coding, homework, trivia, politics, personal medical, legal or money advice) get a short note instead of an answer. In danger, call 911.</p>
        </More>
        {canSpeak() && mode === 'ask' && (
          <button className="btn btn-ghost btn-sm" type="button" aria-pressed={speakOn} onClick={() => { if (speakOn) hush(); setSpeakOn(!speakOn); }}>
            <Icon name={speakOn ? 'volume' : 'mute'} className="icon-sm" />{speakOn ? 'Reading answers aloud' : 'Read answers aloud'}
          </button>
        )}
      </div>

      <div className="section chat" aria-live="polite">
        {msgs.length === 0 && mode !== 'list' && (
          <div className="chat-chips">
            {m.starters.map((q) => <button key={q} className="quick-btn" type="button" onClick={() => void send(q)}>{q}</button>)}
          </div>
        )}
        {msgs.length === 0 && mode === 'list' && listButtons}
        {msgs.map((x) => (
          <div key={x.id} className={`chat-msg chat-${x.role}${x.error ? ' chat-error' : ''}${x.examples ? ' chat-refusal' : ''}${x.cap === 'research' && x.role === 'assistant' ? ' chat-research' : ''}${x.rumor || x.entity || x.list ? ' chat-tool' : ''}`}>
            {x.cap && x.role === 'assistant' && <span className="research-tag"><CapTag cap={x.cap} />{x.pending ? ' · working' : ''}</span>}
            {x.rumor ? <RumorResult result={x.rumor} />
              : x.entity ? <EntityCard profile={x.entity} />
                : x.list ? <ListResult list={x.list} />
                  : x.examples ? <p><Icon name="info" className="icon-sm" /> {x.text}</p>
                    : x.role === 'assistant' && !x.error && !x.pending ? <Rich text={x.text} /> : <p>{x.text}</p>}
            {x.examples && x.examples.length > 0 && (
              <div className="chat-chips" aria-label="Try one of these">
                {x.examples.map((q) => (
                  <button key={q} className="quick-btn" type="button" disabled={busy} onClick={() => { setMode('ask'); void send(q, false, 'ask'); }}>{q}</button>
                ))}
              </div>
            )}
            {x.pending && <div className="skeleton skeleton-sm" aria-hidden="true" />}
            {x.actions?.map((a) => (
              <button key={`${a.lat},${a.lng}`} className="btn btn-primary btn-sm" type="button" onClick={() => onNavigate(a)}>
                <Icon name="nav" className="icon-sm" />Navigate to {a.name}
              </button>
            ))}
            {x.sources && x.sources.length > 0 && (
              <div className="ask-sources">
                {x.sources.map((s) => <a key={s.url} href={s.url} target="_blank" rel="noreferrer">{s.title}</a>)}
              </div>
            )}
          </div>
        ))}
        {busy && mode === 'ask' && <div className="chat-msg chat-assistant chat-typing" aria-label="Weatherproof is thinking"><span /><span /><span /></div>}
        {hearing !== null && <div className="chat-msg chat-user ask-hearing"><p>{hearing || 'Listening…'}</p></div>}
        <div ref={end} />
      </div>

      {mode === 'list' ? (
        msgs.length > 0 && <div className="section">{listButtons}</div>
      ) : (
        <form className="section chat-form" onSubmit={(e) => { e.preventDefault(); void send(text); }}>
          {canListen() && (
            <button className={`btn btn-secondary ask-mic${hearing !== null ? ' is-on' : ''}`} type="button" onClick={mic}
              aria-label={hearing !== null ? 'Stop listening' : 'Ask by voice'} title={hearing !== null ? 'Stop listening' : 'Ask by voice'}>
              <Icon name={hearing !== null ? 'micoff' : 'mic'} />
            </button>
          )}
          <input className="input" value={text} maxLength={mode === 'rumor' ? 300 : mode === 'entity' ? 120 : undefined}
            onChange={(e) => setText(e.target.value)} placeholder={m.placeholder} aria-label={m.placeholder} disabled={busy} />
          <button className="btn btn-primary" type="submit" disabled={busy || !text.trim()} aria-label="Send"><Icon name="send" /></button>
        </form>
      )}
      {voiceErr && <p className="form-error section">{voiceErr}</p>}
      <div className="section">
        <More label="How Tavily powers this app">
          <StackHero status={status} />
        </More>
        <p className="hint">Answers by Claude using official feeds and Tavily. In danger, call 911.</p>
      </div>
    </section>
  );
}

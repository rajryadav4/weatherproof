// Ask: talk or type to Weatherproof. Claude answers with live tools (official alerts, the outlook, safe places,
// Tavily web search) and can hand back a place to walk to, which opens turn-by-turn directions.

import { useEffect, useRef, useState } from 'react';
import { api, errorMessage, type AskTurn, type NavigateAction } from '../../api';
import { useApp } from '../../context';
import { canListen, canSpeak, hush, listen, say } from '../../lib/voice';
import { speechLang, useLang } from '../../lib/lang';
import { Icon } from '../ui';
import Rich from './Rich';

interface Msg extends AskTurn { id: number; actions?: NavigateAction[]; sources?: { title: string; url: string }[]; error?: boolean; research?: boolean; pending?: boolean }

const STARTERS = [
  'Is there any storm or heat warning near me?',
  'Are there power outages in Seattle right now?',
  'Take me to the nearest safe place for an earthquake',
  'Where can I find a cooling center today?',
];

let seq = 0;

export default function AskView({ onNavigate }: { onNavigate: (a: NavigateAction) => void }) {
  const { location } = useApp();
  const lang = useLang();
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [hearing, setHearing] = useState<string | null>(null);
  const [speakOn, setSpeakOn] = useState(false);
  const [voiceErr, setVoiceErr] = useState<string | null>(null);
  const [deep, setDeep] = useState(false);
  const stopped = useRef(false);
  const ear = useRef<{ stop: () => void; cancel: () => void } | null>(null);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => { end.current?.scrollIntoView({ block: 'end', behavior: 'smooth' }); }, [msgs, busy]);
  useEffect(() => () => { stopped.current = true; ear.current?.cancel(); hush(); }, []);

  // Deep dive: Tavily Research gathers and weighs many sources and writes a cited report (about a minute).
  const research = async (question: string) => {
    const id = ++seq;
    setMsgs((l) => [...l, { id, role: 'assistant', text: 'Researching with Tavily… this takes about a minute.', research: true, pending: true }]);
    const update = (m: Partial<Msg>) => setMsgs((l) => l.map((x) => (x.id === id ? { ...x, ...m } : x)));
    try {
      const { id: rid } = await api.startResearch(question);
      for (let i = 0; i < 60 && !stopped.current; i++) {
        await new Promise((r) => setTimeout(r, 5000));
        const r = await api.research(rid);
        if (r.status === 'completed') { update({ text: r.report || 'The research finished without a report.', sources: r.sources, pending: false }); return; }
        if (r.status === 'failed') { update({ text: `The research failed: ${r.error ?? 'unknown error'}.`, error: true, pending: false }); return; }
      }
      update({ text: 'The research is taking too long. Try a narrower question.', error: true, pending: false });
    } catch (e) {
      update({ text: errorMessage(e, 'Research'), error: true, pending: false });
    }
  };

  const send = async (raw: string, spoken = false) => {
    const message = raw.trim();
    if (!message || busy) return;
    if (deep) {
      setMsgs((l) => [...l, { id: ++seq, role: 'user', text: message }]);
      setText('');
      setBusy(true);
      await research(message);
      setBusy(false);
      return;
    }
    const history: AskTurn[] = msgs.filter((m) => !m.error).map(({ role, text: t }) => ({ role, text: t }));
    setMsgs((l) => [...l, { id: ++seq, role: 'user', text: message }]);
    setText('');
    setBusy(true);
    try {
      const r = await api.ask({ message, history, lang, ...(location ? { lat: location.lat, lng: location.lng } : {}) });
      setMsgs((l) => [...l, { id: ++seq, role: 'assistant', text: r.reply, actions: r.actions, sources: r.sources }]);
      if (speakOn || spoken) say(r.reply, undefined, speechLang(lang));
    } catch (e) {
      setMsgs((l) => [...l, { id: ++seq, role: 'assistant', text: errorMessage(e, 'Ask'), error: true }]);
    } finally {
      setBusy(false);
    }
  };

  const mic = () => {
    setVoiceErr(null);
    if (ear.current) { ear.current.stop(); return; }
    setHearing('');
    ear.current = listen({
      onText: (t) => setHearing(t),
      onDone: (t) => { ear.current = null; setHearing(null); if (t) void send(t, true); },
      onError: (m) => { ear.current = null; setHearing(null); setVoiceErr(m); },
      lang: speechLang(lang),
    });
    if (!ear.current) setHearing(null);
  };

  return (
    <section aria-label="Ask Weatherproof" className="ask">
      <div className="section ask-head">
        <p className="hint" style={{ margin: 0 }}>
          Ask about storms, heat, smoke, outages, closures or where to go. {location ? 'Answers use your location.' : 'Set your location for local answers.'}
        </p>
        <label className="deep-toggle">
          <input type="checkbox" checked={deep} onChange={(e) => setDeep(e.target.checked)} />
          <span><b>Deep dive</b> · a cited research report by Tavily Research (about a minute)</span>
        </label>
        {canSpeak() && (
          <button className="btn btn-ghost btn-sm" type="button" aria-pressed={speakOn} onClick={() => { if (speakOn) hush(); setSpeakOn(!speakOn); }}>
            <Icon name={speakOn ? 'volume' : 'mute'} className="icon-sm" />{speakOn ? 'Reading answers aloud' : 'Read answers aloud'}
          </button>
        )}
      </div>

      <div className="section chat" aria-live="polite">
        {msgs.length === 0 && (
          <div className="chat-chips">
            {STARTERS.map((q) => <button key={q} className="quick-btn" type="button" onClick={() => void send(q)}>{q}</button>)}
          </div>
        )}
        {msgs.map((m) => (
          <div key={m.id} className={`chat-msg chat-${m.role}${m.error ? ' chat-error' : ''}${m.research ? ' chat-research' : ''}`}>
            {m.research && <span className="research-tag">{m.pending ? 'Tavily Research · working' : 'Tavily Research report'}</span>}
            {m.role === 'assistant' && !m.error ? <Rich text={m.text} /> : <p>{m.text}</p>}
            {m.actions?.map((a) => (
              <button key={`${a.lat},${a.lng}`} className="btn btn-primary btn-sm" type="button" onClick={() => onNavigate(a)}>
                <Icon name="nav" className="icon-sm" />Navigate to {a.name}
              </button>
            ))}
            {m.sources && m.sources.length > 0 && (
              <div className="ask-sources">
                {m.sources.map((s) => <a key={s.url} href={s.url} target="_blank" rel="noreferrer">{s.title}</a>)}
              </div>
            )}
          </div>
        ))}
        {busy && <div className="chat-msg chat-assistant chat-typing" aria-label="Weatherproof is thinking"><span /><span /><span /></div>}
        {hearing !== null && <div className="chat-msg chat-user ask-hearing"><p>{hearing || 'Listening…'}</p></div>}
        <div ref={end} />
      </div>

      <form className="section chat-form" onSubmit={(e) => { e.preventDefault(); void send(text); }}>
        {canListen() && (
          <button className={`btn btn-secondary ask-mic${hearing !== null ? ' is-on' : ''}`} type="button" onClick={mic}
            aria-label={hearing !== null ? 'Stop listening' : 'Ask by voice'} title={hearing !== null ? 'Stop listening' : 'Ask by voice'}>
            <Icon name={hearing !== null ? 'micoff' : 'mic'} />
          </button>
        )}
        <input className="input" value={text} onChange={(e) => setText(e.target.value)} placeholder={deep ? 'What should Tavily research?' : 'Ask anything…'} aria-label="Your question" disabled={busy} />
        <button className="btn btn-primary" type="submit" disabled={busy || !text.trim()} aria-label="Send"><Icon name="send" /></button>
      </form>
      {voiceErr && <p className="form-error section">{voiceErr}</p>}
      <p className="hint section">Answers by Claude using official feeds and Tavily web search. In danger, call 911.</p>
    </section>
  );
}

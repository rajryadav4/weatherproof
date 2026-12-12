// Plan: your saved households. Each one has its home pinned on the map. "Make our plan" measures the home's risks from
// official data (hazard zones covering it, exposure scores, elevation, alerts, outlook), researches the neighborhood
// with Tavily, and Claude ranks the probable threats with evidence and writes the household plan. Saved on this device.

import { useEffect, useState } from 'react';
import type { LiveMarker } from '../../lib/map/controller';
import { api, errorMessage, type HouseholdBody, type HouseholdPlan, type PlanPlace } from '../../api';
import { useApp } from '../../context';
import { useLang } from '../../lib/lang';
import { formatDistance } from '../../lib/format';
import { loadContacts, newId, readJson, writeJson } from '../../lib/storage';
import { cleanPhone } from '../../lib/walk';
import { Icon } from '../ui';

interface Saved extends Omit<HouseholdBody, 'lat' | 'lng' | 'lang' | 'contacts'> {
  id: string; lat: number | null; lng: number | null; plan: HouseholdPlan | null;
}
const KEY = 'weatherproof.households.v2';
const blank = (): Saved => ({ id: newId(), name: 'Our household', adults: 1, children: 0, older_adults: 0, mobility: '', medical: '',
  pets: '', home: '', car: false, notes: '', lat: null, lng: null, plan: null });
const LEVEL: Record<string, string> = { high: 'High', moderate: 'Moderate', low: 'Lower' };

type Nav = (to: { name: string; lat: number; lng: number; reason: string }) => void;

export default function PlanView({ onNavigate }: { onNavigate: Nav }) {
  const { ctrl, locate, startPick } = useApp();
  const [locating, setLocating] = useState(false);
  const [locErr, setLocErr] = useState<string | null>(null);
  const lang = useLang();
  const [list, setList] = useState<Saved[]>(() => readJson<Saved[]>(KEY, []));
  const [openId, setOpenId] = useState<string | null>(() => readJson<Saved[]>(KEY, [])[0]?.id ?? null);
  const [editing, setEditing] = useState<Saved | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const open = list.find((h) => h.id === openId) ?? null;
  const shown = editing ?? open;

  const save = (next: Saved[]) => { setList(next); writeJson(KEY, next); };
  const upsert = (h: Saved) => save(list.some((x) => x.id === h.id) ? list.map((x) => (x.id === h.id ? h : x)) : [...list, h]);

  // Home pin and the plan's safe places on the map.
  useEffect(() => {
    if (!shown || shown.lat == null || shown.lng == null) { ctrl.setLive([]); return; }
    const pins: LiveMarker[] = [{ id: `home:${shown.id}`, lat: shown.lat, lng: shown.lng, kind: 'home', title: `Home: ${shown.name}`, lines: [shown.home || 'Your home'] }];
    for (const p of shown.plan?.places ?? []) pins.push({ id: `pp:${p.name}`, lat: p.lat, lng: p.lng, kind: 'help', title: p.name, lines: [p.kindLabel] });
    ctrl.setLive(pins);
    ctrl.flyTo(shown.lat, shown.lng, 15);
  }, [ctrl, shown?.id, shown?.lat, shown?.lng, shown?.plan]);
  useEffect(() => () => ctrl.setLive([]), [ctrl]);

  const make = async (h: Saved) => {
    if (h.lat == null || h.lng == null) { setError('Pin your home on the map first.'); return; }
    setBusy(true); setError(null);
    try {
      const { id: _id, plan: _p, ...rest } = h;
      const plan = await api.plan({ ...rest, lat: h.lat, lng: h.lng, lang, contacts: loadContacts().length });
      upsert({ ...h, plan });
    } catch (e) {
      setError(errorMessage(e, 'plan'));
    } finally {
      setBusy(false);
    }
  };

  // ---- editing a household ----
  if (editing) {
    const h = editing;
    const set = <K extends keyof Saved>(k: K, v: Saved[K]) => setEditing({ ...h, [k]: v });
    const num = (k: 'adults' | 'children' | 'older_adults') => (
      <input className="input" type="number" min={0} max={20} value={h[k]} onChange={(e) => set(k, Math.max(0, Math.min(20, Number(e.target.value) || 0)))} />
    );
    const pick = () => { setLocErr(null); startPick('Tap your home on the map', (p) => setEditing((cur) => (cur ? { ...cur, lat: p.lat, lng: p.lng, plan: null } : cur))); };
    const detect = () => {
      setLocErr(null); setLocating(true);
      locate()
        .then((l) => setEditing((cur) => (cur ? { ...cur, lat: l.lat, lng: l.lng, plan: null } : cur)))
        .catch((e: Error) => setLocErr(e.message))
        .finally(() => setLocating(false));
    };
    return (
      <section aria-label="Edit household" className="plan">
        <div className="section plan-form">
          <label>Household name<input className="input" value={h.name} onChange={(e) => set('name', e.target.value)} /></label>
          <div className="home-pick">
            <b><Icon name="home" className="icon-sm" /> Home</b>
            <span className="hint" style={{ margin: 0 }}>{h.lat != null ? `Pinned at ${h.lat.toFixed(4)}, ${h.lng!.toFixed(4)}` : 'Not pinned yet: the plan is built for this exact spot.'}</span>
            <div className="sim-picks" style={{ margin: 0 }}>
              <button className="btn btn-primary btn-sm" type="button" onClick={detect} disabled={locating}>
                <Icon name="locate" className="icon-sm" />{locating ? 'Finding you…' : 'Detect my location'}
              </button>
              <button className="btn btn-secondary btn-sm" type="button" onClick={pick}><Icon name="pin" className="icon-sm" />{h.lat != null ? 'Move the pin on the map' : 'Pin my home on the map'}</button>
            </div>
            <span className="hint" style={{ margin: 0 }}>At home now? Detect your location. Somewhere else? Tap your home on the map.</span>
            {locErr && <span className="form-error">{locErr}</span>}
          </div>
          <div className="row3">
            <label>Adults{num('adults')}</label>
            <label>Children{num('children')}</label>
            <label>Older adults{num('older_adults')}</label>
          </div>
          <label>Mobility needs<input className="input" placeholder="e.g. wheelchair, no stairs" value={h.mobility} onChange={(e) => set('mobility', e.target.value)} /></label>
          <label>Medical needs<input className="input" placeholder="e.g. insulin, oxygen, CPAP" value={h.medical} onChange={(e) => set('medical', e.target.value)} /></label>
          <label>Pets<input className="input" placeholder="e.g. 1 dog, 2 cats" value={h.pets} onChange={(e) => set('pets', e.target.value)} /></label>
          <label>Type of home<input className="input" placeholder="e.g. 4th-floor apartment, house with basement" value={h.home} onChange={(e) => set('home', e.target.value)} /></label>
          <label className="check"><input type="checkbox" checked={h.car} onChange={(e) => set('car', e.target.checked)} />We have a car</label>
          <label>Anything else<input className="input" placeholder="e.g. we speak Spanish at home" value={h.notes} onChange={(e) => set('notes', e.target.value)} /></label>
          <div className="sim-picks">
            <button className="btn btn-primary" type="button" disabled={h.lat == null}
              onClick={() => { upsert(h); setOpenId(h.id); setEditing(null); void make(h); }}>Save and make our plan</button>
            <button className="btn btn-secondary" type="button" onClick={() => { upsert(h); setOpenId(h.id); setEditing(null); }}>Save</button>
            <button className="btn btn-ghost" type="button" onClick={() => setEditing(null)}>Cancel</button>
          </div>
          <p className="hint">Saved only on this device. Sent to the server only to make the plan.</p>
        </div>
      </section>
    );
  }

  // ---- list and plan ----
  const plan = open?.plan ?? null;
  const people = loadContacts();
  const text = plan && open ? [`Emergency plan: ${open.name} (Weatherproof)`, plan.summary,
    `Top threats: ${plan.threats.map((t) => `${t.hazard} (${LEVEL[t.level]})`).join(', ')}`,
    `Meeting point: ${plan.meetingPoint}`, `If we must leave: ${plan.evacuation}`].join('\n\n') : '';
  const sms = people.length && text ? `sms:${people.map((c) => cleanPhone(c.phone)).join(',')}?&body=${encodeURIComponent(text.slice(0, 1200))}` : null;
  const navTo = (p: PlanPlace) => onNavigate({ name: p.name, lat: p.lat, lng: p.lng, reason: p.kindLabel });

  return (
    <section aria-label="Household plans" className="plan">
      <div className="section">
        <div className="section-title"><span>Your households</span><small>{list.length}</small></div>
        {list.length === 0 && <p className="hint">Add your household and pin your home. Weatherproof researches the threats at that spot and writes your plan.</p>}
        <div className="household-list">
          {list.map((h) => (
            <button key={h.id} type="button" className={`household${h.id === openId ? ' is-open' : ''}`} onClick={() => setOpenId(h.id)}>
              <Icon name="home" className="icon-sm" />
              <span><b>{h.name}</b><small>{h.plan?.neighborhood ?? (h.lat != null ? 'Home pinned' : 'Home not pinned')}{h.plan ? ' · plan ready' : ''}</small></span>
            </button>
          ))}
        </div>
        <button className="btn btn-secondary btn-sm" type="button" onClick={() => setEditing(blank())}><Icon name="plus" className="icon-sm" />Add household</button>
      </div>

      {open && (
        <div className="section plan-out">
          <div className="plan-head">
            <h3 style={{ margin: 0 }}>{open.name}</h3>
            <div className="sim-picks" style={{ margin: 0 }}>
              <button className="btn btn-ghost btn-sm" type="button" onClick={() => setEditing(open)}>Edit</button>
              <button className="btn btn-ghost btn-sm" type="button" onClick={() => { if (confirm(`Delete ${open.name}?`)) { save(list.filter((x) => x.id !== open.id)); setOpenId(null); } }}>Delete</button>
            </div>
          </div>
          {!plan && (
            <>
              <p className="hint">{open.lat == null ? 'Pin the home first (Edit).' : 'Weatherproof measures the risks at your home, researches the neighborhood with Tavily, and Claude writes the plan. About 30 seconds.'}</p>
              <button className="btn btn-primary btn-block" type="button" disabled={busy || open.lat == null} onClick={() => void make(open)}>
                {busy ? 'Researching your home and writing the plan…' : 'Make our plan'}
              </button>
            </>
          )}
          {error && <p className="form-error">{error}</p>}
          {plan && (
            <>
              <p className="plan-summary">{plan.summary}</p>

              <h3>Probable threats at your home{plan.neighborhood ? ` (${plan.neighborhood})` : ''}</h3>
              <ol className="threats">
                {plan.threats.map((t) => (
                  <li key={t.hazard} className={`threat lvl-${t.level}`}>
                    <div className="threat-top"><b>{t.hazard}</b><span className={`lvl lvl-${t.level}`}>{LEVEL[t.level]}</span></div>
                    <p>{t.why}</p>
                    <ul>{t.actions.map((a) => <li key={a}>{a}</li>)}</ul>
                    <p className="threat-src">
                      {t.official && <span className="src-chip">Official data at your home</span>}
                      {t.sources.map((s) => <a key={s.url} className="src-chip web" href={s.url} target="_blank" rel="noreferrer">{s.title}</a>)}
                    </p>
                  </li>
                ))}
              </ol>

              <details className="home-facts">
                <summary>What we measured at your home</summary>
                <ul>
                  <li>Elevation: {plan.home.elevationM != null ? `about ${plan.home.elevationM} m` : 'unknown'}</li>
                  {plan.home.zones.length ? plan.home.zones.map((z) => <li key={z.name}>Inside: {z.name} ({z.level})</li>) : <li>No official flood, tsunami, landslide, liquefaction or lahar zone covers it.</li>}
                  {plan.home.exposure.map((e) => <li key={e.hazard}>{e.label} exposure: {e.score}/100 ({e.level})</li>)}
                </ul>
              </details>

              <h3>Meeting point</h3>
              <p>{plan.meetingPoint}</p>
              <h3>If you must leave</h3>
              <p>{plan.evacuation}</p>
              <ul className="plan-places">
                {plan.places.slice(0, 4).map((p) => (
                  <li key={p.name}>
                    <span><b>{p.name}</b><small>{p.kindLabel}{p.distanceM != null ? ` · ${formatDistance(p.distanceM)}` : ''}</small></span>
                    <button className="btn btn-secondary btn-sm" type="button" onClick={() => navTo(p)}><Icon name="nav" className="icon-sm" />Navigate</button>
                  </li>
                ))}
              </ul>

              {plan.sections.map((s) => (
                <div key={s.title}><h3>{s.title}</h3><ul>{s.items.map((i) => <li key={i}>{i}</li>)}</ul></div>
              ))}

              <div className="sim-picks">
                {sms && <a className="btn btn-primary btn-sm" href={sms}><Icon name="message" className="icon-sm" />Send to my safety list</a>}
                {'share' in navigator && <button className="btn btn-secondary btn-sm" type="button" onClick={() => navigator.share({ text }).catch(() => undefined)}>Share…</button>}
                <button className="btn btn-ghost btn-sm" type="button" disabled={busy} onClick={() => void make(open)}>{busy ? 'Remaking…' : 'Remake plan'}</button>
              </div>
              <p className="hint">Threats come from official hazard maps and feeds measured at your home, plus Tavily web research; Claude wrote the plan. Based on Ready.gov and Seattle emergency guidance.</p>
            </>
          )}
        </div>
      )}
    </section>
  );
}

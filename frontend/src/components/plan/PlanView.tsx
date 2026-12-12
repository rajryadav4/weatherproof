// Plan: Claude writes an emergency plan for this household (children, older adults, mobility, medical needs, pets,
// home), with the nearest safe places as meeting points. Saved on this device; shareable with the safety list.

import { useState } from 'react';
import { api, errorMessage, type HouseholdBody, type HouseholdPlan } from '../../api';
import { useApp } from '../../context';
import { useLang } from '../../lib/lang';
import { loadContacts, readJson, writeJson } from '../../lib/storage';
import { cleanPhone } from '../../lib/walk';
import { Icon } from '../ui';

const KEY = 'weatherproof.plan.v1';
const EMPTY: HouseholdBody = { adults: 1, children: 0, older_adults: 0, mobility: '', medical: '', pets: '', home: '', car: false, notes: '', contacts: 0 };

export default function PlanView({ onNavigate }: { onNavigate: (to: { name: string; lat: number; lng: number; reason: string }) => void }) {
  const { location } = useApp();
  const lang = useLang();
  const saved = readJson<{ form: HouseholdBody; plan: HouseholdPlan } | null>(KEY, null);
  const [form, setForm] = useState<HouseholdBody>(saved?.form ?? EMPTY);
  const [plan, setPlan] = useState<HouseholdPlan | null>(saved?.plan ?? null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = <K extends keyof HouseholdBody>(k: K, v: HouseholdBody[K]) => setForm((f) => ({ ...f, [k]: v }));
  const num = (k: 'adults' | 'children' | 'older_adults') => (
    <input className="input" type="number" min={0} max={20} value={form[k]} onChange={(e) => set(k, Math.max(0, Math.min(20, Number(e.target.value) || 0)))} />
  );

  const make = async () => {
    setBusy(true); setError(null);
    try {
      const body = { ...form, lang, contacts: loadContacts().length, ...(location ? { lat: location.lat, lng: location.lng } : {}) };
      const p = await api.plan(body);
      setPlan(p);
      writeJson(KEY, { form, plan: p });
    } catch (e) {
      setError(errorMessage(e, 'plan'));
    } finally {
      setBusy(false);
    }
  };

  const text = plan ? ['Our emergency plan (Weatherproof)', plan.summary, `Meeting point: ${plan.meetingPoint}`,
    ...plan.sections.map((s) => `${s.title}: ${s.items.join('; ')}`)].join('\n\n') : '';
  const people = loadContacts();
  const sms = people.length ? `sms:${people.map((c) => cleanPhone(c.phone)).join(',')}?&body=${encodeURIComponent(text.slice(0, 1200))}` : null;

  return (
    <section aria-label="Household plan" className="plan">
      {!plan || busy ? (
        <div className="section plan-form">
          <p className="hint" style={{ margin: 0 }}>Tell us about your household. Claude writes a plan for storms, outages, heat and smoke, earthquakes and floods.</p>
          <div className="row3">
            <label>Adults{num('adults')}</label>
            <label>Children{num('children')}</label>
            <label>Older adults{num('older_adults')}</label>
          </div>
          <label>Mobility needs<input className="input" placeholder="e.g. wheelchair, no stairs" value={form.mobility} onChange={(e) => set('mobility', e.target.value)} /></label>
          <label>Medical needs<input className="input" placeholder="e.g. insulin, oxygen, CPAP" value={form.medical} onChange={(e) => set('medical', e.target.value)} /></label>
          <label>Pets<input className="input" placeholder="e.g. 1 dog, 2 cats" value={form.pets} onChange={(e) => set('pets', e.target.value)} /></label>
          <label>Home<input className="input" placeholder="e.g. 4th-floor apartment near the water" value={form.home} onChange={(e) => set('home', e.target.value)} /></label>
          <label className="check"><input type="checkbox" checked={form.car} onChange={(e) => set('car', e.target.checked)} />We have a car</label>
          <label>Anything else<input className="input" placeholder="e.g. we speak Spanish at home" value={form.notes} onChange={(e) => set('notes', e.target.value)} /></label>
          <button className="btn btn-primary btn-block" type="button" onClick={make} disabled={busy}>{busy ? 'Writing your plan…' : 'Make our plan'}</button>
          {error && <p className="form-error">{error}</p>}
          <p className="hint">Your answers stay on this device except when sent to make the plan.</p>
        </div>
      ) : (
        <div className="section plan-out">
          <p className="plan-summary">{plan.summary}</p>
          <h3>Meeting point</h3>
          <p>{plan.meetingPoint}</p>
          {plan.places[0] && (
            <button className="btn btn-secondary btn-sm" type="button" onClick={() => onNavigate({ name: plan.places[0].name, lat: plan.places[0].lat, lng: plan.places[0].lng, reason: plan.places[0].kindLabel })}>
              <Icon name="nav" className="icon-sm" />Navigate to {plan.places[0].name}
            </button>
          )}
          {plan.sections.map((s) => (
            <div key={s.title}><h3>{s.title}</h3><ul>{s.items.map((i) => <li key={i}>{i}</li>)}</ul></div>
          ))}
          <div className="sim-picks">
            {sms && <a className="btn btn-primary btn-sm" href={sms}><Icon name="message" className="icon-sm" />Send to my safety list</a>}
            {'share' in navigator && <button className="btn btn-secondary btn-sm" type="button" onClick={() => navigator.share({ text }).catch(() => undefined)}>Share…</button>}
            <button className="btn btn-ghost btn-sm" type="button" onClick={() => setPlan(null)}>Edit and remake</button>
          </div>
          <p className="hint">Based on Ready.gov and Seattle emergency guidance, written by Claude. Saved on this device.</p>
        </div>
      )}
    </section>
  );
}

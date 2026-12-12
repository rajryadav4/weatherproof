// Sim: the disaster simulator inside the app. Pick a ready-made scenario or build one (hazard, size, where it happens,
// where you are), and the main map shows the danger zones and the safest way out. "Navigate there" opens the same
// turn-by-turn directions as survival mode. Everything here is labeled as a simulation.

import { useEffect, useMemo, useState } from 'react';
import { errorMessage } from '../../api';
import { useApp } from '../../context';
import { formatDistance, formatDuration } from '../../lib/format';
import { destPoint, fetchPresets, runSimulation, type SimResult } from '../../simulator/api';
import { defaultScenario, formatSize, HAZARD_BY_KEY, HAZARDS, presetFromApi, type HazardKey, type Preset, type Scenario } from '../../simulator/scenario';
import { Icon } from '../ui';

const CHOICES = HAZARDS.filter((h) => h.key !== 'crime' && h.key !== 'other');

export default function SimView({ onNavigate }: { onNavigate: (to: { name: string; lat: number; lng: number; reason: string }) => void }) {
  const { ctrl, location, startPick, toast } = useApp();
  const [presets, setPresets] = useState<Preset[]>([]);
  const [scenario, setScenario] = useState<Scenario>(() => defaultScenario('earthquake'));
  const [result, setResult] = useState<SimResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const spec = HAZARD_BY_KEY[scenario.hazard].size;

  useEffect(() => {
    const c = new AbortController();
    fetchPresets(c.signal).then((p) => setPresets(p.presets.map(presetFromApi).filter((x): x is Preset => !!x))).catch(() => undefined);
    return () => c.abort();
  }, []);

  // Start from where the person is, when we know it.
  useEffect(() => {
    if (location && !scenario.origin) setScenario((s) => ({ ...s, origin: { lat: location.lat, lng: location.lng } }));
  }, [location, scenario.origin]);

  // Draw the result on the main map; clear it when leaving the tab.
  useEffect(() => {
    if (!result) { ctrl.setDangerArea(null); ctrl.clearRoutes(); ctrl.setEndpoints(null, null); return; }
    ctrl.setDangerArea(result.affected as GeoJSON.FeatureCollection);
    const dest = result.destination ? destPoint(result.destination) : null;
    const coords = (result.route?.geometry.coordinates ?? []).map(([lng, lat]) => [lat, lng] as [number, number]);
    if (coords.length > 1) ctrl.drawRoutes([{ coords, role: 'best', duration: result.route!.durationS }], 0, null, { guide: true });
    else ctrl.clearRoutes();
    ctrl.setEndpoints(result.scenario.origin, dest, true);
    // Fit the route and the severe zone (the moderate zone can cover the whole region).
    const zone: [number, number][] = [];
    const walk = (c: unknown): void => {
      if (Array.isArray(c) && typeof c[0] === 'number') zone.push([c[1] as number, c[0] as number]);
      else if (Array.isArray(c)) c.forEach(walk);
    };
    result.affected.features.filter((f) => f.properties.level === 'severe').forEach((f) => walk(f.geometry.coordinates));
    const pts: [number, number][] = [[result.scenario.origin.lat, result.scenario.origin.lng], [result.scenario.event.lat, result.scenario.event.lng], ...coords, ...zone.filter((_, i) => i % 8 === 0)];
    ctrl.fit(pts, 15, 0.45);
  }, [ctrl, result]);
  useEffect(() => () => { ctrl.setDangerArea(null); ctrl.clearRoutes(); ctrl.setEndpoints(null, null); }, [ctrl]);

  const run = async (s: Scenario) => {
    setError(null);
    setBusy(true);
    try {
      setResult(await runSimulation(s));
    } catch (e) {
      setError(e instanceof Error && !(e as { status?: unknown }).status ? e.message : errorMessage(e, 'simulator'));
    } finally {
      setBusy(false);
    }
  };

  const pickEvent = () => startPick(`Tap where the ${HAZARD_BY_KEY[scenario.hazard].label.toLowerCase()} happens`, (p) => setScenario((s) => ({ ...s, event: p })));
  const pickMe = () => startPick('Tap where you are in this scenario', (p) => setScenario((s) => ({ ...s, origin: p })));
  const setHazard = (h: HazardKey) => setScenario((s) => ({ ...defaultScenario(h), origin: s.origin, event: s.event }));
  const ready = Boolean(scenario.origin && scenario.event);
  const dest = result?.destination ? destPoint(result.destination) : null;
  const inside = result?.userStatus !== 'outside';
  const statusText = useMemo(() => !result ? '' : result.userStatus === 'inside_severe' ? 'You are inside the severe zone'
    : result.userStatus === 'inside_moderate' ? 'You are inside the moderate zone' : 'You are outside the danger zones', [result]);

  return (
    <section aria-label="Disaster simulator" className="sim-tab">
      <p className="section hint" style={{ marginTop: 0 }}>
        A practice run, not a real alert. Drop a calamity on the map and see how Weatherproof gets you to safety.
      </p>

      {presets.length > 0 && !result && (
        <div className="section">
          <div className="section-title"><span>Try a scenario</span></div>
          <div className="sim-presets">
            {presets.map((p) => (
              <button key={p.id} type="button" className="sim-preset" disabled={busy}
                onClick={() => { setScenario(p.scenario); void run(p.scenario); }}>
                <b>{p.title}</b><span>{p.blurb}</span>
              </button>
            ))}
          </div>
        </div>
      )}

      {!result && (
        <div className="section">
          <div className="section-title"><span>Or build your own</span></div>
          <label className="field-label" htmlFor="sim-hazard">Calamity</label>
          <select id="sim-hazard" className="input" value={scenario.hazard} onChange={(e) => setHazard(e.target.value as HazardKey)}>
            {CHOICES.map((h) => <option key={h.key} value={h.key}>{h.label}</option>)}
          </select>
          <label className="field-label" htmlFor="sim-size">{spec.label}: <b>{formatSize(scenario)}</b></label>
          <input id="sim-size" type="range" min={spec.min} max={spec.max} step={spec.step} value={scenario.size}
            onChange={(e) => setScenario((s) => ({ ...s, size: Number(e.target.value) }))} />
          <div className="sim-picks">
            <button className="btn btn-secondary btn-sm" type="button" onClick={pickEvent}>
              <Icon name="flame" className="icon-sm" />{scenario.event ? 'Move the calamity' : 'Place the calamity'}
            </button>
            <button className="btn btn-secondary btn-sm" type="button" onClick={pickMe}>
              <Icon name="locate" className="icon-sm" />{scenario.origin ? 'Move me' : 'Place me'}
            </button>
          </div>
          <button className="btn btn-primary btn-block" type="button" disabled={!ready || busy}
            onClick={() => (ready ? void run(scenario) : toast('Place the calamity and yourself on the map first.'))}>
            {busy ? 'Simulating…' : 'Run simulation'}
          </button>
        </div>
      )}

      {error && <p className="form-error section">{error}</p>}

      {result && (
        <div className="section sim-result">
          <span className={`sim-status ${inside ? 'is-in' : 'is-out'}`}>SIMULATION · {statusText}</span>
          <h3>{result.headline}</h3>
          <p><b>{result.actionLabel}.</b> {result.now}</p>
          {dest && result.route && (
            <div className="sim-dest">
              <div>
                <b>{dest.name}</b>
                <span>{formatDistance(result.route.distanceM)} · {formatDuration(result.route.durationS)} {result.scenario.mode === 'walk' ? 'on foot' : 'by car'}</span>
                <small>{result.destination?.reason}</small>
              </div>
              <button className="btn btn-primary btn-sm" type="button"
                onClick={() => onNavigate({ name: dest.name, lat: dest.lat, lng: dest.lng, reason: result.destination?.reason ?? '' })}>
                <Icon name="nav" className="icon-sm" />Navigate there
              </button>
            </div>
          )}
          {result.guidance.length > 0 && <ol className="sim-guidance">{result.guidance.slice(0, 5).map((g) => <li key={g}>{g}</li>)}</ol>}
          <div className="sim-picks">
            <button className="btn btn-secondary btn-sm" type="button" onClick={() => setResult(null)}>New simulation</button>
            <button className="btn btn-ghost btn-sm" type="button" onClick={() => void run(scenario)} disabled={busy}>Run again</button>
          </div>
          <p className="hint">{result.disclaimer}</p>
        </div>
      )}
    </section>
  );
}

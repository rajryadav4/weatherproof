// Alerts: official alerts for your location with
// freshness, live fire and rescue dispatches, the hazard outlook, the hazard map layer, and survival mode (turn on,
// or a DEMO that simulates an alert).

import { useState } from 'react';
import { SCORED_HAZARDS, type Alert, type AlertsStatus, type Outlook } from '../../api';
import { useApp } from '../../context';
import type { AlertsState, Optional } from '../../hooks/safety';
import { formatTime, relativeTime } from '../../lib/format';
import { EXPOSURE_RAMP } from '../../lib/map/style';
import LocationBar from '../LocationBar';
import More from '../More';
import { Icon } from '../ui';
import AlertCard, { sourceFreshness } from './AlertCard';
import OutlookCard from './OutlookCard';
import WebWatch from './WebWatch';
import type { MonitorState } from '../../api';

export type LayerState = 'idle' | 'loading' | 'ready' | 'unavailable';

interface Props {
  alerts: Alert[];
  state: AlertsState;
  status: AlertsStatus | null;
  statusError: string | null;
  defaultHazard: string;
  demoActive: boolean;
  onSurvival: (hazard: string) => void;
  onDemo: (hazard: string) => void;
  onClearDemo: () => void;
  outlook: Optional<Outlook>;
  hazardLayer: string | null;
  onHazardLayer: (h: string | null) => void;
  layerState: LayerState;
  monitor: MonitorState | null;
}

export default function AlertsView(props: Props) {
  const { hazards, location } = useApp();
  const { alerts, state, defaultHazard, demoActive } = props;
  const [allDispatches, setAllDispatches] = useState(false);
  const dispatches = [...(state.data?.incidents ?? [])].sort((a, b) => (a.distanceKm ?? 99) - (b.distanceKm ?? 99));
  const [hazard, setHazard] = useState('');
  const chosen = hazard || defaultHazard;
  const sources = sourceFreshness(props.status);
  const scored = hazards.filter((h) => SCORED_HAZARDS.includes(h.key));

  return (
    <section aria-label="Alerts">
      <div className="section"><LocationBar /></div>

      <div className="section calamity-alerts">
        <div className="section-title"><span>Official alerts</span>{alerts.length > 0 && <small>{alerts.length}</small>}</div>
        {!location && !demoActive && <p className="hint" style={{ marginTop: 0 }}>Set your location to check official alerts for where you are.</p>}
        {state.error && <p className="form-error">{state.error}</p>}
        {location && state.loading && !state.data && <div className="skeleton skeleton-sm" aria-hidden="true" />}
        {location && state.data && alerts.length === 0 && !state.error && (
          <p className="ok-note"><Icon name="shield" className="icon-sm" />No active official alerts for your location.</p>
        )}
        <div className="alert-list">{alerts.map((a) => <AlertCard key={a.id} alert={a} />)}</div>
        {dispatches.length > 0 && (
          <div className="dispatches">
            <b className="dispatch-title"><Icon name="bolt" className="icon-sm" />Seattle Fire 911 nearby: fires, crashes, rescues</b>
            <ul className="crime-list compact">
              {(allDispatches ? dispatches : dispatches.slice(0, 6)).map((d) => (
                <li key={d.id} className={`crime-card src-dispatch kind-${d.hazard}`}>
                  <div className="crime-top">
                    <span className="crime-dot" aria-hidden="true" />
                    <div className="crime-main"><b>{d.type}</b>
                      <span className="crime-meta">{d.time ? relativeTime(d.time) : 'recent'}{d.distanceKm != null ? ` · ${d.distanceKm} km away` : ''}</span></div>
                  </div>
                </li>
              ))}
            </ul>
            {dispatches.length > 6 && <button className="link" type="button" onClick={() => setAllDispatches(!allDispatches)}>{allDispatches ? 'Show fewer' : `Show all ${dispatches.length}`}</button>}
          </div>
        )}
        {/* How the alerts are found and how fresh each feed is: small print, closed until asked for. */}
        <More label="About these alerts">
          <p className="hint">Earthquakes, floods, storms, fires and other official alerts for where you are.</p>
          {dispatches.length > 0 && <p className="hint">Live dispatches come from Seattle Fire's real-time 911 log, every 5 minutes. Medical calls are not shown.</p>}
          <p className="hint fresh-line">
            {location && state.checkedAt && <>Checked {formatTime(new Date(state.checkedAt).toISOString())}, every minute. </>}
            {sources.length > 0
              ? sources.map((s, i) => (
                <span key={s.name} className={s.ok ? '' : 'stale'}>{i > 0 && ' · '}{s.name}: {s.at ? relativeTime(s.at) : 'no data yet'}{!s.ok && ' (delayed)'}</span>
              ))
              : props.statusError ? <span className="stale">{props.statusError}</span> : null}
          </p>
        </More>
      </div>

      <WebWatch state={props.monitor} />

      <OutlookCard state={props.outlook} hasLocation={location !== null} />

      {props.layerState !== 'unavailable' && (
        <div className="section">
          <div className="section-title"><span>Hazard map</span><small>worst to safest</small></div>
          <div className="chips">
            {scored.map((h) => (
              <label key={h.key} className="chip">
                <input type="checkbox" checked={props.hazardLayer === h.key} onChange={(e) => props.onHazardLayer(e.target.checked ? h.key : null)} />
                <span><Icon name="check" className="check" />{h.label}</span>
              </label>
            ))}
          </div>
          {props.hazardLayer && (
            <div className="legend-inline">
              <div className="legend-ramp" style={{ background: `linear-gradient(90deg, ${EXPOSURE_RAMP.map(([v, c]) => `${c} ${v}%`).join(', ')})` }} />
              <div className="legend-scale"><span>Safest</span><span>Worst</span></div>
              {props.layerState === 'loading'
                ? <p className="hint">Loading the hazard map…</p>
                : <More label="What the colors mean"><p className="hint">Relative exposure from official hazard zones and terrain, not a probability. Outlined areas are mapped hazard zones.</p></More>}
            </div>
          )}
        </div>
      )}

      <div className="section survival-tools">
        <div className="section-title"><span>Survival mode</span></div>
        <label className="field">
          <span>Hazard</span>
          <select className="input" value={chosen} onChange={(e) => setHazard(e.target.value)}>
            {hazards.map((h) => <option key={h.key} value={h.key}>{h.label}</option>)}
          </select>
        </label>
        <div className="btn-row">
          <button className="btn btn-danger" type="button" onClick={() => props.onSurvival(chosen)}><Icon name="octagon" className="icon-sm" />Turn on survival mode</button>
          <button className="btn btn-secondary" type="button" onClick={() => props.onDemo(chosen)} title="Simulates an alert in this browser, marked DEMO">DEMO</button>
        </div>
        {demoActive && <button className="link" type="button" onClick={props.onClearDemo}>Clear the demo alert</button>}
        <More label="How survival mode works">
          <p className="hint">It turns on by itself when an official alert means immediate danger here. The map then guides you to the nearest safe place.</p>
          <p className="hint">DEMO shows survival mode with a fake alert for the hazard above. It stays in this browser and is always marked DEMO.</p>
        </More>
        <a className="btn btn-ghost btn-sm test-link" href="#/sim"><Icon name="test" className="icon-sm" />Try the disaster simulator</a>
      </div>
    </section>
  );
}

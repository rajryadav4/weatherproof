// "An event is happening near you": shown when a live alert covers you or a fire or hazmat 911 call is near you
// (lib/live.ts isHappeningToYou). It says what happened and where the nearest safe place is, right away. "Take me to
// safety" (or tapping the system notification) runs the event's simulation on the main map and starts survival guidance
// to that place. Nothing starts on its own.

import { useEffect, useState } from 'react';
import type { NearestPlace } from '../api';
import { destPoint, runSimulation } from '../simulator/api';
import { defaultScenario, HAZARD_BY_KEY, type HazardKey } from '../simulator/scenario';
import { formatDistance } from '../lib/format';
import { askNotify, notifyAllowed, notifySupported } from '../lib/liveStore';
import type { SimScenario } from '../lib/live';
import { Icon } from './ui';

export interface Alarm {
  id: number; title: string; body: string; url: string; demo: boolean; auto: boolean;
  /** The event's scenario (hazard, where it is, where you are). */
  sc: SimScenario;
  /** What happened and what officials say to do, in plain words. */
  what: string;
}

const walkMin = (m: number) => Math.max(1, Math.round(m / 80));

/** The safe place the event's simulation sends you to (outside the danger zone, suited to the hazard), computed privately. */
async function nearestPrivately(sc: SimScenario, signal: AbortSignal): Promise<NearestPlace | null> {
  if (!(sc.hazard in HAZARD_BY_KEY)) return null;
  const base = defaultScenario(sc.hazard as HazardKey);
  const r = await runSimulation({ ...base, origin: sc.origin, event: sc.event, size: sc.size ?? base.size, mode: 'walk', private: true }, signal);
  if (!r.destination) return null;
  const d = destPoint(r.destination);
  const kindLabel = r.destination.place?.kindLabel ?? (r.destination.area?.kind === 'high_ground' ? 'High ground' : 'Open area');
  return { ...(r.destination.place ?? {}), name: d.name, kindLabel, lat: d.lat, lng: d.lng,
    distanceM: r.route?.distanceM ?? d.distanceM, address: r.destination.place?.address ?? null } as unknown as NearestPlace;
}

export default function EventAlarm({ alarm, onClose, onTakeMe }: {
  alarm: Alarm; onClose: () => void; onTakeMe: (alarm: Alarm, place: NearestPlace | null) => void;
}) {
  const [perm, setPerm] = useState(notifySupported() ? Notification.permission : 'unsupported');
  const [place, setPlace] = useState<NearestPlace | null | undefined>(undefined);

  useEffect(() => {
    const c = new AbortController();
    setPlace(undefined);
    // The nearest suitable safe place, worked out in this browser: the server gets only the event, never where you are.
    nearestPrivately(alarm.sc, c.signal).then(setPlace).catch(() => { if (!c.signal.aborted) setPlace(null); });
    return () => c.abort();
  }, [alarm.id, alarm.sc.origin.lat, alarm.sc.origin.lng, alarm.sc.hazard]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  return (
    <div className="event-alarm" role="alertdialog" aria-modal="true" aria-labelledby="event-alarm-title" aria-describedby="event-alarm-what">
      <div className="event-alarm-card">
        <div className="event-alarm-head">
          <span className="event-alarm-icon" aria-hidden="true"><Icon name="alert" /></span>
          <div>
            <small>{alarm.demo ? 'TEST EVENT · not real' : 'Happening near you'}</small>
            <h2 id="event-alarm-title">{alarm.title}</h2>
          </div>
        </div>
        <p className="event-alarm-meta">{alarm.body}</p>

        <div className="event-alarm-block">
          <b>What happened</b>
          <p id="event-alarm-what">{alarm.what}</p>
        </div>

        <div className="event-alarm-block safe">
          <b><Icon name="shield" className="icon-sm" /> Nearest safe place</b>
          {place === undefined ? <p className="hint" style={{ margin: 0 }}>Finding the nearest safe place…</p>
            : place ? (
              <p style={{ margin: 0 }}><strong>{place.name || place.kindLabel}</strong><br />
                {place.kindLabel}{place.distanceM != null ? ` · ${formatDistance(place.distanceM)} · about ${walkMin(place.distanceM)} min walk` : ''}
                {place.address ? <><br /><small>{place.address}</small></> : null}</p>
            ) : <p className="hint" style={{ margin: 0 }}>No safe place found nearby. Follow official instructions.</p>}
        </div>

        <div className="event-alarm-actions">
          <button className="btn btn-primary" type="button" autoFocus onClick={() => onTakeMe(alarm, place ?? null)}>
            <Icon name="nav" className="icon-sm" />Take me to safety
          </button>
          <button className="btn btn-secondary" type="button" onClick={onClose}>Not now</button>
        </div>
        <p className="hint">Take me to safety shows the danger zone on the map and walks you to the safe place, turn by turn.</p>
        {perm === 'default' && (
          <p className="hint">Turn on notifications to get alerts like this even when Weatherproof is in the background.{' '}
            <button className="link" type="button" onClick={() => { void askNotify().then(() => setPerm(notifyAllowed() ? 'granted' : Notification.permission)); }}>Turn on notifications</button></p>
        )}
        {perm === 'denied' && <p className="hint">Notifications are blocked for this site. Allow them in the browser's site settings.</p>}
        <p className="hint"><b>Follow official instructions and call 911 in an emergency.</b> The danger zone is a model, not an order.</p>
      </div>
    </div>
  );
}

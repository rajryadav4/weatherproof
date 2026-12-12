// "An event is happening near you": shown when a live alert covers you or a fire or hazmat 911 call is near you
// (lib/live.ts isHappeningToYou). It counts down and starts the simulation of that event from where you are, so you see
// the danger zone and your way to safety. "Not now" stops it. The system notification opens the same simulation.

import { useEffect, useState } from 'react';
import { askNotify, notifyAllowed, notifySupported } from '../lib/liveStore';
import { Icon } from './ui';

export interface Alarm { id: number; title: string; body: string; url: string; demo: boolean; auto: boolean }

const SECONDS = 10;

export default function EventAlarm({ alarm, onClose }: { alarm: Alarm; onClose: () => void }) {
  const [left, setLeft] = useState(alarm.auto ? SECONDS : null);
  const [perm, setPerm] = useState(notifySupported() ? Notification.permission : 'unsupported');
  useEffect(() => { setLeft(alarm.auto ? SECONDS : null); }, [alarm.id, alarm.auto]);
  useEffect(() => {
    if (left === null) return;
    if (left <= 0) { location.assign(alarm.url); return; }
    const t = window.setTimeout(() => setLeft((s) => (s === null ? s : s - 1)), 1000);
    return () => window.clearTimeout(t);
  }, [left, alarm.url]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  return (
    <div className="event-alarm" role="alertdialog" aria-modal="true" aria-labelledby="event-alarm-title" aria-describedby="event-alarm-body">
      <div className="event-alarm-card">
        <div className="event-alarm-head">
          <span className="event-alarm-icon" aria-hidden="true"><Icon name="alert" /></span>
          <div>
            <small>{alarm.demo ? 'TEST EVENT · not real' : 'Happening near you'}</small>
            <h2 id="event-alarm-title">{alarm.title}</h2>
          </div>
        </div>
        <p id="event-alarm-body">{alarm.body}</p>
        <p className="hint">
          {left !== null
            ? <>Starting the simulation of this event from where you are in <b>{left} s</b>: the danger zone and your safest way out.</>
            : 'See the danger zone and your safest way out in the simulator.'}
        </p>
        <div className="event-alarm-actions">
          <a className="btn btn-primary" href={alarm.url}><Icon name="play" className="icon-sm" />Start simulation now</a>
          <button className="btn btn-secondary" type="button" onClick={onClose} autoFocus>Not now</button>
        </div>
        {perm === 'default' && (
          <p className="hint">You did not get a system notification because notifications are off for this app.{' '}
            <button className="link" type="button" onClick={() => { setLeft(null); void askNotify().then(() => setPerm(notifyAllowed() ? 'granted' : Notification.permission)); }}>Turn on notifications</button></p>
        )}
        {perm === 'denied' && <p className="hint">Notifications are blocked for this site. Allow them in the browser's site settings (the icon left of the address) and in your system notification settings.</p>}
        <p className="hint"><b>Follow official instructions and call 911 in an emergency.</b> The simulation is a model, not an order.</p>
      </div>
    </div>
  );
}

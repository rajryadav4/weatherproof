// Alerts: notifications. A system notification when an alert covers you or a fire or hazmat 911 call is near you, then the
// simulation of that event from where you are (App.tsx onLiveEvent; the click is handled by public/notify-sw.js and sw.js).

import { useState } from 'react';
import { useApp } from '../../context';
import { DEMO_START } from '../../lib/geo';
import { askNotify, autoSimulate, injectLocal, notifyAllowed, notifySupported, setAutoSimulate } from '../../lib/liveStore';
import More from '../More';
import { Icon } from '../ui';

/** A pretend Category 3 hurricane whose core is 2 km south-west of you, run through the app as if it came from the stream
 *  (never sent anywhere). The simulator models it as a storm: a storm cell and a damage path along its track. */
function testEvent(here: { lat: number; lng: number }) {
  injectLocal({
    id: -Date.now(), kind: 'alert', at: new Date().toISOString(),
    data: { id: -1, source: 'nws', event: 'Hurricane Warning', headline: 'Category 3 hurricane near you, winds 178+ km/h', severity: 'Extreme',
      urgency: 'Immediate', sender: 'Weatherproof test', bbox: [here.lng - 0.5, here.lat - 0.5, here.lng + 0.5, here.lat + 0.5],
      ended: false, reason: null, expires: null, hazard: 'storm', demo: true,
      simulate: { hazard: 'storm', at: 'point', lat: here.lat - 0.0127, lng: here.lng - 0.0189, size: 4000 } },
  });
}

export default function Notifications() {
  const { location } = useApp();
  const [allowed, setAllowed] = useState(notifyAllowed());
  const [auto, setAuto] = useState(autoSimulate());
  const blocked = notifySupported() && !allowed && Notification.permission === 'denied';
  return (
    <div className="section notify-tools">
      <div className="section-title"><span>Notifications</span>{allowed && <small>On</small>}</div>
      {!notifySupported() && <p className="hint">This browser cannot show notifications. Alerts still appear here and on the map.</p>}
      {notifySupported() && (allowed
        ? <p className="ok-note"><Icon name="bell" className="icon-sm" />You get a notification when an alert covers you or a fire or hazmat call is near you.</p>
        : blocked
          ? <p className="form-error">Notifications are blocked for this site. Allow them in the browser's site settings (the icon left of the address) and in your system notification settings.</p>
          : <button className="btn btn-primary btn-sm" type="button" onClick={() => askNotify().then(setAllowed)}><Icon name="bell" className="icon-sm" />Notify me about alerts</button>)}
      <label className="tv-check"><input type="checkbox" checked={auto} onChange={(e) => { setAuto(e.target.checked); setAutoSimulate(e.target.checked); }} /> Start the simulation of the event automatically (after a 10 s countdown)</label>
      <button className="btn btn-secondary btn-sm" type="button" onClick={async () => { if (notifySupported() && !allowed) setAllowed(await askNotify()); testEvent(location ?? DEMO_START); }}>
        <Icon name="test" className="icon-sm" />Test an event near me
      </button>
      {!location && <p className="hint">No location set: the test uses Pike Place Market.</p>}
      <More label="How notifications work">
        <p className="hint">Alerts arrive live from the server. When one is happening to you, you get a notification and an alarm, and the
          simulation of that event starts from where you are: the danger zone and your safest way out. Clicking the notification opens it.</p>
        <p className="hint">The test is a pretend Category 3 hurricane whose core is 2 km from you. It stays in this browser and is always marked TEST.</p>
      </More>
    </div>
  );
}

// Watching the web: Tavily Monitor runs the same searches on a cadence and lists only pages that are new since the
// last check (outages, road closures, air quality, storm and heat warnings).

import type { MonitorState } from '../../api';
import { relativeTime } from '../../lib/format';
import More from '../More';
import { Icon } from '../ui';

export default function WebWatch({ state }: { state: MonitorState | null }) {
  if (!state) return null;
  const last = state.monitors.map((m) => m.lastRun).filter(Boolean).sort().pop() ?? null;
  return (
    <div className="section web-watch">
      <div className="section-title"><span>Watching the web</span>{state.events.length > 0 && <small>{state.events.length}</small>}</div>
      {!state.enabled ? (
        <p className="hint">Web monitoring is off on this server (it needs a Tavily key).</p>
      ) : state.events.length === 0 ? (
        <p className="ok-note"><Icon name="shield" className="icon-sm" />Nothing new since monitoring started{last ? ` (last check ${relativeTime(last)})` : ''}.</p>
      ) : (
        <ul className="watch-list">
          {state.events.slice(0, 8).map((e) => (
            <li key={e.id}>
              <span className="watch-meta">{e.monitorName} · found {relativeTime(e.detectedAt)}</span>
              <a href={e.url} target="_blank" rel="noreferrer">{e.title}</a>
              {e.snippet && <span className="watch-meta">{e.snippet}</span>}
            </li>
          ))}
        </ul>
      )}
      <More label="How monitoring works">
        <p className="hint">
          Tavily Monitor repeats {state.monitors.length} searches every {state.cadenceMinutes} minutes
          ({state.monitors.map((m) => m.name.toLowerCase()).join(', ')}) and flags only pages that were not there before.
          It runs while the server is awake. News reports are not official alerts.
        </p>
      </More>
    </div>
  );
}

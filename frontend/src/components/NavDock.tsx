// The main navigation: a slim rail at the left edge on a computer, the tab bar on a phone. Each item is a real link (#/screen).

import type { CSSProperties, MouseEvent } from 'react';
import type { View } from '../lib/nav';
import { Floating, Icon, Logo } from './ui';

interface Props {
  view: View;
  onView: (v: View) => void;
  /** The brand at the top of the rail goes Home. */
  onHome: () => void;
  alertCount: number;
  /** Survival mode owns the screen. */
  hidden: boolean;
}

const ITEMS: { view: View; icon: string; label: string; short: string }[] = [
  { view: 'briefing', icon: 'bolt', label: 'Now', short: 'Now' },
  { view: 'alerts', icon: 'bell', label: 'Alerts', short: 'Alerts' },
  { view: 'places', icon: 'shield', label: 'Safe places', short: 'Safe' },
  { view: 'tavily', icon: 'search', label: 'Tavily: watch, lists, research', short: 'Tavily' },
];

export default function NavDock({ view, onView, onHome, alertCount, hidden }: Props) {
  if (hidden) return null;
  // A plain click switches screens in the app. Ctrl, Cmd or middle click still opens the link in a new tab.
  const go = (v: View) => (e: MouseEvent) => {
    if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    onView(v);
  };
  return (
    <Floating>
      <nav className="nav-dock" aria-label="Main">
        <a className="rail-brand" href="#/briefing" title="Weatherproof: Home" aria-label="Weatherproof home" onClick={(e) => {
          if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
          e.preventDefault();
          onHome();
        }}><Logo /></a>
        {ITEMS.map((it, i) => {
          const isAlerts = it.view === 'alerts';
          const name = isAlerts && alertCount > 0 ? `Alerts, ${alertCount} active` : undefined;
          return (
            <a key={it.view} className="nav-item" href={`#/${it.view}`} title={it.label}
              style={{ '--i': i } as CSSProperties}
              aria-label={name ?? it.label} aria-current={view === it.view ? 'page' : undefined} onClick={go(it.view)}>
              <span className="nav-ico">
                <Icon name={it.icon} />
                {isAlerts && alertCount > 0 && <b className="nav-badge" aria-hidden="true">{alertCount}</b>}
              </span>
              <span className="nav-label"><span className="nav-long">{it.label}</span><span className="nav-short">{it.short}</span></span>
            </a>
          );
        })}
        <a className="nav-item" href={`${import.meta.env.BASE_URL}simulator.html`} title="Disaster simulator" aria-label="Disaster simulator"
          style={{ '--i': ITEMS.length } as CSSProperties}>
          <span className="nav-ico"><Icon name="test" /></span>
          <span className="nav-label"><span className="nav-long">Simulator</span><span className="nav-short">Sim</span></span>
        </a>
      </nav>
    </Floating>
  );
}

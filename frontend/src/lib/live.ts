// Live updates from GET /api/stream (backend/app/events.py): the rules for what matters to you. Pure functions, so they
// can be tested (tests/live.test.ts). The connection itself is in liveStore.ts.

export type LiveKind = 'alert' | 'incident' | 'page' | 'news' | 'list';

/** How to simulate a real event (backend/app/simulation/from_event.py). "user": an area alert, placed where you are. */
export interface SimHint { hazard: string; at: 'point' | 'user'; lat?: number; lng?: number; size?: number; realSize?: number }

export interface AlertData {
  id: number; source: string; event: string | null; headline: string | null; severity: string | null; urgency: string | null;
  sender: string | null; bbox: [number, number, number, number] | null; ended: boolean; reason: string | null; expires: string | null;
  hazard?: string | null; simulate?: SimHint | null; demo?: boolean;
}
export interface IncidentData {
  id: string; type: string | null; lat: number; lng: number; time: string; source: string;
  hazard?: string | null; simulate?: SimHint | null; demo?: boolean;
}
export interface PageData { type: 'new' | 'changed'; url: string; title: string; excerpt: string; sourceName: string; topics: string[]; site: string; published: string | null }
export interface NewsData { url: string; title: string; excerpt: string; monitor: string; topic: string; site: string }
export interface ListData { slug: string; title: string; rows: number; mapped: number; asOf: string }

export type LiveEvent =
  | { id: number; kind: 'alert'; at: string; data: AlertData }
  | { id: number; kind: 'incident'; at: string; data: IncidentData }
  | { id: number; kind: 'page'; at: string; data: PageData }
  | { id: number; kind: 'news'; at: string; data: NewsData }
  | { id: number; kind: 'list'; at: string; data: ListData };

export interface Here { lat: number; lng: number }

/** Seattle Fire calls this close count as near you. */
export const INCIDENT_NEAR_M = 1000;
const SERIOUS = new Set(['Extreme', 'Severe']);

const metres = (a: Here, b: Here) => {
  const R = 6371000;
  const dLat = ((b.lat - a.lat) * Math.PI) / 180;
  const dLng = ((b.lng - a.lng) * Math.PI) / 180;
  const h = Math.sin(dLat / 2) ** 2 + Math.cos((a.lat * Math.PI) / 180) * Math.cos((b.lat * Math.PI) / 180) * Math.sin(dLng / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(h));
};

/** True when an alert's box covers the point. An alert without a shape covers you only if it is serious. */
export function alertCovers(a: AlertData, here: Here | null): boolean {
  if (!here) return SERIOUS.has(a.severity ?? '');
  if (!a.bbox) return SERIOUS.has(a.severity ?? '');
  const [w, s, e, n] = a.bbox;
  return here.lng >= w && here.lng <= e && here.lat >= s && here.lat <= n;
}

/** Should this event interrupt you (a toast)? City-wide web updates do; alerts and 911 calls only near you. */
export function isRelevant(ev: LiveEvent, here: Here | null): boolean {
  switch (ev.kind) {
    case 'alert': return alertCovers(ev.data, here);
    case 'incident': return !!here && metres(here, ev.data) <= INCIDENT_NEAR_M;
    case 'page': return ev.data.type === 'new' || ev.data.topics.includes('outages');
    case 'news': return true;
    case 'list': return false;
  }
}

/** Worth a system notification when the app is in the background: a new alert that covers you. */
export function isUrgent(ev: LiveEvent, here: Here | null): boolean {
  return ev.kind === 'alert' && !ev.data.ended && alertCovers(ev.data, here);
}

/** Does this event change what the briefing would say? */
export function affectsBriefing(ev: LiveEvent, here: Here | null): boolean {
  return ev.kind === 'page' || ev.kind === 'news' || (ev.kind === 'alert' && alertCovers(ev.data, here));
}

/** One plain line for a toast or the live feed. */
export function describe(ev: LiveEvent): string {
  switch (ev.kind) {
    case 'alert': {
      const what = ev.data.headline || ev.data.event || 'Official alert';
      return ev.data.ended ? `Ended: ${ev.data.event ?? what}` : `${ev.data.sender ? `${ev.data.sender}: ` : ''}${what}`;
    }
    case 'incident': return `Seattle Fire 911 nearby: ${ev.data.type ?? 'call'}`;
    case 'page': return `${ev.data.type === 'new' ? 'New' : 'Updated'} on ${ev.data.sourceName}: ${ev.data.title}`;
    case 'news': return `News: ${ev.data.title}`;
    case 'list': return `${ev.data.title}: ${ev.data.rows} places, ${ev.data.mapped} on the map`;
  }
}

/** The link to open for an event, if any. */
export function linkOf(ev: LiveEvent): string | null {
  return ev.kind === 'page' || ev.kind === 'news' ? ev.data.url : null;
}

// ---------------------------------------------------------------- an event happening: notify and simulate

/** The simulator's data region (routers/simulate.py: the Seattle box plus about 10 km). */
export const SIM_REGION = { s: 47.48 - 0.09, n: 47.75 + 0.09, w: -122.46 - 0.13, e: -122.22 + 0.13 };
export const inSimRegion = (p: Here) => p.lat >= SIM_REGION.s && p.lat <= SIM_REGION.n && p.lng >= SIM_REGION.w && p.lng <= SIM_REGION.e;

export interface SimScenario { hazard: string; origin: Here; event: Here; size?: number }

/** The simulation for a real event and where you are, or null when it can't be simulated here. */
/** A point snapped to a 0.01 degree grid (about 1 km): close enough to simulate an area alert, not a position. */
export const coarse = (p: Here): Here => ({ lat: Math.round(p.lat * 100) / 100, lng: Math.round(p.lng * 100) / 100 });

export function simScenario(ev: LiveEvent, here: Here | null): SimScenario | null {
  if (!here || (ev.kind !== 'alert' && ev.kind !== 'incident')) return null;
  const hint = ev.data.simulate;
  if (!hint || (ev.kind === 'alert' && ev.data.ended)) return null;
  // An area alert is simulated around you; its centre is snapped to about 1 km so it does not give away where you are.
  const event = hint.at === 'user' ? coarse(here) : hint.lat != null && hint.lng != null ? { lat: hint.lat, lng: hint.lng } : null;
  if (!event || !inSimRegion(here) || !inSimRegion(event)) return null;
  return { hazard: hint.hazard, origin: here, event, size: hint.size };
}

/** A TEST event is about you: it is moved to about where you are now (to ~1 km) (its danger zone covers you and its box contains you),
 *  whatever place it was sent with (SoDo, Pike Place). Real events are never moved. */
export function personalizeTest(ev: LiveEvent, here: Here): LiveEvent {
  if ((ev.kind !== 'alert' && ev.kind !== 'incident') || !ev.data.demo) return ev;
  // Snapped to about 1 km: the event's place goes to the server (POST /api/simulate/zones) and into the link, and it
  // must not give away where you are. Its zone still covers you (the test hurricane and earthquake reach kilometres).
  const { lat, lng } = coarse(here);
  const simulate = ev.data.simulate ? { ...ev.data.simulate, at: 'point' as const, lat, lng } : ev.data.simulate;
  if (ev.kind === 'alert') {
    return { ...ev, data: { ...ev.data, simulate, bbox: [lng - 0.05, lat - 0.05, lng + 0.05, lat + 0.05] } };
  }
  return { ...ev, data: { ...ev.data, simulate, lat, lng } };
}

/** An event happening to you: a new alert that covers you, or a fire or hazmat 911 call near you, that can be simulated. */
export function isHappeningToYou(ev: LiveEvent, here: Here | null): boolean {
  if (!simScenario(ev, here)) return false;
  return ev.kind === 'alert' ? alertCovers(ev.data, here) : isRelevant(ev, here);
}

const fix = (n: number) => n.toFixed(5).replace(/\.?0+$/, '');

/** The simulator link that starts this scenario right away (simulator/scenario.ts decodes it; `live` marks a real event).
 *  It never carries your position: `k` is the key under which the app kept it in this browser (lib/simOrigin.ts), and
 *  `p=1` runs the simulation privately (the server gets only the event; simulator/private.ts does the rest). */
export function simulatorHash(sc: SimScenario, title: string, test = false, originKey?: string): string {
  const q = new URLSearchParams();
  q.set('h', sc.hazard);
  q.set('e', `${fix(sc.event.lat)},${fix(sc.event.lng)}`);
  q.set('p', '1');
  if (originKey) q.set('k', originKey);
  if (sc.size != null) q.set('s', String(sc.size));
  q.set('m', 'walk');
  q.set('live', test ? 'test' : '1');
  q.set('t', title.slice(0, 120));
  return q.toString().replace(/%2C/gi, ',');
}

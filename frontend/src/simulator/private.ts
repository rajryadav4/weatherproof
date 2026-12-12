// Private simulation: the simulation of an event happening near you, without sending where you are to the Weatherproof
// server. The server gets only the event (POST /api/simulate/zones: zones, guidance per status, safe places around the
// event); this file does the rest in the browser, with the same rules as POST /api/simulate (routers/simulate.py):
// your status, the safe place to go to, high ground or a way out of the wind, the route (public OSRM, like the app's
// other directions) and the guidance. The result has the same shape as the server's, so the page shows it the same way.
// The routing service sees the route's two end points, nothing else; the share link never contains your position.

import type { Position } from 'geojson';
import { ApiError, apiRequest } from '../api';
import { fetchDriveRoutes, fetchWalkRoute, type RawRoute } from '../lib/osrm';
import type { Action, Destination, Level, Place, SimResult, SimRoute, UserStatus, ZoneGeometry } from './api';
import { bearing, meters, polygonTester } from './geo';
import type { LatLng, Scenario } from './scenario';

interface Candidate { place: Omit<Place, 'distanceM'>; rank: number; inSevere: boolean; inModerate: boolean }
interface Plan { action: Action; actionLabel: string; headline: string; now: string; guidance: string[] }
export interface ZonesResult {
  scenario: Omit<SimResult['scenario'], 'origin' | 'mode'>;
  disclaimer: string;
  affected: SimResult['affected'];
  growth: SimResult['growth'];
  cells: SimResult['cells'];
  timeline: SimResult['timeline'];
  plans: Record<UserStatus, Plan>;
  places: Candidate[];
  highGround: { lat: number; lng: number; elevationM: number }[];
  rules: {
    downwind: number | null; highGroundM: number | null; indoorRefuge: boolean; indoorHazard: boolean;
    underground: string[]; openGround: string[]; leaveAfterMin: number; firstWaveMin: number | null; escapeAlongWind: boolean;
  };
}

const COMPASS = ['north', 'northeast', 'east', 'southeast', 'south', 'southwest', 'west', 'northwest'];
const compass = (deg: number) => COMPASS[Math.round((((deg % 360) + 360) % 360) / 45) % 8];
const fmtDistance = (m: number) => (m >= 1000 ? `${(m / 1000).toFixed(1)} km` : `${Math.round(m / 10) * 10} m`);
const angleDiff = (a: number, b: number) => { const d = Math.abs((((a - b) % 360) + 360) % 360); return d > 180 ? 360 - d : d; };
const pos = (p: LatLng): Position => [p.lng, p.lat];

/** The point `dist` metres from `p` on bearing `deg`. */
export function move(p: LatLng, deg: number, dist: number): LatLng {
  const R = 6_371_008.8, d = dist / R, b = (deg * Math.PI) / 180, la = (p.lat * Math.PI) / 180, lo = (p.lng * Math.PI) / 180;
  const la2 = Math.asin(Math.sin(la) * Math.cos(d) + Math.cos(la) * Math.sin(d) * Math.cos(b));
  const lo2 = lo + Math.atan2(Math.sin(b) * Math.sin(d) * Math.cos(la), Math.cos(d) - Math.sin(la) * Math.sin(la2));
  return { lat: (la2 * 180) / Math.PI, lng: (lo2 * 180) / Math.PI };
}

type Test = (lng: number, lat: number) => boolean;
const never: Test = () => false;

function testers(z: ZonesResult): Record<Level, Test> {
  const of = (level: Level) => {
    const f = z.affected.features.find((x) => x.properties.level === level);
    return f ? polygonTester(f.geometry as ZoneGeometry) : never;
  };
  return { severe: of('severe'), moderate: of('moderate') };
}

/** Points every `step` metres along a line of [lng, lat] positions. */
function densify(coords: Position[], step = 25): Position[] {
  const out: Position[] = [];
  for (let i = 1; i < coords.length; i++) {
    const a = coords[i - 1], b = coords[i];
    const n = Math.max(1, Math.ceil(meters(a, b) / step));
    for (let k = 0; k < n; k++) out.push([a[0] + ((b[0] - a[0]) * k) / n, a[1] + ((b[1] - a[1]) * k) / n]);
  }
  if (coords.length) out.push(coords[coords.length - 1]);
  return out;
}

/** Metres of the line inside the severe and moderate zones, and how many separate stretches cross the severe zone. */
export function dangerOf(coords: Position[], t: Record<Level, Test>): { severe: number; moderate: number; parts: number } {
  const pts = densify(coords);
  let severe = 0, moderate = 0, parts = 0, was = false;
  for (let i = 1; i < pts.length; i++) {
    const mid: Position = [(pts[i - 1][0] + pts[i][0]) / 2, (pts[i - 1][1] + pts[i][1]) / 2];
    const len = meters(pts[i - 1], pts[i]);
    const inS = t.severe(mid[0], mid[1]);
    if (inS) severe += len; else if (t.moderate(mid[0], mid[1])) moderate += len;
    if (inS && !was) parts += 1;
    was = inS;
  }
  return { severe, moderate, parts };
}

export function statusOf(o: LatLng, t: Record<Level, Test>): UserStatus {
  return t.severe(o.lng, o.lat) ? 'inside_severe' : t.moderate(o.lng, o.lat) ? 'inside_moderate' : 'outside';
}

/** The same ranking as routers/simulate.py score_place (lower is better; null = never), without the terrain check. */
export function scorePlace(c: Candidate & { distanceM: number; crossesSevere: boolean }, z: ZonesResult, status: UserStatus): number | null {
  const r = z.rules, hazard = z.scenario.hazard, p = c.place;
  if (c.inSevere && !r.indoorRefuge) return null;
  let score = Math.max(c.distanceM, 50) * (1 + 0.5 * (c.rank - 1));
  if (hazard === 'conflict') score *= r.underground.includes(p.kind) ? 1 : 3;
  else if (hazard === 'earthquake') score *= r.openGround.includes(p.kind) ? 1 : 4;
  else if (c.inModerate && !r.indoorHazard) score *= hazard === 'tsunami' || hazard === 'flood' ? 4 : 2.5;
  if (c.crossesSevere && status !== 'inside_severe') score *= 2;
  if (r.downwind !== null) {
    const ev = z.scenario.event;
    if (angleDiff(bearing([ev.lng, ev.lat], [p.lng, p.lat]), r.downwind) < 50) score *= 2;
  }
  return score;
}

function reasonOf(c: Candidate & { distanceM: number }, z: ZonesResult): string {
  const p = c.place, r = z.rules, hazard = z.scenario.hazard;
  const where = c.inSevere ? 'inside the zone, but indoors is the refuge' : !c.inModerate ? 'outside the danger zone' : 'outside the severe zone';
  const base = `${p.kindLabel}, ${fmtDistance(c.distanceM)} away, ${where}`;
  if (hazard === 'conflict' && r.underground.includes(p.kind)) return `${base}. Underground is the safest place in an air raid, so it beats leaving the city.`;
  if (hazard === 'earthquake' && r.openGround.includes(p.kind)) return `${base}. Open ground away from buildings, where neighbours meet after a quake.`;
  if (r.downwind !== null) return `${base}, out of the path of the wind-driven spread.`;
  if (hazard === 'heat' || hazard === 'winter' || hazard === 'air_quality') return `${base}: a public building to cool down, warm up or breathe cleaner air.`;
  return `${base}.`;
}

function highGround(o: LatLng, z: ZonesResult): Destination | null {
  let best: { d: number; g: ZonesResult['highGround'][number] } | null = null;
  for (const g of z.highGround) {
    const d = meters(pos(o), [g.lng, g.lat]);
    if (!best || d < best.d) best = { d, g };
  }
  if (!best) return null;
  const dir = compass(bearing(pos(o), [best.g.lng, best.g.lat]));
  return { type: 'area', area: { kind: 'high_ground', name: `High ground ${fmtDistance(best.d)} ${dir}`, lat: best.g.lat, lng: best.g.lng,
    elevationM: best.g.elevationM, distanceM: Math.round(best.d) },
  reason: `Ground about ${best.g.elevationM} m above sea level, outside the flooded area: the nearest high ground.` };
}

function escapeArea(o: LatLng, z: ZonesResult, t: Record<Level, Test>): Destination | null {
  const down = z.rules.downwind;
  if (down === null) return null;
  const options: [number, string][] = [[down + 90, 'across the wind'], [down - 90, 'across the wind'], [down + 180, 'upwind']];
  for (let dist = 300; dist <= 6000; dist += 300) {
    for (const [b, label] of options) {
      const p = move(o, ((b % 360) + 360) % 360, dist);
      if (!t.severe(p.lng, p.lat) && !t.moderate(p.lng, p.lat)) {
        return { type: 'area', area: { kind: 'open_area', name: `Open area ${fmtDistance(dist)} ${compass(b)}`, lat: p.lat, lng: p.lng, distanceM: dist },
          reason: `The nearest point outside the danger zone, ${label} of the spread.` };
      }
    }
  }
  return null;
}

/** Status, destination, alternatives, route and guidance for `origin`, from the server's origin-free zones. */
export async function planLocally(z: ZonesResult, origin: LatLng, mode: 'walk' | 'drive', signal?: AbortSignal): Promise<SimResult> {
  const t = testers(z);
  const status = statusOf(origin, t);
  const hazard = z.scenario.hazard;

  const scored = z.places
    .map((c) => {
      const distanceM = Math.round(meters(pos(origin), [c.place.lng, c.place.lat]));
      const crossesSevere = dangerOf([pos(origin), [c.place.lng, c.place.lat]], t).severe > 0;
      return { ...c, distanceM, crossesSevere };
    })
    .map((c) => ({ c, s: scorePlace(c, z, status) }))
    .filter((x): x is { c: typeof x.c; s: number } => x.s !== null)
    .sort((a, b) => a.s - b.s);
  const options: Destination[] = scored.slice(0, 3).map(({ c }) => ({
    type: 'place', place: { ...c.place, distanceM: c.distanceM } as Place, reason: reasonOf(c, z),
  }));

  let area = status !== 'outside' && z.rules.highGroundM !== null ? highGround(origin, z) : null;
  if (!area && status !== 'outside' && z.rules.escapeAlongWind) area = escapeArea(origin, z, t);
  let destination: Destination | null = options[0] ?? null;
  let alternatives: Destination[];
  if (area && (!destination || (z.rules.highGroundM !== null && area.area!.distanceM * 1.25 < destination.place!.distanceM))) {
    destination = area;
    alternatives = options.slice(0, 2);
  } else {
    alternatives = [...options.slice(1, 3), ...(area ? [area] : [])];
  }

  let route: SimRoute | null = null;
  if (destination) {
    const d = (destination.place ?? destination.area)!;
    const to = { lat: d.lat, lng: d.lng };
    let raws: RawRoute[] = [];
    try {
      raws = mode === 'walk' ? [await fetchWalkRoute(origin, to, signal)] : await fetchDriveRoutes(origin, to, signal);
    } catch (e) {
      if (signal?.aborted) throw e;
    }
    const cands = raws.length
      ? raws.map((r) => ({ engine: 'osrm' as const, coords: r.coords.map(([la, ln]) => [ln, la] as Position), distanceM: r.distance, durationS: r.duration,
        steps: r.steps.map((s) => ({ instruction: s.instruction, distanceM: Math.round(s.distanceM) })) }))
      : [(() => {  // no routing service: a straight line, as the server does
        const dist = meters(pos(origin), [to.lng, to.lat]);
        return { engine: 'straight_line' as const, coords: [pos(origin), [to.lng, to.lat]] as Position[], distanceM: dist,
          durationS: dist / (mode === 'walk' ? 1.3 : 8), steps: [{ instruction: `Head ${compass(bearing(pos(origin), [to.lng, to.lat]))} to ${d.name}`, distanceM: Math.round(dist) }] };
      })()];
    const already = status !== 'outside' || hazard === 'conflict';
    const metrics = cands.map((c) => dangerOf(c.coords, t));
    const cost = (i: number) => cands[i].distanceM + 25 * metrics[i].severe + (already ? 0 : 4 * metrics[i].moderate);
    const best = cands.map((_, i) => i).sort((a, b) => cost(a) - cost(b))[0];
    const c = cands[best], m = metrics[best];
    route = {
      engine: c.engine, geometry: { type: 'LineString', coordinates: c.coords }, distanceM: Math.round(c.distanceM), durationS: Math.round(c.durationS),
      steps: c.steps, avoidsDanger: status !== 'inside_severe' ? m.severe < 20 : m.parts <= 1,
      dangerM: { severe: Math.round(m.severe), moderate: Math.round(m.moderate) }, candidates: cands.length,
    };
  }

  const plan = z.plans[status];
  const steps = [...plan.guidance];
  const timeline = z.timeline.map((x) => ({ ...x }));
  if (destination && route) {
    const name = (destination.place ?? destination.area)!.name;
    const minutes = Math.max(1, Math.round(route.durationS / 60));
    const how = mode === 'walk' ? 'on foot' : 'by car';
    let go = `Go to ${name}: ${fmtDistance(route.distanceM)}, about ${minutes} min ${how}.`;
    if (plan.action === 'shelter_in_place') go = `If you are told to evacuate, go to ${name} (${minutes} min ${how}), across the wind.`;
    else if (status === 'outside') go = `If you need a safe place, the nearest suitable one is ${name} (${minutes} min ${how}).`;
    steps.splice(Math.min(steps.length, hazard === 'earthquake' ? 4 : 1), 0, go);
    if (plan.action !== 'shelter_in_place') {
      const leave = z.rules.leaveAfterMin;
      timeline.push({ tMinutes: leave, label: `Leave for ${name}.` });
      timeline.push({ tMinutes: Math.round((leave + route.durationS / 60) * 10) / 10, label: `Arrive at ${name} (${minutes} min ${how}).` });
    }
    const first = z.rules.firstWaveMin;
    if (hazard === 'tsunami' && status !== 'outside' && first !== null && route.durationS / 60 > first) {
      steps.unshift('The first wave may arrive before you reach high ground. If the water is coming, go up now: the third floor or higher of a sturdy concrete building.');
    }
    if (!route.avoidsDanger) steps.push('No route fully avoids the danger zone: keep to the route shown and move quickly through it.');
  }
  timeline.sort((a, b) => a.tMinutes - b.tMinutes);

  return {
    scenario: { ...z.scenario, origin, mode, sources: [...z.scenario.sources, 'Your position stayed on this device: worked out in your browser'] },
    disclaimer: z.disclaimer, affected: z.affected, growth: z.growth, cells: z.cells,
    userStatus: status, action: plan.action, actionLabel: plan.actionLabel, headline: plan.headline, now: plan.now, guidance: steps,
    destination, alternatives, route, timeline,
  };
}

/** Run a simulation without sending the user's position: the event to the server, the rest here. */
export async function runPrivateSimulation(s: Scenario, signal?: AbortSignal): Promise<SimResult> {
  if (!s.origin || !s.event) throw new Error('Place yourself and the event on the map first.');
  const params: Record<string, unknown> = {};
  if (['wildfire', 'hazmat', 'storm', 'air_quality', 'volcano'].includes(s.hazard)) { params.windDeg = s.windDeg; params.windKmh = s.windKmh; }
  if (s.hazard === 'tsunami') params.scenario = s.tsunami;
  if (s.hazard === 'flood') params.depthM = s.depthM;
  let z: ZonesResult;
  try {
    z = await apiRequest.post<ZonesResult>('/api/simulate/zones', { hazard: s.hazard, event: { lat: s.event.lat, lng: s.event.lng, size: s.size, params } }, signal);
  } catch (e) {
    if (e instanceof ApiError) throw new Error(e.status === null ? "Can't reach the Weatherproof server. Check the connection and try again." : e.message);
    throw e;
  }
  return planLocally(z, s.origin, s.mode, signal);
}

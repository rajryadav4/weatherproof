// Map-first survival mode. The map stays on screen and becomes the guidance: your position, the danger
// area shaded, the chosen safe place marked, the walking route drawn bold, a big direction arrow with
// distance and time to go, and the next turn. "Navigate" follows you (watchPosition, only while
// navigating); "Simulate" plays the walk for demos. Instructions sit in a collapsible sheet / side panel.

import { useEffect, useMemo, useRef, useState } from 'react';
import { api, errorMessage, type Alert } from '../../api';
import { useApp } from '../../context';
import { useNearestPlaces, useSafeAreas } from '../../hooks/safety';
import { useTripRunner, type TripPlan } from '../../hooks/useTripRunner';
import type { DangerAlerts } from '../../lib/danger';
import { isAbort } from '../../lib/format';
import { bearing, circleRing, cumulative, distM, pointAt, type LatLng, type Pt } from '../../lib/geo';
import { fetchWalkRoute, type RawRoute } from '../../lib/osrm';
import { loadContacts } from '../../lib/storage';
import { hush, say } from '../../lib/voice';
import { speechLang } from '../../lib/lang';
import { cleanPhone, mapLink, smsHref } from '../../lib/walk';
import { formatDistance } from '../../lib/format';
import NavChip, { type NavInfo } from '../trip/NavChip';
import SurvivalSheet, { type ShareInfo, type Target } from './SurvivalSheet';

interface Props {
  hazard: string;
  hazardLabel: string;
  alert: Alert | null;
  otherAlerts: Alert[];
  danger: DangerAlerts;
  onExit: () => void;
  mode?: 'survival' | 'navigate';
  /** Navigate mode: the place to walk to. */
  preset?: Target | null;
  /** Road closures found on the web: a route that passes one offers a detour. */
  closures?: { lat: number; lng: number; title: string }[];
  /** An event's simulated danger zone (Take me to safety), drawn instead of the demo circle. */
  zone?: GeoJSON.FeatureCollection | null;
  /** Safe places already chosen in this browser (Take me to safety, simulator/private.ts). When given, the server is not
   *  asked for places near you, so your position is not sent. */
  places?: Target[] | null;
}

let planSeq = 0;

export default function SurvivalView({ hazard, hazardLabel, alert, otherAlerts, danger, onExit, mode = 'survival', preset = null, closures = [], zone = null, places = null }: Props) {
  const { ctrl, location, locate, toast } = useApp();
  const [pendingNav, setPendingNav] = useState(false);
  const nearest = useNearestPlaces(places ? null : location, hazard, 4);
  const safeAreas = useSafeAreas(places ? null : location, hazard);
  const [choice, setChoice] = useState<Target | null>(preset);
  useEffect(() => { if (preset) setChoice(preset); }, [preset]);
  const [voice, setVoice] = useState(true);
  const [route, setRoute] = useState<{ key: string; data: RawRoute | null; error: string | null } | null>(null);
  const [nav, setNav] = useState<TripPlan | null>(null);
  const [rerouteFrom, setRerouteFrom] = useState<LatLng | null>(null);
  const progress = useTripRunner(nav, danger);

  // Destinations: suitable places in low-exposure areas first (when the outlook API has them), then the nearest.
  const targets = useMemo<Target[]>(() => {
    const fromAreas: Target[] = (safeAreas.data?.places ?? []).map((p) => ({
      id: `p${p.id}`, lat: p.lat, lng: p.lng, name: p.name || p.kindLabel, detail: p.kindLabel, distanceM: p.distanceM,
      reason: p.reason, kind: p.kind, address: p.address, openingHours: p.openingHours,
    }));
    const near: Target[] = nearest.places.map((p) => ({
      id: `p${p.id}`, lat: p.lat, lng: p.lng, name: p.name || p.kindLabel, detail: p.kindLabel, distanceM: p.distanceM,
      kind: p.kind, address: p.address, openingHours: p.openingHours,
    }));
    const seen = new Set<string>();
    if (places) return places.filter((t) => !t.area);
    return [...fromAreas, ...near].filter((t) => (seen.has(t.id) ? false : (seen.add(t.id), true)));
  }, [safeAreas.data, nearest.places, places]);
  const areas = useMemo<Target[]>(() => places ? places.filter((t) => t.area) : (safeAreas.data?.areas ?? []).map((a) => ({
    id: `a${a.cellId}`, lat: a.lat, lng: a.lng, name: 'Safer area', detail: a.reason, distanceM: a.distanceM, reason: a.reason, area: true,
  })), [safeAreas.data, places]);

  // High ground nearby beats a shelter far away (tsunami, flood): take a safer area when it is under half the walk.
  const nearArea = areas[0] && (!targets[0] || areas[0].distanceM < targets[0].distanceM * 0.5) ? areas[0] : null;
  const target = choice ?? nearArea ?? targets[0] ?? null;
  // Plan from where the person was when the place was chosen (or from a re-route), not from every new fix: each fix
  // used to fetch the route again, redraw it and re-fit the map, so the map could not be moved.
  const [anchor, setAnchor] = useState<LatLng | null>(null);
  useEffect(() => { if (!anchor && location) setAnchor(location); }, [anchor, location]);
  // A GPS fix that arrives later (or after a demo or map point) moves the planned start to where you really are.
  useEffect(() => {
    if (!nav && !rerouteFrom && location?.source === 'gps' && anchor && distM(anchor, location) > 40) setAnchor(location);
  }, [location, anchor, nav, rerouteFrom]);
  useEffect(() => { setAnchor(null); }, [target?.id]);
  const start = rerouteFrom ?? anchor ?? location;
  const key = target && start ? `${start.lat.toFixed(5)},${start.lng.toFixed(5)}>${target.id}` : null;

  // Fetch the walking route as soon as there is a place: the map shows the way without a click.
  useEffect(() => {
    if (!key || !target || !start) { setRoute(null); return; }
    const c = new AbortController();
    setRoute({ key, data: null, error: null });
    fetchWalkRoute(start, target, c.signal)
      .then((r) => setRoute({ key, data: r, error: null }))
      .catch((e) => { if (!isAbort(e) && !c.signal.aborted) setRoute({ key, data: null, error: e instanceof Error ? e.message : 'No walking route found.' }); });
    return () => c.abort();
  }, [key]);

  const ready = route?.key === key ? route.data : null;

  // Road closures on the route: warn, and offer a route around them (Valhalla with the closures excluded).
  const [detour, setDetour] = useState<{ state: 'idle' | 'busy' | 'done' | 'none'; msg?: string }>({ state: 'idle' });
  useEffect(() => { setDetour({ state: 'idle' }); }, [key]);
  const blocked = useMemo(() => {
    if (!ready || !closures.length) return [];
    return closures.filter((c) => ready.coords.some(([la, ln], i) => i % 2 === 0 && distM({ lat: la, lng: ln }, c) < 80));
  }, [ready, closures]);
  const detourAround = async () => {
    if (!ready || !start || !target || !blocked.length) return;
    setDetour({ state: 'busy' });
    try {
      const r = await api.routeAvoid(start, target, blocked.map((b) => ({ lat: b.lat, lng: b.lng, radiusM: 120 })));
      const coords = r.coords as Pt[];
      let at = 0;
      const steps = r.steps.map((st, i) => {
        const loc: Pt = st.lat != null && st.lng != null ? [st.lat, st.lng] : coords[Math.min(coords.length - 1, Math.round((i / Math.max(1, r.steps.length)) * coords.length))];
        const out = { instruction: st.instruction, distanceM: st.distanceM, at, type: i === 0 ? 'depart' : i === r.steps.length - 1 ? 'arrive' : 'turn', location: loc };
        at += st.distanceM;
        return out;
      });
      setRoute({ key: key!, data: { coords, duration: r.duration, distance: r.distance, steps }, error: null });
      setDetour({ state: 'done', msg: `Detour found: ${formatDistance(r.distance)}, avoiding ${blocked.map((b) => b.title).join(', ')}.` });
    } catch (e) {
      setDetour({ state: 'none', msg: errorMessage(e, 'detour') });
    }
  };

  // Map: night palette for contrast, no crime layers, the danger area, safer areas and the bold route.
  useEffect(() => {
    ctrl.setDark(true);
    ctrl.setRiskMode('none', { noAmbient: true });
    ctrl.setRisk(null);
    ctrl.closePopup();
    return () => { ctrl.setRiskMode('none'); ctrl.clearRoutes(); ctrl.setEndpoints(null, null); ctrl.setDangerArea(null); ctrl.setSafeAreas([]); ctrl.setHazardZones(null); };
  }, [ctrl]);

  useEffect(() => {
    // A DEMO alert has no official area: shade a circle around the user so the map shows what "danger here" means.
    if (zone) { ctrl.setDangerArea(zone); return; }
    if (alert?.demo && location) {
      ctrl.setDangerArea({ type: 'FeatureCollection', features: [{ type: 'Feature', properties: {}, geometry: { type: 'Polygon', coordinates: [circleRing(location, 450)] } }] });
    } else ctrl.setDangerArea(null);
  }, [ctrl, alert, location, zone]);

  useEffect(() => {
    if (!location) return;
    const c = new AbortController();
    const d = 0.03;
    api.hazardZones(hazard, [location.lng - d * 1.5, location.lat - d, location.lng + d * 1.5, location.lat + d], c.signal)
      .then((fc) => ctrl.setHazardZones(fc)).catch(() => ctrl.setHazardZones(null));
    return () => c.abort();
  }, [ctrl, hazard, location]);

  useEffect(() => { ctrl.setSafeAreas(areas.map((a) => ({ lat: a.lat, lng: a.lng, title: a.reason ?? 'Safer area' })), (i) => setChoice(areas[i])); }, [ctrl, areas]);

  useEffect(() => {
    if (!ready || !target) { ctrl.clearRoutes(); ctrl.setEndpoints(null, target); return; }
    ctrl.drawRoutes([{ coords: ready.coords, role: 'best', duration: ready.duration }], 0, null, { guide: true });
    ctrl.setEndpoints(null, target, true);
    if (!nav) ctrl.fit(ready.coords, 17, 0.42);
  }, [ctrl, ready, target]);

  const startNav = (simulate: boolean) => {
    if (!ready || !target || !start) return;
    setNav({
      id: ++planSeq, coords: ready.coords, duration: ready.duration, distance: ready.distance, steps: ready.steps,
      from: { ...start, name: 'Your location' }, to: { lat: target.lat, lng: target.lng, name: target.name, safe: true },
      mode: 'walk', simulate, survival: true,
    });
  };
  // Navigate starts from where you really are: a fresh GPS fix, and a new route when you are away from the planned start.
  const begin = async (simulate: boolean) => {
    if (!ready || !target || !start) return;
    if (!simulate) {
      try {
        const fix = await locate();
        if (distM(fix, start) > 40) {
          setRerouteFrom({ lat: fix.lat, lng: fix.lng });
          setPendingNav(true);
          toast('Planning the route from where you are…', { duration: 3000 });
          return;
        }
      } catch (e) {
        toast(`${e instanceof Error ? e.message : 'Could not get your location.'} Guidance starts from the marked start point.`, { duration: 7000 });
      }
    }
    startNav(simulate);
  };
  useEffect(() => {
    if (pendingNav && ready) { setPendingNav(false); startNav(false); }
  }, [pendingNav, ready]); // eslint-disable-line react-hooks/exhaustive-deps

  const stop = () => { setNav(null); setRerouteFrom(null); };
  const reroute = () => {
    if (!progress) return;
    const live = nav && !nav.simulate;
    setRerouteFrom({ lat: progress.pos[0], lng: progress.pos[1] });
    setNav(null);
    if (live) setPendingNav(true);
  };
  // Off the route for 8 seconds while walking: re-route from where you are, without asking.
  useEffect(() => {
    if (!nav || nav.simulate || !progress?.offRoute || progress.arrived) return;
    const t = window.setTimeout(() => { toast('Off the route: finding a new way from where you are.', { duration: 4000 }); reroute(); }, 8000);
    return () => window.clearTimeout(t);
  }, [nav, progress?.offRoute, progress?.arrived]); // eslint-disable-line react-hooks/exhaustive-deps
  const choose = (t: Target) => { setNav(null); setRerouteFrom(null); setChoice(t); };

  // Spoken turn-by-turn directions: the first turn when walking starts, each new turn, and the arrival.
  const lastSaid = useRef('');
  useEffect(() => {
    if (!nav || !progress || !voice) return;
    const line = progress.arrived ? `You have arrived at ${target?.name ?? 'your destination'}.`
      : progress.offRoute ? 'You are off the route. Tap re-route, or head back to the line on the map.'
      : progress.nextStep ? `In ${formatDistance(progress.distToNext)}, ${progress.nextStep.instruction}.` : '';
    const key = progress.arrived ? 'arrived' : progress.offRoute ? 'off' : progress.nextStep?.instruction ?? '';
    if (line && key !== lastSaid.current) { lastSaid.current = key; say(line, undefined, speechLang('en')); }
  }, [nav, progress, voice, target?.name]);
  useEffect(() => { if (!nav) lastSaid.current = ''; }, [nav]);
  useEffect(() => () => hush(), []);

  // The safety list: one message with the alert and where you are, ready to send.
  const share = useMemo<ShareInfo | null>(() => {
    const people = loadContacts();
    if (!people.length) return null;
    const where = location ? ` My location: ${mapLink(location)}` : '';
    const going = target ? ` I am heading to ${target.name}.` : '';
    const what = String(alert?.headline || alert?.event || hazardLabel).replace(/[.\s]+$/, '');
    const text = `Weatherproof alert: ${what}. I may be in the affected area.${where}${going} Sent from Weatherproof.`;
    const all = `sms:${people.map((c) => cleanPhone(c.phone)).join(',')}?&body=${encodeURIComponent(text)}`;
    return { all, text, each: people.map((c) => ({ name: c.name, href: smsHref(c.phone, text) })) };
  }, [location, target, alert, hazardLabel]);

  const info: NavInfo | null = useMemo(() => {
    if (!target) return null;
    if (nav && progress) {
      return {
        heading: progress.heading, remainingM: progress.remainingM, remainingS: progress.remainingS, toName: target.name,
        nextStep: progress.nextStep, distToNext: progress.distToNext, arrived: progress.arrived, offRoute: progress.offRoute, safe: true,
      };
    }
    if (!ready) return null;
    const acc = cumulative(ready.coords);
    const first: Pt = ready.coords[0];
    const next = ready.steps.find((s) => s.type !== 'depart') ?? null;
    return {
      heading: bearing(first, pointAt(ready.coords, acc, 30)), remainingM: ready.distance, remainingS: ready.duration,
      toName: target.name, nextStep: next, distToNext: next ? next.at : ready.distance, arrived: false, safe: true, preview: true,
    };
  }, [nav, progress, ready, target]);

  return (
    <>
      {info && <NavChip info={info} survival />}
      <SurvivalSheet
        hazard={hazard} hazardLabel={hazardLabel} alert={alert} otherAlerts={otherAlerts}
        target={target} targets={targets} areas={areas}
        loading={nearest.loading || (safeAreas.loading && !targets.length)} placesError={nearest.error}
        route={ready} routeError={route?.key === key ? route.error : null} routeLoading={Boolean(key) && !ready && !(route?.key === key && route.error)}
        nav={nav} progress={progress} advice={safeAreas.data?.advice ?? null}
        onChoose={choose} onNavigate={begin} onStop={stop} onReroute={reroute} onExit={onExit}
        closureNote={blocked.length && detour.state !== 'done' ? `Road closure on this route: ${blocked.map((b) => b.title).join(', ')}.` : detour.msg ?? null}
        onDetour={blocked.length && detour.state !== 'done' ? detourAround : null} detourBusy={detour.state === 'busy'}
        mode={mode} voice={voice} onVoice={() => { if (voice) hush(); setVoice(!voice); }} share={share}
      />
    </>
  );
}

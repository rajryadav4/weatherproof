// Weatherproof: a live briefing (Claude + Tavily), official alerts, the hazard outlook, safe places and map-first survival mode.

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { api } from './api';
import { AppContext, requestGps, type AppServices, type ToastOpts, type UserLocation } from './context';
import AlertsView from './components/alerts/AlertsView';
import AskView from './components/ask/AskView';
import SimView from './components/sim/SimView';
import PlanView from './components/plan/PlanView';
import type { Target } from './components/survival/SurvivalSheet';
import { useCalamityNotify } from './hooks/useCalamityNotify';
import { useMonitor } from './hooks/useMonitor';
import { useWebFinds } from './hooks/useWebFinds';
import { distM } from './lib/geo';
import BriefingView from './components/briefing/BriefingView';
import HelpSheet from './components/easy/HelpSheet';
import MapTools from './components/MapTools';
import NavDock from './components/NavDock';
import { Boot, PickBanner, Toast, type ToastState } from './components/Overlays';
import Panel from './components/Panel';
import PlacesView from './components/places/PlacesView';
import { ServerBanner } from './components/ServerBanner';
import SurvivalView from './components/survival/SurvivalView';
import TopBar from './components/TopBar';
import { ALERTS_REFRESH, useActiveAlerts, useAlertsStatus, useHazards, useNearestPlaces, useOutlook, useSafeAreas } from './hooks/safety';
import { useMapBoot } from './hooks/useMapBoot';
import { useOverlays } from './hooks/useOverlays';
import { useSurvival } from './hooks/useSurvival';
import { isDarkHour, seattleClock } from './lib/clock';
import { DangerAlerts } from './lib/danger';
import { describe, inSimRegion, isHappeningToYou, isRelevant, isUrgent, linkOf, personalizeTest, simScenario, simulatorHash, type LiveEvent } from './lib/live';
import { autoSimulate, notify, notifyEvent, onLiveEvent, startLive } from './lib/liveStore';
import { keepSimOrigin } from './lib/simOrigin';
import EventAlarm, { type Alarm } from './components/EventAlarm';
import { guidanceFor } from './lib/guidance';
import { destPoint, runSimulation } from './simulator/api';
import { decodeScenario, defaultScenario, HAZARD_BY_KEY, type HazardKey } from './simulator/scenario';
import type { Alert, NearestPlace } from './api';
import { DEMO_START, type LatLng } from './lib/geo';
import { closeLayer, openLayer, useLayer } from './lib/layerStore';
import { SATELLITE_AVAILABLE } from './lib/map/style';
import { HOME, NAV_START, navStep, type NavState, type View } from './lib/nav';
import { loadPlaces, loadPrefs, loadUi, savePlaces, savePrefs, saveUi, type Prefs, type SavedPlace, type UiPrefs } from './lib/storage';

const VIEWS: View[] = ['briefing', 'ask', 'alerts', 'places', 'plan', 'sim'];
/** Old links: the Tavily screen became Ask Tavily (its live updates are on Now, notifications in Alerts). */
const MOVED: Record<string, View> = { tavily: 'ask' };
const viewFromHash = (): View => {
  const raw = location.hash.replace(/^#\/?/, '');
  const v = (MOVED[raw] ?? raw) as View;
  return VIEWS.includes(v) ? v : HOME;
};

export default function App() {
  const mapEl = useRef<HTMLDivElement>(null);
  const { booted, error, retry } = useMapBoot(mapEl);
  const ctrl = booted?.ctrl ?? null;

  useEffect(() => {
    const c = new AbortController();
    api.health(c.signal).catch(() => undefined);
    return () => c.abort();
  }, []);

  // ---- personal data (this browser only) ----
  const [prefs, setPrefsState] = useState<Prefs>(loadPrefs);
  const [places, setPlacesState] = useState<SavedPlace[]>(loadPlaces);
  const setPrefs = useCallback((p: Prefs) => { setPrefsState(p); savePrefs(p); }, []);
  const setPlaces = useCallback((l: SavedPlace[]) => { setPlacesState(l); savePlaces(l); }, []);
  const [ui, setUi] = useState<UiPrefs>(loadUi);
  const setEasy = useCallback((on: boolean) => setUi((u) => { const next = { ...u, easy: on }; saveUi(next); return next; }), []);

  // ---- toast, pick mode, 3D ----
  const [toast, setToast] = useState<ToastState | null>(null);
  const showToast = useCallback((message: string, opts: ToastOpts = {}) => setToast({ id: Date.now(), message, duration: opts.duration ?? 5000, ...opts }), []);
  const closeToast = useCallback(() => setToast(null), []);
  const [pickLabel, setPickLabel] = useState<string | null>(null);
  const [threeD, setThreeDState] = useState(true);
  const setThreeD = useCallback((on: boolean) => { setThreeDState(on); ctrl?.set3D(on); }, [ctrl]);
  const setSatellite = useCallback((on: boolean) => {
    if (!SATELLITE_AVAILABLE) return;
    setUi((u) => { const next = { ...u, satellite: on }; saveUi(next); return next; });
    if (on && !threeD) setThreeD(true);
  }, [threeD, setThreeD]);
  useEffect(() => { ctrl?.setSatellite(ui.satellite && SATELLITE_AVAILABLE); }, [ctrl, ui.satellite]);
  const startPick = useCallback((label: string, cb: (p: LatLng) => void) => {
    if (!ctrl) return;
    setPickLabel(label);
    ctrl.pick((p) => { setPickLabel(null); cb(p); });
  }, [ctrl]);
  const cancelPick = () => { ctrl?.pick(null); setPickLabel(null); };

  // ---- location ----
  const [userLocation, setUserLocation] = useState<UserLocation | null>(null);
  useEffect(() => { ctrl?.setMe(userLocation); }, [ctrl, userLocation]);
  const locate = useCallback(async () => {
    const l = await requestGps();
    setUserLocation(l);
    return l;
  }, []);
  useEffect(() => {
    if (!ctrl) return;
    ctrl.onContext = (p) => {
      setUserLocation({ ...p, source: 'map' });
      showToast('Location set here. The briefing, alerts and safe places use this point.');
    };
    ctrl.onSatelliteFailed = () => {
      setUi((u) => ({ ...u, satellite: false }));
      showToast('Satellite pictures are not available right now. Showing the normal 3D map.', { duration: 7000 });
    };
    ctrl.intro(true);
  }, [ctrl, showToast]);

  // ---- live updates: official alerts, 911 calls and Tavily pages pushed from GET /api/stream ----
  useEffect(() => { startLive(); }, []);
  const hereRef = useRef(userLocation);
  hereRef.current = userLocation;
  const [alarm, setAlarm] = useState<Alarm | null>(null);
  useEffect(() => onLiveEvent((incoming) => {
    const isTest = (incoming.kind === 'alert' || incoming.kind === 'incident') && Boolean(incoming.data.demo);
    // A TEST event (from the Test button or POST /api/stream/test-event) is about you: find where you are now with GPS,
    // move the event there, then show it with the nearest safe place from that spot. No GPS: the location you set, or
    // Pike Place, and a note saying so.
    if (isTest) {
      void (async () => {
        let here: LatLng | null = hereRef.current?.source === 'gps' ? hereRef.current : null;
        if (!here) {
          try {
            const fix = await requestGps();
            setUserLocation(fix);
            here = fix;
          } catch (e) {
            here = hereRef.current ?? DEMO_START;
            showToast(`${e instanceof Error ? e.message : 'Could not get your location.'} The test uses ${hereRef.current ? 'the location you set' : 'Pike Place Market'} instead.`, { duration: 8000 });
          }
        }
        if (!inSimRegion(here)) {
          showToast('You are outside Seattle, where the simulator has no data: the test uses Pike Place Market.', { duration: 8000 });
          here = DEMO_START;
        }
        handle(personalizeTest(incoming, here), here);
      })();
      return;
    }
    handle(incoming, hereRef.current);
  }), [showToast]); // eslint-disable-line react-hooks/exhaustive-deps

  function handle(ev: LiveEvent, here: LatLng | null) {
    if (ev.kind === 'alert') window.dispatchEvent(new Event(ALERTS_REFRESH));
    // An event happening to you: notify, and start its simulation from where you are.
    if ((ev.kind === 'alert' || ev.kind === 'incident') && isHappeningToYou(ev, here)) {
      const sc = simScenario(ev, here)!;
      const title = ev.kind === 'alert' ? (ev.data.headline || ev.data.event || 'Official alert') : `${ev.data.type ?? 'Emergency'} near you`;
      const demo = Boolean(ev.data.demo);
      // Your position stays in this browser: the link carries only the key it is kept under (lib/simOrigin.ts).
      const url = `${import.meta.env.BASE_URL}?guide=${encodeURIComponent(simulatorHash(sc, title, demo, keepSimOrigin(sc.origin)))}`;
      const body = ev.kind === 'alert'
        ? `${ev.data.sender ? `${ev.data.sender}. ` : ''}Tap to be guided to the nearest safe place.`
        : 'Seattle Fire 911 dispatch nearby. Tap to be guided to the nearest safe place.';
      void notifyEvent(`${demo && !/^TEST\b/i.test(title) ? 'TEST: ' : ''}${title}`, body, `event-${ev.kind}-${ev.data.id}`, url);
      const detail = ev.kind === 'alert'
        ? [ev.data.sender ?? 'Official alert', ev.data.severity && ev.data.severity !== 'Unknown' && `${ev.data.severity} severity`,
          ev.data.expires && `until ${new Date(ev.data.expires).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}`].filter(Boolean).join(' · ')
        : `Seattle Fire 911 dispatch · ${ev.data.type ?? 'emergency'}`;
      const head = ev.kind === 'alert' ? (ev.data.headline || ev.data.event || 'An official alert') : `${ev.data.type ?? 'An emergency'} reported`;
      const what = `${/near you/i.test(head) ? head : `${head} near you`}. ${guidanceFor(sc.hazard).now}`;
      setAlarm({ id: ev.id, title, body: detail, url, demo, auto: autoSimulate(), sc, what });
      return;
    }
    if (isUrgent(ev, here)) notify('Weatherproof alert', describe(ev), `alert-${ev.id}`);
    if (!isRelevant(ev, here)) return;
    const link = linkOf(ev);
    showToast(describe(ev), link
      ? { actionLabel: 'Open', onAction: () => window.open(link, '_blank', 'noopener'), duration: 9000 }
      : ev.kind === 'alert' ? { actionLabel: 'Alerts', onAction: () => setView('alerts'), duration: 9000 } : { duration: 7000 });
  }


  // Take me to safety: the event's danger zone on the main map and survival guidance to the nearest safe place.
  const [guide, setGuide] = useState<{ key: string; title: string; hazard: string; target: Target | null; zone: GeoJSON.FeatureCollection | null; alert: Alert; places: Target[] | null } | null>(null);
  const startGuide = useCallback(async (sc: { hazard: string; origin: LatLng; event: LatLng; size?: number }, title: string, demo: boolean, place: NearestPlace | null) => {
    setAlarm(null);
    if (!hereRef.current) setUserLocation({ lat: sc.origin.lat, lng: sc.origin.lng, source: demo ? 'demo' : 'map' });
    const toTarget = (p: { name: string; lat: number; lng: number; detail: string; distanceM: number }): Target =>
      ({ id: `g${p.lat},${p.lng}`, lat: p.lat, lng: p.lng, name: p.name, detail: p.detail, distanceM: p.distanceM, reason: p.detail });
    const alert = { id: `guide-${Date.now()}`, source: 'weatherproof', event: title, hazard: sc.hazard, hazardLabel: title,
      severity: 'Severe', urgency: 'Immediate', certainty: null, headline: title, description: null,
      instruction: guidanceFor(sc.hazard).now, sender: demo ? 'Weatherproof test, not an official source' : null,
      demo, effective: null, expires: null, url: null, magnitude: null, distanceKm: null } as unknown as Alert;
    let target: Target | null = place ? toTarget({ name: place.name || place.kindLabel, lat: place.lat, lng: place.lng, detail: place.kindLabel, distanceM: place.distanceM }) : null;
    // places: [] until the private simulation answers, so survival mode never asks the server for places near you.
    setGuide({ key: String(Date.now()), title, hazard: sc.hazard, target, zone: null, alert, places: target ? [target] : [] });
    try {
      if (!(sc.hazard in HAZARD_BY_KEY)) return;
      const base = defaultScenario(sc.hazard as HazardKey);
      // Private: the server gets only the event; the browser works out the rest (simulator/private.ts).
      const r = await runSimulation({ ...base, origin: sc.origin, event: sc.event, size: sc.size ?? base.size, mode: 'walk', private: true });
      const d = r.destination ? destPoint(r.destination) : null;
      if (!target && d) target = toTarget({ name: d.name, lat: d.lat, lng: d.lng, detail: r.destination!.reason, distanceM: r.route?.distanceM ?? d.distanceM });
      const places: Target[] = [r.destination, ...r.alternatives].filter((x): x is NonNullable<typeof x> => Boolean(x)).map((dst) => {
        const p = destPoint(dst);
        return { id: `g${p.lat},${p.lng}`, lat: p.lat, lng: p.lng, name: p.name, detail: dst.place?.kindLabel ?? dst.reason,
          distanceM: dst === r.destination && r.route ? r.route.distanceM : p.distanceM, reason: dst.reason, kind: dst.place?.kind,
          address: dst.place?.address ?? undefined, area: dst.type === 'area' };
      });
      setGuide((g) => (g ? { ...g, target, zone: r.affected as GeoJSON.FeatureCollection, places } : g));
    } catch { /* the zone is optional: guidance still works */ }
  }, []);

  // A tapped notification opens the app with ?guide=<scenario>: start the guidance right away.
  useEffect(() => {
    const q = new URLSearchParams(location.search);
    const hash = q.get('guide');
    if (!hash) return;
    history.replaceState(history.state, '', `${location.pathname}${location.hash || '#/ask'}`);
    const dec = decodeScenario(hash);
    const p = new URLSearchParams(hash);
    if (dec?.scenario.origin && dec.scenario.event) {
      void startGuide({ hazard: dec.scenario.hazard, origin: dec.scenario.origin, event: dec.scenario.event, size: dec.scenario.size },
        p.get('t') ?? 'Emergency near you', p.get('live') === 'test', null);
    }
  }, [startGuide]);

  // Survival mode's guidance needs a danger notifier; nothing else in this app raises one.
  const danger = useMemo(() => new DangerAlerts(() => undefined), []);

  // ---- views ----
  const [view, setViewState] = useState<View>(viewFromHash);
  const viewRef = useRef(view);
  const navRef = useRef<NavState>(NAV_START);
  const setView = useCallback((to: View) => {
    const { op, st } = navStep(viewRef.current, to, navRef.current);
    navRef.current = st;
    if (op === 'none') return;
    closeLayer();
    viewRef.current = to;
    setViewState(to);
    const hash = `#/${to}`;
    if (op === 'back') history.back();
    else if (location.hash !== hash) { if (op === 'push') location.hash = hash; else history.replaceState(history.state, '', hash); }
  }, []);
  useEffect(() => {
    const on = () => { const v = viewFromHash(); viewRef.current = v; setViewState(v); closeLayer(); };
    window.addEventListener('hashchange', on);
    return () => window.removeEventListener('hashchange', on);
  }, []);
  const layer = useLayer();
  const helpOpen = layer === 'help';
  const closeHelp = useCallback(() => closeLayer('help'), []);
  const go = useCallback((v: View) => { closeLayer(); setView(v); }, [setView]);

  // ---- alerts, outlook and safe places ----
  const hazards = useHazards();
  const alertsState = useActiveAlerts(userLocation);
  const { status, error: statusError } = useAlertsStatus(view === 'alerts');
  const survival = useSurvival(alertsState.data, hazards);
  const outlook = useOutlook(view === 'alerts' ? userLocation : null);
  const [placesHazard, setPlacesHazard] = useState<string | null>(null);
  const shownPlacesHazard = placesHazard ?? survival.topHazard ?? 'other';
  const nearest = useNearestPlaces(view === 'places' && !survival.on ? userLocation : null, shownPlacesHazard, 5);
  const safeAreas = useSafeAreas(view === 'places' && !survival.on ? userLocation : null, shownPlacesHazard);
  const [showPlaces, setShowPlaces] = useState(true);
  const [showAreas, setShowAreas] = useState(true);
  // Live web finds: Tavily help centers, closures, outages and storm reports on the map (a Layers switch).
  const webFinds = useWebFinds();
  const [showWebFinds, setShowWebFindsState] = useState(() => { try { return localStorage.getItem('weatherproof.webfinds') !== '0'; } catch { return true; } });
  const setShowWebFinds = useCallback((on: boolean) => {
    setShowWebFindsState(on);
    try { localStorage.setItem('weatherproof.webfinds', on ? '1' : '0'); } catch { /* private mode */ }
  }, []);
  const [showUnsafe, setShowUnsafeState] = useState(() => { try { return localStorage.getItem('weatherproof.unsafe') === '1'; } catch { return false; } });
  const setShowUnsafe = useCallback((on: boolean) => {
    setShowUnsafeState(on);
    try { localStorage.setItem('weatherproof.unsafe', on ? '1' : '0'); } catch { /* private mode */ }
    if (on) showToast('Unsafe areas on: official flood, tsunami, landslide, liquefaction and lahar zones. Tap a zone for details.', { duration: 6000 });
  }, [showToast]);
  const [hazardLayer, setHazardLayer] = useState<string | null>(null);
  const overlays = useOverlays(ctrl, {
    placesMinZoom: view === 'places' || survival.on ? 11.5 : 14.5,
    showPlaces, showAreas: showAreas || survival.on, hazardLayer, showUnsafe,
    alertsKey: survival.alerts.map((a) => String(a.id)).join(','),
  });

  // Announce new alerts to screen readers.
  const seen = useRef(new Set<string | number>());
  const [announcement, setAnnouncement] = useState('');
  useEffect(() => {
    const fresh = survival.alerts.filter((a) => !seen.current.has(a.id));
    survival.alerts.forEach((a) => seen.current.add(a.id));
    if (fresh.length) setAnnouncement(`New alert${fresh.length > 1 ? 's' : ''}: ${fresh.map((a) => `${a.demo ? 'Demo. ' : ''}${a.event}. ${a.headline ?? ''}`).join(' ')}`);
  }, [survival.alerts]);

  useEffect(() => { if (ctrl && !survival.on) ctrl.setDark(isDarkHour(seattleClock().hour)); }, [ctrl, view, survival.on]);

  // Turn-by-turn walking directions to a chosen place (from Safe places, Ask or the simulator).
  const [navTarget, setNavTarget] = useState<Target | null>(null);
  const navigateTo = useCallback(async (to: { name: string; lat: number; lng: number; detail?: string; reason?: string; safeKind?: string }) => {
    // Start from your real position: a GPS fix now, unless the location already came from GPS.
    let here: LatLng | null = userLocation?.source === 'gps' ? userLocation : null;
    if (!here) {
      try {
        here = await locate();
      } catch (e) {
        if (userLocation && userLocation.source !== 'demo') {
          here = userLocation;
          showToast(`${e instanceof Error ? e.message : 'GPS is not available.'} Starting from the spot you set on the map.`, { duration: 7000 });
        } else {
          showToast(`${e instanceof Error ? e.message : 'GPS is not available.'} Tap the map where you are, then press Navigate again.`, {
            duration: 10000, actionLabel: 'Pick on map',
            onAction: () => startPick('Tap the map where you are', (p) => setUserLocation({ ...p, source: 'map' })),
          });
          return;
        }
      }
    }
    const R = 6371000, toRad = Math.PI / 180;
    const dist = Math.round(R * Math.hypot((to.lat - here.lat) * toRad, (to.lng - here.lng) * toRad * Math.cos(here.lat * toRad)));
    setNavTarget({ id: `n${to.lat},${to.lng}`, lat: to.lat, lng: to.lng, name: to.name, detail: to.detail ?? to.reason ?? '',
      distanceM: dist, reason: to.reason, kind: to.safeKind });
  }, [userLocation, showToast, locate, startPick]);
  const routeTo = navigateTo;

  useEffect(() => {
    if (!ctrl) return;
    ctrl.setWebFinds(showWebFinds ? webFinds.map((w) => ({ id: w.id, lat: w.lat, lng: w.lng, kind: w.kind === 'fire' ? 'fire' : w.kind,
      title: w.title, lines: [w.detail, `From ${w.from}`].filter(Boolean), url: w.url })) : []);
  }, [ctrl, webFinds, showWebFinds]);

  // React to what the web found near you: a closure ahead, or an outage with the nearest place to get help.
  const suggested = useRef(new Set<string>());
  useEffect(() => {
    if (!userLocation || !webFinds.length) return;
    const help = webFinds.filter((w) => w.kind === 'help').sort((a, b) => distM(userLocation, a) - distM(userLocation, b))[0];
    for (const w of webFinds) {
      if (suggested.current.has(w.id)) continue;
      const d = distM(userLocation, w);
      if (w.kind === 'closure' && d < 1500) {
        suggested.current.add(w.id);
        showToast(`Road closure near you: ${w.title}. Directions will offer a detour around it.`, { duration: 10000, actionLabel: 'Show', onAction: () => ctrl?.flyTo(w.lat, w.lng, 16) });
        break;
      }
      if ((w.kind === 'outage' || w.kind === 'storm' || w.kind === 'smoke') && d < 2500) {
        suggested.current.add(w.id);
        const what = w.kind === 'outage' ? 'Power outage' : w.kind === 'smoke' ? 'Smoke' : 'Storm damage';
        showToast(help ? `${what} reported near you. Nearest help center: ${help.title}.` : `${what} reported near you: ${w.title}.`, {
          duration: 12000, actionLabel: help ? 'Navigate' : 'Show',
          onAction: () => (help ? navigateTo({ name: help.title, lat: help.lat, lng: help.lng, reason: 'Help center found on the web' }) : ctrl?.flyTo(w.lat, w.lng, 15)),
        });
        break;
      }
    }
  }, [userLocation, webFinds, ctrl, showToast, navigateTo]);
  const closures = useMemo(() => webFinds.filter((w) => w.kind === 'closure').map((w) => ({ lat: w.lat, lng: w.lng, title: w.title })), [webFinds]);

  // Calamity notifications: a system notification (when allowed) and a toast for each new alert covering you.
  // Tavily Monitor finds something new on the web: a toast that opens Now, where the live Tavily updates are.
  useMonitor((e) => showToast(`${e.monitorName}: ${e.title}`, { duration: 10000, actionLabel: 'View', onAction: () => go('ask') }));
  useCalamityNotify(survival.alerts, (a) => showToast(`Alert near you: ${a.event}. ${a.headline ?? ''}`, { duration: 12000, actionLabel: 'View', onAction: () => go('alerts') }));

  const onDemo = (h: string) => {
    if (!userLocation) {
      setUserLocation({ lat: DEMO_START.lat, lng: DEMO_START.lng, source: 'demo' });
      showToast('DEMO: using Pike Place Market as your location. Set your own with My location or a tap on the map.', { duration: 7000 });
    }
    survival.demo(h);
  };

  const onLocateBtn = () => {
    locate().then((l) => ctrl?.flyTo(l.lat, l.lng, 15))
      .catch((e: Error) => showToast(e.message, { actionLabel: 'Pick on map', onAction: () => startPick('Tap the map where you are', (p) => setUserLocation({ ...p, source: 'map' })) }));
  };

  const services: AppServices | null = booted && ctrl ? {
    ctrl, meta: null, landmarks: booted.landmarks, hazards, toast: showToast,
    location: userLocation, setLocation: setUserLocation, locate, startPick, threeD, setThreeD,
    satellite: ui.satellite, setSatellite, easy: ui.easy, setEasy,
    prefs, setPrefs, places, setPlaces, trips: [], addTrip: () => undefined,
  } : null;

  const dockHidden = survival.on || navTarget !== null || guide !== null;
  useEffect(() => {
    document.body.dataset.view = view;
    document.body.classList.toggle('no-dock', dockHidden);
    return () => { delete document.body.dataset.view; document.body.classList.remove('no-dock'); };
  }, [view, dockHidden]);

  return (
    <>
      <div ref={mapEl} className="map" role="region" aria-label="Map of Seattle. Long-press or right-click to set your location." />
      <div className="map-vignette" aria-hidden="true" />
      <div className="sr-only" aria-live="assertive" aria-atomic="true">{announcement}</div>
      {!services && <Boot error={error} onRetry={retry} />}
      {services && (
        <AppContext.Provider value={services}>
          <div className={`app${survival.on ? ' in-survival' : ''}`}>
            {guide ? (
              <SurvivalView key={guide.key} hazard={guide.hazard} hazardLabel={guide.title} alert={guide.alert} preset={guide.target} places={guide.places}
                zone={guide.zone} otherAlerts={[]} danger={danger} onExit={() => setGuide(null)} closures={closures} />
            ) : survival.on ? (
              <SurvivalView hazard={survival.hazard} hazardLabel={survival.label} alert={survival.alert}
                otherAlerts={survival.alerts.filter((a) => a.id !== survival.alert?.id)} danger={danger} onExit={survival.exit} closures={closures} />
            ) : navTarget ? (
              <SurvivalView key={navTarget.id} mode="navigate" preset={navTarget} closures={closures} hazard="other" hazardLabel={`To ${navTarget.name}`}
                alert={null} otherAlerts={[]} danger={danger} onExit={() => setNavTarget(null)} />
            ) : (
              <Panel view={view} onHome={() => go(HOME)} alerts={survival.alerts} onAlerts={() => go('alerts')}>
                {view === 'briefing' && <BriefingView onAlerts={() => go('alerts')} onPlaces={() => go('places')} onAsk={() => go('ask')} />}
                {view === 'ask' && <AskView onNavigate={navigateTo} onAlerts={() => go('alerts')} />}
                {view === 'sim' && <SimView onNavigate={navigateTo} />}
                {view === 'plan' && <PlanView onNavigate={navigateTo} />}
                {view === 'alerts' && (
                  <AlertsView alerts={survival.alerts} state={alertsState}
                    status={status} statusError={statusError} defaultHazard={survival.topHazard ?? hazards[0]?.key ?? 'other'}
                    demoActive={survival.demoActive} onSurvival={survival.start} onDemo={onDemo} onClearDemo={survival.clearDemo}
                    outlook={outlook} hazardLayer={hazardLayer} onHazardLayer={setHazardLayer} layerState={overlays.layerState} />
                )}
                {view === 'places' && (
                  <PlacesView hazard={shownPlacesHazard} onHazard={setPlacesHazard} nearest={nearest} areas={safeAreas}
                    onRoute={routeTo} placesNote={overlays.placesNote} attribution={nearest.attribution ?? overlays.placesAttribution} />
                )}
              </Panel>
            )}
            <TopBar onHelp={() => openLayer('help')} hideHelp={survival.on || navTarget !== null || guide !== null} />
            <MapTools showAreas={showAreas} onShowAreas={setShowAreas} showUnsafe={showUnsafe} onShowUnsafe={setShowUnsafe} showWebFinds={showWebFinds} onShowWebFinds={setShowWebFinds} webFindCount={webFinds.length} showPlaces={showPlaces} onShowPlaces={setShowPlaces}
              threeD={threeD} onThreeD={() => setThreeD(!threeD)} onLocate={onLocateBtn} />
            <NavDock view={view} onView={go} onHome={() => go(HOME)} alertCount={survival.alerts.length} hidden={dockHidden} />
            <PickBanner label={pickLabel} onCancel={cancelPick} />
            <HelpSheet open={helpOpen} onClose={closeHelp} onSafePlace={() => setView('places')} />
            <Toast toast={toast} onClose={closeToast} />
            {alarm && <EventAlarm alarm={alarm} onClose={() => setAlarm(null)} onTakeMe={(a, place) => void startGuide(a.sc, a.title, a.demo, place)} />}
          </div>
        </AppContext.Provider>
      )}
      <ServerBanner />
    </>
  );
}

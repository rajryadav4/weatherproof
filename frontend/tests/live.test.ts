import assert from 'node:assert/strict';
import test from 'node:test';
import { affectsBriefing, alertCovers, describe, isRelevant, isUrgent, type LiveEvent } from '../src/lib/live.ts';

const here = { lat: 47.61, lng: -122.33 };
const alert = (over: Partial<Extract<LiveEvent, { kind: 'alert' }>['data']> = {}): LiveEvent => ({
  id: 1, kind: 'alert', at: '2026-12-12T10:00:00Z',
  data: { id: 9, source: 'nws', event: 'Wind Advisory', headline: 'Wind advisory until 6 PM', severity: 'Moderate', urgency: 'Expected',
    sender: 'NWS Seattle', bbox: [-122.5, 47.4, -122.2, 47.8], ended: false, reason: null, expires: null, ...over },
});

test('alerts cover you by their box; shapeless ones only when serious', () => {
  const a = alert();
  assert.equal(a.kind === 'alert' && alertCovers(a.data, here), true);
  assert.equal(a.kind === 'alert' && alertCovers(a.data, { lat: 46.0, lng: -122.33 }), false);
  const shapeless = alert({ bbox: null });
  assert.equal(shapeless.kind === 'alert' && alertCovers(shapeless.data, here), false);
  const serious = alert({ bbox: null, severity: 'Severe' });
  assert.equal(serious.kind === 'alert' && alertCovers(serious.data, here), true);
});

test('what interrupts you', () => {
  assert.equal(isRelevant(alert(), here), true);
  assert.equal(isUrgent(alert(), here), true);
  assert.equal(isUrgent(alert({ ended: true }), here), false);
  const near: LiveEvent = { id: 2, kind: 'incident', at: '', data: { id: 'F1', type: 'Fire', lat: 47.612, lng: -122.331, time: '', source: '' } };
  const far: LiveEvent = { id: 3, kind: 'incident', at: '', data: { id: 'F2', type: 'Fire', lat: 47.7, lng: -122.3, time: '', source: '' } };
  assert.equal(isRelevant(near, here), true);
  assert.equal(isRelevant(far, here), false);
  assert.equal(isRelevant(near, null), false);
  const changed: LiveEvent = { id: 4, kind: 'page', at: '', data: { type: 'changed', url: 'u', title: 'SDOT', excerpt: '', sourceName: 'SDOT blog', topics: ['road_closures'], site: '', published: null } };
  assert.equal(isRelevant(changed, here), false);
  assert.equal(isRelevant({ ...changed, data: { ...changed.data, topics: ['outages'] } } as LiveEvent, here), true);
  assert.equal(affectsBriefing(changed, here), true);
});

test('plain descriptions', () => {
  assert.equal(describe(alert()), 'NWS Seattle: Wind advisory until 6 PM');
  assert.equal(describe(alert({ ended: true })), 'Ended: Wind Advisory');
});

import { isHappeningToYou, simScenario, simulatorHash } from '../src/lib/live.ts';

test('a real event becomes a simulation where you are', () => {
  const quake: LiveEvent = { id: 5, kind: 'alert', at: '', data: { id: 1, source: 'usgs', event: 'Earthquake', headline: 'M 5.1 - Seattle',
    severity: 'Severe', urgency: 'Immediate', sender: 'USGS', bbox: [-122.8, 47.1, -121.8, 48.1], ended: false, reason: null, expires: null,
    hazard: 'earthquake', simulate: { hazard: 'earthquake', at: 'point', lat: 47.6, lng: -122.3, size: 5.1 } } };
  const sc = simScenario(quake, here);
  assert.deepEqual(sc, { hazard: 'earthquake', origin: here, event: { lat: 47.6, lng: -122.3 }, size: 5.1 });
  assert.equal(isHappeningToYou(quake, here), true);
  const hash = simulatorHash(sc!, 'M 5.1 - Seattle');
  assert.equal(hash, 'h=earthquake&o=47.61,-122.33&e=47.6,-122.3&s=5.1&m=walk&live=1&t=M+5.1+-+Seattle');

  const wind = alert({ simulate: { hazard: 'storm', at: 'user' } });
  assert.deepEqual(simScenario(wind, here)?.event, here);           // an area alert is placed where you are
  assert.equal(simScenario(wind, { lat: 46.0, lng: -122.3 }), null);    // outside the simulator's region
  assert.equal(simScenario(alert({ simulate: null }), here), null);
  assert.equal(simScenario(alert({ ended: true, simulate: { hazard: 'storm', at: 'user' } }), here), null);
  assert.equal(isHappeningToYou(alert({ simulate: { hazard: 'storm', at: 'user' }, bbox: [-120, 46, -119, 47] }), here), false);
});

test('a test event is marked in the simulator link', () => {
  const sc = { hazard: 'earthquake', origin: here, event: here, size: 6.2 };
  assert.match(simulatorHash(sc, 'x', true), /&live=test&/);
});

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

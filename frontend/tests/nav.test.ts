import assert from 'node:assert/strict';
import test from 'node:test';
import { HOME, NAV_START, navStep, type View } from '../src/lib/nav.ts';

function walkThrough(steps: View[]) {
  let from: View = HOME;
  let st = NAV_START;
  let entries = 1;
  const ops: string[] = [];
  for (const to of steps) {
    const r = navStep(from, to, st);
    st = r.st;
    ops.push(r.op);
    if (r.op === 'push') entries += 1;
    if (r.op === 'back') entries -= 1;
    if (r.op !== 'none') from = to;
  }
  return { entries, ops };
}

test('home is the live briefing', () => {
  assert.equal(HOME, 'briefing');
});

test('the same screen does nothing', () => {
  assert.equal(navStep('alerts', 'alerts', NAV_START).op, 'none');
});

test('tabs replace each other and Back returns home', () => {
  const { entries, ops } = walkThrough(['alerts', 'places', 'briefing']);
  assert.deepEqual(ops, ['push', 'replace', 'back']);
  assert.equal(entries, 1);
});

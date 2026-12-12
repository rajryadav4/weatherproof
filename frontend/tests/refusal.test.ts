import assert from 'node:assert/strict';
import test from 'node:test';
import { isRefusal } from '../src/lib/refusal.ts';

test('a refusal is recognized, an answer is not', () => {
  assert.equal(isRefusal({ refused: true, reply: 'I can only help with…', reason: 'coding', examples: ['a'] }), true);
  assert.equal(isRefusal({ refused: false, reply: 'It is windy.' }), false);
  assert.equal(isRefusal({ verdict: 'true', summary: 's' }), false);
  assert.equal(isRefusal(null), false);
  assert.equal(isRefusal({ refused: true }), false);
});

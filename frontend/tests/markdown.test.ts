import assert from 'node:assert/strict';
import test from 'node:test';
import { inline, parseMarkdown } from '../src/lib/markdown.ts';

test('headings, lists and paragraphs', () => {
  const blocks = parseMarkdown('# Risk\n\nSome text\nmore text.\n\n- one\n- two\n\n1. first\n2. second\n');
  assert.deepEqual(blocks.map((b) => b.t), ['h', 'p', 'ul', 'ol']);
  assert.equal(blocks[1].t === 'p' && blocks[1].parts[0].t === 'text' && blocks[1].parts[0].v, 'Some text more text.');
  assert.equal(blocks[2].t === 'ul' && blocks[2].items.length, 2);
});

test('inline bold, links and citations', () => {
  assert.deepEqual(inline('**Go** to [KC](https://kingcounty.gov) now [2].'), [
    { t: 'bold', v: 'Go' }, { t: 'text', v: ' to ' }, { t: 'link', v: 'KC', href: 'https://kingcounty.gov' },
    { t: 'text', v: ' now ' }, { t: 'cite', n: 2 }, { t: 'text', v: '.' },
  ]);
});

test('unsafe links become text', () => {
  assert.deepEqual(inline('[x](javascript:alert(1))'), [{ t: 'text', v: 'x' }, { t: 'text', v: ')' }]);
});

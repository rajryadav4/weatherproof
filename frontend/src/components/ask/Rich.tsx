// Tiny renderer for the light markdown in answers and research reports: headings, bold, bullet lists, [n] citations.

import type { ReactNode } from 'react';

function inline(text: string): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
    part.startsWith('**') && part.endsWith('**') ? <b key={i}>{part.slice(2, -2)}</b> : part);
}

export default function Rich({ text }: { text: string }) {
  const out: ReactNode[] = [];
  let list: string[] = [];
  const flush = () => {
    if (list.length) out.push(<ul key={`l${out.length}`}>{list.map((l, i) => <li key={i}>{inline(l)}</li>)}</ul>);
    list = [];
  };
  for (const raw of text.split('\n')) {
    const line = raw.trimEnd();
    const bullet = line.match(/^\s*(?:[-*•]|\d+\.)\s+(.*)$/);
    if (bullet) { list.push(bullet[1]); continue; }
    flush();
    if (!line.trim()) continue;
    const head = line.match(/^#{1,6}\s+(.*)$/);
    out.push(head ? <h4 key={out.length}>{inline(head[1])}</h4> : <p key={out.length}>{inline(line)}</p>);
  }
  flush();
  return <div className="rich">{out}</div>;
}

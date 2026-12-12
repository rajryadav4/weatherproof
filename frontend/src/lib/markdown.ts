// A tiny Markdown reader for Tavily Research reports: headings, bullet and numbered lists, paragraphs, and inline
// bold, links and [n] citations. It returns plain data (no HTML strings), so the view renders it with React and
// nothing from the web is ever injected as markup. Tested in tests/markdown.test.ts.

export type Inline =
  | { t: 'text'; v: string }
  | { t: 'bold'; v: string }
  | { t: 'link'; v: string; href: string }
  | { t: 'cite'; n: number };

export type Block =
  | { t: 'h'; level: 1 | 2 | 3; parts: Inline[] }
  | { t: 'ul' | 'ol'; items: Inline[][] }
  | { t: 'p'; parts: Inline[] };

const safeHref = (href: string) => (/^https?:\/\//i.test(href) ? href : null);

export function inline(text: string): Inline[] {
  const out: Inline[] = [];
  const re = /\*\*([^*]+)\*\*|\[([^\]]+)\]\(([^)\s]+)\)|\[(\d{1,3})\]/g;
  let last = 0;
  for (let m = re.exec(text); m; m = re.exec(text)) {
    if (m.index > last) out.push({ t: 'text', v: text.slice(last, m.index) });
    if (m[1] !== undefined) out.push({ t: 'bold', v: m[1] });
    else if (m[2] !== undefined) {
      const href = safeHref(m[3]);
      out.push(href ? { t: 'link', v: m[2], href } : { t: 'text', v: m[2] });
    } else out.push({ t: 'cite', n: Number(m[4]) });
    last = re.lastIndex;
  }
  if (last < text.length) out.push({ t: 'text', v: text.slice(last) });
  return out;
}

export function parseMarkdown(md: string): Block[] {
  const blocks: Block[] = [];
  let para: string[] = [];
  let list: { t: 'ul' | 'ol'; items: Inline[][] } | null = null;
  const flush = () => {
    if (para.length) blocks.push({ t: 'p', parts: inline(para.join(' ')) });
    para = [];
    if (list) blocks.push(list);
    list = null;
  };
  for (const raw of md.replace(/\r/g, '').split('\n')) {
    const line = raw.trim();
    if (!line || /^(-{3,}|\*{3,})$/.test(line)) { flush(); continue; }
    const h = /^(#{1,6})\s+(.*)$/.exec(line);
    if (h) { flush(); blocks.push({ t: 'h', level: Math.min(3, h[1].length) as 1 | 2 | 3, parts: inline(h[2]) }); continue; }
    const b = /^[-*•]\s+(.*)$/.exec(line);
    const n = /^\d+[.)]\s+(.*)$/.exec(line);
    if (b || n) {
      const kind = b ? 'ul' : 'ol';
      if (para.length) { blocks.push({ t: 'p', parts: inline(para.join(' ')) }); para = []; }
      if (list && list.t !== kind) { blocks.push(list); list = null; }
      list ??= { t: kind, items: [] };
      list.items.push(inline((b ?? n)![1]));
      continue;
    }
    if (list) { blocks.push(list); list = null; }
    para.push(line);
  }
  flush();
  return blocks;
}

// The answer language: briefings, Ask, the help-centers list, plans and voice use it. The app's own labels stay English.

import { useSyncExternalStore } from 'react';

export const LANGS = [
  { code: 'en', name: 'English', native: 'English', speech: 'en-US' },
  { code: 'es', name: 'Spanish', native: 'Español', speech: 'es-US' },
  { code: 'zh', name: 'Chinese', native: '中文', speech: 'zh-CN' },
  { code: 'vi', name: 'Vietnamese', native: 'Tiếng Việt', speech: 'vi-VN' },
  { code: 'so', name: 'Somali', native: 'Soomaali', speech: 'so-SO' },
  { code: 'tl', name: 'Tagalog', native: 'Tagalog', speech: 'fil-PH' },
] as const;
export type LangCode = (typeof LANGS)[number]['code'];

const KEY = 'weatherproof.lang.v1';
const listeners = new Set<() => void>();
let current: LangCode = (() => {
  try { const v = localStorage.getItem(KEY); return (LANGS.some((l) => l.code === v) ? v : 'en') as LangCode; } catch { return 'en'; }
})();

export const getLang = () => current;
export const speechLang = (code: LangCode = current) => LANGS.find((l) => l.code === code)?.speech ?? 'en-US';
export function setLang(code: LangCode) {
  current = code;
  try { localStorage.setItem(KEY, code); } catch { /* private mode */ }
  listeners.forEach((f) => f());
}
export const useLang = () => useSyncExternalStore((f) => { listeners.add(f); return () => listeners.delete(f); }, getLang);

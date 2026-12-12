// How a change of screen changes the browser history, so Back stays short and predictable.
// Home is Ask Tavily: live updates from the web and the question box. The other screens work like tabs: from Home, a screen adds one entry (Back returns to
// Home); from screen to screen, the entry is replaced. Pure functions, so they can be tested (tests/nav.test.ts).

export type View = 'briefing' | 'ask' | 'alerts' | 'places' | 'plan' | 'sim';
export type HistoryOp = 'none' | 'push' | 'replace' | 'back';

/** The screen the app opens on, and the one Back returns to. */
export const HOME: View = 'ask';

export interface NavState {
  /** The entry under the current screen is Home, because a screen was opened from Home. */
  fromHome: boolean;
}

export const NAV_START: NavState = { fromHome: false };

export function navStep(from: View, to: View, st: NavState): { op: HistoryOp; st: NavState } {
  if (from === to) return { op: 'none', st };
  if (to === HOME) return st.fromHome ? { op: 'back', st: { fromHome: false } } : { op: 'replace', st };
  if (from === HOME) return { op: 'push', st: { fromHome: true } };
  return { op: 'replace', st };
}

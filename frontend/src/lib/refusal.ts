// Ask Tavily's topic guard: the server answers an off-topic question with a refusal instead of a result
// (backend/app/guard.py). Every Ask mode can get one, so the check lives here.

export interface Refusal { refused: true; reply: string; reason: string; examples: string[] }

export function isRefusal(r: unknown): r is Refusal {
  return typeof r === 'object' && r !== null && (r as { refused?: unknown }).refused === true
    && typeof (r as { reply?: unknown }).reply === 'string';
}

/** What Ask Tavily can help with, shown above the chat. */
export const HELPS_WITH = [
  'Storms, heat, snow and wind',
  'Wildfire smoke and air quality',
  'Power outages and road closures',
  'Earthquakes, floods, tsunamis and Mount Rainier lahars',
  'Shelters, cooling and warming centers, and safe places to go',
  'Official alerts, rumors you heard, and getting ready at home',
  'How to use Weatherproof',
];

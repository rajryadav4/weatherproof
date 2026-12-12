// Voice in and out with the browser's own Web Speech API: no model download, no extra server.
// Listening works in Chrome, Edge and Safari; speaking works in every modern browser.

type Recognition = {
  lang: string; interimResults: boolean; continuous: boolean; maxAlternatives: number;
  onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void; stop: () => void; abort: () => void;
};
type RecognitionCtor = new () => Recognition;

const ctor = (): RecognitionCtor | null => {
  if (typeof window === 'undefined') return null;
  const w = window as unknown as { SpeechRecognition?: RecognitionCtor; webkitSpeechRecognition?: RecognitionCtor };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
};

export const canListen = () => ctor() !== null;
export const canSpeak = () => typeof window !== 'undefined' && 'speechSynthesis' in window;

/** Plain text for reading aloud: no links, bullets or markdown marks. */
export function speakable(text: string): string {
  return text.replace(/https?:\/\/\S+/g, '').replace(/[*_#`>]/g, '').replace(/^\s*[-•]\s*/gm, '').replace(/\s+/g, ' ').trim();
}

/** Say something now, replacing anything still being said. */
export function say(text: string, onEnd?: () => void, lang = 'en-US') {
  if (!canSpeak()) { onEnd?.(); return; }
  const synth = window.speechSynthesis;
  synth.cancel();
  const u = new SpeechSynthesisUtterance(speakable(text));
  u.lang = lang;
  u.rate = 1.02;
  const base = lang.slice(0, 2);
  const voice = (base === 'en' ? synth.getVoices().find((v) => v.lang.startsWith('en') && /Samantha|Google US|Natural|Aria|Jenny/i.test(v.name)) : undefined)
    ?? synth.getVoices().find((v) => v.lang === lang) ?? synth.getVoices().find((v) => v.lang.startsWith(base));
  if (voice) u.voice = voice;
  u.onend = () => onEnd?.();
  u.onerror = () => onEnd?.();
  synth.speak(u);
}

export function hush() {
  if (canSpeak()) window.speechSynthesis.cancel();
}

/** Listen for one spoken question. Calls onText with the live words, then onDone with the final text (or ''). */
export function listen(o: { onText: (t: string) => void; onDone: (t: string) => void; onError: (msg: string) => void; lang?: string }) {
  const C = ctor();
  if (!C) { o.onError('Voice input needs Chrome, Edge or Safari.'); return null; }
  hush();
  const r = new C();
  r.lang = o.lang ?? 'en-US';
  r.interimResults = true;
  r.continuous = false;
  r.maxAlternatives = 1;
  let text = '';
  r.onresult = (e) => {
    text = Array.from(e.results).map((res) => res[0].transcript).join(' ').trim();
    o.onText(text);
  };
  r.onerror = (e) => {
    o.onError(e.error === 'not-allowed' ? 'Microphone access is off. Allow it in the browser settings.'
      : e.error === 'no-speech' ? 'I did not hear anything. Try again.' : 'Voice input stopped. Try again.');
  };
  r.onend = () => o.onDone(text);
  r.start();
  return { stop: () => r.stop(), cancel: () => r.abort() };
}

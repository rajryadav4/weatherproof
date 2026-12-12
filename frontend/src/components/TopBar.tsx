// The top right corner: Help (call 911 or find a safe place), always one tap away except in survival mode.

import { LANGS, setLang, useLang, type LangCode } from '../lib/lang';
import { Floating, Icon } from './ui';

interface Props {
  onHelp: () => void;
  hideHelp: boolean;
}

export default function TopBar({ onHelp, hideHelp }: Props) {
  const lang = useLang();
  if (hideHelp) return null;
  return (
    <Floating>
      <div className="topbar">
        <select className="lang-select" value={lang} onChange={(e) => setLang(e.target.value as LangCode)}
          aria-label="Answer language" title="Language for briefings, Ask, plans and voice">
          {LANGS.map((l) => <option key={l.code} value={l.code}>{l.native}</option>)}
        </select>
        <button className="help-btn" type="button" aria-haspopup="dialog" aria-label="Help: call 911 or find a safe place" title="Help: call 911 or find a safe place" onClick={onHelp}>
          <Icon name="lifebuoy" className="icon-sm" /><span>Help</span>
        </button>
      </div>
    </Floating>
  );
}

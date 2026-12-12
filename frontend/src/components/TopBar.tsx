// The top right corner: Help (call 911 or find a safe place), always one tap away except in survival mode.

import { Floating, Icon } from './ui';

interface Props {
  onHelp: () => void;
  hideHelp: boolean;
}

export default function TopBar({ onHelp, hideHelp }: Props) {
  if (hideHelp) return null;
  return (
    <Floating>
      <div className="topbar">
        <button className="help-btn" type="button" aria-haspopup="dialog" aria-label="Help: call 911 or find a safe place" title="Help: call 911 or find a safe place" onClick={onHelp}>
          <Icon name="lifebuoy" className="icon-sm" /><span>Help</span>
        </button>
      </div>
    </Floating>
  );
}

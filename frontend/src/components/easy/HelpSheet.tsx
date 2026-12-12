// The Help button: call 911, tell my people, or find a safe place. Always one tap from every screen.

import { useEffect, useRef } from 'react';
import { useReturnFocus } from '../../lib/layerStore';
import { HELP_LINE } from '../../lib/taglines';
import { Floating, Icon } from '../ui';

interface Props {
  open: boolean;
  onClose: () => void;
  onSafePlace: () => void;
}

export default function HelpSheet({ open, onClose, onSafePlace }: Props) {
  const first = useRef<HTMLAnchorElement>(null);
  useReturnFocus(open);
  useEffect(() => {
    if (!open) return;
    first.current?.focus();
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    document.addEventListener('keydown', key);
    return () => document.removeEventListener('keydown', key);
  }, [open, onClose]);
  if (!open) return null;
  const then = (fn: () => void) => () => { onClose(); fn(); };
  return (
    <Floating>
      <div className="ez-overlay ez-help-wrap" onPointerDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
        <div className="ez-sheet" role="dialog" aria-modal="true" aria-labelledby="ez-help-title">
          <h2 id="ez-help-title">Do you need help?</h2>
          <p className="ez-tagline">{HELP_LINE}</p>
          <p className="ez-lead">If you are in danger, call 911 first.</p>
          <a ref={first} className="btn btn-danger btn-block ez-big" href="tel:911"><Icon name="phone" />Call 911</a>
          <button type="button" className="btn btn-secondary btn-block ez-big" onClick={then(onSafePlace)}><Icon name="shield" />Find a safe place</button>
          <button type="button" className="btn btn-ghost btn-block" onClick={onClose}>Close</button>
        </div>
      </div>
    </Floating>
  );
}

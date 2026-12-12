// Safety list and calamity notifications. Loved ones' numbers stay in this browser only. When an official alert covers
// you, survival mode offers a ready message to all of them (your phone opens it; you tap Send).

import { useState } from 'react';
import { loadContacts, MAX_CONTACTS, newId, saveContacts, type Contact } from '../../lib/storage';
import { notifyState, requestNotify, type NotifyState } from '../../hooks/useCalamityNotify';
import { validPhone } from '../../lib/walk';
import { Icon } from '../ui';

export default function SafetyList() {
  const [people, setPeople] = useState<Contact[]>(loadContacts);
  const [name, setName] = useState('');
  const [phone, setPhone] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [notify, setNotify] = useState<NotifyState>(notifyState);

  const save = (list: Contact[]) => { setPeople(list); saveContacts(list); };
  const add = () => {
    if (!name.trim()) { setError('Add a name.'); return; }
    if (!validPhone(phone)) { setError('That phone number does not look right.'); return; }
    save([...people, { id: newId(), name: name.trim(), phone: phone.trim() }]);
    setName(''); setPhone(''); setError(null);
  };

  return (
    <div className="section safety-list">
      <div className="section-title"><span>Safety list</span><small>{people.length}/{MAX_CONTACTS}</small></div>

      <div className="notify-row">
        <div>
          <b><Icon name="bell" className="icon-sm" /> Calamity notifications</b>
          <span className="hint">
            {notify === 'granted' ? 'On. You get a notification when a new official alert covers your location.'
              : notify === 'denied' ? 'Blocked in the browser settings. Allow notifications for this site to turn them on.'
              : notify === 'unsupported' ? 'This browser cannot show notifications. Alerts still appear in the app.'
              : 'Get a notification when a new official alert covers your location.'}
          </span>
        </div>
        {notify === 'default' && (
          <button className="btn btn-primary btn-sm" type="button" onClick={() => void requestNotify().then(setNotify)}>Turn on</button>
        )}
      </div>

      <p className="hint">If an alert covers you, Weatherproof prepares a message with your location for these people.</p>
      {people.length > 0 && (
        <ul className="contact-list">
          {people.map((c) => (
            <li key={c.id}>
              <span><b>{c.name}</b> {c.phone}</span>
              <button className="link" type="button" aria-label={`Remove ${c.name}`} onClick={() => save(people.filter((p) => p.id !== c.id))}>Remove</button>
            </li>
          ))}
        </ul>
      )}
      {people.length < MAX_CONTACTS && (
        <form className="contact-form" onSubmit={(e) => { e.preventDefault(); add(); }}>
          <input className="input" placeholder="Name" value={name} onChange={(e) => setName(e.target.value)} aria-label="Name" />
          <input className="input" placeholder="Phone" inputMode="tel" value={phone} onChange={(e) => setPhone(e.target.value)} aria-label="Phone number" />
          <button className="btn btn-secondary" type="submit"><Icon name="plus" className="icon-sm" />Add</button>
        </form>
      )}
      {error && <p className="form-error">{error}</p>}
      <p className="hint">Numbers are saved only on this device.</p>
    </div>
  );
}

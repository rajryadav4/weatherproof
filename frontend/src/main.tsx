import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import App from './App';
import '@fontsource-variable/fraunces/soft.css';
import '@fontsource-variable/fraunces/soft-italic.css';
import '@fontsource-variable/atkinson-hyperlegible-next';
import './styles/app.css';
import './styles/weatherproof.css';
import './styles/easy.css';
import './styles/theme.css';
import './styles/controls.css';
import './styles/panel.css';
import './styles/dial.css';
import './styles/companion.css';
import './styles/team.css';
import './styles/sheet.css';
import './styles/navigation.css';
import './styles/reports.css';
import './styles/simple.css';
import './styles/briefing.css';
import './styles/tavily.css';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);

// Installable app: a service worker keeps the app's own files so it opens without a connection (public/sw.js).
// Production builds only, so the dev server always serves fresh code.
if (import.meta.env.PROD && 'serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register(`${import.meta.env.BASE_URL}sw.js`).catch(() => undefined);
  });
}
// The dev server gets only the notification-click worker (no caching), so a click on an event notification still opens
// its simulation after the page that raised it has moved on.
if (import.meta.env.DEV && 'serviceWorker' in navigator) {
  navigator.serviceWorker.register(`${import.meta.env.BASE_URL}notify-sw.js`).catch(() => undefined);
}

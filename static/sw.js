// Shell and the few reads the app needs to open offline. Network first so updates arrive at once.
const C = 'payflow-shell-v10';
const KEEP = ['/api/meta', '/api/auth/me', '/api/auth/status'];
self.addEventListener('install', e => { self.skipWaiting(); e.waitUntil(caches.open(C).then(c => c.addAll(['/', '/styles.css', '/theme2.css', '/core.js', '/add.js', '/screens.js', '/share.js', '/charts.js', '/phase2.js', '/collect.js', '/ask.js', '/assist.js', '/offline.js', '/intel.js', '/daily.js', '/stock.js', '/a11y.js', '/billing.js', '/weekly.js', '/v19.js', '/simple.js', '/connect.js', '/i18n.js', '/cmd.js', '/boot.js', '/icon.svg']).catch(() => { }))); });
self.addEventListener('activate', e => e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== C).map(k => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener('message', e => { if (e.data === 'forget') caches.open(C).then(c => KEEP.forEach(k => c.delete(k))); });
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== location.origin) return;
  if (u.pathname.startsWith('/api/') && !KEEP.includes(u.pathname)) return;
  e.respondWith(fetch(e.request).then(r => { if (r.ok) { const copy = r.clone(); caches.open(C).then(c => c.put(u.pathname.startsWith('/api/') ? u.pathname : e.request, copy)); } return r; })
    .catch(() => caches.match(u.pathname.startsWith('/api/') ? u.pathname : e.request).then(m => m || (e.request.mode === 'navigate' ? caches.match('/') : Response.error()))));
});

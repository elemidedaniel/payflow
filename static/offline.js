/* Offline entry: sales and costs typed with no network wait on this phone, then upload once, safely. */
(() => {
const KEY = 'pf-queue';
const rd = () => { try { return JSON.parse(localStorage.getItem(KEY) || '[]'); } catch { return []; } };
const wr = q => { try { localStorage.setItem(KEY, JSON.stringify(q)); } catch { } };
const id = () => (crypto.randomUUID ? crypto.randomUUID() : Date.now() + '-' + Math.random().toString(36).slice(2)).slice(0, 60);
let busy = false;
PF.offline = {
  count: () => rd().filter(x => x.u === PF.state.me?.id).length,
  /* Save to the server; if there is no connection, keep it here. Same key on every retry, so nothing is double counted. */
  async save(body) {
    const key = id();
    try { const r = await PF.api('POST', '/api/txns', body, { 'Idempotency-Key': key }); return { id: r.id }; }
    catch (e) {
      if (e.code !== 'offline') throw e;
      const q = rd(); q.push({ key, body, u: PF.state.me?.id, at: Date.now() }); wr(q); PF.offline.badge(); return { queued: true };
    }
  },
  async flush() {
    if (busy || !navigator.onLine || !PF.state.me) return; busy = true;
    try {
      let q = rd(), done = 0;
      for (const it of [...q]) {
        if (it.u !== PF.state.me.id) continue;
        try { await PF.api('POST', '/api/txns', it.body, { 'Idempotency-Key': it.key }); q = q.filter(x => x.key !== it.key); wr(q); done++; }
        catch (e) { if (e.code === 'offline') break; if (e.status === 402) { PF.toast('Renew your subscription to upload your saved entries. They are kept safely on this device.', { bad: true }); break; } if (e.status >= 400 && e.status < 500 && e.status !== 401) { q = q.filter(x => x.key !== it.key); wr(q); PF.toast(`One saved entry could not upload: ${e.message}`, { bad: true }); } else break; }
      }
      if (done) { PF.toast(`✓ ${done} saved ${done > 1 ? 'entries' : 'entry'} uploaded`); PF.render(); }
    } finally { busy = false; PF.offline.badge(); }
  },
  badge() {
    const n = PF.offline.count(); let b = document.getElementById('offline-pill');
    if (!n && navigator.onLine) { b?.remove(); return; }
    if (!b) { b = document.createElement('div'); b.id = 'offline-pill'; b.setAttribute('role', 'status'); document.body.appendChild(b); }
    b.textContent = navigator.onLine ? `Uploading ${n} saved ${n > 1 ? 'entries' : 'entry'}…` : `Offline${n ? ` · ${n} waiting to upload` : ' · you can still record sales and costs'}`;
    b.className = navigator.onLine ? 'ok' : '';
  },
};
window.addEventListener('online', () => { PF.offline.badge(); PF.offline.flush(); });
window.addEventListener('offline', () => PF.offline.badge());
setInterval(() => { if (PF.state.me) { PF.offline.flush(); PF.offline.badge(); } }, 20000);
})();

/* Simple mode: Home leads with who is late, advanced tools stay tucked away until asked */
(() => {
const { esc, fmt } = PF;
const get = () => { try { return localStorage.getItem('pf-simple'); } catch { return null; } };
PF.simple = () => { const v = get(); return v === null ? !PF._st?.demo : v === '1'; };
const set = on => { try { localStorage.setItem('pf-simple', on ? '1' : '0'); } catch { } };
const phone = p => { let ph = (p || '').replace(/[^\d+]/g, ''); if (ph.startsWith('0')) ph = '234' + ph.slice(1); return ph.replace('+', ''); };

/* ---- Home: who is late comes first ---- */
const baseHome = PF.routes.home;
PF.routes.home = async function (r, stale) {
  let html = await baseHome.call(this, r, stale);
  if (html == null) return html;
  let card = '';
  if (PF.can('read')) {
    try {
      const q = await PF.get('/api/collections'), late = q.items.filter(x => x.overdue_kobo > 0);
      PF._chase = Object.fromEntries(q.items.map(x => [x.party_id, x]));
      if (late.length) {
        card = `<section class="mod late" aria-labelledby="lt"><div class="mod-h"><span class="lbl" id="lt">Who is late</span><button class="link" data-act="chase">All ${q.summary.late_count} →</button></div>
          <div class="late-tot"><b class="mono">${fmt(q.summary.late_kobo)}</b><span class="muted sm"> is overdue. One tap opens a ready-written WhatsApp message.</span></div>
          ${late.slice(0, 3).map(x => `<div class="rcrow"><div><b>${esc(x.name)}</b><div class="xs muted">${x.days_late} days late</div></div><b class="mono">${fmt(x.overdue_kobo)}</b>
            <div class="rcbt">${phone(x.phone) && PF.can('write') ? `<button class="btn sm" data-act="chase-wa" data-id="${x.party_id}">WhatsApp</button>` : `<a class="btn sm sec" href="#/party/${x.party_id}">${phone(x.phone) ? 'Open' : 'Add phone'}</a>`}</div></div>`).join('')}</section>`;
      }
    } catch { }
  }
  const t = document.createElement('template'); t.innerHTML = html;
  if (PF.simple()) {
    t.content.querySelectorAll('.hlt').forEach(e => e.remove());
  }
  const foot = PF.simple() ? `<p class="fine" style="text-align:center;margin:18px 0 6px">Showing the essentials. <button class="link" data-act="simple-off">Show everything</button></p>` : '';
  html = card + t.innerHTML + foot;
  try { if (localStorage.getItem('pf-first') === '1' && PF.can('write')) { localStorage.removeItem('pf-first'); setTimeout(() => { if (!document.getElementById('scrim')) PF.acts.add({ dataset: { type: 'sold' } }); }, 1200); } } catch { }
  return html;
};
PF.acts['simple-off'] = () => { set(false); PF.toast('Showing everything'); PF.render(); };

/* ---- Settings: advanced tools behind one button ---- */
const ADV = ['recurring', 'import', 'vat', 'audit', 'connections', 'import-lists', 'scan-receipt', 'branches', 'payroll'];
const baseSettings = PF.acts.settings;
PF.acts.settings = async function (...a) {
  const out = await baseSettings.apply(this, a);
  try {
    const body = document.getElementById('sheet-body'); if (!body) return out;
    const advBtns = ADV.flatMap(k => [...body.querySelectorAll(`button[data-act="${k}"]`)]);
    if (!advBtns.length) return out;
    const simple = PF.simple();
    if (simple) advBtns.forEach(b => { b.hidden = true; b.dataset.adv = '1'; });
    const anchor = body.querySelector('[data-act="logout"]'); if (!anchor) return out;
    anchor.insertAdjacentHTML('beforebegin', `<button class="btn ghost block" style="margin-bottom:10px" data-act="adv-toggle" aria-expanded="${!simple}">${simple ? 'More tools: reminders, imports, payroll, branches ▾' : 'Hide advanced tools ▴'}</button>`);
  } catch { }
  return out;
};
PF.acts['adv-toggle'] = () => { set(!PF.simple()); PF.acts.settings(); PF.render(); };
})();

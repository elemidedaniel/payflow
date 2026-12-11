/* Keyboard and screen-reader support, page titles, and a "needs you" side panel on wide screens */
(() => {
const { esc, fmt } = PF;
const NAMES = { home: 'Home', money: 'Money', people: 'People', reports: 'Reports', ask: 'Ask PayFlow', assistant: 'Your assistant', products: 'Stock', whatif: 'What if', till: 'Till', party: 'Customer' };
const touch = 'ontouchstart' in window;

/* skip link */
const skip = document.createElement('a'); skip.className = 'skip'; skip.href = '#main'; skip.textContent = 'Skip to content';
skip.addEventListener('click', e => { e.preventDefault(); const m = document.getElementById('main'); if (m) { m.focus(); m.scrollIntoView(); } });
document.body.prepend(skip);

/* each page: title for the tab and screen readers, focus moves to the new page */
const render = PF.render;
PF.render = async function () {
  await render.apply(this, arguments);
  const main = document.getElementById('main'), r = PF.route; if (!main || !r) return;
  main.setAttribute('tabindex', '-1');
  document.title = 'PayFlow · ' + (NAMES[r.name] || 'Home');
  if (PF._lastName !== r.name) { const first = PF._lastName === undefined; PF._lastName = r.name; if (!first && !document.getElementById('scrim')) main.focus({ preventScroll: true }); }
  rail(main, r);
};

/* dialogs: focus goes in, Tab stays inside, closing returns focus to where you were */
const sheet = PF.sheet, close = PF.closeSheet;
PF.closeSheet = () => {
  const had = !!document.getElementById('scrim'); close();
  if (!PF._swap) { if (had && PF._ret?.isConnected) PF._ret.focus({ preventScroll: true }); PF._ret = null; }
};
PF.sheet = html => {
  if (!document.getElementById('scrim')) PF._ret = document.activeElement;
  PF._swap = true; let body; try { body = sheet(html); } finally { PF._swap = false; }
  const dlg = document.querySelector('#scrim .sheet'); if (!dlg) return body;
  const h = dlg.querySelector('h1,h2,h3'); if (h) dlg.setAttribute('aria-label', h.textContent.trim());
  dlg.setAttribute('tabindex', '-1');
  const f = !touch && dlg.querySelector('input:not([type=hidden]),textarea,select'); (f || dlg).focus({ preventScroll: true });
  return body;
};
document.addEventListener('keydown', e => {
  if (e.key !== 'Tab') return; const dlg = document.querySelector('#scrim .sheet'); if (!dlg) return;
  const f = [...dlg.querySelectorAll('a[href],button:not([disabled]),input:not([type=hidden]):not([disabled]),select,textarea,[tabindex]:not([tabindex="-1"])')].filter(x => x.offsetParent !== null);
  if (!f.length) { e.preventDefault(); return; }
  const first = f[0], last = f[f.length - 1];
  if (e.shiftKey && (document.activeElement === first || document.activeElement === dlg)) { e.preventDefault(); last.focus(); }
  else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
});

window.addEventListener('hashchange', () => { if (document.getElementById('scrim')) { PF._ret = null; PF.closeSheet(); } });

/* messages are announced */
new MutationObserver(ms => ms.forEach(m => m.addedNodes.forEach(n => { if (n.classList?.contains('toast')) { n.setAttribute('role', 'status'); n.setAttribute('aria-live', 'polite'); } }))).observe(document.body, { childList: true });

/* wide screens: a side panel on Money, People and Reports */
const RAIL = ['money', 'people', 'reports'];
async function rail(main, r) {
  document.querySelector('.deskrail')?.remove(); const pg = main.querySelector('.pg'); pg?.classList.remove('wide');
  if (!pg || !RAIL.includes(r.name) || innerWidth < 1180 || !PF.can('read')) return;
  const tok = PF._rt; let d; try { d = await PF.get('/api/digest'); } catch { return; }
  if (tok !== PF._rt || !pg.isConnected) return;
  const a = document.createElement('aside'); a.className = 'deskrail'; a.setAttribute('aria-label', 'Right now');
  a.innerHTML = `<div class="lbl">Right now</div>
    <div class="kv"><span class="muted sm">Cash on hand</span><b class="mono">${fmt(d.cash_kobo)}</b></div>
    <div class="kv"><span class="muted sm">Owed to you</span><b class="mono">${fmt(d.owed_to_you_kobo)}</b></div>
    <div class="kv"><span class="muted sm">You owe</span><b class="mono">${fmt(d.you_owe_kobo)}</b></div>
    <div class="lbl" style="margin-top:16px">Needs you</div>
    ${d.attention.length ? d.attention.map(i => `<a class="deskrail-i" href="${esc(i.route)}"><span aria-hidden="true">${i.icon}</span><span>${esc(i.text)}${i.kobo ? `<b class="mono"> ${fmt(i.kobo)}</b>` : ''}</span></a>`).join('') : '<p class="muted sm">Nothing needs you today.</p>'}
    ${PF.can('write') ? '<a class="deskrail-i" href="#/assistant"><span aria-hidden="true">🤖</span><span>Open your assistant</span></a>' : ''}`;
  pg.classList.add('wide'); pg.appendChild(a);
}
})();

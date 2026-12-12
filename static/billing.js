/* Plan and payment (hosted sites only; on a single-business install none of this shows) */
(() => {
const { esc, fmt } = PF;
const day = iso => iso ? new Date(iso + 'T00:00:00').toLocaleDateString('en-NG', { day: 'numeric', month: 'short', year: 'numeric' }) : '';
const KEY = 'pf-pay-ref';
const ss = { get: () => { try { return sessionStorage.getItem(KEY); } catch { return null; } }, set: v => { try { v ? sessionStorage.setItem(KEY, v) : sessionStorage.removeItem(KEY); } catch { } } };

/* Paystack sends people back to  https://your-address/?reference=...  Remember it, tidy the address bar. */
(() => { const q = new URLSearchParams(location.search), r = q.get('reference') || q.get('trxref'); if (r && /^pf-[a-z0-9-]+-[0-9a-f]{12}$/.test(r)) { ss.set(r); history.replaceState(null, '', location.pathname + location.hash); } })();

const WORDS = { trial: 'Free trial', active: 'Active', grace: 'Payment overdue', locked: 'Paused' };
const note = s => s.status === 'trial' ? `Your free trial ends ${day(s.ends)} (${s.days_left} day${s.days_left === 1 ? '' : 's'} left).`
  : s.status === 'active' ? `Paid until ${day(s.ends)} (${s.days_left} day${s.days_left === 1 ? '' : 's'} left).`
  : s.status === 'grace' ? `Your plan ended on ${day(s.ends)}. You can keep working for ${Math.max(0, s.grace_days + s.days_left)} more day(s). Please renew.`
  : `Your plan ended on ${day(s.ends)}. New entries are paused. Your books are safe and you can still view and download them.`;

PF.routes.billing = async () => {
  const s = await PF.get('/api/billing');
  if (!s.enabled) return PF.empty('🧾', 'No plan needed', 'This PayFlow is not billed.');
  if (!PF.can('users')) return `<div class="page-title">Plan</div><div class="card"><b>${WORDS[s.status]}</b><p class="muted sm">${s.status === 'locked' ? 'New entries are paused until the owner renews.' : 'Ask the owner about the plan.'}</p></div>`;
  const pend = ss.get();
  return `<div class="page-title">Billing and plan</div>
  <div class="card bl-card bl-${s.status}"><div class="lbl" style="display:flex;justify-content:space-between">Your plan <button class="link" data-act="bl-receipts">Receipts</button></div><div class="bl-st">${WORDS[s.status]}</div><p class="muted sm" style="margin:6px 0 0">${note(s)}</p></div>
  ${s.auto?.has_card || s.auto?.on ? `<div class="card"><div class="lbl">Automatic renewal</div><p style="margin:6px 0"><b>${s.auto.on ? 'On' : 'Off'}</b>${s.auto.card ? ' · ' + esc(s.auto.card) : ''}</p>${s.auto.failed ? '<p class="out sm">The last 3 attempts to charge your card did not work, so automatic renewal is paused. Please renew below.</p>' : '<p class="muted sm">PayFlow charges your saved card the day before your plan ends.</p>'}<button class="btn ghost sm" data-act="bl-auto" data-on="${s.auto.on ? 0 : 1}">${s.auto.on ? 'Turn off and forget my card' : 'Turn on'}</button></div>` : ''}
  ${s.can_pay ? `<div class="card"><div class="lbl">Renew</div>
    <div class="bl-plans" role="radiogroup" aria-label="Choose a plan">${s.plans.map((p, i) => `<label class="bl-plan"><input type="radio" name="plan" value="${p.id}" ${i === 0 ? 'checked' : ''}><span><b>${esc(p.label)}</b><span class="mono">${fmt(p.amount_kobo)}</span></span></label>`).join('')}</div>
    <label class="bl-auto"><input type="checkbox" id="bl-autochk" ${s.auto?.on ? 'checked' : ''}><span><b>Renew automatically</b><small>Paystack saves your card token (never the card number). You are charged only when the plan is about to end, and you can turn this off any time.</small></span></label>
    <label class="lbl" for="bl-email" style="display:block;margin:14px 0 6px">Email for your receipt</label>
    <input class="inp" id="bl-email" type="email" autocomplete="email" value="${esc(s.email || '')}" placeholder="you@yourshop.com" style="width:100%">
    <button class="btn block" data-act="bl-pay" style="margin-top:12px">Pay securely with Paystack</button>
    <p class="xs muted" style="margin:10px 0 0">You pay on Paystack's own page. PayFlow never sees your card details.</p></div>
    ${pend ? `<div class="card"><b>Paid already?</b><p class="muted sm">If you just paid and your plan has not updated, check the payment.</p><button class="btn ghost" data-act="bl-check">Check payment</button></div>` : ''}`
  : `<div class="card"><b>Online payment is not switched on yet</b><p class="muted sm">Please contact PayFlow support to renew.</p></div>`}`;
};
PF.acts['bl-pay'] = async el => {
  const plan = document.querySelector('input[name=plan]:checked')?.value, email = document.getElementById('bl-email').value.trim(), auto = !!document.getElementById('bl-autochk')?.checked;
  el.disabled = true;
  try { const r = await PF.post('/api/billing/checkout', { plan, email, auto }); location.href = r.url; }
  catch (e) { el.disabled = false; PF.toast(e.message, { bad: true }); }
};
const confirm = async () => {
  const ref = ss.get(); if (!ref) return;
  try { const r = await PF.post('/api/billing/confirm', { reference: ref }); ss.set(null); bust(); PF.toast(r.applied ? `Thank you! Paid until ${day(r.paid_until)}.` : 'That payment was already counted.'); if (PF.route?.name === 'billing') PF.render(); }
  catch (e) { if (e.code === 'not_paid') PF.toast(e.message, { bad: true }); else { ss.set(null); PF.toast(e.message, { bad: true }); } }
};
PF.acts['bl-check'] = confirm;
PF.acts['bl-auto'] = async el => { try { await PF.post('/api/billing/auto', { on: el.dataset.on === '1' }); bust(); PF.toast(el.dataset.on === '1' ? 'Automatic renewal on' : 'Turned off. Your card was forgotten.'); PF.render(); } catch (e) { PF.toast(e.message, { bad: true }); } };
PF.acts['bl-receipts'] = async () => {
  try {
    const r = (await PF.get('/api/billing/receipts')).items; PF._rcpt = Object.fromEntries(r.map(x => [x.id, x]));
    PF.sheet(`<div class="head"><h2>Receipts</h2><button class="x" data-act="close" aria-label="Close">×</button></div>${r.length ? r.map(x => `<button class="row" data-act="bl-rcpt" data-id="${x.id}" style="grid-template-columns:minmax(0,1fr) auto"><div><div class="t">${esc(x.number)}</div><div class="s">${day(x.date)} · ${x.months} month${x.months === 1 ? '' : 's'}</div></div><div class="a num">${fmt(x.amount_kobo)}</div></button>`).join('') : PF.empty('🧾', 'No payments yet', 'Your receipts appear here after you pay.')}`);
  } catch (e) { PF.toast(e.message, { bad: true }); }
};
PF.acts['bl-rcpt'] = el => {
  const x = PF._rcpt[el.dataset.id], o = x.operator; PF.closeSheet(); document.getElementById('pack')?.remove();
  const d = document.createElement('div'); d.id = 'pack';
  d.innerHTML = `<div class="pk-bar"><button class="btn sm sec" data-act="pack-close">‹ Close</button><button class="btn sm" data-act="pack-print">Print or save as PDF</button></div>
  <article class="pk"><div style="display:flex;justify-content:space-between;gap:16px;align-items:flex-start"><div><h1>${esc(o.name)}</h1>${o.address ? `<p class="xs">${esc(o.address)}</p>` : ''}${o.tin ? `<p class="xs">TIN: ${esc(o.tin)}</p>` : ''}</div><div style="text-align:right"><h2 style="margin:0;font-size:22px">${esc(x.title)}</h2><p class="xs">${esc(x.number)}<br>${day(x.date)}</p></div></div>
  <h3>Billed to</h3><p style="margin:4px 0;font-size:16px"><b>${esc(x.business)}</b>${x.email ? '<br>' + esc(x.email) : ''}</p>
  <table style="margin-top:18px"><thead><tr><th>Description</th><th class="r">Amount</th></tr></thead><tbody><tr><td>PayFlow subscription, ${x.months} month${x.months === 1 ? '' : 's'}${x.paid_until ? ' (paid until ' + day(x.paid_until) + ')' : ''}</td><td class="r">${fmt(x.net_kobo)}</td></tr>
  ${x.vat_kobo ? `<tr><td>VAT (${x.vat_pct}%)</td><td class="r">${fmt(x.vat_kobo)}</td></tr>` : ''}<tr class="tot"><td>Total paid</td><td class="r">${fmt(x.amount_kobo)}</td></tr></tbody></table>
  <p class="xs" style="margin-top:20px">Reference ${esc(x.reference)}. ${esc(x.note)}</p></article>`;
  document.body.appendChild(d); document.body.classList.add('packing'); window.scrollTo(0, 0);
};

/* banner on every page when the plan needs attention */
let cache = null; const bust = () => { cache = null; };
const state = async () => { if (cache && Date.now() - cache.t < 60000) return cache.s; try { const s = await PF.get('/api/billing'); cache = { t: Date.now(), s }; return s; } catch { return null; } };
const render = PF.render;
PF.render = async function () {
  await render.apply(this, arguments);
  if (!PF.state.me) return;
  document.querySelector('.bl-banner')?.remove();
  if (ss.get() && PF.can('users')) await confirm();
  const s = await state(); if (!s?.enabled) return;
  const soon = s.status === 'trial' || s.status === 'active' ? s.days_left <= 7 : true; if (!soon) return;
  const pg = document.querySelector('#main .pg'); if (!pg || PF.route?.name === 'billing') return;
  const msg = s.status === 'locked' ? 'Your plan has ended, so new entries are paused. Your books are safe.' : s.status === 'grace' ? 'Your plan has ended. Please renew to keep recording.' : `${s.status === 'trial' ? 'Your free trial' : 'Your plan'} ends in ${s.days_left} day${s.days_left === 1 ? '' : 's'}.`;
  const b = document.createElement('div'); b.className = 'bl-banner bl-' + s.status; b.setAttribute('role', s.status === 'locked' ? 'alert' : 'status');
  b.innerHTML = `<span>${esc(msg)}</span>${PF.can('users') ? '<a href="#/billing">Renew</a>' : ''}`; pg.prepend(b);
};
})();

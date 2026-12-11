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
  <div class="card bl-card bl-${s.status}"><div class="lbl">Your plan</div><div class="bl-st">${WORDS[s.status]}</div><p class="muted sm" style="margin:6px 0 0">${note(s)}</p></div>
  ${s.can_pay ? `<div class="card"><div class="lbl">Renew</div>
    <div class="bl-plans" role="radiogroup" aria-label="Choose a plan">${s.plans.map((p, i) => `<label class="bl-plan"><input type="radio" name="plan" value="${p.id}" ${i === 0 ? 'checked' : ''}><span><b>${esc(p.label)}</b><span class="mono">${fmt(p.amount_kobo)}</span></span></label>`).join('')}</div>
    <label class="lbl" for="bl-email" style="display:block;margin:14px 0 6px">Email for your receipt</label>
    <input class="inp" id="bl-email" type="email" autocomplete="email" value="${esc(s.email || '')}" placeholder="you@yourshop.com" style="width:100%">
    <button class="btn block" data-act="bl-pay" style="margin-top:12px">Pay securely with Paystack</button>
    <p class="xs muted" style="margin:10px 0 0">You pay on Paystack's own page. PayFlow never sees your card details.</p></div>
    ${pend ? `<div class="card"><b>Paid already?</b><p class="muted sm">If you just paid and your plan has not updated, check the payment.</p><button class="btn ghost" data-act="bl-check">Check payment</button></div>` : ''}`
  : `<div class="card"><b>Online payment is not switched on yet</b><p class="muted sm">Please contact PayFlow support to renew.</p></div>`}`;
};
PF.acts['bl-pay'] = async el => {
  const plan = document.querySelector('input[name=plan]:checked')?.value, email = document.getElementById('bl-email').value.trim();
  el.disabled = true;
  try { const r = await PF.post('/api/billing/checkout', { plan, email }); location.href = r.url; }
  catch (e) { el.disabled = false; PF.toast(e.message, { bad: true }); }
};
const confirm = async () => {
  const ref = ss.get(); if (!ref) return;
  try { const r = await PF.post('/api/billing/confirm', { reference: ref }); ss.set(null); bust(); PF.toast(r.applied ? `Thank you! Paid until ${day(r.paid_until)}.` : 'That payment was already counted.'); if (PF.route?.name === 'billing') PF.render(); }
  catch (e) { if (e.code === 'not_paid') PF.toast(e.message, { bad: true }); else { ss.set(null); PF.toast(e.message, { bad: true }); } }
};
PF.acts['bl-check'] = confirm;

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

/* Collections queue + month-end pack for the accountant */
(() => {
const { esc, fmt } = PF, biz = () => PF.state.meta?.business || 'our business';
const phone = p => { let ph = (p || '').replace(/[^\d+]/g, ''); if (ph.startsWith('0')) ph = '234' + ph.slice(1); return ph.replace('+', ''); };
const words = r => {
  const n = r.name.split(' ')[0], amt = fmt(r.overdue_kobo || r.open_kobo), b = biz();
  if (r.tone === 'final') return `Hello ${n}, this is ${b}. Your balance of ${amt} is now ${r.days_late} days overdue. Please settle it today or call us so we can agree a plan. Thank you.`;
  if (r.tone === 'firm') return `Hello ${n}, ${b} here. ${amt} is ${r.days_late} days past due. Please pay this week or tell us when we should expect it. Thank you.`;
  if (r.tone === 'friendly') return `Hello ${n}, a gentle reminder from ${b}: ${amt} was due a few days ago. Please let us know when you can pay. Thank you!`;
  return `Hello ${n}, a heads-up from ${b}: ${amt} will fall due soon. Thank you!`;
};
const ago = r => r.last_reminded ? (r.days_since_reminder === 0 ? 'Reminded today' : `Reminded ${r.days_since_reminder}d ago`) : 'Not reminded yet';
PF.acts.chase = async () => {
  const q = await PF.get('/api/collections'); PF._chase = Object.fromEntries(q.items.map(r => [r.party_id, r]));
  const late = q.items.filter(r => r.overdue_kobo > 0), s = q.summary;
  PF.sheet(`<div class="head"><h2>Chase payments</h2><button class="x" data-act="close" aria-label="Close">×</button></div>
    ${late.length ? `<p class="muted sm" style="margin-bottom:12px"><b>${fmt(s.late_kobo)}</b> is late across ${s.late_count} customer${s.late_count > 1 ? 's' : ''}. Biggest and oldest first. Each message opens in WhatsApp for you to send; nothing goes out by itself.</p>
    ${late.map(r => { const ph = phone(r.phone), recent = r.days_since_reminder !== null && r.days_since_reminder < 3; return `<div class="rcrow"><div><b>${esc(r.name)}</b><div class="xs muted">${r.days_late} days late · ${r.tone} · ${ago(r)}</div></div><b class="mono">${fmt(r.overdue_kobo)}</b>
      <div class="rcbt">${ph && PF.can('write') ? `<button class="btn sm ${recent ? 'sec' : ''}" data-act="chase-wa" data-id="${r.party_id}">${recent ? 'Again' : 'WhatsApp'}</button>` : `<a class="btn sm sec" href="#/party/${r.party_id}" data-act="close">${ph ? 'Open' : 'Add phone'}</a>`}</div></div>`; }).join('')}`
    : PF.empty('🎉', 'Nobody is late', 'Every customer is paid up or not yet due.')}`);
};
PF.acts['chase-wa'] = async el => {
  const r = PF._chase[el.dataset.id], ph = phone(r.phone);
  window.open(`https://wa.me/${ph}?text=${encodeURIComponent(words(r))}`, '_blank', 'noopener');
  try { await PF.post(`/api/parties/${r.party_id}/reminded`, { amount_kobo: r.overdue_kobo }); PF.toast('Marked as reminded'); await PF.acts.chase(); } catch (e) { PF.toast(e.message, { bad: true }); }
};

const bk = { not_due: 'Not due yet', d1_30: '1–30 days late', d31_60: '31–60 days late', d61: 'Over 60 days late' };
const ageT = (t, a) => `<table><thead><tr><th>${t}</th><th class="r">Amount</th></tr></thead><tbody>${Object.entries(bk).map(([k, l]) => `<tr><td>${l} (${a.buckets[k].count})</td><td class="r">${fmt(a.buckets[k].kobo)}</td></tr>`).join('')}<tr class="tot"><td>Total</td><td class="r">${fmt(a.total_kobo)}</td></tr></tbody></table>`;
PF.acts.pack = async el => {
  const m = el?.dataset?.m || '';
  const [p, a, cf] = await Promise.all([PF.get('/api/reports/pnl' + (m ? '?month=' + m : '')), PF.get('/api/reports/analytics'), PF.get('/api/collections')]);
  const lines = (t, rows) => `<table><thead><tr><th>${t}</th><th class="r">Amount</th></tr></thead><tbody>${rows.length ? rows.map(r => `<tr><td>${esc(r.name)}</td><td class="r">${fmt(r.kobo)}</td></tr>`).join('') : '<tr><td colspan="2">None recorded</td></tr>'}</tbody></table>`;
  document.getElementById('pack')?.remove();
  const d = document.createElement('div'); d.id = 'pack';
  d.innerHTML = `<div class="pk-bar"><button class="btn sm sec" data-act="pack-close">‹ Close</button><button class="btn sm" data-act="pack-print">Print or save as PDF</button></div>
  <article class="pk"><h1>${esc(biz())}</h1><h2>Month-end pack · ${esc(p.label)}</h2><p class="xs">Prepared ${PF.iso(new Date())}. Profit is on an accrual basis (sales and bills counted when issued). Cash balances are what is in your accounts today.</p>
  <h3>1. Profit and loss</h3>${lines('Income', p.income)}${lines('Costs', p.costs)}
  <table><tbody><tr class="tot"><td>Total income</td><td class="r">${fmt(p.income_kobo)}</td></tr><tr class="tot"><td>Total costs</td><td class="r">${fmt(p.cost_kobo)}</td></tr><tr class="tot"><td>${p.profit_kobo < 0 ? 'Loss' : 'Profit'}${p.margin_pct !== null ? ` (${p.margin_pct}% margin)` : ''}</td><td class="r">${fmt(p.profit_kobo)}</td></tr><tr><td>Owner took out</td><td class="r">${fmt(p.owner_took_kobo)}</td></tr><tr><td>Owner put in</td><td class="r">${fmt(p.owner_added_kobo)}</td></tr></tbody></table>
  <h3>2. Cash and bank accounts (today)</h3><table><thead><tr><th>Account</th><th class="r">Balance</th></tr></thead><tbody>${a.accounts.map(x => `<tr><td>${esc(x.name)}</td><td class="r">${fmt(x.balance_kobo)}</td></tr>`).join('')}<tr class="tot"><td>Total</td><td class="r">${fmt(a.cash_kobo)}</td></tr></tbody></table>
  <h3>3. Money customers owe you</h3>${ageT('Age of debt', a.receivables)}
  ${cf.items.length ? `<table><thead><tr><th>Customer</th><th class="r">Late</th><th class="r">Total owed</th></tr></thead><tbody>${cf.items.map(r => `<tr><td>${esc(r.name)}</td><td class="r">${fmt(r.overdue_kobo)}</td><td class="r">${fmt(r.open_kobo)}</td></tr>`).join('')}</tbody></table>` : ''}
  <h3>4. Money you owe suppliers</h3>${ageT('Age of bills', a.payables)}
  <p class="xs">Figures come straight from the recorded entries. Nothing here is estimated.</p></article>`;
  document.body.appendChild(d); document.body.classList.add('packing'); window.scrollTo(0, 0);
};
PF.acts['pack-close'] = () => { document.getElementById('pack')?.remove(); document.body.classList.remove('packing'); };
PF.acts['pack-print'] = () => window.print();
})();

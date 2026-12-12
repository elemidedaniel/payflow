/* Weekly report card: one page to read in a minute, print, share on WhatsApp or email */
(() => {
const { esc, fmt } = PF;
const biz = () => PF.state.meta?.business || '';
const dd = iso => new Date(iso + 'T00:00:00').toLocaleDateString('en-NG', { day: 'numeric', month: 'short' });
const arrow = c => c.dir === 'same' ? '<span class="wk-chg">same as last week</span>' : `<span class="wk-chg ${c.dir === 'up' ? 'up' : 'down'}">${c.dir === 'up' ? '▲' : '▼'} ${c.pct === null ? fmt(Math.abs(c.kobo)) : Math.abs(c.pct) + '%'} vs last week</span>`;
PF.acts.weekly = async el => {
  let c; try { c = await PF.get('/api/reports/weekly' + (el?.dataset?.end ? '?end=' + el.dataset.end : '')); } catch (e) { return PF.toast(e.message, { bad: true }); }
  PF._wk = c; document.getElementById('pack')?.remove();
  const d = document.createElement('div'); d.id = 'pack';
  d.innerHTML = `<div class="pk-bar"><button class="btn sm sec" data-act="pack-close">‹ Close</button><span style="display:flex;gap:8px;flex-wrap:wrap;justify-content:flex-end"><button class="btn sm sec" data-act="wk-wa">Send on WhatsApp</button>${c.email_on ? '<button class="btn sm sec" data-act="wk-mail">Email it</button>' : ''}<button class="btn sm" data-act="pack-print">Print or save as PDF</button></span></div>
  <article class="pk wk"><p class="wk-eyebrow">Weekly report card · ${dd(c.start)} to ${dd(c.end)}</p><h1>${esc(c.business)}</h1>
  <p class="wk-head">${esc(c.headline)}</p>
  <div class="wk-grid"><div class="wk-cell"><span>Money in</span><b class="num">${fmt(c.income_kobo)}</b>${arrow(c.income_change)}</div><div class="wk-cell"><span>Money out</span><b class="num">${fmt(c.cost_kobo)}</b></div><div class="wk-cell wk-big"><span>${c.profit_kobo < 0 ? 'Loss' : 'Profit'}</span><b class="num ${c.profit_kobo < 0 ? 'out' : 'in'}">${fmt(c.profit_kobo)}</b>${arrow(c.profit_change)}</div></div>
  <div class="wk-grid wk-3"><div class="wk-cell"><span>Cash now</span><b class="num">${fmt(c.cash_kobo)}</b></div><div class="wk-cell"><span>Owed to you</span><b class="num">${fmt(c.owed_to_you_kobo)}</b>${c.overdue_kobo ? `<small class="out">${fmt(c.overdue_kobo)} late</small>` : ''}</div><div class="wk-cell"><span>You owe</span><b class="num">${fmt(c.you_owe_kobo)}</b></div></div>
  ${c.todo.length ? `<h3>Needs you</h3><ul class="wk-todo">${c.todo.map(t => `<li>${esc(t)}</li>`).join('')}</ul>` : '<p class="wk-ok">✓ Nothing urgent this week.</p>'}
  ${c.top_income.length || c.top_costs.length ? `<div class="wk-two"><div><h3>Best earners</h3>${c.top_income.map(r => `<div class="kv"><span>${esc(r.name)}</span><b class="num">${fmt(r.kobo)}</b></div>`).join('') || '<p class="xs">None</p>'}</div><div><h3>Biggest costs</h3>${c.top_costs.map(r => `<div class="kv"><span>${esc(r.name)}</span><b class="num">${fmt(r.kobo)}</b></div>`).join('') || '<p class="xs">None</p>'}</div></div>` : ''}
  ${c.late.length ? `<h3>Late customers</h3><table><thead><tr><th>Customer</th><th class="r">Late by</th><th class="r">Amount</th></tr></thead><tbody>${c.late.map(r => `<tr><td>${esc(r.name)}</td><td class="r">${r.days_late} days</td><td class="r">${fmt(r.overdue_kobo)}</td></tr>`).join('')}</tbody></table>` : ''}
  <p class="xs">Prepared by PayFlow ${PF.iso(new Date())} from your recorded entries. Nothing here is estimated.</p></article>`;
  document.body.appendChild(d); document.body.classList.add('packing'); window.scrollTo(0, 0);
};
PF.acts['wk-wa'] = () => window.open('https://wa.me/?text=' + encodeURIComponent(PF._wk.text), '_blank', 'noopener');
PF.acts['wk-mail'] = () => {
  PF.sheet(`<div class="head"><h2>Email this report</h2><button class="x" data-act="close" aria-label="Close">×</button></div>
    <label class="field"><span>Send to</span><input class="inp" id="wk-to" type="email" autocomplete="email" placeholder="partner@example.com"></label>
    <div class="err" id="wk-err" role="alert"></div><button class="btn block" data-act="wk-send">Send</button><p class="fine">You can send up to 30 emails a day.</p>`);
};
PF.acts['wk-send'] = async el => {
  el.disabled = true;
  try { await PF.post('/api/reports/weekly/email', { to: document.getElementById('wk-to').value.trim() }); PF.closeSheet(); PF.toast('✓ Sent'); }
  catch (e) { document.getElementById('wk-err').textContent = e.message; el.disabled = false; }
};
})();

/* What-if cash scenarios and reliability tags */
(() => {
const { esc, fmt, compact } = PF;
PF.scoreTag = id => { const x = PF._sc?.[id]; if (!x) return ''; const w = { A: 'Reliable', B: 'Mostly on time', C: 'Often late', D: 'Usually late' }[x.grade]; return ` · <span class="tag t-${x.grade <= 'B' ? 'info' : 'warn'}" title="${x.on_time_pct}% paid on time">${x.grade} · ${w}</span>`; };
const chart = d => {
  const W = 340, H = 170, P = { l: 6, r: 6, t: 10, b: 20 }, all = [...d.baseline, ...d.scenario].map(x => x.balance), lo = Math.min(0, ...all), hi = Math.max(1, ...all);
  const X = i => P.l + i * (W - P.l - P.r) / (d.scenario.length - 1), Y = v => P.t + (hi - v) * (H - P.t - P.b) / (hi - lo || 1);
  const path = a => a.map((x, i) => `${i ? 'L' : 'M'}${X(i).toFixed(1)},${Y(x.balance).toFixed(1)}`).join(' ');
  return `<svg viewBox="0 0 ${W} ${H}" class="wi-svg" role="img" aria-label="Cash by week: usual against your what-if"><line x1="${P.l}" x2="${W - P.r}" y1="${Y(0)}" y2="${Y(0)}" stroke="var(--coral)" stroke-dasharray="3 4" opacity=".7"/><text x="${W - P.r}" y="${Y(0) - 4}" text-anchor="end" class="xs" fill="var(--coral)">ZERO</text>
    ${d.changed ? `<path d="${path(d.baseline)}" fill="none" stroke="var(--muted)" stroke-width="1.5" stroke-dasharray="4 4"/>` : ''}<path d="${path(d.scenario)}" fill="none" stroke="var(--lime)" stroke-width="2.4" stroke-linejoin="round"/>
    ${d.scenario.map((x, i) => i % 3 === 0 ? `<text x="${X(i)}" y="${H - 4}" text-anchor="middle" class="xs" fill="var(--muted)">W${i + 1}</text>` : '').join('')}</svg>`;
};
const num = id => { const v = document.getElementById(id)?.value; return v ? PF.kobo(v) : 0; };
PF.routes.whatif = async () => {
  const parts = PF._parties || await PF.get('/api/parties'); PF._parties = parts;
  const cust = parts.filter(p => p.kind === 'customer' && p.owed_kobo > 0);
  return `<div style="padding:16px 0 4px"><button class="link" data-act="back">‹ Back</button></div><div class="page-title">What if…?</div>
  <p class="muted sm" style="margin:-4px 0 14px">Change one thing and watch your cash for the next 12 weeks. Nothing you try here is saved.</p>
  <div class="card"><label class="field"><span>All customers pay this late</span><select class="inp" id="wi-delay">${[0, 7, 14, 30, 60].map(n => `<option value="${n}">${n ? n + ' days late' : 'On time (as usual)'}</option>`).join('')}</select></label>
    ${cust.length ? `<label class="field"><span>Only this customer is late</span><div style="display:grid;grid-template-columns:1fr 132px;gap:8px"><select class="inp" id="wi-party"><option value="">Nobody in particular</option>${cust.map(p => `<option value="${p.id}">${esc(p.name)} (${fmt(p.owed_kobo)})</option>`).join('')}</select><select class="inp" id="wi-pd">${[14, 30, 60].map(n => `<option value="${n}">+${n} days</option>`).join('')}</select></div></label>` : ''}
    <label class="field"><span>A big purchase or payment (₦)</span><div style="display:grid;grid-template-columns:1fr 132px;gap:8px"><input class="inp" id="wi-one" inputmode="numeric" placeholder="e.g. 300000"><select class="inp" id="wi-wk">${[0, 1, 2, 3, 4, 6, 8].map(n => `<option value="${n}">${n ? 'In week ' + (n + 1) : 'This week'}</option>`).join('')}</select></div></label>
    <label class="field"><span>A new cost every month (₦), like a new worker</span><input class="inp" id="wi-ex" inputmode="numeric" placeholder="e.g. 120000"></label>
    <label class="field"><span>New sales you expect each week (₦, your own estimate)</span><input class="inp" id="wi-sales" inputmode="numeric" placeholder="optional"></label>
    <button class="btn block" data-act="wi-run">Show me</button></div>
  <div id="wi-out"></div>`;
};
PF.acts['wi-run'] = async el => {
  const b = { delay_days: +document.getElementById('wi-delay').value, party_id: +(document.getElementById('wi-party')?.value) || null, party_delay_days: document.getElementById('wi-party')?.value ? +document.getElementById('wi-pd').value : 0, one_off_kobo: num('wi-one'), one_off_week: +document.getElementById('wi-wk').value, extra_monthly_kobo: num('wi-ex'), sales_per_week_kobo: num('wi-sales') };
  el.disabled = true;
  try {
    const d = await PF.post('/api/scenario', b), bad = d.first_short_week !== null, was = d.baseline_short_week !== null;
    document.getElementById('wi-out').innerHTML = `<div class="card" style="margin-top:14px"><span class="pill ${bad ? 'bad' : 'good'}">${bad ? '▲ Cash could run out' : '✓ Cash stays above zero'}</span><p class="qa-t" style="margin-top:10px">${esc(d.message)}${d.changed && was !== bad ? (bad ? ' Without your change it would not.' : ' Without your change it would run short.') : ''}</p>
      <div class="wi-wrap">${chart(d)}</div><div class="xs muted" style="display:flex;gap:14px;margin:4px 0 10px"><span style="color:var(--lime)">━ This what-if</span>${d.changed ? '<span>┅ As things stand</span>' : ''}</div>
      <div class="kv"><span class="muted sm">Cash today</span><b class="mono">${fmt(d.cash_kobo)}</b></div><div class="kv"><span class="muted sm">Lowest point</span><b class="mono ${d.lowest.balance_kobo < 0 ? 'out' : ''}">${d.lowest.balance_kobo < 0 ? '−' : ''}${fmt(Math.abs(d.lowest.balance_kobo))} (week ${d.lowest.week + 1})</b></div>
      <p class="fine" style="margin-top:10px">${esc(d.note)}</p></div>`;
  } catch (e) { PF.toast(e.message, { bad: true }); } finally { el.disabled = false; }
};
})();

/* ---------- activity log, VAT, printable invoice ---------- */
(() => {
const { esc, fmt } = PF;
const when = iso => new Date(iso).toLocaleString('en-NG', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit', timeZone: 'Africa/Lagos' });
PF.acts.audit = async () => {
  const d = await PF.get('/api/audit?limit=150');
  PF.sheet(`<div class="head"><h2>Activity log</h2><button class="x" data-act="close" aria-label="Close">×</button></div><p class="muted sm" style="margin-bottom:10px">Who did what, newest first. This cannot be edited.</p>
    ${d.items.map(a => `<div class="rcrow"><div><b>${esc(a.what)}</b><div class="xs muted">${esc(a.who)} · ${when(a.at)}${a.detail ? ' · ' + esc(a.detail.slice(0, 60)) : ''}</div></div></div>`).join('') || PF.empty('📜', 'Nothing yet', '')}`);
};
PF.acts.vat = async () => {
  const v = await PF.get('/api/vat'); PF._vat = v;
  PF.sheet(`<div class="head"><h2>VAT estimate</h2><button class="x" data-act="close" aria-label="Close">×</button></div>
    <label class="field"><span>Is your business registered for VAT?</span><select class="inp" id="vat-reg"><option value="0" ${v.registered ? '' : 'selected'}>No</option><option value="1" ${v.registered ? 'selected' : ''}>Yes</option></select></label>
    <div class="grid2"><label class="field"><span>VAT rate (%)</span><input class="inp" id="vat-rate" inputmode="decimal" value="${v.rate_pct}"></label>
    <label class="field"><span>My prices</span><select class="inp" id="vat-inc"><option value="1" ${v.prices_include_vat ? 'selected' : ''}>Already include VAT</option><option value="0" ${v.prices_include_vat ? '' : 'selected'}>Add VAT on top</option></select></label></div>
    <button class="btn block" data-act="vat-save">Save</button>
    ${v.registered ? `<div class="card" style="margin-top:14px"><div class="lbl">${esc(v.label)} · estimate</div><div class="big-n num">${fmt(v.output_vat_kobo)}</div><p class="muted sm">VAT on ${fmt(v.sales_kobo)} of sales. Return due about ${PF.short(v.due_date)} (${v.days_to_due >= 0 ? v.days_to_due + ' days away' : Math.abs(v.days_to_due) + ' days ago'}).</p></div><p class="fine">${esc(v.note)}</p>` : '<p class="fine" style="margin-top:12px">Turn this on if you are registered for VAT and PayFlow will estimate what you have collected each month.</p>'}`);
};
PF.acts['vat-save'] = async () => {
  try { await PF.put('/api/vat/settings', { registered: document.getElementById('vat-reg').value === '1', rate_pct: parseFloat(document.getElementById('vat-rate').value) || 7.5, prices_include_vat: document.getElementById('vat-inc').value === '1' }); PF.toast('Saved'); PF.acts.vat(); } catch (e) { PF.toast(e.message, { bad: true }); }
};
const biz = () => PF.state.meta?.business || '';
PF.acts['inv-print'] = el => {
  const d = PF._party, i = d.invoices.find(x => x.id === +el.dataset.id); if (!i) return;
  const cust = d.party.kind === 'customer', paid = i.total_kobo - i.open_kobo;
  document.getElementById('pack')?.remove();
  const box = document.createElement('div'); box.id = 'pack'; PF._inv = { i, party: d.party };
  box.innerHTML = `<div class="pk-bar"><button class="btn sm sec" data-act="pack-close">‹ Close</button><span style="display:flex;gap:8px">${cust && d.party.phone ? '<button class="btn sm sec" data-act="inv-wa">Send on WhatsApp</button>' : ''}${cust && i.open_kobo > 0 && PF.can('write') ? '<button class="btn sm sec" data-act="inv-link">Payment link</button>' : ''}${cust && PF.can('write') && PF._st?.mail ? '<button class="btn sm sec" data-act="inv-mail">Email</button>' : ''}<button class="btn sm" data-act="pack-print">Print or save as PDF</button></span></div>
  <article class="pk"><div style="display:flex;justify-content:space-between;align-items:flex-start;gap:16px"><div><h1>${esc(biz())}</h1><p class="xs">${cust ? 'Invoice' : 'Bill from supplier'}</p></div><div style="text-align:right"><h2 style="margin:0;font-size:22px;white-space:nowrap">${esc(i.number)}</h2><p class="xs">Issued ${esc(PF.day(i.issue_date))}<br>Due ${esc(PF.day(i.due_date))}</p></div></div>
  <h3>${cust ? 'Billed to' : 'From'}</h3><p style="margin:4px 0;font-size:16px"><b>${esc(d.party.name)}</b>${d.party.phone ? '<br>' + esc(d.party.phone) : ''}</p>
  <table style="margin-top:18px"><thead><tr><th>Description</th><th class="r">Amount</th></tr></thead><tbody><tr><td>${esc(i.note || (cust ? 'Goods and services' : 'Supplies'))}</td><td class="r">${fmt(i.total_kobo)}</td></tr>
  ${paid > 0 ? `<tr><td>Paid so far</td><td class="r">−${fmt(paid)}</td></tr>` : ''}<tr class="tot"><td>${i.open_kobo > 0 ? 'Balance due' : 'Paid in full. Thank you!'}</td><td class="r">${fmt(i.open_kobo)}</td></tr></tbody></table>
  ${cust && i.open_kobo > 0 ? `<p class="xs" style="margin-top:22px">Please pay by ${esc(PF.day(i.due_date))}. Thank you for your business.</p>` : ''}</article>`;
  document.body.appendChild(box); document.body.classList.add('packing'); window.scrollTo(0, 0);
};
PF.acts['inv-wa'] = () => {
  const { i, party } = PF._inv; let ph = (party.phone || '').replace(/[^\d+]/g, ''); if (ph.startsWith('0')) ph = '234' + ph.slice(1); ph = ph.replace('+', '');
  const msg = `Hello ${party.name.split(' ')[0]}, here is invoice ${i.number} from ${biz()}: ${fmt(i.open_kobo || i.total_kobo)}${i.open_kobo ? `, due ${PF.day(i.due_date)}` : ' (paid)'}. Thank you!`;
  window.open(`https://wa.me/${ph}?text=${encodeURIComponent(msg)}`, '_blank', 'noopener');
};
})();

/* ---------- two-step sign-in ---------- */
(() => {
const { esc } = PF;
PF.acts.twofa = async () => {
  const st = await PF.get('/api/auth/2fa');
  if (st.enabled) return PF.sheet(`<div class="head"><h2>Two-step sign-in</h2><button class="x" data-act="close" aria-label="Close">×</button></div><span class="pill good">✓ On</span><p class="muted sm" style="margin:10px 0">Signing in needs your password and a code from your authenticator app. To turn it off, enter your password and a current code.</p>
    <label class="field"><span>Password</span><input class="inp" id="tf-pw" type="password" autocomplete="current-password"></label><label class="field"><span>Current code</span><input class="inp" id="tf-code" inputmode="numeric" maxlength="6"></label><div class="err" id="tf-err"></div><button class="btn ghost block" data-act="twofa-off">Turn off</button>`);
  const s = await PF.post('/api/auth/2fa/start');
  PF.sheet(`<div class="head"><h2>Turn on two-step sign-in</h2><button class="x" data-act="close" aria-label="Close">×</button></div>
    <p class="muted sm" style="margin-bottom:10px">1. Open an authenticator app (Google Authenticator, Microsoft Authenticator, Authy). Add an account, choose “Enter a setup key”, and type this key:</p>
    <div class="card"><code style="font-size:17px;letter-spacing:.08em;word-break:break-all">${esc(s.secret.match(/.{1,4}/g).join(' '))}</code></div>
    <p class="muted sm" style="margin:10px 0">2. Type the 6-digit code the app shows to finish.</p>
    <label class="field"><span>Code</span><input class="inp" id="tf-code" inputmode="numeric" maxlength="6" autocomplete="one-time-code"></label><div class="err" id="tf-err"></div><button class="btn block" data-act="twofa-on">Turn on</button>`);
};
PF.acts['twofa-on'] = async () => { try { await PF.post('/api/auth/2fa/enable', { code: document.getElementById('tf-code').value }); PF.toast('Two-step sign-in is on'); PF.acts.twofa(); } catch (e) { document.getElementById('tf-err').textContent = e.message; } };
PF.acts['twofa-off'] = async () => { try { await PF.post('/api/auth/2fa/disable', { password: document.getElementById('tf-pw').value, code: document.getElementById('tf-code').value }); PF.toast('Turned off'); PF.closeSheet(); } catch (e) { document.getElementById('tf-err').textContent = e.message; } };
})();

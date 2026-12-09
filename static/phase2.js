/* Statement import and repeating costs */
(() => {
const { esc, fmt, compact } = PF;
const accts = () => PF.state.meta.accounts.filter(a => a.active);
const cats = k => PF.state.meta.categories.filter(c => c.active && (k === 'in' ? c.kind === 'income' : c.kind === 'expense'));
const opt = (list, sel, blank) => `${blank ? `<option value="">${blank}</option>` : ''}${list.map(c => `<option value="${c.id}" ${String(sel) === String(c.id) ? 'selected' : ''}>${esc((c.icon ? c.icon + ' ' : '') + c.name)}</option>`).join('')}`;

/* ---------- statement import ---------- */
PF.acts.import = () => {
  PF._imp = { account: (accts().find(a => a.kind === 'bank') || accts()[0] || {}).id };
  PF.sheet(`<div class="head"><h2>Import a bank statement</h2><button class="x" data-act="close" aria-label="Close">×</button></div>
    <p class="muted sm" style="margin-bottom:14px">Download your statement as a CSV or Excel-to-CSV file from your bank app or website, then add it here. You check every line before anything is saved.</p>
    <label class="field"><span>Which account is it for?</span><select class="inp" id="imp-acct">${opt(accts(), PF._imp.account)}</select></label>
    <label class="drop" for="imp-file"><b>Choose the statement file</b><small>.csv from GTBank, Access, Zenith, UBA, Opay, Moniepoint and most others</small><input type="file" id="imp-file" accept=".csv,.txt,text/csv,text/plain" hidden></label>
    <details class="how"><summary>Or paste the rows instead</summary><textarea class="inp" id="imp-text" rows="5" placeholder="Date,Description,Debit,Credit&#10;01/12/2026,POS purchase,1500.00,"></textarea><button class="btn sec sm" style="margin-top:8px" data-act="imp-paste">Read pasted rows</button></details>
    <div class="err" id="imp-err"></div>`);
  document.getElementById('imp-file').addEventListener('change', async e => { const f = e.target.files[0]; if (!f) return; if (f.size > 3e6) return (document.getElementById('imp-err').textContent = 'That file is too big. Please use one under 3 MB.'); PF.acts['imp-run'](await f.text()); });
};
PF.acts['imp-paste'] = () => PF.acts['imp-run'](document.getElementById('imp-text').value);
PF.acts['imp-run'] = async text => {
  const err = document.getElementById('imp-err'); const acct = +document.getElementById('imp-acct').value;
  if (!text.trim()) { err.textContent = 'Add a file or paste some rows first.'; return; }
  err.textContent = 'Reading the file…';
  try {
    const d = await PF.post('/api/import/preview', { account_id: acct, csv_text: text });
    PF._imp = { account: acct, rows: d.rows.map(r => ({ ...r, use: !r.duplicate })), summary: d.summary, skipped: d.skipped_count };
    PF.acts['imp-review']();
  } catch (e) { err.textContent = e.message; }
};
const impTotals = () => { const R = PF._imp.rows.filter(r => r.use); return { n: R.length, in: R.filter(r => r.kind === 'in').reduce((a, r) => a + r.amount_kobo, 0), out: R.filter(r => r.kind === 'out').reduce((a, r) => a + r.amount_kobo, 0), uns: R.filter(r => !r.category_id).length }; };
const impFoot = () => { const t = impTotals(); const el = document.getElementById('imp-foot'); if (!el) return; el.innerHTML = `<div class="mono xs"><span class="in">IN ${compact(t.in)}</span> · <span class="out">OUT ${compact(t.out)}</span> · ${t.uns} NOT SORTED</div><button class="btn" data-act="imp-commit" ${t.n ? '' : 'disabled'}>Import ${t.n} entr${t.n === 1 ? 'y' : 'ies'}</button>`; };
PF.acts['imp-review'] = () => {
  const I = PF._imp, S = I.summary;
  PF.sheet(`<div class="head"><h2>Check your statement</h2><button class="x" data-act="close" aria-label="Close">×</button></div>
    <div class="cells" style="grid-template-columns:repeat(3,1fr);margin:0 0 12px"><div class="cell"><span class="lbl">Lines</span><b class="mono">${S.count}</b></div><div class="cell"><span class="lbl">Possible duplicates</span><b class="mono ${S.duplicates ? 'warn' : ''}">${S.duplicates}</b></div><div class="cell"><span class="lbl">Need a category</span><b class="mono">${S.unsorted}</b></div></div>
    ${I.skipped ? `<p class="xs warn" style="margin-bottom:8px">▲ ${I.skipped} line${I.skipped > 1 ? 's' : ''} could not be read (no date or amount) and ${I.skipped > 1 ? 'are' : 'is'} left out.</p>` : ''}
    ${S.duplicates ? '<p class="xs muted" style="margin-bottom:8px">Lines already in your books (same account, date and amount) are unticked so you do not record them twice.</p>' : ''}
    <div class="imp-list">${I.rows.map((r, i) => `<div class="imp-r ${r.use ? '' : 'off'}" data-i="${i}"><label class="imp-c"><input type="checkbox" ${r.use ? 'checked' : ''} data-imp-use="${i}" aria-label="Include this line"></label>
      <div class="imp-m"><div class="imp-t"><span class="mono xs muted">${PF.short(r.date).toUpperCase()}</span>${r.duplicate ? '<span class="tag t-warn">Possible duplicate</span>' : ''}${r.source === 'learned' ? '<span class="tag t-info">From your history</span>' : r.source === 'rule' ? '<span class="tag t-info">Suggested</span>' : ''}</div>
        <div class="imp-d">${esc(r.desc)}</div><select class="inp sm" data-imp-cat="${i}" aria-label="Category">${opt(cats(r.kind), r.category_id, 'Not sorted yet')}</select></div>
      <b class="mono ${r.kind === 'in' ? 'in' : 'out'}">${r.kind === 'in' ? '+' : '−'}${fmt(r.amount_kobo)}</b></div>`).join('')}</div>
    <div class="imp-foot" id="imp-foot"></div><div class="err" id="imp-err"></div>`);
  impFoot();
};
document.addEventListener('change', e => {
  const u = e.target.closest?.('[data-imp-use]'), c = e.target.closest?.('[data-imp-cat]');
  if (u) { const i = +u.dataset.impUse; PF._imp.rows[i].use = u.checked; u.closest('.imp-r').classList.toggle('off', !u.checked); impFoot(); }
  if (c) { const r = PF._imp.rows[+c.dataset.impCat]; r.category_id = c.value ? +c.value : null; r.source = ''; impFoot(); }
});
PF.acts['imp-commit'] = async el => {
  const I = PF._imp, R = I.rows.filter(r => r.use); el.disabled = true; el.classList.add('loading');
  try {
    const r = await PF.post('/api/import/commit', { account_id: I.account, rows: R.map(x => ({ date: x.date, kind: x.kind, amount_kobo: x.amount_kobo, category_id: x.category_id, party_id: x.party_id, note: x.desc })) });
    PF._imp = null; PF.closeSheet(); PF.toast(`${r.imported} entries imported`); PF.render();
  } catch (e) { el.disabled = false; el.classList.remove('loading'); document.getElementById('imp-err').textContent = e.message; }
};

/* ---------- repeating costs ---------- */
const FQ = { weekly: 'Every week', monthly: 'Every month', quarterly: 'Every 3 months', yearly: 'Every year' };
const due = r => r.days_until < 0 ? `<span class="dl bd">▲ ${-r.days_until} DAY${r.days_until < -1 ? 'S' : ''} PAST</span>` : r.days_until === 0 ? '<span class="dl bd">● DUE TODAY</span>' : r.days_until <= 7 ? `<span class="dl" style="color:var(--amber)">● IN ${r.days_until} DAY${r.days_until > 1 ? 'S' : ''}</span>` : `<span class="dl mut">${PF.short(r.next_date).toUpperCase()}</span>`;
PF.acts.recurring = async () => {
  const d = await PF.get('/api/recurring'); PF._rc = d.items;
  PF.sheet(`<div class="head"><h2>Repeating costs</h2><button class="x" data-act="close" aria-label="Close">×</button></div>
    <p class="muted sm" style="margin-bottom:12px">Rent, salaries, subscriptions. PayFlow reminds you and warns when they could outrun your cash. Money is only recorded when you tap Paid.</p>
    ${d.items.length ? d.items.map(r => `<div class="rcrow"><div><b>${esc(r.name)}</b><div class="xs muted">${FQ[r.frequency]} · ${due(r)}</div></div><b class="mono">${fmt(r.amount_kobo)}</b>${PF.can('write') ? `<div class="rcbt"><button class="btn sm" data-act="rc-pay" data-id="${r.id}">Paid</button><button class="btn sm sec" data-act="rc-edit" data-id="${r.id}" aria-label="Edit ${esc(r.name)}">Edit</button></div>` : ''}</div>`).join('') : PF.empty('🔁', 'Nothing repeating yet', 'Add rent, staff pay or a subscription so it never catches you off guard.')}
    ${PF.can('write') ? '<button class="btn block" style="margin-top:12px" data-act="rc-edit">＋ Add a repeating cost</button>' : ''}`);
};
PF.acts['rc-edit'] = el => {
  const r = el?.dataset?.id ? PF._rc.find(x => x.id === +el.dataset.id) : null; PF._rcE = r || {};
  const t = r?.next_date || PF.iso(new Date());
  PF.sheet(`<div class="head"><h2>${r ? 'Edit' : 'New'} repeating cost</h2><button class="x" data-act="close" aria-label="Close">×</button></div>
    <label class="field"><span>Name</span><input class="inp" id="rc-name" placeholder="e.g. Shop rent" value="${esc(r?.name || '')}"></label>
    <div class="grid2"><label class="field"><span>Amount (₦)</span><input class="inp" id="rc-amt" inputmode="decimal" placeholder="150000" value="${r ? r.amount_kobo / 100 : ''}"></label>
    <label class="field"><span>How often</span><select class="inp" id="rc-freq">${Object.entries(FQ).map(([k, l]) => `<option value="${k}" ${r?.frequency === k || (!r && k === 'monthly') ? 'selected' : ''}>${l}</option>`).join('')}</select></label></div>
    <div class="grid2"><label class="field"><span>Next due date</span><input class="inp" id="rc-date" type="date" value="${t}"></label>
    <label class="field"><span>Category</span><select class="inp" id="rc-cat">${opt(cats('out'), r?.category_id, 'Not sorted yet')}</select></label></div>
    <label class="field"><span>Usually paid from</span><select class="inp" id="rc-acct">${opt(accts(), r?.account_id || (accts()[0] || {}).id)}</select></label>
    <div class="err" id="rc-err"></div><button class="btn block" data-act="rc-save">Save</button>
    ${r ? '<button class="btn danger block" style="margin-top:10px" data-act="rc-stop">Stop this repeating cost</button><button class="btn line block" style="margin-top:10px" data-act="rc-skip">Skip this time</button>' : ''}`);
};
PF.acts['rc-save'] = async () => {
  const v = id => document.getElementById(id).value, amt = Math.round(parseFloat(v('rc-amt').replace(/,/g, '')) * 100);
  if (!v('rc-name').trim()) return (document.getElementById('rc-err').textContent = 'Give it a name, like Shop rent.');
  if (!(amt > 0)) return (document.getElementById('rc-err').textContent = 'Enter how much it costs.');
  const body = { name: v('rc-name'), amount_kobo: amt, frequency: v('rc-freq'), next_date: v('rc-date'), category_id: v('rc-cat') ? +v('rc-cat') : null, account_id: v('rc-acct') ? +v('rc-acct') : null };
  try { if (PF._rcE?.id) await PF.put('/api/recurring/' + PF._rcE.id, body); else await PF.post('/api/recurring', body); PF.toast('Saved'); await PF.acts.recurring(); PF.render(); }
  catch (e) { document.getElementById('rc-err').textContent = e.message; }
};
PF.acts['rc-stop'] = async () => { await PF.del('/api/recurring/' + PF._rcE.id); PF.toast('Stopped. Past payments stay in your books.'); await PF.acts.recurring(); PF.render(); };
PF.acts['rc-skip'] = async () => { await PF.post(`/api/recurring/${PF._rcE.id}/skip`); PF.toast('Skipped this time'); await PF.acts.recurring(); PF.render(); };
PF.acts['rc-pay'] = el => {
  const id = +el.dataset.id, r = (PF._rc || PF._rcHome).find(x => x.id === id); PF._rcP = r;
  PF.sheet(`<div class="head"><h2>Record payment</h2><button class="x" data-act="close" aria-label="Close">×</button></div>
    <div class="card"><b>${esc(r.name)}</b><div class="xs muted">${FQ[r.frequency]} · ${due(r)}</div></div>
    <label class="field"><span>Amount actually paid (₦)</span><input class="inp" id="rp-amt" inputmode="decimal" value="${r.amount_kobo / 100}"></label>
    <div class="grid2"><label class="field"><span>Paid from</span><select class="inp" id="rp-acct">${opt(accts(), r.account_id || (accts()[0] || {}).id)}</select></label><label class="field"><span>Date paid</span><input class="inp" type="date" id="rp-date" value="${PF.iso(new Date())}"></label></div>
    <p class="xs muted" style="margin-bottom:12px">This records a cost and moves the next due date to ${PF.short(r.next_date)} plus one ${r.frequency === 'weekly' ? 'week' : r.frequency === 'monthly' ? 'month' : r.frequency === 'quarterly' ? '3 months' : 'year'}.</p>
    <div class="err" id="rp-err"></div><button class="btn block" data-act="rc-paid">Record payment</button>`);
};
PF.acts['rc-paid'] = async el => {
  const amt = Math.round(parseFloat(document.getElementById('rp-amt').value.replace(/,/g, '')) * 100); if (!(amt > 0)) return (document.getElementById('rp-err').textContent = 'Enter the amount paid.');
  el.disabled = true;
  try { await PF.post(`/api/recurring/${PF._rcP.id}/pay`, { account_id: +document.getElementById('rp-acct').value, amount_kobo: amt, date: document.getElementById('rp-date').value }); PF.closeSheet(); PF.toast(`${PF._rcP.name} recorded as paid`); PF.render(); }
  catch (e) { el.disabled = false; document.getElementById('rp-err').textContent = e.message; }
};
PF.upcomingModule = (items, due14) => {
  const can = PF.can('write');
  const list = items.filter(r => r.days_until <= 30).slice(0, 5);
  return `<section class="mod upc" aria-labelledby="up"><div class="mod-h"><span class="lbl" id="up">Coming up · 30 days</span><button class="link" data-act="recurring">${items.length ? 'Manage →' : can ? 'Set up →' : ''}</button></div>
    ${list.length ? `<div class="upc-t"><b class="mono">${fmt(list.reduce((a, r) => a + r.amount_kobo, 0))}</b><span class="xs muted">due from ${list.length} repeating cost${list.length > 1 ? 's' : ''}</span></div>${list.map(r => `<div class="upr"><div><b>${esc(r.name)}</b><div>${due(r)}</div></div><b class="mono">${compact(r.amount_kobo)}</b>${can ? `<button class="btn sm sec" data-act="rc-pay" data-id="${r.id}" aria-label="Mark ${esc(r.name)} paid">Paid</button>` : ''}</div>`).join('')}`
      : items.length ? '<p class="muted sm">Nothing due in the next 30 days.</p>' : `<p class="muted sm">${can ? 'Add rent, staff pay or subscriptions here. PayFlow will remind you and warn if they could outrun your cash.' : 'No repeating costs set up.'}</p>`}</section>`;
};
})();

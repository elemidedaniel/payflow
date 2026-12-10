/* Edit an entry, receipts, morning brief, staff takings, first-run checklist */
(() => {
const { esc, fmt } = PF;
const accts = () => PF.state.meta.accounts.filter(a => a.active);
const biz = () => PF.state.meta?.business || '';
const opts = (list, sel, blank) => `${blank ? `<option value="">${blank}</option>` : ''}${list.map(c => `<option value="${c.id}" ${String(sel) === String(c.id) ? 'selected' : ''}>${esc((c.icon ? c.icon + ' ' : '') + c.name)}</option>`).join('')}`;
const find = id => PF._txns?.[id] || PF._recent?.[id];

/* ---- extra buttons in the entry sheet ---- */
const baseTxn = PF.acts.txn;
PF.acts.txn = el => {
  baseTxn(el); const t = find(el.dataset.id); if (!t || t.kind === 'transfer') return;
  const host = document.querySelector('.sheet [data-act=void]')?.parentElement || document.querySelector('.sheet');
  const bar = document.createElement('div'); bar.className = 'grid2'; bar.style.margin = '0 0 12px';
  bar.innerHTML = `${PF.can('write') ? `<button class="btn ghost" data-act="txn-edit" data-id="${t.id}">✎ Edit</button>` : ''}${t.kind === 'in' ? `<button class="btn ghost" data-act="txn-receipt" data-id="${t.id}">🧾 Receipt</button>` : ''}`;
  const voidBtn = document.querySelector('.sheet [data-act=void]'); if (voidBtn) voidBtn.before(bar); else host.appendChild(bar);
};
PF.acts['txn-edit'] = el => {
  const t = find(el.dataset.id); if (!t) return; PF._edit = t;
  const cats = PF.state.meta.categories.filter(c => c.active && (t.kind === 'in' ? c.kind !== 'expense' : c.kind !== 'income'));
  const people = (PF._parties || []).filter(p => p.active !== false);
  PF.sheet(`<div class="head"><h2>Edit entry</h2><button class="x" data-act="close" aria-label="Close">×</button></div>
    <label class="field"><span>Amount (₦)</span><input class="inp" id="ed-amt" inputmode="decimal" value="${t.amount_kobo / 100}"></label>
    <label class="field"><span>Date</span><input class="inp" id="ed-date" type="date" value="${t.date}" max="${PF.iso(new Date())}"></label>
    <label class="field"><span>Account</span><select class="inp" id="ed-acct">${opts(accts(), t.account_id)}</select></label>
    <label class="field"><span>Category</span><select class="inp" id="ed-cat">${opts(cats, t.category_id, 'Not sorted yet')}</select></label>
    ${people.length ? `<label class="field"><span>Person</span><select class="inp" id="ed-party">${opts(people, t.party_id, 'Nobody')}</select></label>` : ''}
    <label class="field"><span>Note</span><input class="inp" id="ed-note" maxlength="200" value="${esc(t.note || '')}"></label>
    <div class="err" id="ed-err"></div><button class="btn block" data-act="txn-edit-save">Save changes</button><p class="fine">The old values are kept in the activity log.</p>`);
};
PF.acts['txn-edit-save'] = async () => {
  const t = PF._edit, v = id => document.getElementById(id)?.value;
  try { await PF.put('/api/txns/' + t.id, { amount_kobo: PF.kobo(v('ed-amt')), date: v('ed-date'), account_id: +v('ed-acct'), category_id: v('ed-cat') ? +v('ed-cat') : null, party_id: v('ed-party') ? +v('ed-party') : (t.party_id && !document.getElementById('ed-party') ? t.party_id : null), note: v('ed-note') }); PF.closeSheet(); PF.toast('Saved'); PF.render(); }
  catch (e) { document.getElementById('ed-err').textContent = e.message; }
};

/* ---- receipt for a cash sale ---- */
PF.acts['txn-receipt'] = el => {
  const t = find(el.dataset.id); if (!t) return; PF._rcpt = t;
  document.getElementById('pack')?.remove();
  const box = document.createElement('div'); box.id = 'pack';
  box.innerHTML = `<div class="pk-bar"><button class="btn sm sec" data-act="pack-close">‹ Close</button><span style="display:flex;gap:8px"><button class="btn sm sec" data-act="rcpt-wa">Share</button><button class="btn sm" data-act="pack-print">Print</button></span></div>
  <article class="pk" style="max-width:380px"><h1 style="font-size:22px">${esc(biz())}</h1><p class="xs">Receipt</p><table><tbody><tr><td>${esc(t.category)}${t.note ? '<br><span class="xs">' + esc(t.note) + '</span>' : ''}</td><td class="r">${fmt(t.amount_kobo)}</td></tr><tr class="tot"><td>Total paid</td><td class="r">${fmt(t.amount_kobo)}</td></tr></tbody></table>
  <p class="xs">${esc(PF.day(t.date))}${t.party ? ' · ' + esc(t.party) : ''}<br>Receipt no. R-${String(t.id).padStart(5, '0')}</p><p class="xs">Thank you for your business.</p></article>`;
  document.body.appendChild(box); document.body.classList.add('packing'); window.scrollTo(0, 0);
};
PF.acts['rcpt-wa'] = () => { const t = PF._rcpt, msg = `Receipt R-${String(t.id).padStart(5, '0')} from ${biz()}: ${fmt(t.amount_kobo)} paid on ${PF.day(t.date)}. Thank you!`; if (navigator.share) navigator.share({ text: msg }).catch(() => { }); else window.open('https://wa.me/?text=' + encodeURIComponent(msg), '_blank', 'noopener'); };

/* ---- morning brief ---- */
PF.acts.brief = async () => {
  const d = await PF.get('/api/digest'), g = new Date().getHours() < 12 ? 'Good morning' : new Date().getHours() < 17 ? 'Good afternoon' : 'Good evening';
  PF.sheet(`<div class="head"><h2>${g}, ${esc((PF.state.me?.name || '').split(' ')[0])}</h2><button class="x" data-act="close" aria-label="Close">×</button></div>
    <div class="cells" style="grid-template-columns:repeat(3,1fr);margin:0 0 12px"><div class="cell"><span class="lbl">Cash now</span><b class="mono">${PF.compact(d.cash_kobo)}</b></div><div class="cell"><span class="lbl">Sold today</span><b class="mono in">${PF.compact(d.today.in_kobo)}</b></div><div class="cell"><span class="lbl">Yesterday</span><b class="mono">${PF.compact(d.yesterday.in_kobo)}</b></div></div>
    ${d.attention.length ? `<h3 style="margin:6px 0">Needs you today</h3>${d.attention.map(a => `<a class="rcrow" href="${a.route}" data-act="close"><div><b>${a.icon} ${esc(a.text)}</b></div><b class="mono">${fmt(a.kobo)}</b></a>`).join('')}` : PF.empty('☀️', 'Nothing urgent', 'No late customers, bills or repeating costs due in the next 3 days.')}
    <div class="grid2" style="margin-top:12px"><button class="btn ghost" data-act="staff">Who sold what</button><button class="btn ghost" data-act="chase">Chase payments</button></div>`);
};
PF.acts.staff = async () => {
  const d = await PF.get('/api/reports/staff');
  PF.sheet(`<div class="head"><h2>Takings today</h2><button class="x" data-act="close" aria-label="Close">×</button></div>
    ${d.people.length ? d.people.map(p => `<div class="rcrow"><div><b>${esc(p.name)}</b><div class="xs muted">${p.sales_count} sale${p.sales_count === 1 ? '' : 's'} · ${p.costs_count} cost${p.costs_count === 1 ? '' : 's'} (${fmt(p.costs_kobo)})</div></div><b class="mono in">${fmt(p.sales_kobo)}</b></div>`).join('') : PF.empty('📭', 'Nothing recorded yet today', '')}
    ${d.closes.length ? `<h3 style="margin:14px 0 6px">Cash counted at close</h3>${d.closes.map(c => `<div class="rcrow"><div><b>${esc((PF.state.meta.accounts.find(a => a.id === c.account_id) || {}).name || 'Account')}</b><div class="xs muted">Expected ${fmt(c.expected_kobo)} · counted ${fmt(c.counted_kobo)}</div></div><b class="mono ${c.difference_kobo ? 'out' : 'in'}">${c.difference_kobo ? (c.difference_kobo > 0 ? '+' : '−') + fmt(Math.abs(c.difference_kobo)) : 'Matches'}</b></div>`).join('')}` : ''}`);
};

/* ---- first-run checklist on Home (owner) ---- */
const baseHome = PF.routes.home;
PF.routes.home = async r => {
  const html = await baseHome(r);
  let gone = false; try { gone = localStorage.getItem('pf-checklist-off') === '1'; } catch { }
  if (gone || !PF.can('users')) return html;
  let o; try { o = await PF.get('/api/onboarding'); } catch { return html; }
  if (o.done >= o.total) return html;
  const card = `<section class="mod chk" aria-labelledby="ck"><div class="mod-h"><span class="lbl" id="ck">Get set up · ${o.done} of ${o.total}</span><button class="link" data-act="chk-hide">Hide</button></div>
    <div class="bar"><i style="width:${Math.round(o.done * 100 / o.total)}%"></i></div>
    ${o.items.map(i => `<a class="chk-i ${i.done ? 'done' : ''}" href="${i.route}"><span class="chk-b" aria-hidden="true">${i.done ? '✓' : ''}</span><span><b>${esc(i.title)}</b><span class="xs muted"> ${i.done ? 'Done' : esc(i.hint)}</span></span></a>`).join('')}</section>`;
  return card + html;
};
PF.acts['chk-hide'] = () => { try { localStorage.setItem('pf-checklist-off', '1'); } catch { } PF.render(); };
})();

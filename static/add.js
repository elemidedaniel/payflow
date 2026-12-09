/* The + button: keypad first, everything else filled in sensibly */
(() => {
const { esc, fmt } = PF;
const store = { get: k => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch { } } };
const grp = s => s.replace(/\B(?=(\d{3})+(?!\d))/g, ',');
const showAmt = v => { if (!v) return '0'; const [i, d] = v.split('.'); return grp(i || '0') + (d !== undefined ? '.' + d : ''); };

/* ---------- keypad ---------- */
const keypadHTML = () => `<div class="amountbox"><small id="kp-sub">${esc(PF._kp.sub || '')}</small><div class="big num ${PF._kp.val ? '' : 'empty'}" id="kp-big">₦${showAmt(PF._kp.val)}</div>${PF._kp.hint || ''}</div>
  <div class="keys">${['1', '2', '3', '4', '5', '6', '7', '8', '9', '000', '0', '⌫'].map(k => `<button class="key" data-act="k" data-k="${k}" aria-label="${k === '⌫' ? 'Delete' : k}">${k}</button>`).join('')}</div>
  <div class="err" id="kp-err" style="text-align:center"></div><button class="btn block" id="kp-go" data-act="kp-go" style="padding:16px" ${PF._kp.val ? '' : 'disabled'}>${esc(PF._kp.cta || 'Next')}</button>`;
const kpDraw = () => {
  const big = document.getElementById('kp-big'); if (!big) return;
  big.textContent = '₦' + showAmt(PF._kp.val); big.classList.toggle('empty', !PF._kp.val);
  const g = document.getElementById('kp-go'); if (g) g.disabled = !PF._kp.val || PF.kobo(PF._kp.val) <= 0;
};
const kpKey = k => {
  let v = PF._kp.val;
  if (k === '⌫') v = v.slice(0, -1);
  else if (k === '.') { if (!v.includes('.')) v = (v || '0') + '.'; }
  else { if (v.includes('.') && v.split('.')[1].length >= 2) return; if (v.replace('.', '').length >= 12) return; v = v === '0' ? k : v + k; if (v === '000') v = ''; }
  PF._kp.val = v; kpDraw();
};
PF.acts.k = el => kpKey(el.dataset.k);
document.addEventListener('keydown', e => {
  if (!PF._kp || !document.getElementById('kp-big') || /INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName || '')) return;
  if (/^[0-9.]$/.test(e.key)) kpKey(e.key); else if (e.key === 'Backspace') kpKey('⌫'); else if (e.key === 'Enter') PF.acts['kp-go']();
});
PF.acts['kp-go'] = async () => {
  const k = PF.kobo(PF._kp.val); if (k <= 0) return;
  const b = document.getElementById('kp-go'); if (b) b.disabled = true;
  try { await PF._kp.onDone(k); } catch (e) { const er = document.getElementById('kp-err'); if (er) er.textContent = e.message; if (b) b.disabled = false; }
};
PF.keypad = o => {
  PF._kp = { val: o.initial ? String(o.initial / 100) : '', sub: o.sub, cta: o.cta, hint: o.hint, onDone: o.onDone };
  PF.sheet(`<div class="head"><h2>${esc(o.title)}</h2><button class="x" data-act="close">×</button></div>${keypadHTML()}`);
};

/* ---------- the add flow ---------- */
const TYPES = {
  sold: { t: 'Sold', d: 'Money came in', e: '🛍️', bg: 'var(--in-bg)', title: 'Money came in', q: 'How much did you get?', kind: 'in', cat: 'income', party: 'customer', cta: 'Next' },
  spent: { t: 'Spent', d: 'Money went out', e: '💸', bg: 'var(--out-bg)', title: 'Money went out', q: 'How much did you spend?', kind: 'out', cat: 'expense', party: 'supplier', cta: 'Next' },
  owed_me: { t: 'Sold on credit', d: 'They will pay later', e: '🤝', bg: 'var(--info-bg)', title: 'Sold on credit', q: 'How much do they owe you?', cat: 'income', party: 'customer', needParty: true },
  i_owe: { t: 'Bought on credit', d: 'You will pay later', e: '📦', bg: 'var(--warn-bg)', title: 'Bought on credit', q: 'How much do you owe?', cat: 'expense', party: 'supplier', needParty: true },
  got_paid: { t: 'Customer paid', d: 'Money for an old sale', e: '✅', bg: 'var(--in-bg)', title: 'Customer paid you', q: 'How much did they pay?', party: 'customer', needParty: true, settle: true, owing: true },
  i_paid: { t: 'I paid a supplier', d: 'Settle a bill', e: '🧾', bg: 'var(--out-bg)', title: 'You paid a supplier', q: 'How much did you pay?', party: 'supplier', needParty: true, settle: true, owing: true },
  transfer: { t: 'Move money', d: 'Cash to bank, etc.', e: '🔁', bg: 'var(--info-bg)', title: 'Move money', q: 'How much are you moving?', transfer: true },
};
const A = PF.add = { s: null };

A.open = (type, partyId) => {
  if (!PF.can('write') && !PF.can('till')) return PF.toast('You can view but not add entries.', { bad: true });
  A.s = { type: null, step: 'type', amount: 0, party: null, category: null, account: null, to: null, date: PF.state.meta.today, due: null, note: '', owed: 0 };
  if (!PF.can('write')) type = 'sold';
  if (type) { A.s.type = type; if (partyId) { const p = (PF._parties || []).find(x => x.id == partyId) || PF._party?.party; A.s.party = p ? { id: p.id, name: p.name } : null; } A.s.step = TYPES[type].needParty && !A.s.party ? 'party' : 'amount'; }
  A.draw(true);
};
A.start = (type, o) => { A.s = { type, step: 'amount', amount: 0, party: { id: o.party.id, name: o.party.name }, category: null, account: null, to: null, date: PF.state.meta.today, due: null, note: '', owed: o.owed }; A.draw(true); };
PF.acts.add = el => A.open(el?.dataset?.type, el?.dataset?.party);

A.draw = (fresh) => {
  const s = A.s, T = s.type ? TYPES[s.type] : null;
  const render = html => (fresh ? PF.sheet(html) : PF.setSheet(html));
  if (s.step === 'type') {
    const ids = ['sold', 'spent', 'owed_me', 'i_owe', 'got_paid', 'i_paid'];
    return render(`<div class="head"><h2>What happened?</h2><button class="x" data-act="close">×</button></div>
      <div class="tiles">${ids.map(k => `<button class="tile" data-act="add-type" data-type="${k}"><div class="e" style="background:${TYPES[k].bg}">${TYPES[k].e}</div><b>${TYPES[k].t}</b><small>${TYPES[k].d}</small></button>`).join('')}</div>
      <div style="text-align:center;margin-top:16px"><button class="link" data-act="add-type" data-type="transfer">${TYPES.transfer.e} Move money between accounts</button></div>`);
  }
  if (s.step === 'party') return renderParty(render);
  if (s.step === 'amount') {
    const hint = T.settle && s.owed ? `<button class="chip" style="margin-top:6px" data-act="fill-owed">Pay all ${fmt(s.owed)}</button>` : '';
    PF._kp = { val: s.amount ? String(s.amount / 100) : '', sub: (s.party ? s.party.name + ' · ' : '') + T.q, cta: 'Next', hint, onDone: k => { s.amount = k; s.step = 'details'; A.draw(); } };
    return render(`<div class="head"><div style="display:flex;gap:8px;align-items:center"><button class="x" data-act="add-back" aria-label="Back">‹</button><h2>${esc(T.title)}</h2></div><button class="x" data-act="close">×</button></div>${keypadHTML()}`);
  }
  return renderDetails(render);
};
PF.acts['fill-owed'] = () => { PF._kp.val = String(A.s.owed / 100); kpDraw(); };
PF.acts['add-type'] = el => { const k = el.dataset.type; A.s.type = k; A.s.step = TYPES[k].needParty && !A.s.party ? 'party' : 'amount'; A.draw(); };
PF.acts['add-back'] = () => {
  const s = A.s; if (s.step === 'details') s.step = 'amount'; else if (s.step === 'amount') s.step = TYPES[s.type].needParty && !PF._party ? 'party' : 'type'; else s.step = 'type'; A.draw();
};

function renderParty(render) {
  const s = A.s, T = TYPES[s.type];
  const kind = T.party; const optional = !T.needParty;
  PF.get('/api/parties').then(all => {
    PF._parties = all;
    let rows = all.filter(p => p.kind === kind); if (T.owing) rows = rows.filter(p => p.owed_kobo > 0);
    rows.sort((a, b) => b.owed_kobo - a.owed_kobo || a.name.localeCompare(b.name));
    PF.setSheet(`<div class="head"><div style="display:flex;gap:8px;align-items:center"><button class="x" data-act="add-back">‹</button><h2>${kind === 'customer' ? 'Which customer?' : 'Which supplier?'}</h2></div><button class="x" data-act="close">×</button></div>
      <div class="search">${PF.icon('search')}<input class="inp" placeholder="Search" data-act-input="people-search"></div>
      ${PF.can('write') ? `<button class="row" data-act="add-new-party" style="grid-template-columns:44px minmax(0,1fr)"><div class="bub in">＋</div><div class="t" style="color:var(--brand)">New ${kind}</div></button>` : ''}
      <div>${rows.length ? rows.map(p => `<button class="row" data-pname="${esc(p.name.toLowerCase())}" data-act="pick-party" data-id="${p.id}">${PF.avatar(p.name)}<div style="min-width:0"><div class="t">${esc(p.name)}</div><div class="s">${p.owed_kobo ? (kind === 'customer' ? 'owes ' : 'you owe ') + fmt(p.owed_kobo) : 'nothing owed'}</div></div><div></div></button>`).join('') : PF.empty('🙂', T.owing ? 'Nobody owes anything' : 'No one yet', T.owing ? 'Record a credit sale or bill first.' : 'Add someone with the button above.')}</div>
      ${optional ? '<div style="text-align:center;margin-top:10px"><button class="link" data-act="skip-party">Skip, no name</button></div>' : ''}`);
  }).catch(e => PF.toast(e.message, { bad: true }));
  render(`<div class="head"><h2>Loading…</h2></div>${PF.skeleton(2)}`);
}
PF.acts['pick-party'] = el => {
  const p = (PF._parties || []).find(x => x.id == el.dataset.id); A.s.party = { id: p.id, name: p.name }; A.s.owed = p.owed_kobo;
  A.s.step = A.s.amount ? 'details' : 'amount'; A.draw();
};
PF.acts['skip-party'] = () => { A.s.party = null; A.s.step = A.s.amount ? 'details' : 'amount'; A.draw(); };
PF.acts['add-new-party'] = () => {
  const kind = TYPES[A.s.type].party;
  PF._afterParty = r => { A.s.party = { id: r.id, name: r.name }; A.s.owed = 0; A.s.step = A.s.amount ? 'details' : 'amount'; A.draw(true); };
  PF.setSheet(`<div class="head"><h2>New ${kind}</h2><button class="x" data-act="close">×</button></div>
    <label class="field"><span>Name</span><input class="inp" id="pf-name" autocomplete="off" placeholder="e.g. Mama Joy Canteen"></label>
    <label class="field"><span>Phone (for WhatsApp reminders)</span><input class="inp" id="pf-phone" inputmode="tel" placeholder="0803 000 0000"></label>
    ${kind === 'customer' ? '<label class="field"><span>Most they may owe you at once (₦, optional)</span><input class="inp" id="pf-limit" inputmode="numeric"></label>' : ''}
    <div class="err" id="pf-err"></div><button class="btn block" data-act="save-party" data-id="" data-kind="${kind}">Save and continue</button>`);
};

const chipList = (items, sel, act, extra = '') => `<div class="chips scroll">${items.map(i => `<button class="chip ${sel == i.id ? 'on' : ''}" data-act="${act}" data-id="${i.id}">${i.icon ? i.icon + ' ' : ''}${esc(i.name)}</button>`).join('')}${extra}</div>`;
function renderDetails(render) {
  const s = A.s, T = TYPES[s.type], meta = PF.state.meta;
  const accts = meta.accounts.filter(a => a.active);
  if (!s.account) { const last = +store.get('pf-acct-' + s.type) || 0; s.account = (accts.find(a => a.id === last) || accts.find(a => a.kind === 'cash') || accts[0]).id; }
  if (s.type === 'transfer' && !s.to) s.to = (accts.find(a => a.id !== s.account) || accts[0]).id;
  const cats = T.cat ? meta.categories.filter(c => c.active && (c.kind === T.cat || (s.type === 'spent' && c.kind === 'owner' && c.name.includes('took')) || (s.type === 'sold' && c.kind === 'owner' && c.name.includes('added')))) : [];
  if (T.cat && s.category === null) { const last = +store.get('pf-cat-' + s.type) || 0; const def = cats.find(c => c.id === last) || (s.type === 'sold' || s.type === 'owed_me' ? cats.find(c => c.name === 'Sales') : null); s.category = def ? def.id : 0; }
  const dueDefault = s.due || PF.addDays(s.date, 14);
  const dateChips = `<div class="chips">${[[meta.today, 'Today'], [PF.addDays(meta.today, -1), 'Yesterday']].map(([d, l]) => `<button class="chip ${s.date === d ? 'on' : ''}" data-act="set-date" data-d="${d}">${l}</button>`).join('')}<label class="chip ${s.date !== meta.today && s.date !== PF.addDays(meta.today, -1) ? 'on' : ''}" style="position:relative">📅 ${s.date !== meta.today && s.date !== PF.addDays(meta.today, -1) ? PF.short(s.date) : 'Pick'}<input type="date" max="${meta.today}" value="${s.date}" data-act-change="date" style="position:absolute;inset:0;opacity:0;width:100%"></label></div>`;
  const dueChips = `<div class="chips">${[7, 14, 30].map(n => `<button class="chip ${dueDefault === PF.addDays(s.date, n) ? 'on' : ''}" data-act="set-due" data-n="${n}">${n} days</button>`).join('')}</div><p class="xs muted" style="margin-top:6px">Due ${PF.day(dueDefault) === 'Today' ? 'today' : PF.short(dueDefault)}</p>`;
  const who = !T.transfer && !T.needParty ? `<div class="field"><span>${T.party === 'customer' ? 'Who paid? (optional)' : 'Who was it for? (optional)'}</span><button class="chip ${s.party ? 'on' : ''}" data-act="choose-party">${s.party ? esc(s.party.name) : '＋ Choose'}</button></div>` : '';
  const verb = { sold: 'Save sale', spent: 'Save cost', owed_me: 'Save credit sale', i_owe: 'Save bill', got_paid: 'Save payment', i_paid: 'Save payment', transfer: 'Move money' }[s.type];
  render(`<div class="head"><div style="display:flex;gap:8px;align-items:center"><button class="x" data-act="add-back">‹</button><h2>${esc(T.title)}</h2></div><button class="x" data-act="close">×</button></div>
    <div class="card" style="text-align:center;padding:12px"><div class="big-n num ${s.type === 'sold' || s.type === 'got_paid' ? 'in' : s.type === 'spent' || s.type === 'i_paid' ? 'out' : ''}">${fmt(s.amount)}</div>${s.party && T.needParty ? `<div class="muted sm">${esc(s.party.name)}</div>` : ''}</div>
    ${T.needParty && !T.settle ? `<div class="field"><span>${T.party === 'customer' ? 'Customer' : 'Supplier'}</span><button class="chip on" data-act="choose-party">${esc(s.party?.name || '')} ✎</button></div>` : ''}
    ${T.cat ? `<div class="field"><span>${s.type === 'sold' || s.type === 'owed_me' ? 'What kind of income?' : 'What was it for?'}</span>${chipList(cats, s.category, 'set-cat', PF.can('write') ? '<button class="chip" style="border-style:dashed;color:var(--brand)" data-act="new-cat">＋ New</button>' : '')}</div>` : ''}
    ${who}
    ${T.transfer ? `<div class="field"><span>From</span>${chipList(accts, s.account, 'set-acct')}</div><div class="field"><span>To</span>${chipList(accts.filter(a => a.id !== s.account), s.to, 'set-to')}</div>` :
      (s.type === 'owed_me' || s.type === 'i_owe' ? `<div class="field"><span>${s.type === 'owed_me' ? 'They should pay within' : 'You should pay within'}</span>${dueChips}</div>` : `<div class="field"><span>${s.type === 'sold' || s.type === 'got_paid' ? 'Where did the money go?' : 'Where did it come from?'}</span>${chipList(accts, s.account, 'set-acct')}</div>`)}
    <div class="field"><span>${s.type === 'owed_me' || s.type === 'i_owe' ? 'Date of the sale' : 'When?'}</span>${dateChips}</div>
    <label class="field"><span>Note (optional)</span><input class="inp" id="note" maxlength="200" value="${esc(s.note)}" placeholder="e.g. 5 bags of rice"></label>
    <div class="err" id="add-err"></div><button class="btn block" id="add-save" data-act="add-save" style="padding:16px">${verb}</button>`);
}
document.addEventListener('change', e => { if (e.target.dataset?.actChange === 'date' && e.target.value) { A.s.date = e.target.value; A.s.due = null; keepNote(); A.draw(); } });
const keepNote = () => { const n = document.getElementById('note'); if (n) A.s.note = n.value; };
PF.acts['set-cat'] = el => { keepNote(); A.s.category = +el.dataset.id; A.draw(); };
PF.acts['set-acct'] = el => { keepNote(); A.s.account = +el.dataset.id; if (A.s.to === A.s.account) A.s.to = null; A.draw(); };
PF.acts['set-to'] = el => { keepNote(); A.s.to = +el.dataset.id; A.draw(); };
PF.acts['set-date'] = el => { keepNote(); A.s.date = el.dataset.d; A.s.due = null; A.draw(); };
PF.acts['set-due'] = el => { keepNote(); A.s.due = PF.addDays(A.s.date, +el.dataset.n); A.draw(); };
PF.acts['choose-party'] = () => { keepNote(); A.s.step = 'party'; A.draw(); };

PF.acts['add-save'] = async (el, _e, force = false) => {
  keepNote(); const s = A.s, T = TYPES[s.type], b = document.getElementById('add-save'); if (b) b.disabled = true;
  const err = m => { const x = document.getElementById('add-err'); if (x) x.textContent = m; if (b) b.disabled = false; };
  try {
    let undo = null, msg;
    if (T.settle) { await PF.post(`/api/parties/${s.party.id}/settle`, { amount_kobo: s.amount, account_id: s.account, date: s.date, note: s.note }); msg = `${fmt(s.amount)} ${s.type === 'got_paid' ? 'received from' : 'paid to'} ${s.party.name}`; }
    else if (T.needParty) {
      if (!s.party) return err('Choose who it is for.');
      const r = await PF.post('/api/invoices', { kind: s.type === 'owed_me' ? 'receivable' : 'payable', party_id: s.party.id, total_kobo: s.amount, issue_date: s.date, due_date: s.due || PF.addDays(s.date, 14), category_id: s.category || null, note: s.note, force });
      undo = () => PF.del('/api/invoices/' + r.id); msg = `${r.number} saved for ${s.party.name}`;
    } else if (T.transfer) { const r = await PF.post('/api/txns', { kind: 'transfer', amount_kobo: s.amount, account_id: s.account, to_account_id: s.to, date: s.date, note: s.note }); undo = PF.can('write') ? () => PF.del('/api/txns/' + r.id) : null; msg = `${fmt(s.amount)} moved`; }
    else { const body = { kind: T.kind, amount_kobo: s.amount, account_id: s.account, category_id: s.category || null, party_id: s.party?.id || null, date: s.date, note: s.note }; const r = await PF.offline.save(body); if (r.queued) { store.set('pf-acct-' + s.type, s.account); PF.closeSheet(); PF.toast(`✓ Saved on this phone. It will upload when you are back online.`); return; } undo = PF.can('write') ? () => PF.del('/api/txns/' + r.id) : null; msg = `${T.kind === 'in' ? 'Sale' : 'Cost'} of ${fmt(s.amount)} saved`; }
    store.set('pf-acct-' + s.type, s.account); if (s.category) store.set('pf-cat-' + s.type, s.category);
    PF.closeSheet(); PF.toast('✓ ' + msg, undo ? { undo } : {}); PF.render();
  } catch (e) {
    if (e.code === 'over_limit') {
      PF.setSheet(`<div class="head"><h2>Over their limit</h2><button class="x" data-act="close">×</button></div><div class="alert warn"><div class="ico">⚠️</div><div><b>${esc(e.message)}</b></div></div><button class="btn block" data-act="force-save" style="margin-bottom:10px">Continue anyway</button><button class="btn ghost block" data-act="add-back">Go back</button>`);
    } else err(e.message);
  }
};
PF.acts['force-save'] = () => PF.acts['add-save'](null, null, true);
})();

(() => {
const EM = ['🛍️', '💵', '🧰', '🎁', '🙏', '📦', '🚚', '⛽', '🍲', '🧴', '📣', '🔧', '👥', '🏠', '💡', '🧾'];
PF.acts['new-cat'] = () => {
  const s = PF.add.s; const kind = ({ sold: 'income', owed_me: 'income', spent: 'expense', i_owe: 'expense' })[s.type] || 'expense';
  const n = document.getElementById('note'); if (n) s.note = n.value;
  PF.setSheet(`<div class="head"><div style="display:flex;gap:8px;align-items:center"><button class="x" data-act="nc-back">‹</button><h2>New category</h2></div><button class="x" data-act="close">×</button></div>
    <label class="field"><span>${kind === 'income' ? 'What kind of money is it?' : 'What do you spend on?'}</span><input class="inp" id="nc-name" placeholder="${kind === 'income' ? 'e.g. Church donations' : 'e.g. Generator repairs'}" maxlength="60" autocomplete="off"></label>
    <div class="field"><span>Pick a picture (optional)</span><div class="chips" id="nc-em">${EM.map(e => `<button class="chip" data-act="nc-em" data-e="${e}">${e}</button>`).join('')}</div></div>
    <div class="err" id="nc-err"></div><button class="btn block" data-act="nc-create" data-kind="${kind}">Add and use it</button>`);
};
PF.acts['nc-back'] = () => PF.add.draw();
PF.acts['nc-em'] = el => { const on = el.classList.contains('on'); el.parentElement.querySelectorAll('.chip').forEach(c => c.classList.remove('on')); if (!on) el.classList.add('on'); };
PF.acts['nc-create'] = async el => {
  try { const r = await PF.post('/api/categories', { name: document.getElementById('nc-name').value, kind: el.dataset.kind, icon: document.querySelector('#nc-em .on')?.dataset.e || '' }); PF.state.meta = await PF.get('/api/meta'); PF.add.s.category = r.id; PF.add.draw(); }
  catch (e) { document.getElementById('nc-err').textContent = e.message; }
};
})();

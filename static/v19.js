/* v19: list import, customer statements, barcode scanning, receipt photos, branches, staff and payroll */
(() => {
const { esc, fmt } = PF;
const $ = id => document.getElementById(id);
const store = { get: k => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch { } } };
const head = (t, back) => `<div class="head"><h2>${esc(t)}</h2><button class="x" data-act="close" aria-label="Close">×</button></div>`;
const err = id => `<div class="err" id="${id}" role="alert"></div>`;
const naira = k => fmt(k);
const dshort = iso => new Date(iso + 'T00:00:00').toLocaleDateString('en-NG', { day: 'numeric', month: 'short', year: 'numeric' });
const waLink = (phone, text) => { let p = (phone || '').replace(/\D/g, ''); if (p.startsWith('0')) p = '234' + p.slice(1); return 'https://wa.me/' + p + '?text=' + encodeURIComponent(text); };
const toB64 = f => new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(',')[1] || ''); r.onerror = () => no(new Error('Could not read that file.')); r.readAsDataURL(f); });
const overlay = (bar, body) => {
  PF.closeSheet();
  document.getElementById('pack')?.remove();
  const d = document.createElement('div'); d.id = 'pack'; d.setAttribute('role', 'dialog'); d.setAttribute('aria-label', 'Printable page');
  d.innerHTML = `<div class="pk-bar"><button class="btn sm sec" data-act="pack-close">‹ Close</button><span>${bar}<button class="btn sm" data-act="pack-print">Print or save as PDF</button></span></div>${body}`;
  document.body.appendChild(d); document.body.classList.add('packing'); window.scrollTo(0, 0);
};

/* ---- the working branch rides along on new entries (the server ignores it for people tied to one branch) ---- */
PF.branch = +store.get('pf-branch') || 0;
const baseApi = PF.api;
PF.api = (method, url, body, extra) => {
  if (method === 'POST' && /^\/api\/(txns|invoices)$/.test(url) && body && typeof body === 'object' && body.branch_id === undefined && PF.branch) body.branch_id = PF.branch;
  return baseApi(method, url, body, extra);
};
PF.get = u => PF.api('GET', u); PF.post = (u, b) => PF.api('POST', u, b || {}); PF.put = (u, b) => PF.api('PUT', u, b || {}); PF.del = u => PF.api('DELETE', u);

/* ================= import lists ================= */
const KINDS = [['customers', 'Customers'], ['suppliers', 'Suppliers'], ['products', 'Products']];
PF.acts['import-lists'] = () => { PF._imp = { kind: 'customers', b64: '', filename: '', text: '', mapping: null, as_of: PF.state.meta.today }; drawImp(); };
const drawImp = () => {
  const s = PF._imp;
  PF.sheet(`${head('Import a list')}
  <p class="muted sm">Bring in your customers, suppliers or products from Excel, a CSV file or a pasted table. You check everything before it is saved.</p>
  <div class="chips" role="group" aria-label="What are you importing?">${KINDS.map(([k, l]) => `<button class="chip ${s.kind === k ? 'on' : ''}" data-act="imp-kind" data-k="${k}" aria-pressed="${s.kind === k}">${l}</button>`).join('')}</div>
  <p class="xs" style="margin:10px 0"><a href="/api/import/template/${s.kind}.csv" download>Download a ${s.kind} template</a> to fill in, or use your own columns.</p>
  <label class="field"><span>Excel or CSV file</span><input class="inp" id="imp-file" type="file" accept=".csv,.xlsx,.txt,text/csv"></label>
  <label class="field"><span>Or paste it here</span><textarea class="inp" id="imp-text" rows="3" placeholder="Name, Phone, Owes&#10;Ade Stores, 0803 111 2222, 45000" style="width:100%"></textarea></label>
  ${s.kind === 'products' ? '' : `<label class="field"><span>Balances are as at</span><input class="inp" id="imp-asof" type="date" value="${esc(s.as_of)}"></label>`}
  ${err('imp-err')}<button class="btn block" data-act="imp-check">Check my list</button>`);
  $('imp-file')?.addEventListener('change', async e => {
    const f = e.target.files[0]; if (!f) return;
    if (f.size > 3 * 1024 * 1024) { $('imp-err').textContent = 'That file is over 3 MB. Split it into smaller lists.'; e.target.value = ''; return; }
    try { s.b64 = await toB64(f); s.filename = f.name; s.text = ''; $('imp-text').value = ''; } catch (x) { $('imp-err').textContent = x.message; }
  });
};
PF.acts['imp-kind'] = el => { PF._imp.kind = el.dataset.k; PF._imp.mapping = null; PF._imp.b64 = ''; drawImp(); };
const impBody = () => { const s = PF._imp; return { kind: s.kind, filename: s.filename, content_b64: s.b64, text: s.text, mapping: s.mapping, as_of: s.as_of || undefined }; };
PF.acts['imp-check'] = async el => {
  const s = PF._imp; s.text = $('imp-text')?.value || s.text; if ($('imp-asof')) s.as_of = $('imp-asof').value;
  if (!s.b64 && s.text.trim().length < 3) return void ($('imp-err').textContent = 'Choose a file or paste your list first.');
  el.disabled = true;
  try { PF._impr = await PF.post('/api/import/sheet/preview', impBody()); drawImpPreview(); }
  catch (e) { const x = $('imp-err'); if (x) x.textContent = e.message; el.disabled = false; }
};
const drawImpPreview = () => {
  const s = PF._imp, r = PF._impr, c = r.counts;
  const map = `<div class="card"><h3 style="margin-bottom:8px">Match your columns</h3><p class="xs muted">${r.needs_mapping ? 'I could not tell which column is which. Choose them below.' : 'Change a match if I got one wrong.'}</p>
    ${r.fields.map(f => `<label class="field"><span>${esc(f.label)}${f.required ? ' *' : ''}</span><select class="inp imp-map" data-key="${f.key}"><option value="">Skip</option>${r.headers.map(h => `<option ${r.mapping[f.key] === h ? 'selected' : ''}>${esc(h)}</option>`).join('')}</select></label>`).join('')}
    <button class="btn ghost block" data-act="imp-remap">Apply these matches</button></div>`;
  PF.sheet(`${head('Check before importing')}
  <div class="grid2" style="margin-bottom:10px"><div class="stat"><small class="muted">Will be added</small><b>${c.new}</b></div><div class="stat ${c.error ? 'critc' : ''}"><small class="muted">Problems</small><b>${c.error}</b></div></div>
  ${c.duplicate ? `<p class="xs muted">${c.duplicate} already in PayFlow, so they will be skipped.</p>` : ''}
  ${r.owes_total_kobo ? `<p class="sm">Opening balances of <b class="num">${naira(r.owes_total_kobo)}</b> will be recorded as money owed as at ${esc(dshort(s.as_of))}. They are not counted as income.</p>` : ''}
  ${r.rows.length ? `<div class="card" style="padding:6px 12px">${r.rows.slice(0, 12).map(x => `<div class="kv"><span>${esc(Object.values(x.data)[0] || '(blank)')}${x.errors.length ? `<br><small class="out">${esc(x.errors.join('; '))}</small>` : ''}</span><b class="sm ${x.status === 'new' ? 'in' : x.status === 'error' ? 'out' : 'muted'}">${x.status === 'new' ? 'New' : x.status === 'error' ? 'Fix' : 'Skip'}</b></div>`).join('')}${r.truncated ? `<p class="xs muted" style="padding:8px 0">Showing the first ${Math.min(12, r.rows.length)} of ${c.total}.</p>` : ''}</div>` : ''}
  ${map}${err('imp-err')}
  <button class="btn block" data-act="imp-go" ${c.new ? '' : 'disabled'}>${c.new ? `Add ${c.new} ${esc(s.kind)}` : 'Nothing to add'}</button>
  <button class="btn line block" style="margin-top:8px" data-act="import-lists">Start again</button>`);
};
PF.acts['imp-remap'] = async () => {
  const m = {}; document.querySelectorAll('.imp-map').forEach(s => { m[s.dataset.key] = s.value || null; }); PF._imp.mapping = m;
  try { PF._impr = await PF.post('/api/import/sheet/preview', impBody()); drawImpPreview(); } catch (e) { $('imp-err').textContent = e.message; }
};
PF.acts['imp-go'] = async el => {
  el.disabled = true;
  try { const d = await PF.post('/api/import/sheet/commit', impBody()); PF.closeSheet(); PF.toast(`✓ Added ${d.added}${d.skipped ? ', skipped ' + d.skipped : ''}`); PF.render(); }
  catch (e) { $('imp-err').textContent = e.message; el.disabled = false; }
};

/* ================= customer and supplier statements ================= */
PF.acts.statement = async el => {
  const id = el?.dataset?.id || PF._stp, days = +(el?.dataset?.days || 90); PF._stp = id;
  const end = PF.state.meta.today, start = PF.addDays(end, -days);
  let s; try { s = await PF.get(`/api/parties/${id}/statement?start=${start}&end=${end}`); } catch (e) { return PF.toast(e.message, { bad: true }); }
  PF._stm = s; const cust = s.customer;
  const chips = [30, 90, 180].map(n => `<button class="btn sm sec" data-act="statement" data-id="${id}" data-days="${n}" ${n === days ? 'aria-current="true"' : ''}>${n} days</button>`).join('');
  overlay(`${chips}${s.party.phone || true ? '<button class="btn sm sec" data-act="st-wa">WhatsApp</button>' : ''}${PF._st?.mail ? '<button class="btn sm sec" data-act="st-mail">Email</button>' : ''}`,
  `<article class="pk st"><p class="wk-eyebrow">Statement of account · ${esc(dshort(s.start))} to ${esc(dshort(s.end))}</p><h1>${esc(s.party.name)}</h1><p class="xs">${esc(s.business)} · ${cust ? 'Customer' : 'Supplier'}</p>
  <div class="wk-grid wk-3"><div class="wk-cell"><span>Brought forward</span><b class="num">${naira(s.brought_forward_kobo)}</b></div><div class="wk-cell"><span>${cust ? 'Billed' : 'Bills'} / paid</span><b class="num">${naira(s.billed_kobo)} / ${naira(s.paid_kobo)}</b></div><div class="wk-cell wk-big"><span>${cust ? 'Owes you' : 'You owe'}</span><b class="num ${s.balance_kobo > 0 ? 'out' : 'in'}">${naira(s.balance_kobo)}</b></div></div>
  ${s.ageing.some(a => a.kobo) ? `<h3>How old is it</h3><div class="wk-grid wk-3">${s.ageing.map(a => `<div class="wk-cell"><span>${esc(a.label)}</span><b class="num">${naira(a.kobo)}</b></div>`).join('')}</div>` : ''}
  ${s.open_invoices.length ? `<h3>Still open</h3><table><thead><tr><th>Invoice</th><th>Due</th><th class="r">Late</th><th class="r">Amount</th></tr></thead><tbody>${s.open_invoices.map(i => `<tr><td>${esc(i.number)}</td><td>${esc(dshort(i.due_date))}</td><td class="r">${i.days_late ? i.days_late + ' days' : '–'}</td><td class="r">${naira(i.open_kobo)}</td></tr>`).join('')}</tbody></table>` : '<p class="wk-ok">✓ Nothing open.</p>'}
  <h3>Activity</h3>${s.lines.length ? `<table><thead><tr><th>Date</th><th>Details</th><th class="r">Billed</th><th class="r">Paid</th><th class="r">Balance</th></tr></thead><tbody>${s.lines.map(l => `<tr><td>${esc(dshort(l.date))}</td><td>${esc(l.type)}${l.ref ? ' ' + esc(l.ref) : ''}${l.note ? ' · ' + esc(l.note) : ''}</td><td class="r">${l.debit_kobo ? naira(l.debit_kobo) : ''}</td><td class="r">${l.credit_kobo ? naira(l.credit_kobo) : ''}</td><td class="r">${naira(l.balance_kobo)}</td></tr>`).join('')}</tbody></table>` : '<p class="xs">No activity in this period.</p>'}
  <p class="xs">Prepared by PayFlow on ${esc(dshort(s.generated))} from recorded entries.</p></article>`);
};
PF.acts['st-wa'] = () => { const s = PF._stm; window.open(waLink(s.party.phone, s.text), '_blank', 'noopener'); };
PF.acts['st-mail'] = () => PF.sheet(`${head('Email this statement')}<label class="field"><span>Send to</span><input class="inp" id="st-to" type="email" autocomplete="email"></label>${err('st-err')}<button class="btn block" data-act="st-send">Send</button>`);
PF.acts['st-send'] = async el => {
  el.disabled = true; const s = PF._stm;
  try { await PF.post(`/api/parties/${s.party.id}/statement/email`, { to: $('st-to').value.trim(), start: s.start, end: s.end }); PF.closeSheet(); PF.toast('✓ Sent'); }
  catch (e) { $('st-err').textContent = e.message; el.disabled = false; }
};

/* ================= barcode scanning ================= */
let stream = null, raf = 0;
const stopCam = () => { cancelAnimationFrame(raf); stream?.getTracks().forEach(t => t.stop()); stream = null; document.getElementById('bc')?.remove(); };
PF.scanBarcode = onCode => {
  stopCam();
  const d = document.createElement('div'); d.id = 'bc'; d.className = 'bc'; d.setAttribute('role', 'dialog'); d.setAttribute('aria-label', 'Scan a barcode');
  const cam = !!(window.BarcodeDetector && navigator.mediaDevices?.getUserMedia);
  d.innerHTML = `<div class="bc-in"><div class="head"><h2>Scan a barcode</h2><button class="x" data-act="bc-close" aria-label="Close">×</button></div>
    ${cam ? '<video id="bc-v" playsinline muted aria-label="Camera view"></video><p class="xs muted" id="bc-msg">Point the camera at the barcode.</p>' : '<p class="xs muted">This phone cannot scan with the camera here. Type the number under the barcode, or use a USB scanner.</p>'}
    <label class="field"><span>Barcode number</span><input class="inp" id="bc-in" inputmode="numeric" autocomplete="off" placeholder="Scan or type, then press Enter"></label><button class="btn block" id="bc-go">Use this number</button></div>`;
  document.body.appendChild(d);
  const done = code => { code = String(code || '').replace(/[^0-9A-Za-z-]/g, ''); if (!code) return; stopCam(); onCode(code); };
  PF._bcClose = stopCam;
  $('bc-go').onclick = () => done($('bc-in').value);
  $('bc-in').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); done(e.target.value); } });
  $('bc-in').focus();
  if (!cam) return;
  navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' }, audio: false }).then(s => {
    if (!$('bc-v')) return s.getTracks().forEach(t => t.stop());
    stream = s; const v = $('bc-v'); v.srcObject = s; v.play();
    const det = new BarcodeDetector({ formats: ['ean_13', 'ean_8', 'upc_a', 'upc_e', 'code_128', 'code_39', 'qr_code'] });
    const tick = async () => { if (!stream) return; try { const f = await det.detect(v); if (f.length) return done(f[0].rawValue); } catch { } raf = requestAnimationFrame(tick); };
    raf = requestAnimationFrame(tick);
  }).catch(() => { const m = $('bc-msg'); if (m) m.textContent = 'The camera is not allowed. Type the number instead.'; });
};
PF.acts['bc-close'] = stopCam;
const sellByCode = code => PF.get('/api/stock/barcode/' + encodeURIComponent(code)).then(it => PF.acts['prod-open']({ dataset: { id: it.id } })).catch(e => PF.toast(e.message, { bad: true }));
PF.acts['bc-sell'] = () => PF.scanBarcode(sellByCode);
const tillStock = PF.acts['till-stock'];
if (tillStock) PF.acts['till-stock'] = async function (...a) { const r = await tillStock.apply(this, a); $('ts-q')?.insertAdjacentHTML('beforebegin', '<button class="btn ghost block" style="margin-bottom:10px" data-act="bc-sell">📷 Scan a barcode</button>'); return r; };
PF.acts['bc-field'] = () => PF.scanBarcode(c => { PF._pe = PF._pe || {}; PF._pe.barcode = c; const f = $('pe-bar'); if (f) f.value = c; });

/* ================= receipt photo ================= */
PF.acts['scan-receipt'] = () => {
  PF.sheet(`${head('Scan a receipt')}
  <p class="muted sm">Take a clear photo of a supplier receipt. PayFlow reads it and shows you a draft. Nothing is saved until you tap Save, and the photo is not kept.</p>
  <label class="field"><span>Photo of the receipt</span><input class="inp" id="rc-file" type="file" accept="image/*" capture="environment"></label>
  <div id="rc-out" aria-live="polite"></div>`);
  $('rc-file').addEventListener('change', async e => {
  const f = e.target.files[0]; if (!f) return; const out = $('rc-out'); out.innerHTML = '<p class="muted sm">Reading the receipt…</p>';
  try {
    const img = await new Promise((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = () => no(new Error('That is not a picture PayFlow can open.')); i.src = URL.createObjectURL(f); });
    const sc = Math.min(1, 1280 / Math.max(img.width, img.height)), c = document.createElement('canvas'); c.width = Math.round(img.width * sc); c.height = Math.round(img.height * sc);
    c.getContext('2d').drawImage(img, 0, 0, c.width, c.height); URL.revokeObjectURL(img.src);
    const b64 = c.toDataURL('image/jpeg', 0.82).split(',')[1];
    PF._rc = await PF.post('/api/receipts/scan', { image_b64: b64, mime: 'image/jpeg' }); drawReceipt();
  } catch (x) { out.innerHTML = `<div class="err" role="alert">${esc(x.message)}</div>`; }
});
};
const drawReceipt = () => {
  const r = PF._rc, m = PF.state.meta, cats = m.categories.filter(c => c.active && c.kind === 'expense'), accts = m.accounts.filter(a => a.active);
  $('rc-out').innerHTML = `${r.warnings.map(w => `<div class="alert warn" role="status" style="margin-bottom:8px">⚠ ${esc(w)}</div>`).join('')}
  ${r.vendor ? `<p class="sm"><b>${esc(r.vendor)}</b></p>` : ''}
  ${r.items.length ? `<div class="card" style="padding:6px 12px">${r.items.map(i => `<div class="kv"><span>${esc(i.name)}</span><b class="num sm">${naira(i.amount_kobo)}</b></div>`).join('')}</div>` : ''}
  <div class="grid2"><label class="field"><span>Total (₦)</span><input class="inp" id="rc-amt" inputmode="decimal" value="${r.amount_kobo / 100}"></label><label class="field"><span>Date</span><input class="inp" id="rc-date" type="date" value="${esc(r.date)}"></label></div>
  <label class="field"><span>Category</span><select class="inp" id="rc-cat">${cats.map(c => `<option value="${c.id}" ${c.id === r.category_id ? 'selected' : ''}>${esc(c.name)}</option>`).join('')}</select></label>
  <label class="field"><span>Paid from</span><select class="inp" id="rc-acct">${accts.map(a => `<option value="${a.id}" ${a.id === r.account_id ? 'selected' : ''}>${esc(a.name)}</option>`).join('')}</select></label>
  <label class="field"><span>Note</span><input class="inp" id="rc-note" maxlength="200" value="${esc(r.vendor || '')}"></label>${err('rc-err')}
  <button class="btn block" data-act="rc-save">Save this cost</button>`;
};
PF.acts['rc-save'] = async el => {
  el.disabled = true;
  try { await PF.post('/api/txns', { kind: 'out', amount_kobo: PF.kobo($('rc-amt').value), account_id: +$('rc-acct').value, category_id: +$('rc-cat').value, date: $('rc-date').value, note: $('rc-note').value }); PF.closeSheet(); PF.toast('✓ Cost saved'); PF.render(); }
  catch (e) { $('rc-err').textContent = e.message; el.disabled = false; }
};

/* ================= branches ================= */
PF.acts.branches = async () => {
  let b, us = [];
  try { b = await PF.get('/api/branches'); if (PF.can('users')) us = await PF.get('/api/users'); } catch (e) { return PF.toast(e.message, { bad: true }); }
  const act = b.items.filter(x => x.active);
  PF.sheet(`${head('Branches')}
  <p class="muted sm">Run more than one shop or farm site from one set of books. Each entry can be tagged to a branch, and Reports shows them side by side.</p>
  ${act.length ? `<label class="field"><span>I am recording for</span><select class="inp" id="br-work"><option value="0">No branch</option>${act.map(x => `<option value="${x.id}" ${PF.branch === x.id ? 'selected' : ''}>${esc(x.name)}</option>`).join('')}</select></label>` : ''}
  <div class="card">${b.items.map(x => `<div class="kv"><span>${esc(x.name)}${x.active ? '' : ' <small class="muted">(closed)</small>'}<br><small class="muted">${x.people} ${x.people === 1 ? 'person' : 'people'}</small></span>${PF.can('users') && x.active ? `<button class="link" data-act="br-close" data-id="${x.id}">Close</button>` : ''}</div>`).join('') || '<p class="muted sm">No branches yet.</p>'}</div>
  ${PF.can('users') ? `<div class="card"><h3 style="margin-bottom:8px">Add a branch</h3><label class="field"><span>Name</span><input class="inp" id="br-name" maxlength="60" placeholder="e.g. Ikeja shop"></label><button class="btn ghost block" data-act="br-add">Add</button>
  ${act.length ? `<h3 style="margin:14px 0 8px">Who works where</h3>${us.map(u => `<label class="field"><span>${esc(u.name)}</span><select class="inp br-user" data-id="${u.id}"><option value="">Any branch</option>${act.map(x => `<option value="${x.id}" ${u.branch_id === x.id ? 'selected' : ''}>${esc(x.name)}</option>`).join('')}</select></label>`).join('')}<button class="btn ghost block" data-act="br-people">Save who works where</button>` : ''}</div>` : ''}
  ${err('br-err')}`);
  $('br-work')?.addEventListener('change', e => { PF.branch = +e.target.value || 0; store.set('pf-branch', PF.branch); PF.toast(PF.branch ? 'New entries go to ' + act.find(x => x.id === PF.branch).name : 'New entries have no branch'); });
};
PF.acts['br-add'] = async () => { try { await PF.post('/api/branches', { name: $('br-name').value }); PF.acts.branches(); } catch (e) { $('br-err').textContent = e.message; } };
PF.acts['br-close'] = async el => { try { await PF.del('/api/branches/' + el.dataset.id); if (PF.branch === +el.dataset.id) { PF.branch = 0; store.set('pf-branch', 0); } PF.acts.branches(); } catch (e) { $('br-err').textContent = e.message; } };
PF.acts['br-people'] = async () => {
  try { for (const s of document.querySelectorAll('.br-user')) await PF.put(`/api/users/${s.dataset.id}/branch`, { branch_id: s.value ? +s.value : null }); PF.toast('Saved'); PF.acts.branches(); } catch (e) { $('br-err').textContent = e.message; }
};
PF.acts['by-branch'] = async () => {
  let r; try { r = await PF.get('/api/reports/branches?month=' + PF.state.meta.today.slice(0, 7)); } catch (e) { return PF.toast(e.message, { bad: true }); }
  PF.sheet(`${head('By branch · this month')}${r.branches.length ? `<div class="card" style="padding:6px 12px">${r.branches.map(x => `<div class="kv"><span>${esc(x.name)}<br><small class="muted">In ${naira(x.income_kobo)} · Out ${naira(x.cost_kobo)}</small></span><b class="num ${x.profit_kobo < 0 ? 'out' : 'in'}">${naira(x.profit_kobo)}</b></div>`).join('')}<div class="kv"><span><b>Whole business</b></span><b class="num">${naira(r.total.profit_kobo)}</b></div></div>` : '<p class="muted sm">Add a branch first, then tag entries to it.</p>'}<p class="xs muted">Profit is money in less money out, so it adds up to the whole business.</p>`);
};

/* ================= staff and payroll (owner only) ================= */
const monthLabel = m => new Date(m + '-01T00:00:00').toLocaleDateString('en-NG', { month: 'long', year: 'numeric' });
PF.acts.payroll = async () => {
  let d; try { d = await PF.get('/api/staff'); } catch (e) { return PF.toast(e.message, { bad: true }); }
  PF.sheet(`${head('Staff and payroll')}
  <div class="grid2" style="margin-bottom:10px"><div class="stat"><small class="muted">Monthly salaries</small><b>${naira(d.monthly_total_kobo)}</b></div><div class="stat ${d.advances_kobo ? 'warnc' : ''}"><small class="muted">Advances out</small><b>${naira(d.advances_kobo)}</b></div></div>
  <div class="card" style="padding:6px 12px">${d.items.map(s => `<button class="row" style="grid-template-columns:minmax(0,1fr) auto;width:100%;text-align:left;background:none;border:0" data-act="pay-person" data-id="${s.id}"><div><div class="t">${esc(s.name)}</div><div class="s">${esc(s.title || 'Staff')}${s.advance_kobo ? ' · advance ' + naira(s.advance_kobo) : ''}</div></div><div class="a num">${naira(s.salary_kobo)}</div></button>`).join('') || '<p class="muted sm" style="padding:10px 0">No staff yet.</p>'}</div>
  <button class="btn block" data-act="pay-run" ${d.items.length ? '' : 'disabled'}>Run payroll</button>
  <div class="card" style="margin-top:12px"><h3 style="margin-bottom:8px">Add a person</h3>
  <label class="field"><span>Name</span><input class="inp" id="sf-name" maxlength="80"></label>
  <div class="grid2"><label class="field"><span>Role</span><input class="inp" id="sf-title" maxlength="60" placeholder="e.g. Cashier"></label><label class="field"><span>Monthly pay (₦)</span><input class="inp" id="sf-sal" inputmode="decimal"></label></div>
  <label class="field"><span>WhatsApp number (optional)</span><input class="inp" id="sf-phone" inputmode="tel"></label>${err('sf-err')}<button class="btn ghost block" data-act="sf-add">Add person</button></div>`);
};
PF.acts['sf-add'] = async () => { try { await PF.post('/api/staff', { name: $('sf-name').value, title: $('sf-title').value, phone: $('sf-phone').value, salary_kobo: PF.kobo($('sf-sal').value || 0) }); PF.acts.payroll(); } catch (e) { $('sf-err').textContent = e.message; } };
PF.acts['pay-person'] = async el => {
  let h; try { h = await PF.get(`/api/staff/${el.dataset.id}/history`); } catch (e) { return PF.toast(e.message, { bad: true }); }
  PF._sid = h.staff.id; const accts = PF.state.meta.accounts.filter(a => a.active), s = h.staff;
  PF.sheet(`${head(s.name)}<p class="muted sm">${esc(s.title || 'Staff')} · ${naira(s.salary_kobo)} a month${h.advance_kobo ? ` · <b>${naira(h.advance_kobo)}</b> advance not yet deducted` : ''}</p>
  <div class="card"><h3 style="margin-bottom:8px">Give an advance</h3><div class="grid2"><label class="field"><span>Amount (₦)</span><input class="inp" id="ad-amt" inputmode="decimal"></label><label class="field"><span>Paid from</span><select class="inp" id="ad-acct">${accts.map(a => `<option value="${a.id}">${esc(a.name)}</option>`).join('')}</select></label></div>${err('ad-err')}<button class="btn ghost block" data-act="ad-give">Record advance</button><p class="xs muted">It is recorded as a salary cost when the cash goes out. Payroll then deducts it.</p></div>
  ${h.advances.length ? `<div class="card"><h3 style="margin-bottom:6px">Advances</h3>${h.advances.map(a => `<div class="kv"><span>${esc(dshort(a.date))}${a.note ? ' · ' + esc(a.note) : ''}</span><span><b class="num">${naira(a.amount_kobo)}</b> <button class="link" data-act="ad-void" data-id="${a.id}">Undo</button></span></div>`).join('')}</div>` : ''}
  ${h.payments.length ? `<div class="card"><h3 style="margin-bottom:6px">Pay history</h3>${h.payments.map(p => `<div class="kv"><span>${esc(p.label)}</span><span><b class="num">${naira(p.net_kobo)}</b> <button class="link" data-act="payslip" data-id="${p.id}">Payslip</button> <button class="link" data-act="pay-undo" data-id="${p.id}">Undo</button></span></div>`).join('')}</div>` : ''}
  <button class="btn line block" data-act="pay-off" data-id="${s.id}">Remove from payroll</button>${err('pp-err')}<button class="link" data-act="payroll" style="margin-top:8px">‹ Back</button>`);
};
PF.acts['ad-give'] = async () => { try { await PF.post(`/api/staff/${PF._sid}/advance`, { amount_kobo: PF.kobo($('ad-amt').value || 0), account_id: +$('ad-acct').value }); PF.toast('✓ Advance recorded'); PF.acts['pay-person']({ dataset: { id: PF._sid } }); } catch (e) { $('ad-err').textContent = e.message; } };
PF.acts['ad-void'] = async el => { try { await PF.del('/api/staff/advances/' + el.dataset.id); PF.acts['pay-person']({ dataset: { id: PF._sid } }); } catch (e) { $('pp-err').textContent = e.message; } };
PF.acts['pay-undo'] = async el => { try { await PF.del('/api/payroll/payments/' + el.dataset.id); PF.toast('Payment undone'); PF.acts['pay-person']({ dataset: { id: PF._sid } }); } catch (e) { $('pp-err').textContent = e.message; } };
PF.acts['pay-off'] = async el => { try { await PF.del('/api/staff/' + el.dataset.id); PF.acts.payroll(); } catch (e) { $('pp-err').textContent = e.message; } };
PF.acts['pay-run'] = async el => {
  const month = el?.dataset?.m || PF.state.meta.today.slice(0, 7); let p;
  try { p = await PF.get('/api/payroll/preview?month=' + month); } catch (e) { return PF.toast(e.message, { bad: true }); }
  PF._pr = p; const accts = PF.state.meta.accounts.filter(a => a.active), prev = PF.addDays(month + '-01', -1).slice(0, 7);
  PF.sheet(`${head('Run payroll · ' + monthLabel(month))}
  <div class="chips" role="group" aria-label="Month"><button class="chip" data-act="pay-run" data-m="${prev}">‹ ${esc(monthLabel(prev))}</button><button class="chip on" aria-pressed="true">${esc(monthLabel(month))}</button></div>
  <div class="card" style="padding:6px 12px;margin-top:10px">${p.rows.map(r => `<div class="kv" style="align-items:flex-start"><span>${esc(r.name)}<br><small class="muted">Pay ${naira(r.salary_kobo)}${r.advance_kobo ? ' · advance ' + naira(r.advance_kobo) : ''}</small></span>${r.paid ? '<b class="sm in">Paid</b>' : r.no_salary ? '<b class="sm muted">No pay set</b>' : `<label class="sr-lbl" style="text-align:right"><small class="muted">Deduct (₦)</small><input class="inp pr-ded" style="width:96px;padding:8px" data-id="${r.staff_id}" data-max="${r.advance_kobo}" inputmode="decimal" value="${r.deduct_kobo / 100}" aria-label="Deduct from ${esc(r.name)}"></label>`}</div>`).join('')}</div>
  <label class="field"><span>Paid from</span><select class="inp" id="pr-acct">${accts.map(a => `<option value="${a.id}">${esc(a.name)}</option>`).join('')}</select></label>
  <p class="sm">Total to pay out: <b class="num">${naira(p.net_total_kobo)}</b></p>${err('pr-err')}
  <button class="btn block" data-act="pay-go" data-m="${month}" ${p.rows.some(r => !r.paid && !r.no_salary) ? '' : 'disabled'}>Pay everyone shown</button>`);
};
PF.acts['pay-go'] = async el => {
  const lines = [...document.querySelectorAll('.pr-ded')].map(i => ({ staff_id: +i.dataset.id, deduct_kobo: PF.kobo(i.value || 0) }));
  const owed = PF._pr.rows.filter(r => !r.paid && !r.no_salary && !lines.some(l => l.staff_id === r.staff_id)).map(r => ({ staff_id: r.staff_id, deduct_kobo: 0 }));
  el.disabled = true;
  try { const d = await PF.post('/api/payroll/run', { month: el.dataset.m, account_id: +$('pr-acct').value, lines: [...lines, ...owed] }); PF.toast('✓ Payroll recorded'); PF.render(); PF.acts.payroll(); return d; }
  catch (e) { $('pr-err').textContent = e.message; el.disabled = false; }
};
PF.acts.payslip = async el => {
  let s; try { s = await PF.get(`/api/payroll/payments/${el.dataset.id}/payslip`); } catch (e) { return PF.toast(e.message, { bad: true }); }
  PF._slip = s;
  overlay(s.phone ? '<button class="btn sm sec" data-act="slip-wa">WhatsApp</button>' : '',
  `<article class="pk st"><p class="wk-eyebrow">Payslip · ${esc(s.label)}</p><h1>${esc(s.name)}</h1><p class="xs">${esc(s.business)}${s.title ? ' · ' + esc(s.title) : ''}</p>
  <table><tbody><tr><td>Pay for the month</td><td class="r">${naira(s.gross_kobo)}</td></tr>${s.deducted_kobo ? `<tr><td>Advance deducted</td><td class="r">−${naira(s.deducted_kobo)}</td></tr>` : ''}<tr><td><b>Paid to you</b></td><td class="r"><b>${naira(s.net_kobo)}</b></td></tr></tbody></table>
  ${s.advance_left_kobo ? `<p class="xs">Advance still to be deducted: ${naira(s.advance_left_kobo)}</p>` : ''}<p class="xs">Paid on ${esc(dshort(s.date))}. Prepared by PayFlow.</p></article>`);
};
PF.acts['practice-guide'] = () => PF.sheet(`${head('Practice guide')}
  <p class="muted sm">This is a practice business with made-up data. Your real books are not here. The full guide is TESTING.md, and sample files are in the <b>demo-files</b> folder.</p>
  <div class="card"><ol class="sm" style="padding-left:18px;display:grid;gap:8px">
  <li><b>Import:</b> Settings, Import, pick <i>1-customers-to-import.csv</i>.</li>
  <li><b>Statement:</b> People, <i>Aunty Nkechi Stores</i>, Statement of account.</li>
  <li><b>Chase:</b> open the Assistant and approve a reminder.</li>
  <li><b>Bank check:</b> import <i>4-bank-statement.csv</i> on the Bank account.</li>
  <li><b>Barcode:</b> Sell from stock, Scan, type <code>6001234500011</code>.</li>
  <li><b>Payroll:</b> Settings, Staff and payroll, run this month.</li>
  <li><b>Branches:</b> sign in as <i>cashier2</i> and make a sale.</li>
  <li><b>Payment link:</b> open an invoice, Print / send, Payment link (pretend payment page).</li></ol></div>
  <button class="btn block" data-act="import-lists">Try the import</button>`);
PF.acts['slip-wa'] = () => window.open(waLink(PF._slip.phone, PF._slip.text), '_blank', 'noopener');

/* ---- entry points: Settings, party page, stock form, palette ---- */
const addSettings = () => {
  const anchor = document.querySelector('[data-act="logout"]'); if (!anchor || document.getElementById('v19-set')) return;
  const b = (act, label) => `<button class="btn ghost block" style="margin-bottom:10px" data-act="${act}">${label}</button>`;
  const h = [PF.can('write') ? b('import-lists', '📥 Import customers, suppliers or products') : '', PF.can('write') ? b('scan-receipt', '🧾 Scan a receipt') : '', PF.can('read') || PF.can('till') ? b('branches', '🏬 Branches') : '', PF.can('users') ? b('payroll', '👷 Staff and payroll') : '',
    PF._st?.demo ? b('practice-guide', '🧪 Practice guide') : '', PF._st?.multi ? '<p class="fine" style="margin-bottom:10px"><a href="/terms" target="_blank" rel="noopener">Terms</a> · <a href="/privacy" target="_blank" rel="noopener">Privacy</a></p>' : ''].join('');
  anchor.insertAdjacentHTML('beforebegin', `<div id="v19-set">${h}</div>`);
};
const baseSettings = PF.acts.settings;
PF.acts.settings = async function (...a) { const r = await baseSettings.apply(this, a); try { addSettings(); } catch { } return r; };
})();

/* Products and stock */
(() => {
const { esc, fmt, compact } = PF;
const accts = () => PF.state.meta.accounts.filter(a => a.active);
const opt = (list, sel) => list.map(c => `<option value="${c.id}" ${String(sel) === String(c.id) ? 'selected' : ''}>${esc(c.name)}</option>`).join('');
const lastAcct = () => { try { return +localStorage.getItem('pf-acct-sold') || (accts()[0] || {}).id; } catch { return (accts()[0] || {}).id; } };
const tag = p => p.status === 'out' ? '<span class="tag t-critical">Out of stock</span>' : p.status === 'low' ? '<span class="tag t-warn">Running low</span>' : '';
PF.routes.products = async () => {
  const d = await PF.get('/api/products'), S = d.summary, full = PF.can('read'); PF._prods = Object.fromEntries(d.items.map(p => [p.id, p]));
  return `<div style="padding:16px 0 4px"><button class="link" data-act="back">‹ Back</button></div><div class="page-title-row"><div class="page-title">Stock</div>${PF.can('write') ? '<button class="btn sm" data-act="prod-edit">＋ Product</button>' : ''}</div>
  ${full && d.items.length ? `<div class="cells" style="grid-template-columns:repeat(3,1fr);margin:0 0 14px"><div class="cell"><span class="lbl">Stock value</span><b class="mono">${compact(S.stock_value_kobo)}</b></div><div class="cell"><span class="lbl">Profit · 30 days</span><b class="mono in">${compact(S.profit_30d_kobo)}</b></div><div class="cell"><span class="lbl">Need attention</span><b class="mono ${S.low + S.out ? 'out' : ''}">${S.low + S.out}</b></div></div>` : ''}
  ${d.items.length ? `<div class="card" style="padding:4px 14px">${d.items.map(p => `<button class="row" data-act="prod-open" data-id="${p.id}" style="grid-template-columns:minmax(0,1fr) auto"><div style="min-width:0"><div class="t">${esc(p.name)}</div><div class="s">${fmt(p.price_kobo)} each${full && p.margin_pct !== null ? ` · ${p.margin_pct}% margin` : ''} ${tag(p)}</div></div><div class="a num ${p.status !== 'ok' ? 'warn' : ''}">${p.qty}<span class="xs muted"> ${esc(p.unit)}</span></div></button>`).join('')}</div>`
    : PF.empty('📦', 'No products yet', PF.can('write') ? 'Add what you sell. PayFlow then tracks stock, warns you when it runs low and shows profit per item.' : 'Ask the owner to add products.')}`;
};
PF.acts['prod-open'] = el => {
  const p = PF._prods[el.dataset.id]; PF._pr = p; const full = PF.can('read');
  PF.sheet(`<div class="head"><h2>${esc(p.name)}</h2><button class="x" data-act="close" aria-label="Close">×</button></div>
    <div class="card" style="text-align:center"><div class="big-n num">${p.qty} <span class="muted sm">${esc(p.unit)} in stock</span></div>${tag(p)}${full ? `<p class="muted sm" style="margin-top:6px">Cost ${fmt(p.cost_kobo)} · Price ${fmt(p.price_kobo)}${p.sold_30d ? ` · sold ${p.sold_30d} in 30 days, profit ${fmt(p.profit_30d_kobo)}` : ''}</p>` : ''}</div>
    <div class="card"><h3 style="margin-bottom:8px">Sell</h3><div style="display:grid;grid-template-columns:96px 1fr;gap:8px"><input class="inp" id="pr-qty" inputmode="numeric" value="1" aria-label="Quantity"><select class="inp" id="pr-acct" aria-label="Paid into">${opt(accts(), lastAcct())}</select></div>
      <div class="xs muted" id="pr-tot" style="margin:8px 0"></div><div class="err" id="pr-err"></div><button class="btn block" data-act="prod-sell" ${p.qty <= 0 || !p.price_kobo ? 'disabled' : ''}>Record sale</button></div>
    ${PF.can('write') ? `<div class="grid2"><button class="btn ghost" data-act="prod-restock">＋ Restock</button><button class="btn ghost" data-act="prod-adjust">Count / adjust</button></div><button class="btn ghost block" style="margin-top:10px" data-act="prod-edit" data-id="${p.id}">✎ Edit product</button>` : ''}`);
  const upd = () => { const q = parseInt(document.getElementById('pr-qty')?.value) || 0; const t = document.getElementById('pr-tot'); if (t) t.textContent = q > 0 ? `${q} × ${fmt(p.price_kobo)} = ${fmt(q * p.price_kobo)}` : ''; };
  document.getElementById('pr-qty')?.addEventListener('input', upd); upd();
};
PF.acts['till-stock'] = async () => {
  const d = await PF.get('/api/products'); PF._prods = Object.fromEntries(d.items.map(p => [p.id, p]));
  const items = d.items.filter(p => p.price_kobo > 0);
  PF.sheet(`<div class="head"><h2>Sell from stock</h2><button class="x" data-act="close" aria-label="Close">×</button></div>
    ${items.length ? `<input class="inp" id="ts-q" placeholder="Search products" aria-label="Search products" style="margin-bottom:10px"><div class="ts-grid" id="ts-grid">${items.map(p => `<button class="ts-tile" data-act="prod-open" data-id="${p.id}" data-name="${esc(p.name.toLowerCase())}" ${p.qty <= 0 ? 'aria-disabled="true"' : ''}><b>${esc(p.name)}</b><span class="num">${fmt(p.price_kobo)}</span><small class="${p.status !== 'ok' ? 'warn' : ''}">${p.qty <= 0 ? 'Out of stock' : p.qty + ' ' + esc(p.unit)}</small></button>`).join('')}</div>`
    : PF.empty('📦', 'No products to sell yet', 'Ask the owner to add products in Stock.')}`);
  document.getElementById('ts-q')?.addEventListener('input', e => { const q = e.target.value.trim().toLowerCase(); document.querySelectorAll('#ts-grid .ts-tile').forEach(b => { b.style.display = !q || b.dataset.name.includes(q) ? '' : 'none'; }); });
};
PF.acts['prod-sell'] = async el => {
  const p = PF._pr, err = document.getElementById('pr-err'); el.disabled = true;
  try { const r = await PF.post(`/api/products/${p.id}/sell`, { qty: parseInt(document.getElementById('pr-qty').value) || 0, account_id: +document.getElementById('pr-acct').value }); PF.closeSheet(); PF.toast(`✓ Sold for ${fmt(r.total_kobo)}. ${r.left} left`); PF.render(); }
  catch (e) { err.textContent = e.message; el.disabled = false; }
};
PF.acts['prod-edit'] = el => {
  const p = el?.dataset?.id ? PF._prods[el.dataset.id] : {}; PF._pe = p;
  PF.sheet(`<div class="head"><h2>${p.id ? 'Edit product' : 'New product'}</h2><button class="x" data-act="close" aria-label="Close">×</button></div>
    <label class="field"><span>Name</span><input class="inp" id="pe-name" value="${esc(p.name || '')}" placeholder="e.g. Indomie carton" maxlength="80"></label>
    <div class="grid2"><label class="field"><span>Cost each (₦)</span><input class="inp" id="pe-cost" inputmode="decimal" value="${p.cost_kobo ? p.cost_kobo / 100 : ''}" placeholder="what you pay"></label><label class="field"><span>Price each (₦)</span><input class="inp" id="pe-price" inputmode="decimal" value="${p.price_kobo ? p.price_kobo / 100 : ''}" placeholder="what you charge"></label></div>
    <div class="grid2"><label class="field"><span>Counted in</span><input class="inp" id="pe-unit" value="${esc(p.unit || 'pcs')}" maxlength="16" placeholder="pcs, bag, kg"></label><label class="field"><span>Warn me at</span><input class="inp" id="pe-low" inputmode="numeric" value="${p.reorder_level || ''}" placeholder="e.g. 5 left"></label></div>
    <label class="field"><span>Barcode (optional)</span><span style="display:flex;gap:8px"><input class="inp" id="pe-bar" value="${esc(p.barcode || '')}" maxlength="40" inputmode="numeric" placeholder="scan or type" style="flex:1"><button type="button" class="btn ghost sm" data-act="bc-field">📷 Scan</button></span></label>
    ${p.id ? '' : '<label class="field"><span>How many do you have now?</span><input class="inp" id="pe-open" inputmode="numeric" placeholder="0"></label>'}
    <div class="err" id="pe-err"></div><button class="btn block" data-act="prod-save">Save</button>${p.id ? '<button class="btn danger block" style="margin-top:10px" data-act="prod-del">Remove product</button>' : ''}`);
};
PF.acts['prod-save'] = async () => {
  const v = id => document.getElementById(id)?.value, p = PF._pe;
  const body = { name: v('pe-name'), unit: v('pe-unit'), cost_kobo: PF.kobo(v('pe-cost') || 0), price_kobo: PF.kobo(v('pe-price') || 0), reorder_level: parseInt(v('pe-low')) || 0, opening_qty: parseInt(v('pe-open')) || 0, barcode: (v('pe-bar') || '').trim() || null };
  try { if (p.id) await PF.put('/api/products/' + p.id, body); else await PF.post('/api/products', body); PF.closeSheet(); PF.toast('Saved'); PF.render(); } catch (e) { document.getElementById('pe-err').textContent = e.message; }
};
PF.acts['prod-del'] = async () => { try { await PF.del('/api/products/' + PF._pe.id); PF.closeSheet(); PF.toast('Removed. Past sales stay in your books.'); PF.render(); } catch (e) { PF.toast(e.message, { bad: true }); } };
PF.acts['prod-restock'] = () => {
  const p = PF._pr;
  PF.sheet(`<div class="head"><h2>Restock ${esc(p.name)}</h2><button class="x" data-act="close" aria-label="Close">×</button></div>
    <div class="grid2"><label class="field"><span>How many arrived</span><input class="inp" id="rs-qty" inputmode="numeric" placeholder="e.g. 20"></label><label class="field"><span>Cost each (₦)</span><input class="inp" id="rs-cost" inputmode="decimal" value="${p.cost_kobo ? p.cost_kobo / 100 : ''}"></label></div>
    <label class="field"><span>Paid from</span><select class="inp" id="rs-acct"><option value="">Not paid yet / do not record</option>${opt(accts(), '')}</select></label>
    <p class="fine">Choose an account and PayFlow also records the cost under Stock and goods.</p><div class="err" id="rs-err"></div><button class="btn block" data-act="prod-restock-go">Add to stock</button>`);
};
PF.acts['prod-restock-go'] = async () => {
  const v = id => document.getElementById(id)?.value, p = PF._pr;
  try { await PF.post(`/api/products/${p.id}/restock`, { qty: parseInt(v('rs-qty')) || 0, unit_cost_kobo: v('rs-cost') ? PF.kobo(v('rs-cost')) : null, account_id: v('rs-acct') ? +v('rs-acct') : null }); PF.closeSheet(); PF.toast('Stock added'); PF.render(); } catch (e) { document.getElementById('rs-err').textContent = e.message; }
};
PF.acts['prod-adjust'] = () => {
  const p = PF._pr;
  PF.sheet(`<div class="head"><h2>Count ${esc(p.name)}</h2><button class="x" data-act="close" aria-label="Close">×</button></div>
    <p class="muted sm" style="margin-bottom:10px">PayFlow thinks you have ${p.qty} ${esc(p.unit)}. Enter what you really counted.</p>
    <label class="field"><span>Counted</span><input class="inp" id="ad-n" inputmode="numeric" value="${p.qty}"></label><label class="field"><span>Reason (optional)</span><input class="inp" id="ad-note" maxlength="120" placeholder="e.g. damaged, stock count"></label>
    <div class="err" id="ad-err"></div><button class="btn block" data-act="prod-adjust-go">Update stock</button>`);
};
PF.acts['prod-adjust-go'] = async () => {
  const p = PF._pr, n = parseInt(document.getElementById('ad-n').value); if (isNaN(n) || n < 0) return (document.getElementById('ad-err').textContent = 'Enter the number you counted.');
  const delta = n - p.qty; if (!delta) return PF.closeSheet();
  try { await PF.post(`/api/products/${p.id}/adjust`, { delta, note: document.getElementById('ad-note').value }); PF.closeSheet(); PF.toast('Stock updated'); PF.render(); } catch (e) { document.getElementById('ad-err').textContent = e.message; }
};
})();

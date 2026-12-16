/* Connections: email, online payments (Paystack), WhatsApp capture, live bank feed (Mono) */
(() => {
const { esc } = PF;
const pill = (on, yes, no) => `<span class="pill ${on ? 'good' : ''}">${on ? '✓ ' + yes : no}</span>`;
const accts = () => PF.state.meta.accounts.filter(a => a.active);
const opt = (sel) => accts().map(a => `<option value="${a.id}" ${String(sel) === String(a.id) ? 'selected' : ''}>${esc(a.name)}</option>`).join('');
const sec = (icon, title, status, body) => `<section class="cn-sec card"><div class="cn-head"><div class="bub">${icon}</div><div><h3>${title}</h3></div>${status}</div>${body}</section>`;

PF.acts.connections = async () => {
  let c; try { c = await PF.get('/api/connections'); } catch (e) { return PF.toast(e.message, { bad: true }); }
  PF._cn = c; const o = c.is_owner;
  const mail = sec('✉️', 'Email', pill(c.email.configured, 'On', 'Not set up'), `<p class="muted sm">${c.email.configured ? 'You can email invoices and your weekly report card.' : 'Whoever runs PayFlow adds the email settings once, then “Email it” appears on invoices and the weekly report.'}</p>`);
  const pay = c.pay ? sec('💳', 'Customers pay online', pill(c.pay.configured, c.pay.mode === 'live' ? 'Live' : 'Test mode', 'Off'), `
    <p class="muted sm">Customers pay an invoice with a card or transfer on Paystack. The money goes to <b>your own</b> Paystack account. Paystack's fee applies.</p>
    <label class="field"><span>Your Paystack secret key ${c.pay.hint ? `<small class="muted">(saved ${esc(c.pay.hint)})</small>` : ''}</span><input class="inp" id="cn-pk" type="password" autocomplete="off" placeholder="${c.pay.configured ? 'Leave empty to keep it' : 'sk_test_… or sk_live_…'}"></label>
    <label class="field"><span>Record online payments in</span><select class="inp" id="cn-pacct">${opt(c.pay.account_id)}</select></label>
    <details class="how"><summary>One-time Paystack setup</summary><ol class="cn-steps"><li>In Paystack open Settings, then API Keys &amp; Webhooks.</li><li>Paste the secret key above. Start with the <b>test</b> key.</li><li>Set the webhook URL to <code id="cn-hook">${esc(location.origin)}/api/pay/webhook</code> <button class="link" data-act="cn-copy" data-v="${esc(location.origin)}/api/pay/webhook">Copy</button></li><li>On an invoice, tap “Payment link” and send it to your customer.</li></ol></details>
    <div class="err" id="cn-perr" role="alert"></div><button class="btn block" data-act="cn-pay-save">Save</button>`) : '';
  const w = c.whatsapp ? sec('💬', 'WhatsApp entry', pill(c.whatsapp.linked, 'Linked ' + c.whatsapp.phone, c.whatsapp.enabled ? 'Not linked' : 'Not set up'), c.whatsapp.enabled ? `
    <p class="muted sm">Message ${c.whatsapp.business_number ? '<b>' + esc(c.whatsapp.business_number) + '</b>' : 'the PayFlow number'} like “Sold 3 bags of rice to Ade, 150k”. PayFlow makes a draft and saves it only when you reply <b>YES</b>.</p>
    ${c.whatsapp.linked ? `<button class="btn ghost block" data-act="cn-wa-off">Unlink my number</button>` : `<label class="field"><span>Your WhatsApp number</span><input class="inp" id="cn-wa" inputmode="tel" autocomplete="tel" placeholder="0803 123 4567"></label><div class="err" id="cn-werr" role="alert"></div><button class="btn block" data-act="cn-wa-on">Link my number</button>`}`
    : `<p class="muted sm">Whoever runs PayFlow needs to connect a WhatsApp Business number first.</p>`) : '';
  const f = c.feeds ? sec('🏦', 'Live bank feed', pill(c.feeds.configured, c.feeds.links.length ? c.feeds.links.length + ' linked' : 'Ready', 'Off'), `
    <p class="muted sm">Connect a bank with Mono and pull its latest transactions. You check every line before anything is saved, just like an uploaded statement.</p>
    ${o ? `<details class="how" ${c.feeds.configured ? '' : 'open'}><summary>Your Mono keys</summary><label class="field"><span>Public key</span><input class="inp" id="cn-mpk" autocomplete="off" value="${esc(c.feeds.public_key)}" placeholder="test_pk_…"></label>
      <label class="field"><span>Secret key ${c.feeds.secret_hint ? `<small class="muted">(saved ${esc(c.feeds.secret_hint)})</small>` : ''}</span><input class="inp" id="cn-msk" type="password" autocomplete="off" placeholder="${c.feeds.secret_hint ? 'Leave empty to keep it' : 'test_sk_…'}"></label>
      <div class="err" id="cn-merr" role="alert"></div><button class="btn sec block" data-act="cn-feed-save">Save keys</button></details>` : ''}
    ${c.feeds.links.map(l => `<div class="cn-link"><div><b>${esc(l.name)}</b><div class="xs muted">${esc(l.institution || 'Bank')} · ${l.last_pull ? 'pulled ' + l.last_pull : 'not pulled yet'}</div></div><div class="cn-btns"><button class="btn sm" data-act="cn-pull" data-id="${l.account_id}">Pull latest</button><button class="btn sm ghost" data-act="cn-unlink" data-id="${l.account_id}" aria-label="Disconnect ${esc(l.name)}">✕</button></div></div>`).join('')}
    ${c.feeds.configured ? `<div class="cn-add"><select class="inp" id="cn-facct" aria-label="Which PayFlow account is this bank?">${opt((accts().find(a => a.kind === 'bank') || {}).id)}</select><button class="btn ghost" data-act="cn-connect">+ Connect a bank</button></div>` : ''}`) : '';
  PF.sheet(`<div class="head"><h2>Connections</h2><button class="x" data-act="close" aria-label="Close">×</button></div>${w}${pay}${f}${mail}`);
};
const keep = (id) => { const v = document.getElementById(id)?.value.trim(); return v ? v : null; };
PF.acts['cn-copy'] = el => { try { navigator.clipboard.writeText(el.dataset.v); PF.toast('Copied'); } catch { PF.toast('Select and copy it by hand', { bad: true }); } };
PF.acts['cn-pay-save'] = async el => {
  el.disabled = true;
  try { await PF.put('/api/pay/settings', { secret_key: keep('cn-pk'), account_id: +document.getElementById('cn-pacct').value }); PF.toast('Saved'); PF.acts.connections(); }
  catch (e) { document.getElementById('cn-perr').textContent = e.message; el.disabled = false; }
};
PF.acts['cn-wa-on'] = async el => {
  el.disabled = true;
  try { await PF.put('/api/whatsapp/link', { phone: document.getElementById('cn-wa').value }); PF.toast('Linked'); PF.acts.connections(); }
  catch (e) { document.getElementById('cn-werr').textContent = e.message; el.disabled = false; }
};
PF.acts['cn-wa-off'] = async () => { await PF.api('DELETE', '/api/whatsapp/link'); PF.toast('Unlinked'); PF.acts.connections(); };
PF.acts['cn-feed-save'] = async el => {
  el.disabled = true;
  try { await PF.put('/api/feeds/settings', { public_key: document.getElementById('cn-mpk').value.trim(), secret_key: keep('cn-msk') }); PF.toast('Saved'); PF.acts.connections(); }
  catch (e) { document.getElementById('cn-merr').textContent = e.message; el.disabled = false; }
};
const loadMono = () => new Promise((ok, no) => {
  if (window.Connect) return ok();
  const s = document.createElement('script'); s.src = 'https://connect.withmono.com/connect.js'; s.onload = ok; s.onerror = () => no(new Error('Could not load the bank connection screen. Check your internet and try again.')); document.head.appendChild(s);
});
PF.acts['cn-connect'] = async el => {
  const acct = +document.getElementById('cn-facct').value; el.disabled = true;
  try {
    await loadMono();
    const m = new window.Connect({ key: PF._cn.feeds.public_key, onSuccess: async r => {
      try { const j = await PF.post('/api/feeds/link', { code: r.code, account_id: acct }); PF.toast('✓ Bank connected' + (j.institution ? ': ' + j.institution : '')); } catch (e) { PF.toast(e.message, { bad: true }); }
      PF.acts.connections(); }, onClose: () => { el.disabled = false; } });
    m.setup(); m.open();
  } catch (e) { PF.toast(e.message, { bad: true }); el.disabled = false; }
};
PF.acts['cn-unlink'] = async el => { try { await PF.api('DELETE', '/api/feeds/link/' + el.dataset.id); PF.toast('Disconnected'); PF.acts.connections(); } catch (e) { PF.toast(e.message, { bad: true }); } };
PF.acts['cn-pull'] = async el => {
  el.disabled = true; el.textContent = 'Pulling…';
  try {
    const id = +el.dataset.id, d = await PF.post('/api/feeds/pull', { account_id: id, days: 30 });
    if (!d.rows.length) { PF.toast('No new transactions in the last 30 days'); return PF.acts.connections(); }
    PF._imp = { account: id, rows: d.rows.map(r => ({ ...r, use: !r.duplicate })), summary: d.summary, skipped: d.skipped_count }; PF.acts['imp-review']();
  } catch (e) { PF.toast(e.message, { bad: true }); PF.acts.connections(); }
};
})();

/* invoice: payment link + email */
(() => {
const { esc } = PF;
PF.acts['inv-link'] = async el => {
  const { i, party } = PF._inv; el.disabled = true;
  try {
    const r = await PF.post(`/api/invoices/${i.id}/paylink`), msg = `Hello ${party.name.split(' ')[0]}, you can pay invoice ${i.number} (${PF.fmt(i.open_kobo)}) here: ${r.url}`;
    PF._plink = { url: r.url, msg, phone: party.phone };
    PF.sheet(`<div class="head"><h2>Payment link</h2><button class="x" data-act="close" aria-label="Close">×</button></div>
      <p class="muted sm">Your customer opens this link and pays ${PF.fmt(i.open_kobo)} by card or transfer. The invoice is marked paid automatically.${PF._st?.demo ? ' <b>Practice mode: no real money moves.</b>' : ''}</p>
      <div class="card"><code class="cn-url">${esc(r.url)}</code></div>
      <div class="grid2"><button class="btn" data-act="pl-copy">Copy link</button><button class="btn ghost" data-act="pl-wa">Send on WhatsApp</button></div>`);
  } catch (e) {
    el.disabled = false;
    if (e.code === 'pay_off') PF.sheet(`<div class="head"><h2>Payment link</h2><button class="x" data-act="close" aria-label="Close">×</button></div>
      <p class="sm">To let customers pay this invoice online, add your <b>Paystack secret key</b>. The money goes straight to your own Paystack account.</p>
      <ol class="sm" style="padding-left:18px;margin:8px 0 14px"><li>Open Settings, then Connections.</li><li>Paste your key (it starts with <code>sk_test_</code> or <code>sk_live_</code>).</li><li>Come back here and tap Payment link.</li></ol>
      <button class="btn block" data-act="pl-settings">Open Connections</button>`);
    else PF.sheet(`<div class="head"><h2>Payment link</h2><button class="x" data-act="close" aria-label="Close">×</button></div><div class="err" role="alert">${esc(e.message)}</div>`);
  }
};
PF.acts['pl-settings'] = () => { document.getElementById('pack')?.remove(); document.body.classList.remove('packing'); PF.closeSheet(); PF.acts.connections(); };
PF.acts['pl-copy'] = () => { try { navigator.clipboard.writeText(PF._plink.url); PF.toast('Link copied'); } catch { PF.toast('Select the link and copy it by hand', { bad: true }); } };
PF.acts['pl-wa'] = () => { let ph = (PF._plink.phone || '').replace(/[^\d+]/g, ''); if (ph.startsWith('0')) ph = '234' + ph.slice(1); ph = ph.replace('+', ''); window.open(`https://wa.me/${ph}?text=${encodeURIComponent(PF._plink.msg)}`, '_blank', 'noopener'); };
PF.acts['inv-mail'] = () => {
  PF.sheet(`<div class="head"><h2>Email this invoice</h2><button class="x" data-act="close" aria-label="Close">×</button></div>
    <label class="field"><span>Customer's email</span><input class="inp" id="im-to" type="email" autocomplete="email" placeholder="customer@example.com"></label>
    <div class="err" id="im-err" role="alert"></div><button class="btn block" data-act="inv-mail-send">Send</button>`);
};
PF.acts['inv-mail-send'] = async el => {
  el.disabled = true;
  try { await PF.post(`/api/invoices/${PF._inv.i.id}/email`, { to: document.getElementById('im-to').value.trim() }); PF.closeSheet(); PF.toast('✓ Invoice emailed'); }
  catch (e) { document.getElementById('im-err').textContent = e.message; el.disabled = false; }
};
})();

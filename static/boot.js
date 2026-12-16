/* Sign in, first-time setup, and the app shell */
(() => {
const { esc } = PF;
const root = () => document.getElementById('root');
const ls = { get: k => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch { } } };
const DEMO = [['owner', 'Pay-Flow-Boss-26', 'Owner'], ['manager', 'Shelf-Stock-Mgr-26', 'Manager'], ['cashier', 'till2026', 'Cashier'], ['cashier2', 'till2026', 'Cashier (Ikeja)'], ['accountant', 'Audit-Books-26', 'Accountant']];
PF.types = null;
const loadTypes = async () => (PF.types = PF.types || await PF.get('/api/business-types'));
const typeOf = k => (PF.types || []).find(t => t.key === k);

PF.boot = async () => {
  PF.applyTheme(); document.body.style.overflow = ''; PF.closeSheet();
  let st;
  try { st = await PF.get('/api/auth/status'); } catch (e) { root().innerHTML = `<div class="auth2"><div class="acard" style="margin:60px 16px">${PF.empty('📡', 'Cannot reach PayFlow', e.message)}<button class="btn block" onclick="PF.boot()">Try again</button></div></div>`; return; }
  PF._st = st;
  const m = /^#\/enter\?t=([\w-]+)/.exec(location.hash);
  if (m) { try { await PF.post('/api/auth/enter', { token: m[1] }); } catch (e) { PF.toast?.(e.message, { bad: true }); } history.replaceState(null, '', location.pathname); location.hash = ''; }
  if (st.root) { await loadTypes(); return showSetup(); }
  if (st.needs_setup) { await loadTypes(); return showSetup(); }
  try { const me = await PF.get('/api/auth/me'); PF.state.me = me.user; await enter(me); }
  catch { showLogin(st); }
};

/* ---------- shared pieces ---------- */
const band = (tag, sub) => `<div class="aband"><div class="logo"><i>₦</i>PayFlow</div><div class="tag">${tag}</div><div class="sub">${sub}</div>
  <div class="feats">${[['⚡', 'Record a sale in ten seconds'], ['💬', 'See who owes you and remind them on WhatsApp'], ['🔔', 'Get a warning before cash runs short'], ['📸', 'Share your month without sharing your secrets']].map(([e, t]) => `<div><i>${e}</i>${t}</div>`).join('')}</div>
  <div class="mock"><small>Money you have today</small><b>₦2,186,000</b><span style="opacity:.85;font-size:13px">Covers about 5 weeks of spending</span>${PF.area([3, 4, 3.6, 5, 4.2, 5.6, 5.1, 6.4], { id: 'ma', h: 46 })}</div></div>`;
const ifield = (id, label, icon, o = {}) => `<div class="ifield"><label for="${id}">${label}</label>${PF.icon(icon).replace('<svg', '<svg class="ico"')}<input class="inp" id="${id}" ${o.attrs || ''} value="${esc(o.value || '')}">${o.pw ? `<button type="button" class="eye" data-act="eye" data-for="${id}" aria-label="Show password">${PF.icon('eye')}</button>` : ''}${o.hint ? `<div class="hint">${o.hint}</div>` : ''}</div>`;
PF.ifield = ifield;
PF.acts.eye = el => { const i = document.getElementById(el.dataset.for), show = i.type === 'password'; i.type = show ? 'text' : 'password'; el.innerHTML = PF.icon(show ? 'eyeoff' : 'eye'); el.setAttribute('aria-label', show ? 'Hide password' : 'Show password'); };
PF.strength = (pw, user = '') => {
  const checks = [pw.length >= 8, /[a-zA-Z]/.test(pw) && /\d/.test(pw), /[^a-zA-Z0-9]/.test(pw) || (/[a-z]/.test(pw) && /[A-Z]/.test(pw)), pw.length >= 12];
  const common = ['password', '12345678', '123456789', 'qwerty123', 'payflow123'].includes(pw.toLowerCase()) || new Set(pw).size < 3 || (user.length >= 3 && pw.toLowerCase().includes(user.toLowerCase()));
  const score = common ? 0 : checks.filter(Boolean).length;
  return { score, common, ok: pw.length >= 8 && !common, label: ['Too easy to guess', 'Weak', 'Okay', 'Strong', 'Excellent'][score], color: ['#D2493F', '#D2493F', '#E0A100', '#17a67f', '#0B7A5E'][score], checks };
};
PF.meterHTML = (pw, user) => {
  const s = PF.strength(pw, user); if (!pw) return '';
  const R = (ok, t) => `<span class="${ok ? 'ok' : ''}">${PF.icon('check', 2.6)}${t}</span>`;
  return `<div class="meter">${[1, 2, 3, 4].map(i => `<i style="${i <= s.score ? 'background:' + s.color : ''}"></i>`).join('')}</div><div class="xs b" style="color:${s.color}">${s.label}</div><div class="reqs">${R(s.checks[0], 'At least 8 characters')}${R(s.checks[1], 'Letters and numbers')}${R(!s.common, 'Not a common or guessable password')}</div>`;
};
document.addEventListener('input', e => {
  const t = e.target;
  if (t.dataset?.meter) { const m = document.getElementById('meter'); if (m) m.innerHTML = PF.meterHTML(t.value, document.getElementById(t.dataset.meter)?.value || ''); }
  if (t.dataset?.actInput === 'type-search') {
    const q = t.value.toLowerCase().trim(); let any = false;
    document.querySelectorAll('#tl .row').forEach(r => { const m = !q || r.dataset.label.includes(q); r.style.display = m ? '' : 'none'; any = any || m; });
    document.querySelectorAll('#tl .grp').forEach(g => { let n = g.nextElementSibling, vis = false; while (n && !n.classList.contains('grp')) { if (n.style.display !== 'none') vis = true; n = n.nextElementSibling; } g.style.display = vis ? '' : 'none'; });
    document.getElementById('tl-empty').style.display = any ? 'none' : '';
  }
});

PF.pickType = async (selected, cb) => {
  const types = await loadTypes(), groups = [...new Set(types.map(t => t.group))]; PF._pickcb = cb;
  PF.sheet(`<div class="head"><h2>What kind of business?</h2><button class="x" data-act="close" aria-label="Close">×</button></div>
    <div class="search">${PF.icon('search')}<input class="inp" id="tq" placeholder="Search: salon, poultry, pharmacy…" data-act-input="type-search" autocomplete="off"></div>
    <div class="typelist" id="tl">${groups.map(g => `<div class="grp">${esc(g)}</div>${types.filter(t => t.group === g).map(t => `<button class="row" data-label="${esc((t.label + ' ' + g).toLowerCase())}" data-act="type-pick" data-key="${t.key}"><div class="bub">${t.icon}</div><div class="t wrap">${esc(t.label)}</div>${t.key === selected ? PF.icon('check', 2.6) : '<span></span>'}</button>`).join('')}`).join('')}</div>
    <div id="tl-empty" style="display:none">${PF.empty('🔎', 'Nothing matches', 'Pick "Other business" at the bottom and tell us what you do.')}</div>`);
};
PF.acts['type-pick'] = el => { PF.closeSheet(); const t = typeOf(el.dataset.key); if (PF._pickcb && t) PF._pickcb(t); };

/* ---------- sign in ---------- */
function showLogin(st) {
  const last = ls.get('pf-user') || '';
  root().innerHTML = `<div class="auth2">${band('Welcome back', 'Sign in to see how your business is doing today.')}<div class="acard"><h1>Sign in</h1><p class="lead">Good to see you again.</p>
    ${st.business ? `<div class="biz"><div class="bub">${st.type_icon || '🏪'}</div><div><b>${esc(st.business)}</b><div class="xs muted">Your business</div></div></div>` : ''}
    ${ifield('lu', 'Username', 'user', { attrs: 'autocapitalize="none" autocomplete="username" spellcheck="false"', value: last })}
    ${ifield('lp', 'Password', 'lock', { pw: true, attrs: 'type="password" autocomplete="current-password"' })}
    <div class="err" id="le" role="alert"></div><button class="btn block" id="lgo" style="padding:16px">Sign in</button>
    <div class="afoot"><button class="link" data-act="forgot">Forgot your password?</button></div>
    <div class="altauth"><span>New to PayFlow?</span><button class="btn ghost block" data-act="to-signup">Create an account</button></div>
    <p class="legal-links"><a href="/terms" target="_blank" rel="noopener">Terms</a> · <a href="/privacy" target="_blank" rel="noopener">Privacy</a></p>
    ${st.demo ? `<div class="card" style="margin:20px 0 0;box-shadow:none;background:var(--soft)"><h3 style="margin-bottom:4px">Practice business</h3><p class="muted sm" style="margin-bottom:10px">Tap a role to try PayFlow with made-up data.</p><div class="chips">${DEMO.map(([u, p, l]) => `<button class="chip" data-act="demo-login" data-u="${u}" data-p="${p}">${l}</button>`).join('')}</div></div>` : ''}</div></div>`;
  const go = async () => {
    const b = document.getElementById('lgo'), u = document.getElementById('lu').value.trim(); b.disabled = true; b.textContent = 'Signing in…';
    try { await PF.post('/api/auth/login', { username: u, password: document.getElementById('lp').value, code: document.getElementById('lc')?.value || '' }); ls.set('pf-user', u); location.hash = ''; PF.boot(); }
    catch (e) {
      if (e.code === 'totp_required' && !document.getElementById('lc')) { document.getElementById('lp').closest('.ifield').insertAdjacentHTML('afterend', ifield('lc', '6-digit code', 'lock', { attrs: 'inputmode="numeric" autocomplete="one-time-code" maxlength="6" placeholder="From your authenticator app"' })); document.getElementById('lc').focus(); document.getElementById('le').textContent = ''; }
      else document.getElementById('le').textContent = e.message;
      b.disabled = false; b.textContent = 'Sign in';
    }
  };
  document.getElementById('lgo').onclick = go;
  root().querySelectorAll('input').forEach(i => i.addEventListener('keydown', e => { if (e.key === 'Enter') go(); }));
  document.getElementById(last ? 'lp' : 'lu').focus({ preventScroll: true });
}
PF.acts['to-login'] = async () => { await loadTypes(); showLogin(PF._st || {}); };
PF.acts['to-signup'] = async () => {
  if (PF._st?.needs_setup) { await loadTypes(); return showSetup(); }
  PF.sheet(`<div class="head"><h2>Create an account</h2><button class="x" data-act="close" aria-label="Close">×</button></div>
    <div class="card"><b>Joining ${esc(PF._st?.business || 'this business')}?</b><p class="muted sm" style="margin-top:4px">Ask the owner to open Settings → Team → Add person. They create your sign-in and choose what you can do (record sales, see reports, or view only).</p></div>
    <div class="card"><b>Starting a different business?</b><p class="muted sm" style="margin-top:4px">Each business keeps its own books in its own PayFlow, so nobody sees anyone else’s money. Install a fresh copy for the new business and you will be taken through setup there.</p></div>`);
};
PF.acts['demo-login'] = async el => { try { await PF.post('/api/auth/login', { username: el.dataset.u, password: el.dataset.p }); location.hash = ''; PF.boot(); } catch (e) { PF.toast(e.message, { bad: true }); } };
PF.acts.forgot = () => PF.sheet(`<div class="head"><h2>Forgot your password?</h2><button class="x" data-act="close">×</button></div>
  <div class="card"><b>If you work for someone</b><p class="muted sm" style="margin-top:4px">Ask the owner to open Settings → Team and choose Reset password. They set a new one and you can change it after you sign in.</p></div>
  <div class="card"><b>If you are the owner</b><p class="muted sm" style="margin:4px 0 10px">On the computer where PayFlow is installed, open a terminal in the PayFlow folder and run:</p><code style="display:block;background:var(--soft);padding:12px;border-radius:12px;font-size:13px;word-break:break-all">python -m app.cli reset-owner YOUR-USERNAME NEW-PASSWORD</code><p class="muted sm" style="margin-top:10px">Your books are not touched.</p></div>`);

/* ---------- set up ---------- */
const W = { step: 1, slug: '', business: '', type: '', other: '', name: '', username: '', password: '', cash: '', bank: '' };
function showSetup() {
  root().innerHTML = `<div class="auth2">${band('Know where your money goes', 'Simple books, cash warnings and clear reports for any kind of business.')}<div class="acard" id="wiz"></div></div>`;
  drawStep();
}
const grab = () => { for (const [k, id] of [['business', 'sb'], ['slug', 'ss'], ['other', 'so'], ['name', 'sn'], ['username', 'su'], ['password', 'spw'], ['cash', 'sc'], ['bank', 'sbk']]) { const e = document.getElementById(id); if (e) W[k] = e.value; } };
const bar = n => `<div class="steps">${[1, 2, 3].map(i => `<i class="${i <= n ? 'on' : ''}"></i>`).join('')}</div><div class="stepno">Step ${n} of 3</div>`;
function drawStep() {
  const s = W.step, t = typeOf(W.type), card = document.getElementById('wiz'); let h = '';
  if (s === 1) h = `${bar(1)}<h1>Tell us about your business</h1><p class="lead">We use this to prepare the right categories for you.</p>
    ${ifield('sb', 'Business name', 'building', { value: W.business, attrs: 'placeholder="e.g. Bakare Fresh Provisions" autocomplete="organization"' })}
    <div class="ifield"><label>What kind of business is it?</label><button type="button" class="picker" data-act="wiz-type">${t ? `<div class="bub">${t.icon}</div><div><b>${esc(t.label)}</b><small>${esc(t.group)}</small></div>` : '<div class="bub">🏷️</div><div><b>Choose your business type</b><small>Shops, food, services, farming and more</small></div>'}${PF.icon('chev')}</button></div>
    ${PF._st?.root ? ifield('ss', 'Your web address', 'building', { value: W.slug, attrs: 'placeholder="e.g. bakare-fresh" autocapitalize="none" spellcheck="false"', hint: `Your team signs in at <b>${esc(W.slug || 'your-name')}.${esc(PF._st.base_domain)}</b>` }) : ''}
    ${W.type === 'other' ? ifield('so', 'What do you do?', 'building', { value: W.other, attrs: 'placeholder="e.g. Event decoration"' }) : ''}
    <div class="err" id="we" role="alert"></div><button class="btn block" data-act="wiz-next" style="padding:16px">Continue</button>
    <div class="altauth"><span>Already have an account?</span><button class="btn ghost block" data-act="${PF._st?.root ? 'find-biz' : 'to-login'}">${PF._st?.root ? 'Find my business' : 'Sign in'}</button></div>`;
  if (s === 2) h = `${bar(2)}<h1>Now, about you</h1><p class="lead">You will be the owner. Only you can add staff and see settings.</p>
    ${ifield('sn', 'Your name', 'user', { value: W.name, attrs: 'placeholder="e.g. Ade Bakare" autocomplete="name"' })}
    ${ifield('su', 'Choose a username', 'user', { value: W.username, attrs: 'autocapitalize="none" autocomplete="username" spellcheck="false" placeholder="e.g. ade"', hint: 'Letters and numbers only. You will use this to sign in.' })}
    ${ifield('spw', 'Choose a password', 'lock', { pw: true, value: W.password, attrs: 'type="password" autocomplete="new-password" data-meter="su"' })}
    <div id="meter">${PF.meterHTML(W.password, W.username)}</div>
    <div class="err" id="we" role="alert"></div><div class="navrow"><button class="btn ghost" data-act="wiz-back">Back</button><button class="btn" data-act="wiz-next" style="padding:16px">Continue</button></div>`;
  if (s === 3) { const base = 19 + (t ? t.income_n + t.expense_n : 0); h = `${bar(3)}<h1>How much do you have today?</h1><p class="lead">A rough figure is fine. You can correct it later.</p>
    ${ifield('sc', 'Cash in hand (₦)', 'lock', { value: W.cash, attrs: 'inputmode="numeric" placeholder="0"' })}
    ${ifield('sbk', 'Money in the bank (₦)', 'building', { value: W.bank, attrs: 'inputmode="numeric" placeholder="0"' })}
    <div class="biz" style="margin-top:6px"><div class="bub">${t ? t.icon : '🏪'}</div><div><b>${esc(W.business)}</b><div class="xs muted">${esc(W.type === 'other' && W.other ? W.other : t ? t.label : '')} · about ${base} categories ready</div></div></div>
    ${PF._st?.root ? `<label class="agree"><input type="checkbox" id="sagree"${W.agree ? ' checked' : ''}><span>I agree to the <a href="/terms" target="_blank" rel="noopener">Terms of Use</a> and the <a href="/privacy" target="_blank" rel="noopener">Privacy Policy</a>.</span></label>` : ''}
    <div class="err" id="we" role="alert"></div><div class="navrow"><button class="btn ghost" data-act="wiz-back">Back</button><button class="btn" id="wgo" data-act="wiz-go" style="padding:16px">Create my business</button></div><p style="text-align:center;margin-top:10px"><button class="link" data-act="wiz-skip">Not sure yet? Skip and add this later</button></p>`; }
  card.innerHTML = h; card.classList.remove('acard'); void card.offsetWidth; card.classList.add('acard');
  const first = card.querySelector('input'); if (first && !('ontouchstart' in window)) first.focus({ preventScroll: true });
  card.querySelectorAll('input').forEach(i => i.addEventListener('keydown', e => { if (e.key === 'Enter') (s === 3 ? PF.acts['wiz-go'] : PF.acts['wiz-next'])(); }));
  card.addEventListener('input', () => werr(''));
  const sn = document.getElementById('sn'); if (sn) sn.addEventListener('change', () => { const u = document.getElementById('su'); if (u && !u.value.trim()) u.value = (sn.value.trim().split(/\s+/)[0] || '').toLowerCase().replace(/[^a-z0-9]/g, ''); });
}
const werr = m => { const e = document.getElementById('we'); if (e) e.textContent = m; };
PF.acts['wiz-type'] = () => { grab(); PF.pickType(W.type, t => { W.type = t.key; drawStep(); }); };
PF.acts['wiz-back'] = () => { grab(); W.step--; drawStep(); };
PF.acts['wiz-next'] = async () => {
  grab();
  if (W.step === 1) { if (W.business.trim().length < 2) return werr('Enter your business name.'); if (!W.type) return werr('Choose the kind of business you run.'); if (W.type === 'other' && !W.other.trim()) return werr('Tell us briefly what your business does.');
    if (PF._st?.root) { W.slug = (W.slug || W.business).toLowerCase().trim().replace(/[^a-z0-9-]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 30); try { const c = await PF.get('/api/tenants/check?slug=' + encodeURIComponent(W.slug)); if (!c.ok) return werr(c.reason || 'Choose another web address.'); } catch (e) { return werr(e.message); } } }
  if (W.step === 2) {
    if (W.name.trim().length < 2) return werr('Enter your name.');
    if (!/^[a-zA-Z0-9._-]{3,40}$/.test(W.username.trim())) return werr('Username: 3 or more letters or numbers, no spaces.');
    const s = PF.strength(W.password, W.username); if (!s.ok) return werr(s.common ? 'That password is too easy to guess. Try something longer.' : 'The password must be at least 8 characters.');
  }
  W.step++; drawStep();
};
PF.acts['wiz-skip'] = () => { W.cash = ''; W.bank = ''; const c = document.getElementById('sc'), b = document.getElementById('sbk'); if (c) c.value = ''; if (b) b.value = ''; PF.acts['wiz-go'](); };
PF.acts['wiz-go'] = async () => {
  grab(); if (PF._st?.root) { W.agree = !!document.getElementById('sagree')?.checked; if (!W.agree) return werr('Please agree to the Terms of Use and Privacy Policy to continue.'); }
  const b = document.getElementById('wgo'); b.disabled = true; b.textContent = 'Creating…';
  try {
    const body = { business: W.business.trim(), owner_name: W.name.trim(), username: W.username.trim(), password: W.password, business_type: W.type, business_type_other: W.other, opening_cash_kobo: PF.kobo(W.cash || 0), opening_bank_kobo: PF.kobo(W.bank || 0) };
    if (PF._st?.root) { const r = await PF.post('/api/tenants', { ...body, slug: W.slug, agree: true }); root().innerHTML = `<div class="splash"><div><div class="big">🎉</div><h1>${esc(W.business.trim())} is ready!</h1><p>Taking you to ${esc(r.url.replace('https://', ''))}…</p></div></div>`; ls.set('pf-user', W.username.trim()); W.password = ''; setTimeout(() => { location.href = r.enter; }, 1200); return; }
    await PF.post('/api/auth/setup', body);
    const t = typeOf(W.type);
    root().innerHTML = `<div class="splash"><div><div class="big">${t ? t.icon : '🎉'}</div><h1>You are all set, ${esc(W.name.trim().split(' ')[0])}!</h1><p>Opening the books for ${esc(W.business.trim())}…</p></div></div>`;
    ls.set('pf-user', W.username.trim()); try { localStorage.setItem('pf-first', '1'); } catch { } W.password = ''; location.hash = ''; setTimeout(PF.boot, 1500);
  } catch (e) { b.disabled = false; b.textContent = 'Create my business'; werr(e.message); if (/username|password/i.test(e.message)) { W.step = 2; drawStep(); werr(e.message); } }
};

/* ---------- shell ---------- */
async function enter(me) {
  PF.caps = new Set(me.caps); PF.state.meta = await PF.get('/api/meta');
  const readOnly = PF.can('read');
  const nav = [['home', 'Home', 'home'], ['money', 'Money', 'money'], ['people', 'People', 'people'], ['reports', 'Reports', 'chart']];
  if (!readOnly) { if (PF.parseHash().name !== 'till') location.hash = '#/till'; }
  else if (!location.hash || location.hash === '#/till') location.hash = '#/home';
  root().innerHTML = `${readOnly ? `<aside class="rail"><div class="logo"><i>₦</i>PayFlow</div>${nav.map(([k, l, i]) => `<a href="#/${k}" data-nav="${k}">${PF.icon(i)}${l}</a>`).join('')}${PF.can('write') ? '<button class="btn" data-act="add">＋ Add entry</button>' : ''}<div class="who">${PF.avatar(me.user.name, 38)}<div><b class="sm">${esc(me.user.name)}</b><div class="xs muted" style="text-transform:capitalize">${me.user.role}</div></div><button class="link" style="margin-left:auto" data-act="settings" aria-label="Settings">⚙</button></div></aside>` : ''}
    <div class="shell"><main id="main">${PF.skeleton(3)}</main></div>
    ${readOnly ? `<nav class="tabbar" aria-label="Main">${nav.slice(0, 2).map(([k, l, i]) => `<a class="tab" href="#/${k}" data-nav="${k}">${PF.icon(i)}${l}</a>`).join('')}<div style="position:relative;height:100%">${PF.can('write') ? `<button class="fab" data-act="add" aria-label="Add an entry">${PF.icon('plus', 2.6)}</button>` : ''}</div>${nav.slice(2).map(([k, l, i]) => `<a class="tab" href="#/${k}" data-nav="${k}">${PF.icon(i)}${l}</a>`).join('')}</nav>` : ''}`;
  PF.render();
}
if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => { });
window.addEventListener('DOMContentLoaded', () => PF.boot());
})();

PF.acts['find-biz'] = () => PF.sheet(`<div class="head"><h2>Find my business</h2><button class="x" data-act="close" aria-label="Close">×</button></div>
  <p class="muted sm">Type the web address you chose when you created it.</p>
  <div class="ifield"><input class="inp" id="fb" placeholder="your-business" autocapitalize="none" spellcheck="false" style="width:100%"><div class="xs muted" style="margin-top:4px">.${PF.esc(PF._st?.base_domain || '')}</div></div>
  <button class="btn block" data-act="find-go" style="margin-top:10px">Go to my business</button>`);
PF.acts['find-go'] = () => { const v = (document.getElementById('fb').value || '').toLowerCase().trim().replace(/[^a-z0-9-]/g, ''); if (v.length < 3) return PF.toast('Enter your business address'); location.href = `${location.protocol}//${v}.${PF._st.base_domain}/`; };

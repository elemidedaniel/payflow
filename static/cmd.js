/* Command palette: press Ctrl or Cmd + K (or /) from anywhere */
(() => {
const { esc } = PF;
const items = async () => {
  const L = [];
  const go = (label, to, hint) => L.push({ g: 'Go to', label, hint, run: () => PF.go(to) });
  if (PF.can('read')) { go('Home', '#/home'); go('Money', '#/money'); go('Money owed to you', '#/money?tab=owed'); go('Bills you owe', '#/money?tab=owe'); go('People', '#/people'); go('Reports', '#/reports'); go('Insights', '#/reports?tab=insights'); }
  if (PF.can('till')) go('Count the till', '#/till');
  if (PF.can('write')) for (const [t, l] of [['sold', 'Record a sale'], ['spent', 'Record a cost'], ['owed_me', 'Sold on credit'], ['i_owe', 'Bill I owe'], ['got_paid', 'Customer paid me'], ['i_paid', 'I paid a supplier'], ['transfer', 'Move money between accounts']])
    L.push({ g: 'Do', label: l, run: () => PF.add.open(t) });
  if (PF.can('read')) {
    if (PF.can('users')) L.push({ g: 'Do', label: 'VAT estimate', run: () => PF.acts.vat() });
  if (PF.can('users')) L.push({ g: 'Do', label: 'Activity log', run: () => PF.acts.audit() });
  L.push({ g: 'Go', label: 'Stock and products', run: () => { location.hash = '#/products'; } });
  L.push({ g: 'Go', label: 'Morning brief', run: () => PF.acts.brief() });
  L.push({ g: 'Go', label: 'Who sold what today', run: () => PF.acts.staff() });
  L.push({ g: 'Go', label: 'What if…? Test my cash', run: () => { location.hash = '#/whatif'; } });
  L.push({ g: 'Go', label: 'Ask PayFlow a question', run: () => { location.hash = '#/ask'; } });
  if (PF.can('write')) L.push({ g: 'Add', label: 'Say it (type a sentence to record an entry)', run: () => PF.acts.say() });
  if (PF.can('users') && PF._st?.multi) L.push({ g: 'Go', label: 'Billing and plan', run: () => { location.hash = '#/billing'; } });
  L.push({ g: 'Go', label: 'Your assistant', run: () => { location.hash = '#/assistant'; } });
  if (PF.can('write')) L.push({ g: 'Do', label: 'Chase late payments', run: () => PF.acts.chase() });
  if (PF.can('read')) L.push({ g: 'Do', label: 'Weekly report card', run: () => PF.acts.weekly() });
  if (PF.can('write') || PF.can('till')) L.push({ g: 'Do', label: 'Connections: WhatsApp, bank feed, online payments', run: () => PF.acts.connections() });
  if (PF.can('till') && !PF.can('write')) L.push({ g: 'Do', label: 'Sell from stock', run: () => PF.acts['till-stock']() });
  L.push({ g: 'Do', label: 'Month-end pack for my accountant', run: () => PF.acts.pack() });
  if (PF.can('write')) L.push({ g: 'Do', label: 'Check my books against the bank', run: () => PF.acts.reconcile() });
  if (PF.can('write')) L.push({ g: 'Do', label: 'Import customers, suppliers or products', run: () => PF.acts['import-lists']() });
  if (PF.can('write')) L.push({ g: 'Do', label: 'Scan a receipt', run: () => PF.acts['scan-receipt']() });
  if (PF.can('write') || PF.can('till')) L.push({ g: 'Do', label: 'Scan a barcode to sell', run: () => PF.acts['bc-sell']() });
  if (PF.can('read') || PF.can('till')) L.push({ g: 'Go', label: 'Branches', run: () => PF.acts.branches() });
  if (PF.can('read')) L.push({ g: 'Go', label: 'Sales by branch', run: () => PF.acts['by-branch']() });
  if (PF.can('users')) L.push({ g: 'Go', label: 'Staff and payroll', run: () => PF.acts.payroll() });
  if (PF.can('write')) L.push({ g: 'Do', label: 'Import a bank statement', run: () => PF.acts.import() });
    L.push({ g: 'Do', label: 'Repeating costs', run: () => PF.acts.recurring() });
    L.push({ g: 'Do', label: 'Download all entries (CSV)', run: () => { location.href = '/api/export/transactions.csv'; } });
    L.push({ g: 'Do', label: 'Share this month as a picture', run: () => PF.acts['share-card']({ dataset: {} }) });
  }
  L.push({ g: 'Do', label: PF.theme() === 'light' ? 'Switch to dark theme' : 'Switch to light theme', run: () => PF.setTheme(PF.theme() === 'light' ? 'dark' : 'light') });
  L.push({ g: 'Do', label: 'Settings', run: () => PF.acts.settings() });
  L.push({ g: 'Do', label: 'Sign out', run: () => PF.acts.logout() });
  if (PF.can('read')) { try { const ps = PF._parties || await PF.get('/api/parties'); PF._parties = ps; ps.forEach(p => L.push({ g: 'People', label: p.name, hint: p.kind === 'customer' ? 'Customer' : 'Supplier', run: () => PF.go('#/party/' + p.id) })); } catch { } }
  return L;
};
PF.cmd = async () => {
  if (document.querySelector('.cmdk') || !PF.state.me) return;
  const all = await items(); let q = '', sel = 0, shown = [];
  const el = document.createElement('div'); el.className = 'cmdk'; el.setAttribute('role', 'dialog'); el.setAttribute('aria-label', 'Command palette');
  el.innerHTML = `<div class="cmdk-box"><div class="cmdk-in"><span class="mono xs">⌘K</span><input id="cmdq" placeholder="Search people, jump to a page, or record something" autocomplete="off" aria-label="Search commands"><button class="x" data-cmd-close aria-label="Close">×</button></div><div class="cmdk-list" id="cmdl" role="listbox"></div><div class="cmdk-foot mono xs"><span>↑↓ choose</span><span>↵ open</span><span>esc close</span></div></div>`;
  document.body.appendChild(el);
  const draw = () => {
    const w = q.toLowerCase().split(/\s+/).filter(Boolean);
    shown = all.filter(i => w.every(x => (i.label + ' ' + i.g).toLowerCase().includes(x))).slice(0, 30);
    sel = Math.min(sel, Math.max(shown.length - 1, 0));
    let g = '';
    document.getElementById('cmdl').innerHTML = shown.length ? shown.map((i, n) => { const h = i.g !== g ? `<div class="cmdk-g mono xs">${esc(i.g)}</div>` : ''; g = i.g; return `${h}<button role="option" class="cmdk-i ${n === sel ? 'on' : ''}" data-n="${n}"><span>${esc(i.label)}</span>${i.hint ? `<span class="mono xs muted">${esc(i.hint)}</span>` : ''}</button>`; }).join('') : '<div class="empty" style="padding:24px"><b>Nothing found</b>Try a name, or words like sale, cost, report.</div>';
    document.querySelector('.cmdk-i.on')?.scrollIntoView({ block: 'nearest' });
  };
  const close = () => el.remove();
  const run = n => { const i = shown[n]; if (!i) return; close(); i.run(); };
  const inp = el.querySelector('#cmdq'); inp.focus(); draw();
  inp.addEventListener('input', () => { q = inp.value; sel = 0; draw(); });
  el.addEventListener('click', e => { if (e.target === el || e.target.closest('[data-cmd-close]')) return close(); const b = e.target.closest('.cmdk-i'); if (b) run(+b.dataset.n); });
  el.addEventListener('keydown', e => {
    if (e.key === 'Escape') { e.stopPropagation(); close(); }
    else if (e.key === 'ArrowDown') { e.preventDefault(); sel = Math.min(sel + 1, shown.length - 1); draw(); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); sel = Math.max(sel - 1, 0); draw(); }
    else if (e.key === 'Enter') { e.preventDefault(); run(sel); }
  });
};
PF.acts.cmd = () => PF.cmd();
document.addEventListener('keydown', e => {
  const t = e.target, typing = t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT');
  if ((e.key === 'k' || e.key === 'K') && (e.metaKey || e.ctrlKey)) { e.preventDefault(); PF.cmd(); }
  else if (e.key === '/' && !typing && !document.querySelector('.scrim')) { e.preventDefault(); PF.cmd(); }
});
})();

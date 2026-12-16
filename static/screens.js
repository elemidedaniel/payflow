/* PayFlow screens */
(() => {
const { esc, fmt, compact } = PF;
const greet = () => { const h = new Date().getHours(); return h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening'; };
const first = n => (n || '').split(' ')[0];
const biz = () => PF.state.meta?.business || '';
const monthLabel = m => { const [y, mo] = m.split('-'); return ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'][+mo - 1] + ' ' + y; };
const shiftMonth = (m, n) => { let [y, mo] = m.split('-').map(Number); const i = y * 12 + mo - 1 + n; return `${Math.floor(i / 12)}-${String(i % 12 + 1).padStart(2, '0')}`; };
const thisMonth = () => (PF.state.meta?.today || PF.iso(new Date())).slice(0, 7);
const levelOrder = { critical: 0, warn: 1, info: 2 };

PF.alertCard = f => `<button class="alert ${f.level}" ${f.action ? `data-act="goto" data-to="${esc(f.action.route)}"` : ''}><div class="ico">${f.icon}</div><div><b>${esc(f.title)}</b><p>${esc(f.body)}</p>${f.action ? `<span class="go">${esc(f.action.label)} →</span>` : ''}</div></button>`;
PF.acts.goto = el => { const to = el.dataset.to; if (to === 'add') PF.add.open(); else PF.go(to); };
PF.acts.back = () => history.length > 1 ? history.back() : PF.go('#/home');

/* ================= HOME ================= */
PF.state.period = PF.state.period || 'w';
const C = () => PF.charts;
const rangeLbl = r => r.start === r.end ? PF.short(r.end) : `${PF.short(r.start)} – ${PF.short(r.end)}`;
const sgn = k => (k < 0 ? '−' : '+') + fmt(Math.abs(k));
const TAG = { critical: ['▲', 'Act now'], warn: ['●', 'Watch'], info: ['◆', 'Note'] };
const mini = (vals, cls) => { const mx = Math.max(1, ...vals); return `<div class="mini" aria-hidden="true">${vals.map(v => `<i class="${cls}" style="height:${Math.max(5, v / mx * 100)}%"></i>`).join('')}</div>`; };
PF.acts.period = el => { PF.state.period = el.dataset.p; PF._noCount = true; PF.render(); };
PF.routes.home = async () => {
  const per = PF.state.period;
  const [h, ins, cf, an, rc] = await Promise.all([PF.get('/api/reports/home'), PF.get('/api/reports/insights'), PF.get('/api/reports/cashflow?period=' + per), PF.get('/api/reports/analytics'), PF.get('/api/recurring')]);
  PF._rcHome = PF._rc = rc.items;
  const cfd = per === 'd' ? cf : await PF.get('/api/reports/cashflow?period=d');
  const me = PF.state.me, cash = h.cash_kobo, m = h.month, runway = h.runway_weeks, B = cf.buckets;
  const change = cash - cf.start_balance_kobo, cp = cf.start_balance_kobo > 0 ? Math.round(change * 100 / cf.start_balance_kobo) : null;
  const perName = { d: 'last 30 days', w: 'last 12 weeks', m: 'last 12 months', y: 'all years' }[per];
  const pos = h.accounts.filter(a => a.balance_kobo > 0), tot = pos.reduce((x, a) => x + a.balance_kobo, 0) || 1;
  const COL = ['var(--lime)', 'var(--ice)', 'var(--violet)', 'var(--amber)', 'var(--coral)'];
  const split = pos.length ? `<div class="split" role="img" aria-label="How your money is spread across accounts">${pos.map((a, i) => `<i style="flex:${a.balance_kobo};background:${COL[i % 5]}"></i>`).join('')}</div>
    <div class="splitlg">${pos.map((a, i) => `<div><span class="sw" style="background:${COL[i % 5]}"></span><span class="nm">${esc(a.name)}</span><b class="mono">${compact(a.balance_kobo)}</b><span class="mono xs muted">${Math.round(a.balance_kobo * 100 / tot)}%</span></div>`).join('')}</div>` : '';
  const T = cf.totals, P = cf.previous;
  const cell = (l, v, d, cls) => `<div class="cell"><span class="lbl">${l}</span><b class="mono ${cls || ''}">${v}</b>${d}</div>`;
  const bal = h.has_data && B.length > 1 ? `<section class="mod bal" aria-labelledby="bl">
      <div class="mod-h"><span class="lbl" id="bl">Available balance · NGN</span>${C().period(per, 'period', cf.available)}</div>
      <div class="fig" id="hero-amt" aria-live="polite">${PF.fmt0(cash)}</div>
      <div class="figsub"><span class="chg ${change < 0 ? 'neg' : ''}">${change >= 0 ? '▲' : '▼'} ${fmt(Math.abs(change))}${cp !== null && Math.abs(cp) <= 300 ? ` (${Math.abs(cp)}%)` : ''} over the ${perName}</span>
        <span class="muted">${runway ? `Covers about <b>${runway >= 52 ? 'a year' : runway.toFixed(1) + ' weeks'}</b> of spending` : 'Add some costs to see how long it lasts'}</span></div>
      <div class="tl" id="tl"></div>
      <div class="cells">${cell('Cash in', fmt(T.in_kobo), P ? C().delta(T.in_kobo, P.in_kobo, true) : '', 'in')}${cell('Cash out', fmt(T.out_kobo), P ? C().delta(T.out_kobo, P.out_kobo, false) : '', 'out')}${cell('Net movement', sgn(T.net_kobo), P ? C().delta(T.net_kobo, P.net_kobo, true) : '', T.net_kobo < 0 ? 'out' : '')}</div>
      <div class="fine-l mono">Cash in and out include payments received and made on credit. Transfers between your accounts are left out.</div>${split}</section>`
    : `<section class="mod bal empty-mod"><div class="mod-h"><span class="lbl">Available balance · NGN</span></div><div class="fig muted" id="hero-amt">${PF.fmt0(cash)}</div>
      <p class="lead">No activity yet. Record your first sale and this space fills with your balance history, where your money sits, and warnings before cash runs short.</p>${PF.can('write') ? '<button class="btn" data-act="add" data-type="sold">＋ Record a sale</button>' : ''}</section>`;
  const prevCost = Math.max(m.prev_income_kobo - m.prev_profit_kobo, 0), ot = h.owed_to_you, yo = h.you_owe, ag = an.receivables;
  const perf = (pc, cls, label, val, dl, spark, note, to, tag) => `<button class="mod perf ${pc}" data-act="goto" data-to="${to}" aria-label="${label}, open the entries"><div class="mod-h"><span class="lbl">${label}</span><span class="go">${tag} →</span></div><b class="mono pv ${cls}">${val}</b><div class="pd">${dl}</div>${spark}<div class="xs muted pn">${note}</div></button>`;
  const sales = h.has_data ? perf('sal', 'in', 'Sales · 30 days', fmt(m.income_kobo), C().delta(m.income_kobo, m.prev_income_kobo, true), mini(cfd.buckets.map(r => r.in_kobo), 'in'), 'Bars: cash received each day', '#/money?tab=activity&f=in', 'Sales') : '';
  const costs = h.has_data ? perf('cst', 'out', 'Costs · 30 days', fmt(m.cost_kobo), C().delta(m.cost_kobo, prevCost, false), mini(cfd.buckets.map(r => r.out_kobo), 'out'), 'Bars: cash paid out each day', '#/money?tab=activity&f=out', 'Costs') : '';
  const credit = h.has_data ? `<button class="mod perf crd" data-act="goto" data-to="#/money?tab=owed" aria-label="Customer credit, open the list"><div class="mod-h"><span class="lbl">Customer credit</span><span class="go">Who owes →</span></div><b class="mono pv">${fmt(ot.total)}</b><div class="pd">${ot.overdue ? `<span class="dl bd">▲ ${compact(ot.overdue)} LATE</span>` : '<span class="dl gd">● NONE LATE</span>'}</div>
      ${ot.total ? `<div class="agebar thin">${['not_due', 'd1_30', 'd31_60', 'd61'].map((k, i) => ag.buckets[k].kobo ? `<i class="a${i}" style="flex:${ag.buckets[k].kobo}"></i>` : '').join('')}</div>` : '<div class="mini ghost"></div>'}
      <div class="xs muted pn">${ot.count ? `${ot.count} open invoice${ot.count > 1 ? 's' : ''} · you owe suppliers ${compact(yo.total)}${yo.overdue ? ` (${compact(yo.overdue)} overdue)` : ''}` : 'Nobody owes you'}</div></button>` : '';
  const H = an.health;
  const health = h.has_data ? `<section class="mod hlt" aria-labelledby="hh"><div class="mod-h"><span class="lbl" id="hh">Financial health</span><span class="lbl muted">Rules-based</span></div>
      ${H.available ? `<div class="hring">${C().ring(H.score, H.band)}<div><b class="band">${H.band}</b><p class="xs muted">${H.parts.length} measures from your own records</p></div></div>
      ${H.parts.map(p => `<div class="hp"><div class="hp-h"><span>${esc(p.label)}</span><b class="mono">${p.points}<i>/${p.max}</i></b></div><div class="bar ${p.points / p.max < .5 ? 'hot' : ''}"><i style="width:${p.points / p.max * 100}%"></i></div><div class="xs muted">${esc(p.value)}</div></div>`).join('')}
      <details class="how"><summary>How is this calculated?</summary><ul>${H.parts.map(p => `<li><b>${esc(p.label)}</b> (${p.max} points): ${esc(p.rule)}</li>`).join('')}</ul><p class="xs muted">${esc(H.method)}</p></details>`
      : `<p class="muted sm" style="margin:6px 0 10px">${esc(H.reason)}</p>${H.parts.length ? H.parts.map(p => `<div class="hp"><div class="hp-h"><span>${esc(p.label)}</span><b class="mono">${p.points}<i>/${p.max}</i></b></div><div class="xs muted">${esc(p.value)}</div></div>`).join('') : ''}`}</section>` : '';
  const todo = [];
  if (h.needs_close && (PF.can('write') || PF.can('till'))) todo.push(`<details class="ins" open><summary><span class="tag t-info">◆ To do</span><b>Count the till and close the day</b></summary><p>Takes a minute and catches missing money early.</p><button class="go" data-act="close-day">Start →</button></details>`);
  const items = ins.slice(0, 5).map((f, i) => { const t = TAG[f.level] || TAG.info; return `<details class="ins" ${i === 0 && !todo.length ? 'open' : ''}><summary><span class="tag t-${f.level}">${t[0]} ${t[1]}</span><b>${esc(f.title)}</b></summary><p>${esc(f.body)}</p>${f.action ? `<button class="go" data-act="goto" data-to="${esc(f.action.route)}">${esc(f.action.label)} →</button>` : ''}</details>`; });
  const insights = h.has_data ? `<section class="mod insm" aria-labelledby="in"><div class="mod-h"><span class="lbl" id="in">Financial intelligence</span><span class="lbl muted">${ins.length} FOUND · FROM YOUR BOOKS</span></div>
      ${todo.concat(items).join('') || '<p class="muted sm" style="padding:6px 0">Nothing needs attention. Your books are checked every time you open the app.</p>'}${ins.length > 5 ? `<button class="link" data-act="goto" data-to="#/reports?tab=insights">All ${ins.length} insights →</button>` : ''}</section>` : '';
  const recent = h.recent.length ? `<section class="mod rec" aria-labelledby="rc"><div class="mod-h"><span class="lbl" id="rc">Recent activity</span><button class="link" data-act="goto" data-to="#/money">All →</button></div>${h.recent.map(PF.txnRow).join('')}</section>` : '';
  PF.after = () => {
    if (!PF._noCount) PF.countUp(document.getElementById('hero-amt'), cash, PF.fmt0); PF._noCount = false;
    const el = document.getElementById('tl'); if (!el) return;
    C().line(el, B, { id: 'bal', label: 'Total money across your accounts', val: r => r.balance_kobo, start: cf.start_balance_kobo, startLabel: 'PERIOD START',
      tip: r => `<b class="mono">${rangeLbl(r).toUpperCase()}</b><br>Balance <b class="mono">${fmt(r.balance_kobo)}</b><br><span class="mono in">IN ${fmt(r.in_kobo)}</span><br><span class="mono out">OUT ${fmt(r.out_kobo)}</span><br><span class="mono">NET ${sgn(r.net_kobo)}</span>` });
  };
  const bell = ins.filter(f => f.level !== 'info').length, now = new Date();
  const today = now.toLocaleDateString('en-NG', { weekday: 'short', day: '2-digit', month: 'short', year: 'numeric' }).toUpperCase().replace(/,/g, '');
  const qk = PF.can('write') ? `<div class="qk"><button class="btn sm" data-act="add" data-type="sold">＋ Sale</button><button class="btn sm sec" data-act="add" data-type="spent">Cost</button><button class="btn sm sec" data-act="add" data-type="owed_me">On credit</button><button class="btn sm sec" data-act="goto" data-to="#/products">📦 Stock</button><button class="btn sm sec" data-act="brief">☀ Brief</button><button class="btn sm sec" data-act="say">✍ Say it</button><button class="btn sm sec" data-act="goto" data-to="#/assistant">🤖 Assistant<span id="asst-n"></span></button></div>` : `<div class="qk"><button class="btn sm sec" data-act="brief">☀ Brief</button></div>`;
  return `<header class="topbar"><div><div class="lbl">${today} · LAGOS</div><h1 class="greet">${greet()}, ${esc(first(me.name))}.</h1></div>
    <div class="top-r"><button class="chipbtn" data-act="cmd" aria-label="Search and commands"><span class="srch">${PF.icon('search')}</span><span class="hide-m">Search</span><kbd class="mono hide-m">⌘K</kbd></button>
    <button class="iconbtn" data-act="goto" data-to="#/reports?tab=insights" aria-label="Insights, ${bell} needing attention">${PF.icon('bell')}${bell ? `<span class="badge mono">${bell}</span>` : ''}</button>
    <button data-act="settings" aria-label="Settings and profile">${PF.avatar(me.name, 40)}</button></div></header>
    <div class="strip"><span class="live"><i></i>LIVE</span><span class="lbl">NGN · BOOKS READ ${now.toLocaleTimeString('en-NG', { hour: '2-digit', minute: '2-digit' })} · ${h.recent.length ? 'LAST ENTRY ' + PF.short(h.recent[0].date).toUpperCase() : 'NO ENTRIES YET'}</span>${qk}</div>
    <div class="dash">${bal}${health}${sales}${costs}${credit}${h.has_data || rc.items.length ? PF.upcomingModule(rc.items) : ''}${insights}${recent}</div>`;
};

PF.acts['close-day'] = async () => {
  const accts = PF.state.meta.accounts.filter(a => a.kind === 'cash' && a.active);
  const a = accts[0]; if (!a) return PF.toast('Add a cash account first.', { bad: true });
  const { expected_kobo } = await PF.get('/api/close/expected?account_id=' + a.id);
  PF.keypad({ title: 'Count the till', sub: `Count the notes and coins in ${a.name}`, cta: 'Check', onDone: async k => {
    const r = await PF.post('/api/close', { account_id: a.id, counted_kobo: k });
    const d = r.difference_kobo;
    PF.setSheet(`<div class="head"><h2>${d === 0 ? 'Spot on 🎉' : d > 0 ? 'A little extra' : 'Cash is short'}</h2><button class="x" data-act="close">×</button></div>
      <div class="card" style="text-align:center"><p class="muted sm">The app expected</p><div class="big-n num">${fmt(r.expected_kobo)}</div><p class="muted sm" style="margin-top:10px">You counted</p><div class="big-n num">${fmt(r.counted_kobo)}</div>${d ? `<p class="${d > 0 ? 'in' : 'out'} b" style="margin-top:12px">${d > 0 ? 'Over' : 'Short'} by ${fmt(Math.abs(d))}</p><p class="muted sm" style="margin-top:6px">Check today's entries for a missing sale or an unrecorded cost.</p>` : '<p class="in b" style="margin-top:12px">Everything matches.</p>'}</div><button class="btn block" data-act="close">Done</button>`);
    PF.render();
  } });
};

/* ================= MONEY ================= */
PF.routes.money = async (r) => {
  const tab = r.q.tab || 'activity', f = r.q.f || 'all', month = r.q.m || thisMonth(), qtxt = r.q.s || '';
  const seg = `<div class="seg">${[['activity', 'Activity'], ['owed', 'Owed to you'], ['owe', 'You owe']].map(([k, l]) => `<button class="${tab === k ? 'on' : ''}" data-act="goto" data-to="#/money?tab=${k}">${l}</button>`).join('')}</div>`;
  let body = '';
  if (tab === 'activity' || tab === 'in' || tab === 'out' || tab === 'unsorted') {
    const kindQ = tab === 'in' ? '&kind=in' : tab === 'out' ? '&kind=out' : f === 'in' ? '&kind=in' : f === 'out' ? '&kind=out' : '';
    const uns = tab === 'unsorted' || f === 'unsorted' ? '&unsorted=true' : '';
    const rows = await PF.get(`/api/txns?month=${month}${kindQ}${uns}${qtxt ? '&q=' + encodeURIComponent(qtxt) : ''}`);
    PF._txns = Object.fromEntries(rows.map(t => [t.id, t]));
    const inn = rows.filter(t => t.kind === 'in').reduce((a, t) => a + t.amount_kobo, 0), out = rows.filter(t => t.kind === 'out').reduce((a, t) => a + t.amount_kobo, 0);
    const days = {}; rows.forEach(t => (days[t.date] = days[t.date] || []).push(t));
    const cur = f === 'all' && tab === 'activity' ? 'all' : tab === 'unsorted' ? 'unsorted' : (tab === 'in' || tab === 'out' ? tab : f);
    body = `<div class="search">${PF.icon('search')}<input class="inp" id="q" placeholder="Search entries" value="${esc(qtxt)}" data-act-input="money-search"></div>
      <div class="chips scroll" style="margin-bottom:12px">${[['all', 'Everything'], ['in', 'Money in'], ['out', 'Money out'], ['unsorted', 'Not sorted']].map(([k, l]) => `<button class="chip ${cur === k ? 'on' : ''}" data-act="goto" data-to="#/money?tab=activity&f=${k}&m=${month}">${l}</button>`).join('')}</div>
      <div style="display:flex;align-items:center;justify-content:space-between;margin:2px 0 8px"><button class="x" data-act="goto" data-to="#/money?tab=activity&f=${cur}&m=${shiftMonth(month, -1)}" aria-label="Earlier month">‹</button><b>${monthLabel(month)}</b><button class="x" ${month >= thisMonth() ? 'disabled style="opacity:.3"' : `data-act="goto" data-to="#/money?tab=activity&f=${cur}&m=${shiftMonth(month, 1)}"`} aria-label="Later month">›</button></div>
      <div class="grid2" style="margin-bottom:6px"><div class="stat"><small>Money in</small><b class="num in">${fmt(inn)}</b></div><div class="stat"><small>Money out</small><b class="num out">${fmt(out)}</b></div></div>
      ${rows.length ? Object.keys(days).map(d => { const n = days[d].reduce((a, t) => a + (t.kind === 'in' ? t.amount_kobo : t.kind === 'out' ? -t.amount_kobo : 0), 0); return `<div class="day"><span>${PF.day(d)}</span><span class="num">${fmt(n, { plus: true })}</span></div><div class="card" style="padding:4px 14px;margin-bottom:6px">${days[d].map(PF.txnRow).join('')}</div>`; }).join('') : PF.empty('🧾', 'Nothing here yet', 'Tap + to record a sale or a cost.')}`;
  } else {
    const kind = tab === 'owed' ? 'receivable' : 'payable';
    const rows = await PF.get(`/api/invoices?kind=${kind}&status=open`);
    const tot = rows.reduce((a, v) => a + v.open_kobo, 0), late = rows.filter(v => v.status === 'overdue').reduce((a, v) => a + v.open_kobo, 0);
    body = `<div class="grid2" style="margin-bottom:12px"><div class="stat"><small>${kind === 'receivable' ? 'Total owed to you' : 'Total you owe'}</small><b class="num">${fmt(tot)}</b></div><div class="stat ${late ? 'warnc' : ''}"><small>Past due date</small><b class="num ${late ? 'warn' : ''}">${fmt(late)}</b></div></div>
      ${rows.length ? `<div class="card" style="padding:4px 14px">${rows.sort((a, b) => a.due_date.localeCompare(b.due_date)).map(v => `<button class="row" data-act="goto" data-to="#/party/${v.party_id}"><div class="bub">🧾</div><div style="min-width:0"><div class="t">${esc(v.party)}</div><div class="s">${v.number} · ${v.status === 'overdue' ? `${v.days_overdue} days late` : 'due ' + PF.short(v.due_date)}</div></div><div class="a num">${fmt(v.open_kobo)}<div><span class="pill ${v.status === 'overdue' ? 'bad' : v.status === 'partial' ? 'info' : ''}">${v.status === 'overdue' ? 'Late' : v.status === 'partial' ? 'Part paid' : 'Open'}</span></div></div></button>`).join('')}</div>` : PF.empty('🎉', kind === 'receivable' ? 'Nobody owes you' : 'You owe nobody', 'Credit sales and bills will show up here.')}`;
  }
  return `<div class="page-title-row"><div class="page-title">Money</div>${PF.can('write') ? '<div style="display:flex;gap:6px"><button class="btn sm sec" data-act="import">🏦 Import</button><button class="btn sm sec" data-act="reconcile">✔ Bank check</button></div>' : ''}</div>${seg}${body}`;
};
document.addEventListener('input', e => {
  if (e.target.dataset?.actInput === 'money-search') { clearTimeout(PF._mst); PF._mst = setTimeout(() => { const r = PF.parseHash(); const p = new URLSearchParams(r.q); p.set('s', e.target.value); history.replaceState(null, '', `#/money?${p}`); PF.render().then(() => { const i = document.getElementById('q'); if (i) { i.focus(); i.setSelectionRange(i.value.length, i.value.length); } }); }, 300); }
  if (e.target.dataset?.actInput === 'people-search') { const v = e.target.value.toLowerCase(); document.querySelectorAll('[data-pname]').forEach(el => el.style.display = el.dataset.pname.includes(v) ? '' : 'none'); }
});
PF.acts.txn = el => {
  const t = PF._txns?.[el.dataset.id] || PF._recent?.[el.dataset.id]; if (!t) return;
  const who = t.kind === 'transfer' ? `${t.account} → ${t.to_account}` : t.account;
  PF.sheet(`<div class="head"><h2>${esc(t.category)}</h2><button class="x" data-act="close">×</button></div>
    <div class="card" style="text-align:center"><div class="bub ${t.kind === 'in' ? 'in' : t.kind === 'out' ? 'out' : 'tr'}" style="margin:0 auto 8px;width:56px;height:56px;font-size:28px">${t.icon}</div><div class="big-n num ${t.kind === 'in' ? 'in' : t.kind === 'out' ? 'out' : ''}">${fmt(t.amount_kobo)}</div><div class="muted sm">${t.kind === 'in' ? 'Money in' : t.kind === 'out' ? 'Money out' : 'Moved between accounts'} · ${PF.day(t.date)}</div></div>
    <div class="card"><div class="kv"><span class="muted">Account</span><b>${esc(who)}</b></div>${t.party ? `<div class="kv"><span class="muted">Person</span><b>${esc(t.party)}</b></div>` : ''}${t.note ? `<div class="kv"><span class="muted">Note</span><b>${esc(t.note)}</b></div>` : ''}</div>
    ${PF.can('write') && !t.category_id && t.kind !== 'transfer' ? `<div class="card"><h3 style="margin-bottom:10px">Sort this entry</h3><div class="chips">${PF.state.meta.categories.filter(c => c.active && (t.kind === 'in' ? c.kind !== 'expense' : c.kind !== 'income')).map(c => `<button class="chip" data-act="sort" data-id="${t.id}" data-cat="${c.id}">${c.icon} ${esc(c.name)}</button>`).join('')}</div></div>` : ''}
    ${PF.can('write') ? `<button class="btn danger block" data-act="void" data-id="${t.id}">Undo this entry</button><p class="fine">Undoing removes it from your books. It stays in the history log.</p>` : ''}`);
};
PF.acts.sort = async el => { try { await PF.put(`/api/txns/${el.dataset.id}/category`, { category_id: +el.dataset.cat }); PF.closeSheet(); PF.toast('Sorted'); PF.render(); } catch (e) { PF.toast(e.message, { bad: true }); } };
PF.acts.void = async el => { try { await PF.del(`/api/txns/${el.dataset.id}`); PF.closeSheet(); PF.toast('Entry undone'); PF.render(); } catch (e) { PF.toast(e.message, { bad: true }); } };

/* ================= PEOPLE ================= */
PF.routes.people = async r => {
  const tab = r.q.tab || 'customers', owing = r.q.owing === '1';
  const all = await PF.get('/api/parties'); PF._parties = all;
  const kind = tab === 'suppliers' ? 'supplier' : 'customer';
  PF._sc = {}; try { (await PF.get('/api/scores?kind=' + kind)).items.forEach(x => PF._sc[x.party_id] = x); } catch { }
  let rows = all.filter(p => p.kind === kind);
  if (owing) rows = rows.filter(p => p.owed_kobo > 0);
  rows.sort((a, b) => b.owed_kobo - a.owed_kobo || a.name.localeCompare(b.name));
  const tot = all.filter(p => p.kind === kind).reduce((a, p) => a + p.owed_kobo, 0);
  return `<div class="page-title" style="display:flex;justify-content:space-between;align-items:center">People ${PF.can('write') ? `<button class="btn sm" data-act="new-party" data-kind="${kind}">+ New</button>` : ''}</div>
    <div class="seg">${[['customers', 'Customers'], ['suppliers', 'Suppliers']].map(([k, l]) => `<button class="${tab === k ? 'on' : ''}" data-act="goto" data-to="#/people?tab=${k}">${l}</button>`).join('')}</div>
    ${kind === 'customer' && tot > 0 ? '<button class="btn sm sec" data-act="chase" style="margin-bottom:10px">💬 Chase late payments</button>' : ''}<div class="card" style="display:flex;justify-content:space-between;align-items:center"><div><small class="muted b">${kind === 'customer' ? 'Customers owe you' : 'You owe suppliers'}</small><div class="big-n num">${fmt(tot)}</div></div><button class="chip ${owing ? 'on' : ''}" data-act="goto" data-to="#/people?tab=${tab}${owing ? '' : '&owing=1'}">Owing only</button></div>
    <div class="search">${PF.icon('search')}<input class="inp" placeholder="Search ${kind === 'customer' ? 'customers' : 'suppliers'}" data-act-input="people-search"></div>
    ${rows.length ? `<div class="card" style="padding:4px 14px">${rows.map(p => `<button class="row" data-pname="${esc(p.name.toLowerCase())}" data-act="goto" data-to="#/party/${p.id}" style="grid-template-columns:44px minmax(0,1fr) auto">${PF.avatar(p.name)}<div style="min-width:0"><div class="t">${esc(p.name)}</div><div class="s">${p.days_overdue ? `<span class="warn b">${p.days_overdue} days late</span>` : p.owed_kobo ? 'Not due yet' : kind === 'customer' ? 'All paid up' : 'Nothing owed'}${PF.scoreTag ? PF.scoreTag(p.id) : ''}</div></div><div class="a num ${p.days_overdue ? 'warn' : ''}">${p.owed_kobo ? fmt(p.owed_kobo) : '<span class="muted">–</span>'}</div></button>`).join('')}</div>` : PF.empty(kind === 'customer' ? '🤝' : '🚚', owing ? 'Nobody owing here' : `No ${kind}s yet`, owing ? '' : 'Add the people you sell to or buy from.')}`;
};
PF.acts['new-party'] = el => {
  const kind = el.dataset.kind;
  PF.sheet(partyForm({ kind }, 'New ' + kind));
};
const partyForm = (p, title) => `<div class="head"><h2>${title}</h2><button class="x" data-act="close">×</button></div>
  <label class="field"><span>Name</span><input class="inp" id="pf-name" value="${esc(p.name || '')}" placeholder="e.g. Mama Joy Canteen" autocomplete="off"></label>
  <label class="field"><span>Phone (for WhatsApp reminders)</span><input class="inp" id="pf-phone" inputmode="tel" value="${esc(p.phone || '')}" placeholder="0803 000 0000"></label>
  ${p.kind === 'customer' ? `<label class="field"><span>Most they may owe you at once (₦, leave empty for no limit)</span><input class="inp" id="pf-limit" inputmode="numeric" value="${p.credit_limit_kobo ? p.credit_limit_kobo / 100 : ''}" placeholder="e.g. 200000"></label>` : ''}
  <div class="err" id="pf-err"></div><button class="btn block" data-act="save-party" data-id="${p.id || ''}" data-kind="${p.kind}">Save</button>`;
PF.acts['save-party'] = async el => {
  const body = { name: document.getElementById('pf-name').value, kind: el.dataset.kind, phone: document.getElementById('pf-phone').value, credit_limit_kobo: PF.kobo(document.getElementById('pf-limit')?.value || 0) };
  try {
    if (el.dataset.id) await PF.put('/api/parties/' + el.dataset.id, body); else { const r = await PF.post('/api/parties', body); if (PF._afterParty) { const f = PF._afterParty; PF._afterParty = null; PF.closeSheet(); return f(r); } }
    PF.closeSheet(); PF.toast('Saved'); PF.render();
  } catch (e) { document.getElementById('pf-err').textContent = e.message; }
};

PF.routes.party = async r => {
  const d = await PF.get('/api/parties/' + r.id), p = d.party, cust = p.kind === 'customer';
  PF._party = d; PF._recent = Object.fromEntries(d.txns.map(t => [t.id, t]));
  const open = d.invoices.filter(i => i.open_kobo > 0), late = open.filter(i => i.status === 'overdue');
  const lim = p.credit_limit_kobo, used = lim ? Math.min(100, d.owed_kobo * 100 / lim) : 0;
  const actions = `<div class="grid2" style="margin-bottom:14px">
    ${d.owed_kobo > 0 && PF.can('write') ? `<button class="btn" data-act="pay-party">${cust ? 'Record payment' : 'Pay supplier'}</button>` : ''}
    ${cust && d.owed_kobo > 0 ? `<button class="btn ghost" data-act="remind">Send reminder</button>` : ''}
    ${PF.can('write') ? `<button class="btn ghost" data-act="add" data-type="${cust ? 'owed_me' : 'i_owe'}" data-party="${p.id}">${cust ? 'Sell on credit' : 'Add a bill'}</button>` : ''}
    ${PF.can('read') ? `<button class="btn ghost" data-act="statement" data-id="${p.id}">📄 Statement of account</button>` : ''}</div>`;
  return `<div style="padding:16px 0 4px"><button class="link" data-act="back">‹ Back</button></div>
    <div style="display:flex;gap:14px;align-items:center;margin:8px 0 16px">${PF.avatar(p.name, 58)}<div style="min-width:0"><h1 style="font-size:23px;font-weight:800;letter-spacing:-.03em">${esc(p.name)}</h1><div class="muted sm">${cust ? 'Customer' : 'Supplier'}${p.phone ? ' · ' + esc(p.phone) : ''}</div></div>${PF.can('write') ? `<button class="x" style="margin-left:auto" data-act="edit-party" aria-label="Edit">✎</button>` : ''}</div>
    <div class="card"><small class="muted b">${cust ? 'Owes you' : 'You owe'}</small><div class="big-n num ${late.length ? 'warn' : ''}">${fmt(d.owed_kobo)}</div>
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">${late.length ? `<span class="pill bad">${late.length} late · ${Math.max(...late.map(i => i.days_overdue))} days</span>` : d.owed_kobo ? '<span class="pill good">Nothing late</span>' : '<span class="pill good">All paid up</span>'}${d.avg_days_to_pay !== null ? `<span class="pill info">Pays in about ${d.avg_days_to_pay} days</span>` : ''}<span class="pill">Total ${compact(d.lifetime_kobo)}</span></div>
      ${lim ? `<div style="margin-top:14px"><div class="kv" style="border:0;padding:0 0 6px"><span class="muted sm">Credit limit ${fmt(lim)}</span><b class="sm">${Math.round(used)}% used</b></div><div class="bar ${used > 80 ? 'hot' : ''}"><i style="width:${used}%"></i></div></div>` : ''}</div>
    ${actions}
    ${open.length ? `<div class="card"><h3 style="margin-bottom:6px">Open ${cust ? 'invoices' : 'bills'}</h3>${open.map(i => `<div class="row" style="grid-template-columns:44px minmax(0,1fr) auto"><div class="bub">🧾</div><div><div class="t">${i.number}${i.note ? ' · ' + esc(i.note) : ''}</div><div class="s">${i.status === 'overdue' ? `<span class="crit b">${i.days_overdue} days late</span>` : 'due ' + PF.short(i.due_date)} · of ${fmt(i.total_kobo)}</div></div><div class="a num">${fmt(i.open_kobo)}<br><button class="link xs" data-act="inv-print" data-id="${i.id}" aria-label="Print or share ${esc(i.number)}">Print / send</button></div></div>`).join('')}</div>` : ''}
    <div class="card"><h3 style="margin-bottom:6px">History</h3>${d.txns.length || d.invoices.length ? [...d.invoices.map(i => ({ k: 'i', date: i.issue_date, i })), ...d.txns.map(t => ({ k: 't', date: t.date, t }))].sort((a, b) => b.date.localeCompare(a.date)).slice(0, 40).map(x => x.k === 't' ? PF.txnRow(x.t) : `<div class="row" style="grid-template-columns:44px minmax(0,1fr) auto"><div class="bub tr">📄</div><div><div class="t">${x.i.number} ${cust ? 'sale' : 'bill'}</div><div class="s">${PF.day(x.i.issue_date)}${x.i.note ? ' · ' + esc(x.i.note) : ''}</div></div><div class="a num">${fmt(x.i.total_kobo)}</div></div>`).join('') : PF.empty('📭', 'No history yet', '')}</div>`;
};
PF.acts['edit-party'] = () => PF.sheet(partyForm({ ...PF._party.party }, 'Edit details').replace('data-act="save-party" data-id=""', `data-act="save-party" data-id="${PF._party.party.id}"`));
PF.acts.remind = () => {
  const d = PF._party, p = d.party, open = d.invoices.filter(i => i.open_kobo > 0 && i.status === 'overdue'), amt = open.length ? open.reduce((a, i) => a + i.open_kobo, 0) : d.owed_kobo;
  const msg = `Hello ${p.name.split(' ')[0]}, this is a friendly reminder from ${biz()}. ${fmt(amt)} is ${open.length ? 'now due' : 'outstanding'}. Please let us know when you can pay. Thank you!`;
  let ph = (p.phone || '').replace(/[^\d+]/g, ''); if (ph.startsWith('0')) ph = '234' + ph.slice(1); ph = ph.replace('+', '');
  PF.sheet(`<div class="head"><h2>Reminder</h2><button class="x" data-act="close">×</button></div><p class="muted sm" style="margin-bottom:10px">You decide when it is sent. Edit the words if you like.</p><textarea class="inp" id="rem" rows="5">${esc(msg)}</textarea>
    <div style="display:grid;gap:10px;margin-top:14px">${ph ? `<button class="btn" data-act="wa" data-ph="${ph}">Open WhatsApp</button>` : '<p class="muted sm">Add a phone number to send on WhatsApp.</p>'}<button class="btn ghost" data-act="copy-rem">Copy message</button></div>`);
};
PF.acts.wa = el => window.open(`https://wa.me/${el.dataset.ph}?text=${encodeURIComponent(document.getElementById('rem').value)}`, '_blank', 'noopener');
PF.acts['copy-rem'] = async () => { try { await navigator.clipboard.writeText(document.getElementById('rem').value); PF.toast('Copied'); } catch { PF.toast('Select the text and copy it', { bad: true }); } };
PF.acts['pay-party'] = () => { const d = PF._party; PF.add.start(d.party.kind === 'customer' ? 'got_paid' : 'i_paid', { party: d.party, owed: d.owed_kobo }); };

/* ================= REPORTS ================= */
PF.routes.reports = async r => {
  const tab = r.q.tab || 'report', month = r.q.m || thisMonth();
  const seg = `<div class="seg">${[['report', 'Report'], ['analytics', 'Analytics'], ['insights', 'Insights']].map(([k, l]) => `<button class="${tab === k ? 'on' : ''}" data-act="goto" data-to="#/reports?tab=${k}">${l}</button>`).join('')}</div>`;
  if (tab === 'analytics') {
    const per = PF.state.aper || 'w';
    const [a, cf] = await Promise.all([PF.get('/api/reports/analytics'), PF.get('/api/reports/cashflow?period=' + per)]);
    const T = cf.totals, P = cf.previous, ch = C();
    PF._an = { a, cf };
    const sg = k => (k < 0 ? '−' : '+') + fmt(Math.abs(k));
    const strip = `<div class="cells">${[['Cash in', fmt(T.in_kobo), P ? ch.delta(T.in_kobo, P.in_kobo, true) : '', 'in'], ['Cash out', fmt(T.out_kobo), P ? ch.delta(T.out_kobo, P.out_kobo, false) : '', 'out'], ['Net cashflow', sg(T.net_kobo), P ? ch.delta(T.net_kobo, P.net_kobo, true) : '', T.net_kobo < 0 ? 'out' : '']].map(([l, v, d, c]) => `<div class="cell"><span class="lbl">${l}</span><b class="mono ${c}">${v}</b>${d}</div>`).join('')}</div>`;
    const pj = a.projection;
    const accs = a.accounts.filter(x => x.balance_kobo !== 0 || x.in_kobo || x.out_kobo), mxA = Math.max(1, ...accs.map(x => Math.abs(x.balance_kobo)));
    const st = a.activity.stats;
    PF.after = () => {
      ch.flowbars(document.getElementById('an-cf'), cf.buckets, { tip: r => `<b class="mono">${rangeLbl(r).toUpperCase()}</b><br><span class="mono in">IN ${fmt(r.in_kobo)}</span><br><span class="mono out">OUT ${fmt(r.out_kobo)}</span><br><span class="mono">NET ${sg(r.net_kobo)}</span>` });
      if (pj.available) ch.projection(document.getElementById('an-pj'), pj);
      if (a.flow.income_kobo || a.flow.cost_kobo) ch.sankey(document.getElementById('an-sk'), a.flow);
      ch.heat(document.getElementById('an-hm'), a);
    };
    return `<div class="page-title-row"><div class="page-title">Reports</div><div style="display:flex;gap:6px"><a class="btn sm sec" href="#/whatif">What if…?</a><a class="btn sm" href="#/ask">💬 Ask</a></div></div>${seg}<div class="agrid">
      <section class="mod wide"><div class="mod-h"><span class="lbl">Cashflow</span>${ch.period(per, 'aper', cf.available)}</div>${strip}<div class="tl" id="an-cf"></div><div class="legend-i mono"><span><i class="in"></i>CASH IN</span><span><i class="out"></i>CASH OUT</span><span class="muted">vs the period before</span></div></section>
      <section class="mod"><div class="mod-h"><span class="lbl">Cash projection · 8 weeks</span></div>${pj.available ? `<div class="tl" id="an-pj"></div><p class="xs muted">${esc(pj.basis)}</p><div class="kv"><span class="muted sm">Average weekly net</span><b class="mono ${pj.avg_weekly_net_kobo < 0 ? 'out' : 'in'}">${(pj.avg_weekly_net_kobo < 0 ? '−' : '+') + PF.fmt0(Math.abs(pj.avg_weekly_net_kobo))}</b></div>${pj.cash_runs_out_on ? `<div class="kv"><span class="muted sm">At this pace cash would run out around</span><b class="mono out">${PF.short(pj.cash_runs_out_on)}</b></div>` : ''}` : `<p class="muted sm">${esc(pj.reason)}</p>`}</section>
      <section class="mod"><div class="mod-h"><span class="lbl">Money flow · 30 days</span></div>${a.flow.income_kobo || a.flow.cost_kobo ? '<div class="tl" id="an-sk"></div>' : '<p class="muted sm">No sales or costs in the last 30 days.</p>'}<p class="xs muted">Sales and costs are counted when billed, so this can differ from cash movement.</p></section>
      <section class="mod"><div class="mod-h"><span class="lbl">Costs by category · vs previous 30 days</span></div>${a.cost_by_category.length ? ch.compare(a.cost_by_category.map(r => ({ ...r, cls: 'out', goodUp: false }))) : '<p class="muted sm">No costs yet.</p>'}<div class="legend-i mono"><span><i class="out"></i>THIS PERIOD</span><span><i class="pv"></i>PREVIOUS</span></div></section>
      <section class="mod"><div class="mod-h"><span class="lbl">Income by category · vs previous 30 days</span></div>${a.income_by_category.length ? ch.compare(a.income_by_category.map(r => ({ ...r, cls: 'in', goodUp: true }))) : '<p class="muted sm">No sales yet.</p>'}</section>
      <section class="mod"><div class="mod-h"><span class="lbl">Receivables and payables</span></div>${ch.ageing(a.receivables, 'Owed to you')}<div style="height:18px"></div>${ch.ageing(a.payables, 'You owe')}</section>
      <section class="mod"><div class="mod-h"><span class="lbl">Where your money sits · 30 day movement</span></div>${accs.map(x => `<div class="acc"><div class="acc-h"><span>${esc(x.name)}</span><b class="mono">${fmt(x.balance_kobo)}</b></div><div class="bar"><i style="width:${Math.max(2, Math.abs(x.balance_kobo) / mxA * 100)}%"></i></div><div class="mono xs muted">IN <span class="in">${compact(x.in_kobo)}</span> · OUT <span class="out">${compact(x.out_kobo)}</span></div></div>`).join('') || '<p class="muted sm">No accounts yet.</p>'}</section>
      <section class="mod wide"><div class="mod-h"><span class="lbl">Activity · last 6 months</span><span class="lbl muted">${st.in_count} IN · ${st.out_count} OUT ENTRIES (30D)</span></div><div class="tl" id="an-hm"></div>
        <div class="two cols" style="margin-top:14px"><div><div class="lbl" style="margin-bottom:8px">Largest entries · 30 days</div>${a.activity.largest.map(t => `<button class="lg" data-act="goto" data-to="#/money?tab=activity&f=${t.kind}&m=${t.date.slice(0, 7)}"><span><b>${esc(t.category)}</b><i class="xs muted">${esc(t.party ? t.party + ' · ' : '')}${PF.short(t.date)}</i></span><b class="mono ${t.kind === 'in' ? 'in' : 'out'}">${t.kind === 'in' ? '+' : '−'}${fmt(t.amount_kobo)}</b></button>`).join('') || '<p class="muted sm">No entries yet.</p>'}</div>
        <div><div class="lbl" style="margin-bottom:8px">Typical entry size · 30 days</div><div class="kv"><span class="muted sm">Average money in</span><b class="mono in">${PF.fmt0(st.avg_in_kobo)}</b></div><div class="kv"><span class="muted sm">Average money out</span><b class="mono out">${PF.fmt0(st.avg_out_kobo)}</b></div><p class="xs muted" style="margin-top:10px">Unusual entries are flagged for you under Insights, using your own history.</p></div></div></section>
    </div>`;
  }
  if (tab === 'insights') {
    const ins = await PF.get('/api/reports/insights');
    return `<div class="page-title-row"><div class="page-title">Reports</div><div style="display:flex;gap:6px"><a class="btn sm sec" href="#/whatif">What if…?</a><a class="btn sm" href="#/ask">💬 Ask</a></div></div>${seg}${ins.length ? ins.map(PF.alertCard).join('') + `<p class="fine">These are checked by rules on your own numbers, so each one tells you exactly why it appeared. A chat advisor comes next.</p>` : PF.empty('✨', 'All clear', 'Nothing needs your attention right now. Keep recording and I will keep watching.')}`;
  }
  const [p, tr] = await Promise.all([PF.get('/api/reports/pnl?month=' + month), PF.get('/api/reports/trend?months=6')]);
  const partial = month === thisMonth(), d = (a, b) => partial || !b ? null : Math.round((a - b) * 100 / Math.abs(b)), di = d(p.income_kobo, p.prev.income_kobo), dc = d(p.cost_kobo, p.prev.cost_kobo);
  const dl = (v, goodUp) => v === null ? '' : `<span class="delta ${(v >= 0) === goodUp ? 'in' : 'out'}">${v >= 0 ? '▲' : '▼'} ${Math.abs(v)}%</span>`;
  PF._pnl = p;
  return `<div class="page-title-row"><div class="page-title">Reports</div><div style="display:flex;gap:6px"><a class="btn sm sec" href="#/whatif">What if…?</a><a class="btn sm" href="#/ask">💬 Ask</a></div></div>${seg}
    <div style="display:flex;align-items:center;justify-content:space-between;margin:0 0 10px"><button class="x" data-act="goto" data-to="#/reports?m=${shiftMonth(month, -1)}">‹</button><b>${p.label}</b><button class="x" ${month >= thisMonth() ? 'disabled style="opacity:.3"' : `data-act="goto" data-to="#/reports?m=${shiftMonth(month, 1)}"`}>›</button></div>
    <div class="hero" style="padding:20px"><div class="lab">Profit in ${p.label.split(' ')[0]}</div><div class="amt num">${fmt(p.profit_kobo)}</div><div class="sub">${p.margin_pct === null ? 'No earnings recorded yet' : p.margin_pct >= 0 ? `You keep ${p.margin_pct}% of every naira you earn` : 'Costs are ahead of earnings so far'}${partial ? ' <span class="pill" style="margin-left:6px">Month in progress</span>' : ''}</div>
      <div class="grid2" style="margin-top:14px"><div class="ac"><small>Earned ${dl(di, true).replace(/class="delta[^"]*"/, 'style="font-weight:700"')}</small><b class="num">${fmt(p.income_kobo)}</b></div><div class="ac"><small>Spent ${dl(dc, false).replace(/class="delta[^"]*"/, 'style="font-weight:700"')}</small><b class="num">${fmt(p.cost_kobo)}</b></div></div></div>
    <div class="card"><div class="card-head"><h3>Where the money went</h3></div>${p.costs.length ? `<div style="display:flex;gap:16px;align-items:center;flex-wrap:wrap;justify-content:center">${PF.donut(p.costs.slice(0, 8).map(c => ({ v: c.kobo })), { center: 'Spent|' + compact(p.cost_kobo) })}<div class="legend" style="flex:1;min-width:190px">${p.costs.slice(0, 8).map((c, i) => `<div class="lg"><i style="background:${PF.PALETTE[i]}"></i><span>${c.icon} ${esc(c.name)}</span><b class="num">${compact(c.kobo)}</b></div>`).join('')}</div></div>` : PF.empty('🧾', 'No costs this month', '')}</div>
    <div class="card"><div class="card-head"><h3>Money earned</h3></div>${p.income.length ? p.income.map(c => `<div class="kv"><span>${c.icon} ${esc(c.name)}</span><b class="num in">${fmt(c.kobo)}</b></div>`).join('') : '<p class="muted sm">Nothing earned yet this month.</p>'}</div>
    <div class="card"><div class="card-head"><h3>Last 6 months</h3><span class="xs muted"><b style="color:var(--lime)">■</b> earned &nbsp;<b style="color:var(--coral)">■</b> spent</span></div>${PF.bars(tr.map(t => ({ label: t.label, a: t.income_kobo, b: t.cost_kobo })))}</div>
    ${p.owner_took_kobo || p.owner_added_kobo ? `<div class="card"><h3 style="margin-bottom:6px">Your own money</h3><div class="kv"><span>You took out</span><b class="num">${fmt(p.owner_took_kobo)}</b></div><div class="kv"><span>You put in</span><b class="num">${fmt(p.owner_added_kobo)}</b></div><p class="fine" style="text-align:left">Kept apart from costs so your profit stays honest.</p></div>` : ''}
    <div class="grid2"><button class="btn" data-act="share-card" data-m="${month}">📸 Share month</button><a class="btn ghost" href="/api/export/transactions.csv?month=${month}" download>⬇ Download CSV</a></div>
    <div class="grid2" style="margin-top:10px"><button class="btn ghost" data-act="weekly">📅 Weekly report</button><button class="btn ghost" data-act="pack" data-m="${month}">🧾 Month-end pack</button></div>
    <p class="fine">The CSV opens in Excel and goes straight to your accountant.</p>`;
};

/* ================= TILL (cashier) ================= */
PF.routes.till = async () => {
  const t = await PF.get('/api/till'); PF._recent = Object.fromEntries(t.items.map(x => [x.id, x]));
  return `<div class="top"><div class="hello"><small>${greet()},</small><b>${esc(first(PF.state.me.name))}</b></div><button data-act="settings">${PF.avatar(PF.state.me.name, 42)}</button></div>
    <div class="hero"><div class="lab">Sold today</div><div class="amt num">${fmt(t.total_kobo)}</div><div class="sub">${t.count} sale${t.count === 1 ? '' : 's'} recorded by you</div></div>
    <button class="btn block" style="margin-bottom:14px;padding:18px;font-size:17px" data-act="add" data-type="sold">+ New sale</button>
    <button class="btn ghost block" style="margin:-4px 0 14px;padding:14px;font-size:15px" data-act="till-stock">📦 Sell from stock</button>
    <div class="card"><div class="card-head"><h3>Today</h3><button class="link" data-act="close-day">Close the day</button></div>${t.items.length ? t.items.map(x => `<div class="row"><div class="bub in">${x.icon}</div><div><div class="t">${esc(x.category)}</div><div class="s">${esc(x.account)}${x.note ? ' · ' + esc(x.note) : ''}</div></div><div class="a num in">+${fmt(x.amount_kobo)}</div></div>`).join('') : PF.empty('🛒', 'No sales yet today', 'Tap New sale after each customer pays.')}</div>`;
};

/* ================= SETTINGS ================= */
PF.acts.settings = async () => {
  const me = PF.state.me, meta = await PF.get('/api/meta'); PF.state.meta = meta;
  const t = PF.theme(), bt = meta.business_type || { icon: '🏪', label: '' };
  PF.sheet(`<div class="head"><h2>Settings</h2><button class="x" data-act="close" aria-label="Close">×</button></div>
    <div class="card" style="display:flex;gap:12px;align-items:center"><div class="bub" style="width:52px;height:52px;font-size:26px">${bt.icon}</div><div style="min-width:0"><b style="font-size:16px">${esc(biz())}</b><div class="muted sm">${esc(bt.label)}</div></div>${PF.can('users') ? '<button class="link" style="margin-left:auto" data-act="edit-biz">Edit</button>' : ''}</div>
    <div class="card" style="display:flex;gap:12px;align-items:center">${PF.avatar(me.name, 48)}<div><b>${esc(me.name)}</b><div class="muted sm" style="text-transform:capitalize">${me.role} · ${esc(me.username)}</div></div><button class="link" style="margin-left:auto" data-act="chg-pw">Change password</button></div>
    <div class="card"><h3 style="margin-bottom:10px">Look</h3><div class="seg" style="margin:0">${[['auto', 'Auto'], ['light', 'Light'], ['dark', 'Dark']].map(([k, l]) => `<button class="${t === k ? 'on' : ''}" data-act="theme" data-v="${k}">${l}</button>`).join('')}</div></div>
    ${PF.langPicker ? PF.langPicker() : ''}
    ${PF.can('read') ? `<div class="card"><div class="card-head"><h3>Where your money is</h3>${PF.can('write') ? '<button class="link" data-act="new-account">+ Add</button>' : ''}</div>${meta.accounts.filter(a => a.active).map(a => `<div class="kv"><span>${esc(a.name)}</span><b class="num">${fmt(a.balance_kobo || 0)}</b></div>`).join('')}</div>` : ''}
    ${PF.can('write') ? `<button class="btn ghost block" style="margin-bottom:10px" data-act="cats">🏷️ Categories (${meta.categories.filter(c => c.active && c.kind !== 'owner').length})</button>` : ''}
    ${PF.can('read') ? `<button class="btn ghost block" style="margin-bottom:10px" data-act="recurring">🔁 Repeating costs</button>` : ''}
    ${PF.can('write') ? `<button class="btn ghost block" style="margin-bottom:10px" data-act="import">🏦 Import a bank statement</button>` : ''}
    ${PF.can('users') ? `<a class="btn ghost block" style="margin-bottom:10px" href="/api/backup" download>💾 Back up my data</a>` : ''}
    ${PF.can('users') ? `<button class="btn ghost block" style="margin-bottom:10px" data-act="vat">🧮 VAT estimate</button><button class="btn ghost block" style="margin-bottom:10px" data-act="audit">📜 Activity log</button><button class="btn ghost block" style="margin-bottom:10px" data-act="twofa">🔐 Two-step sign-in</button>` : ''}
    ${PF.can('write') || PF.can('till') ? `<button class="btn ghost block" style="margin-bottom:10px" data-act="connections">🔌 Connections: WhatsApp, bank, payments</button>` : ''}
    ${PF.can('users') ? `<button class="btn ghost block" style="margin-bottom:10px" data-act="team">👥 Team and access</button>` : ''}
    <button class="btn line block" data-act="logout">Sign out</button><p class="fine">PayFlow v${esc(PF._st?.version || "")} · your books stay on your own computer</p>`);
};
PF.acts['edit-biz'] = () => {
  const m = PF.state.meta, cur = PF._bz || { name: m.business, key: m.business_type.key, label: m.business_type.label, icon: m.business_type.icon }; PF._bz = cur;
  PF.sheet(`<div class="head"><h2>Your business</h2><button class="x" data-act="close">×</button></div>
    <div class="ifield"><label for="bz-name">Business name</label><input class="inp" id="bz-name" style="padding-left:14px" value="${esc(cur.name)}"></div>
    <div class="ifield"><label>Kind of business</label><button class="picker" data-act="bz-type"><div class="bub">${cur.icon}</div><div><b>${esc(cur.label)}</b><small>Tap to change</small></div>${PF.icon('chev')}</button></div>
    <p class="fine" style="text-align:left;margin:0 0 12px">Changing the type adds that kind of business's categories. Nothing you have recorded is removed.</p>
    <div class="err" id="bz-err"></div><button class="btn block" data-act="bz-save">Save</button>`);
};
PF.acts['bz-type'] = () => { PF._bz.name = document.getElementById('bz-name').value; PF.pickType(PF._bz.key, t => { Object.assign(PF._bz, { key: t.key, label: t.label, icon: t.icon }); PF.acts['edit-biz'](); }); };
PF.acts['bz-save'] = async () => {
  try { const b = PF._bz; b.name = document.getElementById('bz-name').value; const r = await PF.put('/api/business', { name: b.name, business_type: b.key }); PF._bz = null; PF.state.meta = await PF.get('/api/meta'); PF.closeSheet(); PF.toast(r.categories_added ? `Saved. ${r.categories_added} new categories added` : 'Saved'); PF.render(); }
  catch (e) { document.getElementById('bz-err').textContent = e.message; }
};
PF.acts['chg-pw'] = () => PF.setSheet(`<div class="head"><h2>Change password</h2><button class="x" data-act="close">×</button></div>
  ${PF.ifield('pw-cur', 'Current password', 'lock', { pw: true, attrs: 'type="password" autocomplete="current-password"' })}
  ${PF.ifield('pw-new', 'New password', 'lock', { pw: true, attrs: 'type="password" autocomplete="new-password" data-meter="pw-user"' })}<input type="hidden" id="pw-user" value="${esc(PF.state.me.username)}"><div id="meter"></div>
  <div class="err" id="pw-err" role="alert"></div><button class="btn block" data-act="pw-save">Change password</button>`);
PF.acts['pw-save'] = async () => {
  try { await PF.post('/api/auth/password', { current: document.getElementById('pw-cur').value, new: document.getElementById('pw-new').value }); PF.closeSheet(); PF.toast('Password changed'); }
  catch (e) { document.getElementById('pw-err').textContent = e.message; }
};
PF.acts.cats = () => {
  const cs = PF.state.meta.categories.filter(c => c.active && c.kind !== 'owner');
  const block = (k, l) => `<div class="card"><h3 style="margin-bottom:6px">${l}</h3><div class="chips">${cs.filter(c => c.kind === k).map(c => `<span class="chip">${c.icon} ${esc(c.name)}</span>`).join('')}</div></div>`;
  PF.setSheet(`<div class="head"><h2>Categories</h2><button class="x" data-act="close">×</button></div>${block('income', 'Money earned')}${block('expense', 'Money spent')}
    <div class="card"><h3 style="margin-bottom:10px">Add your own</h3><label class="field"><span>Name</span><input class="inp" id="nc-name" placeholder="e.g. Church donations"></label>
    <div class="field"><span>Is it money earned or money spent?</span><div class="chips" id="nc-kind"><button class="chip on" data-act="pick-kind" data-v="income">Money earned</button><button class="chip" data-act="pick-kind" data-v="expense">Money spent</button></div></div>
    <div class="err" id="nc-err"></div><button class="btn block" data-act="nc-save">Add category</button></div>`);
};
PF.acts['nc-save'] = async () => {
  try { await PF.post('/api/categories', { name: document.getElementById('nc-name').value, kind: document.querySelector('#nc-kind .on').dataset.v }); PF.state.meta = await PF.get('/api/meta'); PF.toast('Category added'); PF.acts.cats(); }
  catch (e) { document.getElementById('nc-err').textContent = e.message; }
};
PF.acts.theme = el => { PF.setTheme(el.dataset.v); PF.acts.settings(); };
PF.acts.logout = async () => { await PF.post('/api/auth/logout'); navigator.serviceWorker?.controller?.postMessage('forget'); PF.state.me = null; PF.closeSheet(); PF.boot(); };
PF.acts['new-account'] = () => PF.setSheet(`<div class="head"><h2>Add an account</h2><button class="x" data-act="close">×</button></div>
  <label class="field"><span>Name</span><input class="inp" id="ac-name" placeholder="e.g. Moniepoint, Opay wallet"></label>
  <div class="field"><span>Type</span><div class="chips" id="ac-kind">${[['bank', 'Bank'], ['wallet', 'Wallet'], ['pos', 'POS'], ['cash', 'Cash']].map(([k, l], i) => `<button class="chip ${i === 0 ? 'on' : ''}" data-act="pick-kind" data-v="${k}">${l}</button>`).join('')}</div></div>
  <label class="field"><span>How much is in it now (₦)</span><input class="inp" id="ac-open" inputmode="numeric" placeholder="0"></label><div class="err" id="ac-err"></div><button class="btn block" data-act="save-account">Save</button>`);
PF.acts['pick-kind'] = el => { el.parentElement.querySelectorAll('.chip').forEach(c => c.classList.toggle('on', c === el)); };
PF.acts['save-account'] = async () => {
  try { await PF.post('/api/accounts', { name: document.getElementById('ac-name').value, kind: document.querySelector('#ac-kind .on').dataset.v, opening_kobo: PF.kobo(document.getElementById('ac-open').value || 0) }); PF.state.meta = await PF.get('/api/meta'); PF.closeSheet(); PF.toast('Account added'); PF.render(); }
  catch (e) { document.getElementById('ac-err').textContent = e.message; }
};
PF.acts.team = async () => {
  const us = await PF.get('/api/users');
  PF.setSheet(`<div class="head"><h2>Team</h2><button class="x" data-act="close">×</button></div><div class="card">${us.map(u => `<div class="row" style="grid-template-columns:44px minmax(0,1fr) auto">${PF.avatar(u.name)}<div><div class="t">${esc(u.name)}</div><div class="s" style="text-transform:capitalize">${u.role} · ${esc(u.username)}${u.active ? '' : ' · removed'}</div></div>${u.role !== 'owner' && u.active ? `<div style="display:grid;gap:4px;text-align:right"><button class="link" data-act="reset-pw" data-id="${u.id}" data-name="${esc(u.name)}">Reset password</button><button class="link" style="color:var(--out)" data-act="rm-user" data-id="${u.id}">Remove</button></div>` : '<span></span>'}</div>`).join('')}</div>
  <div class="card"><h3 style="margin-bottom:10px">Add a person</h3><label class="field"><span>Name</span><input class="inp" id="u-name"></label><label class="field"><span>Username</span><input class="inp" id="u-user" autocapitalize="none"></label><label class="field"><span>Password</span><input class="inp" id="u-pass" type="text" autocomplete="off"></label>
  <div class="field"><span>What can they do?</span><div class="chips" id="u-role">${[['cashier', 'Cashier: records sales only'], ['manager', 'Manager: everything but team'], ['accountant', 'Accountant: view only']].map(([k, l], i) => `<button class="chip ${i === 0 ? 'on' : ''}" data-act="pick-kind" data-v="${k}">${l}</button>`).join('')}</div></div><div class="err" id="u-err"></div><button class="btn block" data-act="save-user">Add</button></div>`);
};
PF.acts['save-user'] = async () => { try { await PF.post('/api/users', { name: document.getElementById('u-name').value, username: document.getElementById('u-user').value, password: document.getElementById('u-pass').value, role: document.querySelector('#u-role .on').dataset.v }); PF.toast('Added'); PF.acts.team(); } catch (e) { document.getElementById('u-err').textContent = e.message; } };
PF.acts['reset-pw'] = el => PF.setSheet(`<div class="head"><h2>New password for ${esc(el.dataset.name)}</h2><button class="x" data-act="close">×</button></div>${PF.ifield('rp-new', 'New password', 'lock', { pw: true, attrs: 'type="password" autocomplete="new-password"' })}<div class="err" id="rp-err"></div><button class="btn block" data-act="rp-save" data-id="${el.dataset.id}">Save</button><button class="btn ghost block" style="margin-top:10px" data-act="team">Cancel</button>`);
PF.acts['rp-save'] = async el => { try { await PF.put(`/api/users/${el.dataset.id}/password`, { password: document.getElementById('rp-new').value }); PF.toast('Password reset'); PF.acts.team(); } catch (e) { document.getElementById('rp-err').textContent = e.message; } };
PF.acts['rm-user'] = async el => { await PF.del('/api/users/' + el.dataset.id); PF.acts.team(); };
PF.acts.aper = el => { PF.state.aper = el.dataset.p; PF.render(); };
})();


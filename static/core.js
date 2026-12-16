/* PayFlow core: helpers, api, sheets, charts, router */
const PF = window.PF = { acts: {}, routes: {}, state: { me: null, meta: null }, caps: new Set() };

PF.esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const grp = n => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ',');
PF.fmt = (k, o = {}) => {
  const a = Math.abs(k), whole = a % 100 === 0;
  const s = whole ? grp(a / 100) : grp(Math.floor(a / 100)) + '.' + String(a % 100).padStart(2, '0');
  return (k < 0 ? '-' : o.plus && k > 0 ? '+' : '') + '₦' + s;
};
PF.fmt0 = k => (k < 0 ? '-' : '') + '₦' + grp(Math.round(Math.abs(k) / 100));
PF.compact = k => {
  const n = Math.abs(k) / 100, sg = k < 0 ? '-' : '';
  if (n >= 1e9) return sg + '₦' + (n / 1e9).toFixed(1).replace(/\.0$/, '') + 'B';
  if (n >= 1e6) return sg + '₦' + (n / 1e6).toFixed(2).replace(/0$/, '').replace(/\.0$/, '') + 'M';
  if (n >= 1e4) return sg + '₦' + Math.round(n / 1e3) + 'k';
  return sg + '₦' + grp(Math.round(n));
};
PF.kobo = str => { const v = parseFloat(String(str).replace(/,/g, '')); return isFinite(v) ? Math.round(v * 100) : 0; };
PF.iso = d => d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
PF.parse = s => { const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d, 12); };
const DOW = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'], MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
PF.day = s => {
  const t = PF.state.meta?.today || PF.iso(new Date());
  const d = Math.round((PF.parse(t) - PF.parse(s)) / 864e5);
  if (d === 0) return 'Today'; if (d === 1) return 'Yesterday';
  const x = PF.parse(s); return `${DOW[x.getDay()]} ${x.getDate()} ${MON[x.getMonth()]}`;
};
PF.short = s => { const x = PF.parse(s); return `${x.getDate()} ${MON[x.getMonth()]}`; };
PF.addDays = (s, n) => { const x = PF.parse(s); x.setDate(x.getDate() + n); return PF.iso(x); };
PF.can = c => PF.caps.has(c);

const AV = [['#C6FF4D', '#101310'], ['#5DE4FF', '#101310'], ['#9A7BFF', '#101310'], ['#FF8A65', '#101310'], ['#E6B85C', '#101310'], ['#E9EEE5', '#101310']];
PF.avatar = (name, size = 44) => {
  let h = 0; for (const c of name) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  const [a, b] = AV[h % AV.length], ini = name.trim().split(/\s+/).slice(0, 2).map(w => w[0]).join('').toUpperCase();
  return `<div class="avatar" style="width:${size}px;height:${size}px;border-radius:${Math.round(size * .28)}px;background:${a};color:${b};font-size:${Math.round(size * .36)}px">${PF.esc(ini)}</div>`;
};
const IC = {
  home: '<path d="M3 11.5 12 4l9 7.5"/><path d="M5 10v9a1 1 0 0 0 1 1h4v-6h4v6h4a1 1 0 0 0 1-1v-9"/>',
  money: '<rect x="3" y="6" width="18" height="12" rx="3"/><circle cx="12" cy="12" r="2.6"/><path d="M6.5 9.5v.01M17.5 14.5v.01"/>',
  people: '<circle cx="9" cy="8.5" r="3.3"/><path d="M3 20c.4-3.4 3-5.3 6-5.3s5.6 1.9 6 5.3"/><path d="M16 5.6a3.2 3.2 0 0 1 0 5.8M18 14.9c1.7.7 2.8 2.2 3 4.1"/>',
  chart: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  user: '<circle cx="12" cy="8" r="3.6"/><path d="M4.5 20c.6-3.8 3.7-6 7.5-6s6.9 2.2 7.5 6"/>',
  lock: '<rect x="4.5" y="10.5" width="15" height="10" rx="3"/><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5"/><path d="M12 15v2"/>',
  building: '<path d="M4 20V6.5L12 3l8 3.5V20"/><path d="M2.5 20h19M9 20v-4.5h6V20M8.5 9.5h.01M12 9.5h.01M15.5 9.5h.01M8.5 12.5h.01M12 12.5h.01M15.5 12.5h.01"/>',
  eye: '<path d="M2 12s3.6-6.5 10-6.5S22 12 22 12s-3.6 6.5-10 6.5S2 12 2 12Z"/><circle cx="12" cy="12" r="2.8"/>',
  eyeoff: '<path d="M3 3l18 18M10.6 6a9.6 9.6 0 0 1 1.4-.1c6.4 0 10 6.1 10 6.1a17 17 0 0 1-3.2 3.9M6.4 7.4A17 17 0 0 0 2 12s3.6 6.5 10 6.5a9.7 9.7 0 0 0 4.2-.9"/><path d="M9.9 9.9a2.8 2.8 0 0 0 4 4"/>',
  check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>', chev: '<path d="m9 6 6 6-6 6"/>', search: '<circle cx="11" cy="11" r="6.5"/><path d="m20 20-4-4"/>',
  bell: '<path d="M6 17V11a6 6 0 0 1 12 0v6l1.5 2h-15L6 17Z"/><path d="M10 21h4"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M4.2 4.2l2.1 2.1M17.7 17.7l2.1 2.1M2 12h3M19 12h3M4.2 19.8l2.1-2.1M17.7 6.3l2.1-2.1"/>',
};
PF.icon = (n, w = 2) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round">${IC[n]}</svg>`;

/* ---------- api ---------- */
PF.api = async (method, url, body, extra) => {
  let r;
  try {
    r = await fetch(url, { method, credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'payflow', ...(extra || {}) }, body: body === undefined ? undefined : JSON.stringify(body) });
  } catch { throw Object.assign(new Error('No connection. Check your internet and try again.'), { code: 'offline' }); }
  let data = null; try { data = await r.json(); } catch { }
  if (!r.ok) {
    if (r.status === 401 && PF.state.me) { PF.state.me = null; PF.boot(); }
    throw Object.assign(new Error((data && data.detail) || 'Something went wrong. Please try again.'), { code: data?.code, status: r.status });
  }
  return data;
};
PF.get = u => PF.api('GET', u); PF.post = (u, b) => PF.api('POST', u, b || {}); PF.put = (u, b) => PF.api('PUT', u, b || {}); PF.del = u => PF.api('DELETE', u);

/* ---------- toast + sheet ---------- */
PF.toast = (msg, o = {}) => {
  document.querySelector('.toast')?.remove();
  const t = document.createElement('div'); t.className = 'toast' + (o.bad ? ' bad' : '');
  t.innerHTML = `<span>${PF.esc(msg)}</span>${o.undo ? '<button data-act="toast-undo">Undo</button>' : ''}`;
  document.body.appendChild(t);
  PF._undo = o.undo || null;
  clearTimeout(PF._tt); PF._tt = setTimeout(() => t.remove(), o.undo ? 7000 : 3200);
};
PF.acts['toast-undo'] = async () => { const f = PF._undo; document.querySelector('.toast')?.remove(); if (f) { try { await f(); PF.toast('Undone'); PF.refresh(); } catch (e) { PF.toast(e.message, { bad: true }); } } };
PF.sheet = (html) => {
  PF.closeSheet();
  const s = document.createElement('div'); s.className = 'scrim'; s.id = 'scrim';
  s.innerHTML = `<div class="sheet" role="dialog" aria-modal="true"><div class="grab"></div><div id="sheet-body">${html}</div></div>`;
  s.addEventListener('click', e => { if (e.target === s) PF.closeSheet(); });
  document.body.appendChild(s); document.body.style.overflow = 'hidden';
  return s.querySelector('#sheet-body');
};
PF.setSheet = html => { const b = document.getElementById('sheet-body'); if (b) b.innerHTML = html; else PF.sheet(html); };
PF.closeSheet = () => { document.getElementById('scrim')?.remove(); document.body.style.overflow = ''; };
PF.acts['close'] = () => PF.closeSheet();

/* ---------- charts ---------- */
const smooth = pts => {
  if (pts.length < 2) return '';
  let d = `M${pts[0][0]},${pts[0][1]}`;
  for (let i = 0; i < pts.length - 1; i++) {
    const p0 = pts[i - 1] || pts[i], p1 = pts[i], p2 = pts[i + 1], p3 = pts[i + 2] || p2;
    d += ` C${p1[0] + (p2[0] - p0[0]) / 6},${p1[1] + (p2[1] - p0[1]) / 6} ${p2[0] - (p3[0] - p1[0]) / 6},${p2[1] - (p3[1] - p1[1]) / 6} ${p2[0]},${p2[1]}`;
  }
  return d;
};
PF.area = (vals, { w = 320, h = 60, color = '#fff', fill = .22, pad = 4, dot = true, id = 'g' } = {}) => {
  if (!vals.length) return '';
  const lo = Math.min(...vals), hi = Math.max(...vals), span = hi - lo || 1;
  const pts = vals.map((v, i) => [pad + i * (w - 2 * pad) / Math.max(vals.length - 1, 1), pad + (h - 2 * pad) * (1 - (v - lo) / span)]);
  const line = smooth(pts), last = pts[pts.length - 1];
  return `<svg class="spark" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true"><defs><linearGradient id="${id}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="${color}" stop-opacity="${fill}"/><stop offset="1" stop-color="${color}" stop-opacity="0"/></linearGradient></defs><path d="${line} L${last[0]},${h} L${pts[0][0]},${h} Z" fill="url(#${id})"/><path d="${line}" fill="none" stroke="${color}" stroke-width="2.4" stroke-linecap="round" vector-effect="non-scaling-stroke"/></svg>`;
};
PF.PALETTE = ['#C6FF4D', '#9A7BFF', '#5DE4FF', '#FF8A65', '#E6B85C', '#8FA383', '#C9B8FF', '#9AF0FF', '#6B7568'];
PF.donut = (items, { size = 150, thick = 14, center = '' } = {}) => {
  const tot = items.reduce((a, b) => a + b.v, 0) || 1, r = (size - thick) / 2, c = 2 * Math.PI * r;
  let off = 0, segs = '';
  items.forEach((it, i) => {
    const len = it.v / tot * c;
    segs += `<circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="${PF.PALETTE[i % PF.PALETTE.length]}" stroke-width="${thick}" stroke-dasharray="${Math.max(len - 2, 0)} ${c}" stroke-dashoffset="${-off}" transform="rotate(-90 ${size / 2} ${size / 2})" stroke-linecap="butt"/>`;
    off += len;
  });
  return `<svg viewBox="0 0 ${size} ${size}" width="${size}" height="${size}" role="img" aria-label="Where the money went"><circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="var(--soft)" stroke-width="${thick}"/>${segs}<text x="50%" y="48%" text-anchor="middle" font-size="12" fill="var(--muted)" font-weight="700">${PF.esc(center.split('|')[0] || '')}</text><text x="50%" y="62%" text-anchor="middle" font-size="17" fill="var(--ink)" font-weight="800">${PF.esc(center.split('|')[1] || '')}</text></svg>`;
};
PF.bars = (rows, { w = 340, h = 150 } = {}) => {
  const hi = Math.max(1, ...rows.flatMap(r => [r.a, r.b])), bw = (w - 20) / rows.length, ph = h - 26;
  return `<svg viewBox="0 0 ${w} ${h}" width="100%" role="img" aria-label="Income and costs by month">${rows.map((r, i) => {
    const x = 10 + i * bw, ha = r.a / hi * ph, hb = r.b / hi * ph, g = bw * .14, bwid = (bw - g * 3) / 2;
    return `<rect x="${x + g}" y="${ph - ha + 6}" width="${bwid}" height="${Math.max(ha, 1)}" rx="2" fill="var(--lime)"/><rect x="${x + g * 2 + bwid}" y="${ph - hb + 6}" width="${bwid}" height="${Math.max(hb, 1)}" rx="2" fill="var(--coral)"/><text x="${x + bw / 2}" y="${h - 6}" text-anchor="middle" font-size="11" font-weight="700" fill="var(--muted)">${PF.esc(r.label)}</text>`;
  }).join('')}</svg>`;
};


PF.timeline = (pts, W = 640, H = 200) => {
  const padL = 46, padR = 14, padT = 14, padB = 26, vals = pts.map(p => p.kobo);
  let lo = Math.min(...vals), hi = Math.max(...vals); if (hi === lo) { hi += 1; lo -= 1; }
  const m = (hi - lo) * .12; lo -= m; hi += m;
  const X = i => padL + i * (W - padL - padR) / Math.max(pts.length - 1, 1), Y = v => padT + (H - padT - padB) * (1 - (v - lo) / (hi - lo));
  const line = pts.map((p, i) => `${i ? 'L' : 'M'}${X(i).toFixed(1)},${Y(p.kobo).toFixed(1)}`).join(' ');
  const grid = [0, 1, 2, 3].map(k => { const v = lo + (hi - lo) * k / 3, y = Y(v); return `<line x1="${padL}" x2="${W - padR}" y1="${y}" y2="${y}" class="tl-g"/><text x="${padL - 8}" y="${y + 4}" text-anchor="end" class="tl-t">${PF.compact(Math.round(v))}</text>`; }).join('');
  const ix = [0, Math.floor((pts.length - 1) / 2), pts.length - 1];
  const xl = ix.map((i, n) => `<text x="${X(i)}" y="${H - 6}" text-anchor="${n === 0 ? 'start' : n === 2 ? 'end' : 'middle'}" class="tl-t">${PF.short(pts[i].date)}</text>`).join('');
  const dots = pts.map((p, i) => `<circle cx="${X(i)}" cy="${Y(p.kobo)}" r="2.2" class="tl-d"/>`).join('');
  const L = pts.length - 1;
  return `<svg id="tl-svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="Total money across your accounts, week by week">${grid}${xl}<path d="${line} L${X(L)},${H - padB} L${X(0)},${H - padB} Z" class="tl-a"/><path d="${line}" class="tl-l"/>${dots}<line id="tl-v" x1="${X(L)}" x2="${X(L)}" y1="${padT}" y2="${H - padB}" class="tl-v"/><circle id="tl-m" cx="${X(L)}" cy="${Y(pts[L].kobo)}" r="5.5" class="tl-m"/><rect id="tl-hit" x="${padL}" y="0" width="${W - padL - padR}" height="${H}" fill="transparent"/></svg>`;
};
PF.timelineMount = (el, pts, onPoint) => {
  const draw = () => {
    const W = Math.max(280, Math.round(el.clientWidth)), H = W < 480 ? 170 : 210; el.innerHTML = PF.timeline(pts, W, H);
    const svg = el.querySelector('svg'), padL = 46, padR = 14, n = pts.length;
    const hit = el.querySelector('#tl-hit'), v = el.querySelector('#tl-v'), mk = el.querySelector('#tl-m');
    const lo = Math.min(...pts.map(p => p.kobo)), hi = Math.max(...pts.map(p => p.kobo));
    const move = ev => {
      const r = svg.getBoundingClientRect(), x = (ev.clientX - r.left) * (W / r.width);
      const i = Math.max(0, Math.min(n - 1, Math.round((x - padL) / ((W - padL - padR) / Math.max(n - 1, 1)))));
      const cx = padL + i * (W - padL - padR) / Math.max(n - 1, 1);
      const span = (hi - lo || 2) * 1.24, base = (hi === lo ? lo - 1 : lo) - (hi - lo || 2) * .12;
      const cy = 14 + (H - 14 - 26) * (1 - (pts[i].kobo - base) / span);
      v.setAttribute('x1', cx); v.setAttribute('x2', cx); mk.setAttribute('cx', cx); mk.setAttribute('cy', cy); onPoint && onPoint(pts[i], i === n - 1);
    };
    hit.addEventListener('pointermove', move); hit.addEventListener('pointerdown', move);
    hit.addEventListener('pointerleave', () => move({ clientX: svg.getBoundingClientRect().right }));
  };
  draw(); let t; const ro = () => { clearTimeout(t); t = setTimeout(() => { if (document.body.contains(el)) draw(); else window.removeEventListener('resize', ro); }, 120); }; window.addEventListener('resize', ro);
};

/* ---------- small components ---------- */
PF.empty = (e, t, s) => `<div class="empty"><div class="e">${e}</div><b>${PF.esc(t)}</b>${PF.esc(s || '')}</div>`;
PF.skeleton = (n = 3) => Array.from({ length: n }, () => '<div class="skel"></div>').join('');
PF.txnRow = t => {
  const cls = t.kind === 'in' ? 'in' : t.kind === 'out' ? 'out' : 'tr';
  const who = t.kind === 'transfer' ? `${t.account} → ${t.to_account}` : [t.party, t.note].filter(Boolean).join(' · ') || t.account;
  const amt = t.kind === 'transfer' ? PF.fmt(t.amount_kobo) : (t.kind === 'in' ? '+' : '−') + PF.fmt(t.amount_kobo);
  return `<button class="row" data-act="txn" data-id="${t.id}"><div class="bub ${cls}">${t.icon}</div><div style="min-width:0"><div class="t">${PF.esc(t.category)}</div><div class="s">${PF.esc(who)}</div></div><div class="a num ${t.kind === 'in' ? 'in' : t.kind === 'out' ? 'out' : ''}">${amt}</div></button>`;
};
PF.countUp = (el, to, fmt) => {
  if (!el) return; const t0 = performance.now(), d = 700;
  const step = now => { const p = Math.min(1, (now - t0) / d), e = 1 - Math.pow(1 - p, 3); el.textContent = fmt(Math.round(to * e)); if (p < 1) requestAnimationFrame(step); };
  requestAnimationFrame(step);
};

/* ---------- theme ---------- */
PF.theme = () => { try { return localStorage.getItem('pf-theme') || 'dark'; } catch { return 'dark'; } };
PF.setTheme = v => { try { localStorage.setItem('pf-theme', v); } catch { } PF.applyTheme(); };
PF.applyTheme = () => { let t = PF.theme(); if (t === 'auto') t = matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark'; document.documentElement.setAttribute('data-theme', t); };

/* ---------- router ---------- */
PF.parseHash = () => {
  const h = (location.hash || '#/home').slice(2), [path, q] = h.split('?'), parts = path.split('/');
  return { name: parts[0] || 'home', id: parts[1], q: Object.fromEntries(new URLSearchParams(q || '')) };
};
PF.go = h => { if (location.hash === h) PF.render(); else location.hash = h; };
PF.refresh = () => PF.render();
PF.render = async () => {
  const main = document.getElementById('main'); if (!main || !PF.state.me) return;
  let r = PF.parseHash();
  if (PF.can && !PF.can('read') && r.name !== 'till') { r = { name: 'till', id: undefined, q: {} }; if (location.hash !== '#/till') history.replaceState(null, '', '#/till'); }
  PF.route = r;
  const screen = PF.routes[r.name] || PF.routes.home;
  document.querySelectorAll('[data-nav]').forEach(a => a.classList.toggle('on', a.dataset.nav === (r.name === 'party' ? 'people' : r.name)));
  const token = PF._rt = (PF._rt || 0) + 1;
  try {
    const html = await screen(r, () => token !== PF._rt);
    if (token !== PF._rt || html == null) return;
    main.innerHTML = `<div class="pg">${html}</div>`;
    if (PF.after) { const f = PF.after; PF.after = null; f(); }
    window.scrollTo(0, 0);
  } catch (e) { if (token === PF._rt) main.innerHTML = PF.empty('📡', 'Could not load', e.message) + '<div style="text-align:center"><button class="btn ghost" data-act="retry">Try again</button></div>'; }
};
PF.acts['retry'] = () => PF.render();
document.addEventListener('click', e => {
  const el = e.target.closest('[data-act]'); if (!el) return;
  const f = PF.acts[el.dataset.act]; if (f) { e.preventDefault(); f(el, e); }
});
document.addEventListener('keydown', e => { if (e.key === 'Escape') PF.closeSheet(); });
window.addEventListener('hashchange', () => PF.render());

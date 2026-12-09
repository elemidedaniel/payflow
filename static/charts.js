/* PayFlow chart components. Every chart draws real data passed in; nothing here makes up numbers. */
(() => {
const { esc, fmt, compact } = PF;
const C = PF.charts = {};
const cols = { lime: 'var(--lime)', coral: 'var(--coral)', ice: 'var(--ice)', violet: 'var(--violet)', amber: 'var(--amber)' };
const pct = (a, b) => b > 0 ? Math.round((a - b) * 100 / b) : null;
C.delta = (a, b, goodUp = true) => { const p = pct(a, b); if (p === null) return '<span class="dl mut">NO PRIOR DATA</span>'; if (p === 0) return '<span class="dl mut">● FLAT</span>'; const up = p > 0, good = up === goodUp; return `<span class="dl ${good ? 'gd' : 'bd'}">${up ? '▲' : '▼'} ${Math.abs(p) > 300 ? (up ? '3×+' : '−75%+') : Math.abs(p) + '%'}</span>`; };

/* smooth, monotone curve: never overshoots the data */
const curve = p => {
  const n = p.length; if (n < 3) return p.map((q, i) => `${i ? 'L' : 'M'}${q[0].toFixed(1)},${q[1].toFixed(1)}`).join(' ');
  const dx = [], dy = [], m = [], t = [];
  for (let i = 0; i < n - 1; i++) { dx[i] = p[i + 1][0] - p[i][0]; dy[i] = p[i + 1][1] - p[i][1]; m[i] = dy[i] / (dx[i] || 1); }
  t[0] = m[0]; t[n - 1] = m[n - 2];
  for (let i = 1; i < n - 1; i++) t[i] = m[i - 1] * m[i] <= 0 ? 0 : (m[i - 1] + m[i]) / 2;
  for (let i = 0; i < n - 1; i++) { if (m[i] === 0) { t[i] = 0; t[i + 1] = 0; continue; } const a = t[i] / m[i], b = t[i + 1] / m[i], s = a * a + b * b; if (s > 9) { const k = 3 / Math.sqrt(s); t[i] = k * a * m[i]; t[i + 1] = k * b * m[i]; } }
  let d = `M${p[0][0].toFixed(1)},${p[0][1].toFixed(1)}`;
  for (let i = 0; i < n - 1; i++) { const h = dx[i] / 3; d += ` C${(p[i][0] + h).toFixed(1)},${(p[i][1] + t[i] * h).toFixed(1)} ${(p[i + 1][0] - h).toFixed(1)},${(p[i + 1][1] - t[i + 1] * h).toFixed(1)} ${p[i + 1][0].toFixed(1)},${p[i + 1][1].toFixed(1)}`; }
  return d;
};
const ticks = (lo, hi, n = 4) => Array.from({ length: n }, (_, k) => lo + (hi - lo) * k / (n - 1));
const tipEl = box => { let t = box.querySelector('.ttip'); if (!t) { t = document.createElement('div'); t.className = 'ttip'; t.hidden = true; box.appendChild(t); } return t; };
const showTip = (box, html, x, y) => { const t = tipEl(box); t.hidden = false; t.innerHTML = html; const w = t.offsetWidth; let l = x + 16; if (l + w > box.clientWidth) l = x - w - 16; t.style.left = Math.max(0, l) + 'px'; t.style.top = Math.max(0, y - 20) + 'px'; };
const hideTip = box => { const t = box.querySelector('.ttip'); if (t) t.hidden = true; };
const mount = (el, draw) => { const run = () => { if (!document.body.contains(el)) { window.removeEventListener('resize', rs); return; } draw(); }; let tm; const rs = () => { clearTimeout(tm); tm = setTimeout(run, 120); }; window.addEventListener('resize', rs); run(); };
const xlabels = (rows, X, H, padB, n = 5) => { const k = Math.min(n, rows.length); const idx = [...new Set(Array.from({ length: k }, (_, i) => Math.round(i * (rows.length - 1) / Math.max(k - 1, 1))))]; return idx.map((i, j) => `<text x="${X(i)}" y="${H - 6}" text-anchor="${j === 0 ? 'start' : j === idx.length - 1 ? 'end' : 'middle'}" class="tl-t">${esc(rows[i].label)}</text>`).join(''); };

/* 1. Balance history: smooth line, gradient area, start reference, peak and low markers, live hover tooltip */
C.line = (el, rows, o) => mount(el, () => {
  const W = Math.max(300, Math.round(el.clientWidth)), H = W < 520 ? 200 : 260, pL = 52, pR = 18, pT = 22, pB = 28, n = rows.length;
  const v = rows.map(o.val); let lo = Math.min(...v, o.start ?? Infinity), hi = Math.max(...v, o.start ?? -Infinity); if (hi === lo) { hi += 1; lo -= 1; } const m = (hi - lo) * .14; lo -= m; hi += m;
  const X = i => pL + i * (W - pL - pR) / Math.max(n - 1, 1), Y = x => pT + (H - pT - pB) * (1 - (x - lo) / (hi - lo));
  const pts = v.map((x, i) => [X(i), Y(x)]), d = curve(pts), L = n - 1;
  const iHi = v.indexOf(Math.max(...v)), iLo = v.indexOf(Math.min(...v));
  const note = (i, txt, below) => `<g class="tl-n"><line x1="${X(i)}" x2="${X(i)}" y1="${Y(v[i])}" y2="${Y(v[i]) + (below ? 16 : -16)}"/><circle cx="${X(i)}" cy="${Y(v[i])}" r="3.5"/><text x="${Math.min(Math.max(X(i), pL + 40), W - pR - 40)}" y="${Y(v[i]) + (below ? 28 : -20)}" text-anchor="middle">${txt}</text></g>`;
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${esc(o.label || 'History')}"><defs><linearGradient id="${o.id || 'lg'}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="var(--lime)" stop-opacity=".30"/><stop offset="1" stop-color="var(--lime)" stop-opacity="0"/></linearGradient></defs>
    ${ticks(lo + m, hi - m).map(t => `<line x1="${pL}" x2="${W - pR}" y1="${Y(t)}" y2="${Y(t)}" class="tl-g"/><text x="${pL - 8}" y="${Y(t) + 4}" text-anchor="end" class="tl-t">${compact(Math.round(t))}</text>`).join('')}
    ${o.start != null ? `<line x1="${pL}" x2="${W - pR}" y1="${Y(o.start)}" y2="${Y(o.start)}" class="tl-ref"/><text x="${W - pR}" y="${Y(o.start) - 6}" text-anchor="end" class="tl-ref-t">${esc(o.startLabel || 'START')} ${compact(o.start)}</text>` : ''}
    ${xlabels(rows, X, H, pB)}
    <path d="${d} L${X(L)},${H - pB} L${X(0)},${H - pB} Z" fill="url(#${o.id || 'lg'})" class="tl-area"/><path d="${d}" class="tl-l" pathLength="1"/>
    ${n <= 14 ? pts.map(q => `<circle cx="${q[0]}" cy="${q[1]}" r="2.4" class="tl-d"/>`).join('') : ''}
    ${iHi !== L && iHi !== 0 ? note(iHi, `PEAK ${compact(v[iHi])}`, false) : ''}${iLo !== L && iLo !== 0 && iLo !== iHi ? note(iLo, `LOW ${compact(v[iLo])}`, true) : ''}
    <line id="${o.id}-v" x1="${X(L)}" x2="${X(L)}" y1="${pT}" y2="${H - pB}" class="tl-v"/><circle cx="${X(L)}" cy="${Y(v[L])}" r="9" class="tl-pulse"/><circle id="${o.id}-m" cx="${X(L)}" cy="${Y(v[L])}" r="5" class="tl-m"/>
    <rect x="${pL}" y="0" width="${W - pL - pR}" height="${H}" fill="transparent" class="hit"/></svg>`;
  const svg = el.querySelector('svg'), hit = svg.querySelector('.hit'), vl = svg.querySelector(`#${o.id}-v`), mk = svg.querySelector(`#${o.id}-m`);
  const at = ev => { const r = svg.getBoundingClientRect(), x = (ev.clientX - r.left) * (W / r.width), i = Math.max(0, Math.min(L, Math.round((x - pL) / ((W - pL - pR) / Math.max(L, 1))))); vl.setAttribute('x1', X(i)); vl.setAttribute('x2', X(i)); mk.setAttribute('cx', X(i)); mk.setAttribute('cy', Y(v[i])); svg.querySelector('.tl-pulse').style.display = i === L ? '' : 'none'; showTip(el, o.tip(rows[i], i), X(i) * r.width / W, Y(v[i]) * r.height / H); o.onPoint && o.onPoint(rows[i], i); };
  hit.addEventListener('pointermove', at); hit.addEventListener('pointerdown', at);
  hit.addEventListener('pointerleave', () => { hideTip(el); vl.setAttribute('x1', X(L)); vl.setAttribute('x2', X(L)); mk.setAttribute('cx', X(L)); mk.setAttribute('cy', Y(v[L])); svg.querySelector('.tl-pulse').style.display = ''; o.onPoint && o.onPoint(null); });
});

/* 2. Cash in vs cash out per period, with net markers */
C.flowbars = (el, rows, o = {}) => mount(el, () => {
  const W = Math.max(300, Math.round(el.clientWidth)), H = W < 520 ? 210 : 270, pL = 52, pR = 14, pT = 14, pB = 28, n = rows.length;
  const mx = Math.max(1, ...rows.flatMap(r => [r.in_kobo, r.out_kobo])), Y = x => pT + (H - pT - pB) * (1 - x / (mx * 1.1)), bw = (W - pL - pR) / n, w = Math.max(2, Math.min(18, bw * .34));
  const X = i => pL + bw * (i + .5);
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="Cash in and cash out by period">
    ${ticks(0, mx * 1.1).map(t => `<line x1="${pL}" x2="${W - pR}" y1="${Y(t)}" y2="${Y(t)}" class="tl-g"/><text x="${pL - 8}" y="${Y(t) + 4}" text-anchor="end" class="tl-t">${compact(Math.round(t))}</text>`).join('')}
    ${xlabels(rows, X, H, pB, W < 520 ? 4 : 7)}
    ${rows.map((r, i) => `<g class="bg" style="--i:${i}"><rect x="${X(i) - w - 1}" y="${Y(r.in_kobo)}" width="${w}" height="${Math.max(1, Y(0) - Y(r.in_kobo))}" rx="1.5" class="b-in"/><rect x="${X(i) + 1}" y="${Y(r.out_kobo)}" width="${w}" height="${Math.max(1, Y(0) - Y(r.out_kobo))}" rx="1.5" class="b-out"/></g>`).join('')}
    ${rows.map((r, i) => `<rect x="${pL + bw * i}" y="0" width="${bw}" height="${H}" fill="transparent" class="hit" data-i="${i}"/>`).join('')}
    <line id="fb-v" y1="${pT}" y2="${H - pB}" class="tl-v" style="display:none"/></svg>`;
  const svg = el.querySelector('svg'), vl = svg.querySelector('#fb-v');
  svg.addEventListener('pointermove', ev => { const h = ev.target.closest('.hit'); if (!h) return; const i = +h.dataset.i, r = svg.getBoundingClientRect(); vl.style.display = ''; vl.setAttribute('x1', X(i)); vl.setAttribute('x2', X(i)); showTip(el, o.tip(rows[i]), X(i) * r.width / W, 40); });
  svg.addEventListener('pointerleave', () => { hideTip(el); vl.style.display = 'none'; });
});

/* 3. Projection with an honest range */
C.projection = (el, pr) => mount(el, () => {
  const W = Math.max(300, Math.round(el.clientWidth)), H = 200, pL = 52, pR = 16, pT = 16, pB = 28, P = pr.points, n = P.length;
  const all = P.flatMap(p => [p.low_kobo, p.high_kobo, 0]); let lo = Math.min(...all), hi = Math.max(...all); const m = (hi - lo) * .1 || 1; lo -= m; hi += m;
  const X = i => pL + i * (W - pL - pR) / (n - 1), Y = x => pT + (H - pT - pB) * (1 - (x - lo) / (hi - lo));
  const band = P.map((p, i) => `${i ? 'L' : 'M'}${X(i)},${Y(p.high_kobo)}`).join(' ') + ' ' + P.slice().reverse().map((p, k) => `L${X(n - 1 - k)},${Y(p.low_kobo)}`).join(' ') + ' Z';
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="Estimated cash for the next 8 weeks">
    ${ticks(lo + m, hi - m).map(t => `<line x1="${pL}" x2="${W - pR}" y1="${Y(t)}" y2="${Y(t)}" class="tl-g"/><text x="${pL - 8}" y="${Y(t) + 4}" text-anchor="end" class="tl-t">${compact(Math.round(t))}</text>`).join('')}
    <line x1="${pL}" x2="${W - pR}" y1="${Y(0)}" y2="${Y(0)}" class="tl-zero"/>
    ${P.map((p, i) => i % 2 === 0 ? `<text x="${X(i)}" y="${H - 6}" text-anchor="${i === 0 ? 'start' : i === n - 1 ? 'end' : 'middle'}" class="tl-t">${i === 0 ? 'NOW' : '+' + i + 'W'}</text>` : '').join('')}
    <path d="${band}" class="pj-band"/><path d="${P.map((p, i) => `${i ? 'L' : 'M'}${X(i)},${Y(p.base_kobo)}`).join(' ')}" class="pj-line"/>
    ${P.map((p, i) => `<circle cx="${X(i)}" cy="${Y(p.base_kobo)}" r="3" class="pj-d"/><rect x="${X(i) - 14}" y="0" width="28" height="${H}" fill="transparent" class="hit" data-i="${i}"/>`).join('')}</svg>`;
  const svg = el.querySelector('svg');
  svg.addEventListener('pointermove', ev => { const h = ev.target.closest('.hit'); if (!h) return; const p = P[+h.dataset.i], r = svg.getBoundingClientRect(); showTip(el, `<b class="mono">${p.week ? '+' + p.week + ' WEEKS' : 'TODAY'}</b><br>Likely <b class="mono">${fmt(p.base_kobo)}</b><br><span class="mut">Range ${compact(p.low_kobo)} to ${compact(p.high_kobo)}</span>`, X(+h.dataset.i) * r.width / W, Y(p.base_kobo) * r.height / H); });
  svg.addEventListener('pointerleave', () => hideTip(el));
});

/* 4. Sankey-style money flow: where money came from and where it went */
C.sankey = (el, f) => mount(el, () => {
  const W = Math.max(300, Math.round(el.clientWidth)), nw = 10, pT = 8, pB = 8, gap = 8, SL = 30;
  const T = Math.max(f.income_kobo, f.cost_kobo, 1);
  const left = f.income.map(r => ({ ...r, c: 'lime' })), right = f.costs.map(r => ({ ...r, c: 'coral' }));
  if (f.profit_kobo < 0) left.push({ name: 'Shortfall (from balance or credit)', kobo: -f.profit_kobo, c: 'amber' });
  if (f.profit_kobo > 0) right.push({ name: 'Kept as profit', kobo: f.profit_kobo, c: 'ice' });
  const Hmin = 280, nmax = Math.max(left.length, right.length, 1), H = Math.max(Hmin, nmax * (SL + gap) + pT + pB), sc = (H - pT - pB - gap * nmax) / T;
  const place = (arr, x) => { let y = pT; return arr.map(r => { const h = Math.max(3, r.kobo * sc), o = { ...r, x, y, h }; y += Math.max(h, SL) + gap; return o; }); };
  const labW = W < 520 ? 92 : 150, midX = (W - nw) / 2, L = place(left, labW), R = place(right, W - labW - nw);
  const midH = T * sc; let ly = (H - midH) / 2, ry = ly;
  const bands = (nodes, side) => { let yy = (H - midH) / 2; return nodes.map(n => { const h = n.kobo * sc, y0 = n.y + n.h / 2 - h / 2, x0 = side === 'l' ? n.x + nw : midX + nw, x1 = side === 'l' ? midX : n.x, mx = (x0 + x1) / 2, ym = yy + h / 2 - h / 2; yy += h; const a = side === 'l' ? [y0, ym] : [ym, y0];
    return `<path class="sk-b sk-${n.c}" d="M${x0},${a[0]} C${mx},${a[0]} ${mx},${a[1]} ${x1},${a[1]} L${x1},${a[1] + h} C${mx},${a[1] + h} ${mx},${a[0] + h} ${x0},${a[0] + h} Z"><title>${esc(n.name)}: ${fmt(n.kobo)}</title></path>`; }).join(''); };
  const nodes = (arr, side) => arr.map(n => `<rect x="${n.x}" y="${n.y}" width="${nw}" height="${n.h}" class="sk-n sk-${n.c}"/><text x="${side === 'l' ? n.x - 8 : n.x + nw + 8}" y="${n.y + 11}" text-anchor="${side === 'l' ? 'end' : 'start'}" class="sk-t">${esc(n.name.length > (W < 520 ? 13 : 22) ? n.name.slice(0, W < 520 ? 12 : 21) + '…' : n.name)}</text><text x="${side === 'l' ? n.x - 8 : n.x + nw + 8}" y="${n.y + 24}" text-anchor="${side === 'l' ? 'end' : 'start'}" class="sk-v">${compact(n.kobo)}</text>`).join('');
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="Money in the last 30 days and where it went">${bands(L, 'l')}${bands(R, 'r')}<rect x="${midX}" y="${(H - midH) / 2}" width="${nw}" height="${midH}" class="sk-mid"/>${nodes(L, 'l')}${nodes(R, 'r')}</svg>`;
});

/* 5. Calendar heatmap: how busy each day was */
C.heat = (el, a) => mount(el, () => {
  const today = PF.parse(a.today), start = PF.parse(a.activity.since); const sd = (start.getDay() + 6) % 7; start.setDate(start.getDate() - sd);
  const weeks = Math.ceil(((today - start) / 864e5 + 1) / 7), W = Math.max(300, Math.round(el.clientWidth)), pL = 26, cs = Math.min(26, (W - pL - 4) / weeks), g = 3, H = 7 * (cs + g) + 22;
  const D = a.activity.days, mx = Math.max(1, ...Object.values(D).map(d => d.count)); let cells = '', ml = '', lastM = -1;
  for (let w = 0; w < weeks; w++) for (let d = 0; d < 7; d++) {
    const dt = new Date(start); dt.setDate(start.getDate() + w * 7 + d); if (dt > today) continue; const k = PF.iso(dt), r = D[k], lv = r ? Math.min(4, Math.ceil(r.count / mx * 4)) : 0;
    if (d === 0 && dt.getMonth() !== lastM) { lastM = dt.getMonth(); ml += `<text x="${pL + w * (cs + g)}" y="10" class="tl-t">${dt.toLocaleString('en', { month: 'short' }).toUpperCase()}</text>`; }
    cells += `<rect x="${pL + w * (cs + g)}" y="${18 + d * (cs + g)}" width="${cs}" height="${cs}" rx="2" class="hm hm${lv}" data-k="${k}"/>`;
  }
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="Entries per day over the last six months">${['M', 'W', 'F'].map((t, i) => `<text x="0" y="${18 + i * 2 * (cs + g) + cs - 3}" class="tl-t">${t}</text>`).join('')}${ml}${cells}</svg>`;
  const svg = el.querySelector('svg');
  svg.addEventListener('pointermove', ev => { const k = ev.target.dataset?.k; if (!k) return hideTip(el); const r = D[k], b = ev.target.getBoundingClientRect(), bb = el.getBoundingClientRect(); showTip(el, `<b class="mono">${PF.short(k).toUpperCase()}</b><br>${r ? `${r.count} entr${r.count > 1 ? 'ies' : 'y'}<br><span class="mono in">IN ${compact(r.in_kobo)}</span> <span class="mono out">OUT ${compact(r.out_kobo)}</span>` : '<span class="mut">No entries</span>'}`, b.left - bb.left + b.width / 2, b.top - bb.top + 30); });
  svg.addEventListener('pointerleave', () => hideTip(el));
});

/* 6. Small HTML pieces */
C.ring = (score, band) => { const r = 52, c = 2 * Math.PI * r, col = score >= 75 ? 'var(--lime)' : score >= 50 ? 'var(--amber)' : 'var(--coral)'; return `<svg viewBox="0 0 130 130" width="130" height="130" role="img" aria-label="Financial health ${score} out of 100, ${esc(band)}"><circle cx="65" cy="65" r="${r}" class="rg-bg"/><circle cx="65" cy="65" r="${r}" class="rg-fg" stroke="${col}" stroke-dasharray="${c * score / 100} ${c}" transform="rotate(-90 65 65)"/><text x="65" y="66" text-anchor="middle" class="rg-n">${score}</text><text x="65" y="86" text-anchor="middle" class="rg-l">OF 100</text></svg>`; };
C.compare = rows => { const mx = Math.max(1, ...rows.flatMap(r => [r.now_kobo, r.prev_kobo])); return rows.map(r => `<div class="cmp"><div class="cmp-h"><span>${esc(r.icon || '')} ${esc(r.name)}</span><b class="mono">${compact(r.now_kobo)}</b>${r.prev_kobo ? C.delta(r.now_kobo, r.prev_kobo, r.goodUp !== false) : '<span class="dl mut">NEW</span>'}</div><div class="cmpbar"><i class="${r.cls || 'out'}" style="width:${r.now_kobo / mx * 100}%"></i><i class="prev" style="width:${r.prev_kobo / mx * 100}%"></i></div></div>`).join(''); };
C.ageing = (a, label) => { const B = a.buckets, T = a.total_kobo || 1, def = [['not_due', 'Not due', 'a0'], ['d1_30', '1–30 days late', 'a1'], ['d31_60', '31–60 days late', 'a2'], ['d61', '61+ days late', 'a3']];
  return `<div class="age"><div class="age-h"><span class="lbl">${label}</span><b class="mono">${fmt(a.total_kobo)}</b></div>${a.total_kobo ? `<div class="agebar" role="img" aria-label="${label} by how late">${def.map(([k, , c]) => B[k].kobo ? `<i class="${c}" style="flex:${B[k].kobo}"></i>` : '').join('')}</div>
    <div class="agelg">${def.map(([k, l, c]) => `<div><span class="sw ${c}"></span><span class="nm">${l}</span><b class="mono">${compact(B[k].kobo)}</b><span class="mono xs muted">${B[k].count}</span></div>`).join('')}</div>
    ${a.top.length ? `<div class="top3">${a.top.map(t => `<div><span>${esc(t.name)}</span><b class="mono">${compact(t.kobo)}</b></div>`).join('')}</div>` : ''}` : '<p class="muted sm" style="margin-top:8px">Nothing outstanding.</p>'}</div>`; };
C.period = (cur, act, avail = {}) => `<div class="per" role="group" aria-label="Time period">${[['d', 'D', '30 days'], ['w', 'W', '12 weeks'], ['m', 'M', '12 months'], ['y', 'Y', 'by year']].map(([k, l, t]) => `<button class="${cur === k ? 'on' : ''}" ${avail[k] === false ? 'disabled' : ''} data-act="${act}" data-p="${k}" title="${t}" aria-pressed="${cur === k}">${l}</button>`).join('')}</div>`;
})();

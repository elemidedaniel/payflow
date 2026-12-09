/* A month card made for sharing: no customer names, nothing private */
(() => {
const { fmt, compact } = PF;
const rr = (c, x, y, w, h, r) => { c.beginPath(); c.moveTo(x + r, y); c.arcTo(x + w, y, x + w, y + h, r); c.arcTo(x + w, y + h, x, y + h, r); c.arcTo(x, y + h, x, y, r); c.arcTo(x, y, x + w, y, r); c.closePath(); };
PF.acts['share-card'] = async el => {
  const d = await PF.get('/api/reports/share?month=' + (el.dataset.m || ''));
  const W = 1080, H = 1350, cv = document.createElement('canvas'); cv.width = W; cv.height = H; const c = cv.getContext('2d');
  const font = (w, s) => `${w} ${s}px 'Space Grotesk', Inter, system-ui, -apple-system, 'Segoe UI', sans-serif`;
  c.fillStyle = '#101310'; c.fillRect(0, 0, W, H); c.fillStyle = '#C6FF4D'; c.fillRect(0, 0, W, 10);
  c.fillStyle = '#E9EEE5'; c.textBaseline = 'alphabetic';
  rr(c, 72, 72, 64, 64, 20); c.fillStyle = '#C6FF4D'; c.fill(); c.fillStyle = '#101310'; c.font = font(800, 36); c.fillText('₦', 92, 118); c.fillStyle = '#E9EEE5';
  c.font = font(800, 38); c.fillText('PayFlow', 152, 118);
  c.font = font(700, 40); c.globalAlpha = .85; c.fillText(d.business, 72, 250); c.globalAlpha = 1;
  c.font = font(600, 34); c.globalAlpha = .7; c.fillText(d.month, 72, 300); c.globalAlpha = 1;
  c.font = font(700, 30); c.globalAlpha = .75; c.fillText(d.profit_kobo >= 0 ? 'I made a profit of' : 'Profit this month', 72, 470); c.globalAlpha = 1;
  const big = fmt(d.profit_kobo); let fs = 150; c.font = font(800, fs); while (c.measureText(big).width > W - 144 && fs > 80) { fs -= 6; c.font = font(800, fs); } c.fillStyle = d.profit_kobo >= 0 ? '#C6FF4D' : '#FF8A65'; c.fillText(big, 68, 470 + fs * .95); c.fillStyle = '#E9EEE5';
  const y0 = 470 + fs * .95 + 40;
  if (d.margin_pct !== null) { const t = `${d.margin_pct}% margin`; c.font = font(800, 32); const w = c.measureText(t).width + 56; rr(c, 72, y0, w, 64, 32); c.fillStyle = '#1B211C'; c.fill(); c.fillStyle = '#E9EEE5'; c.fillText(t, 100, y0 + 43); }
  const cy = y0 + 100;
  [['Earned', d.income_kobo], ['Spent', d.cost_kobo]].forEach(([l, v], i) => { const x = 72 + i * 470; rr(c, x, cy, 450, 150, 30); c.fillStyle = '#1B211C'; c.fill(); c.fillStyle = '#E9EEE5'; c.globalAlpha = .75; c.font = font(700, 28); c.fillText(l, x + 30, cy + 54); c.globalAlpha = 1; c.font = font(800, 52); c.fillText(compact(v), x + 30, cy + 118); });
  let y = cy + 200;
  if (d.top_costs.length) {
    c.font = font(700, 28); c.globalAlpha = .75; c.fillText('Biggest costs', 72, y); c.globalAlpha = 1; y += 34;
    const hi = d.top_costs[0].kobo || 1;
    d.top_costs.forEach(t => { c.font = font(700, 30); c.fillText(`${t.icon} ${t.name}`, 72, y + 40); c.textAlign = 'right'; c.fillText(compact(t.kobo), W - 72, y + 40); c.textAlign = 'left'; rr(c, 72, y + 58, W - 144, 16, 8); c.fillStyle = '#2B332C'; c.fill(); rr(c, 72, y + 58, Math.max(24, (W - 144) * t.kobo / hi), 16, 8); c.fillStyle = '#FF8A65'; c.fill(); c.fillStyle = '#E9EEE5'; y += 96; });
  }
  if (d.best_day) { c.font = font(700, 28); c.globalAlpha = .7; c.textAlign = 'right'; c.fillText(`Best day: ${d.best_day}`, W - 72, H - 44); c.textAlign = 'left'; c.globalAlpha = 1; }
  c.font = font(700, 28); c.globalAlpha = .7; c.fillText('Tracked with PayFlow', 72, H - 44); c.globalAlpha = 1;
  const url = cv.toDataURL('image/png'); PF._shareUrl = url; PF._shareName = `payflow-${(d.month || 'month').toLowerCase().replace(/\s+/g, '-')}.png`;
  PF.sheet(`<div class="head"><h2>Share my month</h2><button class="x" data-act="close">×</button></div><img class="shareprev" src="${url}" alt="Your month at a glance"><div class="grid2"><button class="btn" data-act="share-go">Share</button><a class="btn ghost" href="${url}" download="${PF._shareName}">Save image</a></div><p class="fine">Customer and supplier names are never on this card.</p>`);
};
PF.acts['share-go'] = async () => {
  try { const blob = await (await fetch(PF._shareUrl)).blob(); const f = new File([blob], PF._shareName, { type: 'image/png' }); if (navigator.canShare && navigator.canShare({ files: [f] })) await navigator.share({ files: [f], title: 'My month with PayFlow' }); else { const a = document.createElement('a'); a.href = PF._shareUrl; a.download = PF._shareName; a.click(); } } catch { }
};
})();

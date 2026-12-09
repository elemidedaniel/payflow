/* Ask PayFlow: plain questions, answers worked out from your own books */
(() => {
const { esc, fmt } = PF;
PF.state.ask = PF.state.ask || [];
const card = a => `<div class="qa-a"><div class="qa-q">${esc(a.q)}</div><div class="card qa-card"><div class="lbl">${esc(a.title)}</div><p class="qa-t">${esc(a.answer)}</p>
  ${a.facts?.length ? `<div class="qa-f">${a.facts.map(f => `<div class="kv"><span class="muted sm">${esc(f.label)}</span><b class="mono ${f.kobo < 0 ? 'out' : ''}">${f.kobo !== undefined ? (f.kobo < 0 ? '−' : '') + fmt(Math.abs(f.kobo)) : esc(f.text)}</b></div>`).join('')}</div>` : ''}
  ${a.verdict ? `<span class="pill ${a.verdict === 'yes' ? 'good' : a.verdict === 'tight' ? 'warn' : 'bad'}">${{ yes: '✓ You can afford it', tight: '▲ Tight', risky: '▲ Risky', no: '✕ Not from today’s cash' }[a.verdict]}</span>` : ''}
  ${a.used?.length ? `<div class="qa-u"><span class="lbl">Based on</span>${a.used.map(u => `<a class="chip" href="${u.route}" data-act="close">${esc(u.label)}</a>`).join('')}</div>` : ''}
  ${a.followups?.length ? `<div class="chips" style="margin-top:10px">${a.followups.map(f => `<button class="chip" data-act="ask-go" data-q="${esc(f)}">${esc(f)}</button>`).join('')}</div>` : ''}</div></div>`;
PF.routes.ask = async () => {
  const sug = (await PF.get('/api/ask/suggestions')).items, hist = PF.state.ask;
  return `<div class="page-title">Ask PayFlow</div><p class="muted sm" style="margin:-4px 0 14px">Ask in plain words. Every answer is worked out from your own entries and shows what it used. Nothing is guessed.</p>
    <form class="qa-bar" data-act-submit="ask-form"><input class="inp" id="ask-in" placeholder="e.g. Who owes me the most?" maxlength="300" autocomplete="off" enterkeyhint="send" aria-label="Your question"><button class="btn" aria-label="Ask">Ask</button></form>
    <div class="chips" style="margin:12px 0 16px">${sug.map(s => `<button class="chip" data-act="ask-go" data-q="${esc(s)}">${esc(s)}</button>`).join('')}</div>
    <div id="ask-log">${hist.length ? [...hist].reverse().map(card).join('') : PF.empty('💬', 'Ask your first question', 'Try one of the suggestions above. They are picked from what is going on in your books today.')}</div>`;
};
PF.acts['ask-go'] = async el => {
  const q = el.dataset.q;
  if (q === 'Chase late payments') return PF.acts.chase();
  if (location.hash.split('?')[0] !== '#/ask') { PF._askQ = q; location.hash = '#/ask'; return; }
  await run(q);
};
async function run(q) {
  const inp = document.getElementById('ask-in'); if (inp) inp.value = '';
  try { const a = await PF.post('/api/ask', { question: q }); PF.state.ask.push({ ...a, q }); PF.state.ask = PF.state.ask.slice(-12); PF.render(); }
  catch (e) { PF.toast(e.message, { bad: true }); }
}
document.addEventListener('submit', e => {
  if (e.target.dataset?.actSubmit !== 'ask-form') return;
  e.preventDefault(); const v = document.getElementById('ask-in').value.trim(); if (v) run(v);
});
window.addEventListener('hashchange', () => { if (PF._askQ && location.hash.startsWith('#/ask')) { const q = PF._askQ; PF._askQ = null; setTimeout(() => run(q), 300); } });
})();

/* Your assistant: suggestions to approve, and the settings that keep it safe */
(() => {
const { esc, fmt } = PF;
const ago = iso => { const m = Math.max(0, Math.round((Date.now() - new Date(iso)) / 60000)); return m < 60 ? `${m || 1}m ago` : m < 1440 ? `${Math.round(m / 60)}h ago` : `${Math.round(m / 1440)}d ago`; };
const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;
const ICON = { chase: '⏰', sort: '🗂', brief: '☀️' }, LABEL = { chase: 'Payment reminder', sort: 'Sort entries', brief: 'Morning brief' };
const sortList = p => `<div class="ax-sort" role="group" aria-label="Entries to sort">${p.data.items.map(i => `<label class="ax-sr"><input type="checkbox" checked data-sort="${p.id}" value="${i.id}"><span class="ax-sd"><b>${esc(i.desc)}</b><span class="xs muted">${fmt(i.amount_kobo)} → ${esc(i.category)}${i.source === 'ai' ? ' ✨' : ''}</span></span></label>`).join('')}</div>`;
const yes = p => p.kind === 'chase' ? (p.data.phone ? 'Approve and open WhatsApp' : 'Approve (no phone saved)') : p.kind === 'sort' ? 'Apply these categories' : 'Got it';
const meta = p => p.ai ? '✨ AI helped with the wording · numbers come from your books' : p.kind === 'sort' ? 'Matched from your past entries · untick any you disagree with' : p.kind === 'chase' ? `${plural(p.data.days_late, 'day')} late · standard wording · numbers from your books` : 'Standard wording · numbers from your books';
const card = p => `<article class="card ax-card" data-id="${p.id}">
  <header class="ax-h"><span class="ax-ic" aria-hidden="true">${ICON[p.kind]}</span><div><div class="lbl">${LABEL[p.kind]}</div><b class="ax-t">${esc(p.title)}</b></div>${p.kind === 'chase' ? `<b class="mono out ax-amt">${fmt(p.data.kobo)}</b>` : ''}</header>
  ${p.kind === 'sort' ? `<p class="ax-note">${esc(p.body)}</p>${sortList(p)}` : `<blockquote class="ax-msg">${esc(p.body)}</blockquote>`}
  <div class="xs muted">${meta(p)}</div>
  <div class="ax-act"><button class="btn" data-act="asst-yes" data-id="${p.id}">${yes(p)}</button><button class="btn ghost" data-act="asst-no" data-id="${p.id}">Skip</button></div></article>`;
const done = p => `<div class="ax-done"><span aria-hidden="true">${p.status === 'done' ? '✓' : '–'}</span><span>${esc(p.title)}</span><span class="xs muted">${p.status === 'done' ? 'Approved' : 'Skipped'}</span></div>`;
PF.routes.assistant = async () => {
  const d = await PF.get('/api/assistant'), s = d.settings, owner = PF.can('users');
  PF._asst = d;
  return `<div class="page-title">Your assistant</div>
  <p class="muted sm ax-intro">It watches your books and prepares the boring jobs. <b>Nothing is sent or changed until you approve it.</b> Every figure comes from your entries; AI only helps with wording.</p>
  <div class="ax-bar"><button class="btn" data-act="say">✍ Say it</button><button class="btn ghost" data-act="asst-run">↻ Check now</button><span class="xs muted">${s.last_run ? 'Last checked ' + esc(s.last_run) : 'Not checked yet'}</span></div>
  <div id="asst-list">${d.pending.length ? d.pending.map(card).join('') : PF.empty('✅', 'Nothing needs you', 'When a customer is late or a new day starts, suggestions show up here.')}</div>
  ${d.recent.length ? `<div class="lbl ax-sec">Recently handled</div><div class="card ax-recent">${d.recent.map(done).join('')}</div>` : ''}
  ${owner ? `<div class="lbl ax-sec">Settings</div><div class="card ax-set">
    ${s.agents.map(a => `<label class="ax-sw"><span>${esc(a.name)}</span><input type="checkbox" data-asst-toggle data-agent="${a.id}" ${a.on ? 'checked' : ''}></label>`).join('')}
    <div class="ax-aiset"><div class="lbl">Free AI wording (optional)</div>
    <p class="xs muted">Paste a free Groq key from console.groq.com. Without it the assistant still works, with standard wording. ${s.key_set ? `Key saved (${esc(s.key_hint)}).` : ''}</p>
    <div class="ax-key"><input class="inp" id="asst-key" type="password" aria-label="Groq key" placeholder="${s.key_set ? 'Replace key' : 'gsk_…'}" autocomplete="off"><button class="btn ghost" data-act="asst-key-save">Save</button>${s.key_set ? '<button class="btn ghost" data-act="asst-key-test">Test</button>' : ''}</div>
    <div class="xs muted">AI used today: ${s.ai_used} of ${s.ai_limit}. The limit protects your free allowance.</div></div></div>` : ''}`;
};
const after = async () => { PF.render(); };
PF.acts['asst-run'] = async () => { const r = await PF.post('/api/assistant/run', {}); PF.toast(Object.values(r.made).reduce((a, b) => a + b, 0) ? 'New suggestions ready' : 'Nothing new'); after(); };
PF.acts['asst-yes'] = async el => {
  const skip = [...document.querySelectorAll(`[data-sort="${el.dataset.id}"]`)].filter(c => !c.checked).map(c => +c.value);
  const r = await PF.post(`/api/assistant/${el.dataset.id}/approve`, { skip_ids: skip });
  if (r.open) window.open(r.open, '_blank', 'noopener'); PF.toast(r.sorted !== undefined ? `Sorted ${r.sorted} entries` : 'Done'); after();
};
PF.acts['asst-no'] = async el => { await PF.post(`/api/assistant/${el.dataset.id}/skip`, {}); PF.toast('Skipped'); after(); };
PF.acts['asst-key-save'] = async () => { const v = document.getElementById('asst-key').value.trim(); if (!v) return PF.toast('Paste your key first'); await PF.put('/api/assistant/settings', { groq_key: v }); PF.toast('Key saved'); after(); };
PF.acts['asst-key-test'] = async () => { const r = await PF.post('/api/assistant/test-key', {}); PF.toast(r.message); };
document.addEventListener('change', async e => { const el = e.target; if (!el.matches?.('[data-asst-toggle]')) return; try { await PF.put('/api/assistant/settings', { agents: { [el.dataset.agent]: el.checked } }); PF.toast(el.checked ? 'Turned on' : 'Turned off'); } catch (err) { el.checked = !el.checked; PF.toast(err.message || 'Could not save'); } });
})();
/* little badge on Home showing how many suggestions wait */
new MutationObserver(() => { const b = document.getElementById('asst-n'); if (b && !b.dataset.l) { b.dataset.l = 1; PF.get('/api/assistant/count').then(r => { if (r.pending) b.textContent = ' · ' + r.pending; }).catch(() => { }); } }).observe(document.body, { childList: true, subtree: true });

(() => {
const { esc, fmt } = PF;
/* Say it: type a sentence, check the draft, save */
const kindWord = k => k === 'in' ? 'Money in' : 'Money out';
PF.acts.say = () => PF.sheet(`<div class="head"><h2>Say it</h2><button class="x" data-act="close" aria-label="Close">×</button></div>
  <p class="muted sm">Type it like you would text a friend, e.g. <i>Sold 3 bags of rice to Ade, 150k</i>. You check it before it is saved.</p>
  <textarea class="inp" id="say-in" rows="2" maxlength="300" placeholder="Sold … / Bought … / Paid …" style="width:100%"></textarea>
  <div id="say-out"></div><button class="btn block" data-act="say-go" style="margin-top:10px">Read it</button>`);
PF.acts['say-go'] = async () => {
  const text = document.getElementById('say-in').value.trim(); if (text.length < 3) return PF.toast('Type what happened first');
  const d = await PF.post('/api/capture', { text }); PF._say = d;
  const cat = PF.state.meta?.categories?.find(c => c.id === d.category_id), acc = PF.state.meta?.accounts?.find(a => a.id === d.account_id);
  document.getElementById('say-out').innerHTML = `<div class="card" style="margin-top:12px">
    ${d.ok ? `<div class="lbl">${kindWord(d.kind)}${d.ai ? ' · ✨ AI decided direction' : ''}</div><b class="mono" style="font-size:1.4rem">${fmt(d.amount_kobo)}</b>
    <div class="xs muted" style="margin-top:6px">${esc(d.date)} · ${esc(acc?.name || 'Account')}${d.party_name ? ' · ' + esc(d.party_name) : ''}${cat ? ' · ' + esc(cat.name) : ' · no category yet'}</div>
    <div class="row" style="gap:8px;margin-top:10px"><button class="btn" data-act="say-save">Save entry</button><button class="btn ghost" data-act="close">Cancel</button></div>`
    : `<b>I need a little more</b><ul class="sm">${d.needs.map(n => `<li>${esc(n)}</li>`).join('')}</ul><div class="xs muted">Add it to your sentence and tap Read it again.</div>`}
    ${d.hint ? `<div class="xs" style="margin-top:8px">💡 ${esc(d.hint)}</div>` : ''}</div>`;
};
PF.acts['say-save'] = async () => {
  const d = PF._say; if (!d?.ok) return;
  await PF.post('/api/txns', { kind: d.kind, amount_kobo: d.amount_kobo, account_id: d.account_id, date: d.date, category_id: d.category_id, party_id: d.party_id, note: d.note });
  PF.closeSheet?.(); PF.toast('Saved'); PF.render();
};
})();

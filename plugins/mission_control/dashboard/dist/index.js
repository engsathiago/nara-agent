const root = document.createElement('div');
root.className = 'nara-office';
root.innerHTML = `
  <header><div><span class="eyebrow">MISSION CONTROL</span><h1>Nara Office</h1></div>
    <div class="live"><i></i><span>estado real</span></div></header>
  <section class="metrics" id="metrics"></section>
  <main><section class="floor"><div class="section-title"><h2>Missões e equipe</h2><span id="updated"></span></div>
    <p class="action-status" id="action-status" role="status" aria-live="polite"></p>
    <div class="missions" id="missions"></div></section>
    <aside><div class="panel"><h2>Lacunas</h2><div id="gaps"></div></div>
      <div class="panel"><h2>Frota</h2><div id="fleet"></div></div>
      <div class="panel"><h2>Laboratórios</h2><div id="labs"></div></div>
      <div class="panel"><h2>Competências</h2><div id="competence"></div></div></aside></main>`;
document.currentScript?.parentElement?.appendChild(root) || document.body.appendChild(root);

const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#039;'}[c]));
const badge = (text, cls='') => `<span class="badge ${cls}">${esc(text)}</span>`;
const actionButtons = m => {
  const actions = [];
  if (['planned', 'waiting'].includes(m.status)) actions.push(['resume', 'Retomar']);
  if (['draft', 'planned', 'running', 'waiting', 'needs_input'].includes(m.status)) actions.push(['cancel', 'Cancelar']);
  return actions.length ? `<div class="mission-actions">${actions.map(([action,label]) =>
    `<button type="button" data-action="${action}" data-mission-id="${esc(m.mission_id)}" data-version="${m.version}" data-unresolved="${m.unresolved_effect_count}">${label}</button>`
  ).join('')}</div>` : '';
};
let actionPending = false;
function render(data) {
  const s = data.summary;
  document.querySelector('#metrics').innerHTML = [
    ['Missões',s.missions],['Ativas',s.active],['Workers',s.workers],['Artefatos',s.artifacts]
  ].map(([k,v])=>`<article><strong>${v}</strong><span>${k}</span></article>`).join('');
  document.querySelector('#missions').innerHTML = data.missions.length ? data.missions.map(m => `
    <article class="mission ${esc(m.status)}"><div class="mission-head"><div><small>${esc(m.mission_id)}</small><h3>${esc(m.objective)}</h3></div>${badge(m.status,m.status)}</div>
    <div class="workstations">${m.workers.length ? m.workers.map(w=>`<div class="worker"><span class="avatar">${esc((w.worker_id||'W').slice(-2))}</span><div><b>${esc(w.worker_id)}</b><small>${esc(w.task_id)} · ${esc(w.model||'modelo herdado')}</small></div>${badge(w.status)}</div>`).join('') : '<p class="empty">Nenhum worker ativo</p>'}</div>
    <footer>${m.tasks.map(t=>badge(`${t.task_id}: ${t.status}`)).join('')}
    ${m.unresolved_effect_count ? badge(`${m.unresolved_effect_count} efeito(s) sem reconciliação`, 'blocked') : ''}
    <span>${m.artifact_count} artefatos</span></footer>
    ${actionButtons(m)}</article>`).join('') : '<div class="zero">Nenhuma missão registrada.</div>';
  document.querySelectorAll('.mission-actions button').forEach(button => { button.disabled = actionPending; });
  document.querySelector('#gaps').innerHTML = data.gaps.slice(0,8).map(g=>`<div class="row"><div><b>${esc(g.title)}</b><small>${esc(g.category)}</small></div>${badge(`${g.state} · P${g.impact}`,g.state)}</div>`).join('') || '<p class="empty">Fila vazia</p>';
  document.querySelector('#fleet').innerHTML = data.fleet.hosts.map(h=>`<div class="row"><div><b>${esc(h.host_id)}</b><small>${esc(h.environment)}</small></div>${badge(h.status,h.status)}</div>`).join('') || '<p class="empty">Nenhum host registrado</p>';
  const labs = [
    ...(data.trading_lab.labs||[]).map(l=>({name:l.name, detail:`Trading · ${l.mode}`, state:l.killed?'killed':l.paused?'paused':'active'})),
    ...(data.reverse_engineering_lab.investigations||[]).map(i=>({name:i.target_type, detail:`REA · ${i.route}`, state:i.status}))
  ];
  document.querySelector('#labs').innerHTML = labs.map(l=>`<div class="row"><div><b>${esc(l.name)}</b><small>${esc(l.detail)}</small></div>${badge(l.state,l.state)}</div>`).join('') || '<p class="empty">Nenhum laboratório ativo</p>';
  document.querySelector('#competence').innerHTML = data.competencies.slice(0,8).map(c=>`<div class="row"><div><b>${esc(c.category)}</b><small>${esc(c.system?.model||'sistema')}</small></div>${badge(`${Math.round(c.best_score*100)}%`,c.state)}</div>`).join('') || '<p class="empty">Sem provas ainda</p>';
  document.querySelector('#updated').textContent = `atualizado ${new Date().toLocaleTimeString()}`;
}
async function refresh(){
  try { const r=await fetch('/api/plugins/mission-control/state'); if(!r.ok) throw new Error(`${r.status}`); render(await r.json()); root.classList.remove('offline'); }
  catch(e){ root.classList.add('offline'); document.querySelector('#updated').textContent=`indisponível: ${e.message}`; }
}
root.addEventListener('click', async event => {
  const button = event.target.closest('button[data-action]');
  if (!button || !root.contains(button) || actionPending) return;
  const {action, missionId} = button.dataset;
  const expectedVersion = Number(button.dataset.version);
  const unresolved = Number(button.dataset.unresolved || 0);
  if (action === 'cancel' && !window.confirm(
    `Cancelar a missão ${missionId}?${unresolved ? `\n${unresolved} efeito(s) pendente(s) ou desconhecido(s) ainda exigem reconciliação; cancelar não desfaz esses efeitos.` : ''}`
  )) return;
  actionPending = true;
  document.querySelectorAll('.mission-actions button').forEach(item => { item.disabled = true; });
  const status = document.querySelector('#action-status');
  status.textContent = action === 'resume' ? 'Retomando missão…' : 'Cancelando missão…';
  try {
    const response = await fetch(`/api/plugins/mission-control/missions/${encodeURIComponent(missionId)}/actions`, {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({action, expected_version: expectedVersion, request_id: crypto.randomUUID()})
    });
    const result = await response.json();
    if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : `HTTP ${response.status}`);
    status.textContent = `Missão ${missionId}: ${result.mission.status}${result.effect_warning ? ' · Efeitos externos ainda exigem reconciliação.' : ''}`;
    await refresh();
  } catch (error) {
    status.textContent = `Ação não aplicada: ${error.message}`;
    await refresh();
  } finally {
    actionPending = false;
    document.querySelectorAll('.mission-actions button').forEach(item => { item.disabled = false; });
  }
});
refresh(); setInterval(refresh, 3000);

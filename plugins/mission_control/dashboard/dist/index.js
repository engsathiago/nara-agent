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
  if (['planned', 'waiting', 'needs_input'].includes(m.status) && !m.unresolved_effect_count) actions.push(['resume', 'Retomar']);
  if (['draft', 'planned', 'running', 'waiting', 'needs_input'].includes(m.status)) actions.push(['cancel', 'Cancelar']);
  return actions.length ? `<div class="mission-actions">${actions.map(([action,label]) =>
    `<button type="button" data-action="${action}" data-mission-id="${esc(m.mission_id)}" data-version="${m.version}" data-unresolved="${m.unresolved_effect_count}">${label}</button>`
  ).join('')}</div>` : '';
};
let actionPending = false;
let reconciliationEditing = false;
const reconciliationForms = m => m.status === 'needs_input' && m.unresolved_effects.length ? `
  <div class="reconciliation"><b>Conferir no destino antes de retomar</b>
    <p>Observe cada operação no sistema de destino. Registre o resultado e a referência da consulta. A Nara guardará seu relato, sem verificar o destino ou repetir a operação.</p>
    ${m.unresolved_effects.map(effect => `<form data-reconcile data-mission-id="${esc(m.mission_id)}" data-receipt-id="${esc(effect.receipt_id)}" data-version="${m.version}">
      <strong>${esc(effect.receipt_id)} · ${esc(effect.effect_status)}</strong>
      <small>Tarefa ${esc(effect.task_id)} · ${esc(effect.tool)} · ${esc(effect.attempted_at)}</small>
      <small>Destino: ${esc(effect.target)}</small><small>Intenção: ${esc(effect.intention)}</small>
      <label>Resultado observado<select name="status" required><option value="">Selecione</option><option value="confirmed">Efeito confirmado</option><option value="failed">Efeito não ocorreu / falhou</option></select></label>
      <label>Como conferiu<input name="observation_method" required maxlength="200" placeholder="Ex.: consulta ao destino"></label>
      <label>Referência consultada<input name="evidence_reference" required maxlength="500" placeholder="Ex.: ID, URL ou registro consultado"></label>
      <label>O que observou<textarea name="observation" required maxlength="2000"></textarea></label>
      <button type="submit">Registrar conciliação</button>
    </form>`).join('')}
  </div>` : '';
function requestLedgerText(m) {
  const ledger = m.request_cost_ledger;
  if (ledger?.state === 'available' && Number.isFinite(ledger.reserved_usd) && Number.isFinite(ledger.remaining_usd)) {
    const amount = value => Number(value).toLocaleString('pt-BR',{minimumFractionDigits:2,maximumFractionDigits:6});
    return `Reservas conservadoras: US$ ${amount(ledger.reserved_usd)}; disponível para novas reservas: US$ ${amount(ledger.remaining_usd)}. Isso não é cobrança confirmada.`;
  }
  if (ledger?.state === 'not_open') return 'Nenhum ledger de reservas foi aberto para esta missão.';
  if (ledger?.state === 'mismatch') return 'O ledger de reservas não corresponde ao teto declarado.';
  return 'O ledger de reservas está temporariamente indisponível.';
}
function render(data) {
  const s = data.summary;
  document.querySelector('#metrics').innerHTML = [
    ['Missões',s.missions],['Ativas',s.active],['Workers',s.workers],['Artefatos',s.artifacts]
  ].map(([k,v])=>`<article><strong>${v}</strong><span>${k}</span></article>`).join('');
  document.querySelector('#missions').innerHTML = data.missions.length ? data.missions.map(m => `
    <article class="mission ${esc(m.status)}"><div class="mission-head"><div><small>${esc(m.mission_id)}</small><h3>${esc(m.objective)}</h3></div>${badge(m.status,m.status)}</div>
    ${m.worker_budget_usd != null ? `<p class="worker-budget">Teto contratado das requisições da missão: US$ ${esc(Number(m.worker_budget_usd).toLocaleString('pt-BR',{minimumFractionDigits:2,maximumFractionDigits:6}))}. Líder vinculada e workers compartilham esse teto; chamadas anteriores sem teto explícito e entrada durável e custos de ferramentas ficam fora.<br>${requestLedgerText(m)}</p>` : ''}
    <div class="workstations">${m.workers.length ? m.workers.map(w=>`<div class="worker"><span class="avatar">${esc((w.worker_id||'W').slice(-2))}</span><div><b>${esc(w.worker_id)}</b><small>${esc(w.task_id)} · ${esc(w.model||'modelo herdado')}</small></div>${badge(w.status)}</div>`).join('') : '<p class="empty">Nenhum worker ativo</p>'}</div>
    <footer>${m.tasks.map(t=>badge(`${t.task_id}: ${t.status}`)).join('')}
    ${m.unresolved_effect_count ? badge(`${m.unresolved_effect_count} efeito(s) sem reconciliação`, 'blocked') : ''}
    <span>${m.artifact_count} artefatos</span></footer>
    ${reconciliationForms(m)}${actionButtons(m)}</article>`).join('') : '<div class="zero">Nenhuma missão registrada.</div>';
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
async function refresh(force=false){
  if (reconciliationEditing && !force) return;
  try { const r=await fetch('/api/plugins/mission-control/state'); if(!r.ok) throw new Error(`${r.status}`); render(await r.json()); root.classList.remove('offline'); }
  catch(e){ root.classList.add('offline'); document.querySelector('#updated').textContent=`indisponível: ${e.message}`; }
}
root.addEventListener('input', event => { if (event.target.closest('form[data-reconcile]')) reconciliationEditing = true; });
root.addEventListener('submit', async event => {
  const form = event.target.closest('form[data-reconcile]');
  if (!form || actionPending) return;
  event.preventDefault();
  const missionId = form.dataset.missionId;
  const receiptId = form.dataset.receiptId;
  const values = new FormData(form);
  actionPending = true;
  const status = document.querySelector('#action-status');
  status.textContent = `Registrando observação do recibo ${receiptId}…`;
  form.querySelectorAll('button, input, select, textarea').forEach(item => { item.disabled = true; });
  try {
    const response = await fetch(`/api/plugins/mission-control/missions/${encodeURIComponent(missionId)}/receipts/${encodeURIComponent(receiptId)}/reconcile`, {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({status: values.get('status'), observation_method: values.get('observation_method'),
        evidence_reference: values.get('evidence_reference'), observation: values.get('observation'),
        expected_version: Number(form.dataset.version), request_id: crypto.randomUUID()})
    });
    const result = await response.json();
    if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : `HTTP ${response.status}`);
    status.textContent = `Recibo ${receiptId}: ${result.receipt.effect_status}. Confira os demais antes de retomar.`;
  } catch (error) {
    status.textContent = `Conciliação não aplicada: ${error.message}`;
  } finally {
    reconciliationEditing = false;
    actionPending = false;
    await refresh(true);
  }
});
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
    reconciliationEditing = false;
    await refresh(true);
  } catch (error) {
    status.textContent = `Ação não aplicada: ${error.message}`;
    reconciliationEditing = false;
    await refresh(true);
  } finally {
    actionPending = false;
    document.querySelectorAll('.mission-actions button').forEach(item => { item.disabled = false; });
  }
});
refresh(); setInterval(refresh, 3000);

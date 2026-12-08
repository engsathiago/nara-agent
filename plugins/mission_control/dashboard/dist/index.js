const root = document.createElement('div');
root.className = 'nara-office';
root.innerHTML = `
  <header><div><span class="eyebrow">MISSION CONTROL</span><h1>Nara Office</h1></div>
    <div class="live"><i></i><span>estado real</span></div></header>
  <section class="metrics" id="metrics"></section>
  <main><section class="floor"><div class="section-title"><h2>Missões e equipe</h2><span id="updated"></span></div>
    <p class="action-status" id="action-status" role="status" aria-live="polite"></p>
    <div class="missions" id="missions"></div>
    <section class="worker-conversation panel" id="worker-conversation" aria-label="Conversa com worker" hidden>
      <div class="conversation-head"><h2 id="conversation-title">Conversa com worker</h2>
        <button type="button" data-close-conversation>Fechar</button></div>
      <p id="conversation-status" role="status" aria-live="polite"></p>
      <ol id="conversation-messages"></ol>
      <form data-worker-message><label>Mensagem para este worker
        <textarea name="message" maxlength="2000" required></textarea></label>
        <button type="submit">Registrar mensagem</button></form>
    </section></section>
    <aside><div class="panel"><h2>Lacunas</h2><div id="gaps"></div></div>
      <div class="panel"><h2>Frota</h2><div id="fleet"></div></div>
      <div class="panel"><h2>Laboratórios</h2><div id="labs"></div></div>
      <div class="panel"><h2>Competências</h2><div id="competence"></div></div></aside></main>`;
document.currentScript?.parentElement?.appendChild(root) || document.body.appendChild(root);

const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#039;'}[c]));
const badge = (text, cls='') => `<span class="badge ${cls}">${esc(text)}</span>`;
const conversationButton = (mission, worker) => {
  const taskId = worker.task_id;
  const prefix = `kanban:${taskId}:`;
  const runText = worker.lease_id?.startsWith(prefix) ? worker.lease_id.slice(prefix.length) : '';
  const runId = Number(runText);
  if (!runText || !Number.isSafeInteger(runId) || runId < 1 || !mission.tasks.some(task => task.task_id === taskId)) return '';
  return `<button type="button" data-operation="conversation" data-mission-id="${esc(mission.mission_id)}"
    data-lease-id="${esc(worker.lease_id)}" data-run-id="${runId}">Conversar com worker</button>`;
};
const actionButtons = m => {
  const actions = [];
  if (['planned', 'waiting', 'paused', 'needs_input'].includes(m.status) && !m.unresolved_effect_count) actions.push(['resume', 'Retomar']);
  if (['planned', 'running', 'waiting'].includes(m.status) && m.pause_supported !== false) actions.push(['pause', 'Pausar novas ações']);
  if (['draft', 'planned', 'running', 'waiting', 'paused', 'needs_input'].includes(m.status)) actions.push(['cancel', 'Cancelar']);
  return actions.length ? `<div class="mission-actions">${actions.map(([action,label]) =>
    `<button type="button" data-action="${action}" data-mission-id="${esc(m.mission_id)}" data-version="${m.version}" data-unresolved="${m.unresolved_effect_count}">${label}</button>`
  ).join('')}</div>` : '';
};
let actionPending = false;
let reconciliationEditing = false;
let selectedConversation = null;
let conversationRequest = 0;
let messagePending = false;
const assignmentChoices = new Map();
const assignmentKey = (missionId, taskId, assignee='') => `${missionId}\0${taskId}\0${assignee || ''}`;
const taskControls = (mission, profiles) => {
  if (!['planned', 'running', 'waiting', 'paused', 'needs_input'].includes(mission.status)) return '';
  const rows = mission.tasks.map(task => {
    const assignment = task.assignment;
    const key = assignmentKey(mission.mission_id, task.task_id, assignment?.assignee);
    const choices = assignment?.reassignable ? profiles.filter(profile => profile !== assignment.assignee) : [];
    let selected = assignmentChoices.get(key) || '';
    if (selected && !choices.includes(selected)) { assignmentChoices.delete(key); selected = ''; }
    const runId = assignment?.current_run_id;
    const leaseId = `kanban:${task.task_id}:${runId}`;
    const worker = mission.workers.find(item => item.task_id === task.task_id && item.lease_id === leaseId);
    const canStop = ['running', 'waiting', 'paused', 'needs_input'].includes(mission.status)
      && assignment?.status === 'running' && Number.isInteger(runId) && runId > 0
      && worker && ['active', 'claimed'].includes(worker.presence);
    if (!choices.length && !canStop) return '';
    return `<div class="office-task-control"><strong>${esc(task.title || task.task_id)}</strong>
      ${choices.length ? `<label>Perfil responsável: ${esc(assignment.assignee || 'sem atribuição')}
        <select data-assignment-choice data-mission-id="${esc(mission.mission_id)}" data-task-id="${esc(task.task_id)}">
          <option value="">Escolha outro perfil</option>${choices.map(profile => `<option value="${esc(profile)}"${profile === selected ? ' selected' : ''}>${esc(profile)}</option>`).join('')}
        </select></label><button type="button" data-operation="reassign" data-mission-id="${esc(mission.mission_id)}"
          data-task-id="${esc(task.task_id)}" data-assignee="${esc(assignment.assignee || '')}"${selected ? '' : ' disabled'}>Reatribuir tarefa</button>` : ''}
      ${canStop ? `<button type="button" data-operation="stop" data-mission-id="${esc(mission.mission_id)}"
        data-lease-id="${esc(leaseId)}" data-run-id="${runId}">Parar esta execução do agente</button>` : ''}
    </div>`;
  }).filter(Boolean);
  return rows.length ? `<div class="office-task-controls">${rows.join('')}</div>` : '';
};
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
    <div class="workstations">${m.workers.length ? m.workers.map(w=>`<div class="worker"><span class="avatar">${esc((w.worker_id||'W').slice(-2))}</span><div><b>${esc(w.worker_id)}</b><small>${esc(w.task_id)} · ${esc(w.model||'modelo herdado')}</small></div>${conversationButton(m,w)}${badge(w.status)}</div>`).join('') : '<p class="empty">Nenhum worker ativo</p>'}</div>
    <footer>${m.tasks.map(t=>badge(`${t.task_id}: ${t.status}`)).join('')}
    ${m.unresolved_effect_count ? badge(`${m.unresolved_effect_count} efeito(s) sem reconciliação`, 'blocked') : ''}
    <span>${m.artifact_count} artefatos</span></footer>
    ${taskControls(m, data.operator_profiles || [])}${reconciliationForms(m)}${actionButtons(m)}</article>`).join('') : '<div class="zero">Nenhuma missão registrada.</div>';
  root.querySelectorAll('button[data-operation], .mission-actions button').forEach(button => { button.disabled = actionPending || (button.dataset.operation === 'reassign' && !assignmentChoices.get(assignmentKey(button.dataset.missionId, button.dataset.taskId, button.dataset.assignee))); });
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
async function loadConversation() {
  const target = selectedConversation;
  if (!target) return;
  const request = ++conversationRequest;
  const panel = root.querySelector('#worker-conversation');
  try {
    const response = await fetch(`/api/plugins/mission-control/missions/${encodeURIComponent(target.missionId)}/workers/${encodeURIComponent(target.leaseId)}`);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const detail = await response.json();
    if (request !== conversationRequest || selectedConversation !== target) return;
    const available = detail.conversation_available === true && detail.lease?.lease_id === target.leaseId;
    const canSend = available && ['running', 'waiting'].includes(detail.mission?.status)
      && ['active', 'claimed'].includes(detail.lease?.presence);
    panel.querySelector('form[data-worker-message]').hidden = !canSend;
    panel.querySelector('#conversation-status').textContent = target.notice || (available
      ? 'Acompanhe o estado de cada mensagem; aceite não confirma execução.'
      : 'Conversa indisponível para este run.');
    panel.querySelector('#conversation-messages').innerHTML = available && detail.conversation?.length
      ? detail.conversation.map(item => `<li><strong>${item.role === 'operator' ? 'Você' : esc(detail.lease.worker_id)}</strong>
          <small>${esc(item.created_at)}${item.role === 'operator'
            ? ` · ${item.delivery === 'accepted' ? 'Aceita pelo agente; execução não confirmada' : 'Registrada; aguardando agente'}` : ''}</small>
          <p>${esc(item.body)}</p></li>`).join('')
      : '<li class="empty">Nenhuma mensagem neste run.</li>';
  } catch (error) {
    if (request === conversationRequest && selectedConversation === target) {
      panel.querySelector('#conversation-status').textContent = `Conversa indisponível: ${error.message}`;
      panel.querySelector('form[data-worker-message]').hidden = true;
    }
  }
}
async function refresh(force=false){
  if (reconciliationEditing && !force) return;
  try { const r=await fetch('/api/plugins/mission-control/state'); if(!r.ok) throw new Error(`${r.status}`); render(await r.json()); root.classList.remove('offline'); await loadConversation(); }
  catch(e){ root.classList.add('offline'); document.querySelector('#updated').textContent=`indisponível: ${e.message}`; }
}
root.addEventListener('input', event => {
  if (event.target.closest('form[data-reconcile]')) reconciliationEditing = true;
  if (event.target.closest('form[data-worker-message]') && selectedConversation) {
    selectedConversation.requestId = null;
    selectedConversation.notice = null;
  }
});
root.addEventListener('click', event => {
  if (!event.target.closest('button[data-close-conversation]')) return;
  selectedConversation = null;
  conversationRequest++;
  root.querySelector('#worker-conversation').hidden = true;
});
root.addEventListener('change', event => {
  const select = event.target.closest('select[data-assignment-choice]');
  if (!select) return;
  const button = select.closest('.office-task-control').querySelector('button[data-operation="reassign"]');
  const key = assignmentKey(select.dataset.missionId, select.dataset.taskId, button.dataset.assignee);
  if (select.value) assignmentChoices.set(key, select.value);
  else assignmentChoices.delete(key);
  button.disabled = actionPending || !select.value;
});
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
root.addEventListener('submit', async event => {
  const form = event.target.closest('form[data-worker-message]');
  if (!form) return;
  event.preventDefault();
  const target = selectedConversation;
  const textarea = form.querySelector('textarea[name="message"]');
  const body = textarea.value.trim();
  if (!target || !body || messagePending || form.hidden) return;
  const requestId = target.requestId || crypto.randomUUID();
  target.requestId = requestId;
  messagePending = true;
  const button = form.querySelector('button');
  const status = root.querySelector('#conversation-status');
  button.disabled = true;
  target.notice = 'Registrando mensagem…';
  status.textContent = target.notice;
  try {
    const response = await fetch(`/api/plugins/mission-control/missions/${encodeURIComponent(target.missionId)}/workers/${encodeURIComponent(target.leaseId)}/messages`, {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({expected_run_id: target.runId, request_id: requestId, body})
    });
    const result = await response.json();
    if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : `HTTP ${response.status}`);
    if (selectedConversation === target) {
      textarea.value = '';
      target.requestId = null;
      target.notice = 'Mensagem registrada na tarefa. Acompanhe o status abaixo.';
      await loadConversation();
    }
  } catch (error) {
    if (selectedConversation === target) {
      target.notice = `Mensagem não registrada: ${error.message}`;
      status.textContent = target.notice;
    }
  } finally {
    messagePending = false;
    button.disabled = false;
  }
});
root.addEventListener('click', async event => {
  const button = event.target.closest('button[data-operation]');
  if (!button || !root.contains(button) || actionPending) return;
  const {operation, missionId, taskId, leaseId} = button.dataset;
  if (operation === 'conversation') {
    selectedConversation = {missionId, leaseId, runId: Number(button.dataset.runId), requestId: null, notice: null};
    root.querySelector('#conversation-title').textContent = `Conversa · ${leaseId}`;
    root.querySelector('#worker-conversation').hidden = false;
    root.querySelector('#conversation-status').textContent = 'Abrindo conversa…';
    root.querySelector('#conversation-messages').innerHTML = '';
    root.querySelector('form[data-worker-message] textarea[name="message"]').value = '';
    await loadConversation();
    return;
  }
  const selected = operation === 'reassign' ? assignmentChoices.get(assignmentKey(missionId, taskId, button.dataset.assignee)) : null;
  if (operation === 'reassign' && !selected) return;
  if (operation === 'stop' && !window.confirm(`Parar a execução ${leaseId}? Efeitos externos já confirmados não serão desfeitos.`)) return;
  actionPending = true;
  root.querySelectorAll('button[data-operation], .mission-actions button').forEach(item => { item.disabled = true; });
  const status = document.querySelector('#action-status');
  status.textContent = operation === 'stop' ? 'Parando esta execução…' : 'Reatribuindo tarefa…';
  try {
    const path = operation === 'stop'
      ? `/api/plugins/mission-control/missions/${encodeURIComponent(missionId)}/workers/${encodeURIComponent(leaseId)}/stop`
      : `/api/plugins/mission-control/missions/${encodeURIComponent(missionId)}/tasks/${encodeURIComponent(taskId)}/reassign`;
    const body = operation === 'stop'
      ? {expected_run_id: Number(button.dataset.runId)}
      : {profile: selected, expected_assignee: button.dataset.assignee || null};
    const response = await fetch(path, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
    const result = await response.json();
    if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : `HTTP ${response.status}`);
    if (operation === 'reassign') assignmentChoices.delete(assignmentKey(missionId, taskId, button.dataset.assignee));
    status.textContent = operation === 'stop'
      ? (result.terminated ? `Execução da tarefa ${result.task_id} parada.` : `Parada solicitada para ${result.task_id}; aguardando confirmação da saída.`)
      : `Tarefa ${taskId} atribuída a ${result.assignment?.assignee || selected}.`;
  } catch (error) {
    status.textContent = `Ação não aplicada: ${error.message}`;
  } finally {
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
  status.textContent = action === 'resume' ? 'Retomando missão…'
    : action === 'pause' ? 'Pausando novas ações…' : 'Cancelando missão…';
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

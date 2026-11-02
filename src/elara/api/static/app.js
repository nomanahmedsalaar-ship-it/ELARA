/* ELARA Dashboard SPA — vanilla JS, no frameworks. */

(() => {
  'use strict';

  // ─── State ──────────────────────────────────────────────────────────────
  const state = {
    apiBase: '',
    apiKey: '',
    ws: null,
    currentPage: 'dashboard',
  };

  // ─── DOM refs ───────────────────────────────────────────────────────────
  const $ = (s) => document.querySelector(s);
  const $$ = (s) => Array.from(document.querySelectorAll(s));

  // ─── Init ───────────────────────────────────────────────────────────────
  function init() {
    loadSettings();
    wireNav();
    wireActions();
    wireSettings();
    wireModal();
    switchPage('dashboard');
  }

  function loadSettings() {
    const base = localStorage.getItem('elara_api_base') || window.location.origin;
    const key = localStorage.getItem('elara_api_key') || '';
    state.apiBase = base.replace(/\/$/, '');
    state.apiKey = key;
    $('#settingApiBase').value = state.apiBase;
    $('#settingApiKey').value = state.apiKey;
  }

  function api(path) {
    return `${state.apiBase}${path}`;
  }

  function headers() {
    const h = { 'Content-Type': 'application/json' };
    if (state.apiKey) h['X-API-Key'] = state.apiKey;
    return h;
  }

  async function get(path) {
    const r = await fetch(api(path), { headers: headers() });
    if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
    return r.json();
  }

  async function post(path, body) {
    const r = await fetch(api(path), {
      method: 'POST',
      headers: headers(),
      body: JSON.stringify(body || {}),
    });
    if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
    return r.json();
  }

  // ─── Navigation ─────────────────────────────────────────────────────────
  function wireNav() {
    $$('.nav-item').forEach((item) => {
      item.addEventListener('click', () => {
        const page = item.dataset.page;
        switchPage(page);
      });
    });
  }

  function switchPage(page) {
    state.currentPage = page;
    $$('.nav-item').forEach((el) => {
      el.classList.toggle('active', el.dataset.page === page);
    });
    $$('.page').forEach((el) => {
      el.classList.toggle('active', el.id === `page-${page}`);
    });
    const titles = {
      dashboard: 'Dashboard',
      cells: 'Cell Monitor',
      tasks: 'Task Manager',
      memory: 'Memory Inspector',
      logs: 'Live Logs',
      settings: 'Settings',
    };
    $('#pageTitle').textContent = titles[page] || page;

    // Refresh page data
    if (page === 'dashboard') loadDashboard();
    if (page === 'cells') loadCells();
    if (page === 'tasks') loadTasks();
    if (page === 'memory') loadMemory();
    if (page === 'logs') connectLogs();
  }

  // ─── Actions ────────────────────────────────────────────────────────────
  function wireActions() {
    $('#btnRefresh').addEventListener('click', () => {
      if (state.currentPage === 'dashboard') loadDashboard();
      if (state.currentPage === 'cells') loadCells();
      if (state.currentPage === 'tasks') loadTasks();
      if (state.currentPage === 'memory') loadMemory();
    });

    $('#cellKindFilter').addEventListener('change', loadCells);
    $('#cellStateFilter').addEventListener('change', loadCells);

    $('#btnNewTask').addEventListener('click', () => {
      const goal = prompt('Task goal:');
      if (!goal) return;
      post('/v1/tasks', { goal, priority: 'medium' })
        .then(() => loadTasks())
        .catch((e) => alert(e.message));
    });

    $('#btnSemanticSearch').addEventListener('click', () => {
      const q = $('#semanticQuery').value.trim();
      if (!q) return;
      get(`/v1/memory/semantic?q=${encodeURIComponent(q)}`)
        .then((data) => renderSemanticResults(data.results))
        .catch((e) => alert(e.message));
    });

    $('#btnConsolidate').addEventListener('click', () => {
      post('/v1/memory/consolidate')
        .then((data) => {
          const el = $('#consolidateResult');
          el.textContent = `Consolidated ${data.consolidated}`;
          el.classList.add('show');
          setTimeout(() => el.classList.remove('show'), 3000);
        })
        .catch((e) => alert(e.message));
    });
  }

  // ─── Settings ───────────────────────────────────────────────────────────
  function wireSettings() {
    $('#btnSaveSettings').addEventListener('click', () => {
      state.apiBase = $('#settingApiBase').value.replace(/\/$/, '');
      state.apiKey = $('#settingApiKey').value;
      localStorage.setItem('elara_api_base', state.apiBase);
      localStorage.setItem('elara_api_key', state.apiKey);
      alert('Settings saved');
    });
  }

  // ─── Modal ──────────────────────────────────────────────────────────────
  function wireModal() {
    $('#modalClose').addEventListener('click', closeModal);
    $('#modalOverlay').addEventListener('click', (e) => {
      if (e.target === $('#modalOverlay')) closeModal();
    });
  }

  function openModal(title, bodyHtml) {
    $('#modalTitle').textContent = title;
    $('#modalBody').innerHTML = bodyHtml;
    $('#modalOverlay').classList.add('show');
  }

  function closeModal() {
    $('#modalOverlay').classList.remove('show');
  }

  // ─── Dashboard ──────────────────────────────────────────────────────────
  async function loadDashboard() {
    try {
      const [health, cellsData, memoryData] = await Promise.all([
        get('/health'),
        get('/v1/cells'),
        get('/v1/memory/layers'),
      ]);
      renderDashCards(health, cellsData, memoryData);
      renderDashCharts(cellsData, memoryData);
    } catch (e) {
      console.error(e);
    }
  }

  function renderDashCards(health, cellsData, memoryData) {
    const active = cellsData.cells.filter((c) => c.state === 'active').length;
    const total = cellsData.total;
    const memTotal = memoryData.layers.reduce((s, l) => s + l.count, 0);
    $('#dashCards').innerHTML = `
      <div class="card"><h3>Service</h3><div class="value">${health.status}</div></div>
      <div class="card"><h3>Active Cells</h3><div class="value">${active} / ${total}</div></div>
      <div class="card"><h3>Memory Entries</h3><div class="value">${memTotal}</div></div>
      <div class="card"><h3>API Key</h3><div class="value">${state.apiKey ? 'set' : 'missing'}</div></div>
    `;
  }

  function renderDashCharts(cellsData, memoryData) {
    drawBarChart('chartCells', cellsData.cells.map((c) => c.health), cellsData.cells.map((c) => c.kind));
    drawBarChart('chartMemory', memoryData.layers.map((l) => l.count), memoryData.layers.map((l) => l.layer));
  }

  function drawBarChart(canvasId, values, labels) {
    const canvas = document.getElementById(canvasId);
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    const w = canvas.width = canvas.parentElement.clientWidth - 32;
    const h = canvas.height = 220;
    ctx.clearRect(0, 0, w, h);
    const max = Math.max(...values, 1);
    const barW = Math.min(40, (w - 60) / values.length - 4);
    const gap = (w - 60 - barW * values.length) / (values.length + 1);
    ctx.fillStyle = '#8b9dc3';
    values.forEach((v, i) => {
      const x = gap + i * (barW + gap);
      const bh = (v / max) * (h - 40);
      ctx.fillRect(x, h - 20 - bh, barW, bh);
      ctx.fillStyle = '#aab';
      ctx.font = '10px monospace';
      ctx.textAlign = 'center';
      ctx.fillText(labels[i] || '', x + barW / 2, h - 4);
      ctx.fillStyle = '#8b9dc3';
    });
  }

  // ─── Cells ──────────────────────────────────────────────────────────────
  async function loadCells() {
    const kind = $('#cellKindFilter').value;
    const state_filter = $('#cellStateFilter').value;
    let url = '/v1/cells';
    const params = [];
    if (kind) params.push(`kind=${encodeURIComponent(kind)}`);
    if (state_filter) params.push(`state=${encodeURIComponent(state_filter)}`);
    if (params.length) url += '?' + params.join('&');

    const data = await get(url);
    const tbody = $('#cellsTable tbody');
    tbody.innerHTML = data.cells.map((c) => `
      <tr>
        <td>${c.id.slice(0, 12)}...</td>
        <td>${c.name}</td>
        <td><span class="badge">${c.kind}</span></td>
        <td><span class="state state-${c.state}">${c.state}</span></td>
        <td>
          <div class="health-bar"><div class="health-fill" style="width:${c.health}%"></div></div>
          <span>${c.health}</span>
        </td>
        <td>
          <button class="btn btn-xs btn-success" data-action="start" data-id="${c.id}">Start</button>
          <button class="btn btn-xs btn-warning" data-action="stop" data-id="${c.id}">Stop</button>
          <button class="btn btn-xs btn-secondary" data-action="restart" data-id="${c.id}">Restart</button>
        </td>
      </tr>
    `).join('');

    $$('#cellsTable .btn-xs').forEach((btn) => {
      btn.addEventListener('click', () => {
        const id = btn.dataset.id;
        const action = btn.dataset.action;
        post(`/v1/cells/${id}/${action}`)
          .then((res) => {
            alert(`${action}: ${res.current_state}`);
            loadCells();
          })
          .catch((e) => alert(e.message));
      });
    });
  }

  // ─── Tasks ──────────────────────────────────────────────────────────────
  async function loadTasks() {
    const data = await get('/v1/tasks?page_size=50');
    const tbody = $('#tasksTable tbody');
    tbody.innerHTML = data.tasks.map((t) => `
      <tr>
        <td>${t.id.slice(0, 12)}...</td>
        <td>${t.goal}</td>
        <td><span class="state state-${t.status}">${t.status}</span></td>
        <td>${t.priority}</td>
        <td>${t.created_at?.slice(0, 19) || ''}</td>
      </tr>
    `).join('');
  }

  // ─── Memory ─────────────────────────────────────────────────────────────
  async function loadMemory() {
    try {
      const [layers, working] = await Promise.all([
        get('/v1/memory/layers'),
        get('/v1/memory/working'),
      ]);
      $('#memoryLayers').innerHTML = layers.layers.map((l) => `
        <div class="card">
          <h3>${l.layer}</h3>
          <div class="value">${l.count} entries</div>
          <div class="muted">${l.enabled ? 'enabled' : 'disabled'}</div>
        </div>
      `).join('');
      $('#workingMemoryList').innerHTML = working.entries.length
        ? working.entries.map((e) => `
          <div class="memory-entry">
            <div class="memory-role">${e.role}</div>
            <div>${e.content.slice(0, 200)}</div>
            <div class="muted">${e.timestamp?.slice(0, 19)}</div>
          </div>
        `).join('')
        : '<p class="muted">No entries</p>';
    } catch (e) {
      console.error(e);
    }
  }

  function renderSemanticResults(results) {
    $('#semanticResults').innerHTML = results.length
      ? results.map((r) => `
        <div class="memory-entry">
          <div class="muted">sim: ${r.similarity?.toFixed(3)}</div>
          <div>${r.content.slice(0, 300)}</div>
        </div>
      `).join('')
      : '<p class="muted">No results</p>';
  }

  // ─── Logs / WebSocket ───────────────────────────────────────────────────
  function connectLogs() {
    if (state.ws && state.ws.readyState === WebSocket.OPEN) return;
    const proto = window.location.protocol === 'https:' ? 'wss' : 'ws';
    const url = `${proto}://${window.location.host}/v1/live`;
    const ws = new WebSocket(url);
    if (state.apiKey) {
      // Some WS servers accept headers via subprotocol or query; for simplicity
      // we send auth as first message.
    }
    state.ws = ws;
    updateConnStatus('connecting');

    ws.onopen = () => {
      updateConnStatus('connected');
      if (state.apiKey) ws.send(JSON.stringify({ type: 'auth', key: state.apiKey }));
    };

    ws.onmessage = (evt) => {
      const data = JSON.parse(evt.data);
      appendLog(data);
    };

    ws.onclose = () => updateConnStatus('disconnected');
    ws.onerror = () => updateConnStatus('error');
  }

  function updateConnStatus(status) {
    const dot = $('#connStatus');
    const text = $('#connText');
    dot.className = 'status-dot ' + status;
    text.textContent = status;
  }

  function appendLog(data) {
    const box = $('#logContainer');
    const line = document.createElement('div');
    line.className = 'log-line log-' + (data.level || 'info').toLowerCase();
    const ts = data.ts ? data.ts.slice(11, 19) : '';
    const who = data.name || '';
    const msg = data.message || JSON.stringify(data);
    line.textContent = `${ts} [${who}] ${msg}`;
    box.appendChild(line);
    box.scrollTop = box.scrollHeight;
    // keep it short
    while (box.children.length > 500) box.removeChild(box.firstChild);
  }

  // ─── Boot ───────────────────────────────────────────────────────────────
  document.addEventListener('DOMContentLoaded', init);
})();

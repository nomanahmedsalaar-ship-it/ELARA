/* ELARA Dashboard SPA — vanilla JS, no frameworks. */

(() => {
  'use strict';

  // ─── State ──────────────────────────────────────────────────────────────
  const state = {
    apiBase: '',
    apiKey: '',
    jwtToken: localStorage.getItem('elara_jwt') || '',
    ws: null,
    currentPage: 'dashboard',
    role: localStorage.getItem('elara_role') || 'viewer',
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
    const jwt = localStorage.getItem('elara_jwt') || '';
    state.apiBase = base.replace(/\/$/, '');
    state.apiKey = key;
    state.jwtToken = jwt;
    state.role = localStorage.getItem('elara_role') || 'viewer';
    $('#settingApiBase').value = state.apiBase;
    $('#settingApiKey').value = state.apiKey;
    $('#settingJwt').value = state.jwtToken;
    updateRoleBadge(state.role);
  }

  function api(path) {
    return `${state.apiBase}${path}`;
  }

  function headers() {
    const h = { 'Content-Type': 'application/json' };
    if (state.apiKey) h['X-API-Key'] = state.apiKey;
    if (state.jwtToken) h['Authorization'] = 'Bearer ' + state.jwtToken;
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

  async function del(path) {
    const r = await fetch(api(path), { method: 'DELETE', headers: headers() });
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
    const prevPage = state.currentPage;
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
      agents: 'Agent Town',
      visuals: 'Visuals',
      galaxy: 'Galaxy',
      improvements: 'Improvements',
      skills: 'Skills',
      logs: 'Live Logs',
      settings: 'Settings',
    };
    $('#pageTitle').textContent = titles[page] || page;

    // Lazy-load Galaxy module (only on demand)
    if (page === 'galaxy') {
      const existing = document.getElementById('galaxy-section');
      if (existing) {
        unloadGalaxy();
      }
      loadGalaxy();
      return;
    }

    // Clean up Galaxy when switching away
    if (prevPage === 'galaxy') {
      unloadGalaxy();
    }

    // Refresh page data
    if (page === 'dashboard') loadDashboard();
    if (page === 'cells') loadCells();
    if (page === 'tasks') loadTasks();
    if (page === 'memory') loadMemory();
    if (page === 'agents') loadAgents();
    if (page === 'visuals') loadVisuals();
    if (page === 'improvements') loadImprovements();
    if (page === 'skills') loadSkills();
  }

  // ─── Galaxy lazy-load (separate bundle, lazy-loaded via iframe) ───────────
  let galaxyApp = null;

  function loadGalaxy() {
    const main = $('#main');
    const galaxySection = document.getElementById('galaxy-section');
    if (galaxySection) {
      galaxySection.remove();
    }
    const galaxyContent = document.createElement('div');
    galaxyContent.id = 'galaxy-section';
    galaxyContent.innerHTML = `
      <div class="galaxy-page-container">
        <iframe src="/ui/galaxy/" title="Galaxy Agent Environment" style="width:100%;height:100%;border:0;display:block;"></iframe>
      </div>
    `;
    main.appendChild(galaxyContent);
  }

  function unloadGalaxy() {
    const galaxySection = document.getElementById('galaxy-section');
    if (galaxySection) {
      galaxySection.remove();
    }
    galaxyApp = null;
  }

  // ─── Actions ────────────────────────────────────────────────────────────
  function wireActions() {
    $('#btnRefresh').addEventListener('click', () => {
      if (state.currentPage === 'dashboard') loadDashboard();
      if (state.currentPage === 'cells') loadCells();
      if (state.currentPage === 'tasks') loadTasks();
      if (state.currentPage === 'memory') loadMemory();
      if (state.currentPage === 'agents') loadAgents();
      if (state.currentPage === 'visuals') loadVisuals();
      if (state.currentPage === 'improvements') loadImprovements();
      if (state.currentPage === 'skills') loadSkills();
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

    $('#btnNewTemplate').addEventListener('click', () => {
      const name = prompt('Template name:');
      if (!name) return;
      const goal = prompt('Goal template:');
      if (!goal) return;
      post('/v1/tasks/templates', { name, goal_template: goal, priority: 'medium' })
        .then(() => loadTemplates())
        .catch((e) => alert(e.message));
    });

    const consentToggle = $('#memoryConsentToggle');
    consentToggle.addEventListener('change', async () => {
      const previous = !consentToggle.checked;
      const enabling = consentToggle.checked;
      const status = $('#memoryConsentStatus');
      consentToggle.disabled = true;
      status.textContent = enabling ? 'Saving consent…' : 'Revoking consent…';
      if (!enabling && !window.confirm('Turn off personal memory and erase all data in this layer?')) {
        consentToggle.checked = previous;
        consentToggle.disabled = false;
        status.textContent = 'No changes made.';
        return;
      }
      try {
        if (enabling) {
          await post('/v1/memory/consent/user_approved', {});
        } else {
          await del('/v1/memory/consent/user_approved');
        }
        status.textContent = enabling ? 'Personal memory enabled.' : 'Personal memory disabled; saved data erased.';
        await loadMemory();
      } catch (e) {
        consentToggle.checked = previous;
        status.textContent = 'Could not update consent: ' + e.message;
      } finally {
        consentToggle.disabled = false;
      }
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

    // Agent Town
    $('#agentTownCanvas').addEventListener('mousedown', onAgentMouseDown);
    $('#agentTownCanvas').addEventListener('mousemove', onAgentMouseMove);
    $('#agentTownCanvas').addEventListener('mouseup', onAgentMouseUp);

    // Improvements
    $('#btnNewImprovement').addEventListener('click', () => {
      const desc = prompt('Review description:');
      if (!desc) return;
      post('/v1/improvements/review?kind=review', { description: desc, kind: 'review' })
        .then(() => loadImprovements())
        .catch((e) => alert(e.message));
    });
    $('#btnRollback').addEventListener('click', () => {
      post('/v1/improvements/rollback', {})
        .then((res) => alert(res.message))
        .catch((e) => alert(e.message));
    });

    // Skills
    $('#btnInstallSkill').addEventListener('click', () => {
      const name = $('#skillInstallName').value.trim();
      if (!name) return;
      get(`/v1/skills/install?name=${encodeURIComponent(name)}`)
        .then(() => loadSkills())
        .catch((e) => alert(e.message));
    });

    // Auth
    $('#btnLogin').addEventListener('click', doLogin);
    $('#btnRegister').addEventListener('click', doRegister);
    $('#btnLogout').addEventListener('click', doLogout);
    $('#userSwitcher').addEventListener('change', (e) => {
      const val = e.target.value;
      if (val) {
        state.jwtToken = val;
        state.role = 'viewer';
        localStorage.setItem('elara_jwt', val);
        localStorage.setItem('elara_role', 'viewer');
        $('#roleBadge').textContent = 'viewer';
        $('#authStatus').textContent = 'Switched token';
      }
    });
  }

  // ─── Settings ───────────────────────────────────────────────────────────
  function wireSettings() {
    $('#btnSaveSettings').addEventListener('click', () => {
      state.apiBase = $('#settingApiBase').value.replace(/\/$/, '');
      state.apiKey = $('#settingApiKey').value;
      state.jwtToken = $('#settingJwt').value;
      localStorage.setItem('elara_api_base', state.apiBase);
      localStorage.setItem('elara_api_key', state.apiKey);
      if (state.jwtToken) localStorage.setItem('elara_jwt', state.jwtToken);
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
      const [health, cellsData, memoryData, metrics, alerts] = await Promise.all([
        get('/health'),
        get('/v1/cells'),
        get('/v1/memory/layers'),
        get('/v1/system/metrics').catch(() => null),
        get('/v1/system/alerts?limit=10').catch(() => ({alerts: []})),
      ]);
      renderDashCards(health, cellsData, memoryData);
      renderDashCharts(cellsData, memoryData);
      renderSystemMetrics(metrics);
      renderAlertFeed(alerts);
    } catch (e) {
      console.error(e);
    }
  }

  function renderSystemMetrics(metrics) {
    if (!metrics) return;
    const set = (id, valId, pct) => {
      const el = $(id);
      const val = $(valId);
      if (el) el.style.width = pct + '%';
      if (val) val.textContent = pct + '%';
    };
    set('#metricCpu', '#metricCpuVal', metrics.cpu_percent || 0);
    set('#metricRam', '#metricRamVal', metrics.memory_percent || 0);
    set('#metricDisk', '#metricDiskVal', metrics.disk_percent || 0);
  }

  function renderAlertFeed(alerts) {
    const box = $('#alertFeed');
    if (!box || !alerts) return;
    box.innerHTML = (alerts.alerts || []).slice(0, 20).map((a) => `
      <div class="alert-item alert-${a.level?.toLowerCase() || 'info'}">
        <span class="muted">${(a.timestamp || '').slice(11, 19)}</span>
        <span>${a.message || JSON.stringify(a)}</span>
      </div>
    `).join('') || '<p class="muted">No alerts</p>';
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
    loadTemplates();
  }

  async function loadTemplates() {
    try {
      const data = await get('/v1/tasks/templates');
      const box = $('#taskTemplates');
      if (!box) return;
      box.innerHTML = data.length
        ? data.map((t) => `
          <div class="memory-entry">
            <div class="memory-role">${t.name} (${t.priority})</div>
            <div>${t.goal_template?.slice(0, 200)}</div>
            <div class="muted">${t.id}</div>
          </div>
        `).join('')
        : '<p class="muted">No templates</p>';
    } catch (e) {
      console.error('templates', e);
    }
  }

  // ─── Memory ─────────────────────────────────────────────────────────────
  async function loadMemory() {
    const consentCard = $('#memoryConsentCard');
    const consentToggle = $('#memoryConsentToggle');
    if (!state.jwtToken) {
      consentCard.hidden = true;
      $('#memoryLayers').innerHTML = '';
      $('#workingMemoryList').innerHTML = '<p class="muted">Sign in to view account memory.</p>';
      return;
    }
    consentCard.hidden = false;
    try {
      const [layers, working, stats] = await Promise.all([
        get('/v1/memory/layers'),
        get('/v1/memory/working'),
        get('/v1/memory/stats').catch(() => null),
      ]);
      const approvedLayer = layers.layers.find((layer) => layer.layer === 'user_approved');
      consentToggle.checked = Boolean(approvedLayer && approvedLayer.enabled);
      $('#memoryConsentStatus').textContent = consentToggle.checked
        ? 'Personal memory is enabled.'
        : 'Personal memory is disabled.';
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
      renderMemoryStats(stats);
    } catch (e) {
      console.error(e);
    }
  }

  function renderMemoryStats(stats) {
    const box = $('#memoryStats');
    if (!box || !stats) return;
    box.innerHTML = `
      <div class="cards">
        <div class="card"><h3>Total Entries</h3><div class="value">${stats.total_entries || 0}</div></div>
        <div class="card"><h3>Oldest Entry</h3><div class="value">${stats.oldest_entry ? stats.oldest_entry.slice(0, 19) : 'N/A'}</div></div>
        <div class="card"><h3>Pruning Candidates</h3><div class="value">${(stats.pruning_candidates || []).length}</div></div>
      </div>
      <div class="muted" style="margin-top:8px;">Layers: ${Object.entries(stats.layers || {}).map(([k, v]) => `${k}: ${v.count}`).join(', ')}</div>
    `;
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

  // ─── Authentication ─────────────────────────────────────────────────────
  function doLogin() {
    const email = $('#authEmail').value.trim();
    const password = $('#authPassword').value;
    if (!email || !password) { alert('Email and password required'); return; }
    post('/v1/auth/login', { email, password })
      .then((data) => {
        state.jwtToken = data.access_token;
        state.role = data.role;
        localStorage.setItem('elara_jwt', data.access_token);
        localStorage.setItem('elara_role', data.role);
        $('#settingJwt').value = data.access_token;
        updateRoleBadge(data.role);
        $('#authStatus').textContent = `Logged in as ${data.email}`;
        populateUserSwitcher(data.access_token, data.email, data.role);
        if (state.currentPage === 'memory') loadMemory();
      })
      .catch((e) => { $('#authStatus').textContent = e.message; });
  }

  function doRegister() {
    const email = $('#authEmail').value.trim();
    const password = $('#authPassword').value;
    if (!email || !password) { alert('Email and password required'); return; }
    post('/v1/auth/register', { email, password, role: 'viewer' })
      .then((data) => {
        state.jwtToken = data.access_token;
        state.role = data.role;
        localStorage.setItem('elara_jwt', data.access_token);
        localStorage.setItem('elara_role', data.role);
        $('#settingJwt').value = data.access_token;
        updateRoleBadge(data.role);
        $('#authStatus').textContent = `Registered ${email}`;
        if (state.currentPage === 'memory') loadMemory();
      })
      .catch((e) => { $('#authStatus').textContent = e.message; });
  }

  function doLogout() {
    state.jwtToken = '';
    state.role = 'viewer';
    localStorage.removeItem('elara_jwt');
    localStorage.removeItem('elara_role');
    $('#settingJwt').value = '';
    updateRoleBadge('viewer');
    $('#authStatus').textContent = 'Logged out';
    if (state.currentPage === 'memory') loadMemory();
  }

  function updateRoleBadge(role) {
    const badge = $('#roleBadge');
    if (badge) badge.textContent = role;
    // Hide protected elements for viewers
    const canEdit = role === 'admin' || role === 'editor';
    document.querySelectorAll('.protected-editor').forEach((el) => {
      el.style.display = canEdit ? '' : 'none';
    });
  }

  function populateUserSwitcher(token, email, role) {
    const sel = $('#userSwitcher');
    if (!sel) return;
    const opt = document.createElement('option');
    opt.value = token;
    opt.textContent = `${email} (${role})`;
    sel.appendChild(opt);
    sel.value = token;
  }

  // ─── Agents / Agent Town ────────────────────────────────────────────────
  let agentDrag = null;

  async function loadAgents() {
    try {
      const data = await get('/v1/agents/positions');
      drawAgentTown(data.agents);
    } catch (e) {
      console.error('agents', e);
    }
  }

  function drawAgentTown(agents) {
    const canvas = $('#agentTownCanvas');
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    const w = canvas.width;
    const h = canvas.height;
    ctx.clearRect(0, 0, w, h);
    // Grid
    ctx.strokeStyle = '#1a1f2b';
    ctx.lineWidth = 1;
    for (let x = 0; x <= w; x += 50) { ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, h); ctx.stroke(); }
    for (let y = 0; y <= h; y += 50) { ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w, y); ctx.stroke(); }
    // Dots
    const colors = { scout: '#5cb77a', executor: '#6e8ef7', sensory: '#d4a843', artisan: '#d95757' };
    agents.forEach((a) => {
      const cx = (a.x / 100) * w;
      const cy = (a.y / 100) * h;
      ctx.fillStyle = colors[a.kind] || '#8b9ab5';
      ctx.beginPath();
      ctx.arc(cx, cy, 8, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = '#e6e8ee';
      ctx.font = '10px monospace';
      ctx.fillText(a.name, cx + 10, cy + 3);
    });
  }

  function onAgentMouseDown(e) {
    const rect = e.target.getBoundingClientRect();
    const x = ((e.clientX - rect.left) / rect.width) * 100;
    const y = ((e.clientY - rect.top) / rect.height) * 100;
    agentDrag = { x, y };
  }
  function onAgentMouseMove(e) {
    if (!agentDrag) return;
  }
  async function onAgentMouseUp(e) {
    if (!agentDrag) return;
    const rect = e.target.getBoundingClientRect();
    const x = Math.max(0, Math.min(100, ((e.clientX - rect.left) / rect.width) * 100));
    const y = Math.max(0, Math.min(100, ((e.clientY - rect.top) / rect.height) * 100));
    const pos = prompt('Move agent ID to (x,y):', `${x.toFixed(1)},${y.toFixed(1)}`);
    if (!pos) { agentDrag = null; return; }
    const parts = pos.split(',');
    const agentId = parts[0]?.trim() || '';
    const tx = parseFloat(parts[1]);
    const ty = parseFloat(parts[2]);
    if (!agentId || isNaN(tx) || isNaN(ty)) { agentDrag = null; return; }
    try {
      const res = await post('/v1/agents/move', { agent_id: agentId, x: tx, y: ty });
      $('#agentDetails').textContent = `Moved ${agentId} to (${tx.toFixed(2)}, ${ty.toFixed(2)})`;
      loadAgents();
    } catch (err) {
      $('#agentDetails').textContent = 'Move failed: ' + err.message;
    }
    agentDrag = null;
  }

  // ─── Improvements ──────────────────────────────────────────────────────
  async function loadImprovements() {
    try {
      const data = await get('/v1/improvements/recent?limit=50');
      const box = $('#improvementsList');
      if (!box) return;
      box.innerHTML = data.items.length
        ? data.items.map((i) => `
          <div class="memory-entry">
            <div class="memory-role">${i.kind} — ${i.status}</div>
            <div>${i.description}</div>
            <div class="muted">${i.created_at?.slice(0, 19)}</div>
          </div>
        `).join('')
        : '<p class="muted">No improvements</p>';
    } catch (e) {
      console.error('improvements', e);
    }
  }

  // ─── Skills ────────────────────────────────────────────────────────────
  async function loadSkills() {
    try {
      const data = await get('/v1/skills');
      const box = $('#skillsGrid');
      if (!box) return;
      box.innerHTML = data.skills.length
        ? data.skills.map((s) => `
          <div class="card">
            <h3>${s.name}</h3>
            <div class="muted">${s.description || 'No description'}</div>
            <div class="muted">Installed: ${s.installed_at?.slice(0, 10)}</div>
            <button class="btn btn-xs btn-warning" data-action="uninstall" data-id="${s.id}">Uninstall</button>
          </div>
        `).join('')
        : '<p class="muted">No skills installed</p>';
      $$('#skillsGrid .btn-xs').forEach((btn) => {
        btn.addEventListener('click', () => {
          const id = btn.dataset.id;
          const action = btn.dataset.action;
          if (action === 'uninstall') {
            fetch(api(`/v1/skills/${id}`), { method: 'DELETE', headers: headers() })
              .then((r) => { if (!r.ok) throw new Error('Delete failed'); return r.json(); })
              .then(() => loadSkills())
              .catch((e) => alert(e.message));
          }
        });
      });
    } catch (e) {
      console.error('skills', e);
    }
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

// ─── Visuals page (3D) refresh hooks ─────────────────────────────────────
function loadVisuals() {
  // The 3D scene is self-bootstrapping from /static/3d/visuals.js
  // (PlayCanvas engine -> TownView -> HologramView -> Voice).
  // Nothing to re-render here; the WS feed drives the scene.
  drawVisuals();
}

function drawVisuals() {
  // PlayCanvas engine resizes against its container automatically.
}


/**
 * ELARA Command Center — Core application
 *
 * Handles:
 *  - Panel navigation (hash-based routing)
 *  - Sidebar collapse/expand (desktop) + mobile drawer
 *  - Workspace split-view toggle
 *  - Keyboard shortcuts
 *  - Global search / command palette
 *  - Settings persistence (localStorage)
 *  - Toast notification system
 *  - Low-performance mode detection
 *  - Fullscreen toggle
 *  - WebSocket connection (if backend supports it)
 */

(function () {
  "use strict";

  // ── State ────────────────────────────────────────────────────────────────
  const state = {
    activePanel: "home",
    sidebarCollapsed: false,
    sidebarMobileOpen: false,
    splitView: false,
    ws: null,
    wsConnected: false,
    settings: {},
    toastQueue: [],
    searchFocused: false,
  };

  const PANE_LIST = [
    { id: "home",            nav: "nav-home",           shortcut: "1" },
    { id: "chat",            nav: "nav-chat",           shortcut: "2" },
    { id: "agents",          nav: "nav-agents",         shortcut: "3" },
    { id: "memory",          nav: "nav-memory",         shortcut: "4" },
    { id: "notifications",   nav: "nav-notifications",  shortcut: "5" },
    { id: "settings",        nav: "nav-settings",       shortcut: "6" },
    { id: "security",        nav: "nav-security",       shortcut: "7" },
  ];

  // ── Utility helpers ──────────────────────────────────────────────────────
  const $ = (sel, ctx = document) => ctx.querySelector(sel);
  const $$ = (sel, ctx = document) => [...ctx.querySelectorAll(sel)];
  const qs = (s) => (s === "" || s === undefined) ? "" : String(s);

  function formatTime(ts) {
    try {
      return new Date(ts).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    } catch (_) { return ""; }
  }

  function el(tag, attrs = {}, ...children) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (k === "className") e.className = v;
      else if (k === "textContent") e.textContent = v;
      else if (k === "innerHTML") e.innerHTML = v;
      else if (k.startsWith("on") && typeof v === "function") e.addEventListener(k.slice(2), v);
      else if (k.startsWith("data-")) e.dataset[k.slice(5)] = v;
      else e.setAttribute(k, v);
    }
    for (const c of children) {
      if (c === null || c === undefined) continue;
      if (typeof c === "string") e.appendChild(document.createTextNode(c));
      else if (c instanceof Node) e.appendChild(c);
    }
    return e;
  }

  // ── Toast system ─────────────────────────────────────────────────────────
  const Toast = {
    container: null,
    init() {
      this.container = $("#toast-container");
      if (!this.container) {
        this.container = el("div", { className: "toast-container", id: "toast-container" });
        document.body.appendChild(this.container);
      }
    },
    show(msg, type = "info", duration = 4500) {
      const icons = { success: "✓", error: "✗", warning: "⚠", info: "ℹ" };
      const toast = el("div", { className: "toast " + type });
      toast.appendChild(el("span", { className: "toast-icon", textContent: icons[type] || icons.info }));
      toast.appendChild(el("span", { className: "toast-msg", textContent: msg }));
      const closeBtn = el("button", { className: "toast-close", textContent: "✕",
        onclick: () => this.dismiss(toast) });
      toast.appendChild(closeBtn);
      this.container.appendChild(toast);
      setTimeout(() => this.dismiss(toast), duration);
    },
    dismiss(toast) {
      if (!toast.parentNode) return;
      toast.classList.add("leaving");
      setTimeout(() => toast.remove(), 200);
    },
  };

  // ── Settings persistence ─────────────────────────────────────────────────
  const Settings = {
    defaults: {
      sidebarCollapsed: false,
      fontSize: 14,
      highContrast: false,
      reducedMotion: false,
      theme: "dark",
      accent: "#22d3ee",
      autoConnect: true,
      autoSave: true,
      showShortcuts: true,
    },
    load() {
      try {
        const raw = localStorage.getItem("elara-settings");
        if (raw) state.settings = { ...this.defaults, ...JSON.parse(raw) };
        else state.settings = { ...this.defaults };
      } catch (_) {
        state.settings = { ...this.defaults };
      }
    },
    save(key, val) {
      if (key) state.settings[key] = val;
      localStorage.setItem("elara-settings", JSON.stringify(state.settings));
    },
    get(key) { return state.settings[key] !== undefined ? state.settings[key] : this.defaults[key]; },
    apply() {
      const s = state.settings;
      // Sidebar
      if (s.sidebarCollapsed) {
        $(".app")?.classList.add("sidebar-collapsed");
        state.sidebarCollapsed = true;
      }
      // Font size
      if (s.fontSize && s.fontSize !== this.defaults.fontSize) {
        document.documentElement.style.setProperty("--font-base", s.fontSize + "px");
        const valEl = $("#fontSizeValue");
        if (valEl) valEl.textContent = s.fontSize + "px";
      }
      // High contrast
      document.documentElement.setAttribute("data-high-contrast", s.highContrast ? "true" : "false");
      // Reduced motion
      document.documentElement.setAttribute("data-reduced-motion", s.reducedMotion ? "true" : "false");
      // Theme
      document.documentElement.setAttribute("data-theme", s.theme);
      // Accent color
      if (s.accent) {
        document.documentElement.style.setProperty("--accent", s.accent);
        // Derive accent-soft from accent (simplified alpha blend)
        document.documentElement.style.setProperty("--accent-soft", s.accent + "24");
        document.documentElement.style.setProperty("--accent-border", s.accent + "73");
      }
    },
  };

  // ── Sidebar ──────────────────────────────────────────────────────────────
  const Sidebar = {
    init() {
      const toggle = $("#sidebarToggle");
      if (toggle) toggle.addEventListener("click", () => this.toggle());
      const backdrop = $(".sidebar-backdrop");
      if (backdrop) backdrop.addEventListener("click", () => this.closeMobile());
    },
    toggle() {
      if (window.innerWidth <= 768) {
        this.openMobile();
      } else {
        state.sidebarCollapsed = !state.sidebarCollapsed;
        $(".app")?.classList.toggle("sidebar-collapsed", state.sidebarCollapsed);
        Settings.save("sidebarCollapsed", state.sidebarCollapsed);
      }
    },
    openMobile() {
      state.sidebarMobileOpen = true;
      $(".app")?.classList.add("sidebar-open");
    },
    closeMobile() {
      state.sidebarMobileOpen = false;
      $(".app")?.classList.remove("sidebar-open");
    },
  };

  // ── Panel navigation ─────────────────────────────────────────────────────
  const Router = {
    init() {
      window.addEventListener("hashchange", () => this.navigate());
      this.navigate();
    },
    navigate() {
      const hash = location.hash.slice(1) || "home";
      if (!PANE_LIST.find(p => p.id === hash)) return;
      this.showPanel(hash);
    },
    showPanel(id) {
      state.activePanel = id;
      // Panels
      $$(".panel").forEach(p => {
        const active = p.id === id;
        p.classList.toggle("active", active);
        p.hidden = !active;
      });
      // Desktop nav
      PANE_LIST.forEach(p => {
        const item = $(`#${p.nav}`);
        if (item) item.classList.toggle("active", p.id === id);
      });
      // Mobile nav
      $$(".mobile-nav-item").forEach(m => {
        const mid = m.getAttribute("data-panel");
        m.classList.toggle("active", mid === id);
      });
      // Close mobile sidebar
      if (window.innerWidth <= 768) Sidebar.closeMobile();
      // Load panel data
      this.loadPanelData(id);
    },
    loadPanelData(id) {
      switch (id) {
        case "home":     PanelHome.load(); break;
        case "chat":     PanelChat.load(); break;
        case "agents":   PanelAgents.load(); break;
        case "memory":   PanelMemory.load(); break;
        case "notifications": PanelNotifications.load(); break;
        case "settings": PanelSettings.load(); break;
        case "security": PanelSecurity.load(); break;
      }
    },
  };

  // ── Panel: Home Dashboard ────────────────────────────────────────────────
  const PanelHome = {
    load() {
      Promise.all([
        (async () => { try { return await ELARA_API.health(); } catch (_) { return null; } })(),
        (async () => { try { return await ELARA_API.status(); } catch (_) { return null; } })(),
        (async () => { try { return await ELARA_API.listAgents(); } catch (_) { return []; } })(),
      ]).then(([health, status, agents]) => this.render(health, status, agents));
    },
    render(health, status, agents) {
      // Connection status indicator
      const statusDot = $(".status-indicator");
      if (statusDot) {
        statusDot.classList.toggle("online", health !== null);
        statusDot.classList.toggle("offline", health === null);
      }

      // System status
      const sysStatus = $("#systemStatus");
      if (sysStatus && health) {
        sysStatus.textContent = health.status || "running";
      }

      // Stats cards
      const statsContainer = $(".stats-grid");
      if (statsContainer) {
        const agentCount = Array.isArray(agents) ? agents.length : 0;
        const cpu = health?.cpu_usage ?? null;
        const mem = health?.memory_usage ?? null;
        const uptime = health?.uptime ?? null;

        statsContainer.innerHTML = `
          <div class="stat-card">
            <span class="stat-label">System</span>
            <span class="stat-value accent">${health?.status || "unknown"}</span>
            <span class="stat-sub">${health?.version || ""}</span>
          </div>
          <div class="stat-card">
            <span class="stat-label">Agents</span>
            <span class="stat-value">${agentCount}</span>
            <span class="stat-sub">${Array.isArray(agents) ? agents.filter(a => a?.state === "running").length : 0} running</span>
          </div>
          <div class="stat-card">
            <span class="stat-label">CPU</span>
            <span class="stat-value">${cpu !== null ? cpu.toFixed(1) + "%" : "—"}</span>
            <span class="stat-sub">${health?.processes !== undefined ? health.processes + " processes" : ""}</span>
          </div>
          <div class="stat-card">
            <span class="stat-label">Memory</span>
            <span class="stat-value">${mem !== null ? mem.toFixed(1) + "%" : "—"}</span>
            <span class="stat-sub">${health?.memory_used ? Math.round(health.memory_used / 1048576) + " MB used" : ""}</span>
          </div>
          <div class="stat-card">
            <span class="stat-label">Uptime</span>
            <span class="stat-value">${uptime ? this.fmtUptime(uptime) : "—"}</span>
            <span class="stat-sub">ELARA backend</span>
          </div>
        `;
      }

      // Metrics grid
      const metricsGrid = $(".metrics-grid");
      if (metricsGrid && health) {
        const cpuVal = health.cpu_usage ?? 0;
        const memVal = health.memory_usage ?? 0;
        const cpuClass = cpuVal > 80 ? "danger" : cpuVal > 60 ? "warn" : "";
        const memClass = memVal > 80 ? "danger" : memVal > 60 ? "warn" : "";
        metricsGrid.innerHTML = `
          <div class="metric-card">
            <div class="metric-head">
              <span class="metric-name">CPU Usage</span>
              <span class="metric-val">${cpuVal.toFixed(1)}%</span>
            </div>
            <div class="health-bar"><div class="health-fill ${cpuClass}" style="width:${Math.min(cpuVal,100)}%"></div></div>
          </div>
          <div class="metric-card">
            <div class="metric-head">
              <span class="metric-name">Memory</span>
              <span class="metric-val">${memVal.toFixed(1)}%</span>
            </div>
            <div class="health-bar"><div class="health-fill ${memClass}" style="width:${Math.min(memVal,100)}%"></div></div>
          </div>
          <div class="metric-card">
            <div class="metric-head">
              <span class="metric-name">Processes</span>
              <span class="metric-val">${health.processes || "—"}</span>
            </div>
          </div>
          <div class="metric-card">
            <div class="metric-head">
              <span class="metric-name">Tasks Active</span>
              <span class="metric-val">${health.active_tasks ?? "—"}</span>
            </div>
          </div>
        `;
      }
    },
    fmtUptime(seconds) {
      if (!seconds) return "—";
      const h = Math.floor(seconds / 3600);
      const m = Math.floor((seconds % 3600) / 60);
      return h > 0 ? h + "h " + m + "m" : m + "m";
    },
  };

  // ── Panel: Chat ──────────────────────────────────────────────────────────
  const PanelChat = {
    messages: [],
    load() {
      // If no messages for the current session, show welcome
      if (!this.messages.length) {
        const container = $(".chat-messages");
        if (container && !container.children.length) {
          container.appendChild(el("div", { className: "empty-state" },
            el("div", { innerHTML: "◈" }),
            el("div", { textContent: "ELARA Chat" }),
            el("div", { className: "muted", textContent: "Start a conversation with your agent." }),
          ));
        }
      }
      this.bindInputs();
    },
    bindInputs() {
      const form = $(".chat-input-form");
      if (!form) return;
      form.addEventListener("submit", (e) => {
        e.preventDefault();
        this.send();
      });

      // Mic button
      const micBtn = $("#micButton");
      if (micBtn) {
        micBtn.addEventListener("click", () => this.toggleSpeech());
      }
    },
    async send() {
      const input = $(".chat-input");
      if (!input) return;
      const text = input.value.trim();
      if (!text) return;
      input.value = "";
      input.style.height = "";

      // Append user message
      this.appendMessage("user", text);

      // Show typing indicator
      const typingEl = el("div", { className: "chat-msg assistant typing" },
        el("div", { className: "chat-msg-avatar", textContent: "E" }),
        el("div", { className: "chat-msg-body" },
          el("div", { className: "chat-msg-role", textContent: "ELARA" }),
          el("div", { className: "chat-msg-content" }),
        ));
      const container = $(".chat-messages");
      if (container) container.appendChild(typingEl);
      container?.scrollTo({ top: container.scrollHeight, behavior: "smooth" });

      try {
        const res = await ELARA_API.chat({ message: text });
        typingEl.remove();
        const reply = res?.reply || res?.response || res?.result || "";
        this.appendMessage("assistant", reply);
      } catch (err) {
        typingEl.remove();
        this.appendMessage("assistant", "⚠ Error: " + err.message);
      }
    },
    appendMessage(role, text) {
      const container = $(".chat-messages");
      if (!container) return;
      // Remove empty state if present
      const empty = $(".empty-state", container);
      if (empty) empty.remove();

      const msg = el("div", { className: "chat-msg " + role });
      const avatar = el("div", { className: "chat-msg-avatar",
        textContent: role === "user" ? "U" : "E" });
      msg.appendChild(avatar);

      const body = el("div", { className: "chat-msg-body" });
      body.appendChild(el("div", { className: "chat-msg-role",
        textContent: role === "user" ? "You" : "ELARA" }));

      const content = el("div", { className: "chat-msg-content" });
      // Simple code block rendering
      if (text.includes("```")) {
        const parts = text.split(/(```)/g);
        let inCode = false;
        for (const part of parts) {
          if (part === "```") {
            inCode = !inCode;
            continue;
          }
          if (inCode) {
            const pre = el("pre");
            pre.appendChild(el("code", { textContent: part.trim() }));
            content.appendChild(pre);
          } else {
            content.appendChild(document.createTextNode(part));
          }
        }
      } else {
        content.textContent = text;
      }
      body.appendChild(content);
      msg.appendChild(body);
      container.appendChild(msg);
      container.scrollTo({ top: container.scrollHeight, behavior: "smooth" });

      this.messages.push({ role, text, time: Date.now() });
    },
    // ── Speech recognition ──
    recognition: null,
    listening: false,
    toggleSpeech() {
      if (!("webkitSpeechRecognition" in window) && !("SpeechRecognition" in window)) {
        Toast.show("Speech recognition not supported in this browser", "warning");
        return;
      }
      if (this.listening) {
        this.stopListening();
      } else {
        this.startListening();
      }
    },
    startListening() {
      const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
      this.recognition = new SR();
      this.recognition.continuous = false;
      this.recognition.interimResults = true;
      this.recognition.lang = "en-US";

      this.recognition.onresult = (e) => {
        const input = $(".chat-input");
        if (!input) return;
        let interim = "", finalText = "";
        for (let i = e.resultIndex; i < e.results.length; i++) {
          const t = e.results[i][0].transcript;
          if (e.results[i].isFinal) finalText += t;
          else interim += t;
        }
        input.value += finalText + interim;
        input.style.height = "";
        input.style.height = input.scrollHeight + "px";
      };

      this.recognition.onend = () => { this.listening = false; };
      this.recognition.onerror = () => { this.listening = false; };

      this.listening = true;
      this.recognition.start();
      $("#micButton")?.classList.add("recording");
    },
    stopListening() {
      if (this.recognition) this.recognition.stop();
      this.listening = false;
      $("#micButton")?.classList.remove("recording");
    },
  };

  // ── Panel: Agents ────────────────────────────────────────────────────────
  const PanelAgents = {
    agents: [],
    load() {
      this.fetchAgents();
      this.fetchMap();
    },
    async fetchAgents() {
      try {
        this.agents = await ELARA_API.listAgents();
        this.renderTable();
      } catch (err) {
        Toast.show("Failed to load agents: " + err.message, "error");
      }
    },
    async fetchMap() {
      try {
        const data = await ELARA_API.getAgentMap();
        this.renderMap(data);
      } catch (_) { /* map may not be available */ }
    },
    renderTable() {
      const tableBody = $("#agentTableBody");
      if (!tableBody || !Array.isArray(this.agents)) return;
      tableBody.innerHTML = "";
      this.agents.forEach(agent => {
        const name = agent.name || agent.id || "unnamed";
        const state = agent.state || agent.status || "unknown";
        const stateClass = state === "running" ? "success" : state === "error" ? "danger" : state === "idle" ? "warning" : "info";
        const task = agent.current_task || agent.last_task || "—";
        const row = el("tr", {
          onclick: () => this.selectAgent(agent),
          style: "cursor:pointer",
        });
        row.innerHTML = `
          <td><strong style="color:var(--text)">${esc(name)}</strong></td>
          <td><span class="badge badge-${stateClass}">${esc(state)}</span></td>
          <td style="max-width:200px;overflow:hidden;text-overflow:ellipsis">${esc(task)}</td>
        `;
        tableBody.appendChild(row);
      });
      if (!this.agents.length) {
        tableBody.innerHTML = `<tr><td colspan="3" style="text-align:center;padding:30px;color:var(--muted)">No agents found</td></tr>`;
      }
    },
    selectAgent(agent) {
      const detail = $(".agent-detail");
      if (!detail) return;
      detail.innerHTML = `
        <h4>Agent: ${esc(agent.name || agent.id || "unnamed")}</h4>
        <dl class="detail-list">
          <dt>ID</dt><dd>${esc(String(agent.id || "—"))}</dd>
          <dt>State</dt><dd>${esc(agent.state || agent.status || "—")}</dd>
          <dt>Task</dt><dd>${esc(agent.current_task || "—")}</dd>
          <dt>Memory</dt><dd>${agent.memory_used ? agent.memory_used + " MB" : "—"}</dd>
          <dt>Created</dt><dd>${agent.created_at || "—"}</dd>
        </dl>
        <div class="detail-actions">
          <button class="btn" onclick="app.reloadAgents()">↻ Refresh</button>
          <button class="btn btn-danger" onclick="app.deleteAgent('${esc(String(agent.id))}')">Delete</button>
        </div>
      `;
    },
    renderMap(data) {
      const canvas = $("#agentsCanvas");
      if (!canvas) return;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;

      const rect = canvas.parentElement.getBoundingClientRect();
      canvas.width = rect.width;
      canvas.height = rect.height;

      // Clear
      ctx.clearRect(0, 0, canvas.width, canvas.height);

      // Simple node layout
      const nodes = data.nodes || [];
      if (!nodes.length) {
        ctx.fillStyle = "#64748b";
        ctx.font = "13px sans-serif";
        ctx.textAlign = "center";
        ctx.fillText("Agent map not available", canvas.width / 2, canvas.height / 2);
        return;
      }

      // Draw nodes
      const colorMap = { running: "#4ade80", idle: "#facc15", error: "#f87171", offline: "#64748b" };
      nodes.forEach((node, i) => {
        const x = (canvas.width * (i + 1)) / (nodes.length + 1);
        const y = canvas.height / 2;
        const r = 18;
        ctx.beginPath();
        ctx.arc(x, y, r, 0, Math.PI * 2);
        ctx.fillStyle = colorMap[node.state || node.status] || colorMap.offline;
        ctx.fill();
        ctx.strokeStyle = "#243044";
        ctx.lineWidth = 2;
        ctx.stroke();
        // Label
        ctx.fillStyle = "#e8edf5";
        ctx.font = "11px sans-serif";
        ctx.textAlign = "center";
        ctx.fillText(node.name || node.id || "agent", x, y + r + 16);
      });

      // Draw edges if available
      if (data.edges) {
        ctx.strokeStyle = "rgba(34,211,238,0.3)";
        ctx.lineWidth = 1;
        data.edges.forEach(edge => {
          const from = nodes.find(n => n.id === edge.from);
          const to = nodes.find(n => n.id === edge.to);
          if (!from || !to) return;
          const fromIdx = nodes.indexOf(from);
          const toIdx = nodes.indexOf(to);
          ctx.beginPath();
          ctx.moveTo((canvas.width * (fromIdx + 1)) / (nodes.length + 1), canvas.height / 2);
          ctx.lineTo((canvas.width * (toIdx + 1)) / (nodes.length + 1), canvas.height / 2);
          ctx.stroke();
        });
      }
    },
  };

  // ── Panel: Memory ────────────────────────────────────────────────────────
  const PanelMemory = {
    load() {
      this.loadStatus();
      this.loadEpisodic();
    },
    async loadStatus() {
      try {
        const s = await ELARA_API.memoryStatus();
        const container = $(".memory-stats");
        if (!container) return;
        const total = s.total_entries ?? 0;
        const episodic = s.episodic_entries ?? 0;
        const semantic = s.semantic_entries ?? 0;
        const procedural = s.procedural_entries ?? 0;
        container.innerHTML = `
          <h4>Memory Stats</h4>
          <dl>
            <dt>Total</dt><dd>${total}</dd>
            <dt>Episodic</dt><dd>${episodic}</dd>
            <dt>Semantic</dt><dd>${semantic}</dd>
            <dt>Procedural</dt><dd>${procedural}</dd>
          </dl>
        `;
        // Update layer counts
        const layers = $$(".memory-layer-count");
        layers.forEach(l => {
          if (l.textContent.includes("Episodic")) l.textContent = episodic + " entries";
          else if (l.textContent.includes("Semantic")) l.textContent = semantic + " entries";
          else if (l.textContent.includes("Procedural")) l.textContent = procedural + " entries";
        });
      } catch (_) {}
    },
    async loadEpisodic() {
      try {
        const entries = await ELARA_API.getEpisodic();
        const container = $("#episodicContent");
        if (!container) return;
        if (!Array.isArray(entries) || !entries.length) {
          container.innerHTML = `<div class="empty-state"><div class="muted">No episodic memories</div></div>`;
          return;
        }
        container.innerHTML = "";
        entries.forEach(entry => {
          const item = el("div", { className: "memory-entry" });
          const role = el("div", { className: "memory-entry-role",
            textContent: entry.role || entry.type || "memory" });
          item.appendChild(role);
          const body = el("div", { className: "memory-entry-body" });
          const content = el("div", { className: "memory-entry-content",
            textContent: entry.content || entry.text || "" });
          body.appendChild(content);
          const meta = el("div", { className: "memory-entry-meta",
            textContent: entry.timestamp ? formatTime(entry.timestamp) : "" });
          body.appendChild(meta);
          item.appendChild(body);
          container.appendChild(item);
        });
      } catch (_) {}
    },
  };

  // ── Panel: Notifications ─────────────────────────────────────────────────
  const PanelNotifications = {
    load() {
      // Best-effort fetch from backend; falls back to empty
      ELARA_API.listNotifications()
        .then(list => { this.render(Array.isArray(list) ? list : []); })
        .catch(() => { this.render([]); });
    },
    render(items) {
      const list = $(".notifications-list");
      if (!list) return;
      if (!items.length) {
        list.innerHTML = `<div class="notifications-empty">
          <div style="font-size:36px;opacity:0.4">🔔</div>
          <div>No notifications</div>
          <div class="muted">You're all caught up</div>
        </div>`;
        return;
      }
      list.innerHTML = "";
      const typeMap = { info: "ℹ", warning: "⚠", error: "✗", success: "✓" };
      items.forEach(n => {
        const type = n.type || "info";
        const item = el("div", { className: "notification-item" + (n.unread ? " unread" : "") });
        item.appendChild(el("div", { className: "notification-icon " + type,
          textContent: typeMap[type] || "ℹ" }));
        const body = el("div", { className: "notification-body" });
        body.appendChild(el("div", { className: "notification-title",
          textContent: n.title || "Notification" }));
        body.appendChild(el("div", { className: "notification-text",
          textContent: n.message || n.text || "" }));
        item.appendChild(body);
        item.appendChild(el("div", { className: "notification-time",
          textContent: n.timestamp ? formatTime(n.timestamp) : "" }));
        list.appendChild(item);
      });
    },
  };

  // ── Panel: Security ──────────────────────────────────────────────────────
  const PanelSecurity = {
    load() {
      this.loadStatus();
      this.loadAudit();
    },
    async loadStatus() {
      try {
        const data = await ELARA_API.securityStatus();
        const threatLevel = $(".threat-level");
        if (threatLevel) {
          const level = data.threat_level || "low";
          const score = data.score ?? 0;
          threatLevel.textContent = level.toUpperCase();
          threatLevel.className = "threat-level" + (level === "elevated" ? " elevated" : level === "high" ? " high" : "");
          const scoreEl = $(".threat-score");
          if (scoreEl) scoreEl.textContent = "Score: " + score + " / 100";
        }

        // Threat factors
        const factorsContainer = $(".threat-breakdown");
        if (factorsContainer && data.factors) {
          factorsContainer.innerHTML = "";
          for (const [name, val] of Object.entries(data.factors)) {
            const v = typeof val === "number" ? val : parseInt(val) || 0;
            const barColor = v > 70 ? "var(--danger)" : v > 40 ? "var(--warning)" : "var(--success)";
            factorsContainer.appendChild(el("div", { className: "threat-factor" },
              el("span", { className: "threat-factor-name", textContent: name }),
              el("div", { className: "threat-factor-bar" },
                el("div", { style: `width:${v}%;background:${barColor}` })),
              el("span", { className: "threat-factor-val", textContent: v }),
            ));
          }
        }

        // Access stats
        const accessContainer = $(".access-stats");
        if (accessContainer) {
          accessContainer.innerHTML = `
            <div class="access-stat"><div class="access-stat-val">${data.active_connections ?? 0}</div><div class="access-stat-label">Active</div></div>
            <div class="access-stat"><div class="access-stat-val">${data.rejected_requests ?? 0}</div><div class="access-stat-label">Blocked</div></div>
            <div class="access-stat"><div class="access-stat-val">${data.anomalies ?? 0}</div><div class="access-stat-label">Anomalies</div></div>
          `;
        }

        // Auth events
        const authLog = $(".recent-auth");
        if (authLog && Array.isArray(data.recent_auth)) {
          authLog.innerHTML = "";
          data.recent_auth.forEach(evt => {
            authLog.appendChild(el("div", { className: "auth-event" },
              el("span", { className: "auth-event-time", textContent: formatTime(evt.timestamp || evt.time) }),
              el("span", { className: "auth-event-msg", textContent: evt.event || evt.message || "" }),
            ));
          });
        }
      } catch (err) {
        const threatLevel = $(".threat-level");
        if (threatLevel) threatLevel.textContent = "UNKNOWN";
        Toast.show("Security status unavailable: " + err.message, "warning");
      }
    },
    async loadAudit() {
      try {
        const entries = await ELARA_API.auditLog(30);
        const log = $(".audit-log");
        if (!log) return;
        log.innerHTML = "";
        if (!Array.isArray(entries) || !entries.length) {
          log.textContent = "No audit entries.";
          return;
        }
        entries.forEach(e => {
          const level = (e.level || e.severity || "info").toLowerCase();
          const line = el("div", { className: "audit-line" });
          line.appendChild(el("span", { className: "audit-line-time",
            textContent: formatTime(e.timestamp || e.time) }));
          line.appendChild(el("span", { className: "audit-line-level " + level,
            textContent: level }));
          line.appendChild(el("span", { className: "audit-line-msg",
            textContent: e.message || e.action || "" }));
          log.appendChild(line);
        });
      } catch (_) {}
    },
    async runScan() {
      // Endpoint not implemented — feature coming soon.
      // The button is disabled in the HTML with a tooltip.
      Toast.show("Security scan is not yet available", "info");
    },
  };

  // ── Panel: Settings ──────────────────────────────────────────────────────
  const PanelSettings = {
    load() {
      const s = state.settings;
      // Font size
      const fsInput = $("#fontSize");
      if (fsInput) { fsInput.value = s.fontSize; this.updateFontPreview(); }
      // Toggles
      const hcToggle = $("#highContrastToggle");
      if (hcToggle) hcToggle.checked = s.highContrast;
      const rmToggle = $("#reducedMotionToggle");
      if (rmToggle) rmToggle.checked = s.reducedMotion;
      const autoConnToggle = $("#autoConnectToggle");
      if (autoConnToggle) autoConnToggle.checked = s.autoConnect;
      // Theme
      $$(".theme-option").forEach(to => {
        const theme = to.getAttribute("data-theme");
        to.classList.toggle("active", theme === s.theme);
      });
      // Accent
      $$(".accent-option").forEach(ao => {
        ao.classList.toggle("active", ao.getAttribute("data-color") === s.accent);
      });
      // Auth status
      if (typeof ELARA_API !== "undefined") {
        this.checkAuth();
        this.initWhatsAppControls();
        this.loadWhatsAppStatus();
        if (!this.whatsAppStatusTimer) {
          this.whatsAppStatusTimer = setInterval(() => {
            const panel = $("#settings-api");
            if (panel && !panel.hidden) this.loadWhatsAppStatus();
          }, 5000);
        }
      }
    },
    async loadPendingUsers() {
      const list = $("#pendingUsersList");
      const status = $("#pendingUsersStatus");
      const refresh = $("#btnRefreshPendingUsers");
      if (!list) return;
      if (refresh) refresh.disabled = true;
      if (status) status.textContent = "Loading pending accounts…";
      list.replaceChildren();
      try {
        const data = await ELARA_API.listPendingUsers();
        const users = Array.isArray(data?.users) ? data.users : [];
        if (!users.length) {
          if (status) status.textContent = "No accounts are waiting for approval.";
          return;
        }
        if (status) status.textContent = users.length + " account(s) waiting";
        users.forEach(user => {
          const row = document.createElement("div");
          row.className = "setting-group";
          row.style.display = "flex";
          row.style.alignItems = "center";
          row.style.justifyContent = "space-between";
          row.style.gap = "12px";
          row.style.flexWrap = "wrap";
          const details = document.createElement("div");
          const email = document.createElement("strong");
          email.textContent = user.email || "Unknown email";
          const name = document.createElement("div");
          name.className = "setting-help";
          name.textContent = user.name || "Google account";
          details.append(email, name);
          const approve = document.createElement("button");
          approve.type = "button";
          approve.className = "btn btn-primary";
          approve.textContent = "Approve";
          approve.addEventListener("click", async () => {
            approve.disabled = true;
            try {
              await ELARA_API.approveUser(user.email);
              Toast.show("Account approved: " + user.email, "success");
              await this.loadPendingUsers();
            } catch (err) {
              approve.disabled = false;
              Toast.show("Approval failed: " + err.message, "error");
            }
          });
          row.append(details, approve);
          list.append(row);
        });
      } catch (err) {
        if (status) status.textContent = err.status === 403
          ? "Admin permission is required."
          : "Could not load pending accounts: " + err.message;
      } finally {
        if (refresh) refresh.disabled = false;
      }
    },
    initWhatsAppControls() {
      const start = $("#btnWhatsAppStart");
      const refresh = $("#btnWhatsAppRefreshQR");
      const stop = $("#btnWhatsAppStop");
      if (start && !start.dataset.bound) {
        start.dataset.bound = "1";
        start.addEventListener("click", () => this.startWhatsApp());
      }
      if (refresh && !refresh.dataset.bound) {
        refresh.dataset.bound = "1";
        refresh.addEventListener("click", () => this.refreshWhatsAppQR());
      }
      if (stop && !stop.dataset.bound) {
        stop.dataset.bound = "1";
        stop.addEventListener("click", () => this.stopWhatsApp());
      }
    },
    setWhatsAppStatus(message, kind = "") {
      const status = $("#whatsappAccountStatus");
      if (status) {
        status.textContent = message;
        status.className = "auth-status" + (kind ? " " + kind : "");
      }
    },
    showWhatsAppQR(data) {
      const wrap = $("#whatsappQrWrap");
      const image = $("#whatsappQrImage");
      if (wrap && image && data?.qr_data_url) {
        image.src = data.qr_data_url;
        wrap.hidden = false;
      }
    },
    hideWhatsAppQR() {
      const wrap = $("#whatsappQrWrap");
      const image = $("#whatsappQrImage");
      if (wrap) wrap.hidden = true;
      if (image) image.removeAttribute("src");
    },
    async loadWhatsAppStatus() {
      // Ignore late responses from an earlier poll so stale QR/status data
      // cannot overwrite a newer connected or restarted-worker state.
      const requestId = (this.whatsAppStatusRequestId || 0) + 1;
      this.whatsAppStatusRequestId = requestId;
      const start = $("#btnWhatsAppStart");
      const refresh = $("#btnWhatsAppRefreshQR");
      const stop = $("#btnWhatsAppStop");
      try {
        const data = await ELARA_API.whatsappAccountStatus();
        if (requestId !== this.whatsAppStatusRequestId) return;
        const running = !!(data.running && data.worker?.running);
        const connected = !!(data.connected || data.worker_health?.connected || data.health?.worker_info?.connected);
        const connectionState = data.connection_state || (connected ? "connected" : running ? "connecting" : "disconnected");
        const statusText = {
          connected: "Connected to WhatsApp",
          waiting_for_qr: "QR code ready — scan with WhatsApp",
          connecting: "Connecting to WhatsApp…",
          reconnecting: "WhatsApp connection lost — trying to reconnect…",
          worker_unreachable: "WhatsApp worker is not responding",
          disconnected: "Not connected"
        }[connectionState] || "WhatsApp status unavailable";

        this.setWhatsAppStatus(statusText, connected ? "ok" : connectionState === "worker_unreachable" ? "err" : "");
        if (start) start.disabled = running;
        if (refresh) refresh.disabled = !running || connected;
        if (stop) stop.disabled = !running;
        if (running && !connected && data.qr_ready) {
          try { this.showWhatsAppQR(await ELARA_API.whatsappAccountQR()); }
          catch (_) { /* QR may expire or rotate; the next poll retries */ }
        } else {
          this.hideWhatsAppQR();
        }
      } catch (err) {
        if (requestId !== this.whatsAppStatusRequestId) return;
        this.setWhatsAppStatus(err.status === 401 ? "Please sign in to connect WhatsApp" : "WhatsApp status unavailable", "err");
        if (start) start.disabled = false;
        if (refresh) refresh.disabled = true;
        if (stop) stop.disabled = true;
      }
    },
    async startWhatsApp() {
      const start = $("#btnWhatsAppStart");
      if (start) start.disabled = true;
      this.setWhatsAppStatus("Starting your private WhatsApp worker…");
      try {
        await ELARA_API.whatsappAccountStart();
        this.setWhatsAppStatus("Worker started. Waiting for QR code…");
        for (let attempt = 0; attempt < 10; attempt++) {
          await new Promise(resolve => setTimeout(resolve, 1200));
          try {
            const qr = await ELARA_API.whatsappAccountQR();
            this.showWhatsAppQR(qr);
            this.setWhatsAppStatus("Scan this QR code with WhatsApp");
            break;
          } catch (_) { /* worker is still generating the QR */ }
        }
        await this.loadWhatsAppStatus();
      } catch (err) {
        this.setWhatsAppStatus(err.message || "Could not start WhatsApp", "err");
        if (start) start.disabled = false;
      }
    },
    async refreshWhatsAppQR() {
      const refresh = $("#btnWhatsAppRefreshQR");
      if (refresh) refresh.disabled = true;
      this.setWhatsAppStatus("Refreshing QR code…");
      try {
        await ELARA_API.whatsappAccountRefreshQR();
        this.hideWhatsAppQR();
        for (let attempt = 0; attempt < 12; attempt++) {
          await new Promise(resolve => setTimeout(resolve, 1000));
          try {
            const qr = await ELARA_API.whatsappAccountQR();
            this.showWhatsAppQR(qr);
            this.setWhatsAppStatus("New QR code ready — scan it with WhatsApp");
            break;
          } catch (_) { /* wait for the replacement QR */ }
        }
      } catch (err) {
        this.setWhatsAppStatus(err.message || "Could not refresh QR code", "err");
      } finally {
        await this.loadWhatsAppStatus();
      }
    },
    async stopWhatsApp() {
      const stop = $("#btnWhatsAppStop");
      if (stop) stop.disabled = true;
      try {
        await ELARA_API.whatsappAccountStop();
        this.hideWhatsAppQR();
        this.setWhatsAppStatus("WhatsApp worker stopped");
        await this.loadWhatsAppStatus();
      } catch (err) {
        this.setWhatsAppStatus(err.message || "Could not stop WhatsApp", "err");
      }
    },
    updateFontPreview() {
      const val = parseInt($("#fontSize")?.value) || 14;
      const pv = $("#fontSizeValue");
      if (pv) pv.textContent = val + "px";
    },
    async checkAuth() {
      const status = $(".auth-status");
      if (!status) return;
      try {
        const info = await ELARA_API.authCheck();
        if (info.authenticated) {
          status.textContent = "✓ Authenticated as " + (info.username || "user");
          status.className = "auth-status ok";
        } else {
          status.textContent = "Not authenticated";
          status.className = "auth-status";
        }
      } catch (err) {
        status.textContent = "Not authenticated (401)";
        status.className = "auth-status err";
      }
    },
  };

  // ── Workspace split view ─────────────────────────────────────────────────
  function toggleSplitView() {
    state.splitView = !state.splitView;
    const ws = $(".workspace");
    if (!ws) return;
    ws.classList.toggle("split-view", state.splitView);
    if (state.splitView) {
      // Split chat + agents
      const chatPanel = $("#panel-chat");
      const agentsPanel = $("#panel-agents");
      if (chatPanel) { chatPanel.classList.add("split-primary"); chatPanel.classList.add("active"); chatPanel.hidden = false; }
      if (agentsPanel) { agentsPanel.classList.add("split-secondary"); agentsPanel.classList.add("active"); agentsPanel.hidden = false; }
      Toast.show("Split view: Chat + Agents", "info");
    } else {
      $$(".split-primary,.split-secondary").forEach(p => {
        p.classList.remove("split-primary", "split-secondary");
      });
      Router.navigate();
    }
  }

  // ── Global search ────────────────────────────────────────────────────────
  const GlobalSearch = {
    results: [],
    focusedIndex: -1,
    init() {
      const input = $("#globalSearch");
      if (!input) return;

      let debounce = null;
      input.addEventListener("input", () => {
        clearTimeout(debounce);
        debounce = setTimeout(() => this.search(input.value.trim()), 200);
      });

      input.addEventListener("focus", () => { state.searchFocused = true; });
      input.addEventListener("blur", () => {
        setTimeout(() => {
          state.searchFocused = false;
          this.hideResults();
        }, 150);
      });

      input.addEventListener("keydown", (e) => {
        if (!this.results.length) return;
        if (e.key === "ArrowDown") {
          e.preventDefault();
          this.focusedIndex = Math.min(this.focusedIndex + 1, this.results.length - 1);
          this.updateFocus();
        } else if (e.key === "ArrowUp") {
          e.preventDefault();
          this.focusedIndex = Math.max(this.focusedIndex - 1, 0);
          this.updateFocus();
        } else if (e.key === "Enter" && this.focusedIndex >= 0) {
          e.preventDefault();
          this.selectResult(this.focusedIndex);
        } else if (e.key === "Escape") {
          input.blur();
        }
      });
    },
    async search(query) {
      if (!query) { this.hideResults(); return; }
      this.results = [];
      // Search across multiple sources in parallel
      try {
        const [agents, tools] = await Promise.all([
          ELARA_API.listAgents().catch(() => []),
          ELARA_API.listTools().catch(() => []),
        ]);

        if (Array.isArray(agents)) {
          agents.forEach(a => {
            const name = a.name || a.id || "";
            if (name.toLowerCase().includes(query.toLowerCase())) {
              this.results.push({ kind: "Agent", title: name, action: () => { Router.showPanel("agents"); this.hide(); } });
            }
          });
        }
        if (Array.isArray(tools)) {
          tools.forEach(t => {
            const name = t.name || "";
            if (name.toLowerCase().includes(query.toLowerCase())) {
              this.results.push({ kind: "Tool", title: name, action: () => Toast.show("Tool: " + name, "info") });
            }
          });
        }
      } catch (_) { /* fallback to navigation search */ }

      // If no data results, add panel navigation
      if (!this.results.length) {
        PANE_LIST.forEach(p => {
          const label = p.id.charAt(0).toUpperCase() + p.id.slice(1);
          if (label.toLowerCase().includes(query.toLowerCase())) {
            this.results.push({ kind: "Panel", title: label, action: () => Router.showPanel(p.id) });
          }
        });
      }

      this.focusedIndex = -1;
      this.render();
    },
    render() {
      const container = $(".search-results");
      if (!container) return;
      container.innerHTML = "";
      if (!this.results.length) {
        this.hideResults();
        return;
      }
      this.results.forEach((r, i) => {
        const item = el("div", { className: "search-result-item" });
        item.appendChild(el("span", { className: "search-result-kind", textContent: r.kind }));
        item.appendChild(el("span", { className: "search-result-title", textContent: r.title }));
        item.addEventListener("click", () => { r.action(); this.hide(); });
        container.appendChild(item);
      });
    },
    updateFocus() {
      const container = $(".search-results");
      if (!container) return;
      $$(".search-result-item", container).forEach((item, i) => {
        item.classList.toggle("focused", i === this.focusedIndex);
      });
    },
    selectResult(idx) {
      if (this.results[idx]) this.results[idx].action();
    },
    hide() {
      const input = $("#globalSearch");
      if (input) input.value = "";
      this.hideResults();
    },
    hideResults() {
      const container = $(".search-results");
      if (container) container.innerHTML = "";
    },
  };

  // ── Command palette ──────────────────────────────────────────────────────
  const CommandPalette = {
    items: [],
    focused: 0,
    overlay: null,
    input: null,
    results: null,
    init() {
      // Keyboard shortcut triggers this
    },
    open(initial = "") {
      this.overlay = $("#commandPaletteOverlay");
      if (!this.overlay) return;
      this.input = $("#commandPaletteInput");
      this.results = $("#commandPaletteResults");

      // Build items
      this.items = [
        { name: "Home Dashboard", icon: "🏠", hint: "#1", kind: "navigate", target: "home" },
        { name: "Chat", icon: "💬", hint: "#2", kind: "navigate", target: "chat" },
        { name: "Agents", icon: "🤖", hint: "#3", kind: "navigate", target: "agents" },
        { name: "Memory Explorer", icon: "🧠", hint: "#4", kind: "navigate", target: "memory" },
        { name: "Notifications", icon: "🔔", hint: "#5", kind: "navigate", target: "notifications" },
        { name: "Settings", icon: "⚙️", hint: "#6", kind: "navigate", target: "settings" },
        { name: "Security Guardian", icon: "🛡️", hint: "#7", kind: "navigate", target: "security" },
        { name: "Toggle Sidebar", icon: "◧", hint: "⌘S", kind: "action", action: () => Sidebar.toggle() },
        { name: "Toggle Split View", icon: "⬜", hint: "⌘L", kind: "action", action: () => toggleSplitView() },
        { name: "Toggle Fullscreen", icon: "⛶", hint: "F11", kind: "action", action: () => toggleFullscreen() },
        { name: "Show Shortcuts", icon: "⌨", hint: "?", kind: "action", action: () => showShortcutsModal() },
        { name: "Search (Global)", icon: "🔍", hint: "⌘K", kind: "focus", target: "globalSearch" },
      ];

      this.focused = 0;
      this.overlay.classList.add("show");
      this.input.value = initial;
      this.render();
      this.overlay.addEventListener("click", (e) => {
        if (e.target === this.overlay) this.close();
      });
      this.input.focus();
    },
    render() {
      if (!this.results) return;
      const query = this.input.value.toLowerCase();
      const filtered = query
        ? this.items.filter(i => i.name.toLowerCase().includes(query))
        : this.items;
      this.results.innerHTML = "";
      if (!filtered.length) {
        this.results.textContent = "No results";
        return;
      }
      let lastSection = "";
      filtered.forEach((item, idx) => {
        // Section headers
        const section = item.kind === "navigate" ? "Panels" : item.kind === "action" ? "Actions" : "Other";
        if (section !== lastSection) {
          this.results.appendChild(el("div", { className: "command-palette-section", textContent: section }));
          lastSection = section;
        }
        const itemEl = el("div", { className: "command-item" + (idx === this.focused ? " focused" : "") });
        itemEl.appendChild(el("span", { className: "cmd-icon", textContent: item.icon }));
        itemEl.appendChild(el("span", { className: "cmd-name", textContent: item.name }));
        itemEl.appendChild(el("span", { className: "cmd-hint", textContent: item.hint }));
        itemEl.addEventListener("click", () => this.execute(item));
        this.results.appendChild(itemEl);
      });
    },
    execute(item) {
      this.close();
      if (item.kind === "navigate") Router.showPanel(item.target);
      else if (item.kind === "action" && item.action) item.action();
      else if (item.kind === "focus") {
        const target = $(`#${item.target}`);
        if (target) { target.focus(); target.select(); }
      }
    },
    close() {
      if (this.overlay) this.overlay.classList.remove("show");
      this.overlay = null;
    },
  };

  // ── Keyboard shortcuts ───────────────────────────────────────────────────
  const SHORTCUTS = [
    { keys: ["⌘", "K"], desc: "Command Palette", action: () => CommandPalette.open() },
    { keys: ["1"],       desc: "Home Dashboard", action: () => Router.showPanel("home") },
    { keys: ["2"],       desc: "Chat", action: () => Router.showPanel("chat") },
    { keys: ["3"],       desc: "Agents", action: () => Router.showPanel("agents") },
    { keys: ["4"],       desc: "Memory", action: () => Router.showPanel("memory") },
    { keys: ["5"],       desc: "Notifications", action: () => Router.showPanel("notifications") },
    { keys: ["6"],       desc: "Settings", action: () => Router.showPanel("settings") },
    { keys: ["7"],       desc: "Security", action: () => Router.showPanel("security") },
    { keys: ["⌘", "S"], desc: "Toggle Sidebar", action: () => Sidebar.toggle() },
    { keys: ["⌘", "L"], desc: "Toggle Split View", action: () => toggleSplitView() },
    { keys: ["⌘", "/"], desc: "Focus Search", action: () => { const s = $("#globalSearch"); if (s) s.focus(); } },
    { keys: ["?"],       desc: "Show Shortcuts", action: () => showShortcutsModal() },
  ];

  function setupShortcuts() {
    document.addEventListener("keydown", (e) => {
      const meta = e.metaKey || e.ctrlKey;
      const shift = e.shiftKey;
      const key = e.key;

      // Escape: close modals
      if (key === "Escape") {
        if (CommandPalette.overlay && CommandPalette.overlay.classList.contains("show")) {
          CommandPalette.close();
          e.preventDefault();
          return;
        }
        $(".modal-overlay.show")?.classList.remove("show");
        return;
      }

      // Help key: ?
      if (key === "?" && !shift && !meta) {
        // Only trigger when not typing in input
        if (e.target.tagName !== "INPUT" && e.target.tagName !== "TEXTAREA") {
          e.preventDefault();
          showShortcutsModal();
          return;
        }
      }

      // Panel shortcuts (1-7, no modifier when not in input)
      if (!meta && !shift && key >= "1" && key <= "7") {
        if (e.target.tagName !== "INPUT" && e.target.tagName !== "TEXTAREA") {
          const idx = parseInt(key) - 1;
          if (idx < PANE_LIST.length) {
            Router.showPanel(PANE_LIST[idx].id);
            e.preventDefault();
            return;
          }
        }
      }

      // Command/ctrl + K — command palette
      if (meta && key.toLowerCase() === "k") {
        e.preventDefault();
        CommandPalette.open();
        return;
      }

      // Command/ctrl + S — toggle sidebar
      if (meta && key.toLowerCase() === "s") {
        e.preventDefault();
        Sidebar.toggle();
        return;
      }

      // Command/ctrl + L — split view
      if (meta && key.toLowerCase() === "l") {
        e.preventDefault();
        toggleSplitView();
        return;
      }

      // Command/ctrl + / — focus search
      if (meta && (key === "/" || (shift && key === "/"))) {
        e.preventDefault();
        const s = $("#globalSearch");
        if (s) s.focus();
        return;
      }
    });

    // Command palette input handler
    const cpInput = document.getElementById("commandPaletteInput");
    if (cpInput) {
      cpInput.addEventListener("input", () => CommandPalette.render());
      cpInput.addEventListener("keydown", (e) => {
        const items = $$(".command-item", CommandPalette.results);
        if (e.key === "ArrowDown") {
          e.preventDefault();
          CommandPalette.focused = Math.min(CommandPalette.focused + 1, items.length - 1);
          items.forEach((it, i) => it.classList.toggle("focused", i === CommandPalette.focused));
          items[CommandPalette.focused]?.scrollIntoView({ block: "nearest" });
        } else if (e.key === "ArrowUp") {
          e.preventDefault();
          CommandPalette.focused = Math.max(CommandPalette.focused - 1, 0);
          items.forEach((it, i) => it.classList.toggle("focused", i === CommandPalette.focused));
          items[CommandPalette.focused]?.scrollIntoView({ block: "nearest" });
        } else if (e.key === "Enter") {
          e.preventDefault();
          items[CommandPalette.focused]?.click();
        }
      });
    }
  }

  // ── Fullscreen ───────────────────────────────────────────────────────────
  function toggleFullscreen() {
    if (!document.fullscreenElement) {
      document.documentElement.requestFullscreen().catch(() => {});
    } else {
      document.exitFullscreen().catch(() => {});
    }
  }

  function setupFullscreen() {
    document.addEventListener("fullscreenchange", () => {
      document.body.classList.toggle("is-fullscreen", !!document.fullscreenElement);
    });
    const fsBtn = $("#fullscreenBtn");
    if (fsBtn) fsBtn.addEventListener("click", toggleFullscreen);
  }

  // ── Shortcuts modal ──────────────────────────────────────────────────────
  function showShortcutsModal() {
    const overlay = $("#shortcutsModal");
    if (!overlay) return;
    overlay.classList.add("show");
    overlay.addEventListener("click", (e) => {
      if (e.target === overlay) overlay.classList.remove("show");
    });
  }

  // ── Settings change handlers ─────────────────────────────────────────────
  function setupSettings() {
    // Font size
    const fsInput = $("#fontSize");
    if (fsInput) {
      fsInput.addEventListener("input", () => {
        const val = parseInt(fsInput.value) || 14;
        document.documentElement.style.setProperty("--font-base", val + "px");
        PanelSettings.updateFontPreview();
        Settings.save("fontSize", val);
      });
    }

    // High contrast
    const hcToggle = $("#highContrastToggle");
    if (hcToggle) hcToggle.addEventListener("change", () => {
      document.documentElement.setAttribute("data-high-contrast", hcToggle.checked ? "true" : "false");
      Settings.save("highContrast", hcToggle.checked);
    });

    // Reduced motion
    const rmToggle = $("#reducedMotionToggle");
    if (rmToggle) rmToggle.addEventListener("change", () => {
      document.documentElement.setAttribute("data-reduced-motion", rmToggle.checked ? "true" : "false");
      Settings.save("reducedMotion", rmToggle.checked);
    });

    // Auto-connect
    const acToggle = $("#autoConnectToggle");
    if (acToggle) acToggle.addEventListener("change", () => {
      Settings.save("autoConnect", acToggle.checked);
      if (acToggle.checked) connectWS();
      else disconnectWS();
    });

    // Theme toggle
    const themeToggle = $("#themeToggle");
    if (themeToggle) themeToggle.addEventListener("click", () => {
      const current = document.documentElement.getAttribute("data-theme");
      const next = current === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      Settings.save("theme", next);
    });

    // Theme options
    $$(".theme-option").forEach(to => {
      to.addEventListener("click", () => {
        $$(".theme-option").forEach(t => t.classList.remove("active"));
        to.classList.add("active");
        document.documentElement.setAttribute("data-theme", to.getAttribute("data-theme") || "dark");
        Settings.save("theme", to.getAttribute("data-theme"));
      });
    });

    // Accent options
    $$(".accent-option").forEach(ao => {
      ao.addEventListener("click", () => {
        $$(".accent-option").forEach(a => a.classList.remove("active"));
        ao.classList.add("active");
        const color = ao.getAttribute("data-color") || "#22d3ee";
        document.documentElement.style.setProperty("--accent", color);
        document.documentElement.style.setProperty("--accent-soft", color + "24");
        document.documentElement.style.setProperty("--accent-border", color + "73");
        Settings.save("accent", color);
      });
    });

    // Accent color picker
    const accentPicker = $("#accentColor");
    if (accentPicker) {
      accentPicker.addEventListener("input", () => {
        const color = accentPicker.value;
        document.documentElement.style.setProperty("--accent", color);
        document.documentElement.style.setProperty("--accent-soft", color + "24");
        document.documentElement.style.setProperty("--accent-border", color + "73");
        Settings.save("accent", color);
        // Update active accent option
        $$(".accent-option").forEach(a => {
          a.classList.toggle("active", a.getAttribute("data-color") === color);
        });
      });
    }

    // Password
    const setPassBtn = $("#setPasswordBtn");
    if (setPassBtn) {
      setPassBtn.addEventListener("click", async () => {
        const pw = $("#newPassword")?.value;
        if (!pw) return Toast.show("Enter a password", "warning");
        try {
          await ELARA_API.setPassword(pw);
          Toast.show("Password set", "success");
          $("#newPassword").value = "";
        } catch (err) {
          Toast.show("Failed: " + err.message, "error");
        }
      });
    }

    const verifyBtn = $("#verifyPasswordBtn");
    if (verifyBtn) {
      verifyBtn.addEventListener("click", async () => {
        const pw = $("#verifyPassword")?.value;
        if (!pw) return Toast.show("Enter password to verify", "warning");
        const status = $(".auth-status");
        try {
          await ELARA_API.verifyPassword(pw);
          if (status) { status.textContent = "✓ Verified"; status.className = "auth-status ok"; }
          Toast.show("Password verified", "success");
          $("#verifyPassword").value = "";
        } catch (err) {
          const status = $(".auth-status");
          if (status) { status.textContent = "✗ Wrong password"; status.className = "auth-status err"; }
          Toast.show("Verification failed", "error");
        }
      });
    }

    // Password visibility toggle
    $$(".input-with-toggle .icon-btn").forEach(btn => {
      btn.addEventListener("click", () => {
        const wrap = btn.closest(".input-with-toggle");
        if (!wrap) return;
        const input = wrap.querySelector("input");
        if (!input) return;
        wrap.classList.toggle("revealed");
        input.type = wrap.classList.contains("revealed") ? "text" : "password";
      });
    });

    const refreshPending = $("#btnRefreshPendingUsers");
    if (refreshPending) refreshPending.addEventListener("click", () => PanelSettings.loadPendingUsers());

    // Settings category nav
    $(".setting-category").forEach(cat => {
      cat.addEventListener("click", () => {
        $$(".setting-category").forEach(c => c.classList.remove("active"));
        cat.classList.add("active");
        const category = cat.getAttribute("data-category") || "";
        const target = "settings-" + category;
        $(".settings-panel").forEach(p => {
          p.classList.toggle("active", p.id === target);
          p.hidden = p.id !== target;
        });
        if (category === "admin-users") PanelSettings.loadPendingUsers();
      });
    });

    // Memory layer selection
    $$(".memory-layer-item").forEach(layer => {
      layer.addEventListener("click", () => {
        $$(".memory-layer-item").forEach(l => l.classList.remove("selected"));
        layer.classList.add("selected");
        const tabId = layer.getAttribute("data-tab");
        $$(".memory-tab").forEach(t => t.classList.toggle("active", t.getAttribute("data-tab") === tabId));
        $$(".tab-panel").forEach(p => p.classList.toggle("active", p.id === tabId));
      });
    });

    // Memory tab selection
    $$(".memory-tab").forEach(tab => {
      tab.addEventListener("click", () => {
        $$(".memory-tab").forEach(t => t.classList.remove("active"));
        tab.classList.add("active");
        const panelId = tab.getAttribute("data-tab");
        $$(".tab-panel").forEach(p => p.classList.toggle("active", p.id === panelId));
      });
    });

    // Notification filters
    const notifFilter = $("#notificationFilter");
    if (notifFilter) notifFilter.addEventListener("change", () => PanelNotifications.load());
    const notifSort = $("#notificationSort");
    if (notifSort) notifSort.addEventListener("change", () => PanelNotifications.load());

    // User menu dropdown
    const userTrigger = $(".user-menu-trigger");
    if (userTrigger) {
      userTrigger.addEventListener("click", () => {
        const dropdown = userTrigger.closest(".user-menu")?.querySelector(".user-dropdown");
        if (dropdown) dropdown.classList.toggle("open");
      });
    }

    // Close dropdown on outside click
    document.addEventListener("click", (e) => {
      if (!e.target.closest(".user-menu")) {
        $$(".user-dropdown.open").forEach(d => d.classList.remove("open"));
      }
    });

    // Clear memory
    const clearMemory = $("#clearMemory");
    if (clearMemory) clearMemory.addEventListener("click", () => {
      if (confirm("Clear all memory entries? This cannot be undone.")) {
        Toast.show("Memory clearing not supported via UI yet", "info");
      }
    });

    // Agent state filter
    const agentFilter = $("#agentStateFilter");
    if (agentFilter) agentFilter.addEventListener("change", () => PanelAgents.load());

    // Audit search
    const auditSearch = $("#auditSearch");
    if (auditSearch) auditSearch.addEventListener("input", () => PanelSecurity.loadAudit());

    // Security scan
    const runScan = $("#btnRunSecurityScan");
    if (runScan) runScan.addEventListener("click", () => PanelSecurity.runScan());
  }

  // ── WebSocket ─────────────────────────────────────────────────────────────
  function connectWS() {
    if (state.ws) return;
    try {
      const proto = location.protocol === "https:" ? "wss:" : "ws:";
      const wsUrl = proto + "//" + location.host + "/v1/ws";
      state.ws = new WebSocket(wsUrl);
      state.ws.onopen = () => {
        state.wsConnected = true;
        const dot = $(".status-indicator");
        if (dot) dot.classList.add("online");
        Toast.show("WebSocket connected", "success", 2000);
      };
      state.ws.onmessage = (e) => {
        try {
          const msg = JSON.parse(e.data);
          // Handle different message types
          if (msg.type === "notification") {
            Toast.show(msg.message || "Notification", msg.level || "info");
          } else if (msg.type === "health") {
            const dot = $(".status-indicator");
            if (dot) dot.classList.add("online");
          } else if (msg.type === "agent_update") {
            if (state.activePanel === "agents") PanelAgents.fetchAgents();
          } else if (msg.type === "chat_response") {
            // Could be used for streaming
          }
        } catch (_) {}
      };
      state.ws.onclose = () => {
        state.wsConnected = false;
        state.ws = null;
        const dot = $(".status-indicator");
        if (dot) dot.classList.remove("online");
        if (Settings.get("autoConnect")) setTimeout(connectWS, 5000);
      };
      state.ws.onerror = () => {
        state.ws?.close();
      };
    } catch (_) { /* WebSocket not available */ }
  }

  function disconnectWS() {
    if (state.ws) { state.ws.close(); state.ws = null; }
    state.wsConnected = false;
    const dot = $(".status-indicator");
    if (dot) dot.classList.remove("online");
  }

  // ── Low performance detection ────────────────────────────────────────────
  function detectLowPerf() {
    const dpr = window.devicePixelRatio || 1;
    const mem = navigator.deviceMemory;
    const cores = navigator.hardwareConcurrency;
    // Galaxy-class: low memory, few cores, high DPR
    if ((mem !== undefined && mem <= 4) || (cores !== undefined && cores <= 4) ||
        (dpr > 2.5 && mem !== undefined && mem <= 6)) {
      document.documentElement.classList.add("low-perf");
      Toast.show("Low-performance mode active", "info", 3000);
    }
  }

  // ── Mobile resize ────────────────────────────────────────────────────────
  let resizeTimer = null;
  function handleResize() {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => {
      // If we moved from mobile to desktop, reset sidebar state
      if (window.innerWidth > 768) {
        Sidebar.closeMobile();
      }
      // Repaint agents map
      if (state.activePanel === "agents" && PanelAgents.agents.length) {
        PanelAgents.fetchMap();
      }
    }, 250);
  }

  // ── Public app API (exposed for onclick handlers) ───────────────────────
  const app = {
    navigate: (id) => Router.showPanel(id),
    toggleSplit: toggleSplitView,
    toggleSidebar: () => Sidebar.toggle(),
    reloadAgents: () => PanelAgents.load(),
    deleteAgent: async (id) => {
      if (!confirm("Delete this agent?")) return;
      try {
        await ELARA_API.deleteAgent(id);
        Toast.show("Agent deleted", "success");
        PanelAgents.load();
      } catch (err) {
        Toast.show("Failed: " + err.message, "error");
      }
    },
  };

  // ── Init ─────────────────────────────────────────────────────────────────
  function init() {
    // Load settings first
    Settings.load();
    Settings.apply();

    // Init subsystems
    Toast.init();
    Sidebar.init();
    Router.init();
    GlobalSearch.init();
    CommandPalette.init();
    setupShortcuts();
    setupFullscreen();
    setupSettings();
    detectLowPerf();

    // Resize handling
    window.addEventListener("resize", handleResize);

    // Auto-connect WS
    if (Settings.get("autoConnect")) connectWS();
    else {
      // Initial health check to set status dot
      ELARA_API.health()
        .then(() => {
          const dot = $(".status-indicator");
          if (dot) dot.classList.add("online");
        })
        .catch(() => {
          const dot = $(".status-indicator");
          if (dot) dot.classList.add("offline");
        });
    }

    // Auth check
    ELARA_API.authCheck().then(info => {
      const adminNav = $("#adminUsersNavItem");
      if (adminNav) adminNav.hidden = info?.role !== "admin";
      if (info?.username) {
        const avatars = $$(".user-avatar");
        avatars.forEach(a => { a.textContent = info.username.charAt(0).toUpperCase(); });
        const names = $$(".user-name");
        names.forEach(n => { n.textContent = info.username; });
      }
    }).catch(() => {
      // Not authenticated — that's fine, UI still works for unauth endpoints
    });

    // Expose app globally
    window.app = app;
    window.ELARA_API = ELARA_API;
  }

  // Start when DOM ready
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }

  // Helper for inline onclick
  window.esc = function(s) {
    const d = document.createElement("div");
    d.textContent = s || "";
    return d.innerHTML;
  };
})();

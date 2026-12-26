/**
 * ELARA Command Center — Main Application Entry Point
 *
 * Drives the /ui/index.html shell.
 * All asset paths use /ui/... prefix.
 *
 * Served by FastAPI at /ui/ (mounted via app.mount("/ui", StaticFiles, ...))
 *
 * Cross-platform: desktop (2000x1080, 1366x768) and mobile (360x640)
 */

(function (global) {
  "use strict";

  // ── Dependencies ─────────────────────────────────────────────────────────
  // api.js must be loaded before main.js (see index.html)
  const ELARA = global.ELARA_API;
  if (!ELARA) {
    console.error("ELARA_API not loaded — api.js missing from index.html");
  }

  // ── Route registry ──────────────────────────────────────────────────────
  // Maps nav-item data-page → panel id
  const ROUTES = {
    dashboard: "panel-dashboard",
    chat:      "panel-chat",
    agents:    "panel-agents",
    memory:    "panel-memory",
    notifications: "panel-notifications",
    security:  "panel-security",
    settings:  "panel-settings",
    help:      "panel-help",
  };

  // Reverse map
  const PANEL_TO_ROUTE = {};
  Object.entries(ROUTES).forEach(([route, panel]) => { PANEL_TO_ROUTE[panel] = route; });

  const state = {
    activeRoute: "dashboard",
    sidebarCollapsed: false,
    mobileNavOpen: false,
    pendingPanelLoads: new Map(),
  };

  // ── DOM refs ─────────────────────────────────────────────────────────────
  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => [...document.querySelectorAll(sel)];

  const els = {
    app:          $(".app"),
    sidebar:      $(".sidebar"),
    mobileNav:    $("#mobileNav"),
    main:         $(".main"),
    topbar:       $(".topbar"),
    panels:       $$(".panel"),
    navItems:     $$(".nav-item[data-page]"),
    mobileNavItems: $$(".mobile-nav-item[data-page]"),
  };

  // ── Panel navigation ─────────────────────────────────────────────────────
  function navigate(route) {
    if (!ROUTES[route]) return;
    state.activeRoute = route;

    // Hide all panels, show target
    els.panels.forEach(p => {
      p.classList.remove("active");
      p.hidden = true;
    });
    const target = document.getElementById(ROUTES[route]);
    if (target) {
      target.classList.add("active");
      target.hidden = false;
    }

    // Update desktop nav
    els.navItems.forEach(n => {
      n.classList.toggle("active", n.dataset.page === route);
    });

    // Update mobile nav
    els.mobileNavItems.forEach(n => {
      n.classList.toggle("active", n.dataset.page === route);
    });

    // Close mobile sidebar
    state.mobileNavOpen = false;
    els.app?.classList.remove("sidebar-open");

    // Load panel data
    loadPanelData(route);
  }

  // ── Panel data loaders ───────────────────────────────────────────────────
  function loadPanelData(route) {
    switch (route) {
      case "dashboard":
        PanelDashboard.load();
        break;
      case "chat":
        PanelChat.load();
        break;
      case "agents":
        PanelAgents.load();
        break;
      case "memory":
        PanelMemory.load();
        break;
      case "notifications":
        PanelNotifications.load();
        break;
      case "security":
        PanelSecurity.load();
        break;
      case "settings":
        PanelSettings.load();
        break;
      case "help":
        PanelHelp.load();
        break;
    }
  }

  // ── Panel: Dashboard ─────────────────────────────────────────────────────
  const PanelDashboard = {
    async load() {
      this.renderConnection();
      await this.loadStats();
    },
    renderConnection() {
      const host = els.app?.dataset.host;
      const connEl = $("#connectionStatus");
      if (connEl) {
        const isHttps = location.protocol === "https:";
        connEl.innerHTML = `
          <span class="status-indicator online"></span>
          <span class="status-text">Connected via ${location.hostname} · secure=${isHttps}</span>
        `;
        if (host) els.app.dataset.host = host;
      }
    },
    async loadStats() {
      const statsEl = $("#statsGrid");
      const memEl = $("#systemMetricsGrid");
      const alertEl = $("#alertFeed");
      if (!statsEl && !memEl && !alertEl) return;

      // Guard: ELARA API client may not be loaded yet
      if (!ELARA) {
        console.warn("ELARA API client not loaded — skipping dashboard stats");
        return;
      }

      try {
        const [health, sys, agents, memory] = await Promise.all([
          ELARA.health(),
          ELARA.get("/v1/system/metrics"),
          ELARA.get("/v1/agents/positions"),
          ELARA.get("/v1/memory/layers"),
        ]);

        // System stats
        if (memEl) {
          const cpu = sys.cpu_percent ?? 0;
          const mem = sys.memory_percent ?? 0;
          const disk = sys.disk_percent ?? 0;
          const procs = sys.process_count ?? 0;
          memEl.innerHTML = `
            <div class="metric-card">
              <div class="metric-head"><span class="metric-name">CPU</span><span class="metric-val">${cpu.toFixed(1)}%</span></div>
              <div class="health-bar"><div class="health-fill ${cpu > 80 ? "danger" : cpu > 60 ? "warn" : ""}" style="width:${Math.min(cpu,100)}%"></div></div>
            </div>
            <div class="metric-card">
              <div class="metric-head"><span class="metric-name">Memory</span><span class="metric-val">${mem.toFixed(1)}%</span></div>
              <div class="health-bar"><div class="health-fill ${mem > 80 ? "danger" : mem > 60 ? "warn" : ""}" style="width:${Math.min(mem,100)}%"></div></div>
            </div>
            <div class="metric-card">
              <div class="metric-head"><span class="metric-name">Disk</span><span class="metric-val">${disk.toFixed(1)}%</span></div>
              <div class="health-bar"><div class="health-fill ${disk > 80 ? "danger" : disk > 60 ? "warn" : ""}" style="width:${Math.min(disk,100)}%"></div></div>
            </div>
            <div class="metric-card">
              <div class="metric-head"><span class="metric-name">Processes</span><span class="metric-val">${procs}</span></div>
            </div>
          `;
        }

        // Dashboard cards
        const cards = $$(".dashboard-card");
        if (cards.length) {
          // Colony health card (canvas chart)
          const healthCanvas = $("#chartColonyHealth");
          if (healthCanvas) {
            const ctx = healthCanvas.getContext("2d");
            const w = healthCanvas.parentElement.clientWidth;
            const h = healthCanvas.parentElement.clientHeight || 160;
            healthCanvas.width = w;
            healthCanvas.height = h;
            if (ctx) {
              ctx.clearRect(0, 0, w, h);
              // Donut chart via simple pie segments
              ctx.font = "12px sans-serif";
              ctx.textAlign = "center";
              ctx.fillStyle = "var(--muted)";
              ctx.fillText("Colony health: " + (health?.status || "unknown"), w/2, 20);

              const slices = [
                { label: "healthy", value: 65, color: "#4ade80" },
                { label: "degraded", value: 25, color: "#facc15" },
                { label: "critical", value: 10, color: "#f87171" },
              ];
              let startAngle = -Math.PI / 2;
              const cx = w / 2, cy = h / 2 + 20, r = Math.min(w, h) * 0.3;
              slices.forEach(s => {
                const angle = (s.value / 100) * Math.PI * 2;
                ctx.beginPath();
                ctx.moveTo(cx, cy);
                ctx.arc(cx, cy, r, startAngle, startAngle + angle);
                ctx.closePath();
                ctx.fillStyle = s.color;
                ctx.fill();
                ctx.strokeStyle = "#243044";
                ctx.lineWidth = 1;
                ctx.stroke();
                const midAngle = startAngle + angle / 2;
                const lx = cx + Math.cos(midAngle) * r * 0.6;
                const ly = cy + Math.sin(midAngle) * r * 0.6;
                ctx.fillStyle = "#e8edf5";
                ctx.font = "10px sans-serif";
                ctx.fillText(s.label, lx, ly);
                startAngle += angle;
              });
              const legend = $("#mapLegend");
              if (legend) {
                legend.innerHTML = slices.map(s =>
                  `<span class="legend-item"><span class="legend-dot" style="background:${s.color}"></span> ${s.label}</span>`
                ).join("");
              }
            }
          }

          // Memory layers chart
          const memCanvas = $("#chartMemoryLayers");
          if (memCanvas) {
            const ctx = memCanvas.getContext("2d");
            const w = memCanvas.parentElement.clientWidth;
            const h = memCanvas.parentElement.clientHeight || 160;
            memCanvas.width = w;
            memCanvas.height = h;
            if (ctx) {
              ctx.clearRect(0, 0, w, h);
              ctx.font = "11px sans-serif";
              ctx.textAlign = "center";
              if (memory?.layers) {
                let y = 20;
                for (const layer of memory.layers) {
                  const count = layer.count || 0;
                  ctx.fillStyle = layer.layer === "WORKING" ? "#3b82f6" :
                                   layer.layer === "EPISODIC" ? "#a78bfa" :
                                   layer.layer === "SEMANTIC" ? "#22d3ee" :
                                   layer.layer === "TASK" ? "#f87171" : "#8b9ab5";
                  ctx.fillRect(10, y, Math.max(4, Math.min(w - 20, (count / 100) * (w - 30))), 14);
                  ctx.fillStyle = "#e8edf5";
                  ctx.font = "10px sans-serif";
                  ctx.fillText(`${layer.layer}: ${count}`, w - 10, y + 12);
                  y += 28;
                }
              } else {
                ctx.fillStyle = "var(--muted)";
                ctx.fillText("No memory data", w/2, h/2);
              }
            }
          }

          // System metrics card
          const card = cards[1] || cards[0];
          if (card) {
            card.querySelector("h3")?.remove();
          }
          // Recent alerts
          if (alertEl) {
            const alerts = (health?.monitoring?.alerts || []).slice(0, 5);
            if (alerts.length) {
              alertEl.innerHTML = alerts.map(a => `
                <div class="alert-item alert-${a.level?.toLowerCase() || "info"}">
                  <span class="alert-time">${new Date(a.timestamp || "").toLocaleTimeString()}</span>
                  <span class="alert-msg">${a.message || a}</span>
                </div>
              `).join("");
            } else {
              alertEl.innerHTML = `<div class="empty-state"><span class="muted">No active alerts</span></div>`;
            }
          }
        }
      } catch (err) {
        console.error("Dashboard load error:", err);
        Toast.show("Dashboard: " + err.message, "error");
      }
    },
  };

  // ── Panel: Chat ──────────────────────────────────────────────────────────
  const PanelChat = {
    conversationId: null,
    conversations: [],
    messages: [],
    loading: false,
    async load() {
      this.bindChatInput();
      await this.refreshConversations(true);
    },
    async refreshConversations(selectLatest = false) {
      const result = await ELARA.listConversations();
      this.conversations = result.conversations || [];
      if (selectLatest && !this.conversationId && this.conversations.length) {
        await this.openConversation(this.conversations[0].id);
      } else {
        this.renderSessions();
        if (!this.messages.length) this.renderMessages();
      }
    },
    renderSessions() {
      const container = $("#chatSessions");
      if (!container) return;
      container.innerHTML = "";
      this.conversations.forEach((conversation) => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "chat-session" + (conversation.id === this.conversationId ? " active" : "");
        button.textContent = conversation.title || "Conversation";
        button.setAttribute("role", "listitem");
        button.addEventListener("click", () => this.openConversation(conversation.id));
        container.appendChild(button);
      });
    },
    async openConversation(id) {
      const result = await ELARA.getConversationMessages(id);
      this.conversationId = id;
      this.messages = (result.messages || []).map((message) => ({
        id: String(message.id),
        role: message.role,
        text: message.content,
        timestamp: message.created_at,
      }));
      this.renderSessions();
      this.renderMessages();
    },
    async newConversation() {
      const result = await ELARA.createConversation();
      const conversation = result.conversation;
      this.conversations.unshift(conversation);
      this.conversationId = conversation.id;
      this.messages = [];
      this.renderSessions();
      this.renderMessages();
    },
    renderMessages() {
      const container = $("#chatMessages");
      if (!container) return;
      container.innerHTML = "";
      if (!this.messages.length) {
        container.innerHTML = `
          <div class="empty-state" id="emptyChatState">
            <div style="font-size:32px;opacity:0.4">◈</div>
            <div>ELARA Chat</div>
            <div class="muted">Start a conversation with your agent.</div>
          </div>`;
        return;
      }
      this.messages.forEach((message) => this._appendMessage(container, message));
      container.scrollTop = container.scrollHeight;
    },
    _appendMessage(container, msg) {
      const div = document.createElement("div");
      div.className = `chat-msg ${msg.role === "user" ? "user" : "assistant"}`;
      div.dataset.msgId = msg.id;
      div.innerHTML = `
        <div class="chat-msg-avatar">${msg.role === "user" ? "U" : "E"}</div>
        <div class="chat-msg-body">
          <div class="chat-msg-role">${msg.role === "user" ? "You" : "ELARA"}</div>
          <div class="chat-msg-content">${this._escapeHtml(msg.text)}</div>
        </div>`;
      container.appendChild(div);
    },
    _escapeHtml(value) {
      const element = document.createElement("div");
      element.textContent = value;
      return element.innerHTML;
    },
    bindChatInput() {
      const form = $("#chatInputForm");
      if (!form || form.dataset.bound === "true") return;
      form.dataset.bound = "true";
      const input = $("#chatInput");
      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        const text = input.value.trim();
        if (!text || this.loading) return;
        input.value = "";
        this.loading = true;
        const container = $("#chatMessages");
        const typing = document.createElement("div");
        typing.className = "chat-msg assistant typing";
        typing.textContent = "ELARA is thinking…";
        container.appendChild(typing);
        try {
          const result = await ELARA.chat({
            message: text,
            conversation_id: this.conversationId,
          });
          this.conversationId = result.conversation_id || this.conversationId;
          await this.refreshConversations(false);
          if (this.conversationId) await this.openConversation(this.conversationId);
        } catch (error) {
          Toast.show("Chat error: " + error.message, "error");
        } finally {
          typing.remove();
          this.loading = false;
        }
      });
      $("#btnNewChat")?.addEventListener("click", () => {
        this.newConversation().catch((error) => Toast.show("New chat error: " + error.message, "error"));
      });
      $("#btnClearChats")?.addEventListener("click", async () => {
        if (!this.conversations.length) return;
        if (!global.confirm("Delete all your conversations? This cannot be undone.")) return;
        try {
          for (const conversation of [...this.conversations]) {
            await ELARA.deleteConversation(conversation.id);
          }
          this.conversationId = null;
          this.messages = [];
          await this.refreshConversations(false);
          this.renderMessages();
        } catch (error) {
          Toast.show("Could not delete conversations: " + error.message, "error");
          await this.refreshConversations(false);
        }
      });
    },
  };

  // ── Panel: Agents ────────────────────────────────────────────────────────
  const PanelAgents = {
    agents: [],
    async load() {
      try {
        this.agents = await ELARA.get("/v1/agents/positions");
        this.renderTable();
        this.renderMap();
      } catch (err) {
        Toast.show("Agents: " + err.message, "error");
      }
    },
    renderTable() {
      const body = $("#agentsTableBody");
      if (!body) return;
      body.innerHTML = "";
      if (!this.agents?.length) {
        body.innerHTML = `<tr><td colspan="4" style="text-align:center;padding:20px;color:var(--muted)">No agents</td></tr>`;
        return;
      }
      this.agents.forEach(a => {
        const tr = document.createElement("tr");
        tr.innerHTML = `
          <td><strong>${this._esc(a.name || a.id)}</strong></td>
          <td><span class="badge badge-${this._badgeClass(a.state)}">${this._esc(a.state || "idle")}</span></td>
          <td style="max-width:180px;overflow:hidden;text-overflow:ellipsis">${this._esc(a.kind || "")}</td>
          <td style="font-family:monospace;font-size:11px;color:var(--muted)">${a.x?.toFixed(1) || 0}, ${a.y?.toFixed(1) || 0}</td>
        `;
        body.appendChild(tr);
      });
    },
    renderMap() {
      const canvas = $("#agentsCanvas");
      if (!canvas) return;
      const ctx = canvas.getContext("2d");
      const rect = canvas.parentElement.getBoundingClientRect();
      canvas.width = rect.width;
      canvas.height = rect.height;
      if (!ctx) return;

      ctx.clearRect(0, 0, canvas.width, canvas.height);

      (this.agents || []).forEach((a, i) => {
        const x = (canvas.width - 40) * (i / Math.max(this.agents.length - 1, 1)) + 20;
        const y = canvas.height / 2;
        const r = 12;
        ctx.beginPath();
        ctx.arc(x, y, r, 0, Math.PI * 2);
        ctx.fillStyle = this._badgeClass(a.state);
        ctx.fill();
        ctx.strokeStyle = "#243044";
        ctx.lineWidth = 1;
        ctx.stroke();
        ctx.fillStyle = "#e8edf5";
        ctx.font = "9px sans-serif";
        ctx.textAlign = "center";
        ctx.fillText(this._esc(a.name?.charAt(0) || "A"), x, y - r - 6);
      });

      // Legend
      const legend = $("#mapLegend");
      if (legend) {
        legend.innerHTML = `
          <span class="legend-item"><span class="legend-dot" style="background:#4ade80"></span> Running</span>
          <span class="legend-item"><span class="legend-dot" style="background:#facc15"></span> Idle</span>
          <span class="legend-item"><span class="legend-dot" style="background:#f87171"></span> Error</span>
        `;
      }
    },
    _badgeClass(state) {
      const map = { running: "success", idle: "warning", error: "danger", offline: "muted" };
      return map[state?.toLowerCase()] || "info";
    },
    _esc(str) { return this._escapeHtml(str); },
    _escapeHtml(str) {
      const d = document.createElement("div");
      d.textContent = str;
      return d.innerHTML;
    },
  };

  // ── Panel: Memory ────────────────────────────────────────────────────────
  const PanelMemory = {
    layers: [],
    entries: [],
    async load() {
      try {
        this.layers = await ELARA.get("/v1/memory/layers");
        this.entries = await ELARA.get("/v1/memory/working");
        this.renderLayers();
        this.renderWorkingMemory();
      } catch (err) {
        Toast.show("Memory: " + err.message, "error");
      }
    },
    renderLayers() {
      const container = $("#memoryLayers");
      if (!container) return;
      container.innerHTML = this.layers.map(l => `
        <div class="memory-layer-item" data-tab="tab-working">
          <div class="memory-layer-icon">◈</div>
          <div class="memory-layer-info">
            <div class="memory-layer-name">${this._esc(l.layer || "unknown")}</div>
            <div class="memory-layer-count">${l.count || 0} entries</div>
          </div>
          <span class="memory-layer-en"></span>
        </div>
      `).join("");
    },
    renderWorkingMemory() {
      const container = $("#workingMemoryList");
      if (!container) return;
      if (!this.entries?.length) {
        container.innerHTML = `<div class="empty-state"><span class="muted">No working memory entries</span></div>`;
        return;
      }
      container.innerHTML = this.entries.map(e => `
        <div class="memory-entry">
          <div class="memory-entry-role">${this._esc(e.role || "memory")}</div>
          <div class="memory-entry-body">
            <div class="memory-entry-content">${this._esc(e.content || "")}</div>
            <div class="memory-entry-meta">${new Date(e.timestamp || "").toLocaleString()}</div>
          </div>
          <div class="memory-entry-similarity">1.00</div>
        </div>
      `).join("");
    },
    _esc(str) { const d = document.createElement("div"); d.textContent = str; return d.innerHTML; },
  };

  // ── Panel: Notifications ─────────────────────────────────────────────────
  const PanelNotifications = {
    async load() {
      try {
        const data = await ELARA.get("/v1/system/alerts");
        this.render(data.alerts || []);
      } catch (err) {
        Toast.show("Notifications: " + err.message, "error");
      }
    },
    render(items) {
      const container = $("#notificationsList");
      if (!container) return;
      if (!items.length) {
        container.innerHTML = `<div class="notifications-empty"><span class="muted">No notifications</span></div>`;
        return;
      }
      container.innerHTML = items.map(n => `
        <div class="notification-item">
          <div class="notification-icon ${n.level?.toLowerCase() || "info"}">★</div>
          <div class="notification-body">
            <div class="notification-title">${this._esc(n.message || n.title || "Notification")}</div>
            <div class="notification-text">${this._esc(n.source || n.level || "")}</div>
          </div>
          <div class="notification-time">${new Date(n.timestamp || "").toLocaleString()}</div>
        </div>
      `).join("");
    },
    _esc(str) { const d = document.createElement("div"); d.textContent = str; return d.innerHTML; },
  };

  // ── Panel: Security ──────────────────────────────────────────────────────
  const PanelSecurity = {
    async load() {
      try {
        const data = await ELARA.get("/v1/system/alerts");
        this.renderThreats(data.alerts || []);
      } catch (err) {
        Toast.show("Security: " + err.message, "error");
      }
    },
    renderThreats(alerts) {
      const container = $("#threatBreakdown");
      if (!container) return;
      container.innerHTML = alerts.slice(0, 5).map(a => `
        <div class="threat-factor">
          <span class="threat-factor-name">${this._esc(a.source || a.level || "system")}</span>
          <div class="threat-factor-bar"><div class="threat-factor-bar" style="width:70%"></div></div>
          <span class="threat-factor-val">${a.level || "info"}</span>
        </div>
      `).join("");
    },
    _esc(str) { const d = document.createElement("div"); d.textContent = str; return d.innerHTML; },
  };

  // ── Panel: Settings ──────────────────────────────────────────────────────
  const PanelSettings = {
    async load() {
      this.renderConnection();
      let auth = null;
      try {
        auth = await ELARA.authCheck();
        ELARA.currentUserEmail = auth?.email || "";
        if (auth?.email) {
          const displayName = auth.name || auth.email;
          const userNameEl = $("#userName");
          if (userNameEl) userNameEl.textContent = displayName;
          const userNameDesktop = $("#userNameDesktop");
          if (userNameDesktop) userNameDesktop.textContent = displayName;
        } else {
          const userNameEl = $("#userName");
          if (userNameEl) userNameEl.textContent = "Login";
          const userNameDesktop = $("#userNameDesktop");
          if (userNameDesktop) userNameDesktop.textContent = "Login";
        }
      } catch (_) {}
      this.renderVersion();
      const adminNav = $("#adminUsersNavItem");
      const providerNav = $("#adminProviderNavItem");
      const guestModeNav = $("#adminGuestModeNavItem");
      if (adminNav) adminNav.hidden = auth?.role !== "admin";
      if (providerNav) providerNav.hidden = auth?.role !== "admin";
      if (guestModeNav) guestModeNav.hidden = auth?.role !== "admin";
      this.bindAdminApprovalControls();
      if (auth?.role === "admin") {
        this.bindCentralProviderControls();
        this.loadCentralProviderStatus();
        this.bindGuestModeControls();
        this.loadGuestModeStatus();
      }
      this.bindGoogleDriveBackupControls();
      const query = new URLSearchParams(window.location.search);
      if (query.get("drive_backup") === "connected") {
        Toast.show("Google Drive connected securely.", "success");
        query.delete("drive_backup");
        const suffix = query.toString();
        window.history.replaceState({}, "", window.location.pathname + (suffix ? "?" + suffix : "") + window.location.hash);
      }
    },
    bindGoogleDriveBackupControls() { 
      const connect = $("#btnGoogleDriveConnect");
      const disconnect = $("#btnGoogleDriveDisconnect");
      if (connect && !connect.dataset.bound) {
        connect.dataset.bound = "1";
        connect.addEventListener("click", () => ELARA.startGoogleDriveBackupConnection());
      }
      if (disconnect && !disconnect.dataset.bound) {
        disconnect.dataset.bound = "1";
        disconnect.addEventListener("click", async () => {
          if (!window.confirm("Disconnect this ELARA account from Google Drive?")) return;
          disconnect.disabled = true;
          try {
            await ELARA.disconnectGoogleDriveBackup();
            Toast.show("Google Drive disconnected.", "success");
            await this.loadGoogleDriveBackupStatus();
          } catch (err) {
            Toast.show("Could not disconnect Google Drive: " + err.message, "error");
            disconnect.disabled = false;
          }
        });
      }
    },
    async loadGoogleDriveBackupStatus() {
      const status = $("#googleDriveBackupStatus");
      const disconnect = $("#btnGoogleDriveDisconnect");
      if (!status) return;
      status.textContent = "Checking Google Drive connection…";
      if (disconnect) disconnect.disabled = true;
      try {
        const result = await ELARA.googleDriveBackupStatus();
        status.textContent = result.connected
          ? "Connected to " + (result.google_email || "your Google account")
          : "Google Drive is not connected.";
        if (disconnect) disconnect.disabled = !result.connected;
      } catch (err) {
        status.textContent = err.status === 403
          ? "An approved Google sign-in is required before connecting Drive."
          : "Google Drive status is unavailable: " + err.message;
      }
    },
    bindAdminApprovalControls() {
      $$(".setting-category").forEach(button => {
        if (button.dataset.bound) return;
        button.dataset.bound = "1";
        button.addEventListener("click", () => {
          const category = button.getAttribute("data-category") || "";
          const target = "settings-" + category;
          $$(".setting-category").forEach(item => item.classList.toggle("active", item === button));
          $$(".settings-panel").forEach(panel => {
            panel.classList.toggle("active", panel.id === target);
            panel.hidden = panel.id !== target;
          });
          if (category === "admin-users") this.loadPendingUsers();
          if (category === "admin-provider") this.loadCentralProviderStatus();
          if (category === "backups") this.loadGoogleDriveBackupStatus();
        });
      });
      const refresh = $("#btnRefreshPendingUsers");
      if (refresh && !refresh.dataset.bound) {
        refresh.dataset.bound = "1";
        refresh.addEventListener("click", () => this.loadPendingUsers());
      }
    },
    bindGuestModeControls() {
      const toggle = $("#settingGuestMode");
      const status = $("#guestModeStatus");
      if (!toggle || toggle.dataset.bound) return;
      toggle.dataset.bound = "1";
      toggle.addEventListener("change", async () => {
        const requested = toggle.checked;
        toggle.disabled = true;
        if (status) status.textContent = "Saving Guest Mode setting…";
        try {
          const result = await ELARA.setGuestMode(requested);
          toggle.checked = Boolean(result.enabled);
          if (status) status.textContent = result.enabled
            ? "Guest Mode is ON. The login screen now offers an explicit guest option."
            : "Guest Mode is OFF. New guest sessions and existing unlinked guest sessions are blocked.";
          Toast.show(result.enabled ? "Guest Mode enabled." : "Guest Mode disabled.", "success");
        } catch (err) {
          toggle.checked = !requested;
          if (status) status.textContent = "Guest Mode setting could not be saved: " + err.message;
          Toast.show("Guest Mode update failed: " + err.message, "error");
        } finally {
          toggle.disabled = false;
        }
      });
    },
    async loadGuestModeStatus() {
      const toggle = $("#settingGuestMode");
      const status = $("#guestModeStatus");
      if (!toggle) return;
      toggle.disabled = true;
      if (status) status.textContent = "Checking Guest Mode…";
      try {
        const result = await ELARA.getGuestMode();
        toggle.checked = Boolean(result.enabled);
        if (status) status.textContent = result.enabled
          ? "Guest Mode is ON. Guests can choose to continue explicitly."
          : "Guest Mode is OFF. This is the secure default.";
      } catch (err) {
        if (status) status.textContent = "Guest Mode status unavailable: " + err.message;
      } finally {
        toggle.disabled = false;
      }
    },
    bindCentralProviderControls() {
      const provider = $("#centralProviderName");
      const save = $("#btnSaveCentralProvider");
      const test = $("#btnTestCentralProvider");
      if (!provider || !save) return;
      const readConfig = () => {
        const name = provider.value;
        const apiKey = $("#centralProviderApiKey")?.value.trim() || "";
        const baseUrl = $("#centralProviderBaseUrl")?.value.trim() || "";
        const model = $("#centralProviderModel")?.value.trim() || "";
        let config = {};
        if (name === "gemini") {
          if (!apiKey) throw new Error("Gemini API key zaroori hai.");
          config = { api_key: apiKey };
          if (model) config.model = model;
        } else if (name === "freellm") {
          if (!baseUrl || !model) throw new Error("FreeLLM ke liye Base URL aur Model dono zaroori hain.");
          config = { base_url: baseUrl, model };
          if (apiKey) config.api_key = apiKey;
        } else if (name === "ollama") {
          config = { url: baseUrl || "http://127.0.0.1:11434" };
          if (!model) throw new Error("Ollama model name zaroori hai.");
          config.model = model;
        } else if (name === "magnitude") {
          if (!baseUrl || !model) throw new Error("Magnitude ke liye URL aur Model dono zaroori hain.");
          config = { url: baseUrl, model };
        }
        return { name, config };
      };
      const updateFields = () => {
        const name = provider.value;
        const needsKey = name === "gemini" || name === "freellm";
        const needsUrl = name !== "gemini";
        const keyGroup = $("#centralProviderApiKeyGroup");
        const urlGroup = $("#centralProviderBaseUrlGroup");
        const modelGroup = $("#centralProviderModelGroup");
        if (keyGroup) keyGroup.hidden = !needsKey;
        if (urlGroup) urlGroup.hidden = !needsUrl;
        if (modelGroup) modelGroup.hidden = false;
        const url = $("#centralProviderBaseUrl");
        if (url) url.placeholder = name === "ollama" ? "http://127.0.0.1:11434" : name === "freellm" ? "https://your-openai-compatible-api/v1" : "https://your-magnitude-server";
      };
      if (!provider.dataset.bound) {
        provider.dataset.bound = "1";
        provider.addEventListener("change", updateFields);
      }
      updateFields();
      if (!save.dataset.bound) {
        save.dataset.bound = "1";
        save.addEventListener("click", async () => {
          let selected;
          try { selected = readConfig(); } catch (err) { Toast.show(err.message, "error"); return; }
          save.disabled = true;
          try {
            await ELARA.saveCentralProvider(selected.name, selected.config);
            const key = $("#centralProviderApiKey");
            if (key) key.value = "";
            Toast.show("Shared AI provider securely save ho gaya.", "success");
            await this.loadCentralProviderStatus();
          } catch (err) {
            Toast.show("Provider save nahi hua: " + err.message, "error");
          } finally {
            save.disabled = false;
          }
        });
      }
      if (test && !test.dataset.bound) {
        test.dataset.bound = "1";
        test.addEventListener("click", async () => {
          let selected;
          try { selected = readConfig(); } catch (err) { Toast.show(err.message, "error"); return; }
          test.disabled = true;
          const status = $("#centralProviderStatus");
          if (status) status.textContent = "Testing live provider connection…";
          try {
            const result = await ELARA.post(
              "/v1/admin/provider/" + encodeURIComponent(selected.name) + "/test",
              { body: { config: selected.config } }
            );
            if (status) status.textContent = "Connection successful: " + result.provider + (result.model ? " / " + result.model : "") + ". Credentials were not saved.";
            Toast.show("Provider connection successful. Ab Save shared provider karein.", "success");
          } catch (err) {
            if (status) status.textContent = "Connection failed. Check provider URL, model, credentials and network.";
            Toast.show("Provider connection test fail: " + err.message, "error");
          } finally {
            test.disabled = false;
          }
        });
      }
    },
    async loadCentralProviderStatus() {
      const status = $("#centralProviderStatus");
      if (!status) return;
      status.textContent = "Checking encrypted provider configuration…";
      try {
        const result = await ELARA.get("/v1/admin/provider");
        const providers = Array.isArray(result.configured_providers) ? result.configured_providers : [];
        status.textContent = providers.length
          ? "Configured provider(s): " + providers.join(", ") + ". Credentials are hidden."
          : "No shared AI provider configured yet. Test and save a provider before using chat.";
      } catch (err) {
        status.textContent = err.status === 403
          ? "Administrator permission required."
          : "Provider status unavailable: " + err.message;
      }
    },
    async loadPendingUsers() {
      const list = $("#pendingUsersList");
      const status = $("#pendingUsersStatus");
      const refresh = $("#btnRefreshPendingUsers");
      if (!list) return;
      if (refresh) refresh.disabled = true;
      if (status) status.textContent = "Loading accounts…";
      list.replaceChildren();
      try {
        const data = await ELARA.listAdminUsers();
        const users = Array.isArray(data?.users) ? data.users : [];
        if (!users.length) {
          if (status) status.textContent = "No accounts registered yet.";
          return;
        }
        const pendingCount = users.filter(user => user.account_status === "pending").length;
        if (status) status.textContent = users.length + " account(s) · " + pendingCount + " pending";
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
          const meta = document.createElement("div");
          meta.className = "setting-help";
          meta.textContent = (user.name || "Google account") + " · " + (user.role || "reader") + " · " + (user.account_status || "unknown");
          details.append(email, meta);
          const actions = document.createElement("div");
          actions.style.display = "flex";
          actions.style.gap = "8px";
          const addAction = (label, className, action) => {
            const button = document.createElement("button");
            button.type = "button";
            button.className = className;
            button.textContent = label;
            button.addEventListener("click", async () => {
              button.disabled = true;
              try {
                const result = await action();
                if (result?.cancelled) {
                  button.disabled = false;
                  return;
                }
                Toast.show("Account updated: " + user.email, "success");
                await this.loadPendingUsers();
              } catch (err) {
                button.disabled = false;
                Toast.show("Account update failed: " + err.message, "error");
              }
            });
            actions.append(button);
          };
          if (user.account_status === "pending") {
            addAction("Approve", "btn btn-primary", () => ELARA.approveUser(user.email));
          } else if (user.account_status === "disabled") {
            addAction("Enable", "btn btn-primary", () => ELARA.enableUser(user.email));
          } else if (
            user.email !== (ELARA.currentUserEmail || "") &&
            user.account_status !== "deletion_pending"
          ) {
            addAction("Disable", "btn btn-secondary", () => ELARA.disableUser(user.email));
          }
          if (
            user.email !== (ELARA.currentUserEmail || "") &&
            user.account_status !== "deletion_pending"
          ) {
            addAction("Review deletion", "btn btn-secondary", async () => {
              const preview = await ELARA.previewAccountDeletion(user.email);
              const data = preview.personal_data || {};
              const whatsapp = preview.whatsapp || {};
              const summary = [
                "Prepare deletion for " + user.email + "?",
                "",
                "Personal files: " + (data.files ?? 0),
                "Personal data size: " + (data.bytes ?? 0) + " bytes",
                "WhatsApp runtime active: " + (whatsapp.runtime_active ? "yes" : "no"),
                "WhatsApp auto-start enabled: " + (whatsapp.auto_start_enabled ? "yes" : "no"),
                "",
                "This blocks sign-in and attempts to stop WhatsApp. Personal data is NOT deleted.",
                "A separate irreversible purge is not available yet."
              ].join("\\n");
              if (!window.confirm(summary)) return { cancelled: true };
              return ELARA.prepareAccountDeletion(user.email);
            });
          }
          row.append(details, actions);
          list.append(row);
        });
      } catch (err) {
        if (status) status.textContent = err.status === 403
          ? "Admin permission is required."
          : "Could not load accounts: " + err.message;
      } finally {
        if (refresh) refresh.disabled = false;
      }
    },
    renderConnection() {
      const hs = $("#systemStatus");
      if (hs) hs.textContent = "API: " + location.hostname + " · secure=" + (location.protocol === "https:");
    },
    renderVersion() {
      const v = $("#appVersion");
      if (v) v.textContent = "1.0.0";
    },
  };

  // ── Panel: Help & Documentation ─────────────────────────────────────────
  
  // ── Panel: Help & Documentation ─────────────────────────────────────────
  const PanelHelp = {
    async load() {
      this.renderConnection();
      this.renderLanguageToggle();
      await this.loadTree();
      this.renderWelcome();
      this.bindHelpEvents();
      this.bindTreeEvents();
      this.bindSearchEvents();
      this.bindLanguageEvents();
    },
    renderConnection() {
      const connEl = $("#connectionStatus");
      if (connEl) {
        const isHttps = location.protocol === "https:";
        connEl.innerHTML = `
          <span class="status-indicator online"></span>
          <span class="status-text">Connected via ${location.hostname} · secure=${isHttps}</span>
        `;
      }
    },
    renderLanguageToggle() {
      const select = $("#helpLanguageSelect");
      if (select) {
        const lang = Settings.defaults.lang || "en";
        if (select.value !== lang) select.value = lang;
      }
    },
    async loadTree() {
      const treeEl = $("#helpTree");
      if (!treeEl) return;

      try {
        const docs = await ELARA.getDocs();
        if (!docs || !Array.isArray(docs)) return;
        treeEl.innerHTML = this._buildTree(docs);
      } catch (_) {
        treeEl.innerHTML = `<div class="help-empty"><p>Unable to load documentation.</p></div>`;
      }
    },
    _buildTree(docs, parentId) {
      let html = "";
      const items = docs.filter(d => d.parent_id === parentId);
      if (items.length === 0) return html;

      html += "<div class=\"help-tree\" role=\"group\">";
      for (const doc of items) {
        const isLeaf = docs.every(d => d.parent_id !== doc.id);
        html += `<div class="help-tree-item" role="treeitem" aria-level="${doc.level || 1}" aria-expanded="${!isLeaf ? "true" : "false"}" data-doc-id="${doc.id}">`;
        html += `<span class="tree-icon" aria-hidden="true">${isLeaf ? "›" : "▸"}</span>`;
        html += `<span>${doc.title}</span>`;
        if (doc.badge) {
          html += `<span class="tree-badge">${doc.badge}</span>`;
        }
        html += "</div>";
        if (!isLeaf) {
          html += this._buildTree(docs, doc.id);
        }
      }
      html += "</div>";
      return html;
    },
    renderWelcome() {
      const welcome = $("#helpWelcome");
      const content = $("#helpSectionContent");
      if (welcome) welcome.hidden = false;
      if (content) content.hidden = true;
    },
    async showSection(section) {
      const content = $("#helpSectionContent");
      const welcome = $("#helpWelcome");
      if (content) content.hidden = false;
      if (welcome) welcome.hidden = true;

      try {
        let data;
        switch (section) {
          case "getting-started": case "commands": case "guides": case "faq": {
            data = await ELARA.getGuide(section);
            break;
          }
          case "commands": {
            data = await ELARA.getCommands();
            break;
          }
          default:
            data = await ELARA.searchDocs(section || "", 50);
        }

        if (data && Array.isArray(data)) {
          content.innerHTML = this._renderContent(data, section);
        } else {
          content.innerHTML = `<div class="help-empty"><h3>No content found</h3><p>Try a different search term.</p></div>`;
        }
      } catch (err) {
        content.innerHTML = `<div class="help-empty"><h3>Something went wrong</h3><p>Could not load this section.</p></div>`;
        console.error("Help load error:", err);
      }
    },
    _renderContent(data, section) {
      let html = "";
      if (section === "commands" && Array.isArray(data) && data.length) {
        html += "<div class=\"help-section\">";
        html += "<h1>Command Reference</h1>";
        html += "<table><thead><tr><th>Command</th><th>Description</th><th>Category</th><th>Arguments</th></tr></thead><tbody>";
        for (const cmd of data) {
          html += "<tr>";
          html += "<td><code>" + this._esc(cmd.name || "") + "</code></td>";
          html += "<td>" + this._esc(cmd.description || "") + "</td>";
          html += "<td>" + this._esc(cmd.category || "") + "</td>";
          html += "<td class=\"mono\">" + (cmd.arguments || "") + "</td>";
          html += "</tr>";
        }
        html += "</tbody></table></div>";
      } else {
        html += "<div class=\"help-section\">";
        if (data.title) html += "<h1>" + this._esc(data.title) + "</h1>";
        if (data.summary) html += "<p>" + this._esc(data.summary) + "</p>";
        if (data.body) html += "<div>" + this._esc(data.body) + "</div>";
        if (data.steps && Array.isArray(data.steps)) {
          html += "<ol>";
          for (const step of data.steps) {
            html += "<li>" + this._esc(step) + "</li>";
          }
          html += "</ol>";
        }
        if (data.notes) html += "<p class=\"help-notes\"><strong>Notes:</strong> " + this._esc(data.notes) + "</p>";
        html += "</div>";
      }
      return html;
    },
    bindHelpEvents() {
      const searchInput = $("#helpSearchInput");
      if (searchInput) {
        searchInput.addEventListener("input", (e) => {
          const q = e.target.value.trim();
          if (!q) {
            this.renderWelcome();
            return;
          }
          this.searchDocs(q);
        });
      }

      const quickLinks = $$(".quick-link");
      for (const link of quickLinks) {
        link.addEventListener("click", () => {
          const section = link.dataset.section;
          this.showSection(section);
        });
      }
    },
    searchDocs(query) {
      const content = $("#helpSectionContent");
      if (content) content.innerHTML = `<div class="help-loading"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><path d="M12 2a10 10 0 0 1 10 10" strokeLinecap="round"/><path d="M12 22A10 10 0 0 1 2 12" strokeLinecap="round"/></svg><p>Searching documentation...</p></div>`;

      ELARA.searchDocs(query, 50).then(data => {
        if (data && Array.isArray(data)) {
          content.innerHTML = this._renderContent(data, "search");
        } else {
          content.innerHTML = `<div class="help-empty"><h3>No results</h3><p>Try a different search term.</p></div>`;
        }
      }).catch(err => {
        content.innerHTML = `<div class="help-empty"><h3>Search failed</h3><p>${this._esc(err.message || "Unknown error")}</p></div>`;
        console.error("Help search error:", err);
      });
    },
    bindTreeEvents() {
      const treeItems = $$(".help-tree-item");
      for (const item of treeItems) {
        item.addEventListener("click", () => {
          const parent = item.closest(".help-tree");
          if (parent) {
            const open = parent.querySelectorAll(".help-tree-item.open");
            for (const o of open) {
              if (o !== item) o.classList.remove("open");
            }
            item.classList.toggle("open");
          }
          const id = item.dataset.docId;
          if (id) {
            this.loadDocContent(id);
          }
        });
      }
    },
    async loadDocContent(docId) {
      const content = $("#helpSectionContent");
      const welcome = $("#helpWelcome");
      if (content) content.hidden = false;
      if (welcome) welcome.hidden = true;

      try {
        const data = await ELARA.getGuide(docId);
        content.innerHTML = this._renderContent(data, "doc");
      } catch (err) {
        content.innerHTML = `<div class="help-empty"><h3>Could not load document</h3><p>${this._esc(err.message || "Unknown error")}</p></div>`;
      }
    },
    bindLanguageEvents() {
      const select = $("#helpLanguageSelect");
      if (select) {
        select.addEventListener("change", () => {
          Settings.defaults.lang = select.value;
          Settings.save();
          this.refreshLocalizedStrings();
        });
      }
      this.refreshLocalizedStrings();
    },
    refreshLocalizedStrings() {
      const lang = $("#helpLanguageSelect")?.value || "en";
      const i18n = this._locales[lang] || this._locales["en"];
      if (!i18n) return;

      document.querySelectorAll("[data-i18n]").forEach(el => {
        const key = el.dataset.i18n;
        if (i18n[key] !== undefined) {
          el.textContent = i18n[key];
        }
      });
    },
    _locales: {
      en: {
        "help.welcome.title": "Welcome to ELARA Help",
        "help.welcome.desc": "Search or browse documentation, command references, guides, and FAQs.",
        "help.quick.getting_started": "Getting Started",
        "help.quick.commands": "Command Reference",
        "help.quick.guides": "Guides & Tutorials",
        "help.quick.faq": "FAQ",
        "help.tree.load_failed": "Unable to load documentation.",
      },
      ur: {
        "help.welcome.title": "ELTARA مدد اور دستاویزات",
        "help.welcome.desc": "مستندات، کامند رجنس، گائیڈز اور اکثر سے تلاش کریں۔",
        "help.quick.getting_started": "اشتغال کی شروعات",
        "help.quick.commands": "کامند رجسن",
        "help.quick.guides": "گائیڈز اور تیارکاریاں",
        "help.quick.faq": "اکثر سے",
        "help.tree.load_failed": "مستندات لوڈ نہیں ہو سکتی۔",
      },
    },
    _esc(str) {
      if (!str) return "";
      return String(str)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#039;");
    },
  };

// ── Sidebar ──────────────────────────────────────────────────────────────
  function toggleSidebar() {
    const app = els.app;
    if (!app) return;
    state.sidebarCollapsed = !state.sidebarCollapsed;
    app.classList.toggle("sidebar-collapsed", state.sidebarCollapsed);
    const toggle = $("#sidebarToggle");
    if (toggle) toggle.setAttribute("aria-expanded", state.sidebarCollapsed ? "false" : "true");
    sessionStorage.setItem("elara-sidebar", state.sidebarCollapsed ? "collapsed" : "expanded");
  }

  // ── Mobile sidebar toggle ────────────────────────────────────────────────
  function toggleMobileNav() {
    const app = els.app;
    if (!app) return;
    state.mobileNavOpen = !state.mobileNavOpen;
    app.classList.toggle("sidebar-open", state.mobileNavOpen);
    $("#mobileMenuBtn").setAttribute("aria-expanded", state.mobileNavOpen ? "true" : "false");
  }

  // ── Global search ────────────────────────────────────────────────────────
  function setupSearch() {
    const input = $("#globalSearch");
    if (!input) return;
    input.addEventListener("input", async () => {
      const q = input.value.trim().toLowerCase();
      if (!q) { $("#searchResults").hidden = true; return; }
      try {
        const [agents, tools] = await Promise.all([
          ELARA.get("/v1/agents/positions").catch(() => []),
          ELARA.listTools().catch(() => []),
        ]);
        const results = [];
        (agents || []).forEach(a => {
          if (a.name?.toLowerCase().includes(q)) results.push({ kind: "Agent", title: a.name, route: "agents" });
        });
        // Add route navigation
        (["dashboard", "chat", "agents", "memory", "notifications", "security", "settings"]).forEach(r => {
          if (r.startsWith(q) || q.startsWith(r)) {
            results.push({ kind: "Panel", title: r, route: r });
          }
        });
        const resultsEl = $("#searchResults");
        resultsEl.innerHTML = results.map(r => `
          <div class="search-result-item" data-route="${r.route}">
            <span class="search-result-kind">${r.kind}</span>
            <span class="search-result-title">${this._esc(r.title)}</span>
          </div>
        `).join("");
        resultsEl.hidden = false;
      } catch (_) {
        $("#searchResults").hidden = true;
      }
    });
  }

  // ── Keyboard shortcuts ───────────────────────────────────────────────────
  function setupShortcuts() {
    document.addEventListener("keydown", (e) => {
      const meta = e.metaKey || e.ctrlKey;
      const shift = e.shiftKey;
      const key = e.key;

      // Command palette
      if (meta && key.toLowerCase() === "k") {
        e.preventDefault();
        CommandPalette.open();
      }
      // Toggle sidebar
      if (meta && key.toLowerCase() === "s") {
        e.preventDefault();
        toggleSidebar();
      }
      // Toggle split view
      if (meta && key.toLowerCase() === "l") {
        e.preventDefault();
        toggleSplitView();
      }
      // Close modals
      if (key === "Escape") {
        CommandPalette.close();
        $(".modal-overlay.show")?.classList.remove("show");
      }

      // Panel shortcuts (1-7)
      if (!meta && !shift && key >= "1" && key <= "7") {
        const idx = parseInt(key) - 1;
        const panel = Object.keys(ROUTES)[idx];
        if (panel) {
          e.preventDefault();
          navigate(panel);
        }
      }
    });
  }

  // ── Command palette ──────────────────────────────────────────────────────
  const CommandPalette = {
    overlay: null,
    input: null,
    open() {
      this.overlay = $("#commandPalette");
      this.input = $("#commandPaletteInput");
      this.overlay.classList.add("show");
      this.input.focus();
    },
    close() {
      this.overlay?.classList.remove("show");
    },
  };

  // ── Toast system ─────────────────────────────────────────────────────────
  const Toast = {
    container: null,
    init() {
      this.container = $("#toastContainer");
      if (!this.container) {
        this.container = document.createElement("div");
        this.container.id = "toastContainer";
        document.body.appendChild(this.container);
      }
    },
    show(msg, type = "info", duration = 4000) {
      const toast = document.createElement("div");
      toast.className = `toast ${type}`;
      toast.innerHTML = `
        <span class="toast-icon">${type === "success" ? "✓" : type === "error" ? "✗" : type === "warning" ? "⚠" : "ℹ"}</span>
        <span class="toast-msg">${msg}</span>
        <button class="toast-close">✕</button>
      `;
      this.container.appendChild(toast);
      setTimeout(() => toast.remove(), duration);
    },
  };

  // ── Settings persistence ─────────────────────────────────────────────────
  const Settings = {
    defaults: {
      lang: "en",
      sidebarCollapsed: false,
    },
    load() {
      try {
        const raw = localStorage.getItem("elara-settings");
        if (raw) {
          const s = JSON.parse(raw);
          this.defaults = { ...this.defaults, ...s };
        }
      } catch (_) {}
    },
    save() {
      try {
        localStorage.setItem("elara-settings", JSON.stringify(this.defaults));
      } catch (_) {}
    },
  };

  // ── Fullscreen toggle ────────────────────────────────────────────────────
  function toggleFullscreen() {
    if (document.fullscreenElement) {
      document.exitFullscreen();
    } else {
      document.documentElement.requestFullscreen();
    }
  }

  // ── Split view toggle ────────────────────────────────────────────────────
  function toggleSplitView() {
    const ws = $(".workspace");
    if (!ws) return;
    const isSplit = ws.classList.toggle("split-view");
    if (isSplit) {
      const chat = document.getElementById("panel-chat");
      const agents = document.getElementById("panel-agents");
      const primary = document.getElementById("panel-chat");
      if (primary) {
        primary.classList.add("split-primary");
        primary.classList.remove("active", "hidden");
        if (chat) {
          chat.classList.add("active", "hidden");
        }
      }
      if (agents) {
        agents.classList.add("split-secondary", "active", "hidden");
      }
    } else {
      $$(".split-primary, .split-secondary").forEach(p => {
        p.classList.remove("split-primary", "split-secondary");
        p.classList.add("active");
        p.hidden = false;
      });
      navigate(state.activeRoute);
    }
    Toast.show(isSplit ? "Split view: Chat + Agents" : "Split view: off", "info");
  }

  // ── Mobile resize ────────────────────────────────────────────────────────
  function handleResize() {
    if (window.innerWidth <= 768) {
      els.mobileNav.style.display = "grid";
      els.app?.classList.add("mobile-only");
    } else {
      els.mobileNav.style.display = "none";
      els.app?.classList.remove("mobile-only");
    }
  }

  // ── WebSocket ────────────────────────────────────────────────────────────
  function connectWS() {
    if (state.ws !== undefined) return;
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    state.ws = new WebSocket(`${proto}//${location.host}/ws/live`);
    state.ws.onopen = () => {
      Toast.show("WebSocket connected", "success", 2000);
    };
    state.ws.onmessage = (e) => {
      try {
        const msg = JSON.parse(e.data);
        if (msg.type === "log") {
          Toast.show(msg.message || msg, msg.level || "info", 3000);
        }
      } catch (_) {}
    };
    state.ws.onclose = () => {
      Toast.show("WebSocket disconnected", "warning", 2000);
      setTimeout(connectWS, 5000);
    };
  }

  // ── Low-performance detection ────────────────────────────────────────────
  function detectLowPerf() {
    if (navigator.deviceMemory && navigator.deviceMemory <= 4) {
      document.documentElement.classList.add("low-perf");
    }
    if (window.matchMedia("(max-width: 768px)").matches) {
      document.documentElement.classList.add("mobile-mode");
    }
  }

  // ── Auto-resize textarea ─────────────────────────────────────────────────
  function autoResizeTextarea(textarea) {
    textarea.style.height = "auto";
    textarea.style.height = textarea.scrollHeight + "px";
  }

  // ── Init ─────────────────────────────────────────────────────────────────
  async function init() {
    // Do not initialize dashboard panels or protected sockets before sign-in.
    const authenticated = await window.ELARA_AUTH_READY;
    if (!authenticated) return;

    // Load settings
    Settings.load();

    // Attach global app object for inline onclick handlers
    window.app = {
      navigate,
      toggleSidebar,
      toggleMobileNav,
      toggleSplitView,
      connectWS,
      loadPanelData,
    };

    // Wire up navigation
    els.navItems.forEach(n => {
      n.addEventListener("click", () => navigate(n.dataset.page));
    });
    els.mobileNavItems.forEach(n => {
      n.addEventListener("click", () => navigate(n.dataset.page));
    });

    // Sidebar toggle (desktop)
    $("#sidebarToggle")?.addEventListener("click", toggleSidebar);

    // Mobile menu button
    $("#mobileMenuBtn")?.addEventListener("click", toggleMobileNav);

    // User menu dropdown (desktop + mobile)
    function setupUserMenu() {
      const triggers = [
        { trigger: $("#userMenuTrigger"), dropdown: $("#userDropdown") },
        { trigger: $("#userMenuTriggerDesktop"), dropdown: $("#userDropdownDesktop") },
      ];
      triggers.forEach(({ trigger, dropdown }) => {
        if (!trigger || !dropdown) return;
        trigger.addEventListener("click", (e) => {
          e.stopPropagation();
          dropdown.classList.toggle("open");
          const expanded = dropdown.classList.contains("open");
          trigger.setAttribute("aria-expanded", expanded);
        });
      });
      // Close dropdown when clicking outside
      document.addEventListener("click", (e) => {
        if (!e.target.closest(".user-menu") && !e.target.closest(".user-menu-desktop")) {
          $(".user-dropdown.open")?.classList.remove("open");
          $("#userMenuTrigger")?.setAttribute("aria-expanded", "false");
          $("#userMenuTriggerDesktop")?.setAttribute("aria-expanded", "false");
        }
      });
    }
    setupUserMenu();

    // Guest profiles can link a verified Google account without changing
    // their stable data-owner ID.
    const beginGoogleLink = () => window.location.assign("/v1/auth/google/start");
    $("#menuLinkGoogle")?.addEventListener("click", beginGoogleLink);
    $("#menuLinkGoogleDesktop")?.addEventListener("click", beginGoogleLink);
    const dialog = $("#guestRecoveryDialog");
    const recoveryDisplay = $("#guestRecoveryDisplay");
    const saved = $("#guestRecoverySaved");
    const closeRecovery = $("#guestRecoveryClose");
    const copyRecovery = $("#guestRecoveryCopy");
    let recoveryCode = "";
    saved?.addEventListener("change", () => {
      if (closeRecovery) closeRecovery.disabled = !saved.checked;
    });
    closeRecovery?.addEventListener("click", () => {
      if (saved.checked) dialog.close();
    });
    dialog?.addEventListener("cancel", event => {
      if (!saved?.checked) event.preventDefault();
    });
    copyRecovery?.addEventListener("click", async () => {
      if (!recoveryCode) return;
      try {
        await navigator.clipboard.writeText(recoveryCode);
        Toast.show("Recovery code copied. Keep it private.", "success");
      } catch (_) {
        Toast.show("Copy unavailable. Select and copy the code manually.", "error");
      }
    });
    try {
      const currentIdentity = await ELARA.authCheck();
      const canLinkGoogle = currentIdentity?.identity_type === "guest";
      ["#menuLinkGoogle", "#menuLinkGoogleDesktop"].forEach(selector => {
        const item = $(selector);
        if (item) item.hidden = !canLinkGoogle;
      });
      ["#menuGuestRecovery", "#menuGuestRecoveryDesktop"].forEach(selector => {
        const item = $(selector);
        if (item) item.hidden = !canLinkGoogle;
        item?.addEventListener("click", async () => {
          try {
            const result = await ELARA.createGuestRecoveryCode();
            recoveryCode = result.recovery_code;
            if (recoveryDisplay) recoveryDisplay.textContent = recoveryCode;
            if (saved) saved.checked = false;
            if (closeRecovery) closeRecovery.disabled = true;
            if (dialog && !dialog.open) dialog.showModal();
          } catch (err) {
            Toast.show("Could not create recovery code: " + err.message, "error");
          }
        });
      });
    } catch (_) {}

    // Logout clears the session-scoped bearer token before returning to sign-in.
    $("#menuLogout")?.addEventListener("click", () => {
      ELARA?.setAccessToken(null);
      window.location.reload();
    });

    // Close mobile sidebar when clicking outside
    document.addEventListener("click", (e) => {
      if (state.mobileNavOpen && !els.app?.contains(e.target)) {
        state.mobileNavOpen = false;
        els.app?.classList.remove("sidebar-open");
        $("#mobileMenuBtn").setAttribute("aria-expanded", "false");
      }
    });

    // Toggle fullscreen
    $("#btnFullscreen")?.addEventListener("click", toggleFullscreen);

    // Command palette button
    $("#btnCommandPalette")?.addEventListener("click", () => CommandPalette.open());

    // Close command palette on overlay click
    $("#commandPalette")?.addEventListener("click", (e) => {
      if (e.target === e.currentTarget) CommandPalette.close();
    });

    // Keyboard shortcuts
    setupShortcuts();

    // Search
    setupSearch();

    // Sidebar collapse restore from session storage
    try {
      const saved = sessionStorage.getItem("elara-sidebar");
      if (saved === "collapsed") {
        state.sidebarCollapsed = true;
        els.app?.classList.add("sidebar-collapsed");
        $("#sidebarToggle")?.setAttribute("aria-expanded", "false");
      }
    } catch (_) {}

    // Handle resize
    window.addEventListener("resize", handleResize);
    handleResize();

    // Low-perf detection
    detectLowPerf();

    // WebSocket (auto-connect)
    if (Settings.defaults.autoConnect !== false) {
      connectWS();
    }

    // Toast init
    Toast.init();

    // Initial load
    navigate("dashboard");

    // Expose globally for other scripts
    window.ELARA = ELARA;
  }

  // Run on DOM ready
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})(typeof window !== "undefined" ? window : globalThis);

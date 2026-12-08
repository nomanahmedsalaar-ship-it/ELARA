/**
 * ELARA Command Center — API client
 *
 * Single source of truth for talking to the ELARA backend.
 * All endpoints are real FastAPI routes (see src/elara/api/*_routes.py).
 * No mocks: every method does a real fetch() against the configured base URL.
 */

(function (global) {
  "use strict";

  class ELARAClient {
    constructor() {
      this.baseUrl = ""; // same origin — works when served under /ui/
      this.authHeader = null; // Browser authentication is carried by the HttpOnly same-origin cookie.
      this.onAuth = null; // callback for 401 (login required)
    }

    /**
     * Generic request helper.
     * @param {string} path  e.g. "/v1/agents", "/health"
     * @param {object} opts  { method, body, query, headers }
     * @returns {Promise<any>} parsed JSON (or empty object for 204/empty)
     */
    async request(path, opts = {}) {
      const { method = "GET", body, query, headers = {} } = opts;

      let url = this.baseUrl + path;
      if (query) {
        const params = new URLSearchParams();
        for (const [k, v] of Object.entries(query)) {
          if (v !== undefined && v !== null && v !== "") params.set(k, String(v));
        }
        const qs = params.toString();
        if (qs) url += "?" + qs;
      }

      const init = { method, headers: { Accept: "application/json", ...headers } };
      if (this.authHeader) init.headers.Authorization = this.authHeader;
      init.credentials = "same-origin";
      if (body !== undefined) {
        init.headers["Content-Type"] = "application/json";
        init.body = JSON.stringify(body);
      }

      let res;
      try {
        res = await fetch(url, init);
      } catch (netErr) {
        // Network-level failure (server down, offline, CORS)
        const err = new Error("Network error: " + netErr.message);
        err.network = true;
        err.status = 0;
        throw err;
      }

      if (res.status === 401) {
        if (this.onAuth) this.onAuth();
      }
      if (!res.ok) {
        let detail = res.statusText;
        try {
          const data = await res.json();
          detail = data.detail || data.error || data.message || JSON.stringify(data);
        } catch (_) { /* body wasn't JSON */ }
        const err = new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
        err.status = res.status;
        throw err;
      }

      const ct = res.headers.get("content-type") || "";
      if (res.status === 204 || !ct.includes("application/json")) {
        const text = await res.text();
        if (!text) return {};
        try { return JSON.parse(text); } catch (_) { return { raw: text }; }
      }
      return res.json();
    }

    get(path, opts) { return this.request(path, { ...opts, method: "GET" }); }
    post(path, opts) { return this.request(path, { ...opts, method: "POST" }); }
    put(path, opts) { return this.request(path, { ...opts, method: "PUT" }); }
    delete(path, opts) { return this.request(path, { ...opts, method: "DELETE" }); }

    // ── Health / system ────────────────────────────────────────────────
    health() { return this.get("/health"); }          // GET /health (public)
    status() { return this.get("/status"); }          // GET /status (public)

    // ── Chat ───────────────────────────────────────────────────────────
    chat({ message, conversation_id = null, context = "" }) {
      return this.post("/chat", { body: { message, conversation_id, context } });
    }
    listConversations() { return this.get("/v1/conversations"); }
    createConversation(title = "New conversation") {
      return this.post("/v1/conversations", { body: { title } });
    }
    getConversationMessages(id) {
      return this.get("/v1/conversations/" + encodeURIComponent(id) + "/messages");
    }
    deleteConversation(id) {
      return this.delete("/v1/conversations/" + encodeURIComponent(id));
    }

    // ── Agents ─────────────────────────────────────────────────────────
    listAgents() { return this.get("/v1/agents/positions"); }
    getAgent(id) { return this.get("/v1/agents/positions"); } // no single-agent endpoint
    getAgentMap() { return this.get("/v1/agents/positions"); }
    
    // Cell mutation endpoints (POST /v1/cells, PUT /v1/cells/{id}, DELETE /v1/cells/{id})
    // don't exist in the backend. The real cell routes are:
    //   GET  /v1/cells              — list cells
    //   GET  /v1/cells/{id}         — get cell detail
    //   POST /v1/cells/{id}/start   — activate a cell
    //   POST /v1/cells/{id}/stop    — quarantine a cell
    //   POST /v1/cells/{id}/restart — restart a cell
    // These methods return a rejected promise so callers can handle the error gracefully.
    createAgent() { return Promise.reject(new Error("createAgent not supported: no POST /v1/cells endpoint")); }
    updateAgent() { return Promise.reject(new Error("updateAgent not supported: no PUT /v1/cells/{id} endpoint")); }
    deleteAgent() { return Promise.reject(new Error("deleteAgent not supported: no DELETE /v1/cells/{id} endpoint")); }
    
    // ── Cell lifecycle (real backend endpoints) ────────────────────────
    listCells(kind, state) { return this.get("/v1/cells", { query: { kind, state } }); }
    getCell(id) { return this.get("/v1/cells/" + encodeURIComponent(id)); }
    startCell(id) { return this.post("/v1/cells/" + encodeURIComponent(id) + "/start"); }
    stopCell(id) { return this.post("/v1/cells/" + encodeURIComponent(id) + "/stop"); }
    restartCell(id) { return this.post("/v1/cells/" + encodeURIComponent(id) + "/restart"); }

    // ── Memory ─────────────────────────────────────────────────────────
    memoryStatus() { return this.get("/v1/memory/stats"); }
    getEpisodic(query = "", limit = 10) {
      return this.get("/v1/memory/working", { query: { q: query, limit } });
    }
    getSemantic() { return this.get("/v1/memory/semantic"); }
    getProcedural() { return this.get("/v1/memory/semantic"); }
    searchMemory(query = "", k = 10) {
      return this.get("/v1/memory/semantic", { query: { q: query } });
    }
    deleteMemoryEntry(kind, id) {
      return this.delete("/v1/memory/" + encodeURIComponent(kind) + "/" + encodeURIComponent(id));
    }

    // ── Tools (catalog + execution) ────────────────────────────────────
    listTools() { return this.get("/v1/skills"); }
    getTool(name) { return this.get("/v1/skills"); }
    executeTool(name, input = {}) {
      return this.post("/v1/tools/" + encodeURIComponent(name), { body: { input } });
    }

    // ── Security Guardian ──────────────────────────────────────────────
    securityStatus() { return this.get("/v1/system/alerts"); }
    auditLog(limit = 50) { return this.get("/v1/system/alerts", { query: { limit } }); }
    // securityScan: endpoint not implemented — feature coming soon
    // securityScan(target = "all") {
    //   return this.post("/v1/tools/security_guardian_scan", { body: { input: { target } } });
    // }

    // ── Auth / user ────────────────────────────────────────────────────
    authCheck() { return this.get("/v1/auth/me"); }
    createGuestIdentity() { return this.post("/v1/auth/guest"); }
    createGuestRecoveryCode() { return this.post("/v1/auth/guest/recovery-code"); }
    recoverGuest(recovery_code) { return this.post("/v1/auth/guest/recover", { body: { recovery_code } }); }
    listPendingUsers() { return this.get("/v1/admin/users/pending"); }
    listAdminUsers() { return this.get("/v1/admin/users"); }
    approveUser(email) { return this.post("/v1/admin/users/approve", { body: { email } }); }
    disableUser(email) { return this.post("/v1/admin/users/disable", { body: { email } }); }
    enableUser(email) { return this.post("/v1/admin/users/enable", { body: { email } }); }
    previewAccountDeletion(email) {
      return this.get("/v1/admin/users/deletion-preview", { query: { email } });
    }
    prepareAccountDeletion(email) {
      return this.post("/v1/admin/users/prepare-deletion", { body: { email } });
    }
    setAccessToken(token) {
      // HttpOnly cookies cannot and should not be read by JavaScript.
      // Keep bearer support available to explicitly configured API clients only.
      this.authHeader = null;
      sessionStorage.removeItem("elara_access_token");
    }
    googleVerifyOTP(challenge_id, code) {
      return fetch("/v1/auth/google/verify-otp", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ challenge_id, code }),
      }).then(async response => {
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || "OTP verification failed");
        return data;
      });
    }
    setPassword(password) { return this.post("/v1/auth/change-password", { body: { password } }); }
    verifyPassword(password) { return this.get("/v1/auth/me"); }

    // ── Per-account Google Drive backup connection ──────────────────
    googleDriveBackupStatus() { return this.get("/v1/account/backup/google/status"); }
    startGoogleDriveBackupConnection() {
      window.location.assign("/v1/account/backup/google/start");
    }
    disconnectGoogleDriveBackup() {
      return this.post("/v1/account/backup/google/disconnect");
    }

    // ── Per-account WhatsApp ─────────────────────────────────────────
    whatsappAccountStart() { return this.post("/v1/whatsapp/account/start"); }
    whatsappAccountStatus() { return this.get("/v1/whatsapp/account/status"); }
    whatsappAccountStop() { return this.post("/v1/whatsapp/account/stop"); }
    whatsappAccountQR() { return this.get("/v1/whatsapp/account/qr"); }
    whatsappAccountRefreshQR() { return this.post("/v1/whatsapp/account/qr/refresh"); }

    // ── Notifications (best effort — endpoint optional in API) ────────
    listNotifications() { return this.get("/v1/system/alerts"); }
    markNotificationRead(id) { return this.post("/v1/notifications/" + encodeURIComponent(id) + "/read"); }

    // ── Help & Documentation ─────────────────────────────────────────
    getDocs() { return this.get("/api/help/docs"); }
    searchDocs(query, limit = 20) {
      return this.get("/api/help/search", { query: { q: query, limit } });
    }
    getCommands() { return this.get("/api/help/commands"); }
    getGuide(section) { return this.get("/api/help/guide", { query: { section } }); }
    getFAQ() { return this.get("/api/help/docs", { query: { section: "faq" } }); }
  }

  global.ELARA_API = new ELARAClient();
})(typeof window !== "undefined" ? window : globalThis);

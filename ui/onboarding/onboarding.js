/* ELARA onboarding wizard logic — localhost only */
(function () {
  "use strict";

  const STEPS = [
    { id: "environment", label: "Environment" },
    { id: "dashboard", label: "Dashboard" },
    { id: "ai_provider", label: "AI Provider" },
    { id: "whatsapp", label: "WhatsApp" },
    { id: "complete", label: "Complete" },
  ];
  const $ = (s) => document.querySelector(s);

  let state = { step: "environment", data: {} };

  const STEP_HTML = {
    environment: `<div class="stats" id="stats"></div>
      <p class="muted" id="env-note"></p>
      <div class="actions"><button class="primary" id="btn-next-env" disabled>Next: Dashboard</button></div>`,

    dashboard: `<div class="grid">
        <div class="stat"><div class="k">Dashboard URL</div><div class="v" id="dash-url">http://127.0.0.1:8000/ui/</div></div>
        <div class="stat"><div class="k">Auto-launch browser</div><label class="switch"><input type="checkbox" id="auto-launch"><span class="track"></span></label></div>
      </div>
      <div class="actions">
        <button class="primary" id="btn-open-dash">Open Dashboard</button>
        <button class="secondary" id="btn-next-dash">Next: AI Provider</button>
      </div>`,

    ai_provider: `<div class="cards" id="providers">
        <div class="card">
          <div class="card-title">FreeLLMAPI (recommended)</div>
          <div class="card-body">Local OpenAI-compatible server. No external calls.</div>
          <div class="row"><label>Base URL: <input type="text" id="flm-url" value="http://127.0.0.1:3001/v1"></label></div>
          <div class="row"><label>Model: <input type="text" id="flm-model" value="auto"></label></div>
        </div>
        <div class="card">
          <div class="card-title">Ollama</div>
          <div class="card-body">Run models locally via Ollama.</div>
          <div class="row"><label>Ollama URL: <input type="text" id="oll-url" value="http://127.0.0.1:11434"></label></div>
        </div>
        <div class="card">
          <div class="card-title">Gemini (optional, paid)</div>
          <div class="card-body">Requires a Google AI API key.</div>
          <div class="row"><label>API key: <input type="password" id="gem-key" placeholder="sk-…"></label></div>
        </div>
      </div>
      <p class="muted" id="ai-note"></p>
      <div class="actions"><button class="primary" id="btn-next-ai" disabled>Next: WhatsApp</button></div>`,

    whatsapp: `<div class="status-bar">
        <span class="badge badge-na" id="wa-badge">Not started</span>
        <div id="wa-detail"></div>
      </div>
      <div class="qr" id="wa-qr"></div>
      <div class="actions"><button class="secondary" id="btn-skip-wa">Not now — Dashboard only</button></div>`,

    complete: `<p class="lead">Your ELARA assistant is installed and ready.</p>
      <div class="actions">
        <button class="primary" id="btn-open-cmd">Open Command Center</button>
        <button class="secondary" id="btn-restart">Run Setup Again</button>
      </div>`,
  };

  async function api(path, method = "GET", body) {
    const opts = { method, headers: { "Content-Type": "application/json" } };
    if (body !== undefined) opts.body = JSON.stringify(body);
    const r = await fetch(path, opts);
    let data = null;
    const t = await r.text();
    if (t) { try { data = JSON.parse(t); } catch (e) { data = t; } }
    return { ok: r.ok, status: r.status, data };
  }

  function setStep(s) {
    state.step = s;
    render();
  }

  async function renderStep() {
    const sec = document.getElementById("steps");
    if (sec) sec.innerHTML = "";
    const card = document.createElement("div");
    card.className = "panel";
    card.id = "panel-" + state.step;
    card.innerHTML = STEP_HTML[state.step] || "";
    sec.appendChild(card);

    if (state.step === "environment") {
      const r = await api("/v1/onboarding/check_ready");
      const s = document.getElementById("stats");
      const rows = [
        ["Server", r.data.install_status],
        ["Dashboard", r.data.dashboard_status],
        ["AI provider", r.data.ai_provider_status],
        ["WhatsApp", r.data.whatsapp_status],
      ];
      s.innerHTML = rows.map(([k, v]) =>
        `<div class="stat"><div class="k">${k}</div><div class="v"><span class="badge badge-${{
          ok: "ok", not_configured: "wait", not_started: "na", not_setup: "na",
          linking: "wait", linked: "ok", error: "err",
        }[v] || "na"}">${v}</span></div></div>`
      ).join("");
      document.getElementById("env-note").textContent = r.data.missing_items.join("; ") || "All systems healthy.";
      document.getElementById("btn-next-env").disabled = false;
    }

    if (state.step === "dashboard") {
      document.getElementById("dash-url").textContent = "http://127.0.0.1:8000/ui/";
      const auto = localStorage.getItem("elara_auto_launch") === "1";
      document.getElementById("auto-launch").checked = auto;
      document.getElementById("btn-open-dash").onclick = () => {
        window.open("http://127.0.0.1:8000/ui/", "_blank");
      };
      document.getElementById("btn-next-dash").onclick = async () => {
        const r = await api("/v1/onboarding/complete", "POST", { step: "dashboard", data: { auto_launch: document.getElementById("auto-launch").checked } });
        if (r.ok) setStep("ai_provider");
      };
    }

    if (state.step === "ai_provider") {
      document.getElementById("flm-url").value = localStorage.getItem("elara_flm_url") || "http://127.0.0.1:3001/v1";
      document.getElementById("flm-model").value = localStorage.getItem("elara_flm_model") || "auto";
      document.getElementById("oll-url").value = localStorage.getItem("elara_oll_url") || "http://127.0.0.1:11434";
      document.getElementById("gem-key").value = localStorage.getItem("elara_gem_key") || "";
      document.getElementById("ai-note").textContent =
        "Quickest start: leave Default provider as freellm and run the FreeLLMAPI stack. It is fully local and free.";
      document.getElementById("btn-next-ai").onclick = async () => {
        const data = {
          default_provider: "freellm",
          freellm_base_url: document.getElementById("flm-url").value,
          freellm_model: document.getElementById("flm-model").value,
          ollama_url: document.getElementById("oll-url").value,
          gemini_api_key: document.getElementById("gem-key").value,
        };
        const r = await api("/v1/onboarding/complete", "POST", { step: "ai_provider", data });
        if (r.ok) setStep("whatsapp");
      };
    }

    if (state.step === "whatsapp") {
      let r;
      try { r = await api("/v1/onboarding/whatsapp/status"); }
      catch (e) { r = { data: { state: "error", detail: "WhatsApp backend not available — ask your system admin to enable the WhatsApp onboarding integration." } }; }
      const badge = document.getElementById("wa-badge");
      const detail = document.getElementById("wa-detail");
      const qr = document.getElementById("wa-qr");
      detail.textContent = r.data.detail || "";
      if (r.data.state === "linked") {
        badge.className = "badge badge-ok"; badge.textContent = "Connected";
        qr.innerHTML = `<span class="muted">Live chat with your phone activated.</span>`;
      } else if (r.data.state === "waiting") {
        badge.className = "badge badge-wait"; badge.textContent = "Scan QR code";
        qr.innerHTML = `<img src="${r.data.qr_data_url}" alt="WhatsApp pairing QR">
            <p class="muted" style="margin-top:8px">Open WhatsApp &rarr; Settings &rarr; Linked devices &rarr; Link a device, then scan.</p>`;
      } else if (r.data.state === "error") {
        badge.className = "badge badge-err"; badge.textContent = "Connection error";
        qr.innerHTML = `<p class="muted">${r.data.detail} <button class="secondary" id="btn-retry-wa">Retry</button></p>`;
        document.getElementById("btn-retry-wa")?.addEventListener("click", async () => {
          const rr = await api("/v1/onboarding/whatsapp/retry", "POST");
          renderStep();
        });
      } else {
        badge.className = "badge badge-na"; badge.textContent = "Not linked yet";
        qr.innerHTML = `<p class="muted">Skip for now — the dashboard is fully functional without WhatsApp.</p>`;
      }
      document.getElementById("btn-skip-wa").onclick = () => setStep("complete");
    }

    if (state.step === "complete") {
      document.getElementById("btn-open-cmd").onclick = () => {
        window.open("http://127.0.0.1:8000/ui/", "_blank");
      };
      document.getElementById("btn-restart").onclick = async () => {
        await api("/v1/onboarding/reset", "POST");
        setStep("environment");
      };
    }

    show();
  }

  function show() {
    document.querySelectorAll(".panel").forEach((p) => p.classList.add("hidden"));
    const panel = document.getElementById("panel-" + state.step);
    if (panel) panel.classList.remove("hidden");
  }

  function renderStepper() {
    const s = document.getElementById("stepper");
    s.innerHTML = "";
    STEPS.forEach((st, i) => {
      const el = document.createElement("div");
      el.className = "step" + (st.id === state.step ? " cur" : "") + (i < STEPS.indexOf(state) ? " done" : "");
      el.textContent = st.id === "complete" ? "✓" : st.id.charAt(0).toUpperCase();
      el.dataset.id = st.id;
      el.addEventListener("click", async () => {
        if (el.classList.contains("done") || st.id === state.step) return;
        const r = await api("/v1/onboarding/complete", "POST", { step: st.id, data: state.data });
        if (r.ok) setStep(st.id);
      });
      s.appendChild(el);
    });
  }

  async function init() {
    renderStepper();
    await renderStep();
  }
  init();
})();

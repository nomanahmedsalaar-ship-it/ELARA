(function () {
  "use strict";
  const api = window.ELARA_API;
  let resolveReady;
  window.ELARA_AUTH_READY = new Promise(resolve => { resolveReady = resolve; });

  const shellStyle = "min-height:100vh;display:grid;place-items:center;background:#0b0f14;color:#e8edf5;font:16px system-ui;padding:24px;box-sizing:border-box";
  const cardStyle = "width:min(460px,100%);padding:32px;border:1px solid #263342;border-radius:18px;background:#111923;box-shadow:0 20px 80px #0008";
  const buttonStyle = "width:100%;padding:13px;border:0;border-radius:9px;background:#68d3c5;color:#071512;font-weight:700;cursor:pointer";
  const inputStyle = "width:100%;box-sizing:border-box;padding:12px;border:1px solid #526276;border-radius:8px;background:#0b0f14;color:#e8edf5;margin:6px 0 14px";
  function hideApp() {
    const app = document.querySelector(".app");
    if (app) app.hidden = true;
  }
  function createGate(title, description) {
    hideApp();
    document.getElementById("elara-auth-gate")?.remove();
    const gate = document.createElement("main");
    gate.id = "elara-auth-gate";
    gate.style.cssText = shellStyle;
    gate.innerHTML = '<section style="' + cardStyle + '">' +
      '<div style="font-size:13px;letter-spacing:4px;color:#72d6e8;margin-bottom:12px">◈ ELARA</div>' +
      '<h1 style="font-size:26px;margin:0 0 8px">' + title + '</h1>' +
      '<p style="color:#a8b5c5;line-height:1.5">' + description + '</p>' +
      '<div id="elara-gate-content"></div>' +
      '<p id="elara-gate-status" role="status" style="color:#a8b5c5;line-height:1.5"></p>' +
      '<p id="elara-gate-error" role="alert" style="color:#ff9d9d;min-height:22px;margin-bottom:0"></p></section>';
    document.body.appendChild(gate);
    return gate;
  }
  function showSignIn(message) {
    const gate = createGate("Welcome to ELARA", "Sign in securely with your Google account to continue.");
    gate.querySelector("#elara-gate-content").innerHTML =
      '<div style="display:grid;gap:10px;margin-top:20px">' +
      '<button id="elara-google-signup" style="' + buttonStyle + '">Sign up with Google</button>' +
      '<button id="elara-google-signin" style="width:100%;padding:13px;border:1px solid #526276;border-radius:9px;background:#e9f0f7;color:#111923;font-weight:700;cursor:pointer">Continue with Google</button></div>' +
      '<p style="font-size:12px;color:#8292a5;line-height:1.5;margin:12px 0 0">Guest access will only be available after the owner completes ELARA setup.</p>';
    const startGoogle = () => window.location.assign("/v1/auth/google/start");
    gate.querySelector("#elara-google-signup").addEventListener("click", startGoogle);
    gate.querySelector("#elara-google-signin").addEventListener("click", startGoogle);
    if (message) gate.querySelector("#elara-gate-error").textContent = message;
    return gate;
  }
  function showWaitingForAdmin() {
    const gate = createGate("Waiting for owner setup", "Your Google account is signed in. The ELARA owner must configure and successfully test an AI provider before anyone can use the dashboard or chat.");
    gate.querySelector("#elara-gate-content").innerHTML =
      '<p style="padding:14px;border:1px solid #526276;border-radius:9px;color:#d7e2ed">Setup is not complete yet. Please ask the ELARA administrator to finish provider setup.</p>' +
      '<button id="elara-refresh-readiness" style="' + buttonStyle + '">Check again</button>';
    gate.querySelector("#elara-refresh-readiness").addEventListener("click", () => window.location.reload());
  }
  function showProviderSetup() {
    const gate = createGate("Set up ELARA's AI", "You are the first administrator. Choose an AI provider, save its configuration, then run a real connection test. Dashboard and chat stay locked until the test succeeds.");
    const content = gate.querySelector("#elara-gate-content");
    content.innerHTML =
      '<label for="elara-provider" style="display:block;color:#cbd5e1">AI provider</label>' +
      '<select id="elara-provider" style="' + inputStyle + '">' +
      '<option value="gemini">Google Gemini</option><option value="freellm">FreeLLM API</option>' +
      '<option value="magnitude">Magnitude</option><option value="ollama">Ollama (local)</option></select>' +
      '<div id="elara-provider-fields"></div>' +
      '<button id="elara-save-test" style="' + buttonStyle + '">Save and test connection</button>';
    const select = content.querySelector("#elara-provider");
    const fields = content.querySelector("#elara-provider-fields");
    function renderFields() {
      const provider = select.value;
      const field = (id, label, type, placeholder) =>
        '<label for="' + id + '" style="display:block;color:#cbd5e1">' + label + '</label>' +
        '<input id="' + id + '" type="' + type + '" autocomplete="off" placeholder="' + placeholder + '" style="' + inputStyle + '">';
      if (provider === "gemini") {
        fields.innerHTML = field("elara-api-key", "Gemini API key", "password", "Paste API key") +
          field("elara-model", "Model (optional)", "text", "gemini-2.5-flash");
      } else if (provider === "freellm") {
        fields.innerHTML = field("elara-base-url", "API base URL", "url", "https://...") +
          field("elara-model", "Model", "text", "Model name") +
          field("elara-api-key", "API key (if required)", "password", "API key");
      } else if (provider === "magnitude") {
        fields.innerHTML = field("elara-url", "Magnitude URL", "url", "http://...") +
          field("elara-model", "Model", "text", "Model name");
      } else {
        fields.innerHTML = field("elara-url", "Ollama URL", "url", "http://127.0.0.1:11434") +
          field("elara-model", "Installed model", "text", "e.g. llama3.2");
      }
    }
    select.addEventListener("change", renderFields);
    renderFields();
    content.querySelector("#elara-save-test").addEventListener("click", async () => {
      const button = content.querySelector("#elara-save-test");
      const status = gate.querySelector("#elara-gate-status");
      const error = gate.querySelector("#elara-gate-error");
      const value = id => content.querySelector("#" + id)?.value.trim() || "";
      const provider = select.value;
      let config = {};
      if (provider === "gemini") config = { api_key: value("elara-api-key"), model: value("elara-model") || "gemini-2.5-flash" };
      if (provider === "freellm") config = { base_url: value("elara-base-url"), model: value("elara-model"), api_key: value("elara-api-key") };
      if (provider === "magnitude") config = { url: value("elara-url"), model: value("elara-model") };
      if (provider === "ollama") config = { url: value("elara-url") || "http://127.0.0.1:11434", model: value("elara-model") };
      button.disabled = true;
      button.style.opacity = "0.65";
      error.textContent = "";
      status.textContent = "Saving provider configuration...";
      try {
        await api.saveCentralProvider(provider, config);
        status.textContent = "Configuration saved. Testing a real AI request...";
        await api.testCentralProvider(provider);
        status.textContent = "Connection verified. Opening ELARA...";
        window.location.reload();
      } catch (err) {
        status.textContent = "";
        error.textContent = err.message || "Provider setup failed. Check the values and try again.";
        button.disabled = false;
        button.style.opacity = "1";
      }
    });
  }
  async function init() {
    try {
      await api.authCheck();
    } catch (err) {
      api.setAccessToken(null);
      const authError = new URLSearchParams(window.location.search).get("auth_error");
      const signInMessage = authError === "google_cancelled"
        ? "Google sign-in was cancelled. You can try again whenever you're ready."
        : "Google sign-in is required. " + (err.message || "Please continue with Google.");
      showSignIn(signInMessage);
      resolveReady(false);
      return;
    }
    try {
      const readiness = await api.getSetupReadiness();
      if (readiness.ready) {
        document.getElementById("elara-auth-gate")?.remove();
        const app = document.querySelector(".app");
        if (app) app.hidden = false;
        resolveReady(true);
      } else if (readiness.role === "admin") {
        showProviderSetup();
        resolveReady(false);
      } else {
        showWaitingForAdmin();
        resolveReady(false);
      }
    } catch (err) {
      const gate = createGate("Checking ELARA setup", "Your Google session is still active, but ELARA could not confirm whether the administrator has completed provider setup.");
      const content = gate.querySelector("#elara-gate-content");
      content.innerHTML = '<button id="elara-readiness-retry" style="' + buttonStyle + '">Retry setup check</button>';
      gate.querySelector("#elara-gate-error").textContent = err.message || "Setup status is temporarily unavailable.";
      content.querySelector("#elara-readiness-retry").addEventListener("click", async () => {
        const button = content.querySelector("#elara-readiness-retry");
        button.disabled = true;
        button.textContent = "Checking...";
        gate.querySelector("#elara-gate-error").textContent = "";
        try {
          const readiness = await api.getSetupReadiness();
          if (readiness.ready) window.location.reload();
          else if (readiness.role === "admin") showProviderSetup();
          else showWaitingForAdmin();
        } catch (retryError) {
          gate.querySelector("#elara-gate-error").textContent = retryError.message || "Setup status is still unavailable. Please retry.";
          button.disabled = false;
          button.textContent = "Retry setup check";
        }
      });
      resolveReady(false);
    }
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init, { once: true });
  else init();
})();

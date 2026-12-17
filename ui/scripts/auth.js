(function () {
  "use strict";
  const api = window.ELARA_API;
  let resolveReady;
  window.ELARA_AUTH_READY = new Promise(resolve => { resolveReady = resolve; });

  function showGate() {
    const app = document.querySelector(".app");
    if (app) app.hidden = true;
    const gate = document.createElement("main");
    gate.id = "elara-auth-gate";
    gate.style.cssText = "min-height:100vh;display:grid;place-items:center;background:#0b0f14;color:#e8edf5;font:16px system-ui;padding:24px;box-sizing:border-box";
    gate.innerHTML = '<section style="width:min(420px,100%);padding:32px;border:1px solid #263342;border-radius:18px;background:#111923;box-shadow:0 20px 80px #0008">' +
      '<div style="font-size:13px;letter-spacing:4px;color:#72d6e8;margin-bottom:12px">◈ ELARA</div>' +
      '<h1 style="font-size:26px;margin:0 0 8px">Welcome to ELARA</h1>' +
      '<p style="color:#a8b5c5;line-height:1.5">Sign in securely with your Google account to continue.</p>' +
      '<div style="display:grid;gap:10px;margin-top:20px">' +
      '<button id="elara-google-signup" style="width:100%;padding:13px;border:0;border-radius:9px;background:#68d3c5;color:#071512;font-weight:700;cursor:pointer">Sign up with Google</button>' +
      '<button id="elara-google-signin" style="width:100%;padding:13px;border:1px solid #526276;border-radius:9px;background:#e9f0f7;color:#111923;font-weight:700;cursor:pointer">Continue with Google</button>' +
      '</div>' +
      '<p style="font-size:12px;color:#8292a5;line-height:1.5;margin:12px 0 0">Guest access will only be available after the owner completes ELARA setup.</p>' +
      '<p id="elara-auth-error" role="alert" style="color:#ff9d9d;min-height:22px;margin-bottom:0"></p></section>';
    document.body.appendChild(gate);
    const startGoogle = () => window.location.assign("/v1/auth/google/start");
    gate.querySelector("#elara-google-signup").addEventListener("click", startGoogle);
    gate.querySelector("#elara-google-signin").addEventListener("click", startGoogle);
    return gate;
  }

  async function init() {
    const gate = showGate();
    const error = gate.querySelector("#elara-auth-error");
    try {
      await api.authCheck();
      gate.remove();
      const app = document.querySelector(".app");
      if (app) app.hidden = false;
      resolveReady(true);
    } catch (err) {
      api.setAccessToken(null);
      error.textContent = "Google sign-in is required. " + (err.message || "Please continue with Google.");
    }
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init, { once: true });
  else init();
})();

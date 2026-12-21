(function () {
  "use strict";
  const api = window.ELARA_API;
  let resolveReady;
  window.ELARA_AUTH_READY = new Promise(resolve => { resolveReady = resolve; });


  function finishAuth(gate) {
    gate.remove();
    const app = document.querySelector(".app");
    if (app) app.hidden = false;
    resolveReady(true);
  }

  function showGuestRecovery(gate, recoveryCode, providerConfigured) {
    const section = gate.querySelector("section");
    section.innerHTML = '<div style="font-size:13px;letter-spacing:4px;color:#72d6e8;margin-bottom:12px">◈ ELARA</div>' +
      '<h1 style="font-size:26px;margin:0 0 8px">Save your guest recovery code</h1>' +
      '<p style="color:#a8b5c5;line-height:1.5">This code is shown only once. Save it somewhere safe so you can recover this guest profile if you lose this browser session.</p>' +
      (providerConfigured === false ? '<p role="status" style="padding:10px;border:1px solid #8b6b35;border-radius:8px;color:#f2d49b;line-height:1.5">Guest access is active. AI chat is waiting for the Admin to configure the shared household AI provider.</p>' : '') +
      '<label for="elara-guest-recovery-display" style="display:block;margin:18px 0 8px">Your recovery code</label>' +
      '<textarea id="elara-guest-recovery-display" readonly rows="3" spellcheck="false" style="box-sizing:border-box;width:100%;padding:12px;border:1px solid #405064;border-radius:8px;background:#0b1119;color:white;resize:vertical"></textarea>' +
      '<button id="elara-guest-recovery-copy" type="button" style="width:100%;padding:12px;margin-top:10px;border:1px solid #526276;border-radius:9px;background:#e9f0f7;color:#111923;font-weight:700;cursor:pointer">Copy recovery code</button>' +
      '<p id="elara-guest-recovery-status" role="status" style="min-height:22px;color:#a8b5c5"></p>' +
      '<label style="display:flex;gap:10px;align-items:center;margin:12px 0;color:#e8edf5"><input id="elara-guest-recovery-saved" type="checkbox"> I have saved this recovery code</label>' +
      '<button id="elara-guest-recovery-continue" type="button" disabled style="width:100%;padding:13px;border:0;border-radius:9px;background:#68d3c5;color:#071512;font-weight:700;cursor:pointer;opacity:.5">Continue to ELARA</button>';
    const display = section.querySelector("#elara-guest-recovery-display");
    const status = section.querySelector("#elara-guest-recovery-status");
    const saved = section.querySelector("#elara-guest-recovery-saved");
    const proceed = section.querySelector("#elara-guest-recovery-continue");
    display.value = recoveryCode;
    section.querySelector("#elara-guest-recovery-copy").addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(recoveryCode);
        status.textContent = "Recovery code copied.";
      } catch (_) {
        display.focus();
        display.select();
        status.textContent = "Automatic copy unavailable. Code selected; copy it manually.";
      }
    });
    saved.addEventListener("change", () => {
      proceed.disabled = !saved.checked;
      proceed.style.opacity = saved.checked ? "1" : ".5";
    });
    proceed.addEventListener("click", () => {
      if (saved.checked) finishAuth(gate);
    });
  }

  async function createAndShowRecovery(gate, providerConfigured) {
    const section = gate.querySelector("section");
    try {
      const recovery = await api.createGuestRecoveryCode();
      showGuestRecovery(gate, recovery.recovery_code, providerConfigured);
    } catch (err) {
      section.innerHTML = '<div style="font-size:13px;letter-spacing:4px;color:#72d6e8;margin-bottom:12px">◈ ELARA</div>' +
        '<h1 style="font-size:26px;margin:0 0 8px">Secure your guest profile</h1>' +
        '<p style="color:#a8b5c5;line-height:1.5">ELARA could not create your recovery code. Retry before continuing so you can recover this profile if the browser session is lost.</p>' +
        '<p id="elara-recovery-error" role="alert" style="color:#ff9d9d"></p>' +
        '<button id="elara-recovery-retry" type="button" style="width:100%;padding:13px;border:0;border-radius:9px;background:#68d3c5;color:#071512;font-weight:700;cursor:pointer">Retry recovery code</button>';
      section.querySelector("#elara-recovery-error").textContent = err.message || "Recovery code creation failed.";
      section.querySelector("#elara-recovery-retry").addEventListener("click", () => createAndShowRecovery(gate));
    }
  }

  function showGate() {
    const app = document.querySelector(".app");
    if (app) app.hidden = true;
    const gate = document.createElement("main");
    gate.id = "elara-auth-gate";
    gate.style.cssText = "min-height:100vh;display:grid;place-items:center;background:#0b0f14;color:#e8edf5;font:16px system-ui;padding:24px;box-sizing:border-box";
    gate.innerHTML = '<section style="width:min(420px,100%);padding:32px;border:1px solid #263342;border-radius:18px;background:#111923;box-shadow:0 20px 80px #0008">' +
      '<div style="font-size:13px;letter-spacing:4px;color:#72d6e8;margin-bottom:12px">◈ ELARA</div>' +
      '<h1 style="font-size:26px;margin:0 0 8px">Welcome back</h1>' +
      '<p id="elara-auth-description" style="color:#a8b5c5;line-height:1.5">Sign in securely with your Google account.</p>' +
      '<div style="display:grid;gap:10px;margin-top:20px">' +
      '<button id="elara-google-signup" style="width:100%;padding:13px;border:0;border-radius:9px;background:#68d3c5;color:#071512;font-weight:700;cursor:pointer">Sign up with Google</button>' +
      '<button id="elara-google-signin" style="width:100%;padding:13px;border:1px solid #526276;border-radius:9px;background:#e9f0f7;color:#111923;font-weight:700;cursor:pointer">Continue with Google</button>' +
      '<button id="elara-guest-start" style="width:100%;padding:13px;border:1px solid #526276;border-radius:9px;background:transparent;color:#e8edf5;font-weight:700;cursor:pointer">Continue without Google</button>' +
      '<button id="elara-guest-recover-toggle" type="button" style="width:100%;padding:10px;border:0;background:transparent;color:#72d6e8;cursor:pointer">Recover an existing guest profile</button></div>' +
      '<form id="elara-guest-recover-form" hidden style="margin-top:14px">' +
      '<label for="elara-guest-recovery-code" style="display:block;margin-bottom:8px">Guest recovery code</label>' +
      '<input id="elara-guest-recovery-code" autocomplete="off" required minlength="32" maxlength="128" placeholder="Paste your recovery code" style="box-sizing:border-box;width:100%;padding:12px;border:1px solid #405064;border-radius:8px;background:#0b1119;color:white">' +
      '<button type="submit" style="width:100%;padding:12px;margin-top:10px;border:0;border-radius:9px;background:#68d3c5;color:#071512;font-weight:700;cursor:pointer">Restore guest profile</button></form>' +
      '<p style="font-size:12px;color:#8292a5;line-height:1.5;margin:12px 0 0">New here? Sign up. Already have an ELARA account? Continue with Google. ELARA securely checks your Google account and creates or opens the matching account.</p>' +

      '<p id="elara-auth-error" role="alert" style="color:#ff9d9d;min-height:22px;margin-bottom:0"></p></section>';
    document.body.appendChild(gate);
    const error = gate.querySelector("#elara-auth-error");
    const startGoogle = () => window.location.assign("/v1/auth/google/start");
    gate.querySelector("#elara-google-signup").addEventListener("click", startGoogle);
    gate.querySelector("#elara-google-signin").addEventListener("click", startGoogle);
    gate.querySelector("#elara-guest-start").addEventListener("click", async () => {
      const guestButton = gate.querySelector("#elara-guest-start");
      guestButton.disabled = true;
      error.textContent = "";
      try {
        await api.createGuestIdentity();
        await createAndShowRecovery(gate);
      } catch (err) {
        error.textContent = err.message || "Could not start a local guest session.";
        guestButton.disabled = false;
      }
    });
    return gate;
  }

  async function init() {
    const gate = showGate();
    const error = gate.querySelector("#elara-auth-error");
    const recoverToggle = gate.querySelector("#elara-guest-recover-toggle");
    const recoverForm = gate.querySelector("#elara-guest-recover-form");
    recoverToggle.addEventListener("click", () => {
      recoverForm.hidden = !recoverForm.hidden;
    });
    recoverForm.addEventListener("submit", async event => {
      event.preventDefault();
      error.textContent = "";
      const recoveryCode = gate.querySelector("#elara-guest-recovery-code").value.trim();
      try {
        await api.recoverGuest(recoveryCode);
        finishAuth(gate);
      } catch (err) {
        error.textContent = err.message || "Guest recovery failed. Check the code and try again.";
      }
    });

    try {
      await api.authCheck();
      gate.remove();
      const app = document.querySelector(".app");
      if (app) app.hidden = false;
      resolveReady(true);
      return;
    } catch (_) {
      api.setAccessToken(null);
    }
    // LAN guest mode activates immediately after the first verified Admin signs in.
    try {
      const setup = await api.householdStatus();
      const guestButton = gate.querySelector("#elara-guest-start");
      if (!setup.guest_access_enabled) {
        guestButton.disabled = true;
        guestButton.textContent = "Guest access unlocks after Admin setup";
        guestButton.style.opacity = ".55";
        gate.querySelector("#elara-auth-description").textContent =
          "First, the household administrator must sign in with Google. Guest access then activates on this LAN; AI chat becomes available after the Admin configures a shared provider.";
        error.textContent = setup.admin_configured
          ? "Admin account is ready. Guest access should now be available; shared AI chat depends on provider setup."
          : "No household administrator is configured yet. Sign in with Google to become the first Admin.";
        return;
      }
      await api.createGuestIdentity();
      // Require the user to save the one-time recovery code before entering.
      await createAndShowRecovery(gate, setup.provider_configured);
      return;
    } catch (guestError) {
      error.textContent = guestError.message || "Could not check household setup. Sign in with Google or retry.";
    }
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init, { once: true });
  else init();
})();
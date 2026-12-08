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
      '<form id="elara-otp-form" hidden style="margin-top:18px">' +
      '<label for="elara-otp-code" style="display:block;margin-bottom:8px">6-digit email verification code</label>' +
      '<input id="elara-otp-code" inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{6}" maxlength="6" required placeholder="000000" style="box-sizing:border-box;width:100%;padding:13px;border:1px solid #405064;border-radius:8px;background:#0b1119;color:white;font-size:20px;letter-spacing:8px">' +
      '<button type="submit" style="width:100%;padding:13px;margin-top:12px;border:0;border-radius:9px;background:#68d3c5;color:#071512;font-weight:700;cursor:pointer">Verify and open ELARA</button></form>' +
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
        try {
          const recovery = await api.createGuestRecoveryCode();
          window.prompt("Save this ELARA guest recovery code somewhere safe. It is shown only once:", recovery.recovery_code);
        } catch (recoveryError) {
          error.textContent = "Guest profile started, but a recovery code could not be created. You can continue; protect this browser session.";
        }
        gate.remove();
        const app = document.querySelector(".app");
        if (app) app.hidden = false;
        resolveReady(true);
      } catch (err) {
        error.textContent = err.message || "Could not start a local guest session.";
        guestButton.disabled = false;
      }
    });
    return gate;
  }

  async function init() {
    const gate = showGate();
    const params = new URLSearchParams(window.location.search);
    const challenge = params.get("otp_challenge");
    const email = params.get("otp_email");
    const form = gate.querySelector("#elara-otp-form");
    const button = gate.querySelector("#elara-google-signin");
    const signupButton = gate.querySelector("#elara-google-signup");
    const description = gate.querySelector("#elara-auth-description");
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
        gate.remove();
        const app = document.querySelector(".app");
        if (app) app.hidden = false;
        resolveReady(true);
      } catch (err) {
        error.textContent = err.message || "Guest recovery failed. Check the code and try again.";
      }
    });

    if (challenge) {
      button.hidden = true;
      signupButton.hidden = true;
      gate.querySelector("#elara-guest-start").hidden = true;
      gate.querySelector("#elara-guest-recover-toggle").hidden = true;
      gate.querySelector("#elara-guest-recover-form").hidden = true;
      form.hidden = false;
      description.textContent = "Enter the verification code sent to " + (email || "your verified email") + ". The code expires in 10 minutes.";
      form.addEventListener("submit", async event => {
        event.preventDefault();
        error.textContent = "";
        try {
          const result = await api.googleVerifyOTP(challenge, gate.querySelector("#elara-otp-code").value.trim());
          api.setAccessToken(result.access_token);
          history.replaceState({}, document.title, location.pathname);
          gate.remove();
          const app = document.querySelector(".app");
          if (app) app.hidden = false;
          resolveReady(true);
        } catch (err) { error.textContent = err.message || "Verification failed. Try again."; }
      });
      return;
    }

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
    // Keep the dashboard locked until Google + OTP verification succeeds.
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init, { once: true });
  else init();
})();
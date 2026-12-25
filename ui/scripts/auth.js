(function () {
  "use strict";
  const api = window.ELARA_API;
  let resolveReady;
  window.ELARA_AUTH_READY = new Promise(resolve => { resolveReady = resolve; });

  const copy = {
    en: {
      welcome: "Welcome to ELARA",
      intro: "Your personal AI workspace. ELARA will guide you through secure setup.",
      language: "Language",
      guided: "Guide me step by step",
      skip: "I know the setup — skip the guide",
      steps: ["1. Sign in with your Google account.", "2. The first verified account becomes the household Admin.", "3. The Admin configures and tests the shared AI provider."],
      google: "Continue with Google",
      firstAdmin: "No household Admin exists yet. The first verified Google account will become the Admin.",
      adminReady: "The household Admin is already configured. Sign in with your own Google account.",
      checking: "Checking household setup…",
      error: "Could not check household setup. Please retry.",
      recovery: "Recover an existing guest profile",
      recoveryLabel: "Guest recovery code",
      recoverySubmit: "Restore profile",
      recoveryFailed: "Guest recovery failed. Check the code and try again.",
      secure: "Secure sign-in",
      required: "Google sign-in is required. Skipping the guide never skips authentication or security setup."
    },
    roman: {
      welcome: "ELARA mein khush aamdeed",
      intro: "Aap ka personal AI workspace. ELARA aap ko mehfooz setup step by step karwaye gi.",
      language: "Zabaan",
      guided: "Mujhe step by step guide karein",
      skip: "Mujhe setup aata hai — guide skip karein",
      steps: ["1. Apne Google account se sign in karein.", "2. Pehla verified account household Admin banega.", "3. Admin shared AI provider configure karke connection test karega."],
      google: "Google ke saath continue karein",
      firstAdmin: "Abhi household Admin maujood nahi. Pehla verified Google account Admin banega.",
      adminReady: "Household Admin pehle se configure hai. Apne Google account se sign in karein.",
      checking: "Household setup check ho raha hai…",
      error: "Household setup check nahi ho saka. Dobara koshish karein.",
      recovery: "Purana guest profile recover karein",
      recoveryLabel: "Guest recovery code",
      recoverySubmit: "Profile restore karein",
      recoveryFailed: "Guest recovery nahi ho saki. Code check karke dobara koshish karein.",
      secure: "Mehfooz sign-in",
      required: "Google sign-in zaroori hai. Guide skip karne se authentication ya security setup skip nahi hota."
    }
  };

  function finishAuth(gate) {
    gate.remove();
    const app = document.querySelector(".app");
    if (app) app.hidden = false;
    resolveReady(true);
  }

  function language() {
    return localStorage.getItem("elara-language") === "roman" ? "roman" : "en";
  }

  function showGate() {
    const app = document.querySelector(".app");
    if (app) app.hidden = true;
    const gate = document.createElement("main");
    gate.id = "elara-auth-gate";
    gate.style.cssText = "min-height:100vh;display:grid;place-items:center;background:radial-gradient(ellipse at 50% 20%,#173448 0%,#0b0f14 58%);color:#e8edf5;font:16px system-ui;padding:24px;box-sizing:border-box";
    gate.innerHTML = '<section style="width:min(520px,100%);padding:clamp(22px,5vw,38px);border:1px solid #294354;border-radius:22px;background:linear-gradient(145deg,#142330f5,#101720f5);box-shadow:0 24px 90px #0009">' +
      '<div aria-hidden="true" style="width:66px;height:66px;border-radius:50%;margin:0 auto 18px;background:radial-gradient(circle at 35% 30%,#b6ffff,#39bfd0 34%,#176078 68%,#102a3b);box-shadow:0 0 36px #36c6df66;animation:elaraPulse 3s ease-in-out infinite"></div>' +
      '<div style="text-align:center;font-size:12px;letter-spacing:5px;color:#79ddeb;margin-bottom:10px">◈ ELARA</div>' +
      '<h1 id="elara-welcome-title" style="text-align:center;font-size:30px;margin:0 0 10px"></h1>' +
      '<p id="elara-welcome-intro" style="text-align:center;color:#b2c3d0;line-height:1.6;margin:0 0 22px"></p>' +
      '<label for="elara-language" style="display:block;color:#c5d2dc;font-size:13px;margin-bottom:7px" id="elara-language-label"></label>' +
      '<select id="elara-language" style="width:100%;padding:12px;border:1px solid #43596a;border-radius:10px;background:#0c151e;color:#fff;margin-bottom:16px"><option value="en">English</option><option value="roman">Roman Urdu</option></select>' +
      '<div id="elara-guide-choice" style="display:grid;gap:9px">' +
      '<button id="elara-guide-start" type="button" style="padding:13px;border:0;border-radius:10px;background:#71d7df;color:#07151a;font-weight:750">Guide me step by step</button>' +
      '<button id="elara-guide-skip" type="button" style="padding:13px;border:1px solid #526879;border-radius:10px;background:transparent;color:#e8edf5;font-weight:650">I know the setup — skip the guide</button></div>' +
      '<div id="elara-guide-steps" hidden style="margin:18px 0;padding:14px;border:1px solid #294354;border-radius:12px;background:#0b151e;line-height:1.8;color:#c8d8e3"></div>' +
      '<p id="elara-household-status" role="status" style="color:#b7c8d5;line-height:1.55;margin:18px 0 10px"></p>' +
      '<button id="elara-google-signin" type="button" style="width:100%;padding:14px;border:0;border-radius:10px;background:#f1f5f9;color:#111923;font-weight:750;cursor:pointer">Continue with Google</button>' +
      '<p id="elara-auth-required" style="font-size:12px;color:#8fa2b3;line-height:1.55;margin:12px 0 0"></p>' +
      '<details style="margin-top:18px"><summary id="elara-recovery-summary" style="color:#78d9e7;cursor:pointer"></summary><form id="elara-guest-recover-form" style="margin-top:12px">' +
      '<label id="elara-recovery-label" for="elara-guest-recovery-code" style="display:block;margin-bottom:7px"></label>' +
      '<input id="elara-guest-recovery-code" autocomplete="off" required minlength="32" maxlength="128" style="box-sizing:border-box;width:100%;padding:12px;border:1px solid #405064;border-radius:8px;background:#0b1119;color:white">' +
      '<button id="elara-recovery-submit" type="submit" style="width:100%;padding:12px;margin-top:10px;border:0;border-radius:9px;background:#71d7df;color:#07151a;font-weight:700"></button></form></details>' +
      '<p id="elara-auth-error" role="alert" style="color:#ff9d9d;min-height:22px;margin-bottom:0"></p></section>' +
      '<style>@keyframes elaraPulse{0%,100%{transform:scale(1);filter:brightness(1)}50%{transform:scale(1.07);filter:brightness(1.18)}}@media(prefers-reduced-motion:reduce){#elara-auth-gate *{animation:none!important;transition:none!important}}</style>';
    document.body.appendChild(gate);

    const select = gate.querySelector("#elara-language");
    const guideSteps = gate.querySelector("#elara-guide-steps");
    const error = gate.querySelector("#elara-auth-error");
    function render() {
      const t = copy[language()];
      gate.querySelector("#elara-welcome-title").textContent = t.welcome;
      gate.querySelector("#elara-welcome-intro").textContent = t.intro;
      gate.querySelector("#elara-language-label").textContent = t.language;
      gate.querySelector("#elara-guide-start").textContent = t.guided;
      gate.querySelector("#elara-guide-skip").textContent = t.skip;
      gate.querySelector("#elara-google-signin").textContent = t.google;
      gate.querySelector("#elara-auth-required").textContent = t.required;
      gate.querySelector("#elara-recovery-summary").textContent = t.recovery;
      gate.querySelector("#elara-recovery-label").textContent = t.recoveryLabel;
      gate.querySelector("#elara-recovery-submit").textContent = t.recoverySubmit;
      guideSteps.innerHTML = t.steps.map(step => '<div>' + step + '</div>').join("");
    }
    select.value = language();
    select.addEventListener("change", () => {
      localStorage.setItem("elara-language", select.value);
      render();
    });
    gate.querySelector("#elara-guide-start").addEventListener("click", () => {
      guideSteps.hidden = false;
      gate.querySelector("#elara-guide-choice").hidden = true;
    });
    gate.querySelector("#elara-guide-skip").addEventListener("click", () => {
      guideSteps.hidden = true;
      gate.querySelector("#elara-guide-choice").hidden = true;
    });
    gate.querySelector("#elara-google-signin").addEventListener("click", () => {
      window.location.assign("/v1/auth/google/start");
    });
    gate.querySelector("#elara-guest-recover-form").addEventListener("submit", async event => {
      event.preventDefault();
      error.textContent = "";
      try {
        await api.recoverGuest(gate.querySelector("#elara-guest-recovery-code").value.trim());
        finishAuth(gate);
      } catch (_) {
        error.textContent = copy[language()].recoveryFailed;
      }
    });
    render();
    return gate;
  }

  async function init() {
    const gate = showGate();
    try {
      await api.authCheck();
      finishAuth(gate);
      return;
    } catch (_) {
      api.setAccessToken(null);
    }

    const status = gate.querySelector("#elara-household-status");
    status.textContent = copy[language()].checking;
    try {
      const household = await api.householdStatus();
      status.textContent = household.admin_configured
        ? copy[language()].adminReady
        : copy[language()].firstAdmin;
    } catch (_) {
      status.textContent = copy[language()].error;
    }
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init, { once: true });
  else init();
})();
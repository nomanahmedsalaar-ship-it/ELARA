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
      signup: "Create household with Google",
      firstAdmin: "No household Admin exists yet. The first verified Google account will become the Admin.",
      adminReady: "The household Admin is already configured. Sign in with your own Google account.",
      guest: "Continue as Guest",
      guestDisabled: "Guest access is disabled by the household Admin.",
      guestFailed: "Guest access could not start. Please try again.",
      checking: "Checking household setup…",
      error: "Could not check household setup. Please retry.",
      recovery: "Recover an existing guest profile",
      recoveryLabel: "Guest recovery code",
      recoverySubmit: "Restore profile",
      recoveryFailed: "Guest recovery failed. Check the code and try again.",
      secure: "Secure sign-in",
      required: "Google sign-in is required. Skipping the guide never skips authentication or security setup.",
      powerLabels: ["Security", "Intelligence", "Voice", "Backup"],
      powerHint: "Hover, focus, or tap a capability to meet that part of ELARA."
    },
    roman: {
      welcome: "ELARA mein khush aamdeed",
      intro: "Aap ka personal AI workspace. ELARA aap ko mehfooz setup step by step karwaye gi.",
      language: "Zabaan",
      guided: "Mujhe step by step guide karein",
      skip: "Mujhe setup aata hai — guide skip karein",
      steps: ["1. Apne Google account se sign in karein.", "2. Pehla verified account household Admin banega.", "3. Admin shared AI provider configure karke connection test karega."],
      google: "Google ke saath continue karein",
      signup: "Google se household banayein",
      firstAdmin: "Abhi household Admin maujood nahi. Pehla verified Google account Admin banega.",
      adminReady: "Household Admin pehle se configure hai. Apne Google account se sign in karein.",
      guest: "Guest ke taur par continue karein",
      guestDisabled: "Guest access household Admin ne band ki hui hai.",
      guestFailed: "Guest session shuru nahi ho saka. Dobara koshish karein.",
      checking: "Household setup check ho raha hai…",
      error: "Household setup check nahi ho saka. Dobara koshish karein.",
      recovery: "Purana guest profile recover karein",
      recoveryLabel: "Guest recovery code",
      recoverySubmit: "Profile restore karein",
      recoveryFailed: "Guest recovery nahi ho saki. Code check karke dobara koshish karein.",
      secure: "Mehfooz sign-in",
      required: "Google sign-in zaroori hai. Guide skip karne se authentication ya security setup skip nahi hota.",
      powerLabels: ["Hifazat", "Zehanat", "Awaaz", "Backup"],
      powerHint: "ELARA ke kisi hissa ko samajhne ke liye hover, focus ya tap karein."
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
    gate.style.cssText = "min-height:100vh;display:grid;place-items:center;background:#000;color:#f2f2f2;font:16px system-ui;padding:24px;box-sizing:border-box";
    gate.innerHTML = '<section style="width:min(520px,100%);padding:clamp(22px,5vw,38px);border:1px solid #292929;border-radius:22px;background:#050505;box-shadow:0 24px 90px #000">' +
      '<div id="elara-smoke-identity" role="img" aria-label="Slowly drifting natural white smoke on a black background" style="position:relative;width:min(100%,360px);height:180px;margin:0 auto 20px;overflow:hidden;background:#000;isolation:isolate"><span class="elara-smoke elara-smoke-one"></span><span class="elara-smoke elara-smoke-two"></span><span class="elara-smoke elara-smoke-three"></span></div>' +
      '<div style="text-align:center;font-size:12px;letter-spacing:5px;color:#79ddeb;margin-bottom:10px">◈ ELARA</div>' +
      '<h1 id="elara-welcome-title" style="text-align:center;font-size:30px;margin:0 0 10px"></h1>' +
      '<p id="elara-welcome-intro" style="text-align:center;color:#b2c3d0;line-height:1.6;margin:0 0 16px"></p>' +
      '<div id="elara-entity-powers" aria-label="Explore ELARA capabilities" style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin:0 0 10px">' +
      '<button type="button" data-entity-power="secure" style="padding:10px;border:1px solid #383838;border-radius:10px;background:#090909;color:#ededed">◈ Security</button>' +
      '<button type="button" data-entity-power="intelligence" style="padding:10px;border:1px solid #345568;border-radius:10px;background:#10212d;color:#d9f8ff">✧ Intelligence</button>' +
      '<button type="button" data-entity-power="voice" style="padding:10px;border:1px solid #345568;border-radius:10px;background:#10212d;color:#d9f8ff">◉ Voice</button>' +
      '<button type="button" data-entity-power="backup" style="padding:10px;border:1px solid #345568;border-radius:10px;background:#10212d;color:#d9f8ff">⌁ Backup</button></div>' +
      '<p id="elara-entity-explanation" role="status" aria-live="polite" style="min-height:42px;text-align:center;color:#bdbdbd;font-size:13px;line-height:1.5;margin:0 0 18px">Hover, focus, or tap a capability to meet that part of ELARA.</p>' +
      '<label for="elara-language" style="display:block;color:#d0d0d0;font-size:13px;margin-bottom:7px" id="elara-language-label"></label>' +
      '<select id="elara-language" style="width:100%;padding:12px;border:1px solid #383838;border-radius:10px;background:#050505;color:#fff;margin-bottom:16px"><option value="en">English</option><option value="roman">Roman Urdu</option></select>' +
      '<div id="elara-guide-choice" style="display:grid;gap:9px">' +
      '<button id="elara-guide-start" type="button" style="padding:13px;border:1px solid #eee;border-radius:10px;background:#f2f2f2;color:#080808;font-weight:750">Guide me step by step</button>' +
      '<button id="elara-guide-skip" type="button" style="padding:13px;border:1px solid #454545;border-radius:10px;background:#050505;color:#f2f2f2;font-weight:650">I know the setup — skip the guide</button></div>' +
      '<div id="elara-guide-steps" hidden style="margin:18px 0;padding:14px;border:1px solid #303030;border-radius:12px;background:#050505;line-height:1.8;color:#d0d0d0"></div>' +
      '<p id="elara-household-status" role="status" style="color:#b7c8d5;line-height:1.55;margin:18px 0 10px"></p>' +
      '<button id="elara-google-signin" type="button" style="width:100%;padding:14px;border:0;border-radius:10px;background:#f2f2f2;color:#080808;font-weight:750;cursor:pointer">Continue with Google</button>' +
      '<button id="elara-google-signup" type="button" hidden style="width:100%;padding:13px;margin-top:9px;border:1px solid #454545;border-radius:10px;background:#050505;color:#f2f2f2;font-weight:650;cursor:pointer">Create household with Google</button>' +
      '<button id="elara-guest-continue" type="button" hidden style="width:100%;padding:13px;margin-top:9px;border:1px solid #454545;border-radius:10px;background:#050505;color:#f2f2f2;font-weight:650;cursor:pointer">Continue as Guest</button>' +
      '<p id="elara-auth-required" style="font-size:12px;color:#a8a8a8;line-height:1.55;margin:12px 0 0"></p>' +
      '<details style="margin-top:18px"><summary id="elara-recovery-summary" style="color:#ddd;cursor:pointer"></summary><form id="elara-guest-recover-form" style="margin-top:12px">' +
      '<label id="elara-recovery-label" for="elara-guest-recovery-code" style="display:block;margin-bottom:7px"></label>' +
      '<input id="elara-guest-recovery-code" autocomplete="off" required minlength="32" maxlength="128" style="box-sizing:border-box;width:100%;padding:12px;border:1px solid #383838;border-radius:8px;background:#050505;color:white">' +
      '<button id="elara-recovery-submit" type="submit" style="width:100%;padding:12px;margin-top:10px;border:0;border-radius:9px;background:#f2f2f2;color:#080808;font-weight:700"></button></form></details>' +
      '<p id="elara-auth-error" role="alert" style="color:#ffaaaa;min-height:22px;margin-bottom:0"></p></section>' +
      '<style>@keyframes elaraSmokeDriftOne{0%,100%{transform:translate3d(-7px,8px,0) scale(.96);opacity:.34}50%{transform:translate3d(10px,-10px,0) scale(1.08);opacity:.62}}@keyframes elaraSmokeDriftTwo{0%,100%{transform:translate3d(8px,5px,0) scale(1.04);opacity:.26}50%{transform:translate3d(-11px,-8px,0) scale(.94);opacity:.52}}@keyframes elaraSmokeDriftThree{0%,100%{transform:translate3d(0,12px,0) scale(.9);opacity:.22}50%{transform:translate3d(4px,-12px,0) scale(1.12);opacity:.45}}.elara-smoke{position:absolute;inset:18% 12%;display:block;border-radius:48% 52% 42% 58%;filter:blur(22px);background:radial-gradient(ellipse at 50% 50%,rgba(255,255,255,.58) 0%,rgba(225,225,225,.28) 28%,rgba(255,255,255,0) 72%);will-change:transform,opacity}.elara-smoke-one{animation:elaraSmokeDriftOne 18s ease-in-out infinite}.elara-smoke-two{inset:28% 20%;filter:blur(28px);animation:elaraSmokeDriftTwo 23s ease-in-out infinite}.elara-smoke-three{inset:10% 30%;filter:blur(32px);animation:elaraSmokeDriftThree 27s ease-in-out infinite}@media(prefers-reduced-motion:reduce){.elara-smoke{animation:none!important;opacity:.35}}@media(prefers-reduced-motion:reduce){#elara-auth-gate *{transition:none!important}}</style>';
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
      gate.querySelector("#elara-google-signup").textContent = t.signup;
      gate.querySelector("#elara-guest-continue").textContent = t.guest;
      gate.querySelector("#elara-auth-required").textContent = t.required;
      gate.querySelector("#elara-recovery-summary").textContent = t.recovery;
      gate.querySelector("#elara-recovery-label").textContent = t.recoveryLabel;
      gate.querySelector("#elara-recovery-submit").textContent = t.recoverySubmit;
      guideSteps.innerHTML = t.steps.map(step => '<div>' + step + '</div>').join("");
      gate.querySelectorAll("[data-entity-power]").forEach((button, index) => {
        const symbols = ["◈ ", "✧ ", "◉ ", "⌁ "];
        button.textContent = symbols[index] + t.powerLabels[index];
      });
      if (selectedPower) gate.querySelector("#elara-entity-explanation").textContent = powerCopy[language()][selectedPower];
      else gate.querySelector("#elara-entity-explanation").textContent = t.powerHint;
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
    const startGoogle = () => window.location.assign("/v1/auth/google/start");
    gate.querySelector("#elara-google-signin").addEventListener("click", startGoogle);
    gate.querySelector("#elara-google-signup").addEventListener("click", startGoogle);
    gate.querySelector("#elara-guest-continue").addEventListener("click", async event => {
      const button = event.currentTarget;
      button.disabled = true;
      error.textContent = "";
      try {
        await api.createGuestIdentity();
        finishAuth(gate);
      } catch (_) {
        error.textContent = copy[language()].guestFailed;
        button.disabled = false;
      }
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
      const guestButton = gate.querySelector("#elara-guest-continue");
      guestButton.hidden = !(household.admin_configured && household.guest_mode_enabled);
      gate.querySelector("#elara-google-signup").hidden = Boolean(household.admin_configured);
      if (household.admin_configured && !household.guest_mode_enabled) {
        status.textContent += " " + copy[language()].guestDisabled;
      }
    } catch (_) {
      status.textContent = copy[language()].error;
    }
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init, { once: true });
  else init();
})();
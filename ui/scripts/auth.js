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
      firstAdmin: "Abhi household Admin maujood nahi. Pehla verified Google account Admin banega.",
      adminReady: "Household Admin pehle se configure hai. Apne Google account se sign in karein.",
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
    gate.style.cssText = "min-height:100vh;display:grid;place-items:center;background:radial-gradient(ellipse at 50% 20%,#173448 0%,#0b0f14 58%);color:#e8edf5;font:16px system-ui;padding:24px;box-sizing:border-box";
    gate.innerHTML = '<section style="width:min(520px,100%);padding:clamp(22px,5vw,38px);border:1px solid #294354;border-radius:22px;background:linear-gradient(145deg,#142330f5,#101720f5);box-shadow:0 24px 90px #0009">' +
      '<canvas id="elara-particle-entity" width="360" height="220" role="img" aria-label="ELARA particle entity, a living constellation of light particles" style="display:block;width:min(100%,360px);height:220px;margin:0 auto 8px;touch-action:pan-y"></canvas><p id="elara-entity-state" role="status" aria-live="polite" style="text-align:center;color:#79ddeb;font-size:11px;letter-spacing:2px;margin:0 0 18px">ELARA • PARTICLE ENTITY</p>' +
      '<div style="text-align:center;font-size:12px;letter-spacing:5px;color:#79ddeb;margin-bottom:10px">◈ ELARA</div>' +
      '<h1 id="elara-welcome-title" style="text-align:center;font-size:30px;margin:0 0 10px"></h1>' +
      '<p id="elara-welcome-intro" style="text-align:center;color:#b2c3d0;line-height:1.6;margin:0 0 16px"></p>' +
      '<div id="elara-entity-powers" aria-label="Explore ELARA capabilities" style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin:0 0 10px">' +
      '<button type="button" data-entity-power="secure" style="padding:10px;border:1px solid #345568;border-radius:10px;background:#10212d;color:#d9f8ff">◈ Security</button>' +
      '<button type="button" data-entity-power="intelligence" style="padding:10px;border:1px solid #345568;border-radius:10px;background:#10212d;color:#d9f8ff">✧ Intelligence</button>' +
      '<button type="button" data-entity-power="voice" style="padding:10px;border:1px solid #345568;border-radius:10px;background:#10212d;color:#d9f8ff">◉ Voice</button>' +
      '<button type="button" data-entity-power="backup" style="padding:10px;border:1px solid #345568;border-radius:10px;background:#10212d;color:#d9f8ff">⌁ Backup</button></div>' +
      '<p id="elara-entity-explanation" role="status" aria-live="polite" style="min-height:42px;text-align:center;color:#9fbacb;font-size:13px;line-height:1.5;margin:0 0 18px">Hover, focus, or tap a capability to meet that part of ELARA.</p>' +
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

    // Lightweight 2D particle entity: no WebGL dependency, with reduced-motion support.
    const canvas = gate.querySelector("#elara-particle-entity");
    const ctx = canvas.getContext("2d");
    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const particles = Array.from({ length: 176 }, (_, i) => ({
      angle: Math.random() * Math.PI * 2,
      orbit: 24 + Math.random() * 72,
      speed: (Math.random() - 0.5) * 0.012,
      size: 0.7 + Math.random() * 1.8,
      phase: Math.random() * Math.PI * 2,
      layer: i % 3
    }));
    let entityFrame = 0;
    let entityPointer = null;
    let selectedPower = null;
    const powerCopy = {
      en: {
        secure: "Security Guardian protects accounts and checks permissions. Sensitive actions must follow approval rules.",
        intelligence: "ELARA connects to your chosen primary AI provider only after the Admin saves it and a real connection test succeeds.",
        voice: "Voice features become available only when their real microphone and speech services are configured and permission is granted.",
        backup: "Google Drive backup is optional. You choose when to connect it and what ELARA data is backed up."
      },
      roman: {
        secure: "Security Guardian accounts aur permissions ki hifazat karta hai. Sensitive actions approval ke baghair nahi chalne chahiye.",
        intelligence: "ELARA aap ke muntakhib primary AI provider se tab connect hogi jab Admin save karke real connection test pass karega.",
        voice: "Voice features tabhi chalenge jab microphone aur speech services waqai configure hon aur permission mile.",
        backup: "Google Drive backup optional hai. Aap khud choose karenge ke kab connect karna hai aur kya backup hoga."
      }
    };
    gate.querySelectorAll("[data-entity-power]").forEach(button => {
      const activate = () => {
        selectedPower = button.dataset.entityPower;
        gate.querySelector("#elara-entity-explanation").textContent = powerCopy[language()][selectedPower];
        gate.querySelector("#elara-entity-state").textContent = "ELARA • " + selectedPower.toUpperCase();
        gate.querySelectorAll("[data-entity-power]").forEach(item => {
          item.style.borderColor = item === button ? "#79e6f1" : "#345568";
          item.setAttribute("aria-pressed", item === button ? "true" : "false");
        });
        if (reducedMotion) drawEntity();
      };
      button.addEventListener("pointerenter", activate);
      button.addEventListener("focus", activate);
      button.addEventListener("click", activate);
    });
    function drawEntity() {
      const w = canvas.width, h = canvas.height;
      ctx.clearRect(0, 0, w, h);
      const cx = w / 2, cy = h / 2 - 2;
      const pulse = reducedMotion ? 0 : Math.sin(entityFrame * 0.025) * 3;
      const powerOffset = selectedPower ? ({ secure: [-32, -10], intelligence: [32, -10], voice: [-32, 12], backup: [32, 12] }[selectedPower]) : [0, 0];
      const px = (entityPointer ? (entityPointer.x - cx) * 0.12 : 0) + powerOffset[0] * (reducedMotion ? 1 : 0.65);
      const py = (entityPointer ? (entityPointer.y - cy) * 0.12 : 0) + powerOffset[1] * (reducedMotion ? 1 : 0.65);
      const points = particles.map(p => {
        if (!reducedMotion) p.angle += p.speed;
        const r = p.orbit + pulse + Math.sin(p.phase + entityFrame * 0.012) * 5;
        return { x: cx + px + Math.cos(p.angle) * r, y: cy + py + Math.sin(p.angle) * r * 0.66, size: p.size, layer: p.layer };
      });
      ctx.globalCompositeOperation = "lighter";
      points.forEach((p, i) => {
        if (i % 3 === 0) {
          const q = points[(i + 17) % points.length];
          const dx = p.x - q.x, dy = p.y - q.y;
          if (dx * dx + dy * dy < 2500) {
            ctx.beginPath(); ctx.moveTo(p.x, p.y); ctx.lineTo(q.x, q.y);
            ctx.strokeStyle = "rgba(88,220,245,0.10)"; ctx.lineWidth = 0.7; ctx.stroke();
          }
        }
        ctx.beginPath(); ctx.arc(p.x, p.y, p.size, 0, Math.PI * 2);
        ctx.fillStyle = p.layer === 0 ? "rgba(195,255,255,.95)" : "rgba(67,205,239,.72)"; ctx.fill();
      });
      const glow = ctx.createRadialGradient(cx, cy, 3, cx, cy, 44);
      glow.addColorStop(0, "rgba(205,255,255,.95)");
      glow.addColorStop(.22, "rgba(65,211,235,.72)");
      glow.addColorStop(1, "rgba(20,93,135,0)");
      ctx.fillStyle = glow; ctx.beginPath(); ctx.arc(cx, cy, 44, 0, Math.PI * 2); ctx.fill();
      ctx.beginPath(); ctx.arc(cx, cy, 13, 0, Math.PI * 2);
      ctx.fillStyle = "#d9ffff"; ctx.shadowColor = "#58eaff"; ctx.shadowBlur = 24; ctx.fill(); ctx.shadowBlur = 0;
      ctx.globalCompositeOperation = "source-over";
      entityFrame += 1;
      if (!reducedMotion) requestAnimationFrame(drawEntity);
    }
    drawEntity();
    canvas.addEventListener("pointermove", event => {
      const rect = canvas.getBoundingClientRect();
      entityPointer = { x: (event.clientX - rect.left) * canvas.width / rect.width, y: (event.clientY - rect.top) * canvas.height / rect.height };
      if (reducedMotion) drawEntity();
    });
    canvas.addEventListener("pointerleave", () => { entityPointer = null; if (reducedMotion) drawEntity(); });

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
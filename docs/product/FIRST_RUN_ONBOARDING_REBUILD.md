# ELARA First-Run Onboarding — Rebuild Specification

## Product promise
A single PowerShell install starts the ELARA server and opens the ELARA app in Chrome. ELARA itself welcomes the user and guides setup. The browser must never land in an unexplained dashboard, auto-create a guest, or expose a guest session before the first administrator is established.

## Required first-run sequence
1. **Launch** — installer starts the local/LAN ELARA server, waits for its health endpoint, then opens Chrome at the ELARA welcome screen. Show a useful error if the server is not ready; do not silently open a broken UI.
2. **Language** — first screen offers English and Roman Urdu. Persist the choice locally and allow changing it later. All onboarding copy, validation, progress and ELARA guidance use the selected language.
3. **Choose guidance** — offer “Guide me step by step” and “I know the setup — skip the guide”. Skipping hides explanations only; it must not skip required authentication, provider readiness or security checks.
4. **Google identity** — sign in with Google using OAuth. No password registration or guest bootstrap may claim the first-admin role. The first successfully verified Google account, created atomically, becomes the sole initial Admin. Later verified Google accounts become non-admin household members and retain isolated personal data.
5. **Admin confirmation** — ELARA clearly explains that this account is the household Admin and shows the next required setup step.
6. **Shared AI provider** — Admin selects a supported primary provider, enters credentials securely, saves encrypted server-side, and runs a real connection test. Do not assume FreeLLMAPI works or select it silently. Ollama is a local fallback, not the default primary provider. Chat remains unavailable until a provider test succeeds.
7. **Household access** — only after Admin identity is established, show the Admin an explicit Guest Mode OFF/ON choice. Default OFF. Explain the difference between a guest profile and a Gmail-linked family member. Never create a guest automatically. A user can start guest mode only after Admin enables it and explicitly chooses “Continue as guest”.
8. **Optional integrations** — offer personal WhatsApp linking and Google Drive backup after core ELARA is usable. These steps can be skipped and completed later. Do not block first chat on optional integrations.
9. **Ready** — show a clear completion state and launch ELARA chat. Keep setup progress visible and allow Admin to revisit settings.

## Visual and interaction direction

- The entire ELARA application, not only onboarding, uses a true AMOLED-black foundation (`#000000`): navigation, dashboard, chat, settings, memory, notifications and security screens.
- Panels remain near-black; typography and controls use restrained white, silver and neutral-grey contrast. Avoid bright colored gradients and decorative neon.
- ELARA's visual identity is slow, natural white smoke on black. It must look like soft, realistic smoke drifting and gently dissolving, never a geometric logo or rigid animated shape.
- Smoke is not a round orb, circle, ring, wave, waveform, particle field, constellation or collection of dots. Do not add particle effects or particle morphing.
- Keep smoke movement very slow, subtle and low-cost. Respect reduced-motion preferences and provide a static smoke appearance when motion is disabled or performance is constrained.
- Smoke is decorative and must never cover, intercept or reduce the contrast of actual controls. All buttons, language selection, guidance and authentication remain accessible by keyboard, touch and screen readers.
- Onboarding remains a first-class ELARA experience with clear progress, contextual instructions and visible actionable controls; the smoke does not replace functional guidance.
- English and Roman Urdu onboarding copy must remain available. Skipping the explanatory guide never skips authentication, Admin setup, provider readiness or security gates.

## ELARA smoke identity

- Use only natural-looking white/silver smoke against pure AMOLED black.
- The smoke drifts slowly, changes density softly, and fades/dissolves naturally. Avoid fast turbulence, sharp edges, hard geometry, symmetrical rings, circular cores and wave-like bands.
- No central orb, no circular bot icon, no waves, no particles, no particle trails, and no particle-based capability transformations.
- Keep the smoke presence consistent across the app without turning it into a button or implying that voice is active.
- Any future voice/listening/speaking status must be communicated with accessible text and real implemented microphone/speech behavior, not fabricated smoke states.
- Respect reduced motion and low-end hardware; no WebGL requirement for this effect.

## Security and acceptance gates
- First-admin assignment is based only on the first verified Google OAuth identity and is concurrency-safe.
- Legacy password registration cannot bootstrap or elevate an Admin.
- Guest mode is disabled by default, Admin-controlled, and never auto-started by page load.
- Guest identity cannot access Gmail member memory, conversations, provider credentials, backups or WhatsApp sessions.
- All private API and WebSocket routes enforce authentication before work/session creation; cookie WebSocket origin validation remains enforced.
- ELARA server and Computer Agent remain LAN-only; no public/remote exposure. Binding to 0.0.0.0 alone is not proof of LAN-only.
- Provider secrets are never returned to browser responses or logs.
- Fresh-install end-to-end tests cover installer launch, language persistence, guide skip, first Google Admin, subsequent member, provider save/test/failure, Guest Mode OFF/ON, explicit guest entry, and isolated account data.
- Cross-platform installability and onboarding tests required on Windows 10, Ubuntu and macOS before release.

## Non-goals for this rebuild
- Do not merge to main, publish a release, create a tag, or delete the existing onboarding implementation until the replacement is implemented and tested.
- Do not require paid services or paid CI runners without explicit approval.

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
- Onboarding is a first-class ELARA experience, not a generic HTML form or detached installer wizard.
- Use ELARA's existing 3D/visual identity as a restrained interactive guide: a central ELARA presence/avatar, animated step transitions, clear progress, contextual prompts, and visible actionable controls.
- 3D must degrade gracefully on low-end hardware or disabled WebGL: the same guided flow remains fully usable as a lightweight 2D experience.
- Do not make controls decorative: every button must work, keyboard and mobile navigation must work, and errors must be understandable.
- The language selector and guide-skip choice must be visible before Google sign-in.

## ELARA particle entity and speaking-orb experience

ELARA's visual identity is a living particle entity, not a static mascot or a collection of unrelated onboarding illustrations.

- **Home form:** a recognizable central orb made from many luminous particles, with a stable ELARA symbol/core so users recognize the same entity through every transformation.
- **Particle field:** abundant but purposeful particles orbit, stream, cluster, disperse and reform around the orb. Motion must remain smooth and restrained; provide reduced-motion and low-performance modes.
- **Hover-to-explain:** hovering or keyboard-focusing a capability, setup step or relevant control sends a small stream of particles from the central entity toward that item. ELARA forms a contextual visual/icon there and explains that capability in the selected language. On touch screens, tapping the item triggers the same explanation; no hover-only information.
- **Transformations:** particles may assemble into meaningful representations of capabilities (for example a shield for security, connected nodes for providers, a chat symbol for conversation, a microphone for voice, or a WhatsApp/backup symbol when those integrations are presented). They then return to the central orb. These are visual explanations, not claims that a feature is configured or available.
- **Guided presence:** during each step, the entity points to the actual control the user needs, gives a short instruction, and reacts to success, validation errors and waiting states. It must never cover or intercept the real controls.
- **Skip path:** skipping the explanatory tour bypasses narration/animations only; all mandatory Google authentication, Admin establishment and provider readiness gates remain enforced.
- **Activation gate:** the final speaking orb is NOT marked active merely because the page loaded or Google login succeeded. Only after the selected primary provider passes its real connection test does the entity gather its particles, settle into its final orb form and show “ELARA Speaking Orb — Activated”. If provider setup/test fails, it stays in a clear setup/error state and offers retry/change provider.
- **Live orb states:** after activation, the same orb is the actual assistant presence: idle, listening, thinking, speaking, reconnecting and error states must be distinguishable through motion/visual feedback and accessible text labels. Voice interaction is enabled only if the corresponding voice capability is implemented and permission is granted; do not fake microphone or speech behavior.
- **Continuity:** the orb remains available in the main ELARA app after onboarding; it is not a one-time splash-screen animation. The same entity can visually transform in later features while preserving its recognizable particle core.
- **Accessibility/performance:** support keyboard focus, touch, screen readers, reduced motion, mobile layouts, and fallback 2D rendering when WebGL is unavailable. Never make hover the only way to discover or operate a feature.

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

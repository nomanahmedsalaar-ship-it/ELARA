# ELARA — Privacy Policy

**Effective Date:** 2026-11-21  
**Version:** 1.0.0  
**Project:** ELARA AI Assistant (Self-Hosted)

---

## 1. Overview

ELARA is **self-hosted software**. All data processing occurs on infrastructure you control. ELARA's authors do not operate a cloud service, do not collect telemetry, and do not have access to your data.

This policy describes what data ELARA processes locally, where it is stored, and your controls over it.

---

## 2. Data Controller

**You (the Operator) are the data controller.** You determine the purposes and means of processing. ELARA is a processor acting solely on your infrastructure under your configuration.

---

## 3. Categories of Personal Data Processed

| Category | Description | Source | Storage Location |
|----------|-------------|--------|------------------|
| **Conversation History** | User messages, AI responses, tool results | User interaction | `data/memories.json` (JSON) |
| **Task Records** | Goal definitions, execution plans, step results, approvals | Automation engine | `data/tasks.db` (SQLite WAL) |
| **Execution Checkpoints** | Intermediate state for task recovery | Task worker | `data/checkpoints.db` (SQLite WAL) |
| **User Accounts** | Email, password hash (PBKDF2-SHA256), role, name | Onboarding / registration | In-memory dict (production: migrate to SQLite) |
| **Authentication Tokens** | JWT access tokens (7-day expiry), API keys | Login / env vars | Memory (tokens); env vars (API keys) |
| **Provider Configuration** | Ollama URL, model names, FreeLLM base URL | Onboarding / env vars | `data/onboarding_state.json` (JSON, 0600) |
| **WhatsApp Session** | Device JID, pairing state, encryption keys | WhatsApp linking | `data/whatsapp/session.db` (SQLite) |
| **Bootstrap State** | Installation progress, recovery count | Bootstrap manager | `data/bootstrap_state.json` (JSON) |
| **Audit Logs** | API requests, approval decisions, tool executions | Audit middleware | `data/audit.log` (JSON Lines, when enabled) |

---

## 4. Data We Do NOT Collect

- **No telemetry** — No usage statistics, error reports, or analytics sent to ELARA authors
- **No crash reporting** — Exceptions stay in your logs
- **No feature usage tracking** — No event streams to external endpoints
- **No account linking** — No OAuth, SSO, or identity federation unless you configure it
- **No conversation content sent to authors** — All LLM calls go directly to providers you configure

---

## 5. Third-Party Data Transfers

When you use ELARA, data leaves your infrastructure **only** for calls you explicitly configure:

| Destination | Data Sent | Purpose | Control |
|-------------|-----------|---------|---------|
| **Gemini API** | Prompt, conversation context, tool schemas | LLM inference | `GEMINI_API_KEY` env var |
| **Ollama** | Prompt, conversation context | Local LLM inference | `ELARA_OLLAMA_URL` (localhost by default) |
| **Magnitude** | Prompt, conversation context | LLM inference | `ELARA_MAGNITUDE_URL` |
| **FreeLLM** | Prompt, conversation context | LLM inference | `ELARA_FREE_LLM_BASE_URL` + API key |
| **DuckDuckGo** | Search queries | Web search | Tool invocation (opt-in) |
| **WhatsApp (Meta)** | Message content, media | Message delivery | WhatsApp worker (opt-in) |
| **edge-tts (Microsoft)** | Text for synthesis | TTS audio | Voice tool (opt-in) |

**You control every integration** via environment variables and feature flags. Disable any provider by not configuring its credentials.

---

## 6. Legal Basis (GDPR Reference)

As the data controller, you determine the legal basis. Typical bases for self-hosted AI assistants:

| Processing Activity | Likely Legal Basis (Art. 6 GDPR) |
|---------------------|----------------------------------|
| Conversation processing | Legitimate interest (Art. 6(1)(f)) — providing the service you requested |
| Task automation | Legitimate interest / Contract performance |
| User authentication | Contract performance (Art. 6(1)(b)) |
| Audit logging | Legitimate interest (security) / Legal obligation |
| WhatsApp messaging | Consent (Art. 6(1)(a)) — explicit opt-in via QR pairing |

**Consent for WhatsApp** is obtained through the onboarding QR flow. You may revoke it anytime by disconnecting in the onboarding UI or deleting `data/whatsapp/session.db`.

---

## 7. Data Subject Rights (Your Users)

If ELARA processes data about individuals other than yourself (e.g., team members, chat contacts), you must honor their rights:

| Right | How to Fulfill in ELARA |
|-------|-------------------------|
| **Access** | Export `data/memories.json`, `data/tasks.db`, user account records |
| **Rectification** | Edit JSON files directly; update user records via `/v1/auth/me` |
| **Erasure** | Delete relevant entries from `memories.json`, `tasks.db`, user store; run onboarding reset |
| **Restriction** | Disable specific tools/providers via config; revoke user tokens |
| **Portability** | Export JSON/SQLite data; standard formats |
| **Objection** | Remove user from system; disable their account |

**No automated decision-making** with legal effects occurs in ELARA. All tool actions require explicit approval gates.

---

## 8. Retention & Deletion

| Data Type | Default Retention | Deletion Method |
|-----------|-------------------|-----------------|
| Conversation memories | Indefinite (until manual delete) | `MemoryStore.delete()` or edit `memories.json` |
| Task records | Indefinite | `TaskStore` — no auto-purge; manual SQL or future admin UI |
| Checkpoints | Until task completes + recovery window | Auto-cleaned on task completion (configurable) |
| User accounts | Indefinite | `/v1/auth` endpoints (future) or edit in-memory store |
| Onboarding state | Until completed + 30 days | Auto-cleared on completion; manual reset via `/onboarding/reset` |
| WhatsApp session | Until disconnect | `/onboarding/whatsapp/disconnect` or delete `session.db` |
| Audit logs | Indefinite (when enabled) | Manual rotation; configure `RotatingFileHandler` (10MB × 5) |
| Bootstrap state | Indefinite | Overwritten on each bootstrap run |

**No automated retention policies are enforced.** You must implement cleanup jobs if required by your data policy.

---

## 9. Children's Data

ELARA does not knowingly process data of children under 13 (or local equivalent age). As the Operator, you are responsible for age verification if your deployment serves minors.

---

## 10. Security of Processing

See `docs/security.md` for the security architecture. Key points:

- **Encryption at rest:** NOT currently implemented (see `SECURITY_RELIABILITY_SPEC.md` C1-C2)
- **Encryption in transit:** HTTPS for external APIs; localhost HTTP for internal services
- **Access control:** JWT + role-based (admin/editor/viewer); X-API-Key for service access
- **Audit logging:** Structured JSON audit trail (when enabled via `AuditWriter`)
- **File permissions:** Onboarding state written 0600; data directory 0700

---

## 11. International Transfers

If your ELARA instance calls external APIs (Gemini, FreeLLM, etc.), data may transfer to the provider's data centers (typically US). You are responsible for:

- Verifying provider's data processing agreements (DPAs)
- Implementing Standard Contractual Clauses (SCCs) if required
- Assessing adequacy decisions for the provider's jurisdiction

---

## 12. Data Processing Agreement (DPA)

If you operate ELARA as a processor for a third-party controller, you must execute a DPA with that controller. ELARA's authors are not party to any DPA.

---

## 13. Breach Notification

ELARA has **no built-in breach detection or notification**. As Operator, you must:

- Monitor audit logs for unauthorized access
- Implement file integrity monitoring on `data/`
- Have an incident response plan for credential compromise
- Notify affected data subjects and authorities per your jurisdiction's timeline (e.g., 72 hours under GDPR Art. 33)

---

## 14. Changes to This Policy

This policy is versioned with ELARA releases. Check `CHANGELOG.md` for changes affecting data handling. Major changes will increment the version number.

---

## 15. Contact

For privacy questions related to your ELARA deployment, consult your internal data protection officer or legal counsel. For questions about ELARA's code behavior, open an issue in the repository.

---

*This policy reflects actual ELARA v0.1.0 behavior: local-only storage (JSON + SQLite WAL), no telemetry, API keys in env vars, optional audit logging, localhost-only binding by default. No data leaves your infrastructure except explicit provider API calls you configure.*
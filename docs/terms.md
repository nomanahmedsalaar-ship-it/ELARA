# ELARA — Terms of Use

**Effective Date:** 2026-11-21  
**Version:** 1.0.0  
**Project:** ELARA AI Assistant (Self-Hosted)

---

## 1. Acceptance of Terms

By installing, configuring, or using ELARA ("the Software"), you ("the Operator") agree to these Terms. ELARA is self-hosted software: you operate it on your own infrastructure, under your own control. These Terms govern your use of the Software and do not create a service relationship with any third party.

---

## 2. License Grant

ELARA is distributed under the **MIT License** (see `LICENSE` in the repository). You may:

- Use, copy, modify, merge, publish, distribute, sublicense, and sell copies of the Software
- Run the Software for personal, commercial, or research purposes
- Integrate ELARA into other applications or services

**Conditions:** You must retain the copyright notice and license text in all copies or substantial portions of the Software.

---

## 3. No Warranty

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE, AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES, OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT, OR OTHERWISE, ARISING FROM, OUT OF, OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

---

## 4. Self-Hosted Responsibility

**You are solely responsible for:**

- The infrastructure on which ELARA runs (hardware, OS, network, containers)
- Configuration of authentication, network exposure, and access controls
- Security of API keys, credentials, and data stored by ELARA
- Compliance with applicable laws in your jurisdiction
- Backups, disaster recovery, and operational continuity

ELARA's authors provide the Software; they do not operate, monitor, or maintain your deployment.

---

## 5. Third-Party Services

ELARA integrates with external AI providers and services. Each integration is governed by that provider's terms:

| Provider | Purpose | External Terms |
|----------|---------|----------------|
| Google Gemini | LLM inference (primary) | [Google AI Terms](https://ai.google.dev/terms) |
| Ollama | Local LLM inference | [Ollama License](https://github.com/ollama/ollama/blob/main/LICENSE) |
| Magnitude | LLM inference | Provider-specific |
| FreeLLM | LLM inference | Provider-specific |
| WhatsApp (via neonize) | Messaging bridge | [WhatsApp Terms](https://www.whatsapp.com/legal/terms-of-service) |
| DuckDuckGo | Web search | [DDG Terms](https://duckduckgo.com/tos) |

**You are responsible for reviewing and complying with each provider's terms.** ELARA does not proxy, cache, or modify provider terms.

---

## 6. Data Processing

ELARA processes data **locally on your infrastructure**. See `docs/privacy.md` and `docs/data-handling.md` for details on what data is collected, stored, and how long it is retained.

**Key points:**
- No telemetry, analytics, or usage data is sent to ELARA's authors
- Conversation history, memories, and task data remain on your disk
- API keys are stored in environment variables (plaintext — see `docs/security.md`)
- WhatsApp session data is stored in a local SQLite database

---

## 7. Prohibited Uses

You may not use ELARA to:

- Violate applicable laws or regulations
- Infringe intellectual property rights
- Generate or facilitate harmful content (violence, illegal acts, exploitation)
- Circumvent security controls of third-party systems
- Operate ELARA as a public-facing service without implementing additional authentication, rate limiting, and audit controls

---

## 8. API Keys & Credentials

You are responsible for:

- Obtaining valid API keys from each provider
- Securing those keys on your system (environment variables, keyring, secret manager)
- Rotating keys per provider policies
- Revoking compromised keys immediately

ELARA does not manage, rotate, or escrow your credentials.

---

## 9. Modifications & Distribution

If you modify ELARA and distribute it (including as a hosted service), you must:

- Retain the original copyright and license notices
- Clearly indicate changes made
- Not imply endorsement by the original authors
- Provide source code or a written offer for source code per MIT License requirements

---

## 10. Limitation of Liability

TO THE MAXIMUM EXTENT PERMITTED BY LAW, IN NO EVENT SHALL THE AUTHORS BE LIABLE FOR ANY INDIRECT, INCIDENTAL, SPECIAL, CONSEQUENTIAL, OR PUNITIVE DAMAGES, INCLUDING LOSS OF DATA, PROFITS, GOODWILL, OR SYSTEM AVAILABILITY, ARISING FROM USE OR INABILITY TO USE THE SOFTWARE.

---

## 11. Governing Law

These Terms are governed by the laws of the jurisdiction where you operate ELARA. Disputes arising from these Terms shall be resolved in the courts of that jurisdiction.

---

## 12. Changes to Terms

These Terms may be updated in future releases. Continued use of updated versions constitutes acceptance. Check the repository `CHANGELOG.md` for version-specific changes.

---

## 13. Contact

For questions about these Terms, open an issue in the ELARA repository or contact the maintainers via the project's official channels.

---

*This document reflects ELARA's actual architecture as of v0.1.0: self-hosted, no external telemetry, local data stores (JSON + SQLite), API keys in env vars, localhost-only binding by default.*
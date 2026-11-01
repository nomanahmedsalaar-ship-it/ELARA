# ELARA Dependency Audit

**Version:** 1.0.0  
**Date:** 2026-10-30  
**Source materials:**
- `pyproject.toml` — Python dependencies
- `src/elara/` — 158 source files, 22 modules
- `hermes_tool_inventory.md` — 83 Hermes tools with external deps
- `config/settings.py` — Environment variables

---

## 1. Python Dependencies (pyproject.toml)

### 1.1 Build System

```toml
[build-system]
requires = ["setuptools>=75"]
build-backend = "setuptools.build_meta"
```

### 1.2 Runtime Dependencies

| Package | Version | Used By | Purpose |
|---------|---------|---------|---------|
| fastapi | >=0.141, <1 | `api/` | Web API server, WebSocket, REST endpoints |
| pydantic | >=2.13, <3 | `core/`, `execution/`, `tools/`, `memory/`, `agents/` | Data validation, models |
| google-genai | >=1, <2 | `providers/gemini.py` | Google Gemini API client |
| uvicorn | >=0.35, <1 | `api/server.py`, `pc_server.py` | ASGI server for FastAPI |

### 1.3 Missing Dependencies (used in source but not in pyproject.toml)

| Package | Used In | Purpose |
|---------|---------|---------|
| `sqlite3` | `tasks/`, `memory/`, `bootstrap/` | SQLite is stdlib — no pip dependency needed |
| `subprocess` | `tools/terminal.py`, `tools/web_search.py` | Shell execution, curl fallback — stdlib |
| `urllib` | `tools/web_search.py`, `tools/web_extract.py` | HTTP requests — stdlib |
| `threading` | `tools/approval_manager.py`, `tasks/worker.py` | Concurrency — stdlib |
| `json` | Throughout | Serialization — stdlib |

### 1.4 Dependencies Needed for Future Phases

| Package | Phase | Purpose |
|---------|-------|---------|
| `keyring` | Phase 2 (C1) | OS credential store integration |
| `cryptography` | Phase 2 (C2) | Fernet encryption for config |
| `psutil` | Phase 3 (M1) | CPU/memory monitoring |
| `slowapi` | Phase 3 (M3) | Rate limiting |
| `tenacity` | Phase 3 (M4) | Circuit breaker / retry |
| `restrictedpython` | Phase 2 (S3) | Python code execution sandbox |
| `wasmtime` | Phase 2 (S3) | WASM sandbox for untrusted code |
| `playwright` | Phase 4 | Browser automation |
| `edge-tts` | Phase 5 | Text-to-speech |
| `openai` | Phase 5 | Vision/image generation API |
| `anthropic` | Phase 5 | Vision API |
| `pypdf` | Phase 5 | PDF processing for vision |
| `pywin32` | Phase 8 | Windows service wrapper |
| `click` or `typer` | Phase 8 | CLI framework |

---

## 2. Environment Variables

### 2.1 Current ELARA Environment Variables

| Variable | File | Used By | Required | Default |
|----------|------|---------|----------|---------|
| `GEMINI_API_KEY` | `config/settings.py` | `providers/gemini.py` | No (provider optional) | None |
| `ELARA_OLLAMA_URL` | `config/settings.py` | `providers/ollama.py` | No | `http://127.0.0.1:11434` |
| `ELARA_MAGNITUDE_URL` | `config/settings.py` | `providers/magnitude.py` | No | `http://127.0.0.1:11435` |
| `ELARA_FREE_LLM_API_KEY` | `config/settings.py` | `providers/freellm.py` | No | None |
| `ELARA_DEFAULT_PROVIDER` | `config/settings.py` | `providers/router.py` | No | First available |
| `ELARA_ENVIRONMENT` | `config/settings.py` | `config/settings.py` | No | `development` |
| `ELARA_MEMORY_PATH` | `config/settings.py` | `memory/memory.py` | No | `data/memories.json` |

### 2.2 Hermes Tool Environment Variables (not yet in ELARA)

| Variable | Tools Affected | Phase |
|----------|---------------|-------|
| `EXA_API_KEY` | web_search | Phase 1 |
| `PARALLEL_API_KEY` | web_search | Phase 1 |
| `TAVILY_API_KEY` | web_search | Phase 1 |
| `PERPLEXITY_API_KEY` | web_search | Phase 1 |
| `KEENABLE_API_KEY` | web_search | Phase 7 |
| `FIRECRAWL_API_KEY` | web_search, web_extract | Phase 7 |
| `DISCORD_BOT_TOKEN` | discord, discord_admin | Phase 7 |
| `XAI_API_KEY` | x_search | Phase 7 |
| OpenAI/Anthropic API keys | vision_analyze, image_generate | Phase 5 |

---

## 3. External Services

### 3.1 Currently Required Services

| Service | Port | Used By | Startup |
|---------|------|---------|---------|
| Ollama | 11434 | `providers/ollama.py`, `tools/ollama_decision.py` | Manual (user-installed) |
| Magnitude | 11435 | `providers/magnitude.py` | Manual (user-installed) |
| Gemini API | HTTPS | `providers/gemini.py` | External cloud service |
| FreeLLM API | HTTPS | `providers/freellm.py` | External cloud service |

### 3.2 Future Required Services

| Service | Used By | Phase |
|---------|---------|-------|
| Docker | DockerBackend | Phase 1 |
| Lightpanda/Camofox | BrowserEngine | Phase 4 |
| Edge TTS / ElevenLabs | VoiceEngine | Phase 5 |
| Windows Credential Manager | ConnectionManager | Phase 2 |
| YouTube API | bio/youtube.py | Phase 7 |

---

## 4. Binary / System Dependencies

### 4.1 Current Requirements

| Dependency | Platform | Used By | How Obtained |
|-----------|----------|---------|-------------|
| Python 3.14 | All | Everything | pyproject.toml: `requires-python = ">=3.14,<3.15"` |
| bash (MSYS/git-bash) | Windows | `tools/terminal.py` | git-for-windows ships MSYS bash |
| PowerShell 5.1+ | Windows | `tools/terminal_backend.py` (PowerShellBackend) | Pre-installed |

### 4.2 Future Requirements

| Dependency | Platform | Used By | Phase |
|-----------|----------|---------|-------|
| Docker Desktop | Windows/Linux/macOS | DockerBackend | Phase 1 |
| SSH client | Linux/macOS | SSHBackend | Phase 1 |
| Playwright browsers | All | BrowserEngine | Phase 4 |
| Lightpanda binary | All | BrowserEngine | Phase 4 |
| cua-driver | Windows/macOS/Linux | computer_use | Phase 7 |
| ffmpeg | All | Video tools | Phase 7 |

---

## 5. OS Requirements

### 5.1 Current

| OS | Version | Notes |
|-----|---------|-------|
| Windows | 10+ | PowerShell 5.1+ required for terminal; git-bash for POSIX tools |
| Linux | Any modern distro | bash required |
| macOS | 10.15+ | bash required |

### 5.2 Target (Installer)

From `INSTALLER_ARCHITECTURE_SPEC.md`:

| OS | Minimum | Notes |
|-----|---------|-------|
| Windows | 10 (1809+) / Server 2019 | PowerShell 5.1+, 2GB disk (Basic) / 4GB (Full) |
| Linux | Ubuntu 20.04+, Fedora 35+, Arch, Debian 11+ | python3-venv, libsqlite3 |
| macOS | 12.0 (Monterey) | Homebrew python@3.14 |

---

## 6. Tools Blocked by Missing Dependencies

### 6.1 Cannot Run Without API Keys

| Tool | Required Key | Fallback |
|------|-------------|----------|
| web_search | At least one of: EXA, Parallel, Tavily, Perplexity | DuckDuckGo Instant Answer (free, no key) — current implementation |
| web_extract | Firecrawl (optional) | urllib fallback — current implementation |
| x_search | XAI_API_KEY | No fallback |
| discord | DISCORD_BOT_TOKEN | No fallback |
| feishu_* | Feishu credentials | No fallback |
| yb_* | Yuanbao credentials | No fallback |
| image_generate | OpenAI/Replicate key | No fallback |
| video_generate | Provider key | No fallback |

### 6.2 Cannot Run Without Binaries

| Tool | Required Binary | Status |
|------|----------------|--------|
| terminal | bash (MSYS on Windows) | ✅ Available |
| process_manage | — | ❌ Not implemented |
| browser_* (all 16) | Lightpanda or Playwright | ❌ Binary not configured |
| computer_use | cua-driver | ❌ Binary not installed |
| execute_code | Python 3.14+ | ✅ Available |

### 6.3 Cannot Run Without Services

| Tool | Required Service | Status |
|------|-----------------|--------|
| web_search | DDG API or configured search provider | ✅ DDG works without key |
| Gemini provider | Internet + API key | ⚠️ Key required |
| Ollama provider | Ollama on :11434 | ⚠️ Service optional |
| Magnitude provider | Magnitude on :11435 | ⚠️ Service optional |

---

## 7. Dependency Matrix by Tool

| Tool | Python Deps | External Deps | API Keys | Binaries | Services |
|------|------------|--------------|----------|----------|----------|
| CalculatorTool | pydantic | None | None | None | None |
| TerminalTool | subprocess | bash | None | bash | None |
| FileReadTool | pathlib | None | None | None | None |
| FileEditTool | pathlib | None | None | None | None |
| FileListTool | pathlib | None | None | None | None |
| FileSearchTool | pathlib, re | None | None | None | None |
| FileInfoTool | pathlib | None | None | None | None |
| FileDeleteTool | pathlib | None | None | None | None |
| FileMoveTool | pathlib | None | None | None | None |
| FileWriteTool | pathlib | None | None | None | None |
| PatchTool | pathlib | None | None | None | None |
| WebSearchTool | urllib, json | DDG API | Optional (EXA/Tavily) | curl (fallback) | None |
| WebExtractTool | urllib, json | HTTP | Optional (Firecrawl) | curl (fallback) | None |
| BrowserNavigateTool | — | Chromium | None | Lightpanda/Playwright | — |
| BrowserClickTool | — | Chromium | None | Lightpanda/Playwright | — |
| BrowserTypeTool | — | Chromium | None | Lightpanda/Playwright | — |
| BrowserScreenshotTool | — | Chromium | None | Lightpanda/Playwright | — |
| BrowserExtractTool | — | Chromium | None | Lightpanda/Playwright | — |

---

*Source: pyproject.toml, config/settings.py, src/elara/ source audit, hermes_tool_inventory.md, INSTALLER_ARCHITECTURE_SPEC.md*

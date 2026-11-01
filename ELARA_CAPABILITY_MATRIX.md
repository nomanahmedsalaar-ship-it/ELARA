# ELARA Capability Matrix

**Version:** 1.0.0  
**Date:** 2026-10-30  
**Source:** `hermes_tool_inventory.md` (83 Hermes tools), `src/elara/` source audit

---

## 1. Hermes Tools vs ELARA Status

All 83 registered Hermes tools mapped to ELARA current state.

### 1.1 File System Tools (4)

| # | Hermes Tool | Toolset | ELARA Tool | ELARA Status | Gap |
|---|------------|---------|------------|-------------|-----|
| 1 | read_file | file | FileReadTool | ✅ Implemented + registered | None |
| 2 | write_file | file | FileWriteTool | ⚠️ Implemented, NOT registered | Add to `_create_default_tool_registry()` |
| 3 | patch | file | PatchTool | ✅ Implemented + registered | None |
| 4 | search_files | file | FileSearchTool | ✅ Implemented + registered | None |

### 1.2 Web Research Tools (2)

| # | Hermes Tool | Toolset | ELARA Tool | ELARA Status | Gap |
|---|------------|---------|------------|-------------|-----|
| 5 | web_search | web | WebSearchTool | ⚠️ Implemented, NOT registered; `_DG_API` typo at line 64 | Fix typo + register |
| 6 | web_extract | web | WebExtractTool | ⚠️ Implemented, NOT registered | Add to registry |

### 1.3 Terminal Tools (2)

| # | Hermes Tool | Toolset | ELARA Tool | ELARA Status | Gap |
|---|------------|---------|------------|-------------|-----|
| 7 | terminal | terminal | TerminalTool | ✅ Implemented + registered | DockerBackend/SSHBackend are stubs; TerminalPolicy not exported |
| 8 | process_manage | terminal | — | ❌ Not implemented | Background process management |

### 1.4 Browser Tools (16)

| # | Hermes Tool | Toolset | ELARA Tool | ELARA Status | Gap |
|---|------------|---------|------------|-------------|-----|
| 9 | browser_navigate | browser | BrowserNavigateTool | ⚠️ Implemented, NOT registered | Register |
| 10 | browser_snapshot | browser | BrowserScreenshotTool | ⚠️ Implemented, NOT registered | Register |
| 11 | browser_click | browser | BrowserClickTool | ⚠️ Implemented, NOT registered | Register |
| 12 | browser_type | browser | BrowserTypeTool | ⚠️ Implemented, NOT registered | Register |
| 13 | browser_scroll | browser | — | ❌ Not implemented | Missing |
| 14 | browser_back | browser | — | ❌ Not implemented | Missing |
| 15 | browser_press | browser | — | ❌ Not implemented | Missing |
| 16 | browser_get_images | browser | — | ❌ Not implemented | Missing |
| 17 | browser_vision | browser | — | ❌ Not implemented | Missing |
| 18 | browser_console | browser | — | ❌ Not implemented | Missing |
| 19 | browser_cdp | browser-cdp | — | ❌ Not implemented | CDP integration |
| 20 | browser_dialog | browser-cdp | — | ❌ Not implemented | CDP integration |
| 21 | browser_vault | browser | — | ❌ Not implemented | Credential vault for browser |
| 22 | browser_exec | browser-use | — | ❌ Not implemented | Python code in browser |
| 23 | BrowserExtractTool | browser | — | ⚠️ Implemented, NOT registered | Register |

### 1.5 Vision/Media Tools (4)

| # | Hermes Tool | Toolset | ELARA Tool | ELARA Status | Gap |
|---|------------|---------|------------|-------------|-----|
| 24 | vision_analyze | vision | — | ❌ Not implemented | Image/video understanding |
| 25 | image_generate | image_gen | — | ❌ Not implemented | Image generation |
| 26 | video_analyze | video | — | ❌ Not implemented | Video analysis |
| 27 | video_generate | video_gen | — | ❌ Not implemented | Video generation |

### 1.6 Skills Tools (3)

| # | Hermes Tool | Toolset | ELARA Tool | ELARA Status | Gap |
|---|------------|---------|------------|-------------|-----|
| 28 | skills_list | skills | — | ❌ Not implemented | SkillEngine not started |
| 29 | skill_view | skills | — | ❌ Not implemented | SkillEngine not started |
| 30 | skill_manage | skills | — | ❌ Not implemented | SkillEngine not started |

### 1.7 Memory/Session Tools (2)

| # | Hermes Tool | Toolset | ELARA Tool | ELARA Status | Gap |
|---|------------|---------|------------|-------------|-----|
| 31 | memory | memory | MemoryWriter | ✅ Implemented (internal) | Not exposed as tool |
| 32 | session_search | session_search | — | ❌ Not implemented | No conversation persistence |

### 1.8 Planning Tools (2)

| # | Hermes Tool | Toolset | ELARA Tool | ELARA Status | Gap |
|---|------------|---------|------------|-------------|-----|
| 33 | todo_list | todo | — | ❌ Not implemented | Task list management |
| 34 | cronjob_manage | cronjob | — | ❌ Not implemented | Scheduled task management |

### 1.9 Delegation/Code Tools (2)

| # | Hermes Tool | Toolset | ELARA Tool | ELARA Status | Gap |
|---|------------|---------|------------|-------------|-----|
| 35 | execute_code | code_execution | — | ❌ Not implemented | Python execution sandbox |
| 36 | delegate_task | delegation | — | ❌ Not implemented | Subagent spawning |

### 1.10 Kanban Tools (14)

| # | Hermes Tool | Toolset | ELARA Tool | ELARA Status |
|---|------------|---------|------------|-------------|
| 37 | kanban_show | kanban | — | ❌ Not implemented |
| 38 | kanban_list | kanban | — | ❌ Not implemented |
| 39 | kanban_complete | kanban | — | ❌ Not implemented |
| 40 | kanban_block | kanban | — | ❌ Not implemented |
| 41 | kanban_request_review | kanban | — | ❌ Not implemented |
| 42 | kanban_request_changes | kanban | — | ❌ Not implemented |
| 43 | kanban_heartbeat | kanban | — | ❌ Not implemented |
| 44 | kanban_comment | kanban | — | ❌ Not implemented |
| 45 | kanban_create | kanban | — | ❌ Not implemented |
| 46 | kanban_link | kanban | — | ❌ Not implemented |
| 47 | kanban_unblock | kanban | — | ❌ Not implemented |
| 48 | kanban_attach | kanban | — | ❌ Not implemented |
| 49 | kanban_attach_url | kanban | — | ❌ Not implemented |
| 50 | kanban_attachments | kanban | — | ❌ Not implemented |

### 1.11 Computer Control (1)

| # | Hermes Tool | Toolset | ELARA Tool | ELARA Status | Gap |
|---|------------|---------|------------|-------------|-----|
| 51 | computer_use | computer_use | — | ❌ Not implemented | Desktop control |

### 1.12 Connections (1)

| # | Hermes Tool | Toolset | ELARA Tool | ELARA Status | Gap |
|---|------------|---------|------------|-------------|-----|
| 52 | manage_connections | connections | — | ❌ Not implemented | Provider auth management |

### 1.13 Clarify (1)

| # | Hermes Tool | Toolset | ELARA Tool | ELARA Status | Gap |
|---|------------|---------|------------|-------------|-----|
| 53 | clarify | clarify | — | ❌ Not implemented | Clarifying questions |

### 1.14 Text-to-Speech (1)

| # | Hermes Tool | Toolset | ELARA Tool | ELARA Status | Gap |
|---|------------|---------|------------|-------------|-----|
| 54 | text_to_speech | tts | — | ❌ Not implemented | Voice synthesis |

### 1.15 File Management (additional 7)

| # | Hermes Equivalent | ELARA Tool | ELARA Status |
|---|-------------------|------------|-------------|
| 55 | file edit (patch) | FileEditTool | ✅ Implemented + registered |
| 56 | file list | FileListTool | ✅ Implemented + registered |
| 57 | file info | FileInfoTool | ✅ Implemented + registered |
| 58 | file delete | FileDeleteTool | ✅ Implemented + registered |
| 59 | file move | FileMoveTool | ✅ Implemented + registered |
| 60 | calculator | CalculatorTool | ✅ Implemented + registered |
| 61 | web extract | BrowserExtractTool | ⚠️ Implemented, NOT registered |

### 1.16 Non-Core Registered Tools (32) — None implemented in ELARA

| # | Hermes Tool | Toolset | ELARA Status | Dependency |
|---|------------|---------|-------------|------------|
| 62 | annotate_preview | desktop_ui | ❌ Not implemented | Desktop UI |
| 63 | close_terminal | desktop_ui | ❌ Not implemented | Desktop UI |
| 64 | desktop_preview | desktop_ui | ❌ Not implemented | Desktop UI |
| 65 | desktop_project | project | ❌ Not implemented | Project mgmt |
| 66 | discord | discord | ❌ Not implemented | DISCORD_BOT_TOKEN |
| 67 | discord_admin | discord_admin | ❌ Not implemented | DISCORD_BOT_TOKEN |
| 68 | drive_preview | desktop_ui | ❌ Not implemented | Desktop UI |
| 69 | feishu_doc_read | feishu_doc | ❌ Not implemented | Feishu API |
| 70 | feishu_drive_add_comment | feishu_drive | ❌ Not implemented | Feishu API |
| 71 | feishu_drive_list_comment_replies | feishu_drive | ❌ Not implemented | Feishu API |
| 72 | feishu_drive_list_comments | feishu_drive | ❌ Not implemented | Feishu API |
| 73 | feishu_drive_reply_comment | feishu_drive | ❌ Not implemented | Feishu API |
| 74 | focus_pane | desktop_ui | ❌ Not implemented | Desktop UI |
| 75 | gui_tour | desktop_ui | ❌ Not implemented | Desktop UI |
| 76 | kanban_schedule | kanban | ❌ Not implemented | Kanban system |
| 77 | manage_catalog | catalog | ❌ Not implemented | Plugin catalog |
| 78 | react_to_message | desktop_ui | ❌ Not implemented | Desktop UI |
| 79 | read_terminal | desktop_ui | ❌ Not implemented | Desktop UI |
| 80 | read_window_below | desktop_ui | ❌ Not implemented | Desktop UI |
| 81 | set_theme | desktop_ui | ❌ Not implemented | Desktop UI |
| 82 | setup_beat | onboarding | ❌ Not implemented | Onboarding |
| 83 | show_tip | desktop_ui | ❌ Not implemented | Desktop UI |
| 84 | video_analyze | video | ❌ Not implemented | Video provider |
| 85 | video_generate | video_gen | ❌ Not implemented | Video provider |
| 86 | x_search | x_search | ❌ Not implemented | XAI_API_KEY |
| 87 | xai_video_edit | video_gen | ❌ Not implemented | xAI API |
| 88 | xai_video_extend | video_gen | ❌ Not implemented | xAI API |
| 89 | yb_query_group_info | hermes-yuanbao | ❌ Not implemented | Yuanbao API |
| 90 | yb_query_group_members | hermes-yuanbao | ❌ Not implemented | Yuanbao API |
| 91 | yb_search_sticker | hermes-yuanbao | ❌ Not implemented | Yuanbao API |
| 92 | yb_send_dm | hermes-yuanbao | ❌ Not implemented | Yuanbao API |
| 93 | yb_send_sticker | hermes-yuanbao | ❌ Not implemented | Yuanbao API |

### 1.17 Summary

| Status | Count | Percentage |
|--------|-------|-----------|
| ✅ Implemented + registered | 10 | 12% |
| ⚠️ Implemented, not registered | 6 | 7% |
| ❌ Not implemented | 67 | 81% |
| **Total Hermes tools** | **83** | — |

---

## 2. Beyond Hermes — 11 Capabilities Not in Hermes

Capabilities ELARA needs beyond the Hermes tool set:

| # | Capability | Description | Status | Effort |
|---|-----------|-------------|--------|--------|
| 1 | **Tool Safety Policy Engine** | Three-tier categorization (READ_ONLY, CONTROLLED_WRITE, RESTRICTED) with automatic approval routing | ⚠️ Partial (`tools/safety_policy.py` exists) | 4h |
| 2 | **Deterministic Approval Policy** | Token-based approval matching: only explicit tokens accepted, conditional markers veto | ⚠️ Partial (`tools/approval_policy.py` exists) | 2h |
| 3 | **Execution Checkpointing** | SQLite-backed checkpoints before each step with WAL mode for crash recovery | ✅ Implemented (`tasks/checkpoint.py`) | Done |
| 4 | **Atomic Task State Machine** | `BEGIN IMMEDIATE` for concurrent-safe task claiming | ✅ Implemented (`tasks/repository.py`) | Done |
| 5 | **Provider Router with Fallback** | Per-task-type provider assignment and fallback chains | ✅ Implemented (`providers/router.py`) | Done |
| 6 | **Memory Intent Detection** | Auto-detect save/recall/query intents from user messages | ✅ Implemented (`memory/intent.py`) | Done |
| 7 | **Multi-Layer Memory** | Working, episodic, semantic memory layers | ✅ Implemented (`memory/`) | Done |
| 8 | **Agent Signal Bus** | Pub/sub event system for inter-agent communication | ✅ Implemented (`agents/signal_bus.py`) | Done |
| 9 | **Structured Execution Planning** | Brain-driven execution plans with validation and replanning | ✅ Implemented (`execution/`) | Done |
| 10 | **Bio-Cell Colony** | Parallel self-organizing agent abstraction | ⚠️ Implemented but planned retirement | N/A |
| 11 | **One-Command Installer** | Cross-platform install/update/repair/rollback/uninstall | ❌ Not implemented (spec exists) | 40h |

---

## 3. External Dependencies per Tool Category

| Category | External Dependency | Tools Affected |
|----------|-------------------|----------------|
| Web research | API keys (EXA, Parallel, Tavily, Perplexity, etc.) | web_search, web_extract |
| Browser | Lightpanda binary / Playwright / Camofox | browser_* (all 16) |
| Vision | Provider API keys (OpenAI, Anthropic) | vision_analyze |
| Image/Video gen | Provider API keys | image_generate, video_generate, xai_* |
| Terminal | MSYS/bash on Windows | terminal, process_manage |
| Computer use | cua-driver binary | computer_use |
| Execute code | Python 3.14+ venv | execute_code |
| Discord | DISCORD_BOT_TOKEN | discord, discord_admin |
| Feishu/Lark | Feishu credentials | feishu_* (5 tools) |
| Yuanbao | Yuanbao platform credentials | yb_* (5 tools) |
| xAI | XAI_API_KEY | x_search |
| TTS | Edge TTS or API keys | text_to_speech |
| Session/Memory/Cron | SQLite | session_search, memory, cronjob_manage |
| Kanban | SQLite | kanban_* (14 tools) |
| Delegation | Subagent spawn | delegate_task |
| Skills | Local filesystem / Git | skills_* |

---

*Source: hermes_tool_inventory.md, src/elara/ audit, SECURITY_RELIABILITY_SPEC.md*

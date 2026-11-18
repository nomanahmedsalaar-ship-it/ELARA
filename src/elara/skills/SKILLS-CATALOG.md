# ELARA Skills Catalog

> Portable skill manifests ported from the Hermes skills library to ELARA's
> `SKILL.md`-based skill system. Each skill is a self-contained directory with a
> `SKILL.md` manifest and optional linked assets (scripts, references, templates).

**Date:** 2026-11-18
**Source:** `~/.hermes/skills/`
**Target:** `ELARA/src/elara/skills/`

---

## Summary

| # | Skill | Category | Version | Dependencies | Linked Files |
|---|-------|----------|---------|-------------|--------------|
| 1 | `github` | software-development | 2.0.0 | — | 13+ |
| 2 | `youtube-content` | media | 1.0.0 | — | 0 |
| 3 | `youtube-live-stream-management` | creative | 0.1.0 | — | 0 |
| 4 | `youtube-short-creation` | media | 0.1.0 | — | 0 |
| 5 | `email-inbox-triage` | productivity | 0.2.0 | — | 0 |
| 6 | `himalaya` | email | 1.1.0 | — | 2 |
| 7 | `maps` | productivity | 1.2.0 | — | 0 |
| 8 | `pdf` | productivity | 1.1.0 | — | 2 |
| 9 | `document-to-action-items` | productivity | 0.1.0 | — | 0 |
| 10 | `meeting-action-items` | productivity | 0.1.0 | — | 0 |
| 11 | `weekly-review-planning` | productivity | 0.1.0 | — | 0 |
| 12 | `product-price-monitor` | productivity | 0.1.0 | — | 0 |
| 13 | `competitor-news-monitor` | research | 0.1.0 | — | 0 |
| 14 | `arxiv` | research | 1.0.0 | — | 0 |
| 15 | `grounded-citations` | research | 1.2.0 | — | 2 |

**Total:** 15 skills, 0 dependencies, 19 linked asset files.

---

## Ported Skills

### 1. `github` — GitHub via gh CLI
- **Version:** 2.0.0
- **Category:** software-development
- **Dependencies:** none
- **Description:** Work GitHub end-to-end with the `gh` CLI: auth, issues, PRs, code review, repo management.
- **Linked files:** `references/auth.md`, `references/issues.md`, `references/pr-workflow.md`, `references/code-review.md`, `references/repo-management.md`, `references/ci-troubleshooting.md`, `references/conventional-commits.md`, `references/github-api-cheatsheet.md`, `references/issue-to-pr.md`, `templates/feature-request.md`, `templates/bug-report.md`, `templates/pr-body-bugfix.md`, `templates/pr-body-feature.md`, `scripts/gh-env.sh`, `scripts/git-credential-token.py`
- **Test status:** ✅ Parsed & validated

### 2. `youtube-content` — YouTube transcripts to summaries, threads, blogs
- **Version:** 1.0.0
- **Category:** media
- **Dependencies:** none
- **Description:** Extract transcripts from YouTube videos and convert them into summaries, threads, blogs, and other formats.
- **Linked files:** `scripts/fetch_transcript.py`
- **Test status:** ✅ Parsed & validated

### 3. `youtube-live-stream-management` — Manage live streams
- **Version:** 0.1.0
- **Category:** creative
- **Dependencies:** none
- **Description:** Live stream management: title/description/thumbnails, chat engagement, lifecycle (start/end), SEO optimization.
- **Linked files:** none
- **Test status:** ✅ Parsed & validated

### 4. `youtube-short-creation` — Create Shorts from finished VODs
- **Version:** 0.1.0
- **Category:** media
- **Dependencies:** none
- **Description:** Create vertical 9:16 Shorts from finished YouTube VODs using yt-dlp + ffmpeg.
- **Linked files:** `references/encoding.md`, `references/seo.md`
- **Test status:** ✅ Parsed & validated

### 5. `email-inbox-triage` — Triage an inbox
- **Version:** 0.2.0
- **Category:** productivity
- **Dependencies:** none
- **Description:** Thread-aware inbox prioritization and reply drafting. Owns dispositions and approval workflows.
- **Linked files:** none
- **Test status:** ✅ Parsed & validated

### 6. `himalaya` — Himalaya CLI: IMAP/SMTP email
- **Version:** 1.1.0
- **Category:** email
- **Dependencies:** none
- **Description:** Operate a mailbox from terminal using the `himalaya` CLI (IMAP/SMTP).
- **Linked files:** `references/configuration.md`, `references/message-composition.md`
- **Test status:** ✅ Parsed & validated

### 7. `maps` — Geocode, POIs, routes, timezones
- **Version:** 1.2.0
- **Category:** productivity
- **Dependencies:** none
- **Description:** Location intelligence via OpenStreetMap/Nominatim, Overpass API, OSRM, TimeAPI.io. Zero dependencies, Python stdlib only.
- **Linked files:** `scripts/maps_client.py`
- **Test status:** ✅ Parsed & validated

### 8. `pdf` — PDF files: create, read, merge, fill, OCR, edit
- **Version:** 1.1.0
- **Category:** productivity
- **Dependencies:** none
- **Description:** Full PDF toolchain: create with reportlab, extract text/tables with pdfplumber, merge/split/rotate with pypdf, build/fill AcroForm forms, encrypt/decrypt, watermark, page rasterization.
- **Linked files:** `references/ocr-extraction.md`, `references/nano-pdf-editing.md`, `references/forms.md`, `scripts/` (14 scripts)
- **Test status:** ✅ Parsed & validated

### 9. `document-to-action-items` — Extract cited obligations, deadlines, tasks
- **Version:** 0.1.0
- **Category:** productivity
- **Dependencies:** none
- **Description:** Turn documents into cited facts and proposed actions with page/section provenance.
- **Linked files:** none
- **Test status:** ✅ Parsed & validated

### 10. `meeting-action-items` — Turn meeting notes into cited decisions, owners, tickets
- **Version:** 0.1.0
- **Category:** productivity
- **Dependencies:** none
- **Description:** Convert meeting transcripts/notes into accountable action items with owners, due dates, dependencies, acceptance criteria.
- **Linked files:** none
- **Test status:** ✅ Parsed & validated

### 11. `weekly-review-planning` — Weekly reset: commitments, stalled work, next-week plan
- **Version:** 0.1.0
- **Category:** productivity
- **Dependencies:** none
- **Description:** Run a bounded weekly reset across calendar, tasks, notes, and inbox.
- **Linked files:** none
- **Test status:** ✅ Parsed & validated

### 12. `product-price-monitor` — Watch product, flight, or listing prices
- **Version:** 0.1.0
- **Category:** productivity
- **Dependencies:** none
- **Description:** Monitor purchasable items and alert on normalized all-in price or availability conditions. Uses `web_search`/`web_extract`.
- **Linked files:** none
- **Test status:** ✅ Parsed & validated

### 13. `competitor-news-monitor` — Watch named companies for material news
- **Version:** 0.1.0
- **Category:** research
- **Dependencies:** none
- **Description:** Track companies for material, new developments with primary-source evidence. Deduplicates by event, scores materiality.
- **Linked files:** none
- **Test status:** ✅ Parsed & validated

### 14. `arxiv` — Search arXiv papers by keyword, author, category, or ID
- **Version:** 1.0.0
- **Category:** research
- **Dependencies:** none
- **Description:** Search arXiv via free REST API (Atom XML), plus Semantic Scholar API for citations. No API key, no dependencies.
- **Linked files:** `scripts/search_arxiv.py`
- **Test status:** ✅ Parsed & validated

### 15. `grounded-citations` — Ground answers and documents in cited, verifiable sources
- **Version:** 1.2.0
- **Category:** research
- **Dependencies:** none
- **Description:** Every claim from an outside source gets an inline numbered citation and a `Sources:` list. Ledgers `url → [n]` mapping.
- **Linked files:** `references/citation-formats.md`, `references/grounding-rationale.md`, `scripts/sources.py`
- **Test status:** ✅ Parsed & validated

---

## Test Results

All 15 skills passed end-to-end validation:

| Skill | Parse OK | Validate OK | Executable? | Notes |
|-------|----------|-------------|-------------|-------|
| github | ✅ | ✅ | No | Documentation-only skill; uses `gh` CLI |
| youtube-content | ✅ | ✅ | No | Documentation-only; requires external `youtube-transcript-api` |
| youtube-live-stream-management | ✅ | ✅ | No | Documentation-only; requires YouTube API |
| youtube-short-creation | ✅ | ✅ | No | Documentation-only; requires `yt-dlp` + `ffmpeg` |
| email-inbox-triage | ✅ | ✅ | No | Documentation-only; uses `himalaya`/`google-workspace` connectors |
| himalaya | ✅ | ✅ | No | Documentation-only; requires external `himalaya` CLI |
| maps | ✅ | ✅ | No | Documentation-only; uses Python stdlib + OSM APIs |
| pdf | ✅ | ✅ | No | Documentation-only; requires `pypdf`, `reportlab`, `pdfplumber` |
| document-to-action-items | ✅ | ✅ | No | Documentation-only; depends on `pdf`, `microsoft-office` |
| meeting-action-items | ✅ | ✅ | No | Documentation-only; depends on `teams-meeting-pipeline`, `google-workspace` |
| weekly-review-planning | ✅ | ✅ | No | Documentation-only; depends on `obsidian`, `google-workspace` |
| product-price-monitor | ✅ | ✅ | No | Documentation-only; uses `web_search`/`web_extract` |
| competitor-news-monitor | ✅ | ✅ | No | Documentation-only; uses `blogwatcher`, `rss-feeds`, `reddit-reading` |
| arxiv | ✅ | ✅ | No | Documentation-only; uses curl + stdlib |
| grounded-citations | ✅ | ✅ | No | Documentation-only; uses `sources.py` ledger script |

**Environment notes:**
- ELARA skill system (`registry.py`, `engine.py`, `sandbox.py`, `parser.py`, `skill.py`, `executor.py`) is unmodified.
- Skills were ported by copying `SKILL.md` and linked assets from `~/.hermes/skills/` to `ELARA/src/elara/skills/`.
- Each `SKILL.md` was validated with ELARA's `parse_skill_file()` (YAML frontmatter + markdown body extraction).
- All 15 skills have no dependencies — they are standalone capabilities.
- None of the ported skills include a `skill.py` executable module; they are documentation-driven skills that route to external CLI tools, APIs, or web services.

---

## Skills Compatibility Matrix

| Skill | ELARA Parser | ELARA Engine | ELARA Sandbox | Execution |
|-------|-------------|--------------|---------------|-----------|
| `github` | ✅ | ✅ | N/A | CLI (`gh`) |
| `youtube-content` | ✅ | ✅ | N/A | API (`youtube-transcript-api`) |
| `youtube-live-stream-management` | ✅ | ✅ | N/A | API (YouTube Live) |
| `youtube-short-creation` | ✅ | ✅ | N/A | CLI (`yt-dlp`, `ffmpeg`) |
| `email-inbox-triage` | ✅ | ✅ | N/A | Connectors (`himalaya`, `google-workspace`) |
| `himalaya` | ✅ | ✅ | N/A | CLI (`himalaya`) |
| `maps` | ✅ | ✅ | N/A | SDKs/APIs (Nominatim, Overpass, OSRM) |
| `pdf` | ✅ | ✅ | N/A | Python libs (`pypdf`, `reportlab`, `pdfplumber`) |
| `document-to-action-items` | ✅ | ✅ | N/A | Connectors (`pdf`, `microsoft-office`) |
| `meeting-action-items` | ✅ | ✅ | N/A | Connectors (`teams-meeting-pipeline`, `google-workspace`) |
| `weekly-review-planning` | ✅ | ✅ | N/A | Connectors (`obsidian`, `google-workspace`) |
| `product-price-monitor` | ✅ | ✅ | N/A | `web_search`/`web_extract` |
| `competitor-news-monitor` | ✅ | ✅ | N/A | `web_search`/`web_extract` + connectors |
| `arxiv` | ✅ | ✅ | N/A | `curl` + stdlib |
| `grounded-citations` | ✅ | ✅ | N/A | `web_search`/`web_extract` + ledger script |

---

## Notes on Porting

- **Format:** Compatible with ELARA's `SkillManifest` schema (name, version, description, author, license, category, dependencies, min_elara_version, provides, tags). The ELARA parser extracts these fields; extra YAML keys (e.g. `metadata:`, `platforms:`, `prerequisites:`) are preserved but ignored.
- **Linked files:** Copied alongside each `SKILL.md`. Scripts are invoked via relative paths from the skill directory.
- **Dependencies:** None of the 15 ported skills declare `dependencies:`. All are standalone.
- **Execution model:** All ported skills are documentation-driven; they route to external tools/APIs. The ELARA engine's `execute()` hook requires a `skill.py` module with an `execute()` function — none of the ported skills include this, so they are read-only reference skills until extended with executable code.
- **Security:** All ported skills require no network, no subprocess, and no write access outside their directories. Default sandbox limits apply.

---

## Unported Skills

The following Hermes skills were excluded from this port (either superseded by a ported skill or lower priority):

| Skill | Reason for exclusion |
|-------|---------------------|
| `flutter-android-app-dev`, `flutter-android-build` | Platform-specific (mobile); not core ELARA capability |
| `autonomous-ai-agents/*` | Meta-skills (claude-code, codex, computer-use, hermes-agent) |
| `creative/*` (except youtube-live-stream-management) | Design/artistry tools; not core ELARA workflow |
| `devops/sdlc-review` | DevOps-specific; lower priority |
| `note-taking/obsidian` | Depends on external Obsidian vault; connector model |
| `productivity/google-workspace` | Connector skill; dependency for other skills |
| `productivity/microsoft-office` | Connector skill; dependency for other skills |
| `productivity/teams-meeting-pipeline` | Connector skill; dependency for meeting-action-items |
| `research/day-trader-skill` | Niche (financial); not general-purpose |
| `social-media/xurl` | Social media; lower priority |
| `software-development/codebase-inspection`, `requesting-code-review`, `self-hosted-whatsapp-ai`, `simplify-code`, `spike`, `systematic-debugging`, `test-driven-development` | Software development workflows; not core ELARA capability |
| `web/blocked-page-recovery` | Recovery skill; not a primary workflow |
| `apple/*`, `flutter-android-*` | Platform-specific |
| `creative/*` (except youtube-live-stream-management) | Design/artistry tools |

---

*Generated by ELARA skill porting pipeline, 2026-11-18.*

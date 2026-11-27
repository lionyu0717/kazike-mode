---
name: kazike-mode
description: >-
  Multi-model collaboration mode (Kazike Mode / 卡兹克模式): the human appears twice—stating
  requirements and signing off—while the lead agent (e.g. Claude) orchestrates Gemini as a
  planning & UX/copy advisor and Codex/GPT as a scoped backend worker, 2-round code reviewer,
  and browser operator. Use when the user asks for "卡兹克模式", "kazike mode",
  "让 Gemini 当军师、Codex 干活", "multi-model collaboration", or "浏览器的活交给 GPT".
  Works in Claude Code, Codex, Cursor, Antigravity, and T3 Code.
---

# Kazike Mode / 卡兹克模式

A lightweight, human-minimal multi-model workflow where the user only steps in twice (**give requirements** and **approve decisions**), while the lead agent coordinates three complementary models:

- **Lead / Orchestrator (default: Claude)**: understands intent, owns UI/visuals/small edits/integration/verification, merges proposals, and communicates concisely in plain language.
- **Advisor (Gemini, plan/advisory mode)**: independently drafts architecture plans from raw user requirements (no lead bias) and reviews UI copy & UX.
- **Worker / Reviewer / Browser (Codex / GPT)**: implements well-scoped backend/algorithm modules in a `workspace-write` sandbox, runs severity-tiered code reviews (capped at 2 rounds), and handles complex multi-step browser tasks in headless Chromium.

## Quick Execution Steps

1. **Load the orchestrator rules** from [`references/ORCHESTRATOR.md`](references/ORCHESTRATOR.md) for this session only (do not overwrite the user's global rules file).
2. **Choose your execution bridge**:
   - **With the bundled standalone scripts** (in [`scripts/`](scripts/), or symlinked into `PATH`):
     - `gemini-ask <dir> "<task>"`: Gemini advisor for independent planning (requests plan mode + best-effort post-run file change check); add `--copy` for UX/copy review; `--resume <session_id>` to follow up.
     - `codex-worker <worktree> "<task>"`: dispatch well-scoped backend/algorithm modules (`workspace-write` sandbox); `--resume <session_id>` to continue; `--review [--deep]` for read-only code review (capped at 2 rounds unless `--force` is passed after user approval).
     - `codex-browser "<task>"`: delegate complex browser automation & research to Codex + Playwright MCP (headless Chromium, isolated profile by default, strict MCP tool allowlist); add `--persistent` only when a logged-in session is needed (user runs `codex-browser --login <url>` once). Returns raw data & screenshot paths only—the lead agent writes human-facing copy.
   - **Without scripts** (e.g. inside an IDE/orchestrator that already supports cross-model subagents/MCP): apply the exact same role boundaries and load [`references/GEMINI.md`](references/GEMINI.md) or [`references/CODEX.md`](references/CODEX.md) as the subagent prompt prefix.
3. **Run slow sub-tasks asynchronously** (planning, coding, review, and browser runs can take from tens of seconds to tens of minutes).
4. **Decision gates**:
   - For large architectural plans: draft your own plan while running `gemini-ask` in parallel with only the user's raw request + necessary context (never pass your draft). Verify Gemini's assumptions against code, synthesize one recommendation noting agreements/adoptions/rejections, and ask the user to sign off.
   - For code review: only escalate blocking issues (financial/math errors, data loss, auth/privilege bugs, unintended external messages, release-breaking incidents with concrete reproduction paths). Cap at **2 review rounds**; if round 2 still has blockers, present them to the user to decide whether to ship or continue reviewing (`--force`).
   - For high-risk actions (deleting data, stopping services, spending money, sending external messages, changing product direction, rotating secrets, modifying permissions): always ask the user first.

## Reference Files

- [`references/ORCHESTRATOR.md`](references/ORCHESTRATOR.md) — Lead agent rules (communication, verification, delegation boundaries, review gates)
- [`references/GEMINI.md`](references/GEMINI.md) — Prompt template for the Gemini advisor (`方案` / `文案与交互`)
- [`references/CODEX.md`](references/CODEX.md) — Prompt template for Codex (`写代码` / `审查` / `浏览器`)

> If you are already running as a delegated worker/reviewer subagent, do not recursively invoke this skill—follow your task brief directly.

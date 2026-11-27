# Kazike Mode (`kazike-mode`)

English | [简体中文](./README.zh-CN.md)

**A standalone Agent Skill for multi-model orchestration: the human steps in twice—stating requirements and signing off—while Claude leads, Gemini advises, and Codex builds, reviews, and browses.**

Workflow structure inspired by [数字生命卡兹克 (@Khazix0918)](https://x.com/Khazix0918/status/2124680457623425334)'s public essay on Claude + Gemini + GPT collaboration. This repository packages the workflow as a portable, zero-framework-dependency **Agent Skill** with rewritten role templates and standalone CLI wrappers.

## Why Three Models?

Every frontier model has a distinct personality. Instead of waiting for one model to be best at everything, put each model in the seat where it shines:

```text
                    ┌────────────────────┐
                    │       Human        │
                    │ 1. Give goal       │
                    │ 2. Sign off        │
                    └─────────┬──────────┘
                              │
                              ▼
                  ┌───────────────────────┐
                  │  Lead / Orchestrator  │  (e.g. Claude)
                  │  Intent, UI, visuals, │
                  │  small edits, merge,  │
                  │  verification         │
                  └─────┬───────────┬─────┘
                        │           │
       Independent plan │           │ Scoped backend modules (workspace-write)
       & UX/copy review │           │ Code review (read-only, 2-round cap)
           (plan mode)  │           │ Browser automation (Playwright MCP)
                        ▼           ▼
              ┌─────────────┐   ┌──────────────┐
              │   Gemini    │   │ Codex / GPT  │
              │   Advisor   │   │ Worker/Audit │
              └─────────────┘   └──────────────┘
```

## What's Inside

```text
skills/kazike-mode/
├── SKILL.md                     # Skill entry (works in Claude Code, Codex, Cursor, Antigravity, T3 Code)
├── references/
│   ├── ORCHESTRATOR.md          # Lead agent rules (communication, verification, delegation, review gates)
│   ├── GEMINI.md                # Advisor prompt (independent plan + UI copy/UX review)
│   └── CODEX.md                 # Worker, 2-round JSON reviewer, and headless browser prompt
└── scripts/
    ├── kz_common.py             # Stdlib-only shared utilities (atomic runs, locked state, process groups)
    ├── gemini-ask               # Gemini/Antigravity wrapper (plan mode + post-run file change check)
    ├── codex-worker             # Sandboxed Codex worker (`workspace-write`) & 2-round reviewer (`read-only`)
    ├── codex-browser            # Codex (`read-only`) + Playwright MCP headless Chromium (tool allowlist)
    └── browser/package.json     # Pinned @playwright/mcp dependency manifest
```

## Installation

### 1. Install the Skill

Clone this repository and symlink `skills/kazike-mode` into your agent's skills directory:

```bash
git clone https://github.com/lionyu0717/kazike-mode.git kazike-mode

# Claude Code
mkdir -p ~/.claude/skills
ln -s "$(pwd)/kazike-mode/skills/kazike-mode" ~/.claude/skills/kazike-mode

# Codex / Antigravity / generic Agent Skills directory
mkdir -p ~/.agents/skills
ln -s "$(pwd)/kazike-mode/skills/kazike-mode" ~/.agents/skills/kazike-mode
```

### 2. Optional: Put Helper Scripts on `PATH`

If you want the lead agent to invoke `gemini-ask`, `codex-worker`, and `codex-browser` directly from the shell (Python 3.9+, standard library only):

```bash
mkdir -p ~/.local/bin
ln -sf "$(pwd)/kazike-mode/skills/kazike-mode/scripts/gemini-ask" ~/.local/bin/gemini-ask
ln -sf "$(pwd)/kazike-mode/skills/kazike-mode/scripts/codex-worker" ~/.local/bin/codex-worker
ln -sf "$(pwd)/kazike-mode/skills/kazike-mode/scripts/codex-browser" ~/.local/bin/codex-browser
```

To enable `codex-browser` (headless Chromium via `@playwright/mcp`), install its Node dependencies once (using the Playwright version bundled with `@playwright/mcp` so Chromium revisions stay aligned):

```bash
cd kazike-mode/skills/kazike-mode/scripts/browser
npm install
npx playwright install chromium
```

> **Using an IDE/orchestrator that already supports cross-model subagents (e.g. T3 Code)?**
> You don't need the shell scripts—just install the skill and let your orchestrator load `SKILL.md` and `references/{ORCHESTRATOR,GEMINI,CODEX}.md`.

## Usage

In your lead agent session (Claude Code, etc.), trigger the skill naturally:

- `"Use kazike mode to design and build ..."` / `"用卡兹克模式来做……"`

### Helper Script Reference

| Command | Purpose | Sandbox / Safety |
|---|---|---|
| `gemini-ask <dir> "<task>"` | Independent architecture/plan draft (pass raw user prompt only, never your draft) | Requests `plan` mode on supported CLIs + post-run file change check (exits `3` if tracked files changed; skips `.git` & deps) |
| `gemini-ask --copy <dir> "<task>"` | UI copy & UX review | Same plan-mode + post-run check |
| `codex-worker <worktree> "<task>"` | Implement well-scoped backend/algorithm modules | `workspace-write` (never bypasses sandbox); captures staged, unstaged, and untracked diffs |
| `codex-worker --review [--deep] [--force] <worktree> "<notes>"` | Tiered code review (`blocking` vs `suggestions`), enforced 2-round cap (`--force` after user sign-off) | `read-only` (`--deep` switches effort to `xhigh`) |
| `codex-browser [--persistent] "<task>"` | Multi-step browser automation & raw data fetching (disposable isolated profile by default; `--persistent` opts into saved login state) | Codex `read-only` + headless Chromium; strict MCP `enabled_tools` allowlist; exits `4` if user login/2FA is needed |
| `codex-browser --login <url>` | One-time manual login in a dedicated Playwright Chromium profile | Dedicated profile (`0700` on creation + `flock`); never touches your personal Chrome |

### Configuration (Environment Variables)

| Variable | Default | Description |
|---|---|---|
| `KAZIKE_GEMINI_BACKEND` | `auto` | `auto` (priority: `KAZIKE_GEMINI_CMD` → `agy` → `gemini`), `gemini` (`@google/gemini-cli`), `agy`, or `custom` |
| `KAZIKE_GEMINI_BIN` / `KAZIKE_AGY_BIN` | `gemini` / `agy` | Binary path for Gemini or Antigravity CLI |
| `KAZIKE_GEMINI_MODEL` | *(CLI default)* | Model override for `gemini-ask` |
| `KAZIKE_GEMINI_CMD` | *(unset)* | Custom command template (`{cwd}`, `{model}`, `{resume}`, `{prompt}`); automatically selected when `backend=auto` |
| `KAZIKE_CODEX_BIN` | `codex` | Binary path for Codex CLI |
| `KAZIKE_CODEX_PROFILE` | *(unset)* | Optional `--profile` passed to `codex` |
| `KAZIKE_CODEX_MODEL` | *(CLI default)* | Model override for `codex-worker` & `codex-browser` |
| `KAZIKE_CODEX_EFFORT` | `high` | Default `model_reasoning_effort` |
| `KAZIKE_CODEX_DEEP_EFFORT` | `xhigh` | Reasoning effort when `--deep` is passed |
| `KAZIKE_RUNS_DIR` | `~/.kazike-mode/runs` | Directory for transcripts, diffs, and receipts (`0700` when newly created) |
| `KAZIKE_BROWSER_PROFILE` | `~/.kazike-mode/browser-profile` | Dedicated persistent browser profile for `codex-browser --persistent` (`0700` when newly created) |
| `KAZIKE_PLAYWRIGHT_MCP_CLI` | *(bundled `node_modules`)* | Optional override path to `@playwright/mcp/cli.js` |

## Security Notes & Known Limitations

- **No sandbox bypasses**: None of the scripts pass `--dangerously-bypass-approvals-and-sandbox` or `--full-auto`.
- **`gemini-ask` read-only caveat**: `gemini-ask` requests `plan` mode on supported CLIs and runs a best-effort post-run file `(size, mtime)` check (skipping `.git`, `node_modules`, `.venv`, `__pycache__`, and the runs directory). Note that Gemini CLI's non-interactive plan mode can transition out of planning depending on CLI version, and `custom` backends do not enforce sandboxing. If you need hard write protection, run `gemini-ask` against an isolated copy or worktree.
- **Browser guardrails**: `codex-browser` runs Playwright's own Chromium (never your system Chrome), defaults to an isolated ephemeral profile, enforces a strict MCP `enabled_tools` allowlist (blocking arbitrary JS execution, network inspection, cookie/storage reads, and local file uploads), and instructs the model to treat page text strictly as untrusted data.
- **Browser profile caveat**: Codex's `read-only` sandbox can still read files accessible to your OS user, including the dedicated browser profile directory; `--persistent` sessions rely on the MCP tool allowlist and prompt discipline rather than OS containerization. Keep the default isolated mode whenever login is not required.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## Attribution & License

- **Workflow Inspiration**: Multi-model role structure and delegation principles are inspired by [数字生命卡兹克 (@Khazix0918)](https://x.com/Khazix0918/status/2124680457623425334)'s public essay on Claude + Gemini + GPT collaboration.
- **License**: The helper scripts, skill packaging, tests, and rewritten prompt templates authored in this repository are released under the [MIT License](./LICENSE).

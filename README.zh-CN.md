# 卡兹克模式（`kazike-mode`）

[English](./README.md) | 简体中文

**一套独立可复用的多模型协作 Agent Skill：人只出现两次——说需求、拍板；主控 Agent（默认 Claude）统筹全局，Gemini 当军师，Codex / GPT 负责成块后端、两轮审查和浏览器取数。**

协作分工思路启发自 [数字生命卡兹克（@Khazix0918）](https://x.com/Khazix0918/status/2124680457623425334) 的公开长文《毫无保留地分享一下，我是如何让Claude、GPT和Gemini完美协同的。》。本仓库将其整理为零私有依赖的标准 **Agent Skill**，包含重新编写的角色模板与三个独立 CLI 封装脚本。

## 为什么是三模型协作？

不同模型性格互补，与其等一个“全能完美模型”，不如按性格排兵布阵：

```text
                    ┌────────────────────┐
                    │        用户        │
                    │  1. 说需求         │
                    │  2. 关键处拍板     │
                    └─────────┬──────────┘
                              │
                              ▼
                  ┌───────────────────────┐
                  │      主控 Agent       │  （默认 Claude）
                  │  理解需求、前端视觉、  │
                  │  小改动、整合、验收    │
                  └─────┬───────────┬─────┘
                        │           │
         独立双方案对比 │           │ 成块后端/算法（workspace-write）
           文案交互顾问 │           │ 分级审查（read-only，最多两轮）
          （plan 模式） │           │ 浏览器自动化与取数（Playwright MCP）
                        ▼           ▼
              ┌─────────────┐   ┌──────────────┐
              │   Gemini    │   │ Codex / GPT  │
              │    军师     │   │ 执行与审查   │
              └─────────────┘   └──────────────┘
```

## 目录结构

```text
skills/kazike-mode/
├── SKILL.md                     # 技能入口（Claude Code / Codex / Cursor / Antigravity / T3 Code 通用）
├── references/
│   ├── ORCHESTRATOR.md          # 主控规则（先问清单、沟通风格、改全核实、派活边界、两轮审查上限）
│   ├── GEMINI.md                # Gemini 顾问模板（独立出方案 + 界面文案与交互）
│   └── CODEX.md                 # Codex 模板（写代码回执 + 分级审查 JSON + 浏览器防注入与只取数）
└── scripts/
    ├── kz_common.py             # 仅用 Python 标准库的公共工具（原子运行目录、带锁状态表、进程组清理）
    ├── gemini-ask               # Gemini / Antigravity 调用封装（请求 plan 模式 + 事后文件改动检测）
    ├── codex-worker             # Codex 沙箱派活（workspace-write）与硬性 2 轮上限审查（read-only）
    ├── codex-browser            # Codex（read-only）+ Playwright MCP 无界面 Chromium（工具白名单）
    └── browser/package.json     # 锁定版本的 @playwright/mcp 依赖清单
```

## 安装

### 1. 安装 Skill

将本仓库克隆后，把 `skills/kazike-mode` 软链或复制到客户端的 skills 目录：

```bash
git clone https://github.com/lionyu0717/kazike-mode.git kazike-mode

# Claude Code
mkdir -p ~/.claude/skills
ln -s "$(pwd)/kazike-mode/skills/kazike-mode" ~/.claude/skills/kazike-mode

# Codex / Antigravity / 通用 Agent Skills 目录
mkdir -p ~/.agents/skills
ln -s "$(pwd)/kazike-mode/skills/kazike-mode" ~/.agents/skills/kazike-mode
```

### 2. 可选：把三个辅助脚本加入 `PATH`

脚本只需 Python 3.9+（无第三方 Python 依赖）：

```bash
mkdir -p ~/.local/bin
ln -sf "$(pwd)/kazike-mode/skills/kazike-mode/scripts/gemini-ask" ~/.local/bin/gemini-ask
ln -sf "$(pwd)/kazike-mode/skills/kazike-mode/scripts/codex-worker" ~/.local/bin/codex-worker
ln -sf "$(pwd)/kazike-mode/skills/kazike-mode/scripts/codex-browser" ~/.local/bin/codex-browser
```

如需使用 `codex-browser`（Playwright MCP 驱动无界面 Chromium），安装一次 Node 依赖即可（沿用 `@playwright/mcp` 绑定的 Playwright 版本，避免 Chromium 版本号不匹配）：

```bash
cd kazike-mode/skills/kazike-mode/scripts/browser
npm install
npx playwright install chromium
```

> **提示**：如果你使用的工具（如 T3 Code）本身已支持跨模型子 Agent 委派，也可以不装脚本，直接让主控读取 `SKILL.md` 和 `references/` 下的三份角色模板执行相同协作流程。

## 用法

在主控会话里直接说：

- `用卡兹克模式帮我设计并实现……`

### 三个脚本速查

| 命令 | 用途 | 权限与护栏 |
|---|---|---|
| `gemini-ask <目录> "任务"` | 独立出大方案（只传用户原话与必要背景，不传主控草稿） | 请求支持的 CLI 进入 `plan` 模式 + 事后检测部分目录改动（检测到改动退出码 `3`，跳过 `.git` 与依赖目录） |
| `gemini-ask --copy <目录> "任务"` | 界面文案与交互顾问 | 同上 |
| `codex-worker <工作树> "任务"` | 派发接口明确的成块后端 / 算法模块 | `workspace-write` 沙箱，绝不加跳过权限参数；自动收集已暂存、未暂存与新增文件 diff |
| `codex-worker --review [--deep] [--force] <工作树> "改动说明"` | 分级代码审查（`blocking` 挡上线 vs `suggestions` 建议），强制 2 轮上限（用户批准后用 `--force` 继续） | `read-only` 沙箱；涉及钱、权限、对外发消息、写外部系统时加 `--deep`（`xhigh`） |
| `codex-browser [--persistent] "完整任务"` | 多步网页操作、大调研与取数（默认一次性隔离 profile，需要登录态时才显式加 `--persistent`） | Codex `read-only` + 无界面 Chromium；强制 MCP `enabled_tools` 工具白名单；需人工登录/验证码时退出码 `4` |
| `codex-browser --login <网址>` | 弹出专用 Chromium 窗口由用户本人登录一次 | 独立 profile（新建时设 `0700` + 文件锁），不碰用户个人 Chrome |

### 环境变量配置

| 环境变量 | 默认值 | 说明 |
|---|---|---|
| `KAZIKE_GEMINI_BACKEND` | `auto` | `auto`（优先级：`KAZIKE_GEMINI_CMD` → `agy` → `gemini`）、`gemini`、`agy` 或 `custom` |
| `KAZIKE_GEMINI_BIN` / `KAZIKE_AGY_BIN` | `gemini` / `agy` | Gemini CLI 或 Antigravity CLI 路径 |
| `KAZIKE_GEMINI_MODEL` | *（CLI 默认）* | 覆盖 `gemini-ask` 使用的模型 |
| `KAZIKE_GEMINI_CMD` | *（未设置）* | 自定义命令模板（支持 `{cwd}` `{model}` `{resume}` `{prompt}`）；设置后 `auto` 会优先选用 `custom` |
| `KAZIKE_CODEX_BIN` | `codex` | Codex CLI 路径 |
| `KAZIKE_CODEX_PROFILE` | *（未设置）* | 传给 `codex --profile` 的配置名 |
| `KAZIKE_CODEX_MODEL` | *（CLI 默认）* | 覆盖 `codex-worker` / `codex-browser` 使用的模型 |
| `KAZIKE_CODEX_EFFORT` | `high` | 默认推理深度 |
| `KAZIKE_CODEX_DEEP_EFFORT` | `xhigh` | `--deep` 时的推理深度 |
| `KAZIKE_RUNS_DIR` | `~/.kazike-mode/runs` | 原始日志、diff 与回执存放目录（新建时设权限 `0700`） |
| `KAZIKE_BROWSER_PROFILE` | `~/.kazike-mode/browser-profile` | `codex-browser --persistent` 专用登录 profile 目录（新建时设权限 `0700`） |
| `KAZIKE_PLAYWRIGHT_MCP_CLI` | *（内置 `node_modules`）* | 可选覆盖 `@playwright/mcp/cli.js` 路径 |

## 安全与已知限制

- **从不放开危险权限**：所有脚本均不使用 `--dangerously-bypass-approvals-and-sandbox` 或 `--full-auto`。
- **`gemini-ask` 的只读边界**：脚本会向支持的后端请求 `plan` 模式，并在跑完后做尽力而为的文件 `(大小, 修改时间)` 指纹比对（跳过 `.git`、`node_modules`、`.venv`、`__pycache__` 及日志目录）。需注意：Gemini CLI 非交互 Plan 模式在部分版本下退出规划阶段后可能自动切入执行，`custom` 后端也没有强制沙箱；如需严格写保护，请对独立副本或只读 worktree 运行。
- **浏览器防护**：`codex-browser` 只启动 Playwright 自带 Chromium，不碰系统 Chrome；默认使用一次性隔离 profile；通过 Codex 的 `enabled_tools` **显式白名单**仅开放浏览与取数工具（屏蔽任意 JS 执行、网络请求头读取、Cookie/Storage 读取和本机文件上传）；提示词明确要求将页面文字视为不可信数据。
- **登录态已知限制**：Codex 的 `read-only` 沙箱仍能读取当前系统用户有权限访问的本地文件（含专用浏览器 profile 目录），开启 `--persistent` 时的保护依赖工具白名单与提示词约束，并非操作系统级容器隔离；无需登录的任务请保持默认的隔离模式。

## 运行测试

```bash
python3 -m unittest discover -s tests -v
```

## 致谢与协议

- **灵感来源**：多模型角色分工与协作链路启发自 [数字生命卡兹克（@Khazix0918）](https://x.com/Khazix0918/status/2124680457623425334) 的公开分享。
- **许可证**：本仓库编写的独立脚本、Skill 封装、测试及重写后的提示词模板采用 [MIT License](./LICENSE) 开源。

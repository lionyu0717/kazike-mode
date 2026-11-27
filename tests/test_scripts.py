"""Unit tests for standalone Kazike Mode helper scripts & Skill frontmatter (no network calls)."""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_MD = REPO_ROOT / "skills" / "kazike-mode" / "SKILL.md"
SCRIPTS_DIR = REPO_ROOT / "skills" / "kazike-mode" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))
import kz_common as kz  # noqa: E402


def make_executable(path: Path, body: str) -> Path:
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


class TestKazikeScripts(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="kazike-test-"))
        self.runs = self.tmp / "runs"
        self.repo = self.tmp / "worktree"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=self.repo, check=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=self.repo, check=True)
        subprocess.run(["git", "config", "user.name", "Tester"], cwd=self.repo, check=True)
        (self.repo / "hello.txt").write_text("hello\n", encoding="utf-8")
        subprocess.run(["git", "add", "hello.txt"], cwd=self.repo, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=self.repo, check=True)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_skill_frontmatter_valid_yaml(self) -> None:
        text = SKILL_MD.read_text(encoding="utf-8")
        m = re.match(r"^---\n(.*?)\n---\n", text, flags=re.S)
        self.assertIsNotNone(m, "SKILL.md must start with YAML frontmatter")
        fm = m.group(1)
        try:
            import yaml  # type: ignore
            parsed = yaml.safe_load(fm)
            self.assertEqual(parsed["name"], "kazike-mode")
            self.assertTrue(isinstance(parsed["description"], str) and len(parsed["description"]) > 20)
        except ModuleNotFoundError:
            # Strict fallback check when PyYAML is unavailable: use Ruby Psych if present, plus regex check
            self.assertIn("name: kazike-mode", fm)
            self.assertRegex(fm, r"(?m)^description:\s*[>|]-?\n\s+\S", "description must use folded/literal block scalar")
            if shutil.which("ruby"):
                r = subprocess.run(
                    ["ruby", "-ryaml", "-e", "d = YAML.safe_load(STDIN.read); raise unless d['name'] == 'kazike-mode' && d['description'].is_a?(String) && d['description'].length > 20"],
                    input=fm,
                    text=True,
                    capture_output=True,
                )
                self.assertEqual(r.returncode, 0, r.stderr)

    def test_prompt_sections_load(self) -> None:
        g_plan = kz.section("GEMINI.md", "方案")
        self.assertIn("只读", g_plan)
        self.assertIn("独立出一份完整方案", g_plan)
        self.assertNotIn("<!--", g_plan)

        g_copy = kz.section("GEMINI.md", "文案与交互")
        self.assertIn("原文 → 改成 → 为什么", g_copy)

        c_code = kz.section("CODEX.md", "写代码")
        self.assertIn("## 回执", c_code)

        c_rev = kz.section("CODEX.md", "审查")
        self.assertIn('"blocking"', c_rev)

        c_br = kz.section("CODEX.md", "浏览器")
        self.assertIn("需要用户", c_br)

    def test_gemini_ask_success_error_and_mutation(self) -> None:
        fake_gemini = make_executable(
            self.tmp / "fake-gemini",
            "#!/usr/bin/env python3\n"
            "import json, os, sys\n"
            "mode = os.environ.get('FAKE_GEM_MODE', 'ok')\n"
            "if mode == 'touch':\n"
            "    open('touched.txt', 'w').write('oops')\n"
            "print(json.dumps({'type': 'init', 'session_id': 'gem-123'}))\n"
            "print(json.dumps({'type': 'message', 'role': 'assistant', 'content': 'Partial or full plan.'}))\n"
            "if mode == 'err_status':\n"
            "    print(json.dumps({'type': 'result', 'status': 'error'}))\n"
            "    sys.exit(0)\n"
            "if mode == 'nonzero':\n"
            "    print(json.dumps({'type': 'result', 'status': 'success'}))\n"
            "    sys.exit(7)\n"
            "print(json.dumps({'type': 'result', 'status': 'success', 'stats': {'input_tokens': 10, 'output_tokens': 20}}))\n",
        )
        env = dict(os.environ)
        env["KAZIKE_GEMINI_BACKEND"] = "gemini"
        env["KAZIKE_GEMINI_BIN"] = str(fake_gemini)
        # Put runs dir inside repo to verify wrapper logs do NOT trigger false mutation alert
        inside_runs = self.repo / ".custom-runs"
        env["KAZIKE_RUNS_DIR"] = str(inside_runs)

        r = subprocess.run(
            [str(SCRIPTS_DIR / "gemini-ask"), str(self.repo), "Design a caching layer"],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("gem-123", r.stdout)

        # Error status must exit 2 even when partial text was produced
        env["FAKE_GEM_MODE"] = "err_status"
        r_err = subprocess.run(
            [str(SCRIPTS_DIR / "gemini-ask"), str(self.repo), "Design a caching layer"],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(r_err.returncode, 2)

        # Non-zero exit code must exit 2 even when partial text was produced
        env["FAKE_GEM_MODE"] = "nonzero"
        r_nz = subprocess.run(
            [str(SCRIPTS_DIR / "gemini-ask"), str(self.repo), "Design a caching layer"],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(r_nz.returncode, 2)

        # File mutation triggers exit code 3
        env["FAKE_GEM_MODE"] = "touch"
        r_touch = subprocess.run(
            [str(SCRIPTS_DIR / "gemini-ask"), "--copy", str(self.repo), "Review empty state copy"],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(r_touch.returncode, 3)
        self.assertIn("touched.txt", r_touch.stderr)

    def test_codex_worker_diffs_review_validation_and_round_cap(self) -> None:
        subdir = self.repo / "sub"
        subdir.mkdir()
        fake_codex = make_executable(
            self.tmp / "fake-codex",
            "#!/usr/bin/env python3\n"
            "import json, os, subprocess, sys\n"
            "argv = sys.argv[1:]\n"
            "out_file = argv[argv.index('-o') + 1]\n"
            "mode = os.environ.get('FAKE_MODE', 'work')\n"
            "print(json.dumps({'type': 'thread.started', 'thread_id': 'thr-999'}))\n"
            "if mode == 'work':\n"
            "    assert '-s' in argv and argv[argv.index('-s') + 1] == 'workspace-write'\n"
            "    open('new file.py', 'w').write('x = 1\\n')\n"
            "    open('staged.py', 'w').write('y = 2\\n')\n"
            "    subprocess.run(['git', 'add', 'staged.py'], check=True)\n"
            "    msg = '## 回执\\n- 做了什么：新增文件\\n'\n"
            "elif mode == 'review_null_blocking':\n"
            "    msg = json.dumps({'blocking': None, 'suggestions': [], 'summary': 'bad schema'})\n"
            "elif mode == 'review_nonzero':\n"
            "    msg = json.dumps({'blocking': [], 'suggestions': [], 'summary': 'should fail'})\n"
            "    open(out_file, 'w', encoding='utf-8').write(msg)\n"
            "    sys.exit(7)\n"
            "elif mode == 'review_block':\n"
            "    assert '-s' in argv and argv[argv.index('-s') + 1] == 'read-only'\n"
            "    if os.environ.get('EXPECT_DEEP'):\n"
            "        assert any('xhigh' in a for a in argv), argv\n"
            "    msg = json.dumps({'blocking': [{'file': 'a.py', 'issue': 'bug', 'how': 'boom'}], 'suggestions': [], 'summary': 'blocked'})\n"
            "else:\n"
            "    msg = json.dumps({'blocking': [], 'suggestions': [{'file': 'a.py', 'issue': 'nit'}], 'summary': 'clean'})\n"
            "open(out_file, 'w', encoding='utf-8').write(msg)\n"
            "print(json.dumps({'type': 'turn.completed', 'usage': {'input_tokens': 50, 'output_tokens': 15}}))\n",
        )
        env = dict(os.environ)
        env["KAZIKE_CODEX_BIN"] = str(fake_codex)
        env["KAZIKE_RUNS_DIR"] = str(self.runs)

        # Coding run from repo subdirectory captures both staged & untracked diffs
        r_work = subprocess.run(
            [str(SCRIPTS_DIR / "codex-worker"), str(subdir), "Implement module"],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(r_work.returncode, 0, r_work.stderr)
        diff_files = list(self.runs.glob("*.diff"))
        self.assertEqual(len(diff_files), 1)
        diff_text = diff_files[0].read_text(encoding="utf-8")
        self.assertIn("staged.py", diff_text)
        self.assertIn("new file.py", diff_text)

        # Malformed blocking:null and non-zero exit must exit 2 and NOT burn a review round
        env["FAKE_MODE"] = "review_null_blocking"
        r_null = subprocess.run(
            [str(SCRIPTS_DIR / "codex-worker"), "--review", str(subdir), "Check schema"],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(r_null.returncode, 2)

        env["FAKE_MODE"] = "review_nonzero"
        r_nz = subprocess.run(
            [str(SCRIPTS_DIR / "codex-worker"), "--review", str(subdir), "Check exit code"],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(r_nz.returncode, 2)

        # Real Review Round 1 (blocking)
        env["FAKE_MODE"] = "review_block"
        env["EXPECT_DEEP"] = "1"
        r_rev1 = subprocess.run(
            [str(SCRIPTS_DIR / "codex-worker"), "--review", "--deep", str(subdir), "Check auth"],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(r_rev1.returncode, 1)
        self.assertIn("Review Round 1", r_rev1.stdout)

        # Real Review Round 2 (blocking -> escalates)
        r_rev2 = subprocess.run(
            [str(SCRIPTS_DIR / "codex-worker"), "--review", "--deep", str(subdir), "Re-check auth"],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(r_rev2.returncode, 1)
        self.assertIn("Review Round 2", r_rev2.stdout)
        self.assertIn("[ESCALATE]", r_rev2.stdout)

        # Round 3 without --force is blocked BEFORE invoking Codex
        env["FAKE_MODE"] = "review_clean"
        env.pop("EXPECT_DEEP", None)
        r_cap = subprocess.run(
            [str(SCRIPTS_DIR / "codex-worker"), "--review", str(subdir), "Try round 3"],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(r_cap.returncode, 1)
        self.assertIn("[ESCALATE]", r_cap.stdout)

        # Round 3 WITH --force runs and succeeds
        r_force = subprocess.run(
            [str(SCRIPTS_DIR / "codex-worker"), "--review", "--force", str(subdir), "Approved round 3"],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(r_force.returncode, 0, r_force.stderr)

    def test_codex_browser_allowlist_and_need_user_exit_4(self) -> None:
        # Use a temp stub via KAZIKE_PLAYWRIGHT_MCP_CLI so repo node_modules is never touched
        fake_mcp_cli = self.tmp / "fake-mcp-cli.js"
        fake_mcp_cli.write_text("// stub\n", encoding="utf-8")

        fake_codex = make_executable(
            self.tmp / "fake-codex-browser",
            "#!/usr/bin/env python3\n"
            "import json, sys\n"
            "argv = sys.argv[1:]\n"
            "assert '-s' in argv and argv[argv.index('-s') + 1] == 'read-only'\n"
            "allow = [a for a in argv if 'mcp_servers.browser.enabled_tools=' in a]\n"
            "assert allow and 'browser_navigate' in allow[0], argv\n"
            "assert 'browser_run_code' not in allow[0] and 'browser_evaluate' not in allow[0], argv\n"
            "out_file = argv[argv.index('-o') + 1]\n"
            "print(json.dumps({'type': 'thread.started', 'thread_id': 'br-777'}))\n"
            "open(out_file, 'w', encoding='utf-8').write('需要用户：登录（https://example.com/login）\\n')\n",
        )
        env = dict(os.environ)
        env["KAZIKE_CODEX_BIN"] = str(fake_codex)
        env["KAZIKE_PLAYWRIGHT_MCP_CLI"] = str(fake_mcp_cli)
        env["KAZIKE_RUNS_DIR"] = str(self.runs)

        r = subprocess.run(
            [str(SCRIPTS_DIR / "codex-browser"), "Visit example.com"],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertIn("br-777", r.stdout)
        self.assertIn("isolated profile", r.stdout)


if __name__ == "__main__":
    unittest.main()

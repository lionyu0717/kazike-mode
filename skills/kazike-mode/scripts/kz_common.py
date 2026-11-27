"""Shared utilities for standalone Kazike Mode helper scripts.

Standard library only; no external framework or private gateway dependencies.
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

SCRIPTS_DIR = Path(__file__).resolve().parent
SKILL_DIR = SCRIPTS_DIR.parent
REFS_DIR = SKILL_DIR / "references"


def default_runs_root() -> Path:
    return Path(os.environ.get("KAZIKE_RUNS_DIR", Path.home() / ".kazike-mode" / "runs"))


def section(filename: str, scene: str) -> str:
    """Return '## 共通' + '## <scene>' from references/<filename>, stripping HTML comments."""
    path = REFS_DIR / filename
    text = re.sub(r"<!--.*?-->", "", path.read_text(encoding="utf-8"), flags=re.S)
    parts = {
        m.group(1).strip(): m.group(2).strip()
        for m in re.finditer(r"^## (.+?)\n(.*?)(?=^## |\Z)", text, re.S | re.M)
    }
    if "共通" not in parts or scene not in parts:
        raise KeyError(f"Missing section '共通' or '{scene}' in {path}")
    return parts["共通"] + "\n\n" + parts[scene]


def runs_dir(custom: str | None = None) -> Path:
    """Resolve and create the runs directory.

    Only applies 0o700 when creating a new directory so pre-existing user directories
    do not have their permissions altered unexpectedly.
    """
    d = Path(custom).expanduser().resolve() if custom else default_runs_root().expanduser().resolve()
    existed = d.exists()
    d.mkdir(parents=True, exist_ok=True)
    if not existed:
        os.chmod(d, 0o700)
    return d


def next_prefix(d: Path, kind: str) -> Path:
    """Atomically reserve a collision-free prefix inside d for concurrent runs."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    pid = os.getpid()
    for _ in range(32):
        token = secrets.token_hex(3)
        base = d / f"{stamp}-{pid}-{token}-{kind}"
        marker = base.with_suffix(".jsonl")
        try:
            fd = os.open(str(marker), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)
            return base
        except FileExistsError:
            continue
    raise RuntimeError(f"Unable to allocate unique run prefix in {d}")


def atomic_update_json(path: Path, updater: Callable[[dict[str, Any]], Any]) -> Any:
    """Lock-protected read-modify-write of a JSON dict file with atomic replacement."""
    lock_path = path.parent / f".{path.name}.lock"
    with open(lock_path, "a+", encoding="utf-8") as lock_f:
        fcntl.flock(lock_f, fcntl.LOCK_EX)
        try:
            data: dict[str, Any] = {}
            if path.exists():
                raw = path.read_text(encoding="utf-8").strip()
                if raw:
                    loaded = json.loads(raw)
                    if isinstance(loaded, dict):
                        data = loaded
            result = updater(data)
            fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as tmp_f:
                    json.dump(data, tmp_f, ensure_ascii=False, indent=2)
                    tmp_f.flush()
                    os.fsync(tmp_f.fileno())
                os.chmod(tmp_name, 0o600)
                os.replace(tmp_name, path)
            except BaseException:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
                raise
            return result
        finally:
            fcntl.flock(lock_f, fcntl.LOCK_UN)


def kill_group(pid: int, sig: int, proc: subprocess.Popen | None = None) -> None:
    """Send signal to the process group if possible, falling back to the child process."""
    try:
        os.killpg(pid, sig)
        return
    except (ProcessLookupError, PermissionError, OSError):
        pass
    if proc is not None and proc.poll() is None:
        try:
            proc.send_signal(sig)
        except OSError:
            pass


def _terminate_group(proc: subprocess.Popen) -> None:
    kill_group(proc.pid, signal.SIGTERM, proc)
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        pass
    # Always send SIGKILL to the process group to catch surviving grandchildren
    kill_group(proc.pid, signal.SIGKILL, proc)
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass


def run_process(
    cmd: list[str],
    cwd: str | Path,
    stdout_path: Path,
    stderr_path: Path,
    timeout_min: float,
    stdin_text: str | None = None,
) -> tuple[int, bool]:
    """Run cmd in its own process group with a monotonic timeout covering stdin & execution."""
    timed_out = False
    timeout_sec = max(float(timeout_min) * 60.0, 1.0)
    stdin_bytes = stdin_text.encode("utf-8") if stdin_text is not None else None

    with open(stdout_path, "wb") as out_f, open(stderr_path, "wb") as err_f:
        proc = subprocess.Popen(
            cmd,
            cwd=str(cwd),
            stdin=subprocess.PIPE if stdin_bytes is not None else subprocess.DEVNULL,
            stdout=out_f,
            stderr=err_f,
            start_new_session=True,
        )
        try:
            proc.communicate(input=stdin_bytes, timeout=timeout_sec)
        except subprocess.TimeoutExpired:
            timed_out = True
            _terminate_group(proc)
        except BaseException:
            _terminate_group(proc)
            raise
    return (proc.returncode if proc.returncode is not None else 124), timed_out


def codex_base_cmd(
    *,
    sandbox: str,
    cwd: Path,
    last_msg: Path,
    resume: str | None = None,
    model: str | None = None,
    deep: bool = False,
    extra_args: list[str] | None = None,
) -> tuple[list[str], str]:
    """Build a standard `codex exec` command without bypassing sandboxing."""
    binary = os.environ.get("KAZIKE_CODEX_BIN", "codex")
    resolved = shutil.which(binary)
    if not resolved and not Path(binary).exists():
        raise FileNotFoundError(
            f"Codex CLI not found: '{binary}'. Install Codex CLI or set KAZIKE_CODEX_BIN."
        )
    profile = os.environ.get("KAZIKE_CODEX_PROFILE")
    chosen_model = model or os.environ.get("KAZIKE_CODEX_MODEL")
    effort = (
        os.environ.get("KAZIKE_CODEX_DEEP_EFFORT", "xhigh")
        if deep
        else os.environ.get("KAZIKE_CODEX_EFFORT", "high")
    )

    base = [resolved or binary]
    if profile:
        base += ["--profile", profile]

    if resume:
        cmd = base + ["exec", "resume", resume, "-c", f'sandbox_mode="{sandbox}"']
    else:
        cmd = base + ["exec", "-C", str(cwd), "-s", sandbox]

    cmd += ["--json", "--skip-git-repo-check", "-o", str(last_msg)]
    if chosen_model:
        cmd += ["-m", chosen_model]
    if effort:
        cmd += ["-c", f'model_reasoning_effort="{effort}"']
    if extra_args:
        cmd += list(extra_args)
    cmd.append("-")

    sig = f"codex/{chosen_model or 'default'}"
    return cmd, sig


def parse_codex_output(raw_path: Path, last_msg_path: Path) -> tuple[str, str | None]:
    """Extract final message and thread_id from Codex JSONL + -o file."""
    final = ""
    sid: str | None = None
    if raw_path.exists():
        for line in raw_path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if not isinstance(ev, dict):
                continue
            ev_type = ev.get("type")
            if ev_type == "thread.started" and ev.get("thread_id"):
                sid = str(ev["thread_id"])
            elif ev_type == "item.completed":
                item = ev.get("item") or {}
                if item.get("type") == "agent_message" and item.get("text"):
                    final = str(item["text"])
    if last_msg_path.exists() and last_msg_path.stat().st_size > 0:
        final = last_msg_path.read_text(encoding="utf-8", errors="replace")
    return final, sid


def usage(raw_path: Path) -> dict[str, int]:
    """Aggregate token usage from Codex / Gemini / Antigravity JSONL event logs."""
    tot: dict[str, int] = {}
    if not raw_path.exists():
        return tot
    for line in raw_path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if not isinstance(ev, dict):
            continue
        u = None
        if ev.get("type") == "turn.completed":
            u = ev.get("usage")
        elif ev.get("event") == "result":
            u = (ev.get("result") or {}).get("usage")
        elif ev.get("type") == "result":
            u = ev.get("stats") or ev.get("usage")
        if isinstance(u, dict):
            for k, v in u.items():
                if isinstance(v, (int, float)):
                    tot[k] = tot.get(k, 0) + int(v)
    return tot


def fmt_usage(u: dict[str, int]) -> str:
    keys = [
        ("input_tokens", "input"),
        ("cached_input_tokens", "cached"),
        ("cache_read_tokens", "cache_read"),
        ("output_tokens", "output"),
        ("thinking_tokens", "thinking"),
        ("reasoning_output_tokens", "reasoning"),
    ]
    parts = [f"{label} {u[k]:,}" for k, label in keys if u.get(k)]
    return ", ".join(parts) if parts else "usage n/a"


def fingerprint(d: Path, ignore_paths: set[Path] | None = None) -> dict[str, tuple[int, int]]:
    """Best-effort snapshot of (size, mtime_ns) under d (skips .git, deps, and ignored roots)."""
    skip_dirs = {".git", "node_modules", ".venv", "__pycache__", ".kazike-runs"}
    ignored = {p.resolve() for p in (ignore_paths or set())}
    out: dict[str, tuple[int, int]] = {}
    for root, dirs, files in os.walk(d):
        root_p = Path(root).resolve()
        if any(root_p == ig or ig in root_p.parents for ig in ignored):
            dirs[:] = []
            continue
        dirs[:] = [
            x for x in dirs
            if x not in skip_dirs and (root_p / x).resolve() not in ignored
        ]
        for fname in files:
            p = Path(root) / fname
            try:
                st = p.lstat()
            except OSError:
                continue
            out[str(p.relative_to(d))] = (st.st_size, st.st_mtime_ns)
    return out


def changed(before: dict[str, tuple[int, int]], after: dict[str, tuple[int, int]]) -> list[str]:
    return sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))


class Timer:
    def __enter__(self) -> "Timer":
        self.t = time.monotonic()
        self.secs = 0.0
        return self

    def __exit__(self, *_: object) -> None:
        self.secs = time.monotonic() - self.t

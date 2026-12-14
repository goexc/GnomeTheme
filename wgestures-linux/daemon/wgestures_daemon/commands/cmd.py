"""CmdCommand: execute shell script with 6 WG_* env vars, comment summary, and auto cwd."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
from typing import Any, Callable

from ..i18n import DEFAULT_LANGUAGE, tr
from .base import AbstractCommand, CommandResult, GestureContext

_SHELL_NAMES: frozenset[str] = frozenset({"bash", "zsh", "fish", "sh", "dash", "ksh", "tcsh", "csh"})

ProcessSpawner = Callable[[list[str], str, dict[str, str]], bool]


def extract_cmd_description(code: str) -> str:
    """Extract summary from first non-empty comment line ('# ...' or ':: ...')."""
    for raw_line in code.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#!"):
            continue
        if line.startswith("#"):
            summary = line.lstrip("#").strip()
            if summary:
                return summary
            continue
        if line.startswith("::"):
            summary = line[2:].strip()
            if summary:
                return summary
            continue
        return line[:40]
    return ""


def _read_child_pids(pid: int, proc_root: Path = Path("/proc")) -> list[int]:
    children: list[int] = []
    task_dir = proc_root / str(pid) / "task"
    try:
        for tid_entry in task_dir.iterdir():
            ch_file = tid_entry / "children"
            try:
                text = ch_file.read_text(encoding="utf-8", errors="ignore").strip()
            except OSError:
                continue
            for tok in text.split():
                try:
                    children.append(int(tok))
                except ValueError:
                    pass
    except OSError:
        pass
    return children


def _read_proc_comm(pid: int, proc_root: Path = Path("/proc")) -> str:
    try:
        return (proc_root / str(pid) / "comm").read_text(encoding="utf-8", errors="ignore").strip().lower()
    except OSError:
        return ""


def _read_proc_cwd(pid: int, proc_root: Path = Path("/proc")) -> str | None:
    try:
        target = os.readlink(proc_root / str(pid) / "cwd")
        if target and os.path.isdir(target):
            return target
    except OSError:
        pass
    return None


def resolve_working_directory(pid: int, proc_root: Path = Path("/proc")) -> str:
    """Resolve target app cwd: prefer terminal child shell cwd, then /proc/<pid>/cwd, else $HOME."""
    home = os.path.expanduser("~")
    if pid <= 0 or not proc_root.exists():
        return home

    # BFS descendants (bounded depth=4) to locate an active child shell (e.g. inside Ptyxis/Terminal)
    shell_candidates: list[int] = []
    other_children: list[int] = []
    visited: set[int] = {pid}
    frontier: list[tuple[int, int]] = [(pid, 0)]

    while frontier:
        cur_pid, depth = frontier.pop(0)
        if depth >= 4:
            continue
        for child in _read_child_pids(cur_pid, proc_root=proc_root):
            if child in visited:
                continue
            visited.add(child)
            comm = _read_proc_comm(child, proc_root=proc_root)
            if comm in _SHELL_NAMES:
                shell_candidates.append(child)
            else:
                other_children.append(child)
            frontier.append((child, depth + 1))

    # Prefer deepest shell child first, then other children, then target process itself
    for candidate in reversed(shell_candidates):
        cwd = _read_proc_cwd(candidate, proc_root=proc_root)
        if cwd:
            return cwd

    for candidate in reversed(other_children):
        cwd = _read_proc_cwd(candidate, proc_root=proc_root)
        if cwd:
            return cwd

    direct = _read_proc_cwd(pid, proc_root=proc_root)
    return direct or home


def build_wg_env(ctx: GestureContext, base_env: dict[str, str] | None = None) -> dict[str, str]:
    """Build environment dict containing the 6 required WG_* variables (FEATURE_SPEC §4.1)."""
    env = dict(os.environ if base_env is None else base_env)
    env["WG_PROCID"] = str(int(ctx.window.pid))
    env["WG_WINID"] = str(int(ctx.window.win_id))
    env["WG_STARTPOINT_X"] = str(int(ctx.start_x))
    env["WG_STARTPOINT_Y"] = str(int(ctx.start_y))
    env["WG_ENDPOINT_X"] = str(int(ctx.end_x))
    env["WG_ENDPOINT_Y"] = str(int(ctx.end_y))
    return env


def build_terminal_argv(
    code: str,
    cwd: str,
    wg_env: dict[str, str] | None = None,
) -> list[str]:
    """Build command line to run a bash script inside an interactive terminal window.

    Explicitly wraps the inner shell with `env WG_...` so single-instance D-Bus terminals
    such as ptyxis and gnome-terminal preserve all 6 WG_* gesture variables.
    """
    wrapped = f"{code}\necho ''\nread -n 1 -s -r -p 'Press any key to close...'"
    inner_cmd: list[str] = ["/bin/bash", "-c", wrapped]
    if wg_env:
        wg_pairs = [
            f"{k}={wg_env[k]}"
            for k in sorted(wg_env)
            if k.startswith("WG_")
        ]
        if wg_pairs:
            inner_cmd = ["env", *wg_pairs, *inner_cmd]

    if shutil.which("ptyxis"):
        return ["ptyxis", f"--working-directory={cwd}", "--", *inner_cmd]
    if shutil.which("gnome-terminal"):
        return ["gnome-terminal", f"--working-directory={cwd}", "--", *inner_cmd]
    if shutil.which("kgx"):
        return ["kgx", "--working-directory", cwd, "--", *inner_cmd]
    if shutil.which("konsole"):
        return ["konsole", "--workdir", cwd, "-e", *inner_cmd]
    if shutil.which("xfce4-terminal"):
        return ["xfce4-terminal", f"--working-directory={cwd}", "-x", *inner_cmd]
    if shutil.which("xterm"):
        return ["xterm", "-e", *inner_cmd]
    return ["/bin/bash", "-c", code]


def _default_spawn(argv: list[str], cwd: str, env: dict[str, str]) -> bool:
    try:
        subprocess.Popen(argv, cwd=cwd, env=env, start_new_session=True)
        return True
    except OSError:
        return False


class CmdCommand(AbstractCommand):
    """Contract 4.3 'cmd' command (FEATURE_SPEC §4.1)."""

    COMMAND_TYPE = "cmd"
    auto_activate_target = False

    def __init__(
        self,
        code: str = "",
        show_window: bool = False,
        auto_working_dir: bool = False,
        *,
        spawner: ProcessSpawner | None = None,
    ) -> None:
        self.code = str(code)
        self.show_window = bool(show_window)
        self.auto_working_dir = bool(auto_working_dir)
        self._spawner: ProcessSpawner = spawner or _default_spawn

    def execute(self, ctx: GestureContext) -> CommandResult:
        if not self.code.strip():
            return CommandResult(ok=False, error="Empty command script")

        env = build_wg_env(ctx)
        cwd = resolve_working_directory(ctx.window.pid) if self.auto_working_dir else os.path.expanduser("~")
        if not os.path.isdir(cwd):
            cwd = os.path.expanduser("~")

        if self.show_window:
            argv = build_terminal_argv(self.code, cwd, wg_env=env)
        else:
            argv = ["/bin/bash", "-c", self.code]

        ok = bool(self._spawner(argv, cwd, env))
        return CommandResult(ok=ok, error="" if ok else "Failed to spawn shell command")

    def describe(self, lang: str = DEFAULT_LANGUAGE) -> str:
        summary = extract_cmd_description(self.code) or "-"
        return tr("cmd.cmd.desc", lang, summary=summary)

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.COMMAND_TYPE,
            "code": self.code,
            "show_window": self.show_window,
            "auto_working_dir": self.auto_working_dir,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CmdCommand:
        return cls(
            code=str(data.get("code", "")),
            show_window=bool(data.get("show_window", False)),
            auto_working_dir=bool(data.get("auto_working_dir", False)),
        )

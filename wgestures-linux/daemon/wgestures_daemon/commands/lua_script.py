"""ScriptCommand: persistent Lua 5.4 script executor with 3 modifier lifecycle hooks."""

from __future__ import annotations

import logging
import subprocess
import threading
from typing import Any

from ..i18n import DEFAULT_LANGUAGE, tr
from ..lua_runtime import (
    DEFAULT_TIMEOUT_SEC,
    LuaHostBridge,
    LuaRuntimeError,
    LuaRuntimeUnavailableError,
    LuaSandbox,
    LuaTimeoutError,
)
from .base import AbstractCommand, CommandResult, GestureContext
from .hotkey import HotKeyCommand
from .send_text import SendTextCommand

logger = logging.getLogger(__name__)


class ScriptCommand(AbstractCommand):
    """Contract 4.3 'lua_script' command (FEATURE_SPEC §4.1)."""

    COMMAND_TYPE = "lua_script"
    auto_activate_target = True

    def __init__(
        self,
        init_script: str = "",
        script: str = "",
        handle_modifiers: bool = False,
        on_recognized: str = "",
        on_modifier: str = "",
        on_ended: str = "",
        *,
        timeout_sec: float = DEFAULT_TIMEOUT_SEC,
    ) -> None:
        self.init_script = str(init_script)
        self.script = str(script)
        self.handle_modifiers = bool(handle_modifiers)
        self.on_recognized_code = str(on_recognized)
        self.on_modifier_code = str(on_modifier)
        self.on_ended_code = str(on_ended)
        self.timeout_sec = max(0.05, float(timeout_sec))

        self._lock = threading.Lock()
        self._sandbox: LuaSandbox | None = None
        self._initialized: bool = False

    @property
    def handles_modifiers(self) -> bool:
        return self.handle_modifiers

    def _build_context_dict(self, ctx: GestureContext, modifier: int | None = None) -> dict[str, Any]:
        return {
            "StartX": int(ctx.start_x),
            "StartY": int(ctx.start_y),
            "EndX": int(ctx.end_x),
            "EndY": int(ctx.end_y),
            "ProcId": int(ctx.window.pid),
            "WinId": int(ctx.window.win_id),
            "AppId": ctx.window.app_id,
            "Title": ctx.window.title,
            "GestureButton": int(ctx.gesture_button),
            "Modifier": int(ctx.modifier if modifier is None else modifier),
        }

    def _build_bridge(self, ctx: GestureContext) -> LuaHostBridge:
        def _send_keys(seq: str) -> None:
            SendTextCommand(text=seq).execute(ctx)

        def _hotkey(mods: list[str], keys: list[str]) -> None:
            HotKeyCommand(mods=mods, keys=keys).execute(ctx)

        def _window_action(op: str) -> bool:
            win_id = ctx.window.win_id
            if win_id <= 0:
                win_id = ctx.services.shell.get_focused_context().win_id
            if win_id <= 0:
                return False
            return bool(ctx.services.shell.window_action(win_id, op))

        def _exec_cmd(cmd: str) -> int:
            try:
                subprocess.Popen(["/bin/bash", "-c", cmd], start_new_session=True)
                return 0
            except OSError:
                return -1

        return LuaHostBridge(
            send_keys=_send_keys,
            hotkey=_hotkey,
            window_action=_window_action,
            exec_cmd=_exec_cmd,
            get_clipboard=lambda: str(ctx.services.shell.get_clipboard_text() or ""),
            set_clipboard=lambda s: bool(ctx.services.shell.set_clipboard_text(s)),
            report_status=ctx.report_status,
            activate_target_window=ctx.activate_target_window,
        )

    def _ensure_sandbox(self, ctx: GestureContext, bridge: LuaHostBridge) -> LuaSandbox:
        with self._lock:
            if self._sandbox is None:
                self._sandbox = LuaSandbox(timeout_sec=self.timeout_sec)
                self._initialized = False
            sandbox = self._sandbox
            need_init = not self._initialized

        if need_init:
            if self.init_script.strip():
                sandbox.execute(
                    self.init_script,
                    chunk_name="=init_script",
                    context=self._build_context_dict(ctx),
                    bridge=bridge,
                    timeout_sec=self.timeout_sec,
                )
            with self._lock:
                self._initialized = True
        return sandbox

    def _run_chunk(
        self,
        code: str,
        chunk_name: str,
        ctx: GestureContext,
        modifier: int | None = None,
    ) -> CommandResult:
        if not code.strip():
            return CommandResult(ok=True)
        bridge = self._build_bridge(ctx)
        lang = ctx.services.language
        try:
            sandbox = self._ensure_sandbox(ctx, bridge)
            res = sandbox.execute(
                code,
                chunk_name=chunk_name,
                context=self._build_context_dict(ctx, modifier=modifier),
                bridge=bridge,
                timeout_sec=self.timeout_sec,
            )
            return CommandResult(ok=True, message="" if res is None else str(res))
        except LuaRuntimeUnavailableError as exc:
            msg = tr("status.lua_unavailable", lang)
            logger.error("%s: %s", msg, exc)
            ctx.report_status(msg)
            return CommandResult(ok=False, error=str(exc))
        except LuaTimeoutError as exc:
            msg = tr("status.lua_timeout", lang)
            logger.warning("%s: %s", msg, exc)
            ctx.report_status(msg)
            return CommandResult(ok=False, error=str(exc))
        except LuaRuntimeError as exc:
            logger.warning("Lua script error (%s): %s", chunk_name, exc)
            return CommandResult(ok=False, error=str(exc))

    def execute(self, ctx: GestureContext) -> CommandResult:
        return self._run_chunk(self.script, "=script", ctx)

    def on_recognized(self, ctx: GestureContext) -> CommandResult:
        code = self.on_recognized_code if self.on_recognized_code.strip() else self.script
        return self._run_chunk(code, "=on_recognized", ctx)

    def on_modifier(self, modifier: int, ctx: GestureContext) -> CommandResult:
        return self._run_chunk(self.on_modifier_code, "=on_modifier", ctx, modifier=modifier)

    def on_ended(self, ctx: GestureContext) -> CommandResult:
        return self._run_chunk(self.on_ended_code, "=on_ended", ctx)

    def close(self) -> None:
        with self._lock:
            if self._sandbox is not None:
                self._sandbox.close()
                self._sandbox = None
                self._initialized = False

    def describe(self, lang: str = DEFAULT_LANGUAGE) -> str:
        return tr("cmd.lua_script.desc", lang)

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.COMMAND_TYPE,
            "init_script": self.init_script,
            "script": self.script,
            "handle_modifiers": self.handle_modifiers,
            "on_recognized": self.on_recognized_code,
            "on_modifier": self.on_modifier_code,
            "on_ended": self.on_ended_code,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ScriptCommand:
        return cls(
            init_script=str(data.get("init_script", "")),
            script=str(data.get("script", "")),
            handle_modifiers=bool(data.get("handle_modifiers", False)),
            on_recognized=str(data.get("on_recognized", "")),
            on_modifier=str(data.get("on_modifier", "")),
            on_ended=str(data.get("on_ended", "")),
        )

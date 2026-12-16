"""Main GLib.MainLoop coordinator for wgestures-daemon.

Connects to wgestures-inputd (Contract 1) and org.wgestures.ShellBridge (Contract 2),
exports org.wgestures.Daemon (Contract 3), monitors GNOME ScreenSaver lock state,
drives GestureParser & ContextMatcher, and executes all 12 commands off the main loop.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import logging
import os
from pathlib import Path
import shutil
import signal
import subprocess
import threading
import time
from typing import Any, Callable

try:
    from gi.repository import Gio, GLib  # type: ignore[import-not-found]
except Exception:  # pragma: no cover - optional on non-Linux dev hosts
    Gio = None  # type: ignore[assignment]
    GLib = None  # type: ignore[assignment]

from . import __version__
from .commands.base import AbstractCommand, CommandResult, GestureContext
from .commands.registry import create_command
from .config import ConfigStore
from .context_matcher import ContextMatcher, WindowContext
from .gesture_model import Gesture, GestureIntent
from .gesture_parser import GestureParser, GestureParserCallbacks, GestureSessionInfo
from .inputd_client import HEARTBEAT_INTERVAL_MS, InputdClient
from .shell_client import (
    HOT_PATH_DBUS_TIMEOUT_MS,
    ShellBridgeClient,
    create_default_shell_client,
)

logger = logging.getLogger(__name__)

DAEMON_BUS_NAME = "org.wgestures.Daemon"
DAEMON_OBJECT_PATH = "/org/wgestures/Daemon"
DAEMON_INTERFACE_NAME = "org.wgestures.Daemon"

UI_BUS_NAME = "org.wgestures.Settings"

DAEMON_DBUS_XML = """
<node>
  <interface name="org.wgestures.Daemon">
    <method name="GetStatus">
      <arg type="s" name="json" direction="out"/>
    </method>
    <method name="SetPaused">
      <arg type="b" name="paused" direction="in"/>
      <arg type="b" name="ok" direction="out"/>
    </method>
    <method name="ReloadConfig">
      <arg type="b" name="ok" direction="out"/>
      <arg type="s" name="err" direction="out"/>
    </method>
    <method name="StartCaptureMode">
      <arg type="b" name="ok" direction="out"/>
    </method>
    <method name="StopCaptureMode">
      <arg type="b" name="ok" direction="out"/>
    </method>
    <method name="ResetDefaultGestures">
      <arg type="b" name="ok" direction="out"/>
    </method>
    <method name="TestCommand">
      <arg type="s" name="cmd_json" direction="in"/>
      <arg type="b" name="ok" direction="out"/>
      <arg type="s" name="err" direction="out"/>
    </method>
    <method name="OpenSettings">
      <arg type="b" name="ok" direction="out"/>
    </method>
    <method name="OpenQuickStart">
      <arg type="b" name="ok" direction="out"/>
    </method>
    <method name="Quit">
      <arg type="b" name="ok" direction="out"/>
    </method>
    <signal name="StatusChanged">
      <arg type="s" name="json"/>
    </signal>
    <signal name="GestureCaptured">
      <arg type="s" name="gesture_json"/>
    </signal>
    <signal name="ConfigReloaded"/>
    <signal name="OpenSearchBoxRequested">
      <arg type="s" name="engine_name"/>
      <arg type="s" name="url_template"/>
      <arg type="s" name="browser_cmd"/>
    </signal>
  </interface>
</node>
"""

_RECONNECT_BACKOFF_MS: tuple[int, ...] = (250, 500, 1000, 2000, 5000)


def _find_ui_executable() -> str | None:
    found = shutil.which("wgestures-ui")
    if found:
        return found
    repo_candidate = Path(__file__).resolve().parent.parent.parent / "ui" / "bin" / "wgestures-ui"
    if repo_candidate.is_file():
        return str(repo_candidate)
    for sys_path in ("/usr/local/bin/wgestures-ui", "/usr/bin/wgestures-ui"):
        if os.path.isfile(sys_path):
            return sys_path
    return None


def _read_initial_gnome_left_handed() -> bool:
    if Gio is None:
        return False
    try:
        schema_source = Gio.SettingsSchemaSource.get_default()
        if schema_source is None:
            return False
        if schema_source.lookup("org.gnome.desktop.peripherals.mouse", True) is None:
            return False
        settings = Gio.Settings.new("org.gnome.desktop.peripherals.mouse")
        return bool(settings.get_boolean("left-handed"))
    except Exception:
        return False


class _DaemonParserCallbacks(GestureParserCallbacks):
    """Bridges GestureParser hooks to WGesturesDaemon."""

    def __init__(self, daemon: WGesturesDaemon) -> None:
        self._daemon = daemon

    def on_trail_begin(self, options: dict[str, Any]) -> None:
        self._daemon._last_feedback = {
            "color": options.get("color", "#667999"),
            "label": "",
            "mnemonic": "",
            "recognized": False,
            "status_text": "",
            "accent_color": options.get("color", "#27D9F8"),
        }
        self._daemon.shell.begin_trail(options)

    def on_trail_feedback(self, feedback: dict[str, Any]) -> None:
        self._daemon._last_feedback = dict(feedback)
        self._daemon.shell.set_trail_feedback(feedback)

    def on_trail_end(self, fade_out: bool, flash_accent: bool) -> None:
        self._daemon.shell.end_trail(fade_out, flash_accent)

    def on_execute_intent(self, intent: GestureIntent, session: GestureSessionInfo) -> None:
        self._daemon._dispatch_intent(intent, session)

    def on_modifiers_aware_check(self, intent: GestureIntent) -> bool:
        cmd = self._daemon._get_cached_command(f"intent:{intent.id}", intent.command)
        return cmd.handles_modifiers if cmd is not None else False

    def on_modifiers_recognized(self, intent: GestureIntent, session: GestureSessionInfo) -> None:
        self._daemon._dispatch_modifiers_lifecycle("recognized", intent, session, modifier=0)

    def on_modifiers_event(
        self, intent: GestureIntent, modifier: int, session: GestureSessionInfo
    ) -> None:
        self._daemon._dispatch_modifiers_lifecycle("modifier", intent, session, modifier=modifier)

    def on_modifiers_ended(self, intent: GestureIntent, session: GestureSessionInfo) -> None:
        self._daemon._dispatch_modifiers_lifecycle("ended", intent, session, modifier=0)

    def on_gesture_captured(self, gesture: Gesture) -> None:
        self._daemon._emit_gesture_captured(gesture)


class WGesturesDaemon:
    """Core WGestures daemon implementing DaemonServices + org.wgestures.Daemon."""

    def __init__(
        self,
        *,
        config_dir: str | os.PathLike[str] | None = None,
        inputd_client: InputdClient | None = None,
        shell_client: ShellBridgeClient | None = None,
        synchronous_commands: bool = False,
        enable_dbus: bool = True,
    ) -> None:
        self.store = ConfigStore(config_dir=config_dir)
        self.config, self.gestures = self.store.load(create_missing=True)
        self.matcher = ContextMatcher(self.gestures, self.config)

        self._synchronous_commands = bool(synchronous_commands)
        self._enable_dbus = bool(enable_dbus)
        self._state_lock = threading.Lock()
        self._paused: bool = False
        self._screen_locked: bool = False
        self._left_handed: bool = _read_initial_gnome_left_handed()
        self._active_context: WindowContext = WindowContext()
        self._last_feedback: dict[str, Any] = {}
        self._running: bool = False

        # Persistent command cache (preserves Lua 5.4 states per intent across invocations)
        self._command_cache: dict[str, AbstractCommand] = {}
        self._cmd_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="wg-cmd")
        self._mod_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="wg-mod")

        # Sub-layer clients
        self._inputd: InputdClient = inputd_client or InputdClient()
        self._inputd.on_event = self._on_inputd_event
        self._inputd.on_connection_changed = self._on_inputd_connection_changed

        self._shell: ShellBridgeClient = shell_client or create_default_shell_client()
        self._shell.on_active_context_changed = self._on_active_context_changed
        self._shell.on_stroke_sample = self._on_stroke_sample
        self._shell.on_hot_corner_triggered = self._on_hot_corner_triggered
        self._shell.on_edge_rubbed = self._on_edge_rubbed
        self._shell.on_tray_action = self._on_tray_action
        self._shell.on_left_handed_changed = self._on_left_handed_changed
        self._shell.on_connection_changed = self._on_shell_connection_changed

        # Gesture parser
        self._parser_callbacks = _DaemonParserCallbacks(self)
        self.parser = GestureParser(self.matcher, self.config, callbacks=self._parser_callbacks)

        # GLib / D-Bus runtime handles
        self._mainloop: Any | None = None
        self._bus: Any | None = None
        self._bus_owner_id: int | None = None
        self._dbus_reg_id: int | None = None
        self._screensaver_sub_id: int | None = None
        self._heartbeat_source_id: int | None = None
        self._reconnect_source_id: int | None = None
        self._reconnect_attempt: int = 0
        self._unix_signal_ids: list[int] = []

        # Event observers (used by D-Bus signal emitters & unit tests)
        self.on_status_changed_listeners: list[Callable[[dict[str, Any]], None]] = []
        self.on_gesture_captured_listeners: list[Callable[[dict[str, Any]], None]] = []
        self.on_config_reloaded_listeners: list[Callable[[], None]] = []
        self.on_open_search_box_listeners: list[Callable[[str, str, str], None]] = []

    # --- DaemonServices Protocol Implementation ---

    @property
    def inputd(self) -> InputdClient:
        return self._inputd

    @property
    def shell(self) -> ShellBridgeClient:
        return self._shell

    @property
    def language(self) -> str:
        return str(self.config.get("language", "zh-CN"))

    def is_paused(self) -> bool:
        with self._state_lock:
            return self._paused

    def set_paused(self, paused: bool) -> bool:
        new_val = bool(paused)
        with self._state_lock:
            changed = self._paused != new_val
            self._paused = new_val
        if new_val and self.parser.is_tracking:
            self.parser.abort(fade_out=False)
        self._push_passthrough_state(force=True)
        self._sync_shell_tray_state()
        if changed:
            self._emit_status_changed()
        return True

    def report_status(self, text: str) -> None:
        def _send() -> None:
            fb = dict(self._last_feedback) if self._last_feedback else {
                "color": self.config["view"]["main_path_color"],
                "label": "",
                "mnemonic": "",
                "recognized": True,
                "accent_color": self.config["view"]["main_path_color"],
            }
            fb["status_text"] = str(text)
            self._last_feedback = fb
            self._shell.set_trail_feedback(fb)

        self._schedule_main(_send)

    def emit_open_search_box(self, engine_name: str, url_template: str, browser_cmd: str) -> None:
        def _emit() -> None:
            self._emit_dbus_signal(
                "OpenSearchBoxRequested",
                "(sss)",
                (str(engine_name), str(url_template), str(browser_cmd)),
            )
            for cb in list(self.on_open_search_box_listeners):
                try:
                    cb(engine_name, url_template, browser_cmd)
                except Exception:
                    logger.exception("Error in OpenSearchBox listener")
            # If settings UI process is not running on Session Bus, spawn SearchBox directly
            if self._enable_dbus and not self._is_ui_running_on_bus():
                self._spawn_ui([
                    "--search-box",
                    "--engine", str(engine_name),
                    "--url-template", str(url_template),
                    "--browser-cmd", str(browser_cmd),
                ])

        self._schedule_main(_emit)

    def activate_window(self, win_id: int) -> bool:
        if win_id <= 0:
            return False
        return bool(self._shell.window_action(int(win_id), "activate"))

    # --- Thread Marshaling ---

    def _schedule_main(self, fn: Callable[[], None]) -> None:
        if (
            self._mainloop is not None
            and GLib is not None
            and threading.current_thread() is not threading.main_thread()
        ):
            def _wrapper() -> bool:
                try:
                    fn()
                except Exception:
                    logger.exception("Error in scheduled main-loop callback")
                return False

            GLib.idle_add(_wrapper)
        else:
            fn()

    # --- Lifecycle ---

    def start(self) -> None:
        """Initialize sub-clients, D-Bus service, lock watcher, and timers (non-blocking)."""
        if self._running:
            return
        self._running = True
        self._shell.start()

        if self._enable_dbus and Gio is not None and GLib is not None:
            self._setup_dbus()
            self._setup_screensaver_watch()

        self._connect_inputd_or_schedule()

        if GLib is not None and self._mainloop is not None:
            self._heartbeat_source_id = GLib.timeout_add(
                HEARTBEAT_INTERVAL_MS, self._on_heartbeat_tick
            )

        if self._shell.is_connected:
            self._sync_shell_all()

    def run_forever(self) -> None:
        """Start daemon and block inside GLib.MainLoop until Quit/SIGTERM/SIGINT."""
        if GLib is None:
            raise RuntimeError("PyGObject GLib is required to run the main loop")
        self._mainloop = GLib.MainLoop()
        self._install_unix_signals()
        self.start()
        try:
            self._mainloop.run()
        finally:
            self.shutdown()

    def _install_unix_signals(self) -> None:
        if GLib is None or not hasattr(GLib, "unix_signal_add"):
            return
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                hid = GLib.unix_signal_add(
                    GLib.PRIORITY_DEFAULT, sig, self._on_unix_signal, sig
                )
                self._unix_signal_ids.append(hid)
            except Exception:
                pass

    def _on_unix_signal(self, sig: int) -> bool:
        logger.info("Received signal %s; shutting down wgestures-daemon cleanly", sig)
        self.quit()
        # Keep source attached until shutdown() removes all IDs cleanly (avoids GLib double-remove warning)
        return True

    def shutdown(self) -> None:
        """Gracefully release all resources, Lua states, sockets, and D-Bus bindings."""
        if not self._running and self._mainloop is None:
            return
        self._running = False

        try:
            self.parser.abort(fade_out=False)
        except Exception:
            pass

        if GLib is not None:
            for sid in self._unix_signal_ids:
                GLib.source_remove(sid)
            self._unix_signal_ids.clear()
            if self._heartbeat_source_id is not None:
                GLib.source_remove(self._heartbeat_source_id)
                self._heartbeat_source_id = None
            if self._reconnect_source_id is not None:
                GLib.source_remove(self._reconnect_source_id)
                self._reconnect_source_id = None

        # Ensure inputd receives safe passthrough before disconnecting
        if self._inputd.is_connected:
            try:
                self._inputd.send_state(paused=False, passthrough=True, reason="paused", force=True)
            except Exception:
                pass
            self._inputd.disconnect()

        self._shell.stop()
        self._teardown_dbus()
        self._close_command_cache()
        self._mod_executor.shutdown(wait=False)
        self._cmd_executor.shutdown(wait=False)
        self._mainloop = None

    # --- Command Cache & Execution ---

    def _close_command_cache(self) -> None:
        for cmd in self._command_cache.values():
            try:
                cmd.close()
            except Exception:
                logger.exception("Failed to close cached command %s", cmd.COMMAND_TYPE)
        self._command_cache.clear()

    def _get_cached_command(self, cache_key: str, cmd_data: dict[str, Any]) -> AbstractCommand | None:
        existing = self._command_cache.get(cache_key)
        if existing is not None:
            return existing
        try:
            cmd = create_command(cmd_data)
        except Exception as exc:
            logger.warning("Invalid command payload for %s: %s", cache_key, exc)
            return None
        self._command_cache[cache_key] = cmd
        return cmd

    def _make_gesture_context(self, session: GestureSessionInfo, modifier: int | None = None) -> GestureContext:
        return GestureContext(
            services=self,
            window=session.window,
            start_x=session.start_x,
            start_y=session.start_y,
            end_x=session.end_x,
            end_y=session.end_y,
            gesture_button=session.button,
            gesture_dirs=session.dirs,
            modifier=session.modifier if modifier is None else int(modifier),
        )

    def _maybe_activate_target(self, cmd: AbstractCommand, gctx: GestureContext) -> None:
        if not self.config.get("prefer_cursor_window", True):
            return
        if not cmd.auto_activate_target:
            return
        win = gctx.window
        if win.win_id <= 0 or win.is_desktop:
            return
        if win.win_id != self._active_context.win_id:
            if self._shell.window_action(win.win_id, "activate"):
                if not self._synchronous_commands:
                    time.sleep(0.015)

    def _execute_command_worker(self, cmd: AbstractCommand, gctx: GestureContext) -> CommandResult:
        try:
            self._maybe_activate_target(cmd, gctx)
            res = cmd.execute(gctx)
            if not res.ok and res.error:
                logger.warning("Command %s failed: %s", cmd.COMMAND_TYPE, res.error)
            return res
        except Exception as exc:
            logger.exception("Unhandled error in command %s", cmd.COMMAND_TYPE)
            return CommandResult(ok=False, error=str(exc))

    def _dispatch_intent(self, intent: GestureIntent, session: GestureSessionInfo) -> None:
        cmd = self._get_cached_command(f"intent:{intent.id}", intent.command)
        if cmd is None:
            return
        gctx = self._make_gesture_context(session)
        if self._synchronous_commands:
            self._execute_command_worker(cmd, gctx)
        else:
            self._cmd_executor.submit(self._execute_command_worker, cmd, gctx)

    def _dispatch_modifiers_lifecycle(
        self,
        phase: str,
        intent: GestureIntent,
        session: GestureSessionInfo,
        *,
        modifier: int = 0,
    ) -> None:
        cmd = self._get_cached_command(f"intent:{intent.id}", intent.command)
        if cmd is None:
            return
        gctx = self._make_gesture_context(session, modifier=modifier)

        def _task() -> None:
            try:
                if phase == "recognized":
                    self._maybe_activate_target(cmd, gctx)
                    cmd.on_recognized(gctx)
                elif phase == "modifier":
                    cmd.on_modifier(modifier, gctx)
                elif phase == "ended":
                    cmd.on_ended(gctx)
            except Exception:
                logger.exception("Error in ModifiersAware phase=%s cmd=%s", phase, cmd.COMMAND_TYPE)

        if self._synchronous_commands:
            _task()
        else:
            self._mod_executor.submit(_task)

    def _dispatch_zone_command(self, zone_key: str, cmd_data: dict[str, Any] | None) -> None:
        if not isinstance(cmd_data, dict) or cmd_data.get("type", "do_nothing") == "do_nothing":
            return
        if self._screen_locked or self.is_paused() or self.parser.capture_mode:
            return
        cmd = self._get_cached_command(zone_key, cmd_data)
        if cmd is None:
            return
        ctx_win = (
            self._shell.get_focused_context()
            if self._shell.is_connected
            else self._active_context
        )
        gctx = GestureContext(
            services=self,
            window=ctx_win,
            start_x=ctx_win.x,
            start_y=ctx_win.y,
            end_x=ctx_win.x,
            end_y=ctx_win.y,
            gesture_button=0,
        )
        if self._synchronous_commands:
            self._execute_command_worker(cmd, gctx)
        else:
            self._cmd_executor.submit(self._execute_command_worker, cmd, gctx)

    # --- inputd Connection, Heartbeat & Events ---

    def _connect_inputd_or_schedule(self) -> None:
        if not self._running:
            return
        if self._inputd.is_connected:
            return
        if self._inputd.connect():
            self._reconnect_attempt = 0
            self._sync_inputd_config()
            self._push_passthrough_state(force=True)
            return
        self._schedule_inputd_reconnect()

    def _schedule_inputd_reconnect(self) -> None:
        if not self._running or GLib is None or self._mainloop is None:
            return
        if self._reconnect_source_id is not None:
            return
        idx = min(self._reconnect_attempt, len(_RECONNECT_BACKOFF_MS) - 1)
        delay_ms = _RECONNECT_BACKOFF_MS[idx]
        self._reconnect_attempt += 1
        logger.debug("Scheduling inputd reconnect in %dms (attempt %d)", delay_ms, self._reconnect_attempt)
        self._reconnect_source_id = GLib.timeout_add(delay_ms, self._on_reconnect_timer)

    def _on_reconnect_timer(self) -> bool:
        self._reconnect_source_id = None
        self._connect_inputd_or_schedule()
        return False

    def _on_heartbeat_tick(self) -> bool:
        if not self._running:
            return False
        if self._inputd.is_connected:
            self._inputd.send_ping()
        return True

    def _on_inputd_connection_changed(self, connected: bool) -> None:
        logger.info("inputd connection state: %s", "connected" if connected else "disconnected")
        if not connected:
            self.parser.abort(fade_out=False)
            self._schedule_inputd_reconnect()
        self._emit_status_changed()

    def _sync_inputd_config(self) -> None:
        if self._inputd.is_connected:
            cfg_msg = self.store.build_inputd_config(left_handed=self._left_handed)
            self._inputd.send_config(cfg_msg)

    def _push_passthrough_state(self, force: bool = False) -> None:
        paused, passthrough, reason = self.matcher.compute_passthrough_state(
            self._active_context,
            paused=self.is_paused(),
            screen_locked=self._screen_locked,
            capture_mode=self.parser.capture_mode,
        )
        if self._inputd.is_connected:
            self._inputd.send_state(
                paused=paused,
                passthrough=passthrough,
                reason=reason,
                force=force,
            )

    def _resolve_target_context(self) -> WindowContext:
        if not self._shell.is_connected:
            return self._active_context
        t0 = time.monotonic()
        if self.config.get("prefer_cursor_window", True):
            ptr_ctx = self._shell.get_context_at_pointer(timeout_ms=HOT_PATH_DBUS_TIMEOUT_MS)
            if ptr_ctx.win_id > 0 or ptr_ctx.x != 0 or ptr_ctx.y != 0:
                return ptr_ctx
            # On Shell timeout/error, fall back to cached context immediately instead of
            # chaining another blocking D-Bus call that could trip inputd's 500ms watchdog.
            if getattr(self._shell, "last_call_failed", False) or (
                (time.monotonic() - t0) * 1000.0 >= (HOT_PATH_DBUS_TIMEOUT_MS * 0.5)
            ):
                return self._active_context
        foc = self._shell.get_focused_context(timeout_ms=HOT_PATH_DBUS_TIMEOUT_MS)
        if foc.win_id > 0 or foc.app_id:
            return foc
        return self._active_context

    def _on_inputd_event(self, msg: dict[str, Any]) -> None:
        event_type = msg.get("type")
        if event_type == "hello_ack":
            self._sync_inputd_config()
            self._push_passthrough_state(force=True)
            self._emit_status_changed()
            return

        if event_type == "hotkey_pause":
            self.set_paused(not self.is_paused())
            return

        if event_type == "tray_toggle":
            visible = not bool(self.config.get("tray_icon_visible", True))
            self.config["tray_icon_visible"] = visible
            try:
                self.store.save_config(self.config)
            except OSError as exc:
                logger.warning("Failed to persist tray visibility: %s", exc)
            self._sync_shell_tray_state()
            return

        if self._screen_locked:
            if event_type in ("trigger_down", "gesture_start", "modifier"):
                self._inputd.send_gesture_cancel(replay_normal=True)
            if self.parser.is_tracking:
                self.parser.abort(fade_out=False)
            return

        if event_type == "trigger_down":
            btn = int(msg.get("btn", 1))
            target_ctx = self._resolve_target_context()
            if not self.parser.capture_mode:
                _, passthrough, _ = self.matcher.compute_passthrough_state(
                    target_ctx,
                    paused=self.is_paused(),
                    screen_locked=self._screen_locked,
                    capture_mode=False,
                )
                if passthrough:
                    self._inputd.send_gesture_cancel(replay_normal=True)
                    return
            self.parser.on_trigger_down(btn, target_ctx)
        elif event_type == "gesture_start":
            btn = int(msg.get("btn", 1))
            self.parser.on_gesture_start(btn)
        elif event_type == "modifier":
            btn = int(msg.get("btn", 1))
            mod = int(msg.get("mod", 0))
            self.parser.on_modifier(btn, mod)
        elif event_type == "trigger_up":
            btn = int(msg.get("btn", 1))
            was_gesture = bool(msg.get("was_gesture", False))
            self.parser.on_trigger_up(btn, was_gesture)
        elif event_type == "stay_timeout":
            kind = str(msg.get("kind", "initial"))
            self.parser.on_stay_timeout(kind)

    # --- ShellBridge Events ---

    def _sync_shell_tray_state(self) -> None:
        if self._shell.is_connected:
            self._shell.set_tray_state(
                self.is_paused(),
                bool(self.config.get("tray_icon_visible", True)),
                self.language,
            )

    def _sync_shell_all(self) -> None:
        if not self._shell.is_connected:
            return
        self._shell.set_hot_zone_config(self.store.build_hotzone_config())
        self._sync_shell_tray_state()
        self._active_context = self._shell.get_focused_context()
        self._push_passthrough_state(force=True)

    def _on_shell_connection_changed(self, connected: bool) -> None:
        logger.info("ShellBridge connection state: %s", "connected" if connected else "disconnected")
        if connected:
            self._sync_shell_all()
        else:
            self.parser.abort(fade_out=False)
        self._emit_status_changed()

    def _on_active_context_changed(self, ctx: WindowContext) -> None:
        self._active_context = ctx
        self._push_passthrough_state(force=False)

    def _on_stroke_sample(self, x: int, y: int, ts_ms: int) -> None:
        self.parser.on_point(x, y, ts_ms)

    def _on_hot_corner_triggered(self, corner: str, monitor_idx: int) -> None:
        _ = monitor_idx
        if not self.config.get("enable_hot_corners", True):
            return
        cmd_data = self.gestures.get("hot_corners", {}).get(corner)
        self._dispatch_zone_command(f"hot_corner:{corner}", cmd_data)

    def _on_edge_rubbed(self, edge: str, monitor_idx: int) -> None:
        _ = monitor_idx
        if not self.config.get("enable_rub_edges", True):
            return
        cmd_data = self.gestures.get("rub_edges", {}).get(edge)
        self._dispatch_zone_command(f"rub_edge:{edge}", cmd_data)

    def _on_tray_action(self, action: str) -> None:
        if action == "toggle_pause":
            self.set_paused(not self.is_paused())
        elif action == "open_settings":
            self.open_settings()
        elif action == "quick_start":
            self.open_quick_start()
        elif action == "quit":
            self.quit()

    def _on_left_handed_changed(self, left_handed: bool) -> None:
        self._left_handed = bool(left_handed)
        self._sync_inputd_config()

    # --- GNOME ScreenSaver Lock Isolation (CHARTER §4.1) ---

    def _setup_screensaver_watch(self) -> None:
        if self._bus is None or Gio is None:
            return
        try:
            self._screensaver_sub_id = self._bus.signal_subscribe(
                "org.gnome.ScreenSaver",
                "org.gnome.ScreenSaver",
                "ActiveChanged",
                "/org/gnome/ScreenSaver",
                None,
                Gio.DBusSignalFlags.NONE,
                self._on_screensaver_signal,
            )
        except Exception as exc:
            logger.warning("Failed to subscribe to org.gnome.ScreenSaver: %s", exc)

    def _on_screensaver_signal(
        self,
        connection: Any,
        sender_name: str,
        object_path: str,
        interface_name: str,
        signal_name: str,
        parameters: Any,
    ) -> None:
        _ = (connection, sender_name, object_path, interface_name, signal_name)
        try:
            args = parameters.unpack()
            if args:
                self.on_screen_lock_changed(bool(args[0]))
        except Exception as exc:
            logger.warning("Failed to unpack ScreenSaver ActiveChanged: %s", exc)

    def on_screen_lock_changed(self, locked: bool) -> None:
        """Public handler (also directly testable) for screen lock state transitions."""
        self._screen_locked = bool(locked)
        if self._screen_locked:
            self.parser.abort(fade_out=False)
        self._push_passthrough_state(force=True)
        self._emit_status_changed()

    # --- Contract 3 Public API (org.wgestures.Daemon Methods) ---

    def get_status(self) -> dict[str, Any]:
        active_app = (
            self._active_context.app_id
            or self._active_context.wm_class
            or self._active_context.display_name
            or ""
        )
        return {
            "paused": self.is_paused(),
            "inputd_connected": self._inputd.is_connected,
            "shell_connected": self._shell.is_connected,
            "version": __version__,
            "active_app": active_app,
            "devices": self._inputd.devices,
        }

    def reload_config(self) -> tuple[bool, str]:
        try:
            self.config, self.gestures = self.store.load(create_missing=True)
            self.matcher.reload(self.gestures, self.config)
            self.parser.update_config(self.config)
            self._close_command_cache()
            self._sync_inputd_config()
            self._push_passthrough_state(force=True)
            self._sync_shell_all()
            self._emit_config_reloaded()
            return (True, "")
        except Exception as exc:
            logger.exception("ReloadConfig failed")
            return (False, str(exc))

    def start_capture_mode(self) -> bool:
        self.parser.set_capture_mode(True)
        self._push_passthrough_state(force=True)
        return True

    def stop_capture_mode(self) -> bool:
        self.parser.set_capture_mode(False)
        self._push_passthrough_state(force=True)
        return True

    def reset_default_gestures(self) -> bool:
        self.store.reset_default_gestures()
        ok, _ = self.reload_config()
        return ok

    def test_command(self, cmd_json: str) -> tuple[bool, str]:
        try:
            data = json.loads(cmd_json)
            cmd = create_command(data)
        except Exception as exc:
            return (False, str(exc))

        ctx_win = (
            self._shell.get_focused_context()
            if self._shell.is_connected
            else self._active_context
        )
        gctx = GestureContext(
            services=self,
            window=ctx_win,
            start_x=ctx_win.x,
            start_y=ctx_win.y,
            end_x=ctx_win.x,
            end_y=ctx_win.y,
            gesture_button=1,
        )

        def _run_and_close() -> CommandResult:
            try:
                return self._execute_command_worker(cmd, gctx)
            finally:
                cmd.close()

        if self._synchronous_commands:
            res = _run_and_close()
            return (res.ok, res.error)

        self._cmd_executor.submit(_run_and_close)
        return (True, "")

    def _spawn_ui(self, extra_args: list[str]) -> bool:
        exe = _find_ui_executable()
        if not exe:
            logger.warning("wgestures-ui executable not found")
            return False
        try:
            subprocess.Popen([exe, *extra_args], start_new_session=True)
            return True
        except OSError as exc:
            logger.warning("Failed to launch wgestures-ui %s: %s", extra_args, exc)
            return False

    def open_settings(self) -> bool:
        return self._spawn_ui(["--settings"])

    def open_quick_start(self) -> bool:
        return self._spawn_ui(["--quickstart"])

    def quit(self) -> bool:
        if self._mainloop is not None and GLib is not None:
            GLib.idle_add(self._quit_mainloop)
        else:
            self.shutdown()
        return True

    def _quit_mainloop(self) -> bool:
        if self._mainloop is not None and self._mainloop.is_running():
            self._mainloop.quit()
        return False

    # --- Contract 3 D-Bus Export & Signals ---

    def _setup_dbus(self) -> None:
        assert Gio is not None and GLib is not None
        self._bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        node_info = Gio.DBusNodeInfo.new_for_xml(DAEMON_DBUS_XML)
        self._dbus_reg_id = self._bus.register_object(
            DAEMON_OBJECT_PATH,
            node_info.interfaces[0],
            self._on_dbus_method_call,
            None,
            None,
        )
        self._bus_owner_id = Gio.bus_own_name_on_connection(
            self._bus,
            DAEMON_BUS_NAME,
            Gio.BusNameOwnerFlags.REPLACE | Gio.BusNameOwnerFlags.ALLOW_REPLACEMENT,
            None,
            self._on_name_lost,
        )

    def _teardown_dbus(self) -> None:
        if self._bus is not None:
            if self._screensaver_sub_id is not None:
                try:
                    self._bus.signal_unsubscribe(self._screensaver_sub_id)
                except Exception:
                    pass
                self._screensaver_sub_id = None
            if self._dbus_reg_id is not None:
                try:
                    self._bus.unregister_object(self._dbus_reg_id)
                except Exception:
                    pass
                self._dbus_reg_id = None
        if self._bus_owner_id is not None and Gio is not None:
            try:
                Gio.bus_unown_name(self._bus_owner_id)
            except Exception:
                pass
            self._bus_owner_id = None
        self._bus = None

    def _on_name_lost(self, connection: Any, name: str) -> None:
        _ = connection
        logger.warning("Lost D-Bus name %s; exiting daemon", name)
        self.quit()

    def _is_ui_running_on_bus(self) -> bool:
        if self._bus is None or Gio is None or GLib is None:
            return False
        try:
            res = self._bus.call_sync(
                "org.freedesktop.DBus",
                "/org/freedesktop/DBus",
                "org.freedesktop.DBus",
                "NameHasOwner",
                GLib.Variant("(s)", (UI_BUS_NAME,)),
                GLib.VariantType("(b)"),
                Gio.DBusCallFlags.NONE,
                500,
                None,
            )
            return bool(res.unpack()[0])
        except Exception:
            return False

    def _on_dbus_method_call(
        self,
        connection: Any,
        sender: str,
        object_path: str,
        interface_name: str,
        method_name: str,
        parameters: Any,
        invocation: Any,
    ) -> None:
        _ = (connection, sender, object_path, interface_name)
        assert GLib is not None
        try:
            args = parameters.unpack() if parameters is not None else ()
            if method_name == "GetStatus":
                payload = json.dumps(self.get_status(), ensure_ascii=False)
                invocation.return_value(GLib.Variant("(s)", (payload,)))
            elif method_name == "SetPaused":
                ok = self.set_paused(bool(args[0]))
                invocation.return_value(GLib.Variant("(b)", (ok,)))
            elif method_name == "ReloadConfig":
                ok, err = self.reload_config()
                invocation.return_value(GLib.Variant("(bs)", (ok, err)))
            elif method_name == "StartCaptureMode":
                ok = self.start_capture_mode()
                invocation.return_value(GLib.Variant("(b)", (ok,)))
            elif method_name == "StopCaptureMode":
                ok = self.stop_capture_mode()
                invocation.return_value(GLib.Variant("(b)", (ok,)))
            elif method_name == "ResetDefaultGestures":
                ok = self.reset_default_gestures()
                invocation.return_value(GLib.Variant("(b)", (ok,)))
            elif method_name == "TestCommand":
                ok, err = self.test_command(str(args[0]))
                invocation.return_value(GLib.Variant("(bs)", (ok, err)))
            elif method_name == "OpenSettings":
                ok = self.open_settings()
                invocation.return_value(GLib.Variant("(b)", (ok,)))
            elif method_name == "OpenQuickStart":
                ok = self.open_quick_start()
                invocation.return_value(GLib.Variant("(b)", (ok,)))
            elif method_name == "Quit":
                ok = self.quit()
                invocation.return_value(GLib.Variant("(b)", (ok,)))
            else:
                invocation.return_dbus_error(
                    "org.freedesktop.DBus.Error.UnknownMethod",
                    f"Unknown method: {method_name}",
                )
        except Exception as exc:
            logger.exception("Error handling D-Bus method %s", method_name)
            invocation.return_dbus_error("org.wgestures.Daemon.Error.Failed", str(exc))

    def _emit_dbus_signal(self, name: str, sig: str | None, values: tuple[Any, ...]) -> None:
        if self._bus is None or GLib is None:
            return
        try:
            variant = GLib.Variant(sig, values) if sig else None
            self._bus.emit_signal(None, DAEMON_OBJECT_PATH, DAEMON_INTERFACE_NAME, name, variant)
        except Exception as exc:
            logger.debug("Failed to emit D-Bus signal %s: %s", name, exc)

    def _emit_status_changed(self) -> None:
        status = self.get_status()
        payload = json.dumps(status, ensure_ascii=False)
        self._emit_dbus_signal("StatusChanged", "(s)", (payload,))
        for cb in list(self.on_status_changed_listeners):
            try:
                cb(status)
            except Exception:
                logger.exception("Error in StatusChanged listener")

    def _emit_gesture_captured(self, gesture: Gesture) -> None:
        data = gesture.to_dict()
        payload = json.dumps(data, ensure_ascii=False)
        self._emit_dbus_signal("GestureCaptured", "(s)", (payload,))
        for cb in list(self.on_gesture_captured_listeners):
            try:
                cb(data)
            except Exception:
                logger.exception("Error in GestureCaptured listener")

    def _emit_config_reloaded(self) -> None:
        self._emit_dbus_signal("ConfigReloaded", None, ())
        for cb in list(self.on_config_reloaded_listeners):
            try:
                cb()
            except Exception:
                logger.exception("Error in ConfigReloaded listener")

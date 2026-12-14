"""D-Bus client for org.wgestures.ShellBridge (Contract 2) with Mock implementation."""

from __future__ import annotations

from abc import ABC, abstractmethod
import json
import logging
from typing import Any, Callable

try:
    from gi.repository import Gio, GLib  # type: ignore[import-not-found]
except Exception:  # pragma: no cover - optional on non-Linux dev hosts
    Gio = None  # type: ignore[assignment]
    GLib = None  # type: ignore[assignment]

from .context_matcher import WindowContext

logger = logging.getLogger(__name__)

SHELL_BUS_NAME = "org.wgestures.ShellBridge"
SHELL_OBJECT_PATH = "/org/wgestures/ShellBridge"
SHELL_INTERFACE_NAME = "org.wgestures.ShellBridge"

DEFAULT_DBUS_TIMEOUT_MS = 1500
HOT_PATH_DBUS_TIMEOUT_MS = 250
PICK_WINDOW_TIMEOUT_MS = 60000


class ShellBridgeClient(ABC):
    """Abstract client interface matching Frozen Contract 2."""

    def __init__(self) -> None:
        self.on_active_context_changed: Callable[[WindowContext], None] | None = None
        self.on_stroke_sample: Callable[[int, int, int], None] | None = None
        self.on_hot_corner_triggered: Callable[[str, int], None] | None = None
        self.on_edge_rubbed: Callable[[str, int], None] | None = None
        self.on_tray_action: Callable[[str], None] | None = None
        self.on_left_handed_changed: Callable[[bool], None] | None = None
        self.on_connection_changed: Callable[[bool], None] | None = None
        self.last_call_failed: bool = False

    @property
    @abstractmethod
    def is_connected(self) -> bool:
        pass

    @abstractmethod
    def start(self) -> None:
        pass

    @abstractmethod
    def stop(self) -> None:
        pass

    @abstractmethod
    def ping(self) -> str:
        pass

    @abstractmethod
    def get_context_at_pointer(self, timeout_ms: int | None = None) -> WindowContext:
        pass

    @abstractmethod
    def get_focused_context(self, timeout_ms: int | None = None) -> WindowContext:
        pass

    @abstractmethod
    def get_monitor_info(self) -> list[dict[str, Any]]:
        pass

    @abstractmethod
    def begin_trail(self, options: dict[str, Any]) -> bool:
        pass

    @abstractmethod
    def set_trail_feedback(self, feedback: dict[str, Any]) -> bool:
        pass

    @abstractmethod
    def end_trail(self, fade_out: bool, flash_accent: bool) -> bool:
        pass

    @abstractmethod
    def window_action(self, win_id: int, op: str) -> bool:
        pass

    @abstractmethod
    def pick_window(self) -> dict[str, Any]:
        pass

    @abstractmethod
    def get_clipboard_text(self) -> str:
        pass

    @abstractmethod
    def set_clipboard_text(self, text: str) -> bool:
        pass

    @abstractmethod
    def set_hot_zone_config(self, config: dict[str, Any]) -> bool:
        pass

    @abstractmethod
    def set_tray_state(self, paused: bool, visible: bool, lang: str) -> bool:
        pass


class GioShellClient(ShellBridgeClient):
    """Real Gio.DBusProxy client for org.wgestures.ShellBridge on Session Bus."""

    def __init__(self, connection: Any | None = None) -> None:
        super().__init__()
        self._bus = connection
        self._proxy: Any | None = None
        self._connected: bool = False
        self._signal_hid: int | None = None
        self._owner_hid: int | None = None

    @property
    def is_connected(self) -> bool:
        return self._connected and self._proxy is not None

    def start(self) -> None:
        if Gio is None or GLib is None:
            logger.warning("PyGObject Gio/GLib unavailable; ShellBridge client disabled")
            return
        if self._proxy is not None:
            return
        try:
            if self._bus is None:
                self._bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            self._proxy = Gio.DBusProxy.new_sync(
                self._bus,
                Gio.DBusProxyFlags.DO_NOT_LOAD_PROPERTIES | Gio.DBusProxyFlags.DO_NOT_AUTO_START,
                None,
                SHELL_BUS_NAME,
                SHELL_OBJECT_PATH,
                SHELL_INTERFACE_NAME,
                None,
            )
            self._signal_hid = self._proxy.connect("g-signal", self._on_dbus_signal)
            self._owner_hid = self._proxy.connect("notify::g-name-owner", self._on_owner_changed)
            self._update_connection_state(bool(self._proxy.get_name_owner()))
        except Exception as exc:
            logger.warning("Failed to initialize ShellBridge D-Bus proxy: %s", exc)
            self._update_connection_state(False)

    def stop(self) -> None:
        if self._proxy is not None:
            if self._signal_hid is not None:
                self._proxy.disconnect(self._signal_hid)
                self._signal_hid = None
            if self._owner_hid is not None:
                self._proxy.disconnect(self._owner_hid)
                self._owner_hid = None
            self._proxy = None
        self._update_connection_state(False)

    def _update_connection_state(self, connected: bool) -> None:
        if connected != self._connected:
            self._connected = connected
            if self.on_connection_changed is not None:
                try:
                    self.on_connection_changed(connected)
                except Exception:
                    logger.exception("Error in ShellBridge on_connection_changed callback")

    def _on_owner_changed(self, proxy: Any, pspec: Any) -> None:
        _ = pspec
        self._update_connection_state(bool(proxy.get_name_owner()))

    def _on_dbus_signal(
        self,
        proxy: Any,
        sender_name: str,
        signal_name: str,
        parameters: Any,
    ) -> None:
        _ = (proxy, sender_name)
        try:
            args = parameters.unpack()
        except Exception as exc:
            logger.warning("Failed to unpack ShellBridge signal %s: %s", signal_name, exc)
            return

        try:
            if signal_name == "ActiveContextChanged" and len(args) >= 1:
                if self.on_active_context_changed is not None:
                    data = json.loads(args[0]) if args[0] else {}
                    self.on_active_context_changed(WindowContext.from_dict(data))
            elif signal_name == "StrokeSample" and len(args) >= 3:
                if self.on_stroke_sample is not None:
                    self.on_stroke_sample(int(args[0]), int(args[1]), int(args[2]))
            elif signal_name == "HotCornerTriggered" and len(args) >= 2:
                if self.on_hot_corner_triggered is not None:
                    self.on_hot_corner_triggered(str(args[0]), int(args[1]))
            elif signal_name == "EdgeRubbed" and len(args) >= 2:
                if self.on_edge_rubbed is not None:
                    self.on_edge_rubbed(str(args[0]), int(args[1]))
            elif signal_name == "TrayAction" and len(args) >= 1:
                if self.on_tray_action is not None:
                    self.on_tray_action(str(args[0]))
            elif signal_name == "LeftHandedChanged" and len(args) >= 1:
                if self.on_left_handed_changed is not None:
                    self.on_left_handed_changed(bool(args[0]))
        except Exception:
            logger.exception("Error dispatching ShellBridge signal %s", signal_name)

    def _call(
        self,
        method: str,
        variant: Any | None = None,
        timeout_ms: int = DEFAULT_DBUS_TIMEOUT_MS,
    ) -> tuple[Any, ...] | None:
        if not self.is_connected or self._proxy is None:
            self.last_call_failed = True
            return None
        try:
            res = self._proxy.call_sync(
                method,
                variant,
                Gio.DBusCallFlags.NO_AUTO_START,
                timeout_ms,
                None,
            )
            self.last_call_failed = False
            return res.unpack() if res is not None else ()
        except Exception as exc:
            self.last_call_failed = True
            logger.debug("ShellBridge.%s failed: %s", method, exc)
            return None

    def ping(self) -> str:
        res = self._call("Ping")
        return str(res[0]) if res else ""

    def get_context_at_pointer(self, timeout_ms: int | None = None) -> WindowContext:
        effective_timeout = HOT_PATH_DBUS_TIMEOUT_MS if timeout_ms is None else int(timeout_ms)
        res = self._call("GetContextAtPointer", timeout_ms=effective_timeout)
        if res and res[0]:
            try:
                return WindowContext.from_dict(json.loads(str(res[0])))
            except json.JSONDecodeError:
                pass
        return WindowContext()

    def get_focused_context(self, timeout_ms: int | None = None) -> WindowContext:
        effective_timeout = DEFAULT_DBUS_TIMEOUT_MS if timeout_ms is None else int(timeout_ms)
        res = self._call("GetFocusedContext", timeout_ms=effective_timeout)
        if res and res[0]:
            try:
                return WindowContext.from_dict(json.loads(str(res[0])))
            except json.JSONDecodeError:
                pass
        return WindowContext()

    def get_monitor_info(self) -> list[dict[str, Any]]:
        res = self._call("GetMonitorInfo")
        if res and res[0]:
            try:
                parsed = json.loads(str(res[0]))
                return parsed if isinstance(parsed, list) else []
            except json.JSONDecodeError:
                pass
        return []

    def begin_trail(self, options: dict[str, Any]) -> bool:
        if GLib is None:
            return False
        payload = json.dumps(options, ensure_ascii=False)
        res = self._call("BeginTrail", GLib.Variant("(s)", (payload,)), timeout_ms=HOT_PATH_DBUS_TIMEOUT_MS)
        return bool(res[0]) if res else False

    def set_trail_feedback(self, feedback: dict[str, Any]) -> bool:
        if GLib is None:
            return False
        payload = json.dumps(feedback, ensure_ascii=False)
        res = self._call("SetTrailFeedback", GLib.Variant("(s)", (payload,)), timeout_ms=HOT_PATH_DBUS_TIMEOUT_MS)
        return bool(res[0]) if res else False

    def end_trail(self, fade_out: bool, flash_accent: bool) -> bool:
        if GLib is None:
            return False
        res = self._call(
            "EndTrail",
            GLib.Variant("(bb)", (bool(fade_out), bool(flash_accent))),
            timeout_ms=HOT_PATH_DBUS_TIMEOUT_MS,
        )
        return bool(res[0]) if res else False

    def window_action(self, win_id: int, op: str) -> bool:
        if GLib is None:
            return False
        res = self._call("WindowAction", GLib.Variant("(us)", (max(0, int(win_id)), str(op))))
        return bool(res[0]) if res else False

    def pick_window(self) -> dict[str, Any]:
        res = self._call("PickWindow", timeout_ms=PICK_WINDOW_TIMEOUT_MS)
        if res and res[0]:
            try:
                parsed = json.loads(str(res[0]))
                return parsed if isinstance(parsed, dict) else {"cancelled": True}
            except json.JSONDecodeError:
                pass
        return {"cancelled": True}

    def get_clipboard_text(self) -> str:
        res = self._call("GetClipboardText")
        return str(res[0]) if res else ""

    def set_clipboard_text(self, text: str) -> bool:
        if GLib is None:
            return False
        res = self._call("SetClipboardText", GLib.Variant("(s)", (str(text),)))
        return bool(res[0]) if res else False

    def set_hot_zone_config(self, config: dict[str, Any]) -> bool:
        if GLib is None:
            return False
        payload = json.dumps(config, ensure_ascii=False)
        res = self._call("SetHotZoneConfig", GLib.Variant("(s)", (payload,)))
        return bool(res[0]) if res else False

    def set_tray_state(self, paused: bool, visible: bool, lang: str) -> bool:
        if GLib is None:
            return False
        res = self._call("SetTrayState", GLib.Variant("(bbs)", (bool(paused), bool(visible), str(lang))))
        return bool(res[0]) if res else False


class MockShellClient(ShellBridgeClient):
    """Deterministic in-memory ShellBridge mock for unit tests."""

    def __init__(self, version: str = "0.1.0-mock") -> None:
        super().__init__()
        self.version = version
        self._connected = True
        self.pointer_context: WindowContext = WindowContext(x=500, y=500, win_id=101, pid=1234)
        self.focused_context: WindowContext = WindowContext(x=500, y=500, win_id=101, pid=1234)
        self.monitors: list[dict[str, Any]] = [
            {"index": 0, "x": 0, "y": 0, "width": 1920, "height": 1080, "scale": 1.0, "primary": True}
        ]
        self.clipboard_text: str = ""
        self.clipboard_history: list[str] = []
        self.trail_events: list[tuple[str, Any]] = []
        self.window_actions: list[tuple[int, str]] = []
        self.hot_zone_configs: list[dict[str, Any]] = []
        self.tray_states: list[tuple[bool, bool, str]] = []
        self.on_clipboard_read_hook: Callable[[], None] | None = None
        self.last_context_timeout_ms: int | None = None
        self.simulate_pointer_timeout: bool = False
        self.focused_context_calls: int = 0

    @property
    def is_connected(self) -> bool:
        return self._connected

    def start(self) -> None:
        self._connected = True
        if self.on_connection_changed is not None:
            self.on_connection_changed(True)

    def stop(self) -> None:
        self._connected = False
        if self.on_connection_changed is not None:
            self.on_connection_changed(False)

    def ping(self) -> str:
        return self.version if self._connected else ""

    def get_context_at_pointer(self, timeout_ms: int | None = None) -> WindowContext:
        self.last_context_timeout_ms = HOT_PATH_DBUS_TIMEOUT_MS if timeout_ms is None else int(timeout_ms)
        if self.simulate_pointer_timeout:
            self.last_call_failed = True
            return WindowContext()
        self.last_call_failed = False
        return self.pointer_context

    def get_focused_context(self, timeout_ms: int | None = None) -> WindowContext:
        self.last_context_timeout_ms = DEFAULT_DBUS_TIMEOUT_MS if timeout_ms is None else int(timeout_ms)
        self.focused_context_calls += 1
        self.last_call_failed = False
        return self.focused_context

    def get_monitor_info(self) -> list[dict[str, Any]]:
        return list(self.monitors)

    def begin_trail(self, options: dict[str, Any]) -> bool:
        self.trail_events.append(("begin", dict(options)))
        return True

    def set_trail_feedback(self, feedback: dict[str, Any]) -> bool:
        self.trail_events.append(("feedback", dict(feedback)))
        return True

    def end_trail(self, fade_out: bool, flash_accent: bool) -> bool:
        self.trail_events.append(("end", {"fade_out": fade_out, "flash_accent": flash_accent}))
        return True

    def window_action(self, win_id: int, op: str) -> bool:
        self.window_actions.append((int(win_id), str(op)))
        return True

    def pick_window(self) -> dict[str, Any]:
        return self.pointer_context.to_dict()

    def get_clipboard_text(self) -> str:
        if self.on_clipboard_read_hook is not None:
            self.on_clipboard_read_hook()
        return self.clipboard_text

    def set_clipboard_text(self, text: str) -> bool:
        self.clipboard_text = str(text)
        self.clipboard_history.append(self.clipboard_text)
        return True

    def set_hot_zone_config(self, config: dict[str, Any]) -> bool:
        self.hot_zone_configs.append(dict(config))
        return True

    def set_tray_state(self, paused: bool, visible: bool, lang: str) -> bool:
        self.tray_states.append((bool(paused), bool(visible), str(lang)))
        return True

    # Signal simulators for tests
    def emit_active_context_changed(self, ctx: WindowContext) -> None:
        self.focused_context = ctx
        if self.on_active_context_changed is not None:
            self.on_active_context_changed(ctx)

    def emit_stroke_sample(self, x: int, y: int, ts_ms: int = 0) -> None:
        if self.on_stroke_sample is not None:
            self.on_stroke_sample(int(x), int(y), int(ts_ms))

    def emit_hot_corner(self, corner: str, monitor_idx: int = 0) -> None:
        if self.on_hot_corner_triggered is not None:
            self.on_hot_corner_triggered(corner, monitor_idx)

    def emit_edge_rubbed(self, edge: str, monitor_idx: int = 0) -> None:
        if self.on_edge_rubbed is not None:
            self.on_edge_rubbed(edge, monitor_idx)

    def emit_tray_action(self, action: str) -> None:
        if self.on_tray_action is not None:
            self.on_tray_action(action)

    def emit_left_handed_changed(self, left_handed: bool) -> None:
        if self.on_left_handed_changed is not None:
            self.on_left_handed_changed(bool(left_handed))

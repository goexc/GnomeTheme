"""Session D-Bus client for org.wgestures.Daemon (Contract 3) and org.wgestures.ShellBridge (Contract 2).

Degrades gracefully when D-Bus, wgestures-daemon, or wgestures-shell is offline.
"""

from __future__ import annotations

import json
from typing import Any, Callable

from gi.repository import Gio, GLib

DAEMON_BUS = "org.wgestures.Daemon"
DAEMON_PATH = "/org/wgestures/Daemon"
DAEMON_IFACE = "org.wgestures.Daemon"

SHELL_BUS = "org.wgestures.ShellBridge"
SHELL_PATH = "/org/wgestures/ShellBridge"
SHELL_IFACE = "org.wgestures.ShellBridge"


class WGesturesDBusClient:
    """Unified resilient D-Bus client bridging the UI with Daemon and ShellBridge."""

    def __init__(self) -> None:
        self._bus: Gio.DBusConnection | None = None
        self._signal_sub_id: int = 0
        self._status_handlers: list[Callable[[dict[str, Any]], None]] = []
        self._capture_handlers: list[Callable[[dict[str, Any]], None]] = []
        self._reload_handlers: list[Callable[[], None]] = []
        self._searchbox_handlers: list[Callable[[str, str, str], None]] = []
        self._connect_bus()

    def _connect_bus(self) -> None:
        try:
            self._bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        except Exception:
            self._bus = None
            return
        if self._bus is not None:
            self._signal_sub_id = self._bus.signal_subscribe(
                None,
                DAEMON_IFACE,
                None,
                DAEMON_PATH,
                None,
                Gio.DBusSignalFlags.NONE,
                self._on_daemon_signal,
            )

    def close(self) -> None:
        if self._bus is not None and self._signal_sub_id:
            try:
                self._bus.signal_unsubscribe(self._signal_sub_id)
            except Exception:
                pass
            self._signal_sub_id = 0

    # ------------------------------------------------------------------
    # Signal subscriptions
    # ------------------------------------------------------------------

    def on_status_changed(self, cb: Callable[[dict[str, Any]], None]) -> Callable[[], None]:
        self._status_handlers.append(cb)
        return lambda: self._remove(self._status_handlers, cb)

    def on_gesture_captured(self, cb: Callable[[dict[str, Any]], None]) -> Callable[[], None]:
        self._capture_handlers.append(cb)
        return lambda: self._remove(self._capture_handlers, cb)

    def on_config_reloaded(self, cb: Callable[[], None]) -> Callable[[], None]:
        self._reload_handlers.append(cb)
        return lambda: self._remove(self._reload_handlers, cb)

    def on_search_box_requested(self, cb: Callable[[str, str, str], None]) -> Callable[[], None]:
        self._searchbox_handlers.append(cb)
        return lambda: self._remove(self._searchbox_handlers, cb)

    @staticmethod
    def _remove(lst: list[Any], item: Any) -> None:
        try:
            lst.remove(item)
        except ValueError:
            pass

    def _on_daemon_signal(
        self,
        _connection: Gio.DBusConnection,
        _sender: str | None,
        _object_path: str,
        _iface: str,
        signal_name: str,
        params: GLib.Variant,
    ) -> None:
        try:
            unpacked = params.unpack()
        except Exception:
            return

        if signal_name == "StatusChanged" and unpacked:
            try:
                payload = json.loads(str(unpacked[0]))
            except Exception:
                payload = {}
            if isinstance(payload, dict):
                payload.setdefault("daemon_connected", True)
                for cb in list(self._status_handlers):
                    GLib.idle_add(self._safe_invoke, cb, payload)
        elif signal_name == "GestureCaptured" and unpacked:
            try:
                gesture = json.loads(str(unpacked[0]))
            except Exception:
                gesture = {}
            if isinstance(gesture, dict):
                for cb in list(self._capture_handlers):
                    GLib.idle_add(self._safe_invoke, cb, gesture)
        elif signal_name == "ConfigReloaded":
            for cb in list(self._reload_handlers):
                GLib.idle_add(self._safe_invoke, cb)
        elif signal_name == "OpenSearchBoxRequested" and len(unpacked) >= 3:
            eng, tmpl, browser = str(unpacked[0]), str(unpacked[1]), str(unpacked[2])
            for cb in list(self._searchbox_handlers):
                GLib.idle_add(self._safe_invoke, cb, eng, tmpl, browser)

    @staticmethod
    def _safe_invoke(cb: Callable[..., Any], *args: Any) -> bool:
        try:
            cb(*args)
        except Exception:
            pass
        return False

    # ------------------------------------------------------------------
    # Low-level D-Bus call helpers
    # ------------------------------------------------------------------

    def _call_sync(
        self,
        bus_name: str,
        obj_path: str,
        iface: str,
        method: str,
        params: GLib.Variant | None = None,
        reply_type: GLib.VariantType | None = None,
        timeout_ms: int = 1200,
    ) -> tuple[bool, Any, str]:
        if self._bus is None:
            return False, None, "Session D-Bus unavailable"
        try:
            res = self._bus.call_sync(
                bus_name,
                obj_path,
                iface,
                method,
                params,
                reply_type,
                Gio.DBusCallFlags.NO_AUTO_START,
                timeout_ms,
                None,
            )
            return True, res.unpack(), ""
        except Exception as exc:
            return False, None, str(exc)

    def _call_async(
        self,
        bus_name: str,
        obj_path: str,
        iface: str,
        method: str,
        params: GLib.Variant | None,
        reply_type: GLib.VariantType | None,
        timeout_ms: int,
        callback: Callable[[bool, Any, str], None],
    ) -> None:
        if self._bus is None:
            GLib.idle_add(self._safe_invoke, callback, False, None, "Session D-Bus unavailable")
            return

        def _on_done(conn: Gio.DBusConnection, async_res: Gio.AsyncResult) -> None:
            try:
                variant = conn.call_finish(async_res)
                callback(True, variant.unpack(), "")
            except Exception as exc:
                callback(False, None, str(exc))

        self._bus.call(
            bus_name,
            obj_path,
            iface,
            method,
            params,
            reply_type,
            Gio.DBusCallFlags.NO_AUTO_START,
            timeout_ms,
            None,
            _on_done,
        )

    # ------------------------------------------------------------------
    # Contract 3: org.wgestures.Daemon methods
    # ------------------------------------------------------------------

    def get_status(self) -> dict[str, Any]:
        ok, data, _ = self._call_sync(
            DAEMON_BUS, DAEMON_PATH, DAEMON_IFACE, "GetStatus",
            None, GLib.VariantType.new("(s)"), 800,
        )
        if ok and data:
            try:
                parsed = json.loads(str(data[0]))
                if isinstance(parsed, dict):
                    parsed["daemon_connected"] = True
                    return parsed
            except Exception:
                pass
        return {
            "daemon_connected": False,
            "paused": False,
            "inputd_connected": False,
            "shell_connected": False,
            "version": "",
            "active_app": "",
        }

    def set_paused(self, paused: bool) -> bool:
        ok, data, _ = self._call_sync(
            DAEMON_BUS, DAEMON_PATH, DAEMON_IFACE, "SetPaused",
            GLib.Variant("(b)", (bool(paused),)),
            GLib.VariantType.new("(b)"), 800,
        )
        return bool(ok and data and data[0])

    def reload_config(self) -> tuple[bool, str]:
        ok, data, err = self._call_sync(
            DAEMON_BUS, DAEMON_PATH, DAEMON_IFACE, "ReloadConfig",
            None, GLib.VariantType.new("(bs)"), 1500,
        )
        if ok and data:
            return bool(data[0]), str(data[1])
        return False, err

    def reload_config_async(self, callback: Callable[[bool, str], None] | None = None) -> None:
        def _done(ok: bool, data: Any, err: str) -> None:
            if callback:
                if ok and data:
                    callback(bool(data[0]), str(data[1]))
                else:
                    callback(False, err)

        self._call_async(
            DAEMON_BUS, DAEMON_PATH, DAEMON_IFACE, "ReloadConfig",
            None, GLib.VariantType.new("(bs)"), 1500, _done,
        )

    def start_capture_mode(self) -> bool:
        ok, data, _ = self._call_sync(
            DAEMON_BUS, DAEMON_PATH, DAEMON_IFACE, "StartCaptureMode",
            None, GLib.VariantType.new("(b)"), 800,
        )
        return bool(ok and data and data[0])

    def stop_capture_mode(self) -> bool:
        ok, data, _ = self._call_sync(
            DAEMON_BUS, DAEMON_PATH, DAEMON_IFACE, "StopCaptureMode",
            None, GLib.VariantType.new("(b)"), 800,
        )
        return bool(ok and data and data[0])

    def reset_default_gestures(self) -> bool:
        ok, data, _ = self._call_sync(
            DAEMON_BUS, DAEMON_PATH, DAEMON_IFACE, "ResetDefaultGestures",
            None, GLib.VariantType.new("(b)"), 1500,
        )
        return bool(ok and data and data[0])

    def test_command(self, cmd: dict[str, Any]) -> tuple[bool, str]:
        payload = json.dumps(cmd, ensure_ascii=False)
        ok, data, err = self._call_sync(
            DAEMON_BUS, DAEMON_PATH, DAEMON_IFACE, "TestCommand",
            GLib.Variant("(s)", (payload,)),
            GLib.VariantType.new("(bs)"), 2500,
        )
        if ok and data:
            return bool(data[0]), str(data[1])
        return False, err

    def quit_daemon(self) -> bool:
        ok, data, _ = self._call_sync(
            DAEMON_BUS, DAEMON_PATH, DAEMON_IFACE, "Quit",
            None, GLib.VariantType.new("(b)"), 800,
        )
        return bool(ok and data and data[0])

    # ------------------------------------------------------------------
    # Contract 2: org.wgestures.ShellBridge methods
    # ------------------------------------------------------------------

    def ping_shell(self) -> tuple[bool, str]:
        ok, data, _ = self._call_sync(
            SHELL_BUS, SHELL_PATH, SHELL_IFACE, "Ping",
            None, GLib.VariantType.new("(s)"), 600,
        )
        if ok and data:
            return True, str(data[0])
        return False, ""

    def pick_window_async(
        self,
        callback: Callable[[dict[str, Any] | None, str], None],
    ) -> None:
        """Invoke ShellBridge.PickWindow() asynchronously (60s user pick window)."""
        def _done(ok: bool, data: Any, err: str) -> None:
            if not ok or not data:
                callback(None, err or "ShellBridge unavailable")
                return
            try:
                parsed = json.loads(str(data[0]))
                if isinstance(parsed, dict):
                    callback(parsed, "")
                    return
            except Exception as exc:
                callback(None, str(exc))
                return
            callback(None, "Invalid window context payload")

        self._call_async(
            SHELL_BUS, SHELL_PATH, SHELL_IFACE, "PickWindow",
            None, GLib.VariantType.new("(s)"), 60000, _done,
        )

    def set_tray_state_async(self, paused: bool, visible: bool, lang: str) -> None:
        self._call_async(
            SHELL_BUS, SHELL_PATH, SHELL_IFACE, "SetTrayState",
            GLib.Variant("(bbs)", (bool(paused), bool(visible), str(lang))),
            GLib.VariantType.new("(b)"), 800,
            lambda *_args: None,
        )

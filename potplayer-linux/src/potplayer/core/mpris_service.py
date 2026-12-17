"""Standard Freedesktop MPRIS2 D-Bus service (org.mpris.MediaPlayer2).

Exposes standard playback metadata and transport controls (Play, Pause, PlayPause,
Stop, Next, Previous, Seek, Raise, Quit) over the session D-Bus when PySide6 QtDBus
is available on Linux, and degrades cleanly to a deterministic no-op on Windows or
headless test environments.
"""

from __future__ import annotations

import hashlib
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import quote

MPRIS_BUS_NAME = "org.mpris.MediaPlayer2.potplayer"
MPRIS_OBJECT_PATH = "/org/mpris/MediaPlayer2"
MPRIS_ROOT_IFACE = "org.mpris.MediaPlayer2"
MPRIS_PLAYER_IFACE = "org.mpris.MediaPlayer2.Player"
DBUS_PROPERTIES_IFACE = "org.freedesktop.DBus.Properties"

DESKTOP_ENTRY_NAME = "org.potplayer.Linux"
PLAYER_IDENTITY = "PotPlayer"

SUPPORTED_URI_SCHEMES: tuple[str, ...] = ("file", "http", "https")
SUPPORTED_MIME_TYPES: tuple[str, ...] = (
    "video/mp4",
    "video/x-matroska",
    "video/webm",
    "video/x-msvideo",
    "video/quicktime",
    "audio/mpeg",
    "audio/flac",
    "audio/ogg",
    "audio/wav",
    "audio/mp4",
)


def _path_to_file_uri(path_str: str) -> str:
    if not path_str:
        return ""
    if "://" in path_str:
        return path_str
    try:
        posix = Path(path_str).resolve().as_posix()
    except Exception:
        posix = path_str.replace("\\", "/")
    if not posix.startswith("/"):
        posix = "/" + posix
    return "file://" + quote(posix, safe="/:@")


@dataclass
class MprisPlaybackState:
    """Snapshot of MPRIS2 player properties synchronized with desktop panels."""

    playback_status: str = "Stopped"  # "Playing" | "Paused" | "Stopped"
    title: str = ""
    artist: str = ""
    album: str = ""
    media_path: str = ""
    art_url: str = ""
    duration_us: int = 0
    position_us: int = 0
    volume: float = 1.0
    rate: float = 1.0
    can_go_next: bool = False
    can_go_previous: bool = False
    can_play: bool = True
    can_pause: bool = True
    can_seek: bool = True
    extra: dict[str, Any] = field(default_factory=dict)


def build_mpris_metadata(state: MprisPlaybackState) -> dict[str, Any]:
    """Build a spec-compliant MPRIS2 Metadata dictionary from `MprisPlaybackState`."""
    if not state.media_path and not state.title:
        return {}
    digest = hashlib.sha1((state.media_path or state.title).encode("utf-8", errors="replace")).hexdigest()[:16]
    track_id = f"/org/mpris/MediaPlayer2/Track/{digest}"
    title = state.title or (Path(state.media_path).stem if state.media_path else PLAYER_IDENTITY)
    meta: dict[str, Any] = {
        "mpris:trackid": track_id,
        "xesam:title": title,
    }
    if state.duration_us > 0:
        meta["mpris:length"] = int(state.duration_us)
    if state.media_path:
        meta["xesam:url"] = _path_to_file_uri(state.media_path)
    if state.artist:
        meta["xesam:artist"] = [state.artist]
    if state.album:
        meta["xesam:album"] = state.album
    if state.art_url:
        meta["mpris:artUrl"] = state.art_url
    return meta


def _try_import_qtdbus() -> tuple[Any, Any, Any, Any, Any, Any] | None:
    if sys.platform != "linux":
        return None
    try:
        import PySide6.QtCore as qt_core
        from PySide6.QtDBus import QDBusAbstractAdaptor, QDBusConnection, QDBusMessage

        return (
            qt_core.QObject,
            qt_core.Property,
            qt_core.Slot,
            getattr(qt_core, "ClassInfo", None),
            QDBusAbstractAdaptor,
            (QDBusConnection, QDBusMessage),
        )
    except Exception:
        return None


class MprisService:
    """Optional standard Freedesktop MPRIS2 D-Bus publisher for PotPlayer."""

    def __init__(
        self,
        *,
        on_play: Optional[Callable[[], None]] = None,
        on_pause: Optional[Callable[[], None]] = None,
        on_play_pause: Optional[Callable[[], None]] = None,
        on_stop: Optional[Callable[[], None]] = None,
        on_next: Optional[Callable[[], None]] = None,
        on_previous: Optional[Callable[[], None]] = None,
        on_seek_us: Optional[Callable[[int], None]] = None,
        on_raise: Optional[Callable[[], None]] = None,
        on_quit: Optional[Callable[[], None]] = None,
        on_set_volume: Optional[Callable[[float], None]] = None,
        bus_name: str = MPRIS_BUS_NAME,
    ) -> None:
        self._callbacks: dict[str, Optional[Callable[..., Any]]] = {
            "play": on_play,
            "pause": on_pause,
            "play_pause": on_play_pause,
            "stop": on_stop,
            "next": on_next,
            "previous": on_previous,
            "seek_us": on_seek_us,
            "raise": on_raise,
            "quit": on_quit,
            "set_volume": on_set_volume,
        }
        self.bus_name = bus_name
        self.state = MprisPlaybackState()
        self._active: bool = False
        self._bus: Any = None
        self._host_obj: Any = None
        self._root_adaptor: Any = None
        self._player_adaptor: Any = None
        self._dbus_msg_cls: Any = None

    @property
    def active(self) -> bool:
        return self._active

    def dispatch_command(self, name: str, *args: Any) -> bool:
        """Invoke a registered transport callback safely (used by D-Bus adaptors & tests)."""
        cb = self._callbacks.get(name)
        if cb is None:
            return False
        try:
            cb(*args)
            return True
        except Exception:
            return False

    def start(self) -> bool:
        """Register `org.mpris.MediaPlayer2` on the Linux session D-Bus if available."""
        if self._active:
            return True
        qt_parts = _try_import_qtdbus()
        if qt_parts is None:
            return False

        QObject, Property, Slot, ClassInfo, QDBusAbstractAdaptor, (QDBusConnection, QDBusMessage) = qt_parts
        try:
            bus = QDBusConnection.sessionBus()
            if not bus.isConnected():
                return False
        except Exception:
            return False

        service = self
        _iface_deco = (
            (lambda iface: ClassInfo({"D-Bus Interface": iface}))
            if ClassInfo is not None
            else (lambda _iface: (lambda cls: cls))
        )

        @_iface_deco(MPRIS_ROOT_IFACE)
        class _MprisRootAdaptor(QDBusAbstractAdaptor):
            __qt_dbus_interface__ = MPRIS_ROOT_IFACE

            @Property(bool)
            def CanQuit(self) -> bool:  # noqa: N802
                return service._callbacks.get("quit") is not None

            @Property(bool)
            def CanRaise(self) -> bool:  # noqa: N802
                return service._callbacks.get("raise") is not None

            @Property(bool)
            def HasTrackList(self) -> bool:  # noqa: N802
                return False

            @Property(str)
            def Identity(self) -> str:  # noqa: N802
                return PLAYER_IDENTITY

            @Property(str)
            def DesktopEntry(self) -> str:  # noqa: N802
                return DESKTOP_ENTRY_NAME

            @Property("QStringList")
            def SupportedUriSchemes(self) -> list[str]:  # noqa: N802
                return list(SUPPORTED_URI_SCHEMES)

            @Property("QStringList")
            def SupportedMimeTypes(self) -> list[str]:  # noqa: N802
                return list(SUPPORTED_MIME_TYPES)

            @Slot()
            def Raise(self) -> None:  # noqa: N802
                service.dispatch_command("raise")

            @Slot()
            def Quit(self) -> None:  # noqa: N802
                service.dispatch_command("quit")

        @_iface_deco(MPRIS_PLAYER_IFACE)
        class _MprisPlayerAdaptor(QDBusAbstractAdaptor):
            __qt_dbus_interface__ = MPRIS_PLAYER_IFACE

            @Property(str)
            def PlaybackStatus(self) -> str:  # noqa: N802
                return service.state.playback_status

            @Property("QVariantMap")
            def Metadata(self) -> dict[str, Any]:  # noqa: N802
                return build_mpris_metadata(service.state)

            @Property(float)
            def Volume(self) -> float:  # noqa: N802
                return float(service.state.volume)

            @Volume.setter
            def Volume(self, val: float) -> None:  # noqa: N802
                clamped = max(0.0, min(2.0, float(val)))
                service.state.volume = clamped
                service.dispatch_command("set_volume", clamped)

            @Property(int)
            def Position(self) -> int:  # noqa: N802
                return int(service.state.position_us)

            @Property(float)
            def Rate(self) -> float:  # noqa: N802
                return float(service.state.rate)

            @Property(float)
            def MinimumRate(self) -> float:  # noqa: N802
                return 0.25

            @Property(float)
            def MaximumRate(self) -> float:  # noqa: N802
                return 4.0

            @Property(bool)
            def CanGoNext(self) -> bool:  # noqa: N802
                return bool(service.state.can_go_next)

            @Property(bool)
            def CanGoPrevious(self) -> bool:  # noqa: N802
                return bool(service.state.can_go_previous)

            @Property(bool)
            def CanPlay(self) -> bool:  # noqa: N802
                return bool(service.state.can_play)

            @Property(bool)
            def CanPause(self) -> bool:  # noqa: N802
                return bool(service.state.can_pause)

            @Property(bool)
            def CanSeek(self) -> bool:  # noqa: N802
                return bool(service.state.can_seek)

            @Property(bool)
            def CanControl(self) -> bool:  # noqa: N802
                return True

            @Slot()
            def Play(self) -> None:  # noqa: N802
                service.dispatch_command("play")

            @Slot()
            def Pause(self) -> None:  # noqa: N802
                service.dispatch_command("pause")

            @Slot()
            def PlayPause(self) -> None:  # noqa: N802
                service.dispatch_command("play_pause")

            @Slot()
            def Stop(self) -> None:  # noqa: N802
                service.dispatch_command("stop")

            @Slot()
            def Next(self) -> None:  # noqa: N802
                service.dispatch_command("next")

            @Slot()
            def Previous(self) -> None:  # noqa: N802
                service.dispatch_command("previous")

            @Slot(int)
            def Seek(self, offset_us: int) -> None:  # noqa: N802
                service.dispatch_command("seek_us", int(offset_us))

        try:
            host = QObject()
            root_adaptor = _MprisRootAdaptor(host)
            player_adaptor = _MprisPlayerAdaptor(host)
            if not bus.registerObject(MPRIS_OBJECT_PATH, host):
                return False
            if not bus.registerService(self.bus_name):
                bus.unregisterObject(MPRIS_OBJECT_PATH)
                return False
            self._bus = bus
            self._host_obj = host
            self._root_adaptor = root_adaptor
            self._player_adaptor = player_adaptor
            self._dbus_msg_cls = QDBusMessage
            self._active = True
            return True
        except Exception:
            self.stop()
            return False

    def stop(self) -> None:
        """Unregister the MPRIS2 D-Bus object and service cleanly."""
        if self._bus is not None:
            try:
                self._bus.unregisterObject(MPRIS_OBJECT_PATH)
            except Exception:
                pass
            try:
                self._bus.unregisterService(self.bus_name)
            except Exception:
                pass
        self._bus = None
        self._host_obj = None
        self._root_adaptor = None
        self._player_adaptor = None
        self._dbus_msg_cls = None
        self._active = False

    def update_state(
        self,
        *,
        playback_status: Optional[str] = None,
        title: Optional[str] = None,
        artist: Optional[str] = None,
        album: Optional[str] = None,
        media_path: Optional[str] = None,
        art_url: Optional[str] = None,
        duration_sec: Optional[float] = None,
        position_sec: Optional[float] = None,
        volume: Optional[float] = None,
        can_go_next: Optional[bool] = None,
        can_go_previous: Optional[bool] = None,
    ) -> dict[str, Any]:
        """Update cached MPRIS2 playback state and emit `PropertiesChanged` when active."""
        changed: dict[str, Any] = {}
        meta_dirty = False

        if playback_status is not None and playback_status in ("Playing", "Paused", "Stopped"):
            if self.state.playback_status != playback_status:
                self.state.playback_status = playback_status
                changed["PlaybackStatus"] = playback_status
        if title is not None and self.state.title != title:
            self.state.title = title
            meta_dirty = True
        if artist is not None and self.state.artist != artist:
            self.state.artist = artist
            meta_dirty = True
        if album is not None and self.state.album != album:
            self.state.album = album
            meta_dirty = True
        if media_path is not None and self.state.media_path != media_path:
            self.state.media_path = media_path
            meta_dirty = True
        if art_url is not None and self.state.art_url != art_url:
            self.state.art_url = art_url
            meta_dirty = True
        if duration_sec is not None:
            dur_us = max(0, int(round(float(duration_sec) * 1_000_000)))
            if self.state.duration_us != dur_us:
                self.state.duration_us = dur_us
                meta_dirty = True
        if position_sec is not None:
            self.state.position_us = max(0, int(round(float(position_sec) * 1_000_000)))
        if volume is not None:
            vol = max(0.0, min(2.0, float(volume)))
            if abs(self.state.volume - vol) > 1e-4:
                self.state.volume = vol
                changed["Volume"] = vol
        if can_go_next is not None and self.state.can_go_next != bool(can_go_next):
            self.state.can_go_next = bool(can_go_next)
            changed["CanGoNext"] = self.state.can_go_next
        if can_go_previous is not None and self.state.can_go_previous != bool(can_go_previous):
            self.state.can_go_previous = bool(can_go_previous)
            changed["CanGoPrevious"] = self.state.can_go_previous

        if meta_dirty:
            changed["Metadata"] = build_mpris_metadata(self.state)

        if changed and self._active and self._bus is not None and self._dbus_msg_cls is not None:
            try:
                sig = self._dbus_msg_cls.createSignal(
                    MPRIS_OBJECT_PATH,
                    DBUS_PROPERTIES_IFACE,
                    "PropertiesChanged",
                )
                sig.setArguments([MPRIS_PLAYER_IFACE, changed, []])
                self._bus.send(sig)
            except Exception:
                pass
        return changed

#!/usr/bin/env python3
"""
Aero7 Explorer - Gio / Linux Filesystem Backend
Handles local folders, XDG special directories, trash:///, recent places,
Computer drive metrics (aero7://computer), Network mounts (aero7://network),
icon resolution matching Aero7-Glass theme, and real file operations.
"""

from __future__ import annotations

import datetime
import json
import os
import platform
import re
import shutil
import socket
import stat
import subprocess
import threading
import time
import urllib.parse
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from gi.repository import Gio, GLib

COMPUTER_URI = "aero7://computer"
RECENT_URI = "aero7://recent"
NETWORK_URI = "aero7://network"
LIBRARIES_URI = "aero7://libraries"
LIBRARY_URI_PREFIX = "aero7://library/"
CONTROL_PANEL_URI = "aero7://controlpanel"
TRASH_URI = "trash:///"
LIBRARIES_CONFIG_PATH = Path.home() / ".config" / "aero7-explorer" / "libraries.json"
BUILTIN_LIBRARY_SPECS: tuple[tuple[str, str, str], ...] = (
    ("documents", "Documents", "aero7-lib-documents"),
    ("music", "Music", "aero7-lib-music"),
    ("pictures", "Pictures", "aero7-lib-pictures"),
    ("videos", "Videos", "aero7-lib-videos"),
)

ARCHIVE_EXTS = {
    ".zip", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".7z", ".rar", ".rpm", ".deb", ".zst", ".lz4",
}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".ico", ".svg", ".tif", ".tiff"}
AUDIO_EXTS = {".mp3", ".flac", ".wav", ".ogg", ".oga", ".m4a", ".aac", ".opus", ".wma"}
VIDEO_EXTS = {".mp4", ".mkv", ".avi", ".mov", ".webm", ".wmv", ".flv", ".m4v", ".mpg", ".mpeg", ".ts", ".3gp", ".ogv"}
SCRIPT_EXTS = {".sh", ".bash", ".zsh", ".py", ".js", ".ts", ".pl", ".rb", ".run", ".AppImage"}
TEXT_EXTS = {".txt", ".md", ".log", ".json", ".xml", ".yaml", ".yml", ".ini", ".conf", ".cfg", ".css", ".html", ".c", ".h", ".cpp", ".rs", ".go", ".java"}
KNOWN_HIDE_EXTS = (
    ARCHIVE_EXTS
    | IMAGE_EXTS
    | AUDIO_EXTS
    | VIDEO_EXTS
    | SCRIPT_EXTS
    | TEXT_EXTS
    | {
        ".pdf", ".desktop", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
        ".odt", ".ods", ".odp", ".csv", ".rtf", ".iso", ".exe", ".msi",
    }
)


@dataclass
class FileEntry:
    name: str
    display_name: str
    uri: str
    path: str | None
    is_dir: bool
    is_hidden: bool
    size: int
    mtime: float
    content_type: str
    icon_name: str
    type_key: str
    trash_orig_path: str | None = None
    source_location: str | None = None
    trash_deletion_date: str = ""


@dataclass
class LibraryDef:
    lib_id: str
    name: str
    icon_name: str = "aero7-libraries"
    locations: list[str] = field(default_factory=list)
    default_save_location: str | None = None

    @property
    def uri(self) -> str:
        return f"{LIBRARY_URI_PREFIX}{self.lib_id}"


def is_library_uri(uri: str) -> bool:
    """Return True if `uri` is a virtual multi-location library (`aero7://library/<id>`)."""
    return bool(uri and uri.startswith(LIBRARY_URI_PREFIX) and len(uri) > len(LIBRARY_URI_PREFIX))


def library_id_from_uri(uri: str) -> str | None:
    if not is_library_uri(uri):
        return None
    raw = uri[len(LIBRARY_URI_PREFIX) :].strip("/")
    return raw or None


def library_uri_for_id(lib_id: str) -> str:
    clean = str(lib_id or "").strip().strip("/")
    return f"{LIBRARY_URI_PREFIX}{clean}"


def _norm_loc_path(path_val: str | Path) -> str:
    s = str(path_val).strip()
    if not s:
        return ""
    try:
        return str(Path(s).expanduser().resolve())
    except OSError:
        return str(Path(s).expanduser())


def default_libraries(xdg: dict[str, Path] | None = None) -> list[LibraryDef]:
    dirs = xdg if xdg is not None else get_xdg_dirs()
    out: list[LibraryDef] = []
    for lib_id, fallback_name, icon_name in BUILTIN_LIBRARY_SPECS:
        target = dirs.get(lib_id)
        locs: list[str] = []
        if target is not None:
            locs.append(str(target))
        out.append(
            LibraryDef(
                lib_id=lib_id,
                name=fallback_name,
                icon_name=icon_name,
                locations=locs,
                default_save_location=locs[0] if locs else None,
            )
        )
    return out


def load_libraries(
    xdg: dict[str, Path] | None = None,
    *,
    config_path: Path | None = None,
) -> list[LibraryDef]:
    """Load multi-location Libraries from `~/.config/aero7-explorer/libraries.json`."""
    defaults = default_libraries(xdg)
    cfg = config_path if config_path is not None else LIBRARIES_CONFIG_PATH
    if not cfg.is_file():
        return defaults
    try:
        raw = json.loads(cfg.read_text(encoding="utf-8"))
    except Exception:
        return defaults

    items = raw.get("libraries") if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        return defaults

    by_id: dict[str, LibraryDef] = {}
    order: list[str] = []
    default_icons = {d.lib_id: d.icon_name for d in defaults}

    for rec in items:
        if not isinstance(rec, dict):
            continue
        lid = str(rec.get("id") or rec.get("lib_id") or "").strip().lower()
        if not lid:
            continue
        name = str(rec.get("name") or lid.title()).strip() or lid.title()
        icon = str(rec.get("icon") or rec.get("icon_name") or default_icons.get(lid, "aero7-libraries")).strip()
        raw_locs = rec.get("locations")
        locs: list[str] = []
        seen: set[str] = set()
        if isinstance(raw_locs, list):
            for entry in raw_locs:
                s = str(entry or "").strip()
                if not s:
                    continue
                norm = _norm_loc_path(s)
                if norm not in seen:
                    seen.add(norm)
                    locs.append(s)
        def_save = rec.get("default_save_location")
        if not isinstance(def_save, str) or not def_save.strip():
            def_save = locs[0] if locs else None
        if lid not in by_id:
            order.append(lid)
        by_id[lid] = LibraryDef(
            lib_id=lid,
            name=name,
            icon_name=icon,
            locations=locs,
            default_save_location=def_save,
        )

    # Ensure the 4 classic Win7 built-in libraries always exist
    result: list[LibraryDef] = []
    seen_ids: set[str] = set()
    for d in defaults:
        if d.lib_id in by_id:
            lib = by_id[d.lib_id]
            if not lib.locations and d.locations:
                lib.locations = list(d.locations)
                lib.default_save_location = d.locations[0]
            result.append(lib)
        else:
            result.append(d)
        seen_ids.add(d.lib_id)
    for lid in order:
        if lid not in seen_ids:
            result.append(by_id[lid])
            seen_ids.add(lid)
    return result


def save_libraries(
    libs: list[LibraryDef],
    *,
    config_path: Path | None = None,
) -> bool:
    """Persist multi-location Libraries atomically to `libraries.json`."""
    cfg = config_path if config_path is not None else LIBRARIES_CONFIG_PATH
    payload = {
        "version": 1,
        "libraries": [
            {
                "id": lib.lib_id,
                "name": lib.name,
                "icon": lib.icon_name,
                "locations": list(lib.locations),
                "default_save_location": lib.default_save_location or (lib.locations[0] if lib.locations else None),
            }
            for lib in libs
        ],
    }
    try:
        cfg.parent.mkdir(parents=True, exist_ok=True)
        tmp = cfg.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, cfg)
        return True
    except OSError:
        return False


def get_library(
    lib_id: str,
    xdg: dict[str, Path] | None = None,
    *,
    config_path: Path | None = None,
) -> LibraryDef | None:
    needle = str(lib_id or "").strip().lower()
    if not needle:
        return None
    for lib in load_libraries(xdg, config_path=config_path):
        if lib.lib_id.lower() == needle:
            return lib
    return None


def add_library_location(
    lib_id: str,
    folder_path: str | Path,
    xdg: dict[str, Path] | None = None,
    *,
    config_path: Path | None = None,
) -> bool:
    """Add `folder_path` to library `lib_id` in `libraries.json` (idempotent)."""
    raw_str = str(folder_path or "").strip()
    if not raw_str:
        return False
    norm_new = _norm_loc_path(raw_str)
    libs = load_libraries(xdg, config_path=config_path)
    target_lib: LibraryDef | None = None
    for lib in libs:
        if lib.lib_id.lower() == str(lib_id).strip().lower():
            target_lib = lib
            break
    if target_lib is None:
        return False
    existing_norms = {_norm_loc_path(p) for p in target_lib.locations}
    if norm_new not in existing_norms:
        target_lib.locations.append(raw_str)
        if not target_lib.default_save_location:
            target_lib.default_save_location = raw_str
    return save_libraries(libs, config_path=config_path)


def remove_library_location(
    lib_id: str,
    folder_path: str | Path,
    xdg: dict[str, Path] | None = None,
    *,
    config_path: Path | None = None,
) -> bool:
    """Remove `folder_path` from library `lib_id` in `libraries.json`."""
    norm_rm = _norm_loc_path(folder_path)
    libs = load_libraries(xdg, config_path=config_path)
    target_lib: LibraryDef | None = None
    for lib in libs:
        if lib.lib_id.lower() == str(lib_id).strip().lower():
            target_lib = lib
            break
    if target_lib is None:
        return False
    new_locs = [p for p in target_lib.locations if _norm_loc_path(p) != norm_rm]
    if len(new_locs) == len(target_lib.locations):
        return False
    target_lib.locations = new_locs
    if target_lib.default_save_location and _norm_loc_path(target_lib.default_save_location) == norm_rm:
        target_lib.default_save_location = new_locs[0] if new_locs else None
    return save_libraries(libs, config_path=config_path)


def create_library(
    name: str,
    initial_locations: list[str] | None = None,
    xdg: dict[str, Path] | None = None,
    *,
    config_path: Path | None = None,
) -> LibraryDef:
    """Create and persist a new custom library in `libraries.json`."""
    clean_name = (name or "New library").strip() or "New library"
    slug_base = re.sub(r"[^a-z0-9_-]+", "-", clean_name.lower()).strip("-") or "library"
    libs = load_libraries(xdg, config_path=config_path)
    used_ids = {lib.lib_id.lower() for lib in libs}
    lib_id = slug_base
    suffix = 2
    while lib_id in used_ids:
        lib_id = f"{slug_base}-{suffix}"
        suffix += 1
    locs: list[str] = []
    seen: set[str] = set()
    for p in (initial_locations or []):
        s = str(p or "").strip()
        if s:
            n = _norm_loc_path(s)
            if n not in seen:
                seen.add(n)
                locs.append(s)
    new_lib = LibraryDef(
        lib_id=lib_id,
        name=clean_name,
        icon_name="aero7-libraries",
        locations=locs,
        default_save_location=locs[0] if locs else None,
    )
    libs.append(new_lib)
    save_libraries(libs, config_path=config_path)
    return new_lib


def list_library_entries(
    lib_id: str,
    *,
    show_hidden: bool = False,
    xdg: dict[str, Path] | None = None,
    config_path: Path | None = None,
) -> list[FileEntry]:
    """Aggregate entries across ALL backing directories of `aero7://library/<lib_id>`."""
    dirs = xdg if xdg is not None else get_xdg_dirs()
    lib = get_library(lib_id, xdg=dirs, config_path=config_path)
    if lib is None:
        return []
    entries: list[FileEntry] = []
    seen_real: set[str] = set()

    for loc_str in lib.locations:
        loc_path = Path(loc_str).expanduser()
        if not loc_path.is_dir():
            continue
        try:
            with os.scandir(loc_path) as it:
                for de in it:
                    name = de.name
                    is_hidden = name.startswith(".")
                    if is_hidden and not show_hidden:
                        continue
                    try:
                        full_path = Path(de.path)
                        real_key = os.path.realpath(de.path)
                    except OSError:
                        continue
                    if real_key in seen_real:
                        continue
                    seen_real.add(real_key)
                    try:
                        st = de.stat(follow_symlinks=True)
                        is_dir = stat.S_ISDIR(st.st_mode)
                        size = 0 if is_dir else int(st.st_size)
                        mtime = float(st.st_mtime)
                    except OSError:
                        is_dir = False
                        size = 0
                        mtime = 0.0
                    ctype = "inode/directory" if is_dir else ""
                    icon_name, type_key = classify_file_icon(name, is_dir, full_path, dirs, ctype)
                    try:
                        c_uri = full_path.as_uri()
                    except ValueError:
                        c_uri = f"file://{full_path}"
                    entries.append(
                        FileEntry(
                            name=name,
                            display_name=name,
                            uri=c_uri,
                            path=str(full_path),
                            is_dir=is_dir,
                            is_hidden=is_hidden,
                            size=size,
                            mtime=mtime,
                            content_type=ctype,
                            icon_name=icon_name,
                            type_key=type_key,
                            source_location=str(loc_path),
                        )
                    )
        except OSError:
            continue
    return entries


@dataclass
class DriveEntry:
    name: str
    mount_path: str
    uri: str
    icon_name: str
    total_bytes: int
    free_bytes: int
    used_bytes: int
    is_removable: bool

    @property
    def used_fraction(self) -> float:
        if self.total_bytes <= 0:
            return 0.0
        return max(0.0, min(1.0, self.used_bytes / self.total_bytes))


@dataclass
class TemplateEntry:
    name: str
    filename: str
    path: Path
    icon_name: str
    is_dir: bool = False


@dataclass(frozen=True)
class SelectionSummary:
    total_count: int
    file_count: int
    folder_count: int
    total_file_bytes: int

    @property
    def has_files(self) -> bool:
        return self.file_count > 0

    @property
    def has_folders(self) -> bool:
        return self.folder_count > 0

    @property
    def files_only(self) -> bool:
        return self.file_count > 0 and self.folder_count == 0

    @property
    def folders_only(self) -> bool:
        return self.folder_count > 0 and self.file_count == 0


def summarize_selection(entries: list[FileEntry]) -> SelectionSummary:
    """Aggregate count and total file size across selected entries."""
    file_count = 0
    folder_count = 0
    total_bytes = 0
    for e in entries:
        if e.is_dir:
            folder_count += 1
        else:
            file_count += 1
            if e.size > 0:
                total_bytes += int(e.size)
    return SelectionSummary(
        total_count=len(entries),
        file_count=file_count,
        folder_count=folder_count,
        total_file_bytes=total_bytes,
    )


def get_xdg_dirs() -> dict[str, Path]:
    home = Path.home()

    def _xdg(kind: GLib.UserDirectory, fallback: str) -> Path:
        try:
            p = GLib.get_user_special_dir(kind)
            if p and Path(p).exists():
                return Path(p)
        except Exception:
            pass
        return home / fallback

    return {
        "home": home,
        "desktop": _xdg(GLib.UserDirectory.DIRECTORY_DESKTOP, "Desktop"),
        "documents": _xdg(GLib.UserDirectory.DIRECTORY_DOCUMENTS, "Documents"),
        "downloads": _xdg(GLib.UserDirectory.DIRECTORY_DOWNLOAD, "Downloads"),
        "music": _xdg(GLib.UserDirectory.DIRECTORY_MUSIC, "Music"),
        "pictures": _xdg(GLib.UserDirectory.DIRECTORY_PICTURES, "Pictures"),
        "videos": _xdg(GLib.UserDirectory.DIRECTORY_VIDEOS, "Videos"),
        "public": _xdg(GLib.UserDirectory.DIRECTORY_PUBLIC_SHARE, "Public"),
        "templates": _xdg(GLib.UserDirectory.DIRECTORY_TEMPLATES, "Templates"),
    }


def special_folder_icon(path: Path, xdg: dict[str, Path]) -> str:
    try:
        rp = path.resolve()
    except OSError:
        rp = path
    mapping = [
        ("home", "user-home"),
        ("desktop", "user-desktop"),
        ("documents", "folder-documents"),
        ("downloads", "folder-download"),
        ("music", "folder-music"),
        ("pictures", "folder-pictures"),
        ("videos", "folder-videos"),
        ("public", "folder-publicshare"),
        ("templates", "folder-templates"),
    ]
    for key, icon in mapping:
        try:
            if rp == xdg[key].resolve():
                return icon
        except OSError:
            pass
    return "folder"


def classify_file_icon(name: str, is_dir: bool, path: Path | None, xdg: dict[str, Path], content_type: str = "") -> tuple[str, str]:
    """Return (icon_name, i18n_type_key) aligned with Aero7-Glass icon theme."""
    if is_dir:
        if path is not None:
            return special_folder_icon(path, xdg), "type.folder"
        return "folder", "type.folder"

    ext = Path(name).suffix.lower()
    low = name.lower()
    if low.endswith((".tar.gz", ".tar.xz", ".tar.bz2", ".tar.zst")) or ext in ARCHIVE_EXTS:
        return "application-x-archive", "type.archive"
    if ext == ".pdf" or content_type == "application/pdf":
        return "application-pdf", "type.document"
    if ext in IMAGE_EXTS or content_type.startswith("image/"):
        return "image-x-generic", "type.image"
    if ext in AUDIO_EXTS or content_type.startswith("audio/"):
        return "audio-x-generic", "type.audio"
    if ext in VIDEO_EXTS or content_type.startswith("video/"):
        return "video-x-generic", "type.video"
    if ext == ".desktop" or content_type == "application/x-desktop":
        return "application-x-executable", "type.shortcut"
    if ext in SCRIPT_EXTS or content_type in ("application/x-executable", "application/x-shellscript"):
        return "text-x-script", "type.script"
    if ext in TEXT_EXTS or content_type.startswith("text/"):
        return "text-x-generic", "type.document"
    return "text-x-generic", "type.file"


def format_size(size: int) -> str:
    if size < 0:
        return ""
    if size < 1024:
        return f"{size} B"
    size_f = float(size)
    for unit in ("KB", "MB", "GB", "TB"):
        size_f /= 1024.0
        if size_f < 1024.0 or unit == "TB":
            return f"{size_f:.1f} {unit}" if size_f < 100 else f"{size_f:.0f} {unit}"
    return f"{size} B"


def format_rate(bytes_per_sec: float) -> str:
    if bytes_per_sec <= 0:
        return "0 B/s"
    if bytes_per_sec < 1024:
        return f"{bytes_per_sec:.0f} B/s"
    val = float(bytes_per_sec)
    for unit in ("KB/s", "MB/s", "GB/s"):
        val /= 1024.0
        if val < 1024.0 or unit == "GB/s":
            return f"{val:.1f} {unit}" if val < 100 else f"{val:.0f} {unit}"
    return f"{bytes_per_sec:.0f} B/s"


def compute_dir_stats(
    root_path: str | Path,
    cancel_event: threading.Event | None = None,
    on_progress: Callable[[int, int, int], None] | None = None,
    progress_interval: float = 0.08,
) -> tuple[int, int, int]:
    """
    Iteratively calculate (total_bytes, file_count, folder_count) under root_path.
    Never follows symlinks (avoids infinite directory loops) and respects cancel_event.
    """
    total_bytes = 0
    file_count = 0
    folder_count = 0
    stack: list[str] = [str(root_path)]
    last_emit = time.monotonic()

    while stack:
        if cancel_event is not None and cancel_event.is_set():
            break
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    if cancel_event is not None and cancel_event.is_set():
                        break
                    try:
                        if entry.is_symlink():
                            file_count += 1
                            try:
                                total_bytes += entry.stat(follow_symlinks=False).st_size
                            except OSError:
                                pass
                        elif entry.is_dir(follow_symlinks=False):
                            folder_count += 1
                            stack.append(entry.path)
                        else:
                            file_count += 1
                            try:
                                total_bytes += entry.stat(follow_symlinks=False).st_size
                            except OSError:
                                pass
                    except OSError:
                        continue
                    if on_progress is not None:
                        now = time.monotonic()
                        if now - last_emit >= progress_interval:
                            last_emit = now
                            on_progress(total_bytes, file_count, folder_count)
        except OSError:
            continue

    if on_progress is not None and (cancel_event is None or not cancel_event.is_set()):
        on_progress(total_bytes, file_count, folder_count)
    return total_bytes, file_count, folder_count


def format_mtime(ts: float) -> str:
    if ts <= 0:
        return ""
    try:
        dt = datetime.datetime.fromtimestamp(ts)
        return dt.strftime("%Y/%m/%d %H:%M")
    except Exception:
        return ""


def parse_trashinfo_text(text: str) -> tuple[str | None, str]:
    """Parse FreeDesktop `.trashinfo` content into `(original_path, deletion_date)`."""
    orig_path: str | None = None
    del_date: str = ""
    in_section = False
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            in_section = line.lower() == "[trash info]"
            continue
        if not in_section or "=" not in line:
            continue
        key, val = line.split("=", 1)
        k = key.strip()
        v = val.strip()
        if k == "Path" and v:
            orig_path = urllib.parse.unquote(v)
        elif k == "DeletionDate" and v:
            del_date = v
    return orig_path, del_date


def read_trashinfo_for_name(
    name: str,
    *,
    trash_dir: Path | None = None,
) -> tuple[str | None, str]:
    """Read `~/.local/share/Trash/info/<name>.trashinfo` as pure-stdlib fallback."""
    if not name:
        return None, ""
    base = trash_dir if trash_dir is not None else (Path.home() / ".local" / "share" / "Trash")
    info_dir = base / "info"
    candidates = [name]
    unq = urllib.parse.unquote(name)
    if unq != name:
        candidates.append(unq)
    for cand in candidates:
        safe = os.path.basename(cand)
        if not safe or safe in (".", ".."):
            continue
        info_path = info_dir / f"{safe}.trashinfo"
        if info_path.is_file():
            try:
                return parse_trashinfo_text(info_path.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                return None, ""
    return None, ""


def format_trash_original_location(orig_path: str | None) -> str:
    """Return Win7 Recycle Bin 'Original Location' (parent directory of trashed item)."""
    if not orig_path:
        return ""
    cleaned = str(orig_path).rstrip("/")
    if not cleaned:
        return "/"
    parent = os.path.dirname(cleaned)
    return parent or cleaned


def format_trash_deletion_date(raw: str | None) -> str:
    """Format FreeDesktop ISO `DeletionDate` (YYYY-MM-DDTHH:MM:SS) to Win7 column text."""
    s = (raw or "").strip()
    if not s:
        return ""
    try:
        dt = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt.strftime("%Y/%m/%d %H:%M")
    except Exception:
        return s.replace("T", " ")[:16]


def is_trash_full() -> bool:
    try:
        gfile = Gio.File.new_for_uri(TRASH_URI)
        info = gfile.query_info("trash::item-count", Gio.FileQueryInfoFlags.NONE, None)
        return info.get_attribute_uint32("trash::item-count") > 0
    except Exception:
        return False


def list_directory(
    uri: str,
    show_hidden: bool = False,
    *,
    config_path: Path | None = None,
) -> list[FileEntry]:
    xdg = get_xdg_dirs()
    entries: list[FileEntry] = []

    if uri == RECENT_URI:
        return list_recent_files(xdg)
    if uri == NETWORK_URI:
        return list_network_mounts()
    if uri == LIBRARIES_URI:
        return list_libraries(xdg, config_path=config_path)
    if is_library_uri(uri):
        lib_id = library_id_from_uri(uri)
        if lib_id:
            return list_library_entries(
                lib_id,
                show_hidden=show_hidden,
                xdg=xdg,
                config_path=config_path,
            )
        return entries

    gfile = Gio.File.new_for_uri(uri)
    attrs = (
        "standard::name,standard::display-name,standard::type,standard::size,"
        "standard::is-hidden,standard::content-type,time::modified,"
        "trash::orig-path,trash::deletion-date"
    )
    try:
        enum = gfile.enumerate_children(attrs, Gio.FileQueryInfoFlags.NONE, None)
    except Exception:
        return entries

    while True:
        try:
            info = enum.next_file(None)
        except Exception:
            break
        if info is None:
            break
        name = info.get_name() or ""
        display = info.get_display_name() or name
        is_hidden = (
            (info.get_is_hidden() if info.has_attribute("standard::is-hidden") else False)
            or name.startswith(".")
        )
        if is_hidden and not show_hidden and not uri.startswith("trash:"):
            continue
        ftype = info.get_file_type()
        is_dir = ftype == Gio.FileType.DIRECTORY
        size = (
            int(info.get_size())
            if (not is_dir and info.has_attribute("standard::size"))
            else 0
        )
        try:
            dt = info.get_modification_date_time()
            mtime = float(dt.to_unix()) if dt else 0.0
        except Exception:
            mtime = 0.0
        ctype = (info.get_content_type() or "") if info.has_attribute("standard::content-type") else ""
        child = enum.get_child(info)
        c_uri = child.get_uri()
        c_path = child.get_path()
        p_obj = Path(c_path) if c_path else None
        icon_name, type_key = classify_file_icon(display, is_dir, p_obj, xdg, ctype)
        orig_path: str | None = None
        del_date: str = ""
        if uri.startswith("trash:"):
            try:
                if info.has_attribute("trash::orig-path"):
                    orig_path = info.get_attribute_byte_string("trash::orig-path")
            except Exception:
                orig_path = None
            try:
                if info.has_attribute("trash::deletion-date"):
                    del_date = (
                        info.get_attribute_string("trash::deletion-date")
                        or info.get_attribute_as_string("trash::deletion-date")
                        or ""
                    )
            except Exception:
                del_date = ""
            if not orig_path or not del_date:
                fb_orig, fb_del = read_trashinfo_for_name(name)
                if not orig_path and fb_orig:
                    orig_path = fb_orig
                if not del_date and fb_del:
                    del_date = fb_del

        entries.append(
            FileEntry(
                name=name,
                display_name=display,
                uri=c_uri,
                path=c_path,
                is_dir=is_dir,
                is_hidden=is_hidden,
                size=size,
                mtime=mtime,
                content_type=ctype,
                icon_name=icon_name,
                type_key=type_key,
                trash_orig_path=orig_path,
                trash_deletion_date=del_date,
            )
        )
    try:
        enum.close(None)
    except Exception:
        pass
    return entries


def list_recent_files(xdg: dict[str, Path]) -> list[FileEntry]:
    xbel = Path.home() / ".local/share/recently-used.xbel"
    entries: list[FileEntry] = []
    if not xbel.is_file():
        return entries
    try:
        root = ET.parse(xbel).getroot()
    except Exception:
        return entries
    seen: set[str] = set()
    for bm in reversed(root.findall("bookmark")):
        href = bm.attrib.get("href", "")
        if not href.startswith("file://") or href in seen:
            continue
        seen.add(href)
        path_str = urllib.parse.unquote(urllib.parse.urlparse(href).path)
        p = Path(path_str)
        if not p.exists():
            continue
        try:
            st = p.stat()
        except OSError:
            continue
        is_dir = stat.S_ISDIR(st.st_mode)
        icon_name, type_key = classify_file_icon(p.name, is_dir, p, xdg)
        entries.append(
            FileEntry(
                name=p.name,
                display_name=p.name,
                uri=p.as_uri(),
                path=str(p),
                is_dir=is_dir,
                is_hidden=p.name.startswith("."),
                size=0 if is_dir else st.st_size,
                mtime=st.st_mtime,
                content_type="",
                icon_name=icon_name,
                type_key=type_key,
            )
        )
        if len(entries) >= 40:
            break
    return entries


def list_libraries(
    xdg: dict[str, Path],
    *,
    config_path: Path | None = None,
) -> list[FileEntry]:
    """Return configured Win7 Libraries as virtual `aero7://library/<id>` entries."""
    libs = load_libraries(xdg, config_path=config_path)
    entries: list[FileEntry] = []
    for lib in libs:
        first_loc = Path(lib.locations[0]).expanduser() if lib.locations else None
        mtime = 0.0
        if first_loc is not None:
            try:
                if first_loc.exists():
                    mtime = float(first_loc.stat().st_mtime)
            except OSError:
                mtime = 0.0
        entries.append(
            FileEntry(
                name=lib.lib_id,
                display_name=lib.name,
                uri=lib.uri,
                path=str(first_loc) if first_loc is not None else None,
                is_dir=True,
                is_hidden=False,
                size=0,
                mtime=mtime,
                content_type="inode/directory",
                icon_name=lib.icon_name,
                type_key="type.library",
            )
        )
    return entries


def list_network_mounts() -> list[FileEntry]:
    entries: list[FileEntry] = []
    vm = Gio.VolumeMonitor.get()
    for mount in vm.get_mounts():
        root = mount.get_root()
        uri = root.get_uri()
        if uri.startswith(("smb://", "sftp://", "ftp://", "dav://", "davs://", "nfs://")):
            entries.append(
                FileEntry(
                    name=mount.get_name(),
                    display_name=mount.get_name(),
                    uri=uri,
                    path=root.get_path(),
                    is_dir=True,
                    is_hidden=False,
                    size=0,
                    mtime=0.0,
                    content_type="inode/directory",
                    icon_name="network-workgroup",
                    type_key="type.folder",
                )
            )
    return entries


def list_computer_drives(root_label: str = "Local Disk (/)") -> tuple[list[DriveEntry], list[DriveEntry]]:
    """Return (hard_drives, removable_drives) with real disk_usage metrics."""
    hard: list[DriveEntry] = []
    removable: list[DriveEntry] = []
    seen_paths: set[str] = set()

    # Always include root system partition first (Windows 7 System Disk icon!)
    try:
        du = shutil.disk_usage("/")
        hard.append(
            DriveEntry(
                name=root_label,
                mount_path="/",
                uri="file:///",
                icon_name="drive-harddisk-system",
                total_bytes=du.total,
                free_bytes=du.free,
                used_bytes=du.used,
                is_removable=False,
            )
        )
        seen_paths.add("/")
    except OSError:
        pass

    vm = Gio.VolumeMonitor.get()
    for mount in vm.get_mounts():
        root = mount.get_root()
        mpath = root.get_path()
        if not mpath or mpath in seen_paths:
            continue
        if mpath.startswith(("/boot", "/snap", "/run/user")):
            continue
        try:
            du = shutil.disk_usage(mpath)
        except OSError:
            continue
        if du.total <= 0:
            continue
        seen_paths.add(mpath)
        vol = mount.get_volume()
        drv = vol.get_drive() if vol else None
        is_rem = bool((drv and drv.is_removable()) or mpath.startswith(("/run/media", "/media")))
        name = mount.get_name() or Path(mpath).name or mpath
        icon_name = "drive-removable-media" if is_rem else "drive-harddisk"
        if "cd" in name.lower() or "dvd" in name.lower() or "iso" in name.lower():
            icon_name = "drive-optical"
            is_rem = True
        entry = DriveEntry(
            name=name,
            mount_path=mpath,
            uri=root.get_uri(),
            icon_name=icon_name,
            total_bytes=du.total,
            free_bytes=du.free,
            used_bytes=du.used,
            is_removable=is_rem,
        )
        if is_rem:
            removable.append(entry)
        else:
            hard.append(entry)

    return hard, removable


def format_display_label(entry: FileEntry, hide_extensions: bool = False) -> str:
    """Return display label honoring Windows 7 'Hide extensions for known file types'."""
    name = entry.display_name
    if not hide_extensions or entry.is_dir or not name:
        return name
    p = Path(name)
    suffix = p.suffix.lower()
    if suffix and p.stem and not name.startswith(".") and suffix in KNOWN_HIDE_EXTS:
        return name[: -len(p.suffix)]
    return name


def classify_folder_kind(
    path: str | None,
    xdg: dict[str, Path],
    entries: list[FileEntry] | None = None,
) -> str:
    """Classify local folder into 'pictures', 'music', 'videos', 'documents', or 'folder'."""
    if path:
        try:
            rp = Path(path).resolve()
        except OSError:
            rp = Path(path)
        for key in ("pictures", "music", "videos", "documents"):
            target = xdg.get(key)
            if target is None:
                continue
            try:
                rt = target.resolve()
            except OSError:
                rt = target
            if rp == rt or rt in rp.parents:
                return key
    if entries:
        files = [e for e in entries if not e.is_dir]
        if files:
            img_n = sum(1 for e in files if Path(e.name).suffix.lower() in IMAGE_EXTS or e.content_type.startswith("image/"))
            aud_n = sum(1 for e in files if Path(e.name).suffix.lower() in AUDIO_EXTS or e.content_type.startswith("audio/"))
            if img_n > 0 and img_n * 10 >= len(files) * 6:
                return "pictures"
            if aud_n > 0 and aud_n * 10 >= len(files) * 6:
                return "music"
    return "folder"


def get_computer_summary() -> dict[str, str]:
    """Read host, workgroup, memory, and CPU summary for Computer Details Pane."""
    hostname = socket.gethostname() or "Linux"
    workgroup = "WORKGROUP"
    smb_conf = Path("/etc/samba/smb.conf")
    if smb_conf.is_file():
        try:
            for line in smb_conf.read_text(encoding="utf-8", errors="ignore").splitlines():
                s = line.strip()
                if s.lower().startswith("workgroup") and "=" in s:
                    val = s.split("=", 1)[1].strip()
                    if val:
                        workgroup = val
                        break
        except OSError:
            pass

    memory = ""
    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        try:
            for line in meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.startswith("MemTotal:"):
                    parts = line.split()
                    if len(parts) >= 2:
                        kb = int(parts[1])
                        gb = kb / (1024.0 * 1024.0)
                        memory = f"{gb:.2f} GB"
                    break
        except Exception:
            pass

    processor = ""
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.is_file():
        try:
            for line in cpuinfo.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.lower().startswith("model name") and ":" in line:
                    processor = line.split(":", 1)[1].strip()
                    break
        except OSError:
            pass
    if not processor:
        processor = platform.processor() or platform.machine() or ""

    return {
        "hostname": hostname,
        "workgroup": workgroup,
        "memory": memory,
        "processor": processor,
    }


def list_subdirectories(path: str, limit: int = 36, show_hidden: bool = False) -> list[tuple[str, str]]:
    """Return sorted [(display_name, uri)] of immediate subfolders for breadcrumb dropdowns."""
    out: list[tuple[str, str]] = []
    p = Path(path)
    if not p.is_dir():
        return out
    try:
        for child in sorted(p.iterdir(), key=lambda c: c.name.lower()):
            if not show_hidden and child.name.startswith("."):
                continue
            if child.is_dir():
                out.append((child.name, child.as_uri()))
                if len(out) >= limit:
                    break
    except OSError:
        pass
    return out


def unique_dest_path(dest_dir: Path, name: str) -> Path:
    cand = dest_dir / name
    if not cand.exists() and not cand.is_symlink():
        return cand
    is_dir = cand.is_dir() and not cand.is_symlink()
    stem = cand.stem if not is_dir else name
    suffix = cand.suffix if not is_dir else ""
    idx = 2
    while True:
        cand = dest_dir / f"{stem} ({idx}){suffix}"
        if not cand.exists() and not cand.is_symlink():
            return cand
        idx += 1


def create_folder(parent_path: str, folder_name: str) -> Path:
    dest = unique_dest_path(Path(parent_path), folder_name.strip() or "New folder")
    dest.mkdir(parents=False, exist_ok=False)
    return dest


def create_text_file(parent_path: str, filename: str) -> Path:
    dest = unique_dest_path(Path(parent_path), filename.strip() or "New Text Document.txt")
    dest.write_bytes(b"")
    return dest


def create_markdown_file(parent_path: str, filename: str = "New Markdown Document.md") -> Path:
    clean = filename.strip() or "New Markdown Document.md"
    dest = unique_dest_path(Path(parent_path), clean)
    heading = dest.stem or "Document"
    dest.write_bytes(f"# {heading}\n\n".encode("utf-8"))
    return dest


def create_shell_script(parent_path: str, filename: str = "New Shell Script.sh") -> Path:
    clean = filename.strip() or "New Shell Script.sh"
    dest = unique_dest_path(Path(parent_path), clean)
    dest.write_bytes(b"#!/usr/bin/env bash\n\n")
    try:
        cur_mode = stat.S_IMODE(dest.stat().st_mode)
        exec_bits = ((cur_mode & 0o444) >> 2) | stat.S_IXUSR
        os.chmod(dest, cur_mode | exec_bits)
    except OSError:
        pass
    return dest


def create_desktop_shortcut(parent_path: str, filename: str = "New Shortcut.desktop") -> Path:
    clean = filename.strip() or "New Shortcut.desktop"
    dest = unique_dest_path(Path(parent_path), clean)
    title = dest.stem or "New Shortcut"
    content = (
        "[Desktop Entry]\n"
        "Version=1.0\n"
        "Type=Application\n"
        f"Name={title}\n"
        "Comment=\n"
        "Exec=\n"
        "Icon=application-x-executable\n"
        "Terminal=false\n"
    )
    dest.write_bytes(content.encode("utf-8"))
    try:
        cur_mode = stat.S_IMODE(dest.stat().st_mode)
        exec_bits = ((cur_mode & 0o444) >> 2) | stat.S_IXUSR
        os.chmod(dest, cur_mode | exec_bits)
    except OSError:
        pass
    return dest


def create_builtin_item(parent_path: str, kind: str, filename: str | None = None) -> Path:
    """Create a built-in New menu item ('folder', 'txt', 'md', 'sh', 'desktop')."""
    if kind == "folder":
        return create_folder(parent_path, filename or "New folder")
    if kind == "txt":
        return create_text_file(parent_path, filename or "New Text Document.txt")
    if kind == "md":
        return create_markdown_file(parent_path, filename or "New Markdown Document.md")
    if kind == "sh":
        return create_shell_script(parent_path, filename or "New Shell Script.sh")
    if kind == "desktop":
        return create_desktop_shortcut(parent_path, filename or "New Shortcut.desktop")
    raise ValueError(f"Unsupported built-in template kind: {kind}")


def get_templates_dir() -> Path | None:
    """
    Resolve XDG user templates directory via GLib.UserDirectory.DIRECTORY_TEMPLATES.
    Guards against XDG's disabled sentinel where XDG_TEMPLATES_DIR == $HOME.
    """
    home = Path.home()
    try:
        home_resolved = home.resolve()
    except OSError:
        home_resolved = home

    cand: Path | None = None
    try:
        raw = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_TEMPLATES)
        if raw:
            cand = Path(raw)
    except Exception:
        cand = None

    if cand is None:
        fallback = home / "Templates"
        if fallback.is_dir():
            cand = fallback

    if cand is None or not cand.is_dir():
        return None
    try:
        if cand.resolve() == home_resolved:
            return None
    except OSError:
        pass
    return cand


def list_xdg_templates(templates_dir: Path | None = None, limit: int = 32) -> list[TemplateEntry]:
    """Scan the XDG Templates directory and return sorted user custom template entries."""
    tdir = templates_dir if templates_dir is not None else get_templates_dir()
    if tdir is None or not tdir.is_dir():
        return []
    try:
        if tdir.resolve() == Path.home().resolve():
            return []
    except OSError:
        pass

    xdg = get_xdg_dirs()
    out: list[TemplateEntry] = []
    try:
        children = sorted(tdir.iterdir(), key=lambda c: c.name.lower())
    except OSError:
        return out

    for child in children:
        name = child.name
        if not name or name.startswith(".") or name.endswith("~"):
            continue
        try:
            is_dir = child.is_dir()
            if not is_dir and not child.is_file():
                continue
        except OSError:
            continue
        icon_name, _type_key = classify_file_icon(name, is_dir, child if is_dir else None, xdg)
        out.append(
            TemplateEntry(
                name=name,
                filename=name,
                path=child,
                icon_name=icon_name,
                is_dir=is_dir,
            )
        )
        if len(out) >= limit:
            break
    return out


def create_from_template(parent_path: str, template_path: str | Path) -> Path:
    """Copy a user XDG template file or directory into `parent_path` with a unique name."""
    src = Path(template_path)
    parent = Path(parent_path)
    if not src.exists():
        raise FileNotFoundError(f"Template not found: {src}")
    if not parent.is_dir():
        raise NotADirectoryError(f"Destination is not a directory: {parent}")

    base_name = src.name
    if not base_name or "/" in base_name or "\\" in base_name or base_name in (".", ".."):
        raise ValueError(f"Invalid template name: {base_name}")

    dest = unique_dest_path(parent, base_name)
    if src.is_dir():
        shutil.copytree(str(src), str(dest), symlinks=True)
    else:
        shutil.copy2(str(src), str(dest))
        try:
            os.utime(dest, None)
        except OSError:
            pass
    return dest


def rename_entry(entry: FileEntry, new_name: str) -> str | None:
    clean = new_name.strip()
    if not clean or "/" in clean or "\\" in clean or clean in (".", ".."):
        return None
    if clean == entry.display_name or clean == entry.name:
        return entry.uri
    gfile = Gio.File.new_for_uri(entry.uri)
    renamed = gfile.set_display_name(clean, None)
    try:
        return renamed.get_uri() if renamed is not None else None
    except Exception:
        return None


def trash_entries(entries: list[FileEntry]) -> int:
    count = 0
    for e in entries:
        try:
            Gio.File.new_for_uri(e.uri).trash(None)
            count += 1
        except Exception:
            pass
    return count


def _gio_delete_recursive(gfile: Gio.File) -> None:
    """Recursively delete a Gio.File so non-empty folders in trash:/// or GVFS succeed."""
    try:
        info = gfile.query_info(
            "standard::type",
            Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS,
            None,
        )
        if info.get_file_type() == Gio.FileType.DIRECTORY:
            enum = gfile.enumerate_children(
                "standard::name,standard::type",
                Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS,
                None,
            )
            try:
                while True:
                    child_info = enum.next_file(None)
                    if child_info is None:
                        break
                    child = gfile.get_child(child_info.get_name())
                    if child_info.get_file_type() == Gio.FileType.DIRECTORY:
                        _gio_delete_recursive(child)
                    else:
                        child.delete(None)
            finally:
                enum.close(None)
    except Exception:
        pass
    gfile.delete(None)


def delete_permanently(entries: list[FileEntry]) -> int:
    count = 0
    for e in entries:
        try:
            if e.path and Path(e.path).is_dir() and not Path(e.path).is_symlink():
                shutil.rmtree(e.path)
            else:
                _gio_delete_recursive(Gio.File.new_for_uri(e.uri))
            count += 1
        except Exception:
            pass
    return count


def restore_from_trash_detailed(entries: list[FileEntry]) -> tuple[int, list[str]]:
    count = 0
    errors: list[str] = []
    for e in entries:
        if not e.trash_orig_path:
            errors.append(f"{e.display_name}: original path unavailable")
            continue
        try:
            src = Gio.File.new_for_uri(e.uri)
            dst_path = Path(e.trash_orig_path)
            dst_path.parent.mkdir(parents=True, exist_ok=True)
            dst_path = unique_dest_path(dst_path.parent, dst_path.name)
            dst = Gio.File.new_for_path(str(dst_path))
            src.move(dst, Gio.FileCopyFlags.NONE, None, None, None)
            count += 1
        except Exception as exc:
            errors.append(f"{e.display_name}: {exc}")
    return count, errors


def restore_from_trash(entries: list[FileEntry]) -> int:
    count, _errors = restore_from_trash_detailed(entries)
    return count


def empty_trash() -> int:
    items = list_directory(TRASH_URI, show_hidden=True)
    return delete_permanently(items)


def paste_entries(src_uris: list[str], dest_dir_path: str, is_cut: bool) -> int:
    dest_dir = Path(dest_dir_path)
    if not dest_dir.is_dir():
        return 0
    done = 0
    for uri in src_uris:
        src_file = Gio.File.new_for_uri(uri)
        src_path_str = src_file.get_path()
        if not src_path_str:
            continue
        src_p = Path(src_path_str)
        if not src_p.exists():
            continue
        target = unique_dest_path(dest_dir, src_p.name)
        try:
            if is_cut:
                shutil.move(str(src_p), str(target))
            elif src_p.is_dir():
                shutil.copytree(str(src_p), str(target), symlinks=True)
            else:
                shutil.copy2(str(src_p), str(target))
            done += 1
        except Exception:
            pass
    return done


def open_entry_default(uri: str) -> None:
    try:
        Gio.AppInfo.launch_default_for_uri(uri, None)
    except Exception:
        try:
            subprocess.Popen(["xdg-open", uri], start_new_session=True)
        except Exception:
            pass


def _is_aero7_dwm_session() -> bool:
    if os.environ.get("AERO7_DWM_PORTAL_SOCK") or os.environ.get("AERO7_DWM_SESSION"):
        return True
    for key in ("XDG_CURRENT_DESKTOP", "XDG_SESSION_DESKTOP", "DESKTOP_SESSION"):
        val = (os.environ.get(key) or "").lower()
        if "aero7-dwm" in val or "aero7_dwm" in val:
            return True
    return False


def open_terminal_in(path: str) -> None:
    cwd = path if path and Path(path).is_dir() else str(Path.home())
    local_cmd = Path.home() / ".local/bin/aero7-cmd"
    aero7_cmd_candidates: list[list[str]] = []
    if local_cmd.is_file() and os.access(local_cmd, os.X_OK):
        aero7_cmd_candidates.append([str(local_cmd), "--cwd", cwd])
    if shutil.which("aero7-cmd"):
        aero7_cmd_candidates.append(["aero7-cmd", "--cwd", cwd])

    standard_candidates: list[list[str]] = [
        ["ptyxis", "--working-directory", cwd],
        ["kgx", "--working-directory", cwd],
        ["gnome-terminal", f"--working-directory={cwd}"],
        ["xterm"],
    ]
    ordered = (
        aero7_cmd_candidates + standard_candidates
        if _is_aero7_dwm_session()
        else standard_candidates + aero7_cmd_candidates
    )
    for cmd in ordered:
        exe = cmd[0]
        if (os.path.isabs(exe) and os.access(exe, os.X_OK)) or shutil.which(exe):
            try:
                subprocess.Popen(cmd, cwd=cwd, start_new_session=True)
                return
            except Exception:
                pass


def open_control_panel(page: str | None = None) -> None:
    local_cp = Path.home() / ".local/bin/aero7-control-panel"
    if local_cp.is_file() and os.access(local_cp, os.X_OK):
        cmd = [str(local_cp)]
        if page:
            cmd.extend(["--page", page])
        try:
            subprocess.Popen(cmd, start_new_session=True)
            return
        except Exception:
            pass
    for cmd in (["gnome-control-center"], ["gnome-extensions", "prefs", "aero7-glass@aero7-theme"]):
        if shutil.which(cmd[0]):
            try:
                subprocess.Popen(cmd, start_new_session=True)
                return
            except Exception:
                pass


def open_image_preview(image_path: str) -> bool:
    """Open `image_path` in Aero7 Photo Viewer (falling back to default handler)."""
    p = Path(image_path)
    if not p.is_file():
        return False
    for cand in (
        Path.home() / ".local/bin/aero7-photo-viewer",
        Path("/usr/local/bin/aero7-photo-viewer"),
        Path("/usr/bin/aero7-photo-viewer"),
    ):
        if cand.is_file() and os.access(cand, os.X_OK):
            try:
                subprocess.Popen([str(cand), str(p)], start_new_session=True)
                return True
            except Exception:
                pass
    open_entry_default(p.as_uri())
    return True


def set_desktop_background(image_path: str) -> bool:
    """Set GNOME / Aero7 desktop background wallpaper to `image_path`."""
    p = Path(image_path)
    if not p.is_file():
        return False
    uri = p.as_uri()
    ok = False
    try:
        bg = Gio.Settings.new("org.gnome.desktop.background")
        bg.set_string("picture-uri", uri)
        try:
            bg.set_string("picture-uri-dark", uri)
        except Exception:
            pass
        ok = True
    except Exception:
        pass
    if not ok:
        gsettings_bin = shutil.which("gsettings")
        if gsettings_bin:
            try:
                subprocess.run(
                    [gsettings_bin, "set", "org.gnome.desktop.background", "picture-uri", uri],
                    check=False,
                    timeout=3.0,
                )
                subprocess.run(
                    [gsettings_bin, "set", "org.gnome.desktop.background", "picture-uri-dark", uri],
                    check=False,
                    timeout=3.0,
                )
                ok = True
            except Exception:
                pass
    return ok


def open_slideshow_in(path: str, selected_paths: list[str] | None = None) -> bool:
    """Launch Aero7 Photo Viewer slideshow for selected images or images in `path`."""
    images: list[Path] = []
    if selected_paths:
        for sp in selected_paths:
            p = Path(sp)
            if p.is_file() and p.suffix.lower() in IMAGE_EXTS:
                images.append(p)
    if not images and path:
        d = Path(path)
        if d.is_dir():
            try:
                images = sorted(
                    (c for c in d.iterdir() if c.is_file() and c.suffix.lower() in IMAGE_EXTS),
                    key=lambda c: c.name.lower(),
                )
            except OSError:
                images = []
    if not images:
        return False

    first = images[0]
    local_pv = Path.home() / ".local/bin/aero7-photo-viewer"
    if local_pv.is_file() and os.access(local_pv, os.X_OK):
        try:
            subprocess.Popen([str(local_pv), "--slideshow", str(first)], start_new_session=True)
            return True
        except Exception:
            pass
    open_entry_default(first.as_uri())
    return True


def play_all_media_in(path: str, selected_paths: list[str] | None = None) -> bool:
    """Play all audio/video files in selection or directory via installed media player."""
    media_exts = AUDIO_EXTS | VIDEO_EXTS
    tracks: list[Path] = []
    if selected_paths:
        for sp in selected_paths:
            p = Path(sp)
            if p.is_file() and p.suffix.lower() in media_exts:
                tracks.append(p)
    if not tracks and path:
        d = Path(path)
        if d.is_dir():
            try:
                tracks = sorted(
                    (c for c in d.iterdir() if c.is_file() and c.suffix.lower() in media_exts),
                    key=lambda c: c.name.lower(),
                )
            except OSError:
                tracks = []
    if not tracks:
        return False

    args = [str(t) for t in tracks[:64]]
    candidates = [
        str(Path.home() / ".local/bin/potplayer-linux"),
        "potplayer-linux",
        "rhythmbox",
        "totem",
        "vlc",
        "mpv",
    ]
    for bin_name in candidates:
        resolved = bin_name if Path(bin_name).is_file() else shutil.which(bin_name)
        if resolved and os.access(resolved, os.X_OK):
            try:
                subprocess.Popen([resolved, *args], start_new_session=True)
                return True
            except Exception:
                pass
    open_entry_default(tracks[0].as_uri())
    return True


def mount_network_location(
    uri: str,
    on_done: Callable[[bool, str], None] | None = None,
) -> None:
    """Asynchronously mount a Gio network location (smb://, sftp://, ftp://, dav://, nfs://)."""
    clean = uri.strip()
    if not clean:
        if on_done:
            on_done(False, "Empty address")
        return
    try:
        gfile = Gio.File.new_for_uri(clean)
    except Exception as exc:
        if on_done:
            on_done(False, str(exc))
        return

    def _finish(src_file, res) -> None:
        try:
            src_file.mount_enclosing_volume_finish(res)
            if on_done:
                on_done(True, clean)
        except Exception as exc:
            msg = str(exc)
            if "already mounted" in msg.lower():
                if on_done:
                    on_done(True, clean)
            elif on_done:
                on_done(False, msg)

    try:
        gfile.mount_enclosing_volume(Gio.MountMountFlags.NONE, None, None, _finish)
    except Exception as exc:
        if on_done:
            on_done(False, str(exc))

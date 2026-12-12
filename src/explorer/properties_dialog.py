#!/usr/bin/env python3
"""
Aero7 Explorer - Enhanced Windows 7 Dual-Tab File & Folder Properties Dialog

Provides:
  - Pure-Python POSIX permission reading/building/chmod helpers & iterative
    directory size/file/folder counting (zero third-party pip dependencies).
  - `Aero7PropertiesDialog(Aero7DialogWindow)`:
      * Classic Windows 7 "General" / "Permissions" dual-tab notebook (.aero7-tabs)
      * Background asynchronous recursive size + file/folder count calculation
        for directories with live throttled UI updates & clean cancel on close
      * Interactive Owner / Group / Others Read/Write/Execute permission matrix
        + classic "Allow executing file as program" toggle for regular files
      * Classic Win7 OK / Cancel / Apply footer with dirty-state tracking.
"""

from __future__ import annotations

import datetime
import os
import stat
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

try:
    import grp
    import pwd
except ImportError:  # Windows / non-POSIX dev hosts
    grp = None  # type: ignore[assignment]
    pwd = None  # type: ignore[assignment]

try:
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    gi.require_version("Gio", "2.0")
    from gi.repository import GLib, Gtk, Pango  # noqa: E402

    try:
        from aero7_window import (  # noqa: E402
            Aero7DialogWindow,
            make_color_icon,
            show_aero7_info_dialog,
        )
    except ImportError:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "apps" / "common"))
        from aero7_window import (  # noqa: E402
            Aero7DialogWindow,
            make_color_icon,
            show_aero7_info_dialog,
        )

    _HAS_GTK = True
except Exception:
    _HAS_GTK = False


ROLE_BITS: tuple[tuple[str, tuple[int, int, int]], ...] = (
    ("owner", (stat.S_IRUSR, stat.S_IWUSR, stat.S_IXUSR)),
    ("group", (stat.S_IRGRP, stat.S_IWGRP, stat.S_IXGRP)),
    ("others", (stat.S_IROTH, stat.S_IWOTH, stat.S_IXOTH)),
)


@dataclass
class PosixFileMeta:
    exists: bool
    is_dir: bool
    size: int
    mtime: float
    atime: float
    raw_mode: int
    imode: int
    symbolic: str
    octal: str
    owner: str
    group: str
    can_chmod: bool


def format_size(size: int) -> str:
    if size < 0:
        return "0 B"
    if size < 1024:
        return f"{size} B"
    val = float(size)
    for unit in ("KB", "MB", "GB", "TB"):
        val /= 1024.0
        if val < 1024.0 or unit == "TB":
            return f"{val:.1f} {unit}" if val < 100 else f"{val:.0f} {unit}"
    return f"{size} B"


def format_mtime(ts: float) -> str:
    if ts <= 0:
        return "—"
    try:
        return datetime.datetime.fromtimestamp(ts).strftime("%Y/%m/%d %H:%M")
    except Exception:
        return "—"


def compute_dir_stats(
    root_path: str | Path,
    cancel_event: threading.Event | None = None,
    on_progress: Callable[[int, int, int], None] | None = None,
    progress_interval: float = 0.08,
) -> tuple[int, int, int]:
    """
    Iteratively calculate (total_bytes, file_count, folder_count) under root_path.
    Does not follow symlinks (prevents infinite cycles) and stops immediately on cancel_event.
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


def read_posix_meta(path: str | Path | None) -> PosixFileMeta | None:
    """Read local file/directory stat metadata, owner/group names, and chmod eligibility."""
    if not path:
        return None
    p = Path(path)
    try:
        st = p.stat()
    except OSError:
        try:
            st = p.lstat()
        except OSError:
            return None

    imode = stat.S_IMODE(st.st_mode)
    owner_name = str(st.st_uid)
    group_name = str(st.st_gid)
    if pwd is not None:
        try:
            owner_name = pwd.getpwuid(st.st_uid).pw_name
        except KeyError:
            pass
    if grp is not None:
        try:
            group_name = grp.getgrgid(st.st_gid).gr_name
        except KeyError:
            pass

    geteuid = getattr(os, "geteuid", None)
    if geteuid is not None:
        euid = geteuid()
        can_chmod = (euid == 0) or (euid == st.st_uid)
    else:
        can_chmod = True

    if stat.S_ISLNK(st.st_mode):
        can_chmod = False

    return PosixFileMeta(
        exists=True,
        is_dir=stat.S_ISDIR(st.st_mode),
        size=0 if stat.S_ISDIR(st.st_mode) else st.st_size,
        mtime=st.st_mtime,
        atime=st.st_atime,
        raw_mode=st.st_mode,
        imode=imode,
        symbolic=stat.filemode(st.st_mode),
        octal=f"{imode:04o}",
        owner=owner_name,
        group=group_name,
        can_chmod=can_chmod,
    )


def build_mode_from_matrix(
    base_imode: int,
    matrix: dict[str, tuple[bool, bool, bool]],
) -> int:
    """Combine preserved special bits (setuid/setgid/sticky) with updated rwx flags."""
    special = base_imode & ~0o777
    rwx = 0
    for role, (r_bit, w_bit, x_bit) in ROLE_BITS:
        r_on, w_on, x_on = matrix.get(role, (False, False, False))
        if r_on:
            rwx |= r_bit
        if w_on:
            rwx |= w_bit
        if x_on:
            rwx |= x_bit
    return special | rwx


def format_mode_preview(raw_mode: int, new_imode: int) -> tuple[str, str]:
    """Return (symbolic_str, octal_str) reflecting new_imode on original file type bits."""
    ftype = stat.S_IFMT(raw_mode)
    sym = stat.filemode(ftype | new_imode)
    return sym, f"{new_imode:04o}"


if _HAS_GTK:

    class Aero7PropertiesDialog(Aero7DialogWindow):
        """
        Classic Windows 7 Ultimate Dual-Tab ('General' / 'Permissions') Properties Dialog.
        """

        def __init__(
            self,
            parent: Gtk.Window | None,
            entry: Any,
            i18n: Any,
            on_changed: Callable[[], None] | None = None,
        ) -> None:
            self.entry = entry
            self.i18n = i18n
            self.t = i18n.t
            self._on_changed = on_changed

            super().__init__(
                parent,
                title=self.t("dlg.props_title", name=entry.display_name),
                icon_name=entry.icon_name or "system-file-manager",
                width=428,
                height=-1,
                modal=True,
                resizable=False,
                white_client=False,
                close_on_escape=True,
            )

            self._cancel_event = threading.Event()
            self._alive = True
            self._syncing_perms = False
            self._meta = read_posix_meta(entry.path)
            self._disk_imode = self._meta.imode if self._meta else 0
            self._perm_checks: dict[str, tuple[Gtk.CheckButton, Gtk.CheckButton, Gtk.CheckButton]] = {}
            self._chk_exec_program: Gtk.CheckButton | None = None
            self._btn_apply: Gtk.Button | None = None

            self._build_ui()
            self.connect("close-request", self._on_close_request)
            self.connect("destroy", self._on_destroy)

            if entry.is_dir and entry.path:
                self._start_dir_stats_worker(entry.path)

            self.present()

        def _build_ui(self) -> None:
            t = self.t
            wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            wrap.add_css_class("aero7-props-wrap")
            wrap.set_vexpand(True)

            self.notebook = Gtk.Notebook()
            self.notebook.add_css_class("aero7-tabs")
            self.notebook.add_css_class("aero7-props-notebook")
            self.notebook.set_vexpand(True)

            general_page = self._build_general_tab()
            perms_page = self._build_permissions_tab()

            self.notebook.append_page(general_page, Gtk.Label(label=t("props.tab_general")))
            self.notebook.append_page(perms_page, Gtk.Label(label=t("props.tab_permissions")))

            wrap.append(self.notebook)
            self.client_box.append(wrap)

            btns = self.add_footer_buttons(
                [
                    (t("dlg.ok"), self._on_ok, True),
                    (t("dlg.cancel"), self.close, False),
                    (t("dlg.apply"), self._on_apply, False),
                ]
            )
            self._btn_apply = btns[2]
            self._btn_apply.set_sensitive(False)
            btns[0].grab_focus()

        def _build_general_tab(self) -> Gtk.Widget:
            t = self.t
            entry = self.entry
            meta = self._meta

            page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=11)
            page.add_css_class("aero7-props-page")

            # Header with 48px icon + full display name
            hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            ico = make_color_icon(entry.icon_name or "text-x-generic", 48, "aero7-file-icon")
            ico.set_valign(Gtk.Align.CENTER)
            hdr.append(ico)

            nlbl = Gtk.Label(label=entry.display_name, xalign=0.0)
            nlbl.add_css_class("aero7-details-primary")
            nlbl.set_selectable(True)
            nlbl.set_wrap(True)
            nlbl.set_max_width_chars(34)
            nlbl.set_hexpand(True)
            hdr.append(nlbl)
            page.append(hdr)

            page.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

            grid = Gtk.Grid(column_spacing=14, row_spacing=7)
            row_idx = 0

            def _add_row(key_text: str, val_text: str) -> Gtk.Label:
                nonlocal row_idx
                kl = Gtk.Label(label=key_text, xalign=0.0)
                kl.add_css_class("aero7-details-key")
                kl.set_valign(Gtk.Align.START)
                vl = Gtk.Label(label=val_text, xalign=0.0)
                vl.add_css_class("aero7-details-val")
                vl.set_selectable(True)
                vl.set_wrap(True)
                vl.set_max_width_chars(36)
                vl.set_hexpand(True)
                grid.attach(kl, 0, row_idx, 1, 1)
                grid.attach(vl, 1, row_idx, 1, 1)
                row_idx += 1
                return vl

            # File type with extension suffix hint
            type_label = t(entry.type_key)
            if not entry.is_dir and entry.name:
                ext = Path(entry.name).suffix
                if ext:
                    type_label = f"{type_label} ({ext})"
            _add_row(t("details.type_lbl"), type_label)

            loc_val = str(Path(entry.path).parent) if entry.path else entry.uri
            _add_row(t("details.loc_lbl"), loc_val)

            if entry.is_dir:
                init_size = t("props.calculating") if entry.path else "—"
                self.lbl_size_val = _add_row(t("details.size_lbl"), init_size)
                init_contains = t("props.calculating") if entry.path else "—"
                self.lbl_contains_val: Gtk.Label | None = _add_row(t("props.contains_lbl"), init_contains)
            else:
                sz = meta.size if meta else max(0, entry.size)
                size_text = t("props.size_bytes", human=format_size(sz), exact=f"{sz:,}")
                self.lbl_size_val = _add_row(t("details.size_lbl"), size_text)
                self.lbl_contains_val = None

            sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
            sep.set_margin_top(2)
            sep.set_margin_bottom(2)
            grid.attach(sep, 0, row_idx, 2, 1)
            row_idx += 1

            mtime = meta.mtime if meta else entry.mtime
            _add_row(t("details.mod_lbl"), format_mtime(mtime))
            if meta is not None:
                _add_row(t("props.accessed_lbl"), format_mtime(meta.atime))

            self.lbl_general_perms = _add_row(
                t("details.perms_lbl"),
                f"{meta.symbolic} ({meta.octal})" if meta else "—",
            )

            page.append(grid)
            return page

        def _build_permissions_tab(self) -> Gtk.Widget:
            t = self.t
            entry = self.entry
            meta = self._meta

            page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            page.add_css_class("aero7-props-page")

            # Compact header with icon + name + live octal/symbolic badge
            hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            ico = make_color_icon(entry.icon_name or "text-x-generic", 32, "aero7-file-icon")
            ico.set_valign(Gtk.Align.CENTER)
            hdr.append(ico)

            hcol = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            hcol.set_hexpand(True)
            nlbl = Gtk.Label(label=entry.display_name, xalign=0.0)
            nlbl.add_css_class("aero7-details-primary")
            nlbl.set_ellipsize(Pango.EllipsizeMode.END)
            hcol.append(nlbl)

            mode_str = f"{meta.symbolic}  ({meta.octal})" if meta else "—"
            self.lbl_perm_badge = Gtk.Label(label=mode_str, xalign=0.0)
            self.lbl_perm_badge.add_css_class("aero7-perm-badge")
            self.lbl_perm_badge.set_selectable(True)
            hcol.append(self.lbl_perm_badge)
            hdr.append(hcol)
            page.append(hdr)

            page.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

            # Owner / Group metadata
            og_grid = Gtk.Grid(column_spacing=14, row_spacing=5)
            for idx, (k_key, val_txt) in enumerate(
                (
                    ("props.owner_lbl", meta.owner if meta else "—"),
                    ("props.group_lbl", meta.group if meta else "—"),
                )
            ):
                kl = Gtk.Label(label=t(k_key), xalign=0.0)
                kl.add_css_class("aero7-details-key")
                vl = Gtk.Label(label=val_txt, xalign=0.0)
                vl.add_css_class("aero7-details-val")
                vl.set_selectable(True)
                og_grid.attach(kl, 0, idx, 1, 1)
                og_grid.attach(vl, 1, idx, 1, 1)
            page.append(og_grid)

            # Access permissions 3x3 matrix
            sec_hdr = Gtk.Label(label=t("props.perm_matrix_hdr"), xalign=0.0)
            sec_hdr.add_css_class("aero7-section-title")
            page.append(sec_hdr)

            matrix_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            matrix_frame.add_css_class("aero7-perm-matrix")

            mgrid = Gtk.Grid(column_spacing=10, row_spacing=6)
            mgrid.set_column_homogeneous(False)

            col_headers = (
                (t("props.col_role"), 0.0),
                (t("props.col_read"), 0.5),
                (t("props.col_write"), 0.5),
                (t("props.col_exec"), 0.5),
            )
            for c_idx, (h_txt, xal) in enumerate(col_headers):
                hl = Gtk.Label(label=h_txt, xalign=xal)
                hl.add_css_class("aero7-perm-col-hdr")
                if c_idx == 0:
                    hl.set_hexpand(True)
                else:
                    hl.set_size_request(58, -1)
                mgrid.attach(hl, c_idx, 0, 1, 1)

            editable = bool(meta and meta.can_chmod and entry.path)
            cur_imode = meta.imode if meta else 0

            role_keys = {
                "owner": "props.role_owner",
                "group": "props.role_group",
                "others": "props.role_others",
            }
            for r_idx, (role, (r_bit, w_bit, x_bit)) in enumerate(ROLE_BITS, start=1):
                rl = Gtk.Label(label=t(role_keys[role]), xalign=0.0)
                rl.add_css_class("aero7-details-val")
                rl.set_hexpand(True)
                mgrid.attach(rl, 0, r_idx, 1, 1)

                row_chks: list[Gtk.CheckButton] = []
                for c_idx, bit in enumerate((r_bit, w_bit, x_bit), start=1):
                    chk = Gtk.CheckButton()
                    chk.set_halign(Gtk.Align.CENTER)
                    chk.set_valign(Gtk.Align.CENTER)
                    chk.set_active(bool(cur_imode & bit))
                    chk.set_sensitive(editable)
                    chk.connect("toggled", self._on_matrix_toggled)
                    mgrid.attach(chk, c_idx, r_idx, 1, 1)
                    row_chks.append(chk)

                self._perm_checks[role] = (row_chks[0], row_chks[1], row_chks[2])

            matrix_frame.append(mgrid)
            page.append(matrix_frame)

            # Classic Linux/Win7 quick executable toggle for regular files
            if not entry.is_dir:
                chk_exec = Gtk.CheckButton(label=t("props.allow_exec"))
                chk_exec.set_active(bool(cur_imode & stat.S_IXUSR))
                chk_exec.set_sensitive(editable)
                chk_exec.connect("toggled", self._on_exec_quick_toggled)
                self._chk_exec_program = chk_exec
                page.append(chk_exec)

            if not editable:
                note = Gtk.Label(label=t("props.readonly_note"), xalign=0.0)
                note.add_css_class("aero7-perm-note")
                note.set_wrap(True)
                note.set_max_width_chars(46)
                page.append(note)

            return page

        def _collect_pending_imode(self) -> int:
            if not self._meta:
                return 0
            matrix: dict[str, tuple[bool, bool, bool]] = {}
            for role, (cr, cw, cx) in self._perm_checks.items():
                matrix[role] = (cr.get_active(), cw.get_active(), cx.get_active())
            return build_mode_from_matrix(self._disk_imode, matrix)

        def _refresh_perm_preview(self) -> None:
            if not self._meta:
                return
            pending = self._collect_pending_imode()
            sym, oct_str = format_mode_preview(self._meta.raw_mode, pending)
            self.lbl_perm_badge.set_text(f"{sym}  ({oct_str})")
            if self._btn_apply is not None:
                self._btn_apply.set_sensitive(pending != self._disk_imode)

        def _on_matrix_toggled(self, _chk: Gtk.CheckButton) -> None:
            if self._syncing_perms:
                return
            self._syncing_perms = True
            try:
                if self._chk_exec_program is not None and "owner" in self._perm_checks:
                    owner_exec = self._perm_checks["owner"][2].get_active()
                    self._chk_exec_program.set_active(owner_exec)
                self._refresh_perm_preview()
            finally:
                self._syncing_perms = False

        def _on_exec_quick_toggled(self, chk: Gtk.CheckButton) -> None:
            if self._syncing_perms:
                return
            self._syncing_perms = True
            try:
                want_exec = chk.get_active()
                if want_exec:
                    if "owner" in self._perm_checks:
                        self._perm_checks["owner"][2].set_active(True)
                else:
                    for role in ("owner", "group", "others"):
                        if role in self._perm_checks:
                            self._perm_checks[role][2].set_active(False)
                self._refresh_perm_preview()
            finally:
                self._syncing_perms = False

        def _apply_permissions(self) -> bool:
            if not self._meta or not self._meta.can_chmod or not self.entry.path:
                return True
            pending = self._collect_pending_imode()
            if pending == self._disk_imode:
                return True
            try:
                os.chmod(self.entry.path, pending)
            except OSError as exc:
                show_aero7_info_dialog(
                    self,
                    title=self.t("props.chmod_error_title"),
                    message=self.t("props.chmod_error_msg", error=str(exc)),
                    icon_name="dialog-error",
                    ok_label=self.t("dlg.ok"),
                )
                return False

            self._disk_imode = pending
            sym, oct_str = format_mode_preview(self._meta.raw_mode, pending)
            self.lbl_perm_badge.set_text(f"{sym}  ({oct_str})")
            self.lbl_general_perms.set_text(f"{sym} ({oct_str})")
            if self._btn_apply is not None:
                self._btn_apply.set_sensitive(False)
            if self._on_changed is not None:
                try:
                    self._on_changed()
                except Exception:
                    pass
            return True

        def _on_apply(self) -> None:
            self._apply_permissions()

        def _on_ok(self) -> None:
            if self._apply_permissions():
                self.close()

        def _start_dir_stats_worker(self, dir_path: str) -> None:
            def _push_ui(total_bytes: int, files: int, folders: int) -> None:
                if self._cancel_event.is_set():
                    return

                def _apply_labels() -> bool:
                    if not self._alive or self._cancel_event.is_set():
                        return False
                    self.lbl_size_val.set_text(
                        self.t("props.size_bytes", human=format_size(total_bytes), exact=f"{total_bytes:,}")
                    )
                    if self.lbl_contains_val is not None:
                        self.lbl_contains_val.set_text(
                            self.t("props.contains_val", files=files, folders=folders)
                        )
                    return False

                GLib.idle_add(_apply_labels)

            def _run() -> None:
                compute_dir_stats(
                    dir_path,
                    cancel_event=self._cancel_event,
                    on_progress=_push_ui,
                    progress_interval=0.09,
                )

            threading.Thread(target=_run, name="aero7-dir-stats", daemon=True).start()

        def _on_close_request(self, *_args: Any) -> bool:
            self._alive = False
            self._cancel_event.set()
            return False

        def _on_destroy(self, *_args: Any) -> None:
            self._alive = False
            self._cancel_event.set()

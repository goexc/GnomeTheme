#!/usr/bin/env python3
"""
Aero7 Control Panel - User Accounts, Change Account Picture Wizard & Fonts Management Sub-Pages.
"""

from __future__ import annotations

import os
import re
import select
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable

try:
    import pty
except ImportError:  # Non-POSIX Windows test host fallback
    pty = None  # type: ignore[assignment]

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Pango", "1.0")

from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango  # noqa: E402

from common.aero7_file_dialog import open_file_dialog  # noqa: E402
from common.aero7_window import (  # noqa: E402
    Aero7DialogWindow,
    BaseI18n,
    make_color_icon,
    show_aero7_info_dialog,
)
from .. import ensure_controlpanel_css  # noqa: E402
from ..dialogs.fontview_dialog import (  # noqa: E402
    install_font_file,
    open_font_viewer_window,
    run_fc_cache_async,
)
from ..backend.hardware_backend import (  # noqa: E402
    CURATED_MONO_FONT_SIZES,
    CURATED_TEXT_SCALE_PRESETS,
    DEFAULT_RECOMMENDED_TEXT_SCALE,
    apply_decoupled_text_scale,
    resolve_decoupled_text_scale,
)
from ..backend.personalize_backend import (  # noqa: E402
    FONT_ANTIALIAS_OPTIONS,
    FONT_HINTING_OPTIONS,
    _clear_box,
    _clear_flowbox,
    _clear_listbox,
    _load_current_user_avatar_pixbuf,
    _load_gsettings,
    _load_square_cropped_pixbuf,
    _make_avatar_picture,
    _make_crystal_avatar_preview,
    _make_font_specimen_canvas,
    _make_win7_uac_shield_icon,
    _safe_is_dir,
    _safe_is_file,
    _schema_has_key,
    collect_pango_fallback_fonts,
    collect_system_fonts,
    discover_avatars,
    format_font_desc,
    parse_font_desc,
    save_avatar_as_face,
    sync_accounts_service_avatar_async,
)


# ---------------------------------------------------------------------------
# Self-Contained 5-Language Font Viewer & Installer Labels (Zero cp_i18n Edits)
# ---------------------------------------------------------------------------

_FONTS_EXTRA_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "fnt.btn_install": "Install Font...",
        "fnt.btn_preview": "Preview",
        "fnt.dialog_title": "Install Font",
        "fnt.filter_fonts": "Font Files (*.ttf, *.otf, *.ttc)",
        "fnt.notice_installed": "Installed font '{name}' to ~/.local/share/fonts/ and updated font cache.",
        "fnt.notice_install_err": "Could not install font: {err}",
        "fnt.row_tooltip": "Double-click to open in Aero7 Font Viewer",
    },
    "zh-CN": {
        "fnt.btn_install": "安装字体...",
        "fnt.btn_preview": "预览",
        "fnt.dialog_title": "安装字体",
        "fnt.filter_fonts": "字体文件 (*.ttf, *.otf, *.ttc)",
        "fnt.notice_installed": "已将字体“{name}”安装至 ~/.local/share/fonts/ 并刷新字体缓存。",
        "fnt.notice_install_err": "无法安装字体：{err}",
        "fnt.row_tooltip": "双击在 Aero7 字体查看器中打开",
    },
    "zh-TW": {
        "fnt.btn_install": "安裝字型...",
        "fnt.btn_preview": "預覽",
        "fnt.dialog_title": "安裝字型",
        "fnt.filter_fonts": "字型檔案 (*.ttf, *.otf, *.ttc)",
        "fnt.notice_installed": "已將字型「{name}」安裝至 ~/.local/share/fonts/ 並更新字型快取。",
        "fnt.notice_install_err": "無法安裝字型：{err}",
        "fnt.row_tooltip": "連按兩下以在 Aero7 字型檢視器中開啟",
    },
    "ja": {
        "fnt.btn_install": "フォントをインストール...",
        "fnt.btn_preview": "プレビュー",
        "fnt.dialog_title": "フォントのインストール",
        "fnt.filter_fonts": "フォント ファイル (*.ttf, *.otf, *.ttc)",
        "fnt.notice_installed": "フォント '{name}' を ~/.local/share/fonts/ にインストールし、キャッシュを更新しました。",
        "fnt.notice_install_err": "フォントをインストールできませんでした: {err}",
        "fnt.row_tooltip": "ダブルクリックで Aero7 フォント ビューアーを開く",
    },
    "ko": {
        "fnt.btn_install": "글꼴 설치...",
        "fnt.btn_preview": "미리 보기",
        "fnt.dialog_title": "글꼴 설치",
        "fnt.filter_fonts": "글꼴 파일 (*.ttf, *.otf, *.ttc)",
        "fnt.notice_installed": "'{name}' 글꼴을 ~/.local/share/fonts/에 설치하고 글꼴 캐시를 업데이트했습니다.",
        "fnt.notice_install_err": "글꼴을 설치할 수 없습니다: {err}",
        "fnt.row_tooltip": "두 번 클릭하여 Aero7 글꼴 뷰어에서 열기",
    },
}


# ---------------------------------------------------------------------------
# Native Win7 Change Password Helpers & Modal (`Aero7ChangePasswordDialog`)
# ---------------------------------------------------------------------------

PASSWORD_HINT_PATH = Path.home() / ".config" / "aero7-password-hint.txt"
_ANSI_ESC_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")


def validate_password_change(
    current_pw: str,
    new_pw: str,
    confirm_pw: str,
    *,
    min_length: int = 1,
) -> tuple[bool, str]:
    """
    Client-side validation for Change Password form.
    Returns `(True, "ok")` or `(False, error_code)` where `error_code` is one of:
      `empty_current`, `empty_new`, `too_short`, `mismatch`, `same_as_current`, `invalid_chars`.
    """
    cur = str(current_pw or "")
    new = str(new_pw or "")
    conf = str(confirm_pw or "")
    if not cur:
        return False, "empty_current"
    if not new:
        return False, "empty_new"
    if any(ch in cur or ch in new for ch in ("\n", "\r", "\x00")):
        return False, "invalid_chars"
    if len(new) < max(1, int(min_length)):
        return False, "too_short"
    if new != conf:
        return False, "mismatch"
    if new == cur:
        return False, "same_as_current"
    return True, "ok"


def read_password_hint(*, hint_path: Path | str = PASSWORD_HINT_PATH) -> str:
    p = Path(hint_path)
    if not p.is_file():
        return ""
    try:
        return p.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def save_password_hint(hint: str, *, hint_path: Path | str = PASSWORD_HINT_PATH) -> None:
    p = Path(hint_path)
    cleaned = (hint or "").strip()
    if not cleaned:
        try:
            if p.is_file():
                p.unlink()
        except OSError:
            pass
        return
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(cleaned + "\n", encoding="utf-8", newline="\n")
        try:
            os.chmod(p, 0o600)
        except OSError:
            pass
    except OSError:
        pass


def _sanitize_passwd_output(raw: str, secrets: tuple[str, ...]) -> str:
    cleaned = _ANSI_ESC_RE.sub("", raw or "")
    cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    for sec in secrets:
        if sec and len(sec) >= 2:
            cleaned = cleaned.replace(sec, "***")
    lines = [
        ln.strip()
        for ln in cleaned.splitlines()
        if ln.strip()
        and not ln.strip().lower().startswith(
            ("changing password for", "current password", "(current) unix password", "new password", "retype new password")
        )
    ]
    return "\n".join(lines).strip()


def change_password_via_pty(
    current_pw: str,
    new_pw: str,
    *,
    timeout: float = 15.0,
) -> tuple[bool, str]:
    """
    Execute system `passwd` interactively using stdlib `pty` (zero external deps).
    Must be called from a background worker thread so GTK UI never blocks.
    """
    if pty is None:
        return False, "POSIX PTY is unavailable on this platform."
    passwd_bin = shutil.which("passwd")
    if not passwd_bin:
        return False, "The system 'passwd' utility was not found."

    master_fd: int | None = None
    slave_fd: int | None = None
    proc: subprocess.Popen[bytes] | None = None
    full_output: list[str] = []
    pending_buf = ""
    sent_current = False
    sent_new = False
    sent_confirm = False

    try:
        master_fd, slave_fd = pty.openpty()
        env = os.environ.copy()
        env["LC_ALL"] = "C"
        env["LANG"] = "C"
        proc = subprocess.Popen(
            [passwd_bin],
            stdin=slave_fd,
            stdout=slave_fd,
            stderr=slave_fd,
            close_fds=True,
            env=env,
        )
        os.close(slave_fd)
        slave_fd = None

        deadline = time.monotonic() + max(3.0, float(timeout))
        while time.monotonic() < deadline:
            remaining = max(0.05, min(0.25, deadline - time.monotonic()))
            rlist, _w, _e = select.select([master_fd], [], [], remaining)
            if rlist:
                try:
                    chunk = os.read(master_fd, 4096)
                except OSError:
                    break
                if not chunk:
                    break
                text = chunk.decode("utf-8", errors="replace")
                full_output.append(text)
                pending_buf += text
                low = pending_buf.lower()
                if not sent_current and ("current" in low or "old password" in low or "(current)" in low):
                    os.write(master_fd, (current_pw + "\n").encode("utf-8"))
                    sent_current = True
                    pending_buf = ""
                elif sent_new and not sent_confirm and ("retype" in low or "confirm" in low or "again" in low):
                    os.write(master_fd, (new_pw + "\n").encode("utf-8"))
                    sent_confirm = True
                    pending_buf = ""
                elif not sent_new and ("new password" in low or "enter new" in low):
                    os.write(master_fd, (new_pw + "\n").encode("utf-8"))
                    sent_new = True
                    pending_buf = ""
            elif proc.poll() is not None:
                break

        if proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=2.0)
            except Exception:
                try:
                    proc.kill()
                    proc.wait(timeout=1.0)
                except Exception:
                    pass
            return False, "Password update timed out waiting for PAM."

        rc = int(proc.returncode or 0)
        if rc == 0:
            return True, ""
        err = _sanitize_passwd_output("".join(full_output), (current_pw, new_pw))
        return False, err or f"passwd exited with status {rc}"
    except Exception as exc:
        return False, str(exc)
    finally:
        if slave_fd is not None:
            try:
                os.close(slave_fd)
            except OSError:
                pass
        if master_fd is not None:
            try:
                os.close(master_fd)
            except OSError:
                pass


class Aero7ChangePasswordDialog(Aero7DialogWindow):
    """
    Authentic Windows 7 'Change your password' native GTK4 modal dialog (`nusrmgr.cpl`).
    Validates fields client-side and executes `passwd` via stdlib `pty` on a worker thread.
    """

    def __init__(
        self,
        parent: Any,
        uinfo: dict[str, Any] | None = None,
    ) -> None:
        self._cp_win = parent
        self.i18n = parent.i18n
        t = self.i18n.t
        info = uinfo or {}
        username = str(info.get("username") or info.get("fullname") or os.environ.get("USER") or "user")

        super().__init__(
            parent,
            title=t("usr.pwd.title"),
            icon_name="dialog-password",
            width=444,
            height=-1,
            modal=True,
            resizable=False,
            white_client=True,
            close_on_escape=True,
        )
        self.add_css_class("cp-change-pwd-dialog")

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        body.add_css_class("aero7-dialog-body")

        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        ico = make_color_icon("dialog-password", 32, "aero7-app-icon", fallback="system-users")
        ico.set_valign(Gtk.Align.START)
        hdr.append(ico)

        htxt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        htxt.set_hexpand(True)
        hlbl = Gtk.Label(label=t("usr.pwd.heading"), xalign=0.0)
        hlbl.add_css_class("aero7-dialog-heading")
        hlbl.set_wrap(True)
        htxt.append(hlbl)
        slbl = Gtk.Label(label=t("usr.pwd.subtitle", user=username), xalign=0.0)
        slbl.add_css_class("aero7-dialog-sub")
        slbl.set_wrap(True)
        htxt.append(slbl)
        hdr.append(htxt)
        body.append(hdr)

        def _make_pw_field(lbl_key: str, *, is_password: bool = True, init_text: str = "") -> Any:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            lb = Gtk.Label(label=t(lbl_key), xalign=0.0)
            lb.add_css_class("cp-field-key")
            lb.set_size_request(152, -1)
            if is_password and hasattr(Gtk, "PasswordEntry"):
                ent = Gtk.PasswordEntry()
                if hasattr(ent, "set_show_peek_icon"):
                    ent.set_show_peek_icon(True)
            else:
                ent = Gtk.Entry()
                if is_password and hasattr(ent, "set_visibility"):
                    ent.set_visibility(False)
            ent.set_hexpand(True)
            if init_text and hasattr(ent, "set_text"):
                ent.set_text(init_text)
            row.append(lb)
            row.append(ent)
            body.append(row)
            return ent

        self.ent_current = _make_pw_field("usr.pwd.current", is_password=True)
        self.ent_new = _make_pw_field("usr.pwd.new", is_password=True)
        self.ent_confirm = _make_pw_field("usr.pwd.confirm", is_password=True)
        self.ent_hint = _make_pw_field("usr.pwd.hint", is_password=False, init_text=read_password_hint())

        self._lbl_status = Gtk.Label(label="", xalign=0.0)
        self._lbl_status.add_css_class("cp-form-error")
        self._lbl_status.set_wrap(True)
        self._lbl_status.set_visible(False)
        body.append(self._lbl_status)

        self.client_box.append(body)
        btns = self.add_footer_buttons(
            [
                (t("usr.pwd.btn_change"), self._on_submit, True),
                (t("reg.dialog_cancel"), self.close, False),
            ]
        )
        self._btn_submit = btns[0]
        self._btn_cancel = btns[1]
        for ent in (self.ent_current, self.ent_new, self.ent_confirm, self.ent_hint):
            if hasattr(ent, "connect"):
                try:
                    ent.connect("activate", lambda _e: self._on_submit())
                except Exception:
                    pass

    def _set_busy(self, busy: bool, status_text: str = "", is_error: bool = False) -> None:
        for w in (self.ent_current, self.ent_new, self.ent_confirm, self.ent_hint, self._btn_submit):
            w.set_sensitive(not busy)
        if is_error:
            self._lbl_status.remove_css_class("aero7-dialog-sub")
            self._lbl_status.add_css_class("cp-form-error")
        else:
            self._lbl_status.remove_css_class("cp-form-error")
            self._lbl_status.add_css_class("aero7-dialog-sub")
        self._lbl_status.set_text(status_text)
        self._lbl_status.set_visible(bool(status_text))

    def _on_submit(self) -> None:
        t = self.i18n.t
        cur = self.ent_current.get_text()
        new = self.ent_new.get_text()
        conf = self.ent_confirm.get_text()
        hint = self.ent_hint.get_text()

        ok_valid, code = validate_password_change(cur, new, conf)
        if not ok_valid:
            err_key = f"usr.pwd.err_{code}"
            self._set_busy(False, t(err_key), is_error=True)
            return

        self._set_busy(True, t("usr.pwd.running"), is_error=False)

        def _worker() -> None:
            ok, err_msg = change_password_via_pty(cur, new)

            def _done() -> bool:
                if ok:
                    save_password_hint(hint)
                    self.close()
                    show_aero7_info_dialog(
                        self._cp_win,
                        title=t("usr.pwd.title"),
                        message=t("usr.pwd.success"),
                        icon_name="dialog-information",
                        ok_label=t("reg.dialog_ok"),
                    )
                else:
                    self._set_busy(
                        False,
                        t("usr.pwd.failed", error=err_msg),
                        is_error=True,
                    )
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_worker, name="aero7-cp-passwd", daemon=True).start()


def open_change_password_dialog(
    win: Any,
    uinfo: dict[str, Any] | None = None,
) -> Aero7ChangePasswordDialog:
    """Present the native Windows 7 Change Password dialog."""
    dlg = Aero7ChangePasswordDialog(win, uinfo)
    dlg.present()
    dlg.ent_current.grab_focus()
    return dlg


def rebuild_users_page(win: Any, collect_user_info_fn: Callable[[], dict[str, Any]]) -> None:
    """
    Build the authentic 1:1 Windows 7 Ultimate User Accounts sub-page:
      - Left Sidebar: Control Panel Home, Manage credentials/privacy, GNOME Users, Home folder,
        and bottom See also (Personalization / System / Privacy).
      - Main White Content Pane (clean 2-column Win7 layout, NO bloated inline 45-avatar wall):
          * Heading: Make changes to your user account (#003399)
          * Left column: Win7 blue task links (Change password, Change your picture,
            Open home folder) + UAC-shield links (Manage another account, Manage credentials)
          * Right column: Iconic Win7 pale-blue glass user card (~214x86px, 56x56 portrait
            inside Win7 crystal glass frame + bold username + Administrator / Password protected);
            clicking card/avatar or 'Change your picture' enters the standalone change_picture wizard.
    """
    ensure_controlpanel_css()
    container = win._page_containers["users"]
    _clear_box(container)
    t = win.i18n.t
    uinfo = collect_user_info_fn()

    def _open_change_pic_from_users() -> None:
        win._change_picture_return_page = "users"
        win.navigate("change_picture", record_history=True)

    shell, pane = win._make_subpage_shell(
        "users",
        primary_links=[
            (t("usr.win7.manage_creds"), lambda: win._dispatch_action(("gcc", "privacy")), False),
            (t("usr.link_change_pic"), _open_change_pic_from_users, False),
            (t("usr.btn_gnome"), lambda: win._dispatch_action(("gcc", "users")), False),
            (t("usr.btn_home"), lambda: win._dispatch_action(("app", "explorer-home")), False),
        ],
        see_also_links=[
            (t("app.personalization"), lambda: win.navigate("personalization")),
            (t("app.system"), lambda: win.navigate("system")),
            (t("app.privacy"), lambda: win._dispatch_action(("gcc", "privacy"))),
        ],
    )
    pane.add_css_class("cp-b2-users-pane")
    pane.set_spacing(10)
    container.append(shell)

    # Top Win7 blue heading
    title = Gtk.Label(label=t("usr.win7.heading"), xalign=0.0)
    title.add_css_class("cp-page-title")
    pane.append(title)

    # Classic Win7 2-column main layout (Left task links | Right pale-blue glass user card)
    cols = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=48)
    cols.set_margin_top(10)
    cols.set_valign(Gtk.Align.START)
    cols.set_halign(Gtk.Align.START)
    pane.append(cols)

    # Left column: Win7 blue task links (plain links aligned with UAC-shield link text)
    tasks_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    tasks_col.set_size_request(192, -1)
    tasks_col.set_valign(Gtk.Align.START)
    cols.append(tasks_col)

    for lbl_key, cb in (
        ("usr.win7.change_password", lambda: open_change_password_dialog(win, uinfo)),
        ("usr.link_change_pic", _open_change_pic_from_users),
        ("usr.win7.open_home", lambda: win._dispatch_action(("app", "explorer-home"))),
    ):
        lnk = win._make_win7_link(t(lbl_key), cb, wrap=False)
        lnk.set_margin_start(22)
        tasks_col.append(lnk)

    # Small gap before UAC-shield administrative links (1:1 Win7 User Accounts rhythm)
    uac_spacer = Gtk.Box()
    uac_spacer.set_margin_top(8)
    tasks_col.append(uac_spacer)

    for lbl_key, cb in (
        ("usr.win7.manage_other", lambda: win._dispatch_action(("gcc", "users"))),
        ("usr.win7.manage_creds", lambda: win._dispatch_action(("gcc", "privacy"))),
    ):
        urow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        urow.set_valign(Gtk.Align.CENTER)
        urow.append(_make_win7_uac_shield_icon(16))
        urow.append(win._make_win7_link(t(lbl_key), cb, wrap=False))
        tasks_col.append(urow)

    # Right column: Iconic Win7 pale-blue glass user profile card (~214x86px)
    cur_pb: list[GdkPixbuf.Pixbuf | None] = [_load_current_user_avatar_pixbuf(uinfo, size=128)]
    user_card = Gtk.Button()
    user_card.add_css_class("cp-b2-user-card")
    user_card.set_halign(Gtk.Align.START)
    user_card.set_valign(Gtk.Align.START)
    user_card.set_cursor_from_name("pointer")
    display_name = str(uinfo.get("fullname") or uinfo.get("username") or "User")
    user_card.set_tooltip_text(
        t(
            "usr.win7.card_tooltip",
            user=str(uinfo.get("username") or display_name),
            home=str(uinfo.get("home") or ""),
        )
    )

    card_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    card_row.set_valign(Gtk.Align.CENTER)
    card_row.append(_make_crystal_avatar_preview(cur_pb, size=68))

    meta_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    meta_col.set_valign(Gtk.Align.CENTER)
    name_lbl = Gtk.Label(label=display_name, xalign=0.0)
    name_lbl.add_css_class("cp-b2-user-card-name")
    meta_col.append(name_lbl)

    role_lbl = Gtk.Label(
        label=t("usr.admin") if uinfo.get("is_admin") else t("usr.standard"),
        xalign=0.0,
    )
    role_lbl.add_css_class("cp-b2-user-card-meta")
    meta_col.append(role_lbl)

    pwd_lbl = Gtk.Label(label=t("chgpic.pwd_protected"), xalign=0.0)
    pwd_lbl.add_css_class("cp-b2-user-card-meta")
    meta_col.append(pwd_lbl)

    card_row.append(meta_col)
    user_card.set_child(card_row)
    user_card.connect("clicked", lambda _b: _open_change_pic_from_users())
    cols.append(user_card)


def rebuild_change_picture_page(
    win: Any,
    collect_user_info_fn: Callable[[], dict[str, Any]],
) -> None:
    """
    Build the 1:1 Windows 7 'Change Your Picture' standalone wizard page (M9.7 / M10.3):
      - Breadcrumb: Control Panel > User Accounts and Family Safety > User Accounts > Change Your Picture
      - Pure white centered wizard layout with NO left sidebar
      - Blue heading + crisp Win7 crystal glass portrait frame + username / role / Password protected
      - 3D sunken thin-bordered 9-column compact avatar grid (.cp-win7-sunken-list + .cp-b2-chgpic-tile)
      - Bottom-left 'Browse for more pictures...' (.cp-win7-link)
      - Separator + right-aligned 'Change Picture' (disabled until a new picture is chosen) & 'Cancel'
    """
    ensure_controlpanel_css()
    container = win._page_containers["change_picture"]
    _clear_box(container)
    t = win.i18n.t
    uinfo = collect_user_info_fn()

    sw = Gtk.ScrolledWindow()
    sw.add_css_class("cp-chgpic-root")
    sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    sw.set_hexpand(True)
    sw.set_vexpand(True)
    container.append(sw)

    center_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    center_wrap.add_css_class("cp-chgpic-center-wrap")
    center_wrap.set_hexpand(True)
    center_wrap.set_vexpand(True)
    sw.set_child(center_wrap)

    col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    col.add_css_class("cp-chgpic-column")
    col.add_css_class("cp-b2-chgpic-column")
    col.set_halign(Gtk.Align.CENTER)
    col.set_size_request(464, -1)
    center_wrap.append(col)

    # 1. Blue Win7 Heading
    heading = Gtk.Label(label=t("chgpic.title"), xalign=0.0)
    heading.add_css_class("cp-page-title")
    heading.add_css_class("cp-chgpic-title")
    col.append(heading)

    # 2. Top Preview Row (Left Crystal Portrait Frame + Right User Metadata)
    hdr_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
    hdr_row.set_margin_top(2)
    col.append(hdr_row)

    # Discover avatars early so the crystal portrait frame ALWAYS has a crisp fallback
    avatars = discover_avatars()
    cur_pb: list[GdkPixbuf.Pixbuf | None] = [_load_current_user_avatar_pixbuf(uinfo, avatars=avatars, size=128)]

    preview_da = _make_crystal_avatar_preview(cur_pb, size=78)
    hdr_row.append(preview_da)

    meta_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    meta_col.set_valign(Gtk.Align.CENTER)
    hdr_row.append(meta_col)

    uname_lbl = Gtk.Label(label=uinfo.get("fullname") or uinfo.get("username") or "User", xalign=0.0)
    uname_lbl.add_css_class("cp-chgpic-username")
    meta_col.append(uname_lbl)

    role_lbl = Gtk.Label(
        label=t("usr.admin") if uinfo.get("is_admin") else t("usr.standard"),
        xalign=0.0,
    )
    role_lbl.add_css_class("cp-chgpic-meta")
    meta_col.append(role_lbl)

    pwd_lbl = Gtk.Label(label=t("chgpic.pwd_protected"), xalign=0.0)
    pwd_lbl.add_css_class("cp-chgpic-meta")
    meta_col.append(pwd_lbl)

    # 3. Hint Sentence
    hint = Gtk.Label(label=t("chgpic.hint"), xalign=0.0)
    hint.add_css_class("cp-chgpic-hint")
    hint.set_wrap(True)
    col.append(hint)

    # 4. Crisp 3D Sunken 9-Column Compact 48px Avatar Grid (.cp-win7-sunken-list)
    grid_scroll = Gtk.ScrolledWindow()
    grid_scroll.add_css_class("cp-win7-sunken-list")
    grid_scroll.add_css_class("cp-chgpic-grid-scroll")
    grid_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    grid_scroll.set_min_content_height(246)
    grid_scroll.set_max_content_height(246)
    grid_scroll.set_hexpand(True)
    col.append(grid_scroll)

    flow = Gtk.FlowBox()
    flow.set_selection_mode(Gtk.SelectionMode.NONE)
    flow.set_homogeneous(True)
    flow.set_halign(Gtk.Align.START)
    flow.set_min_children_per_line(9)
    flow.set_max_children_per_line(9)
    flow.set_column_spacing(4)
    flow.set_row_spacing(4)
    flow.set_margin_top(6)
    flow.set_margin_bottom(6)
    flow.set_margin_start(6)
    flow.set_margin_end(6)
    grid_scroll.set_child(flow)

    state: dict[str, Any] = {
        "selected_path": None,
        "tile_buttons": [],
    }

    btn_change = Gtk.Button(label=t("chgpic.btn_change"))
    btn_change.add_css_class("aero7-win7-btn")
    btn_change.add_css_class("primary")
    btn_change.add_css_class("cp-b2-compact-btn")
    btn_change.set_sensitive(False)

    def _select_candidate(path: Path, from_grid: bool) -> None:
        pb = _load_square_cropped_pixbuf(path, 128)
        if pb is None:
            return
        state["selected_path"] = path
        cur_pb[0] = pb
        preview_da.queue_draw()
        btn_change.set_sensitive(True)
        for tpath, tbtn in state["tile_buttons"]:
            if from_grid and tpath == path:
                tbtn.add_css_class("selected")
            else:
                tbtn.remove_css_class("selected")

    if not avatars:
        empty = Gtk.Label(label=t("usr.av.empty"), xalign=0.0)
        empty.add_css_class("cp-page-subtitle")
        empty.set_wrap(True)
        flow.append(empty)
    else:
        for item in avatars:
            fpath: Path = item["path"]
            pic = _make_avatar_picture(fpath, 48)
            if pic is None:
                continue
            tbtn = Gtk.Button()
            tbtn.add_css_class("cp-b2-chgpic-tile")
            tbtn.set_tooltip_text(item["label"])
            tbtn.set_cursor_from_name("pointer")
            tbtn.set_child(pic)
            tbtn.connect("clicked", lambda _b, p=fpath: _select_candidate(p, from_grid=True))
            flow.append(tbtn)
            state["tile_buttons"].append((fpath, tbtn))

    # 5. Bottom-left "Browse for more pictures..." link (.cp-win7-link)
    browse_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    btn_browse_more = Gtk.Button(label=t("chgpic.browse_more"))
    btn_browse_more.add_css_class("cp-win7-link")
    btn_browse_more.set_cursor_from_name("pointer")
    browse_row.append(btn_browse_more)
    col.append(browse_row)

    def _on_browse_more(_btn: Gtk.Button) -> None:
        pics = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES)
        init_dir = pics if (pics and _safe_is_dir(Path(pics))) else None

        def _done(chosen_path: str | None) -> None:
            if not chosen_path:
                return
            chosen = Path(chosen_path)
            if _safe_is_file(chosen):
                _select_candidate(chosen, from_grid=False)

        open_file_dialog(
            win,
            title=t("usr.av.dlg_title"),
            initial_dir=init_dir,
            filters=[
                (t("usr.av.filter_images"), ["*.png", "*.jpg", "*.jpeg", "*.webp", "*.bmp", "*.svg"]),
            ],
            callback=_done,
            i18n=win.i18n,
        )

    btn_browse_more.connect("clicked", _on_browse_more)

    # 6. Bottom Edge-to-Edge Win7 #F0F0F0 Action Footer Bar (Change Picture / Cancel)
    act_footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    act_footer.add_css_class("cp-b2-action-footer")
    act_spacer = Gtk.Box()
    act_spacer.set_hexpand(True)
    act_footer.append(act_spacer)

    def _return_origin() -> str:
        origin = getattr(win, "_change_picture_return_page", None)
        if origin in ("personalization", "users", "home"):
            return str(origin)
        return "users"

    def _on_commit_picture(_btn: Gtk.Button) -> None:
        sel_path: Path | None = state.get("selected_path")
        if sel_path is None:
            return
        face_target = Path(uinfo["home"]) / ".face"
        ok, err = save_avatar_as_face(sel_path, target_path=face_target)
        if not ok:
            win._show_notice(t("usr.av.apply_failed", err=err))
            return

        win._show_notice(t("usr.av.applied"))

        def _on_gdm_synced(synced: bool) -> None:
            if synced:
                win._show_notice(t("usr.av.applied_gdm"))

        sync_accounts_service_avatar_async(
            face_target,
            on_done=_on_gdm_synced,
            username=uinfo.get("username"),
        )
        win.navigate(_return_origin(), record_history=True)

    def _on_cancel_picture(_btn: Gtk.Button) -> None:
        win.navigate(_return_origin(), record_history=True)

    btn_change.connect("clicked", _on_commit_picture)
    act_footer.append(btn_change)

    btn_cancel = Gtk.Button(label=t("chgpic.btn_cancel"))
    btn_cancel.add_css_class("aero7-win7-btn")
    btn_cancel.add_css_class("cp-b2-compact-btn")
    btn_cancel.connect("clicked", _on_cancel_picture)
    act_footer.append(btn_cancel)
    container.append(act_footer)


def rebuild_fonts_page(win: Any, force_rescan: bool = False) -> None:
    """
    Build the authentic Windows 7 Fonts Management sub-page:
      - Compact Win7 de-cardified top controls for GNOME interface/monospace fonts & ClearType
      - Pure-white multi-size live PangoCairo Font Viewer specimen canvas (10/12/16/22/30 pt)
      - Ice-blue Win7 command bar + sunken 3D installed system font family browser (async fc-list)
    """
    ensure_controlpanel_css()
    container = win._page_containers["fonts"]
    _clear_box(container)
    t = win.i18n.t
    ft = BaseI18n(_FONTS_EXTRA_STRINGS, getattr(win, "gsettings", None)).t
    iface_gs = _load_gsettings("org.gnome.desktop.interface")
    has_iface = iface_gs is not None

    gen = getattr(win, "_font_page_gen", 0) + 1
    win._font_page_gen = gen

    if force_rescan:
        win._font_cache = None

    def _on_install_font_clicked(*_args: Any) -> None:
        def _on_chosen(fpath: str | None) -> None:
            if not fpath:
                return
            src_p = Path(fpath)
            ok, dst_p, err = install_font_file(src_p)
            if not ok or dst_p is None:
                win._show_notice(ft("fnt.notice_install_err", err=err))
                return

            def _after_cache(cache_ok: bool, cache_err: str) -> None:
                if getattr(win, "_destroyed", False):
                    return
                if cache_ok:
                    win._show_notice(ft("fnt.notice_installed", name=dst_p.name))
                else:
                    win._show_notice(ft("fnt.notice_install_err", err=cache_err))
                if getattr(win, "current_page", "") == "fonts":
                    rebuild_fonts_page(win, force_rescan=True)

            run_fc_cache_async(_after_cache)

        open_file_dialog(
            win if isinstance(win, Gtk.Window) else None,
            title=ft("fnt.dialog_title"),
            filters=[
                (ft("fnt.filter_fonts"), ["*.ttf", "*.otf", "*.ttc"]),
            ],
            callback=_on_chosen,
            i18n=win.i18n,
        )

    shell, pane = win._make_subpage_shell(
        "fonts",
        primary_links=[
            (t("app.fonts"), lambda: None, True),
            (ft("fnt.btn_install"), _on_install_font_clicked, False),
            (t("app.personalization"), lambda: win.navigate("personalization"), False),
            (t("app.display"), lambda: win.navigate("display"), False),
            (t("fnt.btn_refresh"), lambda: rebuild_fonts_page(win, force_rescan=True), False),
        ],
        see_also_links=[
            (t("app.region"), lambda: win.navigate("region")),
            (t("app.system"), lambda: win.navigate("system")),
        ],
    )
    pane.add_css_class("cp-b2-fonts-pane")
    pane.set_spacing(6)
    container.append(shell)

    title = Gtk.Label(label=t("fnt.title"), xalign=0.0)
    title.add_css_class("cp-page-title")
    pane.append(title)

    sub = Gtk.Label(label=t("fnt.subtitle"), xalign=0.0)
    sub.add_css_class("cp-page-subtitle")
    sub.set_wrap(True)
    pane.append(sub)

    if not has_iface:
        warn = Gtk.Label(label=t("fnt.iface_missing"), xalign=0.0)
        warn.add_css_class("cp-notice-bar")
        warn.set_wrap(True)
        pane.append(warn)

    # Read current GNOME font & decoupled crisp text-scaling settings (ADR-0003)
    cur_ui_raw = "Segoe UI 9"
    cur_mono_raw = "Consolas 9"
    cur_aa = "rgba"
    cur_hint = "full"
    cur_text_scale = resolve_decoupled_text_scale(iface_gs)
    if iface_gs is not None:
        try:
            if _schema_has_key(iface_gs, "font-name"):
                cur_ui_raw = iface_gs.get_string("font-name") or cur_ui_raw
            if _schema_has_key(iface_gs, "monospace-font-name"):
                cur_mono_raw = iface_gs.get_string("monospace-font-name") or cur_mono_raw
            if _schema_has_key(iface_gs, "font-antialiasing"):
                cur_aa = iface_gs.get_string("font-antialiasing") or cur_aa
            if _schema_has_key(iface_gs, "font-hinting"):
                cur_hint = iface_gs.get_string("font-hinting") or cur_hint
        except Exception:
            pass

    ui_fam, _raw_ui_size = parse_font_desc(cur_ui_raw, "Segoe UI", 9)
    mono_fam, raw_mono_size = parse_font_desc(cur_mono_raw, "Consolas", 9)
    cur_mono_size = min(CURATED_MONO_FONT_SIZES, key=lambda s: abs(s - raw_mono_size))

    font_state: dict[str, Any] = {
        "all_fonts": [],
        "tab": "all",
        "query": "",
        "family": ui_fam,
        "sample_text": t("fnt.sample_default"),
        "alphabet": t("fnt.specimen_alphabet"),
        "ui_fam": ui_fam,
        "ui_size": 9,
        "text_scale": cur_text_scale,
        "mono_fam": mono_fam,
        "mono_size": cur_mono_size,
        "syncing": False,
    }

    # ------------------------------------------------------------------
    # Section 1: Compact Win7 Desktop Font & ClearType Rendering Controls
    # ------------------------------------------------------------------
    pane.append(win._make_section_header(t("fnt.sec_settings")))

    set_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
    set_box.add_css_class("cp-b2-fonts-section")
    pane.append(set_box)

    # Row 1: Interface Font + Size | Monospace Font + Size (compact side-by-side Win7 rhythm)
    fonts_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    ui_kl = Gtk.Label(label=t("fnt.ui_font"), xalign=0.0)
    ui_kl.add_css_class("cp-b2-wc-label")
    ui_kl.set_valign(Gtk.Align.CENTER)
    fonts_row.append(ui_kl)

    ui_choices: list[str] = [ui_fam]
    dd_ui_font = Gtk.DropDown.new_from_strings(ui_choices)
    dd_ui_font.add_css_class("cp-dropdown")
    dd_ui_font.add_css_class("cp-b2-compact-dd")
    dd_ui_font.set_enable_search(True)
    dd_ui_font.set_hexpand(True)
    dd_ui_font.set_sensitive(has_iface)
    dd_ui_font.set_selected(0)
    fonts_row.append(dd_ui_font)

    # Curated crisp text-size preset dropdown (ADR-0003: integer-DPI / integer-pixel presets only, no blurry continuous sizes)
    ts_kl = Gtk.Label(label=t("fnt.text_scale_label"), xalign=0.0)
    ts_kl.add_css_class("cp-b2-wc-label")
    ts_kl.set_margin_start(6)
    ts_kl.set_valign(Gtk.Align.CENTER)
    fonts_row.append(ts_kl)

    text_scale_labels = [
        f"{int(round(fac * 100))}% ({px_h}px)"
        for fac, _dpi, px_h, _tk, _dk in CURATED_TEXT_SCALE_PRESETS
    ]
    dd_text_scale = Gtk.DropDown.new_from_strings(text_scale_labels)
    dd_text_scale.add_css_class("cp-dropdown")
    dd_text_scale.add_css_class("cp-b2-compact-dd")
    dd_text_scale.set_sensitive(has_iface)
    ts_idx = min(
        range(len(CURATED_TEXT_SCALE_PRESETS)),
        key=lambda i: abs(CURATED_TEXT_SCALE_PRESETS[i][0] - cur_text_scale),
    )
    dd_text_scale.set_selected(ts_idx)
    fonts_row.append(dd_text_scale)

    mono_kl = Gtk.Label(label=t("fnt.mono_font"), xalign=0.0)
    mono_kl.add_css_class("cp-b2-wc-label")
    mono_kl.set_margin_start(10)
    mono_kl.set_valign(Gtk.Align.CENTER)
    fonts_row.append(mono_kl)

    mono_choices: list[str] = [mono_fam]
    dd_mono_font = Gtk.DropDown.new_from_strings(mono_choices)
    dd_mono_font.add_css_class("cp-dropdown")
    dd_mono_font.add_css_class("cp-b2-compact-dd")
    dd_mono_font.set_enable_search(True)
    dd_mono_font.set_hexpand(True)
    dd_mono_font.set_sensitive(has_iface)
    dd_mono_font.set_selected(0)
    fonts_row.append(dd_mono_font)

    mono_size_labels = [f"{s} {t('fnt.size_pt')}" for s in CURATED_MONO_FONT_SIZES]
    dd_mono_size = Gtk.DropDown.new_from_strings(mono_size_labels)
    dd_mono_size.add_css_class("cp-dropdown")
    dd_mono_size.add_css_class("cp-b2-compact-dd")
    dd_mono_size.set_sensitive(has_iface)
    dd_mono_size.set_selected(CURATED_MONO_FONT_SIZES.index(cur_mono_size))
    fonts_row.append(dd_mono_size)
    set_box.append(fonts_row)

    # Row 2: Antialiasing + Hinting + Restore Aero7 Recommended Fonts
    rend_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    aa_kl = Gtk.Label(label=t("fnt.antialias"), xalign=0.0)
    aa_kl.add_css_class("cp-b2-wc-label")
    aa_kl.set_valign(Gtk.Align.CENTER)
    rend_row.append(aa_kl)

    dd_aa = Gtk.DropDown.new_from_strings([t(k) for _, k in FONT_ANTIALIAS_OPTIONS])
    dd_aa.add_css_class("cp-dropdown")
    dd_aa.add_css_class("cp-b2-compact-dd")
    dd_aa.set_sensitive(has_iface)
    aa_idx = 0
    for idx, (val, _) in enumerate(FONT_ANTIALIAS_OPTIONS):
        if val == cur_aa:
            aa_idx = idx
            break
    dd_aa.set_selected(aa_idx)
    rend_row.append(dd_aa)

    hint_kl = Gtk.Label(label=t("fnt.hinting"), xalign=0.0)
    hint_kl.add_css_class("cp-b2-wc-label")
    hint_kl.set_margin_start(10)
    hint_kl.set_valign(Gtk.Align.CENTER)
    rend_row.append(hint_kl)

    dd_hint = Gtk.DropDown.new_from_strings([t(k) for _, k in FONT_HINTING_OPTIONS])
    dd_hint.add_css_class("cp-dropdown")
    dd_hint.add_css_class("cp-b2-compact-dd")
    dd_hint.set_sensitive(has_iface)
    hint_idx = 1
    for idx, (val, _) in enumerate(FONT_HINTING_OPTIONS):
        if val == cur_hint:
            hint_idx = idx
            break
    dd_hint.set_selected(hint_idx)
    rend_row.append(dd_hint)

    rend_spacer = Gtk.Box()
    rend_spacer.set_hexpand(True)
    rend_row.append(rend_spacer)

    btn_recommended = Gtk.Button(label=t("fnt.btn_recommended"))
    btn_recommended.add_css_class("aero7-win7-btn")
    btn_recommended.add_css_class("cp-b2-compact-btn")
    btn_recommended.set_sensitive(has_iface)
    rend_row.append(btn_recommended)
    set_box.append(rend_row)

    def _sync_font_dropdowns(fonts_list: list[dict[str, Any]]) -> None:
        ui_names: list[str] = []
        mono_names: list[str] = []
        seen_ui: set[str] = set()
        seen_mono: set[str] = set()

        def _add(target: list[str], seen: set[str], fam: str) -> None:
            k = fam.lower()
            if fam and k not in seen:
                seen.add(k)
                target.append(fam)

        _add(ui_names, seen_ui, font_state["ui_fam"])
        for rec in fonts_list:
            _add(ui_names, seen_ui, rec["family"])

        _add(mono_names, seen_mono, font_state["mono_fam"])
        for rec in fonts_list:
            if rec["is_monospace"] or rec["family"].lower() == "consolas":
                _add(mono_names, seen_mono, rec["family"])
        if len(mono_names) == 1:
            for rec in fonts_list[:20]:
                _add(mono_names, seen_mono, rec["family"])

        ui_choices.clear()
        ui_choices.extend(ui_names)
        mono_choices.clear()
        mono_choices.extend(mono_names)

        prev = font_state["syncing"]
        font_state["syncing"] = True
        try:
            dd_ui_font.set_model(Gtk.StringList.new(ui_choices))
            dd_mono_font.set_model(Gtk.StringList.new(mono_choices))
            ui_idx = next(
                (i for i, n in enumerate(ui_choices) if n.lower() == font_state["ui_fam"].lower()),
                0,
            )
            mono_idx = next(
                (i for i, n in enumerate(mono_choices) if n.lower() == font_state["mono_fam"].lower()),
                0,
            )
            dd_ui_font.set_selected(ui_idx)
            dd_mono_font.set_selected(mono_idx)
        finally:
            font_state["syncing"] = prev

    def _write_ui_font(fam: str, size_pt: int, notify: bool = True) -> None:
        font_state["ui_fam"] = fam
        font_state["ui_size"] = size_pt
        desc_str = format_font_desc(fam, size_pt)
        prev = font_state["syncing"]
        font_state["syncing"] = True
        try:
            if all(n.lower() != fam.lower() for n in ui_choices):
                ui_choices.insert(0, fam)
                dd_ui_font.set_model(Gtk.StringList.new(ui_choices))
            idx = next((i for i, n in enumerate(ui_choices) if n.lower() == fam.lower()), 0)
            dd_ui_font.set_selected(idx)
        finally:
            font_state["syncing"] = prev
        if iface_gs is not None and _schema_has_key(iface_gs, "font-name"):
            try:
                iface_gs.set_string("font-name", desc_str)
            except Exception:
                pass
        if notify:
            win._show_notice(t("fnt.applied_ui", font=desc_str))

    def _write_mono_font(fam: str, size_pt: int, notify: bool = True) -> None:
        font_state["mono_fam"] = fam
        font_state["mono_size"] = size_pt
        desc_str = format_font_desc(fam, size_pt)
        prev = font_state["syncing"]
        font_state["syncing"] = True
        try:
            if all(n.lower() != fam.lower() for n in mono_choices):
                mono_choices.insert(0, fam)
                dd_mono_font.set_model(Gtk.StringList.new(mono_choices))
            idx = next((i for i, n in enumerate(mono_choices) if n.lower() == fam.lower()), 0)
            dd_mono_font.set_selected(idx)
        finally:
            font_state["syncing"] = prev
        if iface_gs is not None and _schema_has_key(iface_gs, "monospace-font-name"):
            try:
                iface_gs.set_string("monospace-font-name", desc_str)
            except Exception:
                pass
        if notify:
            win._show_notice(t("fnt.applied_mono", font=desc_str))

    def _on_ui_font_dd_changed(dd: Gtk.DropDown, _pspec: Any) -> None:
        if font_state["syncing"]:
            return
        idx = dd.get_selected()
        if 0 <= idx < len(ui_choices):
            fam = ui_choices[idx]
            _write_ui_font(fam, 9, notify=True)
            font_state["family"] = fam
            specimen_da.queue_draw()

    def _on_mono_font_dd_changed(dd: Gtk.DropDown, _pspec: Any) -> None:
        if font_state["syncing"]:
            return
        idx = dd.get_selected()
        if 0 <= idx < len(mono_choices):
            fam = mono_choices[idx]
            ms_idx = dd_mono_size.get_selected()
            mono_pt = CURATED_MONO_FONT_SIZES[ms_idx] if 0 <= ms_idx < len(CURATED_MONO_FONT_SIZES) else 9
            _write_mono_font(fam, mono_pt, notify=True)
            font_state["family"] = fam
            specimen_da.queue_draw()

    def _on_text_scale_dd_changed(dd: Gtk.DropDown, _pspec: Any) -> None:
        if font_state["syncing"]:
            return
        idx = dd.get_selected()
        if 0 <= idx < len(CURATED_TEXT_SCALE_PRESETS):
            fac, _dpi, px_h, _tk, _dk = CURATED_TEXT_SCALE_PRESETS[idx]
            snapped = apply_decoupled_text_scale(fac, iface_gs)
            font_state["text_scale"] = snapped
            win._show_notice(t("fnt.applied_text_scale", pct=int(round(snapped * 100)), px=px_h))

    def _on_mono_size_dd_changed(dd: Gtk.DropDown, _pspec: Any) -> None:
        if font_state["syncing"]:
            return
        idx = dd.get_selected()
        if 0 <= idx < len(CURATED_MONO_FONT_SIZES):
            _write_mono_font(font_state["mono_fam"], CURATED_MONO_FONT_SIZES[idx], notify=False)

    def _on_aa_changed(dd: Gtk.DropDown, _pspec: Any) -> None:
        if font_state["syncing"] or iface_gs is None:
            return
        idx = dd.get_selected()
        if 0 <= idx < len(FONT_ANTIALIAS_OPTIONS) and _schema_has_key(iface_gs, "font-antialiasing"):
            try:
                iface_gs.set_string("font-antialiasing", FONT_ANTIALIAS_OPTIONS[idx][0])
            except Exception:
                pass

    def _on_hint_changed(dd: Gtk.DropDown, _pspec: Any) -> None:
        if font_state["syncing"] or iface_gs is None:
            return
        idx = dd.get_selected()
        if 0 <= idx < len(FONT_HINTING_OPTIONS) and _schema_has_key(iface_gs, "font-hinting"):
            try:
                iface_gs.set_string("font-hinting", FONT_HINTING_OPTIONS[idx][0])
            except Exception:
                pass

    def _on_restore_recommended(_btn: Gtk.Button) -> None:
        installed_map = {f["family"].lower(): f["family"] for f in font_state["all_fonts"]}
        chosen_ui = (
            installed_map.get("segoe ui")
            or installed_map.get("microsoft yahei")
            or installed_map.get("selawik")
            or installed_map.get("noto sans")
            or "Sans"
        )
        chosen_mono = (
            installed_map.get("consolas")
            or installed_map.get("noto sans mono")
            or "Monospace"
        )
        rec_ts_idx = min(
            range(len(CURATED_TEXT_SCALE_PRESETS)),
            key=lambda i: abs(CURATED_TEXT_SCALE_PRESETS[i][0] - DEFAULT_RECOMMENDED_TEXT_SCALE),
        )
        font_state["syncing"] = True
        try:
            dd_text_scale.set_selected(rec_ts_idx)
            dd_mono_size.set_selected(0)  # 9 pt
            dd_aa.set_selected(0)         # rgba
            dd_hint.set_selected(3)       # full (Win7 ClearType bytecode hinting)
        finally:
            font_state["syncing"] = False

        _write_ui_font(chosen_ui, 9, notify=False)
        _write_mono_font(chosen_mono, 9, notify=False)
        apply_decoupled_text_scale(DEFAULT_RECOMMENDED_TEXT_SCALE, iface_gs)
        font_state["text_scale"] = DEFAULT_RECOMMENDED_TEXT_SCALE
        if iface_gs is not None:
            try:
                if _schema_has_key(iface_gs, "document-font-name"):
                    iface_gs.set_string("document-font-name", format_font_desc(chosen_ui, 9))
                if _schema_has_key(iface_gs, "font-antialiasing"):
                    iface_gs.set_string("font-antialiasing", "rgba")
                if _schema_has_key(iface_gs, "font-hinting"):
                    iface_gs.set_string("font-hinting", "full")
            except Exception:
                pass
        win._show_notice(
            t(
                "fnt.applied_preset",
                ui=f"{format_font_desc(chosen_ui, 9)} (125% / 15px)",
                mono=format_font_desc(chosen_mono, 9),
            )
        )

    dd_ui_font.connect("notify::selected", _on_ui_font_dd_changed)
    dd_mono_font.connect("notify::selected", _on_mono_font_dd_changed)
    dd_text_scale.connect("notify::selected", _on_text_scale_dd_changed)
    dd_mono_size.connect("notify::selected", _on_mono_size_dd_changed)
    dd_aa.connect("notify::selected", _on_aa_changed)
    dd_hint.connect("notify::selected", _on_hint_changed)
    btn_recommended.connect("clicked", _on_restore_recommended)

    # ------------------------------------------------------------------
    # Section 2: Live Multi-Size Preview Canvas (Pure-White Win7 Specimen)
    # ------------------------------------------------------------------
    pane.append(win._make_section_header(t("fnt.sec_preview")))

    prev_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    prev_box.add_css_class("cp-b2-fonts-section")
    pane.append(prev_box)

    sample_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    slbl = Gtk.Label(label=t("fnt.sample_label"), xalign=0.0)
    slbl.add_css_class("cp-b2-wc-label")
    slbl.set_valign(Gtk.Align.CENTER)
    sample_row.append(slbl)

    sample_entry = Gtk.Entry()
    sample_entry.add_css_class("cp-inline-filter")
    sample_entry.set_hexpand(True)
    sample_entry.set_text(font_state["sample_text"])
    sample_row.append(sample_entry)

    btn_set_ui = Gtk.Button(label=t("fnt.btn_set_ui"))
    btn_set_ui.add_css_class("aero7-win7-btn")
    btn_set_ui.add_css_class("primary")
    btn_set_ui.add_css_class("cp-b2-compact-btn")
    btn_set_ui.set_sensitive(has_iface)
    sample_row.append(btn_set_ui)

    btn_set_mono = Gtk.Button(label=t("fnt.btn_set_mono"))
    btn_set_mono.add_css_class("aero7-win7-btn")
    btn_set_mono.add_css_class("cp-b2-compact-btn")
    btn_set_mono.set_sensitive(has_iface)
    sample_row.append(btn_set_mono)
    prev_box.append(sample_row)

    canvas_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    canvas_frame.add_css_class("cp-b2-font-canvas-frame")
    specimen_da = _make_font_specimen_canvas(font_state)
    canvas_frame.append(specimen_da)
    prev_box.append(canvas_frame)

    file_lbl = Gtk.Label(label="", xalign=0.0)
    file_lbl.add_css_class("cp-event-id")
    file_lbl.set_hexpand(True)
    file_lbl.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
    prev_box.append(file_lbl)

    def _on_sample_changed(ent: Gtk.Entry) -> None:
        font_state["sample_text"] = ent.get_text() or t("fnt.sample_default")
        specimen_da.queue_draw()

    sample_entry.connect("changed", _on_sample_changed)
    btn_set_ui.connect(
        "clicked",
        lambda _b: _write_ui_font(font_state["family"], 9, notify=True),
    )
    btn_set_mono.connect(
        "clicked",
        lambda _b: _write_mono_font(font_state["family"], int(font_state["mono_size"]), notify=True),
    )

    # ------------------------------------------------------------------
    # Section 3: Installed System Font Families Browser (Async fc-list)
    # ------------------------------------------------------------------
    pane.append(win._make_section_header(t("fnt.sec_browser")))

    bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    bar.add_css_class("cp-win7-cmdbar")
    pane.append(bar)

    filter_entry = Gtk.Entry()
    filter_entry.add_css_class("cp-inline-filter")
    filter_entry.set_placeholder_text(t("fnt.filter_placeholder"))
    filter_entry.set_hexpand(True)
    bar.append(filter_entry)

    tab_buttons: list[tuple[str, Gtk.Button]] = []
    for tab_id, tab_key in (
        ("all", "fnt.tab_all"),
        ("pinned", "fnt.tab_pinned"),
        ("mono", "fnt.tab_mono"),
    ):
        tb = Gtk.Button(label=t(tab_key))
        tb.add_css_class("cp-size-btn")
        tb.set_cursor_from_name("pointer")
        if tab_id == "all":
            tb.add_css_class("selected")
        bar.append(tb)
        tab_buttons.append((tab_id, tb))

    btn_install_font = Gtk.Button(label=ft("fnt.btn_install"))
    btn_install_font.add_css_class("aero7-win7-btn")
    btn_install_font.add_css_class("cp-b2-compact-btn")
    btn_install_font.connect("clicked", _on_install_font_clicked)
    bar.append(btn_install_font)

    btn_preview_font = Gtk.Button(label=ft("fnt.btn_preview"))
    btn_preview_font.add_css_class("aero7-win7-btn")
    btn_preview_font.add_css_class("cp-b2-compact-btn")
    bar.append(btn_preview_font)

    count_lbl = Gtk.Label(label=t("fnt.loading"), xalign=1.0)
    count_lbl.add_css_class("cp-page-subtitle")
    count_lbl.set_valign(Gtk.Align.CENTER)
    bar.append(count_lbl)

    list_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    list_frame.add_css_class("cp-win7-sunken-list")
    pane.append(list_frame)

    list_scroll = Gtk.ScrolledWindow()
    list_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    list_scroll.set_min_content_height(240)
    list_scroll.set_max_content_height(320)
    list_scroll.set_hexpand(True)
    list_frame.append(list_scroll)

    font_listbox = Gtk.ListBox()
    font_listbox.add_css_class("cp-font-listbox")
    font_listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
    font_listbox.set_activate_on_single_click(False)
    list_scroll.set_child(font_listbox)

    row_meta_map: dict[Gtk.ListBoxRow, dict[str, Any]] = {}
    selected_rec_ref: list[dict[str, Any] | None] = [None]

    def _open_viewer_for_record(rec: dict[str, Any] | None) -> None:
        if rec is None:
            return
        open_font_viewer_window(
            win,
            font_path=rec.get("sample_file") or None,
            font_family=rec.get("family") or None,
            on_installed=lambda: (
                rebuild_fonts_page(win, force_rescan=True)
                if (not getattr(win, "_destroyed", False) and getattr(win, "current_page", "") == "fonts")
                else None
            ),
        )

    def _select_font_record(rec: dict[str, Any]) -> None:
        selected_rec_ref[0] = rec
        font_state["family"] = rec["family"]
        sf = rec.get("sample_file", "")
        file_lbl.set_text(f"{t('fnt.file_label')} {sf}" if sf else "")
        specimen_da.queue_draw()

    def _on_row_selected(_lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if row is None:
            return
        rec = row_meta_map.get(row)
        if rec is not None:
            _select_font_record(rec)

    def _on_row_activated(_lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if row is None:
            return
        rec = row_meta_map.get(row)
        if rec is not None:
            _open_viewer_for_record(rec)

    font_listbox.connect("row-selected", _on_row_selected)
    font_listbox.connect("row-activated", _on_row_activated)
    btn_preview_font.connect("clicked", lambda _b: _open_viewer_for_record(selected_rec_ref[0]))

    def _render_font_rows() -> None:
        _clear_listbox(font_listbox)
        row_meta_map.clear()

        all_fonts: list[dict[str, Any]] = font_state["all_fonts"]
        ql = font_state["query"].strip().lower()
        tab = font_state["tab"]

        filtered: list[dict[str, Any]] = []
        for rec in all_fonts:
            if tab == "pinned" and not rec["is_pinned"]:
                continue
            if tab == "mono" and not rec["is_monospace"]:
                continue
            if ql:
                hay = (rec["family"] + " " + " ".join(rec["styles"])).lower()
                if ql not in hay:
                    continue
            filtered.append(rec)

        count_lbl.set_text(t("fnt.count", shown=len(filtered), total=len(all_fonts)))

        if not filtered:
            row = Gtk.ListBoxRow()
            row.set_selectable(False)
            em = Gtk.Label(label=t("fnt.empty", q=font_state["query"] or tab), xalign=0.0)
            em.add_css_class("cp-page-subtitle")
            em.set_margin_top(12)
            em.set_margin_bottom(12)
            em.set_margin_start(12)
            row.set_child(em)
            font_listbox.append(row)
            return

        selected_row: Gtk.ListBoxRow | None = None
        active_fam_low = font_state["family"].lower()

        for rec in filtered:
            row = Gtk.ListBoxRow()
            row.add_css_class("cp-font-row")
            row.set_tooltip_text(ft("fnt.row_tooltip"))
            if rec["is_pinned"]:
                row.add_css_class("pinned")

            hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            hbox.set_margin_top(5)
            hbox.set_margin_bottom(5)
            hbox.set_margin_start(10)
            hbox.set_margin_end(10)

            name_lbl = Gtk.Label(label=rec["family"], xalign=0.0)
            name_lbl.add_css_class("cp-font-name")
            name_lbl.set_hexpand(True)
            name_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            try:
                attrs = Pango.AttrList()
                attrs.insert(Pango.attr_family_new(rec["family"]))
                name_lbl.set_attributes(attrs)
            except Exception:
                pass
            hbox.append(name_lbl)

            if rec["is_pinned"]:
                pin_badge = Gtk.Label(label=f"★ {t('fnt.badge_pinned')}")
                pin_badge.add_css_class("cp-font-pin-badge")
                pin_badge.set_valign(Gtk.Align.CENTER)
                hbox.append(pin_badge)

            if rec["is_monospace"]:
                mono_badge = Gtk.Label(label=t("fnt.badge_mono"))
                mono_badge.add_css_class("cp-source-tag")
                mono_badge.set_valign(Gtk.Align.CENTER)
                hbox.append(mono_badge)

            st_lbl = Gtk.Label(label=t("fnt.styles_count", n=rec["style_count"]))
            st_lbl.add_css_class("cp-meta-pill")
            st_lbl.set_valign(Gtk.Align.CENTER)
            hbox.append(st_lbl)

            row.set_child(hbox)
            font_listbox.append(row)
            row_meta_map[row] = rec

            if rec["family"].lower() == active_fam_low and selected_row is None:
                selected_row = row

        if selected_row is None:
            first = font_listbox.get_row_at_index(0)
            if first is not None and first in row_meta_map:
                selected_row = first
        if selected_row is not None:
            font_listbox.select_row(selected_row)

    def _on_tab_clicked(tid: str) -> None:
        font_state["tab"] = tid
        for k, b in tab_buttons:
            if k == tid:
                b.add_css_class("selected")
            else:
                b.remove_css_class("selected")
        _render_font_rows()

    for tid, tb in tab_buttons:
        tb.connect("clicked", lambda _b, k=tid: _on_tab_clicked(k))

    def _on_filter_changed(ent: Gtk.Entry) -> None:
        font_state["query"] = ent.get_text()
        _render_font_rows()

    filter_entry.connect("changed", _on_filter_changed)

    def _apply_loaded_fonts(fonts_list: list[dict[str, Any]]) -> bool:
        if getattr(win, "_destroyed", False) or getattr(win, "_font_page_gen", 0) != gen:
            return False
        if not fonts_list:
            fonts_list = collect_pango_fallback_fonts(win)
        win._font_cache = fonts_list
        font_state["all_fonts"] = fonts_list
        _sync_font_dropdowns(fonts_list)
        _render_font_rows()
        return False

    cached = getattr(win, "_font_cache", None)
    if isinstance(cached, list) and cached:
        font_state["all_fonts"] = cached
        _sync_font_dropdowns(cached)
        _render_font_rows()
    else:
        def _scan_worker() -> None:
            data = collect_system_fonts()
            GLib.idle_add(_apply_loaded_fonts, data)

        threading.Thread(target=_scan_worker, daemon=True).start()

rebuild_accounts_page = rebuild_users_page

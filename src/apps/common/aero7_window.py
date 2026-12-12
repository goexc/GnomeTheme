#!/usr/bin/env python3
"""
Aero7 Glass - Shared Native GTK4 Application Base & 5-Language GSettings Bridge

Provides:
  - Aero7AppWindow: pixel-locked Windows 7 4-sided frosted glass frame,
    30px transparent titlebar (16px color icon + white-halo title + flush-top
    zero-gap Min/Max/Close crystal capsule), etched double-bevel client frame,
    automatic priority-810 CSS loading, and live 5-language GSettings sync.
  - BaseI18n: en, zh-CN, zh-TW, ja, ko dictionary helper synced to Aero7 Glass.
  - Reusable Win7 menu/popover/icon builders.
"""

from __future__ import annotations

import locale
import os
from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")

from gi.repository import Gdk, Gio, Gtk, Pango  # noqa: E402

SCHEMA_ID = "org.gnome.shell.extensions.aero7-glass"
_CHROME_CSS_LOADED = False
_EXTRA_CSS_LOADED: set[str] = set()


def normalize_lang(code: str | None) -> str:
    if not code or code == "auto":
        env_lang = (
            os.environ.get("LC_ALL")
            or os.environ.get("LC_MESSAGES")
            or os.environ.get("LANG")
            or (locale.getlocale()[0] if locale.getlocale() else "")
            or "en"
        )
        code = env_lang
    low = code.lower().replace("_", "-")
    if low.startswith(("zh-tw", "zh-hk", "zh-hant")):
        return "zh-TW"
    if low.startswith("zh"):
        return "zh-CN"
    if low.startswith("ja"):
        return "ja"
    if low.startswith("ko"):
        return "ko"
    return "en"


def load_aero7_gsettings() -> Gio.Settings | None:
    candidates = [
        Path.home() / ".local/share/gnome-shell/extensions/aero7-glass@aero7-theme/schemas",
        Path("/usr/share/gnome-shell/extensions/aero7-glass@aero7-theme/schemas"),
    ]
    for sdir in candidates:
        if (sdir / "gschemas.compiled").is_file():
            try:
                src = Gio.SettingsSchemaSource.new_from_directory(
                    str(sdir),
                    Gio.SettingsSchemaSource.get_default(),
                    False,
                )
                schema = src.lookup(SCHEMA_ID, True)
                if schema:
                    return Gio.Settings.new_full(schema, None, None)
            except Exception:
                pass
    try:
        default_src = Gio.SettingsSchemaSource.get_default()
        if default_src and default_src.lookup(SCHEMA_ID, True):
            return Gio.Settings.new(SCHEMA_ID)
    except Exception:
        pass
    return None


def detect_theme_language(settings: Gio.Settings | None) -> str:
    if settings is not None:
        try:
            val = settings.get_string("theme-language")
            if val and val != "auto":
                return normalize_lang(val)
        except Exception:
            pass
    return normalize_lang("auto")


class BaseI18n:
    def __init__(self, strings: dict[str, dict[str, str]], settings: Gio.Settings | None = None) -> None:
        self._strings = strings
        self.settings = settings
        self.lang = detect_theme_language(settings)

    def refresh(self) -> str:
        self.lang = detect_theme_language(self.settings)
        return self.lang

    def t(self, key: str, **kwargs: Any) -> str:
        table = self._strings.get(self.lang) or self._strings.get("en", {})
        raw = table.get(key) or self._strings.get("en", {}).get(key) or key
        if kwargs:
            try:
                return raw.format(**kwargs)
            except Exception:
                return raw
        return raw


def ensure_aero7_css(extra_css_path: Path | None = None) -> None:
    """Load shared Aero7 chrome CSS (priority 810) and optional app CSS (priority 815)."""
    global _CHROME_CSS_LOADED
    display = Gdk.Display.get_default()
    if display is None:
        return
    if not _CHROME_CSS_LOADED:
        chrome = Path(__file__).resolve().parent / "aero7_chrome.css"
        if chrome.is_file():
            prov = Gtk.CssProvider()
            prov.load_from_path(str(chrome))
            Gtk.StyleContext.add_provider_for_display(
                display,
                prov,
                Gtk.STYLE_PROVIDER_PRIORITY_USER + 10,
            )
            _CHROME_CSS_LOADED = True

    if extra_css_path and extra_css_path.is_file():
        key = str(extra_css_path.resolve())
        if key not in _EXTRA_CSS_LOADED:
            prov = Gtk.CssProvider()
            prov.load_from_path(key)
            Gtk.StyleContext.add_provider_for_display(
                display,
                prov,
                Gtk.STYLE_PROVIDER_PRIORITY_USER + 15,
            )
            _EXTRA_CSS_LOADED.add(key)


def make_color_icon(
    icon_name: str,
    pixel_size: int = 16,
    css_class: str = "aero7-app-icon",
    fallback: str | None = None,
) -> Gtk.Image:
    chosen = icon_name
    if fallback:
        display = Gdk.Display.get_default()
        if display is not None:
            theme = Gtk.IconTheme.get_for_display(display)
            if not theme.has_icon(icon_name):
                chosen = fallback
    img = Gtk.Image.new_from_icon_name(chosen)
    img.set_pixel_size(pixel_size)
    img.add_css_class(css_class)
    return img


class Aero7AppWindow(Gtk.ApplicationWindow):
    """
    Base GTK4 window giving every Aero7 utility authentic Windows 7 Ultimate chrome:
      - 6px 4-sided transparent glass outer frame (paired with Mutter 4-sided blur/shader)
      - 30px transparent WindowHandle titlebar with 16px color icon + luminous title
      - Flush-top zero-gap Min/Max/Close crystal caption capsule
      - Etched double-bevel opaque client container (`self.client_box`)
    """

    def __init__(
        self,
        app: Gtk.Application,
        title: str,
        icon_name: str,
        width: int = 640,
        height: int = 480,
        show_min: bool = True,
        show_max: bool = True,
        white_client: bool = False,
        extra_css: Path | None = None,
    ) -> None:
        ensure_aero7_css(extra_css)
        super().__init__(application=app)
        self.set_default_size(width, height)
        self.add_css_class("aero7-app-window")
        self.set_title(title)

        self.gsettings = load_aero7_gsettings()
        self._active_popover: Gtk.Popover | None = None

        # Top 30px transparent Aero glass titlebar
        self.titlebar_handle = Gtk.WindowHandle()
        self.titlebar_handle.add_css_class("aero7-app-titlebar")

        title_overlay = Gtk.Overlay()
        self.titlebar_handle.set_child(title_overlay)

        left_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        left_box.add_css_class("aero7-app-title-left")
        left_box.set_valign(Gtk.Align.CENTER)
        left_box.set_hexpand(True)

        self.title_icon = make_color_icon(icon_name, 16, "aero7-app-icon")
        left_box.append(self.title_icon)

        self.title_label = Gtk.Label(label=title, xalign=0.0)
        self.title_label.add_css_class("aero7-app-title")
        self.title_label.set_ellipsize(Pango.EllipsizeMode.END)
        left_box.append(self.title_label)
        title_overlay.set_child(left_box)

        cap_wrap = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        cap_wrap.add_css_class("aero7-caption-wrap")
        cap_wrap.set_halign(Gtk.Align.END)
        cap_wrap.set_valign(Gtk.Align.START)

        if show_min and show_max:
            self.win_controls = Gtk.WindowControls(side=Gtk.PackType.END)
            cap_wrap.append(self.win_controls)
        else:
            btns: list[Gtk.Button] = []
            if show_min:
                b_min = Gtk.Button()
                b_min.add_css_class("aero7-cap-btn")
                b_min.set_child(Gtk.Image.new_from_icon_name("window-minimize-symbolic"))
                b_min.connect("clicked", lambda _b: self.minimize())
                btns.append(b_min)
            if show_max:
                b_max = Gtk.Button()
                b_max.add_css_class("aero7-cap-btn")
                b_max.set_child(Gtk.Image.new_from_icon_name("window-maximize-symbolic"))
                b_max.connect("clicked", lambda _b: self.unmaximize() if self.is_maximized() else self.maximize())
                btns.append(b_max)
            b_close = Gtk.Button()
            b_close.add_css_class("aero7-cap-btn")
            b_close.add_css_class("close")
            b_close.set_child(Gtk.Image.new_from_icon_name("window-close-symbolic"))
            b_close.connect("clicked", lambda _b: self.close())
            btns.append(b_close)

            for i, b in enumerate(btns):
                if i == 0:
                    b.add_css_class("first")
                if i == len(btns) - 1:
                    b.add_css_class("last")
                else:
                    b.add_css_class("mid")
                cap_wrap.append(b)

        title_overlay.add_overlay(cap_wrap)
        self.set_titlebar(self.titlebar_handle)

        # Solid etched double-bevel client interior
        self.client_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.client_box.add_css_class("aero7-app-client")
        if white_client:
            self.client_box.add_css_class("white-bg")
        self.client_box.set_hexpand(True)
        self.client_box.set_vexpand(True)
        self.set_child(self.client_box)

    def set_aero_title(self, title: str) -> None:
        self.set_title(title)
        self.title_label.set_text(title)

    def make_popover(self, parent: Gtk.Widget) -> Gtk.Popover:
        if self._active_popover is not None:
            try:
                self._active_popover.popdown()
                self._active_popover.unparent()
            except Exception:
                pass
        pop = Gtk.Popover()
        pop.add_css_class("aero7-popover")
        pop.set_has_arrow(False)
        pop.set_parent(parent)
        self._active_popover = pop
        return pop

    def add_menu_row(
        self,
        box: Gtk.Box,
        label: str,
        callback: Callable[[], Any],
        pop: Gtk.Popover,
        active: bool = False,
        shortcut: str = "",
        checked: bool | None = None,
    ) -> None:
        btn = Gtk.Button()
        btn.add_css_class("aero7-menu-row")
        if active:
            btn.add_css_class("active-mode")
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        prefix = ""
        if checked is True:
            prefix = "✓ "
        elif checked is False:
            prefix = "   "
        lbl = Gtk.Label(label=f"{prefix}{label}", xalign=0.0)
        lbl.set_hexpand(True)
        row.append(lbl)
        if shortcut:
            sl = Gtk.Label(label=shortcut, xalign=1.0)
            sl.add_css_class("aero7-menu-shortcut")
            row.append(sl)
        btn.set_child(row)
        btn.connect("clicked", lambda _b: (pop.popdown(), callback()))
        box.append(btn)


def make_dialog_footer(
    buttons: list[tuple[str, Callable[[], Any], bool]],
    *,
    footer_class: str = "aero7-dialog-footer",
    button_class: str = "aero7-win7-btn",
) -> tuple[Gtk.Box, list[Gtk.Button]]:
    """Build a full-width Windows 7 bottom dialog action strip with right-aligned glossy buttons."""
    footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    footer.add_css_class(footer_class)
    footer.set_hexpand(True)
    footer.set_halign(Gtk.Align.FILL)

    spacer = Gtk.Box()
    spacer.set_hexpand(True)
    footer.append(spacer)

    created: list[Gtk.Button] = []
    for label, callback, is_primary in buttons:
        btn = Gtk.Button(label=label)
        btn.add_css_class(button_class)
        if is_primary:
            btn.add_css_class("primary")
        btn.connect("clicked", lambda _b, cb=callback: cb())
        footer.append(btn)
        created.append(btn)

    return footer, created


class Aero7DialogWindow(Gtk.Window):
    """
    Unified Windows 7 Ultimate Aero Glass child/modal dialog window:
      - 6px 4-sided transparent crystal glass outer bezel (paired with Mutter blur/shader)
      - 30px transparent WindowHandle titlebar with 16px color icon + luminous white-halo title
        + flush-top single crimson crystal Close button
      - Etched double-bevel opaque client interior (`self.client_box`)
      - Automatic priority-810 `aero7_chrome.css` loading & Escape-to-close handling
    """

    def __init__(
        self,
        parent: Gtk.Window | None,
        title: str,
        icon_name: str = "dialog-information",
        width: int = 400,
        height: int = -1,
        modal: bool = True,
        resizable: bool = False,
        white_client: bool = True,
        extra_css: Path | None = None,
        close_on_escape: bool = True,
    ) -> None:
        ensure_aero7_css(extra_css)
        super().__init__()
        if parent is not None:
            self.set_transient_for(parent)
            self.set_destroy_with_parent(True)
        self.set_modal(modal)
        self.set_resizable(resizable)
        self.set_default_size(width, height)
        self.add_css_class("aero7-app-window")
        self.add_css_class("aero7-dialog-window")
        self.set_title(title)

        titlebar = Gtk.WindowHandle()
        titlebar.add_css_class("aero7-app-titlebar")
        overlay = Gtk.Overlay()
        titlebar.set_child(overlay)

        left_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        left_box.add_css_class("aero7-app-title-left")
        left_box.set_valign(Gtk.Align.CENTER)
        left_box.set_hexpand(True)

        self.title_icon = make_color_icon(icon_name, 16, "aero7-app-icon")
        left_box.append(self.title_icon)

        self.title_label = Gtk.Label(label=title, xalign=0.0)
        self.title_label.add_css_class("aero7-app-title")
        self.title_label.set_ellipsize(Pango.EllipsizeMode.END)
        left_box.append(self.title_label)
        overlay.set_child(left_box)

        cap_wrap = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        cap_wrap.add_css_class("aero7-caption-wrap")
        cap_wrap.set_halign(Gtk.Align.END)
        cap_wrap.set_valign(Gtk.Align.START)

        close_btn = Gtk.Button()
        close_btn.add_css_class("aero7-cap-btn")
        close_btn.add_css_class("close")
        close_btn.add_css_class("first")
        close_btn.add_css_class("last")
        close_btn.set_child(Gtk.Image.new_from_icon_name("window-close-symbolic"))
        close_btn.connect("clicked", lambda _b: self.close())
        cap_wrap.append(close_btn)
        overlay.add_overlay(cap_wrap)
        self.set_titlebar(titlebar)

        self.client_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.client_box.add_css_class("aero7-app-client")
        self.client_box.add_css_class("aero7-dialog-client")
        if white_client:
            self.client_box.add_css_class("white-bg")
        self.client_box.set_hexpand(True)
        self.client_box.set_vexpand(True)
        self.set_child(self.client_box)

        if close_on_escape:
            esc_ctrl = Gtk.EventControllerKey()
            esc_ctrl.connect("key-pressed", self._on_escape_key)
            self.add_controller(esc_ctrl)

    def _on_escape_key(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        _state: Gdk.ModifierType,
    ) -> bool:
        if keyval == Gdk.KEY_Escape:
            self.close()
            return True
        return False

    def set_dialog_title(self, title: str) -> None:
        self.set_title(title)
        self.title_label.set_text(title)

    def add_footer_buttons(
        self,
        buttons: list[tuple[str, Callable[[], Any], bool]],
        *,
        footer_class: str = "aero7-dialog-footer",
        button_class: str = "aero7-win7-btn",
    ) -> list[Gtk.Button]:
        """Append a full-width Windows 7 action footer and return created buttons."""
        footer, created = make_dialog_footer(
            buttons,
            footer_class=footer_class,
            button_class=button_class,
        )
        self.client_box.append(footer)
        for (_, _, is_primary), btn in zip(buttons, created):
            if is_primary:
                self.set_default_widget(btn)
                break
        return created


def show_aero7_confirm_dialog(
    parent: Gtk.Window | None,
    title: str,
    message: str,
    on_confirm: Callable[[], Any],
    *,
    heading: str | None = None,
    icon_name: str = "dialog-warning",
    title_icon: str | None = None,
    confirm_label: str = "Yes",
    cancel_label: str = "No",
    default_cancel: bool = False,
    enable_yn_keys: bool = True,
    width: int = 432,
) -> Aero7DialogWindow:
    """Present an authentic Windows 7 Aero Glass TaskDialog confirmation window."""
    dlg = Aero7DialogWindow(
        parent,
        title=title,
        icon_name=title_icon or icon_name,
        width=width,
        modal=True,
        resizable=False,
        white_client=True,
    )

    body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
    body.add_css_class("aero7-dialog-body")
    body.set_vexpand(True)

    icon = make_color_icon(icon_name, 42, "aero7-app-icon")
    icon.set_valign(Gtk.Align.START)
    body.append(icon)

    text_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    text_col.set_hexpand(True)
    text_col.set_valign(Gtk.Align.CENTER)

    if heading:
        hdr_lbl = Gtk.Label(label=heading, xalign=0.0)
        hdr_lbl.add_css_class("aero7-dialog-heading")
        hdr_lbl.set_wrap(True)
        hdr_lbl.set_max_width_chars(44)
        text_col.append(hdr_lbl)

    if message:
        msg_lbl = Gtk.Label(label=message, xalign=0.0)
        msg_lbl.add_css_class("aero7-dialog-sub" if heading else "aero7-dialog-message")
        msg_lbl.set_wrap(True)
        msg_lbl.set_max_width_chars(46)
        text_col.append(msg_lbl)

    body.append(text_col)
    dlg.client_box.append(body)

    done = [False]

    def _do_confirm() -> None:
        if done[0]:
            return
        done[0] = True
        dlg.close()
        on_confirm()

    def _do_cancel() -> None:
        if done[0]:
            return
        done[0] = True
        dlg.close()

    btns = dlg.add_footer_buttons(
        [
            (confirm_label, _do_confirm, not default_cancel),
            (cancel_label, _do_cancel, default_cancel),
        ]
    )

    if enable_yn_keys:
        key_ctrl = Gtk.EventControllerKey()

        def _on_key(
            _c: Gtk.EventControllerKey,
            keyval: int,
            _keycode: int,
            state: Gdk.ModifierType,
        ) -> bool:
            mods = state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK | Gdk.ModifierType.SUPER_MASK)
            if mods:
                return False
            if keyval in (Gdk.KEY_y, Gdk.KEY_Y):
                _do_confirm()
                return True
            if keyval in (Gdk.KEY_n, Gdk.KEY_N):
                _do_cancel()
                return True
            return False

        key_ctrl.connect("key-pressed", _on_key)
        dlg.add_controller(key_ctrl)

    dlg.present()
    focus_btn = btns[1] if default_cancel else btns[0]
    focus_btn.grab_focus()
    return dlg


def show_aero7_info_dialog(
    parent: Gtk.Window | None,
    title: str,
    message: str,
    *,
    heading: str | None = None,
    icon_name: str = "dialog-information",
    title_icon: str | None = None,
    ok_label: str = "OK",
    width: int = 400,
) -> Aero7DialogWindow:
    """Present an authentic Windows 7 Aero Glass informational / error dialog."""
    dlg = Aero7DialogWindow(
        parent,
        title=title,
        icon_name=title_icon or icon_name,
        width=width,
        modal=True,
        resizable=False,
        white_client=True,
    )

    body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
    body.add_css_class("aero7-dialog-body")
    body.set_vexpand(True)

    icon = make_color_icon(icon_name, 36, "aero7-app-icon")
    icon.set_valign(Gtk.Align.START)
    body.append(icon)

    text_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    text_col.set_hexpand(True)
    text_col.set_valign(Gtk.Align.CENTER)

    if heading:
        hdr_lbl = Gtk.Label(label=heading, xalign=0.0)
        hdr_lbl.add_css_class("aero7-dialog-heading")
        hdr_lbl.set_wrap(True)
        hdr_lbl.set_max_width_chars(42)
        text_col.append(hdr_lbl)

    lbl = Gtk.Label(label=message, xalign=0.0)
    lbl.add_css_class("aero7-dialog-sub" if heading else "aero7-dialog-message")
    lbl.set_wrap(True)
    lbl.set_max_width_chars(44)
    text_col.append(lbl)

    body.append(text_col)
    dlg.client_box.append(body)

    btns = dlg.add_footer_buttons([(ok_label, dlg.close, True)])
    dlg.present()
    btns[0].grab_focus()
    return dlg


def show_aero7_prompt_dialog(
    parent: Gtk.Window | None,
    title: str,
    default_text: str,
    on_ok: Callable[[str], Any],
    *,
    prompt_label: str | None = None,
    icon_name: str = "document-edit",
    ok_label: str = "OK",
    cancel_label: str = "Cancel",
    select_stem: bool = True,
    width: int = 396,
) -> Aero7DialogWindow:
    """Present an authentic Windows 7 Aero Glass text-input prompt dialog."""
    dlg = Aero7DialogWindow(
        parent,
        title=title,
        icon_name=icon_name,
        width=width,
        modal=True,
        resizable=False,
        white_client=True,
    )

    body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    body.add_css_class("aero7-dialog-body")
    body.set_vexpand(True)

    if prompt_label:
        plbl = Gtk.Label(label=prompt_label, xalign=0.0)
        plbl.add_css_class("aero7-dialog-message")
        plbl.set_wrap(True)
        body.append(plbl)

    entry = Gtk.Entry()
    entry.add_css_class("aero7-dialog-entry")
    entry.set_text(default_text)
    if select_stem and "." in default_text and not default_text.startswith("."):
        entry.select_region(0, len(Path(default_text).stem))
    else:
        entry.select_region(0, -1)
    body.append(entry)
    dlg.client_box.append(body)

    submitted = [False]

    def _submit(*_args: Any) -> None:
        if submitted[0]:
            return
        val = entry.get_text().strip()
        if not val:
            entry.grab_focus()
            return
        submitted[0] = True
        dlg.close()
        on_ok(val)

    entry.connect("activate", _submit)
    dlg.add_footer_buttons(
        [
            (ok_label, _submit, True),
            (cancel_label, dlg.close, False),
        ]
    )
    dlg.present()
    entry.grab_focus()
    return dlg

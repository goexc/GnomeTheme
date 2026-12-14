"""5-Slide Interactive Light-Cyan QuickStart Guide (QuickStartWindow) matching FEATURE_SPEC §5.3."""

from __future__ import annotations

import math
from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, Gtk

from . import asset_path
from .config_store import ConfigStore
from .dialogs import _angle_to_dir
from .i18n import subscribe as subscribe_i18n
from .i18n import t

_SLIDES: tuple[tuple[str, str, str], ...] = (
    ("slide-1.svg", "quickstart.s1_title", "quickstart.s1_body"),
    ("slide-2.svg", "quickstart.s2_title", "quickstart.s2_body"),
    ("slide-3.svg", "quickstart.s3_title", "quickstart.s3_body"),
    ("slide-4.svg", "quickstart.s4_title", "quickstart.s4_body"),
    ("slide-5.svg", "quickstart.s5_title", "quickstart.s5_body"),
)


class QuickStartWindow(Gtk.ApplicationWindow):
    """Light-cyan 5-page onboarding guide supporting button, keyboard, and live gesture navigation."""

    def __init__(
        self,
        app: Gtk.Application | None,
        store: ConfigStore,
        on_open_settings: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(application=app)
        self.add_css_class("wg-quickstart-window")
        self.set_resizable(False)
        self.set_default_size(640, 468)

        self._store = store
        self._on_open_settings = on_open_settings
        self._index = 0
        self._drag_origin = (0.0, 0.0)
        self._drag_ref = (0.0, 0.0)
        self._drag_dirs: list[int] = []

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        root.set_margin_top(14)
        root.set_margin_bottom(14)
        root.set_margin_start(18)
        root.set_margin_end(18)

        # Slide Stack (5 slides)
        self._stack = Gtk.Stack()
        self._stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        self._stack.set_transition_duration(200)
        self._stack.set_vexpand(True)

        self._slide_titles: list[Gtk.Label] = []
        self._slide_bodies: list[Gtk.Label] = []
        for idx, (svg_name, _tk, _bk) in enumerate(_SLIDES):
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            card.add_css_class("wg-qs-card")

            svg_file = asset_path("quickstart", svg_name)
            pic = Gtk.Picture()
            pic.set_can_shrink(True)
            pic.set_content_fit(Gtk.ContentFit.CONTAIN)
            pic.set_size_request(440, 210)
            pic.set_halign(Gtk.Align.CENTER)
            if svg_file.is_file():
                pic.set_file(Gio.File.new_for_path(str(svg_file)))
            card.append(pic)

            lbl_title = Gtk.Label(xalign=0.5, wrap=True)
            lbl_title.add_css_class("wg-qs-title")
            lbl_body = Gtk.Label(xalign=0.0, wrap=True)
            lbl_body.add_css_class("wg-qs-body")
            lbl_body.set_vexpand(True)
            card.append(lbl_title)
            card.append(lbl_body)

            self._slide_titles.append(lbl_title)
            self._slide_bodies.append(lbl_body)
            self._stack.add_named(card, f"slide-{idx}")

        root.append(self._stack)

        # Interactive Gesture Hint Footer
        self._tip_lbl = Gtk.Label(xalign=0.5, wrap=True)
        self._tip_lbl.add_css_class("wg-muted")
        root.append(self._tip_lbl)

        # Bottom Navigation Row: Prev | Dots | Open Settings + Next/Finish
        nav = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._btn_prev = Gtk.Button()
        self._btn_prev.add_css_class("wg-btn")
        self._btn_prev.connect("clicked", lambda _b: self.prev_slide())
        nav.append(self._btn_prev)

        dots_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        dots_box.set_hexpand(True)
        dots_box.set_halign(Gtk.Align.CENTER)
        dots_box.set_valign(Gtk.Align.CENTER)
        self._dots: list[Gtk.Button] = []
        for idx in range(len(_SLIDES)):
            dot = Gtk.Button()
            dot.add_css_class("wg-qs-dot")
            dot.connect("clicked", lambda _b, i=idx: self.go_to_slide(i))
            dots_box.append(dot)
            self._dots.append(dot)
        nav.append(dots_box)

        self._btn_settings = Gtk.Button()
        self._btn_settings.add_css_class("wg-btn")
        self._btn_settings.connect("clicked", self._on_settings_clicked)
        nav.append(self._btn_settings)

        self._btn_next = Gtk.Button()
        self._btn_next.add_css_class("wg-btn-primary")
        self._btn_next.connect("clicked", self._on_next_or_finish)
        nav.append(self._btn_next)
        root.append(nav)

        self.set_child(root)

        # Keyboard & real WGestures hotkey compatibility:
        # Left / Alt+Left -> Prev (matches ◑ ← Back), Right / Alt+Right -> Next (matches ◑ → Forward),
        # Ctrl+W / Esc -> Close (matches ◑ ↓ → Close Tab/Window)
        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key_ctrl)

        # Local built-in right-drag gesture support even when daemon is offline
        rdrag = Gtk.GestureDrag()
        rdrag.set_button(3)
        rdrag.connect("drag-begin", self._on_drag_begin)
        rdrag.connect("drag-update", self._on_drag_update)
        rdrag.connect("drag-end", self._on_drag_end)
        self.add_controller(rdrag)

        self._unsub_i18n: Callable[[], None] | None = subscribe_i18n(lambda _l: self.retranslate())
        self.connect("close-request", self._on_close_request)
        self.connect("destroy", self._on_destroy)

        self.retranslate()
        self.go_to_slide(0)

    def go_to_slide(self, idx: int) -> None:
        self._index = max(0, min(len(_SLIDES) - 1, idx))
        self._stack.set_visible_child_name(f"slide-{self._index}")
        for i, dot in enumerate(self._dots):
            if i == self._index:
                dot.add_css_class("active")
            else:
                dot.remove_css_class("active")
        self._btn_prev.set_sensitive(self._index > 0)
        is_last = self._index == len(_SLIDES) - 1
        self._btn_settings.set_visible(is_last and self._on_open_settings is not None)
        self._btn_next.set_label(t("quickstart.finish") if is_last else t("quickstart.next"))

    def prev_slide(self) -> None:
        if self._index > 0:
            self.go_to_slide(self._index - 1)

    def next_slide(self) -> None:
        if self._index < len(_SLIDES) - 1:
            self.go_to_slide(self._index + 1)

    def _on_next_or_finish(self, _btn: Gtk.Button) -> None:
        if self._index < len(_SLIDES) - 1:
            self.next_slide()
        else:
            self.close()

    def _on_settings_clicked(self, _btn: Gtk.Button) -> None:
        if self._on_open_settings:
            self._on_open_settings()
        self.close()

    def _on_key_pressed(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        if keyval == Gdk.KEY_Escape or (ctrl and keyval in (Gdk.KEY_w, Gdk.KEY_W)):
            self.close()
            return True
        if keyval in (Gdk.KEY_Left, Gdk.KEY_Page_Up):
            self.prev_slide()
            return True
        if keyval in (Gdk.KEY_Right, Gdk.KEY_Page_Down, Gdk.KEY_Return):
            if self._index < len(_SLIDES) - 1:
                self.next_slide()
            elif keyval == Gdk.KEY_Return:
                self.close()
            return True
        return False

    # Built-in right-button stroke recognition (← prev, → next, ↓→ close)
    def _on_drag_begin(self, _g: Gtk.GestureDrag, x: float, y: float) -> None:
        self._drag_origin = (x, y)
        self._drag_ref = (x, y)
        self._drag_dirs = []

    def _on_drag_update(self, _g: Gtk.GestureDrag, ox: float, oy: float) -> None:
        cx, cy = self._drag_origin[0] + ox, self._drag_origin[1] + oy
        dx, dy = cx - self._drag_ref[0], cy - self._drag_ref[1]
        if math.hypot(dx, dy) >= 24.0:
            d = _angle_to_dir(dx, dy, enable_8_dir=False)
            if not self._drag_dirs or self._drag_dirs[-1] != d:
                self._drag_dirs.append(d)
            self._drag_ref = (cx, cy)

    def _on_drag_end(self, _g: Gtk.GestureDrag, _ox: float, _oy: float) -> None:
        if self._drag_dirs == [6]:  # Left (←)
            self.prev_slide()
        elif self._drag_dirs == [2]:  # Right (→)
            self.next_slide()
        elif self._drag_dirs == [4, 2]:  # Down-Right (↓ →)
            self.close()
        self._drag_dirs = []

    def _on_close_request(self, _win: Gtk.Window) -> bool:
        if self._store.config.get("first_run", False):
            self._store.config["first_run"] = False
            try:
                self._store.save_config(notify=True)
            except Exception:
                pass
        return False

    def retranslate(self) -> None:
        self.set_title(t("quickstart.title"))
        for idx, (_svg, title_k, body_k) in enumerate(_SLIDES):
            self._slide_titles[idx].set_text(t(title_k))
            self._slide_bodies[idx].set_text(t(body_k))
        self._tip_lbl.set_text(t("quickstart.gesture_tip"))
        self._btn_prev.set_label(t("quickstart.prev"))
        self._btn_settings.set_label(t("quickstart.open_settings"))
        is_last = self._index == len(_SLIDES) - 1
        self._btn_next.set_label(t("quickstart.finish") if is_last else t("quickstart.next"))

    def _on_destroy(self, _w: Gtk.Widget) -> None:
        if self._unsub_i18n:
            self._unsub_i18n()
            self._unsub_i18n = None

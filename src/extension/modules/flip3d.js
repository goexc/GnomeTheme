// Aero7 Glass - Classic Flip 3D Cascading Window Switcher (Super+Tab / Quick Launch button)
// Uses Clutter 3D Y-axis perspective rotation + Clutter.Clone live window actors

import Clutter from 'gi://Clutter';
import Meta from 'gi://Meta';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import { getThemeLang, t } from './i18n.js';

export class AeroFlip3D {
    constructor(settings) {
        this._settings = settings;
        this._isOpen = false;
        this._overlay = null;
        this._grab = null;
        this._cards = [];
        this._windows = [];
        this._activeIndex = 0;
        this._titleLabel = null;
        this._keybindingAdded = false;
    }

    _t(key, vars = null) {
        return t(getThemeLang(this._settings), key, vars);
    }

    enable() {
        this._syncKeybinding();
    }

    updateSettings() {
        this._syncKeybinding();
    }

    _syncKeybinding() {
        const want = this._settings.get_boolean('enable-flip3d');
        if (want && !this._keybindingAdded) {
            try {
                Main.wm.addKeybinding(
                    'flip3d-shortcut',
                    this._settings,
                    Meta.KeyBindingFlags.NONE,
                    Shell.ActionMode.NORMAL,
                    () => this.toggle()
                );
                this._keybindingAdded = true;
            } catch (e) {
                logError(e, '[Aero7-Glass] Could not register Flip 3D keybinding');
            }
        } else if (!want && this._keybindingAdded) {
            try {
                Main.wm.removeKeybinding('flip3d-shortcut');
            } catch (_e) {
                // Ignore
            }
            this._keybindingAdded = false;
        }
    }

    toggle() {
        if (this._isOpen)
            this.close(false);
        else
            this.open();
    }

    open() {
        if (this._isOpen)
            return;

        const ws = global.workspace_manager.get_active_workspace();
        const wins = global.display.get_tab_list(Meta.TabList.NORMAL, ws).filter(w =>
            !w.skip_taskbar && !w.is_below?.() &&
            (w.get_window_type() === Meta.WindowType.NORMAL ||
            w.get_window_type() === Meta.WindowType.DIALOG)
        );

        if (wins.length === 0)
            return;

        this._isOpen = true;
        this._windows = wins;
        this._activeIndex = wins.length > 1 ? 1 : 0;

        const monitor = Main.layoutManager.primaryMonitor;
        if (!monitor) {
            this._isOpen = false;
            return;
        }

        this._overlay = new St.Widget({
            style_class: 'aero7-flip3d-overlay',
            x: monitor.x,
            y: monitor.y,
            width: monitor.width,
            height: monitor.height,
            reactive: true,
            can_focus: true,
        });

        this._overlay.connect('button-press-event', () => {
            this.close(false);
            return Clutter.EVENT_STOP;
        });

        this._overlay.connect('scroll-event', (_actor, event) => {
            const dir = event.get_scroll_direction();
            if (dir === Clutter.ScrollDirection.DOWN || dir === Clutter.ScrollDirection.RIGHT) {
                this._cycle(1);
                return Clutter.EVENT_STOP;
            }
            if (dir === Clutter.ScrollDirection.UP || dir === Clutter.ScrollDirection.LEFT) {
                this._cycle(-1);
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });

        this._overlay.connect('key-press-event', (_actor, event) => {
            const sym = event.get_key_symbol();
            const state = event.get_state();
            if (sym === Clutter.KEY_Escape) {
                this.close(false);
                return Clutter.EVENT_STOP;
            }
            if (sym === Clutter.KEY_Return || sym === Clutter.KEY_KP_Enter || sym === Clutter.KEY_space) {
                this.close(true);
                return Clutter.EVENT_STOP;
            }
            if (sym === Clutter.KEY_Tab || sym === Clutter.KEY_Right || sym === Clutter.KEY_Down) {
                const shift = Boolean(state & Clutter.ModifierType.SHIFT_MASK);
                this._cycle(shift ? -1 : 1);
                return Clutter.EVENT_STOP;
            }
            if (sym === Clutter.KEY_ISO_Left_Tab || sym === Clutter.KEY_Left || sym === Clutter.KEY_Up) {
                this._cycle(-1);
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_STOP;
        });

        // Build 3D tilted live Clutter.Clone cards
        this._cards = [];
        const tracker = Shell.WindowTracker.get_default();
        const maxCardW = Math.round(monitor.width * 0.44);
        const maxCardH = Math.round(monitor.height * 0.48);

        for (let i = 0; i < wins.length; i++) {
            const win = wins[i];
            const app = tracker.get_window_app(win);
            const winActor = win.get_compositor_private();

            const card = new St.BoxLayout({
                style_class: 'aero7-flip3d-card',
                orientation: Clutter.Orientation.VERTICAL,
                reactive: true,
                pivot_point: new Clutter.Point({ x: 0.0, y: 0.5 }),
            });

            // Glossy header strip above each 3D window pane
            const hdr = new St.BoxLayout({
                style_class: 'aero7-flip3d-card-header',
                orientation: Clutter.Orientation.HORIZONTAL,
            });
            if (app) {
                const ic = app.create_icon_texture(18);
                ic.style = 'margin-right: 8px;';
                hdr.add_child(ic);
            }
            const lbl = new St.Label({
                style_class: 'aero7-flip3d-card-title',
                text: win.get_title() || app?.get_name() || this._t('flip3d.windowFallback'),
                y_align: Clutter.ActorAlign.CENTER,
                x_expand: true,
            });
            lbl.clutter_text.ellipsize = Pango.EllipsizeMode.END;
            hdr.add_child(lbl);
            card.add_child(hdr);

            // Live window clone
            const previewBin = new St.Bin({
                style_class: 'aero7-flip3d-preview',
                x_align: Clutter.ActorAlign.CENTER,
                y_align: Clutter.ActorAlign.CENTER,
            });
            if (winActor) {
                const [aw, ah] = winActor.get_size();
                const scale = Math.min(maxCardW / Math.max(1, aw), maxCardH / Math.max(1, ah), 1.0);
                previewBin.set_child(new Clutter.Clone({
                    source: winActor,
                    width: Math.max(220, Math.round(aw * scale)),
                    height: Math.max(140, Math.round(ah * scale)),
                }));
            } else {
                previewBin.set_child(new St.Widget({ width: 380, height: 240 }));
            }
            card.add_child(previewBin);

            const idx = i;
            card.connect('button-press-event', () => {
                this._activeIndex = idx;
                this.close(true);
                return Clutter.EVENT_STOP;
            });

            this._cards.push({ card, win });
            this._overlay.add_child(card);
        }

        // Bottom Aero glass title pill + hint
        const captionPill = new St.BoxLayout({
            style_class: 'aero7-flip3d-caption-pill',
            orientation: Clutter.Orientation.VERTICAL,
            x_align: Clutter.ActorAlign.CENTER,
        });
        this._titleLabel = new St.Label({
            style_class: 'aero7-flip3d-active-title',
            x_align: Clutter.ActorAlign.CENTER,
        });
        const hintLabel = new St.Label({
            style_class: 'aero7-flip3d-hint',
            text: this._t('flip3d.hint'),
            x_align: Clutter.ActorAlign.CENTER,
        });
        captionPill.add_child(this._titleLabel);
        captionPill.add_child(hintLabel);

        const pillW = Math.min(620, monitor.width - 80);
        captionPill.set_size(pillW, 56);
        captionPill.set_position(Math.round((monitor.width - pillW) / 2), monitor.height - 116);
        this._overlay.add_child(captionPill);

        Main.uiGroup.add_child(this._overlay);
        this._overlay.opacity = 0;
        this._overlay.ease({
            opacity: 255,
            duration: 180,
            mode: Clutter.AnimationMode.EASE_OUT_QUAD,
        });

        try {
            this._grab = Main.pushModal(this._overlay, { actionMode: Shell.ActionMode.SYSTEM_MODAL });
            this._overlay.grab_key_focus();
        } catch (_e) {
            this._grab = null;
        }

        this._layoutCascade(false);
    }

    _cycle(delta) {
        if (this._cards.length <= 1)
            return;
        this._activeIndex = (this._activeIndex + delta + this._cards.length) % this._cards.length;
        this._layoutCascade(true);
    }

    _layoutCascade(animate) {
        const monitor = Main.layoutManager.primaryMonitor;
        if (!monitor || this._cards.length === 0)
            return;

        const n = this._cards.length;
        const maxVisible = Math.min(n, 7);
        const startX = Math.round(monitor.width * 0.14);
        const startY = Math.round(monitor.height * 0.12);
        const spanX = Math.round(monitor.width * 0.34);
        const spanY = Math.round(monitor.height * 0.17);

        // Order from back-most to front-most (activeIndex is closest to viewer)
        const order = [];
        for (let k = maxVisible - 1; k >= 0; k--) {
            const idx = (this._activeIndex + k) % n;
            order.push({ idx, depth: k });
        }

        // Hide extra cards beyond 7
        const visibleSet = new Set(order.map(o => o.idx));
        for (let i = 0; i < n; i++) {
            if (!visibleSet.has(i))
                this._cards[i].card.hide();
        }

        for (const { idx, depth } of order) {
            const { card } = this._cards[idx];
            card.show();
            this._overlay.set_child_above_sibling(card, null);

            const t = maxVisible > 1 ? (1.0 - depth / (maxVisible - 1)) : 1.0; // 0 = rear, 1 = front
            const targetX = Math.round(startX + t * spanX);
            const targetY = Math.round(startY + t * spanY);
            const targetScale = 0.62 + t * 0.34;
            const targetOpacity = Math.round(115 + t * 140);
            const targetRotY = -30 + t * 6; // iconic diagonal 3D glass angle

            if (animate) {
                card.ease({
                    x: targetX,
                    y: targetY,
                    scale_x: targetScale,
                    scale_y: targetScale,
                    opacity: targetOpacity,
                    rotation_angle_y: targetRotY,
                    duration: 210,
                    mode: Clutter.AnimationMode.EASE_OUT_CUBIC,
                });
            } else {
                card.set_position(targetX, targetY);
                card.scale_x = targetScale;
                card.scale_y = targetScale;
                card.opacity = targetOpacity;
                card.rotation_angle_y = targetRotY;
            }
        }

        const activeWin = this._windows[this._activeIndex];
        if (this._titleLabel && activeWin)
            this._titleLabel.text = activeWin.get_title() || this._t('flip3d.windowFallback');
    }

    close(activateSelected) {
        if (!this._isOpen)
            return;
        this._isOpen = false;

        const targetWin = activateSelected ? this._windows[this._activeIndex] : null;

        if (this._grab) {
            try {
                Main.popModal(this._grab);
            } catch (_e) {
                // Already popped
            }
            this._grab = null;
        }

        if (this._overlay) {
            const ov = this._overlay;
            this._overlay = null;
            ov.ease({
                opacity: 0,
                duration: 140,
                mode: Clutter.AnimationMode.EASE_OUT_QUAD,
                onComplete: () => ov.destroy(),
            });
        }

        this._cards = [];
        this._windows = [];
        this._titleLabel = null;

        if (targetWin)
            Main.activateWindow(targetWin);
    }

    destroy() {
        this.close(false);
        if (this._keybindingAdded) {
            try {
                Main.wm.removeKeybinding('flip3d-shortcut');
            } catch (_e) {
                // Ignore
            }
            this._keybindingAdded = false;
        }
    }
}

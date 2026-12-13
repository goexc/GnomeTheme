// Aero7 Glass - Aero Peek live Clutter.Clone window thumbnails + desktop glass wireframes

import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Pango from 'gi://Pango';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {
    getMonitorByIndex,
    getMonitorForActor,
    getMonitorMetrics,
    getMonitorWorkArea,
} from './displayMetrics.js';
import { createGlassBackdrop } from './glassShader.js';

export class AeroPeekManager {
    constructor(settings) {
        this._settings = settings;
        this._popup = null;
        this._glassBackdrop = null;
        this._hideTimeoutId = 0;
        this._peekTimeoutId = 0;
        this._isPeeking = false;
        this._peekTargetWindow = null;
        this._wireframeLayer = null;
        this._hiddenActors = new Map();
        this._hoveringPopup = false;
        this._hoveringTrigger = false;
        this._currentApp = null;
        this._currentMonitor = null;
        this._currentMonitorIndex = -1;
    }

    updateSettings() {
        if (this._glassBackdrop) {
            this._glassBackdrop.updateGlass({
                tintHex: this._settings.get_string('glass-tint-color'),
                opacity: Math.min(0.82, this._settings.get_double('glass-opacity') + 0.08),
                blurRadius: this._settings.get_int('blur-radius'),
                streakIntensity: this._settings.get_double('streak-intensity'),
            });
        }
    }

    /**
     * Show live Aero thumbnail strip for windows belonging to `app` above `anchorActor`.
     * Supports multi-monitor positioning and per-monitor window filtering via `options`.
     */
    showForApp(app, anchorActor, options = {}) {
        if (!this._settings.get_boolean('enable-aero-peek'))
            return;

        const filterMonIdx = Number.isInteger(options.monitorIndex) ? options.monitorIndex : null;
        let windows;
        if (Array.isArray(options.windows)) {
            windows = options.windows.filter(w =>
                w && (w.get_window_type() === Meta.WindowType.NORMAL ||
                      w.get_window_type() === Meta.WindowType.DIALOG)
            );
        } else {
            windows = app.get_windows().filter(w =>
                w.get_window_type() === Meta.WindowType.NORMAL ||
                w.get_window_type() === Meta.WindowType.DIALOG
            );
            if (filterMonIdx !== null)
                windows = windows.filter(w => w.get_monitor?.() === filterMonIdx);
        }

        if (windows.length === 0) {
            this.hideThumbnailsImmediate();
            return;
        }

        const monitor = filterMonIdx !== null
            ? getMonitorByIndex(filterMonIdx)
            : getMonitorForActor(anchorActor);
        const monIdx = monitor ? monitor.index : -1;

        this._cancelHideTimer();
        this._hoveringTrigger = true;

        if (this._currentApp === app && this._currentMonitorIndex === monIdx && this._popup) {
            this._repositionPopup(anchorActor, monitor);
            return;
        }

        this._destroyPopupOnly();
        this._currentApp = app;
        this._currentMonitor = monitor;
        this._currentMonitorIndex = monIdx;

        const peekMetrics = getMonitorMetrics(monitor, this._settings).aeroPeek;

        const outer = new St.Widget({
            style_class: 'aero7-peek-popup-outer',
            layout_manager: new Clutter.BinLayout(),
            reactive: true,
        });

        this._glassBackdrop = createGlassBackdrop({
            styleClass: 'aero7-peek-backdrop',
            blurRadius: this._settings.get_int('blur-radius'),
            brightness: 0.92,
            tintHex: this._settings.get_string('glass-tint-color'),
            opacity: Math.min(0.78, this._settings.get_double('glass-opacity') + 0.08),
            streakIntensity: this._settings.get_double('streak-intensity'),
            glossSplit: 0.42,
            rimStrength: 0.80,
            radius: 7.0,
        });
        outer.add_child(this._glassBackdrop.actor);

        const row = new St.BoxLayout({
            style_class: 'aero7-peek-row',
            orientation: Clutter.Orientation.HORIZONTAL,
        });

        for (const win of windows.slice(0, 6)) {
            row.add_child(this._buildThumbnailCard(app, win, peekMetrics));
        }

        outer.add_child(row);

        outer.connect('enter-event', () => {
            this._hoveringPopup = true;
            this._cancelHideTimer();
            return Clutter.EVENT_PROPAGATE;
        });

        outer.connect('leave-event', () => {
            this._hoveringPopup = false;
            this.endAeroPeek();
            this._scheduleHide();
            return Clutter.EVENT_PROPAGATE;
        });

        this._popup = outer;
        Main.uiGroup.add_child(this._popup);
        this._repositionPopup(anchorActor, monitor);

        this._popup.opacity = 0;
        this._popup.ease({
            opacity: 255,
            duration: 140,
            mode: Clutter.AnimationMode.EASE_OUT_QUAD,
        });
    }

    notifyTriggerLeave() {
        this._hoveringTrigger = false;
        this._scheduleHide();
    }

    _buildThumbnailCard(app, win, peekMetrics) {
        const thumbMaxW = peekMetrics?.thumbWidth || 216;
        const thumbMaxH = peekMetrics?.thumbHeight || 128;
        const headerIconPx = peekMetrics?.headerIconSize || 16;
        const fallbackIconPx = peekMetrics?.fallbackIconSize || 48;

        const card = new St.BoxLayout({
            style_class: 'aero7-peek-card',
            orientation: Clutter.Orientation.VERTICAL,
            reactive: true,
            track_hover: true,
        });

        // Header: icon + title + glowing close button
        const header = new St.BoxLayout({
            style_class: 'aero7-peek-card-header',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
            style: `max-width: ${thumbMaxW}px;`,
        });

        const icon = app.create_icon_texture(headerIconPx);
        icon.add_style_class_name('aero7-peek-card-icon');
        header.add_child(icon);

        const title = new St.Label({
            style_class: 'aero7-peek-card-title',
            text: win.get_title() || app.get_name(),
            x_expand: true,
            y_align: Clutter.ActorAlign.CENTER,
        });
        title.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        header.add_child(title);

        const closeBtn = new St.Button({
            style_class: 'aero7-peek-close-btn',
            label: '×',
            y_align: Clutter.ActorAlign.CENTER,
        });
        closeBtn.connect('clicked', () => {
            win.delete(global.get_current_time());
            this.hideThumbnailsImmediate();
        });
        header.add_child(closeBtn);

        card.add_child(header);

        // Live Clutter.Clone window preview
        const previewFrame = new St.Bin({
            style_class: 'aero7-peek-preview-frame',
            width: thumbMaxW,
            height: thumbMaxH,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
        });

        const winActor = win.get_compositor_private();
        if (winActor && !winActor.is_finalized?.()) {
            const [aw, ah] = winActor.get_size();
            if (aw > 0 && ah > 0) {
                const scale = Math.min(
                    thumbMaxW / Math.max(1, aw),
                    thumbMaxH / Math.max(1, ah),
                    1.0
                );
                const clone = new Clutter.Clone({
                    source: winActor,
                    width: Math.max(32, Math.round(aw * scale)),
                    height: Math.max(24, Math.round(ah * scale)),
                });
                previewFrame.set_child(clone);
            } else {
                previewFrame.set_child(app.create_icon_texture(fallbackIconPx));
            }
        } else {
            previewFrame.set_child(app.create_icon_texture(fallbackIconPx));
        }
        card.add_child(previewFrame);

        card.connect('enter-event', () => {
            this._scheduleAeroPeek(win);
            return Clutter.EVENT_PROPAGATE;
        });

        card.connect('leave-event', () => {
            this._cancelPeekTimer();
            return Clutter.EVENT_PROPAGATE;
        });

        card.connect('button-press-event', (_actor, event) => {
            if (event.get_button() === 1) {
                this.hideThumbnailsImmediate();
                Main.activateWindow(win);
                return Clutter.EVENT_STOP;
            }
            if (event.get_button() === 2) {
                win.delete(global.get_current_time());
                this.hideThumbnailsImmediate();
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });

        return card;
    }

    _repositionPopup(anchorActor, targetMonitor = null) {
        if (!this._popup || !anchorActor)
            return;
        const monitor = targetMonitor || this._currentMonitor || getMonitorForActor(anchorActor);
        if (!monitor)
            return;

        const workArea = getMonitorWorkArea(monitor, this._settings);
        const [ax, ay] = anchorActor.get_transformed_position();
        const [aw] = anchorActor.get_transformed_size();
        const [, natW] = this._popup.get_preferred_width(-1);
        const [, natH] = this._popup.get_preferred_height(-1);

        const margin = 8;
        let x = Math.round(ax + aw / 2 - natW / 2);
        const minX = workArea.x + margin;
        const maxX = Math.max(minX, workArea.x + workArea.width - natW - margin);
        x = Math.max(minX, Math.min(x, maxX));

        const preferredY = Math.round(ay - natH - 6);
        const maxY = workArea.y + workArea.height - natH - 6;
        const y = Math.max(workArea.y + margin, Math.min(preferredY, maxY));

        this._popup.set_position(x, y);
    }

    /**
     * Trigger Aero Peek: either highlight one target window (targetWindow != null)
     * or peek straight to desktop (targetWindow == null, Show Desktop hover / Alt+Tab Desktop).
     */
    startAeroPeek(targetWindow = null, options = {}) {
        if (!this._settings.get_boolean('enable-aero-peek'))
            return;

        if (this._isPeeking && this._peekTargetWindow === targetWindow)
            return;

        this.endAeroPeek();
        this._isPeeking = true;
        this._peekTargetWindow = targetWindow;

        this._wireframeLayer = new St.Widget({
            style_class: 'aero7-peek-wireframe-layer',
            reactive: false,
        });
        const belowSibling = options.belowActor || this._popup || Main.layoutManager.panelBox;
        if (belowSibling && belowSibling.get_parent() === Main.uiGroup)
            Main.uiGroup.insert_child_below(this._wireframeLayer, belowSibling);
        else
            Main.uiGroup.add_child(this._wireframeLayer);

        const activeWs = global.workspace_manager.get_active_workspace();
        const actors = global.get_window_actors();

        for (const actor of actors) {
            const win = actor.meta_window;
            if (!win || win.minimized || win.skip_taskbar || win.is_below?.())
                continue;
            const type = win.get_window_type();
            if (type !== Meta.WindowType.NORMAL && type !== Meta.WindowType.DIALOG)
                continue;
            if (!win.located_on_workspace(activeWs))
                continue;
            if (targetWindow && win === targetWindow)
                continue;

            const prevOpacity = actor.opacity;
            this._hiddenActors.set(actor, prevOpacity);
            actor.ease({
                opacity: 0,
                duration: 180,
                mode: Clutter.AnimationMode.EASE_OUT_QUAD,
            });

            // Draw translucent Aero glass wireframe matching window geometry clamped to its monitor
            const rect = win.get_frame_rect();
            if (rect.width <= 0 || rect.height <= 0)
                continue;
            const winMon = getMonitorByIndex(win.get_monitor?.());
            let wx = rect.x;
            let wy = rect.y;
            let ww = rect.width;
            let wh = rect.height;
            if (winMon) {
                const wa = getMonitorWorkArea(winMon, this._settings);
                const rx1 = Math.max(winMon.x, wx);
                const ry1 = Math.max(winMon.y, wy);
                const rx2 = Math.min(winMon.x + winMon.width, wx + ww);
                const ry2 = Math.min(wa.y + wa.height, wy + wh);
                if (rx2 - rx1 >= 24 && ry2 - ry1 >= 24) {
                    wx = rx1;
                    wy = ry1;
                    ww = rx2 - rx1;
                    wh = ry2 - ry1;
                }
            }
            const wire = new St.Widget({
                style_class: 'aero7-peek-wireframe',
                x: wx,
                y: wy,
                width: ww,
                height: wh,
                opacity: 0,
                reactive: false,
            });
            this._wireframeLayer.add_child(wire);
            wire.ease({
                opacity: 255,
                duration: 180,
                mode: Clutter.AnimationMode.EASE_OUT_QUAD,
            });
        }
    }

    endAeroPeek() {
        this._cancelPeekTimer();
        if (!this._isPeeking)
            return;

        this._isPeeking = false;
        this._peekTargetWindow = null;

        for (const [actor, prevOpacity] of this._hiddenActors.entries()) {
            try {
                if (actor && !actor.is_finalized?.()) {
                    actor.remove_all_transitions();
                    actor.ease({
                        opacity: prevOpacity,
                        duration: 150,
                        mode: Clutter.AnimationMode.EASE_OUT_QUAD,
                    });
                }
            } catch (_e) {
                // Actor already destroyed while peeking
            }
        }
        this._hiddenActors.clear();

        if (this._wireframeLayer) {
            this._wireframeLayer.destroy();
            this._wireframeLayer = null;
        }
    }

    _scheduleAeroPeek(win) {
        this._cancelPeekTimer();
        this._peekTimeoutId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 260, () => {
            this._peekTimeoutId = 0;
            this.startAeroPeek(win);
            return GLib.SOURCE_REMOVE;
        });
    }

    _cancelPeekTimer() {
        if (this._peekTimeoutId) {
            GLib.Source.remove(this._peekTimeoutId);
            this._peekTimeoutId = 0;
        }
    }

    _scheduleHide() {
        this._cancelHideTimer();
        this._hideTimeoutId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 220, () => {
            this._hideTimeoutId = 0;
            if (!this._hoveringPopup && !this._hoveringTrigger)
                this.hideThumbnailsImmediate();
            return GLib.SOURCE_REMOVE;
        });
    }

    _cancelHideTimer() {
        if (this._hideTimeoutId) {
            GLib.Source.remove(this._hideTimeoutId);
            this._hideTimeoutId = 0;
        }
    }

    _destroyPopupOnly() {
        if (this._popup) {
            this._popup.destroy();
            this._popup = null;
            this._glassBackdrop = null;
        }
        this._currentApp = null;
        this._currentMonitor = null;
        this._currentMonitorIndex = -1;
    }

    hideThumbnailsImmediate() {
        this._cancelHideTimer();
        this.endAeroPeek();
        this._hoveringPopup = false;
        this._hoveringTrigger = false;
        this._destroyPopupOnly();
    }

    destroy() {
        this.hideThumbnailsImmediate();
    }
}

// Aero7 Glass - Aero Peek live Clutter.Clone window thumbnails + desktop glass wireframes

import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Pango from 'gi://Pango';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {
    clampRectToMonitor,
    fitAspectSize,
    getMonitorAtPoint,
    getMonitorByIndex,
    getMonitorForActor,
    getMonitorMetrics,
    getMonitorWorkArea,
    getWorkAreaInsets,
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
        this._currentMetricsSignature = null;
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
        const metrics = getMonitorMetrics(monitor, this._settings);
        const workArea = getMonitorWorkArea(monitor, this._settings);

        this._cancelHideTimer();
        this._hoveringTrigger = true;

        if (this._currentApp === app &&
            this._currentMonitorIndex === monIdx &&
            this._currentMetricsSignature === metrics.signature &&
            this._popup) {
            this._repositionPopup(anchorActor, monitor);
            return;
        }

        this._destroyPopupOnly();
        this._currentApp = app;
        this._currentMonitor = monitor;
        this._currentMonitorIndex = monIdx;
        this._currentMetricsSignature = metrics.signature;

        const visibleWindows = windows.slice(0, 6);
        const stageScale = metrics.stageScale || 1;
        const basePeek = metrics.aeroPeek;
        const margin = Math.round(8 * stageScale);
        const popupPadW = Math.round(28 * stageScale);
        const cardOverheadW = Math.round(24 * stageScale);
        const maxStripW = Math.max(
            Math.round(180 * stageScale),
            Math.min(basePeek.maxPopupWidth || workArea.width, workArea.width - margin * 2)
        );
        const maxPerCardThumbW = Math.floor((maxStripW - popupPadW) / Math.max(1, visibleWindows.length)) - cardOverheadW;
        let thumbWidth = basePeek.thumbWidth;
        let thumbHeight = basePeek.thumbHeight;
        if (maxPerCardThumbW > 0 && maxPerCardThumbW < thumbWidth) {
            const ratio = Math.max(0.45, maxPerCardThumbW / Math.max(1, thumbWidth));
            thumbWidth = Math.max(Math.round(92 * stageScale), Math.round(thumbWidth * ratio));
            thumbHeight = Math.max(Math.round(56 * stageScale), Math.round(thumbHeight * ratio));
        }
        const peekMetrics = {
            ...basePeek,
            stageScale,
            thumbWidth,
            thumbHeight,
        };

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

        for (const win of visibleWindows) {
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

        // Live Clutter.Clone window preview (aspect-ratio preserving across heterogeneous DPI screens)
        const stageScale = peekMetrics?.stageScale || 1;
        const previewFrame = new St.Bin({
            style_class: 'aero7-peek-preview-frame',
            width: thumbMaxW,
            height: thumbMaxH,
            clip_to_allocation: true,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
        });

        const winActor = win.get_compositor_private();
        if (winActor && !winActor.is_finalized?.()) {
            let [aw, ah] = winActor.get_size();
            if (aw <= 0 || ah <= 0) {
                try {
                    const fr = win.get_frame_rect();
                    aw = fr.width;
                    ah = fr.height;
                } catch (_e) {
                    aw = 0;
                    ah = 0;
                }
            }
            if (aw > 0 && ah > 0) {
                const fitted = fitAspectSize(aw, ah, thumbMaxW, thumbMaxH, {
                    minW: Math.round(32 * stageScale),
                    minH: Math.round(20 * stageScale),
                });
                const clone = new Clutter.Clone({
                    source: winActor,
                    width: fitted.width,
                    height: fitted.height,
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

        const metrics = getMonitorMetrics(monitor, this._settings);
        const workArea = getMonitorWorkArea(monitor, this._settings);
        const stageScale = metrics.stageScale || 1;
        const insets = getWorkAreaInsets(monitor, workArea);
        const [ax, ay] = anchorActor.get_transformed_position();
        const [aw] = anchorActor.get_transformed_size();
        const [, natW] = this._popup.get_preferred_width(-1);
        const [, natH] = this._popup.get_preferred_height(-1);

        const reqW = Math.max(1, Math.ceil(natW));
        const reqH = Math.max(1, Math.ceil(natH));
        const margin = Math.round(8 * stageScale);
        const gap = Math.round(6 * stageScale);
        const desiredX = Math.round(ax + aw / 2 - reqW / 2);
        const desiredY = Math.round(ay - reqH - gap);

        const clamped = clampRectToMonitor(desiredX, desiredY, reqW, reqH, monitor, insets, margin);
        if (clamped.width < reqW || clamped.height < reqH) {
            this._popup.set_size(clamped.width, clamped.height);
            if (this._glassBackdrop?.actor)
                this._glassBackdrop.actor.set_size(clamped.width, clamped.height);
        }
        this._popup.set_position(clamped.x, clamped.y);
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

            // Draw translucent Aero glass wireframe matching window geometry clamped to its monitor work area
            const rect = win.get_frame_rect();
            if (rect.width <= 0 || rect.height <= 0)
                continue;
            const winMon = getMonitorByIndex(win.get_monitor?.()) ||
                getMonitorAtPoint(rect.x + rect.width * 0.5, rect.y + rect.height * 0.5);
            let wx = rect.x;
            let wy = rect.y;
            let ww = rect.width;
            let wh = rect.height;
            if (winMon) {
                const wa = getMonitorWorkArea(winMon, this._settings);
                const rx1 = Math.max(wa.x, wx);
                const ry1 = Math.max(wa.y, wy);
                const rx2 = Math.min(wa.x + wa.width, wx + ww);
                const ry2 = Math.min(wa.y + wa.height, wy + wh);
                if (rx2 - rx1 < 16 || ry2 - ry1 < 16)
                    continue;
                const clampedWire = clampRectToMonitor(
                    rx1,
                    ry1,
                    rx2 - rx1,
                    ry2 - ry1,
                    winMon,
                    getWorkAreaInsets(winMon, wa)
                );
                wx = clampedWire.x;
                wy = clampedWire.y;
                ww = clampedWire.width;
                wh = clampedWire.height;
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
        this._currentMetricsSignature = null;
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

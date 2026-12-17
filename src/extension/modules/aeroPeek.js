// Aero7 Glass - Aero Peek live Clutter.Clone window thumbnails + desktop glass wireframes

import Cairo from 'gi://cairo';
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
import { createClonedWindowStack, createGlassBackdrop } from './glassShader.js';
import { AeroMprisThumbnailController } from './shared/mprisThumbnailBar.js';
import {
    closeWindowSystemMenu,
    openWindowSystemMenu,
    setJumpListSharedSettings,
} from './shared/taskbarJumpList.js';

const WIN7_PEEK_DWELL_MS = 480;
const WIN7_PEEK_LEAVE_GRACE_MS = 180;

export function computeMaxThumbnailCards(monW) {
    const w = Number.isFinite(Number(monW)) && Number(monW) > 0 ? Number(monW) : 1920;
    return Math.max(6, Math.floor((w - 120) / 218));
}

function _roundedRectPath(cr, x, y, w, h, r) {
    const rad = Math.max(0, Math.min(r, w * 0.5, h * 0.5));
    cr.newSubPath();
    cr.arc(x + w - rad, y + rad, rad, -Math.PI / 2, 0);
    cr.arc(x + w - rad, y + h - rad, rad, 0, Math.PI / 2);
    cr.arc(x + rad, y + h - rad, rad, Math.PI / 2, Math.PI);
    cr.arc(x + rad, y + rad, rad, Math.PI, Math.PI * 1.5);
    cr.closePath();
}

/**
 * Draw authentic Windows 7 Ultimate SP1 Aero Peek thumbnail close button
 * (sampled from aero.msstyles IMAGE_936 + IMAGE_937/938):
 *   - 4-stop split-horizon ruby/vermilion crystal glass (Normal / Hover / Pressed)
 *   - 1px bright specular inner bevel (with warm golden bottom bounce on hover)
 *   - 1px dark burgundy/crimson outer frame
 *   - Mathematically centered flat-ended 45° Win7 white '×' with 1px dark outline
 */
export function drawPeekCloseButton(cr, w, h, { hovered = false, pressed = false } = {}) {
    if (w <= 2 || h <= 2)
        return;

    const r = Math.min(2.6, Math.max(2.0, h * 0.14));

    // 1. Clipped 4-stop Win7 Aero split-horizon crystal red fill
    cr.save();
    _roundedRectPath(cr, 0.5, 0.5, w - 1, h - 1, r);
    cr.clip();

    const grad = new Cairo.LinearGradient(0, 1, 0, h - 1);
    if (pressed) {
        grad.addColorStopRGBA(0.00, 207 / 255, 163 / 255, 139 / 255, 0.98);
        grad.addColorStopRGBA(0.47, 193 / 255, 133 / 255, 108 / 255, 0.98);
        grad.addColorStopRGBA(0.49, 135 / 255,  25 / 255,   0 / 255, 0.99);
        grad.addColorStopRGBA(0.80, 156 / 255,  46 / 255,  14 / 255, 0.99);
        grad.addColorStopRGBA(1.00, 196 / 255, 149 / 255,  76 / 255, 0.99);
    } else if (hovered) {
        grad.addColorStopRGBA(0.00, 252 / 255, 200 / 255, 191 / 255, 0.99);
        grad.addColorStopRGBA(0.47, 250 / 255, 169 / 255, 154 / 255, 0.99);
        grad.addColorStopRGBA(0.49, 210 / 255,  35 / 255,   2 / 255, 1.00);
        grad.addColorStopRGBA(0.75, 216 / 255,  58 / 255,  14 / 255, 1.00);
        grad.addColorStopRGBA(1.00, 229 / 255, 147 / 255,  77 / 255, 1.00);
    } else {
        grad.addColorStopRGBA(0.00, 233 / 255, 169 / 255, 156 / 255, 0.96);
        grad.addColorStopRGBA(0.47, 223 / 255, 149 / 255, 135 / 255, 0.96);
        grad.addColorStopRGBA(0.49, 184 / 255,  67 / 255,  44 / 255, 0.97);
        grad.addColorStopRGBA(0.78, 189 / 255,  77 / 255,  55 / 255, 0.97);
        grad.addColorStopRGBA(1.00, 210 / 255, 127 / 255, 110 / 255, 0.97);
    }
    cr.setSource(grad);
    cr.paint();

    // Hover warm golden-orange bottom lamp glow (signature Win7 DWM hover bloom)
    if (hovered && !pressed) {
        const glow = new Cairo.RadialGradient(w * 0.5, h * 0.96, 0.5, w * 0.5, h * 0.96, w * 0.58);
        glow.addColorStopRGBA(0.0, 1.0, 0.93, 0.45, 0.50);
        glow.addColorStopRGBA(0.55, 1.0, 0.62, 0.20, 0.22);
        glow.addColorStopRGBA(1.0, 1.0, 0.40, 0.10, 0.0);
        cr.setSource(glow);
        cr.paint();
    }
    cr.restore();

    // 2. Crisp 1px inner specular glass bevel
    const innerGrad = new Cairo.LinearGradient(0, 1.5, 0, h - 1.5);
    if (pressed) {
        innerGrad.addColorStopRGBA(0.00, 62 / 255, 14 / 255, 6 / 255, 0.45);
        innerGrad.addColorStopRGBA(0.45, 220 / 255, 170 / 255, 145 / 255, 0.24);
        innerGrad.addColorStopRGBA(1.00, 245 / 255, 236 / 255, 106 / 255, 0.86);
    } else if (hovered) {
        innerGrad.addColorStopRGBA(0.00, 253 / 255, 228 / 255, 224 / 255, 0.96);
        innerGrad.addColorStopRGBA(0.48, 255 / 255, 220 / 255, 200 / 255, 0.42);
        innerGrad.addColorStopRGBA(1.00, 250 / 255, 238 / 255, 107 / 255, 0.92);
    } else {
        innerGrad.addColorStopRGBA(0.00, 244 / 255, 211 / 255, 204 / 255, 0.90);
        innerGrad.addColorStopRGBA(0.48, 255 / 255, 255 / 255, 255 / 255, 0.26);
        innerGrad.addColorStopRGBA(1.00, 236 / 255, 198 / 255, 192 / 255, 0.72);
    }
    _roundedRectPath(cr, 1.5, 1.5, w - 3, h - 3, Math.max(1.2, r - 0.8));
    cr.setSource(innerGrad);
    cr.setLineWidth(1.0);
    cr.stroke();

    // 3. Crisp 1px outer burgundy/crimson frame
    _roundedRectPath(cr, 0.5, 0.5, w - 1, h - 1, r);
    if (hovered && !pressed)
        cr.setSourceRGBA(116 / 255, 18 / 255, 9 / 255, 0.96);
    else
        cr.setSourceRGBA(67 / 255, 20 / 255, 34 / 255, 0.92);
    cr.setLineWidth(1.0);
    cr.stroke();

    // 4. Mathematically centered flat-ended 45° Win7 '×' glyph with 1px dark outline
    const cx = w * 0.5;
    const cy = h * 0.5 + (pressed ? 0.5 : 0.0);
    const s = Math.max(2.75, Math.round(h * 0.195 * 4) / 4);
    const d = Math.max(0.95, Math.round(h * 0.062 * 4) / 4);

    const traceGlyph = () => {
        cr.newPath();
        cr.moveTo(cx - s - d, cy - s);
        cr.lineTo(cx - s + d, cy - s);
        cr.lineTo(cx, cy - d);
        cr.lineTo(cx + s - d, cy - s);
        cr.lineTo(cx + s + d, cy - s);
        cr.lineTo(cx + d, cy);
        cr.lineTo(cx + s + d, cy + s);
        cr.lineTo(cx + s - d, cy + s);
        cr.lineTo(cx, cy + d);
        cr.lineTo(cx - s + d, cy + s);
        cr.lineTo(cx - s - d, cy + s);
        cr.lineTo(cx - d, cy);
        cr.closePath();
    };

    traceGlyph();
    cr.setSourceRGBA(48 / 255, 10 / 255, 8 / 255, 0.88);
    cr.setLineWidth(2.0);
    cr.setLineJoin(Cairo.LineJoin.ROUND);
    cr.strokePreserve();

    cr.setSourceRGBA(1.0, 1.0, 1.0, pressed ? 0.92 : 1.0);
    cr.fill();
}

export class AeroPeekManager {
    constructor(settings) {
        this._settings = settings;
        setJumpListSharedSettings(settings);
        this._popup = null;
        this._popupRow = null;
        this._glassBackdrop = null;
        this._pooledMetricsSig = null;
        this._popupVisible = false;
        this._hideTimeoutId = 0;
        this._peekTimeoutId = 0;
        this._peekLeaveTimeoutId = 0;
        this._hoveredPeekCard = null;
        this._isPeeking = false;
        this._desktopPeekActive = false;
        this._peekTargetWindow = null;
        this._wireframeLayer = null;
        this._targetPeekOverlay = null;
        this._targetPeekClones = [];
        this._targetPeekGuards = [];
        this._minimizedPreviewFrame = null;
        this._minimizedPreviewClone = null;
        this._minimizedPreviewGuards = [];
        this._hiddenActors = new Map();
        this._wireframes = new Map();
        this._hoveringPopup = false;
        this._hoveringTrigger = false;
        this._currentApp = null;
        this._currentMonitor = null;
        this._currentMonitorIndex = -1;
        this._currentMetricsSignature = null;
        this._currentWindowCount = 0;
        this._currentListMode = false;
        this._keyboardItems = [];
        this._keyboardSelectedIdx = -1;
        this._cloneGuards = [];
        this._mpris = new AeroMprisThumbnailController();
        try {
            this._mpris.enable();
        } catch (_e) {
            // Non-fatal if session D-Bus is unavailable
        }
    }

    enable() {
        if (!this._mpris)
            this._mpris = new AeroMprisThumbnailController();
        try {
            this._mpris.enable();
        } catch (_e) {
            // Ignore
        }
    }

    _isGlassTransparent() {
        try {
            return this._settings.get_boolean('enable-glass-transparency');
        } catch (_e) {
            return true;
        }
    }

    _clearCloneGuards() {
        for (const [obj, id] of this._cloneGuards) {
            try { obj?.disconnect?.(id); } catch (_e) { /* ignore */ }
        }
        this._cloneGuards = [];
    }

    updateSettings() {
        if (!this._settings.get_boolean('enable-aero-peek'))
            this.endAeroPeek(true);
        if (this._glassBackdrop) {
            this._glassBackdrop.updateGlass({
                tintHex: this._settings.get_string('glass-tint-color'),
                opacity: Math.min(0.82, this._settings.get_double('glass-opacity') + 0.08),
                blurRadius: this._settings.get_int('blur-radius'),
                streakIntensity: this._settings.get_double('streak-intensity'),
                transparent: this._isGlassTransparent(),
            });
        }
    }

    get isPeeking() {
        return this._isPeeking;
    }

    get isPopupVisible() {
        return Boolean(this._popup && this._popupVisible);
    }

    /**
     * Show live Aero thumbnail strip (<= 6 windows) or Win7 compact vertical list fallback
     * (> 6 windows) for windows belonging to `app` near `anchorActor`.
     * Supports multi-monitor positioning and per-monitor window filtering via `options`.
     */
    showForApp(app, anchorActor, options = {}, legacyMonitor = null) {
        if (!this._settings.get_boolean('enable-aero-peek'))
            return;

        // Compatibility for callers passing `(app, windowsArray, anchorActor, monitor)`
        if (Array.isArray(anchorActor)) {
            const legacyWindows = anchorActor;
            anchorActor = options;
            options = {
                windows: legacyWindows,
                monitorIndex: Number.isInteger(legacyMonitor?.index) ? legacyMonitor.index : null,
            };
        }
        options = options && typeof options === 'object' ? options : {};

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
        const maxThumbnailCards = computeMaxThumbnailCards(monitor?.width || workArea.width);
        const useListFallback = windows.length > maxThumbnailCards;

        this._cancelHideTimer();
        this._hoveringTrigger = true;

        if (this._currentApp === app &&
            this._currentMonitorIndex === monIdx &&
            this._currentMetricsSignature === metrics.signature &&
            this._currentWindowCount === windows.length &&
            this._currentListMode === useListFallback &&
            this._popup &&
            this._popupVisible) {
            this._repositionPopup(anchorActor, monitor);
            return;
        }

        const wasVisible = Boolean(this._popup && this._popupVisible);
        this._ensurePooledPopup(metrics);
        this._clearPopupCards();
        this._currentApp = app;
        this._currentMonitor = monitor;
        this._currentMonitorIndex = monIdx;
        this._currentMetricsSignature = metrics.signature;
        this._currentWindowCount = windows.length;
        this._currentListMode = useListFallback;

        const stageScale = metrics.stageScale || 1;
        const basePeek = metrics.aeroPeek;

        if (useListFallback) {
            const peekMetrics = {
                ...basePeek,
                stageScale,
            };
            this._popupRow.style = 'padding: 0; spacing: 0;';
            this._popupRow.add_child(this._buildCompactListFallback(app, windows, peekMetrics, workArea));
        } else {
            this._popupRow.style = null;
            const margin = Math.round(8 * stageScale);
            const popupPadW = Math.round(28 * stageScale);
            const cardOverheadW = Math.round(24 * stageScale);
            const maxStripW = Math.max(
                Math.round(180 * stageScale),
                Math.min(basePeek.maxPopupWidth || workArea.width, workArea.width - margin * 2)
            );
            const maxPerCardThumbW = Math.floor((maxStripW - popupPadW) / Math.max(1, windows.length)) - cardOverheadW;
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

            for (const win of windows) {
                this._popupRow.add_child(this._buildThumbnailCard(app, win, peekMetrics));
            }
        }

        this._popupVisible = true;
        this._popup.remove_all_transitions();
        this._glassBackdrop?.setSuspended(false);
        this._popup.show();
        this._repositionPopup(anchorActor, monitor);

        if (!wasVisible) {
            this._popup.opacity = 0;
            this._popup.ease({
                opacity: 255,
                duration: 140,
                mode: Clutter.AnimationMode.EASE_OUT_QUAD,
            });
        } else {
            this._popup.opacity = 255;
        }
    }

    _ensurePooledPopup(metrics) {
        const sig = metrics?.signature || '';
        if (this._popup && !this._popup.is_finalized?.() && this._pooledMetricsSig === sig)
            return;

        this._destroyPooledPopup();

        const outer = new St.Widget({
            style_class: 'aero7-peek-popup-outer',
            layout_manager: new Clutter.BinLayout(),
            reactive: true,
            visible: false,
        });

        this._glassBackdrop = createGlassBackdrop({
            styleClass: 'aero7-peek-backdrop',
            blurRadius: this._settings.get_int('blur-radius'),
            brightness: 1.0,
            tintHex: this._settings.get_string('glass-tint-color'),
            opacity: Math.min(0.78, this._settings.get_double('glass-opacity') + 0.08),
            streakIntensity: this._settings.get_double('streak-intensity'),
            glossSplit: 0.42,
            rimStrength: 0.80,
            radius: 7.0,
            transparent: this._isGlassTransparent(),
        });
        outer.add_child(this._glassBackdrop.actor);

        const row = new St.BoxLayout({
            style_class: 'aero7-peek-row',
            orientation: Clutter.Orientation.HORIZONTAL,
        });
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
        this._popupRow = row;
        this._pooledMetricsSig = sig;
        this._popupVisible = false;
        Main.uiGroup.add_child(this._popup);
    }

    _clearPopupCards() {
        this._clearCloneGuards();
        this._hoveredPeekCard = null;
        this._cancelPeekLeaveTimer();
        this._keyboardItems = [];
        this._keyboardSelectedIdx = -1;
        if (this._popupRow && !this._popupRow.is_finalized?.()) {
            try {
                this._popupRow.destroy_all_children();
            } catch (_e) {
                // Ignore
            }
        }
    }

    getKeyboardItemCount() {
        return this._keyboardItems.length;
    }

    getKeyboardSelectedIndex() {
        return this._keyboardSelectedIdx;
    }

    selectKeyboardItem(index) {
        if (!this._popupVisible || this._keyboardItems.length === 0)
            return null;
        const count = this._keyboardItems.length;
        const nextIdx = ((index % count) + count) % count;
        if (this._keyboardSelectedIdx >= 0 && this._keyboardSelectedIdx < count) {
            const prev = this._keyboardItems[this._keyboardSelectedIdx];
            try {
                prev?.actor?.remove_style_pseudo_class?.('hover');
                prev?.actor?.remove_style_class_name?.('aero7-peek-card-kbd-focus');
            } catch (_e) { /* ignore */ }
        }
        this._keyboardSelectedIdx = nextIdx;
        const cur = this._keyboardItems[nextIdx];
        if (cur?.actor && !cur.actor.is_finalized?.()) {
            try {
                cur.actor.add_style_pseudo_class?.('hover');
                cur.actor.add_style_class_name?.('aero7-peek-card-kbd-focus');
            } catch (_e) { /* ignore */ }
        }
        if (cur?.win)
            this.startAeroPeek(cur.win);
        return cur?.win || null;
    }

    moveKeyboardSelection(delta) {
        if (!this._popupVisible || this._keyboardItems.length === 0)
            return null;
        if (this._keyboardSelectedIdx < 0)
            return this.selectKeyboardItem(delta < 0 ? this._keyboardItems.length - 1 : 0);
        return this.selectKeyboardItem(this._keyboardSelectedIdx + delta);
    }

    activateKeyboardSelected() {
        if (!this._popupVisible || this._keyboardItems.length === 0)
            return false;
        const idx = this._keyboardSelectedIdx >= 0 ? this._keyboardSelectedIdx : 0;
        const item = this._keyboardItems[idx];
        if (!item?.win)
            return false;
        this.hideThumbnailsImmediate();
        Main.activateWindow(item.win);
        return true;
    }

    notifyTriggerLeave() {
        this._hoveringTrigger = false;
        this._scheduleHide();
    }

    _createRubyCloseButton(win, headerIconPx) {
        // Even integer dimensions guarantee exact pixel-centered '×' glyph across 100% / 125% DPI
        const closeBtnH = Math.max(16, Math.min(22, Math.round((headerIconPx * 0.95) / 2) * 2));
        const closeBtnW = Math.max(20, Math.min(28, Math.round((closeBtnH * 1.28) / 2) * 2));

        const closeCanvas = new St.DrawingArea({
            width: closeBtnW,
            height: closeBtnH,
            reactive: false,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
        });
        const closeBtn = new St.Button({
            style_class: 'aero7-peek-close-btn',
            width: closeBtnW,
            height: closeBtnH,
            reactive: true,
            track_hover: true,
            can_focus: false,
            x_align: Clutter.ActorAlign.END,
            y_align: Clutter.ActorAlign.CENTER,
            child: closeCanvas,
        });
        closeCanvas.connect('repaint', area => {
            if (!closeBtn || closeBtn.is_finalized?.())
                return;
            const [cw, ch] = area.get_surface_size();
            if (cw <= 2 || ch <= 2)
                return;
            const cr = area.get_context();
            try {
                cr.setOperator(Cairo.Operator.CLEAR);
                cr.paint();
                cr.setOperator(Cairo.Operator.OVER);
                const hovered = Boolean(closeBtn.hover || closeBtn.has_style_pseudo_class?.('hover'));
                const pressed = Boolean(closeBtn.has_style_pseudo_class?.('active'));
                drawPeekCloseButton(cr, cw, ch, { hovered, pressed });
            } finally {
                cr.$dispose();
            }
        });
        const repaintClose = () => {
            if (closeCanvas && !closeCanvas.is_finalized?.())
                closeCanvas.queue_repaint();
        };
        closeBtn.connect('notify::hover', repaintClose);
        closeBtn.connect('style-changed', repaintClose);
        closeBtn.connect('clicked', () => {
            try {
                win.delete(global.get_current_time());
            } catch (_e) {
                // Window already unmanaged
            }
            this.hideThumbnailsImmediate();
        });
        return closeBtn;
    }

    _buildCompactListFallback(app, windows, peekMetrics, workArea) {
        const stageScale = peekMetrics?.stageScale || 1;
        const maxListH = Math.max(
            Math.round(180 * stageScale),
            Math.min(Math.round(420 * stageScale), Math.floor((workArea?.height || 720) * 0.62))
        );

        const listWidth = Math.max(
            Math.round(240 * stageScale),
            Math.min(Math.round(310 * stageScale), Math.max(240, (workArea?.width || 1024) - Math.round(32 * stageScale)))
        );

        const listShell = new St.BoxLayout({
            style_class: 'aero7-peek-list-shell',
            orientation: Clutter.Orientation.VERTICAL,
            width: listWidth,
            x_expand: true,
        });

        const scroll = new St.ScrollView({
            overlay_scrollbars: true,
            hscrollbar_policy: St.PolicyType.NEVER,
            vscrollbar_policy: St.PolicyType.AUTOMATIC,
            x_expand: true,
            style: `max-height: ${maxListH}px;`,
        });

        const listBox = new St.BoxLayout({
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            style: 'spacing: 2px;',
        });

        for (const win of windows)
            listBox.add_child(this._buildListRow(app, win, peekMetrics, listBox));

        scroll.set_child(listBox);
        listShell.add_child(scroll);

        const mprisPlayer = this._mpris?.getPlayerForApp?.(app) ?? null;
        if (mprisPlayer) {
            try {
                const mprisBar = this._mpris.buildToolbarWidget(mprisPlayer, this._settings);
                if (mprisBar)
                    listShell.add_child(mprisBar);
            } catch (_e) { /* ignore */ }
        }

        return listShell;
    }

    _buildListRow(app, win, peekMetrics, listBox) {
        const headerIconPx = peekMetrics?.headerIconSize || 16;

        const row = new St.BoxLayout({
            style_class: 'aero7-peek-list-row',
            orientation: Clutter.Orientation.HORIZONTAL,
            reactive: true,
            track_hover: true,
            x_expand: true,
            y_align: Clutter.ActorAlign.CENTER,
        });

        const icon = app.create_icon_texture(headerIconPx);
        icon.add_style_class_name('aero7-peek-card-icon');
        icon.y_align = Clutter.ActorAlign.CENTER;
        row.add_child(icon);

        const title = new St.Label({
            style_class: 'aero7-peek-list-title',
            text: win.get_title() || app.get_name(),
            x_expand: true,
            x_align: Clutter.ActorAlign.FILL,
            y_align: Clutter.ActorAlign.CENTER,
            style: 'min-width: 0;',
        });
        title.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        row.add_child(title);

        const closeBtn = this._createRubyCloseButton(win, headerIconPx);
        row.add_child(closeBtn);

        const onWinGone = () => {
            try {
                if (row && !row.is_finalized?.()) {
                    row.destroy();
                    if (listBox && !listBox.is_finalized?.() && listBox.get_n_children?.() === 0)
                        this.hideThumbnailsImmediate(true);
                }
            } catch (_e) { /* ignore */ }
        };
        try {
            const id = win.connect('unmanaged', onWinGone);
            if (id)
                this._cloneGuards.push([win, id]);
        } catch (_e) { /* ignore */ }

        row.connect('enter-event', () => {
            this._hoveredPeekCard = row;
            this._cancelPeekLeaveTimer();
            this._scheduleAeroPeek(win);
            return Clutter.EVENT_PROPAGATE;
        });

        row.connect('leave-event', () => {
            if (this._hoveredPeekCard === row)
                this._hoveredPeekCard = null;
            this._cancelPeekTimer();
            this._schedulePeekLeaveEnd();
            return Clutter.EVENT_PROPAGATE;
        });

        if (typeof Clutter.ClickGesture === 'function') {
            const leftClick = new Clutter.ClickGesture({
                required_button: Clutter.BUTTON_PRIMARY,
            });
            leftClick.connect('recognize', () => {
                if (closeBtn.hover || closeBtn.has_style_pseudo_class?.('active'))
                    return;
                this.hideThumbnailsImmediate();
                Main.activateWindow(win);
            });
            row.add_action(leftClick);

            const midClick = new Clutter.ClickGesture({
                required_button: Clutter.BUTTON_MIDDLE,
            });
            midClick.connect('recognize', () => {
                try {
                    win.delete(global.get_current_time());
                } catch (_e) {
                    // Window already unmanaged
                }
                this.hideThumbnailsImmediate();
            });
            row.add_action(midClick);

            const rightClick = new Clutter.ClickGesture({
                required_button: Clutter.BUTTON_SECONDARY,
            });
            rightClick.connect('recognize', () => {
                const [px, py] = global.get_pointer();
                this.hideThumbnailsImmediate(true);
                openWindowSystemMenu(win, px, py, this._settings);
            });
            row.add_action(rightClick);
        } else {
            row.connect('button-press-event', (_actor, event) => {
                const src = global.stage?.get_event_actor?.(event) ?? event.get_source?.();
                if (closeBtn.hover || (src && (src === closeBtn || closeBtn.contains(src))))
                    return Clutter.EVENT_PROPAGATE;

                if (event.get_button() === 1) {
                    this.hideThumbnailsImmediate();
                    Main.activateWindow(win);
                    return Clutter.EVENT_STOP;
                }
                if (event.get_button() === 2) {
                    try {
                        win.delete(global.get_current_time());
                    } catch (_e) {
                        // Window already unmanaged
                    }
                    this.hideThumbnailsImmediate();
                    return Clutter.EVENT_STOP;
                }
                if (event.get_button() === 3) {
                    const [px, py] = event.get_coords();
                    this.hideThumbnailsImmediate(true);
                    openWindowSystemMenu(win, px, py, this._settings);
                    return Clutter.EVENT_STOP;
                }
                return Clutter.EVENT_PROPAGATE;
            });
        }

        this._keyboardItems.push({ actor: row, win });
        return row;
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

        // Header: icon + title + authentic Win7 Cairo crystal red close button
        // Match exact previewFrame width so closeBtn stays flush-right regardless of DPI or title length.
        const header = new St.BoxLayout({
            style_class: 'aero7-peek-card-header',
            orientation: Clutter.Orientation.HORIZONTAL,
            width: thumbMaxW,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
        });

        const icon = app.create_icon_texture(headerIconPx);
        icon.add_style_class_name('aero7-peek-card-icon');
        icon.y_align = Clutter.ActorAlign.CENTER;
        header.add_child(icon);

        const title = new St.Label({
            style_class: 'aero7-peek-card-title',
            text: win.get_title() || app.get_name(),
            x_expand: true,
            x_align: Clutter.ActorAlign.FILL,
            y_align: Clutter.ActorAlign.CENTER,
        });
        title.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        header.add_child(title);

        const closeBtn = this._createRubyCloseButton(win, headerIconPx);
        // Authentic Win7 Aero Peek: reveal close button on card hover
        closeBtn.opacity = 0;
        const syncCloseVisibility = () => {
            if (!closeBtn || closeBtn.is_finalized?.())
                return;
            const showClose = Boolean(
                card.hover ||
                closeBtn.hover ||
                closeBtn.has_style_pseudo_class?.('hover') ||
                closeBtn.has_style_pseudo_class?.('active')
            );
            closeBtn.remove_all_transitions();
            closeBtn.ease({
                opacity: showClose ? 255 : 0,
                duration: 90,
                mode: Clutter.AnimationMode.EASE_OUT_QUAD,
            });
        };
        card.connect('notify::hover', syncCloseVisibility);
        closeBtn.connect('notify::hover', syncCloseVisibility);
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
                const stacked = createClonedWindowStack(
                    win,
                    winActor,
                    fitted.width,
                    fitted.height,
                    this._settings
                );
                const clone = stacked.clone;
                previewFrame.set_child(stacked.actor);
                const onSourceGone = () => {
                    try {
                        if (clone && !clone.is_finalized?.())
                            clone.source = null;
                    } catch (_e) { /* ignore */ }
                    try {
                        if (card && !card.is_finalized?.()) {
                            const parentRow = card.get_parent?.();
                            card.destroy();
                            if (parentRow && !parentRow.is_finalized?.() && parentRow.get_n_children?.() === 0)
                                this.hideThumbnailsImmediate(true);
                        }
                    } catch (_e) { /* ignore */ }
                };
                try {
                    const id1 = win.connect('unmanaged', onSourceGone);
                    if (id1)
                        this._cloneGuards.push([win, id1]);
                } catch (_e) { /* ignore */ }
                try {
                    const id2 = winActor.connect('destroy', onSourceGone);
                    if (id2)
                        this._cloneGuards.push([winActor, id2]);
                } catch (_e) { /* ignore */ }
            } else {
                previewFrame.set_child(app.create_icon_texture(fallbackIconPx));
            }
        } else {
            previewFrame.set_child(app.create_icon_texture(fallbackIconPx));
        }
        card.add_child(previewFrame);

        // Attach Win7 translucent MPRIS media toolbar if this app owns an active MPRIS player
        let mprisBar = null;
        const mprisPlayer = this._mpris?.getPlayerForApp?.(app) ?? null;
        if (mprisPlayer) {
            try {
                mprisBar = this._mpris.buildToolbarWidget(mprisPlayer, this._settings);
                if (mprisBar) {
                    mprisBar.width = thumbMaxW;
                    card.add_child(mprisBar);
                }
            } catch (_e) {
                mprisBar = null;
            }
        }

        const isMprisInteracting = (src = null) => {
            if (!mprisBar || mprisBar.is_finalized?.())
                return false;
            if (mprisBar.hover || mprisBar.has_style_pseudo_class?.('active'))
                return true;
            if (src && (src === mprisBar || mprisBar.contains?.(src)))
                return true;
            try {
                for (const child of mprisBar.get_children?.() || []) {
                    if (child.hover || child.has_style_pseudo_class?.('active'))
                        return true;
                }
            } catch (_e) { /* ignore */ }
            return false;
        };

        card.connect('enter-event', () => {
            this._hoveredPeekCard = card;
            this._cancelPeekLeaveTimer();
            this._scheduleAeroPeek(win);
            return Clutter.EVENT_PROPAGATE;
        });

        card.connect('leave-event', () => {
            if (this._hoveredPeekCard === card)
                this._hoveredPeekCard = null;
            this._cancelPeekTimer();
            this._schedulePeekLeaveEnd();
            return Clutter.EVENT_PROPAGATE;
        });

        if (typeof Clutter.ClickGesture === 'function') {
            // GNOME Shell 49+ (Clutter 17): Clutter.Event.get_source() returns null and
            // St.Button uses Clutter.ClickGesture internally. Attach Clutter.ClickGesture
            // to `card` (matching stock windowPreview.js) so child `closeBtn` and `mprisBar`
            // controls cleanly take precedence without `card` destroying the popup on press.
            const leftClick = new Clutter.ClickGesture({
                required_button: Clutter.BUTTON_PRIMARY,
            });
            leftClick.connect('recognize', () => {
                if (closeBtn.hover || closeBtn.has_style_pseudo_class?.('active') || isMprisInteracting())
                    return;
                this.hideThumbnailsImmediate();
                Main.activateWindow(win);
            });
            card.add_action(leftClick);

            const midClick = new Clutter.ClickGesture({
                required_button: Clutter.BUTTON_MIDDLE,
            });
            midClick.connect('recognize', () => {
                if (isMprisInteracting())
                    return;
                try {
                    win.delete(global.get_current_time());
                } catch (_e) {
                    // Window already unmanaged
                }
                this.hideThumbnailsImmediate();
            });
            card.add_action(midClick);

            const rightClick = new Clutter.ClickGesture({
                required_button: Clutter.BUTTON_SECONDARY,
            });
            rightClick.connect('recognize', () => {
                if (isMprisInteracting())
                    return;
                const [px, py] = global.get_pointer();
                this.hideThumbnailsImmediate(true);
                openWindowSystemMenu(win, px, py, this._settings);
            });
            card.add_action(rightClick);
        } else {
            // GNOME Shell 47-48 fallback (pre-ClickGesture Clutter)
            card.connect('button-press-event', (_actor, event) => {
                const src = global.stage?.get_event_actor?.(event) ?? event.get_source?.();
                if (closeBtn.hover ||
                    (src && (src === closeBtn || closeBtn.contains(src))) ||
                    isMprisInteracting(src))
                    return Clutter.EVENT_PROPAGATE;

                if (event.get_button() === 1) {
                    this.hideThumbnailsImmediate();
                    Main.activateWindow(win);
                    return Clutter.EVENT_STOP;
                }
                if (event.get_button() === 2) {
                    try {
                        win.delete(global.get_current_time());
                    } catch (_e) {
                        // Window already unmanaged
                    }
                    this.hideThumbnailsImmediate();
                    return Clutter.EVENT_STOP;
                }
                if (event.get_button() === 3) {
                    const [px, py] = event.get_coords();
                    this.hideThumbnailsImmediate(true);
                    openWindowSystemMenu(win, px, py, this._settings);
                    return Clutter.EVENT_STOP;
                }
                return Clutter.EVENT_PROPAGATE;
            });
        }

        this._keyboardItems.push({ actor: card, win });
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
        // Clear any explicit size from a prior clamped layout before measuring natural size
        this._popup.set_size(-1, -1);
        if (this._glassBackdrop?.actor)
            this._glassBackdrop.actor.set_size(-1, -1);

        const [ax, ay] = anchorActor.get_transformed_position();
        const [aw, ah] = anchorActor.get_transformed_size();
        const [, natW] = this._popup.get_preferred_width(-1);
        const [, natH] = this._popup.get_preferred_height(-1);

        const reqW = Math.max(1, Math.ceil(natW));
        const reqH = Math.max(1, Math.ceil(natH));
        const margin = Math.round(8 * stageScale);
        const gap = Math.round(6 * stageScale);
        let taskbarPos = 'bottom';
        try {
            taskbarPos = this._settings?.get_string('taskbar-position') || 'bottom';
        } catch (_e) {
            taskbarPos = 'bottom';
        }
        const desiredX = Math.round(ax + aw / 2 - reqW / 2);
        const desiredY = taskbarPos === 'top'
            ? Math.round(ay + ah + gap)
            : Math.round(ay - reqH - gap);

        const clamped = clampRectToMonitor(desiredX, desiredY, reqW, reqH, monitor, insets, margin);
        if (clamped.width < reqW || clamped.height < reqH) {
            this._popup.set_size(clamped.width, clamped.height);
            if (this._glassBackdrop?.actor)
                this._glassBackdrop.actor.set_size(clamped.width, clamped.height);
        }
        this._popup.set_position(clamped.x, clamped.y);
    }

    /**
     * DWM-06: Public Win+Space desktop peek entry point (safe when thumbnails are closed).
     */
    startDesktopPeek(options = {}) {
        if (!this._settings.get_boolean('enable-aero-peek'))
            return false;
        this._cancelPeekTimer();
        if (this._isPeeking && this._desktopPeekActive && this._peekTargetWindow === null)
            return true;

        this._desktopPeekActive = true;
        this.startAeroPeek(null, options);
        if (!this._isPeeking)
            this._desktopPeekActive = false;
        return this._isPeeking;
    }

    /**
     * DWM-06: End Win+Space desktop peek cleanly with re-entrancy guard.
     */
    endDesktopPeek(immediate = false) {
        if (!this._desktopPeekActive && !(this._isPeeking && this._peekTargetWindow === null))
            return false;
        this._desktopPeekActive = false;
        this.endAeroPeek(immediate);
        return true;
    }

    /**
     * DWM-06: Keyboard peek convenience toggle (`true` -> start, `false` -> end, omitted -> toggle).
     */
    toggleKeyboardPeek(active = null) {
        const wantActive = typeof active === 'boolean'
            ? active
            : !(this._isPeeking && this._peekTargetWindow === null);
        if (wantActive)
            return this.startDesktopPeek();
        return this.endDesktopPeek();
    }

    _destroyTargetWindowPeekOverlay() {
        for (const [obj, id] of this._targetPeekGuards) {
            try { obj?.disconnect?.(id); } catch (_e) { /* ignore */ }
        }
        this._targetPeekGuards = [];

        for (const clone of this._targetPeekClones) {
            try {
                if (clone && !clone.is_finalized?.())
                    clone.source = null;
            } catch (_e) { /* ignore */ }
        }
        this._targetPeekClones = [];

        if (this._targetPeekOverlay) {
            try {
                if (!this._targetPeekOverlay.is_finalized?.()) {
                    this._targetPeekOverlay.remove_all_transitions();
                    this._targetPeekOverlay.destroy();
                }
            } catch (_e) { /* ignore */ }
            this._targetPeekOverlay = null;
        }
    }

    /**
     * Render a live Clutter.Clone of the non-minimized peeked `targetWindow` (plus its
     * live Aero glass backing if present, or createClonedWindowStack fallback) strictly
     * ABOVE `_wireframeLayer` and BELOW `_popup`/taskbar so wireframes never occlude it.
     */
    _showTargetWindowPeekOverlay(targetWindow) {
        this._destroyTargetWindowPeekOverlay();
        if (!targetWindow || targetWindow.minimized || !this._wireframeLayer || this._wireframeLayer.is_finalized?.())
            return;

        let winActor = null;
        try {
            winActor = targetWindow.get_compositor_private?.();
        } catch (_e) {
            winActor = null;
        }
        if (!winActor || winActor.is_finalized?.())
            return;

        let [ax, ay] = [0, 0];
        let [aw, ah] = [0, 0];
        try {
            [ax, ay] = winActor.get_transformed_position();
            [aw, ah] = winActor.get_size();
        } catch (_e) {
            const rect = targetWindow.get_frame_rect?.();
            if (rect) {
                ax = rect.x;
                ay = rect.y;
                aw = rect.width;
                ah = rect.height;
            }
        }
        if (aw <= 0 || ah <= 0)
            return;

        const overlay = new St.Widget({
            style_class: 'aero7-peek-target-overlay',
            layout_manager: new Clutter.FixedLayout(),
            reactive: false,
        });

        let glassSibling = null;
        try {
            const prev = winActor.get_previous_sibling?.();
            if (prev && !prev.is_finalized?.() && prev.visible && prev.has_style_class_name?.('aero7-win-glass-backdrop'))
                glassSibling = prev;
        } catch (_e) {
            glassSibling = null;
        }

        if (glassSibling) {
            try {
                const [gx, gy] = glassSibling.get_transformed_position();
                const [gw, gh] = glassSibling.get_size();
                if (gw > 0 && gh > 0) {
                    const glassClone = new Clutter.Clone({
                        source: glassSibling,
                        x: Math.round(gx),
                        y: Math.round(gy),
                        width: Math.round(gw),
                        height: Math.round(gh),
                    });
                    overlay.add_child(glassClone);
                    this._targetPeekClones.push(glassClone);
                }
            } catch (_e) { /* fallback cleanly to window clone */ }

            const winClone = new Clutter.Clone({
                source: winActor,
                x: Math.round(ax),
                y: Math.round(ay),
                width: Math.round(aw),
                height: Math.round(ah),
            });
            overlay.add_child(winClone);
            this._targetPeekClones.push(winClone);
        } else {
            const stacked = createClonedWindowStack(
                targetWindow,
                winActor,
                Math.round(aw),
                Math.round(ah),
                this._settings
            );
            stacked.actor.set_position(Math.round(ax), Math.round(ay));
            overlay.add_child(stacked.actor);
            if (stacked.clone)
                this._targetPeekClones.push(stacked.clone);
        }

        const onSourceGone = () => this._destroyTargetWindowPeekOverlay();
        try {
            const id1 = targetWindow.connect('unmanaged', onSourceGone);
            if (id1)
                this._targetPeekGuards.push([targetWindow, id1]);
        } catch (_e) { /* ignore */ }
        try {
            const id2 = winActor.connect('destroy', onSourceGone);
            if (id2)
                this._targetPeekGuards.push([winActor, id2]);
        } catch (_e) { /* ignore */ }

        this._targetPeekOverlay = overlay;
        if (this._wireframeLayer.get_parent?.() === Main.uiGroup)
            Main.uiGroup.insert_child_above(overlay, this._wireframeLayer);
        else
            Main.uiGroup.add_child(overlay);
    }

    _destroyMinimizedPreview() {
        for (const [obj, id] of this._minimizedPreviewGuards) {
            try { obj?.disconnect?.(id); } catch (_e) { /* ignore */ }
        }
        this._minimizedPreviewGuards = [];

        if (this._minimizedPreviewClone) {
            try {
                if (!this._minimizedPreviewClone.is_finalized?.())
                    this._minimizedPreviewClone.source = null;
            } catch (_e) { /* ignore */ }
            this._minimizedPreviewClone = null;
        }

        if (this._minimizedPreviewFrame) {
            try {
                if (!this._minimizedPreviewFrame.is_finalized?.()) {
                    this._minimizedPreviewFrame.remove_all_transitions();
                    this._minimizedPreviewFrame.destroy();
                }
            } catch (_e) { /* ignore */ }
            this._minimizedPreviewFrame = null;
        }
    }

    _showMinimizedWindowPreview(targetWindow) {
        if (!targetWindow || !targetWindow.minimized || !this._wireframeLayer)
            return;

        let winActor = null;
        try {
            winActor = targetWindow.get_compositor_private?.();
        } catch (_e) {
            winActor = null;
        }
        if (!winActor || winActor.is_finalized?.())
            return;

        let rect = null;
        try {
            rect = targetWindow.get_frame_rect?.();
        } catch (_e) {
            rect = null;
        }
        if (!rect || rect.width < 16 || rect.height < 16)
            return;

        let px = rect.x;
        let py = rect.y;
        let pw = rect.width;
        let ph = rect.height;
        const winMon = getMonitorByIndex(targetWindow.get_monitor?.()) ||
            getMonitorAtPoint(px + pw * 0.5, py + ph * 0.5);
        if (winMon) {
            const wa = getMonitorWorkArea(winMon, this._settings);
            pw = Math.max(16, Math.min(pw, wa.width));
            ph = Math.max(16, Math.min(ph, wa.height));
            const clamped = clampRectToMonitor(
                px,
                py,
                pw,
                ph,
                winMon,
                getWorkAreaInsets(winMon, wa)
            );
            px = clamped.x;
            py = clamped.y;
            pw = clamped.width;
            ph = clamped.height;
        }

        const frame = new St.Widget({
            style_class: 'aero7-peek-wireframe aero7-peek-minimized-preview',
            layout_manager: new Clutter.BinLayout(),
            x: px,
            y: py,
            width: pw,
            height: ph,
            opacity: 0,
            reactive: false,
            clip_to_allocation: true,
            style: 'padding: 2px; border: 1px solid rgba(255, 255, 255, 0.88); box-shadow: 0 10px 28px rgba(0, 0, 0, 0.42);',
        });

        const clone = new Clutter.Clone({
            source: winActor,
            width: Math.max(1, pw - 4),
            height: Math.max(1, ph - 4),
            opacity: 238,
            x_expand: true,
            y_expand: true,
        });
        frame.add_child(clone);

        const onSourceGone = () => {
            this._destroyMinimizedPreview();
        };
        try {
            const id1 = targetWindow.connect('unmanaged', onSourceGone);
            if (id1)
                this._minimizedPreviewGuards.push([targetWindow, id1]);
        } catch (_e) { /* ignore */ }
        try {
            const id2 = winActor.connect('destroy', onSourceGone);
            if (id2)
                this._minimizedPreviewGuards.push([winActor, id2]);
        } catch (_e) { /* ignore */ }
        try {
            const id3 = targetWindow.connect('notify::minimized', () => {
                if (!targetWindow.minimized)
                    this._destroyMinimizedPreview();
            });
            if (id3)
                this._minimizedPreviewGuards.push([targetWindow, id3]);
        } catch (_e) { /* ignore */ }

        this._minimizedPreviewFrame = frame;
        this._minimizedPreviewClone = clone;
        this._wireframeLayer.add_child(frame);
        frame.ease({
            opacity: 245,
            duration: 180,
            mode: Clutter.AnimationMode.EASE_OUT_QUAD,
        });
    }

    _createWireframeForWindow(actor, win) {
        if (!this._wireframeLayer || this._wireframeLayer.is_finalized?.())
            return null;
        const rect = win.get_frame_rect();
        if (rect.width <= 0 || rect.height <= 0)
            return null;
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
                return null;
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
        this._wireframes.set(actor, wire);
        return wire;
    }

    _destroyWireframeForActor(actor) {
        const wire = this._wireframes.get(actor);
        this._wireframes.delete(actor);
        if (wire && !wire.is_finalized?.()) {
            try {
                wire.remove_all_transitions();
                wire.destroy();
            } catch (_e) { /* ignore */ }
        }
    }

    _hideWindowActorForPeek(actor, win) {
        if (!actor || actor.is_finalized?.() || this._hiddenActors.has(actor))
            return;
        const prevOpacity = actor.opacity;
        let destroyId = 0;
        try {
            destroyId = actor.connect('destroy', () => {
                this._hiddenActors.delete(actor);
                this._destroyWireframeForActor(actor);
            });
        } catch (_e) {
            destroyId = 0;
        }
        this._hiddenActors.set(actor, { prevOpacity, destroyId });
        actor.remove_all_transitions();
        actor.ease({
            opacity: 0,
            duration: 180,
            mode: Clutter.AnimationMode.EASE_OUT_QUAD,
        });
        this._createWireframeForWindow(actor, win);
    }

    _restoreHiddenActorForPeek(actor, immediate = false) {
        const entry = this._hiddenActors.get(actor);
        if (!entry)
            return;
        this._hiddenActors.delete(actor);
        this._destroyWireframeForActor(actor);
        try {
            if (actor && !actor.is_finalized?.()) {
                if (entry?.destroyId) {
                    try {
                        actor.disconnect(entry.destroyId);
                    } catch (_e) {
                        // Ignore disconnect failure during teardown
                    }
                }
                const prevOpacity = typeof entry === 'number' ? entry : entry.prevOpacity;
                actor.remove_all_transitions();
                if (immediate) {
                    actor.opacity = prevOpacity;
                } else {
                    actor.ease({
                        opacity: prevOpacity,
                        duration: 150,
                        mode: Clutter.AnimationMode.EASE_OUT_QUAD,
                    });
                }
            }
        } catch (_e) {
            // Actor already destroyed while peeking
        }
    }

    /**
     * Trigger Aero Peek: either highlight one target window (targetWindow != null)
     * or peek straight to desktop (targetWindow == null, Show Desktop hover / Win+Space / Alt+Tab Desktop).
     * Diffs previous vs next target in-place to prevent 1-frame opaque window flashes on hover switch.
     */
    startAeroPeek(targetWindow = null, options = {}) {
        if (!this._settings.get_boolean('enable-aero-peek'))
            return;

        if (this._isPeeking && this._peekTargetWindow === targetWindow)
            return;

        const preserveDesktopFlag = this._desktopPeekActive && targetWindow === null;
        const wasPeeking = this._isPeeking;
        this._cancelPeekLeaveTimer();
        this._destroyMinimizedPreview();
        this._destroyTargetWindowPeekOverlay();
        this._isPeeking = true;
        this._desktopPeekActive = preserveDesktopFlag;
        this._peekTargetWindow = targetWindow;

        if (!this._wireframeLayer || this._wireframeLayer.is_finalized?.()) {
            this._wireframeLayer = new St.Widget({
                style_class: 'aero7-peek-wireframe-layer',
                reactive: false,
            });
            const belowSibling = options.belowActor ||
                (this._popupVisible ? this._popup : null) ||
                Main.layoutManager.panelBox;
            if (belowSibling && belowSibling.get_parent() === Main.uiGroup)
                Main.uiGroup.insert_child_below(this._wireframeLayer, belowSibling);
            else
                Main.uiGroup.add_child(this._wireframeLayer);
        }

        const nextTargetActor = targetWindow?.get_compositor_private?.() ?? null;
        if (wasPeeking && nextTargetActor && this._hiddenActors.has(nextTargetActor))
            this._restoreHiddenActorForPeek(nextTargetActor, false);

        const activeWs = global.workspace_manager.get_active_workspace();
        const actors = global.get_window_actors();

        for (const actor of actors) {
            if (!actor || actor.is_finalized?.())
                continue;
            const win = actor.meta_window;
            if (!win || win.minimized || win.skip_taskbar || win.is_below?.())
                continue;
            const type = win.get_window_type();
            if (type !== Meta.WindowType.NORMAL && type !== Meta.WindowType.DIALOG)
                continue;
            if (!win.located_on_workspace(activeWs))
                continue;
            if (targetWindow && win === targetWindow) {
                if (this._hiddenActors.has(actor))
                    this._restoreHiddenActorForPeek(actor, false);
                continue;
            }

            if (!this._hiddenActors.has(actor))
                this._hideWindowActorForPeek(actor, win);
        }

        // DWM-06: Render live target window clone (with glass backing) strictly ABOVE _wireframeLayer
        // so non-minimized peeked windows are never occluded by wireframes of overlapping windows.
        if (targetWindow && targetWindow.minimized) {
            try {
                this._showMinimizedWindowPreview(targetWindow);
            } catch (_e) {
                this._destroyMinimizedPreview();
            }
        } else if (targetWindow && !targetWindow.minimized) {
            try {
                this._showTargetWindowPeekOverlay(targetWindow);
            } catch (_e) {
                this._destroyTargetWindowPeekOverlay();
            }
        }
    }

    endAeroPeek(immediate = false) {
        this._cancelPeekTimer();
        this._cancelPeekLeaveTimer();
        this._destroyMinimizedPreview();
        this._destroyTargetWindowPeekOverlay();
        this._desktopPeekActive = false;
        if (!this._isPeeking)
            return;

        this._isPeeking = false;
        this._peekTargetWindow = null;

        for (const actor of [...this._hiddenActors.keys()])
            this._restoreHiddenActorForPeek(actor, immediate);
        this._hiddenActors.clear();
        this._wireframes.clear();

        if (this._wireframeLayer) {
            this._wireframeLayer.destroy();
            this._wireframeLayer = null;
        }
    }

    _scheduleAeroPeek(win) {
        this._cancelPeekTimer();
        this._cancelPeekLeaveTimer();
        this._peekTimeoutId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, WIN7_PEEK_DWELL_MS, () => {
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

    _schedulePeekLeaveEnd() {
        this._cancelPeekLeaveTimer();
        this._peekLeaveTimeoutId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, WIN7_PEEK_LEAVE_GRACE_MS, () => {
            this._peekLeaveTimeoutId = 0;
            if (!this._hoveredPeekCard && !this._desktopPeekActive)
                this.endAeroPeek();
            return GLib.SOURCE_REMOVE;
        });
    }

    _cancelPeekLeaveTimer() {
        if (this._peekLeaveTimeoutId) {
            GLib.Source.remove(this._peekLeaveTimeoutId);
            this._peekLeaveTimeoutId = 0;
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

    _hidePooledPopup() {
        this._clearPopupCards();
        this._popupVisible = false;
        if (this._glassBackdrop)
            this._glassBackdrop.setSuspended(true);
        if (this._popup && !this._popup.is_finalized?.()) {
            try {
                this._popup.remove_all_transitions();
                this._popup.hide();
            } catch (_e) {
                // Ignore
            }
        }
        this._currentApp = null;
        this._currentMonitor = null;
        this._currentMonitorIndex = -1;
        this._currentMetricsSignature = null;
        this._currentWindowCount = 0;
        this._currentListMode = false;
    }

    _destroyPooledPopup() {
        this._clearCloneGuards();
        this._popupVisible = false;
        this._pooledMetricsSig = null;
        this._popupRow = null;
        if (this._popup) {
            try {
                this._popup.remove_all_transitions();
                this._popup.destroy();
            } catch (_e) {
                // Ignore
            }
            this._popup = null;
            this._glassBackdrop = null;
        }
        this._currentApp = null;
        this._currentMonitor = null;
        this._currentMonitorIndex = -1;
        this._currentMetricsSignature = null;
        this._currentWindowCount = 0;
        this._currentListMode = false;
    }

    _destroyPopupOnly() {
        this._hidePooledPopup();
    }

    hideThumbnailsImmediate(immediate = false) {
        this._cancelHideTimer();
        this.endAeroPeek(immediate);
        this._hoveringPopup = false;
        this._hoveringTrigger = false;
        this._hidePooledPopup();
    }

    destroy() {
        closeWindowSystemMenu();
        this._cancelHideTimer();
        this._cancelPeekLeaveTimer();
        this._destroyMinimizedPreview();
        this._destroyTargetWindowPeekOverlay();
        this.endAeroPeek(true);
        this._hoveringPopup = false;
        this._hoveringTrigger = false;
        try {
            this._mpris?.destroy();
        } catch (_e) { /* ignore */ }
        this._mpris = null;
        this._destroyPooledPopup();
    }
}

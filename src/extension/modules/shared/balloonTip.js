// Aero7 Glass - Classic Windows 7 Notification Area Balloon Tip (TB-12)
// Pure Cairo St.DrawingArea speech-bubble background (rounded 5px pale vertical gradient
// #FFFFFF -> #F1F5FC, crisp 1px #767676 border, soft drop shadow, and pointed triangular tail)
// paired with .aero7-balloon-container / -title / -body / -close styling.

import Cairo from 'gi://cairo';
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {
    clampRectToMonitor,
    getMonitorMetrics,
} from '../displayMetrics.js';
import { resolveFlyoutMonitor } from './glassFlyoutBase.js';

const CORNER_RADIUS = 5;
const SHADOW_PAD_LEFT = 4;
const SHADOW_PAD_TOP = 3;
const SHADOW_PAD_RIGHT = 8;
const SHADOW_PAD_BOTTOM = 8;
const FADE_IN_MS = 140;
const FADE_OUT_MS = 220;
const DEFAULT_TIMEOUT_MS = 6000;
const MIN_RESUME_MS = 1200;
const MAX_BODY_CHARS = 240;

/**
 * Trace a single continuous closed path for a Windows 7 speech-bubble balloon
 * with either a downward ('down') or upward ('up') triangular pointer tail.
 */
function traceBalloonPath(cr, { x, y, w, h, r, tailH, tailLeftX, tailRightX, tipX, tailDir }) {
    const rad = Math.max(2, Math.min(r, w / 2 - 2, h / 2 - 2));
    const tLeft = Math.max(x + rad + 2, Math.min(tailLeftX, x + w - rad - 6));
    const tRight = Math.max(tLeft + 4, Math.min(tailRightX, x + w - rad - 2));
    const tTip = Math.max(x + rad, Math.min(tipX, x + w - rad));

    cr.newPath();
    cr.moveTo(x + rad, y);

    if (tailDir === 'up') {
        cr.lineTo(tLeft, y);
        cr.lineTo(tTip, y - tailH);
        cr.lineTo(tRight, y);
    }

    // Top-right corner
    cr.lineTo(x + w - rad, y);
    cr.arc(x + w - rad, y + rad, rad, -Math.PI / 2, 0);

    // Right edge & bottom-right corner
    cr.lineTo(x + w, y + h - rad);
    cr.arc(x + w - rad, y + h - rad, rad, 0, Math.PI / 2);

    if (tailDir === 'down') {
        cr.lineTo(tRight, y + h);
        cr.lineTo(tTip, y + h + tailH);
        cr.lineTo(tLeft, y + h);
    }

    // Bottom edge & bottom-left corner
    cr.lineTo(x + rad, y + h);
    cr.arc(x + rad, y + h - rad, rad, Math.PI / 2, Math.PI);

    // Left edge & top-left corner
    cr.lineTo(x, y + rad);
    cr.arc(x + rad, y + rad, rad, Math.PI, Math.PI * 1.5);
    cr.closePath();
}

/**
 * Paint authentic Windows 7 balloon tip: soft multi-pass drop shadow,
 * #FFFFFF -> #F1F5FC vertical gradient fill, subtle top white rim, and crisp 1px #767676 border.
 */
function drawWin7Balloon(cr, width, height, geom) {
    if (!geom || width <= 4 || height <= 4)
        return;

    const { bodyX, bodyY, bodyW, bodyH, tailH, tailLeftX, tailRightX, tipX, tailDir } = geom;

    // 1. Soft drop shadow beneath bubble + tail
    const shadowLayers = [
        { dx: 2.5, dy: 3.5, lw: 6.0, alpha: 0.035 },
        { dx: 2.0, dy: 3.0, lw: 4.0, alpha: 0.05 },
        { dx: 1.5, dy: 2.2, lw: 2.4, alpha: 0.07 },
        { dx: 1.0, dy: 1.5, lw: 1.2, alpha: 0.095 },
    ];
    for (const layer of shadowLayers) {
        cr.save();
        traceBalloonPath(cr, {
            x: bodyX + layer.dx,
            y: bodyY + layer.dy,
            w: bodyW,
            h: bodyH,
            r: CORNER_RADIUS,
            tailH,
            tailLeftX: tailLeftX + layer.dx,
            tailRightX: tailRightX + layer.dx,
            tipX: tipX + layer.dx,
            tailDir,
        });
        cr.setSourceRGBA(0.05, 0.08, 0.14, layer.alpha);
        cr.fillPreserve();
        cr.setLineWidth(layer.lw);
        cr.setLineJoin(Cairo.LineJoin.ROUND);
        cr.stroke();
        cr.restore();
    }

    // Half-pixel alignment for razor-sharp 1px #767676 stroke
    const px = Math.floor(bodyX) + 0.5;
    const py = Math.floor(bodyY) + 0.5;
    const pw = Math.max(20, Math.round(bodyW) - 1);
    const ph = Math.max(20, Math.round(bodyH) - 1);
    const alignedTailLeft = Math.round(tailLeftX) + 0.5;
    const alignedTailRight = Math.round(tailRightX) + 0.5;
    const alignedTip = Math.round(tipX) + 0.5;

    // 2. Continuous speech-bubble gradient fill (#FFFFFF -> #F1F5FC)
    const gradTop = tailDir === 'up' ? py - tailH : py;
    const gradBottom = tailDir === 'down' ? py + ph + tailH : py + ph;
    const grad = new Cairo.LinearGradient(0, gradTop, 0, gradBottom);
    grad.addColorStopRGBA(0.0, 1.0, 1.0, 1.0, 0.99);
    grad.addColorStopRGBA(0.55, 250 / 255, 252 / 255, 255 / 255, 0.99);
    grad.addColorStopRGBA(1.0, 241 / 255, 245 / 255, 252 / 255, 0.99);

    traceBalloonPath(cr, {
        x: px,
        y: py,
        w: pw,
        h: ph,
        r: CORNER_RADIUS,
        tailH,
        tailLeftX: alignedTailLeft,
        tailRightX: alignedTailRight,
        tipX: alignedTip,
        tailDir,
    });
    cr.setSource(grad);
    cr.fillPreserve();

    // 3. Subtle 1px inner top highlight along the bubble rim
    cr.save();
    cr.clip();
    cr.setSourceRGBA(1.0, 1.0, 1.0, 0.88);
    cr.setLineWidth(1.0);
    cr.moveTo(px + CORNER_RADIUS, py + 1.0);
    cr.lineTo(px + pw - CORNER_RADIUS, py + 1.0);
    cr.stroke();
    cr.restore();

    // 4. Crisp 1px #767676 Win7 outer border
    traceBalloonPath(cr, {
        x: px,
        y: py,
        w: pw,
        h: ph,
        r: CORNER_RADIUS,
        tailH,
        tailLeftX: alignedTailLeft,
        tailRightX: alignedTailRight,
        tipX: alignedTip,
        tailDir,
    });
    cr.setSourceRGBA(118 / 255, 118 / 255, 118 / 255, 1.0);
    cr.setLineWidth(1.0);
    cr.setLineJoin(Cairo.LineJoin.MITER);
    cr.setMiterLimit(4.0);
    cr.stroke();
}

export class AeroBalloonTipManager {
    constructor(settings) {
        this._settings = settings;
        this._anchorProvider = null;
        this._enabled = false;
        this._destroyed = false;

        this._container = null;
        this._bgCanvas = null;
        this._contentBox = null;
        this._closeBtn = null;
        this._balloonGeom = null;
        this._fadingActors = new Set();

        this._dismissTimerId = 0;
        this._remainingMs = DEFAULT_TIMEOUT_MS;
        this._timerStartedAtUs = 0;
        this._hovered = false;
        this._currentOnClick = null;

        this._signals = [];
        this._notifSettings = null;
        this._notifSettingsSigId = 0;
    }

    enable(anchorProvider = null) {
        this._destroyed = false;
        this._anchorProvider = anchorProvider;
        if (this._enabled)
            return;
        this._enabled = true;

        this._connectShellGuards();
        this._initDndMonitor();
    }

    setAnchorProvider(anchorProvider = null) {
        this._anchorProvider = anchorProvider;
        if (this._container && !this._destroyed)
            this._layoutCurrentBalloon();
    }

    _connectShellGuards() {
        const sub = (obj, sig, fn) => {
            if (!obj || typeof obj.connect !== 'function')
                return;
            try {
                this._signals.push([obj, obj.connect(sig, fn)]);
            } catch (_e) {
                // Signal may vary across shell revisions
            }
        };

        sub(Main.overview, 'showing', () => this.dismiss(true));
        sub(Main.sessionMode, 'updated', () => {
            if (this._isBlockedByShellState())
                this.dismiss(true);
        });
        sub(Main.layoutManager, 'monitors-changed', () => {
            if (this._container && !this._destroyed)
                this._layoutCurrentBalloon();
        });
    }

    _initDndMonitor() {
        try {
            const schemaSource = Gio.SettingsSchemaSource.get_default();
            if (schemaSource && schemaSource.lookup('org.gnome.desktop.notifications', true)) {
                this._notifSettings = new Gio.Settings({ schema_id: 'org.gnome.desktop.notifications' });
                this._notifSettingsSigId = this._notifSettings.connect('changed::show-banners', () => {
                    if (this._isDoNotDisturb())
                        this.dismiss(true);
                });
            }
        } catch (_e) {
            this._notifSettings = null;
        }
    }

    _hasSchemaKey(key) {
        try {
            const schema = this._settings?.settings_schema;
            if (schema && typeof schema.has_key === 'function')
                return schema.has_key(key);
            return Boolean(this._settings);
        } catch (_e) {
            return false;
        }
    }

    _isBalloonTipsEnabled() {
        if (!this._settings || !this._hasSchemaKey('enable-balloon-tips'))
            return true;
        try {
            return this._settings.get_boolean('enable-balloon-tips');
        } catch (_e) {
            return true;
        }
    }

    _getTaskbarPosition() {
        if (!this._settings || !this._hasSchemaKey('taskbar-position'))
            return 'bottom';
        try {
            return this._settings.get_string('taskbar-position') === 'top' ? 'top' : 'bottom';
        } catch (_e) {
            return 'bottom';
        }
    }

    _getTaskbarRows() {
        if (!this._settings || !this._hasSchemaKey('taskbar-rows'))
            return 1;
        try {
            const rows = this._settings.get_int('taskbar-rows');
            return Math.max(1, Math.min(3, rows || 1));
        } catch (_e) {
            return 1;
        }
    }

    _isDoNotDisturb() {
        if (!this._notifSettings)
            return false;
        try {
            return !this._notifSettings.get_boolean('show-banners');
        } catch (_e) {
            return false;
        }
    }

    _isBlockedByShellState() {
        if (Main.sessionMode?.isLocked || Main.sessionMode?.currentMode === 'unlock-dialog')
            return true;
        if (Main.screenShield?.locked)
            return true;
        if (Main.overview?.visible)
            return true;
        return false;
    }

    _resolveAnchorActor() {
        try {
            const actor = typeof this._anchorProvider === 'function'
                ? this._anchorProvider()
                : this._anchorProvider;
            if (actor && !actor.is_finalized?.() && actor.get_stage?.())
                return actor;
        } catch (_e) {
            // Fall through to monitor fallback
        }
        return null;
    }

    _clearDismissTimer() {
        if (this._dismissTimerId) {
            try {
                GLib.Source.remove(this._dismissTimerId);
            } catch (_e) {
                // Already removed
            }
            this._dismissTimerId = 0;
        }
        this._timerStartedAtUs = 0;
    }

    _startDismissTimer(durationMs) {
        this._clearDismissTimer();
        if (this._destroyed || !this._container)
            return;
        const ms = Math.max(250, Math.round(Number(durationMs) || DEFAULT_TIMEOUT_MS));
        this._remainingMs = ms;
        this._timerStartedAtUs = GLib.get_monotonic_time();
        this._dismissTimerId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
            this._dismissTimerId = 0;
            this._timerStartedAtUs = 0;
            if (!this._destroyed && !this._hovered)
                this.dismiss(false);
            return GLib.SOURCE_REMOVE;
        });
    }

    _pauseDismissTimer() {
        if (!this._dismissTimerId)
            return;
        const nowUs = GLib.get_monotonic_time();
        const elapsedMs = this._timerStartedAtUs > 0
            ? Math.max(0, Math.round((nowUs - this._timerStartedAtUs) / 1000))
            : 0;
        this._remainingMs = Math.max(MIN_RESUME_MS, this._remainingMs - elapsedMs);
        this._clearDismissTimer();
    }

    _resumeDismissTimer() {
        if (this._destroyed || !this._container || this._hovered)
            return;
        this._startDismissTimer(Math.max(MIN_RESUME_MS, this._remainingMs));
    }

    showBalloon({
        title = '',
        body = '',
        iconName = 'dialog-information-symbolic',
        timeoutMs = DEFAULT_TIMEOUT_MS,
        onClick = null,
        gicon = null,
    } = {}) {
        if (this._destroyed || !this._enabled)
            return false;
        if (!this._isBalloonTipsEnabled() || this._isDoNotDisturb() || this._isBlockedByShellState())
            return false;

        const safeTitle = String(title || '').replace(/\s+/g, ' ').trim();
        let safeBody = String(body || '').replace(/\s+/g, ' ').trim();
        if (!safeTitle && !safeBody)
            return false;
        if (safeBody.length > MAX_BODY_CHARS)
            safeBody = `${safeBody.slice(0, MAX_BODY_CHARS - 1).trimEnd()}…`;

        // Replace any visible balloon immediately so tooltips never stack awkwardly
        this.dismiss(true);

        const anchorActor = this._resolveAnchorActor();
        const monitor = resolveFlyoutMonitor(anchorActor, null);
        if (!monitor || !Main.uiGroup)
            return false;

        const metrics = getMonitorMetrics(monitor, this._settings);
        const iconPx = metrics.toIcon(Math.round(16 * metrics.density));

        this._hovered = false;
        this._currentOnClick = typeof onClick === 'function' ? onClick : null;

        const container = new St.Widget({
            style_class: 'aero7-balloon-container',
            reactive: true,
            track_hover: true,
            opacity: 0,
        });

        const bgCanvas = new St.DrawingArea({
            x: 0,
            y: 0,
            reactive: false,
        });
        bgCanvas.connect('repaint', (area) => {
            if (this._destroyed || !this._balloonGeom)
                return;
            const [cw, ch] = area.get_surface_size();
            if (cw <= 4 || ch <= 4)
                return;
            const cr = area.get_context();
            try {
                cr.setOperator(Cairo.Operator.CLEAR);
                cr.paint();
                cr.setOperator(Cairo.Operator.OVER);
                drawWin7Balloon(cr, cw, ch, this._balloonGeom);
            } finally {
                cr.$dispose();
            }
        });
        container.add_child(bgCanvas);

        const contentBox = new St.BoxLayout({
            orientation: Clutter.Orientation.VERTICAL,
            reactive: false,
        });

        const headerRow = new St.BoxLayout({
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });

        const iconOpts = {
            icon_size: iconPx,
            y_align: Clutter.ActorAlign.CENTER,
            style: 'margin-right: 8px;',
        };
        if (gicon)
            iconOpts.gicon = gicon;
        else
            iconOpts.icon_name = iconName || 'dialog-information-symbolic';
        const iconWidget = new St.Icon(iconOpts);
        headerRow.add_child(iconWidget);

        const titleLabel = new St.Label({
            style_class: 'aero7-balloon-title',
            text: safeTitle || safeBody,
            x_expand: true,
            y_align: Clutter.ActorAlign.CENTER,
        });
        titleLabel.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        headerRow.add_child(titleLabel);

        const closeBtn = new St.Button({
            style_class: 'aero7-balloon-close',
            label: '×',
            reactive: true,
            track_hover: true,
            can_focus: false,
            y_align: Clutter.ActorAlign.START,
            style: 'margin-left: 8px;',
        });
        closeBtn.connect('clicked', () => {
            this.dismiss(false);
        });
        headerRow.add_child(closeBtn);
        contentBox.add_child(headerRow);

        if (safeBody && safeTitle) {
            const bodyLabel = new St.Label({
                style_class: 'aero7-balloon-body',
                text: safeBody,
                x_expand: true,
                style: 'margin-top: 5px;',
            });
            bodyLabel.clutter_text.line_wrap = true;
            bodyLabel.clutter_text.line_wrap_mode = Pango.WrapMode.WORD_CHAR;
            bodyLabel.clutter_text.ellipsize = Pango.EllipsizeMode.NONE;
            contentBox.add_child(bodyLabel);
        }

        container.add_child(contentBox);

        container.connect('enter-event', () => {
            this._hovered = true;
            this._pauseDismissTimer();
            return Clutter.EVENT_PROPAGATE;
        });
        container.connect('leave-event', () => {
            this._hovered = false;
            this._resumeDismissTimer();
            return Clutter.EVENT_PROPAGATE;
        });
        container.connect('button-press-event', (_actor, event) => {
            // Let close button handle its own click cleanly
            let src = event.get_source?.();
            while (src) {
                if (src === closeBtn)
                    return Clutter.EVENT_PROPAGATE;
                src = src.get_parent?.();
            }

            const btn = event.get_button?.();
            if (btn === 3) {
                this.dismiss(false);
                return Clutter.EVENT_STOP;
            }
            if (btn === 1) {
                const cb = this._currentOnClick;
                this.dismiss(true);
                if (cb) {
                    try {
                        cb();
                    } catch (e) {
                        logError(e, '[Aero7-Glass] Balloon tip click handler failed');
                    }
                }
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });

        this._container = container;
        this._bgCanvas = bgCanvas;
        this._contentBox = contentBox;
        this._closeBtn = closeBtn;

        Main.uiGroup.add_child(container);
        this._layoutCurrentBalloon();

        container.ease({
            opacity: 255,
            duration: FADE_IN_MS,
            mode: Clutter.AnimationMode.EASE_OUT_QUAD,
        });

        const safeTimeout = Math.max(1000, Math.round(Number(timeoutMs) || DEFAULT_TIMEOUT_MS));
        this._startDismissTimer(safeTimeout);
        return true;
    }

    _layoutCurrentBalloon() {
        if (!this._container || !this._bgCanvas || !this._contentBox)
            return;

        const anchorActor = this._resolveAnchorActor();
        const monitor = resolveFlyoutMonitor(anchorActor, null);
        if (!monitor)
            return;

        const metrics = getMonitorMetrics(monitor, this._settings);
        const density = metrics.density || 1.0;
        const taskbarPos = this._getTaskbarPosition();
        const taskbarRows = this._getTaskbarRows();
        const barH = metrics.taskbarHeight * taskbarRows;

        const padX = metrics.toStage(Math.round(12 * density));
        const padY = metrics.toStage(Math.round(10 * density));
        const tailH = metrics.toStage(Math.round(15 * density));
        const tailW = metrics.toStage(Math.round(16 * density));

        const targetBodyW = metrics.toStage(Math.round(296 * density));
        const minBodyW = metrics.toStage(Math.round(220 * density));
        const maxBodyW = Math.max(minBodyW, monitor.width - SHADOW_PAD_LEFT - SHADOW_PAD_RIGHT - 24);
        const bodyW = Math.min(targetBodyW, maxBodyW);
        const innerW = Math.max(120, bodyW - padX * 2);

        this._contentBox.width = innerW;
        const [, natContentH] = this._contentBox.get_preferred_height(innerW);
        const minBodyH = metrics.toStage(Math.round(54 * density));
        const maxBodyH = Math.max(minBodyH, Math.round((monitor.height - barH) * 0.45));
        const bodyH = Math.max(minBodyH, Math.min(maxBodyH, Math.ceil(natContentH) + padY * 2));

        const tailDir = taskbarPos === 'top' ? 'up' : 'down';
        const bodyX = SHADOW_PAD_LEFT;
        const bodyY = tailDir === 'up' ? (SHADOW_PAD_TOP + tailH) : SHADOW_PAD_TOP;
        const canvasW = bodyW + SHADOW_PAD_LEFT + SHADOW_PAD_RIGHT;
        const canvasH = bodyH + tailH + SHADOW_PAD_TOP + SHADOW_PAD_BOTTOM;

        // Resolve anchor point on screen (defaults to tray right edge near Action Center)
        let anchorCenterX = monitor.x + monitor.width - metrics.toStage(Math.round(42 * density));
        let anchorEdgeY = tailDir === 'down'
            ? (monitor.y + monitor.height - barH)
            : (monitor.y + barH);

        if (anchorActor) {
            const [ax, ay] = anchorActor.get_transformed_position();
            const [aw, ah] = anchorActor.get_transformed_size();
            if (Number.isFinite(ax) && Number.isFinite(aw) && aw > 0)
                anchorCenterX = Math.round(ax + aw / 2);
            if (Number.isFinite(ay) && Number.isFinite(ah) && ah > 0)
                anchorEdgeY = tailDir === 'down' ? Math.round(ay) : Math.round(ay + ah);
        }

        // Align balloon so bottom-right tail tip lands directly above/below the tray anchor
        const defaultTailOffsetFromRight = metrics.toStage(Math.round(26 * density));
        const desiredTipLocalX = bodyX + bodyW - defaultTailOffsetFromRight;
        const rawX = Math.round(anchorCenterX - desiredTipLocalX);
        const rawY = tailDir === 'down'
            ? Math.round(anchorEdgeY - (bodyY + bodyH + tailH) + 2)
            : Math.round(anchorEdgeY - SHADOW_PAD_TOP - 2);

        const clamped = clampRectToMonitor(
            rawX,
            rawY,
            canvasW,
            canvasH,
            monitor,
            {
                top: tailDir === 'up' ? Math.max(0, barH - 4) : 0,
                right: 0,
                bottom: tailDir === 'down' ? Math.max(0, barH - 4) : 0,
                left: 0,
            },
            6
        );

        // Compute tail geometry relative to the clamped balloon canvas so it points accurately at anchorCenterX
        const minTipX = bodyX + CORNER_RADIUS + tailW + 4;
        const maxTipX = bodyX + bodyW - CORNER_RADIUS - 8;
        const rawTipLocalX = anchorCenterX - clamped.x;
        const tipX = Math.max(minTipX, Math.min(maxTipX, Math.round(rawTipLocalX)));

        // Classic Win7 right-angled tray speech tail (vertical side nearest the right edge)
        const pointRight = tipX >= (bodyX + bodyW * 0.45);
        const tailLeftX = pointRight ? (tipX - tailW) : tipX;
        const tailRightX = pointRight ? tipX : (tipX + tailW);

        this._balloonGeom = {
            bodyX,
            bodyY,
            bodyW,
            bodyH,
            tailH,
            tailLeftX,
            tailRightX,
            tipX,
            tailDir,
        };

        this._container.set_size(canvasW, canvasH);
        this._container.set_position(clamped.x, clamped.y);
        this._bgCanvas.set_size(canvasW, canvasH);
        this._contentBox.set_position(bodyX + padX, bodyY + padY);
        this._contentBox.set_size(innerW, Math.max(20, bodyH - padY * 2));
        this._bgCanvas.queue_repaint();
    }

    dismiss(immediate = false) {
        this._clearDismissTimer();
        this._hovered = false;
        this._currentOnClick = null;

        const actor = this._container;
        this._container = null;
        this._bgCanvas = null;
        this._contentBox = null;
        this._closeBtn = null;
        this._balloonGeom = null;

        if (immediate) {
            for (const fading of [...this._fadingActors]) {
                this._fadingActors.delete(fading);
                try {
                    fading.remove_all_transitions();
                    fading.destroy();
                } catch (_e) {
                    // Already destroyed
                }
            }
            if (actor) {
                try {
                    actor.remove_all_transitions();
                    actor.destroy();
                } catch (_e) {
                    // Already destroyed
                }
            }
            return;
        }

        if (!actor)
            return;

        this._fadingActors.add(actor);
        actor.reactive = false;
        try {
            actor.remove_all_transitions();
            actor.ease({
                opacity: 0,
                duration: FADE_OUT_MS,
                mode: Clutter.AnimationMode.EASE_OUT_QUAD,
                onStopped: () => {
                    this._fadingActors.delete(actor);
                    try {
                        if (!actor.is_finalized?.())
                            actor.destroy();
                    } catch (_e) {
                        // Already destroyed
                    }
                },
            });
        } catch (_e) {
            this._fadingActors.delete(actor);
            try { actor.destroy(); } catch (_e2) { /* ignore */ }
        }
    }

    updateSettings() {
        if (this._destroyed)
            return;
        if (!this._isBalloonTipsEnabled() || this._isDoNotDisturb()) {
            this.dismiss(true);
            return;
        }
        if (this._container)
            this._layoutCurrentBalloon();
    }

    destroy() {
        this._destroyed = true;
        this._enabled = false;
        this.dismiss(true);

        for (const [obj, id] of this._signals) {
            try { obj.disconnect(id); } catch (_e) { /* ignore */ }
        }
        this._signals = [];

        if (this._notifSettings && this._notifSettingsSigId) {
            try { this._notifSettings.disconnect(this._notifSettingsSigId); } catch (_e) { /* ignore */ }
            this._notifSettingsSigId = 0;
        }
        this._notifSettings = null;
        this._anchorProvider = null;
        this._settings = null;
    }
}

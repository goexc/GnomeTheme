import Cairo from 'cairo';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import PangoCairo from 'gi://PangoCairo';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const MAX_POINTS = 512;
const SAMPLE_INTERVAL_MS = 16; // ~60Hz
const FADE_DURATION_MS = 200;
const FADE_INTERVAL_MS = 16; // ~60fps
const MIN_POINT_DIST_SQ = 2.25; // 1.5px^2 jitter filter for smooth Bezier

const DEFAULT_COLOR = '#27D9F8';
const DEFAULT_BORDER_COLOR = '#FFFFFF';
const DEFAULT_UNRECOGNIZED_COLOR = '#667999';

function parseHexColor(hex, fallback = [0.153, 0.851, 0.973, 1.0]) {
    if (typeof hex !== 'string')
        return fallback;

    const clean = hex.trim().replace(/^#/, '');
    if (clean.length === 3) {
        const r = parseInt(clean[0] + clean[0], 16) / 255;
        const g = parseInt(clean[1] + clean[1], 16) / 255;
        const b = parseInt(clean[2] + clean[2], 16) / 255;
        if (!Number.isNaN(r) && !Number.isNaN(g) && !Number.isNaN(b))
            return [r, g, b, 1.0];
    } else if (clean.length === 6) {
        const r = parseInt(clean.slice(0, 2), 16) / 255;
        const g = parseInt(clean.slice(2, 4), 16) / 255;
        const b = parseInt(clean.slice(4, 6), 16) / 255;
        if (!Number.isNaN(r) && !Number.isNaN(g) && !Number.isNaN(b))
            return [r, g, b, 1.0];
    } else if (clean.length === 8) {
        const r = parseInt(clean.slice(0, 2), 16) / 255;
        const g = parseInt(clean.slice(2, 4), 16) / 255;
        const b = parseInt(clean.slice(4, 6), 16) / 255;
        const a = parseInt(clean.slice(6, 8), 16) / 255;
        if (!Number.isNaN(r) && !Number.isNaN(g) && !Number.isNaN(b) && !Number.isNaN(a))
            return [r, g, b, a];
    }
    return fallback;
}

function drawRoundedRectPath(cr, x, y, width, height, radius) {
    const r = Math.min(radius, width / 2, height / 2);
    cr.newSubPath();
    cr.arc(x + width - r, y + r, r, -Math.PI / 2, 0);
    cr.arc(x + width - r, y + height - r, r, 0, Math.PI / 2);
    cr.arc(x + r, y + height - r, r, Math.PI / 2, Math.PI);
    cr.arc(x + r, y + r, r, Math.PI, (3 * Math.PI) / 2);
    cr.closePath();
}

function findMonitorIndexForPoint(x, y) {
    const monitors = Main.layoutManager.monitors || [];
    for (let i = 0; i < monitors.length; i++) {
        const m = monitors[i];
        if (x >= m.x && x < m.x + m.width && y >= m.y && y < m.y + m.height)
            return i;
    }
    return Main.layoutManager.primaryIndex ?? 0;
}

/**
 * Compute overlay canvas geometry strictly sized to the active pointer monitor
 * rather than the full multi-monitor virtual bounding box (minimizing surface RAM on dual-4K).
 */
export function computeActiveMonitorGeometry(monitors, monitorIndex, primaryIndex = 0, fallbackW = 1920, fallbackH = 1080) {
    const list = Array.isArray(monitors) ? monitors : [];
    const mon = list[monitorIndex] ?? list[primaryIndex] ?? list[0] ?? null;
    if (mon && Number.isFinite(mon.width) && Number.isFinite(mon.height)) {
        return {
            x: mon.x || 0,
            y: mon.y || 0,
            width: Math.max(1, mon.width),
            height: Math.max(1, mon.height),
        };
    }
    return {
        x: 0,
        y: 0,
        width: Math.max(1, fallbackW || 1920),
        height: Math.max(1, fallbackH || 1080),
    };
}

export class TrailOverlay {
    constructor(onStrokeSample) {
        this._onStrokeSample = onStrokeSample;
        this._destroyed = false;

        this._originX = 0;
        this._originY = 0;
        this._width = 1;
        this._height = 1;

        this._active = false;
        this._activeMonitorIndex = 0;
        this._points = [];
        this._sampleTimerId = 0;
        this._fadeTimerId = 0;
        this._fadeStartUs = 0;
        this._flashAccent = false;

        this._options = this._defaultOptions();
        this._feedback = this._defaultFeedback();

        // Cached Pango layouts & font descriptions reused across 60Hz repaints
        this._primaryLayout = null;
        this._primaryLayoutKey = '';
        this._primaryMetrics = [0, 0];
        this._secondaryLayout = null;
        this._secondaryLayoutKey = '';
        this._secondaryMetrics = [0, 0];
        this._primaryFontBold = null;
        this._primaryFontMuted = null;
        this._secondaryFont = null;

        this._canvas = new St.DrawingArea({
            name: 'wgestures-trail-canvas',
            reactive: false,
            can_focus: false,
            visible: false,
        });
        this._repaintId = this._canvas.connect('repaint', area => this._onRepaint(area));

        Main.layoutManager.uiGroup.add_child(this._canvas);
        this._activeMonitorIndex = Main.layoutManager.primaryIndex ?? 0;
        this.updateGeometry(this._activeMonitorIndex);
    }

    _defaultOptions() {
        return {
            color: DEFAULT_COLOR,
            border_color: DEFAULT_BORDER_COLOR,
            width: 4.0,
            border_width: 2.0,
            shadow_width: 4.0,
            show_path: true,
            show_label: true,
            fade_out: true,
        };
    }

    _defaultFeedback() {
        return {
            color: DEFAULT_COLOR,
            label: '',
            mnemonic: '',
            recognized: false,
            status_text: '',
            accent_color: DEFAULT_COLOR,
        };
    }

    isActive() {
        return this._active;
    }

    updateGeometry(monitorIndex = this._activeMonitorIndex) {
        if (this._destroyed || !this._canvas)
            return;

        const monitors = Main.layoutManager.monitors || [];
        const primaryIdx = Main.layoutManager.primaryIndex ?? 0;
        const geom = computeActiveMonitorGeometry(
            monitors,
            monitorIndex,
            primaryIdx,
            global.stage.width || 1920,
            global.stage.height || 1080
        );

        const changed = geom.x !== this._originX ||
            geom.y !== this._originY ||
            geom.width !== this._width ||
            geom.height !== this._height;

        this._originX = geom.x;
        this._originY = geom.y;
        this._width = geom.width;
        this._height = geom.height;

        if (changed) {
            this._canvas.set_position(this._originX, this._originY);
            this._canvas.set_size(this._width, this._height);
        }
    }

    beginTrail(optionsJson) {
        if (this._destroyed || !this._canvas)
            return false;

        this._stopFadeTimer();
        this._stopSampleTimer();

        let parsed = {};
        if (typeof optionsJson === 'string' && optionsJson.trim().length > 0) {
            try {
                parsed = JSON.parse(optionsJson) || {};
            } catch (e) {
                console.error(`[wgestures-shell] Invalid BeginTrail options JSON: ${e}`);
                parsed = {};
            }
        }

        const base = this._defaultOptions();
        const strokeWidth = Number(parsed.width ?? parsed.path_width ?? base.width);
        const borderWidth = Number(parsed.border_width ?? parsed.path_border_width ?? base.border_width);
        const shadowWidth = Number(parsed.shadow_width ?? parsed.path_shadow_width ?? base.shadow_width);

        this._options = {
            color: typeof parsed.color === 'string' && parsed.color ? parsed.color : base.color,
            border_color: typeof parsed.border_color === 'string' && parsed.border_color
                ? parsed.border_color
                : base.border_color,
            width: Number.isFinite(strokeWidth) && strokeWidth > 0 ? strokeWidth : base.width,
            border_width: Number.isFinite(borderWidth) && borderWidth >= 0 ? borderWidth : base.border_width,
            shadow_width: Number.isFinite(shadowWidth) && shadowWidth >= 0 ? shadowWidth : base.shadow_width,
            show_path: parsed.show_path !== undefined ? Boolean(parsed.show_path) : base.show_path,
            show_label: parsed.show_label !== undefined
                ? Boolean(parsed.show_label)
                : (parsed.show_command_name !== undefined ? Boolean(parsed.show_command_name) : base.show_label),
            fade_out: parsed.fade_out !== undefined ? Boolean(parsed.fade_out) : base.fade_out,
        };

        this._feedback = {
            color: this._options.color,
            label: '',
            mnemonic: '',
            recognized: false,
            status_text: '',
            accent_color: this._options.color,
        };
        this._flashAccent = false;

        const [px, py] = global.get_pointer();
        const startX = Number.isFinite(Number(parsed.start_x)) ? Number(parsed.start_x) : px;
        const startY = Number.isFinite(Number(parsed.start_y)) ? Number(parsed.start_y) : py;

        this._activeMonitorIndex = findMonitorIndexForPoint(startX, startY);
        this._points = [{x: startX, y: startY}];
        this._active = true;

        this.updateGeometry(this._activeMonitorIndex);
        Main.layoutManager.uiGroup.set_child_above_sibling(this._canvas, null);
        this._canvas.opacity = 255;
        this._canvas.visible = true;
        this._canvas.queue_repaint();

        // Emit immediate initial stroke coordinate and begin ~60Hz sampling.
        this._onStrokeSample?.(startX, startY, Date.now());
        this._sampleTimerId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, SAMPLE_INTERVAL_MS, () => {
            if (this._destroyed || !this._active) {
                this._sampleTimerId = 0;
                return GLib.SOURCE_REMOVE;
            }
            this._samplePointer();
            return GLib.SOURCE_CONTINUE;
        });

        return true;
    }

    setTrailFeedback(feedbackJson) {
        if (this._destroyed || !this._canvas)
            return false;

        let parsed = {};
        if (typeof feedbackJson === 'string' && feedbackJson.trim().length > 0) {
            try {
                parsed = JSON.parse(feedbackJson) || {};
            } catch (e) {
                console.error(`[wgestures-shell] Invalid SetTrailFeedback JSON: ${e}`);
                return false;
            }
        }

        if (typeof parsed.color === 'string' && parsed.color.length > 0)
            this._feedback.color = parsed.color;
        if (parsed.label !== undefined)
            this._feedback.label = String(parsed.label ?? '');
        if (parsed.mnemonic !== undefined)
            this._feedback.mnemonic = String(parsed.mnemonic ?? '');
        if (parsed.recognized !== undefined)
            this._feedback.recognized = Boolean(parsed.recognized);
        if (parsed.status_text !== undefined)
            this._feedback.status_text = String(parsed.status_text ?? '');
        if (typeof parsed.accent_color === 'string' && parsed.accent_color.length > 0)
            this._feedback.accent_color = parsed.accent_color;

        if (!this._feedback.color) {
            this._feedback.color = this._feedback.recognized
                ? this._options.color
                : DEFAULT_UNRECOGNIZED_COLOR;
        }

        if (this._canvas.visible)
            this._canvas.queue_repaint();

        return true;
    }

    endTrail(fadeOut, flashAccent) {
        if (this._destroyed || !this._canvas)
            return false;

        this._active = false;
        this._stopSampleTimer();
        this._stopFadeTimer();

        if (!this._canvas.visible) {
            this._clearState();
            return true;
        }

        if (flashAccent) {
            this._flashAccent = true;
            this._canvas.queue_repaint();
        }

        if (fadeOut) {
            this._fadeStartUs = GLib.get_monotonic_time();
            this._fadeTimerId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, FADE_INTERVAL_MS, () => {
                if (this._destroyed || !this._canvas) {
                    this._fadeTimerId = 0;
                    return GLib.SOURCE_REMOVE;
                }

                const elapsedMs = (GLib.get_monotonic_time() - this._fadeStartUs) / 1000;
                const progress = Math.min(1.0, elapsedMs / FADE_DURATION_MS);
                // Smooth ease-out curve for crisp visual decay.
                const eased = 1.0 - Math.pow(1.0 - progress, 2);
                const alpha = Math.max(0, Math.round(255 * (1.0 - eased)));
                this._canvas.opacity = alpha;

                if (progress >= 1.0) {
                    this._fadeTimerId = 0;
                    this._hideAndClear();
                    return GLib.SOURCE_REMOVE;
                }
                return GLib.SOURCE_CONTINUE;
            });
        } else {
            this._hideAndClear();
        }

        return true;
    }

    _samplePointer() {
        const [x, y] = global.get_pointer();
        const tsMs = Date.now();

        this._onStrokeSample?.(x, y, tsMs);

        // Follow pointer seamlessly if a stroke crosses onto another monitor while staying single-monitor sized.
        const monIdx = findMonitorIndexForPoint(x, y);
        if (monIdx !== this._activeMonitorIndex) {
            this._activeMonitorIndex = monIdx;
            this.updateGeometry(monIdx);
        }

        const len = this._points.length;
        if (len === 0) {
            this._points.push({x, y});
            this._canvas?.queue_repaint();
            return;
        }

        const last = this._points[len - 1];
        const dx = x - last.x;
        const dy = y - last.y;
        if ((dx * dx + dy * dy) < MIN_POINT_DIST_SQ)
            return;

        if (len >= MAX_POINTS) {
            // Preserve overall stroke shape while strictly enforcing the 512-point cap:
            // decimate the oldest half by keeping every 2nd point.
            const half = Math.floor(MAX_POINTS / 2);
            const thinned = [];
            for (let i = 0; i < half; i += 2)
                thinned.push(this._points[i]);
            for (let i = half; i < len; i++)
                thinned.push(this._points[i]);
            this._points = thinned;
        }

        this._points.push({x, y});
        if (this._options.show_path)
            this._canvas?.queue_repaint();
    }

    _hideAndClear() {
        if (this._canvas) {
            this._canvas.visible = false;
            this._canvas.opacity = 255;
        }
        this._clearState();
    }

    _clearState() {
        this._points = [];
        this._feedback = this._defaultFeedback();
        this._flashAccent = false;
    }

    _stopSampleTimer() {
        if (this._sampleTimerId) {
            GLib.Source.remove(this._sampleTimerId);
            this._sampleTimerId = 0;
        }
    }

    _stopFadeTimer() {
        if (this._fadeTimerId) {
            GLib.Source.remove(this._fadeTimerId);
            this._fadeTimerId = 0;
        }
    }

    _onRepaint(area) {
        const cr = area.get_context();
        try {
            const [surfW, surfH] = area.get_surface_size();
            const scaleX = this._width > 0 ? surfW / this._width : 1.0;
            const scaleY = this._height > 0 ? surfH / this._height : 1.0;

            cr.save();
            cr.setOperator(Cairo.Operator.CLEAR);
            cr.paint();
            cr.setOperator(Cairo.Operator.OVER);
            cr.scale(scaleX, scaleY);

            if (this._options.show_path && this._points.length > 0)
                this._drawTrailPath(cr);

            if (this._options.show_label)
                this._drawHudCapsule(cr);

            cr.restore();
        } catch (e) {
            console.error(`[wgestures-shell] TrailOverlay repaint error: ${e}`);
        } finally {
            cr.$dispose();
        }
    }

    _buildSmoothPath(cr) {
        const pts = this._points;
        const count = pts.length;
        const ox = this._originX;
        const oy = this._originY;

        if (count === 0)
            return;

        if (count === 1) {
            const x = pts[0].x - ox;
            const y = pts[0].y - oy;
            cr.moveTo(x, y);
            cr.lineTo(x + 0.01, y);
            return;
        }

        if (count === 2) {
            cr.moveTo(pts[0].x - ox, pts[0].y - oy);
            cr.lineTo(pts[1].x - ox, pts[1].y - oy);
            return;
        }

        // Quadratic Bezier smoothing through midpoints, converted to exact Cairo cubic curveTo.
        let prevX = pts[0].x - ox;
        let prevY = pts[0].y - oy;
        cr.moveTo(prevX, prevY);

        for (let i = 1; i < count - 1; i++) {
            const ctrlX = pts[i].x - ox;
            const ctrlY = pts[i].y - oy;
            const midX = ((pts[i].x + pts[i + 1].x) * 0.5) - ox;
            const midY = ((pts[i].y + pts[i + 1].y) * 0.5) - oy;

            const cp1X = prevX + (2 / 3) * (ctrlX - prevX);
            const cp1Y = prevY + (2 / 3) * (ctrlY - prevY);
            const cp2X = midX + (2 / 3) * (ctrlX - midX);
            const cp2Y = midY + (2 / 3) * (ctrlY - midY);

            cr.curveTo(cp1X, cp1Y, cp2X, cp2Y, midX, midY);
            prevX = midX;
            prevY = midY;
        }

        const last = pts[count - 1];
        cr.lineTo(last.x - ox, last.y - oy);
    }

    _drawTrailPath(cr) {
        const pathW = this._options.width;
        const borderW = this._options.border_width;
        const shadowW = this._options.shadow_width;

        const borderRgba = parseHexColor(this._options.border_color, [1, 1, 1, 1]);
        const strokeHex = this._flashAccent
            ? (this._feedback.accent_color || this._feedback.color || this._options.color)
            : (this._feedback.color || this._options.color);
        const strokeRgba = parseHexColor(strokeHex);

        cr.setLineCap(Cairo.LineCap.ROUND);
        cr.setLineJoin(Cairo.LineJoin.ROUND);

        // Build the smooth Bezier path ONCE per frame and reuse via strokePreserve() across all passes.
        this._buildSmoothPath(cr);

        // Layer 1: Soft outer shadow / glow beneath the border
        if (shadowW > 0) {
            cr.setSourceRGBA(0, 0, 0, 0.28);
            cr.setLineWidth(pathW + (2 * borderW) + shadowW);
            cr.strokePreserve();
        }

        // Layer 2: Crisp white border (#FFFFFF)
        if (borderW > 0) {
            cr.setSourceRGBA(borderRgba[0], borderRgba[1], borderRgba[2], borderRgba[3]);
            cr.setLineWidth(pathW + (2 * borderW));
            cr.strokePreserve();
        }

        // Layer 3: Colored main core stroke (consumes path)
        cr.setSourceRGBA(strokeRgba[0], strokeRgba[1], strokeRgba[2], strokeRgba[3]);
        cr.setLineWidth(pathW);
        cr.stroke();
    }

    _getOrUpdatePrimaryLayout(cr, text, isMuted, maxTextWidth) {
        if (!this._primaryFontBold)
            this._primaryFontBold = Pango.FontDescription.from_string('Sans Bold 17');
        if (!this._primaryFontMuted)
            this._primaryFontMuted = Pango.FontDescription.from_string('Sans Bold 14');

        if (!this._primaryLayout) {
            this._primaryLayout = PangoCairo.create_layout(cr);
            this._primaryLayout.set_ellipsize(Pango.EllipsizeMode.END);
            this._primaryLayoutKey = '';
        } else {
            PangoCairo.update_layout(cr, this._primaryLayout);
        }

        const key = `${isMuted ? 1 : 0}|${maxTextWidth}|${text}`;
        if (key !== this._primaryLayoutKey) {
            this._primaryLayout.set_font_description(isMuted ? this._primaryFontMuted : this._primaryFontBold);
            this._primaryLayout.set_width(maxTextWidth * Pango.SCALE);
            this._primaryLayout.set_text(text, -1);
            this._primaryMetrics = this._primaryLayout.get_pixel_size();
            this._primaryLayoutKey = key;
        }
        return [this._primaryLayout, this._primaryMetrics[0], this._primaryMetrics[1]];
    }

    _getOrUpdateSecondaryLayout(cr, text, maxTextWidth) {
        if (!this._secondaryFont)
            this._secondaryFont = Pango.FontDescription.from_string('Sans 12');

        if (!this._secondaryLayout) {
            this._secondaryLayout = PangoCairo.create_layout(cr);
            this._secondaryLayout.set_ellipsize(Pango.EllipsizeMode.END);
            this._secondaryLayout.set_font_description(this._secondaryFont);
            this._secondaryLayoutKey = '';
        } else {
            PangoCairo.update_layout(cr, this._secondaryLayout);
        }

        const key = `${maxTextWidth}|${text}`;
        if (key !== this._secondaryLayoutKey) {
            this._secondaryLayout.set_width(maxTextWidth * Pango.SCALE);
            this._secondaryLayout.set_text(text, -1);
            this._secondaryMetrics = this._secondaryLayout.get_pixel_size();
            this._secondaryLayoutKey = key;
        }
        return [this._secondaryLayout, this._secondaryMetrics[0], this._secondaryMetrics[1]];
    }

    _drawHudCapsule(cr) {
        const label = this._feedback.label.trim();
        const mnemonic = this._feedback.mnemonic.trim();
        const statusText = this._feedback.status_text.trim();
        const recognized = this._feedback.recognized;

        let primaryText = '';
        let secondaryText = '';
        let primaryIsMuted = false;

        if (recognized && label.length > 0) {
            primaryText = label;
            if (statusText.length > 0 && mnemonic.length > 0)
                secondaryText = `${statusText}   ${mnemonic}`;
            else if (statusText.length > 0)
                secondaryText = statusText;
            else
                secondaryText = mnemonic;
        } else if (statusText.length > 0) {
            primaryText = statusText;
            secondaryText = mnemonic;
        } else if (mnemonic.length > 0) {
            primaryText = mnemonic;
            primaryIsMuted = true;
        } else if (label.length > 0) {
            primaryText = label;
            primaryIsMuted = !recognized;
        } else {
            return;
        }

        const monitors = Main.layoutManager.monitors || [];
        const mon = monitors[this._activeMonitorIndex] ||
            Main.layoutManager.primaryMonitor ||
            {x: this._originX, y: this._originY, width: this._width, height: this._height};

        const maxTextWidth = Math.max(200, Math.floor(mon.width * 0.65));

        const [primaryLayout, primW, primH] = this._getOrUpdatePrimaryLayout(
            cr, primaryText, primaryIsMuted, maxTextWidth
        );

        let secondaryLayout = null;
        let secW = 0;
        let secH = 0;
        const rowGap = secondaryText.length > 0 ? 4 : 0;

        if (secondaryText.length > 0) {
            [secondaryLayout, secW, secH] = this._getOrUpdateSecondaryLayout(
                cr, secondaryText, maxTextWidth
            );
        }

        const padX = 22;
        const padY = 12;
        const contentW = Math.max(primW, secW, 72);
        const contentH = primH + rowGap + secH;
        const boxW = contentW + padX * 2;
        const boxH = contentH + padY * 2;

        const centerX = mon.x + mon.width * 0.5 - this._originX;
        const centerY = mon.y + mon.height * 0.62 - this._originY;
        const boxX = Math.round(centerX - boxW / 2);
        const boxY = Math.round(centerY - boxH / 2);
        const radius = 8;

        const accentRgba = parseHexColor(
            this._feedback.accent_color || this._feedback.color || this._options.color
        );

        // Subtle multi-step drop shadow behind the capsule
        drawRoundedRectPath(cr, boxX - 2, boxY + 4, boxW + 4, boxH + 2, radius + 2);
        cr.setSourceRGBA(0, 0, 0, 0.14);
        cr.fill();

        drawRoundedRectPath(cr, boxX, boxY + 2, boxW, boxH, radius);
        cr.setSourceRGBA(0, 0, 0, 0.24);
        cr.fill();

        // Dark translucent pill background: rgba(32, 36, 42, 0.84)
        drawRoundedRectPath(cr, boxX, boxY, boxW, boxH, radius);
        cr.setSourceRGBA(32 / 255, 36 / 255, 42 / 255, 0.84);
        cr.fill();

        // Crisp 1px subtle border (highlighted on recognized flash)
        drawRoundedRectPath(cr, boxX + 0.5, boxY + 0.5, boxW - 1, boxH - 1, radius);
        if (this._flashAccent && recognized)
            cr.setSourceRGBA(accentRgba[0], accentRgba[1], accentRgba[2], 0.85);
        else if (recognized)
            cr.setSourceRGBA(accentRgba[0], accentRgba[1], accentRgba[2], 0.40);
        else
            cr.setSourceRGBA(1, 1, 1, 0.14);
        cr.setLineWidth(1.0);
        cr.stroke();

        // Left vertical accent pill bar when recognized
        if (recognized) {
            drawRoundedRectPath(cr, boxX + 6, boxY + 9, 3, Math.max(12, boxH - 18), 1.5);
            cr.setSourceRGBA(accentRgba[0], accentRgba[1], accentRgba[2], 0.95);
            cr.fill();
        }

        // Primary text (command name, status, or unrecognized mnemonic)
        const primDrawX = Math.round(boxX + (boxW - primW) / 2);
        const primDrawY = Math.round(boxY + padY);
        cr.moveTo(primDrawX, primDrawY);
        if (this._flashAccent && recognized)
            cr.setSourceRGBA(accentRgba[0], accentRgba[1], accentRgba[2], 1.0);
        else if (primaryIsMuted)
            cr.setSourceRGBA(0.72, 0.77, 0.83, 0.95);
        else
            cr.setSourceRGBA(1.0, 1.0, 1.0, 0.98);
        PangoCairo.show_layout(cr, primaryLayout);

        // Secondary text (mnemonic / live status such as volume %)
        if (secondaryLayout) {
            const secDrawX = Math.round(boxX + (boxW - secW) / 2);
            const secDrawY = Math.round(primDrawY + primH + rowGap);
            cr.moveTo(secDrawX, secDrawY);
            if (statusText.length > 0 && recognized)
                cr.setSourceRGBA(accentRgba[0], accentRgba[1], accentRgba[2], 0.95);
            else
                cr.setSourceRGBA(0.76, 0.82, 0.89, 0.90);
            PangoCairo.show_layout(cr, secondaryLayout);
        }
    }

    destroy() {
        this._destroyed = true;
        this._active = false;
        this._stopSampleTimer();
        this._stopFadeTimer();

        if (this._canvas) {
            if (this._repaintId) {
                this._canvas.disconnect(this._repaintId);
                this._repaintId = 0;
            }
            if (this._canvas.get_parent())
                this._canvas.get_parent().remove_child(this._canvas);
            this._canvas.destroy();
            this._canvas = null;
        }

        this._primaryLayout = null;
        this._primaryLayoutKey = '';
        this._secondaryLayout = null;
        this._secondaryLayoutKey = '';
        this._primaryFontBold = null;
        this._primaryFontMuted = null;
        this._secondaryFont = null;

        this._points = [];
        this._onStrokeSample = null;
    }
}

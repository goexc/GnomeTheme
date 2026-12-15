// Aero7 Glass - Windows 7 Win+P Frosted Glass Display Switch Flyout (DWM-09)
// 1:1 visual parity with Windows 7 Ultimate SP1 DisplaySwitchUIWnd (882x186 px @ 125%,
// 706x149 px @ 96 DPI), centered horizontally at ~42% screen height on primary monitor.
// Features:
// - Outer frosted Aero Glass shell via createGlassBackdrop (.aero7-winp-shell)
// - Crisp white inner tray (.aero7-winp-inner) with 4 equal-width mode cards:
//   Computer only, Duplicate, Extend, Projector only
// - Pure Cairo St.DrawingArea Win7 laptop/dual-monitor/projector illustrations
// - Real async Mutter org.gnome.Mutter.DisplayConfig D-Bus integration
//   (GetCurrentState / ApplyMonitorsConfig) with safe single-monitor no-op & hint
// - Full keyboard & pointer modal interaction with balanced Main.pushModal / Main.popModal
//   and zero-leak teardown on close() / destroy()

import Cairo from 'gi://cairo';
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Graphene from 'gi://Graphene';
import Meta from 'gi://Meta';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {
    clampRectToMonitor,
    getMonitorMetrics,
    getMonitorWorkArea,
    getWorkAreaInsets,
} from './displayMetrics.js';
import { createGlassBackdrop } from './glassShader.js';
import { getThemeLang, t } from './i18n.js';

const DBUS_DISPLAY_NAME = 'org.gnome.Mutter.DisplayConfig';
const DBUS_DISPLAY_PATH = '/org/gnome/Mutter/DisplayConfig';
const DBUS_DISPLAY_IFACE = 'org.gnome.Mutter.DisplayConfig';
const DBUS_TIMEOUT_MS = 2500;

export const APPLY_METHOD_TEMPORARY = 1;
export const APPLY_METHOD_PERSISTENT = 2;

// Windows 7 Ultimate SP1 DisplaySwitchUIWnd oracle dimensions:
// 705.6 x 148.8 @ 1.00 -> 706 x 149 px; @ 1.25 -> 882 x 186 px (top=603/1440 = 0.41875).
const BASE_WIDTH_96DPI = 705.6;
const BASE_HEIGHT_96DPI = 148.8;
const VERTICAL_TOP_RATIO = 603 / 1440;
const FRAME_PAD_96DPI = 8.0;
const ICON_WIDTH_96DPI = 104;
const ICON_HEIGHT_96DPI = 64;

const OPEN_ANIM_MS = 80;
const CLOSE_ANIM_MS = 75;
const SHORTCUT_DEBOUNCE_US = 60000;

export const DISPLAY_MODES = Object.freeze([
    Object.freeze({ id: 'pc-only', labelKey: 'winp.pcOnly' }),
    Object.freeze({ id: 'duplicate', labelKey: 'winp.duplicate' }),
    Object.freeze({ id: 'extend', labelKey: 'winp.extend' }),
    Object.freeze({ id: 'projector-only', labelKey: 'winp.projectorOnly' }),
]);

const BUILTIN_CONNECTOR_RE = /^(eDP|LVDS|DSI)/i;

// ============================================================================
// Pure Geometry & Mutter DisplayConfig Helpers (Unit-Testable Headlessly)
// ============================================================================

/**
 * Compute Win7 DisplaySwitchUIWnd outer panel geometry for a monitor and metrics.
 * At density=1.25, stageScale=1 on 2560x1440 -> 882x186 px at (839, 603).
 * At density=1.00, stageScale=1 -> 706x149 px.
 */
export function computeFlyoutGeometry(monitor, metrics) {
    const mon = monitor || { x: 0, y: 0, width: 1920, height: 1080 };
    const density = Number.isFinite(metrics?.density) && metrics.density > 0 ? metrics.density : 1.25;
    const stageScale = Number.isFinite(metrics?.stageScale) && metrics.stageScale > 0 ? metrics.stageScale : 1;

    const width = Math.max(320, Math.round(BASE_WIDTH_96DPI * density * stageScale));
    const height = Math.max(120, Math.round(BASE_HEIGHT_96DPI * density * stageScale));
    const framePad = Math.max(4, Math.round(FRAME_PAD_96DPI * density * stageScale));
    const iconWidth = Math.max(64, Math.round(ICON_WIDTH_96DPI * density * stageScale));
    const iconHeight = Math.max(40, Math.round(ICON_HEIGHT_96DPI * density * stageScale));
    const margin = Math.max(8, Math.round(12 * stageScale));

    const x = Math.round(mon.x + (mon.width - width) / 2);
    const y = Math.round(mon.y + mon.height * VERTICAL_TOP_RATIO);

    return { width, height, framePad, iconWidth, iconHeight, margin, x, y };
}

function _isBuiltinMonitor(connector, props) {
    if (props && typeof props === 'object' && props['is-builtin'] === true)
        return true;
    return BUILTIN_CONNECTOR_RE.test(String(connector || ''));
}

/**
 * Parse unpacked tuple from `org.gnome.Mutter.DisplayConfig.GetCurrentState()`.
 * Input shape: [serial, rawMonitors, rawLogicalMonitors, properties]
 */
export function parseDisplayConfigState(unpacked) {
    if (!Array.isArray(unpacked) || unpacked.length < 3)
        return null;

    const serial = (Number(unpacked[0]) || 0) >>> 0;
    const rawMonitors = Array.isArray(unpacked[1]) ? unpacked[1] : [];
    const rawLogical = Array.isArray(unpacked[2]) ? unpacked[2] : [];
    const properties = (unpacked[3] && typeof unpacked[3] === 'object') ? unpacked[3] : {};

    const monitors = [];
    for (const mon of rawMonitors) {
        if (!Array.isArray(mon) || mon.length < 2)
            continue;
        const spec = Array.isArray(mon[0]) ? mon[0] : [];
        const rawModes = Array.isArray(mon[1]) ? mon[1] : [];
        const props = (mon[2] && typeof mon[2] === 'object') ? mon[2] : {};

        const connector = String(spec[0] || '');
        if (!connector)
            continue;

        const modes = [];
        for (const m of rawModes) {
            if (!Array.isArray(m) || m.length < 4)
                continue;
            const modeProps = (m[6] && typeof m[6] === 'object') ? m[6] : {};
            const supportedScales = Array.isArray(m[5])
                ? m[5].map(Number).filter(s => Number.isFinite(s) && s > 0)
                : [1.0];
            modes.push({
                id: String(m[0] || ''),
                width: Math.max(1, Number(m[1]) || 0),
                height: Math.max(1, Number(m[2]) || 0),
                refreshRate: Number(m[3]) || 60.0,
                preferredScale: (Number.isFinite(Number(m[4])) && Number(m[4]) > 0) ? Number(m[4]) : 1.0,
                supportedScales: supportedScales.length > 0 ? supportedScales : [1.0],
                isCurrent: Boolean(modeProps['is-current']),
                isPreferred: Boolean(modeProps['is-preferred']),
            });
        }

        monitors.push({
            connector,
            vendor: String(spec[1] || ''),
            product: String(spec[2] || ''),
            serial: String(spec[3] || ''),
            displayName: String(props['display-name'] || connector),
            isBuiltin: _isBuiltinMonitor(connector, props),
            modes,
        });
    }

    const logicalMonitors = [];
    for (const lm of rawLogical) {
        if (!Array.isArray(lm) || lm.length < 6)
            continue;
        const lmMons = Array.isArray(lm[5])
            ? lm[5].map(s => (Array.isArray(s) ? String(s[0] || '') : String(s || ''))).filter(Boolean)
            : [];
        logicalMonitors.push({
            x: Math.round(Number(lm[0]) || 0),
            y: Math.round(Number(lm[1]) || 0),
            scale: (Number.isFinite(Number(lm[2])) && Number(lm[2]) > 0) ? Number(lm[2]) : 1.0,
            transform: (Number(lm[3]) || 0) >>> 0,
            primary: Boolean(lm[4]),
            connectors: lmMons,
        });
    }

    const layoutMode = Number(properties['layout-mode']) || 1;
    const supportsMirroring = properties['supports-mirroring'] !== false;

    return {
        serial,
        monitors,
        logicalMonitors,
        layoutMode,
        supportsMirroring,
    };
}

function _selectPrimaryAndExternals(state) {
    const monitors = state?.monitors || [];
    if (monitors.length === 0)
        return { pcMonitor: null, externals: [] };

    // 1. Prefer built-in laptop panel (is-builtin / eDP / LVDS / DSI)
    let pcMonitor = monitors.find(m => m.isBuiltin) || null;

    // 2. Otherwise prefer currently primary logical monitor
    if (!pcMonitor) {
        const primaryLm = (state.logicalMonitors || []).find(lm => lm.primary && lm.connectors.length > 0);
        if (primaryLm)
            pcMonitor = monitors.find(m => m.connector === primaryLm.connectors[0]) || null;
    }

    // 3. Fallback to first reported monitor
    if (!pcMonitor)
        pcMonitor = monitors[0];

    const externals = monitors.filter(m => m.connector !== pcMonitor.connector);
    return { pcMonitor, externals };
}

/**
 * Determine which of the 4 Win7 display modes best reflects the current Mutter state.
 */
export function detectCurrentDisplayMode(state) {
    if (!state || !Array.isArray(state.monitors) || state.monitors.length <= 1)
        return 'pc-only';

    const lms = state.logicalMonitors || [];
    if (lms.length === 0)
        return 'pc-only';

    // Mirroring / Duplicate: any single logical monitor driving >= 2 physical monitors
    if (lms.some(lm => lm.connectors.length >= 2))
        return 'duplicate';

    // Extend: >= 2 distinct active logical monitors
    if (lms.length >= 2)
        return 'extend';

    // Single active logical monitor driving 1 connector: distinguish PC vs Projector
    const activeConn = lms[0].connectors[0] || '';
    const { pcMonitor } = _selectPrimaryAndExternals(state);
    if (pcMonitor && activeConn && activeConn !== pcMonitor.connector)
        return 'projector-only';

    return 'pc-only';
}

function _pickBestMode(monitor) {
    const modes = monitor?.modes || [];
    if (modes.length === 0)
        return null;

    const current = modes.find(m => m.isCurrent);
    if (current)
        return current;

    const preferred = modes.find(m => m.isPreferred);
    if (preferred)
        return preferred;

    return [...modes].sort((a, b) => {
        const areaDiff = (b.width * b.height) - (a.width * a.height);
        if (areaDiff !== 0)
            return areaDiff;
        return b.refreshRate - a.refreshRate;
    })[0];
}

function _hasScale(supportedScales, target) {
    if (!Array.isArray(supportedScales) || !Number.isFinite(target))
        return false;
    return supportedScales.some(s => Math.abs(s - target) < 0.015);
}

function _pickScale(mode, currentScale) {
    const scales = mode?.supportedScales?.length ? mode.supportedScales : [1.0];
    if (Number.isFinite(currentScale) && currentScale > 0 && _hasScale(scales, currentScale))
        return scales.find(s => Math.abs(s - currentScale) < 0.015);
    if (_hasScale(scales, 1.0))
        return scales.find(s => Math.abs(s - 1.0) < 0.015);
    if (mode && _hasScale(scales, mode.preferredScale))
        return scales.find(s => Math.abs(s - mode.preferredScale) < 0.015);
    return scales[0] || 1.0;
}

function _findMonitorCurrentLm(state, connector) {
    for (const lm of (state?.logicalMonitors || [])) {
        if (lm.connectors.includes(connector))
            return lm;
    }
    return null;
}

function _computeLogicalWidth(mode, scale, transform, layoutMode) {
    const rotated = (transform % 2) === 1;
    const rawW = rotated ? mode.height : mode.width;
    if (layoutMode === 2)
        return Math.max(1, Math.round(rawW));
    const effScale = (Number.isFinite(scale) && scale > 0) ? scale : 1.0;
    return Math.max(1, Math.round(rawW / effScale));
}

function _pickCommonDuplicatePlan(targetMonitors) {
    if (!Array.isArray(targetMonitors) || targetMonitors.length < 2)
        return null;

    // Collect resolution keys present across every monitor
    const resMaps = targetMonitors.map(mon => {
        const byKey = new Map();
        for (const mode of (mon.modes || [])) {
            const key = `${mode.width}x${mode.height}`;
            const list = byKey.get(key) || [];
            list.push(mode);
            byKey.set(key, list);
        }
        return byKey;
    });

    const firstKeys = [...resMaps[0].keys()];
    const commonKeys = firstKeys.filter(k => resMaps.every(map => map.has(k)));
    commonKeys.sort((ka, kb) => {
        const [wa, ha] = ka.split('x').map(Number);
        const [wb, hb] = kb.split('x').map(Number);
        return (wb * hb) - (wa * ha);
    });

    const pickModeAtRes = (modes) => {
        return modes.find(m => m.isCurrent)
            || modes.find(m => m.isPreferred)
            || [...modes].sort((a, b) => b.refreshRate - a.refreshRate)[0];
    };

    for (const key of commonKeys) {
        const chosen = resMaps.map(map => pickModeAtRes(map.get(key)));
        // Find a scale supported by every chosen mode (prefer 1.0)
        const baseScales = chosen[0].supportedScales || [1.0];
        const sharedScales = baseScales.filter(sc => chosen.every(m => _hasScale(m.supportedScales, sc)));
        if (sharedScales.length > 0) {
            const scale = _hasScale(sharedScales, 1.0)
                ? sharedScales.find(s => Math.abs(s - 1.0) < 0.015)
                : sharedScales[0];
            return {
                scale,
                entries: targetMonitors.map((mon, idx) => [mon.connector, chosen[idx].id, {}]),
            };
        }
    }

    // Fallback when monitors have no shared exact resolution: pick best mode per monitor at 1.0
    const fallbackEntries = [];
    for (const mon of targetMonitors) {
        const mode = _pickBestMode(mon);
        if (!mode || !mode.id)
            return null;
        fallbackEntries.push([mon.connector, mode.id, {}]);
    }
    return { scale: 1.0, entries: fallbackEntries };
}

/**
 * Build a valid `ApplyMonitorsConfig` argument payload for the given target mode:
 *   { serial, method, logicalMonitors, properties }
 * where `logicalMonitors` strictly matches D-Bus signature `a(iiduba(ssa{sv}))`.
 * Returns `null` when fewer than 2 monitors are connected (safe single-monitor no-op).
 */
export function buildApplyMonitorsConfigPayload(state, modeId, method = APPLY_METHOD_PERSISTENT) {
    if (!state || !Array.isArray(state.monitors) || state.monitors.length < 2)
        return null;

    const { pcMonitor, externals } = _selectPrimaryAndExternals(state);
    if (!pcMonitor || externals.length === 0)
        return null;

    const serial = (Number(state.serial) || 0) >>> 0;
    const applyMethod = (method === APPLY_METHOD_TEMPORARY || method === APPLY_METHOD_PERSISTENT)
        ? method
        : APPLY_METHOD_PERSISTENT;
    const layoutMode = state.layoutMode || 1;
    const logicalMonitors = [];

    if (modeId === 'pc-only') {
        const mode = _pickBestMode(pcMonitor);
        if (!mode || !mode.id)
            return null;
        const curLm = _findMonitorCurrentLm(state, pcMonitor.connector);
        const scale = _pickScale(mode, curLm?.scale);
        const transform = (curLm?.transform || 0) >>> 0;
        logicalMonitors.push([
            0,
            0,
            scale,
            transform,
            true,
            [[pcMonitor.connector, mode.id, {}]],
        ]);
    } else if (modeId === 'projector-only') {
        let offsetX = 0;
        for (let i = 0; i < externals.length; i++) {
            const ext = externals[i];
            const mode = _pickBestMode(ext);
            if (!mode || !mode.id)
                continue;
            const curLm = _findMonitorCurrentLm(state, ext.connector);
            const scale = _pickScale(mode, curLm?.scale);
            const transform = (curLm?.transform || 0) >>> 0;
            logicalMonitors.push([
                offsetX,
                0,
                scale,
                transform,
                i === 0,
                [[ext.connector, mode.id, {}]],
            ]);
            offsetX += _computeLogicalWidth(mode, scale, transform, layoutMode);
        }
        if (logicalMonitors.length === 0)
            return null;
    } else if (modeId === 'duplicate') {
        const targets = [pcMonitor, ...externals];
        const plan = _pickCommonDuplicatePlan(targets);
        if (!plan || plan.entries.length < 2)
            return null;
        logicalMonitors.push([
            0,
            0,
            plan.scale,
            0,
            true,
            plan.entries,
        ]);
    } else if (modeId === 'extend') {
        const ordered = [pcMonitor, ...externals];
        let offsetX = 0;
        for (let i = 0; i < ordered.length; i++) {
            const mon = ordered[i];
            const mode = _pickBestMode(mon);
            if (!mode || !mode.id)
                continue;
            const curLm = _findMonitorCurrentLm(state, mon.connector);
            const scale = _pickScale(mode, curLm?.scale);
            const transform = (curLm?.transform || 0) >>> 0;
            logicalMonitors.push([
                offsetX,
                0,
                scale,
                transform,
                i === 0,
                [[mon.connector, mode.id, {}]],
            ]);
            offsetX += _computeLogicalWidth(mode, scale, transform, layoutMode);
        }
        if (logicalMonitors.length < 2)
            return null;
    } else {
        return null;
    }

    return {
        serial,
        method: applyMethod,
        logicalMonitors,
        properties: {},
    };
}

// ============================================================================
// Pure Cairo Windows 7 DisplaySwitch Icon Illustrations
// ============================================================================

function _roundedRectPath(cr, x, y, w, h, r) {
    const rad = Math.max(0, Math.min(r, w * 0.5, h * 0.5));
    cr.newSubPath();
    cr.arc(x + w - rad, y + rad, rad, -Math.PI * 0.5, 0);
    cr.arc(x + w - rad, y + h - rad, rad, 0, Math.PI * 0.5);
    cr.arc(x + rad, y + h - rad, rad, Math.PI * 0.5, Math.PI);
    cr.arc(x + rad, y + rad, rad, Math.PI, Math.PI * 1.5);
    cr.closePath();
}

function _drawGlossyScreen(cr, x, y, w, h, active, withRedSlash) {
    cr.save();
    cr.rectangle(x, y, w, h);
    cr.clip();

    if (active) {
        // Authentic Windows 7 vivid Aero blue screen gradient
        const bg = new Cairo.LinearGradient(x, y, x + w * 0.35, y + h);
        bg.addColorStopRGBA(0.0, 0.34, 0.62, 0.96, 1.0);
        bg.addColorStopRGBA(0.48, 0.16, 0.41, 0.80, 1.0);
        bg.addColorStopRGBA(1.0, 0.10, 0.28, 0.64, 1.0);
        cr.setSource(bg);
        cr.rectangle(x, y, w, h);
        cr.fill();

        // Diagonal Aero glass specular reflection
        const sheen = new Cairo.LinearGradient(x, y, x + w * 0.72, y + h * 0.72);
        sheen.addColorStopRGBA(0.0, 1.0, 1.0, 1.0, 0.44);
        sheen.addColorStopRGBA(0.55, 0.85, 0.94, 1.0, 0.16);
        sheen.addColorStopRGBA(1.0, 1.0, 1.0, 1.0, 0.0);
        cr.setSource(sheen);
        cr.moveTo(x, y);
        cr.lineTo(x + w * 0.84, y);
        cr.lineTo(x + w * 0.26, y + h);
        cr.lineTo(x, y + h);
        cr.closePath();
        cr.fill();
    } else {
        // Powered-off obsidian LCD screen
        const offBg = new Cairo.LinearGradient(x, y, x, y + h);
        offBg.addColorStopRGBA(0.0, 0.29, 0.31, 0.35, 1.0);
        offBg.addColorStopRGBA(0.55, 0.18, 0.20, 0.23, 1.0);
        offBg.addColorStopRGBA(1.0, 0.12, 0.13, 0.16, 1.0);
        cr.setSource(offBg);
        cr.rectangle(x, y, w, h);
        cr.fill();

        // Subtle dark glass reflection
        const dimSheen = new Cairo.LinearGradient(x, y, x + w * 0.7, y + h * 0.6);
        dimSheen.addColorStopRGBA(0.0, 1.0, 1.0, 1.0, 0.14);
        dimSheen.addColorStopRGBA(1.0, 1.0, 1.0, 1.0, 0.0);
        cr.setSource(dimSheen);
        cr.moveTo(x, y);
        cr.lineTo(x + w * 0.72, y);
        cr.lineTo(x + w * 0.18, y + h);
        cr.lineTo(x, y + h);
        cr.closePath();
        cr.fill();
    }

    if (withRedSlash) {
        // Signature Windows 7 subtle crimson diagonal disabled slash across off display
        cr.setLineCap(Cairo.LineCap.ROUND);
        cr.setSourceRGBA(0.0, 0.0, 0.0, 0.45);
        cr.setLineWidth(3.0);
        cr.moveTo(x + 2.5, y + 2.5);
        cr.lineTo(x + w - 2.5, y + h - 2.5);
        cr.stroke();

        cr.setSourceRGBA(0.86, 0.16, 0.16, 0.96);
        cr.setLineWidth(1.9);
        cr.moveTo(x + 2.0, y + 2.0);
        cr.lineTo(x + w - 2.0, y + h - 2.0);
        cr.stroke();
    }

    // Crisp recessed inner bezel line
    cr.setSourceRGBA(0.06, 0.14, 0.26, active ? 0.55 : 0.70);
    cr.setLineWidth(0.9);
    cr.rectangle(x + 0.45, y + 0.45, Math.max(0.5, w - 0.9), Math.max(0.5, h - 0.9));
    cr.stroke();
    cr.restore();
}

function _drawExternalMonitor(cr, x, y, w, h, active, withRedSlash, showStand = true) {
    cr.save();

    if (showStand) {
        // Soft ground shadow beneath monitor stand
        const standCx = x + w * 0.5;
        const standY = y + h + 7.2;
        cr.save();
        cr.translate(standCx, standY);
        cr.scale(w * 0.34, 2.8);
        const sh = new Cairo.RadialGradient(0, 0, 0.1, 0, 0, 1.0);
        sh.addColorStopRGBA(0.0, 0.08, 0.12, 0.20, 0.32);
        sh.addColorStopRGBA(1.0, 0.08, 0.12, 0.20, 0.0);
        cr.setSource(sh);
        cr.arc(0, 0, 1.0, 0, Math.PI * 2);
        cr.fill();
        cr.restore();

        // Metallic neck
        const neckW = Math.max(5, w * 0.16);
        const neckH = 5.4;
        const neckG = new Cairo.LinearGradient(standCx - neckW * 0.5, y + h, standCx + neckW * 0.5, y + h);
        neckG.addColorStopRGBA(0.0, 0.56, 0.61, 0.68, 1.0);
        neckG.addColorStopRGBA(0.5, 0.85, 0.89, 0.94, 1.0);
        neckG.addColorStopRGBA(1.0, 0.50, 0.55, 0.62, 1.0);
        cr.setSource(neckG);
        cr.rectangle(standCx - neckW * 0.5, y + h - 0.5, neckW, neckH);
        cr.fill();

        // Curved elliptical silver stand foot
        cr.save();
        cr.translate(standCx, y + h + 5.8);
        cr.scale(w * 0.28, 2.3);
        const baseG = new Cairo.LinearGradient(-1, -1, 1, 1);
        baseG.addColorStopRGBA(0.0, 0.90, 0.93, 0.96, 1.0);
        baseG.addColorStopRGBA(0.6, 0.68, 0.73, 0.80, 1.0);
        baseG.addColorStopRGBA(1.0, 0.48, 0.54, 0.62, 1.0);
        cr.setSource(baseG);
        cr.arc(0, 0, 1.0, 0, Math.PI * 2);
        cr.fill();
        cr.setSourceRGBA(0.36, 0.42, 0.49, 0.90);
        cr.setLineWidth(0.28);
        cr.arc(0, 0, 1.0, 0, Math.PI * 2);
        cr.stroke();
        cr.restore();
    }

    // Outer silver-metallic Win7 LCD bezel
    _roundedRectPath(cr, x, y, w, h, 2.6);
    const frameG = new Cairo.LinearGradient(x, y, x, y + h);
    frameG.addColorStopRGBA(0.0, 0.92, 0.95, 0.98, 1.0);
    frameG.addColorStopRGBA(0.5, 0.77, 0.82, 0.88, 1.0);
    frameG.addColorStopRGBA(1.0, 0.58, 0.64, 0.72, 1.0);
    cr.setSource(frameG);
    cr.fillPreserve();

    cr.setSourceRGBA(0.35, 0.41, 0.49, 0.95);
    cr.setLineWidth(1.0);
    cr.stroke();

    // Inner white specular highlight along top bezel
    cr.setSourceRGBA(1.0, 1.0, 1.0, 0.72);
    cr.setLineWidth(0.8);
    cr.moveTo(x + 2.2, y + 1.0);
    cr.lineTo(x + w - 2.2, y + 1.0);
    cr.stroke();

    // Inner display panel
    const pad = 2.8;
    const chin = 3.6;
    _drawGlossyScreen(cr, x + pad, y + pad, w - pad * 2, h - pad - chin, active, withRedSlash);

    // Tiny power indicator LED on bottom-right chin
    cr.setSourceRGBA(active ? 0.22 : 0.42, active ? 0.76 : 0.45, active ? 0.98 : 0.49, 0.95);
    cr.arc(x + w - 4.4, y + h - 1.8, 0.9, 0, Math.PI * 2);
    cr.fill();

    cr.restore();
}

function _drawLaptop(cr, ox, oy, active, withRedSlash) {
    // Angled Win7 laptop illustration positioned in foreground-left matching win7_win-p.png
    cr.save();
    cr.translate(ox, oy);

    // Ground shadow under angled keyboard deck
    cr.save();
    cr.moveTo(1.5, 36.8);
    cr.lineTo(29.5, 42.5);
    cr.lineTo(44.5, 36.2);
    cr.lineTo(18.0, 31.4);
    cr.closePath();
    cr.setSourceRGBA(0.06, 0.10, 0.18, 0.24);
    cr.fill();
    cr.restore();

    // Laptop lid (slightly tilted perspective quad)
    const lidPts = [
        [10.2, 2.2],   // top-left
        [37.4, 5.8],   // top-right
        [34.2, 29.2],  // bottom-right (hinge)
        [7.2, 25.0],   // bottom-left (hinge)
    ];

    cr.moveTo(lidPts[0][0], lidPts[0][1]);
    for (let i = 1; i < lidPts.length; i++)
        cr.lineTo(lidPts[i][0], lidPts[i][1]);
    cr.closePath();

    const lidG = new Cairo.LinearGradient(8, 2, 36, 30);
    lidG.addColorStopRGBA(0.0, 0.34, 0.38, 0.44, 1.0);
    lidG.addColorStopRGBA(0.5, 0.22, 0.25, 0.30, 1.0);
    lidG.addColorStopRGBA(1.0, 0.14, 0.16, 0.20, 1.0);
    cr.setSource(lidG);
    cr.fillPreserve();
    cr.setSourceRGBA(0.68, 0.74, 0.81, 0.95);
    cr.setLineWidth(1.0);
    cr.stroke();

    // Inner laptop screen quad (clipped to skewed screen area)
    const scrPts = [
        [12.0, 4.6],
        [35.2, 7.6],
        [32.6, 26.8],
        [9.4, 23.2],
    ];
    cr.save();
    cr.moveTo(scrPts[0][0], scrPts[0][1]);
    for (let i = 1; i < scrPts.length; i++)
        cr.lineTo(scrPts[i][0], scrPts[i][1]);
    cr.closePath();
    cr.clip();

    if (active) {
        const sbg = new Cairo.LinearGradient(10, 4, 34, 27);
        sbg.addColorStopRGBA(0.0, 0.38, 0.67, 0.98, 1.0);
        sbg.addColorStopRGBA(0.5, 0.17, 0.44, 0.84, 1.0);
        sbg.addColorStopRGBA(1.0, 0.10, 0.29, 0.66, 1.0);
        cr.setSource(sbg);
        cr.paint();

        const sheen = new Cairo.LinearGradient(10, 4, 32, 22);
        sheen.addColorStopRGBA(0.0, 1.0, 1.0, 1.0, 0.45);
        sheen.addColorStopRGBA(1.0, 1.0, 1.0, 1.0, 0.0);
        cr.setSource(sheen);
        cr.moveTo(9, 3);
        cr.lineTo(31, 6);
        cr.lineTo(15, 25);
        cr.lineTo(8, 24);
        cr.closePath();
        cr.fill();
    } else {
        const offG = new Cairo.LinearGradient(10, 4, 10, 27);
        offG.addColorStopRGBA(0.0, 0.30, 0.32, 0.36, 1.0);
        offG.addColorStopRGBA(1.0, 0.14, 0.15, 0.18, 1.0);
        cr.setSource(offG);
        cr.paint();
    }

    if (withRedSlash) {
        cr.setLineCap(Cairo.LineCap.ROUND);
        cr.setSourceRGBA(0.0, 0.0, 0.0, 0.45);
        cr.setLineWidth(2.8);
        cr.moveTo(12.2, 5.2);
        cr.lineTo(32.2, 26.0);
        cr.stroke();

        cr.setSourceRGBA(0.86, 0.16, 0.16, 0.96);
        cr.setLineWidth(1.8);
        cr.moveTo(11.8, 4.8);
        cr.lineTo(31.8, 25.6);
        cr.stroke();
    }
    cr.restore();

    // Keyboard base deck (bright silver Win7 laptop palmrest + dark key block)
    cr.moveTo(7.0, 25.2);
    cr.lineTo(34.4, 29.3);
    cr.lineTo(27.2, 39.2);
    cr.lineTo(0.4, 33.4);
    cr.closePath();
    const deckG = new Cairo.LinearGradient(7, 25, 26, 39);
    deckG.addColorStopRGBA(0.0, 0.92, 0.94, 0.97, 1.0);
    deckG.addColorStopRGBA(0.65, 0.78, 0.82, 0.87, 1.0);
    deckG.addColorStopRGBA(1.0, 0.64, 0.69, 0.76, 1.0);
    cr.setSource(deckG);
    cr.fillPreserve();
    cr.setSourceRGBA(0.36, 0.42, 0.50, 0.95);
    cr.setLineWidth(0.95);
    cr.stroke();

    // Dark recessed keyboard strip on deck
    cr.moveTo(8.4, 26.6);
    cr.lineTo(31.0, 30.1);
    cr.lineTo(27.8, 34.4);
    cr.lineTo(5.2, 30.5);
    cr.closePath();
    cr.setSourceRGBA(0.24, 0.27, 0.32, 0.86);
    cr.fill();

    // Touchpad hint
    cr.moveTo(12.2, 33.6);
    cr.lineTo(18.6, 34.8);
    cr.lineTo(17.2, 36.8);
    cr.lineTo(10.8, 35.5);
    cr.closePath();
    cr.setSourceRGBA(0.50, 0.56, 0.64, 0.68);
    cr.fill();

    // Metallic front edge thickness
    cr.moveTo(0.4, 33.4);
    cr.lineTo(27.2, 39.2);
    cr.lineTo(27.2, 41.0);
    cr.lineTo(0.4, 35.2);
    cr.closePath();
    cr.setSourceRGBA(0.46, 0.51, 0.59, 1.0);
    cr.fill();

    cr.moveTo(27.2, 39.2);
    cr.lineTo(34.4, 29.3);
    cr.lineTo(34.4, 31.1);
    cr.lineTo(27.2, 41.0);
    cr.closePath();
    cr.setSourceRGBA(0.34, 0.39, 0.46, 1.0);
    cr.fill();

    cr.restore();
}

function _paintDisplayModeIcon(cr, w, h, modeId) {
    // Normalized design coordinate space: 108 x 68
    const designW = 108;
    const designH = 68;
    const scale = Math.min(w / designW, h / designH);
    const tx = (w - designW * scale) * 0.5;
    const ty = (h - designH * scale) * 0.5;

    cr.save();
    cr.translate(tx, ty);
    cr.scale(scale, scale);
    cr.setLineJoin(Cairo.LineJoin.ROUND);

    if (modeId === 'pc-only') {
        // External monitor off (with red slash) behind + illuminated Win7 blue laptop in front
        _drawExternalMonitor(cr, 48, 10, 48, 36, false, true, true);
        _drawLaptop(cr, 13, 21, true, false);
    } else if (modeId === 'duplicate') {
        // External monitor illuminated blue + illuminated blue laptop in front
        _drawExternalMonitor(cr, 48, 10, 48, 36, true, false, true);
        _drawLaptop(cr, 13, 21, true, false);
    } else if (modeId === 'extend') {
        // Side-by-side dual glossy blue widescreen monitors matching Win7 扩展 icon 1:1
        // Soft shared reflection shadow beneath both panels
        cr.save();
        cr.translate(54, 58);
        cr.scale(48, 3.8);
        const sh = new Cairo.RadialGradient(0, 0, 0.1, 0, 0, 1.0);
        sh.addColorStopRGBA(0.0, 0.08, 0.14, 0.24, 0.28);
        sh.addColorStopRGBA(1.0, 0.08, 0.14, 0.24, 0.0);
        cr.setSource(sh);
        cr.arc(0, 0, 1.0, 0, Math.PI * 2);
        cr.fill();
        cr.restore();

        _drawExternalMonitor(cr, 6, 14, 46, 36, true, false, false);
        _drawExternalMonitor(cr, 56, 14, 46, 36, true, false, false);
    } else if (modeId === 'projector-only') {
        // External monitor/projector illuminated blue behind + muted laptop with red slash in front
        _drawExternalMonitor(cr, 48, 10, 48, 36, true, false, true);
        _drawLaptop(cr, 13, 21, false, true);
    }

    cr.restore();
}

// ============================================================================
// AeroDisplaySwitchFlyout
// ============================================================================

export class AeroDisplaySwitchFlyout {
    constructor(settings) {
        this._settings = settings;
        this._destroyed = false;
        this._isOpen = false;

        this._signals = [];
        this._keybindingAdded = false;
        this._switchMonitorBound = false;
        this._lastShortcutUs = 0;

        this._overlay = null;
        this._closingOverlay = null;
        this._panel = null;
        this._glassBackdrop = null;
        this._grab = null;

        this._cards = [];
        this._cardLabels = [];
        this._cardIcons = [];
        this._statusHintLabel = null;

        this._selectedIndex = 0;
        this._userMovedSelection = false;
        this._activeMode = 'pc-only';
        this._displayState = null;

        this._queryCancellable = null;
        this._applyCancellable = null;
        this._pendingTimers = new Set();
    }

    get isOpen() {
        return this._isOpen;
    }

    _t(key, vars = null) {
        return t(getThemeLang(this._settings), key, vars);
    }

    _isEnabled() {
        try {
            return this._settings.get_boolean('enable-win-p-switcher');
        } catch (_e) {
            return true;
        }
    }

    _isGlassTransparent() {
        try {
            return this._settings.get_boolean('enable-glass-transparency');
        } catch (_e) {
            return true;
        }
    }

    _cancelQuery() {
        if (this._queryCancellable) {
            try { this._queryCancellable.cancel(); } catch (_e) { /* ignore */ }
            this._queryCancellable = null;
        }
    }

    _cancelApply() {
        if (this._applyCancellable) {
            try { this._applyCancellable.cancel(); } catch (_e) { /* ignore */ }
            this._applyCancellable = null;
        }
    }

    _clearPendingTimers() {
        for (const id of this._pendingTimers) {
            try { GLib.Source.remove(id); } catch (_e) { /* ignore */ }
        }
        this._pendingTimers.clear();
    }

    _onShortcutActivated() {
        if (this._destroyed || !this._isEnabled())
            return;
        const nowUs = GLib.get_monotonic_time();
        if (nowUs - this._lastShortcutUs < SHORTCUT_DEBOUNCE_US)
            return;
        this._lastShortcutUs = nowUs;

        if (this._isOpen)
            this.cycleNext();
        else
            this.open();
    }

    _syncKeybinding() {
        if (this._destroyed)
            return;

        const want = this._isEnabled();
        if (want) {
            // Intercept stock Mutter 'switch-monitor' (<Super>p / XF86Display) so GNOME doesn't
            // bypass the Win7 flyout on default installs.
            if (!this._switchMonitorBound && typeof Main.wm?.setCustomKeybindingHandler === 'function') {
                try {
                    Main.wm.setCustomKeybindingHandler(
                        'switch-monitor',
                        Shell.ActionMode.NORMAL,
                        () => this._onShortcutActivated()
                    );
                    this._switchMonitorBound = true;
                } catch (_e) {
                    // Built-in action unavailable on custom Mutter build; rely on addKeybinding
                }
            }

            // Also register the extension schema shortcut unless another module already claimed it
            if (!this._keybindingAdded) {
                const alreadyClaimed = Boolean(
                    Main.wm?._allowedKeybindings &&
                    Object.prototype.hasOwnProperty.call(Main.wm._allowedKeybindings, 'display-switch-shortcut')
                );
                if (!alreadyClaimed) {
                    try {
                        const action = Main.wm.addKeybinding(
                            'display-switch-shortcut',
                            this._settings,
                            Meta.KeyBindingFlags.NONE,
                            Shell.ActionMode.NORMAL,
                            () => this._onShortcutActivated()
                        );
                        if (action === undefined || action !== Meta.KeyBindingAction.NONE)
                            this._keybindingAdded = true;
                    } catch (e) {
                        logError(e, '[Aero7-Glass] Could not register display-switch-shortcut (Win+P)');
                    }
                }
            }
        } else {
            if (this._isOpen)
                this.close(true);
            this._removeKeybindings();
        }
    }

    _removeKeybindings() {
        if (this._keybindingAdded) {
            try {
                Main.wm.removeKeybinding('display-switch-shortcut');
            } catch (_e) {
                // Ignore
            }
            this._keybindingAdded = false;
        }
        if (this._switchMonitorBound) {
            try {
                Main.wm.setCustomKeybindingHandler('switch-monitor', Shell.ActionMode.NORMAL, null);
            } catch (_e) {
                // Ignore
            }
            this._switchMonitorBound = false;
        }
    }

    enable() {
        this._destroyed = false;
        if (this._signals.length === 0) {
            const sub = (obj, sig, fn) => {
                if (!obj || typeof obj.connect !== 'function')
                    return;
                const id = obj.connect(sig, fn);
                this._signals.push([obj, id]);
            };
            sub(Main.overview, 'showing', () => this.close(true));
            sub(Main.layoutManager, 'monitors-changed', () => {
                if (this._isOpen)
                    this._refreshDisplayState();
            });
        }
        this._syncKeybinding();
    }

    updateSettings() {
        if (this._destroyed)
            return;
        this._syncKeybinding();
        if (this._glassBackdrop) {
            try {
                this._glassBackdrop.updateGlass({
                    tintHex: this._settings.get_string('glass-tint-color'),
                    opacity: Math.min(0.80, this._settings.get_double('glass-opacity') + 0.08),
                    blurRadius: this._settings.get_int('blur-radius'),
                    streakIntensity: this._settings.get_double('streak-intensity'),
                    transparent: this._isGlassTransparent(),
                });
            } catch (_e) {
                // Ignore transient settings errors
            }
        }
        if (this._isOpen)
            this._refreshLocalizedTexts();
    }

    _refreshLocalizedTexts() {
        for (let i = 0; i < DISPLAY_MODES.length; i++) {
            const lbl = this._cardLabels[i];
            if (lbl && !lbl.is_finalized?.())
                lbl.text = this._t(DISPLAY_MODES[i].labelKey);
        }
        this._updateStatusHint();
    }

    _getMonitorCountEstimate() {
        if (this._displayState && Array.isArray(this._displayState.monitors))
            return this._displayState.monitors.length;
        const mons = Main.layoutManager?.monitors;
        return Array.isArray(mons) ? mons.length : 1;
    }

    _updateStatusHint() {
        if (!this._statusHintLabel || this._statusHintLabel.is_finalized?.())
            return;
        const count = this._getMonitorCountEstimate();
        if (count <= 1)
            this._statusHintLabel.text = this._t('winp.singleMonitorHint');
        else
            this._statusHintLabel.text = this._t('winp.hint');
    }

    _applyCardStyles() {
        for (let i = 0; i < this._cards.length; i++) {
            const card = this._cards[i];
            if (!card || card.is_finalized?.())
                continue;
            const modeId = DISPLAY_MODES[i].id;
            if (i === this._selectedIndex)
                card.add_style_class_name('selected');
            else
                card.remove_style_class_name('selected');

            if (modeId === this._activeMode)
                card.add_style_class_name('active-mode');
            else
                card.remove_style_class_name('active-mode');
        }
    }

    _setSelection(index, byUser = true) {
        const n = DISPLAY_MODES.length;
        this._selectedIndex = ((index % n) + n) % n;
        if (byUser)
            this._userMovedSelection = true;
        this._applyCardStyles();
    }

    _stepSelection(delta) {
        if (!this._isOpen || this._destroyed)
            return;
        this._setSelection(this._selectedIndex + delta);
    }

    cycleNext() {
        if (this._destroyed)
            return;
        if (!this._isOpen) {
            this.open();
            return;
        }
        this._stepSelection(1);
    }

    toggle() {
        if (this._destroyed)
            return;
        if (this._isOpen)
            this.close();
        else
            this.open();
    }

    open() {
        if (this._destroyed || this._isOpen || !this._isEnabled())
            return;

        if (this._closingOverlay) {
            try {
                this._closingOverlay.remove_all_transitions();
                this._closingOverlay.destroy();
            } catch (_e) {
                // Ignore
            }
            this._closingOverlay = null;
        }

        const monitor = Main.layoutManager?.primaryMonitor || Main.layoutManager?.monitors?.[0];
        if (!monitor)
            return;

        const workArea = getMonitorWorkArea(monitor, this._settings);
        const metrics = getMonitorMetrics(monitor, this._settings);
        const workInsets = getWorkAreaInsets(monitor, workArea);
        const geom = computeFlyoutGeometry(monitor, metrics);

        this._isOpen = true;
        this._displayState = null;
        this._activeMode = 'pc-only';
        this._selectedIndex = 0;
        this._userMovedSelection = false;

        const stageW = Math.max(global.stage?.width || 0, monitor.x + monitor.width);
        const stageH = Math.max(global.stage?.height || 0, monitor.y + monitor.height);

        this._overlay = new St.Widget({
            style_class: 'aero7-winp-overlay',
            layout_manager: new Clutter.FixedLayout(),
            x: 0,
            y: 0,
            width: stageW,
            height: stageH,
            clip_to_allocation: true,
            reactive: true,
            can_focus: true,
        });

        this._overlay.connect('button-press-event', (_actor, event) => {
            const src = event.get_source();
            if (this._panel && src && (src === this._panel || this._panel.contains(src)))
                return Clutter.EVENT_PROPAGATE;
            this.close();
            return Clutter.EVENT_STOP;
        });

        this._overlay.connect('key-press-event', (_actor, event) => this._onKeyPress(event));

        this._panel = new St.Widget({
            layout_manager: new Clutter.BinLayout(),
            reactive: true,
            pivot_point: new Graphene.Point({ x: 0.5, y: 0.5 }),
        });

        let tintHex = '#246BB2';
        let opacity = 0.42;
        let blurRadius = 10;
        let streakIntensity = 0.30;
        try {
            tintHex = this._settings.get_string('glass-tint-color');
            opacity = Math.min(0.80, this._settings.get_double('glass-opacity') + 0.08);
            blurRadius = this._settings.get_int('blur-radius');
            streakIntensity = this._settings.get_double('streak-intensity');
        } catch (_e) {
            // Use Aero7 defaults
        }

        this._glassBackdrop = createGlassBackdrop({
            styleClass: 'aero7-winp-shell',
            blurRadius,
            brightness: 1.0,
            tintHex,
            opacity: Math.min(0.56, Math.max(0.24, opacity - 0.08)),
            streakIntensity,
            glossSplit: 0.44,
            rimStrength: 0.94,
            radius: 8.0,
            transparent: this._isGlassTransparent(),
        });
        this._panel.add_child(this._glassBackdrop.actor);

        const frameWrap = new St.BoxLayout({
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
            style: `padding: ${geom.framePad}px;`,
        });

        const inner = new St.BoxLayout({
            style_class: 'aero7-winp-inner',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
        });

        const cardsRow = new St.BoxLayout({
            style_class: 'aero7-winp-cards-row',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
            y_expand: true,
        });

        // Compute equal width for all 4 cards within the inner tray (accounting for 3 x 1px vertical hairlines)
        const innerAvailW = Math.max(240, geom.width - geom.framePad * 2 - 14 - 18);
        const cardWidth = Math.floor(innerAvailW / DISPLAY_MODES.length);

        this._cards = [];
        this._cardLabels = [];
        this._cardIcons = [];

        for (let i = 0; i < DISPLAY_MODES.length; i++) {
            if (i > 0) {
                cardsRow.add_child(new St.Widget({
                    style_class: 'aero7-winp-divider',
                    y_expand: true,
                }));
            }
            const mode = DISPLAY_MODES[i];
            const card = new St.BoxLayout({
                style_class: 'aero7-winp-card',
                orientation: Clutter.Orientation.VERTICAL,
                reactive: true,
                track_hover: true,
                can_focus: false,
                x_expand: true,
                y_expand: true,
                x_align: Clutter.ActorAlign.FILL,
                y_align: Clutter.ActorAlign.FILL,
                width: cardWidth,
            });

            // Authentic Win7 DisplaySwitchUIWnd layout: centered title label above Cairo icon
            const label = new St.Label({
                style_class: 'aero7-winp-card-label',
                text: this._t(mode.labelKey),
                x_align: Clutter.ActorAlign.CENTER,
                y_align: Clutter.ActorAlign.START,
            });
            label.clutter_text.ellipsize = Pango.EllipsizeMode.END;
            card.add_child(label);

            const iconArea = new St.DrawingArea({
                width: geom.iconWidth,
                height: geom.iconHeight,
                x_align: Clutter.ActorAlign.CENTER,
                y_align: Clutter.ActorAlign.CENTER,
                x_expand: true,
                y_expand: true,
            });
            iconArea.connect('repaint', (area) => {
                if (this._destroyed || !area || area.is_finalized?.())
                    return;
                let cr = null;
                try {
                    const [aw, ah] = area.get_surface_size();
                    if (aw <= 0 || ah <= 0)
                        return;
                    cr = area.get_context();
                    cr.setOperator(Cairo.Operator.CLEAR);
                    cr.paint();
                    cr.setOperator(Cairo.Operator.OVER);
                    _paintDisplayModeIcon(cr, aw, ah, mode.id);
                } catch (_e) {
                    // Guard against mid-destroy Cairo surface errors
                } finally {
                    try { cr?.$dispose?.(); } catch (_e) { /* ignore */ }
                }
            });
            card.add_child(iconArea);

            const cardIdx = i;
            card.connect('button-press-event', (_actor, event) => {
                if (event.get_button() === 1) {
                    this._setSelection(cardIdx);
                    this.applySelected();
                    return Clutter.EVENT_STOP;
                }
                return Clutter.EVENT_PROPAGATE;
            });

            this._cards.push(card);
            this._cardLabels.push(label);
            this._cardIcons.push(iconArea);
            cardsRow.add_child(card);
        }

        inner.add_child(cardsRow);

        this._statusHintLabel = new St.Label({
            style_class: 'aero7-winp-status-hint',
            text: '',
            visible: false,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.END,
        });
        this._statusHintLabel.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        inner.add_child(this._statusHintLabel);

        frameWrap.add_child(inner);
        this._panel.add_child(frameWrap);
        this._overlay.add_child(this._panel);
        Main.uiGroup.add_child(this._overlay);

        this._updateStatusHint();
        this._applyCardStyles();

        // Enforce Win7 oracle width/height while allowing vertical expansion on 150% text scale
        const [, natH] = this._panel.get_preferred_height(geom.width);
        const targetH = Math.max(geom.height, Math.ceil(natH || 0));
        const clamped = clampRectToMonitor(
            geom.x,
            geom.y,
            geom.width,
            targetH,
            monitor,
            workInsets,
            geom.margin
        );
        this._panel.set_size(clamped.width, clamped.height);
        if (this._glassBackdrop?.actor)
            this._glassBackdrop.actor.set_size(clamped.width, clamped.height);
        this._panel.set_position(clamped.x, clamped.y);

        // Acquire GNOME 49 modal grab cleanly with immediate rollback on failure
        try {
            this._grab = Main.pushModal(this._overlay, {
                actionMode: Shell.ActionMode.SYSTEM_MODAL,
            });
            if (!this._grab) {
                this.close(true);
                return;
            }
            this._overlay.grab_key_focus();
        } catch (_e) {
            this._grab = null;
            this.close(true);
            return;
        }

        // Smooth 160ms Aero glass fade + gentle scale entrance
        this._panel.opacity = 0;
        this._panel.set_scale(0.96, 0.96);
        this._panel.ease({
            opacity: 255,
            scale_x: 1.0,
            scale_y: 1.0,
            duration: OPEN_ANIM_MS,
            mode: Clutter.AnimationMode.EASE_OUT_CUBIC,
        });

        // Query live Mutter DisplayConfig asynchronously to detect monitors and active mode
        this._refreshDisplayState();
    }

    _refreshDisplayState() {
        if (this._destroyed || !this._isOpen)
            return;

        this._cancelQuery();
        const cancellable = new Gio.Cancellable();
        this._queryCancellable = cancellable;

        try {
            Gio.DBus.session.call(
                DBUS_DISPLAY_NAME,
                DBUS_DISPLAY_PATH,
                DBUS_DISPLAY_IFACE,
                'GetCurrentState',
                null,
                null,
                Gio.DBusCallFlags.NONE,
                DBUS_TIMEOUT_MS,
                cancellable,
                (conn, res) => {
                    if (this._queryCancellable === cancellable)
                        this._queryCancellable = null;
                    try {
                        const reply = conn.call_finish(res);
                        if (this._destroyed || !this._isOpen || cancellable.is_cancelled())
                            return;
                        const unpacked = reply ? reply.recursiveUnpack() : null;
                        const parsed = parseDisplayConfigState(unpacked);
                        if (!parsed)
                            return;
                        this._displayState = parsed;
                        this._activeMode = detectCurrentDisplayMode(parsed);
                        const activeIdx = DISPLAY_MODES.findIndex(m => m.id === this._activeMode);
                        if (activeIdx >= 0 && !this._userMovedSelection)
                            this._selectedIndex = activeIdx;
                        this._applyCardStyles();
                        this._updateStatusHint();
                    } catch (e) {
                        if (e?.matches?.(Gio.IOErrorEnum, Gio.IOErrorEnum.CANCELLED))
                            return;
                        if (!this._destroyed && this._isOpen)
                            this._updateStatusHint();
                    }
                }
            );
        } catch (_e) {
            if (this._queryCancellable === cancellable)
                this._queryCancellable = null;
            this._updateStatusHint();
        }
    }

    applySelected() {
        if (this._destroyed || !this._isOpen)
            return false;

        const targetMode = DISPLAY_MODES[this._selectedIndex]?.id || 'pc-only';
        const state = this._displayState;

        // Single-monitor guard: safe no-op with zero D-Bus errors
        if (!state || !Array.isArray(state.monitors) || state.monitors.length < 2) {
            this.close();
            return false;
        }

        // If user re-selected the already active mode, close without unnecessary screen blanking
        if (targetMode === this._activeMode) {
            this.close();
            return true;
        }

        const payload = buildApplyMonitorsConfigPayload(state, targetMode, APPLY_METHOD_PERSISTENT);
        if (!payload) {
            this.close();
            return false;
        }

        this._cancelApply();
        const cancellable = new Gio.Cancellable();
        this._applyCancellable = cancellable;

        try {
            const params = new GLib.Variant('(uua(iiduba(ssa{sv}))a{sv})', [
                payload.serial,
                payload.method,
                payload.logicalMonitors,
                payload.properties,
            ]);

            Gio.DBus.session.call(
                DBUS_DISPLAY_NAME,
                DBUS_DISPLAY_PATH,
                DBUS_DISPLAY_IFACE,
                'ApplyMonitorsConfig',
                params,
                null,
                Gio.DBusCallFlags.NONE,
                DBUS_TIMEOUT_MS,
                cancellable,
                (conn, res) => {
                    if (this._applyCancellable === cancellable)
                        this._applyCancellable = null;
                    try {
                        conn.call_finish(res);
                    } catch (e) {
                        if (e?.matches?.(Gio.IOErrorEnum, Gio.IOErrorEnum.CANCELLED))
                            return;
                        logError(e, `[Aero7-Glass] Mutter ApplyMonitorsConfig(${targetMode}) rejected`);
                    }
                }
            );
        } catch (e) {
            if (this._applyCancellable === cancellable)
                this._applyCancellable = null;
            logError(e, `[Aero7-Glass] Failed to invoke ApplyMonitorsConfig(${targetMode})`);
        }

        this.close();
        return true;
    }

    _onKeyPress(event) {
        const sym = event.get_key_symbol();
        const state = event.get_state();

        if (sym === Clutter.KEY_Escape) {
            this.close();
            return Clutter.EVENT_STOP;
        }

        if (sym === Clutter.KEY_Return || sym === Clutter.KEY_KP_Enter || sym === Clutter.KEY_space) {
            this.applySelected();
            return Clutter.EVENT_STOP;
        }

        if (sym === Clutter.KEY_Left || sym === Clutter.KEY_Up || sym === Clutter.KEY_ISO_Left_Tab) {
            this._stepSelection(-1);
            return Clutter.EVENT_STOP;
        }

        if (sym === Clutter.KEY_Right || sym === Clutter.KEY_Down) {
            this._stepSelection(1);
            return Clutter.EVENT_STOP;
        }

        if (sym === Clutter.KEY_Tab) {
            const shift = Boolean(state & Clutter.ModifierType.SHIFT_MASK);
            this._stepSelection(shift ? -1 : 1);
            return Clutter.EVENT_STOP;
        }

        if (sym === Clutter.KEY_Home) {
            this._setSelection(0);
            return Clutter.EVENT_STOP;
        }

        if (sym === Clutter.KEY_End) {
            this._setSelection(DISPLAY_MODES.length - 1);
            return Clutter.EVENT_STOP;
        }

        // Pressing Super+P (or hardware XF86Display) while open cycles right to the next mode
        const hasSuper = Boolean(state & (Clutter.ModifierType.SUPER_MASK | Clutter.ModifierType.MOD4_MASK));
        if ((hasSuper && (sym === Clutter.KEY_p || sym === Clutter.KEY_P)) ||
            (Clutter.KEY_Display !== undefined && sym === Clutter.KEY_Display)) {
            this.cycleNext();
            return Clutter.EVENT_STOP;
        }

        return Clutter.EVENT_STOP;
    }

    close(immediate = false) {
        if (!this._isOpen)
            return;

        this._isOpen = false;
        this._cancelQuery();
        this._clearPendingTimers();

        if (this._grab) {
            try {
                Main.popModal(this._grab);
            } catch (_e) {
                // Already popped
            }
            this._grab = null;
        }

        const ov = this._overlay;
        const panel = this._panel;
        this._overlay = null;
        this._panel = null;
        this._glassBackdrop = null;
        this._cards = [];
        this._cardLabels = [];
        this._cardIcons = [];
        this._statusHintLabel = null;
        this._displayState = null;

        if (ov) {
            if (immediate || !panel) {
                try {
                    panel?.remove_all_transitions();
                    ov.remove_all_transitions();
                    ov.destroy();
                } catch (_e) {
                    // Ignore
                }
            } else {
                this._closingOverlay = ov;
                try {
                    panel.ease({
                        opacity: 0,
                        scale_x: 0.97,
                        scale_y: 0.97,
                        duration: CLOSE_ANIM_MS,
                        mode: Clutter.AnimationMode.EASE_IN_CUBIC,
                        onComplete: () => {
                            if (this._closingOverlay === ov)
                                this._closingOverlay = null;
                            try {
                                ov.destroy();
                            } catch (_e) {
                                // Ignore
                            }
                        },
                    });
                } catch (_e) {
                    if (this._closingOverlay === ov)
                        this._closingOverlay = null;
                    try { ov.destroy(); } catch (_err) { /* ignore */ }
                }
            }
        }
    }

    destroy() {
        this._destroyed = true;
        this._cancelQuery();
        this._cancelApply();
        this._clearPendingTimers();
        this.close(true);

        if (this._closingOverlay) {
            try {
                this._closingOverlay.remove_all_transitions();
                this._closingOverlay.destroy();
            } catch (_e) {
                // Ignore
            }
            this._closingOverlay = null;
        }

        this._removeKeybindings();

        for (const [obj, id] of this._signals) {
            try {
                obj?.disconnect?.(id);
            } catch (_e) {
                // Ignore
            }
        }
        this._signals = [];
    }
}

// Aero7 Glass - Shared Windows 7 Frosted-Glass Flyout Base Helpers
// Centralizes active-monitor resolution, clampRectToMonitor positioning, enable-glass-transparency
// backdrop creation/updates, monitors-changed auto-close hooks, and Escape key dismissal.

import Clutter from 'gi://Clutter';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {
    clampRectToMonitor,
    getActiveMonitor,
    getMonitorForActor,
    getMonitorMetrics,
} from '../displayMetrics.js';
import { createGlassBackdrop } from '../glassShader.js';

/**
 * Safely read the Aero7 `enable-glass-transparency` toggle from extension GSettings.
 */
export function isGlassTransparent(settings) {
    try {
        return settings ? settings.get_boolean('enable-glass-transparency') : true;
    } catch (_e) {
        return true;
    }
}

export function getTaskbarPosition(settings) {
    try {
        return settings?.get_string('taskbar-position') === 'top' ? 'top' : 'bottom';
    } catch (_e) {
        return 'bottom';
    }
}

/**
 * Resolve the target monitor for a tray/taskbar flyout using displayMetrics.js.
 */
export function resolveFlyoutMonitor(anchorActor = null, fallbackMonitor = null) {
    return fallbackMonitor ||
        getMonitorForActor(anchorActor) ||
        getActiveMonitor() ||
        Main.layoutManager?.primaryMonitor ||
        null;
}

/**
 * Create a standardized Win7 frosted-glass backdrop for Shell flyouts.
 */
export function createFlyoutGlassBackdrop(settings, overrides = {}) {
    const blurRadius = settings ? settings.get_int('blur-radius') : 10;
    const tintHex = settings ? settings.get_string('glass-tint-color') : '#246BB2';
    const baseOpacity = settings ? settings.get_double('glass-opacity') : 0.34;
    const streakIntensity = settings ? settings.get_double('streak-intensity') : 0.30;
    const opacityBoost = Number.isFinite(overrides.opacityBoost) ? overrides.opacityBoost : 0.08;
    const maxOpacity = Number.isFinite(overrides.maxOpacity) ? overrides.maxOpacity : 0.78;

    return createGlassBackdrop({
        styleClass: overrides.styleClass || 'aero7-quick-glass',
        blurRadius,
        brightness: overrides.brightness ?? 1.0,
        tintHex,
        opacity: Math.min(maxOpacity, baseOpacity + opacityBoost),
        streakIntensity,
        glossSplit: overrides.glossSplit ?? 0.28,
        rimStrength: overrides.rimStrength ?? 0.86,
        radius: overrides.radius ?? 7.0,
        transparent: isGlassTransparent(settings),
    });
}

/**
 * Live-update a flyout's frosted-glass backdrop when Aero7 settings change.
 */
export function updateFlyoutGlassBackdrop(glassBackdrop, settings, overrides = {}) {
    if (!glassBackdrop || !settings)
        return;
    const opacityBoost = Number.isFinite(overrides.opacityBoost) ? overrides.opacityBoost : 0.08;
    const maxOpacity = Number.isFinite(overrides.maxOpacity) ? overrides.maxOpacity : 0.78;

    glassBackdrop.updateGlass({
        tintHex: settings.get_string('glass-tint-color'),
        opacity: Math.min(maxOpacity, settings.get_double('glass-opacity') + opacityBoost),
        blurRadius: settings.get_int('blur-radius'),
        streakIntensity: settings.get_double('streak-intensity'),
        transparent: isGlassTransparent(settings),
    });
}

/**
 * Create a full-monitor click-outside dismissal overlay positioned cleanly outside the taskbar
 * (above a bottom taskbar, or below a top taskbar).
 */
export function createFlyoutOverlay(monitor, settings, onDismiss) {
    const barH = getMonitorMetrics(monitor, settings).taskbarHeight;
    const isTop = getTaskbarPosition(settings) === 'top';
    const overlay = new St.Widget({
        x: monitor.x,
        y: isTop ? monitor.y + barH : monitor.y,
        width: monitor.width,
        height: Math.max(1, monitor.height - barH),
        reactive: true,
    });
    overlay.connect('button-press-event', () => {
        if (typeof onDismiss === 'function')
            onDismiss();
        return Clutter.EVENT_STOP;
    });
    return overlay;
}

/**
 * Size and position a flyout root + glass backdrop cleanly adjacent to the monitor's taskbar
 * (above a bottom taskbar, or below a top taskbar), clamped strictly inside the active monitor
 * via `clampRectToMonitor()`.
 *
 * @returns {{ x: number, y: number, width: number, height: number, monitor: object } | null}
 */
export function positionFlyoutPopup(rootActor, glassBackdrop, {
    monitor = null,
    settings = null,
    anchorActor = null,
    width,
    height,
    centerOnAnchor = true,
    edgeMargin = 8,
    bottomGap = 6,
    rightFallbackPad = 8,
} = {}) {
    if (!rootActor)
        return null;
    const mon = resolveFlyoutMonitor(anchorActor, monitor);
    if (!mon)
        return null;

    const metrics = getMonitorMetrics(mon, settings);
    const barH = metrics.taskbarHeight;
    const isTop = getTaskbarPosition(settings) === 'top';
    const reqW = Math.max(1, Math.round(Number(width) || 260));
    const reqH = Math.max(1, Math.round(Number(height) || 200));

    let rawX = mon.x + mon.width - reqW - rightFallbackPad;
    if (centerOnAnchor && anchorActor && anchorActor.get_stage?.()) {
        const [ax] = anchorActor.get_transformed_position();
        const [aw] = anchorActor.get_transformed_size();
        if (Number.isFinite(ax) && Number.isFinite(aw))
            rawX = Math.round(ax + aw / 2 - reqW / 2);
    }
    const rawY = isTop
        ? mon.y + barH + bottomGap
        : mon.y + mon.height - barH - reqH - bottomGap;

    const insets = isTop
        ? { top: barH + bottomGap, right: 0, bottom: 0, left: 0 }
        : { top: 0, right: 0, bottom: barH + bottomGap, left: 0 };

    const clamped = clampRectToMonitor(
        rawX,
        rawY,
        reqW,
        reqH,
        mon,
        insets,
        edgeMargin
    );

    rootActor.set_size(clamped.width, clamped.height);
    if (glassBackdrop?.actor)
        glassBackdrop.actor.set_size(clamped.width, clamped.height);
    rootActor.set_position(clamped.x, clamped.y);
    return clamped;
}

/**
 * Connect a `Main.layoutManager` `'monitors-changed'` hook that auto-closes an open flyout.
 * Returns a safe idempotent disconnect function.
 */
export function connectMonitorsChangedAutoClose(onClose) {
    if (!Main.layoutManager || typeof Main.layoutManager.connect !== 'function')
        return () => {};
    let sigId = Main.layoutManager.connect('monitors-changed', () => {
        if (typeof onClose === 'function')
            onClose();
    });
    return () => {
        if (sigId) {
            try { Main.layoutManager.disconnect(sigId); } catch (_e) { /* ignore */ }
            sigId = 0;
        }
    };
}

/**
 * Connect a `global.stage` `'captured-event'` handler that dismisses the flyout on Escape.
 * Optional `shouldHandle(event)` predicate lets flyouts intercept sub-views or password inputs first.
 * Returns a safe idempotent disconnect function.
 */
export function connectStageEscapeDismiss(onEscape, shouldHandle = null) {
    if (!global.stage || typeof global.stage.connect !== 'function')
        return () => {};
    let sigId = global.stage.connect('captured-event', (_stage, event) => {
        if (event.type() === Clutter.EventType.KEY_PRESS &&
            event.get_key_symbol() === Clutter.KEY_Escape) {
            if (typeof shouldHandle === 'function' && !shouldHandle(event))
                return Clutter.EVENT_PROPAGATE;
            if (typeof onEscape === 'function')
                onEscape(event);
            return Clutter.EVENT_STOP;
        }
        return Clutter.EVENT_PROPAGATE;
    });
    return () => {
        if (sigId) {
            try { global.stage.disconnect(sigId); } catch (_e) { /* ignore */ }
            sigId = 0;
        }
    };
}

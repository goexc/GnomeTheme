// Aero7 Glass - Adaptive DPI Scaling & Multi-Monitor Display Metrics Engine (M4.1 / M4.2)
// Computes coherent Aero7 shell dimensions across 1080p (1x), 2K 1440p (1x / 1.25x),
// 4K HiDPI (2x logical & physical), and fractional scaling monitors.

import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const VALID_TASKBAR_MODES = new Set(['primary-only', 'all-mirrors', 'per-monitor']);

function clamp(val, min, max) {
    return Math.max(min, Math.min(max, val));
}

/**
 * Compute smooth logical density multiplier relative to 1080p @ 1x (= 1.00).
 * Anchors:
 *   - 768p  (<= 800)        -> 0.90 (36px taskbar)
 *   - 1080p (1080) / 4K@2x  -> 1.00 (40px taskbar, authentic Win7 100% DPI)
 *   - 2K@1.25x (1152)       -> 1.04 (42px logical taskbar = 52.5px physical)
 *   - 2K@1x (1440)          -> 1.20 (48px taskbar, matches tuned Aero7 2K baseline)
 *   - 4K@1x unscaled (2160) -> 1.40 (56px taskbar)
 */
function computeLogicalDensity(logicalWidth, logicalHeight) {
    // Guard portrait monitors so narrow screens do not inflate UI height
    const refH = Math.min(logicalHeight, Math.round(logicalWidth * 0.75));
    if (refH <= 800)
        return 0.90;
    if (refH <= 1080)
        return 0.90 + ((refH - 800) / 280) * 0.10;
    if (refH <= 1440)
        return 1.00 + ((refH - 1080) / 360) * 0.20;
    if (refH <= 2160)
        return 1.20 + ((refH - 1440) / 720) * 0.20;
    return 1.40;
}

export function getThemeScaleFactor() {
    try {
        const ctx = St.ThemeContext.get_for_stage(global.stage);
        if (ctx && Number.isFinite(ctx.scale_factor) && ctx.scale_factor >= 1)
            return ctx.scale_factor;
    } catch (_e) {
        // Fallback when stage is unavailable
    }
    return 1;
}

export function getMonitorScale(monitor) {
    if (!monitor)
        return getThemeScaleFactor();
    try {
        if (typeof global.display?.get_monitor_scale === 'function' && Number.isInteger(monitor.index)) {
            const s = global.display.get_monitor_scale(monitor.index);
            if (Number.isFinite(s) && s > 0)
                return s;
        }
    } catch (_e) {
        // Fall through to geometry_scale
    }
    if (Number.isFinite(monitor.geometry_scale) && monitor.geometry_scale > 0)
        return monitor.geometry_scale;
    return getThemeScaleFactor();
}

export function getAllMonitors() {
    const monitors = Main.layoutManager?.monitors;
    if (Array.isArray(monitors) && monitors.length > 0)
        return monitors;
    const primary = Main.layoutManager?.primaryMonitor;
    return primary ? [primary] : [];
}

export function getMonitorByIndex(index) {
    const monitors = getAllMonitors();
    if (Number.isInteger(index)) {
        for (const m of monitors) {
            if (m && m.index === index)
                return m;
        }
        if (index >= 0 && index < monitors.length && monitors[index])
            return monitors[index];
    }
    return Main.layoutManager?.primaryMonitor || monitors[0] || null;
}

export function getMonitorAtPoint(x, y) {
    const monitors = getAllMonitors();
    if (monitors.length === 0)
        return null;
    for (const m of monitors) {
        if (x >= m.x && x < m.x + m.width && y >= m.y && y < m.y + m.height)
            return m;
    }
    // Nearest monitor fallback
    let best = Main.layoutManager?.primaryMonitor || monitors[0];
    let bestDist = Infinity;
    for (const m of monitors) {
        const cx = m.x + m.width * 0.5;
        const cy = m.y + m.height * 0.5;
        const dist = (x - cx) * (x - cx) + (y - cy) * (y - cy);
        if (dist < bestDist) {
            bestDist = dist;
            best = m;
        }
    }
    return best;
}

export function getMonitorForActor(actor) {
    if (actor) {
        try {
            const [ax, ay] = actor.get_transformed_position();
            const [aw, ah] = actor.get_transformed_size();
            if (Number.isFinite(ax) && Number.isFinite(ay))
                return getMonitorAtPoint(ax + (aw || 0) * 0.5, ay + (ah || 0) * 0.5);
        } catch (_e) {
            // Fall back to primary monitor
        }
    }
    return Main.layoutManager?.primaryMonitor || getAllMonitors()[0] || null;
}

/**
 * Resolve the active monitor: focused window's monitor first, then current pointer monitor,
 * then primary monitor.
 */
export function getActiveMonitor() {
    try {
        const focusWin = global.display?.focus_window;
        if (focusWin && typeof focusWin.get_monitor === 'function') {
            const idx = focusWin.get_monitor();
            if (idx >= 0)
                return getMonitorByIndex(idx);
        }
    } catch (_e) {
        // Ignore
    }
    try {
        if (typeof global.display?.get_current_monitor === 'function') {
            const idx = global.display.get_current_monitor();
            if (idx >= 0)
                return getMonitorByIndex(idx);
        }
    } catch (_e) {
        // Ignore
    }
    return Main.layoutManager?.primaryMonitor || getAllMonitors()[0] || null;
}

export function getMultiMonitorTaskbarMode(settings) {
    try {
        const mode = settings?.get_string('multi-monitor-taskbar-mode');
        if (VALID_TASKBAR_MODES.has(mode))
            return mode;
    } catch (_e) {
        // Fallback default
    }
    return 'primary-only';
}

export function monitorHasTaskbar(monitor, settings) {
    if (!monitor)
        return false;
    const primary = Main.layoutManager?.primaryMonitor;
    if (!primary || monitor.index === primary.index)
        return true;
    const mode = getMultiMonitorTaskbarMode(settings);
    return mode === 'all-mirrors' || mode === 'per-monitor';
}

/**
 * Compute full adaptive DPI & resolution metrics for a given monitor.
 * When `adaptive-dpi-scaling` is false, falls back to user's manual `taskbar-height`.
 */
export function getMonitorMetrics(monitor, settings) {
    const mon = monitor || Main.layoutManager?.primaryMonitor || {
        index: 0,
        x: 0,
        y: 0,
        width: 1920,
        height: 1080,
    };

    const themeScale = getThemeScaleFactor();
    const monitorScale = getMonitorScale(mon);

    // Under Wayland logical layout (scale-monitor-framebuffer), themeScale == 1 and monitor.width/height
    // are already logical pixels. Under physical integer HiDPI, themeScale >= 2 and stage coordinates on
    // scaled monitors are multiplied by stageScale.
    const stageScale = themeScale > 1
        ? Math.min(themeScale, Math.max(1, Math.round(monitorScale)))
        : 1;

    const logicalWidth = Math.max(320, Math.round(mon.width / stageScale));
    const logicalHeight = Math.max(240, Math.round(mon.height / stageScale));

    let adaptiveEnabled = true;
    let manualBarH = 48;
    try {
        if (settings) {
            adaptiveEnabled = settings.get_boolean('adaptive-dpi-scaling');
            manualBarH = clamp(settings.get_int('taskbar-height'), 34, 60);
        }
    } catch (_e) {
        // Keep defaults
    }

    const density = adaptiveEnabled
        ? computeLogicalDensity(logicalWidth, logicalHeight)
        : clamp(manualBarH / 40.0, 0.85, 1.50);

    const logicalTaskbarHeight = adaptiveEnabled
        ? clamp(Math.round(40 * density), 34, 60)
        : manualBarH;

    // Stage-pixel sizing helper (for St.Widget / St.DrawingArea / positions)
    const toStage = (logicalPx) => Math.max(1, Math.round(logicalPx * stageScale));
    // St.Icon icon_size helper (St.Icon internally multiplies icon_size by St.ThemeContext.scale_factor)
    const toIcon = (logicalPx) => Math.max(10, Math.round((logicalPx * stageScale) / themeScale));

    const taskbarHeight = toStage(logicalTaskbarHeight);
    const orbLogical = clamp(logicalTaskbarHeight - 2, 32, 54);
    const flipLogical = clamp(Math.round(logicalTaskbarHeight * 0.50), 18, 28);
    const btnBaseLogical = clamp(Math.round(58 + (logicalTaskbarHeight - 40) * 1.0), 50, 78);
    const btnMultiLogical = clamp(Math.round(63 + (logicalTaskbarHeight - 40) * 1.125), 54, 84);
    const btnIconLogical = clamp(logicalTaskbarHeight - 14, 20, 36);
    const trayIconLogical = clamp(Math.round(16 + (logicalTaskbarHeight - 40) * 0.375), 14, 22);
    const trayChevLogical = clamp(Math.round(14 + (logicalTaskbarHeight - 40) * 0.25), 12, 18);
    const showDeskLogical = clamp(Math.round(15 + (logicalTaskbarHeight - 40) * 0.125), 14, 20);

    // Start Menu dimensions (2K 1x -> 328+202+30=560 x 692; 1080p 1x -> 284+178+30=492 x 584)
    const smLeftLogical = clamp(Math.round(284 + (density - 1.0) * 220), 252, 376);
    const smRightLogical = clamp(Math.round(178 + (density - 1.0) * 120), 158, 232);
    const smPadLogical = 10;
    const smGapLogical = 10;
    const smAvatarLogical = clamp(Math.round(64 + (density - 1.0) * 50), 56, 86);
    const smAvatarOverhangLogical = Math.round(smAvatarLogical * 0.44);
    const smAppIconLogical = clamp(Math.round(30 + (density - 1.0) * 20), 24, 40);
    const smMaxShellHLogical = Math.max(400, logicalHeight - logicalTaskbarHeight - smAvatarOverhangLogical - 24);
    const smTargetShellHLogical = clamp(Math.round(584 + (density - 1.0) * 540), 460, 760);
    const smShellHLogical = Math.min(smTargetShellHLogical, smMaxShellHLogical);

    const smLeftW = toStage(smLeftLogical);
    const smRightW = toStage(smRightLogical);
    const smFramePad = toStage(smPadLogical);
    const smFrameGap = toStage(smGapLogical);
    const smTotalW = smLeftW + smRightW + smFramePad * 2 + smFrameGap;
    const smAvatarStage = toStage(smAvatarLogical);
    const smAvatarOverhang = toStage(smAvatarOverhangLogical);
    const smShellH = toStage(smShellHLogical);
    const smTotalH = smShellH + smAvatarOverhang;

    // Alt+Tab 2D Aero Glass switcher thumbnail metrics
    const atThumbWLogical = clamp(Math.round(184 * density), 152, 260);
    const atThumbHLogical = clamp(Math.round(112 * density), 92, 160);
    const atCardPadLogical = clamp(Math.round(8 * density), 6, 12);
    const atCardSpacingLogical = clamp(Math.round(10 * density), 8, 14);
    const atThumbW = toStage(atThumbWLogical);
    const atThumbH = toStage(atThumbHLogical);
    const atCardPad = toStage(atCardPadLogical);
    const atCardW = atThumbW + atCardPad * 2 + toStage(8);

    // Aero Peek taskbar thumbnail metrics
    const peekThumbWLogical = clamp(Math.round(184 * density), 160, 256);
    const peekThumbHLogical = clamp(Math.round(110 * density), 94, 152);

    // Desktop icon grid metrics (anchored so density = 1.20 reproduces the tuned 2K baseline exactly)
    const dScale = clamp(density / 1.20, 0.78, 1.22);
    const iconScale = clamp(0.88 + (dScale - 0.833) * 0.72, 0.80, 1.18);
    const buildDeskPreset = (baseIcon, baseTileW, baseTileH, baseCellW, baseCellH, labelClass) => ({
        iconSize: toIcon(Math.round(baseIcon * iconScale)),
        iconStageSize: toStage(Math.round(baseIcon * iconScale)),
        tileW: toStage(Math.round(baseTileW * dScale)),
        tileH: toStage(Math.round(baseTileH * dScale)),
        cellW: toStage(Math.round(baseCellW * dScale)),
        cellH: toStage(Math.round(baseCellH * dScale)),
        labelClass,
    });

    const desktopIcons = {
        padX: toStage(clamp(Math.round(12 * dScale), 8, 18)),
        padY: toStage(clamp(Math.round(12 * dScale), 8, 18)),
        small: buildDeskPreset(32, 78, 80, 84, 86, 'aero7-desktop-label-small'),
        medium: buildDeskPreset(48, 86, 96, 94, 102, ''),
        large: buildDeskPreset(64, 106, 116, 114, 124, 'aero7-desktop-label-large'),
    };

    return {
        monitorIndex: mon.index ?? 0,
        logicalWidth,
        logicalHeight,
        themeScale,
        monitorScale,
        stageScale,
        density,
        adaptiveEnabled,
        logicalTaskbarHeight,
        taskbarHeight,
        startOrbSize: toIcon(orbLogical),
        startOrbStageSize: toStage(orbLogical),
        flip3dIconSize: toIcon(flipLogical),
        taskButtonWidth: toStage(btnBaseLogical),
        taskButtonMultiWidth: toStage(btnMultiLogical),
        taskButtonHeight: Math.max(toStage(28), taskbarHeight - toStage(2)),
        taskButtonIconSize: toIcon(btnIconLogical),
        trayIconSize: toIcon(trayIconLogical),
        trayChevronSize: toIcon(trayChevLogical),
        showDesktopWidth: toStage(showDeskLogical),
        startMenu: {
            leftWidth: smLeftW,
            rightWidth: smRightW,
            framePad: smFramePad,
            frameGap: smFrameGap,
            totalWidth: smTotalW,
            shellHeight: smShellH,
            totalHeight: smTotalH,
            avatarSize: smAvatarStage,
            avatarIconSize: toIcon(smAvatarLogical),
            avatarOverhang: smAvatarOverhang,
            appIconSize: toIcon(smAppIconLogical),
            powerMenuMinWidth: toStage(clamp(Math.round(132 * density), 120, 172)),
        },
        altTab: {
            thumbWidth: atThumbW,
            thumbHeight: atThumbH,
            cardWidth: atCardW,
            cardPadding: atCardPad,
            cardSpacing: toStage(atCardSpacingLogical),
            headerIconSize: toIcon(clamp(Math.round(16 * density), 14, 22)),
            badgeIconSize: toIcon(clamp(Math.round(24 * density), 20, 32)),
            maxPanelWidth: Math.max(atCardW + toStage(40), Math.round(mon.width * 0.86)),
            maxPanelHeight: Math.max(atThumbH + toStage(120), Math.round(mon.height * 0.78)),
        },
        aeroPeek: {
            thumbWidth: toStage(peekThumbWLogical),
            thumbHeight: toStage(peekThumbHLogical),
            headerIconSize: toIcon(clamp(Math.round(15 * density), 14, 20)),
            fallbackIconSize: toIcon(clamp(Math.round(44 * density), 36, 56)),
        },
        desktopIcons,
        signature: `${mon.index ?? 0}:${logicalWidth}x${logicalHeight}:${themeScale}:${stageScale}:${taskbarHeight}:${adaptiveEnabled ? 1 : 0}`,
    };
}

/**
 * Compute safe work area for a monitor, respecting both Mutter workspace struts
 * and the Aero7 taskbar height on that monitor (preventing occlusion by taskbar).
 */
export function getMonitorWorkArea(monitor, settings) {
    const mon = monitor || Main.layoutManager?.primaryMonitor;
    if (!mon) {
        return {
            x: 0,
            y: 0,
            width: 1920,
            height: 1032,
            taskbarHeight: 48,
            hasTaskbar: true,
        };
    }

    const metrics = getMonitorMetrics(mon, settings);
    const hasTaskbar = monitorHasTaskbar(mon, settings);
    const barH = hasTaskbar ? metrics.taskbarHeight : 0;

    let x = mon.x;
    let y = mon.y;
    let right = mon.x + mon.width;
    let bottom = mon.y + mon.height - barH;

    try {
        const ws = global.workspace_manager?.get_active_workspace?.();
        if (ws && typeof ws.get_work_area_for_monitor === 'function' && Number.isInteger(mon.index)) {
            const wa = ws.get_work_area_for_monitor(mon.index);
            if (wa && wa.width > 0 && wa.height > 0) {
                x = Math.max(mon.x, wa.x);
                y = Math.max(mon.y, wa.y);
                right = Math.min(mon.x + mon.width, wa.x + wa.width);
                // Respect whichever bottom margin is stricter (Mutter strut or live Aero7 bar height)
                bottom = Math.min(wa.y + wa.height, mon.y + mon.height - barH);
            }
        }
    } catch (_e) {
        // Fallback to monitor bounds minus Aero7 taskbar height
    }

    return {
        x,
        y,
        width: Math.max(200, right - x),
        height: Math.max(200, bottom - y),
        taskbarHeight: barH,
        hasTaskbar,
    };
}

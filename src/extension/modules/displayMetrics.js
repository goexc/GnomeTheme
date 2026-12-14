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
 * Resolve explicit Windows 7-style DPI scale factor from Aero7 GSettings (`ui-scale-factor`).
 * Decoupled from viewport width/height so resizing a window/VM (e.g. 2560x1440 -> 2554x1244)
 * never shrinks or distorts Start Menu / Taskbar / Desktop Icons.
 */
export function resolveExplicitDpiScale(settings, fallback = 1.25) {
    const safeFallback = Number.isFinite(fallback) && fallback > 0 ? clamp(fallback, 0.75, 2.0) : 1.25;
    if (!settings)
        return safeFallback;
    try {
        const schema = settings.settings_schema;
        if (schema && typeof schema.has_key === 'function' && !schema.has_key('ui-scale-factor'))
            return safeFallback;
        const val = settings.get_double('ui-scale-factor');
        if (Number.isFinite(val) && val >= 0.75 && val <= 2.0)
            return clamp(val, 0.75, 2.0);
    } catch (_e) {
        // Older compiled schema in memory before relogin -> safe default
    }
    return safeFallback;
}

/**
 * Compute resolution-independent Windows 7 DPI logical density multiplier:
 *
 * Path 1 — Native Wayland Compositor Scaling (effectiveScale > 1.05):
 *   Mutter (`scale-monitor-framebuffer` 1.25x/1.50x/1.75x or integer 2x HiDPI) already scales
 *   every logical pixel and font natively. Return constant 1.00 (anti-double-scaling guard),
 *   so physical dimensions remain strictly `base * effectiveScale` regardless of resolution
 *   changes (e.g. 2560x1440@1.25x -> 2048x1152 and 2554x1244@1.25x -> 2043x995 produce
 *   identical 50px physical taskbar and 514x572px physical Start Menu).
 *
 * Path 2 — Unscaled 1.0x Compositor (effectiveScale <= 1.05):
 *   Never interpolate from `logicalHeight`! Honor explicit `explicitScale` (`ui-scale-factor`:
 *   1.00 = 100% 96-DPI baseline default, 1.25 = 125%, 1.50 = 150%), matching Windows 7 `LogPixels`.
 *   Viewport height is ONLY used downstream as an overflow upper-bound clamp on tiny screens.
 */
export function computeLogicalDensity(logicalWidth, logicalHeight, effectiveScale = 1.0, explicitScale = 1.25) {
    const scale = Number.isFinite(effectiveScale) && effectiveScale > 0 ? effectiveScale : 1.0;
    const h = Number.isFinite(logicalHeight) && logicalHeight > 0 ? logicalHeight : 1080;

    // Path 1: native Wayland fractional/HiDPI compositor scaling owns DPI
    if (scale > 1.05)
        return h < 640 ? 0.90 : 1.00;

    // Path 2 (ADR-0003): 100% integer compositor -> honor explicit Win7 125% UI baseline (default 1.25)
    const target = Number.isFinite(explicitScale) && explicitScale > 0
        ? clamp(explicitScale, 0.75, 1.50)
        : 1.25;
    if (h < 640)
        return Math.min(target, 0.90);
    return target;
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
        return clamp(getThemeScaleFactor(), 0.5, 4.0);
    try {
        if (typeof global.display?.get_monitor_scale === 'function' && Number.isInteger(monitor.index)) {
            const s = global.display.get_monitor_scale(monitor.index);
            if (Number.isFinite(s) && s > 0)
                return clamp(s, 0.5, 4.0);
        }
    } catch (_e) {
        // Fall through to geometry_scale
    }
    if (Number.isFinite(monitor.geometry_scale) && monitor.geometry_scale > 0)
        return clamp(monitor.geometry_scale, 0.5, 4.0);
    return clamp(getThemeScaleFactor(), 0.5, 4.0);
}

/**
 * Compute per-monitor physical/logical dimensions and effective scale factor independently.
 * Supports heterogeneous multi-monitor setups such as:
 *   - 1920x1080@1x secondary + 2560x1440@1.25x primary (Wayland logical framebuffer layout)
 *   - 1920x1080@1x secondary + 3840x2160@2x primary (physical integer HiDPI or logical layout)
 */
export function getMonitorScaleInfo(monitor) {
    const mon = monitor || Main.layoutManager?.primaryMonitor || {
        index: 0,
        x: 0,
        y: 0,
        width: 1920,
        height: 1080,
    };

    const stageWidth = Math.max(320, Math.round(Number.isFinite(mon.width) ? mon.width : 1920));
    const stageHeight = Math.max(240, Math.round(Number.isFinite(mon.height) ? mon.height : 1080));
    const themeScale = getThemeScaleFactor();
    const monitorScale = getMonitorScale(mon);
    const isLogicalLayout = themeScale <= 1;

    // Under Wayland logical layout (`scale-monitor-framebuffer`), themeScale === 1 and
    // monitor.width/height are already logical pixels while monitorScale reflects the true
    // per-monitor physical scale (e.g. 1.0, 1.25, 1.5, 2.0).
    // Under integer HiDPI physical layout (themeScale > 1), each monitor's stage coordinates
    // scale by its own monitorScale (clamped to [1, themeScale]).
    const stageScale = isLogicalLayout
        ? 1
        : clamp(monitorScale, 1, themeScale);

    const logicalWidth = isLogicalLayout
        ? stageWidth
        : Math.max(320, Math.round(stageWidth / stageScale));
    const logicalHeight = isLogicalLayout
        ? stageHeight
        : Math.max(240, Math.round(stageHeight / stageScale));

    const physicalWidth = isLogicalLayout
        ? Math.max(320, Math.round(stageWidth * monitorScale))
        : stageWidth;
    const physicalHeight = isLogicalLayout
        ? Math.max(240, Math.round(stageHeight * monitorScale))
        : stageHeight;

    const effectiveScale = isLogicalLayout ? monitorScale : stageScale;
    const isFractional = Math.abs(monitorScale - Math.round(monitorScale)) > 0.01;

    return {
        monitorIndex: mon.index ?? 0,
        themeScale,
        monitorScale,
        stageScale,
        effectiveScale,
        stageWidth,
        stageHeight,
        logicalWidth,
        logicalHeight,
        physicalWidth,
        physicalHeight,
        isLogicalLayout,
        isFractional,
    };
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

    const scaleInfo = getMonitorScaleInfo(mon);
    const {
        themeScale,
        monitorScale,
        stageScale,
        effectiveScale,
        logicalWidth,
        logicalHeight,
        physicalWidth,
        physicalHeight,
        isLogicalLayout,
        isFractional,
    } = scaleInfo;

    let adaptiveEnabled = true;
    let manualBarH = 50;
    try {
        if (settings) {
            adaptiveEnabled = settings.get_boolean('adaptive-dpi-scaling');
            manualBarH = clamp(settings.get_int('taskbar-height'), 34, 60);
        }
    } catch (_e) {
        // Keep defaults
    }

    const explicitUiScale = resolveExplicitDpiScale(settings, 1.25);
    const density = adaptiveEnabled
        ? computeLogicalDensity(logicalWidth, logicalHeight, effectiveScale, explicitUiScale)
        : clamp(manualBarH / 40.0, 0.85, 1.50);

    const logicalTaskbarHeight = adaptiveEnabled
        ? clamp(Math.round(40 * density), 34, 60)
        : manualBarH;

    // Stage-pixel sizing helper (for St.Widget / St.DrawingArea / positions)
    const toStage = (logicalPx) => Math.max(1, Math.round(logicalPx * stageScale));
    // St.Icon icon_size helper (St.Icon internally multiplies icon_size by St.ThemeContext.scale_factor)
    const toIcon = (logicalPx) => Math.max(8, Math.round((logicalPx * stageScale) / themeScale));

    const taskbarHeight = toStage(logicalTaskbarHeight);
    const orbLogical = clamp(logicalTaskbarHeight - 2, 32, 54);
    const flipLogical = clamp(Math.round(logicalTaskbarHeight * 0.50), 18, 28);
    // Win7 Ultimate pixel-verified taskbar icon & slot proportions:
    //   - 1080p@1x (40px bar, density=1.00): 32px pinned/combined icon, 30px wide icon, 60px slot
    //   - 2K@125%  (50px bar, density=1.25): 40px pinned/combined icon, 38px wide icon, 75px slot
    const btnBaseLogical = clamp(Math.round(60 * density), 52, 84);
    const btnMultiLogical = clamp(Math.round(65 * density), 56, 90);
    const btnIconLogical = clamp(Math.round(32 * density), 24, 48);
    const wideBtnLogical = clamp(Math.round(132 * density), 118, 192);
    const wideIconLogical = clamp(Math.round(30 * density), 22, 44);
    const trayIconLogical = clamp(Math.round(16 * density), 14, 24);
    const trayChevLogical = clamp(Math.round(13.6 * density), 12, 20);
    const showDeskLogical = clamp(Math.round(12 * density), 12, 18);

    // Start Menu dimensions (pixel-calibrated 1:1 against Win7 Ultimate SP1 2560x1440 @ 125%):
    //   - 2K@1x (density 1.25): 8 + 318 + 2 + 186 = 514 x 572 (symmetric 8px top/left/bottom glass rim), avatar 68 (overhang 30), appIcon 40, power 86+24=110 x 33, search 35
    //   - 1080p@1x / 2K@1.25x logical (density 1.00): 6 + 254 + 2 + 149 = 411 x 458 (symmetric 6px glass rim), avatar 54 (overhang 24), appIcon 32, power 69+19=88 x 26, search 28
    const smLeftLogical = clamp(Math.round(254.4 * density), 230, 364);
    const smRightLogical = clamp(Math.round(148.8 * density), 134, 216);
    const smPadLogical = clamp(Math.round(6.4 * density), 6, 9);
    const smGapLogical = clamp(Math.round(1.6 * density), 2, 3);
    const smRightPadLeftLogical = Math.max(4, smPadLogical - 2);
    const smAvatarLogical = clamp(Math.round(54.4 * density), 48, 76);
    const smAvatarOverhangLogical = clamp(Math.round(24 * density), 20, 34);
    const smAppIconLogical = clamp(Math.round(32 * density), 28, 44);
    const smMaxShellHLogical = Math.max(380, logicalHeight - logicalTaskbarHeight - smAvatarOverhangLogical - 20);
    const smTargetShellHLogical = clamp(Math.round(457.6 * density), 410, 660);
    const smShellHLogical = Math.min(smTargetShellHLogical, smMaxShellHLogical);
    const smSearchBoxHLogical = clamp(Math.round(28 * density), 24, 40);
    const smPowerMainWLogical = clamp(Math.round(68.8 * density), 62, 98);
    const smPowerArrowWLogical = clamp(Math.round(19.2 * density), 17, 28);
    const smPowerHLogical = clamp(Math.round(26.4 * density), 24, 38);
    const smPlaceItemHLogical = clamp(Math.round(29.6 * density), 27, 42);

    const smLeftW = toStage(smLeftLogical);
    const smRightW = toStage(smRightLogical);
    const smFramePad = toStage(smPadLogical);
    const smFrameGap = toStage(smGapLogical);
    const smRightPadLeft = toStage(smRightPadLeftLogical);
    const smTotalW = smFramePad + smLeftW + smFrameGap + smRightW;
    const smAvatarStage = toStage(smAvatarLogical);
    const smAvatarOverhang = toStage(smAvatarOverhangLogical);
    const smShellH = toStage(smShellHLogical);
    const smTotalH = smShellH + smAvatarOverhang;
    const smPowerMainW = toStage(smPowerMainWLogical);
    const smPowerArrowW = toStage(smPowerArrowWLogical);
    const smPowerH = toStage(smPowerHLogical);
    const smSearchBoxH = toStage(smSearchBoxHLogical);
    const smPlaceItemH = toStage(smPlaceItemHLogical);

    // Alt+Tab 2D Aero Glass switcher thumbnail metrics (clamped to current monitor budget)
    const atThumbWLogical = clamp(Math.round(184 * density), 152, 260);
    const atThumbHLogical = clamp(Math.round(112 * density), 92, 160);
    const atCardPadLogical = clamp(Math.round(8 * density), 6, 12);
    const atCardSpacingLogical = clamp(Math.round(10 * density), 8, 14);
    const atThumbW = toStage(atThumbWLogical);
    const atThumbH = toStage(atThumbHLogical);
    const atCardPad = toStage(atCardPadLogical);
    const atCardW = atThumbW + atCardPad * 2 + toStage(8);
    const safeMonW = Math.max(240, mon.width - toStage(16));
    const safeMonH = Math.max(180, mon.height - taskbarHeight - toStage(24));
    const atMaxPanelW = Math.min(safeMonW, Math.max(atCardW + toStage(32), Math.round(mon.width * 0.86)));
    const atMaxPanelH = Math.min(safeMonH, Math.max(atThumbH + toStage(120), Math.round((mon.height - taskbarHeight) * 0.80)));

    // Aero Peek taskbar thumbnail metrics
    const peekThumbWLogical = clamp(Math.round(184 * density), 160, 256);
    const peekThumbHLogical = clamp(Math.round(110 * density), 94, 152);

    // Desktop icon grid metrics (anchored so density = 1.25 reproduces Win7 2K@125% SysListView32 square
    // hover/selection box: 48px icon, 96x88 1-line box expanding up to 108px for 2-line filenames, 124px vertical pitch;
    // density = 1.00 scales proportionally to Win7 100% DPI)
    const dScale = clamp(density / 1.25, 0.72, 1.20);
    const iconScale = clamp(density / 1.25, 0.72, 1.20);
    const buildDeskPreset = (baseIcon, baseTileW, baseTileMinH, baseTileH, baseCellW, baseCellH, labelClass) => ({
        iconSize: toIcon(Math.round(baseIcon * iconScale)),
        iconStageSize: toStage(Math.round(baseIcon * iconScale)),
        tileW: toStage(Math.round(baseTileW * dScale)),
        tileMinH: toStage(Math.round(baseTileMinH * dScale)),
        tileH: toStage(Math.round(baseTileH * dScale)),
        cellW: toStage(Math.round(baseCellW * dScale)),
        cellH: toStage(Math.round(baseCellH * dScale)),
        labelClass,
    });

    const isDense2k = density >= 1.18;
    const desktopIcons = {
        padX: toStage(clamp(Math.round(12 * dScale), 8, 18)),
        padY: toStage(clamp(Math.round(12 * dScale), 8, 18)),
        densityLabelClass: isDense2k ? 'aero7-desktop-label-125' : '',
        small: buildDeskPreset(32, 88, 76, 92, 96, 104, 'aero7-desktop-label-small'),
        medium: buildDeskPreset(48, 96, 88, 108, 104, 124, ''),
        large: buildDeskPreset(64, 116, 108, 128, 124, 144, 'aero7-desktop-label-large'),
    };

    return {
        monitorIndex: mon.index ?? 0,
        logicalWidth,
        logicalHeight,
        physicalWidth,
        physicalHeight,
        themeScale,
        monitorScale,
        stageScale,
        effectiveScale,
        isLogicalLayout,
        isFractional,
        uiScaleFactor: explicitUiScale,
        density,
        isDense2k,
        adaptiveEnabled,
        logicalTaskbarHeight,
        taskbarHeight,
        toStage,
        toIcon,
        startOrbSize: toIcon(orbLogical),
        startOrbStageSize: toStage(orbLogical),
        flip3dIconSize: toIcon(flipLogical),
        taskButtonWidth: toStage(btnBaseLogical),
        taskButtonMultiWidth: toStage(btnMultiLogical),
        taskButtonHeight: Math.max(toStage(28), taskbarHeight - toStage(2)),
        taskButtonIconSize: toIcon(btnIconLogical),
        taskWideButtonWidth: toStage(wideBtnLogical),
        taskWideButtonIconSize: toIcon(wideIconLogical),
        trayIconSize: toIcon(trayIconLogical),
        trayChevronSize: toIcon(trayChevLogical),
        showDesktopWidth: toStage(showDeskLogical),
        startMenu: {
            leftWidth: smLeftW,
            rightWidth: smRightW,
            framePad: smFramePad,
            frameGap: smFrameGap,
            rightPadLeft: smRightPadLeft,
            totalWidth: smTotalW,
            shellHeight: smShellH,
            totalHeight: smTotalH,
            avatarSize: smAvatarStage,
            avatarIconSize: toIcon(smAvatarLogical),
            avatarOverhang: smAvatarOverhang,
            appIconSize: toIcon(smAppIconLogical),
            searchBoxHeight: smSearchBoxH,
            powerMainWidth: smPowerMainW,
            powerArrowWidth: smPowerArrowW,
            powerTotalWidth: smPowerMainW + smPowerArrowW,
            powerHeight: smPowerH,
            placeItemHeight: smPlaceItemH,
            powerMenuMinWidth: toStage(clamp(Math.round(124 * density), 116, 172)),
        },
        altTab: {
            thumbWidth: atThumbW,
            thumbHeight: atThumbH,
            cardWidth: atCardW,
            cardPadding: atCardPad,
            cardSpacing: toStage(atCardSpacingLogical),
            headerIconSize: toIcon(clamp(Math.round(16 * density), 14, 22)),
            badgeIconSize: toIcon(clamp(Math.round(24 * density), 20, 32)),
            maxPanelWidth: atMaxPanelW,
            maxPanelHeight: atMaxPanelH,
        },
        aeroPeek: {
            thumbWidth: toStage(peekThumbWLogical),
            thumbHeight: toStage(peekThumbHLogical),
            headerIconSize: toIcon(clamp(Math.round(15 * density), 14, 20)),
            fallbackIconSize: toIcon(clamp(Math.round(44 * density), 36, 56)),
            maxPopupWidth: Math.min(safeMonW, Math.max(toStage(220), Math.round(mon.width * 0.92))),
            maxPopupHeight: Math.min(safeMonH, Math.max(toStage(140), Math.round((mon.height - taskbarHeight) * 0.50))),
        },
        windowGlass: {
            classicHeaderHeight: toStage(Math.round(28.8 * density)),
            gtkHeaderHeight: toStage(Math.round(42.4 * density)),
            extendedHeaderHeight: toStage(Math.round(64 * density)),
            bezelThickness: toStage(Math.round(5.6 * density)),
            nonGtkMin: toStage(Math.round(28 * density)),
            nonGtkMax: toStage(Math.round(44 * density)),
        },
        flyouts: {
            actionCenterWidth: toStage(Math.round(310 * density)),
            actionCenterHeight: toStage(Math.round(450 * density)),
            networkWidth: toStage(Math.round(290 * density)),
            networkHeight: toStage(Math.round(370 * density)),
            volumeWidth: toStage(Math.round(126 * density)),
            volumeHeight: toStage(Math.round(272 * density)),
            clockWidth: toStage(Math.round(330 * density)),
            clockHeight: toStage(Math.round(216 * density)),
        },
        desktopIcons,
        signature: `${mon.index ?? 0}:${logicalWidth}x${logicalHeight}:${physicalWidth}x${physicalHeight}:${themeScale}:${monitorScale}:${stageScale}:${taskbarHeight}:${density.toFixed(2)}:${explicitUiScale.toFixed(2)}:${adaptiveEnabled ? 1 : 0}`,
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
            height: 1030,
            taskbarHeight: 50,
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
            if (wa && wa.width > 0 && wa.height > 0 &&
                wa.x < mon.x + mon.width && wa.x + wa.width > mon.x &&
                wa.y < mon.y + mon.height && wa.y + wa.height > mon.y) {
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

    const safeW = Math.max(1, Math.min(mon.width, Math.max(Math.min(200, mon.width), right - x)));
    const safeH = Math.max(1, Math.min(mon.height, Math.max(Math.min(200, mon.height), bottom - y)));

    return {
        x,
        y,
        width: safeW,
        height: safeH,
        taskbarHeight: barH,
        hasTaskbar,
    };
}

/**
 * Convert a monitor's work area into edge insets relative to the monitor geometry.
 */
export function getWorkAreaInsets(monitor, workArea) {
    if (!monitor || !workArea)
        return { top: 0, right: 0, bottom: 0, left: 0 };
    return {
        left: Math.max(0, Math.round(workArea.x - monitor.x)),
        top: Math.max(0, Math.round(workArea.y - monitor.y)),
        right: Math.max(0, Math.round((monitor.x + monitor.width) - (workArea.x + workArea.width))),
        bottom: Math.max(
            Math.max(0, Math.round(workArea.taskbarHeight || 0)),
            Math.max(0, Math.round((monitor.y + monitor.height) - (workArea.y + workArea.height)))
        ),
    };
}

/**
 * Clamp a stage-space rectangle (x, y, w, h) safely within `monitor`, honoring bottom
 * `taskbarInset` (a number in stage px, or an inset object `{ top, right, bottom, left, margin }`)
 * and optional `edgeMargin`. Never allows negative/out-of-monitor overflow or inverted dimensions.
 */
export function clampRectToMonitor(x, y, w, h, monitor, taskbarInset = 0, edgeMargin = 0) {
    const safeX = Number.isFinite(x) ? x : 0;
    const safeY = Number.isFinite(y) ? y : 0;
    const safeW = Number.isFinite(w) && w > 0 ? w : 1;
    const safeH = Number.isFinite(h) && h > 0 ? h : 1;

    const mon = monitor || getMonitorAtPoint(safeX, safeY) || Main.layoutManager?.primaryMonitor || {
        index: 0,
        x: 0,
        y: 0,
        width: 1920,
        height: 1080,
    };

    let top = 0;
    let right = 0;
    let bottom = 0;
    let left = 0;
    let margin = Number.isFinite(edgeMargin) ? Math.max(0, edgeMargin) : 0;

    if (typeof taskbarInset === 'number') {
        bottom = Number.isFinite(taskbarInset) ? Math.max(0, taskbarInset) : 0;
    } else if (taskbarInset && typeof taskbarInset === 'object') {
        top = Number.isFinite(taskbarInset.top) ? Math.max(0, taskbarInset.top) : 0;
        right = Number.isFinite(taskbarInset.right) ? Math.max(0, taskbarInset.right) : 0;
        const rawBottom = Number.isFinite(taskbarInset.bottom)
            ? taskbarInset.bottom
            : (Number.isFinite(taskbarInset.taskbarHeight) ? taskbarInset.taskbarHeight : 0);
        bottom = Math.max(0, rawBottom);
        left = Number.isFinite(taskbarInset.left) ? Math.max(0, taskbarInset.left) : 0;
        if (Number.isFinite(taskbarInset.margin))
            margin = Math.max(margin, taskbarInset.margin);
    }

    const leftPad = Math.round(left + margin);
    const topPad = Math.round(top + margin);
    const rightPad = Math.round(right + margin);
    const bottomPad = Math.round(bottom + margin);

    const minX = mon.x + Math.min(leftPad, Math.max(0, mon.width - 1));
    const minY = mon.y + Math.min(topPad, Math.max(0, mon.height - 1));
    const availW = Math.max(1, mon.width - leftPad - rightPad);
    const availH = Math.max(1, mon.height - topPad - bottomPad);

    const clampedW = Math.max(1, Math.min(Math.round(safeW), availW));
    const clampedH = Math.max(1, Math.min(Math.round(safeH), availH));

    const maxX = Math.max(minX, mon.x + mon.width - rightPad - clampedW);
    const maxY = Math.max(minY, mon.y + mon.height - bottomPad - clampedH);

    const reqX = Math.round(safeX);
    const reqY = Math.round(safeY);
    const clampedX = clamp(reqX, minX, maxX);
    const clampedY = clamp(reqY, minY, maxY);

    return {
        x: clampedX,
        y: clampedY,
        width: clampedW,
        height: clampedH,
        monitor: mon,
        availWidth: availW,
        availHeight: availH,
        clamped: clampedX !== reqX || clampedY !== reqY ||
                 clampedW !== Math.round(safeW) || clampedH !== Math.round(safeH),
    };
}

/**
 * Compute aspect-ratio-preserving preview dimensions fitting strictly inside [maxW, maxH].
 * Guarantees no axis-independent distortion and zero overflow across heterogeneous monitor scales.
 */
export function fitAspectSize(srcW, srcH, maxW, maxH, options = {}) {
    const safeMaxW = Math.max(1, Math.floor(Number.isFinite(maxW) ? maxW : 1));
    const safeMaxH = Math.max(1, Math.floor(Number.isFinite(maxH) ? maxH : 1));
    const safeSrcW = Number.isFinite(srcW) && srcW > 0 ? srcW : safeMaxW;
    const safeSrcH = Number.isFinite(srcH) && srcH > 0 ? srcH : safeMaxH;
    const allowUpscale = Boolean(options.allowUpscale);
    const minW = Math.min(safeMaxW, Math.max(1, Math.floor(options.minW ?? 16)));
    const minH = Math.min(safeMaxH, Math.max(1, Math.floor(options.minH ?? 16)));

    const maxFitScale = Math.min(safeMaxW / safeSrcW, safeMaxH / safeSrcH);
    let scale = allowUpscale ? maxFitScale : Math.min(maxFitScale, 1.0);

    // If a tiny window falls below minW/minH, scale uniformly without ever exceeding maxFitScale
    if (safeSrcW * scale < minW || safeSrcH * scale < minH) {
        const boostScale = Math.max(minW / safeSrcW, minH / safeSrcH);
        scale = Math.min(boostScale, maxFitScale);
    }

    const width = clamp(Math.round(safeSrcW * scale), 1, safeMaxW);
    const height = clamp(Math.round(safeSrcH * scale), 1, safeMaxH);
    return { width, height, scale };
}

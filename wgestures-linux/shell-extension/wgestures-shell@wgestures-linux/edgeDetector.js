import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const VALID_CORNERS = new Set(['left_top', 'right_top', 'left_bottom', 'right_bottom']);
const VALID_EDGES = new Set(['left', 'top', 'right', 'bottom']);
const CORNER_EDGES = {
    left_top: ['left', 'top'],
    right_top: ['right', 'top'],
    left_bottom: ['left', 'bottom'],
    right_bottom: ['right', 'bottom'],
};

// Spec constants (FEATURE_SPEC.md §3)
const CORNER_HIT_PX = 3;
const CORNER_DWELL_MS = 30;
const CORNER_REARM_MARGIN_PX = 24;
const CORNER_COOLDOWN_MS = 400;

const EDGE_BAND_PX = 4;
const EDGE_HYSTERESIS_PX = 8;
const RUB_WINDOW_MS = 700;
const RUB_MIN_LEG_PX = 40;
const RUB_REQUIRED_REVERSALS = 2;
const RUB_COOLDOWN_MS = 800;

const NEAR_ZONE_PX = 30;
const STATIONARY_POLL_MS = 350;
const IDLE_POLL_MS = 200;
const NEAR_IDLE_POLL_MS = 100;
const ACTIVE_POLL_MS = 25;
const MOTION_ACTIVE_WINDOW_MS = 250;
const SEAM_TOLERANCE_PX = 2;

function getNowMs() {
    return Math.floor(GLib.get_monotonic_time() / 1000);
}

function findMonitorAtPoint(monitors, x, y) {
    for (let i = 0; i < monitors.length; i++) {
        const m = monitors[i];
        if (x >= m.x && x < m.x + m.width && y >= m.y && y < m.y + m.height)
            return {index: i, monitor: m};
    }
    return null;
}

/**
 * Determine whether a monitor's edge at coordinate (x, y) is a true physical outer boundary
 * rather than an interior shared seam bordering an adjacent monitor.
 */
export function isPhysicalOuterEdge(monitors, monIdx, edge, x, y) {
    const mon = monitors[monIdx];
    if (!mon)
        return false;

    for (let j = 0; j < monitors.length; j++) {
        if (j === monIdx)
            continue;
        const other = monitors[j];
        switch (edge) {
        case 'left':
            if (Math.abs((other.x + other.width) - mon.x) <= SEAM_TOLERANCE_PX &&
                y >= other.y - SEAM_TOLERANCE_PX &&
                y < other.y + other.height + SEAM_TOLERANCE_PX)
                return false;
            break;
        case 'right':
            if (Math.abs(other.x - (mon.x + mon.width)) <= SEAM_TOLERANCE_PX &&
                y >= other.y - SEAM_TOLERANCE_PX &&
                y < other.y + other.height + SEAM_TOLERANCE_PX)
                return false;
            break;
        case 'top':
            if (Math.abs((other.y + other.height) - mon.y) <= SEAM_TOLERANCE_PX &&
                x >= other.x - SEAM_TOLERANCE_PX &&
                x < other.x + other.width + SEAM_TOLERANCE_PX)
                return false;
            break;
        case 'bottom':
            if (Math.abs(other.y - (mon.y + mon.height)) <= SEAM_TOLERANCE_PX &&
                x >= other.x - SEAM_TOLERANCE_PX &&
                x < other.x + other.width + SEAM_TOLERANCE_PX)
                return false;
            break;
        default:
            return false;
        }
    }

    return true;
}

/**
 * Return the anchor pixel coordinate of a monitor corner for physical seam checks.
 */
function cornerAnchorPoint(mon, corner) {
    switch (corner) {
    case 'left_top':
        return [mon.x, mon.y];
    case 'right_top':
        return [mon.x + mon.width - 1, mon.y];
    case 'left_bottom':
        return [mon.x, mon.y + mon.height - 1];
    case 'right_bottom':
        return [mon.x + mon.width - 1, mon.y + mon.height - 1];
    default:
        return [mon.x, mon.y];
    }
}

/**
 * Determine whether a monitor's corner is a true physical outer corner
 * (both adjacent edges are physical outer boundaries, never an interior multi-monitor seam).
 */
export function isPhysicalOuterCorner(monitors, monIdx, corner, x, y) {
    const pair = CORNER_EDGES[corner];
    if (!pair)
        return false;
    const mon = monitors[monIdx];
    if (!mon)
        return false;
    const [ax, ay] = (Number.isFinite(x) && Number.isFinite(y))
        ? [x, y]
        : cornerAnchorPoint(mon, corner);
    return isPhysicalOuterEdge(monitors, monIdx, pair[0], ax, ay) &&
        isPhysicalOuterEdge(monitors, monIdx, pair[1], ax, ay);
}

function detectCornerInMonitor(mon, x, y, hitPx) {
    const inLeft = x >= mon.x && x < mon.x + hitPx;
    const inRight = x >= mon.x + mon.width - hitPx && x < mon.x + mon.width;
    const inTop = y >= mon.y && y < mon.y + hitPx;
    const inBottom = y >= mon.y + mon.height - hitPx && y < mon.y + mon.height;

    if (inLeft && inTop)
        return 'left_top';
    if (inRight && inTop)
        return 'right_top';
    if (inLeft && inBottom)
        return 'left_bottom';
    if (inRight && inBottom)
        return 'right_bottom';
    return null;
}

function distanceFromCorner(mon, corner, x, y) {
    let cx = mon.x;
    let cy = mon.y;
    switch (corner) {
    case 'left_top':
        cx = mon.x;
        cy = mon.y;
        break;
    case 'right_top':
        cx = mon.x + mon.width - 1;
        cy = mon.y;
        break;
    case 'left_bottom':
        cx = mon.x;
        cy = mon.y + mon.height - 1;
        break;
    case 'right_bottom':
        cx = mon.x + mon.width - 1;
        cy = mon.y + mon.height - 1;
        break;
    default:
        return Infinity;
    }
    return Math.hypot(x - cx, y - cy);
}

export class EdgeDetector {
    constructor({onHotCorner, onEdgeRubbed, isSuppressed}) {
        this._onHotCorner = onHotCorner;
        this._onEdgeRubbed = onEdgeRubbed;
        this._isSuppressed = isSuppressed;
        this._destroyed = false;

        this._config = {
            enable_hot_corners: false,
            enable_rub_edges: false,
            active_corners: new Set(),
            active_edges: new Set(),
            disable_in_fullscreen: false,
            override_gnome_top_left: false,
        };

        this._pollTimerId = 0;
        this._currentIntervalMs = 0;
        this._stageMotionId = 0;
        this._lastPointerX = -1;
        this._lastPointerY = -1;
        this._lastMotionMs = 0;
        this._lastStageWakeMs = 0;

        // Hot-corner state
        this._dwellCorner = null;
        this._dwellMonitor = -1;
        this._dwellSinceMs = 0;
        this._armedAfterCorner = null; // {corner, monitor} awaiting 24px exit margin
        this._cornerCooldownUntilMs = 0;

        // Rub-edge state
        this._rubEdge = null;
        this._rubMonitor = -1;
        this._rubAnchor = 0;
        this._rubExtreme = 0;
        this._rubDir = 0;
        this._rubReversals = [];
        this._rubCooldownUntilMs = 0;

        // GNOME native top-left hot corner override state (lossless restoration)
        this._hotCornersChangedId = 0;
        this._patchedHotCorners = new Map();
    }

    setHotZoneConfig(configJson) {
        if (this._destroyed)
            return false;

        let parsed = {};
        if (typeof configJson === 'string' && configJson.trim().length > 0) {
            try {
                parsed = JSON.parse(configJson) || {};
            } catch (e) {
                console.error(`[wgestures-shell] Invalid SetHotZoneConfig JSON: ${e}`);
                return false;
            }
        }

        const activeCorners = new Set();
        if (Array.isArray(parsed.active_corners)) {
            for (const c of parsed.active_corners) {
                if (VALID_CORNERS.has(c))
                    activeCorners.add(c);
            }
        }

        const activeEdges = new Set();
        if (Array.isArray(parsed.active_edges)) {
            for (const e of parsed.active_edges) {
                if (VALID_EDGES.has(e))
                    activeEdges.add(e);
            }
        }

        const overrideTopLeft = parsed.override_gnome_top_left !== undefined
            ? Boolean(parsed.override_gnome_top_left)
            : Boolean(parsed.override_gnome_top_left_corner);

        this._config = {
            enable_hot_corners: Boolean(parsed.enable_hot_corners),
            enable_rub_edges: Boolean(parsed.enable_rub_edges),
            active_corners: activeCorners,
            active_edges: activeEdges,
            disable_in_fullscreen: Boolean(parsed.disable_in_fullscreen),
            override_gnome_top_left: overrideTopLeft,
        };

        this._resetCornerTransient();
        this._resetRubState();
        this._syncGnomeTopLeftOverride();
        this._syncPollingTimer();
        return true;
    }

    onMonitorsChanged() {
        if (this._destroyed)
            return;
        this._resetCornerTransient();
        this._resetRubState();
        this._syncGnomeTopLeftOverride();
    }

    _hasAnyActiveZone() {
        const cornersActive = this._config.enable_hot_corners && this._config.active_corners.size > 0;
        const edgesActive = this._config.enable_rub_edges && this._config.active_edges.size > 0;
        return cornersActive || edgesActive;
    }

    _syncPollingTimer() {
        if (this._destroyed || !this._hasAnyActiveZone()) {
            this._stopPollTimer();
            this._disconnectStageMotion();
            return;
        }
        this._connectStageMotion();
        if (!this._pollTimerId)
            this._schedulePoll(IDLE_POLL_MS);
    }

    _connectStageMotion() {
        if (this._destroyed || this._stageMotionId || !global.stage?.connect)
            return;
        try {
            this._stageMotionId = global.stage.connect('captured-event', (_actor, event) => {
                if (this._destroyed || !event)
                    return Clutter.EVENT_PROPAGATE;
                if (event.type() !== Clutter.EventType.MOTION)
                    return Clutter.EVENT_PROPAGATE;
                const nowMs = getNowMs();
                this._lastMotionMs = nowMs;
                // Only wake early when backed off to slower idle/stationary cadence
                if (this._currentIntervalMs > ACTIVE_POLL_MS &&
                    (nowMs - this._lastStageWakeMs) >= ACTIVE_POLL_MS) {
                    this._lastStageWakeMs = nowMs;
                    this._tick();
                }
                return Clutter.EVENT_PROPAGATE;
            });
        } catch {
            this._stageMotionId = 0;
        }
    }

    _disconnectStageMotion() {
        if (this._stageMotionId && global.stage?.disconnect) {
            try {
                global.stage.disconnect(this._stageMotionId);
            } catch {
                // ignore if stage already tearing down
            }
            this._stageMotionId = 0;
        }
    }

    _stopPollTimer() {
        if (this._pollTimerId) {
            GLib.Source.remove(this._pollTimerId);
            this._pollTimerId = 0;
        }
        this._currentIntervalMs = 0;
    }

    _schedulePoll(intervalMs) {
        if (this._destroyed)
            return;
        if (this._pollTimerId && this._currentIntervalMs === intervalMs)
            return;

        this._stopPollTimer();
        this._currentIntervalMs = intervalMs;
        this._pollTimerId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, intervalMs, () => {
            if (this._destroyed || !this._hasAnyActiveZone()) {
                this._pollTimerId = 0;
                this._currentIntervalMs = 0;
                return GLib.SOURCE_REMOVE;
            }
            this._tick();
            return GLib.SOURCE_CONTINUE;
        });
    }

    _isMonitorInFullscreen(monIdx) {
        if (!this._config.disable_in_fullscreen)
            return false;

        try {
            if (typeof global.display.get_monitor_in_fullscreen === 'function' &&
                global.display.get_monitor_in_fullscreen(monIdx))
                return true;
        } catch {
            // Fallback below
        }

        const focusWin = global.display.get_focus_window?.();
        if (focusWin && focusWin.is_fullscreen() && focusWin.get_monitor() === monIdx)
            return true;

        return false;
    }

    _isNearAnyActiveZone(monitors, monIdx, mon, x, y) {
        if (this._config.enable_hot_corners && this._config.active_corners.size > 0) {
            for (const corner of this._config.active_corners) {
                if (distanceFromCorner(mon, corner, x, y) <= NEAR_ZONE_PX) {
                    const [cx, cy] = cornerAnchorPoint(mon, corner);
                    if (isPhysicalOuterCorner(monitors, monIdx, corner, cx, cy))
                        return true;
                }
            }
        }

        if (this._config.enable_rub_edges && this._config.active_edges.size > 0) {
            if (this._config.active_edges.has('left') &&
                (x - mon.x) <= NEAR_ZONE_PX &&
                isPhysicalOuterEdge(monitors, monIdx, 'left', x, y))
                return true;
            if (this._config.active_edges.has('right') &&
                (mon.x + mon.width - 1 - x) <= NEAR_ZONE_PX &&
                isPhysicalOuterEdge(monitors, monIdx, 'right', x, y))
                return true;
            if (this._config.active_edges.has('top') &&
                (y - mon.y) <= NEAR_ZONE_PX &&
                isPhysicalOuterEdge(monitors, monIdx, 'top', x, y))
                return true;
            if (this._config.active_edges.has('bottom') &&
                (mon.y + mon.height - 1 - y) <= NEAR_ZONE_PX &&
                isPhysicalOuterEdge(monitors, monIdx, 'bottom', x, y))
                return true;
        }

        return false;
    }

    _tick() {
        if (this._isSuppressed?.()) {
            this._resetCornerTransient();
            this._resetRubState();
            this._schedulePoll(IDLE_POLL_MS);
            return;
        }

        const monitors = Main.layoutManager.monitors || [];
        if (monitors.length === 0) {
            this._schedulePoll(IDLE_POLL_MS);
            return;
        }

        const [x, y] = global.get_pointer();
        const nowMs = getNowMs();
        const moved = x !== this._lastPointerX || y !== this._lastPointerY;
        if (moved) {
            this._lastPointerX = x;
            this._lastPointerY = y;
            this._lastMotionMs = nowMs;
        }
        const recentlyMoved = moved || (nowMs - this._lastMotionMs) <= MOTION_ACTIVE_WINDOW_MS;

        const located = findMonitorAtPoint(monitors, x, y);
        if (!located) {
            this._resetCornerTransient();
            this._resetRubState();
            this._schedulePoll(STATIONARY_POLL_MS);
            return;
        }

        const {index: monIdx, monitor: mon} = located;

        if (this._isMonitorInFullscreen(monIdx)) {
            this._resetCornerTransient();
            this._resetRubState();
            this._schedulePoll(STATIONARY_POLL_MS);
            return;
        }

        if (this._config.enable_hot_corners && this._config.active_corners.size > 0)
            this._processHotCorners(monitors, monIdx, mon, x, y, nowMs);

        if (this._config.enable_rub_edges && this._config.active_edges.size > 0)
            this._processRubEdges(monitors, monIdx, mon, x, y, nowMs);

        // Adaptive polling cadence: fast only while actively dwelling/rubbing or moving near a physical outer zone;
        // smoothly backs off to 100ms (near-stationary), 200ms (moving elsewhere), or 350ms (idle stationary).
        const activelyTracking = this._dwellCorner !== null || this._rubEdge !== null;
        const nearActive = activelyTracking || this._isNearAnyActiveZone(monitors, monIdx, mon, x, y);
        let nextInterval = STATIONARY_POLL_MS;
        if (activelyTracking || (nearActive && recentlyMoved))
            nextInterval = ACTIVE_POLL_MS;
        else if (nearActive)
            nextInterval = NEAR_IDLE_POLL_MS;
        else if (recentlyMoved)
            nextInterval = IDLE_POLL_MS;
        this._schedulePoll(nextInterval);
    }

    _processHotCorners(monitors, monIdx, mon, x, y, nowMs) {
        // Require leaving corner by safety margin (24px) before re-arming the same corner.
        if (this._armedAfterCorner) {
            const {corner: prevCorner, monitor: prevMonIdx} = this._armedAfterCorner;
            const prevMon = monitors[prevMonIdx];
            if (!prevMon || prevMonIdx !== monIdx ||
                distanceFromCorner(prevMon, prevCorner, x, y) >= CORNER_REARM_MARGIN_PX) {
                this._armedAfterCorner = null;
            }
        }

        const hitCorner = detectCornerInMonitor(mon, x, y, CORNER_HIT_PX);
        if (!hitCorner ||
            !this._config.active_corners.has(hitCorner) ||
            !isPhysicalOuterCorner(monitors, monIdx, hitCorner, x, y)) {
            this._resetCornerTransient();
            return;
        }

        // Still inside the previously triggered corner's guard zone
        if (this._armedAfterCorner &&
            this._armedAfterCorner.corner === hitCorner &&
            this._armedAfterCorner.monitor === monIdx) {
            return;
        }

        if (nowMs < this._cornerCooldownUntilMs)
            return;

        if (this._dwellCorner !== hitCorner || this._dwellMonitor !== monIdx) {
            this._dwellCorner = hitCorner;
            this._dwellMonitor = monIdx;
            this._dwellSinceMs = nowMs;
            return;
        }

        if ((nowMs - this._dwellSinceMs) >= CORNER_DWELL_MS) {
            this._armedAfterCorner = {corner: hitCorner, monitor: monIdx};
            this._cornerCooldownUntilMs = nowMs + CORNER_COOLDOWN_MS;
            this._resetCornerTransient();
            this._onHotCorner?.(hitCorner, monIdx);
        }
    }

    _detectOuterEdgeBand(monitors, monIdx, mon, x, y, bandPx) {
        const candidates = [
            {edge: 'left', dist: x - mon.x},
            {edge: 'right', dist: (mon.x + mon.width - 1) - x},
            {edge: 'top', dist: y - mon.y},
            {edge: 'bottom', dist: (mon.y + mon.height - 1) - y},
        ];

        // Pick closest active physical outer edge within bandPx.
        let bestEdge = null;
        let bestDist = Infinity;
        for (const c of candidates) {
            if (c.dist < 0 || c.dist >= bandPx)
                continue;
            if (!this._config.active_edges.has(c.edge))
                continue;
            if (!isPhysicalOuterEdge(monitors, monIdx, c.edge, x, y))
                continue;
            if (c.dist < bestDist) {
                bestDist = c.dist;
                bestEdge = c.edge;
            }
        }
        return bestEdge;
    }

    _isWithinEdgeHysteresis(monitors, monIdx, mon, edge, x, y) {
        let dist = Infinity;
        switch (edge) {
        case 'left':
            dist = x - mon.x;
            break;
        case 'right':
            dist = (mon.x + mon.width - 1) - x;
            break;
        case 'top':
            dist = y - mon.y;
            break;
        case 'bottom':
            dist = (mon.y + mon.height - 1) - y;
            break;
        default:
            return false;
        }
        return dist >= 0 && dist < EDGE_HYSTERESIS_PX &&
            isPhysicalOuterEdge(monitors, monIdx, edge, x, y);
    }

    _processRubEdges(monitors, monIdx, mon, x, y, nowMs) {
        if (nowMs < this._rubCooldownUntilMs) {
            this._resetRubState();
            return;
        }

        // If already tracking an edge on this monitor, allow slight hysteresis (8px) to avoid drops.
        let activeEdge = null;
        if (this._rubEdge && this._rubMonitor === monIdx &&
            this._config.active_edges.has(this._rubEdge) &&
            this._isWithinEdgeHysteresis(monitors, monIdx, mon, this._rubEdge, x, y)) {
            activeEdge = this._rubEdge;
        } else {
            activeEdge = this._detectOuterEdgeBand(monitors, monIdx, mon, x, y, EDGE_BAND_PX);
        }

        if (!activeEdge) {
            this._resetRubState();
            return;
        }

        const coord = (activeEdge === 'left' || activeEdge === 'right') ? y : x;

        if (this._rubEdge !== activeEdge || this._rubMonitor !== monIdx) {
            this._rubEdge = activeEdge;
            this._rubMonitor = monIdx;
            this._rubAnchor = coord;
            this._rubExtreme = coord;
            this._rubDir = 0;
            this._rubReversals = [];
            return;
        }

        // Prune reversals outside the 700ms sliding window.
        const cutoff = nowMs - RUB_WINDOW_MS;
        while (this._rubReversals.length > 0 && this._rubReversals[0] < cutoff)
            this._rubReversals.shift();

        if (this._rubDir === 0) {
            const delta = coord - this._rubAnchor;
            if (Math.abs(delta) >= RUB_MIN_LEG_PX) {
                this._rubDir = delta > 0 ? 1 : -1;
                this._rubExtreme = coord;
            }
            return;
        }

        // Continuing in current direction -> extend extreme.
        if ((coord - this._rubExtreme) * this._rubDir > 0) {
            this._rubExtreme = coord;
            return;
        }

        // Reversed by >= 40px from extreme -> count a valid reversal.
        if ((this._rubExtreme - coord) * this._rubDir >= RUB_MIN_LEG_PX) {
            this._rubReversals.push(nowMs);
            this._rubDir = -this._rubDir;
            this._rubAnchor = this._rubExtreme;
            this._rubExtreme = coord;

            while (this._rubReversals.length > 0 && this._rubReversals[0] < cutoff)
                this._rubReversals.shift();

            if (this._rubReversals.length >= RUB_REQUIRED_REVERSALS) {
                const triggeredEdge = this._rubEdge;
                const triggeredMon = this._rubMonitor;
                this._rubCooldownUntilMs = nowMs + RUB_COOLDOWN_MS;
                this._resetRubState();
                this._onEdgeRubbed?.(triggeredEdge, triggeredMon);
            }
        }
    }

    _resetCornerTransient() {
        this._dwellCorner = null;
        this._dwellMonitor = -1;
        this._dwellSinceMs = 0;
    }

    _resetRubState() {
        this._rubEdge = null;
        this._rubMonitor = -1;
        this._rubAnchor = 0;
        this._rubExtreme = 0;
        this._rubDir = 0;
        this._rubReversals = [];
    }

    // --- GNOME Native Top-Left Overview Hot Corner Override ---

    _shouldOverrideGnomeTopLeft() {
        return !this._destroyed &&
            this._config.enable_hot_corners &&
            this._config.override_gnome_top_left &&
            this._config.active_corners.has('left_top');
    }

    _syncGnomeTopLeftOverride() {
        if (this._shouldOverrideGnomeTopLeft())
            this._applyGnomeTopLeftOverride();
        else
            this._restoreGnomeTopLeftOverride();
    }

    _applyGnomeTopLeftOverride() {
        if (!this._hotCornersChangedId && Main.layoutManager) {
            this._hotCornersChangedId = Main.layoutManager.connect('hot-corners-changed', () => {
                if (this._shouldOverrideGnomeTopLeft())
                    this._patchExistingHotCorners();
            });
        }
        this._patchExistingHotCorners();
    }

    _patchExistingHotCorners() {
        const corners = Main.layoutManager?.hotCorners;
        if (!Array.isArray(corners))
            return;

        // Clean stale entries no longer in Main.layoutManager.hotCorners
        const activeSet = new Set(corners.filter(Boolean));
        for (const corner of [...this._patchedHotCorners.keys()]) {
            if (!activeSet.has(corner))
                this._patchedHotCorners.delete(corner);
        }

        for (const corner of corners) {
            if (!corner || this._patchedHotCorners.has(corner))
                continue;
            const entry = {
                origToggle: typeof corner._toggleOverview === 'function'
                    ? corner._toggleOverview
                    : null,
            };
            this._patchedHotCorners.set(corner, entry);

            try {
                if (typeof corner.setBarrierSize === 'function')
                    corner.setBarrierSize(0);
            } catch {
                // ignore barrier teardown errors
            }

            if (entry.origToggle)
                corner._toggleOverview = () => {};
        }
    }

    _restoreGnomeTopLeftOverride() {
        const hadOverride = this._hotCornersChangedId !== 0 || this._patchedHotCorners.size > 0;

        if (this._hotCornersChangedId && Main.layoutManager) {
            Main.layoutManager.disconnect(this._hotCornersChangedId);
            this._hotCornersChangedId = 0;
        }

        const restoreSize = Main.layoutManager?.panelBox?.height ?? 0;
        for (const [corner, entry] of this._patchedHotCorners.entries()) {
            try {
                if (entry.origToggle)
                    corner._toggleOverview = entry.origToggle;
                if (typeof corner.setBarrierSize === 'function' && restoreSize > 0)
                    corner.setBarrierSize(restoreSize);
            } catch {
                // Corner actor may have been destroyed during monitor reconfiguration
            }
        }
        this._patchedHotCorners.clear();

        if (hadOverride && typeof Main.layoutManager?._updateHotCorners === 'function') {
            try {
                Main.layoutManager._updateHotCorners();
            } catch {
                // ignore if layoutManager is tearing down
            }
        }
    }

    destroy() {
        this._destroyed = true;
        this._stopPollTimer();
        this._disconnectStageMotion();
        this._restoreGnomeTopLeftOverride();
        this._resetCornerTransient();
        this._resetRubState();
        this._armedAfterCorner = null;
        this._onHotCorner = null;
        this._onEdgeRubbed = null;
        this._isSuppressed = null;
    }
}

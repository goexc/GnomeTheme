// Aero7 Glass - Dynamic Window Effects:
// 1. Aero Shake & Win+Home (horizontal drag wiggle / keyboard minimize-restore of other windows)
// 2. Aero Snap Glass Ripple (translucent frosted tiling preview + water-ripple pulse)
// 3. Win7 DWM window open / close / minimize / unminimize / maximize-unmaximize elastic transitions
// 4. Aero Stretch vertical maximize (top/bottom edge double-click) + two-stage Win+Down

import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import Graphene from 'gi://Graphene';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import { getMonitorByIndex, getMonitorMetrics } from './displayMetrics.js';

const VERTICAL_STRETCH_DBLCLICK_MS = 380;
const GADGET_FLOAT_TAG = '[aero7-gadget-float]';

export class AeroEffectsManager {
    constructor(settings) {
        this._settings = settings;
        this._signals = [];
        this._shakePollId = 0;
        this._shakenWin = null;
        this._shakeMinimized = [];
        this._shakeWindowSignals = new Map();
        this._origTileShow = null;
        this._rippleActors = new Set();
        this._idleSourceIds = new Set();
        this._lastResizeEdgeClick = null;
        this._unmaximizeBound = false;
        this._animState = new Map(); // actor -> { gen: number, origPivot: [number, number] }
        this._destroyed = false;
    }

    enable() {
        this._destroyed = false;
        this._hookAeroShake();
        this._hookVerticalMaximize();
        this._hookAeroSnapRipple();
        this._hookWindowAnimations();
        this._syncUnmaximizeBinding();

        try {
            const vertKeyId = this._settings.connect('changed::enable-vertical-maximize', () => {
                this._syncUnmaximizeBinding();
            });
            if (vertKeyId)
                this._signals.push([this._settings, vertKeyId]);
        } catch (_e) {
            // Keep settings listener strictly fail-safe
        }
    }

    updateSettings() {
        if (this._destroyed)
            return;
        this._syncUnmaximizeBinding();
    }

    _scheduleIdle(callback) {
        let sourceId = 0;
        sourceId = GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
            this._idleSourceIds.delete(sourceId);
            if (!this._destroyed) {
                try {
                    callback();
                } catch (_e) {
                    // Keep deferred window op strictly fail-safe
                }
            }
            return GLib.SOURCE_REMOVE;
        });
        if (sourceId)
            this._idleSourceIds.add(sourceId);
        return sourceId;
    }

    _clearIdleSources() {
        for (const id of this._idleSourceIds) {
            try {
                GLib.Source.remove(id);
            } catch (_e) {
                // Already removed
            }
        }
        this._idleSourceIds.clear();
    }

    _hookAeroShake() {
        const beginId = global.display.connect('grab-op-begin', (_display, win, op) => {
            if (!this._settings.get_boolean('enable-aero-shake'))
                return;
            if (!win || op !== Meta.GrabOp.MOVING)
                return;
            this._startShakeWatch(win);
        });
        this._signals.push([global.display, beginId]);

        const endId = global.display.connect('grab-op-end', () => {
            this._stopShakeWatch();
        });
        this._signals.push([global.display, endId]);
    }

    _startShakeWatch(win) {
        this._stopShakeWatch();
        const initRect = win.get_frame_rect();
        let lastX = initRect.x;
        let lastY = initRect.y;
        let lastDir = 0;
        const reversals = [];
        let cooldownUntil = 0;

        let thresholdPx = 24;
        try {
            const mon = getMonitorByIndex(win.get_monitor?.());
            const metrics = getMonitorMetrics(mon, this._settings);
            thresholdPx = Math.max(16, Math.round(24 * (metrics.stageScale || 1) * (metrics.density || 1)));
        } catch (_e) {
            thresholdPx = 24;
        }

        this._shakePollId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 28, () => {
            if (!win || !win.get_compositor_private()) {
                this._shakePollId = 0;
                return GLib.SOURCE_REMOVE;
            }
            const now = GLib.get_monotonic_time() / 1000; // ms
            const curRect = win.get_frame_rect();
            const curX = curRect.x;
            const curY = curRect.y;
            const dx = curX - lastX;
            const dy = curY - lastY;

            // Win7 Aero Shake guard: require horizontal motion dominance (|dx| > 2 * |dy|)
            if (Math.abs(dx) >= thresholdPx && Math.abs(dx) > 2 * Math.abs(dy)) {
                const dir = dx > 0 ? 1 : -1;
                if (lastDir !== 0 && dir !== lastDir) {
                    reversals.push(now);
                    while (reversals.length > 0 && now - reversals[0] > 720)
                        reversals.shift();

                    if (reversals.length >= 3 && now > cooldownUntil) {
                        reversals.length = 0;
                        cooldownUntil = now + 900;
                        this._triggerAeroShake(win);
                    }
                }
                lastDir = dir;
                lastX = curX;
                lastY = curY;
            } else if (Math.abs(dy) >= thresholdPx * 1.5) {
                // Vertical drag resets baseline so non-horizontal drags never accumulate false shakes
                lastDir = 0;
                lastX = curX;
                lastY = curY;
            }
            return GLib.SOURCE_CONTINUE;
        });
    }

    _stopShakeWatch() {
        if (this._shakePollId) {
            GLib.Source.remove(this._shakePollId);
            this._shakePollId = 0;
        }
    }

    _isFloatingGadgetWindow(win) {
        if (!win)
            return false;
        try {
            const title = win.get_title?.() || '';
            return title.includes(GADGET_FLOAT_TAG);
        } catch (_e) {
            return false;
        }
    }

    _isShakeEligibleOther(win, activeWin) {
        if (!win || win === activeWin)
            return false;
        if (win.skip_taskbar || win.is_below?.())
            return false;
        if (this._isFloatingGadgetWindow(win))
            return false;
        const type = win.get_window_type?.();
        if (type !== Meta.WindowType.NORMAL && type !== Meta.WindowType.DIALOG)
            return false;
        if (typeof win.can_minimize === 'function' && !win.can_minimize())
            return false;
        return true;
    }

    _watchShakeWindow(win) {
        if (!win || this._shakeWindowSignals.has(win) || typeof win.connect !== 'function')
            return;
        try {
            const id = win.connect('unmanaged', () => {
                this._pruneShakeWindow(win);
            });
            if (id)
                this._shakeWindowSignals.set(win, id);
        } catch (_e) {
            // Ignore if window cannot emit unmanaged
        }
    }

    _unwatchShakeWindow(win) {
        const id = this._shakeWindowSignals.get(win);
        if (!id)
            return;
        this._shakeWindowSignals.delete(win);
        try {
            win.disconnect(id);
        } catch (_e) {
            // Already disconnected or finalized
        }
    }

    _clearShakeSignals() {
        for (const [win, id] of this._shakeWindowSignals) {
            try {
                win.disconnect(id);
            } catch (_e) {
                // Already disconnected or finalized
            }
        }
        this._shakeWindowSignals.clear();
    }

    _pruneShakeWindow(win) {
        this._unwatchShakeWindow(win);
        if (this._shakenWin === win) {
            this._shakenWin = null;
            this._shakeMinimized = [];
            this._clearShakeSignals();
            return;
        }
        if (this._shakeMinimized.length > 0) {
            this._shakeMinimized = this._shakeMinimized.filter(w => w !== win);
            if (this._shakeMinimized.length === 0) {
                this._shakenWin = null;
                this._clearShakeSignals();
            }
        }
    }

    _collectVisibleOthersMru(activeWin, ws) {
        const tabWins = global.display?.get_tab_list?.(Meta.TabList.NORMAL, ws) || [];
        const ordered = [];
        const seen = new Set();

        for (const w of tabWins) {
            if (!seen.has(w) && this._isShakeEligibleOther(w, activeWin) && !w.minimized) {
                ordered.push(w);
                seen.add(w);
            }
        }

        const wsWins = ws.list_windows?.() || [];
        for (const w of wsWins) {
            if (!seen.has(w) && this._isShakeEligibleOther(w, activeWin) && !w.minimized) {
                ordered.push(w);
                seen.add(w);
            }
        }

        return ordered;
    }

    _triggerAeroShake(activeWin) {
        if (!activeWin || this._isFloatingGadgetWindow(activeWin))
            return;
        const ws = activeWin.get_workspace?.() || global.workspace_manager.get_active_workspace();
        if (!ws)
            return;

        const wsWins = ws.list_windows?.() || [];
        const liveSet = new Set(wsWins);

        // Prune dead or already-restored entries from any prior shake stack
        const kept = [];
        for (const w of this._shakeMinimized) {
            if (liveSet.has(w) && w !== activeWin && w.minimized && !this._isFloatingGadgetWindow(w)) {
                kept.push(w);
            } else {
                this._unwatchShakeWindow(w);
            }
        }

        const visibleOthers = this._collectVisibleOthersMru(activeWin, ws);
        if (visibleOthers.length > 0) {
            const isSameShaken = this._shakenWin === activeWin && kept.length > 0;
            if (!isSameShaken) {
                this._clearShakeSignals();
                this._shakenWin = activeWin;
                this._watchShakeWindow(activeWin);
            }

            const baseStack = isSameShaken ? kept : [];
            const baseSet = new Set(baseStack);
            const newlyMinimized = [];

            for (const w of visibleOthers) {
                try {
                    w.minimize();
                    if (!baseSet.has(w)) {
                        newlyMinimized.push(w);
                        baseSet.add(w);
                        this._watchShakeWindow(w);
                    }
                } catch (_e) {
                    // Window became unmanaged concurrently
                }
            }

            // Preserve MRU order (index 0 = most recent) while merging newly minimized windows with prior shake stack
            this._shakeMinimized = [...newlyMinimized, ...baseStack];
        } else if (this._shakenWin === activeWin && kept.length > 0) {
            // Restore in reverse MRU order so background Z-order is faithfully preserved
            const ordered = kept.slice().reverse();
            this._shakeMinimized = [];
            this._shakenWin = null;
            this._clearShakeSignals();

            for (const w of ordered) {
                try {
                    if (w.minimized)
                        w.unminimize();
                } catch (_e) {
                    // Window already destroyed
                }
            }

            // Re-raise and activate the shaken window on top of restored windows
            const keepActiveOnTop = () => {
                if (!activeWin || !activeWin.get_compositor_private?.())
                    return;
                try {
                    if (typeof activeWin.raise === 'function')
                        activeWin.raise();
                    if (typeof Main.activateWindow === 'function')
                        Main.activateWindow(activeWin);
                    else if (typeof activeWin.activate === 'function')
                        activeWin.activate(global.get_current_time?.() || 0);
                } catch (_e) {
                    // Window became unmanaged
                }
            };
            keepActiveOnTop();
            this._scheduleIdle(keepActiveOnTop);
        } else if (this._shakenWin === activeWin && kept.length === 0) {
            this._shakeMinimized = [];
            this._shakenWin = null;
            this._clearShakeSignals();
        }
    }

    /**
     * Public Win+Home helper: shares Aero Shake's minimize/restore stack safely for normal/dialog windows.
     */
    triggerAeroHome(activeWin = null) {
        if (this._destroyed)
            return false;
        const target = activeWin || global.display?.focus_window || null;
        if (!target || !this._isAnimatableWindow(target))
            return false;
        if (target.skip_taskbar || target.is_below?.() || this._isFloatingGadgetWindow(target))
            return false;
        try {
            this._triggerAeroShake(target);
            return true;
        } catch (_e) {
            return false;
        }
    }

    _isWindowVerticallyMaximized(win) {
        if (!win)
            return false;
        try {
            if (typeof win.maximized_vertically === 'boolean')
                return win.maximized_vertically;
            if (typeof win.get_maximized === 'function')
                return Boolean(win.get_maximized() & Meta.MaximizeFlags.VERTICAL);
            if (typeof win.is_maximized === 'function')
                return Boolean(win.is_maximized());
        } catch (_e) {
            // Ignore
        }
        return false;
    }

    _isWindowMaximizedAny(win) {
        if (!win)
            return false;
        try {
            if (win.maximized_horizontally || win.maximized_vertically)
                return true;
            if (typeof win.is_maximized === 'function' && win.is_maximized())
                return true;
            if (typeof win.get_maximized === 'function')
                return win.get_maximized() !== 0;
        } catch (_e) {
            // Ignore
        }
        return false;
    }

    _unmaximizeWindow(win) {
        if (!win)
            return false;
        try {
            // GNOME 49 removed flags parameter from unmaximize(); GNOME 47-48 accept Meta.MaximizeFlags.BOTH
            if (typeof win.set_unmaximize_flags === 'function')
                win.unmaximize();
            else
                win.unmaximize(Meta.MaximizeFlags.BOTH);
            return true;
        } catch (_e) {
            try {
                win.unmaximize();
                return true;
            } catch (_e2) {
                return false;
            }
        }
    }

    /**
     * DWM-04: Toggle vertical-only Aero Stretch maximize across GNOME 47-49.
     */
    toggleVerticalMaximize(win) {
        if (!win || !this._isAnimatableWindow(win))
            return false;
        if (typeof win.can_maximize === 'function' && !win.can_maximize())
            return false;

        const isVert = this._isWindowVerticallyMaximized(win);
        try {
            if (isVert) {
                if (typeof win.set_unmaximize_flags === 'function')
                    win.set_unmaximize_flags(Meta.MaximizeFlags.VERTICAL);
                else
                    win.unmaximize(Meta.MaximizeFlags.VERTICAL);
            } else {
                if (typeof win.set_maximize_flags === 'function')
                    win.set_maximize_flags(Meta.MaximizeFlags.VERTICAL);
                else
                    win.maximize(Meta.MaximizeFlags.VERTICAL);
            }
            return true;
        } catch (_e) {
            try {
                if (isVert)
                    win.unmaximize(Meta.MaximizeFlags.VERTICAL);
                else
                    win.maximize(Meta.MaximizeFlags.VERTICAL);
                return true;
            } catch (_e2) {
                return false;
            }
        }
    }

    _hookVerticalMaximize() {
        const beginId = global.display.connect('grab-op-begin', (_display, win, op) => {
            if (!this._settings.get_boolean('enable-vertical-maximize'))
                return;
            if (!win || !this._isAnimatableWindow(win))
                return;
            if (op !== Meta.GrabOp.RESIZING_N && op !== Meta.GrabOp.RESIZING_S) {
                this._lastResizeEdgeClick = null;
                return;
            }

            const nowMs = GLib.get_monotonic_time() / 1000;
            let frameH = 0;
            try {
                frameH = win.get_frame_rect?.()?.height ?? 0;
            } catch (_e) {
                frameH = 0;
            }

            const prev = this._lastResizeEdgeClick;
            if (
                prev &&
                prev.win === win &&
                prev.op === op &&
                (nowMs - prev.timeMs) <= VERTICAL_STRETCH_DBLCLICK_MS &&
                Math.abs(frameH - prev.frameH) <= 12
            ) {
                this._lastResizeEdgeClick = null;
                const targetWin = win;
                const edgeOp = op;
                this._scheduleIdle(() => {
                    if (!targetWin || !targetWin.get_compositor_private?.())
                        return;
                    try {
                        if (
                            typeof global.display?.end_grab_op === 'function' &&
                            global.display.get_grab_op?.() === edgeOp
                        )
                            global.display.end_grab_op(global.get_current_time());
                    } catch (_e) {
                        // Ignore if grab op already completed
                    }
                    this.toggleVerticalMaximize(targetWin);
                });
                return;
            }

            this._lastResizeEdgeClick = { win, op, timeMs: nowMs, frameH };
        });
        this._signals.push([global.display, beginId]);
    }

    _handleUnmaximizeKeybinding(win) {
        const target = (win && typeof win.get_window_type === 'function')
            ? win
            : global.display?.focus_window;
        if (!target || !this._isAnimatableWindow(target))
            return;

        if (this._isWindowMaximizedAny(target)) {
            this._unmaximizeWindow(target);
            return;
        }

        if (!this._settings.get_boolean('enable-vertical-maximize'))
            return;
        if (target.is_fullscreen?.())
            return;

        const canMin = typeof target.can_minimize === 'function'
            ? Boolean(target.can_minimize())
            : true;
        if (canMin) {
            try {
                target.minimize();
            } catch (_e) {
                // Ignore if window became unmanaged
            }
        }
    }

    _syncUnmaximizeBinding() {
        if (this._destroyed)
            return;
        const want = this._settings.get_boolean('enable-vertical-maximize');
        if (want && !this._unmaximizeBound) {
            try {
                Main.wm.setCustomKeybindingHandler(
                    'unmaximize',
                    Shell.ActionMode.NORMAL,
                    (_display, win) => {
                        if (this._destroyed)
                            return;
                        this._handleUnmaximizeKeybinding(win);
                    }
                );
                this._unmaximizeBound = true;
            } catch (e) {
                logError(e, '[Aero7-Glass] Failed to bind custom unmaximize (Win+Down) handler');
            }
        } else if (!want && this._unmaximizeBound) {
            this._restoreUnmaximizeBinding();
        }
    }

    _restoreUnmaximizeBinding() {
        if (!this._unmaximizeBound)
            return;
        try {
            const stockHandler = typeof Main.wm?._handleUnmaximize === 'function'
                ? Main.wm._handleUnmaximize.bind(Main.wm)
                : null;
            Main.wm.setCustomKeybindingHandler(
                'unmaximize',
                Shell.ActionMode.NORMAL,
                stockHandler
            );
        } catch (e) {
            logError(e, '[Aero7-Glass] Failed to restore default unmaximize keybinding handler');
        }
        this._unmaximizeBound = false;
    }

    _hookAeroSnapRipple() {
        const wm = Main.wm;
        const preview = wm?._tilePreview;
        if (!preview || typeof preview.open !== 'function')
            return;

        this._origTileShow = preview.open;
        const self = this;

        preview.open = function (window, tileRect, monitorIndex) {
            if (self._settings.get_boolean('enable-aero-snap-ripple')) {
                preview.add_style_class_name('aero7-tile-preview');
                self._spawnSnapRipple();
            } else {
                preview.remove_style_class_name('aero7-tile-preview');
            }
            return self._origTileShow.call(this, window, tileRect, monitorIndex);
        };
    }

    _spawnSnapRipple() {
        const [px, py] = global.get_pointer();
        const ring = new St.Widget({
            style_class: 'aero7-snap-ripple-ring',
            width: 24,
            height: 24,
            x: px - 12,
            y: py - 12,
            opacity: 235,
            reactive: false,
            pivot_point: new Graphene.Point({ x: 0.5, y: 0.5 }),
        });

        this._rippleActors.add(ring);
        Main.uiGroup.add_child(ring);
        ring.ease({
            scale_x: 5.2,
            scale_y: 5.2,
            opacity: 0,
            duration: 340,
            mode: Clutter.AnimationMode.EASE_OUT_CUBIC,
            onComplete: () => {
                this._rippleActors.delete(ring);
                ring.destroy();
            },
        });
    }

    _resolveIconGeometry(win) {
        try {
            if (typeof win?.get_icon_geometry !== 'function')
                return null;
            const res = win.get_icon_geometry();
            if (Array.isArray(res)) {
                const [ok, rect] = res;
                return (ok && rect && rect.width > 0 && rect.height > 0) ? rect : null;
            }
            if (res && typeof res.x === 'number' && res.width > 0 && res.height > 0)
                return res;
        } catch (_e) {
            // Ignore
        }
        return null;
    }

    _readActorPivot(actor) {
        try {
            const prevPivot = actor?.get_pivot_point?.();
            if (Array.isArray(prevPivot) && prevPivot.length >= 2)
                return [Number(prevPivot[0]) || 0, Number(prevPivot[1]) || 0];
            if (prevPivot && typeof prevPivot.x === 'number' && typeof prevPivot.y === 'number')
                return [prevPivot.x, prevPivot.y];
        } catch (_e) {
            // Ignore
        }
        return [0, 0];
    }

    _beginActorAnimation(actor) {
        const existing = this._animState.get(actor);
        const wasInFlight = Boolean(existing);
        let entry;
        if (existing) {
            existing.gen += 1;
            entry = existing;
        } else {
            entry = {
                gen: 1,
                origPivot: this._readActorPivot(actor),
            };
            this._animState.set(actor, entry);
        }
        try {
            actor.remove_all_transitions?.();
        } catch (_e) {
            // Actor may not support remove_all_transitions
        }
        return { myGen: entry.gen, entry, wasInFlight };
    }

    _finishActorAnimation(actor, myGen, resetRotation = false) {
        const entry = this._animState.get(actor);
        if (!entry || entry.gen !== myGen)
            return;
        this._animState.delete(actor);
        try {
            if (actor && !actor.is_finalized?.()) {
                if (resetRotation)
                    actor.rotation_angle_x = 0.0;
                const [px, py] = entry.origPivot;
                if (typeof actor.set_pivot_point === 'function')
                    actor.set_pivot_point(px, py);
                else
                    actor.pivot_point = new Graphene.Point({ x: px, y: py });
            }
        } catch (_e) {
            // Ignore if actor finalized during transition
        }
    }

    _isAnimatableWindow(win) {
        if (!win)
            return false;
        const t = win.get_window_type?.();
        return t === Meta.WindowType.NORMAL || t === Meta.WindowType.DIALOG;
    }

    _hookWindowAnimations() {
        // M16.3 + Interruptible Generation-Token State Machine:
        // Unified Win7 DWM window open / close / minimize / unminimize / size-change easing curves
        // with per-actor generation tokens preserving true pre-animation pivots across rapid interruptions.
        const mapId = global.window_manager.connect('map', (_wm, actor) => {
            if (!this._settings.get_boolean('enable-window-animations'))
                return;
            const win = actor?.meta_window;
            if (!actor || actor.is_finalized?.() || !this._isAnimatableWindow(win))
                return;

            try {
                const { myGen, wasInFlight } = this._beginActorAnimation(actor);
                const openPivot = new Graphene.Point({ x: 0.5, y: 1.0 });
                if (typeof actor.set_pivot_point === 'function')
                    actor.set_pivot_point(openPivot.x, openPivot.y);
                else
                    actor.pivot_point = openPivot;
                if (!wasInFlight) {
                    actor.scale_x = 0.94;
                    actor.scale_y = 0.94;
                    actor.rotation_angle_x = 6.0;
                    actor.opacity = 12;
                }
                actor.ease({
                    scale_x: 1.0,
                    scale_y: 1.0,
                    rotation_angle_x: 0.0,
                    opacity: 255,
                    duration: 190,
                    mode: Clutter.AnimationMode.EASE_OUT_CUBIC,
                    onStopped: () => this._finishActorAnimation(actor, myGen, true),
                });
            } catch (_e) {
                // Keep window animation strictly fail-safe
            }
        });
        this._signals.push([global.window_manager, mapId]);

        const destroyId = global.window_manager.connect('destroy', (_wm, actor) => {
            if (!this._settings.get_boolean('enable-window-animations'))
                return;
            const win = actor?.meta_window;
            if (!actor || actor.is_finalized?.() || !this._isAnimatableWindow(win))
                return;

            try {
                const { myGen } = this._beginActorAnimation(actor);
                const closePivot = new Graphene.Point({ x: 0.5, y: 1.0 });
                if (typeof actor.set_pivot_point === 'function')
                    actor.set_pivot_point(closePivot.x, closePivot.y);
                else
                    actor.pivot_point = closePivot;
                actor.ease({
                    scale_x: 0.93,
                    scale_y: 0.93,
                    rotation_angle_x: -7.5,
                    opacity: 0,
                    duration: 155,
                    mode: Clutter.AnimationMode.EASE_IN_CUBIC,
                    onStopped: () => this._finishActorAnimation(actor, myGen, true),
                });
            } catch (_e) {
                // Keep close animation strictly fail-safe
            }
        });
        this._signals.push([global.window_manager, destroyId]);

        const minimizeId = global.window_manager.connect('minimize', (_wm, actor) => {
            if (!this._settings.get_boolean('enable-window-animations'))
                return;
            const win = actor?.meta_window;
            if (!actor || actor.is_finalized?.() || !this._isAnimatableWindow(win))
                return;

            try {
                const { myGen } = this._beginActorAnimation(actor);
                const geom = this._resolveIconGeometry(win);
                const easeParams = {
                    scale_x: 0.14,
                    scale_y: 0.14,
                    rotation_angle_x: 0.0,
                    opacity: 0,
                    duration: 195,
                    mode: Clutter.AnimationMode.EASE_IN_CUBIC,
                    onStopped: () => this._finishActorAnimation(actor, myGen, true),
                };
                if (geom) {
                    easeParams.x = Math.round(geom.x + geom.width * 0.15);
                    easeParams.y = Math.round(geom.y);
                }
                actor.ease(easeParams);
            } catch (_e) {
                // Keep minimize animation strictly fail-safe
            }
        });
        this._signals.push([global.window_manager, minimizeId]);

        const unminimizeId = global.window_manager.connect('unminimize', (_wm, actor) => {
            if (!this._settings.get_boolean('enable-window-animations'))
                return;
            const win = actor?.meta_window;
            if (!actor || actor.is_finalized?.() || !this._isAnimatableWindow(win))
                return;

            try {
                const { myGen } = this._beginActorAnimation(actor);
                const frameRect = win.get_frame_rect?.();
                const easeParams = {
                    scale_x: 1.0,
                    scale_y: 1.0,
                    rotation_angle_x: 0.0,
                    opacity: 255,
                    duration: 215,
                    mode: Clutter.AnimationMode.EASE_OUT_CUBIC,
                    onStopped: () => this._finishActorAnimation(actor, myGen, true),
                };
                if (frameRect && frameRect.width > 0 && frameRect.height > 0) {
                    easeParams.x = frameRect.x;
                    easeParams.y = frameRect.y;
                }
                actor.ease(easeParams);
            } catch (_e) {
                // Keep unminimize animation strictly fail-safe
            }
        });
        this._signals.push([global.window_manager, unminimizeId]);

        // DWM-03: Subtle Win7 DWM elastic glass transition on Maximize / Unmaximize
        const sizeChangeId = global.window_manager.connect(
            'size-change',
            (_wm, actor, whichChange, oldFrameRect, _oldBufferRect) => {
                if (!this._settings.get_boolean('enable-window-animations'))
                    return;
                const win = actor?.meta_window;
                if (!actor || actor.is_finalized?.() || !this._isAnimatableWindow(win))
                    return;

                const isMaximize = whichChange === Meta.SizeChange.MAXIMIZE;
                const isUnmaximize = whichChange === Meta.SizeChange.UNMAXIMIZE;
                if (!isMaximize && !isUnmaximize)
                    return;

                if (oldFrameRect && (oldFrameRect.width <= 0 || oldFrameRect.height <= 0))
                    return;

                try {
                    const { myGen, wasInFlight } = this._beginActorAnimation(actor);
                    const centerPivot = new Graphene.Point({ x: 0.5, y: 0.5 });
                    if (typeof actor.set_pivot_point === 'function')
                        actor.set_pivot_point(centerPivot.x, centerPivot.y);
                    else
                        actor.pivot_point = centerPivot;

                    if (!wasInFlight) {
                        const startScale = isMaximize ? 0.96 : 1.03;
                        const startOpacity = isMaximize ? 218 : 224;
                        actor.scale_x = startScale;
                        actor.scale_y = startScale;
                        actor.opacity = startOpacity;
                    }
                    actor.ease({
                        scale_x: 1.0,
                        scale_y: 1.0,
                        rotation_angle_x: 0.0,
                        opacity: 255,
                        duration: 175,
                        mode: Clutter.AnimationMode.EASE_OUT_CUBIC,
                        onStopped: () => this._finishActorAnimation(actor, myGen, true),
                    });
                } catch (_e) {
                    // Keep maximize/unmaximize transition strictly fail-safe
                }
            }
        );
        this._signals.push([global.window_manager, sizeChangeId]);
    }

    destroy() {
        this._destroyed = true;
        this._stopShakeWatch();
        this._clearIdleSources();
        this._lastResizeEdgeClick = null;
        this._restoreUnmaximizeBinding();
        this._clearShakeSignals();
        this._shakenWin = null;
        this._shakeMinimized = [];
        this._animState.clear();

        for (const [obj, id] of this._signals) {
            try {
                obj.disconnect(id);
            } catch (_e) {
                // Already disconnected
            }
        }
        this._signals = [];

        if (this._origTileShow && Main.wm?._tilePreview) {
            Main.wm._tilePreview.open = this._origTileShow;
            Main.wm._tilePreview.remove_style_class_name('aero7-tile-preview');
            this._origTileShow = null;
        }

        for (const ring of this._rippleActors) {
            try {
                ring.destroy();
            } catch (_e) {
                // Ignore
            }
        }
        this._rippleActors.clear();
    }
}

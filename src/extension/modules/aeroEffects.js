// Aero7 Glass - Dynamic Window Effects:
// 1. Aero Shake (horizontal drag wiggle minimizes/restores other windows)
// 2. Aero Snap Glass Ripple (translucent frosted tiling preview + water-ripple pulse)
// 3. Subtle Aero 3D scale/fade transitions on window open

import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import Graphene from 'gi://Graphene';
import Meta from 'gi://Meta';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

export class AeroEffectsManager {
    constructor(settings) {
        this._settings = settings;
        this._signals = [];
        this._shakePollId = 0;
        this._shakenWin = null;
        this._shakeMinimized = [];
        this._origTileShow = null;
        this._rippleActors = new Set();
    }

    enable() {
        this._hookAeroShake();
        this._hookAeroSnapRipple();
        this._hookWindowAnimations();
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
        let lastX = win.get_frame_rect().x;
        let lastDir = 0;
        const reversals = [];
        let cooldownUntil = 0;

        this._shakePollId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 28, () => {
            if (!win || !win.get_compositor_private()) {
                this._shakePollId = 0;
                return GLib.SOURCE_REMOVE;
            }
            const now = GLib.get_monotonic_time() / 1000; // ms
            const curX = win.get_frame_rect().x;
            const dx = curX - lastX;

            if (Math.abs(dx) >= 24) {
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

    _triggerAeroShake(activeWin) {
        const ws = activeWin.get_workspace() || global.workspace_manager.get_active_workspace();
        const others = ws.list_windows().filter(w =>
            w !== activeWin &&
            !w.skip_taskbar && !w.is_below?.() &&
            (w.get_window_type() === Meta.WindowType.NORMAL || w.get_window_type() === Meta.WindowType.DIALOG)
        );

        const visibleOthers = others.filter(w => !w.minimized);
        if (visibleOthers.length > 0) {
            this._shakenWin = activeWin;
            this._shakeMinimized = visibleOthers;
            for (const w of visibleOthers)
                w.minimize();
        } else if (this._shakenWin === activeWin && this._shakeMinimized.length > 0) {
            for (const w of this._shakeMinimized) {
                try {
                    if (w.minimized)
                        w.unminimize();
                } catch (_e) {
                    // Window already destroyed
                }
            }
            this._shakeMinimized = [];
            this._shakenWin = null;
        }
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

    _hookWindowAnimations() {
        // Non-destructive subtle Aero scale-in polish when new normal windows map
        const mapId = global.window_manager.connect('map', (_wm, actor) => {
            if (!this._settings.get_boolean('enable-window-animations'))
                return;
            const win = actor?.meta_window;
            if (!win || win.get_window_type() !== Meta.WindowType.NORMAL)
                return;

            try {
                actor.set_pivot_point(0.5, 0.5);
                actor.scale_x = 0.94;
                actor.scale_y = 0.94;
                actor.opacity = 60;
                actor.ease({
                    scale_x: 1.0,
                    scale_y: 1.0,
                    opacity: 255,
                    duration: 185,
                    mode: Clutter.AnimationMode.EASE_OUT_QUAD,
                });
            } catch (_e) {
                // Keep window animation strictly fail-safe
            }
        });
        this._signals.push([global.window_manager, mapId]);
    }

    destroy() {
        this._stopShakeWatch();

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

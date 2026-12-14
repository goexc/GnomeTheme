import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const POINTER_CONTEXT_POLL_MS = 250;
const CLIPBOARD_TIMEOUT_MS = 1500;

const IGNORED_WINDOW_TYPES = new Set([
    Meta.WindowType.DOCK,
    Meta.WindowType.SPLASHSCREEN,
    Meta.WindowType.DROPDOWN_MENU,
    Meta.WindowType.POPUP_MENU,
    Meta.WindowType.TOOLTIP,
    Meta.WindowType.NOTIFICATION,
    Meta.WindowType.COMBO,
    Meta.WindowType.DND,
    Meta.WindowType.OVERRIDE_OTHER,
]);

function isWindowMaximized(win) {
    if (typeof win.is_maximized === 'function')
        return Boolean(win.is_maximized());
    if (typeof win.get_maximized === 'function' && Meta.MaximizeFlags)
        return win.get_maximized() === Meta.MaximizeFlags.BOTH;
    return Boolean(win.maximized_horizontally && win.maximized_vertically);
}

function isWindowAnyMaximized(win) {
    if (typeof win.is_maximized === 'function') {
        return Boolean(
            win.is_maximized() ||
            win.maximized_horizontally ||
            win.maximized_vertically
        );
    }
    if (typeof win.get_maximized === 'function')
        return win.get_maximized() !== 0;
    return Boolean(win.maximized_horizontally || win.maximized_vertically);
}

function maximizeWindow(win) {
    const preferZeroArg = (typeof win.is_maximized === 'function' && !(win.maximize.length > 0)) || !Meta.MaximizeFlags;
    if (preferZeroArg) {
        try {
            // GNOME 49+ (Mutter 17): maximize() takes 0 arguments.
            win.maximize();
            return;
        } catch (e) {
            if (!(e instanceof TypeError) || !Meta.MaximizeFlags)
                throw e;
        }
    }
    try {
        // GNOME 47-48: maximize(Meta.MaximizeFlags.BOTH).
        win.maximize(Meta.MaximizeFlags.BOTH);
    } catch (e) {
        if (e instanceof TypeError)
            win.maximize();
        else
            throw e;
    }
}

function unmaximizeWindow(win) {
    const preferZeroArg = (typeof win.is_maximized === 'function' && !(win.unmaximize.length > 0)) || !Meta.MaximizeFlags;
    if (preferZeroArg) {
        try {
            // GNOME 49+ (Mutter 17): unmaximize() takes 0 arguments.
            win.unmaximize();
            return;
        } catch (e) {
            if (!(e instanceof TypeError) || !Meta.MaximizeFlags)
                throw e;
        }
    }
    try {
        // GNOME 47-48: unmaximize(Meta.MaximizeFlags.BOTH).
        win.unmaximize(Meta.MaximizeFlags.BOTH);
    } catch (e) {
        if (e instanceof TypeError)
            win.unmaximize();
        else
            throw e;
    }
}

function readExePath(pid) {
    if (!Number.isFinite(pid) || pid <= 0)
        return '';
    try {
        const target = GLib.file_read_link(`/proc/${pid}/exe`);
        if (typeof target !== 'string')
            return '';
        return target.replace(/ \(deleted\)$/, '');
    } catch {
        return '';
    }
}

function extractIconName(app) {
    if (!app)
        return '';
    try {
        const appInfo = app.get_app_info?.();
        const gicon = appInfo?.get_icon?.();
        if (!gicon)
            return '';
        if (gicon instanceof Gio.ThemedIcon) {
            const names = gicon.get_names();
            return (names && names.length > 0) ? String(names[0]) : '';
        }
        if (gicon instanceof Gio.FileIcon)
            return gicon.get_file()?.get_path() ?? '';
        const str = gicon.to_string?.();
        return typeof str === 'string' ? str : '';
    } catch {
        return '';
    }
}

function getMonitorIndexForPoint(x, y) {
    const monitors = Main.layoutManager.monitors || [];
    for (let i = 0; i < monitors.length; i++) {
        const m = monitors[i];
        if (x >= m.x && x < m.x + m.width && y >= m.y && y < m.y + m.height)
            return i;
    }
    return Main.layoutManager.primaryIndex ?? 0;
}

function getVirtualDesktopBounds() {
    const monitors = Main.layoutManager.monitors || [];
    if (monitors.length === 0) {
        return {
            x: 0,
            y: 0,
            width: Math.max(1, global.stage.width || 1920),
            height: Math.max(1, global.stage.height || 1080),
        };
    }

    let minX = Infinity;
    let minY = Infinity;
    let maxX = -Infinity;
    let maxY = -Infinity;
    for (const m of monitors) {
        if (m.x < minX) minX = m.x;
        if (m.y < minY) minY = m.y;
        if (m.x + m.width > maxX) maxX = m.x + m.width;
        if (m.y + m.height > maxY) maxY = m.y + m.height;
    }
    return {
        x: minX,
        y: minY,
        width: Math.max(1, maxX - minX),
        height: Math.max(1, maxY - minY),
    };
}

export class WindowTracker {
    constructor(onActiveContextChanged) {
        this._onActiveContextChanged = onActiveContextChanged;
        this._destroyed = false;

        this._focusedWindow = null;
        this._focusedFullscreenId = 0;
        this._focusedWmClassId = 0;

        this._lastEmittedSignature = '';
        this._lastPointerX = -1;
        this._lastPointerY = -1;

        this._pickState = null;
        this._clipboardTimers = new Set();

        this._focusChangedId = global.display.connect('notify::focus-window', () => {
            this._onFocusWindowChanged();
        });
        this._fullscreenChangedId = global.display.connect('in-fullscreen-changed', () => {
            this._checkAndEmitContext(true);
        });
        this._workspaceChangedId = global.workspace_manager.connect('active-workspace-changed', () => {
            this._checkAndEmitContext(true);
        });

        this._bindFocusedWindow(global.display.get_focus_window());

        // Lightweight pointer-under-window watcher: only inspects windows when cursor moves.
        this._pointerPollId = GLib.timeout_add(
            GLib.PRIORITY_DEFAULT_IDLE,
            POINTER_CONTEXT_POLL_MS,
            () => {
                if (this._destroyed) {
                    this._pointerPollId = 0;
                    return GLib.SOURCE_REMOVE;
                }
                if (this._pickState)
                    return GLib.SOURCE_CONTINUE;

                const [px, py] = global.get_pointer();
                if (px !== this._lastPointerX || py !== this._lastPointerY) {
                    this._lastPointerX = px;
                    this._lastPointerY = py;
                    this._checkAndEmitContext(false);
                }
                return GLib.SOURCE_CONTINUE;
            }
        );
    }

    isPicking() {
        return this._pickState !== null;
    }

    _unbindFocusedWindow() {
        if (this._focusedWindow) {
            if (this._focusedFullscreenId) {
                try {
                    this._focusedWindow.disconnect(this._focusedFullscreenId);
                } catch {
                    // Window may already be finalized
                }
                this._focusedFullscreenId = 0;
            }
            if (this._focusedWmClassId) {
                try {
                    this._focusedWindow.disconnect(this._focusedWmClassId);
                } catch {
                    // Window may already be finalized
                }
                this._focusedWmClassId = 0;
            }
            this._focusedWindow = null;
        }
    }

    _bindFocusedWindow(win) {
        this._unbindFocusedWindow();
        if (!win)
            return;
        this._focusedWindow = win;
        this._focusedFullscreenId = win.connect('notify::fullscreen', () => {
            this._checkAndEmitContext(true);
        });
        this._focusedWmClassId = win.connect('notify::wm-class', () => {
            this._checkAndEmitContext(true);
        });
    }

    _onFocusWindowChanged() {
        if (this._destroyed)
            return;
        this._bindFocusedWindow(global.display.get_focus_window());
        this._checkAndEmitContext(true);
    }

    _checkAndEmitContext(preferFocusFallback) {
        if (this._destroyed || !this._onActiveContextChanged)
            return;

        const ctx = this.getContextAtPointer();
        // If fullscreen or focus changed while cursor is over desktop/other window,
        // still report the focused window if cursor is on desktop and focus window exists.
        let effective = ctx;
        if (preferFocusFallback && ctx.is_desktop) {
            const focused = this.getFocusedContext();
            if (!focused.is_desktop)
                effective = focused;
        }

        const sig = `${effective.win_id}|${effective.app_id}|${effective.wm_class}|${effective.is_fullscreen}|${effective.is_desktop}`;
        if (sig === this._lastEmittedSignature)
            return;

        this._lastEmittedSignature = sig;
        this._onActiveContextChanged(JSON.stringify(effective));
    }

    _findWindowAtPoint(x, y) {
        const actors = global.get_window_actors();
        let desktopWin = null;

        // Topmost Z-order first
        for (let i = actors.length - 1; i >= 0; i--) {
            const actor = actors[i];
            if (!actor || !actor.visible)
                continue;

            const win = actor.meta_window;
            if (!win || win.minimized)
                continue;

            if (typeof win.showing_on_its_workspace === 'function' && !win.showing_on_its_workspace())
                continue;

            const winType = win.get_window_type();
            if (IGNORED_WINDOW_TYPES.has(winType))
                continue;

            if (winType === Meta.WindowType.DESKTOP) {
                desktopWin = win;
                break;
            }

            const rect = win.get_frame_rect();
            if (x >= rect.x && x < rect.x + rect.width && y >= rect.y && y < rect.y + rect.height)
                return {win, isDesktop: false};
        }

        return {win: desktopWin, isDesktop: true};
    }

    _buildContext(win, isDesktop, x, y, monitorIdx) {
        const rx = Math.round(x);
        const ry = Math.round(y);
        const mon = Number.isFinite(monitorIdx) ? monitorIdx : getMonitorIndexForPoint(rx, ry);

        if (!win || isDesktop || win.get_window_type() === Meta.WindowType.DESKTOP) {
            return {
                x: rx,
                y: ry,
                monitor: mon,
                win_id: win ? (Number(win.get_id()) >>> 0) : 0,
                pid: win ? Math.max(0, Number(win.get_pid()) || 0) : 0,
                app_id: '',
                wm_class: '',
                exe_path: '',
                display_name: 'Desktop',
                icon_name: 'user-desktop',
                title: win ? (win.get_title() || '') : '',
                is_fullscreen: false,
                is_above: false,
                is_maximized: false,
                is_desktop: true,
            };
        }

        const tracker = Shell.WindowTracker.get_default();
        const app = tracker ? tracker.get_window_app(win) : null;
        const trackedApp = (app && !app.is_window_backed()) ? app : null;

        const wmClass = win.get_wm_class() || win.get_wm_class_instance?.() || '';
        const title = win.get_title() || '';
        const pid = Math.max(0, Number(win.get_pid()) || 0);
        const exePath = readExePath(pid);

        let appId = '';
        if (trackedApp) {
            appId = (trackedApp.get_id() || '').replace(/\.desktop$/i, '');
        } else if (typeof win.get_gtk_application_id === 'function') {
            appId = win.get_gtk_application_id() || '';
        }

        const displayName = (trackedApp?.get_name?.() || '') || wmClass || title || '';
        let iconName = extractIconName(trackedApp);
        if (!iconName && wmClass)
            iconName = wmClass.toLowerCase();

        return {
            x: rx,
            y: ry,
            monitor: win.get_monitor(),
            win_id: Number(win.get_id()) >>> 0,
            pid,
            app_id: appId,
            wm_class: wmClass,
            exe_path: exePath,
            display_name: displayName,
            icon_name: iconName,
            title,
            is_fullscreen: Boolean(win.is_fullscreen()),
            is_above: Boolean(win.is_above()),
            is_maximized: isWindowMaximized(win),
            is_desktop: false,
        };
    }

    getContextAtPoint(x, y) {
        const monIdx = getMonitorIndexForPoint(x, y);
        const {win, isDesktop} = this._findWindowAtPoint(x, y);
        return this._buildContext(win, isDesktop, x, y, monIdx);
    }

    getContextAtPointer() {
        const [x, y] = global.get_pointer();
        return this.getContextAtPoint(x, y);
    }

    getContextAtPointerJson() {
        return JSON.stringify(this.getContextAtPointer());
    }

    getFocusedContext() {
        const [x, y] = global.get_pointer();
        const win = global.display.get_focus_window();
        const isDesktop = !win || win.get_window_type() === Meta.WindowType.DESKTOP;
        const monIdx = win ? win.get_monitor() : getMonitorIndexForPoint(x, y);
        return this._buildContext(win, isDesktop, x, y, monIdx);
    }

    getFocusedContextJson() {
        return JSON.stringify(this.getFocusedContext());
    }

    getMonitorInfoJson() {
        const monitors = Main.layoutManager.monitors || [];
        const primaryIndex = Main.layoutManager.primaryIndex ?? 0;
        const fallbackScale = St.ThemeContext.get_for_stage(global.stage)?.scale_factor ?? 1;

        const info = monitors.map((m, idx) => {
            let wa = {x: m.x, y: m.y, width: m.width, height: m.height};
            try {
                const rect = Main.layoutManager.getWorkAreaForMonitor(idx);
                if (rect) {
                    wa = {
                        x: rect.x,
                        y: rect.y,
                        width: rect.width,
                        height: rect.height,
                    };
                }
            } catch {
                // Fallback to full monitor bounds
            }

            const scale = (Number.isFinite(m.geometry_scale) && m.geometry_scale > 0)
                ? m.geometry_scale
                : fallbackScale;

            return {
                index: idx,
                x: m.x,
                y: m.y,
                width: m.width,
                height: m.height,
                scale,
                is_primary: idx === primaryIndex,
                work_area: wa,
            };
        });

        return JSON.stringify(info);
    }

    _findWindowById(winId) {
        const target = Number(winId) >>> 0;
        if (target === 0)
            return global.display.get_focus_window();

        const actors = global.get_window_actors();
        for (const actor of actors) {
            const win = actor?.meta_window;
            if (!win)
                continue;
            if ((Number(win.get_id()) >>> 0) === target || Number(win.get_id()) === Number(winId))
                return win;
        }

        if (typeof global.display.list_all_windows === 'function') {
            for (const win of global.display.list_all_windows()) {
                if ((Number(win.get_id()) >>> 0) === target || Number(win.get_id()) === Number(winId))
                    return win;
            }
        }

        return null;
    }

    windowAction(winId, op) {
        if (this._destroyed)
            return false;

        const win = this._findWindowById(winId);
        if (!win)
            return false;

        switch (op) {
        case 'maximize_restore': {
            if (win.is_fullscreen())
                win.unmake_fullscreen();
            if (isWindowMaximized(win))
                unmaximizeWindow(win);
            else
                maximizeWindow(win);
            return true;
        }
        case 'minimize': {
            if (win.can_minimize()) {
                win.minimize();
                return true;
            }
            return false;
        }
        case 'close': {
            if (win.can_close()) {
                win.delete(global.get_current_time());
                return true;
            }
            return false;
        }
        case 'toggle_top_most': {
            if (win.is_above())
                win.unmake_above();
            else
                win.make_above();
            return true;
        }
        case 'dock_left': {
            return this._dockWindow(win, 'left');
        }
        case 'dock_right': {
            return this._dockWindow(win, 'right');
        }
        case 'activate': {
            Main.activateWindow(win);
            return true;
        }
        default:
            return false;
        }
    }

    _dockWindow(win, side) {
        if (win.is_fullscreen())
            win.unmake_fullscreen();
        if (isWindowAnyMaximized(win))
            unmaximizeWindow(win);

        const monIdx = win.get_monitor();
        const wa = Main.layoutManager.getWorkAreaForMonitor(monIdx);
        if (!wa)
            return false;

        const halfW = Math.floor(wa.width / 2);
        const targetX = side === 'left' ? wa.x : wa.x + halfW;
        const targetW = side === 'left' ? halfW : (wa.width - halfW);
        win.move_resize_frame(true, targetX, wa.y, targetW, wa.height);
        return true;
    }

    _setCrosshairCursor(enabled) {
        try {
            if (typeof global.stage?.set_cursor_type === 'function' && Clutter.CursorType) {
                global.stage.set_cursor_type(
                    enabled ? Clutter.CursorType.CROSSHAIR : Clutter.CursorType.DEFAULT
                );
                return;
            }
        } catch {
            // Fall back to GNOME 47-48 Meta.Display.set_cursor API
        }
        try {
            if (typeof global.display?.set_cursor === 'function' && Meta.Cursor) {
                global.display.set_cursor(
                    enabled ? Meta.Cursor.CROSSHAIR : Meta.Cursor.DEFAULT
                );
            }
        } catch {
            // Cursor API unavailable; never abort modal picker or leak modal grab
        }
    }

    pickWindow() {
        if (this._destroyed)
            return Promise.resolve('{"cancelled":true}');

        // Cancel any previous in-flight picker cleanly before starting a new one.
        if (this._pickState)
            this._finishPick('{"cancelled":true}');

        return new Promise(resolve => {
            const bounds = getVirtualDesktopBounds();
            const backdrop = new St.Widget({
                name: 'wgestures-picker-backdrop',
                style_class: 'wgestures-picker-backdrop',
                reactive: true,
                can_focus: true,
                x: bounds.x,
                y: bounds.y,
                width: bounds.width,
                height: bounds.height,
            });

            const highlight = new St.Widget({
                name: 'wgestures-picker-highlight',
                style_class: 'wgestures-picker-highlight',
                reactive: false,
                can_focus: false,
                visible: false,
            });

            const badge = new St.Label({
                name: 'wgestures-picker-badge',
                style_class: 'wgestures-picker-badge',
                reactive: false,
                can_focus: false,
                visible: false,
                text: '',
            });

            Main.layoutManager.uiGroup.add_child(highlight);
            Main.layoutManager.uiGroup.add_child(badge);
            Main.layoutManager.uiGroup.add_child(backdrop);
            Main.layoutManager.uiGroup.set_child_above_sibling(backdrop, null);

            let grab = null;
            try {
                grab = Main.pushModal(backdrop, {actionMode: Shell.ActionMode.NORMAL});
                backdrop.grab_key_focus();
                this._setCrosshairCursor(true);
            } catch (e) {
                console.error(`[wgestures-shell] PickWindow pushModal failed: ${e}`);
                if (grab) {
                    try {
                        Main.popModal(grab);
                    } catch {
                        // ignore
                    }
                    grab = null;
                }
                this._setCrosshairCursor(false);
                for (const actor of [backdrop, highlight, badge]) {
                    try {
                        if (actor.get_parent())
                            actor.get_parent().remove_child(actor);
                        actor.destroy();
                    } catch {
                        // ignore
                    }
                }
                resolve('{"cancelled":true}');
                return;
            }

            const state = {
                resolve,
                backdrop,
                highlight,
                badge,
                grab,
                motionId: 0,
                buttonId: 0,
                keyId: 0,
                finished: false,
            };
            this._pickState = state;

            const updateHoverPreview = (px, py) => {
                if (state.finished)
                    return;
                const {win, isDesktop} = this._findWindowAtPoint(px, py);
                if (!win || isDesktop) {
                    state.highlight.visible = false;
                    state.badge.visible = false;
                    return;
                }
                const rect = win.get_frame_rect();
                state.highlight.set_position(rect.x, rect.y);
                state.highlight.set_size(Math.max(1, rect.width), Math.max(1, rect.height));
                state.highlight.visible = true;

                const ctx = this._buildContext(win, false, px, py, win.get_monitor());
                const caption = ctx.app_id
                    ? `${ctx.display_name} (${ctx.app_id})`
                    : (ctx.display_name || ctx.wm_class || ctx.title);
                if (caption) {
                    state.badge.text = caption;
                    state.badge.set_position(rect.x + 8, Math.max(bounds.y + 8, rect.y + 8));
                    state.badge.visible = true;
                } else {
                    state.badge.visible = false;
                }
            };

            state.motionId = backdrop.connect('motion-event', (_actor, event) => {
                const [ex, ey] = event.get_coords();
                updateHoverPreview(ex, ey);
                return Clutter.EVENT_STOP;
            });

            state.buttonId = backdrop.connect('button-press-event', (_actor, event) => {
                const button = event.get_button();
                if (button === Clutter.BUTTON_PRIMARY) {
                    const [ex, ey] = event.get_coords();
                    const ctx = this.getContextAtPoint(ex, ey);
                    this._finishPick(JSON.stringify(ctx));
                } else {
                    this._finishPick('{"cancelled":true}');
                }
                return Clutter.EVENT_STOP;
            });

            state.keyId = backdrop.connect('key-press-event', (_actor, event) => {
                const sym = event.get_key_symbol();
                if (sym === Clutter.KEY_Escape)
                    this._finishPick('{"cancelled":true}');
                return Clutter.EVENT_STOP;
            });

            // Initialize hover highlight at current pointer position immediately.
            try {
                const [initX, initY] = global.get_pointer();
                updateHoverPreview(initX, initY);
            } catch {
                // ignore initial preview errors
            }
        });
    }

    _finishPick(resultJson) {
        const state = this._pickState;
        if (!state || state.finished)
            return;

        state.finished = true;
        this._pickState = null;

        try {
            if (state.motionId)
                state.backdrop.disconnect(state.motionId);
            if (state.buttonId)
                state.backdrop.disconnect(state.buttonId);
            if (state.keyId)
                state.backdrop.disconnect(state.keyId);
        } catch {
            // ignore disconnect errors
        } finally {
            this._setCrosshairCursor(false);

            if (state.grab) {
                try {
                    Main.popModal(state.grab);
                } catch (e) {
                    console.error(`[wgestures-shell] Failed to popModal: ${e}`);
                }
                state.grab = null;
            }

            for (const actor of [state.backdrop, state.highlight, state.badge]) {
                try {
                    if (actor.get_parent())
                        actor.get_parent().remove_child(actor);
                    actor.destroy();
                } catch {
                    // ignore actor cleanup errors
                }
            }
        }

        try {
            state.resolve(resultJson);
        } catch (e) {
            console.error(`[wgestures-shell] Failed to resolve PickWindow promise: ${e}`);
        }
    }

    getClipboardText() {
        if (this._destroyed)
            return Promise.resolve('');

        return new Promise(resolve => {
            let settled = false;
            let timeoutId = 0;

            const finish = value => {
                if (settled)
                    return;
                settled = true;
                if (timeoutId) {
                    GLib.Source.remove(timeoutId);
                    this._clipboardTimers.delete(timeoutId);
                    timeoutId = 0;
                }
                resolve(typeof value === 'string' ? value : '');
            };

            timeoutId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, CLIPBOARD_TIMEOUT_MS, () => {
                this._clipboardTimers.delete(timeoutId);
                timeoutId = 0;
                finish('');
                return GLib.SOURCE_REMOVE;
            });
            this._clipboardTimers.add(timeoutId);

            try {
                const clipboard = St.Clipboard.get_default();
                clipboard.get_text(St.ClipboardType.CLIPBOARD, (_clip, text) => {
                    finish(text ?? '');
                });
            } catch (e) {
                console.error(`[wgestures-shell] St.Clipboard.get_text error: ${e}`);
                finish('');
            }
        });
    }

    setClipboardText(text) {
        if (this._destroyed)
            return false;
        try {
            const clipboard = St.Clipboard.get_default();
            clipboard.set_text(St.ClipboardType.CLIPBOARD, String(text ?? ''));
            return true;
        } catch (e) {
            console.error(`[wgestures-shell] St.Clipboard.set_text error: ${e}`);
            return false;
        }
    }

    destroy() {
        this._destroyed = true;

        if (this._pickState)
            this._finishPick('{"cancelled":true}');

        for (const tid of this._clipboardTimers) {
            try {
                GLib.Source.remove(tid);
            } catch {
                // ignore
            }
        }
        this._clipboardTimers.clear();

        if (this._pointerPollId) {
            GLib.Source.remove(this._pointerPollId);
            this._pointerPollId = 0;
        }

        this._unbindFocusedWindow();

        if (this._focusChangedId) {
            global.display.disconnect(this._focusChangedId);
            this._focusChangedId = 0;
        }
        if (this._fullscreenChangedId) {
            global.display.disconnect(this._fullscreenChangedId);
            this._fullscreenChangedId = 0;
        }
        if (this._workspaceChangedId) {
            global.workspace_manager.disconnect(this._workspaceChangedId);
            this._workspaceChangedId = 0;
        }

        this._onActiveContextChanged = null;
    }
}

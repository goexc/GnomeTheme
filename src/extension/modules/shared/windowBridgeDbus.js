// Aero7 Glass - Shared Wayland Window Management D-Bus Bridge (`org.aero7.ShellBridge`)
// Provides native GNOME 47-49 / Mutter Wayland window control for Aero7 GTK4 desktop apps:
//   - Always-on-top (`make_above` / `unmake_above`) for Task Manager & utility windows
//   - Exact window positioning & geometry queries (`move_frame` / `get_frame_rect`) for floating Desktop Gadgets
//   - Clean hide-when-minimized / restore (`minimize` / `unminimize` + taskbar skip tracking)
//   - Process/app window activation (`ActivateWindow`) for Task Manager "Switch to"

import Gio from 'gi://Gio';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';

export const SHELL_BRIDGE_BUS = 'org.aero7.ShellBridge';
export const SHELL_BRIDGE_PATH = '/org/aero7/ShellBridge';
export const SHELL_BRIDGE_IFACE = 'org.aero7.ShellBridge';

const SHELL_BRIDGE_IFACE_XML = `
<node>
  <interface name="org.aero7.ShellBridge">
    <method name="SetWindowAbove">
      <arg name="app_id_or_title" type="s" direction="in"/>
      <arg name="above" type="b" direction="in"/>
      <arg name="ok" type="b" direction="out"/>
    </method>
    <method name="MoveWindow">
      <arg name="title_or_class" type="s" direction="in"/>
      <arg name="x" type="i" direction="in"/>
      <arg name="y" type="i" direction="in"/>
      <arg name="ok" type="b" direction="out"/>
    </method>
    <method name="GetWindowGeometry">
      <arg name="title_or_class" type="s" direction="in"/>
      <arg name="ok" type="b" direction="out"/>
      <arg name="x" type="i" direction="out"/>
      <arg name="y" type="i" direction="out"/>
      <arg name="width" type="i" direction="out"/>
      <arg name="height" type="i" direction="out"/>
    </method>
    <method name="SetWindowSkipTaskbar">
      <arg name="app_id_or_title" type="s" direction="in"/>
      <arg name="minimized_hide" type="b" direction="in"/>
      <arg name="ok" type="b" direction="out"/>
    </method>
    <method name="ActivateWindow">
      <arg name="app_id_or_title" type="s" direction="in"/>
      <arg name="pid" type="i" direction="in"/>
      <arg name="ok" type="b" direction="out"/>
    </method>
    <method name="SetWindowGlassMargins">
      <arg name="wm_class_or_title" type="s" direction="in"/>
      <arg name="top" type="i" direction="in"/>
      <arg name="right" type="i" direction="in"/>
      <arg name="bottom" type="i" direction="in"/>
      <arg name="left" type="i" direction="in"/>
      <arg name="ok" type="b" direction="out"/>
    </method>
    <method name="ListWindowRects">
      <arg type="s" direction="out" name="windowsJson"/>
    </method>
    <method name="DropFilesOnDesktop">
      <arg name="uris" type="as" direction="in"/>
      <arg name="x" type="i" direction="in"/>
      <arg name="y" type="i" direction="in"/>
      <arg name="ok" type="b" direction="out"/>
    </method>
  </interface>
</node>`;

const MAX_ABS_COORD = 32768;

function _norm(value) {
    return String(value ?? '').trim().toLowerCase();
}

function _stripDesktopSuffix(value) {
    return value.endsWith('.desktop') ? value.slice(0, -8) : value;
}

function _isControllableWindow(win) {
    if (!win)
        return false;
    try {
        if (typeof win.is_override_redirect === 'function' && win.is_override_redirect())
            return false;
        if (typeof win.get_window_type === 'function') {
            const wtype = win.get_window_type();
            if (wtype === Meta.WindowType.DESKTOP || wtype === Meta.WindowType.DOCK)
                return false;
        }
    } catch (_e) {
        return false;
    }
    return true;
}

export class AeroShellWindowBridge {
    constructor(onSkipTaskbarChanged = null, onGlassMarginsChanged = null, onDesktopDrop = null) {
        this._onSkipTaskbarChanged = typeof onSkipTaskbarChanged === 'function'
            ? onSkipTaskbarChanged
            : null;
        this._onGlassMarginsChanged = typeof onGlassMarginsChanged === 'function'
            ? onGlassMarginsChanged
            : null;
        this._onDesktopDrop = typeof onDesktopDrop === 'function'
            ? onDesktopDrop
            : null;
        this._exportedObject = null;
        this._ownNameId = 0;
        this._enabled = false;
        this._destroyed = false;
        this._hiddenWindows = new Map();
        this._glassMargins = new Map();
    }

    setGlassMarginsCallback(cb) {
        this._onGlassMarginsChanged = typeof cb === 'function' ? cb : null;
    }

    setDesktopDropCallback(cb) {
        this._onDesktopDrop = typeof cb === 'function' ? cb : null;
    }

    getWindowGlassMargins(win) {
        if (!win)
            return null;
        const rec = this._glassMargins.get(win);
        return rec ? rec.margins : null;
    }

    enable() {
        if (this._destroyed || this._enabled)
            return;
        this._enabled = true;

        try {
            this._ownNameId = Gio.bus_own_name(
                Gio.BusType.SESSION,
                SHELL_BRIDGE_BUS,
                Gio.BusNameOwnerFlags.ALLOW_REPLACEMENT | Gio.BusNameOwnerFlags.REPLACE,
                (conn) => this._exportOnConnection(conn),
                null,
                () => this._unexportObject()
            );
        } catch (err) {
            this._ownNameId = 0;
            this._enabled = false;
            logError(err, '[Aero7-Glass] Failed to own org.aero7.ShellBridge D-Bus name');
        }
    }

    disable() {
        this._teardown();
    }

    destroy() {
        this._destroyed = true;
        this._teardown();
    }

    isWindowHiddenFromTaskbar(win) {
        return Boolean(win && this._hiddenWindows.has(win));
    }

    _teardown() {
        this._enabled = false;
        this._clearHiddenWindows();
        this._clearGlassMargins();
        this._unexportObject();

        if (this._ownNameId) {
            try {
                Gio.bus_unown_name(this._ownNameId);
            } catch (_e) {
                // Ignore unown errors during Shell shutdown
            }
            this._ownNameId = 0;
        }
    }

    _clearHiddenWindows() {
        for (const [win, sigId] of this._hiddenWindows.entries()) {
            if (sigId) {
                try {
                    win.disconnect(sigId);
                } catch (_e) {
                    // Window may already be finalized
                }
            }
        }
        this._hiddenWindows.clear();
    }

    _clearGlassMargins() {
        for (const [win, rec] of this._glassMargins.entries()) {
            if (rec?.sigId) {
                try {
                    win.disconnect(rec.sigId);
                } catch (_e) {
                    // Window may already be finalized
                }
            }
        }
        this._glassMargins.clear();
    }

    _untrackGlassMargins(win, disconnectSignal = true) {
        if (!win || !this._glassMargins.has(win))
            return;
        const rec = this._glassMargins.get(win);
        this._glassMargins.delete(win);
        if (disconnectSignal && rec?.sigId) {
            try {
                win.disconnect(rec.sigId);
            } catch (_e) {
                // Ignore disconnect on finalized MetaWindow
            }
        }
    }

    _trackHiddenWindow(win) {
        if (!win || this._hiddenWindows.has(win))
            return;
        let sigId = 0;
        try {
            if (typeof win.connect === 'function') {
                sigId = win.connect('unmanaged', () => {
                    this._untrackHiddenWindow(win, false);
                });
            }
        } catch (_e) {
            sigId = 0;
        }
        this._hiddenWindows.set(win, sigId);
    }

    _untrackHiddenWindow(win, disconnectSignal = true) {
        if (!win || !this._hiddenWindows.has(win))
            return;
        const sigId = this._hiddenWindows.get(win);
        this._hiddenWindows.delete(win);
        if (disconnectSignal && sigId) {
            try {
                win.disconnect(sigId);
            } catch (_e) {
                // Ignore disconnect on finalized MetaWindow
            }
        }
    }

    _exportOnConnection(conn) {
        if (this._destroyed || !this._enabled || !conn)
            return;
        this._unexportObject();

        const bridgeImpl = {
            SetWindowAbove: (appIdOrTitle, above) =>
                this._handleSetWindowAbove(appIdOrTitle, above),
            MoveWindow: (titleOrClass, x, y) =>
                this._handleMoveWindow(titleOrClass, x, y),
            GetWindowGeometry: (titleOrClass) =>
                this._handleGetWindowGeometry(titleOrClass),
            SetWindowSkipTaskbar: (appIdOrTitle, minimizedHide) =>
                this._handleSetWindowSkipTaskbar(appIdOrTitle, minimizedHide),
            ActivateWindow: (appIdOrTitle, pid) =>
                this._handleActivateWindow(appIdOrTitle, pid),
            SetWindowGlassMargins: (wmClassOrTitle, top, right, bottom, left) =>
                this._handleSetWindowGlassMargins(wmClassOrTitle, top, right, bottom, left),
            ListWindowRects: () =>
                this._handleListWindowRects(),
            DropFilesOnDesktop: (uris, x, y) =>
                this._handleDropFilesOnDesktop(uris, x, y),
        };

        try {
            this._exportedObject = Gio.DBusExportedObject.wrapJSObject(
                SHELL_BRIDGE_IFACE_XML,
                bridgeImpl
            );
            this._exportedObject.export(conn, SHELL_BRIDGE_PATH);
        } catch (err) {
            this._exportedObject = null;
            logError(err, '[Aero7-Glass] Failed to export /org/aero7/ShellBridge object');
        }
    }

    _unexportObject() {
        if (!this._exportedObject)
            return;
        try {
            this._exportedObject.unexport();
        } catch (_e) {
            // Ignore unexport error during teardown
        }
        this._exportedObject = null;
    }

    _collectCandidateWindows() {
        const seen = new Set();
        const ordered = [];

        const pushWin = (win) => {
            if (!win || seen.has(win) || !_isControllableWindow(win))
                return;
            seen.add(win);
            ordered.push(win);
        };

        try {
            const actors = global.get_window_actors?.() || [];
            // Walk top-to-bottom in stacking order so focused/frontmost windows win ties
            for (let i = actors.length - 1; i >= 0; i--) {
                const actor = actors[i];
                if (!actor || actor.is_finalized?.())
                    continue;
                pushWin(actor.get_meta_window?.());
            }
        } catch (_e) {
            // Ignore if compositor window actors are unavailable
        }

        try {
            if (typeof global.display?.list_all_windows === 'function') {
                for (const win of global.display.list_all_windows())
                    pushWin(win);
            }
        } catch (_e) {
            // Older/nested Mutter builds may omit list_all_windows
        }

        for (const win of this._hiddenWindows.keys())
            pushWin(win);

        return ordered;
    }

    _scoreWindow(win, queryNorm, queryNoDesktop, targetPid, preferMinimized = false) {
        let score = 0;

        if (targetPid > 0) {
            try {
                const winPid = typeof win.get_pid === 'function' ? Number(win.get_pid()) : 0;
                if (winPid > 0 && winPid === targetPid)
                    score = Math.max(score, 100);
            } catch (_e) {
                // Ignore PID probe error
            }
        }

        if (queryNorm) {
            let gtkAppId = '';
            let wmClass = '';
            let wmInst = '';
            let title = '';
            let trackerAppId = '';

            try {
                gtkAppId = _norm(win.get_gtk_application_id?.());
                wmClass = _norm(win.get_wm_class?.());
                wmInst = _norm(win.get_wm_class_instance?.());
                title = _norm(win.get_title?.());
                const tracker = Shell.WindowTracker?.get_default?.();
                const app = tracker?.get_window_app?.(win);
                trackerAppId = _norm(app?.get_id?.());
            } catch (_e) {
                // Keep partial fields
            }

            const classIds = [
                gtkAppId,
                _stripDesktopSuffix(gtkAppId),
                wmClass,
                _stripDesktopSuffix(wmClass),
                wmInst,
                _stripDesktopSuffix(wmInst),
                trackerAppId,
                _stripDesktopSuffix(trackerAppId),
            ].filter(Boolean);

            if (classIds.includes(queryNorm) || (queryNoDesktop && classIds.includes(queryNoDesktop))) {
                score = Math.max(score, 80);
            } else if (title && title === queryNorm) {
                score = Math.max(score, 75);
            } else if (title && title.includes(queryNorm)) {
                score = Math.max(score, 60);
            } else if (
                classIds.some((cid) => cid.includes(queryNorm) || (queryNoDesktop && cid.includes(queryNoDesktop)))
            ) {
                score = Math.max(score, 40);
            }
        }

        if (score <= 0)
            return 0;

        try {
            const isMin = Boolean(win.minimized);
            if (preferMinimized && (isMin || this._hiddenWindows.has(win)))
                score += 5;
            else if (!preferMinimized && !isMin)
                score += 2;
        } catch (_e) {
            // Ignore state tie-breaker failure
        }

        return score;
    }

    _findMatchingWindow(query, targetPid = 0, preferMinimized = false) {
        const queryNorm = _norm(query);
        const queryNoDesktop = _stripDesktopSuffix(queryNorm);
        const pidNum = Number.isFinite(Number(targetPid)) ? Math.trunc(Number(targetPid)) : 0;

        if (!queryNorm && pidNum <= 0)
            return null;

        let bestWin = null;
        let bestScore = 0;

        for (const win of this._collectCandidateWindows()) {
            const s = this._scoreWindow(win, queryNorm, queryNoDesktop, pidNum, preferMinimized);
            if (s > bestScore) {
                bestScore = s;
                bestWin = win;
                if (s >= 105)
                    break;
            }
        }

        return bestWin;
    }

    _handleSetWindowAbove(appIdOrTitle, above) {
        if (this._destroyed || !this._enabled)
            return false;
        const win = this._findMatchingWindow(appIdOrTitle);
        if (!win)
            return false;
        try {
            if (Boolean(above)) {
                if (typeof win.make_above === 'function')
                    win.make_above();
                else
                    return false;
            } else if (typeof win.unmake_above === 'function') {
                win.unmake_above();
            } else {
                return false;
            }
            return true;
        } catch (err) {
            logError(err, '[Aero7-Glass] ShellBridge SetWindowAbove failed');
            return false;
        }
    }

    _handleMoveWindow(titleOrClass, x, y) {
        if (this._destroyed || !this._enabled)
            return false;
        const nx = Math.round(Number(x));
        const ny = Math.round(Number(y));
        if (!Number.isFinite(nx) || !Number.isFinite(ny))
            return false;
        if (Math.abs(nx) > MAX_ABS_COORD || Math.abs(ny) > MAX_ABS_COORD)
            return false;

        const win = this._findMatchingWindow(titleOrClass);
        if (!win || typeof win.move_frame !== 'function')
            return false;

        try {
            win.move_frame(true, nx, ny);
            return true;
        } catch (err) {
            logError(err, '[Aero7-Glass] ShellBridge MoveWindow failed');
            return false;
        }
    }

    _handleGetWindowGeometry(titleOrClass) {
        if (this._destroyed || !this._enabled)
            return [false, 0, 0, 0, 0];
        const win = this._findMatchingWindow(titleOrClass);
        if (!win || typeof win.get_frame_rect !== 'function')
            return [false, 0, 0, 0, 0];
        try {
            const rect = win.get_frame_rect();
            if (!rect)
                return [false, 0, 0, 0, 0];
            return [
                true,
                Math.round(rect.x),
                Math.round(rect.y),
                Math.round(rect.width),
                Math.round(rect.height),
            ];
        } catch (err) {
            logError(err, '[Aero7-Glass] ShellBridge GetWindowGeometry failed');
            return [false, 0, 0, 0, 0];
        }
    }

    _handleSetWindowSkipTaskbar(appIdOrTitle, minimizedHide) {
        if (this._destroyed || !this._enabled)
            return false;
        const hide = Boolean(minimizedHide);
        const win = this._findMatchingWindow(appIdOrTitle, 0, !hide);
        if (!win)
            return false;

        try {
            if (hide) {
                this._trackHiddenWindow(win);
                if (typeof win.set_skip_taskbar === 'function')
                    win.set_skip_taskbar(true);
                if (!win.minimized && typeof win.minimize === 'function')
                    win.minimize();
            } else {
                this._untrackHiddenWindow(win, true);
                if (typeof win.set_skip_taskbar === 'function')
                    win.set_skip_taskbar(false);
                if (win.minimized && typeof win.unminimize === 'function')
                    win.unminimize();
                const ts = global.get_current_time?.() ?? 0;
                const activeWs = global.workspace_manager?.get_active_workspace?.();
                if (
                    activeWs &&
                    typeof win.change_workspace === 'function' &&
                    !win.is_on_all_workspaces?.()
                ) {
                    win.change_workspace(activeWs);
                }
                win.activate?.(ts);
            }

            if (this._onSkipTaskbarChanged) {
                try {
                    this._onSkipTaskbarChanged(win, hide);
                } catch (_cbErr) {
                    // Keep D-Bus call fail-safe
                }
            }
            return true;
        } catch (err) {
            logError(err, '[Aero7-Glass] ShellBridge SetWindowSkipTaskbar failed');
            return false;
        }
    }

    _handleActivateWindow(appIdOrTitle, pid) {
        if (this._destroyed || !this._enabled)
            return false;
        const win = this._findMatchingWindow(appIdOrTitle, pid, false);
        if (!win)
            return false;
        try {
            if (win.minimized && typeof win.unminimize === 'function')
                win.unminimize();
            const ts = global.get_current_time?.() ?? 0;
            const ws = win.get_workspace?.();
            if (ws && typeof ws.activate_with_focus === 'function')
                ws.activate_with_focus(win, ts);
            else
                win.activate?.(ts);
            return true;
        } catch (err) {
            logError(err, '[Aero7-Glass] ShellBridge ActivateWindow failed');
            return false;
        }
    }

    _handleSetWindowGlassMargins(wmClassOrTitle, top, right, bottom, left) {
        if (this._destroyed || !this._enabled)
            return false;
        const win = this._findMatchingWindow(wmClassOrTitle, 0, false);
        if (!win)
            return false;

        const clampMargin = (val) => {
            const n = Math.round(Number(val));
            if (!Number.isFinite(n))
                return 0;
            if (n < 0)
                return -1;
            return Math.min(512, n);
        };
        const margins = {
            top: clampMargin(top),
            right: clampMargin(right),
            bottom: clampMargin(bottom),
            left: clampMargin(left),
        };

        try {
            const isReset =
                margins.top === 0 &&
                margins.right === 0 &&
                margins.bottom === 0 &&
                margins.left === 0;
            if (isReset) {
                this._untrackGlassMargins(win, true);
            } else {
                const existing = this._glassMargins.get(win);
                if (existing) {
                    existing.margins = margins;
                } else {
                    let sigId = 0;
                    try {
                        if (typeof win.connect === 'function') {
                            sigId = win.connect('unmanaged', () => {
                                this._untrackGlassMargins(win, false);
                            });
                        }
                    } catch (_e) {
                        sigId = 0;
                    }
                    this._glassMargins.set(win, { margins, sigId });
                }
            }

            if (this._onGlassMarginsChanged) {
                try {
                    this._onGlassMarginsChanged(win, isReset ? null : margins);
                } catch (_cbErr) {
                    // Keep D-Bus call fail-safe
                }
            }
            return true;
        } catch (err) {
            logError(err, '[Aero7-Glass] ShellBridge SetWindowGlassMargins failed');
            return false;
        }
    }

    _handleListWindowRects() {
        if (this._destroyed || !this._enabled)
            return '[]';

        const result = [];
        const seen = new Set();
        try {
            const activeWs = global.workspace_manager?.get_active_workspace?.() || null;
            const focusWin = global.display?.focus_window || null;
            const tracker = Shell.WindowTracker?.get_default?.() || null;
            const actors = global.get_window_actors?.() || [];

            // Walk top-to-bottom in live compositor stacking Z-order
            for (let i = actors.length - 1; i >= 0; i--) {
                const actor = actors[i];
                if (!actor || actor.is_finalized?.())
                    continue;
                if (actor.visible === false)
                    continue;

                const win = actor.get_meta_window?.();
                if (!win || seen.has(win))
                    continue;
                seen.add(win);

                try {
                    if (typeof win.is_override_redirect === 'function' && win.is_override_redirect())
                        continue;
                    const wtype = typeof win.get_window_type === 'function' ? win.get_window_type() : null;
                    if (wtype !== Meta.WindowType.NORMAL && wtype !== Meta.WindowType.DIALOG)
                        continue;
                    if (win.minimized || win.is_hidden?.())
                        continue;
                    if (
                        activeWs &&
                        !win.is_on_all_workspaces?.() &&
                        typeof win.located_on_workspace === 'function' &&
                        !win.located_on_workspace(activeWs)
                    )
                        continue;

                    const rect = win.get_frame_rect?.();
                    if (!rect || rect.width <= 0 || rect.height <= 0)
                        continue;

                    const app = tracker?.get_window_app?.(win);
                    const appId =
                        win.get_gtk_application_id?.() ||
                        app?.get_id?.() ||
                        win.get_wm_class?.() ||
                        '';
                    const winId = typeof win.get_id === 'function' ? Number(win.get_id()) : 0;

                    result.push({
                        id: Number.isFinite(winId) ? winId : 0,
                        title: String(win.get_title?.() || ''),
                        app_id: String(appId || ''),
                        x: Math.round(rect.x),
                        y: Math.round(rect.y),
                        w: Math.round(rect.width),
                        h: Math.round(rect.height),
                        focused: Boolean(win.appears_focused || win === focusWin),
                        minimized: false,
                    });
                } catch (_winErr) {
                    // Skip transient or unmanaged window
                }
            }
        } catch (err) {
            logError(err, '[Aero7-Glass] ShellBridge ListWindowRects failed');
            return '[]';
        }

        try {
            return JSON.stringify(result);
        } catch (_jsonErr) {
            return '[]';
        }
    }

    _handleDropFilesOnDesktop(uris, x, y) {
        if (this._destroyed || !this._enabled || !this._onDesktopDrop)
            return false;
        if (!Array.isArray(uris) || uris.length === 0)
            return false;
        const cleanUris = [];
        for (const raw of uris) {
            if (cleanUris.length >= 256)
                break;
            const s = String(raw ?? '').trim();
            if (s.length > 0)
                cleanUris.push(s);
        }
        if (cleanUris.length === 0)
            return false;

        const nx = Math.round(Number(x));
        const ny = Math.round(Number(y));
        const safeX = Number.isFinite(nx) && Math.abs(nx) <= MAX_ABS_COORD ? nx : -1;
        const safeY = Number.isFinite(ny) && Math.abs(ny) <= MAX_ABS_COORD ? ny : -1;

        try {
            return Boolean(this._onDesktopDrop(cleanUris, safeX, safeY));
        } catch (err) {
            logError(err, '[Aero7-Glass] ShellBridge DropFilesOnDesktop failed');
            return false;
        }
    }
}

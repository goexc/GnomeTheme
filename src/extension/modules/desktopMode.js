// Aero7 Glass - Classic Desktop Login Mode & Windows (Super) Key Start Menu Binding
// 1. Skips GNOME Shell's startup Activities Overview so login lands directly on the clean Aero7 desktop.
// 2. Hides the redundant stock GNOME Dash dock.
// 3. Intercepts global.display 'overlay-key' (Windows/Super key tap) to open/close Aero7 Start Menu.
// 4. Suppresses GNOME Shell's AppFavorites pin/unpin top banner notifications (Win7 has none).

import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import * as AppFavorites from 'resource:///org/gnome/shell/ui/appFavorites.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as SystemActions from 'resource:///org/gnome/shell/misc/systemActions.js';

export class AeroDesktopMode {
    constructor(settings, startMenu) {
        this._settings = settings;
        this._startMenu = startMenu;
        this._origRunStartup = null;
        this._origHasOverview = null;
        this._startupSignalId = 0;
        this._dashVisSignalId = 0;
        this._dashWasVisible = true;
        this._hideIdleId = 0;
        this._blockedOverlayIds = [];
        this._overlayKeyId = 0;
        this._taskMgrKeyAdded = false;
        this._runKeyAdded = false;
        this._explorerKeyAdded = false;
        this._stageKeyPressId = 0;
        this._focusWindowSigId = 0;
        this._hadFocusedWindow = false;
        this._lastWindowLostFocusUs = 0;
        this._lastShutdownTriggerUs = 0;
        this._favInstance = null;
        this._origFavShowNotification = null;
        this._favHadOwnShowNotification = false;
        this._destroyed = false;
    }

    enable() {
        this._destroyed = false;

        // 1. Skip login startup Overview cleanly
        if (this._settings.get_boolean('skip-startup-overview')) {
            if (Main.layoutManager._startingUp) {
                if (Main.sessionMode && Main.sessionMode.hasOverview) {
                    this._origHasOverview = Main.sessionMode.hasOverview;
                    Main.sessionMode.hasOverview = false;
                }
                if (Main.overview && typeof Main.overview.runStartupAnimation === 'function') {
                    this._origRunStartup = Main.overview.runStartupAnimation;
                    Main.overview.runStartupAnimation = (callback) => {
                        if (typeof callback === 'function')
                            callback();
                    };
                }
                this._startupSignalId = Main.layoutManager.connect('startup-complete', () => {
                    this._restoreStartupHooks();
                    if (Main.overview?.visible)
                        Main.overview.hide();
                    // Re-sync overlay-key after startup settles
                    this._syncSuperKey();
                });
            } else if (Main.overview?.visible) {
                this._hideIdleId = GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
                    this._hideIdleId = 0;
                    if (!this._destroyed && Main.overview?.visible)
                        Main.overview.hide();
                    return GLib.SOURCE_REMOVE;
                });
            }
        }

        // 2. Hide stock GNOME Dash dock
        this._syncDashVisibility();

        // 3. Bind Windows (Super) key to Aero7 Start Menu
        this._syncSuperKey();

        // 4. Bind classic Windows 7 shortcuts (Ctrl+Shift+Esc, Super+R, Super+E)
        this._bindAeroShortcuts();

        // 5. Handle Alt+F4 when desktop is focused (no normal application window focused)
        this._connectDesktopAltF4();

        // 6. Suppress stock GNOME AppFavorites pin/unpin top banner notifications (Win7 has none)
        this._suppressFavoriteNotifications();
    }

    _connectDesktopAltF4() {
        const curFocus = global.display?.focus_window || null;
        this._hadFocusedWindow = Boolean(curFocus && curFocus.get_window_type?.() !== Meta.WindowType.DESKTOP);

        if (!this._focusWindowSigId && global.display) {
            this._focusWindowSigId = global.display.connect('notify::focus-window', () => {
                const win = global.display?.focus_window || null;
                const isNormal = Boolean(win && win.get_window_type?.() !== Meta.WindowType.DESKTOP);
                if (this._hadFocusedWindow && !isNormal)
                    this._lastWindowLostFocusUs = GLib.get_monotonic_time();
                this._hadFocusedWindow = isNormal;
            });
        }

        if (!this._stageKeyPressId && global.stage) {
            this._stageKeyPressId = global.stage.connect('key-press-event', (_stage, event) => {
                if (this._destroyed || Main.overview?.visible || Main.modalCount > 0)
                    return Clutter.EVENT_PROPAGATE;
                if (Main.screenShield?.locked || Main.sessionMode?.currentMode === 'unlock-dialog')
                    return Clutter.EVENT_PROPAGATE;

                const sym = event.get_key_symbol();
                if (sym !== Clutter.KEY_F4)
                    return Clutter.EVENT_PROPAGATE;

                const mods = event.get_state();
                const alt = Boolean(mods & Clutter.ModifierType.MOD1_MASK);
                const ctrl = Boolean(mods & Clutter.ModifierType.CONTROL_MASK);
                const shift = Boolean(mods & Clutter.ModifierType.SHIFT_MASK);
                const superMod = Boolean(mods & (Clutter.ModifierType.SUPER_MASK | Clutter.ModifierType.MOD4_MASK));
                if (!alt || ctrl || shift || superMod)
                    return Clutter.EVENT_PROPAGATE;

                const focusWin = global.display?.focus_window || null;
                if (focusWin && focusWin.get_window_type?.() !== Meta.WindowType.DESKTOP)
                    return Clutter.EVENT_PROPAGATE;

                if (typeof event.is_repeat === 'function' && event.is_repeat())
                    return Clutter.EVENT_STOP;

                // Brief grace period so holding Alt+F4 to close an app never accidentally opens Shut Down
                const nowUs = GLib.get_monotonic_time();
                if (nowUs - this._lastWindowLostFocusUs < 300000)
                    return Clutter.EVENT_PROPAGATE;

                this._triggerDesktopShutdown();
                return Clutter.EVENT_STOP;
            });
        }
    }

    _triggerDesktopShutdown() {
        const nowUs = GLib.get_monotonic_time();
        if (nowUs - this._lastShutdownTriggerUs < 500000)
            return;
        this._lastShutdownTriggerUs = nowUs;

        try {
            if (this._settings.get_boolean('use-classic-shutdown-dialog')) {
                const binPath = GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin', 'aero7-shutdown']);
                if (GLib.file_test(binPath, GLib.FileTest.IS_EXECUTABLE)) {
                    GLib.spawn_async(null, [binPath], null, GLib.SpawnFlags.DEFAULT, null);
                    return;
                }
            }
        } catch (e) {
            logError(e, '[Aero7-Glass] Failed to launch aero7-shutdown from desktop Alt+F4');
        }

        try {
            const sysActions = SystemActions.getDefault();
            sysActions.forceUpdate?.();
            sysActions.activatePowerOff();
        } catch (e) {
            logError(e, '[Aero7-Glass] Fallback SystemActions PowerOff failed on desktop Alt+F4');
        }
    }

    _bindAeroShortcuts() {
        if (!this._taskMgrKeyAdded) {
            try {
                Main.wm.addKeybinding(
                    'taskmgr-shortcut',
                    this._settings,
                    Meta.KeyBindingFlags.NONE,
                    Shell.ActionMode.NORMAL,
                    () => this._launchTaskManager()
                );
                this._taskMgrKeyAdded = true;
            } catch (e) {
                logError(e, '[Aero7-Glass] Could not register Ctrl+Shift+Esc Task Manager shortcut');
            }
        }
        if (!this._runKeyAdded) {
            try {
                Main.wm.addKeybinding(
                    'run-shortcut',
                    this._settings,
                    Meta.KeyBindingFlags.NONE,
                    Shell.ActionMode.NORMAL,
                    () => this._launchAeroBin('aero7-run', [], 'org.aero7.Run.desktop')
                );
                this._runKeyAdded = true;
            } catch (e) {
                logError(e, '[Aero7-Glass] Could not register Super+R Run shortcut');
            }
        }
        if (!this._explorerKeyAdded) {
            try {
                Main.wm.addKeybinding(
                    'explorer-shortcut',
                    this._settings,
                    Meta.KeyBindingFlags.NONE,
                    Shell.ActionMode.NORMAL,
                    () => this._launchAeroBin('aero7-explorer', ['aero7://computer'], 'org.aero7.Explorer.desktop')
                );
                this._explorerKeyAdded = true;
            } catch (e) {
                logError(e, '[Aero7-Glass] Could not register Super+E Explorer shortcut');
            }
        }
    }

    launchAeroBin(binName, args = [], fallbackDesktopId = null) {
        return this._launchAeroBin(binName, Array.isArray(args) ? args : [], fallbackDesktopId);
    }

    _launchAeroBin(binName, args = [], fallbackDesktopId = null) {
        try {
            const safeArgs = Array.isArray(args) ? args : [];
            const localBin = GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin', binName]);
            if (GLib.file_test(localBin, GLib.FileTest.IS_EXECUTABLE)) {
                GLib.spawn_async(null, [localBin, ...safeArgs], null, GLib.SpawnFlags.DEFAULT, null);
                return true;
            }
            const pathBin = GLib.find_program_in_path(binName);
            if (pathBin) {
                GLib.spawn_async(null, [pathBin, ...safeArgs], null, GLib.SpawnFlags.DEFAULT, null);
                return true;
            }
            if (fallbackDesktopId) {
                const app = Shell.AppSystem.get_default().lookup_app(fallbackDesktopId);
                if (app) {
                    app.activate();
                    return true;
                }
            }
        } catch (e) {
            logError(e, `[Aero7-Glass] Failed to launch ${binName}`);
        }
        return false;
    }

    _launchTaskManager() {
        if (this._launchAeroBin('aero7-taskmgr', [], 'org.aero7.TaskManager.desktop'))
            return;
        try {
            GLib.spawn_async(null, ['gnome-system-monitor'], null, GLib.SpawnFlags.SEARCH_PATH, null);
        } catch (e) {
            logError(e, '[Aero7-Glass] Failed to launch fallback Task Manager');
        }
    }

    updateSettings() {
        this._syncDashVisibility();
        this._syncSuperKey();
    }

    _blockForeignOverlayHandlers() {
        // Temporarily block our own handler so UNBLOCKED match skips it reliably
        if (this._overlayKeyId && GObject.signal_handler_is_connected(global.display, this._overlayKeyId))
            GObject.signal_handler_block(global.display, this._overlayKeyId);

        try {
            const sigId = GObject.signal_lookup('overlay-key', global.display.constructor.$gtype);
            const matchMask = GObject.SignalMatchType.ID | GObject.SignalMatchType.UNBLOCKED;
            let guard = 0;
            while (sigId && guard++ < 16) {
                const id = GObject.signal_handler_find(
                    global.display, matchMask, sigId, 0, null, null, null);
                if (!id)
                    break;
                GObject.signal_handler_block(global.display, id);
                this._blockedOverlayIds.push(id);
            }
        } catch (e) {
            logError(e, '[Aero7-Glass] Failed to block stock overlay-key handler');
        } finally {
            if (this._overlayKeyId && GObject.signal_handler_is_connected(global.display, this._overlayKeyId))
                GObject.signal_handler_unblock(global.display, this._overlayKeyId);
        }
    }

    _syncSuperKey() {
        const want = this._settings.get_boolean('super-opens-start-menu');
        if (want) {
            // Always sweep for any stock/foreign unblocked overlay-key handlers (even after startup-complete)
            this._blockForeignOverlayHandlers();

            if (!this._overlayKeyId) {
                this._overlayKeyId = global.display.connect('overlay-key', () => {
                    if (this._destroyed)
                        return;
                    if (Main.overview?.visible)
                        Main.overview.hide();
                    this._startMenu?.toggle();
                });
                console.log(`[Aero7-Glass] Super key bound to Start Menu (blocked ${this._blockedOverlayIds.length} stock handler(s))`);
            }
        } else {
            this._restoreSuperKey();
        }
    }

    _restoreSuperKey() {
        if (this._overlayKeyId) {
            try { global.display.disconnect(this._overlayKeyId); } catch (_e) { /* ignore */ }
            this._overlayKeyId = 0;
        }
        for (const id of this._blockedOverlayIds) {
            try {
                if (GObject.signal_handler_is_connected(global.display, id))
                    GObject.signal_handler_unblock(global.display, id);
            } catch (_e) {
                // Ignore
            }
        }
        this._blockedOverlayIds = [];
    }

    _syncDashVisibility() {
        const dash = Main.overview?.dash;
        if (!dash)
            return;

        const hideDash = this._settings.get_boolean('hide-gnome-dash');
        if (hideDash) {
            if (!this._dashVisSignalId) {
                this._dashWasVisible = dash.visible;
                this._dashVisSignalId = dash.connect('notify::visible', () => {
                    if (!this._destroyed && this._settings.get_boolean('hide-gnome-dash') && dash.visible) {
                        dash.hide();
                        dash.height = 0;
                    }
                });
            }
            dash.hide();
            dash.height = 0;
        } else {
            this._restoreDash();
        }
    }

    _restoreDash() {
        const dash = Main.overview?.dash;
        if (this._dashVisSignalId && dash) {
            try { dash.disconnect(this._dashVisSignalId); } catch (_e) { /* ignore */ }
            this._dashVisSignalId = 0;
        }
        if (dash) {
            dash.height = -1;
            if (this._dashWasVisible)
                dash.show();
        }
    }

    _suppressFavoriteNotifications() {
        if (this._origFavShowNotification)
            return;
        try {
            const favs = AppFavorites.getAppFavorites();
            if (favs && typeof favs._showNotification === 'function') {
                this._favInstance = favs;
                this._favHadOwnShowNotification = Object.prototype.hasOwnProperty.call(favs, '_showNotification');
                this._origFavShowNotification = favs._showNotification;
                favs._showNotification = () => {};
            }
        } catch (e) {
            logError(e, '[Aero7-Glass] Could not suppress AppFavorites pin/unpin notifications');
        }
    }

    _restoreFavoriteNotifications() {
        if (this._favInstance && this._origFavShowNotification) {
            try {
                if (this._favHadOwnShowNotification)
                    this._favInstance._showNotification = this._origFavShowNotification;
                else
                    delete this._favInstance._showNotification;
            } catch (_e) { /* ignore */ }
        }
        this._favInstance = null;
        this._origFavShowNotification = null;
        this._favHadOwnShowNotification = false;
    }

    _restoreStartupHooks() {
        if (this._origHasOverview !== null && Main.sessionMode) {
            Main.sessionMode.hasOverview = this._origHasOverview;
            this._origHasOverview = null;
        }
        if (this._origRunStartup && Main.overview) {
            Main.overview.runStartupAnimation = this._origRunStartup;
            this._origRunStartup = null;
        }
        if (this._startupSignalId) {
            try { Main.layoutManager.disconnect(this._startupSignalId); } catch (_e) { /* ignore */ }
            this._startupSignalId = 0;
        }
    }

    destroy() {
        this._destroyed = true;
        if (this._stageKeyPressId) {
            try { global.stage.disconnect(this._stageKeyPressId); } catch (_e) { /* ignore */ }
            this._stageKeyPressId = 0;
        }
        if (this._focusWindowSigId) {
            try { global.display.disconnect(this._focusWindowSigId); } catch (_e) { /* ignore */ }
            this._focusWindowSigId = 0;
        }
        if (this._hideIdleId) {
            GLib.Source.remove(this._hideIdleId);
            this._hideIdleId = 0;
        }
        this._restoreSuperKey();
        if (this._taskMgrKeyAdded) {
            try { Main.wm.removeKeybinding('taskmgr-shortcut'); } catch (_e) { /* ignore */ }
            this._taskMgrKeyAdded = false;
        }
        if (this._runKeyAdded) {
            try { Main.wm.removeKeybinding('run-shortcut'); } catch (_e) { /* ignore */ }
            this._runKeyAdded = false;
        }
        if (this._explorerKeyAdded) {
            try { Main.wm.removeKeybinding('explorer-shortcut'); } catch (_e) { /* ignore */ }
            this._explorerKeyAdded = false;
        }
        this._restoreFavoriteNotifications();
        this._restoreStartupHooks();
        this._restoreDash();
    }
}

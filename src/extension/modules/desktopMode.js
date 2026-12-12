// Aero7 Glass - Classic Desktop Login Mode & Windows (Super) Key Start Menu Binding
// 1. Skips GNOME Shell's startup Activities Overview so login lands directly on the clean Aero7 desktop.
// 2. Hides the redundant stock GNOME Dash dock.
// 3. Intercepts global.display 'overlay-key' (Windows/Super key tap) to open/close Aero7 Start Menu.

import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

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

    _launchAeroBin(binName, args, fallbackDesktopId) {
        try {
            const localBin = GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin', binName]);
            if (GLib.file_test(localBin, GLib.FileTest.IS_EXECUTABLE)) {
                GLib.spawn_async(null, [localBin, ...args], null, GLib.SpawnFlags.DEFAULT, null);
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
            GLib.spawn_command_line_async('gnome-system-monitor');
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
        this._restoreStartupHooks();
        this._restoreDash();
    }
}

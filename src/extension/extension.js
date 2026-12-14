// Aero7 Glass Shell Suite - Main GNOME Shell 47-49 Extension Coordinator (v1.5)
// Strict session-mode isolation: in `unlock-dialog` mode ONLY AeroLockScreenStyler runs.

import { Extension } from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import { AeroPeekManager } from './modules/aeroPeek.js';
import { AeroStartMenu } from './modules/startMenu.js';
import { AeroTaskbar } from './modules/taskbar.js';
import { AeroEffectsManager } from './modules/aeroEffects.js';
import { AeroLockScreenStyler } from './modules/lockScreenStyle.js';
import { AeroWindowGlassManager } from './modules/windowGlass.js';
import { AeroFlip3D } from './modules/flip3d.js';
import { AeroAltTabSwitcher } from './modules/altTabSwitcher.js';
import { AeroDesktopMode } from './modules/desktopMode.js';
import { AeroDesktopIcons } from './modules/desktopIcons.js';

export default class Aero7GlassExtension extends Extension {
    _isUnlockDialogMode() {
        const mode = Main.sessionMode?.currentMode;
        const parent = Main.sessionMode?.parentMode;
        if (mode === 'unlock-dialog' || Boolean(Main.sessionMode?.isLocked))
            return true;
        if (mode && mode !== 'user' && parent !== 'user')
            return true;
        return false;
    }

    _destroyDesktopManagers() {
        this._desktopActive = false;

        this._desktopIcons?.destroy();
        this._desktopIcons = null;

        this._desktopMode?.destroy();
        this._desktopMode = null;

        this._effects?.destroy();
        this._effects = null;

        this._windowGlass?.destroy();
        this._windowGlass = null;

        this._altTabSwitcher?.destroy();
        this._altTabSwitcher = null;

        this._flip3d?.destroy();
        this._flip3d = null;

        this._taskbar?.destroy();
        this._taskbar = null;

        this._startMenu?.destroy();
        this._startMenu = null;

        this._peekManager?.destroy();
        this._peekManager = null;
    }

    _ensureDesktopManagers() {
        if (this._desktopActive || !this._settings || this._isUnlockDialogMode())
            return;

        this._desktopActive = true;
        try {
            this._peekManager = new AeroPeekManager(this._settings);
            this._flip3d = new AeroFlip3D(this._settings);
            this._startMenu = new AeroStartMenu(
                this._settings,
                this.path,
                (isOpen, monitorIndex) => this._taskbar?.setStartMenuOpenState(isOpen, monitorIndex)
            );
            this._altTabSwitcher = new AeroAltTabSwitcher(
                this._settings,
                this._peekManager,
                this._startMenu,
                this._flip3d
            );
            this._desktopMode = new AeroDesktopMode(this._settings, this._startMenu);
            this._desktopMode.enable();
            this._desktopIcons = new AeroDesktopIcons(this._settings);
            this._desktopIcons.enable();
            this._taskbar = new AeroTaskbar(
                this._settings,
                this.path,
                this._startMenu,
                this._peekManager,
                this._flip3d
            );
            this._windowGlass = new AeroWindowGlassManager(this._settings);
            this._effects = new AeroEffectsManager(this._settings);

            this._taskbar.enable();
            this._flip3d.enable();
            this._altTabSwitcher.enable();
            this._windowGlass.enable();
            this._effects.enable();
        } catch (err) {
            logError(err, '[Aero7-Glass] Partial desktop manager initialization failed; rolling back');
            this._destroyDesktopManagers();
        }
    }

    _dispatchSettingChanged(key) {
        if (!key || typeof key !== 'string') {
            this._desktopMode?.updateSettings();
            this._desktopIcons?.updateSettings();
            this._taskbar?.updateSettings();
            this._startMenu?.updateSettings();
            this._peekManager?.updateSettings();
            this._windowGlass?.updateSettings();
            this._flip3d?.updateSettings();
            this._altTabSwitcher?.updateSettings();
            this._lockStyler?.updateSettings();
            return;
        }

        if (key === 'plugin-language')
            return;

        if (key === 'enable-desktop-icons' || key.startsWith('desktop-')) {
            this._desktopIcons?.updateSettings();
            return;
        }

        if (
            key === 'glass-tint-color' ||
            key === 'glass-opacity' ||
            key === 'blur-radius' ||
            key === 'enable-glass-transparency' ||
            key === 'streak-intensity'
        ) {
            this._taskbar?.updateSettings();
            this._startMenu?.updateSettings();
            this._peekManager?.updateSettings();
            this._windowGlass?.updateSettings();
            this._altTabSwitcher?.updateSettings();
            this._lockStyler?.updateSettings();
            return;
        }

        if (key === 'enable-window-glass' || key.startsWith('window-glass-') || key === 'window-blur-radius') {
            this._windowGlass?.updateSettings();
            this._taskbar?.updateSettings();
            return;
        }

        if (key === 'adaptive-dpi-scaling' || key === 'ui-scale-factor') {
            this._taskbar?.updateSettings();
            this._startMenu?.updateSettings();
            this._desktopIcons?.updateSettings();
            this._windowGlass?.updateSettings();
            this._peekManager?.updateSettings();
            this._altTabSwitcher?.updateSettings();
            return;
        }

        if (
            key.startsWith('taskbar-') ||
            key === 'show-taskbar-flip3d-button' ||
            key === 'multi-monitor-taskbar-mode' ||
            key === 'pinned-sni-ids'
        ) {
            this._taskbar?.updateSettings();
            if (key === 'taskbar-height' || key === 'multi-monitor-taskbar-mode') {
                this._startMenu?.updateSettings();
                this._desktopIcons?.updateSettings();
            }
            return;
        }

        if (
            key === 'skip-startup-overview' ||
            key === 'hide-gnome-dash' ||
            key === 'super-opens-start-menu' ||
            key === 'taskmgr-shortcut' ||
            key === 'run-shortcut' ||
            key === 'explorer-shortcut'
        ) {
            this._desktopMode?.updateSettings();
            return;
        }

        if (key === 'enable-hot-track-glow') {
            this._taskbar?.updateSettings();
            return;
        }

        if (key === 'enable-aero-peek') {
            this._peekManager?.updateSettings();
            return;
        }

        if (key === 'enable-flip3d' || key === 'flip3d-shortcut') {
            this._flip3d?.updateSettings();
            return;
        }

        if (key === 'enable-alt-tab-switcher') {
            this._altTabSwitcher?.updateSettings();
            return;
        }

        if (key === 'enable-lockscreen-style') {
            this._lockStyler?.updateSettings();
            return;
        }

        if (key === 'theme-language') {
            this._desktopIcons?.updateSettings();
            this._taskbar?.updateSettings();
            this._startMenu?.updateSettings();
            return;
        }

        if (
            key === 'enable-aero-shake' ||
            key === 'enable-aero-snap-ripple' ||
            key === 'enable-window-animations' ||
            key === 'use-classic-shutdown-dialog'
        )
            return;

        // Safe fallback for any future schema key
        this._desktopMode?.updateSettings();
        this._desktopIcons?.updateSettings();
        this._taskbar?.updateSettings();
        this._startMenu?.updateSettings();
        this._peekManager?.updateSettings();
        this._windowGlass?.updateSettings();
        this._flip3d?.updateSettings();
        this._altTabSwitcher?.updateSettings();
        this._lockStyler?.updateSettings();
    }

    _onSessionModeUpdated() {
        if (!this._settings)
            return;

        if (this._isUnlockDialogMode()) {
            // Security isolation: tear down all desktop modules if Shell kept extension alive into unlock-dialog
            if (this._desktopActive)
                this._destroyDesktopManagers();
            this._lockStyler?.updateSettings();
        } else {
            this._lockStyler?.updateSettings();
            if (!this._desktopActive)
                this._ensureDesktopManagers();
        }
    }

    enable() {
        this._settings = this.getSettings();
        this._settingsSignalId = 0;
        this._sessionModeSignalId = 0;
        this._desktopActive = false;

        this._peekManager = null;
        this._flip3d = null;
        this._startMenu = null;
        this._altTabSwitcher = null;
        this._desktopMode = null;
        this._desktopIcons = null;
        this._taskbar = null;
        this._windowGlass = null;
        this._effects = null;

        // Always enable lock-screen styler (the ONLY module allowed in unlock-dialog mode)
        try {
            this._lockStyler = new AeroLockScreenStyler(this._settings, this.path);
            this._lockStyler.enable();
        } catch (err) {
            logError(err, '[Aero7-Glass] Failed to initialize lock-screen styler');
            this._lockStyler?.destroy();
            this._lockStyler = null;
        }

        if (!this._isUnlockDialogMode()) {
            this._desktopActive = true;
            try {
                this._peekManager = new AeroPeekManager(this._settings);
                this._flip3d = new AeroFlip3D(this._settings);
                this._startMenu = new AeroStartMenu(
                    this._settings,
                    this.path,
                    (isOpen, monitorIndex) => this._taskbar?.setStartMenuOpenState(isOpen, monitorIndex)
                );
                this._altTabSwitcher = new AeroAltTabSwitcher(
                    this._settings,
                    this._peekManager,
                    this._startMenu,
                    this._flip3d
                );
                this._desktopMode = new AeroDesktopMode(this._settings, this._startMenu);
                this._desktopMode.enable();
                this._desktopIcons = new AeroDesktopIcons(this._settings);
                this._desktopIcons.enable();
                this._taskbar = new AeroTaskbar(
                    this._settings,
                    this.path,
                    this._startMenu,
                    this._peekManager,
                    this._flip3d
                );
                this._windowGlass = new AeroWindowGlassManager(this._settings);
                this._effects = new AeroEffectsManager(this._settings);

                this._taskbar.enable();
                this._flip3d.enable();
                this._altTabSwitcher.enable();
                this._windowGlass.enable();
                this._effects.enable();
            } catch (err) {
                logError(err, '[Aero7-Glass] Partial desktop manager initialization failed; rolling back');
                this._destroyDesktopManagers();
            }
        }

        this._settingsSignalId = this._settings.connect('changed', (_s, key) => {
            this._dispatchSettingChanged(key);
        });

        if (Main.sessionMode && typeof Main.sessionMode.connect === 'function') {
            this._sessionModeSignalId = Main.sessionMode.connect('updated', () => {
                this._onSessionModeUpdated();
            });
        }
    }

    disable() {
        if (Main.sessionMode && this._sessionModeSignalId) {
            try {
                Main.sessionMode.disconnect(this._sessionModeSignalId);
            } catch (err) {
                logError(err, '[Aero7-Glass] Failed to disconnect sessionMode signal during disable');
            }
            this._sessionModeSignalId = 0;
        }

        if (this._settings && this._settingsSignalId) {
            this._settings.disconnect(this._settingsSignalId);
            this._settingsSignalId = 0;
        }

        this._desktopActive = false;

        this._desktopIcons?.destroy();
        this._desktopIcons = null;

        this._desktopMode?.destroy();
        this._desktopMode = null;

        this._lockStyler?.destroy();
        this._lockStyler = null;

        this._effects?.destroy();
        this._effects = null;

        this._windowGlass?.destroy();
        this._windowGlass = null;

        this._altTabSwitcher?.destroy();
        this._altTabSwitcher = null;

        this._flip3d?.destroy();
        this._flip3d = null;

        this._taskbar?.destroy();
        this._taskbar = null;

        this._startMenu?.destroy();
        this._startMenu = null;

        this._peekManager?.destroy();
        this._peekManager = null;

        this._settings = null;
    }
}

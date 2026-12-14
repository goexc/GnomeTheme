// Aero7 Glass - Win7 Taskbar Jump Lists, Taskbar Context Menu & Tray Quick Menu
// Extracted from taskbar.js (Wave 12 Phase 2) onto shared glassFlyoutBase.js primitives.

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as AppFavorites from 'resource:///org/gnome/shell/ui/appFavorites.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {
    clampRectToMonitor,
    getMonitorAtPoint,
    getMonitorMetrics,
} from '../displayMetrics.js';
import { getThemeLang, t } from '../i18n.js';
import {
    connectMonitorsChangedAutoClose,
    connectStageEscapeDismiss,
    createFlyoutGlassBackdrop,
    createFlyoutOverlay,
    resolveFlyoutMonitor,
    updateFlyoutGlassBackdrop,
} from './glassFlyoutBase.js';

/**
 * Pin or unpin an app on the taskbar silently via GNOME's `favorite-apps` GSettings key,
 * matching Windows 7 behavior without triggering GNOME Shell's top-of-screen
 * "pinned to / unpinned from the dash" notification banner.
 */
export function setAppPinnedSilently(appId, pinned) {
    if (!appId || typeof appId !== 'string')
        return false;

    const favs = AppFavorites.getAppFavorites();
    const favKey = favs?.FAVORITE_APPS_KEY || 'favorite-apps';
    const settings = global.settings;

    if (settings && typeof settings.get_strv === 'function' && typeof settings.set_strv === 'function') {
        if (typeof settings.is_writable === 'function' && !settings.is_writable(favKey))
            return false;

        const currentIds = settings.get_strv(favKey) || [];
        if (pinned) {
            if (favs?.isFavorite?.(appId) || currentIds.includes(appId))
                return false;
            const app = Shell.AppSystem.get_default().lookup_app(appId);
            if (!app)
                return false;
            const pcm = favs?._parentalControlsManager;
            if (pcm && typeof pcm.shouldShowApp === 'function' && !pcm.shouldShowApp(app.app_info))
                return false;
            settings.set_strv(favKey, [...currentIds, appId]);
            return true;
        }

        const nextIds = currentIds.filter(id => id !== appId);
        if (nextIds.length === currentIds.length)
            return false;
        settings.set_strv(favKey, nextIds);
        return true;
    }

    // Fallback if global.settings is unavailable: prefer non-notifying internal helpers
    if (pinned) {
        if (typeof favs?._addFavorite === 'function')
            return Boolean(favs._addFavorite(appId, -1));
        favs?.addFavorite?.(appId);
        return true;
    }
    if (typeof favs?._removeFavorite === 'function')
        return Boolean(favs._removeFavorite(appId));
    favs?.removeFavorite?.(appId);
    return true;
}

export class AeroTaskbarMenuHost {
    constructor(settings, callbacks = {}) {
        this._settings = settings;
        this._onBeforeOpen = typeof callbacks.onBeforeOpen === 'function' ? callbacks.onBeforeOpen : null;
        this._getCombineMode = typeof callbacks.getCombineMode === 'function'
            ? callbacks.getCombineMode
            : () => 'always';
        this._onLaunchTaskManager = typeof callbacks.onLaunchTaskManager === 'function'
            ? callbacks.onLaunchTaskManager
            : () => {};
        this._onToggleShowDesktop = typeof callbacks.onToggleShowDesktop === 'function'
            ? callbacks.onToggleShowDesktop
            : () => {};

        this._destroyed = false;
        this._kind = null;
        this._lastLang = getThemeLang(settings);
        this._overlay = null;
        this._root = null;
        this._glassBackdrop = null;
        this._disconnectEscape = null;

        this._disconnectMonitorsChanged = connectMonitorsChangedAutoClose(() => {
            if (this._root)
                this.close();
        });
    }

    get isOpen() {
        return Boolean(this._root);
    }

    _t(key, vars = null) {
        return t(getThemeLang(this._settings), key, vars);
    }

    _createMenuShell(kind, monitor, bodyWidth) {
        this._kind = kind;
        this._lastLang = getThemeLang(this._settings);

        this._overlay = createFlyoutOverlay(monitor, this._settings, () => this.close());
        Main.uiGroup.add_child(this._overlay);
        this._disconnectEscape = connectStageEscapeDismiss(() => this.close());

        const root = new St.Widget({
            style_class: 'aero7-quick-popup-root',
            layout_manager: new Clutter.BinLayout(),
            reactive: true,
        });
        const glass = createFlyoutGlassBackdrop(this._settings, {
            opacityBoost: 0.10,
            maxOpacity: 0.80,
            brightness: 0.92,
            glossSplit: 0.30,
            rimStrength: 0.80,
            radius: 7.0,
        });
        this._glassBackdrop = glass;
        root.add_child(glass.actor);

        const body = new St.BoxLayout({
            style_class: 'aero7-jumplist-card',
            orientation: Clutter.Orientation.VERTICAL,
            width: bodyWidth,
        });

        return { root, glass, body };
    }

    _mountAndPosition(root, glass, monitor, rawX) {
        const barH = getMonitorMetrics(monitor, this._settings).taskbarHeight;
        this._root = root;
        Main.uiGroup.add_child(root);

        const [, natW] = root.get_preferred_width(-1);
        const [, natH] = root.get_preferred_height(-1);
        const w = Math.max(1, Math.round(natW));
        const h = Math.max(1, Math.round(natH));
        const clamped = clampRectToMonitor(
            rawX,
            monitor.y + monitor.height - barH - h - 6,
            w,
            h,
            monitor,
            { top: 0, right: 0, bottom: barH + 6, left: 0 },
            6
        );
        if (glass?.actor)
            glass.actor.set_size(clamped.width, clamped.height);
        root.set_position(clamped.x, clamped.y);
    }

    /**
     * Right-click Win7 Taskbar App Jump List (Open windows, Launch, Pin/Unpin, Close).
     */
    openJumpList(app, wins, anchor, targetMonitor = null) {
        if (this._destroyed || !app)
            return;
        this._onBeforeOpen?.();
        this.close();

        const monitor = resolveFlyoutMonitor(anchor, targetMonitor);
        if (!monitor)
            return;

        const { root, glass, body } = this._createMenuShell('jumplist', monitor, 248);

        const addRow = (text, onClick) => {
            const b = new St.Button({
                style_class: 'aero7-jumplist-item',
                x_expand: true,
                child: new St.Label({ text, x_align: Clutter.ActorAlign.START }),
            });
            b.connect('clicked', () => {
                this.close();
                onClick();
            });
            body.add_child(b);
        };

        if (wins.length > 0) {
            body.add_child(new St.Label({
                style_class: 'aero7-jumplist-header',
                text: this._t('taskbar.openWindows'),
            }));
            for (const w of wins.slice(0, 5)) {
                const label = (w.get_title() || app.get_name()).slice(0, 28);
                addRow(label, () => Main.activateWindow(w));
            }
            body.add_child(new St.Widget({ style_class: 'aero7-start-left-sep', x_expand: true }));
        }

        addRow(this._t('taskbar.openApp', { app: app.get_name() }), () => app.open_new_window(-1));

        const favs = AppFavorites.getAppFavorites();
        const appId = app.get_id();
        if (favs.isFavorite(appId))
            addRow(this._t('taskbar.unpin'), () => setAppPinnedSilently(appId, false));
        else
            addRow(this._t('taskbar.pin'), () => setAppPinnedSilently(appId, true));

        if (wins.length > 0) {
            addRow(wins.length > 1 ? this._t('taskbar.closeAll') : this._t('taskbar.closeWindow'), () => {
                for (const w of wins)
                    w.delete(global.get_current_time());
            });
        }

        root.add_child(body);

        let anchorX = monitor.x + 8;
        if (anchor && anchor.get_stage?.()) {
            const [ax] = anchor.get_transformed_position();
            if (Number.isFinite(ax))
                anchorX = Math.round(ax);
        }
        this._mountAndPosition(root, glass, monitor, anchorX);
    }

    /**
     * Right-click Aero7 Glass Taskbar Context Menu (Start Task Manager / Combine Mode / Show Desktop / Prefs).
     */
    openTaskbarContextMenu(clickX, targetMonitor = null) {
        if (this._destroyed)
            return;
        if (this._root && this._kind === 'taskbar-menu') {
            this.close();
            return;
        }
        this._onBeforeOpen?.();
        this.close();

        const monitor = targetMonitor || getMonitorAtPoint(clickX, 0) || resolveFlyoutMonitor();
        if (!monitor)
            return;

        const { root, glass, body } = this._createMenuShell('taskbar-menu', monitor, 260);

        const addRow = (text, onClick, isActive = false) => {
            const b = new St.Button({
                style_class: isActive ? 'aero7-jumplist-item aero7-jumplist-item-active' : 'aero7-jumplist-item',
                x_expand: true,
                child: new St.Label({ text, x_align: Clutter.ActorAlign.START }),
            });
            b.connect('clicked', () => {
                this.close();
                onClick();
            });
            body.add_child(b);
        };

        const curCombine = this._getCombineMode();
        addRow(this._t('taskbar.startTaskMgr'), () => this._onLaunchTaskManager());
        body.add_child(new St.Widget({ style_class: 'aero7-start-left-sep', x_expand: true }));
        body.add_child(new St.Label({
            style_class: 'aero7-jumplist-header',
            text: this._t('taskbar.combineHeader'),
        }));
        const combineChoices = [
            ['always', 'taskbar.combineAlways'],
            ['when-full', 'taskbar.combineWhenFull'],
            ['never', 'taskbar.combineNever'],
        ];
        for (const [val, labelKey] of combineChoices) {
            const active = curCombine === val;
            addRow(
                `${active ? '● ' : '   '}${this._t(labelKey)}`,
                () => {
                    if (this._settings.get_string('taskbar-combine-mode') !== val)
                        this._settings.set_string('taskbar-combine-mode', val);
                },
                active
            );
        }
        body.add_child(new St.Widget({ style_class: 'aero7-start-left-sep', x_expand: true }));
        addRow(this._t('taskbar.showDesktop'), () => this._onToggleShowDesktop());
        addRow(this._t('taskbar.aeroPrefs'), () => {
            try {
                Gio.Subprocess.new(['gnome-extensions', 'prefs', 'aero7-glass@aero7-theme'], Gio.SubprocessFlags.NONE);
            } catch (_e) { /* ignore */ }
        });

        root.add_child(body);
        this._mountAndPosition(root, glass, monitor, Math.round(clickX));
    }

    /**
     * Right-click glass context menu for system tray buttons (IME, Action Center, Battery, Network, Volume).
     */
    openTrayQuickMenu(kind, anchor, items, targetMonitor = null) {
        if (this._destroyed)
            return;
        if (this._root && this._kind === kind) {
            this.close();
            return;
        }
        this._onBeforeOpen?.();
        this.close();

        const monitor = resolveFlyoutMonitor(anchor, targetMonitor);
        if (!monitor)
            return;

        const { root, glass, body } = this._createMenuShell(kind, monitor, 242);

        for (const item of items) {
            if (item.sep) {
                body.add_child(new St.Widget({ style_class: 'aero7-start-left-sep', x_expand: true }));
                continue;
            }
            const btn = new St.Button({
                style_class: 'aero7-jumplist-item',
                x_expand: true,
                child: new St.Label({ text: item.label, x_align: Clutter.ActorAlign.START }),
            });
            btn.connect('clicked', () => {
                this.close();
                item.onClick();
            });
            body.add_child(btn);
        }

        root.add_child(body);
        const [, natW] = root.get_preferred_width(-1);
        let anchorX = monitor.x + monitor.width - natW - 8;
        if (anchor && anchor.get_stage?.()) {
            const [ax] = anchor.get_transformed_position();
            const [aw] = anchor.get_transformed_size();
            if (Number.isFinite(ax) && Number.isFinite(aw))
                anchorX = Math.round(ax + aw / 2 - natW / 2);
        }
        this._mountAndPosition(root, glass, monitor, anchorX);
    }

    updateSettings() {
        const curLang = getThemeLang(this._settings);
        const langChanged = curLang !== this._lastLang;
        this._lastLang = curLang;

        if (!this._root)
            return;
        if (langChanged) {
            this.close();
            return;
        }
        updateFlyoutGlassBackdrop(this._glassBackdrop, this._settings, {
            opacityBoost: 0.10,
            maxOpacity: 0.80,
        });
    }

    close() {
        this._kind = null;
        this._glassBackdrop = null;
        if (this._disconnectEscape) {
            this._disconnectEscape();
            this._disconnectEscape = null;
        }
        if (this._root) {
            this._root.destroy();
            this._root = null;
        }
        if (this._overlay) {
            this._overlay.destroy();
            this._overlay = null;
        }
    }

    destroy() {
        this._destroyed = true;
        if (this._disconnectMonitorsChanged) {
            this._disconnectMonitorsChanged();
            this._disconnectMonitorsChanged = null;
        }
        this.close();
    }
}

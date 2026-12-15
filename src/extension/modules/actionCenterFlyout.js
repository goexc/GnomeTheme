// Aero7 Glass - Windows 7 Action Center & Notification History Flyout
// Integrates GNOME Main.messageTray live notifications, Do Not Disturb toggle,
// Quick Action tiles (including direct Personalize / Window Color launch into
// aero7-control-panel window-color), and Control Panel / Aero Prefs shortcuts.

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as MessageTray from 'resource:///org/gnome/shell/ui/messageTray.js';

import { getMonitorMetrics } from './displayMetrics.js';
import { getThemeLang, t } from './i18n.js';
import {
    connectMonitorsChangedAutoClose,
    connectStageEscapeDismiss,
    createFlyoutGlassBackdrop,
    createFlyoutOverlay,
    positionFlyoutPopup,
    resolveFlyoutMonitor,
    updateFlyoutGlassBackdrop,
} from './shared/glassFlyoutBase.js';
import { launchAeroApp } from './shared/processUtils.js';

/**
 * Launch Aero7 Control Panel directly to an optional sub-page (with graceful fallbacks).
 */
export function launchControlPanel(page = null) {
    try {
        const extraArgs = page ? [String(page)] : [];
        if (launchAeroApp('aero7-control-panel', null, null, extraArgs))
            return;
        const app = Shell.AppSystem.get_default()?.lookup_app('org.aero7.ControlPanel.desktop');
        if (app) {
            app.activate();
            return;
        }
        const gnomePanelMap = {
            network: 'network',
            sound: 'sound',
            power: 'power',
            display: 'display',
            mouse: 'mouse',
            users: 'users',
            region: 'region',
            personalization: 'background',
            'window-color': 'background',
            default_programs: 'default-apps',
            system: 'system',
        };
        const gnomeArgv = page && gnomePanelMap[page]
            ? ['gnome-control-center', gnomePanelMap[page]]
            : ['gnome-control-center'];
        Gio.Subprocess.new(gnomeArgv, Gio.SubprocessFlags.NONE);
    } catch (e) {
        logError(e, '[Aero7-Glass] Could not launch Control Panel');
    }
}

/**
 * Windows 7 Action Center & Notification History Flyout + Quick Action Tiles.
 */
export class AeroActionCenterFlyout {
    constructor(settings, callbacks = {}) {
        this._settings = settings;
        this._onBeforeOpen = callbacks.onBeforeOpen || null;
        this._onStateChanged = callbacks.onStateChanged || null;
        this._balloonManager = callbacks.balloonManager || null;
        this._seenNotifications = new WeakSet();

        this._isOpen = false;
        this._destroyed = false;
        this._anchorActor = null;
        this._activeMonitor = null;
        this._lastLang = null;

        this._overlay = null;
        this._root = null;
        this._glassBackdrop = null;
        this._disconnectEscape = null;

        // Live UI references (valid while open)
        this._countBadgeLabel = null;
        this._dndBtn = null;
        this._clearAllBtn = null;
        this._notifListBox = null;
        this._notifScroll = null;

        // Background monitors (active for extension lifetime until destroy())
        this._traySignals = [];
        this._sourceSignals = new Map();
        this._refreshTimerId = 0;
        this._notifSettings = null;
        this._notifSettingsSigId = 0;

        this._disconnectMonitorsChanged = connectMonitorsChangedAutoClose(() => {
            if (this._isOpen)
                this.close();
        });

        this._initNotificationMonitoring();
    }

    get isOpen() {
        return this._isOpen;
    }

    setBalloonManager(mgr) {
        this._balloonManager = mgr || null;
    }

    _t(key, vars = null) {
        return t(getThemeLang(this._settings), key, vars);
    }

    // === BACKGROUND NOTIFICATION & DND MONITORING ===

    _initNotificationMonitoring() {
        try {
            const schemaSource = Gio.SettingsSchemaSource.get_default();
            if (schemaSource && schemaSource.lookup('org.gnome.desktop.notifications', true)) {
                this._notifSettings = new Gio.Settings({ schema_id: 'org.gnome.desktop.notifications' });
                this._notifSettingsSigId = this._notifSettings.connect('changed::show-banners', () => {
                    this._scheduleNotifyUpdate();
                });
            }
        } catch (_e) {
            this._notifSettings = null;
        }

        const tray = Main.messageTray;
        if (tray) {
            const attachTraySig = (sig, handler) => {
                try {
                    const id = tray.connect(sig, handler);
                    this._traySignals.push([tray, id]);
                } catch (_e) {
                    // Signal may differ across GNOME 47-49 minor revisions
                }
            };
            attachTraySig('source-added', (_tray, source) => {
                this._trackSource(source);
                const notifs = Array.isArray(source?.notifications) ? source.notifications : [];
                if (notifs.length > 0) {
                    const latest = notifs[notifs.length - 1];
                    for (let i = 0; i < notifs.length - 1; i++) {
                        if (notifs[i] && typeof notifs[i] === 'object')
                            this._seenNotifications.add(notifs[i]);
                    }
                    this._handleIncomingNotification(source, latest);
                }
                this._scheduleNotifyUpdate();
            });
            attachTraySig('source-removed', (_tray, source) => {
                this._untrackSource(source);
                this._scheduleNotifyUpdate();
            });
            attachTraySig('queue-changed', () => this._scheduleNotifyUpdate());

            const existing = this._getTraySources();
            for (const source of existing) {
                const existingNotifs = Array.isArray(source?.notifications) ? source.notifications : [];
                for (const n of existingNotifs) {
                    if (n && typeof n === 'object')
                        this._seenNotifications.add(n);
                }
                this._trackSource(source);
            }
        }

        this._emitStateSummary();
    }

    _getTraySources() {
        const tray = Main.messageTray;
        if (!tray)
            return [];
        try {
            if (typeof tray.getSources === 'function')
                return tray.getSources() || [];
            if (tray._sources)
                return [...tray._sources];
        } catch (_e) {
            // Ignore
        }
        return [];
    }

    _trackSource(source) {
        if (!source || this._sourceSignals.has(source))
            return;
        const ids = [];
        const sub = (sig, fn) => {
            try {
                ids.push(source.connect(sig, fn));
            } catch (_e) {
                // Ignore unsupported signal
            }
        };
        sub('notification-added', (_src, notif) => {
            const addedNotif = notif ||
                (Array.isArray(source.notifications) && source.notifications.length > 0
                    ? source.notifications[source.notifications.length - 1]
                    : null);
            this._handleIncomingNotification(source, addedNotif);
            this._scheduleNotifyUpdate();
        });
        sub('notification-removed', () => this._scheduleNotifyUpdate());
        sub('notify::count', () => this._scheduleNotifyUpdate());
        sub('destroy', () => {
            this._untrackSource(source);
            this._scheduleNotifyUpdate();
        });
        this._sourceSignals.set(source, ids);
    }

    _handleIncomingNotification(source, notif) {
        if (this._destroyed || !notif)
            return;
        if (typeof notif === 'object') {
            if (this._seenNotifications.has(notif))
                return;
            this._seenNotifications.add(notif);
        }
        if (!this._balloonManager || this._isOpen || this.isDoNotDisturb())
            return;

        const title = String(notif.title || source?.title || '').trim();
        const body = String(notif.body || notif.bannerBodyText || '').replace(/\s+/g, ' ').trim();
        if (!title && !body)
            return;

        let gicon = null;
        try {
            gicon = notif.gicon || source?.icon || source?.app?.get_icon?.() || null;
        } catch (_e) {
            gicon = null;
        }
        const iconName = notif.iconName || source?.iconName || 'dialog-information-symbolic';

        try {
            this._balloonManager.showBalloon({
                title,
                body,
                iconName,
                gicon,
                onClick: () => this._activateNotification({ source, notif }),
            });
        } catch (e) {
            logError(e, '[Aero7-Glass] Failed forwarding notification to balloon tip');
        }
    }

    _untrackSource(source) {
        const ids = this._sourceSignals.get(source);
        if (!ids)
            return;
        for (const id of ids) {
            try { source.disconnect(id); } catch (_e) { /* ignore */ }
        }
        this._sourceSignals.delete(source);
    }

    _scheduleNotifyUpdate() {
        if (this._destroyed || this._refreshTimerId)
            return;
        this._refreshTimerId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 80, () => {
            this._refreshTimerId = 0;
            if (this._destroyed)
                return GLib.SOURCE_REMOVE;
            // Catch any newly attached sources
            for (const source of this._getTraySources())
                this._trackSource(source);
            this._emitStateSummary();
            if (this._isOpen)
                this._renderNotifications();
            return GLib.SOURCE_REMOVE;
        });
    }

    isDoNotDisturb() {
        if (!this._notifSettings)
            return false;
        try {
            return !this._notifSettings.get_boolean('show-banners');
        } catch (_e) {
            return false;
        }
    }

    toggleDoNotDisturb() {
        if (!this._notifSettings)
            return;
        try {
            const curDnd = this.isDoNotDisturb();
            this._notifSettings.set_boolean('show-banners', curDnd);
        } catch (_e) {
            // Ignore
        }
        this._emitStateSummary();
        if (this._isOpen)
            this._renderNotifications();
    }

    _collectNotifications() {
        const items = [];
        const sources = this._getTraySources();
        for (const source of sources) {
            if (!source)
                continue;
            const notifs = Array.isArray(source.notifications) ? source.notifications : [];
            for (const notif of notifs) {
                if (!notif)
                    continue;
                let tsMs = 0;
                try {
                    if (notif.datetime && typeof notif.datetime.to_unix === 'function')
                        tsMs = notif.datetime.to_unix() * 1000;
                    else if (notif.time instanceof Date)
                        tsMs = notif.time.getTime();
                    else if (typeof notif.time === 'number')
                        tsMs = notif.time > 1e12 ? notif.time : notif.time * 1000;
                } catch (_e) {
                    tsMs = 0;
                }

                let gicon = null;
                try {
                    gicon = notif.gicon || source.icon || source.app?.get_icon?.() || null;
                } catch (_e) {
                    gicon = null;
                }
                const iconName = notif.iconName || source.iconName || 'preferences-system-notifications-symbolic';

                items.push({
                    source,
                    notif,
                    sourceTitle: String(source.title || ''),
                    title: String(notif.title || source.title || ''),
                    body: String(notif.body || notif.bannerBodyText || '').replace(/\s+/g, ' ').trim(),
                    tsMs,
                    gicon,
                    iconName,
                });
            }
        }
        items.sort((a, b) => b.tsMs - a.tsMs);
        return items;
    }

    getStateSummary() {
        return {
            count: this._collectNotifications().length,
            dnd: this.isDoNotDisturb(),
        };
    }

    _emitStateSummary() {
        if (this._destroyed)
            return;
        this._onStateChanged?.(this.getStateSummary());
    }

    _formatRelativeTime(tsMs) {
        if (!tsMs)
            return '';
        const diffSec = Math.max(0, Math.floor((Date.now() - tsMs) / 1000));
        if (diffSec < 60)
            return this._t('ac.justNow');
        const mins = Math.floor(diffSec / 60);
        if (mins < 60)
            return this._t('ac.minsAgo', { n: mins });
        const hours = Math.floor(mins / 60);
        if (hours < 24)
            return this._t('ac.hoursAgo', { n: hours });
        try {
            const dt = GLib.DateTime.new_from_unix_local(Math.floor(tsMs / 1000));
            return dt ? dt.format('%m/%d %H:%M') : '';
        } catch (_e) {
            return '';
        }
    }

    _activateNotification(item) {
        this.close();
        try {
            if (typeof item.notif?.activate === 'function') {
                item.notif.activate();
                return;
            }
        } catch (_e) {
            // Fall through to source open
        }
        try {
            if (typeof item.source?.open === 'function') {
                item.source.open();
                return;
            }
            item.source?.app?.activate?.();
        } catch (_e) {
            // Ignore
        }
    }

    _dismissNotification(notif) {
        const reason = MessageTray.NotificationDestroyedReason?.DISMISSED ?? 2;
        try {
            if (typeof notif?.destroy === 'function')
                notif.destroy(reason);
        } catch (_e) {
            try { notif?.destroy?.(); } catch (_e2) { /* ignore */ }
        }
        this._scheduleNotifyUpdate();
    }

    _clearAllNotifications() {
        const reason = MessageTray.NotificationDestroyedReason?.DISMISSED ?? 2;
        const snapshot = this._collectNotifications();
        for (const item of snapshot) {
            try {
                if (typeof item.notif?.destroy === 'function')
                    item.notif.destroy(reason);
            } catch (_e) {
                try { item.notif?.destroy?.(); } catch (_e2) { /* ignore */ }
            }
        }
        this._scheduleNotifyUpdate();
    }

    _createQuickActionTile(iconName, labelText, onClick, { primary = false } = {}) {
        const inner = new St.BoxLayout({
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
            y_align: Clutter.ActorAlign.CENTER,
            style: 'spacing: 6px;',
        });
        inner.add_child(new St.Icon({
            icon_name: iconName,
            icon_size: 15,
            style_class: 'aero7-hidden-tile-icon',
            y_align: Clutter.ActorAlign.CENTER,
        }));
        const lbl = new St.Label({
            text: labelText,
            x_expand: true,
            x_align: Clutter.ActorAlign.START,
            y_align: Clutter.ActorAlign.CENTER,
        });
        lbl.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        inner.add_child(lbl);

        const btn = new St.Button({
            style_class: primary ? 'aero7-ac-toggle-btn active' : 'aero7-ac-toggle-btn',
            child: inner,
            x_expand: true,
            can_focus: true,
            accessible_name: labelText,
        });
        btn.connect('clicked', () => {
            this.close();
            onClick();
        });
        return btn;
    }

    // === FLYOUT LIFECYCLE & UI ===

    toggle(anchorActor = null) {
        if (this._isOpen) {
            this.close();
            return;
        }
        this.open(anchorActor);
    }

    open(anchorActor = null) {
        if (this._destroyed)
            return;
        const monitor = resolveFlyoutMonitor(anchorActor);
        if (!monitor)
            return;

        if (this._onBeforeOpen)
            this._onBeforeOpen();
        this.close();
        this._balloonManager?.dismiss?.(true);

        this._isOpen = true;
        this._anchorActor = anchorActor;
        this._activeMonitor = monitor;
        this._lastLang = getThemeLang(this._settings);

        this._overlay = createFlyoutOverlay(monitor, this._settings, () => this.close());
        Main.uiGroup.add_child(this._overlay);

        this._root = new St.Widget({
            style_class: 'aero7-quick-popup-root aero7-ac-popup-root',
            layout_manager: new Clutter.BinLayout(),
            reactive: true,
        });

        this._glassBackdrop = createFlyoutGlassBackdrop(this._settings, {
            opacityBoost: 0.08,
            maxOpacity: 0.78,
            brightness: 0.94,
            glossSplit: 0.28,
            rimStrength: 0.86,
            radius: 7.0,
        });
        this._root.add_child(this._glassBackdrop.actor);

        const frame = new St.BoxLayout({
            style_class: 'aero7-ac-flyout-frame',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
        });

        const body = new St.BoxLayout({
            style_class: 'aero7-ac-flyout-body',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
        });

        // === TOP HEADER BAR (Action Center + DND + Clear All) ===
        const header = new St.BoxLayout({
            style_class: 'aero7-ac-header',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });

        const titleWrap = new St.BoxLayout({
            style_class: 'aero7-ac-title-wrap',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
            y_align: Clutter.ActorAlign.CENTER,
        });
        titleWrap.add_child(new St.Icon({
            icon_name: 'emblem-important-symbolic',
            icon_size: 16,
            style_class: 'aero7-ac-header-icon',
            y_align: Clutter.ActorAlign.CENTER,
        }));
        titleWrap.add_child(new St.Label({
            style_class: 'aero7-ac-header-title',
            text: this._t('ac.title'),
            y_align: Clutter.ActorAlign.CENTER,
        }));
        this._countBadgeLabel = new St.Label({
            style_class: 'aero7-ac-count-badge',
            text: '0',
            y_align: Clutter.ActorAlign.CENTER,
            visible: false,
        });
        titleWrap.add_child(this._countBadgeLabel);
        header.add_child(titleWrap);

        const headerTools = new St.BoxLayout({
            style_class: 'aero7-ac-header-tools',
            orientation: Clutter.Orientation.HORIZONTAL,
            y_align: Clutter.ActorAlign.CENTER,
        });

        this._dndBtn = new St.Button({
            style_class: 'aero7-ac-pill-btn',
            can_focus: true,
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._dndBtn.connect('clicked', () => this.toggleDoNotDisturb());
        headerTools.add_child(this._dndBtn);

        this._clearAllBtn = new St.Button({
            style_class: 'aero7-ac-pill-btn',
            label: this._t('ac.clearAll'),
            can_focus: true,
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._clearAllBtn.connect('clicked', () => this._clearAllNotifications());
        headerTools.add_child(this._clearAllBtn);

        header.add_child(headerTools);
        body.add_child(header);

        // === UPPER SECTION: LIVE NOTIFICATIONS LIST ===
        this._notifScroll = new St.ScrollView({
            style_class: 'aero7-ac-notif-scroll',
            x_expand: true,
            y_expand: false,
            overlay_scrollbars: true,
            hscrollbar_policy: St.PolicyType.NEVER,
            vscrollbar_policy: St.PolicyType.AUTOMATIC,
        });
        this._notifListBox = new St.BoxLayout({
            style_class: 'aero7-ac-notif-list',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
        });
        this._notifScroll.set_child(this._notifListBox);
        body.add_child(this._notifScroll);

        // === LOWER SECTION: QUICK ACTION TILES (M11 Settings Consolidation) ===
        const quickBox = new St.BoxLayout({
            style_class: 'aero7-ac-glass-controls',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
        });

        quickBox.add_child(new St.Label({
            style_class: 'aero7-ac-section-title',
            text: this._t('tray.quickSection'),
            x_align: Clutter.ActorAlign.START,
        }));

        // Direct Personalize / Window Color shortcut into Aero7 Control Panel (`window-color`)
        quickBox.add_child(this._createQuickActionTile(
            'preferences-desktop-appearance-symbolic',
            `${this._t('desktop.personalize')} · ${this._t('taskbar.glassColorization')}`,
            () => launchControlPanel('window-color'),
            { primary: true }
        ));

        const quickRows = [
            [
                {
                    icon: 'video-display-symbolic',
                    label: this._t('tray.toolDisplay'),
                    action: () => launchControlPanel('display'),
                },
                {
                    icon: 'network-wired-symbolic',
                    label: this._t('net.networkSettings'),
                    action: () => launchControlPanel('network'),
                },
            ],
            [
                {
                    icon: 'battery-good-symbolic',
                    label: this._t('bat.moreOptions'),
                    action: () => launchControlPanel('power'),
                },
                {
                    icon: 'utilities-system-monitor-symbolic',
                    label: this._t('tray.toolTaskMgr'),
                    action: () => launchAeroApp('aero7-taskmgr', 'org.aero7.TaskManager.desktop', 'gnome-system-monitor'),
                },
            ],
        ];

        for (const pair of quickRows) {
            const row = new St.BoxLayout({
                style_class: 'aero7-ac-swatch-row',
                orientation: Clutter.Orientation.HORIZONTAL,
                x_expand: true,
            });
            for (const item of pair)
                row.add_child(this._createQuickActionTile(item.icon, item.label, item.action));
            quickBox.add_child(row);
        }

        body.add_child(quickBox);

        // === BOTTOM WIN7 FOOTER (Control Panel + Aero Prefs) ===
        const footer = new St.BoxLayout({
            style_class: 'aero7-flyout-footer',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });

        const cpLink = new St.Button({
            style_class: 'aero7-flyout-link-btn',
            label: this._t('ac.openControlPanel'),
            x_expand: true,
            x_align: Clutter.ActorAlign.START,
            y_align: Clutter.ActorAlign.CENTER,
        });
        cpLink.connect('clicked', () => {
            this.close();
            launchControlPanel(null);
        });
        footer.add_child(cpLink);

        const prefsBtn = new St.Button({
            style_class: 'aero7-flyout-icon-tool-btn',
            label: this._t('taskbar.aeroPrefs'),
            y_align: Clutter.ActorAlign.CENTER,
        });
        prefsBtn.connect('clicked', () => {
            this.close();
            try {
                Gio.Subprocess.new(['gnome-extensions', 'prefs', 'aero7-glass@aero7-theme'], Gio.SubprocessFlags.NONE);
            } catch (_e) {
                // Ignore
            }
        });
        footer.add_child(prefsBtn);

        body.add_child(footer);
        frame.add_child(body);
        this._root.add_child(frame);
        Main.uiGroup.add_child(this._root);

        this._disconnectEscape = connectStageEscapeDismiss(() => this.close());

        this._renderNotifications();
        this._layoutPopup();
    }

    _renderNotifications() {
        if (!this._isOpen || !this._notifListBox || this._destroyed)
            return;

        const items = this._collectNotifications();
        const dnd = this.isDoNotDisturb();

        if (this._countBadgeLabel) {
            this._countBadgeLabel.text = String(items.length);
            this._countBadgeLabel.visible = items.length > 0;
        }

        if (this._dndBtn) {
            this._dndBtn.label = this._t(dnd ? 'ac.dndOn' : 'ac.dndOff');
            if (dnd)
                this._dndBtn.add_style_class_name('active');
            else
                this._dndBtn.remove_style_class_name('active');
        }

        if (this._clearAllBtn)
            this._clearAllBtn.visible = items.length > 0;

        this._notifListBox.destroy_all_children();

        if (dnd) {
            const dndBanner = new St.Label({
                style_class: 'aero7-ac-dnd-banner',
                text: this._t('ac.dndHint'),
                x_expand: true,
            });
            dndBanner.clutter_text.line_wrap = true;
            this._notifListBox.add_child(dndBanner);
        }

        if (items.length === 0) {
            const emptyBox = new St.BoxLayout({
                style_class: 'aero7-ac-empty-box',
                orientation: Clutter.Orientation.HORIZONTAL,
                x_expand: true,
                x_align: Clutter.ActorAlign.CENTER,
                y_align: Clutter.ActorAlign.CENTER,
            });
            emptyBox.add_child(new St.Icon({
                icon_name: 'emblem-ok-symbolic',
                icon_size: 18,
                style_class: 'aero7-ac-empty-icon',
                y_align: Clutter.ActorAlign.CENTER,
            }));
            emptyBox.add_child(new St.Label({
                style_class: 'aero7-ac-empty-label',
                text: this._t('ac.noNotifications'),
                y_align: Clutter.ActorAlign.CENTER,
            }));
            this._notifListBox.add_child(emptyBox);
            this._layoutPopup();
            return;
        }

        for (const item of items) {
            const cardRow = new St.BoxLayout({
                style_class: 'aero7-ac-notif-card',
                orientation: Clutter.Orientation.HORIZONTAL,
                x_expand: true,
            });

            const mainBtn = new St.Button({
                style_class: 'aero7-ac-notif-main-btn',
                x_expand: true,
                can_focus: true,
            });

            const inner = new St.BoxLayout({
                style_class: 'aero7-ac-notif-inner',
                orientation: Clutter.Orientation.HORIZONTAL,
                x_expand: true,
            });

            const icon = new St.Icon({
                style_class: 'aero7-ac-notif-icon',
                icon_size: 22,
                y_align: Clutter.ActorAlign.START,
            });
            if (item.gicon)
                icon.gicon = item.gicon;
            else
                icon.icon_name = item.iconName;
            inner.add_child(icon);

            const textCol = new St.BoxLayout({
                style_class: 'aero7-ac-notif-text',
                orientation: Clutter.Orientation.VERTICAL,
                x_expand: true,
            });

            const metaRow = new St.BoxLayout({
                style_class: 'aero7-ac-notif-meta',
                orientation: Clutter.Orientation.HORIZONTAL,
                x_expand: true,
            });
            const titleLabel = new St.Label({
                style_class: 'aero7-ac-notif-title',
                text: item.title || item.sourceTitle,
                x_expand: true,
                x_align: Clutter.ActorAlign.START,
            });
            titleLabel.clutter_text.ellipsize = Pango.EllipsizeMode.END;
            metaRow.add_child(titleLabel);

            const relTime = this._formatRelativeTime(item.tsMs);
            if (relTime) {
                metaRow.add_child(new St.Label({
                    style_class: 'aero7-ac-notif-time',
                    text: relTime,
                    y_align: Clutter.ActorAlign.CENTER,
                }));
            }
            textCol.add_child(metaRow);

            if (item.body) {
                const bodyLabel = new St.Label({
                    style_class: 'aero7-ac-notif-body',
                    text: item.body,
                    x_expand: true,
                    x_align: Clutter.ActorAlign.START,
                });
                bodyLabel.clutter_text.ellipsize = Pango.EllipsizeMode.END;
                textCol.add_child(bodyLabel);
            } else if (item.sourceTitle && item.sourceTitle !== item.title) {
                const srcLabel = new St.Label({
                    style_class: 'aero7-ac-notif-body',
                    text: item.sourceTitle,
                    x_expand: true,
                    x_align: Clutter.ActorAlign.START,
                });
                srcLabel.clutter_text.ellipsize = Pango.EllipsizeMode.END;
                textCol.add_child(srcLabel);
            }

            inner.add_child(textCol);
            mainBtn.set_child(inner);
            mainBtn.connect('clicked', () => this._activateNotification(item));
            cardRow.add_child(mainBtn);

            const dismissBtn = new St.Button({
                style_class: 'aero7-ac-notif-dismiss',
                label: '×',
                accessible_name: this._t('ac.dismiss'),
                y_align: Clutter.ActorAlign.START,
                can_focus: true,
            });
            dismissBtn.connect('clicked', () => this._dismissNotification(item.notif));
            cardRow.add_child(dismissBtn);

            this._notifListBox.add_child(cardRow);
        }

        this._layoutPopup();
    }

    _layoutPopup() {
        if (!this._isOpen || !this._root)
            return;
        const monitor = resolveFlyoutMonitor(this._anchorActor, this._activeMonitor);
        if (!monitor)
            return;

        const metrics = getMonitorMetrics(monitor, this._settings);
        const barH = metrics.taskbarHeight;
        const baseW = metrics.flyouts?.actionCenterWidth || metrics.toStage(Math.round(310 * metrics.density));
        const baseH = metrics.flyouts?.actionCenterHeight || metrics.toStage(Math.round(450 * metrics.density));
        const minW = metrics.toStage(Math.round(280 * metrics.density));
        const minH = metrics.toStage(Math.round(256 * metrics.density));

        const popW = Math.min(baseW, Math.max(minW, monitor.width - 24));
        const maxPopH = Math.min(baseH, Math.max(minH, monitor.height - barH - 28));

        this._root.width = popW;
        const [, natH] = this._root.get_preferred_height(popW);
        const popH = Math.max(minH, Math.min(maxPopH, Math.ceil(natH)));

        positionFlyoutPopup(this._root, this._glassBackdrop, {
            monitor,
            settings: this._settings,
            anchorActor: this._anchorActor,
            width: popW,
            height: popH,
            centerOnAnchor: true,
            edgeMargin: 8,
            bottomGap: 6,
            rightFallbackPad: 8,
        });
    }

    updateSettings() {
        if (!this._isOpen || this._destroyed)
            return;

        updateFlyoutGlassBackdrop(this._glassBackdrop, this._settings, {
            opacityBoost: 0.08,
            maxOpacity: 0.78,
        });

        const curLang = getThemeLang(this._settings);
        if (this._lastLang && curLang !== this._lastLang) {
            const anchor = this._anchorActor;
            this.open(anchor);
            return;
        }
        this._lastLang = curLang;
        this._layoutPopup();
    }

    close() {
        this._isOpen = false;
        if (this._disconnectEscape) {
            this._disconnectEscape();
            this._disconnectEscape = null;
        }

        this._countBadgeLabel = null;
        this._dndBtn = null;
        this._clearAllBtn = null;
        this._notifListBox = null;
        this._notifScroll = null;
        this._glassBackdrop = null;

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
        this.close();

        if (this._refreshTimerId) {
            GLib.Source.remove(this._refreshTimerId);
            this._refreshTimerId = 0;
        }

        for (const [obj, id] of this._traySignals) {
            try { obj.disconnect(id); } catch (_e) { /* ignore */ }
        }
        this._traySignals = [];

        for (const source of [...this._sourceSignals.keys()])
            this._untrackSource(source);
        this._sourceSignals.clear();

        if (this._notifSettings && this._notifSettingsSigId) {
            try { this._notifSettings.disconnect(this._notifSettingsSigId); } catch (_e) { /* ignore */ }
            this._notifSettingsSigId = 0;
        }
        if (this._disconnectMonitorsChanged) {
            this._disconnectMonitorsChanged();
            this._disconnectMonitorsChanged = null;
        }
        this._notifSettings = null;
        this._activeMonitor = null;
        this._anchorActor = null;
        this._onBeforeOpen = null;
        this._onStateChanged = null;
        this._balloonManager = null;
    }
}

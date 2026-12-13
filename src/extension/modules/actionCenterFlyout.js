// Aero7 Glass - Windows 7 Action Center, Notification History & Glass Quick Controls Flyout
// Integrates GNOME Main.messageTray live notifications, Do Not Disturb toggle,
// 6 Aero Glass color presets, real-time opacity/blur quick controls, and Control Panel link.

import Cairo from 'gi://cairo';
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as MessageTray from 'resource:///org/gnome/shell/ui/messageTray.js';

import { getMonitorMetrics } from './displayMetrics.js';
import { createGlassBackdrop } from './glassShader.js';
import { getThemeLang, t } from './i18n.js';

const COLOR_PRESETS = [
    { key: 'color.sky', hex: '#246BB2' },
    { key: 'color.frost', hex: '#6A94B8' },
    { key: 'color.twilight', hex: '#3D357A' },
    { key: 'color.leaf', hex: '#2D6E3A' },
    { key: 'color.ruby', hex: '#8A2828' },
    { key: 'color.graphite', hex: '#2F3944' },
];

/**
 * Launch Aero7 Control Panel directly to an optional sub-page (with graceful fallbacks).
 */
export function launchControlPanel(page = null) {
    try {
        const localBin = GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin', 'aero7-control-panel']);
        if (GLib.file_test(localBin, GLib.FileTest.IS_EXECUTABLE)) {
            const argv = page ? [localBin, page] : [localBin];
            GLib.spawn_async(null, argv, null, GLib.SpawnFlags.DEFAULT, null);
            return;
        }
        const pathBin = GLib.find_program_in_path('aero7-control-panel');
        if (pathBin) {
            const argv = page ? [pathBin, page] : [pathBin];
            GLib.spawn_async(null, argv, null, GLib.SpawnFlags.DEFAULT, null);
            return;
        }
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
            default_programs: 'default-apps',
            system: 'system',
        };
        const gnomeTarget = page && gnomePanelMap[page]
            ? `gnome-control-center ${gnomePanelMap[page]}`
            : 'gnome-control-center';
        GLib.spawn_command_line_async(gnomeTarget);
    } catch (e) {
        logError(e, '[Aero7-Glass] Could not launch Control Panel');
    }
}

/**
 * Compact Cairo-rendered Aero7 horizontal meter bar (supports direct click-to-set).
 */
function createGlassMeterBar({ fraction, onSelectFraction }) {
    let curFraction = Math.max(0, Math.min(1, Number(fraction) || 0));
    let alive = true;

    const area = new St.DrawingArea({
        style_class: 'aero7-ac-meter-canvas',
        x_expand: true,
        height: 18,
        reactive: true,
        y_align: Clutter.ActorAlign.CENTER,
    });

    area.connect('destroy', () => {
        alive = false;
    });

    area.connect('repaint', (a) => {
        const cr = a.get_context();
        const [w, h] = a.get_surface_size();
        cr.setOperator(Cairo.Operator.CLEAR);
        cr.paint();
        cr.setOperator(Cairo.Operator.OVER);

        const padX = 4;
        const trackH = 6;
        const trackW = Math.max(8, w - padX * 2);
        const trackY = Math.round((h - trackH) / 2);

        // Recessed Win7 slider groove
        cr.setSourceRGBA(0.76, 0.83, 0.90, 0.96);
        cr.rectangle(padX, trackY, trackW, trackH);
        cr.fill();
        cr.setSourceRGBA(0.45, 0.56, 0.68, 0.85);
        cr.setLineWidth(1.0);
        cr.rectangle(padX + 0.5, trackY + 0.5, trackW - 1, trackH - 1);
        cr.stroke();

        // Active Aero blue glass fill
        const fillW = Math.max(0, Math.round(trackW * curFraction));
        if (fillW > 1) {
            const g = new Cairo.LinearGradient(padX, trackY, padX, trackY + trackH);
            g.addColorStopRGB(0.0, 0.42, 0.76, 0.98);
            g.addColorStopRGB(0.5, 0.18, 0.55, 0.88);
            g.addColorStopRGB(1.0, 0.25, 0.65, 0.94);
            cr.setSource(g);
            cr.rectangle(padX + 1, trackY + 1, Math.max(0, fillW - 1), trackH - 2);
            cr.fill();
        }

        // Crystal thumb indicator
        const thumbW = 9;
        const thumbH = 14;
        const thumbX = Math.max(1, Math.min(w - thumbW - 1, Math.round(padX + fillW - thumbW / 2)));
        const thumbY = Math.round((h - thumbH) / 2);
        const tg = new Cairo.LinearGradient(thumbX, thumbY, thumbX, thumbY + thumbH);
        tg.addColorStopRGB(0.0, 0.98, 0.99, 1.0);
        tg.addColorStopRGB(0.5, 0.85, 0.93, 0.99);
        tg.addColorStopRGB(1.0, 0.72, 0.85, 0.96);
        cr.setSource(tg);
        cr.rectangle(thumbX, thumbY, thumbW, thumbH);
        cr.fill();

        cr.setSourceRGBA(0.18, 0.42, 0.66, 0.95);
        cr.setLineWidth(1.0);
        cr.rectangle(thumbX + 0.5, thumbY + 0.5, thumbW - 1, thumbH - 1);
        cr.stroke();

        cr.$dispose();
    });

    area.connect('button-press-event', (actor, event) => {
        if (event.get_button() !== 1)
            return Clutter.EVENT_PROPAGATE;
        const [stageX] = event.get_coords();
        const [ax] = actor.get_transformed_position();
        const [aw] = actor.get_transformed_size();
        const padX = 4;
        const usable = Math.max(1, aw - padX * 2);
        const next = Math.max(0, Math.min(1, (stageX - ax - padX) / usable));
        curFraction = next;
        if (alive)
            area.queue_repaint();
        onSelectFraction?.(next);
        return Clutter.EVENT_STOP;
    });

    return {
        actor: area,
        setFraction(next) {
            curFraction = Math.max(0, Math.min(1, Number(next) || 0));
            if (alive)
                area.queue_repaint();
        },
    };
}

/**
 * Windows 7 Action Center & Notification History Flyout + Aero Glass Quick Controls.
 */
export class AeroActionCenterFlyout {
    constructor(settings, callbacks = {}) {
        this._settings = settings;
        this._onBeforeOpen = callbacks.onBeforeOpen || null;
        this._onStateChanged = callbacks.onStateChanged || null;

        this._isOpen = false;
        this._destroyed = false;
        this._anchorActor = null;
        this._lastLang = null;

        this._overlay = null;
        this._root = null;
        this._glassBackdrop = null;
        this._stageKeyId = 0;

        // Live UI references (valid while open)
        this._countBadgeLabel = null;
        this._dndBtn = null;
        this._clearAllBtn = null;
        this._notifListBox = null;
        this._notifScroll = null;
        this._swatchBtns = [];
        this._opacityMeter = null;
        this._opacityValLabel = null;
        this._blurMeter = null;
        this._blurValLabel = null;
        this._winBlurBtn = null;

        // Background monitors (active for extension lifetime until destroy())
        this._traySignals = [];
        this._sourceSignals = new Map();
        this._refreshTimerId = 0;
        this._notifSettings = null;
        this._notifSettingsSigId = 0;

        this._initNotificationMonitoring();
    }

    get isOpen() {
        return this._isOpen;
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
                this._scheduleNotifyUpdate();
            });
            attachTraySig('source-removed', (_tray, source) => {
                this._untrackSource(source);
                this._scheduleNotifyUpdate();
            });
            attachTraySig('queue-changed', () => this._scheduleNotifyUpdate());

            const existing = this._getTraySources();
            for (const source of existing)
                this._trackSource(source);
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
        sub('notification-added', () => this._scheduleNotifyUpdate());
        sub('notification-removed', () => this._scheduleNotifyUpdate());
        sub('notify::count', () => this._scheduleNotifyUpdate());
        sub('destroy', () => {
            this._untrackSource(source);
            this._scheduleNotifyUpdate();
        });
        this._sourceSignals.set(source, ids);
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
        const monitor = Main.layoutManager.primaryMonitor;
        if (!monitor)
            return;

        if (this._onBeforeOpen)
            this._onBeforeOpen();
        this.close();

        this._isOpen = true;
        this._anchorActor = anchorActor;
        this._lastLang = getThemeLang(this._settings);

        const barH = getMonitorMetrics(monitor, this._settings).taskbarHeight;

        this._overlay = new St.Widget({
            x: monitor.x,
            y: monitor.y,
            width: monitor.width,
            height: Math.max(1, monitor.height - barH),
            reactive: true,
        });
        this._overlay.connect('button-press-event', () => {
            this.close();
            return Clutter.EVENT_STOP;
        });
        Main.uiGroup.add_child(this._overlay);

        this._root = new St.Widget({
            style_class: 'aero7-quick-popup-root aero7-ac-popup-root',
            layout_manager: new Clutter.BinLayout(),
            reactive: true,
        });

        this._glassBackdrop = createGlassBackdrop({
            styleClass: 'aero7-quick-glass',
            blurRadius: this._settings.get_int('blur-radius'),
            brightness: 0.94,
            tintHex: this._settings.get_string('glass-tint-color'),
            opacity: Math.min(0.78, this._settings.get_double('glass-opacity') + 0.08),
            streakIntensity: this._settings.get_double('streak-intensity'),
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

        // === LOWER SECTION: AERO7 GLASS QUICK CONTROLS ===
        const controlsBox = new St.BoxLayout({
            style_class: 'aero7-ac-glass-controls',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
        });

        controlsBox.add_child(new St.Label({
            style_class: 'aero7-ac-section-title',
            text: this._t('taskbar.glassColorization'),
            x_align: Clutter.ActorAlign.START,
        }));

        // 6 Classic Glass Color Presets
        const swatchRow = new St.BoxLayout({
            style_class: 'aero7-ac-swatch-row',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });
        this._swatchBtns = [];
        for (const preset of COLOR_PRESETS) {
            const swatch = new St.Button({
                style_class: 'aero7-ac-swatch-btn',
                style: `background-color: ${preset.hex};`,
                x_expand: true,
                height: 24,
                accessible_name: this._t(preset.key),
            });
            swatch._presetHex = preset.hex;
            swatch.connect('clicked', () => {
                this._settings.set_string('glass-tint-color', preset.hex);
                this._syncGlassControlValues();
            });
            swatchRow.add_child(swatch);
            this._swatchBtns.push(swatch);
        }
        controlsBox.add_child(swatchRow);

        // Glass Opacity Quick Stepper + Meter
        const opRow = this._buildControlRow(
            this._t('ac.opacity'),
            () => this._stepOpacity(-0.05),
            () => this._stepOpacity(0.05),
            (frac) => {
                const val = Math.round((0.12 + frac * (0.85 - 0.12)) * 100) / 100;
                this._settings.set_double('glass-opacity', Math.max(0.12, Math.min(0.85, val)));
                this._syncGlassControlValues();
            }
        );
        this._opacityMeter = opRow.meter;
        this._opacityValLabel = opRow.valLabel;
        controlsBox.add_child(opRow.row);

        // Blur Radius Quick Stepper + Meter
        const blurRow = this._buildControlRow(
            this._t('ac.blur'),
            () => this._stepBlur(-4),
            () => this._stepBlur(4),
            (frac) => {
                const val = Math.round(frac * 64);
                this._settings.set_int('blur-radius', Math.max(0, Math.min(64, val)));
                this._syncGlassControlValues();
            }
        );
        this._blurMeter = blurRow.meter;
        this._blurValLabel = blurRow.valLabel;
        controlsBox.add_child(blurRow.row);

        // Phase 2 Window Blur & Parallax Toggle
        this._winBlurBtn = new St.Button({
            style_class: 'aero7-ac-toggle-btn',
            x_expand: true,
            can_focus: true,
        });
        this._winBlurBtn.connect('clicked', () => {
            const next = !this._settings.get_boolean('enable-window-glass');
            this._settings.set_boolean('enable-window-glass', next);
            this._syncGlassControlValues();
        });
        controlsBox.add_child(this._winBlurBtn);

        body.add_child(controlsBox);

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
                GLib.spawn_command_line_async('gnome-extensions prefs aero7-glass@aero7-theme');
            } catch (_e) {
                // Ignore
            }
        });
        footer.add_child(prefsBtn);

        body.add_child(footer);
        frame.add_child(body);
        this._root.add_child(frame);
        Main.uiGroup.add_child(this._root);

        this._stageKeyId = global.stage.connect('key-press-event', (_actor, event) => {
            if (event.get_key_symbol() === Clutter.KEY_Escape) {
                this.close();
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });

        this._syncGlassControlValues();
        this._renderNotifications();
        this._layoutPopup();
    }

    _buildControlRow(caption, onMinus, onPlus, onSelectFraction) {
        const row = new St.BoxLayout({
            style_class: 'aero7-ac-control-row',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });

        const capLabel = new St.Label({
            style_class: 'aero7-ac-control-caption',
            text: caption,
            y_align: Clutter.ActorAlign.CENTER,
        });
        capLabel.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        row.add_child(capLabel);

        const minusBtn = new St.Button({
            style_class: 'aero7-ac-step-btn',
            label: '−',
            y_align: Clutter.ActorAlign.CENTER,
        });
        minusBtn.connect('clicked', onMinus);
        row.add_child(minusBtn);

        const meter = createGlassMeterBar({ fraction: 0.5, onSelectFraction });
        row.add_child(meter.actor);

        const plusBtn = new St.Button({
            style_class: 'aero7-ac-step-btn',
            label: '+',
            y_align: Clutter.ActorAlign.CENTER,
        });
        plusBtn.connect('clicked', onPlus);
        row.add_child(plusBtn);

        const valLabel = new St.Label({
            style_class: 'aero7-ac-control-val',
            text: '',
            x_align: Clutter.ActorAlign.END,
            y_align: Clutter.ActorAlign.CENTER,
        });
        row.add_child(valLabel);

        return { row, meter, valLabel };
    }

    _stepOpacity(delta) {
        const cur = this._settings.get_double('glass-opacity');
        const next = Math.round(Math.max(0.12, Math.min(0.85, cur + delta)) * 100) / 100;
        this._settings.set_double('glass-opacity', next);
        this._syncGlassControlValues();
    }

    _stepBlur(delta) {
        const cur = this._settings.get_int('blur-radius');
        const next = Math.max(0, Math.min(64, cur + delta));
        this._settings.set_int('blur-radius', next);
        this._syncGlassControlValues();
    }

    _syncGlassControlValues() {
        if (!this._isOpen || this._destroyed)
            return;

        const curHex = (this._settings.get_string('glass-tint-color') || '').toUpperCase();
        for (const btn of this._swatchBtns) {
            if ((btn._presetHex || '').toUpperCase() === curHex)
                btn.add_style_class_name('active');
            else
                btn.remove_style_class_name('active');
        }

        const opacity = this._settings.get_double('glass-opacity');
        if (this._opacityMeter)
            this._opacityMeter.setFraction((opacity - 0.12) / (0.85 - 0.12));
        if (this._opacityValLabel)
            this._opacityValLabel.text = `${Math.round(opacity * 100)}%`;

        const blur = this._settings.get_int('blur-radius');
        if (this._blurMeter)
            this._blurMeter.setFraction(blur / 64);
        if (this._blurValLabel)
            this._blurValLabel.text = `${blur}px`;

        const winGlassOn = this._settings.get_boolean('enable-window-glass');
        if (this._winBlurBtn) {
            this._winBlurBtn.label = this._t('taskbar.winBlurStatus', {
                state: this._t(winGlassOn ? 'taskbar.on' : 'taskbar.off'),
            });
            if (winGlassOn)
                this._winBlurBtn.add_style_class_name('active');
            else
                this._winBlurBtn.remove_style_class_name('active');
        }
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
        const monitor = Main.layoutManager.primaryMonitor;
        if (!monitor)
            return;

        const barH = getMonitorMetrics(monitor, this._settings).taskbarHeight;
        const popW = Math.min(372, Math.max(320, monitor.width - 24));
        const maxPopH = Math.min(540, Math.max(300, monitor.height - barH - 28));

        this._root.width = popW;
        const [, natH] = this._root.get_preferred_height(popW);
        const popH = Math.max(296, Math.min(maxPopH, Math.ceil(natH)));

        this._root.set_size(popW, popH);
        if (this._glassBackdrop?.actor)
            this._glassBackdrop.actor.set_size(popW, popH);

        let anchorX = monitor.x + monitor.width - popW - 8;
        if (this._anchorActor && this._anchorActor.get_stage()) {
            const [ax] = this._anchorActor.get_transformed_position();
            const [aw] = this._anchorActor.get_transformed_size();
            anchorX = Math.round(ax + aw / 2 - popW / 2);
        }
        const x = Math.max(monitor.x + 8, Math.min(anchorX, monitor.x + monitor.width - popW - 8));
        const y = Math.max(monitor.y + 8, monitor.y + monitor.height - barH - popH - 6);
        this._root.set_position(x, y);
    }

    updateSettings() {
        if (!this._isOpen || this._destroyed)
            return;

        if (this._glassBackdrop) {
            this._glassBackdrop.updateGlass({
                tintHex: this._settings.get_string('glass-tint-color'),
                opacity: Math.min(0.78, this._settings.get_double('glass-opacity') + 0.08),
                blurRadius: this._settings.get_int('blur-radius'),
                streakIntensity: this._settings.get_double('streak-intensity'),
            });
        }

        const curLang = getThemeLang(this._settings);
        if (this._lastLang && curLang !== this._lastLang) {
            const anchor = this._anchorActor;
            this.open(anchor);
            return;
        }
        this._lastLang = curLang;
        this._syncGlassControlValues();
        this._layoutPopup();
    }

    close() {
        this._isOpen = false;
        if (this._stageKeyId) {
            try { global.stage.disconnect(this._stageKeyId); } catch (_e) { /* ignore */ }
            this._stageKeyId = 0;
        }

        this._countBadgeLabel = null;
        this._dndBtn = null;
        this._clearAllBtn = null;
        this._notifListBox = null;
        this._notifScroll = null;
        this._swatchBtns = [];
        this._opacityMeter = null;
        this._opacityValLabel = null;
        this._blurMeter = null;
        this._blurValLabel = null;
        this._winBlurBtn = null;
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
        this._notifSettings = null;
        this._anchorActor = null;
        this._onBeforeOpen = null;
        this._onStateChanged = null;
    }
}

// Aero7 Glass - Native UPower Battery/PowerProfiles Flyout & IBus/XKB Input Method Tray
// Extracted from trayExtrasFlyout.js into the shared Shell extension layer.

import Cairo from 'gi://cairo';
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as InputSourceManager from 'resource:///org/gnome/shell/ui/status/keyboard.js';

import { launchControlPanel } from '../actionCenterFlyout.js';
import {
    getMonitorMetrics,
    getMonitorWorkArea,
} from '../displayMetrics.js';
import { getThemeLang, t } from '../i18n.js';
import {
    connectMonitorsChangedAutoClose,
    connectStageEscapeDismiss,
    createFlyoutGlassBackdrop,
    createFlyoutOverlay,
    positionFlyoutPopup,
    resolveFlyoutMonitor,
    updateFlyoutGlassBackdrop,
} from './glassFlyoutBase.js';
import { ProcessTracker } from './processUtils.js';
import { unwrapVariant, variantToString } from './traySniWatcher.js';

const POWER_CMD_TIMEOUT_MS = 3500;
const POWER_PROFILES_DBUS_CANDIDATES = [
    {
        bus: 'org.freedesktop.UPower.PowerProfiles',
        path: '/org/freedesktop/UPower/PowerProfiles',
        iface: 'org.freedesktop.UPower.PowerProfiles',
    },
    {
        bus: 'net.hadess.PowerProfiles',
        path: '/net/hadess/PowerProfiles',
        iface: 'net.hadess.PowerProfiles',
    },
];

/**
 * Resolve concise Win7-style input language short code (e.g. EN / 拼 / 繁 / あ / 한).
 * Aligned with `src/logon/logonConstants.js` (`IME_BADGE_RULES`).
 */
export function resolveInputShortCode(source) {
    if (!source)
        return 'EN';
    const id = String(source.id || '').toLowerCase();
    const display = String(source.displayName || '').toLowerCase();
    const shortName = String(source.shortName || '').trim();
    const combined = `${id} ${display} ${shortName.toLowerCase()}`;

    if (/(chewing|bopomofo|cangjie|quick\d|zh[_-]?tw|zh[_-]?hk|traditional|繁體|繁体)/.test(combined))
        return '繁';
    if (/(pinyin|libpinyin|rime|sunpinyin|wubi|shuangpin|intelligent|zh[_-]?cn|chinese|中文|拼音)/.test(combined))
        return '拼';
    if (/(mozc|anthy|kkc|skk|japanese|nihongo|日本語|^ja\b|^jp\b|\+jp)/.test(combined))
        return 'あ';
    if (/(hangul|korean|한국어|^ko\b|^kr\b|\+kr)/.test(combined))
        return '한';
    if (/(^us$|^us\+|xkb:us|^gb$|^gb\+|xkb:gb|^en\b|english)/.test(combined))
        return 'EN';

    if (shortName) {
        const clean = shortName.slice(0, 3);
        return /^[a-zA-Z]+$/.test(clean) ? clean.toUpperCase().slice(0, 2) : clean;
    }
    const base = id.split(/[+:_-]/)[0] || 'EN';
    return base.slice(0, 2).toUpperCase();
}

// === NATIVE UPOWER BATTERY DETECTOR & WIN7 POWER PLAN DBUS FLYOUT ===

function buildBatterySnapshotFromUPower(UPower, client, device) {
    if (!UPower || !device)
        return { hasBattery: false };

    const kindBattery = UPower.DeviceKind?.BATTERY ?? 2;
    const isPresent = Boolean(device.is_present);
    const kind = device.kind;
    if (!isPresent || kind !== kindBattery)
        return { hasBattery: false };

    const percent = Math.max(0, Math.min(100, Math.round(Number(device.percentage) || 0)));
    const st = device.state;
    let status = 'Unknown';
    if (st === UPower.DeviceState?.CHARGING)
        status = 'Charging';
    else if (st === UPower.DeviceState?.DISCHARGING)
        status = 'Discharging';
    else if (st === UPower.DeviceState?.FULLY_CHARGED)
        status = 'Full';
    else if (st === UPower.DeviceState?.PENDING_CHARGE || st === UPower.DeviceState?.PENDING_DISCHARGE)
        status = 'Not charging';

    const acOnline = client ? (client.on_battery === false) : (status === 'Charging' || status === 'Full');

    let timeMinutes = null;
    if (status === 'Discharging' && Number(device.time_to_empty) > 0) {
        const mins = Math.round(Number(device.time_to_empty) / 60);
        if (mins >= 1 && mins <= 2880)
            timeMinutes = mins;
    } else if (status === 'Charging' && Number(device.time_to_full) > 0) {
        const mins = Math.round(Number(device.time_to_full) / 60);
        if (mins >= 1 && mins <= 1440)
            timeMinutes = mins;
    }

    let healthPct = null;
    const cap = Number(device.capacity);
    if (Number.isFinite(cap) && cap > 0)
        healthPct = Math.max(1, Math.min(100, Math.round(cap)));

    const roundedTen = Math.max(0, Math.min(100, Math.floor(percent / 10) * 10));
    let iconName;
    if (status === 'Full' || (percent >= 99 && (status === 'Charging' || acOnline)))
        iconName = 'battery-level-100-charged-symbolic';
    else if (status === 'Charging')
        iconName = `battery-level-${roundedTen}-charging-symbolic`;
    else
        iconName = `battery-level-${roundedTen}-symbolic`;

    return {
        hasBattery: true,
        percent,
        status,
        acOnline,
        timeMinutes,
        healthPct,
        low: status === 'Discharging' && percent <= 15,
        critical: status === 'Discharging' && percent <= 5,
        iconName,
        spriteFrame: computeBatterySpriteFrameIndex({ percent, status, acOnline }),
    };
}

/**
 * Map live UPower battery percentage & AC state to Win7 `batmeter.dll` bmp_304 frame index (0..42).
 * - Frames 00..08: Discharging battery (0%..100% in 9 steps)
 * - Frames 33..41: Plugged-in / AC charging battery (0%..100% in 9 steps), 42 = Full AC
 */
export function computeBatterySpriteFrameIndex(state) {
    if (!state)
        return 8;
    const pct = Math.max(0, Math.min(100, Math.round(Number(state.percent) || 0)));
    const step = Math.max(0, Math.min(8, Math.round((pct / 100) * 8)));
    const plugged = Boolean(state.acOnline || state.status === 'Charging' || state.status === 'Full');
    if (plugged)
        return (state.status === 'Full' || pct >= 99) ? 42 : (33 + step);
    return step;
}

function createBatteryGaugeCanvas(state) {
    const pct = Math.max(0, Math.min(100, state?.percent || 0));
    const charging = state?.status === 'Charging';
    const area = new St.DrawingArea({
        style_class: 'aero7-bat-gauge-canvas',
        width: 48,
        height: 28,
        y_align: Clutter.ActorAlign.CENTER,
    });

    area.connect('repaint', (a) => {
        const cr = a.get_context();
        const [w, h] = a.get_surface_size();
        cr.setOperator(Cairo.Operator.CLEAR);
        cr.paint();
        cr.setOperator(Cairo.Operator.OVER);

        const bodyX = 2;
        const bodyY = 4;
        const bodyW = w - 9;
        const bodyH = h - 8;

        cr.setSourceRGBA(0.32, 0.42, 0.54, 0.95);
        cr.rectangle(bodyX + bodyW, bodyY + 5, 4, bodyH - 10);
        cr.fill();

        const shellGrad = new Cairo.LinearGradient(bodyX, bodyY, bodyX, bodyY + bodyH);
        shellGrad.addColorStopRGB(0.0, 0.96, 0.98, 1.0);
        shellGrad.addColorStopRGB(0.5, 0.85, 0.90, 0.96);
        shellGrad.addColorStopRGB(1.0, 0.76, 0.82, 0.90);
        cr.setSource(shellGrad);
        cr.rectangle(bodyX, bodyY, bodyW, bodyH);
        cr.fill();

        cr.setSourceRGBA(0.26, 0.38, 0.52, 0.95);
        cr.setLineWidth(1.2);
        cr.rectangle(bodyX + 0.6, bodyY + 0.6, bodyW - 1.2, bodyH - 1.2);
        cr.stroke();

        const pad = 3;
        const fillMaxW = Math.max(0, bodyW - pad * 2);
        const fillW = Math.round((fillMaxW * pct) / 100);
        if (fillW > 0) {
            const fg = new Cairo.LinearGradient(bodyX, bodyY + pad, bodyX, bodyY + bodyH - pad);
            if (pct <= 12 && !charging) {
                fg.addColorStopRGB(0.0, 0.95, 0.42, 0.36);
                fg.addColorStopRGB(0.5, 0.82, 0.18, 0.16);
                fg.addColorStopRGB(1.0, 0.68, 0.12, 0.12);
            } else if (pct <= 25 && !charging) {
                fg.addColorStopRGB(0.0, 0.99, 0.78, 0.28);
                fg.addColorStopRGB(0.5, 0.92, 0.58, 0.10);
                fg.addColorStopRGB(1.0, 0.82, 0.46, 0.06);
            } else {
                fg.addColorStopRGB(0.0, 0.54, 0.92, 0.46);
                fg.addColorStopRGB(0.45, 0.20, 0.74, 0.24);
                fg.addColorStopRGB(1.0, 0.14, 0.58, 0.18);
            }
            cr.setSource(fg);
            cr.rectangle(bodyX + pad, bodyY + pad, fillW, bodyH - pad * 2);
            cr.fill();

            cr.setSourceRGBA(1.0, 1.0, 1.0, 0.38);
            cr.rectangle(bodyX + pad, bodyY + pad, fillW, Math.max(2, Math.floor((bodyH - pad * 2) * 0.42)));
            cr.fill();
        }

        if (charging) {
            const cx = bodyX + bodyW * 0.5;
            const cy = bodyY + bodyH * 0.5;
            cr.moveTo(cx + 2, cy - 6);
            cr.lineTo(cx - 4, cy + 1);
            cr.lineTo(cx, cy + 1);
            cr.lineTo(cx - 2, cy + 6);
            cr.lineTo(cx + 4, cy - 1);
            cr.lineTo(cx, cy - 1);
            cr.closePath();
            cr.setSourceRGBA(1.0, 0.95, 0.35, 0.98);
            cr.fillPreserve();
            cr.setSourceRGBA(0.32, 0.22, 0.0, 0.88);
            cr.setLineWidth(0.9);
            cr.stroke();
        }

        cr.$dispose();
    });

    return area;
}

export class AeroBatteryTray {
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
        this._contentHost = null;
        this._disconnectEscape = null;
        this._procTracker = new ProcessTracker();
        this._dbusCancellable = new Gio.Cancellable();
        this._queryToken = 0;
        this._powerProfileTarget = null;

        this._upowerMod = null;
        this._upowerClient = null;
        this._upowerDevice = null;
        this._upowerSignals = [];

        this._state = { hasBattery: false };
        this._powerProfiles = {
            available: false,
            active: null,
            profiles: [],
        };

        this._disconnectMonitorsChanged = connectMonitorsChangedAutoClose(() => {
            if (this._isOpen)
                this.close();
        });

        this._initUPower();
    }

    _initUPower() {
        import('gi://UPowerGlib').then((mod) => {
            if (this._destroyed)
                return;
            const UPower = mod?.default || mod;
            if (!UPower || typeof UPower.Client?.new !== 'function') {
                this._onStateChanged?.(this._state);
                return;
            }
            this._upowerMod = UPower;
            const client = UPower.Client.new();
            const device = client?.get_display_device?.() || null;
            this._upowerClient = client;
            this._upowerDevice = device;

            const sub = (obj, sig, fn) => {
                if (!obj || typeof obj.connect !== 'function')
                    return;
                try {
                    const id = obj.connect(sig, fn);
                    if (id)
                        this._upowerSignals.push([obj, id]);
                } catch (_e) { /* ignore */ }
            };

            const onChanged = () => this.refresh();
            sub(client, 'notify::on-battery', onChanged);
            if (device) {
                for (const sig of [
                    'notify::percentage',
                    'notify::state',
                    'notify::is-present',
                    'notify::kind',
                    'notify::time-to-empty',
                    'notify::time-to-full',
                    'notify::capacity',
                ]) {
                    sub(device, sig, onChanged);
                }
            }
            this.refresh();
        }).catch(() => {
            if (!this._destroyed)
                this._onStateChanged?.(this._state);
        });
    }

    get isOpen() {
        return this._isOpen;
    }

    get state() {
        return this._state;
    }

    _t(key, vars = null) {
        return t(getThemeLang(this._settings), key, vars);
    }

    refresh() {
        if (this._destroyed)
            return this._state;
        this._state = buildBatterySnapshotFromUPower(
            this._upowerMod,
            this._upowerClient,
            this._upowerDevice
        );
        this._onStateChanged?.(this._state);
        if (this._isOpen) {
            if (!this._state.hasBattery)
                this.close();
            else
                this._renderContent();
        }
        return this._state;
    }

    _dbusGetAllPowerProfiles(target) {
        return new Promise((resolve) => {
            try {
                Gio.DBus.system.call(
                    target.bus,
                    target.path,
                    'org.freedesktop.DBus.Properties',
                    'GetAll',
                    new GLib.Variant('(s)', [target.iface]),
                    null,
                    Gio.DBusCallFlags.NONE,
                    POWER_CMD_TIMEOUT_MS,
                    this._dbusCancellable,
                    (conn, res) => {
                        try {
                            const reply = conn.call_finish(res);
                            if (!reply || reply.n_children() < 1) {
                                resolve(null);
                                return;
                            }
                            const dict = reply.get_child_value(0);
                            let active = null;
                            const profiles = [];
                            const n = dict.n_children();
                            for (let i = 0; i < n; i++) {
                                const kv = dict.get_child_value(i);
                                const k = variantToString(kv.get_child_value(0));
                                const v = unwrapVariant(kv.get_child_value(1));
                                if (k === 'ActiveProfile') {
                                    active = variantToString(v) || null;
                                } else if (k === 'Profiles' && v && typeof v.n_children === 'function') {
                                    const pn = v.n_children();
                                    for (let j = 0; j < pn; j++) {
                                        const entry = unwrapVariant(v.get_child_value(j));
                                        if (!entry || typeof entry.n_children !== 'function')
                                            continue;
                                        const en = entry.n_children();
                                        for (let m = 0; m < en; m++) {
                                            const ekv = entry.get_child_value(m);
                                            if (variantToString(ekv.get_child_value(0)) === 'Profile') {
                                                const pname = variantToString(ekv.get_child_value(1));
                                                if (pname && !profiles.includes(pname))
                                                    profiles.push(pname);
                                            }
                                        }
                                    }
                                }
                            }
                            if (profiles.length === 0 && active)
                                profiles.push(active);
                            resolve({ active, profiles });
                        } catch (_e) {
                            resolve(null);
                        }
                    }
                );
            } catch (_e) {
                resolve(null);
            }
        });
    }

    async _queryPowerProfiles(token) {
        const candidates = this._powerProfileTarget
            ? [this._powerProfileTarget, ...POWER_PROFILES_DBUS_CANDIDATES.filter((c) => c !== this._powerProfileTarget)]
            : POWER_PROFILES_DBUS_CANDIDATES;

        let result = null;
        let matchedTarget = null;
        for (const target of candidates) {
            result = await this._dbusGetAllPowerProfiles(target);
            if (this._destroyed || !this._isOpen || token !== this._queryToken)
                return;
            if (result && (result.profiles.length > 0 || result.active)) {
                matchedTarget = target;
                break;
            }
        }

        if (!result || !matchedTarget) {
            this._powerProfiles = { available: false, active: null, profiles: [] };
            this._renderContent();
            return;
        }

        this._powerProfileTarget = matchedTarget;
        this._powerProfiles = {
            available: result.profiles.length > 0,
            active: result.active,
            profiles: result.profiles,
        };
        this._renderContent();
    }

    _setPowerProfile(profileName) {
        const target = this._powerProfileTarget || POWER_PROFILES_DBUS_CANDIDATES[0];
        if (!target || !profileName)
            return;
        const token = this._queryToken;
        try {
            Gio.DBus.system.call(
                target.bus,
                target.path,
                'org.freedesktop.DBus.Properties',
                'Set',
                new GLib.Variant('(ssv)', [target.iface, 'ActiveProfile', new GLib.Variant('s', profileName)]),
                null,
                Gio.DBusCallFlags.NONE,
                POWER_CMD_TIMEOUT_MS,
                this._dbusCancellable,
                (conn, res) => {
                    try {
                        conn.call_finish(res);
                        if (!this._destroyed && this._isOpen && token === this._queryToken) {
                            this._powerProfiles.active = profileName;
                            this._renderContent();
                        }
                    } catch (_e) {
                        // Ignore D-Bus set error
                    }
                }
            );
        } catch (_e) {
            // Ignore
        }
    }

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
        this._state = buildBatterySnapshotFromUPower(
            this._upowerMod,
            this._upowerClient,
            this._upowerDevice
        );
        this._onStateChanged?.(this._state);
        if (!this._state.hasBattery)
            return;

        const monitor = resolveFlyoutMonitor(anchorActor);
        if (!monitor)
            return;

        if (this._onBeforeOpen)
            this._onBeforeOpen();
        this.close();

        this._isOpen = true;
        this._anchorActor = anchorActor;
        this._lastLang = getThemeLang(this._settings);
        const token = ++this._queryToken;

        this._overlay = createFlyoutOverlay(monitor, this._settings, () => this.close());
        Main.uiGroup.add_child(this._overlay);

        this._root = new St.Widget({
            style_class: 'aero7-quick-popup-root aero7-bat-popup-root',
            layout_manager: new Clutter.BinLayout(),
            reactive: true,
        });

        this._glassBackdrop = createFlyoutGlassBackdrop(this._settings);
        this._root.add_child(this._glassBackdrop.actor);

        const frame = new St.BoxLayout({
            style_class: 'aero7-bat-flyout-frame',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
        });

        const body = new St.BoxLayout({
            style_class: 'aero7-bat-flyout-body',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
        });

        this._contentHost = new St.BoxLayout({
            style_class: 'aero7-bat-content',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
        });
        body.add_child(this._contentHost);

        const footer = new St.BoxLayout({
            style_class: 'aero7-flyout-footer',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });
        const moreBtn = new St.Button({
            style_class: 'aero7-flyout-link-btn',
            label: this._t('bat.moreOptions'),
            x_expand: true,
            x_align: Clutter.ActorAlign.START,
            y_align: Clutter.ActorAlign.CENTER,
        });
        moreBtn.connect('clicked', () => {
            this.close();
            launchControlPanel('power');
        });
        footer.add_child(moreBtn);
        body.add_child(footer);

        frame.add_child(body);
        this._root.add_child(frame);
        Main.uiGroup.add_child(this._root);

        this._disconnectEscape = connectStageEscapeDismiss(() => this.close());

        this._renderContent();
        this._queryPowerProfiles(token);
    }

    _formatMinutes(totalMins) {
        const h = Math.floor(totalMins / 60);
        const m = totalMins % 60;
        if (h > 0)
            return this._t('bat.timeHm', { h, m });
        return this._t('bat.timeM', { m });
    }

    _statusCaption() {
        const s = this._state.status;
        if (s === 'Charging')
            return this._t('bat.charging');
        if (s === 'Discharging')
            return this._t('bat.discharging');
        if (s === 'Full')
            return this._t('bat.full');
        if (s === 'Not charging')
            return this._t('bat.notCharging');
        return this._t('bat.unknown');
    }

    _renderContent() {
        if (!this._isOpen || !this._contentHost || this._destroyed)
            return;
        this._contentHost.destroy_all_children();

        const summary = new St.BoxLayout({
            style_class: 'aero7-bat-summary',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });
        summary.add_child(createBatteryGaugeCanvas(this._state));

        const infoCol = new St.BoxLayout({
            style_class: 'aero7-bat-summary-text',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_align: Clutter.ActorAlign.CENTER,
        });
        infoCol.add_child(new St.Label({
            style_class: 'aero7-bat-pct-title',
            text: `${this._state.percent}% — ${this._statusCaption()}`,
            x_align: Clutter.ActorAlign.START,
        }));

        if (this._state.timeMinutes !== null) {
            const timeStr = this._formatMinutes(this._state.timeMinutes);
            const key = this._state.status === 'Charging' ? 'bat.untilFull' : 'bat.remaining';
            infoCol.add_child(new St.Label({
                style_class: 'aero7-bat-sub-label',
                text: this._t(key, { time: timeStr }),
                x_align: Clutter.ActorAlign.START,
            }));
        }
        if (this._state.healthPct !== null) {
            infoCol.add_child(new St.Label({
                style_class: 'aero7-bat-sub-label',
                text: this._t('bat.health', { pct: this._state.healthPct }),
                x_align: Clutter.ActorAlign.START,
            }));
        }
        summary.add_child(infoCol);
        this._contentHost.add_child(summary);

        this._contentHost.add_child(new St.Label({
            style_class: 'aero7-bat-plans-header',
            text: this._t('bat.plansHeader'),
            x_align: Clutter.ActorAlign.START,
        }));

        const planMeta = [
            { id: 'balanced', titleKey: 'bat.planBalanced', descKey: 'bat.planBalancedDesc' },
            { id: 'power-saver', titleKey: 'bat.planSaver', descKey: 'bat.planSaverDesc' },
            { id: 'performance', titleKey: 'bat.planPerf', descKey: 'bat.planPerfDesc' },
        ];

        if (!this._powerProfiles.available) {
            this._contentHost.add_child(new St.Label({
                style_class: 'aero7-bat-unavail-label',
                text: this._t('bat.profilesUnavailable'),
                x_align: Clutter.ActorAlign.START,
            }));
        } else {
            const visiblePlans = planMeta.filter(p => this._powerProfiles.profiles.includes(p.id));
            for (const plan of visiblePlans) {
                const isActive = this._powerProfiles.active === plan.id;
                const row = new St.BoxLayout({
                    style_class: 'aero7-bat-plan-inner',
                    orientation: Clutter.Orientation.HORIZONTAL,
                    x_expand: true,
                });
                row.add_child(new St.Label({
                    style_class: isActive ? 'aero7-bat-radio active' : 'aero7-bat-radio',
                    text: isActive ? '●' : '○',
                    y_align: Clutter.ActorAlign.START,
                }));

                const textCol = new St.BoxLayout({
                    style_class: 'aero7-bat-plan-text',
                    orientation: Clutter.Orientation.VERTICAL,
                    x_expand: true,
                });
                textCol.add_child(new St.Label({
                    style_class: 'aero7-bat-plan-title',
                    text: this._t(plan.titleKey),
                    x_align: Clutter.ActorAlign.START,
                }));
                const descLbl = new St.Label({
                    style_class: 'aero7-bat-plan-desc',
                    text: this._t(plan.descKey),
                    x_align: Clutter.ActorAlign.START,
                });
                descLbl.clutter_text.line_wrap = true;
                textCol.add_child(descLbl);
                row.add_child(textCol);

                const btn = new St.Button({
                    style_class: isActive ? 'aero7-bat-plan-btn active' : 'aero7-bat-plan-btn',
                    x_expand: true,
                    can_focus: true,
                    child: row,
                });
                btn.connect('clicked', () => this._setPowerProfile(plan.id));
                this._contentHost.add_child(btn);
            }
        }

        this._layoutPopup();
    }

    _layoutPopup() {
        if (!this._isOpen || !this._root)
            return;
        const monitor = resolveFlyoutMonitor(this._anchorActor);
        if (!monitor)
            return;

        const metrics = getMonitorMetrics(monitor, this._settings);
        const workArea = getMonitorWorkArea(monitor, this._settings);
        const stageScale = metrics.stageScale || 1;
        const margin = Math.round(8 * stageScale);
        const gap = Math.round(6 * stageScale);

        const popW = Math.min(Math.round(316 * stageScale), Math.max(Math.round(220 * stageScale), workArea.width - margin * 2));
        const maxPopH = Math.min(
            Math.round(420 * stageScale),
            Math.max(Math.round(180 * stageScale), workArea.height - margin * 2 - gap)
        );

        this._root.width = popW;
        const [, natH] = this._root.get_preferred_height(popW);
        const popH = Math.max(Math.round(176 * stageScale), Math.min(maxPopH, Math.ceil(natH)));

        positionFlyoutPopup(this._root, this._glassBackdrop, {
            monitor,
            settings: this._settings,
            anchorActor: this._anchorActor,
            width: popW,
            height: popH,
            edgeMargin: margin,
            bottomGap: gap,
            rightFallbackPad: Math.round(80 * stageScale),
        });
    }

    updateSettings() {
        if (!this._isOpen || this._destroyed)
            return;
        updateFlyoutGlassBackdrop(this._glassBackdrop, this._settings);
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
        this._queryToken += 1;
        this._isOpen = false;
        this._procTracker.cancelAll();
        this._disconnectEscape?.();
        this._disconnectEscape = null;
        this._contentHost = null;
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
        this._procTracker.cancelAll({ includePreserved: true });
        try { this._dbusCancellable?.cancel(); } catch (_e) { /* ignore */ }
        this._dbusCancellable = null;
        this._disconnectMonitorsChanged?.();
        this._disconnectMonitorsChanged = null;
        for (const [obj, id] of this._upowerSignals) {
            try { obj.disconnect(id); } catch (_e) { /* ignore */ }
        }
        this._upowerSignals = [];
        this._upowerDevice = null;
        this._upowerClient = null;
        this._upowerMod = null;
        this._anchorActor = null;
        this._onBeforeOpen = null;
        this._onStateChanged = null;
    }
}

// === IBUS / XKB INPUT METHOD INDICATOR & WIN7 LANGUAGE SWITCHER FLYOUT ===

export class AeroInputMethodTray {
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
        this._listBox = null;
        this._disconnectEscape = null;

        this._ism = null;
        this._ismSignals = [];
        this._disconnectMonitorsChanged = connectMonitorsChangedAutoClose(() => {
            if (this._isOpen)
                this.close();
        });
        this._connectInputSourceManager();
    }

    get isOpen() {
        return this._isOpen;
    }

    _t(key, vars = null) {
        return t(getThemeLang(this._settings), key, vars);
    }

    _connectInputSourceManager() {
        try {
            this._ism = InputSourceManager.getInputSourceManager();
        } catch (_e) {
            this._ism = null;
        }
        if (!this._ism) {
            this._emitState();
            return;
        }

        const sub = (sig, fn) => {
            try {
                const id = this._ism.connect(sig, fn);
                this._ismSignals.push([this._ism, id]);
            } catch (_e) {
                // Ignore
            }
        };
        sub('current-source-changed', () => {
            this._emitState();
            if (this._isOpen)
                this._renderSources();
        });
        sub('sources-changed', () => {
            this._emitState();
            if (this._isOpen)
                this._renderSources();
        });

        this._emitState();
    }

    _getOrderedSources() {
        if (!this._ism || !this._ism.inputSources)
            return [];
        try {
            return Object.values(this._ism.inputSources)
                .filter(Boolean)
                .sort((a, b) => (a.index ?? 0) - (b.index ?? 0));
        } catch (_e) {
            return [];
        }
    }

    getStateSummary() {
        const sources = this._getOrderedSources();
        const cur = this._ism?.currentSource || sources[0] || null;
        if (!cur || sources.length === 0) {
            return {
                available: false,
                shortCode: 'EN',
                displayName: '',
                count: 0,
            };
        }
        return {
            available: true,
            shortCode: resolveInputShortCode(cur),
            displayName: cur.displayName || cur.id || '',
            count: sources.length,
        };
    }

    _emitState() {
        if (this._destroyed)
            return;
        this._onStateChanged?.(this.getStateSummary());
    }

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

        this._isOpen = true;
        this._anchorActor = anchorActor;
        this._lastLang = getThemeLang(this._settings);

        this._overlay = createFlyoutOverlay(monitor, this._settings, () => this.close());
        Main.uiGroup.add_child(this._overlay);

        this._root = new St.Widget({
            style_class: 'aero7-quick-popup-root aero7-ime-popup-root',
            layout_manager: new Clutter.BinLayout(),
            reactive: true,
        });

        this._glassBackdrop = createFlyoutGlassBackdrop(this._settings);
        this._root.add_child(this._glassBackdrop.actor);

        const frame = new St.BoxLayout({
            style_class: 'aero7-ime-flyout-frame',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
        });

        const body = new St.BoxLayout({
            style_class: 'aero7-ime-flyout-body',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
        });

        const header = new St.BoxLayout({
            style_class: 'aero7-ime-header',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });
        header.add_child(new St.Icon({
            icon_name: 'input-keyboard-symbolic',
            icon_size: 16,
            style_class: 'aero7-ime-header-icon',
            y_align: Clutter.ActorAlign.CENTER,
        }));
        header.add_child(new St.Label({
            style_class: 'aero7-ime-header-title',
            text: this._t('ime.title'),
            x_expand: true,
            y_align: Clutter.ActorAlign.CENTER,
        }));
        body.add_child(header);

        this._listBox = new St.BoxLayout({
            style_class: 'aero7-ime-list',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
        });
        body.add_child(this._listBox);

        const footer = new St.BoxLayout({
            style_class: 'aero7-flyout-footer',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });
        const regionBtn = new St.Button({
            style_class: 'aero7-flyout-link-btn',
            label: this._t('ime.regionSettings'),
            x_expand: true,
            x_align: Clutter.ActorAlign.START,
            y_align: Clutter.ActorAlign.CENTER,
        });
        regionBtn.connect('clicked', () => {
            this.close();
            launchControlPanel('region');
        });
        footer.add_child(regionBtn);

        const kbBtn = new St.Button({
            style_class: 'aero7-flyout-icon-tool-btn',
            child: new St.Icon({ icon_name: 'preferences-desktop-keyboard-symbolic', icon_size: 14 }),
            accessible_name: this._t('ime.keyboardSettings'),
            y_align: Clutter.ActorAlign.CENTER,
        });
        kbBtn.connect('clicked', () => {
            this.close();
            try {
                Gio.Subprocess.new(['gnome-control-center', 'keyboard'], Gio.SubprocessFlags.NONE);
            } catch (_e) {
                // Ignore
            }
        });
        footer.add_child(kbBtn);

        body.add_child(footer);
        frame.add_child(body);
        this._root.add_child(frame);
        Main.uiGroup.add_child(this._root);

        this._disconnectEscape = connectStageEscapeDismiss(() => this.close());

        this._renderSources();
    }

    _renderSources() {
        if (!this._isOpen || !this._listBox || this._destroyed)
            return;
        this._listBox.destroy_all_children();

        const sources = this._getOrderedSources();
        const cur = this._ism?.currentSource || null;

        if (sources.length === 0) {
            this._listBox.add_child(new St.Label({
                style_class: 'aero7-ime-empty-label',
                text: this._t('ime.noSources'),
                x_align: Clutter.ActorAlign.START,
            }));
            this._layoutPopup();
            return;
        }

        for (const source of sources) {
            const isActive = cur === source || (cur && cur.index === source.index && cur.id === source.id);
            const code = resolveInputShortCode(source);
            const engineLabel = source.type === 'ibus'
                ? this._t('ime.engineIbus')
                : this._t('ime.engineXkb');

            const row = new St.BoxLayout({
                style_class: 'aero7-ime-row-inner',
                orientation: Clutter.Orientation.HORIZONTAL,
                x_expand: true,
            });
            row.add_child(new St.Label({
                style_class: isActive ? 'aero7-ime-code-badge active' : 'aero7-ime-code-badge',
                text: code,
                x_align: Clutter.ActorAlign.CENTER,
                y_align: Clutter.ActorAlign.CENTER,
            }));

            const textCol = new St.BoxLayout({
                style_class: 'aero7-ime-row-text',
                orientation: Clutter.Orientation.VERTICAL,
                x_expand: true,
                y_align: Clutter.ActorAlign.CENTER,
            });
            const nameLbl = new St.Label({
                style_class: 'aero7-ime-row-name',
                text: source.displayName || source.id || code,
                x_align: Clutter.ActorAlign.START,
            });
            nameLbl.clutter_text.ellipsize = Pango.EllipsizeMode.END;
            textCol.add_child(nameLbl);

            textCol.add_child(new St.Label({
                style_class: 'aero7-ime-row-sub',
                text: engineLabel,
                x_align: Clutter.ActorAlign.START,
            }));
            row.add_child(textCol);

            if (isActive) {
                row.add_child(new St.Label({
                    style_class: 'aero7-ime-check',
                    text: '✓',
                    y_align: Clutter.ActorAlign.CENTER,
                }));
            }

            const btn = new St.Button({
                style_class: isActive ? 'aero7-ime-row-btn active' : 'aero7-ime-row-btn',
                x_expand: true,
                can_focus: true,
                child: row,
            });
            btn.connect('clicked', () => {
                this.close();
                try {
                    source.activate(true);
                } catch (_e) {
                    // Ignore
                }
            });
            this._listBox.add_child(btn);
        }

        if (sources.length === 1) {
            const hint = new St.Label({
                style_class: 'aero7-ime-hint-label',
                text: this._t('ime.singleHint'),
                x_align: Clutter.ActorAlign.START,
            });
            hint.clutter_text.line_wrap = true;
            this._listBox.add_child(hint);
        }

        this._layoutPopup();
    }

    _layoutPopup() {
        if (!this._isOpen || !this._root)
            return;
        const monitor = resolveFlyoutMonitor(this._anchorActor);
        if (!monitor)
            return;

        const metrics = getMonitorMetrics(monitor, this._settings);
        const workArea = getMonitorWorkArea(monitor, this._settings);
        const stageScale = metrics.stageScale || 1;
        const margin = Math.round(8 * stageScale);
        const gap = Math.round(6 * stageScale);

        const popW = Math.min(Math.round(280 * stageScale), Math.max(Math.round(200 * stageScale), workArea.width - margin * 2));
        const maxPopH = Math.min(
            Math.round(380 * stageScale),
            Math.max(Math.round(160 * stageScale), workArea.height - margin * 2 - gap)
        );

        this._root.width = popW;
        const [, natH] = this._root.get_preferred_height(popW);
        const popH = Math.max(Math.round(132 * stageScale), Math.min(maxPopH, Math.ceil(natH)));

        positionFlyoutPopup(this._root, this._glassBackdrop, {
            monitor,
            settings: this._settings,
            anchorActor: this._anchorActor,
            width: popW,
            height: popH,
            edgeMargin: margin,
            bottomGap: gap,
            rightFallbackPad: Math.round(100 * stageScale),
        });
    }

    updateSettings() {
        if (!this._isOpen || this._destroyed)
            return;
        updateFlyoutGlassBackdrop(this._glassBackdrop, this._settings);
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
        this._disconnectEscape?.();
        this._disconnectEscape = null;
        this._listBox = null;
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
        this._disconnectMonitorsChanged?.();
        this._disconnectMonitorsChanged = null;
        for (const [obj, id] of this._ismSignals) {
            try { obj.disconnect(id); } catch (_e) { /* ignore */ }
        }
        this._ismSignals = [];
        this._ism = null;
        this._anchorActor = null;
        this._onBeforeOpen = null;
        this._onStateChanged = null;
    }
}

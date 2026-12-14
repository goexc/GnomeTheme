// Aero7 Glass - Native Windows 7 Frosted Glass Network & Wi-Fi Flyout (VAN)
// Targets GNOME Shell 47-49 (Clutter-17 / Cogl-17 / Mutter 49 / Wayland)
// Async NetworkManager CLI (nmcli) backend with wired/Wi-Fi status, Cairo 5-bar signal meter,
// one-click connect/disconnect, inline WPA password prompt, and Network & Sharing Center launch.

import Cairo from 'gi://cairo';
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {
    clampRectToMonitor,
    getMonitorMetrics,
} from './displayMetrics.js';
import { getThemeLang, t } from './i18n.js';
import {
    connectMonitorsChangedAutoClose,
    connectStageEscapeDismiss,
    createFlyoutGlassBackdrop,
    resolveFlyoutMonitor,
    updateFlyoutGlassBackdrop,
} from './shared/glassFlyoutBase.js';
import {
    ProcessTracker,
    launchAeroApp,
    runAsyncCommand,
} from './shared/processUtils.js';

const QUERY_TIMEOUT_MS = 5000;
const RESCAN_TIMEOUT_MS = 12000;
const ACTION_TIMEOUT_MS = 18000;
const POLL_INTERVAL_MS = 6000;

const NM_BUS_NAME = 'org.freedesktop.NetworkManager';
const NM_OBJ_PATH = '/org/freedesktop/NetworkManager';
const NM_IFACE = 'org.freedesktop.NetworkManager';
const NM_DEVICE_IFACE = 'org.freedesktop.NetworkManager.Device';
const NM_SETTINGS_PATH = '/org/freedesktop/NetworkManager/Settings';
const NM_SETTINGS_IFACE = 'org.freedesktop.NetworkManager.Settings';
const NM_SETTINGS_CONN_IFACE = 'org.freedesktop.NetworkManager.Settings.Connection';
const DBUS_PROPS_IFACE = 'org.freedesktop.DBus.Properties';
const NM_DEVICE_TYPE_WIFI = 2;

const NMCLI_RESERVED_KEYWORDS = new Set([
    'id', 'uuid', 'path', 'filename', 'ap', 'ifname', 'password',
    'wep-key-type', 'bssid', 'name', 'private', 'hidden',
]);

function isValidIfname(device) {
    return typeof device === 'string' &&
        device.length > 0 &&
        device.length <= 15 &&
        !device.startsWith('-') &&
        !/[\s/\0]/.test(device);
}

function isSafeNmcliValue(val) {
    return typeof val === 'string' &&
        val.length > 0 &&
        !val.startsWith('-') &&
        !/[\0\r\n]/.test(val);
}

function isSafeWifiConnectSsidArg(ssid) {
    return isSafeNmcliValue(ssid) && !NMCLI_RESERVED_KEYWORDS.has(ssid.toLowerCase());
}

function splitNmcliTerse(line) {
    const fields = [];
    let cur = '';
    for (let i = 0; i < line.length; i++) {
        const ch = line[i];
        if (ch === '\\' && i + 1 < line.length) {
            cur += line[i + 1];
            i += 1;
        } else if (ch === ':') {
            fields.push(cur);
            cur = '';
        } else {
            cur += ch;
        }
    }
    fields.push(cur);
    return fields;
}

function callNmDbusAsync(
    objectPath,
    ifaceName,
    methodName,
    paramsVariant,
    procTracker,
    timeoutMs = ACTION_TIMEOUT_MS,
    { preserveOnClose = true, cancelable = false } = {}
) {
    return new Promise((resolve) => {
        const cancellable = new Gio.Cancellable();
        let entry = null;
        let settled = false;

        const finish = (result) => {
            if (settled)
                return;
            settled = true;
            if (entry) {
                if (procTracker && typeof procTracker.untrack === 'function') {
                    procTracker.untrack(entry);
                } else {
                    if (entry.timeoutId) {
                        GLib.Source.remove(entry.timeoutId);
                        entry.timeoutId = 0;
                    }
                    procTracker?.delete?.(entry);
                }
            }
            resolve(result);
        };

        entry = { proc: null, cancellable, timeoutId: 0, cancelable: Boolean(cancelable), preserveOnClose: Boolean(preserveOnClose) };
        if (procTracker && typeof procTracker.track === 'function')
            procTracker.track(entry);
        else
            procTracker?.add?.(entry);

        entry.timeoutId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, timeoutMs, () => {
            entry.timeoutId = 0;
            try { cancellable.cancel(); } catch (_e) { /* ignore */ }
            finish({ ok: false, value: null, stderr: 'timeout', cancelled: true });
            return GLib.SOURCE_REMOVE;
        });

        try {
            Gio.DBus.system.call(
                NM_BUS_NAME,
                objectPath,
                ifaceName,
                methodName,
                paramsVariant,
                null,
                Gio.DBusCallFlags.NONE,
                timeoutMs,
                cancellable,
                (conn, res) => {
                    try {
                        const reply = conn.call_finish(res);
                        finish({
                            ok: true,
                            value: reply,
                            stderr: '',
                            cancelled: cancellable.is_cancelled(),
                        });
                    } catch (e) {
                        finish({
                            ok: false,
                            value: null,
                            stderr: String(e),
                            cancelled: cancellable.is_cancelled(),
                        });
                    }
                }
            );
        } catch (e) {
            finish({ ok: false, value: null, stderr: String(e), cancelled: false });
        }
    });
}

/**
 * Async NetworkManager controller backed by nmcli (with zero GI typelib crash risk).
 */
class NetworkController {
    constructor() {
        this._nmcliPath = null;
        this._probed = false;
    }

    _probe() {
        if (this._probed)
            return;
        this._probed = true;
        try { this._nmcliPath = GLib.find_program_in_path('nmcli'); } catch (_e) { this._nmcliPath = null; }
    }

    async getSnapshot(procTracker, { rescan = false } = {}) {
        this._probe();
        if (!this._nmcliPath) {
            return {
                available: false,
                generalState: 'unknown',
                connectivity: 'none',
                wifiEnabled: false,
                hasWifiAdapter: false,
                wiredDevices: [],
                wifiDevices: [],
                wifiNetworks: [],
            };
        }

        const nm = this._nmcliPath;
        const queryOpts = { tracker: procTracker, timeoutMs: QUERY_TIMEOUT_MS };
        const [genRes, devRes, connRes, wifiRes] = await Promise.all([
            runAsyncCommand([nm, '-t', '-f', 'STATE,CONNECTIVITY,WIFI', 'general', 'status'], queryOpts),
            runAsyncCommand([nm, '-t', '-f', 'DEVICE,TYPE,STATE,CONNECTION', 'device', 'status'], queryOpts),
            runAsyncCommand([nm, '-t', '-f', 'NAME,TYPE', 'connection', 'show'], queryOpts),
            runAsyncCommand(
                [nm, '-t', '-f', 'IN-USE,SSID,SIGNAL,SECURITY,DEVICE', 'device', 'wifi', 'list', '--rescan', rescan ? 'yes' : 'no'],
                { tracker: procTracker, timeoutMs: rescan ? RESCAN_TIMEOUT_MS : QUERY_TIMEOUT_MS }
            ),
        ]);

        if (!genRes.ok && !devRes.ok) {
            return {
                available: false,
                generalState: 'unknown',
                connectivity: 'none',
                wifiEnabled: false,
                hasWifiAdapter: false,
                wiredDevices: [],
                wifiDevices: [],
                wifiNetworks: [],
            };
        }

        // 1. General status
        let generalState = 'disconnected';
        let connectivity = 'none';
        let wifiEnabled = false;
        if (genRes.ok) {
            const firstLine = genRes.stdout.split('\n').map((l) => l.trim()).find(Boolean) || '';
            const parts = splitNmcliTerse(firstLine);
            generalState = (parts[0] || 'disconnected').toLowerCase();
            connectivity = (parts[1] || 'none').toLowerCase();
            wifiEnabled = (parts[2] || '').toLowerCase() === 'enabled';
        }

        // 2. Saved Wi-Fi profiles
        const savedWifiProfiles = new Set();
        if (connRes.ok) {
            for (const rawLine of connRes.stdout.split('\n')) {
                const line = rawLine.trim();
                if (!line)
                    continue;
                const [name, type] = splitNmcliTerse(line);
                if (name && type === '802-11-wireless')
                    savedWifiProfiles.add(name);
            }
        }

        // 3. Devices (wired ethernet + wifi)
        const wiredDevices = [];
        const wifiDevices = [];
        if (devRes.ok) {
            for (const rawLine of devRes.stdout.split('\n')) {
                const line = rawLine.trim();
                if (!line)
                    continue;
                const [device, type, stateRaw, connRaw] = splitNmcliTerse(line);
                if (!device)
                    continue;
                const state = (stateRaw || '').toLowerCase();
                const connection = connRaw && connRaw !== '--' ? connRaw : '';
                const connected = state.startsWith('connected');
                const connecting = state.startsWith('connecting');
                const unavailable = state.startsWith('unavailable') || state.startsWith('unmanaged');

                if (type === 'ethernet') {
                    wiredDevices.push({ device, state, connection, connected, connecting, unavailable });
                } else if (type === 'wifi') {
                    wifiDevices.push({ device, state, connection, connected, connecting, unavailable });
                }
            }
        }

        // 4. Deduplicated Wi-Fi networks
        const wifiMap = new Map();
        if (wifiRes.ok && wifiEnabled) {
            for (const rawLine of wifiRes.stdout.split('\n')) {
                const line = rawLine.trim();
                if (!line)
                    continue;
                const [inUseRaw, ssidRaw, sigRaw, secRaw, devRaw] = splitNmcliTerse(line);
                const ssid = (ssidRaw || '').trim();
                if (!ssid)
                    continue;
                const inUse = inUseRaw === '*';
                const signal = Math.max(0, Math.min(100, parseInt(sigRaw || '0', 10) || 0));
                const secClean = (secRaw || '').trim();
                const security = secClean === '--' ? '' : secClean;
                const secured = security.length > 0;
                const device = (devRaw || '').trim();
                const saved = savedWifiProfiles.has(ssid);

                const prev = wifiMap.get(ssid);
                if (!prev) {
                    wifiMap.set(ssid, { ssid, signal, security, secured, inUse, device, saved });
                } else {
                    if (inUse) {
                        prev.inUse = true;
                        if (device)
                            prev.device = device;
                    }
                    if (signal > prev.signal)
                        prev.signal = signal;
                    if (!prev.security && security) {
                        prev.security = security;
                        prev.secured = true;
                    }
                    if (!prev.device && device)
                        prev.device = device;
                }
            }
        }

        const wifiNetworks = [...wifiMap.values()].sort((a, b) => {
            if (a.inUse !== b.inUse)
                return a.inUse ? -1 : 1;
            if (b.signal !== a.signal)
                return b.signal - a.signal;
            return a.ssid.localeCompare(b.ssid);
        });

        return {
            available: true,
            generalState,
            connectivity,
            wifiEnabled,
            hasWifiAdapter: wifiDevices.length > 0,
            wiredDevices,
            wifiDevices,
            wifiNetworks,
        };
    }

    async connectWired(procTracker, device) {
        this._probe();
        if (!this._nmcliPath)
            return { ok: false, stderr: 'nmcli unavailable', cancelled: false };
        if (!isValidIfname(device))
            return { ok: false, stderr: 'invalid device name', cancelled: false };
        return runAsyncCommand(
            [this._nmcliPath, 'device', 'connect', device],
            { tracker: procTracker, timeoutMs: ACTION_TIMEOUT_MS, cancelable: false, preserveOnClose: true }
        );
    }

    async disconnectDevice(procTracker, device) {
        this._probe();
        if (!this._nmcliPath)
            return { ok: false, stderr: 'nmcli unavailable', cancelled: false };
        if (!isValidIfname(device))
            return { ok: false, stderr: 'invalid device name', cancelled: false };
        return runAsyncCommand(
            [this._nmcliPath, 'device', 'disconnect', device],
            { tracker: procTracker, timeoutMs: ACTION_TIMEOUT_MS, cancelable: false, preserveOnClose: true }
        );
    }

    async setWifiRadio(procTracker, enabled) {
        this._probe();
        if (!this._nmcliPath)
            return { ok: false, stderr: 'nmcli unavailable', cancelled: false };
        return runAsyncCommand(
            [this._nmcliPath, 'radio', 'wifi', enabled ? 'on' : 'off'],
            { tracker: procTracker, timeoutMs: QUERY_TIMEOUT_MS, cancelable: false, preserveOnClose: true }
        );
    }

    async _resolveWifiDevicePath(activeProcs, preferredIfname) {
        if (isValidIfname(preferredIfname)) {
            const byIface = await callNmDbusAsync(
                NM_OBJ_PATH,
                NM_IFACE,
                'GetDeviceByIpIface',
                new GLib.Variant('(s)', [preferredIfname]),
                activeProcs,
                QUERY_TIMEOUT_MS
            );
            if (byIface.ok && byIface.value) {
                const [devPath] = byIface.value.deep_unpack();
                if (typeof devPath === 'string' && devPath.startsWith('/') && devPath !== '/')
                    return devPath;
            }
        }

        const devsRes = await callNmDbusAsync(
            NM_OBJ_PATH,
            NM_IFACE,
            'GetDevices',
            null,
            activeProcs,
            QUERY_TIMEOUT_MS
        );
        if (!devsRes.ok || !devsRes.value)
            return null;

        const [devicePaths] = devsRes.value.deep_unpack();
        let firstWifiPath = null;
        for (const devPath of devicePaths) {
            if (typeof devPath !== 'string' || !devPath.startsWith('/'))
                continue;
            const typeRes = await callNmDbusAsync(
                devPath,
                DBUS_PROPS_IFACE,
                'Get',
                new GLib.Variant('(ss)', [NM_DEVICE_IFACE, 'DeviceType']),
                activeProcs,
                QUERY_TIMEOUT_MS
            );
            if (!typeRes.ok || !typeRes.value)
                continue;
            const [typeVar] = typeRes.value.deep_unpack();
            const devType = typeVar?.deep_unpack ? typeVar.deep_unpack() : typeVar;
            if (devType !== NM_DEVICE_TYPE_WIFI)
                continue;

            if (!firstWifiPath)
                firstWifiPath = devPath;

            if (!isValidIfname(preferredIfname))
                return devPath;

            const ifaceRes = await callNmDbusAsync(
                devPath,
                DBUS_PROPS_IFACE,
                'Get',
                new GLib.Variant('(ss)', [NM_DEVICE_IFACE, 'Interface']),
                activeProcs,
                QUERY_TIMEOUT_MS
            );
            if (ifaceRes.ok && ifaceRes.value) {
                const [ifaceVar] = ifaceRes.value.deep_unpack();
                const ifaceName = ifaceVar?.deep_unpack ? ifaceVar.deep_unpack() : ifaceVar;
                if (ifaceName === preferredIfname)
                    return devPath;
            }
        }
        return firstWifiPath;
    }

    async _findSavedWifiConnectionPath(activeProcs, ssid) {
        const listRes = await callNmDbusAsync(
            NM_SETTINGS_PATH,
            NM_SETTINGS_IFACE,
            'ListConnections',
            null,
            activeProcs,
            QUERY_TIMEOUT_MS
        );
        if (!listRes.ok || !listRes.value)
            return null;

        const [connPaths] = listRes.value.deep_unpack();
        const decoder = new TextDecoder('utf-8');
        for (const connPath of connPaths) {
            if (typeof connPath !== 'string' || !connPath.startsWith('/'))
                continue;
            const settingsRes = await callNmDbusAsync(
                connPath,
                NM_SETTINGS_CONN_IFACE,
                'GetSettings',
                null,
                activeProcs,
                QUERY_TIMEOUT_MS
            );
            if (!settingsRes.ok || !settingsRes.value)
                continue;
            const [outer] = settingsRes.value.deep_unpack();
            const connSec = outer?.connection;
            const connType = connSec?.type?.deep_unpack?.();
            if (connType !== '802-11-wireless')
                continue;
            const connId = connSec?.id?.deep_unpack?.();
            if (connId === ssid)
                return connPath;
            const rawSsid = outer?.['802-11-wireless']?.ssid?.deep_unpack?.();
            if (rawSsid && rawSsid.length > 0) {
                try {
                    if (decoder.decode(Uint8Array.from(rawSsid)) === ssid)
                        return connPath;
                } catch (_e) {
                    // Ignore malformed non-UTF-8 SSID profile
                }
            }
        }
        return null;
    }

    async _connectWifiDbus(activeProcs, network, password) {
        const devPath = await this._resolveWifiDevicePath(activeProcs, network.device);
        if (!devPath)
            return { ok: false, stderr: 'No Wi-Fi device found on NetworkManager D-Bus', cancelled: false };

        if (password === null && network.saved) {
            const connPath = await this._findSavedWifiConnectionPath(activeProcs, network.ssid);
            if (connPath) {
                const actRes = await callNmDbusAsync(
                    NM_OBJ_PATH,
                    NM_IFACE,
                    'ActivateConnection',
                    new GLib.Variant('(ooo)', [connPath, devPath, '/']),
                    activeProcs,
                    ACTION_TIMEOUT_MS
                );
                if (actRes.ok || actRes.cancelled)
                    return actRes;
            }
        }

        const ssidBytes = Array.from(new TextEncoder().encode(network.ssid));
        const connDict = {
            'connection': {
                'id': GLib.Variant.new_string(network.ssid),
                'type': GLib.Variant.new_string('802-11-wireless'),
                'uuid': GLib.Variant.new_string(GLib.uuid_string_random()),
            },
            '802-11-wireless': {
                'ssid': new GLib.Variant('ay', ssidBytes),
                'mode': GLib.Variant.new_string('infrastructure'),
            },
        };

        if (password !== null) {
            const secUpper = (network.security || '').toUpperCase();
            if (secUpper.includes('WEP') && !secUpper.includes('WPA') && !secUpper.includes('SAE')) {
                connDict['802-11-wireless-security'] = {
                    'key-mgmt': GLib.Variant.new_string('none'),
                    'wep-key0': GLib.Variant.new_string(password),
                };
            } else if ((secUpper.includes('WPA3') || secUpper.includes('SAE')) &&
                !secUpper.includes('WPA1') && !secUpper.includes('WPA2')) {
                connDict['802-11-wireless-security'] = {
                    'key-mgmt': GLib.Variant.new_string('sae'),
                    'psk': GLib.Variant.new_string(password),
                };
            } else {
                connDict['802-11-wireless-security'] = {
                    'key-mgmt': GLib.Variant.new_string('wpa-psk'),
                    'psk': GLib.Variant.new_string(password),
                };
            }
        }

        return callNmDbusAsync(
            NM_OBJ_PATH,
            NM_IFACE,
            'AddAndActivateConnection',
            new GLib.Variant('(a{sa{sv}}oo)', [connDict, devPath, '/']),
            activeProcs,
            ACTION_TIMEOUT_MS
        );
    }

    async connectWifi(activeProcs, network, password = null) {
        if (!network?.ssid || typeof network.ssid !== 'string')
            return { ok: false, stderr: 'invalid ssid', cancelled: false };

        // Passworded connections strictly use NetworkManager D-Bus so secrets never enter /proc/<pid>/cmdline
        if (password !== null) {
            if (typeof password !== 'string')
                return { ok: false, stderr: 'invalid password', cancelled: false };
            return this._connectWifiDbus(activeProcs, network, password);
        }

        // Passwordless / saved connections also prefer D-Bus (immune to SSID/ifname argument injection)
        const dbusRes = await this._connectWifiDbus(activeProcs, network, null);
        if (dbusRes.ok || dbusRes.cancelled)
            return dbusRes;

        this._probe();
        if (!this._nmcliPath)
            return dbusRes;

        const mutateOpts = { tracker: activeProcs, timeoutMs: ACTION_TIMEOUT_MS, cancelable: false, preserveOnClose: true };
        if (network.saved && isSafeNmcliValue(network.ssid)) {
            const upArgv = [this._nmcliPath, 'connection', 'up', 'id', network.ssid];
            if (isValidIfname(network.device))
                upArgv.push('ifname', network.device);
            const upRes = await runAsyncCommand(upArgv, mutateOpts);
            if (upRes.ok || upRes.cancelled)
                return upRes;
        }

        if (isSafeWifiConnectSsidArg(network.ssid)) {
            const argv = [this._nmcliPath, 'device', 'wifi', 'connect', network.ssid];
            if (isValidIfname(network.device))
                argv.push('ifname', network.device);
            return runAsyncCommand(argv, mutateOpts);
        }

        return dbusRes;
    }
}

/**
 * Launch Aero7 Control Panel directly to Network and Sharing Center (with graceful fallback).
 */
export function launchNetworkAndSharingCenter() {
    if (!launchAeroApp('aero7-control-panel', null, null, ['network']))
        launchAeroApp(null, 'org.aero7.ControlPanel.desktop', 'gnome-control-center network');
}

/**
 * Authentic Windows 7 5-Bar Green Cairo Signal Strength Meter.
 */
function createSignalBarsActor(signalPct) {
    const pct = Math.max(0, Math.min(100, Number(signalPct) || 0));
    const litBars = pct >= 85 ? 5 : pct >= 68 ? 4 : pct >= 48 ? 3 : pct >= 25 ? 2 : pct > 0 ? 1 : 0;

    const area = new St.DrawingArea({
        style_class: 'aero7-net-signal-bars',
        width: 24,
        height: 16,
        y_align: Clutter.ActorAlign.CENTER,
    });
    area.connect('repaint', (a) => {
        const cr = a.get_context();
        const [, h] = a.get_surface_size();
        cr.setOperator(Cairo.Operator.CLEAR);
        cr.paint();
        cr.setOperator(Cairo.Operator.OVER);

        const heights = [4, 6, 9, 12, 15];
        const barW = 3;
        const gap = 2;
        const baseY = h - 1;

        for (let i = 0; i < 5; i++) {
            const bh = heights[i];
            const bx = 1 + i * (barW + gap);
            const by = baseY - bh;
            const active = i < litBars;

            if (active) {
                const g = new Cairo.LinearGradient(bx, by, bx, baseY);
                g.addColorStopRGB(0, 0.36, 0.84, 0.42);
                g.addColorStopRGB(1, 0.17, 0.64, 0.24);
                cr.setSource(g);
                cr.rectangle(bx, by, barW, bh);
                cr.fill();

                cr.setSourceRGBA(0.11, 0.45, 0.16, 0.90);
                cr.setLineWidth(0.8);
                cr.rectangle(bx + 0.4, by + 0.4, barW - 0.8, bh - 0.8);
                cr.stroke();
            } else {
                cr.setSourceRGBA(0.79, 0.84, 0.89, 0.95);
                cr.rectangle(bx, by, barW, bh);
                cr.fill();

                cr.setSourceRGBA(0.62, 0.68, 0.75, 0.85);
                cr.setLineWidth(0.8);
                cr.rectangle(bx + 0.4, by + 0.4, barW - 0.8, bh - 0.8);
                cr.stroke();
            }
        }
        cr.$dispose();
    });
    return area;
}

/**
 * Windows 7 Aero Glass Network & Wi-Fi Flyout.
 */
export class AeroNetworkFlyout {
    constructor(settings, callbacks = {}) {
        this._settings = settings;
        this._onBeforeOpen = callbacks.onBeforeOpen || null;
        this._onStateChanged = callbacks.onStateChanged || null;
        this._net = new NetworkController();

        this._isOpen = false;
        this._destroyed = false;
        this._openToken = 0;
        this._anchorActor = null;
        this._activeMonitor = null;
        this._lastLang = null;

        this._layer = null;
        this._overlay = null;
        this._root = null;
        this._glassBackdrop = null;
        this._disconnectEscape = null;
        this._pwdGrab = null;
        this._pollTimerId = 0;
        this._procTracker = new ProcessTracker();

        this._snapshot = null;
        this._busyText = null;
        this._errorText = null;
        this._selectedSsid = null;
        this._passwordSsid = null;
        this._pendingFocusEntry = null;

        // UI refs
        this._summaryLabel = null;
        this._wifiToggleBtn = null;
        this._refreshBtn = null;
        this._statusBanner = null;
        this._listBox = null;
        this._scrollView = null;

        this._disconnectMonitorsChanged = connectMonitorsChangedAutoClose(() => {
            if (this._isOpen)
                this.close();
        });
    }

    _emitStateFromSnapshot(snap) {
        if (!snap || !this._onStateChanged || this._destroyed)
            return;
        const wiredUp = snap.wiredDevices.some((d) => d.connected);
        const wifiUp = snap.wifiDevices.some((d) => d.connected);
        const activeWifi = snap.wifiNetworks.find((n) => n.inUse);
        this._onStateChanged({
            available: snap.available,
            connected: wiredUp || wifiUp,
            wired: wiredUp,
            wifi: wifiUp,
            signal: activeWifi ? activeWifi.signal : 0,
        });
    }

    syncInitialState() {
        if (this._destroyed)
            return;
        this._net.getSnapshot(this._procTracker, { rescan: false }).then((snap) => {
            if (this._destroyed || !snap)
                return;
            this._snapshot = snap;
            this._emitStateFromSnapshot(snap);
        }).catch(() => { /* ignore */ });
    }

    get isOpen() {
        return this._isOpen;
    }

    _t(key, vars = null) {
        return t(getThemeLang(this._settings), key, vars);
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
        this._activeMonitor = monitor;
        this._lastLang = getThemeLang(this._settings);
        this._busyText = this._t('net.loading');
        this._errorText = null;
        this._selectedSsid = null;
        this._passwordSsid = null;
        this._pendingFocusEntry = null;
        const token = ++this._openToken;

        const barH = getMonitorMetrics(monitor, this._settings).taskbarHeight;
        const layerH = Math.max(1, monitor.height - barH);

        // Wrapper layer sits above taskbar so non-modal clicks reach taskbar icons,
        // and acts as clean modal root ONLY when an inline Wi-Fi password box is open.
        this._layer = new St.Widget({
            x: monitor.x,
            y: monitor.y,
            width: monitor.width,
            height: layerH,
            reactive: false,
        });

        this._overlay = new St.Widget({
            x: 0,
            y: 0,
            width: monitor.width,
            height: layerH,
            reactive: true,
        });
        this._overlay.connect('button-press-event', () => {
            this.close();
            return Clutter.EVENT_STOP;
        });
        this._layer.add_child(this._overlay);

        this._root = new St.Widget({
            style_class: 'aero7-quick-popup-root aero7-net-popup-root',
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
            style_class: 'aero7-net-flyout-frame',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
        });

        const body = new St.BoxLayout({
            style_class: 'aero7-net-flyout-body',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
        });

        // === TOP HEADER BAR ===
        const header = new St.BoxLayout({
            style_class: 'aero7-net-header',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });

        const titleCol = new St.BoxLayout({
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
        });
        titleCol.add_child(new St.Label({
            style_class: 'aero7-net-title',
            text: this._t('net.title'),
            x_align: Clutter.ActorAlign.START,
        }));
        this._summaryLabel = new St.Label({
            style_class: 'aero7-net-summary',
            text: this._t('net.loading'),
            x_align: Clutter.ActorAlign.START,
        });
        this._summaryLabel.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        titleCol.add_child(this._summaryLabel);
        header.add_child(titleCol);

        const toolRow = new St.BoxLayout({
            style_class: 'aero7-net-tools',
            orientation: Clutter.Orientation.HORIZONTAL,
            y_align: Clutter.ActorAlign.CENTER,
        });

        this._wifiToggleBtn = new St.Button({
            style_class: 'aero7-net-wifi-pill',
            label: this._t('net.wifiOn'),
            visible: false,
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._wifiToggleBtn.connect('clicked', () => this._onToggleWifiRadio());
        toolRow.add_child(this._wifiToggleBtn);

        this._refreshBtn = new St.Button({
            style_class: 'aero7-flyout-icon-tool-btn',
            child: new St.Icon({ icon_name: 'view-refresh-symbolic', icon_size: 14 }),
            accessible_name: this._t('net.refresh'),
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._refreshBtn.connect('clicked', () => this._refreshSnapshot(this._openToken, { rescan: true }));
        toolRow.add_child(this._refreshBtn);

        header.add_child(toolRow);
        body.add_child(header);

        // === INLINE STATUS / ERROR BANNER ===
        this._statusBanner = new St.Label({
            style_class: 'aero7-flyout-status-banner',
            text: this._busyText,
            x_expand: true,
            x_align: Clutter.ActorAlign.START,
            visible: true,
        });
        this._statusBanner.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        body.add_child(this._statusBanner);

        // === SCROLLABLE NETWORK CONNECTIONS LIST ===
        this._scrollView = new St.ScrollView({
            style_class: 'aero7-net-scroll',
            x_expand: true,
            y_expand: true,
            overlay_scrollbars: true,
            hscrollbar_policy: St.PolicyType.NEVER,
            vscrollbar_policy: St.PolicyType.AUTOMATIC,
        });
        this._listBox = new St.BoxLayout({
            style_class: 'aero7-net-list',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
        });
        this._scrollView.set_child(this._listBox);
        body.add_child(this._scrollView);

        // === BOTTOM WIN7 FOOTER: OPEN NETWORK AND SHARING CENTER ===
        const footer = new St.BoxLayout({
            style_class: 'aero7-flyout-footer',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });
        const centerBtn = new St.Button({
            style_class: 'aero7-flyout-link-btn',
            label: this._t('net.openCenter'),
            x_expand: true,
            x_align: Clutter.ActorAlign.START,
        });
        centerBtn.connect('clicked', () => {
            this.close();
            launchNetworkAndSharingCenter();
        });
        footer.add_child(centerBtn);
        body.add_child(footer);

        frame.add_child(body);
        this._root.add_child(frame);
        this._layer.add_child(this._root);
        Main.uiGroup.add_child(this._layer);

        this._layoutPopup();

        this._root.opacity = 0;
        this._root.translation_y = 8;
        this._root.ease({
            opacity: 255,
            translation_y: 0,
            duration: 130,
            mode: Clutter.AnimationMode.EASE_OUT_QUAD,
        });

        this._disconnectEscape = connectStageEscapeDismiss(() => {
            if (this._passwordSsid) {
                this._passwordSsid = null;
                this._releasePasswordGrab();
                this._renderSnapshot();
                return;
            }
            this.close();
        });

        this._refreshSnapshot(token, { rescan: false });
        this._startPollTimer();
    }

    _acquirePasswordGrab() {
        this._releasePasswordGrab();
        if (!this._layer || this._destroyed)
            return;
        try {
            this._pwdGrab = Main.pushModal(this._layer, { actionMode: Shell.ActionMode.POPUP });
        } catch (_e) {
            this._pwdGrab = null;
        }
    }

    _releasePasswordGrab() {
        if (this._pwdGrab) {
            try { Main.popModal(this._pwdGrab); } catch (_e) { /* ignore */ }
            this._pwdGrab = null;
        }
    }

    _layoutPopup() {
        if (!this._root || !this._layer)
            return;
        const monitor = resolveFlyoutMonitor(this._anchorActor, this._activeMonitor);
        if (!monitor)
            return;
        const metrics = getMonitorMetrics(monitor, this._settings);
        const barH = metrics.taskbarHeight;
        const layerH = Math.max(1, monitor.height - barH);

        this._layer.set_position(monitor.x, monitor.y);
        this._layer.set_size(monitor.width, layerH);
        if (this._overlay)
            this._overlay.set_size(monitor.width, layerH);

        const baseW = metrics.flyouts?.networkWidth || metrics.toStage(Math.round(290 * metrics.density));
        const baseH = metrics.flyouts?.networkHeight || metrics.toStage(Math.round(370 * metrics.density));
        const popW = Math.min(monitor.width - 24, baseW);
        const wifiCount = this._snapshot?.wifiNetworks?.length || 0;
        const wiredCount = this._snapshot?.wiredDevices?.length || 0;
        const estRows = Math.max(2, Math.min(7, wiredCount + wifiCount + 1));
        const minH = metrics.toStage(Math.round(230 * metrics.density));
        const rowH = metrics.toStage(Math.round(40 * metrics.density));
        const headerFooterH = metrics.toStage(Math.round(145 * metrics.density));
        const desiredH = Math.min(baseH, Math.max(minH, headerFooterH + estRows * rowH));
        const popH = Math.min(layerH - 16, desiredH);

        let rawStageX = monitor.x + monitor.width - popW - 10;
        if (this._anchorActor && this._anchorActor.get_stage?.()) {
            const [ax] = this._anchorActor.get_transformed_position();
            const [aw] = this._anchorActor.get_transformed_size();
            if (Number.isFinite(ax) && Number.isFinite(aw))
                rawStageX = Math.round(ax + aw / 2 - popW / 2);
        }
        const clamped = clampRectToMonitor(
            rawStageX,
            monitor.y + monitor.height - barH - popH - 6,
            popW,
            popH,
            monitor,
            { top: 0, right: 0, bottom: barH + 6, left: 0 },
            8
        );

        this._root.set_size(clamped.width, clamped.height);
        if (this._glassBackdrop?.actor)
            this._glassBackdrop.actor.set_size(clamped.width, clamped.height);
        this._root.set_position(clamped.x - monitor.x, clamped.y - monitor.y);
    }

    _updateBanner() {
        if (!this._statusBanner)
            return;
        if (this._errorText) {
            this._statusBanner.text = this._errorText;
            this._statusBanner.add_style_class_name('error');
            this._statusBanner.visible = true;
        } else if (this._busyText) {
            this._statusBanner.text = this._busyText;
            this._statusBanner.remove_style_class_name('error');
            this._statusBanner.visible = true;
        } else {
            this._statusBanner.remove_style_class_name('error');
            this._statusBanner.visible = false;
        }
    }

    _connectivityText(snap) {
        if (!snap || !snap.available)
            return this._t('net.unavailable');
        const anyConnected = snap.wiredDevices.some((d) => d.connected)
            || snap.wifiDevices.some((d) => d.connected);
        if (!anyConnected)
            return this._t('net.notConnected');
        if (snap.connectivity === 'full')
            return this._t('net.internetAccess');
        return this._t('net.localAccess');
    }

    _renderSnapshot() {
        if (!this._listBox || this._destroyed)
            return;

        this._updateBanner();

        const snap = this._snapshot;
        if (!snap)
            return;

        if (this._summaryLabel)
            this._summaryLabel.text = this._connectivityText(snap);

        if (this._wifiToggleBtn) {
            this._wifiToggleBtn.visible = snap.available && snap.hasWifiAdapter;
            this._wifiToggleBtn.label = this._t(snap.wifiEnabled ? 'net.wifiOn' : 'net.wifiOff');
            if (snap.wifiEnabled)
                this._wifiToggleBtn.add_style_class_name('active');
            else
                this._wifiToggleBtn.remove_style_class_name('active');
        }

        this._emitStateFromSnapshot(snap);

        // Preserve modal focus if user is actively typing a Wi-Fi password
        if (this._passwordSsid && !snap.wifiNetworks.some((n) => n.ssid === this._passwordSsid)) {
            this._passwordSsid = null;
            this._releasePasswordGrab();
        }

        for (const child of this._listBox.get_children())
            child.destroy();
        this._pendingFocusEntry = null;

        if (!snap.available) {
            this._listBox.add_child(new St.Label({
                style_class: 'aero7-net-empty-note',
                text: this._t('net.unavailable'),
                x_expand: true,
            }));
            this._layoutPopup();
            return;
        }

        const activeWired = snap.wiredDevices.filter((d) => d.connected);
        const activeWifi = snap.wifiNetworks.filter((n) => n.inUse);
        const activeWifiDevs = snap.wifiDevices.filter((d) => d.connected);

        // === SECTION 1: CURRENTLY CONNECTED ===
        if (activeWired.length > 0 || activeWifi.length > 0 || activeWifiDevs.length > 0) {
            this._listBox.add_child(new St.Label({
                style_class: 'aero7-net-section-title',
                text: this._t('net.currentlyConnected'),
                x_align: Clutter.ActorAlign.START,
            }));

            for (const dev of activeWired)
                this._listBox.add_child(this._buildWiredRow(dev, true));

            if (activeWifi.length > 0) {
                for (const net of activeWifi)
                    this._listBox.add_child(this._buildWifiRow(net));
            } else {
                for (const dev of activeWifiDevs) {
                    this._listBox.add_child(this._buildWifiRow({
                        ssid: dev.connection || dev.device,
                        signal: 80,
                        security: '',
                        secured: false,
                        inUse: true,
                        device: dev.device,
                        saved: true,
                    }));
                }
            }
        }

        // === SECTION 2: DISCONNECTED / AVAILABLE WIRED INTERFACES ===
        const inactiveWired = snap.wiredDevices.filter((d) => !d.connected);
        if (inactiveWired.length > 0) {
            this._listBox.add_child(new St.Label({
                style_class: 'aero7-net-section-title',
                text: this._t('net.wiredSection'),
                x_align: Clutter.ActorAlign.START,
            }));
            for (const dev of inactiveWired)
                this._listBox.add_child(this._buildWiredRow(dev, false));
        }

        // === SECTION 3: WIRELESS NETWORK CONNECTION ===
        this._listBox.add_child(new St.Label({
            style_class: 'aero7-net-section-title',
            text: this._t('net.wifiSection'),
            x_align: Clutter.ActorAlign.START,
        }));

        if (!snap.hasWifiAdapter) {
            this._listBox.add_child(new St.Label({
                style_class: 'aero7-net-empty-note',
                text: this._t('net.noWifiAdapter'),
                x_expand: true,
            }));
        } else if (!snap.wifiEnabled) {
            this._listBox.add_child(new St.Label({
                style_class: 'aero7-net-empty-note',
                text: this._t('net.wifiDisabled'),
                x_expand: true,
            }));
        } else {
            const availWifi = snap.wifiNetworks.filter((n) => !n.inUse);
            if (availWifi.length === 0 && activeWifi.length === 0) {
                this._listBox.add_child(new St.Label({
                    style_class: 'aero7-net-empty-note',
                    text: this._t('net.noWifiNetworks'),
                    x_expand: true,
                }));
            } else if (availWifi.length === 0) {
                // Only currently-connected Wi-Fi is visible; no redundant empty message needed
            } else {
                for (const net of availWifi)
                    this._listBox.add_child(this._buildWifiRow(net));
            }
        }

        this._layoutPopup();

        if (this._pendingFocusEntry) {
            const focusTarget = this._pendingFocusEntry;
            this._pendingFocusEntry = null;
            this._acquirePasswordGrab();
            try { focusTarget.grab_key_focus(); } catch (_e) { /* ignore */ }
        }
    }

    _buildWiredRow(dev, isConnected) {
        const card = new St.BoxLayout({
            style_class: `aero7-net-row${isConnected ? ' connected' : ''}`,
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });

        card.add_child(new St.Icon({
            icon_name: isConnected ? 'network-wired-symbolic' : 'network-wired-disconnected-symbolic',
            icon_size: 20,
            style_class: 'aero7-net-row-icon',
            y_align: Clutter.ActorAlign.CENTER,
        }));

        const info = new St.BoxLayout({
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_align: Clutter.ActorAlign.CENTER,
        });
        const title = new St.Label({
            style_class: 'aero7-net-row-title',
            text: dev.connection || `${this._t('net.wiredFallback')} (${dev.device})`,
            x_align: Clutter.ActorAlign.START,
        });
        title.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        info.add_child(title);

        let subText;
        if (isConnected)
            subText = `${this._connectivityText(this._snapshot)} · ${dev.device}`;
        else if (dev.unavailable)
            subText = `${this._t('net.cableUnplugged')} · ${dev.device}`;
        else if (dev.connecting)
            subText = this._t('net.connecting');
        else
            subText = `${this._t('net.notConnected')} · ${dev.device}`;

        const sub = new St.Label({
            style_class: 'aero7-net-row-sub',
            text: subText,
            x_align: Clutter.ActorAlign.START,
        });
        sub.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        info.add_child(sub);
        card.add_child(info);

        if (isConnected) {
            const btn = new St.Button({
                style_class: 'aero7-net-action-btn',
                label: this._t('net.disconnect'),
                y_align: Clutter.ActorAlign.CENTER,
            });
            btn.connect('clicked', () => this._onDisconnectDevice(dev.device, dev.connection || dev.device));
            card.add_child(btn);
        } else if (!dev.unavailable) {
            const btn = new St.Button({
                style_class: 'aero7-net-action-btn primary',
                label: this._t('net.connect'),
                y_align: Clutter.ActorAlign.CENTER,
            });
            btn.connect('clicked', () => this._onConnectWired(dev.device));
            card.add_child(btn);
        }

        return card;
    }

    _buildWifiRow(net) {
        const isSelected = this._selectedSsid === net.ssid || this._passwordSsid === net.ssid;
        const container = new St.BoxLayout({
            style_class: `aero7-net-row-wrap${net.inUse ? ' connected' : ''}${isSelected ? ' selected' : ''}`,
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
        });

        const topRow = new St.BoxLayout({
            style_class: 'aero7-net-row-main',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });

        const selectContent = new St.BoxLayout({
            style_class: 'aero7-net-row-select-content',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });
        selectContent.add_child(createSignalBarsActor(net.signal));

        const info = new St.BoxLayout({
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_align: Clutter.ActorAlign.CENTER,
        });

        const titleRow = new St.BoxLayout({
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });
        const ssidLabel = new St.Label({
            style_class: 'aero7-net-row-title',
            text: net.ssid,
            x_expand: true,
            x_align: Clutter.ActorAlign.START,
        });
        ssidLabel.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        titleRow.add_child(ssidLabel);

        if (net.secured) {
            titleRow.add_child(new St.Icon({
                icon_name: 'network-wireless-encrypted-symbolic',
                icon_size: 12,
                style_class: 'aero7-net-lock-icon',
                y_align: Clutter.ActorAlign.CENTER,
            }));
        }
        info.add_child(titleRow);

        const secDesc = net.secured
            ? this._t('net.secured', { sec: net.security })
            : this._t('net.openSecurity');
        const sigDesc = this._t('net.signal', { pct: net.signal });
        const subText = net.inUse
            ? `${this._t('net.connected')} · ${sigDesc}`
            : `${secDesc} · ${sigDesc}`;
        const subLabel = new St.Label({
            style_class: 'aero7-net-row-sub',
            text: subText,
            x_align: Clutter.ActorAlign.START,
        });
        subLabel.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        info.add_child(subLabel);
        selectContent.add_child(info);

        const selectBtn = new St.Button({
            style_class: 'aero7-net-row-select-btn',
            child: selectContent,
            x_expand: true,
            x_align: Clutter.ActorAlign.FILL,
        });
        selectBtn.connect('clicked', () => {
            if (this._selectedSsid !== net.ssid) {
                this._selectedSsid = net.ssid;
                if (this._passwordSsid && this._passwordSsid !== net.ssid) {
                    this._passwordSsid = null;
                    this._releasePasswordGrab();
                }
                this._renderSnapshot();
            }
        });
        topRow.add_child(selectBtn);

        const actionBtn = new St.Button({
            style_class: `aero7-net-action-btn${net.inUse ? '' : ' primary'}`,
            label: this._t(net.inUse ? 'net.disconnect' : 'net.connect'),
            y_align: Clutter.ActorAlign.CENTER,
        });
        actionBtn.connect('clicked', () => {
            if (net.inUse)
                this._onDisconnectWifi(net);
            else
                this._onRequestConnectWifi(net);
        });
        topRow.add_child(actionBtn);

        container.add_child(topRow);

        // Inline Win7 Wi-Fi security key prompt for unsaved secured networks
        if (this._passwordSsid === net.ssid && !net.inUse) {
            const pwdBox = new St.BoxLayout({
                style_class: 'aero7-net-pwd-box',
                orientation: Clutter.Orientation.VERTICAL,
                x_expand: true,
            });

            const entry = new St.Entry({
                style_class: 'aero7-net-pwd-entry',
                hint_text: this._t('net.passwordHint'),
                can_focus: true,
                x_expand: true,
            });
            entry.clutter_text.set_password_char('\u25CF');
            pwdBox.add_child(entry);

            const btnRow = new St.BoxLayout({
                style_class: 'aero7-net-pwd-actions',
                orientation: Clutter.Orientation.HORIZONTAL,
                x_align: Clutter.ActorAlign.END,
            });

            const cancelBtn = new St.Button({
                style_class: 'aero7-net-action-btn',
                label: this._t('net.cancel'),
            });
            cancelBtn.connect('clicked', () => {
                this._passwordSsid = null;
                this._releasePasswordGrab();
                this._renderSnapshot();
            });

            const submit = () => {
                const pwd = entry.get_text();
                if (!pwd)
                    return;
                this._passwordSsid = null;
                this._releasePasswordGrab();
                this._onExecuteWifiConnect(net, pwd);
            };

            const okBtn = new St.Button({
                style_class: 'aero7-net-action-btn primary',
                label: this._t('net.connect'),
            });
            okBtn.connect('clicked', submit);
            entry.clutter_text.connect('activate', submit);

            btnRow.add_child(cancelBtn);
            btnRow.add_child(okBtn);
            pwdBox.add_child(btnRow);
            container.add_child(pwdBox);

            // Defer focus grab until container is attached to stage in _renderSnapshot()
            this._pendingFocusEntry = entry;
        }

        return container;
    }

    _onRequestConnectWifi(net) {
        this._selectedSsid = net.ssid;
        this._errorText = null;
        if (net.secured && !net.saved) {
            this._passwordSsid = net.ssid;
            this._renderSnapshot();
            return;
        }
        this._passwordSsid = null;
        this._releasePasswordGrab();
        this._onExecuteWifiConnect(net, null);
    }

    async _onExecuteWifiConnect(net, password) {
        const token = this._openToken;
        this._busyText = this._t('net.connecting');
        this._errorText = null;
        this._updateBanner();

        const res = await this._net.connectWifi(this._procTracker, net, password);
        if (this._destroyed || !this._isOpen || token !== this._openToken)
            return;

        this._busyText = null;
        if (!res.ok && !res.cancelled) {
            this._errorText = this._t('net.connectFailed', { name: net.ssid });
            // If saved profile failed due to missing/expired secrets, offer inline password prompt
            if (net.secured && password === null)
                this._passwordSsid = net.ssid;
        }
        await this._refreshSnapshot(token, { rescan: false, preserveError: !res.ok });
    }

    async _onDisconnectWifi(net) {
        const device = net.device || this._snapshot?.wifiDevices?.find((d) => d.connected)?.device;
        if (!device)
            return;
        await this._onDisconnectDevice(device, net.ssid);
    }

    async _onConnectWired(device) {
        const token = this._openToken;
        this._busyText = this._t('net.connecting');
        this._errorText = null;
        this._updateBanner();

        const res = await this._net.connectWired(this._procTracker, device);
        if (this._destroyed || !this._isOpen || token !== this._openToken)
            return;

        this._busyText = null;
        if (!res.ok && !res.cancelled)
            this._errorText = this._t('net.connectFailed', { name: device });
        await this._refreshSnapshot(token, { rescan: false, preserveError: !res.ok });
    }

    async _onDisconnectDevice(device, displayName) {
        const token = this._openToken;
        this._busyText = this._t('net.disconnecting');
        this._errorText = null;
        this._updateBanner();

        const res = await this._net.disconnectDevice(this._procTracker, device);
        if (this._destroyed || !this._isOpen || token !== this._openToken)
            return;

        this._busyText = null;
        if (!res.ok && !res.cancelled)
            this._errorText = this._t('net.connectFailed', { name: displayName });
        await this._refreshSnapshot(token, { rescan: false, preserveError: !res.ok });
    }

    async _onToggleWifiRadio() {
        if (!this._snapshot?.hasWifiAdapter)
            return;
        const token = this._openToken;
        const nextEnabled = !this._snapshot.wifiEnabled;
        this._passwordSsid = null;
        this._releasePasswordGrab();
        this._busyText = this._t('net.scanning');
        this._errorText = null;
        this._updateBanner();

        await this._net.setWifiRadio(this._procTracker, nextEnabled);
        if (this._destroyed || !this._isOpen || token !== this._openToken)
            return;
        await this._refreshSnapshot(token, { rescan: nextEnabled });
    }

    async _refreshSnapshot(token, { rescan = false, preserveError = false } = {}) {
        if (rescan) {
            this._busyText = this._t('net.scanning');
            if (!preserveError)
                this._errorText = null;
            this._updateBanner();
        }
        try {
            const snap = await this._net.getSnapshot(this._procTracker, { rescan });
            if (this._destroyed || !this._isOpen || token !== this._openToken)
                return;
            this._snapshot = snap;
            this._busyText = null;
            if (!preserveError)
                this._errorText = null;
            // Never destroy/clobber an active inline WPA password St.Entry while the user is typing
            if (this._passwordSsid) {
                this._emitStateFromSnapshot(snap);
                this._updateBanner();
                return;
            }
            this._renderSnapshot();
        } catch (_e) {
            if (!this._destroyed && this._isOpen && token === this._openToken) {
                this._busyText = null;
                this._snapshot = {
                    available: false,
                    generalState: 'unknown',
                    connectivity: 'none',
                    wifiEnabled: false,
                    hasWifiAdapter: false,
                    wiredDevices: [],
                    wifiDevices: [],
                    wifiNetworks: [],
                };
                if (!this._passwordSsid)
                    this._renderSnapshot();
            }
        }
    }

    _startPollTimer() {
        this._stopPollTimer();
        this._pollTimerId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, POLL_INTERVAL_MS, () => {
            if (this._destroyed || !this._isOpen) {
                this._pollTimerId = 0;
                return GLib.SOURCE_REMOVE;
            }
            // Do not disturb active inline password entry or in-flight connection
            if (!this._passwordSsid && !this._busyText)
                this._refreshSnapshot(this._openToken, { rescan: false, preserveError: true });
            return GLib.SOURCE_CONTINUE;
        });
    }

    _stopPollTimer() {
        if (this._pollTimerId) {
            GLib.Source.remove(this._pollTimerId);
            this._pollTimerId = 0;
        }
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

        if (this._pendingFocusEntry) {
            const focusTarget = this._pendingFocusEntry;
            this._pendingFocusEntry = null;
            this._acquirePasswordGrab();
            try { focusTarget.grab_key_focus(); } catch (_e) { /* ignore */ }
        }
    }

    close() {
        this._openToken += 1;
        this._isOpen = false;
        this._stopPollTimer();
        this._releasePasswordGrab();
        this._procTracker.cancelAll();

        if (this._disconnectEscape) {
            this._disconnectEscape();
            this._disconnectEscape = null;
        }

        this._passwordSsid = null;
        this._selectedSsid = null;
        this._pendingFocusEntry = null;
        this._busyText = null;
        this._errorText = null;
        this._summaryLabel = null;
        this._wifiToggleBtn = null;
        this._refreshBtn = null;
        this._statusBanner = null;
        this._listBox = null;
        this._scrollView = null;
        this._glassBackdrop = null;
        this._root = null;
        this._overlay = null;

        if (this._layer) {
            this._layer.destroy();
            this._layer = null;
        }
    }

    destroy() {
        this._destroyed = true;
        this.close();
        this._procTracker.cancelAll({ includePreserved: true });
        if (this._disconnectMonitorsChanged) {
            this._disconnectMonitorsChanged();
            this._disconnectMonitorsChanged = null;
        }
        this._activeMonitor = null;
        this._anchorActor = null;
        this._onBeforeOpen = null;
        this._onStateChanged = null;
        this._snapshot = null;
    }
}

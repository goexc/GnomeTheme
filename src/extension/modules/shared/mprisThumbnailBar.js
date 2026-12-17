// Aero7 Glass - MPRIS2 Thumbnail Media Toolbar Controller
// Asynchronously tracks `org.mpris.MediaPlayer2.*` session bus players and builds
// Windows 7 Aero Peek frosted-glass media transport controls (`⏮`, `▶`/`⏸`, `⏭`).

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import { getThemeLang, t } from '../i18n.js';

const MPRIS_PREFIX = 'org.mpris.MediaPlayer2.';
const MPRIS_PATH = '/org/mpris/MediaPlayer2';
const MPRIS_ROOT_IFACE = 'org.mpris.MediaPlayer2';
const MPRIS_PLAYER_IFACE = 'org.mpris.MediaPlayer2.Player';
const DBUS_PROPS_IFACE = 'org.freedesktop.DBus.Properties';
const ALLOWED_PLAYER_METHODS = new Set(['Previous', 'PlayPause', 'Next', 'Play', 'Pause', 'Stop']);

function _unpack(val) {
    if (val instanceof GLib.Variant) {
        try {
            return val.recursiveUnpack();
        } catch (_e) {
            return null;
        }
    }
    return val;
}

function _normDesktopId(raw) {
    if (!raw || typeof raw !== 'string')
        return '';
    let s = raw.trim().toLowerCase();
    const slash = s.lastIndexOf('/');
    if (slash >= 0)
        s = s.slice(slash + 1);
    if (s.endsWith('.desktop'))
        s = s.slice(0, -8);
    return s;
}

function _extractBusBaseToken(busName) {
    if (!busName || !busName.startsWith(MPRIS_PREFIX))
        return '';
    const suffix = busName.slice(MPRIS_PREFIX.length).toLowerCase();
    // Strip `.instance1234` / `.instance_1_42` suffixes used by Firefox/Chromium/Electron
    return suffix.replace(/\.instance[._a-z0-9-]+$/i, '');
}

function _playbackRank(status) {
    if (status === 'Playing')
        return 3;
    if (status === 'Paused')
        return 2;
    return 1;
}

export class AeroMprisThumbnailController {
    constructor() {
        this._players = new Map();
        this._ownerToBusNames = new Map();
        this._stateListeners = new Set();
        this._cancellable = null;
        this._nameOwnerSubId = 0;
        this._propsChangedSubId = 0;
        this._tooltipActor = null;
        this._tooltipTimeoutId = 0;
        this._enabled = false;
        this._destroyed = false;
    }

    enable() {
        if (this._destroyed || this._enabled)
            return;
        this._enabled = true;
        this._cancellable = new Gio.Cancellable();

        // 1. Track MPRIS bus arrivals and departures
        try {
            this._nameOwnerSubId = Gio.DBus.session.signal_subscribe(
                'org.freedesktop.DBus',
                'org.freedesktop.DBus',
                'NameOwnerChanged',
                '/org/freedesktop/DBus',
                null,
                Gio.DBusSignalFlags.NONE,
                (_conn, _sender, _path, _iface, _signal, params) => {
                    if (this._destroyed || !this._enabled || !params || params.n_children() < 3)
                        return;
                    this._onNameOwnerChanged(params);
                }
            );
        } catch (_e) {
            this._nameOwnerSubId = 0;
        }

        // 2. Track live MPRIS property changes across all active players
        try {
            this._propsChangedSubId = Gio.DBus.session.signal_subscribe(
                null,
                DBUS_PROPS_IFACE,
                'PropertiesChanged',
                MPRIS_PATH,
                null,
                Gio.DBusSignalFlags.NONE,
                (_conn, senderName, _path, _iface, _signal, params) => {
                    if (this._destroyed || !this._enabled || !params || params.n_children() < 2)
                        return;
                    this._onPropertiesChanged(senderName, params);
                }
            );
        } catch (_e) {
            this._propsChangedSubId = 0;
        }

        // 3. Initial asynchronous enumeration of existing session bus names
        this._listInitialPlayers();
    }

    _listInitialPlayers() {
        const cancellable = this._cancellable;
        try {
            Gio.DBus.session.call(
                'org.freedesktop.DBus',
                '/org/freedesktop/DBus',
                'org.freedesktop.DBus',
                'ListNames',
                null,
                new GLib.VariantType('(as)'),
                Gio.DBusCallFlags.NONE,
                3000,
                cancellable,
                (conn, res) => {
                    if (this._destroyed || cancellable?.is_cancelled?.())
                        return;
                    try {
                        const reply = conn.call_finish(res);
                        const unpacked = reply?.recursiveUnpack?.();
                        const names = Array.isArray(unpacked?.[0]) ? unpacked[0] : [];
                        for (const name of names) {
                            if (typeof name === 'string' && name.startsWith(MPRIS_PREFIX))
                                this._probePlayer(name);
                        }
                    } catch (_e) {
                        // Session bus enumeration unavailable
                    }
                }
            );
        } catch (_e) {
            // Ignore
        }
    }

    _onNameOwnerChanged(params) {
        let name = '';
        let oldOwner = '';
        let newOwner = '';
        try {
            const unpacked = params.recursiveUnpack();
            if (Array.isArray(unpacked) && unpacked.length >= 3) {
                name = String(unpacked[0] || '');
                oldOwner = String(unpacked[1] || '');
                newOwner = String(unpacked[2] || '');
            }
        } catch (_e) {
            return;
        }

        if (!name.startsWith(MPRIS_PREFIX))
            return;

        if (!newOwner) {
            this._removePlayer(name, oldOwner);
            return;
        }

        this._bindOwner(name, oldOwner, newOwner);
        this._probePlayer(name, newOwner);
    }

    _bindOwner(busName, oldOwner, newOwner) {
        if (oldOwner && oldOwner !== newOwner) {
            const oldSet = this._ownerToBusNames.get(oldOwner);
            if (oldSet) {
                oldSet.delete(busName);
                if (oldSet.size === 0)
                    this._ownerToBusNames.delete(oldOwner);
            }
        }
        if (newOwner) {
            let set = this._ownerToBusNames.get(newOwner);
            if (!set) {
                set = new Set();
                this._ownerToBusNames.set(newOwner, set);
            }
            set.add(busName);
        }
    }

    _removePlayer(busName, oldOwner = '') {
        const prev = this._players.get(busName);
        this._players.delete(busName);
        const ownerKey = oldOwner || prev?.owner || '';
        if (ownerKey) {
            const set = this._ownerToBusNames.get(ownerKey);
            if (set) {
                set.delete(busName);
                if (set.size === 0)
                    this._ownerToBusNames.delete(ownerKey);
            }
        }
        this._notifyListeners(busName, null);
    }

    _ensurePlayerRecord(busName, knownOwner = '') {
        let rec = this._players.get(busName);
        if (!rec) {
            rec = {
                busName,
                owner: knownOwner || '',
                desktopEntry: '',
                identity: '',
                playbackStatus: 'Stopped',
                canGoPrevious: true,
                canPlay: true,
                canPause: true,
                canGoNext: true,
                canControl: true,
            };
            this._players.set(busName, rec);
        } else if (knownOwner && rec.owner !== knownOwner) {
            this._bindOwner(busName, rec.owner, knownOwner);
            rec.owner = knownOwner;
        }
        return rec;
    }

    _probePlayer(busName, knownOwner = '') {
        if (this._destroyed || !this._cancellable || this._cancellable.is_cancelled())
            return;

        const rec = this._ensurePlayerRecord(busName, knownOwner);
        const cancellable = this._cancellable;

        if (!rec.owner) {
            try {
                Gio.DBus.session.call(
                    'org.freedesktop.DBus',
                    '/org/freedesktop/DBus',
                    'org.freedesktop.DBus',
                    'GetNameOwner',
                    new GLib.Variant('(s)', [busName]),
                    new GLib.VariantType('(s)'),
                    Gio.DBusCallFlags.NONE,
                    2000,
                    cancellable,
                    (conn, res) => {
                        if (this._destroyed || cancellable.is_cancelled())
                            return;
                        try {
                            const reply = conn.call_finish(res);
                            const owner = reply?.recursiveUnpack?.()?.[0];
                            const cur = this._players.get(busName);
                            if (cur && typeof owner === 'string' && owner) {
                                this._bindOwner(busName, cur.owner, owner);
                                cur.owner = owner;
                            }
                        } catch (_e) { /* ignore */ }
                    }
                );
            } catch (_e) { /* ignore */ }
        }

        const fetchIfaceProps = (ifaceName) => {
            try {
                Gio.DBus.session.call(
                    busName,
                    MPRIS_PATH,
                    DBUS_PROPS_IFACE,
                    'GetAll',
                    new GLib.Variant('(s)', [ifaceName]),
                    new GLib.VariantType('(a{sv})'),
                    Gio.DBusCallFlags.NONE,
                    2500,
                    cancellable,
                    (conn, res) => {
                        if (this._destroyed || cancellable.is_cancelled())
                            return;
                        try {
                            const reply = conn.call_finish(res);
                            const props = reply?.recursiveUnpack?.()?.[0];
                            const cur = this._players.get(busName);
                            if (cur && props && typeof props === 'object') {
                                this._applyProperties(cur, ifaceName, props);
                                this._notifyListeners(busName, this._snapshotPlayer(cur));
                            }
                        } catch (_e) {
                            // Player may have exited mid-probe
                        }
                    }
                );
            } catch (_e) { /* ignore */ }
        };

        fetchIfaceProps(MPRIS_ROOT_IFACE);
        fetchIfaceProps(MPRIS_PLAYER_IFACE);
    }

    _applyProperties(rec, ifaceName, props) {
        if (!rec || !props || typeof props !== 'object')
            return;

        if (ifaceName === MPRIS_ROOT_IFACE) {
            if (Object.prototype.hasOwnProperty.call(props, 'DesktopEntry')) {
                const v = _unpack(props.DesktopEntry);
                if (typeof v === 'string')
                    rec.desktopEntry = v.trim();
            }
            if (Object.prototype.hasOwnProperty.call(props, 'Identity')) {
                const v = _unpack(props.Identity);
                if (typeof v === 'string')
                    rec.identity = v.trim();
            }
            return;
        }

        if (ifaceName === MPRIS_PLAYER_IFACE) {
            if (Object.prototype.hasOwnProperty.call(props, 'PlaybackStatus')) {
                const v = String(_unpack(props.PlaybackStatus) || '');
                if (v === 'Playing' || v === 'Paused' || v === 'Stopped')
                    rec.playbackStatus = v;
            }
            if (Object.prototype.hasOwnProperty.call(props, 'CanControl'))
                rec.canControl = Boolean(_unpack(props.CanControl));
            if (Object.prototype.hasOwnProperty.call(props, 'CanGoPrevious'))
                rec.canGoPrevious = Boolean(_unpack(props.CanGoPrevious));
            if (Object.prototype.hasOwnProperty.call(props, 'CanPlay'))
                rec.canPlay = Boolean(_unpack(props.CanPlay));
            if (Object.prototype.hasOwnProperty.call(props, 'CanPause'))
                rec.canPause = Boolean(_unpack(props.CanPause));
            if (Object.prototype.hasOwnProperty.call(props, 'CanGoNext'))
                rec.canGoNext = Boolean(_unpack(props.CanGoNext));
        }
    }

    _onPropertiesChanged(senderName, params) {
        let ifaceName = '';
        let changedProps = null;
        try {
            const unpacked = params.recursiveUnpack();
            if (Array.isArray(unpacked) && unpacked.length >= 2) {
                ifaceName = String(unpacked[0] || '');
                changedProps = unpacked[1] && typeof unpacked[1] === 'object' ? unpacked[1] : null;
            }
        } catch (_e) {
            return;
        }

        if (!changedProps || (ifaceName !== MPRIS_ROOT_IFACE && ifaceName !== MPRIS_PLAYER_IFACE))
            return;

        const busNames = this._ownerToBusNames.get(senderName);
        if (!busNames || busNames.size === 0)
            return;

        for (const busName of busNames) {
            const rec = this._players.get(busName);
            if (!rec)
                continue;
            this._applyProperties(rec, ifaceName, changedProps);
            this._notifyListeners(busName, this._snapshotPlayer(rec));
        }
    }

    _snapshotPlayer(rec) {
        if (!rec)
            return null;
        return {
            busName: rec.busName,
            desktopEntry: rec.desktopEntry,
            identity: rec.identity,
            playbackStatus: rec.playbackStatus,
            canGoPrevious: Boolean(rec.canControl && rec.canGoPrevious),
            canPlay: Boolean(rec.canControl && rec.canPlay),
            canPause: Boolean(rec.canControl && rec.canPause),
            canGoNext: Boolean(rec.canControl && rec.canGoNext),
        };
    }

    _notifyListeners(busName, snapshot) {
        for (const fn of [...this._stateListeners]) {
            try {
                fn(busName, snapshot);
            } catch (_e) { /* ignore */ }
        }
    }

    /**
     * Match an active MPRIS player to a GNOME `Shell.App` by normalized `.desktop` ID
     * (`DesktopEntry`), lowercase identity/name, or well-known bus name token.
     */
    getPlayerForApp(app) {
        if (this._destroyed || !app || this._players.size === 0)
            return null;

        let rawId = '';
        let rawName = '';
        let rawExec = '';
        let rawWmClass = '';
        try { rawId = app.get_id?.() || ''; } catch (_e) { rawId = ''; }
        try { rawName = app.get_name?.() || ''; } catch (_e) { rawName = ''; }
        try {
            const info = app.get_app_info?.();
            rawExec = info?.get_executable?.() || '';
            rawWmClass = info?.get_startup_wm_class?.() || '';
        } catch (_e) { /* ignore */ }

        const normId = _normDesktopId(rawId);
        const idShort = normId.includes('.') ? normId.slice(normId.lastIndexOf('.') + 1) : normId;
        const normName = rawName.trim().toLowerCase();
        const normExec = _normDesktopId(rawExec);
        const normWm = _normDesktopId(rawWmClass);

        let bestRec = null;
        let bestScore = 0;

        for (const rec of this._players.values()) {
            const entryId = _normDesktopId(rec.desktopEntry);
            const entryShort = entryId.includes('.') ? entryId.slice(entryId.lastIndexOf('.') + 1) : entryId;
            const identityLow = (rec.identity || '').trim().toLowerCase();
            const busToken = _extractBusBaseToken(rec.busName);

            let score = 0;

            // Tier 1: Exact normalized DesktopEntry match
            if (entryId && normId && entryId === normId) {
                score = 100;
            } else if (entryId && idShort && (entryId === idShort || entryShort === normId || (entryShort && entryShort === idShort))) {
                score = 88;
            } else if (identityLow && normName && identityLow === normName) {
                // Tier 2: Exact Identity / App Name match
                score = 80;
            } else if (identityLow && normWm && identityLow === normWm) {
                score = 76;
            } else if (busToken && (busToken === normId || busToken === idShort || (normExec && busToken === normExec) || (normWm && busToken === normWm))) {
                // Tier 3: Bus name suffix token match (e.g. `firefox.instance_1_2` -> `firefox`)
                score = 68;
            } else if (identityLow && normName && normName.length >= 3 &&
                (identityLow.includes(normName) || normName.includes(identityLow))) {
                score = 54;
            } else if (busToken && normName && busToken.length >= 3 && normName.includes(busToken)) {
                score = 45;
            }

            if (score <= 0)
                continue;

            // Tie-break in favor of actively Playing > Paused > Stopped instances
            const totalScore = score * 10 + _playbackRank(rec.playbackStatus);
            if (totalScore > bestScore) {
                bestScore = totalScore;
                bestRec = rec;
            }
        }

        return bestRec ? this._snapshotPlayer(bestRec) : null;
    }

    /**
     * Send an asynchronous MPRIS2 Player method (`Previous`, `PlayPause`, `Next`).
     */
    sendCommand(busName, method) {
        if (this._destroyed || !busName || typeof busName !== 'string' || !busName.startsWith(MPRIS_PREFIX))
            return Promise.resolve(false);
        if (!ALLOWED_PLAYER_METHODS.has(method))
            return Promise.resolve(false);

        const cancellable = this._cancellable;
        return new Promise((resolve) => {
            try {
                Gio.DBus.session.call(
                    busName,
                    MPRIS_PATH,
                    MPRIS_PLAYER_IFACE,
                    method,
                    null,
                    null,
                    Gio.DBusCallFlags.NONE,
                    2500,
                    cancellable,
                    (conn, res) => {
                        try {
                            conn.call_finish(res);
                            resolve(true);
                        } catch (_e) {
                            resolve(false);
                        }
                    }
                );
            } catch (_e) {
                resolve(false);
            }
        });
    }

    _hideTooltip() {
        if (this._tooltipTimeoutId) {
            GLib.Source.remove(this._tooltipTimeoutId);
            this._tooltipTimeoutId = 0;
        }
        if (this._tooltipActor) {
            try {
                if (!this._tooltipActor.is_finalized?.())
                    this._tooltipActor.destroy();
            } catch (_e) { /* ignore */ }
            this._tooltipActor = null;
        }
    }

    _scheduleTooltip(anchorBtn, text) {
        this._hideTooltip();
        if (this._destroyed || !anchorBtn || !text)
            return;
        this._tooltipTimeoutId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 320, () => {
            this._tooltipTimeoutId = 0;
            if (this._destroyed || !anchorBtn || anchorBtn.is_finalized?.() || !anchorBtn.hover)
                return GLib.SOURCE_REMOVE;
            try {
                const [ax, ay] = anchorBtn.get_transformed_position();
                const [aw, ah] = anchorBtn.get_transformed_size();
                const tip = new St.Label({
                    text,
                    reactive: false,
                    style: 'background-gradient-direction: vertical; background-gradient-start: #ffffff; background-gradient-end: #e4e5f0; color: #2b2b2b; border: 1px solid #767676; border-radius: 3px; padding: 3px 7px; font-size: 9pt; box-shadow: 1px 2px 4px rgba(0, 0, 0, 0.25);',
                });
                Main.uiGroup.add_child(tip);
                const [, natW] = tip.get_preferred_width(-1);
                const [, natH] = tip.get_preferred_height(-1);
                const mon = Main.layoutManager?.findMonitorForActor?.(anchorBtn) ||
                    Main.layoutManager?.primaryMonitor;
                const minX = (mon?.x ?? 0) + 4;
                const maxX = mon ? (mon.x + mon.width - natW - 4) : Number.POSITIVE_INFINITY;
                const tx = Math.max(minX, Math.min(maxX, Math.round(ax + aw * 0.5 - natW * 0.5)));
                const aboveY = Math.round(ay - natH - 6);
                const ty = (mon && aboveY < mon.y + 4) ? Math.round(ay + ah + 6) : Math.max(4, aboveY);
                tip.set_position(tx, ty);
                this._tooltipActor = tip;
            } catch (_e) {
                this._hideTooltip();
            }
            return GLib.SOURCE_REMOVE;
        });
    }

    /**
     * Build a Windows 7 Aero Peek translucent media transport toolbar for an active MPRIS player.
     */
    buildToolbarWidget(player, settings = null) {
        if (!player || !player.busName)
            return null;

        const lang = getThemeLang(settings);
        const prevTip = t(lang, 'mpris.previous');
        const playPauseTip = t(lang, 'mpris.playPause');
        const nextTip = t(lang, 'mpris.next');

        const bar = new St.BoxLayout({
            style_class: 'aero7-peek-mpris-bar',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
            reactive: true,
        });

        const makeBtn = (glyph, tipText, method, enabled) => {
            const btn = new St.Button({
                style_class: 'aero7-peek-mpris-btn',
                label: glyph,
                accessible_name: tipText,
                reactive: Boolean(enabled),
                track_hover: true,
                can_focus: false,
                opacity: enabled ? 255 : 120,
                x_align: Clutter.ActorAlign.CENTER,
                y_align: Clutter.ActorAlign.CENTER,
            });
            btn.connect('notify::hover', () => {
                if (btn.hover)
                    this._scheduleTooltip(btn, tipText);
                else
                    this._hideTooltip();
            });
            btn.connect('clicked', () => {
                this._hideTooltip();
                if (!btn.reactive)
                    return;
                this.sendCommand(player.busName, method);
            });
            return btn;
        };

        const prevBtn = makeBtn('⏮', prevTip, 'Previous', player.canGoPrevious !== false);
        const isPlaying = player.playbackStatus === 'Playing';
        const canTogglePlay = player.canPlay !== false || player.canPause !== false;
        const playBtn = makeBtn(isPlaying ? '⏸' : '▶', playPauseTip, 'PlayPause', canTogglePlay);
        const nextBtn = makeBtn('⏭', nextTip, 'Next', player.canGoNext !== false);

        bar.add_child(prevBtn);
        bar.add_child(playBtn);
        bar.add_child(nextBtn);

        // Live-sync Play/Pause icon & button sensitivity while the thumbnail popup stays open
        const onStateUpdate = (busName, snap) => {
            if (busName !== player.busName || bar.is_finalized?.())
                return;
            if (!snap) {
                for (const b of [prevBtn, playBtn, nextBtn]) {
                    if (!b.is_finalized?.()) {
                        b.reactive = false;
                        b.opacity = 110;
                    }
                }
                return;
            }
            if (!prevBtn.is_finalized?.()) {
                prevBtn.reactive = Boolean(snap.canGoPrevious);
                prevBtn.opacity = snap.canGoPrevious ? 255 : 120;
            }
            if (!playBtn.is_finalized?.()) {
                const canPlayToggle = Boolean(snap.canPlay || snap.canPause);
                playBtn.label = snap.playbackStatus === 'Playing' ? '⏸' : '▶';
                playBtn.reactive = canPlayToggle;
                playBtn.opacity = canPlayToggle ? 255 : 120;
            }
            if (!nextBtn.is_finalized?.()) {
                nextBtn.reactive = Boolean(snap.canGoNext);
                nextBtn.opacity = snap.canGoNext ? 255 : 120;
            }
        };

        this._stateListeners.add(onStateUpdate);
        bar.connect('destroy', () => {
            this._hideTooltip();
            this._stateListeners.delete(onStateUpdate);
        });

        return bar;
    }

    destroy() {
        this._destroyed = true;
        this._enabled = false;
        this._hideTooltip();

        try {
            this._cancellable?.cancel();
        } catch (_e) { /* ignore */ }
        this._cancellable = null;

        if (this._nameOwnerSubId) {
            try {
                Gio.DBus.session.signal_unsubscribe(this._nameOwnerSubId);
            } catch (_e) { /* ignore */ }
            this._nameOwnerSubId = 0;
        }

        if (this._propsChangedSubId) {
            try {
                Gio.DBus.session.signal_unsubscribe(this._propsChangedSubId);
            } catch (_e) { /* ignore */ }
            this._propsChangedSubId = 0;
        }

        this._stateListeners.clear();
        this._players.clear();
        this._ownerToBusNames.clear();
    }
}

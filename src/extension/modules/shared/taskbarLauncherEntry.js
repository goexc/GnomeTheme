// Aero7 Glass - Taskbar Superbar LauncherEntry (Unity D-Bus Progress/Badge) & Window Urgency Watcher
// Subscribes to `com.canonical.Unity.LauncherEntry` `Update` signals and `global.display`
// attention/urgency signals for Windows 7 taskbar progress bars, count badges, and orange flash alerts.

import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Shell from 'gi://Shell';

const LAUNCHER_ENTRY_IFACE = 'com.canonical.Unity.LauncherEntry';
const LAUNCHER_UPDATE_SIGNAL = 'Update';
const VALID_PROGRESS_STATES = new Set(['normal', 'paused', 'error', 'indeterminate']);

function _unpackVariant(val) {
    if (val instanceof GLib.Variant) {
        try {
            return val.recursiveUnpack();
        } catch (_e) {
            return null;
        }
    }
    return val;
}

function _createDefaultState() {
    return {
        progress: 0,
        progressVisible: false,
        state: 'normal',
        count: 0,
        countVisible: false,
        urgent: false,
    };
}

/**
 * Normalize an application URI (`application://foo.desktop`), desktop ID, or `Shell.App`
 * into a canonical lowercase key matching `Shell.App.get_id()` (e.g. `foo.desktop`).
 */
export function normalizeLauncherAppId(raw) {
    if (!raw)
        return '';
    let text = '';
    if (typeof raw === 'string') {
        text = raw;
    } else if (typeof raw.get_id === 'function') {
        try {
            text = raw.get_id() || '';
        } catch (_e) {
            text = '';
        }
    } else {
        text = String(raw);
    }

    text = text.trim();
    if (!text)
        return '';

    // Strip `application://` URI scheme if present
    text = text.replace(/^application:\/\//i, '');
    // Strip URI query/fragment suffixes
    const qIdx = text.search(/[?#]/);
    if (qIdx >= 0)
        text = text.slice(0, qIdx);

    try {
        text = decodeURIComponent(text);
    } catch (_e) {
        // Keep original text on malformed percent-encoding
    }

    // Take desktop-file basename if an absolute or relative path was supplied
    const slashIdx = text.lastIndexOf('/');
    if (slashIdx >= 0)
        text = text.slice(slashIdx + 1);

    text = text.trim().toLowerCase();
    if (!text)
        return '';

    // Canonicalize desktop IDs while preserving synthetic IDs such as `window:123`
    if (!text.includes(':') && !text.endsWith('.desktop'))
        text = `${text}.desktop`;

    return text;
}

export class AeroLauncherEntryWatcher {
    constructor(onChangeCallback = null) {
        this._onChangeCallback = typeof onChangeCallback === 'function' ? onChangeCallback : null;
        this._entries = new Map();
        this._senderToApps = new Map();
        this._dbusSubId = 0;
        this._nameOwnerSubId = 0;
        this._displaySignalIds = [];
        this._enabled = false;
        this._destroyed = false;
    }

    enable() {
        if (this._destroyed || this._enabled)
            return;
        this._enabled = true;

        // 1. Subscribe to com.canonical.Unity.LauncherEntry.Update(s app_uri, a{sv} properties)
        try {
            this._dbusSubId = Gio.DBus.session.signal_subscribe(
                null,
                LAUNCHER_ENTRY_IFACE,
                LAUNCHER_UPDATE_SIGNAL,
                null,
                null,
                Gio.DBusSignalFlags.NONE,
                (_conn, senderName, _objectPath, _ifaceName, _signalName, parameters) => {
                    if (this._destroyed || !this._enabled)
                        return;
                    this._onLauncherEntryUpdate(senderName, parameters);
                }
            );
        } catch (err) {
            this._dbusSubId = 0;
            logError(err, '[Aero7-Glass] Failed to subscribe to Unity LauncherEntry D-Bus updates');
        }

        // 2. Track D-Bus sender disconnects so crashed apps do not leave stuck progress bars
        try {
            this._nameOwnerSubId = Gio.DBus.session.signal_subscribe(
                'org.freedesktop.DBus',
                'org.freedesktop.DBus',
                'NameOwnerChanged',
                '/org/freedesktop/DBus',
                null,
                Gio.DBusSignalFlags.NONE,
                (_conn, _sender, _path, _iface, _signal, parameters) => {
                    if (this._destroyed || !this._enabled || !parameters || parameters.n_children() < 3)
                        return;
                    this._onNameOwnerChanged(parameters);
                }
            );
        } catch (_e) {
            this._nameOwnerSubId = 0;
        }

        // 3. Track Mutter/GNOME Shell window attention & urgency signals
        if (global.display && typeof global.display.connect === 'function') {
            const connectDisplay = (signalName, handler) => {
                try {
                    const id = global.display.connect(signalName, handler);
                    if (id)
                        this._displaySignalIds.push(id);
                } catch (_e) {
                    // Signal may not exist on older/nested compositor builds
                }
            };

            connectDisplay('window-demands-attention', (_display, metaWindow) => {
                this._onWindowAttention(metaWindow);
            });
            connectDisplay('window-marked-urgent', (_display, metaWindow) => {
                this._onWindowAttention(metaWindow);
            });
            connectDisplay('notify::focus-window', () => {
                this._onFocusWindowChanged();
            });
        }
    }

    _ensureEntry(key) {
        let entry = this._entries.get(key);
        if (!entry) {
            entry = {
                ..._createDefaultState(),
                _dbusUrgent: false,
                _windowUrgent: false,
            };
            this._entries.set(key, entry);
        }
        return entry;
    }

    _snapshotEntry(entry) {
        if (!entry)
            return _createDefaultState();
        return {
            progress: entry.progress,
            progressVisible: entry.progressVisible,
            state: entry.state,
            count: entry.count,
            countVisible: entry.countVisible,
            urgent: entry.urgent,
        };
    }

    _emitChange(key, entry) {
        if (this._destroyed || !this._onChangeCallback)
            return;
        try {
            this._onChangeCallback(key, this._snapshotEntry(entry));
        } catch (err) {
            logError(err, '[Aero7-Glass] LauncherEntry onChange callback failed');
        }
    }

    _resolveWindowAppId(metaWindow) {
        if (!metaWindow)
            return '';
        try {
            const tracker = Shell.WindowTracker.get_default?.();
            const app = tracker?.get_window_app?.(metaWindow);
            const id = app?.get_id?.();
            if (id)
                return normalizeLauncherAppId(id);
        } catch (_e) {
            // Fall through to WM_CLASS
        }
        try {
            const wmClass = metaWindow.get_wm_class?.() || metaWindow.get_wm_class_instance?.() || '';
            return normalizeLauncherAppId(wmClass);
        } catch (_e) {
            return '';
        }
    }

    _onLauncherEntryUpdate(senderName, parameters) {
        if (!parameters || parameters.n_children() < 2)
            return;

        let appUri = '';
        let props = null;
        try {
            const unpacked = parameters.recursiveUnpack();
            if (Array.isArray(unpacked) && unpacked.length >= 2) {
                appUri = typeof unpacked[0] === 'string' ? unpacked[0] : '';
                props = unpacked[1] && typeof unpacked[1] === 'object' ? unpacked[1] : null;
            }
        } catch (_e) {
            try {
                appUri = _unpackVariant(parameters.get_child_value(0)) || '';
                props = _unpackVariant(parameters.get_child_value(1));
            } catch (_e2) {
                return;
            }
        }

        const key = normalizeLauncherAppId(appUri);
        if (!key || !props || typeof props !== 'object')
            return;

        if (senderName) {
            let owned = this._senderToApps.get(senderName);
            if (!owned) {
                owned = new Set();
                this._senderToApps.set(senderName, owned);
            }
            owned.add(key);
        }

        const entry = this._ensureEntry(key);
        let changed = false;

        if (Object.prototype.hasOwnProperty.call(props, 'progress')) {
            const rawNum = Number(_unpackVariant(props.progress));
            if (Number.isFinite(rawNum)) {
                const clamped = Math.max(0, Math.min(1, rawNum));
                if (Math.abs(entry.progress - clamped) > 1e-4) {
                    entry.progress = clamped;
                    changed = true;
                }
            }
        }

        if (Object.prototype.hasOwnProperty.call(props, 'progress-visible')) {
            const visible = Boolean(_unpackVariant(props['progress-visible']));
            if (entry.progressVisible !== visible) {
                entry.progressVisible = visible;
                changed = true;
            }
        }

        if (Object.prototype.hasOwnProperty.call(props, 'progress-state')) {
            const rawState = String(_unpackVariant(props['progress-state']) || '').trim().toLowerCase();
            const nextState = VALID_PROGRESS_STATES.has(rawState) ? rawState : 'normal';
            if (entry.state !== nextState) {
                entry.state = nextState;
                changed = true;
            }
        } else if (Object.prototype.hasOwnProperty.call(props, 'indeterminate')) {
            const nextState = Boolean(_unpackVariant(props.indeterminate)) ? 'indeterminate' : 'normal';
            if (entry.state !== nextState) {
                entry.state = nextState;
                changed = true;
            }
        }

        if (Object.prototype.hasOwnProperty.call(props, 'count')) {
            const rawCount = Number(_unpackVariant(props.count));
            if (Number.isFinite(rawCount)) {
                const nextCount = Math.max(0, Math.round(rawCount));
                if (entry.count !== nextCount) {
                    entry.count = nextCount;
                    changed = true;
                }
            }
        }

        if (Object.prototype.hasOwnProperty.call(props, 'count-visible')) {
            const visible = Boolean(_unpackVariant(props['count-visible']));
            if (entry.countVisible !== visible) {
                entry.countVisible = visible;
                changed = true;
            }
        }

        if (Object.prototype.hasOwnProperty.call(props, 'urgent')) {
            const urgentVal = Boolean(_unpackVariant(props.urgent));
            entry._dbusUrgent = urgentVal;
            const nextUrgent = Boolean(entry._dbusUrgent || entry._windowUrgent);
            if (entry.urgent !== nextUrgent) {
                entry.urgent = nextUrgent;
                changed = true;
            }
        }

        if (changed)
            this._emitChange(key, entry);
    }

    _onNameOwnerChanged(parameters) {
        let name = '';
        let newOwner = '';
        try {
            const unpacked = parameters.recursiveUnpack();
            if (Array.isArray(unpacked) && unpacked.length >= 3) {
                name = String(unpacked[0] || '');
                newOwner = String(unpacked[2] || '');
            }
        } catch (_e) {
            return;
        }

        if (!name || newOwner || !this._senderToApps.has(name))
            return;

        const affectedKeys = this._senderToApps.get(name);
        this._senderToApps.delete(name);
        for (const key of affectedKeys) {
            const entry = this._entries.get(key);
            if (!entry)
                continue;
            const changed = entry.progressVisible || entry.countVisible || entry._dbusUrgent;
            entry.progress = 0;
            entry.progressVisible = false;
            entry.state = 'normal';
            entry.count = 0;
            entry.countVisible = false;
            entry._dbusUrgent = false;
            entry.urgent = Boolean(entry._windowUrgent);
            if (changed)
                this._emitChange(key, entry);
        }
    }

    _onWindowAttention(metaWindow) {
        if (this._destroyed || !metaWindow)
            return;
        try {
            if (metaWindow.has_focus?.())
                return;
        } catch (_e) {
            // Proceed
        }
        const key = this._resolveWindowAppId(metaWindow);
        if (key)
            this.setWindowUrgent(key, true);
    }

    _onFocusWindowChanged() {
        if (this._destroyed)
            return;
        let focused = null;
        try {
            focused = global.display?.get_focus_window?.() ?? null;
        } catch (_e) {
            focused = null;
        }
        if (!focused)
            return;

        const key = this._resolveWindowAppId(focused);
        if (!key)
            return;

        const entry = this._entries.get(key);
        if (entry && entry.urgent) {
            entry._windowUrgent = false;
            entry._dbusUrgent = false;
            entry.urgent = false;
            this._emitChange(key, entry);
        }
    }

    getStateForApp(appId) {
        const key = normalizeLauncherAppId(appId);
        if (!key)
            return _createDefaultState();
        return this._snapshotEntry(this._entries.get(key));
    }

    setWindowUrgent(appId, urgent) {
        if (this._destroyed)
            return;
        const key = normalizeLauncherAppId(appId);
        if (!key)
            return;

        const flag = Boolean(urgent);
        const existing = this._entries.get(key);
        if (!existing && !flag)
            return;

        const entry = existing || this._ensureEntry(key);
        entry._windowUrgent = flag;
        if (!flag)
            entry._dbusUrgent = false;
        const nextUrgent = Boolean(entry._windowUrgent || entry._dbusUrgent);
        if (entry.urgent !== nextUrgent) {
            entry.urgent = nextUrgent;
            this._emitChange(key, entry);
        }
    }

    clearAppState(appId) {
        const key = normalizeLauncherAppId(appId);
        if (!key)
            return;
        const hadEntry = this._entries.delete(key);
        if (hadEntry && !this._destroyed)
            this._emitChange(key, null);
    }

    destroy() {
        this._destroyed = true;
        this._enabled = false;

        if (this._dbusSubId) {
            try {
                Gio.DBus.session.signal_unsubscribe(this._dbusSubId);
            } catch (_e) { /* ignore */ }
            this._dbusSubId = 0;
        }

        if (this._nameOwnerSubId) {
            try {
                Gio.DBus.session.signal_unsubscribe(this._nameOwnerSubId);
            } catch (_e) { /* ignore */ }
            this._nameOwnerSubId = 0;
        }

        if (global.display && typeof global.display.disconnect === 'function') {
            for (const id of this._displaySignalIds) {
                try {
                    global.display.disconnect(id);
                } catch (_e) { /* ignore */ }
            }
        }
        this._displaySignalIds = [];

        this._entries.clear();
        this._senderToApps.clear();
        this._onChangeCallback = null;
    }
}

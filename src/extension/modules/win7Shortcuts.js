// Aero7 Glass - Authentic Windows 7 Global Keyboard Shortcuts Coordinator (DWM-10 / M19-B)
// Handles:
// - Win+D (Show Desktop), Win+M / Win+Shift+M (Minimize/Restore All), Win+Home (Aero Home / Shake)
// - Win+T (Cycle Taskbar Previews), Win+B (Focus System Tray), Win+Pause (System Properties),
//   Win+G (Raise/Launch Desktop Gadgets), Win+Space (Hold-to-Peek Desktop), Win+P (Display Switch)
// - Win+1..9 (Activate Slot), Win+Ctrl+1..9 (Cycle Group), Win+Shift+1..9 (New Window), Win+Alt+1..9 (Jump List)
// Full symmetric cleanup on updateSettings() and destroy().

import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const SUPER_MOD_MASK =
    Clutter.ModifierType.SUPER_MASK |
    Clutter.ModifierType.MOD4_MASK;

const RELEVANT_MOD_MASK =
    Clutter.ModifierType.MOD1_MASK |
    Clutter.ModifierType.CONTROL_MASK |
    Clutter.ModifierType.SUPER_MASK |
    Clutter.ModifierType.META_MASK |
    Clutter.ModifierType.MOD4_MASK;

const PEEK_POLL_INTERVAL_MS = 40;
const PEEK_SAFETY_TIMEOUT_MS = 12000;
const GADGET_FLOAT_TAG = '[aero7-gadget-float]';
const GADGET_ID_RE = /(org\.aero7\.Gadgets|aero7[-_]gadgets)/i;
const SLOT_COUNT = 9;

function normalizeModifierMask(rawMask) {
    const filtered = (rawMask || 0) & RELEVANT_MOD_MASK;
    if (!filtered || (filtered & SUPER_MOD_MASK))
        return SUPER_MOD_MASK;
    if (filtered & Clutter.ModifierType.MOD1_MASK)
        return Clutter.ModifierType.MOD1_MASK;
    if (filtered & Clutter.ModifierType.CONTROL_MASK)
        return Clutter.ModifierType.CONTROL_MASK;
    if (filtered & Clutter.ModifierType.META_MASK)
        return Clutter.ModifierType.META_MASK | SUPER_MOD_MASK;
    return filtered;
}

export class AeroWin7Shortcuts {
    constructor(settings, callbacks = {}) {
        this._settings = settings;
        this._callbacks = callbacks || {};
        this._destroyed = false;
        this._enabled = false;

        this._addedKeybindings = new Set();
        this._customSlotActions = new Map();
        this._signals = [];

        this._minimizedByWinM = [];

        this._peekActive = false;
        this._peekModifierMask = SUPER_MOD_MASK;
        this._peekStageReleaseId = 0;
        this._peekPollTimerId = 0;
        this._peekSafetyTimerId = 0;
    }

    _isWin7ShortcutsEnabled() {
        try {
            return this._settings.get_boolean('enable-win7-shortcuts');
        } catch (_e) {
            return true;
        }
    }

    _isAeroPeekEnabled() {
        try {
            return this._settings.get_boolean('enable-aero-peek');
        } catch (_e) {
            return true;
        }
    }

    _isWinPSwitcherEnabled() {
        try {
            return this._settings.get_boolean('enable-win-p-switcher');
        } catch (_e) {
            return true;
        }
    }

    enable() {
        this._destroyed = false;
        this._enabled = true;

        if (this._signals.length === 0) {
            const sub = (obj, sig, fn) => {
                if (!obj || typeof obj.connect !== 'function')
                    return;
                const id = obj.connect(sig, fn);
                this._signals.push([obj, id]);
            };
            sub(Main.overview, 'showing', () => this._endKeyboardPeek());
            sub(Main.layoutManager, 'monitors-changed', () => this._endKeyboardPeek());
        }

        this._syncAllBindings();
    }

    updateSettings() {
        if (this._destroyed || !this._enabled)
            return;
        this._syncAllBindings();
    }

    _syncKeybinding(name, want, flags, handler) {
        if (want && !this._addedKeybindings.has(name)) {
            try {
                Main.wm.addKeybinding(
                    name,
                    this._settings,
                    flags,
                    Shell.ActionMode.NORMAL,
                    handler
                );
                this._addedKeybindings.add(name);
            } catch (e) {
                logError(e, `[Aero7-Glass] Could not register shortcut keybinding: ${name}`);
            }
        } else if (!want && this._addedKeybindings.has(name)) {
            try {
                Main.wm.removeKeybinding(name);
            } catch (_e) {
                // Ignore
            }
            this._addedKeybindings.delete(name);
        }
    }

    _syncAllBindings() {
        const win7On = this._isWin7ShortcutsEnabled();
        const peekOn = win7On && this._isAeroPeekEnabled();
        const winPOn = this._isWinPSwitcherEnabled();
        const noRepeat = Meta.KeyBindingFlags.IGNORE_AUTOREPEAT ?? Meta.KeyBindingFlags.NONE;

        if (!peekOn && this._peekActive)
            this._endKeyboardPeek();

        // Core Windows 7 desktop & shell shortcuts
        this._syncKeybinding('show-desktop-shortcut', win7On, noRepeat, () => {
            if (!this._destroyed && this._isWin7ShortcutsEnabled())
                this._callbacks.toggleShowDesktop?.();
        });

        this._syncKeybinding('minimize-all-shortcut', win7On, noRepeat, () => {
            if (!this._destroyed && this._isWin7ShortcutsEnabled())
                this._minimizeAllWindows();
        });

        this._syncKeybinding('restore-all-shortcut', win7On, noRepeat, () => {
            if (!this._destroyed && this._isWin7ShortcutsEnabled())
                this._restoreAllWindows();
        });

        this._syncKeybinding('aero-home-shortcut', win7On, noRepeat, () => {
            if (!this._destroyed && this._isWin7ShortcutsEnabled())
                this._callbacks.triggerAeroHome?.(global.display?.focus_window || null);
        });

        this._syncKeybinding('taskbar-cycle-shortcut', win7On, Meta.KeyBindingFlags.NONE, (...args) => {
            if (!this._destroyed && this._isWin7ShortcutsEnabled()) {
                const binding = args.find(a => a && typeof a.get_name === 'function') || null;
                const backward = Boolean(binding?.is_reversed?.());
                this._callbacks.cycleTaskbarPreview?.(backward);
            }
        });

        this._syncKeybinding('tray-focus-shortcut', win7On, noRepeat, () => {
            if (!this._destroyed && this._isWin7ShortcutsEnabled())
                this._callbacks.focusSystemTray?.();
        });

        this._syncKeybinding('system-props-shortcut', win7On, noRepeat, () => {
            if (!this._destroyed && this._isWin7ShortcutsEnabled()) {
                this._callbacks.launchAeroBin?.(
                    'aero7-control-panel',
                    ['--page=system'],
                    'org.aero7.ControlPanel.desktop'
                );
            }
        });

        this._syncKeybinding('gadgets-front-shortcut', win7On, noRepeat, () => {
            if (!this._destroyed && this._isWin7ShortcutsEnabled())
                this._bringGadgetsToFront();
        });

        // Win+Space: Hold-Super temporary Desktop Peek (also gated on enable-aero-peek)
        this._syncKeybinding('aero-peek-shortcut', peekOn, noRepeat, (...args) => {
            if (this._destroyed || !this._isWin7ShortcutsEnabled() || !this._isAeroPeekEnabled())
                return;
            const binding = args.find(a => a && typeof a.get_name === 'function') || null;
            this._startKeyboardPeek(binding);
        });

        // Win+P: Display / Projector Switch glass flyout (gated on enable-win-p-switcher)
        this._syncKeybinding('display-switch-shortcut', winPOn, noRepeat, () => {
            if (!this._destroyed && this._isWinPSwitcherEnabled())
                this._callbacks.toggleDisplaySwitch?.();
        });

        // Win+Shift+1..9 (new window) & Win+Alt+1..9 (Jump List)
        for (let slotIndex = 0; slotIndex < SLOT_COUNT; slotIndex++) {
            const num = slotIndex + 1;
            const shiftKey = `taskbar-slot-shift-${num}`;
            const altKey = `taskbar-slot-alt-${num}`;

            this._syncKeybinding(shiftKey, win7On, noRepeat, () => {
                if (!this._destroyed && this._isWin7ShortcutsEnabled())
                    this._callbacks.activateTaskSlot?.(slotIndex, 'new-window');
            });

            this._syncKeybinding(altKey, win7On, noRepeat, () => {
                if (!this._destroyed && this._isWin7ShortcutsEnabled())
                    this._callbacks.activateTaskSlot?.(slotIndex, 'jump-list');
            });
        }

        // Built-in GNOME 49 slot shortcuts: Win+1..9 (activate) & Win+Ctrl+1..9 (cycle group)
        if (win7On)
            this._bindCustomSlotHandlers();
        else
            this._restoreCustomSlotHandlers();
    }

    _bindCustomSlotHandlers() {
        for (let slotIndex = 0; slotIndex < SLOT_COUNT; slotIndex++) {
            const num = slotIndex + 1;
            const entries = [
                {
                    action: `switch-to-application-${num}`,
                    kind: 'switch',
                    mode: 'activate',
                },
                {
                    action: `open-new-window-application-${num}`,
                    kind: 'new-window',
                    mode: 'cycle',
                },
            ];

            for (const entry of entries) {
                if (this._customSlotActions.has(entry.action))
                    continue;
                try {
                    const prevModes =
                        Main.wm._allowedKeybindings?.[entry.action] ??
                        (Shell.ActionMode.NORMAL | Shell.ActionMode.OVERVIEW);
                    Main.wm.setCustomKeybindingHandler(
                        entry.action,
                        Shell.ActionMode.NORMAL,
                        () => {
                            if (!this._destroyed && this._isWin7ShortcutsEnabled())
                                this._callbacks.activateTaskSlot?.(slotIndex, entry.mode);
                        }
                    );
                    this._customSlotActions.set(entry.action, {
                        kind: entry.kind,
                        prevModes,
                    });
                } catch (e) {
                    logError(e, `[Aero7-Glass] Could not bind built-in slot shortcut: ${entry.action}`);
                }
            }
        }
    }

    _restoreCustomSlotHandlers() {
        if (this._customSlotActions.size === 0)
            return;

        const defaultSwitchHandler = typeof Main.wm._switchToApplication === 'function'
            ? Main.wm._switchToApplication.bind(Main.wm)
            : null;
        const defaultNewWinHandler = typeof Main.wm._openNewApplicationWindow === 'function'
            ? Main.wm._openNewApplicationWindow.bind(Main.wm)
            : null;

        for (const [action, meta] of this._customSlotActions.entries()) {
            const fallbackHandler = meta.kind === 'switch'
                ? defaultSwitchHandler
                : defaultNewWinHandler;
            try {
                Main.wm.setCustomKeybindingHandler(action, meta.prevModes, fallbackHandler);
            } catch (e) {
                logError(e, `[Aero7-Glass] Could not restore built-in slot shortcut: ${action}`);
            }
        }
        this._customSlotActions.clear();
    }

    _isFloatingGadgetWindow(win) {
        if (!win)
            return false;
        const title = win.get_title?.() || '';
        return title.includes(GADGET_FLOAT_TAG);
    }

    _isAnyGadgetWindow(win) {
        if (!win)
            return false;
        if (this._isFloatingGadgetWindow(win))
            return true;
        const gtkAppId = win.get_gtk_application_id?.() || '';
        const wmClass = win.get_wm_class?.() || '';
        const wmInst = win.get_wm_class_instance?.() || '';
        return GADGET_ID_RE.test(gtkAppId) || GADGET_ID_RE.test(wmClass) || GADGET_ID_RE.test(wmInst);
    }

    _isManageableWindow(win) {
        if (!win || win.skip_taskbar || win.is_below?.())
            return false;
        if (this._isFloatingGadgetWindow(win))
            return false;
        const type = win.get_window_type?.();
        if (type !== Meta.WindowType.NORMAL && type !== Meta.WindowType.DIALOG)
            return false;
        if (typeof win.can_minimize === 'function' && !win.can_minimize())
            return false;
        return true;
    }

    _minimizeAllWindows() {
        const ws = global.workspace_manager.get_active_workspace();
        if (!ws)
            return;

        const wsWins = ws.list_windows();
        const liveSet = new Set(wsWins);

        // Keep previously tracked Win+M windows that are still alive and minimized
        const kept = this._minimizedByWinM.filter(w => liveSet.has(w) && w.minimized);
        const keptSet = new Set(kept);

        // Collect unminimized manageable windows in MRU order
        const tabWins = global.display.get_tab_list(Meta.TabList.NORMAL, ws);
        const unminimized = tabWins.filter(w => this._isManageableWindow(w) && !w.minimized);
        const seen = new Set(unminimized);
        for (const w of wsWins) {
            if (!seen.has(w) && this._isManageableWindow(w) && !w.minimized)
                unminimized.push(w);
        }

        if (unminimized.length === 0) {
            this._minimizedByWinM = kept;
            return;
        }

        const newlyMinimized = [];
        for (const win of unminimized) {
            try {
                win.minimize();
                if (!keptSet.has(win)) {
                    newlyMinimized.push(win);
                    keptSet.add(win);
                }
            } catch (_e) {
                // Window closed concurrently
            }
        }

        // Preserve order: most recently focused (index 0 in newlyMinimized) restored last so it lands on top
        this._minimizedByWinM = [...newlyMinimized, ...kept];
    }

    _restoreAllWindows() {
        const ws = global.workspace_manager.get_active_workspace();
        if (!ws)
            return;

        const wsWins = ws.list_windows();
        const liveSet = new Set(wsWins);

        let toRestore = this._minimizedByWinM.filter(w => liveSet.has(w) && w.minimized);
        this._minimizedByWinM = [];

        if (toRestore.length === 0) {
            const tabWins = global.display.get_tab_list(Meta.TabList.NORMAL, ws);
            toRestore = tabWins.filter(w => this._isManageableWindow(w) && w.minimized);
            const seen = new Set(toRestore);
            for (const w of wsWins) {
                if (!seen.has(w) && this._isManageableWindow(w) && w.minimized)
                    toRestore.push(w);
            }
        }

        if (toRestore.length === 0)
            return;

        // Restore in reverse MRU order so the most-recent window ends up raised and focused on top
        const ordered = toRestore.slice().reverse();
        let topWin = null;
        for (const win of ordered) {
            try {
                win.unminimize();
                topWin = win;
            } catch (_e) {
                // Window closed concurrently
            }
        }
        if (topWin) {
            try {
                Main.activateWindow(topWin);
            } catch (_e) {
                // Ignore
            }
        }
    }

    _bringGadgetsToFront() {
        const ws = global.workspace_manager.get_active_workspace();
        const activeWins = ws ? ws.list_windows() : [];
        let floating = activeWins.filter(w => this._isFloatingGadgetWindow(w));

        if (floating.length === 0) {
            const allActors = global.get_window_actors?.() || [];
            for (const actor of allActors) {
                const win = actor?.meta_window || null;
                if (win && this._isFloatingGadgetWindow(win) && !floating.includes(win))
                    floating.push(win);
            }
        }

        let targets = floating;
        if (targets.length === 0) {
            targets = activeWins.filter(w => this._isAnyGadgetWindow(w));
            if (targets.length === 0) {
                const allActors = global.get_window_actors?.() || [];
                for (const actor of allActors) {
                    const win = actor?.meta_window || null;
                    if (win && this._isAnyGadgetWindow(win) && !targets.includes(win))
                        targets.push(win);
                }
            }
        }

        if (targets.length === 0) {
            this._callbacks.launchAeroBin?.('aero7-gadgets', [], 'org.aero7.Gadgets.desktop');
            return;
        }

        // Raise all running gadget windows above normal apps and cycle focus across them
        const focusWin = global.display?.focus_window || null;
        const focusIdx = focusWin ? targets.indexOf(focusWin) : -1;
        const activateWin = focusIdx >= 0
            ? targets[(focusIdx + 1) % targets.length]
            : targets[0];

        for (const win of targets) {
            try {
                if (win.minimized)
                    win.unminimize();
                win.raise();
            } catch (_e) {
                // Window closed concurrently
            }
        }

        if (activateWin) {
            try {
                Main.activateWindow(activateWin);
            } catch (_e) {
                // Ignore
            }
        }
    }

    _startKeyboardPeek(binding = null) {
        const rawMask = typeof binding?.get_mask === 'function'
            ? binding.get_mask()
            : SUPER_MOD_MASK;
        this._peekModifierMask = normalizeModifierMask(rawMask);

        if (!this._peekActive) {
            this._peekActive = true;
            try {
                this._callbacks.startDesktopPeek?.();
            } catch (e) {
                logError(e, '[Aero7-Glass] startDesktopPeek callback failed');
                this._peekActive = false;
                return;
            }
        }

        this._armPeekReleaseWatchers();
    }

    _armPeekReleaseWatchers() {
        if (!this._peekStageReleaseId && global.stage) {
            this._peekStageReleaseId = global.stage.connect('key-release-event', (_stage, event) => {
                if (!this._peekActive)
                    return Clutter.EVENT_PROPAGATE;

                const sym = event.get_key_symbol();
                if (
                    sym === Clutter.KEY_Super_L ||
                    sym === Clutter.KEY_Super_R ||
                    sym === Clutter.KEY_Escape
                ) {
                    this._endKeyboardPeek();
                    return Clutter.EVENT_PROPAGATE;
                }

                if (sym === Clutter.KEY_space) {
                    try {
                        const [, , mods] = global.get_pointer();
                        if ((mods & this._peekModifierMask) === 0)
                            this._endKeyboardPeek();
                    } catch (_e) {
                        this._endKeyboardPeek();
                    }
                    return Clutter.EVENT_PROPAGATE;
                }

                if (
                    (this._peekModifierMask & Clutter.ModifierType.MOD1_MASK) &&
                    (sym === Clutter.KEY_Alt_L || sym === Clutter.KEY_Alt_R)
                ) {
                    this._endKeyboardPeek();
                    return Clutter.EVENT_PROPAGATE;
                }

                if (
                    (this._peekModifierMask & Clutter.ModifierType.CONTROL_MASK) &&
                    (sym === Clutter.KEY_Control_L || sym === Clutter.KEY_Control_R)
                ) {
                    this._endKeyboardPeek();
                    return Clutter.EVENT_PROPAGATE;
                }

                return Clutter.EVENT_PROPAGATE;
            });
        }

        if (!this._peekPollTimerId) {
            this._peekPollTimerId = GLib.timeout_add(
                GLib.PRIORITY_DEFAULT,
                PEEK_POLL_INTERVAL_MS,
                () => {
                    if (this._destroyed || !this._peekActive) {
                        this._peekPollTimerId = 0;
                        return GLib.SOURCE_REMOVE;
                    }
                    try {
                        const [, , mods] = global.get_pointer();
                        if ((mods & this._peekModifierMask) === 0) {
                            this._peekPollTimerId = 0;
                            this._endKeyboardPeek();
                            return GLib.SOURCE_REMOVE;
                        }
                    } catch (_e) {
                        this._peekPollTimerId = 0;
                        this._endKeyboardPeek();
                        return GLib.SOURCE_REMOVE;
                    }
                    return GLib.SOURCE_CONTINUE;
                }
            );
        }

        if (this._peekSafetyTimerId) {
            GLib.Source.remove(this._peekSafetyTimerId);
            this._peekSafetyTimerId = 0;
        }
        this._peekSafetyTimerId = GLib.timeout_add(
            GLib.PRIORITY_DEFAULT,
            PEEK_SAFETY_TIMEOUT_MS,
            () => {
                this._peekSafetyTimerId = 0;
                if (this._peekActive)
                    this._endKeyboardPeek();
                return GLib.SOURCE_REMOVE;
            }
        );
    }

    _clearPeekWatchers() {
        if (this._peekStageReleaseId && global.stage) {
            try {
                global.stage.disconnect(this._peekStageReleaseId);
            } catch (_e) {
                // Ignore
            }
            this._peekStageReleaseId = 0;
        }
        if (this._peekPollTimerId) {
            GLib.Source.remove(this._peekPollTimerId);
            this._peekPollTimerId = 0;
        }
        if (this._peekSafetyTimerId) {
            GLib.Source.remove(this._peekSafetyTimerId);
            this._peekSafetyTimerId = 0;
        }
    }

    _endKeyboardPeek() {
        this._clearPeekWatchers();
        if (!this._peekActive)
            return;
        this._peekActive = false;
        try {
            this._callbacks.endDesktopPeek?.();
        } catch (e) {
            logError(e, '[Aero7-Glass] endDesktopPeek callback failed');
        }
    }

    destroy() {
        this._destroyed = true;
        this._enabled = false;

        this._endKeyboardPeek();

        for (const [obj, id] of this._signals) {
            try { obj?.disconnect?.(id); } catch (_e) { /* ignore */ }
        }
        this._signals = [];

        this._restoreCustomSlotHandlers();

        for (const name of Array.from(this._addedKeybindings)) {
            try {
                Main.wm.removeKeybinding(name);
            } catch (_e) {
                // Ignore
            }
        }
        this._addedKeybindings.clear();

        this._minimizedByWinM = [];
        this._callbacks = {};
    }
}

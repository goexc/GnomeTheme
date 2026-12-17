// Aero7 Glass - Classic 2D Aero Glass Alt+Tab Window Switcher (M2.5)
// Features:
// - Takes over <Alt>Tab / <Shift><Alt>Tab via switch-applications (coexists cleanly with <Super>Tab Flip 3D)
// - Centered frosted Aero Glass panel via glassShader.createGlassBackdrop
// - Live Clutter.Clone window thumbnails + app icon + window title + trailing "Desktop" card
// - Crystal blue selection frame, keyboard navigation (Tab/Shift+Tab/Arrows/Home/End/Esc/Alt-release),
//   mouse click activation, scroll cycling, and live Aero Peek target window preview
// - Restores default GNOME Shell switch-applications handler completely on disable()

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {
    clampRectToMonitor,
    fitAspectSize,
    getActiveMonitor,
    getMonitorMetrics,
    getMonitorWorkArea,
    getWorkAreaInsets,
} from './displayMetrics.js';
import { createClonedWindowStack, createGlassBackdrop } from './glassShader.js';
import { getThemeLang, t } from './i18n.js';

const SWITCHER_ACTIONS = [
    'switch-applications',
    'switch-applications-backward',
    'switch-windows',
    'switch-windows-backward',
];

const STICKY_SWITCHER_ACTIONS = [
    'switch-panels',
    'switch-panels-backward',
];

const CYCLE_WINDOW_ACTIONS = [
    'cycle-windows',
    'cycle-windows-backward',
];

const RELEVANT_MOD_MASK =
    Clutter.ModifierType.MOD1_MASK |
    Clutter.ModifierType.CONTROL_MASK |
    Clutter.ModifierType.SUPER_MASK |
    Clutter.ModifierType.META_MASK |
    Clutter.ModifierType.MOD4_MASK;

function extractPrimaryModifier(rawMask) {
    const filtered = (rawMask || 0) & RELEVANT_MOD_MASK;
    if (!filtered)
        return Clutter.ModifierType.MOD1_MASK;
    if (filtered & Clutter.ModifierType.MOD1_MASK)
        return Clutter.ModifierType.MOD1_MASK;
    if (filtered & Clutter.ModifierType.SUPER_MASK)
        return Clutter.ModifierType.SUPER_MASK;
    if (filtered & Clutter.ModifierType.MOD4_MASK)
        return Clutter.ModifierType.MOD4_MASK;
    if (filtered & Clutter.ModifierType.META_MASK)
        return Clutter.ModifierType.META_MASK;
    if (filtered & Clutter.ModifierType.CONTROL_MASK)
        return Clutter.ModifierType.CONTROL_MASK;
    return filtered;
}

function isKeySymbolForModifier(sym, modMask) {
    if (modMask & Clutter.ModifierType.MOD1_MASK) {
        if (sym === Clutter.KEY_Alt_L || sym === Clutter.KEY_Alt_R ||
            sym === Clutter.KEY_Meta_L || sym === Clutter.KEY_Meta_R ||
            sym === Clutter.KEY_ISO_Level3_Shift)
            return true;
    }
    if (modMask & (Clutter.ModifierType.SUPER_MASK | Clutter.ModifierType.MOD4_MASK)) {
        if (sym === Clutter.KEY_Super_L || sym === Clutter.KEY_Super_R)
            return true;
    }
    if (modMask & Clutter.ModifierType.CONTROL_MASK) {
        if (sym === Clutter.KEY_Control_L || sym === Clutter.KEY_Control_R)
            return true;
    }
    return false;
}

export class AeroAltTabSwitcher {
    constructor(settings, peekManager, startMenu, flip3d) {
        this._settings = settings;
        this._peekManager = peekManager;
        this._startMenu = startMenu;
        this._flip3d = flip3d;

        this._isOpen = false;
        this._stickyMode = false;
        this._destroyed = false;
        this._boundActions = [];
        this._boundStickyActions = [];
        this._boundCycleActions = [];
        this._signals = [];

        this._overlay = null;
        this._closingOverlay = null;
        this._panel = null;
        this._glassBackdrop = null;
        this._grab = null;

        this._entries = [];
        this._cards = [];
        this._activeIndex = 0;
        this._cols = 1;
        this._modifierMask = 0;

        this._headerIconBin = null;
        this._headerTitleLabel = null;
        this._headerIconSize = 18;

        this._peekTimerId = 0;
        this._peekActive = false;
        this._winWatchSignals = [];
    }

    _isGlassTransparent() {
        try {
            return this._settings.get_boolean('enable-glass-transparency');
        } catch (_e) {
            return true;
        }
    }

    _clearWinWatchSignals() {
        for (const [obj, id] of this._winWatchSignals) {
            try { obj?.disconnect?.(id); } catch (_e) { /* ignore */ }
        }
        this._winWatchSignals = [];
    }

    _pruneEntry(entry, clone) {
        try {
            if (clone && !clone.is_finalized?.())
                clone.source = null;
        } catch (_e) { /* ignore */ }
        if (!this._isOpen)
            return;
        const idx = this._entries.indexOf(entry);
        if (idx < 0)
            return;
        this._entries.splice(idx, 1);
        const [card] = this._cards.splice(idx, 1);
        try {
            if (card && !card.is_finalized?.())
                card.destroy();
        } catch (_e) { /* ignore */ }
        if (this._entries.length === 0) {
            this.close(false, true);
            return;
        }
        if (this._activeIndex >= this._entries.length)
            this._activeIndex = this._entries.length - 1;
        this._applySelection(this._activeIndex, false);
    }

    get isOpen() {
        return this._isOpen;
    }

    _t(key, vars = null) {
        return t(getThemeLang(this._settings), key, vars);
    }

    _getWallpaperUri() {
        try {
            const bgSettings = new Gio.Settings({ schema_id: 'org.gnome.desktop.background' });
            const uri = bgSettings.get_string('picture-uri') || bgSettings.get_string('picture-uri-dark') || '';
            if (uri && uri.startsWith('file://'))
                return uri;
        } catch (_e) {
            // Ignore
        }
        return null;
    }

    enable() {
        this._destroyed = false;
        if (this._signals.length === 0) {
            const sub = (obj, sig, fn) => {
                if (!obj)
                    return;
                const id = obj.connect(sig, fn);
                this._signals.push([obj, id]);
            };
            sub(Main.overview, 'showing', () => this.close(false));
            sub(Main.layoutManager, 'monitors-changed', () => this.close(false));
        }
        this._syncKeybindings();
    }

    updateSettings() {
        if (this._destroyed)
            return;
        this._syncKeybindings();
        if (this._glassBackdrop) {
            this._glassBackdrop.updateGlass({
                tintHex: this._settings.get_string('glass-tint-color'),
                opacity: Math.min(0.82, this._settings.get_double('glass-opacity') + 0.10),
                blurRadius: this._settings.get_int('blur-radius'),
                streakIntensity: this._settings.get_double('streak-intensity'),
                transparent: this._isGlassTransparent(),
            });
        }
    }

    _isWin7ShortcutsEnabled() {
        try {
            return this._settings.get_boolean('enable-win7-shortcuts');
        } catch (_e) {
            return true;
        }
    }

    _getDefaultSwitcherHandler() {
        if (typeof Main.wm._startSwitcher === 'function')
            return Main.wm._startSwitcher.bind(Main.wm);
        if (typeof Main.wm._startAppSwitcher === 'function')
            return Main.wm._startAppSwitcher.bind(Main.wm);
        return null;
    }

    _getDefaultStickySwitcherHandler() {
        if (typeof Main.wm._startA11ySwitcher === 'function')
            return Main.wm._startA11ySwitcher.bind(Main.wm);
        return this._getDefaultSwitcherHandler();
    }

    _syncKeybindings() {
        const want = this._settings.get_boolean('enable-alt-tab-switcher');
        if (want && this._boundActions.length === 0) {
            for (const action of SWITCHER_ACTIONS) {
                try {
                    const handler = (...args) => {
                        const binding = args.find(a => a && typeof a.get_name === 'function') || null;
                        this._onKeybinding(action, binding, false);
                    };
                    Main.wm.setCustomKeybindingHandler(action, Shell.ActionMode.NORMAL, handler);
                    this._boundActions.push(action);
                } catch (e) {
                    logError(e, `[Aero7-Glass] Failed to bind Alt+Tab action: ${action}`);
                }
            }
        } else if (!want && this._boundActions.length > 0) {
            this.close(false, true);
            this._restoreDefaultKeybindings();
        }

        // Win7 Ctrl+Alt+Tab sticky switcher (replaces suppressed GNOME switch-panels binding)
        if (want && this._boundStickyActions.length === 0) {
            for (const action of STICKY_SWITCHER_ACTIONS) {
                try {
                    const handler = (...args) => {
                        const binding = args.find(a => a && typeof a.get_name === 'function') || null;
                        this._onKeybinding(action, binding, true);
                    };
                    Main.wm.setCustomKeybindingHandler(action, Shell.ActionMode.NORMAL, handler);
                    this._boundStickyActions.push(action);
                } catch (e) {
                    logError(e, `[Aero7-Glass] Failed to bind Ctrl+Alt+Tab sticky action: ${action}`);
                }
            }
        } else if (!want && this._boundStickyActions.length > 0) {
            this._restoreDefaultStickyKeybindings();
        }

        this._syncCycleKeybindings();
    }

    _syncCycleKeybindings() {
        const wantCycle = this._isWin7ShortcutsEnabled();
        if (wantCycle && this._boundCycleActions.length === 0) {
            for (const action of CYCLE_WINDOW_ACTIONS) {
                try {
                    const handler = (...args) => {
                        const binding = args.find(a => a && typeof a.get_name === 'function') || null;
                        const backward = Boolean(binding?.is_reversed?.()) || action.endsWith('-backward');
                        this._cycleWindowsInstant(backward);
                    };
                    Main.wm.setCustomKeybindingHandler(action, Shell.ActionMode.NORMAL, handler);
                    this._boundCycleActions.push(action);
                } catch (e) {
                    logError(e, `[Aero7-Glass] Failed to bind Alt+Esc cycle action: ${action}`);
                }
            }
        } else if (!wantCycle && this._boundCycleActions.length > 0) {
            this._restoreDefaultCycleKeybindings();
        }
    }

    _restoreDefaultKeybindings() {
        if (this._boundActions.length === 0)
            return;

        const defaultHandler = this._getDefaultSwitcherHandler();
        for (const action of this._boundActions) {
            try {
                Main.wm.setCustomKeybindingHandler(action, Shell.ActionMode.NORMAL, defaultHandler);
            } catch (e) {
                logError(e, `[Aero7-Glass] Failed to restore default keybinding handler: ${action}`);
            }
        }
        this._boundActions = [];
    }

    _restoreDefaultStickyKeybindings() {
        if (this._boundStickyActions.length === 0)
            return;

        const defaultHandler = this._getDefaultStickySwitcherHandler();
        for (const action of this._boundStickyActions) {
            try {
                Main.wm.setCustomKeybindingHandler(action, Shell.ActionMode.NORMAL, defaultHandler);
            } catch (e) {
                logError(e, `[Aero7-Glass] Failed to restore default sticky keybinding handler: ${action}`);
            }
        }
        this._boundStickyActions = [];
    }

    _restoreDefaultCycleKeybindings() {
        if (this._boundCycleActions.length === 0)
            return;

        const defaultHandler = this._getDefaultSwitcherHandler();
        for (const action of this._boundCycleActions) {
            try {
                Main.wm.setCustomKeybindingHandler(action, Shell.ActionMode.NORMAL, defaultHandler);
            } catch (e) {
                logError(e, `[Aero7-Glass] Failed to restore default cycle keybinding handler: ${action}`);
            }
        }
        this._boundCycleActions = [];
    }

    _cycleWindowsInstant(backward = false) {
        if (this._destroyed || this._isOpen || !this._isWin7ShortcutsEnabled())
            return;

        this._startMenu?.close(true);
        this._peekManager?.hideThumbnailsImmediate();

        const ws = global.workspace_manager.get_active_workspace();
        if (!ws)
            return;

        const wins = global.display.get_tab_list(Meta.TabList.NORMAL, ws).filter(w =>
            w && !w.skip_taskbar && !w.is_below?.() &&
            (w.get_window_type() === Meta.WindowType.NORMAL ||
             w.get_window_type() === Meta.WindowType.DIALOG)
        );
        if (wins.length === 0)
            return;

        // Sort into top-to-bottom Z-order (sort_windows_by_stacking returns bottom-to-top)
        let stacked = wins;
        if (typeof global.display.sort_windows_by_stacking === 'function') {
            try {
                const bottomToTop = global.display.sort_windows_by_stacking(wins);
                if (Array.isArray(bottomToTop) && bottomToTop.length === wins.length)
                    stacked = bottomToTop.slice().reverse();
            } catch (_e) {
                stacked = wins;
            }
        }

        if (stacked.length === 1) {
            try {
                Main.activateWindow(stacked[0]);
            } catch (_e) {
                // Window closed concurrently
            }
            return;
        }

        const focusWin = global.display.focus_window || null;
        const curIdx = focusWin ? stacked.indexOf(focusWin) : -1;

        if (!backward) {
            // Forward (Alt+Esc): lower the current top window to the bottom of Z-order and activate next
            if (curIdx >= 0) {
                const current = stacked[curIdx];
                const nextWin = stacked[(curIdx + 1) % stacked.length];
                try {
                    if (!current.minimized)
                        current.lower();
                } catch (_e) {
                    // Ignore lower failure
                }
                try {
                    Main.activateWindow(nextWin);
                } catch (_e) {
                    // Window closed concurrently
                }
            } else {
                try {
                    Main.activateWindow(stacked[0]);
                } catch (_e) {
                    // Ignore
                }
            }
        } else {
            // Backward (Shift+Alt+Esc): bring the bottom-most window in Z-order to the front
            const targetIdx = (curIdx === stacked.length - 1)
                ? stacked.length - 2
                : stacked.length - 1;
            const targetWin = stacked[targetIdx];
            if (targetWin) {
                try {
                    Main.activateWindow(targetWin);
                } catch (_e) {
                    // Window closed concurrently
                }
            }
        }
    }

    _onKeybinding(actionName, binding, forceSticky = false) {
        if (this._destroyed)
            return;

        const backward = Boolean(binding?.is_reversed?.()) || actionName.endsWith('-backward');
        const rawMask = typeof binding?.get_mask === 'function'
            ? binding.get_mask()
            : Clutter.ModifierType.MOD1_MASK;
        let ptrMods = 0;
        try {
            const [, , curMods] = global.get_pointer();
            ptrMods = curMods || 0;
        } catch (_e) {
            ptrMods = 0;
        }
        const ctrlHeld = Boolean(
            (rawMask & Clutter.ModifierType.CONTROL_MASK) ||
            (ptrMods & Clutter.ModifierType.CONTROL_MASK)
        );
        const sticky = Boolean(forceSticky || ctrlHeld);

        if (this._isOpen) {
            if (sticky) {
                this._stickyMode = true;
                this._modifierMask = 0;
            }
            this._step(backward ? -1 : 1);
            return;
        }

        const primaryMod = extractPrimaryModifier(rawMask);

        this.open({
            backward,
            modifierMask: primaryMod,
            fromKeybinding: true,
            sticky,
        });
    }

    openSticky(backward = false, monitor = null) {
        this.open({
            backward: Boolean(backward),
            monitor,
            fromKeybinding: false,
            sticky: true,
        });
    }

    _collectEntries() {
        const ws = global.workspace_manager.get_active_workspace();
        const tracker = Shell.WindowTracker.get_default();
        const wins = global.display.get_tab_list(Meta.TabList.NORMAL, ws).filter(w =>
            w && !w.skip_taskbar && !w.is_below?.() &&
            (w.get_window_type() === Meta.WindowType.NORMAL ||
             w.get_window_type() === Meta.WindowType.DIALOG)
        );

        const entries = wins.map(win => {
            const app = tracker.get_window_app(win);
            return {
                kind: 'window',
                win,
                app,
                title: win.get_title() || app?.get_name() || this._t('alttab.windowFallback'),
            };
        });

        // Trailing Windows 7 "Desktop" card
        entries.push({
            kind: 'desktop',
            win: null,
            app: null,
            title: this._t('alttab.desktop'),
        });

        return entries;
    }

    open(options = {}) {
        if (this._destroyed || this._isOpen)
            return;

        if (this._closingOverlay) {
            try {
                this._closingOverlay.remove_all_transitions();
                this._closingOverlay.destroy();
            } catch (_e) {
                // Ignore
            }
            this._closingOverlay = null;
        }

        // Dismiss competing Shell popups cleanly before acquiring modal grab
        this._startMenu?.close(true);
        if (this._flip3d?.isOpen)
            this._flip3d.close(false, true);
        this._peekManager?.hideThumbnailsImmediate();

        const monitor = options.monitor || getActiveMonitor();
        if (!monitor)
            return;

        const entries = this._collectEntries();
        if (entries.length === 0)
            return;

        const backward = Boolean(options.backward);
        const fromKeybinding = Boolean(options.fromKeybinding);
        this._stickyMode = Boolean(options.sticky);
        this._modifierMask = (!this._stickyMode && fromKeybinding)
            ? (options.modifierMask || Clutter.ModifierType.MOD1_MASK)
            : 0;

        // Initial Win7 Alt+Tab target selection:
        // - Multiple windows: index 1 (most recently used background window) or wrap on Shift+Alt+Tab
        // - Single focused window: Desktop card (index 1); single minimized window: restore it (index 0)
        // - Zero windows: Desktop card (index 0)
        const winCount = entries.length - 1;
        let initialIdx = 0;
        if (entries.length > 1) {
            if (backward) {
                initialIdx = entries.length - 1;
            } else if (winCount >= 2) {
                initialIdx = 1;
            } else {
                const onlyWin = entries[0].win;
                initialIdx = (onlyWin && onlyWin.has_focus?.() && !onlyWin.minimized) ? 1 : 0;
            }
        }

        this._entries = entries;
        this._activeIndex = initialIdx;
        this._isOpen = true;

        const workArea = getMonitorWorkArea(monitor, this._settings);
        const metrics = getMonitorMetrics(monitor, this._settings);
        const at = metrics.altTab;
        const stageScale = metrics.stageScale || 1;
        const margin = Math.round(12 * stageScale);
        const workInsets = getWorkAreaInsets(monitor, workArea);
        this._headerIconSize = at.headerIconSize;

        // Full-stage transparent click-outside backdrop so clicking ANY monitor dismisses cleanly
        const stageW = Math.max(global.stage.width || 0, monitor.x + monitor.width);
        const stageH = Math.max(global.stage.height || 0, monitor.y + monitor.height);
        this._overlay = new St.Widget({
            style_class: 'aero7-alttab-overlay',
            layout_manager: new Clutter.FixedLayout(),
            x: 0,
            y: 0,
            width: stageW,
            height: stageH,
            clip_to_allocation: true,
            reactive: true,
            can_focus: true,
        });

        this._overlay.connect('button-press-event', (_actor, event) => {
            // GNOME 49 / Clutter-17: event.get_source() returns null; use global.stage.get_event_actor(event)
            const src = global.stage.get_event_actor?.(event) ?? event.get_source?.();
            if (this._panel && src && (src === this._panel || this._panel.contains(src)))
                return Clutter.EVENT_PROPAGATE;
            if (this._panel) {
                try {
                    const [ex, ey] = event.get_coords();
                    const [px, py] = this._panel.get_transformed_position();
                    const [pw, ph] = this._panel.get_transformed_size();
                    if (ex >= px && ex <= px + pw && ey >= py && ey <= py + ph)
                        return Clutter.EVENT_PROPAGATE;
                } catch (_e) { /* ignore */ }
            }
            this.close(false);
            return Clutter.EVENT_STOP;
        });

        this._overlay.connect('scroll-event', (_actor, event) => {
            const dir = event.get_scroll_direction();
            if (dir === Clutter.ScrollDirection.DOWN || dir === Clutter.ScrollDirection.RIGHT) {
                this._step(1);
                return Clutter.EVENT_STOP;
            }
            if (dir === Clutter.ScrollDirection.UP || dir === Clutter.ScrollDirection.LEFT) {
                this._step(-1);
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });

        this._overlay.connect('key-press-event', (_actor, event) => this._onKeyPress(event));
        this._overlay.connect('key-release-event', (_actor, event) => this._onKeyRelease(event));

        // Centered Aero Glass switcher panel
        this._panel = new St.Widget({
            style_class: 'aero7-alttab-panel',
            layout_manager: new Clutter.BinLayout(),
            reactive: true,
        });

        this._glassBackdrop = createGlassBackdrop({
            styleClass: 'aero7-alttab-glass',
            blurRadius: this._settings.get_int('blur-radius'),
            brightness: 1.0,
            tintHex: this._settings.get_string('glass-tint-color'),
            opacity: Math.min(0.80, this._settings.get_double('glass-opacity') + 0.10),
            streakIntensity: this._settings.get_double('streak-intensity'),
            glossSplit: 0.40,
            rimStrength: 0.88,
            radius: 9.0,
            transparent: this._isGlassTransparent(),
        });
        this._panel.add_child(this._glassBackdrop.actor);

        const inner = new St.BoxLayout({
            style_class: 'aero7-alttab-inner',
            orientation: Clutter.Orientation.VERTICAL,
            x_align: Clutter.ActorAlign.CENTER,
        });

        // Top active window header (app icon + crisp white title)
        const topHeader = new St.BoxLayout({
            style_class: 'aero7-alttab-header',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._headerIconBin = new St.Bin({
            style_class: 'aero7-alttab-header-icon',
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._headerTitleLabel = new St.Label({
            style_class: 'aero7-alttab-active-title',
            text: '',
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._headerTitleLabel.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        topHeader.add_child(this._headerIconBin);
        topHeader.add_child(this._headerTitleLabel);
        inner.add_child(topHeader);

        // Compute per-monitor bounded card dimensions (prevents overflow on narrow/portrait/secondary monitors)
        const panelChromeW = Math.round(44 * stageScale);
        const maxSingleCardW = Math.max(
            Math.round(112 * stageScale),
            workArea.width - margin * 2 - panelChromeW
        );
        const effCardW = Math.min(at.cardWidth, maxSingleCardW);
        const widthRatio = effCardW < at.cardWidth ? (effCardW / Math.max(1, at.cardWidth)) : 1.0;
        const cardMetrics = {
            ...at,
            stageScale,
            cardWidth: effCardW,
            thumbWidth: Math.max(Math.round(80 * stageScale), Math.round(at.thumbWidth * widthRatio)),
            thumbHeight: Math.max(Math.round(50 * stageScale), Math.round(at.thumbHeight * widthRatio)),
        };

        // Compute multi-row grid column count within monitor safe width
        const maxGridW = Math.min(
            cardMetrics.maxPanelWidth,
            Math.max(cardMetrics.cardWidth + Math.round(28 * stageScale), workArea.width - margin * 2 - panelChromeW)
        );
        const unitW = cardMetrics.cardWidth + cardMetrics.cardSpacing;
        const maxCols = Math.max(1, Math.min(7, Math.floor((maxGridW - Math.round(16 * stageScale)) / Math.max(1, unitW))));
        this._cols = Math.min(entries.length, maxCols);

        const gridContentW = this._cols * cardMetrics.cardWidth + Math.max(0, this._cols - 1) * cardMetrics.cardSpacing;
        const maxTitleW = Math.max(
            cardMetrics.cardWidth - Math.round(16 * stageScale),
            gridContentW - cardMetrics.headerIconSize - Math.round(24 * stageScale)
        );
        this._headerTitleLabel.style = `max-width: ${maxTitleW}px;`;

        const rowsContainer = new St.BoxLayout({
            style_class: 'aero7-alttab-grid',
            orientation: Clutter.Orientation.VERTICAL,
            x_align: Clutter.ActorAlign.CENTER,
        });

        const wallUri = this._getWallpaperUri();
        this._cards = [];
        for (let rowStart = 0; rowStart < entries.length; rowStart += this._cols) {
            const rowBox = new St.BoxLayout({
                style_class: 'aero7-alttab-row',
                orientation: Clutter.Orientation.HORIZONTAL,
                x_align: Clutter.ActorAlign.CENTER,
                style: `spacing: ${cardMetrics.cardSpacing}px;`,
            });
            const rowEnd = Math.min(entries.length, rowStart + this._cols);
            for (let i = rowStart; i < rowEnd; i++) {
                const card = this._buildCard(entries[i], i, cardMetrics, monitor, wallUri);
                this._cards.push(card);
                rowBox.add_child(card);
            }
            rowsContainer.add_child(rowBox);
        }

        const totalRows = Math.ceil(entries.length / this._cols);
        const estRowH = cardMetrics.thumbHeight + cardMetrics.cardPadding * 2 + Math.round(16 * stageScale);
        const maxGridH = Math.max(
            estRowH,
            Math.min(
                cardMetrics.maxPanelHeight - Math.round(96 * stageScale),
                workArea.height - margin * 2 - Math.round(116 * stageScale)
            )
        );
        if (totalRows * estRowH > maxGridH) {
            const scroll = new St.ScrollView({
                style_class: 'aero7-alttab-scroll',
                overlay_scrollbars: true,
                hscrollbar_policy: St.PolicyType.NEVER,
                vscrollbar_policy: St.PolicyType.AUTOMATIC,
                style: `max-height: ${maxGridH}px;`,
            });
            scroll.set_child(rowsContainer);
            inner.add_child(scroll);
        } else {
            inner.add_child(rowsContainer);
        }

        const hintLabel = new St.Label({
            style_class: 'aero7-alttab-hint',
            text: this._t('alttab.hint'),
            x_align: Clutter.ActorAlign.CENTER,
        });
        inner.add_child(hintLabel);

        this._panel.add_child(inner);
        this._overlay.add_child(this._panel);
        Main.uiGroup.add_child(this._overlay);

        this._applySelection(this._activeIndex, false);

        // Center glass panel inside target monitor's safe work area with strict per-monitor clamping
        const [, natW] = this._panel.get_preferred_width(-1);
        const [, natH] = this._panel.get_preferred_height(-1);
        const reqW = Math.max(1, Math.ceil(natW));
        const reqH = Math.max(1, Math.ceil(natH));
        const desiredStageX = Math.round(workArea.x + (workArea.width - Math.min(reqW, workArea.width - margin * 2)) / 2);
        const desiredStageY = Math.round(workArea.y + (workArea.height - Math.min(reqH, workArea.height - margin * 2)) / 2);
        const clamped = clampRectToMonitor(desiredStageX, desiredStageY, reqW, reqH, monitor, workInsets, margin);
        if (clamped.width < reqW || clamped.height < reqH) {
            this._panel.set_size(clamped.width, clamped.height);
            if (this._glassBackdrop?.actor)
                this._glassBackdrop.actor.set_size(clamped.width, clamped.height);
        }
        this._panel.set_position(clamped.x, clamped.y);

        try {
            this._grab = Main.pushModal(this._overlay, {
                actionMode: Shell.ActionMode.SYSTEM_MODAL,
            });
            if (!this._grab) {
                this.close(false, true);
                return;
            }
            this._overlay.grab_key_focus();
        } catch (_e) {
            this._grab = null;
            this.close(false, true);
            return;
        }

        // Fast Alt+Tab tap: if the primary modifier was already released before modal grab completed,
        // activate immediately without flashing the popup (never auto-close in Ctrl+Alt+Tab sticky mode).
        if (!this._stickyMode && fromKeybinding && this._modifierMask) {
            try {
                const [, , curMods] = global.get_pointer();
                if ((curMods & this._modifierMask) === 0) {
                    this.close(true, true);
                    return;
                }
            } catch (_e) {
                // Keep popup open if pointer modifier query unavailable
            }
        }

        this._panel.opacity = 0;
        this._panel.ease({
            opacity: 255,
            duration: 120,
            mode: Clutter.AnimationMode.EASE_OUT_QUAD,
        });

        this._schedulePeek();
    }

    _buildCard(entry, index, at, monitor, wallUri) {
        const isDesktop = entry.kind === 'desktop';
        const card = new St.BoxLayout({
            style_class: 'aero7-alttab-card',
            orientation: Clutter.Orientation.VERTICAL,
            reactive: true,
            track_hover: true,
            width: at.cardWidth,
            style: `padding: ${at.cardPadding}px;`,
        });

        // Authentic Win7 TaskSwitcherWnd card: clean live thumbnail + bottom-right app icon badge
        // (active window title appears once in the single centered switcher header above the grid).
        const thumbStack = new St.Widget({
            style_class: 'aero7-alttab-thumb-frame',
            layout_manager: new Clutter.BinLayout(),
            width: at.thumbWidth,
            height: at.thumbHeight,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
            clip_to_allocation: true,
        });

        const previewBin = new St.Bin({
            x_expand: true,
            y_expand: true,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
        });

        const stageScale = at.stageScale || 1;
        if (isDesktop) {
            if (wallUri) {
                const safeUri = wallUri.replace(/"/g, '%22');
                const fitted = fitAspectSize(monitor.width, monitor.height, at.thumbWidth, at.thumbHeight, {
                    minW: Math.round(48 * stageScale),
                    minH: Math.round(30 * stageScale),
                });
                previewBin.set_child(new St.Widget({
                    style_class: 'aero7-alttab-desktop-thumb',
                    width: fitted.width,
                    height: fitted.height,
                    style: `background-image: url("${safeUri}"); background-size: ${fitted.width}px ${fitted.height}px; background-position: center;`,
                }));
            } else {
                const bgGroup = Main.layoutManager._backgroundGroup;
                let bgSource = bgGroup;
                try {
                    const monBg = Number.isInteger(monitor.index) ? bgGroup?.get_child_at_index?.(monitor.index) : null;
                    if (monBg && !monBg.is_finalized?.()) {
                        const [mw, mh] = monBg.get_size();
                        if (mw > 0 && mh > 0)
                            bgSource = monBg;
                    }
                } catch (_e) {
                    // Fall back to full background group
                }
                if (bgSource && !bgSource.is_finalized?.()) {
                    const [bw, bh] = bgSource.get_size();
                    const fitted = fitAspectSize(
                        bw > 0 ? bw : monitor.width,
                        bh > 0 ? bh : monitor.height,
                        at.thumbWidth,
                        at.thumbHeight,
                        { minW: Math.round(48 * stageScale), minH: Math.round(30 * stageScale) }
                    );
                    previewBin.set_child(new Clutter.Clone({
                        source: bgSource,
                        width: fitted.width,
                        height: fitted.height,
                    }));
                } else {
                    previewBin.set_child(new St.Icon({
                        icon_name: 'user-desktop',
                        icon_size: Math.round(at.badgeIconSize * 1.6),
                    }));
                }
            }
        } else {
            const winActor = entry.win?.get_compositor_private?.();
            if (winActor && !winActor.is_finalized?.()) {
                let [aw, ah] = winActor.get_size();
                if (aw <= 0 || ah <= 0) {
                    try {
                        const fr = entry.win.get_frame_rect();
                        aw = fr.width;
                        ah = fr.height;
                    } catch (_e) {
                        aw = 0;
                        ah = 0;
                    }
                }
                if (aw > 0 && ah > 0) {
                    const fitted = fitAspectSize(aw, ah, at.thumbWidth, at.thumbHeight, {
                        minW: Math.round(32 * stageScale),
                        minH: Math.round(20 * stageScale),
                    });
                    const stacked = createClonedWindowStack(
                        entry.win,
                        winActor,
                        fitted.width,
                        fitted.height,
                        this._settings
                    );
                    const clone = stacked.clone;
                    previewBin.set_child(stacked.actor);
                    const onGone = () => this._pruneEntry(entry, clone);
                    try {
                        const id1 = entry.win.connect('unmanaged', onGone);
                        if (id1)
                            this._winWatchSignals.push([entry.win, id1]);
                    } catch (_e) { /* ignore */ }
                    try {
                        const id2 = winActor.connect('destroy', onGone);
                        if (id2)
                            this._winWatchSignals.push([winActor, id2]);
                    } catch (_e) { /* ignore */ }
                } else if (entry.app) {
                    previewBin.set_child(entry.app.create_icon_texture(Math.round(at.badgeIconSize * 1.6)));
                }
            } else if (entry.app) {
                previewBin.set_child(entry.app.create_icon_texture(Math.round(at.badgeIconSize * 1.6)));
            }
        }
        thumbStack.add_child(previewBin);

        // Signature Windows 7 bottom-right app icon badge over thumbnail
        const badgeWrap = new St.Bin({
            style_class: 'aero7-alttab-thumb-badge',
            x_expand: true,
            y_expand: true,
            x_align: Clutter.ActorAlign.END,
            y_align: Clutter.ActorAlign.END,
            reactive: false,
        });
        if (isDesktop) {
            badgeWrap.set_child(new St.Icon({
                icon_name: 'user-desktop',
                icon_size: at.badgeIconSize,
            }));
        } else if (entry.app) {
            badgeWrap.set_child(entry.app.create_icon_texture(at.badgeIconSize));
        }
        thumbStack.add_child(badgeWrap);
        card.add_child(thumbStack);

        card.connect('enter-event', () => {
            const curIdx = this._entries.indexOf(entry);
            if (this._isOpen && curIdx >= 0 && curIdx !== this._activeIndex)
                this._applySelection(curIdx, true);
            return Clutter.EVENT_PROPAGATE;
        });

        card.connect('button-press-event', (_actor, event) => {
            if (event.get_button() === 1) {
                const curIdx = this._entries.indexOf(entry);
                if (curIdx >= 0)
                    this._activeIndex = curIdx;
                this.close(true);
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });

        return card;
    }

    _step(delta) {
        if (this._entries.length <= 1)
            return;
        const n = this._entries.length;
        const next = ((this._activeIndex + delta) % n + n) % n;
        this._applySelection(next, true);
    }

    _applySelection(index, triggerPeek = true) {
        if (this._cards.length === 0 || index < 0 || index >= this._cards.length)
            return;
        this._activeIndex = index;

        for (let i = 0; i < this._cards.length; i++) {
            if (i === index)
                this._cards[i].add_style_class_name('selected');
            else
                this._cards[i].remove_style_class_name('selected');
        }

        const entry = this._entries[index];
        if (this._headerTitleLabel && entry)
            this._headerTitleLabel.text = entry.title;

        if (this._headerIconBin && entry) {
            if (entry.kind === 'desktop') {
                this._headerIconBin.set_child(new St.Icon({
                    icon_name: 'user-desktop',
                    icon_size: this._headerIconSize,
                }));
            } else if (entry.app) {
                this._headerIconBin.set_child(entry.app.create_icon_texture(this._headerIconSize));
            } else {
                this._headerIconBin.set_child(new St.Icon({
                    icon_name: 'application-x-executable',
                    icon_size: this._headerIconSize,
                }));
            }
        }

        if (triggerPeek)
            this._schedulePeek();
    }

    _cancelPeekTimer() {
        if (this._peekTimerId) {
            GLib.Source.remove(this._peekTimerId);
            this._peekTimerId = 0;
        }
    }

    _schedulePeek() {
        this._cancelPeekTimer();
        if (!this._isOpen || !this._peekManager)
            return;
        if (!this._settings.get_boolean('enable-aero-peek'))
            return;

        const delayMs = this._peekActive ? 110 : 420;
        this._peekTimerId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, delayMs, () => {
            this._peekTimerId = 0;
            if (!this._isOpen || this._destroyed)
                return GLib.SOURCE_REMOVE;
            const entry = this._entries[this._activeIndex];
            if (!entry)
                return GLib.SOURCE_REMOVE;
            this._peekActive = true;
            this._peekManager.startAeroPeek(
                entry.kind === 'desktop' ? null : entry.win,
                { belowActor: this._overlay }
            );
            return GLib.SOURCE_REMOVE;
        });
    }

    _onKeyPress(event) {
        const sym = event.get_key_symbol();
        const state = event.get_state();

        if (sym === Clutter.KEY_Escape) {
            this.close(false);
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_Return || sym === Clutter.KEY_KP_Enter || sym === Clutter.KEY_space) {
            this.close(true);
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_Tab) {
            const shift = Boolean(state & Clutter.ModifierType.SHIFT_MASK);
            this._step(shift ? -1 : 1);
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_ISO_Left_Tab) {
            this._step(-1);
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_Right) {
            this._step(1);
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_Left) {
            this._step(-1);
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_Down) {
            this._step(this._cols);
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_Up) {
            this._step(-this._cols);
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_Home) {
            this._applySelection(0, true);
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_End) {
            this._applySelection(this._entries.length - 1, true);
            return Clutter.EVENT_STOP;
        }
        return Clutter.EVENT_STOP;
    }

    _onKeyRelease(event) {
        if (!this._isOpen || this._stickyMode || !this._modifierMask)
            return Clutter.EVENT_PROPAGATE;

        const sym = event.get_key_symbol();
        if (isKeySymbolForModifier(sym, this._modifierMask)) {
            this.close(true);
            return Clutter.EVENT_STOP;
        }

        try {
            const [, , mods] = global.get_pointer();
            if ((mods & this._modifierMask) === 0) {
                this.close(true);
                return Clutter.EVENT_STOP;
            }
        } catch (_e) {
            // Ignore pointer query failure
        }

        return Clutter.EVENT_PROPAGATE;
    }

    close(activateSelected, immediate = false) {
        if (!this._isOpen)
            return;
        this._isOpen = false;
        this._clearWinWatchSignals();

        this._cancelPeekTimer();
        if (this._peekActive) {
            this._peekActive = false;
            this._peekManager?.endAeroPeek();
        }

        const targetEntry = activateSelected ? this._entries[this._activeIndex] : null;
        this._modifierMask = 0;
        this._stickyMode = false;

        if (this._grab) {
            try {
                Main.popModal(this._grab);
            } catch (_e) {
                // Already popped
            }
            this._grab = null;
        }

        if (this._overlay) {
            const ov = this._overlay;
            const panel = this._panel;
            this._overlay = null;
            this._panel = null;
            this._glassBackdrop = null;
            if (immediate || !panel) {
                try {
                    panel?.remove_all_transitions();
                    ov.remove_all_transitions();
                    ov.destroy();
                } catch (_e) {
                    // Ignore
                }
            } else {
                this._closingOverlay = ov;
                panel.ease({
                    opacity: 0,
                    duration: 100,
                    mode: Clutter.AnimationMode.EASE_OUT_QUAD,
                    onComplete: () => {
                        if (this._closingOverlay === ov)
                            this._closingOverlay = null;
                        try { ov.destroy(); } catch (_e) { /* ignore */ }
                    },
                });
            }
        }

        this._entries = [];
        this._cards = [];
        this._headerIconBin = null;
        this._headerTitleLabel = null;

        if (targetEntry) {
            if (targetEntry.kind === 'desktop') {
                const ws = global.workspace_manager.get_active_workspace();
                for (const w of ws.list_windows()) {
                    if (!w.skip_taskbar && !w.minimized &&
                        (w.get_window_type() === Meta.WindowType.NORMAL ||
                         w.get_window_type() === Meta.WindowType.DIALOG))
                        w.minimize();
                }
            } else if (targetEntry.win) {
                try {
                    Main.activateWindow(targetEntry.win);
                } catch (_e) {
                    // Window closed concurrently
                }
            }
        }
    }

    destroy() {
        this._destroyed = true;
        this.close(false, true);
        if (this._closingOverlay) {
            try {
                this._closingOverlay.remove_all_transitions();
                this._closingOverlay.destroy();
            } catch (_e) {
                // Ignore
            }
            this._closingOverlay = null;
        }
        this._restoreDefaultKeybindings();
        this._restoreDefaultStickyKeybindings();
        this._restoreDefaultCycleKeybindings();
        for (const [obj, id] of this._signals) {
            try { obj.disconnect(id); } catch (_e) { /* ignore */ }
        }
        this._signals = [];
    }
}

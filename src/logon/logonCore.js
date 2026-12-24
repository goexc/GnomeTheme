// Aero7 Glass - Shared Windows 7 Ultimate (authui.dll / LogonUI) Pure ESM Orchestrator & Facade
// Zero desktop-manager & zero user-GSettings-schema dependency: runs standalone in both
// `unlock-dialog` (via AeroLockScreenStyler) and `gdm` (via aero7-logon@aero7-theme).
//
// Modular architecture (sibling ESM modules inside `src/logon/`):
//   - logonConstants.js  : 96-DPI metrics, colors, sprite IDs, i18n, DPI & unified IME helpers
//   - logonSprites.js    : cross-lock PNG Cairo surface cache, 9-slice, Win7 Cairo painters & aurora backdrop
//   - logonChrome.js     : 4-corner & bottom brand/IME bar, A11y/Power/IME/Session Win32 menus
//   - logonUserWall.js   : user identity header, GDM horizontal pillow tile wall, Switch/Other User form
//   - logonAuthPrompt.js : AuthPrompt dressing, 9-slice entry, 1x21px 530ms caret, spinner & error views

import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {
    DIALOG_CLASS,
    GDM_DIALOG_CLASS,
    FLOATING_PROMPT_CLASS,
    LOGON_STRINGS,
    _getSelfContainedMonitorMetrics,
    _logOnce,
    _resolveLogonExplicitScale,
    computeLockScreenGlassStyles,
    computeLogonLayoutMetrics,
    detectLogonLanguage,
    resolveBrandWatermarkPath,
    resolveLogonSpritePath,
    resolveLogonSpriteUri,
    resolveLogonWallpaperUri,
} from './logonConstants.js';
import {
    applyCrispAuroraBackground,
    clearBackgroundChildBlurs,
    drawCenteredSurface,
    drawNineSliceSurface,
    getSpriteUri,
    loadPngSurface,
    raiseBackdropActorsTopmost,
} from './logonSprites.js';
import {
    buildBottomChrome,
    buildTopLeftLanguageBar,
    closeActivePopup,
    destroyCornerChrome,
    disconnectInputSourceManager,
    getAvailableGdmSessions,
    hideTopPanel,
    isPowerActionExplicitlyDenied,
    reapplySelectedGdmSession,
    restoreTopPanel,
    toggleA11yMenu,
    updateImeIndicator,
    watchGdmGreeterSession,
} from './logonChrome.js';
import {
    buildOtherUserForm,
    buildSwitchUserCapsule,
    buildWin7IdentityHeader,
    destroyGdmUserWall,
    invokeSwitchUser,
    refreshWin7IdentityHeader,
    resolveActiveUser,
    resolveUserDisplayName,
    syncGdmUserWallVisibility,
} from './logonUserWall.js';
import {
    buildSubmitButton,
    dismissErrorState,
    dressAuthPrompt,
    handleAuthPromptKeyPress,
    mapLogonAuthErrorMessage,
    queueCaretRepaint,
    removeAuthPromptInjections,
    setAuthUiState,
    stopCaretBlink,
    stopSpinnerAnimation,
    syncCapsLockBalloon,
    wrapWin7EditFrame,
} from './logonAuthPrompt.js';

export {
    LOGON_STRINGS,
    _resolveLogonExplicitScale,
    computeLockScreenGlassStyles,
    detectLogonLanguage,
    mapLogonAuthErrorMessage,
    resolveBrandWatermarkPath,
    resolveLogonSpritePath,
    resolveLogonSpriteUri,
    resolveLogonWallpaperUri,
};

// === SHARED WIN7 LOGON ENGINE ===

export class Win7LogonEngine {
    constructor({ mode = 'unlock-dialog', extensionPath = null, settings = null, lang = null, translate = null } = {}) {
        this._mode = mode === 'gdm' ? 'gdm' : 'unlock-dialog';
        this._extensionPath = extensionPath || null;
        this._settings = settings || null;
        this._langOverride = lang || null;
        this._translateFn = typeof translate === 'function' ? translate : null;

        this._enabled = false;
        this._destroyed = false;
        this._circuitTripped = false;
        this._switchingUser = false;

        this._signals = [];
        this._dialogSignals = [];
        this._authPromptSignals = [];
        this._ismSignals = [];
        this._userWallSignals = [];
        this._greeterSignals = [];
        this._timers = new Set();

        this._styledActors = new Map();
        this._hiddenStockActors = new Map();
        this._modifiedBlurs = new Map();
        this._savedPeekIconStates = new Map();
        this._injectedActors = new Set();
        this._spriteCache = new Map();
        this._pngSurfaceCache = new Map();
        this._pngCacheDpiSignature = '';

        this._activeDialog = null;
        this._overlayParent = null;
        this._styledAuthPrompt = null;
        this._currentStyles = null;
        this._lastScaleKey = '';
        this._renderedIdentityKey = '';

        // Injected subtrees
        this._backdropActors = [];
        this._watchedBgGroup = null;
        this._win7IdentityBox = null;
        this._win7AvatarWrap = null;
        this._win7UsernameLabel = null;
        this._win7StatusLabel = null;
        this._entryLeftSpacer = null;
        this._entryBgCanvas = null;
        this._entryCaretCanvas = null;
        this._submitButton = null;
        this._capsLockBalloon = null;
        this._capsLockOverlay = null;
        this._otherUserFormBox = null;
        this._otherUserNameEntry = null;
        this._otherUserPassEntry = null;
        this._otherUserSubmitBtn = null;
        this._switchUserRow = null;
        this._spinnerRow = null;
        this._spinnerCanvas = null;
        this._spinnerLabel = null;
        this._spinnerTimerId = 0;
        this._spinnerPhase = 0;
        this._caretBlinkTimerId = 0;
        this._caretBlinkEntry = null;
        this._caretBlinkVisible = true;
        this._caretWiredEntries = new WeakSet();
        this._caretCanvasByEntry = new WeakMap();
        this._errorBox = null;
        this._errorLabel = null;
        this._errorOkBtn = null;
        this._authUiState = 'input';
        this._refocusEntryOnPrompt = false;

        // Corner & bottom chrome
        this._topLeftChrome = null;
        this._imeBtn = null;
        this._imeLabel = null;
        this._bottomChrome = null;
        this._a11yBtn = null;
        this._sessionBtn = null;
        this._netBtn = null;
        this._netIcon = null;
        this._netState = null;
        this._powerMainBtn = null;
        this._powerArrowBtn = null;

        // GDM horizontal user tile wall & Win7 Switch/Other User state machine
        this._gdmUserWall = null;
        this._gdmTileButtons = [];
        this._gdmOtherUserMode = false;
        this._enteringOtherUserMode = false;
        this._userChoseSwitch = false;
        this._autoSelectedSingleUser = false;
        this._pendingOtherUserPassword = null;
        this._userSelectedGdmSessionId = null;
        this._watchedGreeter = null;
        this._reapplyingGdmSession = false;

        // Async logind CanHibernate capability cache & HighContrast theme restore state
        this._canHibernateCache = null;
        this._canHibernateProbing = false;
        this._savedPreHighContrastTheme = null;

        // Active popup menu (A11y / Power / IME / Session)
        this._activePopupKind = null;
        this._popupBackdrop = null;
        this._popupMenu = null;
        this._popupStageKeyId = 0;
        this._popupReturnFocus = null;

        this._ism = null;
        this._savedPanelState = null;
    }

    // === I18N & SETTINGS HELPERS ===

    _resolveLang() {
        if (this._langOverride && this._langOverride !== 'auto')
            return this._langOverride;
        if (this._settings) {
            try {
                const code = this._settings.get_string('theme-language');
                if (code && code !== 'auto' && Object.prototype.hasOwnProperty.call(LOGON_STRINGS, code))
                    return code;
            } catch (err) {
                _logOnce('read-theme-lang', err, 'Failed to read theme-language setting');
            }
        }
        return detectLogonLanguage();
    }

    _t(key) {
        const lang = this._resolveLang();
        if (this._translateFn) {
            try {
                const res = this._translateFn(`logon.${key}`, lang);
                if (res && res !== `logon.${key}` && res !== lang)
                    return res;
            } catch (err) {
                _logOnce(`tr:${key}`, err, `Custom translate failed for logon.${key}`);
            }
        }
        const dict = LOGON_STRINGS[lang] || LOGON_STRINGS.en;
        return dict[key] ?? LOGON_STRINGS.en[key] ?? key;
    }

    _isEnabledBySettings() {
        if (this._mode === 'gdm' || !this._settings)
            return true;
        try {
            return Boolean(this._settings.get_boolean('enable-lockscreen-style'));
        } catch (err) {
            _logOnce('read-enable-lock', err, 'Failed to read enable-lockscreen-style');
            return true;
        }
    }

    _readGlassSettings() {
        let tintHex = '#246BB2';
        let glassOpacity = 0.34;
        if (this._settings) {
            try {
                tintHex = this._settings.get_string('glass-tint-color') || tintHex;
                glassOpacity = this._settings.get_double('glass-opacity');
            } catch (err) {
                _logOnce('read-glass-settings', err, 'Failed to read glass tint/opacity');
            }
        }
        return { tintHex, glassOpacity };
    }

    _getLayoutMetrics() {
        return computeLogonLayoutMetrics(this._mode, this._resolveLang(), this._settings);
    }

    // === SIGNAL, TIMER & CIRCUIT-BREAKER INFRASTRUCTURE ===

    _sub(list, obj, signal, handler) {
        if (!obj || typeof obj.connect !== 'function')
            return 0;
        try {
            const id = obj.connect(signal, (...args) => {
                if (!this._enabled || this._circuitTripped || this._destroyed)
                    return undefined;
                try {
                    return handler(...args);
                } catch (err) {
                    this._tripCircuitBreaker(err, `signal:${signal}`);
                    return undefined;
                }
            });
            if (id)
                list.push([obj, id]);
            return id;
        } catch (err) {
            _logOnce(`sub:${signal}`, err, `Failed to connect signal ${signal}`);
            return 0;
        }
    }

    _disconnectList(list) {
        for (const [obj, id] of list) {
            try {
                if (obj && !obj.is_finalized?.())
                    obj.disconnect?.(id);
            } catch (err) {
                _logOnce('disconnect', err, 'Signal disconnect on disposed object');
            }
        }
        list.length = 0;
    }

    _trackInjected(actor) {
        if (actor)
            this._injectedActors.add(actor);
        return actor;
    }

    _scheduleIdle(fn) {
        const id = GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
            this._timers.delete(id);
            if (!this._enabled || this._circuitTripped || this._destroyed)
                return GLib.SOURCE_REMOVE;
            try {
                fn();
            } catch (err) {
                this._tripCircuitBreaker(err, 'idle-callback');
            }
            return GLib.SOURCE_REMOVE;
        });
        this._timers.add(id);
        return id;
    }

    _scheduleTimeout(ms, fn) {
        const id = GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
            this._timers.delete(id);
            if (!this._enabled || this._circuitTripped || this._destroyed)
                return GLib.SOURCE_REMOVE;
            try {
                fn();
            } catch (err) {
                this._tripCircuitBreaker(err, 'timeout-callback');
            }
            return GLib.SOURCE_REMOVE;
        });
        this._timers.add(id);
        return id;
    }

    _clearTimers() {
        stopSpinnerAnimation(this);
        stopCaretBlink(this, true);
        for (const id of this._timers) {
            try {
                GLib.Source.remove(id);
            } catch (err) {
                _logOnce('timer-rm', err, 'Failed to remove GLib timer');
            }
        }
        this._timers.clear();
    }

    _tripCircuitBreaker(err, context) {
        if (this._circuitTripped)
            return;
        this._circuitTripped = true;
        _logOnce(`breaker:${context}`, err, `Circuit breaker tripped (${this._mode}/${context}) — restoring stock GNOME UI`);
        try {
            this.destroy();
        } catch (restoreErr) {
            _logOnce('breaker-restore', restoreErr, 'Secondary error during circuit-breaker restore');
        }
    }

    // === PUBLIC LIFECYCLE ===

    enable() {
        if (this._enabled)
            return;
        if (this._mode === 'gdm' && Main.sessionMode?.currentMode !== 'gdm')
            return;

        this._destroyed = false;
        this._circuitTripped = false;
        this._enabled = true;

        try {
            const onStateChange = () => this._applyIfActive(false);
            const onSettingsChange = () => this._applyIfActive(true);

            if (Main.screenShield) {
                this._sub(this._signals, Main.screenShield, 'active-changed', onStateChange);
                this._sub(this._signals, Main.screenShield, 'locked-changed', onStateChange);
                this._sub(this._signals, Main.screenShield, 'lock-screen-shown', onStateChange);
            }
            if (Main.layoutManager) {
                this._sub(this._signals, Main.layoutManager, 'monitors-changed', () => {
                    const monInfo = _getSelfContainedMonitorMetrics(Main.layoutManager?.primaryMonitor, this._settings);
                    if (this._pngCacheDpiSignature && this._pngCacheDpiSignature !== monInfo.dpiSignature) {
                        this._pngSurfaceCache.clear();
                        this._pngCacheDpiSignature = '';
                    }
                    if (this._activeDialog)
                        this._applyIfActive(true);
                });
                if (this._mode === 'gdm') {
                    this._sub(this._signals, Main.layoutManager, 'startup-complete', () => {
                        this._scheduleIdle(() => this._applyIfActive(false));
                    });
                }
            }
            if (Main.sessionMode) {
                this._sub(this._signals, Main.sessionMode, 'updated', () => {
                    if (this._mode === 'gdm' && Main.sessionMode?.currentMode !== 'gdm') {
                        this._restoreAll();
                        return;
                    }
                    this._applyIfActive(false);
                });
            }
            if (this._settings) {
                this._sub(this._signals, this._settings, 'changed::glass-tint-color', onSettingsChange);
                this._sub(this._signals, this._settings, 'changed::glass-opacity', onSettingsChange);
                this._sub(this._signals, this._settings, 'changed::enable-lockscreen-style', onSettingsChange);
                this._sub(this._signals, this._settings, 'changed::theme-language', onSettingsChange);
                this._sub(this._signals, this._settings, 'changed::adaptive-dpi-scaling', onSettingsChange);
                const schema = this._settings.settings_schema;
                if (!schema || typeof schema.has_key !== 'function' || schema.has_key('ui-scale-factor'))
                    this._sub(this._signals, this._settings, 'changed::ui-scale-factor', onSettingsChange);
            }

            this._applyIfActive(false);

            if (this._mode === 'gdm' && !this._activeDialog) {
                this._scheduleIdle(() => this._applyIfActive(false));
                this._scheduleTimeout(250, () => {
                    if (!this._activeDialog)
                        this._applyIfActive(false);
                });
                this._scheduleTimeout(1000, () => {
                    if (!this._activeDialog)
                        this._applyIfActive(false);
                });
            }
        } catch (err) {
            this._tripCircuitBreaker(err, 'enable');
        }
    }

    updateSettings(options = null) {
        if (options && typeof options === 'object') {
            if ('lang' in options)
                this._langOverride = options.lang || null;
            if ('translate' in options && typeof options.translate === 'function')
                this._translateFn = options.translate;
        }
        if (!this._enabled || this._circuitTripped)
            return;
        try {
            this._spriteCache.clear();
            this._pngSurfaceCache.clear();
            this._pngCacheDpiSignature = '';
            this._renderedIdentityKey = '';
            this._applyIfActive(true);
        } catch (err) {
            this._tripCircuitBreaker(err, 'updateSettings');
        }
    }

    // === STOCK ACTOR STYLE / VISIBILITY RESTORATION ===

    _applyActorStyle(actor, styleClass, inlineStyle = null) {
        if (!actor || actor.is_finalized?.())
            return;

        let rec = this._styledActors.get(actor);
        if (!rec) {
            let originalStyle = null;
            try {
                originalStyle = typeof actor.get_style === 'function' ? actor.get_style() : (actor.style ?? null);
            } catch (err) {
                _logOnce('get-style', err, 'Failed to read original actor style');
            }
            rec = { styleClasses: new Set(), hasInlineStyle: false, originalStyle };
            this._styledActors.set(actor, rec);
        }

        try {
            if (styleClass) {
                actor.add_style_class_name?.(styleClass);
                rec.styleClasses.add(styleClass);
            }
            if (inlineStyle !== null) {
                rec.hasInlineStyle = true;
                if (typeof actor.set_style === 'function')
                    actor.set_style(inlineStyle);
                else
                    actor.style = inlineStyle;
            }
        } catch (err) {
            _logOnce('apply-style', err, `Failed to style actor ${styleClass || ''}`);
        }
    }

    _restoreActor(actor) {
        const rec = this._styledActors.get(actor);
        if (!rec)
            return;
        this._styledActors.delete(actor);

        if (!actor || actor.is_finalized?.())
            return;
        try {
            for (const cls of rec.styleClasses)
                actor.remove_style_class_name?.(cls);
            if (rec.hasInlineStyle) {
                if (typeof actor.set_style === 'function')
                    actor.set_style(rec.originalStyle);
                else
                    actor.style = rec.originalStyle;
            }
        } catch (err) {
            _logOnce('restore-style', err, 'Failed to restore actor style');
        }
    }

    _hideStockActor(actor) {
        if (!actor || actor.is_finalized?.())
            return;
        if (!this._hiddenStockActors.has(actor))
            this._hiddenStockActors.set(actor, { visible: Boolean(actor.visible), opacity: actor.opacity });
        try {
            actor.visible = false;
        } catch (err) {
            _logOnce('hide-actor', err, 'Failed to hide stock actor');
        }
    }

    _unhideStockActor(actor) {
        if (!actor || actor.is_finalized?.())
            return;
        const saved = this._hiddenStockActors.get(actor);
        if (!saved)
            return;
        this._hiddenStockActors.delete(actor);
        try {
            actor.visible = saved.visible;
            if (Number.isFinite(saved.opacity))
                actor.opacity = saved.opacity;
        } catch (err) {
            _logOnce('unhide-actor', err, 'Failed to unhide stock actor');
        }
    }

    _restoreHiddenStockActors() {
        for (const [actor, saved] of this._hiddenStockActors.entries()) {
            try {
                if (actor && !actor.is_finalized?.()) {
                    actor.visible = saved.visible;
                    if (Number.isFinite(saved.opacity))
                        actor.opacity = saved.opacity;
                }
            } catch (err) {
                _logOnce('restore-hidden', err, 'Failed to restore stock actor visibility');
            }
        }
        this._hiddenStockActors.clear();
    }

    _hidePasswordPeekIcon(passwordEntry) {
        if (!passwordEntry || passwordEntry.is_finalized?.())
            return;
        if (!this._savedPeekIconStates.has(passwordEntry)) {
            let origPeek = true;
            try {
                if ('show_peek_icon' in passwordEntry)
                    origPeek = Boolean(passwordEntry.show_peek_icon);
            } catch (err) {
                _logOnce('read-peek', err, 'Unable to read show_peek_icon');
            }
            this._savedPeekIconStates.set(passwordEntry, { origPeek });
        }
        try {
            if ('show_peek_icon' in passwordEntry)
                passwordEntry.show_peek_icon = false;
        } catch (err) {
            _logOnce('set-peek', err, 'Unable to disable show_peek_icon');
        }
        try {
            if (passwordEntry.secondary_icon && !passwordEntry.secondary_icon.is_finalized?.())
                this._hideStockActor(passwordEntry.secondary_icon);
        } catch (err) {
            _logOnce('hide-secondary-icon', err, 'Unable to hide password secondary_icon');
        }
    }

    _restorePasswordPeekIcons() {
        for (const [entry, saved] of this._savedPeekIconStates.entries()) {
            try {
                if (entry && !entry.is_finalized?.() && 'show_peek_icon' in entry)
                    entry.show_peek_icon = saved.origPeek;
            } catch (err) {
                _logOnce('restore-peek', err, 'Unable to restore show_peek_icon');
            }
        }
        this._savedPeekIconStates.clear();
    }

    _resolveOverlayParent(dialog) {
        if (this._mode === 'gdm')
            return dialog?.get_parent?.() || Main.screenShield?._lockDialogGroup || Main.layoutManager?.screenShieldGroup || dialog;
        return dialog;
    }

    _bypassClockCurtain(dialog) {
        if (this._mode !== 'unlock-dialog' || !dialog || dialog.is_finalized?.() || this._switchingUser)
            return;
        if (dialog._clock && !dialog._clock.is_finalized?.()) {
            this._hideStockActor(dialog._clock);
            try {
                dialog._clock.opacity = 0;
            } catch (err) {
                _logOnce('clock-opacity', err, 'Failed to zero clock opacity');
            }
        }
        try {
            if (typeof dialog._showPrompt === 'function' && dialog._activePage !== dialog._promptBox)
                dialog._showPrompt();
        } catch (err) {
            _logOnce('bypass-show-prompt', err, 'Failed to call UnlockDialog._showPrompt()');
        }
        try {
            if (dialog._adjustment && !dialog._adjustment.is_finalized?.()) {
                dialog._adjustment.remove_transition?.('value');
                if (dialog._adjustment.value < 0.999)
                    dialog._adjustment.value = 1;
            }
        } catch (err) {
            _logOnce('bypass-adjustment', err, 'Failed to snap UnlockDialog adjustment');
        }
    }

    // === MODULE FACADE DELEGATES ===

    _getSpriteUri(filename) { return getSpriteUri(this, filename); }
    _loadPngSurface(filename) { return loadPngSurface(this, filename); }
    _drawNineSliceSurface(cr, surface, dstW, dstH, opts) { return drawNineSliceSurface(cr, surface, dstW, dstH, opts); }
    _drawCenteredSurface(cr, surface, dstW, dstH, tw, th, sx, sy) { return drawCenteredSurface(cr, surface, dstW, dstH, tw, th, sx, sy); }
    _resolveUserDisplayName(user) { return resolveUserDisplayName(this, user); }
    _buildWin7IdentityHeader(dialog, authPrompt, m) { return buildWin7IdentityHeader(this, dialog, authPrompt, m); }
    _refreshWin7IdentityHeader(dialog, authPrompt, m) { return refreshWin7IdentityHeader(this, dialog, authPrompt, m); }
    _buildSubmitButton(authPrompt, m, onCustomClick = null) { return buildSubmitButton(this, authPrompt, m, onCustomClick); }
    _wrapWin7EditFrame(entry, m) { return wrapWin7EditFrame(this, entry, m); }
    _setAuthUiState(authPrompt, nextState, errorText = null) { return setAuthUiState(this, authPrompt, nextState, errorText); }
    _buildSwitchUserCapsule(dialog, m, styles) { return buildSwitchUserCapsule(this, dialog, m, styles); }
    _buildOtherUserForm(dialog, authPrompt, m) { return buildOtherUserForm(this, dialog, authPrompt, m); }
    _invokeSwitchUser(dialog) { return invokeSwitchUser(this, dialog); }
    _resolveActiveUser(dialog, authPrompt) { return resolveActiveUser(dialog, authPrompt); }
    _syncCapsLockBalloon(authPrompt) { return syncCapsLockBalloon(this, authPrompt); }
    _toggleA11yMenu(dialog, anchor, m) { return toggleA11yMenu(this, dialog, anchor, m); }
    _closeActivePopup(opts) { return closeActivePopup(this, opts); }
    _isPowerActionExplicitlyDenied(sysActions, action) { return isPowerActionExplicitlyDenied(sysActions, action); }
    _watchGdmGreeterSession(dialog) { return watchGdmGreeterSession(this, dialog); }
    _reapplySelectedGdmSession(dialog) { return reapplySelectedGdmSession(this, dialog); }

    // === DIALOG WATCHING & ORCHESTRATION ===

    _watchDialog(dialog) {
        this._disconnectList(this._dialogSignals);
        this._disconnectList(this._greeterSignals);
        this._watchedGreeter = null;
        this._activeDialog = dialog;
        this._overlayParent = this._resolveOverlayParent(dialog);
        if (this._mode === 'gdm')
            watchGdmGreeterSession(this, dialog);

        this._sub(this._dialogSignals, dialog, 'destroy', () => {
            if (this._activeDialog === dialog)
                this._restoreAll();
        });

        const scheduleRefresh = () => {
            if (this._enabled && !this._circuitTripped && this._activeDialog === dialog) {
                this._scheduleIdle(() => {
                    if (this._enabled && !this._circuitTripped && this._activeDialog === dialog)
                        this._applyIfActive(false);
                });
            }
        };

        if (this._mode === 'unlock-dialog') {
            if (dialog._promptBox) {
                this._sub(this._dialogSignals, dialog._promptBox, 'child-added', scheduleRefresh);
                this._sub(this._dialogSignals, dialog._promptBox, 'notify::visible', scheduleRefresh);
            }
            if (dialog._stack) {
                this._sub(this._dialogSignals, dialog._stack, 'notify::visible-child', scheduleRefresh);
                this._sub(this._dialogSignals, dialog._stack, 'child-added', scheduleRefresh);
            }
            if (dialog._adjustment) {
                this._sub(this._dialogSignals, dialog._adjustment, 'notify::value', () => {
                    if (!this._switchingUser && dialog._adjustment.value < 0.99)
                        this._scheduleIdle(() => this._bypassClockCurtain(dialog));
                });
            }
            if (dialog._clock) {
                this._sub(this._dialogSignals, dialog._clock, 'notify::visible', () => {
                    if (!this._switchingUser && dialog._clock.visible)
                        this._scheduleIdle(() => this._bypassClockCurtain(dialog));
                });
            }
        } else {
            if (dialog._userSelectionBox)
                this._sub(this._dialogSignals, dialog._userSelectionBox, 'notify::visible', scheduleRefresh);
            if (dialog._authPrompt) {
                this._sub(this._dialogSignals, dialog._authPrompt, 'notify::visible', () => {
                    scheduleRefresh();
                    if (this._sessionBtn && !this._sessionBtn.is_finalized?.()) {
                        const sessions = getAvailableGdmSessions(this, dialog);
                        this._sessionBtn.visible = Boolean(dialog._authPrompt?.visible && sessions.length > 1);
                    }
                });
            }
            if (dialog._userList) {
                this._sub(this._dialogSignals, dialog._userList, 'item-added', () => {
                    this._scheduleIdle(() => this._applyIfActive(false));
                });
            }
            if (dialog._userManager) {
                this._sub(this._dialogSignals, dialog._userManager, 'user-added', scheduleRefresh);
                this._sub(this._dialogSignals, dialog._userManager, 'user-removed', scheduleRefresh);
                this._sub(this._dialogSignals, dialog._userManager, 'user-changed', scheduleRefresh);
            }
        }

        const handleDialogKeyEvent = (event) => {
            if (!event)
                return Clutter.EVENT_PROPAGATE;
            const sym = event.get_key_symbol();
            const mods = event.get_state?.() ?? 0;
            // Authentic Win7 Win+U shortcut opens/toggles centered Ease of Access modal dialog
            if ((mods & Clutter.ModifierType.MOD4_MASK) && (sym === Clutter.KEY_u || sym === Clutter.KEY_U)) {
                this._toggleA11yMenu(dialog, this._a11yBtn, this._getLayoutMetrics());
                return Clutter.EVENT_STOP;
            }
            if (!this._activePopupKind) {
                const isErrorDismissKey =
                    sym === Clutter.KEY_Return ||
                    sym === Clutter.KEY_KP_Enter ||
                    sym === Clutter.KEY_space ||
                    sym === Clutter.KEY_Escape;
                if (this._authUiState === 'error' && isErrorDismissKey) {
                    const promptActor = dialog._authPrompt || dialog._promptBox?._authPrompt || this._styledAuthPrompt;
                    if (promptActor && !promptActor.is_finalized?.()) {
                        dismissErrorState(this, promptActor);
                        return Clutter.EVENT_STOP;
                    }
                }
                if (sym === Clutter.KEY_Escape) {
                    const promptActor = dialog._authPrompt || dialog._promptBox?._authPrompt || this._styledAuthPrompt;
                    return handleAuthPromptKeyPress(this, dialog, promptActor, event);
                }
            }
            return Clutter.EVENT_PROPAGATE;
        };

        this._sub(this._dialogSignals, dialog, 'captured-event', (_actor, event) => {
            if (event.type() === Clutter.EventType.KEY_PRESS)
                return handleDialogKeyEvent(event);
            return Clutter.EVENT_PROPAGATE;
        });
        if (this._overlayParent && this._overlayParent !== dialog) {
            this._sub(this._dialogSignals, this._overlayParent, 'captured-event', (_actor, event) => {
                if (event.type() === Clutter.EventType.KEY_PRESS) {
                    const sym = event.get_key_symbol();
                    const mods = event.get_state?.() ?? 0;
                    if ((mods & Clutter.ModifierType.MOD4_MASK) && (sym === Clutter.KEY_u || sym === Clutter.KEY_U)) {
                        this._toggleA11yMenu(dialog, this._a11yBtn, this._getLayoutMetrics());
                        return Clutter.EVENT_STOP;
                    }
                    if (!this._activePopupKind && this._authUiState === 'error' &&
                        (sym === Clutter.KEY_Return || sym === Clutter.KEY_KP_Enter ||
                         sym === Clutter.KEY_space || sym === Clutter.KEY_Escape)) {
                        const promptActor = dialog._authPrompt || dialog._promptBox?._authPrompt || this._styledAuthPrompt;
                        if (promptActor && !promptActor.is_finalized?.()) {
                            dismissErrorState(this, promptActor);
                            return Clutter.EVENT_STOP;
                        }
                    }
                }
                return Clutter.EVENT_PROPAGATE;
            });
        }

        // Watch bgGroup::child-added to clear blur on hotplugged monitor backgrounds & preserve topmost Z-order
        this._watchBackgroundGroup(dialog._backgroundGroup);

        const promptActor = dialog._authPrompt || dialog._promptBox?._authPrompt || null;
        if (promptActor) {
            this._sub(this._dialogSignals, promptActor, 'notify::allocation', () => {
                if (this._caretBlinkEntry)
                    queueCaretRepaint(this, this._caretBlinkEntry);
            });
        }

        if (Main.panel) {
            this._sub(this._dialogSignals, Main.panel, 'notify::visible', () => {
                if (this._enabled && !this._circuitTripped && this._activeDialog && Main.panel?.visible)
                    Main.panel.visible = false;
            });
        }
    }

    _watchBackgroundGroup(bgGroup) {
        if (!bgGroup || bgGroup.is_finalized?.() || this._watchedBgGroup === bgGroup)
            return;
        this._watchedBgGroup = bgGroup;
        this._sub(this._dialogSignals, bgGroup, 'child-added', (_parent, child) => {
            if (!child || this._injectedActors.has(child))
                return;
            clearBackgroundChildBlurs(this, child);
            raiseBackdropActorsTopmost(this, bgGroup);
            this._scheduleIdle(() => {
                if (bgGroup && !bgGroup.is_finalized?.()) {
                    if (child && !child.is_finalized?.() && !this._injectedActors.has(child))
                        clearBackgroundChildBlurs(this, child);
                    raiseBackdropActorsTopmost(this, bgGroup);
                }
            });
        });
    }

    _resolveActiveDialog() {
        const shield = Main.screenShield;
        if (!shield)
            return null;
        if (this._mode === 'gdm') {
            if (Main.sessionMode?.currentMode !== 'gdm')
                return null;
            const dialog = shield._dialog;
            return (dialog && !dialog.is_finalized?.()) ? dialog : null;
        }
        if (!shield.active)
            return null;
        const dialog = shield._dialog;
        return (dialog && !dialog.is_finalized?.()) ? dialog : null;
    }

    _applyIfActive(forceRebuild = false) {
        if (!this._enabled || this._circuitTripped)
            return;
        if (!this._isEnabledBySettings()) {
            this._restoreAll();
            return;
        }

        const dialog = this._resolveActiveDialog();
        if (!dialog) {
            this._restoreAll();
            return;
        }

        const isNewDialog = this._activeDialog !== dialog;
        if (isNewDialog) {
            this._restoreAll();
            this._watchDialog(dialog);
        }

        try {
            const { tintHex, glassOpacity } = this._readGlassSettings();
            const styles = computeLockScreenGlassStyles(tintHex, glassOpacity);
            const m = this._getLayoutMetrics();
            const scaleChanged = this._lastScaleKey !== m.key;
            const needRebuild = forceRebuild || isNewDialog || scaleChanged;

            // Retain decoded PNG surfaces across lock/unlock cycles; only evict when monitor DPI scale changes
            if (this._pngCacheDpiSignature && this._pngCacheDpiSignature !== m.dpiSignature)
                this._pngSurfaceCache.clear();
            this._pngCacheDpiSignature = m.dpiSignature;

            this._currentStyles = styles;
            this._lastScaleKey = m.key;

            // 1. Crisp multi-monitor aurora wallpaper + zero dark blur + hidden top panel
            applyCrispAuroraBackground(this, dialog, needRebuild);
            hideTopPanel(this);

            // 2. Dialog root styling & stock corner control suppression
            this._applyActorStyle(dialog, this._mode === 'gdm' ? GDM_DIALOG_CLASS : DIALOG_CLASS, null);
            if (dialog._otherUserButton)
                this._hideStockActor(dialog._otherUserButton);
            if (dialog._switchUserButton)
                this._hideStockActor(dialog._switchUserButton);
            if (dialog._bottomButtonGroup)
                this._hideStockActor(dialog._bottomButtonGroup);

            if (this._mode === 'unlock-dialog') {
                this._bypassClockCurtain(dialog);
                if (dialog._promptBox && dialog._promptBox !== dialog)
                    this._applyActorStyle(dialog._promptBox, FLOATING_PROMPT_CLASS, styles.floatingPromptStyle);
            } else if (dialog._logoBin) {
                this._hideStockActor(dialog._logoBin);
            }

            // 3. Dress AuthPrompt
            const authPrompt = dialog._authPrompt || dialog._promptBox?._authPrompt || null;
            if (authPrompt && authPrompt !== dialog)
                dressAuthPrompt(this, dialog, authPrompt, m, styles, needRebuild);

            // 4. Four corners & bottom 3-zone Win7 chrome
            if (needRebuild)
                destroyCornerChrome(this);
            if (!this._bottomChrome || this._bottomChrome.is_finalized?.())
                this._bottomChrome = buildBottomChrome(this, dialog, m, styles);
            if (!this._topLeftChrome || this._topLeftChrome.is_finalized?.())
                this._topLeftChrome = buildTopLeftLanguageBar(this, dialog, m);
            updateImeIndicator(this);

            // 5. GDM horizontal centered pillow user tile wall
            if (this._mode === 'gdm') {
                syncGdmUserWallVisibility(this, dialog, m, styles, needRebuild);
                if (this._sessionBtn && !this._sessionBtn.is_finalized?.()) {
                    const sessions = getAvailableGdmSessions(this, dialog);
                    this._sessionBtn.visible = Boolean(dialog._authPrompt?.visible && sessions.length > 1);
                }
            }
        } catch (err) {
            this._tripCircuitBreaker(err, '_applyIfActive');
        }
    }

    _removeAllInjectedActors() {
        closeActivePopup(this);
        destroyGdmUserWall(this);
        removeAuthPromptInjections(this);
        destroyCornerChrome(this);

        for (const actor of [...this._injectedActors]) {
            try {
                if (actor && !actor.is_finalized?.())
                    actor.destroy();
            } catch (err) {
                _logOnce('destroy-injected', err, 'Failed to destroy tracked injected actor');
            }
        }
        this._injectedActors.clear();
        this._backdropActors.length = 0;
    }

    _restoreAll() {
        this._clearTimers();
        this._disconnectList(this._authPromptSignals);
        this._caretWiredEntries = new WeakSet();
        this._disconnectList(this._dialogSignals);
        this._disconnectList(this._userWallSignals);
        this._disconnectList(this._greeterSignals);
        this._watchedGreeter = null;
        disconnectInputSourceManager(this);
        this._removeAllInjectedActors();
        this._restorePasswordPeekIcons();
        restoreTopPanel(this);
        this._restoreHiddenStockActors();

        for (const [fx, saved] of this._modifiedBlurs.entries()) {
            try {
                if (saved.prop && saved.origBlur !== null && saved.origBlur !== undefined)
                    fx[saved.prop] = saved.origBlur;
                if (saved.origBrightness !== undefined)
                    fx.brightness = saved.origBrightness;
            } catch (err) {
                _logOnce('restore-blur', err, 'Failed to restore background blur effect');
            }
        }
        this._modifiedBlurs.clear();

        for (const actor of [...this._styledActors.keys()])
            this._restoreActor(actor);
        this._styledActors.clear();

        const dialog = this._activeDialog || Main.screenShield?._dialog;
        if (dialog && !dialog.is_finalized?.()) {
            try {
                dialog.remove_style_class_name?.(DIALOG_CLASS);
                dialog.remove_style_class_name?.(GDM_DIALOG_CLASS);
            } catch (err) {
                _logOnce('remove-dialog-cls', err, 'Failed to remove dialog style class');
            }
        }

        this._activeDialog = null;
        this._overlayParent = null;
        this._watchedBgGroup = null;
        this._refocusEntryOnPrompt = false;
        this._lastScaleKey = '';
        this._renderedIdentityKey = '';
        this._switchingUser = false;
        this._gdmOtherUserMode = false;
        this._enteringOtherUserMode = false;
        this._userChoseSwitch = false;
        this._autoSelectedSingleUser = false;
        this._pendingOtherUserPassword = null;
        this._userSelectedGdmSessionId = null;
        this._watchedGreeter = null;
        this._reapplyingGdmSession = false;
        this._canHibernateCache = null;
        this._canHibernateProbing = false;
    }

    destroy() {
        this._destroyed = true;
        this._enabled = false;
        this._disconnectList(this._signals);
        this._restoreAll();
        this._pngSurfaceCache.clear();
        this._spriteCache.clear();
        this._pngCacheDpiSignature = '';
    }
}

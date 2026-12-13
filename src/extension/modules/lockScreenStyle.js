// Aero7 Glass - Windows 7 Ultimate (authui.dll / LogonUI) 1:1 Runtime Lock Screen Styler
// Targets GNOME Shell 47-49 (`Main.screenShield` / `UnlockDialog` / `AuthPrompt`):
//   - Crisp full-bleed Win7 aurora wallpaper (`aero7-logon.png`), zero heavy dark blur, hidden `#panel.lock-screen`
//   - Transparent floating Win7 auth unit: Cairo double-layer crystal glass avatar frame (`~/.face`),
//     luminous white username + Locked subtitle, pure white recessed password field + flush-right blue
//     crystal `→` submit button, and centered translucent glass Switch User capsule
//   - Bottom 3-zone Win7 chrome: bottom-left Ease of Access blue crystal button + glass a11y menu,
//     bottom-center white brand watermark (`aero7-logon-brand.png` with graceful procedural fallback),
//     bottom-right IME/keyboard indicator pill + ruby-red glass split power button (`⏻ | ▴`)
//   - Smooth standby clock curtain styling + 100% lossless zero-leak teardown on unlock or destroy()

import Cairo from 'gi://cairo';
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import St from 'gi://St';

import * as Layout from 'resource:///org/gnome/shell/ui/layout.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as InputSourceManager from 'resource:///org/gnome/shell/ui/status/keyboard.js';
import * as SystemActions from 'resource:///org/gnome/shell/misc/systemActions.js';

import {
    getAllMonitors,
    getMonitorMetrics,
} from './displayMetrics.js';
import {
    hexToRgbNormalized,
    rgbToCss,
} from './glassShader.js';
import { getThemeLang } from './i18n.js';

const DIALOG_CLASS = 'aero7-unlock-dialog';
const FLOATING_PROMPT_CLASS = 'aero7-lock-floating-prompt';
const CLOCK_CARD_CLASS = 'aero7-lock-clock-card';
const PANEL_HIDDEN_CLASS = 'aero7-lock-panel-hidden';

const SYSTEM_LOGON_WALLPAPER = '/usr/share/backgrounds/aero7-glass/aero7-logon.png';
const SYSTEM_BRAND_WATERMARK = '/usr/share/backgrounds/aero7-glass/aero7-logon-brand.png';

const LOCK_STRINGS = {
    en: {
        locked: 'Locked',
        switchUser: 'Switch User',
        passwordHint: 'Password',
        easeOfAccess: 'Ease of Access',
        a11yKeyboard: 'On-Screen Keyboard',
        a11yHighContrast: 'High Contrast',
        a11yLargeText: 'Large Text',
        a11yScreenReader: 'Screen Reader',
        powerTitle: 'Power',
        restart: 'Restart',
        sleep: 'Sleep',
        shutdown: 'Shut down',
        inputLanguage: 'Keyboard Layout',
    },
    'zh-CN': {
        locked: '已锁定',
        switchUser: '切换用户',
        passwordHint: '密码',
        easeOfAccess: '轻松访问',
        a11yKeyboard: '屏幕键盘',
        a11yHighContrast: '高对比度',
        a11yLargeText: '大号文本',
        a11yScreenReader: '屏幕阅读器',
        powerTitle: '电源选项',
        restart: '重新启动',
        sleep: '睡眠',
        shutdown: '关机',
        inputLanguage: '键盘布局 / 输入法',
    },
    'zh-TW': {
        locked: '已鎖定',
        switchUser: '切換使用者',
        passwordHint: '密碼',
        easeOfAccess: '輕鬆存取',
        a11yKeyboard: '螢幕小鍵盤',
        a11yHighContrast: '高對比',
        a11yLargeText: '大字體',
        a11yScreenReader: '螢幕報讀程式',
        powerTitle: '電源選項',
        restart: '重新啟動',
        sleep: '睡眠',
        shutdown: '關機',
        inputLanguage: '鍵盤配置 / 輸入法',
    },
    ja: {
        locked: 'ロック済み',
        switchUser: 'ユーザーの切り替え',
        passwordHint: 'パスワード',
        easeOfAccess: 'コンピューターの簡単操作',
        a11yKeyboard: 'スクリーン キーボード',
        a11yHighContrast: 'ハイ コントラスト',
        a11yLargeText: '大きい文字',
        a11yScreenReader: 'スクリーン リーダー',
        powerTitle: '電源オプション',
        restart: '再起動',
        sleep: 'スリープ',
        shutdown: 'シャットダウン',
        inputLanguage: 'キーボード レイアウト',
    },
    ko: {
        locked: '잠김',
        switchUser: '사용자 전환',
        passwordHint: '암호',
        easeOfAccess: '접근성',
        a11yKeyboard: '화상 키보드',
        a11yHighContrast: '고대비',
        a11yLargeText: '큰 텍스트',
        a11yScreenReader: '화면 읽기',
        powerTitle: '전원 옵션',
        restart: '다시 시작',
        sleep: '절전',
        shutdown: '시스템 종료',
        inputLanguage: '키보드 레이아웃',
    },
};

function _clamp(val, min, max) {
    const n = Number(val);
    if (!Number.isFinite(n))
        return min;
    return Math.max(min, Math.min(max, n));
}

function _isNonEmptyRegularFile(path) {
    if (!path)
        return false;
    try {
        if (!GLib.file_test(path, GLib.FileTest.IS_REGULAR))
            return false;
        const file = Gio.File.new_for_path(path);
        const info = file.query_info('standard::size', Gio.FileQueryInfoFlags.NONE, null);
        return Boolean(info && info.get_size() > 0);
    } catch (_e) {
        return false;
    }
}

function _pathToFileUri(path) {
    try {
        return Gio.File.new_for_path(path).get_uri();
    } catch (_e) {
        return `file://${path}`;
    }
}

function _escapeCssUri(uri) {
    return String(uri || '').replace(/\\/g, '\\\\').replace(/"/g, '\\"');
}

function _safeNewExternalGSettings(schemaId) {
    try {
        const source = Gio.SettingsSchemaSource.get_default();
        if (!source || !source.lookup(schemaId, true))
            return null;
        return new Gio.Settings({ schema_id: schemaId });
    } catch (_e) {
        return null;
    }
}

/**
 * Resolve brand watermark path per frozen Track A-2 / Track D contract:
 * 1) ~/.local/share/backgrounds/aero7-glass/aero7-logon-brand.png
 * 2) /usr/share/backgrounds/aero7-glass/aero7-logon-brand.png
 * Returns `{ path, uri }` or `null` (caller renders graceful text fallback).
 */
export function resolveBrandWatermarkPath() {
    const userPath = GLib.build_filenamev([
        GLib.get_home_dir(),
        '.local',
        'share',
        'backgrounds',
        'aero7-glass',
        'aero7-logon-brand.png',
    ]);
    for (const cand of [userPath, SYSTEM_BRAND_WATERMARK]) {
        if (_isNonEmptyRegularFile(cand))
            return { path: cand, uri: _pathToFileUri(cand) };
    }
    return null;
}

/**
 * Resolve crisp Win7 aurora logon wallpaper URI if installed locally or system-wide.
 */
export function resolveLogonWallpaperUri() {
    const homeBgDir = GLib.build_filenamev([
        GLib.get_home_dir(),
        '.local',
        'share',
        'backgrounds',
        'aero7-glass',
    ]);
    const candidates = [
        GLib.build_filenamev([homeBgDir, 'aero7-logon.png']),
        SYSTEM_LOGON_WALLPAPER,
        GLib.build_filenamev([homeBgDir, 'aero7-logon.svg']),
    ];
    for (const cand of candidates) {
        if (_isNonEmptyRegularFile(cand))
            return _pathToFileUri(cand);
    }
    return null;
}

function _resolveUserFaceUri(user = null) {
    const home = GLib.get_home_dir();
    const candidates = [
        GLib.build_filenamev([home, '.face']),
        GLib.build_filenamev([home, '.face.icon']),
    ];
    try {
        const iconFile = user?.get_icon_file?.();
        if (iconFile)
            candidates.push(iconFile);
    } catch (_e) {
        // Ignore AccountsService lookup failure
    }
    candidates.push(
        GLib.build_filenamev([home, '.local', 'share', 'gnome-shell', 'extensions', 'aero7-glass@aero7-theme', 'assets', 'user-avatar.png']),
        GLib.build_filenamev([home, '.local', 'share', 'aero7-avatars', 'aero7-daisy.png']),
        GLib.build_filenamev([home, '.local', 'share', 'aero7-apps', 'common', 'assets', 'user-avatar.png'])
    );
    for (const cand of candidates) {
        if (_isNonEmptyRegularFile(cand))
            return _pathToFileUri(cand);
    }
    return null;
}

function _resolveInputShortCode(src) {
    if (!src)
        return 'EN';
    const rawShort = String(src.shortName || '').trim();
    const id = String(src.id || '').toLowerCase();
    const name = String(src.displayName || '').toLowerCase();
    if (id.includes('pinyin') || id.includes('rime') || id.includes('libpinyin') || id.includes('sunpinyin') || name.includes('chinese'))
        return '中';
    if (id.includes('chewing') || id.includes('bopomofo') || id.includes('cangjie'))
        return '繁';
    if (id.includes('mozc') || id.includes('anthy') || id.includes('kkc') || id === 'jp')
        return 'JP';
    if (id.includes('hangul') || id === 'kr')
        return 'KO';
    if (rawShort)
        return rawShort.slice(0, 3).toUpperCase();
    if (id)
        return id.split(/[+:_-]/)[0].slice(0, 2).toUpperCase();
    return 'EN';
}

function _roundedRectPath(cr, x, y, w, h, rTL, rTR, rBR, rBL) {
    const maxR = Math.min(w, h) * 0.5;
    const tl = Math.min(rTL, maxR);
    const tr = Math.min(rTR, maxR);
    const br = Math.min(rBR, maxR);
    const bl = Math.min(rBL, maxR);
    cr.newSubPath();
    cr.moveTo(x + tl, y);
    cr.lineTo(x + w - tr, y);
    if (tr > 0)
        cr.arc(x + w - tr, y + tr, tr, -Math.PI / 2, 0);
    cr.lineTo(x + w, y + h - br);
    if (br > 0)
        cr.arc(x + w - br, y + h - br, br, 0, Math.PI / 2);
    cr.lineTo(x + bl, y + h);
    if (bl > 0)
        cr.arc(x + bl, y + h - bl, bl, Math.PI / 2, Math.PI);
    cr.lineTo(x, y + tl);
    if (tl > 0)
        cr.arc(x + tl, y + tl, tl, Math.PI, (3 * Math.PI) / 2);
    cr.closePath();
}

/**
 * Pure helper computing Aero7 frosted glass inline St CSS styles for Lock Screen UI
 * directly from `glass-tint-color` and `glass-opacity`.
 */
export function computeLockScreenGlassStyles(tintHex, glassOpacity) {
    const rgb = hexToRgbNormalized(tintHex || '#246BB2');
    const opacity = _clamp(glassOpacity ?? 0.34, 0.12, 0.85);

    const topRgb = [
        rgb[0] * 0.44 + 0.88 * 0.56,
        rgb[1] * 0.44 + 0.94 * 0.56,
        rgb[2] * 0.44 + 1.00 * 0.56,
    ];
    const botRgb = [
        rgb[0] * 0.68 + 0.04 * 0.32,
        rgb[1] * 0.68 + 0.10 * 0.32,
        rgb[2] * 0.68 + 0.20 * 0.32,
    ];
    const borderRgb = [
        rgb[0] * 0.24 + 0.90 * 0.76,
        rgb[1] * 0.24 + 0.96 * 0.76,
        rgb[2] * 0.24 + 1.00 * 0.76,
    ];

    const cardTopAlpha = _clamp(opacity * 0.64 + 0.10, 0.18, 0.66);
    const cardBotAlpha = _clamp(opacity * 0.94 + 0.14, 0.26, 0.78);
    const cardBorderAlpha = _clamp(opacity * 0.55 + 0.46, 0.50, 0.88);

    const clockTopAlpha = _clamp(opacity * 0.42 + 0.06, 0.10, 0.44);
    const clockBotAlpha = _clamp(opacity * 0.64 + 0.08, 0.14, 0.54);
    const clockBorderAlpha = _clamp(opacity * 0.42 + 0.32, 0.36, 0.72);

    const menuTopAlpha = _clamp(opacity * 0.75 + 0.56, 0.74, 0.94);
    const menuBotAlpha = _clamp(opacity * 0.85 + 0.66, 0.84, 0.97);

    const cardTopCss = rgbToCss(topRgb, cardTopAlpha);
    const cardBotCss = rgbToCss(botRgb, cardBotAlpha);
    const cardBorderCss = rgbToCss(borderRgb, cardBorderAlpha);

    const clockTopCss = rgbToCss(topRgb, clockTopAlpha);
    const clockBotCss = rgbToCss(botRgb, clockBotAlpha);
    const clockBorderCss = rgbToCss(borderRgb, clockBorderAlpha);

    const menuTopCss = rgbToCss(botRgb, menuTopAlpha);
    const menuBotCss = rgbToCss([botRgb[0] * 0.62, botRgb[1] * 0.66, botRgb[2] * 0.72], menuBotAlpha);

    const cardStyle = [
        'background-gradient-direction: vertical;',
        `background-gradient-start: ${cardTopCss};`,
        `background-gradient-end: ${cardBotCss};`,
        `border: 1px solid ${cardBorderCss};`,
        'border-radius: 8px;',
        'padding: 18px 26px;',
        'box-shadow: 0 12px 32px rgba(0, 10, 26, 0.46);',
    ].join(' ');

    const floatingPromptStyle = [
        'background-color: transparent;',
        'background-gradient-direction: none;',
        'border: none;',
        'box-shadow: none;',
        'padding: 0;',
    ].join(' ');

    const clockStyle = [
        'background-gradient-direction: vertical;',
        `background-gradient-start: ${clockTopCss};`,
        `background-gradient-end: ${clockBotCss};`,
        `border: 1px solid ${clockBorderCss};`,
        'border-radius: 10px;',
        'padding: 18px 36px;',
        'box-shadow: 0 10px 28px rgba(0, 10, 26, 0.34);',
    ].join(' ');

    const popupMenuStyle = [
        'background-gradient-direction: vertical;',
        `background-gradient-start: ${menuTopCss};`,
        `background-gradient-end: ${menuBotCss};`,
        `border: 1px solid ${cardBorderCss};`,
        'border-radius: 6px;',
        'padding: 6px;',
        'box-shadow: 0 12px 32px rgba(0, 8, 22, 0.62);',
    ].join(' ');

    const capsuleNormalStyle = [
        'background-gradient-direction: vertical;',
        'background-gradient-start: rgba(226, 240, 255, 0.42);',
        'background-gradient-end: rgba(24, 72, 130, 0.56);',
        'border: 1px solid rgba(246, 252, 255, 0.78);',
        'border-radius: 4px;',
        'color: #FFFFFF;',
        'text-shadow: 0 1px 3px rgba(0, 10, 24, 0.88);',
        'box-shadow: 0 2px 8px rgba(0, 12, 32, 0.36);',
    ].join(' ');

    const capsuleHoverStyle = [
        'background-gradient-direction: vertical;',
        'background-gradient-start: rgba(186, 238, 255, 0.68);',
        'background-gradient-end: rgba(38, 138, 216, 0.72);',
        'border: 1px solid #96F5FF;',
        'border-radius: 4px;',
        'color: #FFFFFF;',
        'text-shadow: 0 1px 4px rgba(0, 14, 34, 0.92);',
        'box-shadow: 0 0 14px rgba(56, 228, 255, 0.88);',
    ].join(' ');

    const capsuleActiveStyle = [
        'background-gradient-direction: vertical;',
        'background-gradient-start: rgba(116, 194, 242, 0.68);',
        'background-gradient-end: rgba(14, 72, 136, 0.78);',
        'border: 1px solid rgba(210, 244, 255, 0.90);',
        'border-radius: 4px;',
        'color: #FFFFFF;',
        'text-shadow: 0 1px 3px rgba(0, 10, 24, 0.92);',
        'box-shadow: inset 0 1px 3px rgba(0, 14, 36, 0.54);',
    ].join(' ');

    return {
        tintRgb: rgb,
        opacity,
        cardTopCss,
        cardBotCss,
        cardBorderCss,
        cardStyle,
        floatingPromptStyle,
        clockStyle,
        popupMenuStyle,
        capsuleNormalStyle,
        capsuleHoverStyle,
        capsuleActiveStyle,
    };
}

export class AeroLockScreenStyler {
    constructor(settings) {
        this._settings = settings;
        this._enabled = false;
        this._signals = [];
        this._dialogSignals = [];
        this._authPromptSignals = [];
        this._ismSignals = [];
        this._timers = new Set();

        this._styledActors = new Map(); // St.Widget -> { styleClasses: Set<string>, hasInlineStyle: boolean, originalStyle: string|null }
        this._hiddenStockActors = new Map(); // Clutter.Actor -> boolean (origVisible)
        this._modifiedBlurs = new Map(); // Shell.BlurEffect -> { prop: string|null, origBlur: number|null, origBrightness: number }
        this._injectedActors = new Set(); // Tracked injected actors destroyed on unlock/destroy

        this._activeDialog = null;
        this._styledAuthPrompt = null;
        this._currentStyles = null;
        this._lastScaleKey = '';

        // References to injected Win7 subtrees (all also tracked in _injectedActors)
        this._backdropActors = [];
        this._win7IdentityBox = null;
        this._submitButton = null;
        this._switchUserRow = null;
        this._bottomChrome = null;
        this._a11yBtn = null;
        this._imeBtn = null;
        this._imeLabel = null;
        this._powerMainBtn = null;
        this._powerArrowBtn = null;

        // Active corner popup state (A11y / Power / IME)
        this._activePopupKind = null;
        this._popupBackdrop = null;
        this._popupMenu = null;
        this._popupStageKeyId = 0;

        // InputSourceManager handle
        this._ism = null;

        // Saved lock-screen panel visibility
        this._savedPanelState = null;
    }

    _t(key) {
        const lang = getThemeLang(this._settings);
        const dict = LOCK_STRINGS[lang] || LOCK_STRINGS.en;
        return dict[key] ?? LOCK_STRINGS.en[key] ?? key;
    }

    _sub(list, obj, signal, handler) {
        if (!obj || typeof obj.connect !== 'function')
            return 0;
        try {
            const id = obj.connect(signal, handler);
            if (id)
                list.push([obj, id]);
            return id;
        } catch (_e) {
            return 0;
        }
    }

    _trackInjected(actor) {
        if (actor)
            this._injectedActors.add(actor);
        return actor;
    }

    _scheduleIdle(fn) {
        const id = GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
            this._timers.delete(id);
            if (this._enabled)
                fn();
            return GLib.SOURCE_REMOVE;
        });
        this._timers.add(id);
        return id;
    }

    _clearTimers() {
        for (const id of this._timers) {
            try {
                GLib.Source.remove(id);
            } catch (_e) {
                // Ignore expired timer
            }
        }
        this._timers.clear();
    }

    enable() {
        if (this._enabled)
            return;
        this._enabled = true;

        const onStateChange = () => this._applyIfActive(false);
        const onSettingsChange = () => this._applyIfActive(true);

        if (Main.screenShield) {
            this._sub(this._signals, Main.screenShield, 'active-changed', onStateChange);
            this._sub(this._signals, Main.screenShield, 'locked-changed', onStateChange);
        }
        if (Main.layoutManager) {
            this._sub(this._signals, Main.layoutManager, 'monitors-changed', () => {
                if (this._activeDialog)
                    this._applyIfActive(true);
            });
        }
        if (this._settings) {
            this._sub(this._signals, this._settings, 'changed::glass-tint-color', onSettingsChange);
            this._sub(this._signals, this._settings, 'changed::glass-opacity', onSettingsChange);
            this._sub(this._signals, this._settings, 'changed::enable-lockscreen-style', onSettingsChange);
            this._sub(this._signals, this._settings, 'changed::theme-language', onSettingsChange);
            this._sub(this._signals, this._settings, 'changed::adaptive-dpi-scaling', onSettingsChange);
        }

        this._applyIfActive(false);
    }

    updateSettings() {
        if (!this._enabled)
            return;
        this._applyIfActive(true);
    }

    _getLayoutMetrics() {
        const primary = Main.layoutManager?.primaryMonitor;
        const m = getMonitorMetrics(primary, this._settings);
        const density = _clamp(m?.density ?? 1.25, 0.85, 1.50);
        const toStage = typeof m?.toStage === 'function'
            ? m.toStage
            : (px) => Math.max(1, Math.round(px));
        const px = (base100) => toStage(Math.round(base100 * density));

        return {
            density,
            monitor: primary || { x: 0, y: 0, width: 1920, height: 1080 },
            avatarFrame: _clamp(px(126), 112, 188),     // 2K@125% -> 158px (target 152-160px)
            usernameFont: _clamp(px(18.5), 18, 28),     // 2K@125% -> 23px
            statusFont: _clamp(px(11), 11, 16),         // 2K@125% -> 14px
            entryWidth: _clamp(px(214), 196, 320),      // 2K@125% -> 268px
            entryHeight: _clamp(px(27), 26, 40),        // 2K@125% -> 34px
            submitSize: _clamp(px(28), 26, 40),         // 2K@125% -> 35px
            switchMinW: _clamp(px(112), 104, 168),      // 2K@125% -> 140px
            switchHeight: _clamp(px(28), 26, 40),       // 2K@125% -> 35px
            a11yW: _clamp(px(35), 32, 52),              // 2K@125% -> 44px (authui 35x28)
            a11yH: _clamp(px(28), 26, 42),              // 2K@125% -> 35px
            powerMainW: _clamp(px(38), 36, 56),         // 2K@125% -> 48px (authui 38x28)
            powerArrowW: _clamp(px(21), 20, 32),        // 2K@125% -> 26px (authui 21x28)
            powerH: _clamp(px(28), 26, 42),             // 2K@125% -> 35px
            imeMinW: _clamp(px(34), 32, 52),            // 2K@125% -> 43px
            brandW: _clamp(px(350), 280, 525),          // 2K@125% -> 438px (basebrd #1120)
            brandH: _clamp(px(50), 40, 75),             // 2K@125% -> 63px
            edgePadX: _clamp(px(26), 18, 44),
            edgePadBottom: _clamp(px(22), 16, 36),
            fontBase: _clamp(px(10.5), 11, 16),
            key: `${primary?.width ?? 0}x${primary?.height ?? 0}:${density.toFixed(2)}:${getThemeLang(this._settings)}`,
        };
    }

    _watchDialog(dialog) {
        this._disconnectDialogSignals();
        this._activeDialog = dialog;

        this._sub(this._dialogSignals, dialog, 'destroy', () => {
            if (this._activeDialog === dialog)
                this._restoreAll();
        });

        const scheduleRefresh = () => {
            if (this._enabled && this._activeDialog === dialog) {
                this._scheduleIdle(() => {
                    if (this._enabled && this._activeDialog === dialog)
                        this._applyIfActive(false);
                });
            }
        };

        if (dialog._promptBox)
            this._sub(this._dialogSignals, dialog._promptBox, 'child-added', scheduleRefresh);
        if (dialog._stack) {
            this._sub(this._dialogSignals, dialog._stack, 'notify::visible-child', scheduleRefresh);
            this._sub(this._dialogSignals, dialog._stack, 'child-added', scheduleRefresh);
        }
        this._sub(this._dialogSignals, dialog, 'notify::active-page', scheduleRefresh);

        // Keep top lock-screen panel hidden even if GNOME toggles it during prompt switch
        if (Main.panel) {
            this._sub(this._dialogSignals, Main.panel, 'notify::visible', () => {
                if (this._enabled && this._activeDialog && Main.panel?.visible)
                    Main.panel.visible = false;
            });
        }
    }

    _disconnectDialogSignals() {
        for (const [obj, id] of this._dialogSignals) {
            try {
                obj?.disconnect?.(id);
            } catch (_e) {
                // Ignore disposed actor
            }
        }
        this._dialogSignals.length = 0;
    }

    _disconnectAuthPromptSignals() {
        for (const [obj, id] of this._authPromptSignals) {
            try {
                obj?.disconnect?.(id);
            } catch (_e) {
                // Ignore disposed actor
            }
        }
        this._authPromptSignals.length = 0;
    }

    _connectInputSourceManager() {
        if (this._ism)
            return;
        try {
            this._ism = InputSourceManager.getInputSourceManager();
        } catch (_e) {
            this._ism = null;
        }
        if (!this._ism)
            return;

        const onChanged = () => {
            this._updateImeIndicator();
            if (this._activePopupKind === 'ime')
                this._closeActivePopup();
        };
        this._sub(this._ismSignals, this._ism, 'current-source-changed', onChanged);
        this._sub(this._ismSignals, this._ism, 'sources-changed', onChanged);
    }

    _disconnectInputSourceManager() {
        for (const [obj, id] of this._ismSignals) {
            try {
                obj?.disconnect?.(id);
            } catch (_e) {
                // Ignore
            }
        }
        this._ismSignals.length = 0;
        this._ism = null;
    }

    _applyActorStyle(actor, styleClass, inlineStyle = null) {
        if (!actor || actor.is_finalized?.())
            return;

        let rec = this._styledActors.get(actor);
        if (!rec) {
            let originalStyle = null;
            try {
                originalStyle = typeof actor.get_style === 'function' ? actor.get_style() : (actor.style ?? null);
            } catch (_e) {
                originalStyle = null;
            }
            rec = {
                styleClasses: new Set(),
                hasInlineStyle: false,
                originalStyle,
            };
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
        } catch (_e) {
            // Ignore non-St or disposed actor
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
        } catch (_e) {
            // Already destroyed
        }
    }

    _hideStockActor(actor) {
        if (!actor || actor.is_finalized?.())
            return;
        if (!this._hiddenStockActors.has(actor))
            this._hiddenStockActors.set(actor, Boolean(actor.visible));
        try {
            actor.visible = false;
        } catch (_e) {
            // Ignore
        }
    }

    _restoreHiddenStockActors() {
        for (const [actor, origVisible] of this._hiddenStockActors.entries()) {
            try {
                if (actor && !actor.is_finalized?.())
                    actor.visible = origVisible;
            } catch (_e) {
                // Already destroyed
            }
        }
        this._hiddenStockActors.clear();
    }

    _hideLockTopPanel() {
        if (!Main.panel || Main.panel.is_finalized?.())
            return;
        if (!this._savedPanelState) {
            this._savedPanelState = {
                panel: Main.panel,
                origVisible: Boolean(Main.panel.visible),
            };
        }
        this._applyActorStyle(
            Main.panel,
            PANEL_HIDDEN_CLASS,
            'background-color: transparent; background-gradient-direction: none; border: none; box-shadow: none;'
        );
        try {
            Main.panel.visible = false;
        } catch (_e) {
            // Ignore
        }
    }

    _restoreLockTopPanel() {
        const saved = this._savedPanelState;
        this._savedPanelState = null;
        if (!saved || !saved.panel || saved.panel.is_finalized?.())
            return;
        this._restoreActor(saved.panel);
        try {
            saved.panel.visible = saved.origVisible;
        } catch (_e) {
            // Ignore
        }
    }

    _applyCrispAuroraBackground(dialog, forceRebuild) {
        const bgGroup = dialog._backgroundGroup;
        if (!bgGroup || bgGroup.is_finalized?.())
            return;

        // 1. Neutralize GNOME's heavy dark Gaussian blur on every stock background actor
        if (typeof bgGroup.get_children === 'function') {
            for (const child of bgGroup.get_children()) {
                if (!child || this._injectedActors.has(child))
                    continue;
                const effects = [];
                try {
                    const namedFx = child.get_effect?.('blur');
                    if (namedFx)
                        effects.push(namedFx);
                    const allFx = child.get_effects?.();
                    if (Array.isArray(allFx)) {
                        for (const fx of allFx) {
                            if (fx && !effects.includes(fx) && ('radius' in fx || 'sigma' in fx))
                                effects.push(fx);
                        }
                    }
                } catch (_e) {
                    // Ignore
                }

                for (const fx of effects) {
                    const prop = 'radius' in fx ? 'radius' : ('sigma' in fx ? 'sigma' : null);
                    if (!this._modifiedBlurs.has(fx)) {
                        this._modifiedBlurs.set(fx, {
                            prop,
                            origBlur: prop ? fx[prop] : null,
                            origBrightness: fx.brightness,
                        });
                    }
                    try {
                        if (prop)
                            fx[prop] = 0;
                        if ('brightness' in fx)
                            fx.brightness = 1.0;
                    } catch (_e) {
                        // Ignore
                    }
                }
            }
        }

        // 2. Overlay crisp per-monitor Win7 aurora logon wallpaper (`aero7-logon.png`)
        if (forceRebuild && this._backdropActors.length > 0) {
            for (const actor of this._backdropActors) {
                this._injectedActors.delete(actor);
                try {
                    if (!actor.is_finalized?.())
                        actor.destroy();
                } catch (_e) {
                    // Ignore
                }
            }
            this._backdropActors.length = 0;
        }

        if (this._backdropActors.length > 0)
            return;

        const wallUri = resolveLogonWallpaperUri();
        if (!wallUri)
            return;

        const escaped = _escapeCssUri(wallUri);
        const monitors = getAllMonitors();
        for (const mon of monitors) {
            if (!mon)
                continue;
            const bgActor = new St.Widget({
                style_class: 'aero7-lock-aurora-backdrop',
                x: mon.x,
                y: mon.y,
                width: Math.max(1, mon.width),
                height: Math.max(1, mon.height),
                reactive: false,
                style: [
                    'background-color: #0D3A6B;',
                    `background-image: url("${escaped}");`,
                    'background-size: cover;',
                    'background-position: center;',
                    'background-repeat: no-repeat;',
                ].join(' '),
            });
            bgGroup.add_child(bgActor);
            this._trackInjected(bgActor);
            this._backdropActors.push(bgActor);
        }
    }

    // === CAIRO PROCEDURAL WIN7 AUTHUI.DLL PAINTERS ===

    _paintAvatarBezel(area) {
        const [w, h] = area.get_surface_size();
        if (w < 24 || h < 24)
            return;
        const cr = area.get_context();
        cr.setOperator(Cairo.Operator.CLEAR);
        cr.paint();
        cr.setOperator(Cairo.Operator.OVER);

        const inset = Math.max(9, Math.round(Math.min(w, h) * 0.088));
        const innerW = Math.max(8, w - inset * 2);
        const innerH = Math.max(8, h - inset * 2);
        const outerR = Math.max(10, Math.round(w * 0.082));
        const innerR = Math.max(3, Math.round(w * 0.026));

        // 1. Subtle curved top glass reflection sweeping across upper portion of portrait
        cr.save();
        _roundedRectPath(cr, inset, inset, innerW, innerH, innerR, innerR, innerR, innerR);
        cr.clip();

        cr.newSubPath();
        cr.moveTo(inset, inset);
        cr.lineTo(inset + innerW, inset);
        cr.lineTo(inset + innerW, inset + innerH * 0.34);
        cr.curveTo(
            inset + innerW * 0.66, inset + innerH * 0.44,
            inset + innerW * 0.32, inset + innerH * 0.24,
            inset, inset + innerH * 0.42
        );
        cr.closePath();
        const arcSheen = new Cairo.LinearGradient(inset, inset, inset, inset + innerH * 0.46);
        arcSheen.addColorStopRGBA(0.0, 1.0, 1.0, 1.0, 0.34);
        arcSheen.addColorStopRGBA(0.65, 0.90, 0.97, 1.0, 0.12);
        arcSheen.addColorStopRGBA(1.0, 1.0, 1.0, 1.0, 0.02);
        cr.setSource(arcSheen);
        cr.fill();

        // Recessed inner dark groove + subtle inner top highlight around photo
        _roundedRectPath(cr, inset + 0.5, inset + 0.5, innerW - 1, innerH - 1, innerR, innerR, innerR, innerR);
        cr.setSourceRGBA(0.05, 0.14, 0.26, 0.68);
        cr.setLineWidth(1.2);
        cr.stroke();
        cr.restore();

        // 2. Win7 authui.dll double-layer crystal glass outer bezel (EVEN_ODD cutout)
        cr.save();
        cr.setFillRule(Cairo.FillRule.EVEN_ODD);
        _roundedRectPath(cr, 1.5, 1.5, w - 3, h - 3, outerR, outerR, outerR, outerR);
        _roundedRectPath(cr, inset, inset, innerW, innerH, innerR, innerR, innerR, innerR);

        const bezelGrad = new Cairo.LinearGradient(0, 1.5, 0, h - 1.5);
        bezelGrad.addColorStopRGBA(0.0, 1.0, 1.0, 1.0, 0.90);
        bezelGrad.addColorStopRGBA(0.42, 0.90, 0.95, 0.99, 0.72);
        bezelGrad.addColorStopRGBA(0.49, 0.60, 0.75, 0.88, 0.66);
        bezelGrad.addColorStopRGBA(0.86, 0.66, 0.84, 0.95, 0.78);
        bezelGrad.addColorStopRGBA(1.0, 0.72, 0.91, 0.99, 0.88);
        cr.setSource(bezelGrad);
        cr.fill();
        cr.restore();

        // 3. Signature Win7 aqua-cyan lower edge caustic reflection
        cr.save();
        _roundedRectPath(cr, 2.5, 2.5, w - 5, h - 5, outerR - 1, outerR - 1, outerR - 1, outerR - 1);
        const cyanRim = new Cairo.LinearGradient(0, h * 0.52, 0, h - 2);
        cyanRim.addColorStopRGBA(0.0, 0.35, 0.86, 1.0, 0.0);
        cyanRim.addColorStopRGBA(0.75, 0.30, 0.86, 1.0, 0.42);
        cyanRim.addColorStopRGBA(1.0, 0.28, 0.88, 1.0, 0.76);
        cr.setSource(cyanRim);
        cr.setLineWidth(1.8);
        cr.stroke();
        cr.restore();

        // 4. Outer 1px dark glass edge + 2px crisp silver-white inner chamfer
        _roundedRectPath(cr, 0.5, 0.5, w - 1, h - 1, outerR + 0.5, outerR + 0.5, outerR + 0.5, outerR + 0.5);
        cr.setSourceRGBA(0.04, 0.12, 0.22, 0.78);
        cr.setLineWidth(1.0);
        cr.stroke();

        _roundedRectPath(cr, 2.0, 2.0, w - 4, h - 4, Math.max(4, outerR - 1), Math.max(4, outerR - 1), Math.max(4, outerR - 1), Math.max(4, outerR - 1));
        cr.setSourceRGBA(1.0, 1.0, 1.0, 0.92);
        cr.setLineWidth(1.6);
        cr.stroke();

        // Crisp highlight lip framing inner portrait border
        _roundedRectPath(cr, inset - 0.5, inset - 0.5, innerW + 1, innerH + 1, innerR + 0.5, innerR + 0.5, innerR + 0.5, innerR + 0.5);
        cr.setSourceRGBA(0.18, 0.32, 0.46, 0.52);
        cr.setLineWidth(1.0);
        cr.stroke();

        cr.$dispose();
    }

    _paintFallbackAvatarSilhouette(area) {
        const [w, h] = area.get_surface_size();
        if (w < 16 || h < 16)
            return;
        const cr = area.get_context();
        const bg = new Cairo.LinearGradient(0, 0, 0, h);
        bg.addColorStopRGBA(0.0, 0.60, 0.82, 0.98, 1.0);
        bg.addColorStopRGBA(0.55, 0.22, 0.56, 0.86, 1.0);
        bg.addColorStopRGBA(1.0, 0.12, 0.36, 0.66, 1.0);
        cr.setSource(bg);
        cr.rectangle(0, 0, w, h);
        cr.fill();

        // Head
        const cx = w * 0.5;
        cr.setSourceRGBA(0.95, 0.98, 1.0, 0.92);
        cr.arc(cx, h * 0.37, Math.min(w, h) * 0.18, 0, Math.PI * 2);
        cr.fill();

        // Shoulders
        cr.save();
        cr.translate(cx, h * 0.92);
        cr.scale(1.0, 0.68);
        cr.arc(0, 0, Math.min(w, h) * 0.36, Math.PI, Math.PI * 2);
        cr.closePath();
        cr.fill();
        cr.restore();

        cr.$dispose();
    }

    _paintSubmitArrowButton(area, state) {
        const [w, h] = area.get_surface_size();
        if (w < 12 || h < 12)
            return;
        const cr = area.get_context();
        cr.setOperator(Cairo.Operator.CLEAR);
        cr.paint();
        cr.setOperator(Cairo.Operator.OVER);

        const r = 4.0;
        const hover = state.hover && !state.disabled;
        const active = state.active && !state.disabled;
        const alphaScale = state.disabled ? 0.52 : 1.0;

        // 1. Base crystal glass square fill (2-tone Win7 sapphire horizon split)
        cr.save();
        _roundedRectPath(cr, 1, 1, w - 2, h - 2, r, r, r, r);
        cr.clip();

        const topGrad = new Cairo.LinearGradient(0, 1, 0, h * 0.52);
        if (active) {
            topGrad.addColorStopRGBA(0.0, 0.42, 0.74, 0.96, 0.94 * alphaScale);
            topGrad.addColorStopRGBA(1.0, 0.16, 0.52, 0.84, 0.94 * alphaScale);
        } else if (hover) {
            topGrad.addColorStopRGBA(0.0, 0.78, 0.95, 1.0, 0.98 * alphaScale);
            topGrad.addColorStopRGBA(1.0, 0.30, 0.74, 0.98, 0.96 * alphaScale);
        } else {
            topGrad.addColorStopRGBA(0.0, 0.62, 0.86, 1.0, 0.92 * alphaScale);
            topGrad.addColorStopRGBA(1.0, 0.22, 0.60, 0.90, 0.92 * alphaScale);
        }
        cr.setSource(topGrad);
        cr.rectangle(1, 1, w - 2, h * 0.50);
        cr.fill();

        const botGrad = new Cairo.LinearGradient(0, h * 0.50, 0, h - 1);
        if (active) {
            botGrad.addColorStopRGBA(0.0, 0.06, 0.34, 0.66, 0.96 * alphaScale);
            botGrad.addColorStopRGBA(1.0, 0.16, 0.56, 0.88, 0.95 * alphaScale);
        } else if (hover) {
            botGrad.addColorStopRGBA(0.0, 0.10, 0.52, 0.90, 0.96 * alphaScale);
            botGrad.addColorStopRGBA(1.0, 0.32, 0.82, 1.0, 0.98 * alphaScale);
        } else {
            botGrad.addColorStopRGBA(0.0, 0.08, 0.42, 0.78, 0.94 * alphaScale);
            botGrad.addColorStopRGBA(1.0, 0.22, 0.68, 0.96, 0.94 * alphaScale);
        }
        cr.setSource(botGrad);
        cr.rectangle(1, h * 0.50, w - 2, h * 0.50);
        cr.fill();
        cr.restore();

        // 2. Outer dark cobalt rim + luminous inner bevel
        _roundedRectPath(cr, 0.5, 0.5, w - 1, h - 1, r, r, r, r);
        if (hover)
            cr.setSourceRGBA(0.56, 0.96, 1.0, 0.96);
        else
            cr.setSourceRGBA(0.06, 0.22, 0.44, 0.88 * alphaScale);
        cr.setLineWidth(1.0);
        cr.stroke();

        _roundedRectPath(cr, 1.5, 1.5, w - 3, h - 3, r - 1, r - 1, r - 1, r - 1);
        cr.setSourceRGBA(1.0, 1.0, 1.0, (hover ? 0.90 : 0.72) * alphaScale);
        cr.setLineWidth(1.0);
        cr.stroke();

        // 3. Crisp bold Win7 right arrow (`→`) with soft shadow
        const shift = active ? 0.8 : 0.0;
        const cx = w * 0.5 + shift;
        const cy = h * 0.5 + shift;
        const s = Math.min(w, h) * 0.28;

        const drawArrowPath = (ox, oy) => {
            const x0 = cx - s * 0.95 + ox;
            const xMid = cx + s * 0.05 + ox;
            const xTip = cx + s * 1.02 + ox;
            const stemH = s * 0.36;
            const headH = s * 0.94;
            cr.newSubPath();
            cr.moveTo(x0, cy - stemH + oy);
            cr.lineTo(xMid, cy - stemH + oy);
            cr.lineTo(xMid, cy - headH + oy);
            cr.lineTo(xTip, cy + oy);
            cr.lineTo(xMid, cy + headH + oy);
            cr.lineTo(xMid, cy + stemH + oy);
            cr.lineTo(x0, cy + stemH + oy);
            cr.closePath();
        };

        drawArrowPath(0, 1.2);
        cr.setSourceRGBA(0.02, 0.14, 0.32, 0.58 * alphaScale);
        cr.fill();

        drawArrowPath(0, 0);
        cr.setSourceRGBA(1.0, 1.0, 1.0, 0.98 * alphaScale);
        cr.fill();

        cr.$dispose();
    }

    _paintEaseOfAccessButton(area, state) {
        const [w, h] = area.get_surface_size();
        if (w < 16 || h < 14)
            return;
        const cr = area.get_context();
        cr.setOperator(Cairo.Operator.CLEAR);
        cr.paint();
        cr.setOperator(Cairo.Operator.OVER);

        const r = 4.0;
        const active = state.active || state.menuOpen;
        const hover = state.hover || state.menuOpen;

        // 1. Win7 authui.dll translucent blue-crystal square button (horizon split)
        cr.save();
        _roundedRectPath(cr, 1, 1, w - 2, h - 2, r, r, r, r);
        cr.clip();

        const topGrad = new Cairo.LinearGradient(0, 1, 0, h * 0.50);
        if (active) {
            topGrad.addColorStopRGBA(0.0, 0.56, 0.84, 0.98, 0.72);
            topGrad.addColorStopRGBA(1.0, 0.24, 0.58, 0.88, 0.64);
        } else if (hover) {
            topGrad.addColorStopRGBA(0.0, 0.82, 0.95, 1.0, 0.76);
            topGrad.addColorStopRGBA(1.0, 0.44, 0.78, 0.96, 0.62);
        } else {
            topGrad.addColorStopRGBA(0.0, 0.84, 0.92, 0.99, 0.58);
            topGrad.addColorStopRGBA(1.0, 0.52, 0.68, 0.86, 0.44);
        }
        cr.setSource(topGrad);
        cr.rectangle(1, 1, w - 2, h * 0.50);
        cr.fill();

        const botGrad = new Cairo.LinearGradient(0, h * 0.50, 0, h - 1);
        if (active) {
            botGrad.addColorStopRGBA(0.0, 0.08, 0.32, 0.62, 0.78);
            botGrad.addColorStopRGBA(1.0, 0.20, 0.62, 0.90, 0.74);
        } else if (hover) {
            botGrad.addColorStopRGBA(0.0, 0.14, 0.48, 0.84, 0.72);
            botGrad.addColorStopRGBA(1.0, 0.36, 0.82, 0.98, 0.78);
        } else {
            botGrad.addColorStopRGBA(0.0, 0.16, 0.32, 0.56, 0.56);
            botGrad.addColorStopRGBA(1.0, 0.40, 0.72, 0.92, 0.62);
        }
        cr.setSource(botGrad);
        cr.rectangle(1, h * 0.50, w - 2, h * 0.50);
        cr.fill();
        cr.restore();

        // Outer dark rim + crisp white/aqua bevel
        _roundedRectPath(cr, 0.5, 0.5, w - 1, h - 1, r, r, r, r);
        cr.setSourceRGBA(hover ? 0.52 : 0.06, hover ? 0.94 : 0.18, hover ? 1.0 : 0.36, hover ? 0.95 : 0.78);
        cr.setLineWidth(1.0);
        cr.stroke();

        _roundedRectPath(cr, 1.5, 1.5, w - 3, h - 3, r - 1, r - 1, r - 1, r - 1);
        cr.setSourceRGBA(1.0, 1.0, 1.0, hover ? 0.92 : 0.76);
        cr.setLineWidth(1.0);
        cr.stroke();

        // 2. Iconic Ease of Access segmented circular wheel & pointer emblem
        const cx = w * 0.5;
        const cy = h * 0.5;
        const rad = Math.min(w, h) * 0.32;

        // Blue medallion ring
        cr.arc(cx, cy, rad, 0, Math.PI * 2);
        cr.setSourceRGBA(0.08, 0.36, 0.76, 0.88);
        cr.fill();
        cr.arc(cx, cy, rad, 0, Math.PI * 2);
        cr.setSourceRGBA(0.95, 0.99, 1.0, 0.92);
        cr.setLineWidth(1.3);
        cr.stroke();

        // Segmented arc wedges on left/bottom + clean center dot & top-right arrow
        cr.setSourceRGBA(1.0, 1.0, 1.0, 0.96);
        cr.setLineWidth(1.8);
        cr.arc(cx, cy, rad * 0.58, Math.PI * 0.35, Math.PI * 1.45);
        cr.stroke();

        // Vertical + right indicator bars inside wheel
        cr.moveTo(cx, cy - rad * 0.68);
        cr.lineTo(cx, cy);
        cr.lineTo(cx + rad * 0.62, cy);
        cr.stroke();

        cr.arc(cx, cy, 1.6, 0, Math.PI * 2);
        cr.fill();

        cr.$dispose();
    }

    _paintPowerSplitSegment(area, isArrowCap, state) {
        const [w, h] = area.get_surface_size();
        if (w < 12 || h < 14)
            return;
        const cr = area.get_context();
        cr.setOperator(Cairo.Operator.CLEAR);
        cr.paint();
        cr.setOperator(Cairo.Operator.OVER);

        const r = 4.0;
        const rTL = isArrowCap ? 0 : r;
        const rBL = isArrowCap ? 0 : r;
        const rTR = isArrowCap ? r : 0;
        const rBR = isArrowCap ? r : 0;

        const hover = state.hover || state.menuOpen;
        const active = state.active || state.menuOpen;

        // 1. Classic Win7 ruby-red crystal glass 2-tone split (authui.dll #12303 / #12292)
        cr.save();
        _roundedRectPath(cr, isArrowCap ? 0 : 1, 1, w - 1, h - 2, rTL, rTR, rBR, rBL);
        cr.clip();

        const topGrad = new Cairo.LinearGradient(0, 1, 0, h * 0.50);
        if (active) {
            topGrad.addColorStopRGBA(0.0, 0.84, 0.44, 0.40, 0.94);
            topGrad.addColorStopRGBA(1.0, 0.62, 0.22, 0.18, 0.94);
        } else if (hover) {
            topGrad.addColorStopRGBA(0.0, 1.0, 0.78, 0.74, 0.96);
            topGrad.addColorStopRGBA(1.0, 0.88, 0.38, 0.34, 0.95);
        } else {
            topGrad.addColorStopRGBA(0.0, 0.94, 0.74, 0.72, 0.90);
            topGrad.addColorStopRGBA(1.0, 0.74, 0.46, 0.44, 0.86);
        }
        cr.setSource(topGrad);
        cr.rectangle(0, 1, w, h * 0.50);
        cr.fill();

        const botGrad = new Cairo.LinearGradient(0, h * 0.50, 0, h - 1);
        if (active) {
            botGrad.addColorStopRGBA(0.0, 0.42, 0.06, 0.05, 0.96);
            botGrad.addColorStopRGBA(1.0, 0.64, 0.16, 0.12, 0.96);
        } else if (hover) {
            botGrad.addColorStopRGBA(0.0, 0.76, 0.10, 0.08, 0.96);
            botGrad.addColorStopRGBA(1.0, 0.96, 0.36, 0.24, 0.96);
        } else {
            botGrad.addColorStopRGBA(0.0, 0.46, 0.09, 0.08, 0.93);
            botGrad.addColorStopRGBA(1.0, 0.76, 0.22, 0.19, 0.92);
        }
        cr.setSource(botGrad);
        cr.rectangle(0, h * 0.50, w, h * 0.50);
        cr.fill();
        cr.restore();

        // Outer crimson border + bright rosy-white inner bevel
        _roundedRectPath(cr, isArrowCap ? 0.5 : 0.5, 0.5, w - 1, h - 1, rTL, rTR, rBR, rBL);
        cr.setSourceRGBA(hover ? 1.0 : 0.26, hover ? 0.74 : 0.05, hover ? 0.70 : 0.04, hover ? 0.95 : 0.82);
        cr.setLineWidth(1.0);
        cr.stroke();

        _roundedRectPath(
            cr,
            isArrowCap ? 1.0 : 1.5,
            1.5,
            w - (isArrowCap ? 2.5 : 2.5),
            h - 3,
            Math.max(0, rTL - 1),
            Math.max(0, rTR - 1),
            Math.max(0, rBR - 1),
            Math.max(0, rBL - 1)
        );
        cr.setSourceRGBA(1.0, 0.90, 0.88, hover ? 0.92 : 0.76);
        cr.setLineWidth(1.0);
        cr.stroke();

        // Etched center seam between main ruby button and arrow cap
        if (isArrowCap) {
            cr.setSourceRGBA(1.0, 0.86, 0.84, 0.48);
            cr.setLineWidth(1.0);
            cr.moveTo(0.5, 2.0);
            cr.lineTo(0.5, h - 2.0);
            cr.stroke();
        } else {
            cr.setSourceRGBA(0.22, 0.02, 0.02, 0.65);
            cr.setLineWidth(1.0);
            cr.moveTo(w - 0.5, 2.0);
            cr.lineTo(w - 0.5, h - 2.0);
            cr.stroke();
        }

        // 2. Crisp white glyph (`⏻` on main segment, `▴` on arrow cap)
        const cx = w * 0.5;
        const cy = h * 0.5;
        if (!isArrowCap) {
            const pr = Math.min(w, h) * 0.24;
            // Subtle shadow
            cr.setLineCap(Cairo.LineCap.ROUND);
            cr.setLineWidth(2.1);
            cr.setSourceRGBA(0.18, 0.02, 0.02, 0.65);
            cr.arc(cx, cy + 1.2, pr, -Math.PI * 0.26, Math.PI * 1.26);
            cr.stroke();
            cr.moveTo(cx, cy - pr * 1.15 + 1.2);
            cr.lineTo(cx, cy - pr * 0.10 + 1.2);
            cr.stroke();

            // Pure white power icon
            cr.setSourceRGBA(1.0, 1.0, 1.0, 0.98);
            cr.arc(cx, cy + 0.4, pr, -Math.PI * 0.26, Math.PI * 1.26);
            cr.stroke();
            cr.moveTo(cx, cy - pr * 1.15 + 0.4);
            cr.lineTo(cx, cy - pr * 0.10 + 0.4);
            cr.stroke();
        } else {
            // Upward triangle arrow (menu opens upward from bottom-right)
            const tw = Math.min(w, h) * 0.17;
            const th = tw * 0.82;
            cr.newSubPath();
            cr.moveTo(cx, cy - th + 0.8);
            cr.lineTo(cx + tw, cy + th + 0.8);
            cr.lineTo(cx - tw, cy + th + 0.8);
            cr.closePath();
            cr.setSourceRGBA(0.18, 0.02, 0.02, 0.60);
            cr.fill();

            cr.newSubPath();
            cr.moveTo(cx, cy - th);
            cr.lineTo(cx + tw, cy + th);
            cr.lineTo(cx - tw, cy + th);
            cr.closePath();
            cr.setSourceRGBA(1.0, 1.0, 1.0, 0.98);
            cr.fill();
        }

        cr.$dispose();
    }

    _paintBrandFallbackEmblem(area) {
        const [w, h] = area.get_surface_size();
        if (w < 16 || h < 16)
            return;
        const cr = area.get_context();
        cr.setOperator(Cairo.Operator.CLEAR);
        cr.paint();
        cr.setOperator(Cairo.Operator.OVER);

        // Original 4-pane luminous Aero7 jewel emblem
        const gap = Math.max(2, w * 0.08);
        const pw = (w - gap * 3) * 0.5;
        const ph = (h - gap * 3) * 0.5;
        const panes = [
            { x: gap, y: gap + 1.0, c1: [0.96, 0.36, 0.20, 0.92], c2: [0.80, 0.18, 0.10, 0.92] },
            { x: gap * 2 + pw, y: gap + 2.2, c1: [0.56, 0.84, 0.24, 0.92], c2: [0.34, 0.66, 0.12, 0.92] },
            { x: gap - 0.8, y: gap * 2 + ph + 1.0, c1: [0.22, 0.68, 0.96, 0.92], c2: [0.10, 0.44, 0.80, 0.92] },
            { x: gap * 2 + pw - 0.8, y: gap * 2 + ph + 2.2, c1: [1.0, 0.84, 0.20, 0.92], c2: [0.92, 0.62, 0.08, 0.92] },
        ];

        for (const p of panes) {
            cr.save();
            _roundedRectPath(cr, p.x, p.y, pw, ph, 2.2, 2.2, 2.2, 2.2);
            const grad = new Cairo.LinearGradient(p.x, p.y, p.x, p.y + ph);
            grad.addColorStopRGBA(0.0, ...p.c1);
            grad.addColorStopRGBA(1.0, ...p.c2);
            cr.setSource(grad);
            cr.fillPreserve();
            cr.setSourceRGBA(1.0, 1.0, 1.0, 0.42);
            cr.setLineWidth(0.9);
            cr.stroke();
            cr.restore();
        }

        cr.$dispose();
    }

    // === CENTER FLOATING AUTH UNIT BUILDER ===

    _buildWin7IdentityHeader(authPrompt, m) {
        const box = new St.BoxLayout({
            style_class: 'aero7-lock-identity-box',
            orientation: Clutter.Orientation.VERTICAL,
            x_align: Clutter.ActorAlign.CENTER,
            style: 'spacing: 6px; margin-bottom: 14px;',
        });

        const frameSize = m.avatarFrame;
        const inset = Math.max(9, Math.round(frameSize * 0.088));
        const innerSize = Math.max(24, frameSize - inset * 2);

        const avatarWrap = new St.Widget({
            style_class: 'aero7-lock-avatar-wrap',
            layout_manager: new Clutter.BinLayout(),
            width: frameSize,
            height: frameSize,
            x_align: Clutter.ActorAlign.CENTER,
            style: `border-radius: ${Math.round(frameSize * 0.085)}px; box-shadow: 0 12px 30px rgba(0, 10, 28, 0.58);`,
        });

        // Inner user face layer (`~/.face` priority, else procedural silhouette)
        const faceUri = _resolveUserFaceUri(authPrompt?._user || null);
        if (faceUri) {
            const faceWidget = new St.Widget({
                style_class: 'aero7-lock-avatar-photo',
                width: innerSize,
                height: innerSize,
                x_align: Clutter.ActorAlign.CENTER,
                y_align: Clutter.ActorAlign.CENTER,
                style: [
                    `width: ${innerSize}px;`,
                    `height: ${innerSize}px;`,
                    `border-radius: ${Math.max(3, Math.round(frameSize * 0.026))}px;`,
                    `background-image: url("${_escapeCssUri(faceUri)}");`,
                    'background-size: cover;',
                    'background-position: center;',
                    'background-repeat: no-repeat;',
                ].join(' '),
            });
            avatarWrap.add_child(faceWidget);
        } else {
            const fallbackCanvas = new St.DrawingArea({
                width: innerSize,
                height: innerSize,
                x_align: Clutter.ActorAlign.CENTER,
                y_align: Clutter.ActorAlign.CENTER,
            });
            fallbackCanvas.connect('repaint', (area) => this._paintFallbackAvatarSilhouette(area));
            avatarWrap.add_child(fallbackCanvas);
        }

        // Top Cairo crystal glass double-layer frame
        const bezelCanvas = new St.DrawingArea({
            style_class: 'aero7-lock-avatar-bezel',
            width: frameSize,
            height: frameSize,
            x_expand: true,
            y_expand: true,
        });
        bezelCanvas.connect('repaint', (area) => this._paintAvatarBezel(area));
        avatarWrap.add_child(bezelCanvas);

        box.add_child(avatarWrap);

        // User display name
        let displayName = '';
        try {
            displayName = authPrompt?._user?.get_real_name?.() || authPrompt?._user?.get_user_name?.() || '';
        } catch (_e) {
            displayName = '';
        }
        if (!displayName || displayName === 'Unknown')
            displayName = GLib.get_real_name() || GLib.get_user_name() || 'User';
        if (displayName === 'Unknown')
            displayName = GLib.get_user_name() || 'User';

        const userLabel = new St.Label({
            style_class: 'aero7-lock-username',
            text: displayName,
            x_align: Clutter.ActorAlign.CENTER,
            style: [
                `font-size: ${m.usernameFont}px;`,
                'font-weight: 400;',
                'color: #FFFFFF;',
                'margin-top: 8px;',
                'text-shadow: 0 1px 4px rgba(0, 8, 22, 0.94), 0 2px 12px rgba(0, 8, 22, 0.78);',
            ].join(' '),
        });
        box.add_child(userLabel);

        const statusLabel = new St.Label({
            style_class: 'aero7-lock-status',
            text: this._t('locked'),
            x_align: Clutter.ActorAlign.CENTER,
            style: [
                `font-size: ${m.statusFont}px;`,
                'font-weight: 400;',
                'color: rgba(232, 246, 255, 0.92);',
                'text-shadow: 0 1px 3px rgba(0, 8, 22, 0.90);',
            ].join(' '),
        });
        box.add_child(statusLabel);

        return this._trackInjected(box);
    }

    _triggerAuthSubmit(authPrompt, entry) {
        try {
            if (entry && !entry.is_finalized?.() && entry.reactive === false)
                return;
            if (entry?.clutter_text && typeof entry.clutter_text.emit === 'function') {
                entry.clutter_text.emit('activate');
                return;
            }
            if (authPrompt && typeof authPrompt.emit === 'function')
                authPrompt.emit('next');
        } catch (_e) {
            // Non-fatal
        }
    }

    _buildSubmitButton(authPrompt, entry, m) {
        const state = {
            hover: false,
            active: false,
            disabled: Boolean(entry && entry.reactive === false),
        };
        const canvas = new St.DrawingArea({
            width: m.submitSize,
            height: m.submitSize,
        });
        canvas.connect('repaint', (area) => this._paintSubmitArrowButton(area, state));

        const btn = new St.Button({
            style_class: 'aero7-lock-submit-btn',
            reactive: !state.disabled,
            can_focus: true,
            track_hover: true,
            width: m.submitSize,
            height: m.submitSize,
            y_align: Clutter.ActorAlign.CENTER,
            child: canvas,
            style: 'padding: 0; margin-left: 5px; border: none; background-color: transparent; background-gradient-direction: none; border-radius: 4px;',
        });

        const refreshVisual = () => {
            if (btn.is_finalized?.())
                return;
            btn.set_style(
                state.hover && !state.disabled
                    ? 'padding: 0; margin-left: 5px; border: none; background-color: transparent; background-gradient-direction: none; border-radius: 4px; box-shadow: 0 0 12px rgba(72, 224, 255, 0.90);'
                    : 'padding: 0; margin-left: 5px; border: none; background-color: transparent; background-gradient-direction: none; border-radius: 4px;'
            );
            canvas.queue_repaint();
        };

        btn.connect('notify::hover', () => {
            state.hover = Boolean(btn.hover);
            refreshVisual();
        });
        btn.connect('button-press-event', () => {
            state.active = true;
            refreshVisual();
            return Clutter.EVENT_PROPAGATE;
        });
        btn.connect('button-release-event', () => {
            state.active = false;
            refreshVisual();
            return Clutter.EVENT_PROPAGATE;
        });
        btn.connect('clicked', () => {
            this._triggerAuthSubmit(authPrompt, entry);
        });

        if (entry && !entry.is_finalized?.()) {
            this._sub(this._authPromptSignals, entry, 'notify::reactive', () => {
                state.disabled = entry.reactive === false;
                if (!btn.is_finalized?.()) {
                    btn.reactive = !state.disabled;
                    refreshVisual();
                }
            });
        }

        return this._trackInjected(btn);
    }

    _buildSwitchUserCapsule(dialog, m, styles) {
        const row = new St.BoxLayout({
            style_class: 'aero7-lock-switch-user-row',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_align: Clutter.ActorAlign.CENTER,
            style: 'margin-top: 18px;',
        });

        const label = new St.Label({
            style_class: 'aero7-lock-switch-user-label',
            text: this._t('switchUser'),
            y_align: Clutter.ActorAlign.CENTER,
            style: `font-size: ${m.fontBase + 1}px; font-weight: 400; color: #FFFFFF;`,
        });

        const btn = new St.Button({
            style_class: 'aero7-lock-switch-user-btn',
            reactive: true,
            can_focus: true,
            track_hover: true,
            child: label,
            style: `${styles.capsuleNormalStyle} min-width: ${m.switchMinW}px; min-height: ${m.switchHeight}px; padding: 0 18px;`,
        });

        const applyCapsuleState = (pressed) => {
            if (btn.is_finalized?.())
                return;
            const base = pressed
                ? styles.capsuleActiveStyle
                : (btn.hover ? styles.capsuleHoverStyle : styles.capsuleNormalStyle);
            btn.set_style(`${base} min-width: ${m.switchMinW}px; min-height: ${m.switchHeight}px; padding: 0 18px;`);
        };

        btn.connect('notify::hover', () => applyCapsuleState(false));
        btn.connect('button-press-event', () => {
            applyCapsuleState(true);
            return Clutter.EVENT_PROPAGATE;
        });
        btn.connect('button-release-event', () => {
            applyCapsuleState(false);
            return Clutter.EVENT_PROPAGATE;
        });
        btn.connect('clicked', () => {
            this._closeActivePopup();
            try {
                if (typeof dialog?._otherUserClicked === 'function') {
                    dialog._otherUserClicked();
                    return;
                }
                const sysActions = SystemActions.getDefault();
                sysActions?.forceUpdate?.();
                sysActions?.activateSwitchUser?.();
            } catch (_e) {
                // Non-fatal on single-user configurations
            }
        });

        row.add_child(btn);
        return this._trackInjected(row);
    }

    _dressAuthPrompt(dialog, authPrompt, m, styles, forceRebuild) {
        if (!authPrompt || authPrompt.is_finalized?.())
            return;

        // Keep authPrompt transparent (remove dark outer card)
        this._applyActorStyle(authPrompt, FLOATING_PROMPT_CLASS, styles.floatingPromptStyle);

        if (forceRebuild || this._styledAuthPrompt !== authPrompt) {
            this._removeAuthPromptInjections();
            this._styledAuthPrompt = authPrompt;

            // 1. Replace stock circular user widget with Win7 double-layer glass avatar frame + username + Locked
            if (authPrompt._userWell)
                this._hideStockActor(authPrompt._userWell);
            this._win7IdentityBox = this._buildWin7IdentityHeader(authPrompt, m);
            try {
                authPrompt.insert_child_at_index(this._win7IdentityBox, 0);
            } catch (_e) {
                authPrompt.add_child(this._win7IdentityBox);
            }

            // 2. Style pure white Win7 password entry + flush-right blue crystal `→` submit button
            const entry = authPrompt._passwordEntry || authPrompt._entry || null;
            const cancelBtn = authPrompt.cancelButton || authPrompt._cancelButton || null;
            const stockNextBtn = authPrompt.nextButton || authPrompt._nextButton || null;
            if (cancelBtn)
                this._hideStockActor(cancelBtn);
            if (stockNextBtn)
                this._hideStockActor(stockNextBtn);

            if (entry && !entry.is_finalized?.()) {
                const entryBaseStyle = [
                    `width: ${m.entryWidth}px;`,
                    `min-height: ${m.entryHeight}px;`,
                    'margin: 0;',
                    'padding: 5px 10px;',
                    'border-radius: 3px;',
                    'border: 1px solid rgba(24, 58, 96, 0.84);',
                    'background-color: #FFFFFF;',
                    'color: #141B24;',
                    'caret-color: #141B24;',
                    `font-size: ${m.fontBase + 1}px;`,
                    'box-shadow: inset 0 1px 3px rgba(0, 20, 46, 0.34);',
                ].join(' ');
                const entryFocusStyle = [
                    `width: ${m.entryWidth}px;`,
                    `min-height: ${m.entryHeight}px;`,
                    'margin: 0;',
                    'padding: 5px 10px;',
                    'border-radius: 3px;',
                    'border: 1px solid #5CCEFF;',
                    'background-color: #FFFFFF;',
                    'color: #141B24;',
                    'caret-color: #141B24;',
                    `font-size: ${m.fontBase + 1}px;`,
                    'box-shadow: 0 0 14px rgba(84, 212, 255, 0.88);',
                ].join(' ');

                const isFocused = Boolean(entry.has_key_focus?.() || entry.clutter_text?.has_key_focus?.());
                this._applyActorStyle(entry, 'aero7-lock-password-entry', isFocused ? entryFocusStyle : entryBaseStyle);

                if (entry.clutter_text) {
                    this._sub(this._authPromptSignals, entry.clutter_text, 'key-focus-in', () => {
                        if (!entry.is_finalized?.())
                            entry.set_style(entryFocusStyle);
                    });
                    this._sub(this._authPromptSignals, entry.clutter_text, 'key-focus-out', () => {
                        if (!entry.is_finalized?.())
                            entry.set_style(entryBaseStyle);
                    });
                }

                // Locate the horizontal BoxLayout row holding the entry stack & stockNextBtn
                // (entry's direct parent in GNOME 49 AuthPrompt is a BinLayout stacking password/text entries!)
                const isHorizontalBox = (actor) => {
                    if (!actor || actor.is_finalized?.())
                        return false;
                    const lm = actor.layout_manager;
                    if (lm instanceof Clutter.BoxLayout)
                        return lm.orientation === Clutter.Orientation.HORIZONTAL;
                    if (actor instanceof St.BoxLayout)
                        return actor.orientation === Clutter.Orientation.HORIZONTAL;
                    return false;
                };

                let rowContainer = null;
                let anchorSibling = null;
                if (stockNextBtn && !stockNextBtn.is_finalized?.()) {
                    const nextParent = stockNextBtn.get_parent?.();
                    if (isHorizontalBox(nextParent)) {
                        rowContainer = nextParent;
                        anchorSibling = stockNextBtn;
                    }
                }
                if (!rowContainer) {
                    let cur = entry;
                    for (let depth = 0; depth < 4 && cur; depth++) {
                        const par = cur.get_parent?.();
                        if (!par || par === authPrompt)
                            break;
                        if (isHorizontalBox(par)) {
                            rowContainer = par;
                            anchorSibling = cur;
                            break;
                        }
                        cur = par;
                    }
                }
                if (rowContainer && !rowContainer.is_finalized?.()) {
                    this._applyActorStyle(rowContainer, 'aero7-lock-entry-row', 'spacing: 0px;');
                    this._submitButton = this._buildSubmitButton(authPrompt, entry, m);
                    try {
                        if (anchorSibling && anchorSibling.get_parent?.() === rowContainer)
                            rowContainer.insert_child_above(this._submitButton, anchorSibling);
                        else
                            rowContainer.add_child(this._submitButton);
                    } catch (_e) {
                        rowContainer.add_child(this._submitButton);
                    }
                } else {
                    const entryParent = entry.get_parent?.();
                    if (entryParent && !entryParent.is_finalized?.()) {
                        this._submitButton = this._buildSubmitButton(authPrompt, entry, m);
                        this._submitButton.x_align = Clutter.ActorAlign.END;
                        this._submitButton.y_align = Clutter.ActorAlign.CENTER;
                        this._submitButton.set_translation(m.submitSize + 6, 0, 0);
                        entryParent.add_child(this._submitButton);
                    }
                }
            }

            // 3. Keep Caps Lock warning & error message crisp and legible over aurora wallpaper
            if (authPrompt._capsLockWarningLabel) {
                this._applyActorStyle(
                    authPrompt._capsLockWarningLabel,
                    'aero7-lock-caps-warning',
                    'margin-top: 8px; padding: 4px 12px; border-radius: 4px; border: 1px solid rgba(255, 178, 168, 0.78); background-color: rgba(148, 28, 20, 0.76); color: #FFFFFF; text-shadow: 0 1px 2px rgba(0, 0, 0, 0.78);'
                );
            }
            if (authPrompt._message) {
                this._applyActorStyle(
                    authPrompt._message,
                    'aero7-lock-auth-message',
                    'margin-top: 8px; color: #FFFFFF; text-shadow: 0 1px 4px rgba(0, 10, 24, 0.94);'
                );
            }

            // 4. Centered translucent glass "Switch User" capsule below password row
            if (dialog._otherUserButton)
                this._hideStockActor(dialog._otherUserButton);
            this._switchUserRow = this._buildSwitchUserCapsule(dialog, m, styles);
            authPrompt.add_child(this._switchUserRow);
        }
    }

    _removeAuthPromptInjections() {
        this._disconnectAuthPromptSignals();
        for (const actor of [this._win7IdentityBox, this._submitButton, this._switchUserRow]) {
            if (!actor)
                continue;
            this._injectedActors.delete(actor);
            try {
                if (!actor.is_finalized?.())
                    actor.destroy();
            } catch (_e) {
                // Ignore
            }
        }
        this._win7IdentityBox = null;
        this._submitButton = null;
        this._switchUserRow = null;
        this._styledAuthPrompt = null;
    }

    // === BOTTOM THREE-ZONE WIN7 CHROME & POPUP MENUS ===

    _buildBrandWatermark(m) {
        const brand = resolveBrandWatermarkPath();
        if (brand) {
            return new St.Widget({
                style_class: 'aero7-lock-brand-watermark',
                width: m.brandW,
                height: m.brandH,
                opacity: 238,
                x_align: Clutter.ActorAlign.CENTER,
                y_align: Clutter.ActorAlign.CENTER,
                reactive: false,
                style: [
                    `width: ${m.brandW}px;`,
                    `height: ${m.brandH}px;`,
                    `background-image: url("${_escapeCssUri(brand.uri)}");`,
                    'background-size: contain;',
                    'background-position: center;',
                    'background-repeat: no-repeat;',
                ].join(' '),
            });
        }

        // Graceful open-source fallback: luminous 4-pane Aero7 jewel + white shadowed "Aero7 Glass"
        const fallbackBox = new St.BoxLayout({
            style_class: 'aero7-lock-brand-fallback',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
            reactive: false,
            style: 'spacing: 10px;',
        });

        const emblemSize = Math.max(24, Math.round(m.brandH * 0.56));
        const emblem = new St.DrawingArea({
            width: Math.round(emblemSize * 1.12),
            height: emblemSize,
            y_align: Clutter.ActorAlign.CENTER,
        });
        emblem.connect('repaint', (area) => this._paintBrandFallbackEmblem(area));
        fallbackBox.add_child(emblem);

        const titleFont = Math.max(20, Math.round(m.brandH * 0.48));
        const editionFont = Math.max(15, Math.round(m.brandH * 0.36));

        fallbackBox.add_child(new St.Label({
            style_class: 'aero7-lock-brand-fallback-title',
            text: 'Aero7',
            y_align: Clutter.ActorAlign.CENTER,
            style: [
                `font-size: ${titleFont}px;`,
                'font-weight: 300;',
                'color: rgba(255, 255, 255, 0.94);',
                'text-shadow: 0 2px 10px rgba(0, 10, 26, 0.78);',
            ].join(' '),
        }));

        fallbackBox.add_child(new St.Label({
            style_class: 'aero7-lock-brand-fallback-edition',
            text: 'Glass',
            y_align: Clutter.ActorAlign.CENTER,
            style: [
                `font-size: ${editionFont}px;`,
                'font-weight: 300;',
                'color: rgba(235, 248, 255, 0.86);',
                'text-shadow: 0 2px 10px rgba(0, 10, 26, 0.74);',
            ].join(' '),
        }));

        return fallbackBox;
    }

    _buildBottomChrome(dialog, m, styles) {
        this._connectInputSourceManager();

        const container = new St.Widget({
            style_class: 'aero7-lock-bottom-chrome',
            layout_manager: new Clutter.BinLayout(),
            reactive: false,
            width: m.monitor.width,
            height: m.monitor.height,
            x_expand: true,
            y_expand: true,
            x_align: Clutter.ActorAlign.FILL,
            y_align: Clutter.ActorAlign.FILL,
        });

        try {
            container.add_constraint(new Layout.MonitorConstraint({ primary: true }));
        } catch (_e) {
            container.set_position(m.monitor.x, m.monitor.y);
            container.set_size(m.monitor.width, m.monitor.height);
        }

        const bar = new St.BoxLayout({
            style_class: 'aero7-lock-bottom-bar',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
            y_expand: true,
            x_align: Clutter.ActorAlign.FILL,
            y_align: Clutter.ActorAlign.END,
            reactive: false,
            style: `padding: 0 ${m.edgePadX}px ${m.edgePadBottom}px ${m.edgePadX}px;`,
        });

        // 1. Bottom-Left: Blue crystal square "Ease of Access" button
        const leftZone = new St.BoxLayout({
            orientation: Clutter.Orientation.HORIZONTAL,
            y_align: Clutter.ActorAlign.END,
            x_align: Clutter.ActorAlign.START,
            style: `min-width: ${m.powerMainW + m.powerArrowW + m.imeMinW + 14}px;`,
        });

        const a11yState = { hover: false, active: false, menuOpen: false };
        const a11yCanvas = new St.DrawingArea({ width: m.a11yW, height: m.a11yH });
        a11yCanvas.connect('repaint', (area) => this._paintEaseOfAccessButton(area, a11yState));

        const a11yBtn = new St.Button({
            style_class: 'aero7-lock-a11y-btn',
            reactive: true,
            can_focus: true,
            track_hover: true,
            width: m.a11yW,
            height: m.a11yH,
            child: a11yCanvas,
            style: 'padding: 0; border: none; background-color: transparent; background-gradient-direction: none; border-radius: 4px;',
        });
        a11yBtn._aeroState = a11yState;
        a11yBtn._aeroCanvas = a11yCanvas;

        const syncA11yVisual = () => {
            if (a11yBtn.is_finalized?.())
                return;
            const lit = a11yState.hover || a11yState.menuOpen;
            a11yBtn.set_style(
                lit
                    ? 'padding: 0; border: none; background-color: transparent; background-gradient-direction: none; border-radius: 4px; box-shadow: 0 0 12px rgba(64, 224, 255, 0.86);'
                    : 'padding: 0; border: none; background-color: transparent; background-gradient-direction: none; border-radius: 4px; box-shadow: 0 2px 8px rgba(0, 10, 26, 0.42);'
            );
            a11yCanvas.queue_repaint();
        };
        a11yBtn.connect('notify::hover', () => {
            a11yState.hover = Boolean(a11yBtn.hover);
            syncA11yVisual();
        });
        a11yBtn.connect('button-press-event', () => {
            a11yState.active = true;
            syncA11yVisual();
            return Clutter.EVENT_PROPAGATE;
        });
        a11yBtn.connect('button-release-event', () => {
            a11yState.active = false;
            syncA11yVisual();
            return Clutter.EVENT_PROPAGATE;
        });
        a11yBtn.connect('clicked', () => {
            this._toggleA11yMenu(dialog, a11yBtn, m);
        });
        this._a11yBtn = a11yBtn;
        leftZone.add_child(a11yBtn);
        bar.add_child(leftZone);

        // 2. Bottom-Center: Brand Watermark (image or procedural fallback)
        const centerZone = new St.BoxLayout({
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.END,
        });
        centerZone.add_child(this._buildBrandWatermark(m));
        bar.add_child(centerZone);

        // 3. Bottom-Right: Keyboard/IME Pill + Classic Ruby Power Split Button (`⏻ | ▴`)
        const rightZone = new St.BoxLayout({
            orientation: Clutter.Orientation.HORIZONTAL,
            x_align: Clutter.ActorAlign.END,
            y_align: Clutter.ActorAlign.END,
            style: 'spacing: 10px;',
        });

        // 3a. Input Method / Keyboard Layout Indicator Pill
        const imeLabel = new St.Label({
            style_class: 'aero7-lock-ime-label',
            text: this._getCurrentInputShortCode(),
            y_align: Clutter.ActorAlign.CENTER,
            style: `font-size: ${m.fontBase}px; font-weight: 600; color: #FFFFFF;`,
        });
        this._imeLabel = imeLabel;

        const imeBtn = new St.Button({
            style_class: 'aero7-lock-ime-btn',
            reactive: true,
            can_focus: true,
            track_hover: true,
            child: imeLabel,
            style: `${styles.capsuleNormalStyle} min-width: ${m.imeMinW}px; height: ${m.powerH}px; padding: 0 10px;`,
        });
        const syncImeVisual = (pressed) => {
            if (imeBtn.is_finalized?.())
                return;
            const st = pressed
                ? styles.capsuleActiveStyle
                : ((imeBtn.hover || this._activePopupKind === 'ime') ? styles.capsuleHoverStyle : styles.capsuleNormalStyle);
            imeBtn.set_style(`${st} min-width: ${m.imeMinW}px; height: ${m.powerH}px; padding: 0 10px;`);
        };
        imeBtn.connect('notify::hover', () => syncImeVisual(false));
        imeBtn.connect('button-press-event', () => {
            syncImeVisual(true);
            return Clutter.EVENT_PROPAGATE;
        });
        imeBtn.connect('button-release-event', () => {
            syncImeVisual(false);
            return Clutter.EVENT_PROPAGATE;
        });
        imeBtn.connect('clicked', () => {
            this._onImeButtonClicked(dialog, imeBtn, m);
        });
        this._imeBtn = imeBtn;
        rightZone.add_child(imeBtn);

        // 3b. Ruby-Red Glass Power Split Button (`⏻ | ▴`)
        const powerSplitWrap = new St.BoxLayout({
            style_class: 'aero7-lock-power-split',
            orientation: Clutter.Orientation.HORIZONTAL,
            style: 'spacing: 0px; border-radius: 4px; box-shadow: 0 2px 10px rgba(0, 8, 22, 0.50);',
        });

        const makePowerSeg = (isArrowCap, segW) => {
            const segState = { hover: false, active: false, menuOpen: false };
            const canvas = new St.DrawingArea({ width: segW, height: m.powerH });
            canvas.connect('repaint', (area) => this._paintPowerSplitSegment(area, isArrowCap, segState));

            const segBtn = new St.Button({
                style_class: isArrowCap ? 'aero7-lock-power-arrow-btn' : 'aero7-lock-power-main-btn',
                reactive: true,
                can_focus: true,
                track_hover: true,
                width: segW,
                height: m.powerH,
                child: canvas,
                style: 'padding: 0; border: none; background-color: transparent; background-gradient-direction: none;',
            });
            segBtn._aeroState = segState;
            segBtn._aeroCanvas = canvas;

            const syncSeg = () => {
                if (segBtn.is_finalized?.())
                    return;
                const lit = segState.hover || segState.menuOpen;
                segBtn.set_style(
                    lit
                        ? 'padding: 0; border: none; background-color: transparent; background-gradient-direction: none; box-shadow: 0 0 12px rgba(255, 92, 82, 0.88);'
                        : 'padding: 0; border: none; background-color: transparent; background-gradient-direction: none;'
                );
                canvas.queue_repaint();
            };
            segBtn.connect('notify::hover', () => {
                segState.hover = Boolean(segBtn.hover);
                syncSeg();
            });
            segBtn.connect('button-press-event', () => {
                segState.active = true;
                syncSeg();
                return Clutter.EVENT_PROPAGATE;
            });
            segBtn.connect('button-release-event', () => {
                segState.active = false;
                syncSeg();
                return Clutter.EVENT_PROPAGATE;
            });
            segBtn.connect('clicked', () => {
                this._togglePowerMenu(dialog, powerSplitWrap, m);
            });
            return segBtn;
        };

        this._powerMainBtn = makePowerSeg(false, m.powerMainW);
        this._powerArrowBtn = makePowerSeg(true, m.powerArrowW);
        powerSplitWrap.add_child(this._powerMainBtn);
        powerSplitWrap.add_child(this._powerArrowBtn);
        rightZone.add_child(powerSplitWrap);

        bar.add_child(rightZone);
        container.add_child(bar);

        dialog.add_child(container);
        return this._trackInjected(container);
    }

    _getOrderedInputSources() {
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

    _getCurrentInputShortCode() {
        const sources = this._getOrderedInputSources();
        const cur = this._ism?.currentSource || sources[0] || null;
        return _resolveInputShortCode(cur);
    }

    _updateImeIndicator() {
        if (!this._imeLabel || this._imeLabel.is_finalized?.())
            return;
        try {
            this._imeLabel.set_text(this._getCurrentInputShortCode());
        } catch (_e) {
            // Ignore
        }
    }

    _onImeButtonClicked(dialog, anchor, m) {
        const sources = this._getOrderedInputSources();
        if (sources.length <= 1)
            return;
        if (sources.length === 2) {
            // Fast 1-click toggle between 2 layouts (e.g. EN <-> CN)
            const cur = this._ism?.currentSource;
            const next = sources.find((s) => s !== cur) || sources[0];
            try {
                next?.activate?.(true);
            } catch (_e) {
                // Ignore
            }
            this._updateImeIndicator();
            return;
        }
        this._toggleImeMenu(dialog, anchor, m, sources);
    }

    // === CORNER GLASS POPUP MENUS (A11Y / POWER / IME) ===

    _syncCornerMenuButtonStates() {
        const updateBtn = (btn, open) => {
            if (!btn || btn.is_finalized?.() || !btn._aeroState)
                return;
            btn._aeroState.menuOpen = open;
            btn._aeroCanvas?.queue_repaint?.();
        };
        updateBtn(this._a11yBtn, this._activePopupKind === 'a11y');
        updateBtn(this._powerMainBtn, this._activePopupKind === 'power');
        updateBtn(this._powerArrowBtn, this._activePopupKind === 'power');
    }

    _closeActivePopup() {
        this._activePopupKind = null;
        if (this._popupStageKeyId) {
            try {
                global.stage?.disconnect?.(this._popupStageKeyId);
            } catch (_e) {
                // Ignore
            }
            this._popupStageKeyId = 0;
        }
        for (const actor of [this._popupMenu, this._popupBackdrop]) {
            if (!actor)
                continue;
            this._injectedActors.delete(actor);
            try {
                if (!actor.is_finalized?.())
                    actor.destroy();
            } catch (_e) {
                // Ignore
            }
        }
        this._popupMenu = null;
        this._popupBackdrop = null;
        this._syncCornerMenuButtonStates();
    }

    _openGlassPopupMenu(dialog, kind, anchor, m, titleText, items, alignRight = false) {
        if (this._activePopupKind === kind) {
            this._closeActivePopup();
            return;
        }
        this._closeActivePopup();

        const styles = this._currentStyles || computeLockScreenGlassStyles(
            this._settings?.get_string('glass-tint-color'),
            this._settings?.get_double('glass-opacity')
        );

        // Transparent click-outside backdrop (no Main.pushModal so ScreenShield modality stays untouched)
        const backdrop = new St.Widget({
            style_class: 'aero7-lock-popup-backdrop',
            reactive: true,
            x: 0,
            y: 0,
            width: Math.max(1, global.stage?.width ?? m.monitor.width),
            height: Math.max(1, global.stage?.height ?? m.monitor.height),
        });
        backdrop.connect('button-press-event', () => {
            this._closeActivePopup();
            return Clutter.EVENT_STOP;
        });
        dialog.add_child(backdrop);
        this._popupBackdrop = this._trackInjected(backdrop);

        const menu = new St.BoxLayout({
            style_class: 'aero7-lock-popup-menu',
            orientation: Clutter.Orientation.VERTICAL,
            reactive: true,
            style: `${styles.popupMenuStyle} min-width: ${Math.round(188 * m.density)}px; spacing: 2px;`,
        });

        if (titleText) {
            menu.add_child(new St.Label({
                style_class: 'aero7-lock-popup-header',
                text: titleText,
                style: [
                    `font-size: ${Math.max(10, m.fontBase - 1)}px;`,
                    'font-weight: 600;',
                    'color: rgba(196, 232, 255, 0.92);',
                    'padding: 4px 10px 6px 10px;',
                    'border-bottom: 1px solid rgba(255, 255, 255, 0.18);',
                    'margin-bottom: 3px;',
                ].join(' '),
            }));
        }

        const itemNormalStyle = 'padding: 6px 12px; border-radius: 4px; border: 1px solid transparent; background-color: transparent;';
        const itemHoverStyle = [
            'padding: 6px 12px;',
            'border-radius: 4px;',
            'border: 1px solid rgba(176, 232, 255, 0.84);',
            'background-gradient-direction: vertical;',
            'background-gradient-start: rgba(192, 236, 255, 0.44);',
            'background-gradient-end: rgba(44, 134, 212, 0.42);',
            'box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.60);',
        ].join(' ');

        for (const item of items) {
            if (item.sep) {
                menu.add_child(new St.Widget({
                    style_class: 'aero7-lock-popup-sep',
                    x_expand: true,
                    style: 'height: 1px; margin: 3px 6px; background-color: rgba(255, 255, 255, 0.22);',
                }));
                continue;
            }

            const row = new St.BoxLayout({
                orientation: Clutter.Orientation.HORIZONTAL,
                x_expand: true,
                style: 'spacing: 8px;',
            });

            if (item.checkable) {
                row.add_child(new St.Label({
                    text: item.checked ? '✓' : ' ',
                    y_align: Clutter.ActorAlign.CENTER,
                    style: `min-width: 14px; font-size: ${m.fontBase}px; font-weight: 700; color: #8EF4FF;`,
                }));
            }

            const textLbl = new St.Label({
                text: item.label,
                x_expand: true,
                x_align: Clutter.ActorAlign.START,
                y_align: Clutter.ActorAlign.CENTER,
                style: [
                    `font-size: ${m.fontBase}px;`,
                    `font-weight: ${item.emphasis ? '600' : '400'};`,
                    `color: ${item.destructive ? '#FFD6D2' : '#FFFFFF'};`,
                    'text-shadow: 0 1px 2px rgba(0, 8, 22, 0.82);',
                ].join(' '),
            });
            textLbl.clutter_text?.set_ellipsize?.(Pango.EllipsizeMode.END);
            row.add_child(textLbl);

            const btn = new St.Button({
                style_class: 'aero7-lock-popup-item',
                reactive: true,
                can_focus: true,
                track_hover: true,
                x_expand: true,
                x_align: Clutter.ActorAlign.FILL,
                child: row,
                style: itemNormalStyle,
            });
            btn.connect('notify::hover', () => {
                if (!btn.is_finalized?.())
                    btn.set_style(btn.hover ? itemHoverStyle : itemNormalStyle);
            });
            btn.connect('clicked', () => {
                if (!item.keepOpen)
                    this._closeActivePopup();
                try {
                    item.onClick?.();
                } catch (_e) {
                    // Non-fatal
                }
            });
            menu.add_child(btn);
        }

        dialog.add_child(menu);
        this._popupMenu = this._trackInjected(menu);
        this._activePopupKind = kind;
        this._syncCornerMenuButtonStates();

        // Position menu flush above anchor button, clamped within primary monitor
        const mon = m.monitor;
        const [ax, ay] = anchor.get_transformed_position();
        const [aw] = anchor.get_transformed_size();
        const [, natW] = menu.get_preferred_width(-1);
        const [, natH] = menu.get_preferred_height(-1);
        const menuW = Math.max(Math.round(188 * m.density), Math.ceil(natW));
        const menuH = Math.ceil(natH);

        let px = alignRight ? Math.round(ax + aw - menuW) : Math.round(ax);
        let py = Math.round(ay - menuH - 8);
        px = _clamp(px, mon.x + 8, Math.max(mon.x + 8, mon.x + mon.width - menuW - 8));
        py = _clamp(py, mon.y + 8, Math.max(mon.y + 8, mon.y + mon.height - menuH - 8));
        menu.set_position(px, py);

        // Close popup cleanly on Escape
        if (global.stage && typeof global.stage.connect === 'function') {
            this._popupStageKeyId = global.stage.connect('captured-event', (_stage, event) => {
                if (event.type() === Clutter.EventType.KEY_PRESS &&
                    event.get_key_symbol() === Clutter.KEY_Escape) {
                    this._closeActivePopup();
                    return Clutter.EVENT_STOP;
                }
                return Clutter.EVENT_PROPAGATE;
            });
        }
    }

    _toggleA11yMenu(dialog, anchor, m) {
        const a11yAppsGSettings = _safeNewExternalGSettings('org.gnome.desktop.a11y.applications');
        const a11yIfaceGSettings = _safeNewExternalGSettings('org.gnome.desktop.a11y.interface');
        const desktopIfaceGSettings = _safeNewExternalGSettings('org.gnome.desktop.interface');

        const getBool = (gs, key) => {
            try {
                return Boolean(gs?.get_boolean(key));
            } catch (_e) {
                return false;
            }
        };
        const toggleBool = (gs, key) => {
            try {
                if (gs)
                    gs.set_boolean(key, !gs.get_boolean(key));
            } catch (_e) {
                // Ignore
            }
        };
        const isLargeText = () => {
            try {
                return Number(desktopIfaceGSettings?.get_double('text-scaling-factor') ?? 1.0) >= 1.2;
            } catch (_e) {
                return false;
            }
        };
        const toggleLargeText = () => {
            try {
                if (desktopIfaceGSettings)
                    desktopIfaceGSettings.set_double('text-scaling-factor', isLargeText() ? 1.0 : 1.25);
            } catch (_e) {
                // Ignore
            }
        };

        const items = [
            {
                label: this._t('a11yKeyboard'),
                checkable: true,
                checked: getBool(a11yAppsGSettings, 'screen-keyboard-enabled'),
                onClick: () => toggleBool(a11yAppsGSettings, 'screen-keyboard-enabled'),
            },
            {
                label: this._t('a11yHighContrast'),
                checkable: true,
                checked: getBool(a11yIfaceGSettings, 'high-contrast'),
                onClick: () => toggleBool(a11yIfaceGSettings, 'high-contrast'),
            },
            {
                label: this._t('a11yLargeText'),
                checkable: true,
                checked: isLargeText(),
                onClick: () => toggleLargeText(),
            },
            {
                label: this._t('a11yScreenReader'),
                checkable: true,
                checked: getBool(a11yAppsGSettings, 'screen-reader-enabled'),
                onClick: () => toggleBool(a11yAppsGSettings, 'screen-reader-enabled'),
            },
        ];

        this._openGlassPopupMenu(dialog, 'a11y', anchor, m, this._t('easeOfAccess'), items, false);
    }

    _callLogindPower(methodName) {
        try {
            Gio.DBus.system.call(
                'org.freedesktop.login1',
                '/org/freedesktop/login1',
                'org.freedesktop.login1.Manager',
                methodName,
                new GLib.Variant('(b)', [true]),
                null,
                Gio.DBusCallFlags.NONE,
                3000,
                null,
                null
            );
        } catch (_e) {
            // Non-fatal if logind forbids unprivileged power action
        }
    }

    _invokePowerAction(action) {
        const sysActions = SystemActions.getDefault();
        try {
            sysActions?.forceUpdate?.();
        } catch (_e) {
            // Ignore
        }

        try {
            if (action === 'restart') {
                if (sysActions && typeof sysActions.activateRestart === 'function' && sysActions.can_restart !== false) {
                    sysActions.activateRestart();
                    return;
                }
                this._callLogindPower('Reboot');
                return;
            }
            if (action === 'sleep') {
                if (sysActions && typeof sysActions.activateSuspend === 'function' && sysActions.can_suspend !== false) {
                    sysActions.activateSuspend();
                    return;
                }
                this._callLogindPower('Suspend');
                return;
            }
            if (action === 'shutdown') {
                if (sysActions && typeof sysActions.activatePowerOff === 'function' && sysActions.can_power_off !== false) {
                    sysActions.activatePowerOff();
                    return;
                }
                this._callLogindPower('PowerOff');
            }
        } catch (_e) {
            if (action === 'restart')
                this._callLogindPower('Reboot');
            else if (action === 'sleep')
                this._callLogindPower('Suspend');
            else if (action === 'shutdown')
                this._callLogindPower('PowerOff');
        }
    }

    _togglePowerMenu(dialog, anchor, m) {
        const items = [
            {
                label: this._t('restart'),
                onClick: () => this._invokePowerAction('restart'),
            },
            {
                label: this._t('sleep'),
                onClick: () => this._invokePowerAction('sleep'),
            },
            { sep: true },
            {
                label: this._t('shutdown'),
                emphasis: true,
                destructive: true,
                onClick: () => this._invokePowerAction('shutdown'),
            },
        ];
        this._openGlassPopupMenu(dialog, 'power', anchor, m, this._t('powerTitle'), items, true);
    }

    _toggleImeMenu(dialog, anchor, m, sources) {
        const cur = this._ism?.currentSource || null;
        const items = sources.map((src) => ({
            label: `${_resolveInputShortCode(src)}  ·  ${src.displayName || src.id || ''}`,
            checkable: true,
            checked: src === cur,
            onClick: () => {
                try {
                    src.activate?.(true);
                } catch (_e) {
                    // Ignore
                }
                this._updateImeIndicator();
            },
        }));
        this._openGlassPopupMenu(dialog, 'ime', anchor, m, this._t('inputLanguage'), items, true);
    }

    // === MAIN ORCHESTRATION ===

    _applyIfActive(forceRebuild = false) {
        if (!this._settings?.get_boolean('enable-lockscreen-style')) {
            this._restoreAll();
            return;
        }
        const shield = Main.screenShield;
        if (!shield || !shield.active) {
            this._restoreAll();
            return;
        }

        const dialog = shield._dialog;
        if (!dialog || dialog.is_finalized?.()) {
            this._restoreAll();
            return;
        }

        const isNewDialog = this._activeDialog !== dialog;
        if (isNewDialog) {
            this._restoreAll();
            this._watchDialog(dialog);
        }

        try {
            const tintHex = this._settings.get_string('glass-tint-color');
            const glassOpacity = this._settings.get_double('glass-opacity');
            const styles = computeLockScreenGlassStyles(tintHex, glassOpacity);
            const m = this._getLayoutMetrics();
            const scaleChanged = this._lastScaleKey !== m.key;
            const needRebuild = forceRebuild || isNewDialog || scaleChanged;

            this._currentStyles = styles;
            this._lastScaleKey = m.key;

            // 1. Crisp aurora logon wallpaper + zero dark blur + hidden `#panel.lock-screen`
            this._applyCrispAuroraBackground(dialog, needRebuild);
            this._hideLockTopPanel();

            // 2. Root unlock dialog class, hide stock corner switch-user icon, & airy standby clock curtain
            this._applyActorStyle(dialog, DIALOG_CLASS, null);
            if (dialog._otherUserButton)
                this._hideStockActor(dialog._otherUserButton);
            if (dialog._switchUserButton)
                this._hideStockActor(dialog._switchUserButton);
            if (dialog._clock && dialog._clock !== dialog)
                this._applyActorStyle(dialog._clock, CLOCK_CARD_CLASS, styles.clockStyle);

            // 3. Remove heavy dark outer card from `_promptBox` & dress Win7 floating `_authPrompt`
            if (dialog._promptBox && dialog._promptBox !== dialog)
                this._applyActorStyle(dialog._promptBox, FLOATING_PROMPT_CLASS, styles.floatingPromptStyle);

            const authPrompt = dialog._authPrompt || dialog._promptBox?._authPrompt || null;
            if (authPrompt && authPrompt !== dialog)
                this._dressAuthPrompt(dialog, authPrompt, m, styles, needRebuild);

            // 4. Bottom 3-zone Win7 controls & brand watermark
            if (needRebuild && this._bottomChrome) {
                this._closeActivePopup();
                this._injectedActors.delete(this._bottomChrome);
                try {
                    if (!this._bottomChrome.is_finalized?.())
                        this._bottomChrome.destroy();
                } catch (_e) {
                    // Ignore
                }
                this._bottomChrome = null;
                this._a11yBtn = null;
                this._imeBtn = null;
                this._imeLabel = null;
                this._powerMainBtn = null;
                this._powerArrowBtn = null;
            }
            if (!this._bottomChrome || this._bottomChrome.is_finalized?.())
                this._bottomChrome = this._buildBottomChrome(dialog, m, styles);
        } catch (_e) {
            // Non-fatal across minor GNOME Shell 47-49 point updates
        }
    }

    _removeAllInjectedActors() {
        this._closeActivePopup();
        for (const actor of [...this._injectedActors]) {
            try {
                if (actor && !actor.is_finalized?.())
                    actor.destroy();
            } catch (_e) {
                // Already destroyed with dialog
            }
        }
        this._injectedActors.clear();
        this._backdropActors.length = 0;
        this._win7IdentityBox = null;
        this._submitButton = null;
        this._switchUserRow = null;
        this._bottomChrome = null;
        this._a11yBtn = null;
        this._imeBtn = null;
        this._imeLabel = null;
        this._powerMainBtn = null;
        this._powerArrowBtn = null;
        this._styledAuthPrompt = null;
    }

    _restoreAll() {
        this._clearTimers();
        this._disconnectAuthPromptSignals();
        this._disconnectDialogSignals();
        this._disconnectInputSourceManager();
        this._removeAllInjectedActors();
        this._restoreLockTopPanel();
        this._restoreHiddenStockActors();

        for (const [fx, saved] of this._modifiedBlurs.entries()) {
            try {
                if (saved.prop && saved.origBlur !== null && saved.origBlur !== undefined)
                    fx[saved.prop] = saved.origBlur;
                if (saved.origBrightness !== undefined)
                    fx.brightness = saved.origBrightness;
            } catch (_e) {
                // Ignore disposed effect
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
            } catch (_e) {
                // Ignore
            }
        }
        this._activeDialog = null;
        this._lastScaleKey = '';
    }

    destroy() {
        this._enabled = false;
        for (const [obj, id] of this._signals) {
            try {
                obj?.disconnect?.(id);
            } catch (_e) {
                // Ignore
            }
        }
        this._signals.length = 0;
        this._restoreAll();
    }
}

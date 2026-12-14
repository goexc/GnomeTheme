// Aero7 Glass - Shared Windows 7 Ultimate (authui.dll / LogonUI) Pure ESM Engine
// Zero desktop-manager & zero GSettings-schema dependency: runs standalone in both
// `unlock-dialog` (via AeroLockScreenStyler) and `gdm` (via aero7-logon@aero7-theme).
//
// Targets GNOME Shell 47-49 (`UnlockDialog`, `LoginDialog`, `AuthPrompt`):
//   - Sprite-first loading from `logon/` (PNG/SVG) with 1:1 open-source Cairo pillow-squircle fallback
//   - Locale-aware brand watermark (`aero7-logon-brand-zh.png` on zh-* -> `aero7-logon-brand.png` -> Cairo)
//   - Instant UnlockDialog bypass of GNOME 49 pre-clock curtain straight into Win7 password screen
//   - Vertical ~44% golden anchor, 238x238 pillow crystal avatar frame (157x157 cutout), hidden PasswordEntry peek icon
//   - Pure white recessed password box + 4px blue crystal `→` submit button + centered Switch User glass capsule
//   - Win7 cyan rotating ring Welcome/Unlocking transition + classic error state with single OK button
//   - 4-corner & bottom 3-zone chrome: top-left multi-layout language square, bottom-left Ease of Access + Win32 #F0F0F0 popup,
//     bottom-center watermark, bottom-right ruby power split (main = default shutdown, right wing `▴` = Win32 #F0F0F0 menu)
//   - GDM horizontal centered 100x100 pillow user tile wall + Other User + low-noise Session selector
//   - Rate-limited error logging + automatic anti-brick circuit breaker restoring stock GNOME UI on failure

import Cairo from 'gi://cairo';
import Clutter from 'gi://Clutter';
import Gdm from 'gi://Gdm';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import St from 'gi://St';

import * as Layout from 'resource:///org/gnome/shell/ui/layout.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as InputSourceManager from 'resource:///org/gnome/shell/ui/status/keyboard.js';
import * as SystemActions from 'resource:///org/gnome/shell/misc/systemActions.js';

const DIALOG_CLASS = 'aero7-unlock-dialog';
const GDM_DIALOG_CLASS = 'aero7-gdm-dialog';
const FLOATING_PROMPT_CLASS = 'aero7-lock-floating-prompt';
const PANEL_HIDDEN_CLASS = 'aero7-lock-panel-hidden';

const SYSTEM_LOGON_DIR = '/usr/share/aero7-glass/logon';
const SYSTEM_BG_DIR = '/usr/share/backgrounds/aero7-glass';
const SYSTEM_LOGON_WALLPAPER = `${SYSTEM_BG_DIR}/aero7-logon.png`;
const SYSTEM_BRAND_WATERMARK = `${SYSTEM_BG_DIR}/aero7-logon-brand.png`;
const SYSTEM_BRAND_WATERMARK_ZH = `${SYSTEM_BG_DIR}/aero7-logon-brand-zh.png`;

// Mirrors GNOME Shell AuthPromptStatus enum values (gdm/authPrompt.js)
const AUTH_STATUS = {
    NOT_VERIFYING: 0,
    VERIFYING: 1,
    VERIFICATION_FAILED: 2,
    VERIFICATION_SUCCEEDED: 3,
    VERIFICATION_CANCELLED: 4,
    VERIFICATION_IN_PROGRESS: 5,
};

// Standalone 5-language LogonUI dictionary (en, zh-CN, zh-TW, ja, ko) for schema-free GDM execution
export const LOGON_STRINGS = {
    en: {
        locked: 'Locked',
        switchUser: 'Switch User',
        otherUser: 'Other User',
        passwordHint: 'Password',
        usernameHint: 'User name',
        welcome: 'Welcome',
        unlocking: 'Unlocking',
        authFailed: 'The user name or password is incorrect.',
        ok: 'OK',
        cancel: 'Cancel',
        easeOfAccess: 'Ease of Access',
        a11yKeyboard: 'On-Screen Keyboard',
        a11yHighContrast: 'High Contrast',
        a11yLargeText: 'Large Text',
        a11yScreenReader: 'Screen Reader',
        powerTitle: 'Shut down',
        logOff: 'Log off',
        restart: 'Restart',
        sleep: 'Sleep',
        shutdown: 'Shut down',
        inputLanguage: 'Keyboard Layout',
        sessionTitle: 'Session',
        submit: 'Submit',
        capsLockTitle: 'Caps Lock is on',
        capsLockBody: 'Having Caps Lock on may cause you to enter your password incorrectly.',
    },
    'zh-CN': {
        locked: '已锁定',
        switchUser: '切换用户',
        otherUser: '其他用户',
        passwordHint: '密码',
        usernameHint: '用户名',
        welcome: '欢迎',
        unlocking: '正在解锁',
        authFailed: '用户名或密码不正确。',
        ok: '确定',
        cancel: '取消',
        easeOfAccess: '轻松访问',
        a11yKeyboard: '屏幕键盘',
        a11yHighContrast: '高对比度',
        a11yLargeText: '大号文本',
        a11yScreenReader: '屏幕阅读器',
        powerTitle: '关机',
        logOff: '注销',
        restart: '重新启动',
        sleep: '睡眠',
        shutdown: '关机',
        inputLanguage: '键盘布局',
        sessionTitle: '桌面会话',
        submit: '提交',
        capsLockTitle: 'Caps Lock 已打开',
        capsLockBody: '打开 Caps Lock 可能会导致您错误地输入密码。',
    },
    'zh-TW': {
        locked: '已鎖定',
        switchUser: '切換使用者',
        otherUser: '其他使用者',
        passwordHint: '密碼',
        usernameHint: '使用者名稱',
        welcome: '歡迎',
        unlocking: '正在解鎖',
        authFailed: '使用者名稱或密碼不正確。',
        ok: '確定',
        cancel: '取消',
        easeOfAccess: '輕鬆存取',
        a11yKeyboard: '螢幕小鍵盤',
        a11yHighContrast: '高對比',
        a11yLargeText: '大字體',
        a11yScreenReader: '螢幕報讀程式',
        powerTitle: '關機',
        logOff: '登出',
        restart: '重新啟動',
        sleep: '睡眠',
        shutdown: '關機',
        inputLanguage: '鍵盤配置',
        sessionTitle: '工作階段',
        submit: '提交',
        capsLockTitle: 'Caps Lock 已開啟',
        capsLockBody: '開啟 Caps Lock 可能會導致您錯誤地輸入密碼。',
    },
    ja: {
        locked: 'ロック済み',
        switchUser: 'ユーザーの切り替え',
        otherUser: '他のユーザー',
        passwordHint: 'パスワード',
        usernameHint: 'ユーザー名',
        welcome: 'ようこそ',
        unlocking: 'ロック解除中',
        authFailed: 'ユーザー名またはパスワードが正しくありません。',
        ok: 'OK',
        cancel: 'キャンセル',
        easeOfAccess: 'コンピューターの簡単操作',
        a11yKeyboard: 'スクリーン キーボード',
        a11yHighContrast: 'ハイ コントラスト',
        a11yLargeText: '大きい文字',
        a11yScreenReader: 'スクリーン リーダー',
        powerTitle: 'シャットダウン',
        logOff: 'ログオフ',
        restart: '再起動',
        sleep: 'スリープ',
        shutdown: 'シャットダウン',
        inputLanguage: 'キーボード レイアウト',
        sessionTitle: 'セッション',
        submit: '送信',
        capsLockTitle: 'Caps Lock がオンになっています',
        capsLockBody: 'Caps Lock がオンになっていると、パスワードを正しく入力できない場合があります。',
    },
    ko: {
        locked: '잠김',
        switchUser: '사용자 전환',
        otherUser: '다른 사용자',
        passwordHint: '암호',
        usernameHint: '사용자 이름',
        welcome: '환영합니다',
        unlocking: '잠금 해제 중',
        authFailed: '사용자 이름 또는 암호가 올바르지 않습니다.',
        ok: '확인',
        cancel: '취소',
        easeOfAccess: '접근성',
        a11yKeyboard: '화상 키보드',
        a11yHighContrast: '고대비',
        a11yLargeText: '큰 텍스트',
        a11yScreenReader: '화면 읽기',
        powerTitle: '시스템 종료',
        logOff: '로그오프',
        restart: '다시 시작',
        sleep: '절전',
        shutdown: '시스템 종료',
        inputLanguage: '키보드 레이아웃',
        sessionTitle: '세션',
        submit: '제출',
        capsLockTitle: 'Caps Lock이 켜져 있습니다',
        capsLockBody: 'Caps Lock이 켜져 있으면 암호를 잘못 입력할 수 있습니다.',
    },
};

// === RATE-LIMITED LOGGING ===

const _loggedErrorKeys = new Set();

function _logOnce(key, err, context) {
    const tag = `${key}:${err?.message || String(err || '')}`;
    if (_loggedErrorKeys.has(tag))
        return;
    if (_loggedErrorKeys.size > 128)
        _loggedErrorKeys.clear();
    _loggedErrorKeys.add(tag);
    if (err instanceof Error)
        logError(err, `[Aero7-Logon] ${context}`);
    else
        console.warn(`[Aero7-Logon] ${context}: ${String(err)}`);
}

// === PURE UTILITIES ===

function _clamp(val, min, max) {
    const n = Number(val);
    if (!Number.isFinite(n))
        return min;
    return Math.max(min, Math.min(max, n));
}

function _hexToRgbNormalized(hex) {
    const clean = String(hex || '#246BB2').replace('#', '').trim();
    if (clean.length !== 6)
        return [0.141, 0.420, 0.698];
    const r = parseInt(clean.slice(0, 2), 16) / 255.0;
    const g = parseInt(clean.slice(2, 4), 16) / 255.0;
    const b = parseInt(clean.slice(4, 6), 16) / 255.0;
    if (Number.isNaN(r) || Number.isNaN(g) || Number.isNaN(b))
        return [0.141, 0.420, 0.698];
    return [r, g, b];
}

function _rgbToCss(rgb, alpha = 1.0) {
    const r = Math.round(_clamp(rgb[0], 0, 1) * 255);
    const g = Math.round(_clamp(rgb[1], 0, 1) * 255);
    const b = Math.round(_clamp(rgb[2], 0, 1) * 255);
    return `rgba(${r}, ${g}, ${b}, ${_clamp(alpha, 0, 1).toFixed(3)})`;
}

export function detectLogonLanguage() {
    let names = [];
    try {
        names = GLib.get_language_names() || [];
    } catch (err) {
        _logOnce('detect-lang', err, 'Failed to query GLib language names');
        return 'en';
    }
    for (const raw of names) {
        if (!raw)
            continue;
        const norm = String(raw).toLowerCase().replace(/_/g, '-');
        if (norm.startsWith('zh-tw') || norm.startsWith('zh-hk') || norm.startsWith('zh-mo') || norm.includes('hant'))
            return 'zh-TW';
        if (norm === 'zh' || norm.startsWith('zh-cn') || norm.startsWith('zh-sg') || norm.includes('hans'))
            return 'zh-CN';
        if (norm === 'ja' || norm.startsWith('ja-'))
            return 'ja';
        if (norm === 'ko' || norm.startsWith('ko-'))
            return 'ko';
        if (norm === 'en' || norm.startsWith('en-'))
            return 'en';
    }
    return 'en';
}

function _isChineseLang(lang) {
    const norm = String(lang || '').toLowerCase();
    return norm === 'zh' || norm.startsWith('zh-') || norm.startsWith('zh_');
}

function _isNonEmptyRegularFile(path) {
    if (!path || typeof path !== 'string')
        return false;
    try {
        if (!GLib.file_test(path, GLib.FileTest.IS_REGULAR))
            return false;
        const file = Gio.File.new_for_path(path);
        const info = file.query_info('standard::size', Gio.FileQueryInfoFlags.NONE, null);
        return Boolean(info && info.get_size() > 0);
    } catch (err) {
        _logOnce(`stat:${path}`, err, `Unable to stat asset ${path}`);
        return false;
    }
}

function _pathToFileUri(path) {
    try {
        return Gio.File.new_for_path(path).get_uri();
    } catch (err) {
        _logOnce(`uri:${path}`, err, `Failed to build file URI for ${path}`);
        return `file://${path}`;
    }
}

function _escapeCssUri(uri) {
    return String(uri || '').replace(/\\/g, '\\\\').replace(/"/g, '\\"');
}

function _getSafeHomeDir() {
    try {
        const home = GLib.get_home_dir();
        if (home && home.startsWith('/') && GLib.file_test(home, GLib.FileTest.IS_DIR))
            return home;
    } catch (err) {
        _logOnce('home-dir', err, 'Unable to read home directory');
    }
    return null;
}

function _safeNewExternalGSettings(schemaId) {
    try {
        const source = Gio.SettingsSchemaSource.get_default();
        if (!source || !source.lookup(schemaId, true))
            return null;
        return new Gio.Settings({ schema_id: schemaId });
    } catch (err) {
        _logOnce(`schema:${schemaId}`, err, `Unable to open GSettings schema ${schemaId}`);
        return null;
    }
}

function _getSpriteSearchDirs(extensionPath) {
    const dirs = [];
    if (extensionPath)
        dirs.push(GLib.build_filenamev([extensionPath, 'assets', 'logon']));
    dirs.push(SYSTEM_LOGON_DIR);
    const home = _getSafeHomeDir();
    if (home)
        dirs.push(GLib.build_filenamev([home, '.local', 'share', 'aero7-glass', 'logon']));
    return dirs;
}

/**
 * Resolve a LogonUI sprite file from:
 *   1) ${extensionPath}/assets/logon
 *   2) /usr/share/aero7-glass/logon
 *   3) ~/.local/share/aero7-glass/logon
 * Prefers exact filename (usually .png), then checks .svg fallback of same stem.
 */
export function resolveLogonSpritePath(filename, extensionPath = null) {
    if (!filename)
        return null;
    const dirs = _getSpriteSearchDirs(extensionPath);
    for (const dir of dirs) {
        const full = GLib.build_filenamev([dir, filename]);
        if (_isNonEmptyRegularFile(full))
            return full;
    }
    return null;
}

export function resolveLogonSpriteUri(filename, extensionPath = null) {
    if (!filename)
        return null;
    const dirs = _getSpriteSearchDirs(extensionPath);
    const names = [filename];
    if (filename.endsWith('.png'))
        names.push(`${filename.slice(0, -4)}.svg`);

    for (const candidateName of names) {
        for (const dir of dirs) {
            const full = GLib.build_filenamev([dir, candidateName]);
            if (_isNonEmptyRegularFile(full))
                return _pathToFileUri(full);
        }
    }
    return null;
}

/**
 * Resolve localized brand watermark per M11 contract:
 *   - zh-* locales prefer `aero7-logon-brand-zh.png` before `aero7-logon-brand.png`
 *   - Probes /usr/share/backgrounds/aero7-glass/ and ~/.local/share/backgrounds/aero7-glass/
 * Returns `{ path, uri }` or `null` (caller draws open-source Cairo `Aero7 Glass`).
 */
export function resolveBrandWatermarkPath(lang = null) {
    const effectiveLang = lang || detectLogonLanguage();
    const home = _getSafeHomeDir();
    const userBgDir = home
        ? GLib.build_filenamev([home, '.local', 'share', 'backgrounds', 'aero7-glass'])
        : null;

    const candidates = [];
    if (_isChineseLang(effectiveLang)) {
        candidates.push(SYSTEM_BRAND_WATERMARK_ZH);
        if (userBgDir)
            candidates.push(GLib.build_filenamev([userBgDir, 'aero7-logon-brand-zh.png']));
    }
    candidates.push(SYSTEM_BRAND_WATERMARK);
    if (userBgDir)
        candidates.push(GLib.build_filenamev([userBgDir, 'aero7-logon-brand.png']));

    for (const cand of candidates) {
        if (_isNonEmptyRegularFile(cand))
            return { path: cand, uri: _pathToFileUri(cand) };
    }
    return null;
}

/**
 * Resolve crisp full-bleed Win7 aurora logon wallpaper URI.
 */
export function resolveLogonWallpaperUri() {
    const home = _getSafeHomeDir();
    const userBgDir = home
        ? GLib.build_filenamev([home, '.local', 'share', 'backgrounds', 'aero7-glass'])
        : null;

    const candidates = [];
    if (userBgDir)
        candidates.push(GLib.build_filenamev([userBgDir, 'aero7-logon.png']));
    candidates.push(SYSTEM_LOGON_WALLPAPER);
    if (userBgDir)
        candidates.push(GLib.build_filenamev([userBgDir, 'aero7-logon.svg']));
    candidates.push(`${SYSTEM_BG_DIR}/aero7-logon.svg`);

    for (const cand of candidates) {
        if (_isNonEmptyRegularFile(cand))
            return _pathToFileUri(cand);
    }
    return null;
}

function _resolveUserFaceUri(user = null, isGdm = false) {
    const candidates = [];
    let userName = null;
    try {
        userName = user?.get_user_name?.() || null;
        const iconFile = user?.get_icon_file?.();
        if (iconFile)
            candidates.push(iconFile);
    } catch (err) {
        _logOnce('user-icon', err, 'AccountsService icon lookup failed');
    }

    if (userName)
        candidates.push(`/var/lib/AccountsService/icons/${userName}`);

    if (!isGdm) {
        const home = _getSafeHomeDir();
        if (home) {
            // In user unlock-dialog, prioritize fresh ~/.face over cached icon
            candidates.unshift(
                GLib.build_filenamev([home, '.face']),
                GLib.build_filenamev([home, '.face.icon'])
            );
            candidates.push(
                GLib.build_filenamev([home, '.local', 'share', 'gnome-shell', 'extensions', 'aero7-glass@aero7-theme', 'assets', 'user-avatar.png']),
                GLib.build_filenamev([home, '.local', 'share', 'aero7-avatars', 'aero7-daisy.png']),
                GLib.build_filenamev([home, '.local', 'share', 'aero7-apps', 'common', 'assets', 'user-avatar.png'])
            );
        }
    } else if (user) {
        try {
            const userHome = user.get_home_dir?.();
            if (userHome && userHome.startsWith('/')) {
                candidates.push(GLib.build_filenamev([userHome, '.face']));
                candidates.push(GLib.build_filenamev([userHome, '.face.icon']));
            }
        } catch (err) {
            _logOnce('gdm-user-home', err, 'Unable to resolve GDM user home dir');
        }
    }

    candidates.push(
        `${SYSTEM_LOGON_DIR}/default-avatar.png`,
        '/usr/share/aero7-glass/avatars/aero7-daisy.png'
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
        return 'CH';
    if (id.includes('chewing') || id.includes('bopomofo') || id.includes('cangjie'))
        return 'CH';
    if (id.includes('mozc') || id.includes('anthy') || id.includes('kkc') || id === 'jp')
        return 'JP';
    if (id.includes('hangul') || id === 'kr')
        return 'KO';
    if (rawShort)
        return rawShort.slice(0, 2).toUpperCase();
    if (id)
        return id.split(/[+:_-]/)[0].slice(0, 2).toUpperCase();
    return 'EN';
}

function _getAllMonitors() {
    const monitors = Main.layoutManager?.monitors;
    if (Array.isArray(monitors) && monitors.length > 0)
        return monitors;
    const primary = Main.layoutManager?.primaryMonitor;
    return primary ? [primary] : [{ index: 0, x: 0, y: 0, width: 1920, height: 1080 }];
}

function _resolveLogonExplicitScale(settings) {
    if (settings) {
        try {
            const schema = settings.settings_schema;
            if (!schema || typeof schema.has_key !== 'function' || schema.has_key('ui-scale-factor')) {
                const val = settings.get_double('ui-scale-factor');
                if (Number.isFinite(val) && val >= 0.75 && val <= 2.0)
                    return _clamp(val, 0.75, 1.50);
            }
        } catch (_e) {
            // Fall through to interface/default
        }
    }
    return null;
}

function _computeLogicalDensity(logicalWidth, logicalHeight, effectiveScale = 1.0, explicitScale = null) {
    const scale = Number.isFinite(effectiveScale) && effectiveScale > 0 ? effectiveScale : 1.0;
    const h = Number.isFinite(logicalHeight) && logicalHeight > 0 ? logicalHeight : 1080;

    // Path 1: anti-double-scaling guard for Wayland fractional / HiDPI sessions
    if (scale > 1.05)
        return h < 640 ? 0.90 : 1.00;

    // Path 2: explicit Win7 DPI scale decoupled from viewport height (unlock-dialog user session)
    if (Number.isFinite(explicitScale) && explicitScale > 0) {
        const target = _clamp(explicitScale, 0.75, 1.50);
        return h < 640 ? Math.min(target, 0.90) : target;
    }

    // Pure GDM fallback (no user extension schema): discrete width-based Win7 DPI (immune to height crop)
    if (logicalWidth >= 2200)
        return h < 640 ? 0.90 : 1.25;
    return h < 640 ? 0.90 : 1.00;
}

function _getSelfContainedMonitorMetrics(monitor, settings = null) {
    const mon = monitor || Main.layoutManager?.primaryMonitor || {
        index: 0,
        x: 0,
        y: 0,
        width: 1920,
        height: 1080,
    };
    const stageWidth = Math.max(320, Math.round(Number.isFinite(mon.width) ? mon.width : 1920));
    const stageHeight = Math.max(240, Math.round(Number.isFinite(mon.height) ? mon.height : 1080));

    let themeScale = 1;
    try {
        const ctx = St.ThemeContext.get_for_stage(global.stage);
        if (ctx && Number.isFinite(ctx.scale_factor) && ctx.scale_factor >= 1)
            themeScale = ctx.scale_factor;
    } catch (err) {
        _logOnce('theme-scale', err, 'Failed to read St.ThemeContext scale_factor');
    }

    let monitorScale = themeScale;
    try {
        if (typeof global.display?.get_monitor_scale === 'function' && Number.isInteger(mon.index)) {
            const s = global.display.get_monitor_scale(mon.index);
            if (Number.isFinite(s) && s > 0)
                monitorScale = _clamp(s, 0.5, 4.0);
        } else if (Number.isFinite(mon.geometry_scale) && mon.geometry_scale > 0) {
            monitorScale = _clamp(mon.geometry_scale, 0.5, 4.0);
        }
    } catch (err) {
        _logOnce('monitor-scale', err, 'Failed to read monitor scale');
    }

    const isLogicalLayout = themeScale <= 1;
    const stageScale = isLogicalLayout ? 1 : _clamp(monitorScale, 1, themeScale);
    const logicalWidth = isLogicalLayout ? stageWidth : Math.max(320, Math.round(stageWidth / stageScale));
    const logicalHeight = isLogicalLayout ? stageHeight : Math.max(240, Math.round(stageHeight / stageScale));
    const effectiveScale = isLogicalLayout ? monitorScale : stageScale;
    const explicitScale = _resolveLogonExplicitScale(settings);
    const density = _clamp(_computeLogicalDensity(logicalWidth, logicalHeight, effectiveScale, explicitScale), 0.75, 1.50);
    const toStage = (logicalPx) => Math.max(1, Math.round(logicalPx * stageScale));

    return {
        monitor: mon,
        stageWidth,
        stageHeight,
        logicalWidth,
        logicalHeight,
        density,
        stageScale,
        toStage,
    };
}

/**
 * Pure helper computing Aero7 frosted glass inline St CSS styles for Lock Screen / GDM UI
 * from optional `glass-tint-color` and `glass-opacity` (kept 100% compatible with M9 exports).
 */
export function computeLockScreenGlassStyles(tintHex, glassOpacity) {
    const rgb = _hexToRgbNormalized(tintHex || '#246BB2');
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

    const cardTopCss = _rgbToCss(topRgb, cardTopAlpha);
    const cardBotCss = _rgbToCss(botRgb, cardBotAlpha);
    const cardBorderCss = _rgbToCss(borderRgb, cardBorderAlpha);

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
        'margin-top: 0px;',
        'spacing: 0px;',
        'padding: 0;',
    ].join(' ');

    // Classic Win32 #F0F0F0 light silver-gray menu (Contract §2.3)
    const win32MenuStyle = [
        'background-color: #F0F0F0;',
        'background-gradient-direction: none;',
        'border: 1px solid #979797;',
        'border-radius: 0px;',
        'padding: 2px;',
        'box-shadow: 2px 3px 8px rgba(0, 0, 0, 0.46);',
    ].join(' ');

    const capsuleNormalStyle = [
        'background-gradient-direction: vertical;',
        'background-gradient-start: rgba(226, 240, 255, 0.40);',
        'background-gradient-end: rgba(22, 68, 126, 0.56);',
        'border: 1px solid rgba(246, 252, 255, 0.76);',
        'border-radius: 3px;',
        'color: #FFFFFF;',
        'text-shadow: 0 1px 3px rgba(0, 10, 24, 0.90);',
        'box-shadow: 0 2px 6px rgba(0, 10, 28, 0.34);',
    ].join(' ');

    const capsuleHoverStyle = [
        'background-gradient-direction: vertical;',
        'background-gradient-start: rgba(186, 238, 255, 0.68);',
        'background-gradient-end: rgba(34, 134, 214, 0.72);',
        'border: 1px solid #96F5FF;',
        'border-radius: 3px;',
        'color: #FFFFFF;',
        'text-shadow: 0 1px 4px rgba(0, 14, 34, 0.92);',
        'box-shadow: 0 0 10px rgba(71, 220, 255, 0.85);',
    ].join(' ');

    const capsuleActiveStyle = [
        'background-gradient-direction: vertical;',
        'background-gradient-start: rgba(114, 190, 240, 0.68);',
        'background-gradient-end: rgba(14, 70, 134, 0.80);',
        'border: 1px solid rgba(210, 244, 255, 0.92);',
        'border-radius: 3px;',
        'color: #FFFFFF;',
        'text-shadow: 0 1px 3px rgba(0, 10, 24, 0.92);',
        'box-shadow: inset 0 1px 3px rgba(0, 14, 36, 0.56);',
    ].join(' ');

    return {
        tintRgb: rgb,
        opacity,
        cardTopCss,
        cardBotCss,
        cardBorderCss,
        cardStyle,
        floatingPromptStyle,
        clockStyle: cardStyle,
        popupMenuStyle: win32MenuStyle,
        win32MenuStyle,
        capsuleNormalStyle,
        capsuleHoverStyle,
        capsuleActiveStyle,
    };
}

// === CAIRO PATH HELPERS (1:1 WIN7 AUTHUI.DLL PILLOW SQUIRCLE GEOMETRY) ===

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
 * Draw authentic Windows 7 authui.dll outward-bowed pillow squircle path:
 * four gently convex Bezier edges meeting smooth rounded corners.
 */
function _pillowSquirclePath(cr, x, y, w, h, r, bulge) {
    const rad = Math.min(r, Math.min(w, h) * 0.28);
    const b = Math.max(0, bulge);
    const k = rad * 0.55228475; // cubic Bezier quarter-circle handle

    cr.newSubPath();
    // Top edge (bowed slightly upward)
    cr.moveTo(x + rad, y);
    cr.curveTo(
        x + w * 0.36, y - b,
        x + w * 0.64, y - b,
        x + w - rad, y
    );
    // Top-right corner
    cr.curveTo(
        x + w - rad + k, y,
        x + w, y + rad - k,
        x + w, y + rad
    );
    // Right edge (bowed slightly right)
    cr.curveTo(
        x + w + b, y + h * 0.36,
        x + w + b, y + h * 0.64,
        x + w, y + h - rad
    );
    // Bottom-right corner
    cr.curveTo(
        x + w, y + h - rad + k,
        x + w - rad + k, y + h,
        x + w - rad, y + h
    );
    // Bottom edge (bowed slightly downward)
    cr.curveTo(
        x + w * 0.64, y + h + b,
        x + w * 0.36, y + h + b,
        x + rad, y + h
    );
    // Bottom-left corner
    cr.curveTo(
        x + rad - k, y + h,
        x, y + h - rad + k,
        x, y + h - rad
    );
    // Left edge (bowed slightly left)
    cr.curveTo(
        x - b, y + h * 0.64,
        x - b, y + h * 0.36,
        x, y + rad
    );
    // Top-left corner
    cr.curveTo(
        x, y + rad - k,
        x + rad - k, y,
        x + rad, y
    );
    cr.closePath();
}

// === SHARED WIN7 LOGON ENGINE ===

export class Win7LogonEngine {
    constructor({ mode = 'unlock-dialog', extensionPath = null, settings = null, lang = null, translate = null } = {}) {
        this._mode = mode === 'gdm' ? 'gdm' : 'unlock-dialog';
        this._extensionPath = extensionPath || null;
        this._settings = settings || null;
        this._langOverride = lang || null;
        this._translateFn = typeof translate === 'function' ? translate : null;

        this._enabled = false;
        this._circuitTripped = false;
        this._switchingUser = false;

        this._signals = [];
        this._dialogSignals = [];
        this._authPromptSignals = [];
        this._ismSignals = [];
        this._userWallSignals = [];
        this._timers = new Set();

        this._styledActors = new Map();
        this._hiddenStockActors = new Map();
        this._modifiedBlurs = new Map();
        this._savedPeekIconStates = new Map();
        this._injectedActors = new Set();
        this._spriteCache = new Map();
        this._pngSurfaceCache = new Map();

        this._activeDialog = null;
        this._overlayParent = null;
        this._styledAuthPrompt = null;
        this._currentStyles = null;
        this._lastScaleKey = '';
        this._renderedIdentityKey = '';

        // Injected subtrees
        this._backdropActors = [];
        this._win7IdentityBox = null;
        this._win7AvatarWrap = null;
        this._win7UsernameLabel = null;
        this._win7StatusLabel = null;
        this._entryLeftSpacer = null;
        this._entryBgCanvas = null;
        this._entryCaretCanvas = null;
        this._submitButton = null;
        this._capsLockBalloon = null;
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

        // Corner & bottom chrome
        this._topLeftChrome = null;
        this._imeBtn = null;
        this._imeLabel = null;
        this._bottomChrome = null;
        this._a11yBtn = null;
        this._sessionBtn = null;
        this._powerMainBtn = null;
        this._powerArrowBtn = null;

        // GDM horizontal user tile wall & Win7 Switch/Other User state machine
        this._gdmUserWall = null;
        this._gdmTileButtons = [];
        this._gdmOtherUserMode = false;
        this._userChoseSwitch = false;
        this._autoSelectedSingleUser = false;
        this._pendingOtherUserPassword = null;

        // Active popup menu (A11y / Power / IME / Session)
        this._activePopupKind = null;
        this._popupBackdrop = null;
        this._popupMenu = null;
        this._popupStageKeyId = 0;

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
                if (res && res !== `logon.${key}`)
                    return res;
            } catch (err) {
                _logOnce(`tr:${key}`, err, `Custom translate failed for logon.${key}`);
            }
        }
        const dict = LOGON_STRINGS[lang] || LOGON_STRINGS.en;
        return dict[key] ?? LOGON_STRINGS.en[key] ?? key;
    }

    _getSpriteUri(filename) {
        if (!filename)
            return null;
        if (this._spriteCache.has(filename))
            return this._spriteCache.get(filename);
        const uri = resolveLogonSpriteUri(filename, this._extensionPath);
        this._spriteCache.set(filename, uri);
        return uri;
    }

    _loadPngSurface(filename) {
        if (!filename || !filename.endsWith('.png'))
            return null;
        if (this._pngSurfaceCache.has(filename))
            return this._pngSurfaceCache.get(filename);
        let surface = null;
        try {
            const path = resolveLogonSpritePath(filename, this._extensionPath);
            if (path && typeof Cairo?.ImageSurface?.createFromPNG === 'function')
                surface = Cairo.ImageSurface.createFromPNG(path);
        } catch (err) {
            _logOnce(`png-load:${filename}`, err, `Failed to load PNG surface ${filename}`);
            surface = null;
        }
        this._pngSurfaceCache.set(filename, surface);
        return surface;
    }

    _drawNineSliceSurface(cr, surface, dstW, dstH, { left = 5, right = 5, top = 5, bottom = 5, scaleSlices = true } = {}) {
        if (!surface || dstW < 4 || dstH < 4)
            return false;
        const sw = surface.getWidth?.() || 0;
        const sh = surface.getHeight?.() || 0;
        if (sw < 4 || sh < 4)
            return false;

        const sl = _clamp(Math.round(left), 1, Math.max(1, Math.floor((sw - 2) / 2)));
        const sr = _clamp(Math.round(right), 1, Math.max(1, sw - sl - 1));
        const st = _clamp(Math.round(top), 1, Math.max(1, Math.floor((sh - 2) / 2)));
        const sb = _clamp(Math.round(bottom), 1, Math.max(1, sh - st - 1));
        const scw = Math.max(1, sw - sl - sr);
        const sch = Math.max(1, sh - st - sb);

        // Preserve crisp 1:1 edge pixels when scaleSlices=false (e.g. 9x9 Win7 RestrictedEdit #11000-#11003),
        // or preserve vertical aspect ratio smoothly on taller button/menu plates.
        const vScale = scaleSlices ? _clamp(dstH / sh, 0.85, 1.45) : 1.0;
        const dl = Math.min(Math.round(sl * vScale), Math.floor(dstW * 0.4));
        const dr = Math.min(Math.round(sr * vScale), Math.floor(dstW * 0.4));
        const dt = Math.min(Math.round(st * vScale), Math.floor(dstH * 0.4));
        const db = Math.min(Math.round(sb * vScale), Math.floor(dstH * 0.4));
        const dcw = Math.max(0, dstW - dl - dr);
        const dch = Math.max(0, dstH - dt - db);

        const blit = (sx, sy, sW, sH, dx, dy, dW, dH) => {
            if (sW <= 0 || sH <= 0 || dW <= 0 || dH <= 0)
                return;
            cr.save();
            cr.rectangle(dx, dy, dW, dH);
            cr.clip();
            cr.translate(dx, dy);
            cr.scale(dW / sW, dH / sH);
            cr.setSourceSurface(surface, -sx, -sy);
            if (!scaleSlices) {
                try {
                    const pat = cr.getSource?.();
                    if (pat) {
                        if (Cairo.Filter?.NEAREST !== undefined)
                            pat.setFilter?.(Cairo.Filter.NEAREST);
                        if (Cairo.Extend?.PAD !== undefined)
                            pat.setExtend?.(Cairo.Extend.PAD);
                    }
                } catch {
                    // Fallback to default Cairo filter if binding omits setFilter/setExtend
                }
            }
            cr.paint();
            cr.restore();
        };

        // Top row
        blit(0, 0, sl, st, 0, 0, dl, dt);
        blit(sl, 0, scw, st, dl, 0, dcw, dt);
        blit(sl + scw, 0, sr, st, dl + dcw, 0, dr, dt);
        // Middle row
        blit(0, st, sl, sch, 0, dt, dl, dch);
        blit(sl, st, scw, sch, dl, dt, dcw, dch);
        blit(sl + scw, st, sr, sch, dl + dcw, dt, dr, dch);
        // Bottom row
        blit(0, st + sch, sl, sb, 0, dt + dch, dl, db);
        blit(sl, st + sch, scw, sb, dl, dt + dch, dcw, db);
        blit(sl + scw, st + sch, sr, sb, dl + dcw, dt + dch, dr, db);
        return true;
    }

    _drawCenteredSurface(cr, surface, dstW, dstH, targetW, targetH, shiftX = 0, shiftY = 0) {
        if (!surface)
            return false;
        const sw = surface.getWidth?.() || 0;
        const sh = surface.getHeight?.() || 0;
        if (sw <= 0 || sh <= 0)
            return false;
        const tw = targetW || sw;
        const th = targetH || sh;
        const dx = Math.round((dstW - tw) * 0.5 + shiftX);
        const dy = Math.round((dstH - th) * 0.5 + shiftY);
        cr.save();
        cr.translate(dx, dy);
        cr.scale(tw / sw, th / sh);
        cr.setSourceSurface(surface, 0, 0);
        cr.paint();
        cr.restore();
        return true;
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

    // === SIGNAL, TIMER & CIRCUIT-BREAKER INFRASTRUCTURE ===

    _sub(list, obj, signal, handler) {
        if (!obj || typeof obj.connect !== 'function')
            return 0;
        try {
            const id = obj.connect(signal, (...args) => {
                if (!this._enabled || this._circuitTripped)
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
            if (!this._enabled || this._circuitTripped)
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
            if (!this._enabled || this._circuitTripped)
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

    _stopSpinnerAnimation() {
        if (this._spinnerTimerId) {
            this._timers.delete(this._spinnerTimerId);
            try {
                GLib.Source.remove(this._spinnerTimerId);
            } catch (err) {
                _logOnce('spinner-rm', err, 'Failed to remove spinner timer');
            }
            this._spinnerTimerId = 0;
        }
    }

    _startSpinnerAnimation() {
        this._stopSpinnerAnimation();
        if (!this._enabled || this._circuitTripped)
            return;
        const id = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 33, () => {
            if (!this._enabled || this._circuitTripped ||
                !this._spinnerCanvas || this._spinnerCanvas.is_finalized?.() ||
                !this._spinnerRow?.visible) {
                this._timers.delete(id);
                if (this._spinnerTimerId === id)
                    this._spinnerTimerId = 0;
                return GLib.SOURCE_REMOVE;
            }
            this._spinnerPhase = (this._spinnerPhase + 0.16) % (Math.PI * 2);
            this._spinnerCanvas.queue_repaint();
            return GLib.SOURCE_CONTINUE;
        });
        this._spinnerTimerId = id;
        this._timers.add(id);
    }

    _applyEntryCaretStyle(entry) {
        try {
            const ct = entry?.clutter_text;
            if (!ct || entry.is_finalized?.())
                return;
            if (typeof ct.set_cursor_size === 'function')
                ct.set_cursor_size(1);
            else if ('cursor_size' in ct)
                ct.cursor_size = 1;
            // Keep Clutter.Text cursor tracking active (with transparent native caret) so
            // get_cursor_rect() & horizontal scrolling stay live for our 1px x 21px Win7 caret overlay.
            ct.set_cursor_visible?.(true);
        } catch (err) {
            _logOnce('caret-size', err, 'Unable to configure Win7 caret tracking');
        }
    }

    _queueCaretRepaint(entry) {
        const rec = entry ? this._caretCanvasByEntry?.get(entry) : null;
        if (rec?.canvas && !rec.canvas.is_finalized?.()) {
            try {
                rec.canvas.queue_repaint();
            } catch {
                // ignore
            }
        }
    }

    _paintWin7CaretOverlay(area, resolveEntry) {
        const [w, h] = area.get_surface_size();
        if (w < 12 || h < 12)
            return;
        const cr = area.get_context();
        cr.setOperator(Cairo.Operator.CLEAR);
        cr.paint();
        cr.setOperator(Cairo.Operator.OVER);

        const entry = typeof resolveEntry === 'function' ? resolveEntry() : null;
        if (!entry || entry.is_finalized?.() || !entry.clutter_text ||
            !entry.visible || !entry.mapped ||
            this._authUiState !== 'input' ||
            this._caretBlinkEntry !== entry ||
            !this._caretBlinkVisible) {
            cr.$dispose();
            return;
        }

        const ct = entry.clutter_text;
        const focused = Boolean(entry.has_key_focus?.() || ct.has_key_focus?.());
        if (!focused) {
            cr.$dispose();
            return;
        }

        // Hide caret while a non-empty text selection is highlighted (matches Win32 Edit control)
        try {
            const pos = ct.get_cursor_position?.();
            const bound = ct.get_selection_bound?.();
            if (Number.isInteger(pos) && Number.isInteger(bound) && pos !== bound) {
                cr.$dispose();
                return;
            }
        } catch {
            // ignore
        }

        // Resolve live horizontal cursor X directly from Mutter Clutter.Text (includes scroll offset)
        let relX = 0;
        try {
            const rect = typeof ct.get_cursor_rect === 'function' ? ct.get_cursor_rect() : null;
            if (rect && rect.origin && Number.isFinite(rect.origin.x)) {
                relX = rect.origin.x;
            } else if (typeof ct.position_to_coords === 'function') {
                const res = ct.position_to_coords(ct.get_cursor_position?.() ?? -1);
                if (Array.isArray(res) && res[0] && Number.isFinite(res[1]))
                    relX = res[1];
            }
        } catch (err) {
            _logOnce('caret-rect', err, 'Failed to query Clutter.Text cursor rect');
        }

        let originX = 5; // 2px border + 3px Win7 left white inset
        try {
            const eBox = entry.get_allocation_box?.();
            const cBox = ct.get_allocation_box?.();
            if (eBox && cBox && Number.isFinite(eBox.x1) && Number.isFinite(cBox.x1))
                originX = eBox.x1 + cBox.x1;
        } catch {
            // fallback
        }

        const caretX = _clamp(Math.round(originX + relX), 5, Math.max(5, w - 5));
        // Authentic Win7 Lock Screen caret height: 3px top pad / 4px bottom pad inside white interior
        // (at h=32px / 28px white interior -> y=5..25, exact 1px x 21px matching Win7 20px in 27px interior!)
        const vRatio = h / 32.0;
        const padTop = Math.max(3, Math.round(5 * vRatio));
        const padBot = Math.max(4, Math.round(6 * vRatio));
        const caretH = Math.max(14, h - padTop - padBot);

        cr.setSourceRGBA(0.0, 0.0, 0.0, 1.0);
        cr.rectangle(caretX, padTop, 1, caretH);
        cr.fill();
        cr.$dispose();
    }

    _stopCaretBlink(restoreVisible = false) {
        if (this._caretBlinkTimerId) {
            this._timers.delete(this._caretBlinkTimerId);
            try {
                GLib.Source.remove(this._caretBlinkTimerId);
            } catch (err) {
                _logOnce('caret-blink-rm', err, 'Failed to remove caret blink timer');
            }
            this._caretBlinkTimerId = 0;
        }
        const prevEntry = this._caretBlinkEntry;
        this._caretBlinkEntry = null;
        this._caretBlinkVisible = false;
        this._queueCaretRepaint(prevEntry);
        if (restoreVisible && prevEntry && !prevEntry.is_finalized?.()) {
            try {
                prevEntry.clutter_text?.set_cursor_visible?.(true);
            } catch {
                // ignore during teardown
            }
        }
    }

    _startCaretBlink(entry) {
        this._stopCaretBlink(false);
        if (!entry || entry.is_finalized?.() || !entry.clutter_text || this._destroyed)
            return;
        if (!entry.visible)
            return;

        this._applyEntryCaretStyle(entry);
        this._caretBlinkEntry = entry;
        this._caretBlinkVisible = true;
        this._queueCaretRepaint(entry);
        // Also queue 1-frame idle repaint so newly typed glyph layout settles into get_cursor_rect()
        this._scheduleIdle(() => {
            if (!this._destroyed && this._caretBlinkEntry === entry)
                this._queueCaretRepaint(entry);
        });

        // Authentic Windows 7 SPI_GETCARETBLINKTIME = 530ms half-period
        const id = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 530, () => {
            if (this._destroyed || this._caretBlinkEntry !== entry ||
                !entry || entry.is_finalized?.() || !entry.clutter_text ||
                !entry.visible || !entry.mapped) {
                this._timers.delete(id);
                if (this._caretBlinkTimerId === id)
                    this._caretBlinkTimerId = 0;
                if (this._caretBlinkEntry === entry)
                    this._caretBlinkEntry = null;
                this._caretBlinkVisible = false;
                this._queueCaretRepaint(entry);
                return GLib.SOURCE_REMOVE;
            }
            const focused = Boolean(entry.has_key_focus?.() || entry.clutter_text.has_key_focus?.());
            if (!focused) {
                this._timers.delete(id);
                if (this._caretBlinkTimerId === id)
                    this._caretBlinkTimerId = 0;
                if (this._caretBlinkEntry === entry)
                    this._caretBlinkEntry = null;
                this._caretBlinkVisible = false;
                this._queueCaretRepaint(entry);
                return GLib.SOURCE_REMOVE;
            }
            this._caretBlinkVisible = !this._caretBlinkVisible;
            this._applyEntryCaretStyle(entry);
            this._queueCaretRepaint(entry);
            return GLib.SOURCE_CONTINUE;
        });
        this._caretBlinkTimerId = id;
        this._timers.add(id);
    }

    _attachCaretBlink(entry) {
        if (!entry || entry.is_finalized?.() || !entry.clutter_text)
            return;
        this._applyEntryCaretStyle(entry);

        const isFocused = () => Boolean(
            !entry.is_finalized?.() &&
            (entry.has_key_focus?.() || entry.clutter_text?.has_key_focus?.())
        );

        if (!this._caretWiredEntries.has(entry)) {
            this._caretWiredEntries.add(entry);

            const resetSolidBlink = () => {
                if (isFocused())
                    this._startCaretBlink(entry);
            };

            this._sub(this._authPromptSignals, entry, 'style-changed', () => {
                this._applyEntryCaretStyle(entry);
                this._queueCaretRepaint(entry);
            });
            this._sub(this._authPromptSignals, entry, 'notify::mapped', () => {
                if (entry.mapped && isFocused())
                    this._startCaretBlink(entry);
                else if (!entry.mapped && this._caretBlinkEntry === entry)
                    this._stopCaretBlink(false);
            });
            this._sub(this._authPromptSignals, entry.clutter_text, 'key-focus-in', () => {
                this._startCaretBlink(entry);
            });
            this._sub(this._authPromptSignals, entry.clutter_text, 'key-focus-out', () => {
                if (this._caretBlinkEntry === entry)
                    this._stopCaretBlink(false);
                else
                    this._queueCaretRepaint(entry);
            });
            this._sub(this._authPromptSignals, entry.clutter_text, 'text-changed', resetSolidBlink);
            this._sub(this._authPromptSignals, entry.clutter_text, 'cursor-changed', resetSolidBlink);
            this._sub(this._authPromptSignals, entry.clutter_text, 'notify::selection-bound', () => {
                this._queueCaretRepaint(entry);
            });
            this._sub(this._authPromptSignals, entry.clutter_text, 'notify::allocation', () => {
                if (this._caretBlinkEntry === entry)
                    this._queueCaretRepaint(entry);
            });
        }

        if (isFocused()) {
            this._startCaretBlink(entry);
        } else {
            // Check 1 frame later in case AuthPrompt called grab_key_focus() before mapping
            this._scheduleIdle(() => {
                if (!this._destroyed && !entry.is_finalized?.()) {
                    this._applyEntryCaretStyle(entry);
                    if (isFocused())
                        this._startCaretBlink(entry);
                }
            });
        }
    }

    _clearTimers() {
        this._stopSpinnerAnimation();
        this._stopCaretBlink(true);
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
            }

            this._applyIfActive(false);

            // In GDM startup, ScreenShield._dialog can attach one tick after extension enable()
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
            this._renderedIdentityKey = '';
            this._applyIfActive(true);
        } catch (err) {
            this._tripCircuitBreaker(err, 'updateSettings');
        }
    }

    // === LAYOUT METRICS (M11 CONTRACT §2.1 & §2.3) ===

    _getLayoutMetrics() {
        const monInfo = _getSelfContainedMonitorMetrics(Main.layoutManager?.primaryMonitor, this._settings);
        const density = monInfo.density;
        const px = (base100) => monInfo.toStage(Math.round(base100 * density));

        // 2K@125% (density=1.25) -> 238x238 canvas (visible glass 185x185 at [27,28], cutout 157x157 at [41,41])
        // 1080p@100% (density=1.00) -> 190x190 canvas (visible glass 148x148, cutout 126x126)
        const avatarCanvas = _clamp(px(190.4), 160, 286);
        const avatarScale = avatarCanvas / 238.0;
        const avatarVisSize = Math.round(185 * avatarScale);
        const avatarFrameOffX = Math.round(27 * avatarScale);
        const avatarFrameOffY = Math.round(28 * avatarScale);
        const avatarCutoutX = Math.round(41 * avatarScale);
        const avatarCutoutY = Math.round(41 * avatarScale);
        const avatarCutoutSize = Math.round(157 * avatarScale);
        const avatarBottomShadowMargin = Math.round(25 * avatarScale); // 238 - 213

        // GDM tile: 2K@125% -> 100x100 canvas (visible glass 70x70 at [15,14], cutout 58x58 at [21,20])
        const tileCanvas = _clamp(px(80), 68, 120);
        const tileScale = tileCanvas / 100.0;
        const tileVisSize = Math.round(70 * tileScale);
        const tileFrameOffX = Math.round(15 * tileScale);
        const tileFrameOffY = Math.round(14 * tileScale);
        const tileCutoutX = Math.round(21 * tileScale);
        const tileCutoutY = Math.round(20 * tileScale);
        const tileCutoutSize = Math.round(58 * tileScale);

        const monH = monInfo.monitor.height || 1080;
        // GNOME 49 UnlockDialogLayout & LoginDialog both place prompt top at floor(monH / 2 - 275)
        const stockPromptTopY = Math.floor(monH * 0.5 - 275);
        const desiredAvatarCenterY = Math.round(monH * 0.43);
        const maxTopOffset = Math.max(0, monH - Math.round(430 * (density / 1.25)) - stockPromptTopY);
        const avatarTopOffset = _clamp(
            Math.round(desiredAvatarCenterY - avatarVisSize * 0.5 - stockPromptTopY),
            0,
            Math.max(0, maxTopOffset)
        );

        return {
            density,
            monitor: monInfo.monitor,
            isHiDpi125: density >= 1.12,
            avatarCanvas,
            avatarVisSize,
            avatarFrameOffX,
            avatarFrameOffY,
            avatarCutoutX,
            avatarCutoutY,
            avatarCutoutSize,
            avatarBottomShadowMargin,
            avatarTopOffset,
            tileCanvas,
            tileVisSize,
            tileFrameOffX,
            tileFrameOffY,
            tileCutoutX,
            tileCutoutY,
            tileCutoutSize,
            tileSpacing: _clamp(px(32), 24, 48),         // 2K@125% -> 40px horizontal breathing room between tiles
            tileLabelFont: _clamp(px(12.8), 12, 20),     // 2K@125% -> 16px
            usernameFont: _clamp(px(20), 19, 30),        // 2K@125% -> 25px (UIFILE #12400 LargeText)
            statusFont: _clamp(px(11.2), 11, 16),        // 2K@125% -> 14px (UIFILE #12400 SmallText)
            // Calibrated 1:1 to real Windows 7 Ultimate SP1 Lock Screen (125% DPI, 2560x1440):
            // Edit outer 281x32px (277x28px pure white interior + 2px crisp border), Switch User 145x36px, gap 74px.
            entryWidth: _clamp(px(225), 210, 340),       // 2K@125% -> 281px (Lock Screen 225rp @ 125%)
            entryHeight: _clamp(px(25.6), 26, 40),       // 2K@125% -> 32px  (28px pure white interior @ 1:1 9-slice)
            entryFont: _clamp(px(11.6), 11, 18),         // 2K@125% -> 14.5px (~14px crisp Win7 YaHei placeholder & bullets)
            submitGap: _clamp(px(4.8), 4, 8),            // 2K@125% -> 6px   (Measured Lock Screen gap to orb)
            submitW: _clamp(px(30.4), 28, 46),           // 2K@125% -> 38px  (UIFILE #12400 Submit 30rp circular orb)
            submitH: _clamp(px(30.4), 28, 46),           // 2K@125% -> 38px  (UIFILE #12400 Submit 30rp circular orb)
            switchMinW: _clamp(px(116), 112, 174),       // 2K@125% -> 145px (Measured Win7 125% Lock Screen 144px)
            switchHeight: _clamp(px(28.8), 28, 44),      // 2K@125% -> 36px  (Measured Win7 125% Lock Screen 36px)
            switchFont: _clamp(px(12), 12, 18),          // 2K@125% -> 15px  (Measured Win7 125% Lock Screen button text)
            switchGapTop: Math.round(74 * (density / 1.25)),     // 2K@125% -> 74px (Measured Lock Screen gap 76px)
            switchGapCapsTop: Math.round(18 * (density / 1.25)), // 2K@125% -> 18px below Caps Lock balloon
            spinnerSize: _clamp(px(20), 20, 32),         // 2K@125% -> 25px  (UIFILE #12400 WaitAnimation 20rp)
            spinnerFont: _clamp(px(17), 16, 26),         // 2K@125% -> 21px
            a11yW: _clamp(px(38.4), 34, 54),             // 2K@125% -> 48px  (UIFILE #12400 width 38rp)
            a11yH: _clamp(px(28), 26, 42),               // 2K@125% -> 35px  (UIFILE #12400 height 28rp)
            powerMainW: _clamp(px(38.4), 36, 56),        // 2K@125% -> 48px  (UIFILE #12400 width 38rp)
            powerArrowW: _clamp(px(20), 19, 30),         // 2K@125% -> 25px  (UIFILE #12400 width 20rp)
            powerH: _clamp(px(28), 26, 42),              // 2K@125% -> 35px  (UIFILE #12400 height 28rp)
            imeTop: _clamp(px(16), 14, 28),              // 2K@125% -> 20px
            imeLeft: _clamp(px(19.2), 16, 32),           // 2K@125% -> 24px
            imeSize: _clamp(px(24), 22, 34),             // 2K@125% -> 30px
            brandW: _clamp(px(350.4), 280, 525),         // 2K@125% -> 438px
            brandH: _clamp(px(50.4), 40, 75),            // 2K@125% -> 63px
            edgePadX: _clamp(px(34), 24, 52),            // 2K@125% -> 43px  (UIFILE #12400 OptionsButton padding=34rp)
            edgePadBottom: _clamp(px(30), 22, 46),       // 2K@125% -> 38px
            brandPadBottom: _clamp(px(20), 16, 32),      // 2K@125% -> 25px
            fontBase: _clamp(px(11.2), 11, 16),          // 2K@125% -> 14px
            key: `${this._mode}:${monInfo.monitor.width}x${monInfo.monitor.height}:${density.toFixed(2)}:${this._resolveLang()}`,
        };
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

    _hideTopPanel() {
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
        } catch (err) {
            _logOnce('hide-panel', err, 'Unable to hide top panel');
        }
    }

    _restoreTopPanel() {
        const saved = this._savedPanelState;
        this._savedPanelState = null;
        if (!saved || !saved.panel || saved.panel.is_finalized?.())
            return;
        this._restoreActor(saved.panel);
        try {
            saved.panel.visible = saved.origVisible;
        } catch (err) {
            _logOnce('restore-panel', err, 'Unable to restore top panel');
        }
    }

    // === MULTI-MONITOR CRISP AURORA BACKGROUND (ZERO BLUR / ZERO DIM) ===

    _resolveOverlayParent(dialog) {
        if (this._mode === 'gdm') {
            // LoginDialog uses a custom vfunc_allocate that ignores extra children!
            // Mount backdrops/chrome on its parent (#lockDialogGroup) so Clutter allocates them.
            return dialog?.get_parent?.() || Main.screenShield?._lockDialogGroup || Main.layoutManager?.screenShieldGroup || dialog;
        }
        return dialog;
    }

    _applyCrispAuroraBackground(dialog, forceRebuild) {
        // 1. Neutralize GNOME UnlockDialog heavy dark Gaussian blur on stock background actors
        const bgGroup = dialog._backgroundGroup;
        if (bgGroup && !bgGroup.is_finalized?.() && typeof bgGroup.get_children === 'function') {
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
                } catch (err) {
                    _logOnce('inspect-blur', err, 'Failed to inspect background blur effects');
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
                    } catch (err) {
                        _logOnce('zero-blur', err, 'Failed to neutralize background blur');
                    }
                }
            }
        }

        // 2. Rebuild crisp per-monitor full-bleed Win7 aurora wallpaper backdrops
        if (forceRebuild && this._backdropActors.length > 0) {
            for (const actor of this._backdropActors) {
                this._injectedActors.delete(actor);
                try {
                    if (!actor.is_finalized?.())
                        actor.destroy();
                } catch (err) {
                    _logOnce('destroy-backdrop', err, 'Failed to destroy previous backdrop');
                }
            }
            this._backdropActors.length = 0;
        }

        if (this._backdropActors.length > 0)
            return;

        const wallUri = resolveLogonWallpaperUri();
        const escaped = wallUri ? _escapeCssUri(wallUri) : null;
        const bgStyle = escaped
            ? [
                'background-color: #0B3A6E;',
                `background-image: url("${escaped}");`,
                'background-size: cover;',
                'background-repeat: no-repeat;',
            ].join(' ')
            : [
                'background-gradient-direction: vertical;',
                'background-gradient-start: #0B4D8C;',
                'background-gradient-end: #08294F;',
            ].join(' ');

        const mountTarget = bgGroup && !bgGroup.is_finalized?.()
            ? bgGroup
            : this._resolveOverlayParent(dialog);
        if (!mountTarget || mountTarget.is_finalized?.())
            return;

        const insertBelowDialog = mountTarget !== bgGroup && dialog.get_parent?.() === mountTarget;
        for (const mon of _getAllMonitors()) {
            if (!mon)
                continue;
            const bgActor = new St.Widget({
                style_class: 'aero7-lock-aurora-backdrop',
                x: mon.x,
                y: mon.y,
                width: Math.max(1, mon.width),
                height: Math.max(1, mon.height),
                reactive: false,
                style: bgStyle,
            });
            if (insertBelowDialog)
                mountTarget.insert_child_below(bgActor, dialog);
            else
                mountTarget.add_child(bgActor);
            this._trackInjected(bgActor);
            this._backdropActors.push(bgActor);
        }
    }

    // === 1:1 OPEN-SOURCE CAIRO FALLBACK PAINTERS ===

    /**
     * 1:1 Cairo fallback for Win7 authui.dll pillow-squircle crystal avatar frame
     * (#12238 238x238 large frame OR #12233/#12235/#12237 100x100 user tile frame).
     */
    _paintPillowAvatarFrame(area, { variant = 'large', state = 'normal' } = {}) {
        const [w, h] = area.get_surface_size();
        if (w < 24 || h < 24)
            return;
        const cr = area.get_context();
        cr.setOperator(Cairo.Operator.CLEAR);
        cr.paint();
        cr.setOperator(Cairo.Operator.OVER);

        const isTile = variant === 'tile';
        // Match frozen authui.dll canvas proportions exactly:
        // Large 238x238: outer [27..212] (186x186), cutout [41..197] (157x157)
        // Tile  100x100: outer [14..86]  (73x73),   cutout [21..78]  (58x58)
        const ox = w * (isTile ? 0.14 : 27 / 238);
        const oy = h * (isTile ? 0.13 : 28 / 238);
        const ow = w * (isTile ? 0.73 : 186 / 238);
        const oh = h * (isTile ? 0.73 : 186 / 238);

        const cx = w * (isTile ? 0.21 : 41 / 238);
        const cy = h * (isTile ? 0.20 : 41 / 238);
        const cw = w * (isTile ? 0.58 : 157 / 238);
        const ch = h * (isTile ? 0.58 : 157 / 238);

        const outerR = Math.max(8, ow * 0.115);
        const innerR = Math.max(3, cw * 0.032);
        const bulge = ow * 0.018;

        // 1. Wide soft outer drop shadow (or cyan hover aura / silver active ring for GDM tiles)
        if (isTile && state === 'hover') {
            for (let i = 5; i >= 1; i--) {
                const pad = i * (w * 0.017);
                _pillowSquirclePath(cr, ox - pad, oy - pad, ow + pad * 2, oh + pad * 2, outerR + pad * 0.55, bulge);
                cr.setSourceRGBA(0.28, 0.86, 1.0, (6 - i) * 0.09);
                cr.fill();
            }
        } else {
            const shadowSteps = isTile ? 4 : 6;
            for (let i = shadowSteps; i >= 1; i--) {
                const pad = i * (w * 0.013);
                const dy = i * (w * 0.008);
                _pillowSquirclePath(cr, ox - pad, oy - pad * 0.6 + dy, ow + pad * 2, oh + pad * 2, outerR + pad * 0.5, bulge);
                cr.setSourceRGBA(0.0, 0.04, 0.12, 0.075);
                cr.fill();
            }
        }

        // 2. Subtle curved top specular reflection over upper third of portrait window
        cr.save();
        _roundedRectPath(cr, cx, cy, cw, ch, innerR, innerR, innerR, innerR);
        cr.clip();
        cr.newSubPath();
        cr.moveTo(cx, cy);
        cr.lineTo(cx + cw, cy);
        cr.lineTo(cx + cw, cy + ch * 0.30);
        cr.curveTo(
            cx + cw * 0.66, cy + ch * 0.42,
            cx + cw * 0.30, cy + ch * 0.22,
            cx, cy + ch * 0.38
        );
        cr.closePath();
        const portraitSheen = new Cairo.LinearGradient(cx, cy, cx, cy + ch * 0.44);
        portraitSheen.addColorStopRGBA(0.0, 1.0, 1.0, 1.0, 0.28);
        portraitSheen.addColorStopRGBA(0.68, 0.88, 0.96, 1.0, 0.08);
        portraitSheen.addColorStopRGBA(1.0, 1.0, 1.0, 1.0, 0.0);
        cr.setSource(portraitSheen);
        cr.fill();

        // Recessed inner groove framing portrait
        _roundedRectPath(cr, cx + 0.5, cy + 0.5, cw - 1, ch - 1, innerR, innerR, innerR, innerR);
        cr.setSourceRGBA(0.04, 0.14, 0.28, 0.72);
        cr.setLineWidth(1.2);
        cr.stroke();
        cr.restore();

        // 3. Pillow-squircle crystal glass bezel (EVEN_ODD cutout, sharp y≈49% horizon split)
        cr.save();
        cr.setFillRule(Cairo.FillRule.EVEN_ODD);
        _pillowSquirclePath(cr, ox, oy, ow, oh, outerR, bulge);
        _roundedRectPath(cr, cx, cy, cw, ch, innerR, innerR, innerR, innerR);

        const bezelGrad = new Cairo.LinearGradient(0, oy, 0, oy + oh);
        if (isTile && state === 'hover') {
            bezelGrad.addColorStopRGBA(0.0, 1.0, 1.0, 1.0, 0.96);
            bezelGrad.addColorStopRGBA(0.47, 0.86, 0.97, 1.0, 0.82);
            bezelGrad.addColorStopRGBA(0.50, 0.46, 0.82, 0.98, 0.78);
            bezelGrad.addColorStopRGBA(0.88, 0.42, 0.86, 1.0, 0.88);
            bezelGrad.addColorStopRGBA(1.0, 0.56, 0.94, 1.0, 0.96);
        } else if (isTile && state === 'active') {
            bezelGrad.addColorStopRGBA(0.0, 1.0, 1.0, 1.0, 0.96);
            bezelGrad.addColorStopRGBA(0.48, 0.88, 0.94, 0.99, 0.84);
            bezelGrad.addColorStopRGBA(0.50, 0.62, 0.78, 0.92, 0.76);
            bezelGrad.addColorStopRGBA(1.0, 0.76, 0.92, 1.0, 0.92);
        } else {
            bezelGrad.addColorStopRGBA(0.0, 1.0, 1.0, 1.0, 0.92);
            bezelGrad.addColorStopRGBA(0.47, 0.90, 0.96, 1.0, 0.74);
            bezelGrad.addColorStopRGBA(0.495, 0.54, 0.72, 0.86, 0.64);
            bezelGrad.addColorStopRGBA(0.84, 0.62, 0.84, 0.96, 0.76);
            bezelGrad.addColorStopRGBA(1.0, 0.68, 0.92, 1.0, 0.88);
        }
        cr.setSource(bezelGrad);
        cr.fill();
        cr.restore();

        // 4. Signature Win7 #47DCFF aqua-cyan caustic edge along bottom & lower corners
        cr.save();
        _pillowSquirclePath(cr, ox + 1.5, oy + 1.5, ow - 3, oh - 3, Math.max(4, outerR - 1), bulge);
        const cyanCaustic = new Cairo.LinearGradient(0, oy + oh * 0.52, 0, oy + oh);
        cyanCaustic.addColorStopRGBA(0.0, 0.278, 0.863, 1.0, 0.0);
        cyanCaustic.addColorStopRGBA(0.72, 0.278, 0.863, 1.0, 0.48);
        cyanCaustic.addColorStopRGBA(1.0, 0.278, 0.863, 1.0, 0.90);
        cr.setSource(cyanCaustic);
        cr.setLineWidth(isTile ? 1.8 : 2.6);
        cr.stroke();
        cr.restore();

        // 5. Outer 1px dark rim + crisp bright silver-white inner bevel (double ring on active tile)
        _pillowSquirclePath(cr, ox, oy, ow, oh, outerR, bulge);
        cr.setSourceRGBA(
            isTile && state === 'hover' ? 0.42 : 0.04,
            isTile && state === 'hover' ? 0.92 : 0.14,
            isTile && state === 'hover' ? 1.0 : 0.28,
            0.84
        );
        cr.setLineWidth(1.0);
        cr.stroke();

        _pillowSquirclePath(cr, ox + 1.4, oy + 1.4, ow - 2.8, oh - 2.8, Math.max(4, outerR - 1.2), bulge);
        cr.setSourceRGBA(1.0, 1.0, 1.0, 0.94);
        cr.setLineWidth(isTile ? 1.3 : 1.8);
        cr.stroke();

        if (isTile && state === 'active') {
            _pillowSquirclePath(cr, ox - 2.0, oy - 2.0, ow + 4.0, oh + 4.0, outerR + 1.5, bulge);
            cr.setSourceRGBA(1.0, 1.0, 1.0, 0.85);
            cr.setLineWidth(1.4);
            cr.stroke();
        }

        // Inner portrait rim highlight
        _roundedRectPath(cr, cx - 0.5, cy - 0.5, cw + 1, ch + 1, innerR + 0.5, innerR + 0.5, innerR + 0.5, innerR + 0.5);
        cr.setSourceRGBA(0.16, 0.34, 0.52, 0.56);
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
        bg.addColorStopRGBA(0.0, 0.62, 0.84, 0.98, 1.0);
        bg.addColorStopRGBA(0.55, 0.22, 0.56, 0.86, 1.0);
        bg.addColorStopRGBA(1.0, 0.11, 0.35, 0.65, 1.0);
        cr.setSource(bg);
        cr.rectangle(0, 0, w, h);
        cr.fill();

        const cx = w * 0.5;
        cr.setSourceRGBA(0.95, 0.98, 1.0, 0.94);
        cr.arc(cx, h * 0.37, Math.min(w, h) * 0.18, 0, Math.PI * 2);
        cr.fill();

        cr.save();
        cr.translate(cx, h * 0.92);
        cr.scale(1.0, 0.68);
        cr.arc(0, 0, Math.min(w, h) * 0.36, Math.PI, Math.PI * 2);
        cr.closePath();
        cr.fill();
        cr.restore();

        cr.$dispose();
    }

    /**
     * 1:1 Cairo / BYOA 9-slice renderer for Win7 authui.dll UIFILE #12400 <RestrictedEdit>
     * (#11003 normal, #11002 hover, #11001 key-focus, #11000 disabled — borderthickness=4).
     */
    _paintWin7EditBox(area, state) {
        const [w, h] = area.get_surface_size();
        if (w < 12 || h < 12)
            return;
        const cr = area.get_context();
        cr.setOperator(Cairo.Operator.CLEAR);
        cr.paint();
        cr.setOperator(Cairo.Operator.OVER);

        // Win7 Lock Screen (win7_now.png) renders active typing edit with crisp #11003 (#666666 1px + white@50% halo),
        // lighting up to #11002 on hover and #11001 on hover+focus, drawn 1:1 unscaled (scaleSlices: false) so interior stays 28px pure #FFFFFF.
        const spName = state.disabled
            ? 'edit-disabled.png'
            : (state.hover
                ? (state.focus ? 'edit-focus.png' : 'edit-hover.png')
                : 'edit-normal.png');
        const surf = this._loadPngSurface(spName) || this._loadPngSurface('edit-normal.png');
        if (surf) {
            this._drawNineSliceSurface(cr, surf, w, h, {
                left: 4,
                right: 4,
                top: 4,
                bottom: 4,
                scaleSlices: false,
            });
            cr.$dispose();
            return;
        }

        // 1:1 Pixel-exact Open-Source Cairo fallback matching #11000-#11003 RGBA edges (zero blur, pure #FFFFFF interior)
        // Layer 1: Outer 1px translucent glass halo ring (rgba(179,229,245,0.70) hover, rgba(255,255,255,0.50) otherwise)
        _roundedRectPath(cr, 0.5, 0.5, w - 1, h - 1, 2.5, 2.5, 2.5, 2.5);
        if (state.hover && !state.focus && !state.disabled)
            cr.setSourceRGBA(179 / 255, 229 / 255, 245 / 255, 0.70);
        else
            cr.setSourceRGBA(1.0, 1.0, 1.0, 0.50);
        cr.setLineWidth(1.0);
        cr.stroke();

        // Layer 2: Pure #FFFFFF interior fill (or 50% frosted white when disabled)
        _roundedRectPath(cr, 1.5, 1.5, w - 3, h - 3, 1.5, 1.5, 1.5, 1.5);
        cr.setSourceRGBA(1.0, 1.0, 1.0, state.disabled ? 0.50 : 1.0);
        cr.fillPreserve();

        // Layer 3: Crisp 1px structural border (#666666 normal/typing, #3C7FB1 hover, #2C628B hover+focus)
        if (state.hover && state.focus && !state.disabled)
            cr.setSourceRGBA(44 / 255, 98 / 255, 139 / 255, 1.0);
        else if (state.hover && !state.disabled)
            cr.setSourceRGBA(60 / 255, 127 / 255, 177 / 255, 1.0);
        else
            cr.setSourceRGBA(102 / 255, 102 / 255, 102 / 255, 1.0);
        cr.setLineWidth(1.0);
        cr.stroke();
        cr.$dispose();
    }

    /**
     * Renders Win7 yellow warning triangle (`imageres.dll` #84 via BYOA or crisp 1:1 OSS Cairo).
     */
    _paintWarningGlyph(area) {
        const [w, h] = area.get_surface_size();
        if (w < 10 || h < 10)
            return;
        const cr = area.get_context();
        cr.setOperator(Cairo.Operator.CLEAR);
        cr.paint();
        cr.setOperator(Cairo.Operator.OVER);

        const surf = this._loadPngSurface('glyph-warning.png');
        if (surf) {
            this._drawCenteredSurface(cr, surf, w, h, w, h, 0, 0);
            cr.$dispose();
            return;
        }

        const cx = w * 0.5;
        const topY = h * 0.09;
        const botY = h * 0.90;
        const leftX = w * 0.09;
        const rightX = w * 0.91;

        cr.newSubPath();
        cr.moveTo(cx, topY);
        cr.lineTo(rightX, botY);
        cr.lineTo(leftX, botY);
        cr.closePath();

        const grad = new Cairo.LinearGradient(0, topY, 0, botY);
        grad.addColorStopRGBA(0.0, 1.0, 0.95, 0.54, 1.0);
        grad.addColorStopRGBA(0.5, 1.0, 0.83, 0.15, 1.0);
        grad.addColorStopRGBA(1.0, 0.90, 0.60, 0.0, 1.0);
        cr.setSource(grad);
        cr.fillPreserve();

        cr.setSourceRGBA(0.58, 0.38, 0.0, 0.95);
        cr.setLineWidth(Math.max(1.0, w * 0.055));
        cr.setLineJoin(Cairo.LineJoin.ROUND);
        cr.stroke();

        // Exclamation bar + dot
        const barW = Math.max(1.6, w * 0.11);
        cr.setSourceRGBA(0.14, 0.12, 0.08, 0.96);
        cr.rectangle(cx - barW * 0.5, h * 0.35, barW, h * 0.30);
        cr.fill();
        cr.arc(cx, h * 0.76, barW * 0.60, 0, Math.PI * 2);
        cr.fill();
        cr.$dispose();
    }

    _paintSubmitArrowButton(area, state, drawBackground = true) {
        const [w, h] = area.get_surface_size();
        if (w < 14 || h < 14)
            return;
        const cr = area.get_context();
        cr.setOperator(Cairo.Operator.CLEAR);
        cr.paint();
        cr.setOperator(Cairo.Operator.OVER);

        const hover = state.hover && !state.disabled;
        const active = state.active && !state.disabled;
        const alphaScale = state.disabled ? 0.52 : 1.0;
        const cx = w * 0.5;
        const cy = h * 0.5;
        const rad = Math.min(w, h) * 0.44;

        if (drawBackground) {
            // 1. Subtle ambient circular drop shadow
            cr.arc(cx, cy + 1.0, rad + 0.8, 0, Math.PI * 2);
            cr.setSourceRGBA(0.0, 0.06, 0.16, 0.32 * alphaScale);
            cr.fill();

            // 2. Translucent Win7 UIFILE #12400 circular crystal blue orb body
            cr.save();
            cr.arc(cx, cy, rad, 0, Math.PI * 2);
            cr.clip();

            const bodyGrad = new Cairo.LinearGradient(0, cy - rad, 0, cy + rad);
            if (active) {
                bodyGrad.addColorStopRGBA(0.0, 0.24, 0.54, 0.80, 0.92 * alphaScale);
                bodyGrad.addColorStopRGBA(0.48, 0.10, 0.36, 0.66, 0.94 * alphaScale);
                bodyGrad.addColorStopRGBA(0.52, 0.05, 0.26, 0.54, 0.96 * alphaScale);
                bodyGrad.addColorStopRGBA(1.0, 0.16, 0.56, 0.86, 0.94 * alphaScale);
            } else if (hover) {
                bodyGrad.addColorStopRGBA(0.0, 0.76, 0.94, 1.0, 0.94 * alphaScale);
                bodyGrad.addColorStopRGBA(0.48, 0.32, 0.74, 0.98, 0.92 * alphaScale);
                bodyGrad.addColorStopRGBA(0.52, 0.12, 0.52, 0.90, 0.94 * alphaScale);
                bodyGrad.addColorStopRGBA(1.0, 0.38, 0.88, 1.0, 0.96 * alphaScale);
            } else {
                bodyGrad.addColorStopRGBA(0.0, 0.68, 0.86, 0.98, 0.84 * alphaScale);
                bodyGrad.addColorStopRGBA(0.48, 0.28, 0.60, 0.88, 0.82 * alphaScale);
                bodyGrad.addColorStopRGBA(0.52, 0.10, 0.42, 0.76, 0.86 * alphaScale);
                bodyGrad.addColorStopRGBA(1.0, 0.28, 0.72, 0.96, 0.88 * alphaScale);
            }
            cr.setSource(bodyGrad);
            cr.rectangle(cx - rad, cy - rad, rad * 2, rad * 2);
            cr.fill();

            // Upper glass meniscus reflection arc
            const gloss = new Cairo.RadialGradient(cx, cy - rad * 0.52, rad * 0.08, cx, cy - rad * 0.35, rad * 0.92);
            gloss.addColorStopRGBA(0.0, 1.0, 1.0, 1.0, (hover ? 0.68 : 0.52) * alphaScale);
            gloss.addColorStopRGBA(0.65, 1.0, 1.0, 1.0, 0.10 * alphaScale);
            gloss.addColorStopRGBA(1.0, 1.0, 1.0, 1.0, 0.0);
            cr.setSource(gloss);
            cr.arc(cx, cy - rad * 0.25, rad * 0.82, Math.PI, Math.PI * 2);
            cr.fill();
            cr.restore();

            // Outer dark crystal ring + inner specular white rim
            cr.arc(cx, cy, rad, 0, Math.PI * 2);
            if (hover)
                cr.setSourceRGBA(0.52, 0.94, 1.0, 0.95);
            else
                cr.setSourceRGBA(0.06, 0.22, 0.42, 0.84 * alphaScale);
            cr.setLineWidth(1.1);
            cr.stroke();

            cr.arc(cx, cy, rad - 1.1, 0, Math.PI * 2);
            cr.setSourceRGBA(1.0, 1.0, 1.0, (hover ? 0.86 : 0.64) * alphaScale);
            cr.setLineWidth(1.0);
            cr.stroke();
        }

        // Crisp Win7 white right arrow (`→`)
        const shift = active ? 0.6 : 0.0;
        const ax = cx + shift;
        const ay = cy + shift;
        const s = rad * 0.56;

        const drawArrowPath = (ox, oy) => {
            const x0 = ax - s * 0.92 + ox;
            const xMid = ax + s * 0.04 + ox;
            const xTip = ax + s * 0.98 + ox;
            const stemH = s * 0.36;
            const headH = s * 0.92;
            cr.newSubPath();
            cr.moveTo(x0, ay - stemH + oy);
            cr.lineTo(xMid, ay - stemH + oy);
            cr.lineTo(xMid, ay - headH + oy);
            cr.lineTo(xTip, ay + oy);
            cr.lineTo(xMid, ay + headH + oy);
            cr.lineTo(xMid, ay + stemH + oy);
            cr.lineTo(x0, ay + stemH + oy);
            cr.closePath();
        };

        drawArrowPath(0, 1.0);
        cr.setSourceRGBA(0.02, 0.14, 0.32, 0.56 * alphaScale);
        cr.fill();

        drawArrowPath(0, 0);
        cr.setSourceRGBA(1.0, 1.0, 1.0, 0.98 * alphaScale);
        cr.fill();

        cr.$dispose();
    }

    _paintWin7SpinnerRing(area) {
        const [w, h] = area.get_surface_size();
        if (w < 12 || h < 12)
            return;
        const cr = area.get_context();
        cr.setOperator(Cairo.Operator.CLEAR);
        cr.paint();
        cr.setOperator(Cairo.Operator.OVER);

        const cx = w * 0.5;
        const cy = h * 0.5;
        const rad = Math.min(w, h) * 0.38;
        const strokeW = Math.max(2.6, Math.min(w, h) * 0.13);

        // Subtle translucent icy base ring
        cr.arc(cx, cy, rad, 0, Math.PI * 2);
        cr.setSourceRGBA(0.68, 0.92, 1.0, 0.24);
        cr.setLineWidth(strokeW);
        cr.stroke();

        // Segmented glowing Win7 cyan tail sweeping 285 degrees
        const steps = 20;
        const arcSpan = Math.PI * 1.58;
        cr.setLineCap(Cairo.LineCap.ROUND);
        for (let i = 0; i < steps; i++) {
            const t0 = i / steps;
            const t1 = (i + 1) / steps;
            const a0 = this._spinnerPhase - arcSpan * (1 - t0);
            const a1 = this._spinnerPhase - arcSpan * (1 - t1);
            const alpha = 0.08 + Math.pow(t1, 1.65) * 0.92;
            const r = 0.12 + t1 * 0.72;
            const g = 0.74 + t1 * 0.24;
            const b = 0.98 + t1 * 0.02;
            cr.arc(cx, cy, rad, a0, a1);
            cr.setSourceRGBA(r, g, b, alpha);
            cr.setLineWidth(strokeW);
            cr.stroke();
        }

        // Luminous leading pearl dot
        const headX = cx + Math.cos(this._spinnerPhase) * rad;
        const headY = cy + Math.sin(this._spinnerPhase) * rad;
        cr.arc(headX, headY, strokeW * 0.58, 0, Math.PI * 2);
        cr.setSourceRGBA(1.0, 1.0, 1.0, 0.96);
        cr.fill();

        cr.$dispose();
    }

    _paintEaseOfAccessButton(area, state, drawBackground = true, drawGlyph = true) {
        const [w, h] = area.get_surface_size();
        if (w < 16 || h < 14)
            return;
        const cr = area.get_context();
        cr.setOperator(Cairo.Operator.CLEAR);
        cr.paint();
        cr.setOperator(Cairo.Operator.OVER);

        const r = 3.5;
        const active = state.active || state.menuOpen;
        const hover = state.hover || state.menuOpen;

        if (drawBackground) {
            cr.save();
            _roundedRectPath(cr, 1, 1, w - 2, h - 2, r, r, r, r);
            cr.clip();

            const topGrad = new Cairo.LinearGradient(0, 1, 0, h * 0.50);
            if (active) {
                topGrad.addColorStopRGBA(0.0, 0.56, 0.84, 0.98, 0.74);
                topGrad.addColorStopRGBA(1.0, 0.24, 0.58, 0.88, 0.66);
            } else if (hover) {
                topGrad.addColorStopRGBA(0.0, 0.82, 0.95, 1.0, 0.78);
                topGrad.addColorStopRGBA(1.0, 0.44, 0.78, 0.96, 0.64);
            } else {
                topGrad.addColorStopRGBA(0.0, 0.84, 0.92, 0.99, 0.58);
                topGrad.addColorStopRGBA(1.0, 0.52, 0.68, 0.86, 0.44);
            }
            cr.setSource(topGrad);
            cr.rectangle(1, 1, w - 2, h * 0.50);
            cr.fill();

            const botGrad = new Cairo.LinearGradient(0, h * 0.50, 0, h - 1);
            if (active) {
                botGrad.addColorStopRGBA(0.0, 0.08, 0.32, 0.62, 0.80);
                botGrad.addColorStopRGBA(1.0, 0.20, 0.62, 0.90, 0.76);
            } else if (hover) {
                botGrad.addColorStopRGBA(0.0, 0.14, 0.48, 0.84, 0.74);
                botGrad.addColorStopRGBA(1.0, 0.36, 0.82, 0.98, 0.80);
            } else {
                botGrad.addColorStopRGBA(0.0, 0.16, 0.32, 0.56, 0.56);
                botGrad.addColorStopRGBA(1.0, 0.40, 0.72, 0.92, 0.64);
            }
            cr.setSource(botGrad);
            cr.rectangle(1, h * 0.50, w - 2, h * 0.50);
            cr.fill();
            cr.restore();

            _roundedRectPath(cr, 0.5, 0.5, w - 1, h - 1, r, r, r, r);
            cr.setSourceRGBA(hover ? 0.52 : 0.06, hover ? 0.94 : 0.18, hover ? 1.0 : 0.36, hover ? 0.95 : 0.78);
            cr.setLineWidth(1.0);
            cr.stroke();

            _roundedRectPath(cr, 1.5, 1.5, w - 3, h - 3, r - 1, r - 1, r - 1, r - 1);
            cr.setSourceRGBA(1.0, 1.0, 1.0, hover ? 0.92 : 0.76);
            cr.setLineWidth(1.0);
            cr.stroke();
        }

        if (drawGlyph) {
            const cx = w * 0.5;
            const cy = h * 0.5;
            const rad = Math.min(w, h) * 0.33;

            // Segmented Win7 Ease of Access wheel (#12213)
            cr.arc(cx, cy, rad, 0, Math.PI * 2);
            cr.setSourceRGBA(0.08, 0.38, 0.78, 0.90);
            cr.fill();

            cr.setSourceRGBA(1.0, 1.0, 1.0, 0.96);
            cr.setLineWidth(1.5);
            cr.arc(cx, cy, rad, 0, Math.PI * 2);
            cr.stroke();

            // Three curved quadrant segments + center dot
            cr.setLineWidth(1.9);
            cr.arc(cx, cy, rad * 0.56, Math.PI * 0.08, Math.PI * 0.62);
            cr.stroke();
            cr.arc(cx, cy, rad * 0.56, Math.PI * 0.78, Math.PI * 1.32);
            cr.stroke();
            cr.arc(cx, cy, rad * 0.56, Math.PI * 1.48, Math.PI * 1.92);
            cr.stroke();

            cr.arc(cx, cy, 1.7, 0, Math.PI * 2);
            cr.fill();
        }

        cr.$dispose();
    }

    _paintPowerSplitSegment(area, isArrowCap, state, drawBackground = true, drawGlyph = true) {
        const [w, h] = area.get_surface_size();
        if (w < 12 || h < 14)
            return;
        const cr = area.get_context();
        cr.setOperator(Cairo.Operator.CLEAR);
        cr.paint();
        cr.setOperator(Cairo.Operator.OVER);

        const r = 3.5;
        const rTL = isArrowCap ? 0 : r;
        const rBL = isArrowCap ? 0 : r;
        const rTR = isArrowCap ? r : 0;
        const rBR = isArrowCap ? r : 0;

        const hover = state.hover || state.menuOpen;
        const active = state.active || state.menuOpen;

        if (drawBackground) {
            cr.save();
            _roundedRectPath(cr, isArrowCap ? 0 : 1, 1, w - 1, h - 2, rTL, rTR, rBR, rBL);
            cr.clip();

            const topGrad = new Cairo.LinearGradient(0, 1, 0, h * 0.50);
            if (active) {
                topGrad.addColorStopRGBA(0.0, 0.84, 0.42, 0.38, 0.95);
                topGrad.addColorStopRGBA(1.0, 0.60, 0.20, 0.16, 0.95);
            } else if (hover) {
                topGrad.addColorStopRGBA(0.0, 1.0, 0.78, 0.74, 0.97);
                topGrad.addColorStopRGBA(1.0, 0.88, 0.36, 0.32, 0.96);
            } else {
                topGrad.addColorStopRGBA(0.0, 0.94, 0.74, 0.72, 0.90);
                topGrad.addColorStopRGBA(1.0, 0.74, 0.44, 0.42, 0.86);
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

            _roundedRectPath(cr, 0.5, 0.5, w - 1, h - 1, rTL, rTR, rBR, rBL);
            cr.setSourceRGBA(hover ? 1.0 : 0.26, hover ? 0.74 : 0.05, hover ? 0.70 : 0.04, hover ? 0.95 : 0.82);
            cr.setLineWidth(1.0);
            cr.stroke();

            _roundedRectPath(
                cr,
                isArrowCap ? 1.0 : 1.5,
                1.5,
                w - 2.5,
                h - 3,
                Math.max(0, rTL - 1),
                Math.max(0, rTR - 1),
                Math.max(0, rBR - 1),
                Math.max(0, rBL - 1)
            );
            cr.setSourceRGBA(1.0, 0.90, 0.88, hover ? 0.92 : 0.76);
            cr.setLineWidth(1.0);
            cr.stroke();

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
        }

        if (drawGlyph) {
            const cx = w * 0.5;
            const cy = h * 0.5;
            if (!isArrowCap) {
                const pr = Math.min(w, h) * 0.24;
                cr.setLineCap(Cairo.LineCap.ROUND);
                cr.setLineWidth(2.1);
                cr.setSourceRGBA(0.18, 0.02, 0.02, 0.65);
                cr.arc(cx, cy + 1.2, pr, -Math.PI * 0.26, Math.PI * 1.26);
                cr.stroke();
                cr.moveTo(cx, cy - pr * 1.15 + 1.2);
                cr.lineTo(cx, cy - pr * 0.10 + 1.2);
                cr.stroke();

                cr.setSourceRGBA(1.0, 1.0, 1.0, 0.98);
                cr.arc(cx, cy + 0.4, pr, -Math.PI * 0.26, Math.PI * 1.26);
                cr.stroke();
                cr.moveTo(cx, cy - pr * 1.15 + 0.4);
                cr.lineTo(cx, cy - pr * 0.10 + 0.4);
                cr.stroke();
            } else {
                const tw = Math.min(w, h) * 0.17;
                const th = tw * 0.78;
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

    // === SPRITE-FIRST AVATAR FRAME BUILDER ===

    _buildFramedAvatarWidget(user, {
        size,
        visSize = null,
        frameOffX = 0,
        frameOffY = 0,
        cutoutX,
        cutoutY,
        cutoutSize,
        variant = 'large',
        state = 'normal',
        empty = false,
    }) {
        const boxSize = visSize || size;
        const wrap = new St.Widget({
            style_class: variant === 'tile' ? 'aero7-logon-tile-avatar-wrap' : 'aero7-lock-avatar-wrap',
            layout_manager: new Clutter.FixedLayout(),
            width: boxSize,
            height: boxSize,
            clip_to_allocation: false,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
            style: `width: ${boxSize}px; height: ${boxSize}px; background-color: transparent; background-gradient-direction: none; border: none; box-shadow: none;`,
        });

        // 1. Portrait photo placed at exact authui.dll cutout coordinates relative to visible glass box
        //    (1px bleed underneath opaque crystal bezel eliminates any sub-pixel gap at fractional DPIs).
        // When `empty === true` (Win7 "Other User" mode), leave interior 100% transparent so aurora wallpaper shows through.
        if (!empty) {
            const photoX = cutoutX - frameOffX - 1;
            const photoY = cutoutY - frameOffY - 1;
            const photoSize = cutoutSize + 2;
            const faceUri = _resolveUserFaceUri(user, this._mode === 'gdm');
            if (faceUri) {
                const faceWidget = new St.Widget({
                    style_class: 'aero7-lock-avatar-photo',
                    x: photoX,
                    y: photoY,
                    width: photoSize,
                    height: photoSize,
                    style: [
                        `width: ${photoSize}px;`,
                        `height: ${photoSize}px;`,
                        `border-radius: ${Math.max(2, Math.round(photoSize * 0.03))}px;`,
                        `background-image: url("${_escapeCssUri(faceUri)}");`,
                        'background-size: cover;',
                        'background-repeat: no-repeat;',
                    ].join(' '),
                });
                wrap.add_child(faceWidget);
            } else {
                const fallbackCanvas = new St.DrawingArea({
                    x: photoX,
                    y: photoY,
                    width: photoSize,
                    height: photoSize,
                });
                fallbackCanvas.connect('repaint', (area) => this._paintFallbackAvatarSilhouette(area));
                wrap.add_child(fallbackCanvas);
            }
        }

        // 2. Pillow crystal bezel layer: Cairo PNG surface (zero percentage CSS warnings) with 1:1 Cairo OSS fallback
        const resolveFrameSurface = (st) => {
            if (variant === 'tile') {
                const name = st === 'active'
                    ? 'tile-frame-active.png'
                    : (st === 'hover'
                        ? 'tile-frame-hover.png'
                        : (st === 'selected' ? 'tile-frame-selected.png' : 'tile-frame-normal.png'));
                return this._loadPngSurface(name) || this._loadPngSurface('tile-frame-normal.png');
            }
            const preferred = size >= 210 ? 'avatar-frame-125.png' : 'avatar-frame-100.png';
            const alt = size >= 210 ? 'avatar-frame-100.png' : 'avatar-frame-125.png';
            return this._loadPngSurface(preferred) || this._loadPngSurface(alt);
        };

        const frameState = { current: state };
        const bezelCanvas = new St.DrawingArea({
            style_class: 'aero7-lock-avatar-bezel',
            x: -frameOffX,
            y: -frameOffY,
            width: size,
            height: size,
            reactive: false,
        });
        bezelCanvas.connect('repaint', (area) => {
            const surf = resolveFrameSurface(frameState.current);
            if (surf) {
                const [w, h] = area.get_surface_size();
                if (w < 8 || h < 8)
                    return;
                const cr = area.get_context();
                cr.setOperator(Cairo.Operator.CLEAR);
                cr.paint();
                cr.setOperator(Cairo.Operator.OVER);
                const sw = surf.getWidth?.() || 0;
                const sh = surf.getHeight?.() || 0;
                if (sw > 0 && sh > 0) {
                    cr.scale(w / sw, h / sh);
                    cr.setSourceSurface(surf, 0, 0);
                    cr.paint();
                }
                cr.$dispose();
                return;
            }
            this._paintPillowAvatarFrame(area, { variant, state: frameState.current });
        });
        wrap.add_child(bezelCanvas);
        wrap._setFrameState = (nextState) => {
            if (frameState.current === nextState || bezelCanvas.is_finalized?.())
                return;
            frameState.current = nextState;
            bezelCanvas.queue_repaint();
        };

        return wrap;
    }

    // === UNLOCK-DIALOG CLOCK CURTAIN BYPASS ===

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

        // Snap transition adjustment to 1.0 immediately so prompt opens without curtain lag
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

    // === CENTER AUTHENTICATION UNIT (SHARED BY UNLOCK-DIALOG & GDM SINGLE-USER VIEW) ===

    _resolveUserDisplayName(user) {
        let displayName = '';
        try {
            displayName = user?.get_real_name?.() || user?.get_user_name?.() || '';
        } catch (err) {
            _logOnce('user-display-name', err, 'Failed to read user display name');
        }
        if (displayName === 'Unknown')
            displayName = '';
        if (!displayName && this._mode === 'unlock-dialog') {
            const real = GLib.get_real_name();
            displayName = (real && real !== 'Unknown') ? real : (GLib.get_user_name() || 'User');
        }
        if (!displayName)
            displayName = this._t('otherUser');
        return displayName;
    }

    _resolveActiveUser(dialog, authPrompt) {
        let user = null;
        try {
            user = dialog?._user || authPrompt?._user || authPrompt?._userWell?.get_child?.()?._user || null;
        } catch (err) {
            _logOnce('resolve-active-user', err, 'Failed to inspect active user');
        }
        return user;
    }

    _buildWin7IdentityHeader(dialog, authPrompt, m) {
        const box = new St.BoxLayout({
            style_class: 'aero7-lock-identity-box',
            orientation: Clutter.Orientation.VERTICAL,
            x_align: Clutter.ActorAlign.CENTER,
            clip_to_allocation: false,
            style: `margin-top: ${m.avatarTopOffset}px; margin-bottom: ${Math.round(12 * (m.density / 1.25))}px; spacing: 0px;`,
        });

        const isOther = this._mode === 'gdm' && this._gdmOtherUserMode;
        const user = isOther ? null : this._resolveActiveUser(dialog, authPrompt);
        const faceUri = isOther ? '' : (_resolveUserFaceUri(user, this._mode === 'gdm') || '');
        const userName = isOther ? '__other__' : (user?.get_user_name?.() || '');
        this._renderedIdentityKey = `${isOther}|${userName}|${faceUri}|${m.avatarCanvas}`;

        const avatarWrap = this._buildFramedAvatarWidget(user, {
            size: m.avatarCanvas,
            visSize: m.avatarVisSize,
            frameOffX: m.avatarFrameOffX,
            frameOffY: m.avatarFrameOffY,
            cutoutX: m.avatarCutoutX,
            cutoutY: m.avatarCutoutY,
            cutoutSize: m.avatarCutoutSize,
            variant: 'large',
            state: 'normal',
            empty: isOther,
        });
        this._win7AvatarWrap = avatarWrap;
        box.add_child(avatarWrap);

        // Strictly positive margin-top (GNOME 49 StThemeNode underflows negative margins to uint32 4294967296!)
        const nameMarginTop = Math.max(4, Math.round(8 * (m.density / 1.25)));
        const userLabel = new St.Label({
            style_class: 'aero7-lock-username',
            text: isOther ? this._t('otherUser') : this._resolveUserDisplayName(user),
            x_align: Clutter.ActorAlign.CENTER,
            style: [
                `font-size: ${m.usernameFont}px;`,
                'font-weight: 400;',
                'color: #FFFFFF;',
                `margin-top: ${nameMarginTop}px;`,
                'text-shadow: 0 1px 3px rgba(0, 0, 0, 0.86);',
            ].join(' '),
        });
        this._win7UsernameLabel = userLabel;
        box.add_child(userLabel);

        // Status subtitle ("Locked" / "已锁定") visible ONLY in unlock-dialog mode
        const statusLabel = new St.Label({
            style_class: 'aero7-lock-status',
            text: this._t('locked'),
            x_align: Clutter.ActorAlign.CENTER,
            visible: this._mode === 'unlock-dialog',
            style: [
                `font-size: ${m.statusFont}px;`,
                'font-weight: 400;',
                'color: rgba(246, 250, 255, 0.96);',
                'margin-top: 2px;',
                'text-shadow: 0 1px 2px rgba(0, 0, 0, 0.84);',
            ].join(' '),
        });
        this._win7StatusLabel = statusLabel;
        box.add_child(statusLabel);

        return this._trackInjected(box);
    }

    _refreshWin7IdentityHeader(dialog, authPrompt, m) {
        if (!this._win7IdentityBox || this._win7IdentityBox.is_finalized?.())
            return;
        const isOther = this._mode === 'gdm' && this._gdmOtherUserMode;
        const user = isOther ? null : this._resolveActiveUser(dialog, authPrompt);
        if (this._win7UsernameLabel && !this._win7UsernameLabel.is_finalized?.())
            this._win7UsernameLabel.set_text(isOther ? this._t('otherUser') : this._resolveUserDisplayName(user));

        const faceUri = isOther ? '' : (_resolveUserFaceUri(user, this._mode === 'gdm') || '');
        const userName = isOther ? '__other__' : (user?.get_user_name?.() || '');
        const nextKey = `${isOther}|${userName}|${faceUri}|${m.avatarCanvas}`;
        if (nextKey === this._renderedIdentityKey && this._win7AvatarWrap && !this._win7AvatarWrap.is_finalized?.())
            return;
        this._renderedIdentityKey = nextKey;

        // Rebuild avatar widget only when identity/empty-mode/scale genuinely changes
        if (this._win7AvatarWrap && !this._win7AvatarWrap.is_finalized?.()) {
            const nextAvatar = this._buildFramedAvatarWidget(user, {
                size: m.avatarCanvas,
                visSize: m.avatarVisSize,
                frameOffX: m.avatarFrameOffX,
                frameOffY: m.avatarFrameOffY,
                cutoutX: m.avatarCutoutX,
                cutoutY: m.avatarCutoutY,
                cutoutSize: m.avatarCutoutSize,
                variant: 'large',
                state: 'normal',
                empty: isOther,
            });
            try {
                this._win7IdentityBox.replace_child(this._win7AvatarWrap, nextAvatar);
                this._win7AvatarWrap.destroy();
                this._win7AvatarWrap = nextAvatar;
            } catch (err) {
                _logOnce('replace-avatar', err, 'Failed to swap identity avatar');
                nextAvatar.destroy();
            }
        }
    }

    _triggerAuthSubmit(authPrompt) {
        try {
            const entry = authPrompt?._entry || authPrompt?._passwordEntry || null;
            if (entry && !entry.is_finalized?.() && entry.reactive === false)
                return;
            if (entry?.clutter_text && typeof entry.clutter_text.emit === 'function') {
                entry.clutter_text.emit('activate');
                return;
            }
            if (authPrompt && typeof authPrompt.emit === 'function')
                authPrompt.emit('next');
        } catch (err) {
            _logOnce('auth-submit', err, 'Failed to submit authentication entry');
        }
    }

    _buildSubmitButton(authPrompt, m, onCustomClick = null) {
        const entry = onCustomClick ? null : (authPrompt?._entry || authPrompt?._passwordEntry || null);
        const state = {
            hover: false,
            active: false,
            disabled: Boolean(entry && entry.reactive === false),
        };

        const resolveSurface = () => {
            if (state.disabled)
                return this._loadPngSurface('orb-arrow-disabled.png') || this._loadPngSurface('orb-arrow-normal.png');
            if (state.active)
                return this._loadPngSurface('orb-arrow-pressed.png') || this._loadPngSurface('orb-arrow-normal.png');
            if (state.hover)
                return this._loadPngSurface('orb-arrow-hover.png') || this._loadPngSurface('orb-arrow-normal.png');
            return this._loadPngSurface('orb-arrow-normal.png');
        };

        const canvas = new St.DrawingArea({
            width: m.submitW,
            height: m.submitH,
        });
        canvas.connect('repaint', (area) => {
            const surf = resolveSurface();
            if (surf) {
                const [w, h] = area.get_surface_size();
                if (w < 12 || h < 12)
                    return;
                const cr = area.get_context();
                cr.setOperator(Cairo.Operator.CLEAR);
                cr.paint();
                cr.setOperator(Cairo.Operator.OVER);
                // Render authentic UIFILE #12400 circular crystal blue submit orb (#12291/#12289/#12290)
                this._drawCenteredSurface(cr, surf, w, h, w, h, 0, 0);
                cr.$dispose();
                return;
            }
            this._paintSubmitArrowButton(area, state, true);
        });

        const buildBtnStyle = () => [
            'padding: 0;',
            `margin-left: ${m.submitGap}px;`,
            'border: none;',
            'border-radius: 99px;',
            'background-color: transparent;',
            'background-gradient-direction: none;',
            'box-shadow: none;',
        ].join(' ');

        const btn = new St.Button({
            style_class: 'aero7-lock-submit-btn',
            accessible_name: this._t('submit'),
            reactive: !state.disabled,
            can_focus: true,
            track_hover: true,
            width: m.submitW,
            height: m.submitH,
            y_align: Clutter.ActorAlign.CENTER,
            child: canvas,
            style: buildBtnStyle(),
        });

        const refreshVisual = () => {
            if (btn.is_finalized?.())
                return;
            btn.set_style(buildBtnStyle());
            canvas.queue_repaint();
        };

        btn.connect('notify::hover', () => {
            state.hover = Boolean(btn.hover);
            refreshVisual();
        });
        btn.connect('key-focus-in', () => {
            state.hover = true;
            refreshVisual();
        });
        btn.connect('key-focus-out', () => {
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
        btn.connect('leave-event', () => {
            state.active = false;
            state.hover = false;
            refreshVisual();
            return Clutter.EVENT_PROPAGATE;
        });
        btn.connect('notify::mapped', () => {
            if (!btn.mapped) {
                state.active = false;
                state.hover = false;
            }
        });
        btn.connect('clicked', () => {
            state.active = false;
            refreshVisual();
            if (typeof onCustomClick === 'function')
                onCustomClick();
            else
                this._triggerAuthSubmit(authPrompt);
        });

        if (!onCustomClick) {
            for (const e of [authPrompt?._passwordEntry, authPrompt?._textEntry]) {
                if (e && !e.is_finalized?.()) {
                    this._sub(this._authPromptSignals, e, 'notify::reactive', () => {
                        const activeEntry = authPrompt?._entry || e;
                        state.disabled = activeEntry?.reactive === false;
                        if (!btn.is_finalized?.()) {
                            btn.reactive = !state.disabled;
                            refreshVisual();
                        }
                    });
                }
            }
        }

        return this._trackInjected(btn);
    }

    _paintWin7GlassButtonPlate(area, state) {
        const [w, h] = area.get_surface_size();
        if (w < 8 || h < 8)
            return;
        const cr = area.get_context();
        cr.setOperator(Cairo.Operator.CLEAR);
        cr.paint();
        cr.setOperator(Cairo.Operator.OVER);

        const spName = state.active
            ? 'btn-glass-pressed.png'
            : ((state.hover && state.focus)
                ? 'btn-glass-hover-focus.png'
                : (state.hover ? 'btn-glass-hover.png' : (state.focus ? 'btn-glass-focus.png' : 'btn-glass-normal.png')));
        const surf = this._loadPngSurface(spName) || this._loadPngSurface('btn-glass-normal.png');
        if (surf) {
            this._drawNineSliceSurface(cr, surf, w, h, { left: 5, right: 5, top: 4, bottom: 4 });
            cr.$dispose();
            return;
        }

        // 1:1 Open-source Aero7 Win7 GenericButton fallback
        const r = 3.5;
        cr.save();
        _roundedRectPath(cr, 1, 1, w - 2, h - 2, r, r, r, r);
        cr.clip();
        const topGrad = new Cairo.LinearGradient(0, 1, 0, h * 0.50);
        if (state.active) {
            topGrad.addColorStopRGBA(0.0, 0.36, 0.62, 0.84, 0.72);
            topGrad.addColorStopRGBA(1.0, 0.14, 0.40, 0.68, 0.72);
        } else if (state.hover) {
            topGrad.addColorStopRGBA(0.0, 0.74, 0.92, 1.0, 0.76);
            topGrad.addColorStopRGBA(1.0, 0.36, 0.72, 0.94, 0.66);
        } else {
            topGrad.addColorStopRGBA(0.0, 0.62, 0.82, 0.98, 0.48);
            topGrad.addColorStopRGBA(1.0, 0.26, 0.52, 0.78, 0.42);
        }
        cr.setSource(topGrad);
        cr.rectangle(1, 1, w - 2, h * 0.50);
        cr.fill();

        const botGrad = new Cairo.LinearGradient(0, h * 0.50, 0, h - 1);
        if (state.active) {
            botGrad.addColorStopRGBA(0.0, 0.05, 0.22, 0.46, 0.82);
            botGrad.addColorStopRGBA(1.0, 0.14, 0.44, 0.74, 0.78);
        } else if (state.hover) {
            botGrad.addColorStopRGBA(0.0, 0.08, 0.40, 0.74, 0.76);
            botGrad.addColorStopRGBA(1.0, 0.28, 0.76, 0.98, 0.80);
        } else {
            botGrad.addColorStopRGBA(0.0, 0.07, 0.26, 0.52, 0.58);
            botGrad.addColorStopRGBA(1.0, 0.18, 0.48, 0.76, 0.62);
        }
        cr.setSource(botGrad);
        cr.rectangle(1, h * 0.50, w - 2, h * 0.50);
        cr.fill();
        cr.restore();

        _roundedRectPath(cr, 0.5, 0.5, w - 1, h - 1, r, r, r, r);
        cr.setSourceRGBA(state.hover || state.focus ? 0.56 : 0.08, state.hover || state.focus ? 0.94 : 0.22, state.hover || state.focus ? 1.0 : 0.40, 0.90);
        cr.setLineWidth(1.0);
        cr.stroke();

        _roundedRectPath(cr, 1.5, 1.5, w - 3, h - 3, r - 1, r - 1, r - 1, r - 1);
        cr.setSourceRGBA(1.0, 1.0, 1.0, state.hover ? 0.88 : 0.68);
        cr.setLineWidth(1.0);
        cr.stroke();
        cr.$dispose();
    }

    _buildGlassCapsuleButton({ text, minW, height, fontSize, styleClass, styles, onClick }) {
        const btnState = { hover: false, active: false, focus: false };

        const content = new St.Widget({
            layout_manager: new Clutter.BinLayout(),
            style: `min-width: ${minW}px; min-height: ${height}px;`,
        });

        const bgCanvas = new St.DrawingArea({
            x_expand: true,
            y_expand: true,
        });
        bgCanvas.connect('repaint', (area) => this._paintWin7GlassButtonPlate(area, btnState));
        content.add_child(bgCanvas);

        const label = new St.Label({
            style_class: `${styleClass}-label`,
            text,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
            style: [
                `font-size: ${fontSize}px;`,
                'font-weight: 400;',
                'color: #FFFFFF;',
                'padding: 0 20px;',
                'text-shadow: 0 1px 3px rgba(0, 10, 24, 0.90);',
            ].join(' '),
        });
        content.add_child(label);

        const buildBtnStyle = () => {
            const parts = [
                'padding: 0;',
                'border: none;',
                'border-radius: 3px;',
                'background-color: transparent;',
                'background-gradient-direction: none;',
                `min-width: ${minW}px;`,
                `height: ${height}px;`,
            ];
            if (btnState.hover || btnState.focus)
                parts.push('box-shadow: 0 0 8px rgba(71, 220, 255, 0.72);');
            else
                parts.push('box-shadow: none;');
            return parts.join(' ');
        };

        const btn = new St.Button({
            style_class: styleClass,
            reactive: true,
            can_focus: true,
            track_hover: true,
            child: content,
            style: buildBtnStyle(),
        });

        const sync = () => {
            if (btn.is_finalized?.())
                return;
            btnState.hover = Boolean(btn.hover);
            btnState.focus = Boolean(btn.has_key_focus?.());
            btn.set_style(buildBtnStyle());
            bgCanvas.queue_repaint();
        };
        btn.connect('notify::hover', () => sync());
        btn.connect('key-focus-in', () => sync());
        btn.connect('key-focus-out', () => sync());
        btn.connect('button-press-event', () => {
            btnState.active = true;
            sync();
            return Clutter.EVENT_PROPAGATE;
        });
        btn.connect('button-release-event', () => {
            btnState.active = false;
            sync();
            return Clutter.EVENT_PROPAGATE;
        });
        btn.connect('leave-event', () => {
            btnState.active = false;
            sync();
            return Clutter.EVENT_PROPAGATE;
        });
        btn.connect('notify::mapped', () => {
            if (!btn.mapped) {
                btnState.active = false;
                btnState.hover = false;
                btnState.focus = false;
            } else {
                sync();
            }
        });
        btn.connect('clicked', () => {
            btnState.active = false;
            sync();
            if (typeof onClick === 'function')
                onClick();
        });
        return btn;
    }

    _invokeSwitchUser(dialog) {
        this._closeActivePopup();
        if (this._mode === 'gdm') {
            this._userChoseSwitch = true;
            this._gdmOtherUserMode = false;
            this._pendingOtherUserPassword = null;
            if (this._otherUserPassEntry && !this._otherUserPassEntry.is_finalized?.())
                this._otherUserPassEntry.text = '';
            try {
                if (dialog?._authPrompt && typeof dialog._authPrompt.cancel === 'function')
                    dialog._authPrompt.cancel();
                if (typeof dialog?._showUserList === 'function' && !dialog._userSelectionBox?.visible)
                    dialog._showUserList();
            } catch (err) {
                _logOnce('gdm-back-to-users', err, 'Failed to return to GDM user wall');
            }
            this._scheduleIdle(() => this._applyIfActive(false));
            return;
        }

        // In unlock-dialog mode, allow UnlockDialog._otherUserClicked() to run its
        // destroy -> Gdm.goto_login_session_sync() handoff cleanly without clock-bypass fighting it
        this._switchingUser = true;
        this._scheduleTimeout(2000, () => {
            this._switchingUser = false;
        });
        try {
            if (typeof dialog?._otherUserClicked === 'function') {
                dialog._otherUserClicked();
                return;
            }
            if (typeof Gdm?.goto_login_session_sync === 'function') {
                Gdm.goto_login_session_sync(null);
                return;
            }
            const sysActions = SystemActions.getDefault();
            sysActions?.forceUpdate?.();
            sysActions?.activateSwitchUser?.();
        } catch (err) {
            this._switchingUser = false;
            _logOnce('switch-user', err, 'Switch User action failed');
        }
    }

    _buildSwitchUserCapsule(dialog, m, styles) {
        const row = new St.BoxLayout({
            style_class: 'aero7-lock-switch-user-row',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_align: Clutter.ActorAlign.CENTER,
            style: `margin-top: ${m.switchGapTop}px;`,
        });

        const btn = this._buildGlassCapsuleButton({
            text: this._t('switchUser'),
            minW: m.switchMinW,
            height: m.switchHeight,
            fontSize: m.switchFont,
            styleClass: 'aero7-lock-switch-user-btn',
            styles,
            onClick: () => this._invokeSwitchUser(dialog),
        });
        row.add_child(btn);
        return this._trackInjected(row);
    }

    _buildSpinnerRow(m) {
        const row = new St.BoxLayout({
            style_class: 'aero7-logon-spinner-row',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
            visible: false,
            style: `margin-top: ${Math.round(14 * (m.density / 1.25))}px; spacing: ${Math.round(8 * (m.density / 1.25))}px;`,
        });

        const canvas = new St.DrawingArea({
            style_class: 'aero7-logon-spinner-ring',
            width: m.spinnerSize,
            height: m.spinnerSize,
            y_align: Clutter.ActorAlign.CENTER,
        });
        canvas.connect('repaint', (area) => this._paintWin7SpinnerRing(area));

        const label = new St.Label({
            style_class: 'aero7-logon-spinner-label',
            text: this._mode === 'gdm' ? this._t('welcome') : this._t('unlocking'),
            y_align: Clutter.ActorAlign.CENTER,
            style: [
                `font-size: ${m.spinnerFont}px;`,
                'font-weight: 400;',
                'color: #FFFFFF;',
                'text-shadow: 0 2px 6px rgba(0, 8, 22, 0.92);',
            ].join(' '),
        });

        row.add_child(canvas);
        row.add_child(label);
        this._spinnerCanvas = canvas;
        this._spinnerLabel = label;
        return this._trackInjected(row);
    }

    _buildErrorBox(authPrompt, m, styles) {
        const box = new St.BoxLayout({
            style_class: 'aero7-logon-error-box',
            orientation: Clutter.Orientation.VERTICAL,
            x_align: Clutter.ActorAlign.CENTER,
            visible: false,
            style: `margin-top: ${Math.round(12 * (m.density / 1.25))}px; spacing: ${Math.round(18 * (m.density / 1.25))}px;`,
        });

        const msgRow = new St.BoxLayout({
            orientation: Clutter.Orientation.HORIZONTAL,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
            style: `spacing: ${Math.round(10 * (m.density / 1.25))}px;`,
        });
        const warnSize = Math.round(24 * (m.density / 1.25));
        const warnIcon = new St.DrawingArea({
            width: warnSize,
            height: warnSize,
            y_align: Clutter.ActorAlign.CENTER,
        });
        warnIcon.connect('repaint', (area) => this._paintWarningGlyph(area));

        const msgLabel = new St.Label({
            style_class: 'aero7-logon-error-message',
            text: this._t('authFailed'),
            x_align: Clutter.ActorAlign.START,
            y_align: Clutter.ActorAlign.CENTER,
            style: [
                `font-size: ${m.fontBase + 1}px;`,
                `max-width: ${Math.round(420 * (m.density / 1.25))}px;`,
                'font-weight: 400;',
                'color: #FFFFFF;',
                'text-shadow: 0 1px 3px rgba(0, 0, 0, 0.88);',
            ].join(' '),
        });
        msgLabel.clutter_text?.set_line_wrap?.(true);
        msgLabel.clutter_text?.set_ellipsize?.(Pango.EllipsizeMode.NONE);
        msgRow.add_child(warnIcon);
        msgRow.add_child(msgLabel);

        const dismissError = () => {
            this._dismissErrorState(authPrompt);
        };

        const okBtn = this._buildGlassCapsuleButton({
            text: this._t('ok'),
            minW: m.switchMinW,
            height: m.switchHeight,
            fontSize: m.switchFont,
            styleClass: 'aero7-logon-error-ok-btn',
            styles,
            onClick: dismissError,
        });
        okBtn.x_align = Clutter.ActorAlign.CENTER;
        okBtn.connect('key-press-event', (_actor, event) => {
            const sym = event.get_key_symbol();
            if (sym === Clutter.KEY_Return || sym === Clutter.KEY_KP_Enter ||
                sym === Clutter.KEY_Escape || sym === Clutter.KEY_space) {
                dismissError();
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });

        box.add_child(msgRow);
        box.add_child(okBtn);
        this._errorLabel = msgLabel;
        this._errorOkBtn = okBtn;
        return this._trackInjected(box);
    }

    /**
     * Wraps a standalone St.Entry / St.PasswordEntry (e.g. VIEW C Other User Username & Password)
     * in a Clutter.BinLayout carrying the authentic Win7 authui.dll UIFILE #12400 9-slice frame
     * (#11003 normal / #11002 hover / #11001 key-focus / #11000 disabled).
     */
    _wrapWin7EditFrame(entry, m) {
        const frame = new St.Widget({
            style_class: 'aero7-logon-edit-frame',
            layout_manager: new Clutter.BinLayout(),
            width: m.entryWidth,
            height: m.entryHeight,
            reactive: true,
            track_hover: true,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
            style: `width: ${m.entryWidth}px; height: ${m.entryHeight}px; margin: 0px; padding: 0px; border: none; background-color: transparent;`,
        });

        const editState = {
            focus: Boolean(entry.has_key_focus?.() || entry.clutter_text?.has_key_focus?.()),
            hover: false,
            disabled: entry.reactive === false,
        };

        const bgCanvas = new St.DrawingArea({
            x_expand: true,
            y_expand: true,
            reactive: false,
        });
        bgCanvas.connect('repaint', (area) => this._paintWin7EditBox(area, editState));

        const syncFrame = () => {
            if (frame.is_finalized?.() || bgCanvas.is_finalized?.() || entry.is_finalized?.())
                return;
            editState.focus = Boolean(entry.has_key_focus?.() || entry.clutter_text?.has_key_focus?.());
            editState.hover = Boolean(frame.hover || entry.hover);
            editState.disabled = entry.reactive === false;
            bgCanvas.queue_repaint();
        };

        const caretCanvas = new St.DrawingArea({
            x_expand: true,
            y_expand: true,
            reactive: false,
        });
        caretCanvas.connect('repaint', (area) => this._paintWin7CaretOverlay(area, () => entry));
        this._caretCanvasByEntry.set(entry, { canvas: caretCanvas, frame });

        frame.connect('notify::hover', syncFrame);
        this._styleAuthEntry(entry, m, syncFrame);

        frame.add_child(bgCanvas);
        frame.add_child(entry);
        frame.add_child(caretCanvas);
        return frame;
    }

    _buildCapsLockBalloon(m) {
        const scale = m.density / 1.25;
        const tailH = Math.round(9 * scale);
        const balloonW = Math.round(334 * scale);
        const padL = Math.round(12 * scale);
        const padR = Math.round(14 * scale);
        const padTop = tailH + Math.round(10 * scale);
        const padBot = Math.round(12 * scale);
        const gap = Math.round(9 * scale);
        const warnSz = Math.round(18 * scale);
        const textW = balloonW - padL - padR - warnSz - gap - 4;

        const wrap = new St.Widget({
            style_class: 'aero7-logon-capslock-balloon',
            layout_manager: new Clutter.BinLayout(),
            width: balloonW,
            x_align: Clutter.ActorAlign.CENTER,
            visible: false,
            reactive: false,
            style: `margin-top: ${Math.round(4 * scale)}px; width: ${balloonW}px;`,
        });

        const bgCanvas = new St.DrawingArea({
            x_expand: true,
            y_expand: true,
            reactive: false,
        });
        bgCanvas.connect('repaint', (area) => {
            const [w, h] = area.get_surface_size();
            if (w < 32 || h < tailH + 16)
                return;
            const cr = area.get_context();
            cr.setOperator(Cairo.Operator.CLEAR);
            cr.paint();
            cr.setOperator(Cairo.Operator.OVER);

            const r = 4.0;
            const x0 = 2.5;
            const y0 = tailH + 1.5;
            const x1 = w - 2.5;
            const y1 = h - 3.5;
            const tipX = Math.round(w * 0.5) + 0.5;
            const halfTail = Math.round(7 * scale);

            const traceBalloon = (ox, oy) => {
                cr.newSubPath();
                cr.moveTo(x0 + r + ox, y0 + oy);
                cr.lineTo(tipX - halfTail + ox, y0 + oy);
                cr.lineTo(tipX + ox, 1.5 + oy);
                cr.lineTo(tipX + halfTail + ox, y0 + oy);
                cr.lineTo(x1 - r + ox, y0 + oy);
                cr.arc(x1 - r + ox, y0 + r + oy, r, -Math.PI / 2, 0);
                cr.lineTo(x1 + ox, y1 - r + oy);
                cr.arc(x1 - r + ox, y1 - r + oy, r, 0, Math.PI / 2);
                cr.lineTo(x0 + r + ox, y1 + oy);
                cr.arc(x0 + r + ox, y1 - r + oy, r, Math.PI / 2, Math.PI);
                cr.lineTo(x0 + ox, y0 + r + oy);
                cr.arc(x0 + r + ox, y0 + r + oy, r, Math.PI, Math.PI * 1.5);
                cr.closePath();
            };

            // Soft Win7 balloon drop shadow
            traceBalloon(1.5, 2.0);
            cr.setSourceRGBA(0.0, 0.05, 0.14, 0.30);
            cr.fill();

            // Win7 classic tooltip vertical white -> subtle ice-lavender gradient (#FFFFFF -> #E4E6F0)
            traceBalloon(0, 0);
            const grad = new Cairo.LinearGradient(0, y0, 0, y1);
            grad.addColorStopRGBA(0.0, 1.0, 1.0, 1.0, 0.99);
            grad.addColorStopRGBA(1.0, 0.894, 0.902, 0.941, 0.99);
            cr.setSource(grad);
            cr.fillPreserve();

            cr.setSourceRGBA(0.463, 0.463, 0.463, 1.0); // #767676
            cr.setLineWidth(1.0);
            cr.stroke();

            cr.$dispose();
        });
        wrap.add_child(bgCanvas);

        const body = new St.BoxLayout({
            orientation: Clutter.Orientation.HORIZONTAL,
            width: balloonW,
            y_align: Clutter.ActorAlign.START,
            style: `width: ${balloonW}px; padding: ${padTop}px ${padR}px ${padBot}px ${padL}px; spacing: ${gap}px;`,
        });

        const iconCanvas = new St.DrawingArea({
            width: warnSz,
            height: warnSz,
            y_align: Clutter.ActorAlign.START,
            style: 'margin-top: 1px;',
        });
        iconCanvas.connect('repaint', (area) => this._paintWarningGlyph(area));
        body.add_child(iconCanvas);

        const textCol = new St.BoxLayout({
            orientation: Clutter.Orientation.VERTICAL,
            width: textW,
            style: `width: ${textW}px; spacing: 3px;`,
        });
        const titleLbl = new St.Label({
            style_class: 'aero7-logon-capslock-title',
            text: this._t('capsLockTitle'),
            width: textW,
            x_align: Clutter.ActorAlign.START,
            style: `width: ${textW}px; font-size: ${Math.max(12, Math.round(13 * scale))}px; font-weight: 700; color: #003399; text-shadow: none;`,
        });
        const descLbl = new St.Label({
            style_class: 'aero7-logon-capslock-body',
            text: this._t('capsLockBody'),
            width: textW,
            x_align: Clutter.ActorAlign.START,
            style: `width: ${textW}px; font-size: ${Math.max(11, Math.round(12 * scale))}px; font-weight: 400; color: #1E1E1E; text-shadow: none;`,
        });
        descLbl.clutter_text?.set_line_wrap?.(true);
        descLbl.clutter_text?.set_line_wrap_mode?.(Pango.WrapMode.WORD_CHAR);
        descLbl.clutter_text?.set_ellipsize?.(Pango.EllipsizeMode.NONE);

        textCol.add_child(titleLbl);
        textCol.add_child(descLbl);
        body.add_child(textCol);
        wrap.add_child(body);

        return this._trackInjected(wrap);
    }

    _isCapsLockActive(authPrompt) {
        try {
            const keymap = Clutter.get_default_backend?.()?.get_default_seat?.()?.get_keymap?.();
            if (keymap && typeof keymap.get_caps_lock_state === 'function')
                return Boolean(keymap.get_caps_lock_state());
        } catch (err) {
            _logOnce('capslock-keymap', err, 'Failed to query Clutter keymap Caps Lock state');
        }
        return Boolean(authPrompt?._capsLockWarningLabel && authPrompt._capsLockWarningLabel.opacity > 127);
    }

    _syncCapsLockBalloon(authPrompt) {
        if (!this._capsLockBalloon || this._capsLockBalloon.is_finalized?.())
            return;
        const show = Boolean(
            this._authUiState === 'input' &&
            this._isCapsLockActive(authPrompt)
        );
        this._capsLockBalloon.visible = show;
        if (this._switchUserRow && !this._switchUserRow.is_finalized?.()) {
            const m = this._getLayoutMetrics();
            const topGap = show ? m.switchGapCapsTop : m.switchGapTop;
            this._switchUserRow.set_style?.(`margin-top: ${topGap}px;`);
        }
    }

    _buildOtherUserForm(dialog, authPrompt, m) {
        const box = new St.BoxLayout({
            style_class: 'aero7-logon-other-user-form',
            orientation: Clutter.Orientation.VERTICAL,
            x_align: Clutter.ActorAlign.CENTER,
            visible: false,
            style: `spacing: ${Math.round(8 * (m.density / 1.25))}px;`,
        });

        const nameEntry = new St.Entry({
            style_class: 'aero7-lock-password-entry aero7-logon-other-username-entry',
            hint_text: this._t('usernameHint'),
            can_focus: true,
            x_expand: true,
            y_expand: true,
        });
        const nameFrame = this._wrapWin7EditFrame(nameEntry, m);

        const passRow = new St.BoxLayout({
            style_class: 'aero7-lock-entry-row',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
            style: 'spacing: 0px;',
        });

        const leftSpacer = new St.Widget({
            style_class: 'aero7-logon-entry-spacer',
            width: m.submitW + m.submitGap,
            height: 1,
            reactive: false,
        });

        const passEntry = new St.PasswordEntry({
            style_class: 'aero7-lock-password-entry aero7-logon-other-password-entry',
            hint_text: this._t('passwordHint'),
            can_focus: true,
            show_peek_icon: false,
            x_expand: true,
            y_expand: true,
        });
        this._hidePasswordPeekIcon(passEntry);
        const passFrame = this._wrapWin7EditFrame(passEntry, m);

        const submitBtn = this._buildSubmitButton(authPrompt, m, () => {
            this._submitOtherUserForm(dialog, authPrompt);
        });

        nameEntry.clutter_text?.connect('activate', () => {
            if (!passEntry.is_finalized?.()) {
                if (passEntry.text && passEntry.text.length > 0)
                    this._submitOtherUserForm(dialog, authPrompt);
                else
                    passEntry.grab_key_focus?.();
            }
        });
        passEntry.clutter_text?.connect('activate', () => {
            this._submitOtherUserForm(dialog, authPrompt);
        });

        passRow.add_child(leftSpacer);
        passRow.add_child(passFrame);
        passRow.add_child(submitBtn);

        box.add_child(nameFrame);
        box.add_child(passRow);

        this._otherUserNameEntry = nameEntry;
        this._otherUserPassEntry = passEntry;
        this._otherUserSubmitBtn = submitBtn;
        return this._trackInjected(box);
    }

    _submitOtherUserForm(dialog, authPrompt) {
        if (!authPrompt || authPrompt.is_finalized?.())
            return;
        const username = String(this._otherUserNameEntry?.text || '').trim();
        if (!username) {
            this._otherUserNameEntry?.grab_key_focus?.();
            return;
        }
        const password = String(this._otherUserPassEntry?.text || '');
        if (this._otherUserPassEntry && !this._otherUserPassEntry.is_finalized?.())
            this._otherUserPassEntry.text = '';

        this._pendingOtherUserPassword = password;
        this._setAuthUiState(authPrompt, 'loading');

        try {
            if (authPrompt._entry && authPrompt._entry !== authPrompt._textEntry && typeof authPrompt.updateEntry === 'function')
                authPrompt.updateEntry(false);
            const targetEntry = authPrompt._textEntry || authPrompt._entry;
            if (targetEntry && !targetEntry.is_finalized?.()) {
                targetEntry.reactive = true;
                targetEntry.text = username;
            }
            if (typeof authPrompt._activateNext === 'function')
                authPrompt._activateNext();
            else
                targetEntry?.clutter_text?.emit?.('activate');
        } catch (err) {
            this._pendingOtherUserPassword = null;
            this._setAuthUiState(authPrompt, 'input');
            _logOnce('other-user-submit', err, 'Failed to submit Other User credentials');
        }
    }

    _setAuthUiState(authPrompt, nextState, errorText = null) {
        if (!authPrompt || authPrompt.is_finalized?.())
            return;
        this._authUiState = nextState;

        const mainBox = authPrompt._mainBox || null;
        const switchRow = this._switchUserRow;
        const showInput = nextState === 'input';
        const showOtherForm = Boolean(
            showInput &&
            this._mode === 'gdm' &&
            this._gdmOtherUserMode &&
            this._otherUserFormBox &&
            !this._otherUserFormBox.is_finalized?.()
        );
        const showSpin = nextState === 'loading' || nextState === 'welcome';
        const showError = nextState === 'error';

        if (!showInput)
            this._stopCaretBlink(false);

        if (mainBox && !mainBox.is_finalized?.()) {
            mainBox.visible = showInput && !showOtherForm;
            if (mainBox.visible) {
                mainBox.opacity = 255;
                // Ensure password entry area is visible when not displaying a choice list / web login
                if (authPrompt._entryArea && !authPrompt._entryArea.is_finalized?.() &&
                    !authPrompt._authList?.visible && !authPrompt._webLoginDialog?.visible) {
                    authPrompt._entryArea.visible = true;
                    authPrompt._entryArea.opacity = 255;
                }
            }
        }

        if (this._otherUserFormBox && !this._otherUserFormBox.is_finalized?.()) {
            this._otherUserFormBox.visible = showOtherForm;
            if (showOtherForm) {
                this._otherUserFormBox.opacity = 255;
                this._scheduleIdle(() => {
                    if (this._authUiState === 'input' && this._gdmOtherUserMode && this._otherUserNameEntry && !this._otherUserNameEntry.is_finalized?.()) {
                        const target = this._otherUserNameEntry.text ? this._otherUserPassEntry : this._otherUserNameEntry;
                        if (target && !target.is_finalized?.())
                            target.grab_key_focus?.();
                    }
                });
            }
        }

        if (switchRow && !switchRow.is_finalized?.()) {
            const allowSwitch = showInput && !(this._mode === 'gdm' && this._activeDialog?._disableUserList);
            switchRow.visible = allowSwitch;
        }

        if (authPrompt._message && !authPrompt._message.is_finalized?.()) {
            // Suppress stock error/hint banner when unused or while Win7 error/spinner/Other User form is shown
            const hasMsg = Boolean(
                !showError && !showSpin && !showOtherForm &&
                authPrompt._message.opacity > 0 &&
                String(authPrompt._message.text || '').trim().length > 0
            );
            authPrompt._message.visible = hasMsg;
        }

        if (this._spinnerRow && !this._spinnerRow.is_finalized?.()) {
            this._spinnerRow.visible = showSpin;
            if (showSpin) {
                if (this._spinnerLabel && !this._spinnerLabel.is_finalized?.()) {
                    const txt = nextState === 'welcome' || this._mode === 'gdm'
                        ? this._t('welcome')
                        : this._t('unlocking');
                    this._spinnerLabel.set_text(txt);
                }
                this._startSpinnerAnimation();
            } else {
                this._stopSpinnerAnimation();
            }
        }

        if (this._errorBox && !this._errorBox.is_finalized?.()) {
            this._errorBox.visible = showError;
            if (showError) {
                if (this._errorLabel && !this._errorLabel.is_finalized?.())
                    this._errorLabel.set_text(errorText || this._t('authFailed'));
                this._scheduleIdle(() => {
                    if (this._authUiState === 'error' && this._errorOkBtn && !this._errorOkBtn.is_finalized?.())
                        this._errorOkBtn.grab_key_focus?.();
                });
            }
        }

        this._syncCapsLockBalloon(authPrompt);
    }

    _dismissErrorState(authPrompt) {
        if (!authPrompt || authPrompt.is_finalized?.())
            return;
        this._pendingOtherUserPassword = null;
        try {
            if (authPrompt._message && !authPrompt._message.is_finalized?.()) {
                authPrompt._message.opacity = 0;
                authPrompt._message.text = '';
                authPrompt._message.remove_style_class_name?.('login-dialog-message-warning');
            }
        } catch (err) {
            _logOnce('clear-msg', err, 'Failed to clear AuthPrompt error message');
        }

        if (this._mode === 'gdm' && this._gdmOtherUserMode) {
            this._setAuthUiState(authPrompt, 'input');
            try {
                if (this._otherUserPassEntry && !this._otherUserPassEntry.is_finalized?.())
                    this._otherUserPassEntry.text = '';
                const dialog = this._activeDialog;
                if (dialog && typeof dialog._hideUserListAskForUsernameAndBeginVerification === 'function')
                    dialog._hideUserListAskForUsernameAndBeginVerification();
                this._scheduleIdle(() => {
                    if (this._gdmOtherUserMode && this._otherUserPassEntry && !this._otherUserPassEntry.is_finalized?.()) {
                        const target = this._otherUserNameEntry?.text ? this._otherUserPassEntry : this._otherUserNameEntry;
                        target?.grab_key_focus?.();
                    }
                });
            } catch (err) {
                _logOnce('other-user-retry', err, 'Failed to reset Other User form after error');
            }
            return;
        }

        this._setAuthUiState(authPrompt, 'input');

        try {
            if (authPrompt.verificationStatus === AUTH_STATUS.VERIFICATION_FAILED)
                authPrompt.reset?.();
            const entry = authPrompt._entry || authPrompt._passwordEntry;
            if (entry && !entry.is_finalized?.()) {
                entry.text = '';
                entry.reactive = true;
                entry.grab_key_focus?.();
            }
        } catch (err) {
            _logOnce('refocus-after-err', err, 'Failed to refocus entry after error OK');
        }
    }

    _syncAuthPromptState(authPrompt) {
        if (!authPrompt || authPrompt.is_finalized?.())
            return;
        const status = authPrompt.verificationStatus;
        if (status === AUTH_STATUS.VERIFICATION_SUCCEEDED) {
            this._setAuthUiState(authPrompt, 'welcome');
            return;
        }
        if (status === AUTH_STATUS.VERIFICATION_IN_PROGRESS) {
            this._setAuthUiState(authPrompt, 'loading');
            return;
        }

        const msg = authPrompt._message;
        const hasErrClass = Boolean(msg && !msg.is_finalized?.() && msg.has_style_class_name?.('login-dialog-message-warning'));
        const msgText = (msg && !msg.is_finalized?.() ? String(msg.text || '').trim() : '');
        const msgVisible = Boolean(msg && !msg.is_finalized?.() && msg.opacity > 0);
        if ((hasErrClass && msgText && msgVisible) || status === AUTH_STATUS.VERIFICATION_FAILED) {
            this._setAuthUiState(authPrompt, 'error', msgText || this._t('authFailed'));
            return;
        }

        if (this._authUiState !== 'error')
            this._setAuthUiState(authPrompt, 'input');
    }

    _styleAuthEntry(entry, m, onStateChange = null) {
        if (!entry || entry.is_finalized?.())
            return;

        // Inner entry sits transparently inside our authentic Win7 UIFILE #12400 9-slice <RestrictedEdit> frame
        // (#11003 normal / #11002 hover / #11001 key-focus / #11000 disabled).
        const entryInnerStyle = [
            `width: ${m.entryWidth}px;`,
            `min-width: ${m.entryWidth}px;`,
            `max-width: ${m.entryWidth}px;`,
            `height: ${m.entryHeight}px;`,
            `min-height: ${m.entryHeight}px;`,
            `max-height: ${m.entryHeight}px;`,
            'margin: 0px;',
            'padding: 0px 4px;',
            'border-radius: 2px;',
            'border: none;',
            'background-color: transparent;',
            'background-gradient-direction: none;',
            'box-shadow: none;',
            'color: #000000;',
            'caret-color: transparent;',
            'caret-size: 1px;',
            'font-family: Segoe UI, DejaVu Sans, Noto Sans, Noto Sans CJK SC, sans-serif;',
            `font-size: ${m.entryFont}px;`,
            'font-weight: 400;',
            'selected-color: #FFFFFF;',
            'selection-background-color: #3399FF;',
        ].join(' ');

        this._applyActorStyle(entry, 'aero7-lock-password-entry', entryInnerStyle);

        // Align Win7 UIFILE #14000 passwordcharacter="9679" (U+25CF black circle ● rendered via Segoe UI / DejaVu Sans)
        try {
            if ((entry instanceof St.PasswordEntry || 'show_peek_icon' in entry) &&
                entry.clutter_text && typeof entry.clutter_text.set_password_char === 'function') {
                entry.clutter_text.set_password_char('\u25CF');
            }
        } catch (err) {
            _logOnce('pw-char', err, 'Unable to set password bullet character');
        }

        if (entry.hint_actor && !entry.hint_actor.is_finalized?.()) {
            this._applyActorStyle(
                entry.hint_actor,
                'aero7-logon-hint-text',
                `color: #6D6D6D; font-style: normal; font-size: ${m.entryFont}px; font-weight: 400;`
            );
        }

        // Enforce 1px crisp Win7 caret width + authentic 530ms blink loop
        this._attachCaretBlink(entry);

        if (typeof onStateChange === 'function') {
            this._sub(this._authPromptSignals, entry, 'notify::hover', onStateChange);
            this._sub(this._authPromptSignals, entry, 'notify::reactive', onStateChange);
            if (entry.clutter_text) {
                this._sub(this._authPromptSignals, entry.clutter_text, 'key-focus-in', onStateChange);
                this._sub(this._authPromptSignals, entry.clutter_text, 'key-focus-out', onStateChange);
            }
        }
    }

    _dressAuthPrompt(dialog, authPrompt, m, styles, forceRebuild) {
        if (!authPrompt || authPrompt.is_finalized?.())
            return;

        this._applyActorStyle(authPrompt, FLOATING_PROMPT_CLASS, styles.floatingPromptStyle);

        if (!forceRebuild && this._styledAuthPrompt === authPrompt) {
            this._refreshWin7IdentityHeader(dialog, authPrompt, m);
            this._syncAuthPromptState(authPrompt);
            return;
        }

        this._removeAuthPromptInjections();
        this._styledAuthPrompt = authPrompt;

        // 1. Replace stock circular UserWidget with 238x238 Win7 pillow crystal frame + name + status
        if (authPrompt._userWell)
            this._hideStockActor(authPrompt._userWell);
        this._win7IdentityBox = this._buildWin7IdentityHeader(dialog, authPrompt, m);
        try {
            authPrompt.insert_child_at_index(this._win7IdentityBox, 0);
        } catch (err) {
            _logOnce('insert-identity', err, 'Falling back to add_child for identity box');
            authPrompt.add_child(this._win7IdentityBox);
        }

        // 2. Hide stock cancel button, GNOME inner next-button/spinner well, and PasswordEntry eye icon
        const cancelBtn = authPrompt.cancelButton || authPrompt._cancelButton || null;
        if (cancelBtn)
            this._hideStockActor(cancelBtn);
        if (authPrompt._defaultButtonWell)
            this._hideStockActor(authPrompt._defaultButtonWell);
        if (authPrompt._nextButton)
            this._hideStockActor(authPrompt._nextButton);

        // 2b. Mount authentic Win7 UIFILE #12400 9-slice <RestrictedEdit> background (#11000-#11003)
        //     directly at index 0 of GNOME 49's BinLayout `_entryArea` (survives updateEntry() replace_child!)
        const entryEditState = { focus: false, hover: false, disabled: false };
        const syncStockEntryBg = () => {
            const activeEntry = authPrompt._entry || authPrompt._passwordEntry || authPrompt._textEntry;
            entryEditState.focus = Boolean(activeEntry?.has_key_focus?.() || activeEntry?.clutter_text?.has_key_focus?.());
            entryEditState.hover = Boolean(authPrompt._entryArea?.hover || activeEntry?.hover);
            entryEditState.disabled = Boolean(activeEntry && activeEntry.reactive === false);
            if (this._entryBgCanvas && !this._entryBgCanvas.is_finalized?.())
                this._entryBgCanvas.queue_repaint();
        };

        if (authPrompt._entryArea && !authPrompt._entryArea.is_finalized?.()) {
            // Neutralize GNOME 49 AuthPrompt's x_expand=true on _entryArea so the 30em prompt container
            // never stretches the password box past Win7 Lock Screen's exact 281x32px geometry.
            authPrompt._entryArea.x_expand = false;
            authPrompt._entryArea.y_expand = false;
            authPrompt._entryArea.x_align = Clutter.ActorAlign.CENTER;
            authPrompt._entryArea.y_align = Clutter.ActorAlign.CENTER;
            authPrompt._entryArea.set_size?.(m.entryWidth, m.entryHeight);
            authPrompt._entryArea.track_hover = true;
            this._applyActorStyle(
                authPrompt._entryArea,
                'aero7-logon-entry-area',
                `width: ${m.entryWidth}px; min-width: ${m.entryWidth}px; max-width: ${m.entryWidth}px; height: ${m.entryHeight}px; min-height: ${m.entryHeight}px; max-height: ${m.entryHeight}px; margin: 0px; padding: 0px; border: none; background-color: transparent;`
            );
            const entryBgCanvas = new St.DrawingArea({
                x_expand: true,
                y_expand: true,
                reactive: false,
            });
            entryBgCanvas.connect('repaint', (area) => this._paintWin7EditBox(area, entryEditState));
            try {
                authPrompt._entryArea.insert_child_at_index(entryBgCanvas, 0);
                this._entryBgCanvas = this._trackInjected(entryBgCanvas);
            } catch (err) {
                _logOnce('insert-entry-bg', err, 'Failed to insert Win7 9-slice edit frame into entryArea');
                entryBgCanvas.destroy();
            }

            const entryCaretCanvas = new St.DrawingArea({
                x_expand: true,
                y_expand: true,
                reactive: false,
            });
            entryCaretCanvas.connect('repaint', (area) => this._paintWin7CaretOverlay(area, () => (
                authPrompt._entry || authPrompt._passwordEntry || authPrompt._textEntry
            )));
            try {
                authPrompt._entryArea.add_child(entryCaretCanvas);
                this._entryCaretCanvas = this._trackInjected(entryCaretCanvas);
            } catch (err) {
                _logOnce('insert-entry-caret', err, 'Failed to insert Win7 1px caret overlay into entryArea');
                entryCaretCanvas.destroy();
            }

            if (authPrompt._passwordEntry && this._entryCaretCanvas)
                this._caretCanvasByEntry.set(authPrompt._passwordEntry, { canvas: this._entryCaretCanvas, frame: authPrompt._entryArea });
            if (authPrompt._textEntry && this._entryCaretCanvas)
                this._caretCanvasByEntry.set(authPrompt._textEntry, { canvas: this._entryCaretCanvas, frame: authPrompt._entryArea });

            this._sub(this._authPromptSignals, authPrompt._entryArea, 'notify::hover', syncStockEntryBg);
        }

        if (authPrompt._passwordEntry) {
            this._hidePasswordPeekIcon(authPrompt._passwordEntry);
            this._styleAuthEntry(authPrompt._passwordEntry, m, syncStockEntryBg);
        }
        if (authPrompt._textEntry)
            this._styleAuthEntry(authPrompt._textEntry, m, syncStockEntryBg);
        syncStockEntryBg();

        // Keep localized hint text clean on entry
        const syncEntryHint = () => {
            const activeEntry = authPrompt._entry || authPrompt._passwordEntry;
            if (!activeEntry || activeEntry.is_finalized?.())
                return;
            if (activeEntry === authPrompt._passwordEntry) {
                this._hidePasswordPeekIcon(activeEntry);
                if (!activeEntry.hint_text || activeEntry.hint_text === 'Password')
                    activeEntry.hint_text = this._t('passwordHint');
            } else if (!activeEntry.hint_text) {
                activeEntry.hint_text = this._t('usernameHint');
            }
            syncStockEntryBg();
        };
        syncEntryHint();

        // 3. Center password box directly beneath avatar using left symmetry spacer + right 6px circular crystal orb (`→`)
        const mainBox = authPrompt._mainBox || null;
        if (mainBox && !mainBox.is_finalized?.()) {
            mainBox.x_align = Clutter.ActorAlign.CENTER;
            mainBox.x_expand = false;
            this._applyActorStyle(mainBox, 'aero7-lock-entry-row', 'spacing: 0px; height: auto; margin: 0px; padding: 0px;');

            // Hide GNOME 49's anonymous right-side Clutter.Actor spacer (bound to cancelButton.width) so row stays dead-center
            try {
                for (const child of mainBox.get_children?.() || []) {
                    if (child && child !== cancelBtn && child !== authPrompt._entryArea &&
                        child !== authPrompt._authListTitle && child !== authPrompt._authButton &&
                        !this._injectedActors.has(child)) {
                        this._hideStockActor(child);
                    }
                }
            } catch (err) {
                _logOnce('hide-mainbox-spacer', err, 'Failed to hide stock mainBox symmetry spacer');
            }

            const leftSpacer = new St.Widget({
                style_class: 'aero7-logon-entry-spacer',
                width: m.submitW + m.submitGap,
                height: 1,
                reactive: false,
            });
            this._entryLeftSpacer = this._trackInjected(leftSpacer);
            try {
                if (authPrompt._entryArea && authPrompt._entryArea.get_parent?.() === mainBox)
                    mainBox.insert_child_below(leftSpacer, authPrompt._entryArea);
                else
                    mainBox.insert_child_at_index(leftSpacer, 0);
            } catch (err) {
                _logOnce('insert-spacer', err, 'Failed to insert entry left symmetry spacer');
            }

            this._submitButton = this._buildSubmitButton(authPrompt, m);
            try {
                if (authPrompt._entryArea && authPrompt._entryArea.get_parent?.() === mainBox)
                    mainBox.insert_child_above(this._submitButton, authPrompt._entryArea);
                else
                    mainBox.add_child(this._submitButton);
            } catch (err) {
                _logOnce('insert-submit', err, 'Failed to insert submit arrow button');
                mainBox.add_child(this._submitButton);
            }
        }

        // 3b. Win7 "Other User" 2-field form (Username + Password simultaneously) for GDM
        if (this._mode === 'gdm') {
            this._otherUserFormBox = this._buildOtherUserForm(dialog, authPrompt, m);
            try {
                if (mainBox && mainBox.get_parent?.() === authPrompt)
                    authPrompt.insert_child_above(this._otherUserFormBox, mainBox);
                else
                    authPrompt.add_child(this._otherUserFormBox);
            } catch (err) {
                _logOnce('insert-other-form', err, 'Failed to insert Other User 2-field form');
                authPrompt.add_child(this._otherUserFormBox);
            }
        }

        // 4. Replace stock GNOME CapsLockWarning / blank placeholder with authentic Win7 pointed speech balloon
        if (authPrompt._capsLockWarningLabel) {
            this._applyActorStyle(
                authPrompt._capsLockWarningLabel,
                'aero7-lock-caps-warning-hidden',
                'height: 0px; min-height: 0px; margin: 0px; padding: 0px; font-size: 1px; color: transparent; background-color: transparent; border: none;'
            );
            this._sub(this._authPromptSignals, authPrompt._capsLockWarningLabel, 'notify::opacity', () => {
                this._syncCapsLockBalloon(authPrompt);
            });
            // Also collapse GNOME 49's anonymous capsLockPlaceholder St.Label sibling immediately before _capsLockWarningLabel
            try {
                const prevSibling = authPrompt._capsLockWarningLabel.get_previous_sibling?.();
                if (prevSibling && prevSibling !== mainBox && prevSibling !== this._otherUserFormBox &&
                    !this._injectedActors.has(prevSibling) && prevSibling instanceof St.Label) {
                    this._applyActorStyle(
                        prevSibling,
                        'aero7-lock-caps-placeholder-hidden',
                        'height: 0px; min-height: 0px; margin: 0px; padding: 0px; font-size: 1px;'
                    );
                }
            } catch (err) {
                _logOnce('collapse-caps-placeholder', err, 'Failed to collapse stock capsLockPlaceholder');
            }
        }

        this._capsLockBalloon = this._buildCapsLockBalloon(m);
        try {
            const anchorRow = this._otherUserFormBox || mainBox;
            if (anchorRow && anchorRow.get_parent?.() === authPrompt)
                authPrompt.insert_child_above(this._capsLockBalloon, anchorRow);
            else
                authPrompt.add_child(this._capsLockBalloon);
        } catch (err) {
            _logOnce('insert-capslock-balloon', err, 'Failed to insert Win7 Caps Lock balloon');
            authPrompt.add_child(this._capsLockBalloon);
        }

        try {
            const keymap = Clutter.get_default_backend?.()?.get_default_seat?.()?.get_keymap?.();
            if (keymap) {
                this._sub(this._authPromptSignals, keymap, 'state-changed', () => {
                    this._syncCapsLockBalloon(authPrompt);
                });
            }
        } catch (err) {
            _logOnce('watch-keymap-capslock', err, 'Unable to subscribe to keymap Caps Lock state');
        }

        if (authPrompt._timedLoginIndicator && !authPrompt._timedLoginIndicator.is_finalized?.()) {
            this._applyActorStyle(
                authPrompt._timedLoginIndicator,
                'aero7-lock-timed-indicator-hidden',
                'height: 0px; min-height: 0px; margin: 0px; padding: 0px;'
            );
        }

        if (authPrompt._message) {
            authPrompt._message.y_expand = false;
            this._applyActorStyle(
                authPrompt._message,
                'aero7-lock-auth-message',
                'margin-top: 8px; color: #FFFFFF; text-shadow: 0 1px 3px rgba(0, 0, 0, 0.88);'
            );
        }

        // 5. Inject Win7 Welcome/Unlocking spinner row, classic error+OK box, and Switch User glass capsule
        this._spinnerRow = this._buildSpinnerRow(m);
        authPrompt.add_child(this._spinnerRow);

        this._errorBox = this._buildErrorBox(authPrompt, m, styles);
        authPrompt.add_child(this._errorBox);

        this._switchUserRow = this._buildSwitchUserCapsule(dialog, m, styles);
        authPrompt.add_child(this._switchUserRow);

        // 6. Wire AuthPrompt lifecycle signals cleanly
        this._sub(this._authPromptSignals, authPrompt, 'loading', (_p, isLoading) => {
            if (isLoading)
                this._setAuthUiState(authPrompt, 'loading');
            else
                this._syncAuthPromptState(authPrompt);
        });
        this._sub(this._authPromptSignals, authPrompt, 'verification-complete', () => {
            this._pendingOtherUserPassword = null;
            this._setAuthUiState(authPrompt, 'welcome');
        });
        this._sub(this._authPromptSignals, authPrompt, 'notify::verification-status', () => {
            this._syncAuthPromptState(authPrompt);
        });
        this._sub(this._authPromptSignals, authPrompt, 'prompted', () => {
            // If GDM just asked PAM for Password after our Win7 2-field Other User form submitted username,
            // auto-supply the stashed password seamlessly and clear it immediately from memory.
            if (this._mode === 'gdm' && this._gdmOtherUserMode &&
                this._pendingOtherUserPassword !== null &&
                authPrompt._entry === authPrompt._passwordEntry) {
                const pw = this._pendingOtherUserPassword;
                this._pendingOtherUserPassword = null;
                this._setAuthUiState(authPrompt, 'loading');
                try {
                    authPrompt._passwordEntry.reactive = true;
                    authPrompt._passwordEntry.text = pw;
                    if (typeof authPrompt._activateNext === 'function')
                        authPrompt._activateNext();
                    else
                        authPrompt._passwordEntry.clutter_text?.emit?.('activate');
                } catch (err) {
                    _logOnce('other-user-pw-handoff', err, 'Failed to hand off Other User password to PAM');
                    this._setAuthUiState(authPrompt, 'input');
                }
                return;
            }

            syncEntryHint();
            this._refreshWin7IdentityHeader(dialog, authPrompt, m);
            // Keep cancel button hidden even after GDM's _updateCancelButton() runs
            if (cancelBtn && !cancelBtn.is_finalized?.())
                cancelBtn.visible = false;
            if (this._authUiState === 'error') {
                // PAM auto-reprompted behind our Win7 Error Screen: keep password row hidden & OK button focused
                if (mainBox && !mainBox.is_finalized?.())
                    mainBox.visible = false;
                if (this._otherUserFormBox && !this._otherUserFormBox.is_finalized?.())
                    this._otherUserFormBox.visible = false;
                this._scheduleIdle(() => {
                    if (this._authUiState === 'error' && this._errorOkBtn && !this._errorOkBtn.is_finalized?.())
                        this._errorOkBtn.grab_key_focus?.();
                });
                return;
            }
            this._syncAuthPromptState(authPrompt);
        });
        this._sub(this._authPromptSignals, authPrompt, 'reset', () => {
            syncEntryHint();
            // Keep Win7 classic Error Box visible (and password row hidden) until user clicks OK ("确定")
            if (this._authUiState === 'error') {
                if (mainBox && !mainBox.is_finalized?.())
                    mainBox.visible = false;
                if (this._otherUserFormBox && !this._otherUserFormBox.is_finalized?.())
                    this._otherUserFormBox.visible = false;
                this._scheduleIdle(() => {
                    if (this._authUiState === 'error' && this._errorOkBtn && !this._errorOkBtn.is_finalized?.())
                        this._errorOkBtn.grab_key_focus?.();
                });
                return;
            }
            if (!this._gdmOtherUserMode)
                this._setAuthUiState(authPrompt, 'input');
        });

        if (authPrompt._message) {
            this._sub(this._authPromptSignals, authPrompt._message, 'notify::text', () => this._syncAuthPromptState(authPrompt));
            this._sub(this._authPromptSignals, authPrompt._message, 'notify::opacity', () => this._syncAuthPromptState(authPrompt));
        }

        if (authPrompt._entryArea) {
            this._sub(this._authPromptSignals, authPrompt._entryArea, 'child-added', () => {
                syncEntryHint();
                if (this._entryCaretCanvas && !this._entryCaretCanvas.is_finalized?.()) {
                    try {
                        authPrompt._entryArea.set_child_above_sibling?.(this._entryCaretCanvas, null);
                    } catch {
                        // ignore
                    }
                }
                if (authPrompt._entry) {
                    if (this._entryCaretCanvas)
                        this._caretCanvasByEntry.set(authPrompt._entry, { canvas: this._entryCaretCanvas, frame: authPrompt._entryArea });
                    this._styleAuthEntry(authPrompt._entry, m, syncStockEntryBg);
                }
                syncStockEntryBg();
            });
        }

        if (cancelBtn) {
            this._sub(this._authPromptSignals, cancelBtn, 'notify::visible', () => {
                if (this._enabled && !this._circuitTripped && cancelBtn.visible)
                    cancelBtn.visible = false;
            });
        }

        this._syncAuthPromptState(authPrompt);
    }

    _removeAuthPromptInjections() {
        this._stopSpinnerAnimation();
        this._stopCaretBlink(false);
        const prevPrompt = this._styledAuthPrompt;
        if (prevPrompt && !prevPrompt.is_finalized?.()) {
            try {
                if (prevPrompt._entryArea && !prevPrompt._entryArea.is_finalized?.()) {
                    prevPrompt._entryArea.x_expand = true;
                    prevPrompt._entryArea.y_expand = true;
                    prevPrompt._entryArea.set_size?.(-1, -1);
                }
                if (prevPrompt._mainBox && !prevPrompt._mainBox.is_finalized?.())
                    prevPrompt._mainBox.x_expand = true;
                if (prevPrompt._message && !prevPrompt._message.is_finalized?.())
                    prevPrompt._message.y_expand = true;
            } catch {
                // ignore during teardown
            }
        }
        this._disconnectList(this._authPromptSignals);
        this._caretWiredEntries = new WeakSet();
        this._caretCanvasByEntry = new WeakMap();
        for (const actor of [
            this._win7IdentityBox,
            this._entryLeftSpacer,
            this._entryBgCanvas,
            this._entryCaretCanvas,
            this._submitButton,
            this._capsLockBalloon,
            this._otherUserFormBox,
            this._spinnerRow,
            this._errorBox,
            this._switchUserRow,
        ]) {
            if (!actor)
                continue;
            this._injectedActors.delete(actor);
            try {
                if (!actor.is_finalized?.())
                    actor.destroy();
            } catch (err) {
                _logOnce('destroy-auth-inj', err, 'Failed to destroy injected auth prompt child');
            }
        }
        this._win7IdentityBox = null;
        this._win7AvatarWrap = null;
        this._win7UsernameLabel = null;
        this._win7StatusLabel = null;
        this._renderedIdentityKey = '';
        this._entryLeftSpacer = null;
        this._entryBgCanvas = null;
        this._entryCaretCanvas = null;
        this._submitButton = null;
        this._capsLockBalloon = null;
        this._otherUserFormBox = null;
        this._otherUserNameEntry = null;
        this._otherUserPassEntry = null;
        this._otherUserSubmitBtn = null;
        this._spinnerRow = null;
        this._spinnerCanvas = null;
        this._spinnerLabel = null;
        this._errorBox = null;
        this._errorLabel = null;
        this._errorOkBtn = null;
        this._switchUserRow = null;
        this._styledAuthPrompt = null;
        this._authUiState = 'input';
    }

    // === GDM HORIZONTAL CENTERED PILLOW USER TILE WALL ===

    _getGdmUsers(dialog) {
        const users = [];
        try {
            const itemsMap = dialog?._userList?._items;
            if (itemsMap && typeof itemsMap.values === 'function') {
                for (const item of itemsMap.values()) {
                    if (item?.user)
                        users.push({ user: item.user, stockItem: item });
                }
            }
        } catch (err) {
            _logOnce('gdm-read-items', err, 'Failed to read GDM UserList items');
        }
        if (users.length === 0 && dialog?._userManager) {
            try {
                const listed = dialog._userManager.list_users?.() || [];
                for (const u of listed) {
                    if (u && u.is_loaded && !u.is_system_account?.() && !u.locked) {
                        const stockItem = dialog._userList?.getItemFromUserName?.(u.get_user_name()) || null;
                        users.push({ user: u, stockItem });
                    }
                }
            } catch (err) {
                _logOnce('gdm-list-users', err, 'Failed to enumerate AccountsService users');
            }
        }
        return users;
    }

    _destroyGdmUserWall() {
        this._disconnectList(this._userWallSignals);
        this._gdmTileButtons = [];
        if (this._gdmUserWall) {
            this._injectedActors.delete(this._gdmUserWall);
            try {
                if (!this._gdmUserWall.is_finalized?.())
                    this._gdmUserWall.destroy();
            } catch (err) {
                _logOnce('destroy-user-wall', err, 'Failed to destroy GDM user tile wall');
            }
            this._gdmUserWall = null;
        }
    }

    _activateGdmUserTile(dialog, user, stockItem) {
        this._closeActivePopup();
        this._gdmOtherUserMode = false;
        this._pendingOtherUserPassword = null;
        const targetItem = stockItem || dialog?._userList?.getItemFromUserName?.(user?.get_user_name?.()) || null;
        if (!targetItem)
            return;

        if (this._gdmUserWall && !this._gdmUserWall.is_finalized?.()) {
            this._gdmUserWall.ease({
                opacity: 0,
                duration: 160,
                mode: Clutter.AnimationMode.EASE_OUT_QUAD,
                onComplete: () => {
                    if (this._gdmUserWall && !this._gdmUserWall.is_finalized?.())
                        this._gdmUserWall.visible = false;
                },
            });
        }

        try {
            if (typeof dialog._onUserListActivated === 'function')
                dialog._onUserListActivated(targetItem);
            else
                targetItem.emit?.('activate');
        } catch (err) {
            this._tripCircuitBreaker(err, 'gdm-activate-user');
        }
    }

    _activateGdmOtherUserTile(dialog) {
        this._closeActivePopup();
        this._gdmOtherUserMode = true;
        this._pendingOtherUserPassword = null;
        this._renderedIdentityKey = '';
        if (this._otherUserNameEntry && !this._otherUserNameEntry.is_finalized?.())
            this._otherUserNameEntry.text = '';
        if (this._otherUserPassEntry && !this._otherUserPassEntry.is_finalized?.())
            this._otherUserPassEntry.text = '';
        if (this._gdmUserWall && !this._gdmUserWall.is_finalized?.())
            this._gdmUserWall.visible = false;
        try {
            if (typeof dialog._hideUserListAskForUsernameAndBeginVerification === 'function')
                dialog._hideUserListAskForUsernameAndBeginVerification();
            else
                dialog._notListedButton?.emit?.('clicked');
        } catch (err) {
            this._tripCircuitBreaker(err, 'gdm-other-user');
        }
        this._scheduleIdle(() => this._applyIfActive(false));
    }

    _buildGdmUserWall(dialog, m, styles) {
        this._destroyGdmUserWall();
        const parent = this._resolveOverlayParent(dialog);
        if (!parent || parent.is_finalized?.())
            return null;

        const users = this._getGdmUsers(dialog);
        // Win7 Switch User wall: horizontal row of local account tile(s) + "Other User" ("其他用户") 100% transparent empty-avatar tile
        const tileSpecs = [
            ...users.map((entry) => ({ kind: 'user', user: entry.user, stockItem: entry.stockItem })),
            { kind: 'other', user: null, stockItem: null },
        ];

        const wallOverlay = new St.Widget({
            style_class: 'aero7-gdm-user-wall-overlay',
            layout_manager: new Clutter.BinLayout(),
            reactive: false,
            width: m.monitor.width,
            height: m.monitor.height,
            visible: false,
        });
        try {
            wallOverlay.add_constraint(new Layout.MonitorConstraint({ primary: true }));
        } catch (err) {
            _logOnce('wall-constraint', err, 'Fallback monitor positioning for GDM user wall');
            wallOverlay.set_position(m.monitor.x, m.monitor.y);
            wallOverlay.set_size(m.monitor.width, m.monitor.height);
        }

        const inner = new St.BoxLayout({
            style_class: 'aero7-gdm-user-wall',
            orientation: Clutter.Orientation.VERTICAL,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
            style: `spacing: ${Math.round(28 * (m.density / 1.25))}px; margin-bottom: ${Math.round(m.monitor.height * 0.10)}px;`,
        });

        const tileButtons = [];
        const maxPerRow = 5;
        for (let offset = 0; offset < tileSpecs.length; offset += maxPerRow) {
            const slice = tileSpecs.slice(offset, offset + maxPerRow);
            const row = new St.BoxLayout({
                style_class: 'aero7-gdm-user-row',
                orientation: Clutter.Orientation.HORIZONTAL,
                x_align: Clutter.ActorAlign.CENTER,
                clip_to_allocation: false,
                style: `spacing: ${m.tileSpacing}px;`,
            });

            for (const spec of slice) {
                const isOtherTile = spec.kind === 'other';
                const tileBox = new St.BoxLayout({
                    orientation: Clutter.Orientation.VERTICAL,
                    x_align: Clutter.ActorAlign.CENTER,
                    clip_to_allocation: false,
                    style: `spacing: ${Math.round(10 * (m.density / 1.25))}px;`,
                });

                const avatarWrap = this._buildFramedAvatarWidget(spec.user, {
                    size: m.tileCanvas,
                    visSize: m.tileVisSize,
                    frameOffX: m.tileFrameOffX,
                    frameOffY: m.tileFrameOffY,
                    cutoutX: m.tileCutoutX,
                    cutoutY: m.tileCutoutY,
                    cutoutSize: m.tileCutoutSize,
                    variant: 'tile',
                    state: 'normal',
                    empty: isOtherTile,
                });
                tileBox.add_child(avatarWrap);

                const nameLabel = new St.Label({
                    style_class: 'aero7-gdm-tile-username',
                    text: isOtherTile ? this._t('otherUser') : this._resolveUserDisplayName(spec.user),
                    x_align: Clutter.ActorAlign.CENTER,
                    style: [
                        `font-size: ${m.tileLabelFont}px;`,
                        `max-width: ${Math.round(136 * (m.density / 1.25))}px;`,
                        'font-weight: 400;',
                        'color: #FFFFFF;',
                        'text-shadow: 0 2px 6px rgba(0, 8, 22, 0.94);',
                    ].join(' '),
                });
                nameLabel.clutter_text?.set_ellipsize?.(Pango.EllipsizeMode.END);
                tileBox.add_child(nameLabel);

                const tileBtn = new St.Button({
                    style_class: isOtherTile ? 'aero7-gdm-user-tile aero7-gdm-other-user-tile' : 'aero7-gdm-user-tile',
                    reactive: true,
                    can_focus: true,
                    track_hover: true,
                    clip_to_allocation: false,
                    child: tileBox,
                    style: 'padding: 12px 16px; border: none; background-color: transparent; background-gradient-direction: none;',
                });

                const state = { pressed: false };
                const syncTile = () => {
                    if (tileBtn.is_finalized?.())
                        return;
                    const st = state.pressed
                        ? 'active'
                        : (tileBtn.hover ? 'hover' : (tileBtn.has_key_focus?.() ? 'selected' : 'normal'));
                    avatarWrap._setFrameState?.(st);
                };

                const onActivate = () => {
                    if (isOtherTile)
                        this._activateGdmOtherUserTile(dialog);
                    else
                        this._activateGdmUserTile(dialog, spec.user, spec.stockItem);
                };

                tileBtn.connect('notify::hover', () => syncTile());
                tileBtn.connect('key-focus-in', () => syncTile());
                tileBtn.connect('key-focus-out', () => syncTile());
                tileBtn.connect('button-press-event', () => {
                    state.pressed = true;
                    syncTile();
                    return Clutter.EVENT_PROPAGATE;
                });
                tileBtn.connect('button-release-event', () => {
                    state.pressed = false;
                    syncTile();
                    return Clutter.EVENT_PROPAGATE;
                });
                tileBtn.connect('leave-event', () => {
                    state.pressed = false;
                    syncTile();
                    return Clutter.EVENT_PROPAGATE;
                });
                tileBtn.connect('notify::mapped', () => {
                    if (!tileBtn.mapped)
                        state.pressed = false;
                    else
                        syncTile();
                });
                tileBtn.connect('clicked', () => {
                    state.pressed = false;
                    syncTile();
                    onActivate();
                });
                tileBtn.connect('key-press-event', (_btn, event) => {
                    const sym = event.get_key_symbol();
                    const idx = tileButtons.indexOf(tileBtn);
                    if (sym === Clutter.KEY_Right && idx >= 0 && idx + 1 < tileButtons.length) {
                        tileButtons[idx + 1].grab_key_focus();
                        return Clutter.EVENT_STOP;
                    }
                    if (sym === Clutter.KEY_Left && idx > 0) {
                        tileButtons[idx - 1].grab_key_focus();
                        return Clutter.EVENT_STOP;
                    }
                    if (sym === Clutter.KEY_Return || sym === Clutter.KEY_KP_Enter || sym === Clutter.KEY_space) {
                        onActivate();
                        return Clutter.EVENT_STOP;
                    }
                    return Clutter.EVENT_PROPAGATE;
                });

                tileButtons.push(tileBtn);
                row.add_child(tileBtn);
            }
            inner.add_child(row);
        }

        wallOverlay.add_child(inner);
        parent.add_child(wallOverlay);
        this._gdmUserWall = this._trackInjected(wallOverlay);
        this._gdmTileButtons = tileButtons;
        return wallOverlay;
    }

    _syncGdmUserWallVisibility(dialog, m, styles, forceRebuild = false) {
        if (this._mode !== 'gdm' || !dialog || dialog.is_finalized?.())
            return;

        const wantWall = Boolean(
            dialog._userSelectionBox?.visible &&
            !dialog._authPrompt?.visible &&
            !dialog._disableUserList
        );

        if (wantWall) {
            const users = this._getGdmUsers(dialog);
            if (users.length === 0) {
                if (this._gdmUserWall && !this._gdmUserWall.is_finalized?.())
                    this._gdmUserWall.visible = false;
                // Keep stock GDM list/button visible while AccountsService finishes loading
                if (dialog._userList)
                    this._unhideStockActor(dialog._userList);
                if (dialog._notListedButton)
                    this._unhideStockActor(dialog._notListedButton);
                return;
            }

            // Win7 single-user cold-boot / logout convenience: land directly on the default user's
            // password prompt with a crisp "Switch User" ("切换用户") button below.
            // If the user explicitly clicked "Switch User" (or came from a locked session where user is already logged in),
            // stay on the horizontal tile wall showing [Default User] + [Other User].
            if (users.length === 1 && !this._userChoseSwitch && !this._autoSelectedSingleUser &&
                !users[0].user?.is_logged_in?.()) {
                this._autoSelectedSingleUser = true;
                if (dialog._userList)
                    this._hideStockActor(dialog._userList);
                if (dialog._notListedButton)
                    this._hideStockActor(dialog._notListedButton);
                this._scheduleIdle(() => {
                    if (this._enabled && !this._circuitTripped && this._activeDialog === dialog && !this._userChoseSwitch)
                        this._activateGdmUserTile(dialog, users[0].user, users[0].stockItem);
                });
                return;
            }

            const expectedTileCount = users.length + 1;
            if (forceRebuild || !this._gdmUserWall || this._gdmUserWall.is_finalized?.() || this._gdmTileButtons.length !== expectedTileCount)
                this._buildGdmUserWall(dialog, m, styles);

            if (this._gdmUserWall && !this._gdmUserWall.is_finalized?.()) {
                // Hide stock vertical list & Not Listed button only after our Win7 wall is ready
                if (dialog._userList)
                    this._hideStockActor(dialog._userList);
                if (dialog._notListedButton)
                    this._hideStockActor(dialog._notListedButton);

                this._gdmUserWall.remove_all_transitions();
                this._gdmUserWall.visible = true;
                this._gdmUserWall.opacity = 255;
                // Keep bottom chrome & top-left bar above wall so corner buttons stay clickable
                if (this._bottomChrome && !this._bottomChrome.is_finalized?.() &&
                    this._bottomChrome.get_parent?.() === this._gdmUserWall.get_parent?.())
                    this._bottomChrome.get_parent().set_child_above_sibling(this._bottomChrome, this._gdmUserWall);
                if (this._topLeftChrome && !this._topLeftChrome.is_finalized?.() &&
                    this._topLeftChrome.get_parent?.() === this._gdmUserWall.get_parent?.())
                    this._topLeftChrome.get_parent().set_child_above_sibling(this._topLeftChrome, this._gdmUserWall);

                this._scheduleIdle(() => {
                    if (this._gdmUserWall?.visible && this._gdmTileButtons.length > 0) {
                        const first = this._gdmTileButtons[0];
                        if (first && !first.is_finalized?.())
                            first.grab_key_focus?.();
                    }
                });
                return;
            }
        }

        if (this._gdmUserWall && !this._gdmUserWall.is_finalized?.())
            this._gdmUserWall.visible = false;
        if (dialog._userList)
            this._unhideStockActor(dialog._userList);
        if (dialog._notListedButton)
            this._unhideStockActor(dialog._notListedButton);
    }

    // === FOUR CORNERS & BOTTOM THREE-ZONE CHROME ===

    _buildBrandWatermark(m) {
        const brand = resolveBrandWatermarkPath(this._resolveLang());
        if (brand) {
            return new St.Widget({
                style_class: 'aero7-lock-brand-watermark',
                width: m.brandW,
                height: m.brandH,
                opacity: 242,
                x_align: Clutter.ActorAlign.CENTER,
                y_align: Clutter.ActorAlign.CENTER,
                reactive: false,
                style: [
                    `width: ${m.brandW}px;`,
                    `height: ${m.brandH}px;`,
                    `background-image: url("${_escapeCssUri(brand.uri)}");`,
                    'background-size: contain;',
                    'background-repeat: no-repeat;',
                ].join(' '),
            });
        }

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
            style: `font-size: ${titleFont}px; font-weight: 300; color: rgba(255, 255, 255, 0.94); text-shadow: 0 2px 10px rgba(0, 10, 26, 0.78);`,
        }));
        fallbackBox.add_child(new St.Label({
            style_class: 'aero7-lock-brand-fallback-edition',
            text: 'Glass',
            y_align: Clutter.ActorAlign.CENTER,
            style: `font-size: ${editionFont}px; font-weight: 300; color: rgba(235, 248, 255, 0.86); text-shadow: 0 2px 10px rgba(0, 10, 26, 0.74);`,
        }));
        return fallbackBox;
    }

    _buildTopLeftLanguageBar(dialog, m) {
        const parent = this._resolveOverlayParent(dialog);
        if (!parent || parent.is_finalized?.())
            return null;

        const container = new St.Widget({
            style_class: 'aero7-logon-top-left-chrome',
            layout_manager: new Clutter.BinLayout(),
            reactive: false,
            width: m.monitor.width,
            height: m.monitor.height,
        });
        try {
            container.add_constraint(new Layout.MonitorConstraint({ primary: true }));
        } catch (err) {
            _logOnce('tl-constraint', err, 'Fallback monitor positioning for top-left language bar');
            container.set_position(m.monitor.x, m.monitor.y);
            container.set_size(m.monitor.width, m.monitor.height);
        }

        const imeLabel = new St.Label({
            style_class: 'aero7-lock-ime-label',
            text: this._getCurrentInputShortCode(),
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
            style: `font-size: ${Math.max(11, m.fontBase)}px; font-weight: 700; color: #FFFFFF; text-shadow: 0 1px 2px rgba(0, 24, 62, 0.76);`,
        });
        this._imeLabel = imeLabel;

        // Win7 LogonUI pale-blue square language indicator at top-left (visible ONLY when >=2 layouts exist)
        const baseStyle = [
            `min-width: ${m.imeSize}px;`,
            `height: ${m.imeSize}px;`,
            'padding: 0 6px;',
            `margin-top: ${m.imeTop}px;`,
            `margin-left: ${m.imeLeft}px;`,
            'border-radius: 3px;',
            'border: 1px solid rgba(255, 255, 255, 0.82);',
            'background-gradient-direction: vertical;',
            'background-gradient-start: rgba(196, 228, 252, 0.78);',
            'background-gradient-end: rgba(112, 174, 228, 0.82);',
            'box-shadow: 0 1px 4px rgba(0, 14, 38, 0.36);',
        ].join(' ');

        const hoverStyle = [
            `min-width: ${m.imeSize}px;`,
            `height: ${m.imeSize}px;`,
            'padding: 0 6px;',
            `margin-top: ${m.imeTop}px;`,
            `margin-left: ${m.imeLeft}px;`,
            'border-radius: 3px;',
            'border: 1px solid #96F5FF;',
            'background-gradient-direction: vertical;',
            'background-gradient-start: rgba(218, 242, 255, 0.90);',
            'background-gradient-end: rgba(120, 196, 246, 0.90);',
            'box-shadow: 0 0 8px rgba(71, 220, 255, 0.84);',
        ].join(' ');

        const imeBtn = new St.Button({
            style_class: 'aero7-lock-ime-btn',
            accessible_name: this._t('inputLanguage'),
            reactive: true,
            can_focus: true,
            track_hover: true,
            x_align: Clutter.ActorAlign.START,
            y_align: Clutter.ActorAlign.START,
            child: imeLabel,
            style: baseStyle,
            visible: this._getOrderedInputSources().length >= 2,
        });
        imeBtn.connect('notify::hover', () => {
            if (!imeBtn.is_finalized?.())
                imeBtn.set_style((imeBtn.hover || this._activePopupKind === 'ime') ? hoverStyle : baseStyle);
        });
        imeBtn.connect('clicked', () => {
            this._onImeButtonClicked(dialog, imeBtn, m);
        });

        this._imeBtn = imeBtn;
        container.add_child(imeBtn);
        parent.add_child(container);
        return this._trackInjected(container);
    }

    _getAvailableGdmSessions(dialog) {
        if (this._mode !== 'gdm')
            return [];
        try {
            const user = dialog?._user;
            if (user && user.is_loaded && user.is_logged_in?.())
                return [];
            const ids = Gdm?.get_session_ids?.() || [];
            if (ids.length <= 1)
                return [];
            return ids.map((id) => {
                const info = Gdm.get_session_name_and_description?.(id);
                const name = Array.isArray(info) ? (info[0] || id) : id;
                return { id, name };
            }).sort((a, b) => a.name.localeCompare(b.name));
        } catch (err) {
            _logOnce('gdm-sessions', err, 'Failed to query GDM session list');
            return [];
        }
    }

    _buildBottomChrome(dialog, m, styles) {
        this._connectInputSourceManager();

        const parent = this._resolveOverlayParent(dialog);
        if (!parent || parent.is_finalized?.())
            return null;

        const container = new St.Widget({
            style_class: 'aero7-lock-bottom-chrome',
            layout_manager: new Clutter.BinLayout(),
            reactive: false,
            width: m.monitor.width,
            height: m.monitor.height,
        });
        try {
            container.add_constraint(new Layout.MonitorConstraint({ primary: true }));
        } catch (err) {
            _logOnce('bottom-constraint', err, 'Fallback monitor positioning for bottom chrome');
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

        const sideMinW = m.powerMainW + m.powerArrowW + (this._mode === 'gdm' ? 46 : 0);

        // 1. Bottom-Left: Blue crystal "Ease of Access" button (48x35 @ 125%, true 9-slice Cairo PNG + OSS fallback)
        const leftZone = new St.BoxLayout({
            orientation: Clutter.Orientation.HORIZONTAL,
            y_align: Clutter.ActorAlign.END,
            x_align: Clutter.ActorAlign.START,
            style: `min-width: ${sideMinW}px;`,
        });

        const a11yState = { hover: false, active: false, menuOpen: false, focus: false };
        const a11yCanvas = new St.DrawingArea({ width: m.a11yW, height: m.a11yH });
        a11yCanvas.connect('repaint', (area) => {
            const [w, h] = area.get_surface_size();
            if (w < 16 || h < 14)
                return;
            const active = a11yState.active || a11yState.menuOpen;
            const hover = a11yState.hover || a11yState.menuOpen;
            const bgName = active
                ? 'btn-glass-pressed.png'
                : (hover ? 'btn-glass-hover.png' : (a11yState.focus ? 'btn-glass-focus.png' : 'btn-glass-normal.png'));
            const bgSurf = this._loadPngSurface(bgName) || this._loadPngSurface('btn-glass-normal.png');
            const glyphSurf = this._loadPngSurface('glyph-a11y.png');
            if (bgSurf || glyphSurf) {
                if (bgSurf && glyphSurf) {
                    const cr = area.get_context();
                    cr.setOperator(Cairo.Operator.CLEAR);
                    cr.paint();
                    cr.setOperator(Cairo.Operator.OVER);
                    this._drawNineSliceSurface(cr, bgSurf, w, h, { left: 5, right: 5, top: 5, bottom: 5 });
                    const gSize = Math.round(24 * (m.density / 1.25));
                    this._drawCenteredSurface(cr, glyphSurf, w, h, gSize, gSize, 0, active ? 0.5 : 0);
                    cr.$dispose();
                    return;
                }
            }
            this._paintEaseOfAccessButton(area, a11yState, !bgSurf, !glyphSurf);
        });

        const buildA11yStyle = () => {
            const lit = a11yState.hover || a11yState.menuOpen || a11yState.focus;
            const parts = [
                'padding: 0;',
                'border: none;',
                'border-radius: 3px;',
                'background-color: transparent;',
                'background-gradient-direction: none;',
            ];
            parts.push(lit
                ? 'box-shadow: 0 0 8px rgba(71, 220, 255, 0.78);'
                : 'box-shadow: none;');
            return parts.join(' ');
        };

        const a11yBtn = new St.Button({
            style_class: 'aero7-lock-a11y-btn',
            accessible_name: this._t('easeOfAccess'),
            reactive: true,
            can_focus: true,
            track_hover: true,
            width: m.a11yW,
            height: m.a11yH,
            child: a11yCanvas,
            style: buildA11yStyle(),
        });
        a11yBtn._aeroState = a11yState;
        a11yBtn._aeroSync = () => {
            if (a11yBtn.is_finalized?.())
                return;
            a11yBtn.set_style(buildA11yStyle());
            a11yCanvas.queue_repaint();
        };
        a11yBtn.connect('notify::hover', () => {
            a11yState.hover = Boolean(a11yBtn.hover);
            a11yBtn._aeroSync();
        });
        a11yBtn.connect('key-focus-in', () => {
            a11yState.focus = true;
            a11yBtn._aeroSync();
        });
        a11yBtn.connect('key-focus-out', () => {
            a11yState.focus = false;
            a11yBtn._aeroSync();
        });
        a11yBtn.connect('button-press-event', () => {
            a11yState.active = true;
            a11yBtn._aeroSync();
            return Clutter.EVENT_PROPAGATE;
        });
        a11yBtn.connect('button-release-event', () => {
            a11yState.active = false;
            a11yBtn._aeroSync();
            return Clutter.EVENT_PROPAGATE;
        });
        a11yBtn.connect('leave-event', () => {
            a11yState.active = false;
            a11yBtn._aeroSync();
            return Clutter.EVENT_PROPAGATE;
        });
        a11yBtn.connect('clicked', () => {
            a11yState.active = false;
            a11yBtn._aeroSync();
            this._toggleA11yMenu(dialog, a11yBtn, m);
        });
        this._a11yBtn = a11yBtn;
        leftZone.add_child(a11yBtn);
        bar.add_child(leftZone);

        // 2. Bottom-Center: Localized White Brand Watermark (438x63 @ 125%)
        const centerZone = new St.BoxLayout({
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.END,
            style: `margin-bottom: ${Math.max(0, m.brandPadBottom - m.edgePadBottom)}px;`,
        });
        centerZone.add_child(this._buildBrandWatermark(m));
        bar.add_child(centerZone);

        // 3. Bottom-Right: [GDM subtle Session selector] + Ruby Power Split Button (`⏻ | ▴`, 48+25=73x35 @ 125%)
        const rightZone = new St.BoxLayout({
            orientation: Clutter.Orientation.HORIZONTAL,
            x_align: Clutter.ActorAlign.END,
            y_align: Clutter.ActorAlign.END,
            style: `min-width: ${sideMinW}px; spacing: 10px;`,
        });

        if (this._mode === 'gdm') {
            const sessions = this._getAvailableGdmSessions(dialog);
            const sessionIcon = new St.Icon({
                icon_name: 'emblem-system-symbolic',
                icon_size: Math.round(16 * (m.density / 1.25)),
                style: 'color: rgba(255, 255, 255, 0.90);',
            });
            const sessionBtn = new St.Button({
                style_class: 'aero7-gdm-session-btn',
                accessible_name: this._t('sessionTitle'),
                reactive: true,
                can_focus: true,
                track_hover: true,
                width: m.powerH,
                height: m.powerH,
                child: sessionIcon,
                visible: sessions.length > 1,
                style: `${styles.capsuleNormalStyle} padding: 0;`,
            });
            sessionBtn.connect('notify::hover', () => {
                if (!sessionBtn.is_finalized?.())
                    sessionBtn.set_style(`${(sessionBtn.hover || this._activePopupKind === 'session') ? styles.capsuleHoverStyle : styles.capsuleNormalStyle} padding: 0;`);
            });
            sessionBtn.connect('clicked', () => {
                this._toggleSessionMenu(dialog, sessionBtn, m);
            });
            this._sessionBtn = sessionBtn;
            rightZone.add_child(sessionBtn);
        }

        const powerSplitWrap = new St.BoxLayout({
            style_class: 'aero7-lock-power-split',
            orientation: Clutter.Orientation.HORIZONTAL,
            style: 'spacing: 0px; border: none; background-color: transparent; background-gradient-direction: none; box-shadow: none;',
        });

        const makePowerSeg = (isArrowCap, segW) => {
            const segState = { hover: false, active: false, menuOpen: false, focus: false };
            const spPrefix = isArrowCap ? 'power-arrow' : 'power-main';
            const glyphName = isArrowCap ? 'glyph-chevron-up.png' : 'glyph-power.png';

            const canvas = new St.DrawingArea({ width: segW, height: m.powerH });
            canvas.connect('repaint', (area) => {
                const [w, h] = area.get_surface_size();
                if (w < 12 || h < 14)
                    return;
                const active = segState.active || segState.menuOpen;
                const hover = segState.hover || segState.menuOpen;
                const bgName = active
                    ? `${spPrefix}-pressed.png`
                    : (hover ? `${spPrefix}-hover.png` : (segState.focus ? `${spPrefix}-focus.png` : `${spPrefix}-normal.png`));
                const bgSurf = this._loadPngSurface(bgName) || this._loadPngSurface(`${spPrefix}-normal.png`);
                const glyphSurf = this._loadPngSurface(glyphName);

                if (bgSurf && glyphSurf) {
                    const cr = area.get_context();
                    cr.setOperator(Cairo.Operator.CLEAR);
                    cr.paint();
                    cr.setOperator(Cairo.Operator.OVER);
                    // True 9-slice preserving crisp outer rounded corners & sharp 1px inner split seam
                    const margins = isArrowCap
                        ? { left: 2, right: 5, top: 4, bottom: 4 }
                        : { left: 5, right: 2, top: 4, bottom: 4 };
                    this._drawNineSliceSurface(cr, bgSurf, w, h, margins);
                    const gw = isArrowCap ? Math.round(9 * (m.density / 1.25)) : Math.round(24 * (m.density / 1.25));
                    const gh = isArrowCap ? Math.round(6 * (m.density / 1.25)) : Math.round(24 * (m.density / 1.25));
                    this._drawCenteredSurface(cr, glyphSurf, w, h, gw, gh, 0, active ? 0.5 : 0);
                    cr.$dispose();
                    return;
                }
                this._paintPowerSplitSegment(area, isArrowCap, segState, !bgSurf, !glyphSurf);
            });

            const buildSegStyle = () => {
                const lit = segState.hover || segState.menuOpen || segState.focus;
                const parts = [
                    'padding: 0;',
                    'margin: 0;',
                    'border: none;',
                    `border-radius: ${isArrowCap ? '0px 3px 3px 0px' : '3px 0px 0px 3px'};`,
                    'background-color: transparent;',
                    'background-gradient-direction: none;',
                ];
                parts.push(lit
                    ? 'box-shadow: 0 0 8px rgba(255, 84, 72, 0.72);'
                    : 'box-shadow: none;');
                return parts.join(' ');
            };

            const segBtn = new St.Button({
                style_class: isArrowCap ? 'aero7-lock-power-arrow-btn' : 'aero7-lock-power-main-btn',
                accessible_name: isArrowCap ? this._t('powerTitle') : this._t('shutdown'),
                reactive: true,
                can_focus: true,
                track_hover: true,
                width: segW,
                height: m.powerH,
                child: canvas,
                style: buildSegStyle(),
            });
            segBtn._aeroState = segState;
            segBtn._aeroSync = () => {
                if (segBtn.is_finalized?.())
                    return;
                segBtn.set_style(buildSegStyle());
                canvas.queue_repaint();
            };

            segBtn.connect('notify::hover', () => {
                segState.hover = Boolean(segBtn.hover);
                segBtn._aeroSync();
            });
            segBtn.connect('key-focus-in', () => {
                segState.focus = true;
                segBtn._aeroSync();
            });
            segBtn.connect('key-focus-out', () => {
                segState.focus = false;
                segBtn._aeroSync();
            });
            segBtn.connect('button-press-event', () => {
                segState.active = true;
                segBtn._aeroSync();
                return Clutter.EVENT_PROPAGATE;
            });
            segBtn.connect('button-release-event', () => {
                segState.active = false;
                segBtn._aeroSync();
                return Clutter.EVENT_PROPAGATE;
            });
            segBtn.connect('leave-event', () => {
                segState.active = false;
                segBtn._aeroSync();
                return Clutter.EVENT_PROPAGATE;
            });
            segBtn.connect('clicked', () => {
                segState.active = false;
                segBtn._aeroSync();
                if (isArrowCap) {
                    // Right wing `▴`: open classic Win32 #F0F0F0 power menu upward
                    this._togglePowerMenu(dialog, powerSplitWrap, m);
                } else {
                    // Main ruby segment: execute default power action (Shut down)
                    this._closeActivePopup();
                    this._invokePowerAction('shutdown');
                }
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
        parent.add_child(container);
        return this._trackInjected(container);
    }

    // === INPUT SOURCE MANAGER (TOP-LEFT LANGUAGE BAR) ===

    _connectInputSourceManager() {
        if (this._ism)
            return;
        try {
            this._ism = InputSourceManager.getInputSourceManager();
        } catch (err) {
            _logOnce('ism-get', err, 'InputSourceManager unavailable');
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
        this._disconnectList(this._ismSignals);
        this._ism = null;
    }

    _getOrderedInputSources() {
        if (!this._ism || !this._ism.inputSources)
            return [];
        try {
            return Object.values(this._ism.inputSources)
                .filter(Boolean)
                .sort((a, b) => (a.index ?? 0) - (b.index ?? 0));
        } catch (err) {
            _logOnce('ism-list', err, 'Failed to enumerate input sources');
            return [];
        }
    }

    _getCurrentInputShortCode() {
        const sources = this._getOrderedInputSources();
        const cur = this._ism?.currentSource || sources[0] || null;
        return _resolveInputShortCode(cur);
    }

    _updateImeIndicator() {
        const sources = this._getOrderedInputSources();
        if (this._imeBtn && !this._imeBtn.is_finalized?.())
            this._imeBtn.visible = sources.length >= 2;
        if (this._imeLabel && !this._imeLabel.is_finalized?.()) {
            try {
                this._imeLabel.set_text(this._getCurrentInputShortCode());
            } catch (err) {
                _logOnce('ime-label', err, 'Failed to update IME short code label');
            }
        }
    }

    _onImeButtonClicked(dialog, anchor, m) {
        const sources = this._getOrderedInputSources();
        if (sources.length <= 1)
            return;
        if (sources.length === 2) {
            const cur = this._ism?.currentSource;
            const next = sources.find((s) => s !== cur) || sources[0];
            try {
                next?.activate?.(true);
            } catch (err) {
                _logOnce('ime-toggle', err, 'Failed to switch keyboard layout');
            }
            this._updateImeIndicator();
            return;
        }
        this._toggleImeMenu(dialog, anchor, m, sources);
    }

    // === CLASSIC WIN32 #F0F0F0 POPUP MENUS (A11Y / POWER / IME / SESSION) ===

    _syncCornerMenuButtonStates() {
        const updateBtn = (btn, open) => {
            if (!btn || btn.is_finalized?.() || !btn._aeroState)
                return;
            btn._aeroState.menuOpen = open;
            btn._aeroSync?.();
        };
        updateBtn(this._a11yBtn, this._activePopupKind === 'a11y');
        updateBtn(this._powerMainBtn, false);
        updateBtn(this._powerArrowBtn, this._activePopupKind === 'power');
    }

    _closeActivePopup() {
        this._activePopupKind = null;
        if (this._popupStageKeyId) {
            try {
                global.stage?.disconnect?.(this._popupStageKeyId);
            } catch (err) {
                _logOnce('popup-esc-disc', err, 'Failed to disconnect popup Escape handler');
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
            } catch (err) {
                _logOnce('popup-destroy', err, 'Failed to destroy popup actor');
            }
        }
        this._popupMenu = null;
        this._popupBackdrop = null;
        this._syncCornerMenuButtonStates();
    }

    /**
     * Render authentic Windows 7 Win32 light silver-gray (`#F0F0F0`) popup menu with
     * `#979797` outer border, inner `#FFFFFF` bevel, classic 28px left icon gutter +
     * vertical double-etched divider (`#E2E3E3` / `#FFFFFF`), compact Win32 row metrics,
     * and Win7 Aero pale-blue `#F2F8FF -> #D9ECFF` + `#A8D2FD` hover highlight.
     */
    _openWin32PopupMenu(dialog, kind, anchor, m, { titleText = null, items = [], alignRight = false, openDownward = false } = {}) {
        if (this._activePopupKind === kind) {
            this._closeActivePopup();
            return;
        }
        this._closeActivePopup();

        const parent = this._resolveOverlayParent(dialog);
        if (!parent || parent.is_finalized?.())
            return;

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
        parent.add_child(backdrop);
        this._popupBackdrop = this._trackInjected(backdrop);

        const gutterW = Math.round(28 * (m.density / 1.25));
        const menuMinW = Math.round((kind === 'power' ? 148 : 176) * (m.density / 1.25));
        const rowFont = Math.max(12, Math.round(13 * (m.density / 1.25)));

        const menu = new St.Widget({
            style_class: 'aero7-lock-popup-menu aero7-win32-logon-menu',
            layout_manager: new Clutter.BinLayout(),
            reactive: true,
            style: [
                'background-color: #F0F0F0;',
                'background-gradient-direction: none;',
                'border: 1px solid #979797;',
                'border-radius: 0px;',
                'padding: 2px;',
                `min-width: ${menuMinW}px;`,
                'box-shadow: 2px 2px 5px rgba(0, 0, 0, 0.36);',
            ].join(' '),
        });

        // Layer 0: Authentic Win32 menu inner white highlight + left icon gutter etched groove (#E2E3E3 | #FFFFFF)
        const chromeCanvas = new St.DrawingArea({
            x_expand: true,
            y_expand: true,
            reactive: false,
        });
        chromeCanvas.connect('repaint', (area) => {
            const [w, h] = area.get_surface_size();
            if (w < 10 || h < 10)
                return;
            const cr = area.get_context();
            cr.setSourceRGB(0.941, 0.941, 0.941); // #F0F0F0
            cr.rectangle(0, 0, w, h);
            cr.fill();

            // Crisp 1px inner white bevel inside #979797 border
            cr.setSourceRGB(0.98, 0.98, 0.98);
            cr.setLineWidth(1.0);
            cr.rectangle(0.5, 0.5, w - 1, h - 1);
            cr.stroke();

            // Vertical double-etched gutter groove (Win7 Aero menu signature)
            const gx = gutterW + 0.5;
            cr.setSourceRGB(0.886, 0.890, 0.890); // #E2E3E3
            cr.moveTo(gx, 2);
            cr.lineTo(gx, h - 2);
            cr.stroke();

            cr.setSourceRGB(1.0, 1.0, 1.0); // #FFFFFF
            cr.moveTo(gx + 1.0, 2);
            cr.lineTo(gx + 1.0, h - 2);
            cr.stroke();

            cr.$dispose();
        });
        menu.add_child(chromeCanvas);

        const listBox = new St.BoxLayout({
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
            style: 'spacing: 0px; padding: 1px;',
        });

        if (titleText) {
            listBox.add_child(new St.Label({
                style_class: 'aero7-lock-popup-header',
                text: titleText,
                style: [
                    `font-size: ${Math.max(11, rowFont - 1)}px;`,
                    'font-weight: 600;',
                    'color: #003399;',
                    `padding: 4px 12px 5px ${gutterW + 8}px;`,
                    'border-bottom: 1px solid #E0E0E0;',
                    'margin-bottom: 2px;',
                ].join(' '),
            }));
        }

        const itemNormalStyle = [
            'padding: 3px 22px 3px 0px;',
            'border-radius: 2px;',
            'border: 1px solid transparent;',
            'background-color: transparent;',
            'background-gradient-direction: none;',
            'box-shadow: none;',
        ].join(' ');

        const itemHoverStyle = [
            'padding: 3px 22px 3px 0px;',
            'border-radius: 2px;',
            'border: 1px solid #A8D2FD;',
            'background-gradient-direction: vertical;',
            'background-gradient-start: #F2F8FF;',
            'background-gradient-end: #D9ECFF;',
            'box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.85);',
        ].join(' ');

        for (const item of items) {
            if (item.sep) {
                const sepBox = new St.BoxLayout({
                    orientation: Clutter.Orientation.VERTICAL,
                    x_expand: true,
                    style: `margin: 3px 2px 3px ${gutterW + 4}px;`,
                });
                sepBox.add_child(new St.Widget({ x_expand: true, style: 'height: 1px; background-color: #E0E0E0;' }));
                sepBox.add_child(new St.Widget({ x_expand: true, style: 'height: 1px; background-color: #FFFFFF;' }));
                listBox.add_child(sepBox);
                continue;
            }

            const row = new St.BoxLayout({
                orientation: Clutter.Orientation.HORIZONTAL,
                x_expand: true,
                style: 'spacing: 0px;',
            });

            // Left Win32 icon/checkmark gutter column
            const gutterCell = new St.Label({
                text: (item.checkable && item.checked) ? '✓' : ' ',
                x_align: Clutter.ActorAlign.CENTER,
                y_align: Clutter.ActorAlign.CENTER,
                style: `width: ${gutterW}px; font-size: ${rowFont}px; font-weight: 700; color: #0C3B75;`,
            });
            row.add_child(gutterCell);

            const textLbl = new St.Label({
                text: item.label,
                x_expand: true,
                x_align: Clutter.ActorAlign.START,
                y_align: Clutter.ActorAlign.CENTER,
                style: [
                    `font-size: ${rowFont}px;`,
                    'font-weight: 400;',
                    'color: #000000;',
                    'padding-left: 8px;',
                    'text-shadow: none;',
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
                    btn.set_style((btn.hover || btn.has_key_focus?.()) ? itemHoverStyle : itemNormalStyle);
            });
            btn.connect('key-focus-in', () => {
                if (!btn.is_finalized?.())
                    btn.set_style(itemHoverStyle);
            });
            btn.connect('key-focus-out', () => {
                if (!btn.is_finalized?.())
                    btn.set_style(itemNormalStyle);
            });
            btn.connect('clicked', () => {
                if (!item.keepOpen)
                    this._closeActivePopup();
                try {
                    item.onClick?.();
                } catch (err) {
                    _logOnce(`menu-item:${kind}`, err, `Menu action failed (${kind})`);
                }
            });
            listBox.add_child(btn);
        }

        menu.add_child(listBox);
        parent.add_child(menu);
        this._popupMenu = this._trackInjected(menu);
        this._activePopupKind = kind;
        this._syncCornerMenuButtonStates();

        const mon = m.monitor;
        const [ax, ay] = anchor.get_transformed_position();
        const [aw, ah] = anchor.get_transformed_size();
        const [, natW] = menu.get_preferred_width(-1);
        const [, natH] = menu.get_preferred_height(-1);
        const menuW = Math.max(menuMinW, Math.ceil(natW));
        const menuH = Math.ceil(natH);

        let px = alignRight ? Math.round(ax + aw - menuW) : Math.round(ax);
        let py = openDownward ? Math.round(ay + ah + 2) : Math.round(ay - menuH - 2);
        px = _clamp(px, mon.x + 8, Math.max(mon.x + 8, mon.x + mon.width - menuW - 8));
        py = _clamp(py, mon.y + 8, Math.max(mon.y + 8, mon.y + mon.height - menuH - 8));
        menu.set_position(px, py);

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
            } catch (err) {
                _logOnce(`a11y-get:${key}`, err, `Failed to read a11y key ${key}`);
                return false;
            }
        };
        const toggleBool = (gs, key) => {
            try {
                if (gs)
                    gs.set_boolean(key, !gs.get_boolean(key));
            } catch (err) {
                _logOnce(`a11y-set:${key}`, err, `Failed to toggle a11y key ${key}`);
            }
        };
        const isLargeText = () => {
            try {
                return Number(desktopIfaceGSettings?.get_double('text-scaling-factor') ?? 1.0) >= 1.2;
            } catch (err) {
                _logOnce('a11y-text-get', err, 'Failed to read text-scaling-factor');
                return false;
            }
        };
        const toggleLargeText = () => {
            try {
                if (desktopIfaceGSettings)
                    desktopIfaceGSettings.set_double('text-scaling-factor', isLargeText() ? 1.0 : 1.25);
            } catch (err) {
                _logOnce('a11y-text-set', err, 'Failed to toggle text-scaling-factor');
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

        this._openWin32PopupMenu(dialog, 'a11y', anchor, m, {
            titleText: this._t('easeOfAccess'),
            items,
            alignRight: false,
            openDownward: false,
        });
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
        } catch (err) {
            _logOnce(`logind:${methodName}`, err, `logind ${methodName} DBus call failed`);
        }
    }

    _invokePowerAction(action) {
        const sysActions = SystemActions.getDefault();
        try {
            sysActions?.forceUpdate?.();
        } catch (err) {
            _logOnce('sysactions-update', err, 'SystemActions.forceUpdate failed');
        }

        try {
            if (action === 'logout') {
                if (sysActions && typeof sysActions.activateLogout === 'function' && sysActions.can_logout !== false) {
                    sysActions.activateLogout();
                    return;
                }
                Gio.DBus.session.call(
                    'org.gnome.SessionManager',
                    '/org/gnome/SessionManager',
                    'org.gnome.SessionManager',
                    'Logout',
                    new GLib.Variant('(u)', [1]),
                    null,
                    Gio.DBusCallFlags.NONE,
                    3000,
                    null,
                    null
                );
                return;
            }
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
        } catch (err) {
            _logOnce(`power:${action}`, err, `Power action ${action} via SystemActions failed, trying logind`);
            if (action === 'restart')
                this._callLogindPower('Reboot');
            else if (action === 'sleep')
                this._callLogindPower('Suspend');
            else if (action === 'shutdown')
                this._callLogindPower('PowerOff');
        }
    }

    _togglePowerMenu(dialog, anchor, m) {
        // Authentic Windows 7 LogonUI / Lock Screen power chevron dropdown items
        const items = [
            {
                label: this._t('restart'),
                onClick: () => this._invokePowerAction('restart'),
            },
            {
                label: this._t('sleep'),
                onClick: () => this._invokePowerAction('sleep'),
            },
            {
                label: this._t('shutdown'),
                onClick: () => this._invokePowerAction('shutdown'),
            },
        ];

        this._openWin32PopupMenu(dialog, 'power', anchor, m, {
            titleText: null,
            items,
            alignRight: true,
            openDownward: false,
        });
    }

    _toggleImeMenu(dialog, anchor, m, sources) {
        const cur = this._ism?.currentSource || null;
        const items = sources.map((src) => ({
            label: `${_resolveInputShortCode(src)}  -  ${src.displayName || src.id || ''}`,
            checkable: true,
            checked: src === cur,
            onClick: () => {
                try {
                    src.activate?.(true);
                } catch (err) {
                    _logOnce('ime-activate', err, 'Failed to activate selected input source');
                }
                this._updateImeIndicator();
            },
        }));
        this._openWin32PopupMenu(dialog, 'ime', anchor, m, {
            titleText: this._t('inputLanguage'),
            items,
            alignRight: false,
            openDownward: true,
        });
    }

    _toggleSessionMenu(dialog, anchor, m) {
        const sessions = this._getAvailableGdmSessions(dialog);
        if (sessions.length === 0)
            return;

        let activeSessionId = null;
        try {
            const activeItem = dialog?._authMenuButton?.getActiveItem?.({ sectionName: 'Session Type' });
            activeSessionId = activeItem?.id || null;
        } catch (err) {
            _logOnce('session-active', err, 'Failed to query active GDM session');
        }

        const items = sessions.map((s) => ({
            label: s.name,
            checkable: true,
            checked: s.id === activeSessionId,
            onClick: () => {
                try {
                    dialog?._greeter?.call_select_session_sync?.(s.id, null);
                    dialog?._authMenuButton?.setActiveItem?.({ sectionName: 'Session Type', id: s.id });
                } catch (err) {
                    _logOnce(`select-session:${s.id}`, err, `Failed to select GDM session ${s.id}`);
                }
            },
        }));

        this._openWin32PopupMenu(dialog, 'session', anchor, m, {
            titleText: this._t('sessionTitle'),
            items,
            alignRight: true,
            openDownward: false,
        });
    }

    // === DIALOG WATCHING & ORCHESTRATION ===

    _watchDialog(dialog) {
        this._disconnectList(this._dialogSignals);
        this._activeDialog = dialog;
        this._overlayParent = this._resolveOverlayParent(dialog);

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
            // GDM LoginDialog dynamic transitions (user list <-> auth prompt)
            if (dialog._userSelectionBox)
                this._sub(this._dialogSignals, dialog._userSelectionBox, 'notify::visible', scheduleRefresh);
            if (dialog._authPrompt) {
                this._sub(this._dialogSignals, dialog._authPrompt, 'notify::visible', () => {
                    scheduleRefresh();
                    if (this._sessionBtn && !this._sessionBtn.is_finalized?.()) {
                        const sessions = this._getAvailableGdmSessions(dialog);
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

        // Keep top lock/login panel hidden even if GNOME toggles it during prompt switch
        if (Main.panel) {
            this._sub(this._dialogSignals, Main.panel, 'notify::visible', () => {
                if (this._enabled && !this._circuitTripped && this._activeDialog && Main.panel?.visible)
                    Main.panel.visible = false;
            });
        }
    }

    _resolveActiveDialog() {
        const shield = Main.screenShield;
        if (!shield)
            return null;

        if (this._mode === 'gdm') {
            if (Main.sessionMode?.currentMode !== 'gdm')
                return null;
            const dialog = shield._dialog;
            if (!dialog || dialog.is_finalized?.())
                return null;
            return dialog;
        }

        if (!shield.active)
            return null;
        const dialog = shield._dialog;
        if (!dialog || dialog.is_finalized?.())
            return null;
        return dialog;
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

            this._currentStyles = styles;
            this._lastScaleKey = m.key;

            // 1. Crisp multi-monitor aurora wallpaper + zero dark blur + hidden top panel
            this._applyCrispAuroraBackground(dialog, needRebuild);
            this._hideTopPanel();

            // 2. Dialog root styling & stock corner control suppression
            this._applyActorStyle(dialog, this._mode === 'gdm' ? GDM_DIALOG_CLASS : DIALOG_CLASS, null);
            if (dialog._otherUserButton)
                this._hideStockActor(dialog._otherUserButton);
            if (dialog._switchUserButton)
                this._hideStockActor(dialog._switchUserButton);
            if (dialog._bottomButtonGroup)
                this._hideStockActor(dialog._bottomButtonGroup);

            if (this._mode === 'unlock-dialog') {
                // Immediately cancel GNOME 49 pre-clock curtain -> land directly on Win7 password prompt
                this._bypassClockCurtain(dialog);
                if (dialog._promptBox && dialog._promptBox !== dialog)
                    this._applyActorStyle(dialog._promptBox, FLOATING_PROMPT_CLASS, styles.floatingPromptStyle);
            } else {
                // GDM: hide stock logoBin (replaced by localized Win7 bottom-center watermark)
                if (dialog._logoBin)
                    this._hideStockActor(dialog._logoBin);
            }

            // 3. Dress AuthPrompt (shared 238x238 pillow avatar + password row + spinner + error view)
            const authPrompt = dialog._authPrompt || dialog._promptBox?._authPrompt || null;
            if (authPrompt && authPrompt !== dialog)
                this._dressAuthPrompt(dialog, authPrompt, m, styles, needRebuild);

            // 4. Four corners & bottom 3-zone Win7 chrome
            if (needRebuild) {
                this._destroyCornerChrome();
            }
            if (!this._bottomChrome || this._bottomChrome.is_finalized?.())
                this._bottomChrome = this._buildBottomChrome(dialog, m, styles);
            if (!this._topLeftChrome || this._topLeftChrome.is_finalized?.())
                this._topLeftChrome = this._buildTopLeftLanguageBar(dialog, m);
            this._updateImeIndicator();

            // 5. GDM horizontal centered pillow user tile wall
            if (this._mode === 'gdm') {
                this._syncGdmUserWallVisibility(dialog, m, styles, needRebuild);
                if (this._sessionBtn && !this._sessionBtn.is_finalized?.()) {
                    const sessions = this._getAvailableGdmSessions(dialog);
                    this._sessionBtn.visible = Boolean(dialog._authPrompt?.visible && sessions.length > 1);
                }
            }
        } catch (err) {
            this._tripCircuitBreaker(err, '_applyIfActive');
        }
    }

    _destroyCornerChrome() {
        this._closeActivePopup();
        for (const actor of [this._bottomChrome, this._topLeftChrome]) {
            if (!actor)
                continue;
            this._injectedActors.delete(actor);
            try {
                if (!actor.is_finalized?.())
                    actor.destroy();
            } catch (err) {
                _logOnce('destroy-chrome', err, 'Failed to destroy corner chrome');
            }
        }
        this._bottomChrome = null;
        this._topLeftChrome = null;
        this._a11yBtn = null;
        this._sessionBtn = null;
        this._imeBtn = null;
        this._imeLabel = null;
        this._powerMainBtn = null;
        this._powerArrowBtn = null;
    }

    _removeAllInjectedActors() {
        this._closeActivePopup();
        this._destroyGdmUserWall();
        this._removeAuthPromptInjections();
        this._destroyCornerChrome();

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
        this._disconnectInputSourceManager();
        this._removeAllInjectedActors();
        this._restorePasswordPeekIcons();
        this._restoreTopPanel();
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
        this._lastScaleKey = '';
        this._renderedIdentityKey = '';
        this._switchingUser = false;
        this._gdmOtherUserMode = false;
        this._userChoseSwitch = false;
        this._autoSelectedSingleUser = false;
        this._pendingOtherUserPassword = null;
        this._pngSurfaceCache.clear();
    }

    destroy() {
        this._enabled = false;
        this._disconnectList(this._signals);
        this._restoreAll();
    }
}

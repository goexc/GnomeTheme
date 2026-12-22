// Aero7 Glass - LogonUI Constants, 96-DPI Metrics, i18n, Asset Resolution & Unified IME Badges
// Zero desktop-manager & zero user-GSettings-schema dependency: runs in both `unlock-dialog` and `gdm`.

import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

export const DIALOG_CLASS = 'aero7-unlock-dialog';
export const GDM_DIALOG_CLASS = 'aero7-gdm-dialog';
export const FLOATING_PROMPT_CLASS = 'aero7-lock-floating-prompt';
export const PANEL_HIDDEN_CLASS = 'aero7-lock-panel-hidden';

export const SYSTEM_LOGON_DIR = '/usr/share/aero7-glass/logon';
export const SYSTEM_BG_DIR = '/usr/share/backgrounds/aero7-glass';
export const SYSTEM_LOGON_WALLPAPER = `${SYSTEM_BG_DIR}/aero7-logon.png`;
export const SYSTEM_BRAND_WATERMARK = `${SYSTEM_BG_DIR}/aero7-logon-brand.png`;
export const SYSTEM_BRAND_WATERMARK_ZH = `${SYSTEM_BG_DIR}/aero7-logon-brand-zh.png`;

// Mirrors GNOME Shell AuthPromptStatus enum values (gdm/authPrompt.js)
export const AUTH_STATUS = {
    NOT_VERIFYING: 0,
    VERIFYING: 1,
    VERIFICATION_FAILED: 2,
    VERIFICATION_SUCCEEDED: 3,
    VERIFICATION_CANCELLED: 4,
    VERIFICATION_IN_PROGRESS: 5,
};

// Mirrors GNOME Shell ResetType enum values (gdm/authPrompt.js)
export const RESET_TYPE = {
    PROVIDE_USERNAME: 0,
    DONT_PROVIDE_USERNAME: 1,
    REUSE_USERNAME: 2,
};

// Authentic Windows 7 authui.dll UIFILE #12400 sprite filename catalog
export const LOGON_SPRITE_IDS = {
    avatarFrame125: 'avatar-frame-125.png',
    avatarFrame100: 'avatar-frame-100.png',
    tileNormal: 'tile-frame-normal.png',
    tileHover: 'tile-frame-hover.png',
    tileSelected: 'tile-frame-selected.png',
    tileActive: 'tile-frame-active.png',
    editNormal: 'edit-normal.png',
    editHover: 'edit-hover.png',
    editFocus: 'edit-focus.png',
    editDisabled: 'edit-disabled.png',
    orbArrowNormal: 'orb-arrow-normal.png',
    orbArrowHover: 'orb-arrow-hover.png',
    orbArrowPressed: 'orb-arrow-pressed.png',
    orbArrowDisabled: 'orb-arrow-disabled.png',
    btnGlassNormal: 'btn-glass-normal.png',
    btnGlassHover: 'btn-glass-hover.png',
    btnGlassFocus: 'btn-glass-focus.png',
    btnGlassHoverFocus: 'btn-glass-hover-focus.png',
    btnGlassPressed: 'btn-glass-pressed.png',
    btnGlassDisabled: 'btn-glass-disabled.png',
    btnBlueNormal: 'btn-blue-normal.png',
    btnBlueHover: 'btn-blue-hover.png',
    btnBluePressed: 'btn-blue-pressed.png',
    btnBlueFocus: 'btn-blue-focus.png',
    btnBlueDisabled: 'btn-blue-disabled.png',
    powerMainPrefix: 'power-main',
    powerArrowPrefix: 'power-arrow',
    glyphA11y: 'glyph-a11y.png',
    glyphPower: 'glyph-power.png',
    glyphChevronUp: 'glyph-chevron-up.png',
    glyphWarning: 'glyph-warning.png',
};

// ADR-0002 Option A — 100% Win7 96-DPI logical baseline metrics (Wayland 1.25x scales physically to 2K@125%)
export const LOGON_METRICS_96DPI = {
    avatarCanvas: 190.4,
    avatarVisSize: 148.8,
    avatarCutoutSize: 125.6,
    tileCanvas: 80,
    tileSpacing: 32,
    tileLabelFont: 12.8,
    usernameFont: 19.2,
    statusFont: 10.8,
    entryWidth: 225,
    entryHeight: 25.6,
    entryFont: 11.6,
    submitGap: 4.8,
    submitW: 30.4,
    submitH: 30.4,
    switchMinW: 116,
    switchHeight: 28.8,
    switchFont: 12,
    spinnerSize: 20,
    spinnerFont: 17,
    a11yW: 35.2,
    a11yH: 28,
    powerMainW: 38.4,
    powerArrowW: 20.8,
    powerH: 28,
    imeTop: 16,
    imeLeft: 19.2,
    imeSize: 24,
    brandW: 350.4,
    brandH: 50.4,
    edgePadX: 34,
    edgePadBottom: 30,
    brandPadBottom: 20,
    fontBase: 11.2,
};

export const LOGON_COLORS = {
    defaultTintHex: '#246BB2',
    defaultGlassOpacity: 0.34,
    auroraFallbackBg: '#0B3A6E',
    menuBg: '#F0F0F0',
    menuBorder: '#979797',
    menuHoverStart: '#F2F8FF',
    menuHoverEnd: '#D9ECFF',
    menuHoverBorder: '#A8D2FD',
    titleBlue: '#003399',
    textPrimary: '#FFFFFF',
    textDark: '#000000',
    textDisabled: '#808080',
    hintText: '#6D6D6D',
};

// Unified IME badge rules aligned 1:1 with Shell tray (`trayPowerIme.js` / `resolveInputShortCode`)
export const IME_BADGE_RULES = [
    { pattern: /(chewing|bopomofo|cangjie|quick\d|zh[_-]?tw|zh[_-]?hk|traditional|繁體|繁体)/, badge: '繁' },
    { pattern: /(pinyin|libpinyin|rime|sunpinyin|wubi|shuangpin|intelligent|zh[_-]?cn|chinese|中文|拼音)/, badge: '拼' },
    { pattern: /(mozc|anthy|kkc|skk|japanese|nihongo|日本語|^ja\b|^jp\b|\+jp)/, badge: 'あ' },
    { pattern: /(hangul|korean|한국어|^ko\b|^kr\b|\+kr)/, badge: '한' },
    { pattern: /(^us$|^us\+|xkb:us|^gb$|^gb\+|xkb:gb|^en\b|english)/, badge: 'EN' },
];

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
        apply: 'Apply',
        easeOfAccess: 'Ease of Access',
        a11yDialogSubtitle: 'Select the accessibility tools you want to turn on at sign-in:',
        a11yKeyboard: 'On-Screen Keyboard',
        a11yHighContrast: 'High Contrast',
        a11yLargeText: 'Large Text',
        a11yScreenReader: 'Screen Reader',
        a11yMagnifier: 'Magnifier',
        a11yStickyKeys: 'Sticky Keys',
        a11ySlowKeys: 'Slow Keys',
        a11yBounceKeys: 'Bounce Keys',
        powerTitle: 'Shut down',
        logOff: 'Log off',
        restart: 'Restart',
        sleep: 'Sleep',
        hibernate: 'Hibernate',
        shutdown: 'Shut down',
        inputLanguage: 'Keyboard Layout',
        sessionTitle: 'Session',
        submit: 'Submit',
        capsLockTitle: 'Caps Lock is on',
        capsLockBody: 'Having Caps Lock on may cause you to enter your password incorrectly.',
        networkTitle: 'Network',
        networkConnectedWired: 'Wired network connected',
        networkConnectedWifi: 'Wireless network connected',
        networkOffline: 'Not connected',
        networkGdmNotice: 'Network settings are available after signing in.',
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
        apply: '应用',
        easeOfAccess: '轻松访问',
        a11yDialogSubtitle: '选择要在登录时启用的辅助功能工具：',
        a11yKeyboard: '屏幕键盘',
        a11yHighContrast: '高对比度',
        a11yLargeText: '大号文本',
        a11yScreenReader: '屏幕阅读器',
        a11yMagnifier: '放大镜',
        a11yStickyKeys: '粘滞键',
        a11ySlowKeys: '慢速键',
        a11yBounceKeys: '筛选键（防抖）',
        powerTitle: '关机',
        logOff: '注销',
        restart: '重新启动',
        sleep: '睡眠',
        hibernate: '休眠',
        shutdown: '关机',
        inputLanguage: '键盘布局',
        sessionTitle: '桌面会话',
        submit: '提交',
        capsLockTitle: 'Caps Lock 已打开',
        capsLockBody: '打开 Caps Lock 可能会导致您错误地输入密码。',
        networkTitle: '网络',
        networkConnectedWired: '已连接到有线网络',
        networkConnectedWifi: '已连接到无线网络',
        networkOffline: '未连接',
        networkGdmNotice: '登录后可查看与更改网络设置。',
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
        apply: '套用',
        easeOfAccess: '輕鬆存取',
        a11yDialogSubtitle: '選取要在登入時啟用的協助工具：',
        a11yKeyboard: '螢幕小鍵盤',
        a11yHighContrast: '高對比',
        a11yLargeText: '大字體',
        a11yScreenReader: '螢幕報讀程式',
        a11yMagnifier: '放大鏡',
        a11yStickyKeys: '相黏鍵',
        a11ySlowKeys: '慢速鍵',
        a11yBounceKeys: '篩選鍵（防彈跳）',
        powerTitle: '關機',
        logOff: '登出',
        restart: '重新啟動',
        sleep: '睡眠',
        hibernate: '休眠',
        shutdown: '關機',
        inputLanguage: '鍵盤配置',
        sessionTitle: '工作階段',
        submit: '提交',
        capsLockTitle: 'Caps Lock 已開啟',
        capsLockBody: '開啟 Caps Lock 可能會導致您錯誤地輸入密碼。',
        networkTitle: '網路',
        networkConnectedWired: '已連線至有線網路',
        networkConnectedWifi: '已連線至無線網路',
        networkOffline: '未連線',
        networkGdmNotice: '登入後可檢視與變更網路設定。',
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
        apply: '適用',
        easeOfAccess: 'コンピューターの簡単操作',
        a11yDialogSubtitle: 'サインイン時に有効にするアクセシビリティ ツールを選択してください:',
        a11yKeyboard: 'スクリーン キーボード',
        a11yHighContrast: 'ハイ コントラスト',
        a11yLargeText: '大きい文字',
        a11yScreenReader: 'スクリーン リーダー',
        a11yMagnifier: '拡大鏡',
        a11yStickyKeys: '固定キー機能',
        a11ySlowKeys: 'スロー キー',
        a11yBounceKeys: 'バウンス キー',
        powerTitle: 'シャットダウン',
        logOff: 'ログオフ',
        restart: '再起動',
        sleep: 'スリープ',
        hibernate: '休止状態',
        shutdown: 'シャットダウン',
        inputLanguage: 'キーボード レイアウト',
        sessionTitle: 'セッション',
        submit: '送信',
        capsLockTitle: 'Caps Lock がオンになっています',
        capsLockBody: 'Caps Lock がオンになっていると、パスワードを正しく入力できない場合があります。',
        networkTitle: 'ネットワーク',
        networkConnectedWired: '有線ネットワークに接続済み',
        networkConnectedWifi: 'ワイヤレス ネットワークに接続済み',
        networkOffline: '未接続',
        networkGdmNotice: 'サインイン後にネットワーク設定を利用できます。',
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
        apply: '적용',
        easeOfAccess: '접근성',
        a11yDialogSubtitle: '로그인할 때 켤 접근성 도구를 선택하세요:',
        a11yKeyboard: '화상 키보드',
        a11yHighContrast: '고대비',
        a11yLargeText: '큰 텍스트',
        a11yScreenReader: '화면 읽기',
        a11yMagnifier: '돋보기',
        a11yStickyKeys: '고정 키',
        a11ySlowKeys: '느린 키',
        a11yBounceKeys: '탄력 키',
        powerTitle: '시스템 종료',
        logOff: '로그오프',
        restart: '다시 시작',
        sleep: '절전',
        hibernate: '최대 절전 모드',
        shutdown: '시스템 종료',
        inputLanguage: '키보드 레이아웃',
        sessionTitle: '세션',
        submit: '제출',
        capsLockTitle: 'Caps Lock이 켜져 있습니다',
        capsLockBody: 'Caps Lock이 켜져 있으면 암호를 잘못 입력할 수 있습니다.',
        networkTitle: '네트워크',
        networkConnectedWired: '유선 네트워크에 연결됨',
        networkConnectedWifi: '무선 네트워크에 연결됨',
        networkOffline: '연결되지 않음',
        networkGdmNotice: '로그인한 후 네트워크 설정을 사용할 수 있습니다.',
    },
};

// === RATE-LIMITED LOGGING ===

const _loggedErrorKeys = new Set();

export function _logOnce(key, err, context) {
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

export function _clamp(val, min, max) {
    const n = Number(val);
    if (!Number.isFinite(n))
        return min;
    return Math.max(min, Math.min(max, n));
}

export function _hexToRgbNormalized(hex) {
    const clean = String(hex || LOGON_COLORS.defaultTintHex).replace('#', '').trim();
    if (clean.length !== 6)
        return [0.141, 0.420, 0.698];
    const r = parseInt(clean.slice(0, 2), 16) / 255.0;
    const g = parseInt(clean.slice(2, 4), 16) / 255.0;
    const b = parseInt(clean.slice(4, 6), 16) / 255.0;
    if (Number.isNaN(r) || Number.isNaN(g) || Number.isNaN(b))
        return [0.141, 0.420, 0.698];
    return [r, g, b];
}

export function _rgbToCss(rgb, alpha = 1.0) {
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

export function _isChineseLang(lang) {
    const norm = String(lang || '').toLowerCase();
    return norm === 'zh' || norm.startsWith('zh-') || norm.startsWith('zh_');
}

export function _isNonEmptyRegularFile(path) {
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

export function _pathToFileUri(path) {
    try {
        return Gio.File.new_for_path(path).get_uri();
    } catch (err) {
        _logOnce(`uri:${path}`, err, `Failed to build file URI for ${path}`);
        return `file://${path}`;
    }
}

export function _escapeCssUri(uri) {
    return String(uri || '').replace(/\\/g, '\\\\').replace(/"/g, '\\"');
}

export function _getSafeHomeDir() {
    try {
        const home = GLib.get_home_dir();
        if (home && home.startsWith('/') && GLib.file_test(home, GLib.FileTest.IS_DIR))
            return home;
    } catch (err) {
        _logOnce('home-dir', err, 'Unable to read home directory');
    }
    return null;
}

export function _safeNewExternalGSettings(schemaId) {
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

export function _getSpriteSearchDirs(extensionPath) {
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

export function _resolveUserFaceUri(user = null, isGdm = false) {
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

/**
 * Unified Win7/Shell input method badge resolver (`拼` / `繁` / `あ` / `한` / `EN`).
 */
export function _resolveInputShortCode(src) {
    if (!src)
        return 'EN';
    const id = String(src.id || '').toLowerCase();
    const display = String(src.displayName || '').toLowerCase();
    const shortName = String(src.shortName || '').trim();
    const combined = `${id} ${display} ${shortName.toLowerCase()}`;

    for (const rule of IME_BADGE_RULES) {
        if (rule.pattern.test(combined))
            return rule.badge;
    }
    if (shortName) {
        const clean = shortName.slice(0, 3);
        return /^[a-zA-Z]+$/.test(clean) ? clean.toUpperCase().slice(0, 2) : clean;
    }
    const base = id.split(/[+:_-]/)[0] || 'EN';
    return base.slice(0, 2).toUpperCase();
}

export function _getAllMonitors() {
    const monitors = Main.layoutManager?.monitors;
    if (Array.isArray(monitors) && monitors.length > 0)
        return monitors;
    const primary = Main.layoutManager?.primaryMonitor;
    return primary ? [primary] : [{ index: 0, x: 0, y: 0, width: 1920, height: 1080 }];
}

export function _resolveLogonExplicitScale(settings, fallback = 1.25) {
    const safeFallback = Number.isFinite(fallback) && fallback > 0 ? _clamp(fallback, 0.75, 1.50) : 1.25;
    if (settings) {
        try {
            const schema = settings.settings_schema;
            if (!schema || typeof schema.has_key !== 'function' || schema.has_key('ui-scale-factor')) {
                const val = settings.get_double('ui-scale-factor');
                if (Number.isFinite(val) && val >= 0.75 && val <= 2.0)
                    return _clamp(val, 0.75, 1.50);
            }
        } catch (_e) {
            // Fall through to ADR-0003 Win7 125% UI baseline at 100% integer scale
        }
    }
    return safeFallback;
}

export function _computeLogicalDensity(_logicalWidth, logicalHeight, effectiveScale = 1.0, explicitScale = 1.25) {
    const scale = Number.isFinite(effectiveScale) && effectiveScale > 0 ? effectiveScale : 1.0;
    const h = Number.isFinite(logicalHeight) && logicalHeight > 0 ? logicalHeight : 1080;

    // Path 1: native Wayland HiDPI/fractional compositor scaling owns DPI
    if (scale > 1.05)
        return h < 640 ? 0.90 : 1.00;

    // Path 2 (ADR-0003): 100% integer compositor -> honor explicit Win7 125% UI baseline (default 1.25)
    const target = Number.isFinite(explicitScale) && explicitScale > 0
        ? _clamp(explicitScale, 0.75, 1.50)
        : 1.25;
    return h < 640 ? Math.min(target, 0.90) : target;
}

export function _getSelfContainedMonitorMetrics(monitor, settings = null) {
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
    const explicitScale = _resolveLogonExplicitScale(settings, 1.25);
    const density = _clamp(_computeLogicalDensity(logicalWidth, logicalHeight, effectiveScale, explicitScale), 0.75, 1.50);
    const toStage = (logicalPx) => Math.max(1, Math.round(logicalPx * stageScale));
    const dpiSignature = `${themeScale}:${monitorScale.toFixed(2)}:${stageScale}:${density.toFixed(2)}`;

    return {
        monitor: mon,
        stageWidth,
        stageHeight,
        logicalWidth,
        logicalHeight,
        themeScale,
        monitorScale,
        effectiveScale,
        density,
        stageScale,
        dpiSignature,
        toStage,
    };
}

/**
 * Pure helper computing Aero7 frosted glass inline St CSS styles for Lock Screen / GDM UI
 * from optional `glass-tint-color` and `glass-opacity` (kept 100% compatible with M9 exports).
 */
export function computeLockScreenGlassStyles(tintHex, glassOpacity) {
    const rgb = _hexToRgbNormalized(tintHex || LOGON_COLORS.defaultTintHex);
    const opacity = _clamp(glassOpacity ?? LOGON_COLORS.defaultGlassOpacity, 0.12, 0.85);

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

/**
 * Compute full ADR-0002 Option A 96-DPI-anchored layout metrics for the primary monitor.
 */
export function computeLogonLayoutMetrics(mode, lang, settings = null) {
    const monInfo = _getSelfContainedMonitorMetrics(Main.layoutManager?.primaryMonitor, settings);
    const density = monInfo.density;
    const px = (base100) => monInfo.toStage(Math.round(base100 * density));

    const avatarCanvas = _clamp(px(190.4), 152, 286);
    const avatarScale = avatarCanvas / 238.0;
    const avatarVisSize = _clamp(px(148.8), 118, 224);
    const avatarFrameOffX = Math.round(27 * avatarScale);
    const avatarFrameOffY = Math.round(28 * avatarScale);
    const avatarCutoutX = Math.round(41 * avatarScale);
    const avatarCutoutY = Math.round(41 * avatarScale);
    const avatarCutoutSize = _clamp(px(125.6), 100, 189);
    const avatarBottomShadowMargin = Math.max(0, avatarCanvas - avatarFrameOffY - avatarVisSize);

    const tileCanvas = _clamp(px(80), 64, 120);
    const tileScale = tileCanvas / 100.0;
    const tileVisSize = Math.round(70 * tileScale);
    const tileFrameOffX = Math.round(15 * tileScale);
    const tileFrameOffY = Math.round(14 * tileScale);
    const tileCutoutX = Math.round(21 * tileScale);
    const tileCutoutY = Math.round(20 * tileScale);
    const tileCutoutSize = Math.round(58 * tileScale);

    const monH = monInfo.monitor.height || 1080;
    const stockPromptTopY = Math.floor(monH * 0.5 - 275);
    const desiredAvatarCenterY = Math.round(monH * 0.415);
    const maxTopOffset = Math.max(0, monH - Math.round(344 * density) - stockPromptTopY);
    const avatarTopOffset = _clamp(
        Math.round(desiredAvatarCenterY - avatarVisSize * 0.5 - stockPromptTopY),
        0,
        Math.max(0, maxTopOffset)
    );

    return {
        density,
        effectiveScale: monInfo.effectiveScale,
        dpiSignature: monInfo.dpiSignature,
        monitor: monInfo.monitor,
        isHiDpi125: (density * monInfo.effectiveScale) >= 1.12,
        avatarCanvas,
        avatarFrame: avatarVisSize,
        avatarInner: avatarCutoutSize,
        avatarVisSize,
        avatarFrameOffX,
        avatarFrameOffY,
        avatarCutoutX,
        avatarCutoutY,
        avatarCutoutSize,
        avatarBottomShadowMargin,
        avatarTopOffset,
        tileSize: tileCanvas,
        tileCanvas,
        tileVisSize,
        tileFrameOffX,
        tileFrameOffY,
        tileCutoutX,
        tileCutoutY,
        tileCutoutSize,
        tileSpacing: _clamp(px(32), 24, 48),
        tileLabelFont: _clamp(px(12.8), 11, 20),
        usernameFont: _clamp(px(22.4), 18, 34),
        statusFont: _clamp(px(11.6), 11, 17),
        entryWidth: _clamp(px(225), 180, 340),
        entryHeight: _clamp(px(25.6), 22, 40),
        entryFont: _clamp(px(11.6), 10, 18),
        submitGap: _clamp(px(4.8), 4, 8),
        submitW: _clamp(px(30.4), 24, 46),
        submitH: _clamp(px(30.4), 24, 46),
        switchMinW: _clamp(px(116), 96, 174),
        switchHeight: _clamp(px(28.8), 24, 44),
        switchFont: _clamp(px(12.8), 11, 19),
        switchGapTop: Math.round(74 * (density / 1.25)),
        switchGapCapsTop: Math.round(18 * (density / 1.25)),
        spinnerSize: _clamp(px(20), 16, 32),
        spinnerFont: _clamp(px(17), 14, 26),
        a11yW: _clamp(px(35.2), 28, 54),
        a11yH: _clamp(px(28), 22, 42),
        powerMainW: _clamp(px(38.4), 30, 58),
        powerArrowW: _clamp(px(20.8), 16, 32),
        powerH: _clamp(px(28), 22, 42),
        imeTop: _clamp(px(16), 12, 28),
        imeLeft: _clamp(px(19.2), 14, 32),
        imeSize: _clamp(px(24), 20, 34),
        brandW: _clamp(px(350.4), 260, 525),
        brandH: _clamp(px(50.4), 38, 75),
        edgePadX: _clamp(px(34), 24, 52),
        edgePadBottom: _clamp(px(30), 22, 46),
        brandPadBottom: _clamp(px(20), 16, 32),
        fontBase: _clamp(px(11.2), 10, 16),
        key: `${mode}:${monInfo.monitor.width}x${monInfo.monitor.height}:${monInfo.dpiSignature}:${lang}`,
    };
}

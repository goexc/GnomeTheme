// Aero7 Glass - Authentic 2-column Translucent Glass Start Menu
// Features: Dynamic top-right glass showcase icon morphing on hover, live app search,
// All Programs toggle, and Shut Down split power flyout menu.

import Cairo from 'gi://cairo';
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as AppFavorites from 'resource:///org/gnome/shell/ui/appFavorites.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as SystemActions from 'resource:///org/gnome/shell/misc/systemActions.js';

import { launchControlPanel } from './actionCenterFlyout.js';
import {
    getActiveMonitor,
    getMonitorMetrics,
    getMultiMonitorTaskbarMode,
    monitorHasTaskbar,
} from './displayMetrics.js';
import { createGlassBackdrop } from './glassShader.js';
import { getThemeLang, t } from './i18n.js';
import {
    StartMenuMfuStore,
    buildAdminExecArgv,
    buildAllProgramsTree,
    getDesktopFilePath,
    getStartPinnedIds,
    highlightMatchMarkup,
    isAppPinnedToStartMenu,
    isDirectRunQuery,
    pinAppToStartMenu,
    reorderStartPinned,
    resolveLocalizedAppName,
    unpinAppFromStartMenu,
} from './shared/startMenuTree.js';
import {
    deriveLabelFromUri,
    getAppJumpListData,
    launchDesktopAction,
    makeDocumentGIcon,
    openJumpListUri,
    pinAppJumpListItem,
    setAppPinnedSilently,
    unpinAppJumpListItem,
} from './shared/taskbarJumpList.js';

const RECENT_APPS_DISPLAY_MAX = 5;
const SEARCH_FILE_SCAN_LIMIT = 350;
const WIN7_START_JUMPLIST_HOVER_MS = 380;
const WIN7_START_JUMPLIST_LEAVE_MS = 260;
const WIN7_ALL_PROGRAMS_HOVER_MS = 400; // Win7 SPI_GETMENUSHOWDELAY

const CONTROL_PANEL_SEARCH_PAGES = [
    {
        page: 'system',
        titleKey: 'start.cpSystem',
        icon: 'computer',
        keywords: 'system computer info cpu ram os about hardware 系统 计算机 信息 关于 硬件 システム システム情報 시스템 컴퓨터',
    },
    {
        page: 'personalization',
        titleKey: 'start.cpPersonalization',
        icon: 'preferences-desktop-wallpaper',
        keywords: 'personalization theme wallpaper glass color aero blur appearance 个性化 主题 壁纸 配色 毛玻璃 外观 個人設定 テーマ 壁紙 개인 설정 테마 배경',
    },
    {
        page: 'programs',
        titleKey: 'start.cpPrograms',
        icon: 'system-software-install',
        keywords: 'programs features uninstall apps software rpm flatpak 程序 功能 卸载 软件 应用 プログラム アンインストール 프로그램 제거',
    },
    {
        page: 'network',
        titleKey: 'start.cpNetwork',
        icon: 'network-workgroup',
        keywords: 'network wifi wireless ethernet internet sharing ip vpn 网络 无线 有线 共享 连接 互联网 ネットワーク 無線 네트워크 인터넷',
    },
    {
        page: 'power',
        titleKey: 'start.cpPower',
        icon: 'battery',
        keywords: 'power battery sleep plan energy balanced saver performance 电源 电池 睡眠 节能 性能 電源 バッテリー 省電力 전원 배터리 절전',
    },
    {
        page: 'region',
        titleKey: 'start.cpRegion',
        icon: 'preferences-desktop-locale',
        keywords: 'region language clock time date timezone locale keyboard 区域 语言 时钟 时间 日期 时区 地域 言語 時計 지역 언어 시계',
    },
    {
        page: 'users',
        titleKey: 'start.cpUsers',
        icon: 'system-users',
        keywords: 'users account password avatar picture profile face 用户 账户 头像 密码 账号 ユーザー アカウント アバター 사용자 계정 암호 아바타',
    },
    {
        page: 'sound',
        titleKey: 'start.cpSound',
        icon: 'audio-speakers',
        keywords: 'sound audio volume speaker microphone scheme wav 声音 音频 音量 扬声器 麦克风 音效 サウンド 音量 音声 소리 오디오 볼륨',
    },
    {
        page: 'display',
        titleKey: 'start.cpDisplay',
        icon: 'video-display',
        keywords: 'display monitor screen resolution scale dpi night light brightness 显示 显示器 屏幕 分辨率 缩放 夜灯 ディスプレイ 画面 解像度 디스플레이 화면 해상도',
    },
    {
        page: 'mouse',
        titleKey: 'start.cpMouse',
        icon: 'input-mouse',
        keywords: 'mouse pointer cursor speed touchpad click 鼠标 指针 光标 速度 触摸板 マウス ポインター カーソル 마우스 포인터 커서',
    },
    {
        page: 'default_programs',
        titleKey: 'start.cpDefaults',
        icon: 'preferences-desktop-default-applications',
        keywords: 'default programs apps mime file association potplayer explorer 默认 程序 应用 关联 文件类型 既定のプログラム 기본 프로그램',
    },
    {
        page: 'fonts',
        titleKey: 'start.cpFonts',
        icon: 'preferences-desktop-font',
        keywords: 'fonts font segoe selawik consolas typeface antialias hinting 字体 字型 字體 フォント 글꼴',
    },
];

function roundedRectPath(cr, x, y, w, h, rTL, rTR, rBR, rBL) {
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
        cr.arc(x + tl, y + tl, tl, Math.PI, 1.5 * Math.PI);
    cr.closePath();
}

export class AeroStartMenu {
    constructor(settings, extensionPath, onVisibilityChanged) {
        this._settings = settings;
        this._extensionPath = extensionPath;
        this._onVisibilityChanged = onVisibilityChanged;
        this._isOpen = false;
        this._showAllPrograms = false;
        this._modalLayer = null;
        this._grab = null;
        this._overlay = null;
        this._menuRoot = null;
        this._glassBackdrop = null;
        this._leftPane = null;
        this._appScroll = null;
        this._appListBox = null;
        this._vScrollBarCanvas = null;
        this._vScrollAdj = null;
        this._vScrollAdjIds = [];
        this._sbHoverPart = null;
        this._sbPressedPart = null;
        this._sbDrag = null;
        this._sbGrab = null;
        this._sbRepeatDelayId = 0;
        this._sbRepeatTickId = 0;
        this._sbSyncIdleId = 0;
        this._modalCaptureId = 0;
        this._searchEntry = null;
        this._allProgramsBtn = null;
        this._allProgramsHoverTimer = 0;
        this._avatarFrameBg = null;
        this._userFaceActor = null;
        this._avatarBezelCanvas = null;
        this._showcaseIcon = null;
        this._showcasePreviewIcon = null;
        this._avatarDefaultVisible = false;
        this._appliedFaceUri = null;
        this._rightPaneHovered = false;
        this._avatarSize = 72;
        this._avatarIconSize = 72;
        this._appIconSize = 34;
        this._allProgIconSize = 20;
        this._scrollbarWidth = 21;
        this._defaultAppCap = 10;
        this._activeMonitor = null;
        this._activeMonitorIndex = -1;
        this._lastMetricsSig = '';
        this._closingLayer = null;
        this._closingMenuRoot = null;
        this._activePlaceBtn = null;
        this._showcaseResetTimer = 0;
        this._powerMenu = null;
        this._powerSplitCanvas = null;
        this._powerChevronBtn = null;
        this._powerMenuOpen = false;
        this._powerMenuHover = false;
        this._powerMenuOpenedByHover = false;
        this._powerOpenedByHoverAt = 0;
        this._powerHoverOpenTimer = 0;
        this._powerHoverCloseTimer = 0;
        this._stageCaptureId = 0;
        this._superDownAlone = false;
        this._lastLang = null;
        this._appSystem = Shell.AppSystem.get_default();
        this._systemActions = SystemActions.getDefault();
        this._startUserTile = this._loadAssetIcon('start-user-tile.png');

        // Real user avatar (~/.face -> ~/.face.icon) + live Gio.FileMonitor
        this._destroyed = false;
        this._userFaceUri = null;
        this._faceMonitors = [];
        this._faceReloadTimer = 0;
        this._resolveUserFaceUri();
        this._setupFaceMonitors();

        // Persistent frequency-weighted MFU & newly installed detector + per-session file search cache
        this._mfuStore = new StartMenuMfuStore();
        this._expandedFolders = new Set();
        this._ctxMenu = null;
        this._dragState = null;
        this._pinnedRows = [];
        this._pinnedSepActor = null;
        this._allProgLbl = null;
        this._pinnedSettingsSigId = 0;
        this._searchFileCache = null;
        this._searchDebounceId = 0;
        this._searchScanCancellable = null;
        this._searchScanInFlight = false;
        this._searchScanGen = 0;
        this._activatableRows = [];
        this._selectedRowIdx = -1;
        this._focusRegion = 'search'; // search | left | allprog | right | power | powerArrow | jumplist
        this._placeButtons = [];
        this._selectedPlaceIdx = -1;
        this._shutdownBtn = null;
        this._rightPlacesBox = null;
        this._inlineJumpListPanel = null;
        this._inlineJumpListOpen = false;
        this._inlineJumpListApp = null;
        this._inlineJumpListSourceRow = null;
        this._inlineJumpListButtons = [];
        this._selectedJumpListIdx = -1;
        this._jlHoverOpenTimer = 0;
        this._jlHoverCloseTimer = 0;
        this._jlPanelHovered = false;
        this._xbelCache = { loadedAtUs: 0, entries: [] };
        this._monitorsChangedId = 0;
        this._pooledValid = false;
        this._pooledMonIndex = -1;
        this._pooledBarH = 0;
        this._pooledTotalH = 0;
        this._pooledMenuW = 0;
        try {
            if (this._settings?.settings_schema?.has_key?.('start-menu-pinned-apps')) {
                this._pinnedSettingsSigId = this._settings.connect('changed::start-menu-pinned-apps', () => {
                    if (this._isOpen && !this._destroyed && !this._showAllPrograms)
                        this._populateApps(this._searchEntry?.get_text?.() || '');
                });
            }
        } catch (_e) {
            this._pinnedSettingsSigId = 0;
        }
        try {
            this._monitorsChangedId = Main.layoutManager.connect('monitors-changed', () => {
                if (this._isOpen)
                    this.close(true);
                this._destroyPooledMenu();
            });
        } catch (_e) {
            this._monitorsChangedId = 0;
        }
    }

    _spawnArgv(argv) {
        if (!Array.isArray(argv) || argv.length === 0)
            return false;
        try {
            Gio.Subprocess.new(argv, Gio.SubprocessFlags.NONE);
            return true;
        } catch (_e) {
            return false;
        }
    }

    _toFileUri(path) {
        try {
            return GLib.filename_to_uri(path, null);
        } catch (_e) {
            return Gio.File.new_for_path(path).get_uri();
        }
    }

    _clearSearchDebounce() {
        if (this._searchDebounceId) {
            GLib.Source.remove(this._searchDebounceId);
            this._searchDebounceId = 0;
        }
    }

    _cancelSearchFileScan() {
        this._searchScanGen += 1;
        this._searchScanInFlight = false;
        if (this._searchScanCancellable) {
            try { this._searchScanCancellable.cancel(); } catch (_e) { /* ignore */ }
            this._searchScanCancellable = null;
        }
    }

    _resolveUserFaceUri() {
        const home = GLib.get_home_dir();
        const candidates = [
            GLib.build_filenamev([home, '.face']),
            GLib.build_filenamev([home, '.face.icon']),
        ];
        for (const path of candidates) {
            try {
                if (!GLib.file_test(path, GLib.FileTest.IS_REGULAR))
                    continue;
                const file = Gio.File.new_for_path(path);
                const info = file.query_info('standard::size', Gio.FileQueryInfoFlags.NONE, null);
                if (info && info.get_size() > 0) {
                    this._userFaceUri = file.get_uri();
                    return this._userFaceUri;
                }
            } catch (_e) {
                // Ignore unreadable candidate
            }
        }
        this._userFaceUri = null;
        return null;
    }

    _setupFaceMonitors() {
        const home = GLib.get_home_dir();
        const paths = [
            GLib.build_filenamev([home, '.face']),
            GLib.build_filenamev([home, '.face.icon']),
        ];
        for (const path of paths) {
            try {
                const file = Gio.File.new_for_path(path);
                const monitor = file.monitor_file(Gio.FileMonitorFlags.NONE, null);
                const sigId = monitor.connect('changed', () => this._scheduleFaceReload());
                this._faceMonitors.push({ monitor, sigId });
            } catch (_e) {
                // Ignore monitor errors on restricted filesystems
            }
        }
    }

    _scheduleFaceReload() {
        if (this._destroyed)
            return;
        if (this._faceReloadTimer) {
            GLib.Source.remove(this._faceReloadTimer);
            this._faceReloadTimer = 0;
        }
        this._faceReloadTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 120, () => {
            this._faceReloadTimer = 0;
            if (this._destroyed)
                return GLib.SOURCE_REMOVE;
            this._resolveUserFaceUri();
            if (this._isOpen && !this._showcasePreviewIcon)
                this._applyDefaultAvatar(false, true);
            return GLib.SOURCE_REMOVE;
        });
    }

    _recordRecentApp(app) {
        this._mfuStore?.recordLaunch(app);
    }

    _loadAssetIcon(name) {
        if (!this._extensionPath)
            return null;
        const file = Gio.File.new_for_path(`${this._extensionPath}/assets/${name}`);
        return file.query_exists(null) ? new Gio.FileIcon({ file }) : null;
    }

    _t(key, vars = null) {
        return t(getThemeLang(this._settings), key, vars);
    }

    get isOpen() {
        return this._isOpen;
    }

    toggle(monitor = null) {
        if (this._isOpen) {
            if (monitor && Number.isInteger(monitor.index) && monitor.index !== this._activeMonitorIndex) {
                this.close(true);
                this.open(monitor);
            } else {
                this.close();
            }
        } else {
            this.open(monitor);
        }
    }

    _isGlassTransparent() {
        try {
            return this._settings.get_boolean('enable-glass-transparency');
        } catch (_e) {
            return true;
        }
    }

    updateSettings() {
        if (this._glassBackdrop) {
            this._glassBackdrop.updateGlass({
                tintHex: this._settings.get_string('glass-tint-color'),
                opacity: Math.min(0.82, this._settings.get_double('glass-opacity') + 0.08),
                blurRadius: this._settings.get_int('blur-radius'),
                streakIntensity: this._settings.get_double('streak-intensity'),
                transparent: this._isGlassTransparent(),
            });
        }
        const curLang = getThemeLang(this._settings);
        const mon = this._activeMonitor || Main.layoutManager.primaryMonitor;
        const curSig = mon ? getMonitorMetrics(mon, this._settings).signature : '';
        const layoutInvalid = (this._lastLang && curLang !== this._lastLang) ||
            (this._lastMetricsSig && curSig && curSig !== this._lastMetricsSig);
        if (layoutInvalid) {
            const wasOpen = this._isOpen;
            if (wasOpen)
                this.close(true);
            this._destroyPooledMenu();
            if (wasOpen && mon)
                this.open(mon);
        }
    }

    _clearAllProgramsHoverTimer() {
        if (this._allProgramsHoverTimer) {
            GLib.Source.remove(this._allProgramsHoverTimer);
            this._allProgramsHoverTimer = 0;
        }
    }

    _destroyPooledMenu() {
        this._pooledValid = false;
        this._pooledMonIndex = -1;
        this._clearAllProgramsHoverTimer();
        this._closeContextMenu();
        this._cancelAppDrag();
        this._pinnedRows = [];
        this._pinnedSepActor = null;
        if (this._closingMenuRoot || this._closingLayer) {
            try { this._closingMenuRoot?.remove_all_transitions(); } catch (_e) { /* ignore */ }
            try { this._closingMenuRoot?.destroy(); } catch (_e) { /* ignore */ }
            try { this._closingLayer?.destroy(); } catch (_e) { /* ignore */ }
            this._closingMenuRoot = null;
            this._closingLayer = null;
        }
        this._teardownWin7Scrollbar();
        this._leftPane = null;
        this._appScroll = null;
        this._powerSplitCanvas = null;
        this._powerChevronBtn = null;
        this._shutdownBtn = null;
        this._placeButtons = [];
        this._selectedPlaceIdx = -1;
        this._rightPlacesBox = null;
        this._inlineJumpListPanel = null;
        this._inlineJumpListOpen = false;
        this._inlineJumpListApp = null;
        this._inlineJumpListSourceRow = null;
        this._inlineJumpListButtons = [];
        this._selectedJumpListIdx = -1;
        if (this._overlay) {
            try { this._overlay.destroy(); } catch (_e) { /* ignore */ }
            this._overlay = null;
        }
        if (this._menuRoot) {
            try { this._menuRoot.remove_all_transitions(); } catch (_e) { /* ignore */ }
            try { this._menuRoot.destroy(); } catch (_e) { /* ignore */ }
            this._menuRoot = null;
        }
        if (this._modalLayer) {
            try { this._modalLayer.destroy(); } catch (_e) { /* ignore */ }
            this._modalLayer = null;
        }
        this._glassBackdrop = null;
        this._avatarFrameBg = null;
        this._userFaceActor = null;
        this._avatarBezelCanvas = null;
        this._showcaseIcon = null;
        this._avatarDefaultVisible = false;
        this._appliedFaceUri = null;
        this._rightPaneHovered = false;
        this._searchEntry = null;
        this._appListBox = null;
        this._allProgLbl = null;
    }

    open(monitor = null) {
        if (this._isOpen)
            return;

        if (this._closingMenuRoot || this._closingLayer) {
            try { this._closingMenuRoot?.remove_all_transitions(); } catch (_e) { /* ignore */ }
            if (this._closingMenuRoot !== this._menuRoot) {
                try { this._closingMenuRoot?.destroy(); } catch (_e) { /* ignore */ }
                try { this._closingLayer?.destroy(); } catch (_e) { /* ignore */ }
            }
            this._closingMenuRoot = null;
            this._closingLayer = null;
        }

        let targetMonitor = monitor;
        if (!targetMonitor) {
            const mode = getMultiMonitorTaskbarMode(this._settings);
            targetMonitor = mode === 'primary-only'
                ? Main.layoutManager.primaryMonitor
                : getActiveMonitor();
        }
        if (!targetMonitor)
            targetMonitor = Main.layoutManager.primaryMonitor;
        if (!targetMonitor)
            return;

        this._isOpen = true;
        this._showAllPrograms = false;
        this._expandedFolders.clear();
        this._mfuStore?.clearMtimeCache?.();
        this._activeMonitor = targetMonitor;
        this._activeMonitorIndex = targetMonitor.index ?? 0;

        const curLang = getThemeLang(this._settings);
        const curMetrics = getMonitorMetrics(targetMonitor, this._settings);
        const curSig = curMetrics.signature;
        const canReusePool = Boolean(
            this._pooledValid &&
            this._menuRoot &&
            !this._menuRoot.is_finalized?.() &&
            this._modalLayer &&
            !this._modalLayer.is_finalized?.() &&
            this._lastLang === curLang &&
            this._lastMetricsSig === curSig &&
            this._pooledMonIndex === this._activeMonitorIndex
        );

        if (canReusePool) {
            try {
                this._activatePooledMenu(targetMonitor, curMetrics);
            } catch (e) {
                logError(e, '[Aero7-Glass] Failed to reactivate pooled Start Menu');
                this.close(true);
                this._destroyPooledMenu();
                return;
            }
        } else {
            this._destroyPooledMenu();
            try {
                this._buildMenu(targetMonitor);
            } catch (e) {
                logError(e, '[Aero7-Glass] Failed to build Start Menu');
                this.close(true);
                this._destroyPooledMenu();
                return;
            }
        }
        this._onVisibilityChanged?.(true, this._activeMonitorIndex);
    }

    close(immediate = false) {
        if (!this._isOpen)
            return;
        this._isOpen = false;
        const closedMonIdx = this._activeMonitorIndex;
        this._activeMonitor = null;
        this._activeMonitorIndex = -1;
        this._superDownAlone = false;
        this._cancelShowcaseReset();
        this._activePlaceBtn = null;
        this._showcasePreviewIcon = null;
        this._clearSearchDebounce();
        this._cancelSearchFileScan();
        this._clearAllProgramsHoverTimer();
        this._searchFileCache = null;
        this._activatableRows = [];
        this._selectedRowIdx = -1;
        this._closeInlineJumpList(true);
        this._clearJumpListTimers();
        this._focusRegion = 'search';
        this._selectedPlaceIdx = -1;
        this._clearPowerTimers();
        this._closePowerMenu();
        this._closeContextMenu();
        this._cancelAppDrag();
        this._expandedFolders.clear();
        this._pinnedRows = [];
        this._pinnedSepActor = null;
        this._rightPaneHovered = false;

        if (this._stageCaptureId) {
            global.stage.disconnect(this._stageCaptureId);
            this._stageCaptureId = 0;
        }
        if (this._modalCaptureId && this._modalLayer) {
            try { this._modalLayer.disconnect(this._modalCaptureId); } catch (_e) { /* ignore */ }
            this._modalCaptureId = 0;
        }
        if (this._grab) {
            try { Main.popModal(this._grab); } catch (_e) { /* ignore */ }
            this._grab = null;
        }

        const finishHidePool = (root, layer) => {
            if (this._isOpen)
                return;
            if (this._glassBackdrop && root === this._menuRoot)
                this._glassBackdrop.setSuspended(true);
            try { root?.hide(); } catch (_e) { /* ignore */ }
            try { layer?.hide(); } catch (_e) { /* ignore */ }
        };

        if (this._menuRoot && !this._menuRoot.is_finalized?.()) {
            const root = this._menuRoot;
            const layer = this._modalLayer;
            if (immediate || this._destroyed) {
                try { root.remove_all_transitions(); } catch (_e) { /* ignore */ }
                finishHidePool(root, layer);
            } else {
                this._closingMenuRoot = root;
                this._closingLayer = layer;
                root.ease({
                    opacity: 0,
                    duration: 75,
                    mode: Clutter.AnimationMode.EASE_OUT_QUAD,
                    onComplete: () => {
                        if (this._closingMenuRoot === root)
                            this._closingMenuRoot = null;
                        if (this._closingLayer === layer)
                            this._closingLayer = null;
                        finishHidePool(root, layer);
                    },
                });
            }
        } else if (this._modalLayer) {
            try { this._modalLayer.hide(); } catch (_e) { /* ignore */ }
        }
        this._onVisibilityChanged?.(false, closedMonIdx);
    }

    _cancelShowcaseReset() {
        if (this._showcaseResetTimer) {
            GLib.Source.remove(this._showcaseResetTimer);
            this._showcaseResetTimer = 0;
        }
    }

    _scheduleShowcaseReset(delayMs = 70) {
        this._cancelShowcaseReset();
        this._showcaseResetTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, delayMs, () => {
            this._showcaseResetTimer = 0;
            if (this._isOpen && !this._activePlaceBtn)
                this._setShowcaseIcon(null);
            return GLib.SOURCE_REMOVE;
        });
    }

    _applyDefaultAvatar(animate = false, forceReloadFace = false) {
        if (!this._showcaseIcon)
            return;
        if (!forceReloadFace && this._avatarDefaultVisible && !this._showcasePreviewIcon)
            return;

        const showFrameLayer = (actor, show) => {
            if (!actor)
                return;
            actor.remove_all_transitions();
            if (show) {
                actor.visible = true;
                if (animate) {
                    actor.ease({
                        opacity: 255,
                        duration: 90,
                        mode: Clutter.AnimationMode.EASE_OUT_QUAD,
                    });
                } else {
                    actor.opacity = 255;
                }
            } else {
                actor.opacity = 0;
                actor.visible = false;
            }
        };

        // Priority 1: Real ~/.face or ~/.face.icon wrapped in Win7 crystal glass frame
        if (this._userFaceUri && this._userFaceActor) {
            if (forceReloadFace || this._appliedFaceUri !== this._userFaceUri) {
                if (forceReloadFace)
                    this._userFaceActor.set_style(null);
                const fw = Math.max(1, Math.round(this._userFaceActor.width || 48));
                const fh = Math.max(1, Math.round(this._userFaceActor.height || fw));
                this._userFaceActor.set_style(
                    `background-image: url("${this._userFaceUri}"); background-size: ${fw}px ${fh}px; background-position: center;`
                );
                this._appliedFaceUri = this._userFaceUri;
            }
            this._showcaseIcon.visible = false;
            showFrameLayer(this._avatarFrameBg, true);
            showFrameLayer(this._userFaceActor, true);
            showFrameLayer(this._avatarBezelCanvas, true);
            this._avatarDefaultVisible = true;
            if (forceReloadFace && this._avatarBezelCanvas)
                this._avatarBezelCanvas.queue_repaint();
            return;
        }

        // Priority 2: Built-in / BYOA pre-framed Win7 tile (start-user-tile.png, 128x128 with 112px visible crystal frame)
        if (this._startUserTile) {
            showFrameLayer(this._avatarFrameBg, false);
            showFrameLayer(this._userFaceActor, false);
            showFrameLayer(this._avatarBezelCanvas, false);
            this._showcaseIcon.visible = true;
            this._showcaseIcon.icon_name = null;
            this._showcaseIcon.gicon = this._startUserTile;
            // Compensate transparent shadow margin (~112/128) so visible crystal frame fills full 68x68px centered
            this._showcaseIcon.icon_size = Math.round(this._avatarIconSize * 1.13);
            this._showcaseIcon.remove_style_class_name('aero7-start-avatar-icon');
            this._showcaseIcon.add_style_class_name('aero7-start-showcase-floating');
            this._avatarDefaultVisible = true;
            return;
        }

        // Priority 3: Symbolic default user avatar inside Win7 crystal glass frame
        showFrameLayer(this._userFaceActor, false);
        this._showcaseIcon.visible = true;
        this._showcaseIcon.gicon = null;
        this._showcaseIcon.icon_name = 'avatar-default-symbolic';
        this._showcaseIcon.icon_size = Math.round(this._avatarIconSize * 0.64);
        this._showcaseIcon.remove_style_class_name('aero7-start-showcase-floating');
        this._showcaseIcon.add_style_class_name('aero7-start-avatar-icon');
        showFrameLayer(this._avatarFrameBg, true);
        showFrameLayer(this._avatarBezelCanvas, true);
        this._avatarDefaultVisible = true;
        if (forceReloadFace && this._avatarBezelCanvas)
            this._avatarBezelCanvas.queue_repaint();
    }

    _paintAvatarBezel(area) {
        const [w, h] = area.get_surface_size();
        if (w < 16 || h < 16)
            return;
        const cr = area.get_context();
        cr.setOperator(Cairo.Operator.CLEAR);
        cr.paint();
        cr.setOperator(Cairo.Operator.OVER);

        const inset = Math.max(4, Math.round(Math.min(w, h) * 0.09));
        const innerW = Math.max(4, w - inset * 2);
        const innerH = Math.max(4, h - inset * 2);

        // 1. Diagonal glass specular reflection across upper-left of portrait
        cr.save();
        roundedRectPath(cr, inset, inset, innerW, innerH, 3.5, 3.5, 3.5, 3.5);
        cr.clip();
        const sheen = new Cairo.LinearGradient(inset, inset, inset + innerW * 0.78, inset + innerH * 0.74);
        sheen.addColorStopRGBA(0.0, 1.0, 1.0, 1.0, 0.42);
        sheen.addColorStopRGBA(0.42, 0.92, 0.98, 1.0, 0.16);
        sheen.addColorStopRGBA(0.46, 1.0, 1.0, 1.0, 0.0);
        sheen.addColorStopRGBA(1.0, 1.0, 1.0, 1.0, 0.0);
        cr.setSource(sheen);
        cr.rectangle(inset, inset, innerW, innerH);
        cr.fill();

        // Recessed inner border around photo cutout
        roundedRectPath(cr, inset + 0.5, inset + 0.5, innerW - 1, innerH - 1, 3.0, 3.0, 3.0, 3.0);
        cr.setSourceRGBA(0.04, 0.12, 0.24, 0.66);
        cr.setLineWidth(1.0);
        cr.stroke();
        cr.restore();

        // 2. Win7 dual-layer crystal glass frame rim (cut out center using EVEN_ODD)
        cr.save();
        cr.setFillRule(Cairo.FillRule.EVEN_ODD);
        roundedRectPath(cr, 1, 1, w - 2, h - 2, 6.5, 6.5, 6.5, 6.5);
        roundedRectPath(cr, inset, inset, innerW, innerH, 3.0, 3.0, 3.0, 3.0);
        const rimGrad = new Cairo.LinearGradient(0, 1, 0, h - 1);
        rimGrad.addColorStopRGBA(0.0, 0.98, 0.995, 1.0, 0.88);
        rimGrad.addColorStopRGBA(0.44, 0.82, 0.93, 1.0, 0.56);
        rimGrad.addColorStopRGBA(0.50, 0.52, 0.74, 0.92, 0.52);
        rimGrad.addColorStopRGBA(1.0, 0.86, 0.95, 1.0, 0.78);
        cr.setSource(rimGrad);
        cr.fill();

        // Subtle diagonal bevel glint across the crystal frame corner
        const cornerGlint = new Cairo.LinearGradient(0, 0, w * 0.68, h * 0.58);
        cornerGlint.addColorStopRGBA(0.0, 1.0, 1.0, 1.0, 0.44);
        cornerGlint.addColorStopRGBA(0.46, 1.0, 1.0, 1.0, 0.08);
        cornerGlint.addColorStopRGBA(0.52, 1.0, 1.0, 1.0, 0.0);
        cornerGlint.addColorStopRGBA(1.0, 1.0, 1.0, 1.0, 0.0);
        cr.setSource(cornerGlint);
        cr.fill();
        cr.restore();

        // 3. Outer dark rim + crisp bright white inner specular bevel
        roundedRectPath(cr, 0.5, 0.5, w - 1, h - 1, 7.0, 7.0, 7.0, 7.0);
        cr.setSourceRGBA(0.03, 0.10, 0.20, 0.78);
        cr.setLineWidth(1.0);
        cr.stroke();

        roundedRectPath(cr, 1.5, 1.5, w - 3, h - 3, 6.0, 6.0, 6.0, 6.0);
        cr.setSourceRGBA(1.0, 1.0, 1.0, 0.94);
        cr.setLineWidth(1.0);
        cr.stroke();

        cr.$dispose();
    }

    _setShowcaseIcon(previewIcon) {
        if (!this._showcaseIcon)
            return;
        const nextIcon = previewIcon || null;
        if (this._showcasePreviewIcon === nextIcon)
            return;
        this._showcasePreviewIcon = nextIcon;

        if (nextIcon) {
            // Native Win7 behavior: cleanly hide the crystal avatar frame & its box-shadow
            // (visible=false) once on entering showcase mode; subsequent item-to-item hover
            // switches only swap the floating icon without touching shadow layers (zero flicker).
            if (this._avatarDefaultVisible || this._avatarFrameBg?.visible) {
                for (const layer of [this._avatarFrameBg, this._userFaceActor, this._avatarBezelCanvas]) {
                    if (layer) {
                        layer.remove_all_transitions();
                        layer.opacity = 0;
                        layer.visible = false;
                    }
                }
                this._avatarDefaultVisible = false;
            }
            this._showcaseIcon.visible = true;
            this._showcaseIcon.gicon = null;
            this._showcaseIcon.icon_name = nextIcon;
            this._showcaseIcon.icon_size = this._avatarIconSize;
            this._showcaseIcon.remove_style_class_name('aero7-start-avatar-icon');
            this._showcaseIcon.add_style_class_name('aero7-start-showcase-floating');
        } else {
            this._applyDefaultAvatar(false, false);
        }
    }

    _buildMenu(targetMonitor = null) {
        const monitor = targetMonitor || this._activeMonitor || Main.layoutManager.primaryMonitor;
        if (!monitor)
            return;
        const metrics = getMonitorMetrics(monitor, this._settings);
        const sm = metrics.startMenu;
        const barH = monitorHasTaskbar(monitor, this._settings) ? metrics.taskbarHeight : 0;
        this._lastLang = getThemeLang(this._settings);
        this._lastMetricsSig = metrics.signature;

        const stageW = Math.max(global.stage.width || 0, monitor.x + monitor.width);
        const stageH = Math.max(global.stage.height || 0, monitor.y + monitor.height);
        this._modalLayer = new St.Widget({
            x: 0,
            y: 0,
            width: stageW,
            height: stageH,
            reactive: false,
        });
        Main.uiGroup.add_child(this._modalLayer);

        this._overlay = new St.Widget({
            x: 0,
            y: 0,
            width: stageW,
            height: stageH,
            reactive: true,
        });
        this._overlay.connect('button-press-event', () => {
            if (this._ctxMenu) {
                this._closeContextMenu();
                return Clutter.EVENT_STOP;
            }
            this.close();
            return Clutter.EVENT_STOP;
        });
        this._modalLayer.add_child(this._overlay);

        this._menuRoot = new St.Widget({
            style_class: 'aero7-start-root-wrap',
            reactive: false,
        });

        const leftW = sm.leftWidth;
        const rightW = sm.rightWidth;
        const framePad = sm.framePad;
        const frameGap = sm.frameGap;
        const rightPadLeft = sm.rightPadLeft ?? Math.max(4, framePad - 4);
        const menuW = sm.totalWidth;
        const avatarSize = sm.avatarSize;
        const avatarOverhang = sm.avatarOverhang;
        const shellH = sm.shellHeight;
        const totalH = sm.totalHeight;
        const pwrMainW = sm.powerMainWidth;
        const pwrArrowW = sm.powerArrowWidth;
        const pwrTotalW = sm.powerTotalWidth ?? (pwrMainW + pwrArrowW);
        const pwrH = sm.powerHeight;
        // Match recessed search input exact visible height to Shut Down split glass capsule for flush baseline
        const searchBoxH = pwrH;
        const placeItemH = Math.max(27, sm.placeItemHeight - 2);
        this._avatarSize = avatarSize;
        this._avatarIconSize = sm.avatarIconSize;
        this._appIconSize = sm.appIconSize;
        this._allProgIconSize = metrics.toIcon(Math.round(16 * metrics.density));
        this._scrollbarWidth = Math.max(17, Math.round(17 * metrics.density));
        this._defaultAppCap = shellH < 435 ? 8 : 9;

        const glassShell = new St.Widget({
            style_class: metrics.isDense2k ? 'aero7-start-root aero7-start-menu-125' : 'aero7-start-root',
            layout_manager: new Clutter.BinLayout(),
            x: 0,
            y: avatarOverhang,
            width: menuW,
            height: shellH,
            reactive: true,
        });

        this._glassBackdrop = createGlassBackdrop({
            styleClass: 'aero7-start-glass-backdrop',
            blurRadius: this._settings.get_int('blur-radius'),
            brightness: 1.0,
            tintHex: this._settings.get_string('glass-tint-color'),
            opacity: Math.min(0.68, this._settings.get_double('glass-opacity') + 0.02),
            streakIntensity: this._settings.get_double('streak-intensity'),
            glossSplit: 0.28,
            rimStrength: 0.92,
            radius: 8.0,
            topOnly: true,
            verticalFade: true,
            transparent: this._isGlassTransparent(),
        });
        this._glassBackdrop.actor.set_size(menuW, shellH);
        glassShell.add_child(this._glassBackdrop.actor);

        const frame = new St.BoxLayout({
            style_class: 'aero7-start-frame',
            orientation: Clutter.Orientation.HORIZONTAL,
            width: menuW,
            height: shellH,
            x_expand: true,
            y_expand: true,
            x_align: Clutter.ActorAlign.FILL,
            y_align: Clutter.ActorAlign.FILL,
            style: `padding: ${framePad}px 0px ${framePad}px ${framePad}px; spacing: ${frameGap}px;`,
        });

        // === LEFT PANE: Pure White Recessed App List + All Programs + Ice-Blue-Silver Search Footer ===
        const leftPane = new St.BoxLayout({
            style_class: 'aero7-start-left',
            orientation: Clutter.Orientation.VERTICAL,
            width: leftW,
            y_expand: true,
            y_align: Clutter.ActorAlign.FILL,
            reactive: true,
        });
        this._leftPane = leftPane;
        leftPane.connect('scroll-event', (_actor, event) => this._onLeftPaneScrollEvent(event));

        const leftBody = new St.BoxLayout({
            style_class: 'aero7-start-left-body',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
        });

        const appListWrap = new St.BoxLayout({
            style_class: 'aero7-start-app-wrap',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
            y_expand: true,
        });

        const scroll = new St.ScrollView({
            style_class: 'aero7-start-scroll',
            x_expand: true,
            y_expand: true,
            reactive: true,
            enable_mouse_scrolling: true,
            clip_to_allocation: true,
            overlay_scrollbars: false,
            hscrollbar_policy: St.PolicyType.NEVER,
            vscrollbar_policy: St.PolicyType.NEVER,
        });
        this._appScroll = scroll;

        this._appListBox = new St.BoxLayout({
            style_class: 'aero7-start-app-list',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
        });
        scroll.set_child(this._appListBox);
        appListWrap.add_child(scroll);

        // 1:1 Win7 Aero classic vertical scrollbar (▲/▼ steppers + 4-stop glossy thumb + 3 grip lines)
        this._vScrollBarCanvas = this._createWin7Scrollbar();
        appListWrap.add_child(this._vScrollBarCanvas);
        this._bindWin7ScrollbarAdjustment();
        leftBody.add_child(appListWrap);

        // Win7 tapered fading horizontal hairline above "All Programs"
        let allProgSepAlive = true;
        const allProgSep = new St.DrawingArea({
            style_class: 'aero7-start-allprog-sep',
            x_expand: true,
            height: 2,
            reactive: false,
        });
        allProgSep.connect('destroy', () => { allProgSepAlive = false; });
        allProgSep.connect('repaint', (area) => {
            if (!allProgSepAlive)
                return;
            const [w, h] = area.get_surface_size();
            if (w < 8 || h < 1)
                return;
            const cr = area.get_context();
            cr.setOperator(Cairo.Operator.CLEAR);
            cr.paint();
            cr.setOperator(Cairo.Operator.OVER);
            const gTop = new Cairo.LinearGradient(0, 0, w, 0);
            gTop.addColorStopRGBA(0.00, 0.72, 0.80, 0.89, 0.0);
            gTop.addColorStopRGBA(0.14, 0.72, 0.80, 0.89, 0.82);
            gTop.addColorStopRGBA(0.86, 0.72, 0.80, 0.89, 0.82);
            gTop.addColorStopRGBA(1.00, 0.72, 0.80, 0.89, 0.0);
            cr.setSource(gTop);
            cr.rectangle(0, 0, w, 1);
            cr.fill();
            if (h >= 2) {
                const gBot = new Cairo.LinearGradient(0, 0, w, 0);
                gBot.addColorStopRGBA(0.00, 1.0, 1.0, 1.0, 0.0);
                gBot.addColorStopRGBA(0.14, 1.0, 1.0, 1.0, 0.90);
                gBot.addColorStopRGBA(0.86, 1.0, 1.0, 1.0, 0.90);
                gBot.addColorStopRGBA(1.00, 1.0, 1.0, 1.0, 0.0);
                cr.setSource(gBot);
                cr.rectangle(0, 1, w, 1);
                cr.fill();
            }
            cr.$dispose();
        });
        leftBody.add_child(allProgSep);

        this._allProgLbl = new St.Label({
            text: this._t('start.allPrograms'),
            x_expand: true,
            x_align: Clutter.ActorAlign.START,
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._allProgramsBtn = new St.Button({
            style_class: 'aero7-start-all-programs-btn',
            x_expand: true,
            x_align: Clutter.ActorAlign.FILL,
            track_hover: true,
            child: this._allProgLbl,
        });
        const applyAllProgramsMode = (nextMode) => {
            this._clearAllProgramsHoverTimer();
            this._closeContextMenu();
            this._cancelAppDrag();
            this._showAllPrograms = Boolean(nextMode);
            if (!this._showAllPrograms)
                this._expandedFolders.clear();
            if (this._allProgLbl) {
                this._allProgLbl.text = this._showAllPrograms
                    ? this._t('start.back')
                    : this._t('start.allPrograms');
            }
            this._populateApps(this._searchEntry?.get_text?.() || '');
        };
        this._allProgramsBtn.connect('enter-event', () => {
            this._clearAllProgramsHoverTimer();
            if (this._destroyed || !this._isOpen || this._showAllPrograms)
                return Clutter.EVENT_PROPAGATE;
            if ((this._searchEntry?.get_text?.() || '').trim().length > 0)
                return Clutter.EVENT_PROPAGATE;
            this._allProgramsHoverTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, WIN7_ALL_PROGRAMS_HOVER_MS, () => {
                this._allProgramsHoverTimer = 0;
                if (
                    !this._destroyed &&
                    this._isOpen &&
                    !this._showAllPrograms &&
                    this._allProgramsBtn?.hover &&
                    (this._searchEntry?.get_text?.() || '').trim().length === 0
                ) {
                    applyAllProgramsMode(true);
                }
                return GLib.SOURCE_REMOVE;
            });
            return Clutter.EVENT_PROPAGATE;
        });
        this._allProgramsBtn.connect('leave-event', () => {
            this._clearAllProgramsHoverTimer();
            return Clutter.EVENT_PROPAGATE;
        });
        this._allProgramsBtn.connect('notify::hover', () => {
            if (!this._allProgramsBtn?.hover)
                this._clearAllProgramsHoverTimer();
        });
        this._allProgramsBtn.connect('clicked', () => {
            applyAllProgramsMode(!this._showAllPrograms);
        });
        leftBody.add_child(this._allProgramsBtn);
        leftPane.add_child(leftBody);

        const searchWrap = new St.BoxLayout({
            style_class: 'aero7-start-search-wrap',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });
        const searchBox = new St.BoxLayout({
            style_class: 'aero7-start-search-box',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
            height: searchBoxH,
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._searchEntry = new St.Entry({
            style_class: 'aero7-start-search-entry',
            hint_text: this._t('start.searchHint'),
            can_focus: true,
            x_expand: true,
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._searchEntry.clutter_text.connect('key-press-event', (_text, event) => {
            if (event.get_key_symbol() === Clutter.KEY_Escape) {
                if (this._ctxMenu)
                    this._closeContextMenu();
                else if (this._powerMenu)
                    this._closePowerMenu();
                else
                    this.close();
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });
        this._searchEntry.clutter_text.connect('text-changed', () => {
            this._clearAllProgramsHoverTimer();
            this._clearSearchDebounce();
            const curText = this._searchEntry?.get_text?.() || '';
            if (curText.trim().length === 0) {
                this._populateApps('');
                return;
            }
            this._searchDebounceId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 120, () => {
                this._searchDebounceId = 0;
                if (!this._destroyed && this._isOpen && this._searchEntry)
                    this._populateApps(this._searchEntry.get_text());
                return GLib.SOURCE_REMOVE;
            });
        });
        this._searchEntry.clutter_text.connect('activate', () => {
            this._activateSelectedOrFirstRow();
        });
        searchBox.add_child(this._searchEntry);
        searchBox.add_child(new St.Icon({
            icon_name: 'edit-find-symbolic',
            icon_size: metrics.toIcon(Math.round(13 * metrics.density)),
            style_class: 'aero7-start-search-icon',
            y_align: Clutter.ActorAlign.CENTER,
        }));
        searchWrap.add_child(searchBox);
        leftPane.add_child(searchWrap);
        frame.add_child(leftPane);

        // === RIGHT PANE: Translucent Glass Places + Floating Top-Rim Showcase Avatar + Power Split ===
        this._rightPaneHovered = false;
        const rightPane = new St.BoxLayout({
            style_class: 'aero7-start-right',
            orientation: Clutter.Orientation.VERTICAL,
            width: rightW,
            y_expand: true,
            y_align: Clutter.ActorAlign.FILL,
            reactive: true,
            track_hover: true,
            style: `padding: 2px ${framePad}px 0px ${rightPadLeft}px;`,
        });
        rightPane.connect('notify::hover', () => {
            this._rightPaneHovered = rightPane.hover;
            if (!rightPane.hover && !this._activePlaceBtn && this._showcasePreviewIcon)
                this._scheduleShowcaseReset(45);
        });

        // Reserve clean space for bottom half of the 68px floating avatar straddling the top glass rim
        const avatarBottomInRightPane = Math.max(0, (avatarSize - avatarOverhang) - framePad);
        rightPane.add_child(new St.Widget({ height: avatarBottomInRightPane + Math.max(8, framePad), reactive: false }));

        // Stacked right-pane body: Places list (default) + Win7 inline Jump List slide-over panel
        const rightBodyStack = new St.Widget({
            style_class: 'aero7-start-right-body-stack',
            layout_manager: new Clutter.BinLayout(),
            x_expand: true,
            y_expand: true,
            y_align: Clutter.ActorAlign.FILL,
            clip_to_allocation: true,
        });
        const placesBox = new St.BoxLayout({
            style_class: 'aero7-start-places-box',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
            y_align: Clutter.ActorAlign.FILL,
        });
        this._rightPlacesBox = placesBox;
        this._placeButtons = [];

        const inlineJlPanel = new St.BoxLayout({
            style_class: 'aero7-start-inline-jumplist',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
            y_align: Clutter.ActorAlign.FILL,
            reactive: true,
            track_hover: true,
            visible: false,
        });
        inlineJlPanel.connect('notify::hover', () => {
            this._jlPanelHovered = inlineJlPanel.hover;
            if (this._jlPanelHovered)
                this._cancelJumpListClose();
            else if (this._inlineJumpListOpen && this._focusRegion !== 'jumplist')
                this._scheduleInlineJumpListClose(WIN7_START_JUMPLIST_LEAVE_MS);
        });
        this._inlineJumpListPanel = inlineJlPanel;
        rightBodyStack.add_child(placesBox);
        rightBodyStack.add_child(inlineJlPanel);
        rightPane.add_child(rightBodyStack);

        const realName = GLib.get_real_name();
        const userName = (realName && realName !== 'Unknown') ? realName : GLib.get_user_name();

        const home = GLib.get_home_dir();
        const aeroExplorerBin = `${home}/.local/bin/aero7-explorer`;
        const hasAeroExplorer = GLib.file_test(aeroExplorerBin, GLib.FileTest.IS_EXECUTABLE);
        const aeroControlBin = `${home}/.local/bin/aero7-control-panel`;
        const hasAeroControl = GLib.file_test(aeroControlBin, GLib.FileTest.IS_EXECUTABLE);

        const docsPath = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOCUMENTS) || `${home}/Documents`;
        const picsPath = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES) || `${home}/Pictures`;
        const musicPath = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_MUSIC) || `${home}/Music`;
        const downloadsPath = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD) || `${home}/Downloads`;

        const places = [
            { label: userName, uri: this._toFileUri(home), fsPath: home, placeKind: 'user', previewIcon: 'user-home' },
            { label: this._t('start.documents'), uri: this._toFileUri(docsPath), fsPath: docsPath, placeKind: 'documents', previewIcon: 'folder-documents' },
            { label: this._t('start.pictures'), uri: this._toFileUri(picsPath), fsPath: picsPath, placeKind: 'pictures', previewIcon: 'folder-pictures' },
            { label: this._t('start.music'), uri: this._toFileUri(musicPath), fsPath: musicPath, placeKind: 'music', previewIcon: 'folder-music' },
            { label: this._t('start.downloads'), uri: this._toFileUri(downloadsPath), fsPath: downloadsPath, placeKind: 'downloads', previewIcon: 'folder-download' },
            { sep: true },
            { label: this._t('start.computer'), uri: hasAeroExplorer ? 'aero7://computer' : 'file:///', placeKind: 'computer', previewIcon: 'computer' },
            { label: this._t('start.network'), uri: hasAeroExplorer ? 'aero7://network' : 'network:///', placeKind: 'network', previewIcon: 'network-workgroup' },
            { sep: true },
            hasAeroControl
                ? { label: this._t('start.controlPanel'), cmd: [aeroControlBin], previewIcon: 'preferences-system' }
                : { label: this._t('start.controlPanel'), appId: 'org.gnome.Settings.desktop', previewIcon: 'preferences-system' },
            { label: this._t('start.commandPrompt'), cmd: ['ptyxis'], previewIcon: 'utilities-terminal' },
            { label: this._t('start.aeroSettings'), cmd: ['gnome-extensions', 'prefs', 'aero7-glass@aero7-theme'], previewIcon: 'preferences-desktop-wallpaper' },
        ];

        for (const item of places) {
            if (item.sep) {
                let sepAlive = true;
                const sep = new St.DrawingArea({
                    style_class: 'aero7-start-right-sep',
                    x_expand: true,
                    height: 2,
                    reactive: false,
                });
                sep.connect('destroy', () => { sepAlive = false; });
                sep.connect('repaint', (area) => {
                    if (!sepAlive)
                        return;
                    const [w, h] = area.get_surface_size();
                    if (w < 8 || h < 1)
                        return;
                    const cr = area.get_context();
                    cr.setOperator(Cairo.Operator.CLEAR);
                    cr.paint();
                    cr.setOperator(Cairo.Operator.OVER);
                    // Win7 dual etched-on-glass divider: upper dark etched groove + lower white catchlight, tapered at ends
                    const gDark = new Cairo.LinearGradient(0, 0, w, 0);
                    gDark.addColorStopRGBA(0.00, 0.0, 0.04, 0.09, 0.0);
                    gDark.addColorStopRGBA(0.14, 0.0, 0.04, 0.09, 0.56);
                    gDark.addColorStopRGBA(0.86, 0.0, 0.04, 0.09, 0.56);
                    gDark.addColorStopRGBA(1.00, 0.0, 0.04, 0.09, 0.0);
                    cr.setSource(gDark);
                    cr.rectangle(0, 0, w, 1);
                    cr.fill();
                    if (h >= 2) {
                        const gLight = new Cairo.LinearGradient(0, 0, w, 0);
                        gLight.addColorStopRGBA(0.00, 1.0, 1.0, 1.0, 0.0);
                        gLight.addColorStopRGBA(0.14, 1.0, 1.0, 1.0, 0.34);
                        gLight.addColorStopRGBA(0.86, 1.0, 1.0, 1.0, 0.34);
                        gLight.addColorStopRGBA(1.00, 1.0, 1.0, 1.0, 0.0);
                        cr.setSource(gLight);
                        cr.rectangle(0, 1, w, 1);
                        cr.fill();
                    }
                    cr.$dispose();
                });
                placesBox.add_child(sep);
                continue;
            }
            const placeState = {
                hover: false,
                pressed: false,
                focused: false,
                alive: true,
            };
            const placeCanvas = new St.DrawingArea({
                style_class: 'aero7-start-place-canvas',
                x_expand: true,
                y_expand: true,
                x_align: Clutter.ActorAlign.FILL,
                y_align: Clutter.ActorAlign.FILL,
                reactive: false,
            });
            const placeLabel = new St.Label({
                style_class: 'aero7-start-place-label',
                text: item.label,
                x_expand: true,
                y_expand: false,
                x_align: Clutter.ActorAlign.FILL,
                y_align: Clutter.ActorAlign.CENTER,
            });
            placeLabel.clutter_text.ellipsize = Pango.EllipsizeMode.END;

            const placeInner = new St.Widget({
                style_class: 'aero7-start-place-inner',
                layout_manager: new Clutter.BinLayout(),
                height: placeItemH,
                x_expand: true,
                y_expand: false,
                x_align: Clutter.ActorAlign.FILL,
                y_align: Clutter.ActorAlign.FILL,
            });
            placeInner.add_child(placeCanvas);
            placeInner.add_child(placeLabel);

            const btn = new St.Button({
                style_class: 'aero7-start-place-btn',
                x_expand: true,
                y_expand: false,
                x_align: Clutter.ActorAlign.FILL,
                y_align: Clutter.ActorAlign.START,
                track_hover: true,
                can_focus: true,
                child: placeInner,
            });

            const repaintPlace = () => {
                if (placeState.alive)
                    placeCanvas.queue_repaint();
            };
            placeCanvas.connect('repaint', (area) => {
                if (!placeState.alive)
                    return;
                this._paintPlaceBtnCanvas(area, placeState);
            });
            btn.connect('destroy', () => {
                placeState.alive = false;
            });

            const syncShowcase = () => {
                if (placeState.hover || placeState.focused) {
                    this._activePlaceBtn = btn;
                    this._cancelShowcaseReset();
                    this._setShowcaseIcon(item.previewIcon);
                } else if (this._activePlaceBtn === btn) {
                    this._activePlaceBtn = null;
                    // Hold showcase steady across right-column separator gaps (220ms); restore briskly once pointer leaves rightPane
                    this._scheduleShowcaseReset(this._rightPaneHovered ? 220 : 45);
                }
            };

            // Iconic Win7 hover detail: Cairo 2-tier dark glass capsule + floating top-rim showcase icon morph
            // Verified 1:1 against Windows 7 Ultimate SP1 (0/7650 px diff): right-column PlacesList items
            // render the exact same glossy highlight capsule on hover and mouse-down (no darkened pressed state or text shift).
            btn.connect('notify::hover', () => {
                placeState.hover = btn.hover;
                if (!placeState.hover)
                    placeState.pressed = false;
                syncShowcase();
                repaintPlace();
            });
            btn.connect('key-focus-in', () => {
                placeState.focused = true;
                syncShowcase();
                repaintPlace();
            });
            btn.connect('key-focus-out', () => {
                placeState.focused = false;
                placeState.pressed = false;
                syncShowcase();
                repaintPlace();
            });
            const activatePlace = () => {
                this.close();
                if (item.uri) {
                    if (hasAeroExplorer && this._spawnArgv([aeroExplorerBin, item.uri]))
                        return;
                    try {
                        Gio.AppInfo.launch_default_for_uri(item.uri, null);
                    } catch (_e) {
                        this._spawnArgv(['nautilus', item.uri]);
                    }
                } else if (item.appId) {
                    const app = this._appSystem.lookup_app(item.appId);
                    if (app) app.activate();
                    else this._spawnArgv(['gnome-control-center']);
                } else if (item.cmd) {
                    if (!this._spawnArgv(item.cmd))
                        this._spawnArgv(['gnome-terminal']);
                }
            };
            btn.connect('button-press-event', (_actor, event) => {
                const button = event.get_button();
                if (button === 1) {
                    placeState.pressed = true;
                    repaintPlace();
                } else if (button === 3 && item.placeKind) {
                    this._openPlaceContextMenu(item, btn, activatePlace, event);
                    return Clutter.EVENT_STOP;
                }
                return Clutter.EVENT_PROPAGATE;
            });
            btn.connect('button-release-event', () => {
                placeState.pressed = false;
                repaintPlace();
                return Clutter.EVENT_PROPAGATE;
            });
            btn._aeroActivate = activatePlace;
            btn.connect('clicked', activatePlace);
            this._placeButtons.push(btn);
            placesBox.add_child(btn);
        }

        placesBox.add_child(new St.Widget({ y_expand: true }));

        // Bottom Authentic Windows 7 Aero Glass Shut Down Split Button
        // Single unified Cairo-sculpted glass capsule: clean text-only main button + slim 20px vector arrow wing
        const powerRow = new St.BoxLayout({
            style_class: 'aero7-start-power-row',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });

        const splitState = {
            leftHover: false,
            leftPressed: false,
            rightHover: false,
            rightPressed: false,
            alive: true,
        };

        // Outer 2px glow padding around visible pwrTotalW x pwrH (110x33) glass capsule -> exact flush baseline with searchBox
        const pwrCanvasW = pwrTotalW + 4;
        const pwrCanvasH = pwrH + 4;
        const pwrMainSlotW = pwrMainW + 2;
        const pwrArrowSlotW = pwrArrowW + 2;

        const powerSplit = new St.Widget({
            style_class: 'aero7-start-power-split',
            layout_manager: new Clutter.BinLayout(),
            width: pwrCanvasW,
            height: pwrCanvasH,
            x_expand: false,
            y_expand: false,
            x_align: Clutter.ActorAlign.START,
            y_align: Clutter.ActorAlign.CENTER,
        });

        const splitCanvas = new St.DrawingArea({
            style_class: 'aero7-start-power-canvas',
            width: pwrCanvasW,
            height: pwrCanvasH,
            x_expand: true,
            y_expand: true,
            x_align: Clutter.ActorAlign.FILL,
            y_align: Clutter.ActorAlign.FILL,
            reactive: false,
        });
        this._powerSplitCanvas = splitCanvas;

        const btnRow = new St.BoxLayout({
            style_class: 'aero7-start-power-btn-row',
            orientation: Clutter.Orientation.HORIZONTAL,
            width: pwrCanvasW,
            height: pwrCanvasH,
            x_expand: false,
            y_expand: false,
        });

        const getConfiguredPowerMeta = () => {
            let act = 'shutdown';
            try { act = this._settings.get_string('start-menu-power-action') || 'shutdown'; } catch (_e) { act = 'shutdown'; }
            const map = {
                'shutdown': { labelKey: 'start.shutdown', action: 'shutdown', fn: () => this._systemActions.activatePowerOff() },
                'switch-user': { labelKey: 'start.switchUser', action: 'switch-user', fn: () => this._systemActions.activateSwitchUser() },
                'log-off': { labelKey: 'start.logOff', action: 'log-off', fn: () => this._systemActions.activateLogout() },
                'lock': { labelKey: 'start.lock', action: 'lock', fn: () => this._systemActions.activateLockScreen() },
                'restart': { labelKey: 'start.restart', action: 'restart', fn: () => this._systemActions.activateRestart() },
                'sleep': { labelKey: 'start.sleep', action: 'sleep', fn: () => this._systemActions.activateSuspend() },
            };
            return map[act] || map['shutdown'];
        };

        const initialPwr = getConfiguredPowerMeta();
        const shutdownLabel = new St.Label({
            style_class: 'aero7-start-shutdown-label',
            text: this._t(initialPwr.labelKey),
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
        });
        shutdownLabel.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        this._shutdownBtnLabel = shutdownLabel;
        this._getConfiguredPowerMeta = getConfiguredPowerMeta;

        const shutdownBtn = new St.Button({
            style_class: 'aero7-start-shutdown-btn',
            x_expand: false,
            y_expand: false,
            width: pwrMainSlotW,
            height: pwrCanvasH,
            track_hover: true,
            can_focus: true,
            y_align: Clutter.ActorAlign.CENTER,
            child: shutdownLabel,
        });
        this._shutdownBtn = shutdownBtn;

        const chevronBtn = new St.Button({
            style_class: 'aero7-start-power-sub-btn',
            x_expand: false,
            y_expand: false,
            width: pwrArrowSlotW,
            height: pwrCanvasH,
            track_hover: true,
            can_focus: true,
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._powerChevronBtn = chevronBtn;

        const repaintSplit = () => {
            if (splitState.alive && splitCanvas)
                splitCanvas.queue_repaint();
        };

        splitCanvas.connect('repaint', (area) => {
            if (!splitState.alive)
                return;
            this._paintPowerSplitCanvas(area, splitState, shutdownBtn, chevronBtn);
        });

        powerSplit.connect('destroy', () => {
            splitState.alive = false;
            if (this._powerSplitCanvas === splitCanvas)
                this._powerSplitCanvas = null;
            if (this._powerChevronBtn === chevronBtn)
                this._powerChevronBtn = null;
        });

        let lastLeftAllocW = -1;
        shutdownBtn.connect('notify::allocation', () => {
            if (!splitState.alive)
                return;
            const curW = Math.round(shutdownBtn.width);
            if (curW > 0 && curW !== lastLeftAllocW) {
                lastLeftAllocW = curW;
                repaintSplit();
            }
        });

        shutdownBtn.connect('notify::hover', () => {
            splitState.leftHover = shutdownBtn.hover;
            if (!splitState.leftHover) {
                splitState.leftPressed = false;
                shutdownLabel.translation_y = 0;
            } else if (this._powerMenu && this._powerMenuOpenedByHover) {
                this._schedulePowerHoverClose(140);
            }
            repaintSplit();
        });
        shutdownBtn.connect('button-press-event', (_actor, event) => {
            if (event.get_button() === 1) {
                splitState.leftPressed = true;
                shutdownLabel.translation_y = 1;
                repaintSplit();
            }
            return Clutter.EVENT_PROPAGATE;
        });
        shutdownBtn.connect('button-release-event', () => {
            splitState.leftPressed = false;
            shutdownLabel.translation_y = 0;
            repaintSplit();
            return Clutter.EVENT_PROPAGATE;
        });
        shutdownBtn.connect('clicked', () => {
            this.close();
            const meta = getConfiguredPowerMeta();
            this._triggerPowerAction(meta.action, meta.fn);
        });

        chevronBtn.connect('notify::hover', () => {
            splitState.rightHover = chevronBtn.hover;
            if (splitState.rightHover) {
                this._cancelPowerHoverClose();
                if (!this._powerMenu)
                    this._schedulePowerHoverOpen(chevronBtn);
            } else {
                splitState.rightPressed = false;
                this._cancelPowerHoverOpen();
                if (this._powerMenu && this._powerMenuOpenedByHover)
                    this._schedulePowerHoverClose(300);
            }
            repaintSplit();
        });
        chevronBtn.connect('button-press-event', (_actor, event) => {
            if (event.get_button() === 1) {
                splitState.rightPressed = true;
                repaintSplit();
            }
            return Clutter.EVENT_PROPAGATE;
        });
        chevronBtn.connect('button-release-event', () => {
            splitState.rightPressed = false;
            repaintSplit();
            return Clutter.EVENT_PROPAGATE;
        });
        chevronBtn.connect('clicked', () => {
            this._clearPowerTimers();
            if (this._powerMenu) {
                const elapsedUs = GLib.get_monotonic_time() - this._powerOpenedByHoverAt;
                if (this._powerMenuOpenedByHover && elapsedUs < 450000) {
                    this._powerMenuOpenedByHover = false;
                    this._powerOpenedByHoverAt = 0;
                    return;
                }
                this._closePowerMenu();
            } else {
                this._openPowerMenu(chevronBtn, false);
            }
        });

        btnRow.add_child(shutdownBtn);
        btnRow.add_child(chevronBtn);
        powerSplit.add_child(splitCanvas);
        powerSplit.add_child(btnRow);
        powerRow.add_child(powerSplit);

        // Clicking anywhere else on the Start Menu dismisses an open power flyout cleanly
        glassShell.connect('button-press-event', (_actor, event) => {
            if (!this._powerMenu)
                return Clutter.EVENT_PROPAGATE;
            const src = global.stage?.get_event_actor?.(event) ?? event.get_source?.();
            if (src && (src === chevronBtn || chevronBtn.contains(src)))
                return Clutter.EVENT_PROPAGATE;
            this._closePowerMenu();
            return Clutter.EVENT_PROPAGATE;
        });

        rightPane.add_child(powerRow);
        frame.add_child(rightPane);
        glassShell.add_child(frame);
        this._menuRoot.add_child(glassShell);

        // Iconic floating Win7 crystal user avatar frame straddling the top glass rim!
        // Strictly horizontally centered inside the visible right translucent glass column [framePad+leftW .. menuW].
        this._resolveUserFaceUri();
        const rightColX = framePad + leftW;
        const rightColW = Math.max(avatarSize, menuW - rightColX);
        const avatarSlot = new St.Widget({
            style_class: 'aero7-start-avatar-slot',
            layout_manager: new Clutter.BinLayout(),
            width: avatarSize,
            height: avatarSize,
            x: rightColX + Math.round((rightColW - avatarSize) / 2),
            y: 0,
            clip_to_allocation: false,
            reactive: true,
        });
        avatarSlot.connect('button-press-event', (_actor, event) => {
            if (event.get_button() === 1 && !this._showcasePreviewIcon) {
                this.close();
                launchControlPanel('users');
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });

        this._avatarFrameBg = new St.Widget({
            style_class: 'aero7-start-avatar-frame',
            width: avatarSize,
            height: avatarSize,
            x_expand: true,
            y_expand: true,
            x_align: Clutter.ActorAlign.FILL,
            y_align: Clutter.ActorAlign.FILL,
            reactive: false,
            visible: false,
        });

        const avatarInset = Math.max(4, Math.round(avatarSize * 0.09));
        const photoSize = Math.max(24, avatarSize - avatarInset * 2);
        this._userFaceActor = new St.Widget({
            style_class: 'aero7-start-avatar-photo',
            width: photoSize,
            height: photoSize,
            x_expand: true,
            y_expand: true,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
            reactive: false,
            visible: false,
        });

        let bezelAlive = true;
        this._avatarBezelCanvas = new St.DrawingArea({
            style_class: 'aero7-start-avatar-bezel',
            width: avatarSize,
            height: avatarSize,
            x_expand: true,
            y_expand: true,
            x_align: Clutter.ActorAlign.FILL,
            y_align: Clutter.ActorAlign.FILL,
            reactive: false,
            visible: false,
        });
        this._avatarBezelCanvas.connect('destroy', () => { bezelAlive = false; });
        this._avatarBezelCanvas.connect('repaint', (area) => {
            if (bezelAlive)
                this._paintAvatarBezel(area);
        });

        this._showcaseIcon = new St.Icon({
            icon_name: 'avatar-default-symbolic',
            icon_size: this._avatarIconSize,
            style_class: 'aero7-start-showcase-floating',
            x_expand: true,
            y_expand: true,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
            reactive: false,
        });

        avatarSlot.add_child(this._avatarFrameBg);
        avatarSlot.add_child(this._userFaceActor);
        avatarSlot.add_child(this._showcaseIcon);
        avatarSlot.add_child(this._avatarBezelCanvas);
        this._avatarDefaultVisible = false;
        this._appliedFaceUri = null;
        this._applyDefaultAvatar(false, true);
        this._menuRoot.add_child(avatarSlot);

        this._populateApps('');
        this._modalLayer.add_child(this._menuRoot);
        this._pooledValid = true;
        this._pooledMonIndex = monitor.index ?? 0;
        this._pooledBarH = barH;
        this._pooledTotalH = totalH;
        this._pooledMenuW = menuW;

        let taskbarPos = 'bottom';
        try {
            taskbarPos = this._settings?.get_string('taskbar-position') || 'bottom';
        } catch (_e) {
            taskbarPos = 'bottom';
        }
        const isTopBar = taskbarPos === 'top';
        const menuY = isTopBar
            ? monitor.y + barH
            : monitor.y + Math.max(0, monitor.height - barH - totalH);

        this._menuRoot.set_size(menuW, totalH);
        this._menuRoot.set_position(monitor.x, menuY);
        // Strictly clip at taskbar seam so zero drop-shadow or glass pixels overlap the taskbar,
        // while preserving the floating avatar shadow and right-edge halo
        if (isTopBar)
            this._menuRoot.set_clip(-4, 0, menuW + 32, totalH + 18);
        else
            this._menuRoot.set_clip(-4, -18, menuW + 32, totalH + 18);

        this._activateMenuSession(monitor);
    }

    _activatePooledMenu(monitor, metrics) {
        const barH = monitorHasTaskbar(monitor, this._settings) ? metrics.taskbarHeight : 0;
        let taskbarPos = 'bottom';
        try {
            taskbarPos = this._settings?.get_string('taskbar-position') || 'bottom';
        } catch (_e) {
            taskbarPos = 'bottom';
        }
        const isTopBar = taskbarPos === 'top';
        const stageW = Math.max(global.stage.width || 0, monitor.x + monitor.width);
        const stageH = Math.max(global.stage.height || 0, monitor.y + monitor.height);
        this._modalLayer.set_size(stageW, stageH);
        this._overlay?.set_size(stageW, stageH);
        const menuY = isTopBar
            ? monitor.y + barH
            : monitor.y + Math.max(0, monitor.height - barH - this._pooledTotalH);
        this._menuRoot.set_position(monitor.x, menuY);
        if (isTopBar)
            this._menuRoot.set_clip(-4, 0, this._pooledMenuW + 32, this._pooledTotalH + 18);
        else
            this._menuRoot.set_clip(-4, -18, this._pooledMenuW + 32, this._pooledTotalH + 18);
        if (this._allProgLbl)
            this._allProgLbl.text = this._t('start.allPrograms');
        if (this._searchEntry && this._searchEntry.get_text() !== '')
            this._searchEntry.set_text('');
        this._applyDefaultAvatar(false, false);
        this._populateApps('');
        this._activateMenuSession(monitor);
    }

    _activateMenuSession(monitor) {
        this._modalLayer.show();
        this._overlay?.show();
        this._glassBackdrop?.setSuspended(false);
        this._menuRoot.remove_all_transitions();
        this._menuRoot.show();
        this._menuRoot.opacity = 0;
        this._menuRoot.translation_y = 0;
        this._menuRoot.ease({
            opacity: 255,
            duration: 75,
            mode: Clutter.AnimationMode.EASE_OUT_QUAD,
        });

        try {
            this._grab = Main.pushModal(this._modalLayer, {
                actionMode: Shell.ActionMode.POPUP,
            });
        } catch (_e) {
            this._grab = null;
        }
        if (!this._grab) {
            this.close(true);
            return;
        }

        this._focusRegion = 'search';
        this._selectedPlaceIdx = -1;
        this._searchEntry?.grab_key_focus();

        // Capture pointer scroll, app drag-to-pin, context menu dismissal & scrollbar drag release
        // on the modal grab actor (Clutter-17 dispatches pointer events starting at _modalLayer)
        this._modalCaptureId = this._modalLayer.connect('captured-event', (_actor, event) => {
            const evType = event.type();
            if (evType === Clutter.EventType.MOTION && this._dragState) {
                const [evX, evY] = event.get_coords();
                if (this._updateAppDrag(evX, evY))
                    return Clutter.EVENT_STOP;
            }
            if (evType === Clutter.EventType.BUTTON_RELEASE && this._dragState) {
                if (this._finishAppDrag())
                    return Clutter.EVENT_STOP;
            }
            if (evType === Clutter.EventType.BUTTON_PRESS && this._ctxMenu) {
                const [evX, evY] = event.get_coords();
                if (!this._isPointInActor(this._ctxMenu, evX, evY)) {
                    this._closeContextMenu();
                    if (event.get_button() === 3 && this._isPointInLeftPane(event))
                        return Clutter.EVENT_PROPAGATE;
                    return Clutter.EVENT_STOP;
                }
            }
            if (evType === Clutter.EventType.MOTION && this._sbDrag) {
                const [, evY] = event.get_coords();
                this._updateWin7ScrollbarDrag(evY);
                return Clutter.EVENT_STOP;
            }
            if (evType === Clutter.EventType.BUTTON_RELEASE && (this._sbDrag || this._sbPressedPart)) {
                this._endWin7ScrollbarInteraction(event);
                return Clutter.EVENT_STOP;
            }
            if (evType === Clutter.EventType.SCROLL) {
                if (!this._powerMenu && !this._ctxMenu && this._isAppListScrollable() && this._isPointInLeftPane(event)) {
                    this._handleScrollEventToApps(event);
                    return Clutter.EVENT_STOP;
                }
            }
            return Clutter.EVENT_PROPAGATE;
        });

        // Use stage captured-event for Esc/Super, 5-region keyboard focus machine, and backup pointer capture
        this._stageCaptureId = global.stage.connect('captured-event', (_actor, event) => {
            const evType = event.type();
            if (evType === Clutter.EventType.MOTION && this._dragState) {
                const [evX, evY] = event.get_coords();
                if (this._updateAppDrag(evX, evY))
                    return Clutter.EVENT_STOP;
            }
            if (evType === Clutter.EventType.BUTTON_RELEASE && this._dragState) {
                if (this._finishAppDrag())
                    return Clutter.EVENT_STOP;
            }
            if (evType === Clutter.EventType.MOTION && this._sbDrag) {
                const [, evY] = event.get_coords();
                this._updateWin7ScrollbarDrag(evY);
                return Clutter.EVENT_STOP;
            }
            if (evType === Clutter.EventType.BUTTON_RELEASE && (this._sbDrag || this._sbPressedPart)) {
                this._endWin7ScrollbarInteraction(event);
                return Clutter.EVENT_STOP;
            }
            if (evType === Clutter.EventType.SCROLL) {
                if (!this._powerMenu && !this._ctxMenu && this._isAppListScrollable() && this._isPointInLeftPane(event)) {
                    this._handleScrollEventToApps(event);
                    return Clutter.EVENT_STOP;
                }
                return Clutter.EVENT_PROPAGATE;
            }
            if (evType === Clutter.EventType.KEY_PRESS) {
                const sym = event.get_key_symbol();
                if (sym === Clutter.KEY_Escape) {
                    if (this._dragState) {
                        this._cancelAppDrag();
                        return Clutter.EVENT_STOP;
                    }
                    if (this._ctxMenu) {
                        this._closeContextMenu();
                        return Clutter.EVENT_STOP;
                    }
                    if (this._powerMenu) {
                        this._closePowerMenu();
                        this._setFocusRegion('powerArrow');
                        return Clutter.EVENT_STOP;
                    }
                    if (this._inlineJumpListOpen) {
                        this._closeInlineJumpList();
                        this._setFocusRegion('left');
                        return Clutter.EVENT_STOP;
                    }
                    this.close();
                    return Clutter.EVENT_STOP;
                }
                if (sym === Clutter.KEY_Super_L || sym === Clutter.KEY_Super_R) {
                    this._superDownAlone = true;
                    return Clutter.EVENT_STOP;
                }
                this._superDownAlone = false;
                if (!this._powerMenu && !this._ctxMenu) {
                    if (this._handleStartMenuKeyNavigation(event, sym))
                        return Clutter.EVENT_STOP;
                }
                return Clutter.EVENT_PROPAGATE;
            }
            if (evType === Clutter.EventType.KEY_RELEASE) {
                const sym = event.get_key_symbol();
                if ((sym === Clutter.KEY_Super_L || sym === Clutter.KEY_Super_R) && this._superDownAlone) {
                    this._superDownAlone = false;
                    this.close();
                    return Clutter.EVENT_STOP;
                }
            }
            return Clutter.EVENT_PROPAGATE;
        });
    }

    _cancelJumpListOpen() {
        if (this._jlHoverOpenTimer) {
            try { GLib.Source.remove(this._jlHoverOpenTimer); } catch (_e) { /* ignore */ }
            this._jlHoverOpenTimer = 0;
        }
    }

    _cancelJumpListClose() {
        if (this._jlHoverCloseTimer) {
            try { GLib.Source.remove(this._jlHoverCloseTimer); } catch (_e) { /* ignore */ }
            this._jlHoverCloseTimer = 0;
        }
    }

    _clearJumpListTimers() {
        this._cancelJumpListOpen();
        this._cancelJumpListClose();
    }

    _scheduleInlineJumpListOpen(app, jlData, sourceRow, delayMs = WIN7_START_JUMPLIST_HOVER_MS) {
        this._cancelJumpListOpen();
        this._cancelJumpListClose();
        this._jlHoverOpenTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, delayMs, () => {
            this._jlHoverOpenTimer = 0;
            if (!this._destroyed && this._isOpen)
                this._openInlineJumpList(app, jlData, sourceRow, false);
            return GLib.SOURCE_REMOVE;
        });
    }

    _scheduleInlineJumpListClose(delayMs = WIN7_START_JUMPLIST_LEAVE_MS) {
        this._cancelJumpListClose();
        this._jlHoverCloseTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, delayMs, () => {
            this._jlHoverCloseTimer = 0;
            if (!this._destroyed && this._isOpen && !this._jlPanelHovered && this._focusRegion !== 'jumplist')
                this._closeInlineJumpList();
            return GLib.SOURCE_REMOVE;
        });
    }

    _openInlineJumpList(app, jlData, sourceRow = null, focusInto = false) {
        if (!this._inlineJumpListPanel || !this._rightPlacesBox || !app)
            return false;
        const data = jlData || getAppJumpListData(app, this._xbelCache);
        if (!data?.hasAny)
            return false;

        this._clearJumpListTimers();
        if (this._inlineJumpListSourceRow && !this._inlineJumpListSourceRow.is_finalized?.())
            this._inlineJumpListSourceRow.remove_style_class_name('aero7-start-row-jl-open');

        this._inlineJumpListSourceRow = sourceRow || null;
        if (this._inlineJumpListSourceRow && !this._inlineJumpListSourceRow.is_finalized?.())
            this._inlineJumpListSourceRow.add_style_class_name('aero7-start-row-jl-open');

        this._inlineJumpListApp = app;
        this._inlineJumpListOpen = true;
        this._inlineJumpListButtons = [];
        this._selectedJumpListIdx = -1;

        const panel = this._inlineJumpListPanel;
        try { panel.destroy_all_children(); } catch (_e) { /* ignore */ }

        // Top inline header showing app name + subtle back affordance
        const headerBtn = new St.Button({
            style_class: 'aero7-start-inline-jl-header',
            x_expand: true,
            child: new St.Label({
                text: `◂  ${resolveLocalizedAppName(app, getThemeLang(this._settings)) || app.get_name?.() || ''}`,
                x_align: Clutter.ActorAlign.START,
            }),
        });
        headerBtn.connect('clicked', () => {
            this._closeInlineJumpList();
            this._setFocusRegion('left');
        });
        panel.add_child(headerBtn);

        const scroll = new St.ScrollView({
            style_class: 'aero7-start-inline-jl-scroll',
            hscrollbar_policy: St.PolicyType.NEVER,
            vscrollbar_policy: St.PolicyType.AUTOMATIC,
            x_expand: true,
            y_expand: true,
        });
        const listBox = new St.BoxLayout({
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
        });
        scroll.set_child(listBox);
        panel.add_child(scroll);

        const addSectionHeader = (title) => {
            listBox.add_child(new St.Label({
                style_class: 'aero7-start-inline-jl-section',
                text: title,
                x_align: Clutter.ActorAlign.START,
            }));
        };

        const addDocEntry = (item, isPinned) => {
            const rowBox = new St.BoxLayout({
                orientation: Clutter.Orientation.HORIZONTAL,
                x_expand: true,
                y_align: Clutter.ActorAlign.CENTER,
                style: 'spacing: 4px;',
            });
            const gicon = makeDocumentGIcon(item.icon);
            const ico = new St.Icon(gicon
                ? { gicon, icon_size: 16, y_align: Clutter.ActorAlign.CENTER }
                : { icon_name: 'text-x-generic', icon_size: 16, y_align: Clutter.ActorAlign.CENTER }
            );
            const lbl = new St.Label({
                style_class: 'aero7-start-inline-jl-label',
                text: item.label || deriveLabelFromUri(item.uri),
                x_expand: true,
                x_align: Clutter.ActorAlign.START,
                y_align: Clutter.ActorAlign.CENTER,
            });
            try { lbl.clutter_text.ellipsize = Pango.EllipsizeMode.END; } catch (_e) { /* ignore */ }

            const inner = new St.BoxLayout({
                orientation: Clutter.Orientation.HORIZONTAL,
                x_expand: true,
                y_align: Clutter.ActorAlign.CENTER,
                style: 'spacing: 6px;',
            });
            inner.add_child(ico);
            inner.add_child(lbl);

            const activate = () => {
                this.close();
                openJumpListUri(item.uri, app);
            };
            const btn = new St.Button({
                style_class: 'aero7-start-inline-jl-item',
                x_expand: true,
                can_focus: true,
                child: inner,
            });
            btn._aeroActivate = activate;
            btn.connect('clicked', activate);
            rowBox.add_child(btn);
            this._inlineJumpListButtons.push(btn);

            if (data.appId) {
                const pinBtn = new St.Button({
                    style_class: 'aero7-start-inline-jl-pin',
                    accessible_name: isPinned ? this._t('jumplist.unpinItem') : this._t('jumplist.pinItem'),
                    child: new St.Icon({
                        icon_name: 'view-pin-symbolic',
                        icon_size: 11,
                    }),
                });
                pinBtn.connect('clicked', () => {
                    if (isPinned)
                        unpinAppJumpListItem(data.appId, item.uri);
                    else
                        pinAppJumpListItem(data.appId, item);
                    const refreshed = getAppJumpListData(app, this._xbelCache);
                    if (refreshed.hasAny)
                        this._openInlineJumpList(app, refreshed, sourceRow, this._focusRegion === 'jumplist');
                    else
                        this._closeInlineJumpList();
                });
                rowBox.add_child(pinBtn);
            }
            listBox.add_child(rowBox);
        };

        if (data.pinned.length > 0) {
            addSectionHeader(this._t('jumplist.pinned'));
            for (const item of data.pinned)
                addDocEntry(item, true);
        }
        if (data.recent.length > 0) {
            addSectionHeader(this._t('jumplist.recent'));
            for (const item of data.recent)
                addDocEntry(item, false);
        }
        if (data.tasks.length > 0) {
            addSectionHeader(this._t('jumplist.tasks'));
            const appInfo = app.get_app_info?.() || null;
            for (const task of data.tasks) {
                const inner = new St.BoxLayout({
                    orientation: Clutter.Orientation.HORIZONTAL,
                    x_expand: true,
                    y_align: Clutter.ActorAlign.CENTER,
                    style: 'spacing: 6px;',
                });
                inner.add_child(this._createAppIcon(app, 16));
                const lbl = new St.Label({
                    style_class: 'aero7-start-inline-jl-label',
                    text: task.label,
                    x_expand: true,
                    x_align: Clutter.ActorAlign.START,
                    y_align: Clutter.ActorAlign.CENTER,
                });
                try { lbl.clutter_text.ellipsize = Pango.EllipsizeMode.END; } catch (_e) { /* ignore */ }
                inner.add_child(lbl);
                const activate = () => {
                    this.close();
                    launchDesktopAction(app, appInfo, task.id);
                };
                const btn = new St.Button({
                    style_class: 'aero7-start-inline-jl-item',
                    x_expand: true,
                    can_focus: true,
                    child: inner,
                });
                btn._aeroActivate = activate;
                btn.connect('clicked', activate);
                listBox.add_child(btn);
                this._inlineJumpListButtons.push(btn);
            }
        }

        this._rightPlacesBox.hide();
        panel.remove_all_transitions();
        panel.opacity = 0;
        panel.translation_x = -16;
        panel.show();
        panel.ease({
            opacity: 255,
            translation_x: 0,
            duration: 130,
            mode: Clutter.AnimationMode.EASE_OUT_QUAD,
        });

        if (focusInto && this._inlineJumpListButtons.length > 0)
            this._setFocusRegion('jumplist', { index: 0 });
        return true;
    }

    _closeInlineJumpList(immediate = false) {
        this._clearJumpListTimers();
        this._jlPanelHovered = false;
        const wasOpen = this._inlineJumpListOpen;
        this._inlineJumpListOpen = false;
        this._inlineJumpListApp = null;
        this._inlineJumpListButtons = [];
        this._selectedJumpListIdx = -1;

        if (this._inlineJumpListSourceRow && !this._inlineJumpListSourceRow.is_finalized?.())
            this._inlineJumpListSourceRow.remove_style_class_name('aero7-start-row-jl-open');
        this._inlineJumpListSourceRow = null;

        if (this._inlineJumpListPanel && !this._inlineJumpListPanel.is_finalized?.()) {
            try {
                this._inlineJumpListPanel.remove_all_transitions();
                this._inlineJumpListPanel.translation_x = 0;
                this._inlineJumpListPanel.hide();
            } catch (_e) { /* ignore */ }
        }
        if (this._rightPlacesBox && !this._rightPlacesBox.is_finalized?.()) {
            try {
                this._rightPlacesBox.show();
                if (!immediate && wasOpen) {
                    this._rightPlacesBox.opacity = 0;
                    this._rightPlacesBox.ease({
                        opacity: 255,
                        duration: 100,
                        mode: Clutter.AnimationMode.EASE_OUT_QUAD,
                    });
                } else {
                    this._rightPlacesBox.opacity = 255;
                }
            } catch (_e) { /* ignore */ }
        }
        if (this._focusRegion === 'jumplist')
            this._focusRegion = 'left';
    }

    _clearRegionFocusHighlights() {
        try { this._allProgramsBtn?.remove_style_class_name?.('aero7-start-kbd-focus'); } catch (_e) { /* ignore */ }
        try { this._shutdownBtn?.remove_style_class_name?.('aero7-start-kbd-focus'); } catch (_e) { /* ignore */ }
        try { this._powerChevronBtn?.remove_style_class_name?.('aero7-start-kbd-focus'); } catch (_e) { /* ignore */ }
        for (const p of this._placeButtons) {
            try { p?.remove_style_class_name?.('aero7-start-kbd-focus'); } catch (_e) { /* ignore */ }
        }
        for (const jb of this._inlineJumpListButtons) {
            try { jb?.remove_style_class_name?.('keyboard-selected'); } catch (_e) { /* ignore */ }
        }
    }

    _setSelectedPlace(idx) {
        if (!Array.isArray(this._placeButtons) || this._placeButtons.length === 0) {
            this._selectedPlaceIdx = -1;
            return;
        }
        for (const p of this._placeButtons) {
            try { p?.remove_style_class_name?.('aero7-start-kbd-focus'); } catch (_e) { /* ignore */ }
        }
        const count = this._placeButtons.length;
        const nextIdx = Math.max(0, Math.min(count - 1, idx));
        this._selectedPlaceIdx = nextIdx;
        const btn = this._placeButtons[nextIdx];
        if (btn && !btn.is_finalized?.()) {
            btn.add_style_class_name('aero7-start-kbd-focus');
            try { btn.grab_key_focus?.(); } catch (_e) { /* ignore */ }
        }
    }

    _setSelectedJumpListItem(idx) {
        if (!Array.isArray(this._inlineJumpListButtons) || this._inlineJumpListButtons.length === 0) {
            this._selectedJumpListIdx = -1;
            return;
        }
        for (const b of this._inlineJumpListButtons) {
            try { b?.remove_style_class_name?.('keyboard-selected'); } catch (_e) { /* ignore */ }
        }
        const count = this._inlineJumpListButtons.length;
        const nextIdx = ((idx % count) + count) % count;
        this._selectedJumpListIdx = nextIdx;
        const btn = this._inlineJumpListButtons[nextIdx];
        if (btn && !btn.is_finalized?.()) {
            btn.add_style_class_name('keyboard-selected');
            try { btn.grab_key_focus?.(); } catch (_e) { /* ignore */ }
        }
    }

    /**
     * Explicit Win7 5-region Start Menu keyboard focus state machine:
     *   `search | left | allprog | right | power | powerArrow | jumplist`
     */
    _setFocusRegion(region, opts = {}) {
        this._clearRegionFocusHighlights();
        if (region !== 'left' && region !== 'search' && region !== 'jumplist')
            this._setSelectedRow(-1, false);

        this._focusRegion = region;

        if (region === 'search') {
            try { this._searchEntry?.grab_key_focus?.(); } catch (_e) { /* ignore */ }
            return;
        }
        if (region === 'left') {
            if (this._activatableRows.length === 0) {
                this._setFocusRegion('allprog');
                return;
            }
            const targetIdx = Number.isInteger(opts.index)
                ? Math.max(0, Math.min(this._activatableRows.length - 1, opts.index))
                : (this._selectedRowIdx >= 0 ? this._selectedRowIdx : 0);
            this._setSelectedRow(targetIdx, true);
            const row = this._activatableRows[this._selectedRowIdx];
            try { row?.grab_key_focus?.(); } catch (_e) { /* ignore */ }
            return;
        }
        if (region === 'allprog') {
            if (this._allProgramsBtn && !this._allProgramsBtn.is_finalized?.()) {
                this._allProgramsBtn.add_style_class_name('aero7-start-kbd-focus');
                try { this._allProgramsBtn.grab_key_focus?.(); } catch (_e) { /* ignore */ }
            }
            return;
        }
        if (region === 'right') {
            if (this._inlineJumpListOpen)
                this._closeInlineJumpList();
            if (this._placeButtons.length === 0) {
                this._setFocusRegion('power');
                return;
            }
            const idx = Number.isInteger(opts.index)
                ? opts.index
                : (this._selectedPlaceIdx >= 0 ? this._selectedPlaceIdx : 0);
            this._setSelectedPlace(idx);
            return;
        }
        if (region === 'power') {
            if (this._shutdownBtn && !this._shutdownBtn.is_finalized?.()) {
                this._shutdownBtn.add_style_class_name('aero7-start-kbd-focus');
                try { this._shutdownBtn.grab_key_focus?.(); } catch (_e) { /* ignore */ }
            }
            return;
        }
        if (region === 'powerArrow') {
            if (this._powerChevronBtn && !this._powerChevronBtn.is_finalized?.()) {
                this._powerChevronBtn.add_style_class_name('aero7-start-kbd-focus');
                try { this._powerChevronBtn.grab_key_focus?.(); } catch (_e) { /* ignore */ }
            }
            return;
        }
        if (region === 'jumplist') {
            if (!this._inlineJumpListOpen || this._inlineJumpListButtons.length === 0) {
                this._setFocusRegion('left');
                return;
            }
            const idx = Number.isInteger(opts.index)
                ? opts.index
                : (this._selectedJumpListIdx >= 0 ? this._selectedJumpListIdx : 0);
            this._setSelectedJumpListItem(idx);
        }
    }

    _cycleFocusRegion(delta) {
        const order = ['search'];
        if (this._activatableRows.length > 0)
            order.push('left');
        order.push('allprog');
        if (this._inlineJumpListOpen && this._inlineJumpListButtons.length > 0)
            order.push('jumplist');
        else if (this._placeButtons.length > 0)
            order.push('right');
        order.push('power', 'powerArrow');

        const curIdx = order.indexOf(this._focusRegion);
        const nextIdx = curIdx < 0
            ? 0
            : (((curIdx + delta) % order.length) + order.length) % order.length;
        this._setFocusRegion(order[nextIdx]);
    }

    _handleStartMenuKeyNavigation(event, sym) {
        const mods = event.get_state?.() ?? 0;
        const shiftHeld = Boolean(mods & Clutter.ModifierType.SHIFT_MASK);
        const ctrlOrAlt = Boolean(mods & (Clutter.ModifierType.CONTROL_MASK | Clutter.ModifierType.MOD1_MASK));
        const searchText = this._searchEntry?.get_text?.() || '';
        const searchEmpty = searchText.length === 0;

        if (sym === Clutter.KEY_Tab || sym === Clutter.KEY_ISO_Left_Tab) {
            const dir = (sym === Clutter.KEY_ISO_Left_Tab || shiftHeld) ? -1 : 1;
            this._cycleFocusRegion(dir);
            return true;
        }

        if (sym === Clutter.KEY_Down || sym === Clutter.KEY_KP_Down) {
            if (this._focusRegion === 'search') {
                if (this._activatableRows.length > 0)
                    this._setFocusRegion('left', { index: 0 });
                else
                    this._setFocusRegion('allprog');
                return true;
            }
            if (this._focusRegion === 'left') {
                if (this._selectedRowIdx >= this._activatableRows.length - 1)
                    this._setFocusRegion('allprog');
                else {
                    this._moveSelectedRow(1);
                    try { this._activatableRows[this._selectedRowIdx]?.grab_key_focus?.(); } catch (_e) { /* ignore */ }
                }
                return true;
            }
            if (this._focusRegion === 'allprog') {
                this._setFocusRegion('search');
                return true;
            }
            if (this._focusRegion === 'right') {
                if (this._selectedPlaceIdx >= this._placeButtons.length - 1)
                    this._setFocusRegion('power');
                else
                    this._setSelectedPlace(this._selectedPlaceIdx + 1);
                return true;
            }
            if (this._focusRegion === 'power' || this._focusRegion === 'powerArrow') {
                this._setFocusRegion('right', { index: 0 });
                return true;
            }
            if (this._focusRegion === 'jumplist') {
                this._setSelectedJumpListItem(this._selectedJumpListIdx + 1);
                return true;
            }
        }

        if (sym === Clutter.KEY_Up || sym === Clutter.KEY_KP_Up) {
            if (this._focusRegion === 'search') {
                this._setFocusRegion('allprog');
                return true;
            }
            if (this._focusRegion === 'allprog') {
                if (this._activatableRows.length > 0)
                    this._setFocusRegion('left', { index: this._activatableRows.length - 1 });
                else
                    this._setFocusRegion('search');
                return true;
            }
            if (this._focusRegion === 'left') {
                if (this._selectedRowIdx <= 0)
                    this._setFocusRegion('search');
                else {
                    this._moveSelectedRow(-1);
                    try { this._activatableRows[this._selectedRowIdx]?.grab_key_focus?.(); } catch (_e) { /* ignore */ }
                }
                return true;
            }
            if (this._focusRegion === 'right') {
                if (this._selectedPlaceIdx <= 0)
                    this._setFocusRegion('power');
                else
                    this._setSelectedPlace(this._selectedPlaceIdx - 1);
                return true;
            }
            if (this._focusRegion === 'power' || this._focusRegion === 'powerArrow') {
                this._setFocusRegion('right', { index: Math.max(0, this._placeButtons.length - 1) });
                return true;
            }
            if (this._focusRegion === 'jumplist') {
                this._setSelectedJumpListItem(this._selectedJumpListIdx - 1);
                return true;
            }
        }

        if (sym === Clutter.KEY_Right || sym === Clutter.KEY_KP_Right) {
            if (this._focusRegion === 'search') {
                if (searchEmpty) {
                    this._setFocusRegion('power');
                    return true;
                }
                return false;
            }
            if (this._focusRegion === 'left') {
                const selRow = this._activatableRows[this._selectedRowIdx];
                const folderId = selRow?._aeroFolderId;
                if (this._showAllPrograms && searchEmpty && folderId && !this._expandedFolders.has(folderId)) {
                    this._toggleAllProgramsFolder(folderId);
                    return true;
                }
                if (selRow?._aeroApp && selRow?._aeroJumpListData?.hasAny) {
                    if (this._openInlineJumpList(selRow._aeroApp, selRow._aeroJumpListData, selRow, true))
                        return true;
                }
                this._setFocusRegion('right');
                return true;
            }
            if (this._focusRegion === 'allprog') {
                this._setFocusRegion('power');
                return true;
            }
            if (this._focusRegion === 'power') {
                this._setFocusRegion('powerArrow');
                return true;
            }
            if (this._focusRegion === 'powerArrow') {
                if (this._powerChevronBtn)
                    this._openPowerMenu(this._powerChevronBtn, false);
                return true;
            }
        }

        if (sym === Clutter.KEY_Left || sym === Clutter.KEY_KP_Left) {
            if (this._focusRegion === 'search')
                return false;
            if (this._focusRegion === 'jumplist') {
                this._closeInlineJumpList();
                this._setFocusRegion('left');
                return true;
            }
            if (this._focusRegion === 'right') {
                this._setFocusRegion('left');
                return true;
            }
            if (this._focusRegion === 'powerArrow') {
                this._setFocusRegion('power');
                return true;
            }
            if (this._focusRegion === 'power') {
                this._setFocusRegion('search');
                return true;
            }
            if (this._focusRegion === 'left') {
                const selRow = this._activatableRows[this._selectedRowIdx];
                const folderId = selRow?._aeroFolderId;
                if (this._showAllPrograms && searchEmpty && folderId && this._expandedFolders.has(folderId)) {
                    this._toggleAllProgramsFolder(folderId);
                    return true;
                }
            }
        }

        if (sym === Clutter.KEY_Return || sym === Clutter.KEY_KP_Enter) {
            if (this._focusRegion === 'search') {
                this._activateSelectedOrFirstRow();
                return true;
            }
            if (this._focusRegion === 'left') {
                this._activateSelectedOrFirstRow();
                return true;
            }
            if (this._focusRegion === 'allprog') {
                this._allProgramsBtn?.emit?.('clicked', 1);
                return true;
            }
            if (this._focusRegion === 'right') {
                const btn = this._placeButtons[this._selectedPlaceIdx];
                if (btn?._aeroActivate) {
                    btn._aeroActivate();
                    return true;
                }
            }
            if (this._focusRegion === 'power') {
                this.close();
                const meta = this._getConfiguredPowerMeta?.();
                if (meta)
                    this._triggerPowerAction(meta.action, meta.fn);
                return true;
            }
            if (this._focusRegion === 'powerArrow') {
                if (this._powerChevronBtn)
                    this._openPowerMenu(this._powerChevronBtn, false);
                return true;
            }
            if (this._focusRegion === 'jumplist') {
                const btn = this._inlineJumpListButtons[this._selectedJumpListIdx];
                if (btn?._aeroActivate) {
                    btn._aeroActivate();
                    return true;
                }
            }
        }

        if (this._isAppListScrollable() && (this._focusRegion === 'left' || this._focusRegion === 'search')) {
            if (sym === Clutter.KEY_Page_Down || sym === Clutter.KEY_KP_Page_Down) {
                this._scrollAppsByPage(0.85);
                return true;
            }
            if (sym === Clutter.KEY_Page_Up || sym === Clutter.KEY_KP_Page_Up) {
                this._scrollAppsByPage(-0.85);
                return true;
            }
            if (searchEmpty && (sym === Clutter.KEY_Home || sym === Clutter.KEY_KP_Home)) {
                this._scrollAppsToEdge(false);
                return true;
            }
            if (searchEmpty && (sym === Clutter.KEY_End || sym === Clutter.KEY_KP_End)) {
                this._scrollAppsToEdge(true);
                return true;
            }
        }

        // Win7 instant type-to-search: typing printable text from any non-search region jumps focus to search
        if (this._focusRegion !== 'search' && !ctrlOrAlt) {
            const uni = typeof event.get_key_unicode === 'function' ? event.get_key_unicode() : '';
            if (uni && uni.length === 1 && uni.charCodeAt(0) >= 0x20 && sym !== Clutter.KEY_space) {
                this._closeInlineJumpList(true);
                this._setFocusRegion('search');
                return false;
            }
        }
        return false;
    }

    _paintPlaceBtnCanvas(area, state) {
        const [w, h] = area.get_surface_size();
        if (w < 12 || h < 10)
            return;
        const cr = area.get_context();
        cr.setOperator(Cairo.Operator.CLEAR);
        cr.paint();
        cr.setOperator(Cairo.Operator.OVER);

        if (!state.hover && !state.pressed && !state.focused) {
            cr.$dispose();
            return;
        }

        // Pixel-snapped 1px borders with 1px outer margin for the etched white glass catchlight halo
        // Windows 7 PlacesList items keep the identical glossy highlight on hover, focus, and mouse-down.
        const bx = 1.5;
        const by = 1.5;
        const bw = Math.max(8.0, w - 3.0);
        const bh = Math.max(8.0, h - 3.0);
        const rOut = 3.0;
        const splitY = Math.round(by + bh * 0.50);

        // 1. Subtle 1px outer white etched-on-glass catchlight halo framing the dark outline
        cr.save();
        roundedRectPath(cr, bx - 1.0, by - 1.0, bw + 2.0, bh + 2.0, rOut + 1.0, rOut + 1.0, rOut + 1.0, rOut + 1.0);
        const outerHalo = new Cairo.LinearGradient(0, by - 1.0, 0, by + bh + 1.0);
        outerHalo.addColorStopRGBA(0.0, 1.0, 1.0, 1.0, 0.20);
        outerHalo.addColorStopRGBA(0.5, 1.0, 1.0, 1.0, 0.14);
        outerHalo.addColorStopRGBA(1.0, 1.0, 1.0, 1.0, 0.18);
        cr.setSource(outerHalo);
        cr.setLineWidth(1.0);
        cr.stroke();
        cr.restore();

        // 2. Clipped interior: Authentic Win7 PlacesList neutral achromatic 2-tier Aero glass reflection
        //    Optically harmonizes over any DWM glass tint (sapphire, emerald, graphite, etc.)
        cr.save();
        roundedRectPath(cr, bx + 0.5, by + 0.5, bw - 1.0, bh - 1.0, rOut - 0.5, rOut - 0.5, rOut - 0.5, rOut - 0.5);
        cr.clip();

        const upperH = Math.max(1.0, splitY - by);
        const lowerH = Math.max(1.0, (by + bh) - splitY);

        // Upper half (0% -> exact 50% horizon): misty bright frosted-white specular sheen
        const topGrad = new Cairo.LinearGradient(0, by, 0, splitY);
        topGrad.addColorStopRGBA(0.00, 1.0, 1.0, 1.0, 0.32);
        topGrad.addColorStopRGBA(0.30, 1.0, 1.0, 1.0, 0.23);
        topGrad.addColorStopRGBA(1.00, 1.0, 1.0, 1.0, 0.11);
        cr.setSource(topGrad);
        cr.rectangle(bx, by, bw, upperH);
        cr.fill();

        // Lower half (exact 50% horizon -> 100%): crisp step-down into deep smoky dark glass + bottom bounce
        const botGrad = new Cairo.LinearGradient(0, splitY, 0, by + bh);
        botGrad.addColorStopRGBA(0.00, 0.0, 0.0, 0.0, 0.40);
        botGrad.addColorStopRGBA(0.30, 0.0, 0.0, 0.0, 0.28);
        botGrad.addColorStopRGBA(0.74, 0.0, 0.0, 0.0, 0.00);
        botGrad.addColorStopRGBA(0.88, 1.0, 1.0, 1.0, 0.06);
        botGrad.addColorStopRGBA(1.00, 1.0, 1.0, 1.0, 0.16);
        cr.setSource(botGrad);
        cr.rectangle(bx, splitY, bw, lowerH);
        cr.fill();

        // Subtle elliptical bottom-center glass illumination bloom inside the lower chamber
        cr.save();
        cr.rectangle(bx, splitY, bw, lowerH);
        cr.clip();
        cr.translate(bx + bw * 0.5, by + bh);
        cr.scale(bw * 0.54, lowerH * 1.15);
        const bloom = new Cairo.RadialGradient(0.0, 0.0, 0.0, 0.0, 0.0, 1.0);
        bloom.addColorStopRGBA(0.00, 1.0, 1.0, 1.0, 0.20);
        bloom.addColorStopRGBA(0.55, 1.0, 1.0, 1.0, 0.07);
        bloom.addColorStopRGBA(1.00, 1.0, 1.0, 1.0, 0.00);
        cr.setSource(bloom);
        cr.arc(0.0, 0.0, 1.0, 0.0, Math.PI * 2.0);
        cr.fill();
        cr.restore();
        cr.restore();

        // 3. Crisp 1px inner bright specular glass bevel (inset by 1px inside the dark border)
        cr.save();
        const rIn = Math.max(1.5, rOut - 1.0);
        roundedRectPath(cr, bx + 1.0, by + 1.0, bw - 2.0, bh - 2.0, rIn, rIn, rIn, rIn);
        const innerBev = new Cairo.LinearGradient(0, by + 1.0, 0, by + bh - 1.0);
        innerBev.addColorStopRGBA(0.00, 1.0, 1.0, 1.0, 0.44);
        innerBev.addColorStopRGBA(0.48, 1.0, 1.0, 1.0, 0.34);
        innerBev.addColorStopRGBA(0.52, 1.0, 1.0, 1.0, 0.26);
        innerBev.addColorStopRGBA(1.00, 1.0, 1.0, 1.0, 0.38);
        cr.setSource(innerBev);
        cr.setLineWidth(1.0);
        cr.stroke();
        cr.restore();

        // 4. Crisp 1px dark outer hairline border framing the glass capsule
        cr.save();
        roundedRectPath(cr, bx, by, bw, bh, rOut, rOut, rOut, rOut);
        const outerRim = new Cairo.LinearGradient(0, by, 0, by + bh);
        outerRim.addColorStopRGBA(0.00, 0.0, 0.0, 0.0, 0.78);
        outerRim.addColorStopRGBA(0.50, 0.0, 0.0, 0.0, 0.82);
        outerRim.addColorStopRGBA(1.00, 0.0, 0.0, 0.0, 0.86);
        cr.setSource(outerRim);
        cr.setLineWidth(1.0);
        cr.stroke();
        cr.restore();

        cr.$dispose();
    }

    _paintPowerSplitCanvas(area, state, shutdownBtn, chevronBtn) {
        const [w, h] = area.get_surface_size();
        if (w < 28 || h < 14)
            return;
        const cr = area.get_context();
        cr.setOperator(Cairo.Operator.CLEAR);
        cr.paint();
        cr.setOperator(Cairo.Operator.OVER);

        // Sub-pixel-snapped 2.5px margin on all 4 sides -> razor-sharp 1px outer dark + 1px inner bright crystal bevels
        const bx = 2.5;
        const by = 2.5;
        const bw = Math.max(10, w - 5.0);
        const bh = Math.max(10, h - 5.0);
        const rOut = 3.0;

        const leftAlloc = shutdownBtn.width;
        const rightAlloc = chevronBtn.width;
        const totalAlloc = leftAlloc + rightAlloc;
        const rawSplit = (totalAlloc > 0 && rightAlloc > 0)
            ? w * (leftAlloc / totalAlloc)
            : (w - 21);
        const splitX = Math.max(bx + 12, Math.min(bx + bw - 12, Math.floor(rawSplit) + 0.5));

        const rightActive = state.rightPressed || this._powerMenuOpen;
        const leftMode = state.leftPressed
            ? 'pressed'
            : (state.leftHover ? 'hover' : ((state.rightHover || rightActive) ? 'partner' : 'normal'));
        const rightMode = rightActive
            ? 'pressed'
            : (state.rightHover ? 'hover' : ((state.leftHover || state.leftPressed) ? 'partner' : 'normal'));

        // 1. Subtle 1px outer bottom/lower-side white glass catchlight (Win7 etched-on-glass bezel)
        cr.save();
        roundedRectPath(cr, bx - 0.5, by + 0.5, bw + 1.0, bh + 0.5, rOut + 0.5, rOut + 0.5, rOut + 0.5, rOut + 0.5);
        const outerCatch = new Cairo.LinearGradient(0, by, 0, by + bh + 1.0);
        outerCatch.addColorStopRGBA(0.0, 1.0, 1.0, 1.0, 0.0);
        outerCatch.addColorStopRGBA(0.55, 1.0, 1.0, 1.0, 0.10);
        outerCatch.addColorStopRGBA(1.0, 1.0, 1.0, 1.0, 0.30);
        cr.setSource(outerCatch);
        cr.setLineWidth(1.0);
        cr.stroke();
        cr.restore();

        // Crisp soft outer sky-cyan Aero aura strictly around the hovered segment (zero edge clipping)
        const paintOuterGlow = (clipX, clipW) => {
            cr.save();
            cr.rectangle(clipX, 0, clipW, h);
            cr.clip();
            roundedRectPath(cr, bx - 1.0, by - 1.0, bw + 2.0, bh + 2.0, rOut + 1.0, rOut + 1.0, rOut + 1.0, rOut + 1.0);
            cr.setSourceRGBA(0.46, 0.86, 1.0, 0.26);
            cr.setLineWidth(1.8);
            cr.stroke();
            roundedRectPath(cr, bx - 0.5, by - 0.5, bw + 1.0, bh + 1.0, rOut + 0.5, rOut + 0.5, rOut + 0.5, rOut + 0.5);
            cr.setSourceRGBA(0.64, 0.92, 1.0, 0.52);
            cr.setLineWidth(1.0);
            cr.stroke();
            cr.restore();
        };
        if (leftMode === 'hover')
            paintOuterGlow(0, splitX);
        if (rightMode === 'hover')
            paintOuterGlow(splitX, w - splitX);

        // 2. Optical 4-stop Aero glass horizon fill per chamber
        const paintChamberFill = (segX, segW, mode) => {
            cr.save();
            roundedRectPath(cr, bx, by, bw, bh, rOut, rOut, rOut, rOut);
            cr.clip();
            cr.rectangle(segX, by, segW, bh);
            cr.clip();

            const cx = segX + segW * 0.5;
            const grad = new Cairo.LinearGradient(0, by, 0, by + bh);
            if (mode === 'pressed') {
                grad.addColorStopRGBA(0.00, 0.06, 0.20, 0.38, 0.62);
                grad.addColorStopRGBA(0.46, 0.12, 0.34, 0.58, 0.50);
                grad.addColorStopRGBA(0.49, 0.03, 0.16, 0.35, 0.72);
                grad.addColorStopRGBA(0.84, 0.10, 0.38, 0.64, 0.62);
                grad.addColorStopRGBA(1.00, 0.38, 0.78, 0.98, 0.56);
            } else if (mode === 'hover') {
                // Translucent glossy ice-sky dome so white text stays razor-crisp on hover
                grad.addColorStopRGBA(0.00, 0.92, 0.98, 1.00, 0.64);
                grad.addColorStopRGBA(0.46, 0.56, 0.84, 1.00, 0.38);
                grad.addColorStopRGBA(0.49, 0.07, 0.42, 0.76, 0.56);
                grad.addColorStopRGBA(0.84, 0.15, 0.58, 0.88, 0.50);
                grad.addColorStopRGBA(1.00, 0.54, 0.90, 1.00, 0.70);
            } else if (mode === 'partner') {
                grad.addColorStopRGBA(0.00, 1.00, 1.00, 1.00, 0.52);
                grad.addColorStopRGBA(0.46, 0.86, 0.94, 1.00, 0.25);
                grad.addColorStopRGBA(0.49, 0.07, 0.16, 0.28, 0.36);
                grad.addColorStopRGBA(0.84, 0.12, 0.26, 0.42, 0.26);
                grad.addColorStopRGBA(1.00, 0.78, 0.92, 1.00, 0.38);
            } else {
                // Authentic Win7 translucent crystal glass — harmonizes over any DWM glass tint
                grad.addColorStopRGBA(0.00, 1.00, 1.00, 1.00, 0.50);
                grad.addColorStopRGBA(0.46, 0.86, 0.94, 1.00, 0.24);
                grad.addColorStopRGBA(0.49, 0.06, 0.13, 0.23, 0.36);
                grad.addColorStopRGBA(0.84, 0.10, 0.22, 0.36, 0.26);
                grad.addColorStopRGBA(1.00, 0.78, 0.92, 1.00, 0.38);
            }
            cr.setSource(grad);
            cr.paint();

            if (mode === 'hover') {
                // Iconic Win7 bottom-center turquoise-white radial light bloom
                const rad = Math.max(segW * 0.64, bh * 1.05);
                const bloom = new Cairo.RadialGradient(cx, by + bh * 1.06, 1.0, cx, by + bh * 1.06, rad);
                bloom.addColorStopRGBA(0.00, 0.70, 0.96, 1.00, 0.82);
                bloom.addColorStopRGBA(0.46, 0.30, 0.78, 1.00, 0.40);
                bloom.addColorStopRGBA(1.00, 0.20, 0.66, 1.00, 0.00);
                cr.setSource(bloom);
                cr.paint();

                // Delicate top specular glass polish glazed above the inner glow
                const glaze = new Cairo.LinearGradient(0, by, 0, by + bh * 0.47);
                glaze.addColorStopRGBA(0.0, 1.0, 1.0, 1.0, 0.22);
                glaze.addColorStopRGBA(1.0, 1.0, 1.0, 1.0, 0.03);
                cr.setSource(glaze);
                cr.rectangle(segX, by, segW, bh * 0.47);
                cr.fill();
            } else if (mode === 'pressed') {
                // Recessed top & left inner depression shadow
                const topSh = new Cairo.LinearGradient(0, by, 0, by + 5.0);
                topSh.addColorStopRGBA(0.0, 0.0, 0.04, 0.10, 0.56);
                topSh.addColorStopRGBA(1.0, 0.0, 0.04, 0.10, 0.0);
                cr.setSource(topSh);
                cr.rectangle(segX, by, segW, 5.0);
                cr.fill();

                const leftSh = new Cairo.LinearGradient(segX, 0, segX + 3.5, 0);
                leftSh.addColorStopRGBA(0.0, 0.0, 0.04, 0.10, 0.32);
                leftSh.addColorStopRGBA(1.0, 0.0, 0.04, 0.10, 0.0);
                cr.setSource(leftSh);
                cr.rectangle(segX, by, 3.5, bh);
                cr.fill();

                const rad = Math.max(segW * 0.58, bh * 0.85);
                const bloom = new Cairo.RadialGradient(cx, by + bh * 1.04, 1.0, cx, by + bh * 1.04, rad);
                bloom.addColorStopRGBA(0.0, 0.48, 0.88, 1.00, 0.48);
                bloom.addColorStopRGBA(1.0, 0.22, 0.64, 0.96, 0.0);
                cr.setSource(bloom);
                cr.paint();
            } else {
                const rad = Math.max(segW * 0.60, bh * 0.80);
                const shimmer = new Cairo.RadialGradient(cx, by + bh * 1.06, 1.0, cx, by + bh * 1.06, rad);
                shimmer.addColorStopRGBA(0.0, 0.86, 0.96, 1.00, mode === 'partner' ? 0.22 : 0.15);
                shimmer.addColorStopRGBA(1.0, 0.86, 0.96, 1.00, 0.0);
                cr.setSource(shimmer);
                cr.paint();
            }

            cr.restore();
        };
        paintChamberFill(bx, splitX - bx, leftMode);
        paintChamberFill(splitX, bx + bw - splitX, rightMode);

        // 3. Independent crisp 1px inner crystal bevels (produces the iconic 3px bright|dark|bright split seam)
        const paintInnerBevel = (x, y, rw, rh, rTL, rTR, rBR, rBL, mode) => {
            if (rw < 2 || rh < 2)
                return;
            cr.save();
            roundedRectPath(cr, x, y, rw, rh, rTL, rTR, rBR, rBL);
            const bev = new Cairo.LinearGradient(0, y, 0, y + rh);
            if (mode === 'hover') {
                bev.addColorStopRGBA(0.00, 1.00, 1.00, 1.00, 0.94);
                bev.addColorStopRGBA(0.48, 0.80, 0.95, 1.00, 0.66);
                bev.addColorStopRGBA(1.00, 0.86, 0.98, 1.00, 0.88);
            } else if (mode === 'pressed') {
                bev.addColorStopRGBA(0.00, 0.46, 0.72, 0.92, 0.24);
                bev.addColorStopRGBA(0.50, 0.58, 0.82, 0.98, 0.36);
                bev.addColorStopRGBA(1.00, 0.76, 0.93, 1.00, 0.62);
            } else if (mode === 'partner') {
                bev.addColorStopRGBA(0.00, 1.00, 1.00, 1.00, 0.78);
                bev.addColorStopRGBA(0.48, 0.92, 0.97, 1.00, 0.38);
                bev.addColorStopRGBA(1.00, 0.84, 0.95, 1.00, 0.52);
            } else {
                bev.addColorStopRGBA(0.00, 1.00, 1.00, 1.00, 0.80);
                bev.addColorStopRGBA(0.48, 1.00, 1.00, 1.00, 0.34);
                bev.addColorStopRGBA(1.00, 0.86, 0.96, 1.00, 0.52);
            }
            cr.setSource(bev);
            cr.setLineWidth(1.0);
            cr.stroke();
            cr.restore();
        };
        paintInnerBevel(bx + 1.0, by + 1.0, (splitX - bx) - 2.0, bh - 2.0, 2.0, 0, 0, 2.0, leftMode);
        paintInnerBevel(splitX + 1.0, by + 1.0, (bx + bw - splitX) - 2.0, bh - 2.0, 0, 2.0, 2.0, 0, rightMode);

        // 4. Crisp 1px vertical etched split divider seam (flanked by 1px bright inner bevels)
        const seamActive = leftMode === 'hover' || leftMode === 'pressed' || rightMode === 'hover' || rightMode === 'pressed';
        const seamGrad = new Cairo.LinearGradient(0, by, 0, by + bh);
        if (seamActive) {
            seamGrad.addColorStopRGBA(0.0, 0.04, 0.20, 0.38, 0.72);
            seamGrad.addColorStopRGBA(0.5, 0.02, 0.14, 0.28, 0.90);
            seamGrad.addColorStopRGBA(1.0, 0.04, 0.20, 0.38, 0.76);
        } else {
            seamGrad.addColorStopRGBA(0.0, 0.02, 0.08, 0.16, 0.62);
            seamGrad.addColorStopRGBA(0.5, 0.01, 0.05, 0.12, 0.84);
            seamGrad.addColorStopRGBA(1.0, 0.02, 0.08, 0.16, 0.68);
        }
        cr.setSource(seamGrad);
        cr.setLineWidth(1.0);
        cr.moveTo(splitX, by + 0.5);
        cr.lineTo(splitX, by + bh - 0.5);
        cr.stroke();

        // 5. Crisp 1px unified dark outer hairline (with per-half active tinting)
        const paintOuterStroke = (clipX, clipW, mode) => {
            cr.save();
            cr.rectangle(clipX, 0, clipW, h);
            cr.clip();
            roundedRectPath(cr, bx, by, bw, bh, rOut, rOut, rOut, rOut);
            const rim = new Cairo.LinearGradient(0, by, 0, by + bh);
            if (mode === 'hover' || mode === 'pressed') {
                rim.addColorStopRGBA(0.0, 0.06, 0.26, 0.48, 0.84);
                rim.addColorStopRGBA(1.0, 0.04, 0.18, 0.36, 0.90);
            } else {
                rim.addColorStopRGBA(0.0, 0.02, 0.07, 0.14, 0.66);
                rim.addColorStopRGBA(1.0, 0.01, 0.05, 0.10, 0.80);
            }
            cr.setSource(rim);
            cr.setLineWidth(1.0);
            cr.stroke();
            cr.restore();
        };
        paintOuterStroke(0, splitX, leftMode);
        paintOuterStroke(splitX, w - splitX, rightMode);

        // 6. Pixel-snapped Win7 white right-pointing triangle arrow glyph inside the right wing
        const rightInnerW = (bx + bw) - splitX;
        const halfH = Math.max(3.5, Math.round(bh * 0.14) + 0.5);
        const tipW = halfH + 0.4;
        const ax = Math.round(splitX + (rightInnerW - tipW) * 0.5) + 0.2;
        const ay = Math.round(by + bh * 0.5) + (rightMode === 'pressed' ? 0.5 : 0.0);

        const traceArrow = (dx, dy) => {
            cr.newPath();
            cr.moveTo(ax + dx, ay - halfH + dy);
            cr.lineTo(ax + tipW + dx, ay + dy);
            cr.lineTo(ax + dx, ay + halfH + dy);
            cr.closePath();
        };

        cr.save();
        cr.setLineJoin(Cairo.LineJoin.MITER);
        traceArrow(0.0, 1.0);
        cr.setSourceRGBA(0.0, 0.05, 0.12, 0.72);
        cr.fill();

        traceArrow(0.0, 0.0);
        cr.setSourceRGBA(0.0, 0.06, 0.14, 0.50);
        cr.setLineWidth(1.3);
        cr.strokePreserve();

        cr.setSourceRGBA(1.0, 1.0, 1.0, (rightMode === 'hover' || rightMode === 'pressed') ? 1.0 : 0.96);
        cr.fill();
        cr.restore();

        cr.$dispose();
    }

    _cancelPowerHoverOpen() {
        if (this._powerHoverOpenTimer) {
            GLib.Source.remove(this._powerHoverOpenTimer);
            this._powerHoverOpenTimer = 0;
        }
    }

    _cancelPowerHoverClose() {
        if (this._powerHoverCloseTimer) {
            GLib.Source.remove(this._powerHoverCloseTimer);
            this._powerHoverCloseTimer = 0;
        }
    }

    _clearPowerTimers() {
        this._cancelPowerHoverOpen();
        this._cancelPowerHoverClose();
    }

    _schedulePowerHoverOpen(anchor) {
        this._cancelPowerHoverOpen();
        this._powerHoverOpenTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 360, () => {
            this._powerHoverOpenTimer = 0;
            if (this._isOpen && !this._powerMenu && anchor && anchor.hover)
                this._openPowerMenu(anchor, true);
            return GLib.SOURCE_REMOVE;
        });
    }

    _schedulePowerHoverClose(delayMs = 300) {
        this._cancelPowerHoverClose();
        this._powerHoverCloseTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, delayMs, () => {
            this._powerHoverCloseTimer = 0;
            const onChevron = this._powerChevronBtn ? this._powerChevronBtn.hover : false;
            if (this._powerMenu && !this._powerMenuHover && !onChevron)
                this._closePowerMenu();
            return GLib.SOURCE_REMOVE;
        });
    }

    _launchClassicShutdownDialog(action = null) {
        try {
            if (!this._settings.get_boolean('use-classic-shutdown-dialog'))
                return false;
            const binPath = GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin', 'aero7-shutdown']);
            if (!GLib.file_test(binPath, GLib.FileTest.IS_EXECUTABLE))
                return false;
            const argv = action ? [binPath, `--action=${action}`] : [binPath];
            GLib.spawn_async(null, argv, null, GLib.SpawnFlags.DEFAULT, null);
            return true;
        } catch (e) {
            logError(e, `[Aero7-Glass] Failed to launch aero7-shutdown (${action || 'default'})`);
            return false;
        }
    }

    _triggerPowerAction(action, fallbackFn) {
        if (this._launchClassicShutdownDialog(action))
            return;
        try {
            fallbackFn();
        } catch (e) {
            logError(e, `[Aero7-Glass] Power action fallback failed (${action})`);
        }
    }

    _openPowerMenu(anchor, openedByHover = false) {
        this._closeContextMenu();
        this._cancelAppDrag();
        if (this._powerMenu)
            this._closePowerMenu();

        try {
            this._systemActions.forceUpdate();
        } catch (_e) {
            // Ignore if unavailable
        }

        const menu = new St.BoxLayout({
            style_class: 'aero7-power-menu',
            orientation: Clutter.Orientation.VERTICAL,
            reactive: true,
            track_hover: true,
        });

        const entries = [];
        if (this._systemActions.can_switch_user) {
            entries.push({
                label: this._t('start.switchUser'),
                fn: () => this._triggerPowerAction('switch-user', () => this._systemActions.activateSwitchUser()),
            });
        }
        entries.push({
            label: this._t('start.logoff'),
            fn: () => this._triggerPowerAction('logout', () => this._systemActions.activateLogout()),
        });
        entries.push({
            label: this._t('start.lock'),
            fn: () => this._systemActions.activateLockScreen(),
        });
        entries.push({ sep: true });
        entries.push({
            label: this._t('start.restart'),
            fn: () => this._triggerPowerAction('restart', () => this._systemActions.activateRestart()),
        });
        if (this._systemActions.can_suspend !== false) {
            entries.push({ sep: true });
            entries.push({
                label: this._t('start.sleep'),
                fn: () => this._triggerPowerAction('suspend', () => this._systemActions.activateSuspend()),
            });
        }

        for (const item of entries) {
            if (item.sep) {
                menu.add_child(new St.Widget({
                    style_class: 'aero7-power-menu-sep',
                    x_expand: true,
                }));
                continue;
            }
            const b = new St.Button({
                style_class: 'aero7-power-menu-item',
                x_expand: true,
                x_align: Clutter.ActorAlign.FILL,
                child: new St.Label({
                    style_class: 'aero7-power-menu-label',
                    text: item.label,
                    x_align: Clutter.ActorAlign.START,
                    y_align: Clutter.ActorAlign.CENTER,
                }),
            });
            b.connect('clicked', () => {
                this.close();
                try {
                    item.fn();
                } catch (e) {
                    logError(e, `[Aero7-Glass] Power menu action failed: ${item.label}`);
                }
            });
            menu.add_child(b);
        }

        menu.connect('notify::hover', () => {
            this._powerMenuHover = menu.hover;
            if (this._powerMenuHover) {
                this._cancelPowerHoverClose();
            } else if (this._powerMenuOpenedByHover) {
                this._schedulePowerHoverClose(300);
            }
        });

        this._powerMenu = menu;
        this._powerMenuOpen = true;
        this._powerMenuHover = false;
        this._powerMenuOpenedByHover = openedByHover;
        this._powerOpenedByHoverAt = openedByHover ? GLib.get_monotonic_time() : 0;
        if (this._powerSplitCanvas)
            this._powerSplitCanvas.queue_repaint();

        (this._modalLayer || Main.uiGroup).add_child(menu);

        const [ax, ay] = anchor.get_transformed_position();
        const [aw, ah] = anchor.get_transformed_size();
        const monitor = this._activeMonitor || Main.layoutManager.primaryMonitor;
        const monMetrics = getMonitorMetrics(monitor, this._settings);
        const barH = monitorHasTaskbar(monitor, this._settings) ? monMetrics.taskbarHeight : 0;

        const [, natW] = menu.get_preferred_width(-1);
        const [, natH] = menu.get_preferred_height(-1);
        const menuW = Math.max(monMetrics.startMenu.powerMenuMinWidth, Math.ceil(natW));
        const menuH = Math.ceil(natH);

        // Offset by the 2px outer aura margin so the flyout attaches flush to the visible capsule edge
        let px = Math.round(ax + aw - 1);
        let py = Math.round(ay + ah - 2 - menuH);
        if (monitor) {
            if (px + menuW > monitor.x + monitor.width - 6)
                px = Math.round(ax - menuW + 1);
            px = Math.max(monitor.x + 6, Math.min(px, monitor.x + monitor.width - menuW - 6));
            py = Math.max(monitor.y + 6, Math.min(py, monitor.y + monitor.height - barH - menuH - 4));
        }
        menu.set_position(px, py);
        menu.opacity = 0;
        menu.ease({
            opacity: 255,
            duration: 90,
            mode: Clutter.AnimationMode.EASE_OUT_QUAD,
        });
    }

    _closePowerMenu() {
        this._cancelPowerHoverClose();
        this._powerMenuOpen = false;
        this._powerMenuHover = false;
        this._powerMenuOpenedByHover = false;
        this._powerOpenedByHoverAt = 0;
        if (this._powerMenu) {
            this._powerMenu.destroy();
            this._powerMenu = null;
        }
        if (this._powerSplitCanvas)
            this._powerSplitCanvas.queue_repaint();
    }

    _createAppIcon(app, size) {
        if (typeof app.create_icon_texture === 'function')
            return app.create_icon_texture(size);
        const gicon = typeof app.get_icon === 'function' ? app.get_icon() : null;
        if (gicon)
            return new St.Icon({ gicon, icon_size: size });
        return new St.Icon({ icon_name: 'application-x-executable', icon_size: size });
    }

    _launchApp(app) {
        this._recordRecentApp(app);
        if (typeof app.activate === 'function') {
            app.activate();
        } else if (typeof app.launch === 'function') {
            app.launch([], null);
        } else if (typeof app.open_new_window === 'function') {
            app.open_new_window(-1);
        }
    }

    _enumerateChildrenAsync(gdir, attrs, cancellable) {
        return new Promise((resolve, reject) => {
            gdir.enumerate_children_async(
                attrs,
                Gio.FileQueryInfoFlags.NONE,
                GLib.PRIORITY_DEFAULT_IDLE,
                cancellable,
                (src, res) => {
                    try {
                        resolve(src.enumerate_children_finish(res));
                    } catch (e) {
                        reject(e);
                    }
                }
            );
        });
    }

    _nextFilesAsync(enumerator, count, cancellable) {
        return new Promise((resolve, reject) => {
            enumerator.next_files_async(
                count,
                GLib.PRIORITY_DEFAULT_IDLE,
                cancellable,
                (src, res) => {
                    try {
                        resolve(src.next_files_finish(res) || []);
                    } catch (e) {
                        reject(e);
                    }
                }
            );
        });
    }

    _closeEnumeratorAsync(enumerator) {
        if (!enumerator)
            return;
        try {
            enumerator.close_async(GLib.PRIORITY_DEFAULT_IDLE, null, (src, res) => {
                try { src.close_finish(res); } catch (_e) { /* ignore */ }
            });
        } catch (_e) {
            // Ignore
        }
    }

    _ensureSearchFileCache() {
        if (this._searchFileCache !== null)
            return this._searchFileCache;
        if (!this._searchScanInFlight)
            this._startSearchFileScanAsync();
        return [];
    }

    _startSearchFileScanAsync() {
        this._cancelSearchFileScan();
        const gen = ++this._searchScanGen;
        const cancellable = new Gio.Cancellable();
        this._searchScanCancellable = cancellable;
        this._searchScanInFlight = true;

        const home = GLib.get_home_dir();
        const roots = [
            {
                dir: GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DESKTOP) || `${home}/Desktop`,
                label: 'Desktop',
            },
            {
                dir: GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOCUMENTS) || `${home}/Documents`,
                label: 'Documents',
            },
        ];

        const runScan = async () => {
            const entries = [];
            const seenPaths = new Set();

            const scanDirAsync = async (dirPath, relLabel, depth) => {
                if (this._destroyed || gen !== this._searchScanGen || cancellable.is_cancelled())
                    return;
                if (entries.length >= SEARCH_FILE_SCAN_LIMIT || depth > 1)
                    return;

                const gdir = Gio.File.new_for_path(dirPath);
                let enumerator = null;
                const subDirs = [];
                try {
                    enumerator = await this._enumerateChildrenAsync(
                        gdir,
                        'standard::name,standard::type,standard::content-type',
                        cancellable
                    );
                    while (
                        entries.length < SEARCH_FILE_SCAN_LIMIT &&
                        !this._destroyed &&
                        gen === this._searchScanGen &&
                        !cancellable.is_cancelled()
                    ) {
                        const batch = await this._nextFilesAsync(enumerator, 64, cancellable);
                        if (!batch || batch.length === 0)
                            break;
                        for (const info of batch) {
                            if (entries.length >= SEARCH_FILE_SCAN_LIMIT)
                                break;
                            const name = info.get_name();
                            if (!name || name.startsWith('.'))
                                continue;
                            const fullPath = GLib.build_filenamev([dirPath, name]);
                            if (seenPaths.has(fullPath))
                                continue;
                            seenPaths.add(fullPath);

                            const fileType = info.get_file_type();
                            const isDir = fileType === Gio.FileType.DIRECTORY;
                            const contentType = info.get_content_type() || (isDir ? 'inode/directory' : 'application/octet-stream');
                            entries.push({
                                name,
                                nameLower: name.toLowerCase(),
                                path: fullPath,
                                uri: this._toFileUri(fullPath),
                                isDir,
                                contentType,
                                subtitle: relLabel,
                            });
                            if (isDir && depth < 1)
                                subDirs.push({ path: fullPath, label: `${relLabel}/${name}` });
                        }
                    }
                } catch (_e) {
                    // Ignore inaccessible or cancelled directory
                } finally {
                    this._closeEnumeratorAsync(enumerator);
                }

                for (const sub of subDirs) {
                    if (entries.length >= SEARCH_FILE_SCAN_LIMIT || this._destroyed || gen !== this._searchScanGen || cancellable.is_cancelled())
                        break;
                    await scanDirAsync(sub.path, sub.label, depth + 1);
                }
            };

            for (const root of roots) {
                if (this._destroyed || gen !== this._searchScanGen || cancellable.is_cancelled())
                    return;
                if (root.dir && !seenPaths.has(root.dir))
                    await scanDirAsync(root.dir, root.label, 0);
            }

            if (this._destroyed || gen !== this._searchScanGen || cancellable.is_cancelled())
                return;

            this._searchFileCache = entries;
            this._searchScanInFlight = false;
            this._searchScanCancellable = null;

            if (this._isOpen && this._searchEntry) {
                const curQuery = (this._searchEntry.get_text() || '').trim();
                if (curQuery.length > 0)
                    this._populateApps(this._searchEntry.get_text());
            }
        };

        runScan().catch(() => {
            if (gen === this._searchScanGen)
                this._searchScanInFlight = false;
        });
    }

    _openSearchFile(entry) {
        if (!entry)
            return;
        try {
            if (entry.isDir) {
                const aeroExplorerBin = GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin', 'aero7-explorer']);
                if (GLib.file_test(aeroExplorerBin, GLib.FileTest.IS_EXECUTABLE)) {
                    GLib.spawn_async(null, [aeroExplorerBin, entry.uri], null, GLib.SpawnFlags.DEFAULT, null);
                    return;
                }
            }
            Gio.AppInfo.launch_default_for_uri(entry.uri, null);
        } catch (_e) {
            try {
                GLib.spawn_async(null, ['xdg-open', entry.path], null, GLib.SpawnFlags.SEARCH_PATH, null);
            } catch (_e2) {
                // Ignore
            }
        }
    }

    _isPointInActor(actor, x, y) {
        if (!actor || actor.is_finalized?.() || !actor.visible)
            return false;
        try {
            const [ax, ay] = actor.get_transformed_position();
            const [aw, ah] = actor.get_transformed_size();
            return x >= ax && x <= ax + aw && y >= ay && y <= ay + ah;
        } catch (_e) {
            return false;
        }
    }

    _closeContextMenu() {
        if (this._ctxMenu) {
            try { this._ctxMenu.remove_all_transitions(); } catch (_e) { /* ignore */ }
            try { this._ctxMenu.destroy(); } catch (_e) { /* ignore */ }
            this._ctxMenu = null;
        }
    }

    _runAppAsAdmin(app) {
        const argv = buildAdminExecArgv(app);
        if (!argv || argv.length === 0)
            return false;
        try {
            GLib.spawn_async(null, argv, null, GLib.SpawnFlags.SEARCH_PATH, null);
            return true;
        } catch (e) {
            logError(e, `[Aero7-Glass] Run as administrator failed for ${app?.get_id?.() || 'app'}`);
            return false;
        }
    }

    _openAppFileLocation(app) {
        let targetPath = getDesktopFilePath(app);
        if (!targetPath) {
            try {
                const info = app?.get_app_info?.() || app?.app_info || app;
                const execBin = info?.get_executable?.();
                if (execBin) {
                    targetPath = execBin.startsWith('/')
                        ? execBin
                        : GLib.find_program_in_path(execBin);
                }
            } catch (_e) {
                targetPath = null;
            }
        }
        if (!targetPath)
            return false;

        const dirPath = GLib.path_get_dirname(targetPath);
        if (!dirPath)
            return false;

        try {
            const aeroExplorerBin = GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin', 'aero7-explorer']);
            if (GLib.file_test(aeroExplorerBin, GLib.FileTest.IS_EXECUTABLE)) {
                GLib.spawn_async(null, [aeroExplorerBin, '--select', targetPath], null, GLib.SpawnFlags.DEFAULT, null);
                return true;
            }
            const pathExplorer = GLib.find_program_in_path('aero7-explorer');
            if (pathExplorer) {
                GLib.spawn_async(null, [pathExplorer, '--select', targetPath], null, GLib.SpawnFlags.DEFAULT, null);
                return true;
            }
            Gio.AppInfo.launch_default_for_uri(this._toFileUri(dirPath), null);
            return true;
        } catch (e) {
            logError(e, `[Aero7-Glass] Open file location failed for ${dirPath}`);
            return false;
        }
    }

    _openAppProperties(app) {
        const desktopPath = getDesktopFilePath(app);
        if (desktopPath) {
            try {
                const aeroExplorerBin = GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin', 'aero7-explorer']);
                if (GLib.file_test(aeroExplorerBin, GLib.FileTest.IS_EXECUTABLE)) {
                    GLib.spawn_async(null, [aeroExplorerBin, '--properties', desktopPath], null, GLib.SpawnFlags.DEFAULT, null);
                    return true;
                }
                const pathExplorer = GLib.find_program_in_path('aero7-explorer');
                if (pathExplorer) {
                    GLib.spawn_async(null, [pathExplorer, '--properties', desktopPath], null, GLib.SpawnFlags.DEFAULT, null);
                    return true;
                }
            } catch (e) {
                logError(e, `[Aero7-Glass] Properties launch failed for ${desktopPath}`);
            }
        }

        try {
            const name = app?.get_name?.() || this._t('start.appFallback');
            const info = app?.get_app_info?.() || app?.app_info || app;
            const execLine = info?.get_commandline?.() || info?.get_executable?.() || '';
            const details = [desktopPath, execLine].filter(Boolean).join('\n') || (app?.get_id?.() || '');
            Main.notify(name, details);
            return true;
        } catch (_e) {
            return false;
        }
    }

    _executeDirectCommand(rawQuery) {
        const cmd = String(rawQuery || '').trim();
        if (!cmd)
            return false;
        try {
            const localRun = GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin', 'aero7-run']);
            if (GLib.file_test(localRun, GLib.FileTest.IS_EXECUTABLE)) {
                GLib.spawn_async(null, [localRun, '--exec', cmd], null, GLib.SpawnFlags.DEFAULT, null);
                return true;
            }
            const pathRun = GLib.find_program_in_path('aero7-run');
            if (pathRun) {
                GLib.spawn_async(null, [pathRun, '--exec', cmd], null, GLib.SpawnFlags.DEFAULT, null);
                return true;
            }
        } catch (e) {
            logError(e, `[Aero7-Glass] Failed to invoke aero7-run --exec for "${cmd}"`);
        }

        try {
            if (/^(?:https?|ftps?|mailto|file):/i.test(cmd)) {
                Gio.AppInfo.launch_default_for_uri(cmd, null);
                return true;
            }
            const expanded = cmd === '~'
                ? GLib.get_home_dir()
                : (cmd.startsWith('~/') ? GLib.build_filenamev([GLib.get_home_dir(), cmd.slice(2)]) : cmd);
            if (expanded.startsWith('/') && GLib.file_test(expanded, GLib.FileTest.EXISTS)) {
                if (GLib.file_test(expanded, GLib.FileTest.IS_DIR)) {
                    const aeroExplorerBin = GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin', 'aero7-explorer']);
                    if (GLib.file_test(aeroExplorerBin, GLib.FileTest.IS_EXECUTABLE)) {
                        GLib.spawn_async(null, [aeroExplorerBin, expanded], null, GLib.SpawnFlags.DEFAULT, null);
                        return true;
                    }
                }
                Gio.AppInfo.launch_default_for_uri(this._toFileUri(expanded), null);
                return true;
            }
            GLib.spawn_command_line_async(cmd);
            return true;
        } catch (e) {
            logError(e, `[Aero7-Glass] Direct command execution fallback failed for "${cmd}"`);
            return false;
        }
    }

    _showStartContextMenu(entries, anchorBtn, event = null) {
        this._closeContextMenu();
        this._closePowerMenu();
        this._cancelAppDrag();

        const menu = new St.BoxLayout({
            style_class: 'aero7-start-ctx-menu',
            orientation: Clutter.Orientation.VERTICAL,
            reactive: true,
        });

        for (const item of entries) {
            if (item.sep) {
                menu.add_child(new St.Widget({
                    style_class: 'aero7-power-menu-sep',
                    x_expand: true,
                }));
                continue;
            }
            const lbl = new St.Label({
                text: item.label,
                x_align: Clutter.ActorAlign.START,
                y_align: Clutter.ActorAlign.CENTER,
                style: item.primary ? 'font-weight: bold;' : '',
            });
            const btn = new St.Button({
                style_class: 'aero7-start-ctx-item',
                x_expand: true,
                x_align: Clutter.ActorAlign.FILL,
                child: lbl,
            });
            btn.connect('clicked', () => {
                try {
                    item.fn();
                } catch (e) {
                    logError(e, `[Aero7-Glass] Start Menu context action failed: ${item.label}`);
                }
            });
            menu.add_child(btn);
        }

        this._ctxMenu = menu;
        (this._modalLayer || Main.uiGroup).add_child(menu);

        let px = 0;
        let py = 0;
        if (event && typeof event.get_coords === 'function') {
            [px, py] = event.get_coords();
        } else if (anchorBtn && !anchorBtn.is_finalized?.()) {
            const [ax, ay] = anchorBtn.get_transformed_position();
            const [aw, ah] = anchorBtn.get_transformed_size();
            px = ax + Math.round(aw * 0.5);
            py = ay + Math.round(ah * 0.5);
        }

        const monitor = this._activeMonitor || Main.layoutManager.primaryMonitor;
        const monMetrics = monitor ? getMonitorMetrics(monitor, this._settings) : null;
        const barH = (monitor && monMetrics && monitorHasTaskbar(monitor, this._settings))
            ? monMetrics.taskbarHeight
            : 0;

        const [, natW] = menu.get_preferred_width(-1);
        const [, natH] = menu.get_preferred_height(-1);
        const menuW = Math.max(196, Math.ceil(natW));
        const menuH = Math.ceil(natH);

        let finalX = Math.round(px + 2);
        let finalY = Math.round(py + 2);
        if (monitor) {
            if (finalX + menuW > monitor.x + monitor.width - 6)
                finalX = Math.round(px - menuW - 2);
            if (finalY + menuH > monitor.y + monitor.height - barH - 6)
                finalY = Math.round(py - menuH - 2);
            finalX = Math.max(monitor.x + 6, Math.min(finalX, monitor.x + monitor.width - menuW - 6));
            finalY = Math.max(monitor.y + 6, Math.min(finalY, monitor.y + monitor.height - barH - menuH - 6));
        }

        menu.set_position(finalX, finalY);
        menu.opacity = 0;
        menu.ease({
            opacity: 255,
            duration: 75,
            mode: Clutter.AnimationMode.EASE_OUT_QUAD,
        });
    }

    _launchControlPanelPage(page, fallbackArgv = ['gnome-control-center']) {
        const localBin = GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin', 'aero7-control-panel']);
        if (GLib.file_test(localBin, GLib.FileTest.IS_EXECUTABLE)) {
            if (this._spawnArgv([localBin, '--page', page]))
                return true;
        }
        const pathBin = GLib.find_program_in_path('aero7-control-panel');
        if (pathBin && this._spawnArgv([pathBin, '--page', page]))
            return true;
        return this._spawnArgv(fallbackArgv);
    }

    _openPlaceProperties(placeItem) {
        if (!placeItem)
            return false;
        if (placeItem.placeKind === 'computer')
            return this._launchControlPanelPage('system', ['gnome-control-center', 'system']);
        if (placeItem.placeKind === 'network')
            return this._launchControlPanelPage('network', ['gnome-control-center', 'network']);
        if (placeItem.fsPath) {
            const localBin = GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin', 'aero7-explorer']);
            if (GLib.file_test(localBin, GLib.FileTest.IS_EXECUTABLE)) {
                if (this._spawnArgv([localBin, '--properties', placeItem.fsPath]))
                    return true;
            }
            const pathBin = GLib.find_program_in_path('aero7-explorer');
            if (pathBin && this._spawnArgv([pathBin, '--properties', placeItem.fsPath]))
                return true;
            try {
                Gio.AppInfo.launch_default_for_uri(this._toFileUri(placeItem.fsPath), null);
                return true;
            } catch (_e) {
                return false;
            }
        }
        return false;
    }

    _openComputerManage() {
        const localTaskmgr = GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin', 'aero7-taskmgr']);
        if (GLib.file_test(localTaskmgr, GLib.FileTest.IS_EXECUTABLE)) {
            if (this._spawnArgv([localTaskmgr]))
                return true;
        }
        const pathTaskmgr = GLib.find_program_in_path('aero7-taskmgr');
        if (pathTaskmgr && this._spawnArgv([pathTaskmgr]))
            return true;
        return this._launchControlPanelPage('system', ['gnome-system-monitor']);
    }

    _openPlaceContextMenu(placeItem, anchorBtn, activatePlace, event = null) {
        if (!placeItem || !placeItem.placeKind)
            return;
        const entries = [
            {
                label: this._t('start.ctxOpen'),
                primary: true,
                fn: () => {
                    activatePlace?.();
                },
            },
        ];

        if (placeItem.placeKind === 'computer') {
            entries.push({ sep: true });
            entries.push({
                label: this._t('start.ctxManage'),
                fn: () => {
                    this.close();
                    this._openComputerManage();
                },
            });
            entries.push({
                label: this._t('start.ctxProperties'),
                fn: () => {
                    this.close();
                    this._openPlaceProperties(placeItem);
                },
            });
        } else if (['user', 'documents', 'pictures', 'music', 'downloads', 'network'].includes(placeItem.placeKind)) {
            entries.push({ sep: true });
            entries.push({
                label: this._t('start.ctxProperties'),
                fn: () => {
                    this.close();
                    this._openPlaceProperties(placeItem);
                },
            });
        }

        this._showStartContextMenu(entries, anchorBtn, event);
    }

    _openAppContextMenu(app, anchorBtn, event = null) {
        if (!app)
            return;

        const appId = app.get_id?.() || '';
        const pinnedToStart = appId ? isAppPinnedToStartMenu(this._settings, appId) : false;
        const pinnedToTaskbar = appId ? Boolean(AppFavorites.getAppFavorites()?.isFavorite?.(appId)) : false;

        const entries = [
            {
                label: this._t('start.ctxOpen'),
                primary: true,
                fn: () => {
                    this.close();
                    this._launchApp(app);
                },
            },
            {
                label: this._t('start.ctxRunAdmin'),
                fn: () => {
                    this.close();
                    this._runAppAsAdmin(app);
                },
            },
        ];

        if (appId) {
            entries.push({ sep: true });
            entries.push({
                label: pinnedToStart ? this._t('start.ctxUnpinStart') : this._t('start.ctxPinStart'),
                fn: () => {
                    this._closeContextMenu();
                    if (pinnedToStart)
                        unpinAppFromStartMenu(this._settings, appId);
                    else
                        pinAppToStartMenu(this._settings, appId);
                    this._populateApps(this._searchEntry?.get_text?.() || '', true);
                },
            });
            entries.push({
                label: pinnedToTaskbar ? this._t('start.ctxUnpinTaskbar') : this._t('start.ctxPinTaskbar'),
                fn: () => {
                    this._closeContextMenu();
                    setAppPinnedSilently(appId, !pinnedToTaskbar);
                },
            });
        }

        entries.push({ sep: true });
        entries.push({
            label: this._t('start.ctxOpenLocation'),
            fn: () => {
                this.close();
                this._openAppFileLocation(app);
            },
        });
        entries.push({
            label: this._t('start.ctxProperties'),
            fn: () => {
                this.close();
                this._openAppProperties(app);
            },
        });

        this._showStartContextMenu(entries, anchorBtn, event);
    }

    _beginAppDragCandidate(app, btn, isPinned, event) {
        const appId = app?.get_id?.() || '';
        if (!appId || !event || typeof event.get_coords !== 'function')
            return;
        this._cancelAppDrag();
        const [startX, startY] = event.get_coords();
        this._dragState = {
            app,
            appId,
            sourceBtn: btn,
            isPinned: Boolean(isPinned),
            startX,
            startY,
            active: false,
            ghost: null,
            dropIndicator: null,
            targetIdx: -1,
        };
    }

    _updateAppDrag(evX, evY) {
        const drag = this._dragState;
        if (!drag || !this._appListBox || this._appListBox.is_finalized?.())
            return false;

        if (!drag.active) {
            const dist = Math.hypot(evX - drag.startX, evY - drag.startY);
            if (dist < 6)
                return false;
            drag.active = true;
            this._closeContextMenu();

            const ghostRow = new St.BoxLayout({
                orientation: Clutter.Orientation.HORIZONTAL,
                style: 'background-color: rgba(235, 245, 255, 0.94); border: 1px solid #7da2ce; border-radius: 3px; padding: 3px 10px 3px 6px; spacing: 8px;',
                reactive: false,
            });
            ghostRow.add_child(this._createAppIcon(drag.app, Math.max(20, Math.round((this._appIconSize || 34) * 0.65))));
            const ghostLbl = new St.Label({
                text: drag.app.get_name?.() || this._t('start.appFallback'),
                style: 'color: #1b1b1b; font-size: 9pt;',
                y_align: Clutter.ActorAlign.CENTER,
            });
            ghostRow.add_child(ghostLbl);
            ghostRow.opacity = 215;
            (this._modalLayer || Main.uiGroup).add_child(ghostRow);
            drag.ghost = ghostRow;

            const indicator = new St.Widget({
                height: 2,
                style: 'background-color: #2b7bd6; border-radius: 1px;',
                reactive: false,
                visible: false,
            });
            (this._modalLayer || Main.uiGroup).add_child(indicator);
            drag.dropIndicator = indicator;
        }

        if (drag.ghost && !drag.ghost.is_finalized?.())
            drag.ghost.set_position(Math.round(evX + 10), Math.round(evY - 14));

        const [listX, listY] = this._appListBox.get_transformed_position();
        const [listW] = this._appListBox.get_transformed_size();
        const inHorizontal = evX >= listX - 24 && evX <= listX + listW + 24;

        let dropTop = listY - 8;
        let dropBottom = listY + 56;
        if (this._pinnedSepActor && !this._pinnedSepActor.is_finalized?.()) {
            const [, sepY] = this._pinnedSepActor.get_transformed_position();
            const [, sepH] = this._pinnedSepActor.get_transformed_size();
            dropBottom = sepY + sepH + 14;
        } else if (this._pinnedRows.length > 0) {
            const lastBtn = this._pinnedRows[this._pinnedRows.length - 1]?.btn;
            if (lastBtn && !lastBtn.is_finalized?.()) {
                const [, ly] = lastBtn.get_transformed_position();
                const [, lh] = lastBtn.get_transformed_size();
                dropBottom = ly + lh + 14;
            }
        }

        if (inHorizontal && evY >= dropTop && evY <= dropBottom) {
            let targetIdx = this._pinnedRows.length;
            let lineY = listY + 2;
            for (let i = 0; i < this._pinnedRows.length; i++) {
                const rowBtn = this._pinnedRows[i]?.btn;
                if (!rowBtn || rowBtn.is_finalized?.())
                    continue;
                const [, ry] = rowBtn.get_transformed_position();
                const [, rh] = rowBtn.get_transformed_size();
                if (evY < ry + rh * 0.5) {
                    targetIdx = i;
                    lineY = ry;
                    break;
                }
                lineY = ry + rh;
            }
            drag.targetIdx = targetIdx;
            if (drag.dropIndicator && !drag.dropIndicator.is_finalized?.()) {
                drag.dropIndicator.width = Math.max(40, Math.round(listW - 8));
                drag.dropIndicator.set_position(Math.round(listX + 4), Math.round(lineY - 1));
                drag.dropIndicator.show();
            }
        } else {
            drag.targetIdx = -1;
            if (drag.dropIndicator && !drag.dropIndicator.is_finalized?.())
                drag.dropIndicator.hide();
        }
        return true;
    }

    _finishAppDrag() {
        const drag = this._dragState;
        if (!drag)
            return false;
        const { appId, isPinned, active, targetIdx } = drag;
        this._cancelAppDrag();
        if (!active)
            return false;

        if (targetIdx >= 0 && appId) {
            const changed = isPinned
                ? reorderStartPinned(this._settings, appId, targetIdx)
                : pinAppToStartMenu(this._settings, appId, targetIdx);
            if (changed && this._isOpen && !this._destroyed)
                this._populateApps('');
        }
        return true;
    }

    _cancelAppDrag() {
        const drag = this._dragState;
        this._dragState = null;
        if (!drag)
            return;
        if (drag.ghost) {
            try { drag.ghost.destroy(); } catch (_e) { /* ignore */ }
        }
        if (drag.dropIndicator) {
            try { drag.dropIndicator.destroy(); } catch (_e) { /* ignore */ }
        }
    }

    _toggleAllProgramsFolder(folderId) {
        if (!folderId)
            return;
        if (this._expandedFolders.has(folderId))
            this._expandedFolders.delete(folderId);
        else
            this._expandedFolders.add(folderId);
        this._populateApps(this._searchEntry?.get_text?.() || '', true);
    }

    _addFolderRow(folder, isExpanded, hasNewChild = false) {
        const row = new St.BoxLayout({
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });
        const iconSize = this._allProgIconSize || 20;
        const folderIcon = new St.Icon({
            icon_name: isExpanded ? 'folder-open' : 'folder',
            icon_size: iconSize,
            style_class: 'aero7-start-app-icon aero7-start-allprog-icon',
            y_align: Clutter.ActorAlign.CENTER,
        });
        row.add_child(folderIcon);

        const label = new St.Label({
            style_class: 'aero7-start-app-label aero7-start-allprog-label',
            text: this._t(folder.labelKey),
            y_align: Clutter.ActorAlign.CENTER,
            x_expand: true,
        });
        label.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        row.add_child(label);

        const chevron = new St.Icon({
            icon_name: isExpanded ? 'pan-down-symbolic' : 'pan-end-symbolic',
            icon_size: Math.max(11, Math.round(iconSize * 0.62)),
            y_align: Clutter.ActorAlign.CENTER,
            style: 'color: #4f647a;',
        });
        row.add_child(chevron);

        const activate = () => this._toggleAllProgramsFolder(folder.id);
        const btn = new St.Button({
            style_class: (!isExpanded && hasNewChild)
                ? 'aero7-start-folder-row aero7-start-new-program'
                : 'aero7-start-folder-row',
            x_expand: true,
            x_align: Clutter.ActorAlign.FILL,
            child: row,
        });
        btn._aeroFolderId = folder.id;
        btn._aeroActivate = activate;
        btn.connect('clicked', activate);
        this._appListBox.add_child(btn);
        this._activatableRows.push(btn);
        return btn;
    }

    _addSearchGroupHeader(text) {
        this._appListBox.add_child(new St.Label({
            style_class: 'aero7-start-group-header',
            text,
            x_align: Clutter.ActorAlign.START,
        }));
    }

    _addAppRow(app, compact = false, opts = null) {
        const options = opts && typeof opts === 'object' ? opts : {};
        const extraClass = typeof options.extraClass === 'string' ? options.extraClass.trim() : '';
        const highlightQuery = typeof options.highlightQuery === 'string' ? options.highlightQuery : '';
        const isPinned = Boolean(options.isPinned);
        const draggable = Boolean(options.draggable);

        const row = new St.BoxLayout({
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });
        const iconSize = compact ? (this._allProgIconSize || 20) : (this._appIconSize || 34);
        const icon = this._createAppIcon(app, iconSize);
        icon.add_style_class_name(compact ? 'aero7-start-app-icon aero7-start-allprog-icon' : 'aero7-start-app-icon');
        row.add_child(icon);

        const appName = resolveLocalizedAppName(app, getThemeLang(this._settings)) || app.get_name?.() || this._t('start.appFallback');
        const label = new St.Label({
            style_class: compact ? 'aero7-start-app-label aero7-start-allprog-label' : 'aero7-start-app-label',
            text: appName,
            y_align: Clutter.ActorAlign.CENTER,
            x_expand: true,
        });
        label.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        if (highlightQuery) {
            try {
                label.clutter_text.set_markup(highlightMatchMarkup(appName, highlightQuery));
            } catch (_e) {
                label.text = appName;
            }
        }
        row.add_child(label);

        // Win7 Start Menu Left-Pane Pinned/MFU inline Jump List chevron ('▸')
        let jlData = null;
        let chevronBtn = null;
        if (!compact && !highlightQuery) {
            try {
                const probed = getAppJumpListData(app, this._xbelCache);
                if (probed?.hasAny)
                    jlData = probed;
            } catch (_e) {
                jlData = null;
            }
        }
        if (jlData) {
            chevronBtn = new St.Button({
                style_class: 'aero7-start-jl-chevron',
                reactive: true,
                track_hover: true,
                y_align: Clutter.ActorAlign.CENTER,
                child: new St.Label({
                    text: '▸',
                    y_align: Clutter.ActorAlign.CENTER,
                }),
            });
            row.add_child(chevronBtn);
        }

        const activate = () => {
            if (this._dragState?.active)
                return;
            if (chevronBtn && (chevronBtn.hover || chevronBtn.has_style_pseudo_class?.('active')))
                return;
            this.close();
            this._launchApp(app);
        };
        const styleClasses = [compact ? 'aero7-start-app-btn aero7-start-allprog-btn' : 'aero7-start-app-btn'];
        if (extraClass)
            styleClasses.push(extraClass);
        if (!isPinned && this._mfuStore?.isNewlyInstalled(app))
            styleClasses.push('aero7-start-new-program');

        const btn = new St.Button({
            style_class: styleClasses.join(' '),
            x_expand: true,
            can_focus: true,
            child: row,
        });
        btn._aeroApp = app;
        btn._aeroJumpListData = jlData;
        btn._aeroActivate = activate;

        if (chevronBtn && jlData) {
            chevronBtn.connect('notify::hover', () => {
                if (chevronBtn.hover) {
                    this._scheduleInlineJumpListOpen(app, jlData, btn, WIN7_START_JUMPLIST_HOVER_MS);
                } else {
                    this._cancelJumpListOpen();
                    if (this._inlineJumpListOpen && !this._jlPanelHovered && this._focusRegion !== 'jumplist')
                        this._scheduleInlineJumpListClose(WIN7_START_JUMPLIST_LEAVE_MS);
                }
            });
            chevronBtn.connect('button-press-event', (_c, ev) => {
                if (ev.get_button() === 1) {
                    if (this._inlineJumpListOpen && this._inlineJumpListApp === app)
                        this._closeInlineJumpList();
                    else
                        this._openInlineJumpList(app, jlData, btn, false);
                    return Clutter.EVENT_STOP;
                }
                return Clutter.EVENT_PROPAGATE;
            });
            chevronBtn.connect('clicked', () => {
                if (this._inlineJumpListOpen && this._inlineJumpListApp === app)
                    this._closeInlineJumpList();
                else
                    this._openInlineJumpList(app, jlData, btn, false);
            });
        }

        btn.connect('button-press-event', (_actor, event) => {
            const src = global.stage?.get_event_actor?.(event) ?? event.get_source?.();
            if (chevronBtn && (chevronBtn.hover || (src && (src === chevronBtn || chevronBtn.contains?.(src)))))
                return Clutter.EVENT_PROPAGATE;
            const button = event.get_button();
            if (button === 3) {
                this._openAppContextMenu(app, btn, event);
                return Clutter.EVENT_STOP;
            }
            if (button === 1 && draggable)
                this._beginAppDragCandidate(app, btn, isPinned, event);
            return Clutter.EVENT_PROPAGATE;
        });
        btn.connect('clicked', activate);
        this._appListBox.add_child(btn);
        this._activatableRows.push(btn);
        return btn;
    }

    _addActionResultRow({ iconName, gicon = null, title, subtitle = null, highlightQuery = '', onActivate }) {
        const row = new St.BoxLayout({
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });
        const iconSize = Math.max(22, Math.round((this._appIconSize || 34) * 0.76));
        const ico = new St.Icon({
            style_class: 'aero7-start-app-icon',
            icon_size: iconSize,
            y_align: Clutter.ActorAlign.CENTER,
        });
        if (gicon)
            ico.gicon = gicon;
        else
            ico.icon_name = iconName || 'text-x-generic';
        row.add_child(ico);

        const textCol = new St.BoxLayout({
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_align: Clutter.ActorAlign.CENTER,
        });
        const titleLbl = new St.Label({
            style_class: 'aero7-start-app-label',
            text: title,
            x_align: Clutter.ActorAlign.START,
        });
        titleLbl.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        if (highlightQuery) {
            try {
                titleLbl.clutter_text.set_markup(highlightMatchMarkup(title, highlightQuery));
            } catch (_e) {
                titleLbl.text = title;
            }
        }
        textCol.add_child(titleLbl);

        if (subtitle) {
            const subLbl = new St.Label({
                style_class: 'aero7-start-result-sub',
                text: subtitle,
                x_align: Clutter.ActorAlign.START,
            });
            subLbl.clutter_text.ellipsize = Pango.EllipsizeMode.END;
            textCol.add_child(subLbl);
        }
        row.add_child(textCol);

        const activate = () => {
            this.close();
            onActivate();
        };
        const btn = new St.Button({
            style_class: 'aero7-start-app-btn',
            x_expand: true,
            child: row,
        });
        btn._aeroActivate = activate;
        btn.connect('clicked', activate);
        this._appListBox.add_child(btn);
        this._activatableRows.push(btn);
    }

    _setSelectedRow(idx, scrollIntoView = true) {
        if (!Array.isArray(this._activatableRows) || this._activatableRows.length === 0) {
            this._selectedRowIdx = -1;
            return;
        }
        const prev = this._activatableRows[this._selectedRowIdx];
        if (prev && !prev.is_finalized?.())
            prev.remove_style_class_name('keyboard-selected');

        if (idx < 0 || idx >= this._activatableRows.length) {
            this._selectedRowIdx = -1;
            return;
        }
        this._selectedRowIdx = idx;
        const cur = this._activatableRows[idx];
        if (cur && !cur.is_finalized?.()) {
            cur.add_style_class_name('keyboard-selected');
            if (scrollIntoView)
                this._scrollRowIntoView(cur);
        }
    }

    _moveSelectedRow(delta) {
        const count = this._activatableRows.length;
        if (count === 0)
            return;
        let nextIdx;
        if (this._selectedRowIdx < 0)
            nextIdx = delta > 0 ? 0 : count - 1;
        else
            nextIdx = Math.max(0, Math.min(count - 1, this._selectedRowIdx + delta));
        this._setSelectedRow(nextIdx, true);
    }

    _scrollRowIntoView(rowActor) {
        const vadj = this._getAppScrollVAdjustment();
        if (!vadj || !rowActor || rowActor.is_finalized?.())
            return;
        try {
            const box = rowActor.get_allocation_box();
            if (!box)
                return;
            const top = box.y1;
            const bottom = box.y2;
            const viewTop = vadj.value;
            const viewH = vadj.page_size || 0;
            if (viewH <= 0)
                return;
            const maxVal = Math.max(0, vadj.upper - viewH);
            if (top < viewTop)
                vadj.set_value(Math.max(0, Math.min(maxVal, top)));
            else if (bottom > viewTop + viewH)
                vadj.set_value(Math.max(0, Math.min(maxVal, bottom - viewH)));
            this._syncWin7Scrollbar();
        } catch (_e) {
            // Ignore pre-allocation actor geometry
        }
    }

    _activateSelectedOrFirstRow() {
        const rawQuery = (this._searchEntry?.get_text?.() || '').trim();
        if (this._searchDebounceId) {
            this._clearSearchDebounce();
            this._populateApps(rawQuery);
        }
        if (this._selectedRowIdx >= 0 && this._selectedRowIdx < this._activatableRows.length) {
            const selected = this._activatableRows[this._selectedRowIdx];
            if (selected && typeof selected._aeroActivate === 'function') {
                selected._aeroActivate();
                return;
            }
        }
        if (this._activatableRows.length > 0 && typeof this._activatableRows[0]._aeroActivate === 'function') {
            this._activatableRows[0]._aeroActivate();
            return;
        }
        if (rawQuery.length > 0 && isDirectRunQuery(rawQuery)) {
            this.close();
            this._executeDirectCommand(rawQuery);
            return;
        }
        if (!this._appListBox)
            return;
        for (const child of this._appListBox.get_children()) {
            if (typeof child._aeroActivate === 'function') {
                child._aeroActivate();
                return;
            }
        }
    }

    _isAppListScrollable() {
        const trimmed = (this._searchEntry?.get_text?.() || '').trim();
        return this._showAllPrograms || trimmed.length > 0;
    }

    _getAppRowStep() {
        const trimmed = (this._searchEntry?.get_text?.() || '').trim();
        if (this._showAllPrograms && trimmed.length === 0)
            return Math.max(24, Math.round((this._allProgIconSize || 20) + 6));
        return Math.max(36, Math.round((this._appIconSize || 34) + 8));
    }

    _getAppScrollVAdjustment() {
        if (!this._appScroll)
            return null;
        return this._appScroll.vadjustment ?? this._appScroll.get_vadjustment?.() ?? null;
    }

    _isPointInLeftPane(event) {
        if (!this._leftPane)
            return false;
        const [evX, evY] = event.get_coords();
        const [px, py] = this._leftPane.get_transformed_position();
        const [pw, ph] = this._leftPane.get_transformed_size();
        return evX >= px && evX <= px + pw && evY >= py && evY <= py + ph;
    }

    _scrollAppsByPixels(deltaY) {
        if (!Number.isFinite(deltaY) || deltaY === 0 || !this._isAppListScrollable())
            return false;
        const vadj = this._getAppScrollVAdjustment();
        if (!vadj)
            return false;
        const lower = Number.isFinite(vadj.lower) ? vadj.lower : 0;
        const maxVal = Math.max(lower, (vadj.upper || 0) - (vadj.page_size || 0));
        if (maxVal <= lower)
            return false;
        const next = Math.max(lower, Math.min(maxVal, (vadj.value || 0) + deltaY));
        vadj.set_value(next);
        this._vScrollBarCanvas?.queue_repaint?.();
        return true;
    }

    _scrollAppsByPage(pageFraction) {
        const vadj = this._getAppScrollVAdjustment();
        if (!vadj)
            return false;
        const rowStep = this._getAppRowStep();
        const pagePx = Math.max(rowStep * 4, Math.round((vadj.page_size || 0) * Math.abs(pageFraction)));
        return this._scrollAppsByPixels(pageFraction < 0 ? -pagePx : pagePx);
    }

    _scrollAppsToEdge(toBottom) {
        if (!this._isAppListScrollable())
            return false;
        const vadj = this._getAppScrollVAdjustment();
        if (!vadj)
            return false;
        const lower = Number.isFinite(vadj.lower) ? vadj.lower : 0;
        const maxVal = Math.max(lower, (vadj.upper || 0) - (vadj.page_size || 0));
        vadj.set_value(toBottom ? maxVal : lower);
        this._vScrollBarCanvas?.queue_repaint?.();
        return true;
    }

    _handleScrollEventToApps(event) {
        if (!this._appScroll || !this._isAppListScrollable())
            return false;
        const dir = event.get_scroll_direction();
        const wheelStep = Math.max(48, Math.round(this._getAppRowStep() * 3));
        if (dir === Clutter.ScrollDirection.UP)
            return this._scrollAppsByPixels(-wheelStep);
        if (dir === Clutter.ScrollDirection.DOWN)
            return this._scrollAppsByPixels(wheelStep);
        if (dir === Clutter.ScrollDirection.SMOOTH) {
            const [, dy] = event.get_scroll_delta();
            if (Number.isFinite(dy) && dy !== 0)
                return this._scrollAppsByPixels(dy * wheelStep);
        }
        return false;
    }

    _onLeftPaneScrollEvent(event) {
        if (!this._appScroll || !this._isAppListScrollable())
            return Clutter.EVENT_PROPAGATE;
        this._handleScrollEventToApps(event);
        return Clutter.EVENT_STOP;
    }

    _clearWin7ScrollbarTimers() {
        if (this._sbRepeatDelayId) {
            GLib.Source.remove(this._sbRepeatDelayId);
            this._sbRepeatDelayId = 0;
        }
        if (this._sbRepeatTickId) {
            GLib.Source.remove(this._sbRepeatTickId);
            this._sbRepeatTickId = 0;
        }
        if (this._sbSyncIdleId) {
            GLib.Source.remove(this._sbSyncIdleId);
            this._sbSyncIdleId = 0;
        }
    }

    _teardownWin7Scrollbar() {
        this._clearWin7ScrollbarTimers();
        if (this._sbGrab) {
            try { this._sbGrab.dismiss(); } catch (_e) { /* ignore */ }
            this._sbGrab = null;
        }
        if (this._vScrollAdj && this._vScrollAdjIds.length > 0) {
            for (const sid of this._vScrollAdjIds) {
                try { this._vScrollAdj.disconnect(sid); } catch (_e) { /* ignore */ }
            }
        }
        this._vScrollAdjIds = [];
        this._vScrollAdj = null;
        this._vScrollBarCanvas = null;
        this._sbHoverPart = null;
        this._sbPressedPart = null;
        this._sbDrag = null;
    }

    _bindWin7ScrollbarAdjustment() {
        const vadj = this._getAppScrollVAdjustment();
        if (!vadj)
            return;
        this._vScrollAdj = vadj;
        this._vScrollAdjIds = [
            vadj.connect('notify::value', () => this._syncWin7Scrollbar()),
            vadj.connect('notify::upper', () => this._syncWin7Scrollbar()),
            vadj.connect('notify::page-size', () => this._syncWin7Scrollbar()),
        ];
    }

    _scheduleWin7ScrollbarSync() {
        if (this._sbSyncIdleId) {
            GLib.Source.remove(this._sbSyncIdleId);
            this._sbSyncIdleId = 0;
        }
        this._sbSyncIdleId = GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
            this._sbSyncIdleId = 0;
            this._syncWin7Scrollbar();
            return GLib.SOURCE_REMOVE;
        });
    }

    _syncWin7Scrollbar() {
        const area = this._vScrollBarCanvas;
        if (!area)
            return;
        const vadj = this._getAppScrollVAdjustment();
        const lower = vadj && Number.isFinite(vadj.lower) ? vadj.lower : 0;
        const maxVal = vadj ? Math.max(0, (vadj.upper || 0) - (vadj.page_size || 0) - lower) : 0;
        const show = this._isAppListScrollable() && maxVal > 0.5;
        if (area.visible !== show)
            area.visible = show;
        if (show)
            area.queue_repaint();
    }

    _computeWin7ScrollbarLayout(w, h) {
        const btnH = Math.min(w, Math.floor(h / 3));
        const trackY = btnH + 1;
        const trackH = Math.max(0, h - btnH * 2 - 2);
        const vadj = this._getAppScrollVAdjustment();
        const lower = vadj && Number.isFinite(vadj.lower) ? vadj.lower : 0;
        const upper = vadj ? (vadj.upper || 0) : 0;
        const page = vadj ? (vadj.page_size || 0) : 0;
        const val = vadj ? (vadj.value || 0) : 0;
        const span = Math.max(1, upper - lower);
        const range = Math.max(0, upper - page - lower);
        const minThumbH = Math.min(trackH, Math.max(24, Math.round(w * 1.45)));
        const thumbH = range > 0
            ? Math.max(minThumbH, Math.min(trackH, Math.round(trackH * (page / span))))
            : trackH;
        const travel = Math.max(0, trackH - thumbH);
        const frac = range > 0 ? Math.max(0, Math.min(1, (val - lower) / range)) : 0;
        const thumbY = trackY + Math.round(travel * frac);
        return { btnH, trackY, trackH, thumbY, thumbH, travel, lower, range, val };
    }

    _hitTestWin7Scrollbar(localY, w, h) {
        const lay = this._computeWin7ScrollbarLayout(w, h);
        if (localY < lay.btnH)
            return 'up';
        if (localY >= h - lay.btnH)
            return 'down';
        if (localY >= lay.thumbY && localY <= lay.thumbY + lay.thumbH)
            return 'thumb';
        if (localY < lay.thumbY)
            return 'track-up';
        return 'track-down';
    }

    _startWin7ScrollbarRepeat(stepFn) {
        if (this._sbRepeatDelayId) {
            GLib.Source.remove(this._sbRepeatDelayId);
            this._sbRepeatDelayId = 0;
        }
        if (this._sbRepeatTickId) {
            GLib.Source.remove(this._sbRepeatTickId);
            this._sbRepeatTickId = 0;
        }
        stepFn();
        this._sbRepeatDelayId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 360, () => {
            this._sbRepeatDelayId = 0;
            if (!this._sbPressedPart)
                return GLib.SOURCE_REMOVE;
            this._sbRepeatTickId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 55, () => {
                if (!this._sbPressedPart || !this._isOpen) {
                    this._sbRepeatTickId = 0;
                    return GLib.SOURCE_REMOVE;
                }
                stepFn();
                return GLib.SOURCE_CONTINUE;
            });
            return GLib.SOURCE_REMOVE;
        });
    }

    _updateWin7ScrollbarDrag(stageY) {
        const drag = this._sbDrag;
        if (!drag || drag.travel <= 0 || drag.range <= 0)
            return;
        const vadj = this._getAppScrollVAdjustment();
        if (!vadj)
            return;
        const deltaPx = stageY - drag.startY;
        const deltaVal = (deltaPx / drag.travel) * drag.range;
        const next = Math.max(drag.lower, Math.min(drag.lower + drag.range, drag.startVal + deltaVal));
        vadj.set_value(next);
        this._vScrollBarCanvas?.queue_repaint?.();
    }

    _endWin7ScrollbarInteraction(event = null) {
        if (this._sbRepeatDelayId) {
            GLib.Source.remove(this._sbRepeatDelayId);
            this._sbRepeatDelayId = 0;
        }
        if (this._sbRepeatTickId) {
            GLib.Source.remove(this._sbRepeatTickId);
            this._sbRepeatTickId = 0;
        }
        if (this._sbGrab) {
            try { this._sbGrab.dismiss(); } catch (_e) { /* ignore */ }
            this._sbGrab = null;
        }
        this._sbDrag = null;
        this._sbPressedPart = null;
        const area = this._vScrollBarCanvas;
        if (event && area) {
            const [evX, evY] = event.get_coords();
            const [ax, ay] = area.get_transformed_position();
            const [aw, ah] = area.get_transformed_size();
            if (evX >= ax && evX <= ax + aw && evY >= ay && evY <= ay + ah)
                this._sbHoverPart = this._hitTestWin7Scrollbar(evY - ay, aw, ah);
            else
                this._sbHoverPart = null;
        }
        area?.queue_repaint?.();
    }

    _createWin7Scrollbar() {
        let alive = true;
        const area = new St.DrawingArea({
            style_class: 'aero7-start-win7-scrollbar',
            width: this._scrollbarWidth || 21,
            y_expand: true,
            y_align: Clutter.ActorAlign.FILL,
            reactive: true,
            visible: false,
        });
        area.connect('destroy', () => { alive = false; });
        area.connect('repaint', (a) => {
            if (alive)
                this._paintWin7Scrollbar(a);
        });
        area.connect('motion-event', (_a, event) => {
            const [, evY] = event.get_coords();
            if (this._sbDrag) {
                this._updateWin7ScrollbarDrag(evY);
                return Clutter.EVENT_STOP;
            }
            const [, ay] = area.get_transformed_position();
            const [aw, ah] = area.get_transformed_size();
            const part = this._hitTestWin7Scrollbar(evY - ay, aw, ah);
            if (part !== this._sbHoverPart) {
                this._sbHoverPart = part;
                area.queue_repaint();
            }
            return Clutter.EVENT_PROPAGATE;
        });
        area.connect('leave-event', () => {
            if (!this._sbDrag && this._sbHoverPart !== null) {
                this._sbHoverPart = null;
                area.queue_repaint();
            }
            return Clutter.EVENT_PROPAGATE;
        });
        area.connect('button-press-event', (_a, event) => {
            if (event.get_button() !== Clutter.BUTTON_PRIMARY)
                return Clutter.EVENT_PROPAGATE;
            const [, evY] = event.get_coords();
            const [, ay] = area.get_transformed_position();
            const [aw, ah] = area.get_transformed_size();
            const part = this._hitTestWin7Scrollbar(evY - ay, aw, ah);
            this._sbPressedPart = part;
            this._sbHoverPart = part;
            if (this._sbGrab) {
                try { this._sbGrab.dismiss(); } catch (_e) { /* ignore */ }
                this._sbGrab = null;
            }
            try {
                this._sbGrab = global.stage.grab(area);
            } catch (_e) {
                this._sbGrab = null;
            }
            if (part === 'thumb') {
                const lay = this._computeWin7ScrollbarLayout(aw, ah);
                this._sbDrag = {
                    startY: evY,
                    startVal: lay.val,
                    travel: lay.travel,
                    lower: lay.lower,
                    range: lay.range,
                };
            } else if (part === 'up') {
                this._startWin7ScrollbarRepeat(() => this._scrollAppsByPixels(-this._getAppRowStep()));
            } else if (part === 'down') {
                this._startWin7ScrollbarRepeat(() => this._scrollAppsByPixels(this._getAppRowStep()));
            } else if (part === 'track-up') {
                this._startWin7ScrollbarRepeat(() => this._scrollAppsByPage(-0.85));
            } else if (part === 'track-down') {
                this._startWin7ScrollbarRepeat(() => this._scrollAppsByPage(0.85));
            }
            area.queue_repaint();
            return Clutter.EVENT_STOP;
        });
        area.connect('button-release-event', (_a, event) => {
            this._endWin7ScrollbarInteraction(event);
            return Clutter.EVENT_STOP;
        });
        area.connect('scroll-event', (_a, event) => {
            this._handleScrollEventToApps(event);
            return Clutter.EVENT_STOP;
        });
        return area;
    }

    _paintWin7Scrollbar(area) {
        const [w, h] = area.get_surface_size();
        if (w < 8 || h < 24)
            return;
        const cr = area.get_context();
        cr.setOperator(Cairo.Operator.CLEAR);
        cr.paint();
        cr.setOperator(Cairo.Operator.OVER);

        const lay = this._computeWin7ScrollbarLayout(w, h);
        const barHot = this._sbHoverPart !== null || this._sbDrag !== null || this._sbPressedPart !== null;

        // 1. Neutral metallic-silver vertical track (calibrated to Win7 aero.msstyles IMAGE_727)
        const trackGrad = new Cairo.LinearGradient(0, 0, w, 0);
        trackGrad.addColorStopRGB(0.00, 0.910, 0.910, 0.914);
        trackGrad.addColorStopRGB(0.50, 0.969, 0.969, 0.973);
        trackGrad.addColorStopRGB(1.00, 0.937, 0.937, 0.941);
        cr.setSource(trackGrad);
        cr.rectangle(0, 0, w, h);
        cr.fill();

        // Subtle left track hairline separating list from scrollbar
        cr.setSourceRGB(0.863, 0.875, 0.890);
        cr.rectangle(0, 0, 1, h);
        cr.fill();

        // Helper: 4-stop horizontal Aero glossy split pill (calibrated to aero.msstyles IMAGE_733)
        const fillAeroGlossRect = (rx, ry, rw, rh, mode) => {
            const r = 1.5;
            const splitX = rx + rw * 0.5;
            cr.save();
            roundedRectPath(cr, rx, ry, rw, rh, r, r, r, r);
            cr.clip();

            const leftG = new Cairo.LinearGradient(rx, 0, splitX, 0);
            const rightG = new Cairo.LinearGradient(splitX, 0, rx + rw, 0);
            if (mode === 'active') {
                leftG.addColorStopRGB(0, 0.753, 0.906, 0.976);   // #C0E7F9
                leftG.addColorStopRGB(1, 0.710, 0.894, 0.969);   // #B5E4F7
                rightG.addColorStopRGB(0, 0.435, 0.792, 0.941);  // #6FCAF0
                rightG.addColorStopRGB(1, 0.400, 0.729, 0.867);  // #66BADD
            } else if (mode === 'hover') {
                leftG.addColorStopRGB(0, 0.863, 0.941, 0.984);   // #DCF0FB
                leftG.addColorStopRGB(1, 0.839, 0.933, 0.984);   // #D6EEFB
                rightG.addColorStopRGB(0, 0.663, 0.859, 0.965);  // #A9DBF6
                rightG.addColorStopRGB(1, 0.612, 0.792, 0.890);  // #9CCAE3
            } else if (mode === 'hot-subtle') {
                leftG.addColorStopRGB(0, 0.961, 0.961, 0.965);
                leftG.addColorStopRGB(1, 0.933, 0.933, 0.941);
                rightG.addColorStopRGB(0, 0.898, 0.898, 0.906);
                rightG.addColorStopRGB(1, 0.867, 0.867, 0.875);
            } else {
                leftG.addColorStopRGB(0, 0.945, 0.945, 0.949);   // #F1F1F2
                leftG.addColorStopRGB(1, 0.914, 0.914, 0.922);   // #E9E9EB
                rightG.addColorStopRGB(0, 0.835, 0.835, 0.847);  // #D5D5D8
                rightG.addColorStopRGB(1, 0.753, 0.753, 0.769);  // #C0C0C4
            }
            cr.setSource(leftG);
            cr.rectangle(rx, ry, rw * 0.5, rh);
            cr.fill();
            cr.setSource(rightG);
            cr.rectangle(splitX, ry, rw * 0.5 + 1, rh);
            cr.fill();
            cr.restore();

            // 1px crisp white inner highlight rim
            roundedRectPath(cr, rx + 1.0, ry + 1.0, Math.max(2, rw - 2.0), Math.max(2, rh - 2.0), 1.0, 1.0, 1.0, 1.0);
            if (mode === 'active')
                cr.setSourceRGBA(0.90, 0.97, 1.0, 0.88);
            else if (mode === 'hover')
                cr.setSourceRGBA(0.96, 0.99, 1.0, 0.94);
            else
                cr.setSourceRGBA(1.0, 1.0, 1.0, 0.88);
            cr.setLineWidth(1.0);
            cr.stroke();

            // 1px outer border
            roundedRectPath(cr, rx, ry, rw, rh, r, r, r, r);
            if (mode === 'active')
                cr.setSourceRGB(0.094, 0.349, 0.541);            // #18598A
            else if (mode === 'hover')
                cr.setSourceRGB(0.235, 0.498, 0.694);            // #3C7FB1
            else if (mode === 'hot-subtle')
                cr.setSourceRGB(0.745, 0.745, 0.760);
            else
                cr.setSourceRGB(0.592, 0.592, 0.592);            // #979797
            cr.setLineWidth(1.0);
            cr.stroke();
        };

        // 2. Top ▲ and Bottom ▼ Win7 stepper buttons
        const drawStepper = (by, isUp, partName) => {
            const isPressed = this._sbPressedPart === partName;
            const isHot = this._sbHoverPart === partName;
            const bx = 1.5;
            const bw = Math.max(6, w - 2.5);
            const bh = Math.max(6, lay.btnH - 1.5);
            const ry = isUp ? by + 0.5 : by + 1.0;

            if (isPressed)
                fillAeroGlossRect(bx, ry, bw, bh, 'active');
            else if (isHot)
                fillAeroGlossRect(bx, ry, bw, bh, 'hover');
            else if (barHot)
                fillAeroGlossRect(bx, ry, bw, bh, 'hot-subtle');

            const cx = Math.floor(bx + bw / 2) + 0.5;
            const cy = Math.floor(ry + bh / 2) + 0.5;
            const halfW = Math.max(3.0, Math.round(w * 0.21));
            const triH = Math.max(3.0, Math.round(w * 0.21));
            cr.newPath();
            if (isUp) {
                cr.moveTo(cx, cy - triH * 0.55);
                cr.lineTo(cx + halfW, cy + triH * 0.55);
                cr.lineTo(cx - halfW, cy + triH * 0.55);
            } else {
                cr.moveTo(cx - halfW, cy - triH * 0.55);
                cr.lineTo(cx + halfW, cy - triH * 0.55);
                cr.lineTo(cx, cy + triH * 0.55);
            }
            cr.closePath();
            if (isPressed)
                cr.setSourceRGB(0.06, 0.16, 0.26);
            else if (isHot)
                cr.setSourceRGB(0.11, 0.24, 0.36);
            else
                cr.setSourceRGB(0.32, 0.32, 0.34);
            cr.fill();
        };

        drawStepper(0, true, 'up');
        drawStepper(h - lay.btnH, false, 'down');

        // 3. Glossy Win7 Thumb with 3 center horizontal grip bars (≡)
        if (lay.thumbH >= 10) {
            const tx = 1.5;
            const ty = lay.thumbY + 0.5;
            const tw = Math.max(6, w - 2.5);
            const th = Math.max(10, lay.thumbH - 1.0);
            const thumbMode = (this._sbDrag !== null || this._sbPressedPart === 'thumb')
                ? 'active'
                : (this._sbHoverPart === 'thumb' ? 'hover' : 'normal');
            fillAeroGlossRect(tx, ty, tw, th, thumbMode);

            if (th >= 26) {
                // Calibrated 1:1 to Win7 Ultimate SP1 2K@125% (3 distinct bars at 4px pitch: -4, 0, +4)
                const pitch = w >= 19 ? 4 : 3;
                const gw = Math.max(8, Math.round(tw * 0.44));
                const gx = Math.round(tx + (tw - gw) / 2);
                const cy = Math.round(ty + th / 2) - 1;
                for (const off of [-pitch, 0, pitch]) {
                    // 1px crisp dark top edge (#787777 normal)
                    if (thumbMode === 'active')
                        cr.setSourceRGB(0.059, 0.208, 0.341);
                    else if (thumbMode === 'hover')
                        cr.setSourceRGB(0.125, 0.314, 0.478);
                    else
                        cr.setSourceRGB(0.471, 0.467, 0.467);
                    cr.rectangle(gx, cy + off, gw, 1);
                    cr.fill();

                    // 1px subtle bevel recess (#BEBEBE normal) when 4px pitch gives clean room
                    if (pitch >= 4) {
                        if (thumbMode === 'active')
                            cr.setSourceRGB(0.282, 0.588, 0.784);
                        else if (thumbMode === 'hover')
                            cr.setSourceRGB(0.478, 0.690, 0.839);
                        else
                            cr.setSourceRGB(0.745, 0.745, 0.745);
                        cr.rectangle(gx, cy + off + 1, gw, 1);
                        cr.fill();

                        // 1px crisp bright highlight beneath (#F4F4F5 normal)
                        cr.setSourceRGBA(0.96, 0.96, 0.97, 0.92);
                        cr.rectangle(gx, cy + off + 2, gw, 1);
                        cr.fill();
                    } else {
                        cr.setSourceRGBA(0.96, 0.96, 0.97, 0.90);
                        cr.rectangle(gx, cy + off + 1, gw, 1);
                        cr.fill();
                    }
                }
            }
        }

        cr.$dispose();
    }

    _populateApps(query, preserveScroll = false) {
        if (!this._appListBox)
            return;
        this._closeContextMenu();
        this._cancelAppDrag();
        const prevVadj = this._getAppScrollVAdjustment();
        const savedScrollY = (preserveScroll && prevVadj) ? prevVadj.value : 0;

        this._appListBox.destroy_all_children();
        this._activatableRows = [];
        this._selectedRowIdx = -1;
        this._pinnedRows = [];
        this._pinnedSepActor = null;

        const rawQuery = (query || '').trim();
        const trimmed = rawQuery.toLowerCase();
        if (this._appScroll) {
            const allowScroll = this._showAllPrograms || trimmed.length > 0;
            const vPolicy = allowScroll
                ? St.PolicyType.EXTERNAL
                : St.PolicyType.NEVER;
            if (typeof this._appScroll.set_policy === 'function')
                this._appScroll.set_policy(St.PolicyType.NEVER, vPolicy);
            else
                this._appScroll.vscrollbar_policy = vPolicy;
            const vadj = this._getAppScrollVAdjustment();
            if (vadj && !preserveScroll)
                vadj.set_value(0);
        }
        try {
            this._populateAppsContent(trimmed, rawQuery);
            if (trimmed.length > 0 && this._activatableRows.length > 0)
                this._setSelectedRow(0, false);
        } finally {
            const vadj = this._getAppScrollVAdjustment();
            if (vadj) {
                if (preserveScroll) {
                    const maxScroll = Math.max(0, (vadj.upper || 0) - (vadj.page_size || 0));
                    vadj.set_value(Math.max(0, Math.min(maxScroll, savedScrollY)));
                } else {
                    vadj.set_value(0);
                }
            }
            this._appScroll?.queue_relayout?.();
            this._scheduleWin7ScrollbarSync();
        }
    }

    _populateAppsContent(trimmed, rawQuery = '') {
        const displayQuery = rawQuery || trimmed;
        const resolveShellApps = (infos) => {
            const out = [];
            for (const info of infos) {
                if (!info || !info.should_show?.())
                    continue;
                const id = info.get_id?.();
                const shellApp = id ? this._appSystem.lookup_app(id) : null;
                out.push(shellApp || info);
            }
            return out;
        };

        // 1. Live Grouped Search: Direct Run + Bold-Highlighted Programs + Control Panel + Files (SM-04)
        if (trimmed.length > 0) {
            const allApps = resolveShellApps(this._appSystem.get_installed());
            const matchedApps = allApps.filter(a => {
                const name = (a.get_name?.() || '').toLowerCase();
                const desc = (a.get_description?.() || '').toLowerCase();
                const id = (a.get_id?.() || '').toLowerCase();
                return name.includes(trimmed) || desc.includes(trimmed) || id.includes(trimmed);
            });

            const matchedPages = CONTROL_PANEL_SEARCH_PAGES.filter(p => {
                const localized = this._t(p.titleKey).toLowerCase();
                return localized.includes(trimmed) ||
                    p.page.includes(trimmed) ||
                    p.keywords.toLowerCase().includes(trimmed);
            }).slice(0, 5);

            const filePool = this._ensureSearchFileCache();
            const matchedFiles = filePool
                .filter(f => f.nameLower.includes(trimmed))
                .slice(0, 6);

            const directRun = isDirectRunQuery(displayQuery);
            const hasSecondary = matchedPages.length > 0 || matchedFiles.length > 0 || directRun;
            const shownApps = matchedApps.slice(0, hasSecondary ? 8 : 20);

            if (!directRun && shownApps.length === 0 && matchedPages.length === 0 && matchedFiles.length === 0) {
                this._appListBox.add_child(new St.Label({
                    style_class: 'aero7-start-empty-label',
                    text: this._t('start.noMatch'),
                }));
                return;
            }

            const directRunFirst = directRun && (
                shownApps.length === 0 ||
                displayQuery.includes('/') ||
                displayQuery.startsWith('~') ||
                displayQuery.includes(':') ||
                /\s/.test(displayQuery) ||
                /\.(?:cpl|msc|exe)$/i.test(displayQuery)
            );

            const addDirectRunSection = () => {
                this._addSearchGroupHeader(this._t('start.runCommand'));
                this._addActionResultRow({
                    iconName: 'system-run',
                    title: displayQuery,
                    subtitle: this._t('start.runCommand'),
                    onActivate: () => this._executeDirectCommand(displayQuery),
                });
            };

            if (directRun && directRunFirst)
                addDirectRunSection();

            if (shownApps.length > 0) {
                if (hasSecondary)
                    this._addSearchGroupHeader(this._t('start.searchPrograms'));
                for (const app of shownApps)
                    this._addAppRow(app, false, { highlightQuery: displayQuery });
            }

            if (directRun && !directRunFirst)
                addDirectRunSection();

            if (matchedPages.length > 0) {
                this._addSearchGroupHeader(this._t('start.searchControlPanel'));
                for (const p of matchedPages) {
                    this._addActionResultRow({
                        iconName: p.icon,
                        title: this._t(p.titleKey),
                        subtitle: this._t('start.controlPanel'),
                        highlightQuery: displayQuery,
                        onActivate: () => launchControlPanel(p.page),
                    });
                }
            }

            if (matchedFiles.length > 0) {
                this._addSearchGroupHeader(this._t('start.searchFiles'));
                for (const entry of matchedFiles) {
                    let gicon = null;
                    try {
                        gicon = Gio.content_type_get_icon(entry.contentType);
                    } catch (_e) {
                        gicon = null;
                    }
                    this._addActionResultRow({
                        iconName: entry.isDir ? 'folder' : 'text-x-generic',
                        gicon,
                        title: entry.name,
                        subtitle: entry.subtitle,
                        highlightQuery: displayQuery,
                        onActivate: () => this._openSearchFile(entry),
                    });
                }
            }
            return;
        }

        // 2. All Programs Hierarchical Expandable/Collapsible Win7 Category Tree (SM-03)
        if (this._showAllPrograms) {
            const apps = resolveShellApps(this._appSystem.get_installed());
            const tree = buildAllProgramsTree(apps, getThemeLang(this._settings));
            if (tree.topApps.length === 0 && tree.folders.length === 0) {
                this._appListBox.add_child(new St.Label({
                    style_class: 'aero7-start-empty-label',
                    text: this._t('start.noMatch'),
                }));
                return;
            }
            for (const app of tree.topApps)
                this._addAppRow(app, true);

            for (const folder of tree.folders) {
                const isExpanded = this._expandedFolders.has(folder.id);
                const hasNewChild = folder.apps.some(a => this._mfuStore?.isNewlyInstalled(a));
                this._addFolderRow(folder, isExpanded, hasNewChild);
                if (isExpanded) {
                    for (const app of folder.apps)
                        this._addAppRow(app, true, { extraClass: 'aero7-start-folder-child' });
                }
            }
            return;
        }

        // 3. Default Start Menu Left Pane: Independent Pinned + Frequency-Weighted MFU + New-Program Highlight (SM-02)
        const targetTotal = this._defaultAppCap || 10;
        const seen = new Set();

        const pinnedIds = getStartPinnedIds(this._settings);
        const resolvedPinned = [];
        for (const id of pinnedIds) {
            if (!id || seen.has(id))
                continue;
            const app = this._appSystem.lookup_app(id);
            if (!app || (typeof app.should_show === 'function' && !app.should_show()))
                continue;
            const actualId = app.get_id?.() || id;
            if (seen.has(actualId))
                continue;
            seen.add(actualId);
            resolvedPinned.push(app);
        }

        const mfuResolved = this._mfuStore
            ? this._mfuStore.getRankedApps(this._appSystem, seen, RECENT_APPS_DISPLAY_MAX)
            : [];

        const pinnedCap = Math.max(1, targetTotal - Math.min(mfuResolved.length, 4));
        const pinnedApps = resolvedPinned.slice(0, pinnedCap);
        const mfuCap = Math.max(0, targetTotal - pinnedApps.length);
        const mfuShown = mfuResolved.slice(0, mfuCap);

        const neededExtras = Math.max(0, targetTotal - pinnedApps.length - mfuShown.length);
        let extras = [];
        if (neededExtras > 0) {
            const candidates = resolveShellApps(this._appSystem.get_installed())
                .filter(a => !seen.has(a.get_id?.()));
            const newlyInstalled = [];
            const regular = [];
            for (const app of candidates) {
                if (this._mfuStore?.isNewlyInstalled(app))
                    newlyInstalled.push(app);
                else
                    regular.push(app);
            }
            extras = [...newlyInstalled, ...regular].slice(0, neededExtras);
        }

        const lowerApps = [...mfuShown, ...extras];
        if (pinnedApps.length === 0 && lowerApps.length === 0) {
            this._appListBox.add_child(new St.Label({
                style_class: 'aero7-start-empty-label',
                text: this._t('start.noMatch'),
            }));
            return;
        }

        for (const app of pinnedApps) {
            const btn = this._addAppRow(app, false, { isPinned: true, draggable: true });
            this._pinnedRows.push({ btn, appId: app.get_id?.() || '' });
        }

        if (pinnedApps.length > 0 && lowerApps.length > 0) {
            const sep = new St.Widget({
                style_class: 'aero7-start-left-sep',
                x_expand: true,
            });
            this._pinnedSepActor = sep;
            this._appListBox.add_child(sep);
        }

        for (const app of lowerApps)
            this._addAppRow(app, false, { isPinned: false, draggable: true });
    }

    destroy() {
        this._destroyed = true;
        this._clearAllProgramsHoverTimer();
        this._clearJumpListTimers();
        this._closeInlineJumpList(true);
        this._clearSearchDebounce();
        this._cancelSearchFileScan();
        this._closeContextMenu();
        this._cancelAppDrag();
        if (this._pinnedSettingsSigId && this._settings) {
            try { this._settings.disconnect(this._pinnedSettingsSigId); } catch (_e) { /* ignore */ }
            this._pinnedSettingsSigId = 0;
        }
        if (this._mfuStore) {
            try { this._mfuStore.destroy(); } catch (_e) { /* ignore */ }
            this._mfuStore = null;
        }
        if (this._monitorsChangedId) {
            try { Main.layoutManager.disconnect(this._monitorsChangedId); } catch (_e) { /* ignore */ }
            this._monitorsChangedId = 0;
        }
        if (this._faceReloadTimer) {
            GLib.Source.remove(this._faceReloadTimer);
            this._faceReloadTimer = 0;
        }
        for (const item of this._faceMonitors) {
            try { item.monitor.disconnect(item.sigId); } catch (_e) { /* ignore */ }
            try { item.monitor.cancel(); } catch (_e) { /* ignore */ }
        }
        this._faceMonitors = [];
        this._searchFileCache = null;
        this.close(true);
        this._destroyPooledMenu();
    }
}

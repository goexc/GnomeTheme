// Aero7 Glass - Native StatusNotifierItem (SNI) D-Bus Discovery, ARGB32 Icon & DBusMenu Engine
// Extracted from trayExtrasFlyout.js as part of the shared Shell extension layer.
// Pure GJS Gio.DBus StatusNotifierWatcher client + non-intrusive ALLOW_REPLACEMENT fallback watcher,
// hardened non-symlink icon path resolution, ARGB32 pixmap rendering, and DBusMenu AboutToShow(0) + timestamp.

import Cairo from 'gi://cairo';
import Clutter from 'gi://Clutter';
import GdkPixbuf from 'gi://GdkPixbuf';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import St from 'gi://St';

export const SNI_WATCHER_BUS = 'org.kde.StatusNotifierWatcher';
export const SNI_WATCHER_PATH = '/StatusNotifierWatcher';
export const SNI_WATCHER_IFACE = 'org.kde.StatusNotifierWatcher';
export const SNI_ITEM_IFACES = [
    'org.kde.StatusNotifierItem',
    'org.freedesktop.StatusNotifierItem',
];
export const SNI_DEFAULT_ITEM_PATH = '/StatusNotifierItem';
export const DBUS_MENU_IFACE = 'com.canonical.dbusmenu';
export const SNI_DBUS_TIMEOUT_MS = 2500;
export const SNI_FALLBACK_CLAIM_DELAY_MS = 850;
export const SNI_REFRESH_DEBOUNCE_MS = 120;
export const PINNED_SNI_SETTINGS_KEY = 'pinned-sni-ids';

const SNI_WATCHER_IFACE_XML = `
<node>
  <interface name="org.kde.StatusNotifierWatcher">
    <method name="RegisterStatusNotifierItem">
      <arg name="service" type="s" direction="in"/>
    </method>
    <method name="RegisterStatusNotifierHost">
      <arg name="service" type="s" direction="in"/>
    </method>
    <property name="RegisteredStatusNotifierItems" type="as" access="read"/>
    <property name="IsStatusNotifierHostRegistered" type="b" access="read"/>
    <property name="ProtocolVersion" type="i" access="read"/>
    <signal name="StatusNotifierItemRegistered">
      <arg name="service" type="s"/>
    </signal>
    <signal name="StatusNotifierItemUnregistered">
      <arg name="service" type="s"/>
    </signal>
    <signal name="StatusNotifierHostRegistered"/>
    <signal name="StatusNotifierHostUnregistered"/>
  </interface>
</node>`;

export const SNI_FALLBACK_STRINGS = {
    'tray.sniApps': {
        en: 'App Tray Icons (SNI)',
        'zh-CN': '应用托盘图标 (SNI)',
        'zh-TW': '應用程式系統匣圖示 (SNI)',
        ja: 'アプリ トレイ アイコン (SNI)',
        ko: '앱 트레이 아이콘 (SNI)',
    },
    'tray.pinToTaskbar': {
        en: 'Show icon on taskbar',
        'zh-CN': '固定到任务栏托盘',
        'zh-TW': '釘選到工作列系統匣',
        ja: 'タスクバーに表示',
        ko: '작업 표시줄 트레이에 고정',
    },
    'tray.hideInPopup': {
        en: 'Hide in hidden icons popup',
        'zh-CN': '收纳到隐藏图标气泡',
        'zh-TW': '收納至隱藏圖示氣泡',
        ja: '隠れたインジケーターに収納',
        ko: '숨겨진 아이콘 팝업으로 이동',
    },
    'tray.sniActivate': {
        en: 'Open / Activate',
        'zh-CN': '打开 / 激活',
        'zh-TW': '開啟 / 啟用',
        ja: '開く / アクティブ化',
        ko: '열기 / 활성화',
    },
    'tray.sniSecondaryActivate': {
        en: 'Secondary Action',
        'zh-CN': '次要操作',
        'zh-TW': '次要動作',
        ja: 'セカンダリ操作',
        ko: '보조 동작',
    },
    'tray.sniContextMenu': {
        en: 'App Context Menu',
        'zh-CN': '应用右键菜单',
        'zh-TW': '應用程式右鍵選單',
        ja: 'アプリ メニューを開く',
        ko: '앱 컨텍스트 메뉴',
    },
    'tray.sniPinnedBadge': {
        en: 'Pinned',
        'zh-CN': '已置顶',
        'zh-TW': '已釘選',
        ja: 'ピン留め',
        ko: '고정됨',
    },
};

export function humanizeRoleName(role) {
    return String(role || '')
        .replace(/^appindicator[-:]?(?:legacy:)?/i, '')
        .replace(/^tray[-:]/i, '')
        .replace(/[_-]+/g, ' ')
        .replace(/\b\w/g, c => c.toUpperCase())
        .trim() || 'App';
}

export function unwrapVariant(val) {
    let cur = val;
    let guard = 0;
    while (cur && typeof cur.get_type_string === 'function' && cur.get_type_string() === 'v' && guard < 4) {
        cur = cur.get_variant();
        guard += 1;
    }
    return cur;
}

export function variantToString(val) {
    const v = unwrapVariant(val);
    if (typeof v === 'string')
        return v.trim();
    if (v && typeof v.get_type_string === 'function') {
        const tStr = v.get_type_string();
        if (tStr === 's' || tStr === 'o' || tStr === 'g') {
            try {
                return String(v.get_string()[0] || '').trim();
            } catch (_e) {
                return '';
            }
        }
    }
    return '';
}

export function variantToBool(val) {
    const v = unwrapVariant(val);
    if (typeof v === 'boolean')
        return v;
    if (v && typeof v.get_type_string === 'function' && v.get_type_string() === 'b') {
        try {
            return Boolean(v.get_boolean());
        } catch (_e) {
            return false;
        }
    }
    return false;
}

function parseSniServiceId(rawService, fallbackSender = null) {
    const raw = String(rawService || '').trim();
    if (!raw)
        return null;

    let busName = '';
    let objectPath = SNI_DEFAULT_ITEM_PATH;

    if (raw.startsWith('/')) {
        busName = String(fallbackSender || '').trim();
        objectPath = raw;
    } else {
        const slashIdx = raw.indexOf('/');
        if (slashIdx > 0) {
            busName = raw.slice(0, slashIdx).trim();
            objectPath = raw.slice(slashIdx).trim();
        } else {
            busName = raw;
            objectPath = SNI_DEFAULT_ITEM_PATH;
        }
    }

    if (!busName || /\s/.test(busName) || !objectPath.startsWith('/'))
        return null;

    return {
        serviceKey: `${busName}${objectPath}`,
        busName,
        objectPath,
    };
}

function stripHtmlMarkup(text) {
    if (!text)
        return '';
    return String(text)
        .replace(/<br\s*\/?>/gi, ' ')
        .replace(/<[^>]+>/g, '')
        .replace(/&nbsp;/gi, ' ')
        .replace(/&amp;/gi, '&')
        .replace(/&lt;/gi, '<')
        .replace(/&gt;/gi, '>')
        .replace(/&quot;/gi, '"')
        .replace(/&#39;/gi, "'")
        .replace(/\s+/g, ' ')
        .trim();
}

function extractByteArray(val) {
    const v = unwrapVariant(val);
    if (!v)
        return null;
    if (v instanceof Uint8Array)
        return v;
    if (typeof v.get_data_as_bytes === 'function') {
        try {
            const gbytes = v.get_data_as_bytes();
            return gbytes ? gbytes.toArray() : null;
        } catch (_e) {
            return null;
        }
    }
    if (typeof v.toArray === 'function') {
        try {
            const arr = v.toArray();
            return arr instanceof Uint8Array ? arr : Uint8Array.from(arr);
        } catch (_e) {
            return null;
        }
    }
    if (Array.isArray(v))
        return Uint8Array.from(v);
    return null;
}

function extractBestSniPixmap(variantVal, targetSize = 24) {
    const v = unwrapVariant(variantVal);
    if (!v)
        return null;

    const candidates = [];
    try {
        if (typeof v.n_children === 'function') {
            const n = Math.min(16, v.n_children());
            for (let i = 0; i < n; i++) {
                const entry = v.get_child_value(i);
                if (!entry || typeof entry.n_children !== 'function' || entry.n_children() < 3)
                    continue;
                const w = entry.get_child_value(0).get_int32();
                const h = entry.get_child_value(1).get_int32();
                if (!Number.isInteger(w) || !Number.isInteger(h) || w <= 0 || h <= 0 || w > 512 || h > 512)
                    continue;
                const bytes = extractByteArray(entry.get_child_value(2));
                const needed = w * h * 4;
                if (!bytes || bytes.length < needed)
                    continue;
                let hasVisiblePixel = false;
                for (let p = 0; p < needed; p += 4) {
                    if (bytes[p] > 0) {
                        hasVisiblePixel = true;
                        break;
                    }
                }
                if (hasVisiblePixel)
                    candidates.push({ width: w, height: h, bytes });
            }
        }
    } catch (_e) {
        return null;
    }

    if (candidates.length === 0)
        return null;

    candidates.sort((a, b) => Math.max(a.width, a.height) - Math.max(b.width, b.height));
    for (const c of candidates) {
        if (Math.max(c.width, c.height) >= targetSize)
            return c;
    }
    return candidates[candidates.length - 1];
}

function pixmapToGIcon(pixmap) {
    if (!pixmap || !pixmap.bytes || pixmap.width <= 0 || pixmap.height <= 0)
        return null;
    const needed = pixmap.width * pixmap.height * 4;
    if (pixmap.bytes.length < needed)
        return null;
    try {
        // SNI IconPixmap uses ARGB32 in network byte order ([A, R, G, B]); convert to straight RGBA
        const src = pixmap.bytes;
        const rgba = new Uint8Array(needed);
        for (let i = 0; i < needed; i += 4) {
            rgba[i] = src[i + 1];
            rgba[i + 1] = src[i + 2];
            rgba[i + 2] = src[i + 3];
            rgba[i + 3] = src[i];
        }
        const pixbuf = GdkPixbuf.Pixbuf.new_from_bytes(
            GLib.Bytes.new(rgba),
            GdkPixbuf.Colorspace.RGB,
            true,
            8,
            pixmap.width,
            pixmap.height,
            pixmap.width * 4
        );
        if (!pixbuf)
            return null;
        try {
            const [ok, pngBuf] = pixbuf.save_to_bufferv('png', [], []);
            if (ok && pngBuf && pngBuf.length > 0)
                return Gio.BytesIcon.new(GLib.Bytes.new(pngBuf));
        } catch (_e) {
            // Fall through to GdkPixbuf as Gio.Icon
        }
        if (pixbuf instanceof Gio.Icon)
            return pixbuf;
    } catch (_e) {
        return null;
    }
    return null;
}

function createPixmapCairoWidget(pixmap, displaySize = 20) {
    const size = Math.max(12, Math.round(displaySize));
    const area = new St.DrawingArea({
        width: size,
        height: size,
        x_align: Clutter.ActorAlign.CENTER,
        y_align: Clutter.ActorAlign.CENTER,
    });
    area.connect('repaint', (drawingArea) => {
        const cr = drawingArea.get_context();
        try {
            const [aw, ah] = drawingArea.get_surface_size();
            const surfW = aw || size;
            const surfH = ah || size;
            const dstW = Math.max(1, Math.min(32, Math.round(surfW)));
            const dstH = Math.max(1, Math.min(32, Math.round(surfH)));
            const srcW = pixmap.width;
            const srcH = pixmap.height;
            const data = pixmap.bytes;
            const cellW = surfW / dstW;
            const cellH = surfH / dstH;

            cr.setOperator(Cairo.Operator.CLEAR);
            cr.paint();
            cr.setOperator(Cairo.Operator.OVER);

            for (let dy = 0; dy < dstH; dy++) {
                const sy = Math.min(srcH - 1, Math.floor(((dy + 0.5) * srcH) / dstH));
                let dx = 0;
                while (dx < dstW) {
                    const sx = Math.min(srcW - 1, Math.floor(((dx + 0.5) * srcW) / dstW));
                    const off = (sy * srcW + sx) * 4;
                    const a = data[off];
                    if (a === 0) {
                        dx += 1;
                        continue;
                    }
                    const r = data[off + 1];
                    const g = data[off + 2];
                    const b = data[off + 3];
                    let run = 1;
                    while (dx + run < dstW) {
                        const nsx = Math.min(srcW - 1, Math.floor(((dx + run + 0.5) * srcW) / dstW));
                        const noff = (sy * srcW + nsx) * 4;
                        if (data[noff] === a && data[noff + 1] === r &&
                            data[noff + 2] === g && data[noff + 3] === b) {
                            run += 1;
                        } else {
                            break;
                        }
                    }
                    cr.setSourceRGBA(r / 255, g / 255, b / 255, a / 255);
                    cr.rectangle(dx * cellW, dy * cellH, run * cellW + 0.15, cellH + 0.15);
                    cr.fill();
                    dx += run;
                }
            }
        } catch (_e) {
            // Gracefully ignore malformed pixmap frames
        } finally {
            cr.$dispose();
        }
    });
    return area;
}

function _getStandardIconRoots() {
    const home = GLib.get_home_dir();
    return [
        '/usr/share/icons',
        '/usr/share/pixmaps',
        '/usr/local/share/icons',
        '/usr/local/share/pixmaps',
        '/var/lib/flatpak/exports/share/icons',
        GLib.build_filenamev([home, '.local', 'share', 'icons']),
        GLib.build_filenamev([home, '.icons']),
        GLib.build_filenamev([home, '.local', 'share', 'flatpak', 'exports', 'share', 'icons']),
    ];
}

function _isSafeNonSymlinkFile(filePath, expectedType = Gio.FileType.REGULAR) {
    if (!filePath || typeof filePath !== 'string' || !filePath.startsWith('/'))
        return false;
    try {
        const gfile = Gio.File.new_for_path(filePath);
        const info = gfile.query_info(
            'standard::type,standard::is-symlink',
            Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS,
            null
        );
        if (!info || info.get_is_symlink())
            return false;
        return info.get_file_type() === expectedType;
    } catch (_e) {
        return false;
    }
}

function _isPathWithinRoot(candidatePath, rootDir) {
    if (!candidatePath || !rootDir || !rootDir.startsWith('/'))
        return false;
    try {
        const canonCand = GLib.canonicalize_filename(candidatePath, null);
        const canonRoot = GLib.canonicalize_filename(rootDir, null);
        if (!canonCand || !canonRoot)
            return false;
        const prefix = canonRoot.endsWith('/') ? canonRoot : `${canonRoot}/`;
        return canonCand.startsWith(prefix);
    } catch (_e) {
        return false;
    }
}

function _isAllowedSniAbsoluteIconPath(iconPath, iconThemePath = '') {
    if (!iconPath || typeof iconPath !== 'string' || !iconPath.startsWith('/') || iconPath.includes('..'))
        return false;
    if (!/\.(png|svg|xpm|ico)$/i.test(iconPath))
        return false;
    if (!_isSafeNonSymlinkFile(iconPath, Gio.FileType.REGULAR))
        return false;

    const roots = _getStandardIconRoots();
    if (iconThemePath && iconThemePath.startsWith('/') && !iconThemePath.includes('..') &&
        _isSafeNonSymlinkFile(iconThemePath, Gio.FileType.DIRECTORY)) {
        roots.push(iconThemePath);
    }
    return roots.some((root) => _isPathWithinRoot(iconPath, root));
}

function findIconFileInThemePath(themePath, iconName) {
    if (!themePath || !iconName || !themePath.startsWith('/') ||
        themePath.includes('..') || iconName.includes('..') || iconName.includes('/'))
        return null;
    if (!_isSafeNonSymlinkFile(themePath, Gio.FileType.DIRECTORY))
        return null;

    const exts = /\.(png|svg|xpm|ico)$/i.test(iconName) ? [''] : ['.svg', '.png', ''];
    const dirs = [
        themePath,
        GLib.build_filenamev([themePath, 'hicolor', 'scalable', 'apps']),
        GLib.build_filenamev([themePath, 'hicolor', '32x32', 'apps']),
        GLib.build_filenamev([themePath, 'hicolor', '24x24', 'apps']),
        GLib.build_filenamev([themePath, 'hicolor', '22x22', 'apps']),
        GLib.build_filenamev([themePath, 'hicolor', '48x48', 'apps']),
    ];
    for (const dir of dirs) {
        for (const ext of exts) {
            const candidate = GLib.build_filenamev([dir, `${iconName}${ext}`]);
            try {
                if (_isPathWithinRoot(candidate, themePath) &&
                    _isSafeNonSymlinkFile(candidate, Gio.FileType.REGULAR))
                    return Gio.FileIcon.new(Gio.File.new_for_path(candidate));
            } catch (_e) {
                // Continue
            }
        }
    }
    return null;
}

export function createSniIconActor(item, iconSize = 20, stageSize = 20, styleClass = 'aero7-hidden-tile-icon') {
    try {
        if (item?.iconName) {
            if (item.iconName.startsWith('/')) {
                if (_isAllowedSniAbsoluteIconPath(item.iconName, item.iconThemePath)) {
                    return new St.Icon({
                        style_class: styleClass,
                        gicon: Gio.FileIcon.new(Gio.File.new_for_path(item.iconName)),
                        icon_size: iconSize,
                        x_align: Clutter.ActorAlign.CENTER,
                    });
                }
            } else if (item.iconThemePath) {
                const fileIcon = findIconFileInThemePath(item.iconThemePath, item.iconName);
                if (fileIcon) {
                    return new St.Icon({
                        style_class: styleClass,
                        gicon: fileIcon,
                        icon_size: iconSize,
                        x_align: Clutter.ActorAlign.CENTER,
                    });
                }
            }
        }
        if (item?.pixmap && !item.pixmapGIcon)
            item.pixmapGIcon = pixmapToGIcon(item.pixmap);
        if (item?.pixmapGIcon) {
            return new St.Icon({
                style_class: styleClass,
                gicon: item.pixmapGIcon,
                icon_size: iconSize,
                x_align: Clutter.ActorAlign.CENTER,
            });
        }
        if (item?.pixmap)
            return createPixmapCairoWidget(item.pixmap, stageSize);
        if (item?.iconName && !item.iconName.startsWith('/')) {
            return new St.Icon({
                style_class: styleClass,
                icon_name: item.iconName,
                icon_size: iconSize,
                x_align: Clutter.ActorAlign.CENTER,
            });
        }
    } catch (_e) {
        // Fall back to generic symbolic icon below
    }
    return new St.Icon({
        style_class: styleClass,
        icon_name: 'application-x-executable-symbolic',
        icon_size: iconSize,
        x_align: Clutter.ActorAlign.CENTER,
    });
}

function parseSniToolTip(val) {
    const v = unwrapVariant(val);
    if (!v || typeof v.n_children !== 'function' || v.n_children() < 4)
        return { title: '', body: '' };
    try {
        const title = stripHtmlMarkup(variantToString(v.get_child_value(2)));
        const body = stripHtmlMarkup(variantToString(v.get_child_value(3)));
        return { title, body };
    } catch (_e) {
        return { title: '', body: '' };
    }
}

function parseSniPropertiesDict(dictVariant) {
    const out = {
        id: '',
        title: '',
        status: 'Active',
        category: '',
        iconName: '',
        attentionIconName: '',
        iconThemePath: '',
        pixmap: null,
        attentionPixmap: null,
        tooltipTitle: '',
        tooltipBody: '',
        menuPath: '',
        itemIsMenu: false,
        xAyatanaLabel: '',
    };

    if (!dictVariant || typeof dictVariant.n_children !== 'function')
        return out;

    try {
        const n = dictVariant.n_children();
        for (let i = 0; i < n; i++) {
            const entry = dictVariant.get_child_value(i);
            if (!entry || entry.n_children() < 2)
                continue;
            const key = variantToString(entry.get_child_value(0));
            const rawVal = entry.get_child_value(1);
            switch (key) {
            case 'Id':
                out.id = variantToString(rawVal);
                break;
            case 'Title':
                out.title = stripHtmlMarkup(variantToString(rawVal));
                break;
            case 'Status':
                out.status = variantToString(rawVal) || 'Active';
                break;
            case 'Category':
                out.category = variantToString(rawVal);
                break;
            case 'IconName':
                out.iconName = variantToString(rawVal);
                break;
            case 'AttentionIconName':
                out.attentionIconName = variantToString(rawVal);
                break;
            case 'IconThemePath':
                out.iconThemePath = variantToString(rawVal);
                break;
            case 'IconPixmap':
                out.pixmap = extractBestSniPixmap(rawVal, 24);
                break;
            case 'AttentionIconPixmap':
                out.attentionPixmap = extractBestSniPixmap(rawVal, 24);
                break;
            case 'ToolTip': {
                const tt = parseSniToolTip(rawVal);
                out.tooltipTitle = tt.title;
                out.tooltipBody = tt.body;
                break;
            }
            case 'Menu':
                out.menuPath = variantToString(rawVal);
                break;
            case 'ItemIsMenu':
                out.itemIsMenu = variantToBool(rawVal);
                break;
            case 'XAyatanaLabel':
            case 'Label':
                out.xAyatanaLabel = stripHtmlMarkup(variantToString(rawVal));
                break;
            default:
                break;
            }
        }
    } catch (_e) {
        // Keep partially parsed properties
    }
    return out;
}

/**
 * Pure-GJS asynchronous StatusNotifierItem (SNI) DBus discovery & lightweight fallback watcher.
 */
export class SniTrayWatcher {
    constructor(options = {}) {
        this._onChanged = typeof options.onChanged === 'function' ? options.onChanged : null;
        this._allowFallbackWatcher = options.allowFallbackWatcher !== false;

        this._destroyed = false;
        this._cancellable = new Gio.Cancellable();
        this._mode = 'idle'; // 'idle' | 'external' | 'fallback'
        this._extWatcherOwner = null;
        this._watcherNameWatchId = 0;
        this._extWatcherSubIds = [];

        this._fallbackDelayTimerId = 0;
        this._ownNameId = 0;
        this._exportedWatcher = null;
        this._nameOwnerSubId = 0;
        this._fallbackItems = new Map();
        this._fallbackHosts = new Set();

        this._items = new Map();
        this._refreshTimers = new Map();

        this._startWatching();
    }

    get mode() {
        return this._mode;
    }

    getItems() {
        const list = [];
        for (const item of this._items.values()) {
            if (!item || item.status === 'Passive')
                continue;
            list.push(item);
        }
        return list;
    }

    _emitChanged() {
        if (this._destroyed || !this._onChanged)
            return;
        try {
            this._onChanged();
        } catch (_e) {
            // Ignore listener errors
        }
    }

    _startWatching() {
        if (this._destroyed || this._watcherNameWatchId)
            return;
        try {
            this._watcherNameWatchId = Gio.bus_watch_name_on_connection(
                Gio.DBus.session,
                SNI_WATCHER_BUS,
                Gio.BusNameWatcherFlags.NONE,
                (conn, _name, nameOwner) => this._onWatcherAppeared(conn, nameOwner),
                () => this._onWatcherVanished()
            );
        } catch (e) {
            logError(e, '[Aero7-Glass] Could not watch org.kde.StatusNotifierWatcher');
        }
    }

    _cancelFallbackDelay() {
        if (this._fallbackDelayTimerId) {
            GLib.Source.remove(this._fallbackDelayTimerId);
            this._fallbackDelayTimerId = 0;
        }
    }

    _clearExternalWatcherSubs() {
        for (const subId of this._extWatcherSubIds) {
            try {
                Gio.DBus.session.signal_unsubscribe(subId);
            } catch (_e) {
                // Ignore
            }
        }
        this._extWatcherSubIds = [];
        this._extWatcherOwner = null;
    }

    _onWatcherAppeared(conn, nameOwner) {
        if (this._destroyed)
            return;
        this._cancelFallbackDelay();

        const selfName = conn?.get_unique_name?.();
        if (nameOwner && selfName && nameOwner === selfName)
            return;

        this._stopFallbackWatcher();
        this._clearExternalWatcherSubs();
        this._pruneItemsBySource('fallback');

        this._mode = 'external';
        this._extWatcherOwner = nameOwner || SNI_WATCHER_BUS;

        const targetSender = nameOwner || null;
        try {
            const regSubId = Gio.DBus.session.signal_subscribe(
                targetSender,
                SNI_WATCHER_IFACE,
                'StatusNotifierItemRegistered',
                SNI_WATCHER_PATH,
                null,
                Gio.DBusSignalFlags.NONE,
                (_c, _s, _p, _i, _sig, params) => {
                    if (this._destroyed || !params || params.n_children() < 1)
                        return;
                    const rawSvc = variantToString(params.get_child_value(0));
                    const parsed = parseSniServiceId(rawSvc);
                    if (parsed)
                        this._upsertItem(parsed.serviceKey, parsed.busName, parsed.objectPath, 'external');
                }
            );
            this._extWatcherSubIds.push(regSubId);

            const unregSubId = Gio.DBus.session.signal_subscribe(
                targetSender,
                SNI_WATCHER_IFACE,
                'StatusNotifierItemUnregistered',
                SNI_WATCHER_PATH,
                null,
                Gio.DBusSignalFlags.NONE,
                (_c, _s, _p, _i, _sig, params) => {
                    if (this._destroyed || !params || params.n_children() < 1)
                        return;
                    const rawSvc = variantToString(params.get_child_value(0));
                    this._removeItemByRawService(rawSvc);
                }
            );
            this._extWatcherSubIds.push(unregSubId);
        } catch (e) {
            logError(e, '[Aero7-Glass] Could not subscribe to external SNI Watcher signals');
        }

        const hostId = `org.aero7.StatusNotifierHost-${GLib.get_real_time()}`;
        try {
            Gio.DBus.session.call(
                this._extWatcherOwner,
                SNI_WATCHER_PATH,
                SNI_WATCHER_IFACE,
                'RegisterStatusNotifierHost',
                new GLib.Variant('(s)', [hostId]),
                null,
                Gio.DBusCallFlags.NONE,
                SNI_DBUS_TIMEOUT_MS,
                this._cancellable,
                (c, res) => {
                    try { c.call_finish(res); } catch (_e) { /* optional */ }
                }
            );
        } catch (_e) {
            // Optional host registration
        }

        this._queryExternalWatcherItems(this._extWatcherOwner);
    }

    _queryExternalWatcherItems(watcherOwner) {
        if (this._destroyed)
            return;
        try {
            Gio.DBus.session.call(
                watcherOwner || SNI_WATCHER_BUS,
                SNI_WATCHER_PATH,
                'org.freedesktop.DBus.Properties',
                'Get',
                new GLib.Variant('(ss)', [SNI_WATCHER_IFACE, 'RegisteredStatusNotifierItems']),
                null,
                Gio.DBusCallFlags.NONE,
                SNI_DBUS_TIMEOUT_MS,
                this._cancellable,
                (conn, res) => {
                    if (this._destroyed || this._cancellable.is_cancelled())
                        return;
                    try {
                        const reply = conn.call_finish(res);
                        if (!reply || reply.n_children() < 1)
                            return;
                        const arrVar = unwrapVariant(reply.get_child_value(0));
                        const seenKeys = new Set();
                        if (arrVar && typeof arrVar.n_children === 'function') {
                            const n = arrVar.n_children();
                            for (let i = 0; i < n; i++) {
                                const rawSvc = variantToString(arrVar.get_child_value(i));
                                const parsed = parseSniServiceId(rawSvc);
                                if (parsed) {
                                    seenKeys.add(parsed.serviceKey);
                                    this._upsertItem(parsed.serviceKey, parsed.busName, parsed.objectPath, 'external');
                                }
                            }
                        }
                        for (const [key, item] of [...this._items.entries()]) {
                            if (item.source === 'external' && !seenKeys.has(key))
                                this._removeItem(key);
                        }
                    } catch (_e) {
                        // External watcher may have vanished mid-call
                    }
                }
            );
        } catch (_e) {
            // Ignore
        }
    }

    _onWatcherVanished() {
        if (this._destroyed)
            return;
        this._clearExternalWatcherSubs();
        this._pruneItemsBySource('external');
        if (this._mode === 'external')
            this._mode = 'idle';

        if (!this._allowFallbackWatcher || this._ownNameId)
            return;

        this._cancelFallbackDelay();
        this._fallbackDelayTimerId = GLib.timeout_add(
            GLib.PRIORITY_DEFAULT,
            SNI_FALLBACK_CLAIM_DELAY_MS,
            () => {
                this._fallbackDelayTimerId = 0;
                if (!this._destroyed && this._mode === 'idle' && !this._ownNameId)
                    this._startFallbackWatcher();
                return GLib.SOURCE_REMOVE;
            }
        );
    }

    _startFallbackWatcher() {
        if (this._destroyed || this._ownNameId)
            return;

        try {
            this._ownNameId = Gio.bus_own_name_on_connection(
                Gio.DBus.session,
                SNI_WATCHER_BUS,
                Gio.BusNameOwnerFlags.ALLOW_REPLACEMENT,
                (conn) => this._onFallbackNameAcquired(conn),
                () => this._onFallbackNameLost()
            );
        } catch (e) {
            logError(e, '[Aero7-Glass] Could not start lightweight fallback SNI Watcher');
            this._ownNameId = 0;
        }
    }

    _onFallbackNameAcquired(conn) {
        if (this._destroyed) {
            this._stopFallbackWatcher();
            return;
        }
        this._mode = 'fallback';

        const self = this;
        const watcherImpl = {
            RegisterStatusNotifierItemAsync(params, invocation) {
                const rawSvc = Array.isArray(params) ? params[0] : '';
                const sender = invocation?.get_sender?.() || '';
                const parsed = parseSniServiceId(rawSvc, sender);
                if (parsed && !self._destroyed) {
                    self._fallbackItems.set(parsed.serviceKey, {
                        busName: parsed.busName,
                        objectPath: parsed.objectPath,
                        ownerBus: sender || parsed.busName,
                    });
                    self._emitFallbackWatcherSignal('StatusNotifierItemRegistered', parsed.serviceKey);
                    self._emitFallbackItemsProperty();
                    self._upsertItem(parsed.serviceKey, parsed.busName, parsed.objectPath, 'fallback');
                }
                try {
                    invocation.return_value(null);
                } catch (_e) {
                    // Ignore
                }
            },
            RegisterStatusNotifierHostAsync(params, invocation) {
                const hostSvc = String(Array.isArray(params) ? params[0] : '').trim();
                if (hostSvc && !self._destroyed) {
                    self._fallbackHosts.add(hostSvc);
                    try {
                        self._exportedWatcher?.emit_signal('StatusNotifierHostRegistered', null);
                    } catch (_e) {
                        // Ignore
                    }
                }
                try {
                    invocation.return_value(null);
                } catch (_e) {
                    // Ignore
                }
            },
            get RegisteredStatusNotifierItems() {
                return [...self._fallbackItems.keys()];
            },
            get IsStatusNotifierHostRegistered() {
                return true;
            },
            get ProtocolVersion() {
                return 0;
            },
        };

        try {
            this._exportedWatcher = Gio.DBusExportedObject.wrapJSObject(SNI_WATCHER_IFACE_XML, watcherImpl);
            this._exportedWatcher.export(conn, SNI_WATCHER_PATH);
            try {
                this._exportedWatcher.emit_signal('StatusNotifierHostRegistered', null);
            } catch (_e) {
                // Ignore
            }
        } catch (e) {
            logError(e, '[Aero7-Glass] Failed to export fallback SNI Watcher object');
            this._stopFallbackWatcher();
            return;
        }

        if (!this._nameOwnerSubId) {
            try {
                this._nameOwnerSubId = Gio.DBus.session.signal_subscribe(
                    'org.freedesktop.DBus',
                    'org.freedesktop.DBus',
                    'NameOwnerChanged',
                    '/org/freedesktop/DBus',
                    null,
                    Gio.DBusSignalFlags.NONE,
                    (_c, _s, _p, _i, _sig, params) => {
                        if (this._destroyed || !params || params.n_children() < 3)
                            return;
                        const name = variantToString(params.get_child_value(0));
                        const oldOwner = variantToString(params.get_child_value(1));
                        const newOwner = variantToString(params.get_child_value(2));
                        if (newOwner)
                            return;
                        let removedAny = false;
                        for (const [serviceKey, meta] of [...this._fallbackItems.entries()]) {
                            if (meta.busName === name || meta.ownerBus === name ||
                                (oldOwner && (meta.busName === oldOwner || meta.ownerBus === oldOwner))) {
                                this._fallbackItems.delete(serviceKey);
                                this._emitFallbackWatcherSignal('StatusNotifierItemUnregistered', serviceKey);
                                this._removeItem(serviceKey);
                                removedAny = true;
                            }
                        }
                        if (removedAny)
                            this._emitFallbackItemsProperty();
                    }
                );
            } catch (_e) {
                this._nameOwnerSubId = 0;
            }
        }
    }

    _emitFallbackWatcherSignal(signalName, serviceKey) {
        if (!this._exportedWatcher)
            return;
        try {
            this._exportedWatcher.emit_signal(signalName, new GLib.Variant('(s)', [serviceKey]));
        } catch (_e) {
            // Ignore
        }
    }

    _emitFallbackItemsProperty() {
        if (!this._exportedWatcher)
            return;
        try {
            this._exportedWatcher.emit_property_changed(
                'RegisteredStatusNotifierItems',
                new GLib.Variant('as', [...this._fallbackItems.keys()])
            );
        } catch (_e) {
            // Ignore
        }
    }

    _onFallbackNameLost() {
        this._stopFallbackWatcher();
        if (!this._destroyed && this._mode === 'fallback')
            this._mode = 'idle';
    }

    _stopFallbackWatcher() {
        if (this._nameOwnerSubId) {
            try { Gio.DBus.session.signal_unsubscribe(this._nameOwnerSubId); } catch (_e) { /* ignore */ }
            this._nameOwnerSubId = 0;
        }
        if (this._exportedWatcher) {
            try { this._exportedWatcher.unexport(); } catch (_e) { /* ignore */ }
            this._exportedWatcher = null;
        }
        if (this._ownNameId) {
            try { Gio.bus_unown_name(this._ownNameId); } catch (_e) { /* ignore */ }
            this._ownNameId = 0;
        }
        this._fallbackItems.clear();
        this._fallbackHosts.clear();
    }

    _upsertItem(serviceKey, busName, objectPath, source) {
        if (this._destroyed || !serviceKey)
            return;
        let item = this._items.get(serviceKey);
        if (!item) {
            item = {
                serviceKey,
                busName,
                objectPath,
                source,
                iface: SNI_ITEM_IFACES[0],
                id: '',
                stableId: serviceKey,
                title: '',
                label: humanizeRoleName(busName),
                status: 'Active',
                category: '',
                iconName: '',
                iconThemePath: '',
                pixmap: null,
                pixmapGIcon: null,
                tooltipTitle: '',
                tooltipBody: '',
                menuPath: '',
                itemIsMenu: false,
                signalSubId: 0,
                loaded: false,
            };
            this._items.set(serviceKey, item);
        } else {
            item.source = source;
        }
        this._fetchItemProperties(serviceKey, 0);
    }

    _fetchItemProperties(serviceKey, ifaceIdx = 0) {
        if (this._destroyed || ifaceIdx >= SNI_ITEM_IFACES.length)
            return;
        const item = this._items.get(serviceKey);
        if (!item)
            return;

        const iface = SNI_ITEM_IFACES[ifaceIdx];
        try {
            Gio.DBus.session.call(
                item.busName,
                item.objectPath,
                'org.freedesktop.DBus.Properties',
                'GetAll',
                new GLib.Variant('(s)', [iface]),
                null,
                Gio.DBusCallFlags.NONE,
                SNI_DBUS_TIMEOUT_MS,
                this._cancellable,
                (conn, res) => {
                    if (this._destroyed || this._cancellable.is_cancelled())
                        return;
                    const cur = this._items.get(serviceKey);
                    if (!cur)
                        return;
                    try {
                        const reply = conn.call_finish(res);
                        if (!reply || reply.n_children() < 1) {
                            this._fetchItemProperties(serviceKey, ifaceIdx + 1);
                            return;
                        }
                        const props = parseSniPropertiesDict(reply.get_child_value(0));
                        cur.iface = iface;
                        cur.id = props.id;
                        cur.stableId = props.id || serviceKey;
                        cur.title = props.title;
                        cur.status = props.status || 'Active';
                        cur.category = props.category;
                        const needsAttn = cur.status === 'NeedsAttention';
                        cur.iconName = (needsAttn && props.attentionIconName) ? props.attentionIconName : props.iconName;
                        cur.iconThemePath = props.iconThemePath;
                        const chosenPixmap = (needsAttn && props.attentionPixmap) ? props.attentionPixmap : props.pixmap;
                        cur.pixmap = chosenPixmap;
                        cur.pixmapGIcon = null;
                        cur.tooltipTitle = props.tooltipTitle;
                        cur.tooltipBody = props.tooltipBody;
                        cur.menuPath = props.menuPath;
                        cur.itemIsMenu = props.itemIsMenu;
                        cur.label = (
                            props.title ||
                            props.tooltipTitle ||
                            props.xAyatanaLabel ||
                            (props.id ? humanizeRoleName(props.id) : '') ||
                            humanizeRoleName(cur.busName)
                        ).trim();
                        cur.loaded = true;

                        this._ensureItemSignalSub(cur);
                        this._emitChanged();
                    } catch (_e) {
                        if (ifaceIdx + 1 < SNI_ITEM_IFACES.length)
                            this._fetchItemProperties(serviceKey, ifaceIdx + 1);
                    }
                }
            );
        } catch (_e) {
            if (ifaceIdx + 1 < SNI_ITEM_IFACES.length)
                this._fetchItemProperties(serviceKey, ifaceIdx + 1);
        }
    }

    _ensureItemSignalSub(item) {
        if (this._destroyed || !item || item.signalSubId)
            return;
        try {
            item.signalSubId = Gio.DBus.session.signal_subscribe(
                item.busName,
                item.iface,
                null,
                item.objectPath,
                null,
                Gio.DBusSignalFlags.NONE,
                (_c, _s, _p, _i, signalName) => {
                    if (this._destroyed)
                        return;
                    if (signalName === 'NewTitle' || signalName === 'NewIcon' ||
                        signalName === 'NewAttentionIcon' || signalName === 'NewOverlayIcon' ||
                        signalName === 'NewToolTip' || signalName === 'NewStatus' ||
                        signalName === 'NewLabel') {
                        this._scheduleItemRefresh(item.serviceKey);
                    }
                }
            );
        } catch (_e) {
            item.signalSubId = 0;
        }
    }

    _scheduleItemRefresh(serviceKey) {
        if (this._destroyed || !this._items.has(serviceKey))
            return;
        const existing = this._refreshTimers.get(serviceKey);
        if (existing) {
            GLib.Source.remove(existing);
            this._refreshTimers.delete(serviceKey);
        }
        const tid = GLib.timeout_add(GLib.PRIORITY_DEFAULT, SNI_REFRESH_DEBOUNCE_MS, () => {
            this._refreshTimers.delete(serviceKey);
            if (!this._destroyed && this._items.has(serviceKey)) {
                const cur = this._items.get(serviceKey);
                const idx = Math.max(0, SNI_ITEM_IFACES.indexOf(cur.iface));
                this._fetchItemProperties(serviceKey, idx);
            }
            return GLib.SOURCE_REMOVE;
        });
        this._refreshTimers.set(serviceKey, tid);
    }

    _removeItemByRawService(rawService) {
        const parsed = parseSniServiceId(rawService);
        if (parsed && this._items.has(parsed.serviceKey)) {
            this._removeItem(parsed.serviceKey);
            return;
        }
        const raw = String(rawService || '').trim();
        if (!raw)
            return;
        for (const [key, item] of [...this._items.entries()]) {
            if (key === raw || item.busName === raw)
                this._removeItem(key);
        }
    }

    _removeItem(serviceKey) {
        const timerId = this._refreshTimers.get(serviceKey);
        if (timerId) {
            GLib.Source.remove(timerId);
            this._refreshTimers.delete(serviceKey);
        }
        const item = this._items.get(serviceKey);
        if (!item)
            return;
        if (item.signalSubId) {
            try { Gio.DBus.session.signal_unsubscribe(item.signalSubId); } catch (_e) { /* ignore */ }
            item.signalSubId = 0;
        }
        this._items.delete(serviceKey);
        this._emitChanged();
    }

    _pruneItemsBySource(source) {
        for (const [key, item] of [...this._items.entries()]) {
            if (item.source === source)
                this._removeItem(key);
        }
    }

    activateItem(item, x, y) {
        if (this._destroyed || !item)
            return;
        const px = Math.round(Number.isFinite(x) ? x : 0);
        const py = Math.round(Number.isFinite(y) ? y : 0);
        const primaryMethod = item.itemIsMenu ? 'ContextMenu' : 'Activate';
        const fallbackMethod = item.itemIsMenu ? 'Activate' : 'ContextMenu';
        try {
            Gio.DBus.session.call(
                item.busName,
                item.objectPath,
                item.iface || SNI_ITEM_IFACES[0],
                primaryMethod,
                new GLib.Variant('(ii)', [px, py]),
                null,
                Gio.DBusCallFlags.NONE,
                SNI_DBUS_TIMEOUT_MS,
                this._cancellable,
                (conn, res) => {
                    try {
                        conn.call_finish(res);
                    } catch (_err) {
                        if (this._destroyed || this._cancellable.is_cancelled())
                            return;
                        try {
                            Gio.DBus.session.call(
                                item.busName,
                                item.objectPath,
                                item.iface || SNI_ITEM_IFACES[0],
                                fallbackMethod,
                                new GLib.Variant('(ii)', [px, py]),
                                null,
                                Gio.DBusCallFlags.NONE,
                                SNI_DBUS_TIMEOUT_MS,
                                this._cancellable,
                                (c2, r2) => {
                                    try { c2.call_finish(r2); } catch (_e2) { /* ignore */ }
                                }
                            );
                        } catch (_e2) {
                            // Ignore
                        }
                    }
                }
            );
        } catch (_e) {
            // Ignore
        }
    }

    secondaryActivateItem(item, x, y) {
        if (this._destroyed || !item)
            return;
        const px = Math.round(Number.isFinite(x) ? x : 0);
        const py = Math.round(Number.isFinite(y) ? y : 0);
        try {
            Gio.DBus.session.call(
                item.busName,
                item.objectPath,
                item.iface || SNI_ITEM_IFACES[0],
                'SecondaryActivate',
                new GLib.Variant('(ii)', [px, py]),
                null,
                Gio.DBusCallFlags.NONE,
                SNI_DBUS_TIMEOUT_MS,
                this._cancellable,
                (conn, res) => {
                    try { conn.call_finish(res); } catch (_e) { /* ignore */ }
                }
            );
        } catch (_e) {
            // Ignore
        }
    }

    contextMenuItem(item, x, y) {
        if (this._destroyed || !item)
            return;
        const px = Math.round(Number.isFinite(x) ? x : 0);
        const py = Math.round(Number.isFinite(y) ? y : 0);
        try {
            Gio.DBus.session.call(
                item.busName,
                item.objectPath,
                item.iface || SNI_ITEM_IFACES[0],
                'ContextMenu',
                new GLib.Variant('(ii)', [px, py]),
                null,
                Gio.DBusCallFlags.NONE,
                SNI_DBUS_TIMEOUT_MS,
                this._cancellable,
                (conn, res) => {
                    try { conn.call_finish(res); } catch (_e) { /* ignore */ }
                }
            );
        } catch (_e) {
            // Ignore
        }
    }

    fetchDbusMenuItems(item) {
        return new Promise((resolve) => {
            if (this._destroyed || !item || !item.menuPath || !item.menuPath.startsWith('/')) {
                resolve([]);
                return;
            }
            const callGetLayout = () => {
                if (this._destroyed || this._cancellable.is_cancelled()) {
                    resolve([]);
                    return;
                }
                try {
                    Gio.DBus.session.call(
                        item.busName,
                        item.menuPath,
                        DBUS_MENU_IFACE,
                        'GetLayout',
                        new GLib.Variant('(iias)', [0, 1, ['label', 'enabled', 'visible', 'type']]),
                        null,
                        Gio.DBusCallFlags.NONE,
                        SNI_DBUS_TIMEOUT_MS,
                        this._cancellable,
                        (conn, res) => {
                            if (this._destroyed || this._cancellable.is_cancelled()) {
                                resolve([]);
                                return;
                            }
                            try {
                                const reply = conn.call_finish(res);
                                if (!reply || reply.n_children() < 2) {
                                    resolve([]);
                                    return;
                                }
                                const rootNode = reply.get_child_value(1); // (ia{sv}av)
                                if (!rootNode || rootNode.n_children() < 3) {
                                    resolve([]);
                                    return;
                                }
                                const childrenVar = rootNode.get_child_value(2); // av
                                const out = [];
                                const n = Math.min(18, childrenVar.n_children());
                                for (let i = 0; i < n; i++) {
                                    const child = unwrapVariant(childrenVar.get_child_value(i));
                                    if (!child || typeof child.n_children !== 'function' || child.n_children() < 2)
                                        continue;
                                    const id = child.get_child_value(0).get_int32();
                                    const propsVar = child.get_child_value(1);
                                    let label = '';
                                    let enabled = true;
                                    let visible = true;
                                    let itemType = 'standard';
                                    const pn = propsVar.n_children();
                                    for (let j = 0; j < pn; j++) {
                                        const kv = propsVar.get_child_value(j);
                                        const k = variantToString(kv.get_child_value(0));
                                        const v = kv.get_child_value(1);
                                        if (k === 'label')
                                            label = variantToString(v).replace(/_([^_])/g, '$1').trim();
                                        else if (k === 'enabled')
                                            enabled = variantToBool(v);
                                        else if (k === 'visible')
                                            visible = variantToBool(v);
                                        else if (k === 'type')
                                            itemType = variantToString(v) || 'standard';
                                    }
                                    if (!visible || itemType === 'separator' || !label)
                                        continue;
                                    out.push({ id, label, reactive: enabled });
                                }
                                resolve(out);
                            } catch (_e) {
                                resolve([]);
                            }
                        }
                    );
                } catch (_e) {
                    resolve([]);
                }
            };

            // Notify Qt/Electron DBusMenu servers via AboutToShow(0) before GetLayout
            try {
                Gio.DBus.session.call(
                    item.busName,
                    item.menuPath,
                    DBUS_MENU_IFACE,
                    'AboutToShow',
                    new GLib.Variant('(i)', [0]),
                    null,
                    Gio.DBusCallFlags.NONE,
                    SNI_DBUS_TIMEOUT_MS,
                    this._cancellable,
                    (conn, res) => {
                        try { conn.call_finish(res); } catch (_e) { /* optional */ }
                        callGetLayout();
                    }
                );
            } catch (_e) {
                callGetLayout();
            }
        });
    }

    triggerDbusMenuItem(item, menuId) {
        if (this._destroyed || !item || !item.menuPath)
            return;
        try {
            const timestamp = (global.get_current_time?.() || 0) >>> 0;
            Gio.DBus.session.call(
                item.busName,
                item.menuPath,
                DBUS_MENU_IFACE,
                'Event',
                new GLib.Variant('(isvu)', [menuId, 'clicked', new GLib.Variant('s', ''), timestamp]),
                null,
                Gio.DBusCallFlags.NONE,
                SNI_DBUS_TIMEOUT_MS,
                this._cancellable,
                (conn, res) => {
                    try { conn.call_finish(res); } catch (_e) { /* ignore */ }
                }
            );
        } catch (_e) {
            // Ignore
        }
    }

    destroy() {
        this._destroyed = true;
        this._mode = 'idle';
        try { this._cancellable?.cancel(); } catch (_e) { /* ignore */ }
        this._cancelFallbackDelay();
        for (const tid of this._refreshTimers.values()) {
            try { GLib.Source.remove(tid); } catch (_e) { /* ignore */ }
        }
        this._refreshTimers.clear();
        this._clearExternalWatcherSubs();
        this._stopFallbackWatcher();
        if (this._watcherNameWatchId) {
            try { Gio.bus_unwatch_name(this._watcherNameWatchId); } catch (_e) { /* ignore */ }
            this._watcherNameWatchId = 0;
        }
        for (const item of this._items.values()) {
            if (item.signalSubId) {
                try { Gio.DBus.session.signal_unsubscribe(item.signalSubId); } catch (_e) { /* ignore */ }
                item.signalSubId = 0;
            }
        }
        this._items.clear();
        this._onChanged = null;
    }
}

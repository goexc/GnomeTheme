// Aero7 Glass - System Tray Extras (M2.4 / M7.2):
// 1. AeroHiddenIconsFlyout + SniTrayWatcher: Win7 "Show Hidden Icons" (▲) glass grid bubble
//    with native pure-GJS Gio.DBus StatusNotifierWatcher / StatusNotifierItem (SNI) aggregator,
//    ARGB32 IconPixmap renderer, DBusMenu/context actions, pinned-sni-ids toggle, & 3rd-party panel proxies
// 2. AeroBatteryTray: Automatic /sys/class/power_supply/BAT* detector + Win7 Battery & Power Plan glass flyout
// 3. AeroInputMethodTray: GNOME InputSourceManager (IBus/XKB) short-code indicator + Win7 language switcher flyout

import Cairo from 'gi://cairo';
import Clutter from 'gi://Clutter';
import GdkPixbuf from 'gi://GdkPixbuf';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as InputSourceManager from 'resource:///org/gnome/shell/ui/status/keyboard.js';

import { launchControlPanel } from './actionCenterFlyout.js';
import {
    clampRectToMonitor,
    getMonitorForActor,
    getMonitorMetrics,
    getMonitorWorkArea,
    getWorkAreaInsets,
} from './displayMetrics.js';
import { createGlassBackdrop } from './glassShader.js';
import { getThemeLang, t } from './i18n.js';

const POWER_CMD_TIMEOUT_MS = 3500;
const BATTERY_POLL_IDLE_SEC = 20;
const BATTERY_POLL_OPEN_SEC = 5;

const SNI_WATCHER_BUS = 'org.kde.StatusNotifierWatcher';
const SNI_WATCHER_PATH = '/StatusNotifierWatcher';
const SNI_WATCHER_IFACE = 'org.kde.StatusNotifierWatcher';
const SNI_ITEM_IFACES = [
    'org.kde.StatusNotifierItem',
    'org.freedesktop.StatusNotifierItem',
];
const SNI_DEFAULT_ITEM_PATH = '/StatusNotifierItem';
const DBUS_MENU_IFACE = 'com.canonical.dbusmenu';
const SNI_DBUS_TIMEOUT_MS = 2500;
const SNI_FALLBACK_CLAIM_DELAY_MS = 850;
const SNI_REFRESH_DEBOUNCE_MS = 120;
const PINNED_SNI_SETTINGS_KEY = 'pinned-sni-ids';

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

const SNI_FALLBACK_STRINGS = {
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

const STOCK_PANEL_ROLES = new Set([
    'activities',
    'appMenu',
    'dateMenu',
    'quickSettings',
    'aggregateMenu',
    'keyboard',
    'dwellClick',
    'dwell-click',
    'a11y',
    'screenRecording',
    'screenSharing',
    'unsafeMode',
]);

// === SHARED HELPERS ===

function runAsyncCommand(argv, activeProcs, timeoutMs = POWER_CMD_TIMEOUT_MS) {
    return new Promise((resolve) => {
        let proc = null;
        let cancellable = null;
        let timeoutId = 0;
        let settled = false;

        const finish = (ok, stdout, stderr = '') => {
            if (settled)
                return;
            settled = true;
            if (timeoutId) {
                GLib.Source.remove(timeoutId);
                timeoutId = 0;
            }
            if (proc && activeProcs)
                activeProcs.delete(proc);
            resolve({ ok, stdout: stdout || '', stderr: stderr || '' });
        };

        try {
            cancellable = new Gio.Cancellable();
            proc = Gio.Subprocess.new(
                argv,
                Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE
            );
            if (activeProcs)
                activeProcs.add(proc);

            timeoutId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, timeoutMs, () => {
                timeoutId = 0;
                try { cancellable.cancel(); } catch (_e) { /* ignore */ }
                try { proc.force_exit(); } catch (_e) { /* ignore */ }
                finish(false, '', 'timeout');
                return GLib.SOURCE_REMOVE;
            });

            proc.communicate_utf8_async(null, cancellable, (p, res) => {
                try {
                    const [, out, err] = p.communicate_utf8_finish(res);
                    finish(p.get_successful(), out, err);
                } catch (e) {
                    finish(false, '', String(e));
                }
            });
        } catch (e) {
            finish(false, '', String(e));
        }
    });
}

function cancelActiveProcs(activeProcs) {
    if (!activeProcs)
        return;
    for (const proc of activeProcs) {
        try { proc.force_exit(); } catch (_e) { /* ignore */ }
    }
    activeProcs.clear();
}

function launchAeroApp(localBinName, desktopId, fallbackCmd = null) {
    try {
        const localBin = GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin', localBinName]);
        if (GLib.file_test(localBin, GLib.FileTest.IS_EXECUTABLE)) {
            GLib.spawn_async(null, [localBin], null, GLib.SpawnFlags.DEFAULT, null);
            return;
        }
        const pathBin = GLib.find_program_in_path(localBinName);
        if (pathBin) {
            GLib.spawn_async(null, [pathBin], null, GLib.SpawnFlags.DEFAULT, null);
            return;
        }
        if (desktopId) {
            const app = Shell.AppSystem.get_default()?.lookup_app(desktopId);
            if (app) {
                app.activate();
                return;
            }
        }
        if (fallbackCmd)
            GLib.spawn_command_line_async(fallbackCmd);
    } catch (e) {
        logError(e, `[Aero7-Glass] Could not launch ${localBinName}`);
    }
}

function readSysfsText(path) {
    try {
        const [ok, bytes] = GLib.file_get_contents(path);
        if (!ok || !bytes)
            return null;
        return new TextDecoder('utf-8').decode(bytes).trim();
    } catch (_e) {
        return null;
    }
}

function readSysfsInt(path) {
    const raw = readSysfsText(path);
    if (raw === null || raw === '')
        return null;
    const val = Number.parseInt(raw, 10);
    return Number.isFinite(val) ? val : null;
}

function findFirstIconInActor(actor, depth = 0) {
    if (!actor || depth > 5)
        return null;
    if (actor instanceof St.Icon) {
        if (actor.gicon)
            return { gicon: actor.gicon, iconName: null };
        if (actor.icon_name)
            return { gicon: null, iconName: actor.icon_name };
    }
    let children = [];
    try {
        children = typeof actor.get_children === 'function' ? actor.get_children() : [];
    } catch (_e) {
        children = [];
    }
    for (const child of children) {
        const found = findFirstIconInActor(child, depth + 1);
        if (found)
            return found;
    }
    return null;
}

function humanizeRoleName(role) {
    return String(role || '')
        .replace(/^appindicator[-:]?(?:legacy:)?/i, '')
        .replace(/^tray[-:]/i, '')
        .replace(/[_-]+/g, ' ')
        .replace(/\b\w/g, c => c.toUpperCase())
        .trim() || 'App';
}

function extractIndicatorMenuItems(indicator) {
    const out = [];
    const menu = indicator?.menu;
    if (!menu || typeof menu._getMenuItems !== 'function')
        return out;
    let items = [];
    try {
        items = menu._getMenuItems() || [];
    } catch (_e) {
        return out;
    }
    for (const item of items) {
        if (!item || item.visible === false)
            continue;
        if (item.actor && item.actor.visible === false)
            continue;
        const text = (item.label?.text || item.accessible_name || '').trim();
        if (!text)
            continue;
        const reactive = item.reactive !== false && item.sensitive !== false;
        out.push({
            label: text,
            reactive,
            activate: () => {
                try {
                    if (typeof item.activate === 'function')
                        item.activate(Clutter.get_current_event());
                    else if (typeof item.emit === 'function')
                        item.emit('activate', Clutter.get_current_event());
                } catch (_e) {
                    // Ignore
                }
            },
        });
    }
    return out;
}

/**
 * Resolve concise Win7-style input language short code (e.g. EN / 拼 / 繁 / あ / 한).
 */
export function resolveInputShortCode(source) {
    if (!source)
        return 'EN';
    const id = String(source.id || '').toLowerCase();
    const display = String(source.displayName || '').toLowerCase();
    const shortName = String(source.shortName || '').trim();
    const combined = `${id} ${display} ${shortName.toLowerCase()}`;

    if (/(chewing|bopomofo|cangjie|quick\d|zh[_-]?tw|zh[_-]?hk|traditional|繁體|繁体)/.test(combined))
        return '繁';
    if (/(pinyin|libpinyin|rime|sunpinyin|wubi|shuangpin|intelligent|zh[_-]?cn|chinese|中文|拼音)/.test(combined))
        return '拼';
    if (/(mozc|anthy|kkc|skk|japanese|nihongo|日本語|^ja\b|^jp\b|\+jp)/.test(combined))
        return 'あ';
    if (/(hangul|korean|한국어|^ko\b|^kr\b|\+kr)/.test(combined))
        return '한';
    if (/(^us$|^us\+|xkb:us|^gb$|^gb\+|xkb:gb|^en\b|english)/.test(combined))
        return 'EN';

    if (shortName) {
        const clean = shortName.slice(0, 3);
        return /^[a-zA-Z]+$/.test(clean) ? clean.toUpperCase().slice(0, 2) : clean;
    }
    const base = id.split(/[+:_-]/)[0] || 'EN';
    return base.slice(0, 2).toUpperCase();
}

// === NATIVE STATUSNOTIFIERITEM (SNI) DBUS HELPERS & WATCHER (M7.2) ===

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

function unwrapVariant(val) {
    let cur = val;
    let guard = 0;
    while (cur && typeof cur.get_type_string === 'function' && cur.get_type_string() === 'v' && guard < 4) {
        cur = cur.get_variant();
        guard += 1;
    }
    return cur;
}

function variantToString(val) {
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

function variantToBool(val) {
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
                // Skip all-transparent blank pixmaps so callers fall back cleanly to IconName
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

function findIconFileInThemePath(themePath, iconName) {
    if (!themePath || !iconName || iconName.includes('..'))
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
                if (GLib.file_test(candidate, GLib.FileTest.IS_REGULAR))
                    return Gio.FileIcon.new(Gio.File.new_for_path(candidate));
            } catch (_e) {
                // Continue
            }
        }
    }
    return null;
}

function createSniIconActor(item, iconSize = 20, stageSize = 20) {
    try {
        if (item?.iconName) {
            if (item.iconName.startsWith('/') && GLib.file_test(item.iconName, GLib.FileTest.IS_REGULAR)) {
                return new St.Icon({
                    style_class: 'aero7-hidden-tile-icon',
                    gicon: Gio.FileIcon.new(Gio.File.new_for_path(item.iconName)),
                    icon_size: iconSize,
                    x_align: Clutter.ActorAlign.CENTER,
                });
            }
            if (item.iconThemePath) {
                const fileIcon = findIconFileInThemePath(item.iconThemePath, item.iconName);
                if (fileIcon) {
                    return new St.Icon({
                        style_class: 'aero7-hidden-tile-icon',
                        gicon: fileIcon,
                        icon_size: iconSize,
                        x_align: Clutter.ActorAlign.CENTER,
                    });
                }
            }
        }
        if (item?.pixmapGIcon) {
            return new St.Icon({
                style_class: 'aero7-hidden-tile-icon',
                gicon: item.pixmapGIcon,
                icon_size: iconSize,
                x_align: Clutter.ActorAlign.CENTER,
            });
        }
        if (item?.pixmap)
            return createPixmapCairoWidget(item.pixmap, stageSize);
        if (item?.iconName) {
            return new St.Icon({
                style_class: 'aero7-hidden-tile-icon',
                icon_name: item.iconName,
                icon_size: iconSize,
                x_align: Clutter.ActorAlign.CENTER,
            });
        }
    } catch (_e) {
        // Fall back to generic symbolic icon below
    }
    return new St.Icon({
        style_class: 'aero7-hidden-tile-icon',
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
 * - Non-intrusively attaches to any existing `org.kde.StatusNotifierWatcher` (e.g. AppIndicator)
 *   without ever claiming or stealing the bus name.
 * - Only when no Watcher is present in the session (after a short startup grace delay), exports a
 *   lightweight `ALLOW_REPLACEMENT` fallback `org.kde.StatusNotifierWatcher` that yields immediately
 *   if another Watcher starts later, and fully unexports/releases everything on `destroy()`.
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
        this._fallbackItems = new Map(); // serviceKey -> { busName, objectPath, ownerBus }
        this._fallbackHosts = new Set();

        this._items = new Map(); // serviceKey -> item record
        this._refreshTimers = new Map(); // serviceKey -> GLib timeout id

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

        // If we are the current fallback owner, stay in fallback mode
        const selfName = conn?.get_unique_name?.();
        if (nameOwner && selfName && nameOwner === selfName)
            return;

        // An external StatusNotifierWatcher exists (e.g. AppIndicator extension):
        // stay strictly non-intrusive and release our fallback if active.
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

        // Politely announce ourselves as an SNI host (spec-compliant, multi-host safe)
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
                        // Prune stale external items no longer listed by the watcher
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

        // Wait briefly before exporting fallback watcher so login-time AppIndicator extensions win cleanly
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

        // Watch bus disconnect events so exited apps are automatically unregistered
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
                        cur.pixmapGIcon = chosenPixmap ? pixmapToGIcon(chosenPixmap) : null;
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
        });
    }

    triggerDbusMenuItem(item, menuId) {
        if (this._destroyed || !item || !item.menuPath)
            return;
        try {
            Gio.DBus.session.call(
                item.busName,
                item.menuPath,
                DBUS_MENU_IFACE,
                'Event',
                new GLib.Variant('(isvu)', [menuId, 'clicked', new GLib.Variant('s', ''), 0]),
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

// === 1. WIN7 SHOW HIDDEN ICONS (▲) GLASS GRID BUBBLE ===

export class AeroHiddenIconsFlyout {
    constructor(settings, callbacks = {}) {
        this._settings = settings;
        this._onBeforeOpen = callbacks.onBeforeOpen || null;
        this._onSniChangedCallback = callbacks.onSniChanged || null;

        this._isOpen = false;
        this._destroyed = false;
        this._anchorActor = null;
        this._lastLang = null;

        this._overlay = null;
        this._root = null;
        this._glassBackdrop = null;
        this._contentHost = null;
        this._stageKeyId = 0;
        this._activeSubmenuEntry = null;
        this._menuFetchToken = 0;
        this._localPinnedSniIds = new Set();

        this._sniWatcher = new SniTrayWatcher({
            onChanged: () => this._handleSniChanged(),
            allowFallbackWatcher: true,
        });
    }

    get isOpen() {
        return this._isOpen;
    }

    _t(key, vars = null) {
        return t(getThemeLang(this._settings), key, vars);
    }

    _tFallback(key, fallbackEn, vars = null) {
        const lang = getThemeLang(this._settings);
        const translated = t(lang, key, vars);
        if (translated && translated !== key)
            return translated;
        const entry = SNI_FALLBACK_STRINGS[key];
        let val = (entry && (entry[lang] || entry.en)) || fallbackEn || key;
        if (typeof val === 'string' && vars) {
            for (const [k, v] of Object.entries(vars))
                val = val.replaceAll(`{${k}}`, String(v));
        }
        return val;
    }

    _hasPinnedSniKey() {
        try {
            return Boolean(this._settings?.settings_schema?.has_key?.(PINNED_SNI_SETTINGS_KEY));
        } catch (_e) {
            return false;
        }
    }

    _getPinnedSniSchemaType() {
        try {
            const keySchema = this._settings?.settings_schema?.get_key?.(PINNED_SNI_SETTINGS_KEY);
            return keySchema?.get_value_type?.()?.dup_string?.() || 'as';
        } catch (_e) {
            return 'as';
        }
    }

    _readPinnedSniIds() {
        if (!this._hasPinnedSniKey())
            return new Set(this._localPinnedSniIds);
        try {
            const typeStr = this._getPinnedSniSchemaType();
            let list = [];
            if (typeStr === 's') {
                const raw = (this._settings.get_string(PINNED_SNI_SETTINGS_KEY) || '').trim();
                if (raw.startsWith('[')) {
                    const parsed = JSON.parse(raw);
                    if (Array.isArray(parsed))
                        list = parsed.map(x => String(x || '').trim()).filter(Boolean);
                } else if (raw) {
                    list = raw.split(/[\n,;]+/).map(x => x.trim()).filter(Boolean);
                }
            } else {
                list = (this._settings.get_strv(PINNED_SNI_SETTINGS_KEY) || [])
                    .map(x => String(x || '').trim())
                    .filter(Boolean);
            }
            this._localPinnedSniIds = new Set(list);
            return new Set(list);
        } catch (_e) {
            return new Set(this._localPinnedSniIds);
        }
    }

    _writePinnedSniIds(idSet) {
        const cleanList = [...new Set([...idSet].map(x => String(x || '').trim()).filter(Boolean))];
        this._localPinnedSniIds = new Set(cleanList);
        if (this._hasPinnedSniKey()) {
            try {
                const typeStr = this._getPinnedSniSchemaType();
                if (typeStr === 's')
                    this._settings.set_string(PINNED_SNI_SETTINGS_KEY, cleanList.join(','));
                else
                    this._settings.set_strv(PINNED_SNI_SETTINGS_KEY, cleanList);
            } catch (_e) {
                // Keep in-memory state if schema key is read-only or type-mismatched
            }
        }
        this._onSniChangedCallback?.(this.getSniStateSummary());
    }

    isSniPinned(sniId) {
        if (!sniId)
            return false;
        return this._readPinnedSniIds().has(String(sniId));
    }

    toggleSniPinned(sniId) {
        const id = String(sniId || '').trim();
        if (!id)
            return false;
        const pinned = this._readPinnedSniIds();
        let nextState;
        if (pinned.has(id)) {
            pinned.delete(id);
            nextState = false;
        } else {
            pinned.add(id);
            nextState = true;
        }
        this._writePinnedSniIds(pinned);
        if (this._isOpen)
            this._renderBody();
        return nextState;
    }

    getSniItems() {
        const pinnedSet = this._readPinnedSniIds();
        const items = this._sniWatcher ? this._sniWatcher.getItems() : [];
        return items.map(item => ({
            ...item,
            pinned: pinnedSet.has(item.stableId) || (item.id ? pinnedSet.has(item.id) : false),
        }));
    }

    getPinnedSniItems() {
        return this.getSniItems().filter(item => item.pinned);
    }

    getSniStateSummary() {
        const items = this.getSniItems();
        return {
            mode: this._sniWatcher?.mode || 'idle',
            totalCount: items.length,
            pinnedCount: items.filter(i => i.pinned).length,
            items,
        };
    }

    activateSniItem(item, x, y) {
        this._sniWatcher?.activateItem(item, x, y);
    }

    secondaryActivateSniItem(item, x, y) {
        this._sniWatcher?.secondaryActivateItem(item, x, y);
    }

    _handleSniChanged() {
        if (this._destroyed)
            return;
        this._onSniChangedCallback?.(this.getSniStateSummary());
        if (this._isOpen && !this._activeSubmenuEntry)
            this._renderBody();
    }

    toggle(anchorActor = null) {
        if (this._isOpen) {
            this.close();
            return;
        }
        this.open(anchorActor);
    }

    _collectPanelIndicators() {
        const results = [];
        const statusArea = Main.panel?.statusArea;
        if (!statusArea)
            return results;

        for (const [role, indicator] of Object.entries(statusArea)) {
            if (!indicator || STOCK_PANEL_ROLES.has(role))
                continue;
            if (indicator.visible === false || indicator.container?.visible === false)
                continue;

            const iconInfo = findFirstIconInActor(indicator) || {
                gicon: null,
                iconName: 'application-x-executable-symbolic',
            };
            const indId = String(indicator._indicator?.id || '').trim();
            const label = (
                indicator._indicator?.title ||
                indicator._indicator?.tooltipTitle ||
                indicator.accessible_name ||
                indId ||
                humanizeRoleName(role)
            ).trim();

            results.push({
                kind: 'panel',
                role,
                stableId: indId || role,
                label: label || humanizeRoleName(role),
                iconInfo,
                indicator,
            });
        }
        return results;
    }

    _collectAggregatedTrayEntries() {
        const pinnedSet = this._readPinnedSniIds();
        const sniItems = this.getSniItems();
        const panelIndicators = this._collectPanelIndicators();

        const sniEntries = sniItems.map(item => ({
            kind: 'sni',
            stableId: item.stableId,
            label: item.label,
            tooltip: [item.tooltipTitle, item.tooltipBody]
                .filter(Boolean)
                .filter((v, idx, arr) => arr.indexOf(v) === idx)
                .join(' — '),
            pinned: item.pinned,
            sniItem: item,
            panelIndicator: null,
        }));

        // Match & deduplicate AppIndicator panel proxies against native SNI items
        const extraPanelEntries = [];
        for (const pEntry of panelIndicators) {
            const pIdLower = String(pEntry.stableId || '').toLowerCase();
            const pRoleLower = String(pEntry.role || '').toLowerCase();
            const pLabelLower = String(pEntry.label || '').toLowerCase();

            let matched = null;
            for (const sEntry of sniEntries) {
                const sIdLower = String(sEntry.sniItem.id || '').toLowerCase();
                const sSvcLower = String(sEntry.sniItem.serviceKey || '').toLowerCase();
                const sLabelLower = String(sEntry.label || '').toLowerCase();
                if ((sIdLower && (pIdLower === sIdLower || pRoleLower.includes(sIdLower))) ||
                    (pIdLower && sSvcLower.includes(pIdLower)) ||
                    (pRoleLower.includes('appindicator') && pLabelLower && pLabelLower === sLabelLower)) {
                    matched = sEntry;
                    break;
                }
            }
            if (matched) {
                if (!matched.panelIndicator)
                    matched.panelIndicator = pEntry.indicator;
            } else {
                extraPanelEntries.push({
                    ...pEntry,
                    tooltip: '',
                    pinned: pinnedSet.has(pEntry.stableId),
                });
            }
        }

        const combined = [...sniEntries, ...extraPanelEntries];
        combined.sort((a, b) => {
            if (Boolean(a.pinned) !== Boolean(b.pinned))
                return a.pinned ? -1 : 1;
            return a.label.localeCompare(b.label);
        });
        return combined;
    }

    _activateIndicatorEntry(entry) {
        if (!entry)
            return;
        if (entry.kind === 'sni') {
            this._activateSniEntry(entry);
            return;
        }
        const indicator = entry.indicator;
        if (!indicator)
            return;

        // If indicator exposes readable PopupMenu items, show an inline Win7 submenu
        // so items remain reachable even while GNOME's stock top panel is hidden.
        const menuItems = extractIndicatorMenuItems(indicator);
        if (menuItems.length > 0) {
            this._openInlineContextView(entry, menuItems);
            return;
        }

        // Direct AppIndicator primary activate or button click fallback
        this.close();
        try {
            if (indicator._indicator && typeof indicator._indicator.open === 'function') {
                const [px, py] = global.get_pointer();
                indicator._indicator.open(px, py);
                return;
            }
            if (indicator._indicator && typeof indicator._indicator.secondaryActivate === 'function') {
                const [px, py] = global.get_pointer();
                indicator._indicator.secondaryActivate(px, py);
                return;
            }
            if (typeof indicator.emit === 'function')
                indicator.emit('clicked', 1);
        } catch (_e) {
            // Ignore
        }
    }

    _activateSniEntry(entry) {
        const sniItem = entry?.sniItem;
        if (!sniItem)
            return;
        // Menu-only SNI items open directly into the inline Win7 context/DBusMenu view
        if (sniItem.itemIsMenu && (sniItem.menuPath || entry.panelIndicator)) {
            this._openSniContextMenu(entry);
            return;
        }
        const [px, py] = global.get_pointer();
        this.close();
        this._sniWatcher?.activateItem(sniItem, px, py);
    }

    _secondaryActivateSniEntry(entry) {
        const sniItem = entry?.sniItem;
        if (!sniItem)
            return;
        const [px, py] = global.get_pointer();
        this.close();
        this._sniWatcher?.secondaryActivateItem(sniItem, px, py);
    }

    _openInlineContextView(entry, initialMenuItems = []) {
        this._activeSubmenuEntry = {
            entry,
            menuItems: initialMenuItems,
        };
        this._renderBody();
    }

    _openSniContextMenu(entry) {
        if (!entry || !this._isOpen || this._destroyed)
            return;
        const panelItems = entry.panelIndicator
            ? extractIndicatorMenuItems(entry.panelIndicator)
            : [];
        this._activeSubmenuEntry = {
            entry,
            menuItems: panelItems,
        };
        this._renderBody();

        const sniItem = entry.sniItem;
        if (sniItem && sniItem.menuPath && this._sniWatcher) {
            const token = ++this._menuFetchToken;
            this._sniWatcher.fetchDbusMenuItems(sniItem).then((dbusItems) => {
                if (this._destroyed || !this._isOpen || token !== this._menuFetchToken)
                    return;
                if (!this._activeSubmenuEntry || this._activeSubmenuEntry.entry !== entry)
                    return;
                if (dbusItems.length > 0) {
                    this._activeSubmenuEntry.menuItems = dbusItems.map(m => ({
                        label: m.label,
                        reactive: m.reactive,
                        activate: () => this._sniWatcher?.triggerDbusMenuItem(sniItem, m.id),
                    }));
                    this._renderBody();
                }
            }).catch(() => { /* ignore */ });
        }
    }

    open(anchorActor = null) {
        if (this._destroyed)
            return;
        const monitor = getMonitorForActor(anchorActor) || Main.layoutManager.primaryMonitor;
        if (!monitor)
            return;

        if (this._onBeforeOpen)
            this._onBeforeOpen();
        this.close();

        this._isOpen = true;
        this._anchorActor = anchorActor;
        this._lastLang = getThemeLang(this._settings);
        this._activeSubmenuEntry = null;

        const workArea = getMonitorWorkArea(monitor, this._settings);

        this._overlay = new St.Widget({
            x: monitor.x,
            y: monitor.y,
            width: monitor.width,
            height: Math.max(1, workArea.height + Math.max(0, workArea.y - monitor.y)),
            reactive: true,
        });
        this._overlay.connect('button-press-event', () => {
            this.close();
            return Clutter.EVENT_STOP;
        });
        Main.uiGroup.add_child(this._overlay);

        this._root = new St.Widget({
            style_class: 'aero7-quick-popup-root aero7-hidden-popup-root',
            layout_manager: new Clutter.BinLayout(),
            reactive: true,
        });

        this._glassBackdrop = createGlassBackdrop({
            styleClass: 'aero7-quick-glass',
            blurRadius: this._settings.get_int('blur-radius'),
            brightness: 0.94,
            tintHex: this._settings.get_string('glass-tint-color'),
            opacity: Math.min(0.78, this._settings.get_double('glass-opacity') + 0.08),
            streakIntensity: this._settings.get_double('streak-intensity'),
            glossSplit: 0.28,
            rimStrength: 0.86,
            radius: 7.0,
        });
        this._root.add_child(this._glassBackdrop.actor);

        const frame = new St.BoxLayout({
            style_class: 'aero7-hidden-flyout-frame',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
        });

        const body = new St.BoxLayout({
            style_class: 'aero7-hidden-flyout-body',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
        });

        this._contentHost = new St.BoxLayout({
            style_class: 'aero7-hidden-content',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
        });
        body.add_child(this._contentHost);

        // Footer bar: Activities Overview toggle + Customize...
        const footer = new St.BoxLayout({
            style_class: 'aero7-flyout-footer',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });

        const overviewBtn = new St.Button({
            style_class: 'aero7-flyout-link-btn',
            label: this._t('tray.overview'),
            x_expand: true,
            x_align: Clutter.ActorAlign.START,
            y_align: Clutter.ActorAlign.CENTER,
        });
        overviewBtn.connect('clicked', () => {
            this.close();
            Main.overview.toggle();
        });
        footer.add_child(overviewBtn);

        const customizeBtn = new St.Button({
            style_class: 'aero7-flyout-link-btn',
            label: this._t('tray.customize'),
            y_align: Clutter.ActorAlign.CENTER,
        });
        customizeBtn.connect('clicked', () => {
            this.close();
            launchControlPanel(null);
        });
        footer.add_child(customizeBtn);

        body.add_child(footer);
        frame.add_child(body);
        this._root.add_child(frame);
        Main.uiGroup.add_child(this._root);

        this._stageKeyId = global.stage.connect('key-press-event', (_actor, event) => {
            if (event.get_key_symbol() === Clutter.KEY_Escape) {
                if (this._activeSubmenuEntry) {
                    this._activeSubmenuEntry = null;
                    this._renderBody();
                } else {
                    this.close();
                }
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });

        this._renderBody();
    }

    _buildTileGrid(tiles, columns = 3, iconSize = 20, stageIconSize = 20) {
        const gridBox = new St.BoxLayout({
            style_class: 'aero7-hidden-grid',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
        });

        for (let i = 0; i < tiles.length; i += columns) {
            const row = new St.BoxLayout({
                style_class: 'aero7-hidden-grid-row',
                orientation: Clutter.Orientation.HORIZONTAL,
                x_expand: true,
            });
            for (let c = 0; c < columns; c++) {
                const tile = tiles[i + c];
                if (!tile) {
                    row.add_child(new St.Widget({ x_expand: true }));
                    continue;
                }
                const inner = new St.BoxLayout({
                    style_class: 'aero7-hidden-tile-inner',
                    orientation: Clutter.Orientation.VERTICAL,
                    x_expand: true,
                    x_align: Clutter.ActorAlign.CENTER,
                    y_align: Clutter.ActorAlign.CENTER,
                });

                let iconActor;
                if (typeof tile.createIcon === 'function') {
                    iconActor = tile.createIcon(iconSize, stageIconSize);
                } else {
                    iconActor = new St.Icon({
                        style_class: 'aero7-hidden-tile-icon',
                        icon_size: iconSize,
                        x_align: Clutter.ActorAlign.CENTER,
                    });
                    if (tile.gicon)
                        iconActor.gicon = tile.gicon;
                    else
                        iconActor.icon_name = tile.iconName || 'application-x-executable-symbolic';
                }

                if (tile.pinned) {
                    const iconWrap = new St.Widget({
                        layout_manager: new Clutter.BinLayout(),
                        x_align: Clutter.ActorAlign.CENTER,
                        y_align: Clutter.ActorAlign.CENTER,
                    });
                    iconWrap.add_child(iconActor);
                    const pinBadge = new St.Bin({
                        x_expand: true,
                        y_expand: true,
                        x_align: Clutter.ActorAlign.END,
                        y_align: Clutter.ActorAlign.START,
                        child: new St.Icon({
                            icon_name: 'view-pin-symbolic',
                            icon_size: Math.max(8, Math.round(iconSize * 0.5)),
                            style: 'color: #1f6cb0;',
                        }),
                    });
                    iconWrap.add_child(pinBadge);
                    inner.add_child(iconWrap);
                } else {
                    inner.add_child(iconActor);
                }

                const lbl = new St.Label({
                    style_class: 'aero7-hidden-tile-label',
                    text: tile.label,
                    x_align: Clutter.ActorAlign.CENTER,
                });
                lbl.clutter_text.ellipsize = Pango.EllipsizeMode.END;
                inner.add_child(lbl);

                const btn = new St.Button({
                    style_class: 'aero7-hidden-tile-btn',
                    x_expand: true,
                    can_focus: true,
                    accessible_name: tile.tooltip ? `${tile.label} — ${tile.tooltip}` : tile.label,
                    child: inner,
                });
                if (tile.pinned) {
                    btn.style = 'border-color: rgba(74, 144, 217, 0.55); background-color: rgba(226, 242, 255, 0.45);';
                }
                btn.connect('clicked', () => tile.onClick?.());
                if (tile.onRightClick || tile.onMiddleClick) {
                    btn.connect('button-press-event', (_actor, event) => {
                        const button = event.get_button();
                        if (button === 3 && tile.onRightClick) {
                            tile.onRightClick();
                            return Clutter.EVENT_STOP;
                        }
                        if (button === 2 && tile.onMiddleClick) {
                            tile.onMiddleClick();
                            return Clutter.EVENT_STOP;
                        }
                        return Clutter.EVENT_PROPAGATE;
                    });
                }
                row.add_child(btn);
            }
            gridBox.add_child(row);
        }
        return gridBox;
    }

    _renderBody() {
        if (!this._isOpen || !this._contentHost || this._destroyed)
            return;
        this._contentHost.destroy_all_children();

        const monitor = getMonitorForActor(this._anchorActor) || Main.layoutManager.primaryMonitor;
        const metrics = getMonitorMetrics(monitor, this._settings);
        const stageScale = metrics.stageScale || 1;
        const tileIconSize = metrics.toIcon ? metrics.toIcon(20) : 20;
        const tileStageIconSize = metrics.toStage ? metrics.toStage(20) : 20;

        // Inline submenu / context action view for SNI items and 3rd-party panel indicators
        if (this._activeSubmenuEntry) {
            const { entry, menuItems } = this._activeSubmenuEntry;
            const subHeader = new St.BoxLayout({
                style_class: 'aero7-hidden-header',
                orientation: Clutter.Orientation.HORIZONTAL,
                x_expand: true,
            });
            const backBtn = new St.Button({
                style_class: 'aero7-flyout-icon-tool-btn',
                label: `◂ ${this._t('tray.backToGrid')}`,
                y_align: Clutter.ActorAlign.CENTER,
            });
            backBtn.connect('clicked', () => {
                this._activeSubmenuEntry = null;
                this._renderBody();
            });
            subHeader.add_child(backBtn);

            const titleLbl = new St.Label({
                style_class: 'aero7-hidden-header-title',
                text: entry.label,
                x_expand: true,
                y_align: Clutter.ActorAlign.CENTER,
            });
            titleLbl.clutter_text.ellipsize = Pango.EllipsizeMode.END;
            subHeader.add_child(titleLbl);
            this._contentHost.add_child(subHeader);

            if (entry.tooltip && entry.tooltip !== entry.label) {
                const ttLbl = new St.Label({
                    style_class: 'aero7-flyout-status-banner',
                    text: entry.tooltip,
                    x_expand: true,
                });
                ttLbl.clutter_text.line_wrap = true;
                this._contentHost.add_child(ttLbl);
            }

            const subList = new St.BoxLayout({
                style_class: 'aero7-hidden-submenu-list',
                orientation: Clutter.Orientation.VERTICAL,
                x_expand: true,
            });

            const addActionRow = (label, onActivate, reactive = true) => {
                const rowBtn = new St.Button({
                    style_class: 'aero7-hidden-submenu-item',
                    x_expand: true,
                    reactive,
                    can_focus: reactive,
                    child: new St.Label({
                        text: label,
                        x_align: Clutter.ActorAlign.START,
                    }),
                });
                if (reactive)
                    rowBtn.connect('clicked', onActivate);
                subList.add_child(rowBtn);
            };

            if (entry.kind === 'sni' && entry.sniItem) {
                addActionRow(
                    this._tFallback('tray.sniActivate', 'Open / Activate'),
                    () => {
                        const [px, py] = global.get_pointer();
                        this.close();
                        this._sniWatcher?.activateItem(entry.sniItem, px, py);
                    }
                );
                addActionRow(
                    this._tFallback('tray.sniSecondaryActivate', 'Secondary Action'),
                    () => {
                        const [px, py] = global.get_pointer();
                        this.close();
                        this._sniWatcher?.secondaryActivateItem(entry.sniItem, px, py);
                    }
                );
                addActionRow(
                    this._tFallback('tray.sniContextMenu', 'App Context Menu'),
                    () => {
                        const [px, py] = global.get_pointer();
                        this.close();
                        this._sniWatcher?.contextMenuItem(entry.sniItem, px, py);
                    }
                );
            }

            // Pin / Hide in overflow toggle (backed by pinned-sni-ids when present in schema)
            if (entry.stableId) {
                const currentlyPinned = this.isSniPinned(entry.stableId);
                const pinLabel = currentlyPinned
                    ? this._tFallback('tray.hideInPopup', 'Hide in hidden icons popup')
                    : this._tFallback('tray.pinToTaskbar', 'Show icon on taskbar');
                addActionRow(pinLabel, () => {
                    this.toggleSniPinned(entry.stableId);
                });
            }

            if (menuItems.length > 0) {
                subList.add_child(new St.Widget({
                    style_class: 'aero7-hidden-sep',
                    x_expand: true,
                }));
                for (const mItem of menuItems.slice(0, 12)) {
                    addActionRow(
                        mItem.label,
                        () => {
                            this.close();
                            mItem.activate();
                        },
                        mItem.reactive
                    );
                }
            }

            this._contentHost.add_child(subList);
            this._layoutPopup();
            return;
        }

        // Standard Win7 Hidden Icons Grid: Native SNI items + non-SNI top-panel proxies
        const trayEntries = this._collectAggregatedTrayEntries();
        if (trayEntries.length > 0) {
            const hasNativeSni = trayEntries.some(e => e.kind === 'sni');
            const captionText = hasNativeSni
                ? this._tFallback('tray.sniApps', 'App Tray Icons (SNI)')
                : this._t('tray.extSection');
            this._contentHost.add_child(new St.Label({
                style_class: 'aero7-hidden-section-caption',
                text: captionText,
                x_align: Clutter.ActorAlign.START,
            }));

            const proxyTiles = trayEntries.map(entry => ({
                label: entry.label,
                tooltip: entry.tooltip || '',
                pinned: Boolean(entry.pinned),
                gicon: entry.kind === 'panel' ? entry.iconInfo?.gicon : null,
                iconName: entry.kind === 'panel' ? entry.iconInfo?.iconName : null,
                createIcon: entry.kind === 'sni'
                    ? (icoSz, stgSz) => createSniIconActor(entry.sniItem, icoSz, stgSz)
                    : null,
                onClick: () => this._activateIndicatorEntry(entry),
                onMiddleClick: entry.kind === 'sni'
                    ? () => this._secondaryActivateSniEntry(entry)
                    : null,
                onRightClick: () => {
                    if (entry.kind === 'sni') {
                        this._openSniContextMenu(entry);
                    } else {
                        const menuItems = extractIndicatorMenuItems(entry.indicator);
                        this._openInlineContextView(entry, menuItems);
                    }
                },
            }));

            const grid = this._buildTileGrid(proxyTiles, 3, tileIconSize, tileStageIconSize);
            if (proxyTiles.length > 9) {
                const scroll = new St.ScrollView({
                    overlay_scrollbars: true,
                    hscrollbar_policy: St.PolicyType.NEVER,
                    vscrollbar_policy: St.PolicyType.AUTOMATIC,
                    style: `max-height: ${Math.round(186 * stageScale)}px;`,
                });
                scroll.set_child(grid);
                this._contentHost.add_child(scroll);
            } else {
                this._contentHost.add_child(grid);
            }
            this._contentHost.add_child(new St.Widget({
                style_class: 'aero7-hidden-sep',
                x_expand: true,
            }));
        }

        this._contentHost.add_child(new St.Label({
            style_class: 'aero7-hidden-section-caption',
            text: this._t('tray.quickSection'),
            x_align: Clutter.ActorAlign.START,
        }));

        const quickTiles = [
            {
                label: this._t('tray.toolTaskMgr'),
                iconName: 'utilities-system-monitor-symbolic',
                onClick: () => {
                    this.close();
                    launchAeroApp('aero7-taskmgr', 'org.aero7.TaskManager.desktop', 'gnome-system-monitor');
                },
            },
            {
                label: this._t('tray.toolSnip'),
                iconName: 'applets-screenshooter-symbolic',
                onClick: () => {
                    this.close();
                    launchAeroApp('aero7-snipping-tool', 'org.aero7.SnippingTool.desktop');
                },
            },
            {
                label: this._t('tray.toolRun'),
                iconName: 'system-run-symbolic',
                onClick: () => {
                    this.close();
                    launchAeroApp('aero7-run', 'org.aero7.Run.desktop');
                },
            },
            {
                label: this._t('tray.toolGadgets'),
                iconName: 'view-grid-symbolic',
                onClick: () => {
                    this.close();
                    launchAeroApp('aero7-gadgets', 'org.aero7.Gadgets.desktop');
                },
            },
            {
                label: this._t('tray.toolDisplay'),
                iconName: 'video-display-symbolic',
                onClick: () => {
                    this.close();
                    launchControlPanel('display');
                },
            },
            {
                label: this._t('tray.toolPrefs'),
                iconName: 'preferences-desktop-wallpaper-symbolic',
                onClick: () => {
                    this.close();
                    try {
                        GLib.spawn_command_line_async('gnome-extensions prefs aero7-glass@aero7-theme');
                    } catch (_e) {
                        // Ignore
                    }
                },
            },
        ];
        this._contentHost.add_child(this._buildTileGrid(quickTiles, 3, tileIconSize, tileStageIconSize));
        this._layoutPopup();
    }

    _layoutPopup() {
        if (!this._isOpen || !this._root)
            return;
        const monitor = getMonitorForActor(this._anchorActor) || Main.layoutManager.primaryMonitor;
        if (!monitor)
            return;

        const metrics = getMonitorMetrics(monitor, this._settings);
        const workArea = getMonitorWorkArea(monitor, this._settings);
        const stageScale = metrics.stageScale || 1;
        const insets = getWorkAreaInsets(monitor, workArea);
        const margin = Math.round(8 * stageScale);
        const gap = Math.round(6 * stageScale);

        const popW = Math.min(Math.round(268 * stageScale), Math.max(Math.round(200 * stageScale), workArea.width - margin * 2));
        const maxPopH = Math.min(
            Math.round(460 * stageScale),
            Math.max(Math.round(180 * stageScale), workArea.height - margin * 2 - gap)
        );

        this._root.width = popW;
        const [, natH] = this._root.get_preferred_height(popW);
        const popH = Math.max(Math.round(168 * stageScale), Math.min(maxPopH, Math.ceil(natH)));

        let anchorX = workArea.x + workArea.width - popW - Math.round(120 * stageScale);
        if (this._anchorActor && this._anchorActor.get_stage()) {
            const [ax] = this._anchorActor.get_transformed_position();
            const [aw] = this._anchorActor.get_transformed_size();
            anchorX = Math.round(ax + aw / 2 - popW / 2);
        }
        const desiredY = workArea.y + workArea.height - popH - gap;
        const clamped = clampRectToMonitor(anchorX, desiredY, popW, popH, monitor, insets, margin);

        this._root.set_size(clamped.width, clamped.height);
        if (this._glassBackdrop?.actor)
            this._glassBackdrop.actor.set_size(clamped.width, clamped.height);
        this._root.set_position(clamped.x, clamped.y);
    }

    updateSettings() {
        if (this._destroyed)
            return;
        this._onSniChangedCallback?.(this.getSniStateSummary());
        if (!this._isOpen)
            return;
        if (this._glassBackdrop) {
            this._glassBackdrop.updateGlass({
                tintHex: this._settings.get_string('glass-tint-color'),
                opacity: Math.min(0.78, this._settings.get_double('glass-opacity') + 0.08),
                blurRadius: this._settings.get_int('blur-radius'),
                streakIntensity: this._settings.get_double('streak-intensity'),
            });
        }
        const curLang = getThemeLang(this._settings);
        if (this._lastLang && curLang !== this._lastLang) {
            const anchor = this._anchorActor;
            this.open(anchor);
            return;
        }
        this._lastLang = curLang;
        this._renderBody();
    }

    close() {
        this._menuFetchToken += 1;
        this._isOpen = false;
        this._activeSubmenuEntry = null;
        if (this._stageKeyId) {
            try { global.stage.disconnect(this._stageKeyId); } catch (_e) { /* ignore */ }
            this._stageKeyId = 0;
        }
        this._contentHost = null;
        this._glassBackdrop = null;
        if (this._root) {
            this._root.destroy();
            this._root = null;
        }
        if (this._overlay) {
            this._overlay.destroy();
            this._overlay = null;
        }
    }

    destroy() {
        this._destroyed = true;
        this.close();
        if (this._sniWatcher) {
            this._sniWatcher.destroy();
            this._sniWatcher = null;
        }
        this._localPinnedSniIds.clear();
        this._anchorActor = null;
        this._onBeforeOpen = null;
        this._onSniChangedCallback = null;
    }
}

// === 2. BATTERY / POWER SYSFS DETECTOR & WIN7 POWER PLAN FLYOUT ===

function readBatterySnapshot() {
    const basePath = '/sys/class/power_supply';
    const baseDir = Gio.File.new_for_path(basePath);
    if (!baseDir.query_exists(null))
        return { hasBattery: false };

    const batPaths = [];
    let acOnline = false;

    try {
        const enumerator = baseDir.enumerate_children(
            'standard::name',
            Gio.FileQueryInfoFlags.NONE,
            null
        );
        let info;
        while ((info = enumerator.next_file(null)) !== null) {
            const name = info.get_name();
            if (!name)
                continue;
            const fullPath = `${basePath}/${name}`;
            if (/^BAT/i.test(name)) {
                const present = readSysfsText(`${fullPath}/present`);
                if (present !== '0')
                    batPaths.push(fullPath);
            } else if (/^(AC|ACAD|ADP)/i.test(name)) {
                if (readSysfsText(`${fullPath}/online`) === '1')
                    acOnline = true;
            }
        }
        enumerator.close(null);
    } catch (_e) {
        return { hasBattery: false };
    }

    if (batPaths.length === 0)
        return { hasBattery: false };

    batPaths.sort();

    let totalCap = 0;
    let capCount = 0;
    let totalNow = 0;
    let totalFull = 0;
    let totalDesign = 0;
    let totalRate = 0;
    let status = 'Unknown';

    for (const bp of batPaths) {
        const st = readSysfsText(`${bp}/status`) || 'Unknown';
        if (st === 'Charging' || (status !== 'Charging' && st === 'Discharging') || status === 'Unknown')
            status = st;

        let cap = readSysfsInt(`${bp}/capacity`);
        const eNow = readSysfsInt(`${bp}/energy_now`);
        const eFull = readSysfsInt(`${bp}/energy_full`);
        const eDesign = readSysfsInt(`${bp}/energy_full_design`);
        const pNow = readSysfsInt(`${bp}/power_now`);

        const cNow = readSysfsInt(`${bp}/charge_now`);
        const cFull = readSysfsInt(`${bp}/charge_full`);
        const cDesign = readSysfsInt(`${bp}/charge_full_design`);
        const iNow = readSysfsInt(`${bp}/current_now`);

        if (eNow !== null && eFull !== null && eFull > 0) {
            totalNow += eNow;
            totalFull += eFull;
            if (eDesign && eDesign > 0)
                totalDesign += eDesign;
            if (pNow && pNow > 0)
                totalRate += pNow;
            if (cap === null)
                cap = Math.round((eNow / eFull) * 100);
        } else if (cNow !== null && cFull !== null && cFull > 0) {
            totalNow += cNow;
            totalFull += cFull;
            if (cDesign && cDesign > 0)
                totalDesign += cDesign;
            if (iNow && iNow > 0)
                totalRate += iNow;
            if (cap === null)
                cap = Math.round((cNow / cFull) * 100);
        }

        if (cap !== null) {
            totalCap += Math.max(0, Math.min(100, cap));
            capCount += 1;
        }
    }

    const percent = totalFull > 0
        ? Math.max(0, Math.min(100, Math.round((totalNow / totalFull) * 100)))
        : (capCount > 0 ? Math.round(totalCap / capCount) : 0);

    let timeMinutes = null;
    if (totalRate > 0 && totalFull > 0) {
        if (status === 'Discharging' && totalNow > 0) {
            const mins = Math.round((totalNow / totalRate) * 60);
            if (mins >= 1 && mins <= 2880)
                timeMinutes = mins;
        } else if (status === 'Charging' && totalFull > totalNow) {
            const mins = Math.round(((totalFull - totalNow) / totalRate) * 60);
            if (mins >= 1 && mins <= 1440)
                timeMinutes = mins;
        }
    }

    let healthPct = null;
    if (totalDesign > 0 && totalFull > 0)
        healthPct = Math.max(1, Math.min(100, Math.round((totalFull / totalDesign) * 100)));

    const roundedTen = Math.max(0, Math.min(100, Math.floor(percent / 10) * 10));
    let iconName;
    if (status === 'Full' || (percent >= 99 && (status === 'Charging' || acOnline)))
        iconName = 'battery-level-100-charged-symbolic';
    else if (status === 'Charging')
        iconName = `battery-level-${roundedTen}-charging-symbolic`;
    else
        iconName = `battery-level-${roundedTen}-symbolic`;

    return {
        hasBattery: true,
        percent,
        status,
        acOnline,
        timeMinutes,
        healthPct,
        low: status === 'Discharging' && percent <= 15,
        iconName,
    };
}

function createBatteryGaugeCanvas(state) {
    const pct = Math.max(0, Math.min(100, state?.percent || 0));
    const charging = state?.status === 'Charging';
    const area = new St.DrawingArea({
        style_class: 'aero7-bat-gauge-canvas',
        width: 48,
        height: 28,
        y_align: Clutter.ActorAlign.CENTER,
    });

    area.connect('repaint', (a) => {
        const cr = a.get_context();
        const [w, h] = a.get_surface_size();
        cr.setOperator(Cairo.Operator.CLEAR);
        cr.paint();
        cr.setOperator(Cairo.Operator.OVER);

        const bodyX = 2;
        const bodyY = 4;
        const bodyW = w - 9;
        const bodyH = h - 8;

        // Battery terminal cap
        cr.setSourceRGBA(0.32, 0.42, 0.54, 0.95);
        cr.rectangle(bodyX + bodyW, bodyY + 5, 4, bodyH - 10);
        cr.fill();

        // Outer metallic Win7 battery shell
        const shellGrad = new Cairo.LinearGradient(bodyX, bodyY, bodyX, bodyY + bodyH);
        shellGrad.addColorStopRGB(0.0, 0.96, 0.98, 1.0);
        shellGrad.addColorStopRGB(0.5, 0.85, 0.90, 0.96);
        shellGrad.addColorStopRGB(1.0, 0.76, 0.82, 0.90);
        cr.setSource(shellGrad);
        cr.rectangle(bodyX, bodyY, bodyW, bodyH);
        cr.fill();

        cr.setSourceRGBA(0.26, 0.38, 0.52, 0.95);
        cr.setLineWidth(1.2);
        cr.rectangle(bodyX + 0.6, bodyY + 0.6, bodyW - 1.2, bodyH - 1.2);
        cr.stroke();

        // Charge fill bar
        const pad = 3;
        const fillMaxW = Math.max(0, bodyW - pad * 2);
        const fillW = Math.round((fillMaxW * pct) / 100);
        if (fillW > 0) {
            const fg = new Cairo.LinearGradient(bodyX, bodyY + pad, bodyX, bodyY + bodyH - pad);
            if (pct <= 12 && !charging) {
                fg.addColorStopRGB(0.0, 0.95, 0.42, 0.36);
                fg.addColorStopRGB(0.5, 0.82, 0.18, 0.16);
                fg.addColorStopRGB(1.0, 0.68, 0.12, 0.12);
            } else if (pct <= 25 && !charging) {
                fg.addColorStopRGB(0.0, 0.99, 0.78, 0.28);
                fg.addColorStopRGB(0.5, 0.92, 0.58, 0.10);
                fg.addColorStopRGB(1.0, 0.82, 0.46, 0.06);
            } else {
                fg.addColorStopRGB(0.0, 0.54, 0.92, 0.46);
                fg.addColorStopRGB(0.45, 0.20, 0.74, 0.24);
                fg.addColorStopRGB(1.0, 0.14, 0.58, 0.18);
            }
            cr.setSource(fg);
            cr.rectangle(bodyX + pad, bodyY + pad, fillW, bodyH - pad * 2);
            cr.fill();

            // Upper specular highlight gloss
            cr.setSourceRGBA(1.0, 1.0, 1.0, 0.38);
            cr.rectangle(bodyX + pad, bodyY + pad, fillW, Math.max(2, Math.floor((bodyH - pad * 2) * 0.42)));
            cr.fill();
        }

        // Lightning bolt overlay while charging
        if (charging) {
            const cx = bodyX + bodyW * 0.5;
            const cy = bodyY + bodyH * 0.5;
            cr.moveTo(cx + 2, cy - 6);
            cr.lineTo(cx - 4, cy + 1);
            cr.lineTo(cx, cy + 1);
            cr.lineTo(cx - 2, cy + 6);
            cr.lineTo(cx + 4, cy - 1);
            cr.lineTo(cx, cy - 1);
            cr.closePath();
            cr.setSourceRGBA(1.0, 0.95, 0.35, 0.98);
            cr.fillPreserve();
            cr.setSourceRGBA(0.32, 0.22, 0.0, 0.88);
            cr.setLineWidth(0.9);
            cr.stroke();
        }

        cr.$dispose();
    });

    return area;
}

export class AeroBatteryTray {
    constructor(settings, callbacks = {}) {
        this._settings = settings;
        this._onBeforeOpen = callbacks.onBeforeOpen || null;
        this._onStateChanged = callbacks.onStateChanged || null;

        this._isOpen = false;
        this._destroyed = false;
        this._anchorActor = null;
        this._lastLang = null;

        this._overlay = null;
        this._root = null;
        this._glassBackdrop = null;
        this._contentHost = null;
        this._stageKeyId = 0;
        this._pollTimerId = 0;
        this._activeProcs = new Set();
        this._queryToken = 0;

        this._state = { hasBattery: false };
        this._powerProfiles = {
            available: false,
            active: null,
            profiles: [],
        };

        this.refresh();
        this._schedulePoll();
    }

    get isOpen() {
        return this._isOpen;
    }

    get state() {
        return this._state;
    }

    _t(key, vars = null) {
        return t(getThemeLang(this._settings), key, vars);
    }

    refresh() {
        if (this._destroyed)
            return this._state;
        this._state = readBatterySnapshot();
        this._onStateChanged?.(this._state);
        if (this._isOpen) {
            if (!this._state.hasBattery)
                this.close();
            else
                this._renderContent();
        }
        return this._state;
    }

    _schedulePoll() {
        this._stopPoll();
        if (this._destroyed)
            return;
        const sec = this._isOpen
            ? BATTERY_POLL_OPEN_SEC
            : (this._state.hasBattery ? BATTERY_POLL_IDLE_SEC : 60);
        this._pollTimerId = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, sec, () => {
            this._pollTimerId = 0;
            if (this._destroyed)
                return GLib.SOURCE_REMOVE;
            this.refresh();
            this._schedulePoll();
            return GLib.SOURCE_REMOVE;
        });
    }

    _stopPoll() {
        if (this._pollTimerId) {
            GLib.Source.remove(this._pollTimerId);
            this._pollTimerId = 0;
        }
    }

    async _queryPowerProfiles(token) {
        const [getRes, listRes] = await Promise.all([
            runAsyncCommand(['powerprofilesctl', 'get'], this._activeProcs),
            runAsyncCommand(['powerprofilesctl', 'list'], this._activeProcs),
        ]);
        if (this._destroyed || !this._isOpen || token !== this._queryToken)
            return;

        if (!getRes.ok && !listRes.ok) {
            this._powerProfiles = { available: false, active: null, profiles: [] };
            this._renderContent();
            return;
        }

        const active = (getRes.stdout || '').trim() || null;
        const found = [];
        for (const line of (listRes.stdout || '').split('\n')) {
            const m = line.match(/^\s*\*?\s*(performance|balanced|power-saver)\s*:/);
            if (m && !found.includes(m[1]))
                found.push(m[1]);
        }
        if (found.length === 0 && active)
            found.push(active);

        this._powerProfiles = {
            available: found.length > 0,
            active,
            profiles: found,
        };
        this._renderContent();
    }

    async _setPowerProfile(profileName) {
        const token = this._queryToken;
        const res = await runAsyncCommand(['powerprofilesctl', 'set', profileName], this._activeProcs);
        if (this._destroyed || !this._isOpen || token !== this._queryToken)
            return;
        if (res.ok) {
            this._powerProfiles.active = profileName;
            this._renderContent();
        }
    }

    toggle(anchorActor = null) {
        if (this._isOpen) {
            this.close();
            return;
        }
        this.open(anchorActor);
    }

    open(anchorActor = null) {
        if (this._destroyed)
            return;
        this._state = readBatterySnapshot();
        this._onStateChanged?.(this._state);
        if (!this._state.hasBattery)
            return;

        const monitor = getMonitorForActor(anchorActor) || Main.layoutManager.primaryMonitor;
        if (!monitor)
            return;

        if (this._onBeforeOpen)
            this._onBeforeOpen();
        this.close();

        this._isOpen = true;
        this._anchorActor = anchorActor;
        this._lastLang = getThemeLang(this._settings);
        const token = ++this._queryToken;

        const workArea = getMonitorWorkArea(monitor, this._settings);

        this._overlay = new St.Widget({
            x: monitor.x,
            y: monitor.y,
            width: monitor.width,
            height: Math.max(1, workArea.height + Math.max(0, workArea.y - monitor.y)),
            reactive: true,
        });
        this._overlay.connect('button-press-event', () => {
            this.close();
            return Clutter.EVENT_STOP;
        });
        Main.uiGroup.add_child(this._overlay);

        this._root = new St.Widget({
            style_class: 'aero7-quick-popup-root aero7-bat-popup-root',
            layout_manager: new Clutter.BinLayout(),
            reactive: true,
        });

        this._glassBackdrop = createGlassBackdrop({
            styleClass: 'aero7-quick-glass',
            blurRadius: this._settings.get_int('blur-radius'),
            brightness: 0.94,
            tintHex: this._settings.get_string('glass-tint-color'),
            opacity: Math.min(0.78, this._settings.get_double('glass-opacity') + 0.08),
            streakIntensity: this._settings.get_double('streak-intensity'),
            glossSplit: 0.28,
            rimStrength: 0.86,
            radius: 7.0,
        });
        this._root.add_child(this._glassBackdrop.actor);

        const frame = new St.BoxLayout({
            style_class: 'aero7-bat-flyout-frame',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
        });

        const body = new St.BoxLayout({
            style_class: 'aero7-bat-flyout-body',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
        });

        this._contentHost = new St.BoxLayout({
            style_class: 'aero7-bat-content',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
        });
        body.add_child(this._contentHost);

        const footer = new St.BoxLayout({
            style_class: 'aero7-flyout-footer',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });
        const moreBtn = new St.Button({
            style_class: 'aero7-flyout-link-btn',
            label: this._t('bat.moreOptions'),
            x_expand: true,
            x_align: Clutter.ActorAlign.START,
            y_align: Clutter.ActorAlign.CENTER,
        });
        moreBtn.connect('clicked', () => {
            this.close();
            launchControlPanel('power');
        });
        footer.add_child(moreBtn);
        body.add_child(footer);

        frame.add_child(body);
        this._root.add_child(frame);
        Main.uiGroup.add_child(this._root);

        this._stageKeyId = global.stage.connect('key-press-event', (_actor, event) => {
            if (event.get_key_symbol() === Clutter.KEY_Escape) {
                this.close();
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });

        this._renderContent();
        this._schedulePoll();
        this._queryPowerProfiles(token);
    }

    _formatMinutes(totalMins) {
        const h = Math.floor(totalMins / 60);
        const m = totalMins % 60;
        if (h > 0)
            return this._t('bat.timeHm', { h, m });
        return this._t('bat.timeM', { m });
    }

    _statusCaption() {
        const s = this._state.status;
        if (s === 'Charging')
            return this._t('bat.charging');
        if (s === 'Discharging')
            return this._t('bat.discharging');
        if (s === 'Full')
            return this._t('bat.full');
        if (s === 'Not charging')
            return this._t('bat.notCharging');
        return this._t('bat.unknown');
    }

    _renderContent() {
        if (!this._isOpen || !this._contentHost || this._destroyed)
            return;
        this._contentHost.destroy_all_children();

        // Top Summary Row: Cairo Battery Gauge + Percentage + Status & Time Estimate
        const summary = new St.BoxLayout({
            style_class: 'aero7-bat-summary',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });
        summary.add_child(createBatteryGaugeCanvas(this._state));

        const infoCol = new St.BoxLayout({
            style_class: 'aero7-bat-summary-text',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_align: Clutter.ActorAlign.CENTER,
        });
        infoCol.add_child(new St.Label({
            style_class: 'aero7-bat-pct-title',
            text: `${this._state.percent}% — ${this._statusCaption()}`,
            x_align: Clutter.ActorAlign.START,
        }));

        if (this._state.timeMinutes !== null) {
            const timeStr = this._formatMinutes(this._state.timeMinutes);
            const key = this._state.status === 'Charging' ? 'bat.untilFull' : 'bat.remaining';
            infoCol.add_child(new St.Label({
                style_class: 'aero7-bat-sub-label',
                text: this._t(key, { time: timeStr }),
                x_align: Clutter.ActorAlign.START,
            }));
        }
        if (this._state.healthPct !== null) {
            infoCol.add_child(new St.Label({
                style_class: 'aero7-bat-sub-label',
                text: this._t('bat.health', { pct: this._state.healthPct }),
                x_align: Clutter.ActorAlign.START,
            }));
        }
        summary.add_child(infoCol);
        this._contentHost.add_child(summary);

        // Power Plans Radio List
        this._contentHost.add_child(new St.Label({
            style_class: 'aero7-bat-plans-header',
            text: this._t('bat.plansHeader'),
            x_align: Clutter.ActorAlign.START,
        }));

        const planMeta = [
            { id: 'balanced', titleKey: 'bat.planBalanced', descKey: 'bat.planBalancedDesc' },
            { id: 'power-saver', titleKey: 'bat.planSaver', descKey: 'bat.planSaverDesc' },
            { id: 'performance', titleKey: 'bat.planPerf', descKey: 'bat.planPerfDesc' },
        ];

        if (!this._powerProfiles.available) {
            this._contentHost.add_child(new St.Label({
                style_class: 'aero7-bat-unavail-label',
                text: this._t('bat.profilesUnavailable'),
                x_align: Clutter.ActorAlign.START,
            }));
        } else {
            const visiblePlans = planMeta.filter(p => this._powerProfiles.profiles.includes(p.id));
            for (const plan of visiblePlans) {
                const isActive = this._powerProfiles.active === plan.id;
                const row = new St.BoxLayout({
                    style_class: 'aero7-bat-plan-inner',
                    orientation: Clutter.Orientation.HORIZONTAL,
                    x_expand: true,
                });
                row.add_child(new St.Label({
                    style_class: isActive ? 'aero7-bat-radio active' : 'aero7-bat-radio',
                    text: isActive ? '●' : '○',
                    y_align: Clutter.ActorAlign.START,
                }));

                const textCol = new St.BoxLayout({
                    style_class: 'aero7-bat-plan-text',
                    orientation: Clutter.Orientation.VERTICAL,
                    x_expand: true,
                });
                textCol.add_child(new St.Label({
                    style_class: 'aero7-bat-plan-title',
                    text: this._t(plan.titleKey),
                    x_align: Clutter.ActorAlign.START,
                }));
                const descLbl = new St.Label({
                    style_class: 'aero7-bat-plan-desc',
                    text: this._t(plan.descKey),
                    x_align: Clutter.ActorAlign.START,
                });
                descLbl.clutter_text.line_wrap = true;
                textCol.add_child(descLbl);
                row.add_child(textCol);

                const btn = new St.Button({
                    style_class: isActive ? 'aero7-bat-plan-btn active' : 'aero7-bat-plan-btn',
                    x_expand: true,
                    can_focus: true,
                    child: row,
                });
                btn.connect('clicked', () => this._setPowerProfile(plan.id));
                this._contentHost.add_child(btn);
            }
        }

        this._layoutPopup();
    }

    _layoutPopup() {
        if (!this._isOpen || !this._root)
            return;
        const monitor = getMonitorForActor(this._anchorActor) || Main.layoutManager.primaryMonitor;
        if (!monitor)
            return;

        const metrics = getMonitorMetrics(monitor, this._settings);
        const workArea = getMonitorWorkArea(monitor, this._settings);
        const stageScale = metrics.stageScale || 1;
        const insets = getWorkAreaInsets(monitor, workArea);
        const margin = Math.round(8 * stageScale);
        const gap = Math.round(6 * stageScale);

        const popW = Math.min(Math.round(316 * stageScale), Math.max(Math.round(220 * stageScale), workArea.width - margin * 2));
        const maxPopH = Math.min(
            Math.round(420 * stageScale),
            Math.max(Math.round(180 * stageScale), workArea.height - margin * 2 - gap)
        );

        this._root.width = popW;
        const [, natH] = this._root.get_preferred_height(popW);
        const popH = Math.max(Math.round(176 * stageScale), Math.min(maxPopH, Math.ceil(natH)));

        let anchorX = workArea.x + workArea.width - popW - Math.round(80 * stageScale);
        if (this._anchorActor && this._anchorActor.get_stage()) {
            const [ax] = this._anchorActor.get_transformed_position();
            const [aw] = this._anchorActor.get_transformed_size();
            anchorX = Math.round(ax + aw / 2 - popW / 2);
        }
        const desiredY = workArea.y + workArea.height - popH - gap;
        const clamped = clampRectToMonitor(anchorX, desiredY, popW, popH, monitor, insets, margin);

        this._root.set_size(clamped.width, clamped.height);
        if (this._glassBackdrop?.actor)
            this._glassBackdrop.actor.set_size(clamped.width, clamped.height);
        this._root.set_position(clamped.x, clamped.y);
    }

    updateSettings() {
        if (!this._isOpen || this._destroyed)
            return;
        if (this._glassBackdrop) {
            this._glassBackdrop.updateGlass({
                tintHex: this._settings.get_string('glass-tint-color'),
                opacity: Math.min(0.78, this._settings.get_double('glass-opacity') + 0.08),
                blurRadius: this._settings.get_int('blur-radius'),
                streakIntensity: this._settings.get_double('streak-intensity'),
            });
        }
        const curLang = getThemeLang(this._settings);
        if (this._lastLang && curLang !== this._lastLang) {
            const anchor = this._anchorActor;
            this.open(anchor);
            return;
        }
        this._lastLang = curLang;
        this._layoutPopup();
    }

    close() {
        this._queryToken += 1;
        this._isOpen = false;
        cancelActiveProcs(this._activeProcs);
        if (this._stageKeyId) {
            try { global.stage.disconnect(this._stageKeyId); } catch (_e) { /* ignore */ }
            this._stageKeyId = 0;
        }
        this._contentHost = null;
        this._glassBackdrop = null;
        if (this._root) {
            this._root.destroy();
            this._root = null;
        }
        if (this._overlay) {
            this._overlay.destroy();
            this._overlay = null;
        }
        if (!this._destroyed)
            this._schedulePoll();
    }

    destroy() {
        this._destroyed = true;
        this._stopPoll();
        this.close();
        this._anchorActor = null;
        this._onBeforeOpen = null;
        this._onStateChanged = null;
    }
}

// === 3. IBUS / XKB INPUT METHOD INDICATOR & WIN7 LANGUAGE SWITCHER FLYOUT ===

export class AeroInputMethodTray {
    constructor(settings, callbacks = {}) {
        this._settings = settings;
        this._onBeforeOpen = callbacks.onBeforeOpen || null;
        this._onStateChanged = callbacks.onStateChanged || null;

        this._isOpen = false;
        this._destroyed = false;
        this._anchorActor = null;
        this._lastLang = null;

        this._overlay = null;
        this._root = null;
        this._glassBackdrop = null;
        this._listBox = null;
        this._stageKeyId = 0;

        this._ism = null;
        this._ismSignals = [];
        this._connectInputSourceManager();
    }

    get isOpen() {
        return this._isOpen;
    }

    _t(key, vars = null) {
        return t(getThemeLang(this._settings), key, vars);
    }

    _connectInputSourceManager() {
        try {
            this._ism = InputSourceManager.getInputSourceManager();
        } catch (_e) {
            this._ism = null;
        }
        if (!this._ism) {
            this._emitState();
            return;
        }

        const sub = (sig, fn) => {
            try {
                const id = this._ism.connect(sig, fn);
                this._ismSignals.push([this._ism, id]);
            } catch (_e) {
                // Ignore
            }
        };
        sub('current-source-changed', () => {
            this._emitState();
            if (this._isOpen)
                this._renderSources();
        });
        sub('sources-changed', () => {
            this._emitState();
            if (this._isOpen)
                this._renderSources();
        });

        this._emitState();
    }

    _getOrderedSources() {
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

    getStateSummary() {
        const sources = this._getOrderedSources();
        const cur = this._ism?.currentSource || sources[0] || null;
        if (!cur || sources.length === 0) {
            return {
                available: false,
                shortCode: 'EN',
                displayName: '',
                count: 0,
            };
        }
        return {
            available: true,
            shortCode: resolveInputShortCode(cur),
            displayName: cur.displayName || cur.id || '',
            count: sources.length,
        };
    }

    _emitState() {
        if (this._destroyed)
            return;
        this._onStateChanged?.(this.getStateSummary());
    }

    toggle(anchorActor = null) {
        if (this._isOpen) {
            this.close();
            return;
        }
        this.open(anchorActor);
    }

    open(anchorActor = null) {
        if (this._destroyed)
            return;
        const monitor = getMonitorForActor(anchorActor) || Main.layoutManager.primaryMonitor;
        if (!monitor)
            return;

        if (this._onBeforeOpen)
            this._onBeforeOpen();
        this.close();

        this._isOpen = true;
        this._anchorActor = anchorActor;
        this._lastLang = getThemeLang(this._settings);

        const workArea = getMonitorWorkArea(monitor, this._settings);

        this._overlay = new St.Widget({
            x: monitor.x,
            y: monitor.y,
            width: monitor.width,
            height: Math.max(1, workArea.height + Math.max(0, workArea.y - monitor.y)),
            reactive: true,
        });
        this._overlay.connect('button-press-event', () => {
            this.close();
            return Clutter.EVENT_STOP;
        });
        Main.uiGroup.add_child(this._overlay);

        this._root = new St.Widget({
            style_class: 'aero7-quick-popup-root aero7-ime-popup-root',
            layout_manager: new Clutter.BinLayout(),
            reactive: true,
        });

        this._glassBackdrop = createGlassBackdrop({
            styleClass: 'aero7-quick-glass',
            blurRadius: this._settings.get_int('blur-radius'),
            brightness: 0.94,
            tintHex: this._settings.get_string('glass-tint-color'),
            opacity: Math.min(0.78, this._settings.get_double('glass-opacity') + 0.08),
            streakIntensity: this._settings.get_double('streak-intensity'),
            glossSplit: 0.28,
            rimStrength: 0.86,
            radius: 7.0,
        });
        this._root.add_child(this._glassBackdrop.actor);

        const frame = new St.BoxLayout({
            style_class: 'aero7-ime-flyout-frame',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
        });

        const body = new St.BoxLayout({
            style_class: 'aero7-ime-flyout-body',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
        });

        const header = new St.BoxLayout({
            style_class: 'aero7-ime-header',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });
        header.add_child(new St.Icon({
            icon_name: 'input-keyboard-symbolic',
            icon_size: 16,
            style_class: 'aero7-ime-header-icon',
            y_align: Clutter.ActorAlign.CENTER,
        }));
        header.add_child(new St.Label({
            style_class: 'aero7-ime-header-title',
            text: this._t('ime.title'),
            x_expand: true,
            y_align: Clutter.ActorAlign.CENTER,
        }));
        body.add_child(header);

        this._listBox = new St.BoxLayout({
            style_class: 'aero7-ime-list',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
        });
        body.add_child(this._listBox);

        const footer = new St.BoxLayout({
            style_class: 'aero7-flyout-footer',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });
        const regionBtn = new St.Button({
            style_class: 'aero7-flyout-link-btn',
            label: this._t('ime.regionSettings'),
            x_expand: true,
            x_align: Clutter.ActorAlign.START,
            y_align: Clutter.ActorAlign.CENTER,
        });
        regionBtn.connect('clicked', () => {
            this.close();
            launchControlPanel('region');
        });
        footer.add_child(regionBtn);

        const kbBtn = new St.Button({
            style_class: 'aero7-flyout-icon-tool-btn',
            child: new St.Icon({ icon_name: 'preferences-desktop-keyboard-symbolic', icon_size: 14 }),
            accessible_name: this._t('ime.keyboardSettings'),
            y_align: Clutter.ActorAlign.CENTER,
        });
        kbBtn.connect('clicked', () => {
            this.close();
            try {
                GLib.spawn_command_line_async('gnome-control-center keyboard');
            } catch (_e) {
                // Ignore
            }
        });
        footer.add_child(kbBtn);

        body.add_child(footer);
        frame.add_child(body);
        this._root.add_child(frame);
        Main.uiGroup.add_child(this._root);

        this._stageKeyId = global.stage.connect('key-press-event', (_actor, event) => {
            if (event.get_key_symbol() === Clutter.KEY_Escape) {
                this.close();
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });

        this._renderSources();
    }

    _renderSources() {
        if (!this._isOpen || !this._listBox || this._destroyed)
            return;
        this._listBox.destroy_all_children();

        const sources = this._getOrderedSources();
        const cur = this._ism?.currentSource || null;

        if (sources.length === 0) {
            this._listBox.add_child(new St.Label({
                style_class: 'aero7-ime-empty-label',
                text: this._t('ime.noSources'),
                x_align: Clutter.ActorAlign.START,
            }));
            this._layoutPopup();
            return;
        }

        for (const source of sources) {
            const isActive = cur === source || (cur && cur.index === source.index && cur.id === source.id);
            const code = resolveInputShortCode(source);
            const engineLabel = source.type === 'ibus'
                ? this._t('ime.engineIbus')
                : this._t('ime.engineXkb');

            const row = new St.BoxLayout({
                style_class: 'aero7-ime-row-inner',
                orientation: Clutter.Orientation.HORIZONTAL,
                x_expand: true,
            });
            row.add_child(new St.Label({
                style_class: isActive ? 'aero7-ime-code-badge active' : 'aero7-ime-code-badge',
                text: code,
                x_align: Clutter.ActorAlign.CENTER,
                y_align: Clutter.ActorAlign.CENTER,
            }));

            const textCol = new St.BoxLayout({
                style_class: 'aero7-ime-row-text',
                orientation: Clutter.Orientation.VERTICAL,
                x_expand: true,
                y_align: Clutter.ActorAlign.CENTER,
            });
            const nameLbl = new St.Label({
                style_class: 'aero7-ime-row-name',
                text: source.displayName || source.id || code,
                x_align: Clutter.ActorAlign.START,
            });
            nameLbl.clutter_text.ellipsize = Pango.EllipsizeMode.END;
            textCol.add_child(nameLbl);

            textCol.add_child(new St.Label({
                style_class: 'aero7-ime-row-sub',
                text: engineLabel,
                x_align: Clutter.ActorAlign.START,
            }));
            row.add_child(textCol);

            if (isActive) {
                row.add_child(new St.Label({
                    style_class: 'aero7-ime-check',
                    text: '✓',
                    y_align: Clutter.ActorAlign.CENTER,
                }));
            }

            const btn = new St.Button({
                style_class: isActive ? 'aero7-ime-row-btn active' : 'aero7-ime-row-btn',
                x_expand: true,
                can_focus: true,
                child: row,
            });
            btn.connect('clicked', () => {
                this.close();
                try {
                    source.activate(true);
                } catch (_e) {
                    // Ignore
                }
            });
            this._listBox.add_child(btn);
        }

        if (sources.length === 1) {
            const hint = new St.Label({
                style_class: 'aero7-ime-hint-label',
                text: this._t('ime.singleHint'),
                x_align: Clutter.ActorAlign.START,
            });
            hint.clutter_text.line_wrap = true;
            this._listBox.add_child(hint);
        }

        this._layoutPopup();
    }

    _layoutPopup() {
        if (!this._isOpen || !this._root)
            return;
        const monitor = getMonitorForActor(this._anchorActor) || Main.layoutManager.primaryMonitor;
        if (!monitor)
            return;

        const metrics = getMonitorMetrics(monitor, this._settings);
        const workArea = getMonitorWorkArea(monitor, this._settings);
        const stageScale = metrics.stageScale || 1;
        const insets = getWorkAreaInsets(monitor, workArea);
        const margin = Math.round(8 * stageScale);
        const gap = Math.round(6 * stageScale);

        const popW = Math.min(Math.round(280 * stageScale), Math.max(Math.round(200 * stageScale), workArea.width - margin * 2));
        const maxPopH = Math.min(
            Math.round(380 * stageScale),
            Math.max(Math.round(160 * stageScale), workArea.height - margin * 2 - gap)
        );

        this._root.width = popW;
        const [, natH] = this._root.get_preferred_height(popW);
        const popH = Math.max(Math.round(132 * stageScale), Math.min(maxPopH, Math.ceil(natH)));

        let anchorX = workArea.x + workArea.width - popW - Math.round(100 * stageScale);
        if (this._anchorActor && this._anchorActor.get_stage()) {
            const [ax] = this._anchorActor.get_transformed_position();
            const [aw] = this._anchorActor.get_transformed_size();
            anchorX = Math.round(ax + aw / 2 - popW / 2);
        }
        const desiredY = workArea.y + workArea.height - popH - gap;
        const clamped = clampRectToMonitor(anchorX, desiredY, popW, popH, monitor, insets, margin);

        this._root.set_size(clamped.width, clamped.height);
        if (this._glassBackdrop?.actor)
            this._glassBackdrop.actor.set_size(clamped.width, clamped.height);
        this._root.set_position(clamped.x, clamped.y);
    }

    updateSettings() {
        if (!this._isOpen || this._destroyed)
            return;
        if (this._glassBackdrop) {
            this._glassBackdrop.updateGlass({
                tintHex: this._settings.get_string('glass-tint-color'),
                opacity: Math.min(0.78, this._settings.get_double('glass-opacity') + 0.08),
                blurRadius: this._settings.get_int('blur-radius'),
                streakIntensity: this._settings.get_double('streak-intensity'),
            });
        }
        const curLang = getThemeLang(this._settings);
        if (this._lastLang && curLang !== this._lastLang) {
            const anchor = this._anchorActor;
            this.open(anchor);
            return;
        }
        this._lastLang = curLang;
        this._layoutPopup();
    }

    close() {
        this._isOpen = false;
        if (this._stageKeyId) {
            try { global.stage.disconnect(this._stageKeyId); } catch (_e) { /* ignore */ }
            this._stageKeyId = 0;
        }
        this._listBox = null;
        this._glassBackdrop = null;
        if (this._root) {
            this._root.destroy();
            this._root = null;
        }
        if (this._overlay) {
            this._overlay.destroy();
            this._overlay = null;
        }
    }

    destroy() {
        this._destroyed = true;
        this.close();
        for (const [obj, id] of this._ismSignals) {
            try { obj.disconnect(id); } catch (_e) { /* ignore */ }
        }
        this._ismSignals = [];
        this._ism = null;
        this._anchorActor = null;
        this._onBeforeOpen = null;
        this._onStateChanged = null;
    }
}

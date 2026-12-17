// Aero7 Glass - Win7 Taskbar Jump Lists, Taskbar Context Menu & Tray Quick Menu
// Extracted from taskbar.js (Wave 12 Phase 2) onto shared glassFlyoutBase.js primitives.
// M20-B (TB-08 / TB-09): XBEL recent docs, desktop-action tasks, per-item Jump List pinning,
// workspace window arrangement (cascade / stacked / side-by-side), Lock Taskbar & Properties.

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as AppFavorites from 'resource:///org/gnome/shell/ui/appFavorites.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {
    clampRectToMonitor,
    getMonitorAtPoint,
    getMonitorMetrics,
    getMonitorWorkArea,
} from '../displayMetrics.js';
import { getThemeLang, t } from '../i18n.js';
import {
    connectMonitorsChangedAutoClose,
    connectStageEscapeDismiss,
    createFlyoutGlassBackdrop,
    createFlyoutOverlay,
    resolveFlyoutMonitor,
    updateFlyoutGlassBackdrop,
} from './glassFlyoutBase.js';
import { launchAeroApp } from './processUtils.js';

const XBEL_CACHE_TTL_US = 5 * 1000 * 1000;
const MAX_XBEL_BYTES = 512 * 1024;
const MAX_XBEL_SCAN = 800;
const MAX_XBEL_CACHED = 180;
const MAX_RECENT_ITEMS = 6;
const MAX_PINNED_ITEMS = 12;
const MAX_VISIBLE_PINNED_ITEMS = 8;
const MAX_TASK_ITEMS = 8;

const CASCADE_DX = 36;
const CASCADE_DY = 36;
const CASCADE_SIZE_RATIO = 0.68;

const OVERLAY_EXCLUDE_RE = /^aero7-(gadget-float|crop-overlay)$/i;

const GENERIC_EXEC_TOKENS = new Set([
    'env', 'sh', 'bash', 'zsh', 'dash', 'python', 'python3', 'node', 'perl', 'ruby',
    'flatpak', 'snap', 'run', 'exec', 'xdg-open', 'gio', 'open', 'app', 'gui', 'desktop',
]);

const BOOKMARK_RE = /<bookmark\b([^>]*?)(?:\/>|>([\s\S]*?)<\/bookmark>)/gi;
const TITLE_RE = /<title>([\s\S]*?)<\/title>/i;
const MIME_RE = /<(?:[a-zA-Z0-9_-]+:)?mime-type\b([^>]*?)\/?>/i;
const APP_TAG_RE = /<(?:[a-zA-Z0-9_-]+:)?application\b([^>]*?)\/?>/gi;
const PRIVATE_RE = /<(?:[a-zA-Z0-9_-]+:)?private\b[^>]*\/?>/i;

function decodeXmlEntities(str) {
    if (!str || typeof str !== 'string')
        return '';
    return str.replace(/&(#x[0-9a-fA-F]+|#\d+|amp|lt|gt|quot|apos);/g, (_m, ent) => {
        if (ent === 'amp')
            return '&';
        if (ent === 'lt')
            return '<';
        if (ent === 'gt')
            return '>';
        if (ent === 'quot')
            return '"';
        if (ent === 'apos')
            return "'";
        if (ent.startsWith('#x') || ent.startsWith('#X')) {
            const cp = parseInt(ent.slice(2), 16);
            return Number.isFinite(cp) && cp > 0 && cp <= 0x10FFFF ? String.fromCodePoint(cp) : '';
        }
        if (ent.startsWith('#')) {
            const cp = parseInt(ent.slice(1), 10);
            return Number.isFinite(cp) && cp > 0 && cp <= 0x10FFFF ? String.fromCodePoint(cp) : '';
        }
        return '';
    });
}

function parseXmlAttr(attrText, attrName) {
    if (!attrText || !attrName)
        return '';
    const re = new RegExp(`(?:^|\\s)${attrName}\\s*=\\s*(?:"([^"]*)"|'([^']*)')`, 'i');
    const match = re.exec(attrText);
    if (!match)
        return '';
    return decodeXmlEntities(match[1] !== undefined ? match[1] : (match[2] || ''));
}

function parseTimestampMs(isoStr) {
    if (!isoStr || typeof isoStr !== 'string')
        return 0;
    const ms = Date.parse(isoStr.trim());
    return Number.isFinite(ms) ? ms : 0;
}

function basenameLower(rawPath) {
    if (!rawPath || typeof rawPath !== 'string')
        return '';
    const cleaned = rawPath.trim().replace(/^['"]|['"]$/g, '').replace(/\/+$/, '');
    if (!cleaned)
        return '';
    const idx = cleaned.lastIndexOf('/');
    return (idx >= 0 ? cleaned.slice(idx + 1) : cleaned).toLowerCase();
}

function extractExecTokens(execStr) {
    if (!execStr || typeof execStr !== 'string')
        return [];
    let raw = execStr.trim();
    if ((raw.startsWith("'") && raw.endsWith("'")) || (raw.startsWith('"') && raw.endsWith('"')))
        raw = raw.slice(1, -1).trim();
    if (!raw)
        return [];

    const parts = [];
    const tokenRe = /"([^"]*)"|'([^']*)'|(\S+)/g;
    let m;
    while ((m = tokenRe.exec(raw)) !== null) {
        const tok = (m[1] ?? m[2] ?? m[3] ?? '').trim();
        if (tok)
            parts.push(tok);
        if (parts.length >= 8)
            break;
    }

    const out = new Set();
    const addCandidate = (token) => {
        const base = basenameLower(token);
        if (!base || base.length < 2 || GENERIC_EXEC_TOKENS.has(base))
            return;
        out.add(base);
        const stripped = base.replace(/\.(desktop|py|sh|bin|exe)$/i, '');
        if (stripped && stripped.length >= 2 && !GENERIC_EXEC_TOKENS.has(stripped)) {
            out.add(stripped);
            if (stripped.includes('_'))
                out.add(stripped.replace(/_/g, '-'));
        }
    };

    for (const part of parts) {
        if (part.startsWith('-') || part.startsWith('%'))
            continue;
        if (/^[A-Za-z_][A-Za-z0-9_]*=/.test(part))
            continue;
        const base = basenameLower(part);
        if (!base)
            continue;
        if (GENERIC_EXEC_TOKENS.has(base))
            continue;
        addCandidate(part);
        // Stop once we have captured the main binary (or wrapper target)
        if (out.size >= 3)
            break;
    }
    return [...out];
}

export function deriveLabelFromUri(uri, fallbackTitle = '') {
    const cleanTitle = typeof fallbackTitle === 'string' ? fallbackTitle.trim() : '';
    if (cleanTitle)
        return cleanTitle;
    if (!uri || typeof uri !== 'string')
        return '';

    if (uri.startsWith('file://')) {
        try {
            const [localPath] = GLib.filename_from_uri(uri);
            if (localPath) {
                const base = GLib.path_get_basename(localPath);
                if (base && base !== '.')
                    return base;
            }
        } catch (_e) {
            // Fall through to generic URI parsing
        }
    }

    const stripped = uri.replace(/[?#].*$/, '').replace(/\/+$/, '');
    const slash = stripped.lastIndexOf('/');
    const tail = slash >= 0 ? stripped.slice(slash + 1) : stripped;
    if (!tail)
        return uri;
    try {
        return decodeURIComponent(tail);
    } catch (_e) {
        return tail;
    }
}

function inferIconFromExtension(uri) {
    const clean = (uri || '').replace(/[?#].*$/, '').toLowerCase();
    const dot = clean.lastIndexOf('.');
    const ext = dot >= 0 ? clean.slice(dot + 1) : '';
    if (ext === 'pdf')
        return 'application-pdf';
    if (['png', 'jpg', 'jpeg', 'gif', 'bmp', 'webp', 'svg', 'ico', 'tiff', 'tif'].includes(ext))
        return 'image-x-generic';
    if (['mp4', 'mkv', 'avi', 'mov', 'webm', 'wmv', 'flv', 'm4v'].includes(ext))
        return 'video-x-generic';
    if (['mp3', 'wav', 'flac', 'ogg', 'm4a', 'aac', 'wma', 'opus'].includes(ext))
        return 'audio-x-generic';
    if (['zip', 'tar', 'gz', 'bz2', 'xz', '7z', 'rar', 'rpm', 'deb'].includes(ext))
        return 'package-x-generic';
    if (['html', 'htm', 'xhtml'].includes(ext))
        return 'text-html';
    if (['doc', 'docx', 'odt', 'rtf'].includes(ext))
        return 'x-office-document';
    if (['xls', 'xlsx', 'ods', 'csv'].includes(ext))
        return 'x-office-spreadsheet';
    if (['ppt', 'pptx', 'odp'].includes(ext))
        return 'x-office-presentation';
    return 'text-x-generic';
}

function resolveIconNameForBookmark(uri, mimeType) {
    const mime = (mimeType || '').trim().toLowerCase();
    if (mime === 'inode/directory')
        return 'folder';
    if (mime === 'application/pdf')
        return 'application-pdf';
    if (mime) {
        try {
            const generic = Gio.content_type_get_generic_icon_name?.(mime);
            if (generic && typeof generic === 'string')
                return generic;
        } catch (_e) {
            // Fall through to extension heuristic
        }
    }
    return inferIconFromExtension(uri);
}

/**
 * Pure lightweight parser for freedesktop `~/.local/share/recently-used.xbel`.
 * Bounds input size and entry count, deduplicates by URI, and returns newest-first entries.
 */
export function parseRecentlyUsedXbel(xmlText, maxEntries = MAX_XBEL_CACHED) {
    if (!xmlText || typeof xmlText !== 'string')
        return [];

    let text = xmlText;
    if (text.length > MAX_XBEL_BYTES) {
        const tailStart = text.length - MAX_XBEL_BYTES;
        const cut = text.indexOf('<bookmark', tailStart);
        text = cut >= 0 ? text.slice(cut) : text.slice(tailStart);
    }

    const byHref = new Map();
    BOOKMARK_RE.lastIndex = 0;
    let scanned = 0;
    let match;

    while ((match = BOOKMARK_RE.exec(text)) !== null) {
        scanned++;
        if (scanned > MAX_XBEL_SCAN)
            break;

        const attrs = match[1] || '';
        const inner = match[2] || '';
        const href = parseXmlAttr(attrs, 'href').trim();
        if (!href)
            continue;

        let timestamp = Math.max(
            parseTimestampMs(parseXmlAttr(attrs, 'visited')),
            parseTimestampMs(parseXmlAttr(attrs, 'modified')),
            parseTimestampMs(parseXmlAttr(attrs, 'added'))
        );

        const titleMatch = TITLE_RE.exec(inner);
        const title = titleMatch ? decodeXmlEntities(titleMatch[1]).trim() : '';

        const mimeMatch = MIME_RE.exec(inner);
        const mimeType = mimeMatch ? parseXmlAttr(mimeMatch[1], 'type').trim().toLowerCase() : '';
        const isPrivate = PRIVATE_RE.test(inner);

        const applications = [];
        APP_TAG_RE.lastIndex = 0;
        let appMatch;
        while ((appMatch = APP_TAG_RE.exec(inner)) !== null) {
            const appAttrs = appMatch[1] || '';
            const name = parseXmlAttr(appAttrs, 'name').trim();
            const exec = parseXmlAttr(appAttrs, 'exec').trim();
            const appMod = parseTimestampMs(parseXmlAttr(appAttrs, 'modified'));
            if (appMod > timestamp)
                timestamp = appMod;
            if (name || exec) {
                applications.push({
                    name,
                    nameLower: name.toLowerCase(),
                    execTokens: extractExecTokens(exec),
                });
            }
        }

        const existing = byHref.get(href);
        if (!existing || timestamp >= existing.timestamp) {
            byHref.set(href, {
                href,
                timestamp,
                title: title || existing?.title || '',
                mimeType: mimeType || existing?.mimeType || '',
                isPrivate,
                applications: applications.length > 0 ? applications : (existing?.applications || []),
            });
        }
    }

    const entries = [...byHref.values()];
    entries.sort((a, b) => b.timestamp - a.timestamp);
    const limit = Math.max(1, Number(maxEntries) || MAX_XBEL_CACHED);
    return entries.slice(0, limit);
}

function getRecentlyUsedPath() {
    try {
        const xdgData = GLib.get_user_data_dir?.();
        if (xdgData && typeof xdgData === 'string') {
            const candidate = GLib.build_filenamev([xdgData, 'recently-used.xbel']);
            if (GLib.file_test(candidate, GLib.FileTest.IS_REGULAR))
                return candidate;
        }
    } catch (_e) {
        // Fall through to standard ~/.local/share path
    }
    return GLib.build_filenamev([GLib.get_home_dir(), '.local', 'share', 'recently-used.xbel']);
}

function getJumpListPinsPath() {
    return GLib.build_filenamev([GLib.get_home_dir(), '.config', 'aero7-glass', 'jumplist-pins.json']);
}

function loadJumpListPinsMap() {
    const path = getJumpListPinsPath();
    try {
        if (!GLib.file_test(path, GLib.FileTest.IS_REGULAR))
            return {};
        const [ok, bytes] = GLib.file_get_contents(path);
        if (!ok || !bytes)
            return {};
        const parsed = JSON.parse(new TextDecoder('utf-8').decode(bytes));
        if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed))
            return {};

        const cleaned = {};
        for (const [appId, rawList] of Object.entries(parsed)) {
            if (!appId || typeof appId !== 'string' || !Array.isArray(rawList))
                continue;
            const seen = new Set();
            const items = [];
            for (const entry of rawList) {
                const uri = typeof entry?.uri === 'string' ? entry.uri.trim() : '';
                if (!uri || seen.has(uri))
                    continue;
                seen.add(uri);
                const label = typeof entry?.label === 'string' && entry.label.trim()
                    ? entry.label.trim()
                    : deriveLabelFromUri(uri);
                const icon = typeof entry?.icon === 'string' && entry.icon.trim()
                    ? entry.icon.trim()
                    : inferIconFromExtension(uri);
                items.push({ uri, label, icon });
                if (items.length >= MAX_PINNED_ITEMS)
                    break;
            }
            if (items.length > 0)
                cleaned[appId] = items;
        }
        return cleaned;
    } catch (_e) {
        return {};
    }
}

function saveJumpListPinsMap(pinsMap) {
    const path = getJumpListPinsPath();
    try {
        const dir = GLib.path_get_dirname(path);
        GLib.mkdir_with_parents(dir, 0o755);
        const payload = `${JSON.stringify(pinsMap || {}, null, 2)}\n`;
        GLib.file_set_contents(path, payload);
        return true;
    } catch (_e) {
        return false;
    }
}

function uriExistsLocally(uri) {
    if (!uri || typeof uri !== 'string')
        return false;
    if (!uri.startsWith('file://'))
        return true;
    try {
        const [localPath] = GLib.filename_from_uri(uri);
        if (!localPath)
            return false;
        return GLib.file_test(localPath, GLib.FileTest.EXISTS);
    } catch (_e) {
        return false;
    }
}

function collectAppMatchProfile(app) {
    const tokens = new Set();
    const supportedMimes = new Set();
    const appId = (app?.get_id?.() || '').trim().toLowerCase();
    const appInfo = app?.get_app_info?.() || null;

    const addToken = (val) => {
        if (!val || typeof val !== 'string')
            return;
        const norm = val.trim().toLowerCase();
        if (!norm || norm.length < 2 || GENERIC_EXEC_TOKENS.has(norm))
            return;
        tokens.add(norm);
    };

    if (appId) {
        addToken(appId);
        const stem = appId.endsWith('.desktop') ? appId.slice(0, -8) : appId;
        addToken(stem);
        const segs = stem.split('.').filter(Boolean);
        if (segs.length >= 2) {
            const last = segs[segs.length - 1];
            if (last.length >= 3)
                addToken(last);
            const prev = segs[segs.length - 2];
            if (prev && last && prev.length >= 3)
                addToken(`${prev}-${last}`);
        }
    }

    addToken(app?.get_name?.());
    try {
        addToken(appInfo?.get_name?.());
        addToken(appInfo?.get_display_name?.());
        const wmClass = appInfo?.get_string?.('StartupWMClass');
        addToken(wmClass);

        const exe = appInfo?.get_executable?.();
        for (const tok of extractExecTokens(exe || ''))
            addToken(tok);

        const cmdline = appInfo?.get_commandline?.();
        for (const tok of extractExecTokens(cmdline || ''))
            addToken(tok);

        const rawTypes = appInfo?.get_supported_types?.();
        if (Array.isArray(rawTypes)) {
            for (const mt of rawTypes) {
                if (!mt || typeof mt !== 'string')
                    continue;
                const lower = mt.trim().toLowerCase();
                if (!lower || lower === 'application/octet-stream' || lower.startsWith('x-scheme-handler/'))
                    continue;
                supportedMimes.add(lower);
            }
        }
    } catch (_e) {
        // Non-desktop AppInfo fallback
    }

    return { appId, tokens, supportedMimes };
}

function matchRecentBookmarksForApp(bookmarks, app, excludeUris = new Set(), maxCount = MAX_RECENT_ITEMS) {
    if (!Array.isArray(bookmarks) || bookmarks.length === 0 || !app)
        return [];

    const { appId, tokens, supportedMimes } = collectAppMatchProfile(app);
    const directMatches = [];
    const mimeMatches = [];
    const defaultHandlerCache = new Map();

    const isDefaultMimeHandler = (mimeType) => {
        if (!appId || !mimeType)
            return false;
        if (defaultHandlerCache.has(mimeType))
            return defaultHandlerCache.get(mimeType);
        let matches = false;
        try {
            const defInfo = Gio.AppInfo.get_default_for_type?.(mimeType, false);
            const defId = defInfo?.get_id?.()?.toLowerCase() || '';
            matches = Boolean(defId && defId === appId);
        } catch (_e) {
            matches = false;
        }
        defaultHandlerCache.set(mimeType, matches);
        return matches;
    };

    for (const bm of bookmarks) {
        if (!bm?.href || excludeUris.has(bm.href))
            continue;

        let matchedDirect = false;
        if (Array.isArray(bm.applications) && tokens.size > 0) {
            for (const bmApp of bm.applications) {
                const nameLower = bmApp?.nameLower || '';
                const nameStem = nameLower.endsWith('.desktop') ? nameLower.slice(0, -8) : nameLower;
                if ((nameLower && tokens.has(nameLower)) || (nameStem && tokens.has(nameStem))) {
                    matchedDirect = true;
                    break;
                }
                if (Array.isArray(bmApp?.execTokens)) {
                    for (const tok of bmApp.execTokens) {
                        if (tokens.has(tok)) {
                            matchedDirect = true;
                            break;
                        }
                    }
                }
                if (matchedDirect)
                    break;
            }
        }

        if (matchedDirect) {
            directMatches.push(bm);
            continue;
        }

        if (!bm.isPrivate && bm.mimeType && bm.mimeType !== 'application/octet-stream') {
            let matchedMime = supportedMimes.has(bm.mimeType);
            if (!matchedMime && supportedMimes.size > 0 && typeof Gio.content_type_is_a === 'function') {
                for (const st of supportedMimes) {
                    try {
                        if (Gio.content_type_is_a(bm.mimeType, st)) {
                            matchedMime = true;
                            break;
                        }
                    } catch (_e) {
                        // Ignore malformed MIME
                    }
                }
            }
            if (!matchedMime && isDefaultMimeHandler(bm.mimeType))
                matchedMime = true;

            if (matchedMime)
                mimeMatches.push(bm);
        }
    }

    const candidates = [...directMatches, ...mimeMatches];
    const results = [];
    const seen = new Set();
    for (const bm of candidates) {
        if (seen.has(bm.href))
            continue;
        if (!uriExistsLocally(bm.href))
            continue;
        seen.add(bm.href);
        results.push({
            uri: bm.href,
            label: deriveLabelFromUri(bm.href, bm.title),
            icon: resolveIconNameForBookmark(bm.href, bm.mimeType),
        });
        if (results.length >= maxCount)
            break;
    }
    return results;
}

export function makeDocumentGIcon(iconName) {
    const safeName = typeof iconName === 'string' && iconName.trim() ? iconName.trim() : 'text-x-generic';
    try {
        if (typeof Gio.ThemedIcon.new_with_default_fallbacks === 'function')
            return Gio.ThemedIcon.new_with_default_fallbacks(safeName);
        return new Gio.ThemedIcon({ names: [safeName, 'text-x-generic'] });
    } catch (_e) {
        return null;
    }
}

export function openJumpListUri(uri, app = null) {
    if (!uri || typeof uri !== 'string')
        return false;
    try {
        Gio.AppInfo.launch_default_for_uri(uri, null);
        return true;
    } catch (_e) {
        try {
            const appInfo = app?.get_app_info?.();
            if (appInfo && typeof appInfo.launch_uris === 'function') {
                appInfo.launch_uris([uri], global.create_app_launch_context?.(0, -1) || null);
                return true;
            }
        } catch (e2) {
            logError(e2, `[Aero7-Glass] Could not open Jump List URI: ${uri}`);
        }
    }
    return false;
}

export function launchDesktopAction(app, appInfo, actionId) {
    if (!actionId || typeof actionId !== 'string')
        return false;
    try {
        if (app && typeof app.launch_action === 'function') {
            app.launch_action(actionId, global.get_current_time(), -1);
            return true;
        }
        if (appInfo && typeof appInfo.launch_action === 'function') {
            appInfo.launch_action(actionId, global.create_app_launch_context?.(0, -1) || null);
            return true;
        }
    } catch (e) {
        logError(e, `[Aero7-Glass] Could not launch Jump List action: ${actionId}`);
    }
    return false;
}

function isSettingKeyPresent(settings, key) {
    if (!settings)
        return false;
    try {
        const schema = settings.settings_schema;
        if (schema && typeof schema.has_key === 'function')
            return schema.has_key(key);
        return true;
    } catch (_e) {
        return false;
    }
}

function getSafeWorkArea(monitor, settings) {
    const mon = monitor || Main.layoutManager?.primaryMonitor || null;
    const wa = getMonitorWorkArea(mon, settings);
    try {
        if (mon && isSettingKeyPresent(settings, 'taskbar-position') &&
            settings.get_string('taskbar-position') === 'top') {
            const barH = getMonitorMetrics(mon, settings).taskbarHeight;
            const topY = Math.max(wa.y, mon.y + barH);
            const bottomY = mon.y + mon.height;
            return {
                x: wa.x,
                y: topY,
                width: wa.width,
                height: Math.max(200, bottomY - topY),
                taskbarHeight: barH,
                hasTaskbar: true,
            };
        }
    } catch (_e) {
        // Keep standard work area
    }
    return wa;
}

function getArrangeableWorkspaceWindows() {
    try {
        const ws = global.workspace_manager?.get_active_workspace?.();
        if (!ws || typeof ws.list_windows !== 'function')
            return [];
        const raw = ws.list_windows() || [];
        const filtered = raw.filter((w) => {
            if (!w || w.minimized)
                return false;
            if (w.skip_taskbar || w.is_skip_taskbar?.())
                return false;
            if (w.is_override_redirect?.() || w.is_below?.() || w.is_fullscreen?.())
                return false;
            if (w.get_window_type?.() !== Meta.WindowType.NORMAL)
                return false;
            if (typeof w.allows_move === 'function' && !w.allows_move())
                return false;
            const wmClass = w.get_wm_class?.() || '';
            if (wmClass && OVERLAY_EXCLUDE_RE.test(wmClass))
                return false;
            return true;
        });
        if (filtered.length <= 1)
            return filtered;
        try {
            if (typeof global.display?.sort_windows_by_stacking === 'function')
                return global.display.sort_windows_by_stacking(filtered);
        } catch (_e) {
            // Fall back to workspace order
        }
        return filtered;
    } catch (_e) {
        return [];
    }
}

function unmaximizeWindowSafe(win) {
    if (!win)
        return;
    try {
        const isMax = (typeof win.is_maximized === 'function' && win.is_maximized()) ||
            (typeof win.get_maximized === 'function' && win.get_maximized() !== 0) ||
            Boolean(win.maximized_horizontally || win.maximized_vertically);
        if (!isMax)
            return;
        // GNOME 49 uses set_unmaximize_flags / 0-arg unmaximize(); GNOME 47-48 accept Meta.MaximizeFlags.BOTH
        if (typeof win.set_unmaximize_flags === 'function') {
            win.set_unmaximize_flags(Meta.MaximizeFlags.BOTH);
            const stillMax = (typeof win.is_maximized === 'function' && win.is_maximized()) ||
                (typeof win.get_maximized === 'function' && win.get_maximized() !== 0);
            if (stillMax)
                win.unmaximize();
        } else {
            win.unmaximize(Meta.MaximizeFlags.BOTH);
        }
    } catch (_e) {
        try {
            win.unmaximize();
        } catch (_e2) {
            // Ignore non-unmaximizable windows
        }
    }
}

/**
 * Arrange visible normal windows on the active workspace in authentic Win7 layouts:
 *   - 'cascade': staggered diagonal cascade (dx=36, dy=36, ~68% work-area size)
 *   - 'stacked': equal-height horizontal rows spanning the work area
 *   - 'side-by-side': equal-width vertical columns spanning the work area
 *
 * @param {'cascade'|'stacked'|'side-by-side'} mode
 * @param {{ monitor?: object|null, settings?: object|null }} [options]
 * @returns {number} count of arranged windows
 */
export function arrangeWorkspaceWindows(mode, options = {}) {
    if (mode !== 'cascade' && mode !== 'stacked' && mode !== 'side-by-side')
        return 0;

    const wins = getArrangeableWorkspaceWindows();
    const count = wins.length;
    if (count === 0)
        return 0;

    const monitor = options?.monitor || Main.layoutManager?.primaryMonitor || null;
    const wa = getSafeWorkArea(monitor, options?.settings || null);
    if (!wa || wa.width <= 0 || wa.height <= 0)
        return 0;

    if (mode === 'cascade') {
        const winW = Math.min(wa.width, Math.max(320, Math.round(wa.width * CASCADE_SIZE_RATIO)));
        const winH = Math.min(wa.height, Math.max(240, Math.round(wa.height * CASCADE_SIZE_RATIO)));
        const maxStepsX = Math.max(1, Math.floor((wa.width - winW) / CASCADE_DX) + 1);
        const maxStepsY = Math.max(1, Math.floor((wa.height - winH) / CASCADE_DY) + 1);
        const maxSteps = Math.max(1, Math.min(maxStepsX, maxStepsY));

        for (let i = 0; i < count; i++) {
            const win = wins[i];
            const step = i % maxSteps;
            const colShift = Math.floor(i / maxSteps) * Math.round(CASCADE_DX * 1.5);
            const x = Math.min(wa.x + wa.width - winW, wa.x + step * CASCADE_DX + colShift);
            const y = Math.min(wa.y + wa.height - winH, wa.y + step * CASCADE_DY);

            unmaximizeWindowSafe(win);
            try {
                win.move_resize_frame(true, Math.round(x), Math.round(y), Math.round(winW), Math.round(winH));
                win.raise?.();
            } catch (_e) {
                // Keep arranging remaining windows
            }
        }
    } else if (mode === 'stacked') {
        const rowH = Math.max(1, Math.floor(wa.height / count));
        for (let i = 0; i < count; i++) {
            const win = wins[i];
            const y = wa.y + i * rowH;
            const h = i === count - 1 ? Math.max(1, wa.y + wa.height - y) : rowH;

            unmaximizeWindowSafe(win);
            try {
                win.move_resize_frame(true, Math.round(wa.x), Math.round(y), Math.round(wa.width), Math.round(h));
                win.raise?.();
            } catch (_e) {
                // Keep arranging remaining windows
            }
        }
    } else if (mode === 'side-by-side') {
        const colW = Math.max(1, Math.floor(wa.width / count));
        for (let i = 0; i < count; i++) {
            const win = wins[i];
            const x = wa.x + i * colW;
            const w = i === count - 1 ? Math.max(1, wa.x + wa.width - x) : colW;

            unmaximizeWindowSafe(win);
            try {
                win.move_resize_frame(true, Math.round(x), Math.round(wa.y), Math.round(w), Math.round(wa.height));
                win.raise?.();
            } catch (_e) {
                // Keep arranging remaining windows
            }
        }
    }

    const frontWin = wins[count - 1];
    try {
        if (frontWin)
            Main.activateWindow(frontWin);
    } catch (_e) {
        try { frontWin?.activate?.(global.get_current_time()); } catch (_e2) { /* ignore */ }
    }
    return count;
}

function launchTaskbarProperties() {
    if (launchAeroApp(
        'aero7-control-panel',
        null,
        ['gnome-extensions', 'prefs', 'aero7-glass@aero7-theme'],
        ['--dialog=taskbar-props']
    ))
        return true;

    try {
        Gio.Subprocess.new(['gnome-extensions', 'prefs', 'aero7-glass@aero7-theme'], Gio.SubprocessFlags.NONE);
        return true;
    } catch (_e) {
        return false;
    }
}

// Shared module-level XBEL cache + standalone Win32 Window System Menu state
let _sharedSettings = null;
let _sharedXbelCache = { loadedAtUs: 0, entries: [] };
let _activeSysMenu = null;

export function setJumpListSharedSettings(settings) {
    if (settings)
        _sharedSettings = settings;
}

export function getRecentlyUsedBookmarksCached(cacheObj = null) {
    const cache = cacheObj || _sharedXbelCache;
    const nowUs = GLib.get_monotonic_time();
    if (cache && cache.loadedAtUs > 0 && (nowUs - cache.loadedAtUs) < XBEL_CACHE_TTL_US)
        return cache.entries;

    let entries = [];
    try {
        const xbelPath = getRecentlyUsedPath();
        if (GLib.file_test(xbelPath, GLib.FileTest.IS_REGULAR)) {
            const [ok, bytes] = GLib.file_get_contents(xbelPath);
            if (ok && bytes) {
                const xmlText = new TextDecoder('utf-8').decode(bytes);
                entries = parseRecentlyUsedXbel(xmlText, MAX_XBEL_CACHED);
            }
        }
    } catch (_e) {
        entries = [];
    }

    cache.loadedAtUs = nowUs;
    cache.entries = entries;
    return entries;
}

export function pinAppJumpListItem(appId, item) {
    if (!appId || !item?.uri)
        return;
    const pinsMap = loadJumpListPinsMap();
    const existing = Array.isArray(pinsMap[appId]) ? pinsMap[appId] : [];
    const next = [
        {
            uri: item.uri,
            label: item.label || deriveLabelFromUri(item.uri),
            icon: item.icon || inferIconFromExtension(item.uri),
        },
        ...existing.filter(e => e.uri !== item.uri),
    ].slice(0, MAX_PINNED_ITEMS);
    pinsMap[appId] = next;
    saveJumpListPinsMap(pinsMap);
}

export function unpinAppJumpListItem(appId, uri) {
    if (!appId || !uri)
        return;
    const pinsMap = loadJumpListPinsMap();
    const existing = Array.isArray(pinsMap[appId]) ? pinsMap[appId] : [];
    const next = existing.filter(e => e.uri !== uri);
    if (next.length > 0)
        pinsMap[appId] = next;
    else
        delete pinsMap[appId];
    saveJumpListPinsMap(pinsMap);
}

/**
 * Shared Jump List data collector for both Taskbar right-click Jump Lists and
 * Start Menu inline right-pane Jump Lists (Pinned / Recent / Desktop Action Tasks).
 */
export function getAppJumpListData(app, cacheObj = null) {
    if (!app)
        return { appId: '', pinned: [], recent: [], tasks: [], hasAny: false };

    const appId = app.get_id?.() || '';
    const appInfo = app.get_app_info?.() || null;

    const pinsMap = appId ? loadJumpListPinsMap() : {};
    const pinned = appId && Array.isArray(pinsMap[appId])
        ? pinsMap[appId].slice(0, MAX_VISIBLE_PINNED_ITEMS)
        : [];
    const pinnedUriSet = new Set(pinned.map(p => p.uri));

    const recentBookmarks = getRecentlyUsedBookmarksCached(cacheObj);
    const recent = matchRecentBookmarksForApp(
        recentBookmarks,
        app,
        pinnedUriSet,
        MAX_RECENT_ITEMS
    );

    const tasks = [];
    try {
        const actionIds = typeof appInfo?.list_actions === 'function' ? (appInfo.list_actions() || []) : [];
        for (const actionId of actionIds) {
            if (!actionId || typeof actionId !== 'string')
                continue;
            let actionLabel = '';
            try {
                actionLabel = appInfo.get_action_name?.(actionId) || '';
            } catch (_e) {
                actionLabel = '';
            }
            if (!actionLabel)
                actionLabel = actionId.replace(/[-_]+/g, ' ');
            tasks.push({ id: actionId, label: actionLabel });
            if (tasks.length >= MAX_TASK_ITEMS)
                break;
        }
    } catch (_e) {
        // Ignore broken .desktop action tables
    }

    return {
        appId,
        pinned,
        recent,
        tasks,
        hasAny: pinned.length > 0 || recent.length > 0 || tasks.length > 0,
    };
}

export function isWindowSystemMenuOpen() {
    return Boolean(_activeSysMenu && _activeSysMenu.root && !_activeSysMenu.root.is_finalized?.());
}

export function closeWindowSystemMenu() {
    if (!_activeSysMenu)
        return;
    const state = _activeSysMenu;
    _activeSysMenu = null;
    try {
        state.disconnectEscape?.();
    } catch (_e) { /* ignore */ }
    try {
        state.disconnectMonitors?.();
    } catch (_e) { /* ignore */ }
    try {
        if (state.root && !state.root.is_finalized?.())
            state.root.destroy();
    } catch (_e) { /* ignore */ }
    try {
        if (state.overlay && !state.overlay.is_finalized?.())
            state.overlay.destroy();
    } catch (_e) { /* ignore */ }
    try {
        state.onClose?.();
    } catch (_e) { /* ignore */ }
}

function _maximizeWindowSafe(win) {
    if (!win)
        return;
    try {
        if (win.minimized && typeof win.unminimize === 'function')
            win.unminimize();
    } catch (_e) { /* ignore */ }
    try {
        if (typeof win.set_maximize_flags === 'function')
            win.set_maximize_flags(Meta.MaximizeFlags.BOTH);
        else if (typeof win.maximize === 'function')
            win.maximize(Meta.MaximizeFlags.BOTH);
    } catch (_e) {
        try { win.maximize?.(Meta.MaximizeFlags.BOTH); } catch (_e2) { /* ignore */ }
    }
}

function _beginWindowKeyboardGrab(win, grabOp) {
    if (!win)
        return;
    try {
        if (win.minimized && typeof win.unminimize === 'function')
            win.unminimize();
        Main.activateWindow(win);
    } catch (_e) { /* ignore */ }
    const ts = global.get_current_time?.() ?? 0;
    try {
        if (typeof win.begin_grab_op === 'function') {
            win.begin_grab_op(grabOp, true, ts);
            return;
        }
    } catch (_e) { /* try display API */ }
    try {
        if (typeof global.display?.begin_grab_op === 'function')
            global.display.begin_grab_op(win, grabOp, false, ts);
    } catch (_e) {
        // Compositor rejected grab op
    }
}

/**
 * Shared classic Win32 Window System Menu (`Restore / Move / Size / Minimize / Maximize / Close`)
 * used by Taskbar `Shift+Right-Click` and Aero Peek thumbnail right-click.
 */
export function openWindowSystemMenu(win, x, y, settings = null, options = {}) {
    closeWindowSystemMenu();
    if (!win || win.is_destroyed?.())
        return false;

    const effSettings = settings || _sharedSettings;
    const lang = effSettings ? getThemeLang(effSettings) : 'en';
    const tr = (key, vars = null) => t(lang, key, vars);

    const ptX = Number.isFinite(Number(x)) ? Math.round(Number(x)) : 0;
    const ptY = Number.isFinite(Number(y)) ? Math.round(Number(y)) : 0;
    const monitor = getMonitorAtPoint(ptX, ptY) || Main.layoutManager?.primaryMonitor || null;
    if (!monitor)
        return false;

    const isMinimized = Boolean(win.minimized);
    const isMaximized = Boolean(
        (win.maximized_horizontally && win.maximized_vertically) ||
        (typeof win.is_maximized === 'function' && win.is_maximized()) ||
        (typeof win.get_maximized === 'function' && win.get_maximized() === Meta.MaximizeFlags.BOTH)
    );
    const canRestore = isMinimized || isMaximized;
    const canMove = !isMinimized && !isMaximized && (typeof win.allows_move === 'function' ? Boolean(win.allows_move()) : true);
    const canSize = !isMinimized && !isMaximized && (typeof win.allows_resize === 'function' ? Boolean(win.allows_resize()) : true);
    const canMinimize = !isMinimized && (typeof win.can_minimize === 'function' ? Boolean(win.can_minimize()) : true);
    const canMaximize = !isMaximized && (typeof win.can_maximize === 'function' ? Boolean(win.can_maximize()) : true);
    const canClose = typeof win.can_close === 'function' ? Boolean(win.can_close()) : true;

    const overlay = effSettings
        ? createFlyoutOverlay(monitor, effSettings, () => closeWindowSystemMenu())
        : new St.Widget({
            x: monitor.x,
            y: monitor.y,
            width: monitor.width,
            height: monitor.height,
            reactive: true,
        });
    if (!effSettings) {
        overlay.connect('button-press-event', () => {
            closeWindowSystemMenu();
            return Clutter.EVENT_STOP;
        });
    }
    Main.uiGroup.add_child(overlay);
    const disconnectEscape = connectStageEscapeDismiss(() => closeWindowSystemMenu());
    const disconnectMonitors = connectMonitorsChangedAutoClose(() => closeWindowSystemMenu());

    const root = new St.Widget({
        style_class: 'aero7-quick-popup-root aero7-sysmenu-root',
        layout_manager: new Clutter.BinLayout(),
        reactive: true,
    });
    const glass = effSettings
        ? createFlyoutGlassBackdrop(effSettings, {
            opacityBoost: 0.10,
            maxOpacity: 0.82,
            brightness: 1.0,
            glossSplit: 0.30,
            rimStrength: 0.80,
            radius: 6.0,
        })
        : null;
    if (glass?.actor)
        root.add_child(glass.actor);

    const body = new St.BoxLayout({
        style_class: 'aero7-jumplist-card aero7-sysmenu-card',
        orientation: Clutter.Orientation.VERTICAL,
        width: 204,
    });

    const addItem = (labelText, iconName, enabled, onClick, isBold = false, shortcutText = '') => {
        const rowBox = new St.BoxLayout({
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
            y_align: Clutter.ActorAlign.CENTER,
            style: 'spacing: 8px;',
        });
        rowBox.add_child(new St.Icon({
            icon_name: iconName,
            icon_size: 14,
            y_align: Clutter.ActorAlign.CENTER,
            style: enabled ? 'color: #203245;' : 'color: rgba(64, 78, 94, 0.45);',
        }));
        const lbl = new St.Label({
            text: labelText,
            x_expand: true,
            x_align: Clutter.ActorAlign.START,
            y_align: Clutter.ActorAlign.CENTER,
            style: isBold ? 'font-weight: 700;' : '',
        });
        rowBox.add_child(lbl);
        if (shortcutText) {
            rowBox.add_child(new St.Label({
                text: shortcutText,
                x_align: Clutter.ActorAlign.END,
                y_align: Clutter.ActorAlign.CENTER,
                style: 'color: rgba(45, 62, 82, 0.72);',
            }));
        }

        const btn = new St.Button({
            style_class: enabled ? 'aero7-jumplist-item aero7-sysmenu-item' : 'aero7-jumplist-item aero7-sysmenu-item aero7-sysmenu-disabled',
            x_expand: true,
            reactive: enabled,
            can_focus: enabled,
            child: rowBox,
        });
        if (!enabled)
            btn.opacity = 135;
        else {
            btn.connect('clicked', () => {
                closeWindowSystemMenu();
                try {
                    onClick();
                } catch (_err) {
                    // Window may have been closed concurrently
                }
            });
        }
        body.add_child(btn);
    };

    addItem(tr('sysmenu.restore'), 'window-restore-symbolic', canRestore, () => {
        if (win.minimized && typeof win.unminimize === 'function')
            win.unminimize();
        if (isMaximized)
            unmaximizeWindowSafe(win);
        Main.activateWindow(win);
    });
    addItem(tr('sysmenu.move'), 'transform-move-symbolic', canMove, () => {
        _beginWindowKeyboardGrab(win, Meta.GrabOp.KEYBOARD_MOVING);
    });
    addItem(tr('sysmenu.size'), 'view-fullscreen-symbolic', canSize, () => {
        _beginWindowKeyboardGrab(win, Meta.GrabOp.KEYBOARD_RESIZING_UNKNOWN);
    });
    addItem(tr('sysmenu.minimize'), 'window-minimize-symbolic', canMinimize, () => {
        win.minimize?.();
    });
    addItem(tr('sysmenu.maximize'), 'window-maximize-symbolic', canMaximize, () => {
        _maximizeWindowSafe(win);
        Main.activateWindow(win);
    });

    body.add_child(new St.Widget({ style_class: 'aero7-start-left-sep', x_expand: true }));

    addItem(tr('sysmenu.close'), 'window-close-symbolic', canClose, () => {
        win.delete?.(global.get_current_time?.() ?? 0);
    }, true, 'Alt+F4');

    root.add_child(body);
    Main.uiGroup.add_child(root);

    const [, natW] = root.get_preferred_width(-1);
    const [, natH] = root.get_preferred_height(-1);
    const w = Math.max(1, Math.round(natW));
    const h = Math.max(1, Math.round(natH));
    const clamped = clampRectToMonitor(ptX, ptY - h, w, h, monitor, { top: 4, right: 4, bottom: 4, left: 4 }, 4);
    if (glass?.actor)
        glass.actor.set_size(clamped.width, clamped.height);
    root.set_position(clamped.x, clamped.y);

    _activeSysMenu = {
        root,
        overlay,
        disconnectEscape,
        disconnectMonitors,
        onClose: typeof options?.onClose === 'function' ? options.onClose : null,
    };
    return true;
}

/**
 * Pin or unpin an app on the taskbar silently via GNOME's `favorite-apps` GSettings key,
 * matching Windows 7 behavior without triggering GNOME Shell's top-of-screen
 * "pinned to / unpinned from the dash" notification banner.
 */
export function setAppPinnedSilently(appId, pinned) {
    if (!appId || typeof appId !== 'string')
        return false;

    const favs = AppFavorites.getAppFavorites();
    const favKey = favs?.FAVORITE_APPS_KEY || 'favorite-apps';
    const settings = global.settings;

    if (settings && typeof settings.get_strv === 'function' && typeof settings.set_strv === 'function') {
        if (typeof settings.is_writable === 'function' && !settings.is_writable(favKey))
            return false;

        const currentIds = settings.get_strv(favKey) || [];
        if (pinned) {
            if (favs?.isFavorite?.(appId) || currentIds.includes(appId))
                return false;
            const app = Shell.AppSystem.get_default().lookup_app(appId);
            if (!app)
                return false;
            const pcm = favs?._parentalControlsManager;
            if (pcm && typeof pcm.shouldShowApp === 'function' && !pcm.shouldShowApp(app.app_info))
                return false;
            settings.set_strv(favKey, [...currentIds, appId]);
            return true;
        }

        const nextIds = currentIds.filter(id => id !== appId);
        if (nextIds.length === currentIds.length)
            return false;
        settings.set_strv(favKey, nextIds);
        return true;
    }

    // Fallback if global.settings is unavailable: prefer non-notifying internal helpers
    if (pinned) {
        if (typeof favs?._addFavorite === 'function')
            return Boolean(favs._addFavorite(appId, -1));
        favs?.addFavorite?.(appId);
        return true;
    }
    if (typeof favs?._removeFavorite === 'function')
        return Boolean(favs._removeFavorite(appId));
    favs?.removeFavorite?.(appId);
    return true;
}

export class AeroTaskbarMenuHost {
    constructor(settings, callbacks = {}) {
        this._settings = settings;
        setJumpListSharedSettings(settings);
        this._onBeforeOpen = typeof callbacks.onBeforeOpen === 'function' ? callbacks.onBeforeOpen : null;
        this._getCombineMode = typeof callbacks.getCombineMode === 'function'
            ? callbacks.getCombineMode
            : () => 'always';
        this._onLaunchTaskManager = typeof callbacks.onLaunchTaskManager === 'function'
            ? callbacks.onLaunchTaskManager
            : () => {};
        this._onToggleShowDesktop = typeof callbacks.onToggleShowDesktop === 'function'
            ? callbacks.onToggleShowDesktop
            : () => {};

        this._destroyed = false;
        this._kind = null;
        this._lastLang = getThemeLang(settings);
        this._overlay = null;
        this._root = null;
        this._glassBackdrop = null;
        this._disconnectEscape = null;
        this._xbelCache = { loadedAtUs: 0, entries: [] };

        this._disconnectMonitorsChanged = connectMonitorsChangedAutoClose(() => {
            if (this._root)
                this.close();
        });
    }

    get isOpen() {
        return Boolean(this._root) || isWindowSystemMenuOpen();
    }

    openWindowSystemMenu(win, x, y) {
        if (this._destroyed || !win)
            return false;
        this._onBeforeOpen?.();
        this.close();
        return openWindowSystemMenu(win, x, y, this._settings);
    }

    _t(key, vars = null) {
        return t(getThemeLang(this._settings), key, vars);
    }

    _isTopTaskbar() {
        try {
            if (isSettingKeyPresent(this._settings, 'taskbar-position'))
                return this._settings.get_string('taskbar-position') === 'top';
        } catch (_e) {
            // Default bottom
        }
        return false;
    }

    _getRecentlyUsedBookmarks() {
        const nowUs = GLib.get_monotonic_time();
        if (this._xbelCache &&
            this._xbelCache.loadedAtUs > 0 &&
            (nowUs - this._xbelCache.loadedAtUs) < XBEL_CACHE_TTL_US) {
            return this._xbelCache.entries;
        }

        let entries = [];
        try {
            const xbelPath = getRecentlyUsedPath();
            if (GLib.file_test(xbelPath, GLib.FileTest.IS_REGULAR)) {
                const [ok, bytes] = GLib.file_get_contents(xbelPath);
                if (ok && bytes) {
                    const xmlText = new TextDecoder('utf-8').decode(bytes);
                    entries = parseRecentlyUsedXbel(xmlText, MAX_XBEL_CACHED);
                }
            }
        } catch (_e) {
            entries = [];
        }

        this._xbelCache = { loadedAtUs: nowUs, entries };
        return entries;
    }

    _pinJumpListItem(appId, item) {
        if (!appId || !item?.uri)
            return;
        const pinsMap = loadJumpListPinsMap();
        const existing = Array.isArray(pinsMap[appId]) ? pinsMap[appId] : [];
        const next = [
            {
                uri: item.uri,
                label: item.label || deriveLabelFromUri(item.uri),
                icon: item.icon || inferIconFromExtension(item.uri),
            },
            ...existing.filter(e => e.uri !== item.uri),
        ].slice(0, MAX_PINNED_ITEMS);
        pinsMap[appId] = next;
        saveJumpListPinsMap(pinsMap);
    }

    _unpinJumpListItem(appId, uri) {
        if (!appId || !uri)
            return;
        const pinsMap = loadJumpListPinsMap();
        const existing = Array.isArray(pinsMap[appId]) ? pinsMap[appId] : [];
        const next = existing.filter(e => e.uri !== uri);
        if (next.length > 0)
            pinsMap[appId] = next;
        else
            delete pinsMap[appId];
        saveJumpListPinsMap(pinsMap);
    }

    _createMenuShell(kind, monitor, bodyWidth) {
        this._kind = kind;
        this._lastLang = getThemeLang(this._settings);

        this._overlay = createFlyoutOverlay(monitor, this._settings, () => this.close());
        if (this._isTopTaskbar()) {
            const barH = getMonitorMetrics(monitor, this._settings).taskbarHeight;
            this._overlay.set_position(monitor.x, monitor.y + barH);
        }
        Main.uiGroup.add_child(this._overlay);
        this._disconnectEscape = connectStageEscapeDismiss(() => this.close());

        const root = new St.Widget({
            style_class: 'aero7-quick-popup-root',
            layout_manager: new Clutter.BinLayout(),
            reactive: true,
        });
        const glass = createFlyoutGlassBackdrop(this._settings, {
            opacityBoost: 0.10,
            maxOpacity: 0.80,
            brightness: 1.0,
            glossSplit: 0.30,
            rimStrength: 0.80,
            radius: 7.0,
        });
        this._glassBackdrop = glass;
        root.add_child(glass.actor);

        const body = new St.BoxLayout({
            style_class: 'aero7-jumplist-card',
            orientation: Clutter.Orientation.VERTICAL,
            width: bodyWidth,
        });

        return { root, glass, body };
    }

    _mountAndPosition(root, glass, monitor, rawX) {
        const barH = getMonitorMetrics(monitor, this._settings).taskbarHeight;
        const isTop = this._isTopTaskbar();
        this._root = root;
        Main.uiGroup.add_child(root);

        const [, natW] = root.get_preferred_width(-1);
        const [, natH] = root.get_preferred_height(-1);
        const w = Math.max(1, Math.round(natW));
        const h = Math.max(1, Math.round(natH));
        const rawY = isTop
            ? monitor.y + barH + 6
            : monitor.y + monitor.height - barH - h - 6;
        const insets = isTop
            ? { top: barH + 6, right: 0, bottom: 0, left: 0 }
            : { top: 0, right: 0, bottom: barH + 6, left: 0 };
        const clamped = clampRectToMonitor(
            rawX,
            rawY,
            w,
            h,
            monitor,
            insets,
            6
        );
        if (glass?.actor)
            glass.actor.set_size(clamped.width, clamped.height);
        root.set_position(clamped.x, clamped.y);
    }

    /**
     * Right-click Win7 Taskbar App Jump List:
     *   1. Pinned documents (persisted in ~/.config/aero7-glass/jumplist-pins.json)
     *   2. Recent documents (parsed & cached from ~/.local/share/recently-used.xbel)
     *   3. Tasks (.desktop Actions via app_info.list_actions())
     *   4. Open windows + Launch + Pin/Unpin app to taskbar + Close/Close all
     */
    openJumpList(app, wins, anchor, targetMonitor = null) {
        if (this._destroyed || !app)
            return;
        this._onBeforeOpen?.();
        this.close();

        const monitor = resolveFlyoutMonitor(anchor, targetMonitor);
        if (!monitor)
            return;

        const { root, glass, body } = this._createMenuShell('jumplist', monitor, 276);
        const appId = app.get_id?.() || '';
        const appInfo = app.get_app_info?.() || null;
        const liveWins = Array.isArray(wins) ? wins.filter(w => w && !w.is_destroyed?.()) : [];

        const makeEllipsizedLabel = (text) => {
            const lbl = new St.Label({
                text,
                x_align: Clutter.ActorAlign.START,
                y_align: Clutter.ActorAlign.CENTER,
                x_expand: true,
            });
            try {
                lbl.clutter_text.ellipsize = Pango.EllipsizeMode.END;
            } catch (_e) {
                // Ignore in mock contexts
            }
            return lbl;
        };

        const addRow = (text, onClick, iconActor = null) => {
            let child;
            if (iconActor) {
                const rowBox = new St.BoxLayout({
                    orientation: Clutter.Orientation.HORIZONTAL,
                    x_expand: true,
                    y_align: Clutter.ActorAlign.CENTER,
                    style: 'spacing: 7px;',
                });
                rowBox.add_child(iconActor);
                rowBox.add_child(makeEllipsizedLabel(text));
                child = rowBox;
            } else {
                child = makeEllipsizedLabel(text);
            }
            const b = new St.Button({
                style_class: 'aero7-jumplist-item',
                x_expand: true,
                child,
            });
            b.connect('clicked', () => {
                this.close();
                onClick();
            });
            body.add_child(b);
        };

        const addDocumentRow = (item, isPinned) => {
            const row = new St.BoxLayout({
                orientation: Clutter.Orientation.HORIZONTAL,
                x_expand: true,
                y_align: Clutter.ActorAlign.CENTER,
                style: 'spacing: 2px;',
            });

            const gicon = makeDocumentGIcon(item.icon);
            const docIcon = new St.Icon(gicon
                ? { gicon, icon_size: 16, y_align: Clutter.ActorAlign.CENTER }
                : { icon_name: 'text-x-generic', icon_size: 16, y_align: Clutter.ActorAlign.CENTER }
            );
            const mainBox = new St.BoxLayout({
                orientation: Clutter.Orientation.HORIZONTAL,
                x_expand: true,
                y_align: Clutter.ActorAlign.CENTER,
                style: 'spacing: 7px;',
            });
            mainBox.add_child(docIcon);
            mainBox.add_child(makeEllipsizedLabel(item.label || deriveLabelFromUri(item.uri)));

            const openBtn = new St.Button({
                style_class: 'aero7-jumplist-item',
                x_expand: true,
                child: mainBox,
            });
            openBtn.connect('clicked', () => {
                this.close();
                openJumpListUri(item.uri, app);
            });
            row.add_child(openBtn);

            if (appId) {
                const pinTip = isPinned
                    ? this._t('jumplist.unpinItem')
                    : this._t('jumplist.pinItem');
                const pinBtn = new St.Button({
                    style_class: 'aero7-jumplist-item',
                    y_align: Clutter.ActorAlign.CENTER,
                    accessible_name: pinTip,
                    style: isPinned
                        ? 'padding: 4px 6px; border-color: rgba(74, 144, 217, 0.35); background-color: rgba(214, 236, 255, 0.45);'
                        : 'padding: 4px 6px;',
                    child: new St.Icon({
                        icon_name: 'view-pin-symbolic',
                        icon_size: 12,
                        style: isPinned ? 'color: #1b5da3;' : 'color: #5c7187;',
                    }),
                });
                pinBtn.connect('clicked', () => {
                    if (isPinned)
                        this._unpinJumpListItem(appId, item.uri);
                    else
                        this._pinJumpListItem(appId, item);
                    if (!this._destroyed)
                        this.openJumpList(app, liveWins, anchor, monitor);
                });
                row.add_child(pinBtn);
            }

            body.add_child(row);
        };

        const addSep = () => {
            body.add_child(new St.Widget({ style_class: 'aero7-start-left-sep', x_expand: true }));
        };

        const pinsMap = appId ? loadJumpListPinsMap() : {};
        const pinnedItems = appId && Array.isArray(pinsMap[appId])
            ? pinsMap[appId].slice(0, MAX_VISIBLE_PINNED_ITEMS)
            : [];
        const pinnedUriSet = new Set(pinnedItems.map(p => p.uri));

        const recentBookmarks = this._getRecentlyUsedBookmarks();
        const recentItems = matchRecentBookmarksForApp(
            recentBookmarks,
            app,
            pinnedUriSet,
            MAX_RECENT_ITEMS
        );

        const tasks = [];
        try {
            const actionIds = typeof appInfo?.list_actions === 'function' ? (appInfo.list_actions() || []) : [];
            for (const actionId of actionIds) {
                if (!actionId || typeof actionId !== 'string')
                    continue;
                let actionLabel = '';
                try {
                    actionLabel = appInfo.get_action_name?.(actionId) || '';
                } catch (_e) {
                    actionLabel = '';
                }
                tasks.push({ id: actionId, label: actionLabel.trim() || actionId });
                if (tasks.length >= MAX_TASK_ITEMS)
                    break;
            }
        } catch (_e) {
            // AppInfo without desktop actions
        }

        let hasUpperSection = false;

        // 1. Pinned
        if (pinnedItems.length > 0) {
            body.add_child(new St.Label({
                style_class: 'aero7-jumplist-header',
                text: this._t('jumplist.pinned'),
            }));
            for (const item of pinnedItems)
                addDocumentRow(item, true);
            hasUpperSection = true;
        }

        // 2. Recent (up to 6 non-pinned items)
        if (recentItems.length > 0) {
            if (hasUpperSection)
                addSep();
            body.add_child(new St.Label({
                style_class: 'aero7-jumplist-header',
                text: this._t('jumplist.recent'),
            }));
            for (const item of recentItems)
                addDocumentRow(item, false);
            hasUpperSection = true;
        }

        // 3. Tasks (.desktop actions)
        if (tasks.length > 0) {
            if (hasUpperSection)
                addSep();
            body.add_child(new St.Label({
                style_class: 'aero7-jumplist-header',
                text: this._t('jumplist.tasks'),
            }));
            const appGIcon = appInfo?.get_icon?.() || null;
            for (const task of tasks) {
                const taskIcon = new St.Icon(appGIcon
                    ? { gicon: appGIcon, icon_size: 15, y_align: Clutter.ActorAlign.CENTER }
                    : { icon_name: 'system-run-symbolic', icon_size: 14, y_align: Clutter.ActorAlign.CENTER }
                );
                addRow(task.label, () => launchDesktopAction(app, appInfo, task.id), taskIcon);
            }
            hasUpperSection = true;
        }

        // 4. Open windows + App launch / Pin to taskbar / Close all
        if (liveWins.length > 0) {
            if (hasUpperSection)
                addSep();
            body.add_child(new St.Label({
                style_class: 'aero7-jumplist-header',
                text: this._t('taskbar.openWindows'),
            }));
            for (const w of liveWins.slice(0, 5)) {
                const label = (w.get_title() || app.get_name()).slice(0, 34);
                addRow(label, () => Main.activateWindow(w));
            }
            addSep();
        } else if (hasUpperSection) {
            addSep();
        }

        addRow(this._t('taskbar.openApp', { app: app.get_name() }), () => app.open_new_window(-1));

        const favs = AppFavorites.getAppFavorites();
        if (favs.isFavorite(appId))
            addRow(this._t('taskbar.unpin'), () => setAppPinnedSilently(appId, false));
        else
            addRow(this._t('taskbar.pin'), () => setAppPinnedSilently(appId, true));

        if (liveWins.length > 0) {
            addRow(liveWins.length > 1 ? this._t('taskbar.closeAll') : this._t('taskbar.closeWindow'), () => {
                for (const w of liveWins)
                    w.delete(global.get_current_time());
            });
        }

        root.add_child(body);

        let anchorX = monitor.x + 8;
        if (anchor && anchor.get_stage?.()) {
            const [ax] = anchor.get_transformed_position();
            if (Number.isFinite(ax))
                anchorX = Math.round(ax);
        }
        this._mountAndPosition(root, glass, monitor, anchorX);
    }

    /**
     * Right-click Aero7 Glass Taskbar Context Menu:
     * Window Arrangement (Cascade / Stacked / Side by Side) / Show Desktop /
     * Start Task Manager / Combine Mode / Lock the Taskbar / Properties.
     */
    openTaskbarContextMenu(clickX, targetMonitor = null) {
        if (this._destroyed)
            return;
        if (this._root && this._kind === 'taskbar-menu') {
            this.close();
            return;
        }
        this._onBeforeOpen?.();
        this.close();

        const monitor = targetMonitor || getMonitorAtPoint(clickX, 0) || resolveFlyoutMonitor();
        if (!monitor)
            return;

        const { root, glass, body } = this._createMenuShell('taskbar-menu', monitor, 268);

        const addRow = (text, onClick, options = {}) => {
            const isActive = Boolean(typeof options === 'boolean' ? options : options?.isActive);
            const disabled = Boolean(typeof options === 'object' && options?.disabled);
            const b = new St.Button({
                style_class: isActive ? 'aero7-jumplist-item aero7-jumplist-item-active' : 'aero7-jumplist-item',
                x_expand: true,
                reactive: !disabled,
                can_focus: !disabled,
                child: new St.Label({ text, x_align: Clutter.ActorAlign.START }),
            });
            if (disabled) {
                b.opacity = 115;
            } else {
                b.connect('clicked', () => {
                    this.close();
                    onClick();
                });
            }
            body.add_child(b);
        };

        const addSep = () => {
            body.add_child(new St.Widget({ style_class: 'aero7-start-left-sep', x_expand: true }));
        };

        const hasWindows = getArrangeableWorkspaceWindows().length > 0;
        addRow(
            this._t('taskbar.cascadeWindows'),
            () => arrangeWorkspaceWindows('cascade', { monitor, settings: this._settings }),
            { disabled: !hasWindows }
        );
        addRow(
            this._t('taskbar.stackWindows'),
            () => arrangeWorkspaceWindows('stacked', { monitor, settings: this._settings }),
            { disabled: !hasWindows }
        );
        addRow(
            this._t('taskbar.sideBySideWindows'),
            () => arrangeWorkspaceWindows('side-by-side', { monitor, settings: this._settings }),
            { disabled: !hasWindows }
        );
        addRow(this._t('taskbar.showDesktop'), () => this._onToggleShowDesktop());

        addSep();
        addRow(this._t('taskbar.startTaskMgr'), () => this._onLaunchTaskManager());

        addSep();
        const curCombine = this._getCombineMode();
        body.add_child(new St.Label({
            style_class: 'aero7-jumplist-header',
            text: this._t('taskbar.combineHeader'),
        }));
        const combineChoices = [
            ['always', 'taskbar.combineAlways'],
            ['when-full', 'taskbar.combineWhenFull'],
            ['never', 'taskbar.combineNever'],
        ];
        for (const [val, labelKey] of combineChoices) {
            const active = curCombine === val;
            addRow(
                `${active ? '● ' : '   '}${this._t(labelKey)}`,
                () => {
                    if (this._settings.get_string('taskbar-combine-mode') !== val)
                        this._settings.set_string('taskbar-combine-mode', val);
                },
                { isActive: active }
            );
        }

        addSep();
        let isLocked = true;
        try {
            if (isSettingKeyPresent(this._settings, 'taskbar-locked'))
                isLocked = this._settings.get_boolean('taskbar-locked');
        } catch (_e) {
            isLocked = true;
        }
        addRow(
            `${isLocked ? '✓ ' : '   '}${this._t('taskbar.lockTaskbar')}`,
            () => {
                try {
                    if (isSettingKeyPresent(this._settings, 'taskbar-locked'))
                        this._settings.set_boolean('taskbar-locked', !isLocked);
                } catch (_e) {
                    // Ignore when running against older compiled schema
                }
            },
            { isActive: isLocked }
        );
        addRow(this._t('taskbar.aeroPrefs'), () => {
            try {
                Gio.Subprocess.new(['gnome-extensions', 'prefs', 'aero7-glass@aero7-theme'], Gio.SubprocessFlags.NONE);
            } catch (_e) { /* ignore */ }
        });
        addRow(this._t('taskbar.properties'), () => launchTaskbarProperties());

        root.add_child(body);
        this._mountAndPosition(root, glass, monitor, Math.round(clickX));
    }

    /**
     * Right-click glass context menu for system tray buttons (IME, Action Center, Battery, Network, Volume).
     */
    openTrayQuickMenu(kind, anchor, items, targetMonitor = null) {
        if (this._destroyed)
            return;
        if (this._root && this._kind === kind) {
            this.close();
            return;
        }
        this._onBeforeOpen?.();
        this.close();

        const monitor = resolveFlyoutMonitor(anchor, targetMonitor);
        if (!monitor)
            return;

        const { root, glass, body } = this._createMenuShell(kind, monitor, 242);

        for (const item of items) {
            if (item.sep) {
                body.add_child(new St.Widget({ style_class: 'aero7-start-left-sep', x_expand: true }));
                continue;
            }
            const btn = new St.Button({
                style_class: 'aero7-jumplist-item',
                x_expand: true,
                child: new St.Label({ text: item.label, x_align: Clutter.ActorAlign.START }),
            });
            btn.connect('clicked', () => {
                this.close();
                item.onClick();
            });
            body.add_child(btn);
        }

        root.add_child(body);
        const [, natW] = root.get_preferred_width(-1);
        let anchorX = monitor.x + monitor.width - natW - 8;
        if (anchor && anchor.get_stage?.()) {
            const [ax] = anchor.get_transformed_position();
            const [aw] = anchor.get_transformed_size();
            if (Number.isFinite(ax) && Number.isFinite(aw))
                anchorX = Math.round(ax + aw / 2 - natW / 2);
        }
        this._mountAndPosition(root, glass, monitor, anchorX);
    }

    /**
     * Authentic Windows 7 Show Desktop sliver right-click menu:
     * "Show desktop" + checkable "Peek at desktop" bound to GSettings `enable-aero-peek`.
     */
    openShowDesktopContextMenu(anchor, targetMonitor = null) {
        if (this._destroyed)
            return;
        if (this._root && this._kind === 'show-desktop-menu') {
            this.close();
            return;
        }
        this._onBeforeOpen?.();
        this.close();

        const monitor = resolveFlyoutMonitor(anchor, targetMonitor);
        if (!monitor)
            return;

        const { root, glass, body } = this._createMenuShell('show-desktop-menu', monitor, 214);

        const showBtn = new St.Button({
            style_class: 'aero7-jumplist-item',
            x_expand: true,
            child: new St.Label({
                text: `   ${this._t('taskbar.showDesktopAction')}`,
                x_align: Clutter.ActorAlign.START,
            }),
        });
        showBtn.connect('clicked', () => {
            this.close();
            this._onToggleShowDesktop();
        });
        body.add_child(showBtn);

        body.add_child(new St.Widget({ style_class: 'aero7-start-left-sep', x_expand: true }));

        let peekEnabled = true;
        try {
            if (isSettingKeyPresent(this._settings, 'enable-aero-peek'))
                peekEnabled = this._settings.get_boolean('enable-aero-peek');
        } catch (_e) {
            peekEnabled = true;
        }
        const peekBtn = new St.Button({
            style_class: peekEnabled ? 'aero7-jumplist-item aero7-jumplist-item-active' : 'aero7-jumplist-item',
            x_expand: true,
            child: new St.Label({
                text: `${peekEnabled ? '✓ ' : '   '}${this._t('taskbar.peekAtDesktop')}`,
                x_align: Clutter.ActorAlign.START,
            }),
        });
        peekBtn.connect('clicked', () => {
            this.close();
            try {
                if (isSettingKeyPresent(this._settings, 'enable-aero-peek'))
                    this._settings.set_boolean('enable-aero-peek', !peekEnabled);
            } catch (_e) {
                // Ignore when schema key unavailable
            }
        });
        body.add_child(peekBtn);

        root.add_child(body);
        const [, natW] = root.get_preferred_width(-1);
        let anchorX = monitor.x + monitor.width - natW - 4;
        if (anchor && anchor.get_stage?.()) {
            const [ax] = anchor.get_transformed_position();
            const [aw] = anchor.get_transformed_size();
            if (Number.isFinite(ax) && Number.isFinite(aw))
                anchorX = Math.round(ax + aw - natW);
        }
        this._mountAndPosition(root, glass, monitor, anchorX);
    }

    updateSettings() {
        const curLang = getThemeLang(this._settings);
        const langChanged = curLang !== this._lastLang;
        this._lastLang = curLang;

        if (!this._root)
            return;
        if (langChanged) {
            this.close();
            return;
        }
        updateFlyoutGlassBackdrop(this._glassBackdrop, this._settings, {
            opacityBoost: 0.10,
            maxOpacity: 0.80,
        });
    }

    close() {
        closeWindowSystemMenu();
        this._kind = null;
        this._glassBackdrop = null;
        if (this._disconnectEscape) {
            this._disconnectEscape();
            this._disconnectEscape = null;
        }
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
        this._xbelCache = null;
        if (this._disconnectMonitorsChanged) {
            this._disconnectMonitorsChanged();
            this._disconnectMonitorsChanged = null;
        }
        this.close();
    }
}

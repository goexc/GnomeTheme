// Aero7 Glass - Start Menu Tree, Independent Pins, Frequency MFU & Search Helpers (M21-C)
// Provides:
//   - SM-02: Dedicated start-menu-pinned-apps management (decoupled from Taskbar favorite-apps),
//            frequency-weighted MFU persistence (~/.config/aero7-glass/start-mfu.json, async save),
//            and 72-hour newly installed program detection (.aero7-start-new-program).
//   - SM-03: Classic Win7 All Programs hierarchical category folder tree (.desktop Categories=)
//            and .desktop metadata / pkexec admin exec helpers for context menus.
//   - SM-04: Pango-safe bold search highlighting (GLib.markup_escape_text) and direct-run
//            command/path/URL/Win7-alias detection.

import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

import { t } from '../i18n.js';

export const START_MENU_PINNED_KEY = 'start-menu-pinned-apps';
export const NEW_PROGRAM_WINDOW_MS = 72 * 60 * 60 * 1000;
export const MFU_MAX_ENTRIES = 64;

const MFU_SAVE_DEBOUNCE_MS = 250;
const _utf8Decoder = new TextDecoder('utf-8');
const _utf8Encoder = new TextEncoder();
const _localizedNameCache = new Map();

const BUILTIN_NEW_HIGHLIGHT_EXCLUSION_RE = /^(?:org\.aero7\.|org\.gnome\.|gnome-|ptyxis|xdg-|nm-|system-config-|org\.freedesktop\.)/i;

function _localeCandidatesForLang(lang) {
    const raw = String(lang || '').trim();
    if (raw === 'zh-CN' || raw.toLowerCase() === 'zh_cn')
        return ['zh_CN', 'zh-CN', 'zh'];
    if (raw === 'zh-TW' || raw.toLowerCase() === 'zh_tw')
        return ['zh_TW', 'zh-TW', 'zh_HK', 'zh'];
    if (raw === 'ja')
        return ['ja', 'ja_JP'];
    if (raw === 'ko')
        return ['ko', 'ko_KR'];
    if (raw === 'en')
        return ['en_US', 'en'];
    return raw ? [raw.replace('-', '_'), raw] : [];
}

/**
 * Resolve an application's display name matching Aero7's live `theme-language`
 * by reading localized `Name[<locale>]` from its `.desktop` file when available.
 *
 * @param {object} app
 * @param {string} [lang='en']
 * @returns {string}
 */
export function resolveLocalizedAppName(app, lang = 'en') {
    if (!app)
        return '';
    const fallback = getAppName(app);
    const candidates = _localeCandidatesForLang(lang);
    const desktopPath = getDesktopFilePath(app);
    if (!desktopPath || candidates.length === 0)
        return fallback;

    const cacheKey = `${desktopPath}@${lang}`;
    if (_localizedNameCache.has(cacheKey)) {
        const cached = _localizedNameCache.get(cacheKey);
        return cached || fallback;
    }

    let resolved = '';
    try {
        if (typeof GLib?.file_get_contents === 'function' && GLib.file_test(desktopPath, GLib.FileTest.IS_REGULAR)) {
            const [ok, bytes] = GLib.file_get_contents(desktopPath);
            if (ok && bytes) {
                const text = _utf8Decoder.decode(bytes);
                const localized = new Map();
                let baseName = '';
                let inEntry = false;
                for (const rawLine of text.split(/\r?\n/)) {
                    const line = rawLine.trim();
                    if (!line || line.startsWith('#'))
                        continue;
                    if (line.startsWith('[') && line.endsWith(']')) {
                        inEntry = (line === '[Desktop Entry]');
                        continue;
                    }
                    if (!inEntry)
                        continue;
                    const eq = line.indexOf('=');
                    if (eq <= 0)
                        continue;
                    const k = line.slice(0, eq).trim();
                    const v = line.slice(eq + 1).trim();
                    if (!v)
                        continue;
                    if (k === 'Name') {
                        baseName = v;
                    } else if (k.startsWith('Name[') && k.endsWith(']')) {
                        localized.set(k.slice(5, -1), v);
                    }
                }
                for (const loc of candidates) {
                    if (localized.has(loc)) {
                        resolved = localized.get(loc);
                        break;
                    }
                }
                if (!resolved && lang === 'en' && baseName)
                    resolved = baseName;
            }
        }
    } catch (_e) {
        resolved = '';
    }

    if (_localizedNameCache.size > 512)
        _localizedNameCache.clear();
    _localizedNameCache.set(cacheKey, resolved);
    return resolved || fallback;
}

export const START_MENU_CATEGORIES = Object.freeze([
    { id: 'accessories', labelKey: 'start.catAccessories' },
    { id: 'system', labelKey: 'start.catSystem' },
    { id: 'internet', labelKey: 'start.catInternet' },
    { id: 'office', labelKey: 'start.catOffice' },
    { id: 'media', labelKey: 'start.catMedia' },
    { id: 'utilities', labelKey: 'start.catUtilities' },
]);

const CATEGORY_MAP = new Map(START_MENU_CATEGORIES.map(c => [c.id, c]));

const INTERNET_CATEGORIES = new Set([
    'network',
    'webbrowser',
    'email',
    'instantmessaging',
    'chat',
    'ircclient',
    'filetransfer',
    'p2p',
    'remoteaccess',
    'news',
    'feed',
    'telephony',
    'dialup',
]);

const MEDIA_CORE_CATEGORIES = new Set([
    'audiovideo',
    'audio',
    'video',
    'music',
    'player',
    'recorder',
    'mixer',
    'tv',
    'tuner',
    'audiovideoediting',
    'discburning',
    'midi',
    'sequencer',
]);

const MEDIA_VISUAL_CATEGORIES = new Set([
    'photography',
    'viewer',
    'graphics',
    '2dgraphics',
    '3dgraphics',
    'rastergraphics',
    'vectorgraphics',
]);

const OFFICE_CATEGORIES = new Set([
    'office',
    'wordprocessor',
    'spreadsheet',
    'presentation',
    'calendar',
    'contactmanagement',
    'finance',
    'publishing',
    'projectmanagement',
    'dictionary',
    'chart',
    'flowchart',
    'database',
]);

const SYSTEM_CATEGORIES = new Set([
    'system',
    'settings',
    'hardwaresettings',
    'desktopsettings',
    'packagemanager',
    'monitor',
    'security',
    'filesystem',
    'filemanager',
    'terminalemulator',
    'administration',
    'emulator',
    'core',
]);

const ACCESSORY_CATEGORIES = new Set([
    'utility',
    'accessories',
    'texteditor',
    'calculator',
    'archiving',
    'compression',
    'clock',
    'texttools',
    'filetools',
    'accessibility',
    'screenshot',
]);

export const DIRECT_RUN_WIN7_ALIASES = new Set([
    'calc',
    'notepad',
    'cmd',
    'powershell',
    'wt',
    'control',
    'taskmgr',
    'winver',
    'explorer',
    'mspaint',
    'photoviewer',
    'snippingtool',
    'gadgets',
    'sidebar',
    'stikynot',
    'shutdown',
    'personalize',
    'aero7',
    'iexplore',
    'msedge',
    'firefox',
    'regedit',
    'charmap',
    'eventvwr',
    'eventvwr.msc',
    'services.msc',
    'msconfig',
    'resmon',
    'fonts',
    'dpiscaling',
    'mmsys.cpl',
    'main.cpl',
    'desk.cpl',
    'ncpa.cpl',
    'sysdm.cpl',
    'timedate.cpl',
    'intl.cpl',
    'powercfg.cpl',
    'appwiz.cpl',
    'nusrmgr.cpl',
    'rundll32',
    'dxdiag',
    'cleanmgr',
    'perfmon',
    'compmgmt.msc',
    'devmgmt.msc',
    'diskmgmt.msc',
]);

const DIRECT_URI_PREFIXES = [
    'http://',
    'https://',
    'ftp://',
    'ftps://',
    'file://',
    'mailto:',
    'shell:',
    'aero7://',
    'trash://',
    'computer://',
    'network://',
];

const DESKTOP_FIELD_CODE_RE = /%[fFuUdDnNickvm]/g;

function getAppInfo(app) {
    if (!app)
        return null;
    if (typeof app.get_app_info === 'function')
        return app.get_app_info() || app;
    return app.app_info || app;
}

function getAppId(appOrId) {
    if (!appOrId)
        return '';
    if (typeof appOrId === 'string')
        return appOrId.trim();
    if (typeof appOrId.get_id === 'function')
        return String(appOrId.get_id() || '').trim();
    const info = getAppInfo(appOrId);
    if (typeof info?.get_id === 'function')
        return String(info.get_id() || '').trim();
    return String(appOrId.id || '').trim();
}

function getAppName(app) {
    if (!app)
        return '';
    if (typeof app.get_name === 'function')
        return String(app.get_name() || '');
    const info = getAppInfo(app);
    if (typeof info?.get_name === 'function')
        return String(info.get_name() || '');
    return String(app.name || getAppId(app));
}

function hasAnyCategory(catSet, candidates) {
    for (const token of candidates) {
        if (catSet.has(token))
            return true;
    }
    return false;
}

function dedupeIds(rawIds) {
    if (!Array.isArray(rawIds))
        return [];
    const seen = new Set();
    const out = [];
    for (const raw of rawIds) {
        if (typeof raw !== 'string')
            continue;
        const id = raw.trim();
        if (!id || seen.has(id))
            continue;
        seen.add(id);
        out.push(id);
    }
    return out;
}

function escapeRegExp(str) {
    return str.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function escapePangoText(str) {
    if (!str)
        return '';
    if (typeof GLib?.markup_escape_text === 'function')
        return GLib.markup_escape_text(str, -1);
    return str
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&apos;');
}

/**
 * Resolve the `.desktop` file path for a Shell.App or Gio.DesktopAppInfo.
 *
 * @param {object} app
 * @returns {string|null}
 */
export function getDesktopFilePath(app) {
    const info = getAppInfo(app);
    try {
        if (typeof info?.get_filename === 'function') {
            const fp = info.get_filename();
            if (fp && typeof fp === 'string')
                return fp;
        }
    } catch (_e) {
        // Ignore
    }
    if (typeof app?.filename === 'string' && app.filename)
        return app.filename;
    const id = getAppId(app);
    if (!id)
        return null;
    try {
        const home = GLib.get_home_dir();
        const dirs = [
            GLib.build_filenamev([home, '.local', 'share', 'applications']),
            '/usr/local/share/applications',
            '/usr/share/applications',
        ];
        for (const dir of dirs) {
            const candidate = GLib.build_filenamev([dir, id]);
            if (GLib.file_test(candidate, GLib.FileTest.IS_REGULAR))
                return candidate;
        }
    } catch (_e) {
        // Ignore
    }
    return null;
}

/**
 * Parse a `.desktop` entry's Exec= command into a safe argv array with freedesktop
 * field codes (`%u`, `%U`, `%f`, `%F`, etc.) removed.
 *
 * @param {object} app
 * @returns {string[]|null}
 */
export function resolveDesktopExecArgv(app) {
    const info = getAppInfo(app);
    let rawCmd = '';
    try {
        if (typeof info?.get_commandline === 'function')
            rawCmd = info.get_commandline() || '';
        else if (typeof info?.get_string === 'function')
            rawCmd = info.get_string('Exec') || '';
        else if (typeof info?.get_executable === 'function')
            rawCmd = info.get_executable() || '';
    } catch (_e) {
        rawCmd = '';
    }
    if (!rawCmd || typeof rawCmd !== 'string')
        return null;

    let parsed = null;
    try {
        const [ok, argv] = GLib.shell_parse_argv(rawCmd);
        if (ok && Array.isArray(argv) && argv.length > 0)
            parsed = argv;
    } catch (_e) {
        parsed = rawCmd.trim().split(/\s+/).filter(Boolean);
    }
    if (!parsed || parsed.length === 0)
        return null;

    const cleaned = [];
    for (const token of parsed) {
        const stripped = token.replace(DESKTOP_FIELD_CODE_RE, '').replace(/%%/g, '%').trim();
        if (stripped)
            cleaned.push(stripped);
    }
    return cleaned.length > 0 ? cleaned : null;
}

/**
 * Build a safe `pkexec env ... -- <argv>` command vector for "Run as administrator".
 * Preserves graphical session environment variables when present.
 *
 * @param {object} app
 * @returns {string[]|null}
 */
export function buildAdminExecArgv(app) {
    const cmdArgv = resolveDesktopExecArgv(app);
    if (!cmdArgv || cmdArgv.length === 0)
        return null;
    const envPairs = [];
    for (const key of ['DISPLAY', 'WAYLAND_DISPLAY', 'XDG_RUNTIME_DIR', 'XAUTHORITY']) {
        try {
            const val = GLib.getenv(key);
            if (val)
                envPairs.push(`${key}=${val}`);
        } catch (_e) {
            // Ignore
        }
    }
    return ['pkexec', 'env', ...envPairs, '--', ...cmdArgv];
}

/**
 * Map a desktop application's `.desktop` `Categories=` into classic Win7 folder buckets:
 * `'accessories'`, `'system'`, `'internet'`, `'office'`, `'media'`, or `'utilities'`.
 *
 * @param {object} app - Shell.App, Gio.DesktopAppInfo, or compatible mock object
 * @returns {'accessories'|'system'|'internet'|'office'|'media'|'utilities'}
 */
export function categorizeDesktopApp(app) {
    const info = getAppInfo(app);
    let rawCategories = '';
    try {
        if (typeof info?.get_categories === 'function')
            rawCategories = info.get_categories() || '';
        else if (typeof info?.get_string === 'function')
            rawCategories = info.get_string('Categories') || '';
        else if (typeof app?.categories === 'string')
            rawCategories = app.categories;
        else if (Array.isArray(app?.categories))
            rawCategories = app.categories.join(';');
    } catch (_e) {
        rawCategories = '';
    }

    const catSet = new Set(
        String(rawCategories)
            .split(';')
            .map(s => s.trim().toLowerCase())
            .filter(Boolean)
    );

    if (catSet.size > 0) {
        if (hasAnyCategory(catSet, INTERNET_CATEGORIES))
            return 'internet';
        if (hasAnyCategory(catSet, MEDIA_CORE_CATEGORIES))
            return 'media';
        if (hasAnyCategory(catSet, OFFICE_CATEGORIES))
            return 'office';
        // Check explicit accessories (Calculator, TextEditor, Snipping/Screenshot) before generic System/Graphics
        if (catSet.has('calculator') || catSet.has('texteditor') || catSet.has('screenshot'))
            return 'accessories';
        if (hasAnyCategory(catSet, SYSTEM_CATEGORIES))
            return 'system';
        if (hasAnyCategory(catSet, ACCESSORY_CATEGORIES))
            return 'accessories';
        if (hasAnyCategory(catSet, MEDIA_VISUAL_CATEGORIES))
            return 'media';
        return 'utilities';
    }

    // Heuristic fallback when .desktop omits Categories=
    const idAndName = `${getAppId(app)} ${getAppName(app)}`.toLowerCase();
    if (/(firefox|chrom|browser|mail|thunderbird|telegram|discord|network|vpn)/.test(idAndName))
        return 'internet';
    if (/(potplayer|vlc|mpv|media|music|video|audio|photo|rhythmbox|totem|loupe)/.test(idAndName))
        return 'media';
    if (/(office|writer|impress|libreoffice|calendar|document)/.test(idAndName))
        return 'office';
    if (/(control|settings|taskmgr|monitor|terminal|ptyxis|explorer|system|disk|logs)/.test(idAndName))
        return 'system';
    if (/(calc|notepad|editor|snip|paint|archive|clock|gadget)/.test(idAndName))
        return 'accessories';
    return 'utilities';
}

/**
 * Build Win7's expandable/collapsible All Programs tree grouped by category folders.
 *
 * @param {object[]} apps - Installed visible Shell.App / Gio.DesktopAppInfo items
 * @param {string} [lang='en'] - Resolved theme language code
 * @param {object} [options] - Optional `{ topAppIds?: Iterable<string> }`
 * @returns {{ topApps: object[], folders: Array<{ id: string, labelKey: string, label: string, apps: object[] }> }}
 */
export function buildAllProgramsTree(apps, lang = 'en', options = {}) {
    const safeLang = typeof lang === 'string' && lang ? lang : 'en';
    const topIdSet = options?.topAppIds ? new Set(options.topAppIds) : null;
    const seen = new Set();
    const topApps = [];
    const buckets = new Map(START_MENU_CATEGORIES.map(c => [c.id, []]));

    const sortByName = (a, b) => {
        const na = getAppName(a);
        const nb = getAppName(b);
        try {
            return na.localeCompare(nb, safeLang, { sensitivity: 'base' });
        } catch (_e) {
            return na.toLowerCase().localeCompare(nb.toLowerCase());
        }
    };

    for (const app of Array.isArray(apps) ? apps : []) {
        if (!app)
            continue;
        if (typeof app.should_show === 'function' && !app.should_show())
            continue;
        const id = getAppId(app) || getAppName(app);
        if (!id || seen.has(id))
            continue;
        seen.add(id);

        const info = getAppInfo(app);
        let isTopLevel = Boolean(topIdSet && topIdSet.has(id));
        if (!isTopLevel && typeof info?.get_boolean === 'function') {
            try {
                if (info.get_boolean('X-Aero7-TopLevel'))
                    isTopLevel = true;
            } catch (_e) {
                // Key optional
            }
        }
        if (isTopLevel) {
            topApps.push(app);
            continue;
        }

        const catId = categorizeDesktopApp(app);
        const targetBucket = buckets.get(catId) || buckets.get('utilities');
        targetBucket.push(app);
    }

    topApps.sort(sortByName);

    const folders = [];
    for (const meta of START_MENU_CATEGORIES) {
        const bucketApps = buckets.get(meta.id) || [];
        if (bucketApps.length === 0)
            continue;
        bucketApps.sort(sortByName);
        folders.push({
            id: meta.id,
            labelKey: meta.labelKey,
            label: t(safeLang, meta.labelKey),
            apps: bucketApps,
        });
    }

    return { topApps, folders };
}

/**
 * Resolve category metadata by bucket id.
 *
 * @param {string} categoryId
 * @returns {{ id: string, labelKey: string }}
 */
export function getCategoryMeta(categoryId) {
    return CATEGORY_MAP.get(categoryId) || CATEGORY_MAP.get('utilities');
}

/**
 * Frequency-weighted MFU & newly installed desktop program tracker (SM-02).
 * Persists asynchronously to `~/.config/aero7-glass/start-mfu.json`.
 * Score formula: `count * 2 + recencyBonus`.
 */
export class StartMenuMfuStore {
    constructor(filePath = null) {
        this._path = filePath || GLib.build_filenamev([
            GLib.get_home_dir(),
            '.config',
            'aero7-glass',
            'start-mfu.json',
        ]);
        this._legacyPath = filePath
            ? null
            : GLib.build_filenamev([
                GLib.get_home_dir(),
                '.config',
                'aero7-glass',
                'recent-apps.json',
            ]);
        this._entries = new Map();
        this._firstSeen = new Map();
        this._mtimeCache = new Map();
        this._baselineMs = 0;
        this._saveTimerId = 0;
        this._saving = false;
        this._dirty = false;
        this._destroyed = false;

        this._loadInitial();
        if (this._baselineMs <= 0) {
            this._baselineMs = Date.now();
            this._scheduleSave();
        }
    }

    _loadInitial() {
        const tryReadJson = (path) => {
            if (!path)
                return null;
            try {
                if (!GLib.file_test(path, GLib.FileTest.IS_REGULAR))
                    return null;
                const [ok, bytes] = GLib.file_get_contents(path);
                if (!ok || !bytes)
                    return null;
                return JSON.parse(_utf8Decoder.decode(bytes));
            } catch (_e) {
                return null;
            }
        };

        const data = tryReadJson(this._path);
        if (data && typeof data === 'object') {
            const rawEntries = data.entries && typeof data.entries === 'object' ? data.entries : {};
            for (const [id, rec] of Object.entries(rawEntries)) {
                if (!id || typeof rec !== 'object' || !rec)
                    continue;
                const count = Math.max(1, Math.round(Number(rec.count) || 1));
                const lastUsed = Math.max(0, Number(rec.lastUsed) || 0);
                this._entries.set(id, { count, lastUsed });
            }
            const rawFirstSeen = data.firstSeen && typeof data.firstSeen === 'object' ? data.firstSeen : {};
            for (const [id, ts] of Object.entries(rawFirstSeen)) {
                const mtime = Number(ts);
                if (id && Number.isFinite(mtime) && mtime > 0)
                    this._firstSeen.set(id, mtime);
            }
            const loadedBaseline = Number(data.baselineMs);
            if (Number.isFinite(loadedBaseline) && loadedBaseline > 0)
                this._baselineMs = loadedBaseline;
            return;
        }

        // One-time migration from legacy recent-apps.json if start-mfu.json does not exist yet
        const legacy = tryReadJson(this._legacyPath);
        const rawList = Array.isArray(legacy) ? legacy : (Array.isArray(legacy?.apps) ? legacy.apps : []);
        for (const item of rawList) {
            const id = typeof item === 'string' ? item.trim() : String(item?.id || '').trim();
            if (!id || this._entries.has(id))
                continue;
            this._entries.set(id, {
                count: Math.max(1, Math.round(Number(item?.count) || 1)),
                lastUsed: Math.max(0, Number(item?.lastUsed) || 0),
            });
            if (this._entries.size >= MFU_MAX_ENTRIES)
                break;
        }
    }

    _serializePayload() {
        const entriesObj = {};
        const sortedIds = this.getRankedAppIds(MFU_MAX_ENTRIES);
        for (const id of sortedIds) {
            const rec = this._entries.get(id);
            if (rec)
                entriesObj[id] = { count: rec.count, lastUsed: rec.lastUsed };
        }
        const firstSeenObj = {};
        for (const [id, ts] of this._firstSeen.entries())
            firstSeenObj[id] = ts;

        return JSON.stringify({
            version: 1,
            baselineMs: this._baselineMs,
            entries: entriesObj,
            firstSeen: firstSeenObj,
        }, null, 2) + '\n';
    }

    _scheduleSave() {
        this._dirty = true;
        if (this._destroyed || this._saveTimerId)
            return;
        this._saveTimerId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, MFU_SAVE_DEBOUNCE_MS, () => {
            this._saveTimerId = 0;
            this.saveAsync();
            return GLib.SOURCE_REMOVE;
        });
    }

    /**
     * Persist MFU & first-seen mtime state asynchronously without blocking the Shell main loop.
     */
    saveAsync() {
        if (!this._dirty || this._saving)
            return;
        this._saving = true;
        this._dirty = false;

        try {
            const dir = GLib.path_get_dirname(this._path);
            GLib.mkdir_with_parents(dir, 0o755);
            const payload = this._serializePayload();
            const gbytes = new GLib.Bytes(_utf8Encoder.encode(payload));
            const gfile = Gio.File.new_for_path(this._path);
            gfile.replace_contents_bytes_async(
                gbytes,
                null,
                false,
                Gio.FileCreateFlags.REPLACE_DESTINATION,
                null,
                (file, res) => {
                    try {
                        file.replace_contents_finish(res);
                    } catch (_e) {
                        // Non-fatal persistence error
                    } finally {
                        this._saving = false;
                        if (this._dirty && !this._destroyed)
                            this.saveAsync();
                    }
                }
            );
        } catch (_e) {
            this._saving = false;
        }
    }

    /**
     * Compute frequency-weighted MFU score: `count * 2 + recencyBonus`.
     *
     * @param {number} count
     * @param {number} lastUsedMs
     * @param {number} [nowMs=Date.now()]
     * @returns {number}
     */
    computeScore(count, lastUsedMs, nowMs = Date.now()) {
        const safeCount = Math.max(0, Number(count) || 0);
        const safeLast = Math.max(0, Number(lastUsedMs) || 0);
        const ageHours = safeLast > 0 ? Math.max(0, (nowMs - safeLast) / 3600000) : Infinity;
        const recencyBonus = Number.isFinite(ageHours) ? (10 / (1 + (ageHours / 24))) : 0;
        return safeCount * 2 + recencyBonus;
    }

    /**
     * Return current MFU score for an app ID.
     */
    getScore(appId, nowMs = Date.now()) {
        const rec = this._entries.get(appId);
        if (!rec)
            return 0;
        return this.computeScore(rec.count, rec.lastUsed, nowMs);
    }

    /**
     * Record an application launch, incrementing frequency count and updating recency timestamp.
     *
     * @param {object|string} appOrId
     * @param {number} [nowMs=Date.now()]
     */
    recordLaunch(appOrId, nowMs = Date.now()) {
        const id = getAppId(appOrId);
        if (!id)
            return;
        const existing = this._entries.get(id);
        this._entries.set(id, {
            count: (existing?.count || 0) + 1,
            lastUsed: nowMs,
        });
        if (this._entries.size > MFU_MAX_ENTRIES) {
            const ranked = this.getRankedAppIds(MFU_MAX_ENTRIES, nowMs);
            const keep = new Set(ranked);
            for (const key of this._entries.keys()) {
                if (!keep.has(key))
                    this._entries.delete(key);
            }
        }
        this._scheduleSave();
    }

    /**
     * Return tracked app IDs ordered descending by frequency-weighted MFU score.
     */
    getRankedAppIds(limit = 20, nowMs = Date.now()) {
        const scored = [];
        for (const [id, rec] of this._entries.entries()) {
            scored.push({
                id,
                score: this.computeScore(rec.count, rec.lastUsed, nowMs),
                lastUsed: rec.lastUsed,
                count: rec.count,
            });
        }
        scored.sort((a, b) => {
            if (b.score !== a.score)
                return b.score - a.score;
            if (b.lastUsed !== a.lastUsed)
                return b.lastUsed - a.lastUsed;
            return b.count - a.count;
        });
        return scored.slice(0, Math.max(0, limit)).map(item => item.id);
    }

    /**
     * Resolve visible apps from Shell.AppSystem ranked by MFU score, skipping excluded IDs.
     */
    getRankedApps(appSystem, excludeIds = null, limit = 6, nowMs = Date.now()) {
        if (!appSystem || typeof appSystem.lookup_app !== 'function')
            return [];
        const out = [];
        const seen = excludeIds instanceof Set ? excludeIds : new Set(excludeIds || []);
        for (const id of this.getRankedAppIds(MFU_MAX_ENTRIES, nowMs)) {
            if (out.length >= limit)
                break;
            if (seen.has(id))
                continue;
            const app = appSystem.lookup_app(id);
            if (!app || (typeof app.should_show === 'function' && !app.should_show()))
                continue;
            const resolvedId = getAppId(app) || id;
            if (seen.has(resolvedId))
                continue;
            seen.add(resolvedId);
            out.push(app);
        }
        return out;
    }

    _queryDesktopMtimeMs(app) {
        const id = getAppId(app);
        if (!id)
            return 0;

        if (typeof app?.mtimeMs === 'number' && Number.isFinite(app.mtimeMs) && app.mtimeMs > 0)
            return app.mtimeMs;

        if (this._mtimeCache.has(id))
            return this._mtimeCache.get(id);

        let mtimeMs = 0;
        const desktopPath = getDesktopFilePath(app);
        if (desktopPath) {
            try {
                const file = Gio.File.new_for_path(desktopPath);
                const info = file.query_info('time::modified', Gio.FileQueryInfoFlags.NONE, null);
                const dt = typeof info.get_modification_date_time === 'function'
                    ? info.get_modification_date_time()
                    : null;
                if (dt) {
                    mtimeMs = dt.to_unix() * 1000;
                } else {
                    const sec = info.get_attribute_uint64('time::modified');
                    if (sec > 0)
                        mtimeMs = sec * 1000;
                }
            } catch (_e) {
                mtimeMs = 0;
            }
        }
        this._mtimeCache.set(id, mtimeMs);
        return mtimeMs;
    }

    /**
     * Record or update the observed `.desktop` file mtime for an app and return it.
     */
    recordFirstSeen(app, explicitMtimeMs = 0) {
        const id = getAppId(app);
        if (!id)
            return 0;
        const mtimeMs = explicitMtimeMs > 0 ? explicitMtimeMs : this._queryDesktopMtimeMs(app);
        if (mtimeMs <= 0)
            return this._firstSeen.get(id) || 0;

        const prev = this._firstSeen.get(id) || 0;
        if (prev === 0 || mtimeMs > prev) {
            this._firstSeen.set(id, mtimeMs);
            this._scheduleSave();
            return mtimeMs;
        }
        return prev;
    }

    /**
     * Returns `true` if `app`'s `.desktop` file was installed/updated within the last 72 hours
     * and has not yet been launched since installation (Win7 `.aero7-start-new-program` highlight).
     *
     * @param {object} app
     * @param {number} [nowMs=Date.now()]
     * @returns {boolean}
     */
    isNewlyInstalled(app, nowMs = Date.now()) {
        const id = getAppId(app);
        if (!id)
            return false;
        const hasSyntheticMtime = typeof app?.mtimeMs === 'number' && Number.isFinite(app.mtimeMs) && app.mtimeMs > 0;
        if (!hasSyntheticMtime && BUILTIN_NEW_HIGHLIGHT_EXCLUSION_RE.test(id))
            return false;
        const observedMtime = this.recordFirstSeen(app);
        if (observedMtime <= 0)
            return false;
        if (!hasSyntheticMtime && this._baselineMs > 0 && observedMtime <= this._baselineMs + 5000)
            return false;
        const ageMs = nowMs - observedMtime;
        if (ageMs < -60000 || ageMs > NEW_PROGRAM_WINDOW_MS)
            return false;
        const rec = this._entries.get(id);
        if (rec && rec.lastUsed >= observedMtime)
            return false;
        return true;
    }

    clearMtimeCache() {
        this._mtimeCache.clear();
    }

    destroy() {
        this._destroyed = true;
        if (this._saveTimerId) {
            GLib.Source.remove(this._saveTimerId);
            this._saveTimerId = 0;
        }
        if (this._dirty && !this._saving)
            this.saveAsync();
        this._mtimeCache.clear();
    }
}

function hasStartPinnedSchemaKey(settings) {
    if (!settings || typeof settings.get_strv !== 'function')
        return false;
    try {
        if (settings.settings_schema && typeof settings.settings_schema.has_key === 'function')
            return settings.settings_schema.has_key(START_MENU_PINNED_KEY);
    } catch (_e) {
        return false;
    }
    return true;
}

const SHELL_FAVORITE_APPS_KEY = 'favorite-apps';

function getFallbackFavoriteIds() {
    try {
        const shellSettings = typeof global !== 'undefined' ? global.settings : null;
        if (shellSettings && typeof shellSettings.get_strv === 'function')
            return dedupeIds(shellSettings.get_strv(SHELL_FAVORITE_APPS_KEY) || []);
    } catch (_e) {
        // Ignore and try Gio.Settings lookup
    }
    try {
        const source = Gio.SettingsSchemaSource.get_default();
        if (source?.lookup('org.gnome.shell', true)) {
            const shellSettings = new Gio.Settings({ schema_id: 'org.gnome.shell' });
            return dedupeIds(shellSettings.get_strv(SHELL_FAVORITE_APPS_KEY) || []);
        }
    } catch (_e) {
        // Ignore outside GNOME Shell runtime
    }
    return [];
}

/**
 * Return dedicated Start Menu pinned desktop IDs from `start-menu-pinned-apps`.
 * Falls back cleanly to GNOME `favorite-apps` until the user first customizes Start Menu pins.
 *
 * @param {Gio.Settings} settings
 * @returns {string[]}
 */
export function getStartPinnedIds(settings) {
    if (hasStartPinnedSchemaKey(settings)) {
        try {
            const raw = dedupeIds(settings.get_strv(START_MENU_PINNED_KEY) || []);
            if (raw.length > 0)
                return raw;
            if (typeof settings.get_user_value === 'function') {
                const userVal = settings.get_user_value(START_MENU_PINNED_KEY);
                if (userVal !== null)
                    return [];
            }
        } catch (_e) {
            // Fall through to favorite-apps fallback
        }
    }
    return getFallbackFavoriteIds();
}

/**
 * Check whether an application desktop ID is currently pinned to the Start Menu.
 *
 * @param {Gio.Settings} settings
 * @param {string} appId
 * @returns {boolean}
 */
export function isAppPinnedToStartMenu(settings, appId) {
    if (!appId || typeof appId !== 'string')
        return false;
    return getStartPinnedIds(settings).includes(appId.trim());
}

/**
 * Pin an application to the Start Menu's dedicated `start-menu-pinned-apps` list.
 * Seeds cleanly from `favorite-apps` on first customization without mutating Taskbar pins.
 *
 * @param {Gio.Settings} settings
 * @param {string} appId
 * @param {number} [targetIdx=-1]
 * @returns {boolean}
 */
export function pinAppToStartMenu(settings, appId, targetIdx = -1) {
    const cleanId = typeof appId === 'string' ? appId.trim() : '';
    if (!cleanId || !hasStartPinnedSchemaKey(settings) || typeof settings.set_strv !== 'function')
        return false;
    try {
        if (typeof settings.is_writable === 'function' && !settings.is_writable(START_MENU_PINNED_KEY))
            return false;
        const current = getStartPinnedIds(settings);
        if (current.includes(cleanId)) {
            if (Number.isInteger(targetIdx) && targetIdx >= 0)
                return reorderStartPinned(settings, cleanId, targetIdx);
            return false;
        }
        const next = [...current];
        if (Number.isInteger(targetIdx) && targetIdx >= 0 && targetIdx <= next.length)
            next.splice(targetIdx, 0, cleanId);
        else
            next.push(cleanId);
        settings.set_strv(START_MENU_PINNED_KEY, next);
        return true;
    } catch (_e) {
        return false;
    }
}

/**
 * Unpin an application from the Start Menu's dedicated `start-menu-pinned-apps` list.
 * Seeds cleanly from `favorite-apps` on first customization without mutating Taskbar pins.
 *
 * @param {Gio.Settings} settings
 * @param {string} appId
 * @returns {boolean}
 */
export function unpinAppFromStartMenu(settings, appId) {
    const cleanId = typeof appId === 'string' ? appId.trim() : '';
    if (!cleanId || !hasStartPinnedSchemaKey(settings) || typeof settings.set_strv !== 'function')
        return false;
    try {
        if (typeof settings.is_writable === 'function' && !settings.is_writable(START_MENU_PINNED_KEY))
            return false;
        const current = getStartPinnedIds(settings);
        if (!current.includes(cleanId))
            return false;
        const next = current.filter(id => id !== cleanId);
        settings.set_strv(START_MENU_PINNED_KEY, next);
        return true;
    } catch (_e) {
        return false;
    }
}

/**
 * Move (or insert) an application ID to `targetIdx` inside `start-menu-pinned-apps`.
 *
 * @param {Gio.Settings} settings
 * @param {string} appId
 * @param {number} targetIdx
 * @returns {boolean}
 */
export function reorderStartPinned(settings, appId, targetIdx) {
    const cleanId = typeof appId === 'string' ? appId.trim() : '';
    if (!cleanId || !hasStartPinnedSchemaKey(settings) || typeof settings.set_strv !== 'function')
        return false;
    try {
        if (typeof settings.is_writable === 'function' && !settings.is_writable(START_MENU_PINNED_KEY))
            return false;
        const current = getStartPinnedIds(settings);
        const without = current.filter(id => id !== cleanId);
        const clampedIdx = Math.max(0, Math.min(without.length, Math.round(Number(targetIdx) || 0)));
        const next = [...without];
        next.splice(clampedIdx, 0, cleanId);

        const unchanged = next.length === current.length &&
            next.every((id, i) => id === current[i]);
        const hasExplicit = typeof settings.get_user_value === 'function'
            ? settings.get_user_value(START_MENU_PINNED_KEY) !== null
            : current.length > 0;
        if (unchanged && hasExplicit)
            return false;

        settings.set_strv(START_MENU_PINNED_KEY, next);
        return true;
    } catch (_e) {
        return false;
    }
}

/**
 * Safely escape Pango XML entities and wrap case-insensitive matching substrings in `<b>...</b>`.
 * Matching is performed on raw unescaped text first so XML entities like `&amp;` are never corrupted.
 *
 * @param {string} text
 * @param {string} query
 * @returns {string}
 */
export function highlightMatchMarkup(text, query) {
    const src = String(text ?? '');
    const q = String(query ?? '').trim();
    if (!src || !q)
        return escapePangoText(src);

    let pattern = null;
    const exactRe = new RegExp(escapeRegExp(q), 'gi');
    if (exactRe.test(src)) {
        pattern = new RegExp(escapeRegExp(q), 'gi');
    } else if (/\s/.test(q)) {
        const tokens = [...new Set(q.split(/\s+/).filter(Boolean))]
            .sort((a, b) => b.length - a.length)
            .map(escapeRegExp);
        if (tokens.length > 0)
            pattern = new RegExp(tokens.join('|'), 'gi');
    }

    if (!pattern)
        return escapePangoText(src);

    let out = '';
    let lastIndex = 0;
    let match;
    while ((match = pattern.exec(src)) !== null) {
        if (match[0].length === 0) {
            pattern.lastIndex += 1;
            continue;
        }
        if (match.index > lastIndex)
            out += escapePangoText(src.slice(lastIndex, match.index));
        out += `<b>${escapePangoText(match[0])}</b>`;
        lastIndex = match.index + match[0].length;
    }
    if (lastIndex < src.length)
        out += escapePangoText(src.slice(lastIndex));
    return out;
}

/**
 * Detect whether a Start Menu search query should offer direct execution
 * (executable command on PATH, absolute/`~`/env path, URL/URI, or Win7 alias).
 *
 * @param {string} query
 * @returns {boolean}
 */
export function isDirectRunQuery(query) {
    const raw = String(query ?? '').trim();
    if (!raw)
        return false;

    const lower = raw.toLowerCase();
    for (const prefix of DIRECT_URI_PREFIXES) {
        if (lower.startsWith(prefix))
            return true;
    }

    if (
        raw === '~' ||
        raw.startsWith('~/') ||
        raw.startsWith('/') ||
        raw.startsWith('./') ||
        raw.startsWith('../')
    )
        return true;

    if (/^(?:%[A-Za-z_][A-Za-z0-9_]*%|\$[A-Za-z_][A-Za-z0-9_]*)(?:[\\/].*)?$/.test(raw))
        return true;

    const tokenMatch = raw.match(/^(?:"([^"]+)"|'([^']+)'|(\S+))/);
    const firstToken = (tokenMatch?.[1] || tokenMatch?.[2] || tokenMatch?.[3] || '').trim();
    if (!firstToken)
        return false;

    const cmdLower = firstToken.toLowerCase();
    const cmdBase = cmdLower.endsWith('.exe') ? cmdLower.slice(0, -4) : cmdLower;
    if (DIRECT_RUN_WIN7_ALIASES.has(cmdLower) || DIRECT_RUN_WIN7_ALIASES.has(cmdBase))
        return true;

    if (/^[a-z0-9_-]+\.(?:cpl|msc)$/i.test(cmdLower))
        return true;

    const hasArgs = raw.length > firstToken.length && /\s/.test(raw.slice(firstToken.length));
    if (!/^[A-Za-z0-9._+-]+$/.test(firstToken))
        return false;
    if (firstToken.length < 2 && !hasArgs)
        return false;

    try {
        const localBin = GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin', firstToken]);
        if (GLib.file_test(localBin, GLib.FileTest.IS_EXECUTABLE))
            return true;
        if (typeof GLib.find_program_in_path === 'function' && GLib.find_program_in_path(firstToken))
            return true;
    } catch (_e) {
        // Ignore lookup error
    }
    return false;
}

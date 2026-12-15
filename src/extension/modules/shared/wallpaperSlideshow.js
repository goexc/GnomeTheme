// Aero7 Glass - Desktop Wallpaper Slideshow Manager (SM-07)
// Watches wallpaper-slideshow-* GSettings keys, scans wallpaper folders asynchronously via
// Gio.File.enumerate_children_async, rotates org.gnome.desktop.background picture-uri &
// picture-uri-dark, persists rotation index, and supports immediate nextWallpaper().

import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const IMAGE_EXTENSIONS = new Set(['.png', '.jpg', '.jpeg', '.webp', '.bmp']);
const MIN_INTERVAL_SEC = 10;
const MAX_INTERVAL_SEC = 86400;
const DEFAULT_INTERVAL_SEC = 1800;
const MAX_SCAN_DEPTH = 2;
const MAX_SCAN_IMAGES = 1024;
const SLIDESHOW_KEYS = [
    'wallpaper-slideshow-enabled',
    'wallpaper-slideshow-interval-sec',
    'wallpaper-slideshow-shuffle',
    'wallpaper-slideshow-folder',
];

const _utf8Decoder = new TextDecoder('utf-8');
const _utf8Encoder = new TextEncoder();

function isCancelledError(err) {
    return Boolean(
        err && typeof err.matches === 'function' &&
        err.matches(Gio.IOErrorEnum, Gio.IOErrorEnum.CANCELLED)
    );
}

function hasImageExtension(name) {
    if (!name || typeof name !== 'string' || name.startsWith('.'))
        return false;
    const dot = name.lastIndexOf('.');
    if (dot <= 0)
        return false;
    return IMAGE_EXTENSIONS.has(name.slice(dot).toLowerCase());
}

function normalizeFolderInput(raw) {
    if (!raw || typeof raw !== 'string')
        return '';
    const trimmed = raw.trim();
    if (!trimmed)
        return '';
    if (trimmed.startsWith('file://')) {
        try {
            const path = Gio.File.new_for_uri(trimmed).get_path();
            if (path)
                return path;
        } catch (_e) {
            return '';
        }
    }
    if (trimmed === '~')
        return GLib.get_home_dir();
    if (trimmed.startsWith('~/'))
        return GLib.build_filenamev([GLib.get_home_dir(), trimmed.slice(2)]);
    return trimmed;
}

function getCandidateWallpaperDirs(configuredFolder) {
    const home = GLib.get_home_dir();
    const seen = new Set();
    const dirs = [];
    const pushDir = (path) => {
        if (!path || seen.has(path))
            return;
        seen.add(path);
        dirs.push(path);
    };

    const custom = normalizeFolderInput(configuredFolder);
    if (custom)
        pushDir(custom);

    pushDir(GLib.build_filenamev([home, '.local', 'share', 'backgrounds', 'aero7-themes']));
    pushDir(GLib.build_filenamev([home, '.local', 'share', 'backgrounds', 'aero7-glass']));
    pushDir(GLib.build_filenamev([home, '.local', 'share', 'backgrounds']));

    try {
        const picsSpecial = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES);
        if (picsSpecial && picsSpecial !== home)
            pushDir(picsSpecial);
    } catch (_e) {
        // Fallback below
    }
    pushDir(GLib.build_filenamev([home, 'Pictures']));
    pushDir('/usr/share/backgrounds');
    return dirs;
}

function enumerateChildrenAsync(dirFile, attrs, cancellable) {
    return new Promise((resolve, reject) => {
        dirFile.enumerate_children_async(
            attrs,
            Gio.FileQueryInfoFlags.NONE,
            GLib.PRIORITY_DEFAULT,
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

function nextFilesAsync(enumerator, count, cancellable) {
    return new Promise((resolve, reject) => {
        enumerator.next_files_async(
            count,
            GLib.PRIORITY_DEFAULT,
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

function closeEnumeratorAsync(enumerator) {
    if (!enumerator)
        return;
    try {
        enumerator.close_async(GLib.PRIORITY_DEFAULT, null, (src, res) => {
            try { src.close_finish(res); } catch (_e) { /* ignore */ }
        });
    } catch (_e) {
        // Ignore already closed
    }
}

function loadContentsAsync(file, cancellable) {
    return new Promise((resolve, reject) => {
        file.load_contents_async(cancellable, (src, res) => {
            try {
                const [ok, bytes] = src.load_contents_finish(res);
                resolve(ok ? bytes : null);
            } catch (e) {
                reject(e);
            }
        });
    });
}

function replaceContentsAsync(file, bytes, cancellable) {
    return new Promise((resolve, reject) => {
        file.replace_contents_async(
            bytes,
            null,
            false,
            Gio.FileCreateFlags.REPLACE_DESTINATION,
            cancellable,
            (src, res) => {
                try {
                    src.replace_contents_finish(res);
                    resolve(true);
                } catch (e) {
                    reject(e);
                }
            }
        );
    });
}

/**
 * Recursively scan a directory up to `maxDepth` asynchronously via Gio.File.enumerate_children_async.
 */
async function scanImagesInDirAsync(dirPath, cancellable, maxDepth = MAX_SCAN_DEPTH) {
    const results = [];
    const attrs = 'standard::name,standard::type';

    const visit = async (curPath, depth) => {
        if (cancellable?.is_cancelled?.() || results.length >= MAX_SCAN_IMAGES)
            return;
        const dirFile = Gio.File.new_for_path(curPath);
        let enumerator = null;
        try {
            enumerator = await enumerateChildrenAsync(dirFile, attrs, cancellable);
        } catch (e) {
            if (isCancelledError(e))
                throw e;
            return;
        }

        const subDirs = [];
        try {
            while (!cancellable?.is_cancelled?.() && results.length < MAX_SCAN_IMAGES) {
                const batch = await nextFilesAsync(enumerator, 64, cancellable);
                if (!batch || batch.length === 0)
                    break;
                for (const info of batch) {
                    const name = info.get_name();
                    if (!name || name.startsWith('.'))
                        continue;
                    const ftype = info.get_file_type();
                    const childPath = GLib.build_filenamev([curPath, name]);
                    if (ftype === Gio.FileType.DIRECTORY) {
                        if (depth < maxDepth)
                            subDirs.push(childPath);
                    } else if (
                        (ftype === Gio.FileType.REGULAR || ftype === Gio.FileType.SYMBOLIC_LINK) &&
                        hasImageExtension(name)
                    ) {
                        results.push(childPath);
                        if (results.length >= MAX_SCAN_IMAGES)
                            break;
                    }
                }
            }
        } finally {
            closeEnumeratorAsync(enumerator);
        }

        subDirs.sort((a, b) => a.localeCompare(b, undefined, { numeric: true, sensitivity: 'base' }));
        for (const sub of subDirs) {
            if (cancellable?.is_cancelled?.() || results.length >= MAX_SCAN_IMAGES)
                break;
            await visit(sub, depth + 1);
        }
    };

    await visit(dirPath, 0);
    results.sort((a, b) => a.localeCompare(b, undefined, { numeric: true, sensitivity: 'base' }));
    return results;
}

function getBackgroundSettings() {
    try {
        const schemaSource = Gio.SettingsSchemaSource.get_default();
        if (schemaSource && schemaSource.lookup('org.gnome.desktop.background', true))
            return new Gio.Settings({ schema_id: 'org.gnome.desktop.background' });
    } catch (_e) {
        // Ignore
    }
    return null;
}

function schemaHasKey(settings, key) {
    try {
        const schema = settings?.settings_schema;
        if (schema && typeof schema.has_key === 'function')
            return schema.has_key(key);
        return Boolean(settings);
    } catch (_e) {
        return false;
    }
}

function toFileUri(path) {
    try {
        return GLib.filename_to_uri(path, null);
    } catch (_e) {
        return Gio.File.new_for_path(path).get_uri();
    }
}

function normalizeUriToPath(uri) {
    if (!uri || typeof uri !== 'string')
        return '';
    const trimmed = uri.trim();
    if (!trimmed)
        return '';
    if (trimmed.startsWith('file://')) {
        try {
            return Gio.File.new_for_uri(trimmed).get_path() || '';
        } catch (_e) {
            return '';
        }
    }
    return trimmed;
}

function applyWallpaperUri(bgSettings, filePath) {
    if (!bgSettings || !filePath)
        return false;
    const uri = toFileUri(filePath);
    let updated = false;
    try {
        if (schemaHasKey(bgSettings, 'picture-uri')) {
            bgSettings.set_string('picture-uri', uri);
            updated = true;
        }
        if (schemaHasKey(bgSettings, 'picture-uri-dark')) {
            bgSettings.set_string('picture-uri-dark', uri);
            updated = true;
        }
    } catch (e) {
        logError(e, '[Aero7-Glass] Failed updating org.gnome.desktop.background URI');
    }
    return updated;
}

export class AeroWallpaperSlideshow {
    constructor(settings) {
        this._settings = settings;
        this._enabled = false;
        this._destroyed = false;

        this._bgSettings = null;
        this._settingSigIds = [];
        this._timerId = 0;
        this._cancellable = null;

        this._stateFilePath = GLib.build_filenamev([
            GLib.get_user_config_dir(),
            'aero7-glass',
            'wallpaper-slideshow-state.json',
        ]);
        this._stateLoaded = false;
        this._index = -1;
        this._activeFolder = '';
        this._lastUri = '';
        this._advanceInFlight = false;
        this._pendingAdvance = false;
        this._scanGen = 0;
    }

    enable() {
        this._destroyed = false;
        if (this._enabled)
            return;
        this._enabled = true;
        this._cancellable = new Gio.Cancellable();
        this._bgSettings = getBackgroundSettings();

        if (this._settings) {
            for (const key of SLIDESHOW_KEYS) {
                if (!schemaHasKey(this._settings, key))
                    continue;
                try {
                    const id = this._settings.connect(`changed::${key}`, () => {
                        this.updateSettings();
                    });
                    this._settingSigIds.push(id);
                } catch (_e) {
                    // Ignore missing key on older in-memory schema
                }
            }
        }

        this._loadStateAsync().finally(() => {
            if (!this._destroyed && this._enabled)
                this._syncTimer();
        });
    }

    _readBool(key, fallback) {
        if (!this._settings || !schemaHasKey(this._settings, key))
            return fallback;
        try {
            return this._settings.get_boolean(key);
        } catch (_e) {
            return fallback;
        }
    }

    _readInt(key, fallback) {
        if (!this._settings || !schemaHasKey(this._settings, key))
            return fallback;
        try {
            return this._settings.get_int(key);
        } catch (_e) {
            return fallback;
        }
    }

    _readString(key, fallback) {
        if (!this._settings || !schemaHasKey(this._settings, key))
            return fallback;
        try {
            return this._settings.get_string(key) || fallback;
        } catch (_e) {
            return fallback;
        }
    }

    _isSlideshowEnabled() {
        return this._readBool('wallpaper-slideshow-enabled', false);
    }

    _getIntervalSec() {
        const raw = this._readInt('wallpaper-slideshow-interval-sec', DEFAULT_INTERVAL_SEC);
        return Math.max(MIN_INTERVAL_SEC, Math.min(MAX_INTERVAL_SEC, Number(raw) || DEFAULT_INTERVAL_SEC));
    }

    _isShuffleEnabled() {
        return this._readBool('wallpaper-slideshow-shuffle', false);
    }

    _getConfiguredFolder() {
        return this._readString('wallpaper-slideshow-folder', '');
    }

    _isSessionLocked() {
        return Boolean(
            Main.sessionMode?.isLocked ||
            Main.sessionMode?.currentMode === 'unlock-dialog' ||
            Main.screenShield?.locked
        );
    }

    _clearTimer() {
        if (this._timerId) {
            try {
                GLib.Source.remove(this._timerId);
            } catch (_e) {
                // Already removed
            }
            this._timerId = 0;
        }
    }

    _syncTimer() {
        this._clearTimer();
        if (this._destroyed || !this._enabled || !this._isSlideshowEnabled())
            return;

        const intervalSec = this._getIntervalSec();
        this._timerId = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, intervalSec, () => {
            if (this._destroyed || !this._enabled || !this._isSlideshowEnabled()) {
                this._timerId = 0;
                return GLib.SOURCE_REMOVE;
            }
            if (!this._isSessionLocked()) {
                this._advanceAsync(false).catch((e) => {
                    if (!isCancelledError(e))
                        logError(e, '[Aero7-Glass] Wallpaper slideshow auto-advance failed');
                });
            }
            return GLib.SOURCE_CONTINUE;
        });
    }

    async _loadStateAsync() {
        if (this._stateLoaded || this._destroyed)
            return;
        this._stateLoaded = true;
        const cancellable = this._cancellable;
        try {
            const file = Gio.File.new_for_path(this._stateFilePath);
            if (!file.query_exists(null))
                return;
            const bytes = await loadContentsAsync(file, cancellable);
            if (!bytes || this._destroyed || cancellable?.is_cancelled?.())
                return;
            const parsed = JSON.parse(_utf8Decoder.decode(bytes));
            if (parsed && typeof parsed === 'object') {
                if (Number.isInteger(parsed.index))
                    this._index = parsed.index;
                if (typeof parsed.folder === 'string')
                    this._activeFolder = parsed.folder;
                if (typeof parsed.lastUri === 'string')
                    this._lastUri = parsed.lastUri;
            }
        } catch (e) {
            if (!isCancelledError(e)) {
                // Corrupt or missing state file: reset cleanly
                this._index = -1;
            }
        }
    }

    async _saveStateAsync() {
        if (this._destroyed)
            return;
        const cancellable = this._cancellable;
        try {
            const dir = GLib.path_get_dirname(this._stateFilePath);
            GLib.mkdir_with_parents(dir, 0o755);
            const payload = JSON.stringify({
                folder: this._activeFolder,
                index: this._index,
                lastUri: this._lastUri,
                updatedAt: Date.now(),
            }, null, 2);
            const file = Gio.File.new_for_path(this._stateFilePath);
            await replaceContentsAsync(file, _utf8Encoder.encode(`${payload}\n`), cancellable);
        } catch (e) {
            if (!isCancelledError(e))
                logError(e, '[Aero7-Glass] Failed persisting wallpaper slideshow state');
        }
    }

    async _discoverWallpapersAsync(cancellable) {
        const candidates = getCandidateWallpaperDirs(this._getConfiguredFolder());
        for (const dirPath of candidates) {
            if (this._destroyed || cancellable?.is_cancelled?.())
                return { folder: '', files: [] };
            if (!GLib.file_test(dirPath, GLib.FileTest.IS_DIR))
                continue;
            const files = await scanImagesInDirAsync(dirPath, cancellable);
            if (files.length > 0)
                return { folder: dirPath, files };
        }
        return { folder: '', files: [] };
    }

    _pickNextIndex(files, folder) {
        if (!Array.isArray(files) || files.length === 0)
            return -1;
        if (files.length === 1)
            return 0;

        let currentPath = '';
        try {
            if (this._bgSettings && schemaHasKey(this._bgSettings, 'picture-uri'))
                currentPath = normalizeUriToPath(this._bgSettings.get_string('picture-uri'));
        } catch (_e) {
            currentPath = '';
        }

        let currentIdx = currentPath ? files.indexOf(currentPath) : -1;
        if (currentIdx < 0 && folder === this._activeFolder && this._index >= 0 && this._index < files.length)
            currentIdx = this._index;

        if (this._isShuffleEnabled()) {
            let pick = Math.floor(Math.random() * files.length);
            if (pick === currentIdx)
                pick = (pick + 1 + Math.floor(Math.random() * (files.length - 1))) % files.length;
            return pick;
        }

        return currentIdx >= 0 ? ((currentIdx + 1) % files.length) : 0;
    }

    async _advanceAsync(resetTimer = false) {
        if (this._destroyed)
            return false;
        if (!this._cancellable)
            this._cancellable = new Gio.Cancellable();
        if (!this._bgSettings)
            this._bgSettings = getBackgroundSettings();
        if (!this._bgSettings)
            return false;

        if (this._advanceInFlight) {
            this._pendingAdvance = true;
            return false;
        }

        this._advanceInFlight = true;
        const gen = ++this._scanGen;
        const cancellable = this._cancellable;
        let applied = false;

        try {
            await this._loadStateAsync();
            if (this._destroyed || cancellable.is_cancelled() || gen !== this._scanGen)
                return false;

            const { folder, files } = await this._discoverWallpapersAsync(cancellable);
            if (this._destroyed || cancellable.is_cancelled() || gen !== this._scanGen)
                return false;
            if (files.length === 0)
                return false;

            const nextIdx = this._pickNextIndex(files, folder);
            if (nextIdx < 0 || nextIdx >= files.length)
                return false;

            const targetPath = files[nextIdx];
            applied = applyWallpaperUri(this._bgSettings, targetPath);
            if (applied) {
                this._activeFolder = folder;
                this._index = nextIdx;
                this._lastUri = toFileUri(targetPath);
                await this._saveStateAsync();
                if (resetTimer && this._enabled && this._isSlideshowEnabled())
                    this._syncTimer();
            }
        } catch (e) {
            if (!isCancelledError(e))
                logError(e, '[Aero7-Glass] Wallpaper slideshow advance failed');
        } finally {
            this._advanceInFlight = false;
            if (this._pendingAdvance && !this._destroyed && !cancellable.is_cancelled()) {
                this._pendingAdvance = false;
                this._advanceAsync(resetTimer).catch((e) => {
                    if (!isCancelledError(e))
                        logError(e, '[Aero7-Glass] Pending wallpaper advance failed');
                });
            }
        }

        return applied;
    }

    /**
     * Immediately advance to the next desktop wallpaper (works even when the slideshow timer is off).
     */
    nextWallpaper() {
        if (this._destroyed)
            return Promise.resolve(false);
        return this._advanceAsync(true);
    }

    updateSettings() {
        if (this._destroyed || !this._enabled)
            return;
        this._syncTimer();
    }

    destroy() {
        this._destroyed = true;
        this._enabled = false;
        this._pendingAdvance = false;
        this._scanGen += 1;

        this._clearTimer();

        if (this._cancellable) {
            try { this._cancellable.cancel(); } catch (_e) { /* ignore */ }
            this._cancellable = null;
        }

        if (this._settings && this._settingSigIds.length > 0) {
            for (const id of this._settingSigIds) {
                try { this._settings.disconnect(id); } catch (_e) { /* ignore */ }
            }
        }
        this._settingSigIds = [];
        this._bgSettings = null;
        this._settings = null;
    }
}

/**
 * Stateless fallback helper for desktopIcons.js when no AeroWallpaperSlideshow instance is attached.
 */
export async function cycleNextWallpaperOnce(settings, cancellable = null) {
    const bgSettings = getBackgroundSettings();
    if (!bgSettings)
        return false;

    let configuredFolder = '';
    let shuffle = false;
    try {
        if (settings && schemaHasKey(settings, 'wallpaper-slideshow-folder'))
            configuredFolder = settings.get_string('wallpaper-slideshow-folder') || '';
        if (settings && schemaHasKey(settings, 'wallpaper-slideshow-shuffle'))
            shuffle = settings.get_boolean('wallpaper-slideshow-shuffle');
    } catch (_e) {
        // Ignore
    }

    const candidates = getCandidateWallpaperDirs(configuredFolder);
    for (const dirPath of candidates) {
        if (cancellable?.is_cancelled?.())
            return false;
        if (!GLib.file_test(dirPath, GLib.FileTest.IS_DIR))
            continue;
        let files = [];
        try {
            files = await scanImagesInDirAsync(dirPath, cancellable);
        } catch (e) {
            if (isCancelledError(e))
                return false;
            continue;
        }
        if (files.length === 0)
            continue;

        let currentPath = '';
        try {
            if (schemaHasKey(bgSettings, 'picture-uri'))
                currentPath = normalizeUriToPath(bgSettings.get_string('picture-uri'));
        } catch (_e) {
            currentPath = '';
        }

        const curIdx = currentPath ? files.indexOf(currentPath) : -1;
        let nextIdx = 0;
        if (files.length > 1) {
            if (shuffle) {
                nextIdx = Math.floor(Math.random() * files.length);
                if (nextIdx === curIdx)
                    nextIdx = (nextIdx + 1) % files.length;
            } else {
                nextIdx = curIdx >= 0 ? ((curIdx + 1) % files.length) : 0;
            }
        }
        return applyWallpaperUri(bgSettings, files[nextIdx]);
    }
    return false;
}

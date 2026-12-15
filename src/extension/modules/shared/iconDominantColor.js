// Aero7 Glass - App Icon Dominant RGB Extractor for Windows 7 Taskbar Color Hot-Track
// Pure GdkPixbuf + Gio.Icon / St.IconTheme file sampling with saturation-weighted hue clustering
// and LRU-bounded caching. Never imports Gtk inside GNOME Shell and performs zero sync shell-outs.

import GdkPixbuf from 'gi://GdkPixbuf';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import St from 'gi://St';

import { getAppHotTrackRgb } from '../glassShader.js';

const MAX_CACHE_ENTRIES = 128;
const SAMPLE_SIZE_PX = 24;
const HUE_BIN_COUNT = 24;

const ICON_SUBDIRS = [
    '48x48/apps',
    '32x32/apps',
    '64x64/apps',
    'scalable/apps',
    '24x24/apps',
    '128x128/apps',
    '256x256/apps',
    '48x48/places',
    'scalable/places',
    '48x48/categories',
    'scalable/categories',
    '48x48/mimetypes',
    'scalable/mimetypes',
    '48x48/devices',
    'scalable/devices',
];

const ICON_EXTS = ['.png', '.svg', '.xpm'];

const _iconColorCache = new Map();
let _cachedInterfaceSettings = null;
let _cachedStIconTheme = null;
let _stIconThemeChecked = false;
let _cachedIconBaseDirs = null;

function _isValidRgbTuple(rgb) {
    return Array.isArray(rgb) &&
        rgb.length >= 3 &&
        Number.isFinite(Number(rgb[0])) &&
        Number.isFinite(Number(rgb[1])) &&
        Number.isFinite(Number(rgb[2]));
}

function _clampRgbTuple(rgb) {
    return [
        Math.max(0, Math.min(255, Math.round(Number(rgb[0])))),
        Math.max(0, Math.min(255, Math.round(Number(rgb[1])))),
        Math.max(0, Math.min(255, Math.round(Number(rgb[2])))),
    ];
}

function _getFallbackRgb(app, fallbackRgb) {
    if (_isValidRgbTuple(fallbackRgb))
        return _clampRgbTuple(fallbackRgb);
    try {
        const hot = getAppHotTrackRgb(app);
        if (_isValidRgbTuple(hot))
            return _clampRgbTuple(hot);
    } catch (_e) {
        // Fallback to classic Aero sky blue
    }
    return [76, 174, 248];
}

function _cacheGet(key) {
    if (!key || !_iconColorCache.has(key))
        return null;
    const val = _iconColorCache.get(key);
    // LRU promotion: move accessed entry to most-recent position
    _iconColorCache.delete(key);
    _iconColorCache.set(key, val);
    return [val[0], val[1], val[2]];
}

function _cacheSet(key, rgb) {
    if (!key)
        return;
    if (_iconColorCache.has(key)) {
        _iconColorCache.delete(key);
    } else if (_iconColorCache.size >= MAX_CACHE_ENTRIES) {
        const oldestKey = _iconColorCache.keys().next().value;
        if (oldestKey !== undefined)
            _iconColorCache.delete(oldestKey);
    }
    _iconColorCache.set(key, [rgb[0], rgb[1], rgb[2]]);
}

function _getActiveIconThemeName() {
    try {
        if (!_cachedInterfaceSettings)
            _cachedInterfaceSettings = new Gio.Settings({ schema_id: 'org.gnome.desktop.interface' });
        const name = _cachedInterfaceSettings.get_string('icon-theme');
        if (name && typeof name === 'string')
            return name.trim();
    } catch (_e) {
        // Ignore if schema unavailable in headless test
    }
    return '';
}

function _getStIconTheme() {
    if (_stIconThemeChecked)
        return _cachedStIconTheme;
    _stIconThemeChecked = true;
    try {
        if (typeof St?.IconTheme === 'function')
            _cachedStIconTheme = new St.IconTheme();
    } catch (_e) {
        _cachedStIconTheme = null;
    }
    return _cachedStIconTheme;
}

function _getIconBaseDirs() {
    if (_cachedIconBaseDirs)
        return _cachedIconBaseDirs;
    const userData = GLib.get_user_data_dir();
    const homeDir = GLib.get_home_dir();
    const dirs = [
        GLib.build_filenamev([userData, 'icons']),
        GLib.build_filenamev([homeDir, '.icons']),
        GLib.build_filenamev([userData, 'flatpak', 'exports', 'share', 'icons']),
        '/var/lib/flatpak/exports/share/icons',
        '/usr/local/share/icons',
        '/usr/share/icons',
    ];
    _cachedIconBaseDirs = dirs.filter(d => {
        try {
            return GLib.file_test(d, GLib.FileTest.IS_DIR);
        } catch (_e) {
            return false;
        }
    });
    return _cachedIconBaseDirs;
}

function _isReadableIconFile(filePath) {
    if (!filePath || typeof filePath !== 'string' || filePath.includes('..'))
        return false;
    if (!/\.(png|svg|xpm)$/i.test(filePath))
        return false;
    try {
        return GLib.file_test(filePath, GLib.FileTest.IS_REGULAR);
    } catch (_e) {
        return false;
    }
}

function _lookupThemedIconPath(iconNames) {
    if (!Array.isArray(iconNames) || iconNames.length === 0)
        return null;

    // 1. Direct path if an icon name already embeds an absolute file path
    for (const name of iconNames) {
        if (typeof name === 'string' && name.startsWith('/') && _isReadableIconFile(name))
            return name;
    }

    // 2. Fast native St.IconTheme lookup when exposed by GNOME Shell
    const stTheme = _getStIconTheme();
    if (stTheme && typeof stTheme.lookup_icon === 'function') {
        for (const name of iconNames) {
            if (!name || typeof name !== 'string' || name.includes('/'))
                continue;
            try {
                const info = stTheme.lookup_icon(name, 48, 0);
                const filename = info?.get_filename?.();
                if (filename && _isReadableIconFile(filename))
                    return filename;
            } catch (_e) {
                // Fall through to XDG directory scan
            }
        }
    }

    // 3. Pure GLib.file_test lookup across standard XDG icon theme directories
    const activeTheme = _getActiveIconThemeName();
    const themes = [];
    for (const cand of [activeTheme, 'Aero7', 'Adwaita', 'hicolor']) {
        if (cand && !themes.includes(cand))
            themes.push(cand);
    }

    const baseDirs = _getIconBaseDirs();
    const pixmapDirs = [
        GLib.build_filenamev([GLib.get_user_data_dir(), 'pixmaps']),
        '/usr/local/share/pixmaps',
        '/usr/share/pixmaps',
    ];

    for (const rawName of iconNames) {
        if (!rawName || typeof rawName !== 'string' || rawName.includes('/') || rawName.includes('..'))
            continue;
        const hasExt = /\.(png|svg|xpm)$/i.test(rawName);
        const exts = hasExt ? [''] : ICON_EXTS;

        for (const baseDir of baseDirs) {
            for (const theme of themes) {
                const themeRoot = GLib.build_filenamev([baseDir, theme]);
                if (!GLib.file_test(themeRoot, GLib.FileTest.IS_DIR))
                    continue;
                for (const sub of ICON_SUBDIRS) {
                    const dir = GLib.build_filenamev([themeRoot, sub]);
                    for (const ext of exts) {
                        const candidate = GLib.build_filenamev([dir, `${rawName}${ext}`]);
                        if (_isReadableIconFile(candidate))
                            return candidate;
                    }
                }
            }
        }

        for (const pixDir of pixmapDirs) {
            for (const ext of exts) {
                const candidate = GLib.build_filenamev([pixDir, `${rawName}${ext}`]);
                if (_isReadableIconFile(candidate))
                    return candidate;
            }
        }
    }

    return null;
}

function _resolveAppIconPath(app) {
    if (!app)
        return null;

    let gicon = null;
    try {
        gicon = app.get_app_info?.()?.get_icon?.() ?? null;
    } catch (_e) {
        gicon = null;
    }
    if (!gicon) {
        try {
            gicon = app.get_icon?.() ?? null;
        } catch (_e) {
            gicon = null;
        }
    }
    if (!gicon)
        return null;

    if (gicon instanceof Gio.FileIcon || typeof gicon.get_file === 'function') {
        try {
            const path = gicon.get_file?.()?.get_path?.();
            if (path && _isReadableIconFile(path))
                return path;
        } catch (_e) {
            // Fall through
        }
    }

    if (gicon instanceof Gio.ThemedIcon || typeof gicon.get_names === 'function') {
        try {
            const names = gicon.get_names?.();
            if (Array.isArray(names) && names.length > 0)
                return _lookupThemedIconPath(names);
        } catch (_e) {
            // Fall through
        }
    }

    return null;
}

function _rgbToHsl(r, g, b) {
    const rf = r / 255;
    const gf = g / 255;
    const bf = b / 255;
    const max = Math.max(rf, gf, bf);
    const min = Math.min(rf, gf, bf);
    const delta = max - min;
    const l = (max + min) * 0.5;
    if (delta <= 1e-6)
        return [0, 0, l];
    const s = delta / (1 - Math.abs(2 * l - 1));
    let h;
    if (max === rf)
        h = ((gf - bf) / delta) % 6;
    else if (max === gf)
        h = (bf - rf) / delta + 2;
    else
        h = (rf - gf) / delta + 4;
    h *= 60;
    if (h < 0)
        h += 360;
    return [h, s, l];
}

function _hslToRgb(hDeg, s, l) {
    const h = (((hDeg % 360) + 360) % 360) / 360;
    const hue2rgb = (p, q, t) => {
        if (t < 0) t += 1;
        if (t > 1) t -= 1;
        if (t < 1 / 6) return p + (q - p) * 6 * t;
        if (t < 1 / 2) return q;
        if (t < 2 / 3) return p + (q - p) * (2 / 3 - t) * 6;
        return p;
    };
    const q = l < 0.5 ? l * (1 + s) : l + s - l * s;
    const p = 2 * l - q;
    return [
        Math.round(hue2rgb(p, q, h + 1 / 3) * 255),
        Math.round(hue2rgb(p, q, h) * 255),
        Math.round(hue2rgb(p, q, h - 1 / 3) * 255),
    ];
}

function _samplePixbufDominantRgb(iconPath) {
    let pixbuf = null;
    try {
        pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(iconPath, SAMPLE_SIZE_PX, SAMPLE_SIZE_PX, true);
    } catch (_e) {
        return null;
    }
    if (!pixbuf)
        return null;

    const width = pixbuf.get_width();
    const height = pixbuf.get_height();
    const rowstride = pixbuf.get_rowstride();
    const nChannels = pixbuf.get_n_channels();
    const hasAlpha = pixbuf.get_has_alpha();
    if (width <= 0 || height <= 0 || nChannels < 3)
        return null;

    let pixels = null;
    try {
        pixels = pixbuf.read_pixel_bytes?.()?.get_data?.() ?? pixbuf.get_pixels?.() ?? null;
    } catch (_e) {
        return null;
    }
    if (!pixels || pixels.length < height * rowstride - (rowstride - width * nChannels))
        return null;

    const binW = new Float64Array(HUE_BIN_COUNT);
    const binR = new Float64Array(HUE_BIN_COUNT);
    const binG = new Float64Array(HUE_BIN_COUNT);
    const binB = new Float64Array(HUE_BIN_COUNT);
    let totalWeight = 0;

    for (let y = 0; y < height; y++) {
        const rowOffset = y * rowstride;
        for (let x = 0; x < width; x++) {
            const idx = rowOffset + x * nChannels;
            const a = hasAlpha && nChannels >= 4 ? pixels[idx + 3] : 255;
            if (a < 96)
                continue;

            const r = pixels[idx];
            const g = pixels[idx + 1];
            const b = pixels[idx + 2];

            const rf = r / 255;
            const gf = g / 255;
            const bf = b / 255;
            const max = Math.max(rf, gf, bf);
            const min = Math.min(rf, gf, bf);
            const delta = max - min;

            // Filter near-black, near-white, and neutral/gray pixels
            if (max < 0.14 || min > 0.88 || delta < 0.08)
                continue;

            const l = (max + min) * 0.5;
            const sat = delta / Math.max(1e-6, 1 - Math.abs(2 * l - 1));
            const vSat = delta / Math.max(1e-6, max);
            if (sat < 0.16)
                continue;

            let hue;
            if (max === rf)
                hue = ((gf - bf) / delta) % 6;
            else if (max === gf)
                hue = (bf - rf) / delta + 2;
            else
                hue = (rf - gf) / delta + 4;
            hue *= 60;
            if (hue < 0)
                hue += 360;

            const bin = Math.min(HUE_BIN_COUNT - 1, Math.floor(hue / (360 / HUE_BIN_COUNT)));
            const lBias = Math.max(0.2, 1 - Math.abs(l - 0.52) * 0.85);
            const weight = (a / 255) * (0.20 + sat * sat * 1.80) * (0.35 + vSat * 0.65) * lBias;

            binW[bin] += weight;
            binR[bin] += r * weight;
            binG[bin] += g * weight;
            binB[bin] += b * weight;
            totalWeight += weight;
        }
    }

    if (totalWeight <= 0.01)
        return null;

    let bestBin = 0;
    let bestScore = -1;
    for (let i = 0; i < HUE_BIN_COUNT; i++) {
        const prev = (i + HUE_BIN_COUNT - 1) % HUE_BIN_COUNT;
        const next = (i + 1) % HUE_BIN_COUNT;
        const score = binW[i] + 0.35 * (binW[prev] + binW[next]);
        if (score > bestScore) {
            bestScore = score;
            bestBin = i;
        }
    }

    const prevBin = (bestBin + HUE_BIN_COUNT - 1) % HUE_BIN_COUNT;
    const nextBin = (bestBin + 1) % HUE_BIN_COUNT;
    const wSum = binW[bestBin] + 0.35 * (binW[prevBin] + binW[nextBin]);
    if (wSum <= 0.001)
        return null;

    const avgR = (binR[bestBin] + 0.35 * (binR[prevBin] + binR[nextBin])) / wSum;
    const avgG = (binG[bestBin] + 0.35 * (binG[prevBin] + binG[nextBin])) / wSum;
    const avgB = (binB[bestBin] + 0.35 * (binB[prevBin] + binB[nextBin])) / wSum;

    // Keep the dominant hue luminous inside the Win7 Aero Color Hot-Track glass envelope
    const [h, s, l] = _rgbToHsl(avgR, avgG, avgB);
    const tunedS = Math.max(0.52, Math.min(0.92, s));
    const tunedL = Math.max(0.44, Math.min(0.68, l));
    return _hslToRgb(h, tunedS, tunedL);
}

/**
 * Extract the saturation-weighted dominant RGB color `[r, g, b]` from a `Shell.App` icon
 * using an LRU-bounded cache and pure GdkPixbuf sampling, falling back to `fallbackRgb`
 * or `getAppHotTrackRgb(app)` when unavailable.
 */
export function extractIconDominantRgb(app, fallbackRgb = null) {
    let cacheKey = '';
    try {
        cacheKey = app?.get_id?.() || app?.get_name?.() || '';
    } catch (_e) {
        cacheKey = '';
    }

    const cached = _cacheGet(cacheKey);
    if (cached)
        return cached;

    let sampled = null;
    try {
        const iconPath = _resolveAppIconPath(app);
        if (iconPath)
            sampled = _samplePixbufDominantRgb(iconPath);
    } catch (_e) {
        sampled = null;
    }

    const resolved = sampled ? _clampRgbTuple(sampled) : _getFallbackRgb(app, fallbackRgb);
    if (cacheKey)
        _cacheSet(cacheKey, resolved);
    return resolved;
}

/**
 * Flush cached icon dominant colors and icon-theme lookup caches (e.g. on theme change or disable).
 */
export function clearIconColorCache() {
    _iconColorCache.clear();
    _cachedIconBaseDirs = null;
    _cachedStIconTheme = null;
    _stIconThemeChecked = false;
}

// Aero7 Glass - Phase 2 v2 Real-Time Window Headerbar Frosted Blur + Multi-Monitor Parallax Reflections
// Binds a headerbar-scoped Mutter Shell.BlurEffect + AeroWindowGlassShaderEffect
// directly below eligible MetaWindowActors, plus lightweight CSS-only 10px side/bottom bezels
// for non-maximized windows (avoiding full-window GPU/CPU blur waste behind opaque window interiors).
//
// v2 enhancements (M4.3 / M8.2):
//   - Custom include/exclude pattern engine (case-insensitive substring + safe regex with auto-degradation)
//   - Extended third-party app compatibility (Firefox, Chromium/Edge, VS Code/Electron, Qt6/KDE, XWayland)
//     with per-app smart headerbar height estimation (36-54px) and frameless/popup/redline guards
//   - Per-window multi-monitor screen-space parallax calibration (monitors-changed & cross-monitor drag)
//   - Hard GPU blur suspension/unloading on minimize, off-workspace, fullscreen, Overview, and lock screen
//   - Strict actor, signal, and Clutter.Effect zero-leak lifecycle audit

import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import Graphene from 'gi://Graphene';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import { getMonitorMetrics } from './displayMetrics.js';
import {
    AeroWindowGlassShaderEffect,
    computeWin7GlassBalances,
    hexToRgbNormalized,
    rgbToCss,
} from './glassShader.js';

const GTK_ALLOW_RE = /(org\.aero7\.|aero7|org\.gnome\.|nautilus|ptyxis|gnome-|gedit|evince|loupe|eog|gjs|gtk|tweaks|extensions|calculator|settings)/i;
const REDLINE_EXCLUDE_RE = /(potplayer|org\.potplayer\.linux|wgestures|org\.wgestures\.)/i;
const DESKTOP_EXCLUDE_RE = /(desktop-icons|desktopwindow|ding|nemo-desktop|conky|aero7-gadget-float|aero7-crop-overlay|potplayer|org\.potplayer\.linux|picture-in-picture|plank|albert|ulauncher|rofi|wofi|fuzzel|krunner|guake|tilda|yakuake)/i;
const EXTENDED_HEADER_RE = /(org\.aero7\.Explorer|aero7_explorer|org\.aero7\.ControlPanel|aero7_control_panel)/i;
const CLASSIC_AERO7_HEADER_RE = /(org\.aero7\.(TaskManager|PhotoViewer|Calculator|Notepad|Run|SnippingTool|Gadgets|Shutdown|CommandPrompt)|aero7_(taskmgr|photo_viewer|calculator|notepad|run|snipping_tool|gadgets|shutdown|cmd))/i;
const EXTENSION_PREFS_RE = /org\.gnome\.Shell\.Extensions/i;

// 96-DPI (100%) baseline constants (ADR-0002 Option A) scaled per-monitor via displayMetrics.js
const CLASSIC_AERO7_HEADER_BASE = 30;
const GTK_HEADER_BASE = 42;
const EXTENDED_HEADER_BASE = 64;
const BEZEL_BASE = 6;
const NON_GTK_HEADER_MIN = 28;
const NON_GTK_HEADER_MAX = 44;
const DEFAULT_NON_GTK_HEADER = 32;
const DEFAULT_XWAYLAND_HEADER = 30;
const MAX_PATTERN_LENGTH = 200;
const PENDING_IDENTITY_WATCH_MS = 2000;
const RESIZE_SYNC_THROTTLE_MS = 32;

const REGEX_META_RE = /[*+?^$|()[\]{}\\]/;
const EXPLICIT_REGEX_RE = /^\/(.+)\/([a-z]*)$/i;
const BACKREF_RE = /\\[1-9]/;

// Cross-session optional GSettings keys (added in parallel session; always guarded via has_key)
const OPT_KEY_INCLUDE_PATTERNS = 'window-glass-include-patterns';
const OPT_KEY_EXCLUDE_PATTERNS = 'window-glass-exclude-patterns';
const OPT_KEY_COMPAT_NON_GTK = 'window-glass-compat-non-gtk';

// Common third-party desktop app profiles for non-GTK compatibility & safe 96-DPI base headerbar height estimation
const THIRD_PARTY_PROFILES = [
    {
        category: 'firefox',
        re: /(firefox|org\.mozilla\.firefox|librewolf|waterfox|zen-browser|thunderbird|org\.mozilla\.thunderbird)/i,
        headerHeight: 36,
        csdCapable: true,
    },
    {
        category: 'chromium',
        re: /(chromium|google-chrome|\bchrome\b|microsoft-edge|msedge|brave-browser|\bbrave\b|vivaldi|opera)/i,
        headerHeight: 34,
        csdCapable: true,
    },
    {
        category: 'electron',
        re: /(\bcode\b|code-oss|code-insiders|visualstudio\.code|vscodium|codium|electron|cursor|windsurf|obsidian|discord|slack|spotify|element|notion|postman|insomnia|\bzed\b)/i,
        headerHeight: 30,
        csdCapable: true,
    },
    {
        category: 'qt-kde',
        re: /(org\.kde\.|qt5|qt6|dolphin|konsole|\bkate\b|kwrite|okular|gwenview|\bark\b|kcalc|spectacle|systemsettings|discover|kdenlive|krita|qbittorrent|telegram|org\.telegram\.desktop|\bvlc\b|obs-studio|obsproject|\bobs\b|keepassxc|wireshark|virtualbox|calibre|anki|kicad|freecad|elisa|haruna|kmail)/i,
        headerHeight: 32,
        csdCapable: false,
    },
    {
        category: 'classic-third-party',
        re: /(libreoffice|soffice|gimp|inkscape|blender|jetbrains|pycharm|webstorm|clion|goland|alacritty|kitty|wezterm|\bfoot\b|xterm|urxvt|xfce4-|mate-|lxqt-|pcmanfm|thunar|geany|meld|filezilla|transmission|audacity)/i,
        headerHeight: 34,
        csdCapable: false,
    },
];

/**
 * Deterministic linear scanner that rejects nested quantifiers (e.g. `(a+)+`, `((a*)*)`)
 * to prevent catastrophic ReDoS backtracking inside the GNOME Shell compositor thread.
 */
function _hasNestedQuantifier(body) {
    const stack = [];
    let inCharClass = false;
    for (let i = 0; i < body.length; i++) {
        const ch = body[i];
        if (ch === '\\') {
            i += 1;
            continue;
        }
        if (inCharClass) {
            if (ch === ']')
                inCharClass = false;
            continue;
        }
        if (ch === '[') {
            inCharClass = true;
            continue;
        }
        if (ch === '(') {
            stack.push({ hasQuantifier: false });
            continue;
        }
        if (ch === ')') {
            const frame = stack.pop();
            if (!frame)
                continue;
            const next = body[i + 1] || '';
            const groupQuantified = next === '*' || next === '+' || next === '{';
            if (frame.hasQuantifier && (groupQuantified || next === '?'))
                return true;
            if (stack.length > 0 && (frame.hasQuantifier || groupQuantified))
                stack[stack.length - 1].hasQuantifier = true;
            continue;
        }
        if (ch === '*' || ch === '+' || ch === '{') {
            if (stack.length > 0)
                stack[stack.length - 1].hasQuantifier = true;
        }
    }
    return false;
}

function _isSafeRegexBody(body) {
    if (!body || body.length > MAX_PATTERN_LENGTH)
        return false;
    if (BACKREF_RE.test(body))
        return false;
    if (_hasNestedQuantifier(body))
        return false;
    return true;
}

/**
 * Compile one user pattern token into a case-insensitive substring or safe RegExp matcher.
 * Invalid or unsafe regex syntax degrades automatically to literal case-insensitive substring.
 */
export function compilePatternMatcher(rawToken) {
    if (typeof rawToken !== 'string')
        return null;
    const token = rawToken.trim();
    if (!token)
        return null;

    const fallback = () => ({
        type: 'substring',
        needle: token.toLowerCase(),
        raw: token,
    });

    const explicitMatch = EXPLICIT_REGEX_RE.exec(token);
    if (explicitMatch) {
        const body = explicitMatch[1];
        const rawFlags = explicitMatch[2] || '';
        // Strip stateful flags (g/y); reject unsupported flag letters
        if (/[^gimsuy]/i.test(rawFlags))
            return fallback();
        const safeFlagSet = new Set(['i']);
        for (const f of rawFlags.toLowerCase()) {
            if (f === 'm' || f === 's' || f === 'u' || f === 'i')
                safeFlagSet.add(f);
        }
        if (_isSafeRegexBody(body)) {
            try {
                return {
                    type: 'regex',
                    regex: new RegExp(body, [...safeFlagSet].join('')),
                    raw: token,
                };
            } catch (_e) {
                return fallback();
            }
        }
        return fallback();
    }

    if (REGEX_META_RE.test(token)) {
        if (_isSafeRegexBody(token)) {
            try {
                return {
                    type: 'regex',
                    regex: new RegExp(token, 'i'),
                    raw: token,
                };
            } catch (_e) {
                return fallback();
            }
        }
        return fallback();
    }

    return fallback();
}

/**
 * Parse comma/semicolon/newline-separated pattern rules into compiled matchers.
 */
export function parsePatternList(raw) {
    if (typeof raw !== 'string' || !raw.trim())
        return [];
    const matchers = [];
    for (const part of raw.split(/[,;\r\n]+/)) {
        const compiled = compilePatternMatcher(part);
        if (compiled)
            matchers.push(compiled);
    }
    return matchers;
}

/**
 * Match compiled pattern list against combined identity and individual window metadata fields
 * (testing individual fields allows anchored regexes like `^firefox$` to match `wmClass`).
 */
export function matchesPatternList(matchers, identity, fields = []) {
    if (!matchers || matchers.length === 0)
        return false;
    const haystacks = [];
    if (identity)
        haystacks.push(identity);
    for (const f of fields) {
        if (f && f !== identity)
            haystacks.push(f);
    }
    if (haystacks.length === 0)
        return false;

    const lowerHaystacks = haystacks.map(s => s.toLowerCase());
    for (const m of matchers) {
        if (m.type === 'regex') {
            for (const h of haystacks) {
                try {
                    if (m.regex.test(h))
                        return true;
                } catch (_e) {
                    // Never propagate regex execution error
                }
            }
        } else if (m.type === 'substring') {
            for (const lh of lowerHaystacks) {
                if (lh.includes(m.needle))
                    return true;
            }
        }
    }
    return false;
}

function _classifyThirdPartyProfile(identity) {
    for (const profile of THIRD_PARTY_PROFILES) {
        if (profile.re.test(identity))
            return profile;
    }
    return null;
}

function _classifyHeaderBandSpec(info, identity = '', thirdPartyProfile = null, isGtkNative = false) {
    const ownIdentity = `${info.ownAppId || ''} ${info.ownWmClass || ''} ${info.ownWmInst || ''}`;
    if (info.isNormal && EXTENDED_HEADER_RE.test(ownIdentity))
        return { headerBandH: EXTENDED_HEADER_BASE, headerKind: 'extended', ssdTopInset: 0 };

    if (CLASSIC_AERO7_HEADER_RE.test(ownIdentity))
        return { headerBandH: CLASSIC_AERO7_HEADER_BASE, headerKind: 'classic', ssdTopInset: 0 };

    if (isGtkNative)
        return { headerBandH: GTK_HEADER_BASE, headerKind: 'gtk', ssdTopInset: 0 };

    const profile = thirdPartyProfile || _classifyThirdPartyProfile(identity);

    // If Mutter provides an exact server-side titlebar height (XWayland / SSD frame), use it within safe bounds
    const ssdTop = Number(info.ssdTopInset) || 0;
    if (ssdTop >= 20 && ssdTop <= 64 && (!profile || !profile.csdCapable)) {
        return {
            headerBandH: Math.max(NON_GTK_HEADER_MIN, Math.min(NON_GTK_HEADER_MAX, Math.round(ssdTop))),
            headerKind: 'ssd',
            ssdTopInset: Math.round(ssdTop),
        };
    }

    if (profile) {
        return {
            headerBandH: Math.max(NON_GTK_HEADER_MIN, Math.min(NON_GTK_HEADER_MAX, profile.headerHeight)),
            headerKind: 'non-gtk',
            ssdTopInset: 0,
        };
    }

    if (info.isX11)
        return { headerBandH: DEFAULT_XWAYLAND_HEADER, headerKind: 'non-gtk', ssdTopInset: 0 };

    return { headerBandH: DEFAULT_NON_GTK_HEADER, headerKind: 'non-gtk', ssdTopInset: 0 };
}

/**
 * Estimate safe 96-DPI base headerbar glass band height (64px extended Explorer/ControlPanel,
 * 30px classic Aero7 apps, 42px standard GTK4/Libadwaita apps, 28-44px third-party/XWayland).
 * Per-monitor scaling is applied at runtime via displayMetrics.js `windowGlass`.
 */
export function estimateHeaderBandHeight(info, identity = '', thirdPartyProfile = null, isGtkNative = false) {
    return _classifyHeaderBandSpec(info, identity, thirdPartyProfile, isGtkNative).headerBandH;
}

/**
 * Pure Window Glass v2 eligibility & header-height policy evaluator.
 * Precedence:
 *   1. Enabled & mode !== 'off'
 *   2. Structural window-type / popup / floating-overlay guards
 *   3. Hard redline & desktop/overlay exclusions (PotPlayer 0px UI, gadgets, PiP, desktop icons)
 *   4. User exclude patterns (always beats include & built-in rules)
 *   5. User include patterns (overrides gtk-auto / compat-non-gtk)
 *   6. Undecorated XWayland frameless guard
 *   7. Mode 'all' -> GTK native -> compat-non-gtk third-party & decorated XWayland
 */
export function evaluateWindowGlassPolicy(info, cfg) {
    if (!cfg || !cfg.enabled || cfg.mode === 'off')
        return { eligible: false, reason: 'disabled', headerBandH: GTK_HEADER_BASE, headerKind: 'gtk', ssdTopInset: 0, category: 'none' };

    if (info.isOverrideRedirect || info.isBelow || info.isOnAllWorkspaces)
        return { eligible: false, reason: 'structural', headerBandH: GTK_HEADER_BASE, headerKind: 'gtk', ssdTopInset: 0, category: 'none' };

    if (!info.isNormal && !info.isDialog)
        return { eligible: false, reason: 'window-type', headerBandH: GTK_HEADER_BASE, headerKind: 'gtk', ssdTopInset: 0, category: 'none' };

    if (info.skipTaskbar && !info.isDialog)
        return { eligible: false, reason: 'skip-taskbar', headerBandH: GTK_HEADER_BASE, headerKind: 'gtk', ssdTopInset: 0, category: 'none' };

    const fields = [info.appId, info.wmClass, info.wmInst, info.title].filter(Boolean);
    const identity = fields.join(' ');

    // Guard against frameless floating popups / tool palettes masquerading as NORMAL transient windows
    // (preserve GNOME Shell ExtensionPrefsDialog which may open modal with a transient parent and close-only controls)
    if (
        info.isNormal &&
        info.hasTransientParent &&
        info.canMinimize === false &&
        info.canMaximize === false &&
        !EXTENSION_PREFS_RE.test(identity)
    )
        return { eligible: false, reason: 'floating-transient', headerBandH: GTK_HEADER_BASE, headerKind: 'gtk', ssdTopInset: 0, category: 'none' };

    // Redline exclusion: always protect PotPlayer (0px sharp-corner frameless dark UI)
    // and WGestures (ADR-0002 L9 light-flat GTK4 UI) from Aero7 glass overlays.
    if (REDLINE_EXCLUDE_RE.test(identity))
        return { eligible: false, reason: 'redline-exclude', headerBandH: GTK_HEADER_BASE, headerKind: 'gtk', ssdTopInset: 0, category: 'excluded' };

    if (DESKTOP_EXCLUDE_RE.test(identity))
        return { eligible: false, reason: 'default-exclude', headerBandH: GTK_HEADER_BASE, headerKind: 'gtk', ssdTopInset: 0, category: 'excluded' };

    if (matchesPatternList(cfg.excludeMatchers, identity, fields))
        return { eligible: false, reason: 'user-exclude', headerBandH: GTK_HEADER_BASE, headerKind: 'gtk', ssdTopInset: 0, category: 'excluded' };

    const isGtkNative = Boolean(info.appId) || GTK_ALLOW_RE.test(identity);
    const thirdPartyProfile = isGtkNative ? null : _classifyThirdPartyProfile(identity);
    const isDecoratedXWayland = Boolean(info.isX11) && info.decorated !== false;
    const isUndecoratedFrameless =
        Boolean(info.isX11) &&
        info.decorated === false &&
        !isGtkNative &&
        !(thirdPartyProfile && thirdPartyProfile.csdCapable);

    if (matchesPatternList(cfg.includeMatchers, identity, fields)) {
        const spec = _classifyHeaderBandSpec(info, identity, thirdPartyProfile, isGtkNative);
        return {
            eligible: true,
            reason: 'user-include',
            headerBandH: spec.headerBandH,
            headerKind: spec.headerKind,
            ssdTopInset: spec.ssdTopInset,
            category: isGtkNative ? 'gtk' : (thirdPartyProfile?.category || (info.isX11 ? 'xwayland' : 'custom')),
        };
    }

    if (isUndecoratedFrameless)
        return { eligible: false, reason: 'undecorated', headerBandH: GTK_HEADER_BASE, headerKind: 'gtk', ssdTopInset: 0, category: 'undecorated' };

    if (cfg.mode === 'all') {
        const spec = _classifyHeaderBandSpec(info, identity, thirdPartyProfile, isGtkNative);
        return {
            eligible: true,
            reason: 'mode-all',
            headerBandH: spec.headerBandH,
            headerKind: spec.headerKind,
            ssdTopInset: spec.ssdTopInset,
            category: isGtkNative ? 'gtk' : (thirdPartyProfile?.category || (info.isX11 ? 'xwayland' : 'other')),
        };
    }

    if (isGtkNative) {
        const spec = _classifyHeaderBandSpec(info, identity, null, true);
        return {
            eligible: true,
            reason: 'gtk-auto',
            headerBandH: spec.headerBandH,
            headerKind: spec.headerKind,
            ssdTopInset: spec.ssdTopInset,
            category: 'gtk',
        };
    }

    if (cfg.compatNonGtk && (thirdPartyProfile || isDecoratedXWayland)) {
        const spec = _classifyHeaderBandSpec(info, identity, thirdPartyProfile, false);
        return {
            eligible: true,
            reason: 'compat-non-gtk',
            headerBandH: spec.headerBandH,
            headerKind: spec.headerKind,
            ssdTopInset: spec.ssdTopInset,
            category: thirdPartyProfile?.category || 'xwayland',
        };
    }

    return { eligible: false, reason: 'not-matched', headerBandH: GTK_HEADER_BASE, headerKind: 'gtk', ssdTopInset: 0, category: 'none' };
}

/**
 * Resolve per-window monitor geometry from Mutter's monitor index with geometric fallback.
 */
export function resolveMonitorForRect(monitors, primaryMonitor, monitorIndex, rect = null) {
    const list = Array.isArray(monitors) ? monitors : [];
    const format = (mon, idx) => ({
        index: Number.isInteger(mon?.index) ? mon.index : idx,
        x: Number.isFinite(mon?.x) ? mon.x : 0,
        y: Number.isFinite(mon?.y) ? mon.y : 0,
        width: Math.max(1, Number.isFinite(mon?.width) ? mon.width : 2560),
        height: Math.max(1, Number.isFinite(mon?.height) ? mon.height : 1440),
        geometry_scale: Number.isFinite(mon?.geometry_scale) ? mon.geometry_scale : undefined,
    });

    if (Number.isInteger(monitorIndex) && monitorIndex >= 0 && monitorIndex < list.length && list[monitorIndex])
        return format(list[monitorIndex], monitorIndex);

    if (rect && list.length > 0) {
        const cx = rect.x + rect.width * 0.5;
        const cy = rect.y + rect.height * 0.5;
        for (let i = 0; i < list.length; i++) {
            const m = list[i];
            if (!m) continue;
            if (cx >= m.x && cx < m.x + m.width && cy >= m.y && cy < m.y + m.height)
                return format(m, i);
        }
        let bestIdx = -1;
        let bestArea = -1;
        for (let i = 0; i < list.length; i++) {
            const m = list[i];
            if (!m) continue;
            const ox = Math.max(0, Math.min(rect.x + rect.width, m.x + m.width) - Math.max(rect.x, m.x));
            const oy = Math.max(0, Math.min(rect.y + rect.height, m.y + m.height) - Math.max(rect.y, m.y));
            const area = ox * oy;
            if (area > bestArea) {
                bestArea = area;
                bestIdx = i;
            }
        }
        if (bestIdx >= 0)
            return format(list[bestIdx], bestIdx);
    }

    if (primaryMonitor)
        return format(primaryMonitor, primaryMonitor.index ?? 0);

    return { index: 0, x: 0, y: 0, width: 2560, height: 1440 };
}

function isResizeGrabOp(op) {
    if (op === undefined || op === null || op === Meta.GrabOp?.NONE)
        return false;
    return (
        op === Meta.GrabOp?.RESIZING_NW ||
        op === Meta.GrabOp?.RESIZING_N ||
        op === Meta.GrabOp?.RESIZING_NE ||
        op === Meta.GrabOp?.RESIZING_E ||
        op === Meta.GrabOp?.RESIZING_SE ||
        op === Meta.GrabOp?.RESIZING_S ||
        op === Meta.GrabOp?.RESIZING_SW ||
        op === Meta.GrabOp?.RESIZING_W ||
        op === Meta.GrabOp?.RESIZING_UNKNOWN ||
        op === Meta.GrabOp?.KEYBOARD_RESIZING_UNKNOWN ||
        op === Meta.GrabOp?.KEYBOARD_RESIZING_NW ||
        op === Meta.GrabOp?.KEYBOARD_RESIZING_N ||
        op === Meta.GrabOp?.KEYBOARD_RESIZING_NE ||
        op === Meta.GrabOp?.KEYBOARD_RESIZING_E ||
        op === Meta.GrabOp?.KEYBOARD_RESIZING_SE ||
        op === Meta.GrabOp?.KEYBOARD_RESIZING_S ||
        op === Meta.GrabOp?.KEYBOARD_RESIZING_SW ||
        op === Meta.GrabOp?.KEYBOARD_RESIZING_W
    );
}

function isInteractiveGrabOp(op) {
    if (op === undefined || op === null || op === Meta.GrabOp?.NONE)
        return false;
    return (
        op === Meta.GrabOp?.MOVING ||
        op === Meta.GrabOp?.MOVING_UNCONSTRAINED ||
        op === Meta.GrabOp?.KEYBOARD_MOVING ||
        isResizeGrabOp(op)
    );
}

export class AeroWindowGlassManager {
    constructor(settings) {
        this._settings = settings;
        this._entries = new Map(); // MetaWindowActor -> entry
        this._pendingIdentityWatches = new Map(); // MetaWindowActor -> late-identity watcher
        this._grabbedActors = new Set(); // actors undergoing interactive resize blur guard
        this._sizeChangingActors = new Map(); // M19-A: actors in maximize/unmaximize size-change transition
        this._closingContainers = new Set(); // M16.3: containers running close fade-out
        this._customGlassMargins = new Map(); // MetaWindow -> { top, right, bottom, left }
        this._monitorMaximizedMap = new Map(); // monitorIndex -> boolean
        this._onMaximizedStateChanged = null;
        this._signals = [];
        this._enabled = false;
        this._inOverview = false;
        this._screenLocked = false;
        this._cfgVersion = 0;
        this._cfg = null;
        this._refreshConfig();
    }

    setMaximizedChangeCallback(cb) {
        this._onMaximizedStateChanged = typeof cb === 'function' ? cb : null;
        if (this._enabled && this._onMaximizedStateChanged)
            this._notifyMaximizedMonitorStates(true);
    }

    setWindowGlassMargins(win, margins) {
        if (!win)
            return;
        if (!margins) {
            this._customGlassMargins.delete(win);
        } else {
            this._customGlassMargins.set(win, {
                top: Number(margins.top) || 0,
                right: Number(margins.right) || 0,
                bottom: Number(margins.bottom) || 0,
                left: Number(margins.left) || 0,
            });
        }
        const actor = win.get_compositor_private?.();
        const entry = actor ? this._entries.get(actor) : null;
        if (entry && !entry.destroyed) {
            entry.lastHeaderH = -1;
            entry.lastBezelW = -1;
            this._syncEntry(entry);
        }
    }

    _hasSchemaKey(key) {
        try {
            return Boolean(this._settings?.settings_schema?.has_key?.(key));
        } catch (_e) {
            return false;
        }
    }

    _getOptionalString(key, fallback = '') {
        try {
            if (this._hasSchemaKey(key))
                return this._settings.get_string(key) ?? fallback;
        } catch (_e) {
            // Optional cross-session schema key unavailable
        }
        return fallback;
    }

    _getOptionalBoolean(key, fallback = false) {
        try {
            if (this._hasSchemaKey(key))
                return Boolean(this._settings.get_boolean(key));
        } catch (_e) {
            // Optional cross-session schema key unavailable
        }
        return fallback;
    }

    _refreshConfig() {
        const tintHex = this._settings.get_string('glass-tint-color');
        const opacity = this._settings.get_double('window-glass-opacity');
        const includeRaw = this._getOptionalString(OPT_KEY_INCLUDE_PATTERNS, '');
        const excludeRaw = this._getOptionalString(OPT_KEY_EXCLUDE_PATTERNS, '');
        const compatNonGtk = this._getOptionalBoolean(OPT_KEY_COMPAT_NON_GTK, false);
        const transparent = this._getOptionalBoolean('enable-glass-transparency', true);
        const bal = computeWin7GlassBalances(tintHex, opacity, transparent, true);
        const activeRgb = bal.chroma;
        const inactiveRgb = [
            0.91 * 0.65 + activeRgb[0] * 0.35,
            0.925 * 0.65 + activeRgb[1] * 0.35,
            0.945 * 0.65 + activeRgb[2] * 0.35,
        ];
        let bezelActiveCss;
        let bezelInactiveCss;
        if (!transparent) {
            const matteBase = [0.84, 0.87, 0.91];
            const matteLuma = matteBase[0] * 0.299 + matteBase[1] * 0.587 + matteBase[2] * 0.114;
            const clamp01 = v => Math.min(1.0, Math.max(0.0, v));
            const opaqueActiveRgb = [
                clamp01(matteBase[0] * bal.blurBal + (matteLuma * bal.afterglow[0]) * bal.afterBal + activeRgb[0] * bal.colorBal + 0.039),
                clamp01(matteBase[1] * bal.blurBal + (matteLuma * bal.afterglow[1]) * bal.afterBal + activeRgb[1] * bal.colorBal + 0.041),
                clamp01(matteBase[2] * bal.blurBal + (matteLuma * bal.afterglow[2]) * bal.afterBal + activeRgb[2] * bal.colorBal + 0.040),
            ];
            const backdropFrost = [
                matteBase[0] * 0.9347 + 0.0456,
                matteBase[1] * 0.9268 + 0.0534,
                matteBase[2] * 0.9151 + 0.0651,
            ];
            const backdropAtten = 0.35;
            const attenScale = Math.min(0.96, Math.max(0.68, 1.0 - (bal.colorBal + bal.afterBal * 0.35) * backdropAtten));
            const opaqueInactiveRgb = [
                clamp01(backdropFrost[0] * attenScale + (matteLuma * bal.afterglow[0]) * (bal.afterBal * backdropAtten) + activeRgb[0] * (bal.colorBal * backdropAtten)),
                clamp01(backdropFrost[1] * attenScale + (matteLuma * bal.afterglow[1]) * (bal.afterBal * backdropAtten) + activeRgb[1] * (bal.colorBal * backdropAtten)),
                clamp01(backdropFrost[2] * attenScale + (matteLuma * bal.afterglow[2]) * (bal.afterBal * backdropAtten) + activeRgb[2] * (bal.colorBal * backdropAtten)),
            ];
            bezelActiveCss = rgbToCss(opaqueActiveRgb, 0.99);
            bezelInactiveCss = rgbToCss(opaqueInactiveRgb, 0.92);
        } else {
            bezelActiveCss = rgbToCss(activeRgb, Math.min(0.40, Math.max(0.14, opacity * 0.68 + 0.05)));
            bezelInactiveCss = rgbToCss(inactiveRgb, Math.min(0.14, Math.max(0.05, opacity * 0.24 + 0.02)));
        }
        this._cfgVersion += 1;
        this._cfg = {
            enabled: this._settings.get_boolean('enable-window-glass'),
            mode: this._settings.get_string('window-glass-mode'),
            transparent,
            blurRadius: transparent ? this._settings.get_int('window-blur-radius') : 0,
            tintHex,
            opacity,
            streakIntensity: this._settings.get_double('streak-intensity'),
            compatNonGtk,
            includeRaw,
            excludeRaw,
            includeMatchers: parsePatternList(includeRaw),
            excludeMatchers: parsePatternList(excludeRaw),
            bezelActiveCss,
            bezelInactiveCss,
        };
    }

    _isShieldLocked() {
        try {
            return Boolean(Main.screenShield?.active || Main.screenShield?.locked);
        } catch (_e) {
            return false;
        }
    }

    enable() {
        if (this._enabled)
            return;
        this._enabled = true;
        this._refreshConfig();
        this._inOverview = Boolean(Main.overview?.visible);
        this._screenLocked = this._isShieldLocked();

        const sub = (obj, sig, fn) => {
            if (!obj || typeof obj.connect !== 'function')
                return;
            try {
                const id = obj.connect(sig, fn);
                if (id)
                    this._signals.push([obj, id]);
            } catch (_e) {
                // Ignore unsupported minor Shell signal across GNOME 47-49
            }
        };

        sub(Main.layoutManager, 'monitors-changed', () => {
            this._syncAll(true);
        });
        sub(global.display, 'window-created', (_d, win) => {
            const actor = win?.get_compositor_private?.();
            if (actor)
                this._trackActor(actor);
        });
        sub(global.display, 'window-entered-monitor', (_d, _monIdx, win) => {
            const actor = win?.get_compositor_private?.();
            const entry = actor ? this._entries.get(actor) : null;
            if (entry)
                this._syncEntry(entry, true);
        });
        sub(global.window_manager, 'map', (_wm, actor) => {
            if (this._entries.has(actor))
                this._reevaluateActor(actor);
            else
                this._trackActor(actor);
        });
        sub(global.window_manager, 'destroy', (_wm, actor) => this._untrackActor(actor, true));
        sub(global.display, 'grab-op-begin', (_display, win, op) => {
            if (!win || !isInteractiveGrabOp(op))
                return;
            // Keep live Shell.BlurEffect active during BOTH drag (MOVING) and resize;
            // during interactive resize grabs, enable lightweight frame-throttling instead of popping blur off.
            if (!isResizeGrabOp(op))
                return;
            const actor = win.get_compositor_private?.();
            if (!actor)
                return;
            this._grabbedActors.add(actor);
            const entry = this._entries.get(actor);
            if (entry)
                this._syncEntry(entry, false, true);
        });
        sub(global.display, 'grab-op-end', (_display, win) => {
            const actor = win?.get_compositor_private?.();
            if (actor && this._grabbedActors.delete(actor)) {
                const entry = this._entries.get(actor);
                if (entry) {
                    this._clearResizeThrottle(entry);
                    this._syncEntry(entry, false, true);
                }
                return;
            }
            if (this._grabbedActors.size > 0) {
                const flushed = [...this._grabbedActors];
                this._grabbedActors.clear();
                for (const a of flushed) {
                    const entry = this._entries.get(a);
                    if (entry) {
                        this._clearResizeThrottle(entry);
                        this._syncEntry(entry, false, true);
                    }
                }
            }
        });
        sub(global.window_manager, 'minimize', (_wm, actor) => {
            const entry = this._entries.get(actor);
            if (entry)
                this._syncEntry(entry);
        });
        sub(global.window_manager, 'unminimize', (_wm, actor) => {
            const entry = this._entries.get(actor);
            if (entry)
                this._syncEntry(entry);
        });
        sub(global.window_manager, 'size-change', (_wm, actor, whichChange) => {
            if (!actor || actor.is_finalized?.())
                return;
            if (
                whichChange !== Meta.SizeChange.MAXIMIZE &&
                whichChange !== Meta.SizeChange.UNMAXIMIZE
            )
                return;
            this._markSizeChange(actor);
            const entry = this._entries.get(actor);
            if (entry)
                this._syncEntry(entry);
        });
        sub(global.display, 'restacked', () => this._syncAllZOrder());
        sub(global.display, 'notify::focus-window', () => this._syncAll());
        sub(global.workspace_manager, 'active-workspace-changed', () => {
            this._refreshAllWorkspaceMembership();
            this._syncAll();
        });
        sub(Main.overview, 'showing', () => {
            this._inOverview = true;
            this._syncAll();
        });
        sub(Main.overview, 'hidden', () => {
            this._inOverview = false;
            this._syncAll();
        });

        const onShieldChanged = () => {
            const locked = this._isShieldLocked();
            if (locked === this._screenLocked)
                return;
            this._screenLocked = locked;
            this._syncAll();
        };
        sub(Main.screenShield, 'active-changed', onShieldChanged);
        sub(Main.screenShield, 'locked-changed', onShieldChanged);

        if (this._cfg.enabled && this._cfg.mode !== 'off') {
            for (const actor of global.get_window_actors())
                this._trackActor(actor);
        }
    }

    _clearSizeChange(actor) {
        const tid = this._sizeChangingActors.get(actor);
        if (tid) {
            try { GLib.Source.remove(tid); } catch (_e) { /* ignore */ }
        }
        this._sizeChangingActors.delete(actor);
    }

    _clearAllSizeChanges() {
        for (const tid of this._sizeChangingActors.values()) {
            if (tid) {
                try { GLib.Source.remove(tid); } catch (_e) { /* ignore */ }
            }
        }
        this._sizeChangingActors.clear();
    }

    _markSizeChange(actor) {
        if (!actor || actor.is_finalized?.())
            return;
        this._clearSizeChange(actor);
        const tid = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 280, () => {
            this._sizeChangingActors.delete(actor);
            const entry = this._entries.get(actor);
            if (entry && !entry.destroyed)
                this._syncEntry(entry);
            return GLib.SOURCE_REMOVE;
        });
        this._sizeChangingActors.set(actor, tid);
    }

    _refreshAllWorkspaceMembership() {
        const activeWs = global.workspace_manager.get_active_workspace();
        for (const entry of this._entries.values()) {
            try {
                entry.onActiveWs = Boolean(entry.win?.located_on_workspace(activeWs));
            } catch (_e) {
                entry.onActiveWs = false;
            }
        }
    }

    updateSettings() {
        this._refreshConfig();
        if (!this._enabled)
            return;

        if (!this._cfg.enabled || this._cfg.mode === 'off') {
            this._clearAllEntries();
            return;
        }

        // Re-evaluate existing windows against updated mode / include / exclude / compat rules
        for (const actor of global.get_window_actors())
            this._reevaluateActor(actor);
        this._syncAll();
    }

    _extractWindowInfo(actor) {
        const win = actor?.meta_window;
        if (!win)
            return null;

        const type = win.get_window_type();
        const isNormal = type === Meta.WindowType.NORMAL;
        const isDialog =
            type === Meta.WindowType.DIALOG ||
            type === Meta.WindowType.MODAL_DIALOG;

        const parentWin = win.get_transient_for?.() || null;
        const ownAppId = win.get_gtk_application_id?.() || '';
        const ownWmClass = win.get_wm_class?.() || '';
        const ownWmInst = win.get_wm_class_instance?.() || '';
        const appId = ownAppId || parentWin?.get_gtk_application_id?.() || '';
        const wmClass = ownWmClass || parentWin?.get_wm_class?.() || '';
        const wmInst = ownWmInst || parentWin?.get_wm_class_instance?.() || '';
        const title = win.get_title?.() || '';

        const isX11 =
            Meta.WindowClientType?.X11 !== undefined &&
            win.get_client_type?.() === Meta.WindowClientType.X11;
        const decorated = typeof win.decorated === 'boolean' ? win.decorated : null;

        let ssdTopInset = 0;
        try {
            if (typeof win.frame_rect_to_client_rect === 'function') {
                const frameRect = win.get_frame_rect();
                const clientRect = win.frame_rect_to_client_rect(frameRect);
                if (frameRect && clientRect)
                    ssdTopInset = Math.max(0, Math.round(clientRect.y - frameRect.y));
            }
        } catch (_e) {
            ssdTopInset = 0;
        }

        return {
            isOverrideRedirect: Boolean(win.is_override_redirect?.()),
            isBelow: Boolean(win.is_below?.()),
            isOnAllWorkspaces: Boolean(win.is_on_all_workspaces?.()),
            isNormal,
            isDialog,
            skipTaskbar: Boolean(win.skip_taskbar || win.is_skip_taskbar?.()),
            hasTransientParent: Boolean(parentWin),
            canMinimize: typeof win.can_minimize === 'function' ? Boolean(win.can_minimize()) : true,
            canMaximize: typeof win.can_maximize === 'function' ? Boolean(win.can_maximize()) : true,
            isX11,
            decorated,
            appId,
            wmClass,
            wmInst,
            title,
            ownAppId,
            ownWmClass,
            ownWmInst,
            ssdTopInset,
        };
    }

    _evaluateActor(actor) {
        const info = this._extractWindowInfo(actor);
        if (!info)
            return { eligible: false, reason: 'no-window', headerBandH: GTK_HEADER_BASE, headerKind: 'gtk', ssdTopInset: 0, category: 'none' };
        return evaluateWindowGlassPolicy(info, this._cfg);
    }

    _isEligible(actor) {
        return this._evaluateActor(actor).eligible;
    }

    _clearPendingIdentityWatch(actor) {
        const watch = this._pendingIdentityWatches.get(actor);
        if (!watch)
            return;
        this._pendingIdentityWatches.delete(actor);
        if (watch.timeoutId) {
            try { GLib.Source.remove(watch.timeoutId); } catch (_e) { /* ignore */ }
            watch.timeoutId = 0;
        }
        for (const id of watch.winSignals) {
            try { watch.win?.disconnect?.(id); } catch (_e) { /* ignore */ }
        }
        for (const id of watch.actorSignals) {
            try { watch.actor?.disconnect?.(id); } catch (_e) { /* ignore */ }
        }
        watch.winSignals.length = 0;
        watch.actorSignals.length = 0;
    }

    _clearAllPendingIdentityWatches() {
        for (const actor of [...this._pendingIdentityWatches.keys()])
            this._clearPendingIdentityWatch(actor);
        this._pendingIdentityWatches.clear();
    }

    _watchPendingIdentity(actor) {
        if (!this._enabled || !actor || actor.is_finalized?.())
            return;
        if (this._entries.has(actor) || this._pendingIdentityWatches.has(actor))
            return;
        const win = actor.meta_window;
        if (!win)
            return;

        const watch = { actor, win, winSignals: [], actorSignals: [], timeoutId: 0 };
        const onIdentityChange = () => {
            this._clearPendingIdentityWatch(actor);
            if (this._enabled)
                this._reevaluateActor(actor);
        };
        const onGone = () => this._clearPendingIdentityWatch(actor);

        for (const sig of ['notify::wm-class', 'notify::gtk-application-id']) {
            try {
                const id = win.connect(sig, onIdentityChange);
                if (id)
                    watch.winSignals.push(id);
            } catch (_e) {
                // Ignore unsupported minor property signal
            }
        }
        if (watch.winSignals.length === 0)
            return;

        try {
            const id = win.connect('unmanaged', onGone);
            if (id)
                watch.winSignals.push(id);
        } catch (_e) { /* ignore */ }
        try {
            const id = actor.connect('destroy', onGone);
            if (id)
                watch.actorSignals.push(id);
        } catch (_e) { /* ignore */ }

        watch.timeoutId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, PENDING_IDENTITY_WATCH_MS, () => {
            watch.timeoutId = 0;
            this._clearPendingIdentityWatch(actor);
            return GLib.SOURCE_REMOVE;
        });

        this._pendingIdentityWatches.set(actor, watch);
    }

    _reevaluateActor(actor) {
        if (!actor || actor.is_finalized?.())
            return;
        const policy = this._evaluateActor(actor);
        const existing = this._entries.get(actor);
        if (!policy.eligible) {
            if (existing)
                this._untrackActor(actor);
            if (policy.reason === 'not-matched' || policy.reason === 'undecorated')
                this._watchPendingIdentity(actor);
            return;
        }
        this._clearPendingIdentityWatch(actor);
        if (existing) {
            if (
                existing.headerBandH !== policy.headerBandH ||
                existing.headerKind !== policy.headerKind ||
                existing.ssdTopInset !== policy.ssdTopInset
            ) {
                existing.headerBandH = policy.headerBandH;
                existing.headerKind = policy.headerKind;
                existing.ssdTopInset = policy.ssdTopInset;
                existing.lastHeaderH = -1;
            }
            this._syncEntry(existing);
        } else {
            this._trackActor(actor, policy);
        }
    }

    _createBlurEffect(radius) {
        const blurEffect = new Shell.BlurEffect({
            mode: Shell.BlurMode.BACKGROUND,
            radius,
            brightness: 1.0,
        });
        blurEffect.enabled = radius > 0;
        return blurEffect;
    }

    _clearResizeThrottle(entry) {
        if (!entry || !entry.resizeThrottleId)
            return;
        try {
            GLib.Source.remove(entry.resizeThrottleId);
        } catch (_e) {
            // Already removed
        }
        entry.resizeThrottleId = 0;
    }

    _detachStripSlot(slot, unloadAll = true) {
        if (!slot)
            return;
        const { widget, blurEffect, shader } = slot;
        if (blurEffect) {
            try {
                blurEffect.enabled = false;
                if (unloadAll && widget && !widget.is_finalized?.())
                    widget.remove_effect(blurEffect);
            } catch (_e) { /* ignore */ }
            if (unloadAll)
                slot.blurEffect = null;
        }
        if (shader) {
            try {
                shader.enabled = false;
                if (unloadAll && slot.shaderAttached && widget && !widget.is_finalized?.())
                    widget.remove_effect(shader);
            } catch (_e) { /* ignore */ }
            if (unloadAll) {
                slot.shader = null;
                slot.shaderAttached = false;
            }
        }
    }

    _syncExtendedStripGlass(entry, sideKey, widget, isExtended, hasBlur, blurRadius, shaderOpts, shouldUpdateUniforms) {
        if (!entry.stripEffects)
            entry.stripEffects = { left: null, right: null, bottom: null };
        let slot = entry.stripEffects[sideKey];
        if (!isExtended || !widget || widget.is_finalized?.()) {
            if (slot) {
                this._detachStripSlot(slot, true);
                entry.stripEffects[sideKey] = null;
            }
            return false;
        }

        if (!slot) {
            let stripShader = null;
            try {
                stripShader = new AeroWindowGlassShaderEffect({
                    tintHex: shaderOpts.tintHex,
                    opacity: shaderOpts.opacity,
                    streakIntensity: shaderOpts.streakIntensity,
                    focused: shaderOpts.focused,
                    maximized: shaderOpts.maximized,
                    hasBlur,
                    opaqueMode: !this._cfg.transparent,
                });
                stripShader.enabled = false;
            } catch (_e) {
                stripShader = null;
            }
            slot = {
                widget,
                blurEffect: null,
                shader: stripShader,
                shaderAttached: false,
            };
            entry.stripEffects[sideKey] = slot;
            widget.style = 'background-color: rgba(255, 255, 255, 0.02);';
            shouldUpdateUniforms = true;
        }

        // Strict [blur, shader] pipeline order on extended customMargins glass regions
        if (!hasBlur) {
            if (slot.blurEffect) {
                try {
                    slot.blurEffect.enabled = false;
                    widget.remove_effect(slot.blurEffect);
                } catch (_e) { /* ignore */ }
                slot.blurEffect = null;
            }
        } else if (!slot.blurEffect) {
            if (slot.shader && slot.shaderAttached) {
                try { widget.remove_effect(slot.shader); } catch (_e) { /* ignore */ }
                slot.shaderAttached = false;
            }
            slot.blurEffect = this._createBlurEffect(blurRadius);
            widget.add_effect_with_name(`aero7-win-ext-blur-${sideKey}`, slot.blurEffect);
        } else {
            if (slot.blurEffect.radius !== blurRadius)
                slot.blurEffect.radius = blurRadius;
            if (!slot.blurEffect.enabled)
                slot.blurEffect.enabled = true;
        }

        if (slot.shader) {
            if (!slot.shaderAttached) {
                widget.add_effect_with_name(`aero7-win-ext-shader-${sideKey}`, slot.shader);
                slot.shaderAttached = true;
                slot.shader.invalidateUniforms?.();
                shouldUpdateUniforms = true;
            }
            if (!slot.shader.enabled)
                slot.shader.enabled = true;
            if (shouldUpdateUniforms)
                slot.shader.updateState(shaderOpts);
        }
        return true;
    }

    _suspendEntryEffects(entry, unloadBlur) {
        const { headerLayer } = entry;
        if (unloadBlur && entry.blurEffect) {
            try {
                entry.blurEffect.enabled = false;
                if (headerLayer && !headerLayer.is_finalized?.())
                    headerLayer.remove_effect(entry.blurEffect);
            } catch (_e) {
                // Already detached
            }
            entry.blurEffect = null;
        } else if (entry.blurEffect) {
            try {
                entry.blurEffect.enabled = false;
            } catch (_e) {
                // Ignore
            }
        }

        if (entry.shader) {
            try {
                entry.shader.enabled = false;
            } catch (_e) {
                // Ignore
            }
        }

        if (entry.stripEffects) {
            for (const sideKey of ['left', 'right', 'bottom']) {
                const slot = entry.stripEffects[sideKey];
                if (!slot)
                    continue;
                if (unloadBlur && slot.blurEffect) {
                    try {
                        slot.blurEffect.enabled = false;
                        if (slot.widget && !slot.widget.is_finalized?.())
                            slot.widget.remove_effect(slot.blurEffect);
                    } catch (_e) { /* ignore */ }
                    slot.blurEffect = null;
                } else if (slot.blurEffect) {
                    try { slot.blurEffect.enabled = false; } catch (_e) { /* ignore */ }
                }
                if (slot.shader) {
                    try { slot.shader.enabled = false; } catch (_e) { /* ignore */ }
                }
            }
        }
    }

    _ensureEntryEffects(entry, hasBlur, blurRadius, suspendBlurOnly = false) {
        const { headerLayer } = entry;
        if (!headerLayer || headerLayer.is_finalized?.())
            return;

        if (!hasBlur) {
            if (entry.blurEffect) {
                try {
                    entry.blurEffect.enabled = false;
                    if (!suspendBlurOnly) {
                        headerLayer.remove_effect(entry.blurEffect);
                        entry.blurEffect = null;
                    }
                } catch (_e) {
                    if (!suspendBlurOnly)
                        entry.blurEffect = null;
                }
            }
            if (entry.shader) {
                if (!entry.shaderAttached) {
                    headerLayer.add_effect_with_name('aero7-win-glass-shader', entry.shader);
                    entry.shaderAttached = true;
                    entry.shader.invalidateUniforms?.();
                }
                entry.shader.enabled = true;
            }
            return;
        }

        // Attach Shell.BlurEffect lazily while keeping strict [blur, shader] pipeline order
        if (!entry.blurEffect) {
            if (entry.shader && entry.shaderAttached) {
                try {
                    headerLayer.remove_effect(entry.shader);
                } catch (_e) {
                    // Ignore
                }
                entry.shaderAttached = false;
            }
            entry.blurEffect = this._createBlurEffect(blurRadius);
            headerLayer.add_effect_with_name('aero7-win-blur', entry.blurEffect);
        } else {
            if (entry.blurEffect.radius !== blurRadius)
                entry.blurEffect.radius = blurRadius;
            if (!entry.blurEffect.enabled)
                entry.blurEffect.enabled = true;
        }

        if (entry.shader) {
            if (!entry.shaderAttached) {
                headerLayer.add_effect_with_name('aero7-win-glass-shader', entry.shader);
                entry.shaderAttached = true;
                entry.shader.invalidateUniforms?.();
            }
            if (!entry.shader.enabled)
                entry.shader.enabled = true;
        }
    }

    _resolveWindowMonitor(win, rect) {
        let monIdx = -1;
        try {
            if (typeof win.get_monitor === 'function')
                monIdx = win.get_monitor();
        } catch (_e) {
            monIdx = -1;
        }
        return resolveMonitorForRect(
            Main.layoutManager?.monitors,
            Main.layoutManager?.primaryMonitor,
            monIdx,
            rect
        );
    }

    _trackActor(actor, precomputedPolicy = null) {
        if (!this._enabled || !actor || actor.is_finalized?.() || this._entries.has(actor))
            return;

        const policy = precomputedPolicy || this._evaluateActor(actor);
        if (!policy.eligible) {
            if (policy.reason === 'not-matched' || policy.reason === 'undecorated')
                this._watchPendingIdentity(actor);
            return;
        }
        this._clearPendingIdentityWatch(actor);

        const win = actor.meta_window;
        const parent = actor.get_parent?.();
        if (!win || !parent)
            return;

        // Root backdrop container positioned behind MetaWindowActor (fixed child layout)
        const container = new St.Widget({
            style_class: 'aero7-win-glass-backdrop',
            layout_manager: new Clutter.FixedLayout(),
            reactive: false,
            visible: false,
            clip_to_allocation: true,
        });

        // Single fused headerbar actor: Shell.BlurEffect (lazily attached when visible) + AeroWindowGlassShaderEffect
        // Explicit top border-radius keeps Shell.BlurEffect(BACKGROUND) clipped inside Win7's 8px rounded corners
        const headerLayer = new St.Widget({
            style: 'background-color: rgba(255, 255, 255, 0.02); border-radius: 8px 8px 0 0;',
            reactive: false,
        });

        let shader = null;
        try {
            shader = new AeroWindowGlassShaderEffect({
                tintHex: this._cfg.tintHex,
                opacity: this._cfg.opacity,
                streakIntensity: this._cfg.streakIntensity,
                focused: Boolean(win.appears_focused),
                hasBlur: this._cfg.blurRadius > 0,
                opaqueMode: !this._cfg.transparent,
            });
            shader.enabled = false;
        } catch (e) {
            logError(e, '[Aero7-Glass] Window parallax shader unavailable');
        }
        container.add_child(headerLayer);

        // Zero-blur lightweight CSS bezel strips for non-maximized 10px side/bottom glass edges
        const leftStrip = new St.Widget({ reactive: false });
        const rightStrip = new St.Widget({ reactive: false });
        const bottomStrip = new St.Widget({ reactive: false });
        container.add_child(leftStrip);
        container.add_child(rightStrip);
        container.add_child(bottomStrip);

        parent.insert_child_below(container, actor);

        const activeWs = global.workspace_manager.get_active_workspace();
        let onActiveWs = true;
        try {
            onActiveWs = Boolean(win.located_on_workspace(activeWs));
        } catch (_e) {
            onActiveWs = true;
        }

        const entry = {
            actor,
            win,
            container,
            headerLayer,
            leftStrip,
            rightStrip,
            bottomStrip,
            stripEffects: { left: null, right: null, bottom: null },
            blurEffect: null,
            shader,
            shaderAttached: false,
            headerBandH: policy.headerBandH,
            headerKind: policy.headerKind || 'gtk',
            ssdTopInset: policy.ssdTopInset || 0,
            onActiveWs,
            destroyed: false,
            lastVisible: false,
            lastMaximized: null,
            lastFocused: null,
            lastBezelBg: null,
            lastCfgVersion: -1,
            lastX: NaN,
            lastY: NaN,
            lastW: -1,
            lastH: -1,
            lastHeaderH: -1,
            lastBezelW: -1,
            lastLeftBezelW: -1,
            lastRightBezelW: -1,
            lastBottomBezelH: -1,
            lastExtMask: 0,
            lastMonX: NaN,
            lastMonY: NaN,
            lastScreenW: -1,
            lastScreenH: -1,
            lastOpacity: -1,
            lastGrabbed: false,
            lastResizeSyncMs: 0,
            resizeThrottleId: 0,
            lastScaleX: 1.0,
            lastScaleY: 1.0,
            lastTransX: 0,
            lastTransY: 0,
            lastRotX: 0,
            lastPvX: 0,
            lastPvY: 0,
            winSignals: [],
            actorSignals: [],
        };

        const onUpdate = () => this._syncEntry(entry);
        for (const sig of [
            'position-changed',
            'size-changed',
            'notify::minimized',
            'notify::fullscreen',
            'notify::appears-focused',
            'notify::shaded',
            'notify::maximized-horizontally',
            'notify::maximized-vertically',
        ]) {
            try {
                entry.winSignals.push(win.connect(sig, onUpdate));
            } catch (_e) {
                // Ignore unsupported minor signal
            }
        }
        for (const sig of ['notify::wm-class', 'notify::gtk-application-id', 'notify::decorated']) {
            try {
                entry.winSignals.push(win.connect(sig, () => this._reevaluateActor(actor)));
            } catch (_e) {
                // Ignore
            }
        }
        try {
            entry.winSignals.push(win.connect('workspace-changed', () => {
                try {
                    const ws = global.workspace_manager.get_active_workspace();
                    entry.onActiveWs = Boolean(win.located_on_workspace(ws));
                } catch (_e) {
                    entry.onActiveWs = false;
                }
                this._syncEntry(entry);
            }));
        } catch (_e) {
            // Ignore
        }
        try {
            entry.winSignals.push(win.connect('unmanaged', () => this._untrackActor(actor, true)));
        } catch (_e) {
            // Ignore
        }

        for (const sig of [
            'notify::visible',
            'notify::opacity',
            'notify::scale-x',
            'notify::scale-y',
            'notify::translation-x',
            'notify::translation-y',
            'notify::rotation-angle-x',
        ]) {
            try {
                entry.actorSignals.push(actor.connect(sig, onUpdate));
            } catch (_e) {
                // Ignore
            }
        }
        entry.actorSignals.push(actor.connect('destroy', () => this._untrackActor(actor, false)));

        this._entries.set(actor, entry);
        this._syncEntry(entry);
    }

    _readPivotPoint(actor) {
        try {
            const pv = actor?.get_pivot_point?.();
            if (Array.isArray(pv) && pv.length >= 2)
                return [Number(pv[0]) || 0, Number(pv[1]) || 0];
            if (pv && typeof pv.x === 'number' && typeof pv.y === 'number')
                return [pv.x, pv.y];
        } catch (_e) {
            // Ignore
        }
        return [0.5, 0.5];
    }

    _syncEntry(entry, forceMonitorRefresh = false, bypassThrottle = false) {
        if (!entry || entry.destroyed)
            return;

        const {
            actor,
            win,
            container,
            headerLayer,
            leftStrip,
            rightStrip,
            bottomStrip,
            shader,
        } = entry;

        if (!actor || !win || !container || actor.is_finalized?.() || container.is_finalized?.()) {
            this._untrackActor(actor, false);
            return;
        }

        try {
            const isMinimized = Boolean(win.minimized);
            const isFullscreen = Boolean(win.is_fullscreen?.());
            const isShaded = Boolean(win.is_shaded?.());
            const hardSuspended =
                this._inOverview ||
                this._screenLocked ||
                !entry.onActiveWs ||
                isMinimized ||
                isFullscreen ||
                isShaded;

            // M16.3 + M19-A: Mirror mild DWM open/close/maximize/unmaximize scale transitions
            // (0.86..1.15) directly onto the glass container instead of hard-hiding it, eliminating
            // map and size-change glass flicker. Hide only during extreme transforms (minimize
            // fly-away, Overview zoom).
            const sx = actor.scale_x ?? 1.0;
            const sy = actor.scale_y ?? 1.0;
            const tx = actor.translation_x ?? 0;
            const ty = actor.translation_y ?? 0;
            const rotX = Number(actor.rotation_angle_x ?? 0);
            const isSizeChanging = this._sizeChangingActors.has(actor);
            const scaleInSyncRange =
                sx >= 0.86 && sy >= 0.86 && sx <= 1.15 && sy <= 1.15;
            const transLimit = isSizeChanging && scaleInSyncRange ? 4096 : 24;
            const extremeTransform =
                !scaleInSyncRange ||
                Math.abs(tx) > transLimit || Math.abs(ty) > transLimit;

            const shouldShow =
                !hardSuspended &&
                !extremeTransform &&
                Boolean(actor.visible) &&
                (actor.opacity ?? 255) > 8;

            if (!shouldShow) {
                const wasVis = Boolean(entry.lastVisible);
                if (entry.lastVisible || container.visible) {
                    container.hide();
                    entry.lastVisible = false;
                }
                this._suspendEntryEffects(entry, hardSuspended);
                if (wasVis)
                    this._notifyMaximizedMonitorStates(false);
                return;
            }

            const rect = win.get_frame_rect();
            if (!rect || rect.width < 48 || rect.height < 32) {
                if (entry.lastVisible || container.visible) {
                    container.hide();
                    entry.lastVisible = false;
                }
                this._suspendEntryEffects(entry, false);
                return;
            }

            const maximized = Boolean(win.maximized_horizontally && win.maximized_vertically);
            const inset = maximized ? 0 : 1;
            const bx = rect.x + inset;
            const by = rect.y + inset;
            const bw = Math.max(1, rect.width - inset * 2);
            const bh = Math.max(1, rect.height - inset * 2);
            const mon = this._resolveWindowMonitor(win, rect);
            const monX = mon.x;
            const monY = mon.y;
            const screenW = mon.width;
            const screenH = mon.height;
            const metrics = getMonitorMetrics(mon, this._settings);
            const wg = metrics.windowGlass;
            const customMargins = this._customGlassMargins.get(win) || null;
            let scaledHeaderH;
            if (customMargins && customMargins.top > 0) {
                scaledHeaderH = Math.round(customMargins.top);
            } else if (customMargins && customMargins.top < 0) {
                scaledHeaderH = bh;
            } else if (entry.headerKind === 'extended') {
                scaledHeaderH = wg.extendedHeaderHeight;
            } else if (entry.headerKind === 'classic') {
                scaledHeaderH = wg.classicHeaderHeight;
            } else if (entry.headerKind === 'gtk') {
                scaledHeaderH = wg.gtkHeaderHeight;
            } else if (entry.headerKind === 'ssd' && entry.ssdTopInset > 0) {
                scaledHeaderH = Math.max(wg.nonGtkMin, Math.min(wg.nonGtkMax, Math.round(entry.ssdTopInset)));
            } else {
                const baseH = entry.headerBandH || DEFAULT_NON_GTK_HEADER;
                scaledHeaderH = Math.max(
                    wg.nonGtkMin,
                    Math.min(wg.nonGtkMax, metrics.toStage(Math.round(baseH * metrics.density)))
                );
            }
            const headerH = Math.min(bh, scaledHeaderH);
            const bezelThickness = wg.bezelThickness || BEZEL_BASE;
            const leftBezelW = (customMargins && customMargins.left > 0) ? Math.round(customMargins.left) : bezelThickness;
            const rightBezelW = (customMargins && customMargins.right > 0) ? Math.round(customMargins.right) : bezelThickness;
            const bottomBezelH = (customMargins && customMargins.bottom > 0) ? Math.round(customMargins.bottom) : bezelThickness;
            const extLeft = !maximized && Boolean(customMargins && customMargins.left > bezelThickness);
            const extRight = !maximized && Boolean(customMargins && customMargins.right > bezelThickness);
            const extBottom = Boolean(customMargins && customMargins.bottom > bezelThickness);
            const extMask = (extLeft ? 1 : 0) | (extRight ? 2 : 0) | (extBottom ? 4 : 0);
            const contH = (maximized && !extBottom) ? headerH : bh;
            const cornerRad = maximized ? 0.0 : Math.max(7.0, Math.round(7.5 * metrics.stageScale * metrics.density));
            const focused = Boolean(win.appears_focused);
            const opacity = actor.opacity;
            const cfg = this._cfg;
            const isGrabbed = this._grabbedActors.has(actor);
            const wantBlur = cfg.blurRadius > 0;
            // Keep live Shell.BlurEffect active during interactive resize (frame-throttled below)
            const hasBlur = wantBlur;
            const suspendBlurOnly = false;

            const cfgChanged = entry.lastCfgVersion !== this._cfgVersion;
            const posChanged = bx !== entry.lastX || by !== entry.lastY;
            const sizeChanged =
                bw !== entry.lastW ||
                bh !== entry.lastH ||
                headerH !== entry.lastHeaderH ||
                bezelThickness !== entry.lastBezelW ||
                leftBezelW !== entry.lastLeftBezelW ||
                rightBezelW !== entry.lastRightBezelW ||
                bottomBezelH !== entry.lastBottomBezelH ||
                extMask !== entry.lastExtMask;
            const monChanged =
                forceMonitorRefresh ||
                monX !== entry.lastMonX ||
                monY !== entry.lastMonY ||
                screenW !== entry.lastScreenW ||
                screenH !== entry.lastScreenH;
            const maxChanged = maximized !== entry.lastMaximized;
            const focusChanged = focused !== entry.lastFocused;
            const grabChanged = isGrabbed !== entry.lastGrabbed;
            const hasTransform =
                Math.abs(sx - 1.0) > 0.0005 ||
                Math.abs(sy - 1.0) > 0.0005 ||
                Math.abs(rotX) > 0.005;
            const [pvX, pvY] = hasTransform ? this._readPivotPoint(actor) : [0, 0];
            const transformChanged =
                sx !== entry.lastScaleX ||
                sy !== entry.lastScaleY ||
                tx !== entry.lastTransX ||
                ty !== entry.lastTransY ||
                rotX !== entry.lastRotX ||
                pvX !== entry.lastPvX ||
                pvY !== entry.lastPvY;
            const becameVisible = !entry.lastVisible;
            const needsEffectRestore =
                (hasBlur && (!entry.blurEffect || !entry.blurEffect.enabled)) ||
                (shader && !entry.shaderAttached);

            if (
                !becameVisible &&
                !needsEffectRestore &&
                !posChanged &&
                !sizeChanged &&
                !monChanged &&
                !maxChanged &&
                !focusChanged &&
                !grabChanged &&
                !transformChanged &&
                !cfgChanged &&
                opacity === entry.lastOpacity
            )
                return;

            // Lightweight frame-throttling during interactive resize grabs keeps Shell.BlurEffect live without stutter
            if (
                isGrabbed &&
                !bypassThrottle &&
                !becameVisible &&
                !needsEffectRestore &&
                !cfgChanged &&
                !maxChanged &&
                !focusChanged &&
                (sizeChanged || posChanged)
            ) {
                const nowMs = GLib.get_monotonic_time() / 1000;
                const elapsed = nowMs - (entry.lastResizeSyncMs || 0);
                if (elapsed < RESIZE_SYNC_THROTTLE_MS) {
                    if (!entry.resizeThrottleId) {
                        const waitMs = Math.max(8, Math.ceil(RESIZE_SYNC_THROTTLE_MS - elapsed));
                        entry.resizeThrottleId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, waitMs, () => {
                            entry.resizeThrottleId = 0;
                            if (!entry.destroyed)
                                this._syncEntry(entry, false, true);
                            return GLib.SOURCE_REMOVE;
                        });
                    }
                    return;
                }
                entry.lastResizeSyncMs = nowMs;
                this._clearResizeThrottle(entry);
            } else if (isGrabbed) {
                entry.lastResizeSyncMs = GLib.get_monotonic_time() / 1000;
            }

            // Keep container reparented safely below actor if Mutter moved the window actor
            const actorParent = actor.get_parent?.();
            const contParent = container.get_parent?.();
            if (actorParent && contParent !== actorParent) {
                try {
                    if (contParent)
                        contParent.remove_child(container);
                    actorParent.insert_child_below(container, actor);
                } catch (_e) {
                    // Ignore transient reparent race
                }
            }

            if (posChanged || becameVisible)
                container.set_position(bx, by);
            const sideH = Math.max(0, bh - headerH);
            const lW = maximized ? 0 : Math.min(leftBezelW, Math.floor(bw / 2));
            const rW = maximized ? 0 : Math.min(rightBezelW, Math.floor(bw / 2));
            const botH = Math.min(bottomBezelH, sideH);
            const botX = extBottom ? (maximized ? 0 : lW) : lW;
            const botW = Math.max(0, bw - (maximized ? 0 : (lW + rW)));
            if (sizeChanged || maxChanged || becameVisible) {
                container.set_size(bw, contH);
                headerLayer.set_position(0, 0);
                headerLayer.set_size(bw, headerH);
                const hdrRadCss = maximized
                    ? 'border-radius: 0px;'
                    : `border-radius: ${Math.round(cornerRad)}px ${Math.round(cornerRad)}px 0px 0px;`;
                if (entry.lastHeaderRadCss !== hdrRadCss) {
                    headerLayer.style = `background-color: rgba(255, 255, 255, 0.02); ${hdrRadCss}`;
                    entry.lastHeaderRadCss = hdrRadCss;
                }

                if (!maximized && bh > headerH) {
                    leftStrip.set_position(0, headerH);
                    leftStrip.set_size(lW, sideH);
                    rightStrip.set_position(bw - rW, headerH);
                    rightStrip.set_size(rW, sideH);
                    bottomStrip.set_position(botX, bh - botH);
                    bottomStrip.set_size(botW, botH);
                    leftStrip.show();
                    rightStrip.show();
                    if (botW > 0 && botH > 0)
                        bottomStrip.show();
                    else
                        bottomStrip.hide();
                } else if (maximized && extBottom && bh > headerH && botH > 0) {
                    leftStrip.hide();
                    rightStrip.hide();
                    bottomStrip.set_position(0, bh - botH);
                    bottomStrip.set_size(bw, botH);
                    bottomStrip.show();
                } else {
                    leftStrip.hide();
                    rightStrip.hide();
                    bottomStrip.hide();
                }
            }

            const extNeedsUniform =
                posChanged || sizeChanged || monChanged || maxChanged || focusChanged || grabChanged || cfgChanged || becameVisible || needsEffectRestore;
            const sharedExtOpts = {
                tintHex: cfg.tintHex,
                opacity: cfg.opacity,
                streakIntensity: cfg.streakIntensity,
                focused,
                maximized,
                hasBlur,
                opaqueMode: !cfg.transparent,
                monX,
                monY,
                screenW,
                screenH,
                radius: 0.0,
                topOnly: false,
            };
            const leftIsBlurred = this._syncExtendedStripGlass(
                entry,
                'left',
                leftStrip,
                extLeft && bh > headerH && lW > 0,
                hasBlur,
                cfg.blurRadius,
                { ...sharedExtOpts, winX: bx, winY: by + headerH, winW: lW, winH: Math.max(1, sideH) },
                extNeedsUniform
            );
            const rightIsBlurred = this._syncExtendedStripGlass(
                entry,
                'right',
                rightStrip,
                extRight && bh > headerH && rW > 0,
                hasBlur,
                cfg.blurRadius,
                { ...sharedExtOpts, winX: bx + bw - rW, winY: by + headerH, winW: rW, winH: Math.max(1, sideH) },
                extNeedsUniform
            );
            const bottomIsBlurred = this._syncExtendedStripGlass(
                entry,
                'bottom',
                bottomStrip,
                extBottom && bh > headerH && botW > 0 && botH > 0,
                hasBlur,
                cfg.blurRadius,
                { ...sharedExtOpts, winX: bx + botX, winY: by + bh - botH, winW: Math.max(1, botW), winH: Math.max(1, botH) },
                extNeedsUniform
            );

            if (!maximized) {
                const bg = focused ? cfg.bezelActiveCss : cfg.bezelInactiveCss;
                const bezelStyleKey = `${bg}|${extMask}`;
                if (bezelStyleKey !== entry.lastBezelBg) {
                    if (!leftIsBlurred)
                        leftStrip.style = `background-color: ${bg}; border-radius: 0 0 0 6px;`;
                    if (!rightIsBlurred)
                        rightStrip.style = `background-color: ${bg}; border-radius: 0 0 6px 0;`;
                    if (!bottomIsBlurred)
                        bottomStrip.style = `background-color: ${bg};`;
                    entry.lastBezelBg = bezelStyleKey;
                }
            }

            if (transformChanged || sizeChanged || maxChanged || becameVisible) {
                if (hasTransform) {
                    const adjPvY = contH > 0 && contH !== bh ? (pvY * bh) / contH : pvY;
                    container.set_pivot_point(pvX, adjPvY);
                } else {
                    container.set_pivot_point(0, 0);
                }
                container.scale_x = sx;
                container.scale_y = sy;
                container.translation_x = tx;
                container.translation_y = ty;
                container.rotation_angle_x = rotX;
            }

            if (opacity !== entry.lastOpacity || becameVisible)
                container.opacity = opacity;

            // Lazily attach / resume headerbar blur + parallax shader in strict [blur, shader] order
            this._ensureEntryEffects(entry, hasBlur, cfg.blurRadius, suspendBlurOnly);

            if (becameVisible) {
                container.show();
                const parent = actor.get_parent?.();
                if (parent && container.get_parent?.() === parent)
                    parent.set_child_below_sibling(container, actor);
            }

            // Update fused multi-monitor screen-space parallax + SDF corner-clip shader uniforms
            if (shader && (posChanged || sizeChanged || monChanged || maxChanged || focusChanged || grabChanged || cfgChanged || becameVisible || needsEffectRestore)) {
                shader.updateState({
                    tintHex: cfg.tintHex,
                    opacity: cfg.opacity,
                    streakIntensity: cfg.streakIntensity,
                    focused,
                    maximized,
                    hasBlur,
                    opaqueMode: !cfg.transparent,
                    winX: bx,
                    winY: by,
                    winW: bw,
                    winH: headerH,
                    monX,
                    monY,
                    screenW,
                    screenH,
                    radius: cornerRad,
                    topOnly: true,
                });
            }

            entry.lastVisible = true;
            entry.lastMaximized = maximized;
            entry.lastMonIndex = mon.index;
            if (maxChanged || monChanged || becameVisible)
                this._notifyMaximizedMonitorStates(false);
            entry.lastFocused = focused;
            entry.lastGrabbed = isGrabbed;
            entry.lastScaleX = sx;
            entry.lastScaleY = sy;
            entry.lastTransX = tx;
            entry.lastTransY = ty;
            entry.lastRotX = rotX;
            entry.lastPvX = pvX;
            entry.lastPvY = pvY;
            entry.lastCfgVersion = this._cfgVersion;
            entry.lastX = bx;
            entry.lastY = by;
            entry.lastW = bw;
            entry.lastH = bh;
            entry.lastHeaderH = headerH;
            entry.lastBezelW = bezelThickness;
            entry.lastLeftBezelW = leftBezelW;
            entry.lastRightBezelW = rightBezelW;
            entry.lastBottomBezelH = bottomBezelH;
            entry.lastExtMask = extMask;
            entry.lastMonX = monX;
            entry.lastMonY = monY;
            entry.lastScreenW = screenW;
            entry.lastScreenH = screenH;
            entry.lastOpacity = opacity;
        } catch (_e) {
            try {
                container.hide();
            } catch (_e2) {
                // Already destroyed
            }
            entry.lastVisible = false;
            this._suspendEntryEffects(entry, true);
        }
    }

    _notifyMaximizedMonitorStates(force = false) {
        if (!this._onMaximizedStateChanged)
            return;
        const nextByMon = new Map();
        const monitors = Main.layoutManager?.monitors || [];
        for (let i = 0; i < monitors.length; i++)
            nextByMon.set(i, false);

        if (!this._inOverview && !this._screenLocked) {
            for (const entry of this._entries.values()) {
                if (entry.destroyed || !entry.lastVisible || !entry.lastMaximized)
                    continue;
                const idx = Number.isInteger(entry.lastMonIndex) ? entry.lastMonIndex : 0;
                nextByMon.set(idx, true);
            }
        }

        for (const [monIdx, isMax] of nextByMon.entries()) {
            const prev = this._monitorMaximizedMap.get(monIdx);
            if (force || prev !== isMax) {
                this._monitorMaximizedMap.set(monIdx, isMax);
                try {
                    this._onMaximizedStateChanged(monIdx, isMax);
                } catch (_e) {
                    // Fail-safe notification
                }
            }
        }
    }

    _syncAll(forceMonitorRefresh = false) {
        for (const entry of [...this._entries.values()])
            this._syncEntry(entry, forceMonitorRefresh);
        this._notifyMaximizedMonitorStates(forceMonitorRefresh);
    }

    _syncAllZOrder() {
        for (const entry of [...this._entries.values()]) {
            if (entry.destroyed)
                continue;
            try {
                if (entry.actor.is_finalized?.() || entry.container.is_finalized?.()) {
                    this._untrackActor(entry.actor);
                    continue;
                }
                const parent = entry.actor.get_parent?.();
                if (!parent)
                    continue;
                const contParent = entry.container.get_parent?.();
                if (contParent === parent) {
                    if (entry.actor.get_previous_sibling?.() !== entry.container)
                        parent.set_child_below_sibling(entry.container, entry.actor);
                } else {
                    if (contParent)
                        contParent.remove_child(entry.container);
                    parent.insert_child_below(entry.container, entry.actor);
                }
            } catch (_e) {
                // Ignore disposed actors
            }
        }
    }

    _destroyClosingContainer(item) {
        if (!item)
            return;
        this._closingContainers.delete(item);
        const { container, headerLayer, blurEffect, shader, stripSlots } = item;
        if (Array.isArray(stripSlots)) {
            for (const slot of stripSlots) {
                this._detachStripSlot(slot, true);
                try {
                    if (slot.widget && !slot.widget.is_finalized?.())
                        slot.widget.clear_effects?.();
                } catch (_e) { /* ignore */ }
            }
        }
        if (blurEffect) {
            try {
                blurEffect.enabled = false;
                if (headerLayer && !headerLayer.is_finalized?.())
                    headerLayer.remove_effect(blurEffect);
            } catch (_e) { /* ignore */ }
        }
        if (shader) {
            try {
                shader.enabled = false;
                if (headerLayer && !headerLayer.is_finalized?.())
                    headerLayer.remove_effect(shader);
            } catch (_e) { /* ignore */ }
        }
        try {
            if (headerLayer && !headerLayer.is_finalized?.())
                headerLayer.clear_effects?.();
        } catch (_e) { /* ignore */ }
        try {
            if (container && !container.is_finalized?.()) {
                container.remove_all_transitions?.();
                const parent = container.get_parent?.();
                if (parent)
                    parent.remove_child(container);
                container.destroy();
            }
        } catch (_e) { /* ignore */ }
    }

    _untrackActor(actor, animateClose = false) {
        this._grabbedActors.delete(actor);
        this._clearSizeChange(actor);
        this._clearPendingIdentityWatch(actor);
        const entry = this._entries.get(actor);
        if (!entry)
            return;
        this._clearResizeThrottle(entry);
        if (entry.win)
            this._customGlassMargins.delete(entry.win);
        entry.destroyed = true;
        this._entries.delete(actor);
        this._notifyMaximizedMonitorStates(false);

        for (const id of entry.winSignals) {
            try { entry.win?.disconnect?.(id); } catch (_e) { /* ignore */ }
        }
        entry.winSignals.length = 0;

        for (const id of entry.actorSignals) {
            try { entry.actor?.disconnect?.(id); } catch (_e) { /* ignore */ }
        }
        entry.actorSignals.length = 0;

        const activeStripSlots = entry.stripEffects
            ? ['left', 'right', 'bottom'].map((k) => entry.stripEffects[k]).filter(Boolean)
            : [];

        const canFadeOut =
            animateClose &&
            this._enabled &&
            entry.lastVisible &&
            !this._inOverview &&
            !this._screenLocked &&
            this._getOptionalBoolean('enable-window-animations', true) &&
            entry.container &&
            !entry.container.is_finalized?.() &&
            entry.container.visible;

        if (canFadeOut) {
            const closing = {
                container: entry.container,
                headerLayer: entry.headerLayer,
                blurEffect: entry.blurEffect,
                shader: entry.shader,
                stripSlots: activeStripSlots,
            };
            // Drop expensive live blur during the 155ms fade-out while keeping translucent glass tint synced
            if (closing.blurEffect) {
                try { closing.blurEffect.enabled = false; } catch (_e) { /* ignore */ }
            }
            if (closing.shader) {
                try { closing.shader.updateState({ hasBlur: false }); } catch (_e) { /* ignore */ }
            }
            for (const slot of activeStripSlots) {
                if (slot.blurEffect) {
                    try { slot.blurEffect.enabled = false; } catch (_e) { /* ignore */ }
                }
                if (slot.shader) {
                    try { slot.shader.updateState({ hasBlur: false }); } catch (_e) { /* ignore */ }
                }
            }
            this._closingContainers.add(closing);
            try {
                // Strictly align with aeroEffects.js close curve: pivot (0.5, 1.0), scale 0.93, rotX -7.5 deg
                const contH = entry.container.height || entry.lastH || 1;
                const pvY = entry.lastMaximized && contH > 0 && entry.lastH > contH
                    ? (1.0 * entry.lastH) / contH
                    : 1.0;
                const closePivot = new Graphene.Point({ x: 0.5, y: pvY });
                if (typeof closing.container.set_pivot_point === 'function')
                    closing.container.set_pivot_point(closePivot.x, closePivot.y);
                else
                    closing.container.pivot_point = closePivot;
                closing.container.ease({
                    scale_x: 0.93,
                    scale_y: 0.93,
                    rotation_angle_x: -7.5,
                    opacity: 0,
                    duration: 155,
                    mode: Clutter.AnimationMode.EASE_IN_CUBIC,
                    onStopped: () => this._destroyClosingContainer(closing),
                });
            } catch (_e) {
                this._destroyClosingContainer(closing);
            }
        } else {
            // Explicitly disable and detach Clutter effects before destroying the backdrop actor
            for (const slot of activeStripSlots) {
                this._detachStripSlot(slot, true);
                try {
                    if (slot.widget && !slot.widget.is_finalized?.())
                        slot.widget.clear_effects?.();
                } catch (_e) { /* ignore */ }
            }
            if (entry.blurEffect) {
                try {
                    entry.blurEffect.enabled = false;
                    if (entry.headerLayer && !entry.headerLayer.is_finalized?.())
                        entry.headerLayer.remove_effect(entry.blurEffect);
                } catch (_e) {
                    // Ignore
                }
            }
            if (entry.shader) {
                try {
                    entry.shader.enabled = false;
                    if (entry.shaderAttached && entry.headerLayer && !entry.headerLayer.is_finalized?.())
                        entry.headerLayer.remove_effect(entry.shader);
                } catch (_e) {
                    // Ignore
                }
            }
            try {
                if (entry.headerLayer && !entry.headerLayer.is_finalized?.())
                    entry.headerLayer.clear_effects?.();
            } catch (_e) {
                // Ignore
            }

            try {
                if (entry.container && !entry.container.is_finalized?.()) {
                    const parent = entry.container.get_parent?.();
                    if (parent)
                        parent.remove_child(entry.container);
                    entry.container.destroy();
                }
            } catch (_e) {
                // Already destroyed
            }
        }

        entry.stripEffects = null;
        entry.blurEffect = null;
        entry.shader = null;
        entry.shaderAttached = false;
        entry.actor = null;
        entry.win = null;
        entry.container = null;
        entry.headerLayer = null;
        entry.leftStrip = null;
        entry.rightStrip = null;
        entry.bottomStrip = null;
    }

    _clearAllEntries() {
        this._clearAllPendingIdentityWatches();
        this._clearAllSizeChanges();
        this._grabbedActors.clear();
        for (const item of [...this._closingContainers])
            this._destroyClosingContainer(item);
        this._closingContainers.clear();
        for (const actor of [...this._entries.keys()])
            this._untrackActor(actor, false);
        this._entries.clear();
        this._customGlassMargins.clear();
        this._monitorMaximizedMap.clear();
    }

    destroy() {
        this._enabled = false;
        for (const [obj, id] of this._signals) {
            try { obj?.disconnect?.(id); } catch (_e) { /* ignore */ }
        }
        this._signals.length = 0;
        this._clearAllEntries();
        this._onMaximizedStateChanged = null;
        this._inOverview = false;
        this._screenLocked = false;
    }
}

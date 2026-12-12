// Aero7 Glass - Phase 2 Real-Time Window Headerbar Frosted Blur + Screen-Space Parallax Reflections
// Binds a headerbar-scoped (48px) Mutter Shell.BlurEffect + AeroWindowGlassShaderEffect
// directly below eligible MetaWindowActors, plus lightweight CSS-only 6px side/bottom bezels
// for non-maximized windows (avoiding full-window GPU/CPU blur waste behind opaque window interiors).

import Clutter from 'gi://Clutter';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {
    AeroWindowGlassShaderEffect,
    hexToRgbNormalized,
    rgbToCss,
} from './glassShader.js';

const GTK_ALLOW_RE = /(org\.aero7\.|aero7|org\.gnome\.|nautilus|ptyxis|gnome-|gedit|evince|loupe|eog|gjs|gtk|tweaks|extensions|calculator|settings)/i;
const DESKTOP_EXCLUDE_RE = /(desktop-icons|desktopwindow|ding|nemo-desktop|conky|aero7-gadget-float|aero7-crop-overlay)/i;
const EXTENDED_HEADER_RE = /(org\.aero7\.Explorer|aero7_explorer|org\.aero7\.ControlPanel|aero7_control_panel)/i;
const HEADER_BAND_HEIGHT = 48;
const EXTENDED_HEADER_BAND_HEIGHT = 82;
const BEZEL_THICKNESS = 6;

export class AeroWindowGlassManager {
    constructor(settings) {
        this._settings = settings;
        this._entries = new Map(); // MetaWindowActor -> entry
        this._signals = [];
        this._inOverview = false;
        this._cfgVersion = 0;
        this._cfg = null;
        this._screenW = 2560;
        this._screenH = 1440;
        this._refreshConfig();
        this._refreshMonitorSize();
    }

    _refreshMonitorSize() {
        const monitor = Main.layoutManager.primaryMonitor;
        this._screenW = monitor ? Math.max(1, monitor.width) : 2560;
        this._screenH = monitor ? Math.max(1, monitor.height) : 1440;
    }

    _refreshConfig() {
        const tintHex = this._settings.get_string('glass-tint-color');
        const opacity = this._settings.get_double('window-glass-opacity');
        const rgb = hexToRgbNormalized(tintHex);
        // Blend tint toward airy Win7 crystal sapphire for focused/unfocused 6px CSS bezels
        const activeRgb = [
            0.52 * 0.56 + rgb[0] * 0.44,
            0.74 * 0.56 + rgb[1] * 0.44,
            0.94 * 0.56 + rgb[2] * 0.44,
        ];
        const inactiveRgb = [0.84, 0.90, 0.96];
        this._cfgVersion += 1;
        this._cfg = {
            enabled: this._settings.get_boolean('enable-window-glass'),
            mode: this._settings.get_string('window-glass-mode'),
            blurRadius: this._settings.get_int('window-blur-radius'),
            tintHex,
            opacity,
            streakIntensity: this._settings.get_double('streak-intensity'),
            bezelActiveCss: rgbToCss(activeRgb, Math.min(0.62, Math.max(0.24, opacity + 0.14))),
            bezelInactiveCss: rgbToCss(inactiveRgb, Math.min(0.56, Math.max(0.22, opacity + 0.10))),
        };
    }

    enable() {
        this._refreshConfig();
        this._refreshMonitorSize();
        const sub = (obj, sig, fn) => {
            if (!obj) return;
            const id = obj.connect(sig, fn);
            this._signals.push([obj, id]);
        };

        sub(Main.layoutManager, 'monitors-changed', () => {
            this._refreshMonitorSize();
            this._syncAll();
        });
        sub(global.display, 'window-created', (_d, win) => {
            const actor = win.get_compositor_private();
            if (actor)
                this._trackActor(actor);
        });
        sub(global.window_manager, 'map', (_wm, actor) => this._trackActor(actor));
        sub(global.window_manager, 'destroy', (_wm, actor) => this._untrackActor(actor));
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

        for (const actor of global.get_window_actors())
            this._trackActor(actor);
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
        if (!this._cfg.enabled || this._cfg.mode === 'off') {
            this._clearAllEntries();
            return;
        }

        // Re-evaluate existing windows
        for (const actor of global.get_window_actors()) {
            if (this._isEligible(actor))
                this._trackActor(actor);
            else
                this._untrackActor(actor);
        }
        this._syncAll();
    }

    _isEligible(actor) {
        if (!this._cfg.enabled || this._cfg.mode === 'off')
            return false;

        const win = actor?.meta_window;
        if (!win)
            return false;
        if (win.is_override_redirect?.() || win.is_below?.() || win.is_on_all_workspaces?.())
            return false;

        const type = win.get_window_type();
        const isDialog =
            type === Meta.WindowType.DIALOG ||
            type === Meta.WindowType.MODAL_DIALOG;
        if (type !== Meta.WindowType.NORMAL && !isDialog)
            return false;

        // Allow transient/modal dialogs even when Mutter marks them skip_taskbar,
        // while keeping skip_taskbar NORMAL utility/overlay windows excluded.
        if (win.skip_taskbar && !isDialog)
            return false;

        const parentWin = win.get_transient_for?.() || null;
        const appId = win.get_gtk_application_id?.() || parentWin?.get_gtk_application_id?.() || '';
        const wmClass = win.get_wm_class?.() || parentWin?.get_wm_class?.() || '';
        const wmInst = win.get_wm_class_instance?.() || parentWin?.get_wm_class_instance?.() || '';
        const title = win.get_title?.() || '';
        const identity = `${appId} ${wmClass} ${wmInst} ${title}`;
        if (DESKTOP_EXCLUDE_RE.test(identity))
            return false;

        if (this._cfg.mode === 'all')
            return true;

        // 'gtk-auto': native GTK3/GTK4/GNOME apps (and their child dialogs) whose translucent headerbar CSS matches seamlessly
        return Boolean(appId) || GTK_ALLOW_RE.test(identity);
    }

    _trackActor(actor) {
        if (!actor || this._entries.has(actor))
            return;
        if (!this._isEligible(actor))
            return;

        const win = actor.meta_window;
        const parent = actor.get_parent();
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

        // Single fused 48px headerbar actor: Shell.BlurEffect + AeroWindowGlassShaderEffect
        // (eliminates separate AeroCornerClipEffect FBO & sheenLayer actor)
        const blurRadius = this._cfg.blurRadius;
        const headerLayer = new St.Widget({
            style: 'background-color: rgba(255, 255, 255, 0.02);',
            reactive: false,
        });
        const blurEffect = new Shell.BlurEffect({
            mode: Shell.BlurMode.BACKGROUND,
            radius: blurRadius,
            brightness: 0.94,
        });
        blurEffect.enabled = blurRadius > 0;
        headerLayer.add_effect_with_name('aero7-win-blur', blurEffect);

        let shader = null;
        try {
            shader = new AeroWindowGlassShaderEffect({
                tintHex: this._cfg.tintHex,
                opacity: this._cfg.opacity,
                streakIntensity: this._cfg.streakIntensity,
                focused: win.appears_focused,
                hasBlur: blurRadius > 0,
            });
            headerLayer.add_effect_with_name('aero7-win-glass-shader', shader);
        } catch (e) {
            logError(e, '[Aero7-Glass] Window parallax shader unavailable');
        }
        container.add_child(headerLayer);

        // Zero-blur lightweight CSS bezel strips for non-maximized 6px side/bottom glass edges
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

        const winAppId = win.get_gtk_application_id?.() || '';
        const winWmClass = win.get_wm_class?.() || '';
        const winWmInst = win.get_wm_class_instance?.() || '';
        const isExtendedHeader =
            win.get_window_type() === Meta.WindowType.NORMAL &&
            EXTENDED_HEADER_RE.test(`${winAppId} ${winWmClass} ${winWmInst}`);
        const headerBandH = isExtendedHeader ? EXTENDED_HEADER_BAND_HEIGHT : HEADER_BAND_HEIGHT;

        const entry = {
            actor,
            win,
            container,
            headerLayer,
            leftStrip,
            rightStrip,
            bottomStrip,
            blurEffect,
            shader,
            headerBandH,
            onActiveWs,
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
            lastScreenW: -1,
            lastScreenH: -1,
            lastOpacity: -1,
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
        ]) {
            try {
                entry.winSignals.push(win.connect(sig, onUpdate));
            } catch (_e) {
                // Ignore unsupported minor signal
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
        for (const sig of ['notify::visible', 'notify::opacity', 'notify::scale-x', 'notify::scale-y']) {
            try {
                entry.actorSignals.push(actor.connect(sig, onUpdate));
            } catch (_e) {
                // Ignore
            }
        }
        entry.actorSignals.push(actor.connect('destroy', () => this._untrackActor(actor)));

        this._entries.set(actor, entry);
        this._syncEntry(entry);
    }

    _syncEntry(entry) {
        const {
            actor,
            win,
            container,
            headerLayer,
            leftStrip,
            rightStrip,
            bottomStrip,
            blurEffect,
            shader,
        } = entry;
        if (!actor || !win || !container)
            return;

        try {
            const animatingScale = Math.abs((actor.scale_x ?? 1.0) - 1.0) > 0.015 ||
                Math.abs((actor.scale_y ?? 1.0) - 1.0) > 0.015;
            const shouldShow =
                !this._inOverview &&
                !animatingScale &&
                entry.onActiveWs &&
                actor.visible &&
                !win.minimized &&
                !win.is_fullscreen() &&
                actor.opacity > 16;

            if (!shouldShow) {
                if (entry.lastVisible) {
                    container.hide();
                    entry.lastVisible = false;
                }
                return;
            }

            const rect = win.get_frame_rect();
            if (rect.width < 40 || rect.height < 24) {
                if (entry.lastVisible) {
                    container.hide();
                    entry.lastVisible = false;
                }
                return;
            }

            const maximized = Boolean(win.is_maximized?.() || win.maximized_horizontally || win.maximized_vertically);
            const inset = maximized ? 0 : 1;
            const bx = rect.x + inset;
            const by = rect.y + inset;
            const bw = Math.max(1, rect.width - inset * 2);
            const bh = Math.max(1, rect.height - inset * 2);
            const headerH = Math.min(bh, entry.headerBandH || HEADER_BAND_HEIGHT);
            const contH = maximized ? headerH : bh;
            const cornerRad = maximized ? 0.0 : 7.0;
            const focused = Boolean(win.appears_focused);
            const opacity = actor.opacity;
            const cfg = this._cfg;
            const screenW = this._screenW;
            const screenH = this._screenH;

            const cfgChanged = entry.lastCfgVersion !== this._cfgVersion;
            const posChanged = bx !== entry.lastX || by !== entry.lastY;
            const sizeChanged = bw !== entry.lastW || bh !== entry.lastH || headerH !== entry.lastHeaderH;
            const screenChanged = screenW !== entry.lastScreenW || screenH !== entry.lastScreenH;
            const maxChanged = maximized !== entry.lastMaximized;
            const focusChanged = focused !== entry.lastFocused;
            const becameVisible = !entry.lastVisible;

            if (!becameVisible && !posChanged && !sizeChanged && !screenChanged && !maxChanged && !focusChanged && !cfgChanged && opacity === entry.lastOpacity)
                return;

            if (posChanged || becameVisible)
                container.set_position(bx, by);
            if (sizeChanged || maxChanged || becameVisible) {
                container.set_size(bw, contH);
                headerLayer.set_position(0, 0);
                headerLayer.set_size(bw, headerH);

                if (!maximized && bh > headerH) {
                    const sideH = bh - headerH;
                    const sideW = Math.min(BEZEL_THICKNESS, Math.floor(bw / 2));
                    const botH = Math.min(BEZEL_THICKNESS, sideH);
                    const botW = Math.max(0, bw - sideW * 2);
                    leftStrip.set_position(0, headerH);
                    leftStrip.set_size(sideW, sideH);
                    rightStrip.set_position(bw - sideW, headerH);
                    rightStrip.set_size(sideW, sideH);
                    bottomStrip.set_position(sideW, bh - botH);
                    bottomStrip.set_size(botW, botH);
                    leftStrip.show();
                    rightStrip.show();
                    if (botW > 0)
                        bottomStrip.show();
                    else
                        bottomStrip.hide();
                } else {
                    leftStrip.hide();
                    rightStrip.hide();
                    bottomStrip.hide();
                }
            }

            if (!maximized) {
                const bg = focused ? cfg.bezelActiveCss : cfg.bezelInactiveCss;
                if (bg !== entry.lastBezelBg) {
                    leftStrip.style = `background-color: ${bg}; border-radius: 0 0 0 6px;`;
                    rightStrip.style = `background-color: ${bg}; border-radius: 0 0 6px 0;`;
                    bottomStrip.style = `background-color: ${bg};`;
                    entry.lastBezelBg = bg;
                }
            }

            if (opacity !== entry.lastOpacity || becameVisible)
                container.opacity = opacity;

            if (becameVisible) {
                container.show();
                const parent = actor.get_parent();
                if (parent && container.get_parent() === parent)
                    parent.set_child_below_sibling(container, actor);
            }

            // Update headerbar-only real-time blur radius
            const hasBlur = cfg.blurRadius > 0;
            if (cfgChanged || becameVisible) {
                blurEffect.radius = cfg.blurRadius;
                blurEffect.enabled = hasBlur;
            }

            // Update fused screen-space parallax + SDF corner-clip shader uniforms
            if (shader && (posChanged || sizeChanged || screenChanged || maxChanged || focusChanged || cfgChanged || becameVisible)) {
                shader.updateState({
                    tintHex: cfg.tintHex,
                    opacity: cfg.opacity,
                    streakIntensity: cfg.streakIntensity,
                    focused,
                    hasBlur,
                    winX: bx,
                    winY: by,
                    winW: bw,
                    winH: headerH,
                    screenW,
                    screenH,
                    radius: cornerRad,
                    topOnly: true,
                });
            }

            entry.lastVisible = true;
            entry.lastMaximized = maximized;
            entry.lastFocused = focused;
            entry.lastCfgVersion = this._cfgVersion;
            entry.lastX = bx;
            entry.lastY = by;
            entry.lastW = bw;
            entry.lastH = bh;
            entry.lastHeaderH = headerH;
            entry.lastScreenW = screenW;
            entry.lastScreenH = screenH;
            entry.lastOpacity = opacity;
        } catch (_e) {
            container.hide();
            entry.lastVisible = false;
        }
    }

    _syncAll() {
        for (const entry of this._entries.values())
            this._syncEntry(entry);
    }

    _syncAllZOrder() {
        for (const entry of this._entries.values()) {
            try {
                const parent = entry.actor.get_parent();
                if (parent && entry.container.get_parent() === parent)
                    parent.set_child_below_sibling(entry.container, entry.actor);
            } catch (_e) {
                // Ignore disposed actors
            }
        }
    }

    _untrackActor(actor) {
        const entry = this._entries.get(actor);
        if (!entry)
            return;
        this._entries.delete(actor);

        for (const id of entry.winSignals) {
            try { entry.win.disconnect(id); } catch (_e) { /* ignore */ }
        }
        for (const id of entry.actorSignals) {
            try { entry.actor.disconnect(id); } catch (_e) { /* ignore */ }
        }
        try {
            entry.container.destroy();
        } catch (_e) {
            // Already destroyed
        }
    }

    _clearAllEntries() {
        for (const actor of [...this._entries.keys()])
            this._untrackActor(actor);
    }

    destroy() {
        for (const [obj, id] of this._signals) {
            try { obj.disconnect(id); } catch (_e) { /* ignore */ }
        }
        this._signals = [];
        this._clearAllEntries();
    }
}

// Aero7 Glass - Bottom 40px Translucent Superbar (v0.2 Ultra)
// Features: Real-time frosted blur + GLSL diagonal streaks, 3-state Start Orb, Quick Launch Flip 3D,
// Hot-Track icon-color radial glow, right-click Jump Lists, live Aero Peek thumbnails,
// live Cairo Aero Glass Analog Clock + Monthly Calendar flyout, and Show Desktop glass strip.

import Cairo from 'gi://cairo';
import Clutter from 'gi://Clutter';
import GdkPixbuf from 'gi://GdkPixbuf';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Mtk from 'gi://Mtk';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as AppFavorites from 'resource:///org/gnome/shell/ui/appFavorites.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import { AeroActionCenterFlyout, launchControlPanel } from './actionCenterFlyout.js';
import {
    getAllMonitors,
    getMonitorMetrics,
    getMultiMonitorTaskbarMode,
} from './displayMetrics.js';
import { createGlassBackdrop, getAppHotTrackRgb } from './glassShader.js';
import { AeroNetworkFlyout, launchNetworkAndSharingCenter } from './networkFlyout.js';
import { extractIconDominantRgb } from './shared/iconDominantColor.js';
import { AeroClockFlyout } from './shared/taskbarClockFlyout.js';
import {
    AeroTaskbarMenuHost,
    isWindowSystemMenuOpen,
    openWindowSystemMenu,
} from './shared/taskbarJumpList.js';
import { AeroLauncherEntryWatcher } from './shared/taskbarLauncherEntry.js';
import {
    AeroBatteryTray,
    AeroHiddenIconsFlyout,
    AeroInputMethodTray,
    createSniIconActor,
} from './trayExtrasFlyout.js';
import { computeBatterySpriteFrameIndex } from './shared/trayPowerIme.js';
import { AeroVolumeFlyout } from './volumeFlyout.js';
import {
    formatTaskbarDate,
    getThemeLang,
    t,
} from './i18n.js';

const VALID_COMBINE_MODES = new Set(['always', 'when-full', 'never']);
const WIN7_TASKBAR_HOVER_DELAY_MS = 380;
const WIN7_SHOW_DESKTOP_PEEK_DELAY_MS = 500;
const WIN7_FLASH_PULSE_CYCLES = 5;
const WIN7_FLASH_HALF_CYCLE_MS = 500;
const WIN7_FLASH_FRAME_MS = 40;

export class AeroTaskbar {
    constructor(settings, extensionPath, startMenu, peekManager, flip3d) {
        this._settings = settings;
        this._extensionPath = extensionPath;
        this._startMenu = startMenu;
        this._peekManager = peekManager;
        this._flip3d = flip3d;

        this._bar = null;
        this._content = null;
        this._glassBackdrop = null;
        this._panelVisSignalId = 0;
        this._startBtn = null;
        this._startIcon = null;
        this._startOrbCtrl = null;
        this._flipBtn = null;
        this._flipIcon = null;
        this._flipSep = null;
        this._windowBridge = null;
        this._taskListBox = null;
        this._tray = null;
        this._clockBox = null;
        this._clockTimeLabel = null;
        this._clockDateLabel = null;
        this._chevronBtn = null;
        this._chevronIcon = null;
        this._pinnedSniBox = null;
        this._imeBtn = null;
        this._imeLabel = null;
        this._actionBtn = null;
        this._actionIcon = null;
        this._actionBadge = null;
        this._batteryBtn = null;
        this._batteryIcon = null;
        this._netBtn = null;
        this._netIcon = null;
        this._volBtn = null;
        this._volIcon = null;
        this._showDesktopBtn = null;
        this._showDesktopCanvas = null;
        this._showDesktopPeekTimer = 0;
        this._desktopShown = false;
        this._minimizedByShowDesktop = [];

        this._clockTimerId = 0;
        this._clockIsFast = false;
        this._lastTimeText = '';
        this._launcherWatcher = null;
        this._balloonManager = null;
        this._edgeTrigger = null;
        this._autoHideTimerId = 0;
        this._autoHidden = false;
        this._barChromeAffectsStruts = null;
        this._barResizeDragging = false;
        this._winTNavActive = false;
        this._winTStageEventId = 0;
        this._winTFocusInPeek = false;
        this._winTFocusedBtn = null;
        this._lastDateText = '';
        this._hotTrackEnabled = true;
        this._taskOrderIds = [];
        this._taskBtnMap = new Map();
        this._taskBarH = 0;
        this._primaryMetricsSig = '';
        this._taskbarMode = 'primary-only';
        this._combineMode = 'always';
        this._showTaskbarFlip3d = false;
        this._lastPeekApp = null;
        this._lastPeekKey = null;
        this._peekHoverTimerId = 0;
        this._monitorMaximizedStates = new Map();
        this._secondaryBars = [];
        this._startMenuOpen = false;
        this._startMenuMonitorIndex = -1;
        this._refreshTimerId = 0;
        this._geomIdleId = 0;
        this._staticBackdropTimerId = 0;
        this._dragActive = false;
        this._destroyed = false;
        this._signals = [];

        this._clockFlyout = null;
        this._taskbarMenus = null;
        this._volumeFlyout = null;
        this._networkFlyout = null;
        this._actionCenterFlyout = null;
        this._hiddenIconsFlyout = null;
        this._batteryTray = null;
        this._inputMethodTray = null;

        this._panelWasVisible = true;
        this._appSystem = Shell.AppSystem.get_default();
        this._winTracker = Shell.WindowTracker.get_default();
        this._assets = this._loadAssets();
    }

    _measureOrbAsset(path, isPng) {
        if (!isPng) {
            // Open-source start-orb-*.svg (64x64 viewBox, r=29.0 outer ring -> 91.5% visual fill)
            return { fillRatio: 0.915, offsetXNorm: 0.0, offsetYNorm: 0.0, isPng: false };
        }
        // Fallback metrics calibrated from Win7 explorer.exe #6804 (106x106 canvas, 65.5px orb ring)
        const fallback = { fillRatio: 65.5 / 106.0, offsetXNorm: -0.0047, offsetYNorm: 2.2 / 106.0, isPng: true };
        try {
            const pb = GdkPixbuf.Pixbuf.new_from_file(path);
            if (!pb || !pb.get_has_alpha())
                return fallback;
            const w = pb.get_width();
            const h = pb.get_height();
            const nch = pb.get_n_channels();
            const rs = pb.get_rowstride();
            if (w < 16 || h < 16 || nch < 4)
                return fallback;
            const bytes = pb.read_pixel_bytes();
            const px = bytes ? bytes.toArray() : null;
            if (!px || px.length < rs * (h - 1) + w * nch)
                return fallback;

            let minX = w;
            let maxX = -1;
            let minY = h;
            let maxY = -1;
            for (let y = 0; y < h; y++) {
                const rowOff = y * rs;
                for (let x = 0; x < w; x++) {
                    if (px[rowOff + x * nch + 3] >= 72) {
                        if (x < minX) minX = x;
                        if (x > maxX) maxX = x;
                        if (y < minY) minY = y;
                        if (y > maxY) maxY = y;
                    }
                }
            }
            if (maxX <= minX || maxY <= minY)
                return fallback;
            const diamX = maxX - minX + 1;
            const diamY = maxY - minY + 1;
            const visibleDiam = (diamX + diamY) * 0.5;
            const fillRatio = Math.max(0.45, Math.min(0.98, visibleDiam / Math.max(w, h)));
            const offsetXNorm = ((minX + maxX) * 0.5 - (w - 1) * 0.5) / w;
            const offsetYNorm = ((minY + maxY) * 0.5 - (h - 1) * 0.5) / h;
            return { fillRatio, offsetXNorm, offsetYNorm, isPng: true };
        } catch (_e) {
            return fallback;
        }
    }

    _loadAssets() {
        const resolvePath = (name) => {
            const path = `${this._extensionPath}/assets/${name}`;
            const file = Gio.File.new_for_path(path);
            return file.query_exists(null) ? { path, icon: new Gio.FileIcon({ file }) } : null;
        };
        const load = (name) => resolvePath(name)?.icon || null;
        const loadPreferPng = (stem) => load(`${stem}@2x.png`) || load(`${stem}.png`) || load(`${stem}.svg`);
        const orbNormalPng = resolvePath('start-orb-normal.png');
        const orbNormalSvg = resolvePath('start-orb-normal.svg');
        const orbPrimary = orbNormalPng || orbNormalSvg;
        const orbMeta = orbPrimary
            ? this._measureOrbAsset(orbPrimary.path, Boolean(orbNormalPng))
            : { fillRatio: 0.915, offsetXNorm: 0.0, offsetYNorm: 0.0, isPng: false };
        const trayVolStates = {
            muted: load('tray-vol-muted.png'),
            0: load('tray-vol-0.png'),
            1: load('tray-vol-1.png'),
            2: load('tray-vol-2.png'),
            3: load('tray-vol-3.png'),
            err: load('tray-vol-err.png'),
        };
        const trayNetStates = {
            wired: load('tray-net-wired.png'),
            wiredWarn: load('tray-net-wired-warn.png'),
            wifi0: load('tray-net-wifi-0.png'),
            wifi1: load('tray-net-wifi-1.png'),
            wifi2: load('tray-net-wifi-2.png'),
            wifi3: load('tray-net-wifi-3.png'),
            wifi4: load('tray-net-wifi-4.png'),
            wifiWarn: load('tray-net-wifi-warn.png'),
            wifiOffline: load('tray-net-wifi-offline.png'),
            offline: load('tray-net-offline.png'),
            warn: load('tray-net-warn.png'),
        };
        const trayBatStates = [];
        for (let i = 0; i <= 42; i++) {
            const idxStr = String(i).padStart(2, '0');
            trayBatStates.push(load(`tray-bat-${idxStr}.png`));
        }
        const trayAcStates = {
            ok: load('tray-ac-ok.png'),
            err: load('tray-ac-err.png'),
            warn: load('tray-ac-warn.png'),
            snooze: load('tray-ac-snooze.png'),
        };
        return {
            orbNormal: orbPrimary?.icon || null,
            orbHover: load('start-orb-hover.png') || load('start-orb-hover.svg'),
            orbActive: load('start-orb-active.png') || load('start-orb-active.svg'),
            orbMeta,
            flip3d: loadPreferPng('flip3d-icon'),
            trayChevron: loadPreferPng('tray-chevron-up'),
            trayActionCenter: trayAcStates.ok || loadPreferPng('tray-action-center'),
            trayNetwork: trayNetStates.wired || loadPreferPng('tray-network'),
            trayVolume: trayVolStates[3] || loadPreferPng('tray-volume'),
            trayVolStates,
            trayNetStates,
            trayBatStates,
            trayAcStates,
        };
    }

    _isGlassTransparent() {
        try {
            return this._settings.get_boolean('enable-glass-transparency');
        } catch (_e) {
            return true;
        }
    }

    _computeStartOrbLayout(metrics) {
        const barH = Math.max(34, metrics.taskbarHeight || 50);
        // 50px taskbar -> slotW 62px (center x = 31px), visible crystal sphere 45.5px (~45-46px)
        const slotW = Math.round(barH * 1.24);
        const targetDiam = barH * 0.91;
        const orbMeta = this._assets.orbMeta || { fillRatio: 0.915, offsetXNorm: 0.0, offsetYNorm: 0.0, isPng: false };
        const drawStagePx = Math.max(24, Math.round(targetDiam / orbMeta.fillRatio));
        const themeScale = Math.max(1, metrics.themeScale || 1);
        const iconSize = Math.max(16, Math.round(drawStagePx / themeScale));
        const iconX = Math.round((slotW - drawStagePx) * 0.5 - orbMeta.offsetXNorm * drawStagePx);
        const iconY = Math.round((barH - drawStagePx) * 0.5 - orbMeta.offsetYNorm * drawStagePx);
        const glowW = Math.round(barH * 1.72);
        const glowH = barH;
        const glowX = Math.round((slotW - glowW) * 0.5);
        return {
            slotW,
            barH,
            targetDiam,
            drawStagePx,
            iconSize,
            iconX,
            iconY,
            glowW,
            glowH,
            glowX,
            isPng: Boolean(orbMeta.isPng),
        };
    }

    _paintStartOrbGlow(area, state) {
        const [w, h] = area.get_surface_size();
        if (w < 8 || h < 8)
            return;
        const cr = area.get_context();
        cr.setOperator(Cairo.Operator.CLEAR);
        cr.paint();
        cr.setOperator(Cairo.Operator.OVER);

        const isActive = Boolean(state.active || state.pressed);
        const isHover = Boolean(state.hover);
        const isPng = Boolean(state.isPng);

        if (!isActive && !isHover && isPng) {
            cr.$dispose();
            return;
        }

        const cx = w * 0.5;
        const cy = h * 0.5;
        const rSphere = h * 0.455;

        // Clip cleanly below the taskbar's crisp 2px top bezel and at monitor left edge (multi-monitor safe)
        const leftClip = Math.max(0, state.leftClip || 0);
        cr.save();
        cr.rectangle(leftClip, 2, Math.max(1, w - leftClip), Math.max(1, h - 2));
        cr.clip();

        if (isActive || isHover) {
            const outerR = Math.min(w * 0.48, rSphere * (isActive ? 1.66 : 1.72));
            const innerR = rSphere * 0.42;
            const halo = new Cairo.RadialGradient(cx, cy, innerR, cx, cy, outerR);
            if (isActive) {
                const peak = isPng ? 0.34 : 0.50;
                halo.addColorStopRGBA(0.00, 0.56, 0.93, 1.0, peak);
                halo.addColorStopRGBA(0.45, 0.24, 0.78, 1.0, peak * 0.54);
                halo.addColorStopRGBA(0.78, 0.12, 0.58, 0.96, peak * 0.16);
                halo.addColorStopRGBA(1.00, 0.08, 0.46, 0.92, 0.0);
            } else {
                const peak = isPng ? 0.40 : 0.58;
                halo.addColorStopRGBA(0.00, 0.68, 0.96, 1.0, peak);
                halo.addColorStopRGBA(0.44, 0.30, 0.84, 1.0, peak * 0.54);
                halo.addColorStopRGBA(0.78, 0.14, 0.62, 0.98, peak * 0.16);
                halo.addColorStopRGBA(1.00, 0.10, 0.48, 0.92, 0.0);
            }
            cr.setSource(halo);
            cr.arc(cx, cy, outerR, 0, Math.PI * 2);
            cr.fill();

            // Soft cyan bottom-rim spill characteristic of Win7 Start Orb hover/open
            const spillR = rSphere * 1.12;
            const spill = new Cairo.RadialGradient(cx, cy + rSphere * 0.68, 1.0, cx, cy + rSphere * 0.68, spillR);
            const spillPeak = isActive ? (isPng ? 0.22 : 0.34) : (isPng ? 0.26 : 0.40);
            spill.addColorStopRGBA(0.00, 0.52, 0.96, 1.0, spillPeak);
            spill.addColorStopRGBA(0.55, 0.22, 0.80, 1.0, spillPeak * 0.35);
            spill.addColorStopRGBA(1.00, 0.10, 0.56, 0.95, 0.0);
            cr.setSource(spill);
            cr.rectangle(0, 2, w, Math.max(1, h - 2));
            cr.fill();
        } else if (!isPng) {
            // Subtle ambient bottom aqua reflection kiss for open-source SVG resting state
            const restR = rSphere * 0.92;
            const rest = new Cairo.RadialGradient(cx, cy + rSphere * 0.72, 1.0, cx, cy + rSphere * 0.72, restR);
            rest.addColorStopRGBA(0.0, 0.34, 0.88, 1.0, 0.14);
            rest.addColorStopRGBA(1.0, 0.12, 0.60, 0.95, 0.0);
            cr.setSource(rest);
            cr.rectangle(0, 2, w, Math.max(1, h - 2));
            cr.fill();
        }

        cr.restore();
        cr.$dispose();
    }

    _createStartOrbControl(metrics, getMonitorIndexFn, getTargetMonitorFn) {
        const lay = this._computeStartOrbLayout(metrics);
        const state = {
            hover: false,
            pressed: false,
            active: false,
            alive: true,
            isPng: lay.isPng,
            leftClip: Math.max(0, -lay.glowX),
        };

        const stage = new St.Widget({
            style_class: 'aero7-start-orb-stage',
            width: lay.slotW,
            height: lay.barH,
            clip_to_allocation: false,
            reactive: false,
        });

        const glowCanvas = new St.DrawingArea({
            style_class: 'aero7-start-orb-glow',
            x: lay.glowX,
            y: 0,
            width: lay.glowW,
            height: lay.glowH,
            reactive: false,
        });
        glowCanvas.connect('destroy', () => {
            state.alive = false;
        });
        glowCanvas.connect('repaint', (area) => {
            if (state.alive && !this._destroyed)
                this._paintStartOrbGlow(area, state);
        });

        const icon = new St.Icon({
            icon_size: lay.iconSize,
            style_class: 'aero7-start-orb-icon',
            x: lay.iconX,
            y: lay.iconY,
            width: lay.drawStagePx,
            height: lay.drawStagePx,
            reactive: false,
        });
        if (this._assets.orbNormal)
            icon.gicon = this._assets.orbNormal;
        else
            icon.icon_name = 'start-here-symbolic';

        stage.add_child(glowCanvas);
        stage.add_child(icon);

        const btn = new St.Button({
            style_class: 'aero7-start-orb-btn',
            child: stage,
            width: lay.slotW,
            height: lay.barH,
            x_expand: false,
            y_expand: false,
            y_align: Clutter.ActorAlign.CENTER,
            clip_to_allocation: false,
            track_hover: true,
        });

        const syncVisual = () => {
            if (!state.alive || this._destroyed || !glowCanvas || glowCanvas.is_finalized?.())
                return;
            const monIdx = getMonitorIndexFn();
            const isOpenHere = this._startMenuOpen && this._startMenuMonitorIndex === monIdx;
            state.active = isOpenHere;
            if (isOpenHere)
                btn.add_style_pseudo_class('checked');
            else
                btn.remove_style_pseudo_class('checked');

            if (isOpenHere || state.pressed) {
                if (this._assets.orbActive)
                    icon.gicon = this._assets.orbActive;
            } else if (state.hover) {
                if (this._assets.orbHover)
                    icon.gicon = this._assets.orbHover;
            } else if (this._assets.orbNormal) {
                icon.gicon = this._assets.orbNormal;
            }
            // Authentic Windows 7 Start Orb stays rock-steady on press/click (0px vertical shift)
            icon.translation_y = 0;
            if (state.alive && glowCanvas.get_parent?.())
                glowCanvas.queue_repaint();
        };

        const updateLayout = (nextMetrics) => {
            if (!state.alive || this._destroyed || !glowCanvas || glowCanvas.is_finalized?.())
                return;
            const nextLay = this._computeStartOrbLayout(nextMetrics);
            state.isPng = nextLay.isPng;
            state.leftClip = Math.max(0, -nextLay.glowX);
            btn.set_size(nextLay.slotW, nextLay.barH);
            stage.set_size(nextLay.slotW, nextLay.barH);
            glowCanvas.set_position(nextLay.glowX, 0);
            glowCanvas.set_size(nextLay.glowW, nextLay.glowH);
            icon.icon_size = nextLay.iconSize;
            icon.set_size(nextLay.drawStagePx, nextLay.drawStagePx);
            icon.set_position(nextLay.iconX, nextLay.iconY);
            if (state.alive && glowCanvas.get_parent?.())
                glowCanvas.queue_repaint();
        };

        btn.connect('destroy', () => {
            state.alive = false;
        });
        btn.connect('enter-event', () => {
            state.hover = true;
            syncVisual();
            return Clutter.EVENT_PROPAGATE;
        });
        btn.connect('leave-event', () => {
            state.hover = false;
            state.pressed = false;
            syncVisual();
            return Clutter.EVENT_PROPAGATE;
        });
        btn.connect('button-press-event', (_actor, event) => {
            if (event.get_button() === 1) {
                state.pressed = true;
                syncVisual();
            }
            return Clutter.EVENT_PROPAGATE;
        });
        btn.connect('button-release-event', () => {
            state.pressed = false;
            syncVisual();
            return Clutter.EVENT_PROPAGATE;
        });
        btn.connect('clicked', () => {
            state.pressed = false;
            this._closeFlyout();
            this._peekManager.hideThumbnailsImmediate();
            this._startMenu.toggle(getTargetMonitorFn());
        });

        return { btn, stage, icon, glowCanvas, state, updateLayout, syncVisual };
    }

    enable() {
        this._hotTrackEnabled = this._settings.get_boolean('enable-hot-track-glow');
        this._combineMode = this._getCombineMode();
        this._showTaskbarFlip3d = this._getShowFlip3dButton();
        this._panelWasVisible = Main.layoutManager.panelBox.visible;
        this._suppressTopPanel();
        this._panelVisSignalId = Main.layoutManager.panelBox.connect('notify::visible', () => {
            if (!this._destroyed && Main.layoutManager.panelBox.visible)
                this._suppressTopPanel();
        });

        this._clockFlyout = new AeroClockFlyout(this._settings, {
            onBeforeOpen: () => {
                this._startMenu.close();
                this._closeAllFlyoutsExcept('clock');
            },
            onOpenChanged: () => {
                if (!this._destroyed)
                    this._scheduleClockTick();
            },
        });
        this._taskbarMenus = new AeroTaskbarMenuHost(this._settings, {
            onBeforeOpen: () => {
                this._startMenu.close();
                this._closeAllFlyoutsExcept('menus');
            },
            getCombineMode: () => this._getCombineMode(),
            onLaunchTaskManager: () => this._launchTaskManager(),
            onToggleShowDesktop: () => this._toggleShowDesktop(),
        });
        this._volumeFlyout = new AeroVolumeFlyout(this._settings, {
            onBeforeOpen: () => {
                this._startMenu.close();
                this._closeAllFlyoutsExcept('volume');
            },
            onStateChanged: (state) => this._updateVolumeTrayState(state),
        });
        this._networkFlyout = new AeroNetworkFlyout(this._settings, {
            onBeforeOpen: () => {
                this._startMenu.close();
                this._closeAllFlyoutsExcept('network');
            },
            onStateChanged: (state) => this._updateNetworkTrayState(state),
        });
        this._actionCenterFlyout = new AeroActionCenterFlyout(this._settings, {
            onBeforeOpen: () => {
                this._startMenu.close();
                this._closeAllFlyoutsExcept('actionCenter');
            },
            onStateChanged: (state) => this._updateActionCenterTrayState(state),
        });
        this._hiddenIconsFlyout = new AeroHiddenIconsFlyout(this._settings, {
            onBeforeOpen: () => {
                this._startMenu.close();
                this._closeAllFlyoutsExcept('hiddenIcons');
            },
            onSniChanged: (summary) => this._updatePinnedSniTray(summary),
        });
        this._batteryTray = new AeroBatteryTray(this._settings, {
            onBeforeOpen: () => {
                this._startMenu.close();
                this._closeAllFlyoutsExcept('battery');
            },
            onStateChanged: (state) => this._updateBatteryTrayState(state),
        });
        this._inputMethodTray = new AeroInputMethodTray(this._settings, {
            onBeforeOpen: () => {
                this._startMenu.close();
                this._closeAllFlyoutsExcept('ime');
            },
            onStateChanged: (state) => this._updateInputMethodTrayState(state),
        });
        if (this._balloonManager)
            this._actionCenterFlyout?.setBalloonManager?.(this._balloonManager);

        this._launcherWatcher = new AeroLauncherEntryWatcher((appId) => {
            this._onLauncherEntryChanged(appId);
        });
        this._launcherWatcher.enable();

        this._buildBar();
        this._syncSecondaryBars();
        this._updateActionCenterTrayState(this._actionCenterFlyout.getStateSummary());
        this._updateBatteryTrayState(this._batteryTray.state);
        this._updateInputMethodTrayState(this._inputMethodTray.getStateSummary());
        this._updatePinnedSniTray(this._hiddenIconsFlyout.getSniStateSummary());
        this._volumeFlyout.syncInitialState();
        this._networkFlyout.syncInitialState();
        this._connectSignals();
        this._refreshTasks();
        this._updateClock();
        this._scheduleClockTick();
    }

    _suppressTopPanel() {
        try {
            Main.layoutManager.panelBox.hide();
            Main.layoutManager.panelBox.height = 0;
            Main.layoutManager.panelBox.opacity = 0;
            Main.layoutManager.panelBox.set_scale(0, 0);
        } catch (_e) {
            // Ignore
        }
    }

    _t(key, vars = null) {
        return t(getThemeLang(this._settings), key, vars);
    }

    _getCombineMode() {
        try {
            const mode = this._settings.get_string('taskbar-combine-mode');
            if (VALID_COMBINE_MODES.has(mode))
                return mode;
        } catch (_e) {
            // Fallback to default Win7 Superbar combine mode
        }
        return 'always';
    }

    _getShowFlip3dButton() {
        try {
            return this._settings.get_boolean('show-taskbar-flip3d-button');
        } catch (_e) {
            return false;
        }
    }

    _paintShowDesktopCanvas(area, isHover) {
        const cr = area.get_context();
        const [w, h] = area.get_surface_size();
        cr.setOperator(Cairo.Operator.CLEAR);
        cr.paint();
        cr.setOperator(Cairo.Operator.OVER);

        // Authentic Win7 sleek dark-crystal Show Desktop strip with subtle glass horizon
        const body = new Cairo.LinearGradient(0, 0, 0, h);
        if (isHover) {
            body.addColorStopRGBA(0.0, 0.88, 0.97, 1.0, 0.62);
            body.addColorStopRGBA(0.47, 0.56, 0.84, 1.0, 0.36);
            body.addColorStopRGBA(0.51, 0.34, 0.68, 0.96, 0.32);
            body.addColorStopRGBA(1.0, 0.48, 0.82, 1.0, 0.44);
        } else {
            body.addColorStopRGBA(0.0, 1.0, 1.0, 1.0, 0.14);
            body.addColorStopRGBA(0.46, 0.85, 0.94, 1.0, 0.04);
            body.addColorStopRGBA(0.50, 0.01, 0.05, 0.12, 0.22);
            body.addColorStopRGBA(1.0, 0.20, 0.44, 0.66, 0.10);
        }
        cr.setSource(body);
        cr.rectangle(1, 1, Math.max(0, w - 1), Math.max(0, h - 1));
        cr.fill();

        // Outer 1px etched dark glass seam on left edge
        cr.setSourceRGBA(0.0, 0.03, 0.09, 0.72);
        cr.setLineWidth(1.0);
        cr.moveTo(0.5, 0);
        cr.lineTo(0.5, h);
        cr.stroke();

        // Subtle 1px inner glass specular line (delicate at rest, crisp on hover)
        cr.setSourceRGBA(1.0, 1.0, 1.0, isHover ? 0.86 : 0.28);
        cr.setLineWidth(1.0);
        cr.rectangle(1.5, 1.5, Math.max(0, w - 3), Math.max(0, h - 3));
        cr.stroke();

        cr.$dispose();
    }

    _getTaskbarPosition() {
        try {
            return this._settings.get_string('taskbar-position') === 'top' ? 'top' : 'bottom';
        } catch (_e) {
            return 'bottom';
        }
    }

    _isSmallIconsMode() {
        try {
            return this._settings.get_boolean('taskbar-small-icons');
        } catch (_e) {
            return false;
        }
    }

    _isTaskbarAutoHide() {
        try {
            return this._settings.get_boolean('taskbar-auto-hide');
        } catch (_e) {
            return false;
        }
    }

    _isTaskbarLocked() {
        try {
            return this._settings.get_boolean('taskbar-locked');
        } catch (_e) {
            return true;
        }
    }

    _getTaskbarRows() {
        try {
            return Math.max(1, Math.min(3, this._settings.get_int('taskbar-rows')));
        } catch (_e) {
            return 1;
        }
    }

    _computeEffectiveBarLayout(monitor, metrics) {
        const baseH = metrics.taskbarHeight || 50;
        const rowH = this._isSmallIconsMode() ? Math.max(30, Math.round(baseH * 0.78)) : baseH;
        const rows = this._getTaskbarRows();
        const barH = rowH * rows;
        const pos = this._getTaskbarPosition();
        const monX = monitor ? monitor.x : 0;
        const monY = monitor ? monitor.y : 0;
        const monW = monitor ? monitor.width : 1920;
        const monH = monitor ? monitor.height : 1080;
        const barY = pos === 'top' ? monY : (monY + monH - barH);
        return { barX: monX, barY, barW: monW, barH, rowH, rows, position: pos };
    }

    _hasUrgentWindow() {
        try {
            if (this._taskBtnMap) {
                for (const btn of this._taskBtnMap.values()) {
                    if (btn?._aeroIsUrgent?.())
                        return true;
                }
            }
            const actors = global.get_window_actors?.() || [];
            for (const actor of actors) {
                const win = actor?.meta_window;
                if (!win)
                    continue;
                if (win.urgent || win.demands_attention)
                    return true;
            }
        } catch (_e) {
            // Ignore urgent probe error
        }
        return false;
    }

    _shouldPinAutoHiddenBar() {
        return Boolean(
            this._startMenuOpen ||
            this._winTNavActive ||
            this._hasUrgentWindow() ||
            this._peekManager?.isPopupVisible ||
            this._taskbarMenus?.isOpen ||
            isWindowSystemMenuOpen() ||
            this._clockFlyout?.isOpen ||
            this._volumeFlyout?.isOpen ||
            this._networkFlyout?.isOpen ||
            this._actionCenterFlyout?.isOpen ||
            this._hiddenIconsFlyout?.isOpen
        );
    }

    _applyBarChromeStruts(bar, affectsStruts) {
        if (!bar || bar.is_finalized?.())
            return;
        try {
            Main.layoutManager.removeChrome(bar);
        } catch (_e) {
            // Bar may not be registered yet
        }
        try {
            Main.layoutManager.addChrome(bar, {
                affectsStruts: Boolean(affectsStruts),
                affectsInputRegion: true,
                trackFullscreen: true,
            });
        } catch (_e) {
            // Ignore chrome re-registration failure
        }
    }

    _syncAutoHideChrome(monitor, layout) {
        if (!this._bar || !monitor)
            return;
        const autoHide = this._isTaskbarAutoHide();
        const wantStruts = !autoHide;
        if (this._barChromeAffectsStruts !== wantStruts) {
            this._applyBarChromeStruts(this._bar, wantStruts);
            for (const sec of this._secondaryBars) {
                if (sec?.bar)
                    this._applyBarChromeStruts(sec.bar, wantStruts);
            }
            this._barChromeAffectsStruts = wantStruts;
        }
        if (this._autoHideTimerId) {
            GLib.Source.remove(this._autoHideTimerId);
            this._autoHideTimerId = 0;
        }
        if (this._edgeTrigger) {
            try { Main.layoutManager.removeChrome(this._edgeTrigger); } catch (_e) { /* ignore */ }
            try { this._edgeTrigger.destroy(); } catch (_e) { /* ignore */ }
            this._edgeTrigger = null;
        }
        if (!autoHide) {
            this._autoHidden = false;
            this._bar.translation_y = 0;
            this._bar.opacity = 255;
            return;
        }
        const sensorY = layout.position === 'top' ? monitor.y : (monitor.y + monitor.height - 2);
        const sensor = new St.Widget({
            style_class: 'aero7-taskbar-edge-trigger',
            x: monitor.x,
            y: sensorY,
            width: monitor.width,
            height: 2,
            reactive: true,
        });
        sensor.connect('enter-event', () => {
            this._revealAutoHiddenBar();
            return Clutter.EVENT_PROPAGATE;
        });
        Main.layoutManager.addChrome(sensor, { affectsStruts: false, trackFullscreen: true });
        this._edgeTrigger = sensor;
        if (this._shouldPinAutoHiddenBar())
            this._revealAutoHiddenBar();
        else
            this._scheduleAutoHideBar(450);
    }

    _revealAutoHiddenBar() {
        if (this._autoHideTimerId) {
            GLib.Source.remove(this._autoHideTimerId);
            this._autoHideTimerId = 0;
        }
        if (!this._bar || !this._autoHidden)
            return;
        this._autoHidden = false;
        this._bar.ease({
            translation_y: 0,
            opacity: 255,
            duration: 160,
            mode: Clutter.AnimationMode.EASE_OUT_CUBIC,
        });
    }

    _scheduleAutoHideBar(delayMs = 550) {
        if (this._destroyed || !this._isTaskbarAutoHide() || !this._bar)
            return;
        if (this._shouldPinAutoHiddenBar()) {
            this._revealAutoHiddenBar();
            return;
        }
        if (this._autoHideTimerId) {
            GLib.Source.remove(this._autoHideTimerId);
            this._autoHideTimerId = 0;
        }
        this._autoHideTimerId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, delayMs, () => {
            this._autoHideTimerId = 0;
            if (this._destroyed || !this._bar || !this._isTaskbarAutoHide() || this._shouldPinAutoHiddenBar()) {
                if (this._shouldPinAutoHiddenBar())
                    this._revealAutoHiddenBar();
                return GLib.SOURCE_REMOVE;
            }
            const pos = this._getTaskbarPosition();
            const offset = pos === 'top' ? -(this._bar.height - 2) : (this._bar.height - 2);
            this._autoHidden = true;
            this._bar.ease({
                translation_y: offset,
                opacity: 10,
                duration: 210,
                mode: Clutter.AnimationMode.EASE_IN_CUBIC,
            });
            return GLib.SOURCE_REMOVE;
        });
    }

    _onUrgencyChanged() {
        if (this._destroyed)
            return;
        if (this._taskBtnMap) {
            for (const btn of this._taskBtnMap.values()) {
                try { btn?._aeroSyncLauncherState?.(); } catch (_e) { /* ignore */ }
            }
        }
        for (const sec of this._secondaryBars) {
            if (!sec?.taskBtnMap)
                continue;
            for (const btn of sec.taskBtnMap.values()) {
                try { btn?._aeroSyncLauncherState?.(); } catch (_e) { /* ignore */ }
            }
        }
        if (this._isTaskbarAutoHide()) {
            if (this._shouldPinAutoHiddenBar())
                this._revealAutoHiddenBar();
            else
                this._scheduleAutoHideBar(550);
        }
    }

    _onLauncherEntryChanged(_appId) {
        if (this._destroyed || !this._taskBtnMap)
            return;
        this._onUrgencyChanged();
    }

    setBalloonManager(mgr) {
        this._balloonManager = mgr || null;
        this._actionCenterFlyout?.setBalloonManager?.(this._balloonManager);
    }

    setWindowBridge(bridge) {
        this._windowBridge = bridge || null;
        this._scheduleRefresh?.();
    }

    setMonitorMaximizedState(monitorIndex, isMaximized) {
        if (this._destroyed)
            return;
        const idx = Number.isInteger(monitorIndex)
            ? monitorIndex
            : (Main.layoutManager.primaryMonitor?.index ?? 0);
        const flag = Boolean(isMaximized);
        if (this._monitorMaximizedStates.get(idx) === flag)
            return;
        this._monitorMaximizedStates.set(idx, flag);

        const primaryIdx = Main.layoutManager.primaryMonitor?.index ?? 0;
        if (idx === primaryIdx && this._glassBackdrop)
            this._glassBackdrop.updateGlass({ maximized: flag });

        for (const sec of this._secondaryBars) {
            if (sec.monitorIndex === idx && sec.glassBackdrop)
                sec.glassBackdrop.updateGlass({ maximized: flag });
        }
    }

    _syncMaximizedBackdropStates() {
        if (this._destroyed)
            return;
        const maxByMon = new Map();
        const monitors = getAllMonitors();
        for (const mon of monitors) {
            if (mon && Number.isInteger(mon.index))
                maxByMon.set(mon.index, false);
        }
        try {
            const ws = global.workspace_manager?.get_active_workspace?.();
            if (ws && !Main.overview?.visible) {
                for (const win of ws.list_windows()) {
                    if (!win || win.minimized || win.skip_taskbar || win.is_below?.() || win.is_fullscreen?.())
                        continue;
                    const wType = win.get_window_type?.();
                    if (wType !== Meta.WindowType.NORMAL && wType !== Meta.WindowType.DIALOG)
                        continue;
                    if (win.maximized_horizontally && win.maximized_vertically) {
                        const monIdx = typeof win.get_monitor === 'function' ? win.get_monitor() : 0;
                        if (monIdx >= 0)
                            maxByMon.set(monIdx, true);
                    }
                }
            }
        } catch (_e) {
            // Keep existing maximized state if workspace query fails
        }
        for (const [monIdx, isMax] of maxByMon.entries())
            this.setMonitorMaximizedState(monIdx, isMax);
    }

    _cancelPeekHoverTimer() {
        if (this._peekHoverTimerId) {
            try {
                GLib.Source.remove(this._peekHoverTimerId);
            } catch (_e) { /* ignore */ }
            this._peekHoverTimerId = 0;
        }
    }

    _isWindowHiddenFromTaskbar(win) {
        return Boolean(!win || win.skip_taskbar || this._windowBridge?.isWindowHiddenFromTaskbar?.(win));
    }

    getActionCenterAnchor() {
        return this._actionBtn || this._tray || this._bar || null;
    }

    _reorderFavoriteApp(draggedAppId, targetIndex) {
        try {
            const favsObj = AppFavorites.getAppFavorites();
            const ids = favsObj.getFavorites().map(a => a.get_id());
            const fromIdx = ids.indexOf(draggedAppId);
            if (fromIdx < 0)
                return false;
            const clamped = Math.max(0, Math.min(ids.length - 1, targetIndex));
            if (clamped === fromIdx)
                return false;
            ids.splice(fromIdx, 1);
            ids.splice(clamped, 0, draggedAppId);
            const shellSettings = new Gio.Settings({ schema_id: 'org.gnome.shell' });
            shellSettings.set_strv('favorite-apps', ids);
            this._scheduleRefresh();
            return true;
        } catch (_e) {
            return false;
        }
    }

    updateSettings() {
        this._hotTrackEnabled = this._settings.get_boolean('enable-hot-track-glow');
        const prevMode = this._taskbarMode;
        const nextMode = getMultiMonitorTaskbarMode(this._settings);
        const prevCombine = this._combineMode;
        const nextCombine = this._getCombineMode();
        this._combineMode = nextCombine;
        const prevShowFlip = this._showTaskbarFlip3d;
        const nextShowFlip = this._getShowFlip3dButton();
        this._showTaskbarFlip3d = nextShowFlip;
        const monitor = Main.layoutManager.primaryMonitor;
        const metrics = getMonitorMetrics(monitor, this._settings);
        const layout = this._computeEffectiveBarLayout(monitor, metrics);
        const h = layout.barH;

        if (this._bar && monitor) {
            this._bar.set_size(layout.barW, h);
            this._bar.set_position(layout.barX, layout.barY);
            if (this._glassBackdrop?.actor)
                this._glassBackdrop.actor.set_size(layout.barW, h);
            if (this._content)
                this._content.set_size(layout.barW, h);
            this._syncAutoHideChrome(monitor, layout);
            if (this._startOrbCtrl)
                this._startOrbCtrl.updateLayout(metrics);
            else if (this._startIcon)
                this._startIcon.icon_size = metrics.startOrbSize;
            if (this._flipIcon)
                this._flipIcon.icon_size = metrics.flip3dIconSize;
            if (this._flipBtn)
                this._flipBtn.visible = nextShowFlip;
            if (this._flipSep)
                this._flipSep.visible = nextShowFlip;
            if (this._clockBox) {
                if (metrics.isDense2k)
                    this._clockBox.add_style_class_name('aero7-clock-box-125');
                else
                    this._clockBox.remove_style_class_name('aero7-clock-box-125');
            }
            if (this._chevronIcon)
                this._chevronIcon.icon_size = metrics.trayChevronSize;
            if (this._actionIcon)
                this._actionIcon.icon_size = metrics.trayIconSize;
            if (this._batteryIcon)
                this._batteryIcon.icon_size = metrics.trayIconSize;
            if (this._netIcon)
                this._netIcon.icon_size = metrics.trayIconSize;
            if (this._volIcon)
                this._volIcon.icon_size = metrics.trayIconSize;
            if (this._showDesktopBtn)
                this._showDesktopBtn.set_size(metrics.showDesktopWidth, h);
            if (this._showDesktopCanvas) {
                this._showDesktopCanvas.set_size(metrics.showDesktopWidth, h);
                this._showDesktopCanvas.queue_repaint();
            }
        }
        if (this._glassBackdrop) {
            this._glassBackdrop.updateGlass({
                tintHex: this._settings.get_string('glass-tint-color'),
                opacity: this._settings.get_double('glass-opacity'),
                blurRadius: this._settings.get_int('blur-radius'),
                streakIntensity: this._settings.get_double('streak-intensity'),
                transparent: this._isGlassTransparent(),
            });
        }

        const prevPrimarySig = this._primaryMetricsSig;
        this._syncSecondaryBars();

        if (metrics.signature !== prevPrimarySig || nextMode !== prevMode || nextCombine !== prevCombine || nextShowFlip !== prevShowFlip || h !== this._taskBarH)
            this._scheduleRefresh();

        this._lastTimeText = '';
        this._lastDateText = '';
        this._updateClock();
        this._scheduleStaticBackdropSync();
        this._clockFlyout?.updateSettings();
        this._taskbarMenus?.updateSettings();
        this._volumeFlyout?.updateSettings();
        this._networkFlyout?.updateSettings();
        this._actionCenterFlyout?.updateSettings();
        this._hiddenIconsFlyout?.updateSettings();
        this._batteryTray?.updateSettings();
        this._inputMethodTray?.updateSettings();
        if (this._hiddenIconsFlyout)
            this._updatePinnedSniTray(this._hiddenIconsFlyout.getSniStateSummary());
    }

    setStartMenuOpenState(isOpen, monitorIndex = null) {
        if (isOpen)
            this._closeFlyout();
        const primaryIdx = Main.layoutManager.primaryMonitor?.index ?? 0;
        const targetIdx = Number.isInteger(monitorIndex) ? monitorIndex : primaryIdx;
        this._startMenuOpen = Boolean(isOpen);
        this._startMenuMonitorIndex = isOpen ? targetIdx : -1;

        this._startOrbCtrl?.syncVisual();
        for (const sec of this._secondaryBars)
            sec.startOrbCtrl?.syncVisual();
        if (this._isTaskbarAutoHide()) {
            if (this._startMenuOpen)
                this._revealAutoHiddenBar();
            else
                this._scheduleAutoHideBar(450);
        }
        this._scheduleStaticBackdropSync();
    }

    // M16.5: Static desktop pre-blurred wallpaper backdrop sync.
    // On a clean desktop (no visible non-minimized windows near the taskbar band and no active
    // drag / Overview), switches taskbar blur from per-frame BACKGROUND readback to a cached
    // ACTOR-blurred Clutter.Clone of the desktop wallpaper; switches back to live blur instantly
    // the moment any window overlaps the bar or starts being dragged.
    _resolveWallpaperSpecForMonitor(monitor, barH) {
        if (!monitor)
            return null;
        try {
            const bgGroup = Main.layoutManager?._backgroundGroup;
            if (!bgGroup || bgGroup.is_finalized?.())
                return null;
            const isTop = this._getTaskbarPosition() === 'top';
            const barRelY = isTop ? 0 : Math.max(0, monitor.height - barH);
            if (Number.isInteger(monitor.index)) {
                const monBg = bgGroup.get_child_at_index?.(monitor.index);
                if (monBg && !monBg.is_finalized?.()) {
                    const [mw, mh] = monBg.get_size();
                    if (mw > 0 && mh > 0) {
                        return {
                            source: monBg,
                            offsetX: 0,
                            offsetY: -barRelY,
                            sourceWidth: monitor.width,
                            sourceHeight: monitor.height,
                            barWidth: monitor.width,
                            barHeight: barH,
                        };
                    }
                }
            }
            const [gw, gh] = bgGroup.get_size();
            if (gw > 0 && gh > 0) {
                return {
                    source: bgGroup,
                    offsetX: -monitor.x,
                    offsetY: -(monitor.y + barRelY),
                    sourceWidth: gw,
                    sourceHeight: gh,
                    barWidth: monitor.width,
                    barHeight: barH,
                };
            }
        } catch (_e) {
            // Fall back to live Shell.BlurEffect(BACKGROUND)
        }
        return null;
    }

    _hasWindowOverlappingMonitorBar(monitor, barH) {
        if (!monitor || this._dragActive || this._startMenuOpen || Main.overview?.visible)
            return true;
        try {
            const ws = global.workspace_manager?.get_active_workspace?.();
            if (!ws)
                return true;
            const isTop = this._getTaskbarPosition() === 'top';
            const barTop = monitor.y + monitor.height - barH - 8;
            const barBottom = monitor.y + barH + 8;
            const monLeft = monitor.x;
            const monRight = monitor.x + monitor.width;
            for (const win of ws.list_windows()) {
                if (!win || win.minimized || win.skip_taskbar || win.is_below?.())
                    continue;
                const wType = win.get_window_type?.();
                if (wType !== Meta.WindowType.NORMAL && wType !== Meta.WindowType.DIALOG)
                    continue;
                if (win.is_fullscreen?.())
                    return true;
                const fr = win.get_frame_rect?.();
                if (!fr || fr.width <= 0 || fr.height <= 0)
                    continue;
                const horizOverlap = fr.x < monRight && (fr.x + fr.width) > monLeft;
                if (horizOverlap && (isTop ? fr.y <= barBottom : (fr.y + fr.height) >= barTop))
                    return true;
            }
            return false;
        } catch (_e) {
            return true;
        }
    }

    _syncStaticBackdrops() {
        if (this._destroyed)
            return;
        this._syncMaximizedBackdropStates();
        const canStatic = this._isGlassTransparent() && this._settings.get_int('blur-radius') > 0;
        const primary = Main.layoutManager.primaryMonitor;
        if (this._glassBackdrop && primary) {
            const h = this._taskBarH || getMonitorMetrics(primary, this._settings).taskbarHeight;
            if (canStatic && !this._hasWindowOverlappingMonitorBar(primary, h)) {
                const spec = this._resolveWallpaperSpecForMonitor(primary, h);
                this._glassBackdrop.setStaticWallpaperMode?.(Boolean(spec), spec);
            } else {
                this._glassBackdrop.setStaticWallpaperMode?.(false);
            }
        }
        const monitors = getAllMonitors();
        for (const sec of this._secondaryBars) {
            if (!sec.glassBackdrop)
                continue;
            const mon = monitors.find(m => m && m.index === sec.monitorIndex);
            if (!mon)
                continue;
            const h = getMonitorMetrics(mon, this._settings).taskbarHeight;
            if (canStatic && !this._hasWindowOverlappingMonitorBar(mon, h)) {
                const spec = this._resolveWallpaperSpecForMonitor(mon, h);
                sec.glassBackdrop.setStaticWallpaperMode?.(Boolean(spec), spec);
            } else {
                sec.glassBackdrop.setStaticWallpaperMode?.(false);
            }
        }
    }

    _scheduleStaticBackdropSync() {
        if (this._destroyed)
            return;
        if (this._staticBackdropTimerId) {
            GLib.Source.remove(this._staticBackdropTimerId);
            this._staticBackdropTimerId = 0;
        }
        this._staticBackdropTimerId = GLib.timeout_add(GLib.PRIORITY_DEFAULT_IDLE, 80, () => {
            this._staticBackdropTimerId = 0;
            if (!this._destroyed)
                this._syncStaticBackdrops();
            return GLib.SOURCE_REMOVE;
        });
    }

    _buildBar() {
        const monitor = Main.layoutManager.primaryMonitor;
        const metrics = getMonitorMetrics(monitor, this._settings);
        const layout = this._computeEffectiveBarLayout(monitor, metrics);
        const barH = layout.barH;
        const barW = layout.barW;

        this._bar = new St.Widget({
            style_class: 'aero7-taskbar-root',
            layout_manager: new Clutter.BinLayout(),
            x: layout.barX,
            y: layout.barY,
            width: barW,
            height: barH,
            reactive: true,
        });
        this._bar.connect('enter-event', () => {
            this._revealAutoHiddenBar();
            return Clutter.EVENT_PROPAGATE;
        });
        this._bar.connect('leave-event', () => {
            this._scheduleAutoHideBar(550);
            return Clutter.EVENT_PROPAGATE;
        });
        this._bar.connect('button-press-event', (_actor, event) => {
            if (event.get_button() !== 1 || this._isTaskbarLocked())
                return Clutter.EVENT_PROPAGATE;
            const [, sy] = event.get_coords();
            const [, by] = this._bar.get_transformed_position();
            const pos = this._getTaskbarPosition();
            const nearEdge = pos === 'top' ? Math.abs(sy - (by + this._bar.height)) <= 6 : Math.abs(sy - by) <= 6;
            if (!nearEdge)
                return Clutter.EVENT_PROPAGATE;
            this._barResizeDragging = true;
            this._barResizeStartY = sy;
            this._barResizeStartRows = this._getTaskbarRows();
            return Clutter.EVENT_STOP;
        });
        this._bar.connect('motion-event', (_actor, event) => {
            if (!this._barResizeDragging)
                return Clutter.EVENT_PROPAGATE;
            const [, sy] = event.get_coords();
            const pos = this._getTaskbarPosition();
            const dy = pos === 'top' ? (sy - this._barResizeStartY) : (this._barResizeStartY - sy);
            const step = Math.max(28, Math.round((this._taskBarH || 50) / Math.max(1, this._barResizeStartRows)));
            const targetRows = Math.max(1, Math.min(3, this._barResizeStartRows + Math.round(dy / step)));
            if (targetRows !== this._getTaskbarRows())
                this._settings.set_int('taskbar-rows', targetRows);
            return Clutter.EVENT_STOP;
        });
        this._bar.connect('button-release-event', () => {
            if (this._barResizeDragging) {
                this._barResizeDragging = false;
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });

        this._glassBackdrop = createGlassBackdrop({
            styleClass: 'aero7-taskbar-glass',
            blurRadius: this._settings.get_int('blur-radius'),
            brightness: 1.0,
            tintHex: this._settings.get_string('glass-tint-color'),
            opacity: this._settings.get_double('glass-opacity'),
            streakIntensity: this._settings.get_double('streak-intensity'),
            maximized: Boolean(this._monitorMaximizedStates.get(monitor?.index ?? 0)),
            glossSplit: 0.45,
            rimStrength: 0.76,
            transparent: this._isGlassTransparent(),
            isTaskbar: true,
        });
        this._glassBackdrop.actor.set_size(barW, barH);
        this._glassBackdrop.actor.x_align = Clutter.ActorAlign.FILL;
        this._glassBackdrop.actor.y_align = Clutter.ActorAlign.FILL;
        this._bar.add_child(this._glassBackdrop.actor);

        const content = new St.BoxLayout({
            style_class: 'aero7-taskbar-content',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
            y_expand: true,
            x_align: Clutter.ActorAlign.FILL,
            y_align: Clutter.ActorAlign.FILL,
            width: barW,
            height: barH,
        });
        this._content = content;

        // === START ORB (Pixel-calibrated 45-46px Win7 crystal sphere centered at x~31px, zero seam) ===
        this._startOrbCtrl = this._createStartOrbControl(
            metrics,
            () => Main.layoutManager.primaryMonitor?.index ?? 0,
            () => Main.layoutManager.primaryMonitor
        );
        this._startBtn = this._startOrbCtrl.btn;
        this._startIcon = this._startOrbCtrl.icon;
        content.add_child(this._startBtn);

        // === QUICK LAUNCH FLIP 3D BUTTON ===
        const flipPx = metrics.flip3dIconSize;
        const flipIcon = new St.Icon({ icon_size: flipPx });
        this._flipIcon = flipIcon;
        if (this._assets.flip3d)
            flipIcon.gicon = this._assets.flip3d;
        else
            flipIcon.icon_name = 'focus-windows-symbolic';

        const flipBtn = new St.Button({
            style_class: 'aero7-quicklaunch-btn',
            child: flipIcon,
            y_align: Clutter.ActorAlign.CENTER,
            track_hover: true,
            visible: this._showTaskbarFlip3d,
        });
        this._flipBtn = flipBtn;
        flipBtn.connect('clicked', () => {
            this._startMenu.close();
            this._closeFlyout();
            this._peekManager.hideThumbnailsImmediate();
            this._flip3d?.toggle(Main.layoutManager.primaryMonitor);
        });
        content.add_child(flipBtn);

        this._flipSep = new St.Widget({
            style_class: 'aero7-taskbar-sep',
            y_align: Clutter.ActorAlign.CENTER,
            visible: this._showTaskbarFlip3d,
        });
        content.add_child(this._flipSep);

        // === TASK BUTTONS CONTAINER (compact fixed-width tiles or wide Win7 labeled buttons; flexible spacer pins tray right) ===
        this._taskListBox = new St.BoxLayout({
            style_class: 'aero7-task-list',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: false,
            y_expand: true,
            y_align: Clutter.ActorAlign.CENTER,
            reactive: true,
        });
        this._taskListBox.connect('button-press-event', (_actor, event) => {
            if (event.get_button() === 3) {
                this._startMenu.close();
                this._peekManager.hideThumbnailsImmediate();
                const [ex] = event.get_coords();
                this._openTaskbarContextMenu(ex, Main.layoutManager.primaryMonitor);
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });
        this._taskListBox.connect('destroy', () => {
            this._windowBridge = null;
        this._taskListBox = null;
            this._destroyed = true;
            this._taskBtnMap.clear();
            this._taskOrderIds = [];
            if (this._refreshTimerId) {
                GLib.Source.remove(this._refreshTimerId);
                this._refreshTimerId = 0;
            }
            if (this._geomIdleId) {
                GLib.Source.remove(this._geomIdleId);
                this._geomIdleId = 0;
            }
        });
        content.add_child(this._taskListBox);

        // Flexible crystal spacer so system tray & Show Desktop ALWAYS pin flush to far-right edge
        // Right-clicking empty taskbar opens classic Windows context menu ("Start Task Manager")!
        const spacer = new St.Widget({ x_expand: true, reactive: true });
        spacer.connect('button-press-event', (_actor, event) => {
            if (event.get_button() === 3) {
                this._startMenu.close();
                this._peekManager.hideThumbnailsImmediate();
                const [ex] = event.get_coords();
                this._openTaskbarContextMenu(ex, Main.layoutManager.primaryMonitor);
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });
        content.add_child(spacer);

        // === RIGHT SYSTEM TRAY (Authentic Windows 7 Notification Area: ▲, Action Center Flag, Network, Volume, Clock, Show Desktop) ===
        const tray = new St.BoxLayout({
            style_class: 'aero7-tray',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: false,
            y_expand: true,
        });
        this._tray = tray;

        const makeTrayIcon = (gicon, fallbackName, size = 16) => {
            const ico = new St.Icon({ icon_size: size, style_class: 'aero7-tray-icon-img' });
            if (gicon)
                ico.gicon = gicon;
            else
                ico.icon_name = fallbackName;
            return ico;
        };

        const trayIconPx = metrics.trayIconSize;
        const chevPx = metrics.trayChevronSize;

        // 1. Show Hidden Icons upward chevron (▲) -> Left-click opens Win7 Hidden Icons bubble, right-click toggles Overview
        this._chevronIcon = makeTrayIcon(this._assets.trayChevron, 'pan-up-symbolic', chevPx);
        const chevronBtn = new St.Button({
            style_class: 'aero7-tray-icon-btn aero7-tray-chevron-btn',
            child: this._chevronIcon,
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._chevronBtn = chevronBtn;
        chevronBtn.connect('button-press-event', (_actor, event) => {
            this._startMenu.close();
            const btn = event.get_button();
            if (btn === 3) {
                this._closeFlyout();
                Main.overview.toggle();
                return Clutter.EVENT_STOP;
            }
            if (btn === 1) {
                this._hiddenIconsFlyout?.toggle(chevronBtn);
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });
        tray.add_child(chevronBtn);

        // 1b. Pinned SNI System Tray Icons (synced live with GSettings `pinned-sni-ids`)
        this._pinnedSniBox = new St.BoxLayout({
            style_class: 'aero7-tray-pinned-sni-box',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: false,
            y_expand: true,
            visible: false,
        });
        tray.add_child(this._pinnedSniBox);

        // 2. IBus / XKB Input Method Indicator (EN / 拼 / あ / 한)
        this._imeLabel = new St.Label({
            style_class: 'aero7-tray-ime-label',
            text: 'EN',
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
        });
        const imeBtn = new St.Button({
            style_class: 'aero7-tray-icon-btn aero7-tray-ime-btn',
            child: this._imeLabel,
            y_align: Clutter.ActorAlign.CENTER,
            visible: false,
        });
        this._imeBtn = imeBtn;
        imeBtn.connect('button-press-event', (_actor, event) => {
            this._startMenu.close();
            const btn = event.get_button();
            if (btn === 3) {
                this._openTrayQuickMenu('ime-menu', imeBtn, [
                    {
                        label: this._t('ime.regionSettings'),
                        onClick: () => launchControlPanel('region'),
                    },
                    {
                        label: this._t('ime.keyboardSettings'),
                        onClick: () => {
                            try { GLib.spawn_command_line_async('gnome-control-center keyboard'); } catch (_e) { /* ignore */ }
                        },
                    },
                ]);
                return Clutter.EVENT_STOP;
            }
            if (btn === 1) {
                this._inputMethodTray?.toggle(imeBtn);
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });
        tray.add_child(imeBtn);

        // 3. Action Center white pennant flag -> Left-click opens Notifications & Glass Controls flyout
        const actionWrap = new St.Widget({
            style_class: 'aero7-tray-flag-wrap',
            layout_manager: new Clutter.BinLayout(),
        });
        this._actionIcon = makeTrayIcon(this._assets.trayActionCenter, 'emblem-important-symbolic', trayIconPx);
        actionWrap.add_child(this._actionIcon);
        this._actionBadge = new St.Label({
            style_class: 'aero7-tray-flag-badge',
            text: '',
            x_align: Clutter.ActorAlign.END,
            y_align: Clutter.ActorAlign.END,
            visible: false,
        });
        actionWrap.add_child(this._actionBadge);

        const actionBtn = new St.Button({
            style_class: 'aero7-tray-icon-btn',
            child: actionWrap,
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._actionBtn = actionBtn;
        actionBtn.connect('button-press-event', (_actor, event) => {
            this._startMenu.close();
            const btn = event.get_button();
            if (btn === 3) {
                const dnd = this._actionCenterFlyout?.isDoNotDisturb?.() || false;
                this._openTrayQuickMenu('action-center-menu', actionBtn, [
                    {
                        label: this._t('ac.openActionCenter'),
                        onClick: () => this._actionCenterFlyout?.open(actionBtn),
                    },
                    {
                        label: this._t(dnd ? 'ac.dndOn' : 'ac.dndOff'),
                        onClick: () => this._actionCenterFlyout?.toggleDoNotDisturb(),
                    },
                    { sep: true },
                    {
                        label: this._t('ac.openControlPanel'),
                        onClick: () => launchControlPanel(null),
                    },
                    {
                        label: this._t('taskbar.aeroPrefs'),
                        onClick: () => {
                            try { GLib.spawn_command_line_async('gnome-extensions prefs aero7-glass@aero7-theme'); } catch (_e) { /* ignore */ }
                        },
                    },
                ]);
                return Clutter.EVENT_STOP;
            }
            if (btn === 1) {
                this._actionCenterFlyout?.toggle(actionBtn);
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });
        tray.add_child(actionBtn);

        // 4. Battery / Power Indicator (auto-hidden with 0px footprint on desktops without BAT*)
        this._batteryIcon = new St.Icon({
            icon_name: 'battery-level-100-charged-symbolic',
            icon_size: trayIconPx,
            style_class: 'aero7-tray-icon-img',
        });
        const batteryBtn = new St.Button({
            style_class: 'aero7-tray-icon-btn aero7-tray-battery-btn',
            child: this._batteryIcon,
            y_align: Clutter.ActorAlign.CENTER,
            visible: false,
        });
        this._batteryBtn = batteryBtn;
        batteryBtn.connect('button-press-event', (_actor, event) => {
            this._startMenu.close();
            const btn = event.get_button();
            if (btn === 3) {
                this._openTrayQuickMenu('battery-menu', batteryBtn, [
                    {
                        label: this._t('bat.moreOptions'),
                        onClick: () => launchControlPanel('power'),
                    },
                    { sep: true },
                    {
                        label: this._t('ac.openActionCenter'),
                        onClick: () => this._actionCenterFlyout?.open(this._actionBtn),
                    },
                ]);
                return Clutter.EVENT_STOP;
            }
            if (btn === 1) {
                this._batteryTray?.toggle(batteryBtn);
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });
        tray.add_child(batteryBtn);

        // 5. Network monitor + cable -> Left-click toggles Aero7 Network/Wi-Fi flyout, right-click opens quick menu
        this._netIcon = makeTrayIcon(this._assets.trayNetwork, 'network-wired-symbolic', trayIconPx);
        const netBtn = new St.Button({
            style_class: 'aero7-tray-icon-btn',
            child: this._netIcon,
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._netBtn = netBtn;
        netBtn.connect('button-press-event', (_actor, event) => {
            this._startMenu.close();
            const btn = event.get_button();
            if (btn === 3) {
                this._openTrayQuickMenu('network-menu', netBtn, [
                    {
                        label: this._t('net.openCenter'),
                        onClick: () => launchNetworkAndSharingCenter(),
                    },
                    {
                        label: this._t('net.networkSettings'),
                        onClick: () => {
                            try { GLib.spawn_command_line_async('gnome-control-center network'); } catch (_e) { /* ignore */ }
                        },
                    },
                    { sep: true },
                    {
                        label: this._t('taskbar.glassColorization'),
                        onClick: () => launchControlPanel('window-color'),
                    },
                ]);
                return Clutter.EVENT_STOP;
            }
            if (btn === 1) {
                this._networkFlyout?.toggle(netBtn);
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });
        tray.add_child(netBtn);

        // 6. Speaker volume -> Left-click toggles Aero7 Volume & Mixer flyout, right-click opens quick menu
        this._volIcon = makeTrayIcon(this._assets.trayVolume, 'audio-volume-high-symbolic', trayIconPx);
        const volBtn = new St.Button({
            style_class: 'aero7-tray-icon-btn',
            child: this._volIcon,
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._volBtn = volBtn;
        volBtn.connect('button-press-event', (_actor, event) => {
            this._startMenu.close();
            const btn = event.get_button();
            if (btn === 3) {
                this._openTrayQuickMenu('volume-menu', volBtn, [
                    {
                        label: this._t('vol.openMixer'),
                        onClick: () => this._volumeFlyout?.open(volBtn, { expandMixer: true }),
                    },
                    {
                        label: this._t('vol.soundSettings'),
                        onClick: () => {
                            try { GLib.spawn_command_line_async('gnome-control-center sound'); } catch (_e) { /* ignore */ }
                        },
                    },
                    { sep: true },
                    {
                        label: this._t('taskbar.glassColorization'),
                        onClick: () => launchControlPanel('window-color'),
                    },
                ]);
                return Clutter.EVENT_STOP;
            }
            if (btn === 1) {
                this._volumeFlyout?.toggle(volBtn);
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });
        tray.add_child(volBtn);

        // Classic 2-line Win7 Clock -> Opens Live Aero Glass Analog Clock + Calendar Flyout!
        const clockBox = new St.BoxLayout({
            style_class: metrics.isDense2k ? 'aero7-clock-box aero7-clock-box-125' : 'aero7-clock-box',
            orientation: Clutter.Orientation.VERTICAL,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._clockBox = clockBox;
        this._clockTimeLabel = new St.Label({
            style_class: 'aero7-clock-time',
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._clockTimeLabel.clutter_text.line_alignment = Pango.Alignment.CENTER;
        this._clockDateLabel = new St.Label({
            style_class: 'aero7-clock-date',
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._clockDateLabel.clutter_text.line_alignment = Pango.Alignment.CENTER;
        clockBox.add_child(this._clockTimeLabel);
        clockBox.add_child(this._clockDateLabel);

        const clockBtn = new St.Button({
            style_class: 'aero7-clock-btn',
            child: clockBox,
            y_expand: true,
            y_align: Clutter.ActorAlign.FILL,
        });
        clockBtn.connect('button-press-event', (_actor, event) => {
            if (event.get_button() === 3) {
                this._startMenu.close();
                this._peekManager.hideThumbnailsImmediate();
                const [ex] = event.get_coords();
                this._openTaskbarContextMenu(ex, Main.layoutManager.primaryMonitor);
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });
        clockBtn.connect('clicked', () => {
            this._startMenu.close();
            this._toggleAnalogClockFlyout(Main.layoutManager.primaryMonitor);
        });
        tray.add_child(clockBtn);

        // Far-right Cairo-sculpted Show Desktop Crystal Glass Button (adaptive width, NEVER x_expand!)
        const sdW = metrics.showDesktopWidth;
        let sdHover = false;
        let sdAlive = true;
        const sdCanvas = new St.DrawingArea({
            width: sdW,
            height: barH,
            x_expand: false,
            y_expand: false,
            reactive: false,
        });
        this._showDesktopCanvas = sdCanvas;
        sdCanvas.connect('repaint', (area) => {
            if (!sdAlive)
                return;
            this._paintShowDesktopCanvas(area, sdHover);
        });

        this._showDesktopBtn = new St.Button({
            style_class: 'aero7-show-desktop-btn',
            child: sdCanvas,
            width: sdW,
            height: barH,
            x_expand: false,
            y_expand: false,
            track_hover: true,
        });
        this._showDesktopBtn.connect('destroy', () => { sdAlive = false; });
        this._showDesktopBtn.connect('enter-event', () => {
            sdHover = true;
            if (sdAlive) sdCanvas.queue_repaint();
            this._cancelShowDesktopPeekTimer();
            this._showDesktopPeekTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, WIN7_SHOW_DESKTOP_PEEK_DELAY_MS, () => {
                this._showDesktopPeekTimer = 0;
                this._peekManager.startAeroPeek(null);
                return GLib.SOURCE_REMOVE;
            });
            return Clutter.EVENT_PROPAGATE;
        });
        this._showDesktopBtn.connect('leave-event', () => {
            sdHover = false;
            if (sdAlive) sdCanvas.queue_repaint();
            this._cancelShowDesktopPeekTimer();
            this._peekManager.endAeroPeek();
            return Clutter.EVENT_PROPAGATE;
        });
        this._showDesktopBtn.connect('button-press-event', (_actor, event) => {
            if (event.get_button() === 3) {
                this._cancelShowDesktopPeekTimer();
                this._peekManager.endAeroPeek();
                this._openShowDesktopContextMenu(this._showDesktopBtn, Main.layoutManager.primaryMonitor);
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });
        this._showDesktopBtn.connect('clicked', () => {
            this._cancelShowDesktopPeekTimer();
            this._peekManager.endAeroPeek();
            this._toggleShowDesktop();
        });
        tray.add_child(this._showDesktopBtn);

        content.add_child(tray);
        this._bar.add_child(content);

        const autoHide = this._isTaskbarAutoHide();
        this._barChromeAffectsStruts = !autoHide;
        Main.layoutManager.addChrome(this._bar, {
            affectsStruts: !autoHide,
            affectsInputRegion: true,
            trackFullscreen: true,
        });
    }

    // === MULTI-MONITOR SECONDARY TASKBARS (M4.2) ===

    _destroySecondaryBars() {
        for (const sec of this._secondaryBars) {
            if (sec.showDesktopPeekTimer) {
                GLib.Source.remove(sec.showDesktopPeekTimer);
                sec.showDesktopPeekTimer = 0;
            }
            for (const btn of sec.taskBtnMap.values())
                btn?._aeroMarkDisposing?.();
            sec.taskBtnMap.clear();
            sec.taskOrderIds = [];
            if (sec.bar) {
                try { Main.layoutManager.removeChrome(sec.bar); } catch (_e) { /* ignore */ }
                try { sec.bar.destroy(); } catch (_e) { /* ignore */ }
                sec.bar = null;
            }
        }
        this._secondaryBars = [];
    }

    _buildSecondaryBar(monitor) {
        const metrics = getMonitorMetrics(monitor, this._settings);
        const barH = metrics.taskbarHeight;
        const barW = monitor.width;
        const monIndex = monitor.index;

        const bar = new St.Widget({
            style_class: 'aero7-taskbar-root aero7-taskbar-secondary',
            layout_manager: new Clutter.BinLayout(),
            x: monitor.x,
            y: monitor.y + monitor.height - barH,
            width: barW,
            height: barH,
            reactive: true,
        });

        const glassBackdrop = createGlassBackdrop({
            styleClass: 'aero7-taskbar-glass',
            blurRadius: this._settings.get_int('blur-radius'),
            brightness: 1.0,
            tintHex: this._settings.get_string('glass-tint-color'),
            opacity: this._settings.get_double('glass-opacity'),
            streakIntensity: this._settings.get_double('streak-intensity'),
            maximized: Boolean(this._monitorMaximizedStates.get(monIndex)),
            glossSplit: 0.45,
            rimStrength: 0.76,
            transparent: this._isGlassTransparent(),
            isTaskbar: true,
        });
        glassBackdrop.actor.set_size(barW, barH);
        glassBackdrop.actor.x_align = Clutter.ActorAlign.FILL;
        glassBackdrop.actor.y_align = Clutter.ActorAlign.FILL;
        bar.add_child(glassBackdrop.actor);

        const content = new St.BoxLayout({
            style_class: 'aero7-taskbar-content',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
            y_expand: true,
            x_align: Clutter.ActorAlign.FILL,
            y_align: Clutter.ActorAlign.FILL,
            width: barW,
            height: barH,
        });

        const startOrbCtrl = this._createStartOrbControl(
            metrics,
            () => monIndex,
            () => getAllMonitors().find(m => m && m.index === monIndex) || monitor
        );
        const startBtn = startOrbCtrl.btn;
        const startIcon = startOrbCtrl.icon;
        content.add_child(startBtn);

        const flipIcon = new St.Icon({ icon_size: metrics.flip3dIconSize });
        if (this._assets.flip3d)
            flipIcon.gicon = this._assets.flip3d;
        else
            flipIcon.icon_name = 'focus-windows-symbolic';

        const flipBtn = new St.Button({
            style_class: 'aero7-quicklaunch-btn',
            child: flipIcon,
            y_align: Clutter.ActorAlign.CENTER,
            track_hover: true,
            visible: this._showTaskbarFlip3d,
        });
        flipBtn.connect('clicked', () => {
            this._startMenu.close();
            this._closeFlyout();
            this._peekManager.hideThumbnailsImmediate();
            const curMon = getAllMonitors().find(m => m && m.index === monIndex) || monitor;
            this._flip3d?.toggle(curMon);
        });
        content.add_child(flipBtn);

        const flipSep = new St.Widget({
            style_class: 'aero7-taskbar-sep',
            y_align: Clutter.ActorAlign.CENTER,
            visible: this._showTaskbarFlip3d,
        });
        content.add_child(flipSep);

        const taskListBox = new St.BoxLayout({
            style_class: 'aero7-task-list',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: false,
            y_expand: true,
            y_align: Clutter.ActorAlign.CENTER,
            reactive: true,
        });
        taskListBox.connect('button-press-event', (_actor, event) => {
            if (event.get_button() === 3) {
                this._startMenu.close();
                this._peekManager.hideThumbnailsImmediate();
                const [ex] = event.get_coords();
                const curMon = getAllMonitors().find(m => m && m.index === monIndex) || monitor;
                this._openTaskbarContextMenu(ex, curMon);
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });
        content.add_child(taskListBox);

        const spacer = new St.Widget({ x_expand: true, reactive: true });
        spacer.connect('button-press-event', (_actor, event) => {
            if (event.get_button() === 3) {
                this._startMenu.close();
                this._peekManager.hideThumbnailsImmediate();
                const [ex] = event.get_coords();
                const curMon = getAllMonitors().find(m => m && m.index === monIndex) || monitor;
                this._openTaskbarContextMenu(ex, curMon);
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });
        content.add_child(spacer);

        // Concise secondary tray: 2-line Clock + Show Desktop Aero Peek glass strip
        const tray = new St.BoxLayout({
            style_class: 'aero7-tray aero7-tray-secondary',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: false,
            y_expand: true,
        });

        const clockBox = new St.BoxLayout({
            style_class: metrics.isDense2k ? 'aero7-clock-box aero7-clock-box-125' : 'aero7-clock-box',
            orientation: Clutter.Orientation.VERTICAL,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
        });
        const clockTimeLabel = new St.Label({
            style_class: 'aero7-clock-time',
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
        });
        clockTimeLabel.clutter_text.line_alignment = Pango.Alignment.CENTER;
        const clockDateLabel = new St.Label({
            style_class: 'aero7-clock-date',
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
        });
        clockDateLabel.clutter_text.line_alignment = Pango.Alignment.CENTER;
        clockBox.add_child(clockTimeLabel);
        clockBox.add_child(clockDateLabel);

        const clockBtn = new St.Button({
            style_class: 'aero7-clock-btn',
            child: clockBox,
            y_expand: true,
            y_align: Clutter.ActorAlign.FILL,
        });
        clockBtn.connect('button-press-event', (_actor, event) => {
            if (event.get_button() === 3) {
                this._startMenu.close();
                this._peekManager.hideThumbnailsImmediate();
                const [ex] = event.get_coords();
                const curMon = getAllMonitors().find(m => m && m.index === monIndex) || monitor;
                this._openTaskbarContextMenu(ex, curMon);
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });
        clockBtn.connect('clicked', () => {
            this._startMenu.close();
            const curMon = getAllMonitors().find(m => m && m.index === monIndex) || monitor;
            this._toggleAnalogClockFlyout(curMon);
        });
        tray.add_child(clockBtn);

        const sdW = metrics.showDesktopWidth;
        let sdHover = false;
        let sdAlive = true;
        const sdCanvas = new St.DrawingArea({
            width: sdW,
            height: barH,
            x_expand: false,
            y_expand: false,
            reactive: false,
        });
        sdCanvas.connect('repaint', (area) => {
            if (!sdAlive)
                return;
            this._paintShowDesktopCanvas(area, sdHover);
        });

        const entry = {
            monitorIndex: monIndex,
            bar,
            content,
            glassBackdrop,
            startOrbCtrl,
            startBtn,
            startIcon,
            flipBtn,
            flipIcon,
            flipSep,
            taskListBox,
            tray,
            clockBox,
            clockTimeLabel,
            clockDateLabel,
            showDesktopBtn: null,
            showDesktopCanvas: sdCanvas,
            showDesktopPeekTimer: 0,
            taskOrderIds: [],
            taskBtnMap: new Map(),
            metricsSig: '',
        };

        const showDesktopBtn = new St.Button({
            style_class: 'aero7-show-desktop-btn',
            child: sdCanvas,
            width: sdW,
            height: barH,
            x_expand: false,
            y_expand: false,
            track_hover: true,
        });
        entry.showDesktopBtn = showDesktopBtn;
        showDesktopBtn.connect('destroy', () => {
            sdAlive = false;
            if (entry.showDesktopPeekTimer) {
                GLib.Source.remove(entry.showDesktopPeekTimer);
                entry.showDesktopPeekTimer = 0;
            }
        });
        showDesktopBtn.connect('enter-event', () => {
            sdHover = true;
            if (sdAlive) sdCanvas.queue_repaint();
            if (entry.showDesktopPeekTimer) {
                GLib.Source.remove(entry.showDesktopPeekTimer);
                entry.showDesktopPeekTimer = 0;
            }
            entry.showDesktopPeekTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, WIN7_SHOW_DESKTOP_PEEK_DELAY_MS, () => {
                entry.showDesktopPeekTimer = 0;
                this._peekManager.startAeroPeek(null);
                return GLib.SOURCE_REMOVE;
            });
            return Clutter.EVENT_PROPAGATE;
        });
        showDesktopBtn.connect('leave-event', () => {
            sdHover = false;
            if (sdAlive) sdCanvas.queue_repaint();
            if (entry.showDesktopPeekTimer) {
                GLib.Source.remove(entry.showDesktopPeekTimer);
                entry.showDesktopPeekTimer = 0;
            }
            this._peekManager.endAeroPeek();
            return Clutter.EVENT_PROPAGATE;
        });
        showDesktopBtn.connect('button-press-event', (_actor, event) => {
            if (event.get_button() === 3) {
                if (entry.showDesktopPeekTimer) {
                    GLib.Source.remove(entry.showDesktopPeekTimer);
                    entry.showDesktopPeekTimer = 0;
                }
                this._peekManager.endAeroPeek();
                const curMon = Main.layoutManager.monitors?.[entry.monitorIndex] || monitor;
                this._openShowDesktopContextMenu(showDesktopBtn, curMon);
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });
        showDesktopBtn.connect('clicked', () => {
            if (entry.showDesktopPeekTimer) {
                GLib.Source.remove(entry.showDesktopPeekTimer);
                entry.showDesktopPeekTimer = 0;
            }
            this._peekManager.endAeroPeek();
            this._toggleShowDesktop();
        });
        tray.add_child(showDesktopBtn);

        content.add_child(tray);
        bar.add_child(content);

        Main.layoutManager.addChrome(bar, {
            affectsStruts: !this._isTaskbarAutoHide(),
            affectsInputRegion: true,
            trackFullscreen: true,
        });

        return entry;
    }

    _syncSecondaryBars() {
        const mode = getMultiMonitorTaskbarMode(this._settings);
        this._taskbarMode = mode;

        if (mode === 'primary-only') {
            this._destroySecondaryBars();
            return;
        }

        const primary = Main.layoutManager.primaryMonitor;
        const secondaryMonitors = getAllMonitors().filter(m =>
            m && (!primary || m.index !== primary.index)
        );

        const sameTopology =
            secondaryMonitors.length === this._secondaryBars.length &&
            secondaryMonitors.every((m, idx) => m.index === this._secondaryBars[idx].monitorIndex);

        if (!sameTopology) {
            this._destroySecondaryBars();
            for (const mon of secondaryMonitors)
                this._secondaryBars.push(this._buildSecondaryBar(mon));
            this.setStartMenuOpenState(this._startMenuOpen, this._startMenuMonitorIndex);
            return;
        }

        for (let i = 0; i < secondaryMonitors.length; i++) {
            const mon = secondaryMonitors[i];
            const sec = this._secondaryBars[i];
            const m = getMonitorMetrics(mon, this._settings);
            const h = m.taskbarHeight;
            sec.bar.set_size(mon.width, h);
            sec.bar.set_position(mon.x, mon.y + mon.height - h);
            sec.glassBackdrop.actor.set_size(mon.width, h);
            sec.content.set_size(mon.width, h);
            if (sec.startOrbCtrl)
                sec.startOrbCtrl.updateLayout(m);
            else
                sec.startIcon.icon_size = m.startOrbSize;
            sec.flipIcon.icon_size = m.flip3dIconSize;
            if (sec.flipBtn)
                sec.flipBtn.visible = this._showTaskbarFlip3d;
            if (sec.flipSep)
                sec.flipSep.visible = this._showTaskbarFlip3d;
            if (sec.clockBox) {
                if (m.isDense2k)
                    sec.clockBox.add_style_class_name('aero7-clock-box-125');
                else
                    sec.clockBox.remove_style_class_name('aero7-clock-box-125');
            }
            sec.showDesktopBtn.set_size(m.showDesktopWidth, h);
            sec.showDesktopCanvas.set_size(m.showDesktopWidth, h);
            sec.showDesktopCanvas.queue_repaint();
            sec.glassBackdrop.updateGlass({
                tintHex: this._settings.get_string('glass-tint-color'),
                opacity: this._settings.get_double('glass-opacity'),
                blurRadius: this._settings.get_int('blur-radius'),
                streakIntensity: this._settings.get_double('streak-intensity'),
                transparent: this._isGlassTransparent(),
            });
        }
    }

    _connectSignals() {
        const sub = (obj, sig, fn) => {
            const id = obj.connect(sig, fn);
            this._signals.push([obj, id]);
        };
        sub(Main.layoutManager, 'monitors-changed', () => {
            this._suppressTopPanel();
            this._closeFlyout();
            this._destroySecondaryBars();
            this.updateSettings();
        });
        sub(Main.layoutManager, 'startup-complete', () => {
            this._suppressTopPanel();
            this.updateSettings();
        });
        const themeCtx = St.ThemeContext.get_for_stage(global.stage);
        if (themeCtx)
            sub(themeCtx, 'notify::scale-factor', () => this.updateSettings());
        sub(global.stage, 'notify::width', () => this.updateSettings());
        sub(global.stage, 'notify::height', () => this.updateSettings());
        sub(this._appSystem, 'app-state-changed', () => this._scheduleRefresh());
        sub(this._winTracker, 'notify::focus-app', () => this._scheduleRefresh());
        sub(AppFavorites.getAppFavorites(), 'changed', () => this._scheduleRefresh());
        sub(global.display, 'window-created', () => this._scheduleRefresh());
        sub(global.display, 'window-entered-monitor', () => this._scheduleRefresh());
        sub(global.display, 'window-left-monitor', () => this._scheduleRefresh());
        sub(global.display, 'notify::focus-window', () => {
            this._scheduleRefresh();
            this._onUrgencyChanged();
        });
        try {
            sub(global.display, 'window-demands-attention', () => this._onUrgencyChanged());
        } catch (_e) { /* ignore */ }
        try {
            sub(global.display, 'window-marked-urgent', () => this._onUrgencyChanged());
        } catch (_e) { /* ignore */ }
        sub(global.workspace_manager, 'active-workspace-changed', () => this._scheduleRefresh());
        sub(global.window_manager, 'minimize', () => this._scheduleRefresh());
        sub(global.window_manager, 'unminimize', () => this._scheduleRefresh());
        sub(Main.overview, 'showing', () => {
            this._closeFlyout();
            this._syncStaticBackdrops();
        });
        sub(Main.overview, 'hidden', () => this._scheduleStaticBackdropSync());
        sub(global.display, 'grab-op-begin', () => {
            this._dragActive = true;
            this._syncStaticBackdrops();
        });
        sub(global.display, 'grab-op-end', () => {
            this._dragActive = false;
            this._scheduleStaticBackdropSync();
        });
        sub(global.window_manager, 'destroy', () => this._scheduleRefresh());
    }

    _scheduleRefresh() {
        if (this._destroyed || this._refreshTimerId)
            return;
        this._refreshTimerId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 60, () => {
            this._refreshTimerId = 0;
            if (!this._destroyed)
                this._refreshTasks();
            return GLib.SOURCE_REMOVE;
        });
    }

    _measureActorWidth(actor, fallback) {
        if (!actor || !actor.visible)
            return 0;
        const allocW = actor.width;
        if (Number.isFinite(allocW) && allocW > 1)
            return Math.ceil(allocW);
        try {
            const [, natW] = actor.get_preferred_width(-1);
            if (Number.isFinite(natW) && natW > 1)
                return Math.ceil(natW);
        } catch (_e) {
            // Fall back to estimated width before first layout pass
        }
        return fallback;
    }

    _computeTaskAreaWidth(target, monitor, metrics, isPrimary) {
        const barW = monitor ? monitor.width : 1920;
        const s = metrics.stageScale || 1;
        const showFlip = Boolean(target.flipBtn && target.flipBtn.visible);
        const startW = this._measureActorWidth(target.startBtn, metrics.startOrbStageSize + Math.round(8 * s));
        const flipW = showFlip
            ? this._measureActorWidth(target.flipBtn, metrics.flip3dIconSize + Math.round(12 * s)) + Math.round(10 * s)
            : 0;
        const leftFallback = Math.round(
            metrics.startOrbStageSize + (showFlip ? metrics.flip3dIconSize + 30 * s : 14 * s)
        );
        const leftW = Math.max(leftFallback, startW + flipW + Math.round(10 * s));

        const rightFallback = isPrimary
            ? Math.round(256 * s)
            : Math.round(104 * s);
        const trayW = this._measureActorWidth(target.tray, rightFallback);
        const rightW = Math.max(Math.round(84 * s), trayW);

        const safetyGap = Math.round(14 * s);
        return Math.max(Math.round(120 * s), Math.floor(barW - leftW - rightW - safetyGap));
    }

    _winStableSeq(win) {
        if (!win)
            return 0;
        if (typeof win.get_stable_sequence === 'function')
            return win.get_stable_sequence();
        if (typeof win.get_id === 'function')
            return win.get_id();
        return 0;
    }

    _refreshBarTasks(target, monitor, mode, isPrimary, favs, running, focusedApp, focusedWin, combineMode) {
        if (!target.taskListBox)
            return false;

        const metrics = getMonitorMetrics(monitor, this._settings);
        const s = metrics.stageScale || 1;
        const filterByMon = mode === 'per-monitor' && monitor && Number.isInteger(monitor.index);
        const monIdx = monitor ? monitor.index : 0;

        const getWindowsForApp = (app) => {
            let wins = app.get_windows().filter(w =>
                !this._isWindowHiddenFromTaskbar(w) &&
                (w.get_window_type() === Meta.WindowType.NORMAL ||
                 w.get_window_type() === Meta.WindowType.DIALOG)
            );
            if (filterByMon)
                wins = wins.filter(w => w.get_monitor?.() === monIdx);
            wins.sort((a, b) => this._winStableSeq(a) - this._winStableSeq(b));
            return wins;
        };

        const orderedApps = [];
        const appWindows = new Map();
        const seen = new Set();

        const includeFavs = isPrimary || mode === 'all-mirrors';
        if (includeFavs) {
            for (const app of favs) {
                const id = app.get_id();
                seen.add(id);
                orderedApps.push(app);
                appWindows.set(id, getWindowsForApp(app));
            }
        }

        const extraRunning = [];
        for (const app of running) {
            const id = app.get_id();
            if (seen.has(id))
                continue;
            const wins = getWindowsForApp(app);
            if (filterByMon && wins.length === 0)
                continue;
            seen.add(id);
            const firstSeq = wins.length > 0 ? this._winStableSeq(wins[0]) : Number.MAX_SAFE_INTEGER;
            extraRunning.push({ app, id, wins, firstSeq });
        }
        extraRunning.sort((a, b) => a.firstSeq - b.firstSeq);
        for (const item of extraRunning) {
            orderedApps.push(item.app);
            appWindows.set(item.id, item.wins);
        }

        // Compute adaptive width budgets (calibrated 2K@125% = 160px wide labeled buttons, 32px icons)
        const availW = this._computeTaskAreaWidth(target, monitor, metrics, isPrimary);
        const btnSpacing = Math.round(2 * s);
        const listPad = Math.round(6 * s);
        const baseCombinedW = metrics.taskButtonWidth;
        const multiCombinedW = metrics.taskButtonMultiWidth;
        const pinnedLogicalW = Math.max(48, Math.min(72, Math.round((baseCombinedW / s) * 0.88)));
        const pinnedCompactW = Math.round(pinnedLogicalW * s);
        const wideTargetW = metrics.taskWideButtonWidth;
        const wideIconPx = metrics.taskWideButtonIconSize;

        // Build candidate uncombined items (pinned non-running -> compact icon; each running window -> wide labeled tile)
        const expandedCandidates = [];
        let pinnedCount = 0;
        let runningWinCount = 0;
        for (const app of orderedApps) {
            const appId = app.get_id();
            const wins = appWindows.get(appId) || [];
            if (wins.length === 0) {
                pinnedCount++;
                expandedCandidates.push({
                    key: `pin:${appId}`,
                    app,
                    wins: [],
                    singleWin: null,
                    isRunning: false,
                    isExpanded: false,
                    isFocused: false,
                });
            } else {
                for (let wi = 0; wi < wins.length; wi++) {
                    const w = wins[wi];
                    const wid = typeof w.get_id === 'function' ? w.get_id() : `${this._winStableSeq(w)}_${wi}`;
                    const winFocused = !w.minimized && (w === focusedWin || w.has_focus?.());
                    runningWinCount++;
                    expandedCandidates.push({
                        key: `win:${appId}:${wid}`,
                        app,
                        wins: [w],
                        singleWin: w,
                        isRunning: true,
                        isExpanded: true,
                        isFocused: winFocused,
                    });
                }
            }
        }

        const expandedGaps = Math.max(0, expandedCandidates.length - 1) * btnSpacing;
        const estimatedExpandedW =
            listPad + expandedGaps + pinnedCount * pinnedCompactW + runningWinCount * wideTargetW;

        let effectiveExpanded = false;
        if (combineMode === 'never')
            effectiveExpanded = true;
        else if (combineMode === 'when-full')
            effectiveExpanded = estimatedExpandedW <= availW;

        const items = [];
        if (effectiveExpanded) {
            let pinBtnW = pinnedCompactW;
            let runBtnW = wideTargetW;
            if (runningWinCount > 0) {
                const rem = availW - listPad - expandedGaps - pinnedCount * pinBtnW;
                const perWin = Math.floor(rem / runningWinCount);
                if (perWin < wideTargetW) {
                    const minWideFloor = Math.round(52 * s);
                    if (perWin >= minWideFloor) {
                        runBtnW = perWin;
                    } else {
                        const totalUnscaled = pinnedCount * pinBtnW + runningWinCount * minWideFloor;
                        const budget = Math.max(Math.round(80 * s), availW - listPad - expandedGaps);
                        const ratio = totalUnscaled > 0 ? Math.min(1, budget / totalUnscaled) : 1;
                        pinBtnW = Math.max(Math.round(32 * s), Math.floor(pinBtnW * ratio));
                        runBtnW = Math.max(Math.round(36 * s), Math.floor(minWideFloor * ratio));
                    }
                }
            } else if (pinnedCount > 0) {
                const remPin = availW - listPad - expandedGaps;
                const perPin = Math.floor(remPin / pinnedCount);
                if (perPin < pinBtnW)
                    pinBtnW = Math.max(Math.round(32 * s), perPin);
            }

            for (const cand of expandedCandidates) {
                items.push({
                    ...cand,
                    btnW: cand.isExpanded ? runBtnW : pinBtnW,
                    iconPx: cand.isExpanded ? wideIconPx : metrics.taskButtonIconSize,
                });
            }
        } else {
            const combinedRaw = [];
            let totalCombinedW = listPad + Math.max(0, orderedApps.length - 1) * btnSpacing;
            for (const app of orderedApps) {
                const appId = app.get_id();
                const wins = appWindows.get(appId) || [];
                const isRunning = wins.length > 0;
                const isMulti = wins.length > 1;
                const isFocused = isRunning && (
                    wins.some(w => !w.minimized && (w === focusedWin || w.has_focus?.())) ||
                    (!filterByMon && focusedApp === app && wins.some(w => !w.minimized))
                );
                const rawW = isMulti ? multiCombinedW : baseCombinedW;
                totalCombinedW += rawW;
                combinedRaw.push({
                    key: `app:${appId}`,
                    app,
                    wins,
                    singleWin: null,
                    isRunning,
                    isExpanded: false,
                    isFocused,
                    rawW,
                });
            }

            const combinedBudget = Math.max(Math.round(80 * s), availW - listPad - Math.max(0, combinedRaw.length - 1) * btnSpacing);
            const rawSum = Math.max(1, totalCombinedW - listPad - Math.max(0, combinedRaw.length - 1) * btnSpacing);
            const shrinkRatio = totalCombinedW > availW ? Math.min(1, combinedBudget / rawSum) : 1;

            for (const entry of combinedRaw) {
                const btnW = shrinkRatio < 1
                    ? Math.max(Math.round(36 * s), Math.floor(entry.rawW * shrinkRatio))
                    : entry.rawW;
                items.push({
                    ...entry,
                    btnW,
                    iconPx: metrics.taskButtonIconSize,
                });
            }
        }

        const orderedIds = items.map(it => it.key);
        const sig = `${metrics.signature}:${mode}:${effectiveExpanded ? 'exp' : 'cmb'}`;
        const sameLayout =
            sig === target.metricsSig &&
            orderedIds.length === target.taskOrderIds.length &&
            orderedIds.every((id, idx) => id === target.taskOrderIds[idx] && target.taskBtnMap.has(id));

        let needGeomSync = false;

        if (sameLayout) {
            for (let i = 0; i < items.length; i++) {
                const it = items[i];
                const btn = target.taskBtnMap.get(it.key);
                if (btn?._aeroUpdate?.(it.wins, it.isRunning, it.isFocused, it.btnW))
                    needGeomSync = true;
            }
        } else {
            for (const btn of target.taskBtnMap.values())
                btn?._aeroMarkDisposing?.();
            for (const child of target.taskListBox.get_children())
                child?._aeroMarkDisposing?.();
            target.taskBtnMap.clear();
            target.taskListBox.destroy_all_children();
            target.taskOrderIds = orderedIds;
            target.metricsSig = sig;

            for (let i = 0; i < items.length; i++) {
                const it = items[i];
                const btn = this._createTaskButton(
                    it.app,
                    it.wins,
                    it.isRunning,
                    it.isFocused,
                    {
                        monitor,
                        metrics,
                        filterMonitorIndex: filterByMon ? monIdx : null,
                        itemKey: it.key,
                        isExpanded: it.isExpanded,
                        singleWin: it.singleWin,
                        btnW: it.btnW,
                        iconPx: it.iconPx,
                    }
                );
                target.taskBtnMap.set(it.key, btn);
                target.taskListBox.add_child(btn);
            }
            needGeomSync = true;
        }

        target.orderedSlotItems = items;
        return needGeomSync;
    }

    _refreshTasks() {
        if (this._destroyed || !this._taskListBox)
            return;

        const favs = AppFavorites.getAppFavorites().getFavorites();
        const running = this._appSystem.get_running();
        const focusedApp = this._winTracker.focus_app;
        const focusedWin = global.display?.focus_window || null;
        const mode = getMultiMonitorTaskbarMode(this._settings);
        const combineMode = this._getCombineMode();
        this._combineMode = combineMode;
        const primaryMonitor = Main.layoutManager.primaryMonitor;
        const primaryMetrics = getMonitorMetrics(primaryMonitor, this._settings);

        const primaryTarget = {
            startBtn: this._startBtn,
            flipBtn: this._flipBtn,
            tray: this._tray,
            taskListBox: this._taskListBox,
            taskOrderIds: this._taskOrderIds,
            taskBtnMap: this._taskBtnMap,
            metricsSig: this._primaryMetricsSig,
            orderedSlotItems: [],
        };
        let needGeomSync = this._refreshBarTasks(
            primaryTarget, primaryMonitor, mode, true, favs, running, focusedApp, focusedWin, combineMode
        );
        this._taskOrderIds = primaryTarget.taskOrderIds;
        this._primaryMetricsSig = primaryTarget.metricsSig;
        this._primarySlotItems = primaryTarget.orderedSlotItems || [];
        this._taskBarH = primaryMetrics.taskbarHeight;

        const monitors = getAllMonitors();
        for (const sec of this._secondaryBars) {
            const mon = monitors.find(m => m && m.index === sec.monitorIndex);
            if (!mon)
                continue;
            if (this._refreshBarTasks(sec, mon, mode, false, favs, running, focusedApp, focusedWin, combineMode))
                needGeomSync = true;
        }

        if (needGeomSync) {
            if (this._geomIdleId) {
                GLib.Source.remove(this._geomIdleId);
                this._geomIdleId = 0;
            }
            this._geomIdleId = GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
                this._geomIdleId = 0;
                if (!this._destroyed)
                    this._syncIconGeometries();
                return GLib.SOURCE_REMOVE;
            });
        }
        this._scheduleStaticBackdropSync();
    }

    _createTaskButton(app, wins, isRunning, isFocused, opts = {}) {
        const monitor = opts.monitor || Main.layoutManager.primaryMonitor;
        const metrics = opts.metrics || getMonitorMetrics(monitor, this._settings);
        const stageScale = metrics.stageScale || 1;
        const filterMonitorIndex = Number.isInteger(opts.filterMonitorIndex) ? opts.filterMonitorIndex : null;
        const isExpanded = Boolean(opts.isExpanded);
        const itemKey = opts.itemKey || `app:${app.get_id()}`;
        const labelHideThreshold = Math.round(70 * stageScale);

        const baseW = metrics.taskButtonWidth;
        const multiW = metrics.taskButtonMultiWidth;
        const initialMulti = !isExpanded && wins.length > 1;
        const initialW = Number.isFinite(opts.btnW) && opts.btnW > 0
            ? Math.round(opts.btnW)
            : (initialMulti ? multiW : baseW);
        const btnH = metrics.taskButtonHeight;
        const iconPx = Number.isFinite(opts.iconPx) && opts.iconPx > 0
            ? Math.round(opts.iconPx)
            : metrics.taskButtonIconSize;

        const state = {
            wins,
            singleWin: opts.singleWin || (isExpanded ? (wins[0] || null) : null),
            isRunning,
            isFocused,
            isMulti: initialMulti,
            winCount: isExpanded ? 1 : wins.length,
            isExpanded,
            width: initialW,
        };

        const container = new St.Widget({
            style_class: isExpanded ? 'aero7-task-btn aero7-task-btn-expanded' : 'aero7-task-btn',
            layout_manager: new Clutter.BinLayout(),
            reactive: true,
            track_hover: true,
            clip_to_allocation: true,
            x_expand: false,
            y_expand: false,
            width: state.width,
            height: btnH,
            y_align: Clutter.ActorAlign.CENTER,
        });
        container._aeroWindows = state.wins;

        const rgb = extractIconDominantRgb(app, getAppHotTrackRgb(app));
        const appId = app.get_id();
        const badgeLabel = new St.Label({
            style_class: 'aero7-task-badge',
            text: '',
            visible: false,
            x_align: Clutter.ActorAlign.END,
            y_align: Clutter.ActorAlign.START,
            x_expand: true,
            y_expand: true,
        });
        let pressStartX = 0;
        let pressStartY = 0;
        let pressActive = false;
        let dragConsumed = false;
        let hoverActive = false;
        let pointerX = Math.round(state.width / 2);
        let lastPaintedX = -9999;
        let alive = true;
        let titleWin = null;
        let titleSigId = 0;
        let urgentFlashTimerId = 0;
        let urgentFlashElapsedMs = 0;
        let urgentFlashLevel = 0;
        let urgentActivePrev = false;

        const stopUrgentFlashTimer = () => {
            if (urgentFlashTimerId) {
                try { GLib.Source.remove(urgentFlashTimerId); } catch (_e) { /* ignore */ }
                urgentFlashTimerId = 0;
            }
        };

        const computeIsUrgent = () => {
            const st = this._launcherWatcher?.getStateForApp?.(appId) || null;
            if (st?.urgent)
                return true;
            for (const w of state.wins || []) {
                try {
                    if (w && (w.urgent || w.demands_attention))
                        return true;
                } catch (_e) { /* ignore */ }
            }
            return false;
        };

        const disconnectTitleSignal = () => {
            if (titleSigId && titleWin) {
                try { titleWin.disconnect(titleSigId); } catch (_e) { /* ignore */ }
            }
            titleSigId = 0;
            titleWin = null;
        };

        let canvasAlive = true;

        container._aeroMarkDisposing = () => {
            alive = false;
            canvasAlive = false;
            stopUrgentFlashTimer();
            disconnectTitleSignal();
        };

        container.connect('destroy', () => {
            alive = false;
            canvasAlive = false;
            stopUrgentFlashTimer();
            disconnectTitleSignal();
        });

        const drawRoundedRect = (cr, x, y, w, h, r) => {
            cr.newSubPath();
            cr.arc(x + w - r, y + r, r, -Math.PI / 2, 0);
            cr.arc(x + w - r, y + h - r, r, 0, Math.PI / 2);
            cr.arc(x + r, y + h - r, r, Math.PI / 2, Math.PI);
            cr.arc(x + r, y + r, r, Math.PI, 1.5 * Math.PI);
            cr.closePath();
        };

        // Pre-baked GPU Hot-Track glow layer (M16.2):
        // Baked ONCE per button via Cairo, then tracked purely on GPU via `translation_x`
        // during `motion-event` (0 CPU Cairo repaints & 0 glTexSubImage2D uploads per pointer move!).
        const hotTrackRad = Math.max(24, Math.min(Math.round(btnH * 1.10), Math.round(44 * stageScale)));
        const hotTrackW = hotTrackRad * 2;
        const hotTrackClip = new St.Widget({
            layout_manager: new Clutter.FixedLayout(),
            width: Math.max(2, state.width - 2),
            height: Math.max(4, btnH - 2),
            x_expand: false,
            y_expand: false,
            x_align: Clutter.ActorAlign.START,
            y_align: Clutter.ActorAlign.CENTER,
            clip_to_allocation: true,
            reactive: false,
            visible: false,
        });
        hotTrackClip.translation_x = 1;
        const hotTrackSprite = new St.DrawingArea({
            width: hotTrackW,
            height: Math.max(4, btnH - 2),
            reactive: false,
        });
        hotTrackSprite.connect('repaint', (area) => {
            if (!alive || !canvasAlive || this._destroyed || area.is_finalized?.())
                return;
            const cr = area.get_context();
            const [sw, sh] = area.get_surface_size();
            cr.setOperator(Cairo.Operator.CLEAR);
            cr.paint();
            cr.setOperator(Cairo.Operator.OVER);

            const cx = sw * 0.5;
            const cy = sh * 0.90;
            const rad = Math.min(sw * 0.48, sh * 0.90);
            const glow = new Cairo.RadialGradient(cx, cy, 1.5, cx, cy, rad);
            glow.addColorStopRGBA(0.00, rgb[0] / 255, rgb[1] / 255, rgb[2] / 255, 0.72);
            glow.addColorStopRGBA(0.45, rgb[0] / 255, rgb[1] / 255, rgb[2] / 255, 0.28);
            glow.addColorStopRGBA(0.85, rgb[0] / 255, rgb[1] / 255, rgb[2] / 255, 0.04);
            glow.addColorStopRGBA(1.00, rgb[0] / 255, rgb[1] / 255, rgb[2] / 255, 0.00);
            cr.setSource(glow);
            cr.paint();

            // Subtle Win7 bottom-edge specular catchlight centered under cursor (aero.msstyles frame 9)
            const glintRad = Math.max(10, Math.round(18 * stageScale));
            const glint = new Cairo.RadialGradient(cx, sh - 0.5, 0.5, cx, sh - 0.5, glintRad);
            glint.addColorStopRGBA(0.00, 0.86, 0.94, 1.00, 0.44);
            glint.addColorStopRGBA(0.50, 0.72, 0.86, 1.00, 0.14);
            glint.addColorStopRGBA(1.00, 0.72, 0.86, 1.00, 0.00);
            cr.setSource(glint);
            cr.paint();
            cr.$dispose();
        });
        hotTrackClip.add_child(hotTrackSprite);

        const syncHotTrackPosition = (localX) => {
            if (!alive || !canvasAlive || this._destroyed || hotTrackClip.is_finalized?.() || hotTrackSprite.is_finalized?.())
                return;
            const tileW = state.isMulti ? Math.max(10, state.width - 5) : state.width;
            const clampedX = Math.max(6, Math.min(Math.max(6, tileW - 6), localX));
            hotTrackSprite.translation_x = Math.round(clampedX - hotTrackW * 0.5);
        };

        const syncHotTrackVisibility = () => {
            if (!alive || !canvasAlive || this._destroyed || hotTrackClip.is_finalized?.())
                return;
            const showGlow = Boolean(hoverActive && this._hotTrackEnabled);
            const tileW = state.isMulti ? Math.max(10, state.width - 5) : state.width;
            hotTrackClip.width = Math.max(2, tileW - 2);
            hotTrackClip.opacity = state.isRunning ? (state.isFocused ? 230 : 245) : 225;
            hotTrackClip.visible = showGlow;
            if (showGlow)
                syncHotTrackPosition(pointerX);
        };

        // Cairo-sculpted Win7 Aero Glass Task Tile (structural chrome only — repaints ONLY on state/size changes!)
        // Hide offscreen Cairo canvas completely on idle unrunning pinned buttons so taskbar glass stays 100% seamless.
        const tileCanvas = new St.DrawingArea({
            width: state.width,
            height: btnH,
            x_expand: false,
            y_expand: false,
            reactive: false,
            visible: Boolean(state.isRunning),
        });

        const isCanvasUsable = () => {
            if (!alive || !canvasAlive || this._destroyed)
                return false;
            if (!container || container.is_finalized?.())
                return false;
            if (!tileCanvas || tileCanvas.is_finalized?.())
                return false;
            try {
                return tileCanvas.get_parent?.() === container;
            } catch (_e) {
                return false;
            }
        };

        tileCanvas.connect('destroy', () => {
            canvasAlive = false;
            alive = false;
        });

        tileCanvas.connect('repaint', (area) => {
            if (!isCanvasUsable())
                return;
            const cr = area.get_context();
            const [w, h] = area.get_surface_size();
            cr.setOperator(Cairo.Operator.CLEAR);
            cr.paint();
            cr.setOperator(Cairo.Operator.OVER);

            const isTriple = !state.isExpanded && (state.winCount || state.wins.length) >= 3;
            const stackPad = isTriple ? 8 : (state.isMulti ? 5 : 0);
            const tileW = Math.max(10, w - stackPad);
            const padY = 1;
            const tileH = Math.max(10, h - padY * 2);

            // Multi-window stacked glass right-edge card peek (authentic Win7 2-layer & 3-layer stack!)
            if (isTriple) {
                cr.save();
                drawRoundedRect(cr, tileW + 1.5, padY + 1.0, 5, tileH - 2, 2.5);
                cr.setSourceRGBA(1.0, 1.0, 1.0, state.isFocused ? 0.30 : 0.10);
                cr.fillPreserve();
                cr.setSourceRGBA(0.0, 0.06, 0.14, state.isFocused ? 0.56 : 0.30);
                cr.setLineWidth(1.0);
                cr.stroke();
                cr.restore();
            }
            if (state.isMulti) {
                cr.save();
                drawRoundedRect(cr, tileW - 2, padY + 0.5, 5, tileH - 1, 2.5);
                cr.setSourceRGBA(1.0, 1.0, 1.0, state.isFocused ? 0.44 : 0.14);
                cr.fillPreserve();
                cr.setSourceRGBA(0.0, 0.06, 0.14, state.isFocused ? 0.70 : 0.36);
                cr.setLineWidth(1.0);
                cr.stroke();
                cr.restore();
            }

            const launcherState = this._launcherWatcher?.getStateForApp?.(appId) || null;

            // Authentic Windows 7 TaskBand2::TaskItemButton state separation:
            //   1. Unrunning pinned hover (!state.isRunning && hoverActive):
            //      NO closed 4-sided glass box — ONLY subtle vertically-fading etched left/right
            //      side borders (aero.msstyles IMAGE_1014 frames 8-9); Hot-Track glow is GPU-composited
            //      on `hotTrackSprite` below with zero per-motion Cairo repaints.
            //   2. Inactive running (state.isRunning && !state.isFocused):
            //      Translucent closed glass tile with restrained hover lift (frames 1-2).
            //   3. Focused active (state.isRunning && state.isFocused):
            //      Luminous frosted crystal highlight tile with bright double inner bevel (frames 4-5).
            if (!state.isRunning && hoverActive) {
                // Vertically-fading 2px etched left & right borders (fade to 0 at top/bottom, peak at vertical center)
                const edgeTop = padY + 2;
                const edgeBot = Math.max(edgeTop + 4, padY + tileH - 2);
                const darkEdge = new Cairo.LinearGradient(0, edgeTop, 0, edgeBot);
                darkEdge.addColorStopRGBA(0.00, 0.0, 0.02, 0.06, 0.00);
                darkEdge.addColorStopRGBA(0.18, 0.0, 0.02, 0.06, 0.10);
                darkEdge.addColorStopRGBA(0.50, 0.0, 0.02, 0.06, 0.28);
                darkEdge.addColorStopRGBA(0.82, 0.0, 0.02, 0.06, 0.10);
                darkEdge.addColorStopRGBA(1.00, 0.0, 0.02, 0.06, 0.00);

                const lightEdge = new Cairo.LinearGradient(0, edgeTop, 0, edgeBot);
                lightEdge.addColorStopRGBA(0.00, 1.0, 1.0, 1.0, 0.00);
                lightEdge.addColorStopRGBA(0.18, 1.0, 1.0, 1.0, 0.13);
                lightEdge.addColorStopRGBA(0.50, 1.0, 1.0, 1.0, 0.36);
                lightEdge.addColorStopRGBA(0.82, 1.0, 1.0, 1.0, 0.13);
                lightEdge.addColorStopRGBA(1.00, 1.0, 1.0, 1.0, 0.00);

                cr.setLineWidth(1.0);
                // Left etched pair: outer dark (x=0.5) + inner soft white (x=1.5)
                cr.setSource(darkEdge);
                cr.moveTo(0.5, edgeTop);
                cr.lineTo(0.5, edgeBot);
                cr.stroke();

                cr.setSource(lightEdge);
                cr.moveTo(1.5, edgeTop);
                cr.lineTo(1.5, edgeBot);
                cr.stroke();

                // Right etched pair: inner dark (x=tileW-1.5) + outer soft white (x=tileW-0.5)
                cr.setSource(darkEdge);
                cr.moveTo(tileW - 1.5, edgeTop);
                cr.lineTo(tileW - 1.5, edgeBot);
                cr.stroke();

                cr.setSource(lightEdge);
                cr.moveTo(tileW - 0.5, edgeTop);
                cr.lineTo(tileW - 0.5, edgeBot);
                cr.stroke();
            } else if (state.isRunning) {
                cr.save();
                drawRoundedRect(cr, 0.5, padY + 0.5, tileW - 1, tileH - 1, 3.0);
                cr.clip();

                // Strong visual hierarchy:
                //   - Active focused: luminous milky-white upper glass gloss + bright backlit crystal lower body
                //   - Inactive running: airy, low-contrast translucent glass that recedes behind the active tile
                const baseGrad = new Cairo.LinearGradient(0, padY, 0, padY + tileH);
                if (state.isFocused) {
                    baseGrad.addColorStopRGBA(0.00, 1.00, 1.00, 1.00, 0.82);
                    baseGrad.addColorStopRGBA(0.24, 0.96, 0.99, 1.00, 0.62);
                    baseGrad.addColorStopRGBA(0.47, 0.88, 0.96, 1.00, 0.46);
                    baseGrad.addColorStopRGBA(0.50, 0.68, 0.84, 0.98, 0.34);
                    baseGrad.addColorStopRGBA(0.82, 0.80, 0.92, 1.00, 0.42);
                    baseGrad.addColorStopRGBA(1.00, 0.94, 0.98, 1.00, 0.58);
                } else {
                    baseGrad.addColorStopRGBA(0.00, 1.00, 1.00, 1.00, hoverActive ? 0.28 : 0.18);
                    baseGrad.addColorStopRGBA(0.46, 0.92, 0.97, 1.00, hoverActive ? 0.12 : 0.06);
                    baseGrad.addColorStopRGBA(0.50, 0.04, 0.10, 0.20, hoverActive ? 0.12 : 0.10);
                    baseGrad.addColorStopRGBA(1.00, 0.76, 0.88, 1.00, hoverActive ? 0.16 : 0.08);
                }
                cr.setSource(baseGrad);
                cr.paint();

                // Active tile backlit bottom-center crystal radiance
                if (state.isFocused) {
                    const cx = tileW * 0.5;
                    const cy = padY + tileH * 0.95;
                    const rad = Math.max(tileH * 1.15, Math.min(tileW * 0.58, 96 * stageScale));
                    const activeBloom = new Cairo.RadialGradient(cx, cy, 1, cx, cy, rad);
                    activeBloom.addColorStopRGBA(0.00, 1.00, 1.00, 1.00, 0.28);
                    activeBloom.addColorStopRGBA(0.55, 0.90, 0.97, 1.00, 0.10);
                    activeBloom.addColorStopRGBA(1.00, 1.00, 1.00, 1.00, 0.00);
                    cr.setSource(activeBloom);
                    cr.paint();
                }

                // Restrained upper specular sheen when hovering running tiles
                if (hoverActive && this._hotTrackEnabled) {
                    const topSheen = new Cairo.LinearGradient(0, padY, 0, padY + tileH * 0.50);
                    topSheen.addColorStopRGBA(0.0, 1, 1, 1, state.isFocused ? 0.44 : 0.30);
                    topSheen.addColorStopRGBA(1.0, 1, 1, 1, 0.04);
                    cr.setSource(topSheen);
                    cr.rectangle(0, padY, tileW, tileH * 0.48);
                    cr.fill();
                }
                cr.restore();

                // Inner specular reflection:
                //   - Active focused: crisp 4-sided pure-white inner frame + soft inner catchlight
                //   - Inactive running hover: subtle brighter inner rim, clearly weaker than active tile
                //   - Inactive running idle: light translucent perimeter + fine 1px top highlight line
                if (state.isFocused) {
                    drawRoundedRect(cr, 2.5, padY + 2.5, Math.max(2, tileW - 5), Math.max(2, tileH - 5), 1.6);
                    cr.setSourceRGBA(1.0, 1.0, 1.0, 0.34);
                    cr.setLineWidth(1.0);
                    cr.stroke();

                    drawRoundedRect(cr, 1.5, padY + 1.5, tileW - 3, tileH - 3, 2.2);
                    cr.setSourceRGBA(1.0, 1.0, 1.0, hoverActive ? 0.98 : 0.95);
                    cr.setLineWidth(1.15);
                    cr.stroke();
                } else if (hoverActive) {
                    drawRoundedRect(cr, 1.5, padY + 1.5, tileW - 3, tileH - 3, 2.2);
                    cr.setSourceRGBA(1.0, 1.0, 1.0, 0.52);
                    cr.setLineWidth(1.0);
                    cr.stroke();

                    cr.setSourceRGBA(1.0, 1.0, 1.0, 0.78);
                    cr.setLineWidth(1.0);
                    cr.moveTo(2.5, padY + 1.5);
                    cr.lineTo(Math.max(2.5, tileW - 2.5), padY + 1.5);
                    cr.stroke();
                } else {
                    // Ultra-faint side/bottom rim so inactive tiles stay light & translucent
                    drawRoundedRect(cr, 1.5, padY + 1.5, tileW - 3, tileH - 3, 2.2);
                    cr.setSourceRGBA(1.0, 1.0, 1.0, 0.14);
                    cr.setLineWidth(1.0);
                    cr.stroke();

                    // Fine 1px bright top highlight line only
                    cr.setSourceRGBA(1.0, 1.0, 1.0, 0.54);
                    cr.setLineWidth(1.0);
                    cr.moveTo(2.5, padY + 1.5);
                    cr.lineTo(Math.max(2.5, tileW - 2.5), padY + 1.5);
                    cr.stroke();
                }

                // Outer crisp 1px dark rim (strong on active, moderate on running hover, soft on inactive idle)
                drawRoundedRect(cr, 0.5, padY + 0.5, tileW - 1, tileH - 1, 3.0);
                cr.setSourceRGBA(0.0, 0.05, 0.14, state.isFocused ? 0.78 : (hoverActive ? 0.52 : 0.36));
                cr.setLineWidth(1.0);
                cr.stroke();
            }

            // M20 TB-07: Taskbar button progress bar overlay (normal green / paused amber / error crimson / indeterminate)
            if (launcherState?.progressVisible) {
                const pVal = launcherState.state === 'indeterminate'
                    ? 0.42
                    : Math.max(0.03, Math.min(1.0, Number(launcherState.progress) || 0));
                const fillW = Math.max(4, Math.round((tileW - 4) * pVal));
                let cTop = [0.22, 0.88, 0.32, 0.62];
                let cBot = [0.06, 0.60, 0.16, 0.72];
                if (launcherState.state === 'paused') {
                    cTop = [0.98, 0.82, 0.18, 0.68];
                    cBot = [0.84, 0.58, 0.04, 0.76];
                } else if (launcherState.state === 'error') {
                    cTop = [0.96, 0.30, 0.24, 0.70];
                    cBot = [0.74, 0.10, 0.08, 0.80];
                }
                cr.save();
                drawRoundedRect(cr, 2, padY + 2, fillW, tileH - 4, 2.0);
                const pGrad = new Cairo.LinearGradient(0, padY + 2, 0, padY + tileH - 2);
                pGrad.addColorStopRGBA(0.0, cTop[0], cTop[1], cTop[2], cTop[3]);
                pGrad.addColorStopRGBA(1.0, cBot[0], cBot[1], cBot[2], cBot[3]);
                cr.setSource(pGrad);
                cr.fill();
                cr.restore();
            }

            // Win7 FlashWindowEx smooth timed amber flash pulse cadence (5 smooth pulses -> steady warm hold)
            const curUrgent = computeIsUrgent();
            if (curUrgent && urgentFlashLevel > 0.01) {
                const lvl = Math.max(0.0, Math.min(1.0, urgentFlashLevel));
                cr.save();
                drawRoundedRect(cr, 1, padY + 1, tileW - 2, tileH - 2, 2.5);
                const uGrad = new Cairo.LinearGradient(0, padY + 1, 0, padY + tileH - 1);
                uGrad.addColorStopRGBA(0.0, 1.0, 0.78, 0.34, 0.84 * lvl);
                uGrad.addColorStopRGBA(0.5, 0.96, 0.50, 0.08, 0.72 * lvl);
                uGrad.addColorStopRGBA(1.0, 1.0, 0.66, 0.18, 0.82 * lvl);
                cr.setSource(uGrad);
                cr.fill();
                cr.restore();
            }

            cr.$dispose();
        });
        container.add_child(hotTrackClip);
        container.add_child(tileCanvas);
        container.add_child(badgeLabel);

        const syncUrgentFlashPulse = () => {
            const urgentNow = computeIsUrgent();
            if (urgentNow) {
                if (!urgentActivePrev) {
                    urgentActivePrev = true;
                    urgentFlashElapsedMs = 0;
                    urgentFlashLevel = 0.25;
                    stopUrgentFlashTimer();
                    const totalPulseMs = WIN7_FLASH_PULSE_CYCLES * WIN7_FLASH_HALF_CYCLE_MS * 2;
                    urgentFlashTimerId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, WIN7_FLASH_FRAME_MS, () => {
                        if (!alive || !canvasAlive || this._destroyed || !computeIsUrgent()) {
                            urgentFlashTimerId = 0;
                            urgentActivePrev = false;
                            urgentFlashLevel = 0;
                            if (isCanvasUsable() && tileCanvas.visible)
                                tileCanvas.queue_repaint();
                            return GLib.SOURCE_REMOVE;
                        }
                        urgentFlashElapsedMs += WIN7_FLASH_FRAME_MS;
                        if (urgentFlashElapsedMs >= totalPulseMs) {
                            // Win7 FlashWindowEx settles into solid warm amber glow after 5 pulses
                            urgentFlashLevel = 0.86;
                            urgentFlashTimerId = 0;
                            if (isCanvasUsable()) {
                                tileCanvas.visible = true;
                                tileCanvas.queue_repaint();
                            }
                            return GLib.SOURCE_REMOVE;
                        }
                        const phase = Math.PI * (urgentFlashElapsedMs / WIN7_FLASH_HALF_CYCLE_MS);
                        urgentFlashLevel = 0.18 + 0.82 * (0.5 - 0.5 * Math.cos(phase));
                        if (isCanvasUsable()) {
                            tileCanvas.visible = true;
                            tileCanvas.queue_repaint();
                        }
                        return GLib.SOURCE_CONTINUE;
                    });
                }
            } else if (urgentActivePrev || urgentFlashLevel > 0) {
                urgentActivePrev = false;
                urgentFlashLevel = 0;
                urgentFlashElapsedMs = 0;
                stopUrgentFlashTimer();
            }
            return urgentNow;
        };

        const syncLauncherVisual = () => {
            const st = this._launcherWatcher?.getStateForApp?.(appId) || null;
            if (st?.countVisible && st.count > 0) {
                badgeLabel.text = st.count > 99 ? '99+' : String(st.count);
                badgeLabel.visible = true;
            } else {
                badgeLabel.visible = false;
            }
            const urgentNow = syncUrgentFlashPulse();
            if (isCanvasUsable()) {
                if (st?.progressVisible || urgentNow)
                    tileCanvas.visible = true;
                if (tileCanvas.visible)
                    tileCanvas.queue_repaint();
            }
        };
        container._aeroIsUrgent = computeIsUrgent;
        container._aeroSyncLauncherState = syncLauncherVisual;
        syncLauncherVisual();

        let contentWrap = null;
        let titleLabel = null;
        const resolveWindowTitle = () => {
            const w = state.singleWin || state.wins[0] || null;
            const raw = w?.get_title?.();
            return (raw && raw.trim().length > 0) ? raw.trim() : (app.get_name() || this._t('start.appFallback'));
        };

        const syncExpandedLayout = (wPx) => {
            if (!isExpanded || !contentWrap || !titleLabel)
                return;
            const showLabel = wPx >= labelHideThreshold;
            titleLabel.visible = showLabel;
            if (showLabel) {
                contentWrap.remove_style_class_name('aero7-task-btn-expanded-compact');
                contentWrap.x_align = Clutter.ActorAlign.FILL;
            } else {
                contentWrap.add_style_class_name('aero7-task-btn-expanded-compact');
                contentWrap.x_align = Clutter.ActorAlign.CENTER;
            }
        };

        const bindTitleSignal = (win) => {
            if (!isExpanded || !titleLabel)
                return;
            if (win === titleWin)
                return;
            disconnectTitleSignal();
            if (!win)
                return;
            try {
                titleWin = win;
                titleSigId = win.connect('notify::title', () => {
                    if (!alive || !titleLabel)
                        return;
                    const nextTitle = resolveWindowTitle();
                    if (titleLabel.text !== nextTitle)
                        titleLabel.text = nextTitle;
                });
            } catch (_e) {
                titleWin = null;
                titleSigId = 0;
            }
        };

        if (isExpanded) {
            contentWrap = new St.BoxLayout({
                style_class: 'aero7-task-btn-expanded-inner',
                orientation: Clutter.Orientation.HORIZONTAL,
                width: state.width,
                height: btnH,
                x_expand: false,
                y_expand: false,
                x_align: Clutter.ActorAlign.FILL,
                y_align: Clutter.ActorAlign.CENTER,
                clip_to_allocation: true,
            });
            const iconHolder = new St.Bin({
                style_class: 'aero7-task-btn-expanded-icon',
                x_expand: false,
                y_expand: false,
                x_align: Clutter.ActorAlign.CENTER,
                y_align: Clutter.ActorAlign.CENTER,
                child: app.create_icon_texture(iconPx),
            });
            titleLabel = new St.Label({
                style_class: metrics.isDense2k
                    ? 'aero7-task-btn-label aero7-task-btn-label-125'
                    : 'aero7-task-btn-label',
                text: resolveWindowTitle(),
                x_expand: true,
                y_expand: false,
                x_align: Clutter.ActorAlign.START,
                y_align: Clutter.ActorAlign.CENTER,
            });
            titleLabel.clutter_text.ellipsize = Pango.EllipsizeMode.END;
            titleLabel.clutter_text.single_line_mode = true;
            titleLabel.clutter_text.line_wrap = false;

            contentWrap.add_child(iconHolder);
            contentWrap.add_child(titleLabel);
            syncExpandedLayout(state.width);
            bindTitleSignal(state.singleWin);
            container.add_child(contentWrap);
        } else {
            // Crisp proportional application icon centered over sculpted glass tile (fixed size, no x_expand!)
            contentWrap = new St.Bin({
                width: state.width,
                height: btnH,
                x_expand: false,
                y_expand: false,
                x_align: Clutter.ActorAlign.CENTER,
                y_align: Clutter.ActorAlign.CENTER,
                style: state.isMulti ? 'padding-right: 4px;' : '',
                child: app.create_icon_texture(iconPx),
            });
            container.add_child(contentWrap);
        }

        container._aeroUpdate = (nextWins, nextRunning, nextFocused, nextWidth = null) => {
            if (!isCanvasUsable())
                return false;
            const nextMulti = !state.isExpanded && nextWins.length > 1;
            const prevWins = state.wins;
            const winsChanged =
                nextWins.length !== prevWins.length ||
                nextWins.some((w, idx) => w !== prevWins[idx]);
            const resolvedW = Number.isFinite(nextWidth) && nextWidth > 0
                ? Math.round(nextWidth)
                : (state.isExpanded ? state.width : (nextMulti ? multiW : baseW));
            const widthChanged = resolvedW !== state.width || nextMulti !== state.isMulti;
            const nextWinCount = state.isExpanded ? 1 : nextWins.length;
            const visualChanged =
                nextRunning !== state.isRunning ||
                nextFocused !== state.isFocused ||
                nextMulti !== state.isMulti ||
                nextWinCount !== state.winCount ||
                widthChanged;

            state.wins = nextWins;
            if (state.isExpanded)
                state.singleWin = nextWins[0] || null;
            state.isRunning = nextRunning;
            state.isFocused = nextFocused;
            state.isMulti = nextMulti;
            state.winCount = nextWinCount;
            state.width = resolvedW;
            container._aeroWindows = nextWins;

            if (widthChanged) {
                container.width = resolvedW;
                tileCanvas.width = resolvedW;
                if (contentWrap && !contentWrap.is_finalized?.())
                    contentWrap.width = resolvedW;
                if (!state.isExpanded && contentWrap && !contentWrap.is_finalized?.())
                    contentWrap.style = nextMulti ? 'padding-right: 4px;' : '';
                if (state.isExpanded)
                    syncExpandedLayout(resolvedW);
            }
            if (state.isExpanded && titleLabel && !titleLabel.is_finalized?.()) {
                bindTitleSignal(state.singleWin);
                const nextTitle = resolveWindowTitle();
                if (titleLabel.text !== nextTitle)
                    titleLabel.text = nextTitle;
            }
            if (isCanvasUsable()) {
                const urgentNow = syncUrgentFlashPulse();
                tileCanvas.visible = Boolean(state.isRunning || hoverActive || urgentNow);
                syncHotTrackVisibility();
                if ((visualChanged || urgentNow) && tileCanvas.visible)
                    tileCanvas.queue_repaint();
            }

            return winsChanged || widthChanged;
        };

        let wasPeekOpenOnPress = false;
        container.connect('enter-event', (_actor, event) => {
            if (!isCanvasUsable())
                return Clutter.EVENT_PROPAGATE;
            hoverActive = true;
            tileCanvas.visible = true;
            const [sx] = event.get_coords();
            const [ax] = container.get_transformed_position();
            pointerX = sx - ax;
            lastPaintedX = pointerX;
            syncHotTrackVisibility();
            tileCanvas.queue_repaint();
            this._cancelPeekHoverTimer();
            if (state.isRunning) {
                const peekKey = `${monitor?.index ?? 0}:${itemKey}`;
                const openPeekNow = () => {
                    if (!alive || this._destroyed || !hoverActive || !state.isRunning)
                        return;
                    if (this._lastPeekApp === app && this._lastPeekKey !== peekKey)
                        this._peekManager.hideThumbnailsImmediate();
                    this._lastPeekApp = app;
                    this._lastPeekKey = peekKey;
                    this._peekManager.showForApp(app, container, {
                        monitorIndex: filterMonitorIndex !== null ? filterMonitorIndex : monitor?.index,
                        windows: state.wins,
                    });
                };
                // Authentic Win7 taskbar hover timing: 0ms when switching between already-open Peek groups,
                // 380ms initial dwell delay before popping up from idle.
                if (this._peekManager.isPopupVisible) {
                    openPeekNow();
                } else {
                    this._peekHoverTimerId = GLib.timeout_add(
                        GLib.PRIORITY_DEFAULT,
                        WIN7_TASKBAR_HOVER_DELAY_MS,
                        () => {
                            this._peekHoverTimerId = 0;
                            openPeekNow();
                            return GLib.SOURCE_REMOVE;
                        }
                    );
                }
            }
            return Clutter.EVENT_PROPAGATE;
        });

        container.connect('motion-event', (_actor, event) => {
            if (!isCanvasUsable())
                return Clutter.EVENT_PROPAGATE;
            const [sx, sy] = event.get_coords();
            if (pressActive && !dragConsumed) {
                const dx = sx - pressStartX;
                const dy = sy - pressStartY;
                const pos = this._getTaskbarPosition();
                const pullTowardDesktop = pos === 'top' ? dy : -dy;
                // M20 TB-08: Authentic Win7 drag-upwards Jump List gesture
                if (pullTowardDesktop >= 28 && Math.abs(dy) > Math.abs(dx)) {
                    dragConsumed = true;
                    pressActive = false;
                    this._openJumpList(app, state.wins, container, monitor);
                    return Clutter.EVENT_STOP;
                }
                // M20 TB-04: Horizontal drag-to-reorder visual feedback
                if (Math.abs(dx) >= 18) {
                    container.translation_x = Math.max(-180, Math.min(180, dx));
                    return Clutter.EVENT_STOP;
                }
            }
            if (!hoverActive || !this._hotTrackEnabled)
                return Clutter.EVENT_PROPAGATE;
            const [ax] = container.get_transformed_position();
            const nextX = Math.round(sx - ax);
            if (Math.abs(nextX - lastPaintedX) < 1)
                return Clutter.EVENT_PROPAGATE;
            pointerX = nextX;
            lastPaintedX = nextX;
            // Pure GPU translation — zero CPU Cairo repaint on mouse motion!
            syncHotTrackPosition(nextX);
            return Clutter.EVENT_PROPAGATE;
        });

        container.connect('leave-event', () => {
            hoverActive = false;
            lastPaintedX = -9999;
            this._cancelPeekHoverTimer();
            syncHotTrackVisibility();
            if (isCanvasUsable() && tileCanvas && !tileCanvas.is_finalized?.()) {
                try {
                    const st = this._launcherWatcher?.getStateForApp?.(appId) || null;
                    tileCanvas.visible = Boolean(state.isRunning || st?.progressVisible || computeIsUrgent());
                    if (tileCanvas.visible)
                        tileCanvas.queue_repaint();
                } catch (_e) {
                    canvasAlive = false;
                }
            }
            if (alive && state.isRunning && !this._destroyed)
                this._peekManager.notifyTriggerLeave();
            return Clutter.EVENT_PROPAGATE;
        });

        container.connect('button-press-event', (_actor, event) => {
            const btn = event.get_button();
            const mods = event.get_state?.() ?? 0;
            const shiftHeld = Boolean(mods & Clutter.ModifierType.SHIFT_MASK);
            this._cancelPeekHoverTimer();
            this._startMenu.close();
            this._closeFlyout();
            const peekKey = `${monitor?.index ?? 0}:${itemKey}`;
            wasPeekOpenOnPress = Boolean(this._peekManager.isPopupVisible && this._lastPeekKey === peekKey);
            this._lastPeekApp = null;
            this._lastPeekKey = null;
            this._peekManager.hideThumbnailsImmediate();

            const curWins = state.wins;
            if (btn === 3) {
                // Authentic Win7 Shift+Right-Click opens classic Win32 Window System Menu
                if (shiftHeld && curWins.length > 0) {
                    const targetWin = state.singleWin || curWins.find(w => w.has_focus?.()) || curWins[0];
                    const [sx, sy] = event.get_coords();
                    openWindowSystemMenu(targetWin, sx, sy, this._settings, {
                        onClose: () => {
                            if (this._isTaskbarAutoHide())
                                this._scheduleAutoHideBar(450);
                        },
                    });
                    return Clutter.EVENT_STOP;
                }
                this._openJumpList(app, curWins, container, monitor);
                return Clutter.EVENT_STOP;
            }
            if (btn === 2) {
                app.open_new_window(-1);
                return Clutter.EVENT_STOP;
            }
            if (btn === 1) {
                const [sx, sy] = event.get_coords();
                pressStartX = sx;
                pressStartY = sy;
                pressActive = true;
                dragConsumed = false;
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });

        container.connect('button-release-event', (_actor, event) => {
            if (event.get_button() !== 1 || !pressActive)
                return Clutter.EVENT_PROPAGATE;
            pressActive = false;
            const [sx] = event.get_coords();
            const dx = sx - pressStartX;
            container.translation_x = 0;

            if (dragConsumed) {
                dragConsumed = false;
                return Clutter.EVENT_STOP;
            }
            if (Math.abs(dx) >= 24) {
                const slots = this._primarySlotItems || [];
                const curSlotIdx = slots.findIndex(it => it.key === itemKey);
                if (curSlotIdx >= 0) {
                    const deltaSlots = Math.round(dx / Math.max(36, state.width));
                    if (deltaSlots !== 0)
                        this._reorderFavoriteApp(appId, curSlotIdx + deltaSlots);
                }
                return Clutter.EVENT_STOP;
            }

            const mods = event.get_state?.() ?? 0;
            const shiftHeld = Boolean(mods & Clutter.ModifierType.SHIFT_MASK);
            if (shiftHeld) {
                // Authentic Win7 Shift+Click always launches a new instance of the app
                try {
                    if (typeof app.open_new_window === 'function')
                        app.open_new_window(-1);
                    else
                        app.activate();
                } catch (_e) {
                    app.activate?.();
                }
                wasPeekOpenOnPress = false;
                return Clutter.EVENT_STOP;
            }

            const curWins = state.wins;
            if (!state.isRunning) {
                app.activate();
            } else if (curWins.length === 1) {
                const w = curWins[0];
                if (w.has_focus() && !w.minimized)
                    w.minimize();
                else
                    Main.activateWindow(w);
            } else {
                const ctrlHeld = Boolean(mods & Clutter.ModifierType.CONTROL_MASK);
                if (ctrlHeld) {
                    // Authentic Win7 Ctrl+Click: cycle straight through group windows
                    const activeIdx = curWins.findIndex(w => w.has_focus());
                    const nextWin = curWins[(activeIdx + 1) % curWins.length];
                    Main.activateWindow(nextWin);
                } else if (!wasPeekOpenOnPress) {
                    // Authentic Win7 multi-window click: toggle Aero Peek thumbnail strip
                    const peekKey = `${monitor?.index ?? 0}:${itemKey}`;
                    this._lastPeekApp = app;
                    this._lastPeekKey = peekKey;
                    this._peekManager.showForApp(app, container, {
                        monitorIndex: filterMonitorIndex !== null ? filterMonitorIndex : monitor?.index,
                        windows: curWins,
                    });
                }
            }
            wasPeekOpenOnPress = false;
            return Clutter.EVENT_STOP;
        });

        return container;
    }

    /**
     * Right-click Aero7 Glass Jump List on taskbar app buttons
     */
    _openJumpList(app, wins, anchor, targetMonitor = null) {
        this._taskbarMenus?.openJumpList(app, wins, anchor, targetMonitor);
    }

    _openTaskbarContextMenu(clickX, targetMonitor = null) {
        this._taskbarMenus?.openTaskbarContextMenu(clickX, targetMonitor);
    }

    _openTrayQuickMenu(kind, anchor, items, targetMonitor = null) {
        this._taskbarMenus?.openTrayQuickMenu(kind, anchor, items, targetMonitor);
    }

    _openShowDesktopContextMenu(anchor, targetMonitor = null) {
        this._taskbarMenus?.openShowDesktopContextMenu(anchor, targetMonitor);
    }

    _updatePinnedSniTray(summary) {
        if (this._destroyed || !this._pinnedSniBox)
            return;
        const items = Array.isArray(summary?.items) ? summary.items : [];
        const pinnedItems = items.filter(item => item && item.pinned);
        const prevVisible = this._pinnedSniBox.visible;
        const prevCount = this._pinnedSniBox.get_n_children();

        this._pinnedSniBox.destroy_all_children();
        this._pinnedSniBox.visible = pinnedItems.length > 0;

        const monitor = Main.layoutManager.primaryMonitor;
        const metrics = getMonitorMetrics(monitor, this._settings);
        const trayIconPx = metrics.trayIconSize;

        for (const item of pinnedItems) {
            const iconActor = createSniIconActor(item, trayIconPx, metrics.toStage(16), 'aero7-tray-icon-img');
            const btn = new St.Button({
                style_class: 'aero7-tray-icon-btn aero7-tray-sni-pinned-btn',
                child: iconActor,
                y_align: Clutter.ActorAlign.CENTER,
                accessible_name: item.label || item.stableId || 'Tray',
            });
            btn.connect('button-press-event', (_actor, event) => {
                this._startMenu.close();
                const button = event.get_button();
                const [ex, ey] = event.get_coords();
                const px = Math.round(ex);
                const py = Math.round(ey);
                if (button === 3) {
                    this._hiddenIconsFlyout?.openSniItemMenu(item, btn);
                    return Clutter.EVENT_STOP;
                }
                if (button === 2) {
                    this._closeFlyout();
                    this._hiddenIconsFlyout?.secondaryActivateSniItem(item, px, py);
                    return Clutter.EVENT_STOP;
                }
                if (button === 1) {
                    if (item.itemIsMenu) {
                        this._hiddenIconsFlyout?.openSniItemMenu(item, btn);
                    } else {
                        this._closeFlyout();
                        this._hiddenIconsFlyout?.activateSniItem(item, px, py);
                    }
                    return Clutter.EVENT_STOP;
                }
                return Clutter.EVENT_PROPAGATE;
            });
            this._pinnedSniBox.add_child(btn);
        }

        if ((prevVisible !== this._pinnedSniBox.visible || prevCount !== pinnedItems.length) &&
            this._combineMode !== 'always') {
            this._scheduleRefresh();
        }
    }

    _applyTrayIcon(iconWidget, gicon, fallbackSymbolic) {
        if (!iconWidget || iconWidget.is_finalized?.())
            return;
        if (gicon) {
            iconWidget.icon_name = null;
            iconWidget.gicon = gicon;
        } else {
            iconWidget.gicon = null;
            iconWidget.icon_name = fallbackSymbolic;
        }
    }

    _updateVolumeTrayState(state) {
        if (this._destroyed || !state)
            return;
        if (this._volBtn) {
            if (state.muted || !state.available)
                this._volBtn.add_style_class_name('aero7-tray-muted');
            else
                this._volBtn.remove_style_class_name('aero7-tray-muted');
        }
        if (this._volIcon) {
            const vs = this._assets.trayVolStates || {};
            let sprite = null;
            let sym = 'audio-volume-high-symbolic';
            if (!state.available) {
                sprite = vs.err || vs.muted || null;
                sym = 'audio-volume-muted-symbolic';
            } else if (state.muted) {
                sprite = vs.muted || null;
                sym = 'audio-volume-muted-symbolic';
            } else if (state.volume <= 0) {
                sprite = vs[0] || vs.muted || null;
                sym = 'audio-volume-muted-symbolic';
            } else if (state.volume < 34) {
                sprite = vs[1] || this._assets.trayVolume || null;
                sym = 'audio-volume-low-symbolic';
            } else if (state.volume < 68) {
                sprite = vs[2] || this._assets.trayVolume || null;
                sym = 'audio-volume-medium-symbolic';
            } else {
                sprite = vs[3] || this._assets.trayVolume || null;
                sym = 'audio-volume-high-symbolic';
            }
            this._applyTrayIcon(this._volIcon, sprite, sym);
        }
    }

    _updateNetworkTrayState(state) {
        if (this._destroyed || !state)
            return;
        if (this._netBtn) {
            if (!state.available || !state.connected)
                this._netBtn.add_style_class_name('aero7-tray-offline');
            else
                this._netBtn.remove_style_class_name('aero7-tray-offline');
        }
        if (this._netIcon) {
            const ns = this._assets.trayNetStates || {};
            let sprite = null;
            let sym = 'network-offline-symbolic';
            if (!state.available || !state.connected) {
                sprite = ns.offline || ns.wifiOffline || null;
                sym = 'network-offline-symbolic';
            } else if (state.wired) {
                sprite = state.limited
                    ? (ns.wiredWarn || ns.warn || ns.wired || this._assets.trayNetwork || null)
                    : (ns.wired || this._assets.trayNetwork || null);
                sym = 'network-wired-symbolic';
            } else if (state.limited) {
                sprite = ns.wifiWarn || ns.warn || ns.wifi2 || this._assets.trayNetwork || null;
                sym = 'network-wireless-acquiring-symbolic';
            } else if (state.signal >= 80) {
                sprite = ns.wifi4 || this._assets.trayNetwork || null;
                sym = 'network-wireless-signal-excellent-symbolic';
            } else if (state.signal >= 60) {
                sprite = ns.wifi3 || this._assets.trayNetwork || null;
                sym = 'network-wireless-signal-good-symbolic';
            } else if (state.signal >= 40) {
                sprite = ns.wifi2 || this._assets.trayNetwork || null;
                sym = 'network-wireless-signal-ok-symbolic';
            } else if (state.signal >= 20) {
                sprite = ns.wifi1 || this._assets.trayNetwork || null;
                sym = 'network-wireless-signal-weak-symbolic';
            } else {
                sprite = ns.wifi0 || this._assets.trayNetwork || null;
                sym = 'network-wireless-signal-none-symbolic';
            }
            this._applyTrayIcon(this._netIcon, sprite, sym);
        }
    }

    _updateActionCenterTrayState(state) {
        if (this._destroyed || !state)
            return;
        const count = Number(state.count) || 0;
        if (this._actionBadge) {
            this._actionBadge.text = count > 9 ? '9+' : String(count);
            this._actionBadge.visible = count > 0;
        }
        if (this._actionBtn) {
            if (state.dnd)
                this._actionBtn.add_style_class_name('aero7-tray-dnd');
            else
                this._actionBtn.remove_style_class_name('aero7-tray-dnd');
        }
        if (this._actionIcon) {
            const acs = this._assets.trayAcStates || {};
            let sprite = null;
            if (state.dnd)
                sprite = acs.snooze || acs.ok || this._assets.trayActionCenter || null;
            else if (Number(state.criticalCount) > 0)
                sprite = acs.err || acs.warn || acs.ok || this._assets.trayActionCenter || null;
            else if (count > 0)
                sprite = acs.warn || acs.ok || this._assets.trayActionCenter || null;
            else
                sprite = acs.ok || this._assets.trayActionCenter || null;
            this._applyTrayIcon(this._actionIcon, sprite, 'emblem-important-symbolic');
        }
    }

    _updateBatteryTrayState(state) {
        if (this._destroyed || !state)
            return;
        let visChanged = false;
        if (this._batteryBtn) {
            const nextVis = Boolean(state.hasBattery);
            visChanged = this._batteryBtn.visible !== nextVis;
            this._batteryBtn.visible = nextVis;
            if (state.hasBattery && state.low)
                this._batteryBtn.add_style_class_name('aero7-tray-battery-low');
            else
                this._batteryBtn.remove_style_class_name('aero7-tray-battery-low');
            if (state.hasBattery)
                this._batteryBtn.accessible_name = `${state.percent}% (${state.status})`;
        }
        if (this._batteryIcon && state.hasBattery) {
            const frames = this._assets.trayBatStates || [];
            const frameIdx = Number.isInteger(state.spriteFrame)
                ? state.spriteFrame
                : computeBatterySpriteFrameIndex(state);
            const sprite = (frameIdx >= 0 && frameIdx < frames.length) ? frames[frameIdx] : null;
            this._applyTrayIcon(
                this._batteryIcon,
                sprite,
                state.iconName || 'battery-level-100-charged-symbolic'
            );
        }
        if (visChanged && this._combineMode !== 'always')
            this._scheduleRefresh();
    }

    _updateInputMethodTrayState(state) {
        if (this._destroyed || !state)
            return;
        let visChanged = false;
        if (this._imeBtn) {
            const nextVis = Boolean(state.available);
            visChanged = this._imeBtn.visible !== nextVis;
            this._imeBtn.visible = nextVis;
            if (state.displayName)
                this._imeBtn.accessible_name = state.displayName;
        }
        if (this._imeLabel && state.shortCode)
            this._imeLabel.text = state.shortCode;
        if (visChanged && this._combineMode !== 'always')
            this._scheduleRefresh();
    }

    _launchTaskManager() {
        try {
            const localBin = GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin', 'aero7-taskmgr']);
            if (GLib.file_test(localBin, GLib.FileTest.IS_EXECUTABLE)) {
                GLib.spawn_async(null, [localBin], null, GLib.SpawnFlags.DEFAULT, null);
                return;
            }
            const app = this._appSystem.lookup_app('org.aero7.TaskManager.desktop');
            if (app) {
                app.activate();
                return;
            }
            GLib.spawn_command_line_async('gnome-system-monitor');
        } catch (e) {
            logError(e, '[Aero7-Glass] Could not launch Task Manager');
        }
    }

    _toggleAnalogClockFlyout(targetMonitor = null) {
        this._clockFlyout?.toggle(targetMonitor);
    }

    /**
     * Toggle Win7 Action Center (Notifications + Quick Actions) Flyout
     */
    _toggleGlassControlsFlyout() {
        this._actionCenterFlyout?.toggle(this._actionBtn);
    }

    _closeAllFlyoutsExcept(except = null) {
        if (except !== 'clock')
            this._clockFlyout?.close();
        if (except !== 'menus')
            this._taskbarMenus?.close();
        if (except !== 'volume')
            this._volumeFlyout?.close();
        if (except !== 'network')
            this._networkFlyout?.close();
        if (except !== 'actionCenter')
            this._actionCenterFlyout?.close();
        if (except !== 'hiddenIcons')
            this._hiddenIconsFlyout?.close();
        if (except !== 'battery')
            this._batteryTray?.close();
        if (except !== 'ime')
            this._inputMethodTray?.close();
    }

    _closeFlyout() {
        this._closeAllFlyoutsExcept(null);
    }

    _syncIconGeometries() {
        if (this._destroyed || !this._taskListBox)
            return;
        const syncBox = (listBox, onlyMonitorIndex = null) => {
            if (!listBox)
                return;
            for (const child of listBox.get_children()) {
                const wins = child._aeroWindows;
                if (!wins || wins.length === 0)
                    continue;
                const [x, y] = child.get_transformed_position();
                const [w, h] = child.get_transformed_size();
                const rect = new Mtk.Rectangle({
                    x: Math.round(x),
                    y: Math.round(y),
                    width: Math.max(1, Math.round(w)),
                    height: Math.max(1, Math.round(h)),
                });
                for (const win of wins) {
                    if (onlyMonitorIndex !== null && win.get_monitor?.() !== onlyMonitorIndex)
                        continue;
                    try { win.set_icon_geometry(rect); } catch (_e) { /* ignore */ }
                }
            }
        };

        const mode = getMultiMonitorTaskbarMode(this._settings);
        syncBox(this._taskListBox, null);
        if (mode !== 'primary-only') {
            for (const sec of this._secondaryBars)
                syncBox(sec.taskListBox, sec.monitorIndex);
        }
    }

    _stopClockTimer() {
        if (this._clockTimerId) {
            GLib.Source.remove(this._clockTimerId);
            this._clockTimerId = 0;
        }
        this._clockIsFast = false;
    }

    _scheduleClockTick() {
        this._stopClockTimer();
        if (this._destroyed)
            return;

        if (this._clockFlyout?.isOpen) {
            // Fast 1Hz tick ONLY while live analog clock flyout is open
            this._clockIsFast = true;
            this._clockTimerId = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 1, () => {
                if (this._destroyed) {
                    this._clockTimerId = 0;
                    return GLib.SOURCE_REMOVE;
                }
                this._updateClock();
                return GLib.SOURCE_CONTINUE;
            });
            return;
        }

        // Idle mode: align to next minute boundary (capped at 30s to catch clock/resume drift)
        const now = GLib.DateTime.new_now_local();
        const delaySec = Math.max(1, Math.min(30, 60 - now.get_second()));
        this._clockTimerId = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, delaySec, () => {
            this._clockTimerId = 0;
            if (this._destroyed)
                return GLib.SOURCE_REMOVE;
            this._updateClock();
            this._scheduleClockTick();
            return GLib.SOURCE_REMOVE;
        });
    }

    _updateClock() {
        const now = GLib.DateTime.new_now_local();
        const lang = getThemeLang(this._settings);
        const timeText = now.format('%H:%M');
        const dateText = formatTaskbarDate(lang, now);
        if (this._clockTimeLabel && timeText !== this._lastTimeText) {
            this._clockTimeLabel.text = timeText;
            this._lastTimeText = timeText;
        }
        if (this._clockDateLabel && dateText !== this._lastDateText) {
            this._clockDateLabel.text = dateText;
            this._lastDateText = dateText;
        }
        for (const sec of this._secondaryBars) {
            if (sec.clockTimeLabel && sec.clockTimeLabel.text !== timeText)
                sec.clockTimeLabel.text = timeText;
            if (sec.clockDateLabel && sec.clockDateLabel.text !== dateText)
                sec.clockDateLabel.text = dateText;
        }
        this._clockFlyout?.updateTick(now, lang);
    }

    toggleShowDesktop() {
        if (!this._destroyed)
            this._toggleShowDesktop();
    }

    activateTaskSlot(slotIndex, mode = 'activate') {
        if (this._destroyed || !Number.isInteger(slotIndex) || slotIndex < 0)
            return false;
        const slots = this._primarySlotItems || [];
        if (slotIndex >= slots.length)
            return false;
        const slot = slots[slotIndex];
        if (!slot?.app)
            return false;

        const btn = this._taskBtnMap?.get(slot.key) || null;
        const app = slot.app;
        const liveWins = (slot.singleWin ? [slot.singleWin] : app.get_windows()).filter(w =>
            !this._isWindowHiddenFromTaskbar(w) &&
            (w.get_window_type?.() === Meta.WindowType.NORMAL ||
             w.get_window_type?.() === Meta.WindowType.DIALOG)
        );

        if (mode === 'jump-list') {
            if (btn)
                this._openJumpList(app, liveWins, btn, Main.layoutManager.primaryMonitor);
            return true;
        }

        if (mode === 'new-window') {
            try {
                if (typeof app.can_open_new_window === 'function' && app.can_open_new_window())
                    app.open_new_window(-1);
                else
                    app.activate();
            } catch (_e) {
                app.activate?.();
            }
            return true;
        }

        if (liveWins.length === 0) {
            app.activate?.();
            return true;
        }

        const focusWin = global.display?.focus_window || null;
        if (mode === 'cycle' || liveWins.length > 1) {
            const curIdx = liveWins.indexOf(focusWin);
            const nextWin = liveWins[(curIdx + 1) % liveWins.length];
            if (nextWin.minimized)
                nextWin.unminimize();
            Main.activateWindow(nextWin);
            return true;
        }

        const targetWin = liveWins[0];
        if (targetWin === focusWin && !targetWin.minimized) {
            targetWin.minimize();
        } else {
            if (targetWin.minimized)
                targetWin.unminimize();
            Main.activateWindow(targetWin);
        }
        return true;
    }

    _stopWinTKeyNav(hidePeek = false) {
        this._winTNavActive = false;
        this._winTFocusInPeek = false;
        if (this._winTStageEventId) {
            try { global.stage.disconnect(this._winTStageEventId); } catch (_e) { /* ignore */ }
            this._winTStageEventId = 0;
        }
        if (this._winTFocusedBtn && !this._winTFocusedBtn.is_finalized?.()) {
            try { this._winTFocusedBtn.remove_style_class_name('aero7-task-btn-kbd-focus'); } catch (_e) { /* ignore */ }
        }
        this._winTFocusedBtn = null;
        if (hidePeek)
            this._peekManager?.hideThumbnailsImmediate?.();
        if (this._isTaskbarAutoHide() && !this._shouldPinAutoHiddenBar())
            this._scheduleAutoHideBar(450);
    }

    _focusWinTSlot(targetIndex) {
        const slots = this._primarySlotItems || [];
        if (slots.length === 0)
            return false;
        const count = slots.length;
        const nextIdx = ((targetIndex % count) + count) % count;
        this._winTCycleIdx = nextIdx;
        this._winTFocusInPeek = false;

        if (this._winTFocusedBtn && !this._winTFocusedBtn.is_finalized?.()) {
            try { this._winTFocusedBtn.remove_style_class_name('aero7-task-btn-kbd-focus'); } catch (_e) { /* ignore */ }
        }

        const slot = slots[nextIdx];
        const btn = this._taskBtnMap?.get(slot.key) || null;
        if (!btn)
            return false;

        this._winTFocusedBtn = btn;
        try {
            btn.add_style_class_name('aero7-task-btn-kbd-focus');
            btn.grab_key_focus?.();
        } catch (_e) { /* ignore */ }

        const liveWins = (slot.singleWin ? [slot.singleWin] : (slot.app?.get_windows?.() || [])).filter(w =>
            !this._isWindowHiddenFromTaskbar(w) &&
            (w.get_window_type?.() === Meta.WindowType.NORMAL ||
             w.get_window_type?.() === Meta.WindowType.DIALOG)
        );
        if (liveWins.length > 0 && this._peekManager && this._settings?.get_boolean('enable-aero-peek')) {
            this._peekManager.showForApp?.(slot.app, btn, {
                monitorIndex: Main.layoutManager.primaryMonitor?.index,
                windows: liveWins,
            });
        } else {
            this._peekManager?.hideThumbnailsImmediate?.();
        }
        return true;
    }

    _ensureWinTKeyNav() {
        if (this._winTNavActive && this._winTStageEventId)
            return;
        this._winTNavActive = true;
        if (this._isTaskbarAutoHide())
            this._revealAutoHiddenBar();

        this._winTStageEventId = global.stage.connect('captured-event', (_stage, event) => {
            if (!this._winTNavActive || this._destroyed)
                return Clutter.EVENT_PROPAGATE;

            const type = event.type();
            if (type === Clutter.EventType.BUTTON_PRESS) {
                this._stopWinTKeyNav(false);
                return Clutter.EVENT_PROPAGATE;
            }
            if (type !== Clutter.EventType.KEY_PRESS)
                return Clutter.EVENT_PROPAGATE;

            const sym = event.get_key_symbol();
            if (sym === Clutter.KEY_Escape) {
                this._stopWinTKeyNav(true);
                return Clutter.EVENT_STOP;
            }
            if (sym === Clutter.KEY_Left) {
                if (this._winTFocusInPeek && this._peekManager?.isPopupVisible)
                    this._peekManager.moveKeyboardSelection(-1);
                else
                    this._focusWinTSlot((this._winTCycleIdx ?? 0) - 1);
                return Clutter.EVENT_STOP;
            }
            if (sym === Clutter.KEY_Right) {
                if (this._winTFocusInPeek && this._peekManager?.isPopupVisible)
                    this._peekManager.moveKeyboardSelection(1);
                else
                    this._focusWinTSlot((this._winTCycleIdx ?? 0) + 1);
                return Clutter.EVENT_STOP;
            }
            if (sym === Clutter.KEY_Up) {
                if (this._peekManager?.isPopupVisible && this._peekManager.getKeyboardItemCount() > 0) {
                    if (!this._winTFocusInPeek) {
                        this._winTFocusInPeek = true;
                        this._peekManager.selectKeyboardItem(0);
                    } else {
                        this._peekManager.moveKeyboardSelection(-1);
                    }
                }
                return Clutter.EVENT_STOP;
            }
            if (sym === Clutter.KEY_Down) {
                if (this._winTFocusInPeek && this._peekManager?.isPopupVisible) {
                    this._winTFocusInPeek = false;
                    this._peekManager.endAeroPeek();
                } else if (this._peekManager?.isPopupVisible && this._peekManager.getKeyboardItemCount() > 0) {
                    this._winTFocusInPeek = true;
                    this._peekManager.selectKeyboardItem(0);
                }
                return Clutter.EVENT_STOP;
            }
            if (sym === Clutter.KEY_Return || sym === Clutter.KEY_KP_Enter || sym === Clutter.KEY_space) {
                if (this._winTFocusInPeek && this._peekManager?.isPopupVisible) {
                    this._peekManager.activateKeyboardSelected();
                    this._stopWinTKeyNav(true);
                    return Clutter.EVENT_STOP;
                }
                const slots = this._primarySlotItems || [];
                const slot = slots[this._winTCycleIdx ?? 0];
                if (slot) {
                    const liveWins = (slot.singleWin ? [slot.singleWin] : (slot.app?.get_windows?.() || [])).filter(w =>
                        !this._isWindowHiddenFromTaskbar(w) &&
                        (w.get_window_type?.() === Meta.WindowType.NORMAL ||
                         w.get_window_type?.() === Meta.WindowType.DIALOG)
                    );
                    if (liveWins.length > 0)
                        Main.activateWindow(liveWins[0]);
                    else
                        slot.app?.activate?.();
                }
                this._stopWinTKeyNav(true);
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });
    }

    cycleTaskbarPreview(backward = false) {
        if (this._destroyed)
            return false;
        const slots = this._primarySlotItems || [];
        if (slots.length === 0)
            return false;

        this._ensureWinTKeyNav();
        const curIdx = this._winTCycleIdx ?? (backward ? 0 : -1);
        const nextIdx = curIdx + (backward ? -1 : 1);
        return this._focusWinTSlot(nextIdx);
    }

    focusSystemTray() {
        if (this._destroyed)
            return false;
        if (this._chevronBtn && this._hiddenIconsFlyout) {
            try {
                this._chevronBtn.grab_key_focus?.();
                this._hiddenIconsFlyout.toggle?.(this._chevronBtn, Main.layoutManager.primaryMonitor);
                return true;
            } catch (_e) { /* ignore */ }
        }
        if (this._tray) {
            try {
                this._tray.grab_key_focus?.();
                return true;
            } catch (_e) { /* ignore */ }
        }
        return false;
    }

    _toggleShowDesktop() {
        const ws = global.workspace_manager.get_active_workspace();
        const wins = ws.list_windows().filter(w =>
            !w.skip_taskbar && !w.is_below?.() &&
            (w.get_window_type() === Meta.WindowType.NORMAL ||
            w.get_window_type() === Meta.WindowType.DIALOG)
        );

        const visibleWins = wins.filter(w => !w.minimized);
        if (visibleWins.length > 0) {
            this._minimizedByShowDesktop = visibleWins;
            this._desktopShown = true;
            for (const w of visibleWins)
                w.minimize();
        } else if (this._desktopShown && this._minimizedByShowDesktop.length > 0) {
            for (const w of this._minimizedByShowDesktop) {
                try { if (w.minimized) w.unminimize(); } catch (_e) { /* ignore */ }
            }
            this._minimizedByShowDesktop = [];
            this._desktopShown = false;
        }
    }

    _cancelShowDesktopPeekTimer() {
        if (this._showDesktopPeekTimer) {
            GLib.Source.remove(this._showDesktopPeekTimer);
            this._showDesktopPeekTimer = 0;
        }
    }

    destroy() {
        this._destroyed = true;
        this._stopWinTKeyNav(false);
        if (this._autoHideTimerId) {
            GLib.Source.remove(this._autoHideTimerId);
            this._autoHideTimerId = 0;
        }
        if (this._edgeTrigger) {
            try { Main.layoutManager.removeChrome(this._edgeTrigger); } catch (_e) { /* ignore */ }
            try { this._edgeTrigger.destroy(); } catch (_e) { /* ignore */ }
            this._edgeTrigger = null;
        }
        this._launcherWatcher?.destroy();
        this._launcherWatcher = null;
        this._balloonManager = null;
        this._cancelShowDesktopPeekTimer();
        this._closeFlyout();
        this._clockFlyout?.destroy();
        this._clockFlyout = null;
        this._taskbarMenus?.destroy();
        this._taskbarMenus = null;
        this._volumeFlyout?.destroy();
        this._volumeFlyout = null;
        this._networkFlyout?.destroy();
        this._networkFlyout = null;
        this._actionCenterFlyout?.destroy();
        this._actionCenterFlyout = null;
        this._hiddenIconsFlyout?.destroy();
        this._hiddenIconsFlyout = null;
        this._batteryTray?.destroy();
        this._batteryTray = null;
        this._inputMethodTray?.destroy();
        this._inputMethodTray = null;

        this._stopClockTimer();
        for (const btn of this._taskBtnMap.values())
            btn?._aeroMarkDisposing?.();
        this._taskBtnMap.clear();
        this._taskOrderIds = [];
        this._minimizedByShowDesktop = [];
        this._desktopShown = false;
        this._taskBarH = 0;
        this._lastTimeText = '';
        this._lastDateText = '';
        if (this._refreshTimerId) {
            GLib.Source.remove(this._refreshTimerId);
            this._refreshTimerId = 0;
        }
        if (this._geomIdleId) {
            GLib.Source.remove(this._geomIdleId);
            this._geomIdleId = 0;
        }
        if (this._staticBackdropTimerId) {
            GLib.Source.remove(this._staticBackdropTimerId);
            this._staticBackdropTimerId = 0;
        }
        this._cancelPeekHoverTimer();
        this._monitorMaximizedStates.clear();
        this._dragActive = false;

        if (this._panelVisSignalId) {
            try { Main.layoutManager.panelBox.disconnect(this._panelVisSignalId); } catch (_e) { /* ignore */ }
            this._panelVisSignalId = 0;
        }

        for (const [obj, id] of this._signals) {
            try { obj.disconnect(id); } catch (_e) { /* ignore */ }
        }
        this._signals = [];

        this._windowBridge = null;
        this._taskListBox = null;
        this._tray = null;
        this._content = null;
        this._startBtn = null;
        this._startIcon = null;
        this._startOrbCtrl = null;
        this._flipBtn = null;
        this._flipIcon = null;
        this._flipSep = null;
        this._lastPeekApp = null;
        this._lastPeekKey = null;
        this._clockBox = null;
        this._clockTimeLabel = null;
        this._clockDateLabel = null;
        this._chevronBtn = null;
        this._chevronIcon = null;
        this._pinnedSniBox = null;
        this._imeBtn = null;
        this._imeLabel = null;
        this._actionBtn = null;
        this._actionIcon = null;
        this._actionBadge = null;
        this._batteryBtn = null;
        this._batteryIcon = null;
        this._netBtn = null;
        this._netIcon = null;
        this._volBtn = null;
        this._volIcon = null;
        this._showDesktopBtn = null;
        this._showDesktopCanvas = null;

        this._destroySecondaryBars();

        if (this._bar) {
            Main.layoutManager.removeChrome(this._bar);
            this._bar.destroy();
            this._bar = null;
            this._glassBackdrop = null;
        }

        Main.layoutManager.panelBox.height = -1;
        Main.layoutManager.panelBox.opacity = 255;
        Main.layoutManager.panelBox.set_scale(1, 1);
        const isUnlockDialog = Main.sessionMode?.currentMode === 'unlock-dialog';
        if (this._panelWasVisible && !isUnlockDialog)
            Main.layoutManager.panelBox.show();
    }
}

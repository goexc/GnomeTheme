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
    getMonitorAtPoint,
    getMonitorForActor,
    getMonitorMetrics,
    getMultiMonitorTaskbarMode,
} from './displayMetrics.js';
import { createGlassBackdrop, getAppHotTrackRgb } from './glassShader.js';
import { AeroNetworkFlyout, launchNetworkAndSharingCenter } from './networkFlyout.js';
import { AeroBatteryTray, AeroHiddenIconsFlyout, AeroInputMethodTray } from './trayExtrasFlyout.js';
import { AeroVolumeFlyout } from './volumeFlyout.js';
import {
    formatCalendarHeader,
    formatTaskbarDate,
    getThemeLang,
    getWeekdayFullName,
    getWeekdayShortNames,
    t,
} from './i18n.js';

const VALID_COMBINE_MODES = new Set(['always', 'when-full', 'never']);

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
        this._taskListBox = null;
        this._tray = null;
        this._clockBox = null;
        this._clockTimeLabel = null;
        this._clockDateLabel = null;
        this._chevronBtn = null;
        this._chevronIcon = null;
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
        this._secondaryBars = [];
        this._startMenuOpen = false;
        this._startMenuMonitorIndex = -1;
        this._refreshTimerId = 0;
        this._geomIdleId = 0;
        this._destroyed = false;
        this._signals = [];

        this._flyout = null;
        this._flyoutOverlay = null;
        this._flyoutKind = null;
        this._flyoutMonitorIndex = -1;
        this._volumeFlyout = null;
        this._networkFlyout = null;
        this._actionCenterFlyout = null;
        this._hiddenIconsFlyout = null;
        this._batteryTray = null;
        this._inputMethodTray = null;
        this._analogCanvas = null;
        this._flyoutDigitalLabel = null;
        this._flyoutWeekdayLabel = null;
        this._lastLang = null;
        this._calYear = 0;
        this._calMonth = 0;
        this._calGridHost = null;
        this._calTitleLabel = null;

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
        return {
            orbNormal: orbPrimary?.icon || null,
            orbHover: load('start-orb-hover.png') || load('start-orb-hover.svg'),
            orbActive: load('start-orb-active.png') || load('start-orb-active.svg'),
            orbMeta,
            flip3d: loadPreferPng('flip3d-icon'),
            trayChevron: loadPreferPng('tray-chevron-up'),
            trayActionCenter: loadPreferPng('tray-action-center'),
            trayNetwork: loadPreferPng('tray-network'),
            trayVolume: loadPreferPng('tray-volume'),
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
        glowCanvas.connect('repaint', (area) => {
            if (state.alive)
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
            if (!state.alive)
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
            glowCanvas.queue_repaint();
        };

        const updateLayout = (nextMetrics) => {
            if (!state.alive)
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

        this._buildBar();
        this._syncSecondaryBars();
        this._updateActionCenterTrayState(this._actionCenterFlyout.getStateSummary());
        this._updateBatteryTrayState(this._batteryTray.state);
        this._updateInputMethodTrayState(this._inputMethodTray.getStateSummary());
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

        // Authentic Win7 sleek crystal glass Show Desktop strip with upper/lower horizon
        const body = new Cairo.LinearGradient(0, 0, 0, h);
        if (isHover) {
            body.addColorStopRGBA(0.0, 0.88, 0.97, 1.0, 0.68);
            body.addColorStopRGBA(0.47, 0.58, 0.86, 1.0, 0.42);
            body.addColorStopRGBA(0.51, 0.42, 0.74, 0.98, 0.34);
            body.addColorStopRGBA(1.0, 0.50, 0.84, 1.0, 0.50);
        } else {
            body.addColorStopRGBA(0.0, 1.0, 1.0, 1.0, 0.30);
            body.addColorStopRGBA(0.46, 1.0, 1.0, 1.0, 0.12);
            body.addColorStopRGBA(0.50, 0.02, 0.08, 0.18, 0.14);
            body.addColorStopRGBA(1.0, 0.72, 0.88, 1.0, 0.14);
        }
        cr.setSource(body);
        cr.rectangle(1, 1, Math.max(0, w - 1), Math.max(0, h - 1));
        cr.fill();

        // Outer 1px etched dark glass seam on left edge
        cr.setSourceRGBA(0.0, 0.03, 0.09, 0.74);
        cr.setLineWidth(1.0);
        cr.moveTo(0.5, 0);
        cr.lineTo(0.5, h);
        cr.stroke();

        // Crisp bright 1px inner crystal glass bevel & left specular seam
        cr.setSourceRGBA(1.0, 1.0, 1.0, isHover ? 0.92 : 0.58);
        cr.setLineWidth(1.0);
        cr.rectangle(1.5, 1.5, Math.max(0, w - 3), Math.max(0, h - 3));
        cr.stroke();

        cr.$dispose();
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
        const h = metrics.taskbarHeight;

        if (this._bar && monitor) {
            this._bar.set_size(monitor.width, h);
            this._bar.set_position(monitor.x, monitor.y + monitor.height - h);
            if (this._glassBackdrop?.actor)
                this._glassBackdrop.actor.set_size(monitor.width, h);
            if (this._content)
                this._content.set_size(monitor.width, h);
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
        const curLang = getThemeLang(this._settings);
        if (this._lastLang && curLang !== this._lastLang) {
            if (this._flyout && this._flyoutKind === 'clock') {
                this._renderCalendarGrid();
            } else if (this._flyout) {
                this._closeBuiltinFlyout();
            }
        }
        this._lastLang = curLang;
        this._volumeFlyout?.updateSettings();
        this._networkFlyout?.updateSettings();
        this._actionCenterFlyout?.updateSettings();
        this._hiddenIconsFlyout?.updateSettings();
        this._batteryTray?.updateSettings();
        this._inputMethodTray?.updateSettings();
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
    }

    _buildBar() {
        const monitor = Main.layoutManager.primaryMonitor;
        const metrics = getMonitorMetrics(monitor, this._settings);
        const barH = metrics.taskbarHeight;
        const barW = monitor ? monitor.width : 1920;

        this._bar = new St.Widget({
            style_class: 'aero7-taskbar-root',
            layout_manager: new Clutter.BinLayout(),
            x: monitor ? monitor.x : 0,
            y: monitor ? (monitor.y + monitor.height - barH) : 0,
            width: barW,
            height: barH,
            reactive: true,
        });

        this._glassBackdrop = createGlassBackdrop({
            styleClass: 'aero7-taskbar-glass',
            blurRadius: this._settings.get_int('blur-radius'),
            brightness: 0.92,
            tintHex: this._settings.get_string('glass-tint-color'),
            opacity: this._settings.get_double('glass-opacity'),
            streakIntensity: this._settings.get_double('streak-intensity'),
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
                        onClick: () => this._actionCenterFlyout?.open(this._actionBtn),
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
                        onClick: () => this._actionCenterFlyout?.open(this._actionBtn),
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
            this._showDesktopPeekTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 360, () => {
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
        this._showDesktopBtn.connect('clicked', () => {
            this._cancelShowDesktopPeekTimer();
            this._peekManager.endAeroPeek();
            this._toggleShowDesktop();
        });
        tray.add_child(this._showDesktopBtn);

        content.add_child(tray);
        this._bar.add_child(content);

        Main.layoutManager.addChrome(this._bar, {
            affectsStruts: true,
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
            brightness: 0.92,
            tintHex: this._settings.get_string('glass-tint-color'),
            opacity: this._settings.get_double('glass-opacity'),
            streakIntensity: this._settings.get_double('streak-intensity'),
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
            entry.showDesktopPeekTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 360, () => {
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
            affectsStruts: true,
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
        sub(global.display, 'notify::focus-window', () => this._scheduleRefresh());
        sub(global.workspace_manager, 'active-workspace-changed', () => this._scheduleRefresh());
        sub(global.window_manager, 'minimize', () => this._scheduleRefresh());
        sub(global.window_manager, 'unminimize', () => this._scheduleRefresh());
        sub(Main.overview, 'showing', () => this._closeFlyout());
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
                !w.skip_taskbar &&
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
        };
        let needGeomSync = this._refreshBarTasks(
            primaryTarget, primaryMonitor, mode, true, favs, running, focusedApp, focusedWin, combineMode
        );
        this._taskOrderIds = primaryTarget.taskOrderIds;
        this._primaryMetricsSig = primaryTarget.metricsSig;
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

        const rgb = getAppHotTrackRgb(app);
        let hoverActive = false;
        let pointerX = Math.round(state.width / 2);
        let lastPaintedX = -9999;
        let alive = true;
        let titleWin = null;
        let titleSigId = 0;

        const disconnectTitleSignal = () => {
            if (titleSigId && titleWin) {
                try { titleWin.disconnect(titleSigId); } catch (_e) { /* ignore */ }
            }
            titleSigId = 0;
            titleWin = null;
        };

        container.connect('destroy', () => {
            alive = false;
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

        // Cairo-sculpted Win7 Aero Glass Task Tile (fixed size: NEVER propagates x_expand!)
        // Hide offscreen Cairo canvas completely on idle unrunning pinned buttons so taskbar glass stays 100% seamless.
        const tileCanvas = new St.DrawingArea({
            width: state.width,
            height: btnH,
            x_expand: false,
            y_expand: false,
            reactive: false,
            visible: Boolean(state.isRunning),
        });

        tileCanvas.connect('repaint', (area) => {
            if (!alive)
                return;
            const cr = area.get_context();
            const [w, h] = area.get_surface_size();
            cr.setOperator(Cairo.Operator.CLEAR);
            cr.paint();
            cr.setOperator(Cairo.Operator.OVER);

            const tileW = state.isMulti ? Math.max(10, w - 5) : w;
            const padY = 1;
            const tileH = Math.max(10, h - padY * 2);

            // Multi-window stacked glass right-edge card peek (authentic Win7 stack!)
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

            // Draw sculpted double-beveled glass tile for running apps or hovered pinned apps
            if (state.isRunning || hoverActive) {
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
                } else if (state.isRunning) {
                    baseGrad.addColorStopRGBA(0.00, 1.00, 1.00, 1.00, hoverActive ? 0.32 : 0.18);
                    baseGrad.addColorStopRGBA(0.46, 0.92, 0.97, 1.00, hoverActive ? 0.14 : 0.06);
                    baseGrad.addColorStopRGBA(0.50, 0.04, 0.10, 0.20, hoverActive ? 0.14 : 0.10);
                    baseGrad.addColorStopRGBA(1.00, 0.76, 0.88, 1.00, hoverActive ? 0.18 : 0.08);
                } else {
                    baseGrad.addColorStopRGBA(0.00, 1.00, 1.00, 1.00, 0.24);
                    baseGrad.addColorStopRGBA(1.00, 1.00, 1.00, 1.00, 0.05);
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

                // Vibrant Hot-Track radial glow following cursor X position!
                if (hoverActive && this._hotTrackEnabled) {
                    const cx = Math.max(6, Math.min(tileW - 6, pointerX));
                    const cy = padY + tileH * (state.isExpanded ? 0.80 : 0.76);
                    const rad = state.isExpanded
                        ? Math.max(tileH * 1.75, Math.min(tileW * 0.62, 108 * stageScale))
                        : Math.max(tileW, tileH) * 0.88;
                    const glow = new Cairo.RadialGradient(cx, cy, 2, cx, cy, rad);
                    glow.addColorStopRGBA(0.0, rgb[0] / 255, rgb[1] / 255, rgb[2] / 255, 0.95);
                    glow.addColorStopRGBA(0.44, rgb[0] / 255, rgb[1] / 255, rgb[2] / 255, 0.48);
                    glow.addColorStopRGBA(1.0, rgb[0] / 255, rgb[1] / 255, rgb[2] / 255, 0.0);
                    cr.setSource(glow);
                    cr.paint();

                    // Specular white top gloss dome above Hot-Track glow
                    const topSheen = new Cairo.LinearGradient(0, padY, 0, padY + tileH * 0.52);
                    topSheen.addColorStopRGBA(0.0, 1, 1, 1, 0.62);
                    topSheen.addColorStopRGBA(1.0, 1, 1, 1, 0.08);
                    cr.setSource(topSheen);
                    cr.rectangle(0, padY, tileW, tileH * 0.50);
                    cr.fill();

                    lastPaintedX = pointerX;
                }
                cr.restore();

                // Inner specular reflection:
                //   - Active focused: crisp 4-sided pure-white inner frame + soft inner catchlight
                //   - Hover: crisp 4-sided bright bevel
                //   - Inactive running: subtle low-contrast perimeter + fine 1px bright top highlight line only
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
                    cr.setSourceRGBA(1.0, 1.0, 1.0, 0.86);
                    cr.setLineWidth(1.0);
                    cr.stroke();
                } else {
                    // Ultra-faint side/bottom rim so inactive tiles stay light & translucent
                    drawRoundedRect(cr, 1.5, padY + 1.5, tileW - 3, tileH - 3, 2.2);
                    cr.setSourceRGBA(1.0, 1.0, 1.0, 0.12);
                    cr.setLineWidth(1.0);
                    cr.stroke();

                    // Fine 1px bright top highlight line only
                    cr.setSourceRGBA(1.0, 1.0, 1.0, 0.54);
                    cr.setLineWidth(1.0);
                    cr.moveTo(2.5, padY + 1.5);
                    cr.lineTo(Math.max(2.5, tileW - 2.5), padY + 1.5);
                    cr.stroke();
                }

                // Outer crisp 1px dark rim (strong on active/hover, soft low-contrast on inactive running)
                drawRoundedRect(cr, 0.5, padY + 0.5, tileW - 1, tileH - 1, 3.0);
                cr.setSourceRGBA(0.0, 0.05, 0.14, state.isFocused ? 0.78 : (hoverActive ? 0.64 : 0.36));
                cr.setLineWidth(1.0);
                cr.stroke();
            }

            cr.$dispose();
        });
        container.add_child(tileCanvas);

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
            const nextMulti = !state.isExpanded && nextWins.length > 1;
            const prevWins = state.wins;
            const winsChanged =
                nextWins.length !== prevWins.length ||
                nextWins.some((w, idx) => w !== prevWins[idx]);
            const resolvedW = Number.isFinite(nextWidth) && nextWidth > 0
                ? Math.round(nextWidth)
                : (state.isExpanded ? state.width : (nextMulti ? multiW : baseW));
            const widthChanged = resolvedW !== state.width || nextMulti !== state.isMulti;
            const visualChanged =
                nextRunning !== state.isRunning ||
                nextFocused !== state.isFocused ||
                nextMulti !== state.isMulti ||
                widthChanged;

            state.wins = nextWins;
            if (state.isExpanded)
                state.singleWin = nextWins[0] || null;
            state.isRunning = nextRunning;
            state.isFocused = nextFocused;
            state.isMulti = nextMulti;
            state.width = resolvedW;
            container._aeroWindows = nextWins;

            if (widthChanged) {
                container.width = resolvedW;
                tileCanvas.width = resolvedW;
                if (contentWrap)
                    contentWrap.width = resolvedW;
                if (!state.isExpanded && contentWrap)
                    contentWrap.style = nextMulti ? 'padding-right: 4px;' : '';
                if (state.isExpanded)
                    syncExpandedLayout(resolvedW);
            }
            if (state.isExpanded && titleLabel) {
                bindTitleSignal(state.singleWin);
                const nextTitle = resolveWindowTitle();
                if (titleLabel.text !== nextTitle)
                    titleLabel.text = nextTitle;
            }
            tileCanvas.visible = Boolean(state.isRunning || hoverActive);
            if (visualChanged && alive && tileCanvas.visible)
                tileCanvas.queue_repaint();

            return winsChanged || widthChanged;
        };

        container.connect('enter-event', (_actor, event) => {
            if (!alive) return Clutter.EVENT_PROPAGATE;
            hoverActive = true;
            tileCanvas.visible = true;
            const [sx] = event.get_coords();
            const [ax] = container.get_transformed_position();
            pointerX = sx - ax;
            lastPaintedX = -9999;
            tileCanvas.queue_repaint();
            if (state.isRunning) {
                const peekKey = `${monitor?.index ?? 0}:${itemKey}`;
                if (this._lastPeekApp === app && this._lastPeekKey !== peekKey)
                    this._peekManager.hideThumbnailsImmediate();
                this._lastPeekApp = app;
                this._lastPeekKey = peekKey;
                this._peekManager.showForApp(app, container, {
                    monitorIndex: filterMonitorIndex !== null ? filterMonitorIndex : monitor?.index,
                    windows: state.wins,
                });
            }
            return Clutter.EVENT_PROPAGATE;
        });

        container.connect('motion-event', (_actor, event) => {
            if (!alive || !hoverActive || !this._hotTrackEnabled)
                return Clutter.EVENT_PROPAGATE;
            const [sx] = event.get_coords();
            const [ax] = container.get_transformed_position();
            const nextX = Math.round((sx - ax) * 0.5) * 2;
            if (Math.abs(nextX - lastPaintedX) < 2)
                return Clutter.EVENT_PROPAGATE;
            pointerX = nextX;
            tileCanvas.queue_repaint();
            return Clutter.EVENT_PROPAGATE;
        });

        container.connect('leave-event', () => {
            hoverActive = false;
            lastPaintedX = -9999;
            tileCanvas.visible = Boolean(state.isRunning);
            if (alive && tileCanvas.visible)
                tileCanvas.queue_repaint();
            if (state.isRunning)
                this._peekManager.notifyTriggerLeave();
            return Clutter.EVENT_PROPAGATE;
        });

        container.connect('button-press-event', (_actor, event) => {
            const btn = event.get_button();
            this._startMenu.close();
            this._closeFlyout();
            this._lastPeekApp = null;
            this._lastPeekKey = null;
            this._peekManager.hideThumbnailsImmediate();

            const curWins = state.wins;
            if (btn === 3) {
                this._openJumpList(app, curWins, container, monitor);
                return Clutter.EVENT_STOP;
            }
            if (btn === 2) {
                app.open_new_window(-1);
                return Clutter.EVENT_STOP;
            }
            if (btn === 1) {
                if (!state.isRunning) {
                    app.activate();
                } else if (curWins.length === 1) {
                    const w = curWins[0];
                    if (w.has_focus() && !w.minimized)
                        w.minimize();
                    else
                        Main.activateWindow(w);
                } else {
                    const activeIdx = curWins.findIndex(w => w.has_focus());
                    const nextWin = curWins[(activeIdx + 1) % curWins.length];
                    Main.activateWindow(nextWin);
                }
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });

        return container;
    }

    /**
     * Right-click Aero7 Glass Jump List on taskbar app buttons
     */
    _openJumpList(app, wins, anchor, targetMonitor = null) {
        this._closeFlyout();
        const monitor = targetMonitor || getMonitorForActor(anchor) || Main.layoutManager.primaryMonitor;
        if (!monitor)
            return;
        const barH = getMonitorMetrics(monitor, this._settings).taskbarHeight;

        this._createFlyoutBackdrop('jumplist', monitor, barH);

        const root = new St.Widget({
            style_class: 'aero7-quick-popup-root',
            layout_manager: new Clutter.BinLayout(),
            reactive: true,
        });
        const glass = createGlassBackdrop({
            styleClass: 'aero7-quick-glass',
            blurRadius: this._settings.get_int('blur-radius'),
            brightness: 0.92,
            tintHex: this._settings.get_string('glass-tint-color'),
            opacity: Math.min(0.80, this._settings.get_double('glass-opacity') + 0.10),
            streakIntensity: this._settings.get_double('streak-intensity'),
            glossSplit: 0.30,
            rimStrength: 0.80,
            radius: 7.0,
            transparent: this._isGlassTransparent(),
        });
        root.add_child(glass.actor);

        const body = new St.BoxLayout({
            style_class: 'aero7-jumplist-card',
            orientation: Clutter.Orientation.VERTICAL,
            width: 248,
        });

        const addRow = (text, onClick) => {
            const b = new St.Button({
                style_class: 'aero7-jumplist-item',
                x_expand: true,
                child: new St.Label({ text, x_align: Clutter.ActorAlign.START }),
            });
            b.connect('clicked', () => {
                this._closeFlyout();
                onClick();
            });
            body.add_child(b);
        };

        if (wins.length > 0) {
            body.add_child(new St.Label({ style_class: 'aero7-jumplist-header', text: this._t('taskbar.openWindows') }));
            for (const w of wins.slice(0, 5)) {
                const label = (w.get_title() || app.get_name()).slice(0, 28);
                addRow(label, () => Main.activateWindow(w));
            }
            body.add_child(new St.Widget({ style_class: 'aero7-start-left-sep', x_expand: true }));
        }

        addRow(this._t('taskbar.openApp', { app: app.get_name() }), () => app.open_new_window(-1));

        const favs = AppFavorites.getAppFavorites();
        const appId = app.get_id();
        if (favs.isFavorite(appId))
            addRow(this._t('taskbar.unpin'), () => favs.removeFavorite(appId));
        else
            addRow(this._t('taskbar.pin'), () => favs.addFavorite(appId));

        if (wins.length > 0) {
            addRow(wins.length > 1 ? this._t('taskbar.closeAll') : this._t('taskbar.closeWindow'), () => {
                for (const w of wins)
                    w.delete(global.get_current_time());
            });
        }

        root.add_child(body);
        this._flyout = root;
        Main.uiGroup.add_child(root);

        const [ax] = anchor.get_transformed_position();
        const [, natW] = root.get_preferred_width(-1);
        const [, natH] = root.get_preferred_height(-1);
        const x = Math.max(monitor.x + 6, Math.min(Math.round(ax), monitor.x + monitor.width - natW - 6));
        root.set_position(x, monitor.y + monitor.height - barH - natH - 6);
    }

    /**
     * Right-click Aero7 Glass Taskbar Context Menu (Start Task Manager / Show Desktop / Prefs)
     */
    _openTaskbarContextMenu(clickX, targetMonitor = null) {
        if (this._flyout && this._flyoutKind === 'taskbar-menu') {
            this._closeFlyout();
            return;
        }
        this._closeFlyout();

        const monitor = targetMonitor || getMonitorAtPoint(clickX, 0) || Main.layoutManager.primaryMonitor;
        if (!monitor)
            return;
        const barH = getMonitorMetrics(monitor, this._settings).taskbarHeight;
        this._createFlyoutBackdrop('taskbar-menu', monitor, barH);

        const root = new St.Widget({
            style_class: 'aero7-quick-popup-root',
            layout_manager: new Clutter.BinLayout(),
            reactive: true,
        });
        const glass = createGlassBackdrop({
            styleClass: 'aero7-quick-glass',
            blurRadius: this._settings.get_int('blur-radius'),
            brightness: 0.92,
            tintHex: this._settings.get_string('glass-tint-color'),
            opacity: Math.min(0.80, this._settings.get_double('glass-opacity') + 0.10),
            streakIntensity: this._settings.get_double('streak-intensity'),
            glossSplit: 0.30,
            rimStrength: 0.80,
            radius: 7.0,
            transparent: this._isGlassTransparent(),
        });
        root.add_child(glass.actor);

        const body = new St.BoxLayout({
            style_class: 'aero7-jumplist-card',
            orientation: Clutter.Orientation.VERTICAL,
            width: 260,
        });

        const addRow = (text, onClick, isActive = false) => {
            const b = new St.Button({
                style_class: isActive ? 'aero7-jumplist-item aero7-jumplist-item-active' : 'aero7-jumplist-item',
                x_expand: true,
                child: new St.Label({ text, x_align: Clutter.ActorAlign.START }),
            });
            b.connect('clicked', () => {
                this._closeFlyout();
                onClick();
            });
            body.add_child(b);
        };

        const curCombine = this._getCombineMode();
        addRow(this._t('taskbar.startTaskMgr'), () => this._launchTaskManager());
        body.add_child(new St.Widget({ style_class: 'aero7-start-left-sep', x_expand: true }));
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
                active
            );
        }
        body.add_child(new St.Widget({ style_class: 'aero7-start-left-sep', x_expand: true }));
        addRow(this._t('taskbar.showDesktop'), () => this._toggleShowDesktop());
        addRow(this._t('taskbar.aeroPrefs'), () => {
            GLib.spawn_command_line_async('gnome-extensions prefs aero7-glass@aero7-theme');
        });

        root.add_child(body);
        this._flyout = root;
        Main.uiGroup.add_child(root);

        const [, natW] = root.get_preferred_width(-1);
        const [, natH] = root.get_preferred_height(-1);
        const x = Math.max(monitor.x + 6, Math.min(Math.round(clickX), monitor.x + monitor.width - natW - 6));
        root.set_position(x, monitor.y + monitor.height - barH - natH - 6);
    }

    _openTrayQuickMenu(kind, anchor, items, targetMonitor = null) {
        if (this._flyout && this._flyoutKind === kind) {
            this._closeFlyout();
            return;
        }
        this._closeFlyout();

        const monitor = targetMonitor || getMonitorForActor(anchor) || Main.layoutManager.primaryMonitor;
        if (!monitor)
            return;
        const barH = getMonitorMetrics(monitor, this._settings).taskbarHeight;
        this._createFlyoutBackdrop(kind, monitor, barH);

        const root = new St.Widget({
            style_class: 'aero7-quick-popup-root',
            layout_manager: new Clutter.BinLayout(),
            reactive: true,
        });
        const glass = createGlassBackdrop({
            styleClass: 'aero7-quick-glass',
            blurRadius: this._settings.get_int('blur-radius'),
            brightness: 0.92,
            tintHex: this._settings.get_string('glass-tint-color'),
            opacity: Math.min(0.80, this._settings.get_double('glass-opacity') + 0.10),
            streakIntensity: this._settings.get_double('streak-intensity'),
            glossSplit: 0.30,
            rimStrength: 0.80,
            radius: 7.0,
            transparent: this._isGlassTransparent(),
        });
        root.add_child(glass.actor);

        const body = new St.BoxLayout({
            style_class: 'aero7-jumplist-card',
            orientation: Clutter.Orientation.VERTICAL,
            width: 242,
        });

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
                this._closeFlyout();
                item.onClick();
            });
            body.add_child(btn);
        }

        root.add_child(body);
        this._flyout = root;
        Main.uiGroup.add_child(root);

        const [, natW] = root.get_preferred_width(-1);
        const [, natH] = root.get_preferred_height(-1);
        let anchorX = monitor.x + monitor.width - natW - 8;
        if (anchor && anchor.get_stage()) {
            const [ax] = anchor.get_transformed_position();
            const [aw] = anchor.get_transformed_size();
            anchorX = Math.round(ax + aw / 2 - natW / 2);
        }
        const x = Math.max(monitor.x + 6, Math.min(anchorX, monitor.x + monitor.width - natW - 6));
        root.set_position(x, monitor.y + monitor.height - barH - natH - 6);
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
        // Only swap symbolic icon when no custom BYOA/Aero PNG gicon is active
        if (this._volIcon && !this._assets.trayVolume) {
            if (!state.available || state.muted || state.volume <= 0)
                this._volIcon.icon_name = 'audio-volume-muted-symbolic';
            else if (state.volume < 34)
                this._volIcon.icon_name = 'audio-volume-low-symbolic';
            else if (state.volume < 68)
                this._volIcon.icon_name = 'audio-volume-medium-symbolic';
            else
                this._volIcon.icon_name = 'audio-volume-high-symbolic';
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
        if (this._netIcon && !this._assets.trayNetwork) {
            if (!state.available || !state.connected)
                this._netIcon.icon_name = 'network-offline-symbolic';
            else if (state.wired)
                this._netIcon.icon_name = 'network-wired-symbolic';
            else if (state.signal >= 75)
                this._netIcon.icon_name = 'network-wireless-signal-excellent-symbolic';
            else if (state.signal >= 50)
                this._netIcon.icon_name = 'network-wireless-signal-good-symbolic';
            else if (state.signal >= 25)
                this._netIcon.icon_name = 'network-wireless-signal-ok-symbolic';
            else
                this._netIcon.icon_name = 'network-wireless-signal-weak-symbolic';
        }
    }

    _updateActionCenterTrayState(state) {
        if (this._destroyed || !state)
            return;
        if (this._actionBadge) {
            const count = Number(state.count) || 0;
            this._actionBadge.text = count > 9 ? '9+' : String(count);
            this._actionBadge.visible = count > 0;
        }
        if (this._actionBtn) {
            if (state.dnd)
                this._actionBtn.add_style_class_name('aero7-tray-dnd');
            else
                this._actionBtn.remove_style_class_name('aero7-tray-dnd');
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
        if (this._batteryIcon && state.hasBattery && state.iconName)
            this._batteryIcon.icon_name = state.iconName;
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

    /**
     * Live Cairo Aero7 Glass Analog Clock + Interactive Monthly Calendar Flyout
     */
    _toggleAnalogClockFlyout(targetMonitor = null) {
        const monitor = targetMonitor || Main.layoutManager.primaryMonitor;
        if (!monitor)
            return;
        if (this._flyout && this._flyoutKind === 'clock' && this._flyoutMonitorIndex === monitor.index) {
            this._closeFlyout();
            return;
        }
        this._closeFlyout();
        this._flyoutMonitorIndex = monitor.index;

        const barH = getMonitorMetrics(monitor, this._settings).taskbarHeight;
        this._createFlyoutBackdrop('clock', monitor, barH);

        const now = GLib.DateTime.new_now_local();
        this._calYear = now.get_year();
        this._calMonth = now.get_month();

        const root = new St.Widget({
            style_class: 'aero7-quick-popup-root',
            layout_manager: new Clutter.BinLayout(),
            reactive: true,
        });
        const glass = createGlassBackdrop({
            styleClass: 'aero7-quick-glass',
            blurRadius: this._settings.get_int('blur-radius'),
            brightness: 0.94,
            tintHex: this._settings.get_string('glass-tint-color'),
            opacity: Math.min(0.78, this._settings.get_double('glass-opacity') + 0.08),
            streakIntensity: this._settings.get_double('streak-intensity'),
            glossSplit: 0.28,
            rimStrength: 0.86,
            radius: 7.0,
            transparent: this._isGlassTransparent(),
        });
        root.add_child(glass.actor);

        const shellFrame = new St.BoxLayout({
            style_class: 'aero7-clock-flyout-frame',
            orientation: Clutter.Orientation.VERTICAL,
        });

        const innerWhite = new St.BoxLayout({
            style_class: 'aero7-clock-flyout-body',
            orientation: Clutter.Orientation.HORIZONTAL,
        });

        // LEFT: Interactive Monthly Calendar
        const calCol = new St.BoxLayout({
            style_class: 'aero7-cal-col',
            orientation: Clutter.Orientation.VERTICAL,
            width: 204,
        });

        const calNav = new St.BoxLayout({
            style_class: 'aero7-cal-nav',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });
        const prevBtn = new St.Button({ style_class: 'aero7-cal-nav-btn', label: '◂' });
        prevBtn.connect('clicked', () => {
            this._calMonth -= 1;
            if (this._calMonth < 1) {
                this._calMonth = 12;
                this._calYear -= 1;
            }
            this._renderCalendarGrid();
        });
        this._calTitleLabel = new St.Label({
            style_class: 'aero7-cal-title',
            x_expand: true,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
        });
        const nextBtn = new St.Button({ style_class: 'aero7-cal-nav-btn', label: '▸' });
        nextBtn.connect('clicked', () => {
            this._calMonth += 1;
            if (this._calMonth > 12) {
                this._calMonth = 1;
                this._calYear += 1;
            }
            this._renderCalendarGrid();
        });
        calNav.add_child(prevBtn);
        calNav.add_child(this._calTitleLabel);
        calNav.add_child(nextBtn);
        calCol.add_child(calNav);

        this._calGridHost = new St.BoxLayout({
            style_class: 'aero7-cal-grid',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
        });
        calCol.add_child(this._calGridHost);
        this._renderCalendarGrid();
        innerWhite.add_child(calCol);

        // RIGHT: Live Cairo Glass Analog Clock + Digital Time
        const analogCol = new St.BoxLayout({
            style_class: 'aero7-analog-col',
            orientation: Clutter.Orientation.VERTICAL,
            width: 162,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
        });

        this._analogCanvas = new St.DrawingArea({
            width: 136,
            height: 136,
            x_align: Clutter.ActorAlign.CENTER,
        });
        this._analogCanvas.connect('repaint', (area) => this._paintAnalogClock(area));
        analogCol.add_child(this._analogCanvas);

        this._flyoutDigitalLabel = new St.Label({
            style_class: 'aero7-analog-digital',
            text: now.format('%H:%M:%S'),
            x_align: Clutter.ActorAlign.CENTER,
        });
        analogCol.add_child(this._flyoutDigitalLabel);

        this._flyoutWeekdayLabel = new St.Label({
            style_class: 'aero7-analog-weekday',
            text: getWeekdayFullName(getThemeLang(this._settings), now.get_day_of_week()),
            x_align: Clutter.ActorAlign.CENTER,
        });
        analogCol.add_child(this._flyoutWeekdayLabel);

        innerWhite.add_child(analogCol);
        shellFrame.add_child(innerWhite);
        root.add_child(shellFrame);

        this._flyout = root;
        Main.uiGroup.add_child(root);

        const popW = 402;
        const popH = 252;
        root.set_size(popW, popH);
        root.set_position(monitor.x + monitor.width - popW - 8, monitor.y + monitor.height - barH - popH - 6);
        this._scheduleClockTick();
    }

    _renderCalendarGrid() {
        if (!this._calGridHost || !this._calTitleLabel)
            return;
        this._calGridHost.destroy_all_children();

        const lang = getThemeLang(this._settings);
        this._calTitleLabel.text = formatCalendarHeader(lang, this._calYear, this._calMonth);

        const daysHdr = new St.BoxLayout({ orientation: Clutter.Orientation.HORIZONTAL });
        for (const d of getWeekdayShortNames(lang)) {
            daysHdr.add_child(new St.Label({
                style_class: 'aero7-cal-dow',
                text: d,
                width: 28,
                x_align: Clutter.ActorAlign.CENTER,
            }));
        }
        this._calGridHost.add_child(daysHdr);

        const firstDt = GLib.DateTime.new_local(this._calYear, this._calMonth, 1, 0, 0, 0);
        const startDow = firstDt.get_day_of_week() % 7; // 0 = Sun
        const daysInMonth = GLib.Date.get_days_in_month(this._calMonth, this._calYear);
        const prevMonth = this._calMonth === 1 ? 12 : this._calMonth - 1;
        const prevYear = this._calMonth === 1 ? this._calYear - 1 : this._calYear;
        const daysInPrev = GLib.Date.get_days_in_month(prevMonth, prevYear);

        const today = GLib.DateTime.new_now_local();
        const isCurrentMonth = today.get_year() === this._calYear && today.get_month() === this._calMonth;
        const todayDay = today.get_day_of_month();

        let day = 1;
        let nextDay = 1;
        for (let r = 0; r < 6; r++) {
            const row = new St.BoxLayout({ orientation: Clutter.Orientation.HORIZONTAL });
            for (let c = 0; c < 7; c++) {
                if (r === 0 && c < startDow) {
                    const prevNum = daysInPrev - startDow + 1 + c;
                    row.add_child(new St.Label({
                        style_class: 'aero7-cal-day other-month',
                        text: String(prevNum),
                        width: 28,
                        x_align: Clutter.ActorAlign.CENTER,
                    }));
                } else if (day > daysInMonth) {
                    row.add_child(new St.Label({
                        style_class: 'aero7-cal-day other-month',
                        text: String(nextDay++),
                        width: 28,
                        x_align: Clutter.ActorAlign.CENTER,
                    }));
                } else {
                    const isToday = isCurrentMonth && day === todayDay;
                    row.add_child(new St.Label({
                        style_class: isToday ? 'aero7-cal-day today' : 'aero7-cal-day',
                        text: String(day),
                        width: 28,
                        x_align: Clutter.ActorAlign.CENTER,
                    }));
                    day += 1;
                }
            }
            this._calGridHost.add_child(row);
        }
    }

    _paintAnalogClock(area) {
        const cr = area.get_context();
        const [w, h] = area.get_surface_size();
        const cx = w / 2;
        const cy = h / 2;
        const r = Math.min(w, h) / 2 - 4;

        cr.setOperator(Cairo.Operator.CLEAR);
        cr.paint();
        cr.setOperator(Cairo.Operator.OVER);

        // Subtle outer drop shadow ring
        cr.arc(cx, cy + 1.5, r + 1.2, 0, 2 * Math.PI);
        cr.setSourceRGBA(0.08, 0.22, 0.38, 0.18);
        cr.fill();

        // Outer metallic brushed silver-cyan bezel
        const bezel = new Cairo.LinearGradient(0, 0, 0, h);
        bezel.addColorStopRGB(0.0, 0.90, 0.95, 0.99);
        bezel.addColorStopRGB(0.45, 0.56, 0.69, 0.80);
        bezel.addColorStopRGB(0.55, 0.44, 0.58, 0.72);
        bezel.addColorStopRGB(1.0, 0.82, 0.90, 0.96);
        cr.arc(cx, cy, r, 0, 2 * Math.PI);
        cr.setSource(bezel);
        cr.fill();

        // Crisp dark hairline rim around outer bezel
        cr.arc(cx, cy, r, 0, 2 * Math.PI);
        cr.setSourceRGBA(0.32, 0.45, 0.58, 0.65);
        cr.setLineWidth(1.0);
        cr.stroke();

        // Inner recessed chrome ring + crisp porcelain-glass clock face
        const face = new Cairo.RadialGradient(cx, cy - r * 0.25, r * 0.08, cx, cy, r * 0.92);
        face.addColorStopRGB(0.0, 1.0, 1.0, 1.0);
        face.addColorStopRGB(0.72, 0.95, 0.98, 1.0);
        face.addColorStopRGB(1.0, 0.84, 0.91, 0.97);
        cr.arc(cx, cy, r - 4.5, 0, 2 * Math.PI);
        cr.setSource(face);
        cr.fill();

        // Diagonal curved top glass sheen matching Blueprint #2
        cr.save();
        cr.arc(cx, cy, r - 5, 0, 2 * Math.PI);
        cr.clip();
        cr.moveTo(cx - r, cy - r);
        cr.lineTo(cx + r, cy - r);
        cr.lineTo(cx + r, cy - r * 0.05);
        cr.curveTo(cx + r * 0.25, cy - r * 0.22, cx - r * 0.25, cy + r * 0.14, cx - r, cy + r * 0.08);
        cr.closePath();
        const sheen = new Cairo.LinearGradient(0, cy - r, 0, cy + r * 0.1);
        sheen.addColorStopRGBA(0.0, 1, 1, 1, 0.72);
        sheen.addColorStopRGBA(1.0, 1, 1, 1, 0.06);
        cr.setSource(sheen);
        cr.fill();
        cr.restore();

        // 60 precision minute ticks + 12 bold hour ticks
        for (let i = 0; i < 60; i++) {
            const ang = (i * Math.PI) / 30;
            const isQuarter = (i % 15 === 0);
            const isHour = (i % 5 === 0);
            const inner = isQuarter ? r - 14.5 : (isHour ? r - 11.5 : r - 8.5);
            const outer = r - 6.0;
            cr.moveTo(cx + Math.cos(ang) * inner, cy + Math.sin(ang) * inner);
            cr.lineTo(cx + Math.cos(ang) * outer, cy + Math.sin(ang) * outer);
            if (isQuarter) {
                cr.setSourceRGBA(0.14, 0.30, 0.48, 0.94);
                cr.setLineWidth(2.1);
            } else if (isHour) {
                cr.setSourceRGBA(0.22, 0.40, 0.58, 0.78);
                cr.setLineWidth(1.4);
            } else {
                cr.setSourceRGBA(0.42, 0.56, 0.70, 0.42);
                cr.setLineWidth(0.75);
            }
            cr.stroke();
        }

        const now = GLib.DateTime.new_now_local();
        const sec = now.get_second();
        const min = now.get_minute() + sec / 60.0;
        const hr = (now.get_hour() % 12) + min / 60.0;

        const drawHand = (angle, len, width, rgb) => {
            cr.moveTo(cx, cy);
            cr.lineTo(cx + Math.cos(angle) * len, cy + Math.sin(angle) * len);
            cr.setSourceRGB(rgb[0], rgb[1], rgb[2]);
            cr.setLineWidth(width);
            cr.setLineCap(Cairo.LineCap.ROUND);
            cr.stroke();
        };

        drawHand((hr * Math.PI) / 6 - Math.PI / 2, r * 0.50, 3.0, [0.10, 0.22, 0.36]);
        drawHand((min * Math.PI) / 30 - Math.PI / 2, r * 0.70, 2.0, [0.12, 0.28, 0.44]);
        drawHand((sec * Math.PI) / 30 - Math.PI / 2, r * 0.76, 1.1, [0.12, 0.58, 0.90]);

        // Glass center cap jewel
        cr.arc(cx, cy, 3.4, 0, 2 * Math.PI);
        cr.setSourceRGB(0.18, 0.58, 0.92);
        cr.fill();
        cr.arc(cx, cy, 1.5, 0, 2 * Math.PI);
        cr.setSourceRGB(0.95, 0.99, 1.0);
        cr.fill();

        cr.$dispose();
    }

    /**
     * Toggle Win7 Action Center (Notifications + Glass Quick Controls) Flyout
     */
    _toggleGlassControlsFlyout() {
        this._actionCenterFlyout?.toggle(this._actionBtn);
    }

    _createFlyoutBackdrop(kind, monitor, barH) {
        this._flyoutKind = kind;
        this._flyoutOverlay = new St.Widget({
            x: monitor.x,
            y: monitor.y,
            width: monitor.width,
            height: monitor.height - barH,
            reactive: true,
        });
        this._flyoutOverlay.connect('button-press-event', () => {
            this._closeFlyout();
            return Clutter.EVENT_STOP;
        });
        Main.uiGroup.add_child(this._flyoutOverlay);
    }

    _closeBuiltinFlyout() {
        const hadAnalog = Boolean(this._analogCanvas);
        this._flyoutKind = null;
        this._flyoutMonitorIndex = -1;
        this._analogCanvas = null;
        this._flyoutDigitalLabel = null;
        this._flyoutWeekdayLabel = null;
        this._calGridHost = null;
        this._calTitleLabel = null;
        if (this._flyout) {
            this._flyout.destroy();
            this._flyout = null;
        }
        if (this._flyoutOverlay) {
            this._flyoutOverlay.destroy();
            this._flyoutOverlay = null;
        }
        if (hadAnalog && !this._destroyed)
            this._scheduleClockTick();
    }

    _closeAllFlyoutsExcept(except = null) {
        if (except !== 'builtin')
            this._closeBuiltinFlyout();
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

        if (this._analogCanvas) {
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
        if (this._flyoutDigitalLabel)
            this._flyoutDigitalLabel.text = now.format('%H:%M:%S');
        if (this._flyoutWeekdayLabel)
            this._flyoutWeekdayLabel.text = getWeekdayFullName(lang, now.get_day_of_week());
        if (this._analogCanvas)
            this._analogCanvas.queue_repaint();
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
        this._cancelShowDesktopPeekTimer();
        this._closeFlyout();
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
        this._taskBtnMap.clear();
        this._taskOrderIds = [];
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

        if (this._panelVisSignalId) {
            try { Main.layoutManager.panelBox.disconnect(this._panelVisSignalId); } catch (_e) { /* ignore */ }
            this._panelVisSignalId = 0;
        }

        for (const [obj, id] of this._signals) {
            try { obj.disconnect(id); } catch (_e) { /* ignore */ }
        }
        this._signals = [];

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
        if (this._panelWasVisible)
            Main.layoutManager.panelBox.show();
    }
}

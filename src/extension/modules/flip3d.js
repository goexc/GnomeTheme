// Aero7 Glass - Classic Flip 3D Cascading Window Switcher (Super+Tab / Quick Launch button)
// Uses Clutter 3D Y-axis perspective rotation + Clutter.Clone live window actors

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import Graphene from 'gi://Graphene';
import Meta from 'gi://Meta';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {
    clampRectToMonitor,
    fitAspectSize,
    getActiveMonitor,
    getMonitorMetrics,
    getMonitorWorkArea,
    getWorkAreaInsets,
} from './displayMetrics.js';
import { getThemeLang, t } from './i18n.js';

const SUPER_MOD_MASK =
    Clutter.ModifierType.SUPER_MASK |
    Clutter.ModifierType.MOD4_MASK;

const RELEVANT_MOD_MASK =
    Clutter.ModifierType.MOD1_MASK |
    Clutter.ModifierType.CONTROL_MASK |
    Clutter.ModifierType.SUPER_MASK |
    Clutter.ModifierType.META_MASK |
    Clutter.ModifierType.MOD4_MASK;

function extractHoldModifierMask(rawMask) {
    const filtered = (rawMask || 0) & RELEVANT_MOD_MASK;
    if (!filtered || (filtered & SUPER_MOD_MASK))
        return SUPER_MOD_MASK;
    if (filtered & Clutter.ModifierType.MOD1_MASK)
        return Clutter.ModifierType.MOD1_MASK;
    if (filtered & Clutter.ModifierType.CONTROL_MASK)
        return Clutter.ModifierType.CONTROL_MASK;
    if (filtered & Clutter.ModifierType.META_MASK)
        return Clutter.ModifierType.META_MASK | SUPER_MOD_MASK;
    return filtered;
}

function isKeySymbolForHoldModifier(sym, modMask) {
    if ((modMask & SUPER_MOD_MASK) &&
        (sym === Clutter.KEY_Super_L || sym === Clutter.KEY_Super_R))
        return true;
    if ((modMask & Clutter.ModifierType.MOD1_MASK) &&
        (sym === Clutter.KEY_Alt_L || sym === Clutter.KEY_Alt_R ||
         sym === Clutter.KEY_Meta_L || sym === Clutter.KEY_Meta_R ||
         sym === Clutter.KEY_ISO_Level3_Shift))
        return true;
    if ((modMask & Clutter.ModifierType.CONTROL_MASK) &&
        (sym === Clutter.KEY_Control_L || sym === Clutter.KEY_Control_R))
        return true;
    return false;
}

export class AeroFlip3D {
    constructor(settings) {
        this._settings = settings;
        this._isOpen = false;
        this._stickyMode = false;
        this._fromKeybinding = false;
        this._holdModifierMask = 0;
        this._overlay = null;
        this._closingOverlay = null;
        this._grab = null;
        this._cards = [];
        this._windows = [];
        this._activeIndex = 0;
        this._titleLabel = null;
        this._activeMonitor = null;
        this._activeWorkArea = null;
        this._activeMetrics = null;
        this._activeInsets = null;
        this._captionReserve = 0;
        this._keybindingAdded = false;
        this._stickyKeybindingAdded = false;
        this._signals = [];
        this._winWatchSignals = [];
        this._monCanvas = null;
    }

    _clearWinWatchSignals() {
        for (const [obj, id] of this._winWatchSignals) {
            try { obj?.disconnect?.(id); } catch (_e) { /* ignore */ }
        }
        this._winWatchSignals = [];
    }

    _pruneCard(entry, clone) {
        try {
            if (clone && !clone.is_finalized?.())
                clone.source = null;
        } catch (_e) { /* ignore */ }
        if (!this._isOpen)
            return;
        const idx = this._windows.indexOf(entry);
        if (idx < 0)
            return;
        this._windows.splice(idx, 1);
        const [item] = this._cards.splice(idx, 1);
        try {
            if (item?.card && !item.card.is_finalized?.())
                item.card.destroy();
        } catch (_e) { /* ignore */ }
        if (this._cards.length === 0) {
            this.close(false, true);
            return;
        }
        if (this._activeIndex >= this._cards.length)
            this._activeIndex = this._cards.length - 1;
        this._layoutCascade(true);
    }

    get isOpen() {
        return this._isOpen;
    }

    _t(key, vars = null) {
        return t(getThemeLang(this._settings), key, vars);
    }

    _getWallpaperUri() {
        try {
            const bg = new Gio.Settings({ schema_id: 'org.gnome.desktop.background' });
            const uri = bg.get_string('picture-uri') || bg.get_string('picture-uri-dark') || '';
            if (uri && uri.startsWith('file://'))
                return uri;
        } catch (_e) {
            // Ignore
        }
        return null;
    }

    _resolveMonitorBackgroundActor(targetMonitor) {
        try {
            const bgGroup = Main.layoutManager?._backgroundGroup;
            if (!bgGroup || bgGroup.is_finalized?.())
                return null;
            if (Number.isInteger(targetMonitor?.index)) {
                const monBg = bgGroup.get_child_at_index?.(targetMonitor.index);
                if (monBg && !monBg.is_finalized?.()) {
                    const [mw, mh] = monBg.get_size();
                    if (mw > 0 && mh > 0) {
                        return {
                            actor: monBg,
                            offsetX: 0,
                            offsetY: 0,
                            width: targetMonitor.width,
                            height: targetMonitor.height,
                        };
                    }
                }
            }
            const [gw, gh] = bgGroup.get_size();
            if (gw > 0 && gh > 0) {
                return {
                    actor: bgGroup,
                    offsetX: -(targetMonitor?.x || 0),
                    offsetY: -(targetMonitor?.y || 0),
                    width: gw,
                    height: gh,
                };
            }
        } catch (_e) {
            // Fall back to URI wallpaper or dark scrim
        }
        return null;
    }

    enable() {
        if (this._signals.length === 0) {
            const sub = (obj, sig, fn) => {
                if (!obj)
                    return;
                const id = obj.connect(sig, fn);
                this._signals.push([obj, id]);
            };
            sub(Main.overview, 'showing', () => this.close(false));
            sub(Main.layoutManager, 'monitors-changed', () => this.close(false));
        }
        this._syncKeybinding();
    }

    updateSettings() {
        this._syncKeybinding();
    }

    _syncKeybinding() {
        const want = this._settings.get_boolean('enable-flip3d');
        if (want) {
            if (!this._keybindingAdded) {
                try {
                    Main.wm.addKeybinding(
                        'flip3d-shortcut',
                        this._settings,
                        Meta.KeyBindingFlags.NONE,
                        Shell.ActionMode.NORMAL,
                        (...args) => {
                            const binding = args.find(a => a && typeof a.get_name === 'function') || null;
                            this._onShortcutActivated(false, binding);
                        }
                    );
                    this._keybindingAdded = true;
                } catch (e) {
                    logError(e, '[Aero7-Glass] Could not register Flip 3D keybinding');
                }
            }
            if (!this._stickyKeybindingAdded) {
                try {
                    Main.wm.addKeybinding(
                        'flip3d-sticky-shortcut',
                        this._settings,
                        Meta.KeyBindingFlags.IGNORE_AUTOREPEAT ?? Meta.KeyBindingFlags.NONE,
                        Shell.ActionMode.NORMAL,
                        (...args) => {
                            const binding = args.find(a => a && typeof a.get_name === 'function') || null;
                            this._onShortcutActivated(true, binding);
                        }
                    );
                    this._stickyKeybindingAdded = true;
                } catch (e) {
                    logError(e, '[Aero7-Glass] Could not register sticky Flip 3D keybinding');
                }
            }
        } else {
            if (this._isOpen)
                this.close(false, true);
            this._removeKeybindings();
        }
    }

    _removeKeybindings() {
        if (this._keybindingAdded) {
            try {
                Main.wm.removeKeybinding('flip3d-shortcut');
            } catch (_e) {
                // Ignore
            }
            this._keybindingAdded = false;
        }
        if (this._stickyKeybindingAdded) {
            try {
                Main.wm.removeKeybinding('flip3d-sticky-shortcut');
            } catch (_e) {
                // Ignore
            }
            this._stickyKeybindingAdded = false;
        }
    }

    _onShortcutActivated(stickyMode, binding) {
        if (this._isOpen) {
            if (stickyMode) {
                if (!this._stickyMode) {
                    this._stickyMode = true;
                    this._fromKeybinding = false;
                    this._holdModifierMask = 0;
                } else {
                    this.close(false);
                }
            } else {
                const backward = Boolean(binding?.is_reversed?.());
                this._cycle(backward ? -1 : 1);
            }
            return;
        }

        const rawMask = typeof binding?.get_mask === 'function'
            ? binding.get_mask()
            : SUPER_MOD_MASK;
        this._openInternal(stickyMode, null, {
            fromKeybinding: true,
            modifierMask: extractHoldModifierMask(rawMask),
        });
    }

    toggle(stickyMode = false, monitor = null) {
        // Backward compatibility: Quick Launch taskbar button may pass a Monitor object as arg 1.
        let resolvedSticky = Boolean(stickyMode);
        let resolvedMonitor = monitor;
        if (stickyMode && typeof stickyMode === 'object') {
            resolvedMonitor = stickyMode;
            resolvedSticky = true;
        }
        if (this._isOpen) {
            this.close(false);
        } else {
            this.open(resolvedSticky, resolvedMonitor);
        }
    }

    open(stickyMode = false, monitor = null) {
        let resolvedSticky = Boolean(stickyMode);
        let resolvedMonitor = monitor;
        if (stickyMode && typeof stickyMode === 'object') {
            resolvedMonitor = stickyMode;
            resolvedSticky = true;
        }
        this._openInternal(resolvedSticky, resolvedMonitor, {
            fromKeybinding: false,
            modifierMask: SUPER_MOD_MASK,
        });
    }

    _openInternal(stickyMode = false, monitor = null, options = {}) {
        if (this._isOpen)
            return;

        if (this._closingOverlay) {
            try {
                this._closingOverlay.remove_all_transitions();
                this._closingOverlay.destroy();
            } catch (_e) {
                // Ignore
            }
            this._closingOverlay = null;
        }

        const ws = global.workspace_manager.get_active_workspace();
        const wins = global.display.get_tab_list(Meta.TabList.NORMAL, ws).filter(w =>
            !w.skip_taskbar && !w.is_below?.() &&
            (w.get_window_type() === Meta.WindowType.NORMAL ||
            w.get_window_type() === Meta.WindowType.DIALOG)
        );

        const targetMonitor = monitor || getActiveMonitor();
        if (!targetMonitor)
            return;

        this._isOpen = true;
        this._stickyMode = Boolean(stickyMode);
        this._fromKeybinding = Boolean(options.fromKeybinding);
        this._holdModifierMask = this._stickyMode
            ? 0
            : (options.modifierMask || SUPER_MOD_MASK);
        this._activeMonitor = targetMonitor;
        const workArea = getMonitorWorkArea(targetMonitor, this._settings);
        const metrics = getMonitorMetrics(targetMonitor, this._settings);
        const stageScale = metrics.stageScale || 1;
        const margin = Math.round(16 * stageScale);
        const workInsets = getWorkAreaInsets(targetMonitor, workArea);
        this._activeWorkArea = workArea;
        this._activeMetrics = metrics;
        this._activeInsets = workInsets;

        // Include a live Desktop card (matching Windows 7 Flip 3D) so clicking Flip 3D ALWAYS responds even with 0 windows!
        const entries = wins.map(w => ({ kind: 'window', win: w }));
        entries.push({ kind: 'desktop', win: null });

        this._windows = entries;
        this._activeIndex = wins.length > 1 ? 1 : 0;

        const stageW = Math.max(global.stage.width || 0, targetMonitor.x + targetMonitor.width);
        const stageH = Math.max(global.stage.height || 0, targetMonitor.y + targetMonitor.height);
        this._overlay = new St.Widget({
            style_class: 'aero7-flip3d-overlay',
            layout_manager: new Clutter.FixedLayout(),
            x: 0,
            y: 0,
            width: stageW,
            height: stageH,
            clip_to_allocation: true,
            reactive: true,
            can_focus: true,
        });

        this._monCanvas = new St.Widget({
            layout_manager: new Clutter.FixedLayout(),
            x: targetMonitor.x,
            y: targetMonitor.y,
            width: targetMonitor.width,
            height: targetMonitor.height,
            clip_to_allocation: true,
            reactive: false,
        });
        this._overlay.add_child(this._monCanvas);

        // Mask flat 2D windows behind the 3D cascade within the safe work area (above taskbar if present).
        // M16.2: Reuse Main.layoutManager._backgroundGroup via zero-decode Clutter.Clone (avoids CPU PNG/JPG
        // decode hitch on Win+Tab open and eliminates St CSS `background-size: cover` parser warnings).
        const wallUri = this._getWallpaperUri();
        const workRelY = Math.max(0, workArea.y - targetMonitor.y);
        const backdropH = Math.max(100, workArea.height);
        const bgInfo = this._resolveMonitorBackgroundActor(targetMonitor);
        if (bgInfo) {
            const wallClip = new St.Widget({
                x: 0,
                y: workRelY,
                width: targetMonitor.width,
                height: backdropH,
                clip_to_allocation: true,
                x_align: Clutter.ActorAlign.START,
                y_align: Clutter.ActorAlign.START,
            });
            const wallClone = new Clutter.Clone({
                source: bgInfo.actor,
                x: bgInfo.offsetX,
                y: bgInfo.offsetY - workRelY,
                width: bgInfo.width,
                height: bgInfo.height,
            });
            wallClip.add_child(wallClone);
            this._monCanvas.add_child(wallClip);
            const scrim = new St.Widget({
                x: 0,
                y: workRelY,
                width: targetMonitor.width,
                height: backdropH,
                x_align: Clutter.ActorAlign.START,
                y_align: Clutter.ActorAlign.START,
                style: 'background-color: rgba(6, 18, 34, 0.30);',
            });
            this._monCanvas.add_child(scrim);
        } else if (wallUri) {
            const safeUri = wallUri.replace(/"/g, '%22');
            const wallBackdrop = new St.Widget({
                x: 0,
                y: workRelY,
                width: targetMonitor.width,
                height: backdropH,
                clip_to_allocation: true,
                x_align: Clutter.ActorAlign.START,
                y_align: Clutter.ActorAlign.START,
                style: `background-image: url("${safeUri}"); background-size: ${targetMonitor.width}px ${backdropH}px; background-position: center;`,
            });
            this._monCanvas.add_child(wallBackdrop);
            const scrim = new St.Widget({
                x: 0,
                y: workRelY,
                width: targetMonitor.width,
                height: backdropH,
                x_align: Clutter.ActorAlign.START,
                y_align: Clutter.ActorAlign.START,
                style: 'background-color: rgba(6, 18, 34, 0.30);',
            });
            this._monCanvas.add_child(scrim);
        } else {
            const scrim = new St.Widget({
                x: 0,
                y: workRelY,
                width: targetMonitor.width,
                height: backdropH,
                x_align: Clutter.ActorAlign.START,
                y_align: Clutter.ActorAlign.START,
                style: 'background-color: rgba(6, 18, 34, 0.46);',
            });
            this._monCanvas.add_child(scrim);
        }

        this._overlay.connect('button-press-event', () => {
            this.close(false);
            return Clutter.EVENT_STOP;
        });

        this._overlay.connect('scroll-event', (_actor, event) => {
            const dir = event.get_scroll_direction();
            if (dir === Clutter.ScrollDirection.DOWN || dir === Clutter.ScrollDirection.RIGHT) {
                this._cycle(1);
                return Clutter.EVENT_STOP;
            }
            if (dir === Clutter.ScrollDirection.UP || dir === Clutter.ScrollDirection.LEFT) {
                this._cycle(-1);
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });

        this._overlay.connect('key-press-event', (_actor, event) => {
            const sym = event.get_key_symbol();
            const state = event.get_state();
            if (sym === Clutter.KEY_Escape) {
                this.close(false);
                return Clutter.EVENT_STOP;
            }
            if (sym === Clutter.KEY_Return || sym === Clutter.KEY_KP_Enter || sym === Clutter.KEY_space) {
                this.close(true);
                return Clutter.EVENT_STOP;
            }
            if (sym === Clutter.KEY_Tab || sym === Clutter.KEY_Right || sym === Clutter.KEY_Down) {
                const shift = Boolean(state & Clutter.ModifierType.SHIFT_MASK);
                this._cycle(shift ? -1 : 1);
                return Clutter.EVENT_STOP;
            }
            if (sym === Clutter.KEY_ISO_Left_Tab || sym === Clutter.KEY_Left || sym === Clutter.KEY_Up) {
                this._cycle(-1);
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_STOP;
        });

        this._overlay.connect('key-release-event', (_actor, event) => this._onKeyRelease(event));

        // Build 3D tilted live Clutter.Clone cards sized proportionally to targetMonitor's safe canvas
        this._cards = [];
        const tracker = Shell.WindowTracker.get_default();
        const pillW = Math.min(Math.round(620 * stageScale), Math.max(Math.round(240 * stageScale), workArea.width - margin * 2));
        const pillH = Math.round(56 * stageScale);
        const pillBottomGap = Math.round(20 * stageScale);
        const captionReserve = pillH + pillBottomGap + Math.round(14 * stageScale);
        this._captionReserve = captionReserve;

        const availCascadeH = Math.max(Math.round(160 * stageScale), workArea.height - captionReserve - margin * 2);
        const maxCardW = Math.max(
            Math.round(160 * stageScale),
            Math.min(Math.round(workArea.width * 0.40), workArea.width - margin * 3)
        );
        const headerEstH = Math.round(34 * stageScale);
        const maxCardH = Math.max(
            Math.round(108 * stageScale),
            Math.min(Math.round(availCascadeH * 0.62), availCascadeH - headerEstH - Math.round(24 * stageScale))
        );
        const minPreviewW = Math.min(maxCardW, Math.round(140 * stageScale));
        const minPreviewH = Math.min(maxCardH, Math.round(88 * stageScale));
        const headerIconPx = metrics.altTab?.headerIconSize || 18;

        for (let i = 0; i < entries.length; i++) {
            const entry = entries[i];
            const isDesktop = entry.kind === 'desktop';
            const win = entry.win;
            const app = win ? tracker.get_window_app(win) : null;
            const winActor = win ? win.get_compositor_private() : null;

            const card = new St.BoxLayout({
                style_class: 'aero7-flip3d-card',
                orientation: Clutter.Orientation.VERTICAL,
                reactive: true,
                pivot_point: new Graphene.Point({ x: 0.0, y: 0.5 }),
            });

            // Glossy header strip above each 3D window pane
            const hdr = new St.BoxLayout({
                style_class: 'aero7-flip3d-card-header',
                orientation: Clutter.Orientation.HORIZONTAL,
            });
            if (isDesktop) {
                const ic = new St.Icon({ icon_name: 'user-desktop', icon_size: headerIconPx, style: 'margin-right: 8px;' });
                hdr.add_child(ic);
            } else if (app) {
                const ic = app.create_icon_texture(headerIconPx);
                ic.style = 'margin-right: 8px;';
                hdr.add_child(ic);
            }
            const titleText = isDesktop
                ? this._t('taskbar.showDesktop')
                : (win.get_title() || app?.get_name() || this._t('flip3d.windowFallback'));
            const lbl = new St.Label({
                style_class: 'aero7-flip3d-card-title',
                text: titleText,
                y_align: Clutter.ActorAlign.CENTER,
                x_expand: true,
            });
            lbl.clutter_text.ellipsize = Pango.EllipsizeMode.END;
            hdr.add_child(lbl);
            card.add_child(hdr);

            // Live window clone or crisp full-wallpaper Desktop card (preserves aspect ratio on heterogeneous monitors)
            const previewBin = new St.Bin({
                style_class: 'aero7-flip3d-preview',
                clip_to_allocation: true,
                x_align: Clutter.ActorAlign.CENTER,
                y_align: Clutter.ActorAlign.CENTER,
            });
            let previewW = Math.round(maxCardW * 0.72);
            let previewH = Math.round(maxCardH * 0.68);
            const srcActor = isDesktop ? (bgInfo?.actor || Main.layoutManager._backgroundGroup) : winActor;
            if (srcActor && !srcActor.is_finalized?.()) {
                let [aw, ah] = srcActor.get_size();
                if ((aw <= 0 || ah <= 0) && win) {
                    try {
                        const fr = win.get_frame_rect();
                        aw = fr.width;
                        ah = fr.height;
                    } catch (_e) {
                        aw = 0;
                        ah = 0;
                    }
                }
                const srcW = isDesktop ? targetMonitor.width : (aw > 0 ? aw : targetMonitor.width);
                const srcH = isDesktop ? targetMonitor.height : (ah > 0 ? ah : targetMonitor.height);
                const fitted = fitAspectSize(srcW, srcH, maxCardW, maxCardH, {
                    minW: minPreviewW,
                    minH: minPreviewH,
                });
                previewW = fitted.width;
                previewH = fitted.height;
                const clone = new Clutter.Clone({
                    source: srcActor,
                    width: previewW,
                    height: previewH,
                });
                previewBin.set_child(clone);
                if (!isDesktop && win) {
                    const onGone = () => this._pruneCard(entry, clone);
                    try {
                        const id1 = win.connect('unmanaged', onGone);
                        if (id1)
                            this._winWatchSignals.push([win, id1]);
                    } catch (_e) { /* ignore */ }
                    try {
                        const id2 = srcActor.connect('destroy', onGone);
                        if (id2)
                            this._winWatchSignals.push([srcActor, id2]);
                    } catch (_e) { /* ignore */ }
                }
            } else if (isDesktop && wallUri) {
                const safeUri = wallUri.replace(/"/g, '%22');
                const fitted = fitAspectSize(targetMonitor.width, targetMonitor.height, maxCardW, maxCardH, {
                    minW: minPreviewW,
                    minH: minPreviewH,
                });
                previewW = fitted.width;
                previewH = fitted.height;
                previewBin.set_child(new St.Widget({
                    width: previewW,
                    height: previewH,
                    style: `background-image: url("${safeUri}"); background-size: ${previewW}px ${previewH}px; background-position: center;`,
                }));
            } else {
                const fitted = fitAspectSize(targetMonitor.width, targetMonitor.height, Math.round(maxCardW * 0.72), Math.round(maxCardH * 0.68), {
                    minW: minPreviewW,
                    minH: minPreviewH,
                });
                previewW = fitted.width;
                previewH = fitted.height;
                previewBin.set_child(new St.Widget({ width: previewW, height: previewH }));
            }
            card.add_child(previewBin);

            card.connect('button-press-event', () => {
                const curIdx = this._windows.indexOf(entry);
                if (curIdx >= 0)
                    this._activeIndex = curIdx;
                this.close(true);
                return Clutter.EVENT_STOP;
            });

            this._cards.push({
                card,
                entry,
                title: titleText,
                estW: previewW + Math.round(16 * stageScale),
                estH: previewH + headerEstH + Math.round(16 * stageScale),
            });
            this._monCanvas.add_child(card);
        }

        // Bottom Aero glass title pill + hint positioned safely inside monitor work area
        const captionPill = new St.BoxLayout({
            style_class: 'aero7-flip3d-caption-pill',
            orientation: Clutter.Orientation.VERTICAL,
            x_align: Clutter.ActorAlign.CENTER,
        });
        this._titleLabel = new St.Label({
            style_class: 'aero7-flip3d-active-title',
            x_align: Clutter.ActorAlign.CENTER,
        });
        const hintLabel = new St.Label({
            style_class: 'aero7-flip3d-hint',
            text: this._t('flip3d.hint'),
            x_align: Clutter.ActorAlign.CENTER,
        });
        captionPill.add_child(this._titleLabel);
        captionPill.add_child(hintLabel);

        const desiredPillX = Math.round(workArea.x + (workArea.width - pillW) / 2);
        const desiredPillY = Math.round(workArea.y + workArea.height - pillH - pillBottomGap);
        const clampedPill = clampRectToMonitor(desiredPillX, desiredPillY, pillW, pillH, targetMonitor, workInsets, margin);
        captionPill.set_size(clampedPill.width, clampedPill.height);
        captionPill.set_position(clampedPill.x - targetMonitor.x, clampedPill.y - targetMonitor.y);
        this._monCanvas.add_child(captionPill);

        Main.uiGroup.add_child(this._overlay);
        this._overlay.opacity = 0;
        this._overlay.ease({
            opacity: 255,
            duration: 180,
            mode: Clutter.AnimationMode.EASE_OUT_QUAD,
        });

        try {
            this._grab = Main.pushModal(this._overlay, { actionMode: Shell.ActionMode.SYSTEM_MODAL });
            if (!this._grab) {
                this.close(false, true);
                return;
            }
            this._overlay.grab_key_focus();
        } catch (_e) {
            this._grab = null;
            this.close(false, true);
            return;
        }

        // Fast Win+Tab tap in hold-Super mode: if Super was already released before modal grab
        // settled, commit the newly selected front card immediately without flashing the cascade.
        if (!this._stickyMode && this._fromKeybinding && this._holdModifierMask) {
            try {
                const [, , curMods] = global.get_pointer();
                if ((curMods & this._holdModifierMask) === 0) {
                    this.close(true, true);
                    return;
                }
            } catch (_e) {
                // Keep Flip 3D open if pointer modifier query is unavailable
            }
        }

        this._layoutCascade(false);
    }

    _onKeyRelease(event) {
        if (!this._isOpen || this._stickyMode)
            return Clutter.EVENT_PROPAGATE;

        const sym = event.get_key_symbol();
        if (
            sym === Clutter.KEY_Super_L ||
            sym === Clutter.KEY_Super_R ||
            (this._holdModifierMask && isKeySymbolForHoldModifier(sym, this._holdModifierMask))
        ) {
            this.close(true);
            return Clutter.EVENT_STOP;
        }

        if (this._fromKeybinding && this._holdModifierMask) {
            try {
                const [, , mods] = global.get_pointer();
                if ((mods & this._holdModifierMask) === 0) {
                    this.close(true);
                    return Clutter.EVENT_STOP;
                }
            } catch (_e) {
                // Ignore pointer query failure
            }
        }

        return Clutter.EVENT_PROPAGATE;
    }

    _releaseModalGrab() {
        if (!this._grab)
            return;
        const grab = this._grab;
        this._grab = null;
        try {
            Main.popModal(grab);
        } catch (_e) {
            // Already popped
        }
    }

    _cycle(delta) {
        if (this._cards.length <= 1)
            return;
        this._activeIndex = (this._activeIndex + delta + this._cards.length) % this._cards.length;
        this._layoutCascade(true);
    }

    _layoutCascade(animate) {
        const monitor = this._activeMonitor || getActiveMonitor();
        if (!monitor || this._cards.length === 0)
            return;

        const workArea = this._activeWorkArea || getMonitorWorkArea(monitor, this._settings);
        const metrics = this._activeMetrics || getMonitorMetrics(monitor, this._settings);
        const stageScale = metrics.stageScale || 1;
        const margin = Math.round(16 * stageScale);
        const workInsets = this._activeInsets || getWorkAreaInsets(monitor, workArea);
        const bottomReserve = this._captionReserve || Math.round(86 * stageScale);
        const cascadeInsets = {
            ...workInsets,
            bottom: workInsets.bottom + bottomReserve,
        };

        const availW = Math.max(200, workArea.width - margin * 2);
        const availH = Math.max(160, workArea.height - bottomReserve - margin * 2);

        const n = this._cards.length;
        const maxVisible = Math.min(n, 7);

        // Compute centered diagonal cascade span bounded by the frontmost card size
        const frontItem = this._cards[this._activeIndex] || this._cards[0];
        let frontW = frontItem.estW || Math.round(workArea.width * 0.36);
        let frontH = frontItem.estH || Math.round(availH * 0.56);
        try {
            const [, natW] = frontItem.card.get_preferred_width(-1);
            const [, natH] = frontItem.card.get_preferred_height(-1);
            if (natW > 0)
                frontW = Math.ceil(natW);
            if (natH > 0)
                frontH = Math.ceil(natH);
        } catch (_e) {
            // Keep estimate
        }

        const spanX = Math.max(0, Math.min(Math.round(availW * 0.28), Math.round(availW - frontW * 0.96)));
        const spanY = Math.max(0, Math.min(Math.round(availH * 0.16), Math.round(availH - frontH * 0.96)));
        const totalStackW = spanX + Math.round(frontW * 0.92);
        const totalStackH = spanY + Math.round(frontH * 0.96);
        const startStageX = Math.round(workArea.x + margin + Math.max(0, (availW - totalStackW) * 0.48));
        const startStageY = Math.round(workArea.y + margin + Math.max(0, (availH - totalStackH) * 0.45));

        // Order from back-most to front-most (activeIndex is closest to viewer)
        const order = [];
        for (let k = maxVisible - 1; k >= 0; k--) {
            const idx = (this._activeIndex + k) % n;
            order.push({ idx, depth: k });
        }

        // Hide extra cards beyond 7
        const visibleSet = new Set(order.map(o => o.idx));
        for (let i = 0; i < n; i++) {
            if (!visibleSet.has(i))
                this._cards[i].card.hide();
        }

        for (const { idx, depth } of order) {
            const item = this._cards[idx];
            const { card } = item;
            card.show();
            this._monCanvas?.set_child_above_sibling(card, null);

            let cardW = item.estW || frontW;
            let cardH = item.estH || frontH;
            try {
                const [, natW] = card.get_preferred_width(-1);
                const [, natH] = card.get_preferred_height(-1);
                if (natW > 0)
                    cardW = Math.ceil(natW);
                if (natH > 0)
                    cardH = Math.ceil(natH);
            } catch (_e) {
                // Keep estimate
            }

            const t = maxVisible > 1 ? (1.0 - depth / (maxVisible - 1)) : 0.50; // 0 = rear, 1 = front
            const targetScale = 0.62 + t * 0.34;
            const targetOpacity = Math.round(115 + t * 140);
            const targetRotY = -30 + t * 6; // iconic diagonal 3D glass angle

            // Clamp the visible scaled bounds strictly inside monitor safe canvas above caption pill
            const visW = Math.max(40, Math.round(cardW * targetScale));
            const visH = Math.max(30, Math.round(cardH * targetScale));
            const desiredVisX = Math.round(startStageX + t * spanX);
            const desiredVisY = Math.round(startStageY + t * spanY);
            const clamped = clampRectToMonitor(desiredVisX, desiredVisY, visW, visH, monitor, cascadeInsets, margin);

            // Convert clamped visual top-left back to Clutter actor coordinates (pivot_point = (0, 0.5))
            const targetX = clamped.x - monitor.x;
            const targetY = (clamped.y - monitor.y) - Math.round(cardH * (1.0 - targetScale) * 0.5);

            if (animate) {
                card.ease({
                    x: targetX,
                    y: targetY,
                    scale_x: targetScale,
                    scale_y: targetScale,
                    opacity: targetOpacity,
                    rotation_angle_y: targetRotY,
                    duration: 210,
                    mode: Clutter.AnimationMode.EASE_OUT_CUBIC,
                });
            } else {
                card.set_position(targetX, targetY);
                card.scale_x = targetScale;
                card.scale_y = targetScale;
                card.opacity = targetOpacity;
                card.rotation_angle_y = targetRotY;
            }
        }

        const activeCard = this._cards[this._activeIndex];
        if (this._titleLabel && activeCard)
            this._titleLabel.text = activeCard.title || this._t('flip3d.windowFallback');
    }

    close(activateSelected, immediate = false) {
        if (!this._isOpen) {
            this._releaseModalGrab();
            return;
        }
        this._isOpen = false;
        this._stickyMode = false;
        this._fromKeybinding = false;
        this._holdModifierMask = 0;
        this._clearWinWatchSignals();

        const targetEntry = activateSelected ? this._windows[this._activeIndex] : null;

        this._releaseModalGrab();

        if (this._overlay) {
            const ov = this._overlay;
            this._overlay = null;
            if (immediate) {
                try {
                    ov.remove_all_transitions();
                    ov.destroy();
                } catch (_e) {
                    // Ignore
                }
            } else {
                this._closingOverlay = ov;
                ov.ease({
                    opacity: 0,
                    duration: 140,
                    mode: Clutter.AnimationMode.EASE_OUT_QUAD,
                    onComplete: () => {
                        if (this._closingOverlay === ov)
                            this._closingOverlay = null;
                        try { ov.destroy(); } catch (_e) { /* ignore */ }
                    },
                });
            }
        }

        this._cards = [];
        this._windows = [];
        this._titleLabel = null;
        this._monCanvas = null;
        this._activeMonitor = null;
        this._activeWorkArea = null;
        this._activeMetrics = null;
        this._activeInsets = null;
        this._captionReserve = 0;

        if (targetEntry) {
            if (targetEntry.kind === 'desktop') {
                const ws = global.workspace_manager.get_active_workspace();
                for (const w of ws.list_windows()) {
                    if (!w.skip_taskbar && !w.minimized &&
                        (w.get_window_type() === Meta.WindowType.NORMAL || w.get_window_type() === Meta.WindowType.DIALOG))
                        w.minimize();
                }
            } else if (targetEntry.win) {
                try {
                    Main.activateWindow(targetEntry.win);
                } catch (_e) {
                    // Window closed concurrently
                }
            }
        }
    }

    destroy() {
        this.close(false, true);
        this._releaseModalGrab();
        if (this._closingOverlay) {
            try {
                this._closingOverlay.remove_all_transitions();
                this._closingOverlay.destroy();
            } catch (_e) {
                // Ignore
            }
            this._closingOverlay = null;
        }
        this._removeKeybindings();
        for (const [obj, id] of this._signals) {
            try { obj.disconnect(id); } catch (_e) { /* ignore */ }
        }
        this._signals = [];
    }
}

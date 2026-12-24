// Aero7 Glass - LogonUI Four-Corner Chrome, Bottom Brand/IME Bar & Classic Win32 #F0F0F0 Popups
// Includes Ease-of-Access dialog, ruby Power split button/menu (strictly honoring SystemActions policy),
// multi-layout top-left IME switcher, GDM Session picker, and keyboard-navigable Win32 popup menus.

import Cairo from 'gi://cairo';
import Clutter from 'gi://Clutter';
import Gdm from 'gi://Gdm';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import St from 'gi://St';

import * as Layout from 'resource:///org/gnome/shell/ui/layout.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as InputSourceManager from 'resource:///org/gnome/shell/ui/status/keyboard.js';
import * as SystemActions from 'resource:///org/gnome/shell/misc/systemActions.js';

import {
    LOGON_SPRITE_IDS,
    PANEL_HIDDEN_CLASS,
    _clamp,
    _escapeCssUri,
    _logOnce,
    _resolveInputShortCode,
    _safeNewExternalGSettings,
    resolveBrandWatermarkPath,
} from './logonConstants.js';
import {
    paintBrandFallbackEmblem,
    paintEaseOfAccessButton,
    paintPowerSplitSegment,
    paintWin7GlassButtonPlate,
    safeQueueRepaint,
} from './logonSprites.js';

// === FOUR CORNERS & BOTTOM THREE-ZONE CHROME ===

export function hideTopPanel(engine) {
    if (!Main.panel || Main.panel.is_finalized?.())
        return;
    if (!engine._savedPanelState)
        engine._savedPanelState = { panel: Main.panel, origVisible: Boolean(Main.panel.visible) };
    engine._applyActorStyle(
        Main.panel,
        PANEL_HIDDEN_CLASS,
        'background-color: transparent; background-gradient-direction: none; border: none; box-shadow: none;'
    );
    try {
        Main.panel.visible = false;
    } catch (err) {
        _logOnce('hide-panel', err, 'Unable to hide top panel');
    }
}

export function restoreTopPanel(engine) {
    const saved = engine._savedPanelState;
    engine._savedPanelState = null;
    if (!saved || !saved.panel || saved.panel.is_finalized?.())
        return;
    engine._restoreActor(saved.panel);
    try {
        saved.panel.visible = saved.origVisible;
    } catch (err) {
        _logOnce('restore-panel', err, 'Unable to restore top panel');
    }
}

export function buildBrandWatermark(engine, m) {
    const brand = resolveBrandWatermarkPath(engine._resolveLang());
    if (brand) {
        return new St.Widget({
            style_class: 'aero7-lock-brand-watermark',
            width: m.brandW,
            height: m.brandH,
            opacity: 242,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
            reactive: false,
            style: [
                `width: ${m.brandW}px;`,
                `height: ${m.brandH}px;`,
                `background-image: url("${_escapeCssUri(brand.uri)}");`,
                `background-size: ${m.brandW}px ${m.brandH}px;`,
                'background-repeat: no-repeat;',
            ].join(' '),
        });
    }

    const fallbackBox = new St.BoxLayout({
        style_class: 'aero7-lock-brand-fallback',
        orientation: Clutter.Orientation.HORIZONTAL,
        x_align: Clutter.ActorAlign.CENTER,
        y_align: Clutter.ActorAlign.CENTER,
        reactive: false,
        style: 'spacing: 10px;',
    });

    const emblemSize = Math.max(24, Math.round(m.brandH * 0.56));
    const emblem = new St.DrawingArea({
        width: Math.round(emblemSize * 1.12),
        height: emblemSize,
        y_align: Clutter.ActorAlign.CENTER,
    });
    emblem.connect('repaint', (area) => paintBrandFallbackEmblem(area));
    fallbackBox.add_child(emblem);

    const titleFont = Math.max(20, Math.round(m.brandH * 0.48));
    const editionFont = Math.max(15, Math.round(m.brandH * 0.36));

    fallbackBox.add_child(new St.Label({
        style_class: 'aero7-lock-brand-fallback-title',
        text: 'Aero7',
        y_align: Clutter.ActorAlign.CENTER,
        style: `font-size: ${titleFont}px; font-weight: 300; color: rgba(255, 255, 255, 0.94); text-shadow: 0 2px 10px rgba(0, 10, 26, 0.78);`,
    }));
    fallbackBox.add_child(new St.Label({
        style_class: 'aero7-lock-brand-fallback-edition',
        text: 'Glass',
        y_align: Clutter.ActorAlign.CENTER,
        style: `font-size: ${editionFont}px; font-weight: 300; color: rgba(235, 248, 255, 0.86); text-shadow: 0 2px 10px rgba(0, 10, 26, 0.74);`,
    }));
    return fallbackBox;
}

export function buildTopLeftLanguageBar(engine, dialog, m) {
    const parent = engine._resolveOverlayParent(dialog);
    if (!parent || parent.is_finalized?.())
        return null;

    const container = new St.Widget({
        style_class: 'aero7-logon-top-left-chrome',
        layout_manager: new Clutter.BinLayout(),
        reactive: false,
        width: m.monitor.width,
        height: m.monitor.height,
    });
    try {
        container.add_constraint(new Layout.MonitorConstraint({ primary: true }));
    } catch (err) {
        _logOnce('tl-constraint', err, 'Fallback monitor positioning for top-left language bar');
        container.set_position(m.monitor.x, m.monitor.y);
        container.set_size(m.monitor.width, m.monitor.height);
    }

    const imeLabel = new St.Label({
        style_class: 'aero7-lock-ime-label',
        text: getCurrentInputShortCode(engine),
        x_align: Clutter.ActorAlign.CENTER,
        y_align: Clutter.ActorAlign.CENTER,
        style: `font-size: ${Math.max(11, m.fontBase)}px; font-weight: 700; color: #FFFFFF; text-shadow: 0 1px 2px rgba(0, 24, 62, 0.76);`,
    });
    engine._imeLabel = imeLabel;

    // Win7 LogonUI blue-glass square language indicator at top-left rendered via 9-slice sprites
    // (btn-blue-*.png -> btn-glass-*.png -> Cairo plate fallback; visible ONLY when >=2 layouts exist)
    const imeState = { hover: false, active: false, menuOpen: false, focus: false };
    const imeContent = new St.Widget({
        layout_manager: new Clutter.BinLayout(),
        style: `min-width: ${m.imeSize}px; min-height: ${m.imeSize}px;`,
    });
    const imeBgCanvas = new St.DrawingArea({
        x_expand: true,
        y_expand: true,
    });
    imeBgCanvas.connect('repaint', (area) => {
        const [w, h] = area.get_surface_size();
        if (w < 8 || h < 8)
            return;
        const active = imeState.active || imeState.menuOpen;
        const hover = imeState.hover || imeState.menuOpen;
        const blueName = active
            ? LOGON_SPRITE_IDS.btnBluePressed
            : (hover ? LOGON_SPRITE_IDS.btnBlueHover : (imeState.focus ? LOGON_SPRITE_IDS.btnBlueFocus : LOGON_SPRITE_IDS.btnBlueNormal));
        const glassName = active
            ? LOGON_SPRITE_IDS.btnGlassPressed
            : (hover ? LOGON_SPRITE_IDS.btnGlassHover : (imeState.focus ? LOGON_SPRITE_IDS.btnGlassFocus : LOGON_SPRITE_IDS.btnGlassNormal));
        const bgSurf = engine._loadPngSurface(blueName)
            || engine._loadPngSurface(LOGON_SPRITE_IDS.btnBlueNormal)
            || engine._loadPngSurface(glassName)
            || engine._loadPngSurface(LOGON_SPRITE_IDS.btnGlassNormal);
        if (bgSurf) {
            const cr = area.get_context();
            cr.setOperator(Cairo.Operator.CLEAR);
            cr.paint();
            cr.setOperator(Cairo.Operator.OVER);
            engine._drawNineSliceSurface(cr, bgSurf, w, h, { left: 4, right: 4, top: 4, bottom: 4 });
            cr.$dispose();
            return;
        }
        paintWin7GlassButtonPlate(engine, area, { hover, active, focus: imeState.focus });
    });
    imeLabel.set_style(`padding: 0 6px; font-size: ${Math.max(11, m.fontBase)}px; font-weight: 700; color: #FFFFFF; text-shadow: 0 1px 2px rgba(0, 24, 62, 0.76);`);
    imeContent.add_child(imeBgCanvas);
    imeContent.add_child(imeLabel);

    const buildImeStyle = () => {
        const lit = imeState.hover || imeState.menuOpen || imeState.focus;
        return [
            `min-width: ${m.imeSize}px;`,
            `height: ${m.imeSize}px;`,
            'padding: 0;',
            `margin-top: ${m.imeTop}px;`,
            `margin-left: ${m.imeLeft}px;`,
            'border: none;',
            'border-radius: 3px;',
            'background-color: transparent;',
            'background-gradient-direction: none;',
            lit ? 'box-shadow: 0 0 8px rgba(71, 220, 255, 0.84);' : 'box-shadow: none;',
        ].join(' ');
    };

    let lastImeStyle = buildImeStyle();
    const imeBtn = new St.Button({
        style_class: 'aero7-lock-ime-btn',
        accessible_name: engine._t('inputLanguage'),
        reactive: true,
        can_focus: true,
        track_hover: true,
        x_align: Clutter.ActorAlign.START,
        y_align: Clutter.ActorAlign.START,
        child: imeContent,
        style: lastImeStyle,
        visible: getOrderedInputSources(engine).length >= 2,
    });
    imeBtn._aeroState = imeState;
    imeBtn._aeroSync = () => {
        if (imeBtn.is_finalized?.())
            return;
        const nextStyle = buildImeStyle();
        if (nextStyle !== lastImeStyle) {
            lastImeStyle = nextStyle;
            imeBtn.set_style(nextStyle);
        }
        safeQueueRepaint(imeBgCanvas, engine);
    };
    imeBtn.connect('notify::hover', () => {
        imeState.hover = Boolean(imeBtn.hover);
        imeBtn._aeroSync();
    });
    imeBtn.connect('key-focus-in', () => {
        imeState.focus = true;
        imeBtn._aeroSync();
    });
    imeBtn.connect('key-focus-out', () => {
        imeState.focus = false;
        imeBtn._aeroSync();
    });
    imeBtn.connect('button-press-event', () => {
        imeState.active = true;
        imeBtn._aeroSync();
        return Clutter.EVENT_PROPAGATE;
    });
    imeBtn.connect('button-release-event', () => {
        imeState.active = false;
        imeBtn._aeroSync();
        return Clutter.EVENT_PROPAGATE;
    });
    imeBtn.connect('leave-event', () => {
        imeState.active = false;
        imeBtn._aeroSync();
        return Clutter.EVENT_PROPAGATE;
    });
    imeBtn.connect('clicked', () => {
        imeState.active = false;
        imeBtn._aeroSync();
        onImeButtonClicked(engine, dialog, imeBtn, m);
    });

    engine._imeBtn = imeBtn;
    container.add_child(imeBtn);
    parent.add_child(container);
    return engine._trackInjected(container);
}

export function getAvailableGdmSessions(engine, dialog) {
    if (engine._mode !== 'gdm')
        return [];
    try {
        const user = dialog?._user;
        if (user && user.is_loaded && user.is_logged_in?.())
            return [];
        const ids = Gdm?.get_session_ids?.() || [];
        if (ids.length <= 1)
            return [];
        return ids.map((id) => {
            const info = Gdm.get_session_name_and_description?.(id);
            const name = Array.isArray(info) ? (info[0] || id) : id;
            return { id, name };
        }).sort((a, b) => a.name.localeCompare(b.name));
    } catch (err) {
        _logOnce('gdm-sessions', err, 'Failed to query GDM session list');
        return [];
    }
}

export function buildBottomChrome(engine, dialog, m, styles) {
    connectInputSourceManager(engine);

    const parent = engine._resolveOverlayParent(dialog);
    if (!parent || parent.is_finalized?.())
        return null;

    const container = new St.Widget({
        style_class: 'aero7-lock-bottom-chrome',
        layout_manager: new Clutter.BinLayout(),
        reactive: false,
        width: m.monitor.width,
        height: m.monitor.height,
    });
    try {
        container.add_constraint(new Layout.MonitorConstraint({ primary: true }));
    } catch (err) {
        _logOnce('bottom-constraint', err, 'Fallback monitor positioning for bottom chrome');
        container.set_position(m.monitor.x, m.monitor.y);
        container.set_size(m.monitor.width, m.monitor.height);
    }

    const bar = new St.BoxLayout({
        style_class: 'aero7-lock-bottom-bar',
        orientation: Clutter.Orientation.HORIZONTAL,
        x_expand: true,
        y_expand: true,
        x_align: Clutter.ActorAlign.FILL,
        y_align: Clutter.ActorAlign.END,
        reactive: false,
        style: `padding: 0 ${m.edgePadX}px ${m.edgePadBottom}px ${m.edgePadX}px;`,
    });

    const sideMinW = m.powerMainW + m.powerArrowW + m.a11yW + Math.round(8 * m.density)
        + (engine._mode === 'gdm' ? Math.round(37 * m.density) : 0);

    // 1. Bottom-Left: Blue crystal "Ease of Access" button
    const leftZone = new St.BoxLayout({
        orientation: Clutter.Orientation.HORIZONTAL,
        y_align: Clutter.ActorAlign.END,
        x_align: Clutter.ActorAlign.START,
        style: `min-width: ${sideMinW}px;`,
    });

    const a11yState = { hover: false, active: false, menuOpen: false, focus: false };
    const a11yCanvas = new St.DrawingArea({ width: m.a11yW, height: m.a11yH });
    a11yCanvas.connect('repaint', (area) => {
        const [w, h] = area.get_surface_size();
        if (w < 16 || h < 14)
            return;
        const active = a11yState.active || a11yState.menuOpen;
        const hover = a11yState.hover || a11yState.menuOpen;
        const bgName = active
            ? 'btn-glass-pressed.png'
            : (hover ? 'btn-glass-hover.png' : (a11yState.focus ? 'btn-glass-focus.png' : 'btn-glass-normal.png'));
        const bgSurf = engine._loadPngSurface(bgName) || engine._loadPngSurface('btn-glass-normal.png');
        const glyphSurf = engine._loadPngSurface('glyph-a11y.png');
        if (bgSurf && glyphSurf) {
            const cr = area.get_context();
            cr.setOperator(Cairo.Operator.CLEAR);
            cr.paint();
            cr.setOperator(Cairo.Operator.OVER);
            engine._drawNineSliceSurface(cr, bgSurf, w, h, { left: 5, right: 5, top: 5, bottom: 5 });
            const gSize = Math.round(24 * (m.density / 1.25));
            engine._drawCenteredSurface(cr, glyphSurf, w, h, gSize, gSize, 0, active ? 0.5 : 0);
            cr.$dispose();
            return;
        }
        paintEaseOfAccessButton(area, a11yState, !bgSurf, !glyphSurf);
    });

    const buildA11yStyle = () => {
        const lit = a11yState.hover || a11yState.menuOpen || a11yState.focus;
        const parts = [
            'padding: 0;',
            'border: none;',
            'border-radius: 3px;',
            'background-color: transparent;',
            'background-gradient-direction: none;',
            lit ? 'box-shadow: 0 0 8px rgba(71, 220, 255, 0.78);' : 'box-shadow: none;',
        ];
        return parts.join(' ');
    };

    let lastA11yStyle = buildA11yStyle();
    const a11yBtn = new St.Button({
        style_class: 'aero7-lock-a11y-btn',
        accessible_name: engine._t('easeOfAccess'),
        reactive: true,
        can_focus: true,
        track_hover: true,
        width: m.a11yW,
        height: m.a11yH,
        child: a11yCanvas,
        style: lastA11yStyle,
    });
    a11yBtn._aeroState = a11yState;
    a11yBtn._aeroSync = () => {
        if (a11yBtn.is_finalized?.())
            return;
        const nextStyle = buildA11yStyle();
        if (nextStyle !== lastA11yStyle) {
            lastA11yStyle = nextStyle;
            a11yBtn.set_style(nextStyle);
        }
        safeQueueRepaint(a11yCanvas, engine);
    };
    a11yBtn.connect('notify::hover', () => {
        a11yState.hover = Boolean(a11yBtn.hover);
        a11yBtn._aeroSync();
    });
    a11yBtn.connect('key-focus-in', () => {
        a11yState.focus = true;
        a11yBtn._aeroSync();
    });
    a11yBtn.connect('key-focus-out', () => {
        a11yState.focus = false;
        a11yBtn._aeroSync();
    });
    a11yBtn.connect('button-press-event', () => {
        a11yState.active = true;
        a11yBtn._aeroSync();
        return Clutter.EVENT_PROPAGATE;
    });
    a11yBtn.connect('button-release-event', () => {
        a11yState.active = false;
        a11yBtn._aeroSync();
        return Clutter.EVENT_PROPAGATE;
    });
    a11yBtn.connect('leave-event', () => {
        a11yState.active = false;
        a11yBtn._aeroSync();
        return Clutter.EVENT_PROPAGATE;
    });
    a11yBtn.connect('clicked', () => {
        a11yState.active = false;
        a11yBtn._aeroSync();
        toggleA11yMenu(engine, dialog, a11yBtn, m);
    });
    engine._a11yBtn = a11yBtn;
    leftZone.add_child(a11yBtn);
    bar.add_child(leftZone);

    // 2. Bottom-Center: Localized White Brand Watermark
    const centerZone = new St.BoxLayout({
        orientation: Clutter.Orientation.HORIZONTAL,
        x_expand: true,
        x_align: Clutter.ActorAlign.CENTER,
        y_align: Clutter.ActorAlign.END,
        style: `margin-bottom: ${Math.max(0, m.brandPadBottom - m.edgePadBottom)}px;`,
    });
    centerZone.add_child(buildBrandWatermark(engine, m));
    bar.add_child(centerZone);

    // 3. Bottom-Right: [GDM Session selector] + Win7 Network Status glass button + Ruby Power Split Button (`⏻ | ▴`)
    const rightZone = new St.BoxLayout({
        orientation: Clutter.Orientation.HORIZONTAL,
        x_align: Clutter.ActorAlign.END,
        y_align: Clutter.ActorAlign.END,
        style: `min-width: ${sideMinW}px; spacing: ${Math.max(6, Math.round(8 * m.density))}px;`,
    });

    const buildSpriteIconGlassButton = ({
        styleClass,
        accessibleName,
        width,
        height,
        iconActor,
        preferBlue = false,
        visible = true,
        onClick,
    }) => {
        const st = { hover: false, active: false, menuOpen: false, focus: false };
        const wrap = new St.Widget({
            layout_manager: new Clutter.BinLayout(),
            width,
            height,
        });
        const bgCanvas = new St.DrawingArea({ width, height });
        bgCanvas.connect('repaint', (area) => {
            const [w, h] = area.get_surface_size();
            if (w < 12 || h < 12)
                return;
            const active = st.active || st.menuOpen;
            const hover = st.hover || st.menuOpen;
            const primaryName = preferBlue
                ? (active ? LOGON_SPRITE_IDS.btnBluePressed : (hover ? LOGON_SPRITE_IDS.btnBlueHover : (st.focus ? LOGON_SPRITE_IDS.btnBlueFocus : LOGON_SPRITE_IDS.btnBlueNormal)))
                : (active ? LOGON_SPRITE_IDS.btnGlassPressed : (hover ? LOGON_SPRITE_IDS.btnGlassHover : (st.focus ? LOGON_SPRITE_IDS.btnGlassFocus : LOGON_SPRITE_IDS.btnGlassNormal)));
            const altName = preferBlue
                ? (active ? LOGON_SPRITE_IDS.btnGlassPressed : (hover ? LOGON_SPRITE_IDS.btnGlassHover : (st.focus ? LOGON_SPRITE_IDS.btnGlassFocus : LOGON_SPRITE_IDS.btnGlassNormal)))
                : (active ? LOGON_SPRITE_IDS.btnBluePressed : (hover ? LOGON_SPRITE_IDS.btnBlueHover : (st.focus ? LOGON_SPRITE_IDS.btnBlueFocus : LOGON_SPRITE_IDS.btnBlueNormal)));
            const bgSurf = engine._loadPngSurface(primaryName)
                || engine._loadPngSurface(altName)
                || engine._loadPngSurface(LOGON_SPRITE_IDS.btnGlassNormal)
                || engine._loadPngSurface(LOGON_SPRITE_IDS.btnBlueNormal);
            if (bgSurf) {
                const cr = area.get_context();
                cr.setOperator(Cairo.Operator.CLEAR);
                cr.paint();
                cr.setOperator(Cairo.Operator.OVER);
                engine._drawNineSliceSurface(cr, bgSurf, w, h, { left: 5, right: 5, top: 5, bottom: 5 });
                cr.$dispose();
                return;
            }
            paintWin7GlassButtonPlate(engine, area, { hover, active, focus: st.focus });
        });
        wrap.add_child(bgCanvas);
        wrap.add_child(iconActor);

        const buildBtnStyle = () => {
            const lit = st.hover || st.menuOpen || st.focus;
            return [
                'padding: 0;',
                'border: none;',
                'border-radius: 3px;',
                'background-color: transparent;',
                'background-gradient-direction: none;',
                lit ? 'box-shadow: 0 0 8px rgba(71, 220, 255, 0.78);' : 'box-shadow: none;',
            ].join(' ');
        };

        let lastBtnStyle = buildBtnStyle();
        const btn = new St.Button({
            style_class: styleClass,
            accessible_name: accessibleName,
            reactive: true,
            can_focus: true,
            track_hover: true,
            width,
            height,
            child: wrap,
            visible,
            style: lastBtnStyle,
        });
        btn._aeroState = st;
        btn._aeroSync = () => {
            if (btn.is_finalized?.())
                return;
            const nextStyle = buildBtnStyle();
            if (nextStyle !== lastBtnStyle) {
                lastBtnStyle = nextStyle;
                btn.set_style(nextStyle);
            }
            safeQueueRepaint(bgCanvas, engine);
        };
        btn.connect('notify::hover', () => {
            st.hover = Boolean(btn.hover);
            btn._aeroSync();
        });
        btn.connect('key-focus-in', () => {
            st.focus = true;
            btn._aeroSync();
        });
        btn.connect('key-focus-out', () => {
            st.focus = false;
            btn._aeroSync();
        });
        btn.connect('button-press-event', () => {
            st.active = true;
            btn._aeroSync();
            return Clutter.EVENT_PROPAGATE;
        });
        btn.connect('button-release-event', () => {
            st.active = false;
            btn._aeroSync();
            return Clutter.EVENT_PROPAGATE;
        });
        btn.connect('leave-event', () => {
            st.active = false;
            btn._aeroSync();
            return Clutter.EVENT_PROPAGATE;
        });
        btn.connect('clicked', () => {
            st.active = false;
            btn._aeroSync();
            if (typeof onClick === 'function')
                onClick(btn);
        });
        return btn;
    };

    if (engine._mode === 'gdm') {
        const sessions = getAvailableGdmSessions(engine, dialog);
        const sessionIcon = new St.Icon({
            icon_name: 'emblem-system-symbolic',
            icon_size: Math.round(16 * (m.density / 1.25)),
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
            style: 'color: rgba(255, 255, 255, 0.92);',
        });
        const sessionBtn = buildSpriteIconGlassButton({
            styleClass: 'aero7-gdm-session-btn',
            accessibleName: engine._t('sessionTitle'),
            width: m.powerH,
            height: m.powerH,
            iconActor: sessionIcon,
            preferBlue: false,
            visible: sessions.length > 1,
            onClick: (btn) => toggleSessionMenu(engine, dialog, btn, m),
        });
        engine._sessionBtn = sessionBtn;
        rightZone.add_child(sessionBtn);
    }

    // Authentic Win7 LogonUI bottom-right Network status glass button (left of crimson Power split button)
    const netIcon = new St.Icon({
        icon_name: 'network-wired-symbolic',
        icon_size: Math.round(16 * (m.density / 1.25)),
        x_align: Clutter.ActorAlign.CENTER,
        y_align: Clutter.ActorAlign.CENTER,
        style: 'color: rgba(255, 255, 255, 0.94);',
    });
    engine._netIcon = netIcon;
    const netBtn = buildSpriteIconGlassButton({
        styleClass: 'aero7-lock-net-btn',
        accessibleName: engine._t('networkTitle'),
        width: m.a11yW,
        height: m.powerH,
        iconActor: netIcon,
        preferBlue: false,
        visible: true,
        onClick: (btn) => toggleNetworkStatusPopup(engine, dialog, btn, m),
    });
    engine._netBtn = netBtn;
    rightZone.add_child(netBtn);
    probeLogonNetworkStatus(engine);
    probeCanHibernate(engine);

    const powerSplitWrap = new St.BoxLayout({
        style_class: 'aero7-lock-power-split',
        orientation: Clutter.Orientation.HORIZONTAL,
        style: 'spacing: 0px; border: none; background-color: transparent; background-gradient-direction: none; box-shadow: none;',
    });

    const makePowerSeg = (isArrowCap, segW) => {
        const segState = { hover: false, active: false, menuOpen: false, focus: false };
        const spPrefix = isArrowCap ? 'power-arrow' : 'power-main';
        const glyphName = isArrowCap ? 'glyph-chevron-up.png' : 'glyph-power.png';

        const canvas = new St.DrawingArea({ width: segW, height: m.powerH });
        canvas.connect('repaint', (area) => {
            const [w, h] = area.get_surface_size();
            if (w < 12 || h < 14)
                return;
            const active = segState.active || segState.menuOpen;
            const hover = segState.hover || segState.menuOpen;
            const bgName = active
                ? `${spPrefix}-pressed.png`
                : (hover ? `${spPrefix}-hover.png` : (segState.focus ? `${spPrefix}-focus.png` : `${spPrefix}-normal.png`));
            const bgSurf = engine._loadPngSurface(bgName) || engine._loadPngSurface(`${spPrefix}-normal.png`);
            const glyphSurf = engine._loadPngSurface(glyphName);

            if (bgSurf && glyphSurf) {
                const cr = area.get_context();
                cr.setOperator(Cairo.Operator.CLEAR);
                cr.paint();
                cr.setOperator(Cairo.Operator.OVER);
                const margins = isArrowCap
                    ? { left: 2, right: 5, top: 4, bottom: 4 }
                    : { left: 5, right: 2, top: 4, bottom: 4 };
                engine._drawNineSliceSurface(cr, bgSurf, w, h, margins);
                const gw = isArrowCap ? Math.round(9 * (m.density / 1.25)) : Math.round(24 * (m.density / 1.25));
                const gh = isArrowCap ? Math.round(6 * (m.density / 1.25)) : Math.round(24 * (m.density / 1.25));
                engine._drawCenteredSurface(cr, glyphSurf, w, h, gw, gh, 0, active ? 0.5 : 0);
                cr.$dispose();
                return;
            }
            paintPowerSplitSegment(area, isArrowCap, segState, !bgSurf, !glyphSurf);
        });

        const buildSegStyle = () => {
            const lit = segState.hover || segState.menuOpen || segState.focus;
            return [
                'padding: 0;',
                'margin: 0;',
                'border: none;',
                `border-radius: ${isArrowCap ? '0px 3px 3px 0px' : '3px 0px 0px 3px'};`,
                'background-color: transparent;',
                'background-gradient-direction: none;',
                lit ? 'box-shadow: 0 0 8px rgba(255, 84, 72, 0.72);' : 'box-shadow: none;',
            ].join(' ');
        };

        let lastSegStyle = buildSegStyle();
        const segBtn = new St.Button({
            style_class: isArrowCap ? 'aero7-lock-power-arrow-btn' : 'aero7-lock-power-main-btn',
            accessible_name: isArrowCap ? engine._t('powerTitle') : engine._t('shutdown'),
            reactive: true,
            can_focus: true,
            track_hover: true,
            width: segW,
            height: m.powerH,
            child: canvas,
            style: lastSegStyle,
        });
        segBtn._aeroState = segState;
        segBtn._aeroSync = () => {
            if (segBtn.is_finalized?.())
                return;
            const nextStyle = buildSegStyle();
            if (nextStyle !== lastSegStyle) {
                lastSegStyle = nextStyle;
                segBtn.set_style(nextStyle);
            }
            safeQueueRepaint(canvas, engine);
        };

        segBtn.connect('notify::hover', () => {
            segState.hover = Boolean(segBtn.hover);
            segBtn._aeroSync();
        });
        segBtn.connect('key-focus-in', () => {
            segState.focus = true;
            segBtn._aeroSync();
        });
        segBtn.connect('key-focus-out', () => {
            segState.focus = false;
            segBtn._aeroSync();
        });
        segBtn.connect('button-press-event', () => {
            segState.active = true;
            segBtn._aeroSync();
            return Clutter.EVENT_PROPAGATE;
        });
        segBtn.connect('button-release-event', () => {
            segState.active = false;
            segBtn._aeroSync();
            return Clutter.EVENT_PROPAGATE;
        });
        segBtn.connect('leave-event', () => {
            segState.active = false;
            segBtn._aeroSync();
            return Clutter.EVENT_PROPAGATE;
        });
        segBtn.connect('clicked', () => {
            segState.active = false;
            segBtn._aeroSync();
            if (isArrowCap) {
                togglePowerMenu(engine, dialog, powerSplitWrap, m);
            } else {
                const sysActions = getSystemActions();
                if (isPowerActionExplicitlyDenied(sysActions, 'shutdown')) {
                    togglePowerMenu(engine, dialog, powerSplitWrap, m);
                    return;
                }
                closeActivePopup(engine);
                invokePowerAction(engine, 'shutdown');
            }
        });
        return segBtn;
    };

    engine._powerMainBtn = makePowerSeg(false, m.powerMainW);
    engine._powerArrowBtn = makePowerSeg(true, m.powerArrowW);
    powerSplitWrap.add_child(engine._powerMainBtn);
    powerSplitWrap.add_child(engine._powerArrowBtn);
    rightZone.add_child(powerSplitWrap);

    bar.add_child(rightZone);
    container.add_child(bar);
    parent.add_child(container);
    return engine._trackInjected(container);
}

export function destroyCornerChrome(engine) {
    closeActivePopup(engine);
    for (const actor of [engine._bottomChrome, engine._topLeftChrome]) {
        if (!actor)
            continue;
        engine._injectedActors.delete(actor);
        try {
            if (!actor.is_finalized?.())
                actor.destroy();
        } catch (err) {
            _logOnce('destroy-chrome', err, 'Failed to destroy corner chrome');
        }
    }
    engine._bottomChrome = null;
    engine._topLeftChrome = null;
    engine._a11yBtn = null;
    engine._sessionBtn = null;
    engine._netBtn = null;
    engine._netIcon = null;
    engine._netState = null;
    engine._imeBtn = null;
    engine._imeLabel = null;
    engine._powerMainBtn = null;
    engine._powerArrowBtn = null;
}

export function probeLogonNetworkStatus(engine) {
    engine._netState = {
        mode: engine._mode,
        kind: 'unknown',
        connected: false,
        summary: engine._mode === 'gdm'
            ? engine._t('networkGdmNotice')
            : engine._t('networkOffline'),
    };

    const applyIconAndLabel = (kind, connected, summary) => {
        if (engine._destroyed)
            return;
        engine._netState = { mode: engine._mode, kind, connected, summary };
        if (engine._netIcon && !engine._netIcon.is_finalized?.()) {
            if (!connected && kind !== 'unknown')
                engine._netIcon.icon_name = 'network-offline-symbolic';
            else if (kind === 'wifi')
                engine._netIcon.icon_name = 'network-wireless-signal-excellent-symbolic';
            else
                engine._netIcon.icon_name = 'network-wired-symbolic';
        }
        if (engine._netBtn && !engine._netBtn.is_finalized?.())
            engine._netBtn.accessible_name = `${engine._t('networkTitle')}: ${summary}`;
    };

    if (engine._mode === 'gdm') {
        applyIconAndLabel('unknown', true, engine._t('networkGdmNotice'));
        return;
    }

    // User unlock-dialog mode: probe NetworkManager via NM typelib or system D-Bus safely
    (async () => {
        try {
            const nmMod = await import('gi://NM');
            const NM = nmMod?.default;
            if (NM && typeof NM.Client?.new === 'function') {
                const client = NM.Client.new(null);
                const state = client?.get_state?.();
                const primary = client?.get_primary_connection?.();
                const connType = String(primary?.get_connection_type?.() || '').toLowerCase();
                const isConnected = state === NM.State?.CONNECTED_GLOBAL ||
                    state === NM.State?.CONNECTED_SITE ||
                    state === NM.State?.CONNECTED_LOCAL ||
                    Boolean(primary);
                if (!isConnected) {
                    applyIconAndLabel('offline', false, engine._t('networkOffline'));
                } else if (connType.includes('wireless') || connType.includes('wifi')) {
                    const ssid = primary?.get_id?.() || '';
                    const label = ssid
                        ? `${engine._t('networkConnectedWifi')} (${ssid})`
                        : engine._t('networkConnectedWifi');
                    applyIconAndLabel('wifi', true, label);
                } else {
                    applyIconAndLabel('wired', true, engine._t('networkConnectedWired'));
                }
                return;
            }
        } catch (_nmErr) {
            // Fall through to lightweight system D-Bus NetworkManager query
        }

        try {
            Gio.DBus.system.call(
                'org.freedesktop.NetworkManager',
                '/org/freedesktop/NetworkManager',
                'org.freedesktop.DBus.Properties',
                'GetAll',
                new GLib.Variant('(s)', ['org.freedesktop.NetworkManager']),
                new GLib.VariantType('(a{sv})'),
                Gio.DBusCallFlags.NONE,
                1500,
                null,
                (conn, res) => {
                    if (engine._destroyed)
                        return;
                    try {
                        const reply = conn.call_finish(res);
                        const props = reply?.recursiveUnpack?.()?.[0] || {};
                        const nmState = Number(props.State ?? 0);
                        const primaryType = String(props.PrimaryConnectionType || '').toLowerCase();
                        const connected = nmState >= 50; // NM_STATE_CONNECTED_LOCAL..GLOBAL
                        if (!connected)
                            applyIconAndLabel('offline', false, engine._t('networkOffline'));
                        else if (primaryType.includes('wireless') || primaryType.includes('wifi'))
                            applyIconAndLabel('wifi', true, engine._t('networkConnectedWifi'));
                        else
                            applyIconAndLabel('wired', true, engine._t('networkConnectedWired'));
                    } catch (_e) {
                        applyIconAndLabel('unknown', false, engine._t('networkOffline'));
                    }
                }
            );
        } catch (_dbusErr) {
            applyIconAndLabel('unknown', false, engine._t('networkOffline'));
        }
    })();
}

export function toggleNetworkStatusPopup(engine, dialog, anchor, m) {
    if (engine._mode !== 'gdm')
        probeLogonNetworkStatus(engine);
    const st = engine._netState || {
        kind: 'unknown',
        connected: false,
        summary: engine._mode === 'gdm' ? engine._t('networkGdmNotice') : engine._t('networkOffline'),
    };
    const iconName = (!st.connected && st.kind !== 'unknown')
        ? 'network-offline-symbolic'
        : (st.kind === 'wifi' ? 'network-wireless-signal-excellent-symbolic' : 'network-wired-symbolic');
    openWin32PopupMenu(engine, dialog, 'network', anchor, m, {
        titleText: engine._t('networkTitle'),
        alignRight: true,
        items: [
            {
                label: st.summary,
                iconName,
                disabled: true,
            },
        ],
    });
}

// === INPUT SOURCE MANAGER (TOP-LEFT LANGUAGE BAR) ===

export function connectInputSourceManager(engine) {
    if (engine._ism)
        return;
    try {
        engine._ism = InputSourceManager.getInputSourceManager();
    } catch (err) {
        _logOnce('ism-get', err, 'InputSourceManager unavailable');
        engine._ism = null;
    }
    if (!engine._ism)
        return;

    const onChanged = () => {
        updateImeIndicator(engine);
        if (engine._activePopupKind === 'ime')
            closeActivePopup(engine);
    };
    engine._sub(engine._ismSignals, engine._ism, 'current-source-changed', onChanged);
    engine._sub(engine._ismSignals, engine._ism, 'sources-changed', onChanged);
}

export function disconnectInputSourceManager(engine) {
    engine._disconnectList(engine._ismSignals);
    engine._ism = null;
}

export function getOrderedInputSources(engine) {
    if (!engine._ism || !engine._ism.inputSources)
        return [];
    try {
        return Object.values(engine._ism.inputSources)
            .filter(Boolean)
            .sort((a, b) => (a.index ?? 0) - (b.index ?? 0));
    } catch (err) {
        _logOnce('ism-list', err, 'Failed to enumerate input sources');
        return [];
    }
}

export function getCurrentInputShortCode(engine) {
    const sources = getOrderedInputSources(engine);
    const cur = engine._ism?.currentSource || sources[0] || null;
    return _resolveInputShortCode(cur);
}

export function updateImeIndicator(engine) {
    const sources = getOrderedInputSources(engine);
    if (engine._imeBtn && !engine._imeBtn.is_finalized?.())
        engine._imeBtn.visible = sources.length >= 2;
    if (engine._imeLabel && !engine._imeLabel.is_finalized?.()) {
        try {
            engine._imeLabel.set_text(getCurrentInputShortCode(engine));
        } catch (err) {
            _logOnce('ime-label', err, 'Failed to update IME short code label');
        }
    }
}

export function onImeButtonClicked(engine, dialog, anchor, m) {
    const sources = getOrderedInputSources(engine);
    if (sources.length <= 1)
        return;
    if (sources.length === 2) {
        const cur = engine._ism?.currentSource;
        const next = sources.find((s) => s !== cur) || sources[0];
        try {
            next?.activate?.(true);
        } catch (err) {
            _logOnce('ime-toggle', err, 'Failed to switch keyboard layout');
        }
        updateImeIndicator(engine);
        return;
    }
    toggleImeMenu(engine, dialog, anchor, m, sources);
}

// === CLASSIC WIN32 #F0F0F0 POPUP MENUS (A11Y / POWER / IME / SESSION) ===

export function syncCornerMenuButtonStates(engine) {
    const updateBtn = (btn, open) => {
        if (!btn || btn.is_finalized?.() || !btn._aeroState)
            return;
        btn._aeroState.menuOpen = open;
        btn._aeroSync?.();
    };
    updateBtn(engine._a11yBtn, engine._activePopupKind === 'a11y');
    updateBtn(engine._imeBtn, engine._activePopupKind === 'ime');
    updateBtn(engine._sessionBtn, engine._activePopupKind === 'session');
    updateBtn(engine._netBtn, engine._activePopupKind === 'network');
    updateBtn(engine._powerMainBtn, false);
    updateBtn(engine._powerArrowBtn, engine._activePopupKind === 'power');
}

export function closeActivePopup(engine, { restoreFocus = false } = {}) {
    const returnFocus = restoreFocus ? engine._popupReturnFocus : null;
    engine._popupReturnFocus = null;
    engine._activePopupKind = null;
    if (engine._popupStageKeyId) {
        try {
            global.stage?.disconnect?.(engine._popupStageKeyId);
        } catch (err) {
            _logOnce('popup-esc-disc', err, 'Failed to disconnect popup Escape handler');
        }
        engine._popupStageKeyId = 0;
    }
    for (const actor of [engine._popupMenu, engine._popupBackdrop]) {
        if (!actor)
            continue;
        engine._injectedActors.delete(actor);
        try {
            if (!actor.is_finalized?.())
                actor.destroy();
        } catch (err) {
            _logOnce('popup-destroy', err, 'Failed to destroy popup actor');
        }
    }
    engine._popupMenu = null;
    engine._popupBackdrop = null;
    syncCornerMenuButtonStates(engine);
    if (returnFocus && !returnFocus.is_finalized?.() && returnFocus.mapped && returnFocus.reactive && returnFocus.can_focus) {
        try {
            returnFocus.grab_key_focus?.();
        } catch (err) {
            _logOnce('popup-restore-focus', err, 'Failed to restore focus after closing popup menu');
        }
    }
    if (engine._styledAuthPrompt && !engine._styledAuthPrompt.is_finalized?.())
        engine._syncCapsLockBalloon?.(engine._styledAuthPrompt);
}

/**
 * Render authentic Windows 7 Win32 light silver-gray (`#F0F0F0`) popup menu with
 * `#979797` outer border, inner `#FFFFFF` bevel, classic left icon gutter +
 * vertical double-etched divider (`#E2E3E3` / `#FFFFFF`), compact Win32 row metrics,
 * full keyboard navigation (Up/Down/Home/End/Enter/Space/Escape), and parent-relative positioning.
 */
export function openWin32PopupMenu(engine, dialog, kind, anchor, m, { titleText = null, items = [], alignRight = false, openDownward = false } = {}) {
    if (engine._activePopupKind === kind) {
        closeActivePopup(engine, { restoreFocus: true });
        return;
    }
    const existingFocus = global.stage?.get_key_focus?.() || null;
    const prevFocus = (existingFocus && !engine._popupMenu?.contains?.(existingFocus))
        ? existingFocus
        : (anchor || null);
    closeActivePopup(engine);

    const parent = engine._resolveOverlayParent(dialog);
    if (!parent || parent.is_finalized?.())
        return;

    // Compute parent stage origin so coordinates never double-offset on multi-monitor layouts
    let parentX = 0;
    let parentY = 0;
    if (typeof parent.get_transformed_position === 'function') {
        try {
            const [ox, oy] = parent.get_transformed_position();
            if (Number.isFinite(ox))
                parentX = ox;
            if (Number.isFinite(oy))
                parentY = oy;
        } catch (err) {
            _logOnce('popup-parent-pos', err, 'Failed to read popup overlay parent position');
        }
    }

    const backdrop = new St.Widget({
        style_class: 'aero7-lock-popup-backdrop',
        reactive: true,
        x: -parentX,
        y: -parentY,
        width: Math.max(1, global.stage?.width ?? m.monitor.width),
        height: Math.max(1, global.stage?.height ?? m.monitor.height),
    });
    backdrop.connect('button-press-event', () => {
        closeActivePopup(engine);
        return Clutter.EVENT_STOP;
    });
    parent.add_child(backdrop);
    engine._popupBackdrop = engine._trackInjected(backdrop);

    const gutterW = Math.round(28 * (m.density / 1.25));
    const menuMinW = Math.round((kind === 'power' ? 148 : 176) * (m.density / 1.25));
    const rowFont = Math.max(11, Math.round(13 * (m.density / 1.25)));

    const menu = new St.Widget({
        style_class: 'aero7-lock-popup-menu aero7-win32-logon-menu',
        layout_manager: new Clutter.BinLayout(),
        reactive: true,
        can_focus: true,
        style: [
            'background-color: #F0F0F0;',
            'background-gradient-direction: none;',
            'border: 1px solid #979797;',
            'border-radius: 0px;',
            'padding: 2px;',
            `min-width: ${menuMinW}px;`,
            'box-shadow: 2px 2px 5px rgba(0, 0, 0, 0.36);',
        ].join(' '),
    });

    const chromeCanvas = new St.DrawingArea({
        x_expand: true,
        y_expand: true,
        reactive: false,
    });
    chromeCanvas.connect('repaint', (area) => {
        const [w, h] = area.get_surface_size();
        if (w < 10 || h < 10)
            return;
        const cr = area.get_context();
        cr.setSourceRGB(0.941, 0.941, 0.941); // #F0F0F0
        cr.rectangle(0, 0, w, h);
        cr.fill();

        cr.setSourceRGB(0.98, 0.98, 0.98);
        cr.setLineWidth(1.0);
        cr.rectangle(0.5, 0.5, w - 1, h - 1);
        cr.stroke();

        const gx = gutterW + 0.5;
        cr.setSourceRGB(0.886, 0.890, 0.890); // #E2E3E3
        cr.moveTo(gx, 2);
        cr.lineTo(gx, h - 2);
        cr.stroke();

        cr.setSourceRGB(1.0, 1.0, 1.0); // #FFFFFF
        cr.moveTo(gx + 1.0, 2);
        cr.lineTo(gx + 1.0, h - 2);
        cr.stroke();

        cr.$dispose();
    });
    menu.add_child(chromeCanvas);

    const listBox = new St.BoxLayout({
        orientation: Clutter.Orientation.VERTICAL,
        x_expand: true,
        y_expand: true,
        style: 'spacing: 0px; padding: 1px;',
    });

    if (titleText) {
        listBox.add_child(new St.Label({
            style_class: 'aero7-lock-popup-header',
            text: titleText,
            style: [
                `font-size: ${Math.max(10, rowFont - 1)}px;`,
                'font-weight: 600;',
                'color: #003399;',
                `padding: 4px 12px 5px ${gutterW + 8}px;`,
                'border-bottom: 1px solid #E0E0E0;',
                'margin-bottom: 2px;',
            ].join(' '),
        }));
    }

    const itemNormalStyle = [
        'padding: 3px 22px 3px 0px;',
        'border-radius: 2px;',
        'border: 1px solid transparent;',
        'background-color: transparent;',
        'background-gradient-direction: none;',
        'box-shadow: none;',
    ].join(' ');

    const itemHoverStyle = [
        'padding: 3px 22px 3px 0px;',
        'border-radius: 2px;',
        'border: 1px solid #A8D2FD;',
        'background-gradient-direction: vertical;',
        'background-gradient-start: #F2F8FF;',
        'background-gradient-end: #D9ECFF;',
        'box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.85);',
    ].join(' ');

    const enabledItems = [];
    let activeIndex = -1;
    let menuClosed = false;

    const syncItemVisuals = () => {
        if (menuClosed)
            return;
        for (let i = 0; i < enabledItems.length; i++) {
            const entryBtn = enabledItems[i].btn;
            if (!entryBtn || entryBtn.is_finalized?.())
                continue;
            entryBtn.set_style(i === activeIndex ? itemHoverStyle : itemNormalStyle);
        }
    };

    const focusItemAt = (index) => {
        if (menuClosed || enabledItems.length === 0)
            return;
        const len = enabledItems.length;
        activeIndex = ((index % len) + len) % len;
        const targetBtn = enabledItems[activeIndex].btn;
        if (targetBtn && !targetBtn.is_finalized?.())
            targetBtn.grab_key_focus?.();
        syncItemVisuals();
    };

    const activateMenuItem = (index) => {
        if (menuClosed || index < 0 || index >= enabledItems.length)
            return;
        const { item } = enabledItems[index];
        if (!item.keepOpen) {
            menuClosed = true;
            closeActivePopup(engine);
        }
        try {
            item.onClick?.();
        } catch (err) {
            _logOnce(`menu-item:${kind}`, err, `Menu action failed (${kind})`);
        }
    };

    for (const item of items) {
        if (item.sep) {
            const sepBox = new St.BoxLayout({
                orientation: Clutter.Orientation.VERTICAL,
                x_expand: true,
                style: `margin: 3px 2px 3px ${gutterW + 4}px;`,
            });
            sepBox.add_child(new St.Widget({ x_expand: true, style: 'height: 1px; background-color: #E0E0E0;' }));
            sepBox.add_child(new St.Widget({ x_expand: true, style: 'height: 1px; background-color: #FFFFFF;' }));
            listBox.add_child(sepBox);
            continue;
        }

        const isDisabled = Boolean(item.disabled);
        const row = new St.BoxLayout({
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
            style: 'spacing: 0px;',
        });

        const gutterCell = new St.Label({
            text: (item.checkable && item.checked) ? '✓' : ' ',
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
            style: `width: ${gutterW}px; font-size: ${rowFont}px; font-weight: 700; color: ${isDisabled ? '#808080' : '#0C3B75'};`,
        });
        row.add_child(gutterCell);

        const textLbl = new St.Label({
            text: item.label,
            x_expand: true,
            x_align: Clutter.ActorAlign.START,
            y_align: Clutter.ActorAlign.CENTER,
            style: [
                `font-size: ${rowFont}px;`,
                'font-weight: 400;',
                `color: ${isDisabled ? '#808080' : '#000000'};`,
                'padding-left: 8px;',
                'text-shadow: none;',
            ].join(' '),
        });
        textLbl.clutter_text?.set_ellipsize?.(Pango.EllipsizeMode.END);
        row.add_child(textLbl);

        const btn = new St.Button({
            style_class: isDisabled
                ? 'aero7-lock-popup-item aero7-lock-popup-item-disabled'
                : 'aero7-lock-popup-item',
            reactive: !isDisabled,
            can_focus: !isDisabled,
            track_hover: !isDisabled,
            x_expand: true,
            x_align: Clutter.ActorAlign.FILL,
            child: row,
            style: itemNormalStyle,
        });
        if (!isDisabled) {
            const itemIdx = enabledItems.length;
            enabledItems.push({ btn, item });
            btn.connect('notify::hover', () => {
                if (btn.is_finalized?.())
                    return;
                if (btn.hover) {
                    activeIndex = itemIdx;
                    btn.grab_key_focus?.();
                }
                syncItemVisuals();
            });
            btn.connect('key-focus-in', () => {
                if (btn.is_finalized?.())
                    return;
                activeIndex = itemIdx;
                syncItemVisuals();
            });
            btn.connect('key-focus-out', () => {
                if (btn.is_finalized?.())
                    return;
                syncItemVisuals();
            });
            btn.connect('clicked', () => {
                activateMenuItem(itemIdx);
            });
        }
        listBox.add_child(btn);
    }

    menu.add_child(listBox);
    parent.add_child(menu);
    engine._popupMenu = engine._trackInjected(menu);
    engine._popupReturnFocus = prevFocus;
    engine._activePopupKind = kind;
    syncCornerMenuButtonStates(engine);
    if (engine._styledAuthPrompt && !engine._styledAuthPrompt.is_finalized?.())
        engine._syncCapsLockBalloon?.(engine._styledAuthPrompt);

    const mon = m.monitor;
    const [anchorX, anchorY] = anchor.get_transformed_position();
    const [aw, ah] = anchor.get_transformed_size();
    const [, natW] = menu.get_preferred_width(-1);
    const [, natH] = menu.get_preferred_height(-1);
    const menuW = Math.max(menuMinW, Math.ceil(natW));
    const menuH = Math.ceil(natH);

    const relAnchorX = anchorX - parentX;
    const relAnchorY = anchorY - parentY;
    const relMonX = mon.x - parentX;
    const relMonY = mon.y - parentY;

    let px = alignRight ? Math.round(relAnchorX + aw - menuW) : Math.round(relAnchorX);
    let py = openDownward ? Math.round(relAnchorY + ah + 2) : Math.round(relAnchorY - menuH - 2);
    px = _clamp(px, relMonX + 8, Math.max(relMonX + 8, relMonX + mon.width - menuW - 8));
    py = _clamp(py, relMonY + 8, Math.max(relMonY + 8, relMonY + mon.height - menuH - 8));
    menu.set_position(px, py);

    // Move keyboard focus immediately into the popup so keys never leak to the hidden password entry
    if (enabledItems.length > 0)
        focusItemAt(0);
    else
        menu.grab_key_focus?.();

    const handlePopupKeyPress = (event) => {
        if (menuClosed || !engine._popupMenu || engine._popupMenu !== menu || menu.is_finalized?.())
            return Clutter.EVENT_PROPAGATE;
        const sym = event.get_key_symbol();
        if (sym === Clutter.KEY_Escape) {
            menuClosed = true;
            closeActivePopup(engine, { restoreFocus: true });
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_Down || sym === Clutter.KEY_KP_Down || sym === Clutter.KEY_Tab) {
            if (enabledItems.length > 0)
                focusItemAt(activeIndex < 0 ? 0 : activeIndex + 1);
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_Up || sym === Clutter.KEY_KP_Up || sym === Clutter.KEY_ISO_Left_Tab) {
            if (enabledItems.length > 0)
                focusItemAt(activeIndex < 0 ? enabledItems.length - 1 : activeIndex - 1);
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_Home || sym === Clutter.KEY_KP_Home) {
            if (enabledItems.length > 0)
                focusItemAt(0);
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_End || sym === Clutter.KEY_KP_End) {
            if (enabledItems.length > 0)
                focusItemAt(enabledItems.length - 1);
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_Return || sym === Clutter.KEY_KP_Enter || sym === Clutter.KEY_space) {
            if (activeIndex >= 0 && activeIndex < enabledItems.length)
                activateMenuItem(activeIndex);
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_Left || sym === Clutter.KEY_Right ||
            sym === Clutter.KEY_KP_Left || sym === Clutter.KEY_KP_Right) {
            return Clutter.EVENT_STOP;
        }
        return Clutter.EVENT_PROPAGATE;
    };

    menu.connect('destroy', () => {
        menuClosed = true;
    });
    menu.connect('key-press-event', (_actor, event) => handlePopupKeyPress(event));

    if (global.stage && typeof global.stage.connect === 'function') {
        engine._popupStageKeyId = global.stage.connect('captured-event', (_stage, event) => {
            if (event.type() === Clutter.EventType.KEY_PRESS)
                return handlePopupKeyPress(event);
            return Clutter.EVENT_PROPAGATE;
        });
    }
}

/**
 * Centered Win7-style Aero modal Ease of Access dialog (`Win+U` or bottom-left a11y button).
 * Binds 7 accessibility checkboxes to `org.gnome.desktop.a11y.applications`,
 * `org.gnome.desktop.a11y.interface` / `org.gnome.desktop.interface` (`high-contrast`), and
 * `org.gnome.desktop.a11y.keyboard`, with classic Win7 `OK` / `Cancel` / `Apply` semantics.
 */
export function openEaseOfAccessDialog(engine, dialog, anchor, m) {
    if (engine._activePopupKind === 'a11y') {
        closeActivePopup(engine, { restoreFocus: true });
        return;
    }

    const existingFocus = global.stage?.get_key_focus?.() || null;
    const prevFocus = (existingFocus && !engine._popupMenu?.contains?.(existingFocus))
        ? existingFocus
        : (anchor || null);
    closeActivePopup(engine);

    const parent = engine._resolveOverlayParent(dialog);
    if (!parent || parent.is_finalized?.())
        return;

    const a11yAppsGs = _safeNewExternalGSettings('org.gnome.desktop.a11y.applications');
    const a11yIfaceGs = _safeNewExternalGSettings('org.gnome.desktop.a11y.interface');
    const a11yKbdGs = _safeNewExternalGSettings('org.gnome.desktop.a11y.keyboard');
    const desktopIfaceGs = _safeNewExternalGSettings('org.gnome.desktop.interface');

    const readBool = (gs, key) => {
        try {
            return Boolean(gs?.get_boolean(key));
        } catch (err) {
            _logOnce(`a11y-get:${key}`, err, `Failed to read a11y key ${key}`);
            return false;
        }
    };
    const writeBool = (gs, key, val) => {
        try {
            if (gs)
                gs.set_boolean(key, Boolean(val));
        } catch (err) {
            _logOnce(`a11y-set:${key}`, err, `Failed to write a11y key ${key}`);
        }
    };
    const readHighContrast = () => {
        if (a11yIfaceGs) {
            try {
                return Boolean(a11yIfaceGs.get_boolean('high-contrast'));
            } catch (err) {
                _logOnce('a11y-get:high-contrast', err, 'Failed to read high-contrast key');
            }
        }
        try {
            const theme = String(desktopIfaceGs?.get_string('gtk-theme') || '');
            return theme.toLowerCase().includes('highcontrast');
        } catch (err) {
            _logOnce('a11y-get:gtk-theme', err, 'Failed to read interface gtk-theme');
            return false;
        }
    };
    const writeHighContrast = (enabled) => {
        const want = Boolean(enabled);
        if (a11yIfaceGs)
            writeBool(a11yIfaceGs, 'high-contrast', want);
        if (desktopIfaceGs) {
            try {
                const curTheme = String(desktopIfaceGs.get_string('gtk-theme') || '');
                if (want) {
                    if (curTheme && !curTheme.toLowerCase().includes('highcontrast'))
                        engine._savedPreHighContrastTheme = curTheme;
                    if (!curTheme.toLowerCase().includes('highcontrast'))
                        desktopIfaceGs.set_string('gtk-theme', 'HighContrast');
                } else if (curTheme.toLowerCase().includes('highcontrast')) {
                    desktopIfaceGs.set_string('gtk-theme', engine._savedPreHighContrastTheme || 'Aero7-Glass');
                }
            } catch (err) {
                _logOnce('a11y-set:gtk-theme', err, 'Failed to sync HighContrast interface theme');
            }
        }
    };

    const options = [
        {
            key: 'screen-reader-enabled',
            label: engine._t('a11yScreenReader'),
            read: () => readBool(a11yAppsGs, 'screen-reader-enabled'),
            apply: (v) => writeBool(a11yAppsGs, 'screen-reader-enabled', v),
        },
        {
            key: 'screen-keyboard-enabled',
            label: engine._t('a11yKeyboard'),
            read: () => readBool(a11yAppsGs, 'screen-keyboard-enabled'),
            apply: (v) => writeBool(a11yAppsGs, 'screen-keyboard-enabled', v),
        },
        {
            key: 'screen-magnifier-enabled',
            label: engine._t('a11yMagnifier'),
            read: () => readBool(a11yAppsGs, 'screen-magnifier-enabled'),
            apply: (v) => writeBool(a11yAppsGs, 'screen-magnifier-enabled', v),
        },
        {
            key: 'high-contrast',
            label: engine._t('a11yHighContrast'),
            read: () => readHighContrast(),
            apply: (v) => writeHighContrast(v),
        },
        {
            key: 'stickykeys-enable',
            label: engine._t('a11yStickyKeys'),
            read: () => readBool(a11yKbdGs, 'stickykeys-enable'),
            apply: (v) => writeBool(a11yKbdGs, 'stickykeys-enable', v),
        },
        {
            key: 'slowkeys-enable',
            label: engine._t('a11ySlowKeys'),
            read: () => readBool(a11yKbdGs, 'slowkeys-enable'),
            apply: (v) => writeBool(a11yKbdGs, 'slowkeys-enable', v),
        },
        {
            key: 'bouncekeys-enable',
            label: engine._t('a11yBounceKeys'),
            read: () => readBool(a11yKbdGs, 'bouncekeys-enable'),
            apply: (v) => writeBool(a11yKbdGs, 'bouncekeys-enable', v),
        },
    ].map((opt) => {
        const initial = opt.read();
        return { ...opt, initial, pending: initial };
    });

    let parentX = 0;
    let parentY = 0;
    if (typeof parent.get_transformed_position === 'function') {
        try {
            const [ox, oy] = parent.get_transformed_position();
            if (Number.isFinite(ox))
                parentX = ox;
            if (Number.isFinite(oy))
                parentY = oy;
        } catch (err) {
            _logOnce('a11y-parent-pos', err, 'Failed to read parent position for Ease of Access modal');
        }
    }

    const backdrop = new St.Widget({
        style_class: 'aero7-lock-popup-backdrop aero7-a11y-modal-backdrop',
        reactive: true,
        x: -parentX,
        y: -parentY,
        width: Math.max(1, global.stage?.width ?? m.monitor.width),
        height: Math.max(1, global.stage?.height ?? m.monitor.height),
        style: 'background-color: rgba(0, 12, 28, 0.28);',
    });
    backdrop.connect('button-press-event', () => Clutter.EVENT_STOP);
    parent.add_child(backdrop);
    engine._popupBackdrop = engine._trackInjected(backdrop);

    const scale = m.density / 1.25;
    const dlgW = Math.round(460 * scale);
    const bodyFont = Math.max(11, Math.round(13 * scale));
    const titleFont = Math.max(12, Math.round(13.5 * scale));
    const checkSz = Math.max(14, Math.round(16 * scale));

    const modal = new St.BoxLayout({
        style_class: 'aero7-a11y-modal-dialog',
        orientation: Clutter.Orientation.VERTICAL,
        reactive: true,
        can_focus: true,
        style: [
            `width: ${dlgW}px;`,
            'background-gradient-direction: vertical;',
            'background-gradient-start: rgba(214, 236, 255, 0.92);',
            'background-gradient-end: rgba(152, 200, 238, 0.90);',
            'border: 1px solid rgba(242, 250, 255, 0.88);',
            'border-radius: 7px;',
            'padding: 0px 7px 7px 7px;',
            'box-shadow: 0 12px 30px rgba(0, 10, 28, 0.54);',
        ].join(' '),
    });

    // 1. Win7 Aero Glass Titlebar + Ruby Close Button
    const titleBar = new St.BoxLayout({
        style_class: 'aero7-a11y-modal-titlebar',
        orientation: Clutter.Orientation.HORIZONTAL,
        x_expand: true,
        y_align: Clutter.ActorAlign.CENTER,
        style: `height: ${Math.round(32 * scale)}px; padding: 0px 2px 0px 6px; spacing: 8px;`,
    });
    const titleLabel = new St.Label({
        style_class: 'aero7-a11y-modal-title',
        text: engine._t('easeOfAccess'),
        x_expand: true,
        x_align: Clutter.ActorAlign.START,
        y_align: Clutter.ActorAlign.CENTER,
        style: `font-size: ${titleFont}px; font-weight: 400; color: #000000; text-shadow: 0 0 6px rgba(255, 255, 255, 0.92);`,
    });
    const closeNormalStyle = [
        `width: ${Math.round(42 * scale)}px;`,
        `height: ${Math.round(20 * scale)}px;`,
        'border-radius: 0px 0px 4px 4px;',
        'border: 1px solid rgba(90, 24, 24, 0.72);',
        'background-gradient-direction: vertical;',
        'background-gradient-start: #E8968C;',
        'background-gradient-end: #C24334;',
        'color: #FFFFFF;',
        `font-size: ${Math.round(13 * scale)}px;`,
        'font-weight: 700;',
        'padding: 0px;',
    ].join(' ');
    const closeHoverStyle = [
        `width: ${Math.round(42 * scale)}px;`,
        `height: ${Math.round(20 * scale)}px;`,
        'border-radius: 0px 0px 4px 4px;',
        'border: 1px solid rgba(112, 20, 16, 0.88);',
        'background-gradient-direction: vertical;',
        'background-gradient-start: #F8A494;',
        'background-gradient-end: #D83824;',
        'color: #FFFFFF;',
        `font-size: ${Math.round(13 * scale)}px;`,
        'font-weight: 700;',
        'padding: 0px;',
        'box-shadow: 0 0 8px rgba(255, 86, 68, 0.80);',
    ].join(' ');
    const closeBtn = new St.Button({
        style_class: 'aero7-a11y-modal-close',
        label: '×',
        accessible_name: engine._t('cancel'),
        reactive: true,
        can_focus: false,
        track_hover: true,
        y_align: Clutter.ActorAlign.START,
        style: closeNormalStyle,
    });
    closeBtn.connect('notify::hover', () => {
        if (!closeBtn.is_finalized?.())
            closeBtn.set_style(closeBtn.hover ? closeHoverStyle : closeNormalStyle);
    });
    titleBar.add_child(titleLabel);
    titleBar.add_child(closeBtn);
    modal.add_child(titleBar);

    // 2. Win7 Client Interior Container (white content + #F0F0F0 footer)
    const clientBox = new St.BoxLayout({
        style_class: 'aero7-a11y-modal-client',
        orientation: Clutter.Orientation.VERTICAL,
        x_expand: true,
        style: 'background-color: #FFFFFF; border: 1px solid #7E97B1; border-radius: 2px; padding: 0px;',
    });

    const contentBox = new St.BoxLayout({
        style_class: 'aero7-a11y-modal-content',
        orientation: Clutter.Orientation.VERTICAL,
        x_expand: true,
        style: `padding: ${Math.round(14 * scale)}px ${Math.round(16 * scale)}px ${Math.round(12 * scale)}px ${Math.round(16 * scale)}px; spacing: ${Math.round(8 * scale)}px;`,
    });

    const subtitleLbl = new St.Label({
        style_class: 'aero7-a11y-modal-subtitle',
        text: engine._t('a11yDialogSubtitle'),
        x_align: Clutter.ActorAlign.START,
        style: `font-size: ${bodyFont}px; font-weight: 400; color: #003399; margin-bottom: ${Math.round(4 * scale)}px; text-shadow: none;`,
    });
    subtitleLbl.clutter_text?.set_line_wrap?.(true);
    contentBox.add_child(subtitleLbl);

    let dialogClosed = false;
    const focusables = [];
    const checkButtons = [];
    let applyBtn = null;
    let okBtn = null;
    let cancelBtn = null;

    const isDirty = () => options.some((opt) => opt.pending !== opt.initial);

    const win7BtnNormal = (isDefault = false, disabled = false) => [
        `min-width: ${Math.round(78 * scale)}px;`,
        `height: ${Math.round(25 * scale)}px;`,
        'padding: 0px 12px;',
        'border-radius: 3px;',
        `border: 1px solid ${disabled ? '#ADB2B5' : (isDefault ? '#3C7FB1' : '#707070')};`,
        'background-gradient-direction: vertical;',
        `background-gradient-start: ${disabled ? '#F4F4F4' : '#F2F2F2'};`,
        `background-gradient-end: ${disabled ? '#EAEAEA' : '#CFCFCF'};`,
        `color: ${disabled ? '#838383' : '#000000'};`,
        `font-size: ${bodyFont}px;`,
        'text-shadow: none;',
        isDefault && !disabled ? 'box-shadow: inset 0 0 0 1px #42D1F5;' : 'box-shadow: none;',
    ].join(' ');

    const win7BtnHover = [
        `min-width: ${Math.round(78 * scale)}px;`,
        `height: ${Math.round(25 * scale)}px;`,
        'padding: 0px 12px;',
        'border-radius: 3px;',
        'border: 1px solid #3C7FB1;',
        'background-gradient-direction: vertical;',
        'background-gradient-start: #EAF6FD;',
        'background-gradient-end: #A7D9F5;',
        'color: #000000;',
        `font-size: ${bodyFont}px;`,
        'text-shadow: none;',
        'box-shadow: 0 0 5px rgba(60, 214, 250, 0.55);',
    ].join(' ');

    const syncApplyButton = () => {
        if (!applyBtn || applyBtn.is_finalized?.())
            return;
        const dirty = isDirty();
        applyBtn.reactive = dirty;
        applyBtn.can_focus = dirty;
        applyBtn.set_style(dirty && applyBtn.hover ? win7BtnHover : win7BtnNormal(false, !dirty));
    };

    const rowNormalStyle = 'padding: 4px 6px; border-radius: 2px; border: 1px solid transparent; background-color: transparent;';
    const rowFocusStyle = 'padding: 4px 6px; border-radius: 2px; border: 1px solid #A8D2FD; background-color: #EEF6FF;';

    for (const opt of options) {
        const rowInner = new St.BoxLayout({
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
            y_align: Clutter.ActorAlign.CENTER,
            style: `spacing: ${Math.round(9 * scale)}px;`,
        });

        const boxGlyph = new St.Label({
            style_class: 'aero7-a11y-checkbox-box',
            text: opt.pending ? '✓' : '',
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
        });

        const syncBoxStyle = (hovered) => {
            if (boxGlyph.is_finalized?.())
                return;
            boxGlyph.set_text(opt.pending ? '✓' : '');
            boxGlyph.set_style([
                `width: ${checkSz}px;`,
                `height: ${checkSz}px;`,
                'border-radius: 1px;',
                `border: 1px solid ${hovered ? '#3C7FB1' : '#707070'};`,
                `background-color: ${hovered ? '#F2FAFF' : '#FFFFFF'};`,
                `font-size: ${Math.max(10, Math.round(12 * scale))}px;`,
                'font-weight: 700;',
                'color: #164878;',
                'text-shadow: none;',
            ].join(' '));
        };
        syncBoxStyle(false);

        const lbl = new St.Label({
            style_class: 'aero7-a11y-checkbox-label',
            text: opt.label,
            x_expand: true,
            x_align: Clutter.ActorAlign.START,
            y_align: Clutter.ActorAlign.CENTER,
            style: `font-size: ${bodyFont}px; font-weight: 400; color: #000000; text-shadow: none;`,
        });
        lbl.clutter_text?.set_line_wrap?.(true);

        rowInner.add_child(boxGlyph);
        rowInner.add_child(lbl);

        const checkBtn = new St.Button({
            style_class: 'aero7-a11y-checkbox-row',
            accessible_name: opt.label,
            reactive: true,
            can_focus: true,
            track_hover: true,
            x_expand: true,
            x_align: Clutter.ActorAlign.FILL,
            child: rowInner,
            style: rowNormalStyle,
        });

        const toggleOpt = () => {
            opt.pending = !opt.pending;
            syncBoxStyle(Boolean(checkBtn.hover || checkBtn.has_key_focus?.()));
            syncApplyButton();
        };

        checkBtn._a11yToggle = toggleOpt;
        checkBtn._a11yKey = opt.key;
        checkBtn.connect('notify::hover', () => {
            if (checkBtn.is_finalized?.())
                return;
            const lit = Boolean(checkBtn.hover || checkBtn.has_key_focus?.());
            checkBtn.set_style(lit ? rowFocusStyle : rowNormalStyle);
            syncBoxStyle(lit);
        });
        checkBtn.connect('key-focus-in', () => {
            if (checkBtn.is_finalized?.())
                return;
            checkBtn.set_style(rowFocusStyle);
            syncBoxStyle(true);
        });
        checkBtn.connect('key-focus-out', () => {
            if (checkBtn.is_finalized?.())
                return;
            const lit = Boolean(checkBtn.hover);
            checkBtn.set_style(lit ? rowFocusStyle : rowNormalStyle);
            syncBoxStyle(lit);
        });
        checkBtn.connect('clicked', () => toggleOpt());

        contentBox.add_child(checkBtn);
        checkButtons.push(checkBtn);
        focusables.push(checkBtn);
    }

    clientBox.add_child(contentBox);

    // 3. Classic Win7 #F0F0F0 Action Footer (`OK` / `Cancel` / `Apply`)
    const footer = new St.BoxLayout({
        style_class: 'aero7-a11y-modal-footer',
        orientation: Clutter.Orientation.HORIZONTAL,
        x_expand: true,
        x_align: Clutter.ActorAlign.END,
        style: [
            'background-color: #F0F0F0;',
            'border-top: 1px solid #DFDFDF;',
            `padding: ${Math.round(10 * scale)}px ${Math.round(14 * scale)}px;`,
            `spacing: ${Math.round(8 * scale)}px;`,
        ].join(' '),
    });

    const applyChanges = () => {
        for (const opt of options) {
            if (opt.pending !== opt.initial) {
                opt.apply(opt.pending);
                opt.initial = opt.pending;
            }
        }
        syncApplyButton();
    };

    const cancelAndClose = () => {
        if (dialogClosed)
            return;
        dialogClosed = true;
        closeActivePopup(engine, { restoreFocus: true });
    };

    const okAndClose = () => {
        if (dialogClosed)
            return;
        applyChanges();
        dialogClosed = true;
        closeActivePopup(engine, { restoreFocus: true });
    };

    const makeFooterBtn = (text, styleClass, isDefault, onClick) => {
        const btn = new St.Button({
            style_class: styleClass,
            label: text,
            reactive: true,
            can_focus: true,
            track_hover: true,
            style: win7BtnNormal(isDefault, false),
        });
        btn.connect('notify::hover', () => {
            if (btn.is_finalized?.() || !btn.reactive)
                return;
            btn.set_style(btn.hover || btn.has_key_focus?.() ? win7BtnHover : win7BtnNormal(isDefault, false));
        });
        btn.connect('key-focus-in', () => {
            if (!btn.is_finalized?.() && btn.reactive)
                btn.set_style(win7BtnHover);
        });
        btn.connect('key-focus-out', () => {
            if (!btn.is_finalized?.() && btn.reactive)
                btn.set_style(btn.hover ? win7BtnHover : win7BtnNormal(isDefault, false));
        });
        btn.connect('clicked', () => onClick());
        return btn;
    };

    okBtn = makeFooterBtn(engine._t('ok'), 'aero7-a11y-btn-ok', true, okAndClose);
    cancelBtn = makeFooterBtn(engine._t('cancel'), 'aero7-a11y-btn-cancel', false, cancelAndClose);
    applyBtn = makeFooterBtn(engine._t('apply'), 'aero7-a11y-btn-apply', false, applyChanges);
    syncApplyButton();

    closeBtn.connect('clicked', () => cancelAndClose());

    footer.add_child(okBtn);
    footer.add_child(cancelBtn);
    footer.add_child(applyBtn);
    focusables.push(okBtn, cancelBtn, applyBtn);

    clientBox.add_child(footer);
    modal.add_child(clientBox);
    parent.add_child(modal);

    engine._popupMenu = engine._trackInjected(modal);
    engine._popupReturnFocus = prevFocus;
    engine._activePopupKind = 'a11y';
    syncCornerMenuButtonStates(engine);
    if (engine._styledAuthPrompt && !engine._styledAuthPrompt.is_finalized?.())
        engine._syncCapsLockBalloon?.(engine._styledAuthPrompt);

    // Center modal on primary monitor
    const mon = m.monitor;
    const [, natW] = modal.get_preferred_width(-1);
    const [, natH] = modal.get_preferred_height(-1);
    const modalW = Math.max(dlgW, Math.ceil(natW));
    const modalH = Math.ceil(natH);
    const relMonX = mon.x - parentX;
    const relMonY = mon.y - parentY;
    const px = _clamp(Math.round(relMonX + (mon.width - modalW) * 0.5), relMonX + 12, Math.max(relMonX + 12, relMonX + mon.width - modalW - 12));
    const py = _clamp(Math.round(relMonY + (mon.height - modalH) * 0.5), relMonY + 12, Math.max(relMonY + 12, relMonY + mon.height - modalH - 12));
    modal.set_position(px, py);

    if (checkButtons.length > 0)
        checkButtons[0].grab_key_focus?.();
    else
        okBtn.grab_key_focus?.();

    const stepFocus = (delta) => {
        const live = focusables.filter((w) => w && !w.is_finalized?.() && w.reactive && w.can_focus);
        if (live.length === 0)
            return;
        const cur = global.stage?.get_key_focus?.() || null;
        const idx = live.indexOf(cur);
        const nextIdx = idx < 0 ? 0 : ((idx + delta) % live.length + live.length) % live.length;
        live[nextIdx].grab_key_focus?.();
    };

    const handleModalKeyPress = (event) => {
        if (dialogClosed || !engine._popupMenu || engine._popupMenu !== modal || modal.is_finalized?.())
            return Clutter.EVENT_PROPAGATE;
        const sym = event.get_key_symbol();
        const mods = event.get_state?.() ?? 0;
        if ((mods & Clutter.ModifierType.MOD4_MASK) && (sym === Clutter.KEY_u || sym === Clutter.KEY_U)) {
            cancelAndClose();
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_Escape) {
            cancelAndClose();
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_Return || sym === Clutter.KEY_KP_Enter) {
            const focused = global.stage?.get_key_focus?.() || null;
            if (focused === cancelBtn)
                cancelAndClose();
            else if (focused === applyBtn && applyBtn.reactive)
                applyChanges();
            else
                okAndClose();
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_space) {
            const focused = global.stage?.get_key_focus?.() || null;
            if (focused && typeof focused._a11yToggle === 'function') {
                focused._a11yToggle();
                return Clutter.EVENT_STOP;
            }
            if (focused === okBtn) {
                okAndClose();
                return Clutter.EVENT_STOP;
            }
            if (focused === cancelBtn) {
                cancelAndClose();
                return Clutter.EVENT_STOP;
            }
            if (focused === applyBtn && applyBtn.reactive) {
                applyChanges();
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_Down || sym === Clutter.KEY_KP_Down || sym === Clutter.KEY_Tab) {
            stepFocus(1);
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_Up || sym === Clutter.KEY_KP_Up || sym === Clutter.KEY_ISO_Left_Tab) {
            stepFocus(-1);
            return Clutter.EVENT_STOP;
        }
        return Clutter.EVENT_STOP;
    };

    modal.connect('destroy', () => {
        dialogClosed = true;
    });
    modal.connect('key-press-event', (_actor, event) => handleModalKeyPress(event));

    if (global.stage && typeof global.stage.connect === 'function') {
        engine._popupStageKeyId = global.stage.connect('captured-event', (_stage, event) => {
            if (event.type() === Clutter.EventType.KEY_PRESS)
                return handleModalKeyPress(event);
            return Clutter.EVENT_PROPAGATE;
        });
    }
}

export function toggleA11yMenu(engine, dialog, anchor, m) {
    openEaseOfAccessDialog(engine, dialog, anchor, m);
}

export function probeCanHibernate(engine, onReady = null) {
    if (engine._canHibernateCache !== null && engine._canHibernateCache !== undefined) {
        if (typeof onReady === 'function')
            onReady(Boolean(engine._canHibernateCache));
        return;
    }
    if (engine._canHibernateProbing)
        return;
    engine._canHibernateProbing = true;
    try {
        Gio.DBus.system.call(
            'org.freedesktop.login1',
            '/org/freedesktop/login1',
            'org.freedesktop.login1.Manager',
            'CanHibernate',
            null,
            new GLib.VariantType('(s)'),
            Gio.DBusCallFlags.NONE,
            2500,
            null,
            (conn, res) => {
                engine._canHibernateProbing = false;
                if (engine._destroyed)
                    return;
                let verdict = 'no';
                try {
                    const reply = conn.call_finish(res);
                    const unpacked = reply?.deepUnpack?.() ?? reply?.deep_unpack?.() ?? null;
                    if (Array.isArray(unpacked) && unpacked.length > 0)
                        verdict = String(unpacked[0] || 'no').trim().toLowerCase();
                } catch (err) {
                    _logOnce('logind-can-hibernate', err, 'Failed to query org.freedesktop.login1.Manager.CanHibernate');
                }
                const supported = verdict === 'yes' || verdict === 'challenge';
                engine._canHibernateCache = supported;
                if (typeof onReady === 'function')
                    onReady(supported);
            }
        );
    } catch (err) {
        engine._canHibernateProbing = false;
        engine._canHibernateCache = false;
        _logOnce('logind-can-hibernate-call', err, 'Failed to invoke org.freedesktop.login1.Manager.CanHibernate');
        if (typeof onReady === 'function')
            onReady(false);
    }
}

export function callLogindPower(methodName) {
    try {
        Gio.DBus.system.call(
            'org.freedesktop.login1',
            '/org/freedesktop/login1',
            'org.freedesktop.login1.Manager',
            methodName,
            new GLib.Variant('(b)', [true]),
            null,
            Gio.DBusCallFlags.NONE,
            3000,
            null,
            null
        );
    } catch (err) {
        _logOnce(`logind:${methodName}`, err, `logind ${methodName} DBus call failed`);
    }
}

export function getSystemActions() {
    let sysActions = null;
    try {
        sysActions = SystemActions.getDefault();
        sysActions?.forceUpdate?.();
    } catch (err) {
        _logOnce('sysactions-update', err, 'SystemActions.getDefault/forceUpdate failed');
    }
    return sysActions;
}

export function isPowerActionExplicitlyDenied(sysActions, action) {
    if (!sysActions)
        return false;
    if (action === 'logout')
        return sysActions.can_logout === false;
    if (action === 'restart')
        return sysActions.can_restart === false;
    if (action === 'sleep')
        return sysActions.can_suspend === false;
    if (action === 'hibernate')
        return sysActions.can_hibernate === false;
    if (action === 'shutdown')
        return sysActions.can_power_off === false;
    return false;
}

export function invokePowerAction(engine, action) {
    const sysActions = getSystemActions();
    const explicitDeny = isPowerActionExplicitlyDenied(sysActions, action);
    if (explicitDeny) {
        _logOnce(
            `power-denied:${action}`,
            'policy-disallowed',
            `Power action '${action}' disallowed by SystemActions policy`
        );
        return;
    }

    try {
        if (action === 'logout') {
            if (sysActions && typeof sysActions.activateLogout === 'function') {
                sysActions.activateLogout();
                return;
            }
            Gio.DBus.session.call(
                'org.gnome.SessionManager',
                '/org/gnome/SessionManager',
                'org.gnome.SessionManager',
                'Logout',
                new GLib.Variant('(u)', [1]),
                null,
                Gio.DBusCallFlags.NONE,
                3000,
                null,
                null
            );
            return;
        }
        if (action === 'restart') {
            if (sysActions && typeof sysActions.activateRestart === 'function') {
                sysActions.activateRestart();
                return;
            }
            callLogindPower('Reboot');
            return;
        }
        if (action === 'sleep') {
            if (sysActions && typeof sysActions.activateSuspend === 'function') {
                sysActions.activateSuspend();
                return;
            }
            callLogindPower('Suspend');
            return;
        }
        if (action === 'hibernate') {
            if (engine?._canHibernateCache === false)
                return;
            callLogindPower('Hibernate');
            return;
        }
        if (action === 'shutdown') {
            if (sysActions && typeof sysActions.activatePowerOff === 'function') {
                sysActions.activatePowerOff();
                return;
            }
            callLogindPower('PowerOff');
        }
    } catch (err) {
        if (explicitDeny)
            return;
        _logOnce(`power:${action}`, err, `Power action ${action} via SystemActions failed, trying logind`);
        if (action === 'restart')
            callLogindPower('Reboot');
        else if (action === 'sleep')
            callLogindPower('Suspend');
        else if (action === 'hibernate')
            callLogindPower('Hibernate');
        else if (action === 'shutdown')
            callLogindPower('PowerOff');
    }
}

export function togglePowerMenu(engine, dialog, anchor, m) {
    const wasOpen = engine._activePopupKind === 'power';
    const sysActions = getSystemActions();
    const canRestart = !isPowerActionExplicitlyDenied(sysActions, 'restart');
    const canSleep = !isPowerActionExplicitlyDenied(sysActions, 'sleep');
    const canShutdown = !isPowerActionExplicitlyDenied(sysActions, 'shutdown');
    const canHibernate = Boolean(engine._canHibernateCache === true && !isPowerActionExplicitlyDenied(sysActions, 'hibernate'));

    const buildPowerItems = (includeHibernate) => {
        const list = [
            {
                label: engine._t('restart'),
                disabled: !canRestart,
                onClick: () => invokePowerAction(engine, 'restart'),
            },
            {
                label: engine._t('sleep'),
                disabled: !canSleep,
                onClick: () => invokePowerAction(engine, 'sleep'),
            },
        ];
        if (includeHibernate) {
            list.push({
                label: engine._t('hibernate'),
                disabled: false,
                onClick: () => invokePowerAction(engine, 'hibernate'),
            });
        }
        list.push({
            label: engine._t('shutdown'),
            disabled: !canShutdown,
            onClick: () => invokePowerAction(engine, 'shutdown'),
        });
        return list;
    };

    openWin32PopupMenu(engine, dialog, 'power', anchor, m, {
        titleText: null,
        items: buildPowerItems(canHibernate),
        alignRight: true,
        openDownward: false,
    });

    if (!wasOpen && engine._canHibernateCache === null) {
        probeCanHibernate(engine, (supported) => {
            if (!supported || engine._destroyed || engine._activePopupKind !== 'power')
                return;
            if (!dialog || dialog.is_finalized?.() || !anchor || anchor.is_finalized?.())
                return;
            closeActivePopup(engine);
            openWin32PopupMenu(engine, dialog, 'power', anchor, m, {
                titleText: null,
                items: buildPowerItems(true),
                alignRight: true,
                openDownward: false,
            });
        });
    }
}

export function toggleImeMenu(engine, dialog, anchor, m, sources) {
    const cur = engine._ism?.currentSource || null;
    const items = sources.map((src) => ({
        label: `${_resolveInputShortCode(src)}  -  ${src.displayName || src.id || ''}`,
        checkable: true,
        checked: src === cur,
        onClick: () => {
            try {
                src.activate?.(true);
            } catch (err) {
                _logOnce('ime-activate', err, 'Failed to activate selected input source');
            }
            updateImeIndicator(engine);
        },
    }));
    openWin32PopupMenu(engine, dialog, 'ime', anchor, m, {
        titleText: engine._t('inputLanguage'),
        items,
        alignRight: false,
        openDownward: true,
    });
}

export function watchGdmGreeterSession(engine, dialog) {
    if (engine._mode !== 'gdm' || !dialog || dialog.is_finalized?.())
        return;
    const greeter = dialog._greeter || null;
    if (!greeter || engine._watchedGreeter === greeter)
        return;
    engine._disconnectList(engine._greeterSignals);
    engine._watchedGreeter = greeter;
    engine._sub(engine._greeterSignals, greeter, 'default-session-name-changed', (_client, sessionId) => {
        if (engine._destroyed || !engine._enabled || engine._circuitTripped)
            return;
        if (engine._reapplyingGdmSession || !engine._userSelectedGdmSessionId)
            return;
        if (sessionId !== engine._userSelectedGdmSessionId)
            reapplySelectedGdmSession(engine, dialog);
    });
}

export function reapplySelectedGdmSession(engine, dialog) {
    if (engine._mode !== 'gdm' || engine._destroyed || !dialog || dialog.is_finalized?.())
        return false;
    const sessionId = engine._userSelectedGdmSessionId;
    if (!sessionId || engine._reapplyingGdmSession)
        return false;

    watchGdmGreeterSession(engine, dialog);
    const greeter = dialog._greeter || null;
    engine._reapplyingGdmSession = true;
    try {
        if (greeter && typeof greeter.call_select_session_sync === 'function') {
            greeter.call_select_session_sync(sessionId, null);
        } else if (greeter && typeof greeter.call_select_session === 'function') {
            greeter.call_select_session(sessionId, null, (sourceGreeter, res) => {
                try {
                    sourceGreeter.call_select_session_finish?.(res);
                } catch (err) {
                    _logOnce(`reapply-session:${sessionId}`, err, `Failed to select GDM session ${sessionId}`);
                }
            });
        }
        try {
            dialog._authMenuButton?.setActiveItem?.({ sectionName: 'Session Type', id: sessionId });
        } catch (err) {
            _logOnce(`reapply-session-ui:${sessionId}`, err, `Failed to update GDM session button (${sessionId})`);
        }
        return true;
    } catch (err) {
        _logOnce(`reapply-session:${sessionId}`, err, `Failed to re-apply GDM session ${sessionId}`);
        return false;
    } finally {
        engine._reapplyingGdmSession = false;
    }
}

export function toggleSessionMenu(engine, dialog, anchor, m) {
    const sessions = getAvailableGdmSessions(engine, dialog);
    if (sessions.length === 0)
        return;

    watchGdmGreeterSession(engine, dialog);

    let activeSessionId = engine._userSelectedGdmSessionId || null;
    if (!activeSessionId) {
        try {
            const activeItem = dialog?._authMenuButton?.getActiveItem?.({ sectionName: 'Session Type' });
            activeSessionId = activeItem?.id || null;
        } catch (err) {
            _logOnce('session-active', err, 'Failed to query active GDM session');
        }
    }

    const items = sessions.map((s) => ({
        label: s.name,
        checkable: true,
        checked: s.id === activeSessionId,
        onClick: () => {
            const sessionId = s.id;
            engine._userSelectedGdmSessionId = sessionId;
            reapplySelectedGdmSession(engine, dialog);
        },
    }));

    openWin32PopupMenu(engine, dialog, 'session', anchor, m, {
        titleText: engine._t('sessionTitle'),
        items,
        alignRight: true,
        openDownward: false,
    });
}

// Aero7 Glass - LogonUI AuthPrompt Widget, 9-Slice Entry, 1x21px 530ms Caret Overlay,
// Caps Lock Balloon, Circular Blue Submit Orb, Welcome/Unlocking Spinner & Error Views.

import Cairo from 'gi://cairo';
import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import St from 'gi://St';

import {
    AUTH_STATUS,
    FLOATING_PROMPT_CLASS,
    RESET_TYPE,
    _clamp,
    _logOnce,
} from './logonConstants.js';
import {
    buildGlassCapsuleButton,
    paintSubmitArrowButton,
    paintWarningGlyph,
    paintWin7EditBox,
    paintWin7SpinnerRing,
    safeQueueRepaint,
} from './logonSprites.js';

// === SPINNER & 1PX 530MS WIN7 CARET OVERLAY ===

export function stopSpinnerAnimation(engine) {
    if (engine._spinnerTimerId) {
        engine._timers.delete(engine._spinnerTimerId);
        try {
            GLib.Source.remove(engine._spinnerTimerId);
        } catch (err) {
            _logOnce('spinner-rm', err, 'Failed to remove spinner timer');
        }
        engine._spinnerTimerId = 0;
    }
}

export function startSpinnerAnimation(engine) {
    stopSpinnerAnimation(engine);
    if (!engine._enabled || engine._circuitTripped || engine._destroyed)
        return;
    const id = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 33, () => {
        if (!engine._enabled || engine._circuitTripped || engine._destroyed ||
            !engine._spinnerCanvas || engine._spinnerCanvas.is_finalized?.() ||
            !engine._spinnerRow?.visible) {
            engine._timers.delete(id);
            if (engine._spinnerTimerId === id)
                engine._spinnerTimerId = 0;
            return GLib.SOURCE_REMOVE;
        }
        engine._spinnerPhase = (engine._spinnerPhase + 0.16) % (Math.PI * 2);
        safeQueueRepaint(engine._spinnerCanvas, engine);
        return GLib.SOURCE_CONTINUE;
    });
    engine._spinnerTimerId = id;
    engine._timers.add(id);
}

export function applyEntryCaretStyle(entry) {
    try {
        const ct = entry?.clutter_text;
        if (!ct || entry.is_finalized?.())
            return;
        if (typeof ct.set_cursor_size === 'function')
            ct.set_cursor_size(1);
        else if ('cursor_size' in ct)
            ct.cursor_size = 1;
        // Keep Clutter.Text cursor tracking active (with transparent native caret) so
        // get_cursor_rect() & horizontal scrolling stay live for our 1px x 21px Win7 caret overlay.
        ct.set_cursor_visible?.(true);
    } catch (err) {
        _logOnce('caret-size', err, 'Unable to configure Win7 caret tracking');
    }
}

function _measureCaretGeometry(engine, entry, rec) {
    if (!rec)
        return;
    const state = { show: false, originX: 5, relX: 0 };
    if (!entry || entry.is_finalized?.() || !entry.clutter_text ||
        !entry.visible || !entry.mapped ||
        engine._authUiState !== 'input' ||
        engine._caretBlinkEntry !== entry ||
        !engine._caretBlinkVisible) {
        rec.cachedCaret = state;
        return;
    }

    const ct = entry.clutter_text;
    const focused = Boolean(entry.has_key_focus?.() || ct.has_key_focus?.());
    if (!focused) {
        rec.cachedCaret = state;
        return;
    }

    // Hide caret while a non-empty text selection is highlighted (matches Win32 Edit control)
    try {
        const pos = ct.get_cursor_position?.();
        const bound = ct.get_selection_bound?.();
        if (Number.isInteger(pos) && Number.isInteger(bound) && pos !== bound) {
            rec.cachedCaret = state;
            return;
        }
    } catch {
        // ignore
    }

    let relX = 0;
    try {
        const rect = typeof ct.get_cursor_rect === 'function' ? ct.get_cursor_rect() : null;
        if (rect && rect.origin && Number.isFinite(rect.origin.x)) {
            relX = rect.origin.x;
        } else if (typeof ct.position_to_coords === 'function') {
            const res = ct.position_to_coords(ct.get_cursor_position?.() ?? -1);
            if (Array.isArray(res) && res[0] && Number.isFinite(res[1]))
                relX = res[1];
        }
    } catch (err) {
        _logOnce('caret-rect', err, 'Failed to query Clutter.Text cursor rect');
    }

    let originX = 5;
    try {
        const eBox = entry.get_allocation_box?.();
        const cBox = ct.get_allocation_box?.();
        if (eBox && cBox && Number.isFinite(eBox.x1) && Number.isFinite(cBox.x1))
            originX = eBox.x1 + cBox.x1;
    } catch {
        // fallback
    }

    state.show = true;
    state.originX = originX;
    state.relX = relX;
    rec.cachedCaret = state;
}

export function queueCaretRepaint(engine, entry) {
    const rec = entry ? engine._caretCanvasByEntry?.get(entry) : null;
    if (rec?.canvas && !rec.canvas.is_finalized?.()) {
        // Measure Clutter allocation & cursor rect strictly BEFORE st_drawing_area_queue_repaint()
        // inside a deferred idle pass so repaint NEVER triggers synchronous relayout or re-enters
        // queue_repaint() while a CoglPixelBuffer is mapped (GNOME 49 cogl_buffer_unmap crash).
        safeQueueRepaint(rec.canvas, engine, () => _measureCaretGeometry(engine, entry, rec));
    }
}

export function paintWin7CaretOverlay(engine, area, resolveEntry) {
    const [w, h] = area.get_surface_size();
    if (w < 12 || h < 12)
        return;
    const cr = area.get_context();
    cr.setOperator(Cairo.Operator.CLEAR);
    cr.paint();
    cr.setOperator(Cairo.Operator.OVER);

    const entry = typeof resolveEntry === 'function' ? resolveEntry() : null;
    const rec = entry ? engine._caretCanvasByEntry?.get(entry) : null;
    const cached = rec?.cachedCaret || null;
    if (!entry || entry.is_finalized?.() || !entry.clutter_text ||
        !entry.visible || !entry.mapped ||
        engine._authUiState !== 'input' ||
        engine._caretBlinkEntry !== entry ||
        !engine._caretBlinkVisible ||
        !cached?.show) {
        cr.$dispose();
        return;
    }

    const caretX = _clamp(Math.round(cached.originX + cached.relX), 5, Math.max(5, w - 5));
    const vRatio = h / 32.0;
    const padTop = Math.max(3, Math.round(5 * vRatio));
    const padBot = Math.max(4, Math.round(6 * vRatio));
    const caretH = Math.max(14, h - padTop - padBot);

    cr.setSourceRGBA(0.0, 0.0, 0.0, 1.0);
    cr.rectangle(caretX, padTop, 1, caretH);
    cr.fill();
    cr.$dispose();
}

export function stopCaretBlink(engine, restoreVisible = false) {
    if (engine._caretBlinkTimerId) {
        engine._timers.delete(engine._caretBlinkTimerId);
        try {
            GLib.Source.remove(engine._caretBlinkTimerId);
        } catch (err) {
            _logOnce('caret-blink-rm', err, 'Failed to remove caret blink timer');
        }
        engine._caretBlinkTimerId = 0;
    }
    const prevEntry = engine._caretBlinkEntry;
    engine._caretBlinkEntry = null;
    engine._caretBlinkVisible = false;
    queueCaretRepaint(engine, prevEntry);
    if (restoreVisible && prevEntry && !prevEntry.is_finalized?.()) {
        try {
            prevEntry.clutter_text?.set_cursor_visible?.(true);
        } catch {
            // ignore during teardown
        }
    }
}

export function startCaretBlink(engine, entry) {
    stopCaretBlink(engine, false);
    if (!entry || entry.is_finalized?.() || !entry.clutter_text ||
        !engine._enabled || engine._circuitTripped || engine._destroyed)
        return;
    if (!entry.visible)
        return;

    applyEntryCaretStyle(entry);
    engine._caretBlinkEntry = entry;
    engine._caretBlinkVisible = true;
    queueCaretRepaint(engine, entry);
    engine._scheduleIdle(() => {
        if (engine._enabled && !engine._circuitTripped && !engine._destroyed &&
            engine._caretBlinkEntry === entry)
            queueCaretRepaint(engine, entry);
    });

    // Authentic Windows 7 SPI_GETCARETBLINKTIME = 530ms half-period
    const id = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 530, () => {
        if (!engine._enabled || engine._circuitTripped || engine._destroyed ||
            engine._caretBlinkEntry !== entry ||
            !entry || entry.is_finalized?.() || !entry.clutter_text ||
            !entry.visible || !entry.mapped) {
            engine._timers.delete(id);
            if (engine._caretBlinkTimerId === id)
                engine._caretBlinkTimerId = 0;
            if (engine._caretBlinkEntry === entry)
                engine._caretBlinkEntry = null;
            engine._caretBlinkVisible = false;
            queueCaretRepaint(engine, entry);
            return GLib.SOURCE_REMOVE;
        }
        const focused = Boolean(entry.has_key_focus?.() || entry.clutter_text.has_key_focus?.());
        if (!focused) {
            engine._timers.delete(id);
            if (engine._caretBlinkTimerId === id)
                engine._caretBlinkTimerId = 0;
            if (engine._caretBlinkEntry === entry)
                engine._caretBlinkEntry = null;
            engine._caretBlinkVisible = false;
            queueCaretRepaint(engine, entry);
            return GLib.SOURCE_REMOVE;
        }
        engine._caretBlinkVisible = !engine._caretBlinkVisible;
        applyEntryCaretStyle(entry);
        queueCaretRepaint(engine, entry);
        return GLib.SOURCE_CONTINUE;
    });
    engine._caretBlinkTimerId = id;
    engine._timers.add(id);
}

export function attachCaretBlink(engine, entry) {
    if (!entry || entry.is_finalized?.() || !entry.clutter_text)
        return;
    applyEntryCaretStyle(entry);

    const isFocused = () => Boolean(
        !entry.is_finalized?.() &&
        (entry.has_key_focus?.() || entry.clutter_text?.has_key_focus?.())
    );

    if (!engine._caretWiredEntries.has(entry)) {
        engine._caretWiredEntries.add(entry);

        const resetSolidBlink = () => {
            if (isFocused())
                startCaretBlink(engine, entry);
        };

        engine._sub(engine._authPromptSignals, entry, 'style-changed', () => {
            applyEntryCaretStyle(entry);
            queueCaretRepaint(engine, entry);
        });
        engine._sub(engine._authPromptSignals, entry, 'notify::mapped', () => {
            if (entry.mapped && isFocused())
                startCaretBlink(engine, entry);
            else if (!entry.mapped && engine._caretBlinkEntry === entry)
                stopCaretBlink(engine, false);
        });
        engine._sub(engine._authPromptSignals, entry.clutter_text, 'key-focus-in', () => {
            startCaretBlink(engine, entry);
        });
        engine._sub(engine._authPromptSignals, entry.clutter_text, 'key-focus-out', () => {
            if (engine._caretBlinkEntry === entry)
                stopCaretBlink(engine, false);
            else
                queueCaretRepaint(engine, entry);
        });
        engine._sub(engine._authPromptSignals, entry.clutter_text, 'text-changed', resetSolidBlink);
        engine._sub(engine._authPromptSignals, entry.clutter_text, 'cursor-changed', resetSolidBlink);
        engine._sub(engine._authPromptSignals, entry.clutter_text, 'notify::selection-bound', () => {
            queueCaretRepaint(engine, entry);
        });
        engine._sub(engine._authPromptSignals, entry.clutter_text, 'notify::allocation', () => {
            if (engine._caretBlinkEntry === entry)
                queueCaretRepaint(engine, entry);
        });
    }

    if (isFocused()) {
        startCaretBlink(engine, entry);
    } else {
        engine._scheduleIdle(() => {
            if (engine._enabled && !engine._circuitTripped && !engine._destroyed &&
                !entry.is_finalized?.()) {
                applyEntryCaretStyle(entry);
                if (isFocused())
                    startCaretBlink(engine, entry);
            }
        });
    }
}

// === CENTER AUTHENTICATION UNIT (UNLOCK-DIALOG & GDM SINGLE-USER VIEW) ===

export function triggerAuthSubmit(authPrompt) {
    try {
        const entry = authPrompt?._entry || authPrompt?._passwordEntry || null;
        if (entry && !entry.is_finalized?.() && entry.reactive === false)
            return;
        if (entry?.clutter_text && typeof entry.clutter_text.emit === 'function') {
            entry.clutter_text.emit('activate');
            return;
        }
        if (authPrompt && typeof authPrompt.emit === 'function')
            authPrompt.emit('next');
    } catch (err) {
        _logOnce('auth-submit', err, 'Failed to submit authentication entry');
    }
}

export function buildSubmitButton(engine, authPrompt, m, onCustomClick = null) {
    const entry = onCustomClick ? null : (authPrompt?._entry || authPrompt?._passwordEntry || null);
    const state = {
        hover: false,
        active: false,
        disabled: Boolean(entry && entry.reactive === false),
    };

    const resolveSurface = () => {
        if (state.disabled)
            return engine._loadPngSurface('orb-arrow-disabled.png') || engine._loadPngSurface('orb-arrow-normal.png');
        if (state.active)
            return engine._loadPngSurface('orb-arrow-pressed.png') || engine._loadPngSurface('orb-arrow-normal.png');
        if (state.hover)
            return engine._loadPngSurface('orb-arrow-hover.png') || engine._loadPngSurface('orb-arrow-normal.png');
        return engine._loadPngSurface('orb-arrow-normal.png');
    };

    const canvas = new St.DrawingArea({
        width: m.submitW,
        height: m.submitH,
    });
    canvas.connect('repaint', (area) => {
        const surf = resolveSurface();
        if (surf) {
            const [w, h] = area.get_surface_size();
            if (w < 12 || h < 12)
                return;
            const cr = area.get_context();
            cr.setOperator(Cairo.Operator.CLEAR);
            cr.paint();
            cr.setOperator(Cairo.Operator.OVER);
            engine._drawCenteredSurface(cr, surf, w, h, w, h, 0, 0);
            cr.$dispose();
            return;
        }
        paintSubmitArrowButton(area, state, true);
    });

    const buildBtnStyle = () => [
        'padding: 0;',
        `margin-left: ${m.submitGap}px;`,
        'border: none;',
        'border-radius: 99px;',
        'background-color: transparent;',
        'background-gradient-direction: none;',
        'box-shadow: none;',
    ].join(' ');

    const btn = new St.Button({
        style_class: 'aero7-lock-submit-btn',
        accessible_name: engine._t('submit'),
        reactive: !state.disabled,
        can_focus: true,
        track_hover: true,
        width: m.submitW,
        height: m.submitH,
        y_align: Clutter.ActorAlign.CENTER,
        child: canvas,
        style: buildBtnStyle(),
    });

    const refreshVisual = () => {
        if (btn.is_finalized?.())
            return;
        safeQueueRepaint(canvas, engine);
    };

    btn.connect('notify::hover', () => {
        state.hover = Boolean(btn.hover);
        refreshVisual();
    });
    btn.connect('key-focus-in', () => {
        state.hover = true;
        refreshVisual();
    });
    btn.connect('key-focus-out', () => {
        state.hover = Boolean(btn.hover);
        refreshVisual();
    });
    btn.connect('button-press-event', () => {
        state.active = true;
        refreshVisual();
        return Clutter.EVENT_PROPAGATE;
    });
    btn.connect('button-release-event', () => {
        state.active = false;
        refreshVisual();
        return Clutter.EVENT_PROPAGATE;
    });
    btn.connect('leave-event', () => {
        state.active = false;
        state.hover = false;
        refreshVisual();
        return Clutter.EVENT_PROPAGATE;
    });
    btn.connect('notify::mapped', () => {
        if (!btn.mapped) {
            state.active = false;
            state.hover = false;
        }
    });
    btn.connect('clicked', () => {
        state.active = false;
        refreshVisual();
        if (typeof onCustomClick === 'function')
            onCustomClick();
        else
            triggerAuthSubmit(authPrompt);
    });

    if (!onCustomClick) {
        for (const e of [authPrompt?._passwordEntry, authPrompt?._textEntry]) {
            if (e && !e.is_finalized?.()) {
                engine._sub(engine._authPromptSignals, e, 'notify::reactive', () => {
                    const activeEntry = authPrompt?._entry || e;
                    state.disabled = activeEntry?.reactive === false;
                    if (!btn.is_finalized?.()) {
                        btn.reactive = !state.disabled;
                        refreshVisual();
                    }
                });
            }
        }
    }

    return engine._trackInjected(btn);
}

export function buildSpinnerRow(engine, m) {
    const row = new St.BoxLayout({
        style_class: 'aero7-logon-spinner-row',
        orientation: Clutter.Orientation.HORIZONTAL,
        x_align: Clutter.ActorAlign.CENTER,
        y_align: Clutter.ActorAlign.CENTER,
        visible: false,
        style: `margin-top: ${Math.round(14 * (m.density / 1.25))}px; spacing: ${Math.round(8 * (m.density / 1.25))}px;`,
    });

    const canvas = new St.DrawingArea({
        style_class: 'aero7-logon-spinner-ring',
        width: m.spinnerSize,
        height: m.spinnerSize,
        y_align: Clutter.ActorAlign.CENTER,
    });
    canvas.connect('repaint', (area) => paintWin7SpinnerRing(engine, area));

    const label = new St.Label({
        style_class: 'aero7-logon-spinner-label',
        text: engine._mode === 'gdm' ? engine._t('welcome') : engine._t('unlocking'),
        y_align: Clutter.ActorAlign.CENTER,
        style: [
            `font-size: ${m.spinnerFont}px;`,
            'font-weight: 400;',
            'color: #FFFFFF;',
            'text-shadow: 0 2px 6px rgba(0, 8, 22, 0.92);',
        ].join(' '),
    });

    row.add_child(canvas);
    row.add_child(label);
    engine._spinnerCanvas = canvas;
    engine._spinnerLabel = label;
    return engine._trackInjected(row);
}

export function buildErrorBox(engine, authPrompt, m, styles) {
    const box = new St.BoxLayout({
        style_class: 'aero7-logon-error-box',
        orientation: Clutter.Orientation.VERTICAL,
        x_align: Clutter.ActorAlign.CENTER,
        visible: false,
        style: `margin-top: ${Math.round(12 * (m.density / 1.25))}px; spacing: ${Math.round(18 * (m.density / 1.25))}px;`,
    });

    const msgRow = new St.BoxLayout({
        orientation: Clutter.Orientation.HORIZONTAL,
        x_align: Clutter.ActorAlign.CENTER,
        y_align: Clutter.ActorAlign.CENTER,
        style: `spacing: ${Math.round(10 * (m.density / 1.25))}px;`,
    });
    const warnSize = Math.round(24 * (m.density / 1.25));
    const warnIcon = new St.DrawingArea({
        width: warnSize,
        height: warnSize,
        y_align: Clutter.ActorAlign.CENTER,
    });
    warnIcon.connect('repaint', (area) => paintWarningGlyph(engine, area));

    const msgLabel = new St.Label({
        style_class: 'aero7-logon-error-message',
        text: engine._t('authFailed'),
        x_align: Clutter.ActorAlign.START,
        y_align: Clutter.ActorAlign.CENTER,
        style: [
            `font-size: ${m.fontBase + 1}px;`,
            `max-width: ${Math.round(420 * (m.density / 1.25))}px;`,
            'font-weight: 400;',
            'color: #FFFFFF;',
            'text-shadow: 0 1px 3px rgba(0, 0, 0, 0.88);',
        ].join(' '),
    });
    msgLabel.clutter_text?.set_line_wrap?.(true);
    msgLabel.clutter_text?.set_ellipsize?.(Pango.EllipsizeMode.NONE);
    msgRow.add_child(warnIcon);
    msgRow.add_child(msgLabel);

    const dismissError = () => {
        dismissErrorState(engine, authPrompt);
    };

    const okBtn = buildGlassCapsuleButton(engine, {
        text: engine._t('ok'),
        minW: m.switchMinW,
        height: m.switchHeight,
        fontSize: m.switchFont,
        styleClass: 'aero7-logon-error-ok-btn',
        styles,
        onClick: dismissError,
    });
    okBtn.x_align = Clutter.ActorAlign.CENTER;
    okBtn.connect('key-press-event', (_actor, event) => {
        const sym = event.get_key_symbol();
        if (sym === Clutter.KEY_Return || sym === Clutter.KEY_KP_Enter ||
            sym === Clutter.KEY_Escape || sym === Clutter.KEY_space) {
            dismissError();
            return Clutter.EVENT_STOP;
        }
        return Clutter.EVENT_PROPAGATE;
    });

    box.add_child(msgRow);
    box.add_child(okBtn);
    engine._errorLabel = msgLabel;
    engine._errorOkBtn = okBtn;
    return engine._trackInjected(box);
}

/**
 * Wraps a standalone St.Entry / St.PasswordEntry in a Clutter.BinLayout carrying
 * the authentic Win7 authui.dll UIFILE #12400 9-slice frame and 1x21px caret overlay.
 */
export function wrapWin7EditFrame(engine, entry, m) {
    const frame = new St.Widget({
        style_class: 'aero7-logon-edit-frame',
        layout_manager: new Clutter.BinLayout(),
        width: m.entryWidth,
        height: m.entryHeight,
        reactive: true,
        track_hover: true,
        x_align: Clutter.ActorAlign.CENTER,
        y_align: Clutter.ActorAlign.CENTER,
        style: `width: ${m.entryWidth}px; height: ${m.entryHeight}px; margin: 0px; padding: 0px; border: none; background-color: transparent;`,
    });

    const editState = {
        focus: Boolean(entry.has_key_focus?.() || entry.clutter_text?.has_key_focus?.()),
        hover: false,
        disabled: entry.reactive === false,
    };

    const bgCanvas = new St.DrawingArea({
        x_expand: true,
        y_expand: true,
        reactive: false,
    });
    bgCanvas.connect('repaint', (area) => paintWin7EditBox(engine, area, editState));

    const syncFrame = () => {
        if (frame.is_finalized?.() || bgCanvas.is_finalized?.() || entry.is_finalized?.())
            return;
        editState.focus = Boolean(entry.has_key_focus?.() || entry.clutter_text?.has_key_focus?.());
        editState.hover = Boolean(frame.hover || entry.hover);
        editState.disabled = entry.reactive === false;
        safeQueueRepaint(bgCanvas, engine);
        if (engine._styledAuthPrompt && !engine._styledAuthPrompt.is_finalized?.())
            syncCapsLockBalloon(engine, engine._styledAuthPrompt);
    };

    const caretCanvas = new St.DrawingArea({
        x_expand: true,
        y_expand: true,
        reactive: false,
    });
    caretCanvas.connect('repaint', (area) => paintWin7CaretOverlay(engine, area, () => entry));
    engine._caretCanvasByEntry.set(entry, { canvas: caretCanvas, frame });

    frame.connect('notify::hover', syncFrame);
    styleAuthEntry(engine, entry, m, syncFrame);

    frame.add_child(bgCanvas);
    frame.add_child(entry);
    frame.add_child(caretCanvas);
    return frame;
}

export function buildCapsLockBalloon(engine, m) {
    const scale = m.density / 1.25;
    const tailH = Math.round(9 * scale);
    const balloonW = Math.round(334 * scale);
    const padL = Math.round(12 * scale);
    const padR = Math.round(14 * scale);
    const padTop = tailH + Math.round(10 * scale);
    const padBot = Math.round(12 * scale);
    const gap = Math.round(9 * scale);
    const warnSz = Math.round(18 * scale);
    const textW = balloonW - padL - padR - warnSz - gap - 4;

    const wrap = new St.Widget({
        style_class: 'aero7-logon-capslock-balloon',
        layout_manager: new Clutter.BinLayout(),
        width: balloonW,
        x_align: Clutter.ActorAlign.START,
        y_align: Clutter.ActorAlign.START,
        visible: false,
        reactive: false,
        style: `width: ${balloonW}px;`,
    });

    const bgCanvas = new St.DrawingArea({
        x_expand: true,
        y_expand: true,
        reactive: false,
    });
    bgCanvas.connect('repaint', (area) => {
        const [w, h] = area.get_surface_size();
        if (w < 32 || h < tailH + 16)
            return;
        const cr = area.get_context();
        cr.setOperator(Cairo.Operator.CLEAR);
        cr.paint();
        cr.setOperator(Cairo.Operator.OVER);

        const r = 4.0;
        const x0 = 2.5;
        const y0 = tailH + 1.5;
        const x1 = w - 2.5;
        const y1 = h - 3.5;
        const tipX = Math.round(w * 0.5) + 0.5;
        const halfTail = Math.round(7 * scale);

        const traceBalloon = (ox, oy) => {
            cr.newSubPath();
            cr.moveTo(x0 + r + ox, y0 + oy);
            cr.lineTo(tipX - halfTail + ox, y0 + oy);
            cr.lineTo(tipX + ox, 1.5 + oy);
            cr.lineTo(tipX + halfTail + ox, y0 + oy);
            cr.lineTo(x1 - r + ox, y0 + oy);
            cr.arc(x1 - r + ox, y0 + r + oy, r, -Math.PI / 2, 0);
            cr.lineTo(x1 + ox, y1 - r + oy);
            cr.arc(x1 - r + ox, y1 - r + oy, r, 0, Math.PI / 2);
            cr.lineTo(x0 + r + ox, y1 + oy);
            cr.arc(x0 + r + ox, y1 - r + oy, r, Math.PI / 2, Math.PI);
            cr.lineTo(x0 + ox, y0 + r + oy);
            cr.arc(x0 + r + ox, y0 + r + oy, r, Math.PI, Math.PI * 1.5);
            cr.closePath();
        };

        traceBalloon(1.5, 2.0);
        cr.setSourceRGBA(0.0, 0.05, 0.14, 0.30);
        cr.fill();

        traceBalloon(0, 0);
        const grad = new Cairo.LinearGradient(0, y0, 0, y1);
        grad.addColorStopRGBA(0.0, 1.0, 1.0, 1.0, 0.99);
        grad.addColorStopRGBA(1.0, 0.894, 0.902, 0.941, 0.99);
        cr.setSource(grad);
        cr.fillPreserve();

        cr.setSourceRGBA(0.463, 0.463, 0.463, 1.0); // #767676
        cr.setLineWidth(1.0);
        cr.stroke();

        cr.$dispose();
    });
    wrap.add_child(bgCanvas);

    const body = new St.BoxLayout({
        orientation: Clutter.Orientation.HORIZONTAL,
        width: balloonW,
        y_align: Clutter.ActorAlign.START,
        style: `width: ${balloonW}px; padding: ${padTop}px ${padR}px ${padBot}px ${padL}px; spacing: ${gap}px;`,
    });

    const iconCanvas = new St.DrawingArea({
        width: warnSz,
        height: warnSz,
        y_align: Clutter.ActorAlign.START,
        style: 'margin-top: 1px;',
    });
    iconCanvas.connect('repaint', (area) => paintWarningGlyph(engine, area));
    body.add_child(iconCanvas);

    const textCol = new St.BoxLayout({
        orientation: Clutter.Orientation.VERTICAL,
        width: textW,
        style: `width: ${textW}px; spacing: 3px;`,
    });
    const titleLbl = new St.Label({
        style_class: 'aero7-logon-capslock-title',
        text: engine._t('capsLockTitle'),
        width: textW,
        x_align: Clutter.ActorAlign.START,
        style: `width: ${textW}px; font-size: ${Math.max(12, Math.round(13 * scale))}px; font-weight: 700; color: #003399; text-shadow: none;`,
    });
    const descLbl = new St.Label({
        style_class: 'aero7-logon-capslock-body',
        text: engine._t('capsLockBody'),
        width: textW,
        x_align: Clutter.ActorAlign.START,
        style: `width: ${textW}px; font-size: ${Math.max(11, Math.round(12 * scale))}px; font-weight: 400; color: #1E1E1E; text-shadow: none;`,
    });
    descLbl.clutter_text?.set_line_wrap?.(true);
    descLbl.clutter_text?.set_line_wrap_mode?.(Pango.WrapMode.WORD_CHAR);
    descLbl.clutter_text?.set_ellipsize?.(Pango.EllipsizeMode.NONE);

    textCol.add_child(titleLbl);
    textCol.add_child(descLbl);
    body.add_child(textCol);
    wrap.add_child(body);

    return engine._trackInjected(wrap);
}

export function isCapsLockActive(authPrompt) {
    try {
        const keymap = Clutter.get_default_backend?.()?.get_default_seat?.()?.get_keymap?.();
        if (keymap && typeof keymap.get_caps_lock_state === 'function')
            return Boolean(keymap.get_caps_lock_state());
    } catch (err) {
        _logOnce('capslock-keymap', err, 'Failed to query Clutter keymap Caps Lock state');
    }
    return Boolean(authPrompt?._capsLockWarningLabel && authPrompt._capsLockWarningLabel.opacity > 127);
}

function _entryHasKeyFocus(entry) {
    if (!entry || entry.is_finalized?.())
        return false;
    return Boolean(entry.has_key_focus?.() || entry.clutter_text?.has_key_focus?.());
}

export function isActivePasswordFieldFocused(engine, authPrompt) {
    if (!authPrompt || authPrompt.is_finalized?.() || authPrompt.visible === false)
        return false;
    if (engine._activePopupKind)
        return false;
    if (engine._gdmOtherUserMode) {
        const passEntry = engine._otherUserPassEntry;
        if (!passEntry || passEntry.is_finalized?.() || passEntry.visible === false)
            return false;
        if (!engine._otherUserFormBox || engine._otherUserFormBox.is_finalized?.() || !engine._otherUserFormBox.visible)
            return false;
        if (_entryHasKeyFocus(engine._otherUserNameEntry))
            return false;
        return _entryHasKeyFocus(passEntry);
    }
    if (authPrompt._mainBox && !authPrompt._mainBox.is_finalized?.() && !authPrompt._mainBox.visible)
        return false;
    if (authPrompt._entryArea && !authPrompt._entryArea.is_finalized?.() && !authPrompt._entryArea.visible)
        return false;
    const activeEntry = authPrompt._entry || authPrompt._passwordEntry;
    if (!activeEntry || activeEntry.is_finalized?.() || activeEntry.visible === false)
        return false;
    // Never display Caps Lock balloon while username or non-password entry has focus
    if (authPrompt._textEntry && activeEntry === authPrompt._textEntry)
        return false;
    const isPasswordField = Boolean(
        (authPrompt._passwordEntry && activeEntry === authPrompt._passwordEntry) ||
        activeEntry instanceof St.PasswordEntry ||
        'show_peek_icon' in activeEntry
    );
    if (!isPasswordField)
        return false;
    return _entryHasKeyFocus(activeEntry);
}

export function positionFloatingCapsLockBalloon(engine, authPrompt) {
    const balloon = engine._capsLockBalloon;
    if (!balloon || balloon.is_finalized?.())
        return;
    const anchor = engine._gdmOtherUserMode
        ? engine._otherUserPassEntry
        : authPrompt?._entryArea;
    if (!anchor || anchor.is_finalized?.() || anchor.visible === false)
        return;
    try {
        const [ax, ay] = anchor.get_transformed_position();
        const [aw, ah] = anchor.get_transformed_size();
        if (aw <= 0 || ah <= 0)
            return;
        const m = engine._getLayoutMetrics();
        const scale = m.density / 1.25;
        const overlayParent = balloon.get_parent?.();
        let ox = 0;
        let oy = 0;
        if (overlayParent && !overlayParent.is_finalized?.()) {
            const [px, py] = overlayParent.get_transformed_position();
            ox = px;
            oy = py;
        }
        const bw = balloon.width || Math.round(334 * scale);
        const x = Math.round(ax - ox + (aw - bw) * 0.5);
        const y = Math.round(ay - oy + ah + Math.round(4 * scale));
        balloon.set_position(x, y);
    } catch (err) {
        _logOnce('position-capslock-balloon', err, 'Failed to position floating Caps Lock balloon');
    }
}

export function syncCapsLockBalloon(engine, authPrompt) {
    if (!engine._capsLockBalloon || engine._capsLockBalloon.is_finalized?.())
        return;
    const show = Boolean(
        engine._authUiState === 'input' &&
        isCapsLockActive(authPrompt) &&
        isActivePasswordFieldFocused(engine, authPrompt)
    );
    engine._capsLockBalloon.visible = show;
    if (show) {
        positionFloatingCapsLockBalloon(engine, authPrompt);
        engine._scheduleIdle(() => {
            if (engine._capsLockBalloon && !engine._capsLockBalloon.is_finalized?.() && engine._capsLockBalloon.visible)
                positionFloatingCapsLockBalloon(engine, authPrompt);
        });
    }
    // Floating overlay balloon: never mutate Switch User row margin so toggling Caps Lock
    // causes zero vertical shift of the Switch User button.
}

const GENERIC_PAM_FAILURE_PATTERNS = [
    /^sorry,\s*password\s+authentication\s+didn['\u2019]t\s+work\.?(?:\s+please\s+try\s+again\.?)?$/i,
    /^sorry,\s*that\s+didn['\u2019]t\s+work\.?(?:\s+please\s+try\s+again\.?)?$/i,
    /^authentication\s+(?:failure|error|failed)\.?$/i,
    /^incorrect\s+password\.?$/i,
    /^password\s+authentication\s+(?:failed|error|didn['\u2019]t\s+work)\.?$/i,
];

const ACCOUNT_POLICY_PRESERVE_RE = /\b(lock(?:ed|out)?|expir(?:ed|es|ation)|disabled|revoked|change\s+your\s+password|must\s+change|too\s+many|account\s+(?:has|is))\b/i;

export function mapLogonAuthErrorMessage(engine, rawMsg) {
    const text = String(rawMsg ?? '').trim();
    if (!text)
        return engine._t('authFailed');
    if (ACCOUNT_POLICY_PRESERVE_RE.test(text))
        return text;
    if (GENERIC_PAM_FAILURE_PATTERNS.some(re => re.test(text)))
        return engine._t('authFailed');
    if (/password\s+authentication\s+didn['\u2019]t\s+work|authentication\s+failure|authentication\s+error/i.test(text))
        return engine._t('authFailed');
    return text;
}

function refocusPasswordEntry(engine, authPrompt) {
    if (!authPrompt || authPrompt.is_finalized?.() || engine._authUiState !== 'input')
        return;
    if (engine._mode === 'gdm' && engine._gdmOtherUserMode) {
        const target = engine._otherUserNameEntry?.text
            ? engine._otherUserPassEntry
            : engine._otherUserNameEntry;
        if (target && !target.is_finalized?.()) {
            target.reactive = true;
            target.grab_key_focus?.();
            startCaretBlink(engine, target);
            queueCaretRepaint(engine, target);
        }
        syncCapsLockBalloon(engine, authPrompt);
        return;
    }
    const entry = authPrompt._passwordEntry || authPrompt._entry;
    if (entry && !entry.is_finalized?.()) {
        entry.reactive = true;
        entry.grab_key_focus?.();
        startCaretBlink(engine, entry);
        queueCaretRepaint(engine, entry);
    }
    syncCapsLockBalloon(engine, authPrompt);
}

export function setAuthUiState(engine, authPrompt, nextState, errorText = null) {
    if (!authPrompt || authPrompt.is_finalized?.())
        return;
    engine._authUiState = nextState;

    const mainBox = authPrompt._mainBox || null;
    const switchRow = engine._switchUserRow;
    const showInput = nextState === 'input';
    const showOtherForm = Boolean(
        showInput &&
        engine._mode === 'gdm' &&
        engine._gdmOtherUserMode &&
        engine._otherUserFormBox &&
        !engine._otherUserFormBox.is_finalized?.()
    );
    const showSpin = nextState === 'loading' || nextState === 'welcome';
    const showError = nextState === 'error';

    if (showError || nextState === 'welcome')
        engine._pendingOtherUserPassword = null;

    if (!showInput)
        stopCaretBlink(engine, false);

    if (mainBox && !mainBox.is_finalized?.()) {
        mainBox.visible = showInput && !showOtherForm;
        if (mainBox.visible) {
            mainBox.opacity = 255;
            if (authPrompt._entryArea && !authPrompt._entryArea.is_finalized?.() &&
                !authPrompt._authList?.visible && !authPrompt._webLoginDialog?.visible) {
                authPrompt._entryArea.visible = true;
                authPrompt._entryArea.opacity = 255;
            }
        }
    }

    if (engine._otherUserFormBox && !engine._otherUserFormBox.is_finalized?.()) {
        engine._otherUserFormBox.visible = showOtherForm;
        if (showOtherForm) {
            engine._otherUserFormBox.opacity = 255;
            engine._scheduleIdle(() => {
                if (engine._authUiState === 'input' && engine._gdmOtherUserMode && engine._otherUserNameEntry && !engine._otherUserNameEntry.is_finalized?.()) {
                    const target = engine._otherUserNameEntry.text ? engine._otherUserPassEntry : engine._otherUserNameEntry;
                    if (target && !target.is_finalized?.())
                        target.grab_key_focus?.();
                }
            });
        }
    }

    if (switchRow && !switchRow.is_finalized?.()) {
        const allowSwitch = showInput && !(engine._mode === 'gdm' && engine._activeDialog?._disableUserList);
        switchRow.visible = allowSwitch;
    }

    if (authPrompt._message && !authPrompt._message.is_finalized?.()) {
        const hasMsg = Boolean(
            !showError && !showSpin && !showOtherForm &&
            authPrompt._message.opacity > 0 &&
            String(authPrompt._message.text || '').trim().length > 0
        );
        authPrompt._message.visible = hasMsg;
    }

    if (engine._spinnerRow && !engine._spinnerRow.is_finalized?.()) {
        engine._spinnerRow.visible = showSpin;
        if (showSpin) {
            if (engine._spinnerLabel && !engine._spinnerLabel.is_finalized?.()) {
                const txt = nextState === 'welcome' || engine._mode === 'gdm'
                    ? engine._t('welcome')
                    : engine._t('unlocking');
                engine._spinnerLabel.set_text(txt);
            }
            startSpinnerAnimation(engine);
        } else {
            stopSpinnerAnimation(engine);
        }
    }

    if (engine._errorBox && !engine._errorBox.is_finalized?.()) {
        engine._errorBox.visible = showError;
        if (showError) {
            if (engine._errorLabel && !engine._errorLabel.is_finalized?.())
                engine._errorLabel.set_text(mapLogonAuthErrorMessage(engine, errorText));
            engine._scheduleIdle(() => {
                if (engine._authUiState === 'error' && engine._errorOkBtn && !engine._errorOkBtn.is_finalized?.())
                    engine._errorOkBtn.grab_key_focus?.();
            });
        }
    }

    syncCapsLockBalloon(engine, authPrompt);
}

function cancelActivePamSession(authPrompt) {
    if (!authPrompt || authPrompt.is_finalized?.())
        return;
    const status = authPrompt.verificationStatus;
    const hasActiveVerifier = Boolean(
        status === AUTH_STATUS.VERIFYING ||
        status === AUTH_STATUS.VERIFICATION_IN_PROGRESS ||
        status === AUTH_STATUS.VERIFICATION_FAILED ||
        authPrompt._userVerifier?.hasPendingMessages ||
        authPrompt._userVerifier?._userVerifier ||
        authPrompt._userVerifier?.serviceIsForeground
    );
    if (!hasActiveVerifier)
        return;
    try {
        if (typeof authPrompt._userVerifier?.cancel === 'function')
            authPrompt._userVerifier.cancel();
        else if (typeof authPrompt.cancel === 'function' && status === AUTH_STATUS.VERIFICATION_IN_PROGRESS)
            authPrompt.cancel();
    } catch (err) {
        _logOnce('pam-cancel-retry', err, 'Failed to cancel stale PAM verification session before retry');
    }
}

export function handleAuthPromptKeyPress(engine, dialog, authPrompt, event) {
    if (!event || engine._activePopupKind)
        return Clutter.EVENT_PROPAGATE;
    const sym = event.get_key_symbol();

    const isErrorDismissKey =
        sym === Clutter.KEY_Return ||
        sym === Clutter.KEY_KP_Enter ||
        sym === Clutter.KEY_space ||
        sym === Clutter.KEY_Escape;
    if (engine._authUiState === 'error' && isErrorDismissKey && authPrompt && !authPrompt.is_finalized?.()) {
        dismissErrorState(engine, authPrompt);
        return Clutter.EVENT_STOP;
    }

    if (sym !== Clutter.KEY_Escape)
        return Clutter.EVENT_PROPAGATE;

    if (engine._mode === 'gdm' &&
        authPrompt && !authPrompt.is_finalized?.() &&
        authPrompt.visible !== false &&
        !dialog?._disableUserList) {
        engine._invokeSwitchUser(dialog);
        return Clutter.EVENT_STOP;
    }

    if (engine._mode === 'unlock-dialog' && engine._authUiState === 'input' && authPrompt && !authPrompt.is_finalized?.()) {
        const entry = authPrompt._entry || authPrompt._passwordEntry;
        if (entry && !entry.is_finalized?.() && entry.text)
            entry.text = '';
        return Clutter.EVENT_STOP;
    }

    return Clutter.EVENT_PROPAGATE;
}

export function dismissErrorState(engine, authPrompt) {
    if (!authPrompt || authPrompt.is_finalized?.())
        return;
    engine._pendingOtherUserPassword = null;
    engine._refocusEntryOnPrompt = true;
    try {
        if (authPrompt._message && !authPrompt._message.is_finalized?.()) {
            authPrompt._message.opacity = 0;
            authPrompt._message.text = '';
            authPrompt._message.remove_style_class_name?.('login-dialog-message-warning');
        }
    } catch (err) {
        _logOnce('clear-msg', err, 'Failed to clear AuthPrompt error message');
    }

    const wasOtherUser = Boolean(engine._mode === 'gdm' && engine._gdmOtherUserMode);
    const dialog = engine._activeDialog;
    const retryUser = wasOtherUser ? null : engine._resolveActiveUser?.(dialog, authPrompt);
    const retryUserName = retryUser?.get_user_name?.() || null;

    // Cleanly cancel any in-flight or stale PAM verification session before resetting/restarting
    cancelActivePamSession(authPrompt);
    // Clear stale GNOME 49 startPreemptiveInput() state left over by _onVerificationFailed()
    if ('_preemptiveInput' in authPrompt)
        authPrompt._preemptiveInput = false;
    if ('_preemptiveAnswer' in authPrompt)
        authPrompt._preemptiveAnswer = null;

    if (wasOtherUser) {
        engine._enteringOtherUserMode = true;
        try {
            if (authPrompt.verificationStatus !== AUTH_STATUS.NOT_VERIFYING)
                authPrompt.reset?.();
            engine._gdmOtherUserMode = true;
            setAuthUiState(engine, authPrompt, 'input');
            if (engine._otherUserPassEntry && !engine._otherUserPassEntry.is_finalized?.())
                engine._otherUserPassEntry.text = '';
            if (dialog && typeof dialog._hideUserListAskForUsernameAndBeginVerification === 'function')
                dialog._hideUserListAskForUsernameAndBeginVerification();
            else if (typeof authPrompt.begin === 'function' && authPrompt.verificationStatus === AUTH_STATUS.NOT_VERIFYING)
                authPrompt.begin();
            engine._scheduleIdle(() => {
                if (engine._gdmOtherUserMode && engine._otherUserPassEntry && !engine._otherUserPassEntry.is_finalized?.()) {
                    const target = engine._otherUserNameEntry?.text ? engine._otherUserPassEntry : engine._otherUserNameEntry;
                    target?.grab_key_focus?.();
                    syncCapsLockBalloon(engine, authPrompt);
                }
            });
        } catch (err) {
            _logOnce('other-user-retry', err, 'Failed to reset Other User form after error');
        } finally {
            engine._enteringOtherUserMode = false;
        }
        return;
    }

    setAuthUiState(engine, authPrompt, 'input');

    try {
        if (authPrompt.verificationStatus !== AUTH_STATUS.NOT_VERIFYING)
            authPrompt.reset?.();
        if (authPrompt.verificationStatus === AUTH_STATUS.NOT_VERIFYING &&
            typeof authPrompt.begin === 'function' &&
            authPrompt.visible !== false) {
            const targetUser = retryUserName || (engine._mode === 'unlock-dialog' ? GLib.get_user_name() : null);
            if (targetUser)
                authPrompt.begin({ userName: targetUser });
        }
        const entry = authPrompt._passwordEntry || authPrompt._entry;
        if (entry && !entry.is_finalized?.()) {
            entry.text = '';
            entry.reactive = true;
        }
        refocusPasswordEntry(engine, authPrompt);
        engine._scheduleIdle(() => {
            if (engine._authUiState === 'input')
                refocusPasswordEntry(engine, authPrompt);
        });
    } catch (err) {
        _logOnce('refocus-after-err', err, 'Failed to refocus entry after error OK');
    }
}

export function syncAuthPromptState(engine, authPrompt) {
    if (!authPrompt || authPrompt.is_finalized?.())
        return;
    const status = authPrompt.verificationStatus;
    if (status === AUTH_STATUS.VERIFICATION_SUCCEEDED) {
        setAuthUiState(engine, authPrompt, 'welcome');
        return;
    }
    if (status === AUTH_STATUS.VERIFICATION_IN_PROGRESS) {
        setAuthUiState(engine, authPrompt, 'loading');
        return;
    }

    // Preserve the Win7 Welcome spinner while GDM Other User is handing off the username
    // and awaiting GNOME Shell 49's mechanism auto-selection soft-reset + PAM password prompt.
    if (engine._mode === 'gdm' && engine._gdmOtherUserMode &&
        engine._pendingOtherUserPassword !== null &&
        (status === AUTH_STATUS.VERIFYING || status === AUTH_STATUS.NOT_VERIFYING)) {
        setAuthUiState(engine, authPrompt, 'loading');
        return;
    }

    const msg = authPrompt._message;
    const hasErrClass = Boolean(msg && !msg.is_finalized?.() && msg.has_style_class_name?.('login-dialog-message-warning'));
    const msgText = (msg && !msg.is_finalized?.() ? String(msg.text || '').trim() : '');
    const msgVisible = Boolean(msg && !msg.is_finalized?.() && msg.opacity > 0);
    if ((hasErrClass && msgText && msgVisible) || status === AUTH_STATUS.VERIFICATION_FAILED) {
        setAuthUiState(engine, authPrompt, 'error', mapLogonAuthErrorMessage(engine, msgText));
        return;
    }

    if (engine._authUiState !== 'error')
        setAuthUiState(engine, authPrompt, 'input');
}

export function styleAuthEntry(engine, entry, m, onStateChange = null) {
    if (!entry || entry.is_finalized?.())
        return;

    const entryInnerStyle = [
        `width: ${m.entryWidth}px;`,
        `min-width: ${m.entryWidth}px;`,
        `max-width: ${m.entryWidth}px;`,
        `height: ${m.entryHeight}px;`,
        `min-height: ${m.entryHeight}px;`,
        `max-height: ${m.entryHeight}px;`,
        'margin: 0px;',
        'padding: 0px 4px;',
        'border-radius: 2px;',
        'border: none;',
        'background-color: transparent;',
        'background-gradient-direction: none;',
        'box-shadow: none;',
        'color: #000000;',
        'text-shadow: none;',
        'caret-color: transparent;',
        'caret-size: 1px;',
        'font-family: Segoe UI, Selawik, Noto Sans, Noto Sans CJK SC, DejaVu Sans, sans-serif;',
        `font-size: ${m.entryFont}px;`,
        'font-weight: 400;',
        'selected-color: #FFFFFF;',
        'selection-background-color: #3399FF;',
    ].join(' ');

    engine._applyActorStyle(entry, 'aero7-lock-password-entry', entryInnerStyle);

    try {
        if ((entry instanceof St.PasswordEntry || 'show_peek_icon' in entry) &&
            entry.clutter_text && typeof entry.clutter_text.set_password_char === 'function') {
            entry.clutter_text.set_password_char('\u25CF');
        }
    } catch (err) {
        _logOnce('pw-char', err, 'Unable to set password bullet character');
    }

    if (entry.hint_actor && !entry.hint_actor.is_finalized?.()) {
        engine._applyActorStyle(
            entry.hint_actor,
            'aero7-logon-hint-text',
            `color: #555555; font-style: normal; font-size: ${m.entryFont}px; font-weight: 400; text-shadow: none;`
        );
    }

    attachCaretBlink(engine, entry);

    if (typeof onStateChange === 'function') {
        engine._sub(engine._authPromptSignals, entry, 'notify::hover', onStateChange);
        engine._sub(engine._authPromptSignals, entry, 'notify::reactive', onStateChange);
        engine._sub(engine._authPromptSignals, entry, 'key-focus-in', onStateChange);
        engine._sub(engine._authPromptSignals, entry, 'key-focus-out', onStateChange);
        if (entry.clutter_text) {
            engine._sub(engine._authPromptSignals, entry.clutter_text, 'key-focus-in', onStateChange);
            engine._sub(engine._authPromptSignals, entry.clutter_text, 'key-focus-out', onStateChange);
        }
    }
}

export function dressAuthPrompt(engine, dialog, authPrompt, m, styles, forceRebuild) {
    if (!authPrompt || authPrompt.is_finalized?.())
        return;

    engine._applyActorStyle(authPrompt, FLOATING_PROMPT_CLASS, styles.floatingPromptStyle);

    if (!forceRebuild && engine._styledAuthPrompt === authPrompt) {
        engine._refreshWin7IdentityHeader(dialog, authPrompt, m);
        syncAuthPromptState(engine, authPrompt);
        return;
    }

    removeAuthPromptInjections(engine);
    engine._styledAuthPrompt = authPrompt;

    // 1. Replace stock circular UserWidget with Win7 pillow crystal frame + name + status
    if (authPrompt._userWell)
        engine._hideStockActor(authPrompt._userWell);
    engine._win7IdentityBox = engine._buildWin7IdentityHeader(dialog, authPrompt, m);
    try {
        authPrompt.insert_child_at_index(engine._win7IdentityBox, 0);
    } catch (err) {
        _logOnce('insert-identity', err, 'Falling back to add_child for identity box');
        authPrompt.add_child(engine._win7IdentityBox);
    }

    // 2. Hide stock cancel button, GNOME inner next-button/spinner well, and PasswordEntry eye icon
    const cancelBtn = authPrompt.cancelButton || authPrompt._cancelButton || null;
    if (cancelBtn)
        engine._hideStockActor(cancelBtn);
    if (authPrompt._defaultButtonWell)
        engine._hideStockActor(authPrompt._defaultButtonWell);
    if (authPrompt._nextButton)
        engine._hideStockActor(authPrompt._nextButton);

    // 2b. Mount authentic Win7 UIFILE #12400 9-slice <RestrictedEdit> background & 1px caret overlay
    const entryEditState = { focus: false, hover: false, disabled: false };
    const syncStockEntryBg = () => {
        const activeEntry = authPrompt._entry || authPrompt._passwordEntry || authPrompt._textEntry;
        entryEditState.focus = Boolean(activeEntry?.has_key_focus?.() || activeEntry?.clutter_text?.has_key_focus?.());
        entryEditState.hover = Boolean(authPrompt._entryArea?.hover || activeEntry?.hover);
        entryEditState.disabled = Boolean(activeEntry && activeEntry.reactive === false);
        if (engine._entryBgCanvas && !engine._entryBgCanvas.is_finalized?.())
            safeQueueRepaint(engine._entryBgCanvas, engine);
        syncCapsLockBalloon(engine, authPrompt);
    };

    if (authPrompt._entryArea && !authPrompt._entryArea.is_finalized?.()) {
        authPrompt._entryArea.x_expand = false;
        authPrompt._entryArea.y_expand = false;
        authPrompt._entryArea.x_align = Clutter.ActorAlign.CENTER;
        authPrompt._entryArea.y_align = Clutter.ActorAlign.CENTER;
        authPrompt._entryArea.set_size?.(m.entryWidth, m.entryHeight);
        authPrompt._entryArea.track_hover = true;
        engine._applyActorStyle(
            authPrompt._entryArea,
            'aero7-logon-entry-area',
            `width: ${m.entryWidth}px; min-width: ${m.entryWidth}px; max-width: ${m.entryWidth}px; height: ${m.entryHeight}px; min-height: ${m.entryHeight}px; max-height: ${m.entryHeight}px; margin: 0px; padding: 0px; border: none; background-color: transparent;`
        );
        const entryBgCanvas = new St.DrawingArea({
            x_expand: true,
            y_expand: true,
            reactive: false,
        });
        entryBgCanvas.connect('repaint', (area) => paintWin7EditBox(engine, area, entryEditState));
        try {
            authPrompt._entryArea.insert_child_at_index(entryBgCanvas, 0);
            engine._entryBgCanvas = engine._trackInjected(entryBgCanvas);
        } catch (err) {
            _logOnce('insert-entry-bg', err, 'Failed to insert Win7 9-slice edit frame into entryArea');
            entryBgCanvas.destroy();
        }

        const entryCaretCanvas = new St.DrawingArea({
            x_expand: true,
            y_expand: true,
            reactive: false,
        });
        entryCaretCanvas.connect('repaint', (area) => paintWin7CaretOverlay(engine, area, () => (
            authPrompt._entry || authPrompt._passwordEntry || authPrompt._textEntry
        )));
        try {
            authPrompt._entryArea.add_child(entryCaretCanvas);
            engine._entryCaretCanvas = engine._trackInjected(entryCaretCanvas);
        } catch (err) {
            _logOnce('insert-entry-caret', err, 'Failed to insert Win7 1px caret overlay into entryArea');
            entryCaretCanvas.destroy();
        }

        if (authPrompt._passwordEntry && engine._entryCaretCanvas)
            engine._caretCanvasByEntry.set(authPrompt._passwordEntry, { canvas: engine._entryCaretCanvas, frame: authPrompt._entryArea });
        if (authPrompt._textEntry && engine._entryCaretCanvas)
            engine._caretCanvasByEntry.set(authPrompt._textEntry, { canvas: engine._entryCaretCanvas, frame: authPrompt._entryArea });

        engine._sub(engine._authPromptSignals, authPrompt._entryArea, 'notify::hover', syncStockEntryBg);
    }

    if (authPrompt._passwordEntry) {
        engine._hidePasswordPeekIcon(authPrompt._passwordEntry);
        styleAuthEntry(engine, authPrompt._passwordEntry, m, syncStockEntryBg);
    }
    if (authPrompt._textEntry)
        styleAuthEntry(engine, authPrompt._textEntry, m, syncStockEntryBg);
    syncStockEntryBg();

    const syncEntryHint = () => {
        const activeEntry = authPrompt._entry || authPrompt._passwordEntry;
        if (!activeEntry || activeEntry.is_finalized?.())
            return;
        if (activeEntry === authPrompt._passwordEntry) {
            engine._hidePasswordPeekIcon(activeEntry);
            if (!activeEntry.hint_text || activeEntry.hint_text === 'Password')
                activeEntry.hint_text = engine._t('passwordHint');
        } else if (!activeEntry.hint_text) {
            activeEntry.hint_text = engine._t('usernameHint');
        }
        syncStockEntryBg();
    };
    syncEntryHint();

    // 3. Center password box directly beneath avatar using left symmetry spacer + right crystal orb (`→`)
    const mainBox = authPrompt._mainBox || null;
    if (mainBox && !mainBox.is_finalized?.()) {
        mainBox.x_align = Clutter.ActorAlign.CENTER;
        mainBox.x_expand = false;
        engine._applyActorStyle(mainBox, 'aero7-lock-entry-row', 'spacing: 0px; height: auto; margin: 0px; padding: 0px;');

        try {
            for (const child of mainBox.get_children?.() || []) {
                if (child && child !== cancelBtn && child !== authPrompt._entryArea &&
                    child !== authPrompt._authListTitle && child !== authPrompt._authButton &&
                    !engine._injectedActors.has(child)) {
                    engine._hideStockActor(child);
                }
            }
        } catch (err) {
            _logOnce('hide-mainbox-spacer', err, 'Failed to hide stock mainBox symmetry spacer');
        }

        const leftSpacer = new St.Widget({
            style_class: 'aero7-logon-entry-spacer',
            width: m.submitW + m.submitGap,
            height: 1,
            reactive: false,
        });
        engine._entryLeftSpacer = engine._trackInjected(leftSpacer);
        try {
            if (authPrompt._entryArea && authPrompt._entryArea.get_parent?.() === mainBox)
                mainBox.insert_child_below(leftSpacer, authPrompt._entryArea);
            else
                mainBox.insert_child_at_index(leftSpacer, 0);
        } catch (err) {
            _logOnce('insert-spacer', err, 'Failed to insert entry left symmetry spacer');
        }

        engine._submitButton = buildSubmitButton(engine, authPrompt, m);
        try {
            if (authPrompt._entryArea && authPrompt._entryArea.get_parent?.() === mainBox)
                mainBox.insert_child_above(engine._submitButton, authPrompt._entryArea);
            else
                mainBox.add_child(engine._submitButton);
        } catch (err) {
            _logOnce('insert-submit', err, 'Failed to insert submit arrow button');
            mainBox.add_child(engine._submitButton);
        }
    }

    // 3b. Win7 "Other User" 2-field form for GDM
    if (engine._mode === 'gdm') {
        engine._otherUserFormBox = engine._buildOtherUserForm(dialog, authPrompt, m);
        try {
            if (mainBox && mainBox.get_parent?.() === authPrompt)
                authPrompt.insert_child_above(engine._otherUserFormBox, mainBox);
            else
                authPrompt.add_child(engine._otherUserFormBox);
        } catch (err) {
            _logOnce('insert-other-form', err, 'Failed to insert Other User 2-field form');
            authPrompt.add_child(engine._otherUserFormBox);
        }
    }

    // 4. Replace stock GNOME CapsLockWarning / blank placeholder with Win7 pointed speech balloon
    if (authPrompt._capsLockWarningLabel) {
        engine._applyActorStyle(
            authPrompt._capsLockWarningLabel,
            'aero7-lock-caps-warning-hidden',
            'height: 0px; min-height: 0px; margin: 0px; padding: 0px; font-size: 1px; color: transparent; background-color: transparent; border: none;'
        );
        engine._sub(engine._authPromptSignals, authPrompt._capsLockWarningLabel, 'notify::opacity', () => {
            syncCapsLockBalloon(engine, authPrompt);
        });
        try {
            const prevSibling = authPrompt._capsLockWarningLabel.get_previous_sibling?.();
            if (prevSibling && prevSibling !== mainBox && prevSibling !== engine._otherUserFormBox &&
                !engine._injectedActors.has(prevSibling) && prevSibling instanceof St.Label) {
                engine._applyActorStyle(
                    prevSibling,
                    'aero7-lock-caps-placeholder-hidden',
                    'height: 0px; min-height: 0px; margin: 0px; padding: 0px; font-size: 1px;'
                );
            }
        } catch (err) {
            _logOnce('collapse-caps-placeholder', err, 'Failed to collapse stock capsLockPlaceholder');
        }
    }

    // Mount Caps Lock warning balloon in a dedicated floating overlay layer so toggling
    // Caps Lock never affects authPrompt vertical layout or shifts the Switch User button.
    engine._capsLockBalloon = buildCapsLockBalloon(engine, m);
    const capsOverlayParent = engine._resolveOverlayParent(dialog);
    if (capsOverlayParent && !capsOverlayParent.is_finalized?.()) {
        const capsOverlay = new St.Widget({
            style_class: 'aero7-logon-capslock-overlay',
            layout_manager: new Clutter.FixedLayout(),
            x: 0,
            y: 0,
            x_expand: true,
            y_expand: true,
            reactive: false,
        });
        capsOverlay.add_child(engine._capsLockBalloon);
        capsOverlayParent.add_child(capsOverlay);
        engine._capsLockOverlay = engine._trackInjected(capsOverlay);
    } else {
        authPrompt.add_child(engine._capsLockBalloon);
    }
    if (mainBox && !mainBox.is_finalized?.()) {
        engine._sub(engine._authPromptSignals, mainBox, 'notify::allocation', () => {
            if (engine._capsLockBalloon && !engine._capsLockBalloon.is_finalized?.() && engine._capsLockBalloon.visible)
                positionFloatingCapsLockBalloon(engine, authPrompt);
        });
    }
    if (engine._otherUserFormBox && !engine._otherUserFormBox.is_finalized?.()) {
        engine._sub(engine._authPromptSignals, engine._otherUserFormBox, 'notify::allocation', () => {
            if (engine._capsLockBalloon && !engine._capsLockBalloon.is_finalized?.() && engine._capsLockBalloon.visible)
                positionFloatingCapsLockBalloon(engine, authPrompt);
        });
    }
    engine._sub(engine._authPromptSignals, authPrompt, 'notify::visible', () => {
        syncCapsLockBalloon(engine, authPrompt);
    });
    engine._sub(engine._authPromptSignals, authPrompt, 'key-press-event', (_actor, event) => (
        handleAuthPromptKeyPress(engine, dialog, authPrompt, event)
    ));

    try {
        const keymap = Clutter.get_default_backend?.()?.get_default_seat?.()?.get_keymap?.();
        if (keymap) {
            engine._sub(engine._authPromptSignals, keymap, 'state-changed', () => {
                syncCapsLockBalloon(engine, authPrompt);
            });
        }
    } catch (err) {
        _logOnce('watch-keymap-capslock', err, 'Unable to subscribe to keymap Caps Lock state');
    }

    if (authPrompt._timedLoginIndicator && !authPrompt._timedLoginIndicator.is_finalized?.()) {
        engine._applyActorStyle(
            authPrompt._timedLoginIndicator,
            'aero7-lock-timed-indicator-hidden',
            'height: 0px; min-height: 0px; margin: 0px; padding: 0px;'
        );
    }

    if (authPrompt._message) {
        authPrompt._message.y_expand = false;
        engine._applyActorStyle(
            authPrompt._message,
            'aero7-lock-auth-message',
            'margin-top: 8px; color: #FFFFFF; text-shadow: 0 1px 3px rgba(0, 0, 0, 0.88);'
        );
    }

    // 5. Inject Win7 Welcome/Unlocking spinner row, classic error+OK box, and Switch User glass capsule
    engine._spinnerRow = buildSpinnerRow(engine, m);
    authPrompt.add_child(engine._spinnerRow);

    engine._errorBox = buildErrorBox(engine, authPrompt, m, styles);
    authPrompt.add_child(engine._errorBox);

    engine._switchUserRow = engine._buildSwitchUserCapsule(dialog, m, styles);
    authPrompt.add_child(engine._switchUserRow);

    // 6. Wire AuthPrompt lifecycle signals cleanly
    if (engine._mode === 'gdm')
        engine._watchGdmGreeterSession?.(dialog);
    engine._sub(engine._authPromptSignals, authPrompt, 'loading', (_p, isLoading) => {
        if (isLoading)
            setAuthUiState(engine, authPrompt, 'loading');
        else
            syncAuthPromptState(engine, authPrompt);
    });
    engine._sub(engine._authPromptSignals, authPrompt, 'verification-complete', () => {
        engine._pendingOtherUserPassword = null;
        if (engine._mode === 'gdm')
            engine._reapplySelectedGdmSession?.(dialog);
        setAuthUiState(engine, authPrompt, 'welcome');
    });
    engine._sub(engine._authPromptSignals, authPrompt, 'notify::verification-status', () => {
        syncAuthPromptState(engine, authPrompt);
    });
    engine._sub(engine._authPromptSignals, authPrompt, 'prompted', () => {
        if (engine._mode === 'gdm')
            engine._watchGdmGreeterSession?.(dialog);
        if (engine._mode === 'gdm' && engine._gdmOtherUserMode &&
            engine._pendingOtherUserPassword !== null &&
            authPrompt._entry === authPrompt._passwordEntry) {
            const pw = engine._pendingOtherUserPassword;
            engine._pendingOtherUserPassword = null;
            setAuthUiState(engine, authPrompt, 'loading');
            // Re-assert user's chosen session AFTER LoginDialog._updateSessions() &
            // default-session-name-changed (e.g. AccountsService Session=gnome for root)
            // and BEFORE handing off the password to PAM.
            engine._reapplySelectedGdmSession?.(dialog);
            try {
                authPrompt._passwordEntry.reactive = true;
                authPrompt._passwordEntry.text = pw;
                if (typeof authPrompt._activateNext === 'function')
                    authPrompt._activateNext();
                else
                    authPrompt._passwordEntry.clutter_text?.emit?.('activate');
            } catch (err) {
                _logOnce('other-user-pw-handoff', err, 'Failed to hand off Other User password to PAM');
                setAuthUiState(engine, authPrompt, 'input');
            }
            return;
        }

        if (engine._mode === 'gdm')
            engine._reapplySelectedGdmSession?.(dialog);

        syncEntryHint();
        engine._refreshWin7IdentityHeader(dialog, authPrompt, m);
        if (cancelBtn && !cancelBtn.is_finalized?.())
            cancelBtn.visible = false;
        if (engine._authUiState === 'error') {
            if (mainBox && !mainBox.is_finalized?.())
                mainBox.visible = false;
            if (engine._otherUserFormBox && !engine._otherUserFormBox.is_finalized?.())
                engine._otherUserFormBox.visible = false;
            engine._scheduleIdle(() => {
                if (engine._authUiState === 'error' && engine._errorOkBtn && !engine._errorOkBtn.is_finalized?.())
                    engine._errorOkBtn.grab_key_focus?.();
            });
            return;
        }
        syncAuthPromptState(engine, authPrompt);
        if (engine._refocusEntryOnPrompt && engine._authUiState === 'input') {
            engine._refocusEntryOnPrompt = false;
            refocusPasswordEntry(engine, authPrompt);
            engine._scheduleIdle(() => {
                if (engine._authUiState === 'input')
                    refocusPasswordEntry(engine, authPrompt);
            });
        } else if (engine._mode === 'gdm' && !engine._gdmOtherUserMode &&
            engine._authUiState === 'input' && authPrompt._entry === authPrompt._passwordEntry) {
            refocusPasswordEntry(engine, authPrompt);
        }
    });
    engine._sub(engine._authPromptSignals, authPrompt, 'reset', (_p, resetType) => {
        if (engine._mode === 'gdm')
            engine._watchGdmGreeterSession?.(dialog);
        const isReuseUsername = resetType === RESET_TYPE.REUSE_USERNAME;
        // GNOME Shell 49 AuthServices auto-selects `gdm-password` during the first
        // `begin({ userName })` via `reset({ softReset: true })` -> `ResetType.REUSE_USERNAME`
        // before PAM ever emits `secret-info-query`. Preserve the queued Other User password
        // and mode across this internal handoff so PAM receives it in one shot.
        if (engine._mode === 'gdm' && engine._gdmOtherUserMode &&
            engine._pendingOtherUserPassword !== null && isReuseUsername) {
            setAuthUiState(engine, authPrompt, 'loading');
            return;
        }
        engine._pendingOtherUserPassword = null;
        if (!engine._enteringOtherUserMode && !isReuseUsername)
            engine._gdmOtherUserMode = false;
        if (engine._otherUserPassEntry && !engine._otherUserPassEntry.is_finalized?.())
            engine._otherUserPassEntry.text = '';
        syncEntryHint();
        engine._refreshWin7IdentityHeader(dialog, authPrompt, m);
        if (engine._authUiState === 'error') {
            if (mainBox && !mainBox.is_finalized?.())
                mainBox.visible = false;
            if (engine._otherUserFormBox && !engine._otherUserFormBox.is_finalized?.())
                engine._otherUserFormBox.visible = false;
            syncCapsLockBalloon(engine, authPrompt);
            engine._scheduleIdle(() => {
                if (engine._authUiState === 'error' && engine._errorOkBtn && !engine._errorOkBtn.is_finalized?.())
                    engine._errorOkBtn.grab_key_focus?.();
            });
            return;
        }
        if (!engine._gdmOtherUserMode) {
            setAuthUiState(engine, authPrompt, 'input');
        } else if (isReuseUsername) {
            setAuthUiState(engine, authPrompt, 'input');
        } else {
            syncCapsLockBalloon(engine, authPrompt);
        }
    });

    if (authPrompt._message) {
        engine._sub(engine._authPromptSignals, authPrompt._message, 'notify::text', () => syncAuthPromptState(engine, authPrompt));
        engine._sub(engine._authPromptSignals, authPrompt._message, 'notify::opacity', () => syncAuthPromptState(engine, authPrompt));
    }

    if (authPrompt._entryArea) {
        engine._sub(engine._authPromptSignals, authPrompt._entryArea, 'child-added', () => {
            syncEntryHint();
            if (engine._entryCaretCanvas && !engine._entryCaretCanvas.is_finalized?.()) {
                try {
                    authPrompt._entryArea.set_child_above_sibling?.(engine._entryCaretCanvas, null);
                } catch {
                    // ignore
                }
            }
            if (authPrompt._entry) {
                if (engine._entryCaretCanvas)
                    engine._caretCanvasByEntry.set(authPrompt._entry, { canvas: engine._entryCaretCanvas, frame: authPrompt._entryArea });
                styleAuthEntry(engine, authPrompt._entry, m, syncStockEntryBg);
            }
            syncStockEntryBg();
        });
    }

    if (cancelBtn) {
        engine._sub(engine._authPromptSignals, cancelBtn, 'notify::visible', () => {
            if (engine._enabled && !engine._circuitTripped && cancelBtn.visible)
                cancelBtn.visible = false;
        });
    }

    syncAuthPromptState(engine, authPrompt);
}

export function removeAuthPromptInjections(engine) {
    stopSpinnerAnimation(engine);
    stopCaretBlink(engine, false);
    engine._refocusEntryOnPrompt = false;
    const prevPrompt = engine._styledAuthPrompt;
    if (prevPrompt && !prevPrompt.is_finalized?.()) {
        try {
            if (prevPrompt._entryArea && !prevPrompt._entryArea.is_finalized?.()) {
                prevPrompt._entryArea.x_expand = true;
                prevPrompt._entryArea.y_expand = true;
                prevPrompt._entryArea.set_size?.(-1, -1);
            }
            if (prevPrompt._mainBox && !prevPrompt._mainBox.is_finalized?.())
                prevPrompt._mainBox.x_expand = true;
            if (prevPrompt._message && !prevPrompt._message.is_finalized?.())
                prevPrompt._message.y_expand = true;
        } catch {
            // ignore during teardown
        }
    }
    engine._disconnectList(engine._authPromptSignals);
    engine._caretWiredEntries = new WeakSet();
    engine._caretCanvasByEntry = new WeakMap();
    for (const actor of [
        engine._win7IdentityBox,
        engine._entryLeftSpacer,
        engine._entryBgCanvas,
        engine._entryCaretCanvas,
        engine._submitButton,
        engine._capsLockBalloon,
        engine._capsLockOverlay,
        engine._otherUserFormBox,
        engine._spinnerRow,
        engine._errorBox,
        engine._switchUserRow,
    ]) {
        if (!actor)
            continue;
        engine._injectedActors.delete(actor);
        try {
            if (!actor.is_finalized?.())
                actor.destroy();
        } catch (err) {
            _logOnce('destroy-auth-inj', err, 'Failed to destroy injected auth prompt child');
        }
    }
    engine._win7IdentityBox = null;
    engine._win7AvatarWrap = null;
    engine._win7UsernameLabel = null;
    engine._win7StatusLabel = null;
    engine._renderedIdentityKey = '';
    engine._entryLeftSpacer = null;
    engine._entryBgCanvas = null;
    engine._entryCaretCanvas = null;
    engine._submitButton = null;
    engine._capsLockBalloon = null;
    engine._capsLockOverlay = null;
    engine._otherUserFormBox = null;
    engine._otherUserNameEntry = null;
    engine._otherUserPassEntry = null;
    engine._otherUserSubmitBtn = null;
    engine._spinnerRow = null;
    engine._spinnerCanvas = null;
    engine._spinnerLabel = null;
    engine._errorBox = null;
    engine._errorLabel = null;
    engine._errorOkBtn = null;
    engine._switchUserRow = null;
    engine._styledAuthPrompt = null;
    engine._authUiState = 'input';
}

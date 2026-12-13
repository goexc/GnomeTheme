// Aero7 Glass - Runtime Lock Screen Shield Styling Enhancement
// Keeps lock screen wallpaper crisp (softens heavy stock dark blur) and dynamically syncs
// `glass-tint-color` & `glass-opacity` onto Lock Screen Shield cards with complete destroy() cleanup.

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {
    hexToRgbNormalized,
    rgbToCss,
} from './glassShader.js';

const DIALOG_CLASS = 'aero7-unlock-dialog';
const SHIELD_CARD_CLASS = 'aero7-lock-shield-card';
const CLOCK_CARD_CLASS = 'aero7-lock-clock-card';

function _clamp(val, min, max) {
    const n = Number(val);
    if (!Number.isFinite(n))
        return min;
    return Math.max(min, Math.min(max, n));
}

/**
 * Pure helper computing Aero7 frosted glass inline St CSS styles for Lock Screen Shield cards
 * directly from `glass-tint-color` and `glass-opacity`.
 */
export function computeLockScreenGlassStyles(tintHex, glassOpacity) {
    const rgb = hexToRgbNormalized(tintHex || '#246BB2');
    const opacity = _clamp(glassOpacity ?? 0.34, 0.12, 0.85);

    const topRgb = [
        rgb[0] * 0.54 + 0.84 * 0.46,
        rgb[1] * 0.54 + 0.92 * 0.46,
        rgb[2] * 0.54 + 1.00 * 0.46,
    ];
    const botRgb = [
        rgb[0] * 0.70 + 0.04 * 0.30,
        rgb[1] * 0.70 + 0.10 * 0.30,
        rgb[2] * 0.70 + 0.18 * 0.30,
    ];
    const borderRgb = [
        rgb[0] * 0.28 + 0.88 * 0.72,
        rgb[1] * 0.28 + 0.95 * 0.72,
        rgb[2] * 0.28 + 1.00 * 0.72,
    ];

    const cardTopAlpha = _clamp(opacity * 0.78 + 0.08, 0.16, 0.72);
    const cardBotAlpha = _clamp(opacity * 1.12 + 0.12, 0.24, 0.84);
    const cardBorderAlpha = _clamp(opacity * 0.65 + 0.42, 0.48, 0.88);

    const clockTopAlpha = _clamp(opacity * 0.56 + 0.06, 0.12, 0.58);
    const clockBotAlpha = _clamp(opacity * 0.82 + 0.08, 0.16, 0.68);
    const clockBorderAlpha = _clamp(opacity * 0.50 + 0.34, 0.38, 0.76);

    const cardTopCss = rgbToCss(topRgb, cardTopAlpha);
    const cardBotCss = rgbToCss(botRgb, cardBotAlpha);
    const cardBorderCss = rgbToCss(borderRgb, cardBorderAlpha);

    const clockTopCss = rgbToCss(topRgb, clockTopAlpha);
    const clockBotCss = rgbToCss(botRgb, clockBotAlpha);
    const clockBorderCss = rgbToCss(borderRgb, clockBorderAlpha);

    const cardStyle = [
        'background-gradient-direction: vertical;',
        `background-gradient-start: ${cardTopCss};`,
        `background-gradient-end: ${cardBotCss};`,
        `border: 1px solid ${cardBorderCss};`,
        'border-radius: 8px;',
        'padding: 20px 28px;',
        'box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.58), 0 12px 32px rgba(0, 10, 26, 0.46);',
    ].join(' ');

    const clockStyle = [
        'background-gradient-direction: vertical;',
        `background-gradient-start: ${clockTopCss};`,
        `background-gradient-end: ${clockBotCss};`,
        `border: 1px solid ${clockBorderCss};`,
        'border-radius: 10px;',
        'padding: 14px 28px;',
        'box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.48), 0 8px 24px rgba(0, 10, 26, 0.36);',
    ].join(' ');

    return {
        tintRgb: rgb,
        opacity,
        cardTopCss,
        cardBotCss,
        cardBorderCss,
        cardStyle,
        clockStyle,
    };
}

export class AeroLockScreenStyler {
    constructor(settings) {
        this._settings = settings;
        this._enabled = false;
        this._signals = [];
        this._dialogSignals = [];
        this._styledActors = new Map(); // St.Widget -> { styleClasses: Set<string>, hasInlineStyle: boolean, originalStyle: string|null }
        this._modifiedBlurs = new Map(); // Shell.BlurEffect -> { prop: string, origBlur: number, origBrightness: number }
        this._activeDialog = null;
    }

    _sub(list, obj, signal, handler) {
        if (!obj || typeof obj.connect !== 'function')
            return;
        try {
            const id = obj.connect(signal, handler);
            if (id)
                list.push([obj, id]);
        } catch (_e) {
            // Non-fatal across minor GNOME Shell 47-49 point releases
        }
    }

    enable() {
        if (this._enabled)
            return;
        this._enabled = true;

        const onStateChange = () => this._applyIfActive();
        if (Main.screenShield) {
            this._sub(this._signals, Main.screenShield, 'active-changed', onStateChange);
            this._sub(this._signals, Main.screenShield, 'locked-changed', onStateChange);
        }
        if (this._settings) {
            this._sub(this._signals, this._settings, 'changed::glass-tint-color', onStateChange);
            this._sub(this._signals, this._settings, 'changed::glass-opacity', onStateChange);
            this._sub(this._signals, this._settings, 'changed::enable-lockscreen-style', onStateChange);
        }

        this._applyIfActive();
    }

    updateSettings() {
        if (!this._enabled)
            return;
        this._applyIfActive();
    }

    _watchDialog(dialog) {
        this._disconnectDialogSignals();
        this._activeDialog = dialog;
        this._sub(this._dialogSignals, dialog, 'destroy', () => {
            if (this._activeDialog === dialog)
                this._restoreAll();
        });
        if (dialog._promptBox) {
            this._sub(this._dialogSignals, dialog._promptBox, 'child-added', () => {
                if (this._enabled && this._activeDialog === dialog)
                    this._applyIfActive();
            });
        }
    }

    _disconnectDialogSignals() {
        for (const [obj, id] of this._dialogSignals) {
            try {
                obj?.disconnect?.(id);
            } catch (_e) {
                // Ignore disposed actor
            }
        }
        this._dialogSignals.length = 0;
    }

    _applyActorStyle(actor, styleClass, inlineStyle = null) {
        if (!actor || actor.is_finalized?.())
            return;

        let rec = this._styledActors.get(actor);
        if (!rec) {
            let originalStyle = null;
            try {
                originalStyle = typeof actor.get_style === 'function' ? actor.get_style() : (actor.style ?? null);
            } catch (_e) {
                originalStyle = null;
            }
            rec = {
                styleClasses: new Set(),
                hasInlineStyle: false,
                originalStyle,
            };
            this._styledActors.set(actor, rec);
        }

        try {
            if (styleClass) {
                actor.add_style_class_name?.(styleClass);
                rec.styleClasses.add(styleClass);
            }
            if (inlineStyle !== null) {
                rec.hasInlineStyle = true;
                if (typeof actor.set_style === 'function')
                    actor.set_style(inlineStyle);
                else
                    actor.style = inlineStyle;
            }
        } catch (_e) {
            // Ignore non-St or disposed actor
        }
    }

    _restoreActor(actor) {
        const rec = this._styledActors.get(actor);
        if (!rec)
            return;
        this._styledActors.delete(actor);

        if (!actor || actor.is_finalized?.())
            return;
        try {
            for (const cls of rec.styleClasses)
                actor.remove_style_class_name?.(cls);
            if (rec.hasInlineStyle) {
                if (typeof actor.set_style === 'function')
                    actor.set_style(rec.originalStyle);
                else
                    actor.style = rec.originalStyle;
            }
        } catch (_e) {
            // Already destroyed
        }
    }

    _applyIfActive() {
        if (!this._settings?.get_boolean('enable-lockscreen-style')) {
            this._restoreAll();
            return;
        }
        const shield = Main.screenShield;
        if (!shield || !shield.active) {
            this._restoreAll();
            return;
        }

        const dialog = shield._dialog;
        if (!dialog || dialog.is_finalized?.()) {
            this._restoreAll();
            return;
        }

        if (this._activeDialog !== dialog) {
            this._restoreAll();
            this._watchDialog(dialog);
        }

        try {
            const tintHex = this._settings.get_string('glass-tint-color');
            const glassOpacity = this._settings.get_double('glass-opacity');
            const styles = computeLockScreenGlassStyles(tintHex, glassOpacity);

            // Root unlock dialog class (keeps full-screen backdrop transparent for crisp wallpaper)
            this._applyActorStyle(dialog, DIALOG_CLASS, null);

            // Dynamic frosted glass Shield card: prefer dedicated _authPrompt over outer _promptBox
            const authPrompt = dialog._authPrompt || dialog._promptBox?._authPrompt || null;
            if (authPrompt && authPrompt !== dialog) {
                if (dialog._promptBox && dialog._promptBox !== authPrompt)
                    this._restoreActor(dialog._promptBox);
                this._applyActorStyle(authPrompt, SHIELD_CARD_CLASS, styles.cardStyle);
            } else if (dialog._promptBox && dialog._promptBox !== dialog) {
                this._applyActorStyle(dialog._promptBox, SHIELD_CARD_CLASS, styles.cardStyle);
            }

            // Dynamic frosted glass tint on lock-screen clock card
            if (dialog._clock && dialog._clock !== dialog)
                this._applyActorStyle(dialog._clock, CLOCK_CARD_CLASS, styles.clockStyle);

            // Soften heavy stock blur on lock screen background to mimic crisp glass logon wallpaper
            const bgGroup = dialog._backgroundGroup;
            if (bgGroup && typeof bgGroup.get_children === 'function') {
                for (const child of bgGroup.get_children()) {
                    const fx = child?.get_effect?.('blur');
                    if (!fx)
                        continue;
                    const prop = 'radius' in fx ? 'radius' : ('sigma' in fx ? 'sigma' : null);
                    if (!this._modifiedBlurs.has(fx)) {
                        this._modifiedBlurs.set(fx, {
                            prop,
                            origBlur: prop ? fx[prop] : null,
                            origBrightness: fx.brightness,
                        });
                    }
                    if (prop === 'radius')
                        fx.radius = 12;
                    else if (prop === 'sigma')
                        fx.sigma = 6;
                    fx.brightness = 0.88;
                }
            }
        } catch (_e) {
            // Non-fatal across minor Shell point updates
        }
    }

    _restoreAll() {
        this._disconnectDialogSignals();

        for (const [fx, saved] of this._modifiedBlurs.entries()) {
            try {
                if (saved.prop && saved.origBlur !== null && saved.origBlur !== undefined)
                    fx[saved.prop] = saved.origBlur;
                if (saved.origBrightness !== undefined)
                    fx.brightness = saved.origBrightness;
            } catch (_e) {
                // Ignore disposed effect
            }
        }
        this._modifiedBlurs.clear();

        for (const actor of [...this._styledActors.keys()])
            this._restoreActor(actor);
        this._styledActors.clear();

        const dialog = this._activeDialog || Main.screenShield?._dialog;
        if (dialog && !dialog.is_finalized?.()) {
            try {
                dialog.remove_style_class_name?.(DIALOG_CLASS);
            } catch (_e) {
                // Ignore
            }
        }
        this._activeDialog = null;
    }

    destroy() {
        this._enabled = false;
        for (const [obj, id] of this._signals) {
            try {
                obj?.disconnect?.(id);
            } catch (_e) {
                // Ignore
            }
        }
        this._signals.length = 0;
        this._restoreAll();
    }
}

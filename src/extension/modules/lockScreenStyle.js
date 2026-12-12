// Aero7 Glass - Runtime Lock Screen Shield Styling Enhancement
// Keeps lock screen wallpaper crisp (reduces heavy stock dark blur) and styles the unlock card

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

export class AeroLockScreenStyler {
    constructor(settings) {
        this._settings = settings;
        this._signalId = 0;
    }

    enable() {
        if (!Main.screenShield)
            return;
        this._signalId = Main.screenShield.connect('active-changed', () => {
            this._applyIfActive();
        });
        this._applyIfActive();
    }

    _applyIfActive() {
        if (!this._settings.get_boolean('enable-lockscreen-style'))
            return;
        const shield = Main.screenShield;
        if (!shield || !shield.active)
            return;

        const dialog = shield._dialog;
        if (!dialog)
            return;

        try {
            dialog.add_style_class_name('aero7-unlock-dialog');
            // Soften heavy stock blur on lock screen background to mimic crisp glass logon wallpaper
            const bgGroup = dialog._backgroundGroup;
            if (bgGroup) {
                for (const child of bgGroup.get_children()) {
                    const fx = child.get_effect('blur');
                    if (fx) {
                        fx.sigma = 6;
                        fx.brightness = 0.88;
                    }
                }
            }
        } catch (_e) {
            // Non-fatal across minor Shell point updates
        }
    }

    destroy() {
        if (this._signalId && Main.screenShield) {
            Main.screenShield.disconnect(this._signalId);
            this._signalId = 0;
        }
        const dialog = Main.screenShield?._dialog;
        if (dialog) {
            try {
                dialog.remove_style_class_name('aero7-unlock-dialog');
            } catch (_e) {
                // Ignore
            }
        }
    }
}

/**
 * Aero7 Glass - Windows 7 Ultimate (authui.dll / LogonUI) Runtime Lock Screen Styler.
 *
 * Preserves the `AeroLockScreenStyler` & helper export surface while delegating all
 * rendering, GNOME 49 clock-curtain bypass, sprite/Cairo fallbacks, and circuit-breaker
 * safety to the shared modular `Win7LogonEngine` facade (`./logonCore.js`, synced at
 * build time alongside its sibling ESM modules `logonConstants.js`, `logonSprites.js`,
 * `logonChrome.js`, `logonUserWall.js`, and `logonAuthPrompt.js` from `src/logon/`).
 */

import { getThemeLang, t } from './i18n.js';
import {
    Win7LogonEngine,
    computeLockScreenGlassStyles,
    resolveBrandWatermarkPath,
    resolveLogonSpriteUri,
    resolveLogonWallpaperUri,
} from './logonCore.js';

export {
    computeLockScreenGlassStyles,
    resolveBrandWatermarkPath,
    resolveLogonSpriteUri,
    resolveLogonWallpaperUri,
};

export class AeroLockScreenStyler {
    constructor(settings, extensionPath = null) {
        this._settings = settings || null;
        this._extensionPath = extensionPath || null;
        this._engine = new Win7LogonEngine({
            mode: 'unlock-dialog',
            extensionPath: this._extensionPath,
            settings: this._settings,
            lang: getThemeLang(this._settings),
            translate: (key, lang) => t(key, lang),
        });
    }

    enable() {
        if (!this._engine) {
            this._engine = new Win7LogonEngine({
                mode: 'unlock-dialog',
                extensionPath: this._extensionPath,
                settings: this._settings,
                lang: getThemeLang(this._settings),
                translate: (key, lang) => t(key, lang),
            });
        }
        this._engine.enable();
    }

    updateSettings() {
        if (!this._engine)
            return;
        this._engine.updateSettings({
            lang: getThemeLang(this._settings),
            translate: (key, lang) => t(key, lang),
        });
    }

    destroy() {
        this._engine?.destroy();
        this._engine = null;
        this._settings = null;
    }
}

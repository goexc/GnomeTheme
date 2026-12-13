// Aero7 Glass LogonUI (GDM) - Zero-Privilege System Extension Entrypoint
// UUID: aero7-logon@aero7-theme | session-modes: ["gdm"]
// Strictly scoped to GDM LoginDialog with zero user-GSettings schema dependency
// and full fail-safe circuit-breaker rollback on any runtime error.

import { Extension } from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import { Win7LogonEngine } from './logonCore.js';

export default class Aero7GdmLogonExtension extends Extension {
    enable() {
        this._engine = null;

        // Hard security & mode isolation: only ever activate inside GDM greeter session
        if (Main.sessionMode?.currentMode !== 'gdm')
            return;

        try {
            this._engine = new Win7LogonEngine({
                mode: 'gdm',
                extensionPath: this.path,
                settings: null,
            });
            this._engine.enable();
        } catch (err) {
            logError(err, '[Aero7-Logon] GDM extension startup failed — reverting to stock LoginDialog');
            try {
                this._engine?.destroy();
            } catch (cleanupErr) {
                logError(cleanupErr, '[Aero7-Logon] Secondary cleanup error after GDM startup failure');
            }
            this._engine = null;
        }
    }

    disable() {
        if (!this._engine)
            return;
        try {
            this._engine.destroy();
        } catch (err) {
            logError(err, '[Aero7-Logon] Error while disabling GDM extension');
        }
        this._engine = null;
    }
}

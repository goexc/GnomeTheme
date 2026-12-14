import Gio from 'gi://Gio';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {ShellBridgeService} from './dbusInterface.js';
import {EdgeDetector} from './edgeDetector.js';
import {TrailOverlay} from './trailOverlay.js';
import {TrayIndicator} from './trayIndicator.js';
import {WindowTracker} from './windowTracker.js';

const TRAY_ROLE = 'wgestures-shell-indicator';
const MOUSE_SCHEMA = 'org.gnome.desktop.peripherals.mouse';

export default class WGesturesShellExtension extends Extension {
    enable() {
        this._monitorsChangedId = 0;
        this._mouseSettings = null;
        this._leftHandedId = 0;
        this._trayIndicator = null;
        this._edgeDetector = null;
        this._trailOverlay = null;
        this._windowTracker = null;
        this._bridge = null;

        this._windowTracker = new WindowTracker(json => {
            this._bridge?.emitActiveContextChanged(json);
        });

        this._trailOverlay = new TrailOverlay((x, y, tsMs) => {
            this._bridge?.emitStrokeSample(x, y, tsMs);
        });

        this._edgeDetector = new EdgeDetector({
            onHotCorner: (corner, monitorIdx) => {
                this._bridge?.emitHotCornerTriggered(corner, monitorIdx);
            },
            onEdgeRubbed: (edge, monitorIdx) => {
                this._bridge?.emitEdgeRubbed(edge, monitorIdx);
            },
            isSuppressed: () => {
                return Boolean(
                    this._trailOverlay?.isActive() ||
                    this._windowTracker?.isPicking()
                );
            },
        });

        this._setupTrayIndicator();

        this._bridge = new ShellBridgeService({
            getContextAtPointer: () => this._windowTracker.getContextAtPointerJson(),
            getFocusedContext: () => this._windowTracker.getFocusedContextJson(),
            getMonitorInfo: () => this._windowTracker.getMonitorInfoJson(),
            beginTrail: optionsJson => this._trailOverlay.beginTrail(optionsJson),
            setTrailFeedback: feedbackJson => this._trailOverlay.setTrailFeedback(feedbackJson),
            endTrail: (fadeOut, flashAccent) => this._trailOverlay.endTrail(fadeOut, flashAccent),
            windowAction: (winId, op) => this._windowTracker.windowAction(winId, op),
            pickWindow: () => this._windowTracker.pickWindow(),
            getClipboardText: () => this._windowTracker.getClipboardText(),
            setClipboardText: text => this._windowTracker.setClipboardText(text),
            setHotZoneConfig: configJson => this._edgeDetector.setHotZoneConfig(configJson),
            setTrayState: (paused, visible, lang) => {
                this._trayIndicator?.setState(paused, visible, lang);
                return true;
            },
        });
        this._bridge.enable();

        this._monitorsChangedId = Main.layoutManager.connect('monitors-changed', () => {
            this._trailOverlay?.updateGeometry();
            this._edgeDetector?.onMonitorsChanged();
        });

        this._setupMouseSettings();
    }

    disable() {
        // Strict reverse-order teardown for zero signal/timer/actor/modal leaks.
        if (this._leftHandedId && this._mouseSettings) {
            this._mouseSettings.disconnect(this._leftHandedId);
            this._leftHandedId = 0;
        }
        this._mouseSettings = null;

        if (this._monitorsChangedId) {
            Main.layoutManager.disconnect(this._monitorsChangedId);
            this._monitorsChangedId = 0;
        }

        if (this._bridge) {
            this._bridge.destroy();
            this._bridge = null;
        }

        if (this._trayIndicator) {
            this._trayIndicator.destroy();
            this._trayIndicator = null;
        }

        if (this._edgeDetector) {
            this._edgeDetector.destroy();
            this._edgeDetector = null;
        }

        if (this._trailOverlay) {
            this._trailOverlay.destroy();
            this._trailOverlay = null;
        }

        if (this._windowTracker) {
            this._windowTracker.destroy();
            this._windowTracker = null;
        }
    }

    _setupTrayIndicator() {
        try {
            if (!Main.panel || !Main.panel.statusArea)
                return;

            if (Main.panel.statusArea[TRAY_ROLE]) {
                Main.panel.statusArea[TRAY_ROLE].destroy();
            }

            this._trayIndicator = new TrayIndicator(action => {
                this._bridge?.emitTrayAction(action);
            });
            Main.panel.addToStatusArea(TRAY_ROLE, this._trayIndicator, 1, 'right');
        } catch (e) {
            console.error(`[wgestures-shell] Failed to create tray indicator: ${e}`);
            this._trayIndicator = null;
        }
    }

    _setupMouseSettings() {
        try {
            const schemaSource = Gio.SettingsSchemaSource.get_default();
            if (!schemaSource?.lookup(MOUSE_SCHEMA, true))
                return;

            this._mouseSettings = new Gio.Settings({schema_id: MOUSE_SCHEMA});
            this._leftHandedId = this._mouseSettings.connect('changed::left-handed', () => {
                if (!this._mouseSettings)
                    return;
                const leftHanded = this._mouseSettings.get_boolean('left-handed');
                this._bridge?.emitLeftHandedChanged(leftHanded);
            });
        } catch (e) {
            console.error(`[wgestures-shell] Failed to bind mouse left-handed settings: ${e}`);
            this._mouseSettings = null;
            this._leftHandedId = 0;
        }
    }
}

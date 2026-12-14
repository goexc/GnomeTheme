import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

export const BUS_NAME = 'org.wgestures.ShellBridge';
export const OBJECT_PATH = '/org/wgestures/ShellBridge';
export const INTERFACE_NAME = 'org.wgestures.ShellBridge';
export const BRIDGE_VERSION = '0.1.0';

export const SHELL_BRIDGE_XML = `
<node>
  <interface name="${INTERFACE_NAME}">
    <method name="Ping">
      <arg type="s" direction="out" name="version"/>
    </method>
    <method name="GetContextAtPointer">
      <arg type="s" direction="out" name="json"/>
    </method>
    <method name="GetFocusedContext">
      <arg type="s" direction="out" name="json"/>
    </method>
    <method name="GetMonitorInfo">
      <arg type="s" direction="out" name="json"/>
    </method>
    <method name="BeginTrail">
      <arg type="s" direction="in" name="options_json"/>
      <arg type="b" direction="out" name="ok"/>
    </method>
    <method name="SetTrailFeedback">
      <arg type="s" direction="in" name="feedback_json"/>
      <arg type="b" direction="out" name="ok"/>
    </method>
    <method name="EndTrail">
      <arg type="b" direction="in" name="fade_out"/>
      <arg type="b" direction="in" name="flash_accent"/>
      <arg type="b" direction="out" name="ok"/>
    </method>
    <method name="WindowAction">
      <arg type="u" direction="in" name="win_id"/>
      <arg type="s" direction="in" name="op"/>
      <arg type="b" direction="out" name="ok"/>
    </method>
    <method name="PickWindow">
      <arg type="s" direction="out" name="json"/>
    </method>
    <method name="GetClipboardText">
      <arg type="s" direction="out" name="text"/>
    </method>
    <method name="SetClipboardText">
      <arg type="s" direction="in" name="text"/>
      <arg type="b" direction="out" name="ok"/>
    </method>
    <method name="SetHotZoneConfig">
      <arg type="s" direction="in" name="config_json"/>
      <arg type="b" direction="out" name="ok"/>
    </method>
    <method name="SetTrayState">
      <arg type="b" direction="in" name="paused"/>
      <arg type="b" direction="in" name="visible"/>
      <arg type="s" direction="in" name="lang"/>
      <arg type="b" direction="out" name="ok"/>
    </method>

    <signal name="ActiveContextChanged">
      <arg type="s" name="json"/>
    </signal>
    <signal name="StrokeSample">
      <arg type="i" name="x"/>
      <arg type="i" name="y"/>
      <arg type="t" name="ts_ms"/>
    </signal>
    <signal name="HotCornerTriggered">
      <arg type="s" name="corner"/>
      <arg type="i" name="monitor_idx"/>
    </signal>
    <signal name="EdgeRubbed">
      <arg type="s" name="edge"/>
      <arg type="i" name="monitor_idx"/>
    </signal>
    <signal name="TrayAction">
      <arg type="s" name="action"/>
    </signal>
    <signal name="LeftHandedChanged">
      <arg type="b" name="left_handed"/>
    </signal>
  </interface>
</node>
`;

export class ShellBridgeService {
    constructor(handlers) {
        this._handlers = handlers;
        this._dbusImpl = null;
        this._ownerId = 0;
        this._destroyed = false;
    }

    enable() {
        if (this._dbusImpl)
            return;

        this._destroyed = false;
        this._dbusImpl = Gio.DBusExportedObject.wrapJSObject(SHELL_BRIDGE_XML, this);
        this._dbusImpl.export(Gio.DBus.session, OBJECT_PATH);

        this._ownerId = Gio.bus_own_name(
            Gio.BusType.SESSION,
            BUS_NAME,
            Gio.BusNameOwnerFlags.ALLOW_REPLACEMENT | Gio.BusNameOwnerFlags.REPLACE,
            null,
            null,
            null
        );
    }

    destroy() {
        this._destroyed = true;

        if (this._dbusImpl) {
            try {
                this._dbusImpl.unexport();
            } catch (e) {
                console.error(`[wgestures-shell] Failed to unexport D-Bus object: ${e}`);
            }
            this._dbusImpl = null;
        }

        if (this._ownerId) {
            try {
                Gio.bus_unown_name(this._ownerId);
            } catch (e) {
                console.error(`[wgestures-shell] Failed to unown bus name: ${e}`);
            }
            this._ownerId = 0;
        }

        this._handlers = null;
    }

    // --- D-Bus Methods (Contract 2.1) ---

    Ping() {
        return BRIDGE_VERSION;
    }

    GetContextAtPointer() {
        try {
            return this._handlers?.getContextAtPointer?.() ?? '{}';
        } catch (e) {
            console.error(`[wgestures-shell] GetContextAtPointer error: ${e}`);
            return '{}';
        }
    }

    GetFocusedContext() {
        try {
            return this._handlers?.getFocusedContext?.() ?? '{}';
        } catch (e) {
            console.error(`[wgestures-shell] GetFocusedContext error: ${e}`);
            return '{}';
        }
    }

    GetMonitorInfo() {
        try {
            return this._handlers?.getMonitorInfo?.() ?? '[]';
        } catch (e) {
            console.error(`[wgestures-shell] GetMonitorInfo error: ${e}`);
            return '[]';
        }
    }

    BeginTrail(optionsJson) {
        try {
            return Boolean(this._handlers?.beginTrail?.(optionsJson));
        } catch (e) {
            console.error(`[wgestures-shell] BeginTrail error: ${e}`);
            return false;
        }
    }

    SetTrailFeedback(feedbackJson) {
        try {
            return Boolean(this._handlers?.setTrailFeedback?.(feedbackJson));
        } catch (e) {
            console.error(`[wgestures-shell] SetTrailFeedback error: ${e}`);
            return false;
        }
    }

    EndTrail(fadeOut, flashAccent) {
        try {
            return Boolean(this._handlers?.endTrail?.(Boolean(fadeOut), Boolean(flashAccent)));
        } catch (e) {
            console.error(`[wgestures-shell] EndTrail error: ${e}`);
            return false;
        }
    }

    WindowAction(winId, op) {
        try {
            return Boolean(this._handlers?.windowAction?.(Number(winId), String(op ?? '')));
        } catch (e) {
            console.error(`[wgestures-shell] WindowAction error: ${e}`);
            return false;
        }
    }

    async PickWindowAsync(_params, invocation) {
        try {
            const json = this._handlers?.pickWindow
                ? await this._handlers.pickWindow()
                : '{"cancelled":true}';
            invocation.return_value(new GLib.Variant('(s)', [String(json ?? '{"cancelled":true}')]));
        } catch (e) {
            console.error(`[wgestures-shell] PickWindow error: ${e}`);
            invocation.return_value(new GLib.Variant('(s)', ['{"cancelled":true}']));
        }
    }

    async GetClipboardTextAsync(_params, invocation) {
        try {
            const text = this._handlers?.getClipboardText
                ? await this._handlers.getClipboardText()
                : '';
            invocation.return_value(new GLib.Variant('(s)', [String(text ?? '')]));
        } catch (e) {
            console.error(`[wgestures-shell] GetClipboardText error: ${e}`);
            invocation.return_value(new GLib.Variant('(s)', ['']));
        }
    }

    SetClipboardText(text) {
        try {
            return Boolean(this._handlers?.setClipboardText?.(String(text ?? '')));
        } catch (e) {
            console.error(`[wgestures-shell] SetClipboardText error: ${e}`);
            return false;
        }
    }

    SetHotZoneConfig(configJson) {
        try {
            return Boolean(this._handlers?.setHotZoneConfig?.(configJson));
        } catch (e) {
            console.error(`[wgestures-shell] SetHotZoneConfig error: ${e}`);
            return false;
        }
    }

    SetTrayState(paused, visible, lang) {
        try {
            return Boolean(
                this._handlers?.setTrayState?.(Boolean(paused), Boolean(visible), String(lang ?? 'zh-CN'))
            );
        } catch (e) {
            console.error(`[wgestures-shell] SetTrayState error: ${e}`);
            return false;
        }
    }

    // --- D-Bus Signal Emitters (Contract 2.2) ---

    _emitSignal(name, variant) {
        if (this._destroyed || !this._dbusImpl)
            return;
        try {
            this._dbusImpl.emit_signal(name, variant);
        } catch (e) {
            console.error(`[wgestures-shell] Failed to emit signal ${name}: ${e}`);
        }
    }

    emitActiveContextChanged(json) {
        this._emitSignal('ActiveContextChanged', new GLib.Variant('(s)', [String(json)]));
    }

    emitStrokeSample(x, y, tsMs) {
        const ix = Math.round(Number(x) || 0);
        const iy = Math.round(Number(y) || 0);
        const tMs = Math.max(0, Math.floor(Number(tsMs) || 0));
        this._emitSignal('StrokeSample', new GLib.Variant('(iit)', [ix, iy, tMs]));
    }

    emitHotCornerTriggered(corner, monitorIdx) {
        this._emitSignal(
            'HotCornerTriggered',
            new GLib.Variant('(si)', [String(corner), Math.floor(Number(monitorIdx) || 0)])
        );
    }

    emitEdgeRubbed(edge, monitorIdx) {
        this._emitSignal(
            'EdgeRubbed',
            new GLib.Variant('(si)', [String(edge), Math.floor(Number(monitorIdx) || 0)])
        );
    }

    emitTrayAction(action) {
        this._emitSignal('TrayAction', new GLib.Variant('(s)', [String(action)]));
    }

    emitLeftHandedChanged(leftHanded) {
        this._emitSignal('LeftHandedChanged', new GLib.Variant('(b)', [Boolean(leftHanded)]));
    }
}

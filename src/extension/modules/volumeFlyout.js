// Aero7 Glass - Native Windows 7 Frosted Glass Volume Flyout & Per-App Volume Mixer
// Targets GNOME Shell 47-49 (Clutter-17 / Cogl-17 / Mutter 49 / Wayland)
// Async PipeWire (wpctl) + PulseAudio (pactl) backend with graceful degradation
// and non-blocking Aero7-Sounds (canberra-gtk-play) volume change feedback.

import Cairo from 'gi://cairo';
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import { getMonitorMetrics } from './displayMetrics.js';
import { getThemeLang, t } from './i18n.js';
import {
    connectMonitorsChangedAutoClose,
    connectStageEscapeDismiss,
    createFlyoutGlassBackdrop,
    createFlyoutOverlay,
    positionFlyoutPopup,
    resolveFlyoutMonitor,
    updateFlyoutGlassBackdrop,
} from './shared/glassFlyoutBase.js';
import {
    DEFAULT_CMD_TIMEOUT_MS,
    ProcessTracker,
    runAsyncCommand,
} from './shared/processUtils.js';

const POLL_INTERVAL_MS = 1500;
const DRAG_THROTTLE_MS = 45;
const SCROLL_STEP = 5;
const SOUND_DEBOUNCE_MS = 160;
const CMD_TIMEOUT_MS = DEFAULT_CMD_TIMEOUT_MS;

function clampPct(value) {
    const n = Math.round(Number(value));
    if (!Number.isFinite(n))
        return 0;
    return Math.max(0, Math.min(100, n));
}

/**
 * Native event-driven Gvc.MixerControl audio controller with graceful async
 * PipeWire (wpctl) + PulseAudio (pactl) fallback when libgvc is unavailable.
 */
class AudioController {
    constructor(onExternalChange = null) {
        this._onExternalChange = onExternalChange;
        this._wpctlPath = null;
        this._pactlPath = null;
        this._canberraPath = null;
        this._probed = false;
        this._lastFeedbackUs = 0;

        // Native GNOME Shell Gvc.MixerControl state
        this._gvcMod = null;
        this._gvcControl = null;
        this._gvcReady = false;
        this._gvcInitStarted = false;
        this._gvcControlSignals = [];
        this._gvcSink = null;
        this._gvcSinkSignals = [];
        this._gvcStreamSignals = new Map(); // streamId -> { stream, ids }
        this._destroyed = false;
    }

    isGvcReady() {
        return Boolean(this._gvcReady && this._gvcControl && !this._destroyed);
    }

    initGvc() {
        if (this._gvcInitStarted || this._destroyed)
            return;
        this._gvcInitStarted = true;
        import('gi://Gvc').then((mod) => {
            if (this._destroyed)
                return;
            const Gvc = mod?.default || mod;
            if (!Gvc || typeof Gvc.MixerControl !== 'function')
                return;
            this._gvcMod = Gvc;
            const control = new Gvc.MixerControl({ name: 'Aero7 Glass Volume Control' });
            this._gvcControl = control;

            const sub = (sig, fn) => {
                try {
                    const id = control.connect(sig, fn);
                    if (id)
                        this._gvcControlSignals.push([control, id]);
                } catch (_e) {
                    // Ignore minor signal differences
                }
            };

            sub('state-changed', (_c, newState) => {
                const readyState = Gvc.MixerControlState?.READY ?? 1;
                this._gvcReady = newState === readyState;
                if (this._gvcReady) {
                    this._bindGvcDefaultSink();
                    this._bindAllGvcSinkInputs();
                    this._notifyExternalChange();
                } else {
                    this._unbindGvcDefaultSink();
                    this._unbindAllGvcSinkInputs();
                }
            });

            sub('default-sink-changed', () => {
                this._bindGvcDefaultSink();
                this._notifyExternalChange();
            });

            sub('stream-added', (_c, id) => {
                this._bindGvcStreamById(id);
                this._notifyExternalChange();
            });

            sub('stream-removed', (_c, id) => {
                this._unbindGvcStreamById(id);
                this._notifyExternalChange();
            });

            control.open();
            const readyState = Gvc.MixerControlState?.READY ?? 1;
            if (typeof control.get_state === 'function' && control.get_state() === readyState) {
                this._gvcReady = true;
                this._bindGvcDefaultSink();
                this._bindAllGvcSinkInputs();
                this._notifyExternalChange();
            }
        }).catch(() => {
            this._gvcReady = false;
        });
    }

    _notifyExternalChange() {
        if (!this._destroyed && this._onExternalChange)
            this._onExternalChange();
    }

    _unbindGvcDefaultSink() {
        if (this._gvcSink) {
            for (const id of this._gvcSinkSignals) {
                try { this._gvcSink.disconnect(id); } catch (_e) { /* ignore */ }
            }
        }
        this._gvcSinkSignals = [];
        this._gvcSink = null;
    }

    _bindGvcDefaultSink() {
        this._unbindGvcDefaultSink();
        if (!this._gvcControl || this._destroyed)
            return;
        let sink = null;
        try {
            sink = this._gvcControl.get_default_sink();
        } catch (_e) {
            sink = null;
        }
        if (!sink)
            return;
        this._gvcSink = sink;
        for (const sig of ['notify::volume', 'notify::is-muted', 'notify::description']) {
            try {
                const id = sink.connect(sig, () => this._notifyExternalChange());
                if (id)
                    this._gvcSinkSignals.push(id);
            } catch (_e) { /* ignore */ }
        }
    }

    _unbindGvcStreamById(id) {
        const key = String(id);
        const rec = this._gvcStreamSignals.get(key);
        if (!rec)
            return;
        this._gvcStreamSignals.delete(key);
        for (const sid of rec.ids) {
            try { rec.stream.disconnect(sid); } catch (_e) { /* ignore */ }
        }
    }

    _unbindAllGvcSinkInputs() {
        for (const key of [...this._gvcStreamSignals.keys()])
            this._unbindGvcStreamById(key);
        this._gvcStreamSignals.clear();
    }

    _bindGvcStream(stream) {
        if (!stream || this._destroyed)
            return;
        const Gvc = this._gvcMod;
        if (Gvc?.MixerSinkInput && !(stream instanceof Gvc.MixerSinkInput))
            return;
        if (stream.is_event_stream)
            return;
        const key = String(stream.id);
        if (this._gvcStreamSignals.has(key))
            return;
        const ids = [];
        for (const sig of ['notify::volume', 'notify::is-muted', 'notify::name']) {
            try {
                const sid = stream.connect(sig, () => this._notifyExternalChange());
                if (sid)
                    ids.push(sid);
            } catch (_e) { /* ignore */ }
        }
        this._gvcStreamSignals.set(key, { stream, ids });
    }

    _bindGvcStreamById(id) {
        if (!this._gvcControl || this._destroyed)
            return;
        try {
            const stream = this._gvcControl.lookup_stream_id(id);
            if (stream)
                this._bindGvcStream(stream);
        } catch (_e) { /* ignore */ }
    }

    _bindAllGvcSinkInputs() {
        this._unbindAllGvcSinkInputs();
        if (!this._gvcControl || this._destroyed)
            return;
        try {
            const inputs = this._gvcControl.get_sink_inputs() || [];
            for (const s of inputs)
                this._bindGvcStream(s);
        } catch (_e) { /* ignore */ }
    }

    getGvcMasterState() {
        if (!this.isGvcReady())
            return null;
        let sink = null;
        try {
            sink = this._gvcControl.get_default_sink();
        } catch (_e) {
            sink = null;
        }
        if (!sink) {
            return {
                available: false,
                backend: 'gvc',
                volume: 0,
                muted: false,
                deviceName: null,
            };
        }
        const maxNorm = Math.max(1, this._gvcControl.get_vol_max_norm() || 65536);
        const volume = clampPct(Math.round(((sink.volume || 0) / maxNorm) * 100));
        const muted = Boolean(sink.is_muted);
        const deviceName = (sink.description || sink.name || '').trim() || null;
        return {
            available: true,
            backend: 'gvc',
            volume,
            muted,
            deviceName,
        };
    }

    listGvcAppStreams() {
        if (!this.isGvcReady())
            return null;
        const maxNorm = Math.max(1, this._gvcControl.get_vol_max_norm() || 65536);
        let inputs = [];
        try {
            inputs = this._gvcControl.get_sink_inputs() || [];
        } catch (_e) {
            inputs = [];
        }
        const out = [];
        for (const s of inputs) {
            if (!s || s.is_event_stream)
                continue;
            const name = (s.name || s.description || '').trim();
            if (!name || /canberra|libcanberra|gnome-shell/i.test(name))
                continue;
            out.push({
                id: String(s.id),
                backend: 'gvc',
                name,
                iconName: (s.icon_name || '').trim(),
                binary: (s.application_id || '').trim(),
                volume: clampPct(Math.round(((s.volume || 0) / maxNorm) * 100)),
                muted: Boolean(s.is_muted),
                gvcStream: s,
            });
        }
        return out;
    }

    destroy() {
        this._destroyed = true;
        this._gvcReady = false;
        this._onExternalChange = null;
        this._unbindGvcDefaultSink();
        this._unbindAllGvcSinkInputs();
        for (const [obj, id] of this._gvcControlSignals) {
            try { obj.disconnect(id); } catch (_e) { /* ignore */ }
        }
        this._gvcControlSignals = [];
        if (this._gvcControl) {
            try { this._gvcControl.close(); } catch (_e) { /* ignore */ }
            this._gvcControl = null;
        }
        this._gvcMod = null;
    }

    _probe() {
        if (this._probed)
            return;
        this._probed = true;
        try { this._wpctlPath = GLib.find_program_in_path('wpctl'); } catch (_e) { this._wpctlPath = null; }
        try { this._pactlPath = GLib.find_program_in_path('pactl'); } catch (_e) { this._pactlPath = null; }
        try { this._canberraPath = GLib.find_program_in_path('canberra-gtk-play'); } catch (_e) { this._canberraPath = null; }
    }

    async getMasterState(procTracker) {
        const gvcMaster = this.getGvcMasterState();
        if (gvcMaster !== null)
            return gvcMaster;

        this._probe();
        const queryOpts = { tracker: procTracker, timeoutMs: CMD_TIMEOUT_MS };

        // 1. Prefer native PipeWire WirePlumber CLI (wpctl)
        if (this._wpctlPath) {
            const [volRes, inspectRes] = await Promise.all([
                runAsyncCommand([this._wpctlPath, 'get-volume', '@DEFAULT_AUDIO_SINK@'], queryOpts),
                runAsyncCommand([this._wpctlPath, 'inspect', '@DEFAULT_AUDIO_SINK@'], queryOpts),
            ]);
            if (volRes.ok) {
                const parsed = this._parseWpctlVolume(volRes.stdout);
                if (parsed) {
                    const deviceName = inspectRes.ok ? this._parseWpctlDeviceName(inspectRes.stdout) : null;
                    return {
                        available: true,
                        backend: 'wpctl',
                        volume: parsed.volume,
                        muted: parsed.muted,
                        deviceName,
                    };
                }
            }
        }

        // 2. Fallback to PulseAudio / pipewire-pulse CLI (pactl)
        if (this._pactlPath) {
            const [volRes, muteRes, sinkNameRes, sinksRes] = await Promise.all([
                runAsyncCommand([this._pactlPath, 'get-sink-volume', '@DEFAULT_SINK@'], queryOpts),
                runAsyncCommand([this._pactlPath, 'get-sink-mute', '@DEFAULT_SINK@'], queryOpts),
                runAsyncCommand([this._pactlPath, 'get-default-sink'], queryOpts),
                runAsyncCommand([this._pactlPath, 'list', 'sinks'], queryOpts),
            ]);
            if (volRes.ok) {
                const mVol = volRes.stdout.match(/(\d+)%/);
                const volume = mVol ? clampPct(parseInt(mVol[1], 10)) : 50;
                const muted = muteRes.ok && /Mute:\s*yes\b/i.test(muteRes.stdout);
                const defaultSink = sinkNameRes.ok ? sinkNameRes.stdout.trim() : '';
                const deviceName = sinksRes.ok ? this._parsePactlSinkDesc(sinksRes.stdout, defaultSink) : null;
                return {
                    available: true,
                    backend: 'pactl',
                    volume,
                    muted,
                    deviceName,
                };
            }
        }

        return {
            available: false,
            backend: null,
            volume: 0,
            muted: false,
            deviceName: null,
        };
    }

    async setMasterVolume(procTracker, pct) {
        const clamped = clampPct(pct);
        if (this.isGvcReady()) {
            try {
                const sink = this._gvcControl.get_default_sink();
                if (sink) {
                    const maxNorm = Math.max(1, this._gvcControl.get_vol_max_norm() || 65536);
                    sink.volume = Math.round((clamped / 100) * maxNorm);
                    sink.push_volume();
                    return true;
                }
            } catch (_e) {
                // Fall back to CLI below
            }
        }
        this._probe();
        const mutateOpts = { tracker: procTracker, timeoutMs: CMD_TIMEOUT_MS, cancelable: false, preserveOnClose: true };
        if (this._wpctlPath) {
            const scalar = (clamped / 100).toFixed(2);
            const res = await runAsyncCommand(
                [this._wpctlPath, 'set-volume', '-l', '1.0', '@DEFAULT_AUDIO_SINK@', scalar],
                mutateOpts
            );
            if (res.ok)
                return true;
        }
        if (this._pactlPath) {
            const res = await runAsyncCommand(
                [this._pactlPath, 'set-sink-volume', '@DEFAULT_SINK@', `${clamped}%`],
                mutateOpts
            );
            return res.ok;
        }
        return false;
    }

    async setMasterMute(procTracker, muted) {
        if (this.isGvcReady()) {
            try {
                const sink = this._gvcControl.get_default_sink();
                if (sink) {
                    sink.change_is_muted(Boolean(muted));
                    return true;
                }
            } catch (_e) {
                // Fall back to CLI below
            }
        }
        this._probe();
        const flag = muted ? '1' : '0';
        const mutateOpts = { tracker: procTracker, timeoutMs: CMD_TIMEOUT_MS, cancelable: false, preserveOnClose: true };
        if (this._wpctlPath) {
            const res = await runAsyncCommand(
                [this._wpctlPath, 'set-mute', '@DEFAULT_AUDIO_SINK@', flag],
                mutateOpts
            );
            if (res.ok)
                return true;
        }
        if (this._pactlPath) {
            const res = await runAsyncCommand(
                [this._pactlPath, 'set-sink-mute', '@DEFAULT_SINK@', flag],
                mutateOpts
            );
            return res.ok;
        }
        return false;
    }

    async listAppStreams(procTracker) {
        const gvcStreams = this.listGvcAppStreams();
        if (gvcStreams !== null)
            return gvcStreams;

        this._probe();
        const queryOpts = { tracker: procTracker, timeoutMs: CMD_TIMEOUT_MS };

        // 1. Primary: pactl list sink-inputs (richest per-app metadata: name, binary, icon, volume, mute)
        if (this._pactlPath) {
            const res = await runAsyncCommand([this._pactlPath, 'list', 'sink-inputs'], queryOpts);
            if (res.ok)
                return this._parsePactlSinkInputs(res.stdout);
        }

        // 2. Fallback: wpctl status Streams section + per-stream wpctl get-volume
        if (this._wpctlPath) {
            const statusRes = await runAsyncCommand([this._wpctlPath, 'status'], queryOpts);
            if (statusRes.ok) {
                const rawStreams = this._parseWpctlStreamIds(statusRes.stdout);
                const detailed = await Promise.all(rawStreams.map(async (item) => {
                    const volRes = await runAsyncCommand([this._wpctlPath, 'get-volume', item.id], queryOpts);
                    const parsed = volRes.ok ? this._parseWpctlVolume(volRes.stdout) : null;
                    if (!parsed)
                        return null;
                    return {
                        id: item.id,
                        backend: 'wpctl',
                        name: item.name,
                        iconName: '',
                        binary: '',
                        volume: parsed.volume,
                        muted: parsed.muted,
                    };
                }));
                return detailed.filter(Boolean);
            }
        }

        return [];
    }

    async setAppVolume(procTracker, stream, pct) {
        const clamped = clampPct(pct);
        if (stream.backend === 'gvc' && stream.gvcStream && this.isGvcReady()) {
            try {
                const maxNorm = Math.max(1, this._gvcControl.get_vol_max_norm() || 65536);
                stream.gvcStream.volume = Math.round((clamped / 100) * maxNorm);
                stream.gvcStream.push_volume();
                return true;
            } catch (_e) {
                return false;
            }
        }
        this._probe();
        const mutateOpts = { tracker: procTracker, timeoutMs: CMD_TIMEOUT_MS, cancelable: false, preserveOnClose: true };
        if (stream.backend === 'pactl' && this._pactlPath) {
            const res = await runAsyncCommand(
                [this._pactlPath, 'set-sink-input-volume', String(stream.id), `${clamped}%`],
                mutateOpts
            );
            return res.ok;
        }
        if (stream.backend === 'wpctl' && this._wpctlPath) {
            const scalar = (clamped / 100).toFixed(2);
            const res = await runAsyncCommand(
                [this._wpctlPath, 'set-volume', '-l', '1.0', String(stream.id), scalar],
                mutateOpts
            );
            return res.ok;
        }
        return false;
    }

    async setAppMute(procTracker, stream, muted) {
        if (stream.backend === 'gvc' && stream.gvcStream && this.isGvcReady()) {
            try {
                stream.gvcStream.change_is_muted(Boolean(muted));
                return true;
            } catch (_e) {
                return false;
            }
        }
        this._probe();
        const flag = muted ? '1' : '0';
        const mutateOpts = { tracker: procTracker, timeoutMs: CMD_TIMEOUT_MS, cancelable: false, preserveOnClose: true };
        if (stream.backend === 'pactl' && this._pactlPath) {
            const res = await runAsyncCommand(
                [this._pactlPath, 'set-sink-input-mute', String(stream.id), flag],
                mutateOpts
            );
            return res.ok;
        }
        if (stream.backend === 'wpctl' && this._wpctlPath) {
            const res = await runAsyncCommand(
                [this._wpctlPath, 'set-mute', String(stream.id), flag],
                mutateOpts
            );
            return res.ok;
        }
        return false;
    }

    playVolumeFeedback() {
        this._probe();
        if (!this._canberraPath)
            return;

        const nowUs = GLib.get_monotonic_time();
        if (nowUs - this._lastFeedbackUs < SOUND_DEBOUNCE_MS * 1000)
            return;
        this._lastFeedbackUs = nowUs;

        try {
            const proc = Gio.Subprocess.new(
                [this._canberraPath, '-i', 'audio-volume-change'],
                Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE
            );
            // Reap asynchronously so no zombie process ever lingers
            proc.wait_async(null, (p, res) => {
                try { p.wait_finish(res); } catch (_e) { /* ignore */ }
            });
        } catch (_e) {
            // Silently degrade when libcanberra / audio theme is unavailable
        }
    }

    _parseWpctlVolume(stdout) {
        const m = stdout.match(/Volume:\s*([0-9]+(?:\.[0-9]+)?)/i);
        if (!m)
            return null;
        const raw = parseFloat(m[1]);
        if (!Number.isFinite(raw))
            return null;
        const muted = /\[MUTED\]/i.test(stdout);
        return {
            volume: clampPct(raw * 100),
            muted,
        };
    }

    _parseWpctlDeviceName(stdout) {
        const keys = ['node.description', 'device.description', 'node.nick', 'media.name'];
        for (const key of keys) {
            const rx = new RegExp(`\\b${key.replace('.', '\\.')}\\s*=\\s*"([^"]+)"`);
            const m = stdout.match(rx);
            if (m && m[1].trim())
                return m[1].trim();
        }
        return null;
    }

    _parsePactlSinkDesc(stdout, defaultSinkName) {
        const blocks = stdout.split(/(?=^Sink #\d+)/m);
        for (const blk of blocks) {
            const nameMatch = blk.match(/^\s*Name:\s*(.+)$/m);
            const descMatch = blk.match(/^\s*Description:\s*(.+)$/m);
            if (!descMatch)
                continue;
            if (!defaultSinkName || (nameMatch && nameMatch[1].trim() === defaultSinkName))
                return descMatch[1].trim();
        }
        const firstDesc = stdout.match(/^\s*Description:\s*(.+)$/m);
        return firstDesc ? firstDesc[1].trim() : null;
    }

    _parsePactlSinkInputs(stdout) {
        const results = [];
        const blocks = stdout.split(/(?=^Sink Input #\d+)/m);
        for (const blk of blocks) {
            const idMatch = blk.match(/^Sink Input #(\d+)/m);
            if (!idMatch)
                continue;
            const roleMatch = blk.match(/media\.role\s*=\s*"([^"]*)"/);
            const appMatch = blk.match(/application\.name\s*=\s*"([^"]*)"/);
            const mediaMatch = blk.match(/media\.name\s*=\s*"([^"]*)"/);
            const iconMatch = blk.match(/application\.icon_name\s*=\s*"([^"]*)"/);
            const binMatch = blk.match(/application\.process\.binary\s*=\s*"([^"]*)"/);

            const role = (roleMatch?.[1] || '').toLowerCase();
            const rawApp = (appMatch?.[1] || '').trim();
            const rawBin = (binMatch?.[1] || '').trim();
            const rawMedia = (mediaMatch?.[1] || '').trim();

            // Skip transient system feedback chimes (e.g. canberra-gtk-play volume ding itself)
            if (role === 'event' || /canberra/i.test(rawApp) || /canberra/i.test(rawBin))
                continue;

            const volLineMatch = blk.match(/^\s*Volume:\s*(.+)$/m);
            const pctMatch = volLineMatch ? volLineMatch[1].match(/(\d+)%/) : null;
            const volume = pctMatch ? clampPct(parseInt(pctMatch[1], 10)) : 100;
            const muted = /^\s*Mute:\s*yes\b/im.test(blk);

            const name = rawApp || rawMedia || rawBin || `#${idMatch[1]}`;
            results.push({
                id: idMatch[1],
                backend: 'pactl',
                name,
                iconName: (iconMatch?.[1] || '').trim(),
                binary: rawBin,
                volume,
                muted,
            });
        }
        return results;
    }

    _parseWpctlStreamIds(stdout) {
        const streams = [];
        let inAudio = false;
        let inStreams = false;
        for (const line of stdout.split('\n')) {
            if (/^Audio\s*$/i.test(line.trim())) {
                inAudio = true;
                inStreams = false;
                continue;
            }
            if (/^(Video|Settings)\s*$/i.test(line.trim())) {
                inAudio = false;
                inStreams = false;
                continue;
            }
            if (!inAudio)
                continue;
            if (/Streams:\s*$/.test(line)) {
                inStreams = true;
                continue;
            }
            if (inStreams) {
                if (/^[│├└─\s]*(?:Sinks|Sources|Filters|Clients|Devices|Endpoints|Streams):\s*$/.test(line)
                    && !/Streams:\s*$/.test(line)) {
                    inStreams = false;
                    continue;
                }
                const m = line.match(/^[│\s]+(\d+)\.\s+(.+?)\s*$/);
                if (m) {
                    const name = m[2].trim();
                    if (
                        name
                        && !name.includes('>')
                        && !name.includes('<')
                        && !/^(?:output|input|monitor)_/i.test(name)
                        && !/canberra/i.test(name)
                    ) {
                        streams.push({ id: m[1], name });
                    }
                }
            }
        }
        return streams;
    }
}

/**
 * Authentic Windows 7 Vertical Cairo Volume Trackbar Slider
 * Features right-side tick marks, recessed track, glossy Aero blue fill,
 * beveled silver/blue draggable thumb, mouse wheel support, and leak-free stage capture.
 */
class AeroVerticalSlider {
    constructor({
        value = 50,
        muted = false,
        disabled = false,
        width = 44,
        height = 154,
        onChange = null,
        onCommit = null,
    }) {
        this._value = clampPct(value);
        this._muted = Boolean(muted);
        this._disabled = Boolean(disabled);
        this._width = width;
        this._height = height;
        this._onChange = onChange;
        this._onCommit = onCommit;

        this._hover = false;
        this._dragging = false;
        this._destroyed = false;
        this._stageCaptureId = 0;
        this._throttleTimerId = 0;
        this._pendingThrottleVal = null;
        this._scrollCommitTimerId = 0;

        this.actor = new St.DrawingArea({
            style_class: 'aero7-vol-slider-canvas',
            width,
            height,
            reactive: true,
            track_hover: true,
            x_align: Clutter.ActorAlign.CENTER,
        });

        this.actor.connect('repaint', (area) => this._paint(area));
        this.actor.connect('enter-event', () => {
            this._hover = true;
            this._queueRepaint();
            return Clutter.EVENT_PROPAGATE;
        });
        this.actor.connect('leave-event', () => {
            this._hover = false;
            this._queueRepaint();
            return Clutter.EVENT_PROPAGATE;
        });
        this.actor.connect('button-press-event', (_actor, event) => {
            if (this._disabled || event.get_button() !== 1)
                return Clutter.EVENT_PROPAGATE;
            const [, stageY] = event.get_coords();
            this._startDrag(stageY);
            return Clutter.EVENT_STOP;
        });
        this.actor.connect('scroll-event', (_actor, event) => this._onScroll(event));
        this.actor.connect('destroy', () => this.cleanup());
    }

    get isDragging() {
        return this._dragging;
    }

    get value() {
        return this._value;
    }

    setState({ value, muted, disabled }) {
        let changed = false;
        if (value !== undefined && !this._dragging) {
            const clamped = clampPct(value);
            if (clamped !== this._value) {
                this._value = clamped;
                changed = true;
            }
        }
        if (muted !== undefined && Boolean(muted) !== this._muted) {
            this._muted = Boolean(muted);
            changed = true;
        }
        if (disabled !== undefined && Boolean(disabled) !== this._disabled) {
            this._disabled = Boolean(disabled);
            changed = true;
        }
        if (changed)
            this._queueRepaint();
    }

    _queueRepaint() {
        if (!this._destroyed && this.actor)
            this.actor.queue_repaint();
    }

    _valueFromStageY(stageY) {
        const [, ay] = this.actor.get_transformed_position();
        const padTop = 12;
        const padBottom = 12;
        const trackLen = Math.max(1, this._height - padTop - padBottom);
        const relY = stageY - ay - padTop;
        const frac = 1.0 - Math.max(0.0, Math.min(1.0, relY / trackLen));
        return clampPct(frac * 100);
    }

    _emitThrottledChange(val) {
        if (!this._onChange)
            return;
        this._pendingThrottleVal = val;
        if (this._throttleTimerId)
            return;
        this._onChange(val);
        this._pendingThrottleVal = null;
        this._throttleTimerId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, DRAG_THROTTLE_MS, () => {
            this._throttleTimerId = 0;
            if (!this._destroyed && this._pendingThrottleVal !== null && this._onChange) {
                const next = this._pendingThrottleVal;
                this._pendingThrottleVal = null;
                this._onChange(next);
            }
            return GLib.SOURCE_REMOVE;
        });
    }

    _startDrag(stageY) {
        this._stopDrag(false);
        this._dragging = true;
        const val = this._valueFromStageY(stageY);
        this._value = val;
        this._queueRepaint();
        this._emitThrottledChange(val);

        this._stageCaptureId = global.stage.connect('captured-event', (_stage, ev) => {
            if (this._destroyed || !this._dragging) {
                this._stopDrag(false);
                return Clutter.EVENT_PROPAGATE;
            }
            const evType = ev.type();
            if (evType === Clutter.EventType.MOTION) {
                const [, sy] = ev.get_coords();
                const next = this._valueFromStageY(sy);
                if (next !== this._value) {
                    this._value = next;
                    this._queueRepaint();
                    this._emitThrottledChange(next);
                }
                return Clutter.EVENT_STOP;
            }
            if (evType === Clutter.EventType.BUTTON_RELEASE) {
                const [, sy] = ev.get_coords();
                this._value = this._valueFromStageY(sy);
                this._stopDrag(true);
                return Clutter.EVENT_STOP;
            }
            if (evType === Clutter.EventType.KEY_PRESS && ev.get_key_symbol() === Clutter.KEY_Escape) {
                this._stopDrag(false);
                return Clutter.EVENT_PROPAGATE;
            }
            return Clutter.EVENT_PROPAGATE;
        });
    }

    _stopDrag(commit) {
        if (this._stageCaptureId) {
            try { global.stage.disconnect(this._stageCaptureId); } catch (_e) { /* ignore */ }
            this._stageCaptureId = 0;
        }
        const wasDragging = this._dragging;
        this._dragging = false;
        this._queueRepaint();
        if (commit && wasDragging && !this._destroyed && this._onCommit)
            this._onCommit(this._value);
    }

    _onScroll(event) {
        if (this._disabled)
            return Clutter.EVENT_PROPAGATE;
        const dir = event.get_scroll_direction();
        let delta = 0;
        if (dir === Clutter.ScrollDirection.UP) {
            delta = SCROLL_STEP;
        } else if (dir === Clutter.ScrollDirection.DOWN) {
            delta = -SCROLL_STEP;
        } else if (dir === Clutter.ScrollDirection.SMOOTH) {
            const [, dy] = event.get_scroll_delta();
            if (Math.abs(dy) > 0.01)
                delta = dy < 0 ? SCROLL_STEP : -SCROLL_STEP;
        }
        if (delta === 0)
            return Clutter.EVENT_PROPAGATE;

        const next = clampPct(this._value + delta);
        if (next !== this._value) {
            this._value = next;
            this._queueRepaint();
            this._emitThrottledChange(next);
        }
        if (this._scrollCommitTimerId) {
            GLib.Source.remove(this._scrollCommitTimerId);
            this._scrollCommitTimerId = 0;
        }
        this._scrollCommitTimerId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 180, () => {
            this._scrollCommitTimerId = 0;
            if (!this._destroyed && this._onCommit)
                this._onCommit(this._value);
            return GLib.SOURCE_REMOVE;
        });
        return Clutter.EVENT_STOP;
    }

    _roundedRect(cr, x, y, w, h, r) {
        const rr = Math.min(r, w / 2, h / 2);
        cr.newSubPath();
        cr.arc(x + w - rr, y + rr, rr, -Math.PI / 2, 0);
        cr.arc(x + w - rr, y + h - rr, rr, 0, Math.PI / 2);
        cr.arc(x + rr, y + h - rr, rr, Math.PI / 2, Math.PI);
        cr.arc(x + rr, y + rr, rr, Math.PI, 3 * Math.PI / 2);
        cr.closePath();
    }

    _paint(area) {
        const cr = area.get_context();
        const [w, h] = area.get_surface_size();
        cr.setOperator(Cairo.Operator.CLEAR);
        cr.paint();
        cr.setOperator(Cairo.Operator.OVER);

        const padTop = 12;
        const padBottom = 12;
        const trackH = Math.max(20, h - padTop - padBottom);
        const trackX = Math.floor(w * 0.42) - 2;
        const trackW = 5;

        // 1. Classic Windows 7 msctls_trackbar32 right-side tick marks (0%..100%)
        cr.setLineWidth(1.0);
        const tickX = trackX + trackW + 9;
        for (let i = 0; i <= 10; i++) {
            const ty = Math.round(padTop + (trackH * i) / 10) + 0.5;
            const major = i === 0 || i === 5 || i === 10;
            cr.setSourceRGBA(0.48, 0.56, 0.65, major ? 0.85 : 0.52);
            cr.moveTo(tickX, ty);
            cr.lineTo(tickX + (major ? 5 : 3), ty);
            cr.stroke();
        }

        // 2. Recessed vertical groove
        this._roundedRect(cr, trackX, padTop, trackW, trackH, 2.5);
        const grooveBg = new Cairo.LinearGradient(trackX, 0, trackX + trackW, 0);
        grooveBg.addColorStopRGB(0, 0.82, 0.86, 0.90);
        grooveBg.addColorStopRGB(1, 0.93, 0.95, 0.97);
        cr.setSource(grooveBg);
        cr.fillPreserve();
        cr.setSourceRGBA(0.56, 0.63, 0.71, 0.92);
        cr.setLineWidth(1.0);
        cr.stroke();

        // 3. Active vertical level fill (bottom -> thumb center)
        const frac = this._value / 100.0;
        const thumbY = padTop + (1.0 - frac) * trackH;
        const fillH = Math.max(0, (padTop + trackH) - thumbY);
        if (fillH > 1) {
            this._roundedRect(cr, trackX + 0.5, thumbY, trackW - 1, fillH, 2.0);
            const fillGrad = new Cairo.LinearGradient(trackX, thumbY, trackX + trackW, thumbY);
            if (this._disabled || this._muted) {
                fillGrad.addColorStopRGB(0, 0.62, 0.67, 0.72);
                fillGrad.addColorStopRGB(1, 0.75, 0.79, 0.84);
            } else {
                fillGrad.addColorStopRGB(0, 0.14, 0.54, 0.86);
                fillGrad.addColorStopRGB(0.55, 0.28, 0.72, 0.97);
                fillGrad.addColorStopRGB(1, 0.16, 0.58, 0.88);
            }
            cr.setSource(fillGrad);
            cr.fill();
        }

        // 4. Classic Windows 7 glossy metallic-glass thumb handle
        const thumbW = 21;
        const thumbH = 11;
        const thumbX = trackX + (trackW - thumbW) / 2;
        const ty = thumbY - thumbH / 2;

        // Soft drop shadow
        this._roundedRect(cr, thumbX, ty + 1, thumbW, thumbH, 2.5);
        cr.setSourceRGBA(0.05, 0.14, 0.26, 0.18);
        cr.fill();

        this._roundedRect(cr, thumbX + 0.5, ty + 0.5, thumbW - 1, thumbH - 1, 2.5);
        const tGrad = new Cairo.LinearGradient(0, ty, 0, ty + thumbH);
        if (this._disabled) {
            tGrad.addColorStopRGB(0, 0.92, 0.93, 0.95);
            tGrad.addColorStopRGB(1, 0.82, 0.84, 0.87);
        } else if (this._dragging) {
            tGrad.addColorStopRGB(0, 0.86, 0.95, 1.0);
            tGrad.addColorStopRGB(0.48, 0.62, 0.85, 0.98);
            tGrad.addColorStopRGB(0.52, 0.44, 0.75, 0.95);
            tGrad.addColorStopRGB(1, 0.60, 0.84, 0.97);
        } else if (this._hover) {
            tGrad.addColorStopRGB(0, 0.93, 0.98, 1.0);
            tGrad.addColorStopRGB(0.48, 0.79, 0.92, 0.99);
            tGrad.addColorStopRGB(0.52, 0.67, 0.86, 0.97);
            tGrad.addColorStopRGB(1, 0.82, 0.93, 0.99);
        } else {
            tGrad.addColorStopRGB(0, 0.99, 0.99, 1.0);
            tGrad.addColorStopRGB(0.48, 0.92, 0.94, 0.96);
            tGrad.addColorStopRGB(0.52, 0.84, 0.87, 0.91);
            tGrad.addColorStopRGB(1, 0.91, 0.93, 0.95);
        }
        cr.setSource(tGrad);
        cr.fillPreserve();

        // Outer border
        if (this._disabled)
            cr.setSourceRGBA(0.62, 0.66, 0.70, 0.85);
        else if (this._dragging)
            cr.setSourceRGBA(0.17, 0.39, 0.56, 0.98);
        else if (this._hover)
            cr.setSourceRGBA(0.24, 0.50, 0.70, 0.96);
        else
            cr.setSourceRGBA(0.44, 0.49, 0.55, 0.92);
        cr.setLineWidth(1.0);
        cr.stroke();

        // Crisp inner specular rim
        this._roundedRect(cr, thumbX + 1.5, ty + 1.5, thumbW - 3, thumbH - 3, 1.5);
        cr.setSourceRGBA(1.0, 1.0, 1.0, this._disabled ? 0.45 : 0.75);
        cr.setLineWidth(1.0);
        cr.stroke();

        cr.$dispose();
    }

    cleanup() {
        this._destroyed = true;
        this._stopDrag(false);
        if (this._throttleTimerId) {
            GLib.Source.remove(this._throttleTimerId);
            this._throttleTimerId = 0;
        }
        if (this._scrollCommitTimerId) {
            GLib.Source.remove(this._scrollCommitTimerId);
            this._scrollCommitTimerId = 0;
        }
        this._pendingThrottleVal = null;
    }
}

/**
 * Windows 7 Aero Glass Volume Flyout with Expandable Per-Application Volume Mixer.
 */
export class AeroVolumeFlyout {
    constructor(settings, callbacks = {}) {
        this._settings = settings;
        this._onBeforeOpen = callbacks.onBeforeOpen || null;
        this._onStateChanged = callbacks.onStateChanged || null;
        this._audio = new AudioController(() => this._onAudioSignal());
        this._appSystem = Shell.AppSystem.get_default();

        this._isOpen = false;
        this._destroyed = false;
        this._mixerExpanded = false;
        this._openToken = 0;
        this._anchorActor = null;
        this._activeMonitor = null;
        this._lastLang = null;

        this._overlay = null;
        this._root = null;
        this._glassBackdrop = null;
        this._disconnectEscape = null;
        this._pollTimerId = 0;
        this._procTracker = new ProcessTracker();

        // Master UI refs
        this._deviceIcon = null;
        this._deviceLabel = null;
        this._pctLabel = null;
        this._masterSlider = null;
        this._muteBtn = null;
        this._muteBtnIcon = null;
        this._statusBanner = null;
        this._mixerToggleBtn = null;
        this._mixerDivider = null;
        this._mixerSection = null;
        this._mixerAppsBox = null;
        this._mixerScroll = null;
        this._soundSettingsBtn = null;
        this._refreshBtn = null;
        this._appSliders = [];

        // Cached audio state
        this._masterState = {
            available: true,
            volume: 50,
            muted: false,
            deviceName: null,
        };
        this._appStreams = [];
        this._lastStreamsSig = '';

        this._disconnectMonitorsChanged = connectMonitorsChangedAutoClose(() => {
            if (this._isOpen)
                this.close();
        });

        // Start native event-driven Gvc.MixerControl immediately (zero-poll live tray sync)
        this._audio.initGvc();
    }

    _onAudioSignal() {
        if (this._destroyed)
            return;
        const master = this._audio.getGvcMasterState();
        if (!master)
            return;
        this._stopPollTimer();
        if (!this._masterSlider?.isDragging) {
            this._masterState = master;
            if (this._isOpen)
                this._applyMasterUi();
            else if (this._onStateChanged)
                this._onStateChanged({ available: master.available, volume: master.volume, muted: master.muted });
        }
        if (this._isOpen && this._mixerExpanded && master.available) {
            const streams = this._audio.listGvcAppStreams() || [];
            const sig = streams
                .map((s) => `${s.backend}:${s.id}:${s.name}:${s.volume}:${s.muted ? 1 : 0}`)
                .join('|');
            if (sig !== this._lastStreamsSig) {
                this._appStreams = streams;
                this._lastStreamsSig = sig;
                this._renderAppStreams();
                this._layoutPopup();
            }
        }
    }

    syncInitialState() {
        if (this._destroyed)
            return;
        const gvcMaster = this._audio.getGvcMasterState();
        if (gvcMaster) {
            this._masterState = gvcMaster;
            this._onStateChanged?.({
                available: gvcMaster.available,
                volume: gvcMaster.volume,
                muted: gvcMaster.muted,
            });
            return;
        }
        this._audio.getMasterState(this._procTracker).then((master) => {
            if (this._destroyed || !master)
                return;
            this._masterState = master;
            this._onStateChanged?.({
                available: master.available,
                volume: master.volume,
                muted: master.muted,
            });
        }).catch(() => { /* ignore */ });
    }

    get isOpen() {
        return this._isOpen;
    }

    _t(key, vars = null) {
        return t(getThemeLang(this._settings), key, vars);
    }

    toggle(anchorActor = null, options = {}) {
        if (this._isOpen) {
            if (options.expandMixer && !this._mixerExpanded) {
                this._setMixerExpanded(true);
                return;
            }
            this.close();
            return;
        }
        this.open(anchorActor, options);
    }

    open(anchorActor = null, { expandMixer = false } = {}) {
        if (this._destroyed)
            return;
        const monitor = resolveFlyoutMonitor(anchorActor);
        if (!monitor)
            return;

        if (this._onBeforeOpen)
            this._onBeforeOpen();
        this.close();

        this._isOpen = true;
        this._mixerExpanded = Boolean(expandMixer);
        this._anchorActor = anchorActor;
        this._activeMonitor = monitor;
        this._lastLang = getThemeLang(this._settings);
        const token = ++this._openToken;

        // Outside-click backdrop (leaves taskbar unobstructed for 1-click flyout switching)
        this._overlay = createFlyoutOverlay(monitor, this._settings, () => this.close());
        Main.uiGroup.add_child(this._overlay);

        this._root = new St.Widget({
            style_class: 'aero7-quick-popup-root aero7-vol-popup-root',
            layout_manager: new Clutter.BinLayout(),
            reactive: true,
        });

        this._glassBackdrop = createFlyoutGlassBackdrop(this._settings, {
            opacityBoost: 0.08,
            maxOpacity: 0.78,
            brightness: 0.94,
            glossSplit: 0.28,
            rimStrength: 0.86,
            radius: 7.0,
        });
        this._root.add_child(this._glassBackdrop.actor);

        const frame = new St.BoxLayout({
            style_class: 'aero7-vol-flyout-frame',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
        });

        const body = new St.BoxLayout({
            style_class: 'aero7-vol-flyout-body',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
        });

        // Subtle inline status notice (hidden when healthy)
        this._statusBanner = new St.Label({
            style_class: 'aero7-flyout-status-banner',
            text: this._t('vol.loading'),
            x_expand: true,
            x_align: Clutter.ActorAlign.CENTER,
        });
        this._statusBanner.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        body.add_child(this._statusBanner);

        // Main horizontal split: [Master Output Column] | [Expandable App Mixer]
        const columnsRow = new St.BoxLayout({
            style_class: 'aero7-vol-columns',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
            y_expand: true,
        });

        // === MASTER OUTPUT COLUMN ===
        const masterCol = new St.BoxLayout({
            style_class: 'aero7-vol-master-col',
            orientation: Clutter.Orientation.VERTICAL,
            width: 112,
            x_align: Clutter.ActorAlign.CENTER,
        });

        const devHeader = new St.Label({
            style_class: 'aero7-vol-col-caption',
            text: this._t('vol.deviceHeader'),
            x_align: Clutter.ActorAlign.CENTER,
        });
        masterCol.add_child(devHeader);

        this._deviceIcon = new St.Icon({
            icon_name: 'audio-speakers-symbolic',
            icon_size: 24,
            style_class: 'aero7-vol-device-icon',
            x_align: Clutter.ActorAlign.CENTER,
        });
        masterCol.add_child(this._deviceIcon);

        this._deviceLabel = new St.Label({
            style_class: 'aero7-vol-device-name',
            text: this._t('vol.speakersFallback'),
            x_expand: true,
            x_align: Clutter.ActorAlign.CENTER,
        });
        this._deviceLabel.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        masterCol.add_child(this._deviceLabel);

        this._pctLabel = new St.Label({
            style_class: 'aero7-vol-pct-label',
            text: `${this._masterState.volume}%`,
            x_align: Clutter.ActorAlign.CENTER,
        });
        masterCol.add_child(this._pctLabel);

        this._masterSlider = new AeroVerticalSlider({
            value: this._masterState.volume,
            muted: this._masterState.muted,
            width: 48,
            height: 152,
            onChange: (pct) => this._onMasterSliderChanged(pct, false),
            onCommit: (pct) => this._onMasterSliderChanged(pct, true),
        });
        masterCol.add_child(this._masterSlider.actor);

        this._muteBtnIcon = new St.Icon({
            icon_name: this._volumeIconName(this._masterState.volume, this._masterState.muted),
            icon_size: 16,
            style_class: 'aero7-vol-mute-icon',
        });
        this._muteBtn = new St.Button({
            style_class: 'aero7-vol-mute-btn',
            child: this._muteBtnIcon,
            x_align: Clutter.ActorAlign.CENTER,
            accessible_name: this._t('vol.mute'),
        });
        this._muteBtn.connect('clicked', () => this._onToggleMasterMute());
        masterCol.add_child(this._muteBtn);

        columnsRow.add_child(masterCol);

        // === VERTICAL DIVIDER + EXPANDABLE VOLUME MIXER ===
        this._mixerDivider = new St.Widget({
            style_class: 'aero7-vol-mixer-divider',
            y_expand: true,
            visible: this._mixerExpanded,
        });
        columnsRow.add_child(this._mixerDivider);

        this._mixerSection = new St.BoxLayout({
            style_class: 'aero7-vol-mixer-section',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
            visible: this._mixerExpanded,
        });

        const mixerHeaderRow = new St.BoxLayout({
            style_class: 'aero7-vol-mixer-header',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });
        mixerHeaderRow.add_child(new St.Label({
            style_class: 'aero7-vol-col-caption',
            text: this._t('vol.appsHeader'),
            x_expand: true,
            x_align: Clutter.ActorAlign.START,
            y_align: Clutter.ActorAlign.CENTER,
        }));
        this._refreshBtn = new St.Button({
            style_class: 'aero7-flyout-icon-tool-btn',
            child: new St.Icon({ icon_name: 'view-refresh-symbolic', icon_size: 13 }),
            accessible_name: this._t('vol.refresh'),
        });
        this._refreshBtn.connect('clicked', () => this._refreshAudioState(this._openToken));
        mixerHeaderRow.add_child(this._refreshBtn);
        this._mixerSection.add_child(mixerHeaderRow);

        this._mixerScroll = new St.ScrollView({
            style_class: 'aero7-vol-mixer-scroll',
            x_expand: true,
            y_expand: true,
            overlay_scrollbars: true,
            hscrollbar_policy: St.PolicyType.AUTOMATIC,
            vscrollbar_policy: St.PolicyType.NEVER,
        });
        this._mixerAppsBox = new St.BoxLayout({
            style_class: 'aero7-vol-mixer-apps',
            orientation: Clutter.Orientation.HORIZONTAL,
            y_expand: true,
        });
        this._mixerScroll.set_child(this._mixerAppsBox);
        this._mixerSection.add_child(this._mixerScroll);
        columnsRow.add_child(this._mixerSection);

        body.add_child(columnsRow);

        // === BOTTOM WIN7 FOOTER ACTION BAR ===
        const footer = new St.BoxLayout({
            style_class: 'aero7-flyout-footer',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });

        this._mixerToggleBtn = new St.Button({
            style_class: 'aero7-flyout-link-btn',
            label: this._mixerExpanded
                ? `◂ ${this._t('vol.mixerClose')}`
                : `${this._t('vol.mixerOpen')} ▸`,
            x_expand: !this._mixerExpanded,
            x_align: this._mixerExpanded ? Clutter.ActorAlign.START : Clutter.ActorAlign.CENTER,
        });
        this._mixerToggleBtn.connect('clicked', () => this._setMixerExpanded(!this._mixerExpanded));
        footer.add_child(this._mixerToggleBtn);

        this._soundSettingsBtn = new St.Button({
            style_class: 'aero7-flyout-link-btn',
            label: this._t('vol.soundSettings'),
            x_expand: true,
            x_align: Clutter.ActorAlign.END,
            visible: this._mixerExpanded,
        });
        this._soundSettingsBtn.connect('clicked', () => {
            this.close();
            try {
                const localBin = GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin', 'aero7-control-panel']);
                if (GLib.file_test(localBin, GLib.FileTest.IS_EXECUTABLE)) {
                    GLib.spawn_async(null, [localBin, 'sound'], null, GLib.SpawnFlags.DEFAULT, null);
                    return;
                }
                const pathBin = GLib.find_program_in_path('aero7-control-panel');
                if (pathBin) {
                    GLib.spawn_async(null, [pathBin, 'sound'], null, GLib.SpawnFlags.DEFAULT, null);
                    return;
                }
                GLib.spawn_command_line_async('gnome-control-center sound');
            } catch (e) {
                logError(e, '[Aero7-Glass] Could not launch Sound Settings');
            }
        });
        footer.add_child(this._soundSettingsBtn);

        body.add_child(footer);
        frame.add_child(body);
        this._root.add_child(frame);

        Main.uiGroup.add_child(this._root);
        this._renderAppStreams();
        this._layoutPopup();

        // Subtle Win7 rise-and-fade entrance
        this._root.opacity = 0;
        this._root.translation_y = 8;
        this._root.ease({
            opacity: 255,
            translation_y: 0,
            duration: 130,
            mode: Clutter.AnimationMode.EASE_OUT_QUAD,
        });

        // Escape key dismisses cleanly via captured-event regardless of focus actor
        this._disconnectEscape = connectStageEscapeDismiss(() => this.close());

        // Initial read + fallback periodic refresh only when Gvc.MixerControl is unavailable
        this._refreshAudioState(token);
        if (!this._audio.isGvcReady())
            this._startPollTimer();
    }

    _setMixerExpanded(expanded) {
        if (!this._isOpen || this._destroyed)
            return;
        this._mixerExpanded = Boolean(expanded);
        if (this._mixerDivider)
            this._mixerDivider.visible = this._mixerExpanded;
        if (this._mixerSection)
            this._mixerSection.visible = this._mixerExpanded;
        if (this._soundSettingsBtn)
            this._soundSettingsBtn.visible = this._mixerExpanded;
        if (this._mixerToggleBtn) {
            this._mixerToggleBtn.label = this._mixerExpanded
                ? `◂ ${this._t('vol.mixerClose')}`
                : `${this._t('vol.mixerOpen')} ▸`;
            this._mixerToggleBtn.x_expand = !this._mixerExpanded;
            this._mixerToggleBtn.x_align = this._mixerExpanded
                ? Clutter.ActorAlign.START
                : Clutter.ActorAlign.CENTER;
        }
        this._layoutPopup();
        if (this._mixerExpanded)
            this._refreshAudioState(this._openToken);
    }

    _layoutPopup() {
        if (!this._root)
            return;
        const monitor = resolveFlyoutMonitor(this._anchorActor, this._activeMonitor);
        if (!monitor)
            return;
        const metrics = getMonitorMetrics(monitor, this._settings);
        const barH = metrics.taskbarHeight;
        const baseW = metrics.flyouts?.volumeWidth || metrics.toStage(Math.round(126 * metrics.density));
        const baseH = metrics.flyouts?.volumeHeight || metrics.toStage(Math.round(272 * metrics.density));

        let popW = Math.max(baseW, metrics.toStage(Math.round(126 * metrics.density)));
        if (this._mixerExpanded) {
            const visibleApps = Math.max(1, Math.min(4, this._appStreams.length));
            const appColW = metrics.toStage(Math.round(96 * metrics.density));
            const mixerW = this._appStreams.length > 0
                ? Math.max(metrics.toStage(Math.round(190 * metrics.density)), visibleApps * appColW + metrics.toStage(20))
                : metrics.toStage(Math.round(205 * metrics.density));
            popW = Math.min(monitor.width - 24, popW + metrics.toStage(12) + mixerW);
        }
        const hasBanner = Boolean(this._statusBanner && this._statusBanner.visible);
        const bannerExtra = hasBanner ? metrics.toStage(Math.round(24 * metrics.density)) : 0;
        const popH = Math.min(monitor.height - barH - 20, baseH + bannerExtra);

        positionFlyoutPopup(this._root, this._glassBackdrop, {
            monitor,
            settings: this._settings,
            anchorActor: this._anchorActor,
            width: popW,
            height: popH,
            centerOnAnchor: !this._mixerExpanded,
            edgeMargin: 8,
            bottomGap: 6,
            rightFallbackPad: 10,
        });
    }

    _volumeIconName(pct, muted) {
        if (muted || pct <= 0)
            return 'audio-volume-muted-symbolic';
        if (pct < 34)
            return 'audio-volume-low-symbolic';
        if (pct < 68)
            return 'audio-volume-medium-symbolic';
        return 'audio-volume-high-symbolic';
    }

    _applyMasterUi() {
        if (!this._isOpen || this._destroyed)
            return;
        const { available, volume, muted, deviceName } = this._masterState;

        if (this._statusBanner) {
            if (!available) {
                this._statusBanner.text = this._t('vol.unavailable');
                this._statusBanner.visible = true;
            } else {
                this._statusBanner.visible = false;
            }
        }

        if (this._deviceLabel)
            this._deviceLabel.text = deviceName || this._t('vol.speakersFallback');

        if (this._deviceIcon) {
            this._deviceIcon.icon_name = muted
                ? 'audio-volume-muted-symbolic'
                : 'audio-speakers-symbolic';
        }

        if (this._pctLabel) {
            this._pctLabel.text = muted ? `${volume}%` : `${volume}%`;
            if (muted || !available)
                this._pctLabel.add_style_class_name('muted');
            else
                this._pctLabel.remove_style_class_name('muted');
        }

        if (this._masterSlider)
            this._masterSlider.setState({ value: volume, muted, disabled: !available });

        if (this._muteBtnIcon)
            this._muteBtnIcon.icon_name = this._volumeIconName(volume, muted);

        if (this._muteBtn) {
            this._muteBtn.reactive = available;
            this._muteBtn.accessible_name = this._t(muted ? 'vol.unmute' : 'vol.mute');
            if (muted)
                this._muteBtn.add_style_class_name('muted');
            else
                this._muteBtn.remove_style_class_name('muted');
        }

        if (this._onStateChanged)
            this._onStateChanged({ available, volume, muted });

        this._layoutPopup();
    }

    _onMasterSliderChanged(pct, isCommit) {
        if (!this._masterState.available)
            return;
        const wasMuted = this._masterState.muted;
        this._masterState.volume = clampPct(pct);
        // Dragging volume up from muted automatically unmutes (authentic Win7 behavior)
        if (wasMuted && pct > 0)
            this._masterState.muted = false;
        this._applyMasterUi();

        const token = this._openToken;
        (async () => {
            if (wasMuted && pct > 0)
                await this._audio.setMasterMute(this._procTracker, false);
            await this._audio.setMasterVolume(this._procTracker, pct);
            if (isCommit && !this._destroyed && token === this._openToken && !this._masterState.muted && pct > 0)
                this._audio.playVolumeFeedback();
        })().catch(() => { /* ignore */ });
    }

    _onToggleMasterMute() {
        if (!this._masterState.available)
            return;
        const nextMuted = !this._masterState.muted;
        this._masterState.muted = nextMuted;
        this._applyMasterUi();

        const token = this._openToken;
        this._audio.setMasterMute(this._procTracker, nextMuted).then(() => {
            if (!this._destroyed && token === this._openToken && !nextMuted && this._masterState.volume > 0)
                this._audio.playVolumeFeedback();
        }).catch(() => { /* ignore */ });
    }

    _resolveAppIcon(stream) {
        const iconName = (stream.iconName || '').trim();
        if (iconName)
            return new St.Icon({ icon_name: iconName, icon_size: 22, style_class: 'aero7-vol-app-icon' });

        // Try matching running app icon via Shell.AppSystem
        const needle = (stream.binary || stream.name || '').toLowerCase();
        if (needle && this._appSystem) {
            try {
                for (const app of this._appSystem.get_running()) {
                    const id = (app.get_id() || '').toLowerCase();
                    const appName = (app.get_name() || '').toLowerCase();
                    if (id.includes(needle) || appName.includes(needle)) {
                        const tex = app.create_icon_texture(22);
                        if (tex)
                            return tex;
                    }
                }
            } catch (_e) {
                // Ignore app lookup fallback errors
            }
        }
        return new St.Icon({
            icon_name: 'audio-x-generic-symbolic',
            icon_size: 22,
            style_class: 'aero7-vol-app-icon',
        });
    }

    _clearAppSliders() {
        for (const slider of this._appSliders) {
            try { slider.cleanup(); } catch (_e) { /* ignore */ }
        }
        this._appSliders = [];
    }

    _renderAppStreams() {
        if (!this._mixerAppsBox || this._destroyed)
            return;

        // Do not tear down mixer strips mid-drag
        if (this._appSliders.some((s) => s.isDragging))
            return;

        this._clearAppSliders();
        for (const child of this._mixerAppsBox.get_children())
            child.destroy();

        if (!this._masterState.available) {
            this._mixerAppsBox.add_child(new St.Label({
                style_class: 'aero7-vol-empty-label',
                text: this._t('vol.unavailable'),
                x_expand: true,
                y_expand: true,
                x_align: Clutter.ActorAlign.CENTER,
                y_align: Clutter.ActorAlign.CENTER,
            }));
            return;
        }

        if (this._appStreams.length === 0) {
            this._mixerAppsBox.add_child(new St.Label({
                style_class: 'aero7-vol-empty-label',
                text: this._t('vol.noApps'),
                x_expand: true,
                y_expand: true,
                x_align: Clutter.ActorAlign.CENTER,
                y_align: Clutter.ActorAlign.CENTER,
            }));
            return;
        }

        for (const stream of this._appStreams) {
            const col = new St.BoxLayout({
                style_class: 'aero7-vol-app-col',
                orientation: Clutter.Orientation.VERTICAL,
                width: 96,
                x_align: Clutter.ActorAlign.CENTER,
            });

            const iconWrap = new St.Bin({
                style_class: 'aero7-vol-app-icon-wrap',
                child: this._resolveAppIcon(stream),
                x_align: Clutter.ActorAlign.CENTER,
            });
            col.add_child(iconWrap);

            const nameLabel = new St.Label({
                style_class: 'aero7-vol-app-name',
                text: stream.name,
                x_expand: true,
                x_align: Clutter.ActorAlign.CENTER,
            });
            nameLabel.clutter_text.ellipsize = Pango.EllipsizeMode.END;
            col.add_child(nameLabel);

            const pctLbl = new St.Label({
                style_class: `aero7-vol-pct-label aero7-vol-app-pct${stream.muted ? ' muted' : ''}`,
                text: `${stream.volume}%`,
                x_align: Clutter.ActorAlign.CENTER,
            });
            col.add_child(pctLbl);

            const muteIcon = new St.Icon({
                icon_name: this._volumeIconName(stream.volume, stream.muted),
                icon_size: 15,
                style_class: 'aero7-vol-mute-icon',
            });
            const muteBtn = new St.Button({
                style_class: `aero7-vol-mute-btn${stream.muted ? ' muted' : ''}`,
                child: muteIcon,
                x_align: Clutter.ActorAlign.CENTER,
                accessible_name: this._t(stream.muted ? 'vol.unmute' : 'vol.mute'),
            });

            const syncStripUi = () => {
                pctLbl.text = `${stream.volume}%`;
                if (stream.muted) {
                    pctLbl.add_style_class_name('muted');
                    muteBtn.add_style_class_name('muted');
                } else {
                    pctLbl.remove_style_class_name('muted');
                    muteBtn.remove_style_class_name('muted');
                }
                muteIcon.icon_name = this._volumeIconName(stream.volume, stream.muted);
                muteBtn.accessible_name = this._t(stream.muted ? 'vol.unmute' : 'vol.mute');
                slider.setState({ value: stream.volume, muted: stream.muted });
            };

            const slider = new AeroVerticalSlider({
                value: stream.volume,
                muted: stream.muted,
                width: 44,
                height: 136,
                onChange: (pct) => {
                    const wasMuted = stream.muted;
                    stream.volume = clampPct(pct);
                    if (wasMuted && pct > 0)
                        stream.muted = false;
                    syncStripUi();
                    (async () => {
                        if (wasMuted && pct > 0)
                            await this._audio.setAppMute(this._procTracker, stream, false);
                        await this._audio.setAppVolume(this._procTracker, stream, pct);
                    })().catch(() => { /* ignore */ });
                },
                onCommit: (pct) => {
                    stream.volume = clampPct(pct);
                    syncStripUi();
                    this._audio.setAppVolume(this._procTracker, stream, pct).catch(() => { /* ignore */ });
                },
            });
            this._appSliders.push(slider);
            col.add_child(slider.actor);

            muteBtn.connect('clicked', () => {
                stream.muted = !stream.muted;
                syncStripUi();
                this._audio.setAppMute(this._procTracker, stream, stream.muted).catch(() => { /* ignore */ });
            });
            col.add_child(muteBtn);

            this._mixerAppsBox.add_child(col);
        }
    }

    async _refreshAudioState(token) {
        try {
            const master = await this._audio.getMasterState(this._procTracker);
            if (this._destroyed || !this._isOpen || token !== this._openToken)
                return;

            if (!this._masterSlider?.isDragging) {
                this._masterState = master;
                this._applyMasterUi();
            }

            if (this._mixerExpanded && master.available) {
                const streams = await this._audio.listAppStreams(this._procTracker);
                if (this._destroyed || !this._isOpen || token !== this._openToken)
                    return;
                const sig = streams
                    .map((s) => `${s.backend}:${s.id}:${s.name}:${s.volume}:${s.muted ? 1 : 0}`)
                    .join('|');
                if (sig !== this._lastStreamsSig) {
                    this._appStreams = streams;
                    this._lastStreamsSig = sig;
                    this._renderAppStreams();
                    this._layoutPopup();
                }
            }
        } catch (_e) {
            if (!this._destroyed && this._isOpen && token === this._openToken) {
                this._masterState = { available: false, volume: 0, muted: false, deviceName: null };
                this._applyMasterUi();
            }
        }
    }

    _startPollTimer() {
        this._stopPollTimer();
        if (this._audio.isGvcReady())
            return;
        this._pollTimerId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, POLL_INTERVAL_MS, () => {
            if (this._destroyed || !this._isOpen || this._audio.isGvcReady()) {
                this._pollTimerId = 0;
                return GLib.SOURCE_REMOVE;
            }
            if (!this._masterSlider?.isDragging && !this._appSliders.some((s) => s.isDragging))
                this._refreshAudioState(this._openToken);
            return GLib.SOURCE_CONTINUE;
        });
    }

    _stopPollTimer() {
        if (this._pollTimerId) {
            GLib.Source.remove(this._pollTimerId);
            this._pollTimerId = 0;
        }
    }

    updateSettings() {
        if (!this._isOpen || this._destroyed)
            return;

        updateFlyoutGlassBackdrop(this._glassBackdrop, this._settings, {
            opacityBoost: 0.08,
            maxOpacity: 0.78,
        });

        const curLang = getThemeLang(this._settings);
        if (this._lastLang && curLang !== this._lastLang) {
            const anchor = this._anchorActor;
            const expandMixer = this._mixerExpanded;
            this.open(anchor, { expandMixer });
            return;
        }
        this._lastLang = curLang;
        this._layoutPopup();
    }

    close() {
        this._openToken += 1;
        this._isOpen = false;
        this._lastStreamsSig = '';
        this._stopPollTimer();
        this._procTracker.cancelAll();

        if (this._disconnectEscape) {
            this._disconnectEscape();
            this._disconnectEscape = null;
        }

        if (this._masterSlider) {
            try { this._masterSlider.cleanup(); } catch (_e) { /* ignore */ }
            this._masterSlider = null;
        }
        this._clearAppSliders();

        this._deviceIcon = null;
        this._deviceLabel = null;
        this._pctLabel = null;
        this._muteBtn = null;
        this._muteBtnIcon = null;
        this._statusBanner = null;
        this._mixerToggleBtn = null;
        this._mixerDivider = null;
        this._mixerSection = null;
        this._mixerAppsBox = null;
        this._mixerScroll = null;
        this._soundSettingsBtn = null;
        this._refreshBtn = null;
        this._glassBackdrop = null;

        if (this._root) {
            this._root.destroy();
            this._root = null;
        }
        if (this._overlay) {
            this._overlay.destroy();
            this._overlay = null;
        }
    }

    destroy() {
        this._destroyed = true;
        this.close();
        this._procTracker.cancelAll({ includePreserved: true });
        if (this._disconnectMonitorsChanged) {
            this._disconnectMonitorsChanged();
            this._disconnectMonitorsChanged = null;
        }
        if (this._audio) {
            this._audio.destroy();
            this._audio = null;
        }
        this._activeMonitor = null;
        this._anchorActor = null;
        this._onBeforeOpen = null;
        this._onStateChanged = null;
        this._appSystem = null;
    }
}

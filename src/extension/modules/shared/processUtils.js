// Aero7 Glass - Shared Async Subprocess & Process Lifecycle Tracker
// Canonical replacement for drifted runAsyncCommand / cancelActiveProcs copies across
// volumeFlyout.js, networkFlyout.js, and trayExtrasFlyout.js.
// Guarantees GLib timeout source cleanup and preserves non-cancelable user mutations on flyout close.

import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Shell from 'gi://Shell';

export const DEFAULT_CMD_TIMEOUT_MS = 4000;

function removeTimeoutSource(entry) {
    if (!entry || !entry.timeoutId)
        return;
    const tid = entry.timeoutId;
    entry.timeoutId = 0;
    try {
        GLib.Source.remove(tid);
    } catch (_e) {
        // Source may already have fired or been removed
    }
}

/**
 * Tracks active async subprocesses and D-Bus calls so flyout close/destroy never leaks
 * GLib timeout sources or orphaned query processes, while honoring `cancelable: false` /
 * `preserveOnClose: true` for in-flight state mutations (e.g. volume/Wi-Fi/power-profile writes).
 */
export class ProcessTracker {
    constructor() {
        this._entries = new Set();
    }

    get size() {
        return this._entries.size;
    }

    /**
     * Register a cancellable async operation.
     * @param {object} entry - `{ proc?, cancellable?, timeoutId?, cancelable?, preserveOnClose? }`
     * @returns {object} the tracked entry
     */
    track(entry) {
        if (entry)
            this._entries.add(entry);
        return entry;
    }

    /**
     * Remove timeout source and stop tracking an entry once settled.
     */
    untrack(entry) {
        if (!entry)
            return;
        removeTimeoutSource(entry);
        this._entries.delete(entry);
    }

    /**
     * Cancel tracked operations and ALWAYS remove their GLib timeout sources.
     * By default (`includePreserved: false`), entries marked `preserveOnClose: true`
     * or `cancelable: false` are allowed to finish cleanly without SIGKILL.
     * On `destroy()`, pass `{ includePreserved: true }` to tear down timeout/cancellables;
     * entries with `cancelable: false` still skip `force_exit()` so mutations are never half-killed.
     */
    cancelAll({ includePreserved = false } = {}) {
        for (const entry of [...this._entries]) {
            if (!entry) {
                this._entries.delete(entry);
                continue;
            }
            const preserve = Boolean(entry.preserveOnClose || entry.cancelable === false);
            if (preserve && !includePreserved)
                continue;

            removeTimeoutSource(entry);
            if (entry.cancelable !== false) {
                try {
                    entry.cancellable?.cancel?.();
                } catch (_e) {
                    // ignore
                }
                try {
                    entry.proc?.force_exit?.();
                } catch (_e) {
                    // ignore
                }
            }
            this._entries.delete(entry);
        }
    }
}

/**
 * Run a subprocess asynchronously with C.UTF-8 locale, bounded timeout, and ProcessTracker integration.
 * Never blocks GNOME Shell main loop and always cleans up its GLib timeout source on settle/cancel.
 *
 * @param {string[]} argv
 * @param {object} [opts]
 * @param {ProcessTracker|null} [opts.tracker=null]
 * @param {number} [opts.timeoutMs=DEFAULT_CMD_TIMEOUT_MS]
 * @param {boolean} [opts.cancelable=true]
 * @param {boolean} [opts.preserveOnClose=false]
 * @param {boolean} [opts.cLocale=true]
 * @param {Record<string, string>|null} [opts.env=null]
 * @param {string|null} [opts.stdin=null]
 * @returns {Promise<{ok: boolean, stdout: string, stderr: string, exitStatus: number, cancelled: boolean}>}
 */
export function runAsyncCommand(argv, opts = {}) {
    const {
        tracker = null,
        timeoutMs = DEFAULT_CMD_TIMEOUT_MS,
        cancelable = true,
        preserveOnClose = false,
        cLocale = true,
        env = null,
        stdin = null,
    } = opts || {};

    return new Promise((resolve) => {
        if (!Array.isArray(argv) || argv.length === 0) {
            resolve({ ok: false, stdout: '', stderr: 'empty argv', exitStatus: -1, cancelled: false });
            return;
        }

        const cancellable = new Gio.Cancellable();
        let proc = null;
        let entry = null;
        let settled = false;

        const finish = (result) => {
            if (settled)
                return;
            settled = true;
            if (entry) {
                if (tracker && typeof tracker.untrack === 'function') {
                    tracker.untrack(entry);
                } else {
                    removeTimeoutSource(entry);
                    tracker?.delete?.(entry);
                }
            }
            resolve(result);
        };

        try {
            const flags = Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE |
                (stdin !== null ? Gio.SubprocessFlags.STDIN_PIPE : 0);
            const launcher = new Gio.SubprocessLauncher({ flags });
            if (cLocale) {
                launcher.setenv('LC_ALL', 'C.UTF-8', true);
                launcher.setenv('LANG', 'C.UTF-8', true);
            }
            if (env && typeof env === 'object') {
                for (const [k, v] of Object.entries(env))
                    launcher.setenv(String(k), String(v), true);
            }
            proc = launcher.spawnv(argv);
        } catch (e) {
            finish({ ok: false, stdout: '', stderr: String(e), exitStatus: -1, cancelled: false });
            return;
        }

        entry = {
            proc,
            cancellable,
            timeoutId: 0,
            cancelable: Boolean(cancelable),
            preserveOnClose: Boolean(preserveOnClose),
        };
        if (tracker && typeof tracker.track === 'function')
            tracker.track(entry);
        else
            tracker?.add?.(entry);

        const safeTimeout = Math.max(250, Math.round(Number(timeoutMs) || DEFAULT_CMD_TIMEOUT_MS));
        entry.timeoutId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, safeTimeout, () => {
            entry.timeoutId = 0;
            try { cancellable.cancel(); } catch (_e) { /* ignore */ }
            if (entry.cancelable) {
                try { proc.force_exit(); } catch (_e) { /* ignore */ }
            }
            finish({ ok: false, stdout: '', stderr: 'timeout', exitStatus: -1, cancelled: true });
            return GLib.SOURCE_REMOVE;
        });

        try {
            proc.communicate_utf8_async(stdin, cancellable, (p, res) => {
                try {
                    const [, stdout, stderr] = p.communicate_utf8_finish(res);
                    const ok = p.get_successful();
                    const exitStatus = p.get_if_exited() ? p.get_exit_status() : -1;
                    finish({
                        ok,
                        stdout: stdout || '',
                        stderr: stderr || '',
                        exitStatus,
                        cancelled: cancellable.is_cancelled(),
                    });
                } catch (e) {
                    finish({
                        ok: false,
                        stdout: '',
                        stderr: String(e),
                        exitStatus: -1,
                        cancelled: cancellable.is_cancelled(),
                    });
                }
            });
        } catch (e) {
            if (entry.cancelable) {
                try { proc.force_exit(); } catch (_e2) { /* ignore */ }
            }
            finish({ ok: false, stdout: '', stderr: String(e), exitStatus: -1, cancelled: false });
        }
    });
}

/**
 * Launch a native Aero7 GTK4 binary (`~/.local/bin/<name>` or PATH) with optional argv arguments,
 * falling back to its `.desktop` entry or a fallback argv/command.
 */
export function launchAeroApp(localBinName, desktopId = null, fallbackCmd = null, extraArgs = []) {
    const args = Array.isArray(extraArgs) ? extraArgs.map(String) : [];
    try {
        if (localBinName) {
            const localBin = GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin', localBinName]);
            if (GLib.file_test(localBin, GLib.FileTest.IS_EXECUTABLE)) {
                GLib.spawn_async(null, [localBin, ...args], null, GLib.SpawnFlags.DEFAULT, null);
                return true;
            }
            const pathBin = GLib.find_program_in_path(localBinName);
            if (pathBin) {
                GLib.spawn_async(null, [pathBin, ...args], null, GLib.SpawnFlags.DEFAULT, null);
                return true;
            }
        }
        if (desktopId && args.length === 0) {
            const app = Shell.AppSystem.get_default()?.lookup_app(desktopId);
            if (app) {
                app.activate();
                return true;
            }
        }
        if (Array.isArray(fallbackCmd) && fallbackCmd.length > 0) {
            GLib.spawn_async(null, fallbackCmd.map(String), null, GLib.SpawnFlags.SEARCH_PATH, null);
            return true;
        }
        if (typeof fallbackCmd === 'string' && fallbackCmd.trim()) {
            GLib.spawn_command_line_async(fallbackCmd);
            return true;
        }
    } catch (e) {
        logError(e, `[Aero7-Glass] Could not launch ${localBinName || desktopId || 'app'}`);
    }
    return false;
}

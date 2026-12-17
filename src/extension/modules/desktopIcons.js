// Aero7 Glass - Native Draggable Windows 7 Ultimate Desktop Icons Engine
// Features:
// 1. Free 60fps single & multi-icon drag-and-drop with floating translucent ghost + snap preview
// 2. Invisible Windows 7 grid alignment ("Align icons to grid") + free-form pixel placement + Auto Arrange
// 3. Persistent coordinate storage (~/.config/aero7-glass/desktop-positions.json)
// 4. Translucent Windows 7 blue marquee rubberband selection + Ctrl multi-select + keyboard shortcuts
// 5. Virtual Win7 system icons (Computer, User Files, live Recycle Bin, Control Panel) + real ~/Desktop files
// 6. Drag-drop files onto Recycle Bin or Desktop folders, plus authentic Win7 right-click context menu & submenus

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Meta from 'gi://Meta';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as DND from 'resource:///org/gnome/shell/ui/dnd.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as SystemActions from 'resource:///org/gnome/shell/misc/systemActions.js';
import {
    getMonitorAtPoint,
    getMonitorMetrics,
    getMonitorWorkArea,
} from './displayMetrics.js';
import { getThemeLang, t } from './i18n.js';
import { cycleNextWallpaperOnce } from './shared/wallpaperSlideshow.js';

const ICON_METRICS = {
    small: {
        iconSize: 32,
        tileW: 88,
        tileMinH: 76,
        tileH: 92,
        cellW: 96,
        cellH: 104,
        labelClass: 'aero7-desktop-label-small',
    },
    medium: {
        iconSize: 48,
        tileW: 96,
        tileMinH: 88,
        tileH: 108,
        cellW: 104,
        cellH: 124,
        labelClass: '',
    },
    large: {
        iconSize: 64,
        tileW: 116,
        tileMinH: 108,
        tileH: 128,
        cellW: 124,
        cellH: 144,
        labelClass: 'aero7-desktop-label-large',
    },
};

const PAD_X = 12;
const PAD_Y = 12;
const DRAG_THRESHOLD_PX = 6;
const DOUBLE_CLICK_MS = 450;
const TYPEAHEAD_RESET_MS = 900;
const ICON_SIZE_CYCLE = ['small', 'medium', 'large'];

let _MultiMimeSelectionSource = null;
function _createMultiMimeSelectionSource(mimePayloads) {
    try {
        if (!_MultiMimeSelectionSource && Meta?.SelectionSource) {
            _MultiMimeSelectionSource = GObject.registerClass(
                class Aero7MultiMimeSelectionSource extends Meta.SelectionSource {
                    _init(payloads) {
                        super._init();
                        this._payloads = payloads;
                        this._mimetypes = [...payloads.keys()];
                    }

                    vfunc_get_mimetypes() {
                        return this._mimetypes;
                    }

                    vfunc_read_async(mimetype, cancellable, callback) {
                        const task = Gio.Task.new(this, cancellable, callback);
                        const bytes = this._payloads.get(mimetype) || null;
                        if (bytes) {
                            task.return_pointer(Gio.MemoryInputStream.new_from_bytes(bytes));
                        } else {
                            task.return_new_error_literal(
                                Gio.IOErrorEnum,
                                Gio.IOErrorEnum.NOT_SUPPORTED,
                                `Unsupported clipboard mimetype: ${mimetype}`
                            );
                        }
                    }

                    vfunc_read_finish(result) {
                        return result.propagate_pointer();
                    }
                }
            );
        }
        if (_MultiMimeSelectionSource)
            return new _MultiMimeSelectionSource(mimePayloads);
    } catch (_e) {
        // Fallback to St.Clipboard single-MIME write
    }
    return null;
}

export class AeroDesktopIcons {
    constructor(settings, extensionPath = null) {
        this._settings = settings;
        this._extensionPath = extensionPath || this._resolveExtensionPath();
        this._shortcutArrowGIcon = this._resolveShortcutArrowGIcon();
        this._destroyed = false;
        this._lastShutdownTriggerUs = 0;

        this._layer = null;
        this._tilesLayer = null;
        this._marqueeActor = null;
        this._snapPreviewActor = null;
        this._dragGhostLayer = null;

        this._workArea = { x: 0, y: 0, width: 1920, height: 1040 };
        this._grid = { cols: 16, rows: 10, metrics: ICON_METRICS.medium, densityLabelClass: '' };
        this._padX = PAD_X;
        this._padY = PAD_Y;
        this._lastMetricsSig = '';

        this._items = [];           // Ordered array of descriptor objects
        this._itemMap = new Map();  // id -> item
        this._tileMap = new Map();  // id -> { actor, icon, label, item }
        this._positions = {};       // id -> { col, row, x, y }
        this._selectedIds = new Set();
        this._cutIds = new Set();
        this._focusItemId = null;
        this._selectionAnchorId = null;
        this._typeAheadBuffer = '';
        this._typeAheadResetTimer = 0;
        this._lastSizeScrollUs = 0;

        this._desktopDirPath = this._resolveDesktopDir();
        this._trashFilesDirPath = GLib.build_filenamev([
            GLib.get_user_data_dir(),
            'Trash',
            'files',
        ]);
        this._stateFilePath = GLib.build_filenamev([
            GLib.get_user_config_dir(),
            'aero7-glass',
            'desktop-positions.json',
        ]);
        this._trashCount = 0;

        this._desktopMonitor = null;
        this._trashMonitor = null;
        this._trashFsMonitor = null;
        this._refreshTimerId = 0;
        this._savePositionsTimerId = 0;
        this._ioCancellable = null;
        this._scanGen = 0;
        this._positionsLoaded = false;
        this._stateDirEnsured = false;
        this._signals = [];

        // Pointer & external XDND interaction state
        this._stageCaptureId = 0;
        this._dragState = null;
        this._marqueeState = null;
        this._dropTargetId = null;
        this._externalDragActive = false;
        this._lastExternalDropUs = 0;
        this._lastClickId = null;
        this._lastClickTime = 0;
        this._lastClickX = 0;
        this._lastClickY = 0;
        this._lastLang = null;

        // Context menu, inline/modal rename & confirm delete dialog state
        this._ctxLayer = null;
        this._ctxSubMenu = null;
        this._ctxKeyId = 0;
        this._renameLayer = null;
        this._renameGrab = null;
        this._inlineRenameState = null;
        this._pendingRenameItemId = null;
        this._pendingRenameIdleId = 0;
        this._confirmLayer = null;
        this._confirmGrab = null;
        this._slideshowManager = null;
    }

    setSlideshowManager(mgr) {
        this._slideshowManager = mgr || null;
    }

    _t(key, vars = null) {
        return t(getThemeLang(this._settings), key, vars);
    }

    _resolveExtensionPath() {
        try {
            const modFile = Gio.File.new_for_uri(import.meta.url);
            const modDir = modFile?.get_parent?.();
            const extDir = modDir?.get_parent?.();
            return extDir?.get_path?.() || null;
        } catch (_e) {
            return null;
        }
    }

    _resolveShortcutArrowGIcon() {
        if (!this._extensionPath)
            return null;
        try {
            const arrowPath = GLib.build_filenamev([this._extensionPath, 'assets', 'shortcut-arrow.png']);
            if (GLib.file_test(arrowPath, GLib.FileTest.IS_REGULAR))
                return Gio.FileIcon.new(Gio.File.new_for_path(arrowPath));
        } catch (_e) {
            // Fall back to crisp Unicode arrow badge
        }
        return null;
    }

    _resolveDesktopDir() {
        try {
            const special = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DESKTOP);
            if (special && special !== GLib.get_home_dir())
                return special;
        } catch (_e) {
            // Fallback below
        }
        const home = GLib.get_home_dir();
        for (const candidate of ['Desktop', '桌面']) {
            const full = GLib.build_filenamev([home, candidate]);
            if (GLib.file_test(full, GLib.FileTest.IS_DIR))
                return full;
        }
        return GLib.build_filenamev([home, 'Desktop']);
    }

    enable() {
        this._destroyed = false;
        this._lastLang = getThemeLang(this._settings);
        this._ioCancellable = new Gio.Cancellable();
        this._buildLayer();
        this._connectShellSignals();
        this._startFileMonitors();
        this._recomputeWorkArea();
        this._loadPositionsAsync().finally(() => {
            if (!this._destroyed)
                this.refresh();
        });
    }

    updateSettings() {
        if (this._destroyed || !this._layer)
            return;

        this._recomputeWorkArea();
        const curLang = getThemeLang(this._settings);
        const langChanged = curLang !== this._lastLang;
        this._lastLang = curLang;

        const enabled = this._settings.get_boolean('enable-desktop-icons');
        if (!enabled) {
            this._cancelActivePointerOp();
            this._clearSelection();
            this._tilesLayer?.hide();
            if (!Main.overview?.visible)
                this._layer.show();
            return;
        }

        if (!Main.overview?.visible)
            this._layer.show();
        this._tilesLayer?.show();

        // If auto-arrange was toggled on or size/visibility/language changed, rebuild cleanly
        this.refresh(langChanged);
    }

    _buildLayer() {
        this._layer = new St.Widget({
            style_class: 'aero7-desktop-layer',
            reactive: true,
            can_focus: true,
            clip_to_allocation: true,
        });

        this._snapPreviewActor = new St.Widget({
            style_class: 'aero7-desktop-snap-preview',
            reactive: false,
            visible: false,
        });
        this._layer.add_child(this._snapPreviewActor);

        this._tilesLayer = new St.Widget({
            reactive: false,
            x: 0,
            y: 0,
        });
        this._layer.add_child(this._tilesLayer);

        this._marqueeActor = new St.Widget({
            style_class: 'aero7-desktop-marquee',
            reactive: false,
            visible: false,
        });
        this._layer.add_child(this._marqueeActor);

        this._layer.connect('button-press-event', (_actor, event) => this._onDesktopPress(event));
        this._layer.connect('key-press-event', (_actor, event) => this._onDesktopKeyPress(event));
        this._layer.connect('scroll-event', (_actor, event) => this._onDesktopScroll(event));
        this._layer._delegate = this._createDesktopDropDelegate();

        const bg = Main.layoutManager._backgroundGroup;
        if (bg && bg.get_parent() === global.window_group)
            global.window_group.insert_child_above(this._layer, bg);
        else
            global.window_group.insert_child_at_index(this._layer, 0);

        if (Main.overview?.visible)
            this._layer.hide();
        if (!this._settings.get_boolean('enable-desktop-icons'))
            this._tilesLayer.hide();
    }

    _connectShellSignals() {
        const sub = (obj, sig, fn) => {
            if (!obj) return;
            const id = obj.connect(sig, fn);
            this._signals.push([obj, id]);
        };

        sub(Main.layoutManager, 'monitors-changed', () => {
            const prevSig = this._lastMetricsSig;
            this._recomputeWorkArea();
            if (prevSig && this._lastMetricsSig !== prevSig)
                this.refresh(true);
            else
                this._layoutAllTiles(false);
        });
        sub(global.display, 'workareas-changed', () => {
            const prevSig = this._lastMetricsSig;
            this._recomputeWorkArea();
            if (prevSig && this._lastMetricsSig !== prevSig)
                this.refresh(true);
            else
                this._layoutAllTiles(false);
        });
        const themeCtx = St.ThemeContext.get_for_stage(global.stage);
        if (themeCtx) {
            sub(themeCtx, 'notify::scale-factor', () => {
                this._recomputeWorkArea();
                this.refresh(true);
            });
        }
        sub(global.display, 'restacked', () => this._ensureZOrder());
        sub(global.window_manager, 'map', () => this._ensureZOrder());
        sub(Main.overview, 'showing', () => {
            this._closeContextMenu();
            this._closeRenameDialog();
            this._cancelActivePointerOp();
            this._layer?.hide();
        });
        sub(Main.overview, 'hidden', () => {
            if (!this._destroyed) {
                this._layer?.show();
                if (this._settings.get_boolean('enable-desktop-icons'))
                    this._tilesLayer?.show();
                else
                    this._tilesLayer?.hide();
                this._ensureZOrder();
            }
        });
        sub(global.display, 'notify::focus-window', () => {
            // Release desktop key focus cleanly when a normal application window takes focus
            if (global.display.focus_window && this._layer && global.stage.get_key_focus() === this._layer)
                global.stage.set_key_focus(null);
        });
        sub(this._settings, 'changed::desktop-custom-icons', () => this._scheduleRefresh());
        sub(this._settings, 'changed::desktop-show-network', () => this._scheduleRefresh());

        // External XDND / Meta.Dnd hooks for dragging files onto Desktop
        if (Main.xdndHandler && typeof Main.xdndHandler.connect === 'function') {
            sub(Main.xdndHandler, 'drag-begin', () => {
                this._externalDragActive = true;
            });
            sub(Main.xdndHandler, 'drag-end', () => {
                this._externalDragActive = false;
                this._snapPreviewActor?.hide();
                this._setDropTargetHighlight(null);
            });
        }
        try {
            const metaDnd = global.backend?.get_dnd?.() || global.display?.get_dnd?.() || null;
            if (metaDnd && typeof metaDnd.connect === 'function') {
                sub(metaDnd, 'dnd-enter', () => {
                    this._externalDragActive = true;
                });
                sub(metaDnd, 'dnd-leave', () => {
                    this._externalDragActive = false;
                    this._snapPreviewActor?.hide();
                    this._setDropTargetHighlight(null);
                });
                sub(metaDnd, 'dnd-drop', () => {
                    this._onMetaDndDrop();
                });
            }
        } catch (_e) {
            // Meta.Dnd optional on nested/headless backends
        }
    }

    _ensureZOrder() {
        if (this._destroyed || !this._layer)
            return;
        try {
            const bg = Main.layoutManager._backgroundGroup;
            if (bg && this._layer.get_parent() === global.window_group && bg.get_parent() === global.window_group)
                global.window_group.set_child_above_sibling(this._layer, bg);
        } catch (_e) {
            // Ignore during shutdown
        }
    }

    _startFileMonitors() {
        try {
            const deskFile = Gio.File.new_for_path(this._desktopDirPath);
            if (!deskFile.query_exists(null))
                GLib.mkdir_with_parents(this._desktopDirPath, 0o755);
            this._desktopMonitor = deskFile.monitor_directory(Gio.FileMonitorFlags.NONE, null);
            this._desktopMonitor.connect('changed', () => this._scheduleRefresh());
        } catch (e) {
            logError(e, '[Aero7-Glass] Desktop directory monitor unavailable');
        }

        try {
            const trashFile = Gio.File.new_for_uri('trash:///');
            this._trashMonitor = trashFile.monitor_directory(Gio.FileMonitorFlags.NONE, null);
            this._trashMonitor.connect('changed', () => this._scheduleRefresh());
        } catch (_e) {
            // GVFS trash monitor optional
        }

        // Secondary direct filesystem monitor on ~/.local/share/Trash/files so direct trash moves
        // always flip Recycle Bin between user-trash and user-trash-full even if GVFS misses events
        try {
            const trashFsPath = this._trashFilesDirPath || GLib.build_filenamev([GLib.get_user_data_dir(), 'Trash', 'files']);
            if (!GLib.file_test(trashFsPath, GLib.FileTest.IS_DIR))
                GLib.mkdir_with_parents(trashFsPath, 0o700);
            const trashFsFile = Gio.File.new_for_path(trashFsPath);
            this._trashFsMonitor = trashFsFile.monitor_directory(Gio.FileMonitorFlags.NONE, null);
            this._trashFsMonitor.connect('changed', () => this._scheduleRefresh());
        } catch (_e) {
            // Direct Trash/files filesystem monitor optional
        }
    }

    _scheduleRefresh() {
        if (this._destroyed)
            return;
        if (this._refreshTimerId) {
            GLib.Source.remove(this._refreshTimerId);
            this._refreshTimerId = 0;
        }
        this._refreshTimerId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 180, () => {
            this._refreshTimerId = 0;
            if (!this._destroyed)
                this.refresh();
            return GLib.SOURCE_REMOVE;
        });
    }

    _getMetrics(monitor = Main.layoutManager.primaryMonitor) {
        const key = this._settings.get_string('desktop-icon-size') || 'medium';
        if (monitor) {
            const dm = getMonitorMetrics(monitor, this._settings);
            return dm.desktopIcons[key] || dm.desktopIcons.medium;
        }
        return ICON_METRICS[key] || ICON_METRICS.medium;
    }

    _recomputeWorkArea() {
        const monitor = Main.layoutManager.primaryMonitor;
        if (!monitor || !this._layer)
            return;
        const wa = getMonitorWorkArea(monitor, this._settings);
        const fullMetrics = getMonitorMetrics(monitor, this._settings);
        this._lastMetricsSig = `${fullMetrics.signature}:${this._settings.get_string('desktop-icon-size') || 'medium'}`;
        this._padX = fullMetrics.desktopIcons.padX;
        this._padY = fullMetrics.desktopIcons.padY;

        this._workArea = {
            x: wa.x,
            y: wa.y,
            width: wa.width,
            height: wa.height,
        };
        const sizeKey = this._settings.get_string('desktop-icon-size') || 'medium';
        const metrics = fullMetrics.desktopIcons[sizeKey] || fullMetrics.desktopIcons.medium;
        const densityLabelClass = fullMetrics.desktopIcons.densityLabelClass || '';
        const cols = Math.max(1, Math.floor((this._workArea.width - this._padX * 2 + (metrics.cellW - metrics.tileW)) / metrics.cellW));
        const rows = Math.max(1, Math.floor((this._workArea.height - this._padY * 2 + (metrics.cellH - metrics.tileH)) / metrics.cellH));
        this._grid = { cols, rows, metrics, densityLabelClass };

        this._layer.set_position(this._workArea.x, this._workArea.y);
        this._layer.set_size(this._workArea.width, this._workArea.height);
        this._tilesLayer.set_size(this._workArea.width, this._workArea.height);
    }

    // === Async Gio Helpers & Data Persistence ===

    _isCancelledError(e) {
        return Boolean(
            e && typeof e.matches === 'function' &&
            e.matches(Gio.IOErrorEnum, Gio.IOErrorEnum.CANCELLED)
        );
    }

    _spawnArgv(argv) {
        if (!Array.isArray(argv) || argv.length === 0)
            return false;
        try {
            Gio.Subprocess.new(argv, Gio.SubprocessFlags.NONE);
            return true;
        } catch (e) {
            logError(e, `[Aero7-Glass] Failed spawning ${argv[0]}`);
            return false;
        }
    }

    _loadContentsAsync(file, cancellable) {
        return new Promise((resolve, reject) => {
            file.load_contents_async(cancellable, (src, res) => {
                try {
                    const [ok, bytes] = src.load_contents_finish(res);
                    resolve(ok ? bytes : null);
                } catch (e) {
                    reject(e);
                }
            });
        });
    }

    _replaceContentsAsync(file, bytes, cancellable) {
        return new Promise((resolve, reject) => {
            file.replace_contents_async(
                bytes,
                null,
                false,
                Gio.FileCreateFlags.REPLACE_DESTINATION,
                cancellable,
                (src, res) => {
                    try {
                        src.replace_contents_finish(res);
                        resolve(true);
                    } catch (e) {
                        reject(e);
                    }
                }
            );
        });
    }

    _enumerateChildrenAsync(dir, attrs, cancellable) {
        return new Promise((resolve, reject) => {
            dir.enumerate_children_async(
                attrs,
                Gio.FileQueryInfoFlags.NONE,
                GLib.PRIORITY_DEFAULT,
                cancellable,
                (src, res) => {
                    try {
                        resolve(src.enumerate_children_finish(res));
                    } catch (e) {
                        reject(e);
                    }
                }
            );
        });
    }

    _nextFilesAsync(enumerator, count, cancellable) {
        return new Promise((resolve, reject) => {
            enumerator.next_files_async(
                count,
                GLib.PRIORITY_DEFAULT,
                cancellable,
                (src, res) => {
                    try {
                        resolve(src.next_files_finish(res) || []);
                    } catch (e) {
                        reject(e);
                    }
                }
            );
        });
    }

    _closeEnumeratorAsync(enumerator) {
        if (!enumerator)
            return;
        try {
            enumerator.close_async(GLib.PRIORITY_DEFAULT, null, (src, res) => {
                try { src.close_finish(res); } catch (_e) { /* ignore */ }
            });
        } catch (_e) {
            // Ignore already closed enumerator
        }
    }

    _trashFileAsync(file, cancellable) {
        return new Promise((resolve, reject) => {
            file.trash_async(GLib.PRIORITY_DEFAULT, cancellable, (src, res) => {
                try {
                    resolve(src.trash_finish(res));
                } catch (e) {
                    reject(e);
                }
            });
        });
    }

    _deleteFileAsync(file, cancellable) {
        return new Promise((resolve, reject) => {
            file.delete_async(GLib.PRIORITY_DEFAULT, cancellable, (src, res) => {
                try {
                    resolve(src.delete_finish(res));
                } catch (e) {
                    reject(e);
                }
            });
        });
    }

    _moveFileAsync(srcFile, dstFile, cancellable) {
        return new Promise((resolve, reject) => {
            try {
                srcFile.move_async(
                    dstFile,
                    Gio.FileCopyFlags.NONE,
                    GLib.PRIORITY_DEFAULT,
                    cancellable,
                    null,
                    (src, res) => {
                        try {
                            resolve(src.move_finish(res));
                        } catch (e) {
                            reject(e);
                        }
                    }
                );
            } catch (e) {
                reject(e);
            }
        });
    }

    _makeDirAsync(dirFile, cancellable) {
        return new Promise((resolve, reject) => {
            dirFile.make_directory_async(GLib.PRIORITY_DEFAULT, cancellable, (src, res) => {
                try {
                    resolve(src.make_directory_finish(res));
                } catch (e) {
                    reject(e);
                }
            });
        });
    }

    _copyFileAsync(srcFile, dstFile, cancellable) {
        return new Promise((resolve, reject) => {
            try {
                srcFile.copy_async(
                    dstFile,
                    Gio.FileCopyFlags.NONE,
                    GLib.PRIORITY_DEFAULT,
                    cancellable,
                    null,
                    (src, res) => {
                        try {
                            resolve(src.copy_finish(res));
                        } catch (e) {
                            reject(e);
                        }
                    }
                );
            } catch (e) {
                reject(e);
            }
        });
    }

    _queryFileInfoAsync(file, attrs, cancellable) {
        return new Promise((resolve, reject) => {
            file.query_info_async(
                attrs,
                Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS,
                GLib.PRIORITY_DEFAULT,
                cancellable,
                (src, res) => {
                    try {
                        resolve(src.query_info_finish(res));
                    } catch (e) {
                        reject(e);
                    }
                }
            );
        });
    }

    async _copyRecursiveAsync(srcFile, dstFile, cancellable, depth = 0) {
        if (this._destroyed || cancellable?.is_cancelled?.() || depth > 32)
            return false;

        const info = await this._queryFileInfoAsync(srcFile, 'standard::type', cancellable);
        const ftype = info ? info.get_file_type() : Gio.FileType.REGULAR;
        if (ftype !== Gio.FileType.DIRECTORY) {
            await this._copyFileAsync(srcFile, dstFile, cancellable);
            return true;
        }

        // Prevent copying a directory into itself
        const srcPath = srcFile.get_path();
        const dstPath = dstFile.get_path();
        if (srcPath && dstPath && (dstPath === srcPath || dstPath.startsWith(`${srcPath}/`)))
            return false;

        await this._makeDirAsync(dstFile, cancellable);
        let enumerator = null;
        try {
            enumerator = await this._enumerateChildrenAsync(srcFile, 'standard::name', cancellable);
            while (!this._destroyed && !cancellable?.is_cancelled?.()) {
                const batch = await this._nextFilesAsync(enumerator, 64, cancellable);
                if (!batch || batch.length === 0)
                    break;
                for (const childInfo of batch) {
                    if (this._destroyed || cancellable?.is_cancelled?.())
                        return false;
                    const childName = childInfo.get_name();
                    if (!childName)
                        continue;
                    await this._copyRecursiveAsync(
                        srcFile.get_child(childName),
                        dstFile.get_child(childName),
                        cancellable,
                        depth + 1
                    );
                }
            }
        } finally {
            this._closeEnumeratorAsync(enumerator);
        }
        return true;
    }

    async _loadPositionsAsync() {
        this._positions = {};
        const cancellable = this._ioCancellable;
        try {
            const file = Gio.File.new_for_path(this._stateFilePath);
            const bytes = await this._loadContentsAsync(file, cancellable);
            if (this._destroyed || cancellable?.is_cancelled?.())
                return;
            if (!bytes)
                return;
            const text = new TextDecoder('utf-8').decode(bytes);
            const parsed = JSON.parse(text);
            if (parsed && typeof parsed.positions === 'object' && parsed.positions !== null)
                this._positions = parsed.positions;
        } catch (e) {
            if (!this._isCancelledError(e) &&
                !(typeof e.matches === 'function' && e.matches(Gio.IOErrorEnum, Gio.IOErrorEnum.NOT_FOUND)))
                logError(e, '[Aero7-Glass] Could not load desktop icon positions');
            this._positions = {};
        } finally {
            this._positionsLoaded = true;
        }
    }

    _savePositions() {
        if (this._destroyed)
            return;
        if (this._savePositionsTimerId) {
            GLib.Source.remove(this._savePositionsTimerId);
            this._savePositionsTimerId = 0;
        }
        this._savePositionsTimerId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 150, () => {
            this._savePositionsTimerId = 0;
            if (!this._destroyed)
                this._savePositionsNowAsync().catch(() => {});
            return GLib.SOURCE_REMOVE;
        });
    }

    async _savePositionsNowAsync() {
        const cancellable = this._ioCancellable;
        try {
            if (!this._stateDirEnsured) {
                const dir = GLib.path_get_dirname(this._stateFilePath);
                GLib.mkdir_with_parents(dir, 0o755);
                this._stateDirEnsured = true;
            }
            const payload = JSON.stringify({
                version: 1,
                positions: this._positions,
            }, null, 2);
            const bytes = new TextEncoder().encode(payload);
            const file = Gio.File.new_for_path(this._stateFilePath);
            await this._replaceContentsAsync(file, bytes, cancellable);
        } catch (e) {
            if (!this._isCancelledError(e))
                logError(e, '[Aero7-Glass] Could not save desktop icon positions');
        }
    }

    async _countTrashItemsAsync(cancellable) {
        let enumerator = null;
        try {
            const trash = Gio.File.new_for_uri('trash:///');
            enumerator = await this._enumerateChildrenAsync(trash, 'standard::name', cancellable);
            if (this._destroyed || cancellable?.is_cancelled?.())
                return 0;
            const batch = await this._nextFilesAsync(enumerator, 1, cancellable);
            if (batch.length > 0)
                return batch.length;
        } catch (_e) {
            // Fall through to direct filesystem Trash/files probe
        } finally {
            this._closeEnumeratorAsync(enumerator);
        }

        // Fallback count on ~/.local/share/Trash/files for direct filesystem trash moves
        let fsEnumerator = null;
        try {
            const trashFsPath = this._trashFilesDirPath || GLib.build_filenamev([GLib.get_user_data_dir(), 'Trash', 'files']);
            if (!GLib.file_test(trashFsPath, GLib.FileTest.IS_DIR))
                return 0;
            const trashFsDir = Gio.File.new_for_path(trashFsPath);
            fsEnumerator = await this._enumerateChildrenAsync(trashFsDir, 'standard::name', cancellable);
            if (this._destroyed || cancellable?.is_cancelled?.())
                return 0;
            const fsBatch = await this._nextFilesAsync(fsEnumerator, 1, cancellable);
            return fsBatch.length > 0 ? fsBatch.length : 0;
        } catch (_e) {
            return 0;
        } finally {
            this._closeEnumeratorAsync(fsEnumerator);
        }
    }

    _getBoolSetting(key, fallback = false) {
        try {
            return this._settings.get_boolean(key);
        } catch (_e) {
            return fallback;
        }
    }

    _parseCustomIcons() {
        try {
            const raw = this._settings.get_string('desktop-custom-icons');
            if (!raw || typeof raw !== 'string')
                return {};
            const parsed = JSON.parse(raw);
            if (parsed && typeof parsed === 'object' && !Array.isArray(parsed))
                return parsed;
        } catch (_e) {
            // Malformed JSON safely falls back to default icons
        }
        return {};
    }

    _resolveSystemIcon(customKey, defaultIconName, customMap = null) {
        const map = customMap || this._parseCustomIcons();
        const rawVal = map?.[customKey];
        const val = typeof rawVal === 'string' ? rawVal.trim() : '';
        if (!val)
            return { iconName: defaultIconName, gicon: null };

        if (val.startsWith('/') || val.startsWith('file://')) {
            try {
                const file = val.startsWith('file://')
                    ? Gio.File.new_for_uri(val)
                    : Gio.File.new_for_path(val);
                if (file && file.query_exists(null))
                    return { iconName: defaultIconName, gicon: new Gio.FileIcon({ file }) };
            } catch (_e) {
                // Fall back to default icon when custom file is unreadable
            }
            return { iconName: defaultIconName, gicon: null };
        }

        return { iconName: val, gicon: null };
    }

    async _scanDesktop(cancellable, gen) {
        const fileItems = [];
        let enumerator = null;
        try {
            const deskDir = Gio.File.new_for_path(this._desktopDirPath);
            enumerator = await this._enumerateChildrenAsync(
                deskDir,
                'standard::name,standard::display-name,standard::type,standard::icon,standard::size,standard::is-hidden,standard::content-type,time::modified,metadata::trusted',
                cancellable
            );
            while (!this._destroyed && gen === this._scanGen && !cancellable?.is_cancelled?.()) {
                const batch = await this._nextFilesAsync(enumerator, 64, cancellable);
                if (!batch || batch.length === 0)
                    break;
                for (const info of batch) {
                    const rawName = info.get_name();
                    if (!rawName || rawName.startsWith('.') || info.get_is_hidden() || rawName.endsWith('~'))
                        continue;

                    const fullPath = GLib.build_filenamev([this._desktopDirPath, rawName]);
                    const ftype = info.get_file_type();
                    const isDir = ftype === Gio.FileType.DIRECTORY;
                    const isDesktopFile = !isDir && rawName.endsWith('.desktop');

                    let displayName = info.get_display_name() || rawName;
                    let gicon = info.get_icon();
                    let iconName = isDir ? 'folder' : 'text-x-generic';
                    let desktopAppInfo = null;
                    let isTrustedDesktop = false;

                    if (isDesktopFile) {
                        try {
                            const trustedAttr = info.get_attribute_string('metadata::trusted');
                            isTrustedDesktop = trustedAttr === 'true' ||
                                GLib.file_test(fullPath, GLib.FileTest.IS_EXECUTABLE);
                            desktopAppInfo = Gio.DesktopAppInfo.new_from_filename(fullPath);
                            if (desktopAppInfo) {
                                displayName = desktopAppInfo.get_name() || displayName.replace(/\.desktop$/i, '');
                                gicon = desktopAppInfo.get_icon() || gicon;
                            }
                        } catch (_e) {
                            displayName = displayName.replace(/\.desktop$/i, '');
                        }
                    }

                    const ext = isDir ? '' : (rawName.includes('.') ? rawName.split('.').pop().toLowerCase() : '');
                    fileItems.push({
                        id: `file:${rawName}`,
                        kind: 'file',
                        rawName,
                        path: fullPath,
                        name: displayName,
                        iconName,
                        gicon,
                        desktopAppInfo,
                        isTrustedDesktop,
                        isDir,
                        isShortcut: isDesktopFile || ftype === Gio.FileType.SYMBOLIC_LINK,
                        size: info.get_size() || 0,
                        mtime: info.get_attribute_uint64('time::modified') || 0,
                        contentType: info.get_content_type() || ext,
                        typeRank: isDir ? 1 : (isDesktopFile ? 2 : 3),
                        sortKey: displayName.toLowerCase(),
                    });
                }
            }
        } catch (e) {
            if (!this._isCancelledError(e) &&
                !(typeof e.matches === 'function' && e.matches(Gio.IOErrorEnum, Gio.IOErrorEnum.NOT_FOUND)))
                logError(e, '[Aero7-Glass] Failed scanning Desktop directory');
        } finally {
            this._closeEnumeratorAsync(enumerator);
        }
        return fileItems;
    }

    async _scanItemsAsync(cancellable, gen) {
        const [trashCount, desktopFiles] = await Promise.all([
            this._countTrashItemsAsync(cancellable),
            this._scanDesktop(cancellable, gen),
        ]);
        if (this._destroyed || gen !== this._scanGen || cancellable?.is_cancelled?.())
            return null;

        this._trashCount = trashCount;
        const customIcons = this._parseCustomIcons();
        const items = [];

        // 1. Virtual Windows 7 system desktop icons (Computer, Home, Network, Recycle Bin, Control Panel)
        if (this._getBoolSetting('desktop-show-computer', true)) {
            const ico = this._resolveSystemIcon('computer', 'computer', customIcons);
            items.push({
                id: 'sys:computer',
                kind: 'virtual',
                name: this._t('desktop.computer'),
                iconName: ico.iconName,
                gicon: ico.gicon,
                isDir: false,
                isShortcut: false,
                size: 0,
                mtime: 0,
                typeRank: 0,
                sortKey: '00_computer',
            });
        }
        if (this._getBoolSetting('desktop-show-home', true)) {
            const ico = this._resolveSystemIcon('home', 'user-home', customIcons);
            items.push({
                id: 'sys:home',
                kind: 'virtual',
                name: this._t('desktop.home'),
                iconName: ico.iconName,
                gicon: ico.gicon,
                isDir: false,
                isShortcut: false,
                size: 0,
                mtime: 0,
                typeRank: 0,
                sortKey: '01_home',
            });
        }
        if (this._getBoolSetting('desktop-show-network', false)) {
            const ico = this._resolveSystemIcon('network', 'network-workgroup', customIcons);
            items.push({
                id: 'sys:network',
                kind: 'virtual',
                name: this._t('start.network'),
                iconName: ico.iconName,
                gicon: ico.gicon,
                isDir: false,
                isShortcut: false,
                size: 0,
                mtime: 0,
                typeRank: 0,
                sortKey: '02_network',
            });
        }
        if (this._getBoolSetting('desktop-show-trash', true)) {
            const trashFull = this._trashCount > 0;
            const ico = this._resolveSystemIcon(
                trashFull ? 'trash_full' : 'trash_empty',
                trashFull ? 'user-trash-full' : 'user-trash',
                customIcons
            );
            items.push({
                id: 'sys:trash',
                kind: 'virtual',
                name: this._t('desktop.trash'),
                iconName: ico.iconName,
                gicon: ico.gicon,
                isDir: false,
                isShortcut: false,
                size: 0,
                mtime: 0,
                typeRank: 0,
                sortKey: '03_trash',
            });
        }
        if (this._getBoolSetting('desktop-show-control-panel', true)) {
            items.push({
                id: 'sys:controlpanel',
                kind: 'virtual',
                name: this._t('desktop.controlPanel'),
                iconName: 'preferences-system',
                gicon: null,
                isDir: false,
                isShortcut: false,
                size: 0,
                mtime: 0,
                typeRank: 0,
                sortKey: '04_controlpanel',
            });
        }

        // 2. Real files, folders, and .desktop launchers in ~/Desktop (or ~/桌面)
        items.push(...desktopFiles);
        return items;
    }

    refresh(_forceRebuild = false) {
        if (this._destroyed || !this._tilesLayer)
            return;
        if (this._refreshTimerId) {
            GLib.Source.remove(this._refreshTimerId);
            this._refreshTimerId = 0;
        }

        const gen = ++this._scanGen;
        const cancellable = this._ioCancellable;
        this._recomputeWorkArea();
        this._scanItemsAsync(cancellable, gen).then((items) => {
            if (this._destroyed || !this._tilesLayer || gen !== this._scanGen || !items)
                return;
            this._applyScannedItems(items);
        }).catch((e) => {
            if (!this._isCancelledError(e))
                logError(e, '[Aero7-Glass] Desktop icons async refresh failed');
        });
    }

    _applyScannedItems(items) {
        if (this._destroyed || !this._tilesLayer)
            return;

        this._items = items;
        this._itemMap.clear();
        for (const item of this._items)
            this._itemMap.set(item.id, item);

        // Prune stale selections & cut items
        for (const id of [...this._selectedIds]) {
            if (!this._itemMap.has(id))
                this._selectedIds.delete(id);
        }
        for (const id of [...this._cutIds]) {
            if (!this._itemMap.has(id))
                this._cutIds.delete(id);
        }

        // Rebuild tile actors cleanly
        this._tilesLayer.destroy_all_children();
        this._tileMap.clear();

        for (const item of this._items) {
            const tileObj = this._createTile(item);
            this._tilesLayer.add_child(tileObj.actor);
            this._tileMap.set(item.id, tileObj);
        }

        this._ensurePositionsAssigned();
        this._layoutAllTiles(false);
        this._syncSelectionStyles();
        this._ensureZOrder();

        if (this._pendingRenameItemId) {
            const targetId = this._pendingRenameItemId;
            const pendingItem = this._itemMap.get(targetId);
            if (pendingItem && pendingItem.kind === 'file') {
                this._pendingRenameItemId = null;
                if (this._pendingRenameIdleId) {
                    GLib.Source.remove(this._pendingRenameIdleId);
                    this._pendingRenameIdleId = 0;
                }
                this._pendingRenameIdleId = GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
                    this._pendingRenameIdleId = 0;
                    if (!this._destroyed && this._itemMap.get(targetId) === pendingItem)
                        this._startInlineRename(pendingItem);
                    return GLib.SOURCE_REMOVE;
                });
            }
        }
    }

    _getTileHeight(tileObj) {
        const metrics = this._grid.metrics;
        return tileObj?.actor?.height || metrics.tileMinH || metrics.tileH;
    }

    _createTile(item) {
        const metrics = this._grid.metrics;
        const tileMinH = metrics.tileMinH || metrics.tileH;

        const tile = new St.BoxLayout({
            style_class: 'aero7-desktop-tile',
            orientation: Clutter.Orientation.VERTICAL,
            reactive: true,
            track_hover: true,
            width: metrics.tileW,
            style: `min-height: ${tileMinH}px; max-height: ${metrics.tileH}px;`,
            clip_to_allocation: true,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.START,
        });
        if (this._selectedIds.has(item.id))
            tile.add_style_class_name('selected');

        const iconWrapSize = metrics.iconStageSize || metrics.iconSize;
        const iconWrap = new St.Widget({
            style_class: 'aero7-desktop-icon-wrap',
            layout_manager: new Clutter.BinLayout(),
            width: iconWrapSize,
            height: iconWrapSize,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
        });

        const iconProps = {
            icon_size: metrics.iconSize,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
        };
        if (item.gicon)
            iconProps.gicon = item.gicon;
        else
            iconProps.icon_name = item.iconName || 'text-x-generic';

        const icon = new St.Icon(iconProps);
        iconWrap.add_child(icon);

        if (item.isShortcut) {
            if (!this._shortcutArrowGIcon)
                this._shortcutArrowGIcon = this._resolveShortcutArrowGIcon();
            if (this._shortcutArrowGIcon) {
                const badgePx = Math.max(12, Math.min(22, Math.round(metrics.iconSize * 0.36)));
                const badgeIcon = new St.Icon({
                    style_class: 'aero7-desktop-shortcut-badge-img',
                    gicon: this._shortcutArrowGIcon,
                    icon_size: badgePx,
                    x_align: Clutter.ActorAlign.START,
                    y_align: Clutter.ActorAlign.END,
                });
                iconWrap.add_child(badgeIcon);
            } else {
                const badge = new St.Label({
                    style_class: 'aero7-desktop-shortcut-badge',
                    text: '↗',
                    x_align: Clutter.ActorAlign.START,
                    y_align: Clutter.ActorAlign.END,
                });
                iconWrap.add_child(badge);
            }
        }

        tile.add_child(iconWrap);

        const labelClasses = [
            'aero7-desktop-label',
            metrics.labelClass,
            this._grid.densityLabelClass,
        ].filter(Boolean).join(' ');
        const label = new St.Label({
            style_class: labelClasses,
            text: item.name,
            x_expand: true,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.START,
        });
        label.clutter_text.line_wrap = true;
        label.clutter_text.line_wrap_mode = Pango.WrapMode.WORD_CHAR;
        label.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        label.clutter_text.line_alignment = Pango.Alignment.CENTER;
        tile.add_child(label);

        tile.connect('button-press-event', (_actor, event) => this._onTilePress(item, event));

        return { actor: tile, icon, label, item };
    }

    // === Grid Math & Slot Assignment ===

    _cellToPixels(col, row) {
        const { metrics } = this._grid;
        const c = Math.max(0, Math.min(col, this._grid.cols - 1));
        const r = Math.max(0, Math.min(row, this._grid.rows - 1));
        return {
            x: this._padX + c * metrics.cellW,
            y: this._padY + r * metrics.cellH,
        };
    }

    _pixelsToCell(x, y) {
        const { metrics, cols, rows } = this._grid;
        const col = Math.max(0, Math.min(cols - 1, Math.round((x - this._padX) / metrics.cellW)));
        const row = Math.max(0, Math.min(rows - 1, Math.round((y - this._padY) / metrics.cellH)));
        return { col, row };
    }

    _clampPixels(x, y) {
        const { metrics } = this._grid;
        const maxX = Math.max(this._padX, this._workArea.width - metrics.tileW - 4);
        const maxY = Math.max(this._padY, this._workArea.height - metrics.tileH - 4);
        return {
            x: Math.round(Math.max(4, Math.min(maxX, x))),
            y: Math.round(Math.max(4, Math.min(maxY, y))),
        };
    }

    _cellKey(col, row) {
        return `${col},${row}`;
    }

    _findNearestFreeCell(prefCol, prefRow, occupied) {
        const { cols, rows } = this._grid;
        const c0 = Math.max(0, Math.min(cols - 1, prefCol));
        const r0 = Math.max(0, Math.min(rows - 1, prefRow));
        if (!occupied.has(this._cellKey(c0, r0)))
            return { col: c0, row: r0 };

        let best = null;
        let bestDist = Infinity;
        for (let c = 0; c < cols; c++) {
            for (let r = 0; r < rows; r++) {
                if (occupied.has(this._cellKey(c, r)))
                    continue;
                const dist = (c - c0) * (c - c0) + (r - r0) * (r - r0);
                if (dist < bestDist) {
                    bestDist = dist;
                    best = { col: c, row: r };
                }
            }
        }
        return best || { col: c0, row: r0 };
    }

    _findFirstFreeColumnCell(occupied) {
        const { cols, rows } = this._grid;
        for (let c = 0; c < cols; c++) {
            for (let r = 0; r < rows; r++) {
                if (!occupied.has(this._cellKey(c, r)))
                    return { col: c, row: r };
            }
        }
        return { col: 0, row: 0 };
    }

    _ensurePositionsAssigned() {
        const autoArrange = this._settings.get_boolean('desktop-auto-arrange');
        const alignGrid = this._settings.get_boolean('desktop-align-to-grid');
        let changed = false;

        if (autoArrange) {
            const { cols, rows } = this._grid;
            let idx = 0;
            for (const item of this._items) {
                const col = Math.min(cols - 1, Math.floor(idx / rows));
                const row = idx % rows;
                const px = this._cellToPixels(col, row);
                this._positions[item.id] = { col, row, x: px.x, y: px.y };
                idx++;
            }
            this._savePositions();
            return;
        }

        const occupied = new Set();
        const unassigned = [];

        // First validate existing saved coordinates
        for (const item of this._items) {
            const saved = this._positions[item.id];
            if (saved && Number.isFinite(saved.col) && Number.isFinite(saved.row)) {
                const c = Math.max(0, Math.min(this._grid.cols - 1, Math.round(saved.col)));
                const r = Math.max(0, Math.min(this._grid.rows - 1, Math.round(saved.row)));
                if (alignGrid) {
                    const free = this._findNearestFreeCell(c, r, occupied);
                    occupied.add(this._cellKey(free.col, free.row));
                    const px = this._cellToPixels(free.col, free.row);
                    if (free.col !== saved.col || free.row !== saved.row || px.x !== saved.x || px.y !== saved.y) {
                        this._positions[item.id] = { col: free.col, row: free.row, x: px.x, y: px.y };
                        changed = true;
                    }
                } else {
                    const clamped = this._clampPixels(saved.x ?? this._cellToPixels(c, r).x, saved.y ?? this._cellToPixels(c, r).y);
                    const cell = this._pixelsToCell(clamped.x, clamped.y);
                    occupied.add(this._cellKey(cell.col, cell.row));
                    if (clamped.x !== saved.x || clamped.y !== saved.y) {
                        this._positions[item.id] = { col: cell.col, row: cell.row, x: clamped.x, y: clamped.y };
                        changed = true;
                    }
                }
            } else {
                unassigned.push(item);
            }
        }

        // Assign Win7 column-first slots to newly discovered icons
        for (const item of unassigned) {
            const slot = this._findFirstFreeColumnCell(occupied);
            occupied.add(this._cellKey(slot.col, slot.row));
            const px = this._cellToPixels(slot.col, slot.row);
            this._positions[item.id] = { col: slot.col, row: slot.row, x: px.x, y: px.y };
            changed = true;
        }

        if (changed)
            this._savePositions();
    }

    _layoutAllTiles(animate = false) {
        const alignGrid = this._settings.get_boolean('desktop-align-to-grid') || this._settings.get_boolean('desktop-auto-arrange');
        for (const item of this._items) {
            const tileObj = this._tileMap.get(item.id);
            const pos = this._positions[item.id];
            if (!tileObj || !pos)
                continue;

            let targetX = pos.x;
            let targetY = pos.y;
            if (alignGrid) {
                const px = this._cellToPixels(pos.col, pos.row);
                targetX = px.x;
                targetY = px.y;
                pos.x = targetX;
                pos.y = targetY;
            } else {
                const clamped = this._clampPixels(targetX, targetY);
                targetX = clamped.x;
                targetY = clamped.y;
            }

            if (animate) {
                tileObj.actor.remove_all_transitions();
                tileObj.actor.ease({
                    x: targetX,
                    y: targetY,
                    duration: 140,
                    mode: Clutter.AnimationMode.EASE_OUT_QUAD,
                });
            } else {
                tileObj.actor.set_position(targetX, targetY);
            }
        }
    }

    // === Selection Helpers ===

    _syncSelectionStyles() {
        for (const [id, tileObj] of this._tileMap.entries()) {
            if (this._selectedIds.has(id))
                tileObj.actor.add_style_class_name('selected');
            else
                tileObj.actor.remove_style_class_name('selected');

            if (this._cutIds.has(id)) {
                tileObj.actor.add_style_class_name('aero7-desktop-tile-cut');
                tileObj.actor.opacity = 128;
            } else {
                tileObj.actor.remove_style_class_name('aero7-desktop-tile-cut');
                tileObj.actor.opacity = 255;
            }
        }
    }

    _clearCutState() {
        if (this._cutIds.size === 0)
            return;
        this._cutIds.clear();
        this._syncSelectionStyles();
    }

    _selectRangeTo(targetId, keepExisting = false) {
        const coords = this._getOrderedItemCoords();
        if (coords.length === 0)
            return;
        const anchorId = (this._selectionAnchorId && this._itemMap.has(this._selectionAnchorId))
            ? this._selectionAnchorId
            : ((this._focusItemId && this._itemMap.has(this._focusItemId)) ? this._focusItemId : targetId);
        const idxA = coords.findIndex(c => c.id === anchorId);
        const idxB = coords.findIndex(c => c.id === targetId);
        if (idxA < 0 || idxB < 0) {
            if (!keepExisting)
                this._selectedIds.clear();
            this._selectedIds.add(targetId);
            this._selectionAnchorId = anchorId;
            this._focusItemId = targetId;
            return;
        }
        const start = Math.min(idxA, idxB);
        const end = Math.max(idxA, idxB);
        if (!keepExisting)
            this._selectedIds.clear();
        for (let i = start; i <= end; i++)
            this._selectedIds.add(coords[i].id);
        this._selectionAnchorId = anchorId;
        this._focusItemId = targetId;
    }

    _resetTypeAhead() {
        this._typeAheadBuffer = '';
        if (this._typeAheadResetTimer) {
            try { GLib.Source.remove(this._typeAheadResetTimer); } catch (_e) { /* ignore */ }
            this._typeAheadResetTimer = 0;
        }
    }

    _handleTypeAheadKey(event) {
        const ch = typeof event.get_key_unicode === 'function' ? event.get_key_unicode() : '';
        if (!ch || ch.length !== 1 || ch.charCodeAt(0) < 0x20)
            return false;
        if (ch === ' ' && this._typeAheadBuffer.length === 0)
            return false;

        const lowerCh = ch.toLowerCase();
        const prevBuf = this._typeAheadBuffer;
        this._typeAheadBuffer = prevBuf + lowerCh;

        if (this._typeAheadResetTimer) {
            try { GLib.Source.remove(this._typeAheadResetTimer); } catch (_e) { /* ignore */ }
            this._typeAheadResetTimer = 0;
        }
        this._typeAheadResetTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, TYPEAHEAD_RESET_MS, () => {
            this._typeAheadResetTimer = 0;
            this._typeAheadBuffer = '';
            return GLib.SOURCE_REMOVE;
        });

        const coords = this._getOrderedItemCoords();
        if (coords.length === 0)
            return false;

        const labelFor = (id) => {
            const it = this._itemMap.get(id);
            return String(it?.label || it?.rawName || '').trim().toLowerCase();
        };

        const curIdx = this._focusItemId ? coords.findIndex(c => c.id === this._focusItemId) : -1;
        const findPrefix = (prefix, startAfterCurrent = false) => {
            const total = coords.length;
            const start = startAfterCurrent && curIdx >= 0 ? (curIdx + 1) % total : 0;
            for (let step = 0; step < total; step++) {
                const cand = coords[(start + step) % total];
                if (labelFor(cand.id).startsWith(prefix))
                    return cand.id;
            }
            return null;
        };

        let matchedId = findPrefix(this._typeAheadBuffer, false);
        // Win7 DefView behavior: pressing the same starting letter repeatedly cycles matching icons
        if (!matchedId && this._typeAheadBuffer.length > 1 && [...this._typeAheadBuffer].every(c => c === lowerCh)) {
            this._typeAheadBuffer = lowerCh;
            matchedId = findPrefix(lowerCh, true);
        }
        if (!matchedId)
            return false;

        this._selectedIds.clear();
        this._selectedIds.add(matchedId);
        this._focusItemId = matchedId;
        this._selectionAnchorId = matchedId;
        this._syncSelectionStyles();
        return true;
    }

    _onDesktopScroll(event) {
        if (this._destroyed || !this._settings.get_boolean('enable-desktop-icons'))
            return Clutter.EVENT_PROPAGATE;
        const mods = event.get_state?.() ?? 0;
        if (!(mods & Clutter.ModifierType.CONTROL_MASK))
            return Clutter.EVENT_PROPAGATE;

        let step = 0;
        const dir = event.get_scroll_direction?.();
        if (dir === Clutter.ScrollDirection.UP) {
            step = 1;
        } else if (dir === Clutter.ScrollDirection.DOWN) {
            step = -1;
        } else if (dir === Clutter.ScrollDirection.SMOOTH) {
            const [, dy] = event.get_scroll_delta?.() || [0, 0];
            if (dy < -0.05)
                step = 1;
            else if (dy > 0.05)
                step = -1;
        }
        if (step === 0)
            return Clutter.EVENT_STOP;

        const nowUs = GLib.get_monotonic_time();
        if ((nowUs - this._lastSizeScrollUs) < 140000)
            return Clutter.EVENT_STOP;
        this._lastSizeScrollUs = nowUs;

        const curSize = this._settings.get_string('desktop-icon-size') || 'medium';
        const curIdx = ICON_SIZE_CYCLE.indexOf(curSize);
        const safeIdx = curIdx >= 0 ? curIdx : 1;
        const nextIdx = Math.max(0, Math.min(ICON_SIZE_CYCLE.length - 1, safeIdx + step));
        if (nextIdx !== safeIdx)
            this._settings.set_string('desktop-icon-size', ICON_SIZE_CYCLE[nextIdx]);
        return Clutter.EVENT_STOP;
    }

    _clearSelection() {
        if (this._selectedIds.size === 0)
            return;
        this._selectedIds.clear();
        this._syncSelectionStyles();
    }

    _focusDesktop() {
        try {
            if (typeof global.display.unset_input_focus === 'function') {
                global.display.unset_input_focus(global.get_current_time());
                this._layer?.grab_key_focus();
            }
        } catch (_e) {
            // Never trap stage key focus if unset_input_focus is unsupported
        }
    }

    // === Tile Pointer Press, Double-Click & Smooth 60fps Drag-and-Drop ===

    _onTilePress(item, event) {
        this._closeContextMenu();
        const button = event.get_button();
        const state = event.get_state();
        const ctrl = Boolean(state & Clutter.ModifierType.CONTROL_MASK);
        const shift = Boolean(state & Clutter.ModifierType.SHIFT_MASK);
        const [sx, sy] = event.get_coords();

        if (button === 3) {
            if (!this._selectedIds.has(item.id)) {
                this._selectedIds.clear();
                this._selectedIds.add(item.id);
                this._focusItemId = item.id;
                this._selectionAnchorId = item.id;
                this._syncSelectionStyles();
            }
            this._openIconContextMenu(item, sx, sy);
            return Clutter.EVENT_STOP;
        }

        if (button !== 1)
            return Clutter.EVENT_PROPAGATE;
        if (!this._settings.get_boolean('enable-desktop-icons')) {
            this._focusDesktop();
            return Clutter.EVENT_STOP;
        }

        // Double-click detection (Clutter 17 removed event.get_click_count(); use monotonic timer + distance)
        const now = GLib.get_monotonic_time() / 1000;
        const clickCount = typeof event.get_click_count === 'function' ? event.get_click_count() : 1;
        const isDouble = !ctrl && !shift && (
            clickCount >= 2 ||
            (this._lastClickId === item.id &&
                (now - this._lastClickTime) <= DOUBLE_CLICK_MS &&
                Math.hypot(sx - this._lastClickX, sy - this._lastClickY) <= 12)
        );
        this._lastClickId = item.id;
        this._focusItemId = item.id;
        this._lastClickTime = now;
        this._lastClickX = sx;
        this._lastClickY = sy;

        if (isDouble) {
            this._lastClickId = null;
            this._lastClickTime = 0;
            this._selectedIds.clear();
            this._selectedIds.add(item.id);
            this._selectionAnchorId = item.id;
            this._syncSelectionStyles();
            this._activateItem(item);
            return Clutter.EVENT_STOP;
        }

        const wasSelected = this._selectedIds.has(item.id);
        if (shift) {
            this._selectRangeTo(item.id, ctrl);
        } else if (ctrl) {
            if (wasSelected) {
                this._selectedIds.delete(item.id);
            } else {
                this._selectedIds.add(item.id);
                this._selectionAnchorId = item.id;
            }
        } else if (!wasSelected) {
            this._selectedIds.clear();
            this._selectedIds.add(item.id);
            this._selectionAnchorId = item.id;
        } else {
            this._selectionAnchorId = item.id;
        }
        this._syncSelectionStyles();
        this._focusDesktop();

        // Prepare drag state for all currently selected items (if item remains selected)
        if (!this._selectedIds.has(item.id))
            return Clutter.EVENT_STOP;

        const dragIds = [...this._selectedIds];
        const origins = new Map();
        for (const id of dragIds) {
            const tileObj = this._tileMap.get(id);
            if (tileObj)
                origins.set(id, { x: tileObj.actor.x, y: tileObj.actor.y });
        }

        this._cancelActivePointerOp();
        this._dragState = {
            primaryId: item.id,
            wasSelectedBeforePress: wasSelected,
            ctrl,
            startStageX: sx,
            startStageY: sy,
            active: false,
            dragIds,
            origins,
            ghosts: new Map(),
        };
        this._stageCaptureId = global.stage.connect('captured-event', (_stage, ev) => this._onStageCapturedEvent(ev));
        return Clutter.EVENT_STOP;
    }

    _onDesktopPress(event) {
        this._closeContextMenu();
        const button = event.get_button();
        const [sx, sy] = event.get_coords();

        if (button === 3) {
            this._clearSelection();
            this._openDesktopContextMenu(sx, sy);
            return Clutter.EVENT_STOP;
        }

        if (button !== 1)
            return Clutter.EVENT_PROPAGATE;
        if (!this._settings.get_boolean('enable-desktop-icons')) {
            this._focusDesktop();
            return Clutter.EVENT_STOP;
        }

        const state = event.get_state();
        const ctrl = Boolean(state & Clutter.ModifierType.CONTROL_MASK);
        if (!ctrl)
            this._clearSelection();
        this._focusDesktop();

        const lx = sx - this._workArea.x;
        const ly = sy - this._workArea.y;

        this._cancelActivePointerOp();
        this._marqueeState = {
            startX: lx,
            startY: ly,
            active: false,
            baseSelection: ctrl ? new Set(this._selectedIds) : new Set(),
        };
        this._stageCaptureId = global.stage.connect('captured-event', (_stage, ev) => this._onStageCapturedEvent(ev));
        return Clutter.EVENT_STOP;
    }

    _onStageCapturedEvent(event) {
        if (this._destroyed) {
            this._cancelActivePointerOp();
            return Clutter.EVENT_PROPAGATE;
        }

        const evType = event.type();

        if (evType === Clutter.EventType.KEY_PRESS) {
            if (event.get_key_symbol() === Clutter.KEY_Escape) {
                this._cancelActivePointerOp();
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        }

        if (this._dragState) {
            if (evType === Clutter.EventType.MOTION) {
                const [sx, sy] = event.get_coords();
                this._updateIconDrag(sx, sy);
                return Clutter.EVENT_STOP;
            }
            if (evType === Clutter.EventType.BUTTON_RELEASE && event.get_button() === 1) {
                const [sx, sy] = event.get_coords();
                this._finishIconDrag(sx, sy);
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        }

        if (this._marqueeState) {
            if (evType === Clutter.EventType.MOTION) {
                const [sx, sy] = event.get_coords();
                this._updateMarquee(sx - this._workArea.x, sy - this._workArea.y);
                return Clutter.EVENT_STOP;
            }
            if (evType === Clutter.EventType.BUTTON_RELEASE && event.get_button() === 1) {
                this._finishMarquee();
                return Clutter.EVENT_STOP;
            }
        }

        return Clutter.EVENT_PROPAGATE;
    }

    _beginVisualDrag() {
        const ds = this._dragState;
        if (!ds || ds.active)
            return;
        ds.active = true;

        this._dragGhostLayer = new St.Widget({
            x: this._workArea.x,
            y: this._workArea.y,
            width: this._workArea.width,
            height: this._workArea.height,
            reactive: false,
        });
        Main.uiGroup.add_child(this._dragGhostLayer);

        const metrics = this._grid.metrics;
        for (const id of ds.dragIds) {
            const tileObj = this._tileMap.get(id);
            const item = this._itemMap.get(id);
            const orig = ds.origins.get(id);
            if (!tileObj || !item || !orig)
                continue;

            tileObj.actor.opacity = 110;

            // Create crisp translucent floating ghost replica matching actual tile height
            const ghostH = Math.round(this._getTileHeight(tileObj));
            const ghost = new St.BoxLayout({
                style_class: 'aero7-desktop-tile-ghost',
                orientation: Clutter.Orientation.VERTICAL,
                reactive: false,
                width: metrics.tileW,
                height: ghostH,
                opacity: 205,
                clip_to_allocation: true,
                y_align: Clutter.ActorAlign.START,
                x: orig.x,
                y: orig.y,
            });
            const iconProps = {
                icon_size: metrics.iconSize,
                x_align: Clutter.ActorAlign.CENTER,
                y_align: Clutter.ActorAlign.CENTER,
            };
            if (item.gicon)
                iconProps.gicon = item.gicon;
            else
                iconProps.icon_name = item.iconName || 'text-x-generic';
            ghost.add_child(new St.Icon(iconProps));

            const ghostLabelClasses = [
                'aero7-desktop-label',
                metrics.labelClass,
                this._grid.densityLabelClass,
            ].filter(Boolean).join(' ');
            const lbl = new St.Label({
                style_class: ghostLabelClasses,
                text: item.name,
                x_expand: true,
                x_align: Clutter.ActorAlign.CENTER,
                y_align: Clutter.ActorAlign.START,
            });
            lbl.clutter_text.line_wrap = true;
            lbl.clutter_text.line_wrap_mode = Pango.WrapMode.WORD_CHAR;
            lbl.clutter_text.ellipsize = Pango.EllipsizeMode.END;
            lbl.clutter_text.line_alignment = Pango.Alignment.CENTER;
            ghost.add_child(lbl);

            this._dragGhostLayer.add_child(ghost);
            ds.ghosts.set(id, ghost);
        }
    }

    _findDropTargetAt(localX, localY, dragIds) {
        const dragSet = new Set(dragIds);
        const hasRealFile = dragIds.some(id => this._itemMap.get(id)?.kind === 'file');
        if (!hasRealFile)
            return null;

        const { metrics } = this._grid;
        for (const item of this._items) {
            if (dragSet.has(item.id))
                continue;
            const isValidDrop = item.id === 'sys:trash' || (item.kind === 'file' && item.isDir);
            if (!isValidDrop)
                continue;
            const tileObj = this._tileMap.get(item.id);
            if (!tileObj)
                continue;
            const tx = tileObj.actor.x;
            const ty = tileObj.actor.y;
            const th = this._getTileHeight(tileObj);
            if (localX >= tx && localX <= tx + metrics.tileW && localY >= ty && localY <= ty + th)
                return item;
        }
        return null;
    }

    _setDropTargetHighlight(targetId) {
        if (this._dropTargetId === targetId)
            return;
        if (this._dropTargetId)
            this._tileMap.get(this._dropTargetId)?.actor.remove_style_class_name('drop-target');
        this._dropTargetId = targetId;
        if (this._dropTargetId)
            this._tileMap.get(this._dropTargetId)?.actor.add_style_class_name('drop-target');
    }

    _updateIconDrag(stageX, stageY) {
        const ds = this._dragState;
        if (!ds)
            return;

        const dx = stageX - ds.startStageX;
        const dy = stageY - ds.startStageY;
        if (!ds.active) {
            if (Math.hypot(dx, dy) < DRAG_THRESHOLD_PX)
                return;
            this._beginVisualDrag();
        }

        // Move floating drag ghosts smoothly at 60fps
        for (const [id, ghost] of ds.ghosts.entries()) {
            const orig = ds.origins.get(id);
            if (orig)
                ghost.set_position(Math.round(orig.x + dx), Math.round(orig.y + dy));
        }

        const localX = stageX - this._workArea.x;
        const localY = stageY - this._workArea.y;
        const dropTarget = this._findDropTargetAt(localX, localY, ds.dragIds);
        this._setDropTargetHighlight(dropTarget ? dropTarget.id : null);

        // Show snap-grid slot preview when dragging over empty/regular area with Align-to-Grid enabled
        const alignGrid = this._settings.get_boolean('desktop-align-to-grid') && !this._settings.get_boolean('desktop-auto-arrange');
        if (alignGrid && !dropTarget && ds.dragIds.length === 1) {
            const orig = ds.origins.get(ds.primaryId);
            if (orig) {
                const clamped = this._clampPixels(orig.x + dx, orig.y + dy);
                const cell = this._pixelsToCell(clamped.x, clamped.y);
                const occupied = this._buildOccupiedSetExcluding(ds.dragIds);
                const free = this._findNearestFreeCell(cell.col, cell.row, occupied);
                const px = this._cellToPixels(free.col, free.row);
                const primaryTile = this._tileMap.get(ds.primaryId);
                const snapH = Math.round(this._getTileHeight(primaryTile));
                this._snapPreviewActor.set_position(px.x, px.y);
                this._snapPreviewActor.set_size(this._grid.metrics.tileW, snapH);
                this._snapPreviewActor.show();
            }
        } else {
            this._snapPreviewActor?.hide();
        }
    }

    _buildOccupiedSetExcluding(excludedIds) {
        const ex = new Set(excludedIds);
        const occupied = new Set();
        for (const item of this._items) {
            if (ex.has(item.id))
                continue;
            const pos = this._positions[item.id];
            if (pos)
                occupied.add(this._cellKey(pos.col, pos.row));
        }
        return occupied;
    }

    _finishIconDrag(stageX, stageY) {
        const ds = this._dragState;
        if (!ds)
            return;

        const wasActive = ds.active;
        const dx = stageX - ds.startStageX;
        const dy = stageY - ds.startStageY;
        const localX = stageX - this._workArea.x;
        const localY = stageY - this._workArea.y;
        const dropTarget = wasActive ? this._findDropTargetAt(localX, localY, ds.dragIds) : null;

        this._cleanupDragVisuals();

        if (!wasActive) {
            // Plain click on already-selected item inside multi-selection narrows to single selection
            if (!ds.ctrl && ds.wasSelectedBeforePress && this._selectedIds.size > 1) {
                this._selectedIds.clear();
                this._selectedIds.add(ds.primaryId);
                this._syncSelectionStyles();
            }
            return;
        }

        // 1. Dropped onto Recycle Bin or a Desktop Folder
        if (dropTarget) {
            this._handleDropOntoTarget(ds.dragIds, dropTarget);
            return;
        }

        // 2. Reposition dragged icons on desktop canvas
        const autoArrange = this._settings.get_boolean('desktop-auto-arrange');
        const alignGrid = this._settings.get_boolean('desktop-align-to-grid');

        if (autoArrange) {
            // Reorder within auto-arrange list based on target grid slot index
            const orig = ds.origins.get(ds.primaryId);
            if (orig) {
                const clamped = this._clampPixels(orig.x + dx, orig.y + dy);
                const cell = this._pixelsToCell(clamped.x, clamped.y);
                const targetIdx = Math.max(0, Math.min(this._items.length - 1, cell.col * this._grid.rows + cell.row));
                const draggedSet = new Set(ds.dragIds);
                const moved = this._items.filter(it => draggedSet.has(it.id));
                const rest = this._items.filter(it => !draggedSet.has(it.id));
                const insertAt = Math.min(rest.length, targetIdx);
                this._items = [...rest.slice(0, insertAt), ...moved, ...rest.slice(insertAt)];
                const { cols, rows } = this._grid;
                this._items.forEach((it, idx) => {
                    const col = Math.min(cols - 1, Math.floor(idx / rows));
                    const row = idx % rows;
                    const px = this._cellToPixels(col, row);
                    this._positions[it.id] = { col, row, x: px.x, y: px.y };
                });
                this._savePositions();
                this._layoutAllTiles(true);
            }
            return;
        }

        if (alignGrid) {
            const occupied = this._buildOccupiedSetExcluding(ds.dragIds);
            // Place primary dragged icon first so its slot matches cursor preview faithfully
            const orderedIds = [
                ds.primaryId,
                ...ds.dragIds.filter(id => id !== ds.primaryId),
            ];
            for (const id of orderedIds) {
                const orig = ds.origins.get(id);
                if (!orig)
                    continue;
                const clamped = this._clampPixels(orig.x + dx, orig.y + dy);
                const desiredCell = this._pixelsToCell(clamped.x, clamped.y);
                const free = this._findNearestFreeCell(desiredCell.col, desiredCell.row, occupied);
                occupied.add(this._cellKey(free.col, free.row));
                const px = this._cellToPixels(free.col, free.row);
                this._positions[id] = { col: free.col, row: free.row, x: px.x, y: px.y };
            }
        } else {
            for (const id of ds.dragIds) {
                const orig = ds.origins.get(id);
                if (!orig)
                    continue;
                const clamped = this._clampPixels(orig.x + dx, orig.y + dy);
                const cell = this._pixelsToCell(clamped.x, clamped.y);
                this._positions[id] = { col: cell.col, row: cell.row, x: clamped.x, y: clamped.y };
            }
        }

        this._savePositions();
        this._layoutAllTiles(true);
    }

    _cleanupDragVisuals() {
        if (this._stageCaptureId) {
            try { global.stage.disconnect(this._stageCaptureId); } catch (_e) { /* ignore */ }
            this._stageCaptureId = 0;
        }
        this._setDropTargetHighlight(null);
        this._snapPreviewActor?.hide();
        if (this._dragState) {
            for (const id of this._dragState.dragIds) {
                const tileObj = this._tileMap.get(id);
                if (tileObj)
                    tileObj.actor.opacity = 255;
            }
            this._dragState = null;
        }
        if (this._dragGhostLayer) {
            this._dragGhostLayer.destroy();
            this._dragGhostLayer = null;
        }
    }

    _handleDropOntoTarget(dragIds, targetItem) {
        const realItems = dragIds
            .map(id => this._itemMap.get(id))
            .filter(it => it && it.kind === 'file');
        if (realItems.length === 0)
            return;

        if (targetItem.id === 'sys:trash') {
            this._moveToTrash(realItems);
            return;
        }

        if (targetItem.kind === 'file' && targetItem.isDir) {
            this._moveItemsToDirAsync(realItems, targetItem.path).catch((e) => {
                if (!this._isCancelledError(e))
                    logError(e, `[Aero7-Glass] Failed moving items into ${targetItem.path}`);
            });
        }
    }

    async _moveItemsToDirAsync(realItems, targetDirPath) {
        const cancellable = this._ioCancellable;
        for (const it of realItems) {
            if (this._destroyed || cancellable?.is_cancelled?.())
                return;
            try {
                const src = Gio.File.new_for_path(it.path);
                const dstPath = this._uniqueChildPath(targetDirPath, it.rawName);
                const dst = Gio.File.new_for_path(dstPath);
                await this._moveFileAsync(src, dst, cancellable);
                delete this._positions[it.id];
            } catch (e) {
                if (this._isCancelledError(e))
                    return;
                logError(e, `[Aero7-Glass] Failed moving ${it.path} into ${targetDirPath}`);
            }
        }
        if (!this._destroyed) {
            this._savePositions();
            this.refresh();
        }
    }

    async _moveToTrash(realItems) {
        const cancellable = this._ioCancellable;
        for (const it of realItems) {
            if (this._destroyed || cancellable?.is_cancelled?.())
                return;
            try {
                await this._trashFileAsync(Gio.File.new_for_path(it.path), cancellable);
                delete this._positions[it.id];
            } catch (e) {
                if (this._isCancelledError(e))
                    return;
                logError(e, `[Aero7-Glass] Failed to trash ${it.path}`);
            }
        }
        if (!this._destroyed) {
            this._savePositions();
            this.refresh();
        }
    }

    // === Marquee Rubberband Selection ===

    _updateMarquee(lx, ly) {
        const ms = this._marqueeState;
        if (!ms)
            return;

        const rx = Math.min(ms.startX, lx);
        const ry = Math.min(ms.startY, ly);
        const rw = Math.abs(lx - ms.startX);
        const rh = Math.abs(ly - ms.startY);

        if (!ms.active) {
            if (rw < 5 && rh < 5)
                return;
            ms.active = true;
            this._marqueeActor.show();
        }

        this._marqueeActor.set_position(Math.round(rx), Math.round(ry));
        this._marqueeActor.set_size(Math.max(1, Math.round(rw)), Math.max(1, Math.round(rh)));

        const { metrics } = this._grid;
        const nextSel = new Set(ms.baseSelection);
        for (const [id, tileObj] of this._tileMap.entries()) {
            const tx = tileObj.actor.x;
            const ty = tileObj.actor.y;
            const th = this._getTileHeight(tileObj);
            const intersects = !(
                tx + metrics.tileW < rx ||
                tx > rx + rw ||
                ty + th < ry ||
                ty > ry + rh
            );
            if (intersects)
                nextSel.add(id);
        }
        this._selectedIds = nextSel;
        this._syncSelectionStyles();
    }

    _finishMarquee() {
        if (this._stageCaptureId) {
            try { global.stage.disconnect(this._stageCaptureId); } catch (_e) { /* ignore */ }
            this._stageCaptureId = 0;
        }
        this._marqueeActor?.hide();
        this._marqueeState = null;
    }

    _cancelActivePointerOp() {
        this._cleanupDragVisuals();
        this._finishMarquee();
    }

    // === Keyboard Shortcuts on Desktop ===

    _triggerDesktopShutdown() {
        const nowUs = GLib.get_monotonic_time();
        if (nowUs - this._lastShutdownTriggerUs < 500000)
            return;
        this._lastShutdownTriggerUs = nowUs;

        try {
            if (this._settings.get_boolean('use-classic-shutdown-dialog')) {
                const binPath = GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin', 'aero7-shutdown']);
                if (GLib.file_test(binPath, GLib.FileTest.IS_EXECUTABLE)) {
                    GLib.spawn_async(null, [binPath], null, GLib.SpawnFlags.DEFAULT, null);
                    return;
                }
            }
        } catch (e) {
            logError(e, '[Aero7-Glass] Failed to launch aero7-shutdown from desktop Alt+F4');
        }

        try {
            const sysActions = SystemActions.getDefault();
            sysActions.forceUpdate?.();
            sysActions.activatePowerOff();
        } catch (e) {
            logError(e, '[Aero7-Glass] Fallback SystemActions PowerOff failed on desktop Alt+F4');
        }
    }

    _onDesktopKeyPress(event) {
        const sym = event.get_key_symbol();
        const mods = event.get_state();
        const ctrl = Boolean(mods & Clutter.ModifierType.CONTROL_MASK);
        const alt = Boolean(mods & Clutter.ModifierType.MOD1_MASK);
        const shift = Boolean(mods & Clutter.ModifierType.SHIFT_MASK);
        const superMod = Boolean(mods & (Clutter.ModifierType.SUPER_MASK | Clutter.ModifierType.MOD4_MASK));

        if (alt && !ctrl && !shift && !superMod && sym === Clutter.KEY_F4) {
            if (typeof event.is_repeat === 'function' && event.is_repeat())
                return Clutter.EVENT_STOP;
            this._triggerDesktopShutdown();
            return Clutter.EVENT_STOP;
        }

        // Win7 DefView Alt+Enter -> Properties for selected item(s)
        if (alt && !ctrl && !shift && !superMod && (sym === Clutter.KEY_Return || sym === Clutter.KEY_KP_Enter)) {
            this._openPropertiesForSelected();
            return Clutter.EVENT_STOP;
        }

        // Win7 DefView Clipboard shortcuts: Ctrl+X (Cut), Ctrl+C (Copy), Ctrl+V (Paste), Ctrl+A (Select All)
        if (ctrl && !alt && !superMod && (sym === Clutter.KEY_x || sym === Clutter.KEY_X)) {
            this._cutSelectedFiles();
            return Clutter.EVENT_STOP;
        }
        if (ctrl && !alt && !superMod && (sym === Clutter.KEY_c || sym === Clutter.KEY_C)) {
            this._copySelectedFiles();
            return Clutter.EVENT_STOP;
        }
        if (ctrl && !alt && !superMod && (sym === Clutter.KEY_v || sym === Clutter.KEY_V)) {
            const [px, py] = global.get_pointer?.() || [this._workArea.x + 64, this._workArea.y + 64];
            this._pasteFromClipboard(px, py);
            return Clutter.EVENT_STOP;
        }
        if (ctrl && (sym === Clutter.KEY_a || sym === Clutter.KEY_A)) {
            this._selectedIds = new Set(this._items.map(it => it.id));
            this._syncSelectionStyles();
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_F5) {
            this.refresh();
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_Escape) {
            this._resetTypeAhead();
            this._clearCutState();
            this._clearSelection();
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_Return || sym === Clutter.KEY_KP_Enter) {
            for (const id of this._selectedIds) {
                const it = this._itemMap.get(id);
                if (it)
                    this._activateItem(it);
            }
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_Delete) {
            if (shift)
                this._confirmPermanentDeleteSelected();
            else
                this._deleteSelectedFiles();
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_F2 && this._selectedIds.size === 1) {
            const [onlyId] = [...this._selectedIds];
            const it = this._itemMap.get(onlyId);
            if (it && it.kind === 'file')
                this._startInlineRename(it);
            return Clutter.EVENT_STOP;
        }
        if (
            sym === Clutter.KEY_Up ||
            sym === Clutter.KEY_Down ||
            sym === Clutter.KEY_Left ||
            sym === Clutter.KEY_Right ||
            sym === Clutter.KEY_Home ||
            sym === Clutter.KEY_End
        ) {
            this._resetTypeAhead();
            if (this._navigateDesktopByKey(sym, shift))
                return Clutter.EVENT_STOP;
        }
        // Win7 DefView 900ms incremental type-ahead prefix jump
        if (!ctrl && !alt && !superMod) {
            if (this._handleTypeAheadKey(event))
                return Clutter.EVENT_STOP;
        }
        return Clutter.EVENT_PROPAGATE;
    }

    _getOrderedItemCoords() {
        const list = [];
        for (const item of this._items) {
            const pos = this._positions[item.id];
            const tile = this._tileMap.get(item.id);
            const x = Number.isFinite(pos?.x) ? pos.x : (tile?.actor?.x ?? 0);
            const y = Number.isFinite(pos?.y) ? pos.y : (tile?.actor?.y ?? 0);
            const col = Number.isFinite(pos?.col) ? pos.col : 0;
            const row = Number.isFinite(pos?.row) ? pos.row : 0;
            list.push({ id: item.id, x, y, col, row });
        }
        list.sort((a, b) => (a.col - b.col) || (a.row - b.row) || (a.x - b.x) || (a.y - b.y));
        return list;
    }

    _navigateDesktopByKey(sym, extendShift = false) {
        const coords = this._getOrderedItemCoords();
        if (coords.length === 0)
            return false;

        let anchorId = this._focusItemId;
        if (!anchorId || !this._itemMap.has(anchorId)) {
            anchorId = this._selectedIds.size > 0 ? [...this._selectedIds][this._selectedIds.size - 1] : null;
        }

        let targetId = null;
        if (sym === Clutter.KEY_Home) {
            targetId = coords[0].id;
        } else if (sym === Clutter.KEY_End) {
            targetId = coords[coords.length - 1].id;
        } else if (!anchorId) {
            targetId = coords[0].id;
        } else {
            const cur = coords.find(c => c.id === anchorId) || coords[0];
            let dx = 0;
            let dy = 0;
            if (sym === Clutter.KEY_Left) dx = -1;
            else if (sym === Clutter.KEY_Right) dx = 1;
            else if (sym === Clutter.KEY_Up) dy = -1;
            else if (sym === Clutter.KEY_Down) dy = 1;

            let best = null;
            let bestScore = Number.POSITIVE_INFINITY;
            for (const cand of coords) {
                if (cand.id === cur.id)
                    continue;
                const vx = cand.x - cur.x;
                const vy = cand.y - cur.y;
                const primary = dx !== 0 ? vx * dx : vy * dy;
                const cross = dx !== 0 ? Math.abs(vy) : Math.abs(vx);
                if (primary <= 4)
                    continue;
                const score = primary + cross * 2.5;
                if (score < bestScore) {
                    bestScore = score;
                    best = cand;
                }
            }
            targetId = best ? best.id : cur.id;
        }

        if (!targetId)
            return false;

        if (!extendShift)
            this._selectedIds.clear();
        this._selectedIds.add(targetId);
        this._focusItemId = targetId;
        this._syncSelectionStyles();
        return true;
    }

    // === Item Activation & File Actions ===

    _launchLocalBin(binName, args = [], fallbackArgv = null) {
        try {
            const binPath = GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin', binName]);
            if (GLib.file_test(binPath, GLib.FileTest.IS_EXECUTABLE))
                return this._spawnArgv([binPath, ...args]);
            if (Array.isArray(fallbackArgv) && fallbackArgv.length > 0)
                return this._spawnArgv(fallbackArgv);
        } catch (e) {
            logError(e, `[Aero7-Glass] Failed launching ${binName}`);
        }
        return false;
    }

    _toFileUri(path) {
        try {
            return GLib.filename_to_uri(path, null);
        } catch (_e) {
            return Gio.File.new_for_path(path).get_uri();
        }
    }

    _isDesktopLauncherTrusted(item) {
        if (!item?.path)
            return false;
        if (item.isTrustedDesktop === true)
            return true;
        if (GLib.file_test(item.path, GLib.FileTest.IS_EXECUTABLE))
            return true;
        try {
            const info = Gio.File.new_for_path(item.path).query_info(
                'metadata::trusted',
                Gio.FileQueryInfoFlags.NONE,
                null
            );
            return info?.get_attribute_string('metadata::trusted') === 'true';
        } catch (_e) {
            return false;
        }
    }

    _activateItem(item) {
        if (item.id === 'sys:computer') {
            this._launchLocalBin('aero7-explorer', ['aero7://computer'], ['nautilus', 'computer:///']);
            return;
        }
        if (item.id === 'sys:home') {
            const home = GLib.get_home_dir();
            this._launchLocalBin('aero7-explorer', [home], ['nautilus', this._toFileUri(home)]);
            return;
        }
        if (item.id === 'sys:network') {
            if (!this._launchLocalBin('aero7-explorer', ['aero7://network'], null)) {
                try {
                    Gio.AppInfo.launch_default_for_uri('network:///', null);
                } catch (_e) {
                    this._spawnArgv(['nautilus', 'network:///']);
                }
            }
            return;
        }
        if (item.id === 'sys:trash') {
            this._launchLocalBin('aero7-explorer', ['trash:///'], ['nautilus', 'trash:///']);
            return;
        }
        if (item.id === 'sys:controlpanel') {
            this._launchLocalBin('aero7-control-panel', [], ['gnome-control-center']);
            return;
        }
        if (item.kind === 'file') {
            try {
                if (item.isDir) {
                    this._launchLocalBin('aero7-explorer', [item.path], ['nautilus', this._toFileUri(item.path)]);
                    return;
                }
                if (item.desktopAppInfo) {
                    if (this._isDesktopLauncherTrusted(item)) {
                        item.desktopAppInfo.launch([], null);
                    } else {
                        log(`[Aero7-Glass] Blocked launching untrusted desktop file: ${item.path}`);
                        const textApp = Gio.AppInfo.get_default_for_type('text/plain', false);
                        if (textApp)
                            textApp.launch_uris([this._toFileUri(item.path)], null);
                    }
                    return;
                }
                const uri = this._toFileUri(item.path);
                Gio.AppInfo.launch_default_for_uri(uri, null);
            } catch (e) {
                logError(e, `[Aero7-Glass] Failed opening desktop item ${item.path}`);
            }
        }
    }

    _deleteSelectedFiles() {
        const real = [...this._selectedIds]
            .map(id => this._itemMap.get(id))
            .filter(it => it && it.kind === 'file');
        if (real.length === 0)
            return;

        this._moveToTrash(real);
    }

    _writeFilesToClipboard(mode = 'copy', items = null) {
        const targets = Array.isArray(items)
            ? items.filter(it => it && it.kind === 'file' && it.path)
            : [...this._selectedIds]
                .map(id => this._itemMap.get(id))
                .filter(it => it && it.kind === 'file' && it.path);
        if (targets.length === 0)
            return false;

        const uris = targets.map(it => this._toFileUri(it.path));
        const gnomeText = `${mode}\n${uris.join('\n')}`;
        const uriListText = `${uris.join('\r\n')}\r\n`;
        const enc = new TextEncoder();
        const gnomeBytes = new GLib.Bytes(enc.encode(gnomeText));
        const uriBytes = new GLib.Bytes(enc.encode(uriListText));

        let wroteMulti = false;
        try {
            const selection = global.display?.get_selection?.();
            if (selection && typeof selection.set_owner === 'function' && Meta?.SelectionType?.SELECTION_CLIPBOARD !== undefined) {
                const payloadMap = new Map([
                    ['x-special/gnome-copied-files', gnomeBytes],
                    ['text/uri-list', uriBytes],
                    ['text/plain;charset=utf-8', uriBytes],
                ]);
                const src = _createMultiMimeSelectionSource(payloadMap);
                if (src) {
                    selection.set_owner(Meta.SelectionType.SELECTION_CLIPBOARD, src);
                    wroteMulti = true;
                }
            }
        } catch (_e) {
            wroteMulti = false;
        }

        if (!wroteMulti) {
            try {
                const clipboard = St.Clipboard.get_default();
                if (clipboard && typeof clipboard.set_content === 'function') {
                    clipboard.set_content(St.ClipboardType.CLIPBOARD, 'x-special/gnome-copied-files', gnomeBytes);
                }
            } catch (_e) {
                try {
                    const clipboard = St.Clipboard.get_default();
                    clipboard?.set_content?.(St.ClipboardType.CLIPBOARD, 'text/uri-list', uriBytes);
                } catch (_e2) { /* ignore */ }
            }
        }

        this._cutIds.clear();
        if (mode === 'cut') {
            for (const it of targets)
                this._cutIds.add(it.id);
        }
        this._syncSelectionStyles();
        return true;
    }

    _copySelectedFiles() {
        return this._writeFilesToClipboard('copy');
    }

    _cutSelectedFiles() {
        return this._writeFilesToClipboard('cut');
    }

    _openPropertiesForSelected(explicitItem = null) {
        let item = explicitItem;
        if (!item) {
            const targetId = (this._focusItemId && this._selectedIds.has(this._focusItemId))
                ? this._focusItemId
                : [...this._selectedIds][0];
            item = targetId ? this._itemMap.get(targetId) : null;
        }
        if (!item)
            return false;

        if (item.id === 'sys:computer') {
            this._launchLocalBin('aero7-control-panel', ['--page', 'system'], ['gnome-control-center', 'system']);
            return true;
        }
        if (item.id === 'sys:network') {
            this._launchLocalBin('aero7-control-panel', ['--page', 'network'], ['gnome-control-center', 'network']);
            return true;
        }
        if (item.id === 'sys:home') {
            const home = GLib.get_home_dir();
            this._launchLocalBin('aero7-explorer', ['--properties', home], ['nautilus', this._toFileUri(home)]);
            return true;
        }
        if (item.kind === 'file' && item.path) {
            this._launchLocalBin('aero7-explorer', ['--properties', item.path], ['nautilus', this._toFileUri(item.path)]);
            return true;
        }
        return false;
    }

    async _deleteRecursiveAsync(file, cancellable) {
        try {
            const info = await this._queryFileInfoAsync(file, 'standard::type', cancellable);
            if (info?.get_file_type?.() === Gio.FileType.DIRECTORY) {
                const enumerator = await this._enumerateChildrenAsync(file, 'standard::name,standard::type', cancellable);
                try {
                    while (!this._destroyed && !cancellable?.is_cancelled?.()) {
                        const batch = await this._nextFilesAsync(enumerator, 32, cancellable);
                        if (!batch || batch.length === 0)
                            break;
                        for (const childInfo of batch) {
                            const child = file.get_child(childInfo.get_name());
                            await this._deleteRecursiveAsync(child, cancellable);
                        }
                    }
                } finally {
                    await this._closeEnumeratorAsync(enumerator);
                }
            }
        } catch (_e) {
            // Fall through to direct delete
        }
        await this._deleteFileAsync(file, cancellable);
    }

    _closeConfirmDialog() {
        if (this._confirmGrab) {
            try { Main.popModal(this._confirmGrab); } catch (_e) { /* ignore */ }
            this._confirmGrab = null;
        }
        if (this._confirmLayer) {
            try { this._confirmLayer.destroy(); } catch (_e) { /* ignore */ }
            this._confirmLayer = null;
        }
    }

    _confirmPermanentDeleteSelected() {
        const real = [...this._selectedIds]
            .map(id => this._itemMap.get(id))
            .filter(it => it && it.kind === 'file' && it.path);
        if (real.length === 0)
            return;

        this._closeConfirmDialog();
        const monitor = Main.layoutManager.primaryMonitor;
        if (!monitor)
            return;

        this._confirmLayer = new St.Widget({
            x: monitor.x,
            y: monitor.y,
            width: monitor.width,
            height: monitor.height,
            reactive: true,
        });

        const overlay = new St.Widget({
            x: 0,
            y: 0,
            width: monitor.width,
            height: monitor.height,
            reactive: true,
            style: 'background-color: rgba(0, 14, 32, 0.24);',
        });
        overlay.connect('button-press-event', () => {
            this._closeConfirmDialog();
            return Clutter.EVENT_STOP;
        });
        this._confirmLayer.add_child(overlay);

        const card = new St.BoxLayout({
            style_class: 'aero7-rename-card',
            orientation: Clutter.Orientation.VERTICAL,
            reactive: true,
        });
        card.add_child(new St.Label({
            style_class: 'aero7-rename-title',
            text: this._t('desktop.permDeleteTitle'),
        }));

        const msgText = real.length === 1
            ? this._t('desktop.permDeleteConfirm', { name: real[0].label || real[0].rawName })
            : this._t('desktop.permDeleteMultiConfirm', { count: String(real.length) });
        const msgLbl = new St.Label({
            style_class: 'aero7-confirm-body',
            text: msgText,
        });
        try { msgLbl.clutter_text.line_wrap = true; } catch (_e) { /* ignore */ }
        card.add_child(msgLbl);

        const commitPermanentDelete = () => {
            this._closeConfirmDialog();
            const cancellable = this._ioCancellable;
            (async () => {
                for (const it of real) {
                    if (this._destroyed || cancellable?.is_cancelled?.())
                        return;
                    try {
                        await this._deleteRecursiveAsync(Gio.File.new_for_path(it.path), cancellable);
                        delete this._positions[it.id];
                        this._cutIds.delete(it.id);
                    } catch (e) {
                        if (!this._isCancelledError(e))
                            logError(e, `[Aero7-Glass] Permanent delete failed for ${it.path}`);
                    }
                }
                if (!this._destroyed) {
                    this._selectedIds.clear();
                    this._savePositions();
                    this.refresh();
                }
            })().catch(() => {});
        };

        const btnRow = new St.BoxLayout({
            orientation: Clutter.Orientation.HORIZONTAL,
            x_align: Clutter.ActorAlign.END,
            style: 'spacing: 8px;',
        });
        const delBtn = new St.Button({
            style_class: 'aero7-rename-btn',
            label: this._t('desktop.permDeleteBtn'),
            can_focus: true,
        });
        delBtn.connect('clicked', commitPermanentDelete);
        const cancelBtn = new St.Button({
            style_class: 'aero7-rename-btn',
            label: this._t('desktop.cancel'),
            can_focus: true,
        });
        cancelBtn.connect('clicked', () => this._closeConfirmDialog());
        btnRow.add_child(delBtn);
        btnRow.add_child(cancelBtn);
        card.add_child(btnRow);

        card.connect('key-press-event', (_a, ev) => {
            const s = ev.get_key_symbol();
            if (s === Clutter.KEY_Escape) {
                this._closeConfirmDialog();
                return Clutter.EVENT_STOP;
            }
            if (s === Clutter.KEY_Return || s === Clutter.KEY_KP_Enter) {
                commitPermanentDelete();
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });

        this._confirmLayer.add_child(card);
        Main.uiGroup.add_child(this._confirmLayer);

        const wa = getMonitorWorkArea(monitor, this._settings);
        const [, natW] = card.get_preferred_width(-1);
        const [, natH] = card.get_preferred_height(-1);
        card.set_position(
            Math.round((wa.x - monitor.x) + (wa.width - Math.max(340, natW)) / 2),
            Math.round((wa.y - monitor.y) + (wa.height - Math.max(130, natH)) / 2)
        );

        try {
            this._confirmGrab = Main.pushModal(this._confirmLayer, { actionMode: Shell.ActionMode.POPUP });
        } catch (_e) {
            this._confirmGrab = null;
        }
        delBtn.grab_key_focus();
    }

    _emptyTrash() {
        this._emptyTrashAsync().catch((e) => {
            if (!this._isCancelledError(e))
                logError(e, '[Aero7-Glass] Failed emptying Recycle Bin');
        });
    }

    async _emptyTrashAsync() {
        const cancellable = this._ioCancellable;
        let enumerator = null;
        try {
            const trash = Gio.File.new_for_uri('trash:///');
            enumerator = await this._enumerateChildrenAsync(trash, 'standard::name', cancellable);
            while (!this._destroyed && !cancellable?.is_cancelled?.()) {
                const batch = await this._nextFilesAsync(enumerator, 64, cancellable);
                if (!batch || batch.length === 0)
                    break;
                for (const info of batch) {
                    if (this._destroyed || cancellable?.is_cancelled?.())
                        return;
                    const name = info.get_name();
                    if (!name)
                        continue;
                    try {
                        await this._deleteFileAsync(trash.get_child(name), cancellable);
                    } catch (e) {
                        if (this._isCancelledError(e))
                            return;
                        // Skip locked items
                    }
                }
            }
        } catch (e) {
            if (!this._isCancelledError(e))
                logError(e, '[Aero7-Glass] Failed emptying Recycle Bin');
        } finally {
            this._closeEnumeratorAsync(enumerator);
        }

        // Also clear any leftover direct filesystem entries in ~/.local/share/Trash/{files,info}
        let fsEnum = null;
        try {
            const trashFsPath = this._trashFilesDirPath || GLib.build_filenamev([GLib.get_user_data_dir(), 'Trash', 'files']);
            const trashInfoPath = GLib.build_filenamev([GLib.get_user_data_dir(), 'Trash', 'info']);
            if (GLib.file_test(trashFsPath, GLib.FileTest.IS_DIR)) {
                const trashFsDir = Gio.File.new_for_path(trashFsPath);
                fsEnum = await this._enumerateChildrenAsync(trashFsDir, 'standard::name', cancellable);
                while (!this._destroyed && !cancellable?.is_cancelled?.()) {
                    const batch = await this._nextFilesAsync(fsEnum, 64, cancellable);
                    if (!batch || batch.length === 0)
                        break;
                    for (const info of batch) {
                        if (this._destroyed || cancellable?.is_cancelled?.())
                            return;
                        const name = info.get_name();
                        if (!name)
                            continue;
                        try {
                            await this._deleteRecursiveAsync(trashFsDir.get_child(name), cancellable);
                            const infoFile = Gio.File.new_for_path(GLib.build_filenamev([trashInfoPath, `${name}.trashinfo`]));
                            if (infoFile.query_exists(null))
                                await this._deleteFileAsync(infoFile, cancellable);
                        } catch (_e) {
                            // Skip locked items
                        }
                    }
                }
            }
        } catch (_e) {
            // Optional direct trash fallback cleanup
        } finally {
            this._closeEnumeratorAsync(fsEnum);
            if (!this._destroyed)
                this.refresh();
        }
    }

    _uniqueChildPath(dirPath, desiredName) {
        let candidate = GLib.build_filenamev([dirPath, desiredName]);
        if (!GLib.file_test(candidate, GLib.FileTest.EXISTS))
            return candidate;

        const dotIdx = desiredName.lastIndexOf('.');
        const hasExt = dotIdx > 0;
        const stem = hasExt ? desiredName.slice(0, dotIdx) : desiredName;
        const ext = hasExt ? desiredName.slice(dotIdx) : '';

        for (let i = 2; i < 999; i++) {
            const next = GLib.build_filenamev([dirPath, `${stem} (${i})${ext}`]);
            if (!GLib.file_test(next, GLib.FileTest.EXISTS))
                return next;
        }
        return candidate;
    }

    _createNewDesktopItem(isFolder, clickStageX, clickStageY) {
        this._createNewDesktopItemAsync(isFolder, clickStageX, clickStageY).catch((e) => {
            if (!this._isCancelledError(e))
                logError(e, '[Aero7-Glass] Failed creating new desktop item');
        });
    }

    async _createNewDesktopItemAsync(isFolder, clickStageX, clickStageY) {
        const cancellable = this._ioCancellable;
        try {
            GLib.mkdir_with_parents(this._desktopDirPath, 0o755);
            const baseName = isFolder ? this._t('desktop.newFolderDefault') : this._t('desktop.newTextDefault');
            const targetPath = this._uniqueChildPath(this._desktopDirPath, baseName);
            const rawName = GLib.path_get_basename(targetPath);

            // Pre-assign the exact clicked grid slot so the new item appears right under cursor
            const tileMinH = this._grid.metrics.tileMinH || this._grid.metrics.tileH;
            const lx = Math.max(PAD_X, clickStageX - this._workArea.x - this._grid.metrics.tileW / 2);
            const ly = Math.max(PAD_Y, clickStageY - this._workArea.y - tileMinH / 2);
            const desiredCell = this._pixelsToCell(lx, ly);
            const occupied = this._buildOccupiedSetExcluding([]);
            const slot = this._findNearestFreeCell(desiredCell.col, desiredCell.row, occupied);
            const px = this._cellToPixels(slot.col, slot.row);
            this._positions[`file:${rawName}`] = { col: slot.col, row: slot.row, x: px.x, y: px.y };
            this._savePositions();

            const targetFile = Gio.File.new_for_path(targetPath);
            if (isFolder)
                await this._makeDirAsync(targetFile, cancellable);
            else
                await this._replaceContentsAsync(targetFile, new Uint8Array(0), cancellable);

            if (!this._destroyed) {
                const newId = `file:${rawName}`;
                this._selectedIds.clear();
                this._selectedIds.add(newId);
                this._pendingRenameItemId = newId;
                this.refresh();
            }
        } catch (e) {
            if (!this._isCancelledError(e))
                logError(e, '[Aero7-Glass] Failed creating new desktop item');
        }
    }

    _sortDesktopIcons(criterion) {
        const sorted = [...this._items].sort((a, b) => {
            // Keep Win7 virtual icons neatly grouped at top
            if (a.kind !== b.kind)
                return a.kind === 'virtual' ? -1 : 1;
            if (a.kind === 'virtual')
                return a.sortKey.localeCompare(b.sortKey);

            if (criterion === 'size')
                return (b.size - a.size) || a.name.localeCompare(b.name);
            if (criterion === 'date')
                return (b.mtime - a.mtime) || a.name.localeCompare(b.name);
            if (criterion === 'type')
                return (a.typeRank - b.typeRank) || a.contentType.localeCompare(b.contentType) || a.name.localeCompare(b.name);
            // Default: name (folders before files, classic Windows 7)
            if (a.isDir !== b.isDir)
                return a.isDir ? -1 : 1;
            return a.name.localeCompare(b.name);
        });

        this._items = sorted;
        const { cols, rows } = this._grid;
        sorted.forEach((item, idx) => {
            const col = Math.min(cols - 1, Math.floor(idx / rows));
            const row = idx % rows;
            const px = this._cellToPixels(col, row);
            this._positions[item.id] = { col, row, x: px.x, y: px.y };
        });
        this._savePositions();
        this._layoutAllTiles(true);
    }

    // === Clipboard Paste & Wallpaper Slideshow Helpers (SM-07) ===

    _probeClipboardMimeTypes() {
        const result = {
            hasGnomeCopiedFiles: false,
            hasUriList: false,
            hasText: false,
            canPaste: false,
        };
        try {
            const clipboard = St.Clipboard.get_default();
            if (!clipboard || typeof clipboard.get_mimetypes !== 'function')
                return result;
            const mimes = clipboard.get_mimetypes(St.ClipboardType.CLIPBOARD) || [];
            for (const m of mimes) {
                const lower = String(m || '').toLowerCase();
                if (lower === 'x-special/gnome-copied-files')
                    result.hasGnomeCopiedFiles = true;
                else if (lower === 'text/uri-list')
                    result.hasUriList = true;
                else if (
                    lower === 'text/plain;charset=utf-8' ||
                    lower === 'text/plain' ||
                    lower === 'utf8_string' ||
                    lower === 'string'
                )
                    result.hasText = true;
            }
            result.canPaste = result.hasGnomeCopiedFiles || result.hasUriList || result.hasText;
        } catch (_e) {
            result.canPaste = false;
        }
        return result;
    }

    _readClipboardContentAsync(clipboard, mimetype) {
        return new Promise((resolve) => {
            try {
                clipboard.get_content(St.ClipboardType.CLIPBOARD, mimetype, (_cb, bytes) => {
                    try {
                        if (!bytes) {
                            resolve('');
                            return;
                        }
                        const data = typeof bytes.get_data === 'function' ? bytes.get_data() : bytes;
                        if (!data || data.length === 0) {
                            resolve('');
                            return;
                        }
                        resolve(new TextDecoder('utf-8').decode(data));
                    } catch (_e) {
                        resolve('');
                    }
                });
            } catch (_e) {
                resolve('');
            }
        });
    }

    _readClipboardTextAsync(clipboard) {
        return new Promise((resolve) => {
            try {
                clipboard.get_text(St.ClipboardType.CLIPBOARD, (_cb, text) => {
                    resolve(typeof text === 'string' ? text : '');
                });
            } catch (_e) {
                resolve('');
            }
        });
    }

    _parseClipboardFileEntries(rawText, isGnomeCopiedFormat = false) {
        const result = { mode: 'copy', files: [] };
        if (!rawText || typeof rawText !== 'string')
            return result;

        const lines = rawText
            .split(/\r?\n/)
            .map(l => l.trim())
            .filter(l => l.length > 0 && !l.startsWith('#'));
        if (lines.length === 0)
            return result;

        let startIdx = 0;
        if (isGnomeCopiedFormat) {
            const first = lines[0].toLowerCase();
            if (first === 'cut' || first === 'copy') {
                result.mode = first;
                startIdx = 1;
            }
        }

        const seenPaths = new Set();
        const candidateLines = lines.slice(startIdx);
        for (const line of candidateLines) {
            let file = null;
            if (line.startsWith('file://')) {
                try {
                    file = Gio.File.new_for_uri(line);
                } catch (_e) {
                    file = null;
                }
            } else if (!isGnomeCopiedFormat && line.startsWith('/') && GLib.file_test(line, GLib.FileTest.EXISTS)) {
                file = Gio.File.new_for_path(line);
            } else if (!isGnomeCopiedFormat) {
                // Non-path line in plain text -> do not treat as file URI list
                return { mode: 'copy', files: [] };
            }

            const path = file?.get_path?.();
            if (file && path && !seenPaths.has(path) && GLib.file_test(path, GLib.FileTest.EXISTS)) {
                seenPaths.add(path);
                result.files.push(file);
            }
        }
        return result;
    }

    _pasteFromClipboard(clickStageX, clickStageY) {
        this._pasteFromClipboardAsync(clickStageX, clickStageY).catch((e) => {
            if (!this._isCancelledError(e))
                logError(e, '[Aero7-Glass] Failed pasting clipboard contents to Desktop');
        });
    }

    async _pasteFromClipboardAsync(clickStageX, clickStageY) {
        const cancellable = this._ioCancellable;
        const clipboard = St.Clipboard.get_default();
        if (!clipboard || this._destroyed)
            return;

        const clipInfo = this._probeClipboardMimeTypes();
        let parsed = { mode: 'copy', files: [] };
        let fallbackPlainText = '';

        if (clipInfo.hasGnomeCopiedFiles) {
            const raw = await this._readClipboardContentAsync(clipboard, 'x-special/gnome-copied-files');
            parsed = this._parseClipboardFileEntries(raw, true);
        }
        if (parsed.files.length === 0 && clipInfo.hasUriList) {
            const raw = await this._readClipboardContentAsync(clipboard, 'text/uri-list');
            parsed = this._parseClipboardFileEntries(raw, false);
        }
        if (parsed.files.length === 0 && clipInfo.hasText) {
            const text = await this._readClipboardTextAsync(clipboard);
            if (text && text.trim().length > 0) {
                const textParsed = this._parseClipboardFileEntries(text, false);
                if (textParsed.files.length > 0)
                    parsed = textParsed;
                else
                    fallbackPlainText = text;
            }
        }

        if (this._destroyed || cancellable?.is_cancelled?.())
            return;

        const tileMinH = this._grid.metrics.tileMinH || this._grid.metrics.tileH;
        const lx = Math.max(PAD_X, clickStageX - this._workArea.x - this._grid.metrics.tileW / 2);
        const ly = Math.max(PAD_Y, clickStageY - this._workArea.y - tileMinH / 2);
        const desiredCell = this._pixelsToCell(lx, ly);
        const occupied = this._buildOccupiedSetExcluding([]);

        if (parsed.files.length > 0) {
            GLib.mkdir_with_parents(this._desktopDirPath, 0o755);
            const pastedIds = [];

            for (const srcFile of parsed.files) {
                if (this._destroyed || cancellable?.is_cancelled?.())
                    return;
                const srcPath = srcFile.get_path();
                if (!srcPath)
                    continue;

                const baseName = GLib.path_get_basename(srcPath);
                if (!baseName)
                    continue;

                const dstPath = this._uniqueChildPath(this._desktopDirPath, baseName);
                const rawName = GLib.path_get_basename(dstPath);
                const dstFile = Gio.File.new_for_path(dstPath);

                const slot = this._findNearestFreeCell(desiredCell.col, desiredCell.row, occupied);
                occupied.add(`${slot.col},${slot.row}`);
                const px = this._cellToPixels(slot.col, slot.row);
                this._positions[`file:${rawName}`] = { col: slot.col, row: slot.row, x: px.x, y: px.y };

                try {
                    if (parsed.mode === 'cut') {
                        try {
                            await this._moveFileAsync(srcFile, dstFile, cancellable);
                        } catch (moveErr) {
                            if (this._isCancelledError(moveErr))
                                return;
                            const copied = await this._copyRecursiveAsync(srcFile, dstFile, cancellable);
                            if (copied) {
                                try { await this._deleteFileAsync(srcFile, cancellable); } catch (_e) { /* keep safe */ }
                            }
                        }
                    } else {
                        await this._copyRecursiveAsync(srcFile, dstFile, cancellable);
                    }
                    pastedIds.push(`file:${rawName}`);
                } catch (e) {
                    if (this._isCancelledError(e))
                        return;
                    delete this._positions[`file:${rawName}`];
                    logError(e, `[Aero7-Glass] Failed pasting ${srcPath} to Desktop`);
                }
            }

            if (pastedIds.length > 0 && !this._destroyed) {
                if (parsed.mode === 'cut')
                    this._cutIds.clear();
                this._savePositions();
                this._selectedIds.clear();
                for (const id of pastedIds)
                    this._selectedIds.add(id);
                this.refresh();
            }
            return;
        }

        if (fallbackPlainText) {
            GLib.mkdir_with_parents(this._desktopDirPath, 0o755);
            const baseName = this._t('desktop.newTextDefault');
            const targetPath = this._uniqueChildPath(this._desktopDirPath, baseName);
            const rawName = GLib.path_get_basename(targetPath);

            const slot = this._findNearestFreeCell(desiredCell.col, desiredCell.row, occupied);
            const px = this._cellToPixels(slot.col, slot.row);
            this._positions[`file:${rawName}`] = { col: slot.col, row: slot.row, x: px.x, y: px.y };
            this._savePositions();

            const targetFile = Gio.File.new_for_path(targetPath);
            const bytes = new TextEncoder().encode(fallbackPlainText);
            await this._replaceContentsAsync(targetFile, bytes, cancellable);

            if (!this._destroyed) {
                this._selectedIds.clear();
                this._selectedIds.add(`file:${rawName}`);
                this.refresh();
            }
        }
    }

    _triggerNextDesktopBackground() {
        try {
            if (typeof this._slideshowManager?.nextWallpaper === 'function') {
                Promise.resolve(this._slideshowManager.nextWallpaper()).catch((e) => {
                    if (!this._isCancelledError(e))
                        logError(e, '[Aero7-Glass] Failed switching to next desktop background');
                });
                return;
            }
            if (typeof this._slideshowManager === 'function') {
                Promise.resolve(this._slideshowManager()).catch((e) => {
                    if (!this._isCancelledError(e))
                        logError(e, '[Aero7-Glass] Failed switching to next desktop background');
                });
                return;
            }
            cycleNextWallpaperOnce(this._settings, this._ioCancellable).catch((e) => {
                if (!this._isCancelledError(e))
                    logError(e, '[Aero7-Glass] Fallback wallpaper rotation failed');
            });
        } catch (e) {
            logError(e, '[Aero7-Glass] Could not trigger next desktop background');
        }
    }

    // === Programmatic Helpers (also used for live verification) ===

    moveItemToCell(id, col, row) {
        if (!this._itemMap.has(id))
            return false;
        const occupied = this._buildOccupiedSetExcluding([id]);
        const free = this._findNearestFreeCell(col, row, occupied);
        const px = this._cellToPixels(free.col, free.row);
        this._positions[id] = { col: free.col, row: free.row, x: px.x, y: px.y };
        this._savePositions();
        this._layoutAllTiles(false);
        return true;
    }

    getLayoutSnapshot() {
        return this._items.map(it => {
            const pos = this._positions[it.id] || {};
            const tileObj = this._tileMap.get(it.id);
            return {
                id: it.id,
                name: it.name,
                col: pos.col,
                row: pos.row,
                x: tileObj ? Math.round(tileObj.actor.x) : pos.x,
                y: tileObj ? Math.round(tileObj.actor.y) : pos.y,
            };
        });
    }

    // === Authentic Windows 7 Right-Click Context Menus ===

    _closeContextMenu() {
        if (this._ctxKeyId) {
            try { global.stage.disconnect(this._ctxKeyId); } catch (_e) { /* ignore */ }
            this._ctxKeyId = 0;
        }
        this._ctxSubMenu = null;
        if (this._ctxLayer) {
            this._ctxLayer.destroy();
            this._ctxLayer = null;
        }
    }

    _buildMenuWidget(entries) {
        const card = new St.BoxLayout({
            style_class: 'aero7-ctx-menu',
            orientation: Clutter.Orientation.VERTICAL,
            reactive: true,
        });

        for (const entry of entries) {
            if (entry.sep) {
                card.add_child(new St.Widget({ style_class: 'aero7-ctx-sep', x_expand: true }));
                continue;
            }

            const isDisabled = Boolean(entry.disabled);
            const btn = new St.Button({
                style_class: entry.isDefault ? 'aero7-ctx-item aero7-ctx-item-default' : 'aero7-ctx-item',
                x_expand: true,
                reactive: !isDisabled,
                can_focus: !isDisabled,
                track_hover: !isDisabled,
            });
            const row = new St.BoxLayout({
                orientation: Clutter.Orientation.HORIZONTAL,
                x_expand: true,
            });

            const mark = new St.Label({
                style_class: 'aero7-ctx-check',
                text: entry.radio ? '●' : (entry.checked ? '✓' : ''),
                y_align: Clutter.ActorAlign.CENTER,
            });
            row.add_child(mark);

            const lbl = new St.Label({
                style_class: 'aero7-ctx-label',
                text: entry.label,
                x_expand: true,
                y_align: Clutter.ActorAlign.CENTER,
                ...(isDisabled ? { style: 'color: #8d8d8d;' } : {}),
            });
            row.add_child(lbl);

            if (entry.submenu) {
                row.add_child(new St.Label({
                    style_class: 'aero7-ctx-arrow',
                    text: '▸',
                    y_align: Clutter.ActorAlign.CENTER,
                    ...(isDisabled ? { style: 'color: #9e9e9e;' } : {}),
                }));
            }

            btn.set_child(row);

            if (!isDisabled) {
                if (entry.submenu) {
                    btn.connect('enter-event', () => {
                        this._openSubMenu(card, btn, entry.submenu);
                        return Clutter.EVENT_PROPAGATE;
                    });
                    btn.connect('clicked', () => {
                        this._openSubMenu(card, btn, entry.submenu);
                    });
                } else {
                    btn.connect('enter-event', () => {
                        if (this._ctxSubMenu && this._ctxSubMenu._ownerCard === card) {
                            this._ctxSubMenu.destroy();
                            this._ctxSubMenu = null;
                        }
                        return Clutter.EVENT_PROPAGATE;
                    });
                    btn.connect('clicked', () => {
                        this._closeContextMenu();
                        entry.onClick?.();
                    });
                }
            }

            card.add_child(btn);
        }

        return card;
    }

    _openSubMenu(parentCard, anchorBtn, subEntries) {
        if (!this._ctxLayer)
            return;
        if (this._ctxSubMenu) {
            this._ctxSubMenu.destroy();
            this._ctxSubMenu = null;
        }

        const [px, py] = anchorBtn.get_transformed_position();
        const [pw] = anchorBtn.get_transformed_size();
        const monitor = getMonitorAtPoint(px, py) || Main.layoutManager.primaryMonitor;
        const sub = this._buildMenuWidget(subEntries);
        sub._ownerCard = parentCard;
        this._ctxLayer.add_child(sub);

        const [, natW] = sub.get_preferred_width(-1);
        const [, natH] = sub.get_preferred_height(-1);

        let x = Math.round(px + pw - 2);
        let y = Math.round(py - 3);
        if (monitor) {
            const wa = getMonitorWorkArea(monitor, this._settings);
            if (x + natW > wa.x + wa.width - 6)
                x = Math.round(px - natW + 2);
            x = Math.max(wa.x + 4, x);
            y = Math.max(wa.y + 4, Math.min(y, wa.y + wa.height - natH - 6));
        }
        sub.set_position(x, y);
        this._ctxSubMenu = sub;
    }

    _showContextMenuAt(entries, stageX, stageY) {
        this._closeContextMenu();
        const monitor = getMonitorAtPoint(stageX, stageY) || Main.layoutManager.primaryMonitor;
        if (!monitor)
            return;

        const wa = getMonitorWorkArea(monitor, this._settings);
        const stageW = Math.max(global.stage?.width || 0, monitor.x + monitor.width);
        const stageH = Math.max(global.stage?.height || 0, monitor.y + monitor.height);

        this._ctxLayer = new St.Widget({
            x: 0,
            y: 0,
            width: stageW,
            height: stageH,
            reactive: false,
        });

        const dismissOverlay = new St.Widget({
            x: 0,
            y: 0,
            width: stageW,
            height: stageH,
            reactive: true,
        });
        dismissOverlay.connect('button-press-event', () => {
            this._closeContextMenu();
            return Clutter.EVENT_STOP;
        });
        this._ctxLayer.add_child(dismissOverlay);

        const menu = this._buildMenuWidget(entries);
        this._ctxLayer.add_child(menu);
        Main.uiGroup.add_child(this._ctxLayer);

        const [, natW] = menu.get_preferred_width(-1);
        const [, natH] = menu.get_preferred_height(-1);

        let x = Math.round(stageX);
        let y = Math.round(stageY);
        if (x + natW > wa.x + wa.width - 6)
            x = Math.max(wa.x + 4, wa.x + wa.width - natW - 6);
        if (y + natH > wa.y + wa.height - 6)
            y = Math.max(wa.y + 4, wa.y + wa.height - natH - 6);
        x = Math.max(wa.x + 4, x);
        y = Math.max(wa.y + 4, y);
        menu.set_position(x, y);

        this._ctxKeyId = global.stage.connect('key-press-event', (_s, ev) => {
            if (ev.get_key_symbol() === Clutter.KEY_Escape) {
                this._closeContextMenu();
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });
    }

    _openDesktopContextMenu(stageX, stageY) {
        const curSize = this._settings.get_string('desktop-icon-size');
        const autoArr = this._settings.get_boolean('desktop-auto-arrange');
        const alignGrid = this._settings.get_boolean('desktop-align-to-grid');
        const showIcons = this._settings.get_boolean('enable-desktop-icons');
        const clipState = this._probeClipboardMimeTypes();

        const entries = [
            {
                label: this._t('desktop.view'),
                submenu: [
                    {
                        label: this._t('desktop.largeIcons'),
                        radio: curSize === 'large',
                        onClick: () => this._settings.set_string('desktop-icon-size', 'large'),
                    },
                    {
                        label: this._t('desktop.mediumIcons'),
                        radio: curSize === 'medium',
                        onClick: () => this._settings.set_string('desktop-icon-size', 'medium'),
                    },
                    {
                        label: this._t('desktop.smallIcons'),
                        radio: curSize === 'small',
                        onClick: () => this._settings.set_string('desktop-icon-size', 'small'),
                    },
                    { sep: true },
                    {
                        label: this._t('desktop.autoArrange'),
                        checked: autoArr,
                        onClick: () => this._settings.set_boolean('desktop-auto-arrange', !autoArr),
                    },
                    {
                        label: this._t('desktop.alignGrid'),
                        checked: alignGrid,
                        onClick: () => this._settings.set_boolean('desktop-align-to-grid', !alignGrid),
                    },
                    { sep: true },
                    {
                        label: this._t('desktop.showIcons'),
                        checked: showIcons,
                        onClick: () => this._settings.set_boolean('enable-desktop-icons', !showIcons),
                    },
                ],
            },
            {
                label: this._t('desktop.sortBy'),
                submenu: [
                    { label: this._t('desktop.sortName'), onClick: () => this._sortDesktopIcons('name') },
                    { label: this._t('desktop.sortSize'), onClick: () => this._sortDesktopIcons('size') },
                    { label: this._t('desktop.sortType'), onClick: () => this._sortDesktopIcons('type') },
                    { label: this._t('desktop.sortDate'), onClick: () => this._sortDesktopIcons('date') },
                ],
            },
            {
                label: this._t('desktop.refresh'),
                onClick: () => this.refresh(),
            },
            { sep: true },
            {
                label: this._t('desktop.paste'),
                disabled: !clipState.canPaste,
                onClick: () => this._pasteFromClipboard(stageX, stageY),
            },
            { sep: true },
            {
                label: this._t('desktop.new'),
                submenu: [
                    {
                        label: this._t('desktop.newFolder'),
                        onClick: () => this._createNewDesktopItem(true, stageX, stageY),
                    },
                    {
                        label: this._t('desktop.newTextDoc'),
                        onClick: () => this._createNewDesktopItem(false, stageX, stageY),
                    },
                ],
            },
            { sep: true },
            {
                label: this._t('desktop.nextBackground'),
                onClick: () => this._triggerNextDesktopBackground(),
            },
            {
                label: this._t('desktop.screenResolution'),
                onClick: () => this._launchLocalBin('aero7-control-panel', ['--page=display'], ['gnome-control-center', 'display']),
            },
            {
                label: this._t('desktop.gadgets'),
                onClick: () => this._launchLocalBin('aero7-gadgets'),
            },
            {
                label: this._t('desktop.personalize'),
                onClick: () => this._launchLocalBin('aero7-control-panel', ['--page', 'personalization'], ['gnome-control-center', 'background']),
            },
            {
                label: this._t('desktop.aeroSettings'),
                onClick: () => this._spawnArgv(['gnome-extensions', 'prefs', 'aero7-glass@aero7-theme']),
            },
        ];

        this._showContextMenuAt(entries, stageX, stageY);
    }

    _openIconContextMenu(item, stageX, stageY) {
        const entries = [
            {
                label: this._t('desktop.open'),
                isDefault: true,
                onClick: () => this._activateItem(item),
            },
        ];

        if (item.id === 'sys:trash') {
            entries.push({ sep: true });
            entries.push({
                label: this._t('desktop.emptyTrash'),
                disabled: this._trashCount === 0,
                onClick: () => this._emptyTrash(),
            });
        } else if (item.id === 'sys:computer') {
            entries.push({ sep: true });
            entries.push({
                label: this._t('desktop.properties'),
                onClick: () => this._launchLocalBin('aero7-control-panel', ['--page', 'system'], ['gnome-control-center', 'system']),
            });
        } else if (item.id === 'sys:network') {
            entries.push({ sep: true });
            entries.push({
                label: this._t('desktop.properties'),
                onClick: () => this._launchLocalBin('aero7-control-panel', ['--page', 'network'], ['gnome-control-center', 'network']),
            });
        } else if (item.kind === 'file') {
            entries.push({ sep: true });
            entries.push({
                label: this._t('desktop.cut'),
                onClick: () => this._cutSelectedFiles(),
            });
            entries.push({
                label: this._t('desktop.copy'),
                onClick: () => this._copySelectedFiles(),
            });
            entries.push({ sep: true });
            entries.push({
                label: this._t('desktop.rename'),
                onClick: () => this._startInlineRename(item),
            });
            entries.push({
                label: this._t('desktop.delete'),
                onClick: () => this._deleteSelectedFiles(),
            });
            entries.push({ sep: true });
            entries.push({
                label: this._t('desktop.openLocation'),
                onClick: () => this._launchLocalBin('aero7-explorer', [this._desktopDirPath], ['nautilus', this._toFileUri(this._desktopDirPath)]),
            });
            entries.push({
                label: this._t('desktop.properties'),
                onClick: () => this._openPropertiesForSelected(item),
            });
        }

        this._showContextMenuAt(entries, stageX, stageY);
    }

    // === External Drag-and-Drop Onto Desktop (XDND / Meta.Dnd + ShellBridge) ===

    _hasDndUriListMime() {
        try {
            const selection = global.display?.get_selection?.();
            if (!selection || typeof selection.get_mimetypes !== 'function')
                return false;
            const mimes = selection.get_mimetypes(Meta.SelectionType.SELECTION_DND) || [];
            return mimes.some(m => {
                const lower = String(m || '').toLowerCase();
                return lower === 'text/uri-list' || lower === 'x-special/gnome-copied-files';
            });
        } catch (_e) {
            return false;
        }
    }

    _readDndSelectionUriListAsync(cancellable) {
        return new Promise((resolve) => {
            try {
                const selection = global.display?.get_selection?.();
                if (!selection || typeof selection.transfer_async !== 'function') {
                    resolve('');
                    return;
                }
                const mimes = typeof selection.get_mimetypes === 'function'
                    ? (selection.get_mimetypes(Meta.SelectionType.SELECTION_DND) || [])
                    : [];
                const mime = mimes.includes('text/uri-list')
                    ? 'text/uri-list'
                    : (mimes.includes('x-special/gnome-copied-files') ? 'x-special/gnome-copied-files' : '');
                if (!mime) {
                    resolve('');
                    return;
                }
                const outStream = Gio.MemoryOutputStream.new_resizable();
                selection.transfer_async(
                    Meta.SelectionType.SELECTION_DND,
                    mime,
                    -1,
                    outStream,
                    cancellable || null,
                    (_sel, res) => {
                        try {
                            selection.transfer_finish(res);
                            outStream.close(null);
                            const bytes = outStream.steal_as_bytes();
                            const data = bytes?.get_data?.();
                            resolve(data ? new TextDecoder('utf-8').decode(data) : '');
                        } catch (_e) {
                            resolve('');
                        }
                    }
                );
            } catch (_e) {
                resolve('');
            }
        });
    }

    _parseExternalDropUris(rawUris) {
        const lines = [];
        if (Array.isArray(rawUris)) {
            for (const entry of rawUris) {
                if (typeof entry === 'string') {
                    for (const part of entry.split(/\r?\n/)) {
                        const trimmed = part.trim();
                        if (trimmed && !trimmed.startsWith('#'))
                            lines.push(trimmed);
                    }
                }
            }
        } else if (typeof rawUris === 'string') {
            for (const part of rawUris.split(/\r?\n/)) {
                const trimmed = part.trim();
                if (trimmed && !trimmed.startsWith('#'))
                    lines.push(trimmed);
            }
        }

        const files = [];
        const seen = new Set();
        for (const line of lines) {
            let file = null;
            if (line.startsWith('file://')) {
                try {
                    file = Gio.File.new_for_uri(line);
                } catch (_e) {
                    file = null;
                }
            } else if (line.startsWith('/')) {
                file = Gio.File.new_for_path(line);
            }
            const path = file?.get_path?.();
            if (file && path && !seen.has(path) && GLib.file_test(path, GLib.FileTest.EXISTS)) {
                seen.add(path);
                files.push(file);
            }
        }
        return files;
    }

    _updateExternalDropPreview(stageX, stageY) {
        if (!this._layer || this._destroyed)
            return;
        const target = this._findDropTargetAt(stageX, stageY, new Set());
        if (target) {
            this._setDropTargetHighlight(target.id);
            this._snapPreviewActor?.hide();
            return;
        }
        this._setDropTargetHighlight(null);
        const tileMinH = this._grid.metrics.tileMinH || this._grid.metrics.tileH;
        const lx = Math.max(PAD_X, stageX - this._workArea.x - this._grid.metrics.tileW / 2);
        const ly = Math.max(PAD_Y, stageY - this._workArea.y - tileMinH / 2);
        const desiredCell = this._pixelsToCell(lx, ly);
        const occupied = this._buildOccupiedSetExcluding([]);
        const slot = this._findNearestFreeCell(desiredCell.col, desiredCell.row, occupied);
        const px = this._cellToPixels(slot.col, slot.row);
        if (this._snapPreviewActor) {
            this._snapPreviewActor.set_position(px.x, px.y);
            this._snapPreviewActor.set_size(this._grid.metrics.tileW, tileMinH);
            this._snapPreviewActor.show();
        }
    }

    _createDesktopDropDelegate() {
        return {
            handleDragOver: (source, _actor, x, y, _time) => {
                if (this._destroyed || !this._settings.get_boolean('enable-desktop-icons'))
                    return DND.DragMotionResult.NO_DROP;
                const hasUris = Boolean(
                    source?.uris?.length ||
                    source?.uriList ||
                    this._externalDragActive ||
                    this._hasDndUriListMime()
                );
                if (!hasUris)
                    return DND.DragMotionResult.CONTINUE;
                const stageX = this._workArea.x + x;
                const stageY = this._workArea.y + y;
                this._updateExternalDropPreview(stageX, stageY);
                const [, , mods] = global.get_pointer?.() || [0, 0, 0];
                const isMove = Boolean(mods & Clutter.ModifierType.SHIFT_MASK);
                return isMove ? DND.DragMotionResult.MOVE_DROP : DND.DragMotionResult.COPY_DROP;
            },
            acceptDrop: (source, _actor, x, y, _time) => {
                this._snapPreviewActor?.hide();
                this._setDropTargetHighlight(null);
                this._externalDragActive = false;
                if (this._destroyed || !this._settings.get_boolean('enable-desktop-icons'))
                    return false;
                const stageX = this._workArea.x + x;
                const stageY = this._workArea.y + y;
                const [, , mods] = global.get_pointer?.() || [0, 0, 0];
                const mode = (mods & Clutter.ModifierType.SHIFT_MASK) ? 'move' : 'copy';
                this._lastExternalDropUs = GLib.get_monotonic_time();

                if (source?.uris?.length || source?.uriList) {
                    return this.handleExternalUriDrop(source.uris || source.uriList, stageX, stageY, mode);
                }

                this._readDndSelectionUriListAsync(this._ioCancellable).then((raw) => {
                    if (!this._destroyed && raw)
                        this.handleExternalUriDrop(raw, stageX, stageY, mode);
                }).catch((e) => {
                    if (!this._isCancelledError(e))
                        logError(e, '[Aero7-Glass] Failed reading external text/uri-list drop');
                });
                return true;
            },
        };
    }

    _onMetaDndDrop() {
        if (this._destroyed || !this._settings.get_boolean('enable-desktop-icons'))
            return;
        const nowUs = GLib.get_monotonic_time();
        if (nowUs - this._lastExternalDropUs < 250000)
            return;
        if (!this._hasDndUriListMime())
            return;
        const [px, py, mods] = global.get_pointer?.() || [-1, -1, 0];
        // Only handle if pointer is over the desktop layer (not over a normal application window)
        try {
            const picked = global.stage?.get_actor_at_pos?.(Clutter.PickMode.REACTIVE, px, py);
            if (!picked || !this._layer || (picked !== this._layer && !this._layer.contains(picked)))
                return;
        } catch (_e) {
            return;
        }
        const mode = (mods & Clutter.ModifierType.SHIFT_MASK) ? 'move' : 'copy';
        this._lastExternalDropUs = nowUs;
        this._snapPreviewActor?.hide();
        this._setDropTargetHighlight(null);
        this._externalDragActive = false;

        this._readDndSelectionUriListAsync(this._ioCancellable).then((raw) => {
            if (!this._destroyed && raw)
                this.handleExternalUriDrop(raw, px, py, mode);
        }).catch((e) => {
            if (!this._isCancelledError(e))
                logError(e, '[Aero7-Glass] Failed reading Meta.Dnd text/uri-list drop');
        });
    }

    handleExternalUriDrop(uris, stageX = -1, stageY = -1, mode = 'copy') {
        if (this._destroyed || !this._settings.get_boolean('enable-desktop-icons'))
            return false;
        const files = this._parseExternalDropUris(uris);
        if (files.length === 0)
            return false;

        let dropX = Number(stageX);
        let dropY = Number(stageY);
        if (!Number.isFinite(dropX) || !Number.isFinite(dropY) || dropX < 0 || dropY < 0) {
            const [px, py] = global.get_pointer?.() || [this._workArea.x + 64, this._workArea.y + 64];
            dropX = px;
            dropY = py;
        }

        const dropMode = mode === 'move' ? 'move' : 'copy';
        this._dropExternalFilesAsync(files, dropX, dropY, dropMode).catch((e) => {
            if (!this._isCancelledError(e))
                logError(e, '[Aero7-Glass] Failed dropping external files onto Desktop');
        });
        return true;
    }

    async _dropExternalFilesAsync(files, dropStageX, dropStageY, mode = 'copy') {
        const cancellable = this._ioCancellable;
        if (this._destroyed || cancellable?.is_cancelled?.())
            return;

        const target = this._findDropTargetAt(dropStageX, dropStageY, new Set());
        if (target?.id === 'sys:trash') {
            for (const srcFile of files) {
                if (this._destroyed || cancellable?.is_cancelled?.())
                    return;
                try {
                    await this._trashFileAsync(srcFile, cancellable);
                } catch (e) {
                    if (this._isCancelledError(e))
                        return;
                }
            }
            if (!this._destroyed)
                this.refresh();
            return;
        }

        if (target && target.kind === 'file' && target.isDir && target.path) {
            for (const srcFile of files) {
                if (this._destroyed || cancellable?.is_cancelled?.())
                    return;
                const srcPath = srcFile.get_path();
                if (!srcPath || srcPath === target.path)
                    continue;
                const baseName = GLib.path_get_basename(srcPath);
                if (!baseName)
                    continue;
                const dstPath = this._uniqueChildPath(target.path, baseName);
                const dstFile = Gio.File.new_for_path(dstPath);
                try {
                    if (mode === 'move')
                        await this._moveFileAsync(srcFile, dstFile, cancellable);
                    else
                        await this._copyRecursiveAsync(srcFile, dstFile, cancellable);
                } catch (e) {
                    if (this._isCancelledError(e))
                        return;
                }
            }
            if (!this._destroyed)
                this.refresh();
            return;
        }

        GLib.mkdir_with_parents(this._desktopDirPath, 0o755);
        const tileMinH = this._grid.metrics.tileMinH || this._grid.metrics.tileH;
        const lx = Math.max(PAD_X, dropStageX - this._workArea.x - this._grid.metrics.tileW / 2);
        const ly = Math.max(PAD_Y, dropStageY - this._workArea.y - tileMinH / 2);
        const desiredCell = this._pixelsToCell(lx, ly);
        const occupied = this._buildOccupiedSetExcluding([]);
        const droppedIds = [];

        for (const srcFile of files) {
            if (this._destroyed || cancellable?.is_cancelled?.())
                return;
            const srcPath = srcFile.get_path();
            if (!srcPath)
                continue;
            const baseName = GLib.path_get_basename(srcPath);
            if (!baseName)
                continue;

            const srcParent = GLib.path_get_dirname(srcPath);
            const alreadyOnDesktop = srcParent === this._desktopDirPath;

            const slot = this._findNearestFreeCell(desiredCell.col, desiredCell.row, occupied);
            occupied.add(`${slot.col},${slot.row}`);
            const px = this._cellToPixels(slot.col, slot.row);

            if (alreadyOnDesktop && mode === 'move') {
                const existingId = `file:${baseName}`;
                this._positions[existingId] = { col: slot.col, row: slot.row, x: px.x, y: px.y };
                droppedIds.push(existingId);
                continue;
            }

            const dstPath = this._uniqueChildPath(this._desktopDirPath, baseName);
            const rawName = GLib.path_get_basename(dstPath);
            const dstFile = Gio.File.new_for_path(dstPath);
            this._positions[`file:${rawName}`] = { col: slot.col, row: slot.row, x: px.x, y: px.y };

            try {
                if (mode === 'move') {
                    try {
                        await this._moveFileAsync(srcFile, dstFile, cancellable);
                    } catch (moveErr) {
                        if (this._isCancelledError(moveErr))
                            return;
                        const copied = await this._copyRecursiveAsync(srcFile, dstFile, cancellable);
                        if (copied) {
                            try { await this._deleteFileAsync(srcFile, cancellable); } catch (_e) { /* keep safe */ }
                        }
                    }
                } else {
                    await this._copyRecursiveAsync(srcFile, dstFile, cancellable);
                }
                droppedIds.push(`file:${rawName}`);
            } catch (e) {
                if (this._isCancelledError(e))
                    return;
                delete this._positions[`file:${rawName}`];
                logError(e, `[Aero7-Glass] Failed dropping ${srcPath} onto Desktop`);
            }
        }

        if (droppedIds.length > 0 && !this._destroyed) {
            this._savePositions();
            this._selectedIds.clear();
            for (const id of droppedIds)
                this._selectedIds.add(id);
            this.refresh();
        }
    }

    // === Inline Label Rename + Off-Screen Modal Fallback (Preserves Dragged Slot!) ===

    _commitItemRename(item, rawText) {
        const nextName = (rawText || '').trim();
        if (!nextName || nextName === item.rawName || nextName.includes('/') || nextName === '.' || nextName === '..')
            return false;
        const dstPath = GLib.build_filenamev([this._desktopDirPath, nextName]);
        if (GLib.file_test(dstPath, GLib.FileTest.EXISTS))
            return false;
        const src = Gio.File.new_for_path(item.path);
        const dst = Gio.File.new_for_path(dstPath);
        const oldPos = this._positions[item.id];
        this._moveFileAsync(src, dst, this._ioCancellable).then(() => {
            if (this._destroyed)
                return;
            if (oldPos) {
                this._positions[`file:${nextName}`] = { ...oldPos };
                delete this._positions[item.id];
                this._savePositions();
            }
            this._selectedIds.clear();
            this._selectedIds.add(`file:${nextName}`);
            this.refresh();
        }).catch((e) => {
            if (!this._isCancelledError(e))
                logError(e, `[Aero7-Glass] Failed renaming ${item.rawName} -> ${nextName}`);
        });
        return true;
    }

    _closeInlineRename() {
        const state = this._inlineRenameState;
        if (!state)
            return;
        this._inlineRenameState = null;

        if (state.focusOutId && state.clutterText && !state.clutterText.is_finalized?.()) {
            try { state.clutterText.disconnect(state.focusOutId); } catch (_e) { /* ignore */ }
        }
        if (state.entryFocusOutId && state.entry && !state.entry.is_finalized?.()) {
            try { state.entry.disconnect(state.entryFocusOutId); } catch (_e) { /* ignore */ }
        }
        if (state.tileLabel && !state.tileLabel.is_finalized?.()) {
            try { state.tileLabel.opacity = 255; } catch (_e) { /* ignore */ }
        }
        if (state.grab) {
            try { Main.popModal(state.grab); } catch (_e) { /* ignore */ }
        }
        if (state.layer && !state.layer.is_finalized?.()) {
            try { state.layer.destroy(); } catch (_e) { /* ignore */ }
        }
    }

    _closeRenameDialog() {
        this._closeInlineRename();
        if (this._renameGrab) {
            try { Main.popModal(this._renameGrab); } catch (_e) { /* ignore */ }
            this._renameGrab = null;
        }
        if (this._renameLayer) {
            this._renameLayer.destroy();
            this._renameLayer = null;
        }
    }

    _getInlineLabelRect(tileObj) {
        if (!tileObj || !tileObj.actor || !tileObj.label)
            return null;
        if (tileObj.actor.is_finalized?.() || tileObj.label.is_finalized?.())
            return null;
        if (!tileObj.actor.visible || !this._layer?.visible || !this._tilesLayer?.visible)
            return null;
        try {
            const [lx, ly] = tileObj.label.get_transformed_position();
            const [lw, lh] = tileObj.label.get_transformed_size();
            const [tx, ty] = tileObj.actor.get_transformed_position();
            const [tw, th] = tileObj.actor.get_transformed_size();
            if (!Number.isFinite(lx) || !Number.isFinite(ly) || lw < 12 || lh < 8 || tw < 24 || th < 24)
                return null;
            const wa = this._workArea;
            const onScreen =
                (tx + tw) > wa.x &&
                tx < (wa.x + wa.width) &&
                (ty + th) > wa.y &&
                ty < (wa.y + wa.height) &&
                (ly + lh) <= (wa.y + wa.height + 8) &&
                ly >= (wa.y - 4);
            if (!onScreen)
                return null;
            return {
                x: lx,
                y: ly,
                w: lw,
                h: lh,
                centerX: tx + tw / 2,
                tileW: tw,
            };
        } catch (_e) {
            return null;
        }
    }

    _startInlineRename(item) {
        this._closeRenameDialog();
        if (!item || item.kind !== 'file' || this._destroyed)
            return;

        const tileObj = this._tileMap.get(item.id);
        const rect = this._getInlineLabelRect(tileObj);
        if (!rect) {
            // Keep modal fallback only when the tile is off-screen or unmapped
            this._openRenameDialog(item);
            return;
        }

        const wa = this._workArea;
        const stageW = Math.max(wa.x + wa.width, global.stage?.width || wa.width);
        const stageH = Math.max(wa.y + wa.height, global.stage?.height || wa.height);
        const entryW = Math.min(
            Math.max(96, Math.round(Math.max(rect.w + 18, rect.tileW + 8))),
            Math.max(96, wa.width - 16)
        );
        const entryX = Math.max(
            wa.x + 2,
            Math.min(wa.x + wa.width - entryW - 2, Math.round(rect.centerX - entryW / 2))
        );
        const entryY = Math.max(
            wa.y + 2,
            Math.min(wa.y + wa.height - Math.max(26, Math.round(rect.h) + 6) - 2, Math.round(rect.y - 2))
        );

        const layer = new St.Widget({
            x: 0,
            y: 0,
            width: stageW,
            height: stageH,
            reactive: true,
        });

        const entry = new St.Entry({
            style_class: 'aero7-desktop-inline-rename-entry aero7-rename-entry',
            text: item.rawName,
            can_focus: true,
            reactive: true,
            x: entryX,
            y: entryY,
            width: entryW,
        });
        layer.add_child(entry);

        const state = {
            item,
            tileLabel: tileObj.label,
            layer,
            entry,
            clutterText: entry.clutter_text,
            grab: null,
            focusOutId: 0,
            entryFocusOutId: 0,
            finished: false,
            ready: false,
        };
        this._inlineRenameState = state;

        const finishInline = (shouldCommit) => {
            if (state.finished)
                return;
            state.finished = true;
            const rawText = shouldCommit ? (entry.get_text() || '') : '';
            this._closeInlineRename();
            if (shouldCommit)
                this._commitItemRename(item, rawText);
        };

        layer.connect('button-press-event', (_actor, event) => {
            const [bx, by] = event.get_coords();
            const [ex, ey] = entry.get_transformed_position();
            const [ew, eh] = entry.get_transformed_size();
            const insideEntry = bx >= ex && bx <= ex + ew && by >= ey && by <= ey + eh;
            if (!insideEntry) {
                finishInline(true);
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });

        entry.clutter_text.connect('activate', () => {
            finishInline(true);
        });
        entry.clutter_text.connect('key-press-event', (_a, ev) => {
            const sym = ev.get_key_symbol();
            if (sym === Clutter.KEY_Escape) {
                finishInline(false);
                return Clutter.EVENT_STOP;
            }
            if (sym === Clutter.KEY_Return || sym === Clutter.KEY_KP_Enter) {
                finishInline(true);
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });

        tileObj.label.opacity = 0;
        Main.uiGroup.add_child(layer);

        try {
            state.grab = Main.pushModal(layer, { actionMode: Shell.ActionMode.POPUP });
        } catch (_e) {
            state.grab = null;
        }

        entry.grab_key_focus();
        const dotIdx = (!item.isDir && item.rawName.lastIndexOf('.') > 0)
            ? item.rawName.lastIndexOf('.')
            : item.rawName.length;
        entry.clutter_text.set_selection(0, dotIdx);
        state.ready = true;

        state.focusOutId = entry.clutter_text.connect('key-focus-out', () => {
            if (state.ready && !state.finished)
                finishInline(true);
        });
        state.entryFocusOutId = entry.connect('key-focus-out', () => {
            if (state.ready && !state.finished && global.stage?.get_key_focus?.() !== entry.clutter_text)
                finishInline(true);
        });
    }

    _openRenameDialog(item) {
        this._closeRenameDialog();
        const monitor = Main.layoutManager.primaryMonitor;
        if (!monitor || item.kind !== 'file')
            return;

        this._renameLayer = new St.Widget({
            x: monitor.x,
            y: monitor.y,
            width: monitor.width,
            height: monitor.height,
            reactive: true,
        });

        const overlay = new St.Widget({
            x: 0,
            y: 0,
            width: monitor.width,
            height: monitor.height,
            reactive: true,
            style: 'background-color: rgba(0, 14, 32, 0.20);',
        });
        overlay.connect('button-press-event', () => {
            this._closeRenameDialog();
            return Clutter.EVENT_STOP;
        });
        this._renameLayer.add_child(overlay);

        const card = new St.BoxLayout({
            style_class: 'aero7-rename-card',
            orientation: Clutter.Orientation.VERTICAL,
            reactive: true,
        });
        card.add_child(new St.Label({
            style_class: 'aero7-rename-title',
            text: this._t('desktop.renameTitle'),
        }));

        const entry = new St.Entry({
            style_class: 'aero7-rename-entry',
            text: item.rawName,
            can_focus: true,
            x_expand: true,
        });
        card.add_child(entry);

        const commitRename = () => {
            const rawText = entry.get_text() || '';
            this._closeRenameDialog();
            this._commitItemRename(item, rawText);
        };

        const btnRow = new St.BoxLayout({
            orientation: Clutter.Orientation.HORIZONTAL,
            x_align: Clutter.ActorAlign.END,
            style: 'spacing: 8px;',
        });
        const okBtn = new St.Button({ style_class: 'aero7-rename-btn', label: this._t('desktop.ok') });
        okBtn.connect('clicked', commitRename);
        const cancelBtn = new St.Button({ style_class: 'aero7-rename-btn', label: this._t('desktop.cancel') });
        cancelBtn.connect('clicked', () => this._closeRenameDialog());
        btnRow.add_child(okBtn);
        btnRow.add_child(cancelBtn);
        card.add_child(btnRow);

        entry.clutter_text.connect('activate', commitRename);
        entry.clutter_text.connect('key-press-event', (_a, ev) => {
            if (ev.get_key_symbol() === Clutter.KEY_Escape) {
                this._closeRenameDialog();
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });

        this._renameLayer.add_child(card);
        Main.uiGroup.add_child(this._renameLayer);

        const wa = getMonitorWorkArea(monitor, this._settings);
        const [, natW] = card.get_preferred_width(-1);
        const [, natH] = card.get_preferred_height(-1);
        card.set_position(
            Math.round((wa.x - monitor.x) + (wa.width - Math.max(300, natW)) / 2),
            Math.round((wa.y - monitor.y) + (wa.height - Math.max(120, natH)) / 2)
        );

        try {
            this._renameGrab = Main.pushModal(this._renameLayer, { actionMode: Shell.ActionMode.POPUP });
        } catch (_e) {
            this._renameGrab = null;
        }
        entry.grab_key_focus();
        entry.clutter_text.set_selection(0, item.rawName.length);
    }

    destroy() {
        this._destroyed = true;
        this._scanGen += 1;
        this._cancelActivePointerOp();
        this._resetTypeAhead();
        this._closeContextMenu();
        this._closeRenameDialog();
        this._closeConfirmDialog();

        if (this._pendingRenameIdleId) {
            GLib.Source.remove(this._pendingRenameIdleId);
            this._pendingRenameIdleId = 0;
        }
        this._pendingRenameItemId = null;
        if (this._refreshTimerId) {
            GLib.Source.remove(this._refreshTimerId);
            this._refreshTimerId = 0;
        }
        if (this._savePositionsTimerId) {
            GLib.Source.remove(this._savePositionsTimerId);
            this._savePositionsTimerId = 0;
        }
        if (this._ioCancellable) {
            try { this._ioCancellable.cancel(); } catch (_e) { /* ignore */ }
            this._ioCancellable = null;
        }
        if (this._desktopMonitor) {
            try { this._desktopMonitor.cancel(); } catch (_e) { /* ignore */ }
            this._desktopMonitor = null;
        }
        if (this._trashMonitor) {
            try { this._trashMonitor.cancel(); } catch (_e) { /* ignore */ }
            this._trashMonitor = null;
        }
        if (this._trashFsMonitor) {
            try { this._trashFsMonitor.cancel(); } catch (_e) { /* ignore */ }
            this._trashFsMonitor = null;
        }
        for (const [obj, id] of this._signals) {
            try { obj.disconnect(id); } catch (_e) { /* ignore */ }
        }
        this._signals = [];

        if (this._layer) {
            this._layer._delegate = null;
            this._layer.destroy();
            this._layer = null;
        }
        this._tilesLayer = null;
        this._marqueeActor = null;
        this._snapPreviewActor = null;
        this._tileMap.clear();
        this._itemMap.clear();
        this._selectedIds.clear();
        this._cutIds.clear();
        this._slideshowManager = null;
    }
}

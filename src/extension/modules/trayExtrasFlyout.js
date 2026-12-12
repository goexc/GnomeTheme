// Aero7 Glass - System Tray Extras (M2.4):
// 1. AeroHiddenIconsFlyout: Win7 "Show Hidden Icons" (▲) glass grid bubble (3rd-party panel proxies + quick tools)
// 2. AeroBatteryTray: Automatic /sys/class/power_supply/BAT* detector + Win7 Battery & Power Plan glass flyout
// 3. AeroInputMethodTray: GNOME InputSourceManager (IBus/XKB) short-code indicator + Win7 language switcher flyout

import Cairo from 'gi://cairo';
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as InputSourceManager from 'resource:///org/gnome/shell/ui/status/keyboard.js';

import { launchControlPanel } from './actionCenterFlyout.js';
import { createGlassBackdrop } from './glassShader.js';
import { getThemeLang, t } from './i18n.js';

const POWER_CMD_TIMEOUT_MS = 3500;
const BATTERY_POLL_IDLE_SEC = 20;
const BATTERY_POLL_OPEN_SEC = 5;

const STOCK_PANEL_ROLES = new Set([
    'activities',
    'appMenu',
    'dateMenu',
    'quickSettings',
    'aggregateMenu',
    'keyboard',
    'dwellClick',
    'dwell-click',
    'a11y',
    'screenRecording',
    'screenSharing',
    'unsafeMode',
]);

// === SHARED HELPERS ===

function runAsyncCommand(argv, activeProcs, timeoutMs = POWER_CMD_TIMEOUT_MS) {
    return new Promise((resolve) => {
        let proc = null;
        let cancellable = null;
        let timeoutId = 0;
        let settled = false;

        const finish = (ok, stdout, stderr = '') => {
            if (settled)
                return;
            settled = true;
            if (timeoutId) {
                GLib.Source.remove(timeoutId);
                timeoutId = 0;
            }
            if (proc && activeProcs)
                activeProcs.delete(proc);
            resolve({ ok, stdout: stdout || '', stderr: stderr || '' });
        };

        try {
            cancellable = new Gio.Cancellable();
            proc = Gio.Subprocess.new(
                argv,
                Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE
            );
            if (activeProcs)
                activeProcs.add(proc);

            timeoutId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, timeoutMs, () => {
                timeoutId = 0;
                try { cancellable.cancel(); } catch (_e) { /* ignore */ }
                try { proc.force_exit(); } catch (_e) { /* ignore */ }
                finish(false, '', 'timeout');
                return GLib.SOURCE_REMOVE;
            });

            proc.communicate_utf8_async(null, cancellable, (p, res) => {
                try {
                    const [, out, err] = p.communicate_utf8_finish(res);
                    finish(p.get_successful(), out, err);
                } catch (e) {
                    finish(false, '', String(e));
                }
            });
        } catch (e) {
            finish(false, '', String(e));
        }
    });
}

function cancelActiveProcs(activeProcs) {
    if (!activeProcs)
        return;
    for (const proc of activeProcs) {
        try { proc.force_exit(); } catch (_e) { /* ignore */ }
    }
    activeProcs.clear();
}

function launchAeroApp(localBinName, desktopId, fallbackCmd = null) {
    try {
        const localBin = GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin', localBinName]);
        if (GLib.file_test(localBin, GLib.FileTest.IS_EXECUTABLE)) {
            GLib.spawn_async(null, [localBin], null, GLib.SpawnFlags.DEFAULT, null);
            return;
        }
        const pathBin = GLib.find_program_in_path(localBinName);
        if (pathBin) {
            GLib.spawn_async(null, [pathBin], null, GLib.SpawnFlags.DEFAULT, null);
            return;
        }
        if (desktopId) {
            const app = Shell.AppSystem.get_default()?.lookup_app(desktopId);
            if (app) {
                app.activate();
                return;
            }
        }
        if (fallbackCmd)
            GLib.spawn_command_line_async(fallbackCmd);
    } catch (e) {
        logError(e, `[Aero7-Glass] Could not launch ${localBinName}`);
    }
}

function readSysfsText(path) {
    try {
        const [ok, bytes] = GLib.file_get_contents(path);
        if (!ok || !bytes)
            return null;
        return new TextDecoder('utf-8').decode(bytes).trim();
    } catch (_e) {
        return null;
    }
}

function readSysfsInt(path) {
    const raw = readSysfsText(path);
    if (raw === null || raw === '')
        return null;
    const val = Number.parseInt(raw, 10);
    return Number.isFinite(val) ? val : null;
}

function findFirstIconInActor(actor, depth = 0) {
    if (!actor || depth > 5)
        return null;
    if (actor instanceof St.Icon) {
        if (actor.gicon)
            return { gicon: actor.gicon, iconName: null };
        if (actor.icon_name)
            return { gicon: null, iconName: actor.icon_name };
    }
    let children = [];
    try {
        children = typeof actor.get_children === 'function' ? actor.get_children() : [];
    } catch (_e) {
        children = [];
    }
    for (const child of children) {
        const found = findFirstIconInActor(child, depth + 1);
        if (found)
            return found;
    }
    return null;
}

function humanizeRoleName(role) {
    return String(role || '')
        .replace(/^appindicator[-:]?(?:legacy:)?/i, '')
        .replace(/^tray[-:]/i, '')
        .replace(/[_-]+/g, ' ')
        .replace(/\b\w/g, c => c.toUpperCase())
        .trim() || 'App';
}

function extractIndicatorMenuItems(indicator) {
    const out = [];
    const menu = indicator?.menu;
    if (!menu || typeof menu._getMenuItems !== 'function')
        return out;
    let items = [];
    try {
        items = menu._getMenuItems() || [];
    } catch (_e) {
        return out;
    }
    for (const item of items) {
        if (!item || item.visible === false)
            continue;
        if (item.actor && item.actor.visible === false)
            continue;
        const text = (item.label?.text || item.accessible_name || '').trim();
        if (!text)
            continue;
        const reactive = item.reactive !== false && item.sensitive !== false;
        out.push({
            label: text,
            reactive,
            activate: () => {
                try {
                    if (typeof item.activate === 'function')
                        item.activate(Clutter.get_current_event());
                    else if (typeof item.emit === 'function')
                        item.emit('activate', Clutter.get_current_event());
                } catch (_e) {
                    // Ignore
                }
            },
        });
    }
    return out;
}

/**
 * Resolve concise Win7-style input language short code (e.g. EN / 拼 / 繁 / あ / 한).
 */
export function resolveInputShortCode(source) {
    if (!source)
        return 'EN';
    const id = String(source.id || '').toLowerCase();
    const display = String(source.displayName || '').toLowerCase();
    const shortName = String(source.shortName || '').trim();
    const combined = `${id} ${display} ${shortName.toLowerCase()}`;

    if (/(chewing|bopomofo|cangjie|quick\d|zh[_-]?tw|zh[_-]?hk|traditional|繁體|繁体)/.test(combined))
        return '繁';
    if (/(pinyin|libpinyin|rime|sunpinyin|wubi|shuangpin|intelligent|zh[_-]?cn|chinese|中文|拼音)/.test(combined))
        return '拼';
    if (/(mozc|anthy|kkc|skk|japanese|nihongo|日本語|^ja\b|^jp\b|\+jp)/.test(combined))
        return 'あ';
    if (/(hangul|korean|한국어|^ko\b|^kr\b|\+kr)/.test(combined))
        return '한';
    if (/(^us$|^us\+|xkb:us|^gb$|^gb\+|xkb:gb|^en\b|english)/.test(combined))
        return 'EN';

    if (shortName) {
        const clean = shortName.slice(0, 3);
        return /^[a-zA-Z]+$/.test(clean) ? clean.toUpperCase().slice(0, 2) : clean;
    }
    const base = id.split(/[+:_-]/)[0] || 'EN';
    return base.slice(0, 2).toUpperCase();
}

// === 1. WIN7 SHOW HIDDEN ICONS (▲) GLASS GRID BUBBLE ===

export class AeroHiddenIconsFlyout {
    constructor(settings, callbacks = {}) {
        this._settings = settings;
        this._onBeforeOpen = callbacks.onBeforeOpen || null;

        this._isOpen = false;
        this._destroyed = false;
        this._anchorActor = null;
        this._lastLang = null;

        this._overlay = null;
        this._root = null;
        this._glassBackdrop = null;
        this._contentHost = null;
        this._stageKeyId = 0;
        this._activeSubmenuEntry = null;
    }

    get isOpen() {
        return this._isOpen;
    }

    _t(key, vars = null) {
        return t(getThemeLang(this._settings), key, vars);
    }

    toggle(anchorActor = null) {
        if (this._isOpen) {
            this.close();
            return;
        }
        this.open(anchorActor);
    }

    _collectPanelIndicators() {
        const results = [];
        const statusArea = Main.panel?.statusArea;
        if (!statusArea)
            return results;

        for (const [role, indicator] of Object.entries(statusArea)) {
            if (!indicator || STOCK_PANEL_ROLES.has(role))
                continue;
            if (indicator.visible === false || indicator.container?.visible === false)
                continue;

            const iconInfo = findFirstIconInActor(indicator) || {
                gicon: null,
                iconName: 'application-x-executable-symbolic',
            };
            const label = (
                indicator._indicator?.title ||
                indicator._indicator?.tooltipTitle ||
                indicator.accessible_name ||
                indicator._indicator?.id ||
                humanizeRoleName(role)
            ).trim();

            results.push({
                role,
                label: label || humanizeRoleName(role),
                iconInfo,
                indicator,
            });
        }
        return results;
    }

    _activateIndicatorEntry(entry) {
        const indicator = entry?.indicator;
        if (!indicator)
            return;

        // If indicator exposes readable PopupMenu items, show an inline Win7 submenu
        // so items remain reachable even while GNOME's stock top panel is hidden.
        const menuItems = extractIndicatorMenuItems(indicator);
        if (menuItems.length > 0) {
            this._activeSubmenuEntry = { entry, menuItems };
            this._renderBody();
            return;
        }

        // Direct AppIndicator primary activate or button click fallback
        this.close();
        try {
            if (indicator._indicator && typeof indicator._indicator.open === 'function') {
                const [px, py] = global.get_pointer();
                indicator._indicator.open(px, py);
                return;
            }
            if (indicator._indicator && typeof indicator._indicator.secondaryActivate === 'function') {
                const [px, py] = global.get_pointer();
                indicator._indicator.secondaryActivate(px, py);
                return;
            }
            if (typeof indicator.emit === 'function')
                indicator.emit('clicked', 1);
        } catch (_e) {
            // Ignore
        }
    }

    open(anchorActor = null) {
        if (this._destroyed)
            return;
        const monitor = Main.layoutManager.primaryMonitor;
        if (!monitor)
            return;

        if (this._onBeforeOpen)
            this._onBeforeOpen();
        this.close();

        this._isOpen = true;
        this._anchorActor = anchorActor;
        this._lastLang = getThemeLang(this._settings);
        this._activeSubmenuEntry = null;

        const barH = this._settings.get_int('taskbar-height');

        this._overlay = new St.Widget({
            x: monitor.x,
            y: monitor.y,
            width: monitor.width,
            height: Math.max(1, monitor.height - barH),
            reactive: true,
        });
        this._overlay.connect('button-press-event', () => {
            this.close();
            return Clutter.EVENT_STOP;
        });
        Main.uiGroup.add_child(this._overlay);

        this._root = new St.Widget({
            style_class: 'aero7-quick-popup-root aero7-hidden-popup-root',
            layout_manager: new Clutter.BinLayout(),
            reactive: true,
        });

        this._glassBackdrop = createGlassBackdrop({
            styleClass: 'aero7-quick-glass',
            blurRadius: this._settings.get_int('blur-radius'),
            brightness: 0.94,
            tintHex: this._settings.get_string('glass-tint-color'),
            opacity: Math.min(0.78, this._settings.get_double('glass-opacity') + 0.08),
            streakIntensity: this._settings.get_double('streak-intensity'),
            glossSplit: 0.28,
            rimStrength: 0.86,
            radius: 7.0,
        });
        this._root.add_child(this._glassBackdrop.actor);

        const frame = new St.BoxLayout({
            style_class: 'aero7-hidden-flyout-frame',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
        });

        const body = new St.BoxLayout({
            style_class: 'aero7-hidden-flyout-body',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
        });

        this._contentHost = new St.BoxLayout({
            style_class: 'aero7-hidden-content',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
        });
        body.add_child(this._contentHost);

        // Footer bar: Activities Overview toggle + Customize...
        const footer = new St.BoxLayout({
            style_class: 'aero7-flyout-footer',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });

        const overviewBtn = new St.Button({
            style_class: 'aero7-flyout-link-btn',
            label: this._t('tray.overview'),
            x_expand: true,
            x_align: Clutter.ActorAlign.START,
            y_align: Clutter.ActorAlign.CENTER,
        });
        overviewBtn.connect('clicked', () => {
            this.close();
            Main.overview.toggle();
        });
        footer.add_child(overviewBtn);

        const customizeBtn = new St.Button({
            style_class: 'aero7-flyout-link-btn',
            label: this._t('tray.customize'),
            y_align: Clutter.ActorAlign.CENTER,
        });
        customizeBtn.connect('clicked', () => {
            this.close();
            launchControlPanel(null);
        });
        footer.add_child(customizeBtn);

        body.add_child(footer);
        frame.add_child(body);
        this._root.add_child(frame);
        Main.uiGroup.add_child(this._root);

        this._stageKeyId = global.stage.connect('key-press-event', (_actor, event) => {
            if (event.get_key_symbol() === Clutter.KEY_Escape) {
                if (this._activeSubmenuEntry) {
                    this._activeSubmenuEntry = null;
                    this._renderBody();
                } else {
                    this.close();
                }
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });

        this._renderBody();
    }

    _buildTileGrid(tiles, columns = 3) {
        const gridBox = new St.BoxLayout({
            style_class: 'aero7-hidden-grid',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
        });

        for (let i = 0; i < tiles.length; i += columns) {
            const row = new St.BoxLayout({
                style_class: 'aero7-hidden-grid-row',
                orientation: Clutter.Orientation.HORIZONTAL,
                x_expand: true,
            });
            for (let c = 0; c < columns; c++) {
                const tile = tiles[i + c];
                if (!tile) {
                    row.add_child(new St.Widget({ x_expand: true }));
                    continue;
                }
                const inner = new St.BoxLayout({
                    style_class: 'aero7-hidden-tile-inner',
                    orientation: Clutter.Orientation.VERTICAL,
                    x_expand: true,
                    x_align: Clutter.ActorAlign.CENTER,
                    y_align: Clutter.ActorAlign.CENTER,
                });
                const ico = new St.Icon({
                    style_class: 'aero7-hidden-tile-icon',
                    icon_size: 20,
                    x_align: Clutter.ActorAlign.CENTER,
                });
                if (tile.gicon)
                    ico.gicon = tile.gicon;
                else
                    ico.icon_name = tile.iconName || 'application-x-executable-symbolic';
                inner.add_child(ico);

                const lbl = new St.Label({
                    style_class: 'aero7-hidden-tile-label',
                    text: tile.label,
                    x_align: Clutter.ActorAlign.CENTER,
                });
                lbl.clutter_text.ellipsize = Pango.EllipsizeMode.END;
                inner.add_child(lbl);

                const btn = new St.Button({
                    style_class: 'aero7-hidden-tile-btn',
                    x_expand: true,
                    can_focus: true,
                    accessible_name: tile.label,
                    child: inner,
                });
                btn.connect('clicked', () => tile.onClick());
                row.add_child(btn);
            }
            gridBox.add_child(row);
        }
        return gridBox;
    }

    _renderBody() {
        if (!this._isOpen || !this._contentHost || this._destroyed)
            return;
        this._contentHost.destroy_all_children();

        // Inline submenu view when inspecting a 3rd-party panel indicator's PopupMenu
        if (this._activeSubmenuEntry) {
            const { entry, menuItems } = this._activeSubmenuEntry;
            const subHeader = new St.BoxLayout({
                style_class: 'aero7-hidden-header',
                orientation: Clutter.Orientation.HORIZONTAL,
                x_expand: true,
            });
            const backBtn = new St.Button({
                style_class: 'aero7-flyout-icon-tool-btn',
                label: `◂ ${this._t('tray.backToGrid')}`,
                y_align: Clutter.ActorAlign.CENTER,
            });
            backBtn.connect('clicked', () => {
                this._activeSubmenuEntry = null;
                this._renderBody();
            });
            subHeader.add_child(backBtn);

            const titleLbl = new St.Label({
                style_class: 'aero7-hidden-header-title',
                text: entry.label,
                x_expand: true,
                y_align: Clutter.ActorAlign.CENTER,
            });
            titleLbl.clutter_text.ellipsize = Pango.EllipsizeMode.END;
            subHeader.add_child(titleLbl);
            this._contentHost.add_child(subHeader);

            const subList = new St.BoxLayout({
                style_class: 'aero7-hidden-submenu-list',
                orientation: Clutter.Orientation.VERTICAL,
                x_expand: true,
            });
            for (const mItem of menuItems.slice(0, 12)) {
                const rowBtn = new St.Button({
                    style_class: 'aero7-hidden-submenu-item',
                    x_expand: true,
                    reactive: mItem.reactive,
                    can_focus: mItem.reactive,
                    child: new St.Label({
                        text: mItem.label,
                        x_align: Clutter.ActorAlign.START,
                    }),
                });
                if (mItem.reactive) {
                    rowBtn.connect('clicked', () => {
                        this.close();
                        mItem.activate();
                    });
                }
                subList.add_child(rowBtn);
            }
            this._contentHost.add_child(subList);
            this._layoutPopup();
            return;
        }

        // Standard Win7 Hidden Icons Grid
        const indicators = this._collectPanelIndicators();
        if (indicators.length > 0) {
            this._contentHost.add_child(new St.Label({
                style_class: 'aero7-hidden-section-caption',
                text: this._t('tray.extSection'),
                x_align: Clutter.ActorAlign.START,
            }));
            const proxyTiles = indicators.map(entry => ({
                label: entry.label,
                gicon: entry.iconInfo.gicon,
                iconName: entry.iconInfo.iconName,
                onClick: () => this._activateIndicatorEntry(entry),
            }));
            this._contentHost.add_child(this._buildTileGrid(proxyTiles, 3));
            this._contentHost.add_child(new St.Widget({
                style_class: 'aero7-hidden-sep',
                x_expand: true,
            }));
        }

        this._contentHost.add_child(new St.Label({
            style_class: 'aero7-hidden-section-caption',
            text: this._t('tray.quickSection'),
            x_align: Clutter.ActorAlign.START,
        }));

        const quickTiles = [
            {
                label: this._t('tray.toolTaskMgr'),
                iconName: 'utilities-system-monitor-symbolic',
                onClick: () => {
                    this.close();
                    launchAeroApp('aero7-taskmgr', 'org.aero7.TaskManager.desktop', 'gnome-system-monitor');
                },
            },
            {
                label: this._t('tray.toolSnip'),
                iconName: 'applets-screenshooter-symbolic',
                onClick: () => {
                    this.close();
                    launchAeroApp('aero7-snipping-tool', 'org.aero7.SnippingTool.desktop');
                },
            },
            {
                label: this._t('tray.toolRun'),
                iconName: 'system-run-symbolic',
                onClick: () => {
                    this.close();
                    launchAeroApp('aero7-run', 'org.aero7.Run.desktop');
                },
            },
            {
                label: this._t('tray.toolGadgets'),
                iconName: 'view-grid-symbolic',
                onClick: () => {
                    this.close();
                    launchAeroApp('aero7-gadgets', 'org.aero7.Gadgets.desktop');
                },
            },
            {
                label: this._t('tray.toolDisplay'),
                iconName: 'video-display-symbolic',
                onClick: () => {
                    this.close();
                    launchControlPanel('display');
                },
            },
            {
                label: this._t('tray.toolPrefs'),
                iconName: 'preferences-desktop-wallpaper-symbolic',
                onClick: () => {
                    this.close();
                    try {
                        GLib.spawn_command_line_async('gnome-extensions prefs aero7-glass@aero7-theme');
                    } catch (_e) {
                        // Ignore
                    }
                },
            },
        ];
        this._contentHost.add_child(this._buildTileGrid(quickTiles, 3));
        this._layoutPopup();
    }

    _layoutPopup() {
        if (!this._isOpen || !this._root)
            return;
        const monitor = Main.layoutManager.primaryMonitor;
        if (!monitor)
            return;

        const barH = this._settings.get_int('taskbar-height');
        const popW = 264;
        const maxPopH = Math.min(420, Math.max(200, monitor.height - barH - 28));

        this._root.width = popW;
        const [, natH] = this._root.get_preferred_height(popW);
        const popH = Math.max(168, Math.min(maxPopH, Math.ceil(natH)));

        this._root.set_size(popW, popH);
        if (this._glassBackdrop?.actor)
            this._glassBackdrop.actor.set_size(popW, popH);

        let anchorX = monitor.x + monitor.width - popW - 120;
        if (this._anchorActor && this._anchorActor.get_stage()) {
            const [ax] = this._anchorActor.get_transformed_position();
            const [aw] = this._anchorActor.get_transformed_size();
            anchorX = Math.round(ax + aw / 2 - popW / 2);
        }
        const x = Math.max(monitor.x + 8, Math.min(anchorX, monitor.x + monitor.width - popW - 8));
        const y = Math.max(monitor.y + 8, monitor.y + monitor.height - barH - popH - 6);
        this._root.set_position(x, y);
    }

    updateSettings() {
        if (!this._isOpen || this._destroyed)
            return;
        if (this._glassBackdrop) {
            this._glassBackdrop.updateGlass({
                tintHex: this._settings.get_string('glass-tint-color'),
                opacity: Math.min(0.78, this._settings.get_double('glass-opacity') + 0.08),
                blurRadius: this._settings.get_int('blur-radius'),
                streakIntensity: this._settings.get_double('streak-intensity'),
            });
        }
        const curLang = getThemeLang(this._settings);
        if (this._lastLang && curLang !== this._lastLang) {
            const anchor = this._anchorActor;
            this.open(anchor);
            return;
        }
        this._lastLang = curLang;
        this._layoutPopup();
    }

    close() {
        this._isOpen = false;
        this._activeSubmenuEntry = null;
        if (this._stageKeyId) {
            try { global.stage.disconnect(this._stageKeyId); } catch (_e) { /* ignore */ }
            this._stageKeyId = 0;
        }
        this._contentHost = null;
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
        this._anchorActor = null;
        this._onBeforeOpen = null;
    }
}

// === 2. BATTERY / POWER SYSFS DETECTOR & WIN7 POWER PLAN FLYOUT ===

function readBatterySnapshot() {
    const basePath = '/sys/class/power_supply';
    const baseDir = Gio.File.new_for_path(basePath);
    if (!baseDir.query_exists(null))
        return { hasBattery: false };

    const batPaths = [];
    let acOnline = false;

    try {
        const enumerator = baseDir.enumerate_children(
            'standard::name',
            Gio.FileQueryInfoFlags.NONE,
            null
        );
        let info;
        while ((info = enumerator.next_file(null)) !== null) {
            const name = info.get_name();
            if (!name)
                continue;
            const fullPath = `${basePath}/${name}`;
            if (/^BAT/i.test(name)) {
                const present = readSysfsText(`${fullPath}/present`);
                if (present !== '0')
                    batPaths.push(fullPath);
            } else if (/^(AC|ACAD|ADP)/i.test(name)) {
                if (readSysfsText(`${fullPath}/online`) === '1')
                    acOnline = true;
            }
        }
        enumerator.close(null);
    } catch (_e) {
        return { hasBattery: false };
    }

    if (batPaths.length === 0)
        return { hasBattery: false };

    batPaths.sort();

    let totalCap = 0;
    let capCount = 0;
    let totalNow = 0;
    let totalFull = 0;
    let totalDesign = 0;
    let totalRate = 0;
    let status = 'Unknown';

    for (const bp of batPaths) {
        const st = readSysfsText(`${bp}/status`) || 'Unknown';
        if (st === 'Charging' || (status !== 'Charging' && st === 'Discharging') || status === 'Unknown')
            status = st;

        let cap = readSysfsInt(`${bp}/capacity`);
        const eNow = readSysfsInt(`${bp}/energy_now`);
        const eFull = readSysfsInt(`${bp}/energy_full`);
        const eDesign = readSysfsInt(`${bp}/energy_full_design`);
        const pNow = readSysfsInt(`${bp}/power_now`);

        const cNow = readSysfsInt(`${bp}/charge_now`);
        const cFull = readSysfsInt(`${bp}/charge_full`);
        const cDesign = readSysfsInt(`${bp}/charge_full_design`);
        const iNow = readSysfsInt(`${bp}/current_now`);

        if (eNow !== null && eFull !== null && eFull > 0) {
            totalNow += eNow;
            totalFull += eFull;
            if (eDesign && eDesign > 0)
                totalDesign += eDesign;
            if (pNow && pNow > 0)
                totalRate += pNow;
            if (cap === null)
                cap = Math.round((eNow / eFull) * 100);
        } else if (cNow !== null && cFull !== null && cFull > 0) {
            totalNow += cNow;
            totalFull += cFull;
            if (cDesign && cDesign > 0)
                totalDesign += cDesign;
            if (iNow && iNow > 0)
                totalRate += iNow;
            if (cap === null)
                cap = Math.round((cNow / cFull) * 100);
        }

        if (cap !== null) {
            totalCap += Math.max(0, Math.min(100, cap));
            capCount += 1;
        }
    }

    const percent = totalFull > 0
        ? Math.max(0, Math.min(100, Math.round((totalNow / totalFull) * 100)))
        : (capCount > 0 ? Math.round(totalCap / capCount) : 0);

    let timeMinutes = null;
    if (totalRate > 0 && totalFull > 0) {
        if (status === 'Discharging' && totalNow > 0) {
            const mins = Math.round((totalNow / totalRate) * 60);
            if (mins >= 1 && mins <= 2880)
                timeMinutes = mins;
        } else if (status === 'Charging' && totalFull > totalNow) {
            const mins = Math.round(((totalFull - totalNow) / totalRate) * 60);
            if (mins >= 1 && mins <= 1440)
                timeMinutes = mins;
        }
    }

    let healthPct = null;
    if (totalDesign > 0 && totalFull > 0)
        healthPct = Math.max(1, Math.min(100, Math.round((totalFull / totalDesign) * 100)));

    const roundedTen = Math.max(0, Math.min(100, Math.floor(percent / 10) * 10));
    let iconName;
    if (status === 'Full' || (percent >= 99 && (status === 'Charging' || acOnline)))
        iconName = 'battery-level-100-charged-symbolic';
    else if (status === 'Charging')
        iconName = `battery-level-${roundedTen}-charging-symbolic`;
    else
        iconName = `battery-level-${roundedTen}-symbolic`;

    return {
        hasBattery: true,
        percent,
        status,
        acOnline,
        timeMinutes,
        healthPct,
        low: status === 'Discharging' && percent <= 15,
        iconName,
    };
}

function createBatteryGaugeCanvas(state) {
    const pct = Math.max(0, Math.min(100, state?.percent || 0));
    const charging = state?.status === 'Charging';
    const area = new St.DrawingArea({
        style_class: 'aero7-bat-gauge-canvas',
        width: 48,
        height: 28,
        y_align: Clutter.ActorAlign.CENTER,
    });

    area.connect('repaint', (a) => {
        const cr = a.get_context();
        const [w, h] = a.get_surface_size();
        cr.setOperator(Cairo.Operator.CLEAR);
        cr.paint();
        cr.setOperator(Cairo.Operator.OVER);

        const bodyX = 2;
        const bodyY = 4;
        const bodyW = w - 9;
        const bodyH = h - 8;

        // Battery terminal cap
        cr.setSourceRGBA(0.32, 0.42, 0.54, 0.95);
        cr.rectangle(bodyX + bodyW, bodyY + 5, 4, bodyH - 10);
        cr.fill();

        // Outer metallic Win7 battery shell
        const shellGrad = new Cairo.LinearGradient(bodyX, bodyY, bodyX, bodyY + bodyH);
        shellGrad.addColorStopRGB(0.0, 0.96, 0.98, 1.0);
        shellGrad.addColorStopRGB(0.5, 0.85, 0.90, 0.96);
        shellGrad.addColorStopRGB(1.0, 0.76, 0.82, 0.90);
        cr.setSource(shellGrad);
        cr.rectangle(bodyX, bodyY, bodyW, bodyH);
        cr.fill();

        cr.setSourceRGBA(0.26, 0.38, 0.52, 0.95);
        cr.setLineWidth(1.2);
        cr.rectangle(bodyX + 0.6, bodyY + 0.6, bodyW - 1.2, bodyH - 1.2);
        cr.stroke();

        // Charge fill bar
        const pad = 3;
        const fillMaxW = Math.max(0, bodyW - pad * 2);
        const fillW = Math.round((fillMaxW * pct) / 100);
        if (fillW > 0) {
            const fg = new Cairo.LinearGradient(bodyX, bodyY + pad, bodyX, bodyY + bodyH - pad);
            if (pct <= 12 && !charging) {
                fg.addColorStopRGB(0.0, 0.95, 0.42, 0.36);
                fg.addColorStopRGB(0.5, 0.82, 0.18, 0.16);
                fg.addColorStopRGB(1.0, 0.68, 0.12, 0.12);
            } else if (pct <= 25 && !charging) {
                fg.addColorStopRGB(0.0, 0.99, 0.78, 0.28);
                fg.addColorStopRGB(0.5, 0.92, 0.58, 0.10);
                fg.addColorStopRGB(1.0, 0.82, 0.46, 0.06);
            } else {
                fg.addColorStopRGB(0.0, 0.54, 0.92, 0.46);
                fg.addColorStopRGB(0.45, 0.20, 0.74, 0.24);
                fg.addColorStopRGB(1.0, 0.14, 0.58, 0.18);
            }
            cr.setSource(fg);
            cr.rectangle(bodyX + pad, bodyY + pad, fillW, bodyH - pad * 2);
            cr.fill();

            // Upper specular highlight gloss
            cr.setSourceRGBA(1.0, 1.0, 1.0, 0.38);
            cr.rectangle(bodyX + pad, bodyY + pad, fillW, Math.max(2, Math.floor((bodyH - pad * 2) * 0.42)));
            cr.fill();
        }

        // Lightning bolt overlay while charging
        if (charging) {
            const cx = bodyX + bodyW * 0.5;
            const cy = bodyY + bodyH * 0.5;
            cr.moveTo(cx + 2, cy - 6);
            cr.lineTo(cx - 4, cy + 1);
            cr.lineTo(cx, cy + 1);
            cr.lineTo(cx - 2, cy + 6);
            cr.lineTo(cx + 4, cy - 1);
            cr.lineTo(cx, cy - 1);
            cr.closePath();
            cr.setSourceRGBA(1.0, 0.95, 0.35, 0.98);
            cr.fillPreserve();
            cr.setSourceRGBA(0.32, 0.22, 0.0, 0.88);
            cr.setLineWidth(0.9);
            cr.stroke();
        }

        cr.$dispose();
    });

    return area;
}

export class AeroBatteryTray {
    constructor(settings, callbacks = {}) {
        this._settings = settings;
        this._onBeforeOpen = callbacks.onBeforeOpen || null;
        this._onStateChanged = callbacks.onStateChanged || null;

        this._isOpen = false;
        this._destroyed = false;
        this._anchorActor = null;
        this._lastLang = null;

        this._overlay = null;
        this._root = null;
        this._glassBackdrop = null;
        this._contentHost = null;
        this._stageKeyId = 0;
        this._pollTimerId = 0;
        this._activeProcs = new Set();
        this._queryToken = 0;

        this._state = { hasBattery: false };
        this._powerProfiles = {
            available: false,
            active: null,
            profiles: [],
        };

        this.refresh();
        this._schedulePoll();
    }

    get isOpen() {
        return this._isOpen;
    }

    get state() {
        return this._state;
    }

    _t(key, vars = null) {
        return t(getThemeLang(this._settings), key, vars);
    }

    refresh() {
        if (this._destroyed)
            return this._state;
        this._state = readBatterySnapshot();
        this._onStateChanged?.(this._state);
        if (this._isOpen) {
            if (!this._state.hasBattery)
                this.close();
            else
                this._renderContent();
        }
        return this._state;
    }

    _schedulePoll() {
        this._stopPoll();
        if (this._destroyed)
            return;
        const sec = this._isOpen
            ? BATTERY_POLL_OPEN_SEC
            : (this._state.hasBattery ? BATTERY_POLL_IDLE_SEC : 60);
        this._pollTimerId = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, sec, () => {
            this._pollTimerId = 0;
            if (this._destroyed)
                return GLib.SOURCE_REMOVE;
            this.refresh();
            this._schedulePoll();
            return GLib.SOURCE_REMOVE;
        });
    }

    _stopPoll() {
        if (this._pollTimerId) {
            GLib.Source.remove(this._pollTimerId);
            this._pollTimerId = 0;
        }
    }

    async _queryPowerProfiles(token) {
        const [getRes, listRes] = await Promise.all([
            runAsyncCommand(['powerprofilesctl', 'get'], this._activeProcs),
            runAsyncCommand(['powerprofilesctl', 'list'], this._activeProcs),
        ]);
        if (this._destroyed || !this._isOpen || token !== this._queryToken)
            return;

        if (!getRes.ok && !listRes.ok) {
            this._powerProfiles = { available: false, active: null, profiles: [] };
            this._renderContent();
            return;
        }

        const active = (getRes.stdout || '').trim() || null;
        const found = [];
        for (const line of (listRes.stdout || '').split('\n')) {
            const m = line.match(/^\s*\*?\s*(performance|balanced|power-saver)\s*:/);
            if (m && !found.includes(m[1]))
                found.push(m[1]);
        }
        if (found.length === 0 && active)
            found.push(active);

        this._powerProfiles = {
            available: found.length > 0,
            active,
            profiles: found,
        };
        this._renderContent();
    }

    async _setPowerProfile(profileName) {
        const token = this._queryToken;
        const res = await runAsyncCommand(['powerprofilesctl', 'set', profileName], this._activeProcs);
        if (this._destroyed || !this._isOpen || token !== this._queryToken)
            return;
        if (res.ok) {
            this._powerProfiles.active = profileName;
            this._renderContent();
        }
    }

    toggle(anchorActor = null) {
        if (this._isOpen) {
            this.close();
            return;
        }
        this.open(anchorActor);
    }

    open(anchorActor = null) {
        if (this._destroyed)
            return;
        this._state = readBatterySnapshot();
        this._onStateChanged?.(this._state);
        if (!this._state.hasBattery)
            return;

        const monitor = Main.layoutManager.primaryMonitor;
        if (!monitor)
            return;

        if (this._onBeforeOpen)
            this._onBeforeOpen();
        this.close();

        this._isOpen = true;
        this._anchorActor = anchorActor;
        this._lastLang = getThemeLang(this._settings);
        const token = ++this._queryToken;

        const barH = this._settings.get_int('taskbar-height');

        this._overlay = new St.Widget({
            x: monitor.x,
            y: monitor.y,
            width: monitor.width,
            height: Math.max(1, monitor.height - barH),
            reactive: true,
        });
        this._overlay.connect('button-press-event', () => {
            this.close();
            return Clutter.EVENT_STOP;
        });
        Main.uiGroup.add_child(this._overlay);

        this._root = new St.Widget({
            style_class: 'aero7-quick-popup-root aero7-bat-popup-root',
            layout_manager: new Clutter.BinLayout(),
            reactive: true,
        });

        this._glassBackdrop = createGlassBackdrop({
            styleClass: 'aero7-quick-glass',
            blurRadius: this._settings.get_int('blur-radius'),
            brightness: 0.94,
            tintHex: this._settings.get_string('glass-tint-color'),
            opacity: Math.min(0.78, this._settings.get_double('glass-opacity') + 0.08),
            streakIntensity: this._settings.get_double('streak-intensity'),
            glossSplit: 0.28,
            rimStrength: 0.86,
            radius: 7.0,
        });
        this._root.add_child(this._glassBackdrop.actor);

        const frame = new St.BoxLayout({
            style_class: 'aero7-bat-flyout-frame',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
        });

        const body = new St.BoxLayout({
            style_class: 'aero7-bat-flyout-body',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
        });

        this._contentHost = new St.BoxLayout({
            style_class: 'aero7-bat-content',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
        });
        body.add_child(this._contentHost);

        const footer = new St.BoxLayout({
            style_class: 'aero7-flyout-footer',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });
        const moreBtn = new St.Button({
            style_class: 'aero7-flyout-link-btn',
            label: this._t('bat.moreOptions'),
            x_expand: true,
            x_align: Clutter.ActorAlign.START,
            y_align: Clutter.ActorAlign.CENTER,
        });
        moreBtn.connect('clicked', () => {
            this.close();
            launchControlPanel('power');
        });
        footer.add_child(moreBtn);
        body.add_child(footer);

        frame.add_child(body);
        this._root.add_child(frame);
        Main.uiGroup.add_child(this._root);

        this._stageKeyId = global.stage.connect('key-press-event', (_actor, event) => {
            if (event.get_key_symbol() === Clutter.KEY_Escape) {
                this.close();
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });

        this._renderContent();
        this._schedulePoll();
        this._queryPowerProfiles(token);
    }

    _formatMinutes(totalMins) {
        const h = Math.floor(totalMins / 60);
        const m = totalMins % 60;
        if (h > 0)
            return this._t('bat.timeHm', { h, m });
        return this._t('bat.timeM', { m });
    }

    _statusCaption() {
        const s = this._state.status;
        if (s === 'Charging')
            return this._t('bat.charging');
        if (s === 'Discharging')
            return this._t('bat.discharging');
        if (s === 'Full')
            return this._t('bat.full');
        if (s === 'Not charging')
            return this._t('bat.notCharging');
        return this._t('bat.unknown');
    }

    _renderContent() {
        if (!this._isOpen || !this._contentHost || this._destroyed)
            return;
        this._contentHost.destroy_all_children();

        // Top Summary Row: Cairo Battery Gauge + Percentage + Status & Time Estimate
        const summary = new St.BoxLayout({
            style_class: 'aero7-bat-summary',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });
        summary.add_child(createBatteryGaugeCanvas(this._state));

        const infoCol = new St.BoxLayout({
            style_class: 'aero7-bat-summary-text',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_align: Clutter.ActorAlign.CENTER,
        });
        infoCol.add_child(new St.Label({
            style_class: 'aero7-bat-pct-title',
            text: `${this._state.percent}% — ${this._statusCaption()}`,
            x_align: Clutter.ActorAlign.START,
        }));

        if (this._state.timeMinutes !== null) {
            const timeStr = this._formatMinutes(this._state.timeMinutes);
            const key = this._state.status === 'Charging' ? 'bat.untilFull' : 'bat.remaining';
            infoCol.add_child(new St.Label({
                style_class: 'aero7-bat-sub-label',
                text: this._t(key, { time: timeStr }),
                x_align: Clutter.ActorAlign.START,
            }));
        }
        if (this._state.healthPct !== null) {
            infoCol.add_child(new St.Label({
                style_class: 'aero7-bat-sub-label',
                text: this._t('bat.health', { pct: this._state.healthPct }),
                x_align: Clutter.ActorAlign.START,
            }));
        }
        summary.add_child(infoCol);
        this._contentHost.add_child(summary);

        // Power Plans Radio List
        this._contentHost.add_child(new St.Label({
            style_class: 'aero7-bat-plans-header',
            text: this._t('bat.plansHeader'),
            x_align: Clutter.ActorAlign.START,
        }));

        const planMeta = [
            { id: 'balanced', titleKey: 'bat.planBalanced', descKey: 'bat.planBalancedDesc' },
            { id: 'power-saver', titleKey: 'bat.planSaver', descKey: 'bat.planSaverDesc' },
            { id: 'performance', titleKey: 'bat.planPerf', descKey: 'bat.planPerfDesc' },
        ];

        if (!this._powerProfiles.available) {
            this._contentHost.add_child(new St.Label({
                style_class: 'aero7-bat-unavail-label',
                text: this._t('bat.profilesUnavailable'),
                x_align: Clutter.ActorAlign.START,
            }));
        } else {
            const visiblePlans = planMeta.filter(p => this._powerProfiles.profiles.includes(p.id));
            for (const plan of visiblePlans) {
                const isActive = this._powerProfiles.active === plan.id;
                const row = new St.BoxLayout({
                    style_class: 'aero7-bat-plan-inner',
                    orientation: Clutter.Orientation.HORIZONTAL,
                    x_expand: true,
                });
                row.add_child(new St.Label({
                    style_class: isActive ? 'aero7-bat-radio active' : 'aero7-bat-radio',
                    text: isActive ? '●' : '○',
                    y_align: Clutter.ActorAlign.START,
                }));

                const textCol = new St.BoxLayout({
                    style_class: 'aero7-bat-plan-text',
                    orientation: Clutter.Orientation.VERTICAL,
                    x_expand: true,
                });
                textCol.add_child(new St.Label({
                    style_class: 'aero7-bat-plan-title',
                    text: this._t(plan.titleKey),
                    x_align: Clutter.ActorAlign.START,
                }));
                const descLbl = new St.Label({
                    style_class: 'aero7-bat-plan-desc',
                    text: this._t(plan.descKey),
                    x_align: Clutter.ActorAlign.START,
                });
                descLbl.clutter_text.line_wrap = true;
                textCol.add_child(descLbl);
                row.add_child(textCol);

                const btn = new St.Button({
                    style_class: isActive ? 'aero7-bat-plan-btn active' : 'aero7-bat-plan-btn',
                    x_expand: true,
                    can_focus: true,
                    child: row,
                });
                btn.connect('clicked', () => this._setPowerProfile(plan.id));
                this._contentHost.add_child(btn);
            }
        }

        this._layoutPopup();
    }

    _layoutPopup() {
        if (!this._isOpen || !this._root)
            return;
        const monitor = Main.layoutManager.primaryMonitor;
        if (!monitor)
            return;

        const barH = this._settings.get_int('taskbar-height');
        const popW = 316;
        const maxPopH = Math.min(420, Math.max(200, monitor.height - barH - 28));

        this._root.width = popW;
        const [, natH] = this._root.get_preferred_height(popW);
        const popH = Math.max(176, Math.min(maxPopH, Math.ceil(natH)));

        this._root.set_size(popW, popH);
        if (this._glassBackdrop?.actor)
            this._glassBackdrop.actor.set_size(popW, popH);

        let anchorX = monitor.x + monitor.width - popW - 80;
        if (this._anchorActor && this._anchorActor.get_stage()) {
            const [ax] = this._anchorActor.get_transformed_position();
            const [aw] = this._anchorActor.get_transformed_size();
            anchorX = Math.round(ax + aw / 2 - popW / 2);
        }
        const x = Math.max(monitor.x + 8, Math.min(anchorX, monitor.x + monitor.width - popW - 8));
        const y = Math.max(monitor.y + 8, monitor.y + monitor.height - barH - popH - 6);
        this._root.set_position(x, y);
    }

    updateSettings() {
        if (!this._isOpen || this._destroyed)
            return;
        if (this._glassBackdrop) {
            this._glassBackdrop.updateGlass({
                tintHex: this._settings.get_string('glass-tint-color'),
                opacity: Math.min(0.78, this._settings.get_double('glass-opacity') + 0.08),
                blurRadius: this._settings.get_int('blur-radius'),
                streakIntensity: this._settings.get_double('streak-intensity'),
            });
        }
        const curLang = getThemeLang(this._settings);
        if (this._lastLang && curLang !== this._lastLang) {
            const anchor = this._anchorActor;
            this.open(anchor);
            return;
        }
        this._lastLang = curLang;
        this._layoutPopup();
    }

    close() {
        this._queryToken += 1;
        this._isOpen = false;
        cancelActiveProcs(this._activeProcs);
        if (this._stageKeyId) {
            try { global.stage.disconnect(this._stageKeyId); } catch (_e) { /* ignore */ }
            this._stageKeyId = 0;
        }
        this._contentHost = null;
        this._glassBackdrop = null;
        if (this._root) {
            this._root.destroy();
            this._root = null;
        }
        if (this._overlay) {
            this._overlay.destroy();
            this._overlay = null;
        }
        if (!this._destroyed)
            this._schedulePoll();
    }

    destroy() {
        this._destroyed = true;
        this._stopPoll();
        this.close();
        this._anchorActor = null;
        this._onBeforeOpen = null;
        this._onStateChanged = null;
    }
}

// === 3. IBUS / XKB INPUT METHOD INDICATOR & WIN7 LANGUAGE SWITCHER FLYOUT ===

export class AeroInputMethodTray {
    constructor(settings, callbacks = {}) {
        this._settings = settings;
        this._onBeforeOpen = callbacks.onBeforeOpen || null;
        this._onStateChanged = callbacks.onStateChanged || null;

        this._isOpen = false;
        this._destroyed = false;
        this._anchorActor = null;
        this._lastLang = null;

        this._overlay = null;
        this._root = null;
        this._glassBackdrop = null;
        this._listBox = null;
        this._stageKeyId = 0;

        this._ism = null;
        this._ismSignals = [];
        this._connectInputSourceManager();
    }

    get isOpen() {
        return this._isOpen;
    }

    _t(key, vars = null) {
        return t(getThemeLang(this._settings), key, vars);
    }

    _connectInputSourceManager() {
        try {
            this._ism = InputSourceManager.getInputSourceManager();
        } catch (_e) {
            this._ism = null;
        }
        if (!this._ism) {
            this._emitState();
            return;
        }

        const sub = (sig, fn) => {
            try {
                const id = this._ism.connect(sig, fn);
                this._ismSignals.push([this._ism, id]);
            } catch (_e) {
                // Ignore
            }
        };
        sub('current-source-changed', () => {
            this._emitState();
            if (this._isOpen)
                this._renderSources();
        });
        sub('sources-changed', () => {
            this._emitState();
            if (this._isOpen)
                this._renderSources();
        });

        this._emitState();
    }

    _getOrderedSources() {
        if (!this._ism || !this._ism.inputSources)
            return [];
        try {
            return Object.values(this._ism.inputSources)
                .filter(Boolean)
                .sort((a, b) => (a.index ?? 0) - (b.index ?? 0));
        } catch (_e) {
            return [];
        }
    }

    getStateSummary() {
        const sources = this._getOrderedSources();
        const cur = this._ism?.currentSource || sources[0] || null;
        if (!cur || sources.length === 0) {
            return {
                available: false,
                shortCode: 'EN',
                displayName: '',
                count: 0,
            };
        }
        return {
            available: true,
            shortCode: resolveInputShortCode(cur),
            displayName: cur.displayName || cur.id || '',
            count: sources.length,
        };
    }

    _emitState() {
        if (this._destroyed)
            return;
        this._onStateChanged?.(this.getStateSummary());
    }

    toggle(anchorActor = null) {
        if (this._isOpen) {
            this.close();
            return;
        }
        this.open(anchorActor);
    }

    open(anchorActor = null) {
        if (this._destroyed)
            return;
        const monitor = Main.layoutManager.primaryMonitor;
        if (!monitor)
            return;

        if (this._onBeforeOpen)
            this._onBeforeOpen();
        this.close();

        this._isOpen = true;
        this._anchorActor = anchorActor;
        this._lastLang = getThemeLang(this._settings);

        const barH = this._settings.get_int('taskbar-height');

        this._overlay = new St.Widget({
            x: monitor.x,
            y: monitor.y,
            width: monitor.width,
            height: Math.max(1, monitor.height - barH),
            reactive: true,
        });
        this._overlay.connect('button-press-event', () => {
            this.close();
            return Clutter.EVENT_STOP;
        });
        Main.uiGroup.add_child(this._overlay);

        this._root = new St.Widget({
            style_class: 'aero7-quick-popup-root aero7-ime-popup-root',
            layout_manager: new Clutter.BinLayout(),
            reactive: true,
        });

        this._glassBackdrop = createGlassBackdrop({
            styleClass: 'aero7-quick-glass',
            blurRadius: this._settings.get_int('blur-radius'),
            brightness: 0.94,
            tintHex: this._settings.get_string('glass-tint-color'),
            opacity: Math.min(0.78, this._settings.get_double('glass-opacity') + 0.08),
            streakIntensity: this._settings.get_double('streak-intensity'),
            glossSplit: 0.28,
            rimStrength: 0.86,
            radius: 7.0,
        });
        this._root.add_child(this._glassBackdrop.actor);

        const frame = new St.BoxLayout({
            style_class: 'aero7-ime-flyout-frame',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
        });

        const body = new St.BoxLayout({
            style_class: 'aero7-ime-flyout-body',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
        });

        const header = new St.BoxLayout({
            style_class: 'aero7-ime-header',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });
        header.add_child(new St.Icon({
            icon_name: 'input-keyboard-symbolic',
            icon_size: 16,
            style_class: 'aero7-ime-header-icon',
            y_align: Clutter.ActorAlign.CENTER,
        }));
        header.add_child(new St.Label({
            style_class: 'aero7-ime-header-title',
            text: this._t('ime.title'),
            x_expand: true,
            y_align: Clutter.ActorAlign.CENTER,
        }));
        body.add_child(header);

        this._listBox = new St.BoxLayout({
            style_class: 'aero7-ime-list',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
        });
        body.add_child(this._listBox);

        const footer = new St.BoxLayout({
            style_class: 'aero7-flyout-footer',
            orientation: Clutter.Orientation.HORIZONTAL,
            x_expand: true,
        });
        const regionBtn = new St.Button({
            style_class: 'aero7-flyout-link-btn',
            label: this._t('ime.regionSettings'),
            x_expand: true,
            x_align: Clutter.ActorAlign.START,
            y_align: Clutter.ActorAlign.CENTER,
        });
        regionBtn.connect('clicked', () => {
            this.close();
            launchControlPanel('region');
        });
        footer.add_child(regionBtn);

        const kbBtn = new St.Button({
            style_class: 'aero7-flyout-icon-tool-btn',
            child: new St.Icon({ icon_name: 'preferences-desktop-keyboard-symbolic', icon_size: 14 }),
            accessible_name: this._t('ime.keyboardSettings'),
            y_align: Clutter.ActorAlign.CENTER,
        });
        kbBtn.connect('clicked', () => {
            this.close();
            try {
                GLib.spawn_command_line_async('gnome-control-center keyboard');
            } catch (_e) {
                // Ignore
            }
        });
        footer.add_child(kbBtn);

        body.add_child(footer);
        frame.add_child(body);
        this._root.add_child(frame);
        Main.uiGroup.add_child(this._root);

        this._stageKeyId = global.stage.connect('key-press-event', (_actor, event) => {
            if (event.get_key_symbol() === Clutter.KEY_Escape) {
                this.close();
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });

        this._renderSources();
    }

    _renderSources() {
        if (!this._isOpen || !this._listBox || this._destroyed)
            return;
        this._listBox.destroy_all_children();

        const sources = this._getOrderedSources();
        const cur = this._ism?.currentSource || null;

        if (sources.length === 0) {
            this._listBox.add_child(new St.Label({
                style_class: 'aero7-ime-empty-label',
                text: this._t('ime.noSources'),
                x_align: Clutter.ActorAlign.START,
            }));
            this._layoutPopup();
            return;
        }

        for (const source of sources) {
            const isActive = cur === source || (cur && cur.index === source.index && cur.id === source.id);
            const code = resolveInputShortCode(source);
            const engineLabel = source.type === 'ibus'
                ? this._t('ime.engineIbus')
                : this._t('ime.engineXkb');

            const row = new St.BoxLayout({
                style_class: 'aero7-ime-row-inner',
                orientation: Clutter.Orientation.HORIZONTAL,
                x_expand: true,
            });
            row.add_child(new St.Label({
                style_class: isActive ? 'aero7-ime-code-badge active' : 'aero7-ime-code-badge',
                text: code,
                x_align: Clutter.ActorAlign.CENTER,
                y_align: Clutter.ActorAlign.CENTER,
            }));

            const textCol = new St.BoxLayout({
                style_class: 'aero7-ime-row-text',
                orientation: Clutter.Orientation.VERTICAL,
                x_expand: true,
                y_align: Clutter.ActorAlign.CENTER,
            });
            const nameLbl = new St.Label({
                style_class: 'aero7-ime-row-name',
                text: source.displayName || source.id || code,
                x_align: Clutter.ActorAlign.START,
            });
            nameLbl.clutter_text.ellipsize = Pango.EllipsizeMode.END;
            textCol.add_child(nameLbl);

            textCol.add_child(new St.Label({
                style_class: 'aero7-ime-row-sub',
                text: engineLabel,
                x_align: Clutter.ActorAlign.START,
            }));
            row.add_child(textCol);

            if (isActive) {
                row.add_child(new St.Label({
                    style_class: 'aero7-ime-check',
                    text: '✓',
                    y_align: Clutter.ActorAlign.CENTER,
                }));
            }

            const btn = new St.Button({
                style_class: isActive ? 'aero7-ime-row-btn active' : 'aero7-ime-row-btn',
                x_expand: true,
                can_focus: true,
                child: row,
            });
            btn.connect('clicked', () => {
                this.close();
                try {
                    source.activate(true);
                } catch (_e) {
                    // Ignore
                }
            });
            this._listBox.add_child(btn);
        }

        if (sources.length === 1) {
            const hint = new St.Label({
                style_class: 'aero7-ime-hint-label',
                text: this._t('ime.singleHint'),
                x_align: Clutter.ActorAlign.START,
            });
            hint.clutter_text.line_wrap = true;
            this._listBox.add_child(hint);
        }

        this._layoutPopup();
    }

    _layoutPopup() {
        if (!this._isOpen || !this._root)
            return;
        const monitor = Main.layoutManager.primaryMonitor;
        if (!monitor)
            return;

        const barH = this._settings.get_int('taskbar-height');
        const popW = 280;
        const maxPopH = Math.min(380, Math.max(160, monitor.height - barH - 28));

        this._root.width = popW;
        const [, natH] = this._root.get_preferred_height(popW);
        const popH = Math.max(132, Math.min(maxPopH, Math.ceil(natH)));

        this._root.set_size(popW, popH);
        if (this._glassBackdrop?.actor)
            this._glassBackdrop.actor.set_size(popW, popH);

        let anchorX = monitor.x + monitor.width - popW - 100;
        if (this._anchorActor && this._anchorActor.get_stage()) {
            const [ax] = this._anchorActor.get_transformed_position();
            const [aw] = this._anchorActor.get_transformed_size();
            anchorX = Math.round(ax + aw / 2 - popW / 2);
        }
        const x = Math.max(monitor.x + 8, Math.min(anchorX, monitor.x + monitor.width - popW - 8));
        const y = Math.max(monitor.y + 8, monitor.y + monitor.height - barH - popH - 6);
        this._root.set_position(x, y);
    }

    updateSettings() {
        if (!this._isOpen || this._destroyed)
            return;
        if (this._glassBackdrop) {
            this._glassBackdrop.updateGlass({
                tintHex: this._settings.get_string('glass-tint-color'),
                opacity: Math.min(0.78, this._settings.get_double('glass-opacity') + 0.08),
                blurRadius: this._settings.get_int('blur-radius'),
                streakIntensity: this._settings.get_double('streak-intensity'),
            });
        }
        const curLang = getThemeLang(this._settings);
        if (this._lastLang && curLang !== this._lastLang) {
            const anchor = this._anchorActor;
            this.open(anchor);
            return;
        }
        this._lastLang = curLang;
        this._layoutPopup();
    }

    close() {
        this._isOpen = false;
        if (this._stageKeyId) {
            try { global.stage.disconnect(this._stageKeyId); } catch (_e) { /* ignore */ }
            this._stageKeyId = 0;
        }
        this._listBox = null;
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
        for (const [obj, id] of this._ismSignals) {
            try { obj.disconnect(id); } catch (_e) { /* ignore */ }
        }
        this._ismSignals = [];
        this._ism = null;
        this._anchorActor = null;
        this._onBeforeOpen = null;
        this._onStateChanged = null;
    }
}

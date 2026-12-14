// Aero7 Glass - System Tray Extras Coordinator (M2.4 / M7.2 / Wave 12 Phase 2)
// Hosts `AeroHiddenIconsFlyout` (Win7 ▲ glass grid bubble with SNI/panel aggregation & pinned-sni-ids sync)
// and re-exports `SniTrayWatcher`, `createSniIconActor`, `AeroBatteryTray`, `AeroInputMethodTray`,
// and `resolveInputShortCode` from `./shared/traySniWatcher.js` & `./shared/trayPowerIme.js`.

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import Pango from 'gi://Pango';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import { launchControlPanel } from './actionCenterFlyout.js';
import {
    getMonitorMetrics,
    getMonitorWorkArea,
} from './displayMetrics.js';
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
import { launchAeroApp } from './shared/processUtils.js';
import {
    PINNED_SNI_SETTINGS_KEY,
    SNI_FALLBACK_STRINGS,
    SniTrayWatcher,
    createSniIconActor,
    humanizeRoleName,
} from './shared/traySniWatcher.js';
import {
    AeroBatteryTray,
    AeroInputMethodTray,
    resolveInputShortCode,
} from './shared/trayPowerIme.js';

export {
    AeroBatteryTray,
    AeroInputMethodTray,
    SniTrayWatcher,
    createSniIconActor,
    resolveInputShortCode,
};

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

// === WIN7 SHOW HIDDEN ICONS (▲) GLASS GRID BUBBLE ===

export class AeroHiddenIconsFlyout {
    constructor(settings, callbacks = {}) {
        this._settings = settings;
        this._onBeforeOpen = callbacks.onBeforeOpen || null;
        this._onSniChangedCallback = callbacks.onSniChanged || null;

        this._isOpen = false;
        this._destroyed = false;
        this._anchorActor = null;
        this._lastLang = null;

        this._overlay = null;
        this._root = null;
        this._glassBackdrop = null;
        this._contentHost = null;
        this._disconnectEscape = null;
        this._activeSubmenuEntry = null;
        this._menuFetchToken = 0;
        this._localPinnedSniIds = new Set();

        this._disconnectMonitorsChanged = connectMonitorsChangedAutoClose(() => {
            if (this._isOpen)
                this.close();
        });

        this._sniWatcher = new SniTrayWatcher({
            onChanged: () => this._handleSniChanged(),
            allowFallbackWatcher: true,
        });
    }

    get isOpen() {
        return this._isOpen;
    }

    _t(key, vars = null) {
        return t(getThemeLang(this._settings), key, vars);
    }

    _tFallback(key, fallbackEn, vars = null) {
        const lang = getThemeLang(this._settings);
        const translated = t(lang, key, vars);
        if (translated && translated !== key)
            return translated;
        const entry = SNI_FALLBACK_STRINGS[key];
        let val = (entry && (entry[lang] || entry.en)) || fallbackEn || key;
        if (typeof val === 'string' && vars) {
            for (const [k, v] of Object.entries(vars))
                val = val.replaceAll(`{${k}}`, String(v));
        }
        return val;
    }

    _hasPinnedSniKey() {
        try {
            return Boolean(this._settings?.settings_schema?.has_key?.(PINNED_SNI_SETTINGS_KEY));
        } catch (_e) {
            return false;
        }
    }

    _getPinnedSniSchemaType() {
        try {
            const keySchema = this._settings?.settings_schema?.get_key?.(PINNED_SNI_SETTINGS_KEY);
            return keySchema?.get_value_type?.()?.dup_string?.() || 'as';
        } catch (_e) {
            return 'as';
        }
    }

    _readPinnedSniIds() {
        if (!this._hasPinnedSniKey())
            return new Set(this._localPinnedSniIds);
        try {
            const typeStr = this._getPinnedSniSchemaType();
            let list = [];
            if (typeStr === 's') {
                const raw = (this._settings.get_string(PINNED_SNI_SETTINGS_KEY) || '').trim();
                if (raw.startsWith('[')) {
                    const parsed = JSON.parse(raw);
                    if (Array.isArray(parsed))
                        list = parsed.map(x => String(x || '').trim()).filter(Boolean);
                } else if (raw) {
                    list = raw.split(/[\n,;]+/).map(x => x.trim()).filter(Boolean);
                }
            } else {
                list = (this._settings.get_strv(PINNED_SNI_SETTINGS_KEY) || [])
                    .map(x => String(x || '').trim())
                    .filter(Boolean);
            }
            this._localPinnedSniIds = new Set(list);
            return new Set(list);
        } catch (_e) {
            return new Set(this._localPinnedSniIds);
        }
    }

    _writePinnedSniIds(idSet) {
        const cleanList = [...new Set([...idSet].map(x => String(x || '').trim()).filter(Boolean))];
        this._localPinnedSniIds = new Set(cleanList);
        if (this._hasPinnedSniKey()) {
            try {
                const typeStr = this._getPinnedSniSchemaType();
                if (typeStr === 's')
                    this._settings.set_string(PINNED_SNI_SETTINGS_KEY, cleanList.join(','));
                else
                    this._settings.set_strv(PINNED_SNI_SETTINGS_KEY, cleanList);
            } catch (_e) {
                // Keep in-memory state if schema key is read-only or type-mismatched
            }
        }
        this._onSniChangedCallback?.(this.getSniStateSummary());
    }

    isSniPinned(sniId) {
        if (!sniId)
            return false;
        return this._readPinnedSniIds().has(String(sniId));
    }

    toggleSniPinned(sniId) {
        const id = String(sniId || '').trim();
        if (!id)
            return false;
        const pinned = this._readPinnedSniIds();
        let nextState;
        if (pinned.has(id)) {
            pinned.delete(id);
            nextState = false;
        } else {
            pinned.add(id);
            nextState = true;
        }
        this._writePinnedSniIds(pinned);
        if (this._isOpen)
            this._renderBody();
        return nextState;
    }

    getSniItems() {
        const pinnedSet = this._readPinnedSniIds();
        const items = this._sniWatcher ? this._sniWatcher.getItems() : [];
        return items.map(item => ({
            ...item,
            pinned: pinnedSet.has(item.stableId) || (item.id ? pinnedSet.has(item.id) : false),
        }));
    }

    getPinnedSniItems() {
        return this.getSniItems().filter(item => item.pinned);
    }

    getSniStateSummary() {
        const items = this.getSniItems();
        return {
            mode: this._sniWatcher?.mode || 'idle',
            totalCount: items.length,
            pinnedCount: items.filter(i => i.pinned).length,
            items,
        };
    }

    activateSniItem(item, x, y) {
        this._sniWatcher?.activateItem(item, x, y);
    }

    secondaryActivateSniItem(item, x, y) {
        this._sniWatcher?.secondaryActivateItem(item, x, y);
    }

    contextMenuSniItem(item, x, y) {
        this._sniWatcher?.contextMenuItem(item, x, y);
    }

    /**
     * Open the hidden-icons glass flyout directly on a pinned SNI item's context/DBusMenu view
     * (used by taskbar pinned SNI right-click and menu-only SNI buttons).
     */
    openSniItemMenu(sniItem, anchorActor = null) {
        if (this._destroyed || !sniItem)
            return;
        this.open(anchorActor);
        if (!this._isOpen)
            return;
        const aggregated = this._collectAggregatedTrayEntries();
        const match = aggregated.find((e) =>
            e.kind === 'sni' && (e.sniItem?.serviceKey === sniItem.serviceKey || e.stableId === sniItem.stableId)
        );
        const entry = match || {
            kind: 'sni',
            stableId: sniItem.stableId,
            label: sniItem.label,
            tooltip: [sniItem.tooltipTitle, sniItem.tooltipBody]
                .filter(Boolean)
                .filter((v, idx, arr) => arr.indexOf(v) === idx)
                .join(' — '),
            pinned: this.isSniPinned(sniItem.stableId),
            sniItem,
            panelIndicator: null,
        };
        this._openSniContextMenu(entry);
    }

    _handleSniChanged() {
        if (this._destroyed)
            return;
        this._onSniChangedCallback?.(this.getSniStateSummary());
        if (this._isOpen && !this._activeSubmenuEntry)
            this._renderBody();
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
            const indId = String(indicator._indicator?.id || '').trim();
            const label = (
                indicator._indicator?.title ||
                indicator._indicator?.tooltipTitle ||
                indicator.accessible_name ||
                indId ||
                humanizeRoleName(role)
            ).trim();

            results.push({
                kind: 'panel',
                role,
                stableId: indId || role,
                label: label || humanizeRoleName(role),
                iconInfo,
                indicator,
            });
        }
        return results;
    }

    _collectAggregatedTrayEntries() {
        const pinnedSet = this._readPinnedSniIds();
        const sniItems = this.getSniItems();
        const panelIndicators = this._collectPanelIndicators();

        const sniEntries = sniItems.map(item => ({
            kind: 'sni',
            stableId: item.stableId,
            label: item.label,
            tooltip: [item.tooltipTitle, item.tooltipBody]
                .filter(Boolean)
                .filter((v, idx, arr) => arr.indexOf(v) === idx)
                .join(' — '),
            pinned: item.pinned,
            sniItem: item,
            panelIndicator: null,
        }));

        const extraPanelEntries = [];
        for (const pEntry of panelIndicators) {
            const pIdLower = String(pEntry.stableId || '').toLowerCase();
            const pRoleLower = String(pEntry.role || '').toLowerCase();
            const pLabelLower = String(pEntry.label || '').toLowerCase();

            let matched = null;
            for (const sEntry of sniEntries) {
                const sIdLower = String(sEntry.sniItem.id || '').toLowerCase();
                const sSvcLower = String(sEntry.sniItem.serviceKey || '').toLowerCase();
                const sLabelLower = String(sEntry.label || '').toLowerCase();
                if ((sIdLower && (pIdLower === sIdLower || pRoleLower.includes(sIdLower))) ||
                    (pIdLower && sSvcLower.includes(pIdLower)) ||
                    (pRoleLower.includes('appindicator') && pLabelLower && pLabelLower === sLabelLower)) {
                    matched = sEntry;
                    break;
                }
            }
            if (matched) {
                if (!matched.panelIndicator)
                    matched.panelIndicator = pEntry.indicator;
            } else {
                extraPanelEntries.push({
                    ...pEntry,
                    tooltip: '',
                    pinned: pinnedSet.has(pEntry.stableId),
                });
            }
        }

        const combined = [...sniEntries, ...extraPanelEntries];
        combined.sort((a, b) => {
            if (Boolean(a.pinned) !== Boolean(b.pinned))
                return a.pinned ? -1 : 1;
            return a.label.localeCompare(b.label);
        });
        return combined;
    }

    _activateIndicatorEntry(entry) {
        if (!entry)
            return;
        if (entry.kind === 'sni') {
            this._activateSniEntry(entry);
            return;
        }
        const indicator = entry.indicator;
        if (!indicator)
            return;

        const menuItems = extractIndicatorMenuItems(indicator);
        if (menuItems.length > 0) {
            this._openInlineContextView(entry, menuItems);
            return;
        }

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

    _activateSniEntry(entry) {
        const sniItem = entry?.sniItem;
        if (!sniItem)
            return;
        if (sniItem.itemIsMenu && (sniItem.menuPath || entry.panelIndicator)) {
            this._openSniContextMenu(entry);
            return;
        }
        const [px, py] = global.get_pointer();
        this.close();
        this._sniWatcher?.activateItem(sniItem, px, py);
    }

    _secondaryActivateSniEntry(entry) {
        const sniItem = entry?.sniItem;
        if (!sniItem)
            return;
        const [px, py] = global.get_pointer();
        this.close();
        this._sniWatcher?.secondaryActivateItem(sniItem, px, py);
    }

    _openInlineContextView(entry, initialMenuItems = []) {
        this._activeSubmenuEntry = {
            entry,
            menuItems: initialMenuItems,
        };
        this._renderBody();
    }

    _openSniContextMenu(entry) {
        if (!entry || !this._isOpen || this._destroyed)
            return;
        const panelItems = entry.panelIndicator
            ? extractIndicatorMenuItems(entry.panelIndicator)
            : [];
        this._activeSubmenuEntry = {
            entry,
            menuItems: panelItems,
        };
        this._renderBody();

        const sniItem = entry.sniItem;
        if (sniItem && sniItem.menuPath && this._sniWatcher) {
            const token = ++this._menuFetchToken;
            this._sniWatcher.fetchDbusMenuItems(sniItem).then((dbusItems) => {
                if (this._destroyed || !this._isOpen || token !== this._menuFetchToken)
                    return;
                if (!this._activeSubmenuEntry || this._activeSubmenuEntry.entry !== entry)
                    return;
                if (dbusItems.length > 0) {
                    this._activeSubmenuEntry.menuItems = dbusItems.map(m => ({
                        label: m.label,
                        reactive: m.reactive,
                        activate: () => this._sniWatcher?.triggerDbusMenuItem(sniItem, m.id),
                    }));
                    this._renderBody();
                }
            }).catch(() => { /* ignore */ });
        }
    }

    open(anchorActor = null) {
        if (this._destroyed)
            return;
        const monitor = resolveFlyoutMonitor(anchorActor);
        if (!monitor)
            return;

        if (this._onBeforeOpen)
            this._onBeforeOpen();
        this.close();

        this._isOpen = true;
        this._anchorActor = anchorActor;
        this._lastLang = getThemeLang(this._settings);
        this._activeSubmenuEntry = null;

        this._overlay = createFlyoutOverlay(monitor, this._settings, () => this.close());
        Main.uiGroup.add_child(this._overlay);

        this._root = new St.Widget({
            style_class: 'aero7-quick-popup-root aero7-hidden-popup-root',
            layout_manager: new Clutter.BinLayout(),
            reactive: true,
        });

        this._glassBackdrop = createFlyoutGlassBackdrop(this._settings);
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

        this._disconnectEscape = connectStageEscapeDismiss(() => {
            if (this._activeSubmenuEntry) {
                this._activeSubmenuEntry = null;
                this._renderBody();
            } else {
                this.close();
            }
        });

        this._renderBody();
    }

    _buildTileGrid(tiles, columns = 3, iconSize = 20, stageIconSize = 20) {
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

                let iconActor;
                if (typeof tile.createIcon === 'function') {
                    iconActor = tile.createIcon(iconSize, stageIconSize);
                } else {
                    iconActor = new St.Icon({
                        style_class: 'aero7-hidden-tile-icon',
                        icon_size: iconSize,
                        x_align: Clutter.ActorAlign.CENTER,
                    });
                    if (tile.gicon)
                        iconActor.gicon = tile.gicon;
                    else
                        iconActor.icon_name = tile.iconName || 'application-x-executable-symbolic';
                }

                if (tile.pinned) {
                    const iconWrap = new St.Widget({
                        layout_manager: new Clutter.BinLayout(),
                        x_align: Clutter.ActorAlign.CENTER,
                        y_align: Clutter.ActorAlign.CENTER,
                    });
                    iconWrap.add_child(iconActor);
                    const pinBadge = new St.Bin({
                        x_expand: true,
                        y_expand: true,
                        x_align: Clutter.ActorAlign.END,
                        y_align: Clutter.ActorAlign.START,
                        child: new St.Icon({
                            icon_name: 'view-pin-symbolic',
                            icon_size: Math.max(8, Math.round(iconSize * 0.5)),
                            style: 'color: #1f6cb0;',
                        }),
                    });
                    iconWrap.add_child(pinBadge);
                    inner.add_child(iconWrap);
                } else {
                    inner.add_child(iconActor);
                }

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
                    accessible_name: tile.tooltip ? `${tile.label} — ${tile.tooltip}` : tile.label,
                    child: inner,
                });
                if (tile.pinned)
                    btn.style = 'border-color: rgba(74, 144, 217, 0.55); background-color: rgba(226, 242, 255, 0.45);';

                btn.connect('clicked', () => tile.onClick?.());
                if (tile.onRightClick || tile.onMiddleClick) {
                    btn.connect('button-press-event', (_actor, event) => {
                        const button = event.get_button();
                        if (button === 3 && tile.onRightClick) {
                            tile.onRightClick();
                            return Clutter.EVENT_STOP;
                        }
                        if (button === 2 && tile.onMiddleClick) {
                            tile.onMiddleClick();
                            return Clutter.EVENT_STOP;
                        }
                        return Clutter.EVENT_PROPAGATE;
                    });
                }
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

        const monitor = resolveFlyoutMonitor(this._anchorActor);
        const metrics = getMonitorMetrics(monitor, this._settings);
        const stageScale = metrics.stageScale || 1;
        const tileIconSize = metrics.toIcon ? metrics.toIcon(20) : 20;
        const tileStageIconSize = metrics.toStage ? metrics.toStage(20) : 20;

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

            if (entry.tooltip && entry.tooltip !== entry.label) {
                const ttLbl = new St.Label({
                    style_class: 'aero7-flyout-status-banner',
                    text: entry.tooltip,
                    x_expand: true,
                });
                ttLbl.clutter_text.line_wrap = true;
                this._contentHost.add_child(ttLbl);
            }

            const subList = new St.BoxLayout({
                style_class: 'aero7-hidden-submenu-list',
                orientation: Clutter.Orientation.VERTICAL,
                x_expand: true,
            });

            const addActionRow = (label, onActivate, reactive = true) => {
                const rowBtn = new St.Button({
                    style_class: 'aero7-hidden-submenu-item',
                    x_expand: true,
                    reactive,
                    can_focus: reactive,
                    child: new St.Label({
                        text: label,
                        x_align: Clutter.ActorAlign.START,
                    }),
                });
                if (reactive)
                    rowBtn.connect('clicked', onActivate);
                subList.add_child(rowBtn);
            };

            if (entry.kind === 'sni' && entry.sniItem) {
                addActionRow(
                    this._tFallback('tray.sniActivate', 'Open / Activate'),
                    () => {
                        const [px, py] = global.get_pointer();
                        this.close();
                        this._sniWatcher?.activateItem(entry.sniItem, px, py);
                    }
                );
                addActionRow(
                    this._tFallback('tray.sniSecondaryActivate', 'Secondary Action'),
                    () => {
                        const [px, py] = global.get_pointer();
                        this.close();
                        this._sniWatcher?.secondaryActivateItem(entry.sniItem, px, py);
                    }
                );
                addActionRow(
                    this._tFallback('tray.sniContextMenu', 'App Context Menu'),
                    () => {
                        const [px, py] = global.get_pointer();
                        this.close();
                        this._sniWatcher?.contextMenuItem(entry.sniItem, px, py);
                    }
                );
            }

            if (entry.stableId) {
                const currentlyPinned = this.isSniPinned(entry.stableId);
                const pinLabel = currentlyPinned
                    ? this._tFallback('tray.hideInPopup', 'Hide in hidden icons popup')
                    : this._tFallback('tray.pinToTaskbar', 'Show icon on taskbar');
                addActionRow(pinLabel, () => {
                    this.toggleSniPinned(entry.stableId);
                });
            }

            if (menuItems.length > 0) {
                subList.add_child(new St.Widget({
                    style_class: 'aero7-hidden-sep',
                    x_expand: true,
                }));
                for (const mItem of menuItems.slice(0, 12)) {
                    addActionRow(
                        mItem.label,
                        () => {
                            this.close();
                            mItem.activate();
                        },
                        mItem.reactive
                    );
                }
            }

            this._contentHost.add_child(subList);
            this._layoutPopup();
            return;
        }

        const trayEntries = this._collectAggregatedTrayEntries();
        if (trayEntries.length > 0) {
            const hasNativeSni = trayEntries.some(e => e.kind === 'sni');
            const captionText = hasNativeSni
                ? this._tFallback('tray.sniApps', 'App Tray Icons (SNI)')
                : this._t('tray.extSection');
            this._contentHost.add_child(new St.Label({
                style_class: 'aero7-hidden-section-caption',
                text: captionText,
                x_align: Clutter.ActorAlign.START,
            }));

            const proxyTiles = trayEntries.map(entry => ({
                label: entry.label,
                tooltip: entry.tooltip || '',
                pinned: Boolean(entry.pinned),
                gicon: entry.kind === 'panel' ? entry.iconInfo?.gicon : null,
                iconName: entry.kind === 'panel' ? entry.iconInfo?.iconName : null,
                createIcon: entry.kind === 'sni'
                    ? (icoSz, stgSz) => createSniIconActor(entry.sniItem, icoSz, stgSz)
                    : null,
                onClick: () => this._activateIndicatorEntry(entry),
                onMiddleClick: entry.kind === 'sni'
                    ? () => this._secondaryActivateSniEntry(entry)
                    : null,
                onRightClick: () => {
                    if (entry.kind === 'sni') {
                        this._openSniContextMenu(entry);
                    } else {
                        const menuItems = extractIndicatorMenuItems(entry.indicator);
                        this._openInlineContextView(entry, menuItems);
                    }
                },
            }));

            const grid = this._buildTileGrid(proxyTiles, 3, tileIconSize, tileStageIconSize);
            if (proxyTiles.length > 9) {
                const scroll = new St.ScrollView({
                    overlay_scrollbars: true,
                    hscrollbar_policy: St.PolicyType.NEVER,
                    vscrollbar_policy: St.PolicyType.AUTOMATIC,
                    style: `max-height: ${Math.round(186 * stageScale)}px;`,
                });
                scroll.set_child(grid);
                this._contentHost.add_child(scroll);
            } else {
                this._contentHost.add_child(grid);
            }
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
                        Gio.Subprocess.new(['gnome-extensions', 'prefs', 'aero7-glass@aero7-theme'], Gio.SubprocessFlags.NONE);
                    } catch (_e) {
                        // Ignore
                    }
                },
            },
        ];
        this._contentHost.add_child(this._buildTileGrid(quickTiles, 3, tileIconSize, tileStageIconSize));
        this._layoutPopup();
    }

    _layoutPopup() {
        if (!this._isOpen || !this._root)
            return;
        const monitor = resolveFlyoutMonitor(this._anchorActor);
        if (!monitor)
            return;

        const metrics = getMonitorMetrics(monitor, this._settings);
        const workArea = getMonitorWorkArea(monitor, this._settings);
        const stageScale = metrics.stageScale || 1;
        const margin = Math.round(8 * stageScale);
        const gap = Math.round(6 * stageScale);

        const popW = Math.min(Math.round(268 * stageScale), Math.max(Math.round(200 * stageScale), workArea.width - margin * 2));
        const maxPopH = Math.min(
            Math.round(460 * stageScale),
            Math.max(Math.round(180 * stageScale), workArea.height - margin * 2 - gap)
        );

        this._root.width = popW;
        const [, natH] = this._root.get_preferred_height(popW);
        const popH = Math.max(Math.round(168 * stageScale), Math.min(maxPopH, Math.ceil(natH)));

        positionFlyoutPopup(this._root, this._glassBackdrop, {
            monitor,
            settings: this._settings,
            anchorActor: this._anchorActor,
            width: popW,
            height: popH,
            edgeMargin: margin,
            bottomGap: gap,
            rightFallbackPad: Math.round(120 * stageScale),
        });
    }

    updateSettings() {
        if (this._destroyed)
            return;
        this._onSniChangedCallback?.(this.getSniStateSummary());
        if (!this._isOpen)
            return;
        updateFlyoutGlassBackdrop(this._glassBackdrop, this._settings);
        const curLang = getThemeLang(this._settings);
        if (this._lastLang && curLang !== this._lastLang) {
            const anchor = this._anchorActor;
            this.open(anchor);
            return;
        }
        this._lastLang = curLang;
        this._renderBody();
    }

    close() {
        this._menuFetchToken += 1;
        this._isOpen = false;
        this._activeSubmenuEntry = null;
        this._disconnectEscape?.();
        this._disconnectEscape = null;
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
        this._disconnectMonitorsChanged?.();
        this._disconnectMonitorsChanged = null;
        if (this._sniWatcher) {
            this._sniWatcher.destroy();
            this._sniWatcher = null;
        }
        this._localPinnedSniIds.clear();
        this._anchorActor = null;
        this._onBeforeOpen = null;
        this._onSniChangedCallback = null;
    }
}

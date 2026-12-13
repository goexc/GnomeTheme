// Aero7 Glass - GTK4 / Libadwaita Extension Preferences (v0.3 Multilingual)
// Supports independent live switching of Management Plugin UI Language and Desktop Theme UI Language:
// Auto (Follow System), English, 简体中文, 繁體中文（台灣）, 日本語, 한국어.

import Adw from 'gi://Adw';
import Cairo from 'gi://cairo';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Gtk from 'gi://Gtk';

import { ExtensionPreferences } from 'resource:///org/gnome/Shell/Extensions/js/extensions/prefs.js';
import {
    LANGUAGE_CODES,
    getLanguageLabels,
    getPluginLang,
    t,
} from './modules/i18n.js';

const PRESETS = [
    { key: 'color.sky', hex: '#246BB2' },
    { key: 'color.frost', hex: '#6A94B8' },
    { key: 'color.twilight', hex: '#3D357A' },
    { key: 'color.leaf', hex: '#2D6E3A' },
    { key: 'color.ruby', hex: '#8A2828' },
    { key: 'color.graphite', hex: '#2F3944' },
];

const WIN_MODES = ['gtk-auto', 'all', 'off'];
const MULTI_MON_MODES = ['primary-only', 'all-mirrors', 'per-monitor'];
const COMBINE_MODES = ['always', 'when-full', 'never'];
const ICON_SIZES = ['small', 'medium', 'large'];
const CURSOR_SIZES = [24, 32, 48, 64, 96, 128];
const DEFAULT_CURSOR_THEME = 'Aero7-Cursors';
const DEFAULT_CURSOR_SIZE = 32;

function nearestCursorSizeIndex(size) {
    const exact = CURSOR_SIZES.indexOf(size);
    if (exact >= 0)
        return exact;
    let bestIdx = 1; // 32px default
    let bestDiff = Infinity;
    for (let i = 0; i < CURSOR_SIZES.length; i++) {
        const diff = Math.abs(CURSOR_SIZES[i] - size);
        if (diff < bestDiff) {
            bestDiff = diff;
            bestIdx = i;
        }
    }
    return bestIdx;
}

function esc(str) {
    return GLib.markup_escape_text(String(str ?? ''), -1);
}

function hexToRgb(hex) {
    const clean = hex.replace('#', '');
    return [
        parseInt(clean.slice(0, 2), 16) / 255,
        parseInt(clean.slice(2, 4), 16) / 255,
        parseInt(clean.slice(4, 6), 16) / 255,
    ];
}

function createGlassChip(hex) {
    const [r, g, b] = hexToRgb(hex);
    const da = new Gtk.DrawingArea({
        content_width: 16,
        content_height: 16,
        valign: Gtk.Align.CENTER,
    });
    da.set_draw_func((_area, cr, w, h) => {
        const grad = new Cairo.LinearGradient(0, 0, 0, h);
        grad.addColorStopRGB(0.0, Math.min(1, r + 0.35), Math.min(1, g + 0.35), Math.min(1, b + 0.35));
        grad.addColorStopRGB(0.48, r, g, b);
        grad.addColorStopRGB(0.52, r * 0.72, g * 0.72, b * 0.72);
        grad.addColorStopRGB(1.0, Math.min(1, r + 0.14), Math.min(1, g + 0.14), Math.min(1, b + 0.14));
        cr.rectangle(1, 1, w - 2, h - 2);
        cr.setSource(grad);
        cr.fill();
        cr.rectangle(0.5, 0.5, w - 1, h - 1);
        cr.setSourceRGBA(0.08, 0.16, 0.28, 0.68);
        cr.setLineWidth(1.0);
        cr.stroke();
        cr.moveTo(1.5, 1.5);
        cr.lineTo(w - 1.5, 1.5);
        cr.setSourceRGBA(1, 1, 1, 0.75);
        cr.stroke();
    });
    return da;
}

export default class Aero7GlassPreferences extends ExtensionPreferences {
    fillPreferencesWindow(window) {
        const settings = this.getSettings();
        let interfaceSettings = null;
        try {
            interfaceSettings = new Gio.Settings({ schema_id: 'org.gnome.desktop.interface' });
        } catch (_e) {
            interfaceSettings = null;
        }
        let syncing = false;
        window.set_default_size(700, 720);

        const page = new Adw.PreferencesPage({
            icon_name: 'preferences-desktop-appearance-symbolic',
        });
        window.add(page);

        // === 0. Language Settings (Plugin UI Language + Theme UI Language) ===
        const langGroup = new Adw.PreferencesGroup();
        page.add(langGroup);

        const pluginLangRow = new Adw.ComboRow();
        const themeLangRow = new Adw.ComboRow();
        langGroup.add(pluginLangRow);
        langGroup.add(themeLangRow);

        // === 1. Shell Glass Material ===
        const materialGroup = new Adw.PreferencesGroup();
        page.add(materialGroup);

        const presetRow = new Adw.PreferencesRow({ activatable: false });
        const presetBox = new Gtk.Box({
            orientation: Gtk.Orientation.VERTICAL,
            spacing: 8,
            margin_top: 10,
            margin_bottom: 10,
            margin_start: 12,
            margin_end: 12,
        });
        const presetTitleLabel = new Gtk.Label({
            xalign: 0,
            wrap: true,
            css_classes: ['title'],
        });
        const presetSubLabel = new Gtk.Label({
            xalign: 0,
            wrap: true,
            css_classes: ['subtitle', 'dim-label'],
        });
        const swatchFlow = new Gtk.FlowBox({
            selection_mode: Gtk.SelectionMode.NONE,
            homogeneous: true,
            min_children_per_line: 3,
            max_children_per_line: 3,
            column_spacing: 8,
            row_spacing: 8,
        });
        const presetButtons = [];
        for (const p of PRESETS) {
            const inner = new Gtk.Box({
                orientation: Gtk.Orientation.HORIZONTAL,
                spacing: 7,
                halign: Gtk.Align.CENTER,
                valign: Gtk.Align.CENTER,
            });
            inner.append(createGlassChip(p.hex));
            const lbl = new Gtk.Label({ xalign: 0 });
            inner.append(lbl);
            const btn = new Gtk.Button({ child: inner, tooltip_text: p.hex });
            btn.connect('clicked', () => settings.set_string('glass-tint-color', p.hex));
            swatchFlow.append(btn);
            presetButtons.push({ btn, lbl, key: p.key, hex: p.hex });
        }
        presetBox.append(presetTitleLabel);
        presetBox.append(presetSubLabel);
        presetBox.append(swatchFlow);
        presetRow.set_child(presetBox);
        materialGroup.add(presetRow);

        const hexRow = new Adw.EntryRow({
            text: settings.get_string('glass-tint-color'),
            show_apply_button: true,
        });
        hexRow.connect('apply', () => {
            const val = hexRow.text.trim();
            if (/^#[0-9A-Fa-f]{6}$/.test(val))
                settings.set_string('glass-tint-color', val);
        });
        materialGroup.add(hexRow);

        const blurRow = new Adw.SpinRow({
            adjustment: new Gtk.Adjustment({ lower: 0, upper: 64, step_increment: 2, value: settings.get_int('blur-radius') }),
        });
        settings.bind('blur-radius', blurRow, 'value', Gio.SettingsBindFlags.DEFAULT);
        materialGroup.add(blurRow);

        const opacityRow = new Adw.SpinRow({
            digits: 2,
            adjustment: new Gtk.Adjustment({ lower: 0.15, upper: 0.90, step_increment: 0.05, value: settings.get_double('glass-opacity') }),
        });
        settings.bind('glass-opacity', opacityRow, 'value', Gio.SettingsBindFlags.DEFAULT);
        materialGroup.add(opacityRow);

        const streakRow = new Adw.SpinRow({
            digits: 2,
            adjustment: new Gtk.Adjustment({ lower: 0.0, upper: 1.0, step_increment: 0.05, value: settings.get_double('streak-intensity') }),
        });
        settings.bind('streak-intensity', streakRow, 'value', Gio.SettingsBindFlags.DEFAULT);
        materialGroup.add(streakRow);

        const adaptiveDpiRow = new Adw.SwitchRow();
        settings.bind('adaptive-dpi-scaling', adaptiveDpiRow, 'active', Gio.SettingsBindFlags.DEFAULT);
        materialGroup.add(adaptiveDpiRow);

        const heightRow = new Adw.SpinRow({
            adjustment: new Gtk.Adjustment({ lower: 34, upper: 60, step_increment: 2, value: settings.get_int('taskbar-height') }),
            sensitive: !settings.get_boolean('adaptive-dpi-scaling'),
        });
        settings.bind('taskbar-height', heightRow, 'value', Gio.SettingsBindFlags.DEFAULT);
        materialGroup.add(heightRow);

        const multiMonRow = new Adw.ComboRow();
        materialGroup.add(multiMonRow);

        const combineModeRow = new Adw.ComboRow();
        materialGroup.add(combineModeRow);

        // === 2. Phase 2 Window-Level Real-Time Glass ===
        const winGroup = new Adw.PreferencesGroup();
        page.add(winGroup);

        const winToggle = new Adw.SwitchRow();
        settings.bind('enable-window-glass', winToggle, 'active', Gio.SettingsBindFlags.DEFAULT);
        winGroup.add(winToggle);

        const modeRow = new Adw.ComboRow();
        winGroup.add(modeRow);

        const winBlurRow = new Adw.SpinRow({
            adjustment: new Gtk.Adjustment({ lower: 0, upper: 48, step_increment: 2, value: settings.get_int('window-blur-radius') }),
        });
        settings.bind('window-blur-radius', winBlurRow, 'value', Gio.SettingsBindFlags.DEFAULT);
        winGroup.add(winBlurRow);

        const winOpRow = new Adw.SpinRow({
            digits: 2,
            adjustment: new Gtk.Adjustment({ lower: 0.15, upper: 0.80, step_increment: 0.05, value: settings.get_double('window-glass-opacity') }),
        });
        settings.bind('window-glass-opacity', winOpRow, 'value', Gio.SettingsBindFlags.DEFAULT);
        winGroup.add(winOpRow);

        const winCompatRow = new Adw.SwitchRow();
        settings.bind('window-glass-compat-non-gtk', winCompatRow, 'active', Gio.SettingsBindFlags.DEFAULT);
        winGroup.add(winCompatRow);

        const winIncludeRow = new Adw.EntryRow({
            text: settings.get_string('window-glass-include-patterns'),
            show_apply_button: true,
        });
        winIncludeRow.connect('apply', () => {
            settings.set_string('window-glass-include-patterns', winIncludeRow.text.trim());
        });
        winGroup.add(winIncludeRow);

        const winExcludeRow = new Adw.EntryRow({
            text: settings.get_string('window-glass-exclude-patterns'),
            show_apply_button: true,
        });
        winExcludeRow.connect('apply', () => {
            settings.set_string('window-glass-exclude-patterns', winExcludeRow.text.trim());
        });
        winGroup.add(winExcludeRow);

        // === 3. Draggable Windows 7 Desktop Icons ===
        const deskGroup = new Adw.PreferencesGroup();
        page.add(deskGroup);

        const deskEnableRow = new Adw.SwitchRow();
        settings.bind('enable-desktop-icons', deskEnableRow, 'active', Gio.SettingsBindFlags.DEFAULT);
        deskGroup.add(deskEnableRow);

        const deskSizeRow = new Adw.ComboRow();
        deskGroup.add(deskSizeRow);

        const deskAlignRow = new Adw.SwitchRow();
        settings.bind('desktop-align-to-grid', deskAlignRow, 'active', Gio.SettingsBindFlags.DEFAULT);
        deskGroup.add(deskAlignRow);

        const deskAutoRow = new Adw.SwitchRow();
        settings.bind('desktop-auto-arrange', deskAutoRow, 'active', Gio.SettingsBindFlags.DEFAULT);
        deskGroup.add(deskAutoRow);

        // === 3b. Mouse Pointer & Cursor Size ===
        const cursorGroup = new Adw.PreferencesGroup();
        page.add(cursorGroup);

        const cursorSizeRow = new Adw.ComboRow({
            sensitive: interfaceSettings !== null,
        });
        cursorGroup.add(cursorSizeRow);

        const cursorRestoreRow = new Adw.ActionRow({
            sensitive: interfaceSettings !== null,
        });
        const cursorRestoreBtn = new Gtk.Button({
            valign: Gtk.Align.CENTER,
            sensitive: interfaceSettings !== null,
        });
        cursorRestoreRow.add_suffix(cursorRestoreBtn);
        cursorRestoreRow.set_activatable_widget(cursorRestoreBtn);
        cursorGroup.add(cursorRestoreRow);

        // === 4. Dynamic Desktop Effects ===
        const fxGroup = new Adw.PreferencesGroup();
        page.add(fxGroup);

        const toggleSpecs = [
            ['enable-alt-tab-switcher', 'prefs.fxAltTabTitle', 'prefs.fxAltTabSub'],
            ['enable-flip3d', 'prefs.fxFlip3dTitle', 'prefs.fxFlip3dSub'],
            ['show-taskbar-flip3d-button', 'prefs.fxTaskbarFlip3dBtnTitle', 'prefs.fxTaskbarFlip3dBtnSub'],
            ['enable-hot-track-glow', 'prefs.fxHotTrackTitle', 'prefs.fxHotTrackSub'],
            ['enable-aero-peek', 'prefs.fxPeekTitle', 'prefs.fxPeekSub'],
            ['enable-aero-shake', 'prefs.fxShakeTitle', 'prefs.fxShakeSub'],
            ['enable-aero-snap-ripple', 'prefs.fxSnapTitle', 'prefs.fxSnapSub'],
            ['enable-window-animations', 'prefs.fxAnimTitle', 'prefs.fxAnimSub'],
            ['enable-lockscreen-style', 'prefs.fxLockTitle', 'prefs.fxLockSub'],
            ['skip-startup-overview', 'prefs.fxSkipOvTitle', 'prefs.fxSkipOvSub'],
            ['hide-gnome-dash', 'prefs.fxHideDashTitle', 'prefs.fxHideDashSub'],
            ['super-opens-start-menu', 'prefs.fxSuperStartTitle', 'prefs.fxSuperStartSub'],
            ['use-classic-shutdown-dialog', 'prefs.fxClassicShutdownTitle', 'prefs.fxClassicShutdownSub'],
        ];

        const fxRows = [];
        for (const [key, titleKey, subKey] of toggleSpecs) {
            const row = new Adw.SwitchRow();
            settings.bind(key, row, 'active', Gio.SettingsBindFlags.DEFAULT);
            fxGroup.add(row);
            fxRows.push({ row, titleKey, subKey });
        }

        const refreshCursorStatus = () => {
            const lang = getPluginLang(settings);
            const tr = (k, vars = null) => t(lang, k, vars);
            const curTheme = interfaceSettings ? interfaceSettings.get_string('cursor-theme') : DEFAULT_CURSOR_THEME;
            const curSize = interfaceSettings ? interfaceSettings.get_int('cursor-size') : DEFAULT_CURSOR_SIZE;

            cursorRestoreRow.set_subtitle(esc(tr('prefs.cursorRestoreSub', {
                theme: curTheme || 'default',
                size: curSize,
            })));

            const isDefault = curTheme === DEFAULT_CURSOR_THEME && curSize === DEFAULT_CURSOR_SIZE;
            if (isDefault)
                cursorRestoreBtn.remove_css_class('suggested-action');
            else
                cursorRestoreBtn.add_css_class('suggested-action');

            if (!syncing) {
                syncing = true;
                try {
                    cursorSizeRow.set_selected(nearestCursorSizeIndex(curSize));
                } finally {
                    syncing = false;
                }
            }
        };

        // === Live In-Place Plugin Localization Refresh ===
        const applyPluginLanguage = () => {
            syncing = true;
            try {
                const lang = getPluginLang(settings);
                const tr = (k, vars = null) => t(lang, k, vars);

                window.set_title(tr('prefs.windowTitle'));
                page.set_title(tr('prefs.pageTitle'));

                // Language group
                langGroup.set_title(esc(tr('prefs.langGroupTitle')));
                langGroup.set_description(esc(tr('prefs.langGroupDesc')));

                const langLabels = getLanguageLabels(lang);
                pluginLangRow.set_title(esc(tr('prefs.pluginLangTitle')));
                pluginLangRow.set_subtitle(esc(tr('prefs.pluginLangSub')));
                pluginLangRow.set_model(Gtk.StringList.new(langLabels));
                pluginLangRow.set_selected(Math.max(0, LANGUAGE_CODES.indexOf(settings.get_string('plugin-language'))));

                themeLangRow.set_title(esc(tr('prefs.themeLangTitle')));
                themeLangRow.set_subtitle(esc(tr('prefs.themeLangSub')));
                themeLangRow.set_model(Gtk.StringList.new(langLabels));
                themeLangRow.set_selected(Math.max(0, LANGUAGE_CODES.indexOf(settings.get_string('theme-language'))));

                // Material group
                materialGroup.set_title(esc(tr('prefs.materialGroupTitle')));
                materialGroup.set_description(esc(tr('prefs.materialGroupDesc')));
                presetTitleLabel.set_text(tr('prefs.presetTitle'));
                presetSubLabel.set_text(tr('prefs.presetSub'));
                for (const item of presetButtons) {
                    const label = tr(item.key);
                    item.lbl.set_text(label);
                    item.btn.set_tooltip_text(`${label} (${item.hex})`);
                }
                hexRow.set_title(esc(tr('prefs.hexTitle')));
                blurRow.set_title(esc(tr('prefs.blurTitle')));
                opacityRow.set_title(esc(tr('prefs.opacityTitle')));
                streakRow.set_title(esc(tr('prefs.streakTitle')));
                adaptiveDpiRow.set_title(esc(tr('prefs.adaptiveDpiTitle')));
                adaptiveDpiRow.set_subtitle(esc(tr('prefs.adaptiveDpiSub')));
                heightRow.set_title(esc(tr('prefs.heightTitle')));
                heightRow.set_subtitle(esc(tr('prefs.heightSub')));
                heightRow.set_sensitive(!settings.get_boolean('adaptive-dpi-scaling'));

                multiMonRow.set_title(esc(tr('prefs.multiMonModeTitle')));
                multiMonRow.set_subtitle(esc(tr('prefs.multiMonModeSub')));
                multiMonRow.set_model(Gtk.StringList.new([
                    tr('prefs.multiMonPrimaryOnly'),
                    tr('prefs.multiMonAllMirrors'),
                    tr('prefs.multiMonPerMonitor'),
                ]));
                multiMonRow.set_selected(Math.max(0, MULTI_MON_MODES.indexOf(settings.get_string('multi-monitor-taskbar-mode'))));

                combineModeRow.set_title(esc(tr('prefs.combineModeTitle')));
                combineModeRow.set_subtitle(esc(tr('prefs.combineModeSub')));
                combineModeRow.set_model(Gtk.StringList.new([
                    tr('prefs.combineAlways'),
                    tr('prefs.combineWhenFull'),
                    tr('prefs.combineNever'),
                ]));
                combineModeRow.set_selected(Math.max(0, COMBINE_MODES.indexOf(settings.get_string('taskbar-combine-mode'))));

                // Phase 2 Window glass group
                winGroup.set_title(esc(tr('prefs.winGroupTitle')));
                winGroup.set_description(esc(tr('prefs.winGroupDesc')));
                winToggle.set_title(esc(tr('prefs.winToggleTitle')));
                winToggle.set_subtitle(esc(tr('prefs.winToggleSub')));

                modeRow.set_title(esc(tr('prefs.modeTitle')));
                modeRow.set_subtitle(esc(tr('prefs.modeSub')));
                modeRow.set_model(Gtk.StringList.new([
                    tr('prefs.modeGtkAuto'),
                    tr('prefs.modeAll'),
                    tr('prefs.modeOff'),
                ]));
                modeRow.set_selected(Math.max(0, WIN_MODES.indexOf(settings.get_string('window-glass-mode'))));

                winBlurRow.set_title(esc(tr('prefs.winBlurTitle')));
                winOpRow.set_title(esc(tr('prefs.winOpTitle')));
                winCompatRow.set_title(esc(tr('prefs.winCompatNonGtkTitle')));
                winCompatRow.set_subtitle(esc(tr('prefs.winCompatNonGtkSub')));
                winIncludeRow.set_title(esc(tr('prefs.winIncludeTitle')));
                winExcludeRow.set_title(esc(tr('prefs.winExcludeTitle')));

                // Desktop Icons group
                deskGroup.set_title(esc(tr('prefs.deskGroupTitle')));
                deskGroup.set_description(esc(tr('prefs.deskGroupDesc')));
                deskEnableRow.set_title(esc(tr('prefs.deskEnableTitle')));
                deskEnableRow.set_subtitle(esc(tr('prefs.deskEnableSub')));
                deskSizeRow.set_title(esc(tr('prefs.deskSizeTitle')));
                deskSizeRow.set_subtitle(esc(tr('prefs.deskSizeSub')));
                deskSizeRow.set_model(Gtk.StringList.new([
                    tr('desktop.smallIcons'),
                    tr('desktop.mediumIcons'),
                    tr('desktop.largeIcons'),
                ]));
                deskSizeRow.set_selected(Math.max(0, ICON_SIZES.indexOf(settings.get_string('desktop-icon-size'))));
                deskAlignRow.set_title(esc(tr('prefs.deskAlignTitle')));
                deskAlignRow.set_subtitle(esc(tr('prefs.deskAlignSub')));
                deskAutoRow.set_title(esc(tr('prefs.deskAutoTitle')));
                deskAutoRow.set_subtitle(esc(tr('prefs.deskAutoSub')));

                // Mouse Pointer & Cursor Size group
                cursorGroup.set_title(esc(tr('prefs.cursorGroupTitle')));
                cursorGroup.set_description(esc(tr('prefs.cursorGroupDesc')));
                cursorSizeRow.set_title(esc(tr('prefs.cursorSizeTitle')));
                cursorSizeRow.set_subtitle(esc(tr('prefs.cursorSizeSub')));
                cursorSizeRow.set_model(Gtk.StringList.new([
                    tr('prefs.cursorSize24'),
                    tr('prefs.cursorSize32'),
                    tr('prefs.cursorSize48'),
                    tr('prefs.cursorSize64'),
                    tr('prefs.cursorSize96'),
                    tr('prefs.cursorSize128'),
                ]));
                const curSize = interfaceSettings ? interfaceSettings.get_int('cursor-size') : DEFAULT_CURSOR_SIZE;
                cursorSizeRow.set_selected(nearestCursorSizeIndex(curSize));
                cursorRestoreRow.set_title(esc(tr('prefs.cursorRestoreTitle')));
                cursorRestoreBtn.set_label(tr('prefs.cursorRestoreBtn'));
                refreshCursorStatus();

                // Effects group
                fxGroup.set_title(esc(tr('prefs.fxGroupTitle')));
                for (const item of fxRows) {
                    item.row.set_title(esc(tr(item.titleKey)));
                    item.row.set_subtitle(esc(tr(item.subKey)));
                }
            } finally {
                syncing = false;
            }
        };

        // Connect ComboRow interactions (guarded by `syncing`)
        pluginLangRow.connect('notify::selected', () => {
            if (syncing)
                return;
            const code = LANGUAGE_CODES[pluginLangRow.selected] || 'auto';
            if (settings.get_string('plugin-language') !== code)
                settings.set_string('plugin-language', code);
        });

        themeLangRow.connect('notify::selected', () => {
            if (syncing)
                return;
            const code = LANGUAGE_CODES[themeLangRow.selected] || 'auto';
            if (settings.get_string('theme-language') !== code)
                settings.set_string('theme-language', code);
        });

        modeRow.connect('notify::selected', () => {
            if (syncing)
                return;
            const val = WIN_MODES[modeRow.selected] || 'gtk-auto';
            if (settings.get_string('window-glass-mode') !== val)
                settings.set_string('window-glass-mode', val);
        });

        multiMonRow.connect('notify::selected', () => {
            if (syncing)
                return;
            const val = MULTI_MON_MODES[multiMonRow.selected] || 'primary-only';
            if (settings.get_string('multi-monitor-taskbar-mode') !== val)
                settings.set_string('multi-monitor-taskbar-mode', val);
        });

        combineModeRow.connect('notify::selected', () => {
            if (syncing)
                return;
            const val = COMBINE_MODES[combineModeRow.selected] || 'always';
            if (settings.get_string('taskbar-combine-mode') !== val)
                settings.set_string('taskbar-combine-mode', val);
        });

        deskSizeRow.connect('notify::selected', () => {
            if (syncing)
                return;
            const val = ICON_SIZES[deskSizeRow.selected] || 'medium';
            if (settings.get_string('desktop-icon-size') !== val)
                settings.set_string('desktop-icon-size', val);
        });

        cursorSizeRow.connect('notify::selected', () => {
            if (syncing || !interfaceSettings)
                return;
            const sz = CURSOR_SIZES[cursorSizeRow.selected];
            if (sz && interfaceSettings.get_int('cursor-size') !== sz)
                interfaceSettings.set_int('cursor-size', sz);
        });

        cursorRestoreBtn.connect('clicked', () => {
            if (!interfaceSettings)
                return;
            if (interfaceSettings.get_string('cursor-theme') !== DEFAULT_CURSOR_THEME)
                interfaceSettings.set_string('cursor-theme', DEFAULT_CURSOR_THEME);
            if (interfaceSettings.get_int('cursor-size') !== DEFAULT_CURSOR_SIZE)
                interfaceSettings.set_int('cursor-size', DEFAULT_CURSOR_SIZE);
            refreshCursorStatus();
            if (typeof window.add_toast === 'function') {
                const lang = getPluginLang(settings);
                window.add_toast(new Adw.Toast({
                    title: t(lang, 'prefs.cursorRestoredToast'),
                    timeout: 2,
                }));
            }
        });

        // External settings listeners + clean disconnect on window close
        const sigIds = [
            settings.connect('changed::glass-tint-color', () => {
                hexRow.text = settings.get_string('glass-tint-color');
            }),
            settings.connect('changed::adaptive-dpi-scaling', () => {
                heightRow.set_sensitive(!settings.get_boolean('adaptive-dpi-scaling'));
            }),
            settings.connect('changed::multi-monitor-taskbar-mode', () => {
                if (syncing)
                    return;
                syncing = true;
                try {
                    multiMonRow.set_selected(Math.max(0, MULTI_MON_MODES.indexOf(settings.get_string('multi-monitor-taskbar-mode'))));
                } finally {
                    syncing = false;
                }
            }),
            settings.connect('changed::taskbar-combine-mode', () => {
                if (syncing)
                    return;
                syncing = true;
                try {
                    combineModeRow.set_selected(Math.max(0, COMBINE_MODES.indexOf(settings.get_string('taskbar-combine-mode'))));
                } finally {
                    syncing = false;
                }
            }),
            settings.connect('changed::window-glass-include-patterns', () => {
                const next = settings.get_string('window-glass-include-patterns');
                if (winIncludeRow.text !== next)
                    winIncludeRow.text = next;
            }),
            settings.connect('changed::window-glass-exclude-patterns', () => {
                const next = settings.get_string('window-glass-exclude-patterns');
                if (winExcludeRow.text !== next)
                    winExcludeRow.text = next;
            }),
            settings.connect('changed::plugin-language', () => {
                applyPluginLanguage();
            }),
            settings.connect('changed::theme-language', () => {
                if (syncing)
                    return;
                syncing = true;
                try {
                    themeLangRow.set_selected(Math.max(0, LANGUAGE_CODES.indexOf(settings.get_string('theme-language'))));
                } finally {
                    syncing = false;
                }
            }),
            settings.connect('changed::window-glass-mode', () => {
                if (syncing)
                    return;
                syncing = true;
                try {
                    modeRow.set_selected(Math.max(0, WIN_MODES.indexOf(settings.get_string('window-glass-mode'))));
                } finally {
                    syncing = false;
                }
            }),
            settings.connect('changed::desktop-icon-size', () => {
                if (syncing)
                    return;
                syncing = true;
                try {
                    deskSizeRow.set_selected(Math.max(0, ICON_SIZES.indexOf(settings.get_string('desktop-icon-size'))));
                } finally {
                    syncing = false;
                }
            }),
        ];

        const interfaceSigIds = interfaceSettings ? [
            interfaceSettings.connect('changed::cursor-size', () => {
                refreshCursorStatus();
            }),
            interfaceSettings.connect('changed::cursor-theme', () => {
                refreshCursorStatus();
            }),
        ] : [];

        window.connect('close-request', () => {
            for (const id of sigIds) {
                try { settings.disconnect(id); } catch (_e) { /* ignore */ }
            }
            if (interfaceSettings) {
                for (const id of interfaceSigIds) {
                    try { interfaceSettings.disconnect(id); } catch (_e) { /* ignore */ }
                }
            }
            return false;
        });

        applyPluginLanguage();
    }
}

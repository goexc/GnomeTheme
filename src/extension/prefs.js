// Aero7 Glass - GTK4 / Libadwaita Extension Preferences
// Strictly preserves 1:1 Windows 7 Aero Glass UI & effects (all visual/blur/effect knobs removed;
// native Win7 color, desktop icon, and mouse settings live in Aero7 Control Panel & Desktop menus).
// Retains only environment & compatibility settings: Language, Multi-Monitor / Taskbar Combine,
// and Linux Third-Party Window Glass Compatibility patterns.

import Adw from 'gi://Adw';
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

const MULTI_MON_MODES = ['primary-only', 'all-mirrors', 'per-monitor'];
const COMBINE_MODES = ['always', 'when-full', 'never'];

function esc(str) {
    return GLib.markup_escape_text(String(str ?? ''), -1);
}

export default class Aero7GlassPreferences extends ExtensionPreferences {
    fillPreferencesWindow(window) {
        const settings = this.getSettings();
        let syncing = false;
        window.set_default_size(680, 760);

        const page = new Adw.PreferencesPage({
            icon_name: 'preferences-desktop-appearance-symbolic',
        });
        window.add(page);

        // === 1. Language Settings (Plugin UI Language + Theme UI Language) ===
        const langGroup = new Adw.PreferencesGroup();
        page.add(langGroup);

        const pluginLangRow = new Adw.ComboRow();
        const themeLangRow = new Adw.ComboRow();
        langGroup.add(pluginLangRow);
        langGroup.add(themeLangRow);

        // === 2. Taskbar & Multi-Monitor Adaptation ===
        const taskbarGroup = new Adw.PreferencesGroup();
        page.add(taskbarGroup);

        const multiMonRow = new Adw.ComboRow();
        const combineModeRow = new Adw.ComboRow();
        taskbarGroup.add(multiMonRow);
        taskbarGroup.add(combineModeRow);

        // === 3. Linux Third-Party Window Glass Compatibility ===
        const compatGroup = new Adw.PreferencesGroup();
        page.add(compatGroup);

        const winCompatRow = new Adw.SwitchRow();
        settings.bind('window-glass-compat-non-gtk', winCompatRow, 'active', Gio.SettingsBindFlags.DEFAULT);
        compatGroup.add(winCompatRow);

        const winIncludeRow = new Adw.EntryRow({
            text: settings.get_string('window-glass-include-patterns'),
            show_apply_button: true,
        });
        winIncludeRow.connect('apply', () => {
            settings.set_string('window-glass-include-patterns', winIncludeRow.text.trim());
        });
        compatGroup.add(winIncludeRow);

        const winExcludeRow = new Adw.EntryRow({
            text: settings.get_string('window-glass-exclude-patterns'),
            show_apply_button: true,
        });
        winExcludeRow.connect('apply', () => {
            settings.set_string('window-glass-exclude-patterns', winExcludeRow.text.trim());
        });
        compatGroup.add(winExcludeRow);

        // === Live In-Place Plugin Localization Refresh ===
        const applyPluginLanguage = () => {
            syncing = true;
            try {
                const lang = getPluginLang(settings);
                const tr = (k, vars = null) => t(lang, k, vars);

                window.set_title(tr('prefs.windowTitle'));
                page.set_title(tr('prefs.pageTitle'));

                // 1. Language group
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

                // 2. Taskbar & Multi-Monitor group
                taskbarGroup.set_title(esc(tr('prefs.taskbarGroupTitle')));
                taskbarGroup.set_description(esc(tr('prefs.taskbarGroupDesc')));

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

                // 3. Linux Third-Party App Compatibility group
                compatGroup.set_title(esc(tr('prefs.compatGroupTitle')));
                compatGroup.set_description(esc(tr('prefs.compatGroupDesc')));
                winCompatRow.set_title(esc(tr('prefs.winCompatNonGtkTitle')));
                winCompatRow.set_subtitle(esc(tr('prefs.winCompatNonGtkSub')));
                winIncludeRow.set_title(esc(tr('prefs.winIncludeTitle')));
                winExcludeRow.set_title(esc(tr('prefs.winExcludeTitle')));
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

        // External settings listeners + clean disconnect on window close
        const sigIds = [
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
        ];

        window.connect('close-request', () => {
            for (const id of sigIds) {
                try { settings.disconnect(id); } catch (_e) { /* ignore */ }
            }
            return false;
        });

        applyPluginLanguage();
    }
}

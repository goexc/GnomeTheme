// Aero7 Glass - Authentic Windows 7 Aero Glass Extension Preferences Dialog
// Strictly preserves 1:1 Windows 7 Aero Glass UI & effects (all visual/blur/effect knobs removed;
// native Win7 color, desktop icon, and mouse settings live in Aero7 Control Panel & Desktop menus).
// Retains only environment & compatibility settings (3 groups, 7 keys):
//   1. Language: plugin-language, theme-language
//   2. Taskbar & Multi-Monitor: multi-monitor-taskbar-mode, taskbar-combine-mode
//   3. Linux Third-Party Compatibility: window-glass-compat-non-gtk,
//      window-glass-include-patterns, window-glass-exclude-patterns

import Adw from 'gi://Adw';
import Gdk from 'gi://Gdk';
import Gio from 'gi://Gio';
import Gtk from 'gi://Gtk';
import Pango from 'gi://Pango';

import { ExtensionPreferences } from 'resource:///org/gnome/Shell/Extensions/js/extensions/prefs.js';
import {
    LANGUAGE_CODES,
    getLanguageLabels,
    getPluginLang,
    t,
} from './modules/i18n.js';

const MULTI_MON_MODES = ['primary-only', 'all-mirrors', 'per-monitor'];
const COMBINE_MODES = ['always', 'when-full', 'never'];
const PREFS_CSS_PRIORITY = Gtk.STYLE_PROVIDER_PRIORITY_USER + 10;

// Window-scoped 1:1 Windows 7 Aero Glass dialog styling (harmonized with aero7_chrome.css
// and Mutter Phase 2 windowGlass.js real-time frosted blur + diagonal Aero streaks)
const PREFS_WIN7_CSS = `
/* 1. Outer 4-Sided Translucent Crystal Glass Frame (7px glass + 1px outer + 1px client = 9px Win7 125% bezel) */
window.csd.aero7-prefs-window,
window.background.csd.aero7-prefs-window {
  border-radius: 7px 7px 6px 6px;
  border: 1px solid rgba(18, 51, 85, 0.857);
  padding: 0 7px 7px 7px;
  background-color: transparent;
  background-image: linear-gradient(
    to bottom,
    rgba(237, 243, 249, 0.220) 0px,
    rgba(165, 196, 226, 0.130) 28px,
    rgba(87, 143, 199, 0.187) 30px,
    rgba(110, 158, 207, 0.221) 100%
  );
  box-shadow:
    inset 0 0 0 1px rgba(255, 255, 255, 0.860),
    0 18px 46px rgba(7, 19, 34, 0.560),
    0 6px 16px rgba(0, 0, 0, 0.34),
    0 1px 3px rgba(0, 0, 0, 0.24);
  color: #141b24;
  transition: border-color 120ms ease-out;
}

window.csd.aero7-prefs-window:backdrop,
window.background.csd.aero7-prefs-window:backdrop {
  border-color: rgba(113, 133, 155, 0.560);
  background-image: linear-gradient(
    to bottom,
    rgba(236, 242, 249, 0.195) 0px,
    rgba(212, 224, 237, 0.154) 100%
  );
  box-shadow:
    inset 0 0 0 1px rgba(255, 255, 255, 0.580),
    0 4px 12px rgba(0, 0, 0, 0.14),
    0 1px 3px rgba(0, 0, 0, 0.08);
}

window.csd.aero7-prefs-window.maximized,
window.csd.aero7-prefs-window.tiled,
window.csd.aero7-prefs-window.fullscreen,
window.csd.aero7-prefs-window.maximized:backdrop,
window.csd.aero7-prefs-window.tiled:backdrop,
window.csd.aero7-prefs-window.fullscreen:backdrop {
  border-radius: 0;
  padding: 0;
  border: none;
  box-shadow: none;
}

/* 2. Crystal-clear transparent Libadwaita container chain (never occlude Mutter BlurEffect) */
window.csd.aero7-prefs-window > dialog-host,
window.csd.aero7-prefs-window > widget,
window.csd.aero7-prefs-window toastoverlay,
window.csd.aero7-prefs-window leaflet,
window.csd.aero7-prefs-window navigation-view,
window.csd.aero7-prefs-window navigation-view-page,
window.csd.aero7-prefs-window toolbarview,
window.csd.aero7-prefs-window toolbarview > stack,
window.csd.aero7-prefs-window toolbarview > .top-bar,
window.csd.aero7-prefs-window toolbarview > .top-bar > windowhandle,
window.csd.aero7-prefs-window toolbarview > .top-bar > windowhandle > box,
window.csd.aero7-prefs-window toolbarview > .bottom-bar {
  background-color: transparent;
  background-image: none;
  border: none;
  border-radius: 0;
  box-shadow: none;
}

/* 3. Compact 36px Win7 Aero Dialog Titlebar (left icon + white-halo title + flush ruby close) */
window.csd.aero7-prefs-window headerbar,
window.csd.aero7-prefs-window headerbar:backdrop {
  min-height: 36px;
  margin: 0;
  padding: 0;
  border: none;
  border-radius: 0;
  background-color: transparent;
  background-image: none;
  box-shadow: none;
}

window.csd.aero7-prefs-window headerbar > windowhandle,
window.csd.aero7-prefs-window headerbar > windowhandle > box {
  min-height: 36px;
  margin: 0;
  padding: 0;
  background-color: transparent;
  background-image: none;
}

window.csd.aero7-prefs-window headerbar > windowhandle > box > widget > box.start,
window.csd.aero7-prefs-window headerbar > windowhandle > box > widget > box.end,
window.csd.aero7-prefs-window headerbar > windowhandle > box > box.start,
window.csd.aero7-prefs-window headerbar > windowhandle > box > box.end {
  margin: 0;
  padding: 0;
}

window.csd.aero7-prefs-window .aero7-prefs-title-left {
  padding: 4px 6px 5px 1px;
}

window.csd.aero7-prefs-window .aero7-prefs-icon {
  -gtk-icon-style: regular;
}

window.csd.aero7-prefs-window label.aero7-prefs-title {
  color: #071320;
  font-size: 10.8pt;
  font-weight: 500;
  padding: 0;
  text-shadow:
    0 0 12px rgba(224, 234, 244, 0.960),
    0 0 6px rgba(255, 255, 255, 0.980),
    0 0 2px rgba(255, 255, 255, 0.960);
}

window.csd.aero7-prefs-window:backdrop label.aero7-prefs-title {
  color: #4a5a6c;
  text-shadow: 0 0 6px rgba(242, 246, 251, 0.800);
}

/* Flush-top Ruby-Red Win7 Close Capsule (56x25px + 1px border + 10px bottom = exact 36px) */
window.csd.aero7-prefs-window headerbar windowcontrols {
  margin: 0 1px 10px 6px;
  padding: 0;
  border-spacing: 0;
}

window.csd.aero7-prefs-window headerbar windowcontrols > button.close {
  min-width: 56px;
  min-height: 25px;
  padding: 0;
  margin: 0;
  border-radius: 0 0 4px 4px;
  border: 1px solid rgba(108, 26, 20, 0.78);
  border-top: none;
  color: #ffffff;
  background-color: transparent;
  background-image: linear-gradient(
    to bottom,
    rgba(233, 169, 156, 0.90) 0%,
    rgba(223, 149, 135, 0.86) 47%,
    rgba(186, 73, 51, 0.92) 50%,
    rgba(210, 127, 110, 0.90) 100%
  );
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.78),
    inset 0 -1px 0 rgba(255, 198, 190, 0.44);
  transition: all 130ms ease-out;
}

window.csd.aero7-prefs-window headerbar windowcontrols > button.close > image {
  min-width: 14px;
  min-height: 14px;
  padding: 0;
  margin: 0;
  background: none;
  background-color: transparent;
  box-shadow: none;
  color: #ffffff;
  -gtk-icon-shadow: 0 0 2px rgba(0, 14, 34, 0.96), 0 1px 2px rgba(0, 0, 0, 0.90);
}

window.csd.aero7-prefs-window headerbar windowcontrols > button.close:hover,
window.csd.aero7-prefs-window headerbar windowcontrols > button.close:backdrop:hover,
window.csd.aero7-prefs-window:backdrop headerbar windowcontrols > button.close:hover {
  opacity: 1;
  border-color: #781209;
  background-color: transparent;
  background-image: linear-gradient(
    to bottom,
    #fcc8bf 0%,
    #faa99a 47%,
    #d4300a 50%,
    #e5934d 100%
  );
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.94),
    inset 0 -1px 0 rgba(250, 238, 107, 0.72),
    0 0 12px rgba(255, 76, 52, 0.92);
}

window.csd.aero7-prefs-window headerbar windowcontrols > button.close:active,
window.csd.aero7-prefs-window headerbar windowcontrols > button.close:backdrop:active,
window.csd.aero7-prefs-window:backdrop headerbar windowcontrols > button.close:active {
  opacity: 1;
  border-color: #781209;
  background-color: transparent;
  background-image: linear-gradient(
    to bottom,
    #cfa38b 0%,
    #c1856c 47%,
    #891900 50%,
    #c4954c 100%
  );
  box-shadow:
    inset 0 1px 2px rgba(48, 8, 4, 0.45),
    inset 0 -1px 0 rgba(245, 236, 106, 0.60);
}

/* Authentic Win7 unfocused caption capsule: completely sheds ruby fill & border */
window.csd.aero7-prefs-window headerbar windowcontrols > button.close:backdrop,
window.csd.aero7-prefs-window:backdrop headerbar windowcontrols > button.close {
  opacity: 0.86;
  border-color: rgba(126, 138, 152, 0.52);
  background-color: transparent;
  background-image: linear-gradient(
    to bottom,
    rgba(255, 255, 255, 0.38) 0%,
    rgba(238, 242, 247, 0.28) 47%,
    rgba(216, 223, 231, 0.22) 50%,
    rgba(226, 232, 238, 0.26) 100%
  );
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.62),
    inset 0 -1px 0 rgba(255, 255, 255, 0.24);
}

window.csd.aero7-prefs-window headerbar windowcontrols > button.close:backdrop > image,
window.csd.aero7-prefs-window:backdrop headerbar windowcontrols > button.close > image {
  color: rgba(250, 252, 255, 0.92);
  -gtk-icon-shadow: 0 0 2px rgba(20, 34, 48, 0.68), 0 1px 1px rgba(0, 0, 0, 0.56);
}

/* 4. Etched Double-Bevel Solid Opaque #F0F0F0 Win7 Dialog Client Body */
window.csd.aero7-prefs-window preferencespage.aero7-prefs-client {
  margin: 1px;
  border-radius: 2px;
  border: 1px solid rgba(34, 70, 108, 0.80);
  box-shadow: 0 0 0 1px rgba(255, 255, 255, 0.56);
  background-color: #f0f0f0;
  background-image: none;
  color: #101820;
}

window.csd.aero7-prefs-window:backdrop preferencespage.aero7-prefs-client {
  border-color: rgba(112, 128, 146, 0.62);
  box-shadow: 0 0 0 1px rgba(255, 255, 255, 0.44);
}

window.csd.aero7-prefs-window preferencespage.aero7-prefs-client > scrolledwindow,
window.csd.aero7-prefs-window preferencespage.aero7-prefs-client > scrolledwindow > viewport,
window.csd.aero7-prefs-window preferencespage.aero7-prefs-client clamp,
window.csd.aero7-prefs-window preferencespage.aero7-prefs-client clamp > box,
window.csd.aero7-prefs-window preferencespage.aero7-prefs-client preferencesgroup,
window.csd.aero7-prefs-window preferencespage.aero7-prefs-client preferencesgroup > box {
  background-color: transparent;
  background-image: none;
  border: none;
  box-shadow: none;
  margin: 0;
  padding: 0;
}

window.csd.aero7-prefs-window .aero7-prefs-dialog-root {
  padding: 10px 13px 10px 13px;
  background-color: #f0f0f0;
  color: #101820;
}

/* 5. Classic Windows 7 Win32 GroupBox (GTK4 frame border + #0046D5 legend) */
window.csd.aero7-prefs-window frame.aero7-prefs-groupbox {
  padding: 0;
  margin: 0;
  border-radius: 3px;
  border: 1px solid #cbd5df;
  background-color: transparent;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.60);
}

window.csd.aero7-prefs-window frame.aero7-prefs-groupbox > label,
window.csd.aero7-prefs-window label.aero7-prefs-group-title {
  color: #0046d5;
  font-size: 9.5pt;
  font-weight: 400;
  padding: 0 5px;
  margin-left: 8px;
}

window.csd.aero7-prefs-window .aero7-prefs-group-inner {
  padding: 6px 11px 9px 11px;
}

window.csd.aero7-prefs-window label.aero7-prefs-group-desc {
  color: #465768;
  font-size: 9pt;
  font-weight: 400;
}

window.csd.aero7-prefs-window label.aero7-prefs-field-title {
  color: #101820;
  font-size: 9.8pt;
  font-weight: 400;
}

window.csd.aero7-prefs-window label.aero7-prefs-field-sub {
  color: #5a6573;
  font-size: 8.6pt;
  font-weight: 400;
}

/* 6. Authentic Metallic 3D Win32 DropDown (CBS_DROPDOWNLIST, zero truncation, crisp arrow) */
window.csd.aero7-prefs-window dropdown.aero7-win7-dropdown > button {
  min-height: 24px;
  min-width: 184px;
  padding: 1px 8px;
  border-radius: 2px;
  border: 1px solid #707070;
  background-color: #ececec;
  background-image: linear-gradient(
    to bottom,
    #f2f2f2 0%,
    #ebebeb 47%,
    #dddddd 50%,
    #cfcfcf 100%
  );
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.92);
  color: #101820;
  font-size: 9.5pt;
  font-weight: 400;
}

window.csd.aero7-prefs-window dropdown.aero7-win7-dropdown > button:hover {
  border-color: #3c7fb1;
  background-image: linear-gradient(
    to bottom,
    #eaf6fd 0%,
    #d9f0fc 47%,
    #bee6fd 50%,
    #a7d9f5 100%
  );
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.96),
    0 0 3px rgba(84, 184, 255, 0.42);
}

window.csd.aero7-prefs-window dropdown.aero7-win7-dropdown > button:active,
window.csd.aero7-prefs-window dropdown.aero7-win7-dropdown > button:checked {
  border-color: #2c628b;
  background-image: linear-gradient(
    to bottom,
    #e5f4fc 0%,
    #c4e5f6 47%,
    #98d1ef 50%,
    #68b3db 100%
  );
  box-shadow: inset 0 1px 2px rgba(12, 52, 88, 0.24);
}

window.csd.aero7-prefs-window dropdown.aero7-win7-dropdown > button arrow {
  -gtk-icon-source: -gtk-icontheme("pan-down-symbolic");
  min-width: 14px;
  min-height: 14px;
  margin-left: 8px;
  color: #101820;
}

window.csd.aero7-prefs-window dropdown.aero7-win7-dropdown > popover > contents,
popover.aero7-win7-combo-popover > contents {
  padding: 1px;
  border-radius: 0;
  border: 1px solid #646464;
  background-color: #ffffff;
  background-image: none;
  color: #101820;
  box-shadow: 2px 3px 8px rgba(0, 0, 0, 0.22);
}

window.csd.aero7-prefs-window dropdown.aero7-win7-dropdown > popover listview,
popover.aero7-win7-combo-popover listview {
  background-color: #ffffff;
  background-image: none;
  color: #101820;
  padding: 0;
}

window.csd.aero7-prefs-window dropdown.aero7-win7-dropdown > popover listview > row,
popover.aero7-win7-combo-popover listview > row {
  min-height: 22px;
  padding: 2px 8px;
  margin: 0;
  border: none;
  border-radius: 0;
  background-color: transparent;
  color: #101820;
  font-size: 9.6pt;
  transition: none;
}

window.csd.aero7-prefs-window dropdown.aero7-win7-dropdown > popover listview > row:hover,
window.csd.aero7-prefs-window dropdown.aero7-win7-dropdown > popover listview > row:selected,
window.csd.aero7-prefs-window dropdown.aero7-win7-dropdown > popover listview > row:selected:hover,
popover.aero7-win7-combo-popover listview > row:hover,
popover.aero7-win7-combo-popover listview > row:selected,
popover.aero7-win7-combo-popover listview > row:selected:hover {
  background-color: #3399ff;
  background-image: none;
  color: #ffffff;
}

window.csd.aero7-prefs-window dropdown.aero7-win7-dropdown > popover listview > row:hover label,
window.csd.aero7-prefs-window dropdown.aero7-win7-dropdown > popover listview > row:selected label,
popover.aero7-win7-combo-popover listview > row:hover label,
popover.aero7-win7-combo-popover listview > row:selected label {
  color: #ffffff;
}

/* 7. Classic Win32 Checkbox (replaces modern Libadwaita toggle switch) */
window.csd.aero7-prefs-window checkbutton.aero7-win7-check {
  min-height: 20px;
  padding: 0;
  color: #101820;
  font-size: 9.6pt;
  font-weight: 400;
}

window.csd.aero7-prefs-window checkbutton.aero7-win7-check > check {
  min-width: 15px;
  min-height: 15px;
  padding: 0;
  margin: 0 7px 0 0;
  border-radius: 1px;
  border: 1px solid #8e8f8f;
  background-color: #ffffff;
  background-image: linear-gradient(to bottom, #e6e9ed 0%, #f4f6f9 25%, #ffffff 100%);
  box-shadow: inset 0 1px 1px rgba(0, 0, 0, 0.08);
  color: transparent;
  -gtk-icon-source: none;
}

window.csd.aero7-prefs-window checkbutton.aero7-win7-check:hover > check {
  border-color: #3c7fb1;
  background-image: linear-gradient(to bottom, #def1fd 0%, #f2faff 50%, #ffffff 100%);
  box-shadow: inset 0 0 0 1px rgba(154, 214, 252, 0.72);
}

window.csd.aero7-prefs-window checkbutton.aero7-win7-check > check:checked {
  border-color: #3c7fb1;
  background-image: linear-gradient(to bottom, #e8f4fe 0%, #ffffff 100%);
  color: #163878;
  -gtk-icon-source: -gtk-icontheme("object-select-symbolic");
  -gtk-icon-size: 13px;
}

/* 8. Sunken Win32 Text Entry (replaces Libadwaita EntryRow + pencil icon) */
window.csd.aero7-prefs-window entry.aero7-win7-entry {
  min-height: 24px;
  padding: 1px 7px;
  border-radius: 2px;
  border: 1px solid #abadb3;
  border-top-color: #7f9db9;
  background-color: #ffffff;
  background-image: none;
  color: #101820;
  font-size: 9.4pt;
  box-shadow: inset 0 1px 1px rgba(0, 0, 0, 0.06);
}

window.csd.aero7-prefs-window entry.aero7-win7-entry:hover {
  border-color: #7eb4ea;
}

window.csd.aero7-prefs-window entry.aero7-win7-entry:focus-within {
  border-color: #3c7fb1;
  box-shadow:
    inset 0 1px 1px rgba(0, 0, 0, 0.04),
    0 0 4px rgba(84, 184, 255, 0.48);
}

/* 9. Classic Windows 7 Metallic Pushbuttons (OK / Apply footer strip) */
window.csd.aero7-prefs-window .aero7-prefs-footer {
  padding-top: 4px;
}

window.csd.aero7-prefs-window button.aero7-win7-btn {
  min-height: 25px;
  min-width: 82px;
  padding: 2px 12px;
  border-radius: 2px;
  border: 1px solid #707070;
  color: #101820;
  font-size: 9.6pt;
  font-weight: 400;
  background-color: #ececec;
  background-image: linear-gradient(
    to bottom,
    #f2f2f2 0%,
    #ebebeb 47%,
    #dddddd 50%,
    #cfcfcf 100%
  );
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.92);
  transition: all 100ms ease;
}

window.csd.aero7-prefs-window button.aero7-win7-btn:hover {
  border-color: #3c7fb1;
  background-image: linear-gradient(
    to bottom,
    #eaf6fd 0%,
    #d9f0fc 47%,
    #bee6fd 50%,
    #a7d9f5 100%
  );
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.96),
    0 0 3px rgba(84, 184, 255, 0.42);
}

window.csd.aero7-prefs-window button.aero7-win7-btn:active {
  border-color: #2c628b;
  background-image: linear-gradient(
    to bottom,
    #e5f4fc 0%,
    #c4e5f6 47%,
    #98d1ef 50%,
    #68b3db 100%
  );
  box-shadow: inset 0 1px 2px rgba(12, 52, 88, 0.26);
}

window.csd.aero7-prefs-window button.aero7-win7-btn.default {
  border-color: #3c7fb1;
  box-shadow:
    inset 0 0 0 1px #bee6fd,
    inset 0 1px 0 rgba(255, 255, 255, 0.94);
}

window.csd.aero7-prefs-window button.aero7-win7-btn:disabled {
  opacity: 1;
  color: #838a92;
  border-color: #adb2b5;
  background-color: #f4f4f4;
  background-image: none;
  box-shadow: none;
}
`;

function findFirstDescendant(root, predicate) {
    if (!root)
        return null;
    let child = root.get_first_child?.() ?? null;
    while (child) {
        if (predicate(child))
            return child;
        const nested = findFirstDescendant(child, predicate);
        if (nested)
            return nested;
        child = child.get_next_sibling?.() ?? null;
    }
    return null;
}

function createComboItemFactory(cssClass) {
    const factory = new Gtk.SignalListItemFactory();
    factory.connect('setup', (_f, listItem) => {
        const label = new Gtk.Label({
            xalign: 0,
            hexpand: true,
            single_line_mode: true,
            ellipsize: Pango.EllipsizeMode.NONE,
            css_classes: [cssClass],
        });
        listItem.set_child(label);
    });
    factory.connect('bind', (_f, listItem) => {
        const label = listItem.get_child();
        const item = listItem.get_item();
        if (label && item)
            label.set_label(item.get_string());
    });
    return factory;
}

function createWin7DropDown(sizeGroup) {
    const dropdown = new Gtk.DropDown({
        valign: Gtk.Align.CENTER,
        css_classes: ['aero7-win7-dropdown'],
    });
    dropdown.set_factory(createComboItemFactory('aero7-win7-combo-label'));
    dropdown.set_list_factory(createComboItemFactory('aero7-win7-combo-item'));
    if (sizeGroup)
        sizeGroup.add_widget(dropdown);

    const popover = findFirstDescendant(dropdown, w => w instanceof Gtk.Popover);
    if (popover) {
        popover.set_has_arrow(false);
        popover.set_position(Gtk.PositionType.BOTTOM);
        popover.add_css_class('aero7-win7-combo-popover');
        popover.connect('show', () => {
            const bw = dropdown.get_width();
            if (bw > 0)
                popover.set_size_request(bw, -1);
        });
    }
    return dropdown;
}

function createWin7GroupBox() {
    const titleLabel = new Gtk.Label({
        label: '',
        xalign: 0,
        css_classes: ['aero7-prefs-group-title'],
    });
    const frame = new Gtk.Frame({
        label_widget: titleLabel,
        hexpand: true,
        css_classes: ['aero7-prefs-groupbox'],
    });
    const inner = new Gtk.Box({
        orientation: Gtk.Orientation.VERTICAL,
        spacing: 7,
        css_classes: ['aero7-prefs-group-inner'],
    });
    const descLabel = new Gtk.Label({
        label: '',
        xalign: 0,
        wrap: true,
        css_classes: ['aero7-prefs-group-desc'],
    });
    inner.append(descLabel);
    frame.set_child(inner);
    return { frame, titleLabel, descLabel, inner };
}

function createWin7ComboRow(dropdownSizeGroup) {
    const row = new Gtk.Box({
        orientation: Gtk.Orientation.HORIZONTAL,
        spacing: 14,
        hexpand: true,
    });
    const textBox = new Gtk.Box({
        orientation: Gtk.Orientation.VERTICAL,
        spacing: 2,
        hexpand: true,
        valign: Gtk.Align.CENTER,
    });
    const titleLabel = new Gtk.Label({
        label: '',
        xalign: 0,
        wrap: true,
        css_classes: ['aero7-prefs-field-title'],
    });
    const subLabel = new Gtk.Label({
        label: '',
        xalign: 0,
        wrap: true,
        css_classes: ['aero7-prefs-field-sub'],
    });
    textBox.append(titleLabel);
    textBox.append(subLabel);

    const dropdown = createWin7DropDown(dropdownSizeGroup);
    row.append(textBox);
    row.append(dropdown);
    return { row, titleLabel, subLabel, dropdown };
}

function createWin7EntryField() {
    const box = new Gtk.Box({
        orientation: Gtk.Orientation.VERTICAL,
        spacing: 4,
        hexpand: true,
    });
    const titleLabel = new Gtk.Label({
        label: '',
        xalign: 0,
        wrap: true,
        css_classes: ['aero7-prefs-field-title'],
    });
    const entry = new Gtk.Entry({
        hexpand: true,
        css_classes: ['aero7-win7-entry'],
    });
    box.append(titleLabel);
    box.append(entry);
    return { box, titleLabel, entry };
}

export default class Aero7GlassPreferences extends ExtensionPreferences {
    fillPreferencesWindow(window) {
        const settings = this.getSettings();
        let syncing = false;

        window.set_default_size(716, 700);
        window.add_css_class('aero7-prefs-window');

        // Load window-scoped Win7 Aero Glass CSS at priority USER + 10 (cleaned up on close)
        const display = window.get_display?.() || Gdk.Display.get_default();
        const cssProvider = new Gtk.CssProvider();
        if (typeof cssProvider.load_from_string === 'function')
            cssProvider.load_from_string(PREFS_WIN7_CSS);
        else
            cssProvider.load_from_data(PREFS_WIN7_CSS, -1);
        if (display) {
            Gtk.StyleContext.add_provider_for_display(
                display,
                cssProvider,
                PREFS_CSS_PRIORITY
            );
        }

        // Customize Adw.HeaderBar into authentic 36px Win7 Aero dialog titlebar
        // (left color icon + left-aligned white-halo title + flush-top ruby close capsule)
        let titleLabel = null;
        const headerBar = findFirstDescendant(window, w => w instanceof Adw.HeaderBar);
        if (headerBar) {
            if (typeof headerBar.set_show_title === 'function')
                headerBar.set_show_title(false);
            const oldTitle = findFirstDescendant(headerBar, w => w instanceof Adw.WindowTitle);
            if (oldTitle)
                oldTitle.set_visible(false);

            const titleLeft = new Gtk.Box({
                orientation: Gtk.Orientation.HORIZONTAL,
                spacing: 6,
                valign: Gtk.Align.CENTER,
                css_classes: ['aero7-prefs-title-left'],
            });
            const titleIcon = new Gtk.Image({
                icon_name: 'preferences-desktop-wallpaper',
                pixel_size: 18,
                valign: Gtk.Align.CENTER,
                css_classes: ['aero7-prefs-icon'],
            });
            titleLabel = new Gtk.Label({
                label: '',
                xalign: 0,
                valign: Gtk.Align.CENTER,
                single_line_mode: true,
                css_classes: ['aero7-prefs-title'],
            });
            titleLeft.append(titleIcon);
            titleLeft.append(titleLabel);
            headerBar.pack_start(titleLeft);

            const winControls = findFirstDescendant(headerBar, w => w instanceof Gtk.WindowControls);
            if (winControls)
                winControls.set_valign(Gtk.Align.START);
        }

        // Single PreferencesPage satisfies ExtensionPrefsDialog.visible_page contract while
        // hosting our etched #F0F0F0 Win32 dialog client frame edge-to-edge
        const page = new Adw.PreferencesPage({
            icon_name: 'preferences-desktop-appearance-symbolic',
            css_classes: ['aero7-prefs-client'],
        });
        window.add(page);

        const pageClamp = findFirstDescendant(page, w => w instanceof Adw.Clamp);
        if (pageClamp) {
            pageClamp.set_maximum_size(1400);
            pageClamp.set_tightening_threshold(1400);
        }
        const pageScroll = findFirstDescendant(page, w => w instanceof Gtk.ScrolledWindow);
        if (pageScroll)
            pageScroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC);

        const hostGroup = new Adw.PreferencesGroup();
        page.add(hostGroup);

        const dialogRoot = new Gtk.Box({
            orientation: Gtk.Orientation.VERTICAL,
            spacing: 9,
            hexpand: true,
            vexpand: true,
            css_classes: ['aero7-prefs-dialog-root'],
        });
        hostGroup.add(dialogRoot);

        // Align all 4 Win32 dropdowns to identical generous width (zero label truncation in all 5 locales)
        const dropdownSizeGroup = new Gtk.SizeGroup({ mode: Gtk.SizeGroupMode.HORIZONTAL });

        // === 1. Language Settings (Plugin UI Language + Theme UI Language) ===
        const langBox = createWin7GroupBox();
        const pluginLangRow = createWin7ComboRow(dropdownSizeGroup);
        const themeLangRow = createWin7ComboRow(dropdownSizeGroup);
        langBox.inner.append(pluginLangRow.row);
        langBox.inner.append(themeLangRow.row);
        dialogRoot.append(langBox.frame);

        // === 2. Taskbar & Multi-Monitor Adaptation ===
        const taskbarBox = createWin7GroupBox();
        const multiMonRow = createWin7ComboRow(dropdownSizeGroup);
        const combineModeRow = createWin7ComboRow(dropdownSizeGroup);
        taskbarBox.inner.append(multiMonRow.row);
        taskbarBox.inner.append(combineModeRow.row);
        dialogRoot.append(taskbarBox.frame);

        // === 3. Linux Third-Party Window Glass Compatibility ===
        const compatBox = createWin7GroupBox();

        const winCompatCheck = new Gtk.CheckButton({
            label: '',
            halign: Gtk.Align.START,
            css_classes: ['aero7-win7-check'],
        });
        settings.bind(
            'window-glass-compat-non-gtk',
            winCompatCheck,
            'active',
            Gio.SettingsBindFlags.DEFAULT
        );

        const winCompatSubLabel = new Gtk.Label({
            label: '',
            xalign: 0,
            wrap: true,
            margin_start: 22,
            css_classes: ['aero7-prefs-field-sub'],
        });
        const winCompatWrap = new Gtk.Box({
            orientation: Gtk.Orientation.VERTICAL,
            spacing: 2,
            hexpand: true,
        });
        winCompatWrap.append(winCompatCheck);
        winCompatWrap.append(winCompatSubLabel);
        compatBox.inner.append(winCompatWrap);

        const winIncludeField = createWin7EntryField();
        winIncludeField.entry.set_text(settings.get_string('window-glass-include-patterns'));
        compatBox.inner.append(winIncludeField.box);

        const winExcludeField = createWin7EntryField();
        winExcludeField.entry.set_text(settings.get_string('window-glass-exclude-patterns'));
        compatBox.inner.append(winExcludeField.box);

        dialogRoot.append(compatBox.frame);

        // === Classic Win7 Bottom Dialog Action Strip (OK / Apply) ===
        const footer = new Gtk.Box({
            orientation: Gtk.Orientation.HORIZONTAL,
            spacing: 8,
            halign: Gtk.Align.END,
            valign: Gtk.Align.END,
            vexpand: true,
            css_classes: ['aero7-prefs-footer'],
        });
        const okBtn = new Gtk.Button({
            label: '',
            css_classes: ['aero7-win7-btn', 'default'],
        });
        const applyBtn = new Gtk.Button({
            label: '',
            sensitive: false,
            css_classes: ['aero7-win7-btn'],
        });
        footer.append(okBtn);
        footer.append(applyBtn);
        dialogRoot.append(footer);

        const updateApplySensitivity = () => {
            const incDirty = winIncludeField.entry.get_text().trim() !==
                settings.get_string('window-glass-include-patterns').trim();
            const excDirty = winExcludeField.entry.get_text().trim() !==
                settings.get_string('window-glass-exclude-patterns').trim();
            applyBtn.set_sensitive(incDirty || excDirty);
        };

        const commitPatterns = () => {
            const inc = winIncludeField.entry.get_text().trim();
            const exc = winExcludeField.entry.get_text().trim();
            if (settings.get_string('window-glass-include-patterns') !== inc)
                settings.set_string('window-glass-include-patterns', inc);
            if (settings.get_string('window-glass-exclude-patterns') !== exc)
                settings.set_string('window-glass-exclude-patterns', exc);
            updateApplySensitivity();
        };

        for (const entry of [winIncludeField.entry, winExcludeField.entry]) {
            entry.connect('changed', updateApplySensitivity);
            entry.connect('activate', commitPatterns);
            const focusCtrl = new Gtk.EventControllerFocus();
            focusCtrl.connect('leave', commitPatterns);
            entry.add_controller(focusCtrl);
        }

        applyBtn.connect('clicked', commitPatterns);
        okBtn.connect('clicked', () => {
            commitPatterns();
            window.close();
        });

        // === Live In-Place Plugin Localization Refresh ===
        const applyPluginLanguage = () => {
            syncing = true;
            try {
                const lang = getPluginLang(settings);
                const tr = (k, vars = null) => t(lang, k, vars);

                const winTitle = tr('prefs.windowTitle');
                window.set_title(winTitle);
                if (titleLabel)
                    titleLabel.set_label(winTitle);
                page.set_title(tr('prefs.pageTitle'));

                // 1. Language GroupBox
                langBox.titleLabel.set_label(tr('prefs.langGroupTitle'));
                langBox.descLabel.set_label(tr('prefs.langGroupDesc'));

                const langLabels = getLanguageLabels(lang);
                pluginLangRow.titleLabel.set_label(tr('prefs.pluginLangTitle'));
                pluginLangRow.subLabel.set_label(tr('prefs.pluginLangSub'));
                pluginLangRow.dropdown.set_model(Gtk.StringList.new(langLabels));
                pluginLangRow.dropdown.set_selected(
                    Math.max(0, LANGUAGE_CODES.indexOf(settings.get_string('plugin-language')))
                );

                themeLangRow.titleLabel.set_label(tr('prefs.themeLangTitle'));
                themeLangRow.subLabel.set_label(tr('prefs.themeLangSub'));
                themeLangRow.dropdown.set_model(Gtk.StringList.new(langLabels));
                themeLangRow.dropdown.set_selected(
                    Math.max(0, LANGUAGE_CODES.indexOf(settings.get_string('theme-language')))
                );

                // 2. Taskbar & Multi-Monitor GroupBox
                taskbarBox.titleLabel.set_label(tr('prefs.taskbarGroupTitle'));
                taskbarBox.descLabel.set_label(tr('prefs.taskbarGroupDesc'));

                multiMonRow.titleLabel.set_label(tr('prefs.multiMonModeTitle'));
                multiMonRow.subLabel.set_label(tr('prefs.multiMonModeSub'));
                multiMonRow.dropdown.set_model(Gtk.StringList.new([
                    tr('prefs.multiMonPrimaryOnly'),
                    tr('prefs.multiMonAllMirrors'),
                    tr('prefs.multiMonPerMonitor'),
                ]));
                multiMonRow.dropdown.set_selected(
                    Math.max(0, MULTI_MON_MODES.indexOf(settings.get_string('multi-monitor-taskbar-mode')))
                );

                combineModeRow.titleLabel.set_label(tr('prefs.combineModeTitle'));
                combineModeRow.subLabel.set_label(tr('prefs.combineModeSub'));
                combineModeRow.dropdown.set_model(Gtk.StringList.new([
                    tr('prefs.combineAlways'),
                    tr('prefs.combineWhenFull'),
                    tr('prefs.combineNever'),
                ]));
                combineModeRow.dropdown.set_selected(
                    Math.max(0, COMBINE_MODES.indexOf(settings.get_string('taskbar-combine-mode')))
                );

                // 3. Linux Third-Party App Compatibility GroupBox
                compatBox.titleLabel.set_label(tr('prefs.compatGroupTitle'));
                compatBox.descLabel.set_label(tr('prefs.compatGroupDesc'));
                winCompatCheck.set_label(tr('prefs.winCompatNonGtkTitle'));
                winCompatSubLabel.set_label(tr('prefs.winCompatNonGtkSub'));
                winIncludeField.titleLabel.set_label(tr('prefs.winIncludeTitle'));
                winIncludeField.entry.set_placeholder_text(tr('prefs.winIncludePlaceholder'));
                winExcludeField.titleLabel.set_label(tr('prefs.winExcludeTitle'));
                winExcludeField.entry.set_placeholder_text(tr('prefs.winExcludePlaceholder'));

                okBtn.set_label(tr('prefs.okBtn'));
                applyBtn.set_label(tr('prefs.applyBtn'));
            } finally {
                syncing = false;
            }
            updateApplySensitivity();
        };

        // Connect DropDown interactions (guarded by `syncing`)
        pluginLangRow.dropdown.connect('notify::selected', () => {
            if (syncing)
                return;
            const code = LANGUAGE_CODES[pluginLangRow.dropdown.selected] || 'auto';
            if (settings.get_string('plugin-language') !== code)
                settings.set_string('plugin-language', code);
        });

        themeLangRow.dropdown.connect('notify::selected', () => {
            if (syncing)
                return;
            const code = LANGUAGE_CODES[themeLangRow.dropdown.selected] || 'auto';
            if (settings.get_string('theme-language') !== code)
                settings.set_string('theme-language', code);
        });

        multiMonRow.dropdown.connect('notify::selected', () => {
            if (syncing)
                return;
            const val = MULTI_MON_MODES[multiMonRow.dropdown.selected] || 'primary-only';
            if (settings.get_string('multi-monitor-taskbar-mode') !== val)
                settings.set_string('multi-monitor-taskbar-mode', val);
        });

        combineModeRow.dropdown.connect('notify::selected', () => {
            if (syncing)
                return;
            const val = COMBINE_MODES[combineModeRow.dropdown.selected] || 'always';
            if (settings.get_string('taskbar-combine-mode') !== val)
                settings.set_string('taskbar-combine-mode', val);
        });

        // External settings listeners + clean teardown on window close
        const sigIds = [
            settings.connect('changed::plugin-language', () => {
                applyPluginLanguage();
            }),
            settings.connect('changed::theme-language', () => {
                if (syncing)
                    return;
                syncing = true;
                try {
                    themeLangRow.dropdown.set_selected(
                        Math.max(0, LANGUAGE_CODES.indexOf(settings.get_string('theme-language')))
                    );
                } finally {
                    syncing = false;
                }
            }),
            settings.connect('changed::multi-monitor-taskbar-mode', () => {
                if (syncing)
                    return;
                syncing = true;
                try {
                    multiMonRow.dropdown.set_selected(
                        Math.max(0, MULTI_MON_MODES.indexOf(settings.get_string('multi-monitor-taskbar-mode')))
                    );
                } finally {
                    syncing = false;
                }
            }),
            settings.connect('changed::taskbar-combine-mode', () => {
                if (syncing)
                    return;
                syncing = true;
                try {
                    combineModeRow.dropdown.set_selected(
                        Math.max(0, COMBINE_MODES.indexOf(settings.get_string('taskbar-combine-mode')))
                    );
                } finally {
                    syncing = false;
                }
            }),
            settings.connect('changed::window-glass-include-patterns', () => {
                const next = settings.get_string('window-glass-include-patterns');
                if (winIncludeField.entry.get_text() !== next)
                    winIncludeField.entry.set_text(next);
                updateApplySensitivity();
            }),
            settings.connect('changed::window-glass-exclude-patterns', () => {
                const next = settings.get_string('window-glass-exclude-patterns');
                if (winExcludeField.entry.get_text() !== next)
                    winExcludeField.entry.set_text(next);
                updateApplySensitivity();
            }),
        ];

        window.connect('close-request', () => {
            for (const id of sigIds) {
                try { settings.disconnect(id); } catch (_e) { /* ignore */ }
            }
            if (display) {
                try { Gtk.StyleContext.remove_provider_for_display(display, cssProvider); } catch (_e) { /* ignore */ }
            }
            return false;
        });

        applyPluginLanguage();
    }
}

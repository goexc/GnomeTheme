//! Scheme I In-Compositor Modular Rust Shell (ADR-0004 L16 — Milestone Beta Complete).
//!
//! Unites Win7 Desktop Icons, Complete Superbar (3 combine modes, pins, stacking, drag-reorder,
//! Aero Peek multi-window bar, Jump List, auto-hide, small-icons, bottom/top dock),
//! Complete 2-Column Start Menu (XDG `.desktop` scanner, live search, All Programs, split Shutdown),
//! Classic 2D `Alt+Tab` & 1:1 `Win+P` switchers, Built-in SNI System Tray + 4 Frosted Glass Flyouts,
//! Balloon Notifications, and native WGestures Contract 2 IPC.

pub mod atlas;
pub mod cairo_util;
pub mod dbus_bridge;
pub mod desktop;
pub mod flyouts;
pub mod i18n;
pub mod icon_theme;
pub mod settings;
pub mod start_menu;
pub mod superbar;
pub mod switchers;
pub mod taskbar_state;
pub mod wgestures_ipc;
pub mod window_menu;

use dbus_bridge::DbusBridgeRuntime;
use desktop::{DesktopContextMenu, DesktopState};
use flyouts::FlyoutState;
use settings::{AeroSettings, SettingsWatcher};
use start_menu::StartMenuState;
use switchers::{AltTabState, WinPState};
use taskbar_state::SuperbarState;
use wgestures_ipc::WgesturesIpcServer;
use window_menu::WindowSystemMenu;

use crate::wm::AeroWindowKey;

/// Combined Scheme I shell state owned by `Aero7DwmState`.
pub struct ShellState {
    pub settings: AeroSettings,
    pub watcher: SettingsWatcher,
    pub desktop: DesktopState,
    pub context_menu: Option<DesktopContextMenu>,
    pub window_menu: Option<WindowSystemMenu>,
    pub superbar: SuperbarState,
    pub orb_hover_alpha: f32,
    pub start_menu: StartMenuState,
    pub alttab: AltTabState,
    pub winp: WinPState,
    pub flyout: FlyoutState,
    pub dbus_bridge: DbusBridgeRuntime,
    pub wgestures: WgesturesIpcServer,
    pub keyboard_peek_active: bool,
    pub shake_owner: Option<AeroWindowKey>,
    pub shake_minimized: Vec<AeroWindowKey>,
    pub vu_monitoring_active: bool,
}

impl ShellState {
    pub fn new(lang_override: Option<String>, wallpaper_override: Option<String>) -> Self {
        let settings = AeroSettings::load_with_overrides(
            lang_override.as_deref(),
            wallpaper_override.as_deref(),
        );
        cairo_util::set_cleartype_dpi(cairo_util::snap_text_scale_to_dpi(
            settings.text_scaling_factor,
        ));
        let desktop = DesktopState::scan(settings.language);
        Self {
            settings,
            watcher: SettingsWatcher::new(lang_override, wallpaper_override),
            desktop,
            context_menu: None,
            window_menu: None,
            superbar: SuperbarState::new(),
            orb_hover_alpha: 0.0,
            start_menu: StartMenuState::new(),
            alttab: AltTabState::default(),
            winp: WinPState::default(),
            flyout: FlyoutState::new(),
            dbus_bridge: DbusBridgeRuntime::start_local(),
            wgestures: WgesturesIpcServer::start_local(),
            keyboard_peek_active: false,
            shake_owner: None,
            shake_minimized: Vec::new(),
            vu_monitoring_active: false,
        }
    }

    /// Synchronize PipeWire VU peak monitoring on `aero7-dwm-dbus-bridge` so live peak streaming
    /// runs ONLY while the Volume flyout is open (zero idle overhead!).
    pub fn sync_vu_monitoring(&mut self) {
        let want = self.flyout.active == Some(flyouts::ActiveFlyout::Volume);
        if want != self.vu_monitoring_active {
            self.vu_monitoring_active = want;
            self.dbus_bridge.send_set_vu_monitoring(want);
        }
    }

    /// Close all transient popups/menus cleanly (e.g. when opening another overlay or locking).
    pub fn close_all_popups(&mut self) {
        self.start_menu.close_menu();
        self.context_menu = None;
        self.window_menu = None;
        self.superbar.popup_menu = None;
        self.superbar.hovered_group_id = None;
        self.superbar.peek_wireframe_candidate = None;
        self.superbar.peek_wireframe_window = None;
        self.superbar.show_desktop_hover_since = None;
        self.superbar.show_desktop_peek_active = false;
        self.flyout.close();
        self.sync_vu_monitoring();
        self.alttab.cancel();
        self.winp.cancel();
        self.keyboard_peek_active = false;
    }
}

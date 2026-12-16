//! Scheme I In-Compositor Modular Rust Shell (ADR-0004 L16).
//!
//! Unites Win7 Desktop Icons, 50px Interactive Superbar, 2-Column Glass Start Menu,
//! Desktop Right-Click Context Menu, 5-Language i18n, and live GSettings/TOML personalization.

pub mod desktop;
pub mod i18n;
pub mod settings;
pub mod superbar;

use desktop::{DesktopContextMenu, DesktopState};
use settings::{AeroSettings, SettingsWatcher};

/// Combined Scheme I shell state owned by `Aero7DwmState`.
pub struct ShellState {
    pub settings: AeroSettings,
    pub watcher: SettingsWatcher,
    pub desktop: DesktopState,
    pub context_menu: Option<DesktopContextMenu>,
}

impl ShellState {
    pub fn new(lang_override: Option<String>, wallpaper_override: Option<String>) -> Self {
        let settings = AeroSettings::load_with_overrides(
            lang_override.as_deref(),
            wallpaper_override.as_deref(),
        );
        let desktop = DesktopState::scan(settings.language);
        Self {
            settings,
            watcher: SettingsWatcher::new(lang_override, wallpaper_override),
            desktop,
            context_menu: None,
        }
    }
}

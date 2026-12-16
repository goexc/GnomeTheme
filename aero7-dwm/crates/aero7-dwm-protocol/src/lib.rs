//! Shared `aero_dwm_v1` Wayland protocol bindings (server + client) and DWM geometry/flag primitives.
//!
//! Single source of truth generated directly from `aero7-dwm/protocols/aero_dwm_v1.xml` (ADR-0004 L14).

/// Bitmask flags matching `aero_dwm_surface_v1::set_window_flags`.
pub const FLAG_ALWAYS_ON_TOP: u32 = 1 << 0;
pub const FLAG_SKIP_TASKBAR: u32 = 1 << 1;
pub const FLAG_DISABLE_PEEK: u32 = 1 << 2;

/// Default calibrated Win7 Ultimate Sky Blue ARGB (`#C43360C8`, intensity 62%).
pub const DEFAULT_WIN7_COLORIZATION_ARGB: u32 = 0xC433_60C8;
pub const DEFAULT_WIN7_INTENSITY_PCT: u32 = 62;

/// Server-side `wayland-scanner` generated code for `aero_dwm_v1`.
pub mod server {
    use wayland_server;
    use wayland_server::protocol::*;

    pub mod __interfaces {
        use wayland_server::protocol::__interfaces::*;
        wayland_scanner::generate_interfaces!("../../protocols/aero_dwm_v1.xml");
    }
    use self::__interfaces::*;

    wayland_scanner::generate_server_code!("../../protocols/aero_dwm_v1.xml");
}

/// Client-side `wayland-scanner` generated code for `aero_dwm_v1`.
pub mod client {
    use wayland_client;
    use wayland_client::protocol::*;

    pub mod __interfaces {
        use wayland_client::protocol::__interfaces::*;
        wayland_scanner::generate_interfaces!("../../protocols/aero_dwm_v1.xml");
    }
    use self::__interfaces::*;

    wayland_scanner::generate_client_code!("../../protocols/aero_dwm_v1.xml");
}

/// Win7 `DwmExtendFrameIntoClientArea` logical pixel margins into the client area.
/// Passing `-1` on any edge enables Win7 "Sheet of Glass" (full-client frosted glass backdrop).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct ExtendedFrameMargins {
    pub left: i32,
    pub right: i32,
    pub top: i32,
    pub bottom: i32,
}

impl ExtendedFrameMargins {
    pub const fn new(left: i32, right: i32, top: i32, bottom: i32) -> Self {
        Self {
            left,
            right,
            top,
            bottom,
        }
    }

    pub const fn sheet_of_glass() -> Self {
        Self {
            left: -1,
            right: -1,
            top: -1,
            bottom: -1,
        }
    }

    pub const fn is_active(&self) -> bool {
        self.is_sheet_of_glass()
            || self.left > 0
            || self.right > 0
            || self.top > 0
            || self.bottom > 0
    }

    pub const fn is_sheet_of_glass(&self) -> bool {
        self.left < 0 || self.right < 0 || self.top < 0 || self.bottom < 0
    }

    /// Resolve effective logical pixel margins for a given client area size.
    pub fn resolved_for_client(&self, client_w: i32, client_h: i32) -> [f32; 4] {
        let cw = client_w.max(0);
        let ch = client_h.max(0);
        if self.is_sheet_of_glass() {
            return [cw as f32, cw as f32, ch as f32, ch as f32];
        }
        [
            self.left.clamp(0, cw) as f32,
            self.right.clamp(0, cw) as f32,
            self.top.clamp(0, ch) as f32,
            self.bottom.clamp(0, ch) as f32,
        ]
    }

    /// Collapse left/right/bottom margins to 0 while keeping top glass margin when maximized.
    pub const fn collapsed_for_maximized(&self) -> Self {
        if self.is_sheet_of_glass() {
            return *self;
        }
        Self {
            left: 0,
            right: 0,
            top: self.top,
            bottom: 0,
        }
    }
}

/// Bitmask flags matching `aero_dwm_surface_v1::set_window_flags`.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct AeroWindowFlags {
    pub always_on_top: bool,
    pub skip_taskbar: bool,
    pub disable_peek: bool,
    pub custom_corner_radius: Option<i32>,
}

impl AeroWindowFlags {
    pub fn from_raw(flags: u32, corner_radius_px: i32) -> Self {
        Self {
            always_on_top: (flags & FLAG_ALWAYS_ON_TOP) != 0,
            skip_taskbar: (flags & FLAG_SKIP_TASKBAR) != 0,
            disable_peek: (flags & FLAG_DISABLE_PEEK) != 0,
            custom_corner_radius: (corner_radius_px >= 0).then(|| corner_radius_px.clamp(0, 32)),
        }
    }

    pub const fn to_raw_flags(&self) -> u32 {
        let mut f = 0u32;
        if self.always_on_top {
            f |= FLAG_ALWAYS_ON_TOP;
        }
        if self.skip_taskbar {
            f |= FLAG_SKIP_TASKBAR;
        }
        if self.disable_peek {
            f |= FLAG_DISABLE_PEEK;
        }
        f
    }
}

/// Parse `#RRGGBB` (with or without leading `#`) + intensity percentage `[0..=100]` into `0xAARRGGBB`.
pub fn argb_from_hex_and_intensity(hex: &str, intensity_pct: u32) -> Option<u32> {
    let trimmed = hex.trim().trim_start_matches('#');
    if trimmed.len() != 6 {
        return None;
    }
    let rgb = u32::from_str_radix(trimmed, 16).ok()?;
    let pct = intensity_pct.min(100);
    let alpha = ((pct * 255 + 50) / 100).min(255);
    Some((alpha << 24) | (rgb & 0x00FF_FFFF))
}

/// Extract normalized `[r, g, b]` in `0.0..=1.0` from `0xAARRGGBB`.
pub fn rgb_f32_from_argb(argb: u32) -> [f32; 3] {
    let r = ((argb >> 16) & 0xFF) as f32 / 255.0;
    let g = ((argb >> 8) & 0xFF) as f32 / 255.0;
    let b = (argb & 0xFF) as f32 / 255.0;
    [r, g, b]
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_extended_margins_sheet_of_glass() {
        let m = ExtendedFrameMargins::sheet_of_glass();
        assert!(m.is_sheet_of_glass());
        assert!(m.is_active());
        assert_eq!(m.resolved_for_client(800, 600), [800.0, 800.0, 600.0, 600.0]);
        assert_eq!(m.collapsed_for_maximized(), m);
    }

    #[test]
    fn test_extended_margins_explorer_navbar() {
        let m = ExtendedFrameMargins::new(9, 9, 75, 9);
        assert!(!m.is_sheet_of_glass());
        assert!(m.is_active());
        assert_eq!(m.resolved_for_client(1160, 740), [9.0, 9.0, 75.0, 9.0]);
        assert_eq!(
            m.collapsed_for_maximized(),
            ExtendedFrameMargins::new(0, 0, 75, 0)
        );
    }

    #[test]
    fn test_extended_margins_clamping_small_surface() {
        let m = ExtendedFrameMargins::new(20, 20, 90, 20);
        assert_eq!(m.resolved_for_client(10, 40), [10.0, 10.0, 40.0, 20.0]);
    }

    #[test]
    fn test_window_flags_bitmask_roundtrip() {
        let raw = FLAG_ALWAYS_ON_TOP | FLAG_DISABLE_PEEK;
        let parsed = AeroWindowFlags::from_raw(raw, 12);
        assert!(parsed.always_on_top);
        assert!(!parsed.skip_taskbar);
        assert!(parsed.disable_peek);
        assert_eq!(parsed.custom_corner_radius, Some(12));
        assert_eq!(parsed.to_raw_flags(), raw);

        let negative_r = AeroWindowFlags::from_raw(FLAG_SKIP_TASKBAR, -1);
        assert!(negative_r.skip_taskbar);
        assert_eq!(negative_r.custom_corner_radius, None);
    }

    #[test]
    fn test_window_flags_corner_radius_clamped() {
        let clamped = AeroWindowFlags::from_raw(0, 999);
        assert_eq!(clamped.custom_corner_radius, Some(32));
    }

    #[test]
    fn test_argb_hex_and_rgb_f32_conversion() {
        let argb = argb_from_hex_and_intensity("#3360C8", 62).expect("valid hex");
        assert_eq!(argb & 0x00FF_FFFF, 0x0033_60C8);
        assert_eq!((argb >> 24) & 0xFF, 158);
        let rgb = rgb_f32_from_argb(DEFAULT_WIN7_COLORIZATION_ARGB);
        assert!((rgb[0] - 51.0 / 255.0).abs() < 1e-4);
        assert!((rgb[1] - 96.0 / 255.0).abs() < 1e-4);
        assert!((rgb[2] - 200.0 / 255.0).abs() < 1e-4);
        assert_eq!(argb_from_hex_and_intensity("not-a-color", 50), None);
    }
}

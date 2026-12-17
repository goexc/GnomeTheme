//! Configuration, CLI parsing, Win7 125% optics & SSD 8-direction geometry / hit-testing.

use smithay::utils::{Logical, Point, Rectangle, Size};

/// Win7 Ultimate SP1 125% logical geometry (ADR-0003: 100% integer Wayland scale + 125% UI baseline).
pub const AERO_BEZEL_PX: i32 = 9;
pub const AERO_TITLEBAR_H_PX: i32 = 36;
pub const AERO_TASKBAR_H_PX: i32 = 50;
pub const AERO_CORNER_RADIUS_PX: f32 = 8.0;

/// Win7 125% caption button cluster geometry (top-right inside frame).
pub const CAPTION_CLOSE_W: i32 = 54;
pub const CAPTION_MAX_W: i32 = 34;
pub const CAPTION_MIN_W: i32 = 34;
pub const CAPTION_BTN_H: i32 = 24;
pub const CAPTION_RIGHT_INSET: i32 = 9;
pub const CAPTION_TOP_INSET: i32 = 1;

/// Win7 SP1 DWM Optical Calibration Matrix (measured via win7_oracle.cs on 2560x1440 @ 125%).
#[allow(dead_code)]
pub const WIN7_ACTIVE_TINT_RGB: [f32; 3] = [51.0 / 255.0, 96.0 / 255.0, 200.0 / 255.0];
#[allow(dead_code)]
pub const WIN7_ACTIVE_ALPHA: f32 = 0.2582;
#[allow(dead_code)]
pub const WIN7_ACTIVE_TRANSMIT_RGB: [f32; 3] = [0.631, 0.743, 0.852];
#[allow(dead_code)]
pub const WIN7_BACKDROP_TINT_RGB: [f32; 3] = [178.0 / 255.0, 186.0 / 255.0, 196.0 / 255.0];
#[allow(dead_code)]
pub const WIN7_BACKDROP_ALPHA: f32 = 0.0745;
#[allow(dead_code)]
pub const WIN7_BACKDROP_TRANSMIT_RGB: [f32; 3] = [0.915, 0.925, 0.935];

/// Win7 UxTheme caption button hover transition timings (ms).
pub const CAPTION_HOVER_IN_MS: f32 = 225.0;
pub const CAPTION_HOVER_OUT_MS: f32 = 1000.0;

/// 8-direction interactive resize edge bitmask.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct ResizeEdges {
    pub left: bool,
    pub right: bool,
    pub top: bool,
    pub bottom: bool,
}

impl ResizeEdges {
    pub const fn any(&self) -> bool {
        self.left || self.right || self.top || self.bottom
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum BackendMode {
    NestedWinit,
    BareMetalKms,
}

#[derive(Debug, Clone)]
pub struct LaunchConfig {
    pub mode: BackendMode,
    pub nested_width: i32,
    pub nested_height: i32,
    pub spawn_cmds: Vec<Vec<String>>,
    pub exit_after_ms: Option<u64>,
    pub socket_name: Option<String>,
    /// Optional automated visual-proof hooks for CI/bare-metal capture.
    pub open_start_menu_after_ms: Option<u64>,
    pub open_flip3d_after_ms: Option<u64>,
    pub demo_maximize_after_ms: Option<u64>,
    pub demo_snap_left_after_ms: Option<u64>,
    pub open_flyout_after_ms: Option<(String, u64)>,
    pub open_alttab_after_ms: Option<u64>,
    pub open_winp_after_ms: Option<u64>,
    pub demo_notify_after_ms: Option<u64>,
    pub demo_peek_after_ms: Option<u64>,
    pub demo_search: Option<String>,
    pub demo_lock_after_ms: Option<u64>,
    pub demo_fullscreen_after_ms: Option<u64>,
    pub demo_drag_stress_after_ms: Option<u64>,
    pub demo_unfocus_after_ms: Option<u64>,
    pub lang_override: Option<String>,
    pub wallpaper_override: Option<String>,
}

impl Default for LaunchConfig {
    fn default() -> Self {
        Self {
            mode: BackendMode::NestedWinit,
            nested_width: 1600,
            nested_height: 960,
            spawn_cmds: Vec::new(),
            exit_after_ms: None,
            socket_name: None,
            open_start_menu_after_ms: None,
            open_flip3d_after_ms: None,
            demo_maximize_after_ms: None,
            demo_snap_left_after_ms: None,
            open_flyout_after_ms: None,
            open_alttab_after_ms: None,
            open_winp_after_ms: None,
            demo_notify_after_ms: None,
            demo_peek_after_ms: None,
            demo_search: None,
            demo_lock_after_ms: None,
            demo_fullscreen_after_ms: None,
            demo_drag_stress_after_ms: None,
            demo_unfocus_after_ms: None,
            lang_override: None,
            wallpaper_override: None,
        }
    }
}

impl LaunchConfig {
    pub fn parse_args<I: IntoIterator<Item = String>>(args: I) -> Self {
        let mut cfg = Self::default();
        let mut iter = args.into_iter().skip(1);
        while let Some(arg) = iter.next() {
            match arg.as_str() {
                "--nested" | "--winit" => cfg.mode = BackendMode::NestedWinit,
                "--kms" | "--drm" | "--udev" => cfg.mode = BackendMode::BareMetalKms,
                "--width" => {
                    if let Some(v) = iter.next().and_then(|s| s.parse::<i32>().ok()) {
                        cfg.nested_width = v.clamp(640, 3840);
                    }
                }
                "--height" => {
                    if let Some(v) = iter.next().and_then(|s| s.parse::<i32>().ok()) {
                        cfg.nested_height = v.clamp(480, 2160);
                    }
                }
                "--socket" => {
                    if let Some(v) = iter.next() {
                        if !v.trim().is_empty() {
                            cfg.socket_name = Some(v);
                        }
                    }
                }
                "--exit-after-ms" => {
                    if let Some(v) = iter.next().and_then(|s| s.parse::<u64>().ok()) {
                        cfg.exit_after_ms = Some(v.max(500));
                    }
                }
                "--open-start-menu-after-ms" => {
                    if let Some(v) = iter.next().and_then(|s| s.parse::<u64>().ok()) {
                        cfg.open_start_menu_after_ms = Some(v);
                    }
                }
                "--open-flip3d-after-ms" => {
                    if let Some(v) = iter.next().and_then(|s| s.parse::<u64>().ok()) {
                        cfg.open_flip3d_after_ms = Some(v);
                    }
                }
                "--demo-maximize-after-ms" => {
                    if let Some(v) = iter.next().and_then(|s| s.parse::<u64>().ok()) {
                        cfg.demo_maximize_after_ms = Some(v);
                    }
                }
                "--demo-snap-left-after-ms" => {
                    if let Some(v) = iter.next().and_then(|s| s.parse::<u64>().ok()) {
                        cfg.demo_snap_left_after_ms = Some(v);
                    }
                }
                "--open-flyout-after-ms" => {
                    if let Some(raw) = iter.next() {
                        if let Some((name, ms_s)) = raw.split_once(':') {
                            if let Ok(ms) = ms_s.parse::<u64>() {
                                cfg.open_flyout_after_ms = Some((name.to_string(), ms));
                            }
                        }
                    }
                }
                "--open-alttab-after-ms" => {
                    if let Some(v) = iter.next().and_then(|s| s.parse::<u64>().ok()) {
                        cfg.open_alttab_after_ms = Some(v);
                    }
                }
                "--open-winp-after-ms" => {
                    if let Some(v) = iter.next().and_then(|s| s.parse::<u64>().ok()) {
                        cfg.open_winp_after_ms = Some(v);
                    }
                }
                "--demo-notify-after-ms" => {
                    if let Some(v) = iter.next().and_then(|s| s.parse::<u64>().ok()) {
                        cfg.demo_notify_after_ms = Some(v);
                    }
                }
                "--demo-peek-after-ms" => {
                    if let Some(v) = iter.next().and_then(|s| s.parse::<u64>().ok()) {
                        cfg.demo_peek_after_ms = Some(v);
                    }
                }
                "--demo-search" => {
                    if let Some(v) = iter.next() {
                        cfg.demo_search = Some(v);
                    }
                }
                "--demo-lock-after-ms" => {
                    if let Some(v) = iter.next().and_then(|s| s.parse::<u64>().ok()) {
                        cfg.demo_lock_after_ms = Some(v);
                    }
                }
                "--demo-fullscreen-after-ms" => {
                    if let Some(v) = iter.next().and_then(|s| s.parse::<u64>().ok()) {
                        cfg.demo_fullscreen_after_ms = Some(v);
                    }
                }
                "--demo-drag-stress-after-ms" => {
                    if let Some(v) = iter.next().and_then(|s| s.parse::<u64>().ok()) {
                        cfg.demo_drag_stress_after_ms = Some(v);
                    }
                }
                "--demo-unfocus-after-ms" => {
                    if let Some(v) = iter.next().and_then(|s| s.parse::<u64>().ok()) {
                        cfg.demo_unfocus_after_ms = Some(v);
                    }
                }
                "--lang" => {
                    if let Some(v) = iter.next() {
                        if !v.trim().is_empty() {
                            cfg.lang_override = Some(v);
                        }
                    }
                }
                "--wallpaper" => {
                    if let Some(v) = iter.next() {
                        if !v.trim().is_empty() {
                            cfg.wallpaper_override = Some(v);
                        }
                    }
                }
                "--cmd" => {
                    if let Some(raw) = iter.next() {
                        let parts: Vec<String> = raw
                            .split_whitespace()
                            .map(|s| s.to_string())
                            .collect();
                        if !parts.is_empty() {
                            cfg.spawn_cmds.push(parts);
                        }
                    }
                }
                _ => {}
            }
        }
        cfg
    }
}

/// Server-Side Aero7 Glass decoration outer geometry computed around a client content rectangle.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct SsdFrameGeometry {
    pub outer: Rectangle<i32, Logical>,
    pub client: Rectangle<i32, Logical>,
    pub titlebar: Rectangle<i32, Logical>,
    pub title_icon: Rectangle<i32, Logical>,
    pub btn_close: Rectangle<i32, Logical>,
    pub btn_max: Rectangle<i32, Logical>,
    pub btn_min: Rectangle<i32, Logical>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SsdHitRegion {
    CloseButton,
    MaximizeButton,
    MinimizeButton,
    TitleIcon,
    Titlebar,
    Resize(ResizeEdges),
    ClientArea,
    Outside,
}

impl SsdFrameGeometry {
    /// Compute the outer Win7 Aero Glass frame rectangle wrapping a client area located at `client_loc`.
    pub fn from_client_rect(client_loc: Point<i32, Logical>, client_size: Size<i32, Logical>) -> Self {
        Self::from_client_rect_ex(client_loc, client_size, false)
    }

    /// Compute the outer Win7 Aero Glass frame rectangle, collapsing side/bottom bezels when maximized.
    pub fn from_client_rect_ex(
        client_loc: Point<i32, Logical>,
        client_size: Size<i32, Logical>,
        maximized: bool,
    ) -> Self {
        let cw = client_size.w.max(160);
        let ch = client_size.h.max(80);
        let client = Rectangle::new(client_loc, Size::from((cw, ch)));

        let bezel = if maximized { 0 } else { AERO_BEZEL_PX };
        let outer_x = client_loc.x - bezel;
        let outer_y = client_loc.y - AERO_TITLEBAR_H_PX;
        let outer_w = cw + bezel * 2;
        let outer_h = ch + AERO_TITLEBAR_H_PX + bezel;
        let outer = Rectangle::new(Point::from((outer_x, outer_y)), Size::from((outer_w, outer_h)));

        let titlebar = Rectangle::new(
            Point::from((outer_x, outer_y)),
            Size::from((outer_w, AERO_TITLEBAR_H_PX)),
        );
        let title_icon = Rectangle::new(
            Point::from((outer_x + bezel + 4, outer_y + (AERO_TITLEBAR_H_PX - 22) / 2)),
            Size::from((22, 22)),
        );

        let right_inset = if maximized { 6 } else { CAPTION_RIGHT_INSET };
        let top_inset = if maximized { 0 } else { CAPTION_TOP_INSET };
        let btn_h = if maximized { 20 } else { CAPTION_BTN_H };
        let close_x = outer_x + outer_w - right_inset - CAPTION_CLOSE_W;
        let max_x = close_x - CAPTION_MAX_W;
        let min_x = max_x - CAPTION_MIN_W;
        let btn_y = outer_y + top_inset;

        let btn_close = Rectangle::new(
            Point::from((close_x, btn_y)),
            Size::from((CAPTION_CLOSE_W, btn_h)),
        );
        let btn_max = Rectangle::new(
            Point::from((max_x, btn_y)),
            Size::from((CAPTION_MAX_W, btn_h)),
        );
        let btn_min = Rectangle::new(
            Point::from((min_x, btn_y)),
            Size::from((CAPTION_MIN_W, btn_h)),
        );

        Self {
            outer,
            client,
            titlebar,
            title_icon,
            btn_close,
            btn_max,
            btn_min,
        }
    }

    pub fn hit_test(&self, pt: Point<f64, Logical>) -> SsdHitRegion {
        let p = Point::from((pt.x.floor() as i32, pt.y.floor() as i32));
        if !self.outer.contains(p) {
            return SsdHitRegion::Outside;
        }
        if self.btn_close.contains(p) {
            return SsdHitRegion::CloseButton;
        }
        if self.btn_max.contains(p) {
            return SsdHitRegion::MaximizeButton;
        }
        if self.btn_min.contains(p) {
            return SsdHitRegion::MinimizeButton;
        }
        if self.title_icon.contains(p) {
            return SsdHitRegion::TitleIcon;
        }

        // Maximized windows (0px side bezel) do not expose edge resize handles
        if self.outer.loc.x == self.client.loc.x {
            return if self.titlebar.contains(p) {
                SsdHitRegion::Titlebar
            } else {
                SsdHitRegion::ClientArea
            };
        }

        // 8-direction resize handles along the 9px Aero Glass bezel + top 5px resize lip
        let edge_grab = AERO_BEZEL_PX + 2;
        let top_grab = 5;
        let on_left = p.x < self.outer.loc.x + edge_grab;
        let on_right = p.x >= self.outer.loc.x + self.outer.size.w - edge_grab;
        let on_top = p.y < self.outer.loc.y + top_grab;
        let on_bottom = p.y >= self.outer.loc.y + self.outer.size.h - edge_grab;

        // Corners have slightly wider grab target (16px) for effortless diagonal resizing
        let corner_pad = 16;
        let near_left = p.x < self.outer.loc.x + corner_pad;
        let near_right = p.x >= self.outer.loc.x + self.outer.size.w - corner_pad;
        let near_top = p.y < self.outer.loc.y + corner_pad;
        let near_bottom = p.y >= self.outer.loc.y + self.outer.size.h - corner_pad;

        let edges = ResizeEdges {
            left: on_left || ((on_top || on_bottom) && near_left),
            right: on_right || ((on_top || on_bottom) && near_right),
            top: on_top || ((on_left || on_right) && near_top),
            bottom: on_bottom || ((on_left || on_right) && near_bottom),
        };
        if edges.any() && !self.client.contains(p) {
            return SsdHitRegion::Resize(edges);
        }

        if self.titlebar.contains(p) {
            return SsdHitRegion::Titlebar;
        }
        if self.client.contains(p) {
            return SsdHitRegion::ClientArea;
        }
        SsdHitRegion::Resize(ResizeEdges {
            left: on_left,
            right: on_right,
            top: on_top,
            bottom: on_bottom,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_ssd_frame_geometry_and_8dir_hit_test() {
        let g = SsdFrameGeometry::from_client_rect(Point::from((200, 150)), Size::from((800, 500)));
        assert_eq!(g.outer.loc, Point::from((191, 114)));
        assert_eq!(g.outer.size, Size::from((818, 545)));

        let close_cx = (g.btn_close.loc.x + g.btn_close.size.w / 2) as f64;
        let close_cy = (g.btn_close.loc.y + g.btn_close.size.h / 2) as f64;
        assert_eq!(g.hit_test(Point::from((close_cx, close_cy))), SsdHitRegion::CloseButton);

        let max_cx = (g.btn_max.loc.x + g.btn_max.size.w / 2) as f64;
        let min_cx = (g.btn_min.loc.x + g.btn_min.size.w / 2) as f64;
        assert_eq!(g.hit_test(Point::from((max_cx, close_cy))), SsdHitRegion::MaximizeButton);
        assert_eq!(g.hit_test(Point::from((min_cx, close_cy))), SsdHitRegion::MinimizeButton);

        // TitleIcon (20x20 left icon), Titlebar, Client, Left Border, Bottom-Right Corner, Outside
        let icon_cx = (g.title_icon.loc.x + g.title_icon.size.w / 2) as f64;
        let icon_cy = (g.title_icon.loc.y + g.title_icon.size.h / 2) as f64;
        assert_eq!(g.hit_test(Point::from((icon_cx, icon_cy))), SsdHitRegion::TitleIcon);
        let g_max = SsdFrameGeometry::from_client_rect_ex(Point::from((0, AERO_TITLEBAR_H_PX)), Size::from((2560, 1354)), true);
        assert_eq!(g_max.btn_close.loc.y, 0);
        assert_eq!(g_max.btn_close.size.h, 20);
        assert_eq!(g.hit_test(Point::from((300.0, 132.0))), SsdHitRegion::Titlebar);
        assert_eq!(g.hit_test(Point::from((300.0, 300.0))), SsdHitRegion::ClientArea);
        assert_eq!(
            g.hit_test(Point::from((194.0, 300.0))),
            SsdHitRegion::Resize(ResizeEdges {
                left: true,
                right: false,
                top: false,
                bottom: false
            })
        );
        assert_eq!(
            g.hit_test(Point::from((1005.0, 655.0))),
            SsdHitRegion::Resize(ResizeEdges {
                left: false,
                right: true,
                top: false,
                bottom: true
            })
        );
        assert_eq!(g.hit_test(Point::from((50.0, 50.0))), SsdHitRegion::Outside);
    }

    #[test]
    fn test_cli_parsing() {
        let cfg = LaunchConfig::parse_args(vec![
            "aero7-dwm".into(),
            "--kms".into(),
            "--exit-after-ms".into(),
            "4000".into(),
            "--open-flip3d-after-ms".into(),
            "2500".into(),
            "--open-start-menu-after-ms".into(),
            "3000".into(),
            "--cmd".into(),
            "aero7-explorer /home/d".into(),
        ]);
        assert_eq!(cfg.mode, BackendMode::BareMetalKms);
        assert_eq!(cfg.exit_after_ms, Some(4000));
        assert_eq!(cfg.open_flip3d_after_ms, Some(2500));
        assert_eq!(cfg.open_start_menu_after_ms, Some(3000));
        assert_eq!(cfg.spawn_cmds, vec![vec!["aero7-explorer".to_string(), "/home/d".to_string()]]);
    }

    #[test]
    fn test_win7_optics_constants() {
        assert!((WIN7_ACTIVE_ALPHA - 0.2582).abs() < 1e-4);
        assert!((WIN7_BACKDROP_ALPHA - 0.0745).abs() < 1e-4);
        assert!(WIN7_ACTIVE_TRANSMIT_RGB[2] > WIN7_ACTIVE_TRANSMIT_RGB[1]);
        assert!(WIN7_ACTIVE_TRANSMIT_RGB[1] > WIN7_ACTIVE_TRANSMIT_RGB[0]);
    }

    #[test]
    fn test_cli_lang_wallpaper_and_dimension_clamping() {
        let cfg = LaunchConfig::parse_args(vec![
            "aero7-dwm".into(),
            "--nested".into(),
            "--width".into(),
            "99999".into(),
            "--height".into(),
            "100".into(),
            "--lang".into(),
            "zh-TW".into(),
            "--wallpaper".into(),
            "/tmp/bg.png".into(),
            "--socket".into(),
            "wayland-aero7".into(),
        ]);
        assert_eq!(cfg.mode, BackendMode::NestedWinit);
        assert_eq!(cfg.nested_width, 3840);
        assert_eq!(cfg.nested_height, 480);
        assert_eq!(cfg.lang_override.as_deref(), Some("zh-TW"));
        assert_eq!(cfg.wallpaper_override.as_deref(), Some("/tmp/bg.png"));
        assert_eq!(cfg.socket_name.as_deref(), Some("wayland-aero7"));
    }

    #[test]
    fn test_ssd_all_4_corners_8dir_resize() {
        let g = SsdFrameGeometry::from_client_rect(Point::from((300, 200)), Size::from((600, 400)));
        // Top-left corner
        assert_eq!(
            g.hit_test(Point::from((g.outer.loc.x as f64 + 2.0, g.outer.loc.y as f64 + 2.0))),
            SsdHitRegion::Resize(ResizeEdges {
                left: true,
                right: false,
                top: true,
                bottom: false,
            })
        );
        // Bottom-left corner
        assert_eq!(
            g.hit_test(Point::from((
                g.outer.loc.x as f64 + 2.0,
                (g.outer.loc.y + g.outer.size.h) as f64 - 2.0
            ))),
            SsdHitRegion::Resize(ResizeEdges {
                left: true,
                right: false,
                top: false,
                bottom: true,
            })
        );
        // Top edge center
        assert_eq!(
            g.hit_test(Point::from(((g.outer.loc.x + 250) as f64, g.outer.loc.y as f64 + 2.0))),
            SsdHitRegion::Resize(ResizeEdges {
                left: false,
                right: false,
                top: true,
                bottom: false,
            })
        );
    }

    #[test]
    fn test_beta_cli_proof_flags_parsing() {
        let cfg = LaunchConfig::parse_args(vec![
            "aero7-dwm".into(),
            "--kms".into(),
            "--open-flyout-after-ms".into(),
            "clock:2600".into(),
            "--open-alttab-after-ms".into(),
            "2800".into(),
            "--open-winp-after-ms".into(),
            "3000".into(),
            "--demo-notify-after-ms".into(),
            "2200".into(),
            "--demo-peek-after-ms".into(),
            "2400".into(),
            "--demo-search".into(),
            "firefox".into(),
            "--demo-lock-after-ms".into(),
            "2500".into(),
            "--demo-fullscreen-after-ms".into(),
            "2700".into(),
            "--demo-drag-stress-after-ms".into(),
            "2000".into(),
            "--demo-unfocus-after-ms".into(),
            "3200".into(),
        ]);
        assert_eq!(cfg.open_flyout_after_ms, Some(("clock".into(), 2600)));
        assert_eq!(cfg.open_alttab_after_ms, Some(2800));
        assert_eq!(cfg.open_winp_after_ms, Some(3000));
        assert_eq!(cfg.demo_notify_after_ms, Some(2200));
        assert_eq!(cfg.demo_peek_after_ms, Some(2400));
        assert_eq!(cfg.demo_search.as_deref(), Some("firefox"));
        assert_eq!(cfg.demo_lock_after_ms, Some(2500));
        assert_eq!(cfg.demo_fullscreen_after_ms, Some(2700));
        assert_eq!(cfg.demo_drag_stress_after_ms, Some(2000));
        assert_eq!(cfg.demo_unfocus_after_ms, Some(3200));
    }
}

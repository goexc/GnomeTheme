//! Scheme I Win7 Superbar, Aero Peek Multi-Window Chrome, Jump List & Context Menu Renderers.
//!
//! Renders razor-sharp UTF-8 (5 languages) overlays atop the compositor's shared 22 MiB Dual-Kawase
//! FBO frosted glass panels using `shell::cairo_util` (ADR-0004 L16).

use std::{
    ffi::{c_char, c_int},
    time::{SystemTime, UNIX_EPOCH},
};

use smithay::{
    backend::renderer::element::memory::MemoryRenderBuffer,
    utils::Logical,
};

use crate::shell::{
    atlas::{load_atlas_sprite, load_atlas_sprite_native},
    cairo_util::{
        cleartype_dpi, draw_argb32_surface, draw_circle, draw_glass_text, draw_nine_slice,
        draw_nine_slice_subrect, draw_pango_aligned, draw_pango_text, path_rounded_rect,
        render_to_memory_buffer, stroke_linear_gradient,
    },
    desktop::{CTX_MENU_W, CTX_PAD_Y, CTX_ROW_H, DesktopContextMenu, DesktopIconSize},
    i18n::{Lang, t},
    icon_theme::load_theme_icon,
    settings::AeroSettings,
    taskbar_state::{
        PeekBarLayout, TaskbarGroupButton, TaskbarPopupMenu, TaskbarProgressKind,
    },
};

/// Live system tray telemetry snapshot rendered on the right end of the Win7 Superbar.
#[derive(Debug, Clone, PartialEq)]
pub struct TrayRenderSummary {
    pub volume_pct: u32,
    pub muted: bool,
    pub net_connected: bool,
    pub net_wifi: bool,
    pub has_battery: bool,
    pub on_ac: bool,
    pub battery_pct: u32,
    pub sni_count: usize,
    pub unread_notifications: usize,
}

impl Default for TrayRenderSummary {
    fn default() -> Self {
        Self {
            volume_pct: 65,
            muted: false,
            net_connected: true,
            net_wifi: false,
            has_battery: false,
            on_ac: true,
            battery_pct: 100,
            sni_count: 0,
            unread_notifications: 0,
        }
    }
}

/// Format current local wall-clock time as `("HH:MM", "YYYY/MM/DD", minute_key)`.
pub fn format_clock_lines() -> (String, String, u64) {
    let secs = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);
    let minute_key = secs / 60;
    let (h, m, _s, year, mon, day) = local_calendar_parts();
    (
        format!("{h:02}:{m:02}"),
        format!("{year:04}/{mon:02}/{day:02}"),
        minute_key,
    )
}

/// Return `(hour, min, sec, year, month_1_12, day_1_31)` in local timezone via `localtime_r`.
pub fn local_calendar_parts() -> (u32, u32, u32, i32, u32, u32) {
    let secs = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);

    #[repr(C)]
    struct LibcTm {
        tm_sec: c_int,
        tm_min: c_int,
        tm_hour: c_int,
        tm_mday: c_int,
        tm_mon: c_int,
        tm_year: c_int,
        tm_wday: c_int,
        tm_yday: c_int,
        tm_isdst: c_int,
        tm_gmtoff: isize,
        tm_zone: *const c_char,
    }
    extern "C" {
        fn localtime_r(timep: *const i64, result: *mut LibcTm) -> *mut LibcTm;
    }
    let t = secs as i64;
    let mut tm = LibcTm {
        tm_sec: 0,
        tm_min: 0,
        tm_hour: 0,
        tm_mday: 16,
        tm_mon: 11,
        tm_year: 126,
        tm_wday: 0,
        tm_yday: 0,
        tm_isdst: 0,
        tm_gmtoff: 0,
        tm_zone: std::ptr::null(),
    };
    unsafe {
        if !localtime_r(&t, &mut tm).is_null() {
            return (
                tm.tm_hour.clamp(0, 23) as u32,
                tm.tm_min.clamp(0, 59) as u32,
                tm.tm_sec.clamp(0, 59) as u32,
                tm.tm_year + 1900,
                (tm.tm_mon + 1).clamp(1, 12) as u32,
                tm.tm_mday.clamp(1, 31) as u32,
            );
        }
    }
    let hh = ((secs / 3600) % 24) as u32;
    let mm = ((secs / 60) % 60) as u32;
    let ss = (secs % 60) as u32;
    (hh, mm, ss, 2026, 12, 16)
}

pub fn current_clock_minute() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs() / 60)
        .unwrap_or(0)
}

/// Cached ARGB8888 overlays for Superbar, Aero Peek Chrome, Jump List / Context Menus.
pub struct ShellUiCache {
    last_bar_sig: String,
    bar_buf: Option<MemoryRenderBuffer>,
    last_peek_sig: String,
    peek_buf: Option<MemoryRenderBuffer>,
    last_tb_menu_sig: String,
    tb_menu_buf: Option<MemoryRenderBuffer>,
    last_ctx_key: Option<(
        Option<usize>,
        bool,
        bool,
        bool,
        bool,
        bool,
        bool,
        DesktopIconSize,
        Lang,
    )>,
    ctx_buf: Option<MemoryRenderBuffer>,
}

impl ShellUiCache {
    pub fn new() -> Self {
        Self {
            last_bar_sig: String::new(),
            bar_buf: None,
            last_peek_sig: String::new(),
            peek_buf: None,
            last_tb_menu_sig: String::new(),
            tb_menu_buf: None,
            last_ctx_key: None,
            ctx_buf: None,
        }
    }

    /// Render the Win7 Superbar overlay: grouped/stacked/pinned tiles + cursor-following Hot-Track + tray + clock.
    #[allow(clippy::too_many_arguments)]
    pub fn taskbar_overlay(
        &mut self,
        bar_rect: smithay::utils::Rectangle<i32, Logical>,
        settings: &AeroSettings,
        groups: &[TaskbarGroupButton],
        tray: &TrayRenderSummary,
        pointer: smithay::utils::Point<f64, Logical>,
        tile_hover_alpha: &std::collections::HashMap<String, f32>,
    ) -> Option<&MemoryRenderBuffer> {
        let (t_line, d_line, min_key) = format_clock_lines();
        let bar_x = bar_rect.loc.x;
        let bar_y = bar_rect.loc.y;
        let w = bar_rect.size.w.max(52);
        let h = bar_rect.size.h.max(36);
        let vertical = settings.taskbar_edge.is_vertical();
        // Quantize pointer X/Y to 4px buckets ONLY while inside a hovered tile so Hot-Track glides smoothly without idle churn
        let hov_ptr_q = if groups.iter().any(|g| g.hovered) {
            ((pointer.x / 4.0).round() as i32, (pointer.y / 4.0).round() as i32)
        } else {
            (-1, -1)
        };
        let show_desktop_hovered = if vertical {
            pointer.x >= bar_x as f64
                && pointer.x <= (bar_x + w) as f64
                && pointer.y >= (bar_y + h - 15) as f64
                && pointer.y <= (bar_y + h) as f64
        } else {
            pointer.x >= (bar_x + w - 15) as f64
                && pointer.x <= (bar_x + w) as f64
                && pointer.y >= bar_y as f64
                && pointer.y <= (bar_y + h) as f64
        };
        let chev_hovered = !vertical
            && pointer.y >= bar_y as f64
            && pointer.y <= (bar_y + h) as f64
            && {
                let clock_x0 = (w - 108).max(160) as f64;
                let chev_cx = clock_x0 - 103.0;
                let lx = pointer.x - bar_x as f64;
                (lx - chev_cx).abs() <= 13.0
            };
        let has_indeterminate = groups
            .iter()
            .any(|g| g.progress.kind == TaskbarProgressKind::Indeterminate);
        let now_ms = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_millis() as u64)
            .unwrap_or(0);
        // 30fps phase bucket (~33ms) ONLY active when an Indeterminate progress bar is visible.
        let indet_phase = if has_indeterminate {
            (now_ms / 33) % 45
        } else {
            0
        };
        let mut sig = format!(
            "{}x{}|{}|{}|{}|{}|{}|{}|{}|{}|{}|{}|{}|{}|{}|{}|{:?}|",
            w,
            h,
            vertical as u8,
            min_key,
            cleartype_dpi(),
            settings.small_icons as u8,
            tray.volume_pct,
            tray.muted as u8,
            tray.net_connected as u8,
            tray.net_wifi as u8,
            tray.battery_pct,
            tray.sni_count,
            tray.unread_notifications,
            show_desktop_hovered as u8,
            chev_hovered as u8,
            indet_phase,
            hov_ptr_q,
        );
        for g in groups {
            let ha = tile_hover_alpha.get(&g.group_id).copied().unwrap_or(0.0);
            let fi_q = (g.flash_intensity * 20.0).round() as u32;
            sig.push_str(&format!(
                "{}:{}:{}:{}:{}:{}:{}:{}:{}:{}:{:.2}:{}:{}:{:.2}:{}|",
                g.rect.loc.x,
                g.rect.loc.y,
                g.rect.size.w,
                g.window_count(),
                g.active as u8,
                g.hovered as u8,
                g.minimized_all as u8,
                g.demands_attention as u8,
                fi_q,
                g.progress.kind as u8,
                g.progress.fraction,
                g.overlay_badge_count,
                g.overlay_icon_name.as_deref().unwrap_or(""),
                ha,
                g.label
            ));
        }
        if sig == self.last_bar_sig && self.bar_buf.is_some() {
            return self.bar_buf.as_ref();
        }

        let small = settings.small_icons;
        let tile_strip = load_atlas_sprite_native("taskbar_tile_strip");
        let show_desktop_sp = load_atlas_sprite_native(if show_desktop_hovered {
            "show-desktop-hover"
        } else {
            "show-desktop-normal"
        });
        let chev_sp = load_atlas_sprite_native(if chev_hovered {
            "tray-chevron-hover"
        } else {
            "tray-chevron-normal"
        });

        self.bar_buf = render_to_memory_buffer(w, h, |f, cr| unsafe {
            for g in groups {
                let bx = (g.rect.loc.x - bar_x).max(2) as f64;
                let by = (g.rect.loc.y - bar_y).max(2) as f64;
                let bw = g.rect.size.w as f64;
                let bh = g.rect.size.h as f64;
                let ha = tile_hover_alpha
                    .get(&g.group_id)
                    .copied()
                    .unwrap_or(if g.hovered { 1.0 } else { 0.0 })
                    .clamp(0.0, 1.0) as f64;

                // Resolve real Aero7-Glass / BYOA icon once (cached in LRU) & sample live dominant RGB
                let icon_sz_i = if small { 20 } else { 32 };
                let icon_sz = icon_sz_i as f64;
                let cached_icon = g
                    .custom_icon_name
                    .as_deref()
                    .and_then(|ic| load_theme_icon(ic, icon_sz_i))
                    .or_else(|| load_theme_icon(&g.app_id, icon_sz_i))
                    .or_else(|| load_theme_icon(&g.label, icon_sz_i));
                let eff_accent = cached_icon
                    .as_ref()
                    .map(|ic| ic.dominant_rgb)
                    .unwrap_or(g.accent_rgb);

                if g.is_running() {
                    // Win7 2-layer / 3-layer stacked tile edges on grouped buttons!
                    if g.window_count() >= 3 {
                        path_rounded_rect(f, cr, bx + 6.0, by, bw - 2.0, bh, 3.0);
                        (f.set_rgba)(cr, 0.72, 0.86, 0.98, 0.24);
                        (f.fill_preserve)(cr);
                        (f.set_rgba)(cr, 0.94, 0.98, 1.0, 0.56);
                        (f.set_lw)(cr, 1.0);
                        (f.stroke)(cr);
                    }
                    if g.window_count() >= 2 {
                        path_rounded_rect(f, cr, bx + 3.0, by, bw - 2.0, bh, 3.0);
                        (f.set_rgba)(cr, 0.76, 0.90, 1.0, 0.30);
                        (f.fill_preserve)(cr);
                        (f.set_rgba)(cr, 0.96, 0.99, 1.0, 0.68);
                        (f.set_lw)(cr, 1.0);
                        (f.stroke)(cr);
                    }

                    let tile_w = if g.window_count() >= 3 {
                        bw - 6.0
                    } else if g.window_count() == 2 {
                        bw - 3.0
                    } else {
                        bw
                    };

                    // Phase 2 B.3: 9-slice real Win7 `taskbar_tile_strip.png` (`aero.msstyles:IMAGE/1014`, 10 vertical frames of 60x40)
                    // with automatic procedural fallback when BYOA atlas is absent.
                    let mut drew_atlas_tile = false;
                    let flash_i = if g.demands_attention {
                        g.flash_intensity.clamp(0.0, 1.0) as f64
                    } else {
                        0.0
                    };
                    if let Some(ref strip) = tile_strip {
                        let frame_h = strip.h / 10;
                        if frame_h >= 16 && strip.w >= 16 {
                            let base_frame_idx = if g.active {
                                if ha > 0.35 { 4 } else { 3 }
                            } else if g.minimized_all {
                                if ha > 0.35 { 1 } else { 9 }
                            } else if ha > 0.35 {
                                1
                            } else {
                                0
                            };
                            draw_nine_slice_subrect(
                                f,
                                cr,
                                strip.w,
                                strip.h,
                                &strip.argb,
                                0,
                                base_frame_idx * frame_h,
                                strip.w,
                                frame_h,
                                bx,
                                by,
                                tile_w,
                                bh,
                                [6, 6, 6, 6],
                                0.96,
                            );
                            // Smooth 750ms orange attention pulse (or steady amber) cross-faded atop base tile!
                            if flash_i > 0.02 {
                                draw_nine_slice_subrect(
                                    f,
                                    cr,
                                    strip.w,
                                    strip.h,
                                    &strip.argb,
                                    0,
                                    6 * frame_h,
                                    strip.w,
                                    frame_h,
                                    bx,
                                    by,
                                    tile_w,
                                    bh,
                                    [6, 6, 6, 6],
                                    0.96 * flash_i,
                                );
                            }
                            drew_atlas_tile = true;
                        }
                    }

                    if !drew_atlas_tile {
                        // Tile fill color: pulsing orange attention flash / active sapphire glow / smooth hover blend
                        let (fr, fg, fb, fa) = if flash_i > 0.02 {
                            (0.98, 0.52, 0.12, 0.22 + 0.62 * flash_i)
                        } else if g.active {
                            (0.76, 0.90, 1.0, 0.44 + ha * 0.10)
                        } else if g.minimized_all {
                            (0.32, 0.44, 0.58, 0.18 + ha * 0.16)
                        } else {
                            (0.55, 0.72, 0.88, 0.24 + ha * 0.14)
                        };

                        path_rounded_rect(f, cr, bx, by, tile_w, bh, 3.0);
                        (f.set_rgba)(cr, fr, fg, fb, fa);
                        (f.fill_preserve)(cr);
                        (f.set_rgba)(cr, 0.92, 0.97, 1.0, if g.active { 0.84 } else { 0.54 + ha * 0.28 });
                        (f.set_lw)(cr, 1.1);
                        (f.stroke)(cr);
                    }

                    // TB2-05 + TB2-07: Cursor-following multi-ring radial Hot-Track spotlight colored by live dominant RGB!
                    if ha > 0.01 && !g.demands_attention {
                        let hx = (pointer.x - bar_x as f64).clamp(bx + 8.0, bx + tile_w - 8.0);
                        let hy = by + bh * 0.78;
                        (f.save)(cr);
                        path_rounded_rect(f, cr, bx + 1.0, by + 1.0, tile_w - 2.0, bh - 2.0, 2.5);
                        (f.clip)(cr);
                        for &(rad, strength) in &[(34.0, 0.18), (22.0, 0.26), (12.0, 0.34)] {
                            draw_circle(
                                f,
                                cr,
                                hx,
                                hy,
                                rad,
                                (
                                    (eff_accent.0 * 0.65 + 0.35).min(1.0),
                                    (eff_accent.1 * 0.65 + 0.35).min(1.0),
                                    (eff_accent.2 * 0.65 + 0.35).min(1.0),
                                    strength * ha,
                                ),
                            );
                        }
                        (f.restore)(cr);
                    }

                    if !drew_atlas_tile {
                        // Top glossy half-specular highlight (procedural fallback only; strip already carries specular)
                        path_rounded_rect(f, cr, bx + 1.5, by + 1.5, tile_w - 3.0, bh * 0.44, 2.0);
                        (f.set_rgba)(cr, 1.0, 1.0, 1.0, if g.active { 0.28 } else { 0.14 + ha * 0.10 });
                        (f.fill)(cr);
                    }

                    // Taskbar Progress Bar overlay (TB2-19: Win7 green / amber paused / red error / animated indeterminate shimmer)
                    if g.progress.kind != TaskbarProgressKind::None {
                        let (pr, pg, pb) = match g.progress.kind {
                            TaskbarProgressKind::Normal | TaskbarProgressKind::Indeterminate => (0.16, 0.82, 0.28),
                            TaskbarProgressKind::Paused => (0.94, 0.76, 0.14),
                            TaskbarProgressKind::Error => (0.92, 0.22, 0.18),
                            TaskbarProgressKind::None => (0.0, 0.0, 0.0),
                        };
                        if g.progress.kind == TaskbarProgressKind::Indeterminate {
                            // Animated Win7 green sweeping shimmer band across tile interior
                            let t = ((now_ms % 1500) as f64) / 1500.0;
                            let inner_w = (tile_w - 4.0).max(8.0);
                            let band_w = (inner_w * 0.42).max(12.0);
                            let sx = bx + 2.0 - band_w + t * (inner_w + band_w);
                            (f.save)(cr);
                            path_rounded_rect(f, cr, bx + 2.0, by + 2.0, inner_w, bh - 4.0, 2.0);
                            (f.clip)(cr);
                            (f.set_rgba)(cr, pr, pg, pb, 0.22);
                            (f.rect)(cr, bx + 2.0, by + 2.0, inner_w, bh - 4.0);
                            (f.fill)(cr);
                            path_rounded_rect(f, cr, sx, by + 2.0, band_w, bh - 4.0, 2.0);
                            (f.set_rgba)(cr, pr, pg, pb, 0.54);
                            (f.fill)(cr);
                            path_rounded_rect(f, cr, sx + band_w * 0.25, by + 2.0, band_w * 0.5, bh - 4.0, 2.0);
                            (f.set_rgba)(cr, 0.64, 1.0, 0.70, 0.42);
                            (f.fill)(cr);
                            (f.restore)(cr);
                        } else {
                            let frac = g.progress.fraction.clamp(0.05, 1.0) as f64;
                            path_rounded_rect(f, cr, bx + 2.0, by + 2.0, (tile_w - 4.0) * frac, bh - 4.0, 2.0);
                            (f.set_rgba)(cr, pr, pg, pb, 0.48);
                            (f.fill)(cr);
                        }
                    }
                } else {
                    // Authentic Win7 Superbar Pinned Unrunning Tile:
                    // ZERO left/right borders when unhovered (pure floating icon on taskbar glass).
                    // Cursor-following dominant-color Hot-Track glow + soft tapered vertical side borders
                    // fade in smoothly ONLY on hover (`ha > 0.01`, starting cleanly at 0.0)!
                    let side_alpha = pinned_tile_side_border_alpha(ha as f32) as f64;
                    if side_alpha > 0.0 {
                        let hx = (pointer.x - bar_x as f64).clamp(bx + 8.0, bx + bw - 8.0);
                        let hy = by + bh * 0.76;
                        (f.save)(cr);
                        path_rounded_rect(f, cr, bx + 1.0, by + 1.0, bw - 2.0, bh - 2.0, 3.0);
                        (f.clip)(cr);
                        for &(rad, strength) in &[(32.0, 0.16), (20.0, 0.26), (11.0, 0.34)] {
                            draw_circle(f, cr, hx, hy, rad, (eff_accent.0, eff_accent.1, eff_accent.2, strength * ha));
                        }
                        (f.restore)(cr);
                        let edge_stops = [
                            (0.00, 0.94, 0.98, 1.0, 0.0),
                            (0.18, 0.94, 0.98, 1.0, side_alpha),
                            (0.82, 0.94, 0.98, 1.0, side_alpha),
                            (1.00, 0.94, 0.98, 1.0, 0.0),
                        ];
                        (f.new_path)(cr);
                        (f.move_to)(cr, bx + 0.5, by + 2.0);
                        (f.line_to)(cr, bx + 0.5, by + bh - 2.0);
                        (f.move_to)(cr, bx + bw - 0.5, by + 2.0);
                        (f.line_to)(cr, bx + bw - 0.5, by + bh - 2.0);
                        stroke_linear_gradient(f, cr, 0.0, by + 2.0, 0.0, by + bh - 2.0, 1.0, &edge_stops, false);
                    }
                }

                // Real Aero7-Glass / BYOA app icon inside tile (graceful monogram fallback only if missing)
                let (ix, iy) = if g.compact_icon_only {
                    (bx + (bw - icon_sz) * 0.5 - if g.window_count() >= 2 { 2.0 } else { 0.0 }, by + (bh - icon_sz) * 0.5)
                } else {
                    (bx + 7.0, by + (bh - icon_sz) * 0.5)
                };
                if let Some(ref ic) = cached_icon {
                    let draw_w = ic.w.min(icon_sz_i) as f64;
                    let draw_h = ic.h.min(icon_sz_i) as f64;
                    let ox = ix + (icon_sz - draw_w) * 0.5;
                    let oy = iy + (icon_sz - draw_h) * 0.5;
                    draw_argb32_surface(f, cr, ic.w, ic.h, &ic.argb, ox, oy, draw_w, draw_h, 1.0);
                } else {
                    let fb_sz = if small { 20.0 } else { 26.0 };
                    let fx = ix + (icon_sz - fb_sz) * 0.5;
                    let fy = iy + (icon_sz - fb_sz) * 0.5;
                    path_rounded_rect(f, cr, fx, fy, fb_sz, fb_sz, 4.0);
                    (f.set_rgba)(cr, eff_accent.0, eff_accent.1, eff_accent.2, 0.95);
                    (f.fill_preserve)(cr);
                    (f.set_rgba)(cr, 1.0, 1.0, 1.0, 0.78);
                    (f.set_lw)(cr, 1.0);
                    (f.stroke)(cr);
                    let mono: String = g.label.chars().take(1).collect::<String>().to_uppercase();
                    draw_pango_aligned(
                        f,
                        cr,
                        &mono,
                        "Segoe UI, Sans Bold 9",
                        fx,
                        fy + if small { 2.0 } else { 4.0 },
                        fb_sz as i32,
                        1,
                        (1.0, 1.0, 1.0, 0.98),
                    );
                }

                // TB2-20: Bottom-right 16x16 Win7 Overlay Icon or numeric badge count!
                if let Some(ref ov_name) = g.overlay_icon_name {
                    if let Some(ov_ic) = load_theme_icon(ov_name, 16) {
                        draw_argb32_surface(
                            f,
                            cr,
                            ov_ic.w,
                            ov_ic.h,
                            &ov_ic.argb,
                            ix + icon_sz - 14.0,
                            iy + icon_sz - 14.0,
                            16.0,
                            16.0,
                            1.0,
                        );
                    }
                } else if g.overlay_badge_count > 0 {
                    let bcx = ix + icon_sz - 5.0;
                    let bcy = iy + icon_sz - 5.0;
                    draw_circle(f, cr, bcx, bcy, 8.5, (0.98, 0.99, 1.0, 0.92));
                    draw_circle(f, cr, bcx, bcy, 7.2, (0.86, 0.16, 0.12, 0.98));
                    let btxt = if g.overlay_badge_count > 99 {
                        "99+".to_string()
                    } else {
                        g.overlay_badge_count.to_string()
                    };
                    draw_pango_aligned(
                        f,
                        cr,
                        &btxt,
                        "Segoe UI, Sans Bold 7",
                        bcx - 8.0,
                        bcy - 5.5,
                        16,
                        1,
                        (1.0, 1.0, 1.0, 0.99),
                    );
                }

                // Label for NeverCombine / expanded tiles (ADR-0003 pure 9pt @ ClearType DPI)
                if !g.compact_icon_only && g.rect.size.w >= 92 {
                    draw_glass_text(
                        f,
                        cr,
                        &g.label,
                        "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 9",
                        ix + icon_sz + 6.0,
                        by + (bh - 18.0) * 0.5,
                        (g.rect.size.w - icon_sz as i32 - 20).max(28),
                        0,
                    );
                }
            }

            // ================================================================
            // Win7 System Tray (Horizontal Bottom/Top OR Vertical Left/Right)
            // ================================================================
            if vertical {
                let cx = w as f64 * 0.5;
                let chev_cy = (h - 166) as f64;
                let pwr_cy = (h - 137) as f64;
                let net_cy = (h - 107) as f64;
                let vol_cy = (h - 77) as f64;
                for (key, yc) in [
                    ("tray_chevron", chev_cy),
                    (if tray.has_battery { "tray_battery" } else { "tray_action_center" }, pwr_cy),
                    (if tray.net_wifi { "tray_network_wifi" } else { "tray_network_wired" }, net_cy),
                    (if tray.muted || tray.volume_pct == 0 { "tray_volume_muted" } else { "tray_volume_high" }, vol_cy),
                ] {
                    if let Some(sp) = load_atlas_sprite(key, 20, 20) {
                        draw_argb32_surface(f, cr, sp.w, sp.h, &sp.argb, cx - 10.0, yc - 10.0, 20.0, 20.0, 0.96);
                    }
                }
                draw_glass_text(f, cr, &t_line, "Segoe UI, Sans 9", 2.0, (h - 58) as f64, w - 4, 1);
                draw_glass_text(f, cr, &d_line, "Segoe UI, Sans 7.2", 2.0, (h - 38) as f64, w - 4, 1);
                // Bottom horizontal Show Desktop glass strip (15px tall)
                (f.set_rgba)(cr, 0.92, 0.97, 1.0, 0.56);
                (f.set_lw)(cr, 1.0);
                (f.move_to)(cr, 2.0, (h - 15) as f64);
                (f.line_to)(cr, (w - 2) as f64, (h - 15) as f64);
                (f.stroke)(cr);
                return;
            }
            let cy = h as f64 * 0.5;
            let clock_x0 = (w - 108).max(160) as f64;
            let vol_cx = clock_x0 - 15.0;
            let net_cx = vol_cx - 30.0;
            let pwr_cx = net_cx - 30.0;
            let chev_cx = pwr_cx - 28.0;

            // 1. Overflow chevron `^` + subtle SNI count dot (real Win7 `tray-chevron-*.png` when present)
            if let Some(ref sp) = chev_sp {
                draw_nine_slice(
                    f,
                    cr,
                    sp.w,
                    sp.h,
                    &sp.argb,
                    chev_cx - 12.0,
                    cy - 12.0,
                    24.0,
                    24.0,
                    [4, 4, 4, 4],
                    0.96,
                );
            } else if let Some(sp) = load_atlas_sprite("tray_chevron", 20, 20) {
                draw_argb32_surface(f, cr, sp.w, sp.h, &sp.argb, chev_cx - 10.0, cy - 10.0, 20.0, 20.0, 0.96);
            } else {
                (f.set_rgba)(cr, 0.96, 0.99, 1.0, 0.90);
                (f.set_lw)(cr, 1.8);
                (f.move_to)(cr, chev_cx - 4.5, cy + 2.0);
                (f.line_to)(cr, chev_cx, cy - 3.0);
                (f.line_to)(cr, chev_cx + 4.5, cy + 2.0);
                (f.stroke)(cr);
            }
            if tray.sni_count > 0 {
                draw_circle(f, cr, chev_cx + 6.5, cy - 5.5, 3.0, (0.28, 0.84, 1.0, 0.95));
            }

            // 2. Power / Action Center icon (Atlas white-glyph sprite + unread badge)
            let pwr_key = if tray.has_battery { "tray_battery" } else { "tray_action_center" };
            if let Some(sp) = load_atlas_sprite(pwr_key, 20, 20) {
                draw_argb32_surface(f, cr, sp.w, sp.h, &sp.argb, pwr_cx - 10.0, cy - 10.0, 20.0, 20.0, 0.96);
            } else if tray.has_battery {
                (f.rect)(cr, pwr_cx - 5.0, cy - 6.0, 10.0, 13.0);
                (f.set_rgba)(cr, 0.95, 0.98, 1.0, 0.90);
                (f.set_lw)(cr, 1.3);
                (f.stroke)(cr);
                (f.rect)(cr, pwr_cx - 2.5, cy - 8.5, 5.0, 2.5);
                (f.fill)(cr);
                let fill_h = (9.0 * (tray.battery_pct.min(100) as f64 / 100.0)).max(1.5);
                (f.rect)(cr, pwr_cx - 3.0, cy + 5.0 - fill_h, 6.0, fill_h);
                (f.set_rgba)(cr, 0.45, 0.96, 0.55, 0.95);
                (f.fill)(cr);
            } else {
                (f.set_rgba)(cr, 0.95, 0.98, 1.0, 0.92);
                (f.set_lw)(cr, 1.5);
                (f.move_to)(cr, pwr_cx - 4.5, cy + 7.0);
                (f.line_to)(cr, pwr_cx - 4.5, cy - 6.5);
                (f.stroke)(cr);
                (f.rect)(cr, pwr_cx - 4.0, cy - 6.5, 10.0, 7.0);
                (f.set_rgba)(cr, 0.94, 0.98, 1.0, 0.88);
                (f.fill)(cr);
            }
            if tray.unread_notifications > 0 {
                draw_circle(f, cr, pwr_cx + 6.0, cy + 5.0, 3.5, (1.0, 0.72, 0.14, 0.98));
            }

            // 3. Network icon (Atlas white-glyph Ethernet/Wi-Fi sprite)
            let net_key = if tray.net_wifi { "tray_network_wifi" } else { "tray_network_wired" };
            if let Some(sp) = load_atlas_sprite(net_key, 20, 20) {
                let net_a = if tray.net_connected { 0.96 } else { 0.55 };
                draw_argb32_surface(f, cr, sp.w, sp.h, &sp.argb, net_cx - 10.0, cy - 10.0, 20.0, 20.0, net_a);
            } else if tray.net_wifi {
                for i in 0..4 {
                    let bh = 3.5 + (i as f64) * 2.8;
                    (f.rect)(cr, net_cx - 8.5 + (i as f64) * 4.5, cy + 6.5 - bh, 3.0, bh);
                    (f.set_rgba)(cr, 0.95, 0.99, 1.0, if tray.net_connected { 0.92 } else { 0.40 });
                    (f.fill)(cr);
                }
            } else {
                (f.rect)(cr, net_cx - 7.5, cy - 6.0, 15.0, 10.0);
                (f.set_rgba)(cr, 0.94, 0.98, 1.0, if tray.net_connected { 0.92 } else { 0.45 });
                (f.set_lw)(cr, 1.4);
                (f.stroke)(cr);
                (f.rect)(cr, net_cx - 3.5, cy + 4.5, 7.0, 2.5);
                (f.fill)(cr);
            }
            if !tray.net_connected {
                draw_circle(f, cr, net_cx + 6.0, cy + 5.0, 3.5, (0.94, 0.24, 0.18, 0.98));
            }

            // 4. Volume Speaker icon (Atlas white-glyph speaker sprite)
            let vol_key = if tray.muted || tray.volume_pct == 0 { "tray_volume_muted" } else { "tray_volume_high" };
            if let Some(sp) = load_atlas_sprite(vol_key, 20, 20) {
                draw_argb32_surface(f, cr, sp.w, sp.h, &sp.argb, vol_cx - 10.0, cy - 10.0, 20.0, 20.0, 0.96);
            } else {
                (f.set_rgba)(cr, 0.95, 0.99, 1.0, 0.94);
                (f.rect)(cr, vol_cx - 8.0, cy - 3.0, 4.5, 6.0);
                (f.fill)(cr);
                (f.move_to)(cr, vol_cx - 3.5, cy - 3.0);
                (f.line_to)(cr, vol_cx + 1.5, cy - 7.0);
                (f.line_to)(cr, vol_cx + 1.5, cy + 7.0);
                (f.line_to)(cr, vol_cx - 3.5, cy + 3.0);
                (f.close_path)(cr);
                (f.fill)(cr);
                if tray.muted || tray.volume_pct == 0 {
                    (f.set_rgba)(cr, 1.0, 0.30, 0.24, 0.98);
                    (f.set_lw)(cr, 1.8);
                    (f.move_to)(cr, vol_cx + 4.0, cy - 3.5);
                    (f.line_to)(cr, vol_cx + 9.5, cy + 3.5);
                    (f.move_to)(cr, vol_cx + 9.5, cy - 3.5);
                    (f.line_to)(cr, vol_cx + 4.0, cy + 3.5);
                    (f.stroke)(cr);
                } else {
                    (f.set_rgba)(cr, 0.92, 0.97, 1.0, 0.88);
                    (f.set_lw)(cr, 1.4);
                    (f.new_sub_path)(cr);
                    (f.arc)(cr, vol_cx + 1.5, cy, 4.2, -0.7, 0.7);
                    (f.stroke)(cr);
                    if tray.volume_pct >= 45 {
                        (f.new_sub_path)(cr);
                        (f.arc)(cr, vol_cx + 1.5, cy, 7.5, -0.75, 0.75);
                        (f.stroke)(cr);
                    }
                }
            }

            // 5. Win7 2-line System Clock (ADR-0003 pure 9pt @ ClearType 120 DPI)
            if small {
                draw_glass_text(f, cr, &t_line, "Segoe UI, Sans 9", clock_x0, cy - 9.0, 88, 1);
            } else {
                draw_glass_text(f, cr, &t_line, "Segoe UI, Sans 9", clock_x0, 5.0, 88, 1);
                draw_glass_text(f, cr, &d_line, "Segoe UI, Sans 8.5", clock_x0, 24.0, 88, 1);
            }

            // 6. Phase 2 B.3: Real Win7 9-slice Show Desktop button (`show-desktop-{normal,hover}.png`, 17x40)
            let sd_x = (w - 15).max(0) as f64;
            if let Some(ref sd) = show_desktop_sp {
                draw_nine_slice(
                    f,
                    cr,
                    sd.w,
                    sd.h,
                    &sd.argb,
                    sd_x,
                    0.0,
                    15.0,
                    h as f64,
                    [4, 4, 6, 6],
                    0.96,
                );
            } else if show_desktop_hovered {
                (f.rect)(cr, sd_x + 0.5, 1.0, 14.0, (h - 2) as f64);
                (f.set_rgba)(cr, 0.84, 0.94, 1.0, 0.28);
                (f.fill_preserve)(cr);
                (f.set_rgba)(cr, 0.96, 0.99, 1.0, 0.78);
                (f.set_lw)(cr, 1.0);
                (f.stroke)(cr);
            }
        });

        self.last_bar_sig = sig;
        self.bar_buf.as_ref()
    }

    /// Render titles, hover borders, crimson `x` close buttons & MPRIS controls for the Aero Peek bar.
    pub fn peek_bar_overlay(
        &mut self,
        layout: &PeekBarLayout,
        mpris_playing: bool,
    ) -> Option<&MemoryRenderBuffer> {
        let mut sig = format!(
            "{}x{}|{}|{}|",
            layout.bar_rect.size.w, layout.bar_rect.size.h, layout.compact_list as u8, mpris_playing as u8
        );
        for c in &layout.cards {
            sig.push_str(&format!(
                "{}:{}:{}|",
                c.hovered as u8, c.close_hovered as u8, c.title
            ));
        }
        if sig == self.last_peek_sig && self.peek_buf.is_some() {
            return self.peek_buf.as_ref();
        }
        let bx = layout.bar_rect.loc.x;
        let by = layout.bar_rect.loc.y;
        let w = layout.bar_rect.size.w;
        let h = layout.bar_rect.size.h;

        let peek_hover_sp = load_atlas_sprite_native("peek-card-hover");
        let peek_close_norm = load_atlas_sprite_native("peek-close-normal");
        let peek_close_hov = load_atlas_sprite_native("peek-close-hover");

        self.peek_buf = render_to_memory_buffer(w, h, |f, cr| unsafe {
            for c in &layout.cards {
                let lx = (c.card_rect.loc.x - bx) as f64;
                let ly = (c.card_rect.loc.y - by) as f64;
                let cw = c.card_rect.size.w as f64;
                let ch = c.card_rect.size.h as f64;

                if c.hovered {
                    if let Some(ref sp) = peek_hover_sp {
                        draw_nine_slice(f, cr, sp.w, sp.h, &sp.argb, lx, ly, cw, ch, [8, 8, 8, 8], 0.96);
                    } else {
                        path_rounded_rect(f, cr, lx, ly, cw, ch, 5.0);
                        (f.set_rgba)(cr, 0.72, 0.90, 1.0, 0.24);
                        (f.fill_preserve)(cr);
                        (f.set_rgba)(cr, 0.92, 0.98, 1.0, 0.82);
                        (f.set_lw)(cr, 1.2);
                        (f.stroke)(cr);
                    }
                }

                // Title
                draw_glass_text(
                    f,
                    cr,
                    &c.title,
                    "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 8.8",
                    lx + 8.0,
                    ly + 5.0,
                    (c.card_rect.size.w - 38).max(40),
                    0,
                );

                // Crimson Win7 close button `x` (real `peek-close-{normal,hover}.png` when present)
                let clx = (c.close_rect.loc.x - bx) as f64;
                let cly = (c.close_rect.loc.y - by) as f64;
                let close_sp = if c.close_hovered {
                    peek_close_hov.as_ref().or(peek_close_norm.as_ref())
                } else {
                    peek_close_norm.as_ref()
                };
                if let Some(sp) = close_sp {
                    let dw = 18.0;
                    let dh = 18.0;
                    if c.close_hovered {
                        path_rounded_rect(f, cr, clx, cly, dw, dh, 3.0);
                        (f.set_rgba)(cr, 0.94, 0.24, 0.16, 0.92);
                        (f.fill)(cr);
                    }
                    let gx = clx + (dw - sp.w as f64) * 0.5;
                    let gy = cly + (dh - sp.h as f64) * 0.5;
                    draw_argb32_surface(f, cr, sp.w, sp.h, &sp.argb, gx, gy, sp.w as f64, sp.h as f64, 0.98);
                } else {
                    path_rounded_rect(f, cr, clx, cly, 18.0, 18.0, 3.0);
                    if c.close_hovered {
                        (f.set_rgba)(cr, 0.96, 0.24, 0.16, 0.96);
                    } else {
                        (f.set_rgba)(cr, 0.78, 0.20, 0.16, 0.76);
                    }
                    (f.fill_preserve)(cr);
                    (f.set_rgba)(cr, 1.0, 0.95, 0.95, 0.78);
                    (f.set_lw)(cr, 1.0);
                    (f.stroke)(cr);
                    (f.set_rgba)(cr, 1.0, 1.0, 1.0, 0.96);
                    (f.set_lw)(cr, 1.8);
                    (f.move_to)(cr, clx + 5.0, cly + 5.0);
                    (f.line_to)(cr, clx + 13.0, cly + 13.0);
                    (f.move_to)(cr, clx + 13.0, cly + 5.0);
                    (f.line_to)(cr, clx + 5.0, cly + 13.0);
                    (f.stroke)(cr);
                }
            }

            // Optional MPRIS Media Transport Controls
            let draw_btn = |r: smithay::utils::Rectangle<i32, Logical>, glyph: &str| {
                let lx = (r.loc.x - bx) as f64;
                let ly = (r.loc.y - by) as f64;
                path_rounded_rect(f, cr, lx, ly, r.size.w as f64, r.size.h as f64, 4.0);
                (f.set_rgba)(cr, 0.85, 0.94, 1.0, 0.26);
                (f.fill_preserve)(cr);
                (f.set_rgba)(cr, 0.96, 0.99, 1.0, 0.70);
                (f.set_lw)(cr, 1.0);
                (f.stroke)(cr);
                draw_glass_text(f, cr, glyph, "Segoe UI, Sans Bold 9.5", lx, ly + 3.5, r.size.w, 1);
            };
            if let Some(r) = layout.mpris_prev {
                draw_btn(r, "⏮");
            }
            if let Some(r) = layout.mpris_play {
                draw_btn(r, if mpris_playing { "⏸" } else { "▶" });
            }
            if let Some(r) = layout.mpris_next {
                draw_btn(r, "⏭");
            }
        });
        self.last_peek_sig = sig;
        self.peek_buf.as_ref()
    }

    /// Render right-click Jump List or Taskbar Context Menu overlay.
    pub fn taskbar_popup_overlay(&mut self, menu: &TaskbarPopupMenu) -> Option<&MemoryRenderBuffer> {
        let mut sig = format!(
            "{}|{}x{}|{:?}|",
            menu.is_jump_list as u8, menu.rect.size.w, menu.rect.size.h, menu.hovered_idx
        );
        for it in &menu.items {
            let pin_flag = match it.pin_toggle {
                None => 0u8,
                Some((_, _, false)) => 1,
                Some((_, _, true)) => 2,
            };
            sig.push_str(&format!(
                "{}:{}:{}:{}|",
                it.checked as u8, it.is_header as u8, pin_flag, it.label
            ));
        }
        if sig == self.last_tb_menu_sig && self.tb_menu_buf.is_some() {
            return self.tb_menu_buf.as_ref();
        }
        let w = menu.rect.size.w;
        let h = menu.rect.size.h;
        self.tb_menu_buf = render_to_memory_buffer(w, h, |f, cr| unsafe {
            if menu.is_jump_list {
                // Classic Win7 Jump List white card inside frosted glass shell
                path_rounded_rect(f, cr, 6.0, 6.0, w as f64 - 12.0, h as f64 - 12.0, 4.0);
                (f.set_rgba)(cr, 0.985, 0.992, 1.0, 0.97);
                (f.fill_preserve)(cr);
                (f.set_rgba)(cr, 0.48, 0.62, 0.78, 0.85);
                (f.set_lw)(cr, 1.0);
                (f.stroke)(cr);
            } else {
                (f.rect)(cr, 0.5, 0.5, w as f64 - 1.0, h as f64 - 1.0);
                (f.set_rgba)(cr, 0.955, 0.958, 0.965, 0.985);
                (f.fill_preserve)(cr);
                (f.set_rgba)(cr, 0.56, 0.58, 0.62, 0.96);
                (f.set_lw)(cr, 1.0);
                (f.stroke)(cr);
                (f.rect)(cr, 28.0, 2.0, 1.0, h as f64 - 4.0);
                (f.set_rgba)(cr, 0.84, 0.86, 0.88, 0.92);
                (f.fill)(cr);
            }

            for (idx, it) in menu.items.iter().enumerate() {
                let ry = (TaskbarPopupMenu::PAD_Y + (idx as i32) * TaskbarPopupMenu::ROW_H) as f64;
                if it.is_header {
                    draw_pango_text(
                        f,
                        cr,
                        &it.label,
                        "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans Bold 9.2",
                        16.0,
                        ry + 5.0,
                        w - 30,
                        (0.10, 0.32, 0.62, 0.98),
                    );
                    (f.rect)(cr, 16.0, ry + 24.0, w as f64 - 32.0, 1.0);
                    (f.set_rgba)(cr, 0.78, 0.86, 0.95, 0.90);
                    (f.fill)(cr);
                    continue;
                }
                if menu.hovered_idx == Some(idx) {
                    let pad_x = if menu.is_jump_list { 10.0 } else { 3.0 };
                    path_rounded_rect(f, cr, pad_x, ry + 1.0, w as f64 - pad_x * 2.0, TaskbarPopupMenu::ROW_H as f64 - 2.0, 3.0);
                    (f.set_rgba)(cr, 0.78, 0.90, 1.0, 0.88);
                    (f.fill_preserve)(cr);
                    (f.set_rgba)(cr, 0.45, 0.72, 0.96, 0.95);
                    (f.set_lw)(cr, 1.0);
                    (f.stroke)(cr);
                }
                if it.checked {
                    draw_pango_text(
                        f,
                        cr,
                        "✓",
                        "Segoe UI, Sans Bold 9.5",
                        9.0,
                        ry + 4.0,
                        18,
                        (0.08, 0.34, 0.66, 0.98),
                    );
                }
                let text_x = if menu.is_jump_list { 20.0 } else { 36.0 };
                let right_pad = if it.pin_toggle.is_some() { 38 } else { 12 };
                draw_pango_text(
                    f,
                    cr,
                    &it.label,
                    "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 9.1",
                    text_x,
                    ry + 5.0,
                    (w - text_x as i32 - right_pad).max(32),
                    (0.08, 0.11, 0.16, 0.98),
                );
                if let Some((_, _, pinned)) = &it.pin_toggle {
                    let row_hov = menu.hovered_idx == Some(idx);
                    if *pinned || row_hov {
                        let pcx = w as f64 - 22.0;
                        let pcy = ry + TaskbarPopupMenu::ROW_H as f64 * 0.5;
                        if row_hov {
                            path_rounded_rect(f, cr, w as f64 - 33.0, ry + 3.0, 22.0, TaskbarPopupMenu::ROW_H as f64 - 6.0, 3.0);
                            (f.set_rgba)(cr, 0.66, 0.84, 0.98, 0.88);
                            (f.fill_preserve)(cr);
                            (f.set_rgba)(cr, 0.28, 0.58, 0.88, 0.94);
                            (f.set_lw)(cr, 1.0);
                            (f.stroke)(cr);
                        }
                        if *pinned {
                            (f.set_rgba)(cr, 0.08, 0.40, 0.78, 0.96);
                            (f.rect)(cr, pcx - 3.0, pcy - 5.0, 6.0, 4.0);
                            (f.fill)(cr);
                            (f.set_lw)(cr, 1.6);
                            (f.move_to)(cr, pcx - 4.5, pcy - 1.0);
                            (f.line_to)(cr, pcx + 4.5, pcy - 1.0);
                            (f.move_to)(cr, pcx, pcy - 1.0);
                            (f.line_to)(cr, pcx, pcy + 5.5);
                            (f.stroke)(cr);
                        } else {
                            (f.set_rgba)(cr, 0.34, 0.46, 0.58, 0.88);
                            (f.set_lw)(cr, 1.3);
                            (f.rect)(cr, pcx - 2.5, pcy - 4.5, 5.0, 3.5);
                            (f.stroke)(cr);
                            (f.move_to)(cr, pcx - 4.0, pcy - 1.0);
                            (f.line_to)(cr, pcx + 4.0, pcy - 1.0);
                            (f.move_to)(cr, pcx, pcy - 1.0);
                            (f.line_to)(cr, pcx, pcy + 4.5);
                            (f.stroke)(cr);
                        }
                    }
                }
            }
        });
        self.last_tb_menu_sig = sig;
        self.tb_menu_buf.as_ref()
    }

    pub fn desktop_context_menu_overlay(
        &mut self,
        menu: &DesktopContextMenu,
        lang: Lang,
    ) -> Option<&MemoryRenderBuffer> {
        let key = (
            menu.hovered_idx,
            menu.target_icon.is_some(),
            menu.is_recycle_bin,
            menu.trash_has_items,
            menu.has_clipboard,
            menu.auto_arrange,
            menu.align_to_grid,
            menu.icon_size,
            lang,
        );
        if self.last_ctx_key == Some(key) && self.ctx_buf.is_some() {
            return self.ctx_buf.as_ref();
        }
        let w = CTX_MENU_W;
        let items = menu.items();
        let h = menu.menu_height();
        self.ctx_buf = render_to_memory_buffer(w, h, |f, cr| unsafe {
            (f.rect)(cr, 0.5, 0.5, w as f64 - 1.0, h as f64 - 1.0);
            (f.set_rgba)(cr, 0.95, 0.95, 0.95, 0.98);
            (f.fill_preserve)(cr);
            (f.set_rgba)(cr, 0.58, 0.58, 0.58, 0.96);
            (f.set_lw)(cr, 1.0);
            (f.stroke)(cr);

            (f.rect)(cr, 28.0, 2.0, 1.0, h as f64 - 4.0);
            (f.set_rgba)(cr, 0.84, 0.84, 0.84, 0.92);
            (f.fill)(cr);

            for (idx, (act, label_key)) in items.iter().enumerate() {
                let ry = (CTX_PAD_Y + (idx as i32) * CTX_ROW_H) as f64;
                let enabled = menu.is_item_enabled(*act);
                let checked = menu.is_item_checked(*act);
                if enabled && menu.hovered_idx == Some(idx) {
                    (f.rect)(cr, 3.0, ry + 1.0, w as f64 - 6.0, CTX_ROW_H as f64 - 2.0);
                    (f.set_rgba)(cr, 0.78, 0.90, 1.0, 0.88);
                    (f.fill_preserve)(cr);
                    (f.set_rgba)(cr, 0.45, 0.72, 0.96, 0.95);
                    (f.set_lw)(cr, 1.0);
                    (f.stroke)(cr);
                }
                if checked {
                    draw_pango_text(
                        f,
                        cr,
                        "✓",
                        "Segoe UI, Sans Bold 9.5",
                        9.0,
                        ry + 5.0,
                        18,
                        (0.08, 0.34, 0.66, 0.98),
                    );
                }
                let text_col = if enabled {
                    (0.08, 0.10, 0.14, 0.98)
                } else {
                    (0.54, 0.56, 0.60, 0.92)
                };
                draw_pango_text(
                    f,
                    cr,
                    t(lang, label_key),
                    "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 9.2",
                    36.0,
                    ry + 6.0,
                    w - 44,
                    text_col,
                );
            }
        });
        self.last_ctx_key = Some(key);
        self.ctx_buf.as_ref()
    }
}

/// Authentic Win7 Superbar hover-only side-border opacity for unrunning pinned shortcuts:
/// strictly `0.0` at rest (`hover_alpha <= 0.01`), scaling smoothly to `0.50` at full hover.
#[inline]
pub fn pinned_tile_side_border_alpha(hover_alpha: f32) -> f32 {
    let h = hover_alpha.clamp(0.0, 1.0);
    if h <= 0.01 { 0.0 } else { h * 0.50 }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_pinned_unrunning_tile_hides_side_borders_until_hovered() {
        assert_eq!(pinned_tile_side_border_alpha(0.0), 0.0);
        assert_eq!(pinned_tile_side_border_alpha(0.005), 0.0);
        assert_eq!(pinned_tile_side_border_alpha(-0.2), 0.0);
        let mid = pinned_tile_side_border_alpha(0.5);
        let full = pinned_tile_side_border_alpha(1.0);
        assert!(mid > 0.20 && mid < 0.30, "mid hover alpha={mid}");
        assert!((full - 0.50).abs() < 1e-5, "full hover alpha={full}");
    }

    #[test]
    fn test_clock_format_and_calendar_parts_valid() {
        let (time_s, date_s, min_key) = format_clock_lines();
        assert_eq!(time_s.len(), 5);
        assert!(time_s.contains(':'));
        assert_eq!(date_s.len(), 10);
        assert!(min_key > 0);

        let (h, m, s, year, mon, day) = local_calendar_parts();
        assert!(h <= 23 && m <= 59 && s <= 59);
        assert!(year >= 2020);
        assert!((1..=12).contains(&mon));
        assert!((1..=31).contains(&day));
    }
}

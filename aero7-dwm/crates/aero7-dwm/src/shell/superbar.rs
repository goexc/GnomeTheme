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
    utils::{Logical, Size},
};

use crate::shell::{
    cairo_util::{
        draw_circle, draw_glass_text, draw_pango_aligned, draw_pango_text, path_rounded_rect,
        render_to_memory_buffer,
    },
    desktop::{CTX_MENU_W, CTX_PAD_Y, CTX_ROW_H, DESKTOP_CTX_ITEMS, DesktopContextMenu},
    i18n::{Lang, t},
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
    last_ctx_key: Option<(Option<usize>, Lang)>,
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

    /// Render the Win7 Superbar overlay: grouped/stacked/pinned tiles + progress + tray icons + clock.
    pub fn taskbar_overlay(
        &mut self,
        out_size: Size<i32, Logical>,
        bar_y: i32,
        bar_h: i32,
        settings: &AeroSettings,
        groups: &[TaskbarGroupButton],
        tray: &TrayRenderSummary,
    ) -> Option<&MemoryRenderBuffer> {
        let (t_line, d_line, min_key) = format_clock_lines();
        let mut sig = format!(
            "{}x{}|{}|{}|{}|{}|{}|{}|{}|{}|{}|",
            out_size.w,
            bar_h,
            min_key,
            settings.small_icons as u8,
            tray.volume_pct,
            tray.muted as u8,
            tray.net_connected as u8,
            tray.net_wifi as u8,
            tray.battery_pct,
            tray.sni_count,
            tray.unread_notifications,
        );
        for g in groups {
            sig.push_str(&format!(
                "{}:{}:{}:{}:{}:{}:{}:{}:{:.2}:{}|",
                g.rect.loc.x,
                g.rect.size.w,
                g.window_count(),
                g.active as u8,
                g.hovered as u8,
                g.minimized_all as u8,
                g.demands_attention as u8,
                g.progress.kind as u8,
                g.progress.fraction,
                g.label
            ));
        }
        if sig == self.last_bar_sig && self.bar_buf.is_some() {
            return self.bar_buf.as_ref();
        }

        let w = out_size.w.max(320);
        let h = bar_h.max(36);
        let small = settings.small_icons;

        self.bar_buf = render_to_memory_buffer(w, h, |f, cr| unsafe {
            for g in groups {
                let bx = g.rect.loc.x as f64;
                let by = (g.rect.loc.y - bar_y).max(2) as f64;
                let bw = g.rect.size.w as f64;
                let bh = g.rect.size.h as f64;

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

                    // Tile fill color: orange attention flash / active sapphire glow / hover hot-track
                    let (fr, fg, fb, fa) = if g.demands_attention {
                        (0.98, 0.52, 0.12, 0.78)
                    } else if g.active {
                        (0.76, 0.90, 1.0, 0.44)
                    } else if g.hovered {
                        (
                            (g.accent_rgb.0 * 0.45 + 0.50).min(1.0),
                            (g.accent_rgb.1 * 0.45 + 0.55).min(1.0),
                            (g.accent_rgb.2 * 0.45 + 0.60).min(1.0),
                            0.38,
                        )
                    } else if g.minimized_all {
                        (0.32, 0.44, 0.58, 0.18)
                    } else {
                        (0.55, 0.72, 0.88, 0.24)
                    };

                    path_rounded_rect(f, cr, bx, by, tile_w, bh, 3.0);
                    (f.set_rgba)(cr, fr, fg, fb, fa);
                    (f.fill_preserve)(cr);
                    (f.set_rgba)(cr, 0.92, 0.97, 1.0, if g.active { 0.84 } else { 0.54 });
                    (f.set_lw)(cr, 1.1);
                    (f.stroke)(cr);

                    // Top glossy half-specular highlight
                    path_rounded_rect(f, cr, bx + 1.5, by + 1.5, tile_w - 3.0, bh * 0.44, 2.0);
                    (f.set_rgba)(cr, 1.0, 1.0, 1.0, if g.active { 0.28 } else { 0.14 });
                    (f.fill)(cr);

                    // Taskbar Progress Bar overlay (Win7 green / amber paused / red error)
                    if g.progress.kind != TaskbarProgressKind::None {
                        let frac = g.progress.fraction.clamp(0.05, 1.0) as f64;
                        let (pr, pg, pb) = match g.progress.kind {
                            TaskbarProgressKind::Normal => (0.16, 0.82, 0.28),
                            TaskbarProgressKind::Paused => (0.94, 0.76, 0.14),
                            TaskbarProgressKind::Error => (0.92, 0.22, 0.18),
                            TaskbarProgressKind::None => (0.0, 0.0, 0.0),
                        };
                        path_rounded_rect(f, cr, bx + 2.0, by + 2.0, (tile_w - 4.0) * frac, bh - 4.0, 2.0);
                        (f.set_rgba)(cr, pr, pg, pb, 0.48);
                        (f.fill)(cr);
                    }
                } else {
                    // M17.3 Pinned Unrunning Tile: subtle vertical glass edges + radial hot-track on hover
                    if g.hovered {
                        path_rounded_rect(f, cr, bx, by, bw, bh, 3.0);
                        (f.set_rgba)(cr, g.accent_rgb.0, g.accent_rgb.1, g.accent_rgb.2, 0.34);
                        (f.fill_preserve)(cr);
                        (f.set_rgba)(cr, 0.94, 0.98, 1.0, 0.65);
                        (f.set_lw)(cr, 1.0);
                        (f.stroke)(cr);
                    } else {
                        (f.set_rgba)(cr, 1.0, 1.0, 1.0, 0.18);
                        (f.set_lw)(cr, 1.0);
                        (f.move_to)(cr, bx + 0.5, by + 4.0);
                        (f.line_to)(cr, bx + 0.5, by + bh - 4.0);
                        (f.move_to)(cr, bx + bw - 0.5, by + 4.0);
                        (f.line_to)(cr, bx + bw - 0.5, by + bh - 4.0);
                        (f.stroke)(cr);
                    }
                }

                // App icon badge inside tile
                let icon_sz = if small { 20.0 } else { 26.0 };
                let (ix, iy) = if g.compact_icon_only {
                    (bx + (bw - icon_sz) * 0.5 - if g.window_count() >= 2 { 2.0 } else { 0.0 }, by + (bh - icon_sz) * 0.5)
                } else {
                    (bx + 8.0, by + (bh - icon_sz) * 0.5)
                };
                path_rounded_rect(f, cr, ix, iy, icon_sz, icon_sz, 4.0);
                (f.set_rgba)(cr, g.accent_rgb.0, g.accent_rgb.1, g.accent_rgb.2, 0.95);
                (f.fill_preserve)(cr);
                (f.set_rgba)(cr, 1.0, 1.0, 1.0, 0.78);
                (f.set_lw)(cr, 1.0);
                (f.stroke)(cr);
                // Crisp monogram glyph inside icon tile
                let mono: String = g.label.chars().take(1).collect::<String>().to_uppercase();
                draw_pango_aligned(
                    f,
                    cr,
                    &mono,
                    if small { "Segoe UI, Sans Bold 8.5" } else { "Segoe UI, Sans Bold 10.5" },
                    ix,
                    iy + if small { 2.5 } else { 4.0 },
                    icon_sz as i32,
                    1,
                    (1.0, 1.0, 1.0, 0.98),
                );

                // Label for NeverCombine / expanded tiles
                if !g.compact_icon_only && g.rect.size.w >= 92 {
                    draw_glass_text(
                        f,
                        cr,
                        &g.label,
                        "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 9.2",
                        ix + icon_sz + 7.0,
                        by + (bh - 18.0) * 0.5,
                        (g.rect.size.w - icon_sz as i32 - 22).max(28),
                        0,
                    );
                }
            }

            // ================================================================
            // Win7 System Tray (Chevron ^ | Power | Network | Volume | Clock)
            // ================================================================
            let cy = h as f64 * 0.5;
            let clock_x0 = (w - 108).max(160) as f64;
            let vol_cx = clock_x0 - 15.0;
            let net_cx = vol_cx - 30.0;
            let pwr_cx = net_cx - 30.0;
            let chev_cx = pwr_cx - 28.0;

            // 1. Overflow chevron `^` + subtle SNI count dot
            (f.set_rgba)(cr, 0.96, 0.99, 1.0, 0.90);
            (f.set_lw)(cr, 1.8);
            (f.move_to)(cr, chev_cx - 4.5, cy + 2.0);
            (f.line_to)(cr, chev_cx, cy - 3.0);
            (f.line_to)(cr, chev_cx + 4.5, cy + 2.0);
            (f.stroke)(cr);
            if tray.sni_count > 0 {
                draw_circle(f, cr, chev_cx + 6.5, cy - 5.5, 3.0, (0.28, 0.84, 1.0, 0.95));
            }

            // 2. Power / Action Center icon (Battery or Flag + unread dot)
            if tray.has_battery {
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
                // Classic Win7 Action Center little flag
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

            // 3. Network icon (4 Wi-Fi signal bars or Ethernet monitor glyph)
            if tray.net_wifi {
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

            // 4. Volume Speaker icon + sound wave arcs (or crimson muted X)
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

            // 5. Win7 2-line System Clock (or 1-line in small-icons mode)
            if small {
                draw_glass_text(f, cr, &t_line, "Segoe UI, Sans 9.5", clock_x0, cy - 9.0, 88, 1);
            } else {
                draw_glass_text(f, cr, &t_line, "Segoe UI, Sans 9.5", clock_x0, 7.0, 88, 1);
                draw_glass_text(f, cr, &d_line, "Segoe UI, Sans 8.8", clock_x0, 25.0, 88, 1);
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
            "{}x{}|{}|",
            layout.bar_rect.size.w, layout.bar_rect.size.h, mpris_playing as u8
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

        self.peek_buf = render_to_memory_buffer(w, h, |f, cr| unsafe {
            for c in &layout.cards {
                let lx = (c.card_rect.loc.x - bx) as f64;
                let ly = (c.card_rect.loc.y - by) as f64;
                let cw = c.card_rect.size.w as f64;
                let ch = c.card_rect.size.h as f64;

                if c.hovered {
                    path_rounded_rect(f, cr, lx, ly, cw, ch, 5.0);
                    (f.set_rgba)(cr, 0.72, 0.90, 1.0, 0.24);
                    (f.fill_preserve)(cr);
                    (f.set_rgba)(cr, 0.92, 0.98, 1.0, 0.82);
                    (f.set_lw)(cr, 1.2);
                    (f.stroke)(cr);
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

                // Crimson Win7 close button `x`
                let clx = (c.close_rect.loc.x - bx) as f64;
                let cly = (c.close_rect.loc.y - by) as f64;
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
            sig.push_str(&format!("{}:{}:{}|", it.checked as u8, it.is_header as u8, it.label));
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
                draw_pango_text(
                    f,
                    cr,
                    &it.label,
                    "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 9.1",
                    text_x,
                    ry + 5.0,
                    w - text_x as i32 - 12,
                    (0.08, 0.11, 0.16, 0.98),
                );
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
        let key = (menu.hovered_idx, lang);
        if self.last_ctx_key == Some(key) && self.ctx_buf.is_some() {
            return self.ctx_buf.as_ref();
        }
        let w = CTX_MENU_W;
        let h = DesktopContextMenu::height();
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

            for (idx, (_, label_key)) in DESKTOP_CTX_ITEMS.iter().enumerate() {
                let ry = (CTX_PAD_Y + (idx as i32) * CTX_ROW_H) as f64;
                if menu.hovered_idx == Some(idx) {
                    (f.rect)(cr, 3.0, ry + 1.0, w as f64 - 6.0, CTX_ROW_H as f64 - 2.0);
                    (f.set_rgba)(cr, 0.78, 0.90, 1.0, 0.88);
                    (f.fill_preserve)(cr);
                    (f.set_rgba)(cr, 0.45, 0.72, 0.96, 0.95);
                    (f.set_lw)(cr, 1.0);
                    (f.stroke)(cr);
                }
                draw_pango_text(
                    f,
                    cr,
                    t(lang, label_key),
                    "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 9.2",
                    36.0,
                    ry + 6.0,
                    w - 44,
                    (0.08, 0.10, 0.14, 0.98),
                );
            }
        });
        self.last_ctx_key = Some(key);
        self.ctx_buf.as_ref()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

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

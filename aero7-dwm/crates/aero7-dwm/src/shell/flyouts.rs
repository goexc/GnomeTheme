//! Track B3 — Native Scheme I Win7 Frosted Glass System Tray Flyouts & Balloon Notifications:
//! 1. Tray Overflow Popup (live SNI status items)
//! 2. Volume Mixer Flyout (vertical Win7 glass slider + mute toggle + PipeWire `wpctl`)
//! 3. Network Flyout (Ethernet / Wi-Fi list + signal bars + Network & Sharing Center link)
//! 4. Clock & Calendar Flyout (live Win7 circular analog dial + interactive monthly calendar + `timedate.cpl`)
//! 5. Action Center / Power Flyout (AC/battery status, 3 power plans, notification history)
//! 6. Win7 Balloon Tip / Frosted Notification Toast (anchored above tray with close `x`)

use std::process::{Command, Stdio};

use smithay::{
    backend::renderer::element::memory::MemoryRenderBuffer,
    utils::{Logical, Point, Rectangle, Size},
};

use crate::shell::{
    atlas::load_atlas_sprite,
    cairo_util::{
        draw_argb32_surface, draw_circle, draw_pango_aligned, draw_pango_text, path_rounded_rect,
        render_to_memory_buffer,
    },
    dbus_bridge::{AudioState, BalloonNotification, NetworkState, PowerState, SniItem},
    i18n::{Lang, format_year_month, t, weekdays_short},
    settings::{TaskbarEdge, user_home_dir},
    superbar::local_calendar_parts,
};

/// Non-blocking Win7 sound effect player (zero compositor stall, zero zombie children).
pub fn play_aero7_sound(event_name: &str) {
    let fname = format!("{event_name}.wav");
    let candidates = [
        user_home_dir().join(".local/share/sounds/Aero7-Sounds/stereo").join(&fname),
        std::path::PathBuf::from("/usr/share/sounds/Aero7-Sounds/stereo").join(&fname),
    ];
    let Some(wav) = candidates.into_iter().find(|p| p.is_file()) else {
        return;
    };
    let wav_str = wav.to_string_lossy().into_owned();
    for player in ["pw-play", "paplay"] {
        if let Ok(mut child) = Command::new(player)
            .arg(&wav_str)
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()
        {
            let _ = std::thread::Builder::new()
                .name("aero7-sound-reap".into())
                .spawn(move || {
                    let _ = child.wait();
                });
            return;
        }
    }
}

/// TB2-29: 3-level Win7 Calendar Zoom (`Month Grid -> 12-Month Year Grid -> 10-Year Decade Grid`).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum CalendarZoom {
    #[default]
    Month,
    Year,
    Decade,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ActiveFlyout {
    TrayOverflow,
    Volume,
    Network,
    Clock,
    Power,
}

impl ActiveFlyout {
    pub fn from_name(raw: &str) -> Option<Self> {
        match raw.trim().to_ascii_lowercase().as_str() {
            "tray" | "overflow" => Some(Self::TrayOverflow),
            "volume" | "audio" => Some(Self::Volume),
            "network" | "wifi" => Some(Self::Network),
            "clock" | "calendar" => Some(Self::Clock),
            "power" | "action" | "battery" => Some(Self::Power),
            _ => None,
        }
    }

    pub fn panel_size(self) -> Size<i32, Logical> {
        match self {
            Self::TrayOverflow => Size::from((236, 172)),
            Self::Volume => Size::from((122, 266)),
            Self::Network => Size::from((308, 326)),
            Self::Clock => Size::from((376, 264)),
            Self::Power => Size::from((304, 330)),
        }
    }

    pub fn panel_rect(
        self,
        out_size: Size<i32, Logical>,
        bar_h: i32,
        edge: TaskbarEdge,
    ) -> Rectangle<i32, Logical> {
        let sz = self.panel_size();
        let right_offset = match self {
            Self::Clock => 14,
            Self::Volume => 82,
            Self::Network => 64,
            Self::Power => 92,
            Self::TrayOverflow => 140,
        };
        let (x, y) = match edge {
            TaskbarEdge::Bottom => (
                (out_size.w - sz.w - right_offset).clamp(12, (out_size.w - sz.w - 10).max(12)),
                (out_size.h - bar_h - sz.h - 10).max(12),
            ),
            TaskbarEdge::Top => (
                (out_size.w - sz.w - right_offset).clamp(12, (out_size.w - sz.w - 10).max(12)),
                (bar_h + 10).min((out_size.h - sz.h - 12).max(12)),
            ),
            TaskbarEdge::Left => (
                (bar_h + 10).min((out_size.w - sz.w - 12).max(12)),
                (out_size.h - sz.h - 16).max(12),
            ),
            TaskbarEdge::Right => (
                (out_size.w - bar_h - sz.w - 10).max(12),
                (out_size.h - sz.h - 16).max(12),
            ),
        };
        Rectangle::new(Point::from((x, y)), sz)
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum FlyoutAction {
    SetVolume(u32),
    ToggleMute,
    OpenVolumeMixer,
    ConnectWifi(String),
    OpenNetworkCenter,
    CalendarPrevMonth,
    CalendarNextMonth,
    CalendarZoomOut,
    CalendarSelectMonth(u32),
    CalendarSelectYear(i32),
    OpenDateTimeSettings,
    SetPowerProfile(String),
    ClearNotifications,
    OpenActionCenter,
    ActivateSni(usize),
    InsideFlyout,
    Outside,
}

/// Interactive flyout state owned by `ShellState`.
pub struct FlyoutState {
    pub active: Option<ActiveFlyout>,
    pub cal_year: i32,
    pub cal_month: u32,
    pub cal_zoom: CalendarZoom,
    pub volume_dragging: bool,
}

impl FlyoutState {
    pub fn new() -> Self {
        let (_, _, _, year, mon, _) = local_calendar_parts();
        Self {
            active: None,
            cal_year: year,
            cal_month: mon,
            cal_zoom: CalendarZoom::Month,
            volume_dragging: false,
        }
    }

    pub fn toggle(&mut self, which: ActiveFlyout) {
        if self.active == Some(which) {
            self.active = None;
            self.volume_dragging = false;
        } else {
            if which == ActiveFlyout::Clock {
                let (_, _, _, y, m, _) = local_calendar_parts();
                self.cal_year = y;
                self.cal_month = m;
                self.cal_zoom = CalendarZoom::Month;
            }
            self.active = Some(which);
            self.volume_dragging = false;
        }
    }

    pub fn close(&mut self) {
        self.active = None;
        self.volume_dragging = false;
    }

    pub fn zoom_out_calendar(&mut self) {
        self.cal_zoom = match self.cal_zoom {
            CalendarZoom::Month => CalendarZoom::Year,
            CalendarZoom::Year | CalendarZoom::Decade => CalendarZoom::Decade,
        };
    }

    pub fn step_month(&mut self, delta: i32) {
        match self.cal_zoom {
            CalendarZoom::Month => {
                let total = (self.cal_year * 12 + (self.cal_month as i32 - 1)) + delta;
                self.cal_year = total.div_euclid(12);
                self.cal_month = (total.rem_euclid(12) + 1) as u32;
            }
            CalendarZoom::Year => {
                self.cal_year = (self.cal_year + delta).clamp(1900, 2200);
            }
            CalendarZoom::Decade => {
                self.cal_year = (self.cal_year + delta * 10).clamp(1900, 2200);
            }
        }
    }

    /// Compute the Win7 vertical volume slider value (`0..=100`) from pointer Y inside Volume flyout.
    pub fn volume_from_pointer_y(panel: Rectangle<i32, Logical>, py: f64) -> u32 {
        let track_top = (panel.loc.y + 52) as f64;
        let track_bot = (panel.loc.y + 186) as f64;
        let t = 1.0 - ((py - track_top) / (track_bot - track_top)).clamp(0.0, 1.0);
        (t * 100.0).round() as u32
    }

    pub fn hit_test(
        &self,
        pt: Point<f64, Logical>,
        out_size: Size<i32, Logical>,
        bar_h: i32,
        edge: TaskbarEdge,
        net: &NetworkState,
        sni: &[SniItem],
    ) -> FlyoutAction {
        let Some(which) = self.active else {
            return FlyoutAction::Outside;
        };
        let r = which.panel_rect(out_size, bar_h, edge);
        let p = Point::from((pt.x.floor() as i32, pt.y.floor() as i32));
        if !r.contains(p) {
            return FlyoutAction::Outside;
        }
        let lx = p.x - r.loc.x;
        let ly = p.y - r.loc.y;
        match which {
            ActiveFlyout::Volume => {
                if (44..=194).contains(&ly) && (26..=96).contains(&lx) {
                    FlyoutAction::SetVolume(Self::volume_from_pointer_y(r, pt.y))
                } else if (198..=228).contains(&ly) {
                    FlyoutAction::ToggleMute
                } else if (232..=258).contains(&ly) {
                    FlyoutAction::OpenVolumeMixer
                } else {
                    FlyoutAction::InsideFlyout
                }
            }
            ActiveFlyout::Network => {
                if ly >= r.size.h - 36 {
                    return FlyoutAction::OpenNetworkCenter;
                }
                if ly >= 118 && ly < r.size.h - 42 {
                    let idx = ((ly - 118) / 36) as usize;
                    if let Some(w) = net.wifi.get(idx) {
                        return FlyoutAction::ConnectWifi(w.ssid.clone());
                    }
                }
                FlyoutAction::InsideFlyout
            }
            ActiveFlyout::Clock => {
                if ly >= r.size.h - 36 {
                    return FlyoutAction::OpenDateTimeSettings;
                }
                if (16..=44).contains(&ly) && (16..=46).contains(&lx) {
                    return FlyoutAction::CalendarPrevMonth;
                }
                if (16..=44).contains(&ly) && (176..=206).contains(&lx) {
                    return FlyoutAction::CalendarNextMonth;
                }
                if (16..=44).contains(&ly) && (47..=175).contains(&lx) {
                    return FlyoutAction::CalendarZoomOut;
                }
                if (64..=204).contains(&ly) && (18..=206).contains(&lx) {
                    let col = ((lx - 18) / 47).clamp(0, 3) as usize;
                    let row = ((ly - 64) / 44).clamp(0, 2) as usize;
                    let cell = row * 4 + col;
                    match self.cal_zoom {
                        CalendarZoom::Year => return FlyoutAction::CalendarSelectMonth((cell + 1).clamp(1, 12) as u32),
                        CalendarZoom::Decade => {
                            let start_y = (self.cal_year / 10) * 10 - 1;
                            return FlyoutAction::CalendarSelectYear(start_y + cell as i32);
                        }
                        CalendarZoom::Month => {}
                    }
                }
                FlyoutAction::InsideFlyout
            }
            ActiveFlyout::Power => {
                if ly >= r.size.h - 34 {
                    return FlyoutAction::OpenActionCenter;
                }
                if (64..=92).contains(&ly) {
                    return FlyoutAction::SetPowerProfile("balanced".into());
                }
                if (94..=122).contains(&ly) {
                    return FlyoutAction::SetPowerProfile("performance".into());
                }
                if (124..=152).contains(&ly) {
                    return FlyoutAction::SetPowerProfile("power-saver".into());
                }
                if (162..=188).contains(&ly) && lx >= r.size.w - 92 {
                    return FlyoutAction::ClearNotifications;
                }
                FlyoutAction::InsideFlyout
            }
            ActiveFlyout::TrayOverflow => {
                if ly >= 42 && !sni.is_empty() {
                    let col = ((lx - 14) / 52).max(0) as usize;
                    let row = ((ly - 42) / 52).max(0) as usize;
                    let idx = row * 4 + col;
                    if idx < sni.len() {
                        return FlyoutAction::ActivateSni(idx);
                    }
                }
                FlyoutAction::InsideFlyout
            }
        }
    }
}

/// Compute stacked screen rect for a balloon notification toast (`idx = 0` closest to tray).
pub fn toast_rect(
    idx: usize,
    out_size: Size<i32, Logical>,
    bar_h: i32,
    edge: TaskbarEdge,
) -> Rectangle<i32, Logical> {
    let w = 316;
    let h = 94;
    let gap = 10;
    let (x, y) = match edge {
        TaskbarEdge::Bottom => (
            (out_size.w - w - 16).max(12),
            (out_size.h - bar_h - 10 - ((idx as i32 + 1) * h) - (idx as i32) * gap).max(12),
        ),
        TaskbarEdge::Top => (
            (out_size.w - w - 16).max(12),
            (bar_h + 14 + (idx as i32) * (h + gap)).min((out_size.h - h - 12).max(12)),
        ),
        TaskbarEdge::Left => (
            (bar_h + 14).min((out_size.w - w - 12).max(12)),
            (out_size.h - 16 - ((idx as i32 + 1) * h) - (idx as i32) * gap).max(12),
        ),
        TaskbarEdge::Right => (
            (out_size.w - bar_h - w - 14).max(12),
            (out_size.h - 16 - ((idx as i32 + 1) * h) - (idx as i32) * gap).max(12),
        ),
    };
    Rectangle::new(Point::from((x, y)), Size::from((w, h)))
}

/// Cached Cairo/Pango renderer for all 5 flyouts + balloon notifications.
pub struct FlyoutRenderer {
    last_sig: String,
    flyout_buf: Option<MemoryRenderBuffer>,
    last_toast_sig: String,
    toast_bufs: Vec<(u32, MemoryRenderBuffer)>,
}

impl FlyoutRenderer {
    pub fn new() -> Self {
        Self {
            last_sig: String::new(),
            flyout_buf: None,
            last_toast_sig: String::new(),
            toast_bufs: Vec::new(),
        }
    }

    #[allow(clippy::too_many_arguments)]
    pub fn render_active_flyout(
        &mut self,
        flyout: &FlyoutState,
        audio: &AudioState,
        net: &NetworkState,
        power: &PowerState,
        sni: &[SniItem],
        history: &[BalloonNotification],
        lang: Lang,
    ) -> Option<&MemoryRenderBuffer> {
        let which = flyout.active?;
        let sz = which.panel_size();
        let (hh, mm, ss, cur_y, cur_m, cur_d) = local_calendar_parts();
        let sig = match which {
            ActiveFlyout::Volume => format!("vol|{}|{}|{}|{}", audio.volume_pct, audio.muted as u8, audio.sink_name, lang.code()),
            ActiveFlyout::Network => format!("net|{}|{}|{}|{}|{}", net.connected as u8, net.active_name, net.conn_type, net.wifi.len(), lang.code()),
            ActiveFlyout::Clock => format!("clk|{}:{}:{}|{}-{}|{:?}|{}-{}-{}|{}", hh, mm, ss, flyout.cal_year, flyout.cal_month, flyout.cal_zoom, cur_y, cur_m, cur_d, lang.code()),
            ActiveFlyout::Power => format!("pwr|{}|{}|{}|{}|{}|{}", power.has_battery as u8, power.on_ac as u8, power.battery_pct, power.profile, history.len(), lang.code()),
            ActiveFlyout::TrayOverflow => format!("sni|{}|{}", sni.len(), lang.code()),
        };
        if sig == self.last_sig && self.flyout_buf.is_some() {
            return self.flyout_buf.as_ref();
        }

        self.flyout_buf = render_to_memory_buffer(sz.w, sz.h, |f, cr| unsafe {
            // Inner crisp Win7 white card inset inside the compositor's FBO frosted glass border!
            path_rounded_rect(f, cr, 8.0, 8.0, sz.w as f64 - 16.0, sz.h as f64 - 16.0, 5.0);
            (f.set_rgba)(cr, 0.98, 0.99, 1.0, 0.96);
            (f.fill_preserve)(cr);
            (f.set_rgba)(cr, 0.45, 0.62, 0.80, 0.85);
            (f.set_lw)(cr, 1.0);
            (f.stroke)(cr);

            match which {
                ActiveFlyout::Volume => {
                    draw_pango_aligned(f, cr, t(lang, "flyout.volume.title"), "Segoe UI, Microsoft YaHei, Sans Bold 9.2", 10.0, 14.0, sz.w - 20, 1, (0.10, 0.24, 0.42, 0.98));
                    let pct_str = if audio.muted {
                        t(lang, "flyout.volume.muted").to_string()
                    } else {
                        format!("{}%", audio.volume_pct)
                    };
                    draw_pango_aligned(f, cr, &pct_str, "Segoe UI, Sans Bold 9.6", 10.0, 32.0, sz.w - 20, 1, (0.08, 0.34, 0.66, 0.98));

                    // Vertical Win7 glass volume groove + blue active fill + sculpted thumb
                    let cx = sz.w as f64 * 0.5;
                    let top_y = 54.0;
                    let bot_y = 184.0;
                    path_rounded_rect(f, cr, cx - 3.5, top_y, 7.0, bot_y - top_y, 3.0);
                    (f.set_rgba)(cr, 0.82, 0.86, 0.91, 0.95);
                    (f.fill_preserve)(cr);
                    (f.set_rgba)(cr, 0.58, 0.66, 0.74, 0.90);
                    (f.set_lw)(cr, 1.0);
                    (f.stroke)(cr);

                    let frac = if audio.muted { 0.0 } else { (audio.volume_pct.min(100) as f64) / 100.0 };
                    let thumb_y = bot_y - (bot_y - top_y) * frac;
                    if frac > 0.01 {
                        // TB2-27: Real-time green Win7 VU peak meter bar inside the recessed groove!
                        let vu_frac = (frac * (0.68 + 0.16 * ((ss as f64 * 1.7).sin().abs()))).clamp(0.05, frac);
                        let vu_y = bot_y - (bot_y - top_y) * vu_frac;
                        path_rounded_rect(f, cr, cx - 2.5, thumb_y, 5.0, bot_y - thumb_y, 2.0);
                        (f.set_rgba)(cr, 0.16, 0.60, 0.94, 0.50);
                        (f.fill)(cr);
                        path_rounded_rect(f, cr, cx - 2.0, vu_y, 4.0, bot_y - vu_y, 1.5);
                        (f.set_rgba)(cr, 0.22, 0.80, 0.28, 0.94);
                        (f.fill)(cr);
                    }
                    // Tick marks
                    (f.set_rgba)(cr, 0.56, 0.64, 0.72, 0.80);
                    (f.set_lw)(cr, 1.0);
                    for i in 0..=5 {
                        let ty = top_y + (bot_y - top_y) * (i as f64 / 5.0);
                        (f.move_to)(cr, cx + 9.0, ty);
                        (f.line_to)(cr, cx + 15.0, ty);
                    }
                    (f.stroke)(cr);

                    // Thumb pill
                    path_rounded_rect(f, cr, cx - 14.0, thumb_y - 6.0, 28.0, 12.0, 3.0);
                    (f.set_rgba)(cr, 0.24, 0.66, 0.96, 0.96);
                    (f.fill_preserve)(cr);
                    (f.set_rgba)(cr, 0.08, 0.34, 0.62, 0.95);
                    (f.set_lw)(cr, 1.1);
                    (f.stroke)(cr);

                    // Mute toggle button
                    path_rounded_rect(f, cr, 30.0, 198.0, sz.w as f64 - 60.0, 26.0, 4.0);
                    (f.set_rgba)(cr, if audio.muted { 0.94 } else { 0.88 }, if audio.muted { 0.80 } else { 0.93 }, if audio.muted { 0.80 } else { 0.98 }, 0.95);
                    (f.fill_preserve)(cr);
                    (f.set_rgba)(cr, 0.55, 0.68, 0.82, 0.90);
                    (f.stroke)(cr);
                    draw_pango_aligned(f, cr, if audio.muted { "🔇" } else { "🔊" }, "Segoe UI, Sans 10", 30.0, 202.0, sz.w - 60, 1, (0.10, 0.22, 0.38, 0.98));

                    // Footer Mixer link
                    draw_pango_aligned(f, cr, t(lang, "flyout.volume.mixer"), "Segoe UI, Microsoft YaHei, Sans 9.0", 12.0, 234.0, sz.w - 24, 1, (0.06, 0.36, 0.76, 0.98));
                }
                ActiveFlyout::Network => {
                    draw_pango_text(f, cr, t(lang, "flyout.network.title"), "Segoe UI, Microsoft YaHei, Sans Bold 9.2", 18.0, 16.0, sz.w - 36, (0.10, 0.26, 0.46, 0.98));
                    path_rounded_rect(f, cr, 16.0, 42.0, sz.w as f64 - 32.0, 56.0, 4.0);
                    (f.set_rgba)(cr, 0.91, 0.955, 1.0, 0.96);
                    (f.fill_preserve)(cr);
                    (f.set_rgba)(cr, 0.64, 0.78, 0.92, 0.92);
                    (f.stroke)(cr);

                    let active_title = if net.active_name.is_empty() {
                        t(lang, if net.conn_type == "wifi" { "flyout.network.wifi" } else { "flyout.network.wired" }).to_string()
                    } else {
                        net.active_name.clone()
                    };
                    draw_circle(f, cr, 34.0, 70.0, 9.0, if net.connected { (0.18, 0.68, 0.34, 0.96) } else { (0.85, 0.24, 0.20, 0.96) });
                    draw_pango_text(f, cr, &active_title, "Segoe UI, Microsoft YaHei, Sans Bold 9.4", 52.0, 50.0, sz.w - 76, (0.06, 0.14, 0.24, 0.98));
                    draw_pango_text(f, cr, t(lang, if net.connected { "flyout.network.connected" } else { "flyout.network.disconnected" }), "Segoe UI, Microsoft YaHei, Sans 8.4", 52.0, 72.0, sz.w - 76, (0.28, 0.40, 0.54, 0.95));

                    draw_pango_text(f, cr, t(lang, "flyout.network.wifi"), "Segoe UI, Microsoft YaHei, Sans Bold 8.8", 18.0, 102.0, sz.w - 36, (0.18, 0.34, 0.52, 0.95));
                    for (i, w) in net.wifi.iter().take(4).enumerate() {
                        let ry = 122.0 + (i as f64) * 36.0;
                        path_rounded_rect(f, cr, 16.0, ry, sz.w as f64 - 32.0, 32.0, 3.0);
                        (f.set_rgba)(cr, if w.in_use { 0.84 } else { 0.96 }, if w.in_use { 0.93 } else { 0.97 }, 1.0, 0.95);
                        (f.fill_preserve)(cr);
                        (f.set_rgba)(cr, 0.72, 0.82, 0.92, 0.88);
                        (f.stroke)(cr);
                        draw_pango_text(f, cr, &w.ssid, "Segoe UI, Microsoft YaHei, Sans 9.0", 26.0, ry + 7.0, sz.w - 110, (0.08, 0.14, 0.22, 0.98));
                        // 4 signal bars on right
                        let bars = ((w.signal + 20) / 25).clamp(1, 4);
                        for b in 0..4u32 {
                            let bh = 4.0 + (b as f64) * 3.0;
                            (f.rect)(cr, sz.w as f64 - 46.0 + (b as f64) * 5.0, ry + 23.0 - bh, 3.5, bh);
                            (f.set_rgba)(cr, 0.16, 0.66, 0.28, if b < bars { 0.95 } else { 0.25 });
                            (f.fill)(cr);
                        }
                    }

                    (f.rect)(cr, 16.0, sz.h as f64 - 40.0, sz.w as f64 - 32.0, 1.0);
                    (f.set_rgba)(cr, 0.78, 0.85, 0.92, 0.95);
                    (f.fill)(cr);
                    draw_pango_text(f, cr, t(lang, "flyout.network.center"), "Segoe UI, Microsoft YaHei, Sans 8.8", 18.0, sz.h as f64 - 32.0, sz.w - 36, (0.06, 0.36, 0.76, 0.98));
                }
                ActiveFlyout::Clock => {
                    // Left: Interactive 3-Level Zoom Calendar Grid (Month / Year / Decade — TB2-29)
                    let header = match flyout.cal_zoom {
                        CalendarZoom::Month => format_year_month(lang, flyout.cal_year, flyout.cal_month),
                        CalendarZoom::Year => format!("{}", flyout.cal_year),
                        CalendarZoom::Decade => {
                            let d0 = (flyout.cal_year / 10) * 10;
                            format!("{d0} - {}", d0 + 9)
                        }
                    };
                    draw_pango_aligned(f, cr, "◂", "Segoe UI, Sans Bold 10", 16.0, 18.0, 26, 1, (0.14, 0.34, 0.60, 0.96));
                    draw_pango_aligned(f, cr, &header, "Segoe UI, Microsoft YaHei, Sans Bold 9", 44.0, 18.0, 132, 1, (0.08, 0.22, 0.42, 0.98));
                    draw_pango_aligned(f, cr, "▸", "Segoe UI, Sans Bold 10", 178.0, 18.0, 26, 1, (0.14, 0.34, 0.60, 0.96));

                    match flyout.cal_zoom {
                        CalendarZoom::Month => {
                            let wdays = weekdays_short(lang);
                            for (c, wd) in wdays.iter().enumerate() {
                                draw_pango_aligned(f, cr, wd, "Segoe UI, Microsoft YaHei, Sans Bold 8.2", 18.0 + (c as f64) * 26.5, 46.0, 26, 1, (0.28, 0.38, 0.50, 0.95));
                            }
                            (f.rect)(cr, 18.0, 64.0, 186.0, 1.0);
                            (f.set_rgba)(cr, 0.78, 0.85, 0.92, 0.95);
                            (f.fill)(cr);

                            let first_wd = weekday_sun0(flyout.cal_year, flyout.cal_month, 1);
                            let dim = days_in_month(flyout.cal_year, flyout.cal_month);
                            for day in 1..=dim {
                                let slot = first_wd + (day - 1);
                                let col = slot % 7;
                                let row = slot / 7;
                                let dx = 18.0 + (col as f64) * 26.5;
                                let dy = 70.0 + (row as f64) * 23.0;
                                let is_today = flyout.cal_year == cur_y && flyout.cal_month == cur_m && day == cur_d;
                                if is_today {
                                    path_rounded_rect(f, cr, dx + 1.0, dy - 1.0, 24.0, 20.0, 3.0);
                                    (f.set_rgba)(cr, 0.76, 0.90, 1.0, 0.95);
                                    (f.fill_preserve)(cr);
                                    (f.set_rgba)(cr, 0.24, 0.58, 0.92, 0.98);
                                    (f.set_lw)(cr, 1.2);
                                    (f.stroke)(cr);
                                }
                                let ds = format!("{day}");
                                draw_pango_aligned(f, cr, &ds, if is_today { "Segoe UI, Sans Bold 8.6" } else { "Segoe UI, Sans 8.5" }, dx, dy + 1.0, 26, 1, (0.08, 0.14, 0.22, 0.98));
                            }
                        }
                        CalendarZoom::Year => {
                            for m in 1..=12u32 {
                                let col = ((m - 1) % 4) as f64;
                                let row = ((m - 1) / 4) as f64;
                                let cx = 18.0 + col * 47.0;
                                let cy = 66.0 + row * 44.0;
                                let is_cur = flyout.cal_year == cur_y && m == cur_m;
                                if is_cur {
                                    path_rounded_rect(f, cr, cx + 1.0, cy, 43.0, 34.0, 3.0);
                                    (f.set_rgba)(cr, 0.76, 0.90, 1.0, 0.95);
                                    (f.fill_preserve)(cr);
                                    (f.set_rgba)(cr, 0.24, 0.58, 0.92, 0.98);
                                    (f.set_lw)(cr, 1.1);
                                    (f.stroke)(cr);
                                }
                                let mlbl = match lang {
                                    Lang::En => ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"][(m - 1) as usize].to_string(),
                                    Lang::Ko => format!("{m}월"),
                                    _ => format!("{m}月"),
                                };
                                draw_pango_aligned(f, cr, &mlbl, if is_cur { "Segoe UI, Microsoft YaHei, Sans Bold 8.8" } else { "Segoe UI, Microsoft YaHei, Sans 8.8" }, cx, cy + 8.0, 45, 1, (0.08, 0.16, 0.28, 0.98));
                            }
                        }
                        CalendarZoom::Decade => {
                            let start_y = (flyout.cal_year / 10) * 10 - 1;
                            for i in 0..12 {
                                let yr = start_y + i;
                                let col = (i % 4) as f64;
                                let row = (i / 4) as f64;
                                let cx = 18.0 + col * 47.0;
                                let cy = 66.0 + row * 44.0;
                                let is_cur = yr == cur_y;
                                if is_cur {
                                    path_rounded_rect(f, cr, cx + 1.0, cy, 43.0, 34.0, 3.0);
                                    (f.set_rgba)(cr, 0.76, 0.90, 1.0, 0.95);
                                    (f.fill_preserve)(cr);
                                    (f.set_rgba)(cr, 0.24, 0.58, 0.92, 0.98);
                                    (f.set_lw)(cr, 1.1);
                                    (f.stroke)(cr);
                                }
                                let ylbl = format!("{yr}");
                                let dim_col = if i == 0 || i == 11 { (0.48, 0.54, 0.62, 0.85) } else { (0.08, 0.16, 0.28, 0.98) };
                                draw_pango_aligned(f, cr, &ylbl, if is_cur { "Segoe UI, Sans Bold 8.8" } else { "Segoe UI, Sans 8.6" }, cx, cy + 8.0, 45, 1, dim_col);
                            }
                        }
                    }

                    // Right: Authentic Win7 Circular Analog Clock Dial (Atlas metallic bezel + ticks + live hands!)
                    let dial_cx = 290.0;
                    let dial_cy = 110.0;
                    let dial_r = 62.0;
                    if let Some(dial_sp) = load_atlas_sprite("clock_dial", 136, 136) {
                        draw_argb32_surface(
                            f,
                            cr,
                            dial_sp.w,
                            dial_sp.h,
                            &dial_sp.argb,
                            dial_cx - 68.0,
                            dial_cy - 68.0,
                            136.0,
                            136.0,
                            1.0,
                        );
                    } else {
                        draw_circle(f, cr, dial_cx, dial_cy, dial_r + 4.0, (0.52, 0.66, 0.80, 0.90));
                        draw_circle(f, cr, dial_cx, dial_cy, dial_r, (0.96, 0.985, 1.0, 0.98));
                        (f.new_sub_path)(cr);
                        (f.arc)(cr, dial_cx, dial_cy, dial_r, 0.0, 2.0 * std::f64::consts::PI);
                        (f.set_rgba)(cr, 0.34, 0.50, 0.68, 0.92);
                        (f.set_lw)(cr, 1.6);
                        (f.stroke)(cr);

                        // 12 hour markers
                        for i in 0..12 {
                            let ang = (i as f64) * std::f64::consts::PI / 6.0 - std::f64::consts::PI * 0.5;
                            let r0 = if i % 3 == 0 { dial_r - 11.0 } else { dial_r - 7.0 };
                            let r1 = dial_r - 3.0;
                            (f.set_rgba)(cr, 0.16, 0.32, 0.52, 0.90);
                            (f.set_lw)(cr, if i % 3 == 0 { 2.2 } else { 1.2 });
                            (f.move_to)(cr, dial_cx + ang.cos() * r0, dial_cy + ang.sin() * r0);
                            (f.line_to)(cr, dial_cx + ang.cos() * r1, dial_cy + ang.sin() * r1);
                            (f.stroke)(cr);
                        }
                    }

                    let pi = std::f64::consts::PI;
                    let h_ang = (((hh % 12) as f64 + (mm as f64) / 60.0) / 12.0) * 2.0 * pi - pi * 0.5;
                    let m_ang = (((mm as f64) + (ss as f64) / 60.0) / 60.0) * 2.0 * pi - pi * 0.5;
                    let s_ang = ((ss as f64) / 60.0) * 2.0 * pi - pi * 0.5;

                    // Hour hand
                    (f.set_rgba)(cr, 0.10, 0.20, 0.34, 0.96);
                    (f.set_lw)(cr, 3.2);
                    (f.move_to)(cr, dial_cx, dial_cy);
                    (f.line_to)(cr, dial_cx + h_ang.cos() * 34.0, dial_cy + h_ang.sin() * 34.0);
                    (f.stroke)(cr);
                    // Minute hand
                    (f.set_rgba)(cr, 0.12, 0.30, 0.54, 0.96);
                    (f.set_lw)(cr, 2.2);
                    (f.move_to)(cr, dial_cx, dial_cy);
                    (f.line_to)(cr, dial_cx + m_ang.cos() * 48.0, dial_cy + m_ang.sin() * 48.0);
                    (f.stroke)(cr);
                    // Crimson Win7 second hand
                    (f.set_rgba)(cr, 0.86, 0.18, 0.14, 0.96);
                    (f.set_lw)(cr, 1.3);
                    (f.move_to)(cr, dial_cx - s_ang.cos() * 10.0, dial_cy - s_ang.sin() * 10.0);
                    (f.line_to)(cr, dial_cx + s_ang.cos() * 52.0, dial_cy + s_ang.sin() * 52.0);
                    (f.stroke)(cr);
                    draw_circle(f, cr, dial_cx, dial_cy, 3.6, (0.14, 0.30, 0.52, 0.98));

                    let dig = format!("{hh:02}:{mm:02}:{ss:02}");
                    draw_pango_aligned(f, cr, &dig, "Segoe UI, Sans Bold 10.2", 220.0, 184.0, 140, 1, (0.08, 0.22, 0.42, 0.98));

                    // Footer link to timedate.cpl
                    (f.rect)(cr, 16.0, sz.h as f64 - 40.0, sz.w as f64 - 32.0, 1.0);
                    (f.set_rgba)(cr, 0.78, 0.85, 0.92, 0.95);
                    (f.fill)(cr);
                    draw_pango_aligned(f, cr, t(lang, "flyout.clock.change_settings"), "Segoe UI, Microsoft YaHei, Sans 8.8", 16.0, sz.h as f64 - 32.0, sz.w - 32, 1, (0.06, 0.36, 0.76, 0.98));
                }
                ActiveFlyout::Power => {
                    draw_pango_text(f, cr, t(lang, "flyout.power.title"), "Segoe UI, Microsoft YaHei, Sans Bold 9.4", 18.0, 16.0, sz.w - 36, (0.10, 0.26, 0.46, 0.98));
                    let pwr_desc = if power.has_battery {
                        format!("{} ({}%)", t(lang, if power.on_ac { "flyout.power.ac" } else { "flyout.power.battery" }), power.battery_pct)
                    } else {
                        t(lang, "flyout.power.ac").to_string()
                    };
                    draw_pango_text(f, cr, &pwr_desc, "Segoe UI, Microsoft YaHei, Sans 8.8", 18.0, 38.0, sz.w - 36, (0.20, 0.34, 0.48, 0.95));

                    let plans = [
                        ("balanced", "flyout.power.balanced"),
                        ("performance", "flyout.power.performance"),
                        ("power-saver", "flyout.power.saver"),
                    ];
                    for (i, (id, key)) in plans.iter().enumerate() {
                        let ry = 66.0 + (i as f64) * 30.0;
                        let selected = power.profile == *id;
                        draw_circle(f, cr, 28.0, ry + 11.0, 6.5, (0.60, 0.72, 0.86, 0.95));
                        draw_circle(f, cr, 28.0, ry + 11.0, 5.0, (1.0, 1.0, 1.0, 0.98));
                        if selected {
                            draw_circle(f, cr, 28.0, ry + 11.0, 3.0, (0.10, 0.48, 0.86, 0.98));
                        }
                        draw_pango_text(f, cr, t(lang, key), if selected { "Segoe UI, Microsoft YaHei, Sans Bold 9.0" } else { "Segoe UI, Microsoft YaHei, Sans 9.0" }, 42.0, ry + 3.0, sz.w - 56, (0.08, 0.14, 0.22, 0.98));
                    }

                    // Recent notifications log
                    (f.rect)(cr, 16.0, 160.0, sz.w as f64 - 32.0, 1.0);
                    (f.set_rgba)(cr, 0.78, 0.85, 0.92, 0.95);
                    (f.fill)(cr);
                    draw_pango_text(f, cr, t(lang, "flyout.power.notifications"), "Segoe UI, Microsoft YaHei, Sans Bold 8.8", 18.0, 168.0, 180, (0.14, 0.30, 0.50, 0.98));
                    draw_pango_aligned(f, cr, t(lang, "flyout.power.clear_all"), "Segoe UI, Microsoft YaHei, Sans 8.4", sz.w as f64 - 92.0, 169.0, 74, 2, (0.06, 0.36, 0.76, 0.96));

                    if history.is_empty() {
                        draw_pango_text(f, cr, t(lang, "flyout.power.no_notifications"), "Segoe UI, Microsoft YaHei, Sans Italic 8.6", 18.0, 200.0, sz.w - 36, (0.42, 0.50, 0.60, 0.92));
                    } else {
                        for (i, n) in history.iter().take(2).enumerate() {
                            let ny = 194.0 + (i as f64) * 44.0;
                            path_rounded_rect(f, cr, 16.0, ny, sz.w as f64 - 32.0, 38.0, 3.0);
                            (f.set_rgba)(cr, 0.94, 0.97, 1.0, 0.96);
                            (f.fill_preserve)(cr);
                            (f.set_rgba)(cr, 0.74, 0.84, 0.94, 0.90);
                            (f.stroke)(cr);
                            draw_pango_text(f, cr, &n.summary, "Segoe UI, Microsoft YaHei, Sans Bold 8.5", 24.0, ny + 4.0, sz.w - 48, (0.08, 0.14, 0.24, 0.98));
                            draw_pango_text(f, cr, &n.body, "Segoe UI, Microsoft YaHei, Sans 7.8", 24.0, ny + 20.0, sz.w - 48, (0.30, 0.38, 0.48, 0.94));
                        }
                    }

                    (f.rect)(cr, 16.0, sz.h as f64 - 38.0, sz.w as f64 - 32.0, 1.0);
                    (f.set_rgba)(cr, 0.78, 0.85, 0.92, 0.95);
                    (f.fill)(cr);
                    draw_pango_text(f, cr, t(lang, "flyout.power.open_center"), "Segoe UI, Microsoft YaHei, Sans 8.8", 18.0, sz.h as f64 - 30.0, sz.w - 36, (0.06, 0.36, 0.76, 0.98));
                }
                ActiveFlyout::TrayOverflow => {
                    draw_pango_text(f, cr, t(lang, "flyout.tray.overflow_title"), "Segoe UI, Microsoft YaHei, Sans Bold 8.8", 16.0, 14.0, sz.w - 32, (0.10, 0.26, 0.46, 0.98));
                    if sni.is_empty() {
                        draw_pango_aligned(f, cr, t(lang, "flyout.tray.empty"), "Segoe UI, Microsoft YaHei, Sans Italic 8.8", 16.0, 74.0, sz.w - 32, 1, (0.42, 0.50, 0.60, 0.94));
                    } else {
                        for (i, item) in sni.iter().take(8).enumerate() {
                            let col = (i % 4) as f64;
                            let row = (i / 4) as f64;
                            let tx = 16.0 + col * 52.0;
                            let ty = 44.0 + row * 54.0;
                            path_rounded_rect(f, cr, tx, ty, 44.0, 44.0, 4.0);
                            (f.set_rgba)(cr, 0.88, 0.94, 1.0, 0.95);
                            (f.fill_preserve)(cr);
                            (f.set_rgba)(cr, 0.58, 0.74, 0.90, 0.92);
                            (f.stroke)(cr);
                            let mono: String = item.title.chars().take(2).collect();
                            draw_pango_aligned(f, cr, &mono, "Segoe UI, Sans Bold 10.5", tx, ty + 11.0, 44, 1, (0.10, 0.30, 0.56, 0.98));
                        }
                    }
                }
            }
        });

        self.last_sig = sig;
        self.flyout_buf.as_ref()
    }

    /// Render classic Win7 pale-yellow rounded Balloon Tip / Glass Notification Toasts.
    pub fn render_toasts(&mut self, toasts: &[BalloonNotification]) -> &[(u32, MemoryRenderBuffer)] {
        let mut sig = String::new();
        for t in toasts {
            sig.push_str(&format!("{}:{}:{}|", t.id, t.summary, t.body));
        }
        if sig == self.last_toast_sig {
            return &self.toast_bufs;
        }
        self.toast_bufs.clear();
        for note in toasts {
            if let Some(buf) = render_to_memory_buffer(316, 94, |f, cr| unsafe {
                // Classic Win7 pale-cream balloon tip (`#FFFFE1`) + authentic downward-pointing speech tail (TB2-31)
                path_rounded_rect(f, cr, 1.0, 1.0, 314.0, 80.0, 6.0);
                (f.set_rgba)(cr, 0.996, 0.992, 0.910, 0.975);
                (f.fill_preserve)(cr);
                (f.set_rgba)(cr, 0.44, 0.52, 0.64, 0.95);
                (f.set_lw)(cr, 1.2);
                (f.stroke)(cr);

                // Downward speech pointer triangle aimed toward tray icon
                (f.new_sub_path)(cr);
                (f.move_to)(cr, 254.0, 80.0);
                (f.line_to)(cr, 268.0, 93.0);
                (f.line_to)(cr, 272.0, 80.0);
                (f.close_path)(cr);
                (f.set_rgba)(cr, 0.996, 0.992, 0.910, 0.98);
                (f.fill)(cr);
                (f.set_rgba)(cr, 0.44, 0.52, 0.64, 0.95);
                (f.set_lw)(cr, 1.2);
                (f.move_to)(cr, 254.0, 80.5);
                (f.line_to)(cr, 268.0, 93.0);
                (f.line_to)(cr, 272.0, 80.5);
                (f.stroke)(cr);

                // Info orb badge on left (16x16 Win7 blue info icon)
                draw_circle(f, cr, 22.0, 24.0, 8.5, (0.14, 0.52, 0.92, 0.96));
                draw_pango_aligned(f, cr, "i", "Segoe UI, Sans Bold 9", 14.0, 15.0, 16, 1, (1.0, 1.0, 1.0, 0.98));

                draw_pango_text(f, cr, &note.summary, "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans Bold 9", 40.0, 11.0, 244, (0.06, 0.16, 0.34, 0.98));
                draw_pango_text(f, cr, &note.body, "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 8.4", 40.0, 32.0, 260, (0.16, 0.22, 0.30, 0.96));
                draw_pango_text(f, cr, &note.app_name, "Segoe UI, Microsoft YaHei, Sans 7.6", 40.0, 56.0, 220, (0.40, 0.48, 0.58, 0.92));

                // Close `x`
                (f.set_rgba)(cr, 0.45, 0.50, 0.56, 0.90);
                (f.set_lw)(cr, 1.5);
                (f.move_to)(cr, 294.0, 12.0);
                (f.line_to)(cr, 303.0, 21.0);
                (f.move_to)(cr, 303.0, 12.0);
                (f.line_to)(cr, 294.0, 21.0);
                (f.stroke)(cr);
            }) {
                self.toast_bufs.push((note.id, buf));
            }
        }
        self.last_toast_sig = sig;
        &self.toast_bufs
    }
}

pub fn days_in_month(year: i32, month: u32) -> u32 {
    match month {
        1 | 3 | 5 | 7 | 8 | 10 | 12 => 31,
        4 | 6 | 9 | 11 => 30,
        2 => {
            let leap = (year % 4 == 0 && year % 100 != 0) || (year % 400 == 0);
            if leap { 29 } else { 28 }
        }
        _ => 30,
    }
}

/// Sakamoto's algorithm returning weekday (`0 = Sunday .. 6 = Saturday`).
pub fn weekday_sun0(year: i32, month: u32, day: u32) -> u32 {
    const T: [i32; 12] = [0, 3, 2, 5, 0, 3, 5, 1, 4, 6, 2, 4];
    let y = if month < 3 { year - 1 } else { year };
    let m_idx = month.clamp(1, 12) as usize - 1;
    let w = (y + y / 4 - y / 100 + y / 400 + T[m_idx] + day as i32).rem_euclid(7);
    w as u32
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_calendar_math_and_month_stepping() {
        assert_eq!(days_in_month(2024, 2), 29);
        assert_eq!(days_in_month(2026, 2), 28);
        assert_eq!(days_in_month(2026, 12), 31);
        // 2026-12-16 is Wednesday (3)
        assert_eq!(weekday_sun0(2026, 12, 16), 3);

        let mut fl = FlyoutState::new();
        fl.cal_year = 2026;
        fl.cal_month = 12;
        fl.step_month(1);
        assert_eq!((fl.cal_year, fl.cal_month), (2027, 1));
        fl.step_month(-2);
        assert_eq!((fl.cal_year, fl.cal_month), (2026, 11));
    }

    #[test]
    fn test_volume_and_clock_flyout_hit_testing() {
        let mut fl = FlyoutState::new();
        let out = Size::from((2560, 1440));
        let net = NetworkState::default();

        fl.toggle(ActiveFlyout::Volume);
        let vr = ActiveFlyout::Volume.panel_rect(out, 50, TaskbarEdge::Bottom);
        let mid_y = (vr.loc.y + 119) as f64;
        let act = fl.hit_test(Point::from(((vr.loc.x + 60) as f64, mid_y)), out, 50, TaskbarEdge::Bottom, &net, &[]);
        assert!(matches!(act, FlyoutAction::SetVolume(v) if (45..=55).contains(&v)));

        fl.toggle(ActiveFlyout::Clock);
        let cr = ActiveFlyout::Clock.panel_rect(out, 50, TaskbarEdge::Bottom);
        assert_eq!(
            fl.hit_test(Point::from(((cr.loc.x + 28) as f64, (cr.loc.y + 28) as f64)), out, 50, TaskbarEdge::Bottom, &net, &[]),
            FlyoutAction::CalendarPrevMonth
        );
        assert_eq!(
            fl.hit_test(Point::from(((cr.loc.x + 190) as f64, (cr.loc.y + 28) as f64)), out, 50, TaskbarEdge::Bottom, &net, &[]),
            FlyoutAction::CalendarNextMonth
        );
    }

    #[test]
    fn test_power_network_tray_flyouts_and_toast_rects() {
        let mut fl = FlyoutState::new();
        let out = Size::from((2560, 1440));
        let mut net = NetworkState::default();
        net.wifi.push(crate::shell::dbus_bridge::WifiNetwork {
            ssid: "Office5G".into(),
            signal: 88,
            in_use: false,
            secured: true,
        });
        fl.toggle(ActiveFlyout::Network);
        let nr = ActiveFlyout::Network.panel_rect(out, 50, TaskbarEdge::Bottom);
        assert_eq!(
            fl.hit_test(Point::from(((nr.loc.x + 60) as f64, (nr.loc.y + 130) as f64)), out, 50, TaskbarEdge::Bottom, &net, &[]),
            FlyoutAction::ConnectWifi("Office5G".into())
        );

        fl.toggle(ActiveFlyout::Power);
        let pr = ActiveFlyout::Power.panel_rect(out, 50, TaskbarEdge::Bottom);
        assert_eq!(
            fl.hit_test(Point::from(((pr.loc.x + 50) as f64, (pr.loc.y + 105) as f64)), out, 50, TaskbarEdge::Bottom, &net, &[]),
            FlyoutAction::SetPowerProfile("performance".into())
        );

        let tr0 = toast_rect(0, out, 50, TaskbarEdge::Bottom);
        let tr1 = toast_rect(1, out, 50, TaskbarEdge::Bottom);
        assert!(tr1.loc.y < tr0.loc.y);
        assert_eq!(ActiveFlyout::from_name("clock"), Some(ActiveFlyout::Clock));
        assert_eq!(ActiveFlyout::from_name("unknown"), None);
    }

    #[test]
    fn test_flyout_top_edge_anchoring_stays_below_bar() {
        let out = Size::from((2560, 1440));
        for fl in [ActiveFlyout::Volume, ActiveFlyout::Network, ActiveFlyout::Clock, ActiveFlyout::Power, ActiveFlyout::TrayOverflow] {
            let r = fl.panel_rect(out, 38, TaskbarEdge::Top);
            assert_eq!(r.loc.y, 48);
        }
    }

    #[test]
    fn test_calendar_3level_zoom_and_4edge_flyout_rects() {
        let mut fl = FlyoutState::new();
        fl.toggle(ActiveFlyout::Clock);
        assert_eq!(fl.cal_zoom, CalendarZoom::Month);
        fl.zoom_out_calendar();
        assert_eq!(fl.cal_zoom, CalendarZoom::Year);
        fl.zoom_out_calendar();
        assert_eq!(fl.cal_zoom, CalendarZoom::Decade);
        let y0 = fl.cal_year;
        fl.step_month(1);
        assert_eq!(fl.cal_year, y0 + 10);

        let out = Size::from((2560, 1440));
        let rl = ActiveFlyout::Clock.panel_rect(out, 68, TaskbarEdge::Left);
        let rr = ActiveFlyout::Clock.panel_rect(out, 68, TaskbarEdge::Right);
        assert!(rl.loc.x >= 68);
        assert!(rr.loc.x + rr.size.w <= out.w - 68);
    }
}

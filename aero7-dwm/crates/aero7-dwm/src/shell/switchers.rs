//! Track B2 — Classic Win7 2D Frosted Glass `Alt+Tab` Live Switcher, 1:1 `Win+P` 4-Card
//! Projection Flyout (`882x186 @ 125%`), and `Win+Space` Aero Peek Wireframe State.

use smithay::{
    backend::renderer::element::memory::MemoryRenderBuffer,
    utils::{Logical, Point, Rectangle, Size},
};

use crate::{
    shell::{
        atlas::load_atlas_sprite_native,
        cairo_util::{
            draw_glass_text, draw_nine_slice, draw_pango_aligned, path_rounded_rect,
            render_to_memory_buffer,
        },
        i18n::{Lang, t},
    },
    wm::AeroWindowKey,
};

/// One selectable item in the classic Win7 2D `Alt+Tab` live thumbnail grid.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum AltTabEntry {
    Window { key: AeroWindowKey, title: String },
    Desktop,
}

#[derive(Debug, Clone, Default)]
pub struct AltTabState {
    pub active: bool,
    pub selected_idx: usize,
    pub entries: Vec<AltTabEntry>,
}

impl AltTabState {
    pub fn open(&mut self, windows: Vec<(AeroWindowKey, String)>, reverse: bool) {
        self.entries.clear();
        for (key, title) in windows {
            self.entries.push(AltTabEntry::Window { key, title });
        }
        self.entries.push(AltTabEntry::Desktop);
        self.active = true;
        if self.entries.len() >= 2 {
            self.selected_idx = if reverse { self.entries.len() - 1 } else { 1 };
        } else {
            self.selected_idx = 0;
        }
    }

    pub fn step(&mut self, delta: isize) {
        if self.entries.is_empty() {
            return;
        }
        let n = self.entries.len() as isize;
        self.selected_idx = (((self.selected_idx as isize + delta) % n + n) % n) as usize;
    }

    pub fn confirm(&mut self) -> Option<AltTabEntry> {
        if !self.active {
            return None;
        }
        self.active = false;
        self.entries.get(self.selected_idx).cloned()
    }

    pub fn cancel(&mut self) {
        self.active = false;
        self.entries.clear();
        self.selected_idx = 0;
    }

    /// Compute the centered Win7 `Alt+Tab` glass panel rect and multi-row card thumbnail rects
    /// (up to 7 cards per row, wrapping cleanly into multiple rows for >7 open windows!).
    pub fn layout(&self, out_size: Size<i32, Logical>) -> (Rectangle<i32, Logical>, Vec<Rectangle<i32, Logical>>) {
        let total = self.entries.len().clamp(1, 28) as i32;
        let max_cols = 7;
        let cols = total.min(max_cols);
        let rows = (total + max_cols - 1) / max_cols;
        let gap = 12;
        let pad_x = 22;
        let header_h = 44;
        let pad_b = 18;
        let card_w = 192;
        let max_avail_h = (out_size.h - 100 - header_h - pad_b).max(110);
        let card_h = ((max_avail_h - (rows - 1) * gap) / rows).clamp(96, 132);
        let total_w = (pad_x * 2 + cols * card_w + (cols - 1) * gap).min(out_size.w - 40);
        let total_h = header_h + rows * card_h + (rows - 1) * gap + pad_b;
        let x = ((out_size.w - total_w) / 2).max(16);
        let y = ((out_size.h - total_h) / 2).max(24);
        let panel = Rectangle::new(Point::from((x, y)), Size::from((total_w, total_h)));

        let mut cards = Vec::with_capacity(total as usize);
        let eff_card_w = ((total_w - pad_x * 2 - (cols - 1) * gap) / cols).max(112);
        for i in 0..total {
            let row = i / max_cols;
            let col = i % max_cols;
            let row_items = (total - row * max_cols).min(max_cols);
            let row_w = row_items * eff_card_w + (row_items - 1) * gap;
            let row_x0 = x + (total_w - row_w) / 2;
            let cx = row_x0 + col * (eff_card_w + gap);
            let cy = y + header_h + row * (card_h + gap);
            cards.push(Rectangle::new(Point::from((cx, cy)), Size::from((eff_card_w, card_h))));
        }
        (panel, cards)
    }

    pub fn hit_test(&self, pt: Point<f64, Logical>, out_size: Size<i32, Logical>) -> Option<usize> {
        if !self.active {
            return None;
        }
        let (_, cards) = self.layout(out_size);
        let p = Point::from((pt.x.floor() as i32, pt.y.floor() as i32));
        cards.iter().position(|r| r.contains(p))
    }
}

/// 1:1 Win7 `Win+P` 4-card projection modes.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum ProjectionMode {
    #[default]
    ComputerOnly,
    Duplicate,
    Extend,
    ProjectorOnly,
}

impl ProjectionMode {
    pub const ALL: [Self; 4] = [
        Self::ComputerOnly,
        Self::Duplicate,
        Self::Extend,
        Self::ProjectorOnly,
    ];

    pub fn index(self) -> usize {
        match self {
            Self::ComputerOnly => 0,
            Self::Duplicate => 1,
            Self::Extend => 2,
            Self::ProjectorOnly => 3,
        }
    }

    pub fn from_index(i: usize) -> Self {
        Self::ALL[i % 4]
    }

    pub fn label_key(self) -> &'static str {
        match self {
            Self::ComputerOnly => "winp.computer_only",
            Self::Duplicate => "winp.duplicate",
            Self::Extend => "winp.extend",
            Self::ProjectorOnly => "winp.projector_only",
        }
    }
}

/// Exact Win7 125% `Win+P` flyout geometry (`882x186`).
pub const WINP_W: i32 = 882;
pub const WINP_H: i32 = 186;

#[derive(Debug, Clone, Default)]
pub struct WinPState {
    pub active: bool,
    pub current_mode: ProjectionMode,
    pub selected_idx: usize,
}

impl WinPState {
    pub fn open_or_cycle(&mut self) {
        if !self.active {
            self.active = true;
            self.selected_idx = (self.current_mode.index() + 1) % 4;
        } else {
            self.selected_idx = (self.selected_idx + 1) % 4;
        }
    }

    pub fn step(&mut self, delta: isize) {
        let next = (((self.selected_idx as isize + delta) % 4) + 4) % 4;
        self.selected_idx = next as usize;
    }

    pub fn confirm(&mut self) -> ProjectionMode {
        let m = ProjectionMode::from_index(self.selected_idx);
        self.current_mode = m;
        self.active = false;
        m
    }

    pub fn cancel(&mut self) {
        self.active = false;
    }

    pub fn rect(&self, out_size: Size<i32, Logical>) -> Rectangle<i32, Logical> {
        let w = WINP_W.min(out_size.w - 32);
        let h = WINP_H;
        Rectangle::new(
            Point::from(((out_size.w - w) / 2, ((out_size.h - h) / 2).max(40))),
            Size::from((w, h)),
        )
    }

    pub fn hit_test(&self, pt: Point<f64, Logical>, out_size: Size<i32, Logical>) -> Option<usize> {
        if !self.active {
            return None;
        }
        let r = self.rect(out_size);
        let p = Point::from((pt.x.floor() as i32, pt.y.floor() as i32));
        if !r.contains(p) {
            return None;
        }
        let lx = p.x - r.loc.x - 22;
        let ly = p.y - r.loc.y;
        if !(36..=170).contains(&ly) || lx < 0 {
            return None;
        }
        let card_step = (r.size.w - 44) / 4;
        let idx = (lx / card_step.max(1)) as usize;
        if idx < 4 { Some(idx) } else { None }
    }
}

/// Cached Cairo/Pango overlay renderer for `Alt+Tab` and `Win+P` switchers.
pub struct SwitcherRenderer {
    last_alttab_sig: String,
    alttab_buf: Option<MemoryRenderBuffer>,
    last_winp_sig: String,
    winp_buf: Option<MemoryRenderBuffer>,
}

impl SwitcherRenderer {
    pub fn new() -> Self {
        Self {
            last_alttab_sig: String::new(),
            alttab_buf: None,
            last_winp_sig: String::new(),
            winp_buf: None,
        }
    }

    pub fn render_alttab_chrome(
        &mut self,
        alttab: &AltTabState,
        out_size: Size<i32, Logical>,
        lang: Lang,
    ) -> Option<&MemoryRenderBuffer> {
        let (panel, cards) = alttab.layout(out_size);
        let active_title = match alttab.entries.get(alttab.selected_idx) {
            Some(AltTabEntry::Window { title, .. }) => title.as_str(),
            _ => t(lang, "switcher.desktop"),
        };
        let sig = format!(
            "{}x{}|{}|{}|{}|{}",
            panel.size.w,
            panel.size.h,
            alttab.selected_idx,
            alttab.entries.len(),
            lang.code(),
            active_title
        );
        if sig == self.last_alttab_sig && self.alttab_buf.is_some() {
            return self.alttab_buf.as_ref();
        }
        let alttab_focus_sp = load_atlas_sprite_native("alttab-focus");
        self.alttab_buf = render_to_memory_buffer(panel.size.w, panel.size.h, |f, cr| unsafe {
            draw_glass_text(
                f,
                cr,
                active_title,
                "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans Bold 10.5",
                16.0,
                12.0,
                panel.size.w - 32,
                1,
            );
            for (i, card) in cards.iter().enumerate() {
                let lx = (card.loc.x - panel.loc.x) as f64;
                let ly = (card.loc.y - panel.loc.y) as f64;
                let cw = card.size.w as f64;
                let ch = card.size.h as f64;
                let selected = i == alttab.selected_idx;

                if selected {
                    if let Some(ref sp) = alttab_focus_sp {
                        draw_nine_slice(f, cr, sp.w, sp.h, &sp.argb, lx, ly, cw, ch, [3, 3, 12, 12], 0.96);
                    } else {
                        path_rounded_rect(f, cr, lx, ly, cw, ch, 5.0);
                        (f.set_rgba)(cr, 0.45, 0.78, 1.0, 0.16);
                        (f.fill_preserve)(cr);
                        (f.set_rgba)(cr, 0.90, 0.98, 1.0, 0.96);
                        (f.set_lw)(cr, 2.2);
                        (f.stroke)(cr);
                    }
                } else {
                    path_rounded_rect(f, cr, lx, ly, cw, ch, 5.0);
                    (f.set_rgba)(cr, 0.90, 0.96, 1.0, 0.08);
                    (f.fill_preserve)(cr);
                    (f.set_rgba)(cr, 0.90, 0.96, 1.0, 0.40);
                    (f.set_lw)(cr, 1.0);
                    (f.stroke)(cr);
                }

                if matches!(alttab.entries.get(i), Some(AltTabEntry::Desktop)) {
                    // Win7 Desktop card glyph
                    path_rounded_rect(f, cr, lx + 26.0, ly + 20.0, cw - 52.0, ch - 52.0, 4.0);
                    (f.set_rgba)(cr, 0.14, 0.48, 0.84, 0.85);
                    (f.fill_preserve)(cr);
                    (f.set_rgba)(cr, 0.92, 0.98, 1.0, 0.86);
                    (f.set_lw)(cr, 1.2);
                    (f.stroke)(cr);
                    draw_glass_text(
                        f,
                        cr,
                        t(lang, "switcher.desktop"),
                        "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 9.0",
                        lx + 6.0,
                        ly + ch - 24.0,
                        card.size.w - 12,
                        1,
                    );
                }
            }
        });
        self.last_alttab_sig = sig;
        self.alttab_buf.as_ref()
    }

    pub fn render_winp(
        &mut self,
        winp: &WinPState,
        out_size: Size<i32, Logical>,
        lang: Lang,
    ) -> Option<&MemoryRenderBuffer> {
        let r = winp.rect(out_size);
        let sig = format!(
            "{}x{}|{}|{}|{}",
            r.size.w,
            r.size.h,
            winp.selected_idx,
            winp.current_mode.index(),
            lang.code()
        );
        if sig == self.last_winp_sig && self.winp_buf.is_some() {
            return self.winp_buf.as_ref();
        }
        self.winp_buf = render_to_memory_buffer(r.size.w, r.size.h, |f, cr| unsafe {
            draw_glass_text(
                f,
                cr,
                t(lang, "winp.title"),
                "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans Bold 10.2",
                22.0,
                10.0,
                r.size.w - 44,
                0,
            );
            let inner_w = r.size.w - 44;
            let gap = 12;
            let cw = ((inner_w - gap * 3) / 4).max(120);
            let ch = 128;
            for (i, mode) in ProjectionMode::ALL.iter().enumerate() {
                let cx = (22 + (i as i32) * (cw + gap)) as f64;
                let cy = 38.0;
                let sel = i == winp.selected_idx;
                let cur = *mode == winp.current_mode;

                path_rounded_rect(f, cr, cx, cy, cw as f64, ch as f64, 5.0);
                if sel {
                    (f.set_rgba)(cr, 0.72, 0.90, 1.0, 0.36);
                    (f.fill_preserve)(cr);
                    (f.set_rgba)(cr, 0.96, 0.99, 1.0, 0.95);
                    (f.set_lw)(cr, 2.0);
                    (f.stroke)(cr);
                } else {
                    (f.set_rgba)(cr, 0.96, 0.98, 1.0, 0.14);
                    (f.fill_preserve)(cr);
                    (f.set_rgba)(cr, 0.92, 0.97, 1.0, if cur { 0.75 } else { 0.38 });
                    (f.set_lw)(cr, 1.0);
                    (f.stroke)(cr);
                }

                // Draw crisp vector monitor/projector icons matching Win7 DisplaySwitch.exe!
                let mx = cx + cw as f64 * 0.5;
                let my = cy + 44.0;
                let draw_monitor = |x: f64, y: f64, active: bool| {
                    path_rounded_rect(f, cr, x - 24.0, y - 18.0, 48.0, 32.0, 3.0);
                    if active {
                        (f.set_rgba)(cr, 0.18, 0.62, 0.96, 0.95);
                    } else {
                        (f.set_rgba)(cr, 0.25, 0.34, 0.44, 0.52);
                    }
                    (f.fill_preserve)(cr);
                    (f.set_rgba)(cr, 0.95, 0.99, 1.0, 0.90);
                    (f.set_lw)(cr, 1.5);
                    (f.stroke)(cr);
                    (f.rect)(cr, x - 9.0, y + 15.0, 18.0, 4.0);
                    (f.set_rgba)(cr, 0.90, 0.95, 1.0, 0.85);
                    (f.fill)(cr);
                };
                match mode {
                    ProjectionMode::ComputerOnly => draw_monitor(mx, my, true),
                    ProjectionMode::Duplicate => {
                        draw_monitor(mx - 22.0, my, true);
                        draw_monitor(mx + 22.0, my, true);
                        draw_pango_aligned(f, cr, "=", "Segoe UI, Sans Bold 12", mx - 10.0, my - 10.0, 20, 1, (1.0, 1.0, 1.0, 0.95));
                    }
                    ProjectionMode::Extend => {
                        draw_monitor(mx - 26.0, my, true);
                        draw_monitor(mx + 26.0, my, true);
                        draw_pango_aligned(f, cr, "↔", "Segoe UI, Sans Bold 11", mx - 10.0, my - 10.0, 20, 1, (1.0, 1.0, 1.0, 0.95));
                    }
                    ProjectionMode::ProjectorOnly => {
                        draw_monitor(mx - 22.0, my, false);
                        draw_monitor(mx + 22.0, my, true);
                    }
                }

                draw_glass_text(
                    f,
                    cr,
                    t(lang, mode.label_key()),
                    "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 9.2",
                    cx + 6.0,
                    cy + 92.0,
                    cw - 12,
                    1,
                );
            }
        });
        self.last_winp_sig = sig;
        self.winp_buf.as_ref()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_alttab_open_step_confirm_and_layout() {
        let mut at = AltTabState::default();
        at.open(
            vec![
                (AeroWindowKey::X11(1), "Explorer".into()),
                (AeroWindowKey::X11(2), "Notepad".into()),
            ],
            false,
        );
        assert!(at.active);
        assert_eq!(at.entries.len(), 3); // 2 windows + Desktop
        assert_eq!(at.selected_idx, 1);
        at.step(1);
        assert_eq!(at.selected_idx, 2);
        let (panel, cards) = at.layout(Size::from((2560, 1440)));
        assert_eq!(cards.len(), 3);
        assert!(panel.size.w > 400);
        let chosen = at.confirm();
        assert_eq!(chosen, Some(AltTabEntry::Desktop));
        assert!(!at.active);
    }

    #[test]
    fn test_winp_cycle_confirm_and_hit_test() {
        let mut wp = WinPState::default();
        assert_eq!(wp.current_mode, ProjectionMode::ComputerOnly);
        wp.open_or_cycle();
        assert!(wp.active);
        assert_eq!(wp.selected_idx, 1); // Duplicate
        wp.step(1);
        assert_eq!(wp.selected_idx, 2); // Extend
        let out = Size::from((2560, 1440));
        let r = wp.rect(out);
        assert_eq!(r.size, Size::from((WINP_W, WINP_H)));
        let hit = wp.hit_test(
            Point::from(((r.loc.x + 60) as f64, (r.loc.y + 80) as f64)),
            out,
        );
        assert_eq!(hit, Some(0));
        assert_eq!(wp.confirm(), ProjectionMode::Extend);
        assert!(!wp.active);
    }

    #[test]
    fn test_alttab_reverse_wrap_and_cancel() {
        let mut at = AltTabState::default();
        at.open(vec![(AeroWindowKey::X11(10), "A".into()), (AeroWindowKey::X11(11), "B".into())], true);
        assert_eq!(at.selected_idx, 2); // Desktop selected on Alt+Shift+Tab
        at.step(-1);
        assert_eq!(at.selected_idx, 1);
        at.cancel();
        assert!(!at.active && at.entries.is_empty());
    }

    #[test]
    fn test_winp_all_4_modes_and_negative_step() {
        let mut wp = WinPState::default();
        wp.active = true;
        wp.selected_idx = 0;
        wp.step(-1);
        assert_eq!(wp.selected_idx, 3);
        assert_eq!(ProjectionMode::from_index(3), ProjectionMode::ProjectorOnly);
        for m in ProjectionMode::ALL {
            assert!(!t(Lang::ZhCn, m.label_key()).is_empty());
        }
    }

    #[test]
    fn test_alttab_multi_row_wrap_beyond_7_windows() {
        let mut at = AltTabState::default();
        let wins: Vec<(AeroWindowKey, String)> = (1..=10)
            .map(|i| (AeroWindowKey::X11(i), format!("Window {i}")))
            .collect();
        at.open(wins, false);
        assert_eq!(at.entries.len(), 11); // 10 windows + Desktop
        let (panel, cards) = at.layout(Size::from((2560, 1440)));
        assert_eq!(cards.len(), 11);
        // Row 0 has cards 0..7, Row 1 has cards 7..11 strictly below Row 0
        assert!(cards[7].loc.y > cards[0].loc.y + cards[0].size.h);
        assert!(panel.size.h > cards[0].size.h * 2);
        // Hit-test on a second-row card works accurately
        let c9 = cards[9];
        assert_eq!(
            at.hit_test(
                Point::from(((c9.loc.x + 20) as f64, (c9.loc.y + 20) as f64)),
                Size::from((2560, 1440)),
            ),
            Some(9)
        );
    }
}

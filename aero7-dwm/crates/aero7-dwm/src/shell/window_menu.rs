//! Authentic Windows 7 Window System Menu (opened via 20x20 SSD Titlebar Icon click,
//! titlebar right-click, or `Alt+Space`).
//!
//! Renders classic crisp Win7 Win32 light menu chrome (`#F0F0F0` surface, `#979797` outer border,
//! 28px icon gutter, sky-blue selection pill, bold `Close  Alt+F4`, disabled muted items) using
//! ClearType 120 DPI typography across all 5 supported languages.

use std::ffi::c_void;

use smithay::{
    backend::renderer::element::memory::MemoryRenderBuffer,
    utils::{Logical, Point, Rectangle, Size},
};

use crate::{
    config::AERO_TASKBAR_H_PX,
    shell::{
        cairo_util::{
            ShellCairoFns, draw_pango_aligned, draw_pango_text, path_rounded_rect,
            render_to_memory_buffer,
        },
        i18n::{Lang, t},
    },
    wm::AeroWindowKey,
};

const MENU_W: i32 = 188;
const ROW_H: i32 = 24;
const SEP_H: i32 = 8;
const PAD_Y: i32 = 4;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum WindowMenuAction {
    Restore,
    Move,
    Size,
    Minimize,
    Maximize,
    Close,
}

#[derive(Debug, Clone, Copy)]
pub struct WindowMenuRow {
    pub action: Option<WindowMenuAction>,
    pub label_key: &'static str,
    pub accel: &'static str,
    pub enabled: bool,
    pub bold: bool,
    pub y: i32,
    pub h: i32,
}

#[derive(Debug, Clone)]
pub struct WindowSystemMenu {
    pub window_key: AeroWindowKey,
    pub origin: Point<i32, Logical>,
    pub is_maximized: bool,
    pub hovered_idx: Option<usize>,
    pub rows: Vec<WindowMenuRow>,
    pub total_h: i32,
}

impl WindowSystemMenu {
    pub fn open_at(
        window_key: AeroWindowKey,
        anchor: Point<i32, Logical>,
        out_size: Size<i32, Logical>,
        is_maximized: bool,
        can_minimize: bool,
        can_maximize: bool,
        can_close: bool,
    ) -> Self {
        let specs: &[(Option<WindowMenuAction>, &str, &str, bool, bool)] = &[
            (Some(WindowMenuAction::Restore), "sysmenu.restore", "", is_maximized, false),
            (Some(WindowMenuAction::Move), "sysmenu.move", "", !is_maximized, false),
            (Some(WindowMenuAction::Size), "sysmenu.size", "", !is_maximized, false),
            (Some(WindowMenuAction::Minimize), "sysmenu.minimize", "", can_minimize, false),
            (Some(WindowMenuAction::Maximize), "sysmenu.maximize", "", can_maximize && !is_maximized, false),
            (None, "", "", false, false),
            (Some(WindowMenuAction::Close), "sysmenu.close", "Alt+F4", can_close, true),
        ];

        let mut rows = Vec::with_capacity(specs.len());
        let mut y = PAD_Y;
        for &(action, label_key, accel, enabled, bold) in specs {
            let h = if action.is_some() { ROW_H } else { SEP_H };
            rows.push(WindowMenuRow {
                action,
                label_key,
                accel,
                enabled,
                bold,
                y,
                h,
            });
            y += h;
        }
        let total_h = y + PAD_Y;

        let max_x = (out_size.w - MENU_W - 4).max(4);
        let max_y = (out_size.h - AERO_TASKBAR_H_PX - total_h - 4).max(4);
        let origin = Point::from((anchor.x.clamp(4, max_x), anchor.y.clamp(4, max_y)));

        Self {
            window_key,
            origin,
            is_maximized,
            hovered_idx: None,
            rows,
            total_h,
        }
    }

    pub fn rect(&self) -> Rectangle<i32, Logical> {
        Rectangle::new(self.origin, Size::from((MENU_W, self.total_h)))
    }

    pub fn hit_index(&self, pt: Point<f64, Logical>) -> Option<usize> {
        let p = Point::from((pt.x.floor() as i32, pt.y.floor() as i32));
        if !self.rect().contains(p) {
            return None;
        }
        let ly = p.y - self.origin.y;
        self.rows
            .iter()
            .position(|r| r.action.is_some() && r.enabled && ly >= r.y && ly < r.y + r.h)
    }

    pub fn hit_action(&self, pt: Point<f64, Logical>) -> Option<WindowMenuAction> {
        let idx = self.hit_index(pt)?;
        self.rows.get(idx).and_then(|r| if r.enabled { r.action } else { None })
    }

    /// Move keyboard highlight up (`delta = -1`) or down (`delta = 1`) across enabled action rows.
    pub fn step_selection(&mut self, delta: isize) -> bool {
        let enabled_idxs: Vec<usize> = self
            .rows
            .iter()
            .enumerate()
            .filter_map(|(i, r)| (r.action.is_some() && r.enabled).then_some(i))
            .collect();
        if enabled_idxs.is_empty() {
            return false;
        }
        let next = match self.hovered_idx.and_then(|h| enabled_idxs.iter().position(|&i| i == h)) {
            Some(pos) => {
                let n = enabled_idxs.len() as isize;
                enabled_idxs[((pos as isize + delta).rem_euclid(n)) as usize]
            }
            None => {
                if delta < 0 {
                    enabled_idxs[enabled_idxs.len() - 1]
                } else {
                    enabled_idxs[0]
                }
            }
        };
        self.hovered_idx = Some(next);
        true
    }

    /// Return the currently highlighted enabled `WindowMenuAction` (for `Return` / `Space`).
    pub fn selected_action(&self) -> Option<WindowMenuAction> {
        let idx = self.hovered_idx?;
        self.rows.get(idx).and_then(|r| if r.enabled { r.action } else { None })
    }

    /// Resolve a Win7 System Menu mnemonic (`R` Restore, `M` Move, `S` Size, `N` Minimize,
    /// `X` Maximize, `C` Close) strictly against currently enabled rows.
    pub fn mnemonic_action(&self, ch: char) -> Option<WindowMenuAction> {
        let target = match ch.to_ascii_uppercase() {
            'R' => WindowMenuAction::Restore,
            'M' => WindowMenuAction::Move,
            'S' => WindowMenuAction::Size,
            'N' => WindowMenuAction::Minimize,
            'X' => WindowMenuAction::Maximize,
            'C' => WindowMenuAction::Close,
            _ => return None,
        };
        self.rows
            .iter()
            .find(|r| r.action == Some(target) && r.enabled)
            .and_then(|r| r.action)
    }
}

unsafe fn fill_rect_rgba(f: &ShellCairoFns, cr: *mut c_void, x: f64, y: f64, w: f64, h: f64, rgba: (f64, f64, f64, f64)) {
    (f.set_rgba)(cr, rgba.0, rgba.1, rgba.2, rgba.3);
    (f.rect)(cr, x, y, w, h);
    (f.fill)(cr);
}

unsafe fn stroke_rect_rgba(f: &ShellCairoFns, cr: *mut c_void, x: f64, y: f64, w: f64, h: f64, lw: f64, rgba: (f64, f64, f64, f64)) {
    (f.set_rgba)(cr, rgba.0, rgba.1, rgba.2, rgba.3);
    (f.set_lw)(cr, lw);
    (f.rect)(cr, x, y, w, h);
    (f.stroke)(cr);
}

/// Cached Cairo renderer for the classic Win7 Window System Menu.
pub struct WindowMenuRenderer {
    sig: (usize, bool, Option<usize>, Lang, u32),
    buf: Option<MemoryRenderBuffer>,
}

impl WindowMenuRenderer {
    pub fn new() -> Self {
        Self {
            sig: (0, false, None, Lang::En, 0),
            buf: None,
        }
    }

    pub fn render(&mut self, menu: &WindowSystemMenu, lang: Lang) -> Option<&MemoryRenderBuffer> {
        let dpi = crate::shell::cairo_util::cleartype_dpi();
        let sig = (menu.rows.len(), menu.is_maximized, menu.hovered_idx, lang, dpi);
        if self.sig == sig && self.buf.is_some() {
            return self.buf.as_ref();
        }
        let w = MENU_W;
        let h = menu.total_h;
        let buf = render_to_memory_buffer(w, h, |f, cr| unsafe {
            // Classic Win7 Win32 light menu container (#F0F0F0 + #979797 outer + white inner bevel)
            fill_rect_rgba(f, cr, 0.0, 0.0, w as f64, h as f64, (0.941, 0.941, 0.941, 0.98));
            stroke_rect_rgba(f, cr, 0.5, 0.5, (w - 1) as f64, (h - 1) as f64, 1.0, (0.59, 0.59, 0.59, 0.98));
            stroke_rect_rgba(f, cr, 1.5, 1.5, (w - 3) as f64, (h - 3) as f64, 1.0, (1.0, 1.0, 1.0, 0.95));

            // Left icon gutter separator line at x = 28px
            fill_rect_rgba(f, cr, 28.0, 3.0, 1.0, (h - 6) as f64, (0.89, 0.89, 0.89, 1.0));
            fill_rect_rgba(f, cr, 29.0, 3.0, 1.0, (h - 6) as f64, (1.0, 1.0, 1.0, 0.95));

            for (idx, row) in menu.rows.iter().enumerate() {
                if row.action.is_none() {
                    let sy = row.y as f64 + (row.h as f64 * 0.5);
                    fill_rect_rgba(f, cr, 31.0, sy, (w - 36) as f64, 1.0, (0.85, 0.85, 0.85, 1.0));
                    fill_rect_rgba(f, cr, 31.0, sy + 1.0, (w - 36) as f64, 1.0, (1.0, 1.0, 1.0, 0.95));
                    continue;
                }

                let hovered = menu.hovered_idx == Some(idx) && row.enabled;
                if hovered {
                    path_rounded_rect(f, cr, 3.0, row.y as f64 + 1.0, (w - 6) as f64, (row.h - 2) as f64, 2.5);
                    (f.set_rgba)(cr, 0.82, 0.91, 0.99, 0.95);
                    (f.fill_preserve)(cr);
                    (f.set_rgba)(cr, 0.49, 0.68, 0.86, 0.95);
                    (f.set_lw)(cr, 1.0);
                    (f.stroke)(cr);
                }

                // Subtle vector Win32 mini-glyph inside left gutter
                let gx = 10.0;
                let gy = row.y as f64 + 7.0;
                let gcol = if row.enabled { (0.14, 0.16, 0.20, 0.90) } else { (0.62, 0.64, 0.68, 0.75) };
                match row.action {
                    Some(WindowMenuAction::Restore) => {
                        stroke_rect_rgba(f, cr, gx + 2.0, gy, 7.0, 6.0, 1.0, gcol);
                        stroke_rect_rgba(f, cr, gx, gy + 3.0, 7.0, 6.0, 1.0, gcol);
                    }
                    Some(WindowMenuAction::Minimize) => {
                        fill_rect_rgba(f, cr, gx + 1.0, gy + 7.0, 8.0, 2.0, gcol);
                    }
                    Some(WindowMenuAction::Maximize) => {
                        stroke_rect_rgba(f, cr, gx + 0.5, gy + 0.5, 9.0, 8.0, 1.2, gcol);
                        fill_rect_rgba(f, cr, gx + 0.5, gy + 0.5, 9.0, 2.5, gcol);
                    }
                    Some(WindowMenuAction::Close) => {
                        (f.set_rgba)(cr, gcol.0, gcol.1, gcol.2, gcol.3);
                        (f.set_lw)(cr, 1.6);
                        (f.move_to)(cr, gx + 1.0, gy + 1.0);
                        (f.line_to)(cr, gx + 9.0, gy + 9.0);
                        (f.move_to)(cr, gx + 9.0, gy + 1.0);
                        (f.line_to)(cr, gx + 1.0, gy + 9.0);
                        (f.stroke)(cr);
                    }
                    _ => {}
                }

                let txt_col = if row.enabled {
                    (0.06, 0.08, 0.10, 0.98)
                } else {
                    (0.54, 0.56, 0.58, 0.90)
                };
                let font = if row.bold {
                    "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans Bold 9"
                } else {
                    "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 9"
                };
                let label = t(lang, row.label_key);
                draw_pango_text(f, cr, label, font, 34.0, row.y as f64 + 3.0, w - 92, txt_col);
                if !row.accel.is_empty() {
                    draw_pango_aligned(
                        f,
                        cr,
                        row.accel,
                        "Segoe UI, Sans 9",
                        (w - 64) as f64,
                        row.y as f64 + 3.0,
                        56,
                        2,
                        txt_col,
                    );
                }
            }
        });
        self.sig = sig;
        self.buf = buf;
        self.buf.as_ref()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_window_system_menu_states_and_clamping() {
        let key = AeroWindowKey::X11(42);
        let out = Size::from((2560, 1440));

        let m_rest = WindowSystemMenu::open_at(key.clone(), Point::from((200, 120)), out, false, true, true, true);
        assert!(!m_rest.rows[0].enabled);
        assert!(m_rest.rows[4].enabled);
        assert!(m_rest.rows[6].enabled);

        let m_max = WindowSystemMenu::open_at(key, Point::from((2500, 1410)), out, true, true, true, true);
        assert!(m_max.rows[0].enabled);
        assert!(!m_max.rows[1].enabled);
        assert!(!m_max.rows[4].enabled);
        let r = m_max.rect();
        assert!(r.loc.x + r.size.w <= out.w);
        assert!(r.loc.y + r.size.h <= out.h - AERO_TASKBAR_H_PX);

        let restore_pt = Point::from(((r.loc.x + 50) as f64, (r.loc.y + m_max.rows[0].y + 8) as f64));
        assert_eq!(m_max.hit_action(restore_pt), Some(WindowMenuAction::Restore));
        let max_pt = Point::from(((r.loc.x + 50) as f64, (r.loc.y + m_max.rows[4].y + 8) as f64));
        assert_eq!(m_max.hit_action(max_pt), None);
    }

    #[test]
    fn test_window_system_menu_keyboard_navigation_and_mnemonics() {
        let key = AeroWindowKey::X11(99);
        let out = Size::from((2560, 1440));
        // Restored window: Restore(0) is disabled, Move(1)..Maximize(4) + Close(6) enabled, separator(5) skipped
        let mut m = WindowSystemMenu::open_at(key.clone(), Point::from((200, 120)), out, false, true, true, true);
        assert_eq!(m.selected_action(), None);
        assert!(m.step_selection(1));
        assert_eq!(m.selected_action(), Some(WindowMenuAction::Move));
        assert!(m.step_selection(1));
        assert_eq!(m.selected_action(), Some(WindowMenuAction::Size));
        assert!(m.step_selection(1));
        assert_eq!(m.selected_action(), Some(WindowMenuAction::Minimize));
        assert!(m.step_selection(1));
        assert_eq!(m.selected_action(), Some(WindowMenuAction::Maximize));
        // Next Down skips separator(5) directly to Close(6)
        assert!(m.step_selection(1));
        assert_eq!(m.selected_action(), Some(WindowMenuAction::Close));
        // Wraps around skipping disabled Restore(0) back to Move(1)
        assert!(m.step_selection(1));
        assert_eq!(m.selected_action(), Some(WindowMenuAction::Move));
        // Up wraps back to Close(6)
        assert!(m.step_selection(-1));
        assert_eq!(m.selected_action(), Some(WindowMenuAction::Close));

        // Mnemonics respect enabled state: R disabled on restored, X/N/C/M/S enabled!
        assert_eq!(m.mnemonic_action('r'), None);
        assert_eq!(m.mnemonic_action('X'), Some(WindowMenuAction::Maximize));
        assert_eq!(m.mnemonic_action('n'), Some(WindowMenuAction::Minimize));
        assert_eq!(m.mnemonic_action('c'), Some(WindowMenuAction::Close));
        assert_eq!(m.mnemonic_action('m'), Some(WindowMenuAction::Move));
        assert_eq!(m.mnemonic_action('s'), Some(WindowMenuAction::Size));

        // Maximized window: R enabled, M/S/X disabled
        let m_max = WindowSystemMenu::open_at(key, Point::from((200, 120)), out, true, true, true, true);
        assert_eq!(m_max.mnemonic_action('r'), Some(WindowMenuAction::Restore));
        assert_eq!(m_max.mnemonic_action('m'), None);
        assert_eq!(m_max.mnemonic_action('x'), None);
    }
}

//! Track B4 — Compositor-side WGestures ShellBridge Unix Socket Server (Frozen Contract 2).
//!
//! Exposes `$XDG_RUNTIME_DIR/aero7-dwm-wgestures.sock` so `wgestures-daemon` works natively on
//! `aero7-dwm` with 75Hz gesture trails, window context matching, and window actions while keeping
//! zero reverse coupling in `wgestures-linux/`.

use std::{
    io::{ErrorKind, Read, Write},
    os::unix::net::{UnixListener, UnixStream},
    path::PathBuf,
    time::{Instant, SystemTime, UNIX_EPOCH},
};

use smithay::{
    backend::renderer::element::memory::MemoryRenderBuffer,
    utils::{Logical, Point, Rectangle, Size},
};
use tracing::{info, warn};

use crate::shell::{
    cairo_util::{draw_glass_text, path_rounded_rect, render_to_memory_buffer},
    dbus_bridge::{JsonVal, json_escape, parse_json},
};

/// Window context snapshot matching WGestures Contract 2 §2.3.
#[derive(Debug, Clone, Default)]
pub struct WgWindowContext {
    pub x: i32,
    pub y: i32,
    pub win_id: u32,
    pub app_id: String,
    pub wm_class: String,
    pub title: String,
    pub is_maximized: bool,
    pub is_desktop: bool,
}

impl WgWindowContext {
    pub fn to_json(&self) -> String {
        format!(
            "{{\"x\":{},\"y\":{},\"monitor\":0,\"win_id\":{},\"pid\":0,\"app_id\":\"{}\",\"wm_class\":\"{}\",\"exe_path\":\"\",\"display_name\":\"{}\",\"icon_name\":\"\",\"title\":\"{}\",\"is_fullscreen\":false,\"is_above\":false,\"is_maximized\":{},\"is_desktop\":{}}}",
            self.x,
            self.y,
            self.win_id,
            json_escape(&self.app_id),
            json_escape(&self.wm_class),
            json_escape(&self.app_id),
            json_escape(&self.title),
            self.is_maximized,
            self.is_desktop
        )
    }
}

/// Active native compositor gesture trail + floating HUD pill state.
#[derive(Debug, Clone)]
pub struct GestureTrailOverlay {
    pub active: bool,
    pub points: Vec<(f64, f64)>,
    pub color_rgb: (f64, f64, f64),
    pub width: f64,
    pub label: String,
    pub show_path: bool,
    pub show_label: bool,
    pub generation: u64,
    pub last_sample_emit: Instant,
}

impl Default for GestureTrailOverlay {
    fn default() -> Self {
        Self {
            active: false,
            points: Vec::new(),
            color_rgb: (0.15, 0.85, 0.97),
            width: 4.0,
            label: String::new(),
            show_path: true,
            show_label: true,
            generation: 0,
            last_sample_emit: Instant::now(),
        }
    }
}

#[derive(Debug, Clone)]
pub enum WgIncomingRequest {
    WindowAction { win_id: u32, op: String },
}

pub struct WgesturesIpcServer {
    pub socket_path: Option<PathBuf>,
    listener: Option<UnixListener>,
    client: Option<UnixStream>,
    read_buf: String,
    pub trail: GestureTrailOverlay,
    last_render_gen: u64,
    trail_buf: Option<MemoryRenderBuffer>,
}

impl WgesturesIpcServer {
    pub fn start_local() -> Self {
        let mut srv = Self {
            socket_path: None,
            listener: None,
            client: None,
            read_buf: String::new(),
            trail: GestureTrailOverlay::default(),
            last_render_gen: 0,
            trail_buf: None,
        };
        let runtime_dir = std::env::var("XDG_RUNTIME_DIR").unwrap_or_else(|_| "/tmp".to_string());
        let sock_path = PathBuf::from(runtime_dir).join("aero7-dwm-wgestures.sock");
        let _ = std::fs::remove_file(&sock_path);
        match UnixListener::bind(&sock_path) {
            Ok(l) => {
                let _ = l.set_nonblocking(true);
                info!(sock = %sock_path.display(), "Listening for WGestures ShellBridge Contract 2 IPC");
                srv.listener = Some(l);
                srv.socket_path = Some(sock_path);
            }
            Err(err) => warn!(?err, "Failed to bind aero7-dwm-wgestures.sock"),
        }
        srv
    }

    pub fn record_pointer_sample(&mut self, pt: Point<f64, Logical>) {
        if !self.trail.active {
            return;
        }
        self.trail.points.push((pt.x, pt.y));
        if self.trail.points.len() > 256 {
            self.trail.points.remove(0);
        }
        self.trail.generation = self.trail.generation.wrapping_add(1);
        if self.trail.last_sample_emit.elapsed().as_millis() >= 14 {
            self.trail.last_sample_emit = Instant::now();
            let ts_ms = SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .map(|d| d.as_millis() as u64)
                .unwrap_or(0);
            let msg = format!(
                "{{\"event\":\"StrokeSample\",\"x\":{},\"y\":{},\"ts_ms\":{}}}\n",
                pt.x.round() as i32,
                pt.y.round() as i32,
                ts_ms
            );
            self.write_raw(&msg);
        }
    }

    fn write_raw(&mut self, msg: &str) {
        if let Some(ref mut c) = self.client {
            if let Err(e) = c.write_all(msg.as_bytes()) {
                if e.kind() != ErrorKind::WouldBlock {
                    self.client = None;
                }
            }
        }
    }

    /// Poll non-blocking socket for Contract 2 RPCs, replying immediately and returning any window actions.
    pub fn poll_io(
        &mut self,
        pointer_ctx: &WgWindowContext,
        focused_ctx: &WgWindowContext,
        monitors: &[Rectangle<i32, Logical>],
    ) -> (Vec<WgIncomingRequest>, bool) {
        let mut actions = Vec::new();
        let mut dirty = false;

        if let Some(ref listener) = self.listener {
            if let Ok((stream, _)) = listener.accept() {
                let _ = stream.set_nonblocking(true);
                self.client = Some(stream);
                self.read_buf.clear();
            }
        }

        let mut lines = Vec::new();
        let mut drop_client = false;
        if let Some(ref mut stream) = self.client {
            let mut buf = [0u8; 4096];
            loop {
                match stream.read(&mut buf) {
                    Ok(0) => {
                        drop_client = true;
                        break;
                    }
                    Ok(n) => {
                        self.read_buf.push_str(&String::from_utf8_lossy(&buf[..n]));
                        while let Some(pos) = self.read_buf.find('\n') {
                            let l = self.read_buf[..pos].trim().to_string();
                            self.read_buf.drain(..=pos);
                            if !l.is_empty() {
                                lines.push(l);
                            }
                        }
                    }
                    Err(e) if e.kind() == ErrorKind::WouldBlock => break,
                    Err(_) => {
                        drop_client = true;
                        break;
                    }
                }
            }
        }
        if drop_client {
            self.client = None;
        }

        for line in lines {
            if let Some((reply, maybe_act, changed)) =
                self.handle_rpc_line(&line, pointer_ctx, focused_ctx, monitors)
            {
                self.write_raw(&format!("{reply}\n"));
                if let Some(a) = maybe_act {
                    actions.push(a);
                }
                if changed {
                    dirty = true;
                }
            }
        }
        (actions, dirty)
    }

    pub fn handle_rpc_line(
        &mut self,
        line: &str,
        pointer_ctx: &WgWindowContext,
        focused_ctx: &WgWindowContext,
        monitors: &[Rectangle<i32, Logical>],
    ) -> Option<(String, Option<WgIncomingRequest>, bool)> {
        let JsonVal::Obj(map) = parse_json(line)? else {
            return None;
        };
        let id = map.get("id").and_then(JsonVal::as_u64).unwrap_or(0);
        let method = map.get("method").and_then(JsonVal::as_str)?;
        let params = map.get("params");

        match method {
            "Ping" => Some((format!("{{\"id\":{id},\"ok\":true,\"result\":\"0.5.0-aero7-dwm\"}}"), None, false)),
            "GetContextAtPointer" => Some((format!("{{\"id\":{id},\"ok\":true,\"result\":{}}}", pointer_ctx.to_json()), None, false)),
            "GetFocusedContext" => Some((format!("{{\"id\":{id},\"ok\":true,\"result\":{}}}", focused_ctx.to_json()), None, false)),
            "GetMonitorInfo" => {
                let mut arr = String::from("[");
                for (idx, r) in monitors.iter().enumerate() {
                    if idx > 0 {
                        arr.push(',');
                    }
                    arr.push_str(&format!(
                        "{{\"index\":{idx},\"x\":{},\"y\":{},\"width\":{},\"height\":{},\"scale\":1.0,\"primary\":{}}}",
                        r.loc.x, r.loc.y, r.size.w, r.size.h, idx == 0
                    ));
                }
                arr.push(']');
                Some((format!("{{\"id\":{id},\"ok\":true,\"result\":{arr}}}"), None, false))
            }
            "BeginTrail" => {
                self.trail.active = true;
                self.trail.points.clear();
                self.trail.label.clear();
                if let Some(JsonVal::Obj(p)) = params {
                    if let Some(JsonVal::Obj(opts)) = p.get("options") {
                        if let Some(hex) = opts.get("color").and_then(JsonVal::as_str) {
                            self.trail.color_rgb = parse_hex_rgb(hex);
                        }
                        if let Some(w) = opts.get("width").and_then(JsonVal::as_f64) {
                            self.trail.width = w.clamp(1.5, 12.0);
                        }
                        if let Some(sp) = opts.get("show_path").and_then(JsonVal::as_bool) {
                            self.trail.show_path = sp;
                        }
                        if let Some(sl) = opts.get("show_label").and_then(JsonVal::as_bool) {
                            self.trail.show_label = sl;
                        }
                        if let (Some(sx), Some(sy)) = (
                            opts.get("start_x").and_then(JsonVal::as_f64),
                            opts.get("start_y").and_then(JsonVal::as_f64),
                        ) {
                            self.trail.points.push((sx, sy));
                        }
                    }
                }
                self.trail.generation = self.trail.generation.wrapping_add(1);
                Some((format!("{{\"id\":{id},\"ok\":true,\"result\":true}}"), None, true))
            }
            "SetTrailFeedback" => {
                if let Some(JsonVal::Obj(p)) = params {
                    if let Some(JsonVal::Obj(fb)) = p.get("feedback") {
                        if let Some(hex) = fb.get("color").and_then(JsonVal::as_str) {
                            self.trail.color_rgb = parse_hex_rgb(hex);
                        }
                        if let Some(lbl) = fb.get("label").and_then(JsonVal::as_str) {
                            self.trail.label = lbl.to_string();
                        }
                    }
                }
                self.trail.generation = self.trail.generation.wrapping_add(1);
                Some((format!("{{\"id\":{id},\"ok\":true,\"result\":true}}"), None, true))
            }
            "EndTrail" => {
                self.trail.active = false;
                self.trail.points.clear();
                self.trail.label.clear();
                self.trail.generation = self.trail.generation.wrapping_add(1);
                Some((format!("{{\"id\":{id},\"ok\":true,\"result\":true}}"), None, true))
            }
            "WindowAction" => {
                let mut act = None;
                if let Some(JsonVal::Obj(p)) = params {
                    let win_id = p.get("win_id").and_then(JsonVal::as_u64).unwrap_or(0) as u32;
                    let op = p.get("op").and_then(JsonVal::as_str).unwrap_or("").to_string();
                    if !op.is_empty() {
                        act = Some(WgIncomingRequest::WindowAction { win_id, op });
                    }
                }
                Some((format!("{{\"id\":{id},\"ok\":true,\"result\":true}}"), act, true))
            }
            "PickWindow" => Some((format!("{{\"id\":{id},\"ok\":true,\"result\":{}}}", pointer_ctx.to_json()), None, false)),
            "GetClipboardText" => Some((format!("{{\"id\":{id},\"ok\":true,\"result\":\"\"}}"), None, false)),
            "SetClipboardText" | "SetHotZoneConfig" | "SetTrayState" => {
                Some((format!("{{\"id\":{id},\"ok\":true,\"result\":true}}"), None, false))
            }
            _ => Some((format!("{{\"id\":{id},\"ok\":false,\"error\":\"unknown method\"}}"), None, false)),
        }
    }

    pub fn render_trail_overlay(&mut self, out_size: Size<i32, Logical>) -> Option<&MemoryRenderBuffer> {
        if !self.trail.active || (self.trail.points.len() < 2 && self.trail.label.is_empty()) {
            return None;
        }
        if self.trail.generation == self.last_render_gen && self.trail_buf.is_some() {
            return self.trail_buf.as_ref();
        }
        let trail = self.trail.clone();
        self.trail_buf = render_to_memory_buffer(out_size.w, out_size.h, |f, cr| unsafe {
            if trail.show_path && trail.points.len() >= 2 {
                // White border stroke then colored core path matching WGestures 1.8.5.0 look
                (f.set_rgba)(cr, 1.0, 1.0, 1.0, 0.85);
                (f.set_lw)(cr, trail.width + 3.0);
                (f.move_to)(cr, trail.points[0].0, trail.points[0].1);
                for &(px, py) in trail.points.iter().skip(1) {
                    (f.line_to)(cr, px, py);
                }
                (f.stroke)(cr);

                (f.set_rgba)(cr, trail.color_rgb.0, trail.color_rgb.1, trail.color_rgb.2, 0.96);
                (f.set_lw)(cr, trail.width);
                (f.move_to)(cr, trail.points[0].0, trail.points[0].1);
                for &(px, py) in trail.points.iter().skip(1) {
                    (f.line_to)(cr, px, py);
                }
                (f.stroke)(cr);
            }
            if trail.show_label && !trail.label.is_empty() {
                let lw = 240.0;
                let lh = 38.0;
                let lx = (out_size.w as f64 - lw) * 0.5;
                let ly = (out_size.h as f64 * 0.62).min(out_size.h as f64 - 120.0);
                path_rounded_rect(f, cr, lx, ly, lw, lh, 6.0);
                (f.set_rgba)(cr, 0.08, 0.14, 0.24, 0.82);
                (f.fill_preserve)(cr);
                (f.set_rgba)(cr, trail.color_rgb.0, trail.color_rgb.1, trail.color_rgb.2, 0.92);
                (f.set_lw)(cr, 1.5);
                (f.stroke)(cr);
                draw_glass_text(f, cr, &trail.label, "Segoe UI, Microsoft YaHei, Sans Bold 10.5", lx + 10.0, ly + 8.0, 220, 1);
            }
        });
        self.last_render_gen = self.trail.generation;
        self.trail_buf.as_ref()
    }
}

impl Drop for WgesturesIpcServer {
    fn drop(&mut self) {
        if let Some(ref p) = self.socket_path {
            let _ = std::fs::remove_file(p);
        }
    }
}

fn parse_hex_rgb(hex: &str) -> (f64, f64, f64) {
    let s = hex.trim().trim_start_matches('#');
    if s.len() >= 6 {
        if let (Ok(r), Ok(g), Ok(b)) = (
            u8::from_str_radix(&s[0..2], 16),
            u8::from_str_radix(&s[2..4], 16),
            u8::from_str_radix(&s[4..6], 16),
        ) {
            return (r as f64 / 255.0, g as f64 / 255.0, b as f64 / 255.0);
        }
    }
    (0.15, 0.85, 0.97)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_wgestures_contract2_rpc_roundtrip() {
        let mut srv = WgesturesIpcServer {
            socket_path: None,
            listener: None,
            client: None,
            read_buf: String::new(),
            trail: GestureTrailOverlay::default(),
            last_render_gen: 0,
            trail_buf: None,
        };
        let ctx = WgWindowContext {
            x: 640,
            y: 360,
            win_id: 42,
            app_id: "aero7-explorer".into(),
            wm_class: "aero7-explorer".into(),
            title: "Documents".into(),
            is_maximized: false,
            is_desktop: false,
        };
        let mons = [Rectangle::new(Point::from((0, 0)), Size::from((2560, 1440)))];

        let (r_ping, _, _) = srv.handle_rpc_line(r#"{"id":1,"method":"Ping"}"#, &ctx, &ctx, &mons).unwrap();
        assert!(r_ping.contains("0.5.0-aero7-dwm"));

        let (r_ctx, _, _) = srv.handle_rpc_line(r#"{"id":2,"method":"GetContextAtPointer"}"#, &ctx, &ctx, &mons).unwrap();
        assert!(r_ctx.contains("aero7-explorer"));

        let (_, _, dirty) = srv.handle_rpc_line(r##"{"id":3,"method":"BeginTrail","params":{"options":{"color":"#27D9F8","start_x":100,"start_y":200}}}"##, &ctx, &ctx, &mons).unwrap();
        assert!(dirty && srv.trail.active && srv.trail.points.len() == 1);

        let (_, _, _) = srv.handle_rpc_line(r##"{"id":4,"method":"SetTrailFeedback","params":{"feedback":{"label":"Maximize","color":"#2DDD00"}}}"##, &ctx, &ctx, &mons).unwrap();
        assert_eq!(srv.trail.label, "Maximize");

        let (_, act, _) = srv.handle_rpc_line(r#"{"id":5,"method":"WindowAction","params":{"win_id":42,"op":"maximize_restore"}}"#, &ctx, &ctx, &mons).unwrap();
        assert!(matches!(act, Some(WgIncomingRequest::WindowAction { win_id: 42, ref op }) if op == "maximize_restore"));

        let (_, _, _) = srv.handle_rpc_line(r#"{"id":6,"method":"EndTrail","params":{"fade_out":true,"flash_accent":false}}"#, &ctx, &ctx, &mons).unwrap();
        assert!(!srv.trail.active);
    }

    #[test]
    fn test_wgestures_monitor_info_and_unknown_method() {
        let mut srv = WgesturesIpcServer {
            socket_path: None,
            listener: None,
            client: None,
            read_buf: String::new(),
            trail: GestureTrailOverlay::default(),
            last_render_gen: 0,
            trail_buf: None,
        };
        let ctx = WgWindowContext::default();
        let mons = [Rectangle::new(Point::from((0, 0)), Size::from((2560, 1440)))];
        let (mon_resp, _, _) = srv.handle_rpc_line(r#"{"id":10,"method":"GetMonitorInfo"}"#, &ctx, &ctx, &mons).unwrap();
        assert!(mon_resp.contains("2560") && mon_resp.contains("1440"));
        let (err_resp, _, _) = srv.handle_rpc_line(r#"{"id":11,"method":"NonExistent"}"#, &ctx, &ctx, &mons).unwrap();
        assert!(err_resp.contains("\"ok\":false"));
    }

    #[test]
    fn test_wgestures_hex_color_parser() {
        let (r, g, b) = parse_hex_rgb("#FF8040");
        assert!((r - 1.0).abs() < 1e-3 && (g - 0.502).abs() < 0.01 && (b - 0.251).abs() < 0.01);
        assert_eq!(parse_hex_rgb("invalid"), (0.15, 0.85, 0.97));
    }
}

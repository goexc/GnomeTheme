//! Track C2 — Compositor-side Portal IPC Unix Socket Server (`$XDG_RUNTIME_DIR/aero7-dwm-portal.sock`).
//!
//! Serves `xdg-desktop-portal-aero7` with live output discovery, on-demand lossless GPU frame
//! capture (for `Screenshot` & `ScreenCast`), exact pixel color picking (`PickColor`), and live
//! `AeroSettings` snapshots (`Settings` portal), with zero overhead when idle.

use std::{
    fs::File,
    io::{ErrorKind, Read, Write},
    os::unix::net::{UnixListener, UnixStream},
    path::PathBuf,
};

use smithay::utils::{Logical, Rectangle};
use tracing::{info, warn};

use crate::{
    shell::{
        dbus_bridge::{JsonVal, json_escape, parse_json},
        settings::AeroSettings,
    },
    wm::AeroWindowKey,
};

#[derive(Debug, Clone)]
pub struct PortalOutputDesc {
    pub name: String,
    pub rect: Rectangle<i32, Logical>,
}

/// Snapshot of a mapped compositor window exposed over the portal IPC socket.
#[derive(Debug, Clone)]
pub struct PortalWindowDesc {
    pub id: u64,
    pub key: AeroWindowKey,
    pub title: String,
    pub app_id: String,
    pub rect: Rectangle<i32, Logical>,
    pub focused: bool,
    pub minimized: bool,
    pub skip_taskbar: bool,
}

/// Queued window reposition request emitted by `move_window`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct PortalWindowMoveRequest {
    pub key: AeroWindowKey,
    pub x: i32,
    pub y: i32,
}

/// Deterministic process-local `u64` identifier for `AeroWindowKey`.
pub fn portal_window_id(key: &AeroWindowKey) -> u64 {
    use std::hash::{Hash, Hasher};
    match key {
        AeroWindowKey::X11(xid) => u64::from(*xid),
        AeroWindowKey::Wayland(oid) => {
            let mut h = std::collections::hash_map::DefaultHasher::new();
            oid.hash(&mut h);
            (h.finish() & 0x7FFF_FFFF_FFFF_FFFF) | 0x8000_0000_0000_0000
        }
    }
}

/// Match a window in top-to-bottom Z-order by `app_id` and/or case-insensitive `title` substring.
pub fn match_portal_window<'a>(
    windows: &'a [PortalWindowDesc],
    app_id: Option<&str>,
    title: Option<&str>,
) -> Option<&'a PortalWindowDesc> {
    let aid = app_id.map(str::trim).filter(|s| !s.is_empty());
    let ttl = title.map(str::trim).filter(|s| !s.is_empty());
    if aid.is_none() && ttl.is_none() {
        return None;
    }
    let aid_low = aid.map(str::to_ascii_lowercase);
    let ttl_low = ttl.map(str::to_ascii_lowercase);

    // First pass: prefer exact case-insensitive app_id matches (when app_id is provided).
    if let Some(ref a) = aid_low {
        if let Some(found) = windows.iter().find(|w| {
            let app_ok = w.app_id.to_ascii_lowercase() == *a;
            let title_ok = ttl_low
                .as_ref()
                .map(|t| w.title.to_ascii_lowercase().contains(t.as_str()))
                .unwrap_or(true);
            app_ok && title_ok
        }) {
            return Some(found);
        }
    }

    // Second pass: substring match on app_id and/or title.
    windows.iter().find(|w| {
        let app_ok = aid_low
            .as_ref()
            .map(|a| w.app_id.to_ascii_lowercase().contains(a.as_str()))
            .unwrap_or(true);
        let title_ok = ttl_low
            .as_ref()
            .map(|t| w.title.to_ascii_lowercase().contains(t.as_str()))
            .unwrap_or(true);
        app_ok && title_ok
    })
}

/// Pending GPU capture request fulfilled on the next rendered frame.
#[derive(Debug, Clone)]
pub struct PendingPortalCapture {
    pub req_id: u64,
    pub out_path: Option<PathBuf>,
    pub pick_xy: Option<(i32, i32)>,
}

pub struct PortalIpcServer {
    pub socket_path: Option<PathBuf>,
    listener: Option<UnixListener>,
    client: Option<UnixStream>,
    read_buf: String,
    pub pending_capture: Option<PendingPortalCapture>,
    pub pending_moves: Vec<PortalWindowMoveRequest>,
}

impl PortalIpcServer {
    pub fn new_offline() -> Self {
        Self {
            socket_path: None,
            listener: None,
            client: None,
            read_buf: String::new(),
            pending_capture: None,
            pending_moves: Vec::new(),
        }
    }

    pub fn start_local() -> Self {
        let mut srv = Self::new_offline();
        let runtime_dir = std::env::var("XDG_RUNTIME_DIR").unwrap_or_else(|_| "/tmp".to_string());
        let sock_path = PathBuf::from(runtime_dir).join("aero7-dwm-portal.sock");
        let _ = std::fs::remove_file(&sock_path);
        match UnixListener::bind(&sock_path) {
            Ok(l) => {
                let _ = l.set_nonblocking(true);
                info!(sock = %sock_path.display(), "Listening for xdg-desktop-portal-aero7 IPC");
                srv.listener = Some(l);
                srv.socket_path = Some(sock_path);
            }
            Err(err) => warn!(?err, "Failed to bind aero7-dwm-portal.sock"),
        }
        srv
    }

    pub fn has_pending_capture(&self) -> bool {
        self.pending_capture.is_some()
    }

    pub fn take_pending_moves(&mut self) -> Vec<PortalWindowMoveRequest> {
        std::mem::take(&mut self.pending_moves)
    }

    fn write_reply(&mut self, json: &str) {
        if let Some(ref mut c) = self.client {
            let mut data = json.as_bytes().to_vec();
            data.push(b'\n');
            if let Err(e) = c.write_all(&data) {
                if e.kind() != ErrorKind::WouldBlock {
                    self.client = None;
                }
            }
        }
    }

    /// Poll non-blocking socket for portal IPC commands. Returns `true` if a GPU capture or window move was queued.
    pub fn poll_io(
        &mut self,
        outputs: &[PortalOutputDesc],
        windows: &[PortalWindowDesc],
        settings: &AeroSettings,
    ) -> bool {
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

        let mut queued_work = false;
        for line in lines {
            if let Some(reply) = self.handle_cmd_line(&line, outputs, windows, settings) {
                self.write_reply(&reply);
            } else if self.pending_capture.is_some() {
                queued_work = true;
            }
        }
        queued_work || !self.pending_moves.is_empty()
    }

    /// Handle a single NDJSON portal request. Returns `Some(immediate_reply)` or `None` when
    /// deferred until the GPU capture completes on the next frame.
    pub fn handle_cmd_line(
        &mut self,
        line: &str,
        outputs: &[PortalOutputDesc],
        windows: &[PortalWindowDesc],
        settings: &AeroSettings,
    ) -> Option<String> {
        let JsonVal::Obj(map) = parse_json(line)? else {
            return None;
        };
        let id = map.get("id").and_then(JsonVal::as_u64).unwrap_or(0);
        let cmd = map.get("cmd").and_then(JsonVal::as_str)?;
        match cmd {
            "ping" => {
                let mut outs = String::from("[");
                for (i, o) in outputs.iter().enumerate() {
                    if i > 0 {
                        outs.push(',');
                    }
                    outs.push_str(&format!(
                        "{{\"name\":\"{}\",\"x\":{},\"y\":{},\"width\":{},\"height\":{}}}",
                        json_escape(&o.name),
                        o.rect.loc.x,
                        o.rect.loc.y,
                        o.rect.size.w,
                        o.rect.size.h
                    ));
                }
                outs.push(']');
                Some(format!(
                    "{{\"id\":{id},\"ok\":true,\"version\":\"1.0.0\",\"outputs\":{outs}}}"
                ))
            }
            "get_settings" => Some(format!(
                "{{\"id\":{id},\"ok\":true,\"language\":\"{}\",\"glass_tint_hex\":\"{}\",\"glass_opacity\":{:.3},\"enable_blur\":{},\"taskbar_height\":{}}}",
                json_escape(settings.language.code()),
                json_escape(&settings.glass_tint_hex),
                settings.glass_opacity,
                settings.enable_blur,
                settings.effective_taskbar_height()
            )),
            "list_window_rects" => {
                let mut arr = String::from("[");
                let mut first = true;
                for w in windows {
                    if w.minimized || w.skip_taskbar {
                        continue;
                    }
                    if !first {
                        arr.push(',');
                    }
                    first = false;
                    arr.push_str(&format!(
                        "{{\"id\":{},\"title\":\"{}\",\"app_id\":\"{}\",\"x\":{},\"y\":{},\"w\":{},\"h\":{},\"focused\":{},\"minimized\":{}}}",
                        w.id,
                        json_escape(&w.title),
                        json_escape(&w.app_id),
                        w.rect.loc.x,
                        w.rect.loc.y,
                        w.rect.size.w,
                        w.rect.size.h,
                        w.focused,
                        w.minimized
                    ));
                }
                arr.push(']');
                Some(format!("{{\"id\":{id},\"ok\":true,\"windows\":{arr}}}"))
            }
            "get_window_geometry" => {
                let app_id = map.get("app_id").and_then(JsonVal::as_str);
                let title = map.get("title").and_then(JsonVal::as_str);
                if let Some(w) = match_portal_window(windows, app_id, title) {
                    Some(format!(
                        "{{\"id\":{id},\"ok\":true,\"x\":{},\"y\":{},\"w\":{},\"h\":{}}}",
                        w.rect.loc.x, w.rect.loc.y, w.rect.size.w, w.rect.size.h
                    ))
                } else {
                    Some(format!(
                        "{{\"id\":{id},\"ok\":false,\"error\":\"window not found\"}}"
                    ))
                }
            }
            "move_window" => {
                let app_id = map.get("app_id").and_then(JsonVal::as_str);
                let title = map.get("title").and_then(JsonVal::as_str);
                let Some(x) = map.get("x").and_then(JsonVal::as_i64).map(|v| v as i32) else {
                    return Some(format!(
                        "{{\"id\":{id},\"ok\":false,\"error\":\"missing x\"}}"
                    ));
                };
                let Some(y) = map.get("y").and_then(JsonVal::as_i64).map(|v| v as i32) else {
                    return Some(format!(
                        "{{\"id\":{id},\"ok\":false,\"error\":\"missing y\"}}"
                    ));
                };
                if let Some(w) = match_portal_window(windows, app_id, title) {
                    self.pending_moves.push(PortalWindowMoveRequest {
                        key: w.key.clone(),
                        x,
                        y,
                    });
                    Some(format!("{{\"id\":{id},\"ok\":true}}"))
                } else {
                    Some(format!(
                        "{{\"id\":{id},\"ok\":false,\"error\":\"window not found\"}}"
                    ))
                }
            }
            "capture_frame" => {
                let out_path = map
                    .get("out_path")
                    .and_then(JsonVal::as_str)
                    .filter(|s| !s.is_empty())
                    .map(PathBuf::from)
                    .unwrap_or_else(|| PathBuf::from(format!("/tmp/aero7_portal_frame_{id}.rgba")));
                self.pending_capture = Some(PendingPortalCapture {
                    req_id: id,
                    out_path: Some(out_path),
                    pick_xy: None,
                });
                None
            }
            "pick_color" => {
                let x = map.get("x").and_then(JsonVal::as_i64).unwrap_or(0) as i32;
                let y = map.get("y").and_then(JsonVal::as_i64).unwrap_or(0) as i32;
                self.pending_capture = Some(PendingPortalCapture {
                    req_id: id,
                    out_path: None,
                    pick_xy: Some((x, y)),
                });
                None
            }
            _ => Some(format!("{{\"id\":{id},\"ok\":false,\"error\":\"unknown cmd\"}}")),
        }
    }

    /// Fulfill a pending `capture_frame` or `pick_color` request from a freshly read-back RGBA frame.
    pub fn complete_capture(&mut self, width: i32, height: i32, rgba: &[u8]) {
        let Some(req) = self.pending_capture.take() else {
            return;
        };
        let reply = build_capture_completion_reply(&req, width, height, rgba);
        self.write_reply(&reply);
    }

    pub fn fail_capture(&mut self, reason: &str) {
        let Some(req) = self.pending_capture.take() else {
            return;
        };
        let reply = format!(
            "{{\"id\":{},\"ok\":false,\"error\":\"{}\"}}",
            req.req_id,
            json_escape(reason)
        );
        self.write_reply(&reply);
    }
}

impl Drop for PortalIpcServer {
    fn drop(&mut self) {
        if let Some(ref p) = self.socket_path {
            let _ = std::fs::remove_file(p);
        }
    }
}

pub fn sample_rgba_pixel(width: i32, height: i32, rgba: &[u8], x: i32, y: i32) -> (f64, f64, f64) {
    if width <= 0 || height <= 0 {
        return (0.0, 0.0, 0.0);
    }
    let cx = x.clamp(0, width - 1) as usize;
    let cy = y.clamp(0, height - 1) as usize;
    let idx = (cy * width as usize + cx) * 4;
    if idx + 3 < rgba.len() {
        (
            rgba[idx] as f64 / 255.0,
            rgba[idx + 1] as f64 / 255.0,
            rgba[idx + 2] as f64 / 255.0,
        )
    } else {
        (0.0, 0.0, 0.0)
    }
}

pub fn build_capture_completion_reply(
    req: &PendingPortalCapture,
    width: i32,
    height: i32,
    rgba: &[u8],
) -> String {
    if let Some((px, py)) = req.pick_xy {
        let (r, g, b) = sample_rgba_pixel(width, height, rgba, px, py);
        return format!(
            "{{\"id\":{},\"ok\":true,\"r\":{:.4},\"g\":{:.4},\"b\":{:.4}}}",
            req.req_id, r, g, b
        );
    }
    if let Some(ref path) = req.out_path {
        match File::create(path).and_then(|mut f| f.write_all(rgba)) {
            Ok(()) => {
                let stride = width.max(0) * 4;
                return format!(
                    "{{\"id\":{},\"ok\":true,\"width\":{},\"height\":{},\"stride\":{},\"format\":\"RGBA\",\"path\":\"{}\"}}",
                    req.req_id,
                    width,
                    height,
                    stride,
                    json_escape(&path.to_string_lossy())
                );
            }
            Err(err) => {
                return format!(
                    "{{\"id\":{},\"ok\":false,\"error\":\"write failed: {}\"}}",
                    req.req_id,
                    json_escape(&err.to_string())
                );
            }
        }
    }
    format!("{{\"id\":{},\"ok\":false,\"error\":\"empty request\"}}", req.req_id)
}

#[cfg(test)]
mod tests {
    use super::*;
    use smithay::utils::{Point, Size};

    #[test]
    fn test_portal_ipc_ping_and_settings_responses() {
        let mut srv = PortalIpcServer::new_offline();
        let outs = [PortalOutputDesc {
            name: "HDMIA-1".into(),
            rect: Rectangle::new(Point::from((0, 0)), Size::from((2560, 1440))),
        }];
        let settings = AeroSettings::default();

        let ping = srv.handle_cmd_line(r#"{"id":1,"cmd":"ping"}"#, &outs, &[], &settings).unwrap();
        assert!(ping.contains("\"ok\":true") && ping.contains("HDMIA-1") && ping.contains("2560"));

        let st = srv.handle_cmd_line(r#"{"id":2,"cmd":"get_settings"}"#, &outs, &[], &settings).unwrap();
        assert!(st.contains("\"ok\":true") && st.contains("#3360C8") && st.contains("\"taskbar_height\":50"));
    }

    #[test]
    fn test_portal_ipc_capture_and_pick_color_sampling() {
        let mut srv = PortalIpcServer::new_offline();
        let outs = [];
        let settings = AeroSettings::default();

        // pick_color defers until frame capture completes
        assert!(srv.handle_cmd_line(r#"{"id":7,"cmd":"pick_color","x":1,"y":0}"#, &outs, &[], &settings).is_none());
        let req = srv.pending_capture.take().unwrap();
        // 2x1 RGBA buffer: pixel (0,0)=red, pixel (1,0)=Aero7 blue (51,96,200,255)
        let rgba = [255u8, 0, 0, 255, 51, 96, 200, 255];
        let reply = build_capture_completion_reply(&req, 2, 1, &rgba);
        assert!(reply.contains("\"id\":7") && reply.contains("\"ok\":true"));
        let (r, g, b) = sample_rgba_pixel(2, 1, &rgba, 1, 0);
        assert!((r - 51.0 / 255.0).abs() < 1e-3);
        assert!((g - 96.0 / 255.0).abs() < 1e-3);
        assert!((b - 200.0 / 255.0).abs() < 1e-3);
    }

    #[test]
    fn test_portal_ipc_capture_writes_raw_file_and_unknown_cmd() {
        let mut srv = PortalIpcServer::new_offline();
        let settings = AeroSettings::default();
        let tmp = std::env::temp_dir().join(format!("aero7_portal_test_{}.rgba", std::process::id()));
        let cmd = format!(
            "{{\"id\":9,\"cmd\":\"capture_frame\",\"out_path\":\"{}\"}}",
            json_escape(&tmp.to_string_lossy())
        );
        assert!(srv.handle_cmd_line(&cmd, &[], &[], &settings).is_none());
        let req = srv.pending_capture.take().unwrap();
        let rgba = vec![10u8, 20, 30, 255, 40, 50, 60, 255, 70, 80, 90, 255, 100, 110, 120, 255];
        let reply = build_capture_completion_reply(&req, 2, 2, &rgba);
        assert!(reply.contains("\"width\":2") && reply.contains("\"stride\":8"));
        assert_eq!(std::fs::read(&tmp).unwrap(), rgba);
        let _ = std::fs::remove_file(&tmp);

        let err = srv.handle_cmd_line(r#"{"id":12,"cmd":"bogus"}"#, &[], &[], &settings).unwrap();
        assert!(err.contains("\"ok\":false"));
    }

    #[test]
    fn test_portal_ipc_list_window_rects_geometry_and_move() {
        let mut srv = PortalIpcServer::new_offline();
        let settings = AeroSettings::default();
        let windows = vec![
            PortalWindowDesc {
                id: 101,
                key: AeroWindowKey::X11(101),
                title: "Notes - Notepad".into(),
                app_id: "aero7-notepad".into(),
                rect: Rectangle::new(Point::from((120, 80)), Size::from((700, 500))),
                focused: true,
                minimized: false,
                skip_taskbar: false,
            },
            PortalWindowDesc {
                id: 102,
                key: AeroWindowKey::X11(102),
                title: "Minimized Explorer".into(),
                app_id: "aero7-explorer".into(),
                rect: Rectangle::new(Point::from((40, 40)), Size::from((900, 600))),
                focused: false,
                minimized: true,
                skip_taskbar: false,
            },
            PortalWindowDesc {
                id: 103,
                key: AeroWindowKey::X11(103),
                title: "Aero7 Clock Gadget".into(),
                app_id: "aero7-gadgets".into(),
                rect: Rectangle::new(Point::from((2300, 40)), Size::from((200, 200))),
                focused: false,
                minimized: false,
                skip_taskbar: true,
            },
            PortalWindowDesc {
                id: 104,
                key: AeroWindowKey::X11(104),
                title: "Calculator".into(),
                app_id: "aero7-calc".into(),
                rect: Rectangle::new(Point::from((400, 300)), Size::from((320, 420))),
                focused: false,
                minimized: false,
                skip_taskbar: false,
            },
        ];

        // list_window_rects excludes minimized & skip_taskbar while keeping top-to-bottom order
        let list = srv
            .handle_cmd_line(r#"{"id":20,"cmd":"list_window_rects"}"#, &[], &windows, &settings)
            .unwrap();
        assert!(list.contains("\"ok\":true"));
        let pos_notes = list.find("Notes - Notepad").unwrap();
        let pos_calc = list.find("Calculator").unwrap();
        assert!(pos_notes < pos_calc, "top-to-bottom Z-order must be preserved");
        assert!(!list.contains("Minimized Explorer"));
        assert!(!list.contains("Aero7 Clock Gadget"));

        // get_window_geometry matches gadget by app_id + title substring (even when skip_taskbar)
        let geo = srv
            .handle_cmd_line(
                r#"{"id":21,"cmd":"get_window_geometry","app_id":"aero7-gadgets","title":"Clock"}"#,
                &[],
                &windows,
                &settings,
            )
            .unwrap();
        assert!(geo.contains("\"ok\":true") && geo.contains("\"x\":2300") && geo.contains("\"w\":200"));

        // move_window queues a move request cleanly
        let mv = srv
            .handle_cmd_line(
                r#"{"id":22,"cmd":"move_window","app_id":"aero7-gadgets","title":"Clock","x":2150,"y":120}"#,
                &[],
                &windows,
                &settings,
            )
            .unwrap();
        assert!(mv.contains("\"ok\":true"));
        let pending = srv.take_pending_moves();
        assert_eq!(
            pending,
            vec![PortalWindowMoveRequest {
                key: AeroWindowKey::X11(103),
                x: 2150,
                y: 120,
            }]
        );

        // Missing window returns ok:false cleanly
        let miss = srv
            .handle_cmd_line(
                r#"{"id":23,"cmd":"get_window_geometry","app_id":"nonexistent"}"#,
                &[],
                &windows,
                &settings,
            )
            .unwrap();
        assert!(miss.contains("\"ok\":false"));
    }
}

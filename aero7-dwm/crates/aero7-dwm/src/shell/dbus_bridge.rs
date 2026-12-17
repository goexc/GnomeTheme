//! Track B3 — Non-blocking Unix Socket IPC to `aero7-dwm-dbus-bridge` (SNI / Notifications /
//! PipeWire `wpctl` / NetworkManager `nmcli` / `upower` / MPRIS) + zero-dep JSON parser.

use std::{
    collections::HashMap,
    io::{ErrorKind, Read, Write},
    os::unix::net::{UnixListener, UnixStream},
    path::{Path, PathBuf},
    process::{Child, Command, Stdio},
    time::{Duration, Instant},
};

use tracing::{debug, info, warn};

/// Live PipeWire / WirePlumber audio state.
#[derive(Debug, Clone, PartialEq)]
pub struct AudioState {
    pub volume_pct: u32,
    pub muted: bool,
    pub sink_name: String,
    /// Real-time PipeWire audio peak level (`0.0..=1.0`) streamed while Volume flyout is open.
    pub peak_level: f32,
}

impl Default for AudioState {
    fn default() -> Self {
        Self {
            volume_pct: 65,
            muted: false,
            sink_name: "Built-in Audio".to_string(),
            peak_level: 0.0,
        }
    }
}

#[derive(Debug, Clone, PartialEq)]
pub struct WifiNetwork {
    pub ssid: String,
    pub signal: u32,
    pub in_use: bool,
    pub secured: bool,
}

/// Live NetworkManager state.
#[derive(Debug, Clone, PartialEq)]
pub struct NetworkState {
    pub connected: bool,
    pub conn_type: String,
    pub active_name: String,
    pub active_iface: String,
    pub wifi: Vec<WifiNetwork>,
}

impl Default for NetworkState {
    fn default() -> Self {
        Self {
            connected: true,
            conn_type: "ethernet".to_string(),
            active_name: "Wired Ethernet".to_string(),
            active_iface: String::new(),
            wifi: Vec::new(),
        }
    }
}

/// Live UPower / sysfs power state.
#[derive(Debug, Clone, PartialEq)]
pub struct PowerState {
    pub has_battery: bool,
    pub on_ac: bool,
    pub battery_pct: u32,
    pub charging: bool,
    pub profile: String,
}

impl Default for PowerState {
    fn default() -> Self {
        Self {
            has_battery: false,
            on_ac: true,
            battery_pct: 100,
            charging: false,
            profile: "balanced".to_string(),
        }
    }
}

/// One registered `org.kde.StatusNotifierItem` entry.
#[derive(Debug, Clone, PartialEq)]
pub struct SniItem {
    pub id: String,
    pub service: String,
    pub path: String,
    pub title: String,
    pub icon_name: String,
    pub tooltip: String,
}

/// Active MPRIS media player telemetry (e.g., `potplayer-linux` or Firefox).
#[derive(Debug, Clone, PartialEq)]
pub struct MprisState {
    pub active: bool,
    pub bus_name: String,
    pub desktop_entry: String,
    pub status: String,
    pub title: String,
    pub artist: String,
}

impl MprisState {
    pub fn is_playing(&self) -> bool {
        self.status.eq_ignore_ascii_case("playing")
    }

    /// Match this MPRIS player against a taskbar group's app_id/group_id/title so transport
    /// controls NEVER leak onto unrelated apps like Notepad or Explorer.
    pub fn matches_app(&self, group_id: &str, app_id: &str) -> bool {
        let mut candidates: Vec<String> = Vec::new();
        if !self.desktop_entry.is_empty() {
            candidates.push(self.desktop_entry.trim().to_ascii_lowercase());
        }
        if let Some(suffix) = self.bus_name.strip_prefix("org.mpris.MediaPlayer2.") {
            let base = suffix.split(".instance").next().unwrap_or(suffix).trim();
            if !base.is_empty() {
                candidates.push(base.to_ascii_lowercase());
            }
        }
        if candidates.is_empty() {
            return false;
        }
        let g = group_id.trim().to_ascii_lowercase();
        let a = app_id.trim().to_ascii_lowercase();
        for cand in &candidates {
            let norm = cand.strip_suffix(".desktop").unwrap_or(cand);
            if norm.is_empty() {
                continue;
            }
            if g == norm || a == norm {
                return true;
            }
            // Match dotted reverse-DNS desktop IDs like `io.github.potplayer` or `org.mozilla.firefox`
            if a.rsplit('.').next() == Some(norm) || g.rsplit('.').next() == Some(norm) {
                return true;
            }
            // Handle `potplayer` <-> `potplayer-linux`
            let g_base = g.trim_end_matches("-linux");
            let a_base = a.trim_end_matches("-linux");
            let c_base = norm.trim_end_matches("-linux");
            if !c_base.is_empty() && (g_base == c_base || a_base == c_base) {
                return true;
            }
        }
        false
    }
}

/// Win7 Balloon Notification / Glass Toast entry.
#[derive(Debug, Clone, PartialEq)]
pub struct BalloonNotification {
    pub id: u32,
    pub app_name: String,
    pub summary: String,
    pub body: String,
    pub created: Instant,
    pub timeout_ms: u64,
}

impl BalloonNotification {
    pub fn is_expired(&self, now: Instant) -> bool {
        now.saturating_duration_since(self.created) >= Duration::from_millis(self.timeout_ms.max(2000))
    }
}

/// Compositor-owned D-Bus bridge client + telemetry store.
pub struct DbusBridgeRuntime {
    pub socket_path: Option<PathBuf>,
    listener: Option<UnixListener>,
    stream: Option<UnixStream>,
    child: Option<Child>,
    read_buf: String,
    outbox: Vec<String>,
    pub audio: AudioState,
    pub network: NetworkState,
    pub power: PowerState,
    pub sni_items: Vec<SniItem>,
    pub mpris: Option<MprisState>,
    pub active_toasts: Vec<BalloonNotification>,
    pub history: Vec<BalloonNotification>,
    pub pending_settings_updates: Vec<HashMap<String, JsonVal>>,
    next_local_notify_id: u32,
}

impl DbusBridgeRuntime {
    pub fn new_offline() -> Self {
        Self {
            socket_path: None,
            listener: None,
            stream: None,
            child: None,
            read_buf: String::new(),
            outbox: Vec::new(),
            audio: AudioState::default(),
            network: NetworkState::default(),
            power: PowerState::default(),
            sni_items: Vec::new(),
            mpris: None,
            active_toasts: Vec::new(),
            history: Vec::new(),
            pending_settings_updates: Vec::new(),
            next_local_notify_id: 9000,
        }
    }

    pub fn take_pending_settings(&mut self) -> Vec<HashMap<String, JsonVal>> {
        std::mem::take(&mut self.pending_settings_updates)
    }

    /// Bind private Unix socket and spawn `aero7-dwm-dbus-bridge` if installed.
    pub fn start_local() -> Self {
        let mut rt = Self::new_offline();
        let runtime_dir = std::env::var("XDG_RUNTIME_DIR").unwrap_or_else(|_| "/tmp".to_string());
        let sock_path = PathBuf::from(runtime_dir)
            .join(format!("aero7-dwm-dbus-{}.sock", std::process::id()));
        let _ = std::fs::remove_file(&sock_path);

        match UnixListener::bind(&sock_path) {
            Ok(listener) => {
                if let Err(err) = listener.set_nonblocking(true) {
                    warn!(?err, "Failed to set dbus bridge listener nonblocking");
                }
                rt.listener = Some(listener);
                rt.socket_path = Some(sock_path.clone());
                if let Some(script) = find_dbus_bridge_executable() {
                    let mut cmd = if script.extension().and_then(|e| e.to_str()) == Some("py") {
                        let mut c = Command::new("python3");
                        c.arg(&script);
                        c
                    } else {
                        Command::new(&script)
                    };
                    cmd.arg("--socket")
                        .arg(&sock_path)
                        .stdin(Stdio::null())
                        .stdout(Stdio::null())
                        .stderr(Stdio::null());
                    match cmd.spawn() {
                        Ok(child) => {
                            info!(
                                pid = child.id(),
                                helper = %script.display(),
                                sock = %sock_path.display(),
                                "Started aero7-dwm-dbus-bridge (SNI / Notifications / wpctl / nmcli / upower / MPRIS)"
                            );
                            rt.child = Some(child);
                        }
                        Err(err) => warn!(?err, "Failed to spawn aero7-dwm-dbus-bridge"),
                    }
                } else {
                    debug!("aero7-dwm-dbus-bridge helper not found; running with local fallback telemetry");
                }
            }
            Err(err) => warn!(?err, "Failed to bind aero7-dwm-dbus Unix socket"),
        }
        rt
    }

    /// Push a local notification toast directly (also used for `--demo-notify-after-ms`).
    pub fn push_notification(&mut self, app_name: &str, summary: &str, body: &str, timeout_ms: u64) {
        self.next_local_notify_id = self.next_local_notify_id.wrapping_add(1);
        let note = BalloonNotification {
            id: self.next_local_notify_id,
            app_name: app_name.to_string(),
            summary: summary.to_string(),
            body: body.to_string(),
            created: Instant::now(),
            timeout_ms: timeout_ms.clamp(2500, 15000),
        };
        self.active_toasts.push(note.clone());
        if self.active_toasts.len() > 3 {
            self.active_toasts.remove(0);
        }
        self.history.insert(0, note);
        self.history.truncate(12);
    }

    pub fn dismiss_toast(&mut self, id: u32) {
        self.active_toasts.retain(|n| n.id != id);
    }

    pub fn clear_history(&mut self) {
        self.history.clear();
        self.active_toasts.clear();
    }

    pub fn expire_old_toasts(&mut self) -> bool {
        let now = Instant::now();
        let before = self.active_toasts.len();
        self.active_toasts.retain(|n| !n.is_expired(now));
        self.active_toasts.len() != before
    }

    pub fn send_set_volume(&mut self, pct: u32) {
        let clamped = pct.min(100);
        self.audio.volume_pct = clamped;
        if clamped > 0 {
            self.audio.muted = false;
        }
        self.queue_json(format!("{{\"cmd\":\"set_volume\",\"volume_pct\":{clamped}}}"));
    }

    pub fn send_volume_ding(&mut self) {
        self.send_play_sound("audio-volume-change");
    }

    pub fn send_toggle_mute(&mut self) {
        self.audio.muted = !self.audio.muted;
        self.queue_json("{\"cmd\":\"toggle_mute\"}".to_string());
    }

    pub fn send_set_vu_monitoring(&mut self, enabled: bool) {
        if !enabled {
            self.audio.peak_level = 0.0;
        }
        let flag = if enabled { "true" } else { "false" };
        self.queue_json(format!("{{\"cmd\":\"set_vu_monitoring\",\"enabled\":{flag}}}"));
    }

    pub fn send_wifi_connect(&mut self, ssid: &str) {
        self.send_wifi_connect_with_password(ssid, "");
    }

    pub fn send_wifi_connect_with_password(&mut self, ssid: &str, password: &str) {
        let es = json_escape(ssid);
        let ep = json_escape(password);
        self.queue_json(format!(
            "{{\"cmd\":\"wifi_connect\",\"ssid\":\"{es}\",\"password\":\"{ep}\"}}"
        ));
    }

    pub fn send_wifi_disconnect(&mut self, iface: &str) {
        let ei = json_escape(iface);
        self.queue_json(format!("{{\"cmd\":\"wifi_disconnect\",\"iface\":\"{ei}\"}}"));
    }

    pub fn send_set_power_profile(&mut self, profile: &str) {
        self.power.profile = profile.to_string();
        let esc = json_escape(profile);
        self.queue_json(format!("{{\"cmd\":\"set_power_profile\",\"profile\":\"{esc}\"}}"));
    }

    pub fn send_sni_activate(&mut self, service: &str, path: &str, x: i32, y: i32) {
        let es = json_escape(service);
        let ep = json_escape(path);
        self.queue_json(format!(
            "{{\"cmd\":\"sni_activate\",\"service\":\"{es}\",\"path\":\"{ep}\",\"x\":{x},\"y\":{y}}}"
        ));
    }

    pub fn send_mpris_action(&mut self, action: &str) {
        if let Some(ref m) = self.mpris {
            let eb = json_escape(&m.bus_name);
            let ea = json_escape(action);
            self.queue_json(format!(
                "{{\"cmd\":\"mpris_action\",\"bus_name\":\"{eb}\",\"action\":\"{ea}\"}}"
            ));
        }
    }

    pub fn send_play_sound(&mut self, event: &str) {
        let ee = json_escape(event);
        self.queue_json(format!("{{\"cmd\":\"play_sound\",\"event\":\"{ee}\"}}"));
    }

    pub fn request_refresh(&mut self) {
        self.queue_json("{\"cmd\":\"refresh\"}".to_string());
    }

    fn queue_json(&mut self, line: String) {
        self.outbox.push(line);
        self.flush_outbox();
    }

    fn flush_outbox(&mut self) {
        let Some(ref mut stream) = self.stream else {
            return;
        };
        let mut failed = false;
        while let Some(line) = self.outbox.first() {
            let mut payload = line.as_bytes().to_vec();
            payload.push(b'\n');
            match stream.write_all(&payload) {
                Ok(()) => {
                    self.outbox.remove(0);
                }
                Err(e) if e.kind() == ErrorKind::WouldBlock => break,
                Err(_) => {
                    failed = true;
                    break;
                }
            }
        }
        if failed {
            self.stream = None;
        }
    }

    /// Non-blocking tick: accept bridge socket, drain inbound NDJSON events, expire toasts.
    /// Returns `true` if any visible tray/flyout/notification state changed.
    pub fn poll_io(&mut self) -> bool {
        let mut changed = self.expire_old_toasts();

        if let Some(ref listener) = self.listener {
            if let Ok((stream, _)) = listener.accept() {
                let _ = stream.set_nonblocking(true);
                self.stream = Some(stream);
                self.read_buf.clear();
                self.request_refresh();
            }
        }

        self.flush_outbox();

        let mut incoming_lines = Vec::new();
        let mut disconnected = false;
        if let Some(ref mut stream) = self.stream {
            let mut buf = [0u8; 4096];
            loop {
                match stream.read(&mut buf) {
                    Ok(0) => {
                        disconnected = true;
                        break;
                    }
                    Ok(n) => {
                        self.read_buf.push_str(&String::from_utf8_lossy(&buf[..n]));
                        while let Some(pos) = self.read_buf.find('\n') {
                            let line = self.read_buf[..pos].trim().to_string();
                            self.read_buf.drain(..=pos);
                            if !line.is_empty() {
                                incoming_lines.push(line);
                            }
                        }
                    }
                    Err(e) if e.kind() == ErrorKind::WouldBlock => break,
                    Err(_) => {
                        disconnected = true;
                        break;
                    }
                }
            }
        }
        if disconnected {
            self.stream = None;
        }

        for line in incoming_lines {
            if self.apply_bridge_event_line(&line) {
                changed = true;
            }
        }
        changed
    }

    /// Parse & apply one inbound JSON line from `aero7-dwm-dbus-bridge`.
    pub fn apply_bridge_event_line(&mut self, line: &str) -> bool {
        let Some(JsonVal::Obj(map)) = parse_json(line) else {
            return false;
        };
        let Some(kind) = map
            .get("type")
            .or_else(|| map.get("event"))
            .and_then(JsonVal::as_str)
        else {
            return false;
        };
        match kind {
            "audio" => {
                let next = AudioState {
                    volume_pct: map.get("volume_pct").and_then(JsonVal::as_u64).unwrap_or(65).min(100) as u32,
                    muted: map.get("muted").and_then(JsonVal::as_bool).unwrap_or(false),
                    sink_name: map
                        .get("sink_name")
                        .and_then(JsonVal::as_str)
                        .unwrap_or("Built-in Audio")
                        .to_string(),
                    peak_level: self.audio.peak_level,
                };
                if next != self.audio {
                    self.audio = next;
                    return true;
                }
            }
            "audio_peak" => {
                let peak = map
                    .get("peak")
                    .and_then(JsonVal::as_f64)
                    .unwrap_or(0.0)
                    .clamp(0.0, 1.0) as f32;
                if (peak - self.audio.peak_level).abs() > 0.005 {
                    self.audio.peak_level = peak;
                    return true;
                }
            }
            "network" => {
                let mut wifi = Vec::new();
                if let Some(JsonVal::Arr(arr)) = map.get("wifi") {
                    for item in arr {
                        if let JsonVal::Obj(w) = item {
                            let ssid = w.get("ssid").and_then(JsonVal::as_str).unwrap_or("").to_string();
                            if !ssid.is_empty() {
                                wifi.push(WifiNetwork {
                                    ssid,
                                    signal: w.get("signal").and_then(JsonVal::as_u64).unwrap_or(0).min(100) as u32,
                                    in_use: w.get("in_use").and_then(JsonVal::as_bool).unwrap_or(false),
                                    secured: w.get("secured").and_then(JsonVal::as_bool).unwrap_or(true),
                                });
                            }
                        }
                    }
                }
                let next = NetworkState {
                    connected: map.get("connected").and_then(JsonVal::as_bool).unwrap_or(false),
                    conn_type: map.get("conn_type").and_then(JsonVal::as_str).unwrap_or("ethernet").to_string(),
                    active_name: map.get("active_name").and_then(JsonVal::as_str).unwrap_or("").to_string(),
                    active_iface: map
                        .get("iface")
                        .or_else(|| map.get("active_iface"))
                        .and_then(JsonVal::as_str)
                        .unwrap_or("")
                        .to_string(),
                    wifi,
                };
                if next != self.network {
                    self.network = next;
                    return true;
                }
            }
            "power" => {
                let next = PowerState {
                    has_battery: map.get("has_battery").and_then(JsonVal::as_bool).unwrap_or(false),
                    on_ac: map.get("on_ac").and_then(JsonVal::as_bool).unwrap_or(true),
                    battery_pct: map.get("battery_pct").and_then(JsonVal::as_u64).unwrap_or(100).min(100) as u32,
                    charging: map.get("charging").and_then(JsonVal::as_bool).unwrap_or(false),
                    profile: map.get("profile").and_then(JsonVal::as_str).unwrap_or("balanced").to_string(),
                };
                if next != self.power {
                    self.power = next;
                    return true;
                }
            }
            "sni_items" => {
                let mut items = Vec::new();
                if let Some(JsonVal::Arr(arr)) = map.get("items") {
                    for it in arr {
                        if let JsonVal::Obj(o) = it {
                            items.push(SniItem {
                                id: o.get("id").and_then(JsonVal::as_str).unwrap_or("").to_string(),
                                service: o.get("service").and_then(JsonVal::as_str).unwrap_or("").to_string(),
                                path: o.get("path").and_then(JsonVal::as_str).unwrap_or("/StatusNotifierItem").to_string(),
                                title: o.get("title").and_then(JsonVal::as_str).unwrap_or("App").to_string(),
                                icon_name: o.get("icon_name").and_then(JsonVal::as_str).unwrap_or("").to_string(),
                                tooltip: o.get("tooltip").and_then(JsonVal::as_str).unwrap_or("").to_string(),
                            });
                        }
                    }
                }
                if items != self.sni_items {
                    self.sni_items = items;
                    return true;
                }
            }
            "mpris" => {
                let active = map.get("active").and_then(JsonVal::as_bool).unwrap_or(false);
                let next = if active {
                    let bus_name = map
                        .get("bus_name")
                        .and_then(JsonVal::as_str)
                        .unwrap_or("")
                        .to_string();
                    let desktop_entry = map
                        .get("desktop_entry")
                        .and_then(JsonVal::as_str)
                        .unwrap_or("")
                        .to_string();
                    Some(MprisState {
                        active: true,
                        bus_name,
                        desktop_entry,
                        status: map.get("status").and_then(JsonVal::as_str).unwrap_or("Stopped").to_string(),
                        title: map.get("title").and_then(JsonVal::as_str).unwrap_or("").to_string(),
                        artist: map.get("artist").and_then(JsonVal::as_str).unwrap_or("").to_string(),
                    })
                } else {
                    None
                };
                if next != self.mpris {
                    self.mpris = next;
                    return true;
                }
            }
            "settings_changed" => {
                let values = match map.get("values").or_else(|| map.get("settings")) {
                    Some(JsonVal::Obj(obj)) => obj.clone(),
                    _ => map.clone(),
                };
                if !values.is_empty() {
                    self.pending_settings_updates.push(values);
                    return true;
                }
            }
            "notification" => {
                let app = map.get("app_name").and_then(JsonVal::as_str).unwrap_or("System");
                let sum = map.get("summary").and_then(JsonVal::as_str).unwrap_or("");
                let body = map.get("body").and_then(JsonVal::as_str).unwrap_or("");
                let timeout = map.get("timeout_ms").and_then(JsonVal::as_u64).unwrap_or(6000);
                self.push_notification(app, sum, body, timeout);
                return true;
            }
            _ => {}
        }
        false
    }
}

impl Drop for DbusBridgeRuntime {
    fn drop(&mut self) {
        if let Some(mut ch) = self.child.take() {
            let _ = ch.kill();
            let _ = ch.wait();
        }
        if let Some(ref p) = self.socket_path {
            let _ = std::fs::remove_file(p);
        }
    }
}

fn find_dbus_bridge_executable() -> Option<PathBuf> {
    let candidates = [
        PathBuf::from("/usr/local/bin/aero7-dwm-dbus-bridge"),
        PathBuf::from("/usr/bin/aero7-dwm-dbus-bridge"),
        PathBuf::from("scripts/aero7-dwm-dbus-bridge.py"),
    ];
    for p in &candidates {
        if p.is_file() {
            return Some(p.clone());
        }
    }
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            for rel in ["../../scripts/aero7-dwm-dbus-bridge.py", "aero7-dwm-dbus-bridge"] {
                let p = dir.join(rel);
                if p.is_file() {
                    return Some(p);
                }
            }
        }
    }
    None
}

// ============================================================================
// Lightweight Zero-Dependency JSON Parser & Escaper (shared with wgestures_ipc)
// ============================================================================

#[derive(Debug, Clone, PartialEq)]
pub enum JsonVal {
    Null,
    Bool(bool),
    Num(f64),
    Str(String),
    Arr(Vec<JsonVal>),
    Obj(HashMap<String, JsonVal>),
}

impl JsonVal {
    pub fn as_str(&self) -> Option<&str> {
        match self {
            Self::Str(s) => Some(s.as_str()),
            _ => None,
        }
    }

    pub fn as_bool(&self) -> Option<bool> {
        match self {
            Self::Bool(b) => Some(*b),
            _ => None,
        }
    }

    pub fn as_f64(&self) -> Option<f64> {
        match self {
            Self::Num(n) => Some(*n),
            _ => None,
        }
    }

    pub fn as_u64(&self) -> Option<u64> {
        self.as_f64().map(|n| n.max(0.0).round() as u64)
    }

    #[cfg_attr(not(test), allow(dead_code))]
    pub fn as_i64(&self) -> Option<i64> {
        self.as_f64().map(|n| n.round() as i64)
    }
}

pub fn json_escape(s: &str) -> String {
    let mut out = String::with_capacity(s.len() + 8);
    for ch in s.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 0x20 => out.push(' '),
            c => out.push(c),
        }
    }
    out
}

pub fn parse_json(input: &str) -> Option<JsonVal> {
    let mut p = JsonParser {
        bytes: input.as_bytes(),
        pos: 0,
    };
    let val = p.parse_value()?;
    p.skip_ws();
    Some(val)
}

struct JsonParser<'a> {
    bytes: &'a [u8],
    pos: usize,
}

impl<'a> JsonParser<'a> {
    fn skip_ws(&mut self) {
        while self.pos < self.bytes.len() && self.bytes[self.pos].is_ascii_whitespace() {
            self.pos += 1;
        }
    }

    fn peek(&self) -> Option<u8> {
        self.bytes.get(self.pos).copied()
    }

    fn parse_value(&mut self) -> Option<JsonVal> {
        self.skip_ws();
        match self.peek()? {
            b'{' => self.parse_obj(),
            b'[' => self.parse_arr(),
            b'"' => self.parse_str().map(JsonVal::Str),
            b't' => self.consume_lit(b"true").then_some(JsonVal::Bool(true)),
            b'f' => self.consume_lit(b"false").then_some(JsonVal::Bool(false)),
            b'n' => self.consume_lit(b"null").then_some(JsonVal::Null),
            b'-' | b'0'..=b'9' => self.parse_num().map(JsonVal::Num),
            _ => None,
        }
    }

    fn consume_lit(&mut self, lit: &[u8]) -> bool {
        if self.bytes.get(self.pos..self.pos + lit.len()) == Some(lit) {
            self.pos += lit.len();
            true
        } else {
            false
        }
    }

    fn parse_str(&mut self) -> Option<String> {
        if self.peek() != Some(b'"') {
            return None;
        }
        self.pos += 1;
        let mut out = String::new();
        while self.pos < self.bytes.len() {
            let b = self.bytes[self.pos];
            if b == b'"' {
                self.pos += 1;
                return Some(out);
            }
            if b == b'\\' {
                self.pos += 1;
                let esc = *self.bytes.get(self.pos)?;
                self.pos += 1;
                match esc {
                    b'"' => out.push('"'),
                    b'\\' => out.push('\\'),
                    b'/' => out.push('/'),
                    b'n' => out.push('\n'),
                    b'r' => out.push('\r'),
                    b't' => out.push('\t'),
                    b'u' => {
                        let hex = std::str::from_utf8(self.bytes.get(self.pos..self.pos + 4)?).ok()?;
                        self.pos += 4;
                        if let Ok(code) = u32::from_str_radix(hex, 16) {
                            if let Some(c) = char::from_u32(code) {
                                out.push(c);
                            }
                        }
                    }
                    other => out.push(other as char),
                }
            } else {
                // UTF-8 multi-byte safe slice
                let rest = std::str::from_utf8(&self.bytes[self.pos..]).ok()?;
                let ch = rest.chars().next()?;
                out.push(ch);
                self.pos += ch.len_utf8();
            }
        }
        None
    }

    fn parse_num(&mut self) -> Option<f64> {
        let start = self.pos;
        if self.peek() == Some(b'-') {
            self.pos += 1;
        }
        while let Some(b) = self.peek() {
            if b.is_ascii_digit() || matches!(b, b'.' | b'e' | b'E' | b'+' | b'-') {
                self.pos += 1;
            } else {
                break;
            }
        }
        let slice = std::str::from_utf8(&self.bytes[start..self.pos]).ok()?;
        slice.parse::<f64>().ok()
    }

    fn parse_arr(&mut self) -> Option<JsonVal> {
        self.pos += 1;
        let mut items = Vec::new();
        self.skip_ws();
        if self.peek() == Some(b']') {
            self.pos += 1;
            return Some(JsonVal::Arr(items));
        }
        loop {
            items.push(self.parse_value()?);
            self.skip_ws();
            match self.peek()? {
                b',' => self.pos += 1,
                b']' => {
                    self.pos += 1;
                    return Some(JsonVal::Arr(items));
                }
                _ => return None,
            }
        }
    }

    fn parse_obj(&mut self) -> Option<JsonVal> {
        self.pos += 1;
        let mut map = HashMap::new();
        self.skip_ws();
        if self.peek() == Some(b'}') {
            self.pos += 1;
            return Some(JsonVal::Obj(map));
        }
        loop {
            self.skip_ws();
            let k = self.parse_str()?;
            self.skip_ws();
            if self.peek() != Some(b':') {
                return None;
            }
            self.pos += 1;
            let v = self.parse_value()?;
            map.insert(k, v);
            self.skip_ws();
            match self.peek()? {
                b',' => self.pos += 1,
                b'}' => {
                    self.pos += 1;
                    return Some(JsonVal::Obj(map));
                }
                _ => return None,
            }
        }
    }
}

#[allow(dead_code)]
fn _is_file(p: &Path) -> bool {
    p.is_file()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_zero_dep_json_parser_utf8_and_nested() {
        let raw = r#"{"type":"notification","app_name":"Aero7","summary":"连接成功","body":"已接入 Wi-Fi \"Office\"","timeout_ms":5000}"#;
        let val = parse_json(raw).unwrap();
        if let JsonVal::Obj(m) = val {
            assert_eq!(m.get("summary").and_then(JsonVal::as_str), Some("连接成功"));
            assert_eq!(m.get("body").and_then(JsonVal::as_str), Some("已接入 Wi-Fi \"Office\""));
            assert_eq!(m.get("timeout_ms").and_then(JsonVal::as_u64), Some(5000));
        } else {
            panic!("expected obj");
        }
    }

    #[test]
    fn test_dbus_bridge_event_dispatch_updates_all_domains() {
        let mut rt = DbusBridgeRuntime::new_offline();
        assert!(rt.apply_bridge_event_line(r#"{"type":"audio","volume_pct":82,"muted":true,"sink_name":"HDMI Audio"}"#));
        assert_eq!(rt.audio.volume_pct, 82);
        assert!(rt.audio.muted);
        assert_eq!(rt.audio.sink_name, "HDMI Audio");

        assert!(rt.apply_bridge_event_line(r#"{"type":"network","connected":true,"conn_type":"wifi","active_name":"Studio5G","wifi":[{"ssid":"Studio5G","signal":92,"in_use":true,"secured":true}]}"#));
        assert_eq!(rt.network.conn_type, "wifi");
        assert_eq!(rt.network.wifi.len(), 1);

        assert!(rt.apply_bridge_event_line(r#"{"type":"power","has_battery":true,"on_ac":false,"battery_pct":74,"charging":false,"profile":"power-saver"}"#));
        assert!(rt.power.has_battery);
        assert_eq!(rt.power.battery_pct, 74);

        assert!(rt.apply_bridge_event_line(r#"{"type":"sni_items","items":[{"id":"fcitx","service":":1.99","path":"/StatusNotifierItem","title":"Fcitx5","icon_name":"input-keyboard","tooltip":"Chinese"}]}"#));
        assert_eq!(rt.sni_items.len(), 1);
        assert_eq!(rt.sni_items[0].title, "Fcitx5");

        assert!(rt.apply_bridge_event_line(r#"{"type":"mpris","active":true,"bus_name":"org.mpris.MediaPlayer2.potplayer","status":"Playing","title":"Track 1","artist":"Artist"}"#));
        assert!(rt.mpris.as_ref().unwrap().is_playing());

        assert!(rt.apply_bridge_event_line(r#"{"type":"notification","app_name":"Updater","summary":"Updates ready","body":"3 packages available","timeout_ms":6000}"#));
        assert_eq!(rt.active_toasts.len(), 1);
        assert_eq!(rt.history.len(), 1);
    }

    #[test]
    fn test_notification_dismiss_clear_and_cap() {
        let mut rt = DbusBridgeRuntime::new_offline();
        for i in 0..5 {
            rt.push_notification("App", &format!("Title {i}"), "Body", 6000);
        }
        assert_eq!(rt.active_toasts.len(), 3);
        assert_eq!(rt.history.len(), 5);
        let first_id = rt.active_toasts[0].id;
        rt.dismiss_toast(first_id);
        assert_eq!(rt.active_toasts.len(), 2);
        rt.clear_history();
        assert!(rt.history.is_empty());
        assert!(rt.active_toasts.is_empty());
    }

    #[test]
    fn test_json_escape_and_negative_numbers_and_bools() {
        assert_eq!(json_escape("a\"b\\c\nd"), "a\\\"b\\\\c\\nd");
        let parsed = parse_json(r#"{"neg":-42,"ok":false,"nil":null,"arr":[1,2,3]}"#).unwrap();
        if let JsonVal::Obj(m) = parsed {
            assert_eq!(m.get("neg").and_then(JsonVal::as_i64), Some(-42));
            assert_eq!(m.get("ok").and_then(JsonVal::as_bool), Some(false));
            assert_eq!(m.get("nil"), Some(&JsonVal::Null));
            assert!(matches!(m.get("arr"), Some(JsonVal::Arr(v)) if v.len() == 3));
        } else {
            panic!("expected obj");
        }
    }

    #[test]
    fn test_bridge_outbound_volume_and_mute_mutates_local_state() {
        let mut rt = DbusBridgeRuntime::new_offline();
        rt.send_set_volume(88);
        assert_eq!(rt.audio.volume_pct, 88);
        assert!(!rt.audio.muted);
        rt.send_toggle_mute();
        assert!(rt.audio.muted);
        rt.send_set_power_profile("performance");
        assert_eq!(rt.power.profile, "performance");
    }

    #[test]
    fn test_settings_changed_event_and_mpris_app_scoping() {
        let mut rt = DbusBridgeRuntime::new_offline();
        assert!(rt.apply_bridge_event_line(
            r##"{"type":"settings_changed","values":{"glass-tint-color":"#1E88E5","enable-blur":false}}"##
        ));
        let updates = rt.take_pending_settings();
        assert_eq!(updates.len(), 1);
        assert_eq!(
            updates[0]
                .get("glass-tint-color")
                .and_then(JsonVal::as_str),
            Some("#1E88E5")
        );
        assert_eq!(
            updates[0]
                .get("enable-blur")
                .and_then(JsonVal::as_bool),
            Some(false)
        );
        assert!(rt.take_pending_settings().is_empty());

        assert!(rt.apply_bridge_event_line(
            r#"{"type":"mpris","active":true,"bus_name":"org.mpris.MediaPlayer2.potplayer","desktop_entry":"potplayer-linux","status":"Playing","title":"Demo","artist":"Aero7"}"#
        ));
        let mpris = rt.mpris.as_ref().unwrap();
        assert!(mpris.matches_app("potplayer-linux", "potplayer-linux"));
        assert!(!mpris.matches_app("aero7-notepad", "aero7-notepad"));
        assert!(!mpris.matches_app("aero7-explorer", "aero7-explorer"));
    }

    #[test]
    fn test_audio_peak_event_vu_monitoring_and_wifi_disconnect_passphrase_cmds() {
        let mut rt = DbusBridgeRuntime::new_offline();
        // Frozen Track 1B contract uses `"event":"audio_peak"`!
        assert!(rt.apply_bridge_event_line(r#"{"event":"audio_peak","peak":0.74}"#));
        assert!((rt.audio.peak_level - 0.74).abs() < 1e-4);

        // Regular `"type":"audio"` update preserves live peak_level
        assert!(rt.apply_bridge_event_line(
            r#"{"type":"audio","volume_pct":70,"muted":false,"sink_name":"Line Out"}"#
        ));
        assert!((rt.audio.peak_level - 0.74).abs() < 1e-4);

        // Disabling VU monitoring queues set_vu_monitoring(false) and resets peak_level
        rt.send_set_vu_monitoring(true);
        rt.send_set_vu_monitoring(false);
        assert_eq!(rt.audio.peak_level, 0.0);
        assert!(rt.outbox.iter().any(|l| l == r#"{"cmd":"set_vu_monitoring","enabled":true}"#));
        assert!(rt.outbox.iter().any(|l| l == r#"{"cmd":"set_vu_monitoring","enabled":false}"#));

        // Wi-Fi disconnect & password connect match frozen Track 1B contract
        rt.send_wifi_disconnect("wlan0");
        rt.send_wifi_connect_with_password("Studio5G", "s3cr3t\"pw");
        assert!(rt.outbox.iter().any(|l| l == r#"{"cmd":"wifi_disconnect","iface":"wlan0"}"#));
        assert!(rt
            .outbox
            .iter()
            .any(|l| l == r#"{"cmd":"wifi_connect","ssid":"Studio5G","password":"s3cr3t\"pw"}"#));

        // Network event parses active_iface cleanly
        assert!(rt.apply_bridge_event_line(
            r#"{"type":"network","connected":true,"conn_type":"wifi","active_name":"Studio5G","iface":"wlp3s0","wifi":[]}"#
        ));
        assert_eq!(rt.network.active_iface, "wlp3s0");
    }
}

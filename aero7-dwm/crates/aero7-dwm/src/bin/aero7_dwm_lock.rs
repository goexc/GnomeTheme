//! Native Windows 7 Ultimate SP1 LogonUI Lock Screen Client (`aero7-dwm-lock`).
//!
//! Uses the Wayland `ext-session-lock-v1` protocol to securely lock all connected outputs,
//! renders a crisp Win7 LogonUI frosted-glass interface via dynamic `OnceLock` Cairo/Pango/GdkPixbuf,
//! and authenticates against Linux-PAM (`libpam.so.0`) with memory-zeroized password buffers.

use std::{
    collections::HashMap,
    ffi::{CStr, CString, c_char, c_double, c_int, c_uchar, c_ulong, c_void},
    fs::File,
    io::{ErrorKind, Seek, SeekFrom, Write},
    os::fd::{AsFd, AsRawFd, FromRawFd},
    path::{Path, PathBuf},
    sync::{
        OnceLock,
        atomic::{Ordering, compiler_fence},
        mpsc::{self, Receiver, TryRecvError},
    },
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

use anyhow::{Context, Result};
use libloading::Library;
use wayland_client::{
    Connection, Dispatch, QueueHandle, WEnum,
    backend::WaylandError,
    protocol::{
        wl_buffer, wl_compositor, wl_keyboard, wl_output, wl_pointer, wl_registry, wl_seat,
        wl_shm, wl_shm_pool, wl_surface,
    },
};
use wayland_protocols::ext::session_lock::v1::client::{
    ext_session_lock_manager_v1, ext_session_lock_surface_v1, ext_session_lock_v1,
};

const MAX_PASSWORD_LEN: usize = 256;
const BTN_LEFT: u32 = 0x110;
const CAIRO_FORMAT_ARGB32: c_int = 0;
const CAIRO_LINE_CAP_ROUND: c_int = 1;
const CAIRO_LINE_JOIN_ROUND: c_int = 1;
const PANGO_ELLIPSIZE_END: c_int = 3;
const PANGO_SCALE: c_int = 1024;
const POLLIN: i16 = 0x0001;
const MFD_CLOEXEC: u32 = 0x0001;

const PAM_SUCCESS: c_int = 0;
const PAM_BUF_ERR: c_int = 5;
const PAM_CONV_ERR: c_int = 19;
const PAM_PROMPT_ECHO_OFF: c_int = 1;
const PAM_PROMPT_ECHO_ON: c_int = 2;
const PAM_ERROR_MSG: c_int = 3;
const PAM_TEXT_INFO: c_int = 4;

// ============================================================================
// CLI Configuration & 5-Language Internationalization
// ============================================================================

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
enum LockLang {
    En,
    ZhCn,
    ZhTw,
    Ja,
    Ko,
}

impl LockLang {
    fn from_code(raw: &str) -> Self {
        let low = raw.trim().to_ascii_lowercase().replace('_', "-");
        if low.starts_with("zh-tw") || low.starts_with("zh-hk") || low.starts_with("zh-hant") {
            Self::ZhTw
        } else if low.starts_with("zh") {
            Self::ZhCn
        } else if low.starts_with("ja") {
            Self::Ja
        } else if low.starts_with("ko") {
            Self::Ko
        } else {
            Self::En
        }
    }

    fn from_env() -> Self {
        for var in ["AERO7_DWM_LANG", "LC_ALL", "LC_MESSAGES", "LANG"] {
            if let Ok(val) = std::env::var(var) {
                let trimmed = val.trim();
                if !trimmed.is_empty()
                    && !trimmed.eq_ignore_ascii_case("C")
                    && !trimmed.eq_ignore_ascii_case("POSIX")
                {
                    return Self::from_code(trimmed);
                }
            }
        }
        Self::En
    }

    fn is_chinese(self) -> bool {
        matches!(self, Self::ZhCn | Self::ZhTw)
    }

    #[cfg(test)]
    const ALL: [LockLang; 5] = [Self::En, Self::ZhCn, Self::ZhTw, Self::Ja, Self::Ko];
}

fn tr(lang: LockLang, key: &str) -> &'static str {
    let idx = match lang {
        LockLang::En => 0,
        LockLang::ZhCn => 1,
        LockLang::ZhTw => 2,
        LockLang::Ja => 3,
        LockLang::Ko => 4,
    };
    let row: [&'static str; 5] = match key {
        "locked" => [
            "Locked",
            "已锁定",
            "已鎖定",
            "ロックされています",
            "잠김",
        ],
        "password_placeholder" => [
            "Password",
            "密码",
            "密碼",
            "パスワード",
            "암호",
        ],
        "auth_failed" => [
            "The password is incorrect. Try again.",
            "密码不正确，请重试。",
            "密碼不正確，請再試一次。",
            "パスワードが正しくありません。やり直してください。",
            "암호가 올바르지 않습니다. 다시 시도하세요.",
        ],
        "pam_unavailable" => [
            "Authentication service unavailable.",
            "身份验证服务不可用。",
            "驗證服務無法使用。",
            "認証サービスを利用できません。",
            "인증 서비스를 사용할 수 없습니다.",
        ],
        "verifying" => [
            "Welcome",
            "欢迎",
            "歡迎",
            "ようこそ",
            "환영합니다",
        ],
        "brand_watermark" => [
            "AlmaLinux 10 — Aero7 Glass",
            "AlmaLinux 10 — Aero7 Glass",
            "AlmaLinux 10 — Aero7 Glass",
            "AlmaLinux 10 — Aero7 Glass",
            "AlmaLinux 10 — Aero7 Glass",
        ],
        "caps_lock_on" => [
            "Caps Lock is on",
            "Caps Lock 已打开",
            "Caps Lock 已開啟",
            "Caps Lock がオンになっています",
            "Caps Lock이 켜져 있습니다",
        ],
        _ => ["", "", "", "", ""],
    };
    row[idx]
}

#[derive(Debug, Clone, PartialEq, Eq)]
struct LockCliArgs {
    lang: LockLang,
    test_unlock_after_ms: Option<u64>,
}

impl LockCliArgs {
    fn parse<I, S>(iter: I, default_lang: LockLang) -> Self
    where
        I: IntoIterator<Item = S>,
        S: AsRef<str>,
    {
        let mut lang = default_lang;
        let mut test_unlock_after_ms = None;
        let mut args = iter.into_iter().skip(1);

        while let Some(arg) = args.next() {
            let s = arg.as_ref();
            if s == "--lang" {
                if let Some(val) = args.next() {
                    lang = LockLang::from_code(val.as_ref());
                }
            } else if let Some(val) = s.strip_prefix("--lang=") {
                lang = LockLang::from_code(val);
            } else if s == "--test-unlock-after-ms" {
                if let Some(val) = args.next() {
                    if let Ok(ms) = val.as_ref().trim().parse::<u64>() {
                        test_unlock_after_ms = Some(ms);
                    }
                }
            } else if let Some(val) = s.strip_prefix("--test-unlock-after-ms=") {
                if let Ok(ms) = val.trim().parse::<u64>() {
                    test_unlock_after_ms = Some(ms);
                }
            }
        }

        Self {
            lang,
            test_unlock_after_ms,
        }
    }
}

// ============================================================================
// Secure Zeroizing Password Buffer & Evdev Scancode Mapping
// ============================================================================

struct PasswordBuffer {
    bytes: Vec<u8>,
}

impl PasswordBuffer {
    fn new() -> Self {
        Self {
            bytes: Vec::with_capacity(64),
        }
    }

    fn push_char(&mut self, ch: char) -> bool {
        if self.len_chars() >= MAX_PASSWORD_LEN {
            return false;
        }
        let mut buf = [0u8; 4];
        let encoded = ch.encode_utf8(&mut buf);
        self.bytes.extend_from_slice(encoded.as_bytes());
        true
    }

    fn pop_char(&mut self) -> bool {
        if self.bytes.is_empty() {
            return false;
        }
        let mut start = self.bytes.len() - 1;
        while start > 0 && (self.bytes[start] & 0b1100_0000) == 0b1000_0000 {
            start -= 1;
        }
        for i in start..self.bytes.len() {
            unsafe {
                std::ptr::write_volatile(self.bytes.as_mut_ptr().add(i), 0);
            }
        }
        compiler_fence(Ordering::SeqCst);
        self.bytes.truncate(start);
        true
    }

    fn len_chars(&self) -> usize {
        self.as_str().chars().count()
    }

    fn is_empty(&self) -> bool {
        self.bytes.is_empty()
    }

    fn as_str(&self) -> &str {
        std::str::from_utf8(&self.bytes).unwrap_or("")
    }

    #[cfg_attr(not(test), allow(dead_code))]
    fn masked_dots(&self) -> String {
        "●".repeat(self.len_chars())
    }

    fn zeroize(&mut self) {
        zeroize_bytes(&mut self.bytes);
        self.bytes.clear();
    }
}

impl Drop for PasswordBuffer {
    fn drop(&mut self) {
        self.zeroize();
    }
}

fn zeroize_bytes(buf: &mut [u8]) {
    for b in buf.iter_mut() {
        unsafe {
            std::ptr::write_volatile(b, 0);
        }
    }
    compiler_fence(Ordering::SeqCst);
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum KeyAction {
    Char(char),
    Backspace,
    Submit,
    Clear,
    Ignore,
}

fn map_evdev_key(key: u32, shift: bool, caps: bool) -> KeyAction {
    let upper = shift ^ caps;
    match key {
        1 => KeyAction::Clear,     // KEY_ESC
        14 => KeyAction::Backspace, // KEY_BACKSPACE
        28 | 96 => KeyAction::Submit, // KEY_ENTER | KEY_KPENTER
        57 => KeyAction::Char(' '), // KEY_SPACE

        // Number row (2..=13)
        2 => KeyAction::Char(if shift { '!' } else { '1' }),
        3 => KeyAction::Char(if shift { '@' } else { '2' }),
        4 => KeyAction::Char(if shift { '#' } else { '3' }),
        5 => KeyAction::Char(if shift { '$' } else { '4' }),
        6 => KeyAction::Char(if shift { '%' } else { '5' }),
        7 => KeyAction::Char(if shift { '^' } else { '6' }),
        8 => KeyAction::Char(if shift { '&' } else { '7' }),
        9 => KeyAction::Char(if shift { '*' } else { '8' }),
        10 => KeyAction::Char(if shift { '(' } else { '9' }),
        11 => KeyAction::Char(if shift { ')' } else { '0' }),
        12 => KeyAction::Char(if shift { '_' } else { '-' }),
        13 => KeyAction::Char(if shift { '+' } else { '=' }),

        // QWERTY top row (16..=27)
        16 => KeyAction::Char(if upper { 'Q' } else { 'q' }),
        17 => KeyAction::Char(if upper { 'W' } else { 'w' }),
        18 => KeyAction::Char(if upper { 'E' } else { 'e' }),
        19 => KeyAction::Char(if upper { 'R' } else { 'r' }),
        20 => KeyAction::Char(if upper { 'T' } else { 't' }),
        21 => KeyAction::Char(if upper { 'Y' } else { 'y' }),
        22 => KeyAction::Char(if upper { 'U' } else { 'u' }),
        23 => KeyAction::Char(if upper { 'I' } else { 'i' }),
        24 => KeyAction::Char(if upper { 'O' } else { 'o' }),
        25 => KeyAction::Char(if upper { 'P' } else { 'p' }),
        26 => KeyAction::Char(if shift { '{' } else { '[' }),
        27 => KeyAction::Char(if shift { '}' } else { ']' }),

        // Home row (30..=43)
        30 => KeyAction::Char(if upper { 'A' } else { 'a' }),
        31 => KeyAction::Char(if upper { 'S' } else { 's' }),
        32 => KeyAction::Char(if upper { 'D' } else { 'd' }),
        33 => KeyAction::Char(if upper { 'F' } else { 'f' }),
        34 => KeyAction::Char(if upper { 'G' } else { 'g' }),
        35 => KeyAction::Char(if upper { 'H' } else { 'h' }),
        36 => KeyAction::Char(if upper { 'J' } else { 'j' }),
        37 => KeyAction::Char(if upper { 'K' } else { 'k' }),
        38 => KeyAction::Char(if upper { 'L' } else { 'l' }),
        39 => KeyAction::Char(if shift { ':' } else { ';' }),
        40 => KeyAction::Char(if shift { '"' } else { '\'' }),
        41 => KeyAction::Char(if shift { '~' } else { '`' }),
        43 => KeyAction::Char(if shift { '|' } else { '\\' }),

        // Bottom row (44..=53)
        44 => KeyAction::Char(if upper { 'Z' } else { 'z' }),
        45 => KeyAction::Char(if upper { 'X' } else { 'x' }),
        46 => KeyAction::Char(if upper { 'C' } else { 'c' }),
        47 => KeyAction::Char(if upper { 'V' } else { 'v' }),
        48 => KeyAction::Char(if upper { 'B' } else { 'b' }),
        49 => KeyAction::Char(if upper { 'N' } else { 'n' }),
        50 => KeyAction::Char(if upper { 'M' } else { 'm' }),
        51 => KeyAction::Char(if shift { '<' } else { ',' }),
        52 => KeyAction::Char(if shift { '>' } else { '.' }),
        53 => KeyAction::Char(if shift { '?' } else { '/' }),

        // Numpad
        55 => KeyAction::Char('*'),
        71 => KeyAction::Char('7'),
        72 => KeyAction::Char('8'),
        73 => KeyAction::Char('9'),
        74 => KeyAction::Char('-'),
        75 => KeyAction::Char('4'),
        76 => KeyAction::Char('5'),
        77 => KeyAction::Char('6'),
        78 => KeyAction::Char('+'),
        79 => KeyAction::Char('1'),
        80 => KeyAction::Char('2'),
        81 => KeyAction::Char('3'),
        82 => KeyAction::Char('0'),
        83 => KeyAction::Char('.'),
        98 => KeyAction::Char('/'),

        _ => KeyAction::Ignore,
    }
}

// ============================================================================
// POSIX System Helpers (User Resolution, Local Clock, poll, malloc/calloc)
// ============================================================================

#[repr(C)]
struct PollFd {
    fd: c_int,
    events: i16,
    revents: i16,
}

#[repr(C)]
#[allow(dead_code)]
struct Passwd {
    pw_name: *const c_char,
    pw_passwd: *const c_char,
    pw_uid: u32,
    pw_gid: u32,
    pw_gecos: *const c_char,
    pw_dir: *const c_char,
    pw_shell: *const c_char,
}

#[repr(C)]
#[allow(dead_code)]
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
    fn poll(fds: *mut PollFd, nfds: c_ulong, timeout: c_int) -> c_int;
    fn getuid() -> u32;
    fn getpwuid(uid: u32) -> *const Passwd;
    fn localtime_r(timep: *const i64, result: *mut LibcTm) -> *mut LibcTm;
    fn calloc(nmemb: usize, size: usize) -> *mut c_void;
    fn strdup(s: *const c_char) -> *mut c_char;
    fn free(ptr: *mut c_void);
    fn memfd_create(name: *const c_char, flags: u32) -> c_int;
}

#[derive(Debug, Clone)]
struct UserIdentity {
    login_name: String,
    display_name: String,
    home_dir: PathBuf,
}

fn resolve_current_user() -> UserIdentity {
    let mut pw_login: Option<String> = None;
    let mut pw_gecos: Option<String> = None;
    let mut pw_home: Option<PathBuf> = None;

    unsafe {
        let pw = getpwuid(getuid());
        if !pw.is_null() {
            if !(*pw).pw_name.is_null() {
                if let Ok(s) = CStr::from_ptr((*pw).pw_name).to_str() {
                    if !s.trim().is_empty() {
                        pw_login = Some(s.trim().to_string());
                    }
                }
            }
            if !(*pw).pw_gecos.is_null() {
                if let Ok(s) = CStr::from_ptr((*pw).pw_gecos).to_str() {
                    let full = s.split(',').next().unwrap_or("").trim();
                    if !full.is_empty() {
                        pw_gecos = Some(full.to_string());
                    }
                }
            }
            if !(*pw).pw_dir.is_null() {
                if let Ok(s) = CStr::from_ptr((*pw).pw_dir).to_str() {
                    if !s.trim().is_empty() {
                        pw_home = Some(PathBuf::from(s));
                    }
                }
            }
        }
    }

    let env_user = std::env::var("USER")
        .ok()
        .filter(|s| !s.trim().is_empty())
        .or_else(|| {
            std::env::var("LOGNAME")
                .ok()
                .filter(|s| !s.trim().is_empty())
        });

    let login_name = env_user
        .or_else(|| pw_login.clone())
        .unwrap_or_else(|| "user".to_string());

    let display_name = if pw_login.as_deref() == Some(login_name.as_str()) {
        pw_gecos.unwrap_or_else(|| login_name.clone())
    } else {
        login_name.clone()
    };

    let home_dir = std::env::var_os("HOME")
        .map(PathBuf::from)
        .or(pw_home)
        .unwrap_or_else(|| PathBuf::from("/tmp"));

    UserIdentity {
        login_name,
        display_name,
        home_dir,
    }
}

fn format_clock_lines() -> (String, String, u64) {
    let secs = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);
    let minute_key = secs / 60;
    let t = secs as i64;
    let mut tm = LibcTm {
        tm_sec: 0,
        tm_min: 0,
        tm_hour: 0,
        tm_mday: 1,
        tm_mon: 0,
        tm_year: 126,
        tm_wday: 0,
        tm_yday: 0,
        tm_isdst: 0,
        tm_gmtoff: 0,
        tm_zone: std::ptr::null(),
    };
    unsafe {
        if !localtime_r(&t, &mut tm).is_null() {
            let line1 = format!("{:02}:{:02}", tm.tm_hour, tm.tm_min);
            let line2 = format!(
                "{:04}/{:02}/{:02}",
                tm.tm_year + 1900,
                tm.tm_mon + 1,
                tm.tm_mday
            );
            return (line1, line2, minute_key);
        }
    }
    let hh = (secs / 3600) % 24;
    let mm = (secs / 60) % 60;
    (format!("{hh:02}:{mm:02}"), "1970/01/01".to_string(), minute_key)
}

fn current_clock_minute() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs() / 60)
        .unwrap_or(0)
}

// ============================================================================
// Dynamic Linux-PAM (`libpam.so.0`) Authentication
// ============================================================================

#[repr(C)]
#[allow(dead_code)]
struct PamMessage {
    msg_style: c_int,
    msg: *const c_char,
}

#[repr(C)]
#[allow(dead_code)]
struct PamResponse {
    resp: *mut c_char,
    resp_retcode: c_int,
}

#[repr(C)]
#[allow(dead_code)]
struct PamConv {
    conv: unsafe extern "C" fn(
        num_msg: c_int,
        msg: *const *const PamMessage,
        resp: *mut *mut PamResponse,
        appdata_ptr: *mut c_void,
    ) -> c_int,
    appdata_ptr: *mut c_void,
}

struct PamLibs {
    pam_start: unsafe extern "C" fn(
        *const c_char,
        *const c_char,
        *const PamConv,
        *mut *mut c_void,
    ) -> c_int,
    pam_authenticate: unsafe extern "C" fn(*mut c_void, c_int) -> c_int,
    pam_end: unsafe extern "C" fn(*mut c_void, c_int) -> c_int,
}

unsafe impl Send for PamLibs {}
unsafe impl Sync for PamLibs {}

static PAM_LIBS: OnceLock<Option<PamLibs>> = OnceLock::new();

fn pam_libs() -> Option<&'static PamLibs> {
    PAM_LIBS
        .get_or_init(|| unsafe {
            let lib = Library::new("libpam.so.0").ok()?;
            let libs = PamLibs {
                pam_start: *lib.get(b"pam_start\0").ok()?,
                pam_authenticate: *lib.get(b"pam_authenticate\0").ok()?,
                pam_end: *lib.get(b"pam_end\0").ok()?,
            };
            // Never dlclose libpam.so.0
            std::mem::forget(lib);
            Some(libs)
        })
        .as_ref()
}

unsafe extern "C" fn pam_conv_callback(
    num_msg: c_int,
    msg: *const *const PamMessage,
    resp: *mut *mut PamResponse,
    appdata_ptr: *mut c_void,
) -> c_int {
    if num_msg <= 0 || msg.is_null() || resp.is_null() {
        return PAM_CONV_ERR;
    }
    let count = num_msg as usize;
    let responses = calloc(count, std::mem::size_of::<PamResponse>()) as *mut PamResponse;
    if responses.is_null() {
        return PAM_BUF_ERR;
    }

    for i in 0..count {
        let m = *msg.add(i);
        if m.is_null() {
            continue;
        }
        match (*m).msg_style {
            PAM_PROMPT_ECHO_OFF => {
                if !appdata_ptr.is_null() {
                    let dup = strdup(appdata_ptr as *const c_char);
                    if dup.is_null() {
                        for j in 0..i {
                            let prev = (*responses.add(j)).resp;
                            if !prev.is_null() {
                                free(prev as *mut c_void);
                            }
                        }
                        free(responses as *mut c_void);
                        return PAM_BUF_ERR;
                    }
                    (*responses.add(i)).resp = dup;
                    (*responses.add(i)).resp_retcode = 0;
                }
            }
            PAM_PROMPT_ECHO_ON | PAM_ERROR_MSG | PAM_TEXT_INFO => {
                (*responses.add(i)).resp = std::ptr::null_mut();
                (*responses.add(i)).resp_retcode = 0;
            }
            _ => {
                for j in 0..i {
                    let prev = (*responses.add(j)).resp;
                    if !prev.is_null() {
                        free(prev as *mut c_void);
                    }
                }
                free(responses as *mut c_void);
                return PAM_CONV_ERR;
            }
        }
    }

    *resp = responses;
    PAM_SUCCESS
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum PamAuthOutcome {
    Authenticated,
    Denied,
    Unavailable,
}

fn pam_authenticate_service(
    pam: &PamLibs,
    service: &str,
    username: &str,
    pw_nul: &mut [u8],
) -> Result<bool, c_int> {
    let c_service = CString::new(service).map_err(|_| PAM_CONV_ERR)?;
    let c_user = CString::new(username).map_err(|_| PAM_CONV_ERR)?;
    let conv = PamConv {
        conv: pam_conv_callback,
        appdata_ptr: pw_nul.as_mut_ptr() as *mut c_void,
    };

    unsafe {
        let mut handle: *mut c_void = std::ptr::null_mut();
        let start_rc = (pam.pam_start)(
            c_service.as_ptr(),
            c_user.as_ptr(),
            &conv,
            &mut handle,
        );
        if start_rc != PAM_SUCCESS || handle.is_null() {
            return Err(start_rc);
        }
        let auth_rc = (pam.pam_authenticate)(handle, 0);
        let _ = (pam.pam_end)(handle, auth_rc);
        Ok(auth_rc == PAM_SUCCESS)
    }
}

fn pam_authenticate_user(username: &str, password: &str) -> PamAuthOutcome {
    let Some(pam) = pam_libs() else {
        return PamAuthOutcome::Unavailable;
    };
    if password.as_bytes().contains(&0) {
        return PamAuthOutcome::Denied;
    }

    let mut pw_nul = Vec::with_capacity(password.len() + 1);
    pw_nul.extend_from_slice(password.as_bytes());
    pw_nul.push(0);

    let outcome = match pam_authenticate_service(pam, "login", username, &mut pw_nul) {
        Ok(true) => PamAuthOutcome::Authenticated,
        Ok(false) | Err(_) => {
            match pam_authenticate_service(pam, "system-auth", username, &mut pw_nul) {
                Ok(true) => PamAuthOutcome::Authenticated,
                Ok(false) => PamAuthOutcome::Denied,
                Err(_) => PamAuthOutcome::Denied,
            }
        }
    };

    zeroize_bytes(&mut pw_nul);
    outcome
}

// ============================================================================
// Dynamic Cairo / Pango / GdkPixbuf Graphics FFI (Never dlclosed)
// ============================================================================

struct LockGfxLibs {
    surf_create: unsafe extern "C" fn(c_int, c_int, c_int) -> *mut c_void,
    surf_destroy: unsafe extern "C" fn(*mut c_void),
    surf_flush: unsafe extern "C" fn(*mut c_void),
    surf_mark_dirty: unsafe extern "C" fn(*mut c_void),
    get_data: unsafe extern "C" fn(*mut c_void) -> *mut c_uchar,
    get_stride: unsafe extern "C" fn(*mut c_void) -> c_int,
    cr_new: unsafe extern "C" fn(*mut c_void) -> *mut c_void,
    cr_destroy: unsafe extern "C" fn(*mut c_void),
    save: unsafe extern "C" fn(*mut c_void),
    restore: unsafe extern "C" fn(*mut c_void),
    translate: unsafe extern "C" fn(*mut c_void, c_double, c_double),
    scale: unsafe extern "C" fn(*mut c_void, c_double, c_double),
    rect: unsafe extern "C" fn(*mut c_void, c_double, c_double, c_double, c_double),
    set_rgba: unsafe extern "C" fn(*mut c_void, c_double, c_double, c_double, c_double),
    set_source_surface: unsafe extern "C" fn(*mut c_void, *mut c_void, c_double, c_double),
    set_source: unsafe extern "C" fn(*mut c_void, *mut c_void),
    set_lw: unsafe extern "C" fn(*mut c_void, c_double),
    set_line_cap: unsafe extern "C" fn(*mut c_void, c_int),
    set_line_join: unsafe extern "C" fn(*mut c_void, c_int),
    new_sub_path: unsafe extern "C" fn(*mut c_void),
    arc: unsafe extern "C" fn(*mut c_void, c_double, c_double, c_double, c_double, c_double),
    move_to: unsafe extern "C" fn(*mut c_void, c_double, c_double),
    line_to: unsafe extern "C" fn(*mut c_void, c_double, c_double),
    close_path: unsafe extern "C" fn(*mut c_void),
    clip: unsafe extern "C" fn(*mut c_void),
    paint: unsafe extern "C" fn(*mut c_void),
    fill: unsafe extern "C" fn(*mut c_void),
    fill_preserve: unsafe extern "C" fn(*mut c_void),
    stroke: unsafe extern "C" fn(*mut c_void),
    pat_linear: unsafe extern "C" fn(c_double, c_double, c_double, c_double) -> *mut c_void,
    pat_radial: unsafe extern "C" fn(
        c_double,
        c_double,
        c_double,
        c_double,
        c_double,
        c_double,
    ) -> *mut c_void,
    pat_add_stop: unsafe extern "C" fn(*mut c_void, c_double, c_double, c_double, c_double, c_double),
    pat_destroy: unsafe extern "C" fn(*mut c_void),

    create_layout: unsafe extern "C" fn(*mut c_void) -> *mut c_void,
    show_layout: unsafe extern "C" fn(*mut c_void, *mut c_void),
    set_text: unsafe extern "C" fn(*mut c_void, *const c_char, c_int),
    set_width: unsafe extern "C" fn(*mut c_void, c_int),
    set_ellipsize: unsafe extern "C" fn(*mut c_void, c_int),
    get_pixel_size: unsafe extern "C" fn(*mut c_void, *mut c_int, *mut c_int),
    set_font: unsafe extern "C" fn(*mut c_void, *const c_void),
    font_from_str: unsafe extern "C" fn(*const c_char) -> *mut c_void,
    font_free: unsafe extern "C" fn(*mut c_void),
    unref: unsafe extern "C" fn(*mut c_void),
}

unsafe impl Send for LockGfxLibs {}
unsafe impl Sync for LockGfxLibs {}

static LOCK_GFX_LIBS: OnceLock<Option<LockGfxLibs>> = OnceLock::new();

fn lock_gfx_libs() -> Option<&'static LockGfxLibs> {
    LOCK_GFX_LIBS
        .get_or_init(|| unsafe {
            let cairo = Library::new("libcairo.so.2").ok()?;
            let pango = Library::new("libpango-1.0.so.0").ok()?;
            let pc = Library::new("libpangocairo-1.0.so.0").ok()?;
            let gobj = Library::new("libgobject-2.0.so.0").ok()?;

            let libs = LockGfxLibs {
                surf_create: *cairo.get(b"cairo_image_surface_create\0").ok()?,
                surf_destroy: *cairo.get(b"cairo_surface_destroy\0").ok()?,
                surf_flush: *cairo.get(b"cairo_surface_flush\0").ok()?,
                surf_mark_dirty: *cairo.get(b"cairo_surface_mark_dirty\0").ok()?,
                get_data: *cairo.get(b"cairo_image_surface_get_data\0").ok()?,
                get_stride: *cairo.get(b"cairo_image_surface_get_stride\0").ok()?,
                cr_new: *cairo.get(b"cairo_create\0").ok()?,
                cr_destroy: *cairo.get(b"cairo_destroy\0").ok()?,
                save: *cairo.get(b"cairo_save\0").ok()?,
                restore: *cairo.get(b"cairo_restore\0").ok()?,
                translate: *cairo.get(b"cairo_translate\0").ok()?,
                scale: *cairo.get(b"cairo_scale\0").ok()?,
                rect: *cairo.get(b"cairo_rectangle\0").ok()?,
                set_rgba: *cairo.get(b"cairo_set_source_rgba\0").ok()?,
                set_source_surface: *cairo.get(b"cairo_set_source_surface\0").ok()?,
                set_source: *cairo.get(b"cairo_set_source\0").ok()?,
                set_lw: *cairo.get(b"cairo_set_line_width\0").ok()?,
                set_line_cap: *cairo.get(b"cairo_set_line_cap\0").ok()?,
                set_line_join: *cairo.get(b"cairo_set_line_join\0").ok()?,
                new_sub_path: *cairo.get(b"cairo_new_sub_path\0").ok()?,
                arc: *cairo.get(b"cairo_arc\0").ok()?,
                move_to: *cairo.get(b"cairo_move_to\0").ok()?,
                line_to: *cairo.get(b"cairo_line_to\0").ok()?,
                close_path: *cairo.get(b"cairo_close_path\0").ok()?,
                clip: *cairo.get(b"cairo_clip\0").ok()?,
                paint: *cairo.get(b"cairo_paint\0").ok()?,
                fill: *cairo.get(b"cairo_fill\0").ok()?,
                fill_preserve: *cairo.get(b"cairo_fill_preserve\0").ok()?,
                stroke: *cairo.get(b"cairo_stroke\0").ok()?,
                pat_linear: *cairo.get(b"cairo_pattern_create_linear\0").ok()?,
                pat_radial: *cairo.get(b"cairo_pattern_create_radial\0").ok()?,
                pat_add_stop: *cairo.get(b"cairo_pattern_add_color_stop_rgba\0").ok()?,
                pat_destroy: *cairo.get(b"cairo_pattern_destroy\0").ok()?,

                create_layout: *pc.get(b"pango_cairo_create_layout\0").ok()?,
                show_layout: *pc.get(b"pango_cairo_show_layout\0").ok()?,
                set_text: *pango.get(b"pango_layout_set_text\0").ok()?,
                set_width: *pango.get(b"pango_layout_set_width\0").ok()?,
                set_ellipsize: *pango.get(b"pango_layout_set_ellipsize\0").ok()?,
                get_pixel_size: *pango.get(b"pango_layout_get_pixel_size\0").ok()?,
                set_font: *pango.get(b"pango_layout_set_font_description\0").ok()?,
                font_from_str: *pango.get(b"pango_font_description_from_string\0").ok()?,
                font_free: *pango.get(b"pango_font_description_free\0").ok()?,
                unref: *gobj.get(b"g_object_unref\0").ok()?,
            };
            // Never dlclose GLib/GObject/Pango/Cairo (GType registrations are process-global)
            std::mem::forget(cairo);
            std::mem::forget(pango);
            std::mem::forget(pc);
            std::mem::forget(gobj);
            Some(libs)
        })
        .as_ref()
}

struct PixbufLibs {
    new_from_file: unsafe extern "C" fn(*const c_char, *mut *mut c_void) -> *mut c_void,
    new_from_file_at_scale:
        unsafe extern "C" fn(*const c_char, c_int, c_int, c_int, *mut *mut c_void) -> *mut c_void,
    get_file_info: unsafe extern "C" fn(*const c_char, *mut c_int, *mut c_int) -> *mut c_void,
    get_width: unsafe extern "C" fn(*const c_void) -> c_int,
    get_height: unsafe extern "C" fn(*const c_void) -> c_int,
    get_rowstride: unsafe extern "C" fn(*const c_void) -> c_int,
    get_n_channels: unsafe extern "C" fn(*const c_void) -> c_int,
    get_pixels: unsafe extern "C" fn(*const c_void) -> *const c_uchar,
    unref: unsafe extern "C" fn(*mut c_void),
}

unsafe impl Send for PixbufLibs {}
unsafe impl Sync for PixbufLibs {}

static PIXBUF_LIBS: OnceLock<Option<PixbufLibs>> = OnceLock::new();

fn pixbuf_libs() -> Option<&'static PixbufLibs> {
    PIXBUF_LIBS
        .get_or_init(|| unsafe {
            let pb = Library::new("libgdk_pixbuf-2.0.so.0").ok()?;
            let gobj = Library::new("libgobject-2.0.so.0").ok()?;
            let libs = PixbufLibs {
                new_from_file: *pb.get(b"gdk_pixbuf_new_from_file\0").ok()?,
                new_from_file_at_scale: *pb.get(b"gdk_pixbuf_new_from_file_at_scale\0").ok()?,
                get_file_info: *pb.get(b"gdk_pixbuf_get_file_info\0").ok()?,
                get_width: *pb.get(b"gdk_pixbuf_get_width\0").ok()?,
                get_height: *pb.get(b"gdk_pixbuf_get_height\0").ok()?,
                get_rowstride: *pb.get(b"gdk_pixbuf_get_rowstride\0").ok()?,
                get_n_channels: *pb.get(b"gdk_pixbuf_get_n_channels\0").ok()?,
                get_pixels: *pb.get(b"gdk_pixbuf_get_pixels\0").ok()?,
                unref: *gobj.get(b"g_object_unref\0").ok()?,
            };
            // Never dlclose GdkPixbuf/GObject
            std::mem::forget(pb);
            std::mem::forget(gobj);
            Some(libs)
        })
        .as_ref()
}

// ============================================================================
// Cached Premultiplied BGRA Images (Background, Avatar, Win7 Brand Watermark)
// ============================================================================

struct DecodedImage {
    width: i32,
    height: i32,
    /// Premultiplied Cairo ARGB32 bytes (`[B, G, R, A]` on little-endian Linux).
    bgra: Vec<u8>,
}

/// Compute aspect-preserving "cover" dimensions `(scaled_w, scaled_h, crop_x, crop_y)`.
fn compute_cover_geometry(src_w: i32, src_h: i32, dst_w: i32, dst_h: i32) -> (i32, i32, i32, i32) {
    let sw = src_w.max(1) as f64;
    let sh = src_h.max(1) as f64;
    let dw = dst_w.max(1) as f64;
    let dh = dst_h.max(1) as f64;
    let scale = (dw / sw).max(dh / sh);
    let rw = (sw * scale).round().max(dw) as i32;
    let rh = (sh * scale).round().max(dh) as i32;
    let cx = ((rw - dst_w) / 2).max(0);
    let cy = ((rh - dst_h) / 2).max(0);
    (rw, rh, cx, cy)
}

unsafe fn pixbuf_to_premul_bgra(
    pb_lib: &PixbufLibs,
    pb: *mut c_void,
    crop_x: i32,
    crop_y: i32,
    out_w: i32,
    out_h: i32,
) -> Option<DecodedImage> {
    let w = (pb_lib.get_width)(pb);
    let h = (pb_lib.get_height)(pb);
    let stride = (pb_lib.get_rowstride)(pb) as usize;
    let n_ch = (pb_lib.get_n_channels)(pb) as usize;
    let ptr = (pb_lib.get_pixels)(pb);
    if w <= 0 || h <= 0 || ptr.is_null() || n_ch < 3 {
        return None;
    }

    let cx = crop_x.max(0) as usize;
    let cy = crop_y.max(0) as usize;
    let tw = out_w.min(w - crop_x.max(0)).max(1) as usize;
    let th = out_h.min(h - crop_y.max(0)).max(1) as usize;
    let mut bgra = vec![0u8; tw * th * 4];

    for y in 0..th {
        let src_row = std::slice::from_raw_parts(ptr.add((y + cy) * stride), (w as usize) * n_ch);
        let dst_row = &mut bgra[y * tw * 4..(y + 1) * tw * 4];
        for x in 0..tw {
            let sp = (x + cx) * n_ch;
            let dp = x * 4;
            let r = src_row[sp] as u32;
            let g = src_row[sp + 1] as u32;
            let b = src_row[sp + 2] as u32;
            if n_ch >= 4 {
                let a = src_row[sp + 3] as u32;
                dst_row[dp] = ((b * a + 127) / 255) as u8;
                dst_row[dp + 1] = ((g * a + 127) / 255) as u8;
                dst_row[dp + 2] = ((r * a + 127) / 255) as u8;
                dst_row[dp + 3] = a as u8;
            } else {
                dst_row[dp] = b as u8;
                dst_row[dp + 1] = g as u8;
                dst_row[dp + 2] = r as u8;
                dst_row[dp + 3] = 255;
            }
        }
    }

    Some(DecodedImage {
        width: tw as i32,
        height: th as i32,
        bgra,
    })
}

fn load_image_cover(path: &Path, dst_w: i32, dst_h: i32) -> Option<DecodedImage> {
    if !path.is_file() {
        return None;
    }
    let pb_lib = pixbuf_libs()?;
    let c_path = CString::new(path.to_string_lossy().as_bytes()).ok()?;

    unsafe {
        let mut src_w: c_int = 0;
        let mut src_h: c_int = 0;
        let info = (pb_lib.get_file_info)(c_path.as_ptr(), &mut src_w, &mut src_h);
        let (scale_w, scale_h, crop_x, crop_y) = if !info.is_null() && src_w > 0 && src_h > 0 {
            compute_cover_geometry(src_w, src_h, dst_w, dst_h)
        } else {
            (dst_w, dst_h, 0, 0)
        };

        let pb = (pb_lib.new_from_file_at_scale)(
            c_path.as_ptr(),
            scale_w,
            scale_h,
            0,
            std::ptr::null_mut(),
        );
        if pb.is_null() {
            return None;
        }
        let img = pixbuf_to_premul_bgra(pb_lib, pb, crop_x, crop_y, dst_w, dst_h);
        (pb_lib.unref)(pb);
        img
    }
}

fn load_image_native(path: &Path) -> Option<DecodedImage> {
    if !path.is_file() {
        return None;
    }
    let pb_lib = pixbuf_libs()?;
    let c_path = CString::new(path.to_string_lossy().as_bytes()).ok()?;

    unsafe {
        let pb = (pb_lib.new_from_file)(c_path.as_ptr(), std::ptr::null_mut());
        if pb.is_null() {
            return None;
        }
        let w = (pb_lib.get_width)(pb);
        let h = (pb_lib.get_height)(pb);
        let img = pixbuf_to_premul_bgra(pb_lib, pb, 0, 0, w, h);
        (pb_lib.unref)(pb);
        img
    }
}

/// Optional runtime Win7 `authui.dll` logon sprite pack loaded from `~/.local/share/aero7-glass/logon/`
/// or `/usr/share/aero7-glass/logon/` (never tracked in Git; falls back cleanly to procedural Cairo).
#[derive(Default)]
struct LogonSprites {
    avatar_frame_125: Option<DecodedImage>,
    edit_normal: Option<DecodedImage>,
    edit_hover: Option<DecodedImage>,
    edit_focus: Option<DecodedImage>,
    edit_disabled: Option<DecodedImage>,
    orb_arrow_normal: Option<DecodedImage>,
    orb_arrow_hover: Option<DecodedImage>,
    orb_arrow_pressed: Option<DecodedImage>,
    orb_arrow_disabled: Option<DecodedImage>,
    btn_glass_normal: Option<DecodedImage>,
    btn_glass_hover: Option<DecodedImage>,
    btn_glass_pressed: Option<DecodedImage>,
    power_main_normal: Option<DecodedImage>,
    power_main_hover: Option<DecodedImage>,
    #[allow(dead_code)]
    power_main_pressed: Option<DecodedImage>,
    power_arrow_normal: Option<DecodedImage>,
    power_arrow_hover: Option<DecodedImage>,
    #[allow(dead_code)]
    power_arrow_pressed: Option<DecodedImage>,
    glyph_a11y: Option<DecodedImage>,
    glyph_power: Option<DecodedImage>,
    glyph_warning: Option<DecodedImage>,
}

fn discover_logon_sprite_dirs(home_dir: &Path) -> Vec<PathBuf> {
    let mut dirs = Vec::new();
    if let Ok(custom) = std::env::var("AERO7_LOGON_DIR") {
        let p = PathBuf::from(custom.trim());
        if p.is_dir() {
            dirs.push(p);
        }
    }
    for cand in [
        home_dir.join(".local/share/aero7-glass/logon"),
        PathBuf::from("/usr/share/aero7-glass/logon"),
        PathBuf::from("/usr/local/share/aero7-glass/logon"),
    ] {
        if cand.is_dir() && !dirs.contains(&cand) {
            dirs.push(cand);
        }
    }
    dirs
}

impl LogonSprites {
    fn load(home_dir: &Path) -> Self {
        let dirs = discover_logon_sprite_dirs(home_dir);
        let find = |fname: &str| -> Option<DecodedImage> {
            dirs.iter()
                .map(|d| d.join(fname))
                .find(|p| p.is_file())
                .and_then(|p| load_image_native(&p))
        };
        Self {
            avatar_frame_125: find("avatar-frame-125.png"),
            edit_normal: find("edit-normal.png"),
            edit_hover: find("edit-hover.png"),
            edit_focus: find("edit-focus.png"),
            edit_disabled: find("edit-disabled.png"),
            orb_arrow_normal: find("orb-arrow-normal.png"),
            orb_arrow_hover: find("orb-arrow-hover.png"),
            orb_arrow_pressed: find("orb-arrow-pressed.png"),
            orb_arrow_disabled: find("orb-arrow-disabled.png"),
            btn_glass_normal: find("btn-glass-normal.png"),
            btn_glass_hover: find("btn-glass-hover.png"),
            btn_glass_pressed: find("btn-glass-pressed.png"),
            power_main_normal: find("power-main-normal.png"),
            power_main_hover: find("power-main-hover.png"),
            power_main_pressed: find("power-main-pressed.png"),
            power_arrow_normal: find("power-arrow-normal.png"),
            power_arrow_hover: find("power-arrow-hover.png"),
            power_arrow_pressed: find("power-arrow-pressed.png"),
            glyph_a11y: find("glyph-a11y.png"),
            glyph_power: find("glyph-power.png"),
            glyph_warning: find("glyph-warning.png"),
        }
    }
}

struct LockAssets {
    backgrounds: HashMap<(i32, i32), Option<DecodedImage>>,
    avatar: Option<DecodedImage>,
    brand: Option<DecodedImage>,
    sprites: LogonSprites,
    home_dir: PathBuf,
}

impl LockAssets {
    fn new(home_dir: PathBuf, lang: LockLang) -> Self {
        let avatar_candidates = [home_dir.join(".face"), home_dir.join(".face.icon")];
        let avatar = avatar_candidates
            .iter()
            .find_map(|p| load_image_cover(p, 108, 108));

        let user_bg_dir = home_dir.join(".local/share/backgrounds/aero7-glass");
        let sys_bg_dir = PathBuf::from("/usr/share/backgrounds/aero7-glass");
        let brand_candidates: Vec<PathBuf> = if lang.is_chinese() {
            vec![
                sys_bg_dir.join("aero7-logon-brand-zh.png"),
                user_bg_dir.join("aero7-logon-brand-zh.png"),
                sys_bg_dir.join("aero7-logon-brand.png"),
                user_bg_dir.join("aero7-logon-brand.png"),
            ]
        } else {
            vec![
                sys_bg_dir.join("aero7-logon-brand.png"),
                user_bg_dir.join("aero7-logon-brand.png"),
            ]
        };
        let brand = brand_candidates.iter().find_map(|p| load_image_native(p));
        let sprites = LogonSprites::load(&home_dir);

        Self {
            backgrounds: HashMap::new(),
            avatar,
            brand,
            sprites,
            home_dir,
        }
    }

    fn ensure_background(&mut self, w: i32, h: i32) {
        let key = (w, h);
        if !self.backgrounds.contains_key(&key) {
            let candidates = [
                PathBuf::from("/usr/share/backgrounds/aero7-glass/aero7-logon.png"),
                self.home_dir
                    .join(".local/share/backgrounds/aero7-glass/aero7-logon.png"),
            ];
            let loaded = candidates.iter().find_map(|p| load_image_cover(p, w, h));
            self.backgrounds.insert(key, loaded);
        }
    }

    fn cached_background(&self, w: i32, h: i32) -> Option<&DecodedImage> {
        self.backgrounds.get(&(w, h)).and_then(|o| o.as_ref())
    }
}

// ============================================================================
// Win7 Ultimate SP1 LogonUI Layout & Cairo/Pango Renderer
// ============================================================================

#[derive(Debug, Clone, Copy)]
struct RectF {
    x: f64,
    y: f64,
    w: f64,
    h: f64,
}

impl RectF {
    fn contains(&self, px: f64, py: f64) -> bool {
        px >= self.x && px <= self.x + self.w && py >= self.y && py <= self.y + self.h
    }
}

#[derive(Debug, Clone, Copy)]
struct LockLayout {
    cx: f64,
    avatar_frame: RectF,
    avatar_inner: RectF,
    name_y: f64,
    subtitle_y: f64,
    input_box: RectF,
    submit_btn: RectF,
    error_y: f64,
    ease_btn: RectF,
    power_main_btn: RectF,
    power_arrow_btn: RectF,
    clock_badge: RectF,
}

impl LockLayout {
    fn for_size(w: i32, h: i32) -> Self {
        let wf = w.max(320) as f64;
        let hf = h.max(240) as f64;
        let cx = wf * 0.5;
        let cy = (hf * 0.44).max(170.0);

        let avatar_frame = RectF {
            x: cx - 66.0,
            y: cy - 154.0,
            w: 132.0,
            h: 132.0,
        };
        let avatar_inner = RectF {
            x: avatar_frame.x + 12.0,
            y: avatar_frame.y + 12.0,
            w: 108.0,
            h: 108.0,
        };

        let avatar_bottom = avatar_frame.y + avatar_frame.h;
        let name_y = avatar_bottom + 14.0;
        let subtitle_y = avatar_bottom + 46.0;

        let input_w = 268.0;
        let input_h = 32.0;
        let btn_w = 34.0;
        let btn_h = 32.0;
        let gap = 6.0;
        let group_w = input_w + gap + btn_w;
        let input_x = cx - group_w * 0.5;
        let input_y = avatar_bottom + 78.0;

        let input_box = RectF {
            x: input_x,
            y: input_y,
            w: input_w,
            h: input_h,
        };
        let submit_btn = RectF {
            x: input_x + input_w + gap,
            y: input_y,
            w: btn_w,
            h: btn_h,
        };
        let error_y = input_y + input_h + 14.0;

        // Authentic Win7 Ultimate bottom corners: Ease-of-Access bottom-left, crimson split Power bottom-right
        let ease_btn = RectF {
            x: 28.0,
            y: (hf - 62.0).max(12.0),
            w: 44.0,
            h: 34.0,
        };
        let power_arrow_btn = RectF {
            x: (wf - 28.0 - 22.0).max(12.0),
            y: (hf - 62.0).max(12.0),
            w: 22.0,
            h: 34.0,
        };
        let power_main_btn = RectF {
            x: (power_arrow_btn.x - 44.0).max(12.0),
            y: power_arrow_btn.y,
            w: 44.0,
            h: 34.0,
        };

        let badge_w = 132.0;
        let badge_h = 46.0;
        let clock_badge = RectF {
            x: (power_main_btn.x - badge_w - 14.0).max(80.0),
            y: (hf - badge_h - 22.0).max(12.0),
            w: badge_w,
            h: badge_h,
        };

        Self {
            cx,
            avatar_frame,
            avatar_inner,
            name_y,
            subtitle_y,
            input_box,
            submit_btn,
            error_y,
            ease_btn,
            power_main_btn,
            power_arrow_btn,
            clock_badge,
        }
    }

    fn submit_btn_contains(&self, x: f64, y: f64) -> bool {
        self.submit_btn.contains(x, y)
    }

    fn ease_btn_contains(&self, x: f64, y: f64) -> bool {
        self.ease_btn.contains(x, y)
    }

    fn power_btn_contains(&self, x: f64, y: f64) -> bool {
        self.power_main_btn.contains(x, y) || self.power_arrow_btn.contains(x, y)
    }
}

struct RenderParams<'a> {
    width: i32,
    height: i32,
    lang: LockLang,
    display_name: &'a str,
    password_dots_count: usize,
    btn_hovered: bool,
    btn_pressed: bool,
    ease_hovered: bool,
    power_hovered: bool,
    caps_lock_on: bool,
    verifying: bool,
    auth_anim_frame: u32,
    error_msg: Option<&'a str>,
    clock_time: &'a str,
    clock_date: &'a str,
    ease_open: bool,
    ease_flags: [bool; 4],
}

unsafe fn draw_rounded_rect(
    f: &LockGfxLibs,
    cr: *mut c_void,
    r: RectF,
    radius: f64,
) {
    let rad = radius.min(r.w * 0.5).min(r.h * 0.5).max(0.0);
    let pi = std::f64::consts::PI;
    (f.new_sub_path)(cr);
    (f.arc)(cr, r.x + r.w - rad, r.y + rad, rad, -0.5 * pi, 0.0);
    (f.arc)(cr, r.x + r.w - rad, r.y + r.h - rad, rad, 0.0, 0.5 * pi);
    (f.arc)(cr, r.x + rad, r.y + r.h - rad, rad, 0.5 * pi, pi);
    (f.arc)(cr, r.x + rad, r.y + rad, rad, pi, 1.5 * pi);
    (f.close_path)(cr);
}

unsafe fn make_cairo_surface_for_decoded(f: &LockGfxLibs, img: &DecodedImage) -> *mut c_void {
    let surf = (f.surf_create)(CAIRO_FORMAT_ARGB32, img.width, img.height);
    if surf.is_null() {
        return std::ptr::null_mut();
    }
    let dst_ptr = (f.get_data)(surf);
    let dst_stride = (f.get_stride)(surf) as usize;
    let row_bytes = (img.width as usize) * 4;
    if !dst_ptr.is_null() && dst_stride >= row_bytes && img.bgra.len() >= row_bytes * (img.height as usize) {
        for y in 0..(img.height as usize) {
            let src = &img.bgra[y * row_bytes..(y + 1) * row_bytes];
            let dst = std::slice::from_raw_parts_mut(dst_ptr.add(y * dst_stride), row_bytes);
            dst.copy_from_slice(src);
        }
        (f.surf_mark_dirty)(surf);
        surf
    } else {
        (f.surf_destroy)(surf);
        std::ptr::null_mut()
    }
}

unsafe fn blit_decoded_image(
    f: &LockGfxLibs,
    cr: *mut c_void,
    img: &DecodedImage,
    dx: f64,
    dy: f64,
) {
    let surf = make_cairo_surface_for_decoded(f, img);
    if surf.is_null() {
        return;
    }
    (f.set_source_surface)(cr, surf, dx, dy);
    (f.paint)(cr);
    (f.surf_destroy)(surf);
}

unsafe fn blit_decoded_scaled(
    f: &LockGfxLibs,
    cr: *mut c_void,
    img: &DecodedImage,
    dst: RectF,
) {
    if img.width <= 0 || img.height <= 0 || dst.w <= 0.5 || dst.h <= 0.5 {
        return;
    }
    let surf = make_cairo_surface_for_decoded(f, img);
    if surf.is_null() {
        return;
    }
    (f.save)(cr);
    (f.translate)(cr, dst.x, dst.y);
    (f.scale)(cr, dst.w / (img.width as f64), dst.h / (img.height as f64));
    (f.set_source_surface)(cr, surf, 0.0, 0.0);
    (f.paint)(cr);
    (f.restore)(cr);
    (f.surf_destroy)(surf);
}

fn compute_nine_slice_segments(
    src_len: i32,
    dst_len: f64,
    m_start: i32,
    m_end: i32,
) -> ([(f64, f64); 3], [(f64, f64); 3]) {
    let s_tot = (src_len.max(1)) as f64;
    let d_tot = dst_len.max(0.0);
    let ms = (m_start.max(0) as f64).min(s_tot * 0.5);
    let me = (m_end.max(0) as f64).min((s_tot - ms).max(0.0));
    let sm = (s_tot - ms - me).max(0.0);
    let (ds, de) = if ms + me > d_tot && (ms + me) > 0.0 {
        let ratio = d_tot / (ms + me);
        (ms * ratio, me * ratio)
    } else {
        (ms, me)
    };
    let dm = (d_tot - ds - de).max(0.0);
    ([(0.0, ms), (ms, sm), (ms + sm, me)], [(0.0, ds), (ds, dm), (ds + dm, de)])
}

unsafe fn blit_decoded_nine_slice(
    f: &LockGfxLibs,
    cr: *mut c_void,
    img: &DecodedImage,
    dst: RectF,
    margins: [i32; 4],
) {
    if img.width <= 0 || img.height <= 0 || dst.w <= 0.5 || dst.h <= 0.5 {
        return;
    }
    let surf = make_cairo_surface_for_decoded(f, img);
    if surf.is_null() {
        return;
    }
    let (sx_segs, dx_segs) = compute_nine_slice_segments(img.width, dst.w, margins[0], margins[1]);
    let (sy_segs, dy_segs) = compute_nine_slice_segments(img.height, dst.h, margins[2], margins[3]);
    for row in 0..3 {
        let (sy, sh) = sy_segs[row];
        let (ry, rh) = dy_segs[row];
        if sh <= 0.0 || rh <= 0.0 {
            continue;
        }
        for col in 0..3 {
            let (sx, sw) = sx_segs[col];
            let (rx, rw) = dx_segs[col];
            if sw <= 0.0 || rw <= 0.0 {
                continue;
            }
            (f.save)(cr);
            (f.rect)(cr, dst.x + rx, dst.y + ry, rw, rh);
            (f.clip)(cr);
            (f.translate)(cr, dst.x + rx, dst.y + ry);
            (f.scale)(cr, rw / sw, rh / sh);
            (f.set_source_surface)(cr, surf, -sx, -sy);
            (f.paint)(cr);
            (f.restore)(cr);
        }
    }
    (f.surf_destroy)(surf);
}

unsafe fn draw_pango_text(
    f: &LockGfxLibs,
    cr: *mut c_void,
    text: &str,
    font: &str,
    x: f64,
    y: f64,
    max_w_px: Option<i32>,
    rgba: (f64, f64, f64, f64),
) {
    let Ok(ct) = CString::new(text) else { return };
    let Ok(cf) = CString::new(font) else { return };
    let layout = (f.create_layout)(cr);
    if layout.is_null() {
        return;
    }
    let desc = (f.font_from_str)(cf.as_ptr());
    if !desc.is_null() {
        (f.set_font)(layout, desc);
    }
    if let Some(mw) = max_w_px {
        (f.set_width)(layout, mw.max(24) * PANGO_SCALE);
        (f.set_ellipsize)(layout, PANGO_ELLIPSIZE_END);
    }
    (f.set_text)(layout, ct.as_ptr(), -1);
    (f.set_rgba)(cr, rgba.0, rgba.1, rgba.2, rgba.3);
    (f.move_to)(cr, x, y);
    (f.show_layout)(cr, layout);
    if !desc.is_null() {
        (f.font_free)(desc);
    }
    (f.unref)(layout);
}

unsafe fn measure_pango_text(
    f: &LockGfxLibs,
    cr: *mut c_void,
    text: &str,
    font: &str,
) -> (i32, i32) {
    let Ok(ct) = CString::new(text) else {
        return (0, 0);
    };
    let Ok(cf) = CString::new(font) else {
        return (0, 0);
    };
    let layout = (f.create_layout)(cr);
    if layout.is_null() {
        return (0, 0);
    }
    let desc = (f.font_from_str)(cf.as_ptr());
    if !desc.is_null() {
        (f.set_font)(layout, desc);
    }
    (f.set_text)(layout, ct.as_ptr(), -1);
    let mut pw: c_int = 0;
    let mut ph: c_int = 0;
    (f.get_pixel_size)(layout, &mut pw, &mut ph);
    if !desc.is_null() {
        (f.font_free)(desc);
    }
    (f.unref)(layout);
    (pw, ph)
}

unsafe fn draw_centered_shadowed_text(
    f: &LockGfxLibs,
    cr: *mut c_void,
    text: &str,
    font: &str,
    cx: f64,
    y: f64,
    rgba: (f64, f64, f64, f64),
) {
    let (tw, _th) = measure_pango_text(f, cr, text, font);
    let x = cx - (tw as f64) * 0.5;
    draw_pango_text(f, cr, text, font, x, y + 2.0, None, (0.0, 0.04, 0.12, 0.45));
    draw_pango_text(f, cr, text, font, x + 1.0, y + 1.2, None, (0.0, 0.03, 0.09, 0.78));
    draw_pango_text(f, cr, text, font, x, y, None, rgba);
}

unsafe fn draw_fallback_logon_gradient(f: &LockGfxLibs, cr: *mut c_void, wf: f64, hf: f64) {
    // Rich Win7 Ultimate LogonUI cerulean / turquoise radial aurora backdrop
    let base = (f.pat_linear)(0.0, 0.0, wf, hf);
    (f.pat_add_stop)(base, 0.0, 0.03, 0.15, 0.34, 1.0);
    (f.pat_add_stop)(base, 0.45, 0.05, 0.31, 0.56, 1.0);
    (f.pat_add_stop)(base, 0.78, 0.04, 0.24, 0.46, 1.0);
    (f.pat_add_stop)(base, 1.0, 0.02, 0.11, 0.26, 1.0);
    (f.set_source)(cr, base);
    (f.paint)(cr);
    (f.pat_destroy)(base);

    // Center luminous cerulean/turquoise bloom behind user portrait
    let bloom1 = (f.pat_radial)(
        wf * 0.50,
        hf * 0.42,
        16.0,
        wf * 0.50,
        hf * 0.42,
        wf.max(hf) * 0.55,
    );
    (f.pat_add_stop)(bloom1, 0.0, 0.26, 0.78, 0.94, 0.46);
    (f.pat_add_stop)(bloom1, 0.45, 0.12, 0.52, 0.78, 0.24);
    (f.pat_add_stop)(bloom1, 1.0, 0.02, 0.12, 0.28, 0.0);
    (f.set_source)(cr, bloom1);
    (f.paint)(cr);
    (f.pat_destroy)(bloom1);

    // Upper-right Win7 aqua/teal secondary aurora sweep
    let bloom2 = (f.pat_radial)(
        wf * 0.78,
        hf * 0.18,
        10.0,
        wf * 0.78,
        hf * 0.18,
        wf.max(hf) * 0.42,
    );
    (f.pat_add_stop)(bloom2, 0.0, 0.42, 0.90, 0.96, 0.34);
    (f.pat_add_stop)(bloom2, 0.55, 0.14, 0.62, 0.80, 0.14);
    (f.pat_add_stop)(bloom2, 1.0, 0.0, 0.20, 0.40, 0.0);
    (f.set_source)(cr, bloom2);
    (f.paint)(cr);
    (f.pat_destroy)(bloom2);

    // Lower-left subtle turquoise counter-glow
    let bloom3 = (f.pat_radial)(
        wf * 0.18,
        hf * 0.82,
        10.0,
        wf * 0.18,
        hf * 0.82,
        wf.max(hf) * 0.40,
    );
    (f.pat_add_stop)(bloom3, 0.0, 0.18, 0.72, 0.84, 0.28);
    (f.pat_add_stop)(bloom3, 1.0, 0.02, 0.14, 0.30, 0.0);
    (f.set_source)(cr, bloom3);
    (f.paint)(cr);
    (f.pat_destroy)(bloom3);
}

unsafe fn draw_avatar_frame(
    f: &LockGfxLibs,
    cr: *mut c_void,
    layout: &LockLayout,
    avatar: Option<&DecodedImage>,
    sprites: &LogonSprites,
) {
    let af = layout.avatar_frame;
    let ai = layout.avatar_inner;

    if sprites.avatar_frame_125.is_none() {
        // Procedural fallback: Soft multi-pass outer shadow + double-crystal glass bezel
        for (pad, dy, alpha) in [(6.0, 5.0, 0.10), (3.5, 3.0, 0.16), (1.5, 2.0, 0.24)] {
            let sr = RectF {
                x: af.x - pad,
                y: af.y - pad + dy,
                w: af.w + pad * 2.0,
                h: af.h + pad * 2.0,
            };
            draw_rounded_rect(f, cr, sr, 14.0);
            (f.set_rgba)(cr, 0.0, 0.04, 0.12, alpha);
            (f.fill)(cr);
        }

        draw_rounded_rect(f, cr, af, 12.0);
        let glass = (f.pat_linear)(af.x, af.y, af.x, af.y + af.h);
        (f.pat_add_stop)(glass, 0.0, 1.0, 1.0, 1.0, 0.40);
        (f.pat_add_stop)(glass, 0.48, 0.82, 0.93, 1.0, 0.18);
        (f.pat_add_stop)(glass, 0.52, 0.70, 0.86, 0.98, 0.14);
        (f.pat_add_stop)(glass, 1.0, 0.86, 0.95, 1.0, 0.30);
        (f.set_source)(cr, glass);
        (f.fill_preserve)(cr);
        (f.pat_destroy)(glass);

        (f.set_rgba)(cr, 1.0, 1.0, 1.0, 0.56);
        (f.set_lw)(cr, 1.3);
        (f.stroke)(cr);

        let outer_rim = RectF {
            x: af.x - 0.8,
            y: af.y - 0.8,
            w: af.w + 1.6,
            h: af.h + 1.6,
        };
        draw_rounded_rect(f, cr, outer_rim, 12.6);
        (f.set_rgba)(cr, 0.03, 0.10, 0.20, 0.42);
        (f.set_lw)(cr, 1.0);
        (f.stroke)(cr);

        let inner_groove = RectF {
            x: af.x + 8.0,
            y: af.y + 8.0,
            w: af.w - 16.0,
            h: af.h - 16.0,
        };
        draw_rounded_rect(f, cr, inner_groove, 8.0);
        (f.set_rgba)(cr, 1.0, 1.0, 1.0, 0.28);
        (f.set_lw)(cr, 1.2);
        (f.stroke)(cr);
    }

    // Clipped 108x108 portrait tile (real ~/.face or Win7 crystal user silhouette)
    (f.save)(cr);
    draw_rounded_rect(f, cr, ai, 6.0);
    (f.clip)(cr);

    if let Some(img) = avatar {
        blit_decoded_image(f, cr, img, ai.x, ai.y);
    } else {
        let bg = (f.pat_linear)(ai.x, ai.y, ai.x, ai.y + ai.h);
        (f.pat_add_stop)(bg, 0.0, 0.34, 0.70, 0.96, 1.0);
        (f.pat_add_stop)(bg, 0.55, 0.14, 0.48, 0.82, 1.0);
        (f.pat_add_stop)(bg, 1.0, 0.08, 0.28, 0.58, 1.0);
        (f.set_source)(cr, bg);
        (f.paint)(cr);
        (f.pat_destroy)(bg);

        let pcx = ai.x + ai.w * 0.5;
        let pi = std::f64::consts::PI;

        let glow = (f.pat_radial)(pcx, ai.y + 44.0, 4.0, pcx, ai.y + 44.0, 56.0);
        (f.pat_add_stop)(glow, 0.0, 0.70, 0.92, 1.0, 0.45);
        (f.pat_add_stop)(glow, 1.0, 0.20, 0.56, 0.90, 0.0);
        (f.set_source)(cr, glow);
        (f.paint)(cr);
        (f.pat_destroy)(glow);

        (f.new_sub_path)(cr);
        (f.arc)(cr, pcx, ai.y + 39.0, 19.5, 0.0, 2.0 * pi);
        (f.set_rgba)(cr, 0.95, 0.98, 1.0, 0.96);
        (f.fill)(cr);

        (f.new_sub_path)(cr);
        (f.arc)(cr, pcx, ai.y + 104.0, 39.0, pi, 2.0 * pi);
        (f.close_path)(cr);
        (f.set_rgba)(cr, 0.92, 0.97, 1.0, 0.94);
        (f.fill)(cr);
    }

    if sprites.avatar_frame_125.is_none() {
        let sheen = (f.pat_linear)(ai.x, ai.y, ai.x, ai.y + ai.h * 0.46);
        (f.pat_add_stop)(sheen, 0.0, 1.0, 1.0, 1.0, 0.26);
        (f.pat_add_stop)(sheen, 1.0, 1.0, 1.0, 1.0, 0.0);
        (f.set_source)(cr, sheen);
        (f.paint)(cr);
        (f.pat_destroy)(sheen);
    }

    (f.restore)(cr);

    // Authentic Win7 `authui.dll` crystal avatar frame overlay (`avatar-frame-125.png`, 238x238 includes outer drop-shadow halo)
    if let Some(ref frame_img) = sprites.avatar_frame_125 {
        let pad = 22.0;
        blit_decoded_scaled(
            f,
            cr,
            frame_img,
            RectF {
                x: af.x - pad,
                y: af.y - pad,
                w: af.w + pad * 2.0,
                h: af.h + pad * 2.0,
            },
        );
    } else {
        draw_rounded_rect(f, cr, ai, 6.0);
        (f.set_rgba)(cr, 0.04, 0.14, 0.28, 0.62);
        (f.set_lw)(cr, 1.1);
        (f.stroke)(cr);
    }
}

unsafe fn draw_authenticating_spinner(
    f: &LockGfxLibs,
    cr: *mut c_void,
    cx: f64,
    cy: f64,
    radius: f64,
    frame: u32,
) {
    const DOTS: usize = 12;
    let lead = (frame as usize) % DOTS;
    for i in 0..DOTS {
        let dist = (DOTS + lead - i) % DOTS;
        let alpha = (1.0 - (dist as f64) / (DOTS as f64)).powf(1.6).max(0.14);
        let angle = (i as f64) * (2.0 * std::f64::consts::PI / DOTS as f64) - std::f64::consts::FRAC_PI_2;
        let px = cx + angle.cos() * radius;
        let py = cy + angle.sin() * radius;
        let dot_r = if dist == 0 { 2.5 } else if dist <= 2 { 2.1 } else { 1.6 };
        (f.new_sub_path)(cr);
        (f.arc)(cr, px, py, dot_r, 0.0, 2.0 * std::f64::consts::PI);
        (f.set_rgba)(cr, 0.72, 0.94, 1.0, alpha);
        (f.fill)(cr);
    }
}

unsafe fn draw_password_row(
    f: &LockGfxLibs,
    cr: *mut c_void,
    layout: &LockLayout,
    p: &RenderParams<'_>,
    sprites: &LogonSprites,
) {
    let ib = layout.input_box;
    let sb = layout.submit_btn;

    // 1. Authentic Win7 9-slice password input box (`edit-{focus,disabled,normal}.png` 9x9, margins [3,3,3,3])
    let edit_sp = if p.verifying {
        sprites.edit_disabled.as_ref().or(sprites.edit_normal.as_ref())
    } else {
        sprites.edit_focus.as_ref().or(sprites.edit_hover.as_ref()).or(sprites.edit_normal.as_ref())
    };
    if let Some(sp) = edit_sp {
        blit_decoded_nine_slice(f, cr, sp, ib, [3, 3, 3, 3]);
    } else {
        let box_shadow = RectF {
            x: ib.x - 1.5,
            y: ib.y - 1.0,
            w: ib.w + 3.0,
            h: ib.h + 3.5,
        };
        draw_rounded_rect(f, cr, box_shadow, 4.5);
        (f.set_rgba)(cr, 0.0, 0.06, 0.16, 0.34);
        (f.fill)(cr);

        draw_rounded_rect(f, cr, ib, 3.0);
        let ib_fill = (f.pat_linear)(ib.x, ib.y, ib.x, ib.y + ib.h);
        (f.pat_add_stop)(ib_fill, 0.0, 0.96, 0.985, 1.0, 0.93);
        (f.pat_add_stop)(ib_fill, 0.22, 1.0, 1.0, 1.0, 0.97);
        (f.pat_add_stop)(ib_fill, 1.0, 0.94, 0.975, 1.0, 0.96);
        (f.set_source)(cr, ib_fill);
        (f.fill_preserve)(cr);
        (f.pat_destroy)(ib_fill);

        (f.set_rgba)(cr, 0.22, 0.56, 0.88, 0.90);
        (f.set_lw)(cr, 1.3);
        (f.stroke)(cr);

        (f.move_to)(cr, ib.x + 2.0, ib.y + 1.5);
        (f.line_to)(cr, ib.x + ib.w - 2.0, ib.y + 1.5);
        (f.set_rgba)(cr, 0.16, 0.34, 0.54, 0.22);
        (f.set_lw)(cr, 1.0);
        (f.stroke)(cr);
    }

    // Masked password dots, authenticating spinner, or localized placeholder text
    if p.verifying {
        draw_authenticating_spinner(f, cr, ib.x + 20.0, ib.y + ib.h * 0.5, 8.5, p.auth_anim_frame);
        draw_pango_text(
            f,
            cr,
            tr(p.lang, "verifying"),
            "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans Italic 9.8",
            ib.x + 36.0,
            ib.y + 7.0,
            Some((ib.w - 44.0) as i32),
            (0.14, 0.36, 0.60, 0.95),
        );
    } else if p.password_dots_count == 0 {
        draw_pango_text(
            f,
            cr,
            tr(p.lang, "password_placeholder"),
            "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans Italic 9.8",
            ib.x + 11.0,
            ib.y + 7.0,
            Some((ib.w - 22.0) as i32),
            (0.42, 0.48, 0.56, 0.88),
        );
    } else {
        let dot_spacing = 10.5;
        let max_visible = ((ib.w - 24.0) / dot_spacing).floor().max(1.0) as usize;
        let shown = p.password_dots_count.min(max_visible);
        let pi = std::f64::consts::PI;
        let cy = ib.y + ib.h * 0.5;
        (f.set_rgba)(cr, 0.08, 0.12, 0.18, 0.96);
        for i in 0..shown {
            let cx = ib.x + 14.0 + (i as f64) * dot_spacing;
            (f.new_sub_path)(cr);
            (f.arc)(cr, cx, cy, 3.4, 0.0, 2.0 * pi);
            (f.fill)(cr);
        }
        let caret_x = (ib.x + 14.0 + (shown as f64) * dot_spacing).min(ib.x + ib.w - 8.0);
        (f.move_to)(cr, caret_x, ib.y + 7.0);
        (f.line_to)(cr, caret_x, ib.y + ib.h - 7.0);
        (f.set_rgba)(cr, 0.10, 0.24, 0.44, 0.72);
        (f.set_lw)(cr, 1.2);
        (f.stroke)(cr);
    }

    // 2. Adjacent glossy blue Win7 → unlock button (`orb-arrow-{normal,hover,pressed,disabled}.png` 38x38)
    let orb_sp = if p.verifying {
        sprites.orb_arrow_disabled.as_ref().or(sprites.orb_arrow_normal.as_ref())
    } else if p.btn_pressed {
        sprites.orb_arrow_pressed.as_ref().or(sprites.orb_arrow_normal.as_ref())
    } else if p.btn_hovered {
        sprites.orb_arrow_hover.as_ref().or(sprites.orb_arrow_normal.as_ref())
    } else {
        sprites.orb_arrow_normal.as_ref()
    };
    if let Some(sp) = orb_sp {
        let draw_sz = 36.0;
        blit_decoded_scaled(
            f,
            cr,
            sp,
            RectF {
                x: sb.x + (sb.w - draw_sz) * 0.5,
                y: sb.y + (sb.h - draw_sz) * 0.5,
                w: draw_sz,
                h: draw_sz,
            },
        );
    } else {
        if p.btn_hovered && !p.btn_pressed {
            let glow = RectF {
                x: sb.x - 2.5,
                y: sb.y - 2.5,
                w: sb.w + 5.0,
                h: sb.h + 5.0,
            };
            draw_rounded_rect(f, cr, glow, 6.0);
            (f.set_rgba)(cr, 0.56, 0.86, 1.0, 0.42);
            (f.fill)(cr);
        }

        draw_rounded_rect(f, cr, sb, 4.0);
        let btn_grad = (f.pat_linear)(sb.x, sb.y, sb.x, sb.y + sb.h);
        if p.btn_pressed {
            (f.pat_add_stop)(btn_grad, 0.0, 0.12, 0.42, 0.72, 0.96);
            (f.pat_add_stop)(btn_grad, 0.50, 0.08, 0.34, 0.64, 0.98);
            (f.pat_add_stop)(btn_grad, 1.0, 0.14, 0.48, 0.78, 0.96);
        } else if p.btn_hovered {
            (f.pat_add_stop)(btn_grad, 0.0, 0.48, 0.82, 1.0, 0.96);
            (f.pat_add_stop)(btn_grad, 0.47, 0.24, 0.64, 0.96, 0.96);
            (f.pat_add_stop)(btn_grad, 0.50, 0.12, 0.50, 0.88, 0.98);
            (f.pat_add_stop)(btn_grad, 1.0, 0.26, 0.70, 0.98, 0.96);
        } else {
            (f.pat_add_stop)(btn_grad, 0.0, 0.34, 0.72, 0.98, 0.92);
            (f.pat_add_stop)(btn_grad, 0.47, 0.17, 0.54, 0.88, 0.92);
            (f.pat_add_stop)(btn_grad, 0.50, 0.09, 0.42, 0.78, 0.96);
            (f.pat_add_stop)(btn_grad, 1.0, 0.16, 0.58, 0.92, 0.94);
        }
        (f.set_source)(cr, btn_grad);
        (f.fill_preserve)(cr);
        (f.pat_destroy)(btn_grad);

        (f.set_rgba)(cr, 0.06, 0.22, 0.46, 0.90);
        (f.set_lw)(cr, 1.1);
        (f.stroke)(cr);

        let inner_sb = RectF {
            x: sb.x + 1.2,
            y: sb.y + 1.2,
            w: sb.w - 2.4,
            h: sb.h - 2.4,
        };
        draw_rounded_rect(f, cr, inner_sb, 3.0);
        (f.set_rgba)(cr, 1.0, 1.0, 1.0, 0.52);
        (f.set_lw)(cr, 0.9);
        (f.stroke)(cr);

        let acx = sb.x + sb.w * 0.5;
        let acy = sb.y + sb.h * 0.5;
        (f.save)(cr);
        (f.set_line_cap)(cr, CAIRO_LINE_CAP_ROUND);
        (f.set_line_join)(cr, CAIRO_LINE_JOIN_ROUND);

        (f.set_rgba)(cr, 0.02, 0.12, 0.28, 0.58);
        (f.set_lw)(cr, 2.6);
        (f.move_to)(cr, acx - 7.0, acy + 1.0);
        (f.line_to)(cr, acx + 6.5, acy + 1.0);
        (f.move_to)(cr, acx + 1.5, acy - 4.5);
        (f.line_to)(cr, acx + 7.0, acy + 1.0);
        (f.line_to)(cr, acx + 1.5, acy + 6.5);
        (f.stroke)(cr);

        (f.set_rgba)(cr, 1.0, 1.0, 1.0, 0.98);
        (f.set_lw)(cr, 2.4);
        (f.move_to)(cr, acx - 7.0, acy);
        (f.line_to)(cr, acx + 6.5, acy);
        (f.move_to)(cr, acx + 1.5, acy - 5.5);
        (f.line_to)(cr, acx + 7.0, acy);
        (f.line_to)(cr, acx + 1.5, acy + 5.5);
        (f.stroke)(cr);
        (f.restore)(cr);
    }

    // 3. Caps Lock warning tooltip below password box (`glyph-warning.png` 32x32)
    if p.caps_lock_on && !p.verifying {
        let caps_y = if p.error_msg.is_some() {
            layout.error_y + 40.0
        } else {
            layout.error_y
        };
        let msg = tr(p.lang, "caps_lock_on");
        let font = "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 9.2";
        let (tw, th) = measure_pango_text(f, cr, msg, font);
        let tip_w = ((tw as f64) + 46.0).clamp(160.0, 360.0);
        let tip_h = ((th as f64) + 14.0).max(30.0);
        let tr_rect = RectF {
            x: layout.cx - tip_w * 0.5,
            y: caps_y,
            w: tip_w,
            h: tip_h,
        };
        draw_rounded_rect(f, cr, tr_rect, 5.0);
        (f.set_rgba)(cr, 0.98, 0.97, 0.90, 0.94);
        (f.fill_preserve)(cr);
        (f.set_rgba)(cr, 0.62, 0.54, 0.24, 0.88);
        (f.set_lw)(cr, 1.0);
        (f.stroke)(cr);
        if let Some(ref warn_sp) = sprites.glyph_warning {
            blit_decoded_scaled(
                f,
                cr,
                warn_sp,
                RectF {
                    x: tr_rect.x + 8.0,
                    y: tr_rect.y + (tr_rect.h - 20.0) * 0.5,
                    w: 20.0,
                    h: 20.0,
                },
            );
        } else {
            (f.new_sub_path)(cr);
            (f.arc)(cr, tr_rect.x + 18.0, tr_rect.y + tr_rect.h * 0.5, 7.5, 0.0, 2.0 * std::f64::consts::PI);
            (f.set_rgba)(cr, 0.92, 0.68, 0.10, 0.96);
            (f.fill)(cr);
            draw_pango_text(f, cr, "!", "Segoe UI, Sans Bold 9", tr_rect.x + 15.8, tr_rect.y + (tr_rect.h - 14.0) * 0.5, None, (0.12, 0.10, 0.04, 0.98));
        }
        draw_pango_text(
            f,
            cr,
            msg,
            font,
            tr_rect.x + 34.0,
            tr_rect.y + (tr_rect.h - (th as f64)) * 0.5,
            Some((tip_w - 42.0) as i32),
            (0.14, 0.14, 0.16, 0.98),
        );
    }
}

unsafe fn draw_error_pill(f: &LockGfxLibs, cr: *mut c_void, layout: &LockLayout, msg: &str) {
    let font = "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 9.6";
    let (tw, th) = measure_pango_text(f, cr, msg, font);
    let pill_w = ((tw as f64) + 44.0).clamp(180.0, 520.0);
    let pill_h = ((th as f64) + 14.0).max(30.0);
    let pr = RectF {
        x: layout.cx - pill_w * 0.5,
        y: layout.error_y,
        w: pill_w,
        h: pill_h,
    };

    draw_rounded_rect(f, cr, pr, 6.0);
    (f.set_rgba)(cr, 0.08, 0.14, 0.24, 0.68);
    (f.fill_preserve)(cr);
    (f.set_rgba)(cr, 0.98, 0.68, 0.54, 0.78);
    (f.set_lw)(cr, 1.1);
    (f.stroke)(cr);

    // Small glossy crimson/amber warning icon circle
    let icx = pr.x + 16.0;
    let icy = pr.y + pr.h * 0.5;
    (f.new_sub_path)(cr);
    (f.arc)(cr, icx, icy, 7.5, 0.0, 2.0 * std::f64::consts::PI);
    (f.set_rgba)(cr, 0.86, 0.24, 0.18, 0.96);
    (f.fill)(cr);

    draw_pango_text(
        f,
        cr,
        "!",
        "Segoe UI, Sans Bold 9",
        icx - 2.3,
        icy - 7.5,
        None,
        (1.0, 1.0, 1.0, 0.98),
    );
    draw_pango_text(
        f,
        cr,
        msg,
        font,
        pr.x + 30.0,
        pr.y + (pr.h - (th as f64)) * 0.5,
        Some((pill_w - 38.0) as i32),
        (1.0, 0.96, 0.94, 0.98),
    );
}

unsafe fn draw_bottom_branding(
    f: &LockGfxLibs,
    cr: *mut c_void,
    wf: f64,
    hf: f64,
    lang: LockLang,
    brand: Option<&DecodedImage>,
) {
    if let Some(img) = brand {
        let bx = (wf - img.width as f64) * 0.5;
        let by = (hf - img.height as f64 - 28.0).max(hf * 0.72);
        blit_decoded_image(f, cr, img, bx, by);
        return;
    }

    let watermark = tr(lang, "brand_watermark");
    let font = "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 13";
    let (tw, _th) = measure_pango_text(f, cr, watermark, font);
    let y = (hf - 52.0).max(hf * 0.78);

    // Subtle 4-pane luminous Aero7 glass emblem left of watermark
    let gx = wf * 0.5 - (tw as f64) * 0.5 - 28.0;
    let gy = y + 3.0;
    let panes = [
        (0.0, 0.0, (0.94, 0.34, 0.20, 0.88)),
        (10.0, 0.0, (0.48, 0.82, 0.22, 0.88)),
        (0.0, 10.0, (0.20, 0.66, 0.96, 0.90)),
        (10.0, 10.0, (0.98, 0.76, 0.16, 0.90)),
    ];
    for (ox, oy, col) in panes {
        let pr = RectF {
            x: gx + ox,
            y: gy + oy,
            w: 8.0,
            h: 8.0,
        };
        draw_rounded_rect(f, cr, pr, 1.5);
        (f.set_rgba)(cr, col.0, col.1, col.2, col.3);
        (f.fill)(cr);
    }

    draw_centered_shadowed_text(f, cr, watermark, font, wf * 0.5 + 10.0, y, (0.94, 0.98, 1.0, 0.92));
}

unsafe fn draw_bottom_left_ease_button(
    f: &LockGfxLibs,
    cr: *mut c_void,
    layout: &LockLayout,
    p: &RenderParams<'_>,
    sprites: &LogonSprites,
) {
    let eb = layout.ease_btn;
    let btn_sp = if p.ease_open {
        sprites.btn_glass_pressed.as_ref().or(sprites.btn_glass_normal.as_ref())
    } else if p.ease_hovered {
        sprites.btn_glass_hover.as_ref().or(sprites.btn_glass_normal.as_ref())
    } else {
        sprites.btn_glass_normal.as_ref()
    };
    if let Some(sp) = btn_sp {
        blit_decoded_nine_slice(f, cr, sp, eb, [6, 6, 6, 6]);
    } else {
        draw_rounded_rect(f, cr, eb, 5.0);
        (f.set_rgba)(cr, 0.16, 0.36, 0.58, if p.ease_hovered || p.ease_open { 0.68 } else { 0.44 });
        (f.fill_preserve)(cr);
        (f.set_rgba)(cr, 0.90, 0.97, 1.0, 0.66);
        (f.set_lw)(cr, 1.1);
        (f.stroke)(cr);
    }

    if let Some(ref g) = sprites.glyph_a11y {
        let sz = 22.0;
        blit_decoded_scaled(
            f,
            cr,
            g,
            RectF {
                x: eb.x + (eb.w - sz) * 0.5,
                y: eb.y + (eb.h - sz) * 0.5,
                w: sz,
                h: sz,
            },
        );
    } else {
        let ax = eb.x + eb.w * 0.5;
        let ay = eb.y + eb.h * 0.5;
        let pi = std::f64::consts::PI;
        (f.new_sub_path)(cr);
        (f.arc)(cr, ax, ay, 8.5, 0.0, 2.0 * pi);
        (f.set_rgba)(cr, 0.88, 0.96, 1.0, 0.22);
        (f.fill_preserve)(cr);
        (f.set_rgba)(cr, 0.94, 0.98, 1.0, 0.78);
        (f.set_lw)(cr, 1.1);
        (f.stroke)(cr);
        (f.new_sub_path)(cr);
        (f.arc)(cr, ax, ay - 3.2, 1.8, 0.0, 2.0 * pi);
        (f.set_rgba)(cr, 0.98, 0.99, 1.0, 0.95);
        (f.fill)(cr);
        (f.move_to)(cr, ax - 3.5, ay + 0.5);
        (f.line_to)(cr, ax + 3.5, ay + 0.5);
        (f.move_to)(cr, ax, ay + 0.5);
        (f.line_to)(cr, ax, ay + 5.0);
        (f.set_lw)(cr, 1.3);
        (f.stroke)(cr);
    }
}

unsafe fn draw_bottom_right_badge(
    f: &LockGfxLibs,
    cr: *mut c_void,
    layout: &LockLayout,
    p: &RenderParams<'_>,
    sprites: &LogonSprites,
) {
    // 1. Compact live clock glass pill left of the crimson split Power button
    let cb = layout.clock_badge;
    draw_rounded_rect(f, cr, cb, 7.0);
    let bg = (f.pat_linear)(cb.x, cb.y, cb.x, cb.y + cb.h);
    (f.pat_add_stop)(bg, 0.0, 0.22, 0.44, 0.68, 0.42);
    (f.pat_add_stop)(bg, 0.48, 0.10, 0.24, 0.44, 0.38);
    (f.pat_add_stop)(bg, 1.0, 0.08, 0.22, 0.42, 0.48);
    (f.set_source)(cr, bg);
    (f.fill_preserve)(cr);
    (f.pat_destroy)(bg);

    (f.set_rgba)(cr, 0.88, 0.96, 1.0, 0.40);
    (f.set_lw)(cr, 1.0);
    (f.stroke)(cr);

    let tx = cb.x + 14.0;
    draw_pango_text(
        f,
        cr,
        p.clock_time,
        "Segoe UI, Sans Bold 11.5",
        tx + 1.0,
        cb.y + 6.5,
        Some(104),
        (0.0, 0.03, 0.09, 0.72),
    );
    draw_pango_text(
        f,
        cr,
        p.clock_time,
        "Segoe UI, Sans Bold 11.5",
        tx,
        cb.y + 5.5,
        Some(104),
        (0.98, 0.99, 1.0, 0.98),
    );
    draw_pango_text(
        f,
        cr,
        p.clock_date,
        "Segoe UI, Sans 8.5",
        tx + 1.0,
        cb.y + 26.5,
        Some(104),
        (0.0, 0.03, 0.09, 0.70),
    );
    draw_pango_text(
        f,
        cr,
        p.clock_date,
        "Segoe UI, Sans 8.5",
        tx,
        cb.y + 25.5,
        Some(104),
        (0.90, 0.96, 1.0, 0.94),
    );

    // 2. Authentic Win7 bottom-right crimson split Power button (`power-main-*.png` + `power-arrow-*.png` + `glyph-power.png`)
    let pm = layout.power_main_btn;
    let pa = layout.power_arrow_btn;
    let main_sp = if p.power_hovered {
        sprites.power_main_hover.as_ref().or(sprites.power_main_normal.as_ref())
    } else {
        sprites.power_main_normal.as_ref()
    };
    let arrow_sp = if p.power_hovered {
        sprites.power_arrow_hover.as_ref().or(sprites.power_arrow_normal.as_ref())
    } else {
        sprites.power_arrow_normal.as_ref()
    };

    if let Some(sp) = main_sp {
        blit_decoded_nine_slice(f, cr, sp, pm, [5, 5, 6, 6]);
    } else {
        draw_rounded_rect(f, cr, pm, 4.0);
        (f.set_rgba)(cr, 0.80, 0.18, 0.14, if p.power_hovered { 0.94 } else { 0.82 });
        (f.fill_preserve)(cr);
        (f.set_rgba)(cr, 1.0, 0.86, 0.84, 0.72);
        (f.set_lw)(cr, 1.0);
        (f.stroke)(cr);
    }
    if let Some(sp) = arrow_sp {
        blit_decoded_nine_slice(f, cr, sp, pa, [4, 4, 6, 6]);
    } else {
        draw_rounded_rect(f, cr, pa, 4.0);
        (f.set_rgba)(cr, 0.72, 0.15, 0.12, if p.power_hovered { 0.94 } else { 0.82 });
        (f.fill_preserve)(cr);
        (f.set_rgba)(cr, 1.0, 0.86, 0.84, 0.72);
        (f.set_lw)(cr, 1.0);
        (f.stroke)(cr);
    }

    if let Some(ref g) = sprites.glyph_power {
        let sz = 20.0;
        blit_decoded_scaled(
            f,
            cr,
            g,
            RectF {
                x: pm.x + (pm.w - sz) * 0.5,
                y: pm.y + (pm.h - sz) * 0.5,
                w: sz,
                h: sz,
            },
        );
    } else {
        let px = pm.x + pm.w * 0.5;
        let py = pm.y + pm.h * 0.5;
        let pi = std::f64::consts::PI;
        (f.new_sub_path)(cr);
        (f.arc)(cr, px, py + 0.5, 5.2, -0.2 * pi, 1.2 * pi);
        (f.set_rgba)(cr, 1.0, 1.0, 1.0, 0.96);
        (f.set_lw)(cr, 1.6);
        (f.stroke)(cr);
        (f.move_to)(cr, px, py - 6.0);
        (f.line_to)(cr, px, py - 0.5);
        (f.stroke)(cr);
    }
    // Upward chevron inside power split arrow
    let ax = pa.x + pa.w * 0.5;
    let ay = pa.y + pa.h * 0.5;
    (f.set_rgba)(cr, 1.0, 1.0, 1.0, 0.94);
    (f.set_lw)(cr, 1.5);
    (f.move_to)(cr, ax - 3.5, ay + 1.5);
    (f.line_to)(cr, ax, ay - 2.0);
    (f.line_to)(cr, ax + 3.5, ay + 1.5);
    (f.stroke)(cr);
}

fn render_lock_surface_pixels(assets: &mut LockAssets, p: &RenderParams<'_>) -> Vec<u8> {
    let w = p.width.max(320);
    let h = p.height.max(240);

    if let Some(f) = lock_gfx_libs() {
        assets.ensure_background(w, h);
        let bg_opt = assets.cached_background(w, h);
        let layout = LockLayout::for_size(w, h);

        unsafe {
            let surf = (f.surf_create)(CAIRO_FORMAT_ARGB32, w, h);
            if !surf.is_null() {
                let cr = (f.cr_new)(surf);
                if !cr.is_null() {
                    let wf = w as f64;
                    let hf = h as f64;

                    // 1. Background image (fast row memcpy if cached) or rich Win7 radial aurora
                    let mut drew_bg = false;
                    if let Some(bg) = bg_opt {
                        let dst_ptr = (f.get_data)(surf);
                        let dst_stride = (f.get_stride)(surf) as usize;
                        let row_bytes = (w as usize) * 4;
                        if bg.width == w
                            && bg.height == h
                            && !dst_ptr.is_null()
                            && dst_stride >= row_bytes
                            && bg.bgra.len() >= row_bytes * (h as usize)
                        {
                            for y in 0..(h as usize) {
                                let src = &bg.bgra[y * row_bytes..(y + 1) * row_bytes];
                                let dst = std::slice::from_raw_parts_mut(
                                    dst_ptr.add(y * dst_stride),
                                    row_bytes,
                                );
                                dst.copy_from_slice(src);
                            }
                            (f.surf_mark_dirty)(surf);
                            drew_bg = true;
                        }
                    }
                    if !drew_bg {
                        draw_fallback_logon_gradient(f, cr, wf, hf);
                    }

                    // 2. Win7 132x132 Double-Crystal Glass Avatar Frame (`avatar-frame-125.png`)
                    draw_avatar_frame(f, cr, &layout, assets.avatar.as_ref(), &assets.sprites);

                    // 3. Bold White Display Name + Localized "Locked" Subtitle
                    draw_centered_shadowed_text(
                        f,
                        cr,
                        p.display_name,
                        "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans Bold 16",
                        layout.cx,
                        layout.name_y,
                        (1.0, 1.0, 1.0, 0.99),
                    );
                    draw_centered_shadowed_text(
                        f,
                        cr,
                        tr(p.lang, "locked"),
                        "Segoe UI, Microsoft YaHei, Noto Sans CJK SC, Sans 10.5",
                        layout.cx,
                        layout.subtitle_y,
                        (0.90, 0.96, 1.0, 0.94),
                    );

                    // 4. Win7 Password Box (268x32) + Glossy Blue → Submit Button (34x32) + Caps Lock Tooltip
                    draw_password_row(f, cr, &layout, p, &assets.sprites);

                    // 5. Optional Error Message Pill on Auth Failure
                    if let Some(err) = p.error_msg {
                        draw_error_pill(f, cr, &layout, err);
                    }

                    // 6. Bottom-Left Win7 Ease of Access Glass Button (`btn-glass-*.png` + `glyph-a11y.png`)
                    draw_bottom_left_ease_button(f, cr, &layout, p, &assets.sprites);

                    // 7. Bottom-Center Win7 Brand Logo or Watermark
                    draw_bottom_branding(f, cr, wf, hf, p.lang, assets.brand.as_ref());

                    // 8. Bottom-Right Live Clock + Crimson Split Power Button (`power-main/arrow-*.png` + `glyph-power.png`)
                    draw_bottom_right_badge(f, cr, &layout, p, &assets.sprites);

                    // 8. LOG2-11: Interactive Win7 Ease of Access Modal Dialog
                    if p.ease_open {
                        let mw = 408.0;
                        let mh = 286.0;
                        let mx = (wf - mw) * 0.5;
                        let my = (hf - mh) * 0.5;
                        let mbox = RectF { x: mx, y: my, w: mw, h: mh };
                        // Dim backdrop scrim
                        (f.set_rgba)(cr, 0.0, 0.04, 0.12, 0.42);
                        (f.paint)(cr);
                        // Classic Win7 Aero modal frame
                        draw_rounded_rect(f, cr, mbox, 7.0);
                        (f.set_rgba)(cr, 0.95, 0.97, 0.99, 0.98);
                        (f.fill_preserve)(cr);
                        (f.set_rgba)(cr, 0.24, 0.46, 0.72, 0.95);
                        (f.set_lw)(cr, 1.4);
                        (f.stroke)(cr);
                        let title = match p.lang {
                            LockLang::ZhCn => "轻松访问",
                            LockLang::ZhTw => "輕鬆存取",
                            LockLang::Ja => "コンピューターの簡単操作",
                            LockLang::Ko => "접근성",
                            LockLang::En => "Ease of Access",
                        };
                        draw_pango_text(f, cr, title, "Segoe UI, Microsoft YaHei, Sans Bold 10.5", mx + 18.0, my + 14.0, Some(360), (0.06, 0.20, 0.42, 0.98));
                        let opts: [&str; 4] = match p.lang {
                            LockLang::ZhCn => ["讲述人 (大声朗读屏幕文本)", "高对比度 (增强文字与边框对比)", "放大镜 (放大屏幕文本与控件)", "屏幕键盘 (使用鼠标键入密码)"],
                            LockLang::ZhTw => ["朗讀程式", "高對比", "放大鏡", "螢幕小鍵盤"],
                            LockLang::Ja => ["ナレーター", "ハイ コントラスト", "拡大鏡", "スクリーン キーボード"],
                            LockLang::Ko => ["내레이터", "고대비", "돋보기", "화상 키보드"],
                            LockLang::En => ["Narrator (Read text on screen aloud)", "High Contrast (Increase visual contrast)", "Magnifier (Make items on screen larger)", "On-Screen Keyboard (Type without keyboard)"],
                        };
                        for (i, lbl) in opts.iter().enumerate() {
                            let ry = my + 56.0 + (i as f64) * 40.0;
                            let cb = RectF { x: mx + 22.0, y: ry + 4.0, w: 16.0, h: 16.0 };
                            draw_rounded_rect(f, cr, cb, 2.0);
                            (f.set_rgba)(cr, 1.0, 1.0, 1.0, 1.0);
                            (f.fill_preserve)(cr);
                            (f.set_rgba)(cr, 0.30, 0.48, 0.68, 0.96);
                            (f.set_lw)(cr, 1.1);
                            (f.stroke)(cr);
                            if p.ease_flags[i] {
                                (f.set_rgba)(cr, 0.08, 0.44, 0.82, 0.98);
                                (f.set_lw)(cr, 2.0);
                                (f.move_to)(cr, cb.x + 3.0, cb.y + 8.0);
                                (f.line_to)(cr, cb.x + 6.5, cb.y + 12.0);
                                (f.line_to)(cr, cb.x + 13.0, cb.y + 4.0);
                                (f.stroke)(cr);
                            }
                            draw_pango_text(f, cr, lbl, "Segoe UI, Microsoft YaHei, Sans 9.2", mx + 46.0, ry + 3.0, Some(340), (0.08, 0.14, 0.22, 0.98));
                        }
                        // OK / Cancel classic Win7 buttons
                        let ok_rect = RectF { x: mx + mw - 186.0, y: my + mh - 44.0, w: 78.0, h: 28.0 };
                        let can_rect = RectF { x: mx + mw - 98.0, y: my + mh - 44.0, w: 78.0, h: 28.0 };
                        for (btn_r, lbl) in [(ok_rect, "OK"), (can_rect, "Cancel")] {
                            draw_rounded_rect(f, cr, btn_r, 3.0);
                            (f.set_rgba)(cr, 0.90, 0.94, 0.98, 0.98);
                            (f.fill_preserve)(cr);
                            (f.set_rgba)(cr, 0.44, 0.56, 0.70, 0.96);
                            (f.set_lw)(cr, 1.0);
                            (f.stroke)(cr);
                            draw_pango_text(f, cr, lbl, "Segoe UI, Sans 9.0", btn_r.x + 20.0, btn_r.y + 5.0, Some(50), (0.08, 0.12, 0.18, 0.98));
                        }
                    }

                    (f.surf_flush)(surf);
                    let data_ptr = (f.get_data)(surf);
                    let stride = (f.get_stride)(surf) as usize;
                    let row_bytes = (w as usize) * 4;
                    let mut out = vec![0u8; row_bytes * (h as usize)];
                    if !data_ptr.is_null() && stride >= row_bytes {
                        for y in 0..(h as usize) {
                            let src = std::slice::from_raw_parts(data_ptr.add(y * stride), row_bytes);
                            out[y * row_bytes..(y + 1) * row_bytes].copy_from_slice(src);
                        }
                    }
                    (f.cr_destroy)(cr);
                    (f.surf_destroy)(surf);
                    return out;
                }
                (f.surf_destroy)(surf);
            }
        }
    }

    // Pure-Rust cerulean radial gradient fallback if libcairo is unavailable
    let mut out = vec![0u8; (w as usize) * (h as usize) * 4];
    let cx = w as f64 * 0.5;
    let cy = h as f64 * 0.44;
    let max_d = (cx * cx + cy * cy).sqrt().max(1.0);
    for y in 0..(h as usize) {
        for x in 0..(w as usize) {
            let dx = x as f64 - cx;
            let dy = y as f64 - cy;
            let t = (1.0 - (dx * dx + dy * dy).sqrt() / max_d).clamp(0.0, 1.0);
            let b = (72.0 + t * 145.0) as u8;
            let g = (38.0 + t * 120.0) as u8;
            let r = (10.0 + t * 44.0) as u8;
            let idx = (y * (w as usize) + x) * 4;
            out[idx] = b;
            out[idx + 1] = g;
            out[idx + 2] = r;
            out[idx + 3] = 255;
        }
    }
    out
}

// ============================================================================
// Wayland `ext-session-lock-v1` Client Application State
// ============================================================================

/// Allocate a persistent anonymous SHM backing file via `memfd_create(MFD_CLOEXEC)`
/// (falling back to an immediately-unlinked `/tmp` file if `memfd_create` is unavailable).
fn create_shm_backing_file(total_bytes: usize, seq: u64) -> Option<File> {
    if total_bytes == 0 {
        return None;
    }
    let cname = CString::new("aero7-dwm-lock-shm").ok()?;
    let fd = unsafe { memfd_create(cname.as_ptr(), MFD_CLOEXEC) };
    let file = if fd >= 0 {
        unsafe { File::from_raw_fd(fd) }
    } else {
        let ts = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_nanos())
            .unwrap_or(0);
        let path = format!(
            "/tmp/aero7_dwm_lock_shm_{}_{}_{}",
            std::process::id(),
            ts,
            seq
        );
        let f = File::options()
            .read(true)
            .write(true)
            .create(true)
            .truncate(true)
            .open(&path)
            .ok()?;
        let _ = std::fs::remove_file(&path);
        f
    };
    if file.set_len(total_bytes as u64).is_err() {
        return None;
    }
    Some(file)
}

/// Choose an idle double-buffer slot index (`0` or `1`) without blocking on the compositor.
fn pick_free_shm_slot(busy: [bool; 2], next_idx: usize) -> usize {
    let preferred = next_idx % 2;
    if !busy[preferred] {
        preferred
    } else if !busy[1 - preferred] {
        1 - preferred
    } else {
        preferred
    }
}

/// Pure outcome mapper for async PAM verification results (unit-tested independently of libpam).
fn apply_auth_outcome(lang: LockLang, outcome: PamAuthOutcome) -> (bool, Option<String>) {
    match outcome {
        PamAuthOutcome::Authenticated => (true, None),
        PamAuthOutcome::Denied => (false, Some(tr(lang, "auth_failed").to_string())),
        PamAuthOutcome::Unavailable => (false, Some(tr(lang, "pam_unavailable").to_string())),
    }
}

/// Persistent double-buffered Wayland SHM pool allocated ONCE per output resolution
/// (eliminates per-keystroke 14.7 MiB `/tmp` file churn!).
struct ShmDoubleBuffer {
    width: i32,
    height: i32,
    frame_bytes: usize,
    file: File,
    pool: wl_shm_pool::WlShmPool,
    buffers: [wl_buffer::WlBuffer; 2],
    busy: [bool; 2],
    next_idx: usize,
}

impl ShmDoubleBuffer {
    fn create(
        shm: &wl_shm::WlShm,
        qh: &QueueHandle<LockApp>,
        surface_idx: usize,
        width: i32,
        height: i32,
        seq: u64,
    ) -> Option<Self> {
        let frame_bytes = (width.max(1) as usize)
            .checked_mul(height.max(1) as usize)?
            .checked_mul(4)?;
        let total_bytes = frame_bytes.checked_mul(2)?;
        let total_i32 = i32::try_from(total_bytes).ok()?;
        let frame_i32 = i32::try_from(frame_bytes).ok()?;
        let file = create_shm_backing_file(total_bytes, seq)?;
        let pool = shm.create_pool(file.as_fd(), total_i32, qh, ());
        let b0 = pool.create_buffer(
            0,
            width,
            height,
            width * 4,
            wl_shm::Format::Argb8888,
            qh,
            (surface_idx, 0),
        );
        let b1 = pool.create_buffer(
            frame_i32,
            width,
            height,
            width * 4,
            wl_shm::Format::Argb8888,
            qh,
            (surface_idx, 1),
        );
        Some(Self {
            width,
            height,
            frame_bytes,
            file,
            pool,
            buffers: [b0, b1],
            busy: [false, false],
            next_idx: 0,
        })
    }

    fn destroy(self) {
        self.buffers[0].destroy();
        self.buffers[1].destroy();
        self.pool.destroy();
    }
}

struct LockSurfaceSlot {
    wl_surface: wl_surface::WlSurface,
    lock_surface: ext_session_lock_surface_v1::ExtSessionLockSurfaceV1,
    width: i32,
    height: i32,
    configured: bool,
    shm_ring: Option<ShmDoubleBuffer>,
}

struct LockApp {
    lang: LockLang,
    user: UserIdentity,
    assets: LockAssets,

    compositor: Option<wl_compositor::WlCompositor>,
    shm: Option<wl_shm::WlShm>,
    seat: Option<wl_seat::WlSeat>,
    keyboard: Option<wl_keyboard::WlKeyboard>,
    pointer: Option<wl_pointer::WlPointer>,
    lock_mgr: Option<ext_session_lock_manager_v1::ExtSessionLockManagerV1>,
    session_lock: Option<ext_session_lock_v1::ExtSessionLockV1>,
    outputs: Vec<wl_output::WlOutput>,
    surfaces: Vec<LockSurfaceSlot>,

    locked: bool,
    finished: bool,
    unlock_requested: bool,
    needs_redraw: bool,
    locked_at: Option<Instant>,
    first_frame_at: Option<Instant>,
    last_clock_minute: u64,

    // Input & async PAM auth state
    password: PasswordBuffer,
    left_shift: bool,
    right_shift: bool,
    mods_depressed: u32,
    mods_locked: u32,
    pointer_surface_idx: Option<usize>,
    pointer_x: f64,
    pointer_y: f64,
    btn_hovered: bool,
    btn_pressed: bool,
    ease_hovered: bool,
    power_hovered: bool,
    ease_open: bool,
    ease_flags: [bool; 4],
    verifying: bool,
    auth_rx: Option<Receiver<PamAuthOutcome>>,
    auth_anim_frame: u32,
    last_auth_tick: Option<Instant>,
    error_msg: Option<String>,
    shm_seq: u64,
}

impl LockApp {
    fn new(lang: LockLang) -> Self {
        let user = resolve_current_user();
        let assets = LockAssets::new(user.home_dir.clone(), lang);
        Self {
            lang,
            user,
            assets,
            compositor: None,
            shm: None,
            seat: None,
            keyboard: None,
            pointer: None,
            lock_mgr: None,
            session_lock: None,
            outputs: Vec::new(),
            surfaces: Vec::new(),
            locked: false,
            finished: false,
            unlock_requested: false,
            needs_redraw: false,
            locked_at: None,
            first_frame_at: None,
            last_clock_minute: current_clock_minute(),
            password: PasswordBuffer::new(),
            left_shift: false,
            right_shift: false,
            mods_depressed: 0,
            mods_locked: 0,
            pointer_surface_idx: None,
            pointer_x: 0.0,
            pointer_y: 0.0,
            btn_hovered: false,
            btn_pressed: false,
            ease_hovered: false,
            power_hovered: false,
            ease_open: false,
            ease_flags: [false; 4],
            verifying: false,
            auth_rx: None,
            auth_anim_frame: 0,
            last_auth_tick: None,
            error_msg: None,
            shm_seq: 0,
        }
    }

    fn create_lock_surface_for_output(
        &mut self,
        output: &wl_output::WlOutput,
        qh: &QueueHandle<Self>,
    ) {
        let (Some(compositor), Some(session_lock)) =
            (self.compositor.as_ref(), self.session_lock.as_ref())
        else {
            return;
        };
        let idx = self.surfaces.len();
        let wl_surface = compositor.create_surface(qh, ());
        let lock_surface = session_lock.get_lock_surface(&wl_surface, output, qh, idx);
        self.surfaces.push(LockSurfaceSlot {
            wl_surface,
            lock_surface,
            width: 0,
            height: 0,
            configured: false,
            shm_ring: None,
        });
    }

    fn create_all_lock_surfaces(&mut self, qh: &QueueHandle<Self>) {
        if !self.surfaces.is_empty() {
            return;
        }
        let outputs = self.outputs.clone();
        for output in &outputs {
            self.create_lock_surface_for_output(output, qh);
        }
    }

    fn redraw_surface_at(&mut self, idx: usize, qh: &QueueHandle<Self>) {
        let Some(shm) = self.shm.clone() else {
            return;
        };
        let Some((w, h, wl_surface)) = self.surfaces.get(idx).and_then(|s| {
            if s.configured && s.width > 0 && s.height > 0 {
                Some((s.width, s.height, s.wl_surface.clone()))
            } else {
                None
            }
        }) else {
            return;
        };

        let (clock_time, clock_date, minute_key) = format_clock_lines();
        self.last_clock_minute = minute_key;

        let on_this_surface = self.pointer_surface_idx == Some(idx);
        let hovered = self.btn_hovered && on_this_surface;
        let pressed = self.btn_pressed && hovered;
        let caps_on = (self.mods_locked & 0x2) != 0;
        let params = RenderParams {
            width: w,
            height: h,
            lang: self.lang,
            display_name: &self.user.display_name,
            password_dots_count: self.password.len_chars(),
            btn_hovered: hovered,
            btn_pressed: pressed,
            ease_hovered: self.ease_hovered && on_this_surface,
            power_hovered: self.power_hovered && on_this_surface,
            caps_lock_on: caps_on,
            verifying: self.verifying,
            auth_anim_frame: self.auth_anim_frame,
            error_msg: self.error_msg.as_deref(),
            clock_time: &clock_time,
            clock_date: &clock_date,
            ease_open: self.ease_open,
            ease_flags: self.ease_flags,
        };
        let pixels = render_lock_surface_pixels(&mut self.assets, &params);

        let needs_alloc = self
            .surfaces
            .get(idx)
            .and_then(|s| s.shm_ring.as_ref())
            .map(|ring| ring.width != w || ring.height != h)
            .unwrap_or(true);
        if needs_alloc {
            self.shm_seq = self.shm_seq.wrapping_add(1);
            let seq = self.shm_seq;
            if let Some(slot) = self.surfaces.get_mut(idx) {
                if let Some(old) = slot.shm_ring.take() {
                    old.destroy();
                }
                slot.shm_ring = ShmDoubleBuffer::create(&shm, qh, idx, w, h, seq);
            }
        }

        if let Some(ring) = self.surfaces.get_mut(idx).and_then(|s| s.shm_ring.as_mut()) {
            let buf_idx = pick_free_shm_slot(ring.busy, ring.next_idx);
            let offset = (buf_idx * ring.frame_bytes) as u64;
            if ring.file.seek(SeekFrom::Start(offset)).is_err()
                || ring.file.write_all(&pixels).is_err()
            {
                return;
            }
            ring.busy[buf_idx] = true;
            ring.next_idx = 1 - buf_idx;
            wl_surface.attach(Some(&ring.buffers[buf_idx]), 0, 0);
            wl_surface.damage_buffer(0, 0, w, h);
            wl_surface.commit();
        }
        if self.first_frame_at.is_none() {
            self.first_frame_at = Some(Instant::now());
        }
    }

    fn redraw_all(&mut self, qh: &QueueHandle<Self>) {
        self.needs_redraw = false;
        let count = self.surfaces.len();
        for idx in 0..count {
            self.redraw_surface_at(idx, qh);
        }
    }

    fn update_pointer_hover(&mut self) {
        let (next_btn, next_ease, next_power) = self
            .pointer_surface_idx
            .and_then(|idx| self.surfaces.get(idx))
            .map(|slot| {
                if !slot.configured {
                    return (false, false, false);
                }
                let layout = LockLayout::for_size(slot.width, slot.height);
                (
                    layout.submit_btn_contains(self.pointer_x, self.pointer_y),
                    layout.ease_btn_contains(self.pointer_x, self.pointer_y),
                    layout.power_btn_contains(self.pointer_x, self.pointer_y),
                )
            })
            .unwrap_or((false, false, false));
        if next_btn != self.btn_hovered
            || next_ease != self.ease_hovered
            || next_power != self.power_hovered
        {
            self.btn_hovered = next_btn;
            self.ease_hovered = next_ease;
            self.power_hovered = next_power;
            self.needs_redraw = true;
        }
    }

    /// Launch Linux-PAM verification on an async worker thread so the lock screen UI stays
    /// responsive with a smooth spinning Win7 authenticating ring (zero main-thread stall!).
    fn submit_password(&mut self, _conn: &Connection, qh: &QueueHandle<Self>) {
        if self.verifying || self.unlock_requested {
            return;
        }
        let mut pw_copy = PasswordBuffer::new();
        for ch in self.password.as_str().chars() {
            pw_copy.push_char(ch);
        }
        self.password.zeroize();

        let login = self.user.login_name.clone();
        let (tx, rx) = mpsc::channel::<PamAuthOutcome>();
        let spawned = std::thread::Builder::new()
            .name("aero7-lock-pam".into())
            .spawn(move || {
                let outcome = pam_authenticate_user(&login, pw_copy.as_str());
                pw_copy.zeroize();
                let _ = tx.send(outcome);
            });
        if spawned.is_err() {
            self.error_msg = Some(tr(self.lang, "pam_unavailable").to_string());
            self.needs_redraw = true;
            return;
        }
        self.verifying = true;
        self.auth_rx = Some(rx);
        self.auth_anim_frame = 0;
        self.last_auth_tick = Some(Instant::now());
        self.error_msg = None;
        self.redraw_all(qh);
    }

    /// Poll the async PAM worker channel and advance the 20fps authenticating spinner ring.
    fn poll_auth_result(&mut self) {
        let Some(ref rx) = self.auth_rx else {
            return;
        };
        match rx.try_recv() {
            Ok(outcome) => {
                self.auth_rx = None;
                self.verifying = false;
                self.last_auth_tick = None;
                let (unlocked, err) = apply_auth_outcome(self.lang, outcome);
                if unlocked {
                    self.unlock_requested = true;
                } else {
                    self.error_msg = err;
                    self.needs_redraw = true;
                }
            }
            Err(TryRecvError::Disconnected) => {
                self.auth_rx = None;
                self.verifying = false;
                self.last_auth_tick = None;
                self.error_msg = Some(tr(self.lang, "pam_unavailable").to_string());
                self.needs_redraw = true;
            }
            Err(TryRecvError::Empty) => {
                let due = self
                    .last_auth_tick
                    .map(|t| t.elapsed() >= Duration::from_millis(50))
                    .unwrap_or(true);
                if due {
                    self.auth_anim_frame = self.auth_anim_frame.wrapping_add(1);
                    self.last_auth_tick = Some(Instant::now());
                    self.needs_redraw = true;
                }
            }
        }
    }
}

// ============================================================================
// Wayland Protocol Dispatch Implementations
// ============================================================================

impl Dispatch<wl_registry::WlRegistry, ()> for LockApp {
    fn event(
        state: &mut Self,
        registry: &wl_registry::WlRegistry,
        event: wl_registry::Event,
        _: &(),
        _: &Connection,
        qh: &QueueHandle<Self>,
    ) {
        if let wl_registry::Event::Global {
            name,
            interface,
            version,
        } = event
        {
            match interface.as_str() {
                "wl_compositor" => {
                    state.compositor = Some(registry.bind(name, version.min(5), qh, ()));
                }
                "wl_shm" => {
                    state.shm = Some(registry.bind(name, 1, qh, ()));
                }
                "wl_seat" => {
                    if state.seat.is_none() {
                        state.seat = Some(registry.bind(name, version.min(7), qh, ()));
                    }
                }
                "wl_output" => {
                    let output: wl_output::WlOutput = registry.bind(name, version.min(4), qh, ());
                    state.outputs.push(output.clone());
                    if state.locked {
                        state.create_lock_surface_for_output(&output, qh);
                    }
                }
                "ext_session_lock_manager_v1" => {
                    state.lock_mgr = Some(registry.bind(name, 1, qh, ()));
                }
                _ => {}
            }
        }
    }
}

impl Dispatch<wl_compositor::WlCompositor, ()> for LockApp {
    fn event(
        _: &mut Self,
        _: &wl_compositor::WlCompositor,
        _: wl_compositor::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
    }
}

impl Dispatch<wl_surface::WlSurface, ()> for LockApp {
    fn event(
        _: &mut Self,
        _: &wl_surface::WlSurface,
        _: wl_surface::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
    }
}

impl Dispatch<wl_shm::WlShm, ()> for LockApp {
    fn event(
        _: &mut Self,
        _: &wl_shm::WlShm,
        _: wl_shm::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
    }
}

impl Dispatch<wl_shm_pool::WlShmPool, ()> for LockApp {
    fn event(
        _: &mut Self,
        _: &wl_shm_pool::WlShmPool,
        _: wl_shm_pool::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
    }
}

impl Dispatch<wl_buffer::WlBuffer, (usize, usize)> for LockApp {
    fn event(
        state: &mut Self,
        _buffer: &wl_buffer::WlBuffer,
        event: wl_buffer::Event,
        &(surface_idx, buf_idx): &(usize, usize),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
        if let wl_buffer::Event::Release = event {
            if let Some(ring) = state
                .surfaces
                .get_mut(surface_idx)
                .and_then(|s| s.shm_ring.as_mut())
            {
                if buf_idx < 2 {
                    ring.busy[buf_idx] = false;
                }
            }
        }
    }
}

impl Dispatch<wl_output::WlOutput, ()> for LockApp {
    fn event(
        _: &mut Self,
        _: &wl_output::WlOutput,
        _: wl_output::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
    }
}

impl Dispatch<wl_seat::WlSeat, ()> for LockApp {
    fn event(
        state: &mut Self,
        seat: &wl_seat::WlSeat,
        event: wl_seat::Event,
        _: &(),
        _: &Connection,
        qh: &QueueHandle<Self>,
    ) {
        if let wl_seat::Event::Capabilities { capabilities } = event {
            if let WEnum::Value(caps) = capabilities {
                if caps.contains(wl_seat::Capability::Keyboard) && state.keyboard.is_none() {
                    state.keyboard = Some(seat.get_keyboard(qh, ()));
                }
                if caps.contains(wl_seat::Capability::Pointer) && state.pointer.is_none() {
                    state.pointer = Some(seat.get_pointer(qh, ()));
                }
            }
        }
    }
}

impl Dispatch<wl_keyboard::WlKeyboard, ()> for LockApp {
    fn event(
        state: &mut Self,
        _: &wl_keyboard::WlKeyboard,
        event: wl_keyboard::Event,
        _: &(),
        conn: &Connection,
        qh: &QueueHandle<Self>,
    ) {
        match event {
            wl_keyboard::Event::Modifiers {
                mods_depressed,
                mods_locked,
                ..
            } => {
                let prev_caps = (state.mods_locked & 0x2) != 0;
                state.mods_depressed = mods_depressed;
                state.mods_locked = mods_locked;
                if prev_caps != ((mods_locked & 0x2) != 0) {
                    state.needs_redraw = true;
                }
            }
            wl_keyboard::Event::Key {
                key,
                state: key_state,
                ..
            } => match key_state {
                WEnum::Value(wl_keyboard::KeyState::Pressed) => {
                    if key == 42 {
                        state.left_shift = true;
                        return;
                    }
                    if key == 54 {
                        state.right_shift = true;
                        return;
                    }
                    if state.verifying {
                        return;
                    }
                    let shift =
                        state.left_shift || state.right_shift || (state.mods_depressed & 0x1) != 0;
                    let caps = (state.mods_locked & 0x2) != 0;
                    match map_evdev_key(key, shift, caps) {
                        KeyAction::Char(ch) => {
                            state.error_msg = None;
                            if state.password.push_char(ch) {
                                state.needs_redraw = true;
                            }
                        }
                        KeyAction::Backspace => {
                            state.error_msg = None;
                            if state.password.pop_char() {
                                state.needs_redraw = true;
                            }
                        }
                        KeyAction::Clear => {
                            let had_err = state.error_msg.take().is_some();
                            let had_pw = !state.password.is_empty();
                            state.password.zeroize();
                            if had_err || had_pw {
                                state.needs_redraw = true;
                            }
                        }
                        KeyAction::Submit => {
                            state.submit_password(conn, qh);
                        }
                        KeyAction::Ignore => {}
                    }
                }
                WEnum::Value(wl_keyboard::KeyState::Released) => {
                    if key == 42 {
                        state.left_shift = false;
                    } else if key == 54 {
                        state.right_shift = false;
                    }
                }
                _ => {}
            },
            _ => {}
        }
    }
}

impl Dispatch<wl_pointer::WlPointer, ()> for LockApp {
    fn event(
        state: &mut Self,
        _: &wl_pointer::WlPointer,
        event: wl_pointer::Event,
        _: &(),
        conn: &Connection,
        qh: &QueueHandle<Self>,
    ) {
        match event {
            wl_pointer::Event::Enter {
                surface,
                surface_x,
                surface_y,
                ..
            } => {
                state.pointer_surface_idx = state
                    .surfaces
                    .iter()
                    .position(|s| s.wl_surface == surface);
                state.pointer_x = surface_x;
                state.pointer_y = surface_y;
                state.update_pointer_hover();
            }
            wl_pointer::Event::Leave { .. } => {
                state.pointer_surface_idx = None;
                if state.btn_hovered || state.btn_pressed || state.ease_hovered || state.power_hovered {
                    state.btn_hovered = false;
                    state.btn_pressed = false;
                    state.ease_hovered = false;
                    state.power_hovered = false;
                    state.needs_redraw = true;
                }
            }
            wl_pointer::Event::Motion {
                surface_x,
                surface_y,
                ..
            } => {
                state.pointer_x = surface_x;
                state.pointer_y = surface_y;
                state.update_pointer_hover();
            }
            wl_pointer::Event::Button {
                button,
                state: btn_state,
                ..
            } => {
                if button != BTN_LEFT {
                    return;
                }
                match btn_state {
                    WEnum::Value(wl_pointer::ButtonState::Pressed) => {
                        if let Some(slot) = state.pointer_surface_idx.and_then(|i| state.surfaces.get(i)) {
                            let layout = LockLayout::for_size(slot.width, slot.height);
                            let px = state.pointer_x;
                            let py = state.pointer_y;
                            // LOG2-11: Toggle Ease of Access modal when clicking bottom-left Win7 Ease of Access button
                            if layout.ease_btn_contains(px, py) {
                                state.ease_open = !state.ease_open;
                                state.needs_redraw = true;
                                return;
                            }
                            if state.ease_open {
                                let mw = 408.0;
                                let mh = 286.0;
                                let mx = (slot.width as f64 - mw) * 0.5;
                                let my = (slot.height as f64 - mh) * 0.5;
                                if px >= mx && px <= mx + mw && py >= my && py <= my + mh {
                                    for i in 0..4 {
                                        let ry = my + 56.0 + (i as f64) * 40.0;
                                        if py >= ry && py <= ry + 28.0 {
                                            state.ease_flags[i] = !state.ease_flags[i];
                                            state.needs_redraw = true;
                                            return;
                                        }
                                    }
                                    if py >= my + mh - 48.0 {
                                        state.ease_open = false;
                                        state.needs_redraw = true;
                                        return;
                                    }
                                    return;
                                } else {
                                    state.ease_open = false;
                                    state.needs_redraw = true;
                                    return;
                                }
                            }
                        }
                        if state.btn_hovered && !state.btn_pressed {
                            state.btn_pressed = true;
                            state.needs_redraw = true;
                        }
                    }
                    WEnum::Value(wl_pointer::ButtonState::Released) => {
                        if state.btn_pressed {
                            state.btn_pressed = false;
                            state.needs_redraw = true;
                            if state.btn_hovered {
                                state.submit_password(conn, qh);
                            }
                        }
                    }
                    _ => {}
                }
            }
            _ => {}
        }
    }
}

impl Dispatch<ext_session_lock_manager_v1::ExtSessionLockManagerV1, ()> for LockApp {
    fn event(
        _: &mut Self,
        _: &ext_session_lock_manager_v1::ExtSessionLockManagerV1,
        _: ext_session_lock_manager_v1::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
    }
}

impl Dispatch<ext_session_lock_v1::ExtSessionLockV1, ()> for LockApp {
    fn event(
        state: &mut Self,
        _: &ext_session_lock_v1::ExtSessionLockV1,
        event: ext_session_lock_v1::Event,
        _: &(),
        _: &Connection,
        qh: &QueueHandle<Self>,
    ) {
        match event {
            ext_session_lock_v1::Event::Locked => {
                state.locked = true;
                state.locked_at = Some(Instant::now());
                state.create_all_lock_surfaces(qh);
            }
            ext_session_lock_v1::Event::Finished => {
                state.finished = true;
            }
            _ => {}
        }
    }
}

impl Dispatch<ext_session_lock_surface_v1::ExtSessionLockSurfaceV1, usize> for LockApp {
    fn event(
        state: &mut Self,
        lock_surface: &ext_session_lock_surface_v1::ExtSessionLockSurfaceV1,
        event: ext_session_lock_surface_v1::Event,
        idx: &usize,
        _: &Connection,
        qh: &QueueHandle<Self>,
    ) {
        if let ext_session_lock_surface_v1::Event::Configure {
            serial,
            width,
            height,
        } = event
        {
            lock_surface.ack_configure(serial);
            let w = if width > 0 { width as i32 } else { 1280 };
            let h = if height > 0 { height as i32 } else { 720 };
            if let Some(slot) = state.surfaces.get_mut(*idx) {
                slot.width = w.max(320);
                slot.height = h.max(240);
                slot.configured = true;
            }
            state.redraw_surface_at(*idx, qh);
        }
    }
}

// ============================================================================
// Main Entrypoint & Timed Poll Event Loop
// ============================================================================

fn main() -> Result<()> {
    let cli = LockCliArgs::parse(std::env::args(), LockLang::from_env());

    let conn = Connection::connect_to_env().context("failed to connect to WAYLAND_DISPLAY")?;
    let mut event_queue = conn.new_event_queue();
    let qh = event_queue.handle();

    let mut app = LockApp::new(cli.lang);
    let display = conn.display();
    let _registry = display.get_registry(&qh, ());

    // Roundtrip 1: bind globals; Roundtrip 2: receive wl_seat capabilities
    event_queue
        .roundtrip(&mut app)
        .context("Wayland registry roundtrip failed")?;
    event_queue
        .roundtrip(&mut app)
        .context("Wayland seat capabilities roundtrip failed")?;

    if app.compositor.is_none() {
        anyhow::bail!("compositor did not advertise wl_compositor");
    }
    if app.shm.is_none() {
        anyhow::bail!("compositor did not advertise wl_shm");
    }
    let lock_mgr = app
        .lock_mgr
        .clone()
        .context("compositor did not advertise ext_session_lock_manager_v1")?;

    let session_lock = lock_mgr.lock(&qh, ());
    app.session_lock = Some(session_lock.clone());

    // Wait for initial `Locked` or `Finished` event, then dispatch timed poll loop
    loop {
        event_queue
            .dispatch_pending(&mut app)
            .context("Wayland dispatch_pending failed")?;

        if app.finished {
            app.password.zeroize();
            for mut slot in app.surfaces.drain(..) {
                if let Some(ring) = slot.shm_ring.take() {
                    ring.destroy();
                }
                slot.lock_surface.destroy();
                slot.wl_surface.destroy();
            }
            session_lock.destroy();
            let _ = event_queue.roundtrip(&mut app);
            return Ok(());
        }

        if app.locked {
            // Poll async PAM worker channel & tick 20fps authenticating spinner ring
            app.poll_auth_result();

            // Optional headless/KMS screenshot test auto-unlock timer
            if let Some(after_ms) = cli.test_unlock_after_ms {
                let ready_to_unlock = if let Some(t_frame) = app.first_frame_at {
                    t_frame.elapsed() >= Duration::from_millis(after_ms)
                } else if let Some(t_lock) = app.locked_at {
                    app.outputs.is_empty() && t_lock.elapsed() >= Duration::from_millis(after_ms)
                } else {
                    false
                };
                if ready_to_unlock {
                    app.unlock_requested = true;
                }
            }

            // Refresh bottom-right live clock when wall-clock minute rolls over
            if current_clock_minute() != app.last_clock_minute {
                app.needs_redraw = true;
            }

            if app.needs_redraw {
                app.redraw_all(&qh);
            }

            if app.unlock_requested {
                app.password.zeroize();
                session_lock.unlock_and_destroy();
                for mut slot in app.surfaces.drain(..) {
                    if let Some(ring) = slot.shm_ring.take() {
                        ring.destroy();
                    }
                    slot.lock_surface.destroy();
                    slot.wl_surface.destroy();
                }
                let _ = event_queue.roundtrip(&mut app);
                return Ok(());
            }
        }

        // Flush all outgoing Wayland requests (lock, get_lock_surface, ack_configure, commit) before polling
        if let Err(err) = event_queue.flush() {
            match err {
                WaylandError::Io(ref ioe) if ioe.kind() == ErrorKind::WouldBlock => {}
                other => return Err(other).context("failed to flush Wayland socket"),
            }
        }

        if let Some(guard) = event_queue.prepare_read() {
            let mut pfd = PollFd {
                fd: guard.connection_fd().as_raw_fd(),
                events: POLLIN,
                revents: 0,
            };
            let timeout_ms = if app.verifying { 50 } else { 100 };
            let ready = unsafe { poll(&mut pfd, 1, timeout_ms) };
            if ready > 0 && (pfd.revents & POLLIN) != 0 {
                match guard.read() {
                    Ok(_) => {}
                    Err(WaylandError::Io(ref ioe)) if ioe.kind() == ErrorKind::WouldBlock => {}
                    Err(err) => return Err(err).context("Wayland read failed"),
                }
            }
        }
    }
}

// ============================================================================
// Unit Tests
// ============================================================================

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_cli_parsing_lang_and_test_unlock_after_ms() {
        let parsed = LockCliArgs::parse(
            [
                "aero7-dwm-lock",
                "--lang",
                "zh-CN",
                "--test-unlock-after-ms",
                "1500",
            ],
            LockLang::En,
        );
        assert_eq!(parsed.lang, LockLang::ZhCn);
        assert_eq!(parsed.test_unlock_after_ms, Some(1500));

        let eq_form = LockCliArgs::parse(
            ["aero7-dwm-lock", "--lang=ja", "--test-unlock-after-ms=250"],
            LockLang::En,
        );
        assert_eq!(eq_form.lang, LockLang::Ja);
        assert_eq!(eq_form.test_unlock_after_ms, Some(250));

        let defaults = LockCliArgs::parse(["aero7-dwm-lock", "--unknown"], LockLang::Ko);
        assert_eq!(defaults.lang, LockLang::Ko);
        assert_eq!(defaults.test_unlock_after_ms, None);
    }

    #[test]
    fn test_all_5_languages_lock_strings_complete() {
        assert_eq!(LockLang::from_code("en_US.UTF-8"), LockLang::En);
        assert_eq!(LockLang::from_code("zh-CN"), LockLang::ZhCn);
        assert_eq!(LockLang::from_code("zh_TW.UTF-8"), LockLang::ZhTw);
        assert_eq!(LockLang::from_code("ja_JP.UTF-8"), LockLang::Ja);
        assert_eq!(LockLang::from_code("ko-KR"), LockLang::Ko);

        let keys = [
            "locked",
            "password_placeholder",
            "auth_failed",
            "pam_unavailable",
            "verifying",
            "brand_watermark",
        ];
        for &lang in &LockLang::ALL {
            for &key in &keys {
                assert!(
                    !tr(lang, key).trim().is_empty(),
                    "missing lock translation for lang={lang:?} key={key}"
                );
            }
        }
        assert!(LockLang::ZhCn.is_chinese());
        assert!(LockLang::ZhTw.is_chinese());
        assert!(!LockLang::En.is_chinese());
    }

    #[test]
    fn test_evdev_keycode_mapping_shift_caps_and_controls() {
        // Letters with Shift and CapsLock XOR
        assert_eq!(map_evdev_key(30, false, false), KeyAction::Char('a'));
        assert_eq!(map_evdev_key(30, true, false), KeyAction::Char('A'));
        assert_eq!(map_evdev_key(30, false, true), KeyAction::Char('A'));
        assert_eq!(map_evdev_key(30, true, true), KeyAction::Char('a'));

        // Digits and shifted symbols (CapsLock does not shift symbols)
        assert_eq!(map_evdev_key(2, false, false), KeyAction::Char('1'));
        assert_eq!(map_evdev_key(2, true, false), KeyAction::Char('!'));
        assert_eq!(map_evdev_key(2, false, true), KeyAction::Char('1'));
        assert_eq!(map_evdev_key(3, true, false), KeyAction::Char('@'));
        assert_eq!(map_evdev_key(12, true, false), KeyAction::Char('_'));
        assert_eq!(map_evdev_key(57, false, false), KeyAction::Char(' '));

        // Control & numpad keys
        assert_eq!(map_evdev_key(14, false, false), KeyAction::Backspace);
        assert_eq!(map_evdev_key(28, false, false), KeyAction::Submit);
        assert_eq!(map_evdev_key(96, false, false), KeyAction::Submit);
        assert_eq!(map_evdev_key(1, false, false), KeyAction::Clear);
        assert_eq!(map_evdev_key(79, false, false), KeyAction::Char('1'));
        assert_eq!(map_evdev_key(42, true, false), KeyAction::Ignore);
    }

    #[test]
    fn test_password_buffer_masking_and_zeroize() {
        let mut pw = PasswordBuffer::new();
        assert!(pw.is_empty());
        assert_eq!(pw.masked_dots(), "");

        assert!(pw.push_char('A'));
        assert!(pw.push_char('b'));
        assert!(pw.push_char('7'));
        assert!(pw.push_char('!'));
        assert_eq!(pw.len_chars(), 4);
        assert_eq!(pw.as_str(), "Ab7!");
        assert_eq!(pw.masked_dots(), "●●●●");

        assert!(pw.pop_char());
        assert_eq!(pw.as_str(), "Ab7");
        assert_eq!(pw.masked_dots(), "●●●");

        pw.zeroize();
        assert!(pw.is_empty());
        assert_eq!(pw.len_chars(), 0);
        assert_eq!(pw.masked_dots(), "");
        assert!(!pw.pop_char());
    }

    #[test]
    fn test_lock_layout_and_cover_geometry() {
        let layout = LockLayout::for_size(2560, 1440);
        assert_eq!(layout.avatar_frame.w, 132.0);
        assert_eq!(layout.avatar_frame.h, 132.0);
        assert_eq!(layout.input_box.w, 268.0);
        assert_eq!(layout.input_box.h, 32.0);
        assert_eq!(layout.submit_btn.w, 34.0);
        assert_eq!(layout.submit_btn.h, 32.0);

        let btn_cx = layout.submit_btn.x + layout.submit_btn.w * 0.5;
        let btn_cy = layout.submit_btn.y + layout.submit_btn.h * 0.5;
        assert!(layout.submit_btn_contains(btn_cx, btn_cy));
        assert!(!layout.submit_btn_contains(layout.input_box.x + 10.0, btn_cy));

        // 1920x1080 into 2560x1440 exact cover, zero crop
        assert_eq!(
            compute_cover_geometry(1920, 1080, 2560, 1440),
            (2560, 1440, 0, 0)
        );
        // 4:3 into 16:9 covers width and crops top/bottom
        assert_eq!(
            compute_cover_geometry(1600, 1200, 2560, 1440),
            (2560, 1920, 0, 240)
        );
        // Bottom-left Ease-of-Access & bottom-right crimson split Power buttons stay inside viewport
        assert!(layout.ease_btn.x < 100.0 && layout.ease_btn.y > 1300.0);
        assert!(layout.power_main_btn.x > 2400.0 && layout.power_arrow_btn.x > layout.power_main_btn.x);
        assert!(layout.ease_btn_contains(layout.ease_btn.x + 10.0, layout.ease_btn.y + 10.0));
        assert!(layout.power_btn_contains(layout.power_main_btn.x + 10.0, layout.power_main_btn.y + 10.0));
    }

    #[test]
    fn test_async_auth_outcome_shm_double_buffer_picker_and_nine_slice() {
        assert_eq!(apply_auth_outcome(LockLang::En, PamAuthOutcome::Authenticated), (true, None));
        let (ok_denied, msg_denied) = apply_auth_outcome(LockLang::ZhCn, PamAuthOutcome::Denied);
        assert!(!ok_denied && msg_denied.as_deref() == Some(tr(LockLang::ZhCn, "auth_failed")));
        let (ok_unavail, msg_unavail) = apply_auth_outcome(LockLang::En, PamAuthOutcome::Unavailable);
        assert!(!ok_unavail && msg_unavail.as_deref() == Some(tr(LockLang::En, "pam_unavailable")));
        assert!(!tr(LockLang::ZhCn, "caps_lock_on").is_empty());

        // Double-buffer picker selects free slot cleanly
        assert_eq!(pick_free_shm_slot([false, false], 0), 0);
        assert_eq!(pick_free_shm_slot([true, false], 0), 1);
        assert_eq!(pick_free_shm_slot([false, true], 1), 0);
        assert_eq!(pick_free_shm_slot([true, true], 1), 1);

        // 9-slice math preserves exact margins on edit box (`9x9` -> `268x32`)
        let (sx, dx) = compute_nine_slice_segments(9, 268.0, 3, 3);
        assert_eq!(sx, [(0.0, 3.0), (3.0, 3.0), (6.0, 3.0)]);
        assert_eq!(dx, [(0.0, 3.0), (3.0, 262.0), (265.0, 3.0)]);
    }
}

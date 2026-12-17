//! Track H5 — `zwlr_output_manager_v1` runtime output configuration protocol server.
//!
//! Advertises connected display heads & hardware modes (resolution/refresh/position/enabled)
//! and allows runtime mode switching & monitor enable/disable (compatible with `wlr-randr`,
//! display settings tools, and multi-monitor hotplug updates).

use std::sync::{Arc, Mutex};

use smithay::reexports::{
    wayland_protocols_wlr::output_management::v1::server::{
        zwlr_output_configuration_head_v1::{self, ZwlrOutputConfigurationHeadV1},
        zwlr_output_configuration_v1::{self, ZwlrOutputConfigurationV1},
        zwlr_output_head_v1::{self, ZwlrOutputHeadV1},
        zwlr_output_manager_v1::{self, ZwlrOutputManagerV1},
        zwlr_output_mode_v1::{self, ZwlrOutputModeV1},
    },
    wayland_server::{
        Client, DataInit, Dispatch, DisplayHandle, GlobalDispatch, New, Resource,
        backend::GlobalId,
        protocol::wl_output::Transform as WlTransform,
    },
};
use tracing::{debug, info};

use crate::state::Aero7DwmState;

/// Snapshot of a single display hardware mode advertised via `zwlr_output_mode_v1`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct OutputModeSnapshot {
    pub width: i32,
    pub height: i32,
    pub refresh_mhz: i32,
    pub preferred: bool,
    pub current: bool,
}

/// Snapshot of a connected display head advertised via `zwlr_output_head_v1`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct OutputHeadSnapshot {
    pub name: String,
    pub description: String,
    pub phys_w_mm: i32,
    pub phys_h_mm: i32,
    pub enabled: bool,
    pub x: i32,
    pub y: i32,
    pub modes: Vec<OutputModeSnapshot>,
}

/// Requested per-head configuration change submitted via `zwlr_output_configuration_v1`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct HeadConfigChange {
    pub head_name: String,
    pub enabled: bool,
    pub mode: Option<(i32, i32, i32)>,
    pub position: Option<(i32, i32)>,
}

/// Pending `apply` or `test` configuration request queued for the DRM/KMS backend.
#[derive(Debug)]
pub struct PendingOutputConfig {
    pub resource: ZwlrOutputConfigurationV1,
    pub test_only: bool,
    pub changes: Vec<HeadConfigChange>,
}

#[derive(Debug, Clone)]
pub struct OutputHeadUserData {
    pub head_name: String,
}

#[derive(Debug, Clone)]
pub struct OutputModeUserData {
    pub width: i32,
    pub height: i32,
    pub refresh_mhz: i32,
}

#[derive(Debug, Default)]
pub struct ConfigInner {
    pub serial: u32,
    pub changes: Vec<HeadConfigChange>,
    pub finalized: bool,
}

#[derive(Debug, Clone)]
pub struct OutputConfigUserData {
    pub inner: Arc<Mutex<ConfigInner>>,
}

#[derive(Debug, Clone)]
pub struct OutputConfigHeadUserData {
    pub head_name: String,
    pub config: Arc<Mutex<ConfigInner>>,
}

struct BoundManager {
    resource: ZwlrOutputManagerV1,
    heads: Vec<(ZwlrOutputHeadV1, Vec<ZwlrOutputModeV1>)>,
}

/// Compositor-side `zwlr_output_manager_v1` manager state.
pub struct OutputManagementState {
    #[allow(dead_code)]
    global: GlobalId,
    pub serial: u32,
    pub heads: Vec<OutputHeadSnapshot>,
    managers: Vec<BoundManager>,
    pub pending_configs: Vec<PendingOutputConfig>,
}

impl OutputManagementState {
    pub fn new(dh: &DisplayHandle) -> Self {
        let global = dh.create_global::<Aero7DwmState, ZwlrOutputManagerV1, ()>(4, ());
        Self {
            global,
            serial: 1,
            heads: Vec::new(),
            managers: Vec::new(),
            pending_configs: Vec::new(),
        }
    }

    /// Update head snapshots (on startup, hotplug, mode switch, or Win+P) and broadcast `done(serial)`.
    pub fn sync_heads(&mut self, dh: &DisplayHandle, new_heads: Vec<OutputHeadSnapshot>) {
        if self.heads == new_heads {
            return;
        }
        self.heads = new_heads;
        self.serial = self.serial.wrapping_add(1).max(1);
        self.managers.retain(|m| m.resource.is_alive());
        let heads_clone = self.heads.clone();
        let serial = self.serial;
        for mgr in &mut self.managers {
            // Mark previous heads/modes finished before announcing fresh topology
            for (old_head, old_modes) in mgr.heads.drain(..) {
                for m in old_modes {
                    if m.is_alive() {
                        m.finished();
                    }
                }
                if old_head.is_alive() {
                    old_head.finished();
                }
            }
            if let Some(client) = mgr.resource.client() {
                mgr.heads = announce_heads_to_manager(dh, &client, &mgr.resource, &heads_clone, serial);
            }
        }
        debug!(serial = self.serial, heads = self.heads.len(), "Synced zwlr_output_manager_v1 topology");
    }

    pub fn take_pending_configs(&mut self) -> Vec<PendingOutputConfig> {
        std::mem::take(&mut self.pending_configs)
    }
}

fn announce_heads_to_manager(
    dh: &DisplayHandle,
    client: &Client,
    mgr: &ZwlrOutputManagerV1,
    heads: &[OutputHeadSnapshot],
    serial: u32,
) -> Vec<(ZwlrOutputHeadV1, Vec<ZwlrOutputModeV1>)> {
    let mut created = Vec::with_capacity(heads.len());
    let ver = mgr.version();
    for h in heads {
        let Ok(head_res) = client.create_resource::<ZwlrOutputHeadV1, _, Aero7DwmState>(
            dh,
            ver.min(4),
            OutputHeadUserData {
                head_name: h.name.clone(),
            },
        ) else {
            continue;
        };
        mgr.head(&head_res);
        head_res.name(h.name.clone());
        head_res.description(h.description.clone());
        if h.phys_w_mm > 0 && h.phys_h_mm > 0 {
            head_res.physical_size(h.phys_w_mm, h.phys_h_mm);
        }
        if ver >= 2 {
            head_res.make("Aero7 DWM".to_string());
            head_res.model(h.name.clone());
        }

        let mut mode_resources = Vec::with_capacity(h.modes.len());
        let mut current_mode_res: Option<ZwlrOutputModeV1> = None;
        for m in &h.modes {
            if let Ok(mres) = client.create_resource::<ZwlrOutputModeV1, _, Aero7DwmState>(
                dh,
                ver.min(3),
                OutputModeUserData {
                    width: m.width,
                    height: m.height,
                    refresh_mhz: m.refresh_mhz,
                },
            ) {
                head_res.mode(&mres);
                mres.size(m.width, m.height);
                if m.refresh_mhz > 0 {
                    mres.refresh(m.refresh_mhz);
                }
                if m.preferred {
                    mres.preferred();
                }
                if m.current {
                    current_mode_res = Some(mres.clone());
                }
                mode_resources.push(mres);
            }
        }

        head_res.enabled(if h.enabled { 1 } else { 0 });
        if h.enabled {
            if let Some(ref cur) = current_mode_res {
                head_res.current_mode(cur);
            }
            head_res.position(h.x, h.y);
            head_res.transform(WlTransform::Normal);
            // ADR-0003 L10: locked integer 1.0x scale
            head_res.scale(1.0);
        }
        if ver >= 4 {
            head_res.adaptive_sync(zwlr_output_head_v1::AdaptiveSyncState::Disabled);
        }
        created.push((head_res, mode_resources));
    }
    mgr.done(serial);
    created
}

impl GlobalDispatch<ZwlrOutputManagerV1, ()> for Aero7DwmState {
    fn bind(
        state: &mut Self,
        dh: &DisplayHandle,
        client: &Client,
        resource: New<ZwlrOutputManagerV1>,
        _global_data: &(),
        data_init: &mut DataInit<'_, Self>,
    ) {
        let mgr = data_init.init(resource, ());
        let heads = announce_heads_to_manager(
            dh,
            client,
            &mgr,
            &state.output_mgmt.heads,
            state.output_mgmt.serial,
        );
        state.output_mgmt.managers.push(BoundManager {
            resource: mgr,
            heads,
        });
    }
}

impl Dispatch<ZwlrOutputManagerV1, ()> for Aero7DwmState {
    fn request(
        state: &mut Self,
        _client: &Client,
        resource: &ZwlrOutputManagerV1,
        request: zwlr_output_manager_v1::Request,
        _data: &(),
        _dhandle: &DisplayHandle,
        data_init: &mut DataInit<'_, Self>,
    ) {
        match request {
            zwlr_output_manager_v1::Request::CreateConfiguration { id, serial } => {
                let inner = Arc::new(Mutex::new(ConfigInner {
                    serial,
                    changes: Vec::new(),
                    finalized: false,
                }));
                let _cfg = data_init.init(id, OutputConfigUserData { inner });
            }
            zwlr_output_manager_v1::Request::Stop => {
                resource.finished();
                state
                    .output_mgmt
                    .managers
                    .retain(|m| m.resource != *resource);
            }
            _ => {}
        }
    }
}

impl Dispatch<ZwlrOutputHeadV1, OutputHeadUserData> for Aero7DwmState {
    fn request(
        _state: &mut Self,
        _client: &Client,
        _resource: &ZwlrOutputHeadV1,
        _request: zwlr_output_head_v1::Request,
        _data: &OutputHeadUserData,
        _dhandle: &DisplayHandle,
        _data_init: &mut DataInit<'_, Self>,
    ) {
    }
}

impl Dispatch<ZwlrOutputModeV1, OutputModeUserData> for Aero7DwmState {
    fn request(
        _state: &mut Self,
        _client: &Client,
        _resource: &ZwlrOutputModeV1,
        _request: zwlr_output_mode_v1::Request,
        _data: &OutputModeUserData,
        _dhandle: &DisplayHandle,
        _data_init: &mut DataInit<'_, Self>,
    ) {
    }
}

impl Dispatch<ZwlrOutputConfigurationV1, OutputConfigUserData> for Aero7DwmState {
    fn request(
        state: &mut Self,
        _client: &Client,
        resource: &ZwlrOutputConfigurationV1,
        request: zwlr_output_configuration_v1::Request,
        data: &OutputConfigUserData,
        _dhandle: &DisplayHandle,
        data_init: &mut DataInit<'_, Self>,
    ) {
        match request {
            zwlr_output_configuration_v1::Request::EnableHead { id, head } => {
                let head_name = head
                    .data::<OutputHeadUserData>()
                    .map(|d| d.head_name.clone())
                    .unwrap_or_default();
                if let Ok(mut guard) = data.inner.lock() {
                    guard.changes.retain(|c| c.head_name != head_name);
                    guard.changes.push(HeadConfigChange {
                        head_name: head_name.clone(),
                        enabled: true,
                        mode: None,
                        position: None,
                    });
                }
                let _ = data_init.init(
                    id,
                    OutputConfigHeadUserData {
                        head_name,
                        config: data.inner.clone(),
                    },
                );
            }
            zwlr_output_configuration_v1::Request::DisableHead { head } => {
                let head_name = head
                    .data::<OutputHeadUserData>()
                    .map(|d| d.head_name.clone())
                    .unwrap_or_default();
                if let Ok(mut guard) = data.inner.lock() {
                    guard.changes.retain(|c| c.head_name != head_name);
                    guard.changes.push(HeadConfigChange {
                        head_name,
                        enabled: false,
                        mode: None,
                        position: None,
                    });
                }
            }
            zwlr_output_configuration_v1::Request::Apply | zwlr_output_configuration_v1::Request::Test => {
                let test_only = matches!(request, zwlr_output_configuration_v1::Request::Test);
                let (serial, changes) = match data.inner.lock() {
                    Ok(mut g) => {
                        if g.finalized {
                            return;
                        }
                        g.finalized = true;
                        (g.serial, g.changes.clone())
                    }
                    Err(_) => return,
                };
                if serial != state.output_mgmt.serial {
                    resource.cancelled();
                    return;
                }
                if changes.is_empty() || !changes.iter().any(|c| c.enabled) {
                    // Never allow blacking out every display simultaneously
                    resource.failed();
                    return;
                }
                info!(test_only, heads = changes.len(), "Queued zwlr_output_manager_v1 configuration request");
                state.output_mgmt.pending_configs.push(PendingOutputConfig {
                    resource: resource.clone(),
                    test_only,
                    changes,
                });
                state.mark_dirty();
            }
            zwlr_output_configuration_v1::Request::Destroy => {}
            _ => {}
        }
    }
}

impl Dispatch<ZwlrOutputConfigurationHeadV1, OutputConfigHeadUserData> for Aero7DwmState {
    fn request(
        _state: &mut Self,
        _client: &Client,
        _resource: &ZwlrOutputConfigurationHeadV1,
        request: zwlr_output_configuration_head_v1::Request,
        data: &OutputConfigHeadUserData,
        _dhandle: &DisplayHandle,
        _data_init: &mut DataInit<'_, Self>,
    ) {
        let Ok(mut guard) = data.config.lock() else {
            return;
        };
        let Some(entry) = guard.changes.iter_mut().find(|c| c.head_name == data.head_name) else {
            return;
        };
        match request {
            zwlr_output_configuration_head_v1::Request::SetMode { mode } => {
                if let Some(md) = mode.data::<OutputModeUserData>() {
                    entry.mode = Some((md.width, md.height, md.refresh_mhz));
                }
            }
            zwlr_output_configuration_head_v1::Request::SetCustomMode { width, height, refresh } => {
                if width > 0 && height > 0 {
                    entry.mode = Some((width, height, refresh));
                }
            }
            zwlr_output_configuration_head_v1::Request::SetPosition { x, y } => {
                entry.position = Some((x, y));
            }
            _ => {}
        }
    }
}

/// Helper to pick the closest DRM mode matching `(width, height, refresh_mhz)` (refresh=0 picks highest refresh).
pub fn match_mode_index(modes: &[(i32, i32, i32)], target: (i32, i32, i32)) -> Option<usize> {
    let (tw, th, tref) = target;
    let mut best: Option<(usize, i32)> = None;
    for (idx, &(w, h, r)) in modes.iter().enumerate() {
        if w != tw || h != th {
            continue;
        }
        let score = if tref <= 0 {
            -r
        } else {
            (r - tref).abs()
        };
        if best.map(|(_, bs)| score < bs).unwrap_or(true) {
            best = Some((idx, score));
        }
    }
    best.map(|(i, _)| i)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_match_mode_index_exact_and_highest_refresh_wildcard() {
        let modes = [
            (2560, 1440, 59951),
            (2560, 1440, 74598),
            (1920, 1080, 60000),
        ];
        assert_eq!(match_mode_index(&modes, (2560, 1440, 74600)), Some(1));
        assert_eq!(match_mode_index(&modes, (2560, 1440, 0)), Some(1));
        assert_eq!(match_mode_index(&modes, (1920, 1080, 60000)), Some(2));
        assert_eq!(match_mode_index(&modes, (3840, 2160, 60000)), None);
    }
}

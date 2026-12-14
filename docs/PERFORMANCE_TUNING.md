# Aero7 Glass Suite — Performance & Motion Tuning Guide (AlmaLinux 10 / GNOME 49)

This guide explains how the Aero7 Glass Suite compositing pipeline works on GNOME Shell 47–49 (Mutter / Clutter-17 / Cogl-17) and GTK 4.16, why motion smoothness can differ between virtual machines and bare-metal GPUs, and how to tune every deployment tier for fluid Windows 7 DWM-grade animation.

---

## 1. Built-In Aero7 Rendering Optimizations (M16 Architecture)

Starting from Milestone M16, the Aero7 GNOME Shell extension incorporates six architectural optimizations directly in the compositor hot paths:

1. **Class-Level Static GLSL Shader Caching (`glassShader.js`)**:
   - `AeroGlassShaderEffect`, `AeroWindowGlassShaderEffect`, and `AeroCornerClipEffect` implement `vfunc_get_static_shader_source()` instead of per-instance `set_shader_source()`.
   - Cogl compiles at most **3 static GPU shader programs** per session regardless of how many windows, flyouts, or Start Menu transitions occur, eliminating Cogl's `Over 50 separate fragment/vertex shaders / programs have been generated` compilation stutter and VRAM leak.
   - Surface geometry and resource-scale metrics are invalidated via actor property signals (`notify::allocation`, `notify::size`, `notify::position`, `notify::resource-scale`) rather than queried per paint frame.

2. **Resident Pooled Frosted-Glass Shells (`startMenu.js`, `aeroPeek.js`)**:
   - Closing the Start Menu or dismissing an Aero Peek thumbnail popup suspends `Shell.BlurEffect` and `AeroGlassShaderEffect` (`setSuspended(true)`, zero GPU cost while hidden) and hides the actor instead of tearing down and rebuilding widget trees + FBOs on every hover or `Super` keypress.
   - Full teardown and recreation occurs cleanly on extension disable, language switch, DPI change, or `monitors-changed`.

3. **Pure GPU Taskbar Hot-Track (`taskbar.js`)**:
   - Each taskbar button bakes its radial Hot-Track color glow and bottom specular catchlight once into a reusable `hotTrackSprite` surface.
   - Pointer movement across taskbar buttons translates the pre-baked sprite purely on the GPU via `translation_x`, eliminating per-frame CPU Cairo repaints and `glTexSubImage2D` uploads.

4. **Zero-Decode Flip 3D Wallpaper Reuse (`flip3d.js`)**:
   - Win+Tab Flip 3D clones `Main.layoutManager._backgroundGroup` directly via `Clutter.Clone` for both the dimmed backdrop and the Desktop card instead of decoding the wallpaper image from disk on every invocation.

5. **Interactive Drag/Resize Blur Downshift & Unified DWM Animations (`windowGlass.js`, `aeroEffects.js`)**:
   - On `grab-op-begin` (`MOVING` / `RESIZING_*`), `AeroWindowGlassManager` suspends realtime `Shell.BlurEffect` FBO readbacks while keeping translucent diagonal glass streaks and window bevels active, then restores full-radius Gaussian blur immediately on `grab-op-end`.
   - Window open (`map`), close (`destroy`), minimize, and unminimize transitions follow harmonized Win7 DWM cubic curves while synchronizing the glass backdrop's scale, pivot, and opacity so frosted titlebars never flash or pop in late.

6. **Dynamic Static-Desktop Pre-Blurred Taskbar Backdrop (`glassShader.js`, `taskbar.js`)**:
   - When no visible, non-minimized window overlaps the taskbar geometry on the active workspace, the taskbar can replace per-frame fullscreen `Shell.BlurEffect(BACKGROUND)` readbacks with a cached pre-blurred clone of the desktop wallpaper behind `AeroGlassShaderEffect`, switching back to live `Shell.BlurEffect` the instant any window enters the taskbar band or Overview opens.

---

## 2. Scaling & Pixel Sharpness vs GPU Fillrate

Wayland fractional scaling (`scale-monitor-framebuffer` at 125% / 150%) forces Mutter to rasterize every surface at **2x supersampled resolution** (e.g., `4096×2304` on a `2560×1440` panel) before downsampling every frame. This multiplies Gaussian blur fillrate cost by **~2.5x–4x** and softens hinted UI text.

Aero7 Glass Suite defaults to **ADR-0003 Integer 1:1 Scaling**:
- Keep Wayland compositor scaling at **100% (`scale-monitor-framebuffer` disabled)** so every pixel maps 1:1 to physical display pixels.
- Control crisp UI density through Aero7's built-in `ui-scale-factor` (`1.25` default for 1440p) + `org.gnome.desktop.interface text-scaling-factor` (`1.25` default) + FreeType TrueType v40 bytecode hinting (`~/.config/environment.d/90-aero7-fonts.conf`).
- Result: dramatically sharper Segoe UI / CJK text AND 2x–4x lower GPU blur bandwidth than fractional framebuffer supersampling.

---

## 3. GTK4 `GSK_RENDERER` Selection (Hardware Vulkan vs Software VMs)

GTK 4.16 defaults to `GskVulkanRenderer` (`vulkan`). On bare-metal GPUs with hardware Vulkan ICDs (NVIDIA, AMD RADV, Intel ANV), Vulkan delivers optimal frame pacing and lowest CPU overhead.

However, in virtual machines without hardware Vulkan passthrough (e.g., VMware `vmwgfx`, QEMU `qxl`/`bochs`, `simpledrm`), Mesa's `mesa-vulkan-drivers` package exposes `lvp_icd` (**Lavapipe CPU software Vulkan**). GTK4 apps silently pick Lavapipe and burn CPU cores software-rasterizing UI frames even when OpenGL is hardware-accelerated.

### Automatic Guard in `install.sh` / `uninstall.sh`
- `install.sh` inspects `/sys/class/drm/card*/device/driver` together with `/usr/share/vulkan/icd.d/`:
  - **Hardware Vulkan GPU present** (`nvidia`, `amdgpu`, `i915`, `xe`, `nouveau`, `radeon` with matching hardware ICD): keeps native GTK4 Vulkan (`GskVulkanRenderer`) untouched and clears any stale Aero7 `90-aero7-gsk.conf`.
  - **Software / VM GPU only** (`vmwgfx`, `qxl`, `bochs`, `simple-framebuffer`, etc.): writes `~/.config/environment.d/90-aero7-gsk.conf` with `GSK_RENDERER=ngl` (backing up any pre-existing user file to `.aero7-backup`).
- `uninstall.sh` symmetrically removes or restores `~/.config/environment.d/90-aero7-gsk.conf`.

To test a single GTK4 app with an explicit renderer override:
```bash
GSK_RENDERER=vulkan aero7-explorer
GSK_RENDERER=ngl aero7-explorer
```

---

## 4. Virtual Machine Tuning

### 4.1 VMware Workstation / Fusion (`vmwgfx` + SVGA3D)
1. Enable **Accelerate 3D graphics** in VM Display Settings.
2. Allocate generous virtual VRAM in the `.vmx` file (powered off):
   ```ini
   svga.graphicsMemoryKB = "3145728"
   ```
3. **Host MKS Renderer (`DX12` vs `DX11`)**:
   - On some Windows host GPUs, VMware's default DX12 MKS translation introduces extra frame pacing jitter on OpenGL FBO readbacks (`Shell.BlurEffect`).
   - If window drag or animations stutter on a Windows host, benchmark adding to the `.vmx`:
     ```ini
     mks.enableDX12Renderer = "FALSE"
     mks.enableGLRenderer = "FALSE"
     ```
     (forces the DX11 MKS backend, often cutting frame-time variance on SVGA3D).
4. Ensure `90-aero7-gsk.conf` (`GSK_RENDERER=ngl`) is active so GTK4 apps use SVGA3D OpenGL instead of CPU Lavapipe.
5. Keep display scale at `100%` integer (ADR-0003) and keep `window-blur-radius` around `14–18` if running at `2560×1440` inside SVGA3D.

### 4.2 KVM / QEMU / libvirt
- Prefer **VirtIO-GPU** (`model="virtio"`) with **3D acceleration (`VirGL`)** enabled and SPICE OpenGL (`<gl enable='yes'/>`).
- On hosts supporting **VirtIO-GPU Venus** (`virglrenderer` with Vulkan context), hardware Vulkan passthrough allows GTK4 to stay on `GSK_RENDERER=vulkan`.
- Avoid `qxl` or `bochs` for Aero7 Glass: both lack 3D acceleration and force llvmpipe CPU compositing.

---

## 5. Bare-Metal GPU & High-Refresh Tuning

### 5.1 NVIDIA Proprietary Driver (555+ / 580+ on AlmaLinux 10)
1. Enable DRM KMS and framebuffer support in kernel parameters (remove any `nomodeset` flag):
   ```text
   nvidia-drm.modeset=1 nvidia-drm.fbdev=1
   ```
2. Verify explicit sync and KMS active state:
   ```bash
   cat /sys/module/nvidia_drm/parameters/modeset   # Expected: Y
   cat /sys/module/nvidia_drm/parameters/fbdev     # Expected: Y
   nvidia-smi --query-gpu=name,driver_version,pstate,memory.used,memory.total --format=csv
   ```
3. GNOME 49 / Mutter-17 automatically negotiates Wayland explicit sync (`linux-drm-syncobj-v1`) on NVIDIA 555+, preventing stale-frame jitter during window drag and Start Menu / Peek transitions on 75Hz / 120Hz / 144Hz monitors.

### 5.2 AMD (`amdgpu`) and Intel (`i915` / `xe`)
- Stock AlmaLinux 10 kernel drivers (`amdgpu`, `i915`, `xe`) + Mesa RADV/ANV provide native hardware KMS, explicit sync, and hardware Vulkan out of the box.
- Confirm hardware Vulkan ICDs are installed:
  ```bash
  rpm -q mesa-vulkan-drivers
  ls /usr/share/vulkan/icd.d/
  ```

---

## 6. Verification & Performance Diagnostics

Run these checks on the target GNOME 49 desktop session to confirm healthy runtime telemetry:

```bash
# 1. Confirm zero Cogl shader explosion warnings & zero St CSS length warnings
journalctl --user -u org.gnome.Shell@wayland.service -b --no-pager \
  | grep -E "Over 50 separate|Ignoring length property|aero7-glass|JS ERROR" | tail -n 30

# 2. Check GNOME Shell CPU & resident memory (RSS)
ps -o pid,comm,%cpu,rss,vsz -p "$(pgrep -u "$USER" -x gnome-shell)"

# 3. Verify active GSK renderer configuration
cat ~/.config/environment.d/90-aero7-gsk.conf 2>/dev/null || echo "Native GTK4 default (hardware Vulkan)"

# 4. Verify Wayland integer scaling (ADR-0003)
gsettings get org.gnome.mutter experimental-features
gsettings get org.gnome.desktop.interface text-scaling-factor
```

Historical bare-metal verification records are logged in [docs/PERFORMANCE_LOG.md](PERFORMANCE_LOG.md).

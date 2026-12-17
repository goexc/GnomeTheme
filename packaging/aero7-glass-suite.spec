%{!?aero7_version: %global aero7_version 1.8.0}
%{!?aero7_release: %global aero7_release 1}

Name:           aero7-glass-suite
Version:        %{aero7_version}
Release:        %{aero7_release}%{?dist}
Summary:        Clean-room open-source Windows 7 Aero Glass desktop suite for EL10 & Fedora (GNOME 47-49)

License:        GPL-3.0-or-later
URL:            https://github.com/goexc/GnomeTheme
Source0:        %{name}-%{version}-almalinux10.tar.gz

BuildArch:      noarch

BuildRequires:  glib2

# Common runtime dependencies across EL10 (AlmaLinux 10 / Rocky 10 / CentOS Stream 10)
# and Fedora 41-43 (GNOME Shell 47-49 / Wayland / GTK4 / Libadwaita)
Requires:       gnome-shell >= 47
Requires:       python3 >= 3.12
Requires:       python3-gobject
Requires:       python3-cairo
Requires:       gtk4
Requires:       libadwaita
Requires:       librsvg2-tools
Requires:       glib2
Requires:       NetworkManager
Requires:       wireplumber

# Distro-specific package split handling (Fedora 41-43 vs EL10 family)
%if 0%{?fedora}
Requires:       util-linux
Recommends:     NetworkManager-wifi
Recommends:     google-noto-sans-vf-fonts
Recommends:     gnome-extensions-app
%endif

%if 0%{?rhel}
Requires:       util-linux-core
Recommends:     google-noto-sans-vf-fonts
%endif

Recommends:     gnome-shell-extension-user-theme
Recommends:     libcanberra-gtk3
Recommends:     pipewire-utils
Recommends:     xdg-desktop-portal-gnome
Recommends:     xdg-utils
Recommends:     polkit
Recommends:     fontconfig
Recommends:     desktop-file-utils
Recommends:     gtk-update-icon-cache
Recommends:     dconf
# Provides GLib resource compiler used when optionally enabling --with-gdm
Recommends:     glib2-devel

%description
Aero7 Glass Suite is a 100%% clean-room open-source Windows 7 Ultimate Aero
Glass desktop experience for EL10 (AlmaLinux 10 / Rocky Linux 10 / CentOS
Stream 10) and Fedora 41-43 (GNOME Shell 47-49 / Mutter / Wayland / GTK 4.16 /
Libadwaita 1.6 / GTK 3.24).

This package installs the pure open-source release payload into
/usr/share/aero7-glass-suite/ without modifying any stock system files, and
provides user-space setup and rollback commands (/usr/bin/aero7-glass-setup
and /usr/bin/aero7-glass-rollback). Included components:
- GNOME Shell 47-49 frosted-glass compositor extension (GLSL shader, Superbar
  with classic combine modes, Start Menu, draggable Desktop Icons, Flip 3D,
  2D Aero Alt+Tab, Aero Peek/Shake/Snap, tray flyouts for Volume/Mixer,
  Network/Wi-Fi, Action Center, SNI/AppIndicator, Battery, and IBus)
- Token-compiled GTK4/Libadwaita, GTK3, GNOME Shell, and optional GDM login
  overlay plus zero-privilege GDM extension (aero7-logon@aero7-theme) and
  open-source LogonUI assets
- 10 native zero-pip-dependency PyGObject/GTK4 desktop applications (Explorer,
  Aero7-framed Win10 Task Manager, Control Panel, Photo Viewer, Calculator,
  Notepad, Run, Snipping Tool, Desktop Gadgets, and Classic Shut Down Dialog)
  with 5-language live i18n and ADR-0002 Option A 96-DPI baseline
- 100%% original procedural Aero SVG icons (95/95 + aero7-cp-defaults), Start
  Orbs, 2560x1440 aurora wallpapers, multi-size 15/15 binary XCursor theme,
  29 synthesized WAV system sounds (+ 6 theme schemes), and 8 procedural avatars

Zero proprietary Windows binaries, fonts, icons, or audio files are packaged.

%prep
%autosetup -n %{name}-%{version}

%build
# Pre-compile GSettings schema for the GNOME Shell extension
glib-compile-schemas extension/aero7-glass@aero7-theme/schemas
if [ -d "logon-extension/aero7-logon@aero7-theme/schemas" ]; then
    glib-compile-schemas logon-extension/aero7-logon@aero7-theme/schemas
fi

%install
install -d -m 0755 %{buildroot}%{_datadir}/%{name}
install -d -m 0755 %{buildroot}%{_bindir}

# Install 100% clean-room open-source payload into /usr/share/aero7-glass-suite/
# Never overwrites stock system themes, GDM gresources, or /etc defaults.
for dir in themes icons cursors wallpapers sounds avatars extension explorer taskmgr apps gdm; do
    cp -a "${dir}" %{buildroot}%{_datadir}/%{name}/
done
for opt_dir in logon-extension logon atlas fontconfig; do
    if [ -d "${opt_dir}" ]; then
        cp -a "${opt_dir}" %{buildroot}%{_datadir}/%{name}/
    fi
done

if [ -f "setup.sh" ]; then
    install -m 0755 setup.sh %{buildroot}%{_datadir}/%{name}/setup.sh
fi
install -m 0755 install.sh %{buildroot}%{_datadir}/%{name}/install.sh
install -m 0755 uninstall.sh %{buildroot}%{_datadir}/%{name}/uninstall.sh

# Stamp installed system release version so aero7-glass-setup can detect upgrades
printf '%s-%s\n' "%{version}" "%{release}" > "%{buildroot}%{_datadir}/%{name}/.release-version"
chmod 0644 "%{buildroot}%{_datadir}/%{name}/.release-version"

# Ensure native GTK4 application entry scripts are executable
for pybin in \
    explorer/aero7_explorer.py \
    taskmgr/aero7_taskmgr.py \
    apps/controlpanel/aero7_control_panel.py \
    apps/photoviewer/aero7_photoviewer.py \
    apps/calc/aero7_calc.py \
    apps/notepad/aero7_notepad.py \
    apps/run/aero7_run.py \
    apps/snipping/aero7_snipping.py \
    apps/gadgets/aero7_gadgets.py \
    apps/shutdown/aero7_shutdown.py; do
    if [ -f "%{buildroot}%{_datadir}/%{name}/${pybin}" ]; then
        chmod 0755 "%{buildroot}%{_datadir}/%{name}/${pybin}"
    fi
done

# User-space one-command activation wrapper (never modifies system files unless --with-gdm is explicitly passed as root)
cat > %{buildroot}%{_bindir}/aero7-glass-setup <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
STAMP_FILE="/usr/share/aero7-glass-suite/.release-version"
if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  cat <<'USAGE'
Usage: aero7-glass-setup [--user <username>] [--with-gdm] [--with-potplayer-mime]
       aero7-glass-setup --uninstall [--user <username>] [--restore-gdm] [--force] [--restore-potplayer-mime]

Activates, refreshes after RPM upgrade, or uninstalls Aero7 Glass Suite for a
desktop user from /usr/share/aero7-glass-suite/.
  --user <name>          Target desktop user (defaults to SUDO_USER or current user)
  --with-gdm             Optional (requires root): install GDM login overlay,
                         aero7-logon@aero7-theme system extension, LogonUI
                         assets, and gdm.d dconf drop-in while recording an
                         immutable .aero7-backup + .aero7-backup.meta snapshot
  --with-potplayer-mime  Optional: link default video MIME types if potplayer-linux
                         is already installed for the user
  --uninstall            Delegate to symmetric user-space rollback (uninstall.sh)
USAGE
  exit 0
fi
if [[ "${1:-}" == "--uninstall" ]]; then
  shift
  exec /usr/share/aero7-glass-suite/uninstall.sh "$@"
fi
if [[ -f "${STAMP_FILE}" ]]; then
  SYS_REL="$(cat "${STAMP_FILE}" 2>/dev/null || true)"
  USER_REL_FILE="${HOME:-}/.config/aero7-glass/.release-version"
  if [[ -n "${SYS_REL}" && -f "${USER_REL_FILE}" ]]; then
    PREV_REL="$(cat "${USER_REL_FILE}" 2>/dev/null || true)"
    if [[ -n "${PREV_REL}" && "${PREV_REL}" != "${SYS_REL}" ]]; then
      echo "[aero7-glass-setup] Refreshing user session payload: ${PREV_REL} -> ${SYS_REL}"
    fi
  fi
fi
exec /usr/share/aero7-glass-suite/install.sh "$@"
EOF
chmod 0755 %{buildroot}%{_bindir}/aero7-glass-setup

# User-space symmetric lossless rollback wrapper
cat > %{buildroot}%{_bindir}/aero7-glass-rollback <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  cat <<'USAGE'
Usage: aero7-glass-rollback [--user <username>] [--restore-gdm] [--force] [--restore-potplayer-mime]

Symmetrically removes user-space Aero7 Glass Suite assets, restores saved
favorite-apps / GSettings / MIME defaults, and optionally restores the stock
GDM gresource backup (skips stale cross-version overwrite unless --force).
USAGE
  exit 0
fi
exec /usr/share/aero7-glass-suite/uninstall.sh "$@"
EOF
chmod 0755 %{buildroot}%{_bindir}/aero7-glass-rollback

%post
if [ "$1" -ge 2 ]; then
  cat <<'EOF'
[aero7-glass-suite] Upgraded clean-room payload in /usr/share/aero7-glass-suite/ (version stamp updated in .release-version).
[aero7-glass-suite] RPM upgrades never mutate user $HOME directories silently.
  To refresh your desktop user session with the upgraded release:
    aero7-glass-setup
  If GDM login overlay is enabled, also refresh it as root:
    sudo aero7-glass-setup --user <username> --with-gdm
  Then log out and log back in to reload GNOME Shell extensions cleanly.
EOF
else
  cat <<'EOF'
[aero7-glass-suite] Installed clean-room assets to /usr/share/aero7-glass-suite/.
  To enable for your desktop user (non-destructive user-space install):
    aero7-glass-setup
  To also enable the optional GDM login overlay (preserves .aero7-backup + .aero7-backup.meta):
    sudo aero7-glass-setup --user <username> --with-gdm
  To roll back cleanly at any time:
    aero7-glass-setup --uninstall
    (or: aero7-glass-rollback)
EOF
fi

%preun
if [ "$1" -eq 0 ]; then
  echo "[aero7-glass-suite] Removing package files from /usr/share/aero7-glass-suite/."
  echo "[aero7-glass-suite] Before uninstalling, run 'aero7-glass-setup --uninstall' (or 'sudo aero7-glass-rollback --user <username> --restore-gdm') to reset user GSettings/GDM cleanly."
fi

%postun
if [ "$1" -eq 0 ]; then
  echo "[aero7-glass-suite] Removed /usr/share/aero7-glass-suite/ without modifying any user home directories."
  echo "[aero7-glass-suite] If a user session was still active, run 'aero7-glass-setup --uninstall' before removal or manually disable aero7-glass@aero7-theme in GNOME Extensions."
fi

%files
%license LICENSE
%doc README.md
%doc INSTALL_GUIDE.md
%doc SETUP_GUIDE.md
# Bundled from docs/RELEASE_NOTES_v1.8.md by packaging/build_release.py
%doc RELEASE_NOTES.md
%{_bindir}/aero7-glass-setup
%{_bindir}/aero7-glass-rollback
%{_datadir}/%{name}/

%changelog
* Mon Dec 14 2026 Aero7 Glass Suite Maintainers <maintainers@aero7-theme.invalid> - 1.8.0-1
- Complete M14 1:1 Windows 7 Classic Desktop Accessories parity and Task Manager
  pixel polish (Tracks A1/A2/A3/A4), concluding the M12-M14 full native-tools
  1:1 visual & interaction parity trilogy
- Photo Viewer & Snipping Tool (M14.1): migrate all menus to Win32MenuPopover,
  restore cardless #EEF3FA Photo Viewer canvas and centered protruding glossy
  blue Slideshow Play orb capsule, tighten Snipping Tool launcher (zero orphan
  wrap, crisp colored Win7 toolbar icons), and add --mode editor CLI preview
- Calculator & Notepad (M14.2): migrate to Win32MenuPopover, stratify 3-tier
  Win7 glass Calculator keys (matte ice-blue memory, luminous white digits,
  dual-half glass operators with amber-gold hover glow), calibrate gradient LCD
  and --mode/--panel CLI (Standard/Scientific/Programmer 64-bit bit grid),
  remove Notepad's duplicate local Aero7DialogWindow, restore minimal Win7
  status bar, and add --dialog find|replace|goto|font CLI flags
- Run, Desktop Gadgets & Shut Down Windows (M14.3): rebuild Run dialog with
  authentic pure-white upper / #F0F0F0 footer split, iconless titlebar, empty-
  entry disabled OK, and Win32MenuPopover history; overhaul Gadgets gallery to
  Win7 translucent glass pagination/search + collapsible details footer and
  --launch-gadget CLI; localize Shut Down Windows banner to zh-CN while
  preserving all 628x310 / #f0f0f0 parity invariants
- Task Manager & M14 Regression Guardrails (M14.4-14.5): preserve permanent
  Aero7 glass frame + Win10 6-tab interior design lock, fix --tab CLI routing,
  migrate all top/context menus to Win32MenuPopover, polish Processes 4-tier
  amber heatmap & sort chevron clearance, snap Performance Cairo grids to 0.5px,
  and add 18 M14 parity tests (167 total unit tests passing; 0 GTK4 CSS issues)

* Mon Dec 14 2026 Aero7 Glass Suite Maintainers <maintainers@aero7-theme.invalid> - 1.7.0-1
- Complete M13 1:1 Windows 7 Ultimate Control Panel full parity (Tracks C1/C2/C3):
  adopt M12 Win32MenuPopover, nav_bar.set_backdrop() inactive glass dimming,
  canonical PAGE_ALIASES/resolve_page_alias() and direct --dialog CLI dispatch
  for region/sound/mouse/deskicons property sheets
- Calibrate Control Panel Home (Category 2x4 48px icons + Large/Small icon grids),
  System (left Win7 aurora vertical banner + 4-color orb + WEI 7.9 + Genuine badge),
  Network and Sharing Center (cardless 3-node horizontal topology), Programs and
  Features (dynamic command bar + 5-column sortable ColumnView + bottom details
  pane), Power Options (cardless radio plans + collapsible additional plans), and
  4-tab Region and Language (intl.cpl) modal built on Aero7PropertySheetDialog
- Refine Personalization hub (all 7 Aero Themes in a single horizontal row + 3
  bottom tiles, strictly no Screen Saver), Desktop Background (hover/checked-only
  checkboxes + 44px picture position preview combo), Window Color (16 beveled
  glass swatches + HSV mixer), simplified 2-column User Accounts with crystal
  glass card, 9x4 flush Change Picture wizard, and Desktop Icon Settings (desk.cpl)
  modal built on Aero7PropertySheetDialog
- Unify 4-tab Sound (mmsys.cpl) and 4-tab Mouse Properties (main.cpl, 15 live
  cursor roles) modals onto Aero7PropertySheetDialog, fix Wayland session
  detection in Display page, refine Default Programs entry hub + 6-category
  association table, and add 15 M13 parity & GTK4 CSS/i18n guard tests (149 total)

* Mon Dec 14 2026 Aero7 Glass Suite Maintainers <maintainers@aero7-theme.invalid> - 1.6.0-1
- Complete M12 1:1 Windows 7 File Explorer & shared Aero7 GTK4 chrome parity
  (Tracks E1/E2/E3): reusable Win32MenuPopover with 28px guttered etched divider,
  Aero7PropertySheetDialog base class, Win7NavBar backdrop dimming, and unified
  Win32 menu/command-bar/propsheet tokens & GTK4 CSS
- Rebuild Aero7 File Explorer with flush 66px Win7 Details Pane (no redundant
  status bar), classic 22px Alt-toggle Menu Bar, 8 view modes + 8-step vertical
  View Slider, dynamic context Command Bar (Computer/Folder/Pictures/Trash),
  hover-reveal navigation pane chevrons, Computer blue group headers & disk
  meters, breadcrumb sibling popovers, and 5-language 288-key i18n
- Upgrade Explorer Properties dialog to 3 Win32 tabs (General/Permissions/Details
  with stdlib image dimension reader), add 2-tab Folder Options dialog, polish
  glass transfer progress & archive helpers, and add 22 M12 parity unit tests
- Rebuild Start Menu All Programs to 1:1 Win7 compact 20px rows and authentic
  Cairo-painted 21px Win7 Aero vertical scrollbar (up/down steppers, 4-stop
  silver/ice-blue gloss thumb, 3 etched 4px-pitch grip bars, Clutter-17 stage
  grab thumb dragging, modal scroll capture & keyboard navigation)
- Install world-readable Aero7-Cursors to /usr/share/icons/Aero7-Cursors and
  configure GDM dconf cursor-theme='Aero7-Cursors' (size 32) with symmetric
  uninstall rollback so login/lock screens display white Win7 cursors; fix
  Clutter-17 notify::allocation signal in logonCore.js

* Mon Dec 14 2026 Aero7 Glass Suite Maintainers <maintainers@aero7-theme.invalid> - 1.5.1-1
- Complete M11.5 pixel-level LogonUI/GDM & Lock Screen visual polish against real
  Windows 7 Ultimate SP1 125% Lock Screen captures (37 authui.dll/imageres.dll
  sprites with 1:1 OSS SVG/Cairo fallbacks)
- Render true 1:1 unscaled 9-slice Win7 RestrictedEdit frames (#11000-#11003,
  281x32px outer / 277x28px pure white interior), circular sky-blue submit orb
  (#12291/#12289/#12290/#12283), pointed Win7 Caps Lock speech balloon, and yellow
  warning icon + PAM auto-reset guard on password error screen
- Add pixel-exact 1px x 21px Win7 blinking caret overlay (530ms SPI_GETCARETBLINKTIME)
  tracked via Clutter.Text.get_cursor_rect(), align Switch User capsule to Win7 125%
  Lock Screen geometry (145x36px, 74-80px vertical gap), and lock windowed 2K displays
  to full 125% DPI density
- Calibrate Explorer, Control Panel, Task Manager, Preferences, and shared Aero7
  window glass bezels from 12px down to exact Win7 9px (7px glass + 1px outer + 1px
  client rim), tighten Explorer/Control Panel top glass navbar to 78-79px, and sync
  Mutter windowGlass.js bezel/header clip constants

* Sun Dec 13 2026 Aero7 Glass Suite Maintainers <maintainers@aero7-theme.invalid> - 1.5.0-1
- Add zero-privilege system GDM extension aero7-logon@aero7-theme sharing a unified
  Win7 LogonUI/AuthUI engine (src/logon/logonCore.js) across GDM and unlock-dialog
  with automatic anti-brick circuit breaker and symmetric --with-gdm / --restore-gdm
- Bypass GNOME lock-screen clock curtain on Super+L to land directly on the Win7
  password prompt; add horizontal Switch User tile wall ([Default User] + [Other User])
  and Win7 Other User 100% transparent empty avatar + dual Username/Password form
- Extract and render 30 Windows 7 authui.dll UIFILE #12400 sprites (with 100% OSS
  Cairo/SVG fallbacks) via true 9-slice Cairo rendering, ruby split power button
  (48+25x35px) + authentic Win32 #F0F0F0 guttered power/a11y menus, and localized
  zh-CN/en white brand watermarks
- Fix Mutter 49 FBO overflow on Start Menu/Taskbar, zero Start Orb vertical click
  shift, eliminate Start Menu right-pane avatar shadow flicker, and strip non-Win7
  theme/effect knobs from Win7-styled extension preferences
- Eliminate GNOME 49 StThemeNode negative-margin uint32 underflow, percentage
  background-size, and comma-separated multi-shadow warnings; expand regression
  suite to 111 passing unit tests

* Sun Dec 13 2026 Aero7 Glass Suite Maintainers <maintainers@aero7-theme.invalid> - 1.4.0-1
- Calibrate 2K@125% taskbar icons to 40x40px and refine Win7 DWM frosted glass blur
  (window-blur-radius=6, taskbar/Start Menu blur-radius=10, enable-glass-transparency sync)
- Overhaul global Win32 widget CSS baseline across tokens, GTK4/GTK3, aero7_chrome.css,
  and controlpanel.css (GroupBox frames, shield scales, compact 24px buttons/dropdowns
  with pan-down arrows, sunken lists, de-cardified pure-white Win7 surfaces)
- Replace long-scroll Sound page with authentic 4-tab Windows 7 Sound Properties modal
  (Playback / Recording / Sounds / Communications) launched directly on Sounds tab from
  Personalization; fit all 7 Aero themes in a single card-free row with 3 vertical bottom tiles
- Refactor Control Panel Home, System (left aurora sidebar), Network (horizontal topology
  with /usr/sbin/ip fallback), Power, Programs (5-column Win7 list), Region, Display,
  and Mouse Properties to match Windows 7 Ultimate SP1 2K@125% captures 1:1
- Calibrate Explorer, Calculator, Notepad, Photo Viewer, Run, Snipping Tool, Gadgets,
  and Task Manager (preserving Aero7 outer frame + Win10 interior lock) plus 1:1 Win7
  Start Menu right-column hover/pressed parity

* Sun Dec 13 2026 Aero7 Glass Suite Maintainers <maintainers@aero7-theme.invalid> - 1.3.0-1
- Complete Windows 7 Ultimate Personalization hub with all 7 Aero themes
  (Windows 7, Architecture, Characters, Landscapes, Nature, Scenes, China),
  My Themes save/delete, and bottom Desktop Background / Window Color / Sounds bar
- Add dedicated Desktop Background subpage (multi-select slideshow, fit options,
  lossless Cancel rollback), Window Color & Appearance subpage (16 Win7 swatches,
  Enable Transparency toggle, Color Intensity, collapsible HSV Color Mixer),
  Desktop Icon Settings modal (5 system icons incl. Network + custom icon overrides),
  standalone Change Your Picture wizard, 7-scheme Sounds page, and 4-tab Mouse Properties modal
- Refine 2K@125% Start Orb (45.5px full-bleed orb, seamless taskbar glass) and
  Start Menu (no redundant header/scrollbar, 0px flush bottom corners, ice-blue search bar,
  Esc capture dismissal, centered crystal avatar frame, etched dividers)
- Replicate 1:1 Windows 7 authui.dll Lock Screen with strict GNOME 47-49 `unlock-dialog`
  session-mode isolation, crystal avatar frame, white password entry + blue submit arrow,
  bottom Ease of Access / white brand watermark / ruby power split button, and unified GDM login

* Sun Dec 13 2026 Aero7 Glass Suite Maintainers <maintainers@aero7-theme.invalid> - 1.2.0-1
- Calibrate entire desktop suite to 2K @ 125% Windows 7 Ultimate visual baseline
  (50px taskbar, 48px Start Orb, 32px wide taskbar icons with crisp active glass,
  510x572 Start Menu + 110x33 shutdown split button, 125px desktop icon grid,
  anti-double-scaling guard for Wayland 1.25x fractional scaling)
- Refine GLSL glass shaders for clear light-smoked taskbar, low-saturation dark
  smoked Start Menu, and distinct active vs inactive window glass + 10px bezels
- Neutralize inactive (:backdrop) window close buttons across GTK4/GTK3/native apps
  and upgrade caption capsules to 34/34/56x25px
- Polish Explorer (80px glass header / 38px command bar / 65px details pane),
  Snipping Tool (336x152 compact launcher + classic help button), and captionless
  628x310 Shut Down Windows dialog with 0px sharp Win7 CBS_DROPDOWNLIST popup
- Fix Start Menu ReferenceError (`largeScale`) and add clean-room Linux RPM build fixes

* Sun Dec 13 2026 Aero7 Glass Suite Maintainers <maintainers@aero7-theme.invalid> - 1.1.0-1
- Add cross-distro EL10 (AlmaLinux 10 / Rocky 10 / CentOS Stream 10) & Fedora 41-43
  conditional dependencies and parameterized aero7_version / aero7_release macro builds
- Support classic Shut Down Windows GTK4 dialog (apps/shutdown/aero7_shutdown.py)
- Add packaging/build_rpm.sh helper for local rpmbuild (-ba) and Fedora COPR SRPM (-bs)

* Sun Dec 13 2026 Aero7 Glass Suite Maintainers <maintainers@aero7-theme.invalid> - 1.0.0-1
- Initial v1.0.0 clean-room EL10 noarch release for AlmaLinux 10 (GNOME 47-49)
- Packages 100% open-source Shell extension, token-compiled themes, 9 native GTK4 apps,
  15/15 procedural XCursors, 29 crystal-glass WAV sounds, and 8 procedural avatars
- Installs strictly under /usr/share/aero7-glass-suite/ with non-destructive
  aero7-glass-setup and aero7-glass-rollback wrappers

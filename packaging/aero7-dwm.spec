%{!?dwm_version: %global dwm_version 1.0.0}
%{!?dwm_release: %global dwm_release 1}

Name:           aero7-dwm
Version:        %{dwm_version}
Release:        %{dwm_release}%{?dist}
Summary:        Clean-room open-source Windows 7 DWM-inspired Wayland compositor for EL10 & Fedora

License:        GPL-3.0-or-later
URL:            https://github.com/goexc/GnomeTheme
Source0:        %{name}-%{version}.tar.gz

BuildRequires:  cargo
BuildRequires:  rust >= 1.85
BuildRequires:  gcc
BuildRequires:  pkgconfig(wayland-server)
BuildRequires:  pkgconfig(wayland-client)
BuildRequires:  pkgconfig(wayland-protocols)
BuildRequires:  pkgconfig(libudev)
BuildRequires:  pkgconfig(libinput)
BuildRequires:  pkgconfig(libseat)
BuildRequires:  pkgconfig(gbm)
BuildRequires:  pkgconfig(egl)
BuildRequires:  pkgconfig(glesv2)
BuildRequires:  pkgconfig(xkbcommon)
BuildRequires:  pkgconfig(pixman-1)
BuildRequires:  pkgconfig(libdrm)
BuildRequires:  pam-devel
BuildRequires:  python3 >= 3.12

Requires:       mesa-libEGL
Requires:       mesa-libGLES
Requires:       libinput
Requires:       libseat
Requires:       libxkbcommon
Requires:       pam
Requires:       xorg-x11-server-Xwayland
Requires:       python3 >= 3.12
Requires:       python3-gobject
Requires:       gtk4
Requires:       cairo
Requires:       pango
Requires:       gdk-pixbuf2
Requires:       xdg-desktop-portal
Requires:       xdg-desktop-portal-gtk

Recommends:     aero7-glass-suite
Recommends:     pipewire
Recommends:     wireplumber
Recommends:     NetworkManager
Recommends:     ibus
Recommends:     ibus-libpinyin
Recommends:     polkit
Recommends:     libcanberra-gtk3

%description
Aero7 DWM is a 100%% clean-room open-source Windows 7 DWM-inspired Wayland
compositor written in Rust on top of Smithay 0.7 for AlmaLinux 10 / EL10
(Rocky Linux 10 / CentOS Stream 10) and Fedora.

It provides native GLES 3.2 multi-pass Dual-Kawase frosted glass, Win7 server-
side window decorations, the aero_dwm_v1 protocol for seamless client frame
extension, an integrated modular Win7 desktop shell (Superbar, Start Menu,
Desktop Icons, Aero Peek, Flip 3D, 2D Alt+Tab, Win+P, system tray & flyouts),
ext-session-lock-v1 PAM lock screen, XWayland rootless support, and an isolated
XDG Desktop Portal backend (xdg-desktop-portal-aero7).

This package coexists cleanly with stock GNOME 47-49 sessions in GDM via an
independent Aero7DWM Wayland session entry and isolated portal descriptors,
without touching gnome-portals.conf, gnome.portal, or any stock GNOME files.
Zero proprietary Microsoft binaries, fonts, icons, or assets are packaged.

%prep
%autosetup -n %{name}-%{version}
if [ ! -f LICENSE ]; then
    cat > LICENSE <<'EOF'
Aero7 DWM — Clean-Room Open-Source License Notice
License: GPL-3.0-or-later (GNU General Public License v3.0 or later)
See https://www.gnu.org/licenses/gpl-3.0.txt for the full license text.
EOF
fi

%build
CARGO_OFFLINE_FLAG=""
if [ -f .cargo/config.toml ]; then
    CARGO_OFFLINE_FLAG="--offline"
fi
cargo build --release --bins --locked ${CARGO_OFFLINE_FLAG} %{?_smp_mflags}

%check
CARGO_OFFLINE_FLAG=""
if [ -f .cargo/config.toml ]; then
    CARGO_OFFLINE_FLAG="--offline"
fi
cargo test --workspace --locked ${CARGO_OFFLINE_FLAG} %{?_smp_mflags}
python3 -m unittest discover -s tests -v

%install
install -d -m 0755 \
    "%{buildroot}%{_bindir}" \
    "%{buildroot}%{_datadir}/wayland-sessions" \
    "%{buildroot}%{_datadir}/xdg-desktop-portal/portals" \
    "%{buildroot}%{_datadir}/dbus-1/services"

# 1. Native Rust compositor, PAM lock screen, and aero_dwm_v1 demo binaries
install -m 0755 target/release/aero7-dwm "%{buildroot}%{_bindir}/aero7-dwm"
install -m 0755 target/release/aero7-dwm-lock "%{buildroot}%{_bindir}/aero7-dwm-lock"
install -m 0755 target/release/aero7-dwm-demo "%{buildroot}%{_bindir}/aero7-dwm-demo"

# 2. Zero-pip Python D-Bus bridge, isolated XDG portal backend, soak harness & GDM session wrapper
install -m 0755 scripts/aero7-dwm-dbus-bridge.py "%{buildroot}%{_bindir}/aero7-dwm-dbus-bridge"
install -m 0755 scripts/xdg-desktop-portal-aero7.py "%{buildroot}%{_bindir}/xdg-desktop-portal-aero7"

sed 's|/usr/local/bin/|%{_bindir}/|g' scripts/soak_test.sh \
    > "%{buildroot}%{_bindir}/aero7-dwm-soak"
chmod 0755 "%{buildroot}%{_bindir}/aero7-dwm-soak"

sed 's|/usr/local/bin/|%{_bindir}/|g' packaging/aero7-dwm-session \
    > "%{buildroot}%{_bindir}/aero7-dwm-session"
chmod 0755 "%{buildroot}%{_bindir}/aero7-dwm-session"

# 3. Independent GDM Wayland session entry and isolated Aero7DWM XDG portal descriptors
sed 's|/usr/local/bin/|%{_bindir}/|g' packaging/aero7-dwm.desktop \
    > "%{buildroot}%{_datadir}/wayland-sessions/aero7-dwm.desktop"
chmod 0644 "%{buildroot}%{_datadir}/wayland-sessions/aero7-dwm.desktop"

install -m 0644 packaging/aero7.portal \
    "%{buildroot}%{_datadir}/xdg-desktop-portal/portals/aero7.portal"
install -m 0644 packaging/aero7dwm-portals.conf \
    "%{buildroot}%{_datadir}/xdg-desktop-portal/aero7dwm-portals.conf"

sed 's|/usr/local/bin/|%{_bindir}/|g' packaging/org.freedesktop.impl.portal.desktop.aero7.service \
    > "%{buildroot}%{_datadir}/dbus-1/services/org.freedesktop.impl.portal.desktop.aero7.service"
chmod 0644 "%{buildroot}%{_datadir}/dbus-1/services/org.freedesktop.impl.portal.desktop.aero7.service"

%post
if [ "$1" -eq 1 ]; then
    cat <<'EOF'
[aero7-dwm] Installed Aero7 DWM Wayland compositor and isolated Aero7DWM session.
  Select "Aero7 DWM (Win7 Glass)" from the GDM session gear menu to launch.
  Stock GNOME sessions and gnome-portals.conf were left completely untouched.
EOF
fi

%postun
if [ "$1" -eq 0 ]; then
    echo "[aero7-dwm] Removed aero7-dwm binaries, Wayland session entry, and isolated Aero7DWM portal descriptors."
fi

%files
%license LICENSE
%doc README.md ROADMAP.md
%{_bindir}/aero7-dwm
%{_bindir}/aero7-dwm-lock
%{_bindir}/aero7-dwm-demo
%{_bindir}/aero7-dwm-dbus-bridge
%{_bindir}/xdg-desktop-portal-aero7
%{_bindir}/aero7-dwm-soak
%{_bindir}/aero7-dwm-session
%{_datadir}/wayland-sessions/aero7-dwm.desktop
%{_datadir}/xdg-desktop-portal/portals/aero7.portal
%{_datadir}/xdg-desktop-portal/aero7dwm-portals.conf
%{_datadir}/dbus-1/services/org.freedesktop.impl.portal.desktop.aero7.service

%changelog
* Thu Dec 17 2026 Aero7 Glass Suite Maintainers <maintainers@aero7-theme.invalid> - 1.0.0-1
- Initial v1.0.0 GA clean-room EL10 & Fedora binary RPM release of aero7-dwm
- Packages Smithay 0.7 Rust compositor (aero7-dwm), ext-session-lock-v1 PAM lock
  screen (aero7-dwm-lock), aero_dwm_v1 companion client (aero7-dwm-demo), D-Bus
  bridge (aero7-dwm-dbus-bridge), isolated portal backend (xdg-desktop-portal-aero7),
  bare-metal endurance harness (aero7-dwm-soak), and session wrapper (aero7-dwm-session)
- Rewrites FHS paths to %{_bindir} and installs isolated Aero7DWM Wayland/portal
  descriptors with zero modification to stock GNOME sessions or gnome-portals.conf

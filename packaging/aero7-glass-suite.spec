Name:           aero7-glass-suite
Version:        1.0.0
Release:        1%{?dist}
Summary:        Clean-room open-source Windows 7 Aero Glass desktop suite for AlmaLinux 10 (GNOME 47-49)

License:        GPL-3.0-or-later
URL:            https://github.com/aero7-glass/aero7-glass-suite
Source0:        %{name}-%{version}-almalinux10.tar.gz

BuildArch:      noarch

BuildRequires:  glib2

Requires:       gnome-shell >= 47
Requires:       python3 >= 3.12
Requires:       python3-gobject
Requires:       gtk4
Requires:       libadwaita
Requires:       librsvg2-tools
Requires:       glib2
Requires:       NetworkManager
Requires:       wireplumber

Recommends:     gnome-shell-extension-user-theme
Recommends:     libcanberra-gtk3
Recommends:     pipewire-utils
Recommends:     xdg-desktop-portal-gnome
Recommends:     fontconfig
Recommends:     desktop-file-utils
Recommends:     gtk-update-icon-cache

%description
Aero7 Glass Suite is a 100%% clean-room open-source Windows 7 Ultimate Aero
Glass desktop experience for AlmaLinux 10 (GNOME Shell 47-49 / Mutter /
Wayland / GTK 4.16 / Libadwaita 1.6 / GTK 3.24).

This package installs the pure open-source release payload into
/usr/share/aero7-glass-suite/ without modifying any stock system files, and
provides user-space setup and rollback commands (/usr/bin/aero7-glass-setup
and /usr/bin/aero7-glass-rollback). Included components:
- GNOME Shell 47-49 frosted-glass compositor extension (GLSL shader, Superbar,
  Start Menu, draggable Desktop Icons, Flip 3D, Aero Peek/Shake/Snap, tray
  flyouts for Volume/Mixer, Network/Wi-Fi, Action Center, Battery, and IBus)
- Token-compiled GTK4/Libadwaita, GTK3, GNOME Shell, and optional GDM themes
- 9 native zero-pip-dependency PyGObject/GTK4 desktop applications (Explorer,
  Aero7-framed Win10 Task Manager, Control Panel, Photo Viewer, Calculator,
  Notepad, Run, Snipping Tool, Desktop Gadgets) with 5-language live i18n
- 100%% original procedural Aero SVG icons, Start Orbs, 2560x1440 aurora
  wallpapers, 15/15 binary XCursor theme, 29 synthesized WAV system sounds,
  and 8 procedural fallback user avatars

Zero proprietary Windows binaries, fonts, icons, or audio files are packaged.

%prep
%autosetup -n %{name}-%{version}

%build
# Pre-compile GSettings schema for the GNOME Shell extension
glib-compile-schemas extension/aero7-glass@aero7-theme/schemas

%install
install -d -m 0755 %{buildroot}%{_datadir}/%{name}
install -d -m 0755 %{buildroot}%{_bindir}

# Install 100% clean-room open-source payload into /usr/share/aero7-glass-suite/
# Never overwrites stock system themes, GDM gresources, or /etc defaults.
for dir in themes icons cursors wallpapers sounds avatars extension explorer taskmgr apps gdm; do
    cp -a "${dir}" %{buildroot}%{_datadir}/%{name}/
done

install -m 0755 install.sh %{buildroot}%{_datadir}/%{name}/install.sh
install -m 0755 uninstall.sh %{buildroot}%{_datadir}/%{name}/uninstall.sh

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
    apps/gadgets/aero7_gadgets.py; do
    chmod 0755 "%{buildroot}%{_datadir}/%{name}/${pybin}"
done

# User-space one-command activation wrapper (never modifies system files unless --with-gdm is explicitly passed as root)
cat > %{buildroot}%{_bindir}/aero7-glass-setup <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  cat <<'USAGE'
Usage: aero7-glass-setup [--user <username>] [--with-gdm] [--with-potplayer-mime]

Activates Aero7 Glass Suite for a desktop user from /usr/share/aero7-glass-suite/.
  --user <name>          Target desktop user (defaults to SUDO_USER or current user)
  --with-gdm             Optional (requires root): patch GDM login screen while
                         creating an immutable .aero7-backup of the stock gresource
  --with-potplayer-mime  Optional: link default video MIME types if potplayer-linux
                         is already installed for the user
USAGE
  exit 0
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
Usage: aero7-glass-rollback [--user <username>] [--restore-gdm] [--restore-potplayer-mime]

Symmetrically removes user-space Aero7 Glass Suite assets, resets modified
GSettings/MIME defaults, and optionally restores the immutable stock GDM backup.
USAGE
  exit 0
fi
exec /usr/share/aero7-glass-suite/uninstall.sh "$@"
EOF
chmod 0755 %{buildroot}%{_bindir}/aero7-glass-rollback

%post
cat <<'EOF'
[aero7-glass-suite] Installed clean-room assets to /usr/share/aero7-glass-suite/.
  To enable for your desktop user (non-destructive user-space install):
    aero7-glass-setup
  To also enable the optional GDM login overlay (preserves immutable .aero7-backup):
    sudo aero7-glass-setup --user <username> --with-gdm
  To roll back cleanly at any time:
    aero7-glass-rollback
EOF

%preun
if [ "$1" -eq 0 ]; then
  echo "[aero7-glass-suite] Removing package files from /usr/share/aero7-glass-suite/."
  echo "[aero7-glass-suite] If not already done, run 'aero7-glass-rollback' (or 'sudo aero7-glass-rollback --user <username> --restore-gdm') before removing to reset user GSettings/GDM."
fi

%files
%license LICENSE
%doc README.md
%doc INSTALL_GUIDE.md
%doc RELEASE_NOTES.md
%{_bindir}/aero7-glass-setup
%{_bindir}/aero7-glass-rollback
%{_datadir}/%{name}/

%changelog
* Sun Dec 13 2026 Aero7 Glass Suite Maintainers <maintainers@aero7-theme.invalid> - 1.0.0-1
- Initial v1.0.0 clean-room EL10 noarch release for AlmaLinux 10 (GNOME 47-49)
- Packages 100% open-source Shell extension, token-compiled themes, 9 native GTK4 apps,
  15/15 procedural XCursors, 29 crystal-glass WAV sounds, and 8 procedural avatars
- Installs strictly under /usr/share/aero7-glass-suite/ with non-destructive
  aero7-glass-setup and aero7-glass-rollback wrappers

Name:           wgestures-linux
Version:        0.1.0
Release:        1%{?dist}
Summary:        Clean-room WGestures 1.8.5.0 mouse gesture suite for GNOME Wayland

License:        GPL-3.0-or-later
URL:            https://github.com/wgestures-linux/wgestures-linux
Source0:        %{name}-%{version}.tar.gz

BuildRequires:  gcc
BuildRequires:  make
BuildRequires:  python3-devel >= 3.12
BuildRequires:  systemd-rpm-macros

Requires:       acl
Requires:       gnome-shell >= 47
Requires:       gtk4 >= 4.14
Requires:       lua-libs >= 5.4
Requires:       python3 >= 3.12
Requires:       python3-gobject
Requires:       systemd-udev
Requires(pre):  shadow-utils
Recommends:     wireplumber
Recommends:     xdg-utils

%{?systemd_requires}

%description
WGestures for Linux is a clean-room open-source 1:1 port of WGestures 1.8.5.0
designed for stock AlmaLinux 10 (GNOME 47-49 Wayland, GTK 4.16, PipeWire).
It combines a Mode A least-privilege C11 evdev/uinput input proxy daemon, a
GNOME Shell Cairo trail/HUD and hot-zone companion extension, a zero-pip
Python 3.12 recognition/command engine with native liblua-5.4.so scripting,
and a light-flat bilingual (zh-CN / en) GTK4 settings UI.

%prep
%autosetup -n %{name}-%{version}

%build
%make_build -C inputd \
    CC="%{__cc}" \
    CFLAGS="%{optflags}" \
    LDFLAGS="%{?__global_ldflags}"

%check
make -C inputd CC="%{__cc}" CFLAGS="%{optflags}" LDFLAGS="%{?__global_ldflags}" test
python3 -m unittest discover -s tests -p "test_*.py" -v
python3 -m unittest discover -s daemon/tests -p "test_*.py" -v

%install
# 1. C11 input proxy daemon, udev rules, systemd system service & uinput autoload
make -C inputd install \
    DESTDIR="%{buildroot}" \
    PREFIX="%{_prefix}" \
    LIBEXECDIR="%{_libexecdir}" \
    SYSTEMD_UNIT_DIR="%{_unitdir}" \
    UDEV_RULES_DIR="%{_udevrulesdir}"

install -d -m 0755 "%{buildroot}%{_modulesloaddir}"
printf 'uinput\n' > "%{buildroot}%{_modulesloaddir}/wgestures-inputd.conf"
chmod 0644 "%{buildroot}%{_modulesloaddir}/wgestures-inputd.conf"

# 2. Python daemon & GTK4 UI packages + wrappers + systemd --user unit
install -d -m 0755 \
    "%{buildroot}%{_bindir}" \
    "%{buildroot}%{_datadir}/wgestures-linux/daemon" \
    "%{buildroot}%{_datadir}/wgestures-linux/ui" \
    "%{buildroot}%{_datadir}/wgestures-linux/assets" \
    "%{buildroot}%{_userunitdir}" \
    "%{buildroot}%{_datadir}/icons/hicolor/scalable/apps" \
    "%{buildroot}%{_datadir}/applications" \
    "%{buildroot}%{_datadir}/gnome-shell/extensions/wgestures-shell@wgestures-linux"

cp -a daemon/wgestures_daemon "%{buildroot}%{_datadir}/wgestures-linux/daemon/"
cp -a ui/wgestures_ui "%{buildroot}%{_datadir}/wgestures-linux/ui/"
cp -a assets/. "%{buildroot}%{_datadir}/wgestures-linux/assets/"
cp -a shell-extension/wgestures-shell@wgestures-linux/. \
    "%{buildroot}%{_datadir}/gnome-shell/extensions/wgestures-shell@wgestures-linux/"

find "%{buildroot}%{_datadir}/wgestures-linux" -type d -name '__pycache__' -exec rm -rf {} +
find "%{buildroot}%{_datadir}/wgestures-linux" -type f -name '*.pyc' -delete

install -m 0755 daemon/bin/wgestures-daemon "%{buildroot}%{_bindir}/wgestures-daemon"
install -m 0755 ui/bin/wgestures-ui "%{buildroot}%{_bindir}/wgestures-ui"

sed "s|@DAEMON_EXEC@|%{_bindir}/wgestures-daemon|g" \
    daemon/wgestures-daemon.service.in \
    > "%{buildroot}%{_userunitdir}/wgestures-daemon.service"
chmod 0644 "%{buildroot}%{_userunitdir}/wgestures-daemon.service"

install -m 0644 assets/icons/wgestures-logo.svg \
    "%{buildroot}%{_datadir}/icons/hicolor/scalable/apps/wgestures-linux.svg"

sed \
    -e "s|@WGESTURES_UI_BIN@|%{_bindir}/wgestures-ui|g" \
    -e "s|@WGESTURES_ICON@|wgestures-linux|g" \
    assets/org.wgestures.Linux.desktop.tmpl \
    > "%{buildroot}%{_datadir}/applications/org.wgestures.Linux.desktop"
chmod 0644 "%{buildroot}%{_datadir}/applications/org.wgestures.Linux.desktop"

%pre
getent group wgestures-input >/dev/null || groupadd -r wgestures-input
getent passwd wgestures-input >/dev/null || \
    useradd -r -g wgestures-input -d / -s /sbin/nologin \
    -c "WGestures Input Proxy Daemon" wgestures-input
exit 0

%post
%systemd_post wgestures-inputd.service
%systemd_user_post wgestures-daemon.service
if [ -x /usr/bin/udevadm ]; then
    /usr/bin/udevadm control --reload-rules >/dev/null 2>&1 || :
    /usr/bin/udevadm trigger --action=change --subsystem-match=misc --sysname-match=uinput >/dev/null 2>&1 || :
    /usr/bin/udevadm trigger --action=change --subsystem-match=input >/dev/null 2>&1 || :
fi
if [ "$1" -eq 1 ]; then
    cat <<'EOF'
[wgestures-linux] Installed Mode A input proxy, GNOME Shell bridge, daemon, and GTK4 UI.
  To enable system input proxy and your desktop user session:
    sudo systemctl enable --now wgestures-inputd.service
    systemctl --user enable --now wgestures-daemon.service
    gnome-extensions enable wgestures-shell@wgestures-linux
EOF
fi

%preun
%systemd_preun wgestures-inputd.service
%systemd_user_preun wgestures-daemon.service

%postun
%systemd_postun_with_restart wgestures-inputd.service
%systemd_user_postun_with_restart wgestures-daemon.service
if [ "$1" -eq 0 ]; then
    if [ -x /usr/bin/setfacl ]; then
        /usr/bin/setfacl -x u:wgestures-input /dev/uinput /dev/input/event* >/dev/null 2>&1 || :
    fi
    if [ -x /usr/bin/udevadm ]; then
        /usr/bin/udevadm control --reload-rules >/dev/null 2>&1 || :
        /usr/bin/udevadm trigger --action=change --subsystem-match=misc --sysname-match=uinput >/dev/null 2>&1 || :
        /usr/bin/udevadm trigger --action=change --subsystem-match=input >/dev/null 2>&1 || :
    fi
    echo "[wgestures-linux] Removed system service, udev rules, and uinput/evdev ACLs."
    echo "[wgestures-linux] User config (~/.config/wgestures-linux) and system account 'wgestures-input' are preserved."
fi

%files
%doc README.md docs/CHARTER.md docs/FEATURE_SPEC.md
%{_libexecdir}/wgestures-inputd
%{_unitdir}/wgestures-inputd.service
%{_udevrulesdir}/99-wgestures-inputd.rules
%{_modulesloaddir}/wgestures-inputd.conf
%{_bindir}/wgestures-daemon
%{_bindir}/wgestures-ui
%{_userunitdir}/wgestures-daemon.service
%{_datadir}/wgestures-linux/
%{_datadir}/icons/hicolor/scalable/apps/wgestures-linux.svg
%{_datadir}/applications/org.wgestures.Linux.desktop
%{_datadir}/gnome-shell/extensions/wgestures-shell@wgestures-linux/

%changelog
* Sun Dec 13 2026 WGestures Linux Maintainers <maintainers@wgestures-linux.org> - 0.1.0-1
- Initial AlmaLinux 10 (EL10) release with Mode A inputd, GNOME Shell 47-49 bridge,
  Python 3.12 12-command daemon + Lua 5.4 sandbox, and light-flat bilingual GTK4 UI.

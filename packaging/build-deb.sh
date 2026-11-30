#!/usr/bin/env bash
# Gera dist/headset-battery.deb. Uso: packaging/build-deb.sh
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
version=$(python3 -m headset_battery version)
root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT

mkdir -p "$root"/{DEBIAN,usr/bin,usr/share/headset-battery,usr/share/applications,usr/lib/systemd/user,usr/share/doc/headset-battery}
cp -r headset_battery "$root/usr/share/headset-battery/"
find "$root" -name __pycache__ -prune -exec rm -rf {} +
cp LICENSE "$root/usr/share/doc/headset-battery/copyright"

cat > "$root/usr/bin/headset-battery" <<'EOF'
#!/bin/sh
PYTHONPATH=/usr/share/headset-battery exec /usr/bin/python3 -m headset_battery "$@"
EOF
cat > "$root/usr/lib/systemd/user/headset-battery.service" <<'EOF'
[Unit]
Description=Monitor de bateria do headset
PartOf=graphical-session.target
After=graphical-session.target

[Service]
ExecStart=/usr/bin/headset-battery daemon
Restart=on-failure
RestartSec=10
Nice=10

[Install]
WantedBy=graphical-session.target
EOF
cat > "$root/usr/share/applications/io.github.HeadsetBattery.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Bateria do headset
Comment=Consumo e autonomia do headset
Exec=sh -c "systemctl --user start headset-battery; exec headset-battery window"
Icon=audio-headset
Categories=Utility;
StartupNotify=true
EOF
cat > "$root/DEBIAN/control" <<EOF
Package: headset-battery
Version: $version
Section: utils
Priority: optional
Architecture: all
Depends: python3 (>= 3.11), python3-gi, gir1.2-gtk-4.0 (>= 4.12), gir1.2-adw-1 (>= 1.4), pulseaudio-utils
Recommends: headsetcontrol (>= 4.3), gnome-shell-extension-appindicator
Maintainer: hugobsan <52300054+hugobsan@users.noreply.github.com>
Homepage: https://github.com/hugobsan/headset-battery
Description: Monitor de bateria do headset MCHOSE V9 Pro na bandeja
 Percentual, consumo por hora, autonomia estimada, histórico de recargas
 e alertas de bateria baixa, usando o HeadsetControl.
EOF
cat > "$root/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if [ "$1" = configure ]; then
    systemctl --global enable headset-battery.service || true
fi
EOF
cat > "$root/DEBIAN/prerm" <<'EOF'
#!/bin/sh
set -e
if [ "$1" = remove ]; then
    systemctl --global disable headset-battery.service || true
fi
EOF
chmod 755 "$root"/DEBIAN/{postinst,prerm} "$root/usr/bin/headset-battery"
chmod 755 "$root"
chmod -R u=rwX,go=rX "$root/usr"
mkdir -p dist
dpkg-deb --root-owner-group --build "$root" dist/headset-battery.deb

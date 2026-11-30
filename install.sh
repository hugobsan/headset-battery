#!/usr/bin/env bash
# Instala para o usuário atual (sem sudo). Uso: ./install.sh [--uninstall]
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
unit=~/.config/systemd/user/headset-battery.service
desktop=~/.local/share/applications/io.github.HeadsetBattery.desktop

if [[ "${1:-}" == --uninstall ]]; then
  systemctl --user disable --now headset-battery.service || true
  rm -f "$unit" "$desktop"
  systemctl --user daemon-reload
  echo "Removido. O histórico continua em ~/.local/share/headset-battery"
  exit
fi

command -v headsetcontrol >/dev/null || { echo "Instale o headsetcontrol primeiro."; exit 1; }
/usr/bin/python3 -c 'import gi; gi.require_version("Adw", "1")' ||
  { echo "Faltam dependências: sudo apt install python3-gi gir1.2-adw-1"; exit 1; }

mkdir -p "$(dirname "$unit")" "$(dirname "$desktop")"
cat > "$unit" <<EOF
[Unit]
Description=Monitor de bateria do headset
PartOf=graphical-session.target
After=graphical-session.target

[Service]
WorkingDirectory=$PWD
ExecStart=/usr/bin/python3 -m headset_battery daemon
Restart=on-failure
RestartSec=10
Nice=10

[Install]
WantedBy=graphical-session.target
EOF
cat > "$desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Bateria do headset
Comment=Consumo e autonomia do headset
Exec=sh -c "systemctl --user start headset-battery; cd '$PWD' && exec /usr/bin/python3 -m headset_battery window"
Icon=audio-headset
Categories=Utility;
StartupNotify=true
EOF
systemctl --user daemon-reload
systemctl --user enable headset-battery.service
systemctl --user restart headset-battery.service
echo "Instalado: ícone na bandeja e início automático ativados."

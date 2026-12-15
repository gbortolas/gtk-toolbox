#!/usr/bin/env bash
# install.sh — instala o wallpaper-slideshow em nível de usuário (~/.local).
# Idempotente: pode rodar de novo depois de atualizar o projeto.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
BIN_DIR="$HOME/.local/bin"
APP_DIR="$HOME/.local/share/applications"
SYS_DIR="$HOME/.config/systemd/user"
CONF_DIR="$HOME/.config/wallpaper-slideshow"

mkdir -p "$BIN_DIR" "$APP_DIR" "$SYS_DIR" "$CONF_DIR"

install -m 0755 "$HERE/bin/wallpaper-slideshow"     "$BIN_DIR/"
install -m 0755 "$HERE/bin/wallpaper-slideshow-ui"  "$BIN_DIR/"
install -m 0644 "$HERE/data/wallpaper-slideshow-ui.desktop" "$APP_DIR/"
install -Dm 0644 "$HERE/data/icons/wallpaper-slideshow.svg" \
        "$HOME/.local/share/icons/hicolor/scalable/apps/wallpaper-slideshow.svg"
install -m 0644 "$HERE/systemd/wallpaper-slideshow.service" "$SYS_DIR/"
install -m 0644 "$HERE/systemd/wallpaper-slideshow.timer"   "$SYS_DIR/"

# config padrão só na primeira instalação (não sobrescreve a do usuário)
if [[ ! -f "$CONF_DIR/config" ]]; then
  printf 'WALLPAPER_DIR="$HOME/Pictures/wallpapers"\n' > "$CONF_DIR/config"
fi

command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$APP_DIR" || true

export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
systemctl --user daemon-reload
systemctl --user enable --now wallpaper-slideshow.timer

echo "✓ wallpaper-slideshow instalado"
echo "  - abra 'Wallpaper Slideshow' no menu de apps para configurar"
echo "  - config: $CONF_DIR/config"
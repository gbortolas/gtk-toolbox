#!/usr/bin/env bash
# uninstall.sh — remove o wallpaper-slideshow (mantém ~/.config/wallpaper-slideshow)
set -uo pipefail

rm -f "$HOME/.local/bin/wallpaper-slideshow" \
      "$HOME/.local/bin/wallpaper-slideshow-ui" \
      "$HOME/.local/share/applications/wallpaper-slideshow-ui.desktop" \
      "$HOME/.local/share/icons/hicolor/scalable/apps/wallpaper-slideshow.svg" \
      "$HOME/.config/systemd/user/wallpaper-slideshow.service" \
      "$HOME/.config/systemd/user/wallpaper-slideshow.timer"

systemctl --user disable --now wallpaper-slideshow.timer 2>/dev/null || true
systemctl --user daemon-reload
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$HOME/.local/share/applications" || true

echo "✓ removido (a config em ~/.config/wallpaper-slideshow foi mantida — apague à mão se quiser)"
#!/usr/bin/env bash
# install.sh — instala o gtk-toolbox (wallpaper-slideshow) em nível de usuário.
# Sem sudo: unidades systemd de usuário (~/.config/systemd/user) não exigem root.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
exec "$HERE/wallpaper-slideshow/install.sh"
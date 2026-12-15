#!/usr/bin/env bash
# install.sh — instalador de uma linha do gtk-toolbox (wallpaper-slideshow)
#
#   ./install.sh          instala via .deb (pede sudo; builda o .deb se preciso)
#   ./install.sh --user   instala em ~/.local, sem sudo
#
# Em máquina nova: git clone <repo> && cd gtk-toolbox && ./install.sh
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
cd "$HERE"

MODE="deb"
case "${1:-}" in
  --user) MODE="user" ;;
  "") ;;
  *) echo "uso: $0 [--user]" >&2; exit 2 ;;
esac

# ---- modo usuário (sem sudo) ----
if [[ "$MODE" == "user" ]]; then
  exec ./wallpaper-slideshow/install.sh
fi

# ---- modo .deb (com sudo) ----
DEB="$(ls dist/wallpaper-slideshow_*_all.deb 2>/dev/null | sort -V | tail -1 || true)"
if [[ -z "$DEB" ]]; then
  echo "→ .deb não encontrado em dist/, buildando…"
  make deb >/dev/null
  DEB="$(ls dist/wallpaper-slideshow_*_all.deb | sort -V | tail -1)"
fi

if ! command -v apt >/dev/null 2>&1; then
  echo "→ apt não encontrado; usando dpkg"
  sudo -v
  sudo dpkg -i "./$DEB"
  sudo apt-get install -f -y >/dev/null   # garante dependências
else
  echo "→ instalando $DEB (vai pedir a senha do sudo)"
  sudo -v   # pede a senha antes de qualquer coisa
  sudo apt install -y "./$DEB"
fi

echo
echo "✓ wallpaper-slideshow instalado"
echo "  - o timer já foi ativado pelo postinst do pacote"
echo "  - abra 'Wallpaper Slideshow' no menu de apps para configurar"
echo "  - testar agora: wallpaper-slideshow (troca na hora) ou journalctl --user -u wallpaper-slideshow"
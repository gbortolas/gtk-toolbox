#!/usr/bin/env bash
# build-deb.sh <versão> — monta o pacote .deb do wallpaper-slideshow em ../../dist/
set -euo pipefail

VERSION="${1:-1.0.0}"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
ROOT_DIR="$(cd "$HERE/.." && pwd)"
DIST="$ROOT_DIR/dist"
PKG="$DIST/deb-root"

rm -rf "$PKG"
mkdir -p "$PKG/DEBIAN" \
         "$PKG/usr/bin" \
         "$PKG/usr/share/applications" \
         "$PKG/usr/share/icons/hicolor/scalable/apps" \
         "$PKG/lib/systemd/user"

install -m 0755 "$HERE/bin/wallpaper-slideshow"    "$PKG/usr/bin/"
install -m 0755 "$HERE/bin/wallpaper-slideshow-ui" "$PKG/usr/bin/"
install -m 0644 "$HERE/data/wallpaper-slideshow-ui.desktop" "$PKG/usr/share/applications/"
install -m 0644 "$HERE/data/icons/wallpaper-slideshow.svg" \
        "$PKG/usr/share/icons/hicolor/scalable/apps/wallpaper-slideshow.svg"
install -m 0644 "$HERE/systemd/wallpaper-slideshow.service" "$PKG/lib/systemd/user/"
install -m 0644 "$HERE/systemd/wallpaper-slideshow.timer"   "$PKG/lib/systemd/user/"
# no .deb o binário vai pra /usr/bin, não pra ~/.local/bin
sed -i 's|^ExecStart=.*|ExecStart=/usr/bin/wallpaper-slideshow|' \
    "$PKG/lib/systemd/user/wallpaper-slideshow.service"

cat > "$PKG/DEBIAN/control" <<EOF
Package: wallpaper-slideshow
Version: $VERSION
Section: utils
Priority: optional
Architecture: all
Depends: python3, python3-gi, gir1.2-gtk-3.0, gir1.2-gdkpixbuf-2.0, gsettings-desktop-schemas
Maintainer: gbortolas <gbortolas@users.noreply.github.com>
Description: Slideshow de wallpapers para GNOME sem extensao
 Troca o wallpaper por uma imagem aleatoria de uma pasta configuravel,
 agendado por systemd user timer. Nenhum codigo roda dentro do
 gnome-shell: o desktop nao trava por causa disso.
EOF

# postinst: ativa o timer do usuário automaticamente quando a instalação
# acontece via sudo numa sessão gráfica ativa (caso normal). Silencioso
# quando não dá (headless, sem sessão) — nesse caso é 1 comando manual.
cat > "$PKG/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
U="${SUDO_USER:-$(logname 2>/dev/null || echo root)}"
[ "$U" = "root" ] && exit 0
UID_N=$(id -u "$U" 2>/dev/null) || exit 0
RT="/run/user/$UID_N"
[ -d "$RT" ] || exit 0
export XDG_RUNTIME_DIR="$RT"
export DBUS_SESSION_BUS_ADDRESS="unix:path=$RT/bus"
systemctl --user enable --now wallpaper-slideshow.timer >/dev/null 2>&1 ||
  systemctl --user enable wallpaper-slideshow.timer >/dev/null 2>&1 || true
exit 0
EOF
chmod 0755 "$PKG/DEBIAN/postinst"

mkdir -p "$DIST"
dpkg-deb --build --root-owner-group "$PKG" "$DIST/wallpaper-slideshow_${VERSION}_all.deb"
echo "✓ gerado: $DIST/wallpaper-slideshow_${VERSION}_all.deb"
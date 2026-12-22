#!/usr/bin/env bash
# build-deb.sh <versão> — monta o pacote .deb do wallpaper-slideshow
# em ../dist/. Precisa só de dpkg-deb (e gzip); appstreamcli é opcional.
set -euo pipefail

VERSION="${1:-3.0.0}"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
ROOT_DIR="$(cd "$HERE/.." && pwd)"
DIST="$ROOT_DIR/dist"
PKG="$DIST/deb-root"
APP_ID="dev.gbortolas.wallpaper-slideshow"

rm -rf "$PKG"
mkdir -p "$PKG/DEBIAN" \
         "$PKG/usr/bin" \
         "$PKG/usr/share/applications" \
         "$PKG/usr/share/metainfo" \
         "$PKG/usr/share/icons/hicolor/scalable/apps" \
         "$PKG/usr/share/doc/wallpaper-slideshow" \
         "$PKG/lib/systemd/user"

install -m 0755 "$HERE/bin/wallpaper-slideshow"    "$PKG/usr/bin/"
install -m 0755 "$HERE/bin/wallpaper-slideshow-ui" "$PKG/usr/bin/"
install -m 0644 "$HERE/data/wallpaper-slideshow-ui.desktop" \
        "$PKG/usr/share/applications/wallpaper-slideshow-ui.desktop"
install -m 0644 "$HERE/data/metainfo/$APP_ID.metainfo.xml" \
        "$PKG/usr/share/metainfo/$APP_ID.metainfo.xml"
install -m 0644 "$HERE/data/icons/wallpaper-slideshow.svg" \
        "$PKG/usr/share/icons/hicolor/scalable/apps/wallpaper-slideshow.svg"
install -m 0644 "$HERE/systemd/wallpaper-slideshow.service" "$PKG/lib/systemd/user/"
install -m 0644 "$HERE/systemd/wallpaper-slideshow.timer"   "$PKG/lib/systemd/user/"

# ---- changelog Debian (gzip, como todo pacote de respeito) ----
cat > "$PKG/usr/share/doc/wallpaper-slideshow/changelog" <<EOF
wallpaper-slideshow ($VERSION) jammy; urgency=medium

  * UI GTK4 + libadwaita: galeria de thumbnails, preview grande e
    preferências (pasta, intervalo, modo, timer) — zero lógica própria,
    tudo via CLI.
  * Core CLI Python único: apply, set, status, list, set-dir, set-mode,
    set-interval, enable, disable, migrate.
  * Migração 2.x automática: config, estado, service unit legada e
    bins de ~/.local/bin (backup em config/legacy-bin).
  * AppStream metainfo + changelog.
  * postinst/postrm: systemctl roda como o usuário via setpriv — root
    falando com o bus de outro usuário toma EPERM no systemd 249.
  * UI: GSK_RENDERER=cairo por padrão — o renderer GL do GTK 4.6 + DRI3
    deixa títulos/subtitles e o chip do preview sem desenho.
  * UI: thumbs 2.5× mais rápidos (8 workers, decode no tamanho-alvo) e
    cache em disco (~2 ms por thumb na 2ª abertura); poller de 150ms
    re-ancora a sidebar quando o pop-shell redimensiona a janela.

 -- gbortolas <gbortolas@users.noreply.github.com>  $(date -R)
EOF
gzip -9nf "$PKG/usr/share/doc/wallpaper-slideshow/changelog"

# ---- control ----
cat > "$PKG/DEBIAN/control" <<EOF
Package: wallpaper-slideshow
Version: $VERSION
Section: utils
Priority: optional
Architecture: all
Depends: python3, python3-gi, gir1.2-gtk-4.0, gir1.2-adw-1,
 gir1.2-gdkpixbuf-2.0, gsettings-desktop-schemas
Maintainer: gbortolas <gbortolas@users.noreply.github.com>
Homepage: https://github.com/gbortolas/gtk-toolbox
Description: Slideshow de wallpapers para GNOME sem extensão do shell
 Troca o wallpaper por uma imagem aleatória (ou em sequência) de uma
 pasta configurável, agendado por systemd user timer. Nenhum código
 roda dentro do gnome-shell: o desktop não trava por causa dele.
 Acompanha interface GTK4/libadwaita com galeria, preview e
 preferências, e migra setups 2.x automaticamente.
EOF

# ---- postinst: liga o timer do usuário quando há sessão gráfica ----
# apt via sudo → SUDO_USER; PackageKit (duplo clique) → sessão ativa do
# seat0. Headless: silencioso, é 1 comando manual.
# O systemctl roda COMO O USUÁRIO (setpriv): root apontando pro runtime
# de outro usuário toma EPERM do bus no systemd 249 (pkexec/dpkg).
cat > "$PKG/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
desktop_user() {
  U="${SUDO_USER:-}"
  if [ -z "$U" ] || [ "$U" = "root" ]; then
    U="$(loginctl list-sessions --no-legend 2>/dev/null |
          awk '$3 == "seat0" && $2 != "root" {print $2; exit}')"
  fi
  [ -n "$U" ] && [ "$U" != "root" ] || U="$(logname 2>/dev/null || true)"
  [ "$U" != "root" ] && [ -n "$U" ] || return 1
  printf '%s' "$U"
}
U="$(desktop_user)" || exit 0
UID_N=$(id -u "$U" 2>/dev/null) || exit 0
RT="/run/user/$UID_N"
[ -d "$RT" ] || exit 0
user_systemctl() {
  if command -v setpriv >/dev/null 2>&1; then
    setpriv --reuid="$UID_N" --regid="$UID_N" --clear-groups \
      env XDG_RUNTIME_DIR="$RT" \
          DBUS_SESSION_BUS_ADDRESS="unix:path=$RT/bus" \
      systemctl --user "$@"
  else
    XDG_RUNTIME_DIR="$RT" DBUS_SESSION_BUS_ADDRESS="unix:path=$RT/bus" \
      systemctl --user "$@"
  fi
}
user_systemctl daemon-reload
user_systemctl enable --now wallpaper-slideshow.timer >/dev/null 2>&1 ||
  user_systemctl enable wallpaper-slideshow.timer >/dev/null 2>&1 || true
exit 0
EOF
chmod 0755 "$PKG/DEBIAN/postinst"

# ---- postrm: desliga o timer ao remover (no upgrade, o postinst religa) ----
cat > "$PKG/DEBIAN/postrm" <<'EOF'
#!/bin/sh
set -e
case "$1" in
  remove|disappearse|failed-upgrade|abort-install|abort-upgrade) ;;
  remove|purge)
    U="${SUDO_USER:-}"
    [ -n "$U" ] && [ "$U" != "root" ] || \
      U="$(loginctl list-sessions --no-legend 2>/dev/null |
            awk '$3 == "seat0" && $2 != "root" {print $2; exit}')"
    [ -n "$U" ] || exit 0
    UID_N=$(id -u "$U" 2>/dev/null) || exit 0
    RT="/run/user/$UID_N"
    [ -d "$RT" ] || exit 0
    user_systemctl() {
      if command -v setpriv >/dev/null 2>&1; then
        setpriv --reuid="$UID_N" --regid="$UID_N" --clear-groups \
          env XDG_RUNTIME_DIR="$RT" \
              DBUS_SESSION_BUS_ADDRESS="unix:path=$RT/bus" \
          systemctl --user "$@"
      else
        XDG_RUNTIME_DIR="$RT" DBUS_SESSION_BUS_ADDRESS="unix:path=$RT/bus" \
          systemctl --user "$@"
      fi
    }
    user_systemctl disable --now wallpaper-slideshow.timer >/dev/null 2>&1 || true
    ;;
esac
exit 0
EOF
chmod 0755 "$PKG/DEBIAN/postrm"

mkdir -p "$DIST"
dpkg-deb --build --root-owner-group "$PKG" "$DIST/wallpaper-slideshow_${VERSION}_all.deb"

# ---- validação AppStream (aviso, não bloqueia) ----
if command -v appstreamcli >/dev/null 2>&1; then
  if vout=$(appstreamcli validate "$PKG/usr/share/metainfo/$APP_ID.metainfo.xml" 2>&1); then
    echo "✓ metainfo válido (appstreamcli)"
  else
    echo "! metainfo com avisos (não bloqueante):"
    printf '%s\n' "$vout" | sed 's/^/    /' | head -10 || true
  fi
fi
echo "✓ gerado: $DIST/wallpaper-slideshow_${VERSION}_all.deb"
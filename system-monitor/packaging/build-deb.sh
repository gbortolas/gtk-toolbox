#!/usr/bin/env bash
# build-deb.sh <versão> — monta o pacote .deb do system-monitor
# em ../dist/. Precisa só de dpkg-deb (e gzip); appstreamcli é opcional.
#
# Diferenças vs. wallpaper-slideshow:
#   - sem systemd: o monitor não tem serviço, é sob demanda;
#   - sem postinst/postrm: só arquivos (desktop, metainfo, ícone);
#   - a UI chama o `system-monitor` do /usr/bin (find_cli no PATH).
set -euo pipefail

VERSION="${1:-1.0.0}"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
ROOT_DIR="$(cd "$HERE/.." && pwd)"
DIST="$ROOT_DIR/dist"
PKG="$DIST/deb-root"
APP_ID="dev.gbortolas.system-monitor"

rm -rf "$PKG"
mkdir -p "$PKG/DEBIAN" \
         "$PKG/usr/bin" \
         "$PKG/usr/share/applications" \
         "$PKG/usr/share/metainfo" \
         "$PKG/usr/share/icons/hicolor/scalable/apps" \
         "$PKG/usr/share/doc/system-monitor"

install -m 0755 "$HERE/bin/system-monitor"     "$PKG/usr/bin/"
install -m 0755 "$HERE/bin/system-monitor-ui"  "$PKG/usr/bin/"
install -m 0644 "$HERE/data/system-monitor-ui.desktop" \
        "$PKG/usr/share/applications/system-monitor-ui.desktop"
install -m 0644 "$HERE/data/metainfo/$APP_ID.metainfo.xml" \
        "$PKG/usr/share/metainfo/$APP_ID.metainfo.xml"
install -m 0644 "$HERE/data/icons/system-monitor.svg" \
        "$PKG/usr/share/icons/hicolor/scalable/apps/system-monitor.svg"

# ---- changelog Debian (gzip, como todo pacote de respeito) ----
cat > "$PKG/usr/share/doc/system-monitor/changelog" <<EOF
system-monitor ($VERSION) jammy; urgency=medium

  * Core CLI Python único (stdlib pura): sample, watch (stream de 1
    linha JSON/s), processes (CPU% por delta de /proc), kill --signal.
  * UI GTK4 + libadwaita: aba Recursos com gráficos cairo (CPU por
    core, RAM, rede), cards de CPU/memória/rede/temperaturas/discos e
    aba Processos com ColumnView, busca, ordenação e kill com
    confirmação.
  * Adw 1.1.7 (Pop!_OS 22.04) não tem NENHUM dialog (Adw.MessageDialog
    exige 1.2, AlertDialog 1.4): o kill usa o Gtk.MessageDialog do
    GTK 4.6 com o heading no message area (sem set_text no 4.6).
  * UI força GSK_RENDERER=cairo por padrão (labels do renderer GL do
    GTK 4.6 + DRI3 somem no glyph atlas).
  * ColumnView do 4.6: colunas com largura fixa (natural width dos
    cmdlines ia a 34 mil px), botão de kill sem foco (rebuild rolava o
    item focado pra tela) e célula 40x40.
  * AppStream metainfo + changelog.

 -- gbortolas <gbortolas@users.noreply.github.com>  $(date -R)
EOF
gzip -9nf "$PKG/usr/share/doc/system-monitor/changelog"

# ---- control ----
cat > "$PKG/DEBIAN/control" <<EOF
Package: system-monitor
Version: $VERSION
Section: utils
Priority: optional
Architecture: all
Depends: python3, python3-gi, gir1.2-gtk-4.0, gir1.2-adw-1
Maintainer: gbortolas <gbortolas@users.noreply.github.com>
Homepage: https://github.com/gbortolas/gtk-toolbox
Description: Monitor de sistema para GNOME sem extensão do shell
 Gráficos em tempo real de CPU (por core), memória, rede e discos,
 temperaturas e lista de processos com filtro, ordenação e kill
 com confirmação. Toda a leitura (/proc, /sys) vive no CLI
 system-monitor; a interface GTK4/libadwaita conversa com ele via
 watch --json. Nenhum código roda dentro do gnome-shell.
EOF

# ---- ícone de sistema (atualiza o cache de ícones, sem bloquear) ----
# hicolor é o padrão do Pop; gtk-update-icon-cache é best-effort.
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -q -f /usr/share/icons/hicolor 2>/dev/null || true
fi

mkdir -p "$DIST"
dpkg-deb --build --root-owner-group "$PKG" "$DIST/system-monitor_${VERSION}_all.deb"

# ---- validação AppStream (aviso, não bloqueia) ----
if command -v appstreamcli >/dev/null 2>&1; then
  if vout=$(appstreamcli validate "$PKG/usr/share/metainfo/$APP_ID.metainfo.xml" 2>&1); then
    echo "✓ metainfo válido (appstreamcli)"
  else
    echo "! metainfo com avisos (não bloqueante):"
    printf '%s\n' "$vout" | sed 's/^/    /' | head -10 || true
  fi
fi
echo "✓ gerado: $DIST/system-monitor_${VERSION}_all.deb"
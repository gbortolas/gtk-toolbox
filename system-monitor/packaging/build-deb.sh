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

  * 1.2 — página de visão geral com 7 cartões clicáveis (CPU,
    memória, rede, discos, GPU, temperaturas, processos); sub-nav
    de Recursos em pílulas (geral/cpu/mem/net/disks/gpu/temps),
    cada seção com rolagem própria.
  * Navegação: Ctrl+1..7 pulam entre sub-páginas, Ctrl+8 vai a
    Processos; menu "Ir para…" com ação parameterizada win.goto.
  * Persistência: sub-página, modo de visualização e tamanho da
    janela sobrevivem ao fechar (config.json + do_destroy).
  * Processos: busca também por PID (substring), botão de
    expandir/recolher tudo na árvore (ícone acompanha o estado),
    seta de ordem desenhada no item ativo do dropdown via factory
    (model estável — set_model no meio do notify corria segfault).
  * CPU heat: hover mostra o núcleo sob a faixa com valor atual e
    mín/máx do histórico; tooltip destacado no crosshair.
  * GPU: chart de potência (W) com escala que persegue o pico e %
    na barra de VRAM; amdgpu lê power1_average (mW → W).
  * Header: chip de load average + uptime (human_uptime).
  * Tema claro/escuro nos charts: grade, rótulos e tooltips
    seguem o Adw.StyleManager e repintam na troca.
  * i18n: auditoria do catálogo pt-BR (menu Sobre, tooltips da
    árvore/iface/ordem, contador de processos).
  * 1.1 — schema 1 no watch/sample: frequência por núcleo (freq_cur/
    freq_max), buffers/cached da memória, temps NVMe indexadas,
    read_mbs/write_mbs/util_pct por disco, filtro de interfaces de
    rede ruidosas (lo/veth/br-*/docker/…) e processes --order.
  * Chart 2.0: eixo Y com formatação por chart, easing de escala,
    curva Catmull-Rom, gradiente, crosshair com tooltip no hover,
    modos stacked (memória) e mirror (rede rx/tx em torno do zero).
  * CPU: núcleos reais + modos Total|Cores|Heat + chart de frequência.
  * Memória empilhada app/cache/disponível + faixa de swap.
  * Rede espelhada com seletor de interface; discos com chart de I/O,
    %util e barra de uso; card de GPU (nvidia-smi → amdgpu sysfs).
  * Processos: coluna STATE, ordem estável por PID, seleção
    preservada, menu de contexto (matar/KILL/copiar PID e cmdline),
    atalhos (/, Delete, F5, Esc), janela de detalhes (details PID),
    árvore hierárquica por ppid com colapsar/expandir.
  * App: guard de janela única no activate, menu GMenu, AboutDialog,
    chips de status no headerbar e persistência em
    ~/.config/system-monitor/config.json (aba, modo, ordenação…).
  * Robustez: supervisor do pipe watch com reconexão e backoff,
    badge "sem dados" e StatusPage com retry quando o CLI some.
  * 1.0 — core CLI stdlib (sample/watch/processes/kill), UI GTK4 +
    libadwaita com gráficos cairo, ColumnView com kill confirmado.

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
 Gráficos em tempo real de CPU (por núcleo + frequência), memória
 empilhada com swap, rede espelhada por interface, discos com I/O e
 %util, GPUs NVIDIA/AMD, temperaturas e processos com árvore,
 detalhes e kill confirmado. Toda a leitura (/proc, /sys) vive no
 CLI system-monitor; a interface GTK4/libadwaita conversa com ele
 via watch --json. Nenhum código roda dentro do gnome-shell.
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
#!/usr/bin/env bash
# build-appimage.sh <versão> — monta o AppImage do wallpaper-slideshow em ../../dist/
# Baixa o appimagetool na primeira execução (cache em packaging/.cache/).
set -euo pipefail

VERSION="${1:-1.0.0}"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
ROOT_DIR="$(cd "$HERE/.." && pwd)"
DIST="$ROOT_DIR/dist"
CACHE="$HERE/packaging/.cache"
ARCH="$(uname -m)"
TOOL="$CACHE/appimagetool-$ARCH"

mkdir -p "$CACHE" "$DIST"

if [[ ! -x "$TOOL" ]]; then
  echo "→ baixando appimagetool ($ARCH)…"
  case "$ARCH" in
    x86_64)  URL="https://github.com/AppImage/AppImageKit/releases/download/continuous/appimagetool-x86_64.AppImage" ;;
    aarch64) URL="https://github.com/AppImage/AppImageKit/releases/download/continuous/appimagetool-aarch64.AppImage" ;;
    *) echo "arquitetura $ARCH não suportada" >&2; exit 1 ;;
  esac
  curl -fL "$URL" -o "$TOOL"
  chmod +x "$TOOL"
fi

APPDIR="$DIST/WallpaperSlideshow.AppDir"
rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/bin" "$APPDIR/usr/share/icons/hicolor/scalable/apps"

install -m 0755 "$HERE/bin/wallpaper-slideshow"    "$APPDIR/usr/bin/"
install -m 0755 "$HERE/bin/wallpaper-slideshow-ui" "$APPDIR/usr/bin/"
install -m 0644 "$HERE/data/wallpaper-slideshow-ui.desktop" "$APPDIR/wallpaper-slideshow-ui.desktop"
ln -sf wallpaper-slideshow-ui.desktop "$APPDIR/wallpaper-slideshow.desktop"
install -m 0644 "$HERE/data/icons/wallpaper-slideshow.svg" \
        "$APPDIR/wallpaper-slideshow.svg"
install -m 0644 "$HERE/data/icons/wallpaper-slideshow.svg" \
        "$APPDIR/usr/share/icons/hicolor/scalable/apps/wallpaper-slideshow.svg"

cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
export PATH="$HERE/usr/bin:$PATH"
exec "$HERE/usr/bin/wallpaper-slideshow-ui" "$@"
EOF
chmod +x "$APPDIR/AppRun"

OUT="$DIST/WallpaperSlideshow-${VERSION}-$(uname -m).AppImage"
export ARCH="${ARCH:-$(uname -m)}"
# sem FUSE no host? extraímos e rodamos o appimagetool via --appimage-extract-and-run
if "$TOOL" --appimage-extract-and-run "$APPDIR" "$OUT" 2>/dev/null || \
   "$TOOL" "$APPDIR" "$OUT"; then
  chmod +x "$OUT"
  echo "✓ gerado: $OUT"
else
  echo "falha ao montar o AppImage" >&2
  exit 1
fi
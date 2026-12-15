# gtk-toolbox

Coleção de utilitários GTK para o desktop Linux, cada um em seu próprio subdiretório.
Objetivo: instalar, manter e empacotar apps de usuário sem depender de arquivos soltos.

## Apps

| App | Descrição |
|-----|-----------|
| [wallpaper-slideshow](wallpaper-slideshow/) | Troca o wallpaper do GNOME por uma imagem aleatória de uma pasta, agendado por systemd user timer. **Sem extensão** — zero código dentro do gnome-shell. |

## Instalação

### Uma linha (recomendado)

```bash
git clone https://github.com/gbortolas/gtk-toolbox.git
cd gtk-toolbox
./install.sh          # builda o .deb se preciso, pede sudo e instala
./install.sh --user   # ou instala em ~/.local, sem sudo
```

### Usuário (qualquer distro com Python 3 + GTK3)

```bash
cd wallpaper-slideshow
./install.sh        # instala em ~/.local (user-level, sem sudo)
./uninstall.sh      # remove
```

### Pacote .deb (Ubuntu / Debian / Pop!_OS)

```bash
make deb            # gera dist/wallpaper-slideshow_<versão>_all.deb
sudo apt install ./dist/wallpaper-slideshow_*_all.deb
# pronto: o postinst ativa o timer automaticamente (sessão gráfica ativa).
# Se instalou em ambiente headless, ative na mão:
#   systemctl --user enable --now wallpaper-slideshow.timer
```

### AppImage (qualquer distro, sem instalar)

```bash
make appimage       # baixa o appimagetool na primeira vez
chmod +x dist/WallpaperSlideshow-*.AppImage
./dist/WallpaperSlideshow-*.AppImage
```

> Nota: o AppImage empacota os nossos scripts, mas usa o Python/GTK3 do sistema
> (requer `python3-gi` + `gir1.2-gtk-3.0` no host — presente por padrão em
> Ubuntu/Pop/Debian/Fedora). Bundlar o runtime completo fica pro roadmap.

## Configuração

- `~/.config/wallpaper-slideshow/config` — `WALLPAPER_DIR="caminho"` (pasta das imagens)
- `~/.config/systemd/user/wallpaper-slideshow.timer` — intervalo (`OnUnitActiveSec`)
- UI gráfica: app **Wallpaper Slideshow** no menu de aplicações

## Roadmap

- [ ] Flatpak (distribuição via flathub)
- [ ] CI no GitHub Actions (build de deb + AppImage a cada tag)
- [ ] mais apps na caixa de ferramentas
# gtk-toolbox

Coleção de utilitários GTK para o desktop Linux, cada um em seu próprio subdiretório.
Objetivo: instalar, manter e empacotar apps de usuário sem depender de arquivos soltos.

## Apps

| App | Descrição |
|-----|-----------|
| [wallpaper-slideshow](wallpaper-slideshow/) | Troca o wallpaper do GNOME por uma imagem aleatória de uma pasta, agendado por systemd user timer. **Sem extensão** — zero código dentro do gnome-shell. |

## Instalação

Um jeito só, sem sudo, em nível de usuário (`~/.local`):

```bash
git clone https://github.com/gbortolas/gtk-toolbox.git
cd gtk-toolbox
./install.sh        # copia scripts, cria e ativa o timer systemd
```

Para remover: `./wallpaper-slideshow/uninstall.sh`

> Unidades systemd de **usuário** (`~/.config/systemd/user`) não precisam de
> sudo — só unidades de sistema (`/etc/systemd/system`) exigiriam root.

### Formatos de distribuição (opcional)

`make deb` e `make appimage` geram pacotes para quem preferir instalar sem
clonar o repo — os binários já prontos estão nas [releases do GitHub](https://github.com/gbortolas/gtk-toolbox/releases).

## Configuração

- `~/.config/wallpaper-slideshow/config` — `WALLPAPER_DIR="caminho"` (pasta das imagens)
- `~/.config/systemd/user/wallpaper-slideshow.timer` — intervalo (`OnUnitActiveSec`)
- UI gráfica: app **Wallpaper Slideshow** no menu de aplicações

## Roadmap

- [ ] Flatpak (distribuição via flathub)
- [ ] CI no GitHub Actions (build de deb + AppImage a cada tag)
- [ ] mais apps na caixa de ferramentas
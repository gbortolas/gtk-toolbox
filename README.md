# gtk-toolbox

Coleção de utilitários GTK para o desktop Linux. Hoje: **wallpaper-slideshow**.

## wallpaper-slideshow

Troca o wallpaper do GNOME por uma imagem aleatória (ou em sequência) de uma
pasta, agendado por systemd user timer. **Sem extensão do gnome-shell** —
nenhum código roda dentro do shell, então o desktop não trava por causa dele.

## Instalação (um jeito só: o .deb)

Duplo clique no `.deb` (ou `sudo apt install ./wallpaper-slideshow_*.deb`).
O instalador pede a senha **uma vez** — é do formato: dpkg escreve em
`/usr`, caminho de sistema. Depois disso não precisa de mais nada: o postinst
ativa o timer do usuário automaticamente.

```bash
# builds (precisa só de dpkg-deb):
make deb        # gera dist/wallpaper-slideshow_<versão>_all.deb
make test       # checagem de sintaxe
```

## Desinstalação

```bash
sudo apt remove wallpaper-slideshow
```

## Configuração

Tudo em nível de usuário, sem sudo:

- `~/.config/wallpaper-slideshow/config` — `WALLPAPER_DIR` (pasta das imagens)
  e `WALLPAPER_MODE` (`shuffle` ou `sequential`)
- `~/.config/wallpaper-slideshow/state` — última imagem aplicada (modo sequencial)
- `~/.config/systemd/user/wallpaper-slideshow.timer` — override de intervalo
  (criado pelo app ao aplicar um intervalo novo)
- App **Wallpaper Slideshow** no menu de apps: preview atual/próxima, pasta,
  intervalo com unidade (segundos/minutos/horas), modo, ativar/desativar

## Notas

- O timer roda como **systemd de usuário** (`~/.config/systemd/user`), por isso
  a instalação em si é a única parte que exige root.
- Se a instalação foi feita em ambiente headless (sem sessão gráfica), o
  postinst não consegue ativar o timer; nesse caso rode uma vez:
  `systemctl --user enable --now wallpaper-slideshow.timer`
- Logs: `journalctl --user -u wallpaper-slideshow`
- Se você tinha a instalação antiga em `~/.local` (a via `install.sh`, que
  saiu do repo), remova as cópias antes de instalar o .deb, senão elas
  continuariam tendo precedência no PATH:
  `rm ~/.local/bin/wallpaper-slideshow ~/.local/bin/wallpaper-slideshow-ui`
# gtk-toolbox

Coleção de utilitários GTK para o desktop Linux. Hoje: **wallpaper-slideshow**.

<p align="center">
  <img src="wallpaper-slideshow/docs/screenshot-3.0.png" alt="Wallpaper Slideshow 3.0" width="640">
</p>

## wallpaper-slideshow

Troca o wallpaper do GNOME/Pop!_OS por uma imagem de uma pasta (aleatório ou
sequencial), agendado por **systemd user timer**. **Sem extensão do
gnome-shell** — nenhum código roda dentro do shell, então o desktop não trava
por causa do slideshow.

Toda a lógica vive num CLI Python único (`wallpaper-slideshow`); a interface
GTK4/libadwaita conversa com ele via `status --json`, `list --json` e os
subcomandos de ação.

## Instalação (um jeito só: o .deb)

Duplo clique no `.deb` (ou `sudo apt install ./wallpaper-slideshow_*.deb`).
O instalador pede a senha **uma vez** — é do formato: dpkg escreve em
`/usr`, caminho de sistema. O postinst liga o timer do usuário
automaticamente quando há sessão gráfica ativa.

```bash
# builds (precisa só de dpkg-deb; appstreamcli valida o metainfo se existir):
make deb        # gera dist/wallpaper-slideshow_<versão>_all.deb
make test       # 46 testes unittest + checagem de sintaxe do build
```

Dependências: `python3`, `python3-gi`, `gir1.2-gtk-4.0`, `gir1.2-adw-1`,
`gir1.2-gdkpixbuf-2.0`, `gsettings-desktop-schemas`. A UI usa o
`/usr/bin/python3` do sistema (o que tem `gi`); o CLI é stdlib pura e roda
em qualquer python3.

## Migração 2.x → 3.0

Automática: o primeiro `status`/`list`/`apply` (ou a UI ao abrir) roda o
`migrate`, que faz, em ordem e de forma idempotente:

1. `config` legado (`KEY="value"`) → `config.json`
2. `state` legado (uma linha) → `state.json`
3. service unit do usuário em `~/.config/systemd/user` cujo `ExecStart`
   não é a do pacote → removida (a de `/lib/systemd/user` assume)
4. `wallpaper-slideshow` e `wallpaper-slideshow-ui` de `~/.local/bin`
   → backup em `~/.config/wallpaper-slideshow/legacy-bin/` (o `/usr/bin` assume)

Para ver sem executar: `wallpaper-slideshow migrate --dry-run`.

**Depois de instalar o .deb por cima de um 2.x**, rode uma vez:

```bash
wallpaper-slideshow migrate
systemctl --user daemon-reload
systemctl --user restart wallpaper-slideshow.timer
```

## Uso

**Pela interface** (menu de aplicações → *Wallpaper Slideshow*): galeria de
thumbnails com badge do wallpaper atual (clique aplica na hora), preview
grande, e preferências — pasta, intervalo, modo e troca automática.

**Pelo CLI**:

| Comando | O que faz |
|---|---|
| `wallpaper-slideshow apply` | aplica a próxima imagem (shuffle ou sequência) |
| `wallpaper-slideshow set CAMINHO` | aplica uma imagem específica |
| `wallpaper-slideshow status` | JSON: pasta, modo, atual, próxima, timer |
| `wallpaper-slideshow list` | JSON: imagens da pasta (natural sort) |
| `wallpaper-slideshow set-dir PASTA` | troca a pasta |
| `wallpaper-slideshow set-mode shuffle\|sequential` | troca o modo |
| `wallpaper-slideshow set-interval 45 min` | reescreve o timer (s\|min\|h) |
| `wallpaper-slideshow enable\|disable` | liga/desliga o timer do usuário |
| `wallpaper-slideshow migrate [--dry-run]` | migração 2.x → 3.0 |

## Configuração

`~/.config/wallpaper-slideshow/`:

- `config.json` — `{"version": 1, "dir": "...", "mode": "shuffle"}`
- `state.json` — última imagem aplicada (o "de quem" da sequência)
- `legacy-bin/` — backup dos scripts 2.x, se houve migração

`~/.config/systemd/user/wallpaper-slideshow.timer` — override do timer
(onde o `set-interval` escreve; sem ele, vale o do pacote).

## Desinstalação

```bash
sudo apt remove wallpaper-slideshow   # postrm desliga o timer
```

## Solução de problemas

- **`systemctl --user is-active wallpaper-slideshow.timer` → `failed`**:
  o systemd 249 recusa ligar um timer cuja unit-gatilho não está carregada
  (ex.: service legada removida na migração com o .deb ainda não
  instalado). `systemctl --user daemon-reload && systemctl --user start
  wallpaper-slideshow.timer` depois do .deb instalado resolve.
- **UI não abre pelo menu**: precisa do `/usr/bin/python3` (tem `gi`);
  um `python3` do PATH sem PyGObject (conda etc.) não roda a UI.
- **`next_elapse` vazio no status**: systemd 249 deixa
  `NextElapseUSecRealtime` vazio logo após o start; o CLI cai no
  `Monotonic` — se vier nulo mesmo assim, o timer não está ativo.
- **Labels faltando na UI** (títulos de linha, chip do preview): bug do
  renderer GL do GTK 4.6 com DRI3 — glyph atlas do driver não desenha
  alguns labels. A UI força `GSK_RENDERER=cairo` por padrão
  (`setdefault`); stack sadia pode forçar `GSK_RENDERER=gl` no ambiente.
- **Sidebar larga na abertura**: o pop-shell redimensiona a janela
  depois do map, e neste stack GI nem `size-allocate` nem
  `notify::width` chegam (nem no paned); um poller de 150ms no
  `get_width()` re-ancora a sidebar e re-crop o preview sozinho.
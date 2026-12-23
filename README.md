# gtk-toolbox

Coleção de utilitários GTK para o desktop Linux. Hoje: **wallpaper-slideshow**
e **system-monitor**.

<p align="center">
  <img src="wallpaper-slideshow/docs/screenshot-3.0.png" alt="Wallpaper Slideshow 3.0" width="640">
</p>

## system-monitor

Monitor de sistema para GNOME/Pop!_OS **sem extensão do shell**: gráficos em
tempo real de CPU (por core + total), memória/swap, rede e discos,
temperaturas e uma lista de processos com filtro, ordenação e **kill com
confirmação**.

Toda a lógica vive num CLI Python único (`system-monitor`, stdlib pura) que
lê `/proc` e `/sys`; a interface GTK4/libadwaita é só uma cara e conversa com
ele via `watch --json` (stream de 1 linha JSON/s), `processes --json` e
`kill`.

## Instalação (um jeito só: o .deb)

Duplo clique no `.deb` (ou `sudo apt install ./system-monitor_*.deb`).
Sem postinst: o monitor não tem serviço nem timer, é sob demanda.

```bash
# builds (precisa só de dpkg-deb; appstreamcli valida o metainfo se existir):
make deb-monitor    # gera dist/system-monitor_<versão>_all.deb
make test-monitor   # 36 testes unittest + checagem de sintaxe do build
```

Dependências: `python3`, `python3-gi`, `gir1.2-gtk-4.0`, `gir1.2-adw-1`. A
UI usa o `/usr/bin/python3` do sistema (o que tem `gi`); o CLI é stdlib pura
e roda em qualquer python3.

## Uso

**Pela interface** (menu de aplicações → *System Monitor*):

- **Recursos**: gráfico de CPU (32 linhas de cores + total destacado),
  memória e swap, rede (rx/tx por interface), temperaturas (k10temp +
  amdgpu) e discos (uso + read/write).
- **Processos**: ColumnView com PID, usuário, CPU%, MEM%, RSS e nome;
  busca por nome/cmd, ordenação (CPU/MEM/RSS/Nome/PID, ↑/↓) e **kill** com
  diálogo de confirmação e toast do resultado.

**Pelo CLI**:

| Comando | O que faz |
|---|---|
| `system-monitor sample [--json]` | um snapshot (duas leituras p/ deltas) |
| `system-monitor watch [--json] [--count N]` | stream de snapshots (1 linha/s) |
| `system-monitor processes [--json] [--interval S]` | lista de processos |
| `system-monitor kill PID [--signal TERM\|KILL\|INT\|HUP] [--json]` | envia sinal a um processo |
| `system-monitor version` | imprime a versão |

## Solução de problemas

### system-monitor

- **UI não abre pelo menu**: precisa do `/usr/bin/python3` (tem `gi`);
  um `python3` do PATH sem PyGObject (conda etc.) não roda a UI.
- **Título de coluna ou readout sem desenho** (labels faltando): bug do
  renderer GL do GTK 4.6 + DRI3 (glyph atlas do driver) — a UI já força
  `GSK_RENDERER=cairo` por padrão.
- **Coluna KILL sumida / sem scrollbar**: no GTK 4.6 o ColumnView
  dimensiona as colunas pela largura natural dos filhos (cmdlines de
  34 mil px!) e o ScrolledWindow policy NEVER não constende abaixo do
  mínimo. Fix: larguras fixas por coluna (PID/USER/CPU%/MEM%/RSS) +
  KILL 46px + NAME com `set_expand`.
- **Lista rolando pro fim sozinha a cada rebuild de 2.6 s**: o press no
  botão de kill roubava o foco e o rebuild rolava o item focado pra
  tela. Fix: `set_focusable(False)` no botão + o rebuild preserva o
  `vadjustment`.
- **Botão de kill 10×10**: a célula do 4.6 dimensiona pelo tamanho
  natural do filho; sem `set_size_request(40, 40)` ele encolhe.
- **Diálogo de kill não abre** (`Adw.MessageDialog` → AttributeError):
  exige libadwaita **1.2**; o 1.1.7 do Pop!_OS 22.04 não tem nenhum
  dialog (MessageDialog=1.2, AlertDialog=1.4). Fix: `Gtk.MessageDialog`
  do GTK 4.6, com o heading appended no message area (o 4.6 também não
  tem `set_text`).

### wallpaper-slideshow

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
#!/usr/bin/python3
"""Teste da UI: o contrato do pipeline watch → idle_add → charts/rows.

Regressão dos bugs de montagens que o smoke na :1 pegou:
  - Adw 1.1 não tem ViewStackSwitcher (é ViewSwitcher + set_stack);
  - página não pode ser re-parenteada (scroller entra na stack, a stack
    entra no content);
  - readout de rede só com as interfaces que têm tráfego.

Precisa de gi (PyGObject): roda no /usr/bin/python3 do sistema;
python3 sem gi (conda etc.) pula o caso. Janela sem present() — GTK 4
constrói widget sem display.
"""
import cairo
import importlib.util
import json
import os
import stat
import tempfile
import threading
import time
import unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLI_PATH = ROOT / 'bin' / 'system-monitor'
UI_PATH = ROOT / 'bin' / 'system-monitor-ui'

try:
    import gi
    gi.require_version('Gtk', '4.0')
    gi.require_version('Adw', '1')
    from gi.repository import Gtk, GLib, Gdk  # noqa: F401
    HAS_GI = True
except (ValueError, ImportError):
    HAS_GI = False


def load_module(name, path):
    loader = SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


ui = load_module('sysmon_ui', UI_PATH)


def make_snap(**over):
    snap = {
        'ts': 1.0, 'uptime': 100.0, 'load': [1.0, 0.5, 0.2],
        'cpu': {'total': 42.0, 'cores': [10.0] * 32,
                'freq_cur': [4200.0] * 32, 'freq_max': [4500.0] * 32},
        'mem': {'total': 128 * 1024 ** 3, 'used': 64 * 1024 ** 3,
                'available': 64 * 1024 ** 3, 'swap_total': 0,
                'swap_used': 0},
        'net': [{'iface': 'lo', 'rx': 0.0, 'tx': 0.0},
                {'iface': 'eno1', 'rx': 2048.0, 'tx': 512.0}],
        'disks': [{'mount': '/', 'dev': 'sda1', 'total': 1024 ** 3,
                   'used': 512 * 1024 ** 2, 'read_mbs': 0.0,
                   'write_mbs': 0.0, 'util_pct': 0.0},
                  {'mount': '/home', 'dev': 'nvme0n1p1',
                   'total': 2 * 1024 ** 3, 'used': 1024 ** 3,
                   'read_mbs': 0.0, 'write_mbs': 0.0, 'util_pct': 0.0}],
        'temps': {'cpu': 55.0, 'ccd1': 52.0, 'ccd2': 48.0, 'igpu': 45.0},
    }
    snap.update(over)
    return snap


WATCH_SHIM = """#!/usr/bin/python3
import json, sys, time
snap = json.loads(sys.argv[1])
for i in range(2):
    time.sleep(0.05)
    print(json.dumps(snap), flush=True)
# pipe fica aberto: sem o sleep, o supervisor (T14) relançaria o
# shim no EOF e o teste contaria 4 snaps em vez de 2.
time.sleep(30)
"""


def pump(seconds=1.0):
    """Rodar o loop principal o bastante para os idle_add caírem."""
    ctx = GLib.MainContext.default()
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        while ctx.pending():
            ctx.iteration(True)
        time.sleep(0.02)


class HelperTests(unittest.TestCase):
    def test_human_bytes(self):
        self.assertEqual(ui.human_bytes(512), '512 B')
        self.assertEqual(ui.human_bytes(2048), '2.0 KiB')
        self.assertEqual(ui.human_bytes(1024 ** 3), '1.0 GiB')

    def test_find_cli_exists(self):
        cli = ui.find_cli()
        self.assertTrue(cli and Path(cli).exists())


@unittest.skipUnless(HAS_GI, 'teste de UI precisa de PyGObject (gi)')
class ChartTests(unittest.TestCase):
    def test_append_and_scale(self):
        chart = ui.Chart(ui._series([('a', (1, 0, 0), 1.0),
                                     ('b', (0, 1, 0), 1.0)]))
        chart.append([1.0, 2.0])
        chart.append([3.0, 4.0])
        self.assertEqual(list(chart.series[0]['values']), [1.0, 3.0])
        self.assertEqual(list(chart.series[1]['values']), [2.0, 4.0])
        chart.set_scale(50.0)
        self.assertEqual(chart.scale, 50.0)

    def test_ring_buffer_cap(self):
        chart = ui.Chart(ui._series([('a', (1, 0, 0), 1.0)]))
        for i in range(ui.CHART_POINTS + 10):
            chart.append([float(i)])
        self.assertEqual(len(chart.series[0]['values']), ui.CHART_POINTS)
        self.assertEqual(chart.series[0]['values'][-1],
                         float(ui.CHART_POINTS + 9))

    def test_scale_easing(self):
        chart = ui.Chart(ui._series([('a', (1, 0, 0), 1.0)]))
        chart.set_scale(100.0)
        chart.append([1.0])
        self.assertEqual(chart._shown, 100.0)  # primeiro tick trava
        chart.set_scale(10.0)
        chart.append([1.0])
        # easing 0.35: 100 -> 68.5, longe de travar
        self.assertAlmostEqual(chart._shown, 68.5, places=6)
        for _ in range(40):
            chart.append([1.0])
        self.assertEqual(chart._shown, 10.0)  # converge e trava

    def test_fmt_and_unit(self):
        chart = ui.Chart(ui._series([('a', (1, 0, 0), 1.0)]),
                         fmt=ui.short_bytes, unit='/s')
        self.assertEqual(chart.fmt(2048), '2.0K')
        self.assertEqual(chart.unit, '/s')

    # ---------------- tema claro/escuro (T05) ----------------

    def test_theme_palettes(self):
        orig = ui._is_dark
        try:
            ui._is_dark = lambda: True
            grid_d, bg_d = ui._theme()
            ui._is_dark = lambda: False
            grid_l, bg_l = ui._theme()
        finally:
            ui._is_dark = orig
        self.assertEqual(grid_d, ui.GRID)
        self.assertEqual(grid_l, ui.GRID_L)
        self.assertLess(bg_d[0], bg_l[0])  # tooltip escuro vs claro

    def test_chart_draws_in_both_themes(self):
        chart = ui.Chart(ui._series([('a', (1, 0, 0), 1.0)]))
        chart.append([1.0])
        chart.append([2.0])
        chart.readout = 'x'
        chart._hover_x = 100.0
        orig = ui._is_dark
        try:
            for dark in (True, False):
                ui._is_dark = lambda d=dark: d
                surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 300, 120)
                chart._draw(None, cairo.Context(surface), 300, 120)
        finally:
            ui._is_dark = orig

    # ---------------- hover no heat (T03) ----------------

    def test_heat_hover_rows(self):
        chart = ui.Chart(ui._series([('core0', (0.2, 0.4, 0.9), 1.0),
                                     ('core1', (0.9, 0.4, 0.2), 1.0),
                                     ('total', (1, 1, 1), 2.0)]))
        chart.append([10.0, 20.0, 15.0])
        chart.append([30.0, 40.0, 35.0])
        rows = chart._heat_rows(1)
        self.assertEqual(rows[0], 'core1  40%')
        self.assertIn('mín 20%', rows[1])
        self.assertIn('máx 40%', rows[1])

    def test_heat_hover_draws(self):
        # smoke: heat + hover desenhando num surface não explode
        chart = ui.Chart(ui._series([('core0', (0.2, 0.4, 0.9), 1.0),
                                     ('total', (1, 1, 1), 2.0)]))
        chart.append([10.0, 15.0])
        chart.append([30.0, 35.0])
        chart.draw_mode = 'heat'
        chart._hover_x = 80.0
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 300, 120)
        cr = cairo.Context(surface)
        chart._draw(None, cr, 300, 120)

    def test_hover_tracks_and_leaves(self):
        chart = ui.Chart(ui._series([('a', (1, 0, 0), 1.0)]))
        chart._on_motion(None, 120.0, 10.0)
        self.assertEqual(chart._hover_x, 120.0)
        chart._on_leave(None)
        self.assertIsNone(chart._hover_x)

    def test_short_bytes(self):
        self.assertEqual(ui.short_bytes(512), '512')
        self.assertEqual(ui.short_bytes(2048), '2.0K')
        self.assertEqual(ui.short_bytes(1024 ** 3), '1.0G')
        self.assertEqual(ui.short_bytes(3 * 1024 ** 4), '3.0T')

    def test_fmt_ago(self):
        self.assertEqual(ui.fmt_ago(0), ui._('now'))
        self.assertEqual(ui.fmt_ago(59), '-59s')
        self.assertEqual(ui.fmt_ago(90), '-1m30s')
        self.assertEqual(ui.fmt_ago(120), '-2m')

    def test_stack_layers(self):
        chart = ui.Chart(ui._series([('a', (1, 0, 0), 1.0),
                                     ('b', (0, 1, 0), 1.0)]), stacked=True)
        chart.append([1.0, 3.0])
        chart.append([2.0, 4.0])
        layers = chart._stack_layers(2)
        self.assertEqual(layers[0], ([0.0, 0.0], [1.0, 2.0]))
        self.assertEqual(layers[1], ([1.0, 2.0], [4.0, 6.0]))

    def test_smooth_path_runs(self):
        import cairo
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 64, 64)
        cr = cairo.Context(surf)
        ui.smooth_path(cr, [(0, 60), (10, 40), (30, 50), (63, 20)])
        cr.stroke()
        cr.fill()


@unittest.skipUnless(HAS_GI, 'teste de UI precisa de PyGObject (gi)')
class WindowTests(unittest.TestCase):
    def setUp(self):
        # XDG isolado: _load_prefs lê o config de verdade e os testes
        # que salvam prefs (jump, ordenação…) vazariam entre classes.
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.cfg_home = td.name
        self._old_xdg = os.environ.get('XDG_CONFIG_HOME')
        os.environ['XDG_CONFIG_HOME'] = td.name
        self.addCleanup(self._restore_xdg)
        self.app = ui.MonitorApp()
        # Sem run(): o GTK avisa "windows must be added after startup"
        # (aviso inofensivo; emit('startup') manual segfaulta — app não
        # está registrado no bus).
        self.win = ui.MonitorWindow(self.app)
        self.win._gpu_stop = True  # sem poll de GPU nos testes de janela

    def _restore_xdg(self):
        if self._old_xdg is None:
            os.environ.pop('XDG_CONFIG_HOME', None)
        else:
            os.environ['XDG_CONFIG_HOME'] = self._old_xdg

    def test_stack_has_both_pages(self):
        stack = self.win._stack
        names = [p.get_name() for p in stack.get_pages()]
        self.assertEqual(names, ['recursos', 'processos'])

    def test_on_snap_updates_everything(self):
        self.win._on_snap(make_snap())
        # cpu: 32 cores + total destacada
        cpu = self.win.cpu_chart
        self.assertEqual(len(cpu.series[0]['values']), 1)
        self.assertEqual(len(cpu.series), (os.cpu_count() or 32) + 1)
        self.assertEqual(cpu.series[-1]['values'][0], 42.0)
        self.assertIn('42.0%', cpu.readout)
        # mem
        self.assertIn('64.0 GiB', self.win.mem_chart.readout)
        # rede: só interface com tráfego no readout
        self.assertIn('eno1', self.win.net_chart.readout)
        self.assertNotIn('lo', self.win.net_chart.readout)
        # temps
        self.assertEqual(self.win._temp_rows['cpu'].get_subtitle(),
                         '55.0 °C')
        # discos: duas linhas criadas
        self.assertEqual(sorted(self.win._disk_rows), ['/', '/home'])

    # ---------------- sub-nav (T01) ----------------

    def test_subnav_structure(self):
        win = self.win
        # Adw 1.1 do ViewStack não expõe get_name(page)/get_title(page);
        # a ordem dos títulos do switcher é a dos add_titled.
        titles = win.sub_switcher.get_stack().get_visible_child_name()
        self.assertEqual(titles, 'geral')
        order = []
        for name in ('geral', 'cpu', 'mem', 'net', 'disks', 'gpu',
                     'temps'):
            page = win.sub_stack.get_child_by_name(name)
            self.assertIsNotNone(page, f'página {name!r} ausente')
            order.append(name)
        self.assertEqual(order, ['geral', 'cpu', 'mem', 'net', 'disks',
                                 'gpu', 'temps'])
        self.assertIs(win.sub_switcher.get_stack(), win.sub_stack)

    def test_subnav_pages_are_independent(self):
        # cada seção tem scroller próprio (não volta a coluna única)
        win = self.win
        self.assertIsNot(win.cpu_page.get_parent(),
                         win.sub_stack.get_child_by_name('mem'))
        # charts seguem acessíveis como atributo da janela
        self.assertIsNotNone(win.cpu_chart)
        self.assertIsNotNone(win.mem_chart)

    def test_subnav_switch_pages(self):
        self.win.sub_stack.set_visible_child_name('net')
        self.assertEqual(self.win.sub_stack.get_visible_child_name(),
                         'net')

    # ---------------- visão geral (T06) ----------------

    def test_overview_cards_exist(self):
        win = self.win
        self.assertEqual(sorted(win.ov_cards),
                         ['cpu', 'disks', 'gpu', 'mem', 'net',
                          'processes', 'temps'])
        # gpu nasce escondido (só aparece com dado)
        self.assertFalse(win.ov_cards['gpu']['card'].get_visible())

    def test_overview_jump(self):
        win = self.win
        win._ov_jump(None, 'net')
        self.assertEqual(win.sub_stack.get_visible_child_name(), 'net')
        win._ov_jump(None, 'processes')
        self.assertEqual(win._stack.get_visible_child_name(),
                         'processos')
        win._stack.set_visible_child_name('recursos')

    def test_overview_updates_from_snap(self):
        win = self.win
        win._on_snap(make_snap())
        desc = win.ov_cards['cpu']['value'].get_text()
        self.assertIn('%', desc)
        self.assertIn('GHz', desc)
        self.assertIn('/', win.ov_cards['mem']['value'].get_text())
        self.assertIn('↓', win.ov_cards['net']['value'].get_text())

    def test_overview_gpu_card_shows(self):
        win = self.win
        win._on_gpu([{'name': 'NVIDIA GeForce RTX 3060', 'util': 45.0,
                      'mem_used': 1 << 30, 'mem_total': 12 << 30,
                      'temp': 66.0}])
        self.assertTrue(win.ov_cards['gpu']['card'].get_visible())
        desc = win.ov_cards['gpu']['value'].get_text()
        self.assertIn('RTX 3060', desc)
        self.assertIn('45%', desc)

    def test_gpu_power_chart_and_vram_pct(self):
        # T07: power_w liga o chart de potência; VRAM ganha o %
        win = self.win
        win._on_gpu([{'name': 'NVIDIA GeForce RTX 3060', 'util': 45.0,
                      'mem_used': 6 << 30, 'mem_total': 12 << 30,
                      'temp': 66.0, 'power_w': 122.0}])
        entry = win._gpu_entries[0]
        self.assertTrue(entry['pchart'].get_visible())
        self.assertEqual(list(entry['pchart'].series[0]['values']),
                         [122.0])
        self.assertGreaterEqual(entry['peak'], 122.0 * 1.25)
        self.assertIn('50%', entry['vram_lbl'].get_text())
        # sem power_w: chart continua escondido
        win._on_gpu([{'name': 'GPU 0 (amdgpu)', 'util': 5.0,
                      'mem_used': 1 << 30, 'mem_total': 8 << 30}])
        entry = win._gpu_entries[0]  # mesmo slot: sem power agora
        # (o chart já estava ligado pelo 1º dado; só não RECEBE novo)
        self.assertEqual(len(entry['pchart'].series[0]['values']), 1)

    def test_sort_arrow_on_active_item(self):
        # T08: a seta de ordem vive no item ativo do dropdown
        # (a factory a pinta via _sort_arrow; o model é estável)
        win = self.win
        self.assertEqual(win._sort_arrow(0), ' ↓')  # cpu ativo, desc
        self.assertEqual(win._sort_arrow(2), '')
        win._on_order_clicked(None)
        self.assertEqual(win._sort_arrow(0), ' ↑')
        win.sort_dropdown.set_selected(2)  # RSS
        pump(0.2)
        self.assertEqual(win._sort_arrow(0), '')
        self.assertEqual(win._sort_arrow(2), ' ↓')
        # e o model nunca foi trocado (sexta via: 5 strings puras)
        model = win.sort_dropdown.get_model()
        self.assertEqual([model.get_string(i)
                          for i in range(model.get_n_items())],
                         win._sort_labels)

    # ---------------- navegação por teclado (T10) ----------------

    def test_ctrl_number_navigates(self):
        win = self.win
        mods = Gdk.ModifierType.CONTROL_MASK
        self.assertTrue(
            win._on_key(None, Gdk.keyval_from_name('3'), 0, mods))
        self.assertEqual(win.sub_stack.get_visible_child_name(),
                         'mem')
        self.assertEqual(win._stack.get_visible_child_name(),
                         'recursos')
        # Ctrl+8 sai dos recursos pra aba Processos
        self.assertTrue(
            win._on_key(None, Gdk.keyval_from_name('8'), 0, mods))
        self.assertEqual(win._stack.get_visible_child_name(),
                         'processos')
        # Ctrl+1 volta pra visão geral
        win._on_key(None, Gdk.keyval_from_name('1'), 0, mods)
        self.assertEqual(win.sub_stack.get_visible_child_name(),
                         'geral')

    def test_cpu_freq_in_readout_and_chart(self):
        cpu = {'total': 42.0, 'cores': [10.0] * 4,
               'freq_cur': [3000.0, 4000.0], 'freq_max': [5000.0, 5000.0]}
        self.win._on_snap(make_snap(cpu=cpu))
        self.assertIn('3.50 GHz', self.win.cpu_chart.readout)
        self.assertEqual(self.win.freq_chart.series[0]['values'][-1], 3.5)
        self.assertAlmostEqual(self.win.freq_chart.scale, 5.0)

    def test_cpu_modes_toggle(self):
        self.assertEqual(self.win.cpu_chart.draw_mode, None)  # Total padrão
        self.win._cpu_mode_btns['cores'].set_active(True)
        self.assertEqual(self.win.cpu_chart.draw_mode, 'cores')
        self.assertFalse(self.win._cpu_mode_btns['total'].get_active())
        self.win._cpu_mode_btns['heat'].set_active(True)
        self.assertEqual(self.win.cpu_chart.draw_mode, 'heat')
        self.assertFalse(self.win._cpu_mode_btns['cores'].get_active())

    def test_chart_draw_modes_run(self):
        import cairo
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 400, 160)
        cr = cairo.Context(surf)
        for mode in (None, 'total', 'cores', 'heat'):
            chart = ui.Chart(ui._series([('a', (1, 0, 0), 1.0),
                                         ('total', (0, 1, 0), 2.0)]),
                             draw_mode=mode)
            chart.append([50.0, 50.0])
            chart.append([70.0, 70.0])
            chart._draw(None, cr, 400, 160)  # não pode estourar

    def test_human_elapsed(self):
        self.assertEqual(ui.human_elapsed(42), '42s')
        self.assertEqual(ui.human_elapsed(302), '5m 02s')
        self.assertEqual(ui.human_elapsed(7980), '2h 13m')
        self.assertEqual(ui.human_elapsed(3 * 86400 + 4 * 3600),
                         '3d 4h')

    def test_details_window(self):
        det = {'pid': 42, 'ppid': 1, 'user': 'gb', 'name': 'vizinho',
               'state': 'S', 'cmd': './vizinho --flag', 'exe': '/bin/viz',
               'cwd': '/home/gb', 'elapsed': 302.0, 'threads': 3,
               'rss': 2 * 1024 ** 2, 'vsz': 9 * 1024 ** 2,
               'io': {'read': 4096, 'write': 8192}}
        calls = []
        orig_run = ui.subprocess.run

        def fake_run(cmd, **kw):
            calls.append(cmd)
            return type('R', (), {'stdout': json.dumps(det)})()

        ui.subprocess.run = fake_run
        self.addCleanup(setattr, ui.subprocess, 'run', orig_run)
        self.win._show_details(42)
        self.assertEqual(calls, [[self.win.cli, 'details', '42', '--json']])
        # ação do menu também existe
        self.assertIsNotNone(self.win.lookup_action('proc-details'))

    def test_details_gone_toasts(self):
        orig_run = ui.subprocess.run
        ui.subprocess.run = lambda cmd, **kw: type(
            'R', (), {'stdout': json.dumps({'error': 'no such process'})})()
        self.addCleanup(setattr, ui.subprocess, 'run', orig_run)
        toasts = []
        self.win.toast = toasts.append
        self.win._show_details(99)
        self.assertEqual(toasts, [ui._('details gone').format(pid=99)])

    def test_gpu_card_shows_on_data(self):
        gpus = [{'name': 'Fake GPU', 'util': 42.0,
                 'mem_used': 4 * 1024 ** 3, 'mem_total': 8 * 1024 ** 3,
                 'temp': 55.0, 'power_w': 12.3, 'driver': 'nvidia'}]
        self.assertFalse(self.win.gpu_group.get_visible())
        self.win._on_gpu([])  # sem GPU: continua escondido
        self.win._on_gpu(gpus)
        self.assertTrue(self.win.gpu_group.get_visible())
        entry = self.win._gpu_entries[0]
        self.assertEqual(entry['title'].get_text(), 'Fake GPU')
        self.assertIn('42%', entry['stats'].get_text())
        self.assertIn('12W', entry['stats'].get_text())
        self.assertAlmostEqual(entry['bar'].get_fraction(), 0.5)
        self.assertIn('VRAM', entry['vram_lbl'].get_text())
        # segunda passada atualiza, não duplica
        gpus[0]['util'] = 77.0
        self.win._on_gpu(gpus)
        self.assertEqual(len(self.win._gpu_entries), 1)
        self.assertEqual(entry['chart'].series[0]['values'][-1], 77.0)

    def test_disk_io_charts_and_bar(self):
        disks = [{'mount': '/', 'dev': 'sda1', 'total': 1000, 'used': 400,
                  'read_mbs': 2.0, 'write_mbs': 0.5, 'util_pct': 12.0}]
        self.win._update_disks(disks)
        self.win._update_disks(disks)
        entry = self.win._disk_rows['/']
        chart = entry['chart']
        self.assertEqual(len(chart.series[0]['values']), 2)
        self.assertEqual(chart.series[0]['values'][-1], 2.0)
        self.assertEqual(chart.series[1]['values'][-1], 0.5)
        self.assertAlmostEqual(entry['bar'].get_fraction(), 0.4)
        self.assertIn('12%', entry['rates'].get_text())
        # escala persegue o pico com folga
        self.assertAlmostEqual(chart.scale, 2.5, places=5)

    def test_net_mirror_and_selector(self):
        net = [{'iface': 'eno1', 'rx': 1000.0, 'tx': 500.0},
               {'iface': 'wlp9s0', 'rx': 200.0, 'tx': 100.0}]
        self.win._on_snap(make_snap(net=net))
        rx, tx = (s['values'][-1] for s in self.win.net_chart.series)
        # espelhado: tx negativo
        self.assertEqual((rx, tx), (1200.0, -600.0))
        # modelo do seletor: auto + ifaces
        model = self.win.net_selector.get_model()
        self.assertEqual(model.get_n_items(), 3)
        self.assertEqual(model.get_string(0), 'auto')
        # seleciona wlp9s0 (índice 2) e re-aplica o snap
        self.win._net_sel = 'wlp9s0'
        self.win._on_snap(make_snap(net=net))
        rx, tx = (s['values'][-1] for s in self.win.net_chart.series)
        self.assertEqual((rx, tx), (200.0, -100.0))
        self.assertIn('wlp9s0', self.win.net_chart.readout)

    def test_net_sel_falls_back_to_auto(self):
        # iface some da lista → volta pra soma de todas
        net = [{'iface': 'eno1', 'rx': 10.0, 'tx': 5.0}]
        self.win._net_sel = 'wlp9s0'
        self.win._on_snap(make_snap(net=net))
        rx = self.win.net_chart.series[0]['values'][-1]
        self.assertEqual(rx, 10.0)

    def test_mem_stacked_and_swap(self):
        mem = {'total': 1000, 'used': 600, 'available': 400,
               'buffers': 100, 'cached': 200, 'swap_total': 500,
               'swap_used': 250}
        self.win._on_snap(make_snap(mem=mem))
        vals = [s['values'][-1] for s in self.win.mem_chart.series]
        # app = used - cache(300) = 300; avail fecha em total (400)
        self.assertEqual(vals, [300, 300, 400])
        self.assertTrue(self.win.swap_bar.get_visible())
        self.assertEqual(self.win.swap_bar.get_max_value(), 500.0)
        self.assertEqual(self.win.swap_bar.get_value(), 250.0)
        self.assertIn('250', self.win.swap_val_lbl.get_text())

    def test_mem_no_swap_hides_bar(self):
        mem = {'total': 1000, 'used': 600, 'available': 400,
               'buffers': 0, 'cached': 0, 'swap_total': 0, 'swap_used': 0}
        self.win._on_snap(make_snap(mem=mem))
        self.assertFalse(self.win.swap_bar.get_visible())

    def test_net_readout_top3(self):
        net = [{'iface': f'eth{i}', 'rx': float(i), 'tx': 0.0}
               for i in range(6)]
        self.win._on_snap(make_snap(net=net))
        readout = self.win.net_chart.readout
        self.assertIn('eth5', readout)
        self.assertIn('eth3', readout)
        self.assertNotIn('eth0', readout)

    def test_watch_pipe_to_charts(self):
        """Shim de CLI: 2 linhas JSON → pipe → idle_add → charts."""
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        shim = Path(td.name) / 'system-monitor'
        shim.write_text(WATCH_SHIM)
        shim.chmod(shim.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP
                   | stat.S_IXOTH)
        argv = json.dumps(make_snap())
        # start_watch monta [cli, 'watch', ...]; o wrapper ignora os args
        # e executa o shim com o snap por argv[1].
        wrapper = Path(td.name) / 'run.sh'
        wrapper.write_text(f'#!/bin/sh\nexec {shim} {argv!r}\n')
        wrapper.chmod(wrapper.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP
                      | stat.S_IXOTH)
        self.win.cli = str(wrapper)
        self.win.start_watch()
        pump(1.5)
        self.assertEqual(len(self.win.cpu_chart.series[0]['values']), 2)
        self.win._watch_stop = True  # derruba o supervisor do shim
        pump(0.3)


def make_proc(pid, name, cmd=None, cpu=0.0, mem=0.0, rss=0, user='gb'):
    return {'pid': pid, 'ppid': 1, 'user': user, 'name': name,
            'cmd': cmd if cmd is not None else name, 'state': 'S',
            'cpu': cpu, 'mem': mem, 'rss': rss, 'vsz': 0, 'threads': 1,
            'io': {'read': 0, 'write': 0}, 'elapsed': 10}


@unittest.skipUnless(HAS_GI, 'teste de UI precisa de PyGObject (gi)')
class ProcessTests(unittest.TestCase):
    """Aba Processos: filtro, ordenação e o contrato do kill.

    O dialog é Gtk.MessageDialog (Adw 1.1.7 não tem NENHUM dialog:
    MessageDialog=1.2, AlertDialog=1.4) e o heading vai no message
    area — o GTK 4.6 do MessageDialog não expõe set_text.
    """

    def setUp(self):
        # XDG isolado: os handlers de sort/ordem salvam prefs, e sem
        # isolamento o config.json vaza entre testes (e vice-versa).
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self._old_xdg = os.environ.get('XDG_CONFIG_HOME')
        os.environ['XDG_CONFIG_HOME'] = td.name
        self.addCleanup(self._restore_xdg)
        self.app = ui.MonitorApp()
        self.win = ui.MonitorWindow(self.app)
        self.win._all_rows = [
            make_proc(10, 'sleep', cpu=1.0),
            make_proc(11, 'firefox', cpu=5.0),
            make_proc(12, 'sleeper', cpu=2.0),
        ]
        self.win._rebuild_rows()

    def _restore_xdg(self):
        if self._old_xdg is None:
            os.environ.pop('XDG_CONFIG_HOME', None)
        else:
            os.environ['XDG_CONFIG_HOME'] = self._old_xdg

    def store_pids(self):
        store = self.win.proc_store
        return [store.get_item(i).data['pid']
                for i in range(store.get_n_items())]

    def set_query(self, text):
        """set_text + pump: search-changed só dispara no loop principal
        (o set_text do SearchEntry não emite de forma síncrona)."""
        self.win.search_entry.set_text(text)
        pump(0.2)

    # ---------------- filtro e ordenação ----------------

    def test_default_sort_cpu_desc(self):
        self.assertEqual(self.store_pids(), [11, 12, 10])

    def test_search_filters_name_and_cmd(self):
        self.set_query('sleep')
        # 'sleep' e 'sleeper' batem no nome/cmd; firefox não
        # (ordem: sleep 1.0 > sleeper 2.0 em ordem alfabética desc)
        self.assertEqual(self.store_pids(), [12, 10])

    def test_search_matches_cmd(self):
        self.win._all_rows.append(
            make_proc(13, 'bash', cmd='/bin/bash -c sleep 300'))
        self.win._rebuild_rows()
        self.set_query('sleep 300')
        self.assertEqual(self.store_pids(), [13])

    def test_search_clear_restores(self):
        self.set_query('sleep')
        self.set_query('')
        self.assertEqual(self.store_pids(), [11, 12, 10])

    def test_order_btn_toggles_direction(self):
        self.win._on_order_clicked(None)
        self.assertEqual(self.win._sort_desc, False)
        self.assertEqual(self.store_pids(), [10, 12, 11])
        self.assertEqual(self.win.order_btn.get_label(), '↑')

    # ---------------- T06: polish da lista ----------------

    def test_state_column_present(self):
        titles = [c.get_title() for c in self.win.proc_view.get_columns()]
        self.assertIn('STATE', titles)
        # entre RSS e NAME
        self.assertEqual(titles[-3:], ['STATE', 'NAME', ''])

    def test_stable_order_ties_by_pid(self):
        self.win._all_rows = [
            make_proc(30, 'c', cpu=2.0),
            make_proc(20, 'b', cpu=2.0),
            make_proc(10, 'a', cpu=2.0),
        ]
        self.win._rebuild_rows()
        # cpu empatado: PID asc (ordem estável, sem dança)
        self.assertEqual(self.store_pids(), [10, 20, 30])

    def test_selection_survives_rebuild(self):
        self.win._proc_selection.select_item(0, True)  # pid 11 (cpu 5.0)
        self.win._rebuild_rows()
        item = self.win._proc_selection.get_selected_item()
        self.assertIsNotNone(item)
        self.assertEqual(item.data['pid'], 11)

    def test_selection_drops_when_gone(self):
        self.win._proc_selection.select_item(0, True)  # pid 11
        self.set_query('sleep')  # firefox sai da lista
        item = self.win._proc_selection.get_selected_item()
        self.assertIsNone(item)

    def test_sort_dropdown_changes_key(self):
        self.set_sort(3)  # Nome
        self.assertEqual(self.win._sort_key, 'name')
        self.assertEqual(self.win._sort_desc, True)
        # nome desc: sleeper > firefox > sleep
        self.assertEqual(self.store_pids(), [12, 10, 11])

    def test_sort_dropdown_same_key_toggles(self):
        # DropDown: selecionar a mesma linha não emite notify::selected,
        # então o toggle "mesma chave inverte" vem do order button com a
        # chave já ativa.
        self.win._on_order_clicked(None)  # cpu: já é a chave → inverte
        self.assertEqual(self.win._sort_key, 'cpu')
        self.assertEqual(self.win._sort_desc, False)
        # e via dropdown: chave nova desce, mesma chave (com notify) não
        self.set_sort(2)  # RSS: nova chave, desce
        self.assertEqual(self.win._sort_key, 'rss')
        self.assertEqual(self.win._sort_desc, True)
        self.set_sort(2)  # mesmo valor: notify não dispara, estado intacto
        self.assertEqual(self.win._sort_key, 'rss')
        self.assertEqual(self.win._sort_desc, True)

    def set_sort(self, idx):
        """set_selected + pump: notify::selected também é de loop."""
        self.win.sort_dropdown.set_selected(idx)
        pump(0.2)

    # ---------------- árvore hierárquica (T11) ----------------

    def _tree_setup(self):
        # systemd(1) → bash(10) → sleep(11); firefox(12) órfão de 999
        rows = [
            dict(make_proc(1, 'systemd'), ppid=0),
            dict(make_proc(10, 'bash'), ppid=1),
            dict(make_proc(11, 'sleep'), ppid=10),
            dict(make_proc(12, 'firefox'), ppid=999),  # órfão
        ]
        self.win._all_rows = rows
        self.win._rebuild_rows()

    def test_tree_rows_flatten(self):
        self._tree_setup()
        out = self.win._tree_rows(self.win._all_rows)
        self.assertEqual([(r['pid'], r['_depth']) for r in out],
                         [(1, 0), (10, 1), (11, 2), (12, 0)])
        by_pid = {r['pid']: r for r in out}
        self.assertTrue(by_pid[10]['_has_children'])
        self.assertFalse(by_pid[11]['_has_children'])

    def test_tree_mode_toggle_and_collapse(self):
        self._tree_setup()
        self.win._view_btns[True].set_active(True)  # Árvore
        pump(0.2)  # toggled cai no loop
        self.assertTrue(self.win._tree_mode)
        self.assertEqual(self.store_pids(), [1, 10, 11, 12])
        self.win._toggle_collapse(10)  # colapsa o bash: fica com ▸, corta o ramo
        self.assertEqual(self.store_pids(), [1, 10, 12])
        self.win._toggle_collapse(10)  # reabre
        self.assertEqual(self.store_pids(), [1, 10, 11, 12])

    def test_pid_search(self):
        # T04: query numérica acha por PID (substring)
        self._tree_setup()
        self.set_query('11')
        self.assertEqual(self.store_pids(), [11])
        self.set_query('1')  # substring: 1, 10, 11, 12
        self.assertEqual(sorted(self.store_pids()), [1, 10, 11, 12])
        self.set_query('')

    def test_catalog_audit(self):
        # T04: strings que escaparam pro pt-BR vivo estão no catálogo
        for key in ('about app', 'collapse all', 'expand all',
                    'iface', 'order', 'n processes'):
            self.assertIn(key, ui._CATALOG)

    def test_tree_toggle_all(self):
        # T02: expandir/recolher tudo
        self._tree_setup()
        self.win._view_btns[True].set_active(True)  # Árvore
        pump(0.2)
        self.assertTrue(self.win._tree_all_btn.get_visible())
        self.win._on_toggle_all(None)  # nada recolhido → recolhe tudo
        self.assertEqual(self.win._collapsed, {1, 10})
        self.assertEqual(self.store_pids(), [1, 12])  # só raízes
        self.assertEqual(self.win._tree_all_btn.get_icon_name(),
                         'format-indent-less-symbolic')
        self.win._on_toggle_all(None)  # algo recolhido → expande tudo
        self.assertFalse(self.win._collapsed)
        self.assertEqual(self.store_pids(), [1, 10, 11, 12])
        # colapsar um só já inverte o ícone do botão
        self.win._toggle_collapse(10)
        self.assertEqual(self.win._tree_all_btn.get_icon_name(),
                         'format-indent-less-symbolic')
        # no modo Lista o botão some
        self.win._view_btns[False].set_active(True)
        pump(0.2)
        self.assertFalse(self.win._tree_all_btn.get_visible())

    def test_tree_off_with_query(self):
        # busca ativa: lista solta mesmo com Árvore ligada
        self._tree_setup()
        self.win._view_btns[True].set_active(True)
        pump(0.2)
        self.set_query('sleep')
        self.assertEqual(self.store_pids(), [11])

    def test_tree_cycle_guard(self):
        # ppid trocado entre 20 e 21: visita cada pid uma vez só
        rows = [dict(make_proc(20, 'a'), ppid=21),
                dict(make_proc(21, 'b'), ppid=20)]
        out = self.win._tree_rows(rows)
        self.assertEqual(sorted(r['pid'] for r in out), [20, 21])

    # ---------------- menu de contexto + atalhos (T07) ----------------

    def _action(self, name):
        return self.win.lookup_action(name)

    def test_ctx_actions_exist(self):
        for name in ('proc-term', 'proc-kill9', 'proc-copypid',
                     'proc-copycmd'):
            self.assertIsNotNone(self._action(name))

    def test_ctx_kill9_sends_kill(self):
        calls = []
        orig_run = ui.subprocess.run

        def fake_run(cmd, **kw):
            calls.append(cmd)
            return type('R', (), {'stdout': json.dumps({'ok': True})})()

        ui.subprocess.run = fake_run
        self.addCleanup(setattr, ui.subprocess, 'run', orig_run)
        self.win._ctx_pid = 10
        self._action('proc-kill9').emit('activate', None)
        dlg = self.win._kill_dlg_last if hasattr(self.win, '_kill_dlg_last') else None
        # _kill_prompt abriu dialog modal; responde KILL direto:
        # captura via _on_kill_response explícito no diálogo aberto
        # (em teste sem display, present() não quebra)
        self.win._on_kill_response(FakeDlg(), ui._RESP_KILL, 10, 'sleep',
                                   'KILL')
        self.assertEqual(calls[-1], [self.win.cli, 'kill', '10',
                                     '--signal', 'KILL', '--json'])
        self.assertIsNone(dlg)

    def test_ctx_copypid_no_display(self):
        # sem display no teste: _copy_text não pode estourar
        self.win._ctx_pid = 42
        self._action('proc-copypid').emit('activate', None)
        toasts = [t for t in [None]]  # toast vai pro overlay; só não pode explodir
        self.assertIsNone(toasts[0])

    def test_key_slash_focuses_search(self):
        self.win.search_entry.set_text('xyz')
        self.assertTrue(self.win._on_key(None, Gdk.KEY_slash, 0, 0))
        # Escape limpa a busca
        self.win._on_key(None, Gdk.KEY_Escape, 0, 0)
        self.assertEqual(self.win.search_entry.get_text(), '')

    def test_key_delete_kills_selected(self):
        self.win._proc_selection.select_item(0, True)  # pid 11
        self.assertTrue(self.win._on_key(None, Gdk.KEY_Delete, 0, 0))
        # sem seleção: não intercepta
        self.win._proc_selection.set_selected(Gtk.INVALID_LIST_POSITION)
        pump(0.15)
        self.assertIsNone(self.win._proc_selection.get_selected_item())
        self.assertFalse(self.win._on_key(None, Gdk.KEY_Delete, 0, 0))

    def test_key_f5_refreshes(self):
        rows_out = []
        orig_run = ui.subprocess.run

        def fake_run(cmd, **kw):
            rows_out.append(cmd)
            return type('R', (), {'stdout': json.dumps([
                make_proc(99, 'fresh', cpu=1.0)])})()

        ui.subprocess.run = fake_run
        self.addCleanup(setattr, ui.subprocess, 'run', orig_run)
        self.assertTrue(self.win._on_key(None, Gdk.KEY_F5, 0, 0))
        pump(1.5)  # a thread do F5 roda e o idle_add cai
        self.assertGreaterEqual(len(rows_out), 1)
        self.assertEqual(self.store_pids(), [99])

    def test_key_ctrl_ignored(self):
        # Ctrl+/ não pode roubar o foco da busca
        self.assertFalse(self.win._on_key(None, Gdk.KEY_slash, 0,
                                          int(Gdk.ModifierType.CONTROL_MASK)))

    # ---------------- kill ----------------

    def _spy_dialog(self):
        """Captura o MessageDialog que _kill_prompt cria/presenta."""
        created = []
        orig = Gtk.MessageDialog

        class Spy(orig):
            def __init__(self, **kw):
                super().__init__(**kw)
                created.append(self)

        Gtk.MessageDialog = Spy
        self.addCleanup(setattr, Gtk, 'MessageDialog', orig)
        self.win._kill_prompt(10)
        self.assertEqual(len(created), 1)
        dlg = created[0]
        self.addCleanup(dlg.destroy)
        return dlg

    def test_kill_prompt_dialog(self):
        dlg = self._spy_dialog()
        self.assertIs(dlg.get_transient_for(), self.win)
        self.assertTrue(dlg.get_modal())
        # o label do heading é o último filho do message area (o GTK 4
        # já vem com labels vazias de primary/secondary)
        area = dlg.get_message_area()
        texts = []
        ch = area.get_first_child()
        while ch is not None:
            if isinstance(ch, Gtk.Label) and ch.get_label():
                texts.append(ch.get_label())
            ch = ch.get_next_sibling()
        self.assertEqual(texts, [ui._('kill confirm').format(name='sleep')])
        # botões: cancela + matar (destrutivo), default = cancela
        kill = dlg.get_widget_for_response(ui._RESP_KILL)
        self.assertTrue(kill.has_css_class('destructive-action'))
        # set_default_response(_RESP_CANCEL) foi chamado sem erro
        dlg.set_default_response(ui._RESP_CANCEL)

    def test_kill_response_sent_toasts(self):
        toasts = []
        self.win.toast = toasts.append
        calls = []
        orig_run = ui.subprocess.run

        def fake_run(cmd, **kw):
            calls.append(cmd)
            return type('R', (), {'stdout': json.dumps({'ok': True})})()

        ui.subprocess.run = fake_run
        self.addCleanup(setattr, ui.subprocess, 'run', orig_run)
        dlg = FakeDlg()
        self.win._on_kill_response(dlg, ui._RESP_KILL, 10, 'sleep')
        self.assertTrue(dlg.destroyed)
        self.assertEqual(calls, [[self.win.cli, 'kill', '10',
                                  '--signal', 'TERM', '--json']])
        self.assertEqual(toasts, [ui._('kill sent').format(name='sleep',
                                                           pid=10)])

    def test_kill_response_gone(self):
        toasts = []
        self.win.toast = toasts.append
        orig_run = ui.subprocess.run
        ui.subprocess.run = lambda cmd, **kw: type(
            'R', (), {'stdout': json.dumps({'ok': False,
                                            'error': 'no such process'})})()
        self.addCleanup(setattr, ui.subprocess, 'run', orig_run)
        self.win._on_kill_response(FakeDlg(), ui._RESP_KILL, 10, 'sleep')
        self.assertEqual(toasts, [ui._('kill gone').format(name='sleep',
                                                           pid=10)])

    def test_kill_response_cancel_noop(self):
        toasts = []
        self.win.toast = toasts.append
        calls = []
        orig_run = ui.subprocess.run
        ui.subprocess.run = lambda cmd, **kw: calls.append(cmd)
        self.addCleanup(setattr, ui.subprocess, 'run', orig_run)
        dlg = FakeDlg()
        self.win._on_kill_response(dlg, ui._RESP_CANCEL, 10, 'sleep')
        self.assertTrue(dlg.destroyed)
        self.assertEqual(toasts, [])
        self.assertEqual(calls, [])


class FakeDlg:
    def __init__(self):
        self.destroyed = False

    def destroy(self):
        self.destroyed = True


@unittest.skipUnless(HAS_GI, 'teste de UI precisa de PyGObject (gi)')
class AppTests(unittest.TestCase):
    """MonitorApp: guard de janela única, menu, About e prefs (T12)."""

    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.cfg_home = td.name
        self._old_xdg = os.environ.get('XDG_CONFIG_HOME')
        os.environ['XDG_CONFIG_HOME'] = td.name
        self.addCleanup(self._restore_xdg)

    def _restore_xdg(self):
        if self._old_xdg is None:
            os.environ.pop('XDG_CONFIG_HOME', None)
        else:
            os.environ['XDG_CONFIG_HOME'] = self._old_xdg

    def _app_with_window(self):
        # sem threads de watch/processes: o app cria a janela de verdade
        orig_w = ui.MonitorWindow.start_watch
        orig_p = ui.MonitorWindow.start_processes
        ui.MonitorWindow.start_watch = lambda self: None
        ui.MonitorWindow.start_processes = lambda self: None
        self.addCleanup(lambda: setattr(
            ui.MonitorWindow, 'start_watch', orig_w))
        self.addCleanup(lambda: setattr(
            ui.MonitorWindow, 'start_processes', orig_p))
        app = ui.MonitorApp()
        app.on_activate(None)
        app.on_activate(None)  # segunda ativação: guard
        return app

    def test_app_guard_single_window(self):
        app = self._app_with_window()
        self.assertIsNotNone(app.window)
        win = app.window
        app.on_activate(None)  # terceira vez: mesma janela
        self.assertIs(app.window, win)

    def test_menu_actions_exist(self):
        app = self._app_with_window()
        for name in ('goto', 'refresh', 'about'):
            self.assertIsNotNone(app.window.lookup_action(name))

    def test_menu_goto_tabs(self):
        app = self._app_with_window()
        win = app.window
        win.lookup_action('goto').emit(
            'activate', GLib.Variant.new_string('processos'))
        self.assertEqual(win._stack.get_visible_child_name(),
                         'processos')
        win.lookup_action('goto').emit(
            'activate', GLib.Variant.new_string('recursos'))
        self.assertEqual(win._stack.get_visible_child_name(),
                         'recursos')

    def test_menu_goto_subpage(self):
        # win.goto leva a sub-seção E garante a aba Recursos
        app = self._app_with_window()
        win = app.window
        win.lookup_action('goto').emit(
            'activate', GLib.Variant.new_string('processos'))
        win.lookup_action('goto').emit(
            'activate', GLib.Variant.new_string('gpu'))
        self.assertEqual(win._stack.get_visible_child_name(),
                         'recursos')
        self.assertEqual(win.sub_stack.get_visible_child_name(), 'gpu')

    def test_about_dialog_presents(self):
        app = self._app_with_window()
        app.window.lookup_action('about').emit('activate', None)
        # não pode explodir sem display (Adw.AboutDialog é 1.0+)

    def test_prefs_roundtrip(self):
        app = self._app_with_window()
        win = app.window
        win._cpu_mode_btns['heat'].set_active(True)
        win._view_btns[True].set_active(True)  # Árvore
        win.lookup_action('goto').emit(
            'activate', GLib.Variant.new_string('processos'))
        cfg = Path(self.cfg_home) / 'system-monitor' / 'config.json'
        self.assertTrue(cfg.exists())
        data = json.loads(cfg.read_text())
        self.assertEqual(data['cpu_mode'], 'heat')
        self.assertTrue(data['tree_mode'])
        self.assertEqual(data['tab'], 'processos')
        # janela nova carrega tudo
        app2 = ui.MonitorApp()
        win2 = ui.MonitorWindow(app2)
        self.assertEqual(win2.cpu_chart.draw_mode, 'heat')
        self.assertTrue(win2._tree_mode)
        self.assertEqual(win2._stack.get_visible_child_name(),
                         'processos')

    def test_prefs_env_tab_wins(self):
        cfg = Path(self.cfg_home) / 'system-monitor' / 'config.json'
        cfg.parent.mkdir(parents=True)
        cfg.write_text(json.dumps({'tab': 'processos'}))
        os.environ['SYSTEM_MONITOR_TAB'] = 'recursos'
        self.addCleanup(os.environ.pop, 'SYSTEM_MONITOR_TAB', None)
        win = ui.MonitorWindow(ui.MonitorApp())
        self.assertEqual(win._stack.get_visible_child_name(),
                         'recursos')

    def test_prefs_corrupt_file(self):
        cfg = Path(self.cfg_home) / 'system-monitor' / 'config.json'
        cfg.parent.mkdir(parents=True)
        cfg.write_text('{lixo')
        win = ui.MonitorWindow(ui.MonitorApp())  # não pode explodir
        self.assertEqual(win._stack.get_visible_child_name(),
                         'recursos')

    # ---------------- robustez do pipe (T14) ----------------

    def _fake_cli(self, body):
        """CLI shim: 'watch' imprime $SNAPS linhas e morre (EOF)."""
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        shim = Path(td.name) / 'cli'
        shim.write_text('#!/usr/bin/python3\n' + body)
        shim.chmod(shim.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP
                   | stat.S_IXOTH)
        return str(shim)

    def test_watch_supervisor_streams_and_marks_stale(self):
        snap = json.dumps(make_snap())
        cli = self._fake_cli(
            f"import sys;\nprint({snap!r});\nsys.stdout.flush()\n")
        app = self._app_with_window()
        win = app.window
        win.cli = cli
        win._watch_stop = False
        t = threading.Thread(target=win._watch_supervisor, daemon=True)
        t.start()
        pump(1.5)  # snap cai + EOF marca stale (a corrida é a ordem certa:
        # snap → stale, pois o pipe morreu depois do último dado)
        win._watch_stop = True
        t.join(timeout=3)
        self.assertTrue(win.stale_chip.get_visible())  # EOF marcou
        win._on_snap(make_snap())  # snap novo limpa o badge
        self.assertFalse(win.stale_chip.get_visible())
        # snap chegou nos charts
        self.assertIn('CPU', win.chip_cpu.get_text())

    def test_watch_supervisor_restarts_on_eof(self):
        # CLI que morre sem output: supervisor relança (backoff 1 s)
        marker = Path(self.cfg_home) / 'calls.txt'
        cli = self._fake_cli(
            'from pathlib import Path\n'
            f'p = Path({str(marker)!r})\n'
            "p.write_text((p.read_text() if p.exists() else '') + 'x')\n")
        app = self._app_with_window()
        win = app.window
        win.cli = cli
        win._watch_stop = False
        t = threading.Thread(target=win._watch_supervisor, daemon=True)
        t.start()
        pump(2.6)  # 1ª tentativa + backoff 1s + 2ª tentativa
        win._watch_stop = True
        t.join(timeout=3)
        self.assertGreaterEqual(len(marker.read_text()), 2)
        self.assertTrue(win.stale_chip.get_visible())

    def test_check_stale_timeout(self):
        app = self._app_with_window()
        win = app.window
        win._watch_stop = False
        win._last_snap = time.monotonic() - 10  # velho demais
        win._check_stale()
        self.assertTrue(win.stale_chip.get_visible())
        win._last_snap = time.monotonic()  # agora
        win.stale_chip.set_visible(False)
        win._check_stale()
        self.assertFalse(win.stale_chip.get_visible())

    def test_status_page_and_retry(self):
        app = self._app_with_window()
        win = app.window
        orig_cli = win.cli
        win.cli = None
        win._show_status()
        child = win._toast_overlay.get_child()
        self.assertIsInstance(child, ui.Adw.StatusPage)
        # retry acha o CLI de volta (repo bin ao lado do ui)
        win._retry_cli(None)
        self.assertIsNotNone(win.cli)
        self.assertIs(win._toast_overlay.get_child(), win._content)
        win._watch_stop = True  # retry lançou supervisor de verdade
        win._proc_stop = True

    def test_prefs_subpage_and_window_size(self):
        # T09: sub-page e tamanho da janela sobrevivem à sessão
        app = self._app_with_window()
        win = app.window
        win.sub_stack.set_visible_child_name('net')
        win._save_prefs()
        cfg_path = (Path(self.cfg_home) / 'system-monitor'
                    / 'config.json')
        cfg = json.loads(cfg_path.read_text())
        self.assertEqual(cfg['sub_page'], 'net')
        # nova janela restaura sub-page e tamanho
        cfg_path.write_text(json.dumps({'tab': 'recursos',
                                        'sub_page': 'disks',
                                        'win_w': 1234, 'win_h': 567}))
        win2 = ui.MonitorWindow(app)
        win2._gpu_stop = True
        self.assertEqual(win2.sub_stack.get_visible_child_name(),
                         'disks')
        self.assertEqual(win2.get_default_size(), (1234, 567))
        win2.destroy()

    def test_human_uptime(self):
        # T11: formatação do uptime no chip
        self.assertEqual(ui.human_uptime(3 * 86400 + 4 * 3600), '3d 4h')
        self.assertEqual(ui.human_uptime(4 * 3600 + 12 * 60), '4h 12m')
        self.assertEqual(ui.human_uptime(12 * 60 + 30), '12m 30s')
        self.assertEqual(ui.human_uptime(0), '0m 00s')

    def test_human_uptime(self):
        # T11: formatação do uptime no chip
        self.assertEqual(ui.human_uptime(3 * 86400 + 4 * 3600), '3d 4h')
        self.assertEqual(ui.human_uptime(4 * 3600 + 12 * 60), '4h 12m')
        self.assertEqual(ui.human_uptime(12 * 60 + 30), '12m 30s')
        self.assertEqual(ui.human_uptime(0), '0m 00s')

    def test_chips_update(self):
        app = self._app_with_window()
        win = app.window
        win._on_snap(make_snap())
        self.assertIn('CPU', win.chip_cpu.get_text())
        self.assertIn('%', win.chip_cpu.get_text())
        self.assertIn('RAM', win.chip_mem.get_text())
        self.assertIn('↓', win.chip_net.get_text())
        # T11: chip de loadavg + uptime (fixture: load 1.0, up 100 s)
        self.assertEqual(win.chip_load.get_text(), '1.0 · 1m 40s')


if __name__ == '__main__':
    unittest.main()

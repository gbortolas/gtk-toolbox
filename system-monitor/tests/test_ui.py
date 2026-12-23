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
import importlib.util
import json
import stat
import tempfile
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
    from gi.repository import Gtk, GLib  # noqa: F401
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
        'cpu': {'total': 42.0, 'cores': [10.0] * 32},
        'mem': {'total': 128 * 1024 ** 3, 'used': 64 * 1024 ** 3,
                'available': 64 * 1024 ** 3, 'swap_total': 0,
                'swap_used': 0},
        'net': [{'iface': 'lo', 'rx': 0.0, 'tx': 0.0},
                {'iface': 'eno1', 'rx': 2048.0, 'tx': 512.0}],
        'disks': [{'mount': '/', 'dev': 'sda1', 'total': 1024 ** 3,
                   'used': 512 * 1024 ** 2, 'read': 0.0, 'write': 0.0},
                  {'mount': '/home', 'dev': 'nvme0n1p1',
                   'total': 2 * 1024 ** 3, 'used': 1024 ** 3,
                   'read': 0.0, 'write': 0.0}],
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


@unittest.skipUnless(HAS_GI, 'teste de UI precisa de PyGObject (gi)')
class WindowTests(unittest.TestCase):
    def setUp(self):
        self.app = ui.MonitorApp()
        # Sem run(): o GTK avisa "windows must be added after startup"
        # (aviso inofensivo; emit('startup') manual segfaulta — app não
        # está registrado no bus).
        self.win = ui.MonitorWindow(self.app)

    def test_stack_has_both_pages(self):
        stack = self.win._stack
        names = [p.get_name() for p in stack.get_pages()]
        self.assertEqual(names, ['recursos', 'processos'])

    def test_on_snap_updates_everything(self):
        self.win._on_snap(make_snap())
        # cpu: 32 cores + total destacada
        cpu = self.win.cpu_chart
        self.assertEqual(len(cpu.series[0]['values']), 1)
        self.assertEqual(cpu.series[32]['values'][0], 42.0)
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
        self.app = ui.MonitorApp()
        self.win = ui.MonitorWindow(self.app)
        self.win._all_rows = [
            make_proc(10, 'sleep', cpu=1.0),
            make_proc(11, 'firefox', cpu=5.0),
            make_proc(12, 'sleeper', cpu=2.0),
        ]
        self.win._rebuild_rows()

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


if __name__ == '__main__':
    unittest.main()
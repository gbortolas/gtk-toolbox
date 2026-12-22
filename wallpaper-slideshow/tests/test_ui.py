#!/usr/bin/python3
"""Teste da UI: o contrato do clique na galeria.

Regressão de um bug real: FlowBox::child-activated entrega o
FlowBoxChild (o wrapper), não o índice — o handler tinha que descer
um degrau até o Overlay e ler o _wp_path.

Precisa de gi (PyGObject): roda no /usr/bin/python3 do sistema;
python3 sem gi (conda etc.) pula o caso.
"""
import importlib.util
import os
import stat
import tempfile
import time
import unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLI_PATH = ROOT / 'bin' / 'wallpaper-slideshow'
UI_PATH = ROOT / 'bin' / 'wallpaper-slideshow-ui'

try:
    import gi
    gi.require_version('Gtk', '4.0')
    gi.require_version('Adw', '1')
    gi.require_version('GdkPixbuf', '2.0')
    from gi.repository import Gtk, GLib, GdkPixbuf  # noqa: F401
    HAS_GI = True
except (ValueError, ImportError):
    HAS_GI = False


def write_exec(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def load_module(name, path):
    loader = SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


GS_SHIM = """#!/bin/sh
STORE="$(dirname "$0")/gsettings.store"
case "$1" in
  get) cat "$STORE" 2>/dev/null ;;
  set) printf '%s' "$4" > "$STORE" ;;
esac
exit 0
"""

SYSTEMCTL_SHIM = """#!/bin/sh
case "$*" in
  *is-active*) echo active ;;
  *is-enabled*) echo enabled ;;
esac
exit 0
"""


@unittest.skipUnless(HAS_GI, 'teste de UI precisa de PyGObject (gi)')
class GalleryClickTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        root = Path(self.td.name)
        self.root = root
        self.home = root / 'home'
        self.walls = self.home / 'Pictures/wallpapers'
        self.walls.mkdir(parents=True)
        for n in ('a.jpg', 'b.jpg', 'c.jpg', 'd.jpg'):
            (self.walls / n).write_text('x' * 10)
        self.cfgdir = root / 'cfg'
        self.cfgdir.mkdir(parents=True)
        shims = root / 'shims'
        write_exec(shims / 'gsettings', GS_SHIM)
        write_exec(shims / 'systemctl', SYSTEMCTL_SHIM)
        self.timer_file = root / 'systemd/user/wallpaper-slideshow.timer'
        self.timer_file.parent.mkdir(parents=True)
        self.timer_file.write_text('[Timer]\nOnUnitActiveSec=30min\n')

        self._saved = dict(os.environ)
        os.environ['HOME'] = str(self.home)
        os.environ['PATH'] = f'{shims}:{os.environ["PATH"]}'
        os.environ['WALLPAPER_SLIDESHOW_CONFIG_DIR'] = str(self.cfgdir)
        os.environ['WALLPAPER_SLIDESHOW_USER_TIMER'] = str(self.timer_file)

        self.wp = load_module('wp_core', CLI_PATH)
        self.ui = load_module('wp_ui', UI_PATH)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._saved)
        self.td.cleanup()

    def test_click_applies_wallpaper(self):
        app = self.ui.SlideshowApp()
        win = self.ui.SlideshowWindow(app)
        rows = self.ui.cli_json(app.cli, 'list')
        self.assertEqual(len(rows), 4)
        win._rebuild_gallery(rows)

        target = 2  # ordem natural: a, b, c, d
        child = win.flow.get_child_at_index(target)
        self.assertIsInstance(child, Gtk.FlowBoxChild)

        win.on_thumb_activated(win.flow, child)

        store = (self.root / 'shims/gsettings.store').read_text()
        self.assertEqual(store, (self.walls / 'c.jpg').as_uri())
        st = self.ui.cli_json(app.cli, 'status')
        self.assertEqual(st['current_name'], 'c.jpg')


@unittest.skipUnless(HAS_GI, 'teste de UI precisa de PyGObject (gi)')
class ThumbCacheTests(unittest.TestCase):
    """ThumbLoader: frio decodifica e grava cache; quente lê do cache."""

    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        root = Path(self.td.name)
        self.walls = root / 'walls'
        self.walls.mkdir()
        self.cache_dir = root / 'cache'
        for name in ('x.png', 'y.png'):
            pix = GdkPixbuf.Pixbuf.new_from_data(
                bytes(40 * 30 * 3), GdkPixbuf.Colorspace.RGB, False, 8,
                40, 30, 40 * 3)
            pix.savev(str(self.walls / name), 'png', [], [])
        self._saved = dict(os.environ)
        os.environ['XDG_CACHE_HOME'] = str(root / 'xdgcache')
        self.wp = load_module('wp_ui_thumbs', UI_PATH)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._saved)
        self.td.cleanup()

    def _loader(self):
        ld = self.wp.ThumbLoader((40, 30))
        ld.cache_dir = self.cache_dir
        return ld

    @staticmethod
    def _pump(until, seconds=5.0):
        ctx = GLib.MainContext.default()
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            while ctx.pending():
                ctx.iteration(False)
            if until():
                return True
            time.sleep(0.005)
        return until()

    def test_cold_decodes_and_warms_cache(self):
        ld = self._loader()
        got = []
        for name in ('x.png', 'y.png'):
            ld.request(str(self.walls / name),
                       lambda p, n=name: got.append(n))
        self.assertTrue(self._pump(lambda: len(got) == 2))
        self.assertEqual(sorted(got), ['x.png', 'y.png'])
        self.assertEqual(len(list(self.cache_dir.glob('*.raw'))), 2)

    def test_warm_reads_disk_cache_without_redecode(self):
        ld = self._loader()
        got = []
        for name in ('x.png', 'y.png'):
            ld.request(str(self.walls / name), lambda p: got.append(p))
        self.assertTrue(self._pump(lambda: len(got) == 2))
        # as fontes viram lixo com o mtime preservado: a chave do cache
        # continua valendo, e o único jeito do pixbuf 40x30 voltar é o
        # cache em disco (lixo nenhum decodifica)
        for name in ('x.png', 'y.png'):
            p = self.walls / name
            st = p.stat()
            p.write_bytes(b'lixo' * 100)
            os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))
        ld2 = self._loader()
        got2 = []
        for name in ('x.png', 'y.png'):
            ld2.request(str(self.walls / name), lambda pix: got2.append(pix))
        self.assertTrue(self._pump(lambda: len(got2) == 2))
        self.assertTrue(all(p.get_width() == 40 for p in got2))

    def test_memory_cache_answers_synchronously(self):
        ld = self._loader()
        path = str(self.walls / 'x.png')
        first = []
        ld.request(path, lambda p: first.append(p))
        self.assertTrue(self._pump(lambda: len(first) == 1))
        second = []
        ld.request(path, lambda p: second.append(p))  # síncrono, sem pump
        self.assertEqual(len(second), 1)
        self.assertIs(second[0], first[0])

    def test_sweep_drops_orphans(self):
        ld = self._loader()
        for name in ('x.png', 'y.png'):
            ld.request(str(self.walls / name), lambda p: None)
        self.assertTrue(self._pump(
            lambda: len(list(self.cache_dir.glob('*.raw'))) == 2))
        ld.sweep([str(self.walls / 'x.png')])
        self.assertEqual(len(list(self.cache_dir.glob('*.raw'))), 1)


if __name__ == '__main__':
    unittest.main()
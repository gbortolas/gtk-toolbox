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
    from gi.repository import Gtk  # noqa: F401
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


if __name__ == '__main__':
    unittest.main()
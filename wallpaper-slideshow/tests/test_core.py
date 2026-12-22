#!/usr/bin/python3
"""Testes do core wallpaper-slideshow 3.0.

Stdlib pura (unittest): roda em qualquer python3,
    python3 -m unittest discover -s tests -v

Cobrem as regras que antes viviam duplicadas em bash + Python:
URIs, ordenação natural, sorteio/sequência, config legado, estado,
timer e o CLI inteiro contra shims de gsettings/systemctl.
"""
import contextlib
import importlib.util
import io
import json
import os
import random
import stat
import tempfile
import time
import unittest
from datetime import datetime, timezone
from importlib.machinery import SourceFileLoader
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLI_PATH = ROOT / 'bin' / 'wallpaper-slideshow'


def load_cli():
    loader = SourceFileLoader('wp_core', str(CLI_PATH))
    spec = importlib.util.spec_from_loader('wp_core', loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


wp = load_cli()


def write_exec(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body)
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


# ---------------------------------------------------------------- URI

class UriTests(unittest.TestCase):
    def test_spaces_and_specials_roundtrip(self):
        for name in ('papel.png', 'spaced name.jpg', 'ação_noturna.jpg',
                     'hash#1.webp', '100_percent.jpeg'):
            p = Path('/home/x/Pictures/wallpapers') / name
            self.assertEqual(wp.path_from_uri(wp.uri_from_path(p)), p, name)

    def test_gsettings_raw_quoted_output(self):
        out = "'file:///home/x/Pictures/a%20b.jpg'\n"
        self.assertEqual(wp.path_from_uri(out), Path('/home/x/Pictures/a b.jpg'))

    def test_localhost_netloc(self):
        self.assertEqual(wp.path_from_uri('file://localhost/tmp/a.jpg'),
                         Path('/tmp/a.jpg'))

    def test_non_file_uri_is_none(self):
        self.assertIsNone(wp.path_from_uri('file+ftp://x/y'))
        self.assertIsNone(wp.path_from_uri(''))


# ---------------------------------------------------------------- imagens

class ImageTests(unittest.TestCase):
    def test_natural_order(self):
        self.assertLess(wp.nat_key('img2.jpg'), wp.nat_key('img10.jpg'))
        self.assertLess(wp.nat_key('Img2.jpg'), wp.nat_key('img10.jpg'))

    def test_list_images_filters_and_sorts(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            for name in ('b10.jpg', 'b2.jpg', 'b1.jpeg', 'a.PNG', 'c.webp',
                         'notas.txt', 'sub'):
                (d / name).mkdir() if name == 'sub' else (d / name).write_text('x')
            names = [p.name for p in wp.list_images(d)]
            self.assertEqual(names, ['a.PNG', 'b1.jpeg', 'b2.jpg', 'b10.jpg', 'c.webp'])

    def test_list_images_missing_dir(self):
        self.assertEqual(wp.list_images('/definitely/not/here'), [])


# ---------------------------------------------------------------- escolha

def _imgs(td, *names):
    out = []
    for n in names:
        p = Path(td) / n
        p.write_text('x')
        out.append(p)
    return out


class PickShuffleTests(unittest.TestCase):
    def test_never_repeats_current(self):
        with tempfile.TemporaryDirectory() as td:
            a, b, c = _imgs(td, 'a.jpg', 'b.jpg', 'c.jpg')
            rng = random.Random(42)
            for _ in range(50):
                pick = wp.pick_shuffle([a, b, c], current=b, rng=rng)
                self.assertIn(pick, (a, c))

    def test_single_image_falls_back_to_it(self):
        with tempfile.TemporaryDirectory() as td:
            a, = _imgs(td, 'a.jpg')
            self.assertEqual(wp.pick_shuffle([a], current=a), a)

    def test_empty(self):
        self.assertIsNone(wp.pick_shuffle([], current=None))


class PickSequentialTests(unittest.TestCase):
    def test_next_and_wrap(self):
        with tempfile.TemporaryDirectory() as td:
            a, b, c = _imgs(td, 'a.jpg', 'b.jpg', 'c.jpg')
            self.assertEqual(wp.pick_sequential([a, b, c], b), c)
            self.assertEqual(wp.pick_sequential([a, b, c], c), a)
            self.assertEqual(wp.pick_sequential([a, b, c], None), a)

    def test_missing_path_falls_back_to_name(self):
        with tempfile.TemporaryDirectory() as td:
            a, b = _imgs(td, 'a.jpg', 'b.jpg')
            ghost = Path('/outra/pasta/b.jpg')  # renomeado/movido
            self.assertEqual(wp.pick_sequential([a, b], ghost), a)

    def test_unknown_last_starts_over(self):
        with tempfile.TemporaryDirectory() as td:
            a, b = _imgs(td, 'a.jpg', 'b.jpg')
            self.assertEqual(wp.pick_sequential([a, b], '/x/y/inexistente.jpg'), a)

    def test_empty(self):
        self.assertIsNone(wp.pick_sequential([], last=None))


# ---------------------------------------------------------------- config

class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.cfgdir = Path(self.td.name)
        self._env = os.environ.get('WALLPAPER_SLIDESHOW_CONFIG_DIR')
        os.environ['WALLPAPER_SLIDESHOW_CONFIG_DIR'] = str(self.cfgdir)

    def tearDown(self):
        if self._env is None:
            os.environ.pop('WALLPAPER_SLIDESHOW_CONFIG_DIR', None)
        else:
            os.environ['WALLPAPER_SLIDESHOW_CONFIG_DIR'] = self._env
        self.td.cleanup()

    def test_parse_legacy_config(self):
        legacy = ('# comentário\n'
                  'WALLPAPER_DIR="$HOME/Pictures/wallpapers"\n'
                  'WALLPAPER_MODE="sequential"\n')
        parsed = wp.parse_legacy_config(legacy)
        self.assertEqual(parsed['WALLPAPER_DIR'], '$HOME/Pictures/wallpapers')
        cfg = wp.default_config()
        self.assertEqual(wp.expand_path(parsed['WALLPAPER_DIR']),
                         str(Path.home() / 'Pictures/wallpapers'))

    def test_legacy_migrates_on_first_load(self):
        (self.cfgdir / 'config').write_text(
            'WALLPAPER_DIR="$HOME/Pictures/wallpapers"\nWALLPAPER_MODE="sequential"\n')
        cfg = wp.load_config()
        self.assertEqual(cfg['mode'], 'sequential')
        self.assertEqual(cfg['dir'], str(Path.home() / 'Pictures/wallpapers'))
        self.assertTrue((self.cfgdir / 'config.json').exists())
        # segunda leitura vem do json, e o legado continua lá (backup)
        cfg2 = wp.load_config()
        self.assertEqual(cfg2, cfg)
        self.assertTrue((self.cfgdir / 'config').exists())

    def test_broken_json_falls_back_to_defaults(self):
        (self.cfgdir / 'config.json').write_text('{ broken')
        cfg = wp.load_config()
        self.assertEqual(cfg['mode'], 'shuffle')

    def test_unknown_mode_rejected(self):
        (self.cfgdir / 'config.json').write_text(json.dumps(
            {'dir': str(self.cfgdir), 'mode': 'zigzag'}))
        self.assertEqual(wp.load_config()['mode'], 'shuffle')


class StateTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.cfgdir = Path(self.td.name)
        self._env = os.environ.get('WALLPAPER_SLIDESHOW_CONFIG_DIR')
        os.environ['WALLPAPER_SLIDESHOW_CONFIG_DIR'] = str(self.cfgdir)

    def tearDown(self):
        if self._env is None:
            os.environ.pop('WALLPAPER_SLIDESHOW_CONFIG_DIR', None)
        else:
            os.environ['WALLPAPER_SLIDESHOW_CONFIG_DIR'] = self._env
        self.td.cleanup()

    def test_legacy_state_migrates(self):
        (self.cfgdir / 'state').write_text('/home/x/a.jpg\n')
        st = wp.load_state()
        self.assertEqual(st['last'], '/home/x/a.jpg')
        self.assertTrue((self.cfgdir / 'state.json').exists())

    def test_roundtrip(self):
        wp.save_state(Path('/home/x/b.jpg'))
        self.assertEqual(wp.load_state()['last'], '/home/x/b.jpg')

    def test_empty_state(self):
        self.assertIsNone(wp.load_state()['last'])


# ---------------------------------------------------------------- timer

TIMER_SEED = """[Unit]
Description=Dispara o wallpaper-slideshow periodicamente

[Timer]
OnBootSec=2min
OnUnitActiveSec=30min
RandomizedDelaySec=3min
Persistent=true

[Install]
WantedBy=timers.target
"""


class IntervalTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        root = Path(self.td.name)
        self.root = root
        self.timer_file = root / 'systemd/user/wallpaper-slideshow.timer'
        self.timer_file.parent.mkdir(parents=True)
        self.timer_file.write_text(TIMER_SEED)
        # shim de systemctl: registra e responde como um sistema real
        write_exec(root / 'bin/systemctl', SYSTEMCTL_SHIM)
        self._saved = {k: os.environ.get(k)
                       for k in ('WALLPAPER_SLIDESHOW_USER_TIMER',
                                 'WALLPAPER_SLIDESHOW_CONFIG_DIR', 'PATH')}
        os.environ['WALLPAPER_SLIDESHOW_USER_TIMER'] = str(self.timer_file)
        os.environ['WALLPAPER_SLIDESHOW_CONFIG_DIR'] = str(root / 'cfg')
        os.environ['PATH'] = f'{root / "bin"}:{os.environ["PATH"]}'

    def tearDown(self):
        for k, v in self._saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.td.cleanup()

    def test_read_interval_default(self):
        self.assertEqual(wp.read_interval(), (30, 'min'))

    def test_write_interval_updates_value_and_jitter(self):
        value, unit, jitter = wp.write_interval(45, 's')
        txt = self.timer_file.read_text()
        self.assertIn('OnUnitActiveSec=45s', txt)
        self.assertIn('RandomizedDelaySec=4s', txt)
        self.assertEqual((value, unit, jitter), (45, 's', 4))
        self.assertEqual(wp.read_interval(), (45, 's'))

    def test_write_interval_hours(self):
        _, _, jitter = wp.write_interval(2, 'h')
        self.assertEqual(jitter, 720)
        self.assertIn('OnUnitActiveSec=2h', self.timer_file.read_text())

    def test_write_interval_rejects_bad_unit(self):
        with self.assertRaises(ValueError):
            wp.write_interval(5, 'dia')

    def test_active_timer_gets_restarted(self):
        wp.write_interval(15, 'min')
        log = (self.root / 'bin/systemctl.log').read_text()
        self.assertIn('daemon-reload', log)
        self.assertIn('restart wallpaper-slideshow.timer', log)

    def test_jitter_floor(self):
        self.assertEqual(wp.interval_jitter(1, 's'), 1)
        self.assertEqual(wp.interval_jitter(30, 'min'), 180)


# ---------------------------------------------------------------- CLI end-to-end

GS_SHIM = """#!/bin/sh
STORE="$(dirname "$0")/gsettings.store"
case "$1" in
  get) cat "$STORE" 2>/dev/null ;;
  set) printf '%s' "$4" > "$STORE" ;;
esac
exit 0
"""

SYSTEMCTL_SHIM = """#!/bin/sh
LOG="$(dirname "$0")/systemctl.log"
echo "$*" >> "$LOG"
case "$*" in
  *is-active*) echo active ;;
  *is-enabled*) echo enabled ;;
  *NextElapseUSecRealtime*) echo 1797500000000000 ;;
esac
exit 0
"""


class CliIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        root = Path(self.td.name)
        self.root = root
        self.home = root / 'home'
        self.walls = self.home / 'Pictures/wallpapers'
        self.walls.mkdir(parents=True)
        self.cfgdir = root / 'cfg'
        self.cfgdir.mkdir(parents=True)
        shims = root / 'shims'
        for name in ('a.jpg', 'b.jpg', 'spaced name.jpg', 'ação.jpg'):
            (self.walls / name).write_text('x' * 10)
        write_exec(shims / 'gsettings', GS_SHIM)
        write_exec(shims / 'systemctl', SYSTEMCTL_SHIM)
        self.timer_file = root / 'systemd/user/wallpaper-slideshow.timer'
        self.timer_file.parent.mkdir(parents=True)
        self.timer_file.write_text(TIMER_SEED)

        self._saved = dict(os.environ)
        os.environ['HOME'] = str(self.home)
        os.environ['PATH'] = f'{shims}:{os.environ["PATH"]}'
        os.environ['WALLPAPER_SLIDESHOW_CONFIG_DIR'] = str(self.cfgdir)
        os.environ['WALLPAPER_SLIDESHOW_USER_TIMER'] = str(self.timer_file)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._saved)
        self.td.cleanup()

    def run_cli(self, *argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = wp.main(list(argv))
        return rc, buf.getvalue()

    # -- helpers

    def gsettings_store(self):
        return (self.root / 'shims/gsettings.store').read_text()

    def systemctl_log(self):
        return (self.root / 'shims/systemctl.log').read_text()

    # -- testes

    def test_version(self):
        rc, out = self.run_cli('version')
        self.assertEqual((rc, out.strip()), (0, wp.VERSION))

    def test_list_json(self):
        rc, out = self.run_cli('list', '--json')
        rows = json.loads(out)
        # ordem natural: a.jpg < ação.jpg < b.jpg < "spaced name.jpg"
        self.assertEqual([r['name'] for r in rows],
                         ['a.jpg', 'ação.jpg', 'b.jpg', 'spaced name.jpg'])
        self.assertEqual(rc, 0)

    def test_apply_shuffle_sets_uri_and_state(self):
        rc, out = self.run_cli('apply', '--json')
        data = json.loads(out)
        self.assertEqual(rc, 0)
        self.assertIn(Path(data['applied']).name,
                      {'a.jpg', 'b.jpg', 'spaced name.jpg', 'ação.jpg'})
        self.assertEqual(wp.path_from_uri(self.gsettings_store()),
                         Path(data['applied']))
        st = json.loads((self.cfgdir / 'state.json').read_text())
        self.assertEqual(st['last'], data['applied'])

    def test_set_specific_with_spaces(self):
        rc, out = self.run_cli('set', str(self.walls / 'spaced name.jpg'), '--json')
        self.assertEqual(rc, 0)
        self.assertIn('spaced%20name.jpg', self.gsettings_store())
        self.assertEqual(json.loads(out)['name'], 'spaced name.jpg')

    def test_set_rejects_non_image(self):
        (self.walls / 'notas.txt').write_text('x')
        rc, _ = self.run_cli('set', str(self.walls / 'notas.txt'))
        self.assertEqual(rc, 1)

    def test_sequential_state_advance(self):
        rc, _ = self.run_cli('set', str(self.walls / 'b.jpg'))
        rc, out = self.run_cli('set-mode', 'sequential')
        rc, out = self.run_cli('apply', '--json')
        self.assertEqual(json.loads(out)['applied'], str(self.walls / 'spaced name.jpg'))

    def test_status_json_shape(self):
        self.run_cli('set', str(self.walls / 'a.jpg'))
        rc, out = self.run_cli('status', '--json')
        st = json.loads(out)
        self.assertEqual(rc, 0)
        self.assertEqual(st['version'], wp.VERSION)
        self.assertEqual(st['image_count'], 4)
        self.assertEqual(st['current_name'], 'a.jpg')
        self.assertEqual(st['interval'], {'value': 30, 'unit': 'min'})
        self.assertTrue(st['timer']['enabled'])
        self.assertTrue(st['timer']['active'])
        self.assertIsNotNone(st['timer']['next_elapse'])
        self.assertIsNone(st['next'])  # shuffle não prevê

    def _elapse_shim(self, body):
        write_exec(self.root / 'shims/systemctl',
                   '#!/bin/sh\ncase "$*" in\n' + body + '\nesac\nexit 0\n')

    def test_next_elapse_from_realtime(self):
        self._elapse_shim("""  *NextElapseUSecRealtime*) echo 1797500000000000 ;;
  *NextElapseUSecMonotonic*) echo 999999s ;;""")
        _, out = self.run_cli('status', '--json')
        iso = json.loads(out)['timer']['next_elapse']
        expect = (datetime.fromtimestamp(1797500000, tz=timezone.utc)
                  .astimezone().isoformat(timespec='seconds'))
        self.assertEqual(iso, expect)

    def test_next_elapse_monotonic_fallback(self):
        # systemd 249: Realtime vazio logo após o start → usa Monotonic
        # (mesmo relógio do time.monotonic; +3723s à frente de agora)
        self._elapse_shim("""  *NextElapseUSecRealtime*) echo '' ;;
  *NextElapseUSecMonotonic*) python3 -c 'import time; print(str(int(time.monotonic()) + 3723) + "s")' ;;""")
        _, out = self.run_cli('status', '--json')
        iso = json.loads(out)['timer']['next_elapse']
        self.assertIsNotNone(iso)
        secs = (datetime.fromisoformat(iso)
                - datetime.now().astimezone()).total_seconds()
        self.assertGreater(secs, 3700)
        self.assertLess(secs, 3746)

    def test_status_next_in_sequential(self):
        self.run_cli('set', str(self.walls / 'a.jpg'))
        self.run_cli('set-mode', 'sequential')
        _, out = self.run_cli('status', '--json')
        st = json.loads(out)
        self.assertEqual(st['next'], str(self.walls / 'ação.jpg'))

    def test_set_dir_and_mode(self):
        other = self.home / 'outras'
        other.mkdir()
        (other / 'z.jpg').write_text('x')
        rc, _ = self.run_cli('set-dir', str(other))
        self.assertEqual(rc, 0)
        rc, out = self.run_cli('status', '--json')
        self.assertEqual(json.loads(out)['dir'], str(other))
        self.run_cli('set-mode', 'sequential')
        rc, out = self.run_cli('status', '--json')
        self.assertEqual(json.loads(out)['mode'], 'sequential')

    def test_set_interval(self):
        rc, out = self.run_cli('set-interval', '15', 'min')
        self.assertEqual(rc, 0)
        self.assertIn('OnUnitActiveSec=15min', self.timer_file.read_text())
        self.assertIn('RandomizedDelaySec=90s', self.timer_file.read_text())
        log = self.systemctl_log()
        self.assertIn('daemon-reload', log)
        self.assertIn('restart wallpaper-slideshow.timer', log)

    def test_toggle_timer(self):
        self.run_cli('disable')
        self.run_cli('enable')
        log = self.systemctl_log()
        self.assertIn('disable --now wallpaper-slideshow.timer', log)
        self.assertIn('enable --now wallpaper-slideshow.timer', log)

    def test_apply_empty_dir(self):
        self.run_cli('set-dir', str(self.home))
        rc, out = self.run_cli('apply', '--json')
        self.assertEqual(rc, 1)
        self.assertIn('error', json.loads(out))

    def test_full_migration(self):
        # legado 2.x: config, state, service em ~/.config apontando pra
        # ~/.local/bin, e as cópias legadas dos binários
        (self.cfgdir / 'config').write_text(
            'WALLPAPER_DIR="$HOME/Pictures/wallpapers"\nWALLPAPER_MODE="sequential"\n')
        (self.cfgdir / 'state').write_text(str(self.walls / 'a.jpg') + '\n')
        legacy_svc = self.timer_file.parent / 'wallpaper-slideshow.service'
        legacy_svc.write_text('[Service]\nExecStart=%h/.local/bin/wallpaper-slideshow\n')
        for name in wp.LEGACY_BINS:
            write_exec(self.home / '.local/bin' / name, '#!/bin/sh\nexit 0\n')

        rc, out = self.run_cli('migrate', '--dry-run')
        self.assertEqual(rc, 0)
        self.assertEqual(len(wp.plan_migration()), 5)
        self.assertIn('simulado', out)
        self.assertTrue(legacy_svc.exists())  # dry-run não mexe

        rc, out = self.run_cli('migrate')
        self.assertEqual(rc, 0)
        self.assertFalse(legacy_svc.exists())
        self.assertFalse((self.home / '.local/bin/wallpaper-slideshow').exists())
        self.assertTrue((self.cfgdir / 'legacy-bin/wallpaper-slideshow').exists())
        self.assertTrue((self.cfgdir / 'config.json').exists())
        self.assertEqual(wp.load_config()['mode'], 'sequential')
        self.assertEqual(wp.load_state()['last'], str(self.walls / 'a.jpg'))
        # idempotente: nada a migrar de novo
        self.assertEqual(wp.plan_migration(), [])

    def test_migrate_removes_stale_service_unit(self):
        # service unit do usuário cujo ExecStart não é a do pacote
        # (override legado: ~/.local/bin, caminho do repo…) → sai
        svc = self.timer_file.parent / 'wallpaper-slideshow.service'
        svc.write_text('[Service]\nExecStart=%h/workspaces/repo/bin/wallpaper-slideshow apply\n')
        rc, out = self.run_cli('migrate', '--dry-run')
        self.assertEqual(rc, 0)
        self.assertIn('service-unit', out)
        self.run_cli('migrate')
        self.assertFalse(svc.exists())

    def test_migrate_keeps_package_service_unit(self):
        # a do pacote (/usr/bin … apply) é a que fica
        svc = self.timer_file.parent / 'wallpaper-slideshow.service'
        svc.write_text('[Service]\nExecStart=/usr/bin/wallpaper-slideshow apply\n')
        rc, out = self.run_cli('migrate', '--dry-run')
        self.assertEqual(rc, 0)
        self.assertNotIn('service-unit', out)
        self.assertTrue(svc.exists())

    def test_status_auto_migrates_legacy(self):
        (self.cfgdir / 'config').write_text(
            'WALLPAPER_DIR="$HOME/Pictures/wallpapers"\n')
        rc, out = self.run_cli('status', '--json')
        st = json.loads(out)
        self.assertEqual(rc, 0)
        self.assertTrue((self.cfgdir / 'config.json').exists())
        self.assertEqual(st['dir'], str(self.walls))


if __name__ == '__main__':
    unittest.main(verbosity=2)
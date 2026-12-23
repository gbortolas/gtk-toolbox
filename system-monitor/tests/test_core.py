#!/usr/bin/python3
"""Testes do core system-monitor 1.0.

Stdlib pura (unittest): roda em qualquer python3,
    python3 -m unittest discover -s tests -v

Os readers recebem `root=` (e `sysroot=`), então a maior parte dos testes
aponta para um /proc fixture em tmpdir com números conhecidos; o resto roda
contra o /proc real da máquina (o próprio pid precisa aparecer na lista).
"""
import importlib.util
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLI_PATH = ROOT / 'bin' / 'system-monitor'


def load_cli():
    loader = SourceFileLoader('sysmon_core', str(CLI_PATH))
    spec = importlib.util.spec_from_loader('sysmon_core', loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


sm = load_cli()

STAT_CPU_V1 = """cpu  1000 0 500 3000 400 0 100 0 0 0
cpu0 500 0 250 1500 200 0 50 0 0 0
cpu1 500 0 250 1500 200 0 50 0 0 0
"""
STAT_CPU_V2 = """cpu  1100 0 550 3200 450 0 100 0 0 0
cpu0 550 0 275 1600 225 0 50 0 0 0
cpu1 550 0 275 1600 225 0 50 0 0 0
"""

PROC_STAT = (
    "100 (my proc 1) S 42 100 100 0 -1 0 10 0 0 0 500 200 0 0 20 0 1 0 "
    "12345 999000 77 18446744073709551615 100 100 0 0 0 0 0 0 0 0 0 0 0 0\n"
)
PROC_STATUS = "Name:\tmy proc 1\nState:\tS\nTgid:\t100\nUid:\t1000\t1000\t1000\t1000\nThreads:\t3\n"


def make_proc(tmp, pid=100, utime=500, stime=200,
              io_read=4096, io_write=8192):
    d = tmp / 'proc' / str(pid)
    d.mkdir(parents=True, exist_ok=True)
    (d / 'stat').write_text(PROC_STAT.replace(' 500 200 ', f' {utime} {stime} ', 1))
    (d / 'cmdline').write_bytes(b'my proc 1\x00--flag\x00')
    (d / 'status').write_text(PROC_STATUS)
    (d / 'io').write_text(f'rchar: 1\nsyscr: 2\nread_bytes: {io_read}\n'
                          f'write_bytes: {io_write}\n')
    return d


class ReaderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / 'proc').mkdir()

    def test_read_cpu_shape(self):
        (self.tmp / 'proc' / 'stat').write_text(STAT_CPU_V1)
        cpu = sm.read_cpu(str(self.tmp / 'proc'))
        self.assertEqual(sum(cpu['total'][:8]), 5000)
        self.assertEqual([n for n, _ in cpu['cores']], ['cpu0', 'cpu1'])

    def test_cpu_delta_known(self):
        (self.tmp / 'proc' / 'stat').write_text(STAT_CPU_V1)
        prev = sm.read_cpu(str(self.tmp / 'proc'))
        (self.tmp / 'proc' / 'stat').write_text(STAT_CPU_V2)
        cur = sm.read_cpu(str(self.tmp / 'proc'))
        delta = sm.cpu_delta(prev, cur)
        # dt = [100,0,50,200,50,0,0,0] → span 400, idle 250 → 37.5%
        self.assertEqual(delta['total'], 37.5)
        self.assertEqual(delta['cores'], [('cpu0', 37.5), ('cpu1', 37.5)])

    def test_meminfo_used_and_swap(self):
        (self.tmp / 'proc' / 'meminfo').write_text(
            'MemTotal:      100000 kB\nMemFree: 1000 kB\n'
            'MemAvailable:  40000 kB\nSwapTotal:  10000 kB\n'
            'SwapFree:       4000 kB\n')
        mem = sm.read_meminfo(str(self.tmp / 'proc'))
        self.assertEqual(mem['used'], 60000 * 1024)
        self.assertEqual(mem['available'], 40000 * 1024)
        self.assertEqual(mem['swap_used'], 6000 * 1024)

    def test_net_delta_rates(self):
        dev = """Inter-|   Receive
 face |bytes packets
  eth0: 1000 10 0 0 0 0 0 0 5000 8 0 0 0 0 0 0
  lo:   200 2 0 0 0 0 0 0 300 2 0 0 0 0 0 0
"""
        (self.tmp / 'proc' / 'net').mkdir()
        (self.tmp / 'proc' / 'net' / 'dev').write_text(dev)
        prev = sm.read_netdev(str(self.tmp / 'proc'))
        (self.tmp / 'proc' / 'net' / 'dev').write_text(
            dev.replace('eth0: 1000', 'eth0: 6000').replace(
                '5000 8', '15000 8'))
        cur = sm.read_netdev(str(self.tmp / 'proc'))
        rates = {d['iface']: d for d in sm.net_delta(prev, cur, 2.0)}
        self.assertEqual(rates['eth0']['rx'], 2500.0)
        self.assertEqual(rates['eth0']['tx'], 5000.0)

    def test_read_temps_hwmon(self):
        for hw, chip, temps in (
                ('hwmon1', 'k10temp', (('1', 'Tctl', 58875),
                                       ('3', 'Tccd1', 56625),
                                       ('4', 'Tccd2', 51125))),
                ('hwmon2', 'amdgpu', (('1', 'edge', 53000),))):
            d = self.tmp / 'sys' / 'class' / 'hwmon' / hw
            d.mkdir(parents=True)
            (d / 'name').write_text(chip + '\n')
            for num, label, val in temps:
                (d / f'temp{num}_input').write_text(str(val))
                (d / f'temp{num}_label').write_text(label)
        temps = sm.read_temps(str(self.tmp / 'sys'))
        self.assertEqual(temps, {'cpu': 58.875, 'ccd1': 56.625,
                                 'ccd2': 51.125, 'igpu': 53.0})

    def test_read_mounts_filter(self):
        (self.tmp / 'proc' / 'mounts').write_text(
            '/dev/sda1 / ext4 rw 0 0\n'
            'sysfs /sys sysfs rw 0 0\n'
            '/dev/nvme0n1p1 /home ext4 rw 0 0\n'
            '/dev/loop3 /tmp/.mount_ShadowedS8QAbCd squashfs rw 0 0\n'
            '/dev/loop4 /tmp/.mount_ParaXy7THq ext4 rw 0 0\n')
        mounts = sm.read_mounts(str(self.tmp / 'proc'))
        self.assertEqual(mounts, [('/dev/sda1', '/'),
                                  ('/dev/nvme0n1p1', '/home')])

    def test_proc_snapshot_fields(self):
        make_proc(self.tmp)
        snap = sm.proc_snapshot(str(self.tmp / 'proc'))
        row = snap[100]
        self.assertEqual(row['name'], 'my proc 1')
        self.assertEqual(row['cmd'], 'my proc 1 --flag')
        self.assertEqual(row['ppid'], 42)
        self.assertEqual(row['state'], 'S')
        self.assertEqual(row['rss'], 77 * 4096)
        self.assertEqual(row['threads'], 3)
        self.assertEqual(row['uid'], 1000)
        self.assertEqual(row['io'], {'read': 4096, 'write': 8192})

    def test_proc_delta_known(self):
        make_proc(self.tmp, utime=500, stime=200, io_read=4096, io_write=8192)
        root = str(self.tmp / 'proc')
        prev = sm.proc_snapshot(root)
        make_proc(self.tmp, utime=550, stime=250, io_read=9216, io_write=8192)
        cur = sm.proc_snapshot(root)
        rates = sm.proc_delta(prev, cur, 0.5)
        # 100 ticks / 100 Hz / 0.5 s = 200%
        self.assertEqual(rates[100]['cpu'], 200.0)
        self.assertEqual(rates[100]['io_read'], (9216 - 4096) / 0.5)


class SamplerLineTests(unittest.TestCase):
    def test_line_deltas_and_disks(self):
        tmp = Path(tempfile.mkdtemp())
        proc = tmp / 'proc'
        proc.mkdir()
        (proc / 'stat').write_text(STAT_CPU_V1)
        (proc / 'meminfo').write_text('MemTotal: 100000 kB\n'
                                      'MemAvailable: 40000 kB\n')
        (proc / 'loadavg').write_text('1.5 1.0 0.5 1/2955 765664\n')
        (proc / 'uptime').write_text('47523.10 100000.0\n')
        (proc / 'diskstats').write_text(
            ' 8 1 sda1 100 0 1000 50 200 0 2000 60 0 0 0 0 0 0\n')
        (proc / 'mounts').write_text('/dev/sda1 / ext4 rw 0 0\n')
        (proc / 'net').mkdir()
        (proc / 'net' / 'dev').write_text(
            'Inter-|   Receive\n face |bytes x\n'
            '  eth0: 1000 0 0 0 0 0 0 0 5000 0 0 0 0 0 0 0\n')
        sampler = sm.Sampler(root=str(proc), sysroot=str(tmp / 'sys'))
        prev = sampler.read()
        (proc / 'stat').write_text(STAT_CPU_V2)
        (proc / 'diskstats').write_text(
            ' 8 1 sda1 150 0 1050 50 300 0 2100 60 0 0 0 0 0 0\n')
        (proc / 'net' / 'dev').write_text(
            'Inter-|   Receive\n face |bytes x\n'
            '  eth0: 6000 0 0 0 0 0 0 0 15000 0 0 0 0 0 0 0\n')
        cur = sampler.read()
        line = sampler.line(prev, cur, 1.0)
        self.assertEqual(line['cpu']['total'], 37.5)
        self.assertEqual(line['cpu']['cores'], [37.5, 37.5])
        self.assertEqual(line['mem']['used'], 60000 * 1024)
        self.assertEqual(line['uptime'], 47523.10)
        self.assertEqual(line['net'][0]['rx'], 5000.0)
        disk = line['disks'][0]
        self.assertEqual(disk['dev'], 'sda1')
        self.assertEqual(disk['read'], 50 * 512)
        self.assertEqual(disk['write'], 100 * 512)
        self.assertGreater(disk['total'], 0)


class RealMachineTests(unittest.TestCase):
    def test_sample_shape(self):
        snap = sm.Sampler().sample(0.1)
        self.assertEqual(len(snap['cpu']['cores']), os.cpu_count())
        self.assertGreater(snap['mem']['total'], 0)
        self.assertEqual(len(snap['load']), 3)
        self.assertGreater(snap['uptime'], 0)
        self.assertTrue(snap['net'])

    def test_processes_own_pid(self):
        rows = sm.list_processes(interval=0.1)
        mine = [r for r in rows if r['pid'] == os.getpid()]
        self.assertTrue(mine, 'o próprio processo tem que aparecer')
        row = mine[0]
        self.assertTrue(row['name'])
        self.assertGreaterEqual(row['cpu'], 0.0)
        self.assertGreater(row['rss'], 0)

    def test_kill_child(self):
        child = subprocess.Popen(['sleep', '30'])
        try:
            res = sm.kill_process(child.pid, signal.SIGTERM)
            self.assertTrue(res['ok'])
            self.assertEqual(child.wait(timeout=5), -signal.SIGTERM)
        finally:
            child.kill()
            child.wait(timeout=5)

    @unittest.skipIf(os.geteuid() == 0, 'root mata o pid 1 também')
    def test_kill_pid1_permission(self):
        res = sm.kill_process(1, signal.SIGTERM)
        self.assertFalse(res['ok'])
        self.assertEqual(res['error'], 'permission')


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        proc = subprocess.run([sys.executable, str(CLI_PATH), *args],
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout

    def test_version(self):
        self.assertEqual(self.run_cli('version').strip(), sm.VERSION)

    def test_sample_json(self):
        snap = json.loads(self.run_cli('sample', '--json', '--interval', '0.1'))
        for key in ('ts', 'uptime', 'load', 'cpu', 'mem', 'net', 'disks',
                    'temps'):
            self.assertIn(key, snap)
        self.assertEqual(len(snap['cpu']['cores']), os.cpu_count())

    def test_watch_counts_lines(self):
        out = self.run_cli('watch', '--json', '--count', '2',
                           '--interval', '0.1')
        lines = [json.loads(x) for x in out.splitlines() if x.strip()]
        self.assertEqual(len(lines), 2)
        self.assertGreater(lines[1]['mem']['total'], 0)

    def test_processes_json(self):
        rows = json.loads(self.run_cli('processes', '--json',
                                       '--interval', '0.1'))
        self.assertIn(os.getpid(), [r['pid'] for r in rows])
        cpus = [r['cpu'] for r in rows]
        self.assertEqual(cpus, sorted(cpus, reverse=True))


if __name__ == '__main__':
    unittest.main()
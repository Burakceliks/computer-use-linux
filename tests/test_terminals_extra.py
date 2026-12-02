#!/usr/bin/env python3
"""Offline unit tests for kitty, wezterm, GNU screen backends and TTY window enrichment."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))

from computer_use_linux import terminals
from computer_use_linux.platforms.base import WinInfo


class TestTerminalsExtra(unittest.TestCase):
    def test_parse_and_history_supported_new_kinds(self):
        for kind, ref in (("kitty", "kitty:12"), ("wezterm", "wezterm:5"), ("screen", "screen:123.pts")):
            self.assertEqual(terminals._parse(ref)[0], kind)
            self.assertTrue(terminals.history_supported(ref))
        with self.assertRaises(ValueError):
            terminals._parse("xterm:1")

    def test_kitty_list_read_and_stdin_send(self):
        kitty_ls = [{
            "tabs": [{
                "title": "dev",
                "windows": [{
                    "id": 9, "title": "zsh", "cwd": "/home/test", "pid": 100,
                    "foreground_processes": [{"pid": 101, "cmdline": ["/usr/bin/pytest", "-q"], "cwd": "/tmp"}],
                }],
            }]
        }]
        recorded: list[tuple[list[str], str | None]] = []

        def fake_run(cmd, input=None, **_kw):
            recorded.append((cmd, input))
            if "ls" in cmd:
                return SimpleNamespace(returncode=0, stdout=json.dumps(kitty_ls))
            if "get-text" in cmd:
                return SimpleNamespace(returncode=0, stdout="$ pytest -q\n2 passed\n")
            return SimpleNamespace(returncode=0, stdout="")

        with mock.patch.dict(os.environ, {"KITTY_LISTEN_ON": "unix:/tmp/kitty-1"}), \
             mock.patch("shutil.which", side_effect=lambda x: "/usr/bin/kitten" if x == "kitten" else None), \
             mock.patch("subprocess.run", side_effect=fake_run):
            ts = terminals.kitty_list()
            self.assertEqual(len(ts), 1)
            self.assertEqual((ts[0].ref, ts[0].program), ("kitty:9", "pytest"))
            out = terminals.read("kitty:9", history=20)
            self.assertIn("2 passed", out)
            terminals.send("kitty:9", "secret-cmd", enter=True)
            send_cmd, send_in = recorded[-1]
            self.assertIn("--stdin", send_cmd)
            self.assertNotIn("secret-cmd", " ".join(send_cmd))
            self.assertEqual(send_in, "secret-cmd\r")

    def test_wezterm_list_read_and_stdin_send(self):
        panes = [{"pane_id": 4, "title": "bash", "cwd": "file:///tmp/work", "tty_name": ""}]
        recorded: list[tuple[list[str], str | None]] = []

        def fake_run(cmd, input=None, **_kw):
            recorded.append((cmd, input))
            if "list" in cmd:
                return SimpleNamespace(returncode=0, stdout=json.dumps(panes))
            if "get-text" in cmd:
                return SimpleNamespace(returncode=0, stdout="line1\nline2\n")
            return SimpleNamespace(returncode=0, stdout="")

        with mock.patch("shutil.which", side_effect=lambda x: "/usr/bin/wezterm" if x == "wezterm" else None), \
             mock.patch("subprocess.run", side_effect=fake_run):
            ts = terminals.wezterm_list()
            self.assertEqual(len(ts), 1)
            self.assertEqual((ts[0].ref, ts[0].cwd), ("wezterm:4", "/tmp/work"))
            self.assertEqual(terminals.read("wezterm:4", history=10), "line1\nline2")
            terminals.send("wezterm:4", "ls -la", enter=True)
            cmd, sin = recorded[-1]
            self.assertIn("--no-paste", cmd)
            self.assertEqual(sin, "ls -la\r")

    def test_screen_list_read_and_private_send(self):
        cmds: list[list[str]] = []

        def fake_run(cmd, **_kw):
            cmds.append(cmd)
            if "-ls" in cmd:
                return SimpleNamespace(returncode=0, stdout="There is a screen on:\n\t4242.mysess\t(Detached)\n")
            if "hardcopy" in cmd:
                Path(cmd[-1]).write_text("screen output\n")
                return SimpleNamespace(returncode=0, stdout="")
            return SimpleNamespace(returncode=0, stdout="")

        with mock.patch("shutil.which", side_effect=lambda x: "/usr/bin/screen" if x == "screen" else None), \
             mock.patch("subprocess.run", side_effect=fake_run):
            ts = terminals.screen_list()
            self.assertEqual([t.ref for t in ts], ["screen:4242.mysess"])
            self.assertEqual(terminals.read("screen:4242.mysess"), "screen output")
            terminals.send("screen:4242.mysess", "top-secret", enter=True)
            joined = [" ".join(c) for c in cmds]
            self.assertTrue(any("readreg _" in s for s in joined))
            self.assertTrue(any("paste _" in s for s in joined))
            self.assertFalse(any("top-secret" in s for s in joined))

    def test_enrich_terminal_windows_proc_table(self):
        procs = [
            {"pid": 100, "ppid": 1, "pgrp": 100, "tpgid": -1, "tty": None, "start": 10, "comm": "kitty"},
            {"pid": 101, "ppid": 100, "pgrp": 101, "tpgid": 102, "tty": "/dev/pts/3", "start": 20, "comm": "zsh"},
            {"pid": 102, "ppid": 101, "pgrp": 102, "tpgid": 102, "tty": "/dev/pts/3", "start": 30, "comm": "pytest"},
        ]
        win = WinInfo(id="1", title="kitty", app="kitty", pid=100, x=0, y=0, w=800, h=600)
        with mock.patch.object(terminals, "_proc_cwd", return_value="~/proj"):
            terminals.enrich_terminal_windows([win], procs=procs)
        self.assertIsNotNone(win.terminal)
        self.assertEqual(win.terminal["tty"], "/dev/pts/3")
        self.assertEqual(win.terminal["program"], "pytest")
        self.assertEqual(win.terminal["confidence"], "high")

        # Ambiguous window count (2 windows for 1 PTY session) skips attachment
        w1 = WinInfo(id="1", title="k1", app="kitty", pid=100, x=0, y=0, w=800, h=600)
        w2 = WinInfo(id="2", title="k2", app="kitty", pid=100, x=0, y=0, w=800, h=600)
        terminals.enrich_terminal_windows([w1, w2], procs=procs)
        self.assertIsNone(w1.terminal)
        self.assertIsNone(w2.terminal)


if __name__ == "__main__":
    unittest.main()

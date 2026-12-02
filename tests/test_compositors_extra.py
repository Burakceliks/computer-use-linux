#!/usr/bin/env python3
"""Offline unit tests for Niri, Labwc, i3, GNOME Shell extension, and KWin/X11 move/resize."""
from __future__ import annotations

import json
import os
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))

from computer_use_linux.platforms import gnome_ext, linux, wlroots


class TestExtraCompositors(unittest.TestCase):
    def test_session_kind_detects_new_compositors(self):
        with mock.patch.dict(os.environ, {"WAYLAND_DISPLAY": "wayland-1", "NIRI_SOCKET": "/tmp/n.sock"}, clear=True):
            self.assertEqual(linux.session_kind(), "niri")
        with mock.patch.dict(os.environ, {"DISPLAY": ":0", "I3SOCK": "/tmp/i3.sock"}, clear=True):
            self.assertEqual(linux.session_kind(), "i3")
        with tempfile.TemporaryDirectory() as tmp:
            sock = os.path.join(tmp, "labwc.sock")
            open(sock, "w").close()
            with mock.patch.dict(os.environ, {"WAYLAND_DISPLAY": "w0", "XDG_RUNTIME_DIR": tmp}, clear=True):
                self.assertEqual(linux.session_kind(), "labwc")

    def test_niri_socket_windows_bounds_screens_and_actions(self):
        niri_wins = [
            {"id": 41, "title": "Term", "app_id": "foot", "pid": 100, "workspace_id": 6,
             "is_focused": False, "is_minimized": False,
             "layout": {"tile_size": [500.0, 400.0], "window_size": [500, 400],
                        "tile_pos_in_workspace_view": [10.0, 20.0], "window_offset_in_tile": [2.0, 4.0]}},
            {"id": 48, "title": "HiddenPos", "app_id": "zen", "pid": 200, "workspace_id": 6,
             "is_focused": True, "is_minimized": False,
             "layout": {"tile_size": [800.0, 600.0], "window_size": [800, 600],
                        "tile_pos_in_workspace_view": None, "window_offset_in_tile": [0.0, 0.0]}},
        ]
        niri_outputs = {"eDP-1": {"logical": {"x": 100, "y": 0, "width": 1536, "height": 960, "scale": 2.0}}}
        niri_workspaces = [{"id": 6, "output": "eDP-1"}]

        with tempfile.TemporaryDirectory() as tmp:
            sock_path = os.path.join(tmp, "niri.wayland-1.999.sock")
            srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            srv.bind(sock_path)
            srv.listen(4)
            seen_reqs: list[str] = []

            def server():
                while True:
                    try:
                        conn, _ = srv.accept()
                    except OSError:
                        break
                    with conn:
                        line = conn.recv(4096).decode().strip()
                        seen_reqs.append(line)
                        if line == '"Windows"':
                            resp = {"Ok": {"Windows": niri_wins}}
                        elif line == '"Outputs"':
                            resp = {"Ok": {"Outputs": niri_outputs}}
                        elif line == '"Workspaces"':
                            resp = {"Ok": {"Workspaces": niri_workspaces}}
                        else:
                            resp = {"Ok": "Handled"}
                        conn.sendall((json.dumps(resp) + "\n").encode())

            th = threading.Thread(target=server, daemon=True)
            th.start()
            try:
                with mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": tmp, "WAYLAND_DISPLAY": "wayland-1"}):
                    os.environ.pop("NIRI_SOCKET", None)
                    n = wlroots.Niri()
                    self.assertTrue(n.available())
                    ws = n.windows()
                    self.assertEqual(len(ws), 2)
                    # 2x scale + output origin (100,0) + tile (10,20) + offset (2,4) -> (224, 48, 1000, 800)
                    self.assertEqual((ws[0].x, ws[0].y, ws[0].w, ws[0].h), (224, 48, 1000, 800))
                    # Missing tile_pos_in_workspace_view -> (0, 0, 0, 0)
                    self.assertEqual((ws[1].x, ws[1].y, ws[1].w, ws[1].h), (0, 0, 0, 0))
                    self.assertTrue(ws[1].active)
                    self.assertTrue(n.act("41", "activate"))
                    self.assertEqual(n.screens(), [{"name": "eDP-1", "x": 100, "y": 0, "w": 1536, "h": 960}])
            finally:
                srv.close()

    def test_labwc_socket_windows_and_ambiguity(self):
        with tempfile.TemporaryDirectory() as tmp:
            sock_path = os.path.join(tmp, "labwc.sock")
            srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            srv.bind(sock_path)
            srv.listen(4)

            def server():
                for _ in range(2):
                    try:
                        conn, _ = srv.accept()
                    except OSError:
                        break
                    with conn:
                        conn.recv(1024)
                        conn.sendall(json.dumps([
                            {"pid": 11, "app_id": "foot", "title": "dup", "minimized": False, "focused": True},
                            {"pid": 11, "app_id": "foot", "title": "dup", "minimized": False, "focused": False},
                        ]).encode())

            threading.Thread(target=server, daemon=True).start()
            try:
                with mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": tmp}):
                    ws = wlroots.Labwc.windows()
                    self.assertEqual(len(ws), 2)
                    self.assertEqual(ws[0].id, ws[1].id)
                    with self.assertRaises(wlroots.Unsupported):
                        wlroots.Labwc.act(ws[0].id, "activate")
            finally:
                srv.close()

    def test_i3_windows_and_actions(self):
        i3_tree = {
            "id": 1, "type": "root", "nodes": [
                {"id": 2, "type": "workspace", "name": "1", "nodes": [
                    {"id": 55, "type": "con", "window": 999, "name": "Vim", "pid": 432,
                     "window_properties": {"class": "URxvt"}, "focused": True,
                     "rect": {"x": 0, "y": 20, "width": 800, "height": 600}, "nodes": []},
                ], "floating_nodes": []},
            ], "floating_nodes": [],
        }
        cmds = []

        def fake_run(cmd, **_kw):
            cmds.append(cmd)
            if "-t" in cmd and "get_tree" in cmd:
                return SimpleNamespace(returncode=0, stdout=json.dumps(i3_tree), stderr="")
            return SimpleNamespace(returncode=0, stdout='[{"success":true}]', stderr="")

        with mock.patch("shutil.which", return_value="/usr/bin/i3-msg"), \
             mock.patch("subprocess.run", side_effect=fake_run):
            i3 = wlroots.I3()
            ws = i3.windows()
            self.assertEqual(len(ws), 1)
            self.assertEqual((ws[0].id, ws[0].app, ws[0].active), ("55", "URxvt", True))
            self.assertTrue(i3.move_window("55", 10, 20))
            self.assertTrue(i3.resize_window("55", 500, 400))
            self.assertIn(["i3-msg", "[con_id=55] floating enable, move position 10 20"], cmds)

    def test_gnome_ext_parsing_and_actions(self):
        ext_json = json.dumps([{
            "window_id": 77, "title": "Files", "app_id": "org.gnome.Nautilus.desktop",
            "pid": 888, "bounds": {"x": 10, "y": 30, "width": 900, "height": 600},
            "focused": True, "hidden": False,
        }])
        fake_iface = mock.Mock()
        fake_iface.ListWindows.return_value = ext_json
        fake_iface.ActivateWindow.return_value = (True, "ok")
        fake_iface.MoveWindow.return_value = (True, "ok")
        fake_iface.ResizeWindow.return_value = (True, "ok")
        fake_iface.GetMonitorLayout.return_value = json.dumps([
            {"index": 0, "x": 0, "y": 0, "width": 1920, "height": 1080}
        ])
        gs = gnome_ext.GnomeShell()
        with mock.patch.object(gnome_ext.GnomeShell, "_ext_iface", return_value=fake_iface):
            ws = gs.windows()
            self.assertEqual(len(ws), 1)
            self.assertEqual((ws[0].id, ws[0].title, ws[0].active), ("77", "Files", True))
            self.assertTrue(gs.act("77", "activate"))
            self.assertTrue(gs.move_window("77", 5, 5))
            self.assertTrue(gs.resize_window("77", 400, 300))
            self.assertEqual(gs.screens(), [{"name": "monitor-0", "x": 0, "y": 0, "w": 1920, "h": 1080}])


if __name__ == "__main__":
    unittest.main()

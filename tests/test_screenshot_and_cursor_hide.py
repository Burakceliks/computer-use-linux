#!/usr/bin/env python3
"""Offline unit tests for capture cursor hide lock, atomic save_path, JPEG/max_bytes, and monitor-gap warnings."""
from __future__ import annotations

import os
import socket
import stat
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))

from computer_use_linux import agent_cursor as ac, portal_input as pi
from computer_use_linux.desktop import ComputerUseLinux
from computer_use_linux.models import Screenshot


class _FakeCursor:
    name = "fake"

    def __init__(self):
        self.visible = True
        self.calls: list[str] = []

    def move_to(self, x, y, duration=None):
        pass

    def set_visible(self, v: bool):
        self.visible = v
        self.calls.append("SHOW" if v else "HIDE")

    def pump(self):
        pass

    def close(self):
        pass


class TestScreenshotAndCursorHide(unittest.TestCase):
    def test_capture_lock_hides_and_restores_live_cursor(self):
        with tempfile.TemporaryDirectory() as tmp:
            sock = os.path.join(tmp, "computer-use-linux-cursor-1000-2.sock")
            cur = _FakeCursor()
            ready = threading.Event()
            with mock.patch.object(ac, "sock_path", return_value=sock), \
                 mock.patch.object(ac, "use_tcp", return_value=False):
                th = threading.Thread(target=ac.serve, args=(cur,), kwargs={"ready": ready}, daemon=True)
                th.start()
                self.assertTrue(ready.wait(timeout=3))
                try:
                    with mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": tmp}):
                        with ac.capture_lock():
                            self.assertFalse(cur.visible)
                        self.assertTrue(cur.visible)
                        self.assertEqual(cur.calls, ["HIDE", "SHOW"])

                        # If already hidden, CAPTURE_HIDE replies HIDDEN and does not re-show on exit
                        ac.send("HIDE")
                        cur.calls.clear()
                        with ac.capture_lock():
                            self.assertFalse(cur.visible)
                        self.assertFalse(cur.visible)
                        self.assertEqual(cur.calls, [])
                finally:
                    ac.send("QUIT")
                    th.join(timeout=2)

    def test_save_path_validation_jpeg_and_max_bytes(self):
        cul = ComputerUseLinux.__new__(ComputerUseLinux)

        class _FakeDesktop:
            name = "fake"

            def windows(self):
                return []

            def screens(self):
                return []

            def screenshot_image(self, crop=None):
                # Noisy image so max_bytes resizing is meaningfully exercised
                img = Image.new("RGBA", (640, 480))
                px = img.load()
                for y in range(480):
                    for x in range(640):
                        px[x, y] = ((x * 7) % 256, (y * 11) % 256, ((x ^ y) * 3) % 256, 255)
                return img, (0, 0), 1.0

        cul.desktop = _FakeDesktop()
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": tmp}):
                # Validation errors happen before capturing
                with self.assertRaises(ValueError):
                    cul.screenshot(save_path="relative.png")
                with self.assertRaises(ValueError):
                    cul.screenshot(save_path=os.path.join(tmp, "missing", "out.png"))
                with self.assertRaises(ValueError):
                    cul.screenshot(save_path=os.path.join(tmp, "out.jpg"), fmt="png")
                existing = os.path.join(tmp, "exists.png")
                Path(existing).write_bytes(b"123")
                with self.assertRaises(FileExistsError):
                    cul.screenshot(save_path=existing)

                target_jpg = os.path.join(tmp, "snap.jpg")
                shot = cul.screenshot(save_path=target_jpg, fmt="jpeg", quality=85, max_bytes=12000)
                self.assertEqual(shot.path, target_jpg)
                self.assertLessEqual(os.path.getsize(target_jpg), 12000)
                self.assertEqual(stat.S_IMODE(os.stat(target_jpg).st_mode), 0o600)
                with Image.open(target_jpg) as im:
                    self.assertEqual(im.format, "JPEG")

    def test_monitor_gap_and_offscreen_warning(self):
        cul = ComputerUseLinux.__new__(ComputerUseLinux)
        cul.screens = lambda: [
            {"name": "HDMI-A-3", "x": 0, "y": 0, "w": 1080, "h": 1920},
            {"name": "DP-3", "x": 1080, "y": 0, "w": 1920, "h": 1080},
        ]
        self.assertIsNone(cul.check_point(500, 1500))
        self.assertIsNone(cul.check_point(1500, 500))
        gap_msg = cul.check_point(1500, 1500)
        self.assertIsNotNone(gap_msg)
        self.assertIn("ölü bölgede", gap_msg)
        out_msg = cul.check_point(-10, 10)
        self.assertIsNotNone(out_msg)
        self.assertIn("dışında", out_msg)

    def test_clipboard_newer_owner_is_not_clobbered(self):
        restored: list[bytes] = []
        cleared: list[int] = []
        # Pretend user copied "user-new" while we were pasting "€"
        seq = iter([b"old-text", b"user-new"])
        with mock.patch.object(pi, "call", lambda _ln: ""), \
             mock.patch.object(pi, "_clipboard_get", lambda: next(seq)), \
             mock.patch.object(pi, "_clipboard_snapshot", return_value=[("text/plain;charset=utf-8", b"old-text")]), \
             mock.patch.object(pi, "_clipboard_set", lambda data: restored.append(data) or True), \
             mock.patch.object(pi, "_clipboard_restore", lambda snap: restored.append(snap[0][1]) or True), \
             mock.patch.object(pi, "_clipboard_clear", lambda: cleared.append(1)), \
             mock.patch.object(pi.time, "sleep", lambda _s: None):
            pi.type_text("€")
        self.assertEqual(restored, [b"\xe2\x82\xac"])
        self.assertEqual(cleared, [])


if __name__ == "__main__":
    unittest.main()

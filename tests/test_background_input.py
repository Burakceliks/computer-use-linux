#!/usr/bin/env python3
"""Offline unit tests for background input: virtual pen/touch, CDP DevTools, Hyprland socket."""
from __future__ import annotations

import base64
import hashlib
import http.client
import json
import os
import socket
import struct
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))

from computer_use_linux import background_input as bg, devtools, hyprland_bg, virtual_pen as vp
from computer_use_linux.desktop import ComputerUseLinux


class TestBackgroundInput(unittest.TestCase):
    def test_virtual_pen_events_and_proximity_exit(self):
        events: list[tuple[int, int, int]] = []
        pen = vp.VirtualPen(sink=events.extend)
        pen.click(1000, 2000, button="right", count=1, delay=0)
        self.assertEqual(events[0], (vp.EV_ABS, vp.ABS_X, 1000))
        self.assertEqual(events[1], (vp.EV_ABS, vp.ABS_Y, 2000))
        self.assertEqual(events[2], (vp.EV_KEY, vp.BTN_TOOL_PEN, 1))
        self.assertIn((vp.EV_KEY, vp.BTN_STYLUS2, 1), events)
        self.assertIn((vp.EV_KEY, vp.BTN_STYLUS2, 0), events)
        self.assertEqual(events[-2], (vp.EV_KEY, vp.BTN_TOOL_PEN, 0))

        events.clear()
        pen.drag(0, 0, 100, 200, steps=3, step_delay=0)
        self.assertIn((vp.EV_KEY, vp.BTN_TOUCH, 1), events)
        self.assertIn((vp.EV_KEY, vp.BTN_TOUCH, 0), events)
        self.assertEqual(events[-2], (vp.EV_KEY, vp.BTN_TOOL_PEN, 0))

    def test_virtual_touch_pan_scroll_and_rotation(self):
        events: list[tuple[int, int, int]] = []
        touch = vp.VirtualTouch(sink=events.extend)
        touch.pan_scroll(500, 500, dy=2, dx=0, screen_rect=(0, 0, 1000, 1000),
                         window_rect=(100, 100, 800, 800), rotation=90, step_delay=0)
        tids = [v for t, c, v in events if t == vp.EV_ABS and c == vp.ABS_MT_TRACKING_ID]
        self.assertGreaterEqual(len(tids), 2)
        self.assertGreater(tids[0], 0)
        self.assertEqual(tids[-1], -1)
        self.assertEqual(vp.to_axis(500, 0, 1000), 32768)

    def test_kwin_preflight_blocks_sync_with_mouse(self):
        with mock.patch("os.path.exists", return_value=True), \
             mock.patch("os.access", return_value=True), \
             mock.patch("shutil.which", return_value="/usr/bin/kreadconfig6"), \
             mock.patch.object(vp, "_kcminputrc_bool", return_value=True):
            ok, msg = vp.kwin_preflight()
            self.assertFalse(ok)
            self.assertIn("SyncWithMouse", msg)

    def test_devtools_proc_net_tcp_owner_and_ws_flow(self):
        tcp4 = (
            "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid\n"
            f"   0: 0100007F:2406 00000000:0000 0A 00000000:00000000 00:00000000 00000000  {os.getuid()}\n"
        )
        self.assertEqual(devtools.loopback_listener_uids(tcp4, 9222, ipv6=False), [os.getuid()])
        devtools.verify_listener_owner(9222, tcp4_text=tcp4, tcp6_text="")
        with mock.patch("os.getuid", return_value=99999):
            with self.assertRaises(PermissionError):
                devtools.verify_listener_owner(9222, tcp4_text=tcp4, tcp6_text="")

        tabs = [
            {"id": "1", "type": "page", "title": "Inbox", "url": "https://mail.example"},
            {"id": "2", "type": "page", "title": "Docs", "url": "https://docs.example"},
        ]
        self.assertEqual(devtools.select_tab(tabs, "docs")["id"], "2")
        with self.assertRaises(RuntimeError):
            devtools.select_tab(tabs, "example")  # ambiguous

        # Minimal loopback WS server for insert_text verification
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        port = srv.getsockname()[1]

        def _rx_exact(c, n):
            buf = bytearray()
            while len(buf) < n:
                ch = c.recv(n - len(buf))
                if not ch:
                    return b""
                buf.extend(ch)
            return bytes(buf)

        def ws_server():
            conn, _ = srv.accept()
            with conn:
                req = conn.recv(4096).decode()
                key_line = next(ln for ln in req.splitlines() if ln.lower().startswith("sec-websocket-key:"))
                key = key_line.split(":", 1)[1].strip()
                acc = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
                conn.sendall(
                    f"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {acc}\r\n\r\n".encode()
                )
                probe_count = 0
                for _ in range(8):
                    hdr = _rx_exact(conn, 2)
                    if not hdr:
                        break
                    op = hdr[0] & 0x0F
                    ln = hdr[1] & 0x7F
                    if ln == 126:
                        ln = struct.unpack("!H", _rx_exact(conn, 2))[0]
                    elif ln == 127:
                        ln = struct.unpack("!Q", _rx_exact(conn, 8))[0]
                    mask = _rx_exact(conn, 4)
                    raw = bytes(b ^ mask[i & 3] for i, b in enumerate(_rx_exact(conn, ln)))
                    if op == 0x8:
                        break
                    if op != 0x1:
                        continue
                    msg = json.loads(raw.decode())
                    method = msg["method"]
                    if method == "Runtime.evaluate":
                        probe_count += 1
                        val = ("before" if probe_count == 1 else "beforehi")
                        res = {"result": {"value": {"ok": True, "kind": "input", "secret": False, "value": val, "start": 6, "end": 6}}}
                    else:
                        res = {}
                    out = json.dumps({"id": msg["id"], "result": res}).encode()
                    if len(out) < 126:
                        conn.sendall(bytes([0x81, len(out)]) + out)
                    else:
                        conn.sendall(bytes([0x81, 126]) + struct.pack("!H", len(out)) + out)

        threading.Thread(target=ws_server, daemon=True).start()
        try:
            tabs_ws = [{"id": "t1", "type": "page", "title": "Editor", "url": "http://localhost",
                        "webSocketDebuggerUrl": f"ws://127.0.0.1:{port}/devtools/page/t1"}]
            with mock.patch.object(devtools, "list_tabs", return_value=tabs_ws):
                res = devtools.insert_text("Editor", "hi", port=port, verify_owner=False)
                self.assertTrue(res["ok"] and res["verified"])
        finally:
            srv.close()

    def test_hyprland_bg_batches_and_rejects_non_ascii(self):
        presses = hyprland_bg.text_to_key_presses("Ab!")
        self.assertEqual(presses, [("SHIFT", "a"), ("", "b"), ("SHIFT", "1")])
        with self.assertRaises(ValueError):
            hyprland_bg.text_to_key_presses("ğ")
        self.assertEqual(hyprland_bg.chord_to_key_press("Ctrl+Shift+T"), ("CTRL SHIFT", "t"))

        # Batch chunking (>64)
        batches: list[str] = []

        def fake_sender(payload: str) -> str:
            batches.append(payload)
            n = payload.count("dispatch sendkeystate")
            return "\n\n\n".join(["ok"] * n)

        sent = hyprland_bg.send_key_state("0x123", [("", "a")] * 70, sender=fake_sender)
        self.assertEqual(sent, 70)
        self.assertEqual(len(batches), 2)

    def test_facade_background_delivery_routing(self):
        cul = ComputerUseLinux.__new__(ComputerUseLinux)
        cul.desktop = mock.Mock(name="kde-wayland")
        cul.desktop.name = "kde-wayland"
        with self.assertRaises(ValueError):
            cul.type_text("hi", delivery="focus", browser_tab="Docs")
        with mock.patch.object(devtools, "insert_text", return_value={"ok": True, "route": "devtools"}) as m:
            self.assertTrue(cul.type_text("hi", delivery="background", browser_tab="Docs"))
            m.assert_called_once_with("Docs", "hi")
            self.assertEqual(cul.last_delivery_route, "devtools")


if __name__ == "__main__":
    unittest.main()

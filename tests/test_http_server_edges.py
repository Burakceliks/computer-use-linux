import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "adapters" / "http"))

import server


class TestHttpServerEdges(unittest.TestCase):
    def test_host_name_and_need(self):
        self.assertEqual(server._host_name("127.0.0.1:8788"), "127.0.0.1")
        self.assertEqual(server._host_name("[::1]:8788"), "[::1]")
        self.assertEqual(server._host_name("localhost"), "localhost")
        self.assertEqual(server._need({"x": 7}, "x"), 7)
        with self.assertRaises(server.BadRequest):
            server._need({}, "x")

    def test_batch_validation_and_stop_on_error(self):
        for bad in ({}, {"steps": []}, {"steps": "nope"}, {"steps": [{"method": "batch"}]}, {"steps": [{"method": "launch"}]}):
            with self.assertRaises(server.BadRequest):
                server._batch(bad)

        def fake_dispatch(m, body):
            if m == "boom":
                raise RuntimeError("step failed")
            return {"did": m}

        with mock.patch.object(server, "_dispatch", side_effect=fake_dispatch):
            ok_res = server._batch({"steps": [{"method": "caps"}, {"method": "windows"}]})
            self.assertTrue(ok_res["ok"])
            self.assertEqual(ok_res["skipped"], 0)

            err_res = server._batch({"steps": [{"method": "caps"}, {"method": "boom"}, {"method": "windows"}]})
            self.assertFalse(err_res["ok"])
            self.assertEqual(err_res["skipped"], 1)
            self.assertEqual(len(err_res["steps"]), 2)


    def test_health_endpoint_includes_package_version(self):
        from computer_use_linux import __version__
        handler = object.__new__(server.Handler)
        handler.path = "/health"
        sent = {}
        handler._send = lambda code, obj: sent.update(code=code, obj=obj)
        handler.do_GET()
        self.assertEqual(sent["code"], 200)
        self.assertEqual(sent["obj"], {"ok": True, "version": __version__})
    def test_drag_forwards_button_and_steps_and_validates(self):
        calls = []
        fake_nr = mock.Mock()
        fake_nr.screen_point.side_effect = lambda x, y, _fs: (int(x), int(y))
        def fake_drag(x1, y1, x2, y2, button="left", steps=12):
            if button not in ("left", "right", "middle"):
                raise ValueError(f"bilinmeyen fare düğmesi: {button}")
            calls.append((x1, y1, x2, y2, button, steps))
            return True
        fake_nr.drag.side_effect = fake_drag

        with mock.patch.object(server, "get_nr", return_value=fake_nr):
            res1 = server._dispatch("drag", {"x1": 1, "y1": 2, "x2": 3, "y2": 4})
            self.assertEqual(res1, {"ok": True})
            self.assertEqual(calls[-1], (1, 2, 3, 4, "left", 12))

            res2 = server._dispatch("drag", {"x1": 1, "y1": 2, "x2": 3, "y2": 4, "button": "right", "steps": 6})
            self.assertEqual(res2, {"ok": True})
            self.assertEqual(calls[-1], (1, 2, 3, 4, "right", 6))

            with self.assertRaises(ValueError):
                server._dispatch("drag", {"x1": 1, "y1": 2, "x2": 3, "y2": 4, "button": "side"})
            with self.assertRaises(ValueError):
                server._dispatch("drag", {"x1": 1, "y1": 2, "x2": 3, "y2": 4, "steps": "fast"})
            with self.assertRaises(ValueError):
                server._dispatch("drag", {"x1": 1, "y1": 2, "x2": 3, "y2": 4, "steps": True})


if __name__ == "__main__":
    unittest.main()

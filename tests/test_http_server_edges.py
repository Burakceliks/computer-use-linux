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


    def test_move_endpoint_translates_coords_and_requires_xy(self):
        moved = []
        fake_nr = mock.Mock()
        fake_nr.screen_point.side_effect = lambda x, y, fs: (int(x * 2), int(y * 2)) if fs else (int(x), int(y))
        fake_nr.move.side_effect = lambda x, y: (moved.append((x, y)) or True)

        with mock.patch.object(server, "get_nr", return_value=fake_nr):
            res = server._dispatch("move", {"x": 10, "y": 20, "from_screenshot": True})
            self.assertEqual(res, {"ok": True, "at": [20, 40]})
            self.assertEqual(moved[-1], (20, 40))

            res2 = server._dispatch("move", {"x": 15, "y": 25, "from_screenshot": False})
            self.assertEqual(res2, {"ok": True, "at": [15, 25]})
            self.assertEqual(moved[-1], (15, 25))

            with self.assertRaises(server.BadRequest):
                server._dispatch("move", {"x": 10})


if __name__ == "__main__":
    unittest.main()

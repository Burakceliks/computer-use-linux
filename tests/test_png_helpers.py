#!/usr/bin/env python3
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
from computer_use_linux.platforms import _png


class TestPngHelpers(unittest.TestCase):
    def test_write_png_and_read_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "out.png")
            rgb = bytes([255, 0, 0, 0, 255, 0, 0, 0, 255, 255, 255, 0])
            _png.write_png(p, 2, 2, rgb)
            self.assertEqual(_png.png_size(p), (2, 2))
            self.assertEqual(_png.png_size(os.path.join(tmp, "missing.png")), (0, 0))

    def test_bgrx_to_rgb_and_invalid_dimensions(self):
        self.assertEqual(_png.bgrx_to_rgb(bytes([10, 20, 30, 255])), bytes([30, 20, 10]))
        with self.assertRaises(ValueError):
            _png.write_png("/tmp/unused.png", 0, 2, b"")
        with self.assertRaises(ValueError):
            _png.write_png("/tmp/unused.png", 2, 2, b"\x00")


if __name__ == "__main__":
    unittest.main()

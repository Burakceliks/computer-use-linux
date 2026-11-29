#!/usr/bin/env python3
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
from computer_use_linux import trace


class TestTrace(unittest.TestCase):
    def test_sink_captures_spans_and_marks(self):
        with trace.sink(True) as lines:
            self.assertTrue(trace.enabled())
            with trace.span("outer", items=3) as info:
                info["extra"] = "yes"
                trace.mark("step", n=1)
        self.assertTrue(any("outer" in ln and "items=3" in ln and "extra=yes" in ln for ln in lines))
        self.assertTrue(any("step" in ln and "n=1" in ln for ln in lines))

    def test_disabled_sink_emits_nothing(self):
        with trace.sink(False) as lines:
            self.assertFalse(trace.enabled())
            with trace.span("noop"):
                trace.mark("ignored")
        self.assertEqual(lines, [])


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
from computer_use_linux import lease


class TestLease(unittest.TestCase):
    def test_lease_reentrant_within_same_thread(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = os.environ.get("CUL_HOME")
            os.environ["CUL_HOME"] = tmp
            try:
                p = lease._path()
                self.assertEqual(os.path.dirname(p), tmp)
                with lease.input_lease(timeout=1.0):
                    self.assertTrue(os.path.exists(p))
                    with lease.input_lease(timeout=0.1):
                        pass
            finally:
                if old is None:
                    os.environ.pop("CUL_HOME", None)
                else:
                    os.environ["CUL_HOME"] = old
        self.assertEqual(lease.LeaseTimeout.code, "LEASE_TIMEOUT")


if __name__ == "__main__":
    unittest.main()

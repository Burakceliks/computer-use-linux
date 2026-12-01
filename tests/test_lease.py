#!/usr/bin/env python3
import os
import sys
import tempfile
import unittest
from unittest import mock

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


    def test_empty_and_whitespace_env_var_uses_default_timeout(self):
        for raw in ("", "   ", "\t\n"):
            with mock.patch.dict(os.environ, {"CUL_LEASE_TIMEOUT": raw}, clear=False):
                self.assertEqual(lease._resolve_timeout(None), lease.DEFAULT_TIMEOUT)

    def test_malformed_and_invalid_env_var_raises_value_error(self):
        for raw in ("abc", "-1", "nan", "inf", "-inf"):
            with mock.patch.dict(os.environ, {"CUL_LEASE_TIMEOUT": raw}, clear=False):
                with self.assertRaises(ValueError):
                    with lease.input_lease():
                        pass

    def test_invalid_explicit_timeout_raises_value_error(self):
        for bad in (-0.1, -5, float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(ValueError):
                with lease.input_lease(timeout=bad):
                    pass

    def test_zero_timeout_fails_immediately_without_sleeping_when_locked(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"CUL_HOME": tmp}, clear=False),                  mock.patch.object(lease, "_try_lock", return_value=False),                  mock.patch.object(lease.time, "sleep") as sleep_mock:
                with self.assertRaises(lease.LeaseTimeout):
                    with lease.input_lease(timeout=0):
                        pass
                sleep_mock.assert_not_called()


if __name__ == "__main__":
    unittest.main()

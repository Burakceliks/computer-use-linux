#!/usr/bin/env python3
"""Girdi kirası (core/computer_use_linux/lease.py) — gerçek dosya kilidiyle, geçici dizinde.

Çalıştır:  python3 tests/test_lease.py      (ya da: pytest tests/test_lease.py)
Ekran/DBus gerekmez; yalnızca CUL_HOME altında geçici bir kilit dosyası kullanılır.
"""
import os
import stat
import sys
import tempfile
import threading
import time
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))

from computer_use_linux import lease  # noqa: E402


def _home():
    """Her test kendi CUL_HOME'unu alır; kalan iş parçacığı durumu sıfırlanır."""
    lease._local.depth = 0
    tmp = tempfile.TemporaryDirectory()
    env = {k: v for k, v in os.environ.items() if k != "CUL_LEASE_TIMEOUT"}
    env["CUL_HOME"] = tmp.name
    return tmp, mock.patch.dict(os.environ, env, clear=True)


def _hold_lock_elsewhere():
    """Aynı kilit dosyasını ayrı bir açık dosya tanımlayıcısıyla (başka 'süreç' gibi) tut."""
    fd = os.open(lease._path(), os.O_RDWR | os.O_CREAT, 0o600)
    assert lease._try_lock(fd)
    return fd


def test_lease_error_code():
    assert lease.LeaseTimeout.code == "LEASE_TIMEOUT"
    assert issubclass(lease.LeaseTimeout, RuntimeError)


def test_path_uses_cul_home_and_creates_directory():
    with tempfile.TemporaryDirectory() as tmp:
        target = os.path.join(tmp, "yeni", "alt")
        with mock.patch.dict(os.environ, {"CUL_HOME": target}):
            p = lease._path()
        assert p == os.path.join(target, "computer-use-linux-input.lock")
        assert os.path.isdir(target)


def test_path_falls_back_to_runtime_dir_when_cul_home_unset():
    with tempfile.TemporaryDirectory() as tmp:
        env = {k: v for k, v in os.environ.items() if k != "CUL_HOME"}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(lease, "runtime_dir", lambda: tmp):
            assert lease._path() == os.path.join(tmp, "computer-use-linux-input.lock")


def test_lease_creates_private_lock_file_and_releases_state():
    tmp, env = _home()
    with tmp, env:
        with lease.input_lease(timeout=1):
            assert lease._local.depth == 1
            mode = stat.S_IMODE(os.stat(lease._path()).st_mode)
            assert mode == 0o600, oct(mode)
        assert lease._local.depth == 0


def test_lease_is_reentrant_in_same_thread():
    tmp, env = _home()
    with tmp, env:
        with lease.input_lease(timeout=1):
            with lease.input_lease(timeout=0.01):       # iç içe: kilitlenmez
                assert lease._local.depth == 2
                with lease.input_lease():
                    assert lease._local.depth == 3
            assert lease._local.depth == 1
        assert lease._local.depth == 0


def test_lease_can_be_reacquired_after_release():
    tmp, env = _home()
    with tmp, env:
        for _ in range(3):
            with lease.input_lease(timeout=1):
                pass


def test_lease_times_out_when_held_elsewhere():
    tmp, env = _home()
    with tmp, env:
        holder = _hold_lock_elsewhere()
        try:
            t0 = time.monotonic()
            try:
                with lease.input_lease(timeout=0.2):
                    raise AssertionError("kira alınmamalıydı")
            except lease.LeaseTimeout as e:
                assert "0.2" in str(e)
            assert 0.15 <= time.monotonic() - t0 < 3
            assert lease._local.depth == 0                 # başarısız deneme durumu bozmaz
        finally:
            lease._unlock(holder)
            os.close(holder)


def test_lease_acquired_once_other_holder_releases():
    tmp, env = _home()
    with tmp, env:
        holder = _hold_lock_elsewhere()
        threading.Timer(0.2, lambda: (lease._unlock(holder), os.close(holder))).start()
        with lease.input_lease(timeout=5):
            assert lease._local.depth == 1


def test_lease_is_released_when_body_raises():
    tmp, env = _home()
    with tmp, env:
        try:
            with lease.input_lease(timeout=1):
                raise KeyError("x")
        except KeyError:
            pass
        assert lease._local.depth == 0
        with lease.input_lease(timeout=0.2):                # hemen yeniden alınabilir
            pass


def test_timeout_default_comes_from_environment():
    tmp, env = _home()
    with tmp, env, mock.patch.dict(os.environ, {"CUL_LEASE_TIMEOUT": "0.1"}):
        holder = _hold_lock_elsewhere()
        try:
            t0 = time.monotonic()
            try:
                with lease.input_lease():
                    raise AssertionError("kira alınmamalıydı")
            except lease.LeaseTimeout as e:
                assert "0.1" in str(e)
            assert time.monotonic() - t0 < 3
        finally:
            lease._unlock(holder)
            os.close(holder)


def test_default_timeout_constant():
    assert lease.DEFAULT_TIMEOUT == 15.0


def test_other_thread_is_excluded_while_lease_held():
    tmp, env = _home()
    with tmp, env:
        outcome = {}

        def other():
            lease._local.depth = 0
            try:
                with lease.input_lease(timeout=0.2):
                    outcome["got"] = True
            except lease.LeaseTimeout:
                outcome["got"] = False

        with lease.input_lease(timeout=1):
            t = threading.Thread(target=other)
            t.start()
            t.join()
        assert outcome == {"got": False}


def test_file_descriptor_is_closed_even_on_timeout():
    tmp, env = _home()
    with tmp, env:
        holder = _hold_lock_elsewhere()
        try:
            before = len(os.listdir("/proc/self/fd")) if os.path.isdir("/proc/self/fd") else None
            for _ in range(3):
                try:
                    with lease.input_lease(timeout=0.05):
                        pass
                except lease.LeaseTimeout:
                    pass
            if before is not None:
                assert len(os.listdir("/proc/self/fd")) == before
        finally:
            lease._unlock(holder)
            os.close(holder)


if __name__ == "__main__":
    failed = 0
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    for name, fn in tests:
        try:
            fn()
            print(f"  ✓ {name}")
        except Exception as e:                      # noqa: BLE001
            failed += 1
            print(f"  ✗ {name}: {type(e).__name__}: {e}")
    print(f"LEASE: {len(tests) - failed} geçti, {failed} başarısız")
    raise SystemExit(1 if failed else 0)

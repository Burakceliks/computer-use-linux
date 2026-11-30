"""Girdi kirası (interaction lease): makine genelinde tek yazar.

agent-desktop'tan uyarlanan kavram: birden çok ajan aynı masaüstünde çalışırken
sentetik fare/klavye olayları birbirinin arasına girmesin. Kira yalnızca
gönderim (dispatch) süresince tutulur, öğenin hazır olmasını beklerken değil —
yoksa makinedeki her çağıran sıraya girerdi.
"""
from __future__ import annotations

import math
import os
import threading
import time
from contextlib import contextmanager
from typing import Iterator

from .platforms.base import runtime_dir

DEFAULT_TIMEOUT = 15.0
_local = threading.local()          # aynı süreçte iç içe çağrı kilitlenmesin


class LeaseTimeout(RuntimeError):
    code = "LEASE_TIMEOUT"


def _path() -> str:
    base = os.environ.get("CUL_HOME") or runtime_dir()
    os.makedirs(base, exist_ok=True)
    return os.path.join(base, "computer-use-linux-input.lock")


if os.name == "nt":
    import msvcrt

    def _try_lock(fd: int) -> bool:
        try:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            return False

    def _unlock(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
else:
    import fcntl

    def _try_lock(fd: int) -> bool:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            return False

    def _unlock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)


def _resolve_timeout(timeout: float | None) -> float:
    """Resolve and validate the lease timeout in seconds.

    Unset, empty, or whitespace-only ``CUL_LEASE_TIMEOUT`` falls back to
    ``DEFAULT_TIMEOUT``. Non-numeric, non-finite (NaN/inf), or negative values
    raise ``ValueError`` for both explicit arguments and ``CUL_LEASE_TIMEOUT``.
    """
    if timeout is None:
        raw = os.environ.get("CUL_LEASE_TIMEOUT")
        if raw is None or not raw.strip():
            return DEFAULT_TIMEOUT
        try:
            value = float(raw.strip())
        except ValueError:
            raise ValueError(
                f"CUL_LEASE_TIMEOUT must be a finite non-negative number, got {raw!r}"
            ) from None
        if not math.isfinite(value) or value < 0:
            raise ValueError(
                f"CUL_LEASE_TIMEOUT must be a finite non-negative number, got {raw!r}"
            )
        return value

    if isinstance(timeout, bool):
        raise ValueError(f"timeout must be a finite non-negative number, got {timeout!r}")
    try:
        value = float(timeout)
    except (TypeError, ValueError):
        raise ValueError(
            f"timeout must be a finite non-negative number, got {timeout!r}"
        ) from None
    if not math.isfinite(value) or value < 0:
        raise ValueError(f"timeout must be a finite non-negative number, got {timeout!r}")
    return value


@contextmanager
def input_lease(timeout: float | None = None) -> Iterator[None]:
    """Fiziksel girdi gönderirken tutulan kilit. Başka süreç tutuyorsa
    `timeout` saniye beklenir, sonra LeaseTimeout.

    `timeout` None ise `CUL_LEASE_TIMEOUT` ortam değişkeni okunur; tanımsız,
    boş veya yalnızca boşluk içeriyorsa `DEFAULT_TIMEOUT` kullanılır. Negatif,
    sonlu olmayan (NaN/inf) veya sayısal olmayan değerler `ValueError` fırlatır.
    `timeout=0` tek seferlik beklemesiz deneme yapar."""
    resolved_timeout = _resolve_timeout(timeout)
    if getattr(_local, "depth", 0):
        _local.depth += 1
        try:
            yield
        finally:
            _local.depth -= 1
        return
    timeout = resolved_timeout
    fd = os.open(_path(), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        deadline = time.monotonic() + timeout
        while not _try_lock(fd):
            if time.monotonic() >= deadline:
                raise LeaseTimeout(f"başka bir ajan {timeout:g} sn'dir fare/klavyeyi "
                                   "kullanıyor — sonra yeniden deneyin")
            time.sleep(0.05)
        _local.depth = 1
        try:
            yield
        finally:
            _local.depth = 0
            _unlock(fd)
    finally:
        os.close(fd)

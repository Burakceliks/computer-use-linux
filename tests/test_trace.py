#!/usr/bin/env python3
"""Zamanlama izi (core/computer_use_linux/trace.py) — saf mantık.

Çalıştır:  python3 tests/test_trace.py      (ya da: pytest tests/test_trace.py)
"""
import io
import os
import re
import sys
import threading
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))

from computer_use_linux import trace  # noqa: E402


def _reset():
    """İş parçacığı yerel durumunu ve ortamı temiz başlat."""
    for attr in ("sink", "forced", "depth"):
        if hasattr(trace._local, attr):
            delattr(trace._local, attr)


def _env(value):
    env = {k: v for k, v in os.environ.items() if k != "CUL_TRACE"}
    if value is not None:
        env["CUL_TRACE"] = value
    return mock.patch.dict(os.environ, env, clear=True)


# ----------------------------------------------------------------- enabled()
def test_enabled_follows_env_var():
    _reset()
    for val, want in ((None, False), ("", False), ("0", False), ("1", True), ("yes", True)):
        with _env(val):
            assert trace.enabled() is want, val


def test_forced_overrides_environment():
    _reset()
    with _env("1"):
        with trace.sink(False):
            assert trace.enabled() is False
    with _env(None):
        with trace.sink(True):
            assert trace.enabled() is True


# ------------------------------------------------------------------- span()
def test_span_disabled_yields_info_and_writes_nothing():
    _reset()
    err = io.StringIO()
    with _env(None), mock.patch.object(sys, "stderr", err):
        with trace.span("x", a=1) as info:
            info["b"] = 2
    assert err.getvalue() == ""
    assert info == {"a": 1, "b": 2}


def test_span_enabled_writes_line_to_stderr_with_info():
    _reset()
    err = io.StringIO()
    with _env("1"), mock.patch.object(sys, "stderr", err):
        with trace.span("ağaç okuma", kip="hafif") as info:
            info["dugum"] = 412
    line = err.getvalue()
    assert re.fullmatch(r"\[trace\] ağaç okuma \d+\.\d ms kip=hafif dugum=412\n", line), line


def test_span_skips_none_values_and_strips_trailing_space():
    _reset()
    with _env("1"), trace.sink(True) as lines:
        with trace.span("a", skip=None):
            pass
    assert len(lines) == 1
    assert re.fullmatch(r"a \d+\.\d ms", lines[0]), lines[0]
    assert "skip" not in lines[0]


def test_nested_spans_indent_by_depth_and_inner_finishes_first():
    _reset()
    with _env("1"), trace.sink(True) as lines:
        with trace.span("dis"):
            with trace.span("ic"):
                with trace.span("en-ic"):
                    pass
    assert len(lines) == 3
    assert lines[0].startswith("    en-ic ")
    assert lines[1].startswith("  ic ")
    assert lines[2].startswith("dis ")


def test_span_emits_and_restores_depth_when_body_raises():
    _reset()
    with _env("1"), trace.sink(True) as lines:
        try:
            with trace.span("hatali"):
                raise ValueError("boom")
        except ValueError:
            pass
        assert getattr(trace._local, "depth", 0) == 0
    assert len(lines) == 1 and lines[0].startswith("hatali ")


def test_span_duration_is_milliseconds():
    _reset()
    clock = iter([100.0, 100.25])
    with _env("1"), trace.sink(True) as lines, \
            mock.patch.object(trace.time, "perf_counter", lambda: next(clock)):
        with trace.span("x"):
            pass
    assert lines == ["x 250.0 ms"], lines


# -------------------------------------------------------------------- mark()
def test_mark_disabled_is_silent():
    _reset()
    err = io.StringIO()
    with _env(None), mock.patch.object(sys, "stderr", err):
        trace.mark("basla")
    assert err.getvalue() == ""


def test_mark_reports_time_since_process_start():
    _reset()
    with _env("1"), trace.sink(True) as lines, \
            mock.patch.object(trace, "T0", 10.0), \
            mock.patch.object(trace.time, "perf_counter", lambda: 10.5):
        trace.mark("hazir", n=3)
        trace.mark("bos")
    assert lines == ["hazir @500.0 ms n=3", "bos @500.0 ms"], lines


# -------------------------------------------------------------------- sink()
def test_sink_collects_lines_and_restores_previous_state():
    _reset()
    with trace.sink(True) as outer:
        trace._emit("bir")
        with trace.sink(True) as inner:
            trace._emit("iki")
        trace._emit("uc")
    assert outer == ["bir", "uc"]
    assert inner == ["iki"]
    assert getattr(trace._local, "sink", None) is None
    assert getattr(trace._local, "forced", None) is None


def test_sink_restores_state_after_exception():
    _reset()
    try:
        with trace.sink(True):
            raise RuntimeError("x")
    except RuntimeError:
        pass
    assert getattr(trace._local, "sink", None) is None


def test_sink_is_thread_local():
    _reset()
    seen = {}

    def worker():
        seen["sink"] = getattr(trace._local, "sink", None)
        seen["forced"] = getattr(trace._local, "forced", None)

    with trace.sink(True):
        t = threading.Thread(target=worker)
        t.start()
        t.join()
    assert seen == {"sink": None, "forced": None}


def test_emit_without_sink_writes_prefixed_line_to_stderr():
    _reset()
    err = io.StringIO()
    with mock.patch.object(sys, "stderr", err):
        trace._emit("merhaba")
    assert err.getvalue() == "[trace] merhaba\n"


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
    print(f"TRACE: {len(tests) - failed} geçti, {failed} başarısız")
    raise SystemExit(1 if failed else 0)

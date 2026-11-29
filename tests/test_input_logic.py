#!/usr/bin/env python3
"""Yedek giriş araçları (wtype/dotool/xdotool) ve ajan kimliği — saf mantık.
Gerçek giriş göndermez: alt süreçler sahtedir."""
import json
import os
import sys
import tempfile
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))

from computer_use_linux import agent  # noqa: E402
from computer_use_linux import input as inp  # noqa: E402

results: list[tuple[str, bool]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok))
    print(("  ✓ " if ok else "  ✗ ") + name + (f" — {detail}" if detail else ""))


# ------------------------------------------------------------ tuş ayrıştırma
check("ctrl+shift+t", inp._parse_combo("ctrl+shift+t") == (["ctrl", "shift"], "t"))
check("ctrl++ → artı tuşu", inp._parse_combo("ctrl++") == (["ctrl"], "plus"), str(inp._parse_combo("ctrl++")))
check("tek + → artı tuşu", inp._parse_combo("+") == ([], "plus"))
check("boş combo", inp._parse_combo("") == ([], ""))


class _Done:
    returncode = 0


# ------------------------------------------------------- dotool enjeksiyonu
fed: list[bytes] = []
with mock.patch.object(inp, "available_tools", lambda: {"dotool": True}), \
        mock.patch.object(inp.subprocess, "run", lambda cmd, **k: fed.append(k["input"]) or _Done()):
    inp.type_text("merhaba\nkey super+r")
lines = fed[0].decode().splitlines()
check("dotool: satır sonu yeni komut olmaz (enjeksiyon yok)",
      lines == ["type merhaba", "key enter", "type key super+r"], str(lines))

# ------------------------------------------------------ xdotool tuş adları
ran: list[list[str]] = []
with mock.patch.object(inp, "available_tools", lambda: {"xdotool": True}), \
        mock.patch.object(inp, "_run", lambda cmd, **k: ran.append(cmd) or True):
    inp.key("enter")
    inp.key("super+esc")
check("xdotool: enter → Return", ran[0] == ["xdotool", "key", "Return"], str(ran[0]))
check("xdotool: super+esc → super+Escape", ran[1] == ["xdotool", "key", "super+Escape"], str(ran[1]))

# ------------------------------------------------------------ ajan kimliği
check("Türkçe ad ASCII'ye", agent.clean("Kırmızı Ajan") == "kirmizi-ajan")
emoji = agent.clean("🤖")
check("ASCII'ye çevrilemeyen ad boşalmaz", bool(emoji) and emoji != agent.clean("日本語"), emoji)
long_a, long_b = agent.clean("x" * 30 + "a"), agent.clean("x" * 30 + "b")
check("uzun adlar çakışmaz ve 24 karakteri aşmaz",
      long_a != long_b and len(long_a) <= 24 and len(long_b) <= 24, f"{long_a} {long_b}")
check("boş ad → kimliksiz", agent.clean("") == "" and agent.clean("   ") == "")
check("güvenli karakterler", all(c.isalnum() or c in "-_" for c in emoji + long_a))

with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"CUL_HOME": tmp}):
    with open(os.path.join(tmp, "computer-use-linux-agents.json"), "w") as f:
        json.dump({"bozuk": {"seen": 9e18}, "eski": "metin"}, f)
    try:
        s = agent.slot("yeni")
        check("bozuk renk kaydı slot()'u düşürmez", s >= 0, str(s))
    except Exception as e:
        check("bozuk renk kaydı slot()'u düşürmez", False, repr(e))

# ------------------------------------------------- CLI: '-' ile başlayan metin
sys.path.insert(0, os.path.join(HERE, "..", "adapters", "cli"))
import computer_use_linux_cli as cli  # noqa: E402

parser = cli.build_parser()
for argv, want in ((["type", "-hello"], ("-hello", None)),
                   (["fill", "@a:e1", "-x", "--enter"], ("-x", True)),
                   (["term-send", "t:1", "-ls", "--key", "Enter"], ("-ls", False)),
                   (["term-send", "t:1", "-ls", "--key=Enter"], ("-ls", False)),
                   (["type", "--", "-z"], ("-z", None)),
                   (["type", "-rf", "--window", "win:{1}"], ("-rf", None))):
    ns = parser.parse_args(cli._protect_dash_text(parser, argv))
    got = (ns.text, getattr(ns, "enter", None))
    check(f"CLI {' '.join(argv)} → metin {want[0]!r}", got == want, str(got))

ns_fill = parser.parse_args(cli._protect_dash_text(parser, ["fill", "@a:e1", "-x", "--enter"]))
check("CLI fill -x --enter → ref ve enter korunur",
      ns_fill.ref == "@a:e1" and ns_fill.text == "-x" and ns_fill.enter is True,
      repr((ns_fill.ref, ns_fill.text, ns_fill.enter)))
for argv_ts in (["term-send", "t:1", "-ls", "--key", "Enter"],
                ["term-send", "t:1", "-ls", "--key=Enter"]):
    ns_ts = parser.parse_args(cli._protect_dash_text(parser, argv_ts))
    check(f"CLI {' '.join(argv_ts)} → ref/enter/key korunur",
          ns_ts.ref == "t:1" and ns_ts.text == "-ls" and ns_ts.enter is False and ns_ts.key == ["Enter"],
          repr((ns_ts.ref, ns_ts.text, ns_ts.enter, ns_ts.key)))

# ------------------------------- yedek ekran görüntüsünde HiDPI ölçek/orijin
from computer_use_linux.desktop import ComputerUseLinux  # noqa: E402
from computer_use_linux.models import Screenshot  # noqa: E402

nr = ComputerUseLinux.__new__(ComputerUseLinux)
nr.screens = lambda: [{"name": "A", "x": -1920, "y": 0, "w": 1920, "h": 1080},
                      {"name": "B", "x": 0, "y": 0, "w": 1280, "h": 1080}]
sh = nr._fit_geometry(Screenshot("p", 6400, 2160))
check("yedek araç: 2x HiDPI + negatif orijin türetilir",
      sh.scale == 2.0 and sh.origin == (-1920, 0) and sh.to_screen(6400, 2160) == (1280, 1080),
      f"{sh.scale} {sh.origin}")
sh = nr._fit_geometry(Screenshot("p", 800, 600))
check("masaüstüyle orantısız görüntüye dokunulmaz", sh.scale == 1.0 and sh.origin == (0, 0))
sh = nr._fit_geometry(Screenshot("p", 100, 100, scale=1.5, origin=(5, 5)))
check("arka ucun bildirdiği ölçek korunur", sh.scale == 1.5 and sh.origin == (5, 5))

# ------------------------------------------------ MCP: adlar, şekiller, kodlar
try:
    sys.path.insert(0, os.path.join(HERE, "..", "adapters", "mcp"))
    import server as mcp_srv  # noqa: E402
except Exception as e:                       # mcp paketi yoksa atla
    mcp_srv = None
    print(f"  ⊘ MCP mantığı atlandı: {e}")

if mcp_srv is not None:
    class _Stale(Exception):
        code = "STALE_REF"

    class _FakeNr:
        def __init__(self):
            self.clicked, self.scrolled = [], []

        def click(self, ref):
            if ref == "bayat":
                raise _Stale("öğe değişti")
            self.clicked.append(ref)
            return True

        def screen_point(self, x, y, fs):
            return int(x), int(y)

        def click_at(self, x, y, button="left", count=1):
            self.clicked.append((x, y))

        def scroll(self, dy, dx=0, at=None):
            self.scrolled.append((dy, dx, at))
            return True

        def windows(self):
            return []

    fake = _FakeNr()
    with mock.patch.object(mcp_srv, "_get_desktop", lambda: fake):
        check("MCP eski ad takma ad olarak çalışır",
              json.loads(mcp_srv.computer_use_linux_click("@a:e1")) is True and fake.clicked[-1] == "@a:e1")
        raw = mcp_srv.cul_click_at(10, 20)
        check("MCP sonucu tek satır sıkı JSON (girinti yok)",
              isinstance(raw, str) and "\n" not in raw and ": " not in raw, repr(raw)[:80])
        r = json.loads(raw)
        check("MCP cul_click_at 'ok' alanı döner", r.get("ok") is True and r["clicked"] == [10, 20], str(r))
        mcp_srv.cul_scroll(2, horizontal=-3)
        check("MCP yatay kaydırma", fake.scrolled[-1] == (2, -3, None), str(fake.scrolled))
        b = json.loads(mcp_srv.cul_batch([{"tool": "click", "args": {"ref": "bayat"}}], after=False))
        step = b["steps"][0] if "steps" in b else b
        check("MCP batch hatası kodu taşır (HTTP ile aynı)",
              step.get("code") == "STALE_REF", str(b)[:120])

# ------------------------------------------------- HTTP: şekiller ve seçenekler
import importlib.util  # noqa: E402

# MCP adaptörü de "server" adında: dosyadan ayrı adla yükle, çakışmasın
_spec = importlib.util.spec_from_file_location(
    "cul_http_server", os.path.join(HERE, "..", "adapters", "http", "server.py"))
http_srv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(http_srv)


class _Amb(Exception):
    code = "AMBIGUOUS_TARGET"
    details = {"candidates": ["@a:e1", "@a:e2"]}


class _HttpNr:
    def __init__(self):
        self.scrolled, self.points = [], []

    def scroll(self, dy, dx=0, at=None):
        self.scrolled.append((dy, dx, at))
        return True

    def screen_point(self, x, y, fs):
        self.points.append(fs)
        return int(x), int(y)

    def click_at(self, *a, **k):
        pass

    def click(self, ref):
        raise _Amb("birden fazla aday")

    def windows(self):
        return []


hn = _HttpNr()
with mock.patch.object(http_srv, "get_nr", lambda: hn):
    http_srv._dispatch("scroll", {"steps": 1, "horizontal": 4})
    check("HTTP yatay kaydırma", hn.scrolled[-1] == (1, 4, None), str(hn.scrolled))
    http_srv._dispatch("click_at", {"x": 1, "y": 2})
    with mock.patch.object(http_srv, "FROM_SHOT_DEFAULT", True):
        http_srv._dispatch("click_at", {"x": 1, "y": 2})
        http_srv._dispatch("click_at", {"x": 1, "y": 2, "from_screenshot": False})
    check("HTTP from_screenshot: varsayılan ekran, seçenekle görüntü, istek kazanır",
          hn.points == [False, True, False], str(hn.points))
    b = http_srv._batch({"steps": [{"method": "click", "ref": "@a:e9"}]})
    check("HTTP batch hatası adayları taşır",
          b["steps"][0].get("candidates") == ["@a:e1", "@a:e2"], str(b)[:120])

# --------------------------------------- servis: kod değişince kendini kapatır
import subprocess  # noqa: E402
import time  # noqa: E402

with tempfile.TemporaryDirectory() as tmp:
    sock = os.path.join(tmp, "svc.sock")
    flag = os.path.join(tmp, "changed")
    child = f"""
import os, sys
sys.path[:0] = [{os.path.join(HERE, '..', 'core')!r}, {os.path.join(HERE, '..', 'adapters', 'cli')!r}]
import computer_use_linux_cli as c
class _Nr:
    def close(self): pass
c._get_nr = lambda **k: _Nr()
c._STAMP_CHECK = 0.2
c._code_stamp = lambda: "yeni" if os.path.exists({flag!r}) else "eski"
sys.exit(c._serve({sock!r}))
"""
    env = {**os.environ, "CUL_SERVICE_IDLE": "60"}
    proc = subprocess.Popen([sys.executable, "-c", child], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        if os.path.exists(sock):
            break
        time.sleep(0.05)
    time.sleep(0.5)
    alive = proc.poll() is None
    open(flag, "w").close()
    try:
        rc = proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        rc = None
    check("servis kod değişince kapanır (eski izleyiciler KWin'de birikmez)",
          alive and rc == 0 and not os.path.exists(sock), f"canlıydı={alive} rc={rc}")

# -------------------------- _click_backend kapsam içi önbelleği temizler
from contextlib import nullcontext  # noqa: E402
from computer_use_linux import desktop as _desktop  # noqa: E402


class _FakeClickGui:
    def click(self, bref):
        return True


_nr_click = object.__new__(_desktop.ComputerUseLinux)
_nr_click.long_lived = False
_nr_click._memo = None
_nr_click._backends = {"gui": _FakeClickGui()}
_nr_click._safe_rect = lambda bref: (None, False)
_nr_click._lease = lambda: nullcontext()
with _nr_click._scope():
    _nr_click._memo["stale"] = ["old"]
    _clicked = _nr_click._click_backend("@a:e1")
    check("_click_backend başarılı erişilebilirlik tıkında _memo'yu temizler",
          _clicked is True and _nr_click._memo == {}, repr(_nr_click._memo))

# -------------------------- scroll() kapsam içi önbelleği temizler
class _FakeScrollDesktop:
    def __init__(self):
        self.calls = []

    def scroll(self, dy, dx):
        self.calls.append((dy, dx))


_nr_scroll = object.__new__(_desktop.ComputerUseLinux)
_nr_scroll.long_lived = False
_nr_scroll._memo = None
_nr_scroll.desktop = _FakeScrollDesktop()
_nr_scroll._lease = lambda: nullcontext()
with _nr_scroll._scope():
    _nr_scroll._memo["stale"] = ["old"]
    _scrolled = _nr_scroll.scroll(3)
    check("scroll() kapsam içi _memo'yu temizler",
          _scrolled is True and _nr_scroll.desktop.calls == [(3, 0)] and _nr_scroll._memo == {},
          f"scrolled={_scrolled} calls={_nr_scroll.desktop.calls} memo={_nr_scroll._memo!r}")

# -------------------------- servis _serve_one '-' ile başlayan metni korur
from contextlib import redirect_stderr, redirect_stdout  # noqa: E402
from computer_use_linux import trace as _trace  # noqa: E402

_serve_args = []
with mock.patch.object(cli, "_execute", lambda _nr, a: (_serve_args.append(a), 0)[1]):
    _serve_reply = cli._serve_one(
        None, parser, {"argv": ["type", "--status"]},
        _trace, redirect_stdout, redirect_stderr,
    )
check("servis _serve_one '--' metin argümanını korur",
      _serve_reply["code"] == 0 and len(_serve_args) == 1 and _serve_args[0].text == "--status",
      f"reply={_serve_reply!r} args={_serve_args!r}")

ok = sum(1 for _, o in results if o)
print(f"GİRİŞ MANTIĞI: {ok} geçti, {len(results) - ok} başarısız")
sys.exit(0 if ok == len(results) else 1)

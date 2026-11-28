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
                   (["type", "--", "-z"], ("-z", None)),
                   (["type", "-rf", "--window", "win:{1}"], ("-rf", None))):
    ns = parser.parse_args(cli._protect_dash_text(parser, argv))
    got = (ns.text, getattr(ns, "enter", None))
    check(f"CLI {' '.join(argv)} → metin {want[0]!r}", got == want, str(got))

ok = sum(1 for _, o in results if o)
print(f"GİRİŞ MANTIĞI: {ok} geçti, {len(results) - ok} başarısız")
sys.exit(0 if ok == len(results) else 1)

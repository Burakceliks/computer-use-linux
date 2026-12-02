#!/usr/bin/env python3
"""Ajan imleci boyama (agent_cursor.tint_cursor) ve görünüm kipi — X gerektirmez.

Kullanıcının kendi okuyla aynı görünen ajan imleci gerçek fareden ayırt
edilemiyordu; varsayılan artık temanın okunu ajan rengine boyamak. Dolgu
koyu (Breeze, Bibata Slate) da olsa açık (Adwaita) da olsa dolgu ajan rengi,
kenar koyu olmalı.
"""
import os
import sys
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))

from computer_use_linux import agent_cursor as ac  # noqa: E402
from computer_use_linux.cursor_theme import CursorImage  # noqa: E402

results: list[tuple[str, bool]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok))
    print(("  ✓ " if ok else "  ✗ ") + name + (f" — {detail}" if detail else ""))


def bgra(rgb, a=255):
    """Ön-çarpılmış BGRA piksel."""
    r, g, b = rgb
    return bytes((b * a // 255, g * a // 255, r * a // 255, a))


def image(fill, edge, n_fill=12, n_edge=4, extra=b""):
    """Basit "imleç": çoğunluğu dolgu, azı kenar, bir saydam piksel."""
    px = bgra(fill) * n_fill + bgra(edge) * n_edge + bytes(4) + extra
    n = len(px) // 4
    return CursorImage(n, 1, 0, 0, px, "sahte")


def rgb_at(img, i):
    b, g, r, a = img.argb[i * 4:i * 4 + 4]
    return (r * 255 // a, g * 255 // a, b * 255 // a) if a else None


def close(c1, c2, tol=6):
    return c1 is not None and all(abs(x - y) <= tol for x, y in zip(c1, c2))


color = (0x6e, 0xe7, 0xa8)

# Koyu dolgu + açık kenar (Breeze / Bibata Slate)
img = image(fill=(31, 38, 43), edge=(112, 128, 144))
t = ac.tint_cursor(img, color)
check("koyu dolgu → ajan rengi", close(rgb_at(t, 0), color), str(rgb_at(t, 0)))
check("açık kenar → koyu kenar", close(rgb_at(t, 12), ac.EDGE), str(rgb_at(t, 12)))
check("saydam piksel saydam kalır", t.argb[16 * 4 + 3] == 0)
check("boyut ve uç noktası korunur", (t.w, t.h, t.hot_x, t.hot_y) == (img.w, img.h, 0, 0))

# Açık dolgu + koyu kenar (Adwaita / Breeze Light)
img = image(fill=(250, 250, 250), edge=(0, 0, 0))
t = ac.tint_cursor(img, color)
check("açık dolgu → ajan rengi", close(rgb_at(t, 0), color), str(rgb_at(t, 0)))
check("koyu kenar → koyu kenar", close(rgb_at(t, 12), ac.EDGE), str(rgb_at(t, 12)))

# Yarı saydam kenar: alfa korunur, renk ön-çarpılmış kalır
img = image(fill=(250, 250, 250), edge=(0, 0, 0), extra=bgra((250, 250, 250), 128))
t = ac.tint_cursor(img, color)
a = t.argb[-4 + 3]
check("yarı saydam pikselin alfası korunur", a == 128, str(a))
check("ön-çarpılmış: renk kanalları alfayı geçmez", max(t.argb[-4:-1]) <= a, str(tuple(t.argb[-4:])))

# Görünüm kipi
for val, want in (("", "auto"), ("1", "1"), ("tint", "tint"), ("arrow", "arrow"),
                  ("0", "auto"), ("yanlış", "auto")):
    with mock.patch.dict(os.environ, {"CUL_CURSOR_THEME": val}):
        got = ac.cursor_theme_mode()
    check(f"CUL_CURSOR_THEME={val!r} → {want}", got == want, got)

# Kendi yumuşak klasik okumuz (Bibata kurulu değilken varsayılan)
a = ac.smooth_arrow(color)
if a is None:
    check("yumuşak ok: Pillow yok, atlandı", True)
else:
    check("yumuşak ok: ucu dolgu payında", (a.hot_x, a.hot_y) == (2, 2), f"{a.hot_x},{a.hot_y}")
    alphas = a.argb[3::4]
    check("yumuşak ok: yarı saydam kenar pikselleri var (kenar yumuşatılmış)",
          any(0 < x < 255 for x in alphas))
    fills = [i // 4 for i in range(0, len(a.argb), 4) if a.argb[i + 3] == 255
             and close(rgb_at(a, i // 4), color, 10)]
    check("yumuşak ok: dolgu ajan renginde", len(fills) > 40, str(len(fills)))

ok = sum(1 for _, o in results if o)
print(f"İMLEÇ BOYAMA: {ok} geçti, {len(results) - ok} başarısız")
sys.exit(0 if ok == len(results) else 1)

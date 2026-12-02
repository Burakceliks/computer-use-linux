#!/usr/bin/env python3
"""Ajan imleci — platformdan bağımsız çekirdek.

Ajanın KENDİ görünür imleci: küçük, her şeyin üstünde, tıklamaları arkaya
geçiren (click-through) bir pencere. Kullanıcının faresine dokunmaz.

    arka uç      Linux  → xcursor.XAgentCursor   (X11/XWayland override-redirect)
                 Windows→ wincursor.WinAgentCursor (katmanlı WS_EX_TRANSPARENT pencere)
                 macOS  → maccursor.MacAgentCursor (NSWindow, ignoresMouseEvents)

Hepsi aynı hareketi (minimum-jerk + kavis, 120 FPS) ve aynı daemon'ı kullanır;
yalnızca pencereyi yerleştirme ve çizme kısmı platforma özeldir.

Daemon protokolü (satır başına bir komut, yanıt bir satır):
    MOVE x y [sn — yoksa mesafeye göre] | CLICK | SHOW | HIDE | PING | QUIT

Taşıma: POSIX'te kullanıcıya özel Unix soketi (0600). Windows'ta 127.0.0.1
üzerinde rastgele bir TCP portu; port ve 32 baytlık belirteç kullanıcının
geçici dizinindeki bir dosyada durur ve her bağlantının ilk satırı belirteç
olmalıdır (aynı makinedeki başka kullanıcılar imleci süremez).

Pencere işlemleri hep daemon'ın ANA iş parçacığında yapılır (Win32 ve AppKit
pencerenin sahibi olan iş parçacığını ister); bağlantılar iş kuyruğuna yazar.

Beklemesiz kullanım (v0.7): istemci komutları yazıp bağlantıyı hemen kapatabilir
(`batch(..., wait=0)`); daemon kalan komutları yine sırayla çalıştırır. Daemon
yoksa `spawn_daemon(display, komutlar)` onu arka planda başlatır ve komutları
ilk iş olarak çalıştırır — çağıran hiç beklemez. Tek örnek bir kilit dosyasıyla
korunur: aynı anda başlatılan ikinci daemon komutlarını birinciye iletip çıkar.
"""
from __future__ import annotations

import contextlib
import hmac
import json
import math
import os
import queue
import secrets
import socket
import sys
import threading
import time
from typing import Optional

BOX = 56                       # pencere kenarı (px) — ok sığsın
IDLE_SEC = 6.0                 # son komuttan bu kadar sonra imleç gizlenir
LINGER_SEC = 900.0             # gizli daemon bu kadar boşta kalırsa kapanır (yeniden başlatma maliyeti yok)
HOT = 16                       # okun ucunun pencere içindeki yeri (x = y); hedef nokta
COLOR = (0x6e, 0xe7, 0xa8)     # yerleşik ok dolgusu #6ee7a8
EDGE = (0x10, 0x14, 0x12)      # yerleşik ok kenarı
# Paralel ajanlar (CUL_AGENT): her ajanın daemon'ı ayrı süreçtir ve kendi
# renginde yerleşik oku çizer (tema imleci herkeste aynı görünürdü).
# Material Bibata teması kuruluysa ok o temadan çizilir.
AGENT_THEME: Optional[str] = None
if os.environ.get("CUL_AGENT", "").strip():
    try:
        from . import agent as _agent
    except ImportError:                       # betik olarak çalıştırıldı
        from computer_use_linux import agent as _agent
    COLOR = _agent.color()
    AGENT_THEME = _agent.theme()

# Standart ok imleci (ucu 0,0'da; birim = piksel). Breeze/Adwaita oranları.
ARROW = [(0, 0), (0, 22), (5.2, 17), (9.2, 26.5), (13.6, 24.6), (9.6, 15.8), (16.5, 15.8)]

FPS = 120                      # hareket kare hızı


# ------------------------------------------------------------------ hareket
def move_duration(dist: float) -> float:
    """Fitts benzeri ama kısa: göz hareketi fark etsin, süzülme hissi olmasın (sn)."""
    return min(0.3, 0.1 + 0.045 * math.log2(1 + dist / 24))


def min_jerk(t: float) -> float:
    """Minimum-jerk konum profili: 10t³ − 15t⁴ + 6t⁵ (uçlarda hız ve ivme 0)."""
    t = max(0.0, min(1.0, t))
    return t * t * t * (10 + t * (-15 + 6 * t))


def arc_control(sx: float, sy: float, x: float, y: float) -> tuple[float, float]:
    """Kavis için ikinci derece Bezier kontrol noktası: orta noktadan, yola dik,
    mesafenin %3'ü kadar (en çok 16 px): neredeyse düz, savrulmaz."""
    dx, dy = x - sx, y - sy
    dist = math.hypot(dx, dy) or 1.0
    off = min(16.0, dist * 0.03)
    nx, ny = -dy / dist, dx / dist
    if ny > 0:                  # kavis yukarı doğru bükülsün
        nx, ny = -nx, -ny
    return (sx + x) / 2 + nx * off, (sy + y) / 2 + ny * off


def bezier(sx, sy, cx, cy, x, y, s: float) -> tuple[float, float]:
    u = 1 - s
    return (u * u * sx + 2 * u * s * cx + s * s * x,
            u * u * sy + 2 * u * s * cy + s * s * y)


# ------------------------------------------------------------------- çizim
def _inside(px: float, py: float, poly: list[tuple[float, float]]) -> bool:
    """Çift-tek kuralı ile nokta çokgen içinde mi."""
    hit = False
    j = len(poly) - 1
    for i, (xi, yi) in enumerate(poly):
        xj, yj = poly[j]
        if (yi > py) != (yj > py) and px < (xj - xi) * (py - yi) / (yj - yi) + xi:
            hit = not hit
        j = i
    return hit


def arrow_spans(poly=ARROW) -> tuple[list[tuple[int, int, int]], list[tuple[int, int, int]]]:
    """Oku satır aralıklarına çevir: (kenar, dolgu) — her öğe (x, y, genişlik).

    Kenar = çokgenin içinde olup 1 px komşusu dışarıda kalan pikseller."""
    w = int(max(x for x, _ in poly)) + 3
    h = int(max(y for _, y in poly)) + 3
    inside = [[_inside(x + 0.5, y + 0.5, poly) for x in range(w)] for y in range(h)]

    def at(x, y):
        return 0 <= y < h and 0 <= x < w and inside[y][x]

    edge = [[False] * w for _ in range(h)]
    fill = [[False] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            if at(x, y):
                ring = all(at(x + dx, y + dy) for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)))
                (fill if ring else edge)[y][x] = True

    def spans(grid):
        out = []
        for y, row in enumerate(grid):
            x = 0
            while x < w:
                if row[x]:
                    x0 = x
                    while x < w and row[x]:
                        x += 1
                    out.append((x0, y, x - x0))
                else:
                    x += 1
        return out
    return spans(edge), spans(fill)


def tint_cursor(img, rgb=None):
    """Tema/sistem okunu ajan rengine boya: açık dolgu renk alır, koyu kenar
    koyu kalır, yumuşak kenarlar korunur. Kullanıcının kendi okuyla aynı
    görünen ajan imleci gerçek fareden ayırt edilemiyordu.

    img.argb ön-çarpılmış BGRA; dönen CursorImage da öyle."""
    r, g, b = rgb or COLOR
    er, eg, eb = EDGE
    src = img.argb
    out = bytearray(len(src))
    lums = {}
    for i in range(0, len(src), 4):
        a = src[i + 3]
        if a == 0:
            continue
        # ön-çarpımı kaldır, parlaklığı (0..1) bul
        sb, sg, sr = (src[i] * 255 + a // 2) // a, (src[i + 1] * 255 + a // 2) // a, \
            (src[i + 2] * 255 + a // 2) // a
        lums[i] = min(255, (sr * 299 + sg * 587 + sb * 114) // 1000) / 255
    # Dolgu, opak piksellerin çoğunluğudur: Breeze'de siyah dolgu + beyaz kenar,
    # Adwaita/Breeze Light'ta tersi. Dolgu hep ajan rengi, kenar hep koyu olsun.
    solid = [v for i, v in lums.items() if src[i + 3] == 255] or list(lums.values())
    lo, hi = (min(solid), max(solid)) if solid else (0.0, 1.0)
    span = hi - lo if hi - lo > 0.05 else 1.0
    mid = sum(solid) / len(solid) if solid else 0.5
    dark_fill = (mid - lo) / span < 0.5     # dolgu temanın koyu tonuna yakın
    for i, lum in lums.items():
        a = src[i + 3]
        # temanın kendi koyu..açık aralığına göre 0..1 (koyu gri dolgu da tam renk alsın)
        lum = min(1.0, max(0.0, (lum - lo) / span))
        if dark_fill:
            lum = 1.0 - lum
        nr = er + (r - er) * lum
        ng = eg + (g - eg) * lum
        nb = eb + (b - eb) * lum
        out[i] = int(nb * a / 255 + 0.5)
        out[i + 1] = int(ng * a / 255 + 0.5)
        out[i + 2] = int(nr * a / 255 + 0.5)
        out[i + 3] = a
    return type(img)(img.w, img.h, img.hot_x, img.hot_y, bytes(out),
                     f"{img.source} (ajan rengine boyandı)")


def cursor_theme_mode() -> str:
    """İmleç görünümü (CUL_CURSOR_THEME):
    "auto" (varsayılan): renkli Material Bibata teması kuruluysa o (kimliksiz
        imleç yeşil tonda, her ajan ayrı renkte), değilse Computer Use Linux'un
        kendi yumuşak klasik oku, ajan renginde;
    "arrow": her zaman kendi klasik okumuz;
    "tint": kullanıcının temasının oku, ajan rengine boyalı;
    "1": kullanıcının teması olduğu gibi (gerçek fareyle aynı görünür)."""
    v = os.environ.get("CUL_CURSOR_THEME", "").strip().lower()
    return v if v in ("arrow", "tint", "1") else "auto"


def smooth_arrow(rgb=None, scale: float = 1.0):
    """Yerleşik klasik ok (ARROW), kenarları yumuşatılmış ARGB CursorImage:
    dolgu ajan rengi, kenar koyu, ucu (hot) çokgenin (0,0) noktası. Pillow
    yoksa None (çağıran satır aralıklı keskin oka düşer)."""
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return None
    from .cursor_theme import CursorImage
    r, g, b = rgb or COLOR
    ss, pad = 4, 2                                  # 4 kat örnekleme; kenar taşmasın
    k = ss * scale
    w = int(max(x for x, _ in ARROW) * scale) + 2 * pad + 2
    h = int(max(y for _, y in ARROW) * scale) + 2 * pad + 2
    big = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    pts = [((x * k) + pad * ss, (y * k) + pad * ss) for x, y in ARROW]
    d = ImageDraw.Draw(big)
    d.polygon(pts, fill=(r, g, b, 255), outline=EDGE + (255,), width=max(1, round(1.4 * ss)))
    img = big.resize((w, h), Image.LANCZOS)
    raw = bytearray(img.convert("RGBa").tobytes())
    raw[0::4], raw[2::4] = raw[2::4], raw[0::4]     # RGBa → BGRa (ön-çarpılmış)
    return CursorImage(w, h, pad, pad, bytes(raw), "yerleşik ok (yumuşak)")


def builtin_arrow():
    """Yerleşik ok (tema/sistem imleci alınamazsa): CursorImage, ucu (0,0)."""
    from .cursor_theme import CursorImage
    edge, fill = arrow_spans()
    w = int(max(x for x, _ in ARROW)) + 3
    h = int(max(y for _, y in ARROW)) + 3
    buf = bytearray(w * h * 4)
    for spans, (r, g, b) in ((edge, EDGE), (fill, COLOR)):
        for x0, y, n in spans:
            for x in range(x0, x0 + n):
                i = (y * w + x) * 4
                buf[i:i + 4] = bytes((b, g, r, 255))
    return CursorImage(w, h, 0, 0, bytes(buf), "yerleşik ok")


def theme_cursor(theme: Optional[str] = None):
    """İmleç temasından ok (cursor_theme.load): theme verilmezse kullanıcının
    teması. Olmazsa None."""
    try:
        from . import cursor_theme
        return cursor_theme.load(theme=theme)
    except Exception as e:
        print(f"[cursor] tema imleci yüklenemedi: {e}", file=sys.stderr)
        return None


def frame_box(img) -> int:
    """İmlecin sığacağı kare pencere kenarı."""
    return max(BOX, HOT - img.hot_x + img.w + 2, HOT - img.hot_y + img.h + 2)


def compose_frame(img, box: int) -> bytes:
    """box×box BGRA (ön-çarpılmış) kare: imleç, ucu (HOT, HOT) noktasında.

    Saf Python — cairo gerekmez; Windows ve macOS'ta da aynı kare çıkar."""
    out = bytearray(box * box * 4)
    ox, oy = HOT - img.hot_x, HOT - img.hot_y
    src = img.argb
    for y in range(img.h):
        ty = oy + y
        if not 0 <= ty < box:
            continue
        for x in range(img.w):
            tx = ox + x
            if not 0 <= tx < box:
                continue
            s = (y * img.w + x) * 4
            sa = src[s + 3]
            if sa == 0:
                continue
            i = (ty * box + tx) * 4
            if sa == 255:
                out[i:i + 4] = src[s:s + 4]
                continue
            k = 255 - sa
            for ch in range(4):
                out[i + ch] = min(255, src[s + ch] + (out[i + ch] * k + 127) // 255)
    return bytes(out)


def alpha_spans(frame: bytes, box: int, thr: int) -> list[tuple[int, int, int, int]]:
    """Alfası thr ve üstü olan pikselleri satır aralıklarına çevir (Shape için)."""
    out = []
    for y in range(box):
        row = frame[y * box * 4 + 3:(y + 1) * box * 4:4]
        x = 0
        while x < box:
            if row[x] >= thr:
                x0 = x
                while x < box and row[x] >= thr:
                    x += 1
                out.append((x0, y, x - x0, 1))
            else:
                x += 1
    return out


# ------------------------------------------------------------- ortak imleç
class AgentCursorBase:
    """Arka uçların ortak davranışı. Alt sınıf şunları sağlar:

        _place(x, y)     pencereyi ucu (x, y)'de olacak şekilde taşı (hızlı, beklemesiz)
        _draw()          kareyi çiz
        set_visible(v)   göster / gizle
        close()          pencereyi yok et
        pump()           pencere sisteminin bekleyen olaylarını işle (gerekiyorsa)
        _end_move()      hareket bitince (ör. X sync)
    """
    name = "?"
    x, y = 300, 300

    def pump(self) -> None:
        pass

    def _end_move(self) -> None:
        pass

    def wait(self, sec: float) -> None:
        """Bekle ama pencere olaylarını işlemeye devam et."""
        self.pump()
        if sec > 0:
            time.sleep(sec)

    def move_to(self, x, y, duration=None) -> None:
        """Hedefe insan eli gibi git: minimum-jerk hız profili (yumuşak kalkış ve
        duruş), hafif kavisli yol, süre mesafeye göre (Fitts). Zamana bağlıdır:
        kare çizimi gecikse de hareket hızlanıp yavaşlamaz, tam zamanında biter."""
        sx, sy = self.x, self.y
        x, y = int(round(x)), int(round(y))
        dist = math.hypot(x - sx, y - sy)
        if dist < 1:
            return
        if not duration or duration <= 0:
            duration = move_duration(dist)
        cx, cy = arc_control(sx, sy, x, y)
        t0 = time.monotonic()
        last = (sx, sy)
        frame = 1.0 / FPS
        n = 1
        while True:
            t = (time.monotonic() - t0) / duration
            if t >= 1.0:
                break
            px, py = bezier(sx, sy, cx, cy, x, y, min_jerk(t))
            pos = (int(round(px)), int(round(py)))
            if pos != last:
                self._place(*pos)
                last = pos
            # bir sonraki karenin mutlak zamanına uyu (gecikme birikmez)
            self.wait(t0 + n * frame - time.monotonic())
            n += 1
        self._place(x, y)
        self._end_move()



# ------------------------------------------------------------------ taşıma
def _user() -> str:
    try:
        import getpass
        return getpass.getuser()
    except Exception:
        return "user"


def use_tcp() -> bool:
    return os.name == "nt" or os.environ.get("CUL_CURSOR_TCP") == "1"


# Protokol sürümü yola yazılır: eski sürümün (yanıt beklemeyen istemciyi
# desteklemeyen) daemon'ı çalışıyorsa yenisi onunla karışmaz.
PROTO = 2


def _agent_suffix() -> str:
    """Ajan başına ayrı daemon (ayrı imleç): kimlik yoksa "" — eski yollar."""
    try:
        from .agent import suffix
    except ImportError:
        from computer_use_linux.agent import suffix
    return suffix()


def sock_path() -> str:
    """POSIX Unix soketi (CUL_CURSOR_SOCK ile değiştirilebilir)."""
    if os.environ.get("CUL_CURSOR_SOCK"):
        return os.environ["CUL_CURSOR_SOCK"]
    try:
        from .platforms.base import runtime_dir
    except ImportError:                       # betik olarak çalıştırıldı
        from computer_use_linux.platforms.base import runtime_dir
    # Kullanıcıya özel dizin (XDG_RUNTIME_DIR ya da güvenli /tmp yedeği): /tmp'de
    # öngörülebilir ad başka bir kullanıcıca önceden alınabiliyordu.
    uid = os.getuid() if hasattr(os, "getuid") else _user()
    return os.path.join(runtime_dir(), f"computer-use-linux-cursor-{uid}-{PROTO}{_agent_suffix()}.sock")


def endpoint_file() -> str:
    """TCP kipinde port + belirteç dosyası (kullanıcıya özel geçici dizin)."""
    if os.environ.get("CUL_CURSOR_ENDPOINT"):
        return os.environ["CUL_CURSOR_ENDPOINT"]
    import tempfile
    return os.path.join(tempfile.gettempdir(),
                        f"computer-use-linux-cursor-{_user()}-{PROTO}{_agent_suffix()}.json")


def lock_path() -> str:
    return (endpoint_file() if use_tcp() else sock_path()) + ".lock"


def _try_lock(path: str):
    """Tek örnek kilidi: alınırsa açık dosya tanıtıcısı, alınamazsa None."""
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fd
    except OSError:
        os.close(fd)
        return None


def _listen() -> tuple[socket.socket, str]:
    """Dinleyen soket + (TCP'de) belirteç. Belirteç Unix sokette boş."""
    if use_tcp():
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        srv.listen(8)
        token = secrets.token_hex(16)
        path = endpoint_file()
        tmp = path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({"port": srv.getsockname()[1], "token": token, "pid": os.getpid()}, f)
        os.replace(tmp, path)
        return srv, token
    path = sock_path()
    if os.path.exists(path):
        try:
            os.unlink(path)
        except OSError:
            pass
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    old = os.umask(0o177)                   # bind→chmod arasında başkasına açık kalmasın
    try:
        srv.bind(path)
    finally:
        os.umask(old)
    os.chmod(path, 0o600)
    srv.listen(8)
    return srv, ""


def _connect(timeout: float) -> socket.socket:
    if use_tcp():
        with open(endpoint_file()) as f:
            ep = json.load(f)
        s = socket.create_connection(("127.0.0.1", int(ep["port"])), timeout=timeout)
        s.sendall((ep["token"] + "\n").encode())
        return s
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect(sock_path())
    except BaseException:
        s.close()
        raise
    return s


def _readline(s: socket.socket) -> str:
    buf = b""
    while not buf.endswith(b"\n"):
        chunk = s.recv(64)
        if not chunk:
            break
        buf += chunk
    return buf.decode(errors="replace").strip()


# ------------------------------------------------------------------ daemon
def _execute(cursor, cmd: list[str], state: Optional[dict] = None) -> str:
    c = cmd[0].upper()
    if c == "MOVE":
        cursor.move_to(float(cmd[1]), float(cmd[2]), float(cmd[3]) if len(cmd) > 3 else None)
    elif c == "CLICK":
        pass            # eski istemcilerle uyum: tık halkası yok, hiçbir şey çizilmez
    elif c == "SHOW":
        cursor.set_visible(True)
        if state is not None:
            state["hidden"] = False
    elif c == "HIDE":
        cursor.set_visible(False)
        if state is not None:
            state["hidden"] = True
    elif c == "CAPTURE_HIDE":
        was_hidden = bool(state and state.get("hidden")) or (getattr(cursor, "_visible", True) is False)
        if not was_hidden:
            cursor.set_visible(False)
            cursor.pump()
            if state is not None:
                state["hidden"] = True
            return "SHOWN"
        return "HIDDEN"
    elif c == "CAPTURE_RESTORE":
        cursor.set_visible(True)
        cursor.pump()
        if state is not None:
            state["hidden"] = False
    else:
        return "ERR"
    return "OK"


def idle_limit() -> float:
    """İş bitince imlecin kapanacağı boşta kalma süresi (sn); 0 = hiç kapanma."""
    try:
        return max(0.0, float(os.environ.get("CUL_CURSOR_IDLE", IDLE_SEC)))
    except ValueError:
        return IDLE_SEC


def serve(cursor, ready=None, idle: float = 0.0, hide: float = 0.0,
          initial: Optional[list[str]] = None) -> None:
    """Komutları dinle; pencere işlerini ÇAĞIRAN (ana) iş parçacığında yap.
    hide sn komut gelmezse imleç gizlenir (süreç sıcak kalır, sonraki eylem
    beklemez); QUIT gelince ya da idle sn komut gelmezse pencereyi kapatıp
    döner (PING komut sayılmaz). Sonraki eylem daemon'ı yeniden başlatır."""
    srv, token = _listen()
    jobs: "queue.Queue[tuple[list[str], list, threading.Event]]" = queue.Queue()
    stop = threading.Event()
    where = "tcp 127.0.0.1:%d" % srv.getsockname()[1] if token else sock_path()
    print(f"[cursor] hazır ({cursor.name}): {where}", flush=True)
    if ready is not None:
        ready.set()

    def handle(conn: socket.socket) -> None:
        alive = [True]

        def reply(data: bytes) -> None:
            # İstemci yanıt beklemeden kapatmış olabilir (batch wait=0): kalan
            # komutlar yine çalışsın, yalnızca yanıt yazılmasın.
            if alive[0]:
                try:
                    conn.sendall(data)
                except OSError:
                    alive[0] = False

        try:
            f = conn.makefile("r", encoding="utf-8", errors="replace")
            if token and not hmac.compare_digest(f.readline().strip(), token):
                return
            for line in f:
                p = line.split()
                if not p:
                    continue
                c = p[0].upper()
                if c == "PING":
                    reply(b"PONG\n")
                    continue
                if c == "QUIT":
                    stop.set()
                    jobs.put((p, [], threading.Event()))
                    reply(b"BYE\n")
                    return
                box: list = []
                done = threading.Event()
                jobs.put((p, box, done))
                done.wait()
                reply(((box[0] if box else "ERR") + "\n").encode())
        except Exception:
            pass
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def accept() -> None:
        while not stop.is_set():
            try:
                conn, _ = srv.accept()
            except OSError:
                break
            threading.Thread(target=handle, args=(conn,), daemon=True).start()

    threading.Thread(target=accept, daemon=True).start()
    for c in initial or []:                     # başlatanın beklemediği ilk komutlar
        if c.split():
            jobs.put((c.split(), [], threading.Event()))
    last = time.monotonic()
    state = {"hidden": False}
    try:
        while not stop.is_set():
            try:
                cmd, box, done = jobs.get(timeout=0.03)
            except queue.Empty:
                cursor.pump()
                quiet = time.monotonic() - last
                if idle and quiet >= idle:
                    break
                if hide and not state["hidden"] and quiet >= hide:
                    try:
                        cursor.set_visible(False)
                    except Exception as e:
                        print(f"[cursor] gizleme: {e}", file=sys.stderr)
                    state["hidden"] = True
                continue
            cname = cmd[0].upper()
            if state["hidden"] and cname in ("MOVE", "CLICK"):
                try:
                    cursor.set_visible(True)   # boşta gizlenen imleç geri gelsin
                except Exception as e:
                    print(f"[cursor] gösterme: {e}", file=sys.stderr)
                state["hidden"] = False
            if stop.is_set():
                break
            if cname == "MOVE" and not jobs.empty() and len(cmd) >= 3:
                # Arkada başka komut bekliyor: ajan imleçten hızlı gidiyor. Bu
                # ara hedefe süzülmeden atla, yoksa kuyruk birikir ve imleç iş
                # bittikten saniyeler sonra hâlâ eski hedefleri dolaşır.
                cmd = cmd[:3] + ["0.001"]
            try:
                box.append(_execute(cursor, cmd, state))
            except Exception as e:
                print(f"[cursor] {cmd[0]}: {e}", file=sys.stderr)
                box.append("ERR")
            done.set()
            if cname not in ("CAPTURE_HIDE", "CAPTURE_RESTORE"):
                last = time.monotonic()
    finally:
        try:
            srv.close()
        except OSError:
            pass
        try:
            os.unlink(endpoint_file() if token else sock_path())
        except OSError:
            pass
        cursor.close()


def daemon_running() -> bool:
    try:
        s = _connect(1.5)
    except (OSError, ValueError, KeyError):
        return False
    try:
        s.sendall(b"PING\n")
        return _readline(s) == "PONG"
    except OSError:
        return False
    finally:
        s.close()


def send(cmd: str, timeout: float = 5.0) -> str:
    s = _connect(timeout)
    try:
        s.sendall((cmd + "\n").encode())
        return _readline(s)
    finally:
        s.close()


def _send_sock(path: str, cmd: str, timeout: float = 0.5) -> str:
    if not hasattr(socket, "AF_UNIX"):
        return ""
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect(path)
        s.sendall((cmd + "\n").encode())
        return _readline(s)
    except OSError:
        return ""
    finally:
        s.close()


@contextlib.contextmanager
def capture_lock():
    """Ekran görüntüsü alınırken tüm ajan imleçlerini geçici olarak gizle.

    Hiç imleç soketi yoksa sıfır gecikmeyle döner (test ve normal CLI hızını
    etkilemez). CUL_CURSOR_HIDE_SHOT=0 ile kapatılabilir.
    """
    if os.environ.get("CUL_CURSOR_HIDE_SHOT", "1") == "0":
        yield
        return
    try:
        from .platforms.base import runtime_dir
    except ImportError:
        from computer_use_linux.platforms.base import runtime_dir
    rdir = runtime_dir()
    try:
        socks = sorted(
            os.path.join(rdir, nm) for nm in os.listdir(rdir)
            if nm.startswith("computer-use-linux-cursor") and nm.endswith(".sock")
        )
    except OSError:
        socks = []
    if not socks:
        yield
        return
    lock_fd = None
    if os.name != "nt":
        try:
            import fcntl
            lock_fd = os.open(os.path.join(rdir, "computer-use-linux-capture.lock"),
                              os.O_RDWR | os.O_CREAT, 0o600)
            fcntl.flock(lock_fd, fcntl.LOCK_SH)
        except OSError:
            if lock_fd is not None:
                try:
                    os.close(lock_fd)
                except OSError:
                    pass
                lock_fd = None
    restored: list[str] = []
    try:
        for sp in socks:
            if _send_sock(sp, "CAPTURE_HIDE", timeout=0.5) == "SHOWN":
                restored.append(sp)
        if restored:
            time.sleep(0.025)
        yield
    finally:
        for sp in restored:
            _send_sock(sp, "CAPTURE_RESTORE", timeout=0.5)
        if lock_fd is not None:
            try:
                os.close(lock_fd)
            except OSError:
                pass


def batch(cmds: list[str], wait: int, timeout: float = 5.0) -> list[str]:
    """Komutları tek bağlantıda sırayla gönder; yalnızca ilk `wait` tanesinin
    yanıtını bekle. Kalanlar (ör. tık halkası) daemon'da arka planda biter,
    çağıranı bekletmez."""
    s = _connect(timeout)
    try:
        s.sendall("".join(c + "\n" for c in cmds).encode())
        if wait <= 0:
            return []                       # daemon komutları yine sırayla çalıştırır
        buf = b""
        while buf.count(b"\n") < wait:     # yanıtlar tek pakette birleşebilir
            chunk = s.recv(256)
            if not chunk:
                break
            buf += chunk
        lines = buf.decode(errors="replace").split("\n")
        return [ln.strip() for ln in lines[:wait]]
    finally:
        s.close()


def spawn_daemon(display: str = "", initial: Optional[list[str]] = None) -> None:
    """Daemon'ı arka planda başlat ve BEKLEME: `initial` komutlarını daemon
    hazır olunca kendisi çalıştırır (ilk tıkta imleç yine görünür, tık
    gecikmez). Başka bir örnek çalışıyorsa komutlar ona iletilir."""
    _spawn(display, initial)


def _spawn(display: str, initial: Optional[list[str]]):
    import subprocess
    core = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    env = dict(os.environ)
    env["PYTHONPATH"] = core + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    args = [sys.executable, "-m", "computer_use_linux.agent_cursor"]
    if display:
        env["DISPLAY"] = display
        args += ["--display", display]
    if initial:
        args += ["--exec", ";".join(initial)]
    kw: dict = {}
    if os.name == "nt":
        kw["creationflags"] = 0x08000000 | 0x00000200   # CREATE_NO_WINDOW | NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    return subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, env=env, **kw)


def start_daemon(display: str = "") -> bool:
    """Daemon çalışmıyorsa başlat ve hazır olmasını bekle (açık `cursor` komutu)."""
    if daemon_running():
        return True
    _spawn(display, None)
    end = time.monotonic() + 10
    while time.monotonic() < end:
        if daemon_running():
            return True
        time.sleep(0.05)
    return False


# ------------------------------------------------------------- arka uç seçimi
def available() -> tuple[bool, str]:
    """Bu sistemde ajan imleci çizilebilir mi? (neden + nasıl)"""
    if os.name == "nt":
        try:
            import ctypes
            ctypes.WinDLL("user32")
        except (OSError, AttributeError) as e:
            return (False, f"user32 yüklenemedi: {e}")
        return (True, "hazır (Win32 katmanlı pencere: click-through, en üstte, odak almaz)")
    if sys.platform == "darwin":
        from . import maccursor
        return maccursor.available()
    try:
        import Xlib  # noqa: F401
        from Xlib.ext import shape  # noqa: F401
    except Exception as e:
        return (False, f"python-xlib + SHAPE gerekli: {e}")
    if not os.environ.get("DISPLAY"):
        return (False, "DISPLAY yok (X11/XWayland gerekir)")
    return (True, "hazır (X11/XWayland override-redirect pencere: click-through)")


def make_cursor(display: str = ""):
    if os.name == "nt":
        from .wincursor import WinAgentCursor
        return WinAgentCursor()
    if sys.platform == "darwin":
        from .maccursor import MacAgentCursor
        return MacAgentCursor()
    from .xcursor import XAgentCursor
    return XAgentCursor(display=display or os.environ.get("DISPLAY", ":0"))


def main(argv=None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    display = ""
    initial: list[str] = []
    for i, a in enumerate(argv):
        if a == "--display" and i + 1 < len(argv):
            display = argv[i + 1]
        if a == "--exec" and i + 1 < len(argv):
            initial = [c for c in argv[i + 1].split(";") if c.strip()]
    lock = _try_lock(lock_path())
    if lock is None:
        # Başka bir örnek başlıyor/çalışıyor: komutları ona ilet, ikinci pencere açma.
        end = time.monotonic() + 5
        while initial and time.monotonic() < end:
            try:
                batch(initial, wait=0)
                break
            except (OSError, ValueError, KeyError):
                time.sleep(0.05)
        return 0
    hide = idle_limit()
    serve(make_cursor(display), idle=max(LINGER_SEC, hide) if hide else 0.0, hide=hide,
          initial=initial)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

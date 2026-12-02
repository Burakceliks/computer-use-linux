"""KWin (KDE Wayland) pencere yönetimi — scripting API üzerinden.

AT-SPI yalnızca erişilebilirlik ağacı yayınlayan uygulamaları görür; KWin ise
ekrandaki HER pencereyi bilir (başlık, uygulama, pid, konum, etkin mi). Wayland
güvenlik modeli dışarıdan pencere listesi vermez, ama KWin'e yüklenen bir betik
`workspace` nesnesine erişir. Betik sonucu `callDBus` ile bize geri yollar.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import uuid
from typing import Any, Optional

from . import trace

_LIST_JS = r"""
const out = [];
const active = workspace.activeWindow;
for (const w of workspace.windowList()) {
    if (!w.normalWindow && !w.dialog) continue;
    if (w.skipTaskbar && !w.dialog) continue;
    const g = w.frameGeometry;
    out.push({
        id: String(w.internalId), title: w.caption, app: w.resourceClass,
        pid: w.pid, x: Math.round(g.x), y: Math.round(g.y),
        w: Math.round(g.width), h: Math.round(g.height),
        active: w === active, minimized: w.minimized,
        output: w.output ? w.output.name : "", dialog: w.dialog,
    });
}
callDBus("%(service)s", "/", "org.computeruselinux.Reply", "reply", JSON.stringify(out));
"""

_ACT_JS = r"""
let ok = false;
for (const w of workspace.windowList()) {
    if (String(w.internalId) !== %(wid)s) continue;
    %(body)s
    ok = true;
    break;
}
callDBus("%(service)s", "/", "org.computeruselinux.Reply", "reply", JSON.stringify(ok));
"""

_CURSOR_JS = r"""
const p = workspace.cursorPos;
callDBus("%(service)s", "/", "org.computeruselinux.Reply", "reply",
         JSON.stringify({x: Math.round(p.x), y: Math.round(p.y)}));
"""

_SCREENS_JS = r"""
const out = [];
for (const o of workspace.screens) {
    const g = o.geometry;
    out.push({name: o.name, x: Math.round(g.x), y: Math.round(g.y),
              w: Math.round(g.width), h: Math.round(g.height)});
}
callDBus("%(service)s", "/", "org.computeruselinux.Reply", "reply", JSON.stringify(out));
"""

_ACTIONS = {
    "activate": "if (w.minimized) w.minimized = false; workspace.activeWindow = w;",
    "close": "w.closeWindow();",
    "minimize": "w.minimized = true;",
}


def available() -> bool:
    try:
        from ._dbus import session_bus
        session_bus().get_object("org.kde.KWin", "/Scripting")
        return True
    except Exception:
        return False


# ------------------------------------------------- artık izleyici temizliği
# Kapanırken betiğini kaldıramayan (SIGKILL, çökme) izleyici KWin'de yüklü
# kalır. KWin betik kimliğini yeniden kullanınca yeni betiğe ESKİ betiğin
# kimliği döner: `run` eskisini çalıştırır, yanıt gelmez, her KWin çağrısı
# 4 sn zaman aşımına düşer. İzleyiciler bir kayıt dosyasında tutulur; sahibi
# ölmüş olanlar kaldırılır.
WATCH_PREFIX = "cul_watch_"


def _registry_path() -> str:
    from .platforms.base import runtime_dir
    return os.path.join(os.environ.get("CUL_HOME") or runtime_dir(),
                        "computer-use-linux-kwin-watchers.json")


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _registry_update(add: Optional[str] = None, remove: Optional[str] = None) -> list[str]:
    """Kayıt dosyasını kilitle güncelle; güncel listeyi döndür."""
    import fcntl
    path = _registry_path()
    fd = os.open(path + ".lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            with open(path) as f:
                names = [n for n in json.load(f) if isinstance(n, str)]
        except (OSError, ValueError, TypeError):
            names = []
        if remove in names:
            names.remove(remove)
        if add and add not in names:
            names.append(add)
        tmp = path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(names, f)
        os.replace(tmp, path)
        return names
    finally:
        os.close(fd)


def reap_stale(scripting=None, scan: bool = False) -> list[str]:
    """Sahibi ölmüş izleyici betiklerini KWin'den kaldır. scan=True: kayıtta
    olmayanları da ara (eski sürümün artıkları) — çalışan PID aralığında
    isScriptLoaded taraması, ~1 sn. Dönüş: kaldırılan eklenti adları."""
    try:
        if scripting is None:
            import dbus

            from ._dbus import session_bus
            scripting = dbus.Interface(session_bus().get_object("org.kde.KWin", "/Scripting"),
                                       "org.kde.kwin.Scripting")
        names = set(_registry_update())
        if scan:
            top = max((int(x) for x in os.listdir("/proc") if x.isdigit()), default=0) + 5000
            for pid in range(1, top):
                if not _pid_alive(pid) and scripting.isScriptLoaded(f"{WATCH_PREFIX}{pid}"):
                    names.add(f"{WATCH_PREFIX}{pid}")
        removed = []
        for name in names:
            try:
                pid = int(name[len(WATCH_PREFIX):])
            except ValueError:
                continue
            if _pid_alive(pid):
                continue
            try:
                scripting.unloadScript(name)
            except Exception:
                pass
            _registry_update(remove=name)
            removed.append(name)
        return removed
    except Exception:
        return []


def _run_script(js_template: str, timeout: float = 4.0, **fields: str) -> Any:
    """Betiği KWin'de çalıştır, callDBus ile dönen JSON'u bekle ve döndür.
    Yanıt gelmezse artık izleyicileri temizleyip bir kez daha dener."""
    with trace.span("kwin betiği"):
        try:
            return _run_script_impl(js_template, timeout, **fields)
        except TimeoutError:
            if not reap_stale(scan=True):
                raise
            sys.stderr.write("computer-use-linux: KWin'de kalmış eski izleyici betikleri "
                             "kaldırıldı; yeniden deneniyor\n")
            return _run_script_impl(js_template, timeout, **fields)


def _run_script_impl(js_template: str, timeout: float = 4.0, **fields: str) -> Any:
    import dbus
    import dbus.service
    from gi.repository import GLib

    from ._dbus import session_bus
    # Paylaşılan bağlantı: özel bağlantıyı kapatmak, libdbus'ın
    # exit-on-disconnect davranışı yüzünden süreci sessizce exit(1) ile bitirir.
    bus = session_bus()
    service = f"org.computeruselinux.r{os.getpid()}x{uuid.uuid4().hex[:8]}"
    name = dbus.service.BusName(service, bus)
    loop = GLib.MainLoop()
    box: dict = {}

    class Reply(dbus.service.Object):
        @dbus.service.method("org.computeruselinux.Reply", in_signature="s")
        def reply(self, payload):
            box["payload"] = str(payload)
            GLib.idle_add(loop.quit)

    replier = Reply(bus, "/")
    js = js_template % {"service": service, **fields}
    fd, path = tempfile.mkstemp(prefix="computer-use-linux-kwin-", suffix=".js")
    plugin = service.replace(".", "_")
    scripting = dbus.Interface(bus.get_object("org.kde.KWin", "/Scripting"),
                               "org.kde.kwin.Scripting")
    timer = 0
    try:
        with os.fdopen(fd, "w") as f:
            f.write(js)
        sid = int(scripting.loadScript(path, plugin, signature="ss"))
        if sid < 0:
            raise RuntimeError("KWin betiği yüklenemedi")
        script = bus.get_object("org.kde.KWin", f"/Scripting/Script{sid}")
        dbus.Interface(script, "org.kde.kwin.Script").run()
        def _expire():
            box["expired"] = True      # kaynak kendini kaldırır: finally'de yeniden silme
            loop.quit()
            return False
        timer = GLib.timeout_add(int(timeout * 1000), _expire)
        loop.run()
    finally:
        if timer and not box.get("expired"):
            GLib.source_remove(timer)
        try:
            scripting.unloadScript(plugin)
        except Exception:
            pass
        os.unlink(path)
        replier.remove_from_connection()
        bus.release_name(service)
        del name
    if "payload" not in box:
        raise TimeoutError("KWin betiği yanıt vermedi")
    return json.loads(box["payload"])


def windows() -> list[dict]:
    """Ekrandaki tüm normal pencereler, üstten alta değil KWin sırasıyla."""
    return _run_script(_LIST_JS)


def act(window_id: str, action: str) -> bool:
    if action not in _ACTIONS:
        raise ValueError(f"bilinmeyen pencere eylemi: {action}")
    return bool(_run_script(_ACT_JS, wid=json.dumps(window_id), body=_ACTIONS[action]))


def move_window(window_id: str, x: int, y: int) -> bool:
    body = f"const g = w.frameGeometry; w.frameGeometry = {{x: {int(x)}, y: {int(y)}, width: g.width, height: g.height}};"
    return bool(_run_script(_ACT_JS, wid=json.dumps(window_id), body=body))


def resize_window(window_id: str, width: int, height: int) -> bool:
    if int(width) <= 0 or int(height) <= 0:
        raise ValueError(f"geçersiz pencere boyutu: {width}x{height}")
    body = (f"if (w.minimized) w.minimized = false; const g = w.frameGeometry; "
            f"w.frameGeometry = {{x: g.x, y: g.y, width: {int(width)}, height: {int(height)}}};")
    return bool(_run_script(_ACT_JS, wid=json.dumps(window_id), body=body))


def active() -> Optional[dict]:
    for w in windows():
        if w["active"]:
            return w
    return None


def cursor_pos() -> tuple[int, int]:
    """Kullanıcının gerçek imleç konumu (Wayland'de istemciler bunu bilemez)."""
    p = _run_script(_CURSOR_JS)
    return int(p["x"]), int(p["y"])


def screens() -> list[dict]:
    """Ekranlar (çıkışlar): {name, x, y, w, h} — mantıksal piksel, masaüstü koordinatı."""
    return _run_script(_SCREENS_JS)


# ------------------------------------------------------------ sürekli izleme
_WATCH_JS = r"""
const SVC = "%(service)s";
function snap(gone) {
    const out = [];
    const active = workspace.activeWindow;
    for (const w of workspace.windowList()) {
        if (w === gone) continue;
        if (!w.normalWindow && !w.dialog) continue;
        if (w.skipTaskbar && !w.dialog) continue;
        const g = w.frameGeometry;
        out.push({
            id: String(w.internalId), title: w.caption, app: w.resourceClass,
            pid: w.pid, x: Math.round(g.x), y: Math.round(g.y),
            w: Math.round(g.width), h: Math.round(g.height),
            active: w === active, minimized: w.minimized,
            output: w.output ? w.output.name : "", dialog: w.dialog,
        });
    }
    callDBus(SVC, "/watch", "org.computeruselinux.Watch", "update", JSON.stringify(out));
}
function hook(w) {
    try { w.captionChanged.connect(function () { snap(null); }); } catch (e) {}
    try { w.frameGeometryChanged.connect(function () { snap(null); }); } catch (e) {}
    try { w.minimizedChanged.connect(function () { snap(null); }); } catch (e) {}
}
for (const w of workspace.windowList()) hook(w);
workspace.windowAdded.connect(function (w) { hook(w); snap(null); });
workspace.windowRemoved.connect(function (w) { snap(w); });
workspace.windowActivated.connect(function () { snap(null); });
snap(null);
"""


def _norm(ws: list[dict]) -> list[tuple]:
    return sorted((str(w.get("id")), w.get("title"), w.get("x"), w.get("y"), w.get("w"),
                   w.get("h"), bool(w.get("active")), bool(w.get("minimized"))) for w in ws)


class Watcher:
    """Uzun ömürlü süreç için: KWin'e kalıcı bir betik yükler; betik pencere
    eklenince/kapanınca/taşınınca/etkinleşince listeyi D-Bus ile iter.
    `windows()` bellekten yanıt verir (betik yükle-çalıştır-kaldır yok).

    Kendini doğrular: VALIDATE saniyede bir tek seferlik betikle karşılaştırır;
    tutmazsa None döner ve çağıran kalıcı olarak tek seferlik yola döner."""
    VALIDATE = 10.0

    def __init__(self) -> None:
        self._data: Optional[list] = None
        self._checked = time.monotonic()
        self._plugin = f"cul_watch_{os.getpid()}"
        self._service = f"org.computeruselinux.w{os.getpid()}x{uuid.uuid4().hex[:6]}"
        self._obj = self._name = self._scripting = None

    @classmethod
    def start(cls, first_wait: float = 1.5) -> Optional["Watcher"]:
        if not available():
            return None
        w = cls()
        try:
            w._load()
            end = time.monotonic() + first_wait
            while w._data is None and time.monotonic() < end:
                w._drain(block=True)
            if w._data is None:
                raise TimeoutError("izleyici betiği ilk listeyi göndermedi")
            return w
        except Exception as e:
            sys.stderr.write(f"computer-use-linux: KWin izleyici kullanılamıyor ({e}); "
                             "tek seferlik betiğe dönülüyor\n")
            w.stop()
            return None

    def _load(self) -> None:
        import dbus
        import dbus.service
        from ._dbus import session_bus
        bus = session_bus()
        self._name = dbus.service.BusName(self._service, bus)
        me = self

        class Watch(dbus.service.Object):
            @dbus.service.method("org.computeruselinux.Watch", in_signature="s")
            def update(self, payload):
                try:
                    data = json.loads(str(payload))
                    if isinstance(data, list):
                        me._data = data
                except ValueError:
                    pass

        self._obj = Watch(bus, "/watch")
        self._scripting = dbus.Interface(bus.get_object("org.kde.KWin", "/Scripting"),
                                         "org.kde.kwin.Scripting")
        try:
            self._scripting.unloadScript(self._plugin)
        except Exception:
            pass
        reap_stale(self._scripting)
        try:
            _registry_update(add=self._plugin)
        except OSError:
            pass
        fd, path = tempfile.mkstemp(prefix="computer-use-linux-kwin-watch-", suffix=".js")
        try:
            with os.fdopen(fd, "w") as f:
                f.write(_WATCH_JS % {"service": self._service})
            sid = int(self._scripting.loadScript(path, self._plugin, signature="ss"))
            if sid < 0:
                raise RuntimeError("KWin izleyici betiği yüklenemedi")
            script = bus.get_object("org.kde.KWin", f"/Scripting/Script{sid}")
            dbus.Interface(script, "org.kde.kwin.Script").run()
        finally:
            os.unlink(path)

    @staticmethod
    def _drain(block: bool = False) -> None:
        from gi.repository import GLib
        ctx = GLib.MainContext.default()
        if block:
            ctx.iteration(True) if ctx.pending() else time.sleep(0.01)
        while ctx.pending():
            ctx.iteration(False)

    def windows(self) -> Optional[list[dict]]:
        """Son itilen liste; izleyici güvenilmezse None."""
        try:
            self._drain()
        except Exception:
            return None
        if self._data is None:
            return None
        if time.monotonic() - self._checked > self.VALIDATE:
            fresh = windows()
            self._drain()
            if _norm(fresh) != _norm(self._data):
                sys.stderr.write("computer-use-linux: KWin izleyici listesi tek seferlik okumayla "
                                 "tutmadı; izleyici kapatıldı\n")
                self.stop()
                return None
            self._checked = time.monotonic()
        return json.loads(json.dumps(self._data))

    def invalidate(self) -> None:
        """Pencere eylemi sonrası: bir sonraki okuma doğrulansın."""
        self._checked = 0.0

    def stop(self) -> None:
        try:
            if self._scripting is not None:
                self._scripting.unloadScript(self._plugin)
                _registry_update(remove=self._plugin)
        except Exception:
            pass
        try:
            if self._obj is not None:
                self._obj.remove_from_connection()
        except Exception:
            pass
        try:
            if self._name is not None:
                from ._dbus import session_bus
                session_bus().release_name(self._service)
        except Exception:
            pass
        self._obj = self._name = self._scripting = None

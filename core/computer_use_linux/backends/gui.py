"""GUI backend — AT-SPI (Linux erişilebilirlik ağacı) ile masaüstü görme + kontrol.

Piksel tahmini yapmaz: her buton/menü/alan yapısal olarak okunur, isimle
tıklanır. KDE/GNOME/GTK/Qt uygulamalarında çalışır. Electron uygulamaları
(Discord/VSCode) iç butonlar için --force-renderer-accessibility ister.

Güvenli eylem seçimi, parola alanı maskeleme, U+FFFC temizliği, yazma
sonrası geri okuma doğrulaması ve odak çalmadan EditableText yerleştirme
davranışları agent-sh/computer-use-linux (MIT) projesinden uyarlanmıştır.
"""
from __future__ import annotations

import os
import sys
import shutil
import struct
import subprocess
import time
from typing import Optional

from ..base import Backend
from ..models import Capability, Element, Role, Screenshot, Window
from .. import input as inp

# AT-SPI rol adı -> normalize Role
_ROLE_MAP = {
    "push button": Role.BUTTON, "button": Role.BUTTON,
    "entry": Role.ENTRY, "text": Role.ENTRY, "password text": Role.ENTRY,
    "frame": Role.FRAME, "window": Role.WINDOW, "dialog": Role.DIALOG,
    "menu": Role.MENU, "menu item": Role.MENU_ITEM, "menu bar": Role.MENU,
    "check box": Role.CHECKBOX, "check menu item": Role.CHECKBOX,
    "radio button": Role.RADIO, "radio menu item": Role.RADIO,
    "combo box": Role.COMBOBOX, "page tab": Role.TAB, "page tab list": Role.TAB,
    "list": Role.LIST, "list item": Role.LIST_ITEM,
    "tree": Role.TREE, "tree item": Role.TREE_ITEM, "table cell": Role.TREE_ITEM,
    "link": Role.LINK, "image": Role.IMAGE, "icon": Role.IMAGE,
    "slider": Role.SLIDER, "panel": Role.PANEL, "filler": Role.PANEL,
    "label": Role.TEXT, "terminal": Role.TERMINAL,
    "scroll bar": Role.SLIDER, "separator": Role.PANEL, "tool bar": Role.PANEL,
}

# AT-SPI eylem adı -> normalize
_ACTION_MAP = {
    "click": "click", "press": "click",
    "dodefault": "click", "do default": "click",
    "activate": "activate", "jump": "jump",
    "toggle": "toggle", "check": "toggle",
    "settext": "set_text", "set text": "set_text",
    "expand": "expand", "collapse": "expand",
    "grab focus": "focus", "focus": "focus", "select": "select",
}

_INTERACTIVE = {Role.BUTTON, Role.ENTRY, Role.CHECKBOX, Role.RADIO,
                Role.COMBOBOX, Role.MENU_ITEM, Role.TAB, Role.LINK,
                Role.LIST_ITEM, Role.TREE_ITEM, Role.SLIDER}
# Adı değeriyle değişebilen roller (snapshot.VOLATILE_NAME ile aynı): kimlik için
# değerleri hafif okumada da gerekir.
_VOLATILE = {Role.ENTRY, Role.TEXT, Role.COMBOBOX, Role.SLIDER, Role.TERMINAL}
_MAX_CHILDREN = 400


def _clean_text(s: Optional[str]) -> str:
    """Chromium gömülü öğe yer tutucularını (U+FFFC) ve çevre boşluğunu temizle."""
    if not s:
        return ""
    return s.replace("\ufffc", "").strip()


def _budget() -> list:
    """[kalan düğüm, son an] — CUL_TREE_NODES / CUL_TREE_MS."""
    try:
        nodes = int(os.environ.get("CUL_TREE_NODES", "5000"))
    except ValueError:
        nodes = 5000
    try:
        ms = float(os.environ.get("CUL_TREE_MS", "10000"))
    except ValueError:
        ms = 10000.0
    return [nodes if nodes > 0 else 10 ** 9,
            time.monotonic() + ms / 1000 if ms > 0 else float("inf"), False]


def _session_bus_reachable() -> bool:
    """AT-SPI veri yolu adresi ya oturum D-Bus'ından (org.a11y.Bus) ya da X
    kök penceresinden (AT_SPI_BUS) gelir; ikisi de yoksa bağlanamaz."""
    if not sys.platform.startswith("linux"):
        return True
    if os.environ.get("DBUS_SESSION_BUS_ADDRESS") or os.environ.get("DISPLAY"):
        return True
    runtime = os.environ.get("XDG_RUNTIME_DIR")    # libdbus yalnız bu değişkene bakar
    return bool(runtime) and os.path.exists(os.path.join(runtime, "bus"))


def _atspi():
    """Atspi modülünü tembel yükle; yoksa None."""
    if not _session_bus_reachable():
        # libatspi erişilebilirlik veri yolunu bulamazsa süreci g_error ile
        # öldürür (yakalanamaz): GUI'yi devre dışı say, süreç yaşasın.
        return None
    try:
        import gi
        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi
        return Atspi
    except Exception:
        return None


def _normalize_action(name: str) -> str:
    return _ACTION_MAP.get((name or "").lower().replace("_", " ").strip(), "")


class GuiBackend(Backend):
    name = "gui"
    kind = "gui"

    def __init__(self) -> None:
        self._Atspi = _atspi()
        self._max_depth = 12

    # ------------------------------------------------------------ capability
    def capability(self) -> Capability:
        needs: list[str] = []
        if self._Atspi is None:
            needs.append("python3-gi + gir1.2-atspi-2.0")
        ok = self._Atspi is not None
        detail = ("AT-SPI: isimle bul/tıkla (erişilebilirlik yayınlayan uygulamalar)"
                  if ok else "AT-SPI yok — öğe ağacı devre dışı")
        return Capability(name=self.name, available=ok, detail=detail, needs=needs)

    # ------------------------------------------------------------ ref yardım
    @staticmethod
    def _parse_ref(ref: str) -> Optional[list[int]]:
        if not ref.startswith("atspi:"):
            return None
        try:
            body = ref[len("atspi:"):]           # "0:1/2/3"
            app_part, _, rest = body.partition(":")  # "0", "1/2/3"
            parts = [int(app_part)]
            if rest:
                parts += [int(x) for x in rest.split("/") if x != ""]
            return parts
        except Exception:
            return None

    def _resolve(self, ref: str):
        """'atspi:<app>:<win>/<c>/<c>' -> Atspi düğümü."""
        if self._Atspi is None:
            return None
        path = self._parse_ref(ref)
        if not path:
            return None
        node = self._Atspi.get_desktop(0).get_child_at_index(path[0])
        for idx in path[1:]:
            if node is None:
                return None
            node = node.get_child_at_index(idx)
        return node

    def _make_ref(self, path: list[int]) -> str:
        return "atspi:" + f"{path[0]}:{path[1]}" + "".join(f"/{p}" for p in path[2:])

    # ------------------------------------------------------------ pencere
    def windows(self) -> list[Window]:
        A = self._Atspi
        if A is None:
            return []
        out: list[Window] = []
        desktop = A.get_desktop(0)
        for ai in range(desktop.get_child_count()):
            app = desktop.get_child_at_index(ai)
            if app is None:
                continue
            aname = app.get_name() or ""
            try:
                pid = app.get_process_id()
            except Exception:
                pid = None
            for wi in range(app.get_child_count()):
                win = app.get_child_at_index(wi)
                if win is None:
                    continue
                try:
                    role = win.get_role_name() or ""
                except Exception:
                    role = ""
                if role not in ("frame", "window", "dialog", "alert"):
                    continue
                bounds = self._extents(win)
                fl = self._flags(win)
                focused = bool(fl and (fl["active"] or fl["focused"]))
                out.append(Window(
                    ref=self._make_ref([ai, wi]),
                    title=(win.get_name() or "").strip(),
                    app=aname, pid=pid, focused=focused, bounds=bounds,
                ))
        return out

    # ------------------------------------------------------------ ağaç
    def tree(self, window_ref: str, light: bool = False) -> Element:
        A = self._Atspi
        if A is None:
            return Element(ref="atspi:0:0", role=Role.FRAME, name="AT-SPI yok")
        if not window_ref:
            ws = self.windows()
            if not ws:
                raise RuntimeError("erişilebilirlik ağacında pencere yok")
            focused = [w for w in ws if w.focused]
            window_ref = (focused or ws)[0].ref
        path = self._parse_ref(window_ref)
        if not path:
            raise ValueError(f"geçersiz pencere ref'i: {window_ref!r} "
                             "(win:… `windows` çıktısından ya da atspi:…)")
        node = A.get_desktop(0).get_child_at_index(path[0])
        for idx in path[1:]:
            node = node.get_child_at_index(idx) if node else None
        if node is None:
            raise RuntimeError(f"pencere bulunamadı: {window_ref}")
        # Kapalı menüler, gizli sekmeler ağaçta durur ama ekranda yoktur; onları
        # göstermek modeli görünmeyen öğeye tıklamaya iter. Pencerenin kendisi
        # SHOWING değilse (simge durumu) süzgeç kapatılır, yoksa ağaç boşalır.
        fl = self._flags(node)
        only_showing = bool(fl and fl["showing"])
        budget = _budget()
        root = self._walk(node, path, 0, only_showing, light, budget, fl)
        root.truncated = budget[2]
        return root

    def _walk(self, node, path: list[int], depth: int, only_showing: bool = False,
              light: bool = False, budget: Optional[list] = None,
              flags: Optional[dict] = None) -> Optional[Element]:
        """Düğüm ve altı. light: konum ve kimlikte kullanılmayan değerler okunmaz
        (her biri ayrı D-Bus gidiş-dönüşü). Gizli düğümde (only_showing) None."""
        fl = flags if flags is not None else self._flags(node)
        if depth and only_showing and fl is not None and not fl["showing"]:
            return None
        role = self._role(node)
        raw_role = self._raw_role(node)
        secret = raw_role == "password text"
        name = _clean_text(self._safe(node, "get_name"))
        need_value = (not secret) and (
            not light or role in _VOLATILE
            or (role in (Role.PANEL, Role.UNKNOWN) and not name))
        val = self._value(node) if need_value else ""
        if role in (Role.PANEL, Role.UNKNOWN) and val:
            val = _clean_text(val)
        el = Element(
            ref=self._make_ref(path),
            role=role,
            name=name,
            value=val,
            actions=self._actions(node),
            bounds=None if light else self._extents(node),
            focused=bool(fl and fl["focused"]),
            enabled=not (fl is not None and not fl["enabled"]),
            depth=depth,
            secret=secret,
        )
        if budget is not None:
            budget[0] -= 1
        if depth < self._max_depth:
            try:
                n = node.get_child_count()
            except Exception:
                n = 0
            for i in range(min(n, _MAX_CHILDREN)):  # tek düğümde patlamayı önle
                if budget is not None and (budget[0] <= 0 or time.monotonic() > budget[1]):
                    budget[2] = True
                    break
                try:
                    ch = node.get_child_at_index(i)
                except Exception:
                    ch = None
                if ch is None:
                    continue
                child = self._walk(ch, path + [i], depth + 1, only_showing, light, budget)
                if child is not None and self._keep(child):
                    el.children.append(child)
        return el

    @staticmethod
    def _keep(e: Element) -> bool:
        """Boş dekoratif düğüm mü? Adsız ve eylemsiz bir giriş alanı da tutulur
        (yazılabilir alanın adı olmayabilir). Değer burada ölçüt DEĞİL: hafif
        okumada çoğu değer okunmaz ve iki okuma aynı ağacı vermeli."""
        return bool(e.name or e.actions or e.children or e.role in _INTERACTIVE)

    # ---------------------------------------------- anlık görüntü hızlı yolu
    def probe(self, ref: str) -> Optional[dict]:
        """Ref'in yolundaki düğümü ve kimlik kanıtını, ağacın geri kalanını
        okumadan döndür: {"element", "ancestors", "pid", "title"} ya da None
        (yol artık geçerli değil / gizli / ağaçta yer almazdı).

        snapshot.resolve bunu tam okumadan önce dener; kanıt saklı olanla
        birebir tutarsa öğe odur. Yol + kimlik birlikte doğrulanır."""
        from ..snapshot import _ANCESTORS, stable_name
        A = self._Atspi
        path = self._parse_ref(ref)
        if A is None or not path or len(path) < 3 or len(path) - 2 > self._max_depth:
            return None
        if any(i >= _MAX_CHILDREN for i in path[2:]):
            return None
        try:
            app = A.get_desktop(0).get_child_at_index(path[0])
            if app is None:
                return None
            pid = app.get_process_id()
            win = app.get_child_at_index(path[1])
            if win is None:
                return None
            title = (win.get_name() or "").strip()
            wfl = self._flags(win)
            only_showing = bool(wfl and wfl["showing"])
            node, anc = win, ()
            for depth, idx in enumerate(path[2:], start=1):
                node = node.get_child_at_index(idx)
                if node is None:
                    return None
                fl = self._flags(node)
                if only_showing and fl is not None and not fl["showing"]:
                    return None
                if depth == len(path) - 2:
                    break
                role = self._role(node)
                name = _clean_text(self._safe(node, "get_name"))
                value = "" if self._raw_role(node) == "password text" else (
                    self._value(node) if role in _VOLATILE else "")
                nm = stable_name(Element(ref="", role=role, name=name, value=value))
                if nm:
                    anc = (anc + ((role.value, nm),))[-_ANCESTORS:]
            role = self._role(node)
            raw_role = self._raw_role(node)
            secret = raw_role == "password text"
            name = _clean_text(self._safe(node, "get_name"))
            val = "" if secret else self._value(node)
            if role in (Role.PANEL, Role.UNKNOWN) and val:
                val = _clean_text(val)
            el = Element(ref=self._make_ref(path), role=role, name=name,
                         value=val, actions=self._actions(node),
                         bounds=self._extents(node), focused=bool(fl and fl["focused"]),
                         enabled=not (fl is not None and not fl["enabled"]),
                         depth=len(path) - 2, secret=secret)
            try:
                kids = node.get_child_count()
            except Exception:
                kids = 0
            if not (self._keep(el) or kids):
                return None
        except Exception:
            return None
        return {"element": el, "ancestors": anc, "pid": pid, "title": title}

    # ------------------------------------------------------------ bul
    def find(self, query: str, window_ref: Optional[str] = None) -> list[Element]:
        q = (query or "").lower()
        if not q:
            return []
        trees: list[Element] = []
        if window_ref:
            trees.append(self.tree(window_ref))
        else:
            for w in self.windows():
                trees.append(self.tree(w.ref))
        hits: list[Element] = []

        def visit(e: Element) -> None:
            if q in e.name.lower() or q in (e.value or "").lower():
                if e.actions or e.role in _INTERACTIVE:
                    hits.append(e)
            for c in e.children:
                visit(c)

        for t in trees:
            visit(t)
        return hits

    # ------------------------------------------------------------ eylemler
    def click(self, ref: str) -> bool:
        node = self._resolve(ref)
        if node is None:
            return False
        role = self._role(node)
        a = self._iface(node, "get_action_iface")
        if a is not None:
            pairs: list[tuple[int, str]] = []
            for i in range(self._safe_n(a)):
                try:
                    pairs.append((i, _normalize_action(a.get_action_name(i))))
                except Exception:
                    pairs.append((i, ""))
            for i, an in pairs:
                if an in ("click", "toggle"):
                    try:
                        a.do_action(i)
                        return True
                    except Exception:
                        pass
            # Güvenli eylem süzgeci: metin girişlerinde 'activate' (form gönderme)
            # ve kaydırıcılarda 'jump' asla normal sol tık yerine tetiklenmez.
            if role not in (Role.ENTRY, Role.SLIDER):
                for i, an in pairs:
                    if an == "activate":
                        try:
                            a.do_action(i)
                            return True
                        except Exception:
                            pass
                if pairs and pairs[0][1] not in ("jump", "focus", "select"):
                    try:
                        a.do_action(pairs[0][0])
                        return True
                    except Exception:
                        pass
        # son çare: koordinata fiziksel tıkla. Wayland'de konum pencereye
        # görelidir; çevirisini yapan ComputerUseLinux.click tıklar.
        if os.environ.get("WAYLAND_DISPLAY"):
            return False
        b = self._extents(node)
        if b:
            return inp.click_at(b[0] + b[2] // 2, b[1] + b[3] // 2)
        return False

    @staticmethod
    def _verify_text_match(expected: str, got: str) -> bool:
        if len(expected) <= 4096:
            return got == expected
        return (len(got) == len(expected)
                and got[:32] == expected[:32]
                and got[-32:] == expected[-32:])

    def set_text(self, ref: str, text: str) -> bool:
        node = self._resolve(ref)
        if node is None:
            return False
        et = self._iface(node, "get_editable_text_iface")
        if et is not None:
            try:
                if et.set_text_contents(text) is not False:
                    if not self._is_password(node):
                        got = self._read_full_text(node)
                        if got is not None and not self._verify_text_match(text, got):
                            return False
                    return True
            except Exception:
                pass
        # Düzenlenebilir metin arayüzü yok: odaklayıp yazmayı facade yapar (doğru
        # giriş kanalıyla ve önce tümünü seçerek). Burada yazmak, odak alınamazsa
        # metni o an odaktaki başka bir alana gönderirdi.
        return False

    def insert_text(self, ref: str, text: str) -> dict:
        """Odak değiştirmeden AT-SPI EditableText ile imleç konumuna metin ekle."""
        if "\x00" in text:
            raise ValueError("NUL karakteri kabul edilmez")
        node = self._resolve(ref)
        if node is None:
            return {"ok": False, "verified": False, "route": "atspi-editable",
                    "error": "öğe bulunamadı"}
        secret = self._is_password(node)
        if any(c in text for c in ("\n", "\r", "\t")):
            if self._state(node, "MULTI_LINE") is False:
                return {"ok": False, "verified": False, "no_route": True,
                        "route": "atspi-editable",
                        "error": "satır sonu veya sekme yalnızca çok satırlı alanda desteklenir"}
        et = self._iface(node, "get_editable_text_iface")
        if et is None:
            return {"ok": False, "verified": False, "no_route": True,
                    "route": "atspi-editable", "error": "öğede EditableText arayüzü yok"}
        before = "" if secret else self._read_full_text(node)
        t = self._iface(node, "get_text_iface")
        pos = len(before) if before is not None else 0
        if t is not None:
            try:
                nsel = t.get_n_selections()
            except Exception:
                nsel = 0
            if nsel and nsel > 0:
                try:
                    sel = t.get_selection(0)
                    s0 = int(getattr(sel, "start_offset", sel[0]))
                    s1 = int(getattr(sel, "end_offset", sel[1]))
                    if s1 > s0:
                        et.delete_text(s0, s1)
                        pos = s0
                        if before is not None:
                            before = before[:s0] + before[s1:]
                    else:
                        caret = t.get_caret_offset()
                        if caret >= 0:
                            pos = caret
                except Exception:
                    pass
            else:
                try:
                    caret = t.get_caret_offset()
                    if caret >= 0:
                        pos = caret
                except Exception:
                    pass
        if before is not None:
            pos = max(0, min(pos, len(before)))
        try:
            ok = et.insert_text(pos, text, len(text.encode("utf-8")))
        except Exception as e:
            return {"ok": False, "verified": False, "secret": secret,
                    "route": "atspi-editable", "error": str(e)}
        if ok is False:
            return {"ok": False, "verified": False, "secret": secret,
                    "route": "atspi-editable", "error": "insert_text reddedildi"}
        if secret:
            return {"ok": True, "verified": False, "secret": True, "route": "atspi-editable"}
        after = self._read_full_text(node)
        if after is not None and before is not None:
            expected = before[:pos] + text + before[pos:]
            if not self._verify_text_match(expected, after):
                return {"ok": False, "verified": False, "secret": False,
                        "route": "atspi-editable",
                        "error": "yerleştirme sonrası geri okuma uyuşmadı"}
            return {"ok": True, "verified": True, "secret": False, "route": "atspi-editable"}
        return {"ok": True, "verified": False, "secret": False, "route": "atspi-editable"}

    def element_key_action(self, ref: str, combo: str) -> bool:
        """Odak taşımadan tek tuşu (Enter/Space) erişilebilirlik eylemine çevir."""
        key = (combo or "").strip().lower()
        if key not in ("enter", "return", "kp_enter", "space", " "):
            return False
        node = self._resolve(ref)
        if node is None:
            return False
        role = self._role(node)
        is_enter = key in ("enter", "return", "kp_enter")
        wanted: tuple[str, ...] = ()
        if role in (Role.BUTTON, Role.MENU_ITEM, Role.CHECKBOX, Role.RADIO):
            wanted = ("click", "toggle")
        elif role == Role.LINK and is_enter:
            wanted = ("click", "activate")
        elif role == Role.ENTRY and is_enter and self._state(node, "MULTI_LINE") is not True:
            wanted = ("activate",)
        if not wanted:
            return False
        a = self._iface(node, "get_action_iface")
        if a is None:
            return False
        for i in range(self._safe_n(a)):
            try:
                an = _normalize_action(a.get_action_name(i))
            except Exception:
                an = ""
            if an in wanted:
                try:
                    a.do_action(i)
                    return True
                except Exception:
                    return False
        return False

    def focused_info(self, window_ref: Optional[str] = None,
                     timeout: float = 0.35) -> Optional[dict]:
        """Odaktaki erişilebilir öğeyi döndür (Chromium document web altına iner)."""
        A = self._Atspi
        if A is None:
            return None
        roots = []
        if window_ref:
            path = self._parse_ref(window_ref)
            if path:
                n = A.get_desktop(0).get_child_at_index(path[0])
                for idx in path[1:]:
                    n = n.get_child_at_index(idx) if n else None
                if n is not None:
                    roots.append(n)
        else:
            for w in self.windows():
                if w.focused:
                    n = self._resolve(w.ref)
                    if n is not None:
                        roots.append(n)
                        break
        deadline = time.monotonic() + max(0.05, timeout)

        def scan(node, depth: int):
            if depth > self._max_depth or time.monotonic() > deadline:
                return None
            fl = self._flags(node)
            raw = self._raw_role(node)
            is_foc = bool(fl and fl["focused"])
            if is_foc and raw not in ("document web", "document frame"):
                return node
            try:
                cnt = min(node.get_child_count(), _MAX_CHILDREN)
            except Exception:
                cnt = 0
            for i in range(cnt):
                if time.monotonic() > deadline:
                    break
                try:
                    ch = node.get_child_at_index(i)
                except Exception:
                    ch = None
                if ch is not None:
                    hit = scan(ch, depth + 1)
                    if hit is not None:
                        return hit
            if is_foc:
                return node
            return None

        for root in roots:
            hit = scan(root, 0)
            if hit is not None:
                raw = self._raw_role(hit)
                editable = bool(
                    self._state(hit, "EDITABLE")
                    or self._iface(hit, "get_editable_text_iface") is not None
                    or raw in ("entry", "text", "password text", "terminal")
                )
                return {
                    "role": self._role(hit).value,
                    "raw_role": raw,
                    "name": _clean_text(self._safe(hit, "get_name")),
                    "editable": editable,
                    "secret": raw == "password text",
                }
        return None

    def focus(self, ref: str) -> bool:
        node = self._resolve(ref)
        if node is None:
            return False
        c = self._iface(node, "get_component_iface")
        if c is not None:
            try:
                return bool(c.grab_focus())
            except Exception:
                pass
        a = self._iface(node, "get_action_iface")
        if a is not None:
            for i in range(self._safe_n(a)):
                try:
                    if _normalize_action(a.get_action_name(i)) == "focus":
                        a.do_action(i)
                        return True
                except Exception:
                    pass
        return False

    def bounds(self, ref: str) -> Optional[tuple[int, int, int, int]]:
        node = self._resolve(ref)
        return self._extents(node) if node is not None else None

    def key(self, combo: str) -> bool:
        return inp.key(combo)

    def type_text(self, text: str) -> bool:
        return inp.type_text(text)

    # ------------------------------------------------------------ ekran
    def screenshot(self, path: str) -> Screenshot:
        path = os.path.abspath(path)
        tools = [
            (["spectacle", "-b", "-n", "-o", path], "spectacle"),   # KDE
            (["grim", path], "grim"),                               # wlroots
            (["gnome-screenshot", "-f", path], "gnome-screenshot"),
            (["scrot", path], "scrot"),                             # X11
        ]
        used = ""
        for cmd, nm in tools:
            if shutil.which(nm) and not used:
                try:
                    subprocess.run(cmd, timeout=15,
                                   stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, check=True)
                    if os.path.exists(path) and os.path.getsize(path) > 0:
                        used = nm
                        break
                except Exception:
                    continue
        w, h = self._png_size(path)
        return Screenshot(path=path, width=w, height=h,
                          display=os.environ.get("WAYLAND_DISPLAY")
                          or os.environ.get("DISPLAY"), backend=used)

    # ------------------------------------------------------------ yardımcı
    def _iface(self, node, getter: str):
        try:
            return getattr(node, getter)()
        except Exception:
            return None

    def _raw_role(self, node) -> str:
        try:
            return (node.get_role_name() or "").lower()
        except Exception:
            return ""

    def _is_password(self, node) -> bool:
        return self._raw_role(node) == "password text"

    def _read_full_text(self, node) -> Optional[str]:
        t = self._iface(node, "get_text_iface")
        if t is None:
            return None
        try:
            n = t.get_character_count()
            if n < 0:
                return None
            return t.get_text(0, n)
        except Exception:
            return None

    def _role(self, node) -> Role:
        try:
            return _ROLE_MAP.get(self._raw_role(node), Role.UNKNOWN)
        except Exception:
            return Role.UNKNOWN

    def _safe(self, node, meth: str):
        try:
            return getattr(node, meth)()
        except Exception:
            return None

    def _safe_n(self, a) -> int:
        try:
            return a.get_n_actions()
        except Exception:
            return 0

    def _value(self, node) -> str:
        t = self._iface(node, "get_text_iface")
        if t is not None:
            try:
                n = t.get_character_count()
                if 0 < n <= 200:
                    return t.get_text(0, n)
            except Exception:
                pass
        v = self._iface(node, "get_value_iface")
        if v is not None:
            try:
                return str(v.get_current_value())
            except Exception:
                pass
        return ""

    def _actions(self, node) -> list[str]:
        a = self._iface(node, "get_action_iface")
        if a is None:
            return []
        out: list[str] = []
        for i in range(self._safe_n(a)):
            try:
                nm = _normalize_action(a.get_action_name(i))
            except Exception:
                nm = ""
            if nm and nm not in out:
                out.append(nm)
        return out

    def _extents(self, node):
        c = self._iface(node, "get_component_iface")
        if c is None:
            return None
        try:
            A = self._Atspi
            e = c.get_extents(A.CoordType.SCREEN)
            if e.width > 0 and e.height > 0:
                return (e.x, e.y, e.width, e.height)
        except Exception:
            pass
        return None

    def _flags(self, node) -> Optional[dict]:
        """Durum kümesini BİR kez oku (her `_state` ayrı çağrıdır)."""
        try:
            A = self._Atspi
            st = node.get_state_set()
            T = A.StateType
            return {"showing": st.contains(T.SHOWING), "focused": st.contains(T.FOCUSED),
                    "enabled": st.contains(T.ENABLED), "active": st.contains(T.ACTIVE)}
        except Exception:
            return None

    def _state(self, node, name: str) -> Optional[bool]:
        try:
            A = self._Atspi
            st = node.get_state_set()
            return st.contains(getattr(A.StateType, name))
        except Exception:
            return None

    @staticmethod
    def _png_size(path: str) -> tuple[int, int]:
        """PNG IHDR'den genişlik/yükseklik (PIL'siz)."""
        try:
            with open(path, "rb") as f:
                head = f.read(26)
            if head[:8] == b"\x89PNG\r\n\x1a\n":
                w, h = struct.unpack(">II", head[16:24])
                return w, h
        except Exception:
            pass
        return 0, 0

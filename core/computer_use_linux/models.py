"""Computer Use Linux çekirdek veri modelleri.

Bu modüller tüm backend ve adaptörlerin ortak dilidir (contract).
Backend'ler bunu doldurur, adaptörler bunu sunar.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Any, Optional


class Role(str, Enum):
    """Erişilebilirlik ağacındaki öğe rolü (küçük harf, backend-bağımsız)."""
    FRAME = "frame"
    WINDOW = "window"
    BUTTON = "button"
    ENTRY = "entry"
    TEXT = "text"
    MENU = "menu"
    MENU_ITEM = "menu_item"
    CHECKBOX = "checkbox"
    RADIO = "radio"
    COMBOBOX = "combobox"
    TAB = "tab"
    LIST = "list"
    LIST_ITEM = "list_item"
    TREE = "tree"
    TREE_ITEM = "tree_item"
    LINK = "link"
    IMAGE = "image"
    SLIDER = "slider"
    PANEL = "panel"
    DIALOG = "dialog"
    TERMINAL = "terminal"
    UNKNOWN = "unknown"


# Eylem adları (backend-bağımsız normalize edilmiş)
class Action(str, Enum):
    CLICK = "click"
    SET_TEXT = "set_text"
    FOCUS = "focus"
    TOGGLE = "toggle"
    SELECT = "select"
    EXPAND = "expand"
    SCROLL = "scroll"
    KEY = "key"          # ham tuş gönder (örn. "ctrl+c")
    TYPE = "type"        # metin yaz


@dataclass
class Capability:
    """Bir backend'in ne yapabildiğini anlatır.

    Metin-tabanlı modeller bunu okuyup 'ne yapabilirim?' sorusunu yanıtlar.
    """
    name: str
    available: bool
    detail: str = ""
    needs: list[str] = field(default_factory=list)  # eksik bağımlılıklar


@dataclass
class Element:
    """Erişilebilirlik ağacındaki tek bir düğüm — AI'nın 'gördüğü' şey."""
    ref: str                      # opak referans (backend'e özgü, örn "atspi:0:1/3/2")
    role: Role = Role.UNKNOWN
    name: str = ""
    value: str = ""               # entry/checkbox için mevcut değer
    actions: list[str] = field(default_factory=list)
    bounds: Optional[tuple[int, int, int, int]] = None  # x,y,w,h
    focused: bool = False
    enabled: bool = True
    depth: int = 0
    children: list["Element"] = field(default_factory=list)
    truncated: bool = False       # kökte: düğüm/süre bütçesi aşıldı, ağaç eksik
    secret: bool = False          # parola alanı vb.: değeri okunmaz/gösterilmez

    def to_dict(self, with_children: bool = True) -> dict[str, Any]:
        d = {
            "ref": self.ref,
            "role": self.role.value,
            "name": self.name,
        }
        if self.value and not self.secret:
            d["value"] = self.value
        if self.actions:
            d["actions"] = self.actions
        if self.bounds:
            d["bounds"] = list(self.bounds)
        if self.focused:
            d["focused"] = True
        if not self.enabled:
            d["enabled"] = False
        if self.secret:
            d["secret"] = True
        if with_children and self.children:
            d["children"] = [c.to_dict(True) for c in self.children]
        return d

    def is_wrapper(self) -> bool:
        """İsimsiz, değersiz yerleşim kabı mı? (Electron/web her <div>'i panel
        yapar ve hepsine 'click' verir — modele hiçbir şey anlatmaz.)"""
        return (self.role in (Role.PANEL, Role.UNKNOWN) and not self.name.strip()
                and not self.value and not self.focused
                and set(self.actions) <= {"click", "focus"})

    def render(self, indent: int = 0, max_name: int = 60,
               refs: Optional[dict[str, str]] = None, interactive: bool = False,
               detail: str = "compact") -> str:
        """LLM dostu metin satırı: `  [button] Kaydet  <click>  ref=@s7k2m9qx:e4`
        İsimsiz kaplar yazılmaz, çocukları bir üst girintiye çıkar; tıklanabilir
        öğeler ref'iyle yazılır ki model ayrıca `find` çağırmadan tıklayabilsin.
        refs: arka uç ref'i → anlık görüntü ref'i (verilirse yalnızca bunlar
        ref'li yazılır). interactive: ref'i olmayan dalları buda.
        detail: 'minimal' | 'compact' (varsayılan) | 'full'.
        """
        if detail not in ("minimal", "compact", "full"):
            raise ValueError(f"geçersiz ağaç ayrıntı düzeyi: {detail!r}")
        return "\n".join(self._lines(indent, max_name, refs, interactive, root=True, detail=detail))

    def _has_ref(self, refs: dict[str, str]) -> bool:
        return self.ref in refs or any(c._has_ref(refs) for c in self.children)

    def _lines(self, indent: int, max_name: int, refs: Optional[dict[str, str]] = None,
               interactive: bool = False, root: bool = False, detail: str = "compact") -> list[str]:
        if interactive and refs is not None and not root and not self._has_ref(refs):
            return []
        if not root and self.is_wrapper() and (refs is None or self.ref not in refs):
            out: list[str] = []
            for c in self.children:
                out.extend(c._lines(indent, max_name, refs, interactive, detail=detail))
            return out
        pad = "  " * indent
        nm = self.name[:max_name].replace("\n", " ")
        extra = ""
        if detail != "minimal" and self.actions:
            extra = f"  <{','.join(self.actions)}>"
        if self.value and not self.secret:
            if detail != "minimal" or self.value.strip() != self.name.strip():
                extra += f"  = {self.value[:40]!r}"
        if detail == "full" and self.bounds:
            extra += f"  @{self.bounds[0]},{self.bounds[1]}+{self.bounds[2]}x{self.bounds[3]}"
        if self.secret:
            extra += "  (secret)"
        if self.focused:
            extra += "  (*)"
        if not self.enabled:
            extra += "  (devre dışı)"
        if refs is not None:
            if not root and self.ref in refs:
                extra += f"  ref={refs[self.ref]}"
        elif not root and (self.actions or self.value):
            extra += f"  ref={self.ref}"
        out = [f"{pad}[{self.role.value}] {nm}{extra}"]
        for c in self.children:
            out.extend(c._lines(indent + 1, max_name, refs, interactive, detail=detail))
        return out


@dataclass
class Window:
    """Üst düzey pencere."""
    ref: str
    title: str = ""
    app: str = ""
    pid: Optional[int] = None
    focused: bool = False
    bounds: Optional[tuple[int, int, int, int]] = None
    terminal: Optional[dict[str, Any]] = None

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if v not in (None, "", False)}


@dataclass
class Screenshot:
    """Ekran görüntüsü sonucu."""
    path: str
    width: int
    height: int
    display: Optional[str] = None
    taken_at: float = field(default_factory=time.time)
    backend: str = ""
    # Görüntü pikseli → ekran koordinatı: ekran = origin + görüntü / scale
    scale: float = 1.0
    origin: tuple[int, int] = (0, 0)
    # Görüntünün kapsadığı ekran (çıkış) adı; tüm masaüstü ya da bilinmiyorsa ""
    screen: str = ""

    def to_screen(self, x: float, y: float) -> tuple[int, int]:
        return (round(self.origin[0] + x / self.scale),
                round(self.origin[1] + y / self.scale))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CommandResult:
    """TUI/terminal komut sonucu."""
    output: str
    exit_code: int = 0
    session: str = ""
    timed_out: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

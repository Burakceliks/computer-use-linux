"""Computer Use Linux — yapay zekâ ajanlarına uzaktan görme + kontrol yeteneği.

Evrensel köprü: her harness'a (MCP'li/MCP'siz), her modele (tool-calling
olan/olmayan), GUI ve terminal (TUI) ortamlarına takılır.

Dışa açılan adlar tembel yüklenir (PEP 562): imleç daemon'u ve giriş servisi
gibi yan süreçler `computer_use_linux.agent_cursor` vb. içe aktarınca ağır
`desktop`/`snapshot` zinciri belleğe girmez.
"""
from typing import TYPE_CHECKING

__version__ = "0.8.0"
__all__ = [
    "ComputerUseLinux", "Element", "Window", "Screenshot", "CommandResult",
    "Capability", "Role", "Action", "__version__",
]

_LAZY = {
    "ComputerUseLinux": ".desktop",
    "Action": ".models", "Capability": ".models", "CommandResult": ".models",
    "Element": ".models", "Role": ".models", "Screenshot": ".models", "Window": ".models",
}


def __getattr__(name: str):
    mod = _LAZY.get(name)
    if mod is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    import importlib
    value = getattr(importlib.import_module(mod, __name__), name)
    globals()[name] = value          # sonraki erişim doğrudan
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))


if TYPE_CHECKING:                    # tip denetleyicileri için gerçek adlar
    from .desktop import ComputerUseLinux  # noqa: F401
    from .models import (  # noqa: F401
        Action, Capability, CommandResult, Element, Role, Screenshot, Window,
    )

#!/usr/bin/env python3
"""MCP sunucusunun stdio üzerinden gerçek JSON-RPC testi (salt okuma araçları).

    python3 tests/test_mcp_stdio.py
"""
import json
import os
import subprocess
import urllib.parse
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
EXPECTED = {"cul_observe", "cul_windows", "cul_window_action",
            "computer_use_linux_click", "computer_use_linux_click_at", "cul_scroll", "cul_drag",
            "cul_key", "cul_type", "cul_screenshot", "cul_terminals",
            "cul_terminal_read", "cul_terminal_send", "cul_run",
            "cul_launch", "cul_tree", "cul_cursor", "cul_cleanup",
            "cul_click", "cul_click_at", "cul_click_text"}


# Python SDK'nın stdio_client'ı (ve bazı istemciler) sunucuyu yalnız bu
# değişkenlerle başlatır: D-Bus/DISPLAY yok. Sunucu oturumu kendisi bulmalı.
MINIMAL_KEYS = ("HOME", "LOGNAME", "PATH", "SHELL", "TERM", "USER")


def run(label: str, env: dict) -> int:
    print(f"[{label}]")
    p = subprocess.Popen([sys.executable, f"{ROOT}/adapters/mcp/server.py"],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, text=True,
                         env={**env, "CUL_CURSOR": "0"})
    seq = iter(range(1, 100))

    def rpc(method, params=None, notify=False):
        msg = {"jsonrpc": "2.0", "method": method, "params": params or {}}
        if not notify:
            msg["id"] = next(seq)
        p.stdin.write(json.dumps(msg) + "\n")
        p.stdin.flush()
        if notify:
            return None
        while True:
            line = p.stdout.readline()
            if not line:
                raise RuntimeError("sunucu kapandı")
            r = json.loads(line)
            if r.get("id") == msg["id"]:
                if "error" in r:
                    raise RuntimeError(r["error"])
                return r["result"]

    fails = 0

    def check(name, ok, detail=""):
        nonlocal fails
        fails += not ok
        print(f"  {'✓' if ok else '✗'} {name}" + (f" — {detail}" if detail else ""))

    try:
        init = rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                  "clientInfo": {"name": "test", "version": "0"}})
        check("initialize", init["serverInfo"]["name"] == "computer-use-linux")
        rpc("notifications/initialized", notify=True)
        tools = {t["name"] for t in rpc("tools/list")["tools"]}
        check(f"tools/list ({len(tools)} araç)", EXPECTED <= tools, str(EXPECTED - tools))
        obs = rpc("tools/call", {"name": "cul_observe", "arguments": {}})
        data = json.loads(obs["content"][0]["text"]) if obs["content"][0]["type"] == "text" else {}
        if "structuredContent" in obs:
            data = obs["structuredContent"].get("result", obs["structuredContent"])
        check("observe pencere+terminal döndü",
              bool(data.get("windows")) and "terminals" in data,
              f"{len(data.get('windows', []))} pencere, {len(data.get('terminals', []))} terminal")
        shot = rpc("tools/call", {"name": "cul_screenshot", "arguments": {"max_width": 640}})
        kinds = [c["type"] for c in shot["content"]]
        check("screenshot görüntü + açıklama döndü", kinds == ["image", "text"], str(kinds))
        res = {r["uri"] for r in rpc("resources/list")["resources"]}
        check("resources/list", {"cul://windows", "cul://terminals"} <= res, str(res))
        tpl = {t["uriTemplate"] for t in rpc("resources/templates/list")["resourceTemplates"]}
        check("resources/templates/list", "cul://tree/{ref}" in tpl, str(tpl))
        wins = json.loads(rpc("resources/read", {"uri": "cul://windows"})["contents"][0]["text"])
        check("windows kaynağı canlı liste", bool(wins) and all("ref" in w for w in wins),
              f"{len(wins)} pencere")
        terms = json.loads(rpc("resources/read", {"uri": "cul://terminals"})["contents"][0]["text"])
        check("terminals kaynağı liste", isinstance(terms, list), f"{len(terms)} terminal")
        # Erişilebilirlik ağacı yayınlamayan pencereler olabilir (canlı masaüstü):
        # ağacı okunan ilk pencereyle dene, hiçbiri yoksa atla — çökme.
        tree = None
        for w in wins:
            enc = urllib.parse.quote(w["ref"], safe="")
            try:
                tree = rpc("resources/read", {"uri": f"cul://tree/{enc}"})["contents"][0]
                break
            except RuntimeError:
                continue
        if tree is not None:
            # ağaç metni anlık görüntü başlığıyla (# anlık görüntü @…) ya da düğümle başlar
            check("tree kaynağı (yüzde kodlu win ref)", tree["text"].startswith(("[", "# ")),
                  tree["text"].splitlines()[0][:60])
        elif wins:
            print("  ⊘ tree kaynağı: hiçbir pencere ağaç yayınlamıyor — atlandı")
        if wins:
            try:
                foc = rpc("resources/read", {"uri": "cul://tree/focused"})["contents"][0]
                check("tree/focused etkin pencereyi verir", foc["text"].startswith(("[", "# ")),
                      foc["text"].splitlines()[0][:60])
            except RuntimeError as e:
                print(f"  ⊘ tree/focused: etkin pencere ağaç yayınlamıyor — atlandı ({str(e)[:50]})")
        try:
            rpc("resources/read", {"uri": "cul://tree/win%3A%7Byok%7D"})
            check("olmayan pencere → hata", False)
        except RuntimeError as e:
            check("olmayan pencere → hata", True, str(e)[:70])
        bad = rpc("tools/call", {"name": "cul_terminal_read", "arguments": {"ref": "x"}})
        check("geçersiz ref → okunur araç hatası", bad.get("isError") is True,
              bad["content"][0]["text"][:80])
        nox = rpc("tools/call", {"name": "cul_cursor", "arguments": {}})
        check("cul_cursor koordinatsız → okunur hata", nox.get("isError") is True
              and "x and y" in nox["content"][0]["text"], nox["content"][0]["text"][:80])
        hid = rpc("tools/call", {"name": "cul_cursor", "arguments": {"hide": True}})
        check("cul_cursor hide=True çağrılabilir", not hid.get("isError"),
              hid["content"][0]["text"][:80])
    finally:
        p.terminate()
    print(f"MCP [{label}]: {'TAMAM' if not fails else f'{fails} başarısız'}")
    return 1 if fails else 0


def main() -> int:
    minimal = {k: os.environ[k] for k in MINIMAL_KEYS if k in os.environ}
    return run("tam ortam", dict(os.environ)) | run("kısıtlı ortam (SDK varsayılanı)", minimal)


if __name__ == "__main__":
    sys.exit(main())

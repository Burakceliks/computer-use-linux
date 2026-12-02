<p align="center">
  <img src="./docs/assets/banner.svg" alt="Computer Use Linux: AI ajanlarına gerçek masaüstünde göz ve el" width="100%">
</p>

<p align="center">
  <a href="https://computeruselinux.vercel.app"><img src="https://img.shields.io/badge/site-computeruselinux.vercel.app-f2922b?style=flat-square" alt="Site"></a>
  <a href="https://github.com/m3lonxd/computer-use-linux/stargazers"><img src="https://img.shields.io/github/stars/m3lonxd/computer-use-linux?style=flat-square&color=f2922b" alt="GitHub stars"></a>
  <a href="https://github.com/m3lonxd/computer-use-linux/releases/latest"><img src="https://img.shields.io/github/v/release/m3lonxd/computer-use-linux?style=flat-square&color=50fa7b" alt="GitHub release"></a>
  <a href="https://github.com/m3lonxd/computer-use-linux/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/m3lonxd/computer-use-linux/ci.yml?branch=master&style=flat-square&label=tests" alt="Tests"></a>
  <img src="https://img.shields.io/badge/platform-Linux%20%7C%20Windows%20%7C%20macOS-b18cff?style=flat-square" alt="Platform: Linux, Windows, macOS">
  <img src="https://img.shields.io/badge/python-3.9%2B-6cb6ff?style=flat-square" alt="Python 3.9+">
  <img src="https://img.shields.io/badge/arayüz-CLI%20%7C%20MCP%20%7C%20HTTP-8f8a7f?style=flat-square" alt="Arayüz: CLI, MCP, HTTP">
  <img src="https://img.shields.io/badge/license-MIT-8f8a7f?style=flat-square" alt="License: MIT">
</p>

<p align="center"><a href="./README.md">English</a> · <strong>Türkçe</strong> · <a href="https://computeruselinux.vercel.app/">English site</a> · <a href="https://computeruselinux.vercel.app/tr/">Türkçe site</a></p>

Bir AI ajanına masaüstünü ve üzerinde açık terminalleri **görme ve
kullanma** yetkisi verir. Linux'ta doğdu (KDE, GNOME, X11, Sway, Hyprland, niri, labwc, i3);
aynı komutlar Windows ve macOS'ta da çalışır. Ajan kabuk komutu
çalıştırabiliyorsa yeter: Claude Code, Codex, Aider, opencode, kendi betiğin ya da tool-calling'i olmayan bir
yerel model.

- **0,1 sn PipeWire ekran görüntüsü + 3 ms kimlik kanıtlı ref'ler** — önce AT-SPI / UIA / AX ağacını okur; kör koordinat tıklaması yerine bayat veya belirsiz hedefleri (`STALE_REF`, `AMBIGUOUS_TARGET`) reddeder.
- **Toplu adım + `--after` farkları (`do`)** — tık → doldur → bekle adımlarını tek çağrıda birleştirir, yalnız `+` / `-` / `~` arayüz farkını döndürür; model turunu ve token maliyetini azaltır.
- **Canlı terminal kontrolü** — GUI uygulamalarının yanında açık `Konsole`, `tmux`, `kitty`, `wezterm`, `screen`, `Terminal.app`, `iTerm2` ve Windows konsol oturumlarını doğrudan okur ve komut yazar.
- **Görünür imleçli paralel ajanlar (`--agent AD`)** — her ajan kendi servisini, ayrı renkte click-through imlecini ve sıralı girdi kirasını alır; senin farene dokunmaz.

<p align="center">
  <img src="./docs/assets/demo.svg" alt="observe, toplu do --after farkları ve ayrı imleçli paralel ajanları gösteren animasyonlu demo" width="100%">
</p>

```console
$ computer-use-linux observe
Pencereler (6) — * etkin:
  * org.kde.konsole        1920x1080+1080+0     api : claude — Konsole
    firefox                1920x1080+1080+0     Player — Mozilla Firefox
    ...
Açık terminaller (4):
  konsole:7891:1       claude         ~/projects/api        api : claude
  konsole:29769:1      ssh            ~                     deploy@staging

$ computer-use-linux term-read konsole:29769:1          # başka bir terminalin ekranı
$ computer-use-linux term-send konsole:7891:1 "testleri çalıştır" --enter
$ computer-use-linux screenshot --window win:{…}      # ya da --screen DP-4 | --region X Y W H
$ computer-use-linux click 412 230 --from-shot          # görüntüde gördüğün yere tıkla
$ computer-use-linux type "Merhaba dünya — ğüşıöç"
```

## Ne yapabilir

| | Linux | Windows | macOS |
|---|---|---|---|
| **Ekrandaki her pencere** — başlık, uygulama, konum; öne getir, küçült, kapat | KWin · GNOME eklentisi · hyprctl · swaymsg · i3 · niri · labwc · EWMH | EnumWindows | CGWindowList + AX |
| **Gerçek fare** — tık, sağ/çift tık, kaydırma, sürükleme; imleç yerine döner | XTEST · RemoteDesktop portalı · sanal kalem · Sway IPC | SendInput | CGEvent |
| **Gerçek klavye** — kısayollar, her dilde metin | XTEST · portal + pano · wtype | SendInput (Unicode) | CGEvent (Unicode) |
| **Butona adıyla basma** — fare hiç oynamaz | AT-SPI | UI Automation | Accessibility (AX) |
| **Electron/Chromium'u ağacı açık başlatma** — `computer-use-linux launch` | bayrak + ortam | bayrak | bayrak |
| **Açık terminaller** — başka bir ajanın, ssh'ın, build'in ekranını oku; ona yaz | Konsole D-Bus, tmux, kitty, wezterm, screen | konsol tamponu (AttachConsole) | Terminal.app, iTerm2, tmux |
| **Kendi terminali** — komut çalıştır, çıktıyı al | tmux / PTY | cmd.exe | tmux / PTY |
| **Görünür ajan imleci** — ajan nerede çalışıyor gör; senin farene dokunmaz, tıklamayı engellemez | X11/XWayland pencere · Material Bibata renkleri ya da kendi ok | katmanlı pencere · kendi ok | NSWindow · sistem oku |
| **Ekran görüntüsü** — ~0,1 sn; etkin monitör, tek pencere ya da bölge (`--screen`, `--region`); görüntü koordinatıyla tıkla | PipeWire yayını (her monitör ayrı) · spectacle · grim · Xlib | GDI | screencapture |
| **Paralel ajanlar** — `--agent AD`: her ajana ayrı servis, ayrı renkte imleç, ayrı ekran görüntüsü kaydı | Material Bibata imleçleri · ayrı daemon | katmanlı pencere | NSWindow |

### Ref'ler yanlış düğmeye basmaz

`tree` her okumada bir **anlık görüntü** alır ve eyleme açık her öğeye o
okumaya bağlı bir ref verir:

```console
$ computer-use-linux tree --window win:{…} -i
# anlık görüntü @s7k2m9qx — Hesap Makinesi
[frame] Hesap Makinesi
  [button] 7  <click>  ref=@s7k2m9qx:e4
  [button] Temizle  <click>  ref=@s7k2m9qx:e11
$ computer-use-linux click @s7k2m9qx:e4
```

Ref'in arkasında konum değil kimlik kanıtı durur: pencerenin süreci ve
başlığı, öğenin rolü, kararlı adı, adlı ataları. Eylemden hemen önce canlı
ağaç yeniden okunur ve öğe bu kanıtla aranır. Arada bir düğme eklenip liste
kaysa da ref aynı öğeye gider. Kanıtlanamazsa hiçbir şeye basılmaz:
`STALE_REF` (öğe gitti) ya da `AMBIGUOUS_TARGET` (artık birden çok öğe
uyuyor) döner, ajan yeniden `tree` alır. Devre dışı düğme 5 sn'ye kadar
beklenir (`CUL_WAIT`), olmazsa `TIMEOUT`. Yoğun uygulamada
`tree --root @s…:e3 -i` yalnız bir bölgeyi açar.

### Hızlı: bir tık bir model turu değil

Her CLI çağrısı eskiden yeni bir Python süreci, yeni D-Bus/AT-SPI bağlantısı ve
pencerenin tüm ağacını yeniden okumaydı; imleç animasyonu da tıkı bekletiyordu.
v0.7'de:

- **Arka plan servisi** (Linux'ta varsayılan): ilk `computer-use-linux` çağrısı servisi
  başlatır, sonrakiler bağlantıları sıcak tutan servise gider — çağrı başına
  süreç maliyeti yarıya iner. Kod değişince servis kendiliğinden yenilenir,
  10 dk boşta kalınca kapanır. `computer-use-linux service status|stop`, kapatmak için
  `CUL_SERVICE=0`.
- **Ref hızlı yolu:** tıklamadan önce yalnızca ref'in yolundaki düğüm ve ataları
  okunur; kimlik kanıtı tutarsa ağacın geri kalanı okunmaz (GTK test
  uygulamasında 18 ms → 3 ms). Tutmazsa tam okuma. Her eylemde tam okuma için
  `CUL_STRICT=1`.
- **Takip edilebilir imleç:** ajan imleci hedefe ~300 ms'de yumuşakça süzülür,
  tık imleç vardığında atılır (`CUL_CURSOR_MS`; hızlı kip için ör. 60). İmleç
  gerçek farenle karışmaz: [Material Bibata](https://github.com/SakibShahariar/material-bibata-cursor)
  renk temaları kuruluysa varsayılan imleç Mint, her paralel ajan ayrı renk
  (Sunset, Sky Blue, Pink Rose…); kurulu değilse Computer Use Linux kendi yumuşak
  okunu ajan renginde çizer (`CUL_CURSOR_THEME=arrow` hep kendi ok, `tint` temanın
  oku boyalı, `1` tema olduğu gibi). Daemon yoksa arka planda başlar.
- **Daha az model turu:**

```console
$ computer-use-linux do 'click-text "Yeni"' 'fill @s…:e9 "rapor.txt" --enter' 'wait --element Kaydedildi' --after
[1] ✓ click-text "Yeni"
[2] ✓ fill @s…:e9 "rapor.txt" --enter
[3] ✓ wait --element Kaydedildi
# sonrası @s7q… — Belge
+ [button] Kapat  ref=@s7q…:e4
```

`--after` eylemden sonra neyin değiştiğini yazar (yeni öğeler ref'leriyle), ayrı
doğrulama turu gerekmez. `wait` koşulu içeride yoklar. MCP'de `cul_batch`,
HTTP'de `POST /batch` aynı işi yapar.

`CUL_TRACE=1` her adımın süresini yazar; `computer-use-linux bench` p50/p95 ölçer.

- **Ekran görüntüsü 0,1 sn:** kare açık PipeWire yayınından alınır (çoklu
  monitörde her ekranın yayını ayrı). Varsayılan, etkin pencerenin
  monitörü: üç monitör tek resme küçülünce yazı okunmuyordu. Yakından bakmak
  için `--region X Y W H`, başka ekran için `--screen DP-4 | all`.

Birden çok ajan aynı makinede çalışıyorsa fare/klavye olayları bir **girdi
kirasıyla** sıraya girer: bir ajanın sürüklemesinin ortasına ötekinin tuşu
karışmaz. Kira yalnız gönderim süresince tutulur.

### Paralel ajanlar

```console
$ computer-use-linux --agent research screenshot
$ computer-use-linux --agent writer type "metin" --window win:{a41f…}
```

Her ad kendi arka plan servisini alır: bir ajanın `wait`/`do` beklemesi
ötekini durdurmaz (ortak serviste 4,75 sn, ayrı ajanlarda 0,2 sn). Her ajanın
imleci ayrı süreç ve ayrı renktir — kuruluysa Material Bibata varyantları
(Sunset, Sky Blue, Pink Rose…), kullanıcının kendi teması hariç. `--from-shot`
her ajanın kendi son görüntüsüne göre çevrilir. `type`/`key --window`
pencereyi öne alma ile yazmayı tek kira içinde yapar; başka ajan araya girip
tuşları başka pencereye götüremez.

Bu iki fikir [agent-desktop](https://github.com/vercel-labs/agent-desktop)
(Apache-2.0) projesinden uyarlandı; kod Computer Use Linux için Python'da yeniden
yazıldı. Ek Linux bileşimci arka uçları (niri, labwc, i3, GNOME Shell eklentisi),
açık terminal sürücüleri (kitty, wezterm, screen), AT-SPI sertleştirmesi, ağaç
taşırma ve arama, ekran görüntüsünde imleç gizleme ve arka plan girdi kanalları
[`agent-sh/computer-use-linux`](https://github.com/agent-sh/computer-use-linux)
(MIT) projesinden uyarlandı. Lisans metinleri:
[THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md).

Root / yönetici gerekmez. Wayland'de fare ve klavye için masaüstü **bir kez**
izin sorar; macOS'ta Erişilebilirlik ve Ekran Kaydı izni bir kez verilir.
Windows ve X11 ayrıca izin istemez.

## Kurulum

**Linux**

```bash
git clone https://github.com/m3lonxd/computer-use-linux
cd computer-use-linux
./install.sh          # ~/bin altına komutları koyar, eksik paketleri listeler
computer-use-linux setup       # erişilebilirliği açar; Wayland izin penceresinde
                      # "Allow restoring…" işaretle → Share
computer-use-linux caps        # neyin çalıştığını gösterir
```

`pip` ile kurmak isterseniz sistem paketlerini (python3-dbus, python3-gi)
görebilmesi için: `pipx install --system-site-packages .`

**Windows** (Python 3.9+)

```powershell
git clone https://github.com/m3lonxd/computer-use-linux
cd computer-use-linux
py -m pip install .[all]   # comtypes (UI Automation) otomatik gelir
computer-use-linux caps
```

**macOS** (Python 3.9+)

```bash
git clone https://github.com/m3lonxd/computer-use-linux
cd computer-use-linux
python3 -m pip install '.[all]'
computer-use-linux setup       # Erişilebilirlik + Ekran Kaydı izin istemlerini açar
computer-use-linux caps
```

Tüm sistem bağımlılıkları: [docs/DEPENDENCIES.tr.md](docs/DEPENDENCIES.tr.md).

## Ajanına bağla

| Ajan | Bağlantı |
|---|---|
| Kabuk çalıştıran her harness | `computer-use-linux skill` çıktısını sistem talimatına ekle |
| MCP istemcisi (Claude Code, Claude Desktop, Cursor) | `claude mcp add computer-use-linux -- ~/bin/computer-use-linux-mcp` — `ToolAnnotations` destekli 36 araç (`cul_batch`, `cul_move`, `cul_tree_page`, `cul_window_move`, `cul_window_resize`; eski `computer_use_linux_click*` adları `cul_click*` için takma ad) + canlı kaynaklar (`cul://windows`, `cul://terminals`, `cul://tree/{ref}`), ekran görüntüsü görsel olarak döner |
| Claude Code eklentisi | Beceri ve MCP sunucusunu tek seferde kaydetmek için paket içi [`.claude-plugin/marketplace.json`](.claude-plugin/marketplace.json) manifestini ekle |
| HTTP konuşan uzak ajan | `CUL_TOKEN=… computer-use-linux-http --port 8788` ya da servis olarak: `deploy/install-service.sh` |
| Tool-calling'i olmayan model | `computer-use-linux-agent --model-cmd "ollama run qwen2.5" --goal "…"` |

### Başka makineden bağlanma

`deploy/install-service.sh` HTTP adaptörünü systemd kullanıcı servisi olarak
kurar: grafik oturumla başlar, onunla kapanır. Token
`~/.config/computer-use-linux/http.token` içinde 600 izniyle üretilir, komut satırında
görünmez. Varsayılan olarak yalnızca `127.0.0.1` dinlenir; uzaktan en güvenli
yol SSH tünelidir:

```bash
deploy/install-service.sh                         # bu makinede 127.0.0.1:8788
ssh -N -L 8788:127.0.0.1:8788 kullanici@masaustu  # uzak ajanın makinesinde
deploy/install-service.sh --host 0.0.0.0 --tls-cert cert.pem --tls-key key.pem   # doğrudan ağa (HTTPS)
deploy/install-service.sh --uninstall
```

Ağa açarken en az 24 karakterlik token zorunludur. Token sabit zamanlı
karşılaştırılır, 4 MB'tan büyük ya da bozuk gövdeler 400 döner. Tarayıcıdan
gelen istekler (`Origin` / çapraz site) reddedilir — bir web sayfası localhost'taki
servise komut gönderemez; token'sız çalışırken `Host` da yerel ad olmalıdır.

Komutların tamamı: `computer-use-linux --help`. Harness matrisi: [docs/HARNESSES.tr.md](docs/HARNESSES.tr.md). Ajan talimatı: [`adapters/skill/computer-use-linux.md`](adapters/skill/computer-use-linux.md).

## Mimari

```
core/computer_use_linux/
  computer_use_linux.py      tek giriş noktası (facade); eylem kapsamı, after/wait/click_text
  snapshot.py       anlık görüntü ref'leri (@sid:eN), hızlı yol + katı yeniden tanıma, fark
  trace.py          CUL_TRACE=1 adım süreleri
  lease.py          girdi kirası: makine genelinde tek fare/klavye yazarı
  platforms/        işletim sistemi katmanı (Desktop sözleşmesi, base.py)
    linux.py          KWin / Hyprland / Sway / X11 seçimi
    x11.py wlroots.py X11 (XTEST, EWMH) · Sway, Hyprland IPC
    windows.py        Win32 + SendInput + GDI; _wincon.py konsol yardımcısı
    macos.py          Quartz CGEvent + CGWindowList + Terminal/iTerm2
  kwin.py           pencereler + imleç konumu (KWin betiği → callDBus); servis için kalıcı izleyici
  portal_input.py   fare/klavye daemon'ı (RemoteDesktop + ScreenCast oturumu)
  terminals.py      masaüstündeki Konsole sekmeleri ve tmux bölmeleri
  backends/gui.py   AT-SPI ağacı (Linux), isimle bulma/tıklama
  backends/uia.py   UI Automation ağacı (Windows)
  backends/ax.py    Accessibility ağacı (macOS)
  backends/tui.py   Computer Use Linux'un kendi tmux/PTY oturumları
  agent_cursor.py   görünür ajan imleci: hareket, kare çizimi, daemon (Unix soketi / belirteçli TCP)
  xcursor.py        imleç arka ucu, Linux (X11/XWayland, click-through)
  wincursor.py      imleç arka ucu, Windows (katmanlı pencere, WS_EX_TRANSPARENT)
  maccursor.py      imleç arka ucu, macOS (ctypes objc, ignoresMouseEvents)
adapters/  cli (+ arka plan servisi) · mcp · http · skill
```

## Testler

```bash
tests/run_all.sh
```

Girdi enjeksiyonu yapan testler, `tests/sandbox.sh` ile açılan **izole** bir
masaüstünde koşar: ayrı D-Bus, sanal KWin, ayrı portal ve PipeWire. Gerçek
ekrana, fareye ve izinlere dokunmaz. İzin diyaloğunu da Computer Use Linux'un kendi
erişilebilirlik okuması onaylar.

- X11: başsız `Xvfb` içinde (`tests/x11_sandbox.sh`).
- Sway: başsız gerçek Sway içinde (`tests/sway_sandbox.sh`): Sway IPC faresi,
  wtype ile Türkçe yazı, grim, pencere eylemleri. Hyprland sahte `hyprctl` ile.
- Windows: Wine içinde gerçek Windows Python'u, ayrı prefix ve başsız ekranla
  (`tests/wine/setup.sh` bir kez, sonra `tests/wine/run.sh tests/test_windows_wine.py`):
  gerçek Notepad penceresi ve cmd.exe konsolu açılır.
- Anlık görüntü ref'leri: sahte ağaçla yol kayması, silinen/çoğalan öğe,
  uygulama indeksi kayması, otomatik bekleme ve süreçler arası girdi kirası
  (`tests/test_snapshot.py`).
- macOS: Quartz/AX çağrıları sahte kütüphaneyle sınanır (`tests/test_macos_logic.py`).
- Electron: sandbox'ta gerçek bir Electron penceresi açılır, butonu ağaçtaki
  ref'iyle tıklanır (`CUL_ELECTRON=/yol/electron`; yoksa test atlanır).
- AT-SPI hızlı yol: Xvfb içinde gerçek bir GTK uygulamasıyla yol kayması,
  kaybolan/ikiz öğe, katı kip, `after`, `wait`, `fill` (`tests/test_atspi_fast.py`).
- Hız: servis, `do`, gecikme bütçesi, tmux düzeltmeleri, ajan döngüsü (`tests/test_speed.py`).

## Sınırlar

- Linux: KDE Plasma 6 Wayland gerçek masaüstünde, X11 Xvfb içinde, Sway 1.10 ve GNOME Shell 48 başsız gerçek bileşimcilerde, Hyprland, `i3`, `niri` ve `labwc` ise sahte IPC ile test edildi. GNOME'da paket içi Shell eklentisi (`computer-use-linux setup-gnome`) yerel pencere yönetimi ve sanal kalem ile arka plan girdisi açar (kurulu değilse AT-SPI'ye düşer).
- Windows: Wine 10 üzerinde test edildi; gerçek Windows 10/11'de doğrulanmadı.
  Wine'ın UI Automation'ı denetim ağacını gezemediği için isimle tıklama
  Wine'da sınanamadı. Yönetici olarak çalışan pencerelere yalnızca yönetici
  olarak çalışan Computer Use Linux ulaşır (UIPI).
- macOS: kod yazıldı ve mantığı sahte Quartz ile test edildi, **gerçek bir
  Mac'te henüz doğrulanmadı** — önizleme sürümü.
- Konsole D-Bus yalnızca görünen ekranı verir; geçmiş satırlar için tmux gerekir.
- Electron/Chromium uygulamaları ağacı ancak `--force-renderer-accessibility`
  ile başlatılınca yayınlar; `computer-use-linux launch <program>` bayrağı ekler.
  Çalışan bir uygulamada sonradan açılamaz, uygulamanın yeniden başlatılması gerekir.
  Firefox tabanlı tarayıcılar ağacı kendiliğinden yayınlar. Oyunlar ve canvas
  uygulamaları için ekran görüntüsü + koordinat tıklaması kullanılır.
- v0.7'nin KWin kalıcı pencere izleyicisi, Wayland giriş servisindeki tek
  komutta tık + imleci geri koyma ve servis tarafında kare kırpma gerçek KDE
  masaüstünde henüz denenmedi (sahte servisle sınandı); izleyici kendini tek
  seferlik okumayla doğrular, tutmazsa eski yola döner (`CUL_KWIN_WATCH=0`
  ile kapatılır). Arka plan servisi macOS ve Windows'ta varsayılan kapalı
  (`CUL_SERVICE=1`).
- Görünür ajan imleci Linux'ta X11/XWayland ister (XWayland'siz saf Wayland'de görünmez, tıklama yine çalışır).

## Katkıda bulunma

Katkılar memnuniyetle karşılanır. Şu an en faydalı olanlar: hata düzeltmeleri, yeni masaüstü/compositor arka uçları ve Windows, macOS ile farklı Linux masaüstlerinde gerçek donanım testleri.

- Yeni misin? Bir [`good first issue`](https://github.com/m3lonxd/computer-use-linux/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22) ile başla ya da [`help wanted`](https://github.com/m3lonxd/computer-use-linux/issues?q=is%3Aissue+is%3Aopen+label%3A%22help+wanted%22) etiketlilerden birini seç.
- Bir issue'yu üstlenmeden veya PR açmadan önce lütfen **depoya yıldız ver**; dış PR'lar `star-check` ile kontrol edilir.
- Kurulum, testler ve kurallar: [CONTRIBUTING.md](CONTRIBUTING.md). Güvenlik bildirimleri: [SECURITY.md](SECURITY.md).

Computer Use Linux işine yaradıysa bir yıldız, başkalarının da onu bulmasına yardım eder.

## m3lon'un diğer projeleri

[Zen Browser Lite](https://github.com/m3lonxd/zen-browser-lite) ([site](https://zenbrowserlite.vercel.app)) · [NexGuard](https://github.com/m3lonxd/nexguard) ([site](https://nexguard.duckdns.org)) · [MAD68 HE Studio](https://github.com/m3lonxd/mad68-linux) · [Colab LLM Launcher](https://github.com/m3lonxd/colab-llm-launcher) · [YouTube](https://www.youtube.com/@m3lonxd)

MIT

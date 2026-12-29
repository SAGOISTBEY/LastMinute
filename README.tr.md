# LastMinute

[🇬🇧 English](README.md) · 🇹🇷 **Türkçe**

**Ekranında az önce harika bir şey mi oldu? Alt+Z'ye bas ve son dakikayı kaydet.**

LastMinute, Linux için bir anında tekrar (instant replay) kaydedicisidir; Wayland ve X11'de
çalışır. Ekranının son beş dakikasını bellekte tutar ve yalnızca sen istediğinde dosyaya yazar.

![Kayıt çubuğu](docs/bar.tr.png)

![Uygulama](docs/main.tr.png)

![Arka planlar](docs/themes.tr.png)

## Özellikler

- **Alt+Z** oyunun üstünde bir çubuk açar: 720p, 1080p, 2K veya 4K'yı ve klasörü seç, kaydet
- Oyun tam ekranda kalır ve klavyeyi kaybetmez; çubuk ok tuşları, Enter ve Esc ile
  kullanılır (KDE Plasma ve X11)
- Kendi kısayol tuşlarını seç; çubuğu açmadan hemen kaydeden bir tuş da ekleyebilirsin
- Çubuk, farenin bulunduğu ekranda açılır
- İsteğe bağlı gürültü engelleme klavye, fare ve fan sesini mikrofonundan temizler
  ([RNNoise](https://github.com/xiph/rnnoise) ile: Fedora ve Arch'ta `rnnoise`,
  openSUSE'de `librnnoise0` paketi)
- Yeni sürüm çıkınca haber verir ve tek tıkla kurar (kapatılabilir)
- Renkleri uyumlu altı arka plan; istersen pencerenin arkasına kendi resmini koy
- Türkçe, İngilizce, Almanca, Fransızca, İspanyolca ve İtalyanca; yeni bir dil,
  `lastminute/lang` içinde tek bir dosyadır
- Çözünürlük **kaydederken** seçilir, bellekte her zaman tam görüntü durur
- 30 saniye, 1, 2 veya 5 dakika; bu da kaydederken seçilir
- Kayıt hiç durmaz: kaydetmek onu kesmez ve belleği silmez
- 30 / 60 / 120 fps
- Bilgisayar sesi ve mikrofon; cihaz seçimi ve her biri için ayrı ses ayarı
- Kodlamayı ekran kartı yapar; bellek RAM'de durur, SSD'ni yıpratmaz

## Gerekenler

Python 3.9+, PyGObject, H.264 kodlayıcılı GStreamer ve PySide6 (dağıtımında yoksa kurulum
betiği PySide6'yı kendisi indirir).

**Fedora** ([RPM Fusion](https://rpmfusion.org) ile)
```sh
sudo dnf install python3-pyside6 python3-gobject pipewire-gstreamer layer-shell-qt \
  gstreamer1-plugins-good gstreamer1-plugins-bad-free gstreamer1-plugins-bad-freeworld \
  gstreamer1-plugins-ugly gstreamer1-plugin-libav
```
**Ubuntu 24.04, Mint 22, Pop!_OS**
```sh
sudo apt install python3-gi python3-venv python3-pip gir1.2-gst-plugins-base-1.0 \
  gstreamer1.0-plugins-good gstreamer1.0-plugins-bad gstreamer1.0-plugins-ugly \
  gstreamer1.0-libav gstreamer1.0-pipewire gstreamer1.0-pulseaudio libxcb-cursor0
```
**Debian 13**: aynısı, ayrıca
```sh
sudo apt install python3-pyside6.qtquick python3-pyside6.qtwidgets python3-pyside6.qtnetwork \
  qml6-module-qtquick-window qml6-module-qtquick-layouts
```
**Arch, CachyOS, Manjaro, EndeavourOS**
```sh
sudo pacman -S --needed pyside6 python-gobject gst-plugins-base gst-plugins-good \
  gst-plugins-bad gst-plugins-ugly gst-libav gst-plugin-pipewire layer-shell-qt
```
Arch/CachyOS üzerinde donanım H.264 kodlaması için ayrıca `gst-plugin-va` (AMD / Intel VA-API) paketini kur.
**openSUSE Tumbleweed**
```sh
sudo zypper install python3-pyside6 python3-gobject gstreamer-plugins-good gstreamer-plugins-bad \
  gstreamer-plugins-ugly gstreamer-plugins-libav gstreamer-plugin-pipewire \
  typelib-1_0-GstApp-1_0 typelib-1_0-GstVideo-1_0
```

## Kurulum

### Hızlı kurulum (tek komut)

Dağıtımın için sistem bağımlılıklarını ve LastMinute uygulamasını kullanıcın için kurar:

```sh
curl -fsSL https://raw.githubusercontent.com/SAGOISTBEY/LastMinute/main/setup.sh | bash
```

İsteğe bağlı bayraklar:

```sh
# Onay sormadan bağımlılıklarla kur
curl -fsSL https://raw.githubusercontent.com/SAGOISTBEY/LastMinute/main/setup.sh | bash -s -- --yes
# Yalnızca bağımlılıkları kontrol et (kurulum yapmaz)
curl -fsSL https://raw.githubusercontent.com/SAGOISTBEY/LastMinute/main/setup.sh | bash -s -- --check
```

### Elle kurulum (kaynaktan)

```sh
git clone https://github.com/SAGOISTBEY/LastMinute.git
cd LastMinute
./install.sh --check      # isteğe bağlı: kurmadan bağımlılıkları kontrol et
./install.sh              # yalnızca senin kullanıcın için, root gerekmez
~/.local/bin/lastminute --version
```

`~/.local/bin` dizini `PATH` içinde değilse kabuk profiline ekle veya `~/.local/bin/lastminute` ile başlat.
Sonrasında `lastminute --update` en yeni sürümü kurup uygulamayı yeniden başlatır,
`lastminute --uninstall` uygulamayı kaldırır (kliplerin ve ayarların kalır). 0.2.0'dan
geçerken bir kez daha `git pull` ve `./install.sh` çalıştır.

Arch'ta bunun yerine paket de yapabilirsin: `cd packaging/arch && makepkg -si`

Wayland'da masaüstün, hangi ekranın kaydedilebileceğini bir kez sorar.

| Komut | |
|---|---|
| `lastminute` | uygulamayı açar |
| `lastminute --toggle` | çubuğu açar veya kapatır |
| `lastminute --save` | hemen kaydeder |
| `lastminute --quit` | kaydedilen klipler bitince uygulamadan çıkar |
| `lastminute --status` | uygulamanın durumu, ör. `recording (58s buffered)`; durum çubukları için `--json` ekle |
| `lastminute --doctor` | bilgisayarını kontrol eder; hata bildirirken çıktısını ekle |
| `lastminute --update` | en yeni sürümü kurar |
| `lastminute --uninstall` | uygulamayı kaldırır |

## Nerede ne çalışır

| | Kısayol tuşu | Çubuk |
|---|---|---|
| KDE Plasma | Alt+Z, uygulamada değiştirilir | her şeyin üstünde |
| GNOME 48+ | masaüstün bir kez sorar | üstte duran normal pencere |
| GNOME 48 öncesi, Wayland | `lastminute --toggle` komutuna bir tuş ata | üstte duran normal pencere |
| Hyprland | Hyprland ayarlarında ata | her şeyin üstünde |
| Wayland'da Sway ve diğerleri | `lastminute --toggle` komutuna bir tuş ata | her şeyin üstünde |
| X11'de bütün masaüstleri | Alt+Z, uygulamada değiştirilir | her şeyin üstünde |

Şimdiye kadar test edilenler:

- Fedora 44, KDE Plasma 6.8, Wayland, AMD RX 7900 XTX: elle
- Ubuntu 24.04, Debian 13, Arch, openSUSE Tumbleweed: konteynerlerde otomatik
  (`tests/distros.sh`), X11'de ve yazılımsal kodlamayla
- Gerçek sistemlerde test edilmeyenler: GNOME, Hyprland, Sway, NVIDIA ve Intel ekran
  kartları. Geri bildirimlerini bekliyoruz.

## Bilmende fayda var

- Aynı anda tek ekran kaydedilir. 4096 pikselden geniş ekranlar küçültülür.
- Bellek, RAM'inin en fazla sekizde birini kullanır; dolarsa uzun klipler kısalır.
- Klipler, Kaydet'e bastığın anda biter ve tam seçtiğin uzunluktadır. Orijinal çözünürlükte
  bunun için bir MP4 düzenleme listesi (edit list) kullanılır: klipten önceki en fazla bir
  saniye dosyada gizli kalır ve bu listeyi dikkate almayan oynatıcılar onu gösterir. Klip
  paylaşırken bu senin için önemliyse *Genel → Gizli görüntüleri sil* ayarını aç; kaydetmek
  o zaman daha uzun sürer.
- Seçtiğin mikrofon çıkarılırsa LastMinute onsuz kaydeder ve sana haber verir. Kendiliğinden
  başka bir mikrofona geçmez (PipeWire ile).
- Bilgisayarın kayıt için çok yavaşsa uygulama bunu söyler. O zaman saniyede daha az kare seç.
- Desteklenen bir ekran kartı yoksa kodlamayı işlemci yapar, bu daha fazla güç harcar.
- Her şey bilgisayarında kalır. İnternet yalnızca güncellemeler için kullanılır: uygulama
  günde iki kez GitHub'a en yeni sürümü sorar. *Hakkında → Güncellemeler* altından kapatabilirsin.

## Nasıl çalışır

`portal.py` masaüstünden ekranı ister, `engine.py` görüntüyü GStreamer ile kodlayıp bellekte
döndürür ve MP4 dosyalarını yazar, `hotkey.py` kısayol tuşlarını kaydeder, `app.py` ve `ui/`
arayüzdür. `./run.py` uygulamayı kurmadan başlatır (PySide6'nın yerel venv'e kurulduğu
Ubuntu 24.04 gibi dağıtımlarda `~/.local/share/lastminute-app/venv/bin/python3 run.py` kullan).

```sh
python3 tests/test_ui.py                          # bütün sekmeleri Türkçe açar (i ve İ özeldir)
python3 tests/test_engine.py                      # kayıt ve kaydetme (ffmpeg gerekir)
python3 tests/test_saving.py                      # yavaş kodlayıcı, temiz kesim, çıkarılan mikrofon
dbus-run-session python3 tests/test_cli.py        # kurulum, güncelleme, komutlar, kaldırma
for t in bugs mp4 engine_advanced pointer denoise; do python3 tests/test_$t.py; done   # küçük, hızlı testler
dbus-run-session python3 tests/test_portal.py     # ekran izni ve kısayol
python3 tests/kwin_test.py                        # tam ekran oyun odağı kaybetmez (KDE, görünmez)
tests/distros.sh                                  # konteynerlerde X11, arayüz, portal ve motor testleri (podman)
```

Not: `tests/distros.sh`, konteynerlerde `tests/x11_test.sh` akışını çalıştırır; KDE'ye özel `tests/kwin_test.py` testini kapsamaz. Test çalıştırma, yeni dil ekleme ve PR rehberi için [CONTRIBUTING.md](CONTRIBUTING.md) dosyasına bak.

## Lisans

[MIT](LICENSE) © 2026 SAGOIST

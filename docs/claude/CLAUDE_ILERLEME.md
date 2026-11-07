# Claude ilerleme — SDM

## 1.1.0 — Genel sitelerden video indirme (başladı 7 Kasım 2026)

Dal: `claude/1.1.0-genel-site` (taban `origin/main` = v1.0.2 `10100ed`), klasör `SDM-1.0.0-claude`.
Sözleşme + GPT görevi: `docs/gpt/1.1.0-genel-site.md`.

### Kararlar
- [x] Sürüm 1.1.0 (kullanıcı).
- [x] `<all_urls>` + `webRequest` izni (kullanıcı).
- [x] Çerez okunmaz; yalnız Referer/Origin (kullanıcı).
- [x] Simge görünümü değişmez; tasarım sonra (kullanıcı).
- [x] İş bölümü: Claude eklenti, GPT Python (kullanıcı "bölüşün").
- [x] Model/çaba: kullanıcı "başlayabilirsin" dedi (7 Kasım 2026).
- [x] Teknik: medya `storage.session`'da (uyuyan service worker kaybetmesin); Referer = akışı yükleyen frame;
  segment (.ts/.m4s, video/mp2t) ve boyutu bilinen <1 MB dosya elenir; boyutu bilinmeyen dosya tutulur.

### Claude işleri (`extension/`) — bitti, commit yok
- [x] manifest: `webRequest`, `<all_urls>`, `all_frames`
- [x] background.js: medya yakalayıcı, `stream-state`/`stream-formats`/`stream-download`, sekme/gezinme temizliği, sağ tık yalnız tıklanan frame
- [x] content.js: iframe engeli kalktı; bilinmeyen sitede akış akışı; `<video>` yoksa en büyük iframe/köşe
- [x] `test_extension_stream.cjs` geçti. Gerileme: extension, scan, music, refresh, capture geçti.
  `test_extension_live.cjs` temiz 1.0.2'de de düşüyor (gerçek YouTube/yt-dlp, eski SDM/.venv) — bu işten değil.
- Test ortamı: bu klasörde node_modules/.venv yok; `NODE_PATH=SDM/node_modules`, `SDM_TEST_PYTHON=SDM/.venv/...`.

### GPT işleri (Python) — bkz. sözleşme
- [ ] `/stream-formats`, `/stream-download`, SSRF koruması, Referer/Origin, testler

### 2.0.0 Claude — C1 (dal `claude/2.0.0-extension`, klasör `SDM-2.0.0-ext`, commit YOK)
- [ ] C1 yazıldı: `onDeterminingFilename` yakalama (suggest her yolda), `onCreated` yedek, Alt+tık atlama
  (content.js mousedown → background `bypass`, 10 sn). 5/6 eklenti testi geçiyor; `test_capture.cjs` düşüyor:
  Playwright `launchPersistentContext` indirmeyi kendisi yönetiyor (GUID adla tamamlanıyor, olay çağrılmıyor);
  `acceptDownloads:false` da geçmedi; kendi başlatılan Chromium + `connectOverCDP` denemesinde eklenti yüklenmedi
  (`chrome.downloads` undefined). Doğrulanmadan commit yok. Sıradaki: gerçek Chrome'da elle deneme ya da test
  başlatma yolunun çözülmesi. Debug yardımcı: `build/make_cdp_test.cjs`.
  **Kullanıcı gerçek Chrome'da elle denedi (7 Kas): SDM açık + tık → SDM indiriyor; Alt+tık → tarayıcı; SDM kapalı → tarayıcı. ✔**
  Kalan: `test_capture.cjs` Verify'da düşer → PR'dan önce test başlatma yolu çözülmeli (kontrol gevşetilmez).
- [ ] F1 PySide6 (dal `claude/2.0.0-ui`, klasör `SDM-2.0.0-ui`, pushed `6bb7866`): PySide6 6.12.0 SDM/.venv'e kuruldu
  (kullanıcı "başla"). `ui/theme.py`, `ui/motion.py`, `ui/widgets.py` (şerit oklu ChevronBar, Ring, WeekBars, Rail,
  ikonlar), `ui/main_window.py` (3b: üst çubuk, 5 KPI, kuyruk tablosu, sağ panel). `test_ui_qt_main.py` koyu/açık geçiyor.
  Kalan ana pencere: satır eylemleri, sekme süzme, siteler/türler kartları, Ayarlar ikonu; sonra 16 ekran.
  Durum (7 Kas): ana pencere, E1 Ayarlar, E2 Ayrıntı, E3 İstatistik, E4 Ekle, E5 Müzik, E6 Tarayıcı, E7 Tamamlandı kodlandı
  + E8 HUD, E9 Güncelleme, E10 Tepsi (son `5c7a2d2`); karşılaştırma çiftleri artifact "Karşılaştırma" sayfasında. Kullanıcı 3'er ekran ister, her seferde durmadan.
  - [x] E7 yeniden tasarım (A kodlandı, `ui/done_window.py`; tarama motoru bağlantısı giriş PR'ında): kullanıcı "aşırı sade, virüs tarama yok" dedi. Artifact `Tamam2.dc.html`: kullanıcı **A · Teslim fişi**ni onayladı (7 Kas);
    B kullanılmayacak. İçermesi gereken: Kaspersky "Virüs tara" (bugünkü `completion_dialog.py` +
    `antivirus.scan_file`; yalnız kullanıcı başlatır; sonuçlar temiz/tehdit/doğrulanamadı), "Bir daha gösterme"
    (`settings['completion_popup']`), Oynat/Aç, Klasörde göster. Üstüne gelince/tarama sürerken otomatik kapanma durur.
    Onaydan sonra `ui/done_window.py` yeniden yazılır.
- Karar (kullanıcı, 7 Kas): eski temalar (Atlas/Odak/Pano/Yörünge) + Tkinter görünüm kodu kaldırılacak — yeni arayüz
  giriş noktası olunca aynı PR'da. `requirements` güncellemesi (PySide6) de o PR'da.
- Kararsız test: `test_browser_bridge` stream_security_envelope 10053 (GPT'ye iletildi, A8/A5 sırasında).

### 1.1.0 YAYINLANDI (7 Kas)
- [x] PR #36 → main `b743dec` (PR #35 kapatıldı). Build/release run 42391497842 başarılı.
- [x] Public: https://github.com/EmreGUNDOGAN/SDM-Updates/releases/tag/v1.1.0 — setup + SHA; hesapsız indirme SHA
  `37f9eb55…eccf4f` eşleşti; `latest` = v1.1.0. Kurulumu kullanıcı dener. 1.0.2→1.1.0 güncelleme seçimi henüz denenmedi.
- Çalıştırıcı: `powershell -NoProfile -ExecutionPolicy Bypass -File C:\actions-runner\start-sdm-runner.ps1` (run.cmd doğrudan değil).

### Durum (7 Kas, devir notu — eski)
- [x] GPT Python tarafı: PR #35 (`codex/1.1.0-genel-site`, commit 3441109). Verify run 42378039846 — son bakışta **kuyrukta**.
  Sınır (GPT): yeni güvenli yolda canlı yayın ve bölüm kesme yok → kullanıcıya soruldu, cevap yok.
- [x] Claude eklenti + belgeler commit `cbfe6fb`, `origin/claude/1.1.0-genel-site`'a push edildi (kullanıcı onayıyla). PR yok.
- [x] GPT'ye "2.0.0'a başlama, yalnız oku" düzeltmesi kullanıcı tarafından gönderildi.
- [ ] Verify sonucu → geçerse birleştirme dalı (PR #35 + bu dal), aşağıdaki adımlar. Başarısızsa hata incelenir.
- Git kimliği bu klasörde yok: commit `-c user.name/-c user.email` ile, `../SDM` son commit yazarından.
- Hız ölçüm betikleri yalnız eski oturum scratchpad'indeydi (`bench/`); kaybolmuş olabilir → `SONRAKI_SURUM_IS_TANIMLARI.md` "Ölçüm düzeneği"ne göre yeniden yazılır.
- Bekleyen kullanıcı onayları: adil ölçüm (Prism portable + 6–8 GB), canlı yayın/bölüm kesme sınırı, `.claude/settings.local.json` elle düzeltme.

### Sıradaki adım
GPT teslimi → birleştirme dalı: sürüm 1.1.0 (`app_version.py`, `extension/manifest.json`, `package.json`),
SOURCE-MANIFEST, uçtan uca deneme (eklenti → gerçek `/stream-*` → yerel HLS), PR. Commit/push kullanıcı isteyince.

## 2.0.0 — planlama (7 Kasım 2026; sürüm no kullanıcı onaylı)

- [x] Yeni tema "Kargo Terminali": 17 ekran onaylı. Tuval: https://claude.ai/artifact/TzKcRozycVq6KoKStJTMCY
- [x] Rakip incelemesi: Prism (MIT, Rust), Mister DM (GPL-3.0 → yalnız fikir, kod/dosya alınmaz),
  AB DM (Apache-2.0, Kotlin, 19k yıldız). Kullanıcı "ekleyebiliriz/ekleyelim" denen her şeyi onayladı (7 Kas).

### Onaylı iş listesi (hepsi açık; kodlama sürüm no + model/ağırlık onayından sonra)
**Her işin ayrıntısı (neden / nerede / nasıl / bitti sayılır / dikkat): `SONRAKI_SURUM_IS_TANIMLARI.md`.**

**İndirme motoru (yeniden yazım)**
- [ ] Sürdürmede doğrulama: `If-Range` + ETag/Last-Modified; değişirse dur, kullanıcıya sor
- [ ] Sürdürmede örtüşen baytları karşılaştırma (değişen dosyayı yakalar)
- [ ] Doğrudan son dosyaya yazma (sparse), `.part.N` + birleştirme kalkar
- [ ] Dinamik bölme (boşalan bağlantı en büyük kalan parçanın yarısını alır; en küçük parça ~512 KiB)
- [ ] Site başına bağlantı sınırını öğrenme (429/503/ret → azalt, hatırla)
- [ ] Yavaş bağlantıyı atıp yeniden açma
- [ ] Adres yarışı (RFC 8305, çok IP'li sunucu)
- [ ] Yeniden deneme sayacı ilerleme oldukça sıfırlanır (bugünkü "3 deneme" hatası)
- [ ] Çökmeye dayanıklı kayıt (önce fsync, sonra ilerleme) — önce bugünkü durum kontrol edilecek
- [ ] Sunucunun bildirdiği hash ile doğrulama (`Digest`, `Content-MD5`, `x-goog-hash`)
- [ ] "Web sayfası indi" tespiti (dosya yerine HTML → hata)
- [ ] Google Drive bağlantıları (virüs uyarısı sayfası, Docs/Sheets/Slides dışa aktarım)
- [ ] Çerez: yalnız tarayıcının o istekte gönderdiği `Cookie` başlığı; diske/loga yazılmaz

**Video / müzik**
- [ ] yt-dlp ayrı exe + SHA-256 doğrulamalı otomatik güncelleme + deno
- [ ] Akış videoları: X / Instagram / Reddit / LinkedIn'de üzerine gelinen gönderi (bakım yükü kabul)
- [ ] SponsorBlock ve bölümleri dosyaya gömme

**Eklenti**
- [ ] Yakalamayı `onDeterminingFilename`'e taşıma + Alt ile atlama
- [ ] Sürüklenebilir video düğmesi (yeri hatırlanır)

**Yeni özellikler**
- [ ] Torrent (libtorrent): seed YOK; güvenlik duvarı kuralı kurulumda yalnız SDM.exe; port 49152–65535 rastgele,
  bir kez seçilip saklanır; UPnP kapalı; telif uyarısı tek satır
- [ ] Site tarayıcı — sınırlı: derinlik ≤2, aynı alan adı, saniyede istek sınırı, tür/boyut süzgeci
- [ ] Bitince arşivi açma (ZIP; RAR/7z için kurulu 7-Zip), çok parçalı arşiv, ayrı klasöre açma
- [ ] curl komutuyla indirme ("Copy as cURL" yapıştır)
- [ ] Aynı dosya kontrolü (aynı klasör + ad uyarısı) — önce SDM'de var mı bakılacak
- [ ] İsteğe bağlı: sunucunun Last-Modified tarihini dosyaya yazma

**Kuyruk / düzen**
- [ ] Kuyruğa özel hız sınırı
- [ ] Kuyruk bitince eylem: kapat / uyut / kilitle
- [ ] Yalnız bilgisayar başındayken hız sınırı (boşta sınır kalkar)
- [ ] Kategoriye göre kaydetme klasörü — önce SDM'de var mı bakılacak
- [ ] Windows Defender ile tarama (Kaspersky'ye ek)

**Arayüz ve ses**
- [ ] Kargo Terminali temasının kodlanması (17 ekran) + Geçmiş sol menüye eklenir
- [ ] Prism tamamlanma sesleri (MIT notu `UPSTREAM-NOTICES.md`'ye)

**Eklenmeyecekler (karar):** dil paketleri, FTP, Hugging Face, proxy/NTLM, ayna sunucular, HTTP/2, ZIP önizleme,
dönüştürme araçları, Firefox, uzaktan kontrol, debrid, ağ kartı/VPN kill switch, komut satırı/IDM anahtarları,
Android. (MCP sunucusu ve gallery-dl seçilmedi; kullanıcı isterse.)

### Ölçüm ve kararlar
- [x] SDM yerel ölçüm (oturum scratchpad `bench/`): kısıtlı 31,6 MiB/s @8 · 62,1 @16; sınırsız 970; 4-bağlantı 8,1;
  kopan bağlantı @8 BAŞARISIZ, @16 40,7.
- [x] Gerçek hat (OVH 1 GiB): curl 252 Mbps; SDM 8 ve 16 bağlantı BAŞARISIZ (bağlantı zaman aşımı, sunucu
  engeli olası) → motor işinin gerekçesi.
- [ ] Adil ölçüm: SDM vs Prism portable, aynı sunucular (OVH, çok bağlantılı, TR ayna, yerel 4 senaryo).
  Hedef: her senaryoda Prism'in en fazla %5 gerisi. Kullanıcı onayı bekliyor (portable + 6–8 GB).
- [ ] Motor yeniden yazımı sonrası aynı ölçüm; geride kalırsa yalnız motor Rust (ayrı exe) düşünülür.
- [x] Arayüz teknolojisi: **PySide6** (kullanıcı, 7 Kas).
- [x] Sürüm 2.0.0. İş bölümü onaylı (7 Kas): GPT = A1–A12, B1, B3, D, E, F2; Claude = F1 (PySide6), C, A13, B2,
  ölçüm, inceleme. Önce biten karşı tarafın başlanmamış işini alabilir. GPT görevi: `docs/gpt/2.0.0-gorev.md`.
- [ ] Claude ilk iş: `engine_contract.py` taslağı (1.1.0 birleşince).
- [x] Model Opus / yüksek: kullanıcı "başla" (7 Kas).
- [ ] Ölçüm düzeneği: klasör `SDM-2.0.0-claude`, dal `claude/2.0.0-bench` (origin/main'den), `tools/bench/server.py` +
  `run_sdm.py` yazıldı ve çalıştı. 1.0.2 temel (@8, ısınma + 3 tekrar ortancası, SHA): throttle 31,6 MiB/s · free 783 ·
  limit4 8,1 · drop **1/3 başarısız** (41,7) · bellek ~40 MiB. Sıradaki: Prism çalıştırıcısı (kullanıcı onayı), commit, PR.
- [x] GPT ikinci soru notu cevaplandı: `docs/gpt/2.0.0-claude-cevaplari-2.md` — B1 ayrı exe yerine süreç içi
  zipimport güncelleme (vekil tasarımı geri çekildi), A5 bütçe köken başına ortak. Commit/push bekliyor.

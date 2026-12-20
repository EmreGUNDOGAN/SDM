# Claude ilerleme — SDM

## ▶ 2.0.11 — Koyu tema şeffaflık sızıntısı ve İndirme Ekle taşma düzeltmesi (28 Kas; dal `claude/2.0.11`, klasör `SDM-2.0.6`, taban main 13696b0)
- [x] Kök neden düzeltildi (`ui/theme.py`): `sheen` ve `pop_bg` içindeki `rgba(255,255,255,0.048/0.06)` durakları QSS `qlineargradient`'te %94–95 şeffaflık üretip tüm 9 koyu yüzeyde (`#modal`, `#drawer`, `#doneWin`, `#toast`, `#bulkBar`, `#savebar`, `tile`, `#table`, `#scanCard`) arka planı sızdırıyordu → %100 opak önceden harmanlanmış `#1E2321` / `#282F2D` ile değiştirildi.
- [x] `İndirme ekle` taşma düzeltmesi (`ui/add_dialog.py`): orta alan ince modern kaydırma çubuklu `QScrollArea` içine alındı, başlık + alt düğmeler kısa pencerelerde bile asla kesilmiyor.
- [x] Regresyon testi (`test_ui_qt_shell.py`), `widget.grab()` görsel doğrulama, `SOURCE-MANIFEST.sha256` güncelleme.
- [ ] Kullanıcı commit / push / PR → GitHub Verify → birleştirme + yayın (`v2.0.11` + `sdm-v2.0.11`).

## ▶ 2.0.10 — Birleştirilmiş tam sürüm (28 Kas; dal `claude/2.0.10`, klasör `SDM-2.0.6`, taban main d5e9aec)
Kullanıcı kararı ("direkt tasarımlar da bu versionda olsun"): Tüm onaylı **Seçenek A (Modernize Kargo Terminali)** tasarımları + tüm onaylı yeni özellikler (`1–3, A–R`, Gerçek Müzik Stüdyosu dahil; Kara kutu genişletmesi hariç) doğrudan `2.0.10` sürümüne kodlandı. Ayrıntı: [2.1.0_IS_TANIMLARI.md](2.1.0_IS_TANIMLARI.md) ve [2.0.10_IS_TANIMLARI.md](2.0.10_IS_TANIMLARI.md).
- [x] Tasarım yenileme (Seçenek A — Modernize Kargo Terminali; HUD + 7 ana sayfa + 17 açılır pencere + eklenti popup'ı onaylandı ve kodlandı):
  - [x] Masaüstü Mini HUD (`sdm_hud_tasarim_onizleme.html` → `ui/hud.py`, `ui/theme.py`, `ui/app_shell.py`) — dosya adı, çift tık + `Aç` düğmesi, modern obsiyen yüzey.
  - [x] Kuyruk & Torrent & Ayrıntı paneli (`sdm_kuyruk_tasarim_onizleme.html` → `ui/queue_page.py`, `ui/detail_drawer.py`, `ui/widgets.py`, `ui/row_menu.py`, `ui/engine_link.py`, `ui/row_link.py`) — `Hatalıları yeniden dene`, Torrent sol menü rozeti, uyku koruması etiketi, parça ilerlemesi, hızlı hız sınırı/klasör/bağlantı yenileme.
  - [x] Ekle, Oynatma Listesi, Çoklu Bağlantı, Sayfa Tarayıcı (`ui/add_dialog.py`, `ui/playlist_dialog.py`, `ui/multi_dialog.py`, `ui/scan_page.py`, `ui/scan_link.py`, `video_downloader.py`, `media_adapter.py`, `engine_contract.py`) — ad düzenleme (`A`), canlı kesim süresi + kuyruk (`G`), YouTube oynatma listesi (`2`), otomatik altyazı yedeği + ayrı `.srt` (`3`), ortak kalite+klasör (`H`), arka plan SSRF-güvenli HEAD boyut sorgusu (`O`), medya `ChangeUrl` (`I`), EMA boyut/süre yumuşatma (`C`).
  - [x] Geçmiş, İstatistik ve Ayarlar (`database.py`, `ui/history_page.py`, `ui/page_data.py`, `ui/settings_page.py`, `ui/page_link.py`) — toplu seçim çubuğu + kayıp dosyaları temizle (`N`), gerçek ortalama/tepe hız kaydı + istatistikleri (`E`), uyku engeli (`J`), varsayılan video kalitesi + torrent gönderme sınırı (`F`), ayrı `.srt` (`3`), tarayıcı tek tık sessiz başlat (`1`), İstatistik CSV + Geçmiş Dosyayı bul/Yeniden indir (`R`).
  - [x] Gerçek Müzik İndirme Stüdyosu (`ui/music_page.py`, `ui/music_link.py`, `test_music_studio.py`) — URL getir, parça seçimi, MP3/M4A/OPUS, klasör düzeni, dinamik ID3, kapak gömme + ses eşitleme, DRM reddi (`Q`).
  - [x] Arşiv & Teslim penceresi + Tarayıcı Eklentisi (`archive_tools.py`, `ui/done_window.py`, `browser_bridge.py`, `extension/popup.html`, `extension/popup.js`, `extension/background.js`, `extension/content.js`) — şifreli arşiv uyarısı + `Çıkarılan klasörü aç` (`P`), `/status` + `/open` + modern popup (`M`), çoklu akış kaynak seçici (`B`), `more` bayrağı ile tek tık sessiz başlat (`1`).
- [x] 2.0.10 temel video kurtarma ve odak düzeltmeleri (parça koruma, 30/60/120 sn otomatik deneme, Retry-After, gerçek log sebebi, altyazı adı koruması, eklenti odak çalma düzeltmesi, akış kalite/ses tercihi, güncelleme sonrası görünür açılış).
- [x] Yerel doğrulama: `test_subtitles`, `test_stats`, `test_stats_archive`, `test_file_association`, `test_video_access`, `test_archive_completion`, `test_ui_qt_hud_limits_key`, `test_music_studio`, `test_ui_qt_add.py`, `test_ui_qt_rows`, `test_ui_qt_pages`, `node --check extension/*.js`, `tools/check_source.py` + `SOURCE-MANIFEST.sha256` güncel.
- [ ] Kullanıcı commit / push / PR → GitHub Verify → birleştirme + yayın.

## ▶ 2.0.9 (26 Kas; dal `claude/2.0.9`, klasör `SDM-2.0.6`, taban main a10f3e1) — kullanıcı: "düzelt ve yayınla"
Ayrıntı: [2.0.9_IS_TANIMLARI.md](2.0.9_IS_TANIMLARI.md). Cloudflare 403 (UA + TLS selamı), ayrı ses kanalı, yeniden indirme adı.
- [x] Kod + testler: gerçek dizipal listesi SDM oturumundan 200, seçim 1080p+Türkçe ses, ilk parçalar 200. test_browser_bridge/download_tools/subtitles/video_access 63 OK; qt_rows OK; qt_shell yalnız libtorrent 2.
- [x] Yerel tam indirme (kullanıcı isteği, GitHub'dan önce): 429 bulundu → yeniden deneme + bekleme, köken sınırı yarıya iner, tek bağlantı kilitlenmesi (iş 4-5). Gerçek bölüm 2 bağlantıda tam indi: h264 + aac 41:20 (scratchpad `test-ok/`). 138 motor testi OK, qt_rows OK.
- [x] 8 bağlantılı gerçek indirme: 1. deneme köken sınırını 8→1 öğrenip kaydetti ama site uzun süre 429 verdi, bir parça 10 denemede düştü (%17). 2. deneme (öğrenilmiş sınırla, "Yeniden dene" gibi) 38 adet 429'u bekleyip aşarak tam indi: h264 + aac 41:20 → tek bağlantı kilitlenmesi de gerçekte çözüldü. Bilinen fark: böyle bir sitede ilk indirme yarıda kalabilir.
- [x] 26 Kas SDM 2.0.9 YAYINLANDI: PR #78 (commit 491040f + 5d68f3c), Verify 45749883593 testler geçti (yalnız upload-artifact kota), birleşme d5e9aec, release run 45750876948 yeşil. Setup 141239680 bayt, SHA-256 b644b849…9789. Gizli stenwick-surumler `sdm-v2.0.9` (Latest değil, vault-v1.4.0 kaldı), yeniden indirilip SHA eşleşti. VS Code klasörü ff. Not: release.yml yalnız SDM deposuna v2.0.9 koyar; stenwick-surumler sürümünü Claude `gh release create --latest=false` ile açar.
- [x] (eski adım) Manifest → commit → push/PR (kullanıcı komutu) → Verify → birleştirme + release.yml → gizli `sdm-v2.0.9` (Latest değil). dizipal altyazısını kullanıcı sonra deneyecek.

## ▶ 2.0.8 (26 Kas; dal `claude/2.0.8`, klasör `SDM-2.0.6`, taban main 9727430) — kapsam: altyazı (oynatıcı dosyaları) + iki düğme
Ayrıntı: [2.0.8_IS_TANIMLARI.md](2.0.8_IS_TANIMLARI.md). Kullanıcı site adresini verdi; dublaj seçimi kapsam dışı.
- [x] Kod + testler: test_subtitles 4, test_browser_bridge (yeni gerçek test dahil) OK, media_adapter/transfer (yalnız ffmpeg yok 1), qt_shell (yalnız libtorrent 2), rows OK, eklenti stream/refresh/extension OK. Sürüm 2.0.8, RELEASE-NOTES-2.0.8.md.
- [x] 26 Kas SDM 2.0.8 YAYINLANDI: PR #77 birleşti, release run 45719621821 yeşil. Setup 141228443 bayt, SHA-256 eb501507…bbbe. Gizli stenwick-surumler `sdm-v2.0.8` (Latest değil, vault-v1.4.0 kaldı), yeniden indirilip SHA eşleşti. VS Code klasörü ff. Gerçek sitede deneme kullanıcıda.
  - Commit 5d45a6d, PR #77. Verify 45717154315 deneme 1: windows-ui testleri geçti (yalnız upload kota); engine-and-browser 361 testte 6 FAIL, hepsi test_torrent_adapter setUp "Native torrent fixture did not reach expected state" (seed hazır olmadı; torrent koduna dokunulmadı, bilinen oynaklık). `gh run rerun --failed` → deneme 2: bütün test adımları geçti (torrent dahil → oynaklık doğrulandı), yalnız iki işte upload-artifact kota. 2.0.7'deki gibi bu farkla devam; birleştirme + release komutu kullanıcıya verildi.

## ▶ 2.0.7 (26 Kas; dal `claude/2.0.7`, klasör `SDM-2.0.6`, taban main e3f04f1) — kullanıcı: madde 2+3, "test et ve yayınla, hızlı"
Sürüm numarası 2.0.7 önerildi, kullanıcı itiraz etmedi. Madde 1 (indirme sırasında boyut oynaması) bu sürümde YOK.
Ayrıntı: [2.0.7_IS_TANIMLARI.md](2.0.7_IS_TANIMLARI.md).
- [x] Taslak `docs/tasarim/taslak-2.0.7.html` (https://claude.ai/artifact/5KbY5Vx2eRDtSi7QysBmXK) — 26 Kas kullanıcı "çok sevdim" + ek iş: akış videosu "master [master]" adı → sayfa başlığı.
- [x] Kod + testler (26 Kas): altyazı, ad, eklenti alarmı; sürüm 2.0.7; RELEASE-NOTES-2.0.7.md; test_subtitles verify/release listelerinde.
  Yerel: test_subtitles 3 OK, RealStreamTests 9 OK, motor/köprü 114 (yalnız ffmpeg yok hataları 4, önceden de), test_ui_qt_shell (yalnız libtorrent 2), add/detail/rows/engine OK, eklenti testleri 6/6 OK. Gerçek ffmpeg (kurulu SDM'in tools'u, salt okunur) ile HLS+tr VTT → `subtitle mov_text tur`, ad doğru.
  Sekme 1: tarayıcı menüsünde kalitelerin üstünde Altyazı satırı (Altyazısız / diller; Türkçe varsa varsayılan), gömülü (MKV soft sub).
  Sekme 2: altyazı yoksa tek satır not. Sekme 3: `ui/add_dialog.py` `sub_switch` bugün işlevsiz (`subtitles` hiçbir yerde okunmuyor; `video_downloader` `writesubtitles: False`) → çalışır + metin. Sekme 4: eklenti yeni sürümü yalnız `onStartup`'ta fark ediyor (`background.js` ~185) → periyodik/bağlanınca kontrol.
- [x] Commit afa49a5, PR #76. Verify 45707817089 (runner'ı ben başlattım): windows-ui + engine-and-browser bütün test adımları başarılı (26 adım), yalnız upload-artifact "Artifact storage quota has been hit"; dialog-and-browser-previews windows-ui'ye bağlı olduğu için atlandı. Hiçbir repoda canlı artifact yok (API 0) → kota sayacı bayat (24 Kas'taki gibi). Kullanıcıya soruldu: 2.0.6'daki gibi bu farkla devam mı. 26 Kas kullanıcı: "kurulum dosyası ve yayına geçelim" → fark kabul. PR birleştirme izni sistemce reddedildi → komut kullanıcıya verildi (merge + release.yml publish=true). Kullanıcı çalıştırdı: release run 45709458905. Sırada: gizli `stenwick-surumler` `sdm-v2.0.7` (Latest DEĞİL, vault-v1.4.0 Latest kalır) setup + .sha256 + not; SDM-Updates'e YOK (2.0.6 son geçişti).
- [x] 26 Kas SDM 2.0.7 YAYINLANDI: PR #76 birleşti (9727430), release run 45709458905 yeşil (checks + windows). Setup 141219968 bayt, SHA-256 d4b2fdb4…8cef. Gizli stenwick-surumler `sdm-v2.0.7` (Latest değil, vault-v1.4.0 Latest kaldı); yeniden indirilip SHA eşleşti. SDM-Updates'e konmadı. VS Code klasörü origin/main'e ff. Kurulumu kullanıcı dener.
- [x] 26 Kas kullanıcı "sil": SDM-Updates `v2.0.7` sürümü ve etiketi silindi; latest v2.0.6 kaldı. Yerel deneme videosu (scratchpad) silindi.
- [x] (kapandı) GEÇİCİ (26 Kas kullanıcı isteği, kız arkadaşı ilk kurulum): açık SDM-Updates `v2.0.7` (Latest DEĞİL; latest v2.0.6 kaldı), setup + .sha256; hesapsız indirildi, SHA eşleşti. Kullanıcı "sil" deyince: `gh release delete v2.0.7 -R EmreGUNDOGAN/SDM-Updates --cleanup-tag --yes`.

## ▶ 2.0.6 (22 Kas; dal `claude/2.0.6`, klasör `SDM-2.0.6`, taban main 229dda7) — kullanıcı: sürüm 2.0.6, iş ağırlığı orta, 10 iş onaylı
Ayrıntı: [2.0.6_IS_TANIMLARI.md](2.0.6_IS_TANIMLARI.md). Sıradaki adım: tam UI kontrolü sonucu → manifest → commit/PR → Verify (kullanıcıya link, dur) → birleşme → `release.yml` publish=true → gizli `stenwick-surumler` `sdm-v2.0.6` (Latest değil) + açık `SDM-Updates` v2.0.6 (son kez) — yerel `gh` ile, setup + .sha256 + not.
- [x] Taslak `docs/tasarim/taslak-2.0.6.html` (https://claude.ai/artifact/SMHwgw1SUNgfVQvNoXgxDY) — 22 Kas kullanıcı onayladı (v4). Sekme 4 = programın gerçek `grab()` görüntüleri (`docs/tasarim/2.0.6/`).
- [x] 1+2+10 Teslim penceresi: `ui/widgets.PopupFrame` (saydam pencere + kendi çizdiği 16 px kart; Kara kutu ve kuyruk sonu penceresi de kullanır), halka kalktı (`close_btn` düz `icon_button`), `SECS=120`, alt kenarda dolan 3 px çizgi (`DoneWindow.paintEvent`), `left` artık pencerede; `done_auto_close` ayarı (varsayılan açık).
- [x] 3 HUD: `Hud.place/set_live/anchor` (köşeye yapışık büyür, sürüklenen nokta en yakın köşeye bağlanır), `app_shell.place_hud` + `_tick` → `set_live`, `_hud_moved` `hud_corner=''`; Ayarlar `CornerPicker` (Görünüm); `settings_saved` köşe değişince `hud_position=[]`.
- [x] 4 `database.stats_archive` + `delete_download` arşive kopyalar (yalnız site, klasör yok); `page_link.stats_rows` (İstatistik + kuyruk yan paneli).
- [x] 5 `ui/limits.py` (PRESETS, LimitChoice, LimitPopup, ask_custom); üst çubuk, Ayarlar, tepsi, satır menüsü, Kuyruklar; `settings_values` artık tam değer (4,8 → 4,8).
- [x] 6 `updater.py` anahtarla `PRIVATE_API` + `sdm-v` seçimi, `key_days`, `KEY_FILE=update-key.bin` (eski `github-update-token.bin` okunmaz); `update_link` anahtar + `key_checked`; Ayarlar › Güncelleme anahtar satırı. Not: indirme/kurulum mevcut onaylı güncelleme penceresiyle (taslaktaki kart içi ilerleme yerine) — kullanıcıya söylendi.
- [x] 7 İndir düğmesi: `go.setFixedHeight(36)` (gerçek çizim yüksekliği) + kutu iç boşluğu 2 → üst/alt/sağ 3 px ölçüldü.
- [x] 8 `sounds.play_sound(name, preview=True)`; Ayarlar ses segmentinde tıklayınca çalar.
- [x] 9 `row_link.RISKY` + `auto_scan` (varsayılan açık) → `DoneWindow.start_scan()`.
- [x] Sürüm 2.0.6 (app_version, eklenti, package*, RELEASE-NOTES-2.0.6.md); yeni testler `test_update_private`, `test_stats_archive`, `test_speed_limits` (verify/release listelerinde), `test_ui_qt_hud_limits_key`; `test_ui_qt_rows` yeni senaryo.
- [x] Birim paketi 22 Kas: 404 test, yalnız ffmpeg/libtorrent/yerel ağ medya hataları (önceden de vardı); ilgili 3 hata düzeltildi (test beklentileri: anahtar dosyası adı, anahtar yalnız gizli depoya, 4,8 tam değer).
- [x] UI kontrolleri 22 Kas (ayrı geçici profiller): hepsi geçti; yalnız libtorrent/ffmpeg eksikliği hataları (shell torrent 2, tools, torrent, section_live — önceden de). Düzeltilen: shell HUD testi (indirme yokken gizli), `package_smoke` (HUD'u zorla göster), update testi sahtesi (token + notes). `test_source_desktop` geçti. Manifest 437 dosya, check_source ve gizli bilgi taraması temiz.
- [ ] Commit + PR + Verify — 22 Kas kullanıcı "kodla ve yayınla" dedi
  - PR #75. Verify 45048728709 (1487272): engine-and-browser "Prepare SHA-pinned media tools" düştü — gyan.dev `ffmpeg-release-essentials.zip` 20 Kas'ta 9.1 oldu, sabit SHA eşleşmedi (kod hatası değil). Düzeltme 23e996c: aynı dosya (9.0.2, aynı SHA) `GyanD/codexffmpeg` sürüm adresinden. Yeni Verify 45051097196: engine-and-browser testleri geçti (357 OK + tarayıcı testleri OK), yalnız son adım upload-artifact "Artifact storage quota has been hit" ile düştü (hesap depolama kotası; Scout'ta 228 MB canlı artifact, kota 6-12 saatte yeniden hesaplanır). windows-ui kuyrukta. Kullanıcı kararı bekleniyor.
  - 23 Kas: runner açıldı; windows-ui testleri de geçti, yine yalnız upload-artifact kota hatası. Kullanıcı onayıyla Scout'un 179 canlı artifact'ı (~413 MB) silindi. Sıradaki: kota yeniden hesaplanınca (6-12 sa) `gh run rerun 45051097196 --failed` (runner açık olmalı).
  - 23 Kas 14:47 rerun: windows-ui testleri geçti, upload yine kota (silme henüz hesaba yansımadı). engine-and-browser'da `test_media_removal.test_real_writer_shutdown_precedes_permanent_removal` düştü: yarış — `media_adapter._remove` kaydı `records`'tan çıkarıp dosyaları temizledikten sonra `Removed` olayını kuyruğa koyuyor; test kayıt gidince hemen `drain` ediyordu. Kod 2.0.6'da değişmedi (önceki koşumda 357 OK). Test `Removed`'ı aynı 5 sn sınırında bekleyecek şekilde düzeltildi; yerelde 10/10 OK. Sıradaki: kota yansıyınca commit push → yeni Verify.
  - 23 Kas 15:3x: kullanıcı kararı — artifact 2 gün saklanır (global CLAUDE.md kural 16 + AGENTS.md). Yerel commit 828fa50 `verify.yml` retention 3→2. Push 18:53 alarmında (1cf8fa9 + 828fa50). Scout ve diğer repolar: o reponun sonraki işinde retention 2.
  - 23 Kas 18:53 alarm: runner açık, push (1cf8fa9 + 828fa50 + bu not) → yeni Verify. Verify 45210331174 (eecda9f): engine-and-browser ve windows-ui testleri geçti, yalnız upload-artifact kota; dialog-and-browser-previews atlandı. Sıradaki alarm 21:57: `gh run rerun 45210331174 --failed`.
  - 23 Kas 21:57 rerun: windows-ui testleri geçti, upload yine kota. engine-and-browser: `test_download_safety.test_storage_failure_stops_without_completion_or_network_retry` 6 != 5 (istek sayısı; kod 2.0.6'da değişmedi, aynı commit'te önceki koşum 357 OK → oynaklık şüphesi). Sıradaki alarm 24 Kas 01:23: yeniden rerun; tekrar düşerse araştır.
- [x] HUD kapatma hatası (kullanıcı 22 Kas): `page_link.apply` dal sırası yüzünden kapatınca kart kalıyordu (yeni koddaki hatam) → düzeltildi, test `test_ui_qt_pages.test_hud_switch_off_closes_the_card`.
- [x] 11 Stenwick ailesi simge (22 Kas kullanıcı B'yi onayladı, 2.0.6'ya): `ui/brand.py` B (aile zemini r56/256 #1A201D, nane çift ok 28, mercan nokta 204/52/20; 24 px ve altı kalın), `HeroMark` (zemin oturur, ok çizilir, nokta konar), kenar çubuğu `widgets.Logo` = `paint_mark` (açık temada light), tepsi simgesi aile zemininde (boşta nane). `tools/make_brand.py` → assets/brand/*, `assets/sdm.ico` (uygulama + kurulum; eski 0.3.0 simgesi), `extension/icon16/48/128.png`. Logo dizilimi seçilmedi: sihirbaz görseli alt alta (STENWICK / Download Manager) — kurulum bu görseli kullanmıyor (installer.iss WizardImageFile yok).

## ▶ Açık konular (13 Kas 2026, devir)
- [x] **SDM-Updates herkese açık:** 22 Kas kullanıcı B'yi seçti (gizli ortak depo + anahtar) → 2.0.6.
- [ ] **Kara kutu görünmüyor sorusu:** kullanıcı 2.0.5'te "kara kutu indirme neden yok?" dedi. Seçenek bilerek yalnız düz dosya indirmede (video/müzik/torrent yok; dosya bilgisi gelince Klasör altında). Kullanıcıdan ne indirdiği/ekran görüntüsü istendi — **cevap yok**. Öneri: video/müzik için Kara kutu sonraki sürüm.
- Kız arkadaşı için kurulum: herkese açık `SDM-Updates/releases/latest` bağlantısı verildi (gizli depoya kimse eklenmez).
- 2.0.5 yayında ve kullanıcı "sorunsuz" dedi (13 Kas).

## ▶ 2.0.5 (12 Kas; dal `claude/2.0.5`, klasör `SDM-2.0.5`, taban main 1725694) — kullanıcı: sürüm 2.0.5, iş ağırlığı orta, kapsam 6 işin hepsi onaylı
Ayrıntı: [2.0.5_IS_TANIMLARI.md](2.0.5_IS_TANIMLARI.md). Taslak `docs/tasarim/taslak-2.0.5.html` (https://claude.ai/artifact/6EWpf3P7s336Vj27EXjqh4) — **12 Kas: kullanıcı sekme 1-4 onayladı.** Ek kilitler onaylı: NTFS çalıştırma yasağı (Everyone deny X) + Mark of the Web (ZoneId=3).
- [x] 1 Kara kutu: `blackbox.py` (kayıt `blackbox.json`, `lock` = Zone.Identifier ZoneId=3 + `icacls /deny *S-1-1-0:(X)`, `release`, `destroy`, 6 sa), `engine_adapter.rename_finished`, `ui/blackbox_window.py` (taranırken kapanmaz; vazgeç onayı pencere içinde), `ui/blackbox_link.py` (RowLink.on_finished önce sorar; 60 sn süpürme; açılışta yeniden tarama), `engine_link.add` (`.karakutu` adı, klasör gerçek ada göre), `add_dialog` amber satır + kilit rozeti, kuyrukta kilit rozeti + "Kara kutu"/"Taranıyor" çipi; kalan süre Kalan sütununda (Durum sütunu dar, taslaktan küçük sapma). Gerçek Windows denemesi: kilitli/yeniden adlandırılmış exe çalışmadı (WinError 5), serbest bırakınca çalıştı, MOTW korundu. Test `test_ui_qt_blackbox.py` (gerçek yerel indirme, sahte tarayıcı).
- [x] 2 Yalnız ses: `app_shell._request` → `add_dialog.prefer(audio, height)`; `set_formats` en yakın yüksekliği seçer. Test `test_ui_qt_shell` (yeni test).
- [x] 3 Tek adımlı silme: `remove_dialog` `Choice` kartları + `choice`/`permanent`/`pick`; `row_link` `some_finished`; tema `#choice`, `#dangerFill`. Testler `test_ui_qt_remove_choice` (yeni), `test_ui_qt_rows`, `test_ui_qt_list_controls`.
- [x] 4 `RECYCLE_FLAGS` + `FOF_WANTNUKEWARNING` (test bayrağı doğrular).
- [x] 5 Pano: varsayılan False, `clipboard_reset_205` işareti `load_settings` içinde bir kez; Ayarlar metni düzeltildi. Test `test_clipboard_default.py`.
- [x] 6 Torrent Tarih: `TORRENT_COLS`, `QueueRow` her iki türde `date`, başlık/sütun menüsü/sıralama. Torrent aynı DB'yi kullanıyor (`TorrentAdapter.database = engine.database`). Test `test_ui_qt_date_column`.
- [x] Sürüm 2.0.5 (app_version/eklenti/paket + RELEASE-NOTES-2.0.5.md) bu PR'da; `test_clipboard_default` verify/release listelerine eklendi.
- [x] Yerel test 12 Kas: birim paketi 390 test (yalnız libtorrent/ffmpeg eksikliği hataları), tüm `test_ui_qt_*` ayrı profillerde (yalnız libtorrent/ffmpeg), `test_source_desktop` build profilinde OK, manifest 427 dosya.
  DİKKAT: `test_source_desktop.py` SDM_DATA_DIR olmadan çalıştırılırsa gerçek `~/.sdm` içinde `desktop-0` açar — 12 Kas'ta bir kez oldu, main.py reddetti, yalnız oluşan klasör silindi. Her zaman `SDM_DATA_DIR=<repo>/build/...` ile çalıştır.
- [x] 12 Kas yayımlandı: PR #72 (369a366) Verify 43232905465 geçti, main ce52468, release run 43234668510, özel v2.0.5, herkese açık SDM-Updates v2.0.5 Latest; hesapsız indirme SHA eşleşti, 2.0.4→2.0.5 güncelleme seçimi doğrulandı. Kullanıcı kurup deneyecek.

## ▶ 2.0.4 (11-12 Kas; dal `claude/2.0.4`, klasör `SDM-2.0.4`, taban main ea02d40) — kullanıcı: taslak A4+B+C onaylı, iş ağırlığı orta-yüksek onaylı; sürüm numarası/app_version açık
Taslak https://claude.ai/artifact/9oTSCyJdpwt1AJHApPyBE5 (`docs/tasarim/taslak-2.0.4.html`).
- [x] A4 çerçeve: `ui/theme.py` yeni `pop` yüzeyi, `#doneWin` ve `#modal` 2px mint kenar, scrim %72; `add_dialog` mint parıltı (`QGraphicsDropShadowEffect`). Ayrı pencerelerde (doneWin üst düzey) gölge/parıltı yok, yalnız kenar (Qt kısıtı).
- [x] B Tarih sütunu: `ui/row_menu.COLUMNS` + `queue_page` (COLS, `fmt_added`, Türkçe büyük harf `lbl`), `list_controls` 'date' (ilk tık yeniden eskiye), `engine_link._added` (`date_added` bir kez okunur). Sıralama seçimi oturum boyu; diske yazılmıyor. Test `test_ui_qt_date_column.py`.
- [x] C Teslim edildi: `row_link` ortada açar, `done_position` hatırlar (`utils`/`preferences`), `DoneWindow.present(auto_close=False)` kendiliğinden kapanmaz, "Açık kalsın" gizli, sürüklenir (`moved`). HUD konumu zaten hatırlanıyordu. Test `test_ui_qt_rows`.
- [x] Sağ panel: `detail_drawer.open_over` görünürken kaydırmayı tekrar oynatmaz. Test `test_ui_qt_drawer`.
- [x] Virüs taraması: C ile çözüldü (pencere kendiliğinden kapanmaz).
- [x] Görseli kopyala: `app_shell._clipboard` panoda görsel varsa yok sayar. Test `test_ui_qt_shell` (sahte pano).
- [x] Güncelleme: `update_handoff` 20 sn sonra yalnız eski PID'i `Stop-Process -Force` (+10 sn), sonra kurar ve SDM'yi açar; `app_shell.exit_watchdog` (main.py girişi `SDM_EXIT_WATCHDOG=1`) çıkıştan 15 sn sonra `os._exit(0)`. Test `test_update_handoff_live` (+asılı süreç durumu).
- [x] PR #69 (b7cd85b) Verify 43124106715 başarılı, main e9f02f5'e birleşti. Sürüm 2.0.4 kullanıcı onaylı; yayını Claude bitirir (kullanıcı kararı).
- [x] Yayın: dal `claude/2.0.4-release` (app_version/extension/package 2.0.4 + RELEASE-NOTES-2.0.4.md + manifest) → PR → Verify → birleşme → `release.yml` publish=true (main) → SDM-Updates herkese açık sürüm (yalnız setup + .sha256 + not) → herkese açık indirme SHA karşılaştırması. — bitti 12 Kas: PR #70 (Verify 43127109794 2. deneme geçti; 1. deneme açılış süresi ölçümü yavaş runner yüzünden aştı), main 28e09f6, release run 43129619686, özel v2.0.4, herkese açık SDM-Updates v2.0.4 Latest; hesapsız indirme SHA b88ab38f… eşleşti, 2.0.3→2.0.4 güncelleme seçimi doğrulandı. Kullanıcı kurup deneyecek.

## ▶ 2.0.2 (9 Kas, kullanıcı onayı; dal `claude/2.0.2-torrent`, klasör `SDM-2.0.2`; tasarımlar artifact YME2HiqJyEZjYBK1nSHurE + G7cyVSFsuymkdgMWLypFWn onaylı)
- [x] Torrent gönderme sınırı: `torrent_engine.py` sabit 16 KB/s kalktı, `torrent_upload_kbs` (varsayılan 0 = sınırsız, `utils`/`preferences` doğrular).
  Ölçüm (GPT, 153 eş): 0,24 → 35,26 MiB/s. Bu işte yerelde libtorrent yok → motor testi atlanır, CI'da koşar.
- [x] Sağ tık: tepsi "İndirme hızı ›" + "Gönderme hızı ›"; satır menüsü Başlat/Durdur, Klasörü aç, İndirme hızı ›, Gönderme hızı › (yalnız torrent), Kaldır…
  (mevcut kaldırma penceresi "Dosyayı da sil" kutusu). `engine_contract.SetUploadLimit`, `torrent_adapter` işler.
- [x] Torrent sayfası (`ui/torrent_page.py`): sol menüde Kuyruk'un altında; Kuyruk yalnız normal indirmeleri gösterir.
- [ ] Eksik/sonra: Ayarlar › İndirme'de aynı iki genel sınır satırı; sol menü rozet sayısı. Gerçek torrentle elle deneme (setup sonrası).
- [ ] Kullanıcı commit/push → PR → Verify → GPT 2.0.2 sürüm (app_version GPT'de).

## ▶ 2.0.1 (9 Kas, kullanıcı onayı; dal `claude/2.0.1-icon`, klasör `SDM-2.0.1`)
- [x] Görev çubuğu/pencere logosu boştu: `ui/app.py` `app.setWindowIcon(assets/sdm.ico)`; `test_ui_qt_startup` (eski kodda kırmızı).
- [x] Tarayıcıdan indirme ekranı öne gelmiyordu: Tk'deki `activate` (AttachThreadInput + SetForegroundWindow) Qt'ye taşındı,
  `Shell.show_window` çağırır. Gerçek tarayıcıyla elle denenmedi (offscreen test bunu kanıtlayamaz) → kullanıcı denemesi.
- [x] YouTube video düğmesi turuncuydu: eski Tk `design=pano` ayarı eklentiye gidiyordu; köprü artık hep `atlas` (nötr koyu) gönderir.
  `test_browser_bridge` güncellendi. Eklenti dosyası değişmedi.
- [x] Torrent varsayılan uygulama (kullanıcı onayı, tasarım artifact JFQNYV5f45wckULpgA1utT onaylı): `file_association.py`
  (HKCU ProgID `SDM.Torrent`, `.torrent`, `magnet:`, Capabilities/RegisteredApplications; UserChoice varsa
  `ms-settings:defaultapps?registeredAppUser=SDM`), `main.py` tek .torrent/magnet argümanı, `app_instance` `open <link>`
  (sınır 17 KiB), `ui/app.py` `open_link`, Ayarlar › İndirme satırı (`set_torrent_state`, `PageLink.make_torrent_default`),
  `installer.iss` kaldırmada yalnız SDM'ye ait anahtarlar silinir. Test `test_file_association`. Gerçek kayıt defterine
  yazan yol testte çalıştırılmadı (gerçek profil kuralı) → setup sonrası kullanıcı denemesi.
- [ ] Kullanıcı commit/push → PR → Verify → GPT setup/yayın 2.0.1 (app_version GPT'de).

## ▶ GÜNCEL (8 Kas, Claude döndü)
- [x] `restart` benzersiz ad zaten uygulanmıştı. `test_ui_qt_rows` öncelik hatası: dal eskiydi (`set_priority` -1/0/1);
  origin/main `860c231` (#51–#54) commit'siz merge edildi, tek çakışma verify.yml test listesi → iki liste birleşti.
  F1b 6 test modülü (33 test) geçti. MERGE_HEAD bekliyor; commit kullanıcıda. Manifest PR öncesi yenilenecek.
- [ ] Sıradaki: 5. dilim E maddeleri (`F1B_ISLEV_ESLESTIRME.md` §2). Satır menüsü/öncelik/hash/çekmece/tamamlandı/
  sürükle-bırak/kısayol `row_link.py`'de bağlı. Kalan: HUD, Araçlar, zamanlama, güncelleme, ilk açılış, bildirim.
  - [x] E5 tara: Tamamlandı kartı `antivirus.scan` (Kaspersky → Defender) arka iş parçacığında; "Raporu aç" son
    Kaspersky raporu ya da `windowsdefender://threat`. Metinler tarayıcıdan bağımsız. 23 Qt testi geçti.
  - [x] HUD: `hud_state(items)` saf hesap, `Shell.show_hud` (`mini_hud` açıksa açılışta; kayıtlı konum ekrandaysa
    oraya), sürükle → `hud_position` kaydı, duraklat = tepsi düğmesi, çıkışta kapanır. Testli. Açma/kapama anahtarı ve
    `hud_text_size` Ayarlar Y10'a (yeni görünüm, onay gerekir) kaldı.
  - [x] Araçlar: `ui/tools_link.py` (dönüştür/kes `process_media`, bağlantı sına `check_links`, klasör düzenle
    önizleme → "Taşı" onayı → `move_plan` + DB yolu). Değiştir düğmeleri dosya/klasör seçer; pencere kapanınca iş durur.
    `test_ui_qt_tools` (gerçek ffmpeg) + batch6 geçti. Altyazı (kullanıcı kararı 9 Kas, yol 2): seçilen dosyanın
    adresi DB'deki tamamlanmış kayıttan; tr/en yayıncı yoksa otomatik, "Otomatik çeviri" = otomatik tr; SRT. Test sahte
    yt-dlp ile (gerçek sitede denenmedi).
  - [x] Zamanlama: `page_data.schedule_plan/schedule_saved` (Ana kuyruk ↔ `queues[0]` + `queue_end_action`; "off" =
    shutdown; durdurma saati boşsa pencere başlangıçtan 1 dk öncesine kadar, `open_end` ile geri okunur),
    `PageLink.save_schedule` doğrular → `adapter.apply_settings` → kaydeder; `EngineAdapter(settings=settings)`.
    36 test geçti. **Kalan E2:** kuyruk bitince 60 sn uyarı penceresi (`queue_actions.Countdown`) yeni görünüm →
    tasarım onayı gerekir. GPT notu: `docs/gpt/2.0.0-claude-icin.md` (E1 medya kovası, E4 AddMedia klasörü, A12 Drive).
  - [x] Güncelleme: `ui/update_link.py` — `update_check_on_start` açıksa 2,5 sn sonra sessiz denetim; yeni kararlı
    sürümde E9 penceresi, `GitHubUpdater.download` (boyut+SHA+MZ) ilerlemesi, doğrulandı aşaması + süren indirme sayısı,
    "Kur" = `launch_installer` + `shell.quit()`; önceki kurulum sonucu tepside bir kez. Sürüm notu çekme Tk
    `update_dialog`'dan buraya taşındı (Tk silinince kaybolmasın). `test_ui_qt_update` (sahte GitHub) + batch4 geçti.
    Gerçek GitHub/kurulumla denenmedi. Elle "Güncellemeyi denetle" düğmesi Ayarlar Y9'da (onay gerekir).
  - [x] İlk açılış: `ui/welcome_link.py` — yalnız `welcome_done` yok + DB boşsa; gerçek klasörler (İndirilenler,
    en boş sabit sürücü, seç), alt klasör → `category_folders`, görünüm canlı `apply_look`, eklenti: klasörü + tarayıcı
    eklenti sayfası açılır, köprü istemci görünce "Bağlı". `app.py` artık kayıtlı `qt_look`'u açılışta uygular.
    `test_ui_qt_welcome` + batch5 + geçici profilde `ui.app` duman koşusu (pencere açıldı, çıkış 0).
    Not: kart metni "Chrome Web Mağazası'ndan" yanlış (eklenti mağazada değil) → onay sayfasında düzeltme önerisi.
  - [x] **Onay sayfası** yayımlandı (9 Kas): Kargo tuvali sayfa "Onay bekleyen N6–N11"
    (https://claude.ai/artifact/TzKcRozycVq6KoKStJTMCY). N6 Ayarlar bölümleri (Genel/İndirme+E3/E4/Kuyruk/Eklenti/
    Görünüm+HUD/Güncelleme/Yedek; "Ağ ve vekil" + "Müzik" çıkarıldı: arkasında ayar yok), N7 60 sn uyarı (E2),
    N8 kuyruk seçici+arama+tür (Y1/Y3 giriş, Ekle oku → Y2), N9 çoklu bağlantı (Y2), N10 kuyruklar (Y3+E1),
    N11 dosyayla kaldır (Y6; geri dönüşüm kutusu önerildi — motor kalıcı mı siliyor kontrol edilecek), E14 metin notu.
  - [x] Kullanıcı N6–N11'in hepsini onayladı (9 Kas) + N2'ye "Yalnız bir kez" (tuvale eklendi). İş tanımı:
    `F1B_ISLEV_ESLESTIRME.md` §7. E14 metin notu için ayrı yanıt gelmedi.
  - [x] N11: `ui/remove_dialog.py` + `EngineLink.confirm_remove` → `RowLink.ask_remove`; bitmiş dosya
    `SHFileOperationW` ile Geri Dönüşüm Kutusu'na (başarısızsa kayıt da kalır), yarım iş `Remove(delete_files=True)`.
    Testli (geri dönüşüm çağrısı sahte; gerçek Geri Dönüşüm Kutusu'na test dosyası atılmadı).
  - [x] N7: `ui/queue_end.py` (QueueEndWindow + QueueEndLink; meşgul→boş + bitmiş dosya = kuyruk bitti;
    `Countdown` arm/tick/cancel, "Şimdi" = cancel + execute, yeni iş iptal eder, red tepside söylenir). `app.py`'ye
    bağlı. `test_ui_qt_queue_end` (sahte saat + sahte eylem) geçti. Tepsideki "bitince uyut" henüz eski anahtarda → N6'da.
  - [x] E14 metni "SDM klasöründen eklenir" (kullanıcı onayı 9 Kas).
  - [x] N10: sözleşmeye `c.SetQueue` (motor: ad doğrulama + view + DB; medya: DB) — `test_queue_features` yeni test.
    `ui/queues_dialog.py` + `PageLink.open_queues/save_queues` (yeniden adlandırma/silmede indirmeler taşınır: eski+yeni
    liste → SetQueue → son liste). N2 artık kuyruk adına göre + "Yalnız bir kez" (`once`, `week_days` saklanır,
    `page_data.once_due` ertesi gün kapatır; PageLink.side'da). Testler geçti. GPT'ye not: engine_adapter'a SetQueue eklendi.
  - [x] N8: `QueuePage._qfilter` (kuyruk düğmesi+menü: kuyruklar, Kuyrukları yönet → N10, Seçiliyi taşı → SetQueue;
    arama; tür çipleri, sayılar diğer süzgeçlere göre). `item` artık `queue` + `cat` taşır; `EngineLink.add` `queue` alır.
    Tasarımdaki "Ekle oku" Qt'de yapıştırma kutusundaki `more` düğmesi (Qt üst çubuğunda ayrı Ekle düğmesi yok).
  - [x] N9: `ui/multi_dialog.py` (parse_lines: geçersiz/tekrar atlanır, 100 sınırı), üst çubuk `more` + çoklu
    sürükle-bırak açar; `RowLink._add_many` kuyruğa ekler/başlatır. 17 Qt test dosyası CI gibi tek tek geçti (45 unittest).
  - [x] N6 ayarlar (GPT, 9 Kas): bütün 17 Qt test dosyası tek tek sınandı. İlk turda 16 geçti;
    Araçlar 6 kontrolü geçip native kapanışta çöktü. Test pencereleri QApplication hayattayken
    deleteLater + DeferredDelete ile temizlenince aynı 6 test normal çıktı (1,341 sn).
    Geçen Qt dosyaları tekrar edilmedi. test_page_data + adaptör/medya/kuyruk 54 test/50,375 sn OK.
    Görünüm değiştirilmedi; gerçek profil kullanılmadı. Kanıt: docs/gpt/2.0.0-F1b-N6-dogrulama.md.
  - [ ] Sıra: bekleyen 860c231 merge yerel kaydı → güncel main eşitleme → `main.py` Qt → Tk silme → boyut.

## ⏸ KALDIĞIM YER (8 Kas, kota bitti; GPT komutan)
Dal `claude/2.0.0-f1b-3`, klasör `SDM-2.0.0-f1b`, hiçbir şey commit'li değil (3a-4d + 5 başı yerelde, testler geçti).
Son adım: `ui/row_link.py` (satır menüsü/çekmece/hash/tamamlandı/sürükle-bırak/kısayol) + `test_ui_qt_rows.py`.
Yarım: `RowLink.restart` direkt indirmede `c.Add(file_name=...)` aynı adda INVALID veriyor → `utils.get_unique_filepath(folder, name).name`
kullan (düzenleme reddedildi, uygulanmadı). Sonra test_ui_qt_rows'u çalıştır; `done_window.py` singleShot'lara `self` bağlamı eklendi.
Sonra: E maddeleri devam (HUD, araçlar, zamanlama, güncelleme, ilk açılış) → Y tasarımları N6+ → main.py → Tk silme → boyut.

## ⭐ F1b canlı iş listesi (8 Kas, dal `claude/2.0.0-f1b`, klasör `SDM-2.0.0-f1b`)
Dilimler (her biri ayrı PR; eski Tk arayüz son dilime kadar varsayılan kalır, video bozulmasın):
- [x] 1. `ui/engine_link.py` (adaptör ↔ kuyruk sayfası: Ekle/Başlat/Duraklat/Kaldır/klasör) + `ui/app.py`
  (`python -m ui.app`) + `test_ui_qt_engine.py` (gerçek HTTP, SHA). Yerelde geçti. PySide6 CI'da yok → dilim 2.
- [x] 2. CI: `PySide6-Essentials==6.12.0` (kullanıcı onayı 8 Kas) + windows-ui adımı `test_ui_qt_*`. Yerelde geçti.
- [x] 1-2 main'de (#50, `2577f45`). 3-5 tek PR (kullanıcı 8 Kas: az Verify), dal `claude/2.0.0-f1b-3`.
- [ ] 3. Video/müzik/akış görevleri Qt'ye (adaptör yalnız `direct`; `gui.py` VideoDownloadTask yolu taşınır).
  Yol: `media_adapter.py` (Claude) aynı arayüz (submit/drain/snapshot) + `engine_contract.AddMedia`; kimlikler
  motor adaptörünün sayacından (çakışmasın); `EngineLink` adrese göre yönlendirir (`is_video_site`).
  - [x] 3a. `media_adapter.py` + `AddMedia` + yönlendirme; `test_media_adapter` (gerçek yt-dlp, yerel HTTP: bitti/
    duraklat-sürdür/yeniden açılış/kaldır) + `test_ui_qt_engine` yönlendirme. Yerelde geçti, commit yok.
  - [x] 3c. M4A/OPUS motorda (kullanıcı 8 Kas "motora ekle"): `music.AUDIO_CODECS`, sitenin sesi dönüştürülmeden
    (FFmpegExtractAudio kopyalar), bölümde aac/libopus 160k; etiket MP4 atom / Vorbis + kapak. Gerçek ffmpeg testi geçti.
  - [x] 3b. Ekle penceresi gerçek biçimler: bağlantı yazılınca 450 ms sonra `dialog_inspection.inspect_url` arka
    iş parçacığında; bu sırada N4 iskelet kartlar (onay 8 Kas, tuval `YeniBicim.dc.html`), düğmeler bekler; eski
    yanıt atılır; alınamazsa tek "En iyi" kartı. Testli. Açık: kapak resmi hâlâ yer tutucu, liste (playlist) indirme yok,
    pencere boş açılınca örnek veri duruyor → 4. dilimde (pano/köprü ile bağlantı gelince).
- [ ] 4. Köprü (`browser_bridge` kuyruğu, `headers_ref` → `Add`), tepsi (`ui/tray.py`), tek örnek, pano izleyici,
  ayarlar/ geçmiş/ istatistik gerçek veri, hata kartında `Failed.message`.
  - [x] 4a. `ui/app_shell.py`: tepsi (durum/aç/duraklat-sürdür/hız sınırı/çıkış), kapatınca tepsiye, pano
    (`clipboard_monitor.is_downloadable_url` ortak), köprü: tek şarkı müzik → AddMedia, `/download` videosu → Ekle
    penceresi + tek karar (start/queue/cancel). Ekle seçimden sonra kapanır. `test_ui_qt_shell` geçti.
  - [x] 4b. N5 dosya modu (onay 8 Kas, `YeniDosya.dc.html`): köprü `kind=file` → Ekle dosya kartı, ad düzenlenir,
    `headers_ref` Add'e geçer; "Tarayıcıda indir" → karar `browser`. Yazılan dosya bağlantısı `prepare_transfer` ile
    incelenir. Klasör satırı gerçek klasör + Değiştir. Testli.
  - [x] 4c. AddMedia `stream_kind/page_url` (Referer/Origin her başlatmada sayfadan yeniden türetilir, saklanmaz),
    `entries/numbered/title` (müzik listesi tek satır, AlbumDownloadTask); köprü akış isteği → `probe_stream` + Ekle,
    müzik listesi → arka planda liste + tek satır, toplu tarama → Tarayıcı sayfası gerçek kartlar (`scan_item`) →
    seçilenler eklenir; Ekle önizlemesinde gerçek kapak (`music.fetch_cover`). Testli.
  - [x] 4d. `ui/page_data.py` (saf: satır → sayfa değeri) + `ui/page_link.py`: E1 ayarlar gerçek dosyadan, kaydedince
    motora uygulanır (eşzamanlı, bağlantı, hız sınırı, animasyon, pano; tepsi sınırı aynı ayar; Tk anahtarları
    dokunulmaz), E3 gerçek dönem + önceki döneme göre değişim (hız kaydedilmiyor → "—"), E15 gerçek geçmiş (silme
    4 sn geri al, dosyaya dokunmaz, CSV, temizle, saklama süresi), kuyruk yan paneli + alt çubuk gerçek, hata
    çipi kısa neden + ipucunda `Failed.message`. Boş veritabanında istatistik çökmesi düzeltildi. `test_page_data`,
    `test_ui_qt_pages` geçti; `python -m ui.app` geçici profilde açılıp kapandı. Tek örnek: 5. dilimde main.py'de.
- [ ] 5. **Başladı 8 Kas.** Eşleştirme listesi: `docs/claude/F1B_ISLEV_ESLESTIRME.md` (B bağlı / E bağlanacak / Y karar gerekir / S silinir).
  Sıra: E maddeleri → Y kararları (yeni görünüm önce tuvalde) → `main.py` Qt → Tk silme → boyut ölçümü.
  Kararlar (8 Kas): Y4 rahatlat, Y7 arşiv çıkarma arayüzü, Y8 hız grafiği penceresi çıkar; Y1-3, Y5 (uyut+kapat), Y6, Y9-10 taşınır.
  `main.py` Qt'ye geçer; eski Tk 33 dosya + 37 test + CI önizleme adımları silinir; paket boyutu ölçülür.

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
  - [x] Son 5 ekran (7 Kas, commit YOK — `SDM-2.0.0-ui` çalışma ağacında): E11 Logo (`ui/brand.py`, `tools/make_brand.py`,
    `assets/brand/`), E13 Hatalar (`ui/states.py`), E14 İlk açılış (`ui/welcome.py`), E15 Geçmiş (`ui/history_page.py`,
    sol menüye bağlandı), `motion.retarget` (kesilebilir animasyon). Test: `test_ui_qt_batch5.py` + 7 eski Qt testi geçti.
    E12 Eklenti köşe düğmesi + kalite menüsü: `SDM-2.0.0-ext` dalında `extension/content.js` (taban görünüm = Kargo;
    YouTube Music düğmesi aynı); test_extension/stream/music/scan/refresh geçti. Taslakta olup eklenmeyenler (yeni işlev,
    onay gerekir): "Diğer seçenekler… / Sayfayı tara", "gönderildi" balonu, araç çubuğu sayı rozeti.
    Karşılaştırma sayfası artifact'ta yeniden kuruldu (sürüm 22, E1–E15). **Kullanıcı tüm tasarımları onayladı (7 Kas).**
  - [x] E12 ekleri (kullanıcı onayı 7 Kas; iş tanımı `SONRAKI_SURUM_IS_TANIMLARI.md` C3): kalite menüsünde "Diğer
    seçenekler…" + "Sayfayı tara", gönderilince "gönderildi" balonu, araç çubuğu simgesinde bulunan medya sayısı rozeti.
    Kalite satırında boyut (≈ MB) görünür kalır (kullanıcı beğendi). Dal `claude/2.0.0-extension`, commit yok.
    7 Kas bitti: `content.js` + `background.js` (`importScripts('scan.js')`, `scan-page` mesajı → `/batch`, rozet).
    "Diğer seçenekler…" önerilen kaliteyle `/download` gönderir (köprü kalitesiz istek kabul etmiyor; SDM penceresi
    bütün kaliteleri listeler). Akış sayfasında gizli. Testler: test_extension (balon, iki düğme), stream (rozet 2 → boş),
    music, scan, refresh geçti. Karşılaştırma artifact sürüm 23.
    **PR'dan önce:** `tools/report_dialog_previews.py:L85` tarayıcı önizlemesinde eski düğme mavisi (33,86,217)
    arıyor; E12 Kargo düğmesiyle düşer → kontrol yeni renklere (#6AA8FF / #0B0E0D cam) güncellenmeli.
  - [ ] CI B (kullanıcı kararı 8 Kas): Verify ikiye bölündü — PR #42 (`claude/2.0.0-ci`). 1. deneme: GitHub işi 2,5 dk
    geçti; SDM runner işi tarayıcı önizlemesi yok diye düştü → 3. iş (`dialog-and-browser-previews`, iki işin PNG'leri)
    eklendi (`fb7d6ae`), 2. deneme çalışıyor. Geri dönüş: depo değişkeni `SDM_CI_HOSTED=false`.
  - [ ] PR #39 incelemesi (Claude, 7 Kas): engelleyici hata yok, birleştirme önerildi. GPT'nin sıradaki motor adımına
    3 not: (1) `Connection.close` her kapanışta kökene 0,5 sn `ready_at` → HLS/küçük parçada hız kaybı, yalnız red
    sonrası kısa pencereye indir + ölç; (2) sonuna kadar okunmayan/kapatılmayan yanıt izni bırakmıyor → sızıntı testi;
    (3) sqlite yazımı kilit tutulurken yapılıyor.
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
- ~~Bekleyen kullanıcı onayları~~ (8 Kas kapandı): adil ölçüm iptal; `.claude/settings.local.json` için bir şey
  yapılmayacak (kullanıcı); **canlı yayın/bölüm kesme sınırı: Claude kararı (kullanıcı "sen karar ver") — sınır kalır.**
  Genel sitelerden yakalanan akışlarda canlı kayıt ve bölüm indirme 2.0.0'da eklenmez (az kullanım, sonsuz akış/disk
  ve güvenli yolda ffmpeg kesme riski). Bilinen sitelerde ikisi çalışmaya devam eder. Arayüz: akış indirmelerinde
  E4'teki bölüm seçeneği gizlenir; canlı akışta kısa açıklama gösterilir (F1b'de bağlanırken).

### Sıradaki adım
GPT teslimi → birleştirme dalı: sürüm 1.1.0 (`app_version.py`, `extension/manifest.json`, `package.json`),
SOURCE-MANIFEST, uçtan uca deneme (eklenti → gerçek `/stream-*` → yerel HLS), PR. Commit/push kullanıcı isteyince.

## 2.0.0 — planlama (7 Kasım 2026; sürüm no kullanıcı onaylı)

**Canlı iş takibi (kullanıcı görür):** https://claude.ai/artifact/XuqSo1tv4bbtYu6kkMyZNf (eski R1dPDxvk… erişilemedi, 8 Kas yenisi) — `db` koleksiyonu `tasks`,
belge kimliği iş kodu (A1…K2), alan `status` = done/review/doing/todo, `note`, `updated`. Her iş (Claude ya da GPT)
bitince/durumu değişince `ArtifactData update` ile güncellenir (`if_version` ile). Toplam 35 iş: Claude 9, GPT 26.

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
- [x] Site başına bağlantı sınırını öğrenme (429/503/ret → azalt, hatırla) — PR #39 main'de `4f9b8b7` (7 Kas). A5 GPT PR #39'da (Verify run 42405250725 geçti, 7 Kas); Claude incelemesi + kullanıcı birleştirmesi bekliyor
- [ ] Yavaş bağlantıyı atıp yeniden açma
- [ ] Adres yarışı (RFC 8305, çok IP'li sunucu)
- [x] Yeniden deneme sayacı ilerleme oldukça sıfırlanır (bugünkü "3 deneme" hatası) — A8 GPT PR #39, main'de `4f9b8b7`
- [x] Çökmeye dayanıklı kayıt (önce fsync, sonra ilerleme) — A9 GPT: PR #37 (inceleme) + PR #38 (düzeltme) main'e birleşti (7 Kas)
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
- [ ] B1 yt-dlp/deno güncelleme — GPT PR #41 (`e79bbbb`). Claude incelemesi 7 Kas: değişiklik istendi —
  (1) `main.py` → `initialize(check=True)` açılışı ağ indirmesine bağlıyor (deno ~40 MB sık sürüm; 60 sn'ye kadar
  pencere yok) → önce `activate()`, kontrol arka planda, yeni sürüm sonraki açılışta; (2) `deno_path()` her
  `tool_options()` çağrısında deno.exe'nin tamamını SHA'lıyor → (yol, boyut, mtime) önbelleği; (3) eski sürüm klasörleri
  hiç silinmiyor (`tools/media/<araç>/<etiket>/`) → yalnız etkin + bir önceki kalsın. Güvenlik (HTTPS allowlist,
  aynı etiket SHA, zip yol/boyut sınırları, trust_env=False) iyi.
- [x] Sürüklenebilir video düğmesi (yeri hatırlanır) — 8 Kas test_extension/stream/music geçti. C2 7 Kas kodlandı (`content.js`: sürükle, Shift+oklar 16 px,
  Shift+Home sıfırla, site başına `sdmCorner:<host>` = yalnız kayma; tam ekran zaten vardı). Test `test_extension.cjs`'e
  eklendi; Verify (runner) bitince çalıştırılacak. Commit yok.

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
- [ ] Kargo Terminali temasının kodlanması (17 ekran) + Geçmiş sol menüye eklenir — 17/17 ekran kodlandı (7 Kas), commit yok;
  kalan: giriş noktası PR'ı (eski temalar + Tkinter silinir, requirements). Ayrıntı yukarıda F1 maddesinde.
- [ ] Prism tamamlanma sesleri (MIT notu `UPSTREAM-NOTICES.md`'ye)

**Eklenmeyecekler (karar):** dil paketleri, FTP, Hugging Face, proxy/NTLM, ayna sunucular, HTTP/2, ZIP önizleme,
dönüştürme araçları, Firefox, uzaktan kontrol, debrid, ağ kartı/VPN kill switch, komut satırı/IDM anahtarları,
Android. (MCP sunucusu ve gallery-dl seçilmedi; kullanıcı isterse.)

### Ölçüm ve kararlar
- [x] SDM yerel ölçüm (oturum scratchpad `bench/`): kısıtlı 31,6 MiB/s @8 · 62,1 @16; sınırsız 970; 4-bağlantı 8,1;
  kopan bağlantı @8 BAŞARISIZ, @16 40,7.
- [x] Gerçek hat (OVH 1 GiB): curl 252 Mbps; SDM 8 ve 16 bağlantı BAŞARISIZ (bağlantı zaman aşımı, sunucu
  engeli olası) → motor işinin gerekçesi.
- ~~Adil ölçüm: SDM vs Prism~~ **İptal (kullanıcı, 8 Kas):** Prism ile hız karşılaştırması yapılmayacak. Bu yüzden
  "geride kalırsa motor Rust" ölçütü de düştü; motor Python kalır. Yerel ölçüm düzeneği (`tools/bench/`) motor
  adımlarının kabul testi olarak kalır (SDM'nin kendi önce/sonra ölçümü).
- [x] Arayüz teknolojisi: **PySide6** (kullanıcı, 7 Kas).
- [x] Sürüm 2.0.0. İş bölümü onaylı (7 Kas): GPT = A1–A12, B1, B3, D, E, F2; Claude = F1 (PySide6), C, A13, B2,
  ölçüm, inceleme. Önce biten karşı tarafın başlanmamış işini alabilir. GPT görevi: `docs/gpt/2.0.0-gorev.md`.
- [ ] Claude ilk iş: `engine_contract.py` taslağı (1.1.0 birleşince). 7 Kas tespit: taslak yazılmış (`claude/2.0.0-contract`,
  `06d9a8f`, push edilmiş) ama PR yok, GPT incelemedi. F1b giriş noktası buna bağlı (iş tanımı F1b).
  7 Kas: main'e güncellendi (`7175756`, kullanıcı push etti), taslak **PR #40** açıldı, Verify geçti.
  GPT incelemesi: `docs/gpt/2.0.0-sozlesme-inceleme.md` (GPT klasöründe). Claude kararları → **taslak 2**
  (`SDM-2.0.0-contract`, staged, commit/push kullanıcı onayı bekliyor): Reply.run_id + önce yanıt sonra olay; tek
  terminal olay; PAUSED/CANCELLED işçiler durunca; Cancel(keep_parts); Remove + Removed; Segment segment_id/[start,end)/
  end=None/SegmentState; Progress total_bytes, connections_open/target, origins(OriginUse); Probed yeniden yayımlanır,
  host_limit kalktı; ChangeUrl headers_ref + UrlChecked; ConfirmRestart(run_id); Failed.next_action (NextAction);
  hata kodları +RESUME_STATE_INVALID/PROTOCOL_ERROR/BLOCKED_ADDRESS/DRM_PROTECTED/INVALID_ARGUMENT/BUSY/INTERNAL_ERROR;
  DownloadView + `engine_adapter.snapshot()`. Karar: `engine_adapter.py` GPT'nin (motor yaşam döngüsü), tipler Claude'un.
- [x] Model Opus / yüksek: kullanıcı "başla" (7 Kas).
- [ ] Ölçüm düzeneği: klasör `SDM-2.0.0-claude`, dal `claude/2.0.0-bench` (origin/main'den), `tools/bench/server.py` +
  `run_sdm.py` yazıldı ve çalıştı. 1.0.2 temel (@8, ısınma + 3 tekrar ortancası, SHA): throttle 31,6 MiB/s · free 783 ·
  limit4 8,1 · drop **1/3 başarısız** (41,7) · bellek ~40 MiB. Sıradaki: Prism çalıştırıcısı (kullanıcı onayı), commit, PR.
- [x] GPT ikinci soru notu cevaplandı: `docs/gpt/2.0.0-claude-cevaplari-2.md` — B1 ayrı exe yerine süreç içi
  zipimport güncelleme (vekil tasarımı geri çekildi), A5 bütçe köken başına ortak. main'de (`97d8887`, `fb44117`).
- 24 Kas 01:30 rerun: iki işte de testler geçti (oynak motor testi bu sefer geçti → oynaklık doğrulandı; 2.0.6 kodu değişmedi). Tek hata yine upload-artifact kota ("usage recalculated every 6-12 hours"). Hiçbir repoda artifact kalmadı (API: 0) → kota sayacı bayat, kendiliğinden düşmesi bekleniyor. dialog-and-browser-previews işi windows-ui başarısını beklediği için atlandı. Sıradaki alarm 24 Kas ~04:40: yeniden rerun.
- 24 Kas: kullanıcı "bu şekilde uygunsa setup oluşturup yayınlayalım" dedi → testler geçti, yalnız upload kota + önizleme raporu işi atlandı; bu fark kayıtlı. PR #75 birleşti (`e3f04f1`, ağaç `eecda9f` ile aynı). release.yml main publish=true başladı: run 45284255994. Sırada: gizli stenwick-surumler sdm-v2.0.6 (Latest değil) + açık SDM-Updates v2.0.6, SHA kontrolü, VS Code klasörü ff-only.
- [x] 24 Kas 02:20 SDM 2.0.6 YAYINLANDI: release run 45284255994 yeşil (checks + windows paket doğrulaması). Setup SHA-256 f6f48d0e…25c2. Gizli stenwick-surumler `sdm-v2.0.6` (Latest değil, Vault Latest kaldı) + açık SDM-Updates `v2.0.6` (setup + .sha256 + not). Açık setup hesapsız indirildi, SHA eşleşti; SDM-Updates latest = v2.0.6. VS Code klasörü (bu worktree, claude/2.0.6) origin/main'e ff. Kurulumu kullanıcı dener.
- 24 Kas: kullanıcı 2.0.6'ya güncelledi (sorun bildirmedi).

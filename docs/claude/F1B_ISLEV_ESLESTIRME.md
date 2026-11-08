# F1b · Tk → Qt işlev eşleştirmesi (8 Kasım 2026)

Amaç: eski Tkinter arayüzü silinmeden önce onun her işlevinin Qt karşılığı (ya da bilinçli çıkarma kararı) görünsün.
Kaynak: `gui.py`, `app_actions.py`, `advanced_actions.py`, `batch_dialog.py`, `capture_dialog.py`, `completion_dialog.py`,
`download_window.py`, `feature_*.py`, `modern_settings.py`, `queue_ui.py`, `stats_window.py`, `update_dialog.py`,
`layout_atlas.py` (sağ tık menüsü), `main.py` ve Qt tarafında `ui/*.py` (imzalar `ast` ile, bağlantılar `rg` ile tarandı).
Karşılığı olmayan işlev **silinmez**; kullanıcıya sorulur (CLAUDE_ILERLEME F1b kuralı).

Durum: **B** bağlı (1–4. dilimde, testli) · **E** Qt ekranı var, motora/veriye bağlanacak (5. dilim, yeni tasarım gerekmez) ·
**Y** Qt'de ekran yok ya da "sonraki dilimde" yazıyor (karar gerekir; yeni görünüm önce artifact'ta onaylanır) ·
**S** bilinçli silinir (zaten karar verilmiş).

## 1. Bağlı (B)
| Tk işlevi | Qt karşılığı |
|---|---|
| Bağlantı ekle, kalite seç, bölüm kes, altyazı | `ui/add_dialog.py` (N4 iskelet, gerçek biçimler, kapak) |
| Dosya bağlantısı: ad, boyut, sürdürme, klasör, "Tarayıcıda indir" | Ekle dosya modu (N5) |
| Tarayıcı yakalama: video, akış, müzik tek şarkı/liste, dosya, sayfa taraması | `ui/app_shell.py` + `media_adapter.py` |
| Kuyruk satırı: duraklat, sürdür, yeniden dene, klasörde göster, kaldır | `ui/engine_link.py` |
| Tümünü duraklat/sürdür, hız sınırı, bitince uyut | tepsi + Ayarlar (`ui/page_link.py`) |
| Tepsi, pencereyi kapatınca tepsiye | `ui/tray.py`, `Shell` |
| Pano izleme | `Shell` (`clipboard_monitor.is_downloadable_url` ortak) |
| İstatistik, Geçmiş (+CSV, saklama, geri al), kuyruk yan paneli | `ui/page_data.py`, `page_link.py` |
| Ayarlar: pano, bildirim, eşzamanlı, bağlantı sayısı, hız sınırı, tema, animasyon | `SettingsPage` ↔ `utils.save_settings` |
| Hata nedeni | satır çipi + ipucunda `Failed.message` |

## 2. Qt ekranı var, bağlanacak (E) — yeni tasarım gerekmez
| Tk işlevi | Qt ekranı | Yapılacak |
|---|---|---|
| Satır menüsü: devam/duraklat/iptal, sıfırdan indir, öncelik (üste/yukarı/aşağı), SHA-256, kaldır, çift tık ayrıntı | `ui/row_menu.py`, `HashCard` | sinyalleri motora bağla (öncelik için sıra alanı), hash `Finished`/dosyadan |
| İndirme ayrıntıları (parçalar, hız, bağlantı kopyala, duraklat/iptal) | `ui/detail_drawer.py` | `window.details` gerçek veriyle dolsun (`Progress.segments`) |
| Tamamlandı penceresi (aç, klasör, tara, bir daha gösterme) | `ui/done_window.py` | `Finished` olayında aç; "tara" → antivirüs (E5, GPT) gelene dek gizli |
| Masaüstü mini HUD | `ui/hud.py` | konum/boyut ayarı + `Progress` |
| Araçlar: dönüştür, kes, bağlantı sına, klasör düzenle, altyazı | `ui/tools_window.py` | `file_tools`, `link_tools`, `subtitle_tools`, `video_section` işçilerine bağla |
| Kuyruk zamanlama (başlangıç/bitiş saati, gün, bitince eylem) | `ui/schedule_dialog.py` | `queue_rules` + zamanlayıcı (Tk `queue_tick`) Qt'ye |
| Güncelleme penceresi + açılışta denetim | `ui/update_window.py` | `updater.py` / `update_handoff.py` |
| İlk açılış + eklenti bağlama | `ui/welcome.py` | `native_host`; ilk çalışma bayrağı Tk'de bulunamadı (Qt'de ayrı ayar eklenecek) |
| Sürükle-bırak (bağlantı, `.url`/`.txt`) | `ui/states.py` `DropZone` | `AppActions.on_drop` mantığı |
| Kısayollar Ctrl+N, Del, F5, Enter | — | `QShortcut` |
| Windows bildirimi (bitti) | `Tray.showMessage` | `Finished` + `notifications_enabled` |
| Açılışta yarım kalanları toparlama (`recover_interrupted_downloads`) | — | adaptör zaten `PAUSED` yükler; çağrı `main.py`'de kalır |
| `main.py`: tek örnek, `--background`, `--smoke-test`, `--package-self-test`, `--integration-test`, köprü başlatma | `ui/app.py` | bayraklar korunur (kurulum testleri ve `package_smoke` bunları kullanır) |

## 3. Qt'de ekran yok / yarım (Y) — KARAR GEREKİR
| # | Tk işlevi | Qt'de bugün | Not |
|---|---|---|---|
| Y1 | Kuyruk **arama kutusu** ve **tür süzgeci** (Video/Müzik/Belge/Arşiv…) | yalnız durum süzgeci (Tümü/Sürenler/Bitenler/Hatalar); Geçmiş'te arama var | küçük; kuyruk başlığına arama + tür düğmeleri |
| Y2 | **Çok bağlantıyı tek seferde** yapıştır / `.txt`-`.url` dosyasından aktar (BatchDialog) | Ekle tek bağlantı | Qt'de yalnız sayfa taraması çoklu |
| Y3 | **Birden çok adlandırılmış kuyruk** (ad, limit, gün, saat, bir kerelik, "seçilileri bu kuyruğa taşı") | N2 tek plan | motor `queue` alanını zaten taşıyor |
| Y4 | **İnterneti rahatlat** (oyun/çağrı için geçici hız düşürme + KB/sn limiti) | yok | tepsiye "Rahat mod" olarak girebilir |
| Y5 | **Bitince bilgisayarı kapat** (60 sn iptal süresi) | yalnız "uyut" | Tk'de yalnız kapat var (`shutdown_countdown`, 60 sn iptal penceresi); Qt'de yalnız uyut. İkisi de olabilir |
| Y6 | **Dosyalarla birlikte kaldır** | satır menüsü yalnız "Kuyruktan kaldır" | silme: onay penceresi gerekir |
| Y7 | **Arşiv çıkarma** (otomatik aç, çıktı klasörü) | yok | GPT D3 "Bitince arşivi açma" olarak planlı; o gelene dek işlev kaybı |
| Y8 | **Hız grafiği penceresi** | kuyruk yan panelinde anlık çizgi + hafta çubukları | büyük olasılıkla yeterli |
| Y9 | Ayarlar › **Ağ**, **Müzik**, **Tarayıcı eklentisi** (hariç siteler, yakalanacak uzantılar, yakalamayı duraklat, eklenti durumu), **Güncelleme**, **Yedek** (JSON dışa/içe aktar) | bölümler "Bu bölüm sonraki dilimde" | Tk'de hepsi var |
| Y10 | Ayarlar: **kayıt klasörü**, yinelenen bağlantı uyarısı, disk alanı denetimi, otomatik başlat, ayrıntıyı otomatik aç, tamamlanma penceresi, HUD yazı boyutu, arşiv klasörü | yok | `utils.DEFAULT_SETTINGS` anahtarları duruyor |
| Y11 | Antivirüs taramasını Tamamlandı'dan başlat | tara düğmesi var, motor yok | GPT E5 |

## 4. Bilinçli silinir (S)
- Atlas / Odak / Pano / Yörünge tasarımları ve düzenleri (`layout_*.py`, `theme_*`, `ui_*`, `title_bar.py`, `modern_*`):
  kullanıcı kararı "tek tasarım Kargo Terminali". `design` ve `color_mode` ayar anahtarları **silinmez** (geri dönüş, `theme_catalog` göçü).
- Tk'ye özgü yardımcılar: `ui_mailbox`, `ui_surface`, `ui_table_surface`, `ui_thumbnail`, `ui_overlays`, `ui_controls`,
  `ui_dialog`, `ui_indicators`, `ui_messages`, `ui_tokens`.
- Bunlara bağlı 9 Tk test dosyası (`test_ui_031/alignment/atlas/components/dialogs/pano/pano_hud/pano_settings/yorunge_hud`) ve
  `verify.yml`'deki Atlas/Odak/Pano/Yörünge önizleme adımları; `ttkbootstrap`, `tkinterdnd2`, `pystray` bağımlılıkları.

## 5. Sıra
1. E maddeleri (yeni görünüm yok) — hemen.
2. Y kararları → onaylanan her yeni görünüm önce tuvalde sekme (`Yeni işlevler N6…`), onaydan sonra kod.
3. `main.py` Qt'ye; eski Tk + testler + CI adımları silinir; `SDM.spec`, `requirements*`, `SOURCE-MANIFEST`.
4. Paket boyutu önce/sonra ölçülür, rapora yazılır.

## 6. Kullanıcı kararları (8 Kasım 2026)
- **Çıkarılır (Qt'ye taşınmaz):** Y8 hız grafiği penceresi (yan panel yeter) · Y4 İnterneti rahatlat · Y7 arşiv çıkarma
  (GPT D3 "Bitince arşivi açma" yeni özellik olarak kendi sırasında gelir; `archive_tools.py` ve `auto_extract`/`extract_dir`
  ayar anahtarları D3 için **silinmez**, arayüzü çıkar).
- **Taşınır:** Y1 kuyruk arama + tür süzgeci · Y2 çoklu bağlantı yapıştırma/dosyadan alma · Y3 adlandırılmış kuyruklar ·
  Y6 dosyalarla birlikte kaldır (onay penceresiyle) · Y9 Ayarlar bölümleri (Ağ, Müzik, Tarayıcı eklentisi, Güncelleme, Yedek) ·
  Y10 eksik ayarlar · Y11 antivirüs düğmesi E5 (GPT) gelene dek gizli.
- **Y5:** hem uyut hem kapat; ayar "Bitince: hiçbir şey / uyut / kapat"; kapatmadan önce 60 sn iptal penceresi korunur.
- Yeni görünüm gerektirenler (Y1, Y2, Y3, Y5 seçeneği, Y6 onayı, Y9 bölümleri) önce tuvalde "Yeni işlevler" sayfasına sekme (N6…),
  onaydan sonra kodlanır.

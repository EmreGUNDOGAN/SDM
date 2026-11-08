# SDM — sonraki büyük sürüm: iş tanımları

Durum: 7 Kasım 2026'da kullanıcı onayladı. **Sürüm: 2.0.0**, **arayüz: PySide6** (kullanıcı, 7 Kas). İş bölümü onaylı (`docs/gpt/2.0.0-gorev.md`). Model/ağırlık **henüz onaylı değil**;
bunlar onaylanmadan kod yazılmaz (proje `CLAUDE.md`). İş listesi (tikler): `CLAUDE_ILERLEME.md`.

Her iş: **Neden** (kullanıcının sorunu) · **Nerede** (bugünkü kod) · **Nasıl** (yaklaşım) · **Bitti sayılır**
(ölçülebilir kabul) · **Dikkat** (tuzak, güvenlik, bağımlılık). Dosya yolları 1.0.2 (`main` = `10100ed`) içindir.

## Kaynaklar ve lisans kuralı

| Proje | Lisans | Ne alınabilir |
|---|---|---|
| Prism — github.com/FortoGraphy/prism-download-manager (Rust) | MIT | Fikir; dosya/kod alınırsa telif notu `UPSTREAM-NOTICES.md`'ye |
| Mister DM — github.com/anefzaoui/misterdownloadmanager (Rust) | **GPL-3.0** | **Yalnız fikir.** Kod, ses, simge, metin alınmaz (SDM kaynağı özel) |
| AB DM — github.com/amir1376/ab-download-manager (Kotlin) | Apache-2.0 | Fikir; kod alınırsa `NOTICE` + telif korunur |

Prism'in ayrıntılı tasarımı: `ARCHITECTURE.md` §4 (motor), `extension/README.md` (yakalama protokolü),
`crates/prism-video/README.md` (yt-dlp/ffmpeg yönetimi). Okumadan motor işine başlanmaz.

## Ölçüm düzeneği (her motor işinin kabul testi)

Betikler oturum scratchpad'inde yazıldı (`bench/server.py`, `sdm_client.py`, `real_line.py`); kalıcı olması için
yeni dalda `tools/bench/` altına taşınmalı. Sunucu senaryoları: `free`, `throttle` (bağlantı başı 4 MiB/s),
`limit4` (5. bağlantıya 503), `drop` (her yanıt 4–12 MiB'da kesilir). Port **8765 kullanma** (Stenwick Scout
kullanıyor); 18765 kullanıldı. Profil her zaman geçici: `SDM_DATA_DIR` geçici klasöre ayarlanır.

1.0.2 temel ölçümü (SHA doğru): throttle 31,6 MiB/s @8, 62,1 @16 · free 1 GiB 970 · limit4 8,1 · drop @8
**başarısız**, @16 40,7. Gerçek hat (OVH `proof.ovh.net/files/1Gb.dat`): curl 252 Mbps; SDM @8 ve @16
**başarısız** (`ConnectTimeoutError`; sunucu çok bağlantıyı engelliyor olabilir).

**Hedef:** her senaryoda tamamlanma + SHA doğru; Prism'in en fazla %5 gerisi (Prism adil ölçümü yapılınca rakam
kesinleşir). Hiçbir senaryoda "başarısız" kalmaz.

### Python mu, Rust motoru mu? (karar ölçütü, 7 Kasım 2026)

Dil Python kalır; motor önce Python'da yeniden yazılır (A bölümü), sonra aynı makine + aynı sunucularda Prism ile ölçülür.
**Python'da kalınır**, hepsi sağlanırsa: (1) 4 yerel senaryo + gerçek sunucular (OVH dahil) hatasız, SHA doğru;
(2) her senaryoda Prism'in ≤ %5 gerisi, gerçek hatta (sunucu izin veriyorsa) hattın ≥ %90'ı; (3) tam hızda işlemci
Prism'in ≤ 2 katı; (4) 5 eşzamanlı indirmede bellek Prism'in ≤ 2 katı; (5) 10 eşzamanlı indirme 1 saat takılmadan.
**Yalnız motor Rust'a** (ayrı exe; arayüz ve gerisi Python): düzeltmeler + bir optimizasyon turu sonrası bir madde hâlâ
tutmuyor **ve** ölçüm nedeni Python'un kendisi gösteriyorsa (GIL'de işlemci tavanı, dil kaynaklı yazma sınırı).
Rust gerekçesi **sayılmaz:** tasarım hataları (Python'da düzeltilir), paket boyutu, antivirüs yanlış alarmı.
Arayüz teknolojisi ayrı karardır (PySide6 / WebView2 + onaylı HTML), motor kararından bağımsız.

---

## A. İndirme motoru (`download_engine.py` yeniden yazımı)

Bugünkü yapı: `DownloadTask` dosyayı başta `num_connections` (varsayılan 8, `utils.py`) **eşit** parçaya böler,
her parça `<ad>.sdm-<id>.part.<n>` dosyasına iner (`get_part_file`), sonunda `_merge_segments` birleştirir.
Parça başına `max_retries = 3` (satır ~414); sayaç ilerleme olsa da sıfırlanmaz. ETag/If-Range kodu yok.
Prism'in motoru (§4.2) tek kaynak tasarım olarak alınır; Python'da `requests` + iş parçacıkları korunabilir.

### A1. Sürdürmede doğrulama (If-Range + ETag/Last-Modified)
- **Neden:** Duraklatılan dosya sunucuda değişirse eski + yeni parçalar birleşir, **bozuk dosya** sessizce oluşur.
- **Nasıl:** İlk yanıttan `ETag`, `Last-Modified`, toplam boyut saklanır (veritabanına, `database.py`).
  Sürdürmede ilk istek `If-Range: <güçlü ETag | Last-Modified>` taşır. 206 değil 200 gelirse ya da boyut/ETag
  değiştiyse indirme durur: "Dosya sunucuda değişmiş. Baştan indirilsin mi?" (kullanıcı seçer).
- **Bitti:** test sunucusu ETag'i değiştirince SDM durup soruyor; değişmeyince kaldığı yerden sürüyor; SHA doğru.
- **Dikkat:** Zayıf ETag (`W/"…"`) `If-Range`'de kullanılmaz → Last-Modified'a düşülür; ikisi de yoksa
  boyut karşılaştırması + A2.

### A2. Sürdürmede örtüşen bayt kontrolü
- **Neden:** Doğrulayıcı başlık göndermeyen sunucularda A1 işe yaramaz. (Fikir: Mister DM.)
- **Nasıl:** Sürdürülen her parçanın son ~64 KiB'ı yeniden istenir ve diskteki ile karşılaştırılır; farklıysa A1'deki soru.
- **Bitti:** doğrulayıcısız sunucuda dosya değişince SDM yakalıyor.

### A3. Doğrudan son dosyaya yazma (birleştirme yok)
- **Neden:** 5 GB dosya bugün diskte 10 GB tutuyor ve sonda birleştirme bekleniyor.
- **Nasıl:** Tek bir `<ad>.sdmpart` dosyası; Windows'ta önce **sparse** işaretlenir (`FSCTL_SET_SPARSE`, ctypes),
  sonra boyutu ayarlanır; her bağlantı kendi ofsetine yazar (`os.pwrite` Windows'ta yok → dosya başına
  kilitli `seek+write` veya bağlantı başına ayrı tanıtıcı). Bitince `fsync` + boyut kontrolü + atomik `os.replace`.
  Yazmadan önce boş alan kontrolü.
- **Bitti:** 1 GiB indirmede disk kullanımı ≈1 GiB; "Birleştiriliyor" durumu kalmıyor; SHA doğru.
- **Dikkat:** Eski `.part.N` dosyalarıyla yarım kalmış indirmeler için geçiş: eskiler birleştirilip yeni biçime
  alınır ya da kullanıcıya baştan başlatma sorulur (veri kaybı yok). Migration testi gerçek şema hazırlığını kullanır.

### A4. Dinamik bölme (iş paylaşma)
- **Neden:** Son parçayı tek bağlantı yavaşça bitirirken diğerleri boşta bekliyor.
- **Nasıl:** Parça = `{başlangıç, konum, bitiş}`; `bitiş` başka iş parçacığı tarafından küçültülebilir (kilitli).
  Boşalan bağlantı kalan işi en büyük parçayı seçer; kalan ≥ 2 × en küçük parça (512 KiB, 4 KiB hizalı) ise
  ortadan böler, ikinci yarıyı alır. Kurban bir sonraki okumada yeni `bitiş`'i görür, oraya kadar yazar,
  fazlasını okumadan bağlantıyı bırakır. Prism §4.2 ve AB DM `PartSplitSupport.kt` aynı mantık.
- **Bitti:** `throttle` senaryosunda son %10'da etkin bağlantı sayısı düşmüyor; toplam süre ≤ eşit bölmeden.

### A5. Site başına bağlantı sınırını öğrenme
- **Neden:** OVH testinde SDM çok bağlantıda ısrar etti ve başarısız oldu.
- **Nasıl:** İlk bağlantı başarılıyken ek bağlantı 429/503/403 ya da bağlantı reddi/zaman aşımı alırsa hedef
  bağlantı sayısı o anki etkin sayıya iner; ana makine başına sınır kalıcı kaydedilir (sonraki indirme o sınırdan
  başlar); reddedilen bağlantı üstel beklemeyle sonra yeniden denenir. Tek bağlantı bile açılamıyorsa normal hata.
- **Bitti:** `limit4` senaryosunda 503 sayısı ilk indirmeden sonra ~0; OVH gerçek hat testi **tamamlanıyor**.

### A5b. Bölüm indirmeyi (FFmpeg) ortak bütçeye bağlama
- **Neden:** "Zaman aralığı indir" ağa FFmpeg ile doğrudan çıkıyor; A5'in ana makine bütçesini görmüyor.
  Aynı siteden başka indirme sürerken sınırı aşabilir. (GPT A8+A5 sırasında buldu; A5 dalının kapsamı dışında.)
- **Nasıl:** FFmpeg işi başlamadan önce o ana makineden açacağı akış sayısı kadar (video+ses = 2) bütçe yeri ayırır,
  iş bitince ya da hata verince bırakır. Yer yoksa A5 kuralıyla bekler; bütçe 0 iken bağlantı açılmaz.
- **Bitti:** birim test: sınır 2 olan sitede bir Range indirmesi sürerken bölüm indirme beklemeye geçiyor,
  Range bitince başlıyor; sayaç işten sonra sıfıra dönüyor.

### A6. Yavaş bağlantıyı atıp yeniden açma
- **Neden:** Kötü bir TCP yolu tüm indirmeyi uzatıyor. (Fikir: Mister DM; kendi ölçümleri 14 sn → ~2 sn.)
- **Nasıl:** Bir bağlantı belli süreden sonra diğerlerinin ortancasının çok altındaysa (ör. ¼) ve önemli iş kaldıysa
  kapatılır, işi A4 ile yeniden bölünür.
- **Bitti:** test sunucusuna "her 3. bağlantı yavaş" senaryosu eklenir; süre belirgin kısalır.

### A7. Adres yarışı (RFC 8305)
- **Neden:** Çok IP'li sunucuda ilk adres ölüyse her yeni bağlantı zaman aşımına kadar bekler.
- **Nasıl:** `getaddrinfo` birden çok adres verirse 250 ms arayla kademeli TCP bağlantısı, ilk cevap veren seçilir ve
  bir süre hatırlanır. `requests` için özel `HTTPAdapter`/bağlantı havuzu gerekir.
- **Bitti:** birim test: ilk adres kara delik, ikinci çalışıyor → bağlantı < 1 sn.

### A8. Yeniden deneme sayacı
- **Neden:** `drop` senaryosunda @8 indirme 3 denemede vazgeçiyor.
- **Nasıl:** Sayaç yalnız **ilerlemesiz** ardışık hatalarda artar; bayt gelince sıfırlanır. Geçici hatalar (zaman aşımı,
  reset, 5xx, 429, kısa okuma) üstel bekleme + rastgele sapma (0,5 sn · 2ⁿ, en çok 30 sn). Kalıcı hatalar
  (404, 410, kimlik gerekli, disk dolu, doğrulayıcı uyuşmazlığı) hemen durur. İndirme ancak hiçbir bağlantı
  ilerleyemiyorsa başarısız olur.
- **Bitti:** `drop` senaryosu @8 ve @16 tamamlanıyor, SHA doğru.

### A9. Çökmeye dayanıklı kayıt
- **Önce:** Bugünkü kodda ilerleme kaydının diske yazılmamış veriyi "indi" sayıp saymadığı **kontrol edilecek**
  (henüz bakılmadı). Sonuç kullanıcıya söylenir.
- **Nasıl:** Sıra: veri `fsync` → sonra parça tablosu kaydı (atomik yazma: geçici dosya + `os.replace`); ~2 sn'de bir.
- **Bitti:** indirme ortasında süreç `taskkill /F` ile öldürülür, yeniden açılınca sürer ve SHA doğru.

### A10. Sunucunun bildirdiği hash ile doğrulama
- **Nasıl:** `Digest`/`Repr-Digest`, `Content-MD5`, `x-goog-hash` başlıkları varsa bitince akan hash ile karşılaştır;
  uyuşmazsa "Dosya bozuk indi" + yeniden indir seçeneği. Kullanıcı elle hash da girebilmeli (varsa mevcut alan).
- **Bitti:** test sunucusu yanlış hash bildirince SDM uyarıyor.

### A11. "Web sayfası indi" tespiti
- **Neden:** Giriş/hata sayfası ya da süresi dolmuş link, `.zip` adıyla HTML indiriyor. (Fikir: AB DM `GotAWebPage`.)
- **Nasıl:** Beklenen dosya HTML değilken `Content-Type: text/html` gelirse ya da ilk baytlar `<!DOCTYPE`/`<html` ise
  dur: "Bağlantı dosya yerine bir web sayfası açıyor (giriş gerekebilir)." Kullanıcı HTML'yi bilerek indiriyorsa geçer.
- **Bitti:** HTML dönen link hata veriyor; gerçek `.html` indirmesi çalışıyor.

### A12. Google Drive bağlantıları
- **Nasıl:** `drive.google.com/file/d/<id>/…` ve `open?id=` → `drive.usercontent.google.com/download?id=<id>&export=download`.
  Büyük dosyada gelen "virüs taranamıyor" sayfasındaki formdan (`id`, `confirm`, `uuid` gizli alanları) asıl adres
  alınır. Docs/Sheets/Slides → `export?format=docx|xlsx|pptx`. Sayfa metni değil form yapısı eşlenir.
  (Fikir kaynağı Mister DM `sites/gdrive.rs` açıklaması; **kod okunup kopyalanmaz** — GPL.)
- **Bitti:** küçük dosya, büyük (>100 MB) dosya ve bir Docs belgesi doğru iniyor; erişimsiz dosyada anlaşılır hata.

### A13. Çerezler (1.1.0 kararını tersine çevirir)
- **Kural:** Yalnız tarayıcının **o istekte gerçekten gönderdiği** `Cookie` başlığı aktarılır (eklentide
  `webRequest.onSendHeaders` + `extraHeaders`). Çerez veritabanı okunmaz. Diske, veritabanına, loga, rapora
  yazılmaz; indirme bitince bellekten silinir. Sürdürmede çerez yoksa ve sunucu 401/403 verirse "Sayfayı tarayıcıda
  yenileyin" denir. Farklı alan adına yönlendirmede çerez yalnız kendi alan adına gider.
- **Bitti:** giriş gerektiren bir test sitesinde indirme oluyor; gizli bilgi taraması logda çerez bulmuyor.
- **Bölüşüm (Claude kararı, 7 Kas):** Claude = eklenti (`onSendHeaders` + `extraHeaders` ile yalnız o isteğin `Cookie`
  başlığı, sekme/kare/URL eşleşmesiyle; `storage`'a yazılmaz) + `browser_bridge.py` eklenti uçları (`cookie` alanını
  alır, süreç içi `SecretHeaders` deposuna koyar, isteğe yalnız opak `headers_ref` döner; repr/log maskeli; görev
  bitince/iptalde/silinince ve en geç 24 sa'te bellekten atılır). GPT = motor `headers_ref` ile depodan okur, yalnız
  çerezin ait olduğu alan adına gönderir (yönlendirmede başka alana düşürür), 401/403'te `LINK_EXPIRED`/`AUTH_REQUIRED`
  (`next_action=CHANGE_URL`), DB'ye/loga/hata metnine asla yazmaz. Sıra: sözleşme kabulü → Claude eklenti+depo PR'ı →
  GPT motor kullanımı. `stream_media.StreamSession`'ın "çerezsiz" kuralı yalnız A13 yoluyla gelen ref için gevşer.

## B. Video / müzik

### B1. yt-dlp otomatik güncelleme + deno
> **Değişti (7 Kas, `docs/gpt/2.0.0-claude-cevaplari-2.md`):** ayrı exe yerine süreç içi kütüphane; güncelleme resmi
> zipimport sürümünün SHA doğrulamalı indirilmesiyle. Aşağıdaki "ayrı exe/alt süreç" ayrıntıları bu notla geçersiz.
- **Neden:** yt-dlp bugün paketin içinde Python kütüphanesi (`video_downloader.py`: `import yt_dlp`). YouTube
  değişince video indirme yeni SDM sürümüne kadar bozuk kalıyor.
- **Nasıl:** `yt-dlp.exe` ve `deno.exe` kullanıcı veri klasöründe `tools/` altına iner. İndirme önce etiketi kesinleştirir,
  sonra **aynı etiketin** `SHA2-256SUMS` dosyasıyla doğrular; geçici dosya + atomik değiştirme. Çalışan exe kilitliyse
  `.old` olarak kenara alınır. Günlük kontrol + Ayarlar'da "Şimdi güncelle". yt-dlp alt süreç olarak çalışır
  (`CREATE_NO_WINDOW`, Job Object ile tüm ağacı öldürme). `-J` ile format çözümü, ilerleme `--progress-template` ile.
  Prism `prism-video/README.md` bu işin şartnamesidir.
- **Bitti:** eski yt-dlp kurulu iken açılışta güncellenip doğrulanıyor; değiştirilmiş exe (yanlış SHA) reddediliyor;
  çevrimdışıyken mevcut sürümle çalışıyor.
- **Dikkat:** Paket içindeki ffmpeg mevcut yöntemle kalabilir; yt-dlp kaldırılınca `requirements.txt`, `SDM.spec` ve
  SOURCE-MANIFEST güncellenir. Güncelleyici herkese açık sürüm deposu kuralını bozmaz (yalnız yt-dlp/deno indirir).

### B2. Akış videoları (X, Instagram, Reddit, LinkedIn)
- **Nasıl:** İçerik betiği, fareyle üzerine gelinen videonun ait olduğu gönderinin bağlantısını bulur (kart içindeki
  tekil gönderi linki); uygulama yt-dlp ile çözer (A13 çerezi ile). Bulunamazsa ağdan yakalanan akışa düşer.
- **Bitti:** her sitede akışta 2 farklı gönderi doğru videoyu indiriyor (kullanıcı kendi hesabıyla dener).
- **Dikkat:** Kullanıcı bakım yükünü kabul etti; site yapısı değişince bozulur. Seçiciler tek dosyada toplanır.

### B3. SponsorBlock ve bölümler
- **Nasıl:** yt-dlp `--sponsorblock-mark` (bölüm olarak işaretle) ve `--embed-chapters`; Ayarlar'da kapalı/işaretle/kes.
- **Bitti:** bölümlü bir videoda dosyada bölüm başlıkları görünüyor.

## C. Eklenti

### C1. Yakalamayı `onDeterminingFilename`'e taşıma + Alt ile atlama
- **Neden:** Bugün `downloads.onCreated` → iptal → sil (`extension/background.js` ~108–136); indirme tarayıcıda
  bir an görünüyor.
- **Nasıl:** Chromium'da `onDeterminingFilename` ile Farklı Kaydet'ten önce yakala. Uygulama ulaşılamazsa ya da reddederse
  **indirme tarayıcıda kalır** (bugünkü geri verme davranışı korunur) + simgede kırmızı `!`. İçerik betiği `mousedown`'da
  Alt basılı mı bilgisini gönderir; basılıysa yakalanmaz. `blob:`/`data:` ve POST indirmeleri tarayıcıda kalır.
- **Bitti:** Playwright testi: .zip tıklaması SDM'ye gidiyor, tarayıcı listesinde kalmıyor; Alt+tık tarayıcıda iniyor;
  SDM kapalıyken tarayıcı indiriyor.
- **Dikkat:** Başka indirme yöneticisi eklentisi (IDM vb.) aynı olayı dinler; yalnız biri kazanır — yardım metninde yazılır.

### C2. Sürüklenebilir video düğmesi
- **Nasıl:** Köşe düğmesi (tasarım E12) sürüklenebilir; site başına konum `storage.local`'da. Tam ekranda öğenin içine taşınır.
- **Bitti:** konum sayfa yenilense de korunuyor; klavyeyle de erişilebilir.

### C3. E12 ekleri (kullanıcı onayı 7 Kasım 2026)
- **Neden:** Onaylı E12 taslağında var, eklentide yok; kullanıcı gönderdiğini göremiyor, sayfadaki medyayı bilmiyor.
- **Nerede:** `extension/content.js` (kalite menüsü `#panel`, `choice()`), `extension/background.js` (simge rozeti).
- **Nasıl:** Menü altına iki düğme: "Diğer seçenekler…" = bugünkü `download` isteği (SDM'de seçim penceresi açılır),
  "Sayfayı tara" = bugünkü sayfa tarayıcısı (`scan.js` akışı). Gönderim başarılı olunca köşe düğmesinin altında 2,4 sn
  "SDM'ye gönderildi · <kalite>" balonu (taslak `.sent`, `role="status"`). Sekmede yakalanan medya sayısı
  `chrome.action.setBadgeText` ile (mavi `#1F63D6`, 0 ise boş). Satırdaki boyut (≈ MB) kalır.
- **Bitti:** test_extension'da iki düğme doğru isteği gönderiyor; balon görünüp kayboluyor; stream testinde rozet medya
  sayısını gösteriyor, sekme kapanınca/gezinince sıfırlanıyor. YouTube Music görünümü değişmiyor.
- **Dikkat:** Rozet sayfa adresi/başlığı içermez (yalnız sayı). Yeni izin eklenmez; gerekirse önce kullanıcıya sorulur.

## D. Yeni özellikler

### D1. Torrent
- **Kararlar (kullanıcı):** dağıtma (seed) **hiç yok** — indirme bitince torrent durdurulur, yükleme yalnız indirme
  sırasında protokolün gerektirdiği kadar. Güvenlik duvarı: kurulum yalnız `SDM.exe` için kural ekler.
  Port (Claude kararı): 49152–65535 arası rastgele, ilk açılışta bir kez seçilip saklanır; **UPnP/NAT-PMP kapalı**.
- **Nasıl:** `libtorrent` (python-libtorrent tekerleği; paket boyutu ölçülecek). Magnet ve `.torrent`; dosya seçme
  penceresi; kuyruk ve hız sınırına bağlanır. Tek satır uyarı: "Torrent indirirken dosya başkalarıyla da paylaşılır."
- **Bitti:** yerel bir test sürüsünde (iki istemci) magnet ile indirme tamamlanıyor, bitince yükleme 0'a iniyor.

### D2. Site tarayıcı (sınırlı)
- **Nasıl:** Başlangıç sayfasından en çok 2 seviye, yalnız aynı alan adı, saniyede en çok 2 istek, `robots.txt`'e uyma,
  tür/uzantı/boyut süzgeci; sonuç E6 "Sayfa tarayıcı" ekranında listelenir.
- **Bitti:** yerel test sitesinde 2. seviyedeki dosyalar bulunuyor, 3. seviye ve dış alan adı bulunmuyor.

### D3. Bitince arşivi açma
- **Nasıl:** Ayar: "Arşivleri indirme bitince aç" (varsayılan kapalı). ZIP Python ile; RAR/7z kurulu 7-Zip varsa onunla.
  Çok parçalı arşivde son parça beklenir. Önce ayrı klasöre açılır; **zip-slip** (`../` yolları) engellenir; başarılıysa
  hedefe taşınır. Arşiv silinmez (ayar ile Geri Dönüşüm Kutusu'na).
- **Bitti:** zip-slip içeren test arşivi reddediliyor; çok parçalı RAR açılıyor (7-Zip varsa).

### D4. curl komutuyla indirme
- **Nasıl:** Ekle penceresine yapıştırılan metin `curl '…'` ile başlıyorsa URL, `-H` başlıkları, `-b` çerezi, `-X`, `--data`
  çözülür (shlex). Çerez A13 kuralına uyar (saklanmaz).
- **Bitti:** Chrome "Copy as cURL" çıktısı doğru başlıklarla indiriyor.

### D5. Aynı dosya kontrolü
- **Önce:** SDM'de var mı bakılacak. Yoksa: aynı klasör + aynı ad → "Üzerine yaz / Yeni adla kaydet / İptal".

### D6. Sunucu tarihini dosyaya yazma (isteğe bağlı)
- **Nasıl:** Ayar açıksa bitince `Last-Modified` → `os.utime`.

## E. Kuyruk / düzen

Bugün: `queue_rules.py` 1–30 adlı kuyruk + zamanlama; `database.py` `category` alanı; `utils.py` `CATEGORY_MAP`.

- **E1. Kuyruğa özel hız sınırı:** her kuyruk kendi sınırı; genel sınırla birlikte (indirme → kuyruk → genel token kovası).
  Bitti: iki kuyruk ayrı sınırlarla aynı anda doğru hızda.
- **E2. Kuyruk bitince eylem:** kapat / uyut / kilitle; 30 sn geri sayımlı iptal edilebilir uyarı. Bitti: sahte eylemle test.
- **E3. Yalnız bilgisayar başındayken sınır:** `GetLastInputInfo` ile boşta süresi (ör. 2 dk) → sınır kalkar, dönünce geri gelir.
- **E4. Kategoriye göre klasör:** önce var mı bakılacak; yoksa kategori başına kaydetme klasörü (Ayarlar).
- **E5. Windows Defender taraması:** `MpCmdRun.exe -Scan -ScanType 3 -File <yol>`; `antivirus.py` Kaspersky'nin yanına.
  Çıkış koduna tek başına güvenilmez (mevcut ilke).

## F. Arayüz ve ses

- **F1. Kargo Terminali teması:** 17 onaylı ekran — tuval https://claude.ai/artifact/TzKcRozycVq6KoKStJTMCY.
  Kurallar: Stenwick koyu zemin `#0B0E0D`, mint `#5FC395` menü/başarı, mercan hata, amber duraklatma, SDM mavisi
  `#6AA8FF`; şerit okları imzası (ilerleme çubuğunda hıza bağlı akış); JetBrains Mono rakamlar; açık + koyu.
  **Eski temalar kaldırılır (kullanıcı, 7 Kas):** Atlas, Odak, Pano, Yörünge ve Tkinter görünüm kodu/testleri silinir;
  yalnız Kargo Terminali (Koyu / Açık / Sisteme uy). Kayıtlı `ui_style` değeri ne olursa olsun yeni temaya geçilir; ayar silinmez.
  Geçmiş sol menüye 6. öğe olarak eklenir (ana pencerede de). **Teknoloji: PySide6** (kullanıcı kararı). Tkinter
  kaldırılır. Hareket kuralları ve yardımcıları Stenwick Alerts `alerts_ui/motion.py` ve Relay
  `docs/claude/TASARIM_REHBERI.md` §4–6'dan (QVariantAnimation, OutCubic, 180/160/240 ms, Windows animasyonları
  kapalıysa anında). Ekranlar artifact'taki HTML'den birebir aktarılır; fark çıkarsa kullanıcıya söylenir.
  Ekran görüntüsü yalnız `widget.grab()`. Paket boyutu artışı ölçülüp raporlanır.
- **F1b. Giriş noktası (yeni arayüzü programa bağlama, kapsam çıkarıldı 7 Kas):**
  - **Neden:** 17 Qt ekranı kodlandı ama program hâlâ Tkinter `gui.py` ile açılıyor; ekranlar örnek veriyle çalışıyor.
  - **Nerede:** `main.py` (Tkinter + pystray tepsi, tek örnek, köprü, pano izleyici), `gui.py` (613 satır, motor ↔ arayüz),
    `app_actions.py`; silinecek: Tkinter/tema kodu 33 dosya ≈ 7.440 satır, eski arayüz testleri 37 dosya, `verify.yml`'deki
    Atlas/Odak/Pano/Yörünge önizleme adımları; `requirements*.txt` (+PySide6, pystray kalkar), `SDM.spec`, SOURCE-MANIFEST.
  - **Önkoşul:** `engine_contract.py` taslağı (`claude/2.0.0-contract`, `06d9a8f`, push edilmiş, PR yok) GPT incelemesinden
    geçmeli; arayüz motoru yalnız bu sözleşmeden görür. Uyarlayıcı (bugünkü `DownloadTask` → sözleşme olayları) ortak dosya.
  - **Nasıl (sıra):** (1) sözleşme PR'ı + GPT incelemesi → (2) uyarlayıcı + Qt `main.py` (ui/tray.py, tek örnek, köprü,
    pano) → (3) eski her Tkinter ekranının işlevi Qt karşılığıyla eşleştirilir (liste PR'a yazılır; karşılığı olmayan
    işlev silinmez, kullanıcıya sorulur) → (4) eski kod/testler/CI adımları silinir → (5) paket boyutu ölçülür.
  - **Bitti:** kurulu programda Qt arayüz açılıyor; ekle/başlat/duraklat/sürdür/iptal/bitti/hata gerçek indirmeyle
    çalışıyor; eski `ui_style` değeri ne olursa olsun Kargo açılıyor, ayar silinmiyor; Verify yeşil; boyut farkı raporlu.
  - **Dikkat:** işlev kaybı (eski ekranlardaki her düğme); tepsi ve tek örnek davranışı; kurulum/güncelleme akışı
    (`update_handoff.py`) bozulmamalı; GPT'nin açık PR'larıyla `gui.py`/`requirements` çakışması.
- **F2. Sesler:** Prism `app/public/sounds/*.wav` (kendi betikleriyle sentezlenmiş, MIT). `UPSTREAM-NOTICES.md`'ye
  Prism telif satırı eklenir. Ayarlar'da ses seçimi ve kapatma.

## Eklenmeyecekler
Dil paketleri, FTP, Hugging Face, proxy/NTLM, ayna sunucular, HTTP/2, ZIP önizleme, dönüştürme araçları, Firefox,
uzaktan kontrol, debrid, ağ kartı/VPN kill switch, komut satırı/IDM anahtarları, Android. MCP ve gallery-dl seçilmedi.

## Önerilen sıra
A (motor, önce A9 kontrolü) → B1 → A13 + C1 → B2/B3 → E → D → F2; F1 teknoloji kararıyla paralel. Her motor
adımından sonra ölçüm düzeneği yeniden çalışır.

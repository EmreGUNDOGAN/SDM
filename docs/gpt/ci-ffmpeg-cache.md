# CI — SHA-pinned FFmpeg ZIP önbelleği

## Kararlar

| Kayıt | Karar | Durum |
|---|---|---|
| CI-FFMPEG-CACHE-2026-11-09 | İki Verify işinde exact-SHA ZIP restore/save; hazırlık/SHA kontrolü her durumda, save testlerden önce. | Kullanıcı GPT-6.1 Sol / medium ile onayladı. |

Dal: `codex/ci-ffmpeg-cache`. Taban: güncel main
`0da60426eea59314c196c6e60ec557a8789c8336`.
2.0.1 dalı/worktree'si değiştirilmedi. Uygulama, arayüz, sürüm numarası,
bağımlılıklar, indirme helper'ı, release workflow'u ve yayımlanmış dosyalar aynı.

## Sorun ve davranış

Kullanıcı gyan.dev FFmpeg indirmesinin iki Verify'da HTTP503 verdiğini bildirdi.
Hosted makineler geçicidir; checkout ve yerel runner cache'i tek başına yeterli
değildi. Verify'da engine-and-browser ve windows-ui için yalnız
`build-tools/ffmpeg.zip` saklanır; bütün build/venv/profil veya token dosyaları
cache'e girmez.

Anahtar: `sdm-ffmpeg-${{ runner.os }}-60f467265b1e312373dbcd92200c2618a74850f98d3d078e94296bb3fa2047ba`.
Geniş restore-keys yok. İki işte aynı exact key/path kullanılır. Hazırlık adımı
cache-hit durumunda bile atlanmaz; mevcut fetch yeniden SHA kontrolü yapar.
ZIP doğrulandıktan hemen sonra ayrı save adımı çalışır. Sonraki testin düşmesi
bu kaydı geri almaz; hazırlık başarısızsa save çalışmaz. Test hataları saklanmaz.

Action restore/save, resmi v5 commit'ine sabitlendi:
`caa296126883cff596d87d8935842f9db880ef25`. Node24 için minimum runner2.327.1;
SDM runner dosya metadata'sı2.338.2. Yeni araç/Python paketi kurulmadı.
Kaynak: https://github.com/actions/cache#using-a-combination-of-restore-and-save-actions

## Yerel kanıt

- Önce gerçek YAML parse edilip iki işte restore arandı: eksik adım nedeniyle
  kontrol kırmızı verdi. Değişiklikten sonra restore < prepare < save < tests,
  prepare'ın koşulsuz olması, aynı exact key/path ve save koşulu geçti.
  Yerel validator mevcut PyYAML'i kullandı; projeye bağımlılık eklenmedi.
- `python -m unittest test_package_checks -v`: 21 test geçti. İki yeni regresyon,
  restore edilmiş yerel dosyada SHA kontrolünü ve bozuk dosyanın503durumunda
  kullanılmamasını sınar. İkinci503 birim testinde enjekte edilen hatadır.
- Gerçek114768076bayt ZIP SHA ile doğrulandı; tools/prepare_test_media.py gerçek
  FFmpeg/FFprobe dosyalarını çıkardı ve ikisi `-version` ile çalıştı. Ağ çağrısı
  yasaklanmışken başarılı oldu; sıfır HTTP çağrısı ölçüldü. Rapor
  `build/ffmpeg-cache-proof.json` (ignore edilen yerel kanıt).
- Mevcut yanlış indirme/runner-cache, gerçek anahtar/token/vendor ve frozen
  kaynak kontrolleri korundu. Geçen motor/Qt/tarayıcı tam grupları yerelde
  tekrarlanmadı. Gerçek HTTP/SHA tarayıcı testleri CI'da aynen durur.

## İlk doldurma ve sınırlar

Mevcut SHA-doğrulanmış ZIP ile self-hosted runner'ın
`RUNNER_TOOL_CACHE/sdm-vendor/<SHA>/ffmpeg.zip` deposu ilk kullanıma hazırlanabilir;
mevcut fetch bu yeri zaten doğrulayarak okur. Bu dosya checkout temizliğinin
dışında olmalıdır. Kullanıcı ilk doldurmayı yapar; kaynak veya2.0.1dalı değişmez.

PR cache'i yalnız ilgili PR/ref kapsamında olabilir. Varsayılan dal cache'inin
diğer PR'larca kullanılabilmesi için merge sonrasında main üzerinde bir manuel
Verify ile default-branch cache doldurulur. Runner'ın sıkıştırma aracı/cache
sürümü farklıysa aynı key için ayrı cache varyantları oluşabilir; her biri aynı
ZIP SHA'sını doğrular. Fiili restore/save/cache-hit GitHub loglarıyla denetlenecek;
yerel test bu dış serviste cache-hit gerçekleştiği iddiası değildir.

Cache boşaltılırsa, anahtar değişirse veya cache hizmeti kullanılamazsa ilk
indirme yine gyan.dev'e ihtiyaç duyabilir.503tamamen imkânsız denmez. Birebir
doğrulanmamış mirror, başka FFmpeg build'i veya yeni SHA eklenmedi. Bozuk exact
cache elle silinerek aynı anahtarın yeniden doğrulanmış dosyayla dolması sağlanır;
hash kontrolünü atlamak çözüm değildir.

## Gönderim

Yerel kaynak kapısı geçti:191Python/12JS sözdizimi,398Git dosyasında gizli bilgi/
artifact taraması,397exact index blob,unstaged drift yok,cached whitespace temiz.
Sonrasında yalnız bu belge/manifest güncellendi; uygulama/test/CI tekrar değişmedi.

Çalışma sürerken kullanıcı PR60'ı main'e birleştirdi:9fb5a214981692f7742ebbe4326f7c9400879ee7.
HEAD için `git merge-tree --write-tree origin/main HEAD` çalıştırıldı. Henüz
commit edilmemiş staged değişiklikler ayrıca gerçek Git üç-yollu text merge ile
karşılaştırıldı; yalnız SOURCE-MANIFEST.sha256 çakışıyor. Kod ve workflow'da
çakışma yok. Kullanıcı yerel checkpoint2ff0c91312d0fc7839de9dc39c1c20d5008d7575
commit'ini ve main merge'i başlattı. Yalnız üretilen manifest çözüldü; main'deki
test_file_association test listesi ve iki cache akışı birlikte korundu.
Merge sonrası kaynak kapısı geçti:193Python/12JS,400dosya sır/artifact taraması,
399exact index blob;whitespace/unstaged drift yok. Paket helper'ı ve21testin
dosyası main merge ile değişmediğinden bu grup yeniden çalıştırılmadı.
Son kanıt belgesi/manifest güncellemesi ürün/test/CI değişikliği içermez.
Kullanıcı merge commit'i ve tek push/PR komutunu çalıştıracak. Henüz push/PR/Verify yok.

Commit/push/PR/merge kullanıcıda. Kullanıcı gönderdikten sonra Verify URL/head'i
verilip durulur; sonuç kullanıcı bitişi bildirmeden izlenmez. Setup/yayın yok.

# SDM 2.0.1 — Logo, tarayıcıdan indirme ve torrent bağlantıları

## Yenilikler ve düzeltmeler

- SDM logosu uygulamanın pencere ve görev çubuğu ikonuna bağlandı.
- Tarayıcıdan indirme başlatıldığında SDM penceresinin öne gelmesi düzenlendi.
- Videodaki indirme düğmesi nötr görünüme geçti; kaldırılmış Tk Pano tasarımının eski renk tercihi kullanılmaz.
- **Ayarlar > İndirme** bölümüne SDM'yi `.torrent` dosyaları ve `magnet:` bağlantıları için varsayılan uygulama yapma seçeneği eklendi.
- Bir torrent dosyası veya magnet bağlantısı açıldığında çalışan SDM örneğine aktarılır.
- Kaldırma işlemine SDM'nin dosya ilişkilendirme kayıtlarının temizlenmesi eklendi.
- Verify hazırlığında SHA-256 ile doğrulanan FFmpeg ZIP önbelleği kullanılır; dosya doğrulaması korunur.

## Kullanım notları

Windows mevcut varsayılan uygulama tercihini koruyabilir. Gerekirse açılan Windows Varsayılan Uygulamalar ekranında SDM'yi kullanıcı seçer. Bu işlem yönetici izni istemeyen kullanıcı kayıtlarını kullanır.

Tarayıcı eklentisini klasörden yüklediysen güncelleme sonrasında tarayıcının eklenti sayfasından yeniden yüklemen gerekebilir.

## Doğrulama ve inceleme

Kaynak sürüm hazırlığı, Windows paket doğrulaması ve kurulum ayrı aşamalardır. Kurulumu kullanıcı başlatır; tamamlanmamış paket/kurulum kontrolleri geçmiş gibi sunulmaz.

Kota nedeniyle ek Claude incelemesi yapılmadı. Ölçülmüş bir genel indirme hızı artışı iddiası yoktur.

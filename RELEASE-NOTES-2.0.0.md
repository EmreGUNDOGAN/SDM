# SDM 2.0.0 — Yeni arayüz ve güçlenen indirme motoru

SDM 2.0.0, PySide6 tabanlı açık/koyu arayüzü ve yenilenen indirme motorunu bir araya getirir.

## Öne çıkanlar

- İndirmeyi sürdürürken kaynak değişimi ve örtüşen bayt kontrolü; sunucu sağlıyorsa dosya özeti doğrulaması.
- Doğrudan hedef dosyaya yazma, dinamik parça paylaşımı, ortak köken bağlantı bütçesi ve yeniden deneme yönetimi.
- Kuyruk önceliği, kuyruğa özel hız sınırı, boşta kalınca hız yönetimi ve kuyruk sonu eylemleri.
- Google Drive bağlantıları, torrent indirme, sınırlı site tarama, cURL komutundan indirme ve aynı dosya kontrolü.
- Video zaman aralığı, SponsorBlock/bölüm seçenekleri, tamamlanma sesleri ve indirme sonrası tarama bağlantıları.
- yt-dlp ve deno için doğrulamalı araç güncelleme altyapısı; desteklenen sitelerde gönderiye ait video bağlantısını seçme.

## Bilinen sınırlar

- Torrent indirildikten sonra paylaşım (seed) yapılmaz.
- Video indirme, site erişimine ve kullanılabilir akışlara bağlıdır; her sitede veya korumalı içerikte çalışma garantisi verilmez.
- Sunucu doğrulama özeti göndermiyorsa sunucu özetiyle doğrulama yapıldığı söylenmez. Virüs tarayıcısı yoksa veya tarama hata verirse sonuç “belirsiz”dir.
- Klasörden yüklenen tarayıcı eklentisinde güncelleme sonrasında tarayıcının eklenti sayfasından yeniden yükleme gerekebilir.

## İnceleme notu

Kota nedeniyle ek Claude incelemesi yapılmadı. Bu not, otomatik test ve Windows paketi doğrulamasının yerine geçmez. Ölçülmüş bir genel hız artışı iddiası yoktur.

Kurulum ve mevcut kurulumun güncellenmesi kullanıcı tarafından yapılır.

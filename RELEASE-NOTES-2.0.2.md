# SDM 2.0.2 — Torrent sayfası, hız menüleri ve torrent gönderme düzeltmesi

## Yenilikler ve düzeltmeler

- **Torrent sayfası eklendi.** Torrent indirmeleri artık Kuyruk'tan ayrı sayfada; indirme/gönderme hızı, bağlı ve bilinen eş sayısı, kalan süre ve durum sütunlarıyla listelenir.
- **Torrent gönderme hızındaki sabit 16 KB/s sınırı kaldırıldı.** Torrent indirirken gönderme hızı varsayılan olarak sınırsızdır; istenirse satır menüsünden veya tepsi menüsünden sınır konabilir.
- **Hız menüleri eklendi.** Satır menüsünde "İndirme hızı" ve (torrentlerde) "Gönderme hızı", tepsi menüsünde de aynı iki seçim bulunur; seçim yeniden açıldığında korunur.
- **Arayüz testleri düzeltildi.** Qt testleri kapanışta açık pencereleri kapatıp siliyor; Windows'ta süreç kapanışında oluşan erişim ihlali giderildi (yalnız test altyapısı, uygulama davranışı değişmedi).

## Ölçüm notu

Aynı torrent ve aynı bilgisayarda yapılan yerel ölçümde indirme hızı 0,24 MB/s'den 35 MB/s'ye çıktı (153 eş, gönderme sınırı kaldırılmış hâlde). Bu, torrent mantığındaki "gönderme yapamayan istemciye eşler vermez" davranışının sonucudur; hız yine kullanıcının hattına, eş sayısına ve kaynağa bağlıdır. Genel bir hız garantisi değildir.

## Kullanım notları

Gönderme hızını çok düşük bir sınıra ayarlamak torrent indirme hızını da düşürebilir. Sınırsız bırakmak önerilir. Torrent tamamlandığında SDM paylaşımda kalmaz; gönderme yalnız indirme sürerken yapılır.

## Doğrulama ve inceleme

Verify koşusu yeşildir (`4e031dd`, run 42686038517). Windows paket doğrulaması ve kurulum ayrı aşamalardır; kurulumu kullanıcı başlatır. Ölçülmemiş bir hız kazancı iddiası yoktur.

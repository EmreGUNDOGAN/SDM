# SDM 2.0.9 — Dizi sitelerinde video bulunur ve sesli iner

- **"Video bilgisi alınamadı" düzeldi.** Bazı dizi/film sitelerinin video sunucuları (Cloudflare arkasındakiler) SDM'nin isteğini reddediyordu; SDM artık tarayıcı gibi bağlanır ve videonun kalitelerini görür.
- **Sessiz video düzeldi.** Sesi görüntüden ayrı yayınlayan sitelerde SDM yalnız görüntüyü indiriyordu; artık ses de alınıp videoyla birleştirilir.
- **Video adı korunur.** "Sıfırdan indir" ile yeniden indirilen akış videoları da sayfanın adını taşır ("master [master]" olmaz); adında Windows'un kabul etmediği işaret bulunan sayfalarda ad atılmaz, o işaret temizlenir.

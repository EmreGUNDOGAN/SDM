# SDM 1.1.0 — Her siteden video indirme

- SDM artık tanımadığı sitelerdeki videoları da görür: eklenti sayfanın yüklediği video akışlarını (HLS/DASH ve doğrudan video dosyaları) yakalar. Video çerçeve (iframe) içinde oynasa da çalışır.
- Videonun köşesindeki SDM düğmesi ve sağ tık menüsü bu sitelerde de çıkar; sağ tık yalnız tıklanan çerçevedeki videoyu gösterir.
- Akış parçaları ve küçük dosyalar listeye girmez; gezinince ve sekme kapanınca liste temizlenir.
- Güvenlik: yakalanan akış adresleri yerel ağa ve özel adreslere yönlendirilemez (SSRF koruması). Tarayıcı çerezleri okunmaz; yalnız sayfanın Referer/Origin bilgisi kullanılır.
- Sınır: bu yeni yolda canlı yayın ve videonun bir bölümünü indirme desteklenmez; video tamamı iner.

Kurulumdan sonra tarayıcının eklentiler sayfasında SDM eklentisini bir kez Yeniden yükle ve tüm sitelere erişim iznini onayla; açık sayfaları yenile.

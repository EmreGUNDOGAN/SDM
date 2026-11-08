# F1b · eski Tkinter işlevleri → yeni Qt ekranları (8 Kasım 2026)

Kaynak: `gui.py`, `app_actions.py`, `advanced_actions.py`, `queue_ui.py`, `download_window.py`, `feature_windows.py`,
`batch_dialog.py`, `capture_dialog.py`, `completion_dialog.py`, `update_dialog.py`, `stats_window.py`, `modern_settings.py`.
Kural: karşılığı olmayan işlev silinmez; kullanıcıya sorulur (aşağıda "Karar gerekli").

## Karşılığı var

| Eski işlev | Qt yeri |
|---|---|
| refresh_downloads, select_category | Ana pencere kuyruk + sekme süzgeci (3b) |
| open_add_dialog, add_download_from_dialog, capture_dialog (kalite) | E4 Ekle |
| pause/resume/cancel/delete_selected, open_file/open_folder | Ana pencere satır eylemleri |
| show_download_details, download_window (kopyala, klasör, duraklat) | E2 Ayrıntı paneli |
| open_settings_dialog, apply_settings, modern_settings (8 bölüm, yedek/geri yükle) | E1 Ayarlar |
| preview_appearance, rebuild_appearance | E1 Görünüm (canlı tema) |
| completion_dialog (tara, aç), completed_popup | E7 Tamamlandı |
| update_dialog, check_updates, install_update | E9 Güncelleme |
| stats_window, open_stats, show_speed_graph | E3 İstatistik (+ E2 hız) |
| show_mini_hud | E8 HUD |
| tepsi (main.py TrayManager) | E10 Tepsi |
| batch_dialog (toplu, sayfa tarama) | E6 Sayfa tarayıcı |
| music_request | E5 Müzik |
| on_drop, initialize_drop | E13 boş kuyruk bırakma alanı + ana pencere |
| show_download_error | E13 hata kartları |
| remove_missing_record, finished | E15 Geçmiş (Dosyayı bul / sil) |
| configure_rate, toggle_relax | Ana pencere hız sınırı segmenti + E1 Ağ |
| check_duplicate | D5 (GPT) + E4 uyarısı |
| shutdown_countdown | E1 "Kuyruk bitince uyut" + E2 (E işleri) |

## Karar gerekli (onaylı tasarımda yok)

1. **Sütun seçimi** (`apply_visible_columns`, `show_column_menu`): Kargo ana penceresi sabit sütunlu.
2. **Zamanlanmış kuyruk** (`queue_ui`: tarih/saat seçimi, başlat/durdur): Kargo'da kuyruk zamanlama ekranı yok.
3. **Öncelik değiştirme** (`change_priority`).
4. **Araçlar penceresi** (`feature_windows.build_tools`: bölüm kesme/dönüştürme araçları).
5. **Hash gösterme / yeniden doğrulama** (`show_hash`, `verify_selected`): E2'de yalnız sonuç var, elle doğrulama yok.
6. **Yeniden başlat** (`restart_selected`): satır eylemlerinde yok.

## Karar (kullanıcı, 8 Kasım 2026): 6 işlevin hepsi eklendi

Taslaklar onaylandı (canvas TzKcRozycVq6KoKStJTMCY, "Yeni işlevler N1–N3") ve kodlandı, commit yok:
- N1 `ui/row_menu.py` + `ui/main_window.py`: satır ⋯ / sağ tık menüsü (yeniden başlat, öncelik, hash, kaldır),
  başlıkta sütun seçimi, `HashCard`. 5. madde (hash) ve 6. madde (yeniden başlat) dahil.
- N2 `ui/schedule_dialog.py`: kuyruk zamanlama (kuyruk başlığındaki saat düğmesi).
- N3 `ui/tools_window.py`: Araçlar (kuyruk başlığındaki anahtar düğmesi).
Test: `test_ui_qt_batch6.py` + `test_ui_qt_main.py` geçti. Motor bağlantısı F1b'de `engine_adapter.py` gelince.

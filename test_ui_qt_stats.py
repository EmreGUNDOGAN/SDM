"""2.0.0 PySide6 E3 statistics page: board numbers, own header, range switch, chart/donut/heat/sites/records;
grab() after the chart's 1.1 s draw-in."""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault('SDM_DATA_DIR', tempfile.mkdtemp(prefix='sdm-ui-test-'))
from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from ui import motion, theme  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402
from ui.stats_page import board_demo  # noqa: E402


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else 'dark'
    app = QApplication(sys.argv)
    theme.use(mode)
    theme.load_fonts()
    app.setFont(theme.base_font())
    app.setStyleSheet(theme.qss())
    motion.install()
    w = MainWindow()
    s = w.stats
    s.show_data(board_demo('d30'))
    w.show()
    w.rail.buttons['stats'].click()
    assert w.stack.currentWidget() is s
    assert len(s.chart.data) == 30 and s.sum_label.text().startswith('toplam ')
    assert s.donut.total_text == '1.363' and s.sites.count() == 5 and s.records.count() == 3
    assert len(s.heat.rows) == 7 and len(s.heat.rows[0]) == 24
    s.range_buttons['d7'].click()
    assert len(s.chart.data) == 7 and s.ax[0].text() == '6 gün önce'
    s.range_buttons['d30'].click()
    out = Path('build')
    out.mkdir(exist_ok=True)
    failed = []

    def shoot():
        try:
            w.grab().save(str(out / f'qt-stats-{mode}.png'))
            print(f'PySide6 stats ({mode}): board data, header, ranges, chart/donut/heat/sites/records, grab: OK',
                  flush=True)
        except Exception as e:
            failed.append(e)
        finally:
            app.quit()
    QTimer.singleShot(1800, shoot)
    QTimer.singleShot(15000, app.quit)
    app.exec()
    w.close()
    w.deleteLater()
    app.processEvents()
    del w
    if failed:
        raise failed[0]


if __name__ == '__main__':
    main()

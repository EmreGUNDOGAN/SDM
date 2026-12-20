"""2.0.6 speed limits: one list (Sınırsız, 10, 5, 2 MB/sn) + Özel, a typed value kept exactly."""
import unittest

from ui import limits, page_data


class SpeedLimitTests(unittest.TestCase):
    def test_parse_accepts_turkish_decimals_in_range_only(self):
        self.assertEqual(limits.parse('3,5'), 3.5)
        self.assertEqual(limits.parse(' 12 '), 12.0)
        self.assertEqual(limits.parse('0,5'), 0.5)
        for bad in ('0', '0,4', '1001', 'abc', '', '3,5 MB'):
            self.assertIsNone(limits.parse(bad), bad)

    def test_labels_and_presets(self):
        self.assertEqual([v for v, _ in limits.PRESETS], [0, 10, 5, 2])
        self.assertTrue(all(label == 'Sınırsız' or label.endswith('MB/sn') for _, label in limits.PRESETS))
        self.assertEqual((limits.label(0), limits.label(3.5), limits.fmt(10.0)), ('Sınırsız', '3,5 MB/sn', '10'))

    def test_custom_value_round_trips_through_settings(self):
        values = page_data.settings_values({'speed_limit_kbs': 3500})
        self.assertEqual(values['limit'], 3.5)
        self.assertEqual(page_data.settings_saved(dict(values, limit=7.5), {})['speed_limit_kbs'], 7500)


if __name__ == '__main__':
    unittest.main()

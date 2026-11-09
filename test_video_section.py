import unittest
from video_section import parse_time,validate_section

class SectionTests(unittest.TestCase):
    def test_time_bounds(self):
        self.assertEqual(parse_time('02:00:00'),7200)
        self.assertEqual(parse_time('03:00:00'),10800)
        for text in ('02:99:00','a:b','-1:00'):
            with self.assertRaises(ValueError):parse_time(text)
        for section in ({'start':5,'end':5},{'start':float('nan'),'end':6},{'start':0,'end':20}):
            with self.assertRaises(ValueError):validate_section(section,10)
        self.assertEqual(validate_section({'start':2,'end':4,'exact':True},8)['end'],4)


if __name__=="__main__":unittest.main()

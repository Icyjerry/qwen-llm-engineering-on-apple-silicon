import unittest
from calendar_core import merge_busy


class CalendarTests(unittest.TestCase):
    def test_old_merge(self):
        self.assertEqual(merge_busy([(4, 9), (1, 4), (12, 13)]), [(1, 9), (12, 13)])

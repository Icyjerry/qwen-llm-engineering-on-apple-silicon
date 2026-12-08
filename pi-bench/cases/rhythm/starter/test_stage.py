import unittest
from stage import tap_score


class TutorialStage(unittest.TestCase):
    def test_window_is_inclusive(self):
        self.assertEqual(tap_score(100, 140), 100)
        self.assertEqual(tap_score(100, 141), 0)

import unittest
from tides import render, start_position


class RenderingTests(unittest.TestCase):
    def test_player_overlays_the_start(self):
        rows = ["#S.", "..G"]
        self.assertEqual(start_position(rows), (1, 0))
        self.assertEqual(render(rows, (1, 0)), "#@.\n..G")
        self.assertEqual(rows, ["#S.", "..G"])

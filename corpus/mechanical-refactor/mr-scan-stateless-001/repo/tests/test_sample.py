"""Unit test for sample module."""

import unittest

from src.sample import normalize_amount


class SampleTests(unittest.TestCase):
    def test_clamp(self) -> None:
        self.assertEqual(normalize_amount(-5), 0)
        self.assertEqual(normalize_amount(7), 7)

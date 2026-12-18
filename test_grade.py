from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from grade import LUT_SIZE, build_luts, color_grid, custom_lut, save_cube, STYLES


class LutTests(unittest.TestCase):
    def setUp(self):
        self.grid = color_grid()

    def test_starting_looks(self):
        np.testing.assert_allclose(custom_lut(self.grid, None), self.grid)
        for (_, _, style), (_, _, table) in zip(STYLES, build_luts()):
            np.testing.assert_allclose(custom_lut(self.grid, style), table, atol=1e-14)

    def test_strength_blends_final_grade(self):
        options = dict(contrast=100, saturation=100, warmth=-100, tint=100, fade=100)
        full = custom_lut(self.grid, "warm", **options)
        self.assertTrue(((full >= 0) & (full <= 1)).all())
        for strength in (0, 50):
            result = custom_lut(self.grid, "warm", strength=strength, **options)
            np.testing.assert_allclose(result, self.grid + (full - self.grid) * strength / 100)

    def test_cube_round_trip(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "test.cube"
            save_cube(path, 'Film "A"\nLook', self.grid)
            table = np.loadtxt(path, skiprows=4)
            self.assertEqual(table.shape, (LUT_SIZE ** 3, 3))
            np.testing.assert_allclose(table, self.grid)
            np.testing.assert_array_equal(table[LUT_SIZE - 1], [1, 0, 0])

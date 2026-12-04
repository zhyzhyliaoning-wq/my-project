# -*- coding: utf-8 -*-
import math
import os
import unittest

from zjTiandituTileDownloader import tile_grid

CAPS_PATH = os.path.join(os.path.dirname(__file__), 'data', 'imgmap_capabilities_sample.xml')


class TestTileGrid(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(CAPS_PATH, 'r', encoding='utf-8') as handle:
            cls.xml_text = handle.read()

    def test_parse_default028mm_z18_matrix(self):
        matrices = tile_grid.parse_capabilities(self.xml_text, 'default028mm')
        m18 = matrices[18]
        self.assertEqual(m18.matrix_width, 220820)
        self.assertEqual(m18.matrix_height, 45854)
        self.assertEqual(m18.top_left_corner, (90.0, -180.0))

    def test_matrix_deg_per_pixel_uses_scale_denominator(self):
        matrices = tile_grid.parse_capabilities(self.xml_text, 'default028mm')
        m18 = matrices[18]
        dx, dy = tile_grid.matrix_deg_per_pixel(m18)
        expected = m18.scale_denominator * 0.00028 / 111319.49079327357
        self.assertAlmostEqual(dx, expected)
        self.assertAlmostEqual(dy, expected)

    def test_tile_bbox_uses_matrix_degrees(self):
        matrices = tile_grid.parse_capabilities(self.xml_text, 'default028mm')
        m18 = matrices[18]
        west, south, east, north = tile_grid.tile_bbox(m18, 43561, 218901)
        dx, dy = tile_grid.matrix_deg_per_pixel(m18)
        self.assertAlmostEqual(east - west, dx * m18.tile_width)
        self.assertAlmostEqual(north - south, dy * m18.tile_height)
        self.assertAlmostEqual(west, -180.0 + 218901 * 256 * dx)
        self.assertAlmostEqual(north, 90.0 - 43561 * 256 * dy)

    def test_candidate_range_contains_sample_tile_and_is_clipped(self):
        matrices = tile_grid.parse_capabilities(self.xml_text, 'default028mm')
        m18 = matrices[18]
        bbox = tile_grid.tile_bbox(m18, 43561, 218901)
        min_row, max_row, min_col, max_col = tile_grid.candidate_range(m18, bbox)
        self.assertLessEqual(min_row, 43561)
        self.assertGreaterEqual(max_row, 43561)
        self.assertLessEqual(min_col, 218901)
        self.assertGreaterEqual(max_col, 218901)
        self.assertGreaterEqual(min_row, 0)
        self.assertLess(max_row, m18.matrix_height)
        self.assertGreaterEqual(min_col, 0)
        self.assertLess(max_col, m18.matrix_width)

    def test_build_tile_url_contains_required_params(self):
        url = tile_grid.build_tile_url(18, 43561, 218901)
        self.assertIn('tilematrixset=default028mm', url)
        self.assertIn('TileMatrix=18', url)
        self.assertIn('TileCol=218901', url)
        self.assertIn('TileRow=43561', url)


if __name__ == '__main__':
    unittest.main()

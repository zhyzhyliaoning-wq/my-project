# -*- coding: utf-8 -*-
import csv
import os
import tempfile
import unittest

from zjTiandituTileDownloader import config_constants, utils


class TestUtils(unittest.TestCase):
    def test_sanitize_name_replaces_windows_illegal_characters(self):
        self.assertEqual(
            utils.sanitize_name('A/B:C*D?E"F<G>H|I', 'feature_1'),
            'A_B_C_D_E_F_G_H_I',
        )

    def test_sanitize_name_uses_fallback_when_cleaned_name_is_empty(self):
        self.assertEqual(utils.sanitize_name('  ..  ', 'feature_2'), 'feature_2')

    def test_dedupe_names_appends_sequence_for_duplicates(self):
        self.assertEqual(
            utils.dedupe_names(['区', '区', 'A/B', 'A/B']),
            ['区', '区_1', 'A_B', 'A_B_1'],
        )

    def test_write_csv_report_uses_utf8_bom_and_config_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'report.csv')
            row = {field: '' for field in config_constants.Config.REPORT_FIELDS}
            row['fid'] = 1
            utils.write_csv_report(path, [row])

            with open(path, 'r', encoding='utf-8-sig', newline='') as fh:
                reader = csv.DictReader(fh)
                self.assertEqual(tuple(reader.fieldnames or ()), config_constants.Config.REPORT_FIELDS)
                self.assertEqual(next(reader)['fid'], '1')

            with open(path, 'rb') as fh:
                self.assertTrue(fh.read(3).startswith(b'\xef\xbb\xbf'))


if __name__ == '__main__':
    unittest.main()

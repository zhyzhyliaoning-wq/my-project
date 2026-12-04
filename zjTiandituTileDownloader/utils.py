# -*- coding: utf-8 -*-
"""Small pure-Python utilities shared by the plugin."""
import csv
import re

from .config_constants import Config

_ILLEGAL_WINDOWS_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def sanitize_name(raw, fallback):
    """Return a safe Windows file/folder name derived from ``raw``."""
    text = '' if raw is None else str(raw)
    text = _ILLEGAL_WINDOWS_CHARS.sub('_', text)
    text = text.strip().strip('.')
    return text or fallback


def dedupe_names(names):
    """Append ``_1``, ``_2``, ... to duplicate names in one batch."""
    counts = {}
    result = []
    for raw_name in names:
        name = sanitize_name(raw_name, 'unnamed')
        count = counts.get(name, 0)
        if count == 0:
            final = name
        else:
            candidate = f'{name}_{count}'
            while candidate in counts:
                count += 1
                candidate = f'{name}_{count}'
            final = candidate
        counts[name] = count + 1
        counts[final] = counts.get(final, 1)
        result.append(final)
    return result


def write_csv_report(path, rows):
    """Write the UTF-8-BOM CSV report using the canonical report fields."""
    with open(path, 'w', encoding='utf-8-sig', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(Config.REPORT_FIELDS))
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, '') for field in Config.REPORT_FIELDS})

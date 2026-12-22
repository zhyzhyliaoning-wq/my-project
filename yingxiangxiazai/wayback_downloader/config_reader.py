import os
import re
import yaml

DATE_PATTERN = re.compile(r'^\d{4}-\d{2}-\d{2}$')

DEFAULT_CONFIG = {
    'output_dir': './output',
    'concurrency': 8,
    'retries': 3,
    'timeout': 30,
    'proxy': None,
    'from_date': None,
    'to_date': None,
    'versions': None,
    'shapefile': None,
}


class ConfigError(Exception):
    pass


def read_config(filepath):
    if not os.path.isfile(filepath):
        raise ConfigError(f"Config file not found: {filepath}")

    with open(filepath, 'r', encoding='utf-8') as f:
        raw = yaml.safe_load(f)

    if raw is None:
        raise ConfigError("Config file is empty")

    errors = _validate(raw)
    if errors:
        raise ConfigError("; ".join(errors))

    config = dict(DEFAULT_CONFIG)
    config['bbox'] = [float(v) for v in raw['bbox']]
    config['bbox'] = [
        config['bbox'][0], config['bbox'][1],
        config['bbox'][2], config['bbox'][3],
    ]
    config['level'] = int(raw['level'])
    config['output_dir'] = raw.get('output_dir', DEFAULT_CONFIG['output_dir'])
    config['concurrency'] = int(raw.get('concurrency', DEFAULT_CONFIG['concurrency']))
    config['retries'] = int(raw.get('retries', DEFAULT_CONFIG['retries']))
    config['timeout'] = int(raw.get('timeout', DEFAULT_CONFIG['timeout']))
    config['proxy'] = raw.get('proxy', DEFAULT_CONFIG['proxy'])
    config['from_date'] = raw.get('from_date', DEFAULT_CONFIG['from_date'])
    config['to_date'] = raw.get('to_date', DEFAULT_CONFIG['to_date'])
    config['versions'] = raw.get('versions', DEFAULT_CONFIG['versions'])
    config['shapefile'] = raw.get('shapefile', DEFAULT_CONFIG['shapefile'])

    return config


def _validate(raw):
    errors = []

    if 'bbox' not in raw:
        errors.append("'bbox' is required")
    elif not isinstance(raw['bbox'], list) or len(raw['bbox']) != 4:
        errors.append("'bbox' must be a list of 4 numbers [min_lon, min_lat, max_lon, max_lat]")
    else:
        try:
            [float(v) for v in raw['bbox']]
        except (ValueError, TypeError):
            errors.append("'bbox' values must be numeric")

    if 'level' not in raw:
        errors.append("'level' is required")
    else:
        try:
            lv = int(raw['level'])
            if lv < 0 or lv > 23:
                errors.append("'level' must be between 0 and 23")
        except (ValueError, TypeError):
            errors.append("'level' must be an integer")

    has_from = 'from_date' in raw and raw['from_date'] is not None
    has_to = 'to_date' in raw and raw['to_date'] is not None
    has_versions = 'versions' in raw and raw['versions'] is not None and len(raw['versions']) > 0

    if not has_from and not has_to and not has_versions:
        errors.append("at least one of 'from_date', 'to_date', or 'versions' is required")

    for field_name in ['from_date', 'to_date']:
        val = raw.get(field_name)
        if val is not None:
            if not isinstance(val, str) or not DATE_PATTERN.match(val):
                errors.append(f"'{field_name}' must be in YYYY-MM-DD format, got: {val}")

    if has_versions:
        if not isinstance(raw['versions'], list):
            errors.append("'versions' must be a list")
        elif not all(isinstance(v, str) for v in raw['versions']):
            errors.append("'versions' must be a list of strings")

    if 'concurrency' in raw:
        try:
            c = int(raw['concurrency'])
            if c < 1:
                errors.append("'concurrency' must be >= 1")
        except (ValueError, TypeError):
            errors.append("'concurrency' must be an integer")

    if 'retries' in raw:
        try:
            r = int(raw['retries'])
            if r < 0:
                errors.append("'retries' must be >= 0")
        except (ValueError, TypeError):
            errors.append("'retries' must be an integer")

    if 'timeout' in raw:
        try:
            t = int(raw['timeout'])
            if t < 1:
                errors.append("'timeout' must be >= 1")
        except (ValueError, TypeError):
            errors.append("'timeout' must be an integer")

    if raw.get('shapefile') is not None and not isinstance(raw['shapefile'], str):
        errors.append("'shapefile' must be a path string")

    return errors

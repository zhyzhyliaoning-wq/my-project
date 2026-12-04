# -*- coding: utf-8 -*-
"""Diagnostic: verify the sample tile grid URL returns JPEG magic."""
import sys
import urllib.request

from zjTiandituTileDownloader import config_constants, tile_grid


def main():
    url = tile_grid.build_tile_url(16, 11080, 54534)
    request = urllib.request.Request(url)
    request.add_header('Referer', config_constants.Config.DEFAULT_REFERER)
    request.add_header('User-Agent', config_constants.Config.DEFAULT_USER_AGENT)
    with urllib.request.urlopen(request, timeout=config_constants.Config.DEFAULT_TIMEOUT_SECONDS) as response:
        data = response.read(2)
        content_type = response.headers.get('Content-Type', '')
    ok = data.startswith(b'\xff\xd8') and 'image/jpeg' in content_type
    print('PASS' if ok else 'FAIL', url, data, content_type)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())

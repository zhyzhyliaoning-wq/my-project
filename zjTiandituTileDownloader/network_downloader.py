# -*- coding: utf-8 -*-
"""HTTP downloader for Zhejiang Tianditu JPEG tiles."""
import urllib.request
from dataclasses import dataclass
from typing import Any

_JPEG_MAGIC = b'\xff\xd8'


@dataclass
class DownloadResult:
    ok: bool
    reason: str = ''


def _build_request(url, options):
    request = urllib.request.Request(url)
    request.add_header('Referer', options.referer)
    request.add_header('User-Agent', options.user_agent)
    return request


def download_tile(url, path, options, opener=None):
    """Download one tile to ``path`` with retries and JPEG validation."""
    active_opener = opener or urllib.request.build_opener()
    last_reason = 'unknown error'
    attempts = max(1, int(getattr(options, 'retry_count', 1)))

    for _ in range(attempts):
        request = _build_request(url, options)
        try:
            with active_opener.open(request, timeout=options.timeout_seconds) as response:
                status = getattr(response, 'status', None)
                if status is None:
                    status = getattr(response, 'code', 200)
                if status != 200:
                    last_reason = f'HTTP {status}'
                    continue
                content_type = response.headers.get('Content-Type', '')
                body = response.read()
            if 'image/jpeg' not in content_type.lower():
                last_reason = 'Content-Type is not image/jpeg'
                return DownloadResult(False, last_reason)
            if not body.startswith(_JPEG_MAGIC):
                last_reason = 'response is not JPEG'
                return DownloadResult(False, last_reason)
            with open(path, 'wb') as handle:
                handle.write(body)
            return DownloadResult(True, '')
        except Exception as exc:  # network failures are retryable here
            last_reason = f'{type(exc).__name__}: {exc}'

    return DownloadResult(False, last_reason)

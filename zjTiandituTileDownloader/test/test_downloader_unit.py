# -*- coding: utf-8 -*-
import os
import tempfile
import unittest

from zjTiandituTileDownloader import network_downloader


class FakeResponse:
    def __init__(self, status=200, content_type='image/jpeg', body=b'\xff\xd8fake'):
        self.status = status
        self.headers = {'Content-Type': content_type}
        self._body = body

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class FakeOpener:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def open(self, request, timeout=None):
        self.requests.append((request, timeout))
        item = self.responses[0]
        if len(self.responses) > 1:
            self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class FakeOptions:
    referer = 'https://zhejiang.tianditu.gov.cn/map'
    user_agent = 'Mozilla/5.0 test'
    timeout_seconds = 7.5
    retry_count = 3


class TestDownloader(unittest.TestCase):
    def test_success_saves_jpg_and_sends_headers(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'tile.jpg')
            opener = FakeOpener([FakeResponse(body=b'\xff\xd8jpegdata')])
            result = network_downloader.download_tile(
                'https://example.com/tile', path, FakeOptions(), opener=opener
            )
            self.assertTrue(result.ok)
            self.assertEqual(result.reason, '')
            with open(path, 'rb') as fh:
                self.assertEqual(fh.read(), b'\xff\xd8jpegdata')
            request, timeout = opener.requests[0]
            self.assertEqual(request.get_header('Referer'), FakeOptions.referer)
            self.assertEqual(request.get_header('User-agent'), FakeOptions.user_agent)
            self.assertEqual(timeout, 7.5)

    def test_401_then_success_retries(self):
        with tempfile.TemporaryDirectory() as tmp:
            opener = FakeOpener([FakeResponse(status=401, body=b'no'), FakeResponse()])
            result = network_downloader.download_tile(
                'https://example.com/tile', os.path.join(tmp, 'tile.jpg'), FakeOptions(), opener=opener
            )
            self.assertTrue(result.ok)
            self.assertEqual(len(opener.requests), 2)

    def test_404_fails_after_retries(self):
        with tempfile.TemporaryDirectory() as tmp:
            opener = FakeOpener([FakeResponse(status=404, body=b'') for _ in range(3)])
            result = network_downloader.download_tile(
                'https://example.com/tile', os.path.join(tmp, 'tile.jpg'), FakeOptions(), opener=opener
            )
            self.assertFalse(result.ok)
            self.assertIn('404', result.reason)
            self.assertEqual(len(opener.requests), 3)

    def test_non_jpeg_body_fails_without_saving_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'tile.jpg')
            opener = FakeOpener([FakeResponse(body=b'{"message":"not image"}')])
            result = network_downloader.download_tile(
                'https://example.com/tile', path, FakeOptions(), opener=opener
            )
            self.assertFalse(result.ok)
            self.assertIn('JPEG', result.reason)
            self.assertFalse(os.path.exists(path))


if __name__ == '__main__':
    unittest.main()

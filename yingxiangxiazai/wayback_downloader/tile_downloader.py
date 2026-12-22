import os
import time
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from io import BytesIO

from PIL import Image
import requests
from requests.adapters import HTTPAdapter

SUBDOMAINS = ["wayback", "wayback-a", "wayback-b"]
SUBDOMAIN_COUNT = len(SUBDOMAINS)

# Shared transparent tile for 404/missing
_transparent_tile = None
_transparent_lock = threading.Lock()


def _get_transparent_tile():
    global _transparent_tile
    if _transparent_tile is None:
        with _transparent_lock:
            if _transparent_tile is None:
                img = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
                buf = BytesIO()
                img.save(buf, "PNG")
                _transparent_tile = buf.getvalue()
    return _transparent_tile


def download_tiles(release_num, level, tile_grid, item_url_template,
                   output_dir, concurrency=4, retries=3, timeout=30, proxy=None,
                   tiles=None, progress=True):
    """Download tiles of the grid (or only the given `tiles` list of (col, row))."""
    cache_dir = os.path.join(output_dir, ".cache", str(release_num), str(level))
    os.makedirs(cache_dir, exist_ok=True)

    if tiles is None:
        tiles = list(tile_grid.iter_tiles())
    else:
        tiles = list(tiles)

    total = len(tiles)
    started = time.time()
    report_step = max(1, total // 40)

    completed = 0
    missing = 0
    lock = threading.Lock()

    # Shared session with connection pooling for Keep-Alive reuse across threads.
    # Only session.get() is called inside threads (read-only), so it is thread-safe.
    session = requests.Session()
    session.headers["User-Agent"] = "wayback-downloader/0.1.0"
    adapter = HTTPAdapter(
        pool_connections=SUBDOMAIN_COUNT,
        pool_maxsize=concurrency,
        pool_block=False,
    )
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    if proxy:
        session.proxies["http"] = proxy
        session.proxies["https"] = proxy

    # Split timeout: fast connect, generous read
    conn_to = min(10, timeout)

    def download_one(col, row):
        nonlocal completed, missing
        tile_path = os.path.join(cache_dir, str(col), f"{row}.jpg")
        if os.path.exists(tile_path):
            with lock:
                completed += 1
            return True

        base_url = (item_url_template
                    .replace("{level}", str(level))
                    .replace("{row}", str(row))
                    .replace("{col}", str(col)))

        # Deterministic primary subdomain so load spreads evenly across tiles
        primary_idx = (col + row) % SUBDOMAIN_COUNT

        for attempt in range(retries + 1):
            # Rotate subdomain on each retry
            subdomain = SUBDOMAINS[(primary_idx + attempt) % SUBDOMAIN_COUNT]
            url = base_url.replace(
                "wayback.maptiles.arcgis.com",
                f"{subdomain}.maptiles.arcgis.com",
                1,
            )

            try:
                resp = session.get(url, timeout=(conn_to, timeout))
                if resp.status_code == 200:
                    os.makedirs(os.path.dirname(tile_path), exist_ok=True)
                    with open(tile_path, "wb") as f:
                        f.write(resp.content)
                    with lock:
                        completed += 1
                    return True
                elif resp.status_code == 404:
                    with lock:
                        missing += 1
                        completed += 1
                    return False
                else:
                    if attempt < retries:
                        time.sleep(2 ** attempt)
            except requests.RequestException:
                if attempt < retries:
                    time.sleep(2 ** attempt)
        with lock:
            missing += 1
            completed += 1
        return False

    with ThreadPoolExecutor(max_workers=concurrency) as executor:
        futures = {
            executor.submit(download_one, col, row): (col, row)
            for col, row in tiles
        }
        done = 0
        for future in as_completed(futures):
            try:
                future.result()
            except Exception:
                with lock:
                    missing += 1
                    completed += 1
            done += 1
            if progress and (done % report_step == 0 or done == total):
                elapsed = time.time() - started
                rate = done / elapsed if elapsed > 0 else 0
                print(
                    "  [download] %d/%d tiles (%.1f%%), missing=%d, %.1f tiles/s, %.0fs elapsed" % (
                        done, total, done * 100.0 / max(total, 1), missing, rate, elapsed),
                    flush=True,
                )

    session.close()

    return cache_dir, missing

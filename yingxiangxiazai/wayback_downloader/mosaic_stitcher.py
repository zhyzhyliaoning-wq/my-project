"""Block-wise streaming mosaic stitcher for large tile grids.

The original tiff_stitcher builds one VRT with a SimpleSource per tile, which
does not scale to hundreds of thousands of tiles (minutes to hours and a huge
XML).  This module streams the mosaic block by block straight into a tiled
GeoTIFF, which keeps memory usage flat regardless of the raster size.
"""
import os
import time

import numpy as np
from PIL import Image
from osgeo import gdal, osr

TILE_SIZE = 256
ORIGIN_X = -20037508.342789244
ORIGIN_Y = 20037508.342789244


def stitch_tiles_blockwise(tile_dir, level, tile_grid, output_path,
                           block_size=512, compress="JPEG", jpeg_quality=90,
                           missing_value=0, progress_every=2000):
    """Assemble downloaded 256x256 tiles into one GeoTIFF.

    Tiles that do not exist in tile_dir are written as `missing_value`.
    """
    if block_size % TILE_SIZE != 0:
        raise ValueError("block_size must be a multiple of 256")

    resolution = ORIGIN_Y * 2 / (TILE_SIZE * (1 << level))
    x_min = ORIGIN_X + tile_grid.min_col * TILE_SIZE * resolution
    y_max = ORIGIN_Y - tile_grid.min_row * TILE_SIZE * resolution

    width = tile_grid.col_count * TILE_SIZE
    height = tile_grid.row_count * TILE_SIZE

    options = [
        "TILED=YES",
        "BLOCKXSIZE=%d" % block_size,
        "BLOCKYSIZE=%d" % block_size,
        "BIGTIFF=YES",
    ]
    if compress:
        options.append("COMPRESS=%s" % compress)
    if compress == "JPEG":
        options.append("JPEG_QUALITY=%d" % jpeg_quality)
        options.append("PHOTOMETRIC=YCBCR")

    driver = gdal.GetDriverByName("GTiff")
    if os.path.exists(output_path):
        driver.Delete(output_path)
    ds = driver.Create(output_path, width, height, 3, gdal.GDT_Byte, options=options)
    if ds is None:
        raise RuntimeError("Cannot create output GeoTIFF: %s" % output_path)

    ds.SetGeoTransform((x_min, resolution, 0.0, y_max, 0.0, -resolution))
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(3857)
    ds.SetProjection(srs.ExportToWkt())

    bands = [ds.GetRasterBand(i + 1) for i in range(3)]

    n_by = (height + block_size - 1) // block_size
    n_bx = (width + block_size - 1) // block_size
    total_blocks = n_by * n_bx

    t0 = time.time()
    done = 0
    data_blocks = 0
    tile_reads = 0
    tile_missing = 0

    for by in range(0, height, block_size):
        bh = min(block_size, height - by)
        for bx in range(0, width, block_size):
            bw = min(block_size, width - bx)

            block = np.full((bh, bw, 3), missing_value, dtype=np.uint8)
            has_data = False

            first_tc = tile_grid.min_col + bx // TILE_SIZE
            last_tc = tile_grid.min_col + (bx + bw - 1) // TILE_SIZE
            first_tr = tile_grid.min_row + by // TILE_SIZE
            last_tr = tile_grid.min_row + (by + bh - 1) // TILE_SIZE

            for tr in range(first_tr, last_tr + 1):
                for tc in range(first_tc, last_tc + 1):
                    tile_path = os.path.join(tile_dir, str(tc), "%d.jpg" % tr)
                    if not os.path.isfile(tile_path):
                        tile_missing += 1
                        continue
                    with Image.open(tile_path) as im:
                        arr = np.asarray(im.convert("RGB"))
                    tile_reads += 1
                    has_data = True
                    x0 = (tc - tile_grid.min_col) * TILE_SIZE - bx
                    y0 = (tr - tile_grid.min_row) * TILE_SIZE - by
                    hh = min(TILE_SIZE, bh - y0)
                    ww = min(TILE_SIZE, bw - x0)
                    block[y0:y0 + hh, x0:x0 + ww] = arr[:hh, :ww]

            if has_data:
                data_blocks += 1

            for b in range(3):
                bands[b].WriteRaster(
                    bx, by, bw, bh,
                    block[:, :, b].tobytes(),
                    buf_type=gdal.GDT_Byte,
                )

            done += 1
            if progress_every and (done % progress_every == 0 or done == total_blocks):
                elapsed = time.time() - t0
                rate = done / elapsed if elapsed > 0 else 0
                eta = (total_blocks - done) / rate if rate > 0 else 0
                print(
                    "  [stitch] blocks %d/%d (%.1f%%), tile reads %d, elapsed %.0fs, "
                    "ETA %.0fs" % (
                        done, total_blocks, done * 100.0 / total_blocks,
                        tile_reads, elapsed, eta),
                    flush=True,
                )

    ds.FlushCache()
    ds = None

    size_gb = os.path.getsize(output_path) / 1e9
    print(
        "  [stitch] done: %s (%.2f GB, %dx%d px, %.1fs, tile reads %d, missing tiles %d)" % (
            output_path, size_gb, width, height, time.time() - t0,
            tile_reads, tile_missing),
        flush=True,
    )
    return output_path

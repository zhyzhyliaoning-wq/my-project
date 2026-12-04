# -*- coding: utf-8 -*-
"""Diagnostic: verify GDAL VRT + Translate produces a rectangular GeoTIFF."""
import os
import sys
import tempfile

from osgeo import gdal

from zjTiandituTileDownloader import gdal_mosaic, tile_grid


def make_sample_jpg(path, color):
    driver = gdal.GetDriverByName('MEM')
    ds = driver.Create('', 256, 256, 3, gdal.GDT_Byte)
    for band_index in range(1, 4):
        ds.GetRasterBand(band_index).Fill(color[band_index - 1])
    jpeg = gdal.GetDriverByName('JPEG')
    jpeg.CreateCopy(path, ds, options=['QUALITY=90'])
    ds = None


def main():
    caps_path = os.path.join(os.path.dirname(__file__), 'data', 'imgmap_capabilities_sample.xml')
    with open(caps_path, 'r', encoding='utf-8') as handle:
        matrices = tile_grid.parse_capabilities(handle.read(), 'default028mm')
    matrix = matrices[18]

    with tempfile.TemporaryDirectory() as tmp:
        tiles = {}
        for row in range(10, 12):
            for col in range(20, 22):
                path = os.path.join(tmp, f'{row}_{col}.jpg')
                make_sample_jpg(path, (row * 40, col * 30, 100))
                tiles[(row, col)] = path

        vrt_path = os.path.join(tmp, 'mosaic.vrt')
        tif_path = os.path.join(tmp, 'mosaic.tif')
        gdal_mosaic.build_vrt(vrt_path, tiles, matrix, 10, 11, 20, 21)
        gdal_mosaic.translate_to_geotiff(vrt_path, tif_path)

        ds = gdal.Open(tif_path)
        checks = [
            ('size', ds.RasterXSize == 512 and ds.RasterYSize == 512),
            ('bands', ds.RasterCount == 3),
            ('geotransform', ds.GetGeoTransform()[1] > 0 and ds.GetGeoTransform()[5] < 0),
        ]
        ds = None
        for name, ok in checks:
            print('PASS' if ok else 'FAIL', name)
        return 0 if all(ok for _, ok in checks) else 1


if __name__ == '__main__':
    sys.exit(main())

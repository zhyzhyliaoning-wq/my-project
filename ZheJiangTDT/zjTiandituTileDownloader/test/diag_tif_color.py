# -*- coding: utf-8 -*-
"""Diagnostic: inspect color interpretation and pixel values of mosaicked TIF."""
import os
import sys
import tempfile

from osgeo import gdal

from zjTiandituTileDownloader import gdal_mosaic, tile_grid


def main():
    caps_path = os.path.join(os.path.dirname(__file__), 'data', 'imgmap_capabilities_sample.xml')
    with open(caps_path, 'r', encoding='utf-8') as handle:
        matrix = tile_grid.parse_capabilities(handle.read(), 'default028mm')[18]
    with tempfile.TemporaryDirectory() as tmp:
        jpg = os.path.join(tmp, 'src.jpg')
        mem = gdal.GetDriverByName('MEM').Create('', 256, 256, 3, gdal.GDT_Byte)
        for band, value in ((1, 220), (2, 30), (3, 40)):
            mem.GetRasterBand(band).Fill(value)
        gdal.GetDriverByName('JPEG').CreateCopy(jpg, mem)

        vrt = os.path.join(tmp, 'a.vrt')
        tif = os.path.join(tmp, 'a.tif')
        gdal_mosaic.build_vrt(vrt, {(0, 0): jpg}, matrix, 0, 0, 0, 0)
        gdal_mosaic.translate_to_geotiff(vrt, tif)

        ds = gdal.Open(tif)
        info = []
        for band in range(1, 4):
            raster_band = ds.GetRasterBand(band)
            info.append((
                gdal.GetDataTypeName(raster_band.DataType),
                gdal.GetColorInterpretationName(raster_band.GetColorInterpretation()),
                int(raster_band.ReadAsArray()[100, 100]),
            ))
        ds = None
        print('BANDS', info)
        print('VRT_HEAD')
        with open(vrt, 'r', encoding='utf-8') as handle:
            print(handle.read()[:800])
        ok = (
            info[0][1] == 'Red' and info[1][1] == 'Green' and info[2][1] == 'Blue'
            and info[0][2] > 200 and info[1][2] < 60 and info[2][2] < 60
            and len({item[2] for item in info}) == 3
        )
        print('PASS' if ok else 'FAIL', 'RGB_VALUES')
        return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())

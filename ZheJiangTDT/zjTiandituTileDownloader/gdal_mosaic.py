# -*- coding: utf-8 -*-
"""GDAL adapter for mosaicking local JPEG tiles into a GeoTIFF."""
import os
from typing import Dict, Tuple

from osgeo import gdal
from xml.sax.saxutils import escape

from .tile_grid import matrix_deg_per_pixel, tile_bbox

_SRS_WKT = (
    'GEOGCS["China Geodetic Coordinate System 2000",'
    'DATUM["China_2000",SPHEROID["CGCS2000",6378137,298.257222101]],'
    'PRIMEM["Greenwich",0],UNIT["degree",0.0174532925199433]]'
)


def _write_vrt_xml(vrt_path, tiles, matrix, min_row, max_row, min_col, max_col):
    dx, dy = matrix_deg_per_pixel(matrix)
    origin_west, _, _, origin_north = tile_bbox(matrix, min_row, min_col)
    width = (max_col - min_col + 1) * matrix.tile_width
    height = (max_row - min_row + 1) * matrix.tile_height
    geotransform = (origin_west, dx, 0.0, origin_north, 0.0, -dy)

    xml = [
        '<VRTDataset rasterXSize="{0}" rasterYSize="{1}">'.format(width, height),
        f'  <SRS>{_SRS_WKT}</SRS>',
        '  <GeoTransform>{0:.17g}, {1:.17g}, {2:.17g}, {3:.17g}, {4:.17g}, {5:.17g}</GeoTransform>'.format(*geotransform),
    ]
    for band, color in enumerate(('Red', 'Green', 'Blue'), start=1):
        xml.append(f'  <VRTRasterBand dataType="Byte" band="{band}" colorInterp="{color}">')
        for (row, col), path in sorted(tiles.items()):
            if not (min_row <= row <= max_row and min_col <= col <= max_col):
                continue
            x_off = (col - min_col) * matrix.tile_width
            y_off = (row - min_row) * matrix.tile_height
            xml.extend([
                '    <SimpleSource>',
                f'      <SourceFilename relativeToVRT="0">{escape(str(path))}</SourceFilename>',
                f'      <SourceBand>{band}</SourceBand>',
                f'      <SrcRect xOff="0" yOff="0" xSize="{matrix.tile_width}" ySize="{matrix.tile_height}"/>',
                f'      <DstRect xOff="{x_off}" yOff="{y_off}" xSize="{matrix.tile_width}" ySize="{matrix.tile_height}"/>',
                '    </SimpleSource>',
            ])
        xml.append('  </VRTRasterBand>')
    xml.append('</VRTDataset>')

    with open(vrt_path, 'w', encoding='utf-8') as handle:
        handle.write('\n'.join(xml))


def build_vrt(vrt_path, jpg_paths_by_tile, matrix, min_row, max_row, min_col, max_col):
    """Write a VRT mosaic from JPEG tiles and return its path."""
    _write_vrt_xml(vrt_path, jpg_paths_by_tile, matrix, min_row, max_row, min_col, max_col)
    dataset = gdal.Open(vrt_path)
    if dataset is None:
        raise RuntimeError(f'Failed to open VRT: {vrt_path}')
    dataset = None
    return vrt_path


def translate_to_geotiff(vrt_path, tif_path):
    """Translate a VRT into a Deflate-compressed RGB GeoTIFF."""
    options = gdal.TranslateOptions(
        format='GTiff',
        creationOptions=['COMPRESS=DEFLATE', 'PHOTOMETRIC=RGB'],
    )
    dataset = gdal.Translate(tif_path, vrt_path, options=options)
    if dataset is None:
        raise RuntimeError(f'Failed to translate GeoTIFF: {tif_path}')
    dataset = None
    return tif_path

"""Shapefile driven tile filtering for wayback_downloader.

Reads an ESRI polygon shapefile (.shp, WGS84 lon/lat) with a small pure-Python
parser and keeps only the tile grid cells that intersect the polygon.
"""
import struct

import numpy as np
import shapely
from pyproj import Transformer
from shapely.geometry import Polygon
from shapely.ops import unary_union

from .tile_calculator import (
    TILE_SIZE,
    ORIGIN_X,
    ORIGIN_Y,
    _resolution_at_level,
)


class ShapefileError(Exception):
    pass


def read_shapefile_rings(shp_path):
    """Parse polygon records of an ESRI .shp file.

    Returns a list of rings; each ring is a list of (x, y) tuples.
    """
    try:
        f = open(shp_path, 'rb')
    except OSError as e:
        raise ShapefileError(f"Cannot open shapefile: {shp_path} ({e})")

    with f:
        header = f.read(100)
        if len(header) < 100:
            raise ShapefileError(f"Not a valid shapefile (short header): {shp_path}")

        file_code = struct.unpack('>i', header[0:4])[0]
        if file_code != 9994:
            raise ShapefileError(f"Not a valid shapefile (bad magic): {shp_path}")

        file_len = struct.unpack('>i', header[24:28])[0] * 2
        shape_type = struct.unpack('<i', header[32:36])[0]
        if shape_type not in (5, 15, 25):
            raise ShapefileError(
                f"Unsupported shape type {shape_type} (need Polygon/PolygonZ/PolygonM)"
            )

        rings = []
        while f.tell() < file_len:
            rec_hdr = f.read(8)
            if len(rec_hdr) < 8:
                break
            _rec_num, content_words = struct.unpack('>ii', rec_hdr)
            content = f.read(content_words * 2)
            if len(content) < 44:
                continue
            st = struct.unpack('<i', content[0:4])[0]
            if st == 0:  # null shape
                continue
            if st not in (5, 15, 25):
                raise ShapefileError(f"Unsupported record shape type {st}")
            nparts, npts = struct.unpack('<ii', content[36:44])
            parts = struct.unpack('<%di' % nparts, content[44:44 + 4 * nparts])
            pts_off = 44 + 4 * nparts
            pts = [
                struct.unpack('<2d', content[pts_off + 16 * i: pts_off + 16 * i + 16])
                for i in range(npts)
            ]
            bounds = list(parts) + [npts]
            for i in range(nparts):
                rings.append(pts[bounds[i]:bounds[i + 1]])
        return rings


def shapefile_to_geometry(shp_path, src_crs="EPSG:4326", dst_crs="EPSG:3857"):
    """Read polygon shapefile and return a shapely geometry in dst_crs."""
    rings = read_shapefile_rings(shp_path)
    if not rings:
        raise ShapefileError(f"No polygon rings found in {shp_path}")

    transformer = Transformer.from_crs(src_crs, dst_crs, always_xy=True)
    polys = []
    for ring in rings:
        if len(ring) < 3:
            continue
        xs, ys = transformer.transform([p[0] for p in ring], [p[1] for p in ring])
        poly = Polygon(zip(xs, ys)).buffer(0)
        if not poly.is_empty:
            polys.append(poly)
    if not polys:
        raise ShapefileError(f"No valid polygons in {shp_path}")
    return unary_union(polys)


def filter_tile_grid(tile_grid, geom):
    """Return the list of (col, row) tiles of tile_grid intersecting geom."""
    resolution = _resolution_at_level(tile_grid.level)
    tile_span = TILE_SIZE * resolution

    cols = np.arange(tile_grid.min_col, tile_grid.max_col + 1, dtype=np.float64)
    x_left = ORIGIN_X + cols * tile_span
    x_right = x_left + tile_span

    tiles = []
    for row in range(tile_grid.min_row, tile_grid.max_row + 1):
        y_top = ORIGIN_Y - row * tile_span
        y_bottom = y_top - tile_span
        boxes = shapely.box(x_left, y_bottom, x_right, y_top)
        hit = shapely.intersects(geom, boxes)
        for i in np.nonzero(hit)[0]:
            tiles.append((int(cols[i]), int(row)))
    return tiles

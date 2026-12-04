# -*- coding: utf-8 -*-
"""Pure tile-grid algorithms for the Zhejiang Tianditu WMTS service."""
import math
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Dict, Tuple

from .config_constants import Config

_WMTS_NS = 'http://www.opengis.net/wmts/1.0'
_OWS_NS = 'http://www.opengis.net/ows/1.1'
_NS = {'wmts': _WMTS_NS, 'ows': _OWS_NS}


@dataclass(frozen=True)
class TileMatrix:
    identifier: int
    scale_denominator: float
    top_left_corner: Tuple[float, float]
    matrix_width: int
    matrix_height: int
    tile_width: int
    tile_height: int


@dataclass(frozen=True)
class TileRef:
    row: int
    col: int
    west: float
    south: float
    east: float
    north: float


def _text(element, path):
    found = element.find(path, _NS)
    if found is None:
        local_name = path.split(':', 1)[-1]
        found = element.find(f'wmts:{local_name}', _NS)
    if found is None:
        found = element.find(f'{{{_WMTS_NS}}}{path.split(":", 1)[-1]}')
    if found is None or found.text is None:
        raise ValueError(f'Missing XML element: {path}')
    return found.text.strip()


def parse_capabilities(xml_text, tile_matrix_set):
    """Parse one TileMatrixSet from WMTS Capabilities XML."""
    root = ET.fromstring(xml_text)
    for tms in root.findall('.//wmts:TileMatrixSet', _NS):
        identifier_element = tms.find('ows:Identifier', _NS)
        if identifier_element is None or identifier_element.text is None:
            continue
        identifier = identifier_element.text.strip()
        if identifier != tile_matrix_set:
            continue
        matrices = {}
        for matrix in tms.findall('wmts:TileMatrix', _NS):
            z = int(_text(matrix, 'ows:Identifier'))
            # Capabilities order is lon lat (x y); store as (lat, lon) because
            # tile_bbox uses [1] as lon origin and [0] as lat origin.
            corner = _text(matrix, 'TopLeftCorner').split()
            matrices[z] = TileMatrix(
                identifier=z,
                scale_denominator=float(_text(matrix, 'ScaleDenominator')),
                top_left_corner=(float(corner[0]), float(corner[1])),
                matrix_width=int(_text(matrix, 'MatrixWidth')),
                matrix_height=int(_text(matrix, 'MatrixHeight')),
                tile_width=int(_text(matrix, 'TileWidth')),
                tile_height=int(_text(matrix, 'TileHeight')),
            )
        return matrices
    raise ValueError(f'TileMatrixSet not found: {tile_matrix_set}')


_EQUATORIAL_METERS_PER_DEGREE = 111319.49079327357


def matrix_deg_per_pixel(matrix):
    """Return degrees per pixel derived from the WMTS scale denominator."""
    deg = matrix.scale_denominator * 0.00028 / _EQUATORIAL_METERS_PER_DEGREE
    return deg, deg


def tile_bbox(matrix, row, col):
    """Return (west, south, east, north) for one tile."""
    dx, dy = matrix_deg_per_pixel(matrix)
    west = matrix.top_left_corner[1] + col * matrix.tile_width * dx
    east = west + matrix.tile_width * dx
    north = matrix.top_left_corner[0] - row * matrix.tile_height * dy
    south = north - matrix.tile_height * dy
    return west, south, east, north


def candidate_range(matrix, bbox):
    """Return clipped (min_row, max_row, min_col, max_col) covering bbox."""
    west, south, east, north = bbox
    dx, dy = matrix_deg_per_pixel(matrix)
    origin_lon = matrix.top_left_corner[1]
    origin_lat = matrix.top_left_corner[0]

    min_col = math.floor((west - origin_lon) / (dx * matrix.tile_width))
    max_col = math.ceil((east - origin_lon) / (dx * matrix.tile_width)) - 1
    min_row = math.floor((origin_lat - north) / (dy * matrix.tile_height))
    max_row = math.ceil((origin_lat - south) / (dy * matrix.tile_height)) - 1

    min_row = max(0, min_row)
    max_row = min(matrix.matrix_height - 1, max_row)
    min_col = max(0, min_col)
    max_col = min(matrix.matrix_width - 1, max_col)
    return min_row, max_row, min_col, max_col


def build_tile_url(z, row, col):
    """Build the KVP GetTile URL with exact parameter names."""
    return f'{Config.WMTS_BASE_URL}&TileMatrix={z}&TileCol={col}&TileRow={row}'

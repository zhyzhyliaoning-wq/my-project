import math
import pyproj

TILE_SIZE = 256
ORIGIN_X = -20037508.342789244
ORIGIN_Y = 20037508.342789244
MAX_LAT = 85.0511287798066
MIN_LAT = -85.0511287798066

_transformer = pyproj.Transformer.from_crs(
    "EPSG:4326", "EPSG:3857", always_xy=True
)


class TileGrid:
    def __init__(self, min_col, max_col, min_row, max_row, level):
        self.min_col = min_col
        self.max_col = max_col
        self.min_row = min_row
        self.max_row = max_row
        self.level = level

    @property
    def col_count(self):
        return self.max_col - self.min_col + 1

    @property
    def row_count(self):
        return self.max_row - self.min_row + 1

    @property
    def tile_count(self):
        return self.col_count * self.row_count

    def iter_tiles(self):
        for col in range(self.min_col, self.max_col + 1):
            for row in range(self.min_row, self.max_row + 1):
                yield (col, row)

    def __repr__(self):
        return (f"TileGrid(level={self.level}, cols={self.min_col}..{self.max_col}, "
                f"rows={self.min_row}..{self.max_row}, tiles={self.tile_count})")


class AntimeridianError(Exception):
    pass


def compute_tile_grid(bbox, level):
    min_lon, min_lat, max_lon, max_lat = bbox

    if min_lon > max_lon:
        raise AntimeridianError("Bbox crosses antimeridian (min_lon > max_lon). Not supported.")

    min_lat = max(min_lat, MIN_LAT)
    max_lat = min(max_lat, MAX_LAT)

    x_min, y_max = _lonlat_to_meters(min_lon, max_lat)
    x_max, y_min = _lonlat_to_meters(max_lon, min_lat)

    resolution = _resolution_at_level(level)

    min_col = int(math.floor((x_min - ORIGIN_X) / (TILE_SIZE * resolution)))
    max_col = int(math.floor((x_max - ORIGIN_X) / (TILE_SIZE * resolution)))
    min_row = int(math.floor((ORIGIN_Y - y_max) / (TILE_SIZE * resolution)))
    max_row = int(math.floor((ORIGIN_Y - y_min) / (TILE_SIZE * resolution)))

    max_tile = (1 << level) - 1
    min_col = max(0, min(min_col, max_tile))
    max_col = max(0, min(max_col, max_tile))
    min_row = max(0, min(min_row, max_tile))
    max_row = max(0, min(max_row, max_tile))

    return TileGrid(min_col, max_col, min_row, max_row, level)


def _lonlat_to_meters(lon, lat):
    x, y = _transformer.transform(lon, lat)
    return x, y


def _resolution_at_level(level):
    return ORIGIN_Y * 2 / (TILE_SIZE * (1 << level))


def tile_bounds_meters(col, row, level):
    resolution = _resolution_at_level(level)
    x_min = ORIGIN_X + col * TILE_SIZE * resolution
    y_max = ORIGIN_Y - row * TILE_SIZE * resolution
    x_max = x_min + TILE_SIZE * resolution
    y_min = y_max - TILE_SIZE * resolution
    return x_min, y_min, x_max, y_max

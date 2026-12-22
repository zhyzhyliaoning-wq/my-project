import os
import glob

from osgeo import gdal, osr

TILE_SIZE = 256
ORIGIN_X = -20037508.342789244
ORIGIN_Y = 20037508.342789244


def stitch_tiles(tile_dir, level, tile_grid, output_path):
    resolution = ORIGIN_Y * 2 / (TILE_SIZE * (1 << level))

    x_min = ORIGIN_X + tile_grid.min_col * TILE_SIZE * resolution
    y_max = ORIGIN_Y - tile_grid.min_row * TILE_SIZE * resolution

    total_cols = tile_grid.col_count
    total_rows = tile_grid.row_count
    if total_cols < 1 or total_rows < 1:
        raise ValueError(f"Tile grid has zero area: {tile_grid}")

    img_width = total_cols * TILE_SIZE
    img_height = total_rows * TILE_SIZE

    vrt_path = output_path + ".vrt"
    try:
        _build_vrt(tile_dir, vrt_path, tile_grid, x_min, y_max, resolution,
                   img_width, img_height)
        _translate_to_geotiff(vrt_path, output_path, img_width, img_height)
    finally:
        if os.path.exists(vrt_path):
            gdal.Unlink(vrt_path)
        _clean_vrt_aux(output_path)


def _build_vrt(tile_dir, vrt_path, tile_grid, x_min, y_max, resolution,
               img_width, img_height):
    """Build a VRT with explicit per-tile positioning for ungeoreferenced source JPEGs."""
    input_files = glob.glob(os.path.join(tile_dir, "**", "*.jpg"), recursive=True)
    input_files.sort()

    # Determine the number of bands from the first tile
    if not input_files:
        raise ValueError(f"No tile files found in {tile_dir}")

    first_ds = gdal.Open(input_files[0])
    if first_ds is None:
        raise ValueError(f"Cannot open tile: {input_files[0]}")
    band_count = first_ds.RasterCount
    first_ds = None

    # GeoTransform: top-left X, pixel width, rotation 0, top-left Y, rotation 0, pixel height (negative)
    geo_transform = (x_min, resolution, 0.0, y_max, 0.0, -resolution)

    # Build VRT XML manually
    lines = []
    lines.append('<VRTDataset rasterXSize="{}" rasterYSize="{}">'.format(img_width, img_height))

    # SRS
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(3857)
    lines.append('  <SRS>{}</SRS>'.format(srs.ExportToWkt()))

    # GeoTransform
    lines.append('  <GeoTransform>{}, {}, {}, {}, {}, {}</GeoTransform>'.format(
        geo_transform[0], geo_transform[1], geo_transform[2],
        geo_transform[3], geo_transform[4], geo_transform[5]))

    # Build mapping from (col, row) to file path
    tile_map = {}
    for fpath in input_files:
        fpath_norm = os.path.normpath(fpath)
        parts = fpath_norm.split(os.sep)
        try:
            row_str = os.path.splitext(parts[-1])[0]
            col_str = parts[-2]
            tile_col = int(col_str)
            tile_row = int(row_str)
            tile_map[(tile_col, tile_row)] = fpath
        except (ValueError, IndexError):
            continue

    for band in range(1, band_count + 1):
        lines.append('  <VRTRasterBand dataType="Byte" band="{}">'.format(band))
        lines.append('    <ColorInterp>{}</ColorInterp>'.format(
            {1: "Red", 2: "Green", 3: "Blue", 4: "Alpha"}.get(band, "Gray")))

        for tile_col, tile_row in sorted(tile_map.keys()):
            fpath = tile_map[(tile_col, tile_row)]
            # Relative path from VRT location to tile file.
            # Fall back to absolute when on different drives (Windows).
            vrt_dir = os.path.dirname(vrt_path) or "."
            try:
                rel_path = os.path.relpath(fpath, vrt_dir)
            except ValueError:
                rel_path = os.path.abspath(fpath)

            dst_x = (tile_col - tile_grid.min_col) * TILE_SIZE
            dst_y = (tile_row - tile_grid.min_row) * TILE_SIZE

            lines.append('    <SimpleSource>')
            lines.append('      <SourceFilename relativeToVRT="1">{}</SourceFilename>'.format(rel_path))
            lines.append('      <SourceBand>{}</SourceBand>'.format(band))
            lines.append('      <SrcRect xOff="0" yOff="0" xSize="{}" ySize="{}"/>'.format(TILE_SIZE, TILE_SIZE))
            lines.append('      <DstRect xOff="{}" yOff="{}" xSize="{}" ySize="{}"/>'.format(
                dst_x, dst_y, TILE_SIZE, TILE_SIZE))
            lines.append('    </SimpleSource>')

        lines.append('  </VRTRasterBand>')

    lines.append('</VRTDataset>')

    with open(vrt_path, 'w') as f:
        f.write('\n'.join(lines))


def _translate_to_geotiff(vrt_path, output_path, img_width, img_height):
    translate_options = gdal.TranslateOptions(
        format="GTiff",
        width=img_width,
        height=img_height,
        outputSRS="EPSG:3857",
        creationOptions=[
            "COMPRESS=LZW",
            "TILED=YES",
            "BIGTIFF=IF_SAFER",
        ],
    )
    ds = gdal.Translate(output_path, vrt_path, options=translate_options)
    ds = None


def _clean_vrt_aux(output_path):
    for ext in [".vrt.aux.xml", ".aux.xml"]:
        aux = output_path + ext
        if os.path.exists(aux):
            os.unlink(aux)

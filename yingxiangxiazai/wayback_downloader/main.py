import sys
import os

from wayback_downloader.config_reader import read_config, ConfigError
from wayback_downloader.release_fetcher import fetch_releases, ReleaseFetchError
from wayback_downloader.tile_calculator import compute_tile_grid, AntimeridianError
from wayback_downloader.tile_downloader import download_tiles


USAGE = ("Usage: python -m wayback_downloader.main <config.yaml> "
         "[--no-stitch] [--stitch-only]")


def main():
    args = sys.argv[1:]
    flags = {a for a in args if a.startswith('--')}
    positional = [a for a in args if not a.startswith('--')]
    unknown = flags - {'--no-stitch', '--stitch-only'}
    if not positional or unknown:
        print(USAGE)
        sys.exit(2)

    config_path = positional[0]

    try:
        config = read_config(config_path)
    except ConfigError as e:
        print(f"Config error: {e}")
        sys.exit(1)

    print(f"Fetching release list...")
    try:
        releases = fetch_releases(
            from_date=config["from_date"],
            to_date=config["to_date"],
            versions=config["versions"],
            proxy=config["proxy"],
        )
    except ReleaseFetchError as e:
        print(f"Error: {e}")
        sys.exit(1)

    if not releases:
        print("No releases match the specified criteria.")
        sys.exit(0)

    bbox = config["bbox"]
    level = config["level"]
    output_dir = config["output_dir"]

    try:
        tile_grid = compute_tile_grid(bbox, level)
    except AntimeridianError as e:
        print(f"Error: {e}")
        sys.exit(1)

    print(f"Region: {tile_grid.col_count}x{tile_grid.row_count} tiles "
          f"({tile_grid.tile_count} total) at level {level}")

    # Optional shapefile filter: only download tiles intersecting the polygon.
    tiles = None
    shapefile = config.get("shapefile")
    if shapefile and '--stitch-only' not in flags:
        if not os.path.isfile(shapefile):
            print(f"Error: shapefile not found: {shapefile}")
            sys.exit(1)
        from wayback_downloader.shapefile_tiles import (
            shapefile_to_geometry, filter_tile_grid,
        )
        geom = shapefile_to_geometry(shapefile)
        tiles = filter_tile_grid(tile_grid, geom)
        print(f"Shapefile filter: {len(tiles)}/{tile_grid.tile_count} tiles "
              f"intersect {shapefile}")

    print(f"Releases to download: {len(releases)}")
    print()

    os.makedirs(output_dir, exist_ok=True)

    for i, release in enumerate(releases, 1):
        label = f"[{i}/{len(releases)}] {release.layerIdentifier} ({release.releaseDateLabel})"
        cache_dir = os.path.join(output_dir, ".cache", str(release.releaseNum), str(level))

        if '--stitch-only' not in flags:
            print(f"{label} - downloading...", flush=True)
            cache_dir, missing = download_tiles(
                release_num=release.releaseNum,
                level=level,
                tile_grid=tile_grid,
                item_url_template=release.itemURL,
                output_dir=output_dir,
                concurrency=config["concurrency"],
                retries=config["retries"],
                timeout=config["timeout"],
                proxy=config["proxy"],
                tiles=tiles,
            )
            miss_str = f" ({missing} missing)" if missing > 0 else ""
            print(f"{label} tiles done{miss_str}", flush=True)

        if '--no-stitch' in flags:
            print("  (--no-stitch: skipping stitch)")
            continue

        tif_path = os.path.join(
            output_dir, f"wayback_{release.layerIdentifier}_{level}.tif"
        )
        n_tiles = len(tiles) if tiles is not None else tile_grid.tile_count
        if n_tiles > 8000:
            from wayback_downloader.mosaic_stitcher import stitch_tiles_blockwise
            stitch_tiles_blockwise(cache_dir, level, tile_grid, tif_path)
        else:
            from wayback_downloader.tiff_stitcher import stitch_tiles
            stitch_tiles(cache_dir, level, tile_grid, tif_path)
        print("stitch: OK", flush=True)

    print(f"\nDone! {len(releases)} GeoTIFFs saved to {os.path.abspath(output_dir)}/")


if __name__ == "__main__":
    main()

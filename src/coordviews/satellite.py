import math
from io import BytesIO

import httpx
from PIL import Image

from .geo import SATELLITE_ZOOM, TILE_SIZE


def download_satellite(
    crop: tuple[float, float, float, float], size: tuple[int, int]
) -> bytes:
    """Stitch Google satellite tiles and return the requested world-pixel crop as JPEG bytes."""
    left, top, right, bottom = crop
    # Keep one extra pixel where possible for resampling across tile seams.
    tile_x_start = math.floor((left - 1) / TILE_SIZE)
    tile_y_start = max(0, math.floor((top - 1) / TILE_SIZE))
    tile_x_stop = math.ceil((right + 1) / TILE_SIZE)
    tiles_per_axis = 2**SATELLITE_ZOOM
    tile_y_stop = min(tiles_per_axis, math.ceil((bottom + 1) / TILE_SIZE))
    mosaic_size = (
        (tile_x_stop - tile_x_start) * TILE_SIZE,
        (tile_y_stop - tile_y_start) * TILE_SIZE,
    )
    with httpx.Client(timeout=30) as client:
        with Image.new("RGB", mosaic_size) as mosaic:
            for tile_y in range(tile_y_start, tile_y_stop):
                for tile_x in range(tile_x_start, tile_x_stop):
                    # Zenith's Google Satellite provider uses 256px XYZ tiles.
                    url = (
                        "https://mt.google.com/vt/lyrs=s"
                        f"&x={tile_x % tiles_per_axis}&y={tile_y}&z={SATELLITE_ZOOM}"
                    )
                    response = client.get(url)
                    response.raise_for_status()
                    with Image.open(BytesIO(response.content)) as tile:
                        if tile.size != (TILE_SIZE, TILE_SIZE):
                            raise OSError(f"unexpected satellite tile size at {tile_x}, {tile_y}")
                        mosaic.paste(
                            tile,
                            ((tile_x - tile_x_start) * TILE_SIZE,
                             (tile_y - tile_y_start) * TILE_SIZE),
                        )
            origin_x, origin_y = tile_x_start * TILE_SIZE, tile_y_start * TILE_SIZE
            box = (left - origin_x, top - origin_y, right - origin_x, bottom - origin_y)
            with mosaic.transform(
                size, Image.Transform.EXTENT, box, resample=Image.Resampling.BICUBIC
            ) as image:
                output = BytesIO()
                image.save(output, format="JPEG", quality=92)
                return output.getvalue()

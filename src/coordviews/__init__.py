import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZipFile

from .geo import SATELLITE_ZOOM, parse_center, satellite_crop, search_extent
from .panoramas import write_views
from .satellite import download_satellite

__all__ = ["collect"]
DEFAULT_TOP_K = 10
SATELLITE_RADIUS_M = 300


def collect(
    coordinate: str,
    top_k: int = DEFAULT_TOP_K,
    output: str | os.PathLike[str] = "coordviews.zip",
) -> Path:
    """Write an imagery ZIP for a Google Maps "latitude, longitude" pair.

    The ZIP holds a satellite crop covering a 300 m radius, up to `top_k`
    nearest Street View panoramas, and a JSON manifest. Return the path
    written to `output`.
    """
    lat, lon = parse_center(coordinate)
    if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k <= 0:
        raise ValueError("top_k must be a positive integer")
    extent = search_extent(lat, lon, SATELLITE_RADIUS_M)
    crop, size, bounds = satellite_crop(lat, lon, extent)
    destination = Path(output)

    # Replace the output only after the archive is closed and complete.
    with NamedTemporaryFile(dir=destination.parent, suffix=".zip", delete=False) as tmp:
        temporary = Path(tmp.name)
    try:
        with ZipFile(temporary, "w") as archive:
            archive.writestr("satellite.jpg", download_satellite(crop, size))
            street_views = write_views(archive, lat, lon, top_k)
            manifest = {
                "schema_version": 2,
                "center": {"latitude": lat, "longitude": lon},
                "top_k": top_k,
                "satellite": {
                    "path": "satellite.jpg",
                    "zoom": SATELLITE_ZOOM,
                    "radius_m": SATELLITE_RADIUS_M,
                    "bounds": bounds,
                },
                "street_views": street_views,
            }
            archive.writestr("manifest.json", json.dumps(manifest, indent=2, allow_nan=False) + "\n")
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)
    return destination

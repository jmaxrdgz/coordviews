import json
import math
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZipFile

from .geo import SATELLITE_ZOOM, parse_center, satellite_crop, search_extent
from .panoramas import write_views
from .satellite import download_satellite

__all__ = ["collect"]


def collect(
    coordinate: str,
    radius_m: float = 300,
    output: str | os.PathLike[str] = "coordviews.zip",
) -> Path:
    """Collect imagery around a Google Maps coordinate and return the ZIP path."""
    lat, lon = parse_center(coordinate)
    if not math.isfinite(radius_m) or radius_m <= 0:
        raise ValueError("radius must be a positive, finite number of meters")
    extent = search_extent(lat, lon, radius_m)
    crop, size, bounds = satellite_crop(lat, lon, extent)
    destination = Path(output)

    # Replace the output only after the archive is closed and complete.
    with NamedTemporaryFile(dir=destination.parent, suffix=".zip", delete=False) as tmp:
        temporary = Path(tmp.name)
    try:
        with ZipFile(temporary, "w") as archive:
            archive.writestr("satellite.jpg", download_satellite(crop, size))
            street_views = write_views(archive, lat, lon, radius_m, extent)
            manifest = {
                "schema_version": 1,
                "center": {"latitude": lat, "longitude": lon},
                "radius_m": radius_m,
                "satellite": {"path": "satellite.jpg", "zoom": SATELLITE_ZOOM, "bounds": bounds},
                "street_views": street_views,
            }
            archive.writestr("manifest.json", json.dumps(manifest, indent=2, allow_nan=False) + "\n")
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)
    return destination

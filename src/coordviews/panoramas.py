import asyncio
import math
import os
import re
import ssl
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from io import BytesIO
from typing import TYPE_CHECKING
from zipfile import ZipFile

import aiohttp
import certifi
from pyproj import Geod

if TYPE_CHECKING:
    from streetlevel.streetview import StreetViewPanorama

COVERAGE_ZOOM = 17
PANORAMA_ZOOM = 3
SECTOR_WIDTH = 15
SECTOR_COUNT = 360 // SECTOR_WIDTH
_GEOD = Geod(ellps="WGS84")


@dataclass(frozen=True)
class SelectedView:
    pano: "StreetViewPanorama"
    distance_m: float
    sector_start_deg: int | None
    target_bearing_deg: float | None


def _select(
    candidates: Iterable["StreetViewPanorama"], lat: float, lon: float, radius_m: float
) -> list[SelectedView]:
    selected: dict[int | None, SelectedView] = {}
    seen = set()
    for pano in candidates:
        if pano.id in seen:
            continue
        seen.add(pano.id)
        outward, inward, distance = _GEOD.inv(lon, lat, pano.lon, pano.lat)
        if not math.isfinite(distance) or distance > radius_m + 1e-8:
            continue
        sector = None
        if distance:
            sector_index = math.floor(outward / SECTOR_WIDTH) % SECTOR_COUNT
            sector = sector_index * SECTOR_WIDTH
        view = SelectedView(pano, distance, sector, inward if distance else None)
        current = selected.get(sector)
        if current is None or (view.distance_m, pano.id) < (current.distance_m, current.pano.id):
            selected[sector] = view
    return [selected[sector] for sector in sorted(selected, key=lambda x: -1 if x is None else x)]


def _target_x(bearing_deg: float | None, heading_rad: float | None) -> float | None:
    if bearing_deg is None or heading_rad is None or not math.isfinite(heading_rad):
        return None
    # Streetlevel stitches the original tiles in order. Tile imagery has
    # the reported heading at its midpoint and runs clockwise to the right.
    turns = (bearing_deg - math.degrees(heading_rad) + 180) / 360
    return (turns - math.floor(turns)) % 1.0


async def _write_views(
    archive: ZipFile,
    lat: float,
    lon: float,
    radius_m: float,
    extent: tuple[float, float, float, float],
) -> list[dict]:
    from streetlevel import streetview

    ssl_context = ssl.create_default_context(cafile=os.environ.get("SSL_CERT_FILE") or certifi.where())
    connector = aiohttp.TCPConnector(ssl=ssl_context, limit=12)
    west, north, east, south = extent
    world = 2**COVERAGE_ZOOM
    async with aiohttp.ClientSession(
        connector=connector,
        timeout=aiohttp.ClientTimeout(total=30),
        trust_env=True,
        raise_for_status=True,
    ) as session:
        candidates = []
        for y in range(math.floor(north * world), math.floor(south * world) + 1):
            for x in range(math.floor(west * world), math.floor(east * world) + 1):
                candidates.extend(await streetview.get_coverage_tile_async(x % world, y, session))

        entries = []
        for view in _select(candidates, lat, lon, radius_m):
            pano = view.pano
            if re.fullmatch(r"[A-Za-z0-9_-]+", pano.id) is None:
                raise ValueError(f"invalid panorama ID: {pano.id!r}")
            metadata = await streetview.find_panorama_by_id_async(pano.id, session)
            if metadata is None:
                raise OSError(f"panorama {pano.id} is no longer available")
            path = f"streetview/{pano.id}.jpg"
            image = await streetview.get_panorama_async(metadata, session, zoom=PANORAMA_ZOOM)
            with image, image.convert("RGB") as rgb:
                output = BytesIO()
                rgb.save(output, format="JPEG", quality=92)
                archive.writestr(path, output.getvalue())
            heading = metadata.heading if metadata.heading is not None else pano.heading
            entries.append({
                "id": pano.id,
                "path": path,
                "latitude": pano.lat,
                "longitude": pano.lon,
                "distance_m": view.distance_m,
                "sector_start_deg": view.sector_start_deg,
                "target_x": _target_x(view.target_bearing_deg, heading),
            })
        return entries


def write_views(
    archive: ZipFile,
    lat: float,
    lon: float,
    radius_m: float,
    extent: tuple[float, float, float, float],
) -> list[dict]:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(_write_views(archive, lat, lon, radius_m, extent))

    # A synchronous caller may already be running an event loop in this thread.
    with ThreadPoolExecutor(max_workers=1) as executor:
        return executor.submit(asyncio.run, _write_views(archive, lat, lon, radius_m, extent)).result()

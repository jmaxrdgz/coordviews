import asyncio
import math
import os
import re
import ssl
from collections.abc import Awaitable, Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from io import BytesIO
from typing import TYPE_CHECKING
from zipfile import ZipFile

import aiohttp
import certifi
from pyproj import Geod

from .geo import search_extent

if TYPE_CHECKING:
    from streetlevel.streetview import StreetViewPanorama

COVERAGE_ZOOM = 17
PANORAMA_ZOOM = 3
INITIAL_SEARCH_M = 100
MAX_SEARCH_M = 5000
COVERAGE_CONCURRENCY = 12
_GEOD = Geod(ellps="WGS84")


@dataclass(frozen=True)
class SelectedView:
    pano: "StreetViewPanorama"
    distance_m: float
    target_bearing_deg: float | None


def _select(
    candidates: Iterable["StreetViewPanorama"], lat: float, lon: float, top_k: int
) -> list[SelectedView]:
    """Rank distinct panoramas by WGS84 distance, breaking ties by panorama ID."""
    selected = []
    seen = set()
    for pano in candidates:
        if pano.id in seen:
            continue
        seen.add(pano.id)
        _, inward, distance = _GEOD.inv(lon, lat, pano.lon, pano.lat)
        if math.isfinite(distance):
            selected.append(SelectedView(pano, distance, inward if distance else None))
    selected.sort(key=lambda view: (view.distance_m, view.pano.id))
    return selected[:top_k]


def _coverage_tiles(lat: float, lon: float, distance_m: float) -> set[tuple[int, int]]:
    """Return the XYZ tile indices covering the search circle at the coverage zoom."""
    west, north, east, south = search_extent(lat, lon, distance_m, clip_latitude=True)
    world = 2**COVERAGE_ZOOM
    return {
        (x % world, y)
        for y in range(max(0, math.floor(north * world)), min(world, math.floor(south * world) + 1))
        for x in range(math.floor(west * world), math.floor(east * world) + 1)
    }


async def _discover(
    lat: float,
    lon: float,
    top_k: int,
    fetch_tile: Callable[[int, int], Awaitable[Iterable["StreetViewPanorama"]]],
) -> list[SelectedView]:
    """Expand the search until it contains the nearest `top_k` views or reaches 5 km."""
    candidates = []
    fetched = set()
    distance_m = INITIAL_SEARCH_M
    while True:
        pending = sorted(_coverage_tiles(lat, lon, distance_m) - fetched)
        for start in range(0, len(pending), COVERAGE_CONCURRENCY):
            results = await asyncio.gather(
                *(fetch_tile(x, y) for x, y in pending[start:start + COVERAGE_CONCURRENCY])
            )
            for panoramas in results:
                candidates.extend(panoramas)
        fetched.update(pending)

        # A tile can contain cameras outside the fully searched circle.
        # Only cameras inside it can be ranked ahead of every unseen camera.
        selected = [
            view for view in _select(candidates, lat, lon, top_k)
            if view.distance_m <= distance_m + 1e-8
        ]
        if len(selected) == top_k or distance_m == MAX_SEARCH_M:
            return selected
        distance_m = min(2 * distance_m, MAX_SEARCH_M)


def _target_x(bearing_deg: float | None, heading_rad: float | None) -> float | None:
    """Return the bearing's horizontal image fraction in [0, 1), if calculable."""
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
    top_k: int,
) -> list[dict]:
    """Download the selected panorama JPEGs into the ZIP and return their manifest entries."""
    from streetlevel import streetview

    ssl_context = ssl.create_default_context(cafile=os.environ.get("SSL_CERT_FILE") or certifi.where())
    connector = aiohttp.TCPConnector(ssl=ssl_context, limit=COVERAGE_CONCURRENCY)
    async with aiohttp.ClientSession(
        connector=connector,
        timeout=aiohttp.ClientTimeout(total=30),
        trust_env=True,
        raise_for_status=True,
    ) as session:
        async def fetch_tile(x: int, y: int) -> list["StreetViewPanorama"]:
            """Fetch the panorama records for one coverage tile using the shared session."""
            return await streetview.get_coverage_tile_async(x, y, session)

        entries = []
        for view in await _discover(lat, lon, top_k, fetch_tile):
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
                "target_x": _target_x(view.target_bearing_deg, heading),
            })
        return entries


def write_views(
    archive: ZipFile,
    lat: float,
    lon: float,
    top_k: int,
) -> list[dict]:
    """Write the selected views synchronously, including within a running event loop."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(_write_views(archive, lat, lon, top_k))

    # A synchronous caller may already be running an event loop in this thread.
    with ThreadPoolExecutor(max_workers=1) as executor:
        return executor.submit(asyncio.run, _write_views(archive, lat, lon, top_k)).result()

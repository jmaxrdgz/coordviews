import math

TILE_SIZE = 256
SATELLITE_ZOOM = 18
MERCATOR_LIMIT = math.degrees(math.atan(math.sinh(math.pi)))
# Minimum radius of curvature on WGS84. A spherical cap with this radius
# encloses every point within the requested WGS84 geodesic distance.
MIN_WGS84_RADIUS_M = 6_335_439.327
MAX_IMAGE_PIXELS = 64_000_000


def parse_center(coordinate: str) -> tuple[float, float]:
    """Parse a decimal latitude and longitude pair within Web Mercator bounds."""
    try:
        lat, lon = map(float, coordinate.split(","))
    except ValueError as exc:
        raise ValueError('coordinate must be a decimal "latitude, longitude" pair') from exc
    if not (-MERCATOR_LIMIT < lat < MERCATOR_LIMIT and -180 <= lon <= 180):
        raise ValueError("coordinate must be within Web Mercator latitude and ±180° longitude")
    return lat, lon


def _project(lat: float, lon: float) -> tuple[float, float]:
    """Project to XYZ world fractions while allowing unwrapped longitude."""
    return ((lon + 180) / 360, (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2)


def _unproject(x: float, y: float) -> tuple[float, float]:
    """Convert XYZ world fractions to degrees, wrapping longitude to [-180, 180)."""
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y))))
    lon = (x * 360) % 360 - 180
    return lat, lon


def search_extent(
    lat: float, lon: float, radius_m: float, *, clip_latitude: bool = False
) -> tuple[float, float, float, float]:
    """Return XYZ world bounds enclosing the WGS84 search circle.

    Bounds are ordered west, north, east, south. With `clip_latitude` enabled,
    trim the bounds to the Web Mercator latitude limits.
    """
    angular_radius = radius_m / MIN_WGS84_RADIUS_M
    lat_span = math.degrees(angular_radius)
    if not clip_latitude and abs(lat) + lat_span >= MERCATOR_LIMIT:
        raise ValueError("search circle exceeds the Web Mercator latitude limit")
    lon_span = math.degrees(math.asin(math.sin(angular_radius) / math.cos(math.radians(lat))))
    west, north = _project(min(lat + lat_span, MERCATOR_LIMIT), lon - lon_span)
    east, south = _project(max(lat - lat_span, -MERCATOR_LIMIT), lon + lon_span)
    return west, north, east, south


def satellite_crop(
    lat: float, lon: float, extent: tuple[float, float, float, float]
) -> tuple[tuple[float, float, float, float], tuple[int, int], dict[str, float]]:
    """Return a centered crop covering the extent at the satellite zoom.

    The result contains the crop in world pixels, the image size in pixels,
    and the geographic bounds in degrees.
    """
    world = TILE_SIZE * 2**SATELLITE_ZOOM
    x, y = _project(lat, lon)
    west, north, east, south = extent
    width = max(1, math.ceil(2 * world * max(x - west, east - x)))
    height = max(1, math.ceil(2 * world * max(y - north, south - y)))
    if width * height > MAX_IMAGE_PIXELS:
        raise ValueError("satellite crop exceeds 64 megapixels at zoom 18")

    left, top = x * world - width / 2, y * world - height / 2
    right, bottom = left + width, top + height
    if top < 0 or bottom > world:
        raise ValueError("centered satellite crop exceeds the Web Mercator latitude limit")
    north_lat, west_lon = _unproject(left / world, top / world)
    south_lat, east_lon = _unproject(right / world, bottom / world)
    bounds = {"west": west_lon, "south": south_lat, "east": east_lon, "north": north_lat}
    return (left, top, right, bottom), (width, height), bounds

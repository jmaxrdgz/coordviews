import argparse
import sys

import aiohttp
import httpx

from . import collect


def main() -> int:
    parser = argparse.ArgumentParser(description="Collect satellite and Street View imagery in a ZIP.")
    parser.add_argument("coordinate", help='Google Maps coordinate as "latitude, longitude"')
    parser.add_argument("--radius", type=float, default=300, help="search radius in meters (default: 300)")
    parser.add_argument("--output", default="coordviews.zip", help="ZIP path (default: coordviews.zip)")
    # argparse recognizes a negative number, but treats a negative latitude
    # followed by a comma as an option. Coordinate parsing accepts whitespace.
    arguments = [
        f" {arg}" if arg.startswith("-") and not arg.startswith("--") and "," in arg else arg
        for arg in sys.argv[1:]
    ]
    args = parser.parse_args(arguments)
    try:
        archive = collect(args.coordinate.strip(), radius_m=args.radius, output=args.output)
    except (ValueError, OSError, ImportError, aiohttp.ClientError, httpx.HTTPError) as exc:
        print(f"coordviews: {exc}", file=sys.stderr)
        return 1
    print(archive)
    return 0

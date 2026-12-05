import json
import math
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from zipfile import ZipFile

from pyproj import Geod

from coordviews import collect
from coordviews.cli import main
from coordviews.geo import search_extent, satellite_crop
from coordviews.panoramas import _discover, _select, _target_x


def pano(id, bearing, distance):
    lon, lat, _ = Geod(ellps="WGS84").fwd(0, 0, bearing, distance)
    return SimpleNamespace(id=id, lat=lat, lon=lon)


class CollectionTests(unittest.TestCase):
    @patch("coordviews.cli.collect", return_value=Path("views.zip"))
    def test_cli_accepts_a_negative_latitude(self, collect_from_cli):
        with patch("sys.argv", ["coordviews", "--top-k", "5", "-33.86, 151.2"]):
            with patch("builtins.print"):
                self.assertEqual(main(), 0)
        collect_from_cli.assert_called_once_with("-33.86, 151.2", top_k=5, output="coordviews.zip")

    def test_top_k_keeps_same_direction_and_breaks_ties_by_id(self):
        selected = _select([
            pano("same-point", 0, 0),
            pano("farther", 7, 120),
            pano("z", 5, 40),
            pano("a", 5, 40),
            pano("a", 5, 40),
            pano("west-of-north", 359, 80),
        ], 0, 0, 4)
        self.assertEqual(
            [view.pano.id for view in selected],
            ["same-point", "a", "z", "west-of-north"],
        )
        self.assertIsNone(selected[0].target_bearing_deg)
        self.assertAlmostEqual(selected[1].target_bearing_deg, -175, places=6)

    def test_top_k_requires_a_positive_integer(self):
        for top_k in (0, -1, 1.5, True):
            with self.subTest(top_k=top_k), self.assertRaisesRegex(ValueError, "positive integer"):
                collect("0, 0", top_k=top_k)

    def test_normalized_position_uses_heading_at_image_midpoint(self):
        heading = math.radians(130.75948)
        self.assertAlmostEqual(_target_x(126.41746, heading), 0.48793883)
        self.assertEqual(_target_x(180, 0), 0)
        self.assertEqual(_target_x(90, 0), 0.75)
        self.assertEqual(_target_x(0, 0), 0.5)
        self.assertIsNone(_target_x(0, None))

    def test_crop_contains_circle_across_antimeridian(self):
        lat, lon, radius = 65, 179.999, 300
        _, _, bounds = satellite_crop(lat, lon, search_extent(lat, lon, radius))
        self.assertGreater(bounds["west"], bounds["east"])
        geod = Geod(ellps="WGS84")
        for bearing in range(360):
            edge_lon, edge_lat, _ = geod.fwd(lon, lat, bearing, radius)
            self.assertTrue(edge_lon >= bounds["west"] or edge_lon <= bounds["east"])
            self.assertTrue(bounds["south"] <= edge_lat <= bounds["north"])

    @patch("coordviews.download_satellite", return_value=b"satellite")
    @patch("coordviews.write_views", return_value=[])
    def test_archive_and_failed_replacement(self, views, satellite):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "views.zip"
            self.assertEqual(collect("48.85837, 2.29448", output=output), output)
            satellite.assert_called_once()
            with ZipFile(output) as archive:
                manifest = json.loads(archive.read("manifest.json"))
                self.assertEqual(archive.namelist(), ["satellite.jpg", "manifest.json"])
                self.assertEqual(manifest["schema_version"], 2)
                self.assertEqual(manifest["top_k"], 10)
                self.assertEqual(manifest["satellite"]["radius_m"], 300)
                self.assertEqual(manifest["satellite"]["zoom"], 18)
                self.assertEqual(manifest["street_views"], [])

            original = output.read_bytes()
            views.side_effect = OSError("provider unavailable")
            with self.assertRaisesRegex(OSError, "provider unavailable"):
                collect("48.85837, 2.29448", output=output)
            self.assertEqual(output.read_bytes(), original)
            self.assertEqual(list(output.parent.iterdir()), [output])


class CoverageTests(unittest.IsolatedAsyncioTestCase):
    @patch("coordviews.panoramas._coverage_tiles", side_effect=[{(0, 0)}, {(0, 0), (1, 0)}])
    async def test_discovery_checks_tiles_that_could_contain_a_closer_panorama(self, coverage):
        fetch = AsyncMock(side_effect=[[pano("outside_first_circle", 0, 180)], [pano("closer", 0, 120)]])
        selected = await _discover(0, 0, 1, fetch)
        self.assertEqual([view.pano.id for view in selected], ["closer"])
        self.assertEqual(fetch.await_count, 2)
        self.assertEqual([call.args for call in coverage.call_args_list], [(0, 0, 100), (0, 0, 200)])

    @patch("coordviews.panoramas._coverage_tiles", return_value={(0, 0)})
    async def test_sparse_coverage_returns_fewer_at_the_search_limit(self, coverage):
        fetch = AsyncMock(return_value=[pano("nearby", 0, 450), pano("out_of_range", 0, 5100)])
        selected = await _discover(0, 0, 3, fetch)
        self.assertEqual([view.pano.id for view in selected], ["nearby"])
        fetch.assert_awaited_once_with(0, 0)
        coverage.assert_called_with(0, 0, 5000)

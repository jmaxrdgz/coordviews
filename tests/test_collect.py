import json
import math
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile

from pyproj import Geod

from coordviews import collect
from coordviews.cli import main
from coordviews.geo import search_extent, satellite_crop
from coordviews.panoramas import _select, _target_x


class CollectionTests(unittest.TestCase):
    @patch("coordviews.cli.collect", return_value=Path("views.zip"))
    def test_cli_accepts_a_negative_latitude(self, collect_from_cli):
        with patch("sys.argv", ["coordviews", "--radius", "25", "-33.86, 151.2"]):
            with patch("builtins.print"):
                self.assertEqual(main(), 0)
        collect_from_cli.assert_called_once_with("-33.86, 151.2", radius_m=25, output="coordviews.zip")

    def test_radius_sector_selection_and_tie_break(self):
        geod = Geod(ellps="WGS84")

        def pano(id, bearing, distance):
            lon, lat, _ = geod.fwd(0, 0, bearing, distance)
            return SimpleNamespace(id=id, lat=lat, lon=lon)

        selected = _select([
            pano("same-point", 0, 0),
            pano("farther", 7, 120),
            pano("z", 5, 40),
            pano("a", 5, 40),
            pano("boundary", 45, 300),
            pano("outside", 90, 300.001),
            pano("west-of-north", 359, 80),
        ], 0, 0, 300)
        self.assertEqual(
            [(view.pano.id, view.sector_start_deg) for view in selected],
            [("same-point", None), ("a", 0), ("boundary", 45), ("west-of-north", 345)],
        )
        self.assertIsNone(selected[0].target_bearing_deg)
        self.assertAlmostEqual(selected[1].target_bearing_deg, -175, places=6)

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
                self.assertEqual(manifest["radius_m"], 300)
                self.assertEqual(manifest["satellite"]["zoom"], 18)
                self.assertEqual(manifest["street_views"], [])

            original = output.read_bytes()
            views.side_effect = OSError("provider unavailable")
            with self.assertRaisesRegex(OSError, "provider unavailable"):
                collect("48.85837, 2.29448", output=output)
            self.assertEqual(output.read_bytes(), original)
            self.assertEqual(list(output.parent.iterdir()), [output])

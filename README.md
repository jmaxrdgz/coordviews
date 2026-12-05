# coordviews

A planned Python package and CLI that take a Google Maps coordinate and return a centered satellite image and nearby Google Street View panoramas.

## Input and usage

Pass a decimal `latitude, longitude` pair as copied from Google Maps. The search radius is optional, in meters, and defaults to `300`.

```bash
coordviews "48.85837, 2.29448" --radius 300 --output views.zip
```

The package will be installable with pip. The Python API takes the same inputs and returns the path to the archive. Both interfaces default to `coordviews.zip`.

```python
from coordviews import collect

archive = collect("48.85837, 2.29448", radius_m=300, output="views.zip")
```

## Imagery

- **Satellite** stitches tiles from Zenith’s Google Satellite provider into one image centered on the input coordinate. The crop covers the full search circle. The proposed source zoom is 18, matching Zenith’s projection-check default. Zenith’s tile downloader takes an explicit zoom.
- **Street View** reuses [Streetlevel](https://github.com/sk-zk/streetlevel) code to discover panoramas and download the selected 360° images. Filter candidates by distance from the input, including the radius boundary. Group them into 15° sectors clockwise from true north, using the bearing from the input coordinate to each camera. Keep the nearest camera in each occupied sector, using the panorama ID to break distance ties.
- **Target position** is `target_x`, the normalized horizontal image position of the bearing from each camera back to the input coordinate. Compute it using the panorama orientation and the saved image’s seam. It ranges from 0 at the left edge up to 1 (exclusive), with 0.5 at the midpoint. It describes direction regardless of occlusion. Use `null` if camera and target coincide or orientation is unavailable. A panorama at the exact input coordinate can be included once, with a `null` sector.

## Output

A ZIP archive contains `satellite.jpg`, `streetview/<panorama-id>.jpg` for each selected panorama, and `manifest.json`. Image paths are relative to the archive root.

| Manifest field | Contents |
| --- | --- |
| `schema_version` | Output format version, starting at 1 |
| `center`, `radius_m` | Input latitude and longitude and the effective radius |
| `satellite` | Image path, source zoom, and geographic bounds of the crop |
| `street_views` | For each panorama, its ID, image path, camera latitude and longitude, distance in meters, sector start in degrees, and `target_x`. An empty list means no panoramas were found. |

# coordviews

A Python package and CLI that take a Google Maps coordinate and return a centered satellite image and nearby Google Street View panoramas.

## Install

Clone this repository and run `python -m pip install .`. Streetlevel may require `brew install gettext inih` on macOS.

## Input and usage

Pass a decimal `latitude, longitude` pair as copied from Google Maps. Set `--top-k` to a positive integer to choose how many panoramas to download. The default is `10`.

```bash
coordviews "48.85837, 2.29448" --top-k 10 --output views.zip
```

The Python API takes the same inputs and returns the archive path as a `pathlib.Path`. Both interfaces default to `coordviews.zip`.

```python
from coordviews import collect

archive = collect("48.85837, 2.29448", top_k=10, output="views.zip")
```

## Example images

These previews show the satellite crop and the closest Street View panorama for `48.85837, 2.29448`.

**Centered satellite crop**

![Satellite crop centered on the example coordinate](docs/examples/satellite.jpg)

**Nearest Street View panorama**

![Full-width panorama from the nearest Street View camera](docs/examples/streetview.jpg)

## Imagery

- **Satellite** stitches tiles from Zenith’s Google Satellite provider into one image centered on the input coordinate. The crop covers a 300 m circle at zoom 18, matching Zenith’s projection-check zoom.
- **Street View** ranks distinct panoramas by geodesic distance, nearest first, with panorama ID breaking ties. Multiple panoramas can come from the same direction. The search expands until it finds the requested count or reaches 5 km, where it returns any panoramas it found. Selected 360° images are downloaded at zoom 3 with [Streetlevel](https://github.com/sk-zk/streetlevel).
- **Target position** is `target_x`, the normalized horizontal image position of the bearing from each camera back to the input coordinate. It is computed from the panorama heading at the midpoint and wraps at the image seam. It ranges from 0 at the left edge up to 1 (exclusive), with 0.5 at the midpoint. It describes direction regardless of occlusion. Use `null` if camera and target coincide or orientation is unavailable.

## Output

A ZIP archive contains `satellite.jpg`, `streetview/<panorama-id>.jpg` for each selected panorama, and `manifest.json`. Image paths are relative to the archive root. The output path is replaced only once collection succeeds.

The centered crop must fit within Web Mercator and within 64 megapixels at zoom 18. Collection requires satellite coverage for the entire crop at that zoom.

| Manifest field | Contents |
| --- | --- |
| `schema_version` | Output format version, currently 2 |
| `center`, `top_k` | Input latitude and longitude and the requested panorama count |
| `satellite` | `path`, `zoom`, `radius_m`, and `bounds` with `west`, `south`, `east`, and `north` in degrees. West > east indicates a crop crossing the antimeridian. |
| `street_views` | Panoramas ordered nearest first with `id`, `path`, `latitude`, `longitude`, `distance_m`, and `target_x`. |

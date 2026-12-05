# coordviews

A planned package that takes a Google Maps coordinate (`latitude, longitude`) and returns a satellite tile centered on it, plus all available Google Street View panoramas around the coordinate.

- **Satellite tiles** use Zenith’s tile download system.
- **Street View** reuses [Streetlevel](https://github.com/sk-zk/streetlevel) code to find and download nearby panoramas.

# Changelog

## 0.4.0

### Changes that affect existing figures

- **Map longitudes.** The Pluto, Ganymede and Iapetus maps were off by 180° in longitude, and the Venus radar map (`sss_surface`) was turned by 180°. The same code now shows the other hemisphere, which is the correct one. Redo figures of these bodies made with an earlier version.
- **Enceladus.** The title, axis labels and frame of the source poster are no longer drawn as part of the surface.
- **Io.** The default map is now the USGS Galileo/Voyager global mosaic (`usgs_galileo_voyager`). `voyager_pia00319` is removed, because it covers more than 360° of longitude and cannot be used as a global map.
- **Smoother output.** A map finer than the output is smoothed before sampling, so it no longer turns into noise. Use `prefilter=False` for the old result.
- **Float arrays.** A float map with no value above 1 is read as 0–1. It used to come out black.

### Added

- `distance=` places the camera at a finite distance, in planet radii.
- `shading="minnaert"` and `"lommel-seeliger"`, `linear_light=`, `antialias=` and `atmosphere=` in `render_disk`. `plot_disk` takes them through `render_kwargs=`.
- 16-bit maps are supported.

### Fixed

- The default Earth map downloads again. Its old host is offline.
- `blue_marble_8k` and `natural_earth3` now come from the Internet Archive.
- The Mars Viking 1 km map can be rendered.
- A 512-pixel disk from an 8K map needs about 0.2 GB of memory instead of 1 GB.
- Downloads give up on a silent server after 30 seconds per attempt instead of 120.
- The documentation had the `"xz"` preset backwards: the camera is on +Y.

## Earlier versions

See the [GitHub releases](https://github.com/jiutongzhao/implanet/releases).

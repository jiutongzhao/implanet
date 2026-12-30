# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Install / common commands

```bash
pip install -e .[test]                  # core (numpy+Pillow+spiceypy+matplotlib) + pytest
pytest tests/                            # full suite (~1 s, 86 tests)
pytest tests/test_render.py::test_camera_basis_orthonormal   # single test
implanet-fetch                           # bulk-download auto-fetchable maps (~250 MB); --list/--body/--where
python scripts/fetch_maps.py             # dev shim, identical CLI (impl now lives in implanet/fetch.py)
python scripts/sync_registry.py          # mirror maps/*.json into implanet/assets/data/ after editing a registry
python scripts/build_attribution.py      # regenerate ATTRIBUTION.md from the registries
python tests/_cli_tool.py <texture> <output> [--view x,y,z | --latlon lat,lon,0] [--sun x,y,z]   # dev-only ad-hoc render CLI (not shipped)
```

`tests/test_ephemeris.py` auto-skips if `spiceypy` or the SPICE kernels are missing. The first call to `ensure_kernels()` downloads ~32 MB of NAIF kernels (see asset layer below).

## Releases

The version lives only in `implanet/__init__.py`. Add user-visible changes to `CHANGELOG.md`. Publishing a GitHub Release runs `.github/workflows/python-publish.yml`, which uploads to PyPI; that file name and the `pypi` environment are registered with PyPI, so do not rename them.

## Docs

Keep `README.md` short (install, quick start, direction conventions, links). Worked examples go in `docs/guide.md`, the maths in `docs/how-it-works.md`, parameters in the docstrings. README links and images must be absolute GitHub URLs, because PyPI shows the same file and relative paths break there.

## Architecture: a 5-layer pipeline, body-fixed throughout

Everything in this package lives in the **body-fixed IAU rotation frame** of the rendered planet (+Z = north pole, +X = prime meridian on equator, +Y = 90° E). The two vector arguments that confuse most callers:

- `view_direction` points **camera → planet center** (not the other way).
- `sun_direction` points **planet → Sun**.

The codebase stacks five layers, each callable on its own; higher layers only depend on lower ones.

1. **`projection.py`** — pure geometry. `camera_basis()` builds an orthonormal (right, up, forward) triplet by re-orthogonalizing the `up` hint against `forward`. `orthographic_rays()` returns `(H, W, 3)` points on the near hemisphere of the unit sphere plus a disk mask; off-disk pixels are NaN. `perspective_rays()` is the finite-distance counterpart: camera at `C = -distance*forward` (distance in planet radii, >1), each pixel ray-traced into the unit sphere. Framing is **silhouette-normalized** — the apparent outline maps to unit radius exactly as the ortho disk does, so `margin`/extent/`limb_circle` keep their meaning; a nearer camera just sees a smaller visible cap (`arccos(1/distance)`) with more foreshortening. As `distance→∞` it converges to `orthographic_rays`. `sphere_to_uv()` converts sphere points to equirectangular texture coordinates with `lon0` controlling the longitude of the texture's left edge. `resolve_view(name, up=None)` maps the string presets (`"x"`/`"-x"`/`"y"`/`"-y"`/`"z"`/`"-z"` and the plane-named aliases `"xy"`/`"xz"`/`"yz"` + their `-` variants) to explicit `(view_direction, up)` pairs — used by `render_disk`/`render_info`/`plot_disk` so callers can pass `"yz"` instead of `(-1, 0, 0)`. Polar presets supply an in-plane up so `camera_basis` doesn't trip on a parallel-axis degeneracy.
2. **`render.py`** — `render_disk()` glues those primitives to a bilinear texture sampler. All `render_*` accept the `texture` as an ndarray, PIL.Image, **a str/Path** (opened via Pillow by conventional file type; non-`L`/`RGB`/`RGBA` modes coerced to RGB), **or a bare body name** like `"Mars"` (routed through `get_texture()` — handled in `_open_texture` / `_as_texture_array`; path-shaped strings always win). `view_direction` and `up` route through `resolve_view`, so the preset names work everywhere. The sampler **wraps in u** (so meridian seams stay continuous) and **clamps in v** (so poles don't read garbage). Optional Lambertian shading uses `shade = ambient + (1 - ambient) * max(0, P · sun_unit)`. Keyword-only, off-by-default shading options sit on top: `shading` (`"lambert"`/`"minnaert"`/`"lommel-seeliger"`, the latter two view-dependent), `linear_light` (shade on sRGB-decoded values, then re-encode — `ambient` becomes a linear fraction), `antialias` (fractional limb coverage instead of the hard mask) and `atmosphere` (decorative rim glow + off-disk halo). With all of them off the legacy code path runs; `prefilter` (on by default) shrinks a map that is finer than the output before sampling, and `prefilter=False` gives the old unfiltered output; `antialias`/`atmosphere` take a second path built on the private `_pixel_grid` / `_orthographic_points` / `_perspective_points` helpers in `projection.py`, which pulls off-disk pixels back onto the limb. `plot_disk` forwards them via `render_kwargs`. A `distance` argument (default `None` = orthographic, unchanged) switches on `perspective_rays`; overlays (`graticule_segments`, `disk_terminator`) and `plot_disk` take the same `distance` so the vector layers stay registered with the raster. The entire H×W work is vectorized — no per-pixel Python. **Returns just the rendered image** — a uint8 ndarray, row 0 = top. The disk occupies `[-1, +1]` planet radii on both axes; callers plotting with matplotlib use `extent=(-margin, +margin, -margin, +margin)`. `render_flatmap()` is the equirectangular-output counterpart that re-shades a texture in place without orthographic projection (returns a PIL.Image, or an array via `return_array=True`). `render_info()` mirrors the disk signature and returns a structured dict + a one-line caption for figure attributions.
3. **`overlays.py`** — vector overlays in unit-disk coordinates (u² + v² ≤ 1, visible hemisphere only): `graticule_segments`, `limb_circle`, `subobserver_point`, `disk_terminator` (the great circle `{P : P · sun_unit = 0}`, clipped at the limb), and `flatmap_terminator` (the lat/lon-space counterpart). Each returns plain `(xs, ys)` arrays so callers compose their own matplotlib plots from `render_disk` + overlays.
4. **`plot.py`** — a thin matplotlib convenience: `plot_disk(texture, view_direction="yz", sun_direction=None, ..., ax=None)` calls `render_disk` for the raster, then `limb_circle` / `graticule_segments` / `disk_terminator` / `subobserver_point` to overlay limb, graticule, terminator (only when a sun is given), and the sub-observer cross. Returns `(fig, ax)`. Per-overlay `*_kwargs` dicts merge over the defaults so callers can restyle each layer. This is the only layer that uses matplotlib, imported inside the function rather than at module load (matplotlib is in `dependencies`, not optional).
5. **`ephemeris.py`** — thin SPICE wrappers. `sun_direction(body, utc)` and `sub_solar_point(body, utc)` go through J2000 + `pxform` rather than asking SPICE to resolve `IAU_<body>` directly — our `de440s.bsp` only carries planet barycenters, so moon SPK centers are unavailable; for moons, we use the parent barycenter as the position origin (sub-arcsecond error vs. AU baselines). Body table is in `_BODY_INFO`. `__init__.py` imports this module behind a `try/except ImportError`, so the package keeps working without `spiceypy`.

## Texture / map conventions

- Equirectangular textures are **2:1**, width = 2π longitude, height = π latitude, row 0 = north pole.
- `lon0=-π` (default) means texture column 0 sits at lon = −180°; pass `lon0=0` for textures whose column 0 is the prime meridian.

## Asset layer (`implanet.assets`) — registries + lazy cache

Nothing large is bundled in the wheel; textures and SPICE kernels download on first use. Two registries, two asset families:

- **`maps/manifest.json`** — texture maps (42 entries, 23 bodies). Each entry has `asset_url` (auto) and/or `portal_url` (manual).
- **`maps/kernels.json`** — SPICE kernels. Each entry has a stable `id`, `url`, `size_bytes`, and `subdir` (cache placement). Categories: `generic` (lsk/pck/de440s), `spacecraft` (mission SPKs), `satellite` (jup365/nep105).

`implanet/assets/` is the single code path: `get_texture(body, variant=None)` and `get_kernel(id_or_filename)` return a local `Path`, downloading into the cache if absent. **When adding a map or kernel, edit the registry JSON — never hardcode URLs in code.** Before adding a map, check it against IAU feature coordinates (planetarynames.wr.usgs.gov): sources differ in left-edge longitude, orientation and framing. If it is off, give the entry a `normalize` block (`implanet/assets/_normalize.py`) and a `filename` different from `source_filename`; `get_texture` then saves a corrected copy. If you change a `normalize` block, change `filename` too, because an existing file is never rebuilt. `ephemeris.py`, `examples/_flyby.py`, and `scripts/fetch_maps.py` all route through this layer.

Cache-dir resolution (first match wins): `$IMPLANET_KERNELS`/`$IMPLANET_MAPS` (explicit) → `$IMPLANET_CACHE/{kernels,maps}` → in-repo `kernels/` & `maps/data/` (dev checkout) → **`site-packages/implanet/_data/{kernels,maps}` (pip default — assets live *with* the package)** → `~/.cache/implanet/...` (only if `_data` is read-only). The package-dir default is a deliberate user choice; `implanet/_data/` is gitignored and never shipped in the wheel (45 KB, JSON registries only). `implanet.fetch` is the packaged bulk-downloader behind the `implanet-fetch` entry point.

The registries are duplicated into `implanet/assets/data/` so wheels ship them (the loader prefers the repo `maps/*.json`, falls back to the packaged copy). **After editing either registry, run `python scripts/sync_registry.py`** — `tests/test_assets.py` fails if the repo and packaged copies drift.

## Things to watch out for

- The `view_direction` / `sun_direction` direction conventions are easy to flip — `view_direction_from_earth()` deliberately returns the body→Earth vector and the docstring tells the caller to **negate it** before feeding to `render_disk`.
- The Sun is intentionally missing from `_BODY_INFO`: rendering the Sun calls for `ambient=1.0` (flat shading), not a sun-direction lookup. Same applies to SAR mosaics like Venus where pixel values already encode reflectance.
- `Layer 1` (`projection.py`), `Layer 2` (`render.py`), and `Layer 3` (`overlays.py`) only depend on numpy + Pillow. `plot.py` (Layer 4) is the only place below `ephemeris.py` that touches matplotlib; don't import matplotlib from Layers 1–3, and don't import spiceypy below `ephemeris.py` — the optional-dependency boundary on `spiceypy` is load-bearing.
- Examples generate large output trees under `examples/figures*/` and `examples/animations/`; these are gitignored regeneratable artifacts, not source.

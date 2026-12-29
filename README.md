# implanet

Draw a planet as seen from any direction, with the Sun where it really was, straight into a matplotlib figure.

<p align="center">
<img src="https://raw.githubusercontent.com/jiutongzhao/implanet/main/figures/quickstart/hero.png" alt="Earth with graticule and terminator, the Moon, Mars from above the north pole, and Jupiter from three radii away" width="100%">
</p>

implanet wraps an equirectangular map around a sphere and projects it to a disk. Maps of 21 bodies download on first use, and the Sun direction can come from SPICE for any UTC time.

## Install

```bash
pip install implanet
```

Python 3.8 or later. Maps and SPICE kernels are not in the package; each one downloads the first time you need it.

## Quick start

```python
from implanet import plot_disk

fig, ax = plot_disk("Mars", view_direction="yz", sun_direction=(1, 0.4, 0.2))
fig.savefig("mars.png", dpi=150)
```

That draws the disk, a 30° graticule, the limb and the day-night terminator. Pass `ax=` to draw into your own figure.

If you only want the image, `render_disk` returns it as a `uint8` RGBA array with transparent corners:

```python
from PIL import Image
from implanet import render_disk

img = render_disk("Jupiter", view_direction="yz", sun_direction=(1, 0.5, 0.1), size=600)
Image.fromarray(img).save("jupiter.png")
```

The first argument can be a body name, an image path, a PIL image or an array.

## Real geometry from SPICE

The Moon as seen from Earth, with its actual phase and libration:

```python
from implanet import plot_disk, sun_direction, view_direction_from_earth

utc = "2026-05-23T12:00:00"
plot_disk("Moon",
          view_direction=-view_direction_from_earth("Moon", utc),   # note the minus sign
          sun_direction=sun_direction("Moon", utc))
```

The first call downloads about 32 MB of NAIF kernels.

## Directions

Vectors are in the body-fixed IAU frame: +Z is the north pole, +X is longitude 0° on the equator, +Y is 90° E. Two arguments are easy to flip:

- `view_direction` points from the **camera to the planet**.
- `sun_direction` points from the **planet to the Sun**.

`view_direction` also accepts a preset name:

| Preset | Camera on | Centre of the disk |
|---|---|---|
| `"yz"` or `"x"` | +X | 0° |
| `"-yz"` or `"-x"` | −X | 180° |
| `"xz"` or `"y"` | +Y | 90° E |
| `"-xz"` or `"-y"` | −Y | 90° W |
| `"xy"` or `"z"` | +Z | north pole |
| `"-xy"` or `"-z"` | −Z | south pole |

## What else it does

| To | Use | More |
|---|---|---|
| Put the camera at a finite distance | `distance=3` (planet radii) | [guide](https://github.com/jiutongzhao/implanet/blob/main/docs/guide.md#camera-distance) |
| Change the shading law, smooth the limb, add an atmosphere | `shading=`, `linear_light=`, `antialias=`, `atmosphere=` | [guide](https://github.com/jiutongzhao/implanet/blob/main/docs/guide.md#shading) |
| Draw the overlays yourself | `graticule_segments`, `disk_terminator`, `limb_circle` | [guide](https://github.com/jiutongzhao/implanet/blob/main/docs/guide.md#drawing-the-overlays-yourself) |
| Shade a flat map and mark its terminator | `render_flatmap`, `flatmap_terminator` | [guide](https://github.com/jiutongzhao/implanet/blob/main/docs/guide.md#flat-maps) |
| Render the view from a spacecraft | `spiceypy` and `render_disk` | [guide](https://github.com/jiutongzhao/implanet/blob/main/docs/guide.md#view-from-a-spacecraft) |
| Get a caption with the map credit and geometry | `render_info(...)["caption"]` | [guide](https://github.com/jiutongzhao/implanet/blob/main/docs/guide.md#captions) |

Every parameter is documented in the docstrings, for example `help(implanet.render_disk)`. The projection and sampling maths are in [how it works](https://github.com/jiutongzhao/implanet/blob/main/docs/how-it-works.md), and there are more pictures in the [gallery](https://github.com/jiutongzhao/implanet/blob/main/figures/README.md).

## Maps

```python
import implanet

implanet.show_maps()                                # every map and whether it is on disk
implanet.get_texture("Mars")                        # path to the default Mars map
implanet.get_texture("Moon", "lroc_color_2019")     # path to a specific variant
```

`implanet-fetch` downloads maps in bulk from the shell. Set `IMPLANET_CACHE` to choose where they are stored. Details are in the [guide](https://github.com/jiutongzhao/implanet/blob/main/docs/guide.md#maps-and-the-cache).

## Credit

The code is MIT-licensed. The maps and kernels are not ours: they come from NASA, ESA, JAXA, CNSA, USGS and community providers, under their own terms. In a paper or talk, credit both the mission and the map provider. `implanet.show_attribution("Mars")` prints the wording, and [ATTRIBUTION.md](https://github.com/jiutongzhao/implanet/blob/main/ATTRIBUTION.md) lists all of it.

To cite implanet:

```bibtex
@software{implanet,
  title  = {implanet: orthographic planet renderer with SPICE-driven sun lighting},
  author = {Zhao, Jiutong},
  year   = {2026},
  url    = {https://github.com/jiutongzhao/implanet}
}
```

If you use the SPICE functions, also cite [Acton (1996)](https://doi.org/10.1016/0032-0633(95)00107-7) and [Acton et al. (2018)](https://doi.org/10.1016/j.pss.2017.02.013).

## Development

```bash
pip install -e .[test]
pytest tests/
```

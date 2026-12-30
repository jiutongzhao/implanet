# Guide

- [Captions](#captions)
- [Drawing the overlays yourself](#drawing-the-overlays-yourself)
- [Camera distance](#camera-distance)
- [Shading](#shading)
- [Flat maps](#flat-maps)
- [View from a spacecraft](#view-from-a-spacecraft)
- [Renders next to real photos](#renders-next-to-real-photos)
- [Maps and the cache](#maps-and-the-cache)

Parameters are documented in the docstrings; this page covers what is easier to show with an example. For the direction conventions and the preset view names, see the [README](../README.md#directions).

## Captions

`render_info` takes the same view and Sun arguments as `render_disk` and describes the result:

```python
from implanet import render_info

info = render_info("Mars", view_direction="yz", sun_direction=(1, 0, 0.3))
print(info["caption"])
```

```
Mars / sss · sub-obs 0°N 0°E · sun (1.00, 0.00, 0.30) · Solar System Scope (CC BY 4.0). Underlying data: NASA MGS MOLA team; Viking Orbiter; USGS Astrogeology.
```

The dict also has `info["texture"]` (mission, licence, citation), `info["camera"]` (sub-observer latitude and longitude, projection) and `info["sun"]` (sub-solar latitude and longitude). The texture fields are filled in only when the map is in the catalogue; for a plain array they are `None`.

## Drawing the overlays yourself

`plot_disk` covers most figures. When you want full control, put the image on your own axes and add the overlays one by one. The disk always spans [-1, 1] planet radii, and `margin` sets the half-width of the image, so 1.05 leaves a 5% border.

```python
import matplotlib.pyplot as plt
from implanet import disk_terminator, graticule_segments, limb_circle, render_disk

view = (-1, -0.2, -0.3)
sun = (1, 0.5, 0.4)
margin = 1.05

img = render_disk("Earth", view_direction=view, sun_direction=sun, size=600, margin=margin)

fig, ax = plt.subplots(figsize=(6, 6))
ax.imshow(img, extent=(-margin, margin, -margin, margin))

grid = graticule_segments(view, lat_step_deg=30, lon_step_deg=30)
for x, y in zip(*grid["parallels"]):
    ax.plot(x, y, ":", color="0.25", lw=0.7)
for x, y in zip(*grid["meridians"]):
    ax.plot(x, y, ":", color="0.25", lw=0.7)
for x, y in zip(*disk_terminator(view, sun)):
    ax.plot(x, y, "--", color="white", lw=1.2)
ax.plot(*limb_circle(), "-", color="black", lw=1.0)

ax.set_xlabel("x [planet radii]")
ax.set_ylabel("y [planet radii]")
fig.savefig("earth.png", dpi=150)
```

`graticule_segments` and `disk_terminator` return lists of polylines, already clipped at the limb. They need explicit vectors; to use a preset name, convert it first with `view, up = resolve_view("xy")` and pass both.

## Camera distance

By default the camera is infinitely far away (orthographic projection), so you see a full hemisphere. Set `distance`, in planet radii from the centre, to bring it closer:

```python
from implanet import plot_disk

plot_disk("Earth", view_direction="yz", sun_direction=(1, 0.35, 0.45), distance=3)
```

![Earth from infinity down to 1.8 radii](../figures/perspective/earth_ladder.png)

A nearer camera sees less of the surface: the visible cap has an angular radius of `arccos(1/distance)`, about 71° at 3 radii. The disk is always scaled to fill [-1, 1], so its size in the image does not change with distance.

If you draw the overlays yourself, pass the same `distance` to `graticule_segments` and `disk_terminator`.

## Shading

With a `sun_direction`, the default is Lambert shading. These options change the look, and all of them are off by default:

| Argument | Effect |
|---|---|
| `shading="lommel-seeliger"` | The usual law for the Moon and Mercury: a full disk is evenly bright and the terminator is sharp. |
| `shading="minnaert"` | Limb darkening you can tune with `minnaert_k`. 1 is the same as Lambert; 0.5 gives an evenly bright full disk. |
| `linear_light=True` | Applies the shading in linear light instead of to the sRGB values, which gives a brighter, more natural falloff. |
| `antialias=True` | Smooths the edge of the disk. |
| `atmosphere="#7fb2ff"` | Adds a coloured glow at the limb and a thin halo outside it. Tune it with `atmosphere_strength` and `atmosphere_height`. |

```python
from implanet import render_disk

earth = render_disk("Earth", "yz", sun_direction=(1, 1, 0.45), ambient=0.02, margin=1.12,
                    linear_light=True, antialias=True, atmosphere="#7fb2ff")
moon = render_disk("Moon", "yz", sun_direction=(1, 1.6, 0.2), ambient=0.02,
                   linear_light=True, antialias=True, shading="lommel-seeliger")
```

![No Sun, default Lambert, and the options above](../figures/shading/shading_compare.png)

- With `linear_light=True`, lower `ambient` to about 0.01–0.03. The default 0.15 would show the night side at about 43% brightness.
- The atmosphere is decoration, not radiative transfer. Do not measure anything from it.
- Lommel-Seeliger and Minnaert can go above 1 near a sunlit limb, where the image is clipped at white.
- For `plot_disk`, pass these as `render_kwargs={...}`. Its black limb line covers the smooth edge and the halo, so also set `show_limb=False`.
- The Sun should not be shaded, and neither should radar maps such as Venus `sss_surface`, whose pixel values are already reflectance. In `render_disk`, leave out `sun_direction`. In `plot_disk`, pass `sun_direction="off"`, because preset views are lit from (1, 0, 0) by default.

## Flat maps

`render_flatmap` shades the whole map in longitude and latitude, and `flatmap_terminator` gives the matching day-night line in degrees:

```python
import matplotlib.pyplot as plt
from implanet import flatmap_terminator, render_flatmap, sun_direction

sun = sun_direction("Earth", "2026-05-14T12:00:00")
flat = render_flatmap("Earth", sun_direction=sun, ambient=0.05, output_size=(900, 1800))

fig, ax = plt.subplots(figsize=(8, 4))
ax.imshow(flat, extent=(-180, 180, -90, 90))
for x, y in zip(*flatmap_terminator(sun)):
    ax.plot(x, y, "--", color="white", lw=1.4)
ax.set_xlabel("longitude [deg]")
ax.set_ylabel("latitude [deg]")
fig.savefig("earth_flatmap.png", dpi=150)
```

![Earth flat map with terminator](../figures/quickstart/earth_flatmap_terminator.png)

`rotation_lon_deg` shifts the map in longitude, which is handy for animating a rotation. Pass the same value to both functions.

## View from a spacecraft

implanet has no spacecraft helper. `render_disk` needs only two body-fixed vectors, and `spiceypy` can give you both. This is Mercury from MESSENGER, 80 minutes after its first flyby:

```python
import numpy as np
import spiceypy
from PIL import Image
from implanet import load_kernels, render_disk
from implanet.assets import get_kernel

load_kernels()                                                # leap seconds, constants, planets
spiceypy.furnsh(str(get_kernel("messenger_cruise")))          # MESSENGER trajectory, 20 MB

et = spiceypy.str2et("2008-01-14T20:24:00")
to_body = spiceypy.pxform("J2000", "IAU_MERCURY", et)         # inertial to body-fixed
craft, _ = spiceypy.spkpos("-236", et, "J2000", "LT", "199")  # Mercury to MESSENGER, km
sun, _ = spiceypy.spkpos("SUN", et, "J2000", "LT", "199")     # Mercury to Sun, km

img = render_disk("Mercury",
                  view_direction=-(to_body @ craft),          # camera to planet
                  sun_direction=to_body @ sun,
                  distance=np.linalg.norm(craft) / 2439.7,    # planet radii
                  shading="minnaert", minnaert_k=0.7,         # closer to a real surface
                  size=1024, ambient=0, antialias=True, background="black")
Image.fromarray(img).save("messenger_m1.png")
```

| implanet | MESSENGER |
|---|---|
| ![implanet render](../figures/flyby/messenger_m1_render.png) | ![MESSENGER photo](../figures/flyby/messenger_m1_nasa.jpg) |

The photo is [PIA10172](https://science.nasa.gov/photojournal/messengers-first-look-at-mercurys-previously-unseen-side/) (NASA/JHU-APL/Carnegie Institution of Washington), one wide-angle frame taken at that time. The viewpoint measured from its craters is within 0.2° of the one SPICE gives. The camera was tilted by about 2°, which the snippet ignores.

Before you compare a render with a photo, check how the photo was made. Some published global views are mosaics projected again to a different viewpoint, so the spacecraft's position does not reproduce them.

`maps/kernels.json` lists the other trajectories that `get_kernel` knows, such as Voyager, Galileo and New Horizons. More are in the [NAIF archive](https://naif.jpl.nasa.gov/pub/naif/pds/).

## Renders next to real photos

`examples/photo_comparison.py` repeats this for six photos:

![Six spacecraft photos, each next to an implanet render, with the same named landmarks outlined on both](../figures/photo_comparison/overview.jpg)

SPICE sets the viewpoint, the Sun and the distance. Only the camera's tilt is measured from the photo. The photos are cropped to the same framing.

Each landmark has the same outline on the photo and on the render, and none is drawn from the photo. The circles use the position and diameter in the [IAU gazetteer](https://planetarynames.wr.usgs.gov/). The irregular outlines (Galileo Regio, Dyfed Regio, Tombaugh Regio, Syrtis Major) follow a brightness level on the implanet map. The images without outlines are in [`figures/photo_comparison/`](../figures/photo_comparison/).

| Photo | UTC | How the time is known | Credit |
|---|---|---|---|
| Mercury, [PIA10172](https://science.nasa.gov/photojournal/messengers-first-look-at-mercurys-previously-unseen-side/) | 2008-01-14 20:24 | caption | NASA/JHU-APL/Carnegie |
| Ganymede, [PIA00716](https://science.nasa.gov/photojournal/ganymede-color-global/) | 1996-06-26 08:46 | caption | NASA/JPL |
| Europa, [PIA00502](https://science.nasa.gov/photojournal/pj-natural-and-false-color-views-of-europa/) | 1996-09-07 15:01 | distance in the caption | NASA/JPL/DLR |
| Pluto, [PIA19708](https://science.nasa.gov/photojournal/plutos-big-heart-in-color/) | 2015-07-13 20:18 | distance in the caption | NASA/JHUAPL/SwRI |
| Mars, [STScI-2003-22](https://hubblesite.org/contents/news-releases/2003/news-2003-22.html) | 2003-08-26 22:49 | matched to the surface\* | NASA, J. Bell (Cornell), M. Wolff (SSI) |
| Io, [PIA02308](https://science.nasa.gov/photojournal/global-image-of-io-true-color/) | 1999-07-02 05:24 | matched to the surface\* | NASA/JPL/University of Arizona |

\* The caption does not give a usable time, so the time was chosen to match the surface. For these two, the fit in longitude is not an independent check.

What still differs, and why:

- **Brightness towards the edge.** Real surfaces darken less towards the limb than the default Lambert shading. `shading="minnaert", minnaert_k=0.7` is closer: on the Mercury photo the brightness error, after matching the overall level, drops from 18% to 9%. It is better on the other five as well.
- **Colour and contrast.** They come from the map. The Europa and Pluto maps are greyscale, and many published photos have their contrast or colour enhanced.
- **Shadows at the terminator.** The planet is a smooth sphere here, so craters cast no new shadows. Any shadows you see are part of the map.
- **Weather.** Clouds, dust and polar caps change. The Mars map cannot show the haze and the large south polar cap of August 2003.

## Maps and the cache

`implanet.show_maps()` prints every map with its status:

| Status | Meaning |
|---|---|
| `cached` | on disk |
| `download` | fetched on first use |
| `generate` | built locally, no download |
| `manual` | not directly downloadable; `get_texture` tells you where to get it and where to put it |

To download many at once, use the shell or the matching Python function:

```bash
implanet-fetch                     # every map under 200 MB
implanet-fetch --body Mars         # one body
implanet-fetch --list              # what there is
implanet-fetch --where             # where it is stored
```

```python
from implanet import download_maps

paths = download_maps(body="Mars")
```

Files are stored inside the installed package, or in your user cache directory if that is read-only. To put them somewhere else, set `IMPLANET_CACHE`, or `IMPLANET_MAPS` and `IMPLANET_KERNELS` separately. In a clone of this repository, `maps/data/` and `kernels/` are used.

Some published maps start at longitude 0°, are upside down, or come inside a poster frame. `get_texture` corrects these after the download, so every file it returns is 2:1 with north at the top and its left edge at 180° W.

You can also use your own map. It must be equirectangular, twice as wide as it is high, with north at the top. If its left edge is at longitude 0° instead of 180° W, pass `lon0=0`. Arrays can be 8-bit, 16-bit or float; a float array with no value above 1 is read as 0–1, any other as 0–255.

Pass very large maps such as `get_texture("Mars", "viking_mdim21_1km")` to `render_disk` as a path. Opening them yourself with `Image.open` fails because Pillow limits image size.

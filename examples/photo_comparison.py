"""Spacecraft photos next to implanet renders with the same geometry.

For each photo, SPICE gives the camera position, the Sun direction and the
distance at the time the photo was taken. Only the camera's rotation about its
line of sight (`roll`) is measured on the photo, because camera pointing is not
in the trajectory kernels.

The overview draws the same named landmarks on the photo and on the render. No
outline is taken from the photo, so an outline that fits the photo is a check
on the geometry (except in longitude where the time is from "surface").

    python examples/photo_comparison.py            # all
    python examples/photo_comparison.py Ganymede   # one body

The photos in figures/photo_comparison/photos/ are NASA images, cropped so that
the disc has the same size and position as in the render. The Jupiter-moon
trajectories are part of the 80 MB `galileo_tour` kernel.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import spiceypy
from PIL import Image, ImageFilter

from implanet import get_texture, load_kernels, render_disk
from implanet.assets import get_kernel
from implanet.overlays import _polyline_segments, _project
from implanet.projection import camera_basis

REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "figures" / "photo_comparison"
PHOTOS = OUT / "photos"
MARGIN = 1.04
SIZE = 800

# How the time was found:
#   caption: the photo's caption gives the time
#   range:   the caption gives the date and the distance, which fix the time
#   surface: only the date is known; the time is the one that matches the
#            surface features
SCENES = [
    # body, photo id, observer, SPICE id, kernel, UTC, time from, roll (deg)
    ("Mercury", "PIA10172", "MESSENGER", ("-236", "199"), "messenger_cruise",
     "2008-01-14T20:24:00", "caption", -1.8),
    ("Ganymede", "PIA00716", "Galileo", ("-77", "503"), "galileo_tour",
     "1996-06-26T08:46:04", "caption", -14.7),
    ("Europa", "PIA00502", "Galileo", ("-77", "502"), "galileo_tour",
     "1996-09-07T15:01:00", "range", 0.4),
    ("Pluto", "PIA19708", "New Horizons", ("-98", "999"), "new_horizons_pluto",
     "2015-07-13T20:18:00", "range", 0.9),
    ("Mars", "STScI-2003-22", "Hubble", ("399", "4"), None,
     "2003-08-26T22:49:00", "surface", 0.1),
    ("Io", "PIA02308", "Galileo", ("-77", "501"), "galileo_tour",
     "1999-07-02T05:24:00", "surface", -0.1),
]

# Named landmarks: name, latitude, east longitude, size. Positions and diameters
# are from the IAU gazetteer (planetarynames.wr.usgs.gov).
#   a number is a diameter in km, drawn as a circle
#   ("edge", level) follows that brightness level on the implanet map, for
#   regions that are not round
LANDMARKS = {
    "Mercury": [("Caloris Planitia", 31.7, 162.0, 1500),
                ("Raditladi", 27.2, 119.1, 258),
                ("Mozart", 7.7, 169.4, 241),
                ("Eminescu", 10.7, 114.2, 129)],
    "Ganymede": [("Galileo Regio", 45.0, -127.0, ("edge", 104)),
                 ("Memphis Facula", 14.1, -131.9, 361),
                 ("Osiris", -38.0, -166.3, 107)],
    "Europa": [("Dyfed Regio", 10.0, 110.0, ("edge", 114)),
               ("Pwyll", -25.2, 88.6, 45),
               ("Callanish", -16.7, 25.5, 107)],
    "Pluto": [("Tombaugh Regio", 7.6, -176.8, ("edge", 131)),
              ("Burney", 45.7, 133.8, 296),
              ("Elliot", 12.0, 138.9, 96)],
    "Mars": [("Syrtis Major", 9.2, 67.1, ("edge", 76)),
             ("Hellas Planitia", -42.4, 70.5, 2299),
             ("Schiaparelli", -2.7, 16.8, 459)],
    "Io": [("Prometheus", -1.5, -153.9, 439),
           ("Amirani", 25.0, -115.2, 415),
           ("Volund", 29.3, -171.8, 427)],
}
COLORS = ("#00e5ff", "#ff5cf0", "#ffffff", "#7dff5a")


def geometry(body: str, observer: str, target: str, utc: str):
    """Body-fixed (planet -> camera in radii, planet -> Sun) at `utc`."""
    et = spiceypy.str2et(utc)
    to_target, light_time = spiceypy.spkpos(target, et, "J2000", "LT", observer)
    et -= light_time                       # when the light left the surface
    to_body = spiceypy.pxform("J2000", f"IAU_{body.upper()}", et)
    sun, _ = spiceypy.spkpos("SUN", et, "J2000", "LT", target)
    naif_id = spiceypy.bodn2c(body)
    radius = np.mean(spiceypy.bodvcd(naif_id, "RADII", 3)[1])
    return to_body @ -to_target / radius, to_body @ sun


def rolled_up(view, roll_deg: float) -> np.ndarray:
    """`up` vector that turns the camera by `roll_deg` from north-up."""
    right, up, _ = camera_basis(view, (0, 0, 1))
    roll = np.radians(roll_deg)
    return up * np.cos(roll) + right * np.sin(roll)


def unit_vector(lat, lon) -> np.ndarray:
    lat, lon = np.radians(lat), np.radians(lon)
    return np.stack([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon),
                     np.sin(lat)], axis=-1)


def outline(body: str, lat: float, lon: float, size) -> np.ndarray:
    """Unit vectors along the outline of a landmark."""
    if not isinstance(size, tuple):                  # circle of `size` km
        radii = spiceypy.bodvcd(spiceypy.bodn2c(body), "RADII", 3)[1]
        angle = size / 2 / np.mean(radii)
        center = unit_vector(lat, lon)
        east = unit_vector(0, lon + 90)
        north = np.cross(center, east)
        t = np.linspace(0, 2 * np.pi, 181)[:, None]
        return (np.cos(angle) * center
                + np.sin(angle) * (np.cos(t) * east + np.sin(t) * north))

    # The smallest closed contour of the smoothed map that surrounds the centre.
    from matplotlib.figure import Figure
    from matplotlib.path import Path as Polygon

    per_deg = 4
    grid = (360 * per_deg, 180 * per_deg)
    texture = Image.open(get_texture(body)).convert("L").resize(grid, Image.HAMMING)
    values = np.asarray(texture.filter(ImageFilter.GaussianBlur(1.5 * per_deg)), float)
    values = np.roll(values, -round(lon * per_deg), axis=1)      # centre on `lon`
    lats = 90 - (np.arange(grid[1]) + 0.5) / per_deg
    lons = round(lon * per_deg) / per_deg - 180 + (np.arange(grid[0]) + 0.5) / per_deg
    lines = Figure().subplots().contour(lons, lats, values, [size[1]]).allsegs[0]
    around = [line for line in lines
              if len(line) > 3 and Polygon(line).contains_point((lon, lat))]
    line = min(around, key=len)
    return unit_vector(line[:, 1], line[:, 0])


def draw_landmarks(ax, scene) -> None:
    from matplotlib.patheffects import withStroke

    body, _, _, (observer, target), _, utc, _, roll = scene
    camera, _ = geometry(body, observer, target, utc)
    axes = camera_basis(-camera, rolled_up(-camera, roll))
    halo = [withStroke(linewidth=2.2, foreground="black")]
    for color, (name, *place) in zip(COLORS, LANDMARKS[body]):
        points = _project(outline(body, *place), *axes, np.linalg.norm(camera))
        xs, ys = _polyline_segments(points, points[:, 2] <= 0)
        for x, y in zip(xs, ys):
            ax.plot(x, y, color=color, lw=1.1, path_effects=halo)
        x, y = np.concatenate(xs), np.concatenate(ys)
        ax.text(np.clip((x.min() + x.max()) / 2, -0.75, 0.75), y.max() + 0.02,
                name, color=color, fontsize=8, ha="center", va="bottom",
                path_effects=halo)


def render(scene, **options) -> np.ndarray:
    body, _, _, (observer, target), _, utc, _, roll = scene
    camera, sun = geometry(body, observer, target, utc)
    options = {"shading": "minnaert", "minnaert_k": 0.7, "antialias": True,
               **options}
    return render_disk(body, view_direction=-camera, sun_direction=sun,
                       up=rolled_up(-camera, roll),
                       distance=np.linalg.norm(camera), ambient=0,
                       size=SIZE, margin=MARGIN, background="black", **options)


def overview(done) -> None:
    import matplotlib.pyplot as plt

    ncol = 4                               # two photo/render pairs per row
    nrow = -(-len(done) * 2 // ncol)
    fig, axes = plt.subplots(nrow, ncol, figsize=(3.6 * ncol, 3.85 * nrow),
                             facecolor="black", squeeze=False)
    for ax in axes.flat:
        ax.axis("off")
    for i, (scene, photo, img) in enumerate(done):
        pair = axes.flat[2 * i:2 * i + 2]
        for ax, picture, label in zip(pair, (photo, img), (scene[2], "implanet")):
            ax.imshow(picture, cmap="gray", vmin=0, vmax=255,
                      extent=(-MARGIN, MARGIN, -MARGIN, MARGIN))
            draw_landmarks(ax, scene)
            ax.set_title(f"{scene[0]}, {label}", color="white", fontsize=11)
    fig.subplots_adjust(0.005, 0.005, 0.995, 0.96, wspace=0.02, hspace=0.12)
    fig.savefig(OUT / "overview.jpg", dpi=130, facecolor="black",
                pil_kwargs={"quality": 90})
    plt.close(fig)


def main(names) -> int:
    load_kernels()
    scenes = [s for s in SCENES if not names or s[0] in names]
    done = []
    for scene in scenes:
        if scene[4]:
            spiceypy.furnsh(str(get_kernel(scene[4])))
        img = render(scene)
        Image.fromarray(img).save(OUT / f"{scene[0].lower()}_render.jpg", quality=92)
        done.append((scene, np.asarray(Image.open(PHOTOS / f"{scene[0].lower()}.jpg")), img))
        print("wrote", scene[0])
    if not names:
        overview(done)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

# How it works

`render_disk` finds, for every output pixel, which point of the planet it shows, looks up the map colour there, and multiplies it by the illumination. Everything is a NumPy array operation; there is no per-pixel loop.

## 1. Camera

`camera_basis(view_direction, up)` builds three perpendicular unit vectors:

```
forward = normalize(view_direction)
right   = normalize(forward × up)
up_axis = right × forward
```

`up` only decides how the image is rolled. With the default, the north pole, every image is north-up. Looking straight down a pole, that default is parallel to `forward` and raises `ValueError`, so pass another vector such as `up=(0, 1, 0)`. The preset names already do this.

To roll the image by an angle, pass a rotated `up`.

## 2. Pixel to surface point

Pixel (px, py) has image coordinates, in units of the disk radius R in pixels,

```
u =  (px − cx) / R
v = −(py − cy) / R
```

Pixels with u² + v² > 1 miss the planet. The others show the point

```
P = u·right + v·up_axis − √(1 − u² − v²)·forward
```

which is also the outward normal, because the sphere has unit radius (`orthographic_rays`).

With `distance = d`, each pixel is instead a ray from the camera at −d·forward, intersected with the sphere (`perspective_rays`). The ray angles are scaled so that the limb still falls on u² + v² = 1. Points are visible when P·forward ≤ −1/d.

## 3. Surface point to map colour

```
lat = arcsin(Pz)
lon = atan2(Py, Px)
```

`sphere_to_uv` turns these into fractions of the map width and height, with `lon0` the longitude of the left edge. The colour is a bilinear mix of the four nearest map pixels. It wraps around in longitude, so there is no visible seam, and stops at the poles in latitude.

Four pixels are not enough when the map is much finer than the image: an 8192-pixel map has about five map pixels per image pixel on a 512-pixel disk. The map is therefore first smoothed and shrunk to one map pixel per image pixel at the centre of the disk. `prefilter=False` turns this off.

## 4. Illumination

With the unit vector s towards the Sun and c towards the camera, μ₀ = max(0, P·s) and μ = P·c. The colour is multiplied by

```
ambient + (1 − ambient)·f
```

| `shading` | f |
|---|---|
| `"lambert"` | μ₀ |
| `"minnaert"` | μ₀ᵏ·μᵏ⁻¹, with k = `minnaert_k` |
| `"lommel-seeliger"` | 2μ₀ / (μ₀ + μ) |

With `linear_light=True` the colour is decoded from sRGB before the multiplication and encoded again afterwards.

## 5. Outside the disk

The background is transparent unless you pass `background`. With `antialias=True`, pixels on the edge are mixed in proportion to how much of the pixel the disk covers.

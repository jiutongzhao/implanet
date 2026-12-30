"""High-level rendering of a planet view from an equirectangular texture."""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Sequence, Tuple, Union

import numpy as np
from PIL import Image

from implanet.projection import (
    _orthographic_points,
    _perspective_points,
    _pixel_grid,
    camera_basis,
    orthographic_rays,
    perspective_rays,
    resolve_view,
    sphere_to_uv,
)


ArrayLike = Union[np.ndarray, "Image.Image", str, "os.PathLike"]
Vec3 = Union[Sequence[float], str]

# File suffixes that mark a string as a path (rather than a body name).
_IMAGE_SUFFIXES = frozenset({
    ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp", ".gif",
    ".ppm", ".pgm",
})


def _looks_like_path(s: str) -> bool:
    """True iff `s` should be treated as a file path, not a body name."""
    if "/" in s or "\\" in s or s.startswith("~"):
        return True
    suffix = Path(s).suffix.lower()
    return suffix in _IMAGE_SUFFIXES


_PILLOW_LIMIT_LOCK = threading.Lock()


def _open_image(path: Path) -> Image.Image:
    """``Image.open`` without Pillow's size limit for maps we catalogue.

    Pillow refuses images above about 179 megapixels as possible
    decompression bombs. Some registry maps are larger (Mars Viking 1 km);
    those are known files, so the limit is lifted for them only.
    """
    from implanet.assets import maps_dir
    from implanet.assets._registry import texture_entries
    if (not any(e.get("filename") == path.name for e in texture_entries())
            or path.resolve().parent != maps_dir().resolve()):
        return Image.open(path)
    with _PILLOW_LIMIT_LOCK:
        limit = Image.MAX_IMAGE_PIXELS
        Image.MAX_IMAGE_PIXELS = None
        try:
            return Image.open(path)
        finally:
            Image.MAX_IMAGE_PIXELS = limit


def _open_texture(texture):
    """Return a PIL.Image (or ndarray) for `texture`.

    Resolution order for a string input:
      1. existing path on disk
      2. file-path-looking string (has separator or image suffix) → open
      3. otherwise treat as a body name and route through ``get_texture``
    """
    if isinstance(texture, (str, os.PathLike)):
        s = os.fspath(texture)
        p = Path(s)
        if p.exists():
            return _open_image(p)
        if isinstance(texture, os.PathLike) or _looks_like_path(s):
            # Caller meant a path — propagate the canonical FileNotFoundError.
            return _open_image(p)
        # Body name: look it up in the texture registry.
        try:
            from implanet.assets import get_texture
            return _open_image(get_texture(s))
        except KeyError as exc:
            raise FileNotFoundError(
                f"Texture {s!r} is neither an existing file nor a known "
                f"body name. Pass a path to an equirectangular image, or "
                f"a body listed by `implanet.show_maps()`."
            ) from exc
    return texture


def _to_rgb_uint8(color) -> tuple:
    """Coerce a background color into an ``(r, g, b)`` uint8 tuple.

    Accepts:
      * an iterable of three numbers in [0, 255] (legacy form), or
      * any matplotlib-style color spec: a named color (``"white"``,
        ``"tab:blue"``), a hex string (``"#ff0000"``, ``"#f00"``), or
        a greyscale level (``"0.25"``).

    Strings are resolved through ``matplotlib.colors.to_rgb`` (imported
    lazily — render.py's module-level imports stay numpy + Pillow only).
    """
    if isinstance(color, str):
        from matplotlib.colors import to_rgb       # lazy: keeps Layer-2
                                                   # mpl-free at import
        r, g, b = to_rgb(color)                    # floats in [0, 1]
        return (int(round(r * 255)),
                int(round(g * 255)),
                int(round(b * 255)))
    return tuple(color)


_SHADING_MODELS = ("lambert", "minnaert", "lommel-seeliger")

# Twilight wrap for the atmosphere layer: scattered light reaches this far
# (in cos-incidence units) past the geometric terminator.
_ATMOSPHERE_TWILIGHT = 0.2
# Exponent of the on-disk rim term ``(1 - mu)**p``; larger hugs the limb.
_ATMOSPHERE_RIM_POWER = 3.0


def _srgb_to_linear(c: np.ndarray) -> np.ndarray:
    """sRGB-encoded values on a 0-255 scale -> linear light, same scale."""
    x = np.clip(c / 255.0, 0.0, None)
    lin = np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)
    return lin * 255.0


def _linear_to_srgb(c: np.ndarray) -> np.ndarray:
    """Linear light on a 0-255 scale -> sRGB-encoded values, same scale."""
    x = np.clip(c / 255.0, 0.0, None)
    enc = np.where(x <= 0.0031308, 12.92 * x,
                   1.055 * x ** (1.0 / 2.4) - 0.055)
    return enc * 255.0


def _as_texture_array(texture: ArrayLike, fit=None) -> np.ndarray:
    """Load any accepted texture as an (H, W, C) array on the 0-255 scale.

    `fit` is an optional ``(width, height)`` limit; see :func:`_shrink`.
    """
    # Resolve str → path / body-name, leaving ndarray / PIL.Image alone.
    texture = _open_texture(texture)
    if isinstance(texture, Image.Image) and (
            texture.mode in ("I", "F") or texture.mode.startswith("I;16")):
        # High-bit-depth greyscale: Pillow would clip these to 8 bits.
        high_bit = np.asarray(texture)
        texture = (np.clip(high_bit, 0, 65535).astype(np.uint16)
                   if texture.mode == "I" else high_bit)
    elif isinstance(texture, Image.Image):
        # Renderer handles 1/3/4-channel arrays; coerce palette, CMYK,
        # YCbCr, etc. to RGB so samples are real colours, not indices.
        if texture.mode not in ("L", "RGB", "RGBA"):
            texture = texture.convert("RGB")
        if fit is not None:
            # Same as _shrink, minus two full-size copies of a large map.
            new = _fitted_size(*texture.size, *fit)
            if new != texture.size:
                texture = texture.resize(new, Image.HAMMING)
        texture = np.asarray(texture)
    tex = np.asarray(texture)
    if tex.ndim == 2:
        tex = tex[..., None]
    elif tex.ndim != 3:
        raise ValueError("Texture must be 2D (HxW) or 3D (HxWxC).")
    tex = _to_8bit_scale(tex)
    return tex if fit is None else _shrink(tex, *fit)


def _to_8bit_scale(tex: np.ndarray) -> np.ndarray:
    """Bring a map to the 0-255 scale; arrays already on it pass through."""
    if tex.dtype == bool:
        return tex.astype(np.uint8) * np.uint8(255)
    if tex.dtype.kind == "f" and np.fmax.reduce(tex, axis=None) <= 1.0:
        return tex * tex.dtype.type(255)
    if tex.dtype == np.uint16 and tex.max() > 255:
        return tex.astype(np.float32) / np.float32(257)
    return tex


def _fitted_size(w: int, h: int, width: float, height: float):
    return (min(w, max(1, int(np.ceil(width)))),
            min(h, max(1, int(np.ceil(height)))))


def _shrink(tex: np.ndarray, width: float, height: float) -> np.ndarray:
    """Low-pass `tex` down to at most `width` x `height` pixels.

    Bilinear sampling reads four texels per output pixel. When the map has
    more detail than the output, the rest is skipped and fine texture turns
    into noise; averaging it first avoids that.
    """
    h, w, c = tex.shape
    new = _fitted_size(w, h, width, height)
    if new == (w, h):
        return tex
    if tex.dtype == np.uint8 and c <= 4:
        im = Image.fromarray(tex[..., 0] if c == 1 else tex)
        out = np.asarray(im.resize(new, Image.HAMMING))
        return out[..., None] if c == 1 else out
    return np.stack([
        np.asarray(Image.fromarray(tex[..., i].astype(np.float32))
                   .resize(new, Image.HAMMING))
        for i in range(c)
    ], axis=-1)


def _sample_bilinear(texture: np.ndarray, u: np.ndarray, v: np.ndarray) -> np.ndarray:
    """Bilinear sample with wraparound in u, clamp in v."""
    h, w, c = texture.shape

    # Pixel-center sampling: texture[0,0] sits at u=0.5/w, v=0.5/h.
    fx = u * w - 0.5
    fy = v * h - 0.5

    x0 = np.floor(fx).astype(np.int64)
    y0 = np.floor(fy).astype(np.int64)
    tx = (fx - x0)[..., None]
    ty = (fy - y0)[..., None]

    x1 = x0 + 1
    y1 = y0 + 1

    x0w = np.mod(x0, w)
    x1w = np.mod(x1, w)
    y0c = np.clip(y0, 0, h - 1)
    y1c = np.clip(y1, 0, h - 1)

    c00 = texture[y0c, x0w]
    c10 = texture[y0c, x1w]
    c01 = texture[y1c, x0w]
    c11 = texture[y1c, x1w]

    top = c00 * (1.0 - tx) + c10 * tx
    bot = c01 * (1.0 - tx) + c11 * tx
    return top * (1.0 - ty) + bot * ty


def render_disk(
    texture: ArrayLike,
    view_direction: Vec3 = (1.0, 0.0, 0.0),
    up: Vec3 | None = None,
    size: Union[int, Tuple[int, int]] = 512,
    margin: float = 1.05,
    lon0: float = -np.pi,
    sun_direction: Vec3 | None = None,
    ambient: float = 0.15,
    background: Sequence[int] | str | None = None,
    distance: float | None = None,
    *,
    shading: str = "lambert",
    minnaert_k: float = 0.7,
    linear_light: bool = False,
    antialias: bool = False,
    atmosphere: Sequence[int] | str | None = None,
    atmosphere_strength: float = 0.6,
    atmosphere_height: float = 0.03,
    prefilter: bool = True,
):
    """Render an equirectangular planet map as viewed from `view_direction`.

    Returns
    -------
    image : ndarray, uint8
        Rendered disk, shape (H, W) for grayscale or (H, W, C) for color.
        Row 0 is the top of the image (image-space convention). The disk
        occupies ``[-1, +1]`` planet radii on both axes; off-disk pixels
        are transparent by default — the output is RGBA with alpha=0
        outside the disk and alpha=255 inside. Pass an opaque
        `background` to fill the corners instead.
        To plot with `matplotlib.imshow`, use
        ``extent=(-margin, +margin, -margin, +margin)``.

    Parameters
    ----------
    texture : str, path, ndarray, or PIL.Image
        Equirectangular map. Width spans longitude over 2*pi, height spans
        latitude over pi. Row 0 is the north pole. A str/Path is opened
        with Pillow (decoder chosen from the file's conventional type). A
        bare body name like ``"Mars"`` is looked up in the texture
        registry — equivalent to ``get_texture("Mars")``. Arrays may be
        8-bit, 16-bit, or float; a float array whose maximum is at most 1
        is read as 0-1, any other as 0-255.
    view_direction : 3-vector or preset name
        Direction from the camera toward the planet center, in planet-fixed
        coordinates. Need not be unit length. Accepts the preset strings
        documented in :func:`implanet.projection.resolve_view` — e.g.
        ``"yz"`` (prime-meridian view), ``"xy"`` (north pole), ``"-y"``
        (sub-observer at lon=−90°E).
    up : 3-vector or None
        World-space "up" hint. ``None`` defaults to the north pole (+Z),
        except for the polar view presets, which provide their own up.
    size : int or (height, width)
        Output image size. An int produces a square image.
    margin : float
        Padding around the planet disk. 1.0 = disk touches the shorter edge.
    lon0 : float
        Longitude (radians) corresponding to the texture's left edge. The
        default (-pi) means column 0 is at lon=-180 deg. Use 0.0 if your
        texture starts at the prime meridian.
    sun_direction : 3-vector or None
        If given, applies Lambertian shading. The vector points FROM the
        planet TOWARD the sun (in planet-fixed coordinates).
    ambient : float
        Ambient light term in [0, 1] used when `sun_direction` is set.
    background : None, 3-tuple of uint8, or color string
        Fill for pixels outside the planet disk. The default ``None``
        (or the strings ``"transparent"`` / ``"none"``) makes the
        off-disk region fully transparent — the output is RGBA with
        alpha=0 outside and alpha=255 inside the disk regardless of
        whether the input texture had an alpha channel. Pass an
        ``(r, g, b)`` triple in [0, 255] or any matplotlib color
        string (``"white"``, ``"#1f77b4"``, ``"0.25"``) for an opaque
        fill.
    distance : float or None
        Camera distance from the planet center, in planet radii. The
        default ``None`` renders an orthographic view (camera at
        infinity), exactly as before. A finite value > 1 switches to a
        perspective projection: the camera sits `distance` radii out and
        a nearer camera sees a smaller visible cap with stronger
        foreshortening toward the limb. Framing is silhouette-normalized,
        so the apparent disk still fills ``[-1, +1]`` and `margin`,
        `extent`, and the overlay coordinates keep their meaning. Must be
        > 1 (the camera must sit outside the sphere).
    shading : {"lambert", "minnaert", "lommel-seeliger"}
        Photometric model used when `sun_direction` is set. With
        ``mu0 = cos(incidence)`` and ``mu = cos(emission)``:

        * ``"lambert"`` (default) — ``mu0``. Independent of the viewer.
        * ``"minnaert"`` — ``mu0**k * mu**(k - 1)`` with ``k = minnaert_k``.
          ``k = 1`` is Lambert; ``k = 0.5`` gives a uniformly bright disk
          at zero phase. Use it to tune limb darkening per body.
        * ``"lommel-seeliger"`` — ``2 * mu0 / (mu0 + mu)``, the standard
          law for dark airless regolith (Moon, Mercury): no limb
          darkening at full phase.

        All three equal 1 at the sub-solar point seen at zero phase. The
        last two can exceed 1 near a sunlit limb; the result is clipped
        at white.
    minnaert_k : float
        Minnaert exponent, used only by ``shading="minnaert"``.
    linear_light : bool
        If True, decode the texture from sRGB to linear light before
        shading and re-encode afterwards, which is the physically correct
        place to multiply by an illumination factor. The default False
        multiplies the encoded values directly (legacy behaviour). Note
        that `ambient` is then a linear-light fraction: 0.15 displays at
        about 43 % brightness, so pick a smaller value (0.01-0.03).
    antialias : bool
        If True, the disk edge is blended by fractional pixel coverage
        instead of a hard in/out mask.
    atmosphere : None, 3-tuple of uint8, or color string
        Colour of an optional atmosphere layer (decorative, not a
        radiative-transfer model). Adds a rim glow that strengthens
        toward the limb on the disk and an exponentially fading halo just
        outside it; both follow the day side when `sun_direction` is set.
        Leave room for the halo with a larger `margin`.
    atmosphere_strength : float
        Peak opacity of the atmosphere layer at the limb, in [0, 1].
    atmosphere_height : float
        E-folding height of the off-disk halo, in planet radii.
    prefilter : bool
        If the map has more detail than the output can show, smooth it to
        the output resolution first, so fine texture does not turn into
        noise. No effect on maps coarser than the output. ``False``
        samples the map as it is.

    Examples
    --------
    Render the sub-observer hemisphere and save with PIL (pass the
    texture path straight in — no need to open it yourself):

        >>> from PIL import Image
        >>> img = render_disk("maps/data/earth_bluemarble_5400x2700.jpg",
        ...                   view_direction=(-1, 0, 0), size=400)
        >>> Image.fromarray(img).save("earth.png")

    Plot with matplotlib `imshow` — the disk lands at [-1, +1] on both
    axes, with a small `margin` cushion around it:

        >>> import matplotlib.pyplot as plt
        >>> img = render_disk(tex, view_direction=(-1, 0, 0),
        ...                   sun_direction=(1, 0, 0), margin=1.05)
        >>> fig, ax = plt.subplots()
        >>> ax.imshow(img, extent=(-1.05, 1.05, -1.05, 1.05))
        >>> ax.set_aspect("equal")

    Use SPICE for both vectors:

        >>> from implanet import sun_direction
        >>> sun = sun_direction("Mars", "2026-05-14T12:00:00")
        >>> img = render_disk(mars_tex,
        ...                   view_direction=(-1, 0, 0),
        ...                   sun_direction=sun)
        >>> img.shape, img.dtype
        ((512, 512, 3), dtype('uint8'))
    """
    fit = None
    if prefilter:
        # Aim for one texel per pixel at the disk centre, where a pixel
        # covers 1/radius_px radians (less for a nearby camera).
        *_, radius_px = _pixel_grid(size, margin)
        if distance is not None and distance > 1.0:
            radius_px *= np.sqrt((distance + 1.0) / (distance - 1.0))
        fit = (2.0 * np.pi * radius_px, np.pi * radius_px)
    tex = _as_texture_array(texture, fit)

    if shading not in _SHADING_MODELS:
        raise ValueError(
            f"Unknown shading model {shading!r}. Known models: "
            + ", ".join(_SHADING_MODELS)
        )

    view_direction, up = resolve_view(view_direction, up)
    right, up_axis, forward = camera_basis(view_direction, up)

    # The apparent disk is the unit circle in the image plane for both
    # projections. `coverage` is the fraction of each pixel inside it
    # (None = legacy hard mask); `r` is the image-plane radius.
    coverage = None
    if not antialias and atmosphere is None:
        if distance is None:
            points, mask = orthographic_rays(size, right, up_axis, forward,
                                             margin=margin)
        else:
            points, mask = perspective_rays(size, right, up_axis, forward,
                                            distance, margin=margin)
        safe_points = np.where(np.isnan(points), 0.0, points)
    else:
        if distance is not None and float(distance) <= 1.0:
            raise ValueError(
                f"distance must be > 1 planet radius (camera outside the "
                f"sphere); got {float(distance)!r}."
            )
        a, b, radius_px = _pixel_grid(size, margin)
        r = np.sqrt(a * a + b * b)
        # Pull off-disk pixels back onto the limb so edge pixels and the
        # halo sample the nearest limb point instead of garbage.
        pull = np.minimum(1.0, (1.0 - 1e-9) / np.maximum(r, 1e-12))
        if distance is None:
            safe_points, _ = _orthographic_points(a * pull, b * pull,
                                                  right, up_axis, forward)
        else:
            safe_points, _ = _perspective_points(a * pull, b * pull,
                                                 right, up_axis, forward,
                                                 float(distance))
        if antialias:
            coverage = np.clip((1.0 - r) * radius_px + 0.5, 0.0, 1.0)
        else:
            coverage = (r <= 1.0).astype(np.float64)
        mask = coverage > 0.0

    # Sample texture at every pixel (mask is applied at the end).
    u, v = sphere_to_uv(safe_points, lon0=lon0)
    sampled = _sample_bilinear(tex, u, v)  # (H, W, C)

    # Colour channels only — never touch alpha (LA = 2ch and RGBA = 4ch
    # carry it as the last channel), or the night side of an RGBA texture
    # would go semi-transparent.
    nc = sampled.shape[-1]
    ncol = nc - 1 if nc in (2, 4) else nc
    if linear_light:
        sampled[..., :ncol] = _srgb_to_linear(sampled[..., :ncol])

    # cos(emission): surface normal (== the point) against the direction
    # back to the camera. Only the non-Lambert laws and the atmosphere
    # depend on the viewer.
    mu = None
    if atmosphere is not None or (sun_direction is not None
                                  and shading != "lambert"):
        if distance is None:
            mu = -(safe_points @ forward)
        else:
            to_cam = -float(distance) * forward - safe_points
            to_cam /= np.linalg.norm(to_cam, axis=-1, keepdims=True)
            mu = np.einsum("...i,...i->...", safe_points, to_cam)
        mu = np.clip(mu, 0.0, 1.0)

    sun = None
    if sun_direction is not None:
        sun = np.asarray(sun_direction, dtype=np.float64)
        sun_norm = np.linalg.norm(sun)
        if sun_norm == 0.0:
            raise ValueError("`sun_direction` must be nonzero.")
        sun = sun / sun_norm
        # Surface normal at a point on the unit sphere equals the point itself.
        cos_i = np.clip(np.einsum("...i,i->...", safe_points, sun), 0.0, 1.0)
        if shading == "lambert":
            light = cos_i
        elif shading == "minnaert":
            k = float(minnaert_k)
            # Floor mu so k < 1 stays finite on the limb itself.
            light = cos_i ** k * np.maximum(mu, 1e-3) ** (k - 1.0)
        else:  # lommel-seeliger
            denom = cos_i + mu
            light = np.divide(2.0 * cos_i, denom,
                              out=np.zeros_like(cos_i), where=denom > 0.0)
        shade = ambient + (1.0 - ambient) * light
        sampled[..., :ncol] *= shade[..., None]

    # Atmosphere: rim glow on the disk + halo opacity outside it.
    atm_col = None
    halo = None
    if atmosphere is not None:
        atm_rgb = np.asarray(_to_rgb_uint8(atmosphere), dtype=np.float64)[:3]
        if linear_light:
            atm_rgb = _srgb_to_linear(atm_rgb)
        if ncol == 3:
            atm_col = atm_rgb
        elif ncol == 1:
            atm_col = np.array([atm_rgb.mean()])
        else:
            raise ValueError(
                "`atmosphere` needs an L, LA, RGB or RGBA texture."
            )
        strength = float(np.clip(atmosphere_strength, 0.0, 1.0))
        if sun is None:
            lit = 1.0
        else:
            wrap = np.einsum("...i,i->...", safe_points, sun)
            wrap = np.clip((wrap + _ATMOSPHERE_TWILIGHT)
                           / (1.0 + _ATMOSPHERE_TWILIGHT), 0.0, 1.0)
            lit = ambient + (1.0 - ambient) * wrap
        glow = strength * lit * (1.0 - mu) ** _ATMOSPHERE_RIM_POWER
        sampled[..., :ncol] += (atm_col - sampled[..., :ncol]) * glow[..., None]
        halo = strength * lit * np.exp(
            -np.clip(r - 1.0, 0.0, None) / float(atmosphere_height))

    transparent = background is None or (
        isinstance(background, str)
        and background.strip().lower() in ("transparent", "none")
    )

    if transparent:
        # Promote to RGBA: keep texture RGB inside the disk, fade alpha
        # to 0 outside. If the texture already carried alpha, preserve
        # it inside the disk.
        c = sampled.shape[-1]
        if c == 1:
            rgb = np.broadcast_to(sampled, sampled.shape[:-1] + (3,))
            tex_alpha = np.full(sampled.shape[:-1] + (1,), 255.0)
        elif c == 2:  # LA
            rgb = np.broadcast_to(sampled[..., :1], sampled.shape[:-1] + (3,))
            tex_alpha = sampled[..., 1:2]
        elif c == 3:
            rgb = sampled
            tex_alpha = np.full(sampled.shape[:-1] + (1,), 255.0)
        else:  # RGBA (or more)
            rgb = sampled[..., :3]
            tex_alpha = sampled[..., 3:4]
        if coverage is None:
            alpha = np.where(mask[..., None], tex_alpha, 0.0)
        else:
            # Straight-alpha "disk over halo": weights are the two
            # layers' contributions to the pixel's opacity (0-255).
            alpha = coverage[..., None] * tex_alpha
            if halo is not None:
                w_halo = ((1.0 - coverage) * halo * 255.0)[..., None]
                total = alpha + w_halo
                atm3 = np.broadcast_to(atm_col, (3,))
                # Round the blend: (c * w) / w lands a hair under c in
                # floats, and the final uint8 cast truncates.
                rgb = np.where(
                    w_halo > 0.0,
                    np.round((rgb * alpha + atm3 * w_halo)
                             / np.maximum(total, 1e-12), 6),
                    rgb,
                )
                alpha = total
        if linear_light:
            rgb = np.rint(_linear_to_srgb(rgb))
        out = np.concatenate([rgb, alpha], axis=-1)
        out = np.clip(out, 0.0, 255.0).astype(np.uint8)
        return out

    bg = np.asarray(_to_rgb_uint8(background), dtype=np.float64)
    if sampled.shape[-1] == 1:
        bg = np.array([bg.mean()])
    elif sampled.shape[-1] == 4:
        bg = np.concatenate([bg[:3], [0.0]])  # transparent background
    elif sampled.shape[-1] != 3:
        bg = np.zeros(sampled.shape[-1])
    if linear_light:
        bg[:ncol] = _srgb_to_linear(bg[:ncol])

    if coverage is None:
        out = np.where(mask[..., None], sampled, bg)
    else:
        bg_img = bg
        if halo is not None:
            bg_img = np.broadcast_to(bg, sampled.shape).copy()
            bg_img[..., :ncol] += (atm_col - bg_img[..., :ncol]) * halo[..., None]
            if nc in (2, 4):
                bg_img[..., -1] = np.maximum(bg_img[..., -1], halo * 255.0)
        cov = coverage[..., None]
        out = sampled * cov + bg_img * (1.0 - cov)
    if linear_light:
        out[..., :ncol] = np.rint(_linear_to_srgb(out[..., :ncol]))
    out = np.clip(out, 0.0, 255.0).astype(np.uint8)

    if out.shape[-1] == 1:
        out = out[..., 0]
    return out


def render_info(
    texture: ArrayLike | None = None,
    view_direction: Vec3 = (1.0, 0.0, 0.0),
    up: Vec3 | None = None,
    size: Union[int, Tuple[int, int]] = 512,
    margin: float = 1.05,
    lon0: float = -np.pi,
    sun_direction: Vec3 | None = None,
    ambient: float = 0.15,
    distance: float | None = None,
) -> dict:
    """Describe the texture + camera state behind a `render_disk` call.

    Same signature as `render_disk` (minus `background`); returns a
    nested dict you can drop into a figure caption / title / footnote.

    The ``texture`` field is populated only when `texture` is a str/Path
    (or a PIL.Image loaded via `Image.open`) whose filename matches a
    catalogued entry in ``maps/manifest.json``. For raw ndarray inputs
    we have no way to know what map it is, so those fields stay None.

    Returns
    -------
    dict with keys:

      ``texture`` — {body, variant, mission, instrument, citation,
                     license, filename, resolution} (or all None)
      ``camera``  — {view_direction, up, sub_observer_lat_deg,
                     sub_observer_lon_deg}
      ``sun``     — {sun_direction, sub_solar_lat_deg,
                     sub_solar_lon_deg, ambient} (or None if no sun)
      ``output``  — {size, margin, lon0}
      ``caption`` — single-line string suitable for figure captions

    Examples
    --------
        >>> from implanet import render_disk, render_info, get_texture
        >>> tex = get_texture("Mars")
        >>> img = render_disk(tex, view_direction=(-1, 0, 0),
        ...                   sun_direction=(1, 0, 0.3))
        >>> info = render_info(tex, view_direction=(-1, 0, 0),
        ...                    sun_direction=(1, 0, 0.3))
        >>> info["caption"]                                # doctest: +SKIP
        'Mars / sss · sub-obs 0°N 0°E · sun (1.00, 0.00, 0.30) · ...'
    """
    from implanet.overlays import subobserver_point

    # --- texture lookup ---------------------------------------------------
    tex_info = dict(body=None, variant=None, mission=None, instrument=None,
                    citation=None, license=None, filename=None,
                    resolution=None, portal_url=None)
    fname = None
    if isinstance(texture, str) and not _looks_like_path(texture) and \
            not Path(texture).exists():
        # Body name → consult the registry directly for the canonical
        # filename, so the manifest lookup below finds the entry.
        try:
            from implanet.assets._registry import find_texture
            fname = find_texture(texture).get("filename")
        except KeyError:
            fname = None
    elif isinstance(texture, (str, os.PathLike)):
        fname = Path(texture).name
    elif isinstance(texture, Image.Image):
        fn = getattr(texture, "filename", None)
        if fn:
            fname = Path(fn).name
    if fname:
        try:
            from implanet.assets._registry import texture_entries
            for e in texture_entries():
                if e.get("filename") == fname:
                    tex_info.update(
                        body=e.get("body"),
                        variant=e.get("variant"),
                        mission=e.get("mission"),
                        instrument=e.get("instrument"),
                        citation=e.get("citation"),
                        license=e.get("license"),
                        filename=fname,
                        resolution=e.get("resolution"),
                        portal_url=e.get("portal_url"),
                    )
                    break
            else:
                tex_info["filename"] = fname
        except Exception:
            tex_info["filename"] = fname

    # --- camera geometry --------------------------------------------------
    view_direction, up = resolve_view(view_direction, up)
    sub_obs_lat, sub_obs_lon = subobserver_point(view_direction, up)
    cam_info = dict(
        view_direction=tuple(float(c) for c in view_direction),
        up=tuple(float(c) for c in up),
        sub_observer_lat_deg=float(sub_obs_lat),
        sub_observer_lon_deg=float(sub_obs_lon),
        distance=(None if distance is None else float(distance)),
        projection=("orthographic" if distance is None else "perspective"),
    )

    # --- sun geometry -----------------------------------------------------
    sun_info = None
    if sun_direction is not None:
        s = np.asarray(sun_direction, dtype=np.float64)
        n = np.linalg.norm(s)
        if n == 0.0:
            raise ValueError("`sun_direction` must be nonzero.")
        s_unit = s / n
        sun_lat = float(np.degrees(np.arcsin(s_unit[2])))
        sun_lon = float(np.degrees(np.arctan2(s_unit[1], s_unit[0])))
        sun_info = dict(
            sun_direction=tuple(float(c) for c in sun_direction),
            sub_solar_lat_deg=sun_lat,
            sub_solar_lon_deg=sun_lon,
            ambient=float(ambient),
        )

    output = dict(size=size, margin=float(margin), lon0=float(lon0))

    # --- caption ---------------------------------------------------------
    bits = []
    if tex_info["body"]:
        v = tex_info["variant"]
        bits.append(f"{tex_info['body']}" + (f" / {v}" if v else ""))
    elif tex_info["filename"]:
        bits.append(tex_info["filename"])
    bits.append(_format_latlon("sub-obs", sub_obs_lat, sub_obs_lon))
    if distance is not None:
        bits.append(f"dist {float(distance):.3g} R")
    if sun_info is not None:
        sd = sun_info["sun_direction"]
        bits.append(f"sun ({sd[0]:.2f}, {sd[1]:.2f}, {sd[2]:.2f})")
    if tex_info["citation"]:
        bits.append(tex_info["citation"])
    caption = " · ".join(bits)

    return dict(texture=tex_info, camera=cam_info, sun=sun_info,
                output=output, caption=caption)


def _format_latlon(label: str, lat: float, lon: float) -> str:
    """Compact "sub-obs 12°N 34°E" style formatter."""
    ns = "N" if lat >= 0 else "S"
    ew = "E" if lon >= 0 else "W"
    return f"{label} {abs(lat):.0f}°{ns} {abs(lon):.0f}°{ew}"


def render_flatmap(
    texture: ArrayLike,
    rotation_lon_deg: float = 0.0,
    sun_direction: Vec3 | None = None,
    ambient: float = 0.15,
    lon0: float = -np.pi,
    output_size: Union[None, Tuple[int, int]] = None,
    return_array: bool = False,
    prefilter: bool = True,
):
    """Render the texture as a flat 2:1 equirectangular map.

    Unlike `render_disk`, which produces an orthographic disk view of
    the visible hemisphere, this function returns a full surface map in
    plate-carrée projection (longitude on the x-axis, latitude on the
    y-axis, both linear). Two optional transforms are applied per pixel:

    * **Rotation** — `rotation_lon_deg` shifts the body's spin phase. The
      pixel at output longitude ``λ_disp`` corresponds to body-fixed
      longitude ``λ_disp + rotation_lon_deg``, so increasing the rotation
      *rolls the map westward* (sub-solar bright spot moves east in
      display). Use this to animate one rotation period.

    * **Shadow** — if `sun_direction` (planet → Sun, body-fixed) is
      given, each pixel is multiplied by
      ``ambient + (1 − ambient) · max(0, P · sun_unit)`` where ``P`` is
      the unit-sphere position at that pixel. The night side fades to
      `ambient`; the sub-solar point is full bright.

    Parameters
    ----------
    texture : str, path, ndarray, or PIL.Image
        Source equirectangular map (2:1). A str/Path is opened with
        Pillow (decoder chosen from the file's conventional type).
    rotation_lon_deg : float
        Display rotation in degrees, in [−360, +360].
    sun_direction : 3-vector or None
        Body-fixed planet→Sun direction. Omit to skip shading.
    ambient : float
        Floor on the cosine factor, in [0, 1].
    lon0 : float
        Longitude (radians) corresponding to texture column 0.
    output_size : (height, width) or None
        Output dimensions. If None, matches the texture (must be 2:1 to
        avoid distortion).
    return_array : bool
        True → np.uint8 array; False → PIL.Image.
    prefilter : bool
        Smooth the map first when `output_size` is smaller than the map,
        as in :func:`render_disk`.

    Examples
    --------
    A plain shaded world map at the current SPICE epoch:

        >>> from implanet import sun_direction, render_flatmap
        >>> from PIL import Image
        >>> tex = Image.open("maps/data/earth_bluemarble_5400x2700.jpg")
        >>> sun = sun_direction("Earth", "2026-05-14T12:00:00")
        >>> img = render_flatmap(tex, sun_direction=sun, ambient=0.05)

    Spin Earth under a fixed sun (frames for an animation):

        >>> frames = [render_flatmap(tex, rotation_lon_deg=d,
        ...                          sun_direction=sun, ambient=0.05)
        ...           for d in range(0, 360, 10)]
    """
    if output_size is None:
        tex = _as_texture_array(texture)
        oh, ow = tex.shape[:2]
    else:
        oh, ow = output_size
        tex = _as_texture_array(texture, (ow, oh) if prefilter else None)

    # Output pixel grid → (lat_disp, lon_disp), with pixel centers at
    # (j + 0.5, i + 0.5) so the top row sits at lat = +pi/2 - half-step.
    j = np.arange(oh, dtype=np.float64)[:, None]
    i = np.arange(ow, dtype=np.float64)[None, :]
    lat_disp = (0.5 - (j + 0.5) / oh) * np.pi          # [+π/2, −π/2]
    lon_disp = ((i + 0.5) / ow - 0.5) * 2 * np.pi      # [−π, +π)

    # Apply body-spin rotation. The texture (and the surface normal used
    # for shading) live in the rotated body-fixed frame.
    lat_body = np.broadcast_to(lat_disp, (oh, ow))
    lon_body = np.broadcast_to(lon_disp, (oh, ow)) + np.radians(rotation_lon_deg)

    # Texture coords: wrap in longitude, clamp in latitude.
    u = ((lon_body - lon0) / (2.0 * np.pi)) % 1.0
    v = 0.5 - lat_body / np.pi
    sampled = _sample_bilinear(tex, u, v)

    if sun_direction is not None:
        sun = np.asarray(sun_direction, dtype=np.float64)
        sun_norm = np.linalg.norm(sun)
        if sun_norm == 0.0:
            raise ValueError("`sun_direction` must be nonzero.")
        sun = sun / sun_norm

        cl = np.cos(lat_body); sl = np.sin(lat_body)
        co = np.cos(lon_body); so = np.sin(lon_body)
        # Body-fixed surface point P (== outward normal on a unit sphere).
        cos_i = cl * (co * sun[0] + so * sun[1]) + sl * sun[2]
        cos_i = np.clip(cos_i, 0.0, 1.0)
        shade = ambient + (1.0 - ambient) * cos_i
        sampled = sampled * shade[..., None]

    out = np.clip(sampled, 0.0, 255.0).astype(np.uint8)
    if out.shape[-1] == 1:
        out = out[..., 0]

    if return_array:
        return out
    mode = {1: "L", 2: "LA", 3: "RGB", 4: "RGBA"}.get(
        out.shape[-1] if out.ndim == 3 else 1, "RGB"
    )
    return Image.fromarray(out, mode=mode)

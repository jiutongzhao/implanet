"""Bring a downloaded map to the package's texture convention.

Every renderer assumes a 2:1 equirectangular map with north at the top and
its left edge at longitude 180° W. Some published maps start at longitude 0°,
are upside down, or sit inside a poster frame. Their ``manifest.json`` entry
carries a ``normalize`` block that says how to fix the source file:

``source_filename``
    Name of the untouched download in the maps cache.
``crop``
    ``[left, top, right, bottom]`` in source pixels (right/bottom exclusive).
``rotate_180``
    ``true`` if the map is turned by 180° (south up, east to the left).
``left_edge_lon_deg``
    Longitude of the left edge, applied after the crop and rotation.

The corrected map is saved under the entry's ``filename``. If a ``normalize``
block changes, change ``filename`` too: an existing file is never rebuilt.
"""

from __future__ import annotations

from pathlib import Path


def normalize(src: Path, dest: Path, spec: dict) -> Path:
    """Write the corrected copy of map `src` to `dest`; return `dest`."""
    from PIL import Image, ImageChops

    with Image.open(src) as im:
        out = im.crop(spec["crop"]) if spec.get("crop") else im.copy()
    if spec.get("rotate_180"):
        out = out.transpose(Image.ROTATE_180)
    shift = (spec.get("left_edge_lon_deg", -180) + 180) % 360
    if shift:
        # Content at the left edge belongs `shift` degrees further east.
        out = ImageChops.offset(out, round(out.width * shift / 360), 0)

    tmp = dest.with_name(dest.stem + ".part" + dest.suffix)
    kwargs = ({"quality": 95, "subsampling": 0}
              if dest.suffix.lower() in (".jpg", ".jpeg") else {})
    out.save(tmp, **kwargs)
    tmp.replace(dest)
    return dest

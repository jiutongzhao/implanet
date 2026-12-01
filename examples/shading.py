"""Shading prototype: flat texture vs. v0.3 Lambert vs. the new options.

One row per body, three columns:

  (1) no sun           the texture cropped to a circle
  (2) v0.3 Lambert     shading multiplied onto the sRGB values, hard limb
  (3) new              linear-light shading + antialiased limb, plus a
                       body-specific choice: Lambert for Jupiter, an
                       atmosphere layer for Earth, Lommel-Seeliger for
                       the Moon

A second figure zooms 40 x 40 px of the limb (nearest-neighbour, so one
block = one pixel) to show what ``antialias`` does.

Run from the repo root. Output: figures/shading/shading_compare.png,
figures/shading/aa_zoom.png
"""

import matplotlib.pyplot as plt
import numpy as np
from PIL import Image

from implanet import get_texture, render_disk

SIZE = 700
MARGIN = 1.12             # room for Earth's halo
MAX_TEX = 4096            # downsample the 8k maps (memory)
VIEW = 'yz'               # camera on +X, sub-observer at lon = 0
AMBIENT_OLD = 0.15        # v0.3 default, sRGB-space fraction
AMBIENT_NEW = 0.02        # linear-light fraction, displays at ~15 %

SUN_JUPITER = (1.0, 0.18, 0.05)     # phase ~ 11 deg, the most Earth ever sees
SUN_EARTH = (1.0, 1.0, 0.45)        # phase ~ 48 deg
SUN_MOON = (1.0, 1.6, 0.2)          # phase ~ 58 deg

HALF = 20                 # AA zoom: crop half-width in px
ANGLE_DEG = 35            # AA zoom: where on the limb (from +x, counter-clockwise)

save_path = 'figures/shading/'

plt.close()
plt.figure(figsize = (9.6, 10), facecolor = 'k')
plt.subplots_adjust(left = 0.05, right = 0.99, bottom = 0.01, top = 0.95, hspace = 0.02, wspace = 0.02)

row = 0
for body, sun, new_kwargs, new_label in [
    ('Jupiter', SUN_JUPITER, dict(), 'linear light + AA'),
    ('Earth', SUN_EARTH, dict(atmosphere = '#7fb2ff', atmosphere_strength = 0.7), 'linear light + AA + atmosphere'),
    ('Moon', SUN_MOON, dict(shading = 'lommel-seeliger'), 'linear light + AA + Lommel-Seeliger'),
]:
    tex = Image.open(get_texture(body)).convert('RGB')
    tex.thumbnail((MAX_TEX, MAX_TEX))

    img_flat = render_disk(tex, VIEW, size = SIZE, margin = MARGIN, background = 'black')
    img_old = render_disk(tex, VIEW, size = SIZE, margin = MARGIN, background = 'black',
                          sun_direction = sun, ambient = AMBIENT_OLD)
    img_new = render_disk(tex, VIEW, size = SIZE, margin = MARGIN, background = 'black',
                          sun_direction = sun, ambient = AMBIENT_NEW,
                          linear_light = True, antialias = True, **new_kwargs)

    col = 0
    for img, label in [(img_flat, 'no sun'), (img_old, 'v0.3 Lambert (sRGB)'), (img_new, new_label)]:
        ax = plt.subplot(3, 3, 3 * row + col + 1)
        ax.imshow(img, extent = (-MARGIN, MARGIN, -MARGIN, MARGIN))
        ax.set_xticks([])
        ax.set_yticks([])
        for spine in ax.spines.values():
            spine.set_visible(False)
        ax.set_title(label, color = 'w', fontsize = 11, pad = 4)
        if col == 0:
            ax.set_ylabel(body, color = 'w', fontsize = 14)
        col += 1
    row += 1

plt.savefig(save_path + 'shading_compare.png', dpi = 150, facecolor = 'k')


# AA zoom — Moon without a sun (bright limb, worst case) and sunlit Earth
plt.close()
plt.figure(figsize = (12, 8.4), facecolor = 'k')
plt.subplots_adjust(left = 0.04, right = 0.99, bottom = 0.01, top = 0.94, hspace = 0.1, wspace = 0.03)

row = 0
for body, sun in [('Moon', None), ('Earth', SUN_EARTH)]:
    tex = Image.open(get_texture(body)).convert('RGB')
    tex.thumbnail((MAX_TEX, MAX_TEX))

    img_hard = render_disk(tex, VIEW, size = SIZE, margin = MARGIN, background = 'black',
                           sun_direction = sun, ambient = AMBIENT_NEW, linear_light = True)
    img_soft = render_disk(tex, VIEW, size = SIZE, margin = MARGIN, background = 'black',
                           sun_direction = sun, ambient = AMBIENT_NEW, linear_light = True, antialias = True)

    _radius_px = 0.5 * SIZE / MARGIN
    _cx = int(round((SIZE - 1) / 2 + _radius_px * np.cos(np.radians(ANGLE_DEG))))
    _cy = int(round((SIZE - 1) / 2 - _radius_px * np.sin(np.radians(ANGLE_DEG))))

    ax = plt.subplot(2, 3, 3 * row + 1)
    ax.imshow(img_hard)
    ax.plot([_cx - HALF, _cx + HALF, _cx + HALF, _cx - HALF, _cx - HALF],
            [_cy - HALF, _cy - HALF, _cy + HALF, _cy + HALF, _cy - HALF], color = 'r', lw = 1.5)
    ax.set_title('%s, %d px render (red box = %d x %d px)' % (body, SIZE, 2 * HALF, 2 * HALF), color = 'w', fontsize = 11)
    ax.set_xticks([])
    ax.set_yticks([])

    col = 2
    for img, label in [(img_hard, 'antialias = False'), (img_soft, 'antialias = True')]:
        ax = plt.subplot(2, 3, 3 * row + col)
        ax.imshow(img[_cy - HALF:_cy + HALF, _cx - HALF:_cx + HALF], interpolation = 'nearest')
        ax.set_title(label, color = 'w', fontsize = 11)
        ax.set_xticks([])
        ax.set_yticks([])
        col += 1
    row += 1

plt.savefig(save_path + 'aa_zoom.png', dpi = 130, facecolor = 'k')

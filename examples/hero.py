"""The four-panel image at the top of the README.

Run from the repo root. Output: figures/quickstart/hero.png
"""

import matplotlib.pyplot as plt

from implanet import plot_disk

SIZE = 800

plt.figure(figsize = (12, 3.1))
plt.subplots_adjust(left = 0.0, right = 1.0, bottom = 0.0, top = 0.9, wspace = 0.02)

ax1 = plt.subplot(1, 4, 1)
plot_disk('Earth', 'yz', sun_direction = (1, 1, 0.45), ambient = 0.02, size = SIZE, ax = ax1, style_axes = True,
          graticule_kwargs = dict(color = 'w', alpha = 0.35), limb_kwargs = dict(lw = 0.8))
ax1.set_title('graticule + terminator', fontsize = 11)

ax2 = plt.subplot(1, 4, 2)
plot_disk('Moon', 'yz', sun_direction = (1, 1.6, 0.2), ambient = 0.02, size = SIZE, ax = ax2, style_axes = True,
          show_graticule = False, show_terminator = False,
          render_kwargs = dict(shading = 'lommel-seeliger', linear_light = True, antialias = True))
ax2.set_title('Lommel-Seeliger shading', fontsize = 11)

ax3 = plt.subplot(1, 4, 3)
plot_disk('Mars', 'xy', sun_direction = (1, 0.6, 0.3), ambient = 0.05, size = SIZE, ax = ax3, style_axes = True,
          graticule_kwargs = dict(color = 'w', alpha = 0.4))
ax3.set_title('north pole', fontsize = 11)

ax4 = plt.subplot(1, 4, 4)
plot_disk('Jupiter', (-1, -0.2, 0.3), sun_direction = (1, 0.5, 0.1), ambient = 0.02, size = SIZE, ax = ax4, style_axes = True,
          distance = 3, show_graticule = False, show_terminator = False,
          render_kwargs = dict(linear_light = True, antialias = True))
ax4.set_title('camera at 3 radii', fontsize = 11)

plt.savefig('figures/quickstart/hero.png', dpi = 130)

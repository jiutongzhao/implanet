"""Tests for the implanet.assets registry + cache layer."""

import filecmp
import json
from pathlib import Path

import pytest

from implanet import assets
from implanet.assets import _cache, _registry

REPO = Path(__file__).resolve().parent.parent


def test_packaged_registries_match_repo_sources():
    """The wheel-shipped copies must stay byte-identical to maps/*.json
    (run scripts/sync_registry.py after editing either)."""
    for name in ("manifest.json", "kernels.json"):
        src = REPO / "maps" / name
        pkg = REPO / "implanet" / "assets" / "data" / name
        assert pkg.is_file(), f"missing packaged copy {pkg}"
        assert filecmp.cmp(src, pkg, shallow=False), (
            f"{name} drift: run `python scripts/sync_registry.py`"
        )


def test_kernel_registry_schema():
    for e in _registry.kernel_entries():
        for field in ("id", "filename", "category", "subdir", "url",
                      "size_bytes", "license"):
            assert field in e, f"kernel {e.get('id')} missing {field}"
        assert e["category"] in ("generic", "spacecraft", "satellite")
        assert e["url"].startswith("https://")


def test_kernel_ids_unique():
    ids = [e["id"] for e in _registry.kernel_entries()]
    assert len(ids) == len(set(ids))


def test_generic_kernel_ids_present():
    from implanet import ephemeris
    known = {e["id"] for e in _registry.kernel_entries()}
    for kid in ephemeris._GENERIC_KERNEL_IDS:
        assert kid in known


def test_find_kernel_by_id_and_filename():
    by_id = _registry.find_kernel("de440s")
    by_file = _registry.find_kernel("de440s.bsp")
    assert by_id is by_file
    with pytest.raises(KeyError):
        _registry.find_kernel("does_not_exist")


def test_find_texture_default_prefers_downloadable():
    e = _registry.find_texture("Mars")
    assert e["body"] == "Mars"
    assert e.get("asset_url")
    with pytest.raises(KeyError):
        _registry.find_texture("Mars", variant="no_such_variant")


def test_cache_dir_env_override(monkeypatch, tmp_path):
    monkeypatch.setenv("IMPLANET_CACHE", str(tmp_path))
    monkeypatch.delenv("IMPLANET_KERNELS", raising=False)
    monkeypatch.delenv("IMPLANET_MAPS", raising=False)
    assert _cache.cache_base() == tmp_path
    assert _cache.kernels_dir() == tmp_path / "kernels"
    assert _cache.maps_dir() == tmp_path / "maps"


def test_kernels_env_takes_priority(monkeypatch, tmp_path):
    monkeypatch.setenv("IMPLANET_KERNELS", str(tmp_path / "k"))
    assert _cache.kernels_dir() == tmp_path / "k"


def test_package_base_lives_inside_the_installed_package():
    """The pip default keeps assets *with the package*:
    <implanet>/_data, a sibling of this _cache module's package dir."""
    import implanet
    pkg_root = Path(implanet.__file__).resolve().parent
    assert _cache._package_base() == pkg_root / "_data"


def test_default_base_falls_back_when_package_dir_readonly(
    monkeypatch, tmp_path
):
    """If site-packages is read-only, _default_base() must not raise —
    it falls back to the user cache so downloads still work."""
    _cache._default_base.cache_clear()
    ro = tmp_path / "ro_pkg" / "_data"
    monkeypatch.setattr(_cache, "_package_base", lambda: ro)

    def boom(*a, **k):
        raise PermissionError("read-only install")

    monkeypatch.setattr(Path, "mkdir", boom)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "uc"))
    try:
        assert _cache._default_base() == tmp_path / "uc" / "implanet"
    finally:
        _cache._default_base.cache_clear()


def test_kernel_path_uses_subdir():
    p = assets.kernel_path("messenger_cruise")
    assert p.parent.name == "messenger"
    assert p.name == "msgr_040803_080216_120401.bsp"
    g = assets.kernel_path("de440s")          # generic → no subdir
    assert g.name == "de440s.bsp"
    assert g.parent.name != "data"


def test_get_kernel_missing_without_download(monkeypatch, tmp_path):
    monkeypatch.setenv("IMPLANET_CACHE", str(tmp_path))
    monkeypatch.delenv("IMPLANET_KERNELS", raising=False)
    with pytest.raises(FileNotFoundError):
        assets.get_kernel("de440s", download_if_missing=False)


def test_synthetic_daynight_texture(monkeypatch, tmp_path):
    """The generated reference texture: 2:1, three tone levels, and the
    day hemisphere (lon 0 / +X) renders white while night renders black."""
    import numpy as np
    from PIL import Image
    from implanet import render_disk

    monkeypatch.setenv("IMPLANET_CACHE", str(tmp_path))
    monkeypatch.delenv("IMPLANET_MAPS", raising=False)

    p = assets.get_texture("Bw", "daynight")
    assert p.exists() and p.parent == tmp_path / "maps"
    arr = np.asarray(Image.open(p))
    h, w, _ = arr.shape
    assert w == 2 * h                                  # equirectangular 2:1
    # White dayside and a GREY (not black) shaded side both present
    # under the overlaid graticule.
    assert {110, 245}.issubset(set(np.unique(arr[..., 0])))

    day = render_disk(Image.open(p).convert("RGB"),
                            view_direction=(-1, 0, 0), size=128)
    night = render_disk(Image.open(p).convert("RGB"),
                              view_direction=(1, 0, 0), size=128)
    # Grid-tolerant whole-disk means (default black off-disk pulls both
    # down equally). Day is clearly brighter; the shaded side is
    # mid-grey, well above near-black.
    assert day.mean() > night.mean() + 50
    assert day.mean() > 150
    assert 60 < night.mean() < 170


def test_attribution_returns_required_fields():
    """Per-entry attribution dict has all citation fields wired up
    (any single field may legitimately be empty in the registry; here
    we assert the *keys* exist and the umbrella note is non-empty)."""
    from implanet import attribution
    a = attribution("Mars")
    for field in ("body", "variant", "agency", "mission", "instrument",
                  "provenance", "license", "citation", "portal_url",
                  "asset_url", "note", "umbrella_license_notes"):
        assert field in a, f"attribution() missing field {field}"
    assert a["body"] == "Mars"
    assert a["umbrella_license_notes"]            # top-level note present
    assert a["license"]                            # the texture has a license
    assert a["citation"]                           # and a citation string


def test_attribution_for_specific_variant():
    from implanet import attribution
    a = attribution("Earth", "natural_earth3")
    assert a["variant"] == "natural_earth3"
    assert "Natural Earth" in a["citation"]


def test_show_attribution_prints_umbrella_and_entry(capsys):
    from implanet import show_attribution
    show_attribution("Mars")
    out = capsys.readouterr().out
    assert "UMBRELLA LICENSE NOTES" in out
    assert "Mars" in out
    assert "license" in out
    assert "citation" in out


def test_attribution_md_in_sync_with_registries(tmp_path, monkeypatch):
    """ATTRIBUTION.md at the repo root must stay in lockstep with the
    JSON registries — re-run `python scripts/build_attribution.py`
    after editing manifest/kernels."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "build_attribution", REPO / "scripts" / "build_attribution.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    # Redirect OUT to a temp path, regenerate, and diff against the
    # committed file.
    fresh = tmp_path / "ATTRIBUTION.md"
    monkeypatch.setattr(mod, "OUT", fresh)
    rc = mod.main()
    assert rc == 0

    committed = REPO / "ATTRIBUTION.md"
    assert committed.is_file(), "ATTRIBUTION.md missing — run scripts/build_attribution.py"
    assert fresh.read_text() == committed.read_text(), (
        "ATTRIBUTION.md drift — run `python scripts/build_attribution.py`"
    )


def test_manual_only_texture_raises(monkeypatch, tmp_path):
    monkeypatch.setenv("IMPLANET_CACHE", str(tmp_path))
    monkeypatch.delenv("IMPLANET_MAPS", raising=False)
    # messenger_basemap_fullres is portal-only (no asset_url).
    with pytest.raises((ValueError, KeyError)):
        assets.get_texture("Mercury", "messenger_basemap_fullres")


def test_manual_only_error_carries_actionable_hint(monkeypatch, tmp_path):
    """The manual-only ValueError should give portal URL + target
    directory + a re-run pointer — not just a one-line apology."""
    monkeypatch.setenv("IMPLANET_CACHE", str(tmp_path))
    monkeypatch.delenv("IMPLANET_MAPS", raising=False)
    with pytest.raises(ValueError) as exc:
        assets.get_texture("Mercury", "messenger_basemap_fullres")
    msg = str(exc.value)
    assert "manual-only" in msg
    assert "Download from:" in msg
    assert "Place it in:" in msg
    assert "show_attribution" in msg


def test_download_disabled_error_lists_three_paths(monkeypatch, tmp_path):
    """download_if_missing=False on an auto-fetchable but uncached map
    should explain the three ways to populate the cache."""
    monkeypatch.setenv("IMPLANET_CACHE", str(tmp_path))
    monkeypatch.delenv("IMPLANET_MAPS", raising=False)
    with pytest.raises(FileNotFoundError) as exc:
        assets.get_texture("Mars", download_if_missing=False)
    msg = str(exc.value)
    assert "implanet.get_texture('Mars'" in msg
    assert "implanet-fetch --body Mars" in msg
    assert "drop the file" in msg


def test_download_maps_filters_and_skips(monkeypatch, tmp_path):
    """download_maps() honors filters, skips manual-only + oversize, and
    returns local paths — without hitting the network (we monkeypatch
    get_texture to record calls and synthesize a path)."""
    from implanet import download_maps
    from implanet import fetch as fetch_mod

    calls = []

    def fake_get_texture(body, variant=None, **kw):
        calls.append((body, variant))
        return tmp_path / f"{body}_{variant}.bin"

    monkeypatch.setattr("implanet.assets.get_texture", fake_get_texture)

    paths = download_maps(body="Mars", quiet=True)
    # Only auto-fetchable Mars variants under the size cap are requested;
    # the 12-GB viking_mdim21_fullres and manual-only HRSC/Tianwen-1 are
    # excluded.
    fetched = {v for _, v in calls}
    assert "sss" in fetched
    assert "viking_mdim21_1km" in fetched
    assert "viking_mdim21_fullres" not in fetched      # > 200 MB
    assert "mars_express_hrsc" not in fetched          # manual-only
    assert all(isinstance(p, Path) for p in paths)
    assert len(paths) == len(calls)


def test_download_maps_include_large(monkeypatch, tmp_path):
    from implanet import download_maps

    calls = []
    monkeypatch.setattr("implanet.assets.get_texture",
                        lambda body, variant=None, **kw: calls.append(variant)
                        or (tmp_path / "x.bin"))
    download_maps(body="Mars", include_large=True, quiet=True)
    assert "viking_mdim21_fullres" in calls            # now allowed


# --- map normalization ----------------------------------------------------

def _lon_ramp(w=360, h=180):
    """RGB map whose red is the column and green the row."""
    import numpy as np
    a = np.zeros((h, w, 3), np.uint8)
    a[..., 0] = np.arange(w) * 255 // w
    a[..., 1] = np.arange(h)[:, None]
    return a


def test_normalize_crop_rotate_and_shift(tmp_path):
    import numpy as np
    from PIL import Image
    from implanet.assets._normalize import normalize

    good = _lon_ramp()
    h, w, _ = good.shape

    def fixed(source, **spec):
        Image.fromarray(source).save(tmp_path / "src.png")
        out = normalize(tmp_path / "src.png", tmp_path / "out.png", spec)
        return np.asarray(Image.open(out))

    # A map that starts at 0° has its columns rolled by half the width;
    # 90° W tells the shift direction apart from its mirror image.
    for left in (0, -90, 90):
        src = np.roll(good, -round((left + 180) * w / 360), axis=1)
        assert np.array_equal(fixed(src, left_edge_lon_deg=left), good)

    assert np.array_equal(fixed(good[::-1, ::-1], rotate_180=True), good)

    framed = np.full((h + 30, w + 20, 3), 7, np.uint8)
    framed[10:10 + h, 5:5 + w] = good
    assert np.array_equal(fixed(framed, crop=[5, 10, 5 + w, 10 + h]), good)


def test_normalize_entries_are_well_formed():
    known = {"source_filename", "crop", "rotate_180", "left_edge_lon_deg"}
    names = [e["filename"] for e in _registry.texture_entries()
             if e.get("filename")]
    for e in _registry.texture_entries():
        spec = e.get("normalize")
        if spec is None:
            continue
        assert set(spec) <= known and len(spec) > 1, e["body"]
        # Same name would hand back an old, uncorrected cached file.
        assert spec["source_filename"] not in names, e["body"]


def test_get_texture_returns_the_corrected_map(monkeypatch, tmp_path):
    """One download, a corrected copy under a new name, and an existing
    source file is reused without the network."""
    import numpy as np
    from PIL import Image
    monkeypatch.setenv("IMPLANET_MAPS", str(tmp_path))
    e = _registry.find_texture("Pluto")
    calls = []

    def fake_download(url, dest, **kw):
        calls.append(dest.name)
        Image.fromarray(np.roll(_lon_ramp(), 180, axis=1)).save(dest)
        return dest

    monkeypatch.setattr(assets, "download", fake_download)
    p = assets.get_texture("Pluto", quiet=True)
    assert p == tmp_path / e["filename"] == assets.texture_path("Pluto")
    assert calls == [e["normalize"]["source_filename"]]
    out = np.asarray(Image.open(p)).astype(int)
    # Away from the ramp's jump at the map edge, where JPEG rings.
    assert abs(out[90, 20::40] - _lon_ramp()[90, 20::40]).max() < 6

    p.unlink()
    assert assets.get_texture("Pluto", download_if_missing=False) == p
    assert len(calls) == 1


# Two spots per map, (lat, lon) from the IAU gazetteer: the first is
# brighter than the second only if longitude and orientation are right.
@pytest.mark.parametrize("body, bright, dark", [
    ("Pluto", (19.5, 178.7), (19.5, -1.3)),       # Sputnik, its antipode
    ("Iapetus", (-40.5, 95.3), (0.0, -92.6)),     # Engelier, Cassini Regio
    ("Venus/sss_surface", (65.2, 3.3), (-65.2, 3.3)),    # Maxwell Montes
    ("Ganymede", (-38.0, -166.3), (45.0, -127.0)),       # Osiris, Galileo
    ("Io", (25.0, -60.0), (13.0, 51.2)),          # plains, Loki Patera
])
def test_cached_maps_match_iau_landmarks(body, bright, dark):
    import numpy as np
    from PIL import Image
    name, _, variant = body.partition("/")
    try:
        path = assets.get_texture(name, variant or None,
                                  download_if_missing=False)
    except FileNotFoundError:
        pytest.skip(f"{body} map not cached")
    a = np.asarray(Image.open(path).convert("L").resize((720, 360)), float)

    def at(lat, lon):
        r, c = round((90 - lat) * 2), round((lon + 180) * 2)
        return a[r - 3:r + 4, np.arange(c - 3, c + 4) % 720].mean()

    assert at(*bright) > at(*dark) + 15

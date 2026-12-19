"""Tests for the equirectangular -> azimuthal-equidistant projection math."""

import numpy as np
import pytest

from magicplanet.projection import (
    MAGICPLANET_FRAME_H,
    MAGICPLANET_FRAME_W,
    Orientation,
    build_remap,
    letterbox,
    project,
)


def _latitude_bands(h: int = 180, w: int = 360) -> np.ndarray:
    """Equirectangular test image: red north half, blue south half."""
    img = np.zeros((h, w, 3), dtype=np.uint8)
    img[: h // 2] = (0, 0, 255)   # BGR red   = northern hemisphere
    img[h // 2 :] = (255, 0, 0)   # BGR blue  = southern hemisphere
    return img


def test_maps_have_expected_shape_and_dtype():
    map_x, map_y, mask = build_remap(64, 360, 180)
    assert map_x.shape == map_y.shape == mask.shape == (64, 64)
    assert map_x.dtype == map_y.dtype == np.float32
    assert mask.dtype == np.uint8


def test_mask_is_an_inscribed_disk():
    n = 101
    _, _, mask = build_remap(n, 360, 180)
    c = n // 2
    assert mask[c, c] == 255                 # center is inside
    assert mask[0, 0] == mask[0, n - 1] == 0  # corners are outside
    # Disk area should be close to pi * r^2.
    expected = np.pi * ((n - 1) / 2) ** 2
    assert abs((mask > 0).sum() - expected) / expected < 0.03


def test_disk_center_samples_the_north_pole():
    map_x, map_y, _ = build_remap(101, 360, 180)
    assert map_y[50, 50] == pytest.approx(0.0, abs=1e-3)  # top row = lat +90


def test_north_inside_south_outside():
    out = project(_latitude_bands(), 201)
    c = 100
    assert tuple(out[c, c]) == (0, 0, 255)          # center: north (red)
    assert tuple(out[c, c + 95]) == (255, 0, 0)     # near edge: south (blue)
    assert tuple(out[0, 0]) == (0, 0, 0)            # outside disk: black


def test_pitch_180_flips_the_poles():
    out = project(_latitude_bands(), 201, Orientation(pitch_deg=180))
    # Sample just off the exact pole (the pole itself sits on the image seam).
    assert tuple(out[100, 105]) == (255, 0, 0)      # center now south (blue)
    assert tuple(out[100, 195]) == (0, 0, 255)      # edge now north (red)


def test_transparent_output_uses_mask_as_alpha():
    out = project(_latitude_bands(), 64, transparent=True)
    assert out.shape == (64, 64, 4)
    assert out[32, 32, 3] == 255
    assert out[0, 0, 3] == 0


def test_letterbox_centers_disk_in_native_frame():
    disk = np.full((768, 768, 3), 200, dtype=np.uint8)
    frame = letterbox(disk, MAGICPLANET_FRAME_W, MAGICPLANET_FRAME_H)
    assert frame.shape == (768, 1024, 3)
    assert frame[:, :128].max() == 0 and frame[:, -128:].max() == 0
    assert frame[:, 128:896].min() == 200


def test_letterbox_resizes_mismatched_disk():
    frame = letterbox(np.ones((100, 100), dtype=np.uint8), 400, 300)
    assert frame.shape == (300, 400)
    assert frame[:, 50:350].min() == 1

"""Image conversion: single file and batch folder."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable
import cv2
import numpy as np

from .projection import Orientation, build_remap, remap_frame


IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}


def fit_to_square(img: np.ndarray, size: int) -> np.ndarray:
    """Center-crop to a square (preserving aspect) then resize to size×size.

    Use this for non-equirect inputs so that a letterboxed 1024x768 disk
    frame gets cropped down to its central 768x768 disk region instead of
    being stretched into an ellipse.
    """
    h, w = img.shape[:2]
    s = min(w, h)
    if w != s or h != s:
        x = (w - s) // 2
        y = (h - s) // 2
        img = img[y:y + s, x:x + s]
    if s != size:
        interp = cv2.INTER_AREA if s > size else cv2.INTER_LINEAR
        img = cv2.resize(img, (size, size), interpolation=interp)
    return img


@dataclass
class ImageJob:
    src: Path
    dst: Path


def _imread_unicode(path: Path) -> np.ndarray | None:
    """cv2.imread chokes on non-ASCII Windows paths; route through numpy."""
    try:
        data = np.fromfile(str(path), dtype=np.uint8)
    except OSError:
        return None
    if data.size == 0:
        return None
    return cv2.imdecode(data, cv2.IMREAD_COLOR)


def _imwrite_unicode(path: Path, img: np.ndarray) -> bool:
    ext = path.suffix.lower() or ".png"
    ok, buf = cv2.imencode(ext, img)
    if not ok:
        return False
    try:
        buf.tofile(str(path))
    except OSError:
        return False
    return True


def convert_image(
    src: Path,
    dst: Path,
    out_size: int,
    orientation: Orientation = Orientation(),
    transparent: bool = False,
) -> None:
    img = _imread_unicode(src)
    if img is None:
        raise IOError(f"Could not read {src}")

    h, w = img.shape[:2]
    map_x, map_y, mask = build_remap(out_size, w, h, orientation)
    out = remap_frame(img, map_x, map_y, mask)

    if transparent and dst.suffix.lower() == ".png":
        bgra = cv2.cvtColor(out, cv2.COLOR_BGR2BGRA)
        bgra[..., 3] = mask
        out = bgra

    dst.parent.mkdir(parents=True, exist_ok=True)
    if not _imwrite_unicode(dst, out):
        raise IOError(f"Could not write {dst}")


def iter_image_jobs(src_dir: Path, dst_dir: Path) -> Iterable[ImageJob]:
    for p in sorted(src_dir.iterdir()):
        if p.is_file() and p.suffix.lower() in IMAGE_EXTS:
            yield ImageJob(src=p, dst=dst_dir / p.name)


def convert_batch(
    src_dir: Path,
    dst_dir: Path,
    out_size: int,
    orientation: Orientation = Orientation(),
    transparent: bool = False,
    progress: Callable[[int, int, Path], bool] | None = None,
) -> int:
    """Convert every image in src_dir. progress(done, total, current) -> keep_going.
    Returns the number of successfully converted files.
    """
    jobs = list(iter_image_jobs(src_dir, dst_dir))
    total = len(jobs)
    done_ok = 0

    # Cache the remap by source dimensions so identical-size inputs reuse it.
    cache: dict[tuple[int, int], tuple[np.ndarray, np.ndarray, np.ndarray]] = {}

    for i, job in enumerate(jobs):
        img = _imread_unicode(job.src)
        if img is None:
            if progress and not progress(i + 1, total, job.src):
                break
            continue

        h, w = img.shape[:2]
        key = (w, h)
        if key not in cache:
            cache[key] = build_remap(out_size, w, h, orientation)
        map_x, map_y, mask = cache[key]

        out = remap_frame(img, map_x, map_y, mask)
        if transparent and job.dst.suffix.lower() == ".png":
            bgra = cv2.cvtColor(out, cv2.COLOR_BGR2BGRA)
            bgra[..., 3] = mask
            out = bgra

        job.dst.parent.mkdir(parents=True, exist_ok=True)
        if _imwrite_unicode(job.dst, out):
            done_ok += 1

        if progress and not progress(i + 1, total, job.src):
            break

    return done_ok

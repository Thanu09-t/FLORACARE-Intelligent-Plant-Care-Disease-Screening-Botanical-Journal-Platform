"""Deterministic image quality and botanical suitability assessment."""

import math
from dataclasses import asdict, dataclass

from PIL import Image

try:
    import numpy as np
except ImportError:  # pragma: no cover - pure-Pillow fallback used on lightweight runtimes
    np = None  # type: ignore[assignment]


@dataclass
class ImageQualityReport:
    is_suitable: bool
    width: int
    height: int
    blur_score: float
    mean_brightness: float
    contrast_std: float
    foliage_ratio: float
    issues: list[str]
    feedback: list[str]

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _laplacian_variance_numpy(gray) -> float:
    """Compute discrete 3x3 Laplacian variance on a float32 grayscale array."""
    padded = np.pad(gray, ((1, 1), (1, 1)), mode="edge")
    center = padded[1:-1, 1:-1]
    lap = (
        padded[:-2, 1:-1]
        + padded[2:, 1:-1]
        + padded[1:-1, :-2]
        + padded[1:-1, 2:]
        - 4.0 * center
    )
    return float(np.var(lap))


def _estimate_botanical_ratio_numpy(rgb_arr) -> float:
    """Estimate fraction of pixels consistent with green, olive, yellow, or brown plant tissue."""
    r = rgb_arr[:, :, 0].astype(np.float32)
    g = rgb_arr[:, :, 1].astype(np.float32)
    b = rgb_arr[:, :, 2].astype(np.float32)

    green_dominant = (g > r * 0.90) & (g > b * 1.08) & (g > 28)
    autumn_lesion = (r > b * 1.15) & (g > b * 1.02) & (r > 40) & ((r - b) > 15)
    botanical_mask = green_dominant | autumn_lesion
    return float(np.mean(botanical_mask))


def _compute_metrics_pure_python(thumb: Image.Image) -> tuple[float, float, float, float]:
    """Pure-Pillow / stdlib equivalent quality metrics when numpy is omitted."""
    w, h = thumb.size
    n = w * h
    pixels = thumb.tobytes()

    gray = [0.0] * n
    sum_g = 0.0
    sum_g2 = 0.0
    botanical_count = 0

    idx = 0
    for offset in range(0, len(pixels), 3):
        r = float(pixels[offset])
        g = float(pixels[offset + 1])
        b = float(pixels[offset + 2])

        luma = 0.299 * r + 0.587 * g + 0.114 * b
        gray[idx] = luma
        sum_g += luma
        sum_g2 += luma * luma
        idx += 1

        is_green = (g > r * 0.90) and (g > b * 1.08) and (g > 28.0)
        is_lesion = (r > b * 1.15) and (g > b * 1.02) and (r > 40.0) and ((r - b) > 15.0)
        if is_green or is_lesion:
            botanical_count += 1

    mean_brightness = sum_g / n
    contrast_std = math.sqrt(max(0.0, (sum_g2 / n) - (mean_brightness * mean_brightness)))
    foliage_ratio = botanical_count / n

    sum_lap = 0.0
    sum_lap2 = 0.0
    for y in range(h):
        row = y * w
        up_row = (y - 1 if y > 0 else 0) * w
        dn_row = (y + 1 if y < h - 1 else h - 1) * w
        for x in range(w):
            left = x - 1 if x > 0 else 0
            right = x + 1 if x < w - 1 else w - 1
            lap = (
                gray[up_row + x]
                + gray[dn_row + x]
                + gray[row + left]
                + gray[row + right]
                - 4.0 * gray[row + x]
            )
            sum_lap += lap
            sum_lap2 += lap * lap

    mean_lap = sum_lap / n
    blur_score = max(0.0, (sum_lap2 / n) - (mean_lap * mean_lap))
    return (
        round(blur_score, 2),
        round(mean_brightness, 2),
        round(contrast_std, 2),
        round(foliage_ratio, 4),
    )


def assess_image_quality(
    pil_image: Image.Image,
    *,
    min_side_px: int = 128,
    min_blur_var: float = 35.0,
    min_brightness: float = 28.0,
    max_brightness: float = 238.0,
    min_contrast_std: float = 12.0,
    min_foliage_ratio: float = 0.04,
) -> ImageQualityReport:
    """Evaluate sharpness, exposure, contrast, resolution, and botanical content."""
    width, height = pil_image.size
    rgb = pil_image.convert("RGB")
    thumb = rgb.resize((256, 256), Image.Resampling.BILINEAR)

    if np is not None:
        rgb_arr = np.asarray(thumb, dtype=np.float32)
        gray = 0.299 * rgb_arr[:, :, 0] + 0.587 * rgb_arr[:, :, 1] + 0.114 * rgb_arr[:, :, 2]
        blur_score = round(_laplacian_variance_numpy(gray), 2)
        mean_brightness = round(float(np.mean(gray)), 2)
        contrast_std = round(float(np.std(gray)), 2)
        foliage_ratio = round(_estimate_botanical_ratio_numpy(rgb_arr), 4)
    else:
        blur_score, mean_brightness, contrast_std, foliage_ratio = _compute_metrics_pure_python(
            thumb
        )

    issues: list[str] = []
    feedback: list[str] = []

    if min(width, height) < min_side_px:
        issues.append("low_resolution")
        feedback.append(
            f"Image resolution ({width}×{height}) is too small; capture at least {min_side_px}px on the shortest edge."
        )

    if contrast_std < min_contrast_std:
        issues.append("flat_or_blank")
        feedback.append("Image has very low visual detail or appears nearly uniform/blank.")
    elif blur_score < min_blur_var:
        issues.append("blurry")
        feedback.append(
            "Image appears out of focus or motion-blurred. Hold steady and tap the leaf to focus before capturing."
        )

    if mean_brightness < min_brightness:
        issues.append("too_dark")
        feedback.append("Photograph is too dark. Move into bright, indirect daylight.")
    elif mean_brightness > max_brightness:
        issues.append("overexposed")
        feedback.append("Photograph is washed out or overexposed. Avoid harsh direct glare on the leaf.")

    if foliage_ratio < min_foliage_ratio:
        issues.append("low_botanical_signal")
        feedback.append(
            "Little natural leaf foliage was detected. Center a single affected leaf cleanly in frame."
        )

    is_suitable = len(issues) == 0
    if is_suitable:
        feedback.append("Sharpness, exposure, and leaf framing are suitable for analysis.")

    return ImageQualityReport(
        is_suitable=is_suitable,
        width=width,
        height=height,
        blur_score=blur_score,
        mean_brightness=mean_brightness,
        contrast_std=contrast_std,
        foliage_ratio=foliage_ratio,
        issues=issues,
        feedback=feedback,
    )

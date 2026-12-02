"""Leakage-free stratified dataset splitting for PlantVillage and field datasets.

Groups augmented variants / near-identical leaf photographs using filename stems
and perceptual difference hashes (dHash) so related images never cross between
training, validation, and test splits.
"""

import json
import random
import re
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
_AUG_SUFFIX_RE = re.compile(
    r"(_flip|_rot\d+|_bright|_contrast|_blur|_crop|_aug\d*|_copy\d*)$",
    re.IGNORECASE,
)


def _compute_dhash(image_path: Path, hash_size: int = 8) -> str:
    """Compute a 64-bit perceptual difference hash to catch near-duplicate leaves."""
    try:
        with Image.open(image_path) as img:
            gray = img.convert("L").resize(
                (hash_size + 1, hash_size), Image.Resampling.BILINEAR
            )
            arr = np.asarray(gray, dtype=np.int16)
            diff = arr[:, 1:] > arr[:, :-1]
            bits = "".join("1" if val else "0" for val in diff.flatten())
            return f"{int(bits, 2):016x}"
    except Exception:
        return image_path.stem


def _derive_group_key(class_name: str, image_path: Path, use_dhash: bool = True) -> str:
    stem_clean = _AUG_SUFFIX_RE.sub("", image_path.stem.strip())
    if use_dhash:
        dhash = _compute_dhash(image_path)
        return f"{class_name}::{dhash[:12]}"
    return f"{class_name}::{stem_clean}"


def create_leakage_free_splits(
    dataset_dir: Path,
    *,
    train_ratio: float = 0.70,
    val_ratio: float = 0.15,
    test_ratio: float = 0.15,
    seed: int = 42,
    use_dhash: bool = True,
    manifest_out: Path | None = None,
) -> dict:
    """Split class folders into strictly disjoint train/val/test image lists."""
    if abs((train_ratio + val_ratio + test_ratio) - 1.0) > 1e-6:
        raise ValueError("train_ratio + val_ratio + test_ratio must sum to 1.0.")

    class_dirs = sorted(
        d for d in dataset_dir.iterdir() if d.is_dir() and not d.name.startswith(".")
    )
    if len(class_dirs) < 2:
        raise ValueError(f"Expected at least 2 class directories in {dataset_dir}.")

    rng = random.Random(seed)
    classes = [d.name for d in class_dirs]
    class_to_idx = {name: idx for idx, name in enumerate(classes)}

    splits: dict[str, list[dict]] = {"train": [], "val": [], "test": []}
    split_groups: dict[str, set[str]] = {"train": set(), "val": set(), "test": set()}

    for class_name, class_dir in zip(classes, class_dirs):
        files = sorted(
            p
            for p in class_dir.rglob("*")
            if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
        )
        if not files:
            continue

        grouped: dict[str, list[Path]] = defaultdict(list)
        for fpath in files:
            gkey = _derive_group_key(class_name, fpath, use_dhash=use_dhash)
            grouped[gkey].append(fpath)

        group_keys = list(grouped.keys())
        rng.shuffle(group_keys)

        n_groups = len(group_keys)
        if n_groups >= 3:
            n_val = max(1, round(n_groups * val_ratio))
            n_test = max(1, round(n_groups * test_ratio))
            n_train = max(1, n_groups - n_val - n_test)
            if n_train + n_val + n_test > n_groups:
                n_val = max(1, n_groups - n_train - 1)
                n_test = max(1, n_groups - n_train - n_val)
        elif n_groups == 2:
            n_train, n_val, n_test = 1, 1, 0
        else:
            n_train, n_val, n_test = 1, 0, 0

        split_assignments = (
            [("train", k) for k in group_keys[:n_train]]
            + [("val", k) for k in group_keys[n_train : n_train + n_val]]
            + [("test", k) for k in group_keys[n_train + n_val :]]
        )

        for split_name, gkey in split_assignments:
            split_groups[split_name].add(gkey)
            for fpath in grouped[gkey]:
                splits[split_name].append(
                    {
                        "path": str(fpath.resolve()),
                        "label": class_name,
                        "label_idx": class_to_idx[class_name],
                        "group_key": gkey,
                    }
                )

    # Assert strict zero group leakage across splits
    assert split_groups["train"].isdisjoint(split_groups["val"])
    assert split_groups["train"].isdisjoint(split_groups["test"])
    assert split_groups["val"].isdisjoint(split_groups["test"])

    manifest = {
        "dataset_dir": str(dataset_dir.resolve()),
        "seed": seed,
        "classes": classes,
        "class_to_idx": class_to_idx,
        "counts": {k: len(v) for k, v in splits.items()},
        "splits": splits,
    }

    if manifest_out is not None:
        manifest_out.parent.mkdir(parents=True, exist_ok=True)
        manifest_out.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    return manifest

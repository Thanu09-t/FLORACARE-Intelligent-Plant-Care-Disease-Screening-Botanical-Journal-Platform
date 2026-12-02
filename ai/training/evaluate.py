"""Evaluation metrics: precision, recall, F1-score, confusion matrix, ECE, and uncertainty."""

import json
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    precision_recall_fscore_support,
)
from torch.utils.data import DataLoader, Dataset

from ai.inference.preprocessing import build_eval_transform
from ai.training.calibrate import compute_ece


class ManifestImageDataset(Dataset):
    """Dataset backed by an explicit leakage-free split manifest list."""

    def __init__(self, samples: list[dict], transform):
        self.samples = samples
        self.transform = transform

    def __len__(self) -> int:
        return len(self.samples)

    def __getitem__(self, idx: int):
        item = self.samples[idx]
        with Image.open(item["path"]) as img:
            tensor = self.transform(img.convert("RGB"))
        return tensor, int(item["label_idx"])


def collect_logits_and_labels(
    model: torch.nn.Module,
    loader: DataLoader,
    device: torch.device,
) -> tuple[torch.Tensor, torch.Tensor]:
    """Run deterministic inference across a dataloader and return (logits, labels)."""
    model.eval()
    all_logits = []
    all_labels = []
    with torch.inference_mode():
        for inputs, targets in loader:
            inputs = inputs.to(device)
            outputs = model(inputs)
            all_logits.append(outputs.cpu())
            all_labels.append(targets.cpu())

    if not all_logits:
        return torch.empty((0, 0)), torch.empty((0,), dtype=torch.long)
    return torch.cat(all_logits, dim=0), torch.cat(all_labels, dim=0)


def evaluate_predictions(
    logits: torch.Tensor,
    labels: torch.Tensor,
    classes: list[str],
    *,
    temperature: float = 1.0,
    confidence_threshold: float = 0.58,
) -> dict:
    """Compute macro/weighted/per-class metrics, confusion matrix, and calibration error."""
    if logits.numel() == 0:
        return {"num_samples": 0}

    scaled_probs = torch.softmax(logits.float() / max(0.1, temperature), dim=1).numpy()
    y_true = labels.numpy()
    y_pred = np.argmax(scaled_probs, axis=1)
    max_probs = np.max(scaled_probs, axis=1)

    acc = float(accuracy_score(y_true, y_pred))
    macro_p, macro_r, macro_f1, _ = precision_recall_fscore_support(
        y_true, y_pred, average="macro", zero_division=0
    )
    weighted_p, weighted_r, weighted_f1, _ = precision_recall_fscore_support(
        y_true, y_pred, average="weighted", zero_division=0
    )
    per_p, per_r, per_f1, per_sup = precision_recall_fscore_support(
        y_true,
        y_pred,
        labels=list(range(len(classes))),
        average=None,
        zero_division=0,
    )
    cm = confusion_matrix(y_true, y_pred, labels=list(range(len(classes)))).tolist()
    ece = compute_ece(scaled_probs, y_true)
    uncertain_rate = float(np.mean(max_probs < confidence_threshold))

    per_class = {
        cls_name: {
            "precision": round(float(per_p[idx]), 4),
            "recall": round(float(per_r[idx]), 4),
            "f1_score": round(float(per_f1[idx]), 4),
            "support": int(per_sup[idx]),
        }
        for idx, cls_name in enumerate(classes)
    }

    return {
        "num_samples": int(len(y_true)),
        "accuracy": round(acc, 4),
        "macro_precision": round(float(macro_p), 4),
        "macro_recall": round(float(macro_r), 4),
        "macro_f1": round(float(macro_f1), 4),
        "weighted_precision": round(float(weighted_p), 4),
        "weighted_recall": round(float(weighted_r), 4),
        "weighted_f1": round(float(weighted_f1), 4),
        "ece": ece,
        "uncertain_abstention_rate": round(uncertain_rate, 4),
        "confusion_matrix": {"labels": classes, "matrix": cm},
        "per_class": per_class,
    }


def evaluate_directory_dataset(
    model: torch.nn.Module,
    dataset_dir: Path,
    class_to_idx: dict[str, int],
    classes: list[str],
    *,
    image_size: int = 224,
    temperature: float = 1.0,
    confidence_threshold: float = 0.58,
    batch_size: int = 32,
    device: torch.device | None = None,
) -> dict | None:
    """Evaluate a trained model on a separate real-world smartphone test directory."""
    if not dataset_dir.exists():
        return None

    samples = []
    valid_exts = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
    for cls_dir in sorted(d for d in dataset_dir.iterdir() if d.is_dir()):
        if cls_dir.name not in class_to_idx:
            continue
        for fpath in sorted(cls_dir.rglob("*")):
            if fpath.is_file() and fpath.suffix.lower() in valid_exts:
                samples.append({"path": str(fpath), "label_idx": class_to_idx[cls_dir.name]})

    if not samples:
        return None

    dev = device or torch.device("cpu")
    ds = ManifestImageDataset(samples, build_eval_transform(image_size))
    loader = DataLoader(ds, batch_size=batch_size, shuffle=False, num_workers=0)
    logits, labels = collect_logits_and_labels(model, loader, dev)
    report = evaluate_predictions(
        logits,
        labels,
        classes,
        temperature=temperature,
        confidence_threshold=confidence_threshold,
    )
    return report


def save_evaluation_report(report: dict, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

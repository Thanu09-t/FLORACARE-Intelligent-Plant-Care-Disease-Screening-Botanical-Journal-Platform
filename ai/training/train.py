"""PlantVillage & real-world validation PyTorch training pipeline."""

import argparse
import copy
import json
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
from PIL import Image
from sklearn.metrics import f1_score
from torch.utils.data import DataLoader, Dataset

from ai.inference.architecture import (
    build_classifier_model,
    freeze_backbone_features,
    unfreeze_all_layers,
)
from ai.inference.preprocessing import build_eval_transform, build_train_transform
from ai.training.calibrate import fit_temperature_and_ood_bounds
from ai.training.evaluate import (
    ManifestImageDataset,
    collect_logits_and_labels,
    evaluate_directory_dataset,
    evaluate_predictions,
    save_evaluation_report,
)
from ai.training.split_dataset import create_leakage_free_splits


class _AugmentedManifestDataset(Dataset):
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


def _compute_class_weights(samples: list[dict], num_classes: int) -> torch.Tensor:
    counts = np.zeros(num_classes, dtype=np.float32)
    for s in samples:
        counts[int(s["label_idx"])] += 1.0
    counts = np.maximum(counts, 1.0)
    weights = counts.sum() / (num_classes * counts)
    return torch.tensor(weights, dtype=torch.float32)


def run_training_pipeline(
    data_dir: Path,
    checkpoint_dir: Path,
    *,
    real_world_val_dir: Path | None = None,
    backbone: str = "mobilenet_v3_large",
    pretrained: bool = True,
    image_size: int = 224,
    batch_size: int = 32,
    warmup_epochs: int = 2,
    finetune_epochs: int = 8,
    warmup_lr: float = 1e-3,
    finetune_lr: float = 2e-4,
    weight_decay: float = 1e-4,
    label_smoothing: float = 0.08,
    confidence_threshold: float = 0.58,
    entropy_threshold: float = 0.65,
    margin_threshold: float = 0.12,
    seed: int = 42,
    use_dhash: bool = True,
) -> dict:
    """Execute leakage-free splitting, 2-stage training, calibration, and test evaluation."""
    torch.manual_seed(seed)
    np.random.seed(seed)

    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = checkpoint_dir / "splits_manifest.json"
    manifest = create_leakage_free_splits(
        data_dir,
        seed=seed,
        use_dhash=use_dhash,
        manifest_out=manifest_path,
    )

    classes: list[str] = manifest["classes"]
    class_to_idx: dict[str, int] = manifest["class_to_idx"]
    num_classes = len(classes)

    train_samples = manifest["splits"]["train"]
    val_samples = manifest["splits"]["val"] or train_samples
    test_samples = manifest["splits"]["test"] or val_samples

    train_ds = _AugmentedManifestDataset(train_samples, build_train_transform(image_size))
    val_ds = ManifestImageDataset(val_samples, build_eval_transform(image_size))
    test_ds = ManifestImageDataset(test_samples, build_eval_transform(image_size))

    train_loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True, num_workers=0)
    val_loader = DataLoader(val_ds, batch_size=batch_size, shuffle=False, num_workers=0)
    test_loader = DataLoader(test_ds, batch_size=batch_size, shuffle=False, num_workers=0)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = build_classifier_model(backbone, num_classes, pretrained=pretrained).to(device)

    class_weights = _compute_class_weights(train_samples, num_classes).to(device)
    criterion = nn.CrossEntropyLoss(weight=class_weights, label_smoothing=label_smoothing)

    best_state = copy.deepcopy(model.state_dict())
    best_val_f1 = -1.0

    def _run_epochs(epochs: int, lr: float):
        nonlocal best_state, best_val_f1
        if epochs <= 0:
            return
        params = [p for p in model.parameters() if p.requires_grad]
        optimizer = torch.optim.AdamW(params, lr=lr, weight_decay=weight_decay)
        scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(1, epochs))

        for _epoch in range(epochs):
            model.train()
            for inputs, targets in train_loader:
                inputs, targets = inputs.to(device), targets.to(device)
                optimizer.zero_grad()
                outputs = model(inputs)
                loss = criterion(outputs, targets)
                loss.backward()
                optimizer.step()
            scheduler.step()

            val_logits, val_labels = collect_logits_and_labels(model, val_loader, device)
            if val_logits.numel() > 0:
                preds = torch.argmax(val_logits, dim=1).numpy()
                val_f1 = float(f1_score(val_labels.numpy(), preds, average="macro", zero_division=0))
                if val_f1 >= best_val_f1:
                    best_val_f1 = val_f1
                    best_state = copy.deepcopy(model.state_dict())

    if warmup_epochs > 0:
        freeze_backbone_features(model)
        _run_epochs(warmup_epochs, warmup_lr)

    unfreeze_all_layers(model)
    _run_epochs(finetune_epochs, finetune_lr)

    model.load_state_dict(best_state)
    model.eval()

    # Temperature calibration & OOD floor on validation set
    val_logits, val_labels = collect_logits_and_labels(model, val_loader, device)
    cal = fit_temperature_and_ood_bounds(val_logits, val_labels)

    # Evaluation on strictly held-out test set
    test_logits, test_labels = collect_logits_and_labels(model, test_loader, device)
    test_report = evaluate_predictions(
        test_logits,
        test_labels,
        classes,
        temperature=cal["temperature"],
        confidence_threshold=confidence_threshold,
    )

    real_world_report = None
    if real_world_val_dir is not None:
        real_world_report = evaluate_directory_dataset(
            model,
            real_world_val_dir,
            class_to_idx,
            classes,
            image_size=image_size,
            temperature=cal["temperature"],
            confidence_threshold=confidence_threshold,
            batch_size=batch_size,
            device=device,
        )

    weights_path = checkpoint_dir / "plant_disease_model.pt"
    class_map_path = checkpoint_dir / "class_indices.json"
    metadata_path = checkpoint_dir / "model_metadata.json"
    eval_path = checkpoint_dir / "evaluation_report.json"

    torch.save(best_state, weights_path)
    class_map_path.write_text(json.dumps(class_to_idx, indent=2), encoding="utf-8")

    metadata = {
        "model_version": f"{backbone}-pv-v1",
        "backbone": backbone,
        "image_size": image_size,
        "num_classes": num_classes,
        "classes": classes,
        "temperature": cal["temperature"],
        "confidence_threshold": confidence_threshold,
        "normalized_entropy_threshold": entropy_threshold,
        "min_margin_threshold": margin_threshold,
        "ood_max_logit_floor": cal["ood_max_logit_floor"],
        "split_counts": manifest["counts"],
    }
    metadata_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    full_report = {
        "backbone": backbone,
        "calibration": cal,
        "test_metrics": test_report,
        "real_world_metrics": real_world_report,
    }
    save_evaluation_report(full_report, eval_path)
    return full_report


def main() -> None:
    parser = argparse.ArgumentParser(description="Train FLORACARE plant disease model.")
    parser.add_argument("--data-dir", type=Path, default=Path("ai/data/plantvillage"))
    parser.add_argument("--real-world-dir", type=Path, default=Path("ai/data/real_world_val"))
    parser.add_argument("--checkpoint-dir", type=Path, default=Path("ai/models/checkpoints"))
    parser.add_argument(
        "--backbone",
        choices=["mobilenet_v3_large", "mobilenet_v3_small", "efficientnet_b0"],
        default="mobilenet_v3_large",
    )
    parser.add_argument("--warmup-epochs", type=int, default=3)
    parser.add_argument("--finetune-epochs", type=int, default=12)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--no-pretrained", action="store_true")
    args = parser.parse_args()

    report = run_training_pipeline(
        args.data_dir,
        args.checkpoint_dir,
        real_world_val_dir=args.real_world_dir,
        backbone=args.backbone,
        pretrained=not args.no_pretrained,
        warmup_epochs=args.warmup_epochs,
        finetune_epochs=args.finetune_epochs,
        batch_size=args.batch_size,
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

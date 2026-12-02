"""Confidence calibration (Temperature Scaling) and OOD threshold fitting."""

import numpy as np
import torch
import torch.nn as nn


def compute_ece(probs: np.ndarray, labels: np.ndarray, n_bins: int = 10) -> float:
    """Compute Expected Calibration Error (ECE) over probability bins."""
    if len(labels) == 0:
        return 0.0

    confidences = np.max(probs, axis=1)
    predictions = np.argmax(probs, axis=1)
    accuracies = (predictions == labels).astype(np.float64)

    bin_boundaries = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    for i in range(n_bins):
        in_bin = (confidences > bin_boundaries[i]) & (confidences <= bin_boundaries[i + 1])
        prop = float(np.mean(in_bin))
        if prop > 0:
            avg_conf = float(np.mean(confidences[in_bin]))
            avg_acc = float(np.mean(accuracies[in_bin]))
            ece += abs(avg_acc - avg_conf) * prop
    return round(float(ece), 5)


def fit_temperature_and_ood_bounds(
    val_logits: torch.Tensor,
    val_labels: torch.Tensor,
) -> dict[str, float]:
    """Fit Temperature T on validation logits and derive conservative OOD logit floor."""
    if val_logits.numel() == 0 or len(val_labels) < 2:
        return {
            "temperature": 1.0,
            "ece_before": 0.0,
            "ece_after": 0.0,
            "ood_max_logit_floor": -1e6,
        }

    logits_cpu = val_logits.detach().float().cpu()
    labels_cpu = val_labels.detach().long().cpu()

    probs_before = torch.softmax(logits_cpu, dim=1).numpy()
    ece_before = compute_ece(probs_before, labels_cpu.numpy())

    temperature_param = nn.Parameter(torch.ones(1) * 1.2)
    criterion = nn.CrossEntropyLoss()
    optimizer = torch.optim.LBFGS([temperature_param], lr=0.05, max_iter=50)

    def _eval():
        optimizer.zero_grad()
        temp = torch.clamp(temperature_param, min=0.35, max=10.0)
        loss = criterion(logits_cpu / temp, labels_cpu)
        loss.backward()
        return loss

    optimizer.step(_eval)
    fitted_temp = float(torch.clamp(temperature_param.detach(), min=0.35, max=10.0).item())

    probs_after = torch.softmax(logits_cpu / fitted_temp, dim=1).numpy()
    ece_after = compute_ece(probs_after, labels_cpu.numpy())

    # Derive OOD floor from 5th percentile of max logit on correctly predicted val samples
    max_logits, preds = torch.max(logits_cpu, dim=1)
    correct_mask = preds == labels_cpu
    if torch.any(correct_mask):
        correct_logits = max_logits[correct_mask].numpy()
        ood_floor = float(np.percentile(correct_logits, 5)) - 1.5
    else:
        ood_floor = float(np.percentile(max_logits.numpy(), 5)) - 2.0

    return {
        "temperature": round(fitted_temp, 4),
        "ece_before": ece_before,
        "ece_after": ece_after,
        "ood_max_logit_floor": round(ood_floor, 4),
    }

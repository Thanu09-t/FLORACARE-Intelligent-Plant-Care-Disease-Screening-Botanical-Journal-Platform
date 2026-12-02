"""Modular PyTorch backbone factory supporting MobileNetV3 and EfficientNet."""

from typing import Literal

import torch.nn as nn
from torchvision import models

SupportedBackbone = Literal["mobilenet_v3_large", "mobilenet_v3_small", "efficientnet_b0"]


def build_classifier_model(
    backbone: str,
    num_classes: int,
    *,
    pretrained: bool = True,
    dropout: float = 0.25,
) -> nn.Module:
    """Instantiate a modular plant disease classifier head over a torchvision backbone."""
    if num_classes < 2:
        raise ValueError("num_classes must be at least 2.")

    if backbone == "mobilenet_v3_large":
        weights = models.MobileNet_V3_Large_Weights.DEFAULT if pretrained else None
        model = models.mobilenet_v3_large(weights=weights)
        in_features = model.classifier[-1].in_features
        model.classifier[-1] = nn.Linear(in_features, num_classes)
        return model

    if backbone == "mobilenet_v3_small":
        weights = models.MobileNet_V3_Small_Weights.DEFAULT if pretrained else None
        model = models.mobilenet_v3_small(weights=weights)
        in_features = model.classifier[-1].in_features
        model.classifier[-1] = nn.Linear(in_features, num_classes)
        return model

    if backbone == "efficientnet_b0":
        weights = models.EfficientNet_B0_Weights.DEFAULT if pretrained else None
        model = models.efficientnet_b0(weights=weights)
        in_features = model.classifier[-1].in_features
        model.classifier = nn.Sequential(
            nn.Dropout(p=dropout, inplace=True),
            nn.Linear(in_features, num_classes),
        )
        return model

    raise ValueError(
        f"Unsupported backbone '{backbone}'. Choose from: mobilenet_v3_large, mobilenet_v3_small, efficientnet_b0."
    )


def freeze_backbone_features(model: nn.Module) -> None:
    """Freeze feature extractor layers for initial classifier-head warmup."""
    for name, param in model.named_parameters():
        if not name.startswith("classifier."):
            param.requires_grad = False


def unfreeze_all_layers(model: nn.Module) -> None:
    """Unfreeze all layers for end-to-end fine-tuning."""
    for param in model.parameters():
        param.requires_grad = True

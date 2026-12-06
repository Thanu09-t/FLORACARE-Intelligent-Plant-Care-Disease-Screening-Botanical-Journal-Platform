"""Modular PyTorch plant disease inference engine with calibration and OOD gating."""

import json
import math
from pathlib import Path

from PIL import Image

from ai.inference.explainer import build_plain_language_explanation, parse_class_label
from ai.inference.quality import ImageQualityReport, assess_image_quality

try:
    import torch

    from ai.inference.architecture import build_classifier_model
    from ai.inference.preprocessing import build_eval_transform

    _TORCH_AVAILABLE = True
except ImportError:  # pragma: no cover - optional in lightweight serverless deployments
    torch = None  # type: ignore[assignment]
    build_classifier_model = None  # type: ignore[assignment]
    build_eval_transform = None  # type: ignore[assignment]
    _TORCH_AVAILABLE = False


class PlantDiseasePredictor:
    """Loads trained PyTorch checkpoint artifacts and produces calibrated, uncertainty-aware diagnoses."""

    def __init__(
        self,
        *,
        weights_path: Path,
        class_map_path: Path,
        metadata_path: Path | None = None,
        eval_report_path: Path | None = None,
    ):
        self.weights_path = weights_path
        self.class_map_path = class_map_path
        self.metadata_path = metadata_path or (weights_path.parent / "model_metadata.json")
        self.eval_report_path = eval_report_path or (weights_path.parent / "evaluation_report.json")

        self.is_ready = False
        self.model = None
        self.classes: list[str] = []
        self.backbone: str = "mobilenet_v3_large"
        self.model_version: str = "untrained"
        self.image_size: int = 224
        self.temperature: float = 1.0
        self.confidence_threshold: float = 0.58
        self.entropy_threshold: float = 0.65
        self.margin_threshold: float = 0.12
        self.ood_logit_floor: float = -1e6
        self.evaluation_metrics: dict | None = None
        self._transform = build_eval_transform(224) if build_eval_transform is not None else None

        self._try_load()

    def _try_load(self) -> None:
        if (
            not _TORCH_AVAILABLE
            or not self.weights_path.is_file()
            or not self.class_map_path.is_file()
        ):
            self.is_ready = False
            return

        class_to_idx: dict[str, int] = json.loads(self.class_map_path.read_text(encoding="utf-8"))
        idx_to_class = {int(idx): label for label, idx in class_to_idx.items()}
        self.classes = [idx_to_class[i] for i in range(len(idx_to_class))]

        if self.metadata_path.is_file():
            meta = json.loads(self.metadata_path.read_text(encoding="utf-8"))
            self.backbone = meta.get("backbone", self.backbone)
            self.model_version = meta.get("model_version", self.backbone)
            self.image_size = int(meta.get("image_size", 224))
            self.temperature = float(meta.get("temperature", 1.0))
            self.confidence_threshold = float(meta.get("confidence_threshold", 0.58))
            self.entropy_threshold = float(meta.get("normalized_entropy_threshold", 0.65))
            self.margin_threshold = float(meta.get("min_margin_threshold", 0.12))
            self.ood_logit_floor = float(meta.get("ood_max_logit_floor", -1e6))

        if self.eval_report_path.is_file():
            self.evaluation_metrics = json.loads(
                self.eval_report_path.read_text(encoding="utf-8")
            )

        self._transform = build_eval_transform(self.image_size)
        model = build_classifier_model(
            self.backbone,
            len(self.classes),
            pretrained=False,
        )
        state = torch.load(self.weights_path, map_location="cpu", weights_only=True)
        model.load_state_dict(state)
        model.eval()
        self.model = model
        self.is_ready = True

    def status_summary(self) -> dict:
        return {
            "model_loaded": self.is_ready,
            "model_version": self.model_version,
            "backbone": self.backbone,
            "num_classes": len(self.classes),
            "classes": self.classes,
            "confidence_threshold": self.confidence_threshold,
            "temperature": self.temperature,
            "evaluation_metrics": self.evaluation_metrics,
        }

    def predict_pil(self, pil_image: Image.Image) -> dict:
        """Analyze a PIL image cleanly: Quality Gate -> PyTorch Inference -> OOD Gate -> Explanation."""
        quality: ImageQualityReport = assess_image_quality(pil_image)

        if not quality.is_suitable:
            explanation = build_plain_language_explanation(
                outcome_status="unsuitable_image",
                predicted_label=None,
                calibrated_confidence=None,
                alternatives=[],
                uncertainty_reasons=quality.issues,
                quality_feedback=quality.feedback,
                quality_metrics=quality.to_dict(),
            )
            return {
                "outcome_status": "unsuitable_image",
                "model_version": self.model_version,
                "quality": quality.to_dict(),
                "predicted_label": None,
                "calibrated_confidence": None,
                "alternatives": [],
                "uncertainty_reasons": quality.issues,
                **explanation,
            }

        if not self.is_ready or self.model is None:
            explanation = build_plain_language_explanation(
                outcome_status="model_not_trained",
                predicted_label=None,
                calibrated_confidence=None,
                alternatives=[],
                uncertainty_reasons=["checkpoint_not_loaded"],
                quality_feedback=quality.feedback,
                quality_metrics=quality.to_dict(),
            )
            return {
                "outcome_status": "model_not_trained",
                "model_version": "untrained",
                "quality": quality.to_dict(),
                "predicted_label": None,
                "calibrated_confidence": None,
                "alternatives": [],
                "uncertainty_reasons": ["Trained PlantVillage checkpoint not yet present."],
                **explanation,
            }

        tensor = self._transform(pil_image.convert("RGB")).unsqueeze(0)
        with torch.inference_mode():
            raw_logits = self.model(tensor).squeeze(0)
            max_logit = float(torch.max(raw_logits).item())
            scaled_probs = torch.softmax(raw_logits / max(0.1, self.temperature), dim=0)

        top_k = min(3, len(self.classes))
        top_probs, top_idxs = torch.topk(scaled_probs, k=top_k)

        candidates = []
        for prob_t, idx_t in zip(top_probs.tolist(), top_idxs.tolist()):
            raw_lbl = self.classes[idx_t]
            plant_n, prob_n, cat_n = parse_class_label(raw_lbl)
            candidates.append(
                {
                    "raw_label": raw_lbl,
                    "plant": plant_n,
                    "problem": prob_n,
                    "category": cat_n,
                    "confidence": round(float(prob_t), 4),
                }
            )

        p1 = float(top_probs[0].item())
        p2 = float(top_probs[1].item()) if top_k > 1 else 0.0
        margin = p1 - p2

        probs_list = scaled_probs.tolist()
        max_entropy = math.log(max(2, len(self.classes)))
        entropy = -sum(p * math.log(max(p, 1e-12)) for p in probs_list)
        norm_entropy = entropy / max_entropy

        uncertainty_reasons: list[str] = []
        if p1 < self.confidence_threshold:
            uncertainty_reasons.append(
                f"Calibrated confidence ({round(p1 * 100, 1)}%) is below certainty threshold ({round(self.confidence_threshold * 100)}%)."
            )
        if norm_entropy > self.entropy_threshold:
            uncertainty_reasons.append(
                "Prediction probability is spread thinly across multiple unrelated classes."
            )
        if len(self.classes) >= 2 and margin < self.margin_threshold:
            uncertainty_reasons.append(
                "Top candidate diagnoses are too close in probability to distinguish reliably."
            )
        if max_logit < self.ood_logit_floor:
            uncertainty_reasons.append(
                "Image features fall outside the trained leaf distribution (out-of-distribution signal)."
            )

        if uncertainty_reasons:
            explanation = build_plain_language_explanation(
                outcome_status="uncertain",
                predicted_label=None,
                calibrated_confidence=round(p1, 4),
                alternatives=candidates,
                uncertainty_reasons=uncertainty_reasons,
                quality_feedback=quality.feedback,
                quality_metrics=quality.to_dict(),
            )
            return {
                "outcome_status": "uncertain",
                "model_version": self.model_version,
                "quality": quality.to_dict(),
                "predicted_label": None,
                "calibrated_confidence": round(p1, 4),
                "alternatives": candidates,
                "uncertainty_reasons": uncertainty_reasons,
                **explanation,
            }

        top_candidate = candidates[0]
        alternatives = candidates[1:]
        explanation = build_plain_language_explanation(
            outcome_status="diagnosed",
            predicted_label=top_candidate["raw_label"],
            calibrated_confidence=top_candidate["confidence"],
            alternatives=alternatives,
            uncertainty_reasons=[],
            quality_feedback=quality.feedback,
            quality_metrics=quality.to_dict(),
        )

        return {
            "outcome_status": "diagnosed",
            "model_version": self.model_version,
            "quality": quality.to_dict(),
            "predicted_label": top_candidate["raw_label"],
            "calibrated_confidence": top_candidate["confidence"],
            "alternatives": alternatives,
            "uncertainty_reasons": [],
            **explanation,
        }

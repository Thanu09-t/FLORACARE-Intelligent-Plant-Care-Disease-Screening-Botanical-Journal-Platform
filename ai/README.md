# FLORACARE AI Pipeline — PlantVillage Training & Real-World Validation

## Architecture

- **Backbones (`ai/inference/architecture.py`)**: Modular PyTorch image classifiers supporting `mobilenet_v3_large` (default), `mobilenet_v3_small`, and `efficientnet_b0`.
- **Quality Gate (`ai/inference/quality.py`)**: Deterministic sharpness (Laplacian variance), brightness, contrast, resolution, and botanical foliage checks. Unsuitable or blurry photos are rejected with actionable guidance rather than forced through classification.
- **Leakage-Free Splitting (`ai/training/split_dataset.py`)**: Uses filename stem grouping + 64-bit perceptual difference hashing (`dhash`) so augmented PlantVillage duplicates stay strictly in one split (`train`, `val`, or `test`).
- **Calibration & OOD (`ai/training/calibrate.py`)**: Temperature scaling fitted on validation logits (with Expected Calibration Error tracking) plus OOD max-logit floor and normalized entropy gating.
- **Evaluation (`ai/training/evaluate.py`)**: Computes accuracy, macro/weighted/per-class precision, recall, F1-score, confusion matrix, ECE, and abstention rate on held-out test images and `ai/data/real_world_val/` smartphone photographs.
- **Explanation Layer (`ai/inference/explainer.py`)**: Decoupled translator converting verified classifier predictions into plain-language guidance from `ai/configs/disease_knowledge.json` without overriding predictions or inventing diagnoses.

## Training Workflow

1. Install full AI & testing dependencies (kept separate from root `requirements.txt` for lean serverless deployments):

```bash
pip install -r requirements-ai.txt
```

2. Place PlantVillage class folders inside `ai/data/plantvillage/<Class_Name>/*.jpg`.
3. Optionally place real-world smartphone test photos inside `ai/data/real_world_val/<Class_Name>/*.jpg`.
4. Run training, calibration, and evaluation from the repository root:

```bash
python -m ai.training.train --data-dir ai/data/plantvillage --real-world-dir ai/data/real_world_val --backbone mobilenet_v3_large
```

5. Outputs saved to `ai/models/checkpoints/`:
   - `plant_disease_model.pt`
   - `class_indices.json`
   - `model_metadata.json`
   - `evaluation_report.json`
   - `splits_manifest.json`

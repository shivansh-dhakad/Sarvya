# ML Model Inspection (Phase 1, read-only)

Phase 1 does **not** run inference, retrain, rename, replace or modify any model weight. This document records what exists, so Phase 2 can integrate the model without surprises.

## 1. Files in `backend/models/`

| File | Size (bytes) | Last modified | SHA-256 |
|------|-------------:|---------------|---------|
| `yolo26s(1024).pt` | 20,403,653 | 2026-11-24 07:41 | `70f3f8e9684ca0f9d1142d5d73856c3e4e4b651f8877c8e8e90937992d074c9f` |
| `yolo26s(640).pt` | 20,322,373 | 2026-11-23 19:26 | `fca632480f4c3dace6a4f9a3f5932c4ed356a18138cd5a6f096e5073b05da39b` |

- Both files were left exactly as delivered. No file in `backend/models/` was opened for training, loading or conversion.
- The names are kept as delivered (including the parentheses). Phase 2 must map them to model references in configuration rather than renaming the files.
- Checksums above let later phases confirm the weights are unchanged.

## 2. Reference ML pipeline (observed during inspection)

The model training/inference repository (separate from this workspace) was inspected read-only. Recorded findings:

- **Ensemble of two detectors**, both based on the YOLO26s family:
  - 1024-resolution model (`yolo26s_1024_best.pt` in the ML repo) run at **1088 px** with **TTA** (test-time augmentation).
  - 640-resolution model (`yolo26s_640_best.pt` in the ML repo) run at **640 px**.
- **Fusion:** Weighted Boxes Fusion (WBF) with **IoU threshold 0.55** and **equal weights (1 : 1)** for the two detectors' boxes.
- **Classes (4 damage classes):**

| Class | Meaning | Used in Pavexa as |
|-------|---------|-------------------|
| `D00` | Longitudinal crack | `DamageType.D00` |
| `D10` | Transverse crack | `DamageType.D10` |
| `D20` | Alligator crack | `DamageType.D20` |
| `D40` | Pothole | `DamageType.D40` |

- Pavexa adds `unknown` as a fifth, non-model class for citizen reports where the damage type is not known. A model prediction cannot be `unknown`.

Corresponding constants live in `backend/app/models/enums.py` (`DamageType`, `DAMAGE_TYPE_LABELS`) and `frontend/src/utils/constants.ts` (`DAMAGE_TYPE_LABELS`, `DAMAGE_TYPE_OPTIONS`).

## 3. How Phase 1 uses these classes (without inference)

- Citizens pick a damage type on the report form (including "Unknown / not sure"). The value is stored in `reports.damage_type` with no model involvement.
- A ticket copies the first known damage type from its linked reports when no type is given, or an authority sets it directly.
- The scoring model assigns severity weights to the damage classes (`scoring_factors` with `factor_key = "damage_type"`, default scores D00 = 2, D10 = 2, D20 = 3, D40 = 4, unknown = 1). Administrators can change them.
- No model output is stored, read or required anywhere in Phase 1. Ticket severity never comes from a model prediction alone: it is a weighted, explainable score, and an authority `verified_severity` overrides the citizen claim.

## 4. Constraints for Phase 2 integration

1. **Do not** retrain, rename, replace or overwrite the existing weights without an explicit decision.
2. Treat model output as one input among several. Ticket severity must remain explainable and overridable by a human.
3. Keep the ensemble configuration in configuration, not code: 1088 + TTA for the 1024 model, 640 for the 640 model, WBF IoU 0.55, equal weights 1 : 1.
4. Store prediction metadata (model version, class, confidence, boxes) separately from citizen claims, so a report's original evidence and the model's suggestion stay distinguishable.
5. If the model score becomes a scoring factor, add it through `scoring_factors` (new `factor_key` in `KNOWN_FACTOR_KEYS` and defaults) so administrators control its weight and the existing audit trail and versioning apply.
6. Inference dependencies (PyTorch, Ultralytics or equivalent, WBF implementation) are intentionally absent from `backend/requirements.txt` in Phase 1.

# GroundTruth Annotation Guide v1.0

## Scope
Daily/hourly ESP32-CAM frames of maize plots are labelled for growth_stage, germinated and stress_flag using the controlled vocabulary in label_taxonomy.csv.

## Procedure
1. View the frame at full resolution.
2. Assign growth_stage using the single best-matching class.
3. Set germinated = true once any shoot is visible above the surface.
4. Set stress_flag to the most prominent visible stress, else none.
5. Record annotator initials, date and label_version.

## Quality control
- 20% of frames are independently double-annotated.
- Disagreements are logged and adjudicated by the data steward.
- Labels are versioned; corrections create a new label_version and never overwrite history.

## Edge cases
- Ambiguous emergence (tip barely visible): label emergence, germinated=true.
- Shadow vs discoloration: judge under midday frames only.

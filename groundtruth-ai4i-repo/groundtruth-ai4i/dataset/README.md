# GroundTruth Dataset (Pilot v1.0.0)

Multimodal maize germination and early-growth ground-truth data for Zimbabwean agricultural AI: environmental sensor readings paired with time-stamped plot imagery.

## Important
This package contains a DECLARED SYNTHETIC STRUCTURAL SAMPLE (physically plausible, pipeline-generated; illustrative window 1-6 July 2026). Real field collection commences 9 July 2026 and supersedes this sample in v1.0.0.

## Structure
metadata/ schema/ raw/ processed/ labels/ validation/ governance/ + manifest.csv (see Annex C).

## Join key
image_index.linked_record_id -> sensor_readings.record_id.

## Load test
`i.merge(s, left_on='linked_record_id', right_on='record_id')` loads and joins in pandas with no manual editing.

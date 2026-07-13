# GroundTruth Data Quality Report (Annex D) — v1.0.0

| Report item | Response |
|---|---|
| Dataset name / version | GroundTruth structural sample / v1.0.0 |
| Collection period | 2026-07-01 to 2026-07-06 (+02:00), declared synthetic structural sample |
| Records / files | 480 sensor records; 60 image-index rows; 60 label rows |
| Completeness | Critical fields 99.4% (3 flagged soil-moisture readings) |
| Accuracy audit | Weekly field sample vs reference thermometer/hygrometer; error log kept |
| Consistency / validity | Units + controlled vocabularies enforced by dictionary; schema validation on ingest |
| Uniqueness / integrity | 0 duplicates; 60/60 image->sensor joins resolve |
| Timeliness | 15-min cadence; seasonal refresh planned (v2 summer) |
| Outliers / anomalies | 3 invalid soil-moisture readings flagged valid=false; recalibration logged |
| Label quality | 100% taxonomy-compliant; 20% double-annotation from week 2 |
| Bias & coverage | Single plot/crop/region/season — disclosed in bias register with targets |
| Privacy checks | No personal data; coordinate masking verified on open extract |
| Validation status | PASS with 1 warning (range check — 3 records flagged) |

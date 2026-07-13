#!/usr/bin/env python3
"""
GroundTruth — ingest validator
AI4I 2026 · Track 1: Data · Team GroundTruth

Implements every check declared in dataset/validation/validation_rules.json.
Runs on ingest. Nothing is silently deleted: failing rows are flagged
valid=false, retained, and written to the issue log with an owner and a
corrective action.

Usage:
    python tools/validate_ingest.py dataset/
    python tools/validate_ingest.py dataset/ --report dataset/validation/quality_report.md

Exit code 0 = PASS (possibly with warnings), 1 = FAIL (release blocked).
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

import pandas as pd

CRITICAL = [
    "record_id", "timestamp", "soil_moisture_pct", "soil_temp_c",
    "air_temp_c", "humidity_pct", "light_lux", "pressure_hpa",
]
BATT_RELIABLE_V = 3.30
FLATLINE_WINDOW = 8          # stuck value over 8 consecutive readings
COMPLETENESS_PASS = 0.95     # >=95% on critical fields
COMPLETENESS_WARN = 0.90

GROWTH_STAGES = {"pre_emergence", "emergence", "seedling_V1", "seedling_V2", "established"}
STRESS_FLAGS = {"none", "moisture_stress", "discoloration", "damage"}


class Issues:
    """The issue log. Every failure gets an owner and a corrective action."""

    def __init__(self):
        self.rows = []
        self.blocking = False

    def add(self, check, severity, count, detail, action, owner="data steward"):
        self.rows.append(dict(check=check, severity=severity, records=count,
                              detail=detail, action=action, owner=owner))
        if severity == "fail":
            self.blocking = True

    def to_frame(self):
        return pd.DataFrame(self.rows)


def ranges_from_dictionary(dict_path):
    """Ranges are declared once, in the data dictionary. The validator reads them
    from there rather than hard-coding a second, driftable copy."""
    d = pd.read_csv(dict_path)
    out = {}
    for _, r in d.iterrows():
        allowed = str(r.get("allowed_values", ""))
        if r.get("data_type") in ("float", "integer") and "-" in allowed:
            try:
                body = allowed.replace("to", "-").replace(" ", "")
                if body.startswith("-"):          # negative lower bound, e.g. -5-55
                    lo, hi = body[1:].split("-", 1)
                    lo = "-" + lo
                else:
                    lo, hi = body.split("-", 1)
                out[r["field_name"]] = (float(lo), float(hi))
            except ValueError:
                continue
    return out


def validate(pkg: Path, issues: Issues):
    sensors = pd.read_csv(pkg / "processed" / "sensor_readings_v1.csv")
    images = pd.read_csv(pkg / "processed" / "image_index_v1.csv")
    labels = pd.read_csv(pkg / "labels" / "growth_labels_v1.csv")
    ranges = ranges_from_dictionary(pkg / "schema" / "data_dictionary.csv")

    # --- schema_compliance -------------------------------------------------
    schema = json.loads((pkg / "schema" / "schema.json").read_text())
    missing_cols = [c for c in CRITICAL if c not in sensors.columns]
    if missing_cols:
        issues.add("schema_compliance", "fail", len(missing_cols),
                   f"missing columns: {missing_cols}", "reject file; fix ingest mapping")

    # --- range_check -------------------------------------------------------
    bad = pd.Series(False, index=sensors.index)
    for field, (lo, hi) in ranges.items():
        if field in sensors.columns:
            out_of_range = ~sensors[field].between(lo, hi)
            bad |= out_of_range.fillna(False)
    n_bad = int(bad.sum())
    if n_bad:
        issues.add("range_check", "warning", n_bad,
                   "readings outside the dictionary range",
                   "flag valid=false, retain in log, schedule sensor recalibration")
    sensors.loc[bad, "valid"] = False

    # --- missing_value (critical fields) -----------------------------------
    complete = sensors[CRITICAL].notna().all(axis=1).mean()
    if complete < COMPLETENESS_WARN:
        issues.add("missing_value", "fail", int((1 - complete) * len(sensors)),
                   f"critical-field completeness {complete:.1%} (<90%)",
                   "block release; investigate node dropout")
    elif complete < COMPLETENESS_PASS:
        issues.add("missing_value", "warning", int((1 - complete) * len(sensors)),
                   f"critical-field completeness {complete:.1%} (90-95%)",
                   "investigate gaps before release")

    # --- duplicate_check ---------------------------------------------------
    dupes = int(sensors.duplicated(subset=["node_id", "timestamp"]).sum())
    if dupes:
        issues.add("duplicate_check", "fail", dupes,
                   "duplicate node_id+timestamp", "collapse duplicates and log")

    # --- flatline_check ----------------------------------------------------
    for ch in ["soil_moisture_pct", "soil_temp_c", "air_temp_c", "humidity_pct", "pressure_hpa"]:
        if ch not in sensors.columns:
            continue
        s = sensors[ch]
        stuck = (s.diff().abs() < 1e-9).rolling(FLATLINE_WINDOW).sum() >= FLATLINE_WINDOW - 1
        n = int(stuck.fillna(False).sum())
        if n:
            issues.add("flatline_check", "warning", n,
                       f"{ch} unchanged over {FLATLINE_WINDOW} consecutive readings",
                       "inspect sensor for stuck output; replace if confirmed")

    # --- battery_gate ------------------------------------------------------
    if "battery_v" in sensors.columns:
        weak = int((sensors["battery_v"] < BATT_RELIABLE_V).sum())
        if weak:
            issues.add("battery_gate", "warning", weak,
                       f"readings taken below {BATT_RELIABLE_V} V",
                       "mark unreliable; recharge/replace cell before next cycle")

    # --- timestamp_monotonicity -------------------------------------------
    ts = pd.to_datetime(sensors["timestamp"], format="ISO8601", errors="coerce")
    if ts.isna().any():
        issues.add("schema_compliance", "fail", int(ts.isna().sum()),
                   "unparseable timestamps (expect ISO 8601 +02:00)", "reject rows")
    for node, grp in sensors.assign(_ts=ts).groupby("node_id"):
        if not grp["_ts"].is_monotonic_increasing:
            issues.add("timestamp_monotonicity", "fail", 1,
                       f"non-monotonic timestamps on {node}",
                       "check node RTC/NTP sync; re-sort and log")

    # --- referential_integrity --------------------------------------------
    orphans = int((~images["linked_record_id"].isin(sensors["record_id"])).sum())
    if orphans:
        issues.add("referential_integrity", "fail", orphans,
                   "frames whose linked_record_id does not resolve",
                   "re-run nearest-timestamp join; flag orphan frames")

    # --- taxonomy (labels) -------------------------------------------------
    if "growth_stage" in labels.columns:
        bad_stage = int((~labels["growth_stage"].isin(GROWTH_STAGES)).sum())
        if bad_stage:
            issues.add("schema_compliance", "fail", bad_stage,
                       "growth_stage outside the controlled taxonomy",
                       "return to annotator against annotation_guide.md")
    if "stress_flag" in labels.columns:
        bad_stress = int((~labels["stress_flag"].isin(STRESS_FLAGS)).sum())
        if bad_stress:
            issues.add("schema_compliance", "fail", bad_stress,
                       "stress_flag outside the controlled taxonomy",
                       "return to annotator against annotation_guide.md")

    # --- machine_loading ---------------------------------------------------
    joined = images.merge(sensors, left_on="linked_record_id", right_on="record_id")
    if len(joined) != len(images):
        issues.add("machine_loading", "fail", len(images) - len(joined),
                   "package does not join cleanly in pandas", "block release")

    # --- manifest integrity (SHA-256) --------------------------------------
    man = pd.read_csv(pkg / "manifest.csv")
    mismatched = []
    for _, r in man.iterrows():
        f = pkg / r["path"]
        if not f.exists():
            mismatched.append((r["path"], "missing"))
            continue
        h = hashlib.sha256(f.read_bytes()).hexdigest()
        if h != r["sha256"]:
            mismatched.append((r["path"], "checksum mismatch"))
    if mismatched:
        issues.add("manifest_integrity", "fail", len(mismatched),
                   f"manifest does not match files on disk: {mismatched[:3]}",
                   "regenerate manifest; investigate tampering or partial write")

    return dict(
        sensor_rows=len(sensors),
        image_rows=len(images),
        label_rows=len(labels),
        joined=f"{len(joined)}/{len(images)}",
        completeness=f"{complete:.1%}",
        flagged_invalid=int((~sensors["valid"]).sum()),
        duplicates=dupes,
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("package", type=Path, help="path to the dataset package")
    ap.add_argument("--report", type=Path, help="write a markdown quality report here")
    args = ap.parse_args()

    issues = Issues()
    stats = validate(args.package, issues)

    status = "FAIL" if issues.blocking else ("PASS with warnings" if issues.rows else "PASS")
    print(f"\nGroundTruth ingest validation — {status}\n")
    for k, v in stats.items():
        print(f"  {k:20s} {v}")
    if issues.rows:
        print()
        print(issues.to_frame().to_string(index=False))

    if args.report:
        lines = [
            "# GroundTruth — Data Quality Report",
            "",
            f"**Validation status:** {status}",
            "",
            "| item | value |",
            "|---|---|",
            *[f"| {k} | {v} |" for k, v in stats.items()],
        ]
        if issues.rows:
            lines += ["", "## Issue log", "",
                      issues.to_frame().to_markdown(index=False)]
        lines += ["", "_Failing records are flagged `valid=false` and retained. "
                      "Nothing is silently deleted._"]
        args.report.write_text("\n".join(lines) + "\n")
        print(f"\nreport written: {args.report}")

    sys.exit(1 if issues.blocking else 0)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""GroundTruth machine-loading test (Minimum Expectations guidance, section 6.3).

Loads the dataset package with pandas only, verifies row counts, join
integrity, duplicates, QC flags, and every SHA-256 checksum in manifest.csv.
Run from the repository root: python tools/load_test.py
"""

import hashlib
import os
import sys

import pandas as pd

PKG = os.path.join(os.path.dirname(__file__), "..", "dataset")


def main() -> int:
    ok = True

    sensors = pd.read_csv(os.path.join(PKG, "processed", "sensor_readings_v1.csv"))
    images = pd.read_csv(os.path.join(PKG, "processed", "image_index_v1.csv"))
    labels = pd.read_csv(os.path.join(PKG, "labels", "growth_labels_v1.csv"))

    joined = images.merge(sensors, left_on="linked_record_id", right_on="record_id")
    dups = int(sensors["record_id"].duplicated().sum())
    flagged = int((~sensors["valid"]).sum())

    print(f"sensor rows:        {len(sensors)}")
    print(f"image rows:         {len(images)}")
    print(f"label rows:         {len(labels)}")
    print(f"image->sensor join: {len(joined)}/{len(images)}")
    print(f"duplicate IDs:      {dups}")
    print(f"QC-flagged records: {flagged}")

    ok &= len(joined) == len(images)
    ok &= dups == 0

    manifest = pd.read_csv(os.path.join(PKG, "manifest.csv"))
    mismatches = []
    for _, row in manifest.iterrows():
        path = os.path.join(PKG, row["path"])
        if not os.path.exists(path):
            mismatches.append((row["path"], "MISSING"))
            continue
        digest = hashlib.sha256(open(path, "rb").read()).hexdigest()
        if digest != row["sha256"]:
            mismatches.append((row["path"], "SHA-256 MISMATCH"))
        elif os.path.getsize(path) != row["bytes"]:
            mismatches.append((row["path"], "SIZE MISMATCH"))

    print(f"manifest entries:   {len(manifest)}")
    if mismatches:
        ok = False
        for path, reason in mismatches:
            print(f"  FAIL {path}: {reason}")
    else:
        print("checksums:          all match")

    print("RESULT:             " + ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

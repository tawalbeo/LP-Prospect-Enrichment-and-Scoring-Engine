"""
run.py — Orchestrate ingest → enrich → score pipeline.
"""

import argparse
import sys
import os

# Add parent to path so pipeline modules resolve
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pipeline.ingest import ingest
from pipeline.enrich import enrich
from pipeline.score import score, validate, export_csv


def main():
    parser = argparse.ArgumentParser(description="PaceZero LP Enrichment Pipeline")
    parser.add_argument(
        "--skip-enrich",
        action="store_true",
        help="Skip enrichment step (re-score only, no API calls)",
    )
    args = parser.parse_args()

    print("=" * 60)
    print("  PaceZero LP Prospect Enrichment & Scoring Engine")
    print("=" * 60)

    # Step 1: Ingest
    print("\n--- STEP 1: Ingesting CSV ---")
    ingest()

    # Step 2: Enrich (optional skip)
    total_tokens = 0
    if args.skip_enrich:
        print("\n--- STEP 2: Enrichment SKIPPED (--skip-enrich) ---")
    else:
        print("\n--- STEP 2: Enriching Organizations via Gemini ---")
        total_tokens = enrich()

    # Step 3: Score
    print("\n--- STEP 3: Scoring Contacts ---")
    score()

    # Step 4: Validation / Anomaly Detection
    print("\n--- STEP 4: Validation & Anomaly Flags ---")
    validate()

    # Step 5: Export CSV
    print("\n--- STEP 5: Exporting CSV ---")
    csv_path = export_csv()

    print("\n" + "=" * 60)
    print(f"  Pipeline complete. Total tokens used: {total_tokens}")
    print(f"  API cost: $0.00 (Free tier)")
    print(f"  Output CSV: {csv_path}")
    print("=" * 60)


if __name__ == "__main__":
    main()

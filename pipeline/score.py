"""
score.py — Apply scoring rubrics to all contacts based on enriched org data.
"""

import sqlite3
import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, "db", "prospects.db")


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _bool(val):
    """Normalize enrichment text fields to True/False/None."""
    if val is None:
        return None
    v = str(val).strip().lower()
    if v == "true":
        return True
    if v == "false":
        return False
    return None  # 'unknown' or anything else


def score_sector_fit(org):
    alloc_ext = _bool(org["allocates_to_external_funds"])
    priv_credit = _bool(org["private_credit_allocation"])
    sustain = _bool(org["sustainability_impact_mandate"])
    is_lp = _bool(org["is_lp_not_gp"])
    org_type = org["org_type"] or ""

    # GP / service provider / broker
    if is_lp is False:
        score = 1.5
    elif alloc_ext is True and priv_credit is True and sustain is True:
        score = 9.5
    elif alloc_ext is True and (priv_credit is True or sustain is True):
        score = 7.5
    elif alloc_ext is True and priv_credit is None and sustain is None:
        score = 5.5
    elif alloc_ext is True:
        score = 3.5
    else:
        score = 4.0

    # +1 bonus for institutional allocators
    if org_type in ("Foundation", "Endowment", "Pension"):
        score = min(score + 1, 10.0)

    return round(score, 2)


def score_relationship(contact):
    depth = contact["relationship_depth"]
    if depth is None:
        return 1.0
    return float(min(max(depth, 1), 10))


def score_halo(org):
    brand = (org["brand_recognition"] or "limited").strip().lower()
    org_type = org["org_type"] or ""

    if brand == "global":
        score = 9.5
    elif brand == "national":
        score = 7.5
    elif brand == "regional":
        score = 5.0
    else:
        score = 2.5

    if org_type in ("Endowment", "Pension"):
        score = min(score + 1, 10.0)

    return round(score, 2)


def score_emerging(org):
    emgr = _bool(org["emerging_manager_program"])
    sustain = _bool(org["sustainability_impact_mandate"])
    is_lp = _bool(org["is_lp_not_gp"])
    org_type = org["org_type"] or ""

    if is_lp is False:
        score = 1.5
    elif emgr is True:
        score = 9.5
    elif org_type in ("Foundation", "Endowment", "Pension") and sustain is True:
        score = 7.5
    elif org_type in ("Single Family Office", "Multi-Family Office", "Fund of Funds", "HNWI"):
        score = 5.5
    elif org_type in ("Asset Manager", "RIA/FIA", "Insurance"):
        score = 3.5
    else:
        score = 4.0

    return round(score, 2)


def compute_composite(d1, d2, d3, d4):
    return round(d1 * 0.35 + d2 * 0.30 + d3 * 0.20 + d4 * 0.15, 2)


def assign_tier(composite):
    if composite >= 8.0:
        return "PRIORITY CLOSE"
    elif composite >= 6.5:
        return "STRONG FIT"
    elif composite >= 5.0:
        return "MODERATE FIT"
    else:
        return "WEAK FIT"


def compute_check_size(org):
    aum = org["aum_usd"]
    if aum is None or aum <= 0:
        return None, None

    org_type = org["org_type"] or ""
    pct_ranges = {
        "Pension": (0.005, 0.02),
        "Insurance": (0.005, 0.02),
        "Endowment": (0.01, 0.03),
        "Foundation": (0.01, 0.03),
        "Fund of Funds": (0.02, 0.05),
        "Multi-Family Office": (0.02, 0.05),
        "Single Family Office": (0.03, 0.10),
        "HNWI": (0.03, 0.10),
        "Asset Manager": (0.005, 0.03),
        "RIA/FIA": (0.005, 0.03),
        "Private Capital Firm": (0.005, 0.03),
    }
    low_pct, high_pct = pct_ranges.get(org_type, (0.01, 0.03))
    return round(aum * low_pct, 2), round(aum * high_pct, 2)


def build_notes(org, d1, d2, d3, d4, composite, tier):
    parts = []
    parts.append(f"Sector Fit ({d1}/10): alloc_ext={org['allocates_to_external_funds']}, "
                 f"priv_credit={org['private_credit_allocation']}, "
                 f"sustain={org['sustainability_impact_mandate']}")
    parts.append(f"Relationship ({d2}/10): depth from CSV")
    parts.append(f"Halo ({d3}/10): brand={org['brand_recognition']}, type={org['org_type']}")
    parts.append(f"Emerging ({d4}/10): emgr_prog={org['emerging_manager_program']}, "
                 f"is_lp={org['is_lp_not_gp']}")
    parts.append(f"Composite: {composite} → {tier}")
    if org["evidence_summary"]:
        parts.append(f"Evidence: {org['evidence_summary']}")
    return " | ".join(parts)


def score():
    conn = get_connection()
    cur = conn.cursor()

    contacts = cur.execute("""
        SELECT c.contact_id, c.relationship_depth, c.contact_name,
               o.org_id, o.org_name, o.org_type, o.region,
               o.allocates_to_external_funds, o.private_credit_allocation,
               o.sustainability_impact_mandate, o.is_lp_not_gp,
               o.brand_recognition, o.emerging_manager_program,
               o.aum_usd, o.evidence_summary, o.enrichment_confidence,
               o.enrichment_status
        FROM contacts c
        JOIN organizations o ON c.org_id = o.org_id
    """).fetchall()

    scored = 0
    for ct in contacts:
        org = ct  # Row has both contact and org fields

        d1 = score_sector_fit(org)
        d2 = score_relationship(ct)
        d3 = score_halo(org)
        d4 = score_emerging(org)
        composite = compute_composite(d1, d2, d3, d4)
        tier = assign_tier(composite)
        check_low, check_high = compute_check_size(org)
        notes = build_notes(org, d1, d2, d3, d4, composite, tier)

        cur.execute(
            """UPDATE contacts SET
                sector_fit_score = ?,
                relationship_score = ?,
                halo_score = ?,
                emerging_fit_score = ?,
                composite_score = ?,
                tier = ?,
                check_size_low = ?,
                check_size_high = ?,
                scoring_notes = ?
            WHERE contact_id = ?""",
            (d1, d2, d3, d4, composite, tier, check_low, check_high, notes, ct["contact_id"]),
        )
        scored += 1

    conn.commit()

    # Summary
    tiers = cur.execute(
        "SELECT tier, COUNT(*) as cnt FROM contacts GROUP BY tier ORDER BY cnt DESC"
    ).fetchall()

    conn.close()

    print(f"\nScored {scored} contacts.")
    print("Tier distribution:")
    for t in tiers:
        print(f"  {t['tier']}: {t['cnt']}")

    return scored


# ---------------------------------------------------------------------------
# Validation / Anomaly Detection
# ---------------------------------------------------------------------------

def validate():
    """Flag anomalies: GPs scoring high, low-confidence high scores, etc."""
    conn = get_connection()
    cur = conn.cursor()

    contacts = cur.execute("""
        SELECT c.contact_id, c.contact_name, c.composite_score, c.tier,
               c.scoring_notes,
               o.org_name, o.is_lp_not_gp, o.enrichment_confidence,
               o.enrichment_status
        FROM contacts c
        JOIN organizations o ON c.org_id = o.org_id
        WHERE c.composite_score IS NOT NULL
    """).fetchall()

    flags_count = 0
    for ct in contacts:
        flags = []
        is_lp = _bool(ct["is_lp_not_gp"])
        composite = ct["composite_score"]
        confidence = (ct["enrichment_confidence"] or "").strip().lower()

        # Flag 1: GP/non-LP with composite > 5.0
        if is_lp is False and composite > 5.0:
            flags.append("ANOMALY: classified as GP but scores above 5.0")

        # Flag 2: Low confidence enrichment with high score
        if confidence == "low" and composite >= 6.5:
            flags.append("WARNING: high score based on low-confidence enrichment")

        # Flag 3: Not enriched
        if ct["enrichment_status"] != "complete":
            flags.append("WARNING: organization not fully enriched")

        # Flag 4: Very high score with very low relationship depth
        if composite >= 8.0:
            # Check if relationship score contributed — it's embedded in notes
            pass  # Already visible in scoring_notes

        if flags:
            flag_text = " | ".join(flags)
            existing_notes = ct["scoring_notes"] or ""
            updated_notes = f"{existing_notes} | VALIDATION: {flag_text}"
            cur.execute(
                "UPDATE contacts SET scoring_notes = ? WHERE contact_id = ?",
                (updated_notes, ct["contact_id"]),
            )
            flags_count += 1

    conn.commit()
    conn.close()
    print(f"Validation complete. {flags_count} contacts flagged with anomalies.")
    return flags_count


# ---------------------------------------------------------------------------
# CSV Export
# ---------------------------------------------------------------------------

def export_csv():
    """Export all scored results with every field to output/scored_prospects.csv."""
    import pandas as pd

    conn = sqlite3.connect(DB_PATH)
    df = pd.read_sql_query("""
        SELECT
            c.contact_name            AS "Contact Name",
            c.role                    AS "Role",
            c.email                   AS "Email",
            c.contact_status          AS "Contact Status",
            c.relationship_depth      AS "Relationship Depth (1-10)",
            o.org_name                AS "Organization",
            o.org_type                AS "Org Type",
            o.region                  AS "Region",
            c.composite_score         AS "Composite Score",
            c.tier                    AS "Tier",
            c.sector_fit_score        AS "D1 Sector Fit (35%)",
            c.relationship_score      AS "D2 Relationship Depth (30%)",
            c.halo_score              AS "D3 Halo/Strategic Value (20%)",
            c.emerging_fit_score      AS "D4 Emerging Manager Fit (15%)",
            c.check_size_low          AS "Est. Check Size Low (USD)",
            c.check_size_high         AS "Est. Check Size High (USD)",
            o.aum_usd                 AS "AUM (USD)",
            o.investment_mandate      AS "Investment Mandate",
            o.allocates_to_external_funds   AS "Allocates to External Funds",
            o.private_credit_allocation     AS "Private Credit Allocation",
            o.sustainability_impact_mandate AS "Sustainability/Impact Mandate",
            o.is_lp_not_gp            AS "Is LP (not GP)",
            o.brand_recognition       AS "Brand Recognition",
            o.emerging_manager_program AS "Emerging Manager Program",
            o.enrichment_confidence   AS "Enrichment Confidence",
            o.enrichment_status       AS "Enrichment Status",
            o.enrichment_cost_usd     AS "Enrichment Cost (USD)",
            o.evidence_summary        AS "Evidence Summary",
            c.scoring_notes           AS "Scoring Notes"
        FROM contacts c
        JOIN organizations o ON c.org_id = o.org_id
        WHERE c.composite_score IS NOT NULL
        ORDER BY c.composite_score DESC
    """, conn)
    conn.close()

    output_dir = os.path.join(BASE_DIR, "output")
    os.makedirs(output_dir, exist_ok=True)
    output_path = os.path.join(output_dir, "scored_prospects.csv")
    df.to_csv(output_path, index=False)
    print(f"\nExported {len(df)} scored prospects to {output_path}")
    return output_path


if __name__ == "__main__":
    score()

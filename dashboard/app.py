"""
app.py — Streamlit dashboard for PaceZero LP Pipeline.
"""

import sqlite3
import os
import pandas as pd
import streamlit as st

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, "db", "prospects.db")


@st.cache_data(ttl=30)
def load_data():
    conn = sqlite3.connect(DB_PATH)
    df = pd.read_sql_query("""
        SELECT
            c.contact_name   AS "Contact Name",
            o.org_name        AS "Organization",
            o.org_type        AS "Org Type",
            c.tier            AS "Tier",
            c.composite_score AS "Composite",
            c.sector_fit_score    AS "D1 Sector",
            c.relationship_score  AS "D2 Relationship",
            c.halo_score          AS "D3 Halo",
            c.emerging_fit_score  AS "D4 Emerging",
            c.check_size_low  AS "Check Low",
            c.check_size_high AS "Check High",
            c.contact_status  AS "Contact Status",
            o.region          AS "Region",
            c.role            AS "Role",
            c.email           AS "Email",
            c.relationship_depth AS "Rel Depth",
            o.aum_usd            AS "AUM (USD)",
            o.investment_mandate  AS "Investment Mandate",
            o.allocates_to_external_funds AS "Alloc External",
            o.private_credit_allocation   AS "Priv Credit",
            o.sustainability_impact_mandate AS "Sustainability",
            o.is_lp_not_gp       AS "Is LP",
            o.brand_recognition  AS "Brand",
            o.emerging_manager_program AS "Emgr Program",
            o.evidence_summary   AS "Evidence",
            o.enrichment_confidence AS "Confidence",
            c.scoring_notes      AS "Scoring Notes"
        FROM contacts c
        JOIN organizations o ON c.org_id = o.org_id
        WHERE c.composite_score IS NOT NULL
        ORDER BY c.composite_score DESC
    """, conn)
    conn.close()
    return df


def load_token_usage():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    total = cur.execute("SELECT COUNT(*) FROM organizations WHERE enrichment_status='complete'").fetchone()[0]
    conn.close()
    return total


def fmt_money(val):
    if val is None or pd.isna(val):
        return "—"
    if val >= 1_000_000_000:
        return f"${val / 1_000_000_000:.1f}B"
    if val >= 1_000_000:
        return f"${val / 1_000_000:.1f}M"
    if val >= 1_000:
        return f"${val / 1_000:.0f}K"
    return f"${val:,.0f}"


TIER_COLORS = {
    "PRIORITY CLOSE": "#22c55e",
    "STRONG FIT": "#3b82f6",
    "MODERATE FIT": "#eab308",
    "WEAK FIT": "#ef4444",
}


def tier_badge(tier):
    color = TIER_COLORS.get(tier, "#6b7280")
    return f'<span style="background:{color};color:white;padding:2px 8px;border-radius:4px;font-size:0.85em;font-weight:600">{tier}</span>'


def main():
    st.set_page_config(page_title="PaceZero LP Pipeline", layout="wide")

    if not os.path.exists(DB_PATH):
        st.error("Database not found. Run the pipeline first: `python pipeline/run.py`")
        return

    df = load_data()
    if df.empty:
        st.warning("No scored contacts found. Run the pipeline first.")
        return

    enriched_count = load_token_usage()

    # --- HEADER ---
    st.markdown("# PaceZero LP Pipeline")
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Total Prospects", len(df))
    col2.metric("Organizations Enriched", enriched_count)
    col3.metric("API Cost", "$0.00 (Free tier)")
    col4.metric("Priority Close", len(df[df["Tier"] == "PRIORITY CLOSE"]))

    st.divider()

    # --- SIDEBAR FILTERS ---
    st.sidebar.header("Filters")

    tiers = sorted(df["Tier"].dropna().unique().tolist())
    sel_tiers = st.sidebar.multiselect("Tier", tiers, default=tiers)

    org_types = sorted(df["Org Type"].dropna().unique().tolist())
    sel_org_types = st.sidebar.multiselect("Org Type", org_types, default=org_types)

    regions = sorted(df["Region"].dropna().unique().tolist())
    sel_regions = st.sidebar.multiselect("Region", regions, default=regions)

    min_composite = st.sidebar.slider("Min Composite Score", 1.0, 10.0, 1.0, 0.5)

    # Apply filters
    mask = (
        df["Tier"].isin(sel_tiers)
        & df["Org Type"].isin(sel_org_types)
        & df["Region"].isin(sel_regions)
        & (df["Composite"] >= min_composite)
    )
    filtered = df[mask].copy()

    st.markdown(f"**Showing {len(filtered)} of {len(df)} contacts**")

    # --- MAIN TABLE ---
    display_cols = [
        "Contact Name", "Organization", "Org Type", "Tier", "Composite",
        "D1 Sector", "D2 Relationship", "D3 Halo", "D4 Emerging",
        "Est. Check Size", "Contact Status", "Region",
    ]

    # Build check size display column
    filtered["Est. Check Size"] = filtered.apply(
        lambda r: f"{fmt_money(r['Check Low'])} – {fmt_money(r['Check High'])}"
        if pd.notna(r["Check Low"]) else "—",
        axis=1,
    )

    # Color-code tiers
    def color_tier(val):
        color = TIER_COLORS.get(val, "#6b7280")
        return f"background-color: {color}; color: white; font-weight: 600; border-radius: 4px"

    styled = (
        filtered[display_cols]
        .style
        .applymap(color_tier, subset=["Tier"])
        .format({
            "Composite": "{:.2f}",
            "D1 Sector": "{:.1f}",
            "D2 Relationship": "{:.1f}",
            "D3 Halo": "{:.1f}",
            "D4 Emerging": "{:.1f}",
        })
    )

    st.dataframe(
        filtered[display_cols],
        use_container_width=True,
        hide_index=True,
        column_config={
            "Composite": st.column_config.NumberColumn(format="%.2f"),
            "D1 Sector": st.column_config.NumberColumn(format="%.1f"),
            "D2 Relationship": st.column_config.NumberColumn(format="%.1f"),
            "D3 Halo": st.column_config.NumberColumn(format="%.1f"),
            "D4 Emerging": st.column_config.NumberColumn(format="%.1f"),
            "Tier": st.column_config.TextColumn(),
        },
    )

    # --- DETAIL PANEL ---
    st.divider()
    st.subheader("Prospect Detail")

    contact_names = filtered["Contact Name"].tolist()
    if contact_names:
        selected = st.selectbox("Select a contact", contact_names)
        row = filtered[filtered["Contact Name"] == selected].iloc[0]

        col_a, col_b = st.columns(2)

        with col_a:
            st.markdown(f"**{row['Contact Name']}** — {row['Role']}")
            st.markdown(f"**Organization:** {row['Organization']} ({row['Org Type']})")
            st.markdown(f"**Region:** {row['Region']} | **Status:** {row['Contact Status']}")
            if row["Email"]:
                st.markdown(f"**Email:** {row['Email']}")
            st.markdown(f"**Tier:** {tier_badge(row['Tier'])}", unsafe_allow_html=True)
            st.markdown(f"**Composite Score:** {row['Composite']:.2f}")

            if pd.notna(row["AUM (USD)"]) and row["AUM (USD)"] > 0:
                st.markdown(f"**AUM:** {fmt_money(row['AUM (USD)'])}")
            if pd.notna(row["Check Low"]):
                st.markdown(f"**Est. Check Size:** {fmt_money(row['Check Low'])} – {fmt_money(row['Check High'])}")

        with col_b:
            st.markdown("**Score Breakdown:**")
            st.markdown(f"- **D1 Sector & Mandate Fit:** {row['D1 Sector']:.1f}/10")
            st.markdown(f"- **D2 Relationship Depth:** {row['D2 Relationship']:.1f}/10")
            st.markdown(f"- **D3 Halo & Strategic Value:** {row['D3 Halo']:.1f}/10")
            st.markdown(f"- **D4 Emerging Manager Fit:** {row['D4 Emerging']:.1f}/10")
            st.markdown(f"**Confidence:** {row['Confidence']}")

        if row["Evidence"]:
            st.markdown("**Evidence Summary:**")
            st.info(row["Evidence"])

        if row["Investment Mandate"]:
            st.markdown(f"**Investment Mandate:** {row['Investment Mandate']}")

        with st.expander("Enrichment Details"):
            st.markdown(f"- Allocates to External Funds: **{row['Alloc External']}**")
            st.markdown(f"- Private Credit Allocation: **{row['Priv Credit']}**")
            st.markdown(f"- Sustainability/Impact Mandate: **{row['Sustainability']}**")
            st.markdown(f"- Is LP (not GP): **{row['Is LP']}**")
            st.markdown(f"- Brand Recognition: **{row['Brand']}**")
            st.markdown(f"- Emerging Manager Program: **{row['Emgr Program']}**")

    # --- COST PANEL ---
    st.divider()
    st.markdown("**API Cost: $0.00 (Free tier) | Organizations enriched: {}**".format(enriched_count))


if __name__ == "__main__":
    main()

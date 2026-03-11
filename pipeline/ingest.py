"""
ingest.py — Read challenge_contacts.csv, deduplicate orgs, and create SQLite DB.
"""

import csv
import sqlite3
import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSV_PATH = os.path.join(BASE_DIR, "data", "challenge_contacts.csv")
DB_PATH = os.path.join(BASE_DIR, "db", "prospects.db")


def get_connection():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def create_tables(conn):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS organizations (
            org_id INTEGER PRIMARY KEY AUTOINCREMENT,
            org_name TEXT UNIQUE NOT NULL,
            org_type TEXT,
            region TEXT,
            enrichment_status TEXT DEFAULT 'pending',
            aum_usd REAL,
            investment_mandate TEXT,
            allocates_to_external_funds TEXT,
            private_credit_allocation TEXT,
            sustainability_impact_mandate TEXT,
            is_lp_not_gp TEXT,
            brand_recognition TEXT,
            emerging_manager_program TEXT,
            evidence_summary TEXT,
            enrichment_confidence TEXT,
            enrichment_cost_usd REAL DEFAULT 0.0
        );

        CREATE TABLE IF NOT EXISTS contacts (
            contact_id INTEGER PRIMARY KEY AUTOINCREMENT,
            org_id INTEGER REFERENCES organizations(org_id),
            contact_name TEXT NOT NULL,
            role TEXT,
            email TEXT,
            contact_status TEXT,
            relationship_depth INTEGER,
            sector_fit_score REAL,
            relationship_score REAL,
            halo_score REAL,
            emerging_fit_score REAL,
            composite_score REAL,
            tier TEXT,
            check_size_low REAL,
            check_size_high REAL,
            scoring_notes TEXT
        );
    """)


def ingest():
    conn = get_connection()
    create_tables(conn)
    cur = conn.cursor()

    with open(CSV_PATH, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        rows = [row for row in reader]

    # Filter out rows with empty Contact Name or Organization
    rows = [r for r in rows if r.get("Contact Name", "").strip() and r.get("Organization", "").strip()]

    # Deduplicate organizations — insert each org once
    seen_orgs = {}
    for row in rows:
        org_name = row["Organization"].strip()
        if org_name not in seen_orgs:
            seen_orgs[org_name] = {
                "org_type": row.get("Org Type", "").strip(),
                "region": row.get("Region", "").strip(),
            }

    for org_name, info in seen_orgs.items():
        cur.execute(
            """INSERT OR IGNORE INTO organizations (org_name, org_type, region)
               VALUES (?, ?, ?)""",
            (org_name, info["org_type"], info["region"]),
        )
    conn.commit()

    # Build org_name → org_id map
    cur.execute("SELECT org_id, org_name FROM organizations")
    org_map = {name: oid for oid, name in cur.fetchall()}

    # Clear existing contacts to prevent duplicates on re-run
    cur.execute("DELETE FROM contacts")

    # Insert contacts
    for row in rows:
        org_name = row["Organization"].strip()
        org_id = org_map.get(org_name)
        depth = row.get("Relationship Depth", "0").strip()
        depth = int(depth) if depth.isdigit() else 1

        cur.execute(
            """INSERT INTO contacts
               (org_id, contact_name, role, email, contact_status, relationship_depth)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                org_id,
                row.get("Contact Name", "").strip(),
                row.get("Role", "").strip(),
                row.get("Email", "").strip(),
                row.get("Contact Status", "").strip(),
                depth,
            ),
        )
    conn.commit()

    total_orgs = cur.execute("SELECT COUNT(*) FROM organizations").fetchone()[0]
    total_contacts = cur.execute("SELECT COUNT(*) FROM contacts").fetchone()[0]
    conn.close()

    print(f"Ingested {total_contacts} contacts across {total_orgs} unique organizations.")
    return total_orgs, total_contacts


if __name__ == "__main__":
    ingest()

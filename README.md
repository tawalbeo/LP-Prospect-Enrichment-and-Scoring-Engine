# PaceZero LP Prospect Enrichment & Scoring Engine

An AI-powered pipeline that enriches and scores LP (Limited Partner) prospects for PaceZero Capital Partners, a sustainability-focused private credit fund.

## Architecture

```
pacezero-lp-engine/
├── README.md
├── WRITEUP.md                  # Design decisions & trade-offs (1-page)
├── requirements.txt
├── .env                        # API key (not committed)
├── data/
│   └── challenge_contacts.csv  # Input contacts
├── pipeline/
│   ├── ingest.py               # CSV → SQLite ingestion
│   ├── enrich.py               # Gemini Flash AI enrichment
│   ├── score.py                # 4-dimension scoring + validation + CSV export
│   └── run.py                  # Pipeline orchestrator
├── db/
│   └── prospects.db            # Auto-created SQLite database
├── output/
│   └── scored_prospects.csv    # Scored results output
└── dashboard/
    └── app.py                  # Streamlit dashboard
```

## Stack

| Component | Technology |
|-----------|-----------|
| Language | Python 3.11+ |
| Database | SQLite (stdlib) |
| AI Enrichment | Google Gemini 2.0 Flash (free tier) |
| Dashboard | Streamlit |
| Config | python-dotenv |

**Total cost: $0.00** — runs entirely on free-tier APIs.

## Quick Start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Set your Gemini API key in .env
echo "GOOGLE_API_KEY=your_key_here" > .env

# 3. Run the full pipeline (ingest → enrich → score → validate → export CSV)
python pipeline/run.py

# 4. Launch the dashboard
streamlit run dashboard/app.py
```

### Skip enrichment (re-score only, no API calls)
```bash
python pipeline/run.py --skip-enrich
```

## Pipeline Steps

### Step 1 — Ingest (`ingest.py`)
- Reads `data/challenge_contacts.csv`
- Deduplicates organizations (multiple contacts share one enrichment call)
- Creates SQLite tables: `organizations` and `contacts`

### Step 2 — Enrich (`enrich.py`)
- Calls Gemini 2.0 Flash for each unique organization
- Extracts: AUM, investment mandate, external fund allocation, private credit allocation, sustainability mandate, LP/GP classification, brand recognition, emerging manager program
- Resumable: skips already-enriched orgs on re-run
- Exponential backoff retry logic for rate limits
- 2-second delay between calls (free tier rate limit)

### Step 3 — Score (`score.py`)
Applies a 4-dimension weighted scoring rubric:

| Dimension | Weight | Measures |
|-----------|--------|----------|
| D1 Sector & Mandate Fit | 35% | External allocation × private credit × sustainability |
| D2 Relationship Depth | 30% | Direct from CSV (1-10) |
| D3 Halo & Strategic Value | 20% | Brand recognition + institutional type bonus |
| D4 Emerging Manager Fit | 15% | Emerging manager program, org type, LP status |

**Tiers:**
- **PRIORITY CLOSE** (≥ 8.0) — Top prospects for immediate outreach
- **STRONG FIT** (≥ 6.5) — High-value targets
- **MODERATE FIT** (≥ 5.0) — Worth pursuing with tailored approach
- **WEAK FIT** (< 5.0) — Low priority or non-LP

**Check Size Estimation:** Based on AUM × org-type allocation percentages.

### Step 4 — Validate (`score.py → validate()`)
Flags anomalies in scored data:
- GPs/non-LPs scoring above 5.0
- High scores built on low-confidence enrichment data
- Organizations that were not fully enriched

### Step 5 — Export CSV
Outputs `output/scored_prospects.csv` with all 99 contacts, their scores, tiers, check sizes, enrichment data, and validation flags.

## Dashboard

Interactive Streamlit dashboard with:
- Tier / Org Type / Region filters
- Sortable score table with color-coded tiers
- Prospect detail panel with evidence and score breakdown
- Cost tracking panel

## Output

The pipeline produces:
1. **SQLite database** (`db/prospects.db`) — full enrichment and scoring data
2. **CSV file** (`output/scored_prospects.csv`) — scored results for analysis
3. **Streamlit dashboard** — interactive visualization at `localhost:8501`

## Submission Contents

| File | Description |
|------|------------|
| `pipeline/` | Source code — ingest, enrich, score, orchestrator |
| `dashboard/app.py` | Streamlit visualization layer |
| `output/scored_prospects.csv` | Sample output — scored & tiered prospects |
| `WRITEUP.md` | Brief write-up — design decisions & trade-offs |
| `README.md` | This file — setup & run instructions |

## Input CSV Format

| Field | Description |
|-------|-------------|
| Contact Name | Full name |
| Organization | Company/fund name |
| Org Type | SFO, MFO, FoF, Foundation, Endowment, Pension, etc. |
| Role | Job title |
| Email | Contact email (optional) |
| Region | Geographic region |
| Contact Status | New Contact, Previously Contacted, Existing Contact |
| Relationship Depth | 1-10 scale |

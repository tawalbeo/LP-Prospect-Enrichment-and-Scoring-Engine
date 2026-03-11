"""
enrich.py — Use Gemini Flash API with Google Search grounding to enrich organizations.
"""

import json
import os
import re
import sqlite3
import time

from dotenv import load_dotenv
from google import genai
from google.genai import types  # noqa: F401 — kept for future grounding use

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(BASE_DIR, ".env"))

DB_PATH = os.path.join(BASE_DIR, "db", "prospects.db")


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def build_prompt(org_name, org_type, region):
    return f"""You are a research analyst for a sustainability-focused private credit fund. Research this organization and return ONLY a valid JSON object with no markdown, no explanation, no code fences.

Organization: {org_name}
Org Type: {org_type}
Region: {region}

Return exactly this structure:
{{
  "aum_usd": <number in USD or null>,
  "investment_mandate": "<2 sentence description of investment focus>",
  "allocates_to_external_funds": "<true/false/unknown>",
  "private_credit_allocation": "<true/false/unknown>",
  "sustainability_impact_mandate": "<true/false/unknown>",
  "is_lp_not_gp": "<true/false/unknown>",
  "brand_recognition": "<global/national/regional/limited>",
  "emerging_manager_program": "<true/false/unknown>",
  "evidence_summary": "<2-3 sentences of key findings about their investment activity>",
  "confidence": "<high/medium/low>"
}}

Rules:
- For Foundation, Endowment, Pension: focus on investment office and external manager allocations, not charitable mission
- If the org originates loans, brokers deals, or is a GP/service provider: set is_lp_not_gp to false
- If insufficient info found: return best estimate with confidence set to low"""


def parse_response(text):
    """Strip markdown fences and parse JSON."""
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    cleaned = cleaned.strip()
    return json.loads(cleaned)


def enrich():
    conn = get_connection()
    cur = conn.cursor()

    pending = cur.execute(
        "SELECT org_id, org_name, org_type, region FROM organizations WHERE enrichment_status = 'pending'"
    ).fetchall()

    if not pending:
        print("No pending organizations to enrich.")
        conn.close()
        return 0

    total = len(pending)
    print(f"Found {total} organizations to enrich.\n")

    api_key = os.environ.get("GOOGLE_API_KEY", "")
    if not api_key:
        print("ERROR: GOOGLE_API_KEY not set in .env")
        conn.close()
        return 0

    client = genai.Client(api_key=api_key)

    total_tokens = 0

    for idx, org in enumerate(pending, 1):
        org_id = org["org_id"]
        org_name = org["org_name"]
        org_type = org["org_type"]
        region = org["region"]

        print(f"Enriching org {idx} of {total}: {org_name}")

        prompt = build_prompt(org_name, org_type, region)

        try:
            # Retry with exponential backoff for rate limits
            response = None
            for attempt in range(5):
                try:
                    response = client.models.generate_content(
                        model="gemini-2.0-flash",
                        contents=prompt,
                        config=types.GenerateContentConfig(
                            temperature=0.2,
                        ),
                    )
                    break
                except Exception as retry_err:
                    if "429" in str(retry_err) and attempt < 4:
                        wait = (attempt + 1) * 15
                        print(f"  Rate limited, waiting {wait}s...")
                        time.sleep(wait)
                    else:
                        raise

            text = response.text or ""

            # Track tokens
            usage = getattr(response, "usage_metadata", None)
            if usage:
                prompt_tokens = getattr(usage, "prompt_token_count", 0) or 0
                completion_tokens = getattr(usage, "candidates_token_count", 0) or 0
                total_tokens += prompt_tokens + completion_tokens

            data = parse_response(text)

            cur.execute(
                """UPDATE organizations SET
                    aum_usd = ?,
                    investment_mandate = ?,
                    allocates_to_external_funds = ?,
                    private_credit_allocation = ?,
                    sustainability_impact_mandate = ?,
                    is_lp_not_gp = ?,
                    brand_recognition = ?,
                    emerging_manager_program = ?,
                    evidence_summary = ?,
                    enrichment_confidence = ?,
                    enrichment_status = 'complete',
                    enrichment_cost_usd = 0.0
                WHERE org_id = ?""",
                (
                    data.get("aum_usd"),
                    data.get("investment_mandate", ""),
                    data.get("allocates_to_external_funds", "unknown"),
                    data.get("private_credit_allocation", "unknown"),
                    data.get("sustainability_impact_mandate", "unknown"),
                    data.get("is_lp_not_gp", "unknown"),
                    data.get("brand_recognition", "limited"),
                    data.get("emerging_manager_program", "unknown"),
                    data.get("evidence_summary", ""),
                    data.get("confidence", "low"),
                    org_id,
                ),
            )
            conn.commit()

        except json.JSONDecodeError as e:
            print(f"  JSON parse error for {org_name}: {e}")
            print(f"  Raw response: {text[:500]}")
            cur.execute(
                "UPDATE organizations SET enrichment_status = 'error' WHERE org_id = ?",
                (org_id,),
            )
            conn.commit()

        except Exception as e:
            print(f"  API error for {org_name}: {e}")
            cur.execute(
                "UPDATE organizations SET enrichment_status = 'error' WHERE org_id = ?",
                (org_id,),
            )
            conn.commit()

        # Rate limit: 2 second delay between calls
        if idx < total:
            time.sleep(2)

    conn.close()
    print(f"\nEnrichment complete. Total tokens used: {total_tokens}")
    return total_tokens


if __name__ == "__main__":
    enrich()

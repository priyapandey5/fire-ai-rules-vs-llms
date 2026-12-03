import json
import re
from pathlib import Path
import pandas as pd
from project_b.fetch_data import fetch_nyc_311_2023


def profile_raw_2023(df: pd.DataFrame) -> dict:
    """Profiles raw 2023 NYC 311 dataset to uncover pre-existing real-world quality issues."""
    created = pd.to_datetime(df["created_date"], errors="coerce")
    closed = pd.to_datetime(df["closed_date"], errors="coerce")

    # 1. Closed date earlier than created date
    bad_dates_mask = created.notna() & closed.notna() & (closed < created)
    bad_dates_examples = (
        df.loc[bad_dates_mask, ["unique_key", "agency", "created_date", "closed_date"]]
        .head(3)
        .to_dict("records")
    )

    # 2. Unspecified or missing Borough despite valid 5-digit NYC ZIP
    valid_zip = df["incident_zip"].astype(str).str.match(r"^\d{5}$", na=False)
    unspec_borough_mask = valid_zip & (df["borough"].isna() | df["borough"].isin(["Unspecified", ""]))
    unspec_examples = (
        df.loc[unspec_borough_mask, ["unique_key", "incident_zip", "borough", "complaint_type"]]
        .head(3)
        .to_dict("records")
    )

    # 3. Missing Descriptor or Resolution Description on Closed tickets
    missing_desc_count = int(df["descriptor"].isna().sum())
    closed_no_res_mask = (df["status"] == "Closed") & (
        df["resolution_description"].isna() | (df["resolution_description"].str.strip() == "")
    )
    closed_no_res_count = int(closed_no_res_mask.sum())

    # 4. Missing or out-of-bounds NYC coordinates
    missing_geo_count = int((df["latitude"].isna() | df["longitude"].isna()).sum())
    out_of_box_mask = df["latitude"].notna() & df["longitude"].notna() & (
        ~df["latitude"].between(40.45, 40.95) | ~df["longitude"].between(-74.30, -73.65)
    )

    # 5. Potential PII (phone numbers or emails) already present in free text
    phone_re = re.compile(r"\b(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}\b")
    email_re = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
    res_text = df["resolution_description"].fillna("")
    pii_mask = res_text.str.contains(phone_re) | res_text.str.contains(email_re)
    pii_examples = (
        df.loc[pii_mask, ["unique_key", "complaint_type", "resolution_description"]]
        .head(2)
        .to_dict("records")
    )

    profile = {
        "total_rows_profiled": int(len(df)),
        "real_issues_found": {
            "closed_earlier_than_created": {
                "count": int(bad_dates_mask.sum()),
                "pct": round(float(bad_dates_mask.mean() * 100), 3),
                "examples": bad_dates_examples,
            },
            "unspecified_borough_with_valid_zip": {
                "count": int(unspec_borough_mask.sum()),
                "pct": round(float(unspec_borough_mask.mean() * 100), 3),
                "examples": unspec_examples,
            },
            "missing_descriptor": {
                "count": missing_desc_count,
                "pct": round(missing_desc_count / len(df) * 100, 3),
            },
            "closed_status_without_resolution_text": {
                "count": closed_no_res_count,
                "pct": round(closed_no_res_count / len(df) * 100, 3),
            },
            "missing_coordinates": {
                "count": missing_geo_count,
                "pct": round(missing_geo_count / len(df) * 100, 3),
            },
            "out_of_nyc_bounding_box_coordinates": {
                "count": int(out_of_box_mask.sum()),
                "pct": round(float(out_of_box_mask.mean() * 100), 3),
            },
            "phone_or_email_in_resolution_description": {
                "count": int(pii_mask.sum()),
                "pct": round(float(pii_mask.mean() * 100), 3),
                "examples": pii_examples,
            },
        },
    }

    Path("project_b/raw_profile_2023.json").write_text(json.dumps(profile, indent=2), encoding="utf-8")
    return profile


if __name__ == "__main__":
    df_raw = fetch_nyc_311_2023()
    prof = profile_raw_2023(df_raw)
    print(json.dumps(prof, indent=2))
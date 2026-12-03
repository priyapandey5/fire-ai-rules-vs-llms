import re
import pandas as pd

EXPECTED_COLUMNS = {
    "unique_key",
    "created_date",
    "closed_date",
    "agency",
    "agency_name",
    "complaint_type",
    "descriptor",
    "incident_zip",
    "borough",
    "status",
    "resolution_description",
    "latitude",
    "longitude",
}


def _zip_to_borough(zip_str: str) -> str | None:
    """Deterministic NYC USPS ZIP prefix -> Borough mapping."""
    if not isinstance(zip_str, str) or not re.match(r"^\d{5}$", zip_str):
        return None
    z = int(zip_str)
    if 10001 <= z <= 10282:
        return "MANHATTAN"
    if 10301 <= z <= 10314:
        return "STATEN ISLAND"
    if 10451 <= z <= 10475:
        return "BRONX"
    if 11201 <= z <= 11256:
        return "BROOKLYN"
    if (11004 <= z <= 11109) or (11351 <= z <= 11697):
        return "QUEENS"
    return None


def run_rule_detectors(
    df: pd.DataFrame,
    known_pairs: set[tuple[str, str]] | None = None,
) -> dict[str, dict]:
    """
    Detector Family (a): Pure deterministic schema, regex, lookup, and invariant checks.
    Returns dict mapping each of the 12 problem_types to:
      {"flagged_indices": set[int], "batch_alert": bool, "explanation": str}
    """
    n = len(df)
    results = {}

    # a. Renamed or dropped column
    missing_cols = EXPECTED_COLUMNS - set(df.columns)
    results["a_renamed_or_dropped_col"] = {
        "flagged_indices": set(),
        "batch_alert": len(missing_cols) > 0,
        "explanation": f"Missing required columns: {sorted(missing_cols)}" if missing_cols else "Schema valid.",
    }

    # b. Column type change (latitude/longitude non-numeric)
    bad_type_idxs = set()
    batch_type_err = False
    for col in ["latitude", "longitude"]:
        if col in df.columns:
            if not pd.api.types.is_numeric_dtype(df[col]):
                batch_type_err = True
            coerced = pd.to_numeric(df[col], errors="coerce")
            bad = df.index[df[col].notna() & coerced.isna()].tolist()
            bad_type_idxs.update(bad)
    results["b_column_type_change"] = {
        "flagged_indices": bad_type_idxs,
        "batch_alert": batch_type_err or len(bad_type_idxs) > 0,
        "explanation": f"Non-numeric values found in numeric geo columns ({len(bad_type_idxs)} rows).",
    }

    # c. Date format switch (strict ISO-8601 regex check)
    iso_re = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?$")
    bad_fmt_idxs = set()
    if "created_date" in df.columns:
        s = df["created_date"].astype(str)
        bad_fmt_idxs = set(df.index[~s.str.match(iso_re, na=False)].tolist())
    results["c_date_format_switch"] = {
        "flagged_indices": bad_fmt_idxs,
        "batch_alert": len(bad_fmt_idxs) > 0,
        "explanation": f"{len(bad_fmt_idxs)} timestamps deviate from canonical ISO-8601 format.",
    }

    # d. Latitude and longitude swapped (outside NYC bounding box)
    swapped_idxs = set()
    if "latitude" in df.columns and "longitude" in df.columns:
        lat = pd.to_numeric(df["latitude"], errors="coerce")
        lon = pd.to_numeric(df["longitude"], errors="coerce")
        cond = lat.notna() & lon.notna() & ((lat < 0) | (lon > 0) | ~lat.between(40.45, 40.95) | ~lon.between(-74.30, -73.65))
        swapped_idxs = set(df.index[cond].tolist())
    results["d_lat_lon_swapped"] = {
        "flagged_indices": swapped_idxs,
        "batch_alert": len(swapped_idxs) > 0,
        "explanation": f"{len(swapped_idxs)} rows violate NYC bounding box (lat ~40.7, lon ~-73.9).",
    }

    # e. Exact duplicates
    dup_idxs = set()
    if "unique_key" in df.columns:
        dup_idxs = set(df.index[df.duplicated(keep="first")].tolist())
    results["e_exact_duplicates"] = {
        "flagged_indices": dup_idxs,
        "batch_alert": len(dup_idxs) > 0,
        "explanation": f"{len(dup_idxs)} exact duplicate rows detected.",
    }

    # f. Near-duplicates (naive rule: exact same descriptor + borough + incident_zip)
    near_rule_idxs = set()
    subset_cols = [c for c in ["complaint_type", "descriptor", "incident_zip", "borough"] if c in df.columns]
    if len(subset_cols) == 4:
        near_rule_idxs = set(df.index[df.duplicated(subset=subset_cols, keep="first")].tolist())
    results["f_near_duplicates"] = {
        "flagged_indices": near_rule_idxs,
        "batch_alert": len(near_rule_idxs) > 0,
        "explanation": f"{len(near_rule_idxs)} rows share identical category+ZIP+borough (high false-alarm risk).",
    }

    # g. Null spike in one agency (static threshold: agency null rate > 25%)
    null_rule_idxs = set()
    if "agency" in df.columns and "descriptor" in df.columns:
        for ag, grp in df.groupby("agency"):
            if len(grp) >= 5 and grp["descriptor"].isna().mean() > 0.25:
                null_rule_idxs.update(grp.index[grp["descriptor"].isna()].tolist())
    results["g_null_spike_one_agency"] = {
        "flagged_indices": null_rule_idxs,
        "batch_alert": len(null_rule_idxs) > 0,
        "explanation": f"Static >25% null rule flagged {len(null_rule_idxs)} rows.",
    }

    # h. Closed date earlier than created date
    bad_order_idxs = set()
    if "created_date" in df.columns and "closed_date" in df.columns:
        c_dt = pd.to_datetime(df["created_date"], errors="coerce")
        cl_dt = pd.to_datetime(df["closed_date"], errors="coerce")
        cond = c_dt.notna() & cl_dt.notna() & (cl_dt < c_dt)
        bad_order_idxs = set(df.index[cond].tolist())
    results["h_closed_before_created"] = {
        "flagged_indices": bad_order_idxs,
        "batch_alert": len(bad_order_idxs) > 0,
        "explanation": f"{len(bad_order_idxs)} records have closed_date < created_date.",
    }

    # i. ZIP code inconsistent with borough
    zip_mismatch_idxs = set()
    if "incident_zip" in df.columns and "borough" in df.columns:
        for idx, row in df[["incident_zip", "borough"]].iterrows():
            expected_b = _zip_to_borough(str(row["incident_zip"]))
            actual_b = str(row["borough"]).upper()
            if expected_b and actual_b in {"MANHATTAN", "BROOKLYN", "QUEENS", "BRONX", "STATEN ISLAND"}:
                if expected_b != actual_b:
                    zip_mismatch_idxs.add(idx)
    results["i_zip_borough_mismatch"] = {
        "flagged_indices": zip_mismatch_idxs,
        "batch_alert": len(zip_mismatch_idxs) > 0,
        "explanation": f"{len(zip_mismatch_idxs)} rows have ZIP prefix outside reported NYC borough.",
    }

    # j. Complaint Type inconsistent with Descriptor (allowlist lookup)
    pair_mismatch_idxs = set()
    if known_pairs and "complaint_type" in df.columns and "descriptor" in df.columns:
        for idx, row in df[["complaint_type", "descriptor"]].iterrows():
            pair = (str(row["complaint_type"]), str(row["descriptor"]))
            if pair not in known_pairs:
                pair_mismatch_idxs.add(idx)
    results["j_complaint_descriptor_mismatch"] = {
        "flagged_indices": pair_mismatch_idxs,
        "batch_alert": len(pair_mismatch_idxs) > 0,
        "explanation": f"{len(pair_mismatch_idxs)} unseen (complaint_type, descriptor) pairs.",
    }

    # k. Resolution Description contradicting Status (keyword rule)
    contra_idxs = set()
    if "status" in df.columns and "resolution_description" in df.columns:
        for idx, row in df[["status", "resolution_description"]].iterrows():
            st = str(row["status"]).lower()
            res = str(row["resolution_description"]).lower()
            if st == "closed" and ("still open" in res or "pending intake" in res or "awaiting field" in res):
                contra_idxs.add(idx)
            elif st == "open" and ("permanently closed" in res or "resolved on site" in res):
                contra_idxs.add(idx)
    results["k_resolution_contradicts_status"] = {
        "flagged_indices": contra_idxs,
        "batch_alert": len(contra_idxs) > 0,
        "explanation": f"{len(contra_idxs)} keyword contradictions between status and resolution.",
    }

    # l. PII in free-text fields (regex for phone/email — misses standalone names!)
    pii_idxs = set()
    phone_re = re.compile(r"\b(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}\b")
    email_re = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
    if "resolution_description" in df.columns:
        txt = df["resolution_description"].fillna("").astype(str)
        mask = txt.str.contains(phone_re) | txt.str.contains(email_re)
        pii_idxs = set(df.index[mask].tolist())
    results["l_pii_in_free_text"] = {
        "flagged_indices": pii_idxs,
        "batch_alert": len(pii_idxs) > 0,
        "explanation": f"{len(pii_idxs)} rows matched phone/email regex.",
    }

    return results
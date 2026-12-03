import copy
import random
import numpy as np
import pandas as pd

ALL_CORRUPTION_TYPES = [
    "a_renamed_or_dropped_col",
    "b_column_type_change",
    "c_date_format_switch",
    "d_lat_lon_swapped",
    "e_exact_duplicates",
    "f_near_duplicates",
    "g_null_spike_one_agency",
    "h_closed_before_created",
    "i_zip_borough_mismatch",
    "j_complaint_descriptor_mismatch",
    "k_resolution_contradicts_status",
    "l_pii_in_free_text",
]


def prepare_clean_baseline(df: pd.DataFrame, n_rows: int = 1000, seed: int = 42) -> pd.DataFrame:
    """
    Extracts a clean baseline slice from raw 2023 NYC 311 data so false-alarm rates
    and controlled corruption injections can be measured cleanly.
    """
    clean = df.copy()
    clean = clean.dropna(
        subset=[
            "unique_key",
            "created_date",
            "closed_date",
            "agency",
            "complaint_type",
            "descriptor",
            "incident_zip",
            "borough",
            "status",
            "resolution_description",
            "latitude",
            "longitude",
        ]
    )
    clean = clean[clean["borough"].isin(["MANHATTAN", "BROOKLYN", "QUEENS", "BRONX", "STATEN ISLAND"])]
    clean = clean[clean["incident_zip"].astype(str).str.match(r"^\d{5}$")]
    clean = clean[clean["latitude"].between(40.48, 40.92) & clean["longitude"].between(-74.26, -73.68)]

    c_dt = pd.to_datetime(clean["created_date"], errors="coerce")
    cl_dt = pd.to_datetime(clean["closed_date"], errors="coerce")
    clean = clean[c_dt.notna() & cl_dt.notna() & (cl_dt >= c_dt)]
    clean = clean.drop_duplicates(subset=["unique_key"])

    if len(clean) > n_rows:
        clean = clean.sample(n=n_rows, random_state=seed)
    return clean.reset_index(drop=True)


def inject_corruption(
    clean_df: pd.DataFrame,
    problem_type: str,
    rate: float = 0.05,
    seed: int = 42,
) -> tuple[pd.DataFrame, set[int], bool]:
    """
    Injects a single controlled corruption type into `clean_df`.
    Returns:
      - corrupted_df: modified DataFrame
      - target_indices: set of row indices that are corrupted (empty for batch-level schema changes)
      - batch_level_corrupted: True if the whole batch schema/column is corrupted
    """
    rng = random.Random(seed)
    df = clean_df.copy(deep=True)
    n = len(df)
    k = max(1, int(n * rate))
    chosen = sorted(rng.sample(range(n), min(k, n)))

    if problem_type == "a_renamed_or_dropped_col":
        df = df.rename(columns={"incident_zip": "zip_code"})
        return df, set(), True

    elif problem_type == "b_column_type_change":
        df["latitude"] = df["latitude"].astype(str)
        for idx in chosen:
            df.at[idx, "latitude"] = f"{df.at[idx, 'latitude']}_INVALID"
        return df, set(chosen), True

    elif problem_type == "c_date_format_switch":
        # Switch ISO-8601 format partway through the batch to MM/DD/YYYY HH:MM:SS AM/PM
        split_idx = n // 2
        affected = list(range(split_idx, n))
        parsed = pd.to_datetime(df.loc[affected, "created_date"])
        df.loc[affected, "created_date"] = parsed.dt.strftime("%m/%d/%Y %I:%M:%S %p")
        return df, set(affected), False

    elif problem_type == "d_lat_lon_swapped":
        for idx in chosen:
            lat, lon = df.at[idx, "latitude"], df.at[idx, "longitude"]
            df.at[idx, "latitude"] = lon
            df.at[idx, "longitude"] = lat
        return df, set(chosen), False

    elif problem_type == "e_exact_duplicates":
        dup_rows = df.iloc[chosen].copy()
        new_start = len(df)
        df = pd.concat([df, dup_rows], ignore_index=True)
        return df, set(range(new_start, len(df))), False

    elif problem_type == "f_near_duplicates":
        near_rows = df.iloc[chosen].copy().reset_index(drop=True)
        for i in range(len(near_rows)):
            # New unique_key, slightly shifted timestamp (+90s), minor text edit
            near_rows.at[i, "unique_key"] = str(near_rows.at[i, "unique_key"]) + "_ND"
            dt = pd.to_datetime(near_rows.at[i, "created_date"]) + pd.Timedelta(seconds=90)
            near_rows.at[i, "created_date"] = dt.strftime("%Y-%m-%dT%H:%M:%S.000")
            near_rows.at[i, "descriptor"] = str(near_rows.at[i, "descriptor"]) + " (follow-up)"
        new_start = len(df)
        df = pd.concat([df, near_rows], ignore_index=True)
        return df, set(range(new_start, len(df))), False

    elif problem_type == "g_null_spike_one_agency":
        top_agency = df["agency"].value_counts().idxmax()
        agency_idxs = df.index[df["agency"] == top_agency].tolist()
        spike_idxs = agency_idxs[: max(1, int(len(agency_idxs) * 0.65))]
        df.loc[spike_idxs, "descriptor"] = None
        return df, set(spike_idxs), False

    elif problem_type == "h_closed_before_created":
        for idx in chosen:
            c_dt = pd.to_datetime(df.at[idx, "created_date"])
            bad_closed = c_dt - pd.Timedelta(hours=rng.randint(2, 48))
            df.at[idx, "closed_date"] = bad_closed.strftime("%Y-%m-%dT%H:%M:%S.000")
        return df, set(chosen), False

    elif problem_type == "i_zip_borough_mismatch":
        borough_zips = {
            "MANHATTAN": "10001",
            "BROOKLYN": "11201",
            "QUEENS": "11354",
            "BRONX": "10451",
            "STATEN ISLAND": "10301",
        }
        for idx in chosen:
            cur_b = df.at[idx, "borough"]
            other_b = next(b for b in borough_zips if b != cur_b)
            df.at[idx, "incident_zip"] = borough_zips[other_b]
        return df, set(chosen), False

    elif problem_type == "j_complaint_descriptor_mismatch":
        mismatches = [
            ("Noise - Residential", "Pothole in Street"),
            ("Illegal Parking", "Lead Paint Peeling"),
            ("Water System", "Loud Music/Party"),
            ("Rodent", "Broken Traffic Signal"),
        ]
        for i, idx in enumerate(chosen):
            ct, desc = mismatches[i % len(mismatches)]
            df.at[idx, "complaint_type"] = ct
            df.at[idx, "descriptor"] = desc
        return df, set(chosen), False

    elif problem_type == "k_resolution_contradicts_status":
        contradictions = [
            ("Closed", "Request is still open and awaiting field inspection next month."),
            ("Open", "Case permanently closed and resolved on site three days ago."),
            ("Closed", "Pending intake assignment; no work has been started yet."),
        ]
        for i, idx in enumerate(chosen):
            st, res = contradictions[i % len(contradictions)]
            df.at[idx, "status"] = st
            df.at[idx, "resolution_description"] = res
        return df, set(chosen), False

    elif problem_type == "l_pii_in_free_text":
        pii_samples = [
            "Caller Johnathan Miller requested callback at 212-555-0194 regarding gate access.",
            "Resident Priya Sharma (priya.sharma88@example.com) confirmed leak stopped.",
            "Spoke with tenant Carlos Mendez at 917-555-0148; building super notified.",
        ]
        for i, idx in enumerate(chosen):
            orig = str(df.at[idx, "resolution_description"])
            df.at[idx, "resolution_description"] = f"{orig} {pii_samples[i % len(pii_samples)]}"
        return df, set(chosen), False

    raise ValueError(f"Unknown problem_type: {problem_type}")
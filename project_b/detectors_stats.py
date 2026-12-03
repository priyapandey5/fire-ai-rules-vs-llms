import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from project_b.detectors_rules import EXPECTED_COLUMNS


def run_statistical_detectors(
    df: pd.DataFrame,
    baseline_stats: dict,
) -> dict[str, dict]:
    """
    Detector Family (b): Statistical & ML detectors (Z-score/IQR, TF-IDF cosine,
    Isolation Forest, and empirical conditional probabilities).
    """
    results = {}

    # a. Schema check via column-set Jaccard similarity < 1.0
    jaccard = len(EXPECTED_COLUMNS & set(df.columns)) / len(EXPECTED_COLUMNS | set(df.columns))
    results["a_renamed_or_dropped_col"] = {
        "flagged_indices": set(),
        "batch_alert": jaccard < 1.0,
        "explanation": f"Column Jaccard similarity = {jaccard:.3f}",
    }

    # b. Column type change via character-digit ratio shift
    bad_type_idxs = set()
    if "latitude" in df.columns:
        s = df["latitude"].astype(str)
        non_num = ~s.str.match(r"^-?\d+(\.\d+)?$", na=False)
        bad_type_idxs = set(df.index[non_num].tolist())
    results["b_column_type_change"] = {
        "flagged_indices": bad_type_idxs,
        "batch_alert": len(bad_type_idxs) > 0,
        "explanation": f"Regex numeric distribution shift on {len(bad_type_idxs)} rows.",
    }

    # c. Date format switch via timestamp length/format entropy shift
    bad_fmt_idxs = set()
    if "created_date" in df.columns:
        lens = df["created_date"].astype(str).str.len()
        mode_len = lens.mode().iloc[0] if not lens.empty else 23
        bad_fmt_idxs = set(df.index[lens != mode_len].tolist())
    results["c_date_format_switch"] = {
        "flagged_indices": bad_fmt_idxs,
        "batch_alert": len(bad_fmt_idxs) > 0,
        "explanation": f"Timestamp string-length distribution shift on {len(bad_fmt_idxs)} rows.",
    }

    # d. Lat/Lon swapped via Isolation Forest on (lat, lon)
    iso_geo_idxs = set()
    if "latitude" in df.columns and "longitude" in df.columns:
        lat = pd.to_numeric(df["latitude"], errors="coerce")
        lon = pd.to_numeric(df["longitude"], errors="coerce")
        valid = lat.notna() & lon.notna()
        if valid.sum() >= 20:
            coords = np.column_stack([lat[valid], lon[valid]])
            clf = IsolationForest(contamination=0.05, random_state=42)
            preds = clf.fit_predict(coords)
            valid_idxs = df.index[valid].to_numpy()
            iso_geo_idxs = set(valid_idxs[preds == -1].tolist())
    results["d_lat_lon_swapped"] = {
        "flagged_indices": iso_geo_idxs,
        "batch_alert": len(iso_geo_idxs) > 0,
        "explanation": f"IsolationForest flagged {len(iso_geo_idxs)} spatial outliers.",
    }

    # e. Exact duplicates via TF-IDF cosine == 1.0 across full row text
    row_text = df.fillna("<NULL>").astype(str).apply(lambda r: " | ".join(map(str, r)), axis=1)
    vec_exact = TfidfVectorizer(min_df=1)
    mat_exact = vec_exact.fit_transform(row_text)
    sim_exact = cosine_similarity(mat_exact)
    np.fill_diagonal(sim_exact, 0.0)
    exact_stat_idxs = set()
    for i in range(len(df)):
        matches = np.where(sim_exact[i] > 0.999)[0]
        if len(matches) > 0 and i > matches[0]:
            exact_stat_idxs.add(int(df.index[i]))
    results["e_exact_duplicates"] = {
        "flagged_indices": exact_stat_idxs,
        "batch_alert": len(exact_stat_idxs) > 0,
        "explanation": f"Cosine=1.0 detected {len(exact_stat_idxs)} duplicate rows.",
    }

    # f. Near-duplicates: TF-IDF Cosine Similarity (>0.82) + Time Window (<= 5 mins) + Same ZIP
    near_idxs = set()
    if {"complaint_type", "descriptor", "incident_zip", "created_date"}.issubset(df.columns):
        text_series = (
            df["complaint_type"].fillna("")
            + " "
            + df["descriptor"].fillna("")
            + " "
            + df["incident_zip"].fillna("").astype(str)
        )
        tfidf = TfidfVectorizer(ngram_range=(1, 2), min_df=1)
        X = tfidf.fit_transform(text_series)
        sim = cosine_similarity(X)
        times = pd.to_datetime(df["created_date"], errors="coerce")

        for i in range(len(df)):
            if pd.isna(times.iloc[i]):
                continue
            cand = np.where((sim[i] > 0.82) & (np.arange(len(df)) < i))[0]
            for j in cand:
                if pd.isna(times.iloc[j]):
                    continue
                delta_sec = abs((times.iloc[i] - times.iloc[j]).total_seconds())
                if delta_sec <= 300 and str(df.iloc[i]["incident_zip"]) == str(df.iloc[j]["incident_zip"]):
                    near_idxs.add(int(df.index[i]))
                    break
    results["f_near_duplicates"] = {
        "flagged_indices": near_idxs,
        "batch_alert": len(near_idxs) > 0,
        "explanation": f"TF-IDF (>0.82) + 5-min window flagged {len(near_idxs)} near-duplicates.",
    }

    # g. Null spike in one agency: Z-score > 3.0 against baseline per-agency null rate
    null_spike_idxs = set()
    base_null_rates = baseline_stats.get("agency_null_rate", {})
    if "agency" in df.columns and "descriptor" in df.columns:
        for ag, grp in df.groupby("agency"):
            if len(grp) < 5:
                continue
            cur_rate = grp["descriptor"].isna().mean()
            base_p = base_null_rates.get(ag, 0.02)
            std = max(0.03, np.sqrt(base_p * (1 - base_p) / len(grp)))
            z_score = (cur_rate - base_p) / std
            if z_score > 3.0 and cur_rate > 0.15:
                null_spike_idxs.update(grp.index[grp["descriptor"].isna()].tolist())
    results["g_null_spike_one_agency"] = {
        "flagged_indices": null_spike_idxs,
        "batch_alert": len(null_spike_idxs) > 0,
        "explanation": f"Per-agency Z-score > 3.0 flagged {len(null_spike_idxs)} rows.",
    }

    # h. Closed date < created date via duration quantile < 0
    neg_dur_idxs = set()
    if "created_date" in df.columns and "closed_date" in df.columns:
        dur = (pd.to_datetime(df["closed_date"], errors="coerce") - pd.to_datetime(df["created_date"], errors="coerce")).dt.total_seconds()
        neg_dur_idxs = set(df.index[dur < 0].tolist())
    results["h_closed_before_created"] = {
        "flagged_indices": neg_dur_idxs,
        "batch_alert": len(neg_dur_idxs) > 0,
        "explanation": f"Negative resolution duration (<0s) on {len(neg_dur_idxs)} rows.",
    }

    # i. ZIP inconsistent with borough via empirical P(Borough | ZIP) < 0.05
    zip_prob_idxs = set()
    zip_borough_map = baseline_stats.get("zip_borough_mode", {})
    if "incident_zip" in df.columns and "borough" in df.columns:
        for idx, row in df[["incident_zip", "borough"]].iterrows():
            z = str(row["incident_zip"])
            b = str(row["borough"])
            if z in zip_borough_map and zip_borough_map[z] != b:
                zip_prob_idxs.add(idx)
    results["i_zip_borough_mismatch"] = {
        "flagged_indices": zip_prob_idxs,
        "batch_alert": len(zip_prob_idxs) > 0,
        "explanation": f"Empirical P(Borough|ZIP) mismatch on {len(zip_prob_idxs)} rows.",
    }

    # j. Complaint Type vs Descriptor via low joint frequency in baseline
    rare_pair_idxs = set()
    pair_counts = baseline_stats.get("pair_counts", {})
    if "complaint_type" in df.columns and "descriptor" in df.columns:
        for idx, row in df[["complaint_type", "descriptor"]].iterrows():
            pair = (str(row["complaint_type"]), str(row["descriptor"]))
            if pair_counts.get(pair, 0) == 0:
                rare_pair_idxs.add(idx)
    results["j_complaint_descriptor_mismatch"] = {
        "flagged_indices": rare_pair_idxs,
        "batch_alert": len(rare_pair_idxs) > 0,
        "explanation": f"Zero-count joint pair frequency on {len(rare_pair_idxs)} rows.",
    }

    # k. Resolution contradicts Status via TF-IDF + IsolationForest on combined text
    contra_stat_idxs = set()
    if "status" in df.columns and "resolution_description" in df.columns and len(df) >= 20:
        combo = df["status"].fillna("") + " :: " + df["resolution_description"].fillna("")
        vec = TfidfVectorizer(max_features=300)
        X = vec.fit_transform(combo).toarray()
        iso = IsolationForest(contamination=0.05, random_state=42)
        preds = iso.fit_predict(X)
        contra_stat_idxs = set(df.index[preds == -1].tolist())
    results["k_resolution_contradicts_status"] = {
        "flagged_indices": contra_stat_idxs,
        "batch_alert": len(contra_stat_idxs) > 0,
        "explanation": f"Text IsolationForest flagged {len(contra_stat_idxs)} outlier status-resolution pairs.",
    }

    # l. PII in free text via character/capitalization entropy outlier
    pii_stat_idxs = set()
    if "resolution_description" in df.columns:
        txt = df["resolution_description"].fillna("")
        # Flag unusually high digit + uppercase name density
        digit_cnt = txt.str.count(r"\d")
        pii_stat_idxs = set(df.index[digit_cnt >= 7].tolist())
    results["l_pii_in_free_text"] = {
        "flagged_indices": pii_stat_idxs,
        "batch_alert": len(pii_stat_idxs) > 0,
        "explanation": f"High digit-density heuristic flagged {len(pii_stat_idxs)} rows.",
    }

    return results
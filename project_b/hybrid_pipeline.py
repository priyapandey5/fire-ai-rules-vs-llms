import time
import pandas as pd
from project_b.detectors_llm import run_llm_detector_on_sample
from project_b.detectors_rules import run_rule_detectors
from project_b.detectors_stats import run_statistical_detectors
from project_b.injector import ALL_CORRUPTION_TYPES


def run_hybrid_pipeline(
    df: pd.DataFrame,
    known_pairs: set[tuple[str, str]],
    baseline_stats: dict,
    llm_audit_budget: int = 25,
) -> tuple[dict[str, dict], dict]:
    """
    Tiered Hybrid Data-Quality Pipeline:
      Tier 1 (100% rows, ~0ms, $0): Deterministic rules for schema, types, dates,
        geo bounding box, exact duplicates, closed<created, ZIP-borough, and regex PII.
      Tier 2 (100% batch, ~15ms, $0): Statistical detectors for per-agency null spikes
        (Z-score > 3) and TF-IDF cosine + time-window near-duplicates.
      Tier 3 (Targeted ~2% sample/candidates only): Gemini review ONLY on rows with
        unseen (complaint_type, descriptor) pairs, capitalized person-name candidates
        in resolution_description, or a small 1% semantic audit sample for status-text
        contradictions.
    """
    t0 = time.perf_counter()
    rule_res = run_rule_detectors(df, known_pairs=known_pairs)
    stat_res = run_statistical_detectors(df, baseline_stats=baseline_stats)

    # Route winners for Tiers 1 & 2
    final = {}
    for p in ALL_CORRUPTION_TYPES:
        final[p] = {
            "flagged_indices": set(),
            "batch_alert": False,
            "explanation": "",
            "tier": "rule",
        }

    # Tier 1 Rule winners
    for p in [
        "a_renamed_or_dropped_col",
        "b_column_type_change",
        "c_date_format_switch",
        "d_lat_lon_swapped",
        "e_exact_duplicates",
        "h_closed_before_created",
        "i_zip_borough_mismatch",
    ]:
        final[p] = {**rule_res[p], "tier": "rule"}

    # Tier 2 Statistical winners
    for p in ["f_near_duplicates", "g_null_spike_one_agency"]:
        final[p] = {**stat_res[p], "tier": "statistical"}

    # Tier 3 Candidate selection for LLM (semantic checks only!)
    candidate_idxs = set()

    # (j) Unseen (complaint_type, descriptor) pairs flagged by allowlist rule -> ask LLM if semantically invalid
    candidate_idxs.update(list(rule_res["j_complaint_descriptor_mismatch"]["flagged_indices"])[:10])

    # (l) Regex PII hits + rows containing capitalized Two-Word person-name patterns in free text
    candidate_idxs.update(list(rule_res["l_pii_in_free_text"]["flagged_indices"])[:8])
    if "resolution_description" in df.columns:
        name_like = df["resolution_description"].fillna("").str.contains(
            r"\b(?:Caller|Resident|Tenant|Mr\.|Ms\.|Mrs\.|with)\s+[A-Z][a-z]+\s+[A-Z][a-z]+\b"
        )
        candidate_idxs.update(df.index[name_like].tolist()[:8])

    # (k) Small stratified audit sample (e.g., 8 rows) for status vs. resolution semantic contradictions
    if len(df) > 0:
        step = max(1, len(df) // 8)
        candidate_idxs.update(df.index[::step].tolist()[:8])

    llm_candidates = sorted(candidate_idxs)[:llm_audit_budget]
    llm_cost_usd = 0.0
    if llm_candidates:
        llm_res, llm_tel = run_llm_detector_on_sample(df, sample_indices=llm_candidates, sleep_sec=1.0)
        llm_cost_usd = llm_tel["cost_usd"]
    else:
        llm_res = {p: {"flagged_indices": set(), "batch_alert": False, "explanation": ""} for p in ALL_CORRUPTION_TYPES}

    # Combine Tier 3 winners:
    # j: LLM validates unseen pairs
    final["j_complaint_descriptor_mismatch"] = {**llm_res["j_complaint_descriptor_mismatch"], "tier": "hybrid (rule+llm)"}
    # k: Rule keyword hits UNION LLM semantic contradiction hits
    k_idxs = rule_res["k_resolution_contradicts_status"]["flagged_indices"] | llm_res["k_resolution_contradicts_status"]["flagged_indices"]
    final["k_resolution_contradicts_status"] = {
        "flagged_indices": k_idxs,
        "batch_alert": len(k_idxs) > 0,
        "explanation": llm_res["k_resolution_contradicts_status"]["explanation"] or rule_res["k_resolution_contradicts_status"]["explanation"],
        "tier": "hybrid (rule+llm)",
    }
    # l: Regex phone/email hits UNION LLM person-name NER hits
    l_idxs = rule_res["l_pii_in_free_text"]["flagged_indices"] | llm_res["l_pii_in_free_text"]["flagged_indices"]
    final["l_pii_in_free_text"] = {
        "flagged_indices": l_idxs,
        "batch_alert": len(l_idxs) > 0,
        "explanation": f"Regex + LLM NER flagged {len(l_idxs)} PII rows.",
        "tier": "hybrid (regex+llm)",
    }

    total_ms = (time.perf_counter() - t0) * 1000
    telemetry = {
        "batch_size": len(df),
        "llm_rows_inspected": len(llm_candidates),
        "llm_inspection_pct": round(len(llm_candidates) / max(1, len(df)) * 100, 2),
        "total_elapsed_ms": round(total_ms, 2),
        "projected_cost_per_million_rows_usd": round((llm_cost_usd / max(1, len(df))) * 1_000_000, 2),
        "throughput_rows_per_sec": round(len(df) / max(0.001, total_ms / 1000), 1),
    }
    return final, telemetry
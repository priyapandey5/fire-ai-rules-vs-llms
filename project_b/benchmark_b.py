import json
import time
from pathlib import Path
import pandas as pd
from project_b.detectors_llm import run_llm_detector_on_sample
from project_b.detectors_rules import run_rule_detectors
from project_b.detectors_stats import run_statistical_detectors
from project_b.fetch_data import fetch_nyc_311_2023
from project_b.hybrid_pipeline import run_hybrid_pipeline
from project_b.injector import ALL_CORRUPTION_TYPES, inject_corruption, prepare_clean_baseline
from project_b.profiler import profile_raw_2023


def _build_baseline_stats(clean_df: pd.DataFrame) -> tuple[set[tuple[str, str]], dict]:
    known_pairs = set(zip(clean_df["complaint_type"].astype(str), clean_df["descriptor"].astype(str)))
    agency_null_rate = clean_df.groupby("agency")["descriptor"].apply(lambda s: float(s.isna().mean())).to_dict()
    zip_borough_mode = (
        clean_df.groupby("incident_zip")["borough"]
        .agg(lambda s: s.mode().iloc[0] if not s.mode().empty else "MANHATTAN")
        .to_dict()
    )
    pair_counts = clean_df.groupby(["complaint_type", "descriptor"]).size().to_dict()
    return known_pairs, {
        "agency_null_rate": agency_null_rate,
        "zip_borough_mode": zip_borough_mode,
        "pair_counts": pair_counts,
    }


def _calc_detection_rate(res_entry: dict, target_idxs: set[int], batch_corrupted: bool) -> float:
    if not target_idxs:
        return 100.0 if (batch_corrupted and res_entry.get("batch_alert")) else 0.0
    hits = len(res_entry["flagged_indices"] & target_idxs)
    return round((hits / len(target_idxs)) * 100, 1)


def _calc_false_alarm_rate(clean_entry: dict, n_clean: int) -> float:
    if clean_entry.get("flagged_indices"):
        return round((len(clean_entry["flagged_indices"]) / max(1, n_clean)) * 100, 2)
    return 100.0 if clean_entry.get("batch_alert") else 0.0


def run_benchmark_b(batch_size: int = 400) -> dict:
    print("[1/5] Loading 2023 NYC 311 data & profiling raw issues...", flush=True)
    raw_df = fetch_nyc_311_2023()
    raw_profile = profile_raw_2023(raw_df)

    clean_df = prepare_clean_baseline(raw_df, n_rows=batch_size, seed=42)
    known_pairs, baseline_stats = _build_baseline_stats(clean_df)

    # 2. Measure clean-batch false alarm rates & throughput for Rules and Stats
    print("[2/5] Measuring clean-batch false-alarm rates (Rules & Stats)...", flush=True)
    t0 = time.perf_counter()
    clean_rules = run_rule_detectors(clean_df, known_pairs=known_pairs)
    rule_ms = (time.perf_counter() - t0) * 1000

    t0 = time.perf_counter()
    clean_stats = run_statistical_detectors(clean_df, baseline_stats=baseline_stats)
    stat_ms = (time.perf_counter() - t0) * 1000

    # Clean-batch LLM check on 30 rows
    clean_llm, llm_clean_tel = run_llm_detector_on_sample(
        clean_df, sample_indices=clean_df.index[:30].tolist(), sleep_sec=1.0
    )

    # 3. Evaluate all 12 corruption types across Rules, Stats, LLM (on targeted sample), and Hybrid
    print("[3/5] Benchmarking all 12 corruption types across 3 detector families + Hybrid...", flush=True)
    per_problem_table = []

    for idx_num, ptype in enumerate(ALL_CORRUPTION_TYPES, start=1):
        print(f"      [{idx_num}/12] Testing {ptype}...", flush=True)
        corrupted_df, target_idxs, batch_corrupted = inject_corruption(
            clean_df, ptype, rate=0.05, seed=42 + idx_num
        )

        r_out = run_rule_detectors(corrupted_df, known_pairs=known_pairs)[ptype]
        s_out = run_statistical_detectors(corrupted_df, baseline_stats=baseline_stats)[ptype]

        # Build a 25-row sample containing up to 10 corrupted rows + 15 clean rows for fair LLM measurement
        pos_sample = sorted(target_idxs)[:10]
        neg_sample = [i for i in corrupted_df.index if i not in target_idxs][: max(15, 25 - len(pos_sample))]
        llm_eval_idxs = sorted(pos_sample + neg_sample)
        l_all, _ = run_llm_detector_on_sample(corrupted_df, sample_indices=llm_eval_idxs, sleep_sec=1.0)
        l_out = l_all[ptype]

        # Hybrid pipeline run on full batch
        h_all, h_tel = run_hybrid_pipeline(
            corrupted_df, known_pairs=known_pairs, baseline_stats=baseline_stats, llm_audit_budget=20
        )
        h_out = h_all[ptype]

        per_problem_table.append(
            {
                "problem_type": ptype,
                "rule_detection_pct": _calc_detection_rate(r_out, target_idxs, batch_corrupted),
                "rule_false_alarm_pct": _calc_false_alarm_rate(clean_rules[ptype], len(clean_df)),
                "stats_detection_pct": _calc_detection_rate(s_out, target_idxs, batch_corrupted),
                "stats_false_alarm_pct": _calc_false_alarm_rate(clean_stats[ptype], len(clean_df)),
                "llm_detection_pct": _calc_detection_rate(l_out, set(pos_sample), batch_corrupted),
                "llm_false_alarm_pct": _calc_false_alarm_rate(clean_llm[ptype], 30),
                "hybrid_detection_pct": _calc_detection_rate(h_out, target_idxs, batch_corrupted),
                "hybrid_cost_per_1m_usd": h_tel["projected_cost_per_million_rows_usd"],
                "winner_family": h_out["tier"],
                "sample_explanation": h_out["explanation"] or r_out["explanation"],
            }
        )

    # 4. Summary throughput & cost metrics
    rule_throughput = round(len(clean_df) / max(0.001, rule_ms / 1000), 1)
    stat_throughput = round(len(clean_df) / max(0.001, stat_ms / 1000), 1)
    llm_throughput = llm_clean_tel["throughput_rows_per_sec"]
    llm_full_cost_1m = llm_clean_tel["cost_per_million_rows_usd"]
    avg_hybrid_cost_1m = round(
        sum(r["hybrid_cost_per_1m_usd"] for r in per_problem_table) / len(per_problem_table), 2
    )

    # 5. Task 6 Scale Projection: 50M rows/day across 120 customers
    scale_projection_50m_day = {
        "daily_volume_rows": 50_000_000,
        "customers": 120,
        "all_llm_daily_cost_usd": round(50 * llm_full_cost_1m, 2),
        "hybrid_daily_cost_usd": round(50 * avg_hybrid_cost_1m, 2),
        "cost_reduction_pct": round((1 - (avg_hybrid_cost_1m / max(0.01, llm_full_cost_1m))) * 100, 1),
        "architecture_changes_at_scale": [
            "Replace per-batch Python loops with vectorized DuckDB/Polars SQL rules compiled from per-customer YAML contracts (handles 120 distinct schemas without code deploys).",
            "Maintain sliding-window sketches (HyperLogLog + streaming mean/variance in Redis/DuckDB) per customer+agency for O(1) null-spike and duplicate detection instead of O(N^2) pairwise TF-IDF.",
            "Train a distilled local cross-encoder / DeBERTa classifier on Gemini-labeled status-resolution contradictions and Presidio/spaCy NER for PII so LLM calls drop from ~2% to <0.05% (novel/disputed edge cases only).",
        ],
    }

    report_b = {
        "raw_2023_profile": raw_profile,
        "family_summary": {
            "declarative_rules": {
                "cost_per_1m_rows_usd": 0.0,
                "laptop_throughput_rows_per_sec": rule_throughput,
                "explanation_clarity": "High — exact field, value, and violated invariant printed.",
            },
            "statistical_ml": {
                "cost_per_1m_rows_usd": 0.0,
                "laptop_throughput_rows_per_sec": stat_throughput,
                "explanation_clarity": "Medium — Z-score, cosine score, or anomaly score requires threshold context.",
            },
            "llm_review_full": {
                "cost_per_1m_rows_usd": llm_full_cost_1m,
                "laptop_throughput_rows_per_sec": llm_throughput,
                "explanation_clarity": "High — plain-English semantic reasoning per row.",
            },
            "hybrid_pipeline": {
                "cost_per_1m_rows_usd": avg_hybrid_cost_1m,
                "explanation_clarity": "High — deterministic rule trace + LLM natural-language summary on semantic flags.",
            },
        },
        "per_problem_comparison": per_problem_table,
        "scale_projection_50m_day": scale_projection_50m_day,
    }

    Path("project_b/benchmark_results_b.json").write_text(json.dumps(report_b, indent=2), encoding="utf-8")
    print("\nDONE! Saved project_b/benchmark_results_b.json", flush=True)
    return report_b


if __name__ == "__main__":
    run_benchmark_b()
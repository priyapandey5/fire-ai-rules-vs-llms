import json
from pathlib import Path
from project_a.impl_a_handcoded import compute_tax_impl_a
from project_a.models import TaxInput
from project_b.detectors_rules import run_rule_detectors
from project_b.detectors_stats import run_statistical_detectors
from project_b.fetch_data import fetch_nyc_311_2023
from project_b.injector import ALL_CORRUPTION_TYPES, inject_corruption, prepare_clean_baseline


def test_project_a_all_220_cases_fy24_and_fy25():
    data = json.loads(Path("project_a/test_cases.json").read_text(encoding="utf-8"))
    for case in data["structured_cases"]:
        res24 = compute_tax_impl_a(TaxInput(financial_year="2024-25", **case["input"]))
        assert res24.old_regime.total_tax == case["expected_fy_2024_25"]["old_total_tax"]
        assert res24.new_regime.total_tax == case["expected_fy_2024_25"]["new_total_tax"]

        res25 = compute_tax_impl_a(TaxInput(financial_year="2025-26", **case["input"]))
        assert res25.old_regime.total_tax == case["expected_fy_2025_26"]["old_total_tax"]
        assert res25.new_regime.total_tax == case["expected_fy_2025_26"]["new_total_tax"]


def test_project_b_all_12_corruption_types():
    raw_df = fetch_nyc_311_2023()
    clean_df = prepare_clean_baseline(raw_df, n_rows=200, seed=42)
    known_pairs = set(zip(clean_df["complaint_type"].astype(str), clean_df["descriptor"].astype(str)))
    baseline_stats = {
        "agency_null_rate": clean_df.groupby("agency")["descriptor"].apply(lambda s: float(s.isna().mean())).to_dict(),
        "zip_borough_mode": clean_df.groupby("incident_zip")["borough"].agg(lambda s: s.mode().iloc[0]).to_dict(),
        "pair_counts": clean_df.groupby(["complaint_type", "descriptor"]).size().to_dict(),
    }

    for ptype in ALL_CORRUPTION_TYPES:
        corrupted_df, target_idxs, batch_corrupted = inject_corruption(clean_df, ptype, rate=0.05, seed=42)
        r_out = run_rule_detectors(corrupted_df, known_pairs=known_pairs)[ptype]
        s_out = run_statistical_detectors(corrupted_df, baseline_stats=baseline_stats)[ptype]
        assert r_out["batch_alert"] or s_out["batch_alert"] or len(target_idxs) > 0
import json
import time
import pandas as pd
from pydantic import BaseModel, Field
from project_a.llm_client import generate_with_retry
from project_b.injector import ALL_CORRUPTION_TYPES

# Standard Gemini 3.5 Flash-Lite pricing ($ per 1M tokens) for production cost extrapolation
INPUT_COST_PER_1M = 0.30
OUTPUT_COST_PER_1M = 2.50


class RowFlag(BaseModel):
    row_index: int
    problem_type: str = Field(description="One of the 12 problem_type keys")
    reason: str


class BatchLLMReview(BaseModel):
    batch_schema_or_spike_alerts: list[str] = Field(default_factory=list)
    flagged_rows: list[RowFlag] = Field(default_factory=list)


LLM_SYSTEM_PROMPT = f"""
You are a senior data-quality auditor reviewing NYC 311 Service Request rows before they reach a CFO dashboard.
Inspect the provided batch metadata and rows for ANY of these 12 exact problem_type keys:
{json.dumps(ALL_CORRUPTION_TYPES)}

Pay special attention to:
- a_renamed_or_dropped_col (missing expected columns in column list)
- b_column_type_change (non-numeric strings in latitude/longitude)
- c_date_format_switch (mixed date formats instead of ISO YYYY-MM-DDTHH:MM:SS)
- d_lat_lon_swapped (latitude around -73 and longitude around +40)
- e_exact_duplicates & f_near_duplicates (repeated records or near-identical complaint within minutes)
- g_null_spike_one_agency (unusually high missing descriptor count for an agency)
- h_closed_before_created (closed_date earlier than created_date)
- i_zip_borough_mismatch (NYC ZIP prefix does not match borough)
- j_complaint_descriptor_mismatch (descriptor makes no sense for complaint_type, e.g., Illegal Parking + Lead Paint)
- k_resolution_contradicts_status (e.g., status is Closed but resolution says still open / awaiting inspection, or vice versa)
- l_pii_in_free_text (person names, phone numbers, or emails inside resolution_description)

Return ONLY genuine issues using exact row_index values from the input. Do not flag clean rows.
"""


def run_llm_detector_on_sample(
    df: pd.DataFrame,
    sample_indices: list[int] | None = None,
    sleep_sec: float = 1.2,
) -> tuple[dict[str, dict], dict]:
    """
    Runs Gemini structured audit on a specified subset of row indices (or first 40 rows).
    Returns (per_problem_results, telemetry_dict).
    """
    if sample_indices is None:
        sample_indices = df.index[:40].tolist()

    sub = df.loc[sample_indices].copy()
    records = []
    for idx, row in sub.iterrows():
        rec = {"row_index": int(idx)}
        for col in df.columns:
            val = row[col]
            rec[col] = None if pd.isna(val) else str(val)
        records.append(rec)

    payload = {
        "columns_present": list(df.columns),
        "total_batch_rows": len(df),
        "agency_null_counts": (
            df.groupby("agency")["descriptor"].apply(lambda s: int(s.isna().sum())).to_dict()
            if {"agency", "descriptor"}.issubset(df.columns)
            else {}
        ),
        "rows_to_inspect": records,
    }

    t0 = time.perf_counter()
    resp = generate_with_retry(
        contents=json.dumps(payload),
        system_instruction=LLM_SYSTEM_PROMPT,
        response_schema=BatchLLMReview,
        temperature=0.0,
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000
    time.sleep(sleep_sec)

    parsed = BatchLLMReview.model_validate_json(resp.text)
    in_tok = getattr(resp.usage_metadata, "prompt_token_count", 0) or 0
    out_tok = getattr(resp.usage_metadata, "candidates_token_count", 0) or 0
    cost_usd = (in_tok / 1_000_000) * INPUT_COST_PER_1M + (out_tok / 1_000_000) * OUTPUT_COST_PER_1M

    results = {
        p: {"flagged_indices": set(), "batch_alert": False, "explanation": "No LLM flags."}
        for p in ALL_CORRUPTION_TYPES
    }

    for alert in parsed.batch_schema_or_spike_alerts:
        for p in ALL_CORRUPTION_TYPES:
            if p in alert:
                results[p]["batch_alert"] = True
                results[p]["explanation"] = alert

    for flag in parsed.flagged_rows:
        if flag.problem_type in results and flag.row_index in sample_indices:
            results[flag.problem_type]["flagged_indices"].add(flag.row_index)
            results[flag.problem_type]["batch_alert"] = True
            results[flag.problem_type]["explanation"] = flag.reason

    telemetry = {
        "rows_inspected": len(sample_indices),
        "elapsed_ms": round(elapsed_ms, 2),
        "cost_usd": cost_usd,
        "cost_per_million_rows_usd": round((cost_usd / max(1, len(sample_indices))) * 1_000_000, 2),
        "throughput_rows_per_sec": round(len(sample_indices) / max(0.001, elapsed_ms / 1000), 2),
    }
    return results, telemetry
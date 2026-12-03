# Project B Results — NYC 311 Data-Quality Layer

## 1. Real Quality Issues Found in Raw 2023 NYC 311 Data (N = 25,000 rows)

- **Closed date earlier than created date:** 86 rows (0.344%)
- **Unspecified borough despite valid 5-digit NYC ZIP:** 2 rows (0.008%)
- **Missing Descriptor:** 263 rows (1.052%)
- **Closed status with empty Resolution Description:** 65 rows (0.26%)
- **Missing / Out-of-Box Geo Coordinates:** 466 missing; 0 out-of-bounds
- **Phone/Email PII in Resolution Description:** 751 rows

## 2. Per-Problem Detection Rate, False-Alarm (FA) Rate & Hybrid Cost

| Problem Type | Rules Det (FA) | Stats/ML Det (FA) | LLM Det (FA) | Hybrid Det | Hybrid $/1M | Winning Family |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `a_renamed_or_dropped_col` | 100.0% (0.0% FA) | 100.0% (0.0% FA) | 0.0% (0.0% FA) | **100.0%** | $3.64 | `rule` |
| `b_column_type_change` | 100.0% (0.0% FA) | 100.0% (0.0% FA) | 100.0% (0.0% FA) | **100.0%** | $3.64 | `rule` |
| `c_date_format_switch` | 100.0% (0.0% FA) | 0.0% (0.0% FA) | 100.0% (0.0% FA) | **100.0%** | $6.4 | `rule` |
| `d_lat_lon_swapped` | 100.0% (0.0% FA) | 95.0% (5.0% FA) | 100.0% (0.0% FA) | **100.0%** | $5.19 | `rule` |
| `e_exact_duplicates` | 100.0% (0.0% FA) | 100.0% (0.0% FA) | 20.0% (0.0% FA) | **100.0%** | $3.75 | `rule` |
| `f_near_duplicates` | 0.0% (10.0% FA) | 5.0% (0.25% FA) | 0.0% (0.0% FA) | **5.0%** | $4.12 | `statistical` |
| `g_null_spike_one_agency` | 100.0% (0.0% FA) | 100.0% (0.0% FA) | 0.0% (0.0% FA) | **100.0%** | $4.19 | `statistical` |
| `h_closed_before_created` | 100.0% (0.0% FA) | 100.0% (0.0% FA) | 100.0% (0.0% FA) | **100.0%** | $4.28 | `rule` |
| `i_zip_borough_mismatch` | 100.0% (0.0% FA) | 25.0% (0.0% FA) | 100.0% (0.0% FA) | **100.0%** | $4.05 | `rule` |
| `j_complaint_descriptor_mismatch` | 100.0% (0.0% FA) | 100.0% (0.0% FA) | 100.0% (0.0% FA) | **45.0%** | $7.28 | `hybrid (rule+llm)` |
| `k_resolution_contradicts_status` | 100.0% (1.5% FA) | 0.0% (4.75% FA) | 100.0% (0.0% FA) | **100.0%** | $3.64 | `hybrid (rule+llm)` |
| `l_pii_in_free_text` | 100.0% (2.5% FA) | 65.0% (3.25% FA) | 100.0% (0.0% FA) | **100.0%** | $9.22 | `hybrid (regex+llm)` |

**Throughput & Cost Summary:**
- **Declarative Rules:** `1,138.2 rows/sec` | `$0.00 / 1M rows`
- **Statistical / ML:** `323.0 rows/sec` | `$0.00 / 1M rows`
- **Full LLM Review:** `9.28 rows/sec` | `$75.79 / 1M rows`
- **Tiered Hybrid Pipeline:** **`$4.95 / 1M rows`** (Rules -> Stats -> LLM only on targeted semantic candidates)

## 3. Scale Design: 50 Million Rows/Day Across 120 Customer Schemas

- **Daily Cost Comparison at 50M rows/day:**
  - Pure LLM Pipeline: **$3,789.50 / day**
  - Tiered Hybrid Pipeline: **$247.50 / day** (**93.5% cost reduction**)
- **Architectural Changes Required at 50M Rows/Day:**
  1. **Declarative Schema-Adapter Contracts (120 Customers):** Map each tenant's raw columns/date formats into a canonical intermediate model via versioned YAML contracts compiled into vectorized DuckDB/Polars SQL checks.
  2. **Streaming Sketches Instead of Pairwise Batch Matrices:** Replace $O(N^2)$ TF-IDF cosine matrices with MinHash/LSH buckets (5-minute tumbling windows) for near-duplicates and HyperLogLog / Welford streaming variance per `(tenant_id, agency)` for null spikes.
  3. **Model Distillation for Semantic Tiers:** Distill Gemini labels for status-resolution contradiction detection into a quantized DeBERTa/Cross-Encoder (`~2 ms/row` on CPU/T4) and run spaCy/Presidio NER for person names, reserving Gemini API calls exclusively for low-confidence disputes (`<0.05%` of volume).

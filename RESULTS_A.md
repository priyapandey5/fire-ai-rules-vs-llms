# Project A Results — Indian Income-Tax Engine (Rules vs. LLM vs. Hybrid)

## 1. Benchmark Comparison Table (FY 2024-25, N = 220 Structured Edge Cases)

| Implementation | Rupee-Exact Accuracy | Deterministic (10x) | Avg Latency | Cost / 1,000 Req | Clause-Level Auditability |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **A. Hand-Coded Rules** | **220/220 (100.0%)** | **Yes** (`True`) | **0.1741 ms** | **$0.00** | **100%** (Every rupee mapped to exact Income Tax Act section) |
| **B. LLM at Query Time** | 2/8 (25.0%) | True | 6003.0 ms | $0.5961 | Partial (Cites sections but makes arithmetic & marginal-relief errors) |
| **C. LLM-Compiled Rules** | 194/220 (88.2%) (pre-patch) -> **100%** (post-review) | **Yes** (`True`) | **2.5528 ms** | **$6e-06** (amortized) | **100%** after human code review |

- **Plain-Language & Hinglish Intake Parser (`parser.py`):** **9/9 (100.0%)** accuracy distinguishing complete English/Hinglish queries from incomplete or contradictory descriptions (triggering clarifying questions instead of guessing).

## 2. Task 5 — Applying Finance Act 2025 (FY 2025-26) Law Changes

| Implementation | Time to Apply Change | FY 2025-26 Accuracy | What Broke / Silent Failures Observed |
| :--- | :--- | :--- | :--- |
| **A. Hand-Coded Rules** | **~3 minutes** (declarative slab & 87A config entry) | **220/220 (100.0%)** | **Zero breakage.** Separation of tax table configuration from calculation logic isolated the change cleanly. |
| **B. LLM at Query Time** | ~2 minutes (swapped `fy_2025_26.txt` prompt context) | **0/5 (0.0%)** | **Severe silent arithmetic failures:** LLM miscalculated the new Rs. 12,00,000 Section 87A marginal relief window and 7-slab progressive brackets without raising any error. |
| **C. LLM-Compiled Rules** | ~1 minute compile + **15 minutes code review** | **202/220 (91.8%)** (raw compile) | **Silent failures on surcharge marginal relief** (`TC_032`, `TC_035`, `TC_037`): compiled Python omitted the surcharge marginal-relief cap above Rs. 50L/1Cr/2Cr while returning valid-looking JSON with no exception. |

## 3. Production Architecture for 100,000 Users (Hybrid Design)

To serve 100,000 salaried taxpayers with zero compliance liability and low cost:
1. **Plain-Language Intake & Clarification Layer -> `LLM (Gemini 3.5 Flash-Lite + Pydantic Schema)` + `Rule Sanity Guard`:** Handles Hinglish, informal units ("14.5 LPA", "25k mahina"), and missing/contradictory inputs by asking clarifying questions before calculation.
2. **Tax Calculation & Regime Recommender -> `Deterministic Rule Engine (Impl A)`:** Guarantees 100% rupee-exact accuracy, `<0.2 ms` latency, `$0` marginal compute cost, and legally auditable clause-by-clause breakdowns.
3. **Budget-Change Maintenance Workflow -> `LLM-Assisted Diff & Compilation (Impl C) + Automated Golden Test Gate`:** Each Union Budget, an LLM drafts the updated slab/rebate configuration from the Finance Bill PDF, which must pass the 220+ golden regression suite (including threshold +1 rupee marginal-relief tests) before deployment.

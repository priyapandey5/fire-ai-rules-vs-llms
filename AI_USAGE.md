# AI Usage Note

## 1. AI Tools Used and Purpose
- **Gemini (`gemini-3.5-flash-lite` via `google-genai` SDK):**
  - Used inside **Project A** (`parser.py`) for structured extraction of Hinglish/English taxpayer descriptions and clarifying-question generation.
  - Used inside **Project A** (`impl_b_llm_query.py` and `impl_c_llm_compiled.py`) to benchmark query-time tax reasoning vs. one-time Python rule compilation.
  - Used inside **Project B** (`detectors_llm.py` and `hybrid_pipeline.py`) for semantic data-quality review (status-vs-resolution contradictions, unseen complaint-descriptor pairs, and person-name PII).
- **LLM Coding Assistant:** Used to scaffold boilerplate Pydantic models, Socrata API pagination, corruption injectors, and Markdown report formatters. Every tax formula, marginal-relief boundary condition, ZIP-to-borough mapping, and statistical detector was reviewed, tested against edge cases, and verified line by line.

## 2. Where AI Was Wrong & How It Was Caught
1. **Hallucinated Schema Attribute in LLM-Compiled Tax Rules (`impl_c_llm_compiled.py`):**
   - *What went wrong:* On the first compilation run of `compiled_rules_2024_25.py`, Gemini generated `gross_salary = inp.salary_income` instead of `inp.gross_salary`, causing an immediate `AttributeError` across all 220 test cases.
   - *How it was caught & fixed:* Caught immediately by our automated 220-case test harness (`benchmark_a.py`). Fixed by injecting the exact `inspect.getsource(models)` schema definition into the compilation prompt.
2. **Silent Omission of Surcharge Marginal Relief in Compiled Code (`TC_032`, `TC_035`, `TC_037`):**
   - *What went wrong:* Even after fixing schema names, the LLM-compiled Python module achieved 88.2% (FY24) and 91.8% (FY25) accuracy because it silently omitted surcharge marginal relief just above Rs. 50L, Rs. 1Cr, and Rs. 2Cr—returning plausible-looking tax numbers with zero runtime errors.
   - *How it was caught & fixed:* Caught by boundary test cases (`surcharge_50L_mr_plus_10k`, `surcharge_1Cr_mr_plus_20k`) verified against the Income Tax Department calculator. This empirically proved why LLM-generated tax code must never ship without a golden threshold test suite.

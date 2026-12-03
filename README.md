# Rules vs. LLMs — Take-Home Engineering Assignment

Empirical benchmark and hybrid architecture comparing deterministic rules, statistical/ML detectors, and Gemini LLM review across two production workflows:
- **Project A (`project_a/`):** Indian Income-Tax Engine (FY 2024-25 & FY 2025-26 Finance Act changes) with Hinglish/plain-language structured extraction and clarifying questions.
- **Project B (`project_b/`):** NYC 311 Data-Quality Layer evaluating 12 corruption modes across rule, statistical, and LLM detector families, plus a 50M rows/day scale design.

## Quickstart (One-Command Reproduction)

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env       # Add GEMINI_API_KEY
python run_all.py          # Reproduces all benchmarks & regenerates RESULTS_A.md, RESULTS_B.md, DECISION_MATRIX.md, AI_USAGE.md
pytest -v                  # Runs automated regression tests
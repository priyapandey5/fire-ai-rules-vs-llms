import importlib.util
import inspect
import os
import re
from pathlib import Path
from dotenv import load_dotenv
from google import genai
from google.genai import types
from project_a import models
from project_a.models import TaxComparisonResult, TaxInput
from project_a.llm_client import generate_with_retry

load_dotenv()

COMPILED_DIR = Path("project_a/compiled")
RULE_FILES = {
    "2024-25": Path("project_a/rules_text/fy_2024_25.txt"),
    "2025-26": Path("project_a/rules_text/fy_2025_26.txt"),
}


def compile_rules_once(financial_year: str, model_name: str = "gemini-3.5-flash-lite") -> tuple[Path, dict]:
    """
    Calls Gemini ONCE to convert official rule text into a self-contained Python module
    exposing `compute_compiled_tax(inp: TaxInput) -> TaxComparisonResult`.
    """
    COMPILED_DIR.mkdir(parents=True, exist_ok=True)
    out_file = COMPILED_DIR / f"compiled_rules_{financial_year.replace('-', '_')}.py"

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not found in environment.")

    rule_text = RULE_FILES[financial_year].read_text(encoding="utf-8")
    if financial_year == "2025-26":
        base_text = RULE_FILES["2024-25"].read_text(encoding="utf-8")
        rule_text = f"BASE RULES (FY 2024-25):\n{base_text}\n\nAMENDED RULES (FY 2025-26):\n{rule_text}"

    models_source = inspect.getsource(models)

    prompt = f"""
Convert the following Indian Income Tax rules for FY {financial_year} into a complete, standalone Python module.
Requirements:
1. Import `Decimal, ROUND_HALF_UP` from `decimal` and `AuditStep, RegimeResult, TaxComparisonResult, TaxInput` from `project_a.models`.
2. Use ONLY the exact attribute names defined in `project_a/models.py` shown below (for example `inp.gross_salary`, NEVER `inp.salary_income`).
3. Define `def compute_compiled_tax(inp: TaxInput) -> TaxComparisonResult:` using exact Decimal arithmetic rounded to nearest integer rupee (`ROUND_HALF_UP`).
4. Implement Old Regime and New Regime standard deduction, HRA (Sec 10(13A)), Sec 24(b), Sec 80C, Sec 80CCD(1B), Sec 80D (regular & senior), slab tax, Sec 87A rebate + Sec 87A marginal relief (for New Regime), surcharge (10%/15%/25%/37% Old vs 25% New cap) + surcharge marginal relief at 50L, 1Cr, 2Cr, 5Cr, and 4% Health & Education Cess.
5. Populate `audit_trail` with `AuditStep` items citing exact sections.
6. Output ONLY valid Python code with no markdown fences or commentary.

EXACT PYDANTIC MODELS (`project_a/models.py`):
{models_source}

RULE TEXT:
{rule_text}
"""

    response = generate_with_retry(
        contents=prompt,
        temperature=0.0,
    )

    code = response.text.strip()
    code = re.sub(r"^```python\s*", "", code)
    code = re.sub(r"\s*```$", "", code)
    out_file.write_text(code, encoding="utf-8")

    usage = {
        "input_tokens": getattr(response.usage_metadata, "prompt_token_count", 0) or 0,
        "output_tokens": getattr(response.usage_metadata, "candidates_token_count", 0) or 0,
    }
    return out_file, usage


def load_and_run_impl_c(inp: TaxInput, auto_compile: bool = True) -> TaxComparisonResult:
    """
    Loads the pre-compiled Python module for `inp.financial_year` and executes it
    deterministically with ZERO LLM calls at runtime.
    """
    mod_path = COMPILED_DIR / f"compiled_rules_{inp.financial_year.replace('-', '_')}.py"
    if not mod_path.exists():
        if not auto_compile:
            raise FileNotFoundError(f"Compiled module missing: {mod_path}")
        compile_rules_once(inp.financial_year)

    spec = importlib.util.spec_from_file_location(mod_path.stem, mod_path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module.compute_compiled_tax(inp)
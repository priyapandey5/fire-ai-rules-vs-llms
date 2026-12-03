import os
from pathlib import Path
from dotenv import load_dotenv
from google import genai
from google.genai import types
from project_a.models import TaxComparisonResult, TaxInput
from project_a.llm_client import generate_with_retry

load_dotenv()

RULE_FILES = {
    "2024-25": Path("project_a/rules_text/fy_2024_25.txt"),
    "2025-26": Path("project_a/rules_text/fy_2025_26.txt"),
}


def compute_tax_impl_b(
    inp: TaxInput,
    model_name: str = "gemini-3.5-flash-lite",
) -> tuple[TaxComparisonResult, dict]:
    """
    Implementation B: LLM reads the official rule text and user input at query time
    and computes the exact rupee breakdown.
    """
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not found in environment.")

    rule_text = RULE_FILES[inp.financial_year].read_text(encoding="utf-8")
    if inp.financial_year == "2025-26":
        # Include FY 2024-25 base rules because FY 2025-26 text references unchanged Old Regime & surcharge rules
        base_text = RULE_FILES["2024-25"].read_text(encoding="utf-8")
        rule_text = f"BASE RULES (FY 2024-25):\n{base_text}\n\nAMENDED RULES (FY 2025-26):\n{rule_text}"

    system_prompt = (
        "You are an Indian Income Tax calculation engine. Read the official rule text provided "
        "and compute exact rupee figures (rounded to nearest integer rupee) for both Old and New regimes. "
        "Every step in audit_trail must cite the exact section/clause from the text."
    )

    user_prompt = (
        f"OFFICIAL TAX RULES:\n{rule_text}\n\n"
        f"TAXPAYER INPUT JSON:\n{inp.model_dump_json(indent=2)}\n\n"
        "Compute exact Old Regime tax, New Regime tax, recommended regime, tax saved, and clause-level audit_trail."
    )

    response = generate_with_retry(
        contents=user_prompt,
        system_instruction=system_prompt,
        response_schema=TaxComparisonResult,
        temperature=0.0,
    )

    result = TaxComparisonResult.model_validate_json(response.text)
    usage = {
        "input_tokens": getattr(response.usage_metadata, "prompt_token_count", 0) or 0,
        "output_tokens": getattr(response.usage_metadata, "candidates_token_count", 0) or 0,
    }
    return result, usage

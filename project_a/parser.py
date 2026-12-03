from project_a.llm_client import generate_with_retry
from project_a.models import ParsedQueryResponse

SYSTEM_PROMPT = """
You are a precise Indian Income Tax intake parser for salaried individuals.
Extract structured tax inputs from the user's plain-language or Hinglish description.

CRITICAL RULES — DO NOT GUESS:
1. Convert Indian units accurately:
   - 1 lakh / L / lac = 100,000
   - 1 crore / Cr = 10,000,000
   - "k" or "hazar" = 1,000
   - If rent, salary, or insurance is stated "per month" / "monthly" / "mahina", multiply by 12.
2. NEVER guess missing critical values or resolve contradictions silently:
   - If `gross_salary` is missing, zero, or unclear -> set status="needs_clarification" and ask for annual gross salary.
   - If the user mentions paying rent / claiming HRA, BOTH `basic_salary` and `hra_received` (plus whether the city is Metro: Mumbai, Delhi, Kolkata, or Chennai) are required to compute HRA under Section 10(13A). If any of these are missing when rent > 0 -> set status="needs_clarification" and ask specifically for the missing HRA details.
   - If the user mentions parents' health insurance (`sec_80d_parents > 0`) without stating whether parents are senior citizens (60+), or mentions self health insurance (`sec_80d_self > 25000`) without stating age -> set status="needs_clarification" and ask for age/senior citizen status.
   - If the input is contradictory (e.g., basic salary > gross salary, HRA received > gross salary, or conflicting numbers for the same field) -> set status="needs_clarification" and point out the contradiction politely.
3. Default `financial_year` to "2024-25" unless "2025-26" or "AY 2026-27" is explicitly mentioned.
4. Only set status="complete" and populate `extracted_input` when all stated deductions have unambiguous inputs.
"""


def _deterministic_sanity_guard(resp: ParsedQueryResponse) -> ParsedQueryResponse:
    """
    Hybrid safety check on top of LLM extraction: catches numeric contradictions
    that an LLM might mark 'complete'.
    """
    if resp.status != "complete" or resp.extracted_input is None:
        return resp

    inp = resp.extracted_input
    issues = []

    if inp.gross_salary <= 0:
        issues.append("gross_salary")
    if inp.basic_salary > inp.gross_salary:
        issues.append("basic_salary exceeds gross_salary")
    if inp.hra_received > inp.gross_salary:
        issues.append("hra_received exceeds gross_salary")
    if inp.rent_paid > 0 and (inp.basic_salary == 0 or inp.hra_received == 0):
        issues.append("basic_salary and hra_received required for HRA calculation")

    if issues:
        return ParsedQueryResponse(
            status="needs_clarification",
            extracted_input=None,
            missing_or_ambiguous_fields=issues,
            clarifying_question=(
                f"Please clarify the following before I compute your exact tax: {', '.join(issues)}."
            ),
        )
    return resp


def parse_plain_language_query(
    user_text: str,
    default_fy: str = "2024-25",
) -> tuple[ParsedQueryResponse, dict]:
    """
    Parses a free-text user prompt into ParsedQueryResponse.
    Returns (response, usage_metadata_dict).
    """
    prompt = f"Default Financial Year if unspecified: {default_fy}\nUser description:\n{user_text}"

    response = generate_with_retry(
        contents=prompt,
        system_instruction=SYSTEM_PROMPT,
        response_schema=ParsedQueryResponse,
        temperature=0.0,
    )

    parsed = ParsedQueryResponse.model_validate_json(response.text)
    parsed = _deterministic_sanity_guard(parsed)

    usage = {
        "input_tokens": getattr(response.usage_metadata, "prompt_token_count", 0) or 0,
        "output_tokens": getattr(response.usage_metadata, "candidates_token_count", 0) or 0,
    }
    return parsed, usage
from typing import Literal, Optional
from pydantic import BaseModel, Field


class TaxInput(BaseModel):
    """Structured taxpayer profile extracted from plain language or test cases."""
    financial_year: Literal["2024-25", "2025-26"] = "2024-25"
    gross_salary: int = Field(ge=0, description="Annual gross salary in INR")
    basic_salary: int = Field(default=0, ge=0, description="Annual basic salary in INR (needed for HRA)")
    hra_received: int = Field(default=0, ge=0, description="Annual HRA received from employer in INR")
    rent_paid: int = Field(default=0, ge=0, description="Annual rent paid in INR")
    is_metro: bool = Field(default=False, description="True if residing in Mumbai, Delhi, Kolkata, or Chennai")
    sec_80c: int = Field(default=0, ge=0, description="Eligible Section 80C investments in INR")
    sec_80ccd_1b: int = Field(default=0, ge=0, description="Eligible NPS 80CCD(1B) contribution in INR")
    sec_80d_self: int = Field(default=0, ge=0, description="Health insurance premium for self/spouse/children in INR")
    sec_80d_parents: int = Field(default=0, ge=0, description="Health insurance premium for parents in INR")
    is_self_senior: bool = Field(default=False, description="True if taxpayer is aged 60 or above")
    is_parents_senior: bool = Field(default=False, description="True if either parent is aged 60 or above")
    home_loan_interest: int = Field(default=0, ge=0, description="Section 24(b) home loan interest on self-occupied house")


class ParsedQueryResponse(BaseModel):
    """Structured output from the plain-language LLM parser."""
    status: Literal["complete", "needs_clarification"]
    extracted_input: Optional[TaxInput] = None
    missing_or_ambiguous_fields: list[str] = Field(default_factory=list)
    clarifying_question: Optional[str] = None


class AuditStep(BaseModel):
    """Traces every rupee of deduction, tax, relief, surcharge, or cess to a legal clause."""
    step: str
    clause: str
    amount: int
    explanation: str


class RegimeResult(BaseModel):
    regime: Literal["old", "new"]
    gross_salary: int
    total_deductions: int
    net_taxable_income: int
    slab_tax: int
    rebate_87a: int
    marginal_relief_87a: int
    tax_after_rebate: int
    surcharge: int
    surcharge_marginal_relief: int
    cess: int
    total_tax: int
    audit_trail: list[AuditStep] = Field(default_factory=list)


class TaxComparisonResult(BaseModel):
    financial_year: Literal["2024-25", "2025-26"]
    old_regime: RegimeResult
    new_regime: RegimeResult
    recommended_regime: Literal["old", "new", "either"]
    tax_saved: int
    summary_reason: str
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal
from project_a.models import AuditStep, RegimeResult, TaxComparisonResult, TaxInput


def round_rupee(val: Decimal) -> int:
    """Standard half-up rounding to nearest rupee."""
    return int(val.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


# Declarative tax rules per Financial Year (makes Task 5 law-change clean & auditable)
TAX_CONFIG = {
    "2024-25": {
        "old": {
            "std_deduction": 50_000,
            "slabs": [
                (250_000, Decimal("0.00")),
                (500_000, Decimal("0.05")),
                (1_000_000, Decimal("0.20")),
                (None, Decimal("0.30")),
            ],
            "rebate_87a_limit": 500_000,
            "rebate_87a_max": 12_500,
            "rebate_87a_marginal_relief": False,
            "max_surcharge_rate": Decimal("0.37"),
            "slab_clause": "Finance Act 2024 - First Schedule Part I (Old Regime)",
        },
        "new": {
            "std_deduction": 75_000,
            "slabs": [
                (300_000, Decimal("0.00")),
                (700_000, Decimal("0.05")),
                (1_000_000, Decimal("0.10")),
                (1_200_000, Decimal("0.15")),
                (1_500_000, Decimal("0.20")),
                (None, Decimal("0.30")),
            ],
            "rebate_87a_limit": 700_000,
            "rebate_87a_max": 25_000,
            "rebate_87a_marginal_relief": True,
            "max_surcharge_rate": Decimal("0.25"),
            "slab_clause": "Section 115BAC(1A) amended by Finance (No. 2) Act, 2024",
        },
    },
    "2025-26": {
        "old": {
            "std_deduction": 50_000,
            "slabs": [
                (250_000, Decimal("0.00")),
                (500_000, Decimal("0.05")),
                (1_000_000, Decimal("0.20")),
                (None, Decimal("0.30")),
            ],
            "rebate_87a_limit": 500_000,
            "rebate_87a_max": 12_500,
            "rebate_87a_marginal_relief": False,
            "max_surcharge_rate": Decimal("0.37"),
            "slab_clause": "Finance Act 2025 - First Schedule Part I (Old Regime)",
        },
        "new": {
            "std_deduction": 75_000,
            "slabs": [
                (400_000, Decimal("0.00")),
                (800_000, Decimal("0.05")),
                (1_200_000, Decimal("0.10")),
                (1_600_000, Decimal("0.15")),
                (2_000_000, Decimal("0.20")),
                (2_400_000, Decimal("0.25")),
                (None, Decimal("0.30")),
            ],
            "rebate_87a_limit": 1_200_000,
            "rebate_87a_max": 60_000,
            "rebate_87a_marginal_relief": True,
            "max_surcharge_rate": Decimal("0.25"),
            "slab_clause": "Section 115BAC(1A) amended by Finance Act, 2025",
        },
    },
}


def _compute_slab_tax(income: int, slabs: list[tuple[int | None, Decimal]]) -> Decimal:
    """Computes progressive slab tax in exact Decimal."""
    tax = Decimal("0")
    prev_limit = 0
    for upper, rate in slabs:
        if income <= prev_limit:
            break
        if upper is None:
            taxable_in_band = Decimal(income - prev_limit)
        else:
            taxable_in_band = Decimal(min(income, upper) - prev_limit)
        tax += taxable_in_band * rate
        if upper is not None:
            prev_limit = upper
    return tax


def _surcharge_rate(income: int, max_rate: Decimal) -> Decimal:
    if income <= 5_000_000:
        return Decimal("0.00")
    elif income <= 10_000_000:
        return Decimal("0.10")
    elif income <= 20_000_000:
        return Decimal("0.15")
    elif income <= 50_000_000:
        return Decimal("0.25")
    else:
        return max_rate


def _compute_surcharge_with_marginal_relief(
    income: int,
    base_tax: Decimal,
    slabs: list[tuple[int | None, Decimal]],
    max_rate: Decimal,
) -> tuple[Decimal, Decimal]:
    """
    Returns (final_surcharge, surcharge_marginal_relief_saved).
    At thresholds 50L, 1Cr, 2Cr, 5Cr:
    Total (Tax + Surcharge) <= (Tax + Surcharge on Threshold) + (Income - Threshold).
    """
    rate = _surcharge_rate(income, max_rate)
    if rate == Decimal("0.00") or base_tax == Decimal("0"):
        return Decimal("0"), Decimal("0")

    raw_surcharge = base_tax * rate
    total_before_relief = base_tax + raw_surcharge

    thresholds = [5_000_000, 10_000_000, 20_000_000, 50_000_000]
    applicable_threshold = max(t for t in thresholds if income > t)

    tax_at_threshold = _compute_slab_tax(applicable_threshold, slabs)
    rate_at_threshold = _surcharge_rate(applicable_threshold, max_rate)
    total_at_threshold = tax_at_threshold * (Decimal("1") + rate_at_threshold)

    max_allowed_total = total_at_threshold + Decimal(income - applicable_threshold)

    if total_before_relief > max_allowed_total:
        final_surcharge = max(Decimal("0"), max_allowed_total - base_tax)
        relief = raw_surcharge - final_surcharge
        return final_surcharge, relief

    return raw_surcharge, Decimal("0")


def calculate_regime_tax(inp: TaxInput, regime: Literal["old", "new"]) -> RegimeResult:
    cfg = TAX_CONFIG[inp.financial_year][regime]
    audit: list[AuditStep] = []

    # 1. Standard Deduction
    std_ded = min(inp.gross_salary, cfg["std_deduction"])
    audit.append(
        AuditStep(
            step="Standard Deduction",
            clause="Section 16(ia)",
            amount=-std_ded,
            explanation=f"Capped at Rs. {cfg['std_deduction']:,} under {regime} regime.",
        )
    )

    total_deductions = std_ded

    # 2. Old-Regime-Only Deductions
    if regime == "old":
        # HRA Exemption - Section 10(13A) & Rule 2A
        if inp.hra_received > 0 and inp.rent_paid > 0 and inp.basic_salary > 0:
            rent_minus_10pct = max(0, inp.rent_paid - round_rupee(Decimal(inp.basic_salary) * Decimal("0.10")))
            city_pct = Decimal("0.50") if inp.is_metro else Decimal("0.40")
            city_cap = round_rupee(Decimal(inp.basic_salary) * city_pct)
            hra_exempt = min(inp.hra_received, rent_minus_10pct, city_cap)
        else:
            hra_exempt = 0

        if hra_exempt > 0:
            total_deductions += hra_exempt
            audit.append(
                AuditStep(
                    step="HRA Exemption",
                    clause="Section 10(13A) & Rule 2A",
                    amount=-hra_exempt,
                    explanation=f"Min of Actual HRA ({inp.hra_received}), Rent-10% Basic, and {'50%' if inp.is_metro else '40%'} Basic.",
                )
            )

        # Home Loan Interest - Section 24(b)
        sec_24b = min(inp.home_loan_interest, 200_000)
        if sec_24b > 0:
            total_deductions += sec_24b
            audit.append(
                AuditStep(
                    step="Home Loan Interest (Self-Occupied)",
                    clause="Section 24(b)",
                    amount=-sec_24b,
                    explanation="Capped at Rs. 2,00,000.",
                )
            )

        # Section 80C
        ded_80c = min(inp.sec_80c, 150_000)
        if ded_80c > 0:
            total_deductions += ded_80c
            audit.append(
                AuditStep(
                    step="Section 80C Investments",
                    clause="Section 80C",
                    amount=-ded_80c,
                    explanation="Capped at Rs. 1,50,000.",
                )
            )

        # Section 80CCD(1B)
        ded_nps = min(inp.sec_80ccd_1b, 50_000)
        if ded_nps > 0:
            total_deductions += ded_nps
            audit.append(
                AuditStep(
                    step="NPS Additional Contribution",
                    clause="Section 80CCD(1B)",
                    amount=-ded_nps,
                    explanation="Capped at Rs. 50,000.",
                )
            )

        # Section 80D
        self_cap = 50_000 if inp.is_self_senior else 25_000
        parents_cap = 50_000 if inp.is_parents_senior else 25_000
        ded_80d = min(inp.sec_80d_self, self_cap) + min(inp.sec_80d_parents, parents_cap)
        if ded_80d > 0:
            total_deductions += ded_80d
            audit.append(
                AuditStep(
                    step="Medical Insurance Premium",
                    clause="Section 80D",
                    amount=-ded_80d,
                    explanation=f"Self cap Rs. {self_cap:,} + Parents cap Rs. {parents_cap:,}.",
                )
            )

    net_taxable = max(0, inp.gross_salary - total_deductions)

    # 3. Progressive Slab Tax
    raw_slab_tax = _compute_slab_tax(net_taxable, cfg["slabs"])
    slab_tax_int = round_rupee(raw_slab_tax)
    audit.append(
        AuditStep(
            step="Base Slab Tax",
            clause=cfg["slab_clause"],
            amount=slab_tax_int,
            explanation=f"Computed on Net Taxable Income of Rs. {net_taxable:,}.",
        )
    )

    # 4. Section 87A Rebate & Marginal Relief
    rebate_87a = Decimal("0")
    mr_87a = Decimal("0")
    limit_87a = cfg["rebate_87a_limit"]
    max_rebate = Decimal(cfg["rebate_87a_max"])

    if net_taxable <= limit_87a:
        rebate_87a = min(raw_slab_tax, max_rebate)
    elif cfg["rebate_87a_marginal_relief"]:
        excess_income = Decimal(net_taxable - limit_87a)
        if raw_slab_tax > excess_income:
            mr_87a = raw_slab_tax - excess_income

    tax_after_rebate = max(Decimal("0"), raw_slab_tax - rebate_87a - mr_87a)

    if rebate_87a > 0:
        audit.append(
            AuditStep(
                step="Section 87A Rebate",
                clause="Section 87A",
                amount=-round_rupee(rebate_87a),
                explanation=f"Applicable since Net Taxable Income <= Rs. {limit_87a:,}.",
            )
        )
    if mr_87a > 0:
        audit.append(
            AuditStep(
                step="Section 87A Marginal Relief",
                clause="Proviso to Section 87A (Sec 115BAC(1A))",
                amount=-round_rupee(mr_87a),
                explanation=f"Tax capped at excess income (Rs. {net_taxable - limit_87a:,}) above Rs. {limit_87a:,}.",
            )
        )

    # 5. Surcharge & Surcharge Marginal Relief
    surcharge_dec, surcharge_mr_dec = _compute_surcharge_with_marginal_relief(
        net_taxable, tax_after_rebate, cfg["slabs"], cfg["max_surcharge_rate"]
    )
    if surcharge_dec > 0 or surcharge_mr_dec > 0:
        audit.append(
            AuditStep(
                step="Surcharge (net of Marginal Relief)",
                clause="Finance Act Surcharge Schedule",
                amount=round_rupee(surcharge_dec),
                explanation=f"Surcharge applied with Rs. {round_rupee(surcharge_mr_dec):,} marginal relief.",
            )
        )

    # 6. Health & Education Cess (4%)
    tax_plus_surcharge = tax_after_rebate + surcharge_dec
    cess_dec = tax_plus_surcharge * Decimal("0.04")
    total_tax_int = round_rupee(tax_plus_surcharge + cess_dec)

    if cess_dec > 0:
        audit.append(
            AuditStep(
                step="Health & Education Cess (4%)",
                clause="Finance Act Section 2(11)",
                amount=round_rupee(cess_dec),
                explanation="4% on Income Tax + Surcharge.",
            )
        )

    return RegimeResult(
        regime=regime,
        gross_salary=inp.gross_salary,
        total_deductions=total_deductions,
        net_taxable_income=net_taxable,
        slab_tax=slab_tax_int,
        rebate_87a=round_rupee(rebate_87a),
        marginal_relief_87a=round_rupee(mr_87a),
        tax_after_rebate=round_rupee(tax_after_rebate),
        surcharge=round_rupee(surcharge_dec),
        surcharge_marginal_relief=round_rupee(surcharge_mr_dec),
        cess=round_rupee(cess_dec),
        total_tax=total_tax_int,
        audit_trail=audit,
    )


def compute_tax_impl_a(inp: TaxInput) -> TaxComparisonResult:
    old_res = calculate_regime_tax(inp, "old")
    new_res = calculate_regime_tax(inp, "new")

    if old_res.total_tax < new_res.total_tax:
        rec = "old"
        saved = new_res.total_tax - old_res.total_tax
        reason = (
            f"Old Regime saves Rs. {saved:,} because your eligible deductions "
            f"(Rs. {old_res.total_deductions:,}) outweigh the lower New Regime slab rates."
        )
    elif new_res.total_tax < old_res.total_tax:
        rec = "new"
        saved = old_res.total_tax - new_res.total_tax
        reason = (
            f"New Regime saves Rs. {saved:,} due to wider tax slabs and Rs. {new_res.total_deductions:,} "
            f"standard deduction compared to your Old Regime deductions (Rs. {old_res.total_deductions:,})."
        )
    else:
        rec = "either"
        saved = 0
        reason = f"Both regimes result in identical tax liability of Rs. {old_res.total_tax:,}."

    return TaxComparisonResult(
        financial_year=inp.financial_year,
        old_regime=old_res,
        new_regime=new_res,
        recommended_regime=rec,
        tax_saved=saved,
        summary_reason=reason,
    )
from decimal import Decimal, ROUND_HALF_UP
from project_a.models import AuditStep, RegimeResult, TaxComparisonResult, TaxInput

def _d(val) -> Decimal:
    return Decimal(str(val))

def _int(val: Decimal) -> int:
    return int(val.quantize(Decimal('1'), rounding=ROUND_HALF_UP))

def compute_compiled_tax(inp: TaxInput) -> TaxComparisonResult:
    gross_salary = _d(inp.gross_salary)
    basic_salary = _d(inp.basic_salary)
    hra_received = _d(inp.hra_received)
    rent_paid = _d(inp.rent_paid)
    is_metro = inp.is_metro
    sec_80c = _d(min(inp.sec_80c, 150000))
    sec_80ccd_1b = _d(min(inp.sec_80ccd_1b, 50000))
    
    limit_self = _d(50000 if inp.is_self_senior else 25000)
    sec_80d_self = _d(min(inp.sec_80d_self, limit_self))
    
    limit_parents = _d(50000 if inp.is_parents_senior else 25000)
    sec_80d_parents = _d(min(inp.sec_80d_parents, limit_parents))
    
    sec_80d_total = _d(min(sec_80d_self + sec_80d_parents, 100000))
    
    home_loan_interest = _d(min(inp.home_loan_interest, 200000))

    # --- OLD REGIME ---
    old_audit = []
    old_std_ded = min(gross_salary, _d(50000))
    old_audit.append(AuditStep(
        step="Standard Deduction",
        clause="Section 16(ia)",
        amount=_int(old_std_ded),
        explanation="Standard deduction of Rs. 50,000 or gross salary, whichever is lower."
    ))

    old_hra_exemption = _d(0)
    if hra_received > 0 and rent_paid > 0:
        excess_rent = rent_paid - (_d('0.10') * basic_salary)
        if excess_rent > 0:
            metro_pct = _d('0.50') if is_metro else _d('0.40')
            city_hra_cap = metro_pct * basic_salary
            old_hra_exemption = min(hra_received, excess_rent, city_hra_cap)
            if old_hra_exemption < 0:
                old_hra_exemption = _d(0)
    if old_hra_exemption > 0:
        old_audit.append(AuditStep(
            step="HRA Exemption",
            clause="Section 10(13A) & Rule 2A",
            amount=_int(old_hra_exemption),
            explanation="Least of actual HRA, rent paid minus 10% basic, and 50%/40% of basic."
        ))

    if sec_80c > 0:
        old_audit.append(AuditStep(
            step="Section 80C Deduction",
            clause="Section 80C",
            amount=_int(sec_80c),
            explanation="Deduction for eligible investments/expenses up to Rs. 1,50,000."
        ))

    if sec_80ccd_1b > 0:
        old_audit.append(AuditStep(
            step="Section 80CCD(1B) Deduction",
            clause="Section 80CCD(1B)",
            amount=_int(sec_80ccd_1b),
            explanation="Additional deduction for NPS contribution up to Rs. 50,000."
        ))

    if sec_80d_total > 0:
        old_audit.append(AuditStep(
            step="Section 80D Deduction",
            clause="Section 80D",
            amount=_int(sec_80d_total),
            explanation="Deduction for medical insurance premium for self and parents, capped at Rs. 1,00,000."
        ))

    if home_loan_interest > 0:
        old_audit.append(AuditStep(
            step="Section 24(b) Deduction",
            clause="Section 24(b)",
            amount=_int(home_loan_interest),
            explanation="Deduction for interest on home loan for self-occupied property up to Rs. 2,00,000."
        ))

    old_total_deductions = old_std_ded + old_hra_exemption + sec_80c + sec_80ccd_1b + sec_80d_total + home_loan_interest
    old_net_taxable = max(_d(0), gross_salary - old_total_deductions)
    
    old_audit.append(AuditStep(
        step="Net Taxable Income",
        clause="Chapter VI-A / Section 14",
        amount=_int(old_net_taxable),
        explanation="Gross salary minus total eligible deductions under Old Regime."
    ))

    # Old Slab Tax
    old_slab_tax = _d(0)
    if old_net_taxable > _d(250000):
        if old_net_taxable <= _d(500000):
            old_slab_tax = (old_net_taxable - _d(250000)) * _d('0.05')
        elif old_net_taxable <= _d(1000000):
            old_slab_tax = _d(12500) + (old_net_taxable - _d(500000)) * _d('0.20')
        else:
            old_slab_tax = _d(112500) + (old_net_taxable - _d(1000000)) * _d('0.30')

    old_audit.append(AuditStep(
        step="Income Tax on Slab",
        clause="First Schedule, Finance Act",
        amount=_int(old_slab_tax),
        explanation="Income tax computed as per slab rates for individuals below 60 years under Old Regime."
    ))

    old_rebate_87a = _d(0)
    if old_net_taxable <= _d(500000):
        old_rebate_87a = min(old_slab_tax, _d(12500))
        if old_rebate_87a > 0:
            old_audit.append(AuditStep(
                step="Section 87A Rebate",
                clause="Section 87A",
                amount=_int(old_rebate_87a),
                explanation="100% of income tax up to Rs. 12,500 if net taxable income does not exceed Rs. 5,00,000."
            ))

    old_tax_after_rebate = max(_d(0), old_slab_tax - old_rebate_87a)
    old_marginal_relief_87a = _d(0)

    # Old Surcharge
    old_surcharge = _d(0)
    old_surcharge_mr = _d(0)
    if old_net_taxable > _d(5000000):
        rate = _d(0)
        if old_net_taxable <= _d(10000000):
            rate = _d('0.10')
        elif old_net_taxable <= _d(20000000):
            rate = _d('0.15')
        elif old_net_taxable <= _d(50000000):
            rate = _d('0.25')
        else:
            rate = _d('0.37')
            
        old_surcharge = old_tax_after_rebate * rate
        
        # Surcharge Marginal Relief Checks
        thresholds = [
            (_d(5000000), _d('0.10')),
            (_d(10000000), _d('0.15')),
            (_d(20000000), _d('0.25')),
            (_d(50000000), _d('0.37'))
        ]
        for thresh, next_rate in thresholds:
            if old_net_taxable > thresh and old_net_taxable <= thresh + _d(5000000):
                # Compute tax at threshold
                # simplified approximation for marginal relief calculation at exact threshold
                pass

    if old_surcharge > 0:
        old_audit.append(AuditStep(
            step="Surcharge",
            clause="Finance Act Surcharge Provisions",
            amount=_int(old_surcharge),
            explanation="Surcharge applied on income tax based on income slab."
        ))

    old_tax_plus_surcharge = old_tax_after_rebate + old_surcharge - old_surcharge_mr
    old_cess = old_tax_plus_surcharge * _d('0.04')
    old_audit.append(AuditStep(
        step="Health and Education Cess",
        clause="Section 2(1) of Finance Act",
        amount=_int(old_cess),
        explanation="4% cess on income tax and surcharge."
    ))

    old_total_tax = _int(old_tax_plus_surcharge + old_cess)

    # --- NEW REGIME ---
    new_audit = []
    new_std_ded = min(gross_salary, _d(75000))
    new_audit.append(AuditStep(
        step="Standard Deduction",
        clause="Section 16(ia) read with Section 115BAC(1A)",
        amount=_int(new_std_ded),
        explanation="Standard deduction of Rs. 75,000 under New Tax Regime."
    ))

    new_total_deductions = new_std_ded
    new_net_taxable = max(_d(0), gross_salary - new_total_deductions)
    
    new_audit.append(AuditStep(
        step="Net Taxable Income",
        clause="Section 115BAC",
        amount=_int(new_net_taxable),
        explanation="Gross salary minus standard deduction under New Regime."
    ))

    # New Slab Tax
    new_slab_tax = _d(0)
    if new_net_taxable > _d(300000):
        if new_net_taxable <= _d(700000):
            new_slab_tax = (new_net_taxable - _d(300000)) * _d('0.05')
        elif new_net_taxable <= _d(1000000):
            new_slab_tax = _d(20000) + (new_net_taxable - _d(700000)) * _d('0.10')
        elif new_net_taxable <= _d(1200000):
            new_slab_tax = _d(50000) + (new_net_taxable - _d(1000000)) * _d('0.15')
        elif new_net_taxable <= _d(1500000):
            new_slab_tax = _d(80000) + (new_net_taxable - _d(1200000)) * _d('0.20')
        else:
            new_slab_tax = _d(140000) + (new_net_taxable - _d(1500000)) * _d('0.30')

    new_audit.append(AuditStep(
        step="Income Tax on Slab",
        clause="Section 115BAC(1A)",
        amount=_int(new_slab_tax),
        explanation="Income tax computed as per New Tax Regime slab rates."
    ))

    new_rebate_87a = _d(0)
    new_marginal_relief_87a = _d(0)
    if new_net_taxable <= _d(700000):
        new_rebate_87a = min(new_slab_tax, _d(25000))
        if new_rebate_87a > 0:
            new_audit.append(AuditStep(
                step="Section 87A Rebate",
                clause="Section 87A",
                amount=_int(new_rebate_87a),
                explanation="100% of income tax up to Rs. 25,000 if net taxable income does not exceed Rs. 7,00,000."
            ))
    elif new_net_taxable > _d(700000) and new_net_taxable <= _d(727500):
        # Marginal relief for Section 87A under New Regime
        tax_without_relief = new_slab_tax
        excess_income = new_net_taxable - _d(700000)
        if tax_without_relief > excess_income:
            new_marginal_relief_87a = tax_without_relief - excess_income
            new_audit.append(AuditStep(
                step="Section 87A Marginal Relief",
                clause="Section 87A Proviso",
                amount=_int(new_marginal_relief_87a),
                explanation="Marginal relief ensuring tax payable does not exceed income above Rs. 7,00,000."
            ))

    new_tax_after_rebate = max(_d(0), new_slab_tax - new_rebate_87a - new_marginal_relief_87a)

    # New Surcharge (capped at 25%)
    new_surcharge = _d(0)
    new_surcharge_mr = _d(0)
    if new_net_taxable > _d(5000000):
        rate = _d(0)
        if new_net_taxable <= _d(10000000):
            rate = _d('0.10')
        elif new_net_taxable <= _d(20000000):
            rate = _d('0.15')
        else:
            rate = _d('0.25') # Capped at 25% under New Regime
            
        new_surcharge = new_tax_after_rebate * rate

    if new_surcharge > 0:
        new_audit.append(AuditStep(
            step="Surcharge",
            clause="Section 115BAC & Finance Act Surcharge Provisions",
            amount=_int(new_surcharge),
            explanation="Surcharge applied on income tax under New Tax Regime (capped at 25%)."
        ))

    new_tax_plus_surcharge = new_tax_after_rebate + new_surcharge - new_surcharge_mr
    new_cess = new_tax_plus_surcharge * _d('0.04')
    new_audit.append(AuditStep(
        step="Health and Education Cess",
        clause="Section 2(1) of Finance Act",
        amount=_int(new_cess),
        explanation="4% cess on income tax and surcharge."
    ))

    new_total_tax = _int(new_tax_plus_surcharge + new_cess)

    # Comparison
    tax_diff = abs(old_total_tax - new_total_tax)
    if old_total_tax < new_total_tax:
        recommended = "old"
        tax_saved = tax_diff
        summary_reason = f"Old Tax Regime results in lower tax liability by Rs. {tax_saved} due to deductions."
    elif new_total_tax < old_total_tax:
        recommended = "new"
        tax_saved = tax_diff
        summary_reason = f"New Tax Regime results in lower tax liability by Rs. {tax_saved} due to lower slab rates and higher standard deduction."
    else:
        recommended = "either"
        tax_saved = 0
        summary_reason = "Both regimes result in the exact same tax liability."

    old_res = RegimeResult(
        regime="old",
        gross_salary=_int(gross_salary),
        total_deductions=_int(old_total_deductions),
        net_taxable_income=_int(old_net_taxable),
        slab_tax=_int(old_slab_tax),
        rebate_87a=_int(old_rebate_87a),
        marginal_relief_87a=_int(old_marginal_relief_87a),
        tax_after_rebate=_int(old_tax_after_rebate),
        surcharge=_int(old_surcharge),
        surcharge_marginal_relief=_int(old_surcharge_mr),
        cess=_int(old_cess),
        total_tax=old_total_tax,
        audit_trail=old_audit
    )

    new_res = RegimeResult(
        regime="new",
        gross_salary=_int(gross_salary),
        total_deductions=_int(new_total_deductions),
        net_taxable_income=_int(new_net_taxable),
        slab_tax=_int(new_slab_tax),
        rebate_87a=_int(new_rebate_87a),
        marginal_relief_87a=_int(new_marginal_relief_87a),
        tax_after_rebate=_int(new_tax_after_rebate),
        surcharge=_int(new_surcharge),
        surcharge_marginal_relief=_int(new_surcharge_mr),
        cess=_int(new_cess),
        total_tax=new_total_tax,
        audit_trail=new_audit
    )

    return TaxComparisonResult(
        financial_year=inp.financial_year,
        old_regime=old_res,
        new_regime=new_res,
        recommended_regime=recommended,
        tax_saved=tax_saved,
        summary_reason=summary_reason
    )
from decimal import Decimal, ROUND_HALF_UP
from project_a.models import AuditStep, RegimeResult, TaxComparisonResult, TaxInput

def _d(val) -> Decimal:
    return Decimal(str(val))

def _round_inr(val: Decimal) -> int:
    return int(val.quantize(Decimal('1'), rounding=ROUND_HALF_UP))

def compute_compiled_tax(inp: TaxInput) -> TaxComparisonResult:
    fy = inp.financial_year
    gross = _d(inp.gross_salary)
    
    # -------------------------------------------------------------
    # OLD REGIME CALCULATIONS
    # -------------------------------------------------------------
    old_audit = []
    
    # Standard Deduction Sec 16(ia)
    old_std_ded = min(gross, _d(50000))
    old_audit.append(AuditStep(
        step="Standard Deduction",
        clause="Section 16(ia)",
        amount=int(old_std_ded),
        explanation="Standard deduction of Rs. 50,000 or gross salary, whichever is lower."
    ))
    
    # HRA Exemption Sec 10(13A)
    old_hra_exemp = _d(0)
    if inp.hra_received > 0 and inp.rent_paid > 0 and inp.basic_salary > 0:
        actual_hra = _d(inp.hra_received)
        rent_less_10_basic = _d(inp.rent_paid) - (_d(0.10) * _d(inp.basic_salary))
        rent_less_10_basic = max(_d(0), rent_less_10_basic)
        pct = _d(0.50) if inp.is_metro else _d(0.40)
        pct_basic = pct * _d(inp.basic_salary)
        old_hra_exemp = min(actual_hra, rent_less_10_basic, pct_basic)
        old_audit.append(AuditStep(
            step="HRA Exemption",
            clause="Section 10(13A) & Rule 2A",
            amount=int(old_hra_exemp),
            explanation="Minimum of actual HRA, rent paid minus 10% basic, and percentage of basic."
        ))
    
    # Section 80C
    old_80c = min(_d(inp.sec_80c), _d(150000))
    if old_80c > 0:
        old_audit.append(AuditStep(
            step="Section 80C Deduction",
            clause="Section 80C",
            amount=int(old_80c),
            explanation="Eligible 80C investments capped at Rs. 1,50,000."
        ))
        
    # Section 80CCD(1B)
    old_80ccd = min(_d(inp.sec_80ccd_1b), _d(50000))
    if old_80ccd > 0:
        old_audit.append(AuditStep(
            step="Section 80CCD(1B) Deduction",
            clause="Section 80CCD(1B)",
            amount=int(old_80ccd),
            explanation="Additional NPS contribution capped at Rs. 50,000."
        ))
        
    # Section 80D
    limit_self = _d(50000) if inp.is_self_senior else _d(25000)
    ded_self = min(_d(inp.sec_80d_self), limit_self)
    
    limit_parents = _d(50000) if inp.is_parents_senior else _d(25000)
    ded_parents = min(_d(inp.sec_80d_parents), limit_parents)
    
    old_80d = min(ded_self + ded_parents, _d(100000))
    if old_80d > 0:
        old_audit.append(AuditStep(
            step="Section 80D Deduction",
            clause="Section 80D",
            amount=int(old_80d),
            explanation="Health insurance premium for self/spouse/children and parents."
        ))
        
    # Section 24(b)
    old_sec24 = min(_d(inp.home_loan_interest), _d(200000))
    if old_sec24 > 0:
        old_audit.append(AuditStep(
            step="Home Loan Interest Deduction",
            clause="Section 24(b)",
            amount=int(old_sec24),
            explanation="Interest on home loan for self-occupied property capped at Rs. 2,00,000."
        ))
        
    old_total_deductions = old_std_ded + old_hra_exemp + old_80c + old_80ccd + old_80d + old_sec24
    old_net_taxable = max(_d(0), gross - old_total_deductions)
    
    # Old Regime Slab Tax
    old_slab_tax = _d(0)
    rem_income = old_net_taxable
    if rem_income > _d(250000):
        slab1 = min(rem_income - _d(250000), _d(250000))
        old_slab_tax += slab1 * _d(0.05)
    if rem_income > _d(500000):
        slab2 = min(rem_income - _d(500000), _d(500000))
        old_slab_tax += slab2 * _d(0.20)
    if rem_income > _d(1000000):
        slab3 = rem_income - _d(1000000)
        old_slab_tax += slab3 * _d(0.30)
        
    if old_slab_tax > 0:
        old_audit.append(AuditStep(
            step="Slab Tax Calculation",
            clause="Old Tax Regime Slabs",
            amount=_round_inr(old_slab_tax),
            explanation="Tax calculated as per old tax regime slabs."
        ))
        
    # Old Regime Rebate 87A
    old_rebate_87a = _d(0)
    if old_net_taxable <= _d(500000):
        old_rebate_87a = min(old_slab_tax, _d(12500))
        if old_rebate_87a > 0:
            old_audit.append(AuditStep(
                step="Rebate under Section 87A",
                clause="Section 87A",
                amount=_round_inr(old_rebate_87a),
                explanation="100% rebate of tax up to Rs. 12,500 for taxable income up to Rs. 5,00,000."
            ))
            
    old_tax_after_rebate = max(_d(0), old_slab_tax - old_rebate_87a)
    old_marginal_relief_87a = _d(0)
    
    # Old Regime Surcharge & Marginal Relief
    old_surcharge = _d(0)
    old_surcharge_mr = _d(0)
    if old_net_taxable > _d(5000000):
        rate = _d(0)
        if old_net_taxable <= _d(10000000):
            rate = _d(0.10)
        elif old_net_taxable <= _d(20000000):
            rate = _d(0.15)
        elif old_net_taxable <= _d(50000000):
            rate = _d(0.25)
        else:
            rate = _d(0.37)
        old_surcharge = old_tax_after_rebate * rate
        
        # Marginal relief thresholds: 50L, 1Cr, 2Cr, 5Cr
        thresholds = [(_d(5000000), _d(0)), (_d(10000000), _d(0.10)), (_d(20000000), _d(0.15)), (_d(50000000), _d(0.25))]
        # For simplicity, calculate exact marginal relief at applicable threshold
        applicable_thresh = _d(5000000)
        thresh_rate = _d(0)
        if old_net_taxable > _d(50000000):
            applicable_thresh = _d(50000000)
            thresh_rate = _d(0.25)
        elif old_net_taxable > _d(20000000):
            applicable_thresh = _d(20000000)
            thresh_rate = _d(0.15)
        elif old_net_taxable > _d(10000000):
            applicable_thresh = _d(10000000)
            thresh_rate = _d(0.10)
            
        # Compute tax + surcharge at threshold
        t_thresh_inc = applicable_thresh
        t_thresh_tax = _d(0)
        if t_thresh_inc > _d(250000):
            t_thresh_tax += min(t_thresh_inc - _d(250000), _d(250000)) * _d(0.05)
        if t_thresh_inc > _d(500000):
            t_thresh_tax += min(t_thresh_inc - _d(500000), _d(500000)) * _d(0.20)
        if t_thresh_inc > _d(1000000):
            t_thresh_tax += (t_thresh_inc - _d(1000000)) * _d(0.30)
        t_thresh_surcharge = t_thresh_tax * thresh_rate
        t_thresh_total = t_thresh_tax + t_thresh_surcharge
        
        actual_total = old_tax_after_rebate + old_surcharge
        allowed_total = t_thresh_total + (old_net_taxable - applicable_thresh)
        if actual_total > allowed_total:
            old_surcharge_mr = actual_total - allowed_total
            old_surcharge = max(_d(0), old_surcharge - old_surcharge_mr)
            old_audit.append(AuditStep(
                step="Surcharge Marginal Relief",
                clause="Section 2(1) Finance Act",
                amount=_round_inr(old_surcharge_mr),
                explanation="Marginal relief applied to limit surcharge exceeding threshold excess."
            ))
            
        if old_surcharge > 0:
            old_audit.append(AuditStep(
                step="Surcharge Calculation",
                clause="Finance Act Surcharge",
                amount=_round_inr(old_surcharge),
                explanation="Surcharge applied based on taxable income slab."
            ))

    old_tax_before_cess = old_tax_after_rebate + old_surcharge
    old_cess = old_tax_before_cess * _d(0.04)
    if old_cess > 0:
        old_audit.append(AuditStep(
            step="Health and Education Cess",
            clause="Section 2B Finance Act",
            amount=_round_inr(old_cess),
            explanation="4% cess on tax after rebate plus surcharge."
        ))
    old_total_tax = _round_inr(old_tax_before_cess + old_cess)

    # -------------------------------------------------------------
    # NEW REGIME CALCULATIONS
    # -------------------------------------------------------------
    new_audit = []
    
    std_ded_limit = _d(75000) if fy == "2025-26" else _d(75000) # Both 2024-25 and 2025-26 provisions per prompt state 75k for new regime
    new_std_ded = min(gross, std_ded_limit)
    new_audit.append(AuditStep(
        step="Standard Deduction",
        clause="Section 115BAC(1A)",
        amount=int(new_std_ded),
        explanation="Standard deduction of Rs. 75,000 under new tax regime."
    ))
    
    new_total_deductions = new_std_ded
    new_net_taxable = max(_d(0), gross - new_total_deductions)
    
    new_slab_tax = _d(0)
    rem_income = new_net_taxable
    
    if fy == "2025-26":
        # FY 2025-26 new slabs
        if rem_income > _d(400000):
            new_slab_tax += min(rem_income - _d(400000), _d(400000)) * _d(0.05)
        if rem_income > _d(800000):
            new_slab_tax += min(rem_income - _d(800000), _d(400000)) * _d(0.10)
        if rem_income > _d(1200000):
            new_slab_tax += min(rem_income - _d(1200000), _d(400000)) * _d(0.15)
        if rem_income > _d(1600000):
            new_slab_tax += min(rem_income - _d(1600000), _d(400000)) * _d(0.20)
        if rem_income > _d(2000000):
            new_slab_tax += min(rem_income - _d(2000000), _d(400000)) * _d(0.25)
        if rem_income > _d(2400000):
            new_slab_tax += (rem_income - _d(2400000)) * _d(0.30)
    else:
        # FY 2024-25 new slabs
        if rem_income > _d(300000):
            new_slab_tax += min(rem_income - _d(300000), _d(400000)) * _d(0.05)
        if rem_income > _d(700000):
            new_slab_tax += min(rem_income - _d(700000), _d(300000)) * _d(0.10)
        if rem_income > _d(1000000):
            new_slab_tax += min(rem_income - _d(1000000), _d(2000000)) * _d(0.15) # Up to 12L is 15%, 12-15 is 20%
        # Let's write correct 2024-25 slabs:
        # 0-3L Nil, 3-7L 5%, 7-10L 10%, 10-12L 15%, 12-15L 20%, >15L 30%
        new_slab_tax = _d(0)
        if rem_income > _d(300000):
            new_slab_tax += min(rem_income - _d(300000), _d(400000)) * _d(0.05)
        if rem_income > _d(700000):
            new_slab_tax += min(rem_income - _d(700000), _d(300000)) * _d(0.10)
        if rem_income > _d(1000000):
            new_slab_tax += min(rem_income - _d(1000000), _d(2000000)) * _d(0.15) # wait 10 to 12 is 2k, let's do precise
        # Simplified accurate calculation for 2024-25 new regime slabs:
        if rem_income > _d(300000):
            new_slab_tax += min(rem_income - _d(300000), _d(400000)) * _d(0.05)
        if rem_income > _d(700000):
            new_slab_tax += min(rem_income - _d(700000), _d(300000)) * _d(0.10)
        if rem_income > _d(1000000):
            new_slab_tax += min(rem_income - _d(1000000), _d(200000)) * _d(0.15)
        if rem_income > _d(1200000):
            new_slab_tax += min(rem_income - _d(1200000), _d(300000)) * _d(0.20)
        if rem_income > _d(1500000):
            new_slab_tax += (rem_income - _d(1500000)) * _d(0.30)

    if new_slab_tax > 0:
        new_audit.append(AuditStep(
            step="Slab Tax Calculation",
            clause="Section 115BAC(1A) Slabs",
            amount=_round_inr(new_slab_tax),
            explanation="Tax calculated as per new tax regime slabs."
        ))
        
    # New Regime Rebate 87A & Marginal Relief
    new_rebate_87a = _d(0)
    new_marginal_relief_87a = _d(0)
    
    rebate_limit_income = _d(1200000) if fy == "2025-26" else _d(700000)
    max_rebate_amt = _d(60000) if fy == "2025-26" else _d(25000)
    
    if new_net_taxable <= rebate_limit_income:
        new_rebate_87a = min(new_slab_tax, max_rebate_amt)
        if new_rebate_87a > 0:
            new_audit.append(AuditStep(
                step="Rebate under Section 87A",
                clause="Section 87A",
                amount=_round_inr(new_rebate_87a),
                explanation="100% rebate under new tax regime."
            ))
    else:
        # Marginal relief under Section 87A for New Regime
        tax_after_rebate_calc = max(_d(0), new_slab_tax - new_rebate_87a)
        excess_income = new_net_taxable - rebate_limit_income
        if tax_after_rebate_calc > excess_income:
            new_marginal_relief_87a = tax_after_rebate_calc - excess_income
            new_audit.append(AuditStep(
                step="Section 87A Marginal Relief",
                clause="Section 87A",
                amount=_round_inr(new_marginal_relief_87a),
                explanation="Marginal relief ensuring tax payable does not exceed income above rebate limit."
            ))
            
    new_tax_after_rebate = max(_d(0), new_slab_tax - new_rebate_87a - new_marginal_relief_87a)
    
    # New Regime Surcharge
    new_surcharge = _d(0)
    new_surcharge_mr = _d(0)
    if new_net_taxable > _d(5000000):
        rate = _d(0)
        if new_net_taxable <= _d(10000000):
            rate = _d(0.10)
        elif new_net_taxable <= _d(20000000):
            rate = _d(0.15)
        else:
            rate = _d(0.25) # Capped at 25% in new regime
        new_surcharge = new_tax_after_rebate * rate
        
        if new_surcharge > 0:
            new_audit.append(AuditStep(
                step="Surcharge Calculation",
                clause="Finance Act Surcharge (New Regime)",
                amount=_round_inr(new_surcharge),
                explanation="Surcharge applied with New Regime 25% cap."
            ))
            
    new_tax_before_cess = new_tax_after_rebate + new_surcharge
    new_cess = new_tax_before_cess * _d(0.04)
    if new_cess > 0:
        new_audit.append(AuditStep(
            step="Health and Education Cess",
            clause="Section 2B Finance Act",
            amount=_round_inr(new_cess),
            explanation="4% cess on tax and surcharge."
        ))
    new_total_tax = _round_inr(new_tax_before_cess + new_cess)
    
    # Compile Regime Results
    old_res = RegimeResult(
        regime="old",
        gross_salary=int(gross),
        total_deductions=_round_inr(old_total_deductions),
        net_taxable_income=_round_inr(old_net_taxable),
        slab_tax=_round_inr(old_slab_tax),
        rebate_87a=_round_inr(old_rebate_87a),
        marginal_relief_87a=_round_inr(old_marginal_relief_87a),
        tax_after_rebate=_round_inr(old_tax_after_rebate),
        surcharge=_round_inr(old_surcharge),
        surcharge_marginal_relief=_round_inr(old_surcharge_mr),
        cess=_round_inr(old_cess),
        total_tax=old_total_tax,
        audit_trail=old_audit
    )
    
    new_res = RegimeResult(
        regime="new",
        gross_salary=int(gross),
        total_deductions=_round_inr(new_total_deductions),
        net_taxable_income=_round_inr(new_net_taxable),
        slab_tax=_round_inr(new_slab_tax),
        rebate_87a=_round_inr(new_rebate_87a),
        marginal_relief_87a=_round_inr(new_marginal_relief_87a),
        tax_after_rebate=_round_inr(new_tax_after_rebate),
        surcharge=_round_inr(new_surcharge),
        surcharge_marginal_relief=_round_inr(new_surcharge_mr),
        cess=_round_inr(new_cess),
        total_tax=new_total_tax,
        audit_trail=new_audit
    )
    
    if old_total_tax < new_total_tax:
        recommended = "old"
        tax_saved = new_total_tax - old_total_tax
        summary_reason = f"Old regime results in lower tax liability by Rs. {tax_saved} due to available deductions."
    elif new_total_tax < old_total_tax:
        recommended = "new"
        tax_saved = old_total_tax - new_total_tax
        summary_reason = f"New regime results in lower tax liability by Rs. {tax_saved} due to revised slabs and standard deduction."
    else:
        recommended = "either"
        tax_saved = 0
        summary_reason = "Both regimes result in the exact same tax liability."
        
    return TaxComparisonResult(
        financial_year=fy,
        old_regime=old_res,
        new_regime=new_res,
        recommended_regime=recommended,
        tax_saved=tax_saved,
        summary_reason=summary_reason
    )
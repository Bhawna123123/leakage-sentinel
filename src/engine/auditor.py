# import pandas as pd
# from datetime import datetime
# from src.agents.extractor import ContractSchema

# def run_reconciliation_audit(df_roster: pd.DataFrame, df_invoice: pd.DataFrame, rules: ContractSchema):
#     df_roster = df_roster.copy()
#     df_invoice = df_invoice.copy()

#     df_roster.columns = df_roster.columns.str.strip()
#     df_invoice.columns = df_invoice.columns.str.strip()
    
#     exceptions = []
#     total_leakage = 0.0
#     total_penalty = 0.0
    
#     # Build lookup dictionary of {role_title: {"rate": float, "clause": str}}
#     role_rate_map = {
#         r.standard_role_title.strip().lower(): {
#             "rate": float(r.contracted_hourly_rate),
#             "clause": r.source_clause_excerpt
#         }
#         for r in rules.billing_rules
#     }
#     default_rule = {
#         "rate": float(rules.billing_rules[0].contracted_hourly_rate) if rules.billing_rules else 0.0,
#         "clause": rules.billing_rules[0].source_clause_excerpt if rules.billing_rules else ""
#     }

#     allowed_hours_window = rules.offboarding_slas.system_access_revocation_window_hours
#     daily_penalty = float(rules.offboarding_slas.daily_non_compliance_penalty_amount)

#     # --- AUDIT CHECK 1: Multi-Role Rate Verification & Unapproved Resources ---
#     for _, row in df_invoice.iterrows():
#         emp_id = str(row['Employee_ID']).strip()
#         billed_rate = float(row['Billed_Hourly_Rate'])
#         hours = float(row['Hours_Billed'])
        
#         roster_match = df_roster[df_roster['Employee_ID'].astype(str).str.strip() == emp_id]
        
#         if roster_match.empty:
#             leak = float(row['Total_Charged'])
#             total_leakage += leak
#             inv_role = str(row['Role']).strip() if 'Role' in row and pd.notna(row['Role']) else ""
#             matched_inv_rule = role_rate_map.get(inv_role.lower(), default_rule)
#             exceptions.append({
#                 "type": "Unapproved Resource Billing",
#                 "resource": f"{row['Name']} ({emp_id})",
#                 "role": inv_role or "Unlisted",
#                 "impact": leak,
#                 "details": f"Actively billed {hours:g} hours on invoice, but missing from approved HR roster.",
#                 "contract_clause": matched_inv_rule["clause"] or "Standard Approved Roster & Billing Schedule"
#             })
#         else:
#             emp_role = str(roster_match.iloc[0]['Role']).strip() if 'Role' in roster_match.columns else "Standard"
#             matched_rule = role_rate_map.get(emp_role.lower(), default_rule)
#             target_rate = float(matched_rule["rate"])
            
#             if billed_rate > target_rate:
#                 rate_delta = billed_rate - target_rate
#                 variance_leak = hours * rate_delta
#                 total_leakage += variance_leak
#                 exceptions.append({
#                     "type": "Contractual Rate Variance",
#                     "resource": f"{row['Name']} ({emp_id})",
#                     "role": emp_role,
#                     "impact": variance_leak,
#                     "details": f"Role '{emp_role}' billed at ${billed_rate:,.2f}/hr, exceeding contracted cap of ${target_rate:,.2f}/hr.",
#                     "contract_clause": matched_rule["clause"]
#                 })

#     # --- AUDIT CHECK 2: SLA Security Access Breaches ---
#     for _, row in df_roster.iterrows():
#         offboard_str = str(row['Offboard_Date']).strip()
#         deact_str = str(row['Access_Deactivation_Date']).strip()
#         emp_role = str(row['Role']).strip() if 'Role' in row else "Standard"
        
#         if offboard_str.lower() not in ["active", "nan", "none", ""] and deact_str.lower() not in ["active", "nan", "none", ""]:
#             offboard = datetime.strptime(offboard_str, "%Y-%m-%d")
#             deactivation = datetime.strptime(deact_str, "%Y-%m-%d")
            
#             days_active = (deactivation - offboard).days
#             grace_days = int(allowed_hours_window // 24)
            
#             if days_active > grace_days and daily_penalty > 0:
#                 penalty_days = days_active - grace_days
#                 calculated_fine = penalty_days * daily_penalty
#                 total_penalty += calculated_fine
#                 exceptions.append({
#                     "type": "Security SLA Access Breach",
#                     "resource": f"{row['Name']} ({str(row['Employee_ID']).strip()})",
#                     "role": emp_role,
#                     "impact": calculated_fine,
#                     "details": f"Access keys left active for {days_active} days, breaching the {allowed_hours_window}-hr window by {penalty_days} days.",
#                     "contract_clause": rules.offboarding_slas.source_clause_excerpt
#                 })
                
#     return {
#         "exceptions": exceptions,
#         "total_leakage": total_leakage,
#         "total_penalty": total_penalty,
#         "total_risk_mitigated": total_leakage + total_penalty
#     }

import pandas as pd
from datetime import datetime
from src.agents.extractor import ContractSchema

def run_reconciliation_audit(df_roster: pd.DataFrame, df_invoice: pd.DataFrame, rules: ContractSchema):
    df_roster = df_roster.copy()
    df_invoice = df_invoice.copy()

    df_roster.columns = df_roster.columns.str.strip()
    df_invoice.columns = df_invoice.columns.str.strip()
    
    exceptions = []
    total_leakage = 0.0
    total_penalty = 0.0
    
    # Build lookup dictionary of {role_title: {"rate": float, "clause": str}}
    role_rate_map = {
        r.standard_role_title.strip().lower(): {
            "rate": float(r.contracted_hourly_rate),
            "clause": r.source_clause_excerpt
        }
        for r in rules.billing_rules
    }
    default_rule = {
        "rate": float(rules.billing_rules[0].contracted_hourly_rate) if rules.billing_rules else 0.0,
        "clause": rules.billing_rules[0].source_clause_excerpt if rules.billing_rules else ""
    }

    allowed_hours_window = rules.offboarding_slas.system_access_revocation_window_hours
    daily_penalty = float(rules.offboarding_slas.daily_non_compliance_penalty_amount)

    # --- AUDIT CHECK 1: Multi-Role Rate Verification & Unapproved Resources ---
    for _, row in df_invoice.iterrows():
        emp_id = str(row['Employee_ID']).strip()
        billed_rate = float(row['Billed_Hourly_Rate'])
        hours = float(row['Hours_Billed'])
        
        # Tag with exact source invoice filename if multiple invoices were uploaded
        inv_tag = f" [{str(row['Source_Invoice']).strip()}]" if 'Source_Invoice' in row and pd.notna(row['Source_Invoice']) else ""
        
        roster_match = df_roster[df_roster['Employee_ID'].astype(str).str.strip() == emp_id]
        
        if roster_match.empty:
            leak = float(row['Total_Charged'])
            total_leakage += leak
            inv_role = str(row['Role']).strip() if 'Role' in row and pd.notna(row['Role']) else ""
            matched_inv_rule = role_rate_map.get(inv_role.lower(), default_rule)
            exceptions.append({
                "type": "Unapproved Resource Billing",
                "resource": f"{row['Name']} ({emp_id})",
                "role": inv_role or "Unlisted",
                "impact": leak,
                "details": f"Actively billed {hours:g} hours on invoice{inv_tag}, but missing from approved HR roster.",
                "contract_clause": matched_inv_rule["clause"] or "Standard Approved Roster & Billing Schedule"
            })
        else:
            emp_role = str(roster_match.iloc[0]['Role']).strip() if 'Role' in roster_match.columns else "Standard"
            matched_rule = role_rate_map.get(emp_role.lower(), default_rule)
            target_rate = float(matched_rule["rate"])
            
            if billed_rate > target_rate:
                rate_delta = billed_rate - target_rate
                variance_leak = hours * rate_delta
                total_leakage += variance_leak
                exceptions.append({
                    "type": "Contractual Rate Variance",
                    "resource": f"{row['Name']} ({emp_id})",
                    "role": emp_role,
                    "impact": variance_leak,
                    "details": f"Role '{emp_role}' billed at ${billed_rate:,.2f}/hr on invoice{inv_tag}, exceeding contracted cap of ${target_rate:,.2f}/hr.",
                    "contract_clause": matched_rule["clause"]
                })

    # --- AUDIT CHECK 2: SLA Security Access Breaches (Checked once against shared HR Roster) ---
    for _, row in df_roster.iterrows():
        offboard_str = str(row['Offboard_Date']).strip()
        deact_str = str(row['Access_Deactivation_Date']).strip()
        emp_role = str(row['Role']).strip() if 'Role' in row else "Standard"
        
        if offboard_str.lower() not in ["active", "nan", "none", ""] and deact_str.lower() not in ["active", "nan", "none", ""]:
            offboard = datetime.strptime(offboard_str, "%Y-%m-%d")
            deactivation = datetime.strptime(deact_str, "%Y-%m-%d")
            
            days_active = (deactivation - offboard).days
            grace_days = int(allowed_hours_window // 24)
            
            if days_active > grace_days and daily_penalty > 0:
                penalty_days = days_active - grace_days
                calculated_fine = penalty_days * daily_penalty
                total_penalty += calculated_fine
                exceptions.append({
                    "type": "Security SLA Access Breach",
                    "resource": f"{row['Name']} ({str(row['Employee_ID']).strip()})",
                    "role": emp_role,
                    "impact": calculated_fine,
                    "details": f"Access keys left active for {days_active} days, breaching the {allowed_hours_window}-hr window by {penalty_days} days.",
                    "contract_clause": rules.offboarding_slas.source_clause_excerpt
                })
                
    return {
        "exceptions": exceptions,
        "total_leakage": total_leakage,
        "total_penalty": total_penalty,
        "total_risk_mitigated": total_leakage + total_penalty
    }

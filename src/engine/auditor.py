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

    # --- AUDIT CHECK 1: Roster Status, Post-Offboarding Dates & Multi-Role Rate Verification ---
    for _, row in df_invoice.iterrows():
        emp_id = str(row['Employee_ID']).strip()
        billed_rate = float(row['Billed_Hourly_Rate'])
        hours = float(row['Hours_Billed'])
        total_charged = float(row['Total_Charged'])

        inv_tag = f" [{str(row['Source_Invoice']).strip()}]" if 'Source_Invoice' in row and pd.notna(row['Source_Invoice']) else ""
        roster_match = df_roster[df_roster['Employee_ID'].astype(str).str.strip() == emp_id]

        if roster_match.empty:
            total_leakage += total_charged
            inv_role = str(row['Role']).strip() if 'Role' in row and pd.notna(row['Role']) else ""
            matched_inv_rule = role_rate_map.get(inv_role.lower(), default_rule)
            exceptions.append({
                "type": "Unapproved Resource Billing",
                "resource": f"{row['Name']} ({emp_id})",
                "role": inv_role or "Unlisted",
                "impact": total_charged,
                "details": f"Actively billed {hours:g} hours on invoice{inv_tag}, but missing from approved HR roster.",
                "contract_clause": matched_inv_rule["clause"] or "Standard Approved Roster & Billing Schedule"
            })
            continue

        r_row = roster_match.iloc[0]
        emp_role = str(r_row['Role']).strip() if 'Role' in roster_match.columns else "Standard"
        matched_rule = role_rate_map.get(emp_role.lower(), default_rule)
        target_rate = float(matched_rule["rate"])
        sla_clause = rules.offboarding_slas.source_clause_excerpt or matched_rule["clause"]

        # Check if resource is deactivated / offboarded in HR roster
        offboard_raw = str(r_row.get('Offboard_Date', '')).strip()
        is_offboarded = offboard_raw.lower() not in ["active", "nan", "none", ""]

        billable_hours_for_rate_check = hours

        if is_offboarded:
            offboard_dt = pd.to_datetime(offboard_raw, errors="coerce")
            bill_start_raw = str(row.get('Billing_Start_Date', '')).strip() if 'Billing_Start_Date' in row else ""
            bill_end_raw = str(row.get('Billing_End_Date', '')).strip() if 'Billing_End_Date' in row else ""
            bill_start_dt = pd.to_datetime(bill_start_raw, errors="coerce") if bill_start_raw and bill_start_raw.lower() != "nan" else pd.NaT
            bill_end_dt = pd.to_datetime(bill_end_raw, errors="coerce") if bill_end_raw and bill_end_raw.lower() != "nan" else pd.NaT

            # Case A: Invoice billing period starts AFTER Offboard_Date -> 100% Post-Offboarding Billing
            if pd.notna(offboard_dt) and pd.notna(bill_start_dt) and bill_start_dt > offboard_dt:
                total_leakage += total_charged
                end_label = bill_end_dt.strftime('%Y-%m-%d') if pd.notna(bill_end_dt) else "cycle end"
                exceptions.append({
                    "type": "Post-Offboarding Resource Billing",
                    "resource": f"{row['Name']} ({emp_id})",
                    "role": emp_role,
                    "impact": round(total_charged, 2),
                    "details": f"Billed {hours:g} hrs for {bill_start_dt.strftime('%Y-%m-%d')} to {end_label} on invoice{inv_tag} after offboarding on {offboard_dt.strftime('%Y-%m-%d')}.",
                    "contract_clause": sla_clause
                })
                continue

            # Case B: Invoice billing period overlaps Offboard_Date -> Prorate max allowable business hours (8 hrs/day)
            elif pd.notna(offboard_dt) and pd.notna(bill_start_dt) and pd.notna(bill_end_dt) and bill_start_dt <= offboard_dt < bill_end_dt:
                valid_days = len(pd.bdate_range(bill_start_dt, offboard_dt))
                max_allowed_hours = valid_days * 8.0
                if hours > max_allowed_hours:
                    excess_hours = hours - max_allowed_hours
                    effective_rate = min(billed_rate, target_rate) if target_rate > 0 else billed_rate
                    post_offboard_leak = round(excess_hours * effective_rate, 2)
                    total_leakage += post_offboard_leak
                    exceptions.append({
                        "type": "Post-Offboarding Resource Billing",
                        "resource": f"{row['Name']} ({emp_id})",
                        "role": emp_role,
                        "impact": post_offboard_leak,
                        "details": f"Offboarded {offboard_dt.strftime('%Y-%m-%d')} ({valid_days} valid workdays = max {max_allowed_hours:g} hrs), but billed {hours:g} hrs through {bill_end_dt.strftime('%Y-%m-%d')} on invoice{inv_tag} ({excess_hours:g} post-offboarding hrs).",
                        "contract_clause": sla_clause
                    })
                    billable_hours_for_rate_check = max_allowed_hours

            # Case C: Flat invoice without billing dates, but resource has an Offboard_Date in roster
            elif pd.isna(bill_start_dt) and hours > 0:
                total_leakage += total_charged
                exceptions.append({
                    "type": "Post-Offboarding Resource Billing",
                    "resource": f"{row['Name']} ({emp_id})",
                    "role": emp_role,
                    "impact": round(total_charged, 2),
                    "details": f"Deactivated on {offboard_raw}, yet billed {hours:g} hrs (${total_charged:,.2f}) on invoice{inv_tag} with no valid pre-offboarding date range.",
                    "contract_clause": sla_clause
                })
                continue

        # Check Contractual Rate Variance on eligible active hours
        if billed_rate > target_rate and billable_hours_for_rate_check > 0:
            rate_delta = billed_rate - target_rate
            variance_leak = round(billable_hours_for_rate_check * rate_delta, 2)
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
    if "Offboard_Date" in df_roster.columns and "Access_Deactivation_Date" in df_roster.columns:
        for _, row in df_roster.iterrows():
            offboard_str = str(row.get("Offboard_Date", "")).strip()
            deact_str = str(row.get("Access_Deactivation_Date", "")).strip()
            emp_role = str(row.get("Role", "Standard")).strip()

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

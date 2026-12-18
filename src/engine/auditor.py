import pandas as pd
from datetime import datetime, date
from src.agents.extractor import ContractSchema

def _resolve_project_rule(project_name: str, project_map: dict, fallback_proj):
    key = project_name.strip().lower()
    if key in project_map:
        return project_map[key]
    for p_key, p_rule in project_map.items():
        if key and (key in p_key or p_key in key):
            return p_rule
    return project_map.get("general / msa", fallback_proj)

def run_reconciliation_audit(
    df_roster: pd.DataFrame,
    df_invoice: pd.DataFrame,
    rules: ContractSchema,
    period_start: date = None,
    period_end: date = None,
):
    df_roster = df_roster.copy()
    df_invoice = df_invoice.copy()

    df_roster.columns = df_roster.columns.str.strip()
    df_invoice.columns = df_invoice.columns.str.strip()

    exceptions = []
    total_leakage = 0.0
    total_penalty = 0.0

    # Build lookup by project_name -> {role_map, slas}
    project_map = {}
    for p in rules.projects:
        r_map = {
            r.standard_role_title.strip().lower(): {
                "rate": float(r.contracted_hourly_rate),
                "clause": r.source_clause_excerpt,
            }
            for r in p.billing_rules
        }
        project_map[p.project_name.strip().lower()] = {
            "project_name": p.project_name,
            "role_map": r_map,
            "slas": p.offboarding_slas,
        }

    fallback_proj = next(iter(project_map.values()), {
        "project_name": "General / MSA",
        "role_map": {},
        "slas": rules.offboarding_slas,
    })

    p_start_ts = pd.to_datetime(period_start) if period_start else pd.NaT
    p_end_ts = pd.to_datetime(period_end) if period_end else pd.NaT

    # --- AUDIT CHECK 1: Billing Period, Project Assignment, Offboarding & Multi-Project Rate Caps ---
    for _, row in df_invoice.iterrows():
        emp_id = str(row["Employee_ID"]).strip()
        billed_rate = float(row["Billed_Hourly_Rate"])
        hours = float(row["Hours_Billed"])
        total_charged = float(row["Total_Charged"])
        inv_proj = str(row.get("Project", "General / MSA")).strip() or "General / MSA"
        inv_tag = f" [{str(row['Source_Invoice']).strip()}]" if "Source_Invoice" in row and pd.notna(row["Source_Invoice"]) else ""

        proj_ctx = _resolve_project_rule(inv_proj, project_map, fallback_proj)
        role_rate_map = proj_ctx["role_map"]
        sla_clause = proj_ctx["slas"].source_clause_excerpt

        # 1A. Out-of-Period Billing Check
        bill_start_raw = str(row.get("Billing_Start_Date", "")).strip() if "Billing_Start_Date" in row else ""
        bill_end_raw = str(row.get("Billing_End_Date", "")).strip() if "Billing_End_Date" in row else ""
        bill_start_dt = pd.to_datetime(bill_start_raw, errors="coerce") if bill_start_raw and bill_start_raw.lower() != "nan" else pd.NaT
        bill_end_dt = pd.to_datetime(bill_end_raw, errors="coerce") if bill_end_raw and bill_end_raw.lower() != "nan" else pd.NaT

        if pd.notna(p_start_ts) and pd.notna(p_end_ts) and pd.notna(bill_start_dt):
            if bill_start_dt > p_end_ts or (pd.notna(bill_end_dt) and bill_end_dt < p_start_ts):
                total_leakage += total_charged
                exceptions.append({
                    "type": "Out-of-Period Billing",
                    "project": inv_proj,
                    "resource": f"{row['Name']} ({emp_id})",
                    "role": str(row.get("Role", "Standard")).strip(),
                    "impact": round(total_charged, 2),
                    "details": f"[{inv_proj}] Billed for {bill_start_dt.strftime('%Y-%m-%d')} to {bill_end_dt.strftime('%Y-%m-%d') if pd.notna(bill_end_dt) else 'N/A'} on invoice{inv_tag}, outside selected audit window ({p_start_ts.strftime('%Y-%m-%d')} to {p_end_ts.strftime('%Y-%m-%d')}).",
                    "contract_clause": "Invoices must strictly reflect services rendered within the approved monthly billing period.",
                })
                continue

        # 1B. Match HR Roster (Employee_ID + Project authorization)
        emp_matches = df_roster[df_roster["Employee_ID"].astype(str).str.strip() == emp_id]
        if emp_matches.empty:
            total_leakage += total_charged
            inv_role = str(row.get("Role", "")).strip()
            matched_inv_rule = role_rate_map.get(inv_role.lower(), {"clause": ""})
            exceptions.append({
                "type": "Unapproved Resource Billing",
                "project": inv_proj,
                "resource": f"{row['Name']} ({emp_id})",
                "role": inv_role or "Unlisted",
                "impact": round(total_charged, 2),
                "details": f"[{inv_proj}] Actively billed {hours:g} hours on invoice{inv_tag}, but missing from approved client roster.",
                "contract_clause": matched_inv_rule.get("clause") or "Standard Approved Roster & Billing Schedule",
            })
            continue

        # Check if employee is assigned to this specific project (when Project column is populated)
        proj_matches = emp_matches[
            emp_matches["Project"].astype(str).str.strip().str.lower().isin([inv_proj.lower(), "general / msa"])
        ] if "Project" in emp_matches.columns else emp_matches

        if proj_matches.empty and inv_proj.lower() != "general / msa":
            assigned_projs = ", ".join(emp_matches["Project"].astype(str).unique())
            total_leakage += total_charged
            exceptions.append({
                "type": "Cross-Project Misbilling",
                "project": inv_proj,
                "resource": f"{row['Name']} ({emp_id})",
                "role": str(emp_matches.iloc[0].get("Role", "Standard")).strip(),
                "impact": round(total_charged, 2),
                "details": f"[{inv_proj}] Billed {hours:g} hrs (${total_charged:,.2f}) on invoice{inv_tag}, but resource is only authorized for: {assigned_projs}.",
                "contract_clause": sla_clause or "SOW Resource Assignment Schedule",
            })
            continue

        r_row = proj_matches.iloc[0] if not proj_matches.empty else emp_matches.iloc[0]
        emp_role = str(r_row.get("Role", "Standard")).strip()
        matched_rule = role_rate_map.get(emp_role.lower())
        target_rate = float(matched_rule["rate"]) if matched_rule else billed_rate

        # 1C. Post-Offboarding Billing Validation
        offboard_raw = str(r_row.get("Offboard_Date", "")).strip()
        is_offboarded = offboard_raw.lower() not in ["active", "nan", "none", ""]
        billable_hours_for_rate_check = hours

        if is_offboarded:
            offboard_dt = pd.to_datetime(offboard_raw, errors="coerce")
            if pd.notna(offboard_dt) and pd.notna(bill_start_dt) and bill_start_dt > offboard_dt:
                total_leakage += total_charged
                exceptions.append({
                    "type": "Post-Offboarding Resource Billing",
                    "project": inv_proj,
                    "resource": f"{row['Name']} ({emp_id})",
                    "role": emp_role,
                    "impact": round(total_charged, 2),
                    "details": f"[{inv_proj}] Billed {hours:g} hrs starting {bill_start_dt.strftime('%Y-%m-%d')} on invoice{inv_tag} after offboarding on {offboard_dt.strftime('%Y-%m-%d')}.",
                    "contract_clause": sla_clause,
                })
                continue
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
                        "project": inv_proj,
                        "resource": f"{row['Name']} ({emp_id})",
                        "role": emp_role,
                        "impact": post_offboard_leak,
                        "details": f"[{inv_proj}] Offboarded {offboard_dt.strftime('%Y-%m-%d')} ({valid_days} valid workdays = max {max_allowed_hours:g} hrs), but billed {hours:g} hrs through {bill_end_dt.strftime('%Y-%m-%d')}.",
                        "contract_clause": sla_clause,
                    })
                    billable_hours_for_rate_check = max_allowed_hours
            elif pd.isna(bill_start_dt) and hours > 0:
                total_leakage += total_charged
                exceptions.append({
                    "type": "Post-Offboarding Resource Billing",
                    "project": inv_proj,
                    "resource": f"{row['Name']} ({emp_id})",
                    "role": emp_role,
                    "impact": round(total_charged, 2),
                    "details": f"[{inv_proj}] Deactivated on {offboard_raw}, yet billed {hours:g} hrs (${total_charged:,.2f}) on invoice{inv_tag}.",
                    "contract_clause": sla_clause,
                })
                continue

        # 1D. Project-Specific Contractual Rate Cap Check
        if matched_rule and billed_rate > target_rate and billable_hours_for_rate_check > 0:
            rate_delta = billed_rate - target_rate
            variance_leak = round(billable_hours_for_rate_check * rate_delta, 2)
            total_leakage += variance_leak
            exceptions.append({
                "type": "Contractual Rate Variance",
                "project": inv_proj,
                "resource": f"{row['Name']} ({emp_id})",
                "role": emp_role,
                "impact": variance_leak,
                "details": f"[{inv_proj}] Role '{emp_role}' billed at ${billed_rate:,.2f}/hr on invoice{inv_tag}, exceeding SOW cap of ${target_rate:,.2f}/hr.",
                "contract_clause": matched_rule["clause"],
            })

    # --- AUDIT CHECK 2: Period-Scoped & Project-Specific SLA Security Access Breaches ---
    if "Offboard_Date" in df_roster.columns:
        seen_sla_keys = set()
        for _, row in df_roster.iterrows():
            emp_id = str(row.get("Employee_ID", "")).strip()
            r_proj = str(row.get("Project", "General / MSA")).strip() or "General / MSA"
            sla_key = (emp_id, r_proj.lower())
            if sla_key in seen_sla_keys:
                continue
            seen_sla_keys.add(sla_key)

            offboard_str = str(row.get("Offboard_Date", "")).strip()
            if offboard_str.lower() in ["active", "nan", "none", ""]:
                continue

            offboard_dt = pd.to_datetime(offboard_str, errors="coerce")
            if pd.isna(offboard_dt):
                continue

            deact_str = str(row.get("Access_Deactivation_Date", "")).strip() if "Access_Deactivation_Date" in row else ""
            is_still_active = deact_str.lower() in ["active", "pending", "nan", "none", ""]

            # If still unrevoked, measure exposure through period_end (or today)
            if is_still_active:
                deact_dt = p_end_ts if pd.notna(p_end_ts) else pd.Timestamp.today().normalize()
                deact_label = f"still active as of {deact_dt.strftime('%Y-%m-%d')}"
            else:
                deact_dt = pd.to_datetime(deact_str, errors="coerce")
                if pd.isna(deact_dt):
                    continue
                deact_label = f"revoked on {deact_dt.strftime('%Y-%m-%d')}"

            # Scope to the selected audit billing period so prior closed months are not re-flagged
            if pd.notna(p_start_ts) and pd.notna(p_end_ts):
                if offboard_dt > p_end_ts or deact_dt < p_start_ts:
                    continue

            proj_ctx = _resolve_project_rule(r_proj, project_map, fallback_proj)
            allowed_hours_window = proj_ctx["slas"].system_access_revocation_window_hours
            daily_penalty = float(proj_ctx["slas"].daily_non_compliance_penalty_amount)
            emp_role = str(row.get("Role", "Standard")).strip()

            days_active = max(0, (deact_dt - offboard_dt).days)
            grace_days = int(allowed_hours_window // 24)

            if days_active > grace_days and daily_penalty > 0:
                penalty_days = days_active - grace_days
                calculated_fine = round(penalty_days * daily_penalty, 2)
                total_penalty += calculated_fine
                exceptions.append({
                    "type": "Security SLA Access Breach",
                    "project": r_proj,
                    "resource": f"{row['Name']} ({emp_id})",
                    "role": emp_role,
                    "impact": calculated_fine,
                    "details": f"[{r_proj}] Offboarded {offboard_dt.strftime('%Y-%m-%d')} ({deact_label}) — active for {days_active} days, breaching the {allowed_hours_window}-hr SOW window by {penalty_days} days.",
                    "contract_clause": proj_ctx["slas"].source_clause_excerpt,
                })

    return {
        "exceptions": exceptions,
        "total_leakage": total_leakage,
        "total_penalty": total_penalty,
        "total_risk_mitigated": total_leakage + total_penalty,
    }
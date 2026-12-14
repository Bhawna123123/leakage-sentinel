import re
import pandas as pd
import streamlit as st
import altair as alt


def build_corrected_invoice_df(df_invoice: pd.DataFrame, audit_results: dict, exception_states: dict, extracted_rules) -> pd.DataFrame:
    """Builds the adjusted Accounts Payable CSV reflecting mitigated rate caps, unapproved shadow exclusions, and post-offboarding deductions."""
    df_out = df_invoice.copy()

    if "Invoice_ID" not in df_out.columns:
        if "Source_Invoice" in df_out.columns:
            df_out.insert(0, "Invoice_ID", df_out["Source_Invoice"].astype(str))
        else:
            df_out.insert(0, "Invoice_ID", [f"INV-{i:03d}" for i in range(1, len(df_out) + 1)])

    role_cap_map = {
        r.standard_role_title.strip().lower(): float(r.contracted_hourly_rate)
        for r in extracted_rules.billing_rules
    }

    # Index mitigated billing exceptions by Employee_ID
    mitigated_by_emp = {}
    waived_by_emp = set()
    for idx, exc in enumerate(audit_results.get("exceptions", []), start=1):
        exc_type = exc.get("type", "")
        if "SLA" in exc_type:
            continue
        state_obj = exception_states.get(idx) or exception_states.get(str(idx)) or {}
        stage = state_obj.get("stage", "NEW") if isinstance(state_obj, dict) else "NEW"

        res_str = str(exc.get("resource", ""))
        emp_id = res_str.split("(")[-1].rstrip(")").strip() if "(" in res_str else res_str.strip()

        if stage == "MITIGATED":
            mitigated_by_emp.setdefault(emp_id, []).append(exc)
        elif stage == "WAIVED":
            waived_by_emp.add(emp_id)

    contract_caps = []
    approved_payables = []
    deductions = []
    dispositions = []

    for _, row in df_out.iterrows():
        emp_id = str(row.get("Employee_ID", "")).strip()
        role_clean = str(row.get("Role", "")).strip().lower()
        hours = float(row.get("Hours_Billed", 0.0))
        billed_rate = float(row.get("Billed_Hourly_Rate", 0.0))
        total_charged = float(row.get("Total_Charged", 0.0))
        cap_rate = role_cap_map.get(role_clean, billed_rate)

        emp_mitigated = mitigated_by_emp.get(emp_id, [])

        if emp_mitigated:
            total_deduct = sum(float(e.get("impact", 0.0)) for e in emp_mitigated)
            total_deduct = min(total_deduct, total_charged)
            approved_amt = round(max(0.0, total_charged - total_deduct), 2)
            types_str = " + ".join(dict.fromkeys(e.get("type", "Adjustment") for e in emp_mitigated))
            contract_caps.append(0.0 if approved_amt == 0.0 else cap_rate)
            approved_payables.append(approved_amt)
            deductions.append(round(total_deduct, 2))
            dispositions.append(f"Deducted ({types_str})")
        elif emp_id in waived_by_emp:
            contract_caps.append(cap_rate)
            approved_payables.append(round(total_charged, 2))
            deductions.append(0.0)
            dispositions.append("Waived (Approved Override)")
        else:
            contract_caps.append(cap_rate)
            approved_payables.append(round(total_charged, 2))
            deductions.append(0.0)
            dispositions.append("Compliant / Pending Review")

    df_out["Contract_Cap_Rate"] = contract_caps
    df_out["Approved_Payable_Amount"] = approved_payables
    df_out["Adjustment_Deduction"] = deductions
    df_out["Disposition_Status"] = dispositions

    # Ensure Invoice_ID stays the very first column
    ordered_cols = ["Invoice_ID"] + [c for c in df_out.columns if c != "Invoice_ID"]
    return df_out[ordered_cols]

def render_kpi_and_analytics(audit_results: dict, extracted_rules):
    """Renders the 4 executive financial KPI cards and collapsible exposure analytics."""
    exceptions_list = audit_results.get("exceptions", [])
    exc_states = st.session_state.get("exception_states", {})

    df_inv = st.session_state.get("df_invoice")
    if (df_inv is None or df_inv.empty) and audit_results.get("invoice_records"):
        df_inv = pd.DataFrame(audit_results["invoice_records"])

    if df_inv is not None and not df_inv.empty and "Total_Charged" in df_inv.columns:
        total_invoice_billed = float(df_inv["Total_Charged"].astype(float).sum())
        inv_sub = f"Total {len(df_inv):,} Invoice Line Items"
    else:
        total_invoice_billed = float(audit_results.get("total_billed", 0.0))
        line_cnt = int(audit_results.get("invoice_line_count", 0))
        inv_sub = f"Total {line_cnt:,} Invoice Line Items" if line_cnt > 0 else "Legacy Run (re-run to populate)"

    total_identified = float(audit_results["total_leakage"] + audit_results["total_penalty"])
    total_penalty = float(audit_results["total_penalty"])
    leakage_pct = (
        (float(audit_results["total_leakage"]) / total_invoice_billed) * 100
        if total_invoice_billed > 0
        else 0.0
    )

    leakage_prevented = 0.0
    waived_amount = 0.0
    open_exposure = 0.0

    for idx, exc in enumerate(exceptions_list, start=1):
        state_obj = exc_states.get(idx) or exc_states.get(str(idx)) or {}
        stage = state_obj.get("stage", "NEW") if isinstance(state_obj, dict) else "NEW"
        impact = float(exc.get("impact", 0.0))
        is_sla = "SLA" in exc.get("type", "")

        if stage == "MITIGATED":
            if not is_sla:
                leakage_prevented += impact
        elif stage == "WAIVED":
            waived_amount += impact
        else:
            open_exposure += impact

    k1, k2, k3, k4 = st.columns(4, gap="medium")
    k1.markdown(
        f"<div class='metric-card'><div class='metric-label'>Total Invoice Billed</div>"
        f"<div class='metric-number'>${total_invoice_billed:,.2f}</div>"
        f"<div class='metric-sub'>{inv_sub}</div></div>",
        unsafe_allow_html=True,
    )
    k2.markdown(
        f"<div class='metric-card'><div class='metric-label'>Total Exposure Identified</div>"
        f"<div class='metric-number'>${total_identified:,.2f}</div>"
        f"<div class='metric-sub'>SLA Penalty: ${total_penalty:,.2f}</div></div>",
        unsafe_allow_html=True,
    )
    k3.markdown(
        f"<div class='metric-card'><div class='metric-label'>Leakage Prevented</div>"
        f"<div class='metric-number-green'>${leakage_prevented:,.2f}</div>"
        f"<div class='metric-sub'>Mitigated / Recovered Amount</div></div>",
        unsafe_allow_html=True,
    )
    k4.markdown(
        f"<div class='metric-card'><div class='metric-label'>Authorized Waivers</div>"
        f"<div class='metric-number'>${waived_amount:,.2f}</div>"
        f"<div class='metric-sub'>Approved Waivers & SLA Overrides</div></div>",
        unsafe_allow_html=True,
    )

    st.markdown("<div style='height: 16px;'></div>", unsafe_allow_html=True)

    if exceptions_list:
        with st.expander("Exposure & Resolution Analytics", expanded=False):
            ch1, ch2 = st.columns(2, gap="large")
            with ch1:
                st.caption("**Financial Exposure Composition ($ USD)**")
                type_totals = {}
                for exc in exceptions_list:
                    t = exc.get("type", "Other")
                    type_totals[t] = type_totals.get(t, 0.0) + float(exc.get("impact", 0.0))

                df_donut = pd.DataFrame(
                    [{"Category": k, "Impact": v, "Label": f"${v:,.0f}"} for k, v in type_totals.items()]
                )

                base = alt.Chart(df_donut).encode(
                    theta=alt.Theta("Impact:Q", stack=True),
                    order=alt.Order("Category:N"),
                    color=alt.Color(
                        "Category:N",
                        scale=alt.Scale(range=["#477DC4", "#D97706", "#DC2626", "#76A779"]),
                        legend=alt.Legend(
                            orient="right",
                            columns=1,
                            title=None,
                            labelLimit=220,
                        ),
                    ),
                    tooltip=[
                        alt.Tooltip("Category:N", title="Exception Type"),
                        alt.Tooltip("Impact:Q", title="Exposure ($)", format="$,.2f"),
                    ],
                )

                arc = base.mark_arc(innerRadius=44, outerRadius=76, padAngle=0.03)
                text = base.mark_text(radius=96, size=12, fontWeight="bold").encode(
                    text="Label:N",
                    color=alt.value("#111827"),
                )

                donut_chart = (arc + text).properties(height=250)
                st.altair_chart(donut_chart, use_container_width=True)

            with ch2:
                st.caption("**Exception Resolution Pipeline ($ USD & Count)**")
                stage_order = ["Detected", "Pending Approval", "Authorized", "Mitigated", "Waived"]
                stage_summary = {s: {"Count": 0, "Amount": 0.0} for s in stage_order}

                for idx, exc in enumerate(exceptions_list, start=1):
                    state_obj = exc_states.get(idx) or exc_states.get(str(idx)) or {}
                    stage = state_obj.get("stage", "NEW") if isinstance(state_obj, dict) else "NEW"
                    impact = float(exc.get("impact", 0.0))

                    if stage == "MITIGATED":
                        bucket = "Mitigated"
                    elif stage == "WAIVED":
                        bucket = "Waived"
                    elif stage == "APPROVED":
                        bucket = "Authorized"
                    elif stage == "PENDING_APPROVAL":
                        bucket = "Pending Approval"
                    else:
                        bucket = "Detected"

                    stage_summary[bucket]["Count"] += 1
                    stage_summary[bucket]["Amount"] += impact

                pipe_rows = [
                    {
                        "Stage": s,
                        "Count": data["Count"],
                        "Amount": data["Amount"],
                        "Label": f"{data['Count']} (${data['Amount']:,.0f})" if data["Count"] > 0 else "0",
                    }
                    for s, data in stage_summary.items()
                ]
                df_pipe = pd.DataFrame(pipe_rows)

                pipe_bars = (
                    alt.Chart(df_pipe)
                    .mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4, size=22)
                    .encode(
                        y=alt.Y("Stage:N", sort=stage_order, title=None, axis=alt.Axis(labelLimit=160)),
                        x=alt.X("Amount:Q", title="Exposure Value ($ USD)"),
                        color=alt.Color(
                            "Stage:N",
                            scale=alt.Scale(
                                domain=stage_order,
                                range=["#94A3B8", "#D97706", "#477DC4", "#76A779", "#64748B"],
                            ),
                            legend=None,
                        ),
                        tooltip=[
                            alt.Tooltip("Stage:N", title="Workflow Stage"),
                            alt.Tooltip("Count:Q", title="Exceptions"),
                            alt.Tooltip("Amount:Q", title="Exposure ($)", format="$,.2f"),
                        ],
                    )
                )

                pipe_labels = (
                    alt.Chart(df_pipe)
                    .mark_text(align="left", dx=6, size=11, fontWeight="bold", color="#111827")
                    .encode(
                        y=alt.Y("Stage:N", sort=stage_order),
                        x=alt.X("Amount:Q"),
                        text="Label:N",
                    )
                )

                pipe_chart = (pipe_bars + pipe_labels).properties(height=250)
                st.altair_chart(pipe_chart, use_container_width=True)
                # st.caption("**Contract Cap vs. Actual Billed Rate by Role ($/hr)**")
                # rate_rows = []
                # cap_map = {
                #     r.standard_role_title.strip().lower(): (r.standard_role_title, float(r.contracted_hourly_rate))
                #     for r in extracted_rules.billing_rules
                # }

                # if df_inv is not None and not df_inv.empty and "Role" in df_inv.columns and "Billed_Hourly_Rate" in df_inv.columns:
                #     for role_raw, grp in df_inv.groupby("Role"):
                #         role_clean = str(role_raw).strip()
                #         avg_billed = float(grp["Billed_Hourly_Rate"].astype(float).mean())
                #         display_role, cap_val = cap_map.get(role_clean.lower(), (role_clean, 0.0))
                #         if cap_val > 0:
                #             rate_rows.append({"Role": display_role, "Metric": "Contract Cap", "Rate": cap_val})
                #         rate_rows.append({"Role": display_role, "Metric": "Avg Billed Rate", "Rate": round(avg_billed, 2)})
                # else:
                #     for r in extracted_rules.billing_rules:
                #         rate_rows.append({"Role": r.standard_role_title, "Metric": "Contract Cap", "Rate": float(r.contracted_hourly_rate)})

                # if rate_rows:
                #     df_rates = pd.DataFrame(rate_rows)
                #     role_chart = (
                #         alt.Chart(df_rates)
                #         .mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4)
                #         .encode(
                #             y=alt.Y("Role:N", title=None, axis=alt.Axis(labelLimit=160)),
                #             x=alt.X("Rate:Q", title="Hourly Rate ($ USD)"),
                #             yOffset="Metric:N",
                #             color=alt.Color(
                #                 "Metric:N",
                #                 scale=alt.Scale(
                #                     domain=["Contract Cap", "Avg Billed Rate"],
                #                     range=["#94A3B8", "#477DC4"],
                #                 ),
                #                 legend=alt.Legend(orient="bottom", title=None),
                #             ),
                #             tooltip=[
                #                 alt.Tooltip("Role:N", title="Role"),
                #                 alt.Tooltip("Metric:N", title="Rate Type"),
                #                 alt.Tooltip("Rate:Q", title="Hourly Rate", format="$,.2f"),
                #             ],
                #         )
                #         .properties(height=250)
                #     )
                #     st.altair_chart(role_chart, use_container_width=True)

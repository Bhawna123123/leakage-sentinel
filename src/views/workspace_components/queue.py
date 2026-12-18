import re
import pandas as pd
import streamlit as st
from src.engine.db import update_audit_run_states, log_exception_decision
from src.views.workspace_components.modals import (
    show_evidence_modal,
    show_remediation_modal,
    show_waive_modal,
    show_policy_override_modal,
)
from src.views.workspace_components.reports import build_corrected_invoice_df

def render_two_panel_queue(audit_results: dict, extracted_rules, user_email: str, user_perms: dict, active_provider: str, active_api_key: str):
    """Renders the Two-Panel Workspace: Cohesive Exception Queue (Left) + Multi-Project Contract Rules Inspector (Right)."""
    role_name = str(user_perms.get("role_name", "")).strip()
    is_admin = bool(user_perms.get("can_configure_ai", False)) or role_name == "Admin"
    is_finance_admin = bool(user_perms.get("can_approve_disputes", False)) or role_name in ("Finance-Admin", "Admin")
    is_analyst = role_name in ("Finance-Analyst", "Admin")
    can_waive = bool(user_perms.get("can_waive_exceptions", False)) or role_name in ("Finance-Admin", "Admin")
    can_remediate = bool(user_perms.get("can_remediate_it", False)) or role_name in ("Finance-Analyst", "Finance-Admin", "Admin")
    can_override = bool(user_perms.get("can_override_policy", False)) or role_name in ("Finance-Admin", "Admin")

    billing_period = st.session_state.get("billing_period", "Current Cycle")

    left_panel, right_panel = st.columns([2.25, 1.0], gap="large")

    # --- LEFT PANEL: ACTIONABLE EXCEPTION QUEUE ---
    with left_panel:
        with st.container(border=True):
            exceptions = audit_results.get("exceptions", [])
            active_df_invoice = st.session_state.get("df_invoice")
            if (active_df_invoice is None or active_df_invoice.empty) and audit_results.get("invoice_records"):
                active_df_invoice = pd.DataFrame(audit_results["invoice_records"])
            has_invoice_df = active_df_invoice is not None and not active_df_invoice.empty

            if exceptions and has_invoice_df:
                hdr_col, sync_col, exp1_col, exp2_col = st.columns([1.85, 0.42, 1.15, 1.25], vertical_alignment="center")
            elif exceptions:
                hdr_col, sync_col, exp1_col = st.columns([2.85, 0.42, 1.3], vertical_alignment="center")
                exp2_col = None
            else:
                hdr_col, sync_col = st.columns([3.8, 0.42], vertical_alignment="center")
                exp1_col = exp2_col = None

            with hdr_col:
                st.markdown(
                    f"""
                    <div class="queue-panel-anchor" style="font-size: 1.02rem; font-weight: 700; color: #111827; margin-bottom: 2px;">
                        Actionable Exception Queue
                    </div>
                    <div style="font-size: 0.80rem; color: #6B7280;">
                        {extracted_rules.client_name} &bull; Cycle: <strong>{billing_period}</strong>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

            if sync_col.button("", icon=":material/sync:", key="sync_queue_states_btn", help="Sync latest workflow updates from teammates", use_container_width=True):
                st.rerun()

            if exceptions and exp1_col is not None:
                export_rows = []
                for idx, exc in enumerate(exceptions, 1):
                    raw_state = st.session_state["exception_states"].get(idx) or st.session_state["exception_states"].get(str(idx))
                    stage_label = raw_state.get("label", "Detected") if isinstance(raw_state, dict) else "Detected"
                    clean_stage = re.sub(r"[^\x20-\x7E]+", "", stage_label).strip()
                    note_val = raw_state.get("note", "") if isinstance(raw_state, dict) else ""
                    export_rows.append({
                        "Project": exc.get("project", "General / MSA"),
                        "Type": exc["type"],
                        "Resource": exc["resource"],
                        "Impact_USD": exc["impact"],
                        "Details": exc["details"],
                        "Workflow_Stage": clean_stage,
                        "Governance_Note": note_val,
                    })
                df_export = pd.DataFrame(export_rows)
                exp1_col.download_button(
                    "Export Audit CSV",
                    icon=":material/download:",
                    data=df_export.to_csv(index=False).encode("utf-8-sig"),
                    file_name=f"leakage_sentinel_exceptions_{extracted_rules.client_name.lower().replace(' ', '_')}.csv",
                    mime="text/csv",
                    use_container_width=True,
                )

                if exp2_col is not None:
                    df_corrected = build_corrected_invoice_df(
                        active_df_invoice,
                        audit_results,
                        st.session_state["exception_states"],
                        extracted_rules,
                    )
                    exp2_col.download_button(
                        "Corrected Invoice",
                        icon=":material/receipt_long:",
                        data=df_corrected.to_csv(index=False).encode("utf-8-sig"),
                        file_name=f"corrected_payable_invoice_{extracted_rules.client_name.lower().replace(' ', '_')}.csv",
                        mime="text/csv",
                        type="primary",
                        use_container_width=True,
                    )

            st.markdown("<hr style='border: none; border-top: 1px solid #E5E7EB; margin: 14px 0 18px 0;'>", unsafe_allow_html=True)
            if not exceptions:
                st.success("No billing variances, shadow resources, or SLA breaches detected for this client and billing period.")
            else:
                for idx, exc in enumerate(exceptions, start=1):
                    state_obj = st.session_state["exception_states"].get(idx) or st.session_state["exception_states"].get(str(idx)) or {}
                    stage = state_obj.get("stage", "NEW") if isinstance(state_obj, dict) else "NEW"
                    label = state_obj.get("label", "Detected") if isinstance(state_obj, dict) else "Detected"
                    note = state_obj.get("note", "") if isinstance(state_obj, dict) else ""
                    clean_label = re.sub(r"[^\x20-\x7E]+", "", label).strip()

                    is_sla = "SLA" in exc.get("type", "")
                    type_pill_bg = "#FFFBEB" if is_sla else "#FEF2F2"
                    type_pill_fg = "#B45309" if is_sla else "#B91C1C"
                    type_pill_bd = "#FDE68A" if is_sla else "#FECACA"

                    if stage == "MITIGATED":
                        st_bg, st_fg, st_bd = "rgba(118, 167, 121, 0.14)", "#3D6B40", "rgba(118, 167, 121, 0.35)"
                    elif stage == "WAIVED":
                        st_bg, st_fg, st_bd = "#F3F4F6", "#4B5563", "#D1D5DB"
                    elif stage == "APPROVED":
                        st_bg, st_fg, st_bd = "#ECFDF5", "#047857", "#A7F3D0"
                    else:
                        st_bg, st_fg, st_bd = "rgba(71, 125, 196, 0.10)", "#477DC4", "rgba(71, 125, 196, 0.25)"

                    proj_label = str(exc.get("project", "")).strip()
                    proj_pill_html = (
                        f'<span style="background: #EFF6FF; color: #1D4ED8; border: 1px solid #BFDBFE; padding: 2px 9px; border-radius: 999px; font-size: 0.71rem; font-weight: 600;">{proj_label}</span>'
                        if proj_label else ""
                    )

                    with st.container(border=True):
                        note_html = (
                            f"<div style='font-size: 0.75rem; color: #6B7280; margin-bottom: 10px;'>{note}</div>"
                            if note else "<div style='margin-bottom: 10px;'></div>"
                        )
                        st.markdown(
                            f"""
                            <div class="exc-item-anchor">
                                <div style="display: flex; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 6px;">
                                    <div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap;">
                                        <span style="font-size: 0.96rem; font-weight: 700; color: #111827;">{exc['resource']}</span>
                                        {proj_pill_html}
                                        <span style="background: {type_pill_bg}; color: {type_pill_fg}; border: 1px solid {type_pill_bd}; padding: 2px 10px; border-radius: 999px; font-size: 0.72rem; font-weight: 600;">
                                            {exc['type']}
                                        </span>
                                        <span style="background: {st_bg}; color: {st_fg}; border: 1px solid {st_bd}; padding: 2px 10px; border-radius: 999px; font-size: 0.72rem; font-weight: 600;">
                                            {clean_label}
                                        </span>
                                    </div>
                                    <div style="font-size: 1.02rem; font-weight: 700; color: #111827;">${exc['impact']:,.2f}</div>
                                </div>
                                <div style="font-size: 0.85rem; color: #4B5563; line-height: 1.5; margin-bottom: 6px;">
                                    {exc['details']}
                                </div>
                                {note_html}
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )

                        # Integrated Action Bar Inside the Same Card
                        act_c1, act_c2, act_c3, _ = st.columns([1.05, 1.35, 1.25, 0.35])
                        if act_c1.button("View Evidence", icon=":material/visibility:", key=f"ev_btn_{idx}", use_container_width=True):
                            show_evidence_modal(exc)

                        run_id = st.session_state.get("current_run_id")

                        if stage == "NEW":
                            if is_analyst and act_c2.button("Raise for Approval", icon=":material/send:", key=f"raise_btn_{idx}", type="primary", use_container_width=True):
                                st.session_state["exception_states"][idx] = {
                                    "stage": "PENDING_APPROVAL",
                                    "label": "Pending Finance-Admin Approval",
                                    "note": f"Escalated by {user_email}",
                                }
                                if run_id:
                                    update_audit_run_states(run_id, st.session_state["exception_states"])
                                    log_exception_decision(run_id, user_email, extracted_rules.client_name, exc.get("project") or extracted_rules.project_name, exc, "RAISED_FOR_APPROVAL", f"Escalated by {user_email}")
                                st.rerun()

                        elif stage == "PENDING_APPROVAL":
                            if is_finance_admin and act_c2.button("Authorize Remediation", icon=":material/check_circle:", key=f"app_btn_{idx}", type="primary", use_container_width=True):
                                st.session_state["exception_states"][idx] = {
                                    "stage": "APPROVED",
                                    "label": "Authorized for Action",
                                    "note": f"Approved by {user_email}",
                                }
                                if run_id:
                                    update_audit_run_states(run_id, st.session_state["exception_states"])
                                    log_exception_decision(run_id, user_email, extracted_rules.client_name, exc.get("project") or extracted_rules.project_name, exc, "APPROVED", f"Authorized by {user_email}")
                                st.rerun()
                            if can_waive and act_c3.button("Waive Exception", icon=":material/gavel:", key=f"waive_btn_{idx}", use_container_width=True):
                                show_waive_modal(idx, exc, user_email, extracted_rules)

                        elif stage == "APPROVED":
                            if can_remediate and act_c2.button("Execute Remediation", icon=":material/bolt:", key=f"rem_btn_{idx}", type="primary", use_container_width=True):
                                show_remediation_modal(idx, exc, user_email, extracted_rules, active_provider, active_api_key)

                        elif stage == "MITIGATED" and "Auto-Remediated" in clean_label:
                            if can_override and act_c2.button("Override Policy", icon=":material/undo:", key=f"ovr_btn_{idx}", use_container_width=True):
                                show_policy_override_modal(idx, exc, user_email, extracted_rules)

                    st.markdown("<div style='height: 6px;'></div>", unsafe_allow_html=True)
    # --- RIGHT PANEL: DOCKED MULTI-PROJECT CONTRACT RATE CARD & SLA GUARDRAILS ---
    with right_panel:
        with st.container(border=True):
            projects_list = getattr(extracted_rules, "projects", [])
            multi_proj = len(projects_list) > 1
            st.markdown(
                f"""
                <div class="queue-panel-anchor" style="font-size: 1.02rem; font-weight: 700; color: #111827; margin-bottom: 2px;">
                    Contract Rate Card &amp; SLAs
                </div>
                <div style="font-size: 0.80rem; color: #6B7280; margin-bottom: 12px;">
                    {extracted_rules.client_name} &bull; {extracted_rules.project_name}
                </div>
                """,
                unsafe_allow_html=True,
            )

            rate_rows = []
            if projects_list:
                for p in projects_list:
                    for r in p.billing_rules:
                        row_item = {"Role Title": r.standard_role_title, "Max Cap": f"${r.contracted_hourly_rate:,.2f}/hr"}
                        if multi_proj:
                            row_item = {"Project / SOW": p.project_name, **row_item}
                        rate_rows.append(row_item)
            else:
                for r in extracted_rules.billing_rules:
                    rate_rows.append({"Role Title": r.standard_role_title, "Max Cap": f"${r.contracted_hourly_rate:,.2f}/hr"})

            st.dataframe(pd.DataFrame(rate_rows), use_container_width=True, hide_index=True)

            st.markdown("<hr style='border: none; border-top: 1px solid #E5E7EB; margin: 14px 0;'>", unsafe_allow_html=True)

            if multi_proj:
                sla_rows = "".join(
                    f'<div style="display: flex; justify-content: space-between; font-size: 0.80rem; color: #4B5563;">'
                    f'<span><strong>{p.project_name}</strong> SLA</span>'
                    f'<strong style="color: #111827;">{p.offboarding_slas.system_access_revocation_window_hours}h / ${p.offboarding_slas.daily_non_compliance_penalty_amount:,.0f}/d</strong>'
                    f'</div>'
                    for p in projects_list
                )
                st.markdown(
                    f'<div style="display: flex; flex-direction: column; gap: 8px; padding-bottom: 10px;">'
                    f'{sla_rows}'
                    f'<div style="display: flex; justify-content: space-between; font-size: 0.82rem; color: #4B5563; margin-top: 4px;">'
                    f'<span>Total Exceptions Flagged</span>'
                    f'<strong style="color: #111827;">{len(exceptions)}</strong>'
                    f'</div></div>',
                    unsafe_allow_html=True,
                )
            else:
                st.markdown(
                    f"""
                    <div style="display: flex; flex-direction: column; gap: 10px; padding-bottom: 10px; font-size: 0.82rem; color: #4B5563;">
                        <div style="display: flex; justify-content: space-between;">
                            <span>Offboarding Revocation Window</span>
                            <strong style="color: #111827;">{extracted_rules.offboarding_slas.system_access_revocation_window_hours} hrs</strong>
                        </div>
                        <div style="display: flex; justify-content: space-between;">
                            <span>Daily Non-Compliance Fine</span>
                            <strong style="color: #111827;">${extracted_rules.offboarding_slas.daily_non_compliance_penalty_amount:,.2f}/day</strong>
                        </div>
                        <div style="display: flex; justify-content: space-between;">
                            <span>Total Exceptions Flagged</span>
                            <strong style="color: #111827;">{len(exceptions)}</strong>
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
